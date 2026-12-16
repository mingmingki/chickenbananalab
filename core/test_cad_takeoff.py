import json
import subprocess
from unittest import skipUnless

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _html


def _between(html, start_marker, end_marker):
    start = html.index(start_marker)
    return html[start:html.index(end_marker, start)]


HARNESS = """
globalThis.window = globalThis;
globalThis.document = {getElementById: function(){ return null; }, querySelector: function(){ return null; },
                       querySelectorAll: function(){ return []; }};
var commands = [];
window.execCmd = function(v){ commands.push(v); return 'base'; };
%(helpers)s
%(module)s
var runs = 0, realRun = window.cblTakeoffV1Run;
window.cblTakeoffV1Run = function(){ runs++; var r = realRun(); window.lastRun = r; return r; };
var cases = %(cases)s;
var out = cases.map(function(c){
  var res = window.cblTakeoffV1Compute(c.shapes, c.ctx);
  return {res: res, csv: c.csv ? window.cblTakeoffV1Csv(res) : null};
});
window.shapes = [{type: 'line', layId: 1, x1: 0, y1: 0, x2: 5, y2: 0}];
window.layers = [{id: 1, name: '0', visible: true}];
window.execCmd('qto');
var passed = window.execCmd('LINE');
process.stdout.write(JSON.stringify({cases: out, runs: runs, qto: window.lastRun && window.lastRun.objects,
                                     passed: passed, commands: commands}));
"""

LAYERS = [
    {"id": 1, "name": "0", "visible": True},
    {"id": 2, "name": "WALL", "visible": True},
    {"id": 3, "name": "SLAB", "visible": True},
    {"id": 4, "name": "COL", "visible": True},
    {"id": 5, "name": "HIDDEN", "visible": False},
    {"id": 6, "name": "FROZEN", "visible": True, "frozen": True},
]


def _rect_pts(x, y, w, h):
    return [{"x": x, "y": y}, {"x": x + w, "y": y}, {"x": x + w, "y": y + h}, {"x": x, "y": y + h}]


@skipUnless(NODE, "node is required")
class CadTakeoffTests(SimpleTestCase):
    """The CAD editor's 물량 집계: layer lengths and net areas, block counts, CSV."""

    def run_cases(self, cases):
        html = _html()
        helpers = _between(html, "// ===== BOUNDING BOX =====", "function getBB(s){")
        module = _between(html, "// CBL_TAKEOFF_V1_MODULE_START", "// CBL_TAKEOFF_V1_MODULE_END")
        script = HARNESS % {"helpers": helpers, "module": module, "cases": json.dumps(cases)}
        run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def compute(self, shapes, **ctx):
        ctx.setdefault("layers", LAYERS)
        ctx.setdefault("units", "mm")
        ctx.setdefault("visibleOnly", True)
        return self.run_cases([{"shapes": shapes, "ctx": ctx}])["cases"][0]["res"]

    def layer(self, res, name):
        return next(row for row in res["layers"] if row["name"] == name)

    def test_lengths_by_layer_in_metres(self):
        res = self.compute([
            {"type": "line", "layId": 2, "x1": 0, "y1": 0, "x2": 10000, "y2": 0},
            {"type": "arc", "layId": 2, "cx": 0, "cy": 0, "r": 1000, "a1": 0, "a2": 3.141592653589793 / 2},
            {"type": "arc", "layId": 2, "cx": 0, "cy": 0, "r": 1000, "a1": 0, "a2": 2 * 3.141592653589793},
            {"type": "text", "layId": 2, "x": 0, "y": 0, "text": "W1"},
        ])
        wall = self.layer(res, "WALL")
        self.assertEqual(wall["count"], 4)
        quarter, full = 3.141592653589793 / 2, 2 * 3.141592653589793
        self.assertAlmostEqual(wall["length"], 10 + quarter + full, places=6)
        self.assertEqual(wall["closed"], 0)
        self.assertEqual(res["lengthUnit"], "m")
        self.assertEqual(res["areaUnit"], "m²")

    def test_opening_is_subtracted_and_a_copy_counts_once(self):
        slab = {"type": "polyline", "layId": 3, "closed": True, "pts": _rect_pts(0, 0, 10000, 5000)}
        res = self.compute([
            slab,
            dict(slab),  # the same outline drawn twice
            {"type": "polyline", "layId": 3, "closed": True, "pts": _rect_pts(2000, 2000, 1000, 1000)},
            {"type": "circle", "layId": 4, "cx": 0, "cy": 0, "r": 500},
        ])
        s = self.layer(res, "SLAB")
        self.assertEqual(s["closed"], 2)
        self.assertAlmostEqual(s["area"], 49.0, places=6)
        self.assertEqual(s["openings"], 1)
        self.assertAlmostEqual(s["openingArea"], 1.0, places=6)
        self.assertAlmostEqual(s["length"], 2 * 30 + 4, places=6)  # both copies are drawn lines
        self.assertAlmostEqual(self.layer(res, "COL")["area"], 3.141592653589793 * 0.25, places=6)

    def test_island_inside_an_opening_is_area_again(self):
        res = self.compute([
            {"type": "rect", "layId": 3, "x": 0, "y": 0, "w": 10000, "h": 10000},
            {"type": "rect", "layId": 3, "x": 2000, "y": 2000, "w": 6000, "h": 6000},
            {"type": "rect", "layId": 3, "x": 4000, "y": 4000, "w": 2000, "h": 2000},
        ])
        s = self.layer(res, "SLAB")
        self.assertEqual(s["openings"], 1)
        self.assertAlmostEqual(s["area"], 100 - 36 + 4, places=6)

    def test_polyline_back_on_its_start_and_bulges(self):
        res = self.compute([
            # open flag, last vertex on the first: a closed 2000 x 1000 outline
            {"type": "polyline", "layId": 3, "pts": _rect_pts(0, 0, 2000, 1000) + [{"x": 0, "y": 0}]},
            # a closed half disc of radius 1000: straight 2000 then a bulge of 1 (180°)
            {"type": "polyline", "layId": 4, "closed": True,
             "pts": [{"x": -1000, "y": 0, "bulge": 0}, {"x": 1000, "y": 0, "bulge": 1}]},
        ])
        self.assertAlmostEqual(self.layer(res, "SLAB")["area"], 2.0, places=6)
        col = self.layer(res, "COL")
        self.assertAlmostEqual(col["area"], 3.141592653589793 / 2, places=6)
        self.assertAlmostEqual(col["length"], 2 + 3.141592653589793, places=6)

    def test_hidden_and_frozen_layers_are_left_out_of_the_drawing(self):
        shapes = [
            {"type": "line", "layId": 2, "x1": 0, "y1": 0, "x2": 1000, "y2": 0},
            {"type": "line", "layId": 5, "x1": 0, "y1": 0, "x2": 1000, "y2": 0},
            {"type": "line", "layId": 6, "x1": 0, "y1": 0, "x2": 1000, "y2": 0},
        ]
        self.assertEqual([row["name"] for row in self.compute(shapes)["layers"]], ["WALL"])
        picked = self.compute(shapes, visibleOnly=False)
        self.assertEqual(sorted(row["name"] for row in picked["layers"]), ["FROZEN", "HIDDEN", "WALL"])

    def test_group_children_keep_their_layer(self):
        res = self.compute([{"type": "group", "layId": 2, "ch": [
            {"type": "line", "x1": 0, "y1": 0, "x2": 1000, "y2": 0},
            {"type": "line", "layId": 4, "x1": 0, "y1": 0, "x2": 2000, "y2": 0},
        ]}])
        self.assertAlmostEqual(self.layer(res, "WALL")["length"], 1.0)
        self.assertAlmostEqual(self.layer(res, "COL")["length"], 2.0)
        self.assertEqual(res["objects"], 2)

    def test_block_counts_with_arrays_and_nested_blocks(self):
        blocks = {
            "UNIT": {"shapes": [
                {"type": "blockref", "name": "DOOR", "x": 0, "y": 0},
                {"type": "blockref", "name": "DOOR", "x": 900, "y": 0},
                {"type": "blockref", "name": "BATH", "x": 0, "y": 0},
            ]},
            "BATH": {"shapes": [{"type": "blockref", "name": "DOOR", "x": 0, "y": 0}]},
            "LOOP": {"shapes": [{"type": "blockref", "name": "LOOP", "x": 0, "y": 0}]},
        }
        res = self.compute([
            {"type": "blockref", "layId": 1, "name": "UNIT", "x": 0, "y": 0},
            {"type": "blockref", "layId": 1, "name": "UNIT", "x": 9000, "y": 0},
            {"type": "blockref", "layId": 4, "name": "C1", "x": 0, "y": 0, "rows": 2, "cols": 3},
            {"type": "blockref", "layId": 1, "name": "DOOR", "x": 0, "y": 5000},
            {"type": "blockref", "layId": 1, "name": "LOOP", "x": 0, "y": 0},
        ], blocks=blocks)
        counts = {b["name"]: (b["count"], b["withNested"]) for b in res["blocks"]}
        self.assertEqual(counts["C1"], (6, 6))
        self.assertEqual(counts["UNIT"], (2, 2))
        self.assertEqual(counts["BATH"], (0, 2))
        self.assertEqual(counts["DOOR"], (1, 1 + 2 * (2 + 1)))
        self.assertEqual(counts["LOOP"][0], 1)  # a block inside itself stops, never loops
        self.assertEqual(res["blocks"][0]["name"], "DOOR")  # most first

    def test_display_copies_of_a_dwg_are_not_objects_but_give_nested_counts(self):
        def copy(path, block, layer=6, **extra):
            shape = {"type": "line", "layId": layer, "x1": 0, "y1": 0, "x2": 900, "y2": 0, "sourcePath": path,
                     "sourceHandle": path.split("/")[-1], "parentBlockName": block, "blockChild": True,
                     "rendererOnly": True, "displayOnly": True}
            shape.update(extra)
            return shape

        layers = LAYERS + [{"id": 7, "name": "DOOR", "visible": True}]
        drawing = [
            {"type": "blockref", "layId": 1, "name": "UNIT", "handle": "46", "x": 0, "y": 0},
            {"type": "blockref", "layId": 1, "name": "UNIT", "handle": "48", "x": 5000, "y": 0},
            {"type": "blockref", "layId": 1, "name": "DOOR", "handle": "4A", "x": 9000, "y": 0},
            # The loader's copies: insert handles / block handle / own handle.
            copy("46/3C/35/37", "DOOR", 7), copy("46/3C/35/38", "DOOR", 7),
            copy("46/3E/35/37", "DOOR", 7),
            copy("48/3C/35/37", "DOOR", 7), copy("48/3E/35/37", "DOOR", 7),
            copy("4A/35/37", "DOOR", 7),
            copy("46/30/51", "UNIT", 2),  # UNIT's own wall line
            # a dimension part inside the nested door: no handle of its own
            dict(copy("46/3C/D1", "DOOR", 7), sourceHandle=""),
            # a copy of something hidden away still belongs to its insert
            copy("48/3C/35/39", "DOOR", 5),
            # a copy whose insert is not in the drawing any more
            copy("99/3C/35/37", "DOOR", 7),
        ]
        res = self.compute(drawing, layers=layers)
        self.assertEqual(res["objects"], 3)
        self.assertEqual([row["name"] for row in res["layers"]], ["0"])
        counts = {b["name"]: (b["count"], b["withNested"]) for b in res["blocks"]}
        self.assertEqual(counts, {"UNIT": (2, 2), "DOOR": (1, 5)})

        picked = self.compute(drawing[:1], layers=layers, visibleOnly=False, children=drawing)
        counts = {b["name"]: (b["count"], b["withNested"]) for b in picked["blocks"]}
        self.assertEqual(counts, {"UNIT": (1, 1), "DOOR": (0, 2)})

    def test_units_and_scale(self):
        line = [{"type": "line", "layId": 2, "x1": 0, "y1": 0, "x2": 100, "y2": 0},
                {"type": "rect", "layId": 3, "x": 0, "y": 0, "w": 100, "h": 100}]
        cm = self.compute(line, units="cm")
        self.assertAlmostEqual(self.layer(cm, "WALL")["length"], 1.0)
        self.assertAlmostEqual(self.layer(cm, "SLAB")["area"], 1.0)
        scaled = self.compute(line, units="mm", scale=50)
        self.assertAlmostEqual(self.layer(scaled, "WALL")["length"], 5.0)
        self.assertAlmostEqual(self.layer(scaled, "SLAB")["area"], 25.0)
        inch = self.compute(line, units="in")
        self.assertAlmostEqual(self.layer(inch, "WALL")["length"], 2.54)
        unknown = self.compute(line, units="unitless")
        self.assertEqual(unknown["lengthUnit"], "unitless")
        self.assertAlmostEqual(self.layer(unknown, "WALL")["length"], 100.0)

    def test_csv_for_excel(self):
        out = self.run_cases([{"csv": True, "ctx": {"units": "mm", "visibleOnly": True, "layers": [
            {"id": 1, "name": "A,\"B\"", "visible": True}, {"id": 2, "name": "=CMD()", "visible": True}]},
            "shapes": [{"type": "line", "layId": 1, "x1": 0, "y1": 0, "x2": 1500, "y2": 0},
                       {"type": "blockref", "layId": 2, "name": "C1", "x": 0, "y": 0}]}])
        csv = out["cases"][0]["csv"]
        self.assertTrue(csv.startswith("﻿구분,이름,개수,블록 안 포함 개수,길이(m),"))
        lines = csv.lstrip("﻿").split("\r\n")
        self.assertIn('레이어,"A,""B""",1,,1.5,0,0,0,0', lines)
        self.assertIn("레이어,'=CMD(),1,,0,0,0,0,0", lines)
        self.assertEqual(lines[3:], ["블록,C1,1,1,,,,,", ""])

    def test_qto_command_runs_and_others_pass_through(self):
        out = self.run_cases([])
        self.assertEqual(out["runs"], 1)
        self.assertEqual(out["qto"], 1)
        self.assertEqual(out["passed"], "base")
        self.assertEqual(out["commands"], ["LINE"])

    def test_editor_offers_it(self):
        html = _html()
        self.assertIn('id="cblTakeoffBtnV1" onclick="cblTakeoffV1Open()"', html)
        self.assertIn('id="cblTakeoffResultV1"', html)
        self.assertIn('onclick="cblTakeoffV1ExportCsv()"', html)
        panel = _between(html, '<div class="pp" id="pp-calc">', 'id="pp-obj"')
        self.assertIn('id="cblTakeoffPanelV1"', panel)
