"""What the 3D view reads out of the drawings of a building of several storeys: the plans and their
heights, the flights of a stair, and walls that a detail cuts at a slant.

The buildings themselves are raised in a browser; here only the plain calculations behind it.
"""
import json
import subprocess
from unittest import skipUnless

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _html
from .test_cad_geometry_commands import geometry_source
from .test_cad_small_building import module

DRAWING = """
var UNITS='mm',shapes=[],hist=[],hIdx=0,layers=['A-WAL','STAIR','TXT'].map(function(n,i){return {id:i+1,name:n,visible:true};});
function cblShownLayerV1(s){return layers[s.layId-1];}function cblRealLayerV1(s){return layers[s.layId-1];}
function line(l,x1,y1,x2,y2){shapes.push({type:'line',x1:x1,y1:y1,x2:x2,y2:y2,layId:l});}
function rect(x,y,w,h){shapes.push({type:'polyline',closed:true,pts:[[x,y],[x+w,y],[x+w,y+h],[x,y+h]].map(function(p){return {x:p[0],y:p[1]};}),layId:1});}
function say(t,x,y,z){shapes.push({type:'text',text:t,x:x,y:y,size:z,rot:0,layId:3});}
"""
STAIR = """
function room(w,h){return cblGeomV2.segsOfPoints([[0,0],[w,0],[w,h],[0,h]].map(function(p){return {x:p[0],y:p[1]};}),true);}
function lane(x1,x2,y,n){var l=[];for(var i=0;i<n;i++)l.push([x1,y+i*270,x2,y+i*270]);return l;}
function told(r){return r&&{f:r.flights.map(function(f){return [f.n,Math.round(f.r),Math.round(f.z),Math.round(f.d[1])];}),l:r.landings.map(function(q){return Math.round(q.z);}),sure:r.sure};}
"""


@skipUnless(NODE, "node is required to execute the CAD page helpers")
class CadStoreysTests(SimpleTestCase):
    def js(self, names, setup, body):
        html = _html()
        source = "var window=globalThis;\n" + geometry_source(html) + "\n" + setup + "\n"
        source += "\n".join(module(html, n) for n in names)
        source += "\nprocess.stdout.write(JSON.stringify((function(){%s})()));" % body
        run = subprocess.run([NODE, "-"], input=source, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def stair(self, body):
        return self.js(["CBL_STAIR_V1"], STAIR, body)

    def sheets(self, body):
        return self.js(["CBL_MARKS_V1", "CBL_SHEETS_3D_V1"], DRAWING, body)

    def test_a_high_storey_has_as_many_flights_as_its_steps_need(self):
        four, three = self.stair("""
            var l=lane(0,1450,1700,8).concat(lane(1550,3000,1700,8)),s=lane(0,1450,1700,10).concat(lane(1550,3000,1700,10)),low={x:2300,y:1200};
            return [told(cblStairV1.read(l,room(3000,5400),1,5400,{up:[low],down:[{x:700,y:1200}]})),
                    told(cblStairV1.read(s,room(3000,5800),1,5400,{up:[low],down:[{x:2300,y:4600}]}))];
        """)
        self.assertEqual([f[0] for f in four["f"]], [8, 8, 8, 8])
        self.assertEqual([f[2] for f in four["f"]], [0, 1350, 2700, 4050])
        self.assertEqual([f[3] for f in four["f"]], [1, -1, 1, -1])
        self.assertEqual([f[2] for f in three["f"]], [0, 1800, 3600])  # it comes out on the other side
        self.assertEqual(three["l"], [1800, 3600, 5400])
        self.assertTrue(four["sure"] and three["sure"])

    def test_a_straight_stair_goes_on_behind_its_landings(self):
        out = self.stair("""
            var l=[],v=2000;[9,11,10].forEach(function(n){for(var i=0;i<n;i++)l.push([1000,v+i*300,4000,v+i*300]);v+=(n-1)*300+1200;});
            return told(cblStairV1.read(l,room(9000,16000),1,5400,{wide:8000,open:true,up:[{x:2500,y:1500}],down:[{x:2500,y:12900}]}));
        """)
        self.assertEqual(out["f"], [[9, 180, 0, 1], [11, 180, 1620, 1], [10, 180, 3600, 1]])
        self.assertEqual(out["l"], [1620, 3600])

    def test_the_stair_of_another_storey_is_seen_though_it_does_not_fit(self):
        out = self.stair("""
            var l=lane(0,1450,1700,10).concat(lane(1550,3000,1700,10));
            return [told(cblStairV1.read(l,room(3000,5400),1,5400,{up:[{x:2300,y:1200}],down:[{x:700,y:1200}]})),cblStairV1.seen(l,1),cblStairV1.seen([],1)];
        """)
        self.assertEqual(out, [None, True, False])

    def test_plans_of_a_stair_alone_and_the_values_written_in_them(self):
        out = self.sheets("""
            function plan(x,t,v){rect(x,0,200,6200);rect(x+3200,0,200,6200);rect(x+200,0,3000,200);rect(x+200,6000,3000,200);for(var i=0;i<10;i++)line(2,x+200,1880+i*270,x+1650,1880+i*270);say('EL=',x+900,900,150);say(v,x+1350,900,150);say(t,x-1500,-2200,300);}
            plan(0,'계단실#1 지하1층 확대평면도','+52.20');plan(12000,'계단실#1 지상1층 확대평면도','+57.60');plan(24000,'계단실#1 지붕 확대평면도','+60.30');
            rect(40000,0,300,1500);rect(40300,0,2400,150);rect(42700,0,300,1500);say('지붕층 단면상세도-1',39500,-2200,300);
            return cblSheetsV1.arrange(cblSheetsV1.scan()).list.map(function(q){return [q.k,q.lv,Math.round(q.o[2])];});
        """)
        self.assertEqual(sorted(out, key=lambda q: q[2]), [["평면", "지하1층", -5400], ["평면", "1층", 0], ["평면", "지붕", 2700]])

    def test_plans_lie_over_each_other_by_the_names_of_their_grid(self):
        out = self.sheets("""
            function bub(x,y,a,n,dx,dy){shapes.push({type:'circle',cx:x+dx*900,cy:y+dy*900,r:450,layId:2});line(2,x+dx*450,y+dy*450,x+dx*150,y+dy*150);say(a,x+dx*900-280,y+dy*900-180,400);say(n,x+dx*900+70,y+dy*900-180,300);}
            function plan(x,y,w,names,t){rect(x,y,w,9000);rect(x+200,y+200,w-400,8600);names.forEach(function(g){bub(x+g[1],y-1600,'X',String(g[0]),0,-1);});[100,8900].forEach(function(v,i){bub(x-1600,y+v,'Y',String(i+1),-1,0);});say(t,x+3000,y-5200,500);}
            plan(0,0,12000,[[2,100],[3,6100],[4,11900]],'1층 평면도(EL+15.40)');
            plan(-60000,-40000,20000,[[1,100],[2,8100],[3,14100],[4,19900]],'지하1층 평면도(EL+10.00)');
            plan(50000,-70000,12000,[[2,100],[3,6100],[4,11900]],'2층 평면도(EL+18.90)');
            return cblSheetsV1.arrange(cblSheetsV1.scan()).list.map(function(q){return [q.lv,Math.round(q.o[0]-q.p[0]),Math.round(q.o[1]-q.p[1]),Math.round(q.o[2])];});
        """)
        self.assertEqual(
            sorted(out, key=lambda q: q[3]),
            [["지하1층", 52000, 40000, -5400], ["1층", 0, 0, 0], ["2층", -50000, 70000, 3500]],
        )

    def test_a_wall_that_a_detail_cuts_at_a_slant_is_closed(self):
        out = self.js(["CBL_MARKS_V1"], "", """
            var G=cblGeomV2;function L(a,b,c,d){return G.lineSeg({x:a,y:b},{x:c,y:d});}
            // A wall that runs up at a slant: both of its faces end at the same height.
            var l=[L(0,0,1000,1000),L(300,0,1300,1000),L(0,0,300,0)];
            return cblMarksV1.mend(l,[],1).map(function(g){return [g.p1,g.p2].map(function(p){return [Math.round(p.x),Math.round(p.y)];}).sort(function(a,b){return a[0]-b[0];});});
        """)
        self.assertEqual(out, [[[1000, 1000], [1300, 1000]]])
