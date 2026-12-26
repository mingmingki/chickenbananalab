import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase

from . import views as core_views
from .test_cad_dwg_save_integrity import NODE, _html
from .test_cad_dwg_text_validation import EXECUTABLE, _run_writer
from .test_cad_entity_display import _single_model_module

HARNESS = r"""
const fs = require('fs');
globalThis.window = globalThis;
globalThis.document = {getElementById: () => null, querySelectorAll: () => [], addEventListener() {}};
globalThis.setTimeout = () => 0; globalThis.setInterval = () => 0;
console.log = () => {};
const old = []; globalThis.parseDXF = () => { old.push(1); return []; };
%(module)s
const list = window.parseDXF(fs.readFileSync(process.argv[2], 'utf8'));
const sheets = window.CBL_FREE_DWG_SHEETS_V1 || [];
process.stdout.write(JSON.stringify({
  old: old.length,
  model: list.map(s => [s.type, s.cblSourceLayerName, s.text || '']),
  sheets: sheets.map(q => Object.assign({}, q, {shapes: window.CBL_FREE_DWG_BLOCK_SHAPES_V1(q.block, null).map(s => [s.type, s.cblSourceLayerName, s.text || '', s.sourceHandle])})),
}));
"""


def _sheet(doc, name, size, turned=False):
    paper = doc.layouts.get("Layout1") if name == "Layout1" else doc.layouts.new(name)
    paper.page_setup(size=size, margins=(4, 5, 6, 7), units="mm")
    for view in list(paper.query("VIEWPORT")):
        if view.dxf.id != 1:
            paper.delete_entity(view)
    if turned:
        paper.dxf.plot_rotation = 1
    return paper


def _drawing(path, model=True):
    """Two sheets: a turned A3 with a plain and a round viewport, and an empty one."""
    import ezdxf

    doc = ezdxf.new("R2018", setup=True)
    for name in ("WALL", "HIDDEN", "FRAME"):
        doc.layers.add(name)
    if model:
        doc.modelspace().add_line((0, 0), (12000, 0), dxfattribs={"layer": "WALL"})
        doc.modelspace().add_text("ROOM", height=300, dxfattribs={"layer": "HIDDEN"}).set_placement((3000, 2000))
    paper = _sheet(doc, "Layout1", (297, 420), turned=True)
    paper.add_lwpolyline([(0, 0), (400, 0), (400, 280), (0, 280)], close=True, dxfattribs={"layer": "FRAME"})
    paper.add_text("A-101", height=6, dxfattribs={"layer": "FRAME"}).set_placement((300, 20))
    plain = paper.add_viewport(center=(100, 150), size=(160, 200), view_center_point=(6000, 4000), view_height=10000)
    plain.dxf.view_twist_angle = 90
    plain.frozen_layers = ["HIDDEN"]
    clip = paper.add_circle((300, 150), 80, dxfattribs={"layer": "FRAME"})
    round_view = paper.add_viewport(center=(300, 150), size=(160, 160), view_center_point=(3000, 2000), view_height=4000)
    round_view.dxf.clipping_boundary_handle = clip.dxf.handle
    round_view.dxf.flags |= 0x10000
    _sheet(doc, "Empty", (210, 297))
    doc.saveas(path)


def _tool(*args):
    run = subprocess.run([str(EXECUTABLE), *map(str, args)], capture_output=True, timeout=300)
    if run.returncode:
        raise AssertionError(run.stderr[-800:])


@skipUnless(NODE and EXECUTABLE is not None, "node and the ACadSharp runtime are required")
class CadSheetTests(SimpleTestCase):
    """The sheets (paper space) of a drawing are shown on tabs of their own.

    The objects of the sheet that was open last were drawn among the model's:
    the border and the title of a sheet lay small beside or over the plan.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cbl-sheets-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def dwg(self, **options):
        _drawing(self.tmp / "made.dxf", **options)
        _tool("--dwg-from-dxf", self.tmp / "made.dxf", self.tmp / "made.dwg")
        return self.tmp / "made.dwg"

    def read(self, dwg):
        script, dxf = self.tmp / "sheets.js", self.tmp / "shown.dxf"
        dxf.write_text(core_views._cbl_free_dwg_to_dxf_text_v1(dwg)[0], encoding="utf-8")
        script.write_text(HARNESS % {"module": _single_model_module(_html())}, encoding="utf-8")
        run = subprocess.run([NODE, str(script), str(dxf)], capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def check_sheet(self, read):
        self.assertEqual([q["name"] for q in read["sheets"]], ["Layout1"])
        sheet = read["sheets"][0]
        self.assertEqual({(s[0], s[1], s[2]) for s in sheet["shapes"]},
                         {("polyline", "FRAME", ""), ("text", "FRAME", "A-101"), ("circle", "FRAME", "")})
        self.assertEqual(sheet["objects"], 3)
        paper = sheet["paper"]
        self.assertEqual([round(paper[k], 6) for k in ("w", "h", "mm")], [420, 297, 1])
        # The view of the sheet itself is not one of its viewports.
        self.assertEqual(len(sheet["views"]), 2)
        plain, round_view = sheet["views"]
        self.assertEqual([plain[k] for k in ("x", "y", "w", "h", "cx", "cy", "vh")], [100, 150, 160, 200, 6000, 4000, 10000])
        self.assertAlmostEqual(plain["twist"], 1.5707963, 6)
        self.assertEqual((plain["frozen"], plain["clip"], plain["on"]), (["HIDDEN"], "", True))
        circle = next(s[3] for s in sheet["shapes"] if s[0] == "circle")
        self.assertEqual((round_view["frozen"], round_view["clip"]), ([], circle.upper()))

    def test_the_objects_of_a_sheet_are_not_in_the_model(self):
        read = self.read(self.dwg())
        self.assertEqual(sorted(read["model"]), [["line", "WALL", ""], ["text", "HIDDEN", "ROOM"]])
        self.check_sheet(read)

    def test_a_drawing_with_an_empty_model_opens(self):
        read = self.read(self.dwg(model=False))
        self.assertEqual((read["model"], read["old"]), ([], 0))
        self.check_sheet(read)

    def test_the_sheets_stay_when_the_model_is_edited_and_saved(self):
        source = self.dwg()
        line = self.handle_of_line(source)
        ops = [{"type": "delete", "handle": line, "sourceHandle": line, "entity": "LINE"}]
        path, output = self.tmp / "ops.json", self.tmp / "saved.dwg"
        path.write_text(json.dumps({"ops": ops}), encoding="utf-8")
        report = _run_writer([source, output, "AC1018", path])
        core_views._cbl_free_dwg_save_local_validate_v1(source, output, None, ops, report)
        read = self.read(output)
        self.assertEqual(read["model"], [["text", "HIDDEN", "ROOM"]])
        self.check_sheet(read)

    def handle_of_line(self, dwg):
        import ezdxf

        _tool("--dxf", dwg, self.tmp / "handles.dxf")
        return ezdxf.readfile(self.tmp / "handles.dxf").modelspace().query("LINE")[0].dxf.handle


class CadSheetViewTests(SimpleTestCase):
    """What the sheet view must not do to the page around it."""

    def test_the_sheets_belong_to_the_open_drawing(self):
        html = _html()
        keys = html[html.index("CBL_FREE_DWG_DOCUMENT_KEYS_V1=["):]
        self.assertIn("'CBL_FREE_DWG_SHEETS_V1'", keys[:keys.index("]")])
        self.assertEqual(html.count("window.CBL_FREE_DWG_BLOCK_SHAPES_V1=null;"), html.count("window.CBL_FREE_DWG_BLOCK_SHAPES_V1=null;window.CBL_FREE_DWG_SHEETS_V1=null;"))

    def test_the_script_has_no_closing_page_tags(self):
        # The view puts the notice before the last </body> of the page.
        html = _html()
        script = html[html.index('<script id="CBL_SHEET_VIEW_V1_SCRIPT">'):]
        script = script[:script.index("</script>")]
        self.assertIsNone(re.search(r"</(body|html|head)>", script))

    def test_the_edited_objects_are_left_alone(self):
        html = _html()
        script = html[html.index('<script id="CBL_SHEET_VIEW_V1_SCRIPT">'):]
        script = script[:script.index("</script>")]
        self.assertNotIn("saveH(", script)
        self.assertIsNone(re.search(r"\bshapes\s*=[^=]", script))
