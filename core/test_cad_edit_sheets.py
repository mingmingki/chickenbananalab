"""Editing the sheets, the 3D objects and the references of a drawing on the page."""
import copy
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase

from . import views as core_views
from .test_cad_dwg_save_integrity import NODE, _build_ops_source, _html, _line
from .test_cad_dwg_text_validation import EXECUTABLE
from .test_cad_entity_display import _single_model_module
from .test_cad_owned_objects import _piece

FIXTURES = Path(__file__).parent / "test_fixtures" / "cad"

IMPORT_HARNESS = r"""
const fs = require('fs');
globalThis.window = globalThis;
globalThis.document = {getElementById: () => null, querySelectorAll: () => [], addEventListener() {}};
globalThis.setTimeout = () => 0; globalThis.setInterval = () => 0;
console.log = () => {};
globalThis.parseDXF = () => [];
%(module)s
const seen = s => ({type: s.type, raw: s.rawDxfType, handle: s.sourceHandle, owner: s.ownerSourceHandle || '', kind: s.cblOwnerTypeV1 || '',
  piece: s.cblPieceIdV1 || 0, text: s.text || '', attribOf: s.cblAttribOwnerHandle || '', hidden: !!s.cblHiddenV1, block: s.parentBlockName || ''});
const list = window.parseDXF(fs.readFileSync(process.argv[2], 'utf8'));
process.stdout.write(JSON.stringify({
  model: list.map(seen),
  sheets: (window.CBL_FREE_DWG_SHEETS_V1 || []).map(q => window.CBL_FREE_DWG_BLOCK_SHAPES_V1(q.block, null).map(seen)),
}));
"""

SPACES_HARNESS = """
const window = {layers: [{id: 1, name: '0'}], CBL_ACADSHARP_FULL_DXF_ACTIVE: true,
                CBL_FREE_DWG_ORIGINAL_LAYER_NAMES: ['0'], CBL_CAD_TEXT_STYLES_V1: {},
                cblSheetViewV1: {frame: s => ({x: s.x, y: s.y, w: s.w, h: s.h})}};
%(helpers)s
const cases = %(cases)s, out = {};
for (const [name, spaces] of Object.entries(cases)) {
  spaces.forEach(q => { q.opened = q.opened || q.base; });
  window.shapes = spaces[0].shapes;
  window.CBL_FREE_DWG_ORIGINAL_SHAPES = spaces[0].base;
  window.cblSpacesV1 = {list: () => spaces};
  try { out[name] = {ops: buildOps().ops}; } catch (e) { out[name] = {error: String(e && e.message || e)}; }
}
process.stdout.write(JSON.stringify(out));
"""


@skipUnless(NODE and EXECUTABLE is not None, "node and the ACadSharp runtime are required")
class CadEditImportTests(SimpleTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cbl-edit-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_tool(self, *args):
        run = subprocess.run([str(EXECUTABLE), *map(str, args)], capture_output=True, timeout=300)
        self.assertEqual(run.returncode, 0, run.stderr[-800:])

    def shown(self, dwg):
        script, dxf = self.tmp / "read.js", self.tmp / "shown.dxf"
        self.run_tool("--dxf", dwg, dxf, self.tmp / "meta.json", "--wires")
        dxf.write_text(core_views._cbl_free_dwg_dxf_text_v1(dxf.read_bytes()), encoding="utf-8")
        script.write_text(IMPORT_HARNESS % {"module": _single_model_module(_html())}, encoding="utf-8")
        run = subprocess.run([NODE, str(script), str(dxf)], capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def test_the_edges_of_a_solid_are_pieces_of_it(self):
        """Solids, regions and meshes came in as plain polylines, or not at all."""
        for name in ("solids_ac1018.dwg", "solids_ac1032.dwg"):
            with self.subTest(name=name):
                shapes = self.shown(FIXTURES / name)["model"]
                pieces = {}
                for shape in shapes:
                    if shape["kind"]:
                        pieces.setdefault((shape["kind"], shape["owner"]), []).append(shape)
                self.assertEqual(sorted(kind for kind, _ in pieces),
                                 ["3DSOLID", "3DSOLID", "3DSOLID", "BODY", "MESH", "POLYFACE", "POLYGONMESH", "REGION"])
                for (_, owner), parts in pieces.items():
                    self.assertEqual([p["piece"] for p in parts], list(range(1, len(parts) + 1)))
                    self.assertEqual({p["handle"] for p in parts}, {owner})
                # The lines, the 3D polyline and the 3D face are objects of their own.
                self.assertEqual(sorted(s["raw"] for s in shapes if not s["kind"]), ["3DFACE", "LINE", "LINE", "POLYLINE"])

    def test_what_a_block_does_not_show(self):
        """The default text of an attribute, a hidden attribute and an object that is off."""
        import ezdxf

        doc = ezdxf.new("R2018", setup=True)
        block = doc.blocks.new("TAG")
        block.add_circle((0, 0), 5)
        block.add_attdef("NO", (0, 0), "DEFAULT")
        block.add_attdef("SECRET", (0, 5), "HIDDEN DEFAULT").is_invisible = True
        block.add_attdef("FIXED", (0, 10), "CONSTANT").is_const = True
        model = doc.modelspace()
        tag = model.add_blockref("TAG", (100, 100))
        tag.add_attrib("NO", "17", (100, 100))
        tag.add_attrib("SECRET", "S", (100, 105)).is_invisible = True
        model.add_line((0, 0), (10, 0))
        model.add_line((0, 5), (10, 5), dxfattribs={"invisible": 1})
        on_sheet = doc.layouts.get("Layout1").add_blockref("TAG", (30, 30))
        on_sheet.add_attrib("NO", "A-101", (30, 30))
        doc.saveas(self.tmp / "made.dxf")
        self.run_tool("--dwg-from-dxf", self.tmp / "made.dxf", self.tmp / "made.dwg")
        read = self.shown(self.tmp / "made.dwg")
        self.assertEqual(sorted((s["text"], s["hidden"]) for s in read["model"] if s["type"] == "text"),
                         [("17", False), ("CONSTANT", False), ("S", True)])
        self.assertEqual(len([s for s in read["model"] if s["type"] == "line"]), 1)
        # The attribute of a block on the sheet is not in the model.
        self.assertEqual(sorted(s["text"] for s in read["sheets"][0] if s["type"] == "text"), ["A-101", "CONSTANT"])


@skipUnless(NODE, "node is required to execute the CAD save helpers")
class CadEditSaveTests(SimpleTestCase):
    def run_cases(self, cases):
        script = SPACES_HARNESS % {"helpers": _build_ops_source(_html()), "cases": json.dumps(cases)}
        run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    @staticmethod
    def spaces(model, sheet, base_model, base_sheet):
        return [{"name": "", "title": "", "shapes": model, "base": base_model},
                {"name": "*Paper_Space", "title": "A1", "shapes": sheet, "base": base_sheet}]

    def test_edits_name_the_space_they_are_made_in(self):
        wall, frame = _line("A1"), _line("B1", y=50.0)
        out = self.run_cases({
            "same": self.spaces([wall], [frame], [wall], [frame]),
            "sheet": self.spaces([wall], [_line("B1", y=60.0), _line(y=5.0)], [wall], [frame]),
            "both": self.spaces([], [], [wall], [frame]),
        })
        self.assertEqual(out["same"], {"ops": []})
        self.assertEqual([(o["type"], o.get("handle"), o.get("space")) for o in out["sheet"]["ops"]],
                         [("move", "B1", "*Paper_Space"), ("add_line", "", "*Paper_Space")])
        self.assertEqual([(o["type"], o["handle"], o.get("space")) for o in out["both"]["ops"]],
                         [("delete", "A1", None), ("delete", "B1", "*Paper_Space")])

    def test_an_object_of_the_model_is_cloned_on_a_sheet(self):
        solid = [_piece("8B", "3DSOLID", 1, {"type": "polyline", "closed": False, "pts": [{"x": 0, "y": 0}, {"x": 10, "y": 0}]}),
                 _piece("8B", "3DSOLID", 2, {"type": "polyline", "closed": False, "pts": [{"x": 10, "y": 0}, {"x": 10, "y": 10}]})]
        pasted = copy.deepcopy(solid)
        for piece in pasted:
            piece["cblBlockKey"] = "copy-1"
            for point in piece["pts"]:
                point["x"] += 5
        ops = self.run_cases({"c": self.spaces(solid, pasted, solid, [])})["c"]["ops"]
        self.assertEqual([(o["type"], o["copyOf"], o["entity"], o["matrix"], o["space"]) for o in ops],
                         [("add_copy", "8B", "3DSOLID", [1, 0, 0, 1, 5, 0], "*Paper_Space")])

    def test_a_solid_is_changed_as_one_object(self):
        def solid(f=lambda x, y: (x, y), kind="3DSOLID", **look):
            lines = [[(0, 0), (10, 0)], [(10, 0), (10, 20)], [(10, 20), (0, 0)]]
            return [dict(_piece("8B", kind, i + 1, {"type": "polyline", "closed": False,
                                                    "pts": [dict(zip("xy", f(*p))) for p in line]}), **look)
                    for i, line in enumerate(lines)]
        for kind in ("3DSOLID", "REGION", "BODY", "MESH", "POLYFACE", "POLYGONMESH"):
            with self.subTest(kind=kind):
                out = self.run_cases({name: self.spaces(shapes, [], solid(kind=kind), []) for name, shapes in {
                    "moved": solid(lambda x, y: (x + 3, y - 4), kind),
                    "turned": solid(lambda x, y: (-y, x), kind),
                    "mirrored": solid(lambda x, y: (-2 * x, 2 * y), kind),
                    "red": solid(kind=kind, stroke="#ff0000", color="#ff0000", cblRawAci=1),
                    "deleted": [],
                    "torn": solid(kind=kind)[:2],
                }.items()})
                self.assertEqual([(o["type"], o["handle"], o["entity"], o["delta"]) for o in out["moved"]["ops"]], [("move", "8B", kind, [3, -4, 0])])
                for name, matrix in (("turned", [0, 1, -1, 0, 0, 0]), ("mirrored", [-2, 0, 0, 2, 0, 0])):
                    op = out[name]["ops"][0]
                    self.assertEqual((op["type"], op["handle"], op["entity"]), ("transform", "8B", kind))
                    for got, wanted in zip(op["matrix"], matrix):
                        self.assertAlmostEqual(got, wanted, 9)
                self.assertEqual((out["red"]["ops"][0]["type"], out["red"]["ops"][0]["properties"]["aci"]), ("set_properties", 1))
                self.assertEqual([(o["type"], o["handle"]) for o in out["deleted"]["ops"]], [("delete", "8B")])
                self.assertIn("1개", out["torn"]["error"])

    def test_a_viewport_is_sent_with_its_frame_and_view(self):
        def window(**changes):
            view = {"on": True, "k": 50, "cx": 6000, "cy": 4000, "twist": 0, "frozen": "", "clip": "", "locked": False}
            view.update(changes.pop("view", {}))
            return dict({"type": "rect", "rawDxfType": "VIEWPORT", "layId": 1, "rawLayerName": "0", "cblRawAci": 256, "x": 50, "y": 60, "w": 300, "h": 200,
                         "handle": "C1", "sourceHandle": "C1", "originalHandle": "C1", "cblViewV1": view}, **changes)
        new = window(x=400, w=100)
        for key in ("handle", "sourceHandle", "originalHandle"):
            del new[key]
        out = self.run_cases({
            "same": self.spaces([], [window()], [], [window()]),
            "scale": self.spaces([], [window(view={"k": 100, "frozen": "1"})], [], [window()]),
            "new": self.spaces([], [window(), new], [], [window()]),
        })
        self.assertEqual(out["same"], {"ops": []})
        self.assertEqual(len(out["scale"]["ops"]), 1, out["scale"])
        op = out["scale"]["ops"][0]
        self.assertEqual((op["handle"], op["entity"], op["space"], op["viewHeight"], op["frozenLayers"]), ("C1", "VIEWPORT", "*Paper_Space", 20000, ["0"]))
        op = out["new"]["ops"][0]
        self.assertEqual((op["type"], op["center"], op["width"], op["height"], op["viewHeight"]), ("add_viewport", [450, 160], 100, 200, 10000))


class CadEditPageTests(SimpleTestCase):
    """What the page around the sheets, the references and the solids promises."""

    def script(self, name):
        html = _html()
        script = html[html.index(f'<script id="{name}">'):]
        return script[:script.index("</script>")]

    def test_no_script_holds_a_closing_page_tag(self):
        # The view puts the notice before the last </body> of the page.
        for name in ("CBL_EDIT_COMMANDS_V2_SCRIPT", "CBL_SHEET_VIEW_V1_SCRIPT", "CBL_XREF_V1_SCRIPT"):
            with self.subTest(name=name):
                self.assertIsNone(re.search(r"</(body|html|head)>", self.script(name)))

    def test_opening_and_leaving_a_drawing_starts_at_the_model(self):
        """A new or another drawing took the place of the objects of the open sheet."""
        html = _html()
        for start in ("  function resetNew(){\n", "  async function cblFreeDwgOpenFileObjectV1(file,handle){\n", "  window.cblFreeDwgDetachSourceV1=function(name,options){\n"):
            with self.subTest(start=start.strip()):
                self.assertEqual(html.count(start), 1)
                body = html[html.index(start) + len(start):]
                self.assertIn("window.cblSheetViewV1.close()", body[:body.index("\n")])

    def test_every_kind_of_solid_has_a_name(self):
        html = _html()
        names = html[html.index("window.cblOwnerNamesV1={"):]
        names = names[:names.index("};")]
        for kind in ("DIMENSION", "LEADER", "MULTILEADER", "HATCH", "'3DSOLID'", "REGION", "BODY", "MESH", "POLYFACE", "POLYGONMESH"):
            self.assertRegex(names, rf"[{{,]{kind}:'")
