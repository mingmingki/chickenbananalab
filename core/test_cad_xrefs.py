import json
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

# The reader and the reference script of the page, with the little they need around them.
HARNESS = r"""
const fs = require('fs'), path = require('path');
globalThis.window = globalThis; globalThis.addEventListener = () => {};
const element = () => ({style: {}, addEventListener() {}, appendChild() {}, remove() {}});
globalThis.document = {getElementById: id => id === 'carea' ? element() : null, querySelectorAll: () => [], addEventListener() {}, createElement: element};
globalThis.setTimeout = () => 0; globalThis.clearTimeout = () => {}; globalThis.setInterval = () => 0;
console.log = () => {};
globalThis.parseDXF = () => []; globalThis.requestCadRenderV1 = () => {};
globalThis.cblRenderTransformScaleV1 = 1; globalThis.hints = []; globalThis.setHint = t => hints.push(t);
globalThis.cblOpenedLayerNameV1 = l => String(l && l._cblDwgName || l && l.name || '');
globalThis.cblShapeOwnStyleV1 = s => ({color: s.cblRawAci != null && ![0, 256].includes(Number(s.cblRawAci))});
globalThis.cblGetCullBBV1 = s => {
  const p = s.pts || (s.type === 'line' ? [{x: s.x1, y: s.y1}, {x: s.x2, y: s.y2}] : s.r ? [{x: s.cx - s.r, y: s.cy - s.r}, {x: s.cx + s.r, y: s.cy + s.r}] : [{x: s.x, y: s.y}]);
  const x = p.map(q => q.x), y = p.map(q => q.y);
  return {x1: Math.min(...x), y1: Math.min(...y), x2: Math.max(...x), y2: Math.max(...y)};
};
%(module)s
%(script)s
const dir = process.argv[2], file = n => ({name: path.basename(n), text: async () => fs.readFileSync(path.join(dir, n), 'utf8')});
globalThis.FormData = class { append(key, value) { this.file = value; } };
globalThis.fetch = async (url, o) => { const dxf = fs.readFileSync(path.join(dir, o.body.file.name + '.shown'), 'utf8'); return {ok: true, json: async () => ({ok: true, dxf})}; };
(async () => {
  const list = window.parseDXF(fs.readFileSync(path.join(dir, 'host.dwg.shown'), 'utf8'));
  window.shapes = list;
  const layers = JSON.stringify(window.layers), state = window.CBL_FREE_DWG_XREFS_V1;
  const round = v => Math.round(v * 1000) / 1000 + 0;
  const out = {
    model: list.map(s => s.type),
    refs: state && state.list.map(r => ({name: r.name, path: r.path, overlay: r.overlay, uses: r.uses.map(u => ({m: u.m.map(round), layer: u.layer, clip: u.clip && u.clip.map(q => [round(q.x), round(q.y)])}))})),
    sheet: window.CBL_FREE_DWG_SHEETS_V1 ? (window.CBL_FREE_DWG_BLOCK_SHAPES_V1(window.CBL_FREE_DWG_SHEETS_V1[0].block, null).cblXrefUsesV1 || []).map(u => u.name) : [],
    steps: [],
  };
  const boxes = () => window.cblXrefV1.boxes().map(b => [b.minX, b.minY, b.maxX, b.maxY].map(round));
  for (const names of JSON.parse(process.argv[3] || '[]')) {
    const said = await window.cblXrefV1.load(names.map(file));
    out.steps.push({said, missing: window.cblXrefV1.missing().map(n => [n.file, n.where]), boxes: boxes()});
  }
  const one = list.find(s => s.type === 'blockref');
  if (out.steps.length && one) { one.x += 1000; out.moved = boxes(); one.x -= 1000; window.shapes = list.filter(s => s !== one); out.erased = boxes(); window.shapes = list; }
  for (const [key, frozen] of [['off', false], ['frozen', true]]) for (const l of window.layers || []) {
    const was = l.cblFrozenV1; l.visible = false; l.cblFrozenV1 = frozen; (out[key] = out[key] || {})[l.name] = boxes().length; l.visible = true; l.cblFrozenV1 = was;
  }
  out.same = JSON.stringify(window.layers) === layers;
  process.stdout.write(JSON.stringify(out));
})();
"""


def _new():
    import ezdxf

    return ezdxf.new("R2018", setup=True)


@skipUnless(NODE and EXECUTABLE is not None, "node and the ACadSharp runtime are required")
class CadExternalReferenceTests(SimpleTestCase):
    """Drawings a DWG refers to (XREF) are shown from the files the user picks."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cbl-xref-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def put(self, name, doc):
        doc.saveas(self.tmp / "made.dxf")
        run = subprocess.run([str(EXECUTABLE), "--dwg-from-dxf", str(self.tmp / "made.dxf"), str(self.tmp / name)], capture_output=True, timeout=300)
        self.assertEqual(run.returncode, 0, run.stderr[-800:])
        self.show(name)

    def show(self, name):
        # What the open API gives the page for this file.
        (self.tmp / (name + ".shown")).write_text(core_views._cbl_free_dwg_to_dxf_text_v1(self.tmp / name)[0], encoding="utf-8")

    def read(self, *steps):
        html = _html()
        script = html[html.index('<script id="CBL_XREF_V1_SCRIPT">') + len('<script id="CBL_XREF_V1_SCRIPT">'):]
        (self.tmp / "xref.js").write_text(HARNESS % {"module": _single_model_module(html), "script": script[:script.index("</script>")]}, encoding="utf-8")
        run = subprocess.run([NODE, str(self.tmp / "xref.js"), str(self.tmp), json.dumps(steps)], capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def host(self):
        """구조 (0,0) and turned, half as big at (20000,0); 도곽 on the sheet."""
        from ezdxf.xclip import XClip

        doc = _new()
        doc.layers.add("참조")
        model = doc.modelspace()
        model.add_line((0, -1000), (9000, -1000))
        doc.add_xref_def("D:\\현장\\구조.dwg", "구조")
        doc.add_xref_def(".\\도곽.dwg", "도곽", flags=12)
        model.add_blockref("구조", (0, 0), dxfattribs={"layer": "참조"})
        turned = model.add_blockref("구조", (20000, 0), dxfattribs={"rotation": 90, "xscale": 0.5, "yscale": 0.5})
        XClip(turned).set_block_clipping_path([(100, 0), (1100, 500)])
        doc.layouts.get("Layout1").add_blockref("도곽", (0, 0))
        self.put("host.dwg", doc)

    def structure(self):
        """A square of 2000 from its base (100,0), and 상세 at (5000,0) in it."""
        doc = _new()
        doc.header["$INSBASE"] = (100, 0, 0)
        doc.modelspace().add_lwpolyline([(100, 0), (2100, 0), (2100, 2000), (100, 2000)], close=True)
        doc.add_xref_def("..\\참조\\상세.dwg", "상세")
        doc.modelspace().add_blockref("상세", (5000, 0))
        self.put("구조.dwg", doc)

    def detail(self, name="상세.dwg", back=False):
        doc = _new()
        doc.modelspace().add_line((0, 0), (400, 300))
        if back:
            doc.add_xref_def("구조.dwg", "구조")
            doc.modelspace().add_blockref("구조", (0, 0))
        self.put(name, doc)

    def test_the_page_knows_what_the_drawing_refers_to(self):
        self.host()
        read = self.read()
        self.assertEqual(read["model"], ["line", "blockref", "blockref"])
        self.assertEqual([(r["name"], r["path"], r["overlay"]) for r in read["refs"]], [("구조", "D:\\현장\\구조.dwg", False), ("도곽", ".\\도곽.dwg", True)])
        plain, turned = read["refs"][0]["uses"]
        self.assertEqual((plain["m"], plain["layer"], plain["clip"]), ([1, 0, 0, 1, 0, 0], "참조", None))
        self.assertEqual((turned["m"], turned["clip"]), ([0, 0.5, -0.5, 0, 20000, 0], [[100, 0], [1100, 0], [1100, 500], [100, 500]]))
        # One that is on a sheet only is listed, too.
        self.assertEqual((read["refs"][1]["uses"], read["sheet"]), ([], ["도곽"]))

    def test_the_files_lie_where_the_drawing_puts_them(self):
        self.host()
        self.structure()
        self.detail()
        read = self.read(["구조.dwg"], ["상세.dwg"])
        first, second = read["steps"]
        # The base point of the file (100,0) lies on the insertion point; the clip leaves a part.
        square, clipped = [0, 0, 2000, 2000], [19750, 0, 20000, 500]
        self.assertEqual(first["missing"], [["상세.dwg", "구조.dwg"], ["도곽.dwg", ""]])
        self.assertEqual(first["boxes"], [square, clipped])
        # A reference inside comes along; the clip hides the one of the second place.
        self.assertEqual(second["missing"], [["도곽.dwg", ""]])
        self.assertEqual(second["boxes"], [square, [4900, 0, 5300, 300], clipped])
        # They go where the reference goes, and with it.
        self.assertEqual((read["moved"], read["erased"]), ([[1000, 0, 3000, 2000], [5900, 0, 6300, 300], clipped], [clipped]))
        # The frozen layer of the reference hides all of it, one that is only switched off just
        # its own objects (as in AutoCAD); reading it left the layers alone.
        self.assertEqual((read["frozen"]["참조"], read["frozen"]["0"], read["same"]), (1, 2, True))
        self.assertEqual((read["off"]["참조"], read["off"]["0"]), (3, 3))

    def test_files_are_matched_by_their_names(self):
        self.host()
        self.structure()
        self.detail("다른 것.dwg")
        read = self.read(["다른 것.dwg", "구조.dwg"])
        self.assertEqual(read["steps"][0]["said"], {"good": 1, "unknown": 1, "wrong": 0})

    def test_drawings_that_refer_to_each_other_come_to_an_end(self):
        self.host()
        self.structure()
        self.detail(back=True)
        read = self.read(["구조.dwg", "상세.dwg"])
        self.assertEqual(len(read["steps"][0]["boxes"]), 3)

    def test_a_save_keeps_the_references(self):
        self.host()
        ops = [{"type": "add_line", "layer": "0", "start": [0, 0, 0], "end": [5, 5, 0]}]
        source, output, path = self.tmp / "host.dwg", self.tmp / "saved.dwg", self.tmp / "ops.json"
        path.write_text(json.dumps({"ops": ops}), encoding="utf-8")
        report = _run_writer([source, output, "AC1018", path])
        core_views._cbl_free_dwg_save_local_validate_v1(source, output, None, ops, report)
        before = self.read()
        shutil.copy(output, source)
        self.show("host.dwg")
        after = self.read()
        self.assertEqual(sorted(after["model"]), ["blockref", "blockref", "line", "line"])
        self.assertEqual((after["refs"], after["sheet"]), (before["refs"], before["sheet"]))


class CadExternalReferencePageTests(SimpleTestCase):
    """What showing references must not do to the open drawing."""

    def script(self):
        html = _html()
        script = html[html.index('<script id="CBL_XREF_V1_SCRIPT">'):]
        return html, script[:script.index("</script>")]

    def test_the_references_belong_to_the_open_drawing(self):
        html, _ = self.script()
        keys = html[html.index("CBL_FREE_DWG_DOCUMENT_KEYS_V1=["):]
        self.assertIn("'CBL_FREE_DWG_XREFS_V1'", keys[:keys.index("]")])
        self.assertEqual(html.count("window.CBL_FREE_DWG_SHEETS_V1=window.cblNewSheetsV1?window.cblNewSheetsV1():null;"), html.count("window.CBL_FREE_DWG_SHEETS_V1=window.cblNewSheetsV1?window.cblNewSheetsV1():null;window.CBL_FREE_DWG_XREFS_V1=null;"))

    def test_reading_a_reference_does_not_use_the_open_drawing(self):
        # parseDXF puts the layers of what it reads into the open drawing.
        _, script = self.script()
        self.assertNotIn("parseDXF(", script)
        self.assertIn("'layers','CBL_CAD_TEXT_STYLES_V1','CBL_CAD_DIM_STYLES_V1','CBL_DWG_COLOR_INTEGRITY_V1','CBL_DWG_ORIGINAL_FIDELITY_AUDIT_V1'", script)

    def test_every_picture_of_the_model_has_the_references_under_it(self):
        html, _ = self.script()
        self.assertEqual(html.count("window.cblXrefV1.paint()"), 3)
        self.assertNotIn("xrefs.forEach(", html)


class CadRedrawTests(SimpleTestCase):
    """Two faults of the page that changed or hid what was drawn."""

    def test_a_redraw_request_is_not_dropped(self):
        # The overlay and the router ended up calling each other, and nothing was drawn.
        html = _html()
        at = html.index("if (state.forwardingOld) {")
        self.assertIn("cblRafScheduleV1();", html[at:at + 300])

    def test_what_the_user_drew_is_not_cleaned(self):
        # A sweep in the first seconds made one line of a text of several lines.
        html = _html()
        sweep = html[html.index("function postImportSweep("):]
        self.assertNotIn("cleanActiveShapes(", sweep[:sweep.index("function boot(")])
