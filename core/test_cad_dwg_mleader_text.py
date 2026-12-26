import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase

from . import views as core_views
from .test_cad_dwg_mleader import MLEADER
from .test_cad_dwg_save_integrity import BUILD_OPS_HARNESS, NODE, _build_ops_source, _html
from .test_cad_dwg_text_validation import EXECUTABLE, _run_writer
from .test_cad_entity_display import _single_model_module
from .test_cad_owned_objects import _piece


def _between(html, start, end):
    at = html.index(start)
    return html[at:html.index(end, at)]


def _leader_drawing(path):
    """A block leader (centred number "12", block turned 30 degrees, red line)
    and a text leader (text green, line blue, turned 30 degrees, width 60)."""
    import ezdxf
    from ezdxf.enums import TextEntityAlignment
    from ezdxf.math import Vec2
    from ezdxf.render.mleader import BlockAlignment, ConnectionSide

    doc = ezdxf.new("R2018", setup=True)
    tag = doc.blocks.new("TAG")
    tag.add_circle((0, 0), 40)
    tag.add_attdef("NO", text="0", height=30).set_placement((0, 0), align=TextEntityAlignment.MIDDLE_CENTER)
    msp = doc.modelspace()
    block = msp.add_multileader_block("Standard")
    block.set_content(name="TAG", scale=2, alignment=BlockAlignment.center_extents)
    block.set_attribute("NO", "12")
    block.set_leader_properties(color=1)
    block.add_leader_line(ConnectionSide.left, [Vec2(-300, -200)])
    block.build(insert=Vec2(0, 0), rotation=30)
    text = msp.add_multileader_mtext("Standard")
    text.set_content("TURNED TEXT", color=3, char_height=10)
    text.set_leader_properties(color=5)
    text.add_leader_line(ConnectionSide.left, [Vec2(700, -200)])
    text.build(insert=Vec2(1000, 0), rotation=30)
    text.multileader.context.mtext.width = 60
    doc.saveas(path)


def _plain(text):
    return re.sub(r"\\U\+([0-9A-F]{4})", lambda m: chr(int(m[1], 16)), text)


class _LeaderFiles(SimpleTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cbl-mleader-text-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def tool(self, *args):
        run = subprocess.run([str(EXECUTABLE), *map(str, args)], capture_output=True, timeout=300)
        self.assertEqual(run.returncode, 0, run.stderr[-800:])
        return run

    def from_dxf(self):
        _leader_drawing(self.tmp / "made.dxf")
        dwg = self.tmp / "made.dwg"
        self.tool("--dwg-from-dxf", self.tmp / "made.dxf", dwg)
        return dwg


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadMultiLeaderTextWriterTests(_LeaderFiles):
    """Another text for a multileader, and block leaders through DXF.

    The editor could move a multileader but not change what it says, and a
    leader with a block (a numbered circle) was drawn without its block: the
    DXF the editor reads did not have it.  A DXF drawing lost it for good.
    """

    def leaders(self, dwg):
        import ezdxf

        dxf = self.tmp / (dwg.stem + "-read.dxf")
        self.tool("--dxf", dwg, dxf)
        doc = ezdxf.readfile(dxf)
        return doc, list(doc.modelspace().query("MULTILEADER"))

    def save(self, source, ops):
        path = self.tmp / "ops.json"
        path.write_text(json.dumps({"ops": ops}), encoding="utf-8")
        output = self.tmp / "saved.dwg"
        report = _run_writer([source, output, "AC1018", path])
        core_views._cbl_free_dwg_save_local_validate_v1(source, output, None, ops, report)
        return output

    def test_another_text_is_saved_where_the_editor_shows_it(self):
        _, before = self.leaders(MLEADER)
        text = next(x for x in before if x.context.mtext)
        # Moved and said anew in one save.
        ops = [{"type": "move", "handle": text.dxf.handle, "entity": "MULTILEADER", "delta": [10, 0, 0],
                "properties": {"leaderText": "기초 F2\n{T=600}", "leaderTextAt": [1010, 805, 0]}}]
        _, after = self.leaders(self.save(MLEADER, ops))
        saved = next(x for x in after if x.dxf.handle == text.dxf.handle)
        self.assertEqual(_plain(saved.context.mtext.default_content), "기초 F2\\P\\{T=600\\}")
        self.assertEqual([round(v, 6) for v in saved.context.mtext.insert], [1010, 805, 0])
        old, new = (x.context.leaders[0].last_leader_point for x in (text, saved))
        self.assertAlmostEqual(new.x - old.x, 10)

    def test_a_leader_without_text_is_refused(self):
        _, before = self.leaders(MLEADER)
        block = next(x for x in before if not x.context.mtext)
        path = self.tmp / "ops.json"
        path.write_text(json.dumps({"ops": [{"type": "set_properties", "handle": block.dxf.handle, "entity": "MULTILEADER",
                                             "properties": {"leaderText": "X"}}]}), encoding="utf-8")
        run = subprocess.run([str(EXECUTABLE), str(MLEADER), str(self.tmp / "no.dwg"), "AC1018", str(path)], capture_output=True, timeout=300)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(b"Update is not supported for MultiLeader", run.stderr + run.stdout)

    def test_the_block_of_a_leader_comes_through_dxf(self):
        doc, leaders = self.leaders(self.from_dxf())
        block, text = leaders
        shown = block.context.block
        self.assertEqual(next(r.dxf.name for r in doc.block_records if r.dxf.handle == shown.block_record_handle), "TAG")
        self.assertEqual([round(v, 6) for v in shown.insert][:2], [0, 0])
        self.assertAlmostEqual(shown.rotation, 0.5235988, 6)
        self.assertEqual(round(shown.scale.x, 6), 2)
        self.assertEqual([a.text for a in block.block_attribs], ["12"])
        number = doc.blocks.get("TAG").query("ATTDEF").first
        self.assertEqual(number.dxf.handle, block.block_attribs[0].handle)
        self.assertEqual((number.dxf.halign, number.dxf.valign), (1, 2))
        # Its colours: a number (C3), by block (C1).
        self.assertEqual(block.dxf.leader_line_color & 0xFFFFFFFF, 0xC3000001)
        self.assertEqual(shown.color & 0xFFFFFFFF, 0xC1000000)
        self.assertEqual(text.context.mtext.color & 0xFFFFFFFF, 0xC3000003)
        self.assertAlmostEqual(text.context.mtext.rotation, 0.5235988, 6)

    def test_the_number_and_colour_of_a_block_leader_are_saved(self):
        source = self.from_dxf()
        _, (block, _) = self.leaders(source)
        ops = [{"type": "set_properties", "handle": block.dxf.handle, "entity": "MULTILEADER",
                "properties": {"leaderAttributes": {block.block_attribs[0].handle: "A-7"}, "aci": 4, "trueColor": None}}]
        _, (saved, _) = self.leaders(self.save(source, ops))
        self.assertEqual([a.text for a in saved.block_attribs], ["A-7"])
        self.assertEqual(saved.dxf.color, 4)
        # The line has no colour of its own any more.
        self.assertEqual(saved.dxf.leader_line_color & 0xFFFFFFFF, 0xC1000000)

    def test_a_new_mtext_has_its_side_width_and_spacing(self):
        import ezdxf

        op = {"type": "add_mtext", "layer": "0", "text": "A\\PB", "insert": [5, 6, 0], "height": 3, "rotation": 0,
              "attachment": 3, "width": 40, "lineSpacing": 1.5}
        saved = self.save(MLEADER, [op])
        dxf = self.tmp / "new.dxf"
        self.tool("--dxf", saved, dxf)
        text = ezdxf.readfile(dxf).modelspace().query("MTEXT").first
        self.assertEqual((text.dxf.attachment_point, text.dxf.width, text.dxf.line_spacing_factor), (3, 40, 1.5))
        self.assertEqual(tuple(text.dxf.insert)[:2], (5, 6))


DISPLAY_HARNESS = """
var window = globalThis; window.CBL_DXF_SINGLE_MODEL_IMPORT_V1 = true;
var document = {querySelector: () => null, querySelectorAll: () => [], getElementById: () => null,
                addEventListener: () => {}, createElement: () => ({style: {}, appendChild(){}, setAttribute(){}})};
window.addEventListener = () => {};
console.log = () => {};
const cblTextFontFamilyV1 = () => '', cblTextStyleGetV1 = () => null;
%(texts)s
%(module)s
const parsed = window.cblParseDxfSingleModelV1(require('fs').readFileSync(process.argv[2], 'utf8'));
process.stdout.write(JSON.stringify(parsed.shapes));
"""


@skipUnless(NODE and EXECUTABLE is not None, "node and the ACadSharp runtime are required")
class CadMultiLeaderDisplayTests(_LeaderFiles):
    def shapes(self):
        dxf = self.tmp / "shown.dxf"
        self.tool("--dxf", self.from_dxf(), dxf)
        script, html = self.tmp / "display.js", _html()
        script.write_text(DISPLAY_HARNESS % {"module": _single_model_module(html), "texts": _between(html, "function cblTextRunsV1(line){", "// An MTEXT held by its middle")}, encoding="utf-8")
        run = subprocess.run([NODE, str(script), str(dxf)], capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def test_the_block_its_number_and_the_colours_are_drawn(self):
        shapes = self.shapes()
        circle = next(s for s in shapes if s["type"] == "circle")
        self.assertEqual([round(circle[k], 6) for k in ("cx", "cy", "r")], [0, 0, 80])
        number = next(s for s in shapes if s.get("text") == "12")
        self.assertEqual((number["cblTextAlign"], number["cblTextBaseline"], number["size"]), ("center", "middle", 60))
        self.assertAlmostEqual(number["rot"], 0.5235988, 6)
        self.assertTrue(number["cblLeaderAttrV1"])
        self.assertEqual({s["cblOwnerTypeV1"] for s in shapes}, {"MULTILEADER"})
        text = next(s for s in shapes if s.get("text") == "TURNED TEXT")
        self.assertEqual((text["cblWrapV1"], text["stroke"].lower()), (60, "#00ff00"))
        self.assertAlmostEqual(text["rot"], 0.5235988, 6)
        lines = {s["ownerSourceHandle"]: s["stroke"].lower() for s in shapes if s.get("rawDxfType") == "LWPOLYLINE"}
        self.assertEqual(lines[circle["ownerSourceHandle"]], "#ff0000")
        self.assertEqual(lines[text["ownerSourceHandle"]], "#0000ff")


def _leader(text="F1", x=20.0, extra=None):
    line = _piece("B1", "MULTILEADER", 1, {"type": "polyline", "closed": False, "pts": [{"x": 0, "y": 0}, {"x": 15, "y": 10}]})
    says = _piece("B1", "MULTILEADER", 2, {"type": "text", "x": x, "y": 6.0, "text": text, "size": 4, "rot": 0, "tw": 5.6,
                                           "rawDxfType": "MTEXT", "cblMTextAnchorV1": [0, 1], "cblLeaderAttachV1": [1, 1]})
    says.update(extra or {})
    return [line, says]


@skipUnless(NODE, "node is required to execute the CAD save helpers")
class CadMultiLeaderTextEditTests(SimpleTestCase):
    def test_an_edited_text_is_a_property_of_the_leader(self):
        edited = {"cblLeaderTextEditedV1": True, "text": "F2\n둘째"}
        moved = _leader(extra=dict(edited, x=30.0))
        for q in moved[0]["pts"]:
            q["x"] += 10
        number = {"cblLeaderAttachV1": None, "cblLeaderAttrV1": "A2"}
        cases = {
            "said": {"base": _leader(), "shapes": _leader(extra=edited)},
            "said_and_moved": {"base": _leader(), "shapes": moved},
            "number": {"base": _leader(extra=number), "shapes": _leader(extra=dict(number, cblLeaderTextEditedV1=True, text="7"))},
            "same": {"base": _leader(), "shapes": _leader(extra={"cblLeaderTextEditedV1": True})},
        }
        script = BUILD_OPS_HARNESS % {"helpers": _build_ops_source(_html()), "cases": json.dumps(cases)}
        run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        out = json.loads(run.stdout)
        said, = out["said"]["ops"]
        self.assertEqual((said["type"], said["handle"], said["properties"]),
                         ("set_properties", "B1", {"leaderText": "F2\n둘째", "leaderTextAt": [20, 10, 0]}))
        both, = out["said_and_moved"]["ops"]
        self.assertEqual((both["type"], both["delta"], both["properties"]["leaderTextAt"]), ("move", [10, 0, 0], [30, 10, 0]))
        number, = out["number"]["ops"]
        self.assertEqual(number["properties"], {"leaderAttributes": {"A2": "7"}})
        self.assertEqual(out["same"]["ops"], [])

    def test_the_side_and_line_the_leader_meets_stay(self):
        html = _html()
        script = "\n".join([
            "let shapes = []; const cblBlockKeyV1 = s => s.ownerSourceHandle, cblTextFontFamilyV1 = () => '', cblTextStyleGetV1 = () => null;",
            _between(html, "function cblTextRunsV1(line){", "// An MTEXT held by its middle"),
            _between(html, "function cblSetTextV1(s,txt,size){", "function tedUpdateSz(){"),
            "const out = {};",
            "for (const [name, c] of Object.entries(CASES)) { shapes = c; const t = c.find(s => s.type === 'text'); cblSetLeaderTextV1(t, 'ABCD\\nEF\\nGH');"
            " const w = 4 * 4 * 0.6, x0 = t.x + t.cblMTextAnchorV1[0] * (t.tw - w); out[name] = [x0, x0 + w, t.y + 4].map(v => Math.round(v * 1e6) / 1e6); }",
            "process.stdout.write(JSON.stringify(out));",
        ])
        # Two characters: 4.8 wide.  A left one starts at 20, a right one ends at -5.
        right = {"x": -5 - 5.6, "cblMTextAnchorV1": [1, 1]}
        cases = {
            "left_first_line": _leader(),
            "left_middle": _leader(extra={"cblLeaderAttachV1": [2, 1]}),
            "left_last_line": _leader(extra={"cblLeaderAttachV1": [4, 1]}),
            "right": _leader(extra=right),
        }
        run = subprocess.run([NODE, "-e", script.replace("CASES", json.dumps(cases))], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        out = json.loads(run.stdout)
        # Two more lines are 2 * 4 * 5 / 3 higher: below, half above, or all above.
        more = 2 * 4 * 5 / 3
        self.assertEqual(out["left_first_line"], [20, 29.6, 10])
        self.assertEqual(out["left_middle"], [20, 29.6, round(10 + more / 2, 6)])
        self.assertEqual(out["left_last_line"], [20, 29.6, round(10 + more, 6)])
        self.assertEqual(out["right"], [-14.6, -5, 10])
