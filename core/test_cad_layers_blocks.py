import json
import subprocess
from unittest import skipUnless

from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import NODE, _build_ops_source, _html

RULES_START = '<script id="CBL_AUTOCAD_LAYER_BLOCK_RULES_V1_SCRIPT">'


def _rules_source(html):
    start = html.index(RULES_START) + len(RULES_START)
    return html[start:html.index("</script>", start)]


RULES_HARNESS = """
const window = globalThis;
window.addEventListener = function(){};
const document = {readyState: 'complete', addEventListener: function(){}, querySelectorAll: function(){ return []; },
                  getElementById: function(){ return null; }, body: null};
window.layers = %(layers)s;
window.shapes = %(shapes)s;
window.actLay = %(act)s;
window.sel = [];
window.blocks = {};
window.tool = 'select';
window.blkIns = null;
window.CBL_CAD_RUNTIME_CONFIG = {freeDwgBrowser: %(dwg)s};
window.CBL_FREE_DWG_ORIGINAL_LAYER_NAMES = %(file)s;
var hints = [], answers = %(answers)s;
window.setHint = function(m){ hints.push(m); };
window.prompt = function(){ return answers.shift(); };
window.setActLayer = function(id){ window.actLay = id; };
var nextLayerId = 100;
window.addLayer = function(){ var id = nextLayerId++; window.layers.push({id: id, name: '레이어 ' + window.layers.length, color: '#3b82f6'}); window.actLay = id; };
window.changeSelLayer = function(id){ window.sel.forEach(function(s){ s.layId = id; }); };
window.makeBlock = function(){ hints.push('base makeBlock'); };
window.startInsert = function(){ hints.push('base startInsert'); };
window.execCmd = function(v){ hints.push('base ' + v); };
window.explode = function(){ hints.push('base explode'); };
window.saveH = function(){ window.saves = (window.saves || 0) + 1; };
window.updUI = function(){};
window.setTool = function(t){ window.tool = t; if(t !== 'blockinsert') window.blkIns = null; };
window.cblParsePointInputV1 = function(t){ var m = /^(-?[0-9.]+),(-?[0-9.]+)$/.exec(String(t).trim()); return m ? {x: +m[1], y: +m[2]} : null; };
window.cblExpandBlockSelectionV1 = function(list){
  var out = list.slice();
  list.forEach(function(r){ window.shapes.forEach(function(s){ if(s.owner && s.owner === (r.handle || r.cblKey) && out.indexOf(s) < 0) out.push(s); }); });
  return out;
};
window.mvS = function(s, dx, dy){ if(s.type === 'line'){ s.x1 += dx; s.y1 += dy; s.x2 += dx; s.y2 += dy; } else { s.x += dx; s.y += dy; } };
window.dupSel = function(){
  var key = 'copy' + window.shapes.length;
  var d = window.sel.map(function(s){
    var c = JSON.parse(JSON.stringify(s)); window.mvS(c, 20, -20);
    if(c.type === 'blockref'){ c.cblCopiedFromHandle = c.handle; delete c.handle; delete c.sourceHandle; c.cblKey = key; } else { c.owner = key; }
    return c;
  });
  d.forEach(function(c){ window.shapes.push(c); });
  window.sel = d;
};
%(script)s
process.stdout.write(JSON.stringify((function(){ %(body)s })()));
"""

ZERO = {"id": 1, "name": "0", "color": "#ffffff", "visible": True, "locked": False}
WALL = {"id": 2, "name": "WALL", "color": "#00ff00", "visible": True, "locked": False}
NEW = {"id": 3, "name": "NEW", "color": "#ff0000", "visible": True, "locked": False}


def _line_on(layer_id, **extra):
    shape = {"type": "line", "layId": layer_id, "x1": 0, "y1": 0, "x2": 10, "y2": 0}
    shape.update(extra)
    return shape


@skipUnless(NODE, "node is required to execute the CAD editor helpers")
class CadLayerRuleTests(SimpleTestCase):
    """Layer 0 stays, layers with objects stay, and a DWG's own layers are not renamed or deleted."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.script = _rules_source(_html())

    def run_rules(self, body, layers=(ZERO, WALL, NEW), shapes=(), act=1, dwg=True, file=("0", "WALL"), answers=()):
        script = RULES_HARNESS % {"layers": json.dumps(list(layers)), "shapes": json.dumps(list(shapes)), "act": act,
                                  "dwg": json.dumps(dwg), "file": json.dumps(list(file)), "answers": json.dumps(list(answers)),
                                  "script": self.script, "body": body}
        run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def names(self):
        return "window.layers.map(function(l){ return l.name; })"

    def test_layer_0_is_never_renamed_or_deleted(self):
        result = self.run_rules("return [window.deleteLayer(), window.renameLayer(), hints, %s];" % self.names(), answers=["X"])
        self.assertEqual(result[:2], [False, False])
        self.assertEqual(result[2], ["'0' 레이어는 지울 수 없습니다", "'0' 레이어 이름은 바꿀 수 없습니다"])
        self.assertEqual(result[3], ["0", "WALL", "NEW"])

    def test_a_layer_with_objects_is_not_deleted(self):
        result = self.run_rules("return [window.deleteLayer(), hints[0], %s, window.shapes[0].layId];" % self.names(),
                                act=3, shapes=[_line_on(3), _line_on(3)])
        self.assertFalse(result[0])
        self.assertIn("객체 2개가 있어 지울 수 없습니다", result[1])
        self.assertEqual(result[2], ["0", "WALL", "NEW"])
        self.assertEqual(result[3], 3)

    def test_an_empty_new_layer_is_deleted_and_0_becomes_current(self):
        result = self.run_rules("return [window.deleteLayer(), %s, window.actLay, hints[0]];" % self.names(), act=3)
        self.assertEqual(result[:3], [True, ["0", "WALL"], 1])
        self.assertEqual(result[3], "레이어 'NEW'를 지웠습니다")

    def test_a_layer_of_the_dwg_file_is_neither_deleted_nor_renamed(self):
        result = self.run_rules("return [window.deleteLayer(), window.renameLayer(), hints, %s];" % self.names(),
                                act=2, answers=["WALL2"])
        self.assertEqual(result[:2], [False, False])
        self.assertIn("DWG 파일에 들어 있어 아직 지울 수 없습니다", result[2][0])
        self.assertIn("DWG 파일에 들어 있어 아직 이름을 바꿀 수 없습니다", result[2][1])
        self.assertEqual(result[3], ["0", "WALL", "NEW"])
        # Outside a DWG (a .wcd drawing) the file's layer list does not apply.
        result = self.run_rules("return [window.deleteLayer(), %s];" % self.names(), act=2, dwg=False)
        self.assertEqual(result, [True, ["0", "NEW"]])

    def test_rename_checks_the_name(self):
        result = self.run_rules("""
            var r = [window.renameLayer(), window.renameLayer(), window.renameLayer(), window.renameLayer()];
            return [r, hints, window.layers[2].name];
        """, act=3, answers=["벽/A", "wall", "defpoints", "  벽체 "])
        self.assertEqual(result[0], [False, False, False, True])
        self.assertIn("쓸 수 없습니다", result[1][0])
        self.assertEqual(result[1][1:3], ["'wall' 레이어가 이미 있습니다", "'defpoints' 레이어가 이미 있습니다"])
        self.assertEqual(result[2], "벽체")

    def test_new_layers_get_unique_names_and_index_colours(self):
        result = self.run_rules("""
            window.addLayer(); window.addLayer();
            window.actLay = 100; window.deleteLayer(); window.addLayer();
            return window.layers.slice(3).map(function(l){ return [l.name, l.color, l.aci, window.actLay === l.id]; });
        """, layers=[ZERO, WALL, {"id": 3, "name": "레이어1", "color": "#ffffff"}], dwg=False)
        # Names skip the ones in use; colours are AutoCAD index colours, saved exactly.
        self.assertEqual(result, [["레이어3", "#00ffff", 4, False], ["레이어2", "#00ffff", 4, True]])

    def test_select_all_skips_layers_that_are_off_or_locked(self):
        layers = [ZERO, dict(WALL, visible=False), dict(NEW, locked=True)]
        shapes = [_line_on(1, n=1), _line_on(2, n=2), _line_on(3, n=3)]
        result = self.run_rules("return window.cblSelectableShapesV1().map(function(s){ return s.n; });", layers=layers, shapes=shapes)
        self.assertEqual(result, [1])

    def test_layer_commands(self):
        shapes = [_line_on(2, n=1), _line_on(1, n=2)]
        result = self.run_rules("""
            window.sel = [window.shapes[0]]; window.execCmd('laymcur'); var cur = window.actLay;
            window.actLay = 3; window.sel = [window.shapes[1]]; window.execCmd('LAYCUR');
            window.execCmd('LINE');
            return [cur, window.shapes[1].layId, window.saves, hints];
        """, shapes=shapes)
        self.assertEqual(result[:3], [2, 3, 1])
        self.assertEqual(result[3], ["현재 레이어: 'WALL'", "객체 1개를 현재 레이어 'NEW'로 옮겼습니다", "base LINE"])


@skipUnless(NODE, "node is required to execute the CAD editor helpers")
class CadDwgBlockTests(SimpleTestCase):
    """The blocks of an opened DWG are listed and inserted; a new block is not made in a DWG."""

    SHAPES = [
        {"type": "blockref", "name": "C1", "x": 1000, "y": 1000, "handle": "96", "sourceHandle": "96", "rotation": 0.5},
        {"type": "line", "owner": "96", "x1": 900, "y1": 900, "x2": 1100, "y2": 900},
        {"type": "blockref", "name": "C1", "x": 9000, "y": 1000, "handle": "98", "sourceHandle": "98", "rotation": 0},
        {"type": "line", "owner": "98", "x1": 8900, "y1": 900, "x2": 9100, "y2": 900},
        {"type": "blockref", "name": "*D3", "x": 0, "y": 0, "handle": "A0", "sourceHandle": "A0"},
    ]

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.script = _rules_source(_html())

    def run_blocks(self, body, dwg=True, answers=()):
        script = RULES_HARNESS % {"layers": json.dumps([ZERO]), "shapes": json.dumps(self.SHAPES), "act": 1,
                                  "dwg": json.dumps(dwg), "file": json.dumps(["0"]), "answers": json.dumps(list(answers)),
                                  "script": self.script, "body": body}
        run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_named_blocks_of_the_drawing_are_listed(self):
        result = self.run_blocks("var b = window.cblDwgBlocksV1(); return Object.keys(b).map(function(k){ return [k, b[k].count, b[k].rep.handle]; });")
        # Anonymous (*D) blocks are left out; the unrotated reference is the one copied.
        self.assertEqual(result, [["C1", 2, "98"]])

    def test_insert_places_a_copy_of_the_block_at_the_point(self):
        result = self.run_blocks("""
            window.execCmd('INSERT');
            var placing = [window.tool, window.blkIns];
            window.execCmd('5000,7000');
            var added = window.shapes.slice(5);
            return [placing, added.map(function(s){ return [s.type, s.x, s.y, s.x1, s.y1, s.cblCopiedFromHandle || null]; }), window.tool, window.blkIns, hints.pop()];
        """, answers=["c1"])
        self.assertEqual(result[0], ["blockinsert", {"name": "C1", "dwg": True}])
        self.assertEqual(result[1], [["blockref", 5000, 7000, None, None, "98"], ["line", None, None, 4900, 6900, None]])
        self.assertEqual(result[2:], ["select", None, "'C1' 블록을 넣었습니다"])

    def test_a_new_block_is_not_made_in_a_dwg(self):
        result = self.run_blocks("window.execCmd('BLOCK'); window.makeBlock(); return hints;")
        self.assertEqual(len(result), 2)
        self.assertTrue(all("새 블록 만들기를 아직 저장할 수 없어" in h for h in result))
        result = self.run_blocks("window.makeBlock(); window.execCmd('EXPLODE'); return hints;", dwg=False)
        self.assertEqual(result, ["base makeBlock", "base explode"])

    def test_unknown_block_name(self):
        result = self.run_blocks("window.startInsert(); return [window.tool, hints];", answers=["DOOR"])
        self.assertEqual(result, ["select", ["'DOOR' 블록이 없습니다"]])


@skipUnless(NODE, "node is required to execute the CAD editor helpers")
class CadDwgLinetypeTableTests(SimpleTestCase):
    def test_linetypes_are_read_from_the_tables(self):
        dxf = "\n".join([
            "  0", "SECTION", "  2", "TABLES",
            "  0", "TABLE", "  2", "VPORT", " 70", "0", "  0", "ENDTAB",
            "  0", "TABLE", "  2", "LTYPE", " 70", "3",
            "  0", "LTYPE", "  2", "ByBlock", " 70", "0",
            "  0", "LTYPE", "  2", "Continuous", " 70", "0", "  3", "Solid line",
            "  0", "LTYPE", "  2", "DASHED", " 70", "0", " 49", "12.7",
            "  0", "ENDTAB", "  0", "ENDSEC", "  0", "SECTION", "  2", "ENTITIES", "  0", "ENDSEC", "  0", "EOF",
        ])
        script = "%s\nprocess.stdout.write(JSON.stringify([window.cblDxfLinetypesV1(%s), window.cblDxfLinetypesV1('0\\nSECTION\\n2\\nENTITIES')]));" % (
            RULES_HARNESS.split("%(script)s")[0] % {"layers": "[]", "shapes": "[]", "act": 1, "dwg": "true", "file": "[]",
                                                     "answers": "[]"} + _rules_source(_html()), json.dumps(dxf))
        run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), [["ByBlock", "Continuous", "DASHED"], None])


NEW_LAYER_OPS_HARNESS = """
const window = {CBL_ACADSHARP_FULL_DXF_ACTIVE: true, CBL_CAD_TEXT_STYLES_V1: {}};
window.layers = %(layers)s;
%(helpers)s
%(setup)s
window.CBL_FREE_DWG_ORIGINAL_SHAPES = [];
window.shapes = %(shapes)s;
process.stdout.write(JSON.stringify(buildOps().ops.map(function(o){ return [o.type, o.name || o.layer, o.aci != null ? o.aci : (o.color != null ? o.color : null), !!o.locked]; })));
"""

LAYER0 = {"id": 1, "name": "0", "color": "#ffffff", "cblRawLineType": "Continuous", "cblLineWeightRaw": -3,
          "visible": True, "locked": False}


@skipUnless(NODE, "node is required to execute the CAD save helpers")
class CadNewLayerSaveOpsTests(SimpleTestCase):
    """New layers reach the DWG with their colour and state, the first tab of the page included."""

    def ops(self, layers, shapes=(), setup=""):
        script = NEW_LAYER_OPS_HARNESS % {"layers": json.dumps(list(layers)), "helpers": _build_ops_source(_html()),
                                          "setup": setup, "shapes": json.dumps(list(shapes))}
        run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return [tuple(o) for o in json.loads(run.stdout)]

    def test_first_tab_saves_new_layer_colour(self):
        # The tab the page opens with has no layer baseline at all.
        red = {"id": 2, "name": "벽체", "color": "#ff0000", "cblRawLineType": "Continuous", "cblLineWeightRaw": -3, "visible": True}
        line = {"type": "line", "layId": 2, "x1": 0, "y1": 0, "x2": 100, "y2": 0, "cblRawAci": 256, "cblRawLineType": "ByLayer"}
        ops = self.ops([LAYER0, red], [line])
        self.assertEqual(ops, [("create_layer", "벽체", 1, False), ("update_layer", "벽체", 1, False), ("add_line", "벽체", 256, False)])

    def test_empty_new_layers_are_kept(self):
        empty = {"id": 2, "name": "EMPTY", "color": "#ffff00", "cblRawLineType": "Continuous", "cblLineWeightRaw": -3,
                 "visible": True, "locked": True}
        setup = "window.CBL_FREE_DWG_ORIGINAL_LAYER_NAMES=['0'];window.CBL_FREE_DWG_ORIGINAL_LAYER_PROPS_V1=cblLayerPropsSnapshotV1([window.layers[0]]);"
        ops = self.ops([LAYER0, empty], setup=setup)
        self.assertEqual(ops, [("create_layer", "EMPTY", 2, False), ("update_layer", "EMPTY", 2, True)])

    def test_layer_0_of_a_new_drawing(self):
        self.assertEqual(self.ops([LAYER0]), [])
        self.assertEqual(self.ops([dict(LAYER0, color="#ff0000")]), [("update_layer", "0", 1, False)])


class CadLayerBlockWiringTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.html = _html()

    def test_ctrl_a_and_block_insert_use_the_rules(self):
        self.assertIn("else if(e.key==='a'){e.preventDefault();sel=typeof cblSelectableShapesV1==='function'?cblSelectableShapesV1():shapes.slice();", self.html)
        self.assertIn("if(blkIns.dwg&&typeof cblInsertDwgBlockAtV1==='function'){cblInsertDwgBlockAtV1(blkIns.name,wp);return;}", self.html)

    def test_each_drawing_tab_keeps_its_linetypes(self):
        self.assertIn("window.CBL_FREE_DWG_LINETYPES_V1 = typeof window.cblDxfLinetypesV1 === 'function' ? window.cblDxfLinetypesV1(result && result.dxf) : null;", self.html)
        self.assertIn("'CBLCAD_V29_BASE_SHAPE_COUNT','CBL_FREE_DWG_LINETYPES_V1'];", self.html)
        self.assertEqual(self.html.count("window.CBL_FREE_DWG_ORIGINAL_LAYER_PROPS_V1={};window.CBL_FREE_DWG_LINETYPES_V1=null;"), 2)
        self.assertIn("window.CBL_FREE_DWG_ORIGINAL_LAYER_NAMES=[];window.CBL_FREE_DWG_LINETYPES_V1=null;", self.html)

    def test_layer_panel_shows_no_developer_notes(self):
        self.assertIn("#pp-layer .cbl-layer-original-note-v2,#pp-layer .cbl-lay-style-note-v1,#pp-layer .cbl-lay-mini-note{display:none!important;}", self.html)

    def test_rules_load_last(self):
        self.assertGreater(self.html.index(RULES_START), self.html.index('<script id="CBL_FREE_BROWSER_FILE_CONTROLLER_V1_SCRIPT">'))
