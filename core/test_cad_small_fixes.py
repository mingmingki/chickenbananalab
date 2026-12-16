"""Block list after a DWG opens, the Save As window after a refused save, and the
2/X2 sizes of the standard linetypes (drawn and in a DXF's linetype table)."""
import json
import subprocess
from unittest import skipUnless

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _html
from .test_cad_linetype_display import PATTERN_HARNESS, _between, _writer_linetype_name


def _save_as_source(html):
    start = html.index('<script id="CBL_FREE_DWG_SAVE_AS_V1_SCRIPT">') + len('<script id="CBL_FREE_DWG_SAVE_AS_V1_SCRIPT">')
    return html[start:html.index("</script>", start)]


# A small stand-in for the page: elements by id, listeners, alert and setHint.
SAVE_AS_HARNESS = """
var byId = {}, docListeners = {}, alerts = [], hints = [];
function el(id){
  var e = {id: id, style: {}, value: '', disabled: false, listeners: {}, attached: false,
    addEventListener: function(t, f){ (this.listeners[t] = this.listeners[t] || []).push(f); },
    focus: function(){}, select: function(){},
    querySelector: function(sel){ return this.children[sel.replace(/^#/, '')] || null; },
    remove: function(){ var self = this; this.attached = false; delete byId[this.id];
      Object.keys(this.children).forEach(function(k){ delete byId[k]; }); },
    children: {}};
  Object.defineProperty(e, 'innerHTML', {set: function(h){ var self = this;
    (h.match(/id="([^"]+)"/g) || []).forEach(function(m){ var cid = m.slice(4, -1); self.children[cid] = el(cid); }); }});
  return e;
}
var document = {
  createElement: function(){ return el(''); },
  getElementById: function(id){ return byId[id] || null; },
  addEventListener: function(t, f){ (docListeners[t] = docListeners[t] || []).push(f); },
  body: {appendChild: function(e){ e.attached = true; byId[e.id] = e;
    Object.keys(e.children).forEach(function(k){ byId[k] = e.children[k]; }); }},
};
var window = {CBL_CAD_RUNTIME_CONFIG: {freeDwgLocal: true}};
function alert(m){ alerts.push(m); }
function setHint(m){ hints.push(m); }
window.setHint = setHint;
%(script)s
function click(id){ byId[id].listeners.click.forEach(function(f){ f({}); }); }
async function attempt(result){
  window.cblFreeDwgSaveAC1018V1 = function(){ return result; };
  window.cblFreeDwgSaveAsV1();
  var opened = !!document.getElementById('cblFreeDwgSaveAsModalV1');
  document.getElementById('cblFreeDwgSaveAsNameV1').value = 'plan';
  click('cblFreeDwgSaveAsConfirmV1');
  await new Promise(function(r){ setTimeout(r, 0); });
  var st = window.CBL_FREE_DWG_SAVE_AS_STATUS_V1;
  return {opened: opened, openAfter: !!document.getElementById('cblFreeDwgSaveAsModalV1'),
          saveStarted: st.saveStarted, dialogOpened: st.dialogOpened, lastError: st.lastError,
          alerts: alerts.splice(0), hints: hints.splice(0)};
}
(async function(){
  var out = {};
  out.refused = await attempt(Promise.resolve(false));
  out.again = await attempt(Promise.resolve(true));
  out.thrown = await attempt(Promise.reject(new Error('network down')));
  out.afterThrown = await attempt(Promise.resolve(true));
  process.stdout.write(JSON.stringify(out));
})();
"""

DXF_LTYPE_HARNESS = """
%(canonical)s
%(dxf_name)s
%(bucket)s
function p(out, code, value){ out.push([code, value]); }
function n(x){ return x; }
%(add_ltypes)s
var used = {}, names = %(names)s;
names.forEach(function(nm, i){ used[i] = {lineType: nm}; });
var out = [];
addLtypes(out, used);
var table = {}, cur = null;
out.forEach(function(r){
  if (r[0] === 2 && r[1] !== 'LTYPE') { cur = table[r[1]] = []; }
  else if (r[0] === 49 && cur) cur.push(r[1]);
});
process.stdout.write(JSON.stringify(table));
"""


@skipUnless(NODE, "node is required to execute the CAD editor helpers")
class CadSmallFixesTests(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.html = _html()

    def run_node(self, script):
        run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_opening_a_dwg_refreshes_the_block_list(self):
        # The full-DXF route refreshed layers and objects but not the block
        # list, so the block panel kept "없음" for a drawing with blocks.
        post = _between(self.html, "stageStart('canonical_postprocess');", "isPan = false;")
        self.assertIn("updBlkList()", post)
        self.assertLess(post.index("updObjList()"), post.index("updBlkList()"))

    def test_save_as_window_closes_when_the_save_is_refused_or_fails(self):
        out = self.run_node(SAVE_AS_HARNESS % {"script": _save_as_source(self.html)})
        refused = out["refused"]
        self.assertTrue(refused["opened"])
        # The save itself reports a refusal (alert and status line); the window
        # no longer stays open behind it.
        self.assertFalse(refused["openAfter"])
        self.assertEqual((refused["saveStarted"], refused["dialogOpened"]), (False, False))
        self.assertEqual(refused["alerts"], [])
        # ...and Save As opens again.
        self.assertTrue(out["again"]["opened"])
        self.assertFalse(out["again"]["openAfter"])
        thrown = out["thrown"]
        self.assertFalse(thrown["openAfter"])
        self.assertFalse(thrown["saveStarted"])
        self.assertEqual(thrown["alerts"], ["DWG 저장 실패: network down"])
        self.assertEqual(thrown["hints"], ["DWG 저장 실패: network down"])
        self.assertEqual(thrown["lastError"], "DWG 저장 실패: network down")
        self.assertTrue(out["afterThrown"]["opened"])

    def _drawn_patterns(self):
        html = self.html
        names = [[n, _writer_linetype_name(n)] for n in
                 ["Center", "Center2", "CenterX2", "Hidden", "Hidden2", "HiddenX2", "Dashed2", "DashedX2",
                  "DashDot", "DashDot2", "DashDotX2", "Phantom", "Phantom2", "Dotted", "Border", "Divide"]]
        out = self.run_node(PATTERN_HARNESS % {
            "layer_wide": _between(html, "  function cblNormLineType(v) {", "\n  function cblNormalizeLayer(l) {"),
            "canonical": _between(html, "  function canonicalLT(raw){", "\n  function dxfLTName(v){"),
            "v3": _between(html, "function cblLtAliasV3Clean(v){", "function cblLtAliasV3ApplyData(){"),
            "names": json.dumps(names)})
        out.pop("__save")
        return out

    def test_2_and_x2_linetypes_draw_at_half_and_double_size(self):
        out = self._drawn_patterns()
        for name, drawn in out.items():
            with self.subTest(name=name):
                self.assertEqual(drawn["picked"], drawn["reopened"])
        center, hidden, phantom = (out[n]["picked"] for n in ("Center", "Hidden", "Phantom"))
        half = lambda pat: [x / 2 for x in pat]
        double = lambda pat: [x * 2 for x in pat]
        self.assertEqual(center, [16, 5, 2.5, 5])
        self.assertEqual(out["Center2"]["picked"], half(center))
        self.assertEqual(out["CenterX2"]["picked"], double(center))
        self.assertEqual(out["Hidden2"]["picked"], half(hidden))
        self.assertEqual(out["HiddenX2"]["picked"], double(hidden))
        self.assertEqual(out["Dashed2"]["picked"], half(hidden))
        self.assertEqual(out["DashedX2"]["picked"], double(hidden))
        self.assertEqual(out["DashDot"]["picked"], center)
        self.assertEqual(out["DashDot2"]["picked"], half(center))
        self.assertEqual(out["DashDotX2"]["picked"], double(center))
        self.assertEqual(out["Phantom2"]["picked"], half(phantom))
        self.assertEqual(out["Divide"]["picked"], out["Border"]["picked"])

    def test_company_aliases_are_not_read_as_sizes(self):
        # "D2" is a company alias for a hidden line, not a half-size "D".
        script = ("var layers = [];\n" + _between(self.html, "function cblLtAliasV3Clean(v){", "function cblLtAliasV3ApplyData(){")
                  + "process.stdout.write(JSON.stringify([cblLtAliasV3Pattern('D2'), cblLtAliasV3Pattern('HID'),"
                  " cblLtAliasV3Pattern('Hidden'), cblLtAliasV3DrawNorm('CEN'), cblLtAliasV3DrawNorm('CENTERX2'),"
                  " cblLtAliasV3DrawNorm('Continuous'), cblLtAliasV3Norm('CENTER2')]));")
        d2, hid, hidden, cen, centerx2, cont, saved = self.run_node(script)
        self.assertEqual(d2, hidden)
        self.assertEqual(hid, hidden)
        self.assertEqual((cen, centerx2, cont), ("Center", "CenterX2", "Continuous"))
        # What a save reads is unchanged.
        self.assertEqual(saved, "Center")

    def test_dxf_linetype_table_scales_2_and_x2(self):
        html = self.html
        add_ltypes = _between(html, "  function addLtypes(out,used){", "\n")
        out = self.run_node(DXF_LTYPE_HARNESS % {
            "canonical": _between(html, "  function canonicalLT(raw){", "\n  function dxfLTName(v){"),
            "dxf_name": _between(html, "  function dxfLTName(v){", "\n"),
            "bucket": _between(html, "  function ltBucket(v){", "\n"),
            "add_ltypes": add_ltypes,
            "names": json.dumps(["Center", "Center2", "CenterX2", "Hidden", "Hidden2", "DashDot2"])})
        self.assertEqual(out["CENTER"], [1.25, -0.25, 0.25, -0.25])
        self.assertEqual(out["CENTER2"], [x / 2 for x in out["CENTER"]])
        self.assertEqual(out["CENTERX2"], [x * 2 for x in out["CENTER"]])
        self.assertEqual(out["HIDDEN2"], [x / 2 for x in out["HIDDEN"]])
        # DashDot2 was saved under DASHDOT (its size was lost in the editor's name).
        self.assertIn("DASHDOT2", out)
        self.assertNotIn("DASHDOT", out)
