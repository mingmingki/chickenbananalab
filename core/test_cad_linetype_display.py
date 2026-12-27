import json
import re
import subprocess
from unittest import skipUnless

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _html

# The names the layer panel's linetype list offers (ByLayer/ByBlock aside).
LAYER_ROW_LINETYPES = ["Continuous", "Hidden", "Hidden2", "HiddenX2", "Dashed", "Dashed2", "DashedX2", "Center",
                       "Center2", "CenterX2", "Dotted", "DashDot", "DashDot2", "DashDotX2", "DashDotDot", "Phantom",
                       "Phantom2", "Border", "Divide"]


def _writer_linetype_name(name):
    """The name the writer saves an editor linetype under (Program.StandardLineTypeKey)."""
    key = re.sub(r"[^0-9A-Z]", "", name.upper())
    if key.startswith("DOTTED"):
        return "DOT" + key[len("DOTTED"):]
    if key.startswith("DASHDOTDOT"):
        return "DIVIDE" + key[len("DASHDOTDOT"):]
    return key


def _static_cache_source(html):
    start = html.index("// CBL_RENDER_STATIC_CACHE_V1_1")
    return html[start:html.index("function cblRenderStaticCacheStatusV11(){", start)]


def _between(html, start_marker, end_marker):
    start = html.index(start_marker)
    return html[start:html.index(end_marker, start)]


STATIC_CACHE_HARNESS = """
var stub = function(){};
var drawn = 0;
function fakeCtx(){ return {clearRect: stub, save: stub, restore: stub, translate: stub, scale: stub, setTransform: stub, drawImage: stub}; }
var document = {createElement: function(){ return {width: 0, height: 0, getContext: function(){ return fakeCtx(); }}; }};
var cvs = {width: 800, height: 600}, ctx = fakeCtx(), vOff = {x: 0, y: 0}, vScale = 1, tool = 'select', sel = [];
var layers = [{id: 1, name: '0', visible: true, color: '#ffffff', lineWidth: 0, cblRawLineType: 'Continuous', cblLineType: 'Continuous'},
              {id: 2, name: 'WALL', visible: true, color: '#00ff00', lineWidth: 0, cblRawLineType: 'Continuous', cblLineType: 'Continuous'}];
var shapes = [{type: 'line', layId: 2, x1: 0, y1: 0, x2: 10, y2: 0}];
function getLayerFastV1(id){ return layers.find(function(l){ return l.id === id; }); }
function drawShape(){ drawn++; }
function cblSharpV1(canvas){ return canvas; }
function cblShownLayerV1(s){ return getLayerFastV1(s.layId); }
%(module)s
var out = [];
function frame(){ cblRenderStaticCachedV11(); out.push(__cblStaticStatsV11.builds); }
frame(); frame();
var wall = layers[1];
wall.cblRawLineType = 'Phantom'; wall.cblLineType = 'Phantom'; frame();
wall.cblLineWeightKind = 'mm'; wall.cblLineWeightMm = 0.5; frame();
wall.linetype = 'dash-dot'; frame();
frame();
process.stdout.write(JSON.stringify({builds: out, drawn: drawn}));
"""

PATTERN_HARNESS = """
var layers = [];
%(layer_wide)s
%(canonical)s
%(v3)s
var names = %(names)s, out = {};
function drawn(raw){
  // A layer whose linetype is `raw`, after the layer modules' passes (the
  // linetype panel's canonical name, then the four-way layer rows) and a
  // ByLayer line on it, as the renderer's apSt reads them.
  var layer = {id: 2, name: 'L', cblRawLineType: raw, cblLineType: canonicalLT(raw)};
  layer.lineType = layer.linetype = layer.dash = layer.cblLineType;
  layer.linetype = cblNormLineType(layer.linetype || layer.lineType || layer.dash);
  layer.lineType = layer.linetype;
  layers = [layer];
  var line = {type: 'line', layId: 2, cblLineType: layer.cblLineType, lineType: layer.cblLineType, dash: layer.linetype, linetype: layer.linetype};
  return cblLtAliasV3Pattern(cblLtAliasV3ShapeLt(line, true));
}
names.forEach(function(pair){ out[pair[0]] = {picked: drawn(pair[0]), reopened: drawn(pair[1])}; });
out.__save = [cblLtAliasV3Norm('dash-dot'), cblLtAliasV3Norm('DashDotDot'), cblLtAliasV3Norm('Phantom')];
process.stdout.write(JSON.stringify(out));
"""


@skipUnless(NODE, "node is required to execute the CAD editor helpers")
class CadLinetypeDisplayTests(SimpleTestCase):
    """A linetype picked for a layer draws at once, as the saved drawing draws when reopened."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.html = _html()

    def run_node(self, script):
        run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_the_cached_drawing_is_redrawn_when_a_layer_linetype_or_lineweight_changes(self):
        # The cached bitmap was kept (Phantom drawn solid) until the next zoom or pan.
        out = self.run_node(STATIC_CACHE_HARNESS % {"module": _static_cache_source(self.html)})
        self.assertEqual(out["builds"], [1, 1, 2, 3, 4, 4])

    def test_every_layer_linetype_draws_as_it_does_after_a_reopen(self):
        html = self.html
        layer_wide = _between(html, "  function cblNormLineType(v) {", "\n  function cblNormalizeLayer(l) {")
        canonical = _between(html, "  function canonicalLT(raw){", "\n  function dxfLTName(v){")
        v3 = _between(html, "function cblLtAliasV3Clean(v){", "function cblLtAliasV3ApplyData(){")
        names = [[name, _writer_linetype_name(name)] for name in LAYER_ROW_LINETYPES]
        out = self.run_node(PATTERN_HARNESS % {"layer_wide": layer_wide, "canonical": canonical, "v3": v3,
                                               "names": json.dumps(names)})
        save = out.pop("__save")
        for name, drawn in out.items():
            with self.subTest(name=name):
                self.assertEqual(drawn["picked"], drawn["reopened"])
                if name == "Continuous":
                    self.assertEqual(drawn["picked"], [])
                else:
                    self.assertTrue(drawn["picked"], name)
        hidden, center = out["Hidden"]["picked"], out["Center"]["picked"]
        # Center and DashDot are dash-dot lines, not Hidden's dashes; DashDotDot is saved as DIVIDE.
        self.assertNotEqual(center, hidden)
        self.assertEqual(out["DashDot"]["picked"], center)
        self.assertEqual(out["DashDotDot"]["picked"], out["Divide"]["picked"])
        self.assertEqual(out["Phantom"]["picked"], [16, 4, 2.5, 4, 2.5, 4])
        # Only the drawing changed: what a save reads for a linetype stays as it was.
        self.assertEqual(save, ["Hidden", "Hidden", "Phantom"])

    def test_only_the_renderer_uses_the_drawing_names(self):
        self.assertEqual(self.html.count("cblLtAliasV3ShapeLt(s, true)"), 1)
        apst = _between(self.html, "function cblLtAliasV3InstallApSt(){", "window.apSt = apSt;")
        self.assertIn("var lt = cblLtAliasV3ShapeLt(s, true);", apst)
