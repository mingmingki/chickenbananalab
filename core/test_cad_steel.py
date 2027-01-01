"""Steel sections: what a name means, its weight and surface, the table of marks, a frame out of its drawings, and
its base plates, joints and decks.

The tool itself runs in a browser; here only the plain part behind it.  All words here are made up.
"""
import json
import subprocess
from unittest import skipUnless

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _html
from .test_cad_small_building import module


@skipUnless(NODE, "node is required to execute the CAD page helpers")
class CadSteelTests(SimpleTestCase):
    def js(self, body):
        source = "var window=globalThis;\n" + module(_html(), "CBL_STEEL_V1")
        source += "\nvar S=cblSteelV1;process.stdout.write(JSON.stringify((function(){%s})()));" % body
        run = subprocess.run([NODE, "-"], input=source, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def test_names_as_they_are_written(self):
        out = self.js("""
            return ['H-400x200x8x13','H 300×300×10×15','H - 588 X 300 X 12 X 20','C-150x50x20x2.3','ㄷ-150x75x6.5x10','L-75x75x6','□-100x100x3.2','Ø-114.3x4.5','R.BRACE D22',
              'BH-900x300x16x28','THK150','1,200x600','A-101'].map(function(t){var s=S.read(t);return s&&s.n;});
        """)
        self.assertEqual(out, [
            "H-400x200x8x13", "H-300x300x10x15", "H-588x300x12x20", "C-150x50x20x2.3", "ㄷ-150x75x6.5x10", "L-75x75x6",
            "□-100x100x3.2", "○-114.3x4.5", "환봉 22", "BH-900x300x16x28", None, None, None])

    def test_every_size_of_the_list_can_be_read(self):
        out = self.js("""
            var bad=[],n=0;S.lists().forEach(function(g){g[1].forEach(function(t){n++;var s=S.read(t);if(!s||s.n!==t||!(S.weight(s)>0)||!(S.coat(s)>0))bad.push(t);});});return [n,bad];
        """)
        self.assertGreater(out[0], 200)
        self.assertEqual(out[1], [])

    def test_weights_are_those_of_the_tables(self):
        table = {
            "H-400x200x8x13": 66, "H-300x300x10x15": 94, "H-900x300x16x28": 243, "L-75x75x6": 6.85, "ㄷ-150x75x6.5x10": 18.6,
            "C-150x50x20x2.3": 4.96, "C-200x75x20x3.2": 9.27, "□-100x100x3.2": 9.52, "□-200x200x9": 52.3, "○-114.3x4.5": 12.2, "환봉 22": 2.98}
        out = self.js("return %s.map(function(t){return S.weight(S.read(t));});" % json.dumps(list(table), ensure_ascii=False))
        for (name, told), got in zip(table.items(), out):
            self.assertAlmostEqual(got, told, delta=0.006 * told, msg=name)
        # Built up out of plates: by its area, without the round corners of a rolled one.
        self.assertAlmostEqual(self.js("return S.weight(S.read('BH-900x300x16x28'));"), (2 * 300 * 28 + 844 * 16) * 7850 / 1e6, places=6)

    def test_the_outline_holds_what_is_drawn(self):
        out = self.js("""
            return ['H-400x200x8x13','L-75x75x6','□-100x100x3.2','○-114.3x4.5','환봉 22'].map(function(t){var s=S.read(t);return S.drawn(s);});
        """)
        for got, told in zip(out, [2 * 200 * 13 + 374 * 8, 144 * 6, 100 ** 2 - 93.6 ** 2, 3.141592653589793 * 4.5 * 109.8, 3.141592653589793 * 121]):
            self.assertAlmostEqual(got, told, places=4)

    def test_marks_of_a_table(self):
        out = self.js("""
            var w=[],rows=[['부호','규격','부호','규격'],['SC1','H-300x300x10x15','SB1','H-400x200x8x13'],['SG1','H-588x300x12x20','P1','C-150x50x20x2.3']];
            rows.forEach(function(r,i){r.forEach(function(t,j){w.push({t:t,x:j*1500,y:-i*500,z:200});});});
            w.push({t:'SC1',x:30000,y:9000,z:300},{t:'WB(H-100x100x6x8)',x:30000,y:5000,z:300},{t:'A-101',x:0,y:9000,z:300});
            var l=S.schedule(w);return [l.map(function(m){return [m.n,m.k,m.s.n];}).sort(),l.two];
        """)
        self.assertEqual(out, [[
            ["P1", "중도리", "C-150x50x20x2.3"], ["SB1", "보", "H-400x200x8x13"], ["SC1", "기둥", "H-300x300x10x15"],
            ["SG1", "큰보", "H-588x300x12x20"], ["WB", "보", "H-100x100x6x8"]], []])


# A frame of two bays by one, made up: a plan of the columns, a plan of the roof beams, and the elevations.
FRAME = """
function draw(o){
  o=o||{};var D={segs:[],words:[],rings:[],posts:[],marks:[],high:3500,level:function(t){return /지붕/.test(t)?'지붕':(/(\\d+)층/.exec(t)||[])[0]||'';}},X=[0,6000,12000],Y=[0,5000],C=S.read('H-300x300x10x15');
  [['SC1','기둥','H-300x300x10x15'],['SG1','큰보','H-400x200x8x13'],['SB1','보','H-250x125x6x9'],['BR1','가새','L-75x75x6']].forEach(function(m){D.marks.push({n:m[0],k:m[1],s:S.read(m[2])});});
  function line(a,b,c,d,l){D.segs.push({a:[a,b],b:[c,d],l:l,cen:l==='GRID'});}
  function word(t,x,y,z,d){D.words.push({t:t,x:x,y:y,w:t.length*(z||250)*0.7,z:z||250,d:d||0});}
  function ring(x,y,t){D.rings.push({x:x,y:y,r:400});word(t,x,y,300);}
  // A bar as its two sides.
  function bar(a,b,c,d,w,l){var n=Math.hypot(c-a,d-b),x=-(d-b)/n*w/2,y=(c-a)/n*w/2;line(a+x,b+y,c+x,d+y,l);line(a-x,b-y,c-x,d-y,l);}
  function plan(oy,beams,title){
    X.forEach(function(x,i){line(x,oy-1500,x,oy+6500,'GRID');ring(x,oy+6900,'X'+(i+1));});Y.forEach(function(y,i){line(-1500,oy+y,13500,oy+y,'GRID');ring(-1900,oy+y,'AB'[i]);});
    X.forEach(function(x){Y.forEach(function(y){D.posts.push({p:[x,oy+y],x:[1,0],s:C});if(!beams)word('SC1',x+500,oy+y+400);});});
    if(beams){
      X.forEach(function(x){bar(x,oy+150,x,oy+4850,200,'BEAM');word('SG1',x-260,oy+2500,250,Math.PI/2);});
      [0,1].forEach(function(i){Y.forEach(function(y){bar(X[i]+150,oy+y,X[i+1]-150,oy+y,125,'BEAM');word('SB1',X[i]+3000,oy+y+260);});});
      line(100,oy+100,5900,oy+4900,'BRACE');line(100,oy+4900,5900,oy+100,'BRACE');word('BR1',1500,oy+1500,250,0.69);
    }
    word(title,6000,oy-3500,500);
  }
  function side(ox,P,names,g,h,title){
    P.forEach(function(x,i){line(ox+x,-1200,ox+x,5500,'GRID');ring(ox+x,5900,names[i]);line(ox+x-150,0,ox+x-150,4000,'COL');line(ox+x+150,0,ox+x+150,4000,'COL');word('SC1',ox+x+500,1500);
      if(i){var a=ox+P[i-1]+150,b=ox+x-150;line(a,4000,b,4000,'BEAM');line(a,4000-h,b,4000-h,'BEAM');word(g,(a+b)/2,4250);}});
    line(ox-1500,0,ox+P[P.length-1]+1500,0,'GRID');word('▽GL',ox-2500,150);word(title,ox+3000,-2500,500);
  }
  plan(0,false,'기둥 주심도');if(!o.noroof)plan(20000,true,'지붕 구조평면도');
  if(!o.nosides){side(30000,X,['X1','X2','X3'],'SB1',250,'A, B열 골조도');side(60000,Y,['A','B'],'SG1',400,'X1~X3열 골조도');}
  return D;
}
function sum(r){var n={};r.members.forEach(function(m){n[m.part]=(n[m.part]||0)+1;});return n;}
function R(v){return v.map(Math.round);}
"""


@skipUnless(NODE, "node is required to execute the CAD page helpers")
class CadSteelPlanTests(SimpleTestCase):
    def js(self, body):
        html = _html()
        source = "var window=globalThis;\n" + module(html, "CBL_STEEL_V1") + "\nvar S=cblSteelV1;\n" + module(html, "CBL_STEEL_PLAN_V1") + FRAME
        source += "\nprocess.stdout.write(JSON.stringify((function(){%s})()));" % body
        run = subprocess.run([NODE, "-"], input=source, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def test_a_frame_out_of_its_plans_and_elevations(self):
        count, columns, beams, lost = self.js("""
            var r=cblSteelPlanV1.read(draw());return [sum(r),r.members.filter(function(m){return m.part==='기둥';}).map(function(m){return [m.n,R(m.a),R(m.b)];}),
              r.members.filter(function(m){return m.part==='보';}).map(function(m){return [m.n,m.s.n,R(m.a)[2],R(m.b)[2]];}),r.lost.length];
        """)
        self.assertEqual(count, {"기둥": 6, "보": 7, "가새": 2})
        # It stands on the plan with the beams.
        self.assertEqual(sorted(columns), sorted(["SC1", [x, y, 0], [x, y, 4000]] for x in (0, 6000, 12000) for y in (20000, 25000)))
        self.assertEqual(sorted(beams), [["SB1", "H-250x125x6x9", 4000, 4000]] * 4 + [["SG1", "H-400x200x8x13", 4000, 4000]] * 3)
        self.assertEqual(lost, 0)

    def test_plans_alone_stand_at_the_height_asked_for(self):
        count, tops = self.js("""
            var r=cblSteelPlanV1.read(draw({nosides:true}));return [sum(r),r.members.filter(function(m){return m.part!=='가새';}).map(function(m){return Math.round(Math.max(m.a[2],m.b[2]));})];
        """)
        self.assertEqual(count, {"기둥": 6, "보": 7, "가새": 2})
        self.assertEqual(set(tops), {3500})

    def test_elevations_fill_in_for_a_plan_that_is_missing(self):
        count, ends = self.js("""
            var r=cblSteelPlanV1.read(draw({noroof:true}));return [sum(r),r.members.filter(function(m){return m.n==='SG1';}).map(function(m){return R(m.a).concat(R(m.b));})];
        """)
        self.assertEqual(count, {"기둥": 6, "보": 7})
        self.assertEqual(sorted(min(e[0], e[3]) for e in ends), [0, 6000, 12000])

    def test_a_drawing_without_steel_says_so(self):
        out = self.js("""
            var D=draw();D.marks=[];D.posts=[];var r=cblSteelPlanV1.read(D);return [r.members.length,Array.isArray(r.notes)];
        """)
        self.assertEqual(out, [0, True])


# A list of bases, a list of joints and the notes of a deck, all made up.
LISTS = """
function W(t,x,y,z){return {t:t,x:x,y:y,z:z||100,w:t.length*70};}
function lists(){return {notes:[],segs:[],rings:[],words:[
  W('BASE PLATE LIST',0,1000,150),W('부호',0,700),W('PLATE',1500,700),W('ANCHOR BOLT',3500,700),W('RIB PLATE',5500,700),
  W('SC1',0,400),W('PL-25x450x450',1500,400),W('4-M24x600',3500,400),W('4-PL-12x70x200',5500,400),W('SC2',0,100),W('PL-20x350x350',1500,100),W('4-M20x500',3500,100),
  W('철골 접합 일람표',0,-1000,150),W('FLANGE',2500,-1100),W('BOLT',5500,-1100),W('WEB',7500,-1100),W('BOLT',9500,-1100),
  W('H-400x200x8x13',0,-1300),W('2PL-9x200x410 + 4PL-9x80x410',2500,-1300),W('24-M20',5500,-1300),W('2PL-9x260x170',7500,-1300),W('8-M20',9500,-1300),
  W('H-250x125x6x9',0,-1700),W('PL-9x140x80',7500,-1700),W('2-M20',9500,-1700),
  W('2DS1 : DECK 1.2T, THK150',0,-3000),W('BOLT : F10T',0,-3400),W('PLATE : SM275',0,-3800)]};}
"""


@skipUnless(NODE, "node is required to execute the CAD page helpers")
class CadSteelJointTests(SimpleTestCase):
    def js(self, body):
        html = _html()
        source = "var window=globalThis;\n" + module(html, "CBL_STEEL_V1") + "\n" + module(html, "CBL_STEEL_JOINT_V1") + "\nvar S=cblSteelV1,J=cblSteelJointV1;\n" + LISTS
        source += "\nprocess.stdout.write(JSON.stringify((function(){%s})()));" % body
        run = subprocess.run([NODE, "-"], input=source, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def test_plates_as_they_are_written(self):
        out = self.js("""
            return ['2PL-22x300x795','4PLs-9x80x410','BASE PL-20x350x350','PL-350x350x20','2-RIB PL-9x100x200','B.PL 25×400×400','H-400x200x8x13','A-101']
              .map(function(t){return J.plates(t).map(function(p){return [p.n,p.t,p.w,p.l,p.k];});});
        """)
        self.assertEqual(out, [
            [[2, 22, 300, 795, ""]], [[4, 9, 80, 410, ""]], [[1, 20, 350, 350, "base"]], [[1, 20, 350, 350, ""]], [[2, 9, 100, 200, "rib"]],
            [[1, 25, 400, 400, "base"]], [], []])

    def test_bolts_as_they_are_written(self):
        out = self.js("""
            return ['4-M20x500L ANC. BOLT','24-M20','HTB 8-M22','M20 8EA','앵커볼트 4-M24 L=600','16-M20(F10T)','fck=24 MPa','2PL-9x200x410']
              .map(function(t){return J.bolts(t).map(function(b){return [b.n,b.d,b.l,b.anc];});});
        """)
        self.assertEqual(out, [
            [[4, 20, 500, True]], [[24, 20, 0, False]], [[8, 22, 0, False]], [[8, 20, 0, False]], [[4, 24, 600, True]], [[16, 20, 0, False]], [], []])

    def test_lists_of_bases_joints_and_decks(self):
        out = self.js("return J.read(lists());")
        self.assertEqual([(b["marks"], b["plate"], b["bolts"]) for b in out["bases"]], [
            (["SC1"], {"t": 25, "w": 450, "l": 450}, {"n": 4, "d": 24, "l": 600}), (["SC2"], {"t": 20, "w": 350, "l": 350}, {"n": 4, "d": 20, "l": 500})])
        # The plates under the heading of the ribs are those, though the row does not say so.
        self.assertEqual([[(r["n"], r["t"], r["h"], r["w"]) for r in b["ribs"]] for b in out["bases"]], [[(4, 12, 200, 70)], []])
        self.assertEqual([j["sec"] for j in out["joints"]], ["H-400x200x8x13", "H-250x125x6x9"])
        rigid, pin = out["joints"]
        self.assertEqual((rigid["flange"]["bolts"], [p["n"] for p in rigid["flange"]["plates"]]), ({"n": 24, "d": 20}, [2, 4]))
        self.assertEqual((rigid["web"]["bolts"], pin["flange"], pin["web"]["bolts"]), ({"n": 8, "d": 20}, None, {"n": 2, "d": 20}))
        self.assertEqual([(d["marks"], d["high"], d["sheet"]) for d in out["decks"]], [(["2DS1"], 150, 1.2)])
        self.assertEqual((out["grade"]["bolt"], out["grade"]["plate"]), ("F10T", "SM275"))

    def test_a_joint_holds_what_the_list_tells(self):
        plates, bolts, told, high = self.js("""
            var s=S.read('H-400x200x8x13'),d=J.read(lists()).joints[0],o=J.joint(s,d,'rigid'),t=J.told(d,'rigid');
            return [o.plates.length,o.bolts.reduce(function(a,b){return a+1;},0),[t.plates.map(J.plateText),t.bolts.map(J.boltText)],Math.max.apply(null,o.plates.map(function(p){return p.c[1]+p.d[1]/2;}))];
        """)
        self.assertEqual((plates, bolts), (8, 32))
        self.assertEqual(told, [["2PL-9x200x410", "4PL-9x80x410", "2PL-9x260x170"], ["24-M20", "8-M20"]])
        # The upper plate lies on the flange.
        self.assertAlmostEqual(high, 200 + 9, places=6)

    def test_usual_sizes_where_the_drawing_tells_none(self):
        out = self.js("""
            return ['H-900x300x16x28','H-400x200x8x13','H-200x100x5.5x8'].map(function(n){var s=S.read(n),j=J.like(s,'rigid'),p=J.like(s,'pin'),o=J.joint(s,j,'rigid');
              return [!!j.flange,p.flange,o.plates.every(function(q){return q.d.every(function(v){return v>0;});}),J.foot(s).plate.w>=s.b,J.foot(s).plate.l>=s.h];});
        """)
        self.assertEqual(out, [[True, None, True, True, True]] * 3)

    def test_weight_of_plates(self):
        self.assertAlmostEqual(self.js("return J.weightOf([{n:2,t:10,w:100,l:1000}]);"), 15.7, places=6)

    def test_fields_between_beams(self):
        out = self.js("""
            return J.cells([[0,0,6000,0],[6000,0,6000,5000],[6000,5000,0,5000],[0,5000,0,0],[3000,0,3000,5000],[8000,0,9000,0]].map(function(l){return {a:l.slice(0,2),b:l.slice(2),w:200};}),400).map(function(c){return c.area;});
        """)
        self.assertEqual(out, [15000000, 15000000])
