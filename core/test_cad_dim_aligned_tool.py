import json
import subprocess
from unittest import skipUnless

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _editor_function, _html

# The part of the page that knows what a dimension looks like: from the list of
# dimension kinds to the function that writes its own value.
DIM_START = "var CBL_DIM_KINDS_V1="
DIM_END = "function cblDimValueTextV1(s){"

HARNESS = """
var shapes = [], actLay = 1, window = {}, styl = {stroke: '#fff', fill: 'none'};
var dimStyle = {arrowSz: 11, txtOff: 6, extOff: 5, precision: 0, scale: 1, arrowType: 'filled'};
function cblDefaultTextSizeV1(){ return 14; }
function fmtD(v, ds){ return v.toFixed(Number(ds && ds.precision) || 0); }
%(helpers)s
process.stdout.write(JSON.stringify((function(){ %(body)s })()));
"""


def dimension_source(html):
    end = html.index(DIM_END)
    return "\n".join([_editor_function(html, "function cblAngleNormRadV1(a){"),
                      html[html.index(DIM_START):end], _editor_function(html, DIM_END)])


@skipUnless(NODE, "node is required to execute the CAD editor helpers")
class CadDimensionShapeTests(SimpleTestCase):
    """One description of a dimension is drawn, picked, exploded and saved."""

    def run_js(self, body):
        script = HARNESS % {"helpers": dimension_source(_html()), "body": body}
        run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_aligned_dimension_line_lies_at_its_offset(self):
        left, right = self.run_js("""
            var at = function(off){ return cblDimSpanV1({type:'dimaligned',x1:0,y1:0,x2:100,y2:0,off:off}); };
            return [at(30), at(-45)];
        """)
        self.assertEqual([left["p"], left["q"], left["value"]], [{"x": 0, "y": 30}, {"x": 100, "y": 30}, 100])
        self.assertEqual([right["p"], right["q"]], [{"x": 0, "y": -45}, {"x": 100, "y": -45}])

    def test_linear_dimension_measures_along_its_axis(self):
        across, up, turned = self.run_js("""
            var d = {type:'dimlinear',x1:0,y1:0,x2:300,y2:400,off:50,offFromFirst:true};
            return ['h','v','r'].map(function(k){ return cblDimSpanV1(Object.assign({}, d, {dimType:k, dimRot:Math.atan2(400,300)})).value; });
        """)
        self.assertAlmostEqual(across, 300)
        self.assertAlmostEqual(up, 400)
        self.assertAlmostEqual(turned, 500)

    def test_box_covers_the_dimension_line_on_either_side(self):
        box = self.run_js("return [300,-300].map(function(off){"
                          "return cblDimBoxV1({type:'dimaligned',x1:0,y1:0,x2:100,y2:0,off:off,dimH:10}); });")
        # The extension lines start a little off the measured points.
        self.assertLessEqual(box[0]["y"], 3)
        self.assertGreaterEqual(box[0]["y"] + box[0]["h"], 300)
        self.assertLessEqual(box[1]["y"], -300)
        self.assertGreaterEqual(box[1]["y"] + box[1]["h"], -3)

    def test_number_reads_from_below_or_from_the_right(self):
        rot = self.run_js("""
            var turn = function(x, y){ return cblDimPartsV1({type:'dimaligned',x1:0,y1:0,x2:x,y2:y,off:20,dimH:10})
              .filter(function(q){ return q.type === 'text'; })[0]; };
            return [turn(100, 0), turn(-100, 0), turn(0, 100), turn(0, -100)].map(function(q){ return [q.text, Math.round(q.rot*180/Math.PI)]; });
        """)
        self.assertEqual(rot, [["100", 0], ["100", 0], ["100", 90], ["100", 90]])

    def test_own_text_may_hold_the_measured_value(self):
        text = self.run_js("return ['', '<> 이상', '문'].map(function(t){"
                           "return cblDimTextOfV1({type:'dimaligned', overrideText:t}, 1200); });")
        self.assertEqual(text, ["1200", "1200 이상", "문"])

    def test_mirroring_keeps_the_dimension_line_beside_the_object(self):
        span = self.run_js("""
            var s = {type:'dimaligned',x1:0,y1:0,x2:100,y2:0,off:30};
            cblMapOwnDimV1(s, function(p){ return {x:p.x, y:-p.y}; });
            return cblDimSpanV1(s);
        """)
        self.assertAlmostEqual(span["p"]["y"], -30)
        self.assertAlmostEqual(span["value"], 100)

    def test_radius_and_diameter_definitions(self):
        radius, diameter = self.run_js("""
            var s = {type:'dimradius',cx:10,cy:20,r:50,ang:0,d:25};
            return [cblDimDefinitionV1(s), cblDimDefinitionV1(Object.assign({}, s, {dia:true}))];
        """)
        self.assertEqual([radius["dimensionKind"], radius["measurement"], radius["definitionPoint"][:2], radius["vertex"][:2]],
                         ["radius", 50, [10, 20], [60, 20]])
        self.assertEqual([diameter["dimensionKind"], diameter["measurement"]], ["diameter", 100])
        self.assertAlmostEqual(diameter["definitionPoint"][0], -40)

    def test_exploded_dimension_is_plain_lines_and_text(self):
        parts = self.run_js("return cblDimAsShapesV1({type:'dimlinear',x1:0,y1:0,x2:1000,y2:0,off:100,dimType:'h',dimH:20});")
        self.assertEqual(sorted(q["type"] for q in parts), ["line", "line", "line", "polyline", "polyline", "text"])
        self.assertFalse([q for q in parts if "dimPart" in q or "cblDimensionText" in q])

    def test_buttons_and_commands_start_the_dimension_commands(self):
        html = _html()
        self.assertNotIn("dimaligned:'각도치수'", html)
        self.assertIn("dimaligned:'사선치수'", html)
        for old in ("cblDimAlignedClickV1", "startDimWorkflow", "drawDimPreview"):
            self.assertNotIn(old, html)
        tools = html[html.index("Object.assign(BY_TOOL,{"):]
        tools = tools[:tools.index("}")]
        for tool, command in (("dimlinear", "DLI"), ("dimaligned", "DAL"), ("dimangle2", "DAN"), ("dimradius", "DRA"),
                              ("dimdiameter", "DDI"), ("dimcontinue", "DCO"), ("dimbaseline", "DBA")):
            self.assertIn("%s:'%s'" % (tool, command), tools)


@skipUnless(NODE, "node is required to execute the CAD editor helpers")
class CadTextEditorPlacementTests(SimpleTestCase):
    """The text box stays inside the drawing area instead of being cut off at its edge."""

    def place(self, *args):
        html = _html()
        script = _editor_function(html, "function cblTextEditorPositionV1(x,y,boxW,boxH,areaW,areaH){") + \
            "\nprocess.stdout.write(JSON.stringify(cblTextEditorPositionV1(%s)));" % ",".join(str(a) for a in args)
        run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_box_near_the_right_edge_moves_left(self):
        self.assertEqual(self.place(539, 310, 539, 241, 715, 520), {"left": 168, "top": 242})

    def test_box_near_the_bottom_moves_up(self):
        self.assertEqual(self.place(100, 500, 300, 241, 715, 520), {"left": 100, "top": 271})

    def test_box_larger_than_the_area_starts_at_the_margin(self):
        self.assertEqual(self.place(300, 5, 900, 241, 715, 520), {"left": 8, "top": 10})

    def test_show_ted_uses_the_placement(self):
        body = _editor_function(_html(), "function showTed(wp,existing){")
        self.assertIn("cblTextEditorPositionV1(", body)
        self.assertLess(body.index("ed.classList.add('on')"), body.index("cblTextEditorPositionV1("))
