"""The plane geometry behind TRIM, EXTEND, FILLET, JOIN, BREAK and the area finder."""
import json
import math
import subprocess
from unittest import skipUnless

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _html

HARNESS = """
var window = {};
%(geometry)s
var G = window.cblGeomV2;
function L(x1, y1, x2, y2){ return {type: 'line', x1: x1, y1: y1, x2: x2, y2: y2}; }
function C(cx, cy, r){ return {type: 'circle', cx: cx, cy: cy, r: r}; }
function PL(pts, closed){ return {type: 'polyline', closed: !!closed, pts: pts.map(function(p){ return p[2] ? {x: p[0], y: p[1], bulge: p[2]} : {x: p[0], y: p[1]}; })}; }
function P(s){ return G.pathOf(s); }
function segs(){ return [].concat.apply([], [].map.call(arguments, function(s){ return P(s).segs; })); }
function box(x, y, w, h){ return [L(x, y, x+w, y), L(x+w, y, x+w, y+h), L(x+w, y+h, x, y+h), L(x, y+h, x, y)]; }
function area(shapes, x, y){ var r = G.region(G.net(segs.apply(null, shapes), 1e-3), {x: x, y: y}); return r && [r.area, r.holes.length]; }
process.stdout.write(JSON.stringify((function(){ %(body)s })(), function(k, v){ return typeof v === 'number' ? Math.round(v*1e6)/1e6 || 0 : v; }));
"""


def geometry_source(html):
    """The two modules that hang the geometry on the window, as the page has them."""
    begin = html.rindex("(function(root){", 0, html.index("root.cblGeomV2="))
    middle = html.index("var G=root.cblGeomV2", begin)
    end = html.index("\n})(", middle)
    return html[begin:html.index("\n", end + 1)]


@skipUnless(NODE, "node is required to execute the CAD geometry")
class CadGeometryCommandTests(SimpleTestCase):
    def run_js(self, body):
        run = subprocess.run([NODE, "-e", HARNESS % {"geometry": geometry_source(_html()), "body": body}],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def test_trim_takes_the_piece_between_two_crossings(self):
        kept, missed = self.run_js("""
            var cut = segs(L(20,-5,20,5), L(60,-5,60,5));
            return [G.trim(P(L(0,0,100,0)), cut, {x:40,y:1}).keep.map(function(k){ return G.geometryOf('line', k); }),
                    G.trim(P(L(0,0,100,0)), segs(L(20,5,20,9)), {x:5,y:0})];
        """)
        self.assertEqual([(k["x1"], k["x2"]) for k in kept], [(0, 20), (60, 100)])
        self.assertIsNone(missed)  # the other line does not reach this one

    def test_trimmed_circle_becomes_an_arc(self):
        arc = self.run_js("return G.geometryOf('circle', G.trim(P(C(0,0,10)), segs(L(6,-20,6,20)), {x:10,y:0}).keep[0]);")
        self.assertEqual(arc["type"], "arc")
        self.assertAlmostEqual(arc["a1"], math.acos(0.6), places=5)
        self.assertAlmostEqual(arc["a2"], 2 * math.pi - math.acos(0.6), places=5)

    def test_trimmed_polyline_keeps_its_arc(self):
        poly = self.run_js("return G.geometryOf('polyline', G.trim(P(PL([[0,0],[40,0,1],[40,20],[0,20]])), segs(L(20,-5,20,5)), {x:10,y:0}).keep[0]);")
        self.assertEqual(poly["pts"], [{"x": 20, "y": 0}, {"x": 40, "y": 0, "bulge": 1}, {"x": 40, "y": 20}, {"x": 0, "y": 20}])

    def test_extend_reaches_the_nearest_line(self):
        line, arc, none = self.run_js("""
            var e = G.extend(P(L(0,0,50,0)), segs(L(80,-5,80,5), L(60,-5,60,5), L(-9,-5,-9,5)), {x:45,y:0});
            var a = G.extend(P({type:'arc',cx:0,cy:0,r:10,a1:0,a2:Math.PI/2}), segs(L(-20,0,-5,0)), {x:0,y:10});
            return [G.geometryOf('line', e.segs), G.geometryOf('arc', a.segs), G.extend(P(L(0,0,50,0)), segs(L(80,5,80,15)), {x:45,y:0})];
        """)
        self.assertEqual([line["x1"], line["x2"]], [0, 60])
        self.assertAlmostEqual(arc["a2"], math.pi, places=5)
        self.assertIsNone(none)

    def test_fillet_and_chamfer_shorten_both_lines(self):
        a, b, arc, corner, too_big = self.run_js("""
            var A = segs(L(0,0,100,0))[0], B = segs(L(0,0,0,100))[0], p = {x:50,y:0}, q = {x:0,y:50}, f = G.fillet(A, B, 10, p, q);
            return [G.geometryOf('line', [G.kept(A, f.a)]), G.geometryOf('line', [G.kept(B, f.b)]), G.geometryOf('arc', [f.arc]),
                    G.geometryOf('line', [G.chamfer(A, B, 10, 20, p, q).arc]), G.fillet(A, B, 200, p, q).error];
        """)
        self.assertEqual([a["x1"], a["x2"], b["y1"], b["y2"]], [10, 100, 10, 100])
        self.assertEqual([arc["cx"], arc["cy"], arc["r"]], [10, 10, 10])
        self.assertEqual([corner["x1"], corner["y1"], corner["x2"], corner["y2"]], [10, 0, 0, 20])
        self.assertEqual(too_big, "radius")

    def test_join_makes_one_object_of_touching_ones(self):
        line, chain, closed = self.run_js("""
            var j = G.join([P(L(0,0,10,0)), P(L(20,0,30,0))]);
            var k = G.join([P(L(0,0,10,0)), P(L(20,20,10,0)), P(L(99,0,98,0))]);
            return [G.geometryOf('line', j.segs), k.used, G.join([P(L(0,0,10,0)), P(L(10,0,10,10)), P(L(10,10,0,0))]).closed];
        """)
        self.assertEqual([line["x1"], line["x2"]], [0, 30])
        self.assertEqual(chain, [0, 1])
        self.assertTrue(closed)

    def test_break_opens_a_gap(self):
        pieces = self.run_js("return G.breakPath(P(L(0,0,100,0)), {x:60,y:0}, {x:40,y:0}).map(function(k){ return G.geometryOf('line', k); });")
        self.assertEqual([(p["x1"], p["x2"]) for p in pieces], [(0, 40), (60, 100)])

    def test_area_around_a_point(self):
        room, outside, island, crossed, apart = self.run_js("""
            return [area(box(0,0,100,50), 10, 10), area(box(0,0,100,50), 200, 10),
                    area(box(0,0,100,100).concat([C(20,20,5)], box(40,40,40,40)), 5, 5),
                    // Walls that run past the corners and one across.
                    area([L(-20,0,120,0), L(100,-9,100,70), L(130,50,-9,50), L(0,60,0,-60), L(40,-5,40,55)], 50, 10),
                    // A gap in the outline: no area.
                    area(box(0,0,100,50).slice(1), 10, 10)];
        """)
        self.assertEqual(room, [5000, 0])
        self.assertIsNone(outside)
        self.assertAlmostEqual(island[0], 10000 - 25 * math.pi - 1600, places=4)
        self.assertEqual(island[1], 2)
        self.assertEqual(crossed, [3000, 0])
        self.assertIsNone(apart)
