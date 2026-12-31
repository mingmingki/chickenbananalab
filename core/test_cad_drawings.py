"""Drawings taken out of the 3D model: what is seen from one side, and what a plane cuts.

The drawing tool itself runs in a browser; here only the plain calculation behind it.
"""
import json
import subprocess
from unittest import skipUnless

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _html
from .test_cad_geometry_commands import geometry_source
from .test_cad_small_building import module


@skipUnless(NODE, "node is required to execute the CAD page helpers")
class CadDrawingsOfTheModelTests(SimpleTestCase):
    def js(self, body):
        html = _html()
        source = "var window=globalThis;\n" + geometry_source(html) + "\n"
        source += "\n".join(module(html, n) for n in ("CBL_SOLID_V1", "CBL_FLAT_V1"))
        source += """
            var K=cblSolidV1,F=cblFlatV1,FRONT={o:[0,0,0],x:[1,0,0],y:[0,0,1],n:[0,-1,0]},TOP={o:[0,0,0],x:[1,0,0],y:[0,1,0],n:[0,0,1]};
            function rc(at,a,b,c,k,rank){return {B:K.box(at,a,b,c),k:k||'RC',rank:rank||0};}
            function rounded(l){return l.map(function(s){var a=s.a.slice(0,2).map(Math.round),b=s.b.slice(0,2).map(Math.round);return (a[0]-b[0]||a[1]-b[1])>0?[s.c,b[0],b[1],a[0],a[1]]:[s.c,a[0],a[1],b[0],b[1]];}).sort();}
            function area(p){for(var a=0,i=0,j=p.length-1;i<p.length;j=i++)a+=(p[j][0]*p[i][1]-p[i][0]*p[j][1])/2;return a;}
            function cutArea(r,k){return Math.round(r.regions.filter(function(g){return !k||g.k===k;}).reduce(function(n,g){return n+g.loops.reduce(function(m,p){return m+area(p);},0);},0));}
            process.stdout.write(JSON.stringify((function(){%s})()));
        """ % body
        run = subprocess.run([NODE, "-"], input=source, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def test_walls_of_one_finish_have_no_seam(self):
        outline = [["rim", 0, 0, 0, 3000], ["rim", 0, 0, 5000, 0], ["rim", 0, 3000, 5000, 3000], ["rim", 5000, 0, 5000, 3000]]
        out = self.js("""
            var a=rc([0,0,0],2000,200,3000),b=rc([2000,0,0],3000,200,3000),gap=rc([2001,0,0],2999,200,3000),brick=rc([2000,0,0],3000,200,3000,'brick',2);
            return [[a,b],[a,gap],[a,brick]].map(function(l){return rounded(F.project(l,FRONT,{mm:1}).lines);});
        """)
        self.assertEqual(out[0], outline)
        self.assertEqual(out[1], outline)  # a hair between the pieces is no line either
        self.assertEqual([s for s in out[2] if s[0] != "rim"], [["edge", 2000, 0, 2000, 3000]])

    def test_what_stands_behind_is_hidden(self):
        out = self.js("""
            var wall=rc([0,0,0],4000,200,3000),hid=rc([500,2000,0],1000,500,2000),half=rc([3500,2000,0],1000,500,2000);
            return [rounded(F.project([wall,hid],FRONT,{mm:1}).lines).length,rounded(F.project([wall,half],FRONT,{mm:1}).lines).filter(function(s){return s[1]>4000||s[3]>4000;})];
        """)
        self.assertEqual(out[0], 4)
        self.assertEqual(out[1], [["rim", 0, 0, 4500, 0], ["rim", 4000, 2000, 4500, 2000], ["rim", 4500, 0, 4500, 2000]])

    def test_what_a_plane_cuts(self):
        out = self.js("""
            var room=[rc([0,0,0],6000,200,3000),rc([0,3800,0],6000,200,3000),rc([0,200,0],200,3600,3000),rc([5800,200,0],200,3600,3000)],brick=rc([3000,200,0],100,3600,3000,'brick',2);
            var plan=F.project(room.concat([brick]),TOP,{mm:1,cut:1200}),face=F.project(room,FRONT,{mm:1,cut:-3800});
            return [cutArea(plan,'RC'),cutArea(plan,'brick'),plan.regions.filter(function(g){return g.k==='RC';})[0].loops.length,plan.covered(100,100),plan.covered(1500,1500),cutArea(face)];
        """)
        self.assertEqual(out[:2], [24_000_000 - 5600 * 3600, 360_000])
        self.assertEqual(out[2:5], [2, "RC", None])  # around it, and what the concrete leaves free
        # Right on the face of the wall behind: cut all over or not at all, never in part.
        self.assertLess(min(abs(out[5] - 18_000_000), abs(out[5] - 2 * 200 * 3000)), 100)

    def test_a_round_column(self):
        out = self.js("""
            var c={B:K.cone([1000,1000,0],200,200,3000),k:'RC',rank:0},beam=rc([0,900,2500],4000,200,500),wall=rc([-1000,3000,0],6000,200,3000);
            var plan=F.project([c,wall],TOP,{mm:1,cut:1200}),face=F.project([c,wall],FRONT,{mm:1}),cut=F.project([c,beam,wall],FRONT,{mm:1,cut:-790});
            var arc=plan.curves.map(function(q){return q.arc&&[q.c,Math.round(q.arc.o[0]),Math.round(q.arc.o[1]),Math.round(q.arc.r),q.arc.whole];});
            return [arc,[face,cut].map(function(r){return rounded(r.lines).filter(function(s){return s[1]===s[3]&&(s[1]===800||s[1]===1200);}).map(function(s){return [s[1],s[2],s[4]];});}),cutArea(cut)];
        """)
        self.assertEqual(out[0], [["cut", 1000, 1000, 200, True]])  # the foot lies under the cut and is not drawn again
        self.assertEqual(sorted(out[1][0]), [[800, 0, 3000], [1200, 0, 3000]])  # where the round face turns away
        self.assertEqual(sorted(out[1][1]), [[800, 0, 2500], [1200, 0, 2500]])  # the beam stands before it higher up
        self.assertEqual(out[2], 0)  # the plane passes in front of everything

    def test_a_cut_that_goes_past_many_small_pieces_stays_closed(self):
        out = self.js("""
            var l=[rc([0,0,2850],6000,4000,150),rc([0,0,0],200,4000,2850),rc([5800,0,0],200,4000,2850),rc([200,1900,2350],5600,200,500),{B:K.cone([3000,2000,0],200,200,2850),k:'RC',rank:0}];
            return [-1770,-1850,-1900,-2000,-2100,-2150].map(function(c){var r=F.project(l,FRONT,{mm:1,cut:c}),open=0;
              r.regions.forEach(function(g){g.loops.forEach(function(p){p.forEach(function(q,i){var s=p[(i+1)%p.length];if(Math.abs(q[0]-s[0])>4&&Math.abs(q[1]-s[1])>4)open++;});});});return [cutArea(r),open];});
        """)
        frame = 6000 * 150 + 2 * 200 * 2850
        self.assertEqual(out[0], [frame, 0])
        self.assertTrue(all(o[1] == 0 for o in out), out)
        self.assertAlmostEqual(out[3][0], frame + 5600 * 500 + 400 * 2350, delta=500)
