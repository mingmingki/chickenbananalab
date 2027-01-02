"""What an empty drawing begins with, stairs read out of a plan, and the files that go to other programs.

The page itself runs in a browser; here only the plain parts behind it.  All drawings here are made up.
"""
import base64
import io
import json
import math
import re
import subprocess
import zipfile
from unittest import skipUnless
from xml.etree import ElementTree

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _html
from .test_cad_small_building import module

MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def part(html, name):
    if name != "GEOMETRY":
        return module(html, name)
    begin = html.rindex("(function(root){", 0, html.index("root.cblGeomV2="))
    end = "})(typeof window!=='undefined'?window:globalThis);"
    return html[begin:html.index(end, begin) + len(end)]


# A stair room 3,000 wide and 5,000 deep with two flights of ten steps, turned by a and mirrored when m is -1.
ROOM = """
function stair(a,m,o){
  o=o||{};var c=Math.cos(a),s=Math.sin(a);function at(x,y){x*=m;return [1000+x*c-y*s,2000+x*s+y*c];}
  function line(x1,y1,x2,y2){return at(x1,y1).concat(at(x2,y2));}
  var l=[],i,n=o.n||10;for(i=0;i<n;i++){l.push(line(100,1200+i*260,1400,1200+i*260));if(!o.one)l.push(line(1600,1200+i*260,2900,1200+i*260));}
  var w=o.one?1500:3000,deep=o.deep||5000,p=[[0,0],[w,0],[w,deep],[0,deep]].map(function(q){return at(q[0],q[1]);}),room=p.map(function(q,i){var r=p[(i+1)%4];return {k:'L',p1:{x:q[0],y:q[1]},p2:{x:r[0],y:r[1]}};});
  function spot(q){var t=at(q[0],q[1]);return {x:t[0],y:t[1]};}
  return cblStairV1.read(l,room,1,o.high||3600,{up:o.up?[spot(o.up)]:[],down:[],doors:o.door?[spot(o.door)]:[]});
}
"""


@skipUnless(NODE, "node is required to execute the CAD page helpers")
class CadStartFilesTests(SimpleTestCase):
    def js(self, parts, body):
        html = _html()
        source = "var window=globalThis;\n" + "\n".join(part(html, name) for name in parts)
        source += "\nprocess.stdout.write(JSON.stringify((function(){%s})()));" % body
        run = subprocess.run([NODE, "-"], input=source, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def stair(self, body):
        return self.js(["GEOMETRY", "CBL_STAIR_V1"], ROOM + body)

    def test_two_flights_whichever_way_the_room_stands(self):
        for turn, mirror in ((0, 1), (0, -1), (0.5, 1), (1.5707963267948966, -1), (3.0, 1)):
            with self.subTest(turn=turn, mirror=mirror):
                r = self.stair("return stair(%r,%d,{door:[700,0]});" % (turn, mirror))
                self.assertEqual([r["n"], [f["n"] for f in r["flights"]], len(r["landings"])], [20, [10, 10], 2])
                self.assertAlmostEqual(r["r"], 180)
                for f, z in zip(r["flights"], (0, 1800)):
                    self.assertAlmostEqual(f["t"], 260, places=3)
                    self.assertAlmostEqual(f["wide"], 1300, places=3)
                    self.assertAlmostEqual(f["z"], z)
                    self.assertAlmostEqual(abs(f["d"][0] * math.cos(turn) + f["d"][1] * math.sin(turn)), 0, places=9)
                # The second flight goes back the way that the first one came.
                a, b = (f["d"] for f in r["flights"])
                self.assertAlmostEqual(a[0] * b[0] + a[1] * b[1], -1)
                self.assertEqual(sorted(round(q["z"]) for q in r["landings"]), [1800, 3600])

    def test_one_flight_and_a_cut_one(self):
        r = self.stair("return stair(0,1,{one:true,n:18,high:3240,deep:7000,door:[700,0]});")
        self.assertEqual([r["n"], len(r["flights"]), round(r["r"])], [18, 1, 180])
        # What is no stair stays none.
        self.assertIsNone(self.stair("return stair(0,1,{n:3});"))

    def test_a_flight_keeps_its_plate(self):
        out = self.stair("""
            function area(p){return Math.abs(p.reduce(function(a,q,i){var r=p[(i+1)%p.length];return a+q[0]*r[1]-r[0]*q[1];},0)/2);}
            var f={n:10,r:180,t:260},p=cblStairV1.profile(f,150,true,150);return [area(p),Math.max.apply(null,p.map(function(q){return q[1];})),Math.min.apply(null,p.map(function(q){return q[1];}))];
        """)
        # Nine steps and the plate under them, within the bit that reaches under the landing.
        self.assertAlmostEqual(out[0], 9 * 260 * 180 / 2 + 9 * (260 ** 2 + 180 ** 2) ** 0.5 * 150, delta=60000)
        self.assertEqual(out[1:], [1650, 0])

    def test_the_workbook_is_one_that_other_programs_read(self):
        text = self.js(["CBL_XLSX_V1"], """
            var b=cblXlsxV1.make([{name:'요약',cols:[20,10],rows:[[{v:'벽 & <보>',s:'head'},2.5],[null,{v:5,f:'B1*2',s:'n2'}]],freeze:1},{name:'목록',cols:[10],rows:[['가']]}]);
            return [Buffer.from(b).toString('base64'),[0,25,26,701,702].map(cblXlsxV1.col)];
        """)
        self.assertEqual(text[1], ["A", "Z", "AA", "ZZ", "AAA"])
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(text[0]))) as book:
            self.assertIsNone(book.testzip())
            parts = {n: ElementTree.fromstring(book.read(n)) for n in book.namelist() if n.endswith((".xml", ".rels"))}
        self.assertEqual([s.get("name") for s in parts["xl/workbook.xml"].iter(MAIN + "sheet")], ["요약", "목록"])
        sheet = parts["xl/worksheets/sheet1.xml"]
        cell = {c.get("r"): c for c in sheet.iter(MAIN + "c")}
        self.assertEqual([cell["B1"].find(MAIN + "v").text, cell["B2"].find(MAIN + "f").text, cell["B2"].find(MAIN + "v").text], ["2.5", "B1*2", "5"])
        words = ["".join(t.text or "" for t in s.iter(MAIN + "t")) for s in parts["xl/sharedStrings.xml"].iter(MAIN + "si")]
        self.assertIn("벽 & <보>", words)

    def test_the_page_offers_samples_files_and_a_bar_for_the_hand(self):
        html = _html()
        for text in ("무엇으로 시작할까요?", "cblStartV1.show(true)", "cblInfoV1.excel()", "cblIfcV1.save()", 'id="CBL_HAND_V1_SCRIPT"', 'id="cblOpenDwgInput" type="file" accept=".dwg,.dxf"'):
            with self.subTest(text=text):
                self.assertIn(text, html)
        self.assertNotIn("__SAMPLES__", html)
        sample = module(html, "CBL_START_V1")
        data = json.loads(re.search(r"var DATA=(\{.*\}),NAMES=", sample).group(1))
        self.assertEqual(sorted(data), ["house", "steel"])
        for name, one in data.items():
            with self.subTest(sample=name):
                self.assertGreater(one["e"].count(";"), 300)
                # Made up: no telephone number, address or office in it.
                self.assertIsNone(re.search(r"\d{2,3}-\d{3,4}-\d{4}|건축사|사무소|특별시|광역시|TEL|FAX", one["e"]))
