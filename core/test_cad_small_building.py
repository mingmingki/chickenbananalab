"""What the 3D view reads out of the drawings of a small building: marks, thicknesses and multilines.

The buildings themselves are raised in a browser; here only the plain calculations behind it.
"""
import json
import subprocess
from unittest import skipUnless

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _html
from .test_cad_geometry_commands import geometry_source


def module(html, name):
    """The part of the page that begins with a line of its name and ends where its function does."""
    begin = html.index("// %s:" % name)
    return html[begin:html.index("\n})();", begin) + 6]


@skipUnless(NODE, "node is required to execute the CAD page helpers")
class CadSmallBuildingTests(SimpleTestCase):
    def js(self, body):
        html = _html()
        source = "var window=globalThis;\n" + geometry_source(html) + "\n"
        source += "\n".join(module(html, n) for n in ("CBL_MLINE_V1", "CBL_MARKS_V1", "CBL_BEAMS_V1"))
        source += "\nfunction W(t,x,y,z){return {t:t,x:x,y:y,z:z||150,a:0};}\nprocess.stdout.write(JSON.stringify((function(){%s})()));" % body
        run = subprocess.run([NODE, "-"], input=source, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def test_a_multiline_draws_its_lines(self):
        out = self.js("""
            function at(x,y,m,l){return [['11',x],['21',y],['12',1],['22',0],['13',m[0]],['23',m[1]]].concat([].concat.apply([],l.map(function(p){return [['74',p.length]].concat(p.map(function(v){return ['41',v];}));})));}
            var one=[['100','AcDbMline'],['71',1]].concat(at(0,0,[0,1],[[100,0],[-100,0]]),at(1000,0,[0,1],[[100,0],[-100,0]]));
            var cut=[['100','AcDbMline'],['71',1]].concat(at(0,0,[0,1],[[100,0,300,600],[-100,0]]),at(1000,0,[0,1],[[100,0],[-100,0]]));
            var ends={name:'',flags:16+256,fill:256,el:[{o:100},{o:-100}]};
            return [one,cut].map(function(p){return cblMlineV1.pieces(p,null).map(function(q){return [q.el,q.pts.map(function(e){return [e.x,e.y];})];});}).concat([cblMlineV1.pieces(one,ends).filter(function(q){return q.el<0;}).length]);
        """)
        self.assertEqual(out[0], [[0, [[0, 100], [1000, 100]]], [1, [[0, -100], [1000, -100]]]])
        self.assertEqual(out[1], [[0, [[0, 100], [300, 100]]], [0, [[600, 100], [1000, 100]]], [1, [[0, -100], [1000, -100]]]])
        self.assertEqual(out[2], 2)  # a line across at each end

    def test_the_name_of_a_window_in_a_circle(self):
        out = self.js("""
            var l=cblMarksV1.openings([W('CAW',0,120),W('1',10,-120),W('SD',5000,120),W('2A',5000,-120),W('FL',9000,120),W('3',9000,-120),W('PS',9500,120),W('4',9500,-120)]);
            return l.map(function(m){return [m.n,m.k,m.w,m.x,m.y];});
        """)
        self.assertEqual(out, [["CAW-1", "창", 0, 5, 0], ["SD-2A", "문", 0, 5000, 0]])

    def test_a_name_without_a_size_goes_to_the_nearest_gap_of_its_kind(self):
        out = self.js("""
            function gap(x,kind){return {p:[{x:x,y:0},{x:x,y:200},{x:x+1800,y:200},{x:x+1800,y:0}],n:{x:1,y:0},d:1800,w:200,kind:kind};}
            var l=[gap(0,'window'),gap(4000,'door'),gap(9000,'')],m=cblMarksV1.openings([W('AW-1',900,-400),W('SD-1',4900,-400),W('AW-2',9900,-400)]);
            return cblMarksV1.match(l,m,1).map(function(q){return q&&q.n;});
        """)
        self.assertEqual(out, ["AW-1", "SD-1", None])

    def test_the_floor_and_the_slab_of_a_room_are_no_level_marks(self):
        out = self.js("""
            var room=[W('FL+0.10',500,2700,120),W('SL-0.05',500,2500,120)],marks=[W('FL 0.10',-3000,120,120),W('FL 4.10',-3000,4120,120),W('FL 8.10',-3000,8120,120)],lines=[[-3500,-1000,100],[-3500,-1000,4100],[-3500,-1000,8100]];
            var a=cblMarksV1.scale(marks.concat(room),lines,1);return [Math.round(a.at),a.list.map(function(q){return q.v;})];
        """)
        self.assertEqual(out[1], [0.1, 4.1, 8.1])
        self.assertLess(abs(out[0]), 30)

    def test_the_thickness_that_stands_by_the_name_of_a_slab(self):
        out = self.js("""
            var B=cblBeamsV1;return [
              B.slabThick([W('S1',0,0),W('THK=200',0,-300),W('S2',9000,0),W('T=150',9000,-300)],'S1'),
              B.slabThick([W('S1(T=180)',0,0)],'S1'),B.slabName([W('S1(T=180)',0,0)]),
              B.slabThick([W('RS1',0,0),W('(두께 150mm)',0,-250)],'RS1'),
              B.slabThick([W('S1',0,0),W('THK=200',0,-3000)],'S1'),B.slabThick([W('S1',0,0),W('S10',0,300),W('150',0,-200)],'S1')];
        """)
        self.assertEqual(out, [200, 180, "S1", 150, None, None])

    def test_a_beam_goes_on_over_a_thin_wall_and_ends_at_a_column(self):
        out = self.js("""
            function box(x1,y1,x2,y2){return ring([[x1,y1],[x2,y1],[x2,y2],[x1,y2]]);}
            function ring(p){return p.map(function(a,i){var b=p[(i+1)%p.length];return {k:'L',p1:{x:a[0],y:a[1]},p2:{x:b[0],y:b[1]}};});}
            var lines=[[0,0],[0,400]].map(function(p){return {x1:p[0],y1:p[1],x2:9000,y2:p[1],l:'BEAM'};});
            function run(posts){return cblBeamsV1.find({lines:lines,words:[W('G1',2000,600)],posts:posts,mm:1,size:function(){return {w:400,h:600};}}).list.map(function(b){return [Math.round(b.a.x),Math.round(b.b.x),b.n];}).sort(function(a,b){return a[0]-b[0];});}
            var ends=[box(0,0,500,400),box(8500,0,9000,400)],tee=ring([[3000,0],[5000,0],[5000,200],[4100,200],[4100,3000],[3900,3000],[3900,200],[3000,200]]);
            return [run(ends),run(ends.concat([box(3000,0,5000,200)])),run(ends.concat([tee])),run(ends.concat([box(4000,0,4500,400)]))];
        """)
        self.assertEqual(out[0], [[500, 8500, "G1"]])
        self.assertEqual(out[1], [[500, 8500, "G1"]])  # the wall stands under it
        self.assertEqual(out[2], [[500, 8500, "G1"]])  # so does one with another wall from the side
        self.assertEqual([b[:2] for b in out[3]], [[500, 4000], [4500, 8500]])

    def test_a_short_beam_has_its_word_beside_it_and_the_lines_of_walls_are_no_beams(self):
        out = self.js("""
            function ring(p){return p.map(function(a,i){var b=p[(i+1)%p.length];return {k:'L',p1:{x:a[0],y:a[1]},p2:{x:b[0],y:b[1]}};});}
            function box(x1,y1,x2,y2){return ring([[x1,y1],[x2,y1],[x2,y2],[x1,y2]]);}
            var lines=[],add=function(l,x1,y1,x2,y2){lines.push({x1:x1,y1:y1,x2:x2,y2:y2,l:l});};
            // a wall of 6 m on a layer without a telling name, then a stub of a beam between two columns
            var posts=[box(0,0,6000,220),box(6000,0,6500,500),box(7040,0,7540,500)];
            posts.forEach(function(p){p.forEach(function(g){add('C',g.p1.x,g.p1.y,g.p2.x,g.p2.y);});});
            [0,400].forEach(function(y){add('GIRDER',6500,y,7040,y);add('GIRDER',7540,y,12000,y);});
            var r=cblBeamsV1.find({lines:lines,words:[W('CG1',6250,650,300),W('G2',9500,650,300)],posts:posts,mm:1,size:function(){return {w:400,h:600};}});
            return [r.layers,r.list.map(function(b){return [b.n,Math.round(b.a.x),Math.round(b.b.x),Math.round(b.w)];}).sort()];
        """)
        self.assertEqual(out[0], ["GIRDER"])
        self.assertEqual(out[1], [["CG1", 6500, 7040, 400], ["G2", 7540, 12000, 400]])
