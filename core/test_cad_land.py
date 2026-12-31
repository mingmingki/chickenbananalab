"""The ground of a site: heights read out of a site plan, a solid made of them, level places and slopes.

The tool itself runs in a browser; here only the plain calculation behind it, and the check of a saved
drawing that has the style of a shape file.  All drawings here are made up.
"""
import json
import subprocess
from unittest import skipUnless

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _html
from .test_cad_geometry_commands import geometry_source
from .test_cad_small_building import module
from .views import _cbl_shape_style_names_v1


@skipUnless(NODE, "node is required to execute the CAD page helpers")
class CadLandTests(SimpleTestCase):
    def js(self, body):
        html = _html()
        source = "var window=globalThis;\n" + geometry_source(html) + "\n"
        source += "\n".join(module(html, n) for n in ("CBL_SOLID_V1", "CBL_LAND_V1"))
        source += """
            var K=cblSolidV1,L=cblLandV1,SITE=[[0,0],[40000,0],[40000,20000],[15000,20000],[15000,35000],[0,35000]];
            function plane(x,y){return x*0.05+y*0.02;}
            function spots(f,l){return (l||[[-9000,-9000],[50000,-9000],[50000,45000],[-9000,45000],[8000,8000],[30000,12000],[7000,28000]]).map(function(p){return [p[0],p[1],f(p[0],p[1])];});}
            process.stdout.write(JSON.stringify((function(){%s})()));
        """ % body
        run = subprocess.run([NODE, "-"], input=source, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def test_words_that_are_heights(self):
        out = self.js("""
            return [['54.65','E.L 54.00','(EL+16.20)','FL:54.60','2.5M','400','52.40 +0.3','▽ E.L 54.00'].map(function(t){var r=L.told(t);return r&&r.v;}),
              ['- GL±0=EL+16.20','1층 바닥 ±0.00 = EL 54.150','EL+16.20'].map(L.zero)];
        """)
        self.assertEqual(out[0], [54.65, 54, 16.2, 54.6, None, None, None, 54])
        self.assertEqual(out[1], [16.2, 54.15, None])

    def test_a_number_that_is_no_height_is_left_out(self):
        out = self.js("""
            var l=[[0,0,54],[1,0,54.2],[2,1,54.1],[0,2,53.9],[3,3,54.5],[1.5,1.5,78],[2,2,54.3]].map(function(q){return {x:q[0]*5000,y:q[1]*5000,v:q[2]};});
            L.sift(l,1000);return l.map(function(q){return !!q.off;});
        """)
        self.assertEqual(out, [False] * 5 + [True, False])

    def test_the_ground_goes_through_its_heights(self):
        out = self.js("""
            var S=L.ground([SITE],spots(plane),[],{step:5000,near:1}),B=L.block(S,-3000),h=L.reader(L.top(B));
            return [K.volume(B)/1e9,[[8000,8000],[39000,1000],[14000,34000],[14000,19000]].map(function(p){return h(p[0],p[1],true)-plane(p[0],p[1]);}),h(30000,30000,true),K.check(B),B.land];
        """)
        size = 40 * 20 + 15 * 15
        middle = ((800 * 20 + 225 * 7.5) / size, (800 * 10 + 225 * 27.5) / size)
        self.assertAlmostEqual(out[0], size * (3 + middle[0] * 0.05 + middle[1] * 0.02), places=2)
        self.assertTrue(all(abs(d) < 0.01 for d in out[1]), out[1])
        self.assertEqual(out[2:], [None, "", True])  # nothing beside the site; closed

    def test_between_the_heights_it_is_as_they_lie_to_each_other(self):
        out = self.js("""
            // One place far below the others: the slope to it does not change where the site ends.
            var P=[[-9000,-9000,0],[50000,-9000,0],[50000,45000,0],[-9000,45000,0],[8000,10000,-4000]],a=L.reader(L.surface(P,[])),b=L.reader(L.ground([SITE],P,[],{step:4000,near:1})),far=0;
            for(var x=500;x<40000;x+=1500)for(var y=500;y<35000;y+=1500){var v=b(x,y,true);if(v!==null)far=Math.max(far,Math.abs(v-a(x,y,true)));}return far;
        """)
        self.assertLess(out, 1)

    def test_lines_without_a_number_take_the_heights_beside_them(self):
        out = self.js("""
            var lines=[],spots=[];for(var z=47;z<58;z++)lines.push({p:[[(z-50)*10000,-2000],[(z-50)*10000+800,30000],[(z-50)*10000,62000]],want:z,five:z%5===0});
            [[4000,3000],[15500,20000],[33000,41000],[47000,8000],[62000,55000],[-8000,30000],[24000,57000],[55000,30000]].forEach(function(p){spots.push({x:p[0],y:p[1],v:Math.round((50+(p[0]-400)/10000)*100)/100});});
            var r=L.heightsOf(lines,spots,1000);return [r.step,lines.filter(function(l){return l.v!==undefined;}).map(function(l){return l.v-l.want;})];
        """)
        self.assertEqual(out[0], 1)
        self.assertGreater(len(out[1]), 5)
        self.assertEqual(set(out[1]), {0})

    def test_a_level_place_and_what_is_moved_for_it(self):
        out = self.js("""
            var B=L.block(L.ground([SITE],spots(function(){return 1000;}),[],{step:5000,near:1}),-5000),l=[[10000,5000],[20000,5000],[20000,11000],[10000,11000]],h=function(B,x,y){return L.reader(L.top(B))(x,y,true);};
            var dug=L.levelled(B,l,0,{cut:1,fill:1.5}),steep=L.levelled(B,l,0,{cut:0,fill:1.5}),up=L.levelled(B,l,3000,{cut:1,fill:1.5});
            return [dug,steep,up].map(function(r){return [r.cut/1e9,r.fill/1e9,h(r.B,15000,8000),h(r.B,9500,8000),K.check(r.B)];});
        """)
        # 10 x 6 m, one metre down with sides of 1:1, then upright.
        self.assertAlmostEqual(out[0][0], 60 + 16 + 4 / 3, places=2)
        self.assertEqual([round(v) for v in out[0][1:4]], [0, 0, 500])
        self.assertAlmostEqual(out[1][0], 60, places=3)
        self.assertEqual(round(out[1][3]), 1000)
        # Two metres up, 1:1.5: three metres of slope all round.
        self.assertAlmostEqual(out[2][1], 120 + 32 * 3 * 2 / 2 + 4 * 9 * 2 / 3, places=2)
        self.assertEqual([round(out[2][0]), round(out[2][2])], [0, 3000])
        self.assertEqual([o[4] for o in out], ["", "", ""])

    def test_one_place_put_right(self):
        out = self.js("""
            var B=L.block(L.ground([SITE],spots(plane),[],{step:5000,near:1}),-3000),C=L.lifted(B,20000,10000,undefined,4000,{r:6000,near:50,low:-2900}),h=L.reader(L.top(C)),low='';
            try{L.lifted(B,20000,10000,undefined,-2950,{r:6000,near:50,low:-2900});}catch(e){low=e.message;}
            return [h(20000,10000),h(23000,10000),h(35000,10000)-plane(35000,10000),K.check(C),low];
        """)
        self.assertAlmostEqual(out[0], 4000, delta=1)
        self.assertTrue(1500 < out[1] < 3900, out[1])
        self.assertAlmostEqual(out[2], 0, places=3)
        self.assertEqual(out[3], "")
        self.assertIn("밑면보다 낮게는", out[4])


class CadShapeFileStyleTests(SimpleTestCase):
    """A DWG keeps the style of a shape file without a name."""

    BEFORE = ["Standard", "SHAPE|REF", "맑은고딕"]

    @staticmethod
    def styles(**files):
        return [{"name": name.replace("__", "|"), "filename": file} for name, file in files.items()]

    def test_the_same_file_without_its_name_is_the_same_style(self):
        out = _cbl_shape_style_names_v1(
            self.BEFORE, ["Standard", "unnamed0", "맑은고딕"],
            self.styles(Standard="txt.shx", SHAPE__REF="ltypeshp.shx", 맑은고딕="malgun.ttf"),
            self.styles(Standard="txt.shx", unnamed0="LTYPESHP.SHX", 맑은고딕="malgun.ttf"))
        self.assertEqual(sorted(out), sorted(["Standard", "unnamed0", "맑은고딕"]))

    def test_beside_one_that_had_no_name_before(self):
        out = _cbl_shape_style_names_v1(
            ["Standard", "unnamed0", "SHAPE|REF"], ["Standard", "unnamed0", "unnamed1"],
            self.styles(Standard="txt.shx", unnamed0="a.shx", SHAPE__REF="b.shx"),
            self.styles(Standard="txt.shx", unnamed0="b.shx", unnamed1="a.shx"))
        self.assertEqual(sorted(out), ["Standard", "unnamed0", "unnamed1"])

    def test_a_style_that_is_really_lost_stays_a_mismatch(self):
        source = self.styles(Standard="txt.shx", SHAPE__REF="ltypeshp.shx", 맑은고딕="malgun.ttf")
        for after, reread in (
            (["Standard", "맑은고딕"], self.styles(Standard="txt.shx", 맑은고딕="malgun.ttf")),
            (["Standard", "unnamed0", "맑은고딕"], self.styles(Standard="txt.shx", unnamed0="other.shx", 맑은고딕="malgun.ttf")),
            (["unnamed0", "SHAPE|REF", "맑은고딕"], self.styles(unnamed0="txt.ttf", SHAPE__REF="ltypeshp.shx", 맑은고딕="malgun.ttf")),
        ):
            self.assertEqual(_cbl_shape_style_names_v1(self.BEFORE, after, source, reread), self.BEFORE)
        self.assertEqual(_cbl_shape_style_names_v1(self.BEFORE, ["Standard", "unnamed0", "맑은고딕"], None, None), self.BEFORE)
