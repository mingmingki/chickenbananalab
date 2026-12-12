import json
import re
import subprocess
from unittest import skipUnless

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _editor_function, _html

INPUT_HARNESS = """
var shapes = [], sel = [], styl = {stroke: '#ffffff'}, actLay = 1, vScale = 1, polyPts = [];
var drawing = false, startPt = null, tool = %(tool)s, orthoOn = false, mp = {x: 0, y: 0}, hint = '', saves = 0;
var cblLineChainV1 = [], cblLineShapesV1 = [];
function saveH(){ saves++; } function updUI(){} function render(){} function setHint(m){ hint = m; } function requestAnimationFrame(){}
function dst(a, b){ return Math.hypot(a.x - b.x, a.y - b.y); }
function toW(x, y){ return {x: x, y: y}; }
var window = {};
%(helpers)s
process.stdout.write(JSON.stringify((function(){ %(body)s })()));
"""

INPUT_HELPERS = [
    "function finishShape(a,b){",
    "function cblParsePointInputV1(text,ref,cursor,ortho){",
    "function cblLineSegmentToV1(ep){",
    "function cblLineEndV1(){",
    "function cblCommandPointInputV1(val){",
]

VIEW_HARNESS = """
var vScale = 1, vOff = {x: 0, y: 0}, cvs = {width: 1000, height: 500}, hint = '', shapes = %(shapes)s;
var document = {getElementById: function(){ return null; }};
function render(){} function setHint(m){ hint = m; }
function getBB(s){ return {x: s.x, y: s.y, w: s.w || 0, h: s.h || 0}; }
function cblZoomLabelV1(s){ return String(s); }
%(helpers)s
process.stdout.write(JSON.stringify((function(){ %(body)s })()));
"""

VIEW_HELPERS = ["function cblDxfActiveViewV1(dxf){", "function cblZoomToSavedViewV1(view){"]

DXF_WITH_VIEW = "\n".join([
    "0", "SECTION", "2", "TABLES",
    "0", "TABLE", "2", "VPORT", "70", "1",
    "0", "VPORT", "2", "*Active", "70", "0", "10", "0.0", "20", "0.0", "11", "1.0", "21", "1.0",
    "12", "12274.27", "22", "22814.5", "40", "5691.05", "41", "2.19",
    "0", "ENDTAB", "0", "ENDSEC",
    "0", "SECTION", "2", "ENTITIES", "0", "ENDSEC", "0", "EOF",
])


def _run(harness, helpers, body, **values):
    html = _html()
    source = "\n".join(_editor_function(html, sig) for sig in helpers)
    script = harness % dict(values, helpers=source, body=body)
    run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
    if run.returncode != 0:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout)


class CadStartLayerTests(SimpleTestCase):
    """A new drawing starts on AutoCAD's layer "0" in white (ACI 7)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.html = _html()

    def test_the_first_layer_is_0_and_white(self):
        first = re.search(r"var layers=\[(\{[^\]]*\})\];", self.html)
        self.assertIsNotNone(first)
        self.assertIn("name:'0'", first.group(1))
        self.assertIn("color:'#ffffff'", first.group(1))

    def test_no_editor_path_creates_the_old_blue_default_layer(self):
        self.assertNotIn("name:'기본'", self.html)
        self.assertNotIn('name: "기본"', self.html)
        self.assertNotIn("l.name = '기본'", self.html)
        self.assertNotIn("CBL_FREE_DWG_ORIGINAL_LAYER_NAMES=['기본']", self.html)
        self.assertNotRegex(self.html, r"name:'0',\s*visible:true,locked:false,color:'#3b82f6'")

    def test_new_free_drawing_treats_layer_0_as_existing(self):
        # The DWG writer's new document already has layer "0": no create_layer for it.
        self.assertIn("CBL_FREE_DWG_ORIGINAL_LAYER_NAMES=['0']", self.html)


@skipUnless(NODE, "node is required to execute the CAD editor helpers")
class CadPointInputTests(SimpleTestCase):
    """Points typed on the command line, as in AutoCAD."""

    def parse(self, text, ref=None, cursor=None, ortho=False):
        return _run(INPUT_HARNESS, INPUT_HELPERS, "return cblParsePointInputV1(%s,%s,%s,%s);" % (
            json.dumps(text), json.dumps(ref), json.dumps(cursor), json.dumps(ortho)), tool="'line'")

    def assertPoint(self, point, x, y):
        self.assertIsNotNone(point)
        self.assertAlmostEqual(point["x"], x, places=6)
        self.assertAlmostEqual(point["y"], y, places=6)

    def test_absolute_relative_and_polar_points(self):
        ref = {"x": 100, "y": 200}
        self.assertPoint(self.parse("10000,20000"), 10000, 20000)
        self.assertPoint(self.parse(" -5.5 , 7 "), -5.5, 7)
        self.assertPoint(self.parse("1,2,3"), 1, 2)
        self.assertPoint(self.parse("@1000,0", ref), 1100, 200)
        self.assertPoint(self.parse("@300<90", ref), 100, 500)
        self.assertPoint(self.parse("300<180", ref), -200, 200)

    def test_a_distance_follows_the_cursor_and_ortho(self):
        ref, cursor = {"x": 0, "y": 0}, {"x": 10, "y": 9}
        self.assertPoint(self.parse("500", ref, cursor), 500 * 10 / (181 ** 0.5), 500 * 9 / (181 ** 0.5))
        self.assertPoint(self.parse("500", ref, cursor, True), 500, 0)

    def test_text_that_is_not_a_point_is_left_to_the_commands(self):
        ref = {"x": 0, "y": 0}
        for text in ("L", "C", "U", "ZA", "", "1,2,3,4", "a,b", "@1000,0", "500", "300<0"):
            # Relative input and distances need a reference point.
            self.assertIsNone(self.parse(text), text)
        self.assertIsNone(self.parse("-5", ref, {"x": 1, "y": 0}))
        self.assertIsNone(self.parse("C", ref, {"x": 1, "y": 0}))


@skipUnless(NODE, "node is required to execute the CAD editor helpers")
class CadLineCommandTests(SimpleTestCase):
    """LINE keeps drawing from the last point until Enter/Esc; C closes, U takes one back."""

    def run_line(self, body, tool="line"):
        return _run(INPUT_HARNESS, INPUT_HELPERS, body, tool=json.dumps(tool))

    def segments(self, result):
        return [[round(v, 6) for v in seg] for seg in result["segments"]]

    def test_typed_points_draw_a_chain_and_close(self):
        result = self.run_line("""
            ['0,0', '@1000,0', '@0,500', '@300<180', 'U', 'C'].forEach(function(v){ cblCommandPointInputV1(v); });
            return {segments: shapes.map(function(s){ return [s.x1, s.y1, s.x2, s.y2]; }), drawing: drawing,
                    chain: cblLineChainV1.length, layer: shapes.map(function(s){ return s.layId; })};
        """)
        self.assertEqual(self.segments(result), [[0, 0, 1000, 0], [1000, 0, 1000, 500], [1000, 500, 0, 0]])
        self.assertFalse(result["drawing"])
        self.assertEqual(result["chain"], 0)
        self.assertEqual(result["layer"], [1, 1, 1])

    def test_u_takes_back_only_the_last_segment(self):
        result = self.run_line("""
            ['0,0', '@10,0', '@0,10', '@-10,0', 'U', 'U'].forEach(function(v){ cblCommandPointInputV1(v); });
            return {segments: shapes.map(function(s){ return [s.x1, s.y1, s.x2, s.y2]; }), start: startPt, drawing: drawing};
        """)
        self.assertEqual(self.segments(result), [[0, 0, 10, 0]])
        self.assertEqual(result["start"], {"x": 10, "y": 0})
        self.assertTrue(result["drawing"])

    def test_close_needs_two_segments_and_does_not_start_circle(self):
        result = self.run_line("""
            var handled = ['0,0', '@10,0', 'C'].map(function(v){ return cblCommandPointInputV1(v); });
            return {handled: handled, tool: tool, count: shapes.length, drawing: drawing};
        """)
        self.assertEqual(result["handled"], [True, True, True])
        self.assertEqual(result["tool"], "line")
        self.assertEqual(result["count"], 1)
        self.assertTrue(result["drawing"])

    def test_end_stops_the_chain(self):
        result = self.run_line("""
            ['5,5', '@1,0'].forEach(function(v){ cblCommandPointInputV1(v); });
            cblLineEndV1();
            var after = cblCommandPointInputV1('@1,0');
            return {count: shapes.length, drawing: drawing, start: startPt, relativeWithoutStart: after, hint: hint};
        """)
        self.assertEqual(result["count"], 1)
        self.assertFalse(result["drawing"])
        self.assertIsNone(result["start"])
        self.assertFalse(result["relativeWithoutStart"])

    def test_a_zero_length_segment_is_ignored(self):
        result = self.run_line("""
            ['0,0', '0,0', '@0,0'].forEach(function(v){ cblCommandPointInputV1(v); });
            return {count: shapes.length, drawing: drawing};
        """)
        self.assertEqual(result["count"], 0)
        self.assertTrue(result["drawing"])

    def test_circle_and_rectangle_take_typed_points(self):
        circle = self.run_line("""
            ['12000,21500', '500'].forEach(function(v){ cblCommandPointInputV1(v); });
            return shapes;
        """, tool="circle")
        self.assertEqual([(s["type"], s["cx"], s["cy"], round(s["r"], 6)) for s in circle], [("circle", 12000, 21500, 500)])
        rect = self.run_line("""
            ['100,100', '@300,200'].forEach(function(v){ cblCommandPointInputV1(v); });
            return shapes;
        """, tool="rect")
        self.assertEqual([(s["type"], s["x"], s["y"], s["w"], s["h"]) for s in rect], [("rect", 100, 100, 300, 200)])

    def test_mouse_clicks_keep_the_line_going(self):
        html = _html()
        self.assertIn("if(tool==='line'){cblLineSegmentToV1(cur6);render();}else{finishShape(startPt,cur6);drawing=false;startPt=null;}", html)
        # Enter or Space on an empty command line ends LINE, as in AutoCAD.
        self.assertIn("else if(tool==='line'&&drawing)cblLineEndV1();", html)
        self.assertIn("else if(!cmdBuf&&tool==='line'&&drawing){e.preventDefault();cblLineEndV1();}", html)


@skipUnless(NODE, "node is required to execute the CAD editor helpers")
class CadSavedViewTests(SimpleTestCase):
    """A drawing opens at the view AutoCAD saved with it (VPORT *Active)."""

    def run_view(self, body, shapes=()):
        return _run(VIEW_HARNESS, VIEW_HELPERS, body, shapes=json.dumps(list(shapes)))

    def test_active_view_is_read_from_the_tables(self):
        view = self.run_view("return cblDxfActiveViewV1(%s);" % json.dumps(DXF_WITH_VIEW))
        self.assertEqual(view, {"cx": 12274.27, "cy": 22814.5, "h": 5691.05, "aspect": 2.19})

    def test_missing_or_broken_views_are_ignored(self):
        self.assertIsNone(self.run_view("return cblDxfActiveViewV1('');"))
        no_tables = "0\nSECTION\n2\nENTITIES\n0\nENDSEC\n0\nEOF"
        self.assertIsNone(self.run_view("return cblDxfActiveViewV1(%s);" % json.dumps(no_tables)))
        flat = DXF_WITH_VIEW.replace("40\n5691.05", "40\n0")
        self.assertIsNone(self.run_view("return cblDxfActiveViewV1(%s);" % json.dumps(flat)))

    def test_the_view_is_used_when_the_drawing_is_in_it(self):
        shapes = [{"x": 12000 + i, "y": 22000, "w": 10, "h": 10} for i in range(50)]
        shapes.append({"x": -356938, "y": -271580})
        result = self.run_view("""
            var ok = cblZoomToSavedViewV1({cx: 12274.27, cy: 22814.5, h: 5691.05, aspect: 2.19});
            return {ok: ok, vScale: vScale, vOff: vOff, hint: hint};
        """, shapes)
        self.assertTrue(result["ok"])
        # 1000x500 screen, 12466x5691 window: the width decides the scale.
        self.assertAlmostEqual(result["vScale"], 1000 / (5691.05 * 2.19), places=9)
        self.assertAlmostEqual(result["vOff"]["x"], 500 - 12274.27 * result["vScale"], places=6)
        self.assertAlmostEqual(result["vOff"]["y"], 22814.5 * result["vScale"], places=6)

    def test_an_empty_saved_view_falls_back_to_zoom_extents(self):
        shapes = [{"x": 0, "y": 0, "w": 10, "h": 10}]
        result = self.run_view("""
            var ok = cblZoomToSavedViewV1({cx: 900000, cy: 900000, h: 10, aspect: 1});
            return {ok: ok, vScale: vScale};
        """, shapes)
        self.assertFalse(result["ok"])
        self.assertEqual(result["vScale"], 1)

    def test_open_uses_the_saved_view_before_zoom_extents(self):
        html = _html()
        self.assertIn("var cblSavedViewV1 = typeof cblDxfActiveViewV1 === 'function' ? cblDxfActiveViewV1(result && result.dxf) : null;", html)
        self.assertIn("if (!(cblSavedViewV1 && typeof cblZoomToSavedViewV1 === 'function' && cblZoomToSavedViewV1(cblSavedViewV1)) && typeof zoomFit === 'function') zoomFit();", html)


class CadDocumentTabCloseTests(SimpleTestCase):
    """Closing a drawing tab asks first when it has unsaved changes, like AutoCAD CLOSE."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        html = _html()
        start = html.index("  function closeTab(id){")
        cls.close = html[start:html.index("  function openNewTab(){", start)]
        cls.html = html

    def test_close_goes_through_the_unsaved_changes_question(self):
        self.assertIn("if (id !== activeId) switchTab(id);", self.close)
        self.assertIn("window.cblFreeBrowserConfirmCloseV1(go)", self.close)
        self.assertIn("window.cblIsDocumentDirtyV1()", self.close)
        self.assertIn("window.cblFreeBrowserConfirmCloseV1=function(action){return dirty()?dialog('close',function(){action();}):action();};", self.html)

    def test_the_question_offers_save_and_close(self):
        self.assertIn("kind==='close'?'닫기'", self.html)
        self.assertIn("if(kind==='new'||kind==='close'){status.inFlight=false;closeDialog();action(ev);return;}", self.html)

    def test_the_last_tab_becomes_a_new_drawing(self):
        self.assertNotIn("마지막 도면 탭은 닫을 수 없습니다", self.close)
        self.assertIn("var st = blankState('untitled.wcd');", self.close)
