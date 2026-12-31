"""Steel sections: what a name means, its weight and surface, and the table of marks in a drawing.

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
