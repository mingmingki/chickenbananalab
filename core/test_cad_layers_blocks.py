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
window.getBB = function(s){ if(s.type === 'line') return {x: Math.min(s.x1, s.x2), y: Math.min(s.y1, s.y2), w: Math.abs(s.x2 - s.x1), h: Math.abs(s.y2 - s.y1)};
  if(s.type === 'circle') return {x: s.cx - s.r, y: s.cy - s.r, w: 2 * s.r, h: 2 * s.r}; return {x: s.x, y: s.y, w: 0, h: 0}; };
window.cloneJ = function(x){ return JSON.parse(JSON.stringify(x)); };
window.updBlkList = function(){};
window.mvS = function(s, dx, dy){ if(s.type === 'line'){ s.x1 += dx; s.y1 += dy; s.x2 += dx; s.y2 += dy; } else if(s.type === 'circle'){ s.cx += dx; s.cy += dy; } else { s.x += dx; s.y += dy; } };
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
    """Layer 0 stays, layers with objects stay, and a DWG's own layers are renamed and deleted by the save."""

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

    def test_a_layer_used_inside_a_block_made_here_is_not_deleted(self):
        # B moved WALL's lines into E2EBLK, inserted on layer 0: the save would be refused.
        result = self.run_rules("""
            window.blocks = {E2EBLK: {shapes: [%s, %s, %s]}, OTHER: {shapes: [%s]}};
            return [window.deleteLayer(), hints[0], %s, window.CBL_FREE_DWG_DELETED_LAYERS_V1 || null];
        """ % (json.dumps(_line_on(2)), json.dumps(_line_on(2)), json.dumps(_line_on(2)), json.dumps(_line_on(1)), self.names()),
            act=2, shapes=[{"type": "blockref", "name": "E2EBLK", "x": 0, "y": 0, "layId": 1}])
        self.assertEqual(result, [False, "'WALL' 레이어는 블록 'E2EBLK' 안의 객체 3개가 쓰고 있어 지울 수 없습니다. "
                                         "블록 정의에 쓰인 레이어는 그 블록 정의가 남아 있는 동안 지울 수 없습니다",
                                  ["0", "WALL", "NEW"], None])

    def test_a_layer_used_inside_a_block_of_the_opened_dwg_names_the_block(self):
        # Two inserts of E2EBLK show its three lines twice; they are one definition's three objects.
        pieces = [_line_on(2, blockChild=True, parentBlockName="E2EBLK", parentInsertName="E2EBLK", sourceHandle=h,
                           ownerSourceHandle=owner)
                  for owner in ("96", "98") for h in ("54", "55", "56")]
        inserts = [{"type": "blockref", "name": "E2EBLK", "x": 0, "y": 0, "layId": 1, "handle": h} for h in ("96", "98")]
        result = self.run_rules("return [window.deleteLayer(), hints[0]];", act=2, shapes=inserts + pieces)
        self.assertEqual(result, [False, "'WALL' 레이어는 블록 'E2EBLK' 안의 객체 3개가 쓰고 있어 지울 수 없습니다. "
                                         "블록 정의에 쓰인 레이어는 그 블록 정의가 남아 있는 동안 지울 수 없습니다"])
        # Objects of the drawing itself are named first: those can be moved or erased here.
        attrib = _line_on(2, blockChild=True, parentBlockName="E2EBLK", rawDxfType="ATTRIB", sourceHandle="57")
        dimension_piece = _line_on(2, blockChild=True, parentBlockName="*D1", cblOwnerTypeV1="DIMENSION", sourceHandle="60")
        for extra in (_line_on(2), attrib, dimension_piece):
            with self.subTest(extra=extra):
                result = self.run_rules("return [window.deleteLayer(), hints[0]];", act=2, shapes=inserts + pieces + [extra])
                self.assertEqual(result[0], False)
                self.assertTrue(result[1].startswith("'WALL' 레이어에 객체 1개가 있어 지울 수 없습니다"), result[1])

    def test_a_renamed_layer_of_the_file_keeps_its_editor_name_for_the_save(self):
        result = self.run_rules("""
            window.renameLayer(); window.deleteLayer();
            var d = window.CBL_FREE_DWG_DELETED_LAYERS_V1; return [d.slice(), d.labels];
        """, act=2, answers=["벽체"])
        self.assertEqual(result, [["WALL"], {"WALL": "벽체"}])

    def test_an_empty_new_layer_is_deleted_and_0_becomes_current(self):
        result = self.run_rules("return [window.deleteLayer(), %s, window.actLay, hints[0]];" % self.names(), act=3)
        self.assertEqual(result[:3], [True, ["0", "WALL"], 1])
        self.assertEqual(result[3], "레이어 'NEW'를 지웠습니다")

    def test_a_layer_of_the_dwg_file_keeps_its_file_name_until_the_save(self):
        # Renamed twice: the save renames the file's WALL, once.
        result = self.run_rules("""
            var r = [window.renameLayer(), window.renameLayer()], wall = window.layers[1];
            return [r, wall.name, wall._cblDwgName, window.cblDwgLayerNameV1(wall), window.cblDwgLayerNameV1(window.layers[2])];
        """, act=2, answers=["벽체", "벽체2"])
        self.assertEqual(result, [[True, True], "벽체2", "WALL", "WALL", None])
        # Renamed back, it is the file's layer under its own name again.
        result = self.run_rules("window.renameLayer(); window.renameLayer(); return window.cblDwgLayerNameV1(window.layers[1]);",
                                act=2, answers=["A", "WALL"])
        self.assertEqual(result, "WALL")
        # A new layer named like the renamed layer's old name is a new layer.
        result = self.run_rules("""
            window.renameLayer(); window.layers[2].name = 'WALL';
            return [window.cblDwgLayerNameV1(window.layers[1]), window.cblDwgLayerNameV1(window.layers[2])];
        """, act=2, answers=["벽체"])
        self.assertEqual(result, ["WALL", None])

    def test_an_empty_layer_of_the_dwg_file_is_deleted_by_the_save(self):
        result = self.run_rules("window.renameLayer(); return [window.deleteLayer(), window.CBL_FREE_DWG_DELETED_LAYERS_V1, %s];" % self.names(),
                                act=2, answers=["벽체"])
        self.assertEqual(result, [True, ["WALL"], ["0", "NEW"]])
        # A layer the file does not have is just removed; outside a DWG nothing is recorded.
        self.assertEqual(self.run_rules("return [window.deleteLayer(), window.CBL_FREE_DWG_DELETED_LAYERS_V1 || null];", act=3),
                         [True, None])
        self.assertEqual(self.run_rules("return [window.deleteLayer(), window.CBL_FREE_DWG_DELETED_LAYERS_V1 || null];", act=2, dwg=False),
                         [True, None])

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
    """The blocks of an opened DWG are listed and inserted; B makes a block the save can define."""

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

    # What making a block asks of the rest of the editor.
    PAGE = """
        window.cblIsDimV1 = function(){ return false; };
        window.cblIsBlockChildV1 = function(s){ return !!s.owner || !!s.rendererOnly; };
        window.cblBlockKeyV1 = function(s){ return s.cblBlockKey || s.ownerSourceHandle || s.owner || ''; };
        window.cblMakeStandaloneShapeV1 = function(c){ delete c.handle; delete c.sourceHandle; delete c.owner; return c; };
        window.cblBlockHasPartsV1 = function(){ return true; };
        window.cblShowByLayerV1 = function(c, l){ c.stroke = l.color; };
    """

    def test_a_new_block_is_made_of_any_objects_with_the_base_point_given(self):
        result = self.run_blocks(self.PAGE + """
            window.shapes.push({type: 'line', layId: 1, x1: 0, y1: 0, x2: 100, y2: 0}, {type: 'circle', layId: 1, cx: 50, cy: 50, r: 10});
            var made = window.cblMakeDwgBlockV1(window.shapes.slice(5), {x: 100, y: 0}, ' BLK1 '), own = window.cblOwnBlocksV1.BLK1;
            var ref = made.ref, parts = window.shapes.slice(6);
            return [made.count, own.source, [ref.type, ref.name, ref.x, ref.y, ref.layId, ref.cblRawAci, ref.cblRawLineType, ref.cblRawLineWeight],
                    parts.map(function(p){ return [p.type, p.x1, p.cx, p.rendererOnly, p.cblBlockKey === ref.cblBlockKey, p.cblRawLayer]; }), window.shapes.length, window.sel.length];
        """)
        self.assertEqual(result[0], 2)
        # What the save writes: the objects themselves, with the base point at 0,0.
        self.assertEqual([(s["type"], s.get("x1"), s.get("cx"), s.get("cy"), s.get("rendererOnly")) for s in result[1]],
                         [("line", -100, None, None, None), ("circle", None, -50, 50, None)])
        self.assertEqual(result[2], ["blockref", "BLK1", 100, 0, 1, 256, "ByLayer", -1])
        # What is seen: the parts, in their old place, belonging to the reference.
        self.assertEqual(result[3], [["line", 0, None, True, True, "0"], ["circle", None, 50, True, True, "0"]])
        self.assertEqual(result[4:], [8, 0])

    def test_a_block_made_here_is_inserted_again(self):
        result = self.run_blocks(self.PAGE + """
            window.shapes.push({type: 'line', layId: 1, x1: 0, y1: 0, x2: 100, y2: 0});
            window.cblMakeDwgBlockV1([window.shapes[5]], {x: 0, y: 0}, 'BLK1');
            window.execCmd('INSERT'); window.execCmd('5000,7000');
            var refs = window.shapes.filter(function(s){ return s.name === 'BLK1' && s.type === 'blockref'; }), last = window.shapes[window.shapes.length - 1];
            return [refs.map(function(r){ return [r.x, r.y]; }), refs[0].cblBlockKey !== refs[1].cblBlockKey, last.x1, last.y1, last.cblBlockKey === refs[1].cblBlockKey, window.cblNextBlockNameV1()];
        """, answers=["blk1"])
        self.assertEqual(result, [[[0, 0], [5000, 7000]], True, 5000, 7000, True, "BLK2"])

    def test_a_new_block_needs_a_free_name(self):
        result = self.run_blocks(self.PAGE + """
            window.shapes.push({type: 'line', layId: 1, x1: 0, y1: 0, x2: 1, y2: 0});
            var before = window.shapes.length, line = [window.shapes[5]];
            var errors = ['c1', 'A/B', '  ', '*X'].map(function(n){ return window.cblMakeDwgBlockV1(line, {x: 0, y: 0}, n).error; });
            errors.push(window.cblMakeDwgBlockV1([], {x: 0, y: 0}, 'NEW').error, window.cblMakeDwgBlockV1([{type: 'cadgrid'}], {x: 0, y: 0}, 'NEW').error);
            return [errors, Object.keys(window.cblOwnBlocksV1), window.shapes.length === before];
        """)
        self.assertEqual(result[0][0], "'c1' 블록이 이미 있습니다. 다른 이름을 써 주세요")
        for message in result[0][1:4]:
            self.assertIn("블록 이름에는", message)
        self.assertEqual(result[0][4], "블록으로 만들 객체를 먼저 고르세요")
        self.assertIn("그리드는 블록에 넣을 수 없습니다", result[0][5])
        self.assertEqual(result[1:], [[], True])
        # Outside DWG mode the editor's own block commands stay.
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
            "  0", "ENDTAB",
            "  0", "TABLE", "  2", "BLOCK_RECORD", " 70", "2",
            "  0", "BLOCK_RECORD", "  5", "1F", "  2", "*Model_Space",
            "  0", "BLOCK_RECORD", "  5", "A1", "  2", "C1",
            "  0", "ENDTAB", "  0", "ENDSEC", "  0", "SECTION", "  2", "ENTITIES", "  0", "ENDSEC", "  0", "EOF",
        ])
        script = "%s\nprocess.stdout.write(JSON.stringify([window.cblDxfLinetypesV1(%s), window.cblDxfLinetypesV1('0\\nSECTION\\n2\\nENTITIES'), window.cblDxfTableNamesV1(%s, 'BLOCK_RECORD')]));" % (
            RULES_HARNESS.split("%(script)s")[0] % {"layers": "[]", "shapes": "[]", "act": 1, "dwg": "true", "file": "[]",
                                                     "answers": "[]"} + _rules_source(_html()), json.dumps(dxf), json.dumps(dxf))
        run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), [["ByBlock", "Continuous", "DASHED"], None, ["*Model_Space", "C1"]])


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

    def raw_ops(self, layers, shapes=(), setup=""):
        script = NEW_LAYER_OPS_HARNESS.replace(
            "buildOps().ops.map(function(o){ return [o.type, o.name || o.layer, o.aci != null ? o.aci : (o.color != null ? o.color : null), !!o.locked]; })",
            "buildOps().ops") % {"layers": json.dumps(list(layers)), "helpers": _build_ops_source(_html()),
                                  "setup": setup, "shapes": json.dumps(list(shapes))}
        run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    # The file has 0, WALL and OLD; the editor's lookup of a layer's file name
    # (the rules script's cblDwgLayerNameV1) is loaded with the rules.
    DWG_SETUP = ("window.CBL_FREE_DWG_ORIGINAL_LAYER_NAMES=['0','WALL','OLD'];"
                 "window.CBL_FREE_DWG_ORIGINAL_LAYER_PROPS_V1=cblLayerPropsSnapshotV1(['0','WALL','OLD'].map(function(n,i){return Object.assign({},window.layers[0],{id:10+i,name:n});}));"
                 "window.cblDwgLayerNameV1=function(l){var f=window.CBL_FREE_DWG_ORIGINAL_LAYER_NAMES;if(l._cblDwgName&&f.indexOf(l._cblDwgName)>=0)return l._cblDwgName;"
                 "if(f.indexOf(l.name)<0)return null;return window.layers.some(function(o){return o!==l&&o._cblDwgName===l.name;})?null:l.name;};")

    def test_renamed_and_deleted_layers_of_the_file(self):
        wall = dict(LAYER0, id=2, name="벽체", _cblDwgName="WALL")
        # A new layer takes the renamed layer's old name; the deleted one goes last.
        fresh = dict(LAYER0, id=3, name="WALL", color="#ff0000")
        line = {"type": "line", "layId": 2, "x1": 0, "y1": 0, "x2": 100, "y2": 0, "cblRawAci": 256, "cblRawLineType": "ByLayer"}
        ops = self.raw_ops([LAYER0, wall, fresh], [line], self.DWG_SETUP + "window.CBL_FREE_DWG_DELETED_LAYERS_V1=['OLD','OLD','0'];")
        self.assertEqual([(o["type"], o.get("name") or o.get("layer"), o.get("newName")) for o in ops], [
            ("rename_layer", "WALL", "벽체"), ("create_layer", "WALL", None), ("update_layer", "WALL", None),
            ("add_line", "벽체", None), ("delete_layer", "OLD", None)])
        # The renamed layer is compared with the file's WALL: an unchanged colour is not sent.
        self.assertFalse(any(o["type"] == "update_layer" and o["name"] == "벽체" for o in ops))

    def test_a_layer_renamed_before_it_was_deleted_carries_its_editor_name(self):
        # The writer names the file's layer when it refuses; the label is the name the user saw.
        setup = self.DWG_SETUP + "var d=['OLD','WALL'];d.labels={OLD:'옛 레이어',WALL:'WALL'};window.CBL_FREE_DWG_DELETED_LAYERS_V1=d;"
        ops = self.raw_ops([LAYER0], [], setup)
        self.assertEqual([o for o in ops if o["type"] == "delete_layer"],
                         [{"type": "delete_layer", "name": "OLD", "label": "옛 레이어"}, {"type": "delete_layer", "name": "WALL"}])

    def test_a_new_block_is_defined_before_its_first_insert(self):
        blocks = ("window.blocks={BLK1:{shapes:[{type:'line',layId:1,x1:-50,y1:0,x2:50,y2:0},{type:'circle',layId:1,cx:0,cy:0,r:10}]},"
                  "C1:{shapes:[{type:'line',layId:1,x1:0,y1:0,x2:1,y2:0}]}};window.CBL_FREE_DWG_BLOCK_NAMES_V1=['*Model_Space','C1'];")
        refs = [{"type": "blockref", "name": "BLK1", "x": 50, "y": 30, "layId": 1},
                {"type": "blockref", "name": "BLK1", "x": 500, "y": 30, "layId": 1},
                {"type": "blockref", "name": "C1", "x": 0, "y": 0, "layId": 1}]
        ops = self.raw_ops([LAYER0], refs, blocks)
        self.assertEqual([(o["type"], o.get("name") or o.get("blockName")) for o in ops],
                         [("create_block", "BLK1"), ("add_insert", "BLK1"), ("add_insert", "BLK1"), ("add_insert", "C1")])
        block = ops[0]
        self.assertEqual(block["basePoint"], [0, 0, 0])
        self.assertEqual([(e["type"], e.get("start"), e.get("center")) for e in block["entities"]],
                         [("add_line", [-50, 0, 0], None), ("add_circle", None, [0, 0, 0])])
        self.assertFalse(any("clientShapeId" in e for e in block["entities"]))
        self.assertEqual(self.raw_ops([LAYER0], refs[:1], blocks + "window.CBL_FREE_DWG_PENDING_BLOCK_NAMES_V1=null;") [0]["type"], "create_block")

    def test_a_block_made_with_b_is_written_with_everything_in_it(self):
        # New objects are added and an object of the file is cloned; a block inside comes first.
        line = {"type": "line", "layId": 1, "x1": -10, "y1": 0, "x2": 10, "y2": 0}
        ref = {"type": "blockref", "name": "IN", "x": 5, "y": 5, "layId": 1, "cblOwnBlockV1": True}
        own = {"OUT": {"source": [line, ref], "parts": []}, "IN": {"source": [dict(line, x2=99)], "parts": []}}
        shapes = [{"type": "blockref", "name": "OUT", "x": 50, "y": 30, "layId": 1, "cblRawAci": 256, "cblRawLineType": "ByLayer", "cblRawLineWeight": -1}]
        ops = self.raw_ops([LAYER0], shapes, "window.cblOwnBlocksV1=%s;" % json.dumps(own))
        self.assertEqual([(o["type"], o.get("name") or o.get("blockName")) for o in ops],
                         [("create_block", "IN"), ("create_block", "OUT"), ("add_insert", "OUT")])
        self.assertEqual([e["type"] for e in ops[0]["entities"]], ["add_line"])
        self.assertEqual([(e["type"], e.get("blockName")) for e in ops[1]["entities"]], [("add_line", None), ("add_insert", "IN")])
        self.assertFalse(any("clientShapeId" in e for o in ops[:2] for e in o["entities"]))
        # Its reference is ByLayer, as AutoCAD's BLOCK makes it.
        self.assertEqual((ops[2]["aci"], ops[2]["linetype"], ops[2]["lineweight"]), (256, "ByLayer", -1))

    def test_a_block_made_here_and_not_used_is_not_written(self):
        own = {"B1": {"source": [{"type": "line", "layId": 1, "x1": 0, "y1": 0, "x2": 1, "y2": 0}], "parts": []}}
        self.assertEqual(self.raw_ops([LAYER0], [], "window.cblOwnBlocksV1=%s;" % json.dumps(own)), [])

    def test_layer_0_of_a_new_drawing(self):
        self.assertEqual(self.ops([LAYER0]), [])
        self.assertEqual(self.ops([dict(LAYER0, color="#ff0000")]), [("update_layer", "0", 1, False)])


class CadLayerBlockWiringTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.html = _html()

    def test_ctrl_a_and_block_insert_use_the_rules(self):
        self.assertIn("else if(kLower==='a'){e.preventDefault();sel=typeof cblSelectableShapesV1==='function'?cblSelectableShapesV1():shapes.slice();", self.html)
        self.assertIn("if(blkIns.dwg&&typeof cblInsertDwgBlockAtV1==='function'){cblInsertDwgBlockAtV1(blkIns.name,wp);return;}", self.html)

    def test_each_drawing_tab_keeps_its_linetypes(self):
        self.assertIn("window.CBL_FREE_DWG_LINETYPES_V1 = typeof window.cblDxfLinetypesV1 === 'function' ? window.cblDxfLinetypesV1(result && result.dxf) : null;", self.html)
        self.assertIn("window.CBL_FREE_DWG_BLOCK_NAMES_V1 = typeof window.cblDxfTableNamesV1 === 'function' ? window.cblDxfTableNamesV1(result && result.dxf, 'BLOCK_RECORD') : null;", self.html)
        self.assertIn("'CBLCAD_V29_BASE_SHAPE_COUNT','CBL_FREE_DWG_LINETYPES_V1','CBL_FREE_DWG_BLOCK_NAMES_V1','CBL_FREE_DWG_DELETED_LAYERS_V1','CBL_DIM_TEXT_HEIGHT_V1','CBL_FREE_DWG_BLOCK_SHAPES_V1','CBL_FREE_DWG_SHEETS_V1','CBL_FREE_DWG_SIDE_V1','CBL_FREE_DWG_SPACES_V1','CBL_FREE_DWG_XREFS_V1','CBL_FREE_DWG_OPENED_SHAPES_V1','CBL_FREE_DWG_OPENED_FILE_V1'];", self.html)
        # So are the blocks made in it.
        self.assertIn("st.ownBlocks = clone(window.cblOwnBlocksV1 || {});", self.html)
        self.assertIn("window.cblOwnBlocksV1 = clone(st.ownBlocks || {});", self.html)
        # The blocks made in the previous drawing are not offered in the opened one.
        self.assertIn("// opened DWG's own blocks are listed from its references.\n    try { window.blocks = {}; } catch(e) {}", self.html)
        resets = "window.CBL_FREE_DWG_LINETYPES_V1=null;window.CBL_FREE_DWG_BLOCK_NAMES_V1=null;window.CBL_FREE_DWG_SIDE_V1=null;window.cblOwnBlocksV1={};window.CBL_FREE_DWG_BLOCK_SHAPES_V1=null;window.CBL_FREE_DWG_SHEETS_V1=window.cblNewSheetsV1?window.cblNewSheetsV1():null;window.CBL_FREE_DWG_XREFS_V1=null;window.CBL_FREE_DWG_DELETED_LAYERS_V1=null;"
        self.assertEqual(self.html.count("window.CBL_FREE_DWG_ORIGINAL_LAYER_PROPS_V1={};" + resets), 2)
        self.assertIn("window.CBL_FREE_DWG_ORIGINAL_LAYER_NAMES=[];" + resets, self.html)

    def test_layer_panel_shows_no_developer_notes(self):
        self.assertIn("#pp-layer .cbl-layer-original-note-v2,#pp-layer .cbl-lay-style-note-v1,#pp-layer .cbl-lay-mini-note{display:none!important;}", self.html)

    def test_rules_load_last(self):
        self.assertGreater(self.html.index(RULES_START), self.html.index('<script id="CBL_FREE_BROWSER_FILE_CONTROLLER_V1_SCRIPT">'))
