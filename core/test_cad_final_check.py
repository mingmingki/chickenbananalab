"""Faults found when every command of the page was tried once more (2026-12-27)."""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase

from . import views as core_views
from .test_cad_dwg_save_integrity import NODE, _BuildOpsRunner, _html, _line
from .test_cad_dwg_sheets_solids import SHEET, SHEETS, _WriterCase
from .test_cad_dwg_sortents import FIXTURE as SORTED
from .test_cad_dwg_text_validation import EXECUTABLE
from .test_cad_entity_display import _single_model_module
from .test_cad_layer_own_style import _function

# Seven text styles drawn with ezdxf and converted to DWG by ODA under
# ANSI_1252: a narrow one, a slanted one, bold ones, one with SHX fonts and
# "굴림체" whose extended data has the font name in the Korean code page.
STYLES = Path(__file__).parent / "test_fixtures" / "cad" / "text_styles_ac1018.dwg"
# Four references to a block with two texts, two of them mirrored, in a drawing
# whose spaces are named *MODEL_SPACE and *PAPER_SPACE.
CAPITALS = STYLES.with_name("space_names_ac1018.dwg")

IMPORT_HARNESS = r"""
const fs = require('fs');
globalThis.window = globalThis;
globalThis.document = {getElementById: () => null, querySelectorAll: () => [], addEventListener() {}};
globalThis.setTimeout = () => 0; globalThis.setInterval = () => 0;
console.log = () => {};
globalThis.parseDXF = () => [];
%s
const list = window.parseDXF(fs.readFileSync(process.argv[2], 'utf8'));
process.stdout.write(JSON.stringify({
  shapes: list.map(s => ({type: s.type, handle: s.sourceHandle || s.ownerSourceHandle || '', key: s.cblSortKeyV1, width: s.cblShownWidthV1, slant: s.cblShownSlantV1, text: s.text, rot: Math.round((s.rot || 0) * 180 / Math.PI)})),
  styles: window.CBL_CAD_TEXT_STYLES_V1}));
"""


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadDrawOrderWriterTests(_WriterCase):
    """맨앞으로 and 맨뒤로 are written to the DWG (three solids: 30, 31 and 2F on top)."""

    def order(self, dwg, block="*Model_Space"):
        doc = self.dxf(dwg)
        layout = next(x for x in doc.layouts if x.block_record_name.lower() == block.lower())
        return [entity.dxf.handle for entity in layout.entities_in_redraw_order()]

    def move(self, *moves, before=(), space=None):
        op = {"type": "draw_order", "moves": list(moves)}
        if space:
            op["space"] = space
        return [*before, op]

    def test_objects_go_to_the_front_and_to_the_back(self):
        self.assertEqual(self.order(SORTED), ["30", "31", "2F"])
        saved = self.save(SORTED, self.move({"to": "back", "ids": ["2F"]}))
        self.assertEqual(self.order(saved), ["2F", "30", "31"])
        saved = self.save(saved, self.move({"to": "front", "ids": ["2F", "30"]}))
        self.assertEqual(self.order(saved), ["31", "2F", "30"])

    def test_steps_are_done_one_after_the_other(self):
        saved = self.save(SORTED, self.move({"to": "back", "ids": ["2F"]}, {"to": "back", "ids": ["31"]}, {"to": "front", "ids": ["30"]}))
        self.assertEqual(self.order(saved), ["31", "2F", "30"])

    def test_an_undone_step_puts_the_objects_back(self):
        saved = self.save(SORTED, self.move({"to": "back", "ids": ["2F"]}))
        self.assertEqual(self.order(self.save(saved, self.move({"to": "own", "ids": ["2F"], "key": "300"}))), ["30", "31", "2F"])
        # Without a key an object is sorted by its own handle again.
        self.assertEqual(self.order(self.save(saved, self.move({"to": "own", "ids": ["2F"], "key": ""}))), ["2F", "30", "31"])

    def test_a_new_object_is_named_by_its_client_id(self):
        line = {"type": "add_line", "start": [0, 0, 0], "end": [9, 9, 0], "layer": "0", "clientShapeId": "n1"}
        saved = self.save(SORTED, self.move({"to": "back", "ids": ["#n1"]}, before=[line]))
        order = self.order(saved)
        self.assertEqual(order[1:], ["30", "31", "2F"])
        saved = self.save(SORTED, self.move({"to": "over", "ids": ["#n1"], "over": ["30"]}, before=[line]))
        order = self.order(saved)
        self.assertEqual([order[0], *order[2:]], ["30", "31", "2F"])

    def test_the_table_forgets_a_deleted_object(self):
        saved = self.save(SORTED, [{"type": "delete", "handle": "31"}])
        self.assertEqual(self.order(saved), ["30", "2F"])
        doc = self.dxf(saved)
        self.assertEqual([handle for handle, _ in doc.modelspace().get_redraw_order() if handle not in doc.entitydb], [])

    def test_the_order_of_a_sheet(self):
        first = self.order(SHEETS, SHEET)
        saved = self.save(SHEETS, self.move({"to": "front", "ids": ["D0"]}, space=SHEET))
        self.assertEqual(self.order(saved, SHEET), [x for x in first if x != "D0"] + ["D0"])
        self.assertEqual(self.order(saved), self.order(SHEETS))

    def test_a_font_name_outside_the_code_page_is_kept(self):
        """Under ANSI_1252 "굴림" in extended data was saved as "??"."""
        def fonts(dwg):
            return {s.dxf.name: s.get_extended_font_data()[0] for s in self.dxf(dwg).styles if s.has_extended_font_data}
        self.assertEqual(fonts(STYLES)["굴림체"], "굴림")
        self.assertEqual(fonts(self.save(STYLES, [])), fonts(STYLES))


@skipUnless(NODE and EXECUTABLE is not None, "node and the ACadSharp runtime are required")
class CadFinalCheckImportTests(SimpleTestCase):
    def shown(self, dwg):
        tmp = Path(tempfile.mkdtemp(prefix="cbl-final-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        script, dxf = tmp / "read.js", tmp / "shown.dxf"
        run = subprocess.run([str(EXECUTABLE), "--dxf", str(dwg), str(dxf), str(tmp / "meta.json"), "--wires"], capture_output=True, timeout=300)
        self.assertEqual(run.returncode, 0, run.stderr[-800:])
        dxf.write_text(core_views._cbl_free_dwg_dxf_text_v1(dxf.read_bytes()), encoding="utf-8")
        script.write_text(IMPORT_HARNESS % _single_model_module(_html()), encoding="utf-8")
        run = subprocess.run([NODE, str(script), str(dxf)], capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def test_objects_lie_as_in_the_drawing(self):
        self.assertEqual([(s["handle"], s["key"]) for s in self.shown(SORTED)["shapes"]], [("30", "100"), ("31", "200"), ("2F", "300")])

    def test_text_styles_of_the_drawing_are_known(self):
        """The 폰트 tab said a drawing had no styles; widths and slants were not shown."""
        seen = self.shown(STYLES)
        styles = seen["styles"]
        self.assertEqual(sorted(styles), sorted(["Standard", "좁은 고딕", "기운글자", "굵은", "굵은기울임", "로만", "굴림체"]))
        self.assertEqual((styles["좁은 고딕"]["widthFactor"], styles["기운글자"]["obliqueAngle"]), (0.7, 15))
        self.assertEqual((styles["굵은기울임"]["bold"], styles["굵은기울임"]["italic"], styles["굵은"]["italic"]), (True, True, False))
        self.assertEqual((styles["로만"]["fontFile"], styles["로만"]["bigFontFile"], styles["굴림체"]["family"]), ("romans.shx", "whgtxt.shx", "굴림"))
        own = {core_views._cbl_decode_dxf_unicode_escapes_v1(s["text"]): s for s in seen["shapes"] if s["text"]}
        self.assertIn("자기 폭 1.5", own, list(own))
        self.assertEqual(own["자기 폭 1.5"]["width"], 1.5)
        self.assertEqual(own["자기 기울기 -20"]["slant"] % 360, 340)

    def test_a_drawing_that_writes_its_space_names_in_capitals_is_not_empty(self):
        """*MODEL_SPACE: the objects were left inside a block and the drawing opened empty."""
        shapes = self.shown(CAPITALS)["shapes"]
        self.assertEqual([s["type"] for s in shapes].count("blockref"), 4)
        self.assertEqual([s["rot"] for s in shapes if s["type"] == "text"], [70, 40, -170, -140, -30, 0, 150, 180])


@skipUnless(NODE, "node is required to execute the CAD page helpers")
class CadFinalCheckPageTests(_BuildOpsRunner, SimpleTestCase):
    def run_js(self, source):
        run = subprocess.run([NODE, "-e", source], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def test_the_save_tells_what_was_brought_to_the_front(self):
        lines = [_line("A1"), _line("A2", y=10.0), _line("A3", y=20.0)]
        front = [lines[0], lines[2], {**lines[1], "cblOrderV1": "f:1"}]
        marked = {**lines[1], "cblOrderV1": "f:1"}
        out = self.run_cases({
            "same": {"base": lines, "shapes": lines},
            "front": {"base": lines, "shapes": front},
            "undone": {"base": [lines[0], lines[2], marked], "shapes": lines},
            "twice": {"base": lines, "shapes": [{**lines[2], "cblOrderV1": "b:2"}, lines[0], marked]},
        })
        self.assertEqual(out["same"]["ops"], [])
        self.assertEqual(out["front"]["ops"], [{"type": "draw_order", "moves": [{"to": "front", "ids": ["A2"]}]}])
        self.assertEqual(out["undone"]["ops"], [{"type": "draw_order", "moves": [{"to": "own", "ids": ["A2"], "key": ""}]}])
        self.assertEqual(out["twice"]["ops"][0]["moves"], [{"to": "front", "ids": ["A2"]}, {"to": "back", "ids": ["A3"]}])

    def test_shortcuts_work_with_caps_lock_and_korean_keys(self):
        """Ctrl+C with Caps Lock or the Korean keyboard did nothing."""
        html = _html()
        at = html.index("function cblShortcutKeyV1(e)")
        out = self.run_js(html[at:html.index("document.addEventListener", at)] + """
          console.log(JSON.stringify([{key:'C',code:'KeyC'},{key:'ㅊ',code:'KeyC'},{key:'c',code:'KeyC'},{key:'Delete',code:'Delete'}].map(cblShortcutKeyV1)))""")
        self.assertEqual(out, ["c", "c", "c", "delete"])

    def test_every_action_is_one_step_of_undo(self):
        """Duplicate and delete within 0.4 seconds came back together."""
        html = _html()
        block = html[html.index("var _cblSaveHDebounceTimerV1 = null;"):html.index("function doRedo(){")]
        out = self.run_js("""
          var on={},window={addEventListener:function(t,f){on[t]=f;}},shapes=[1],hist=[],hIdx=-1,styl={},sel=[];
          function cblHistoryStepV1(){return shapes.slice();} function cblHistoryBackV1(step){return step.slice();} function updUI(){} function render(){}
          %s
          cblStartHistoryV1();shapes=[1,2];saveH();on.pointerdown({type:'pointerdown'});shapes=[1];saveH();
          on.keydown({type:'keydown',key:'a',target:{tagName:'INPUT'}});var typing=hist.length;
          doUndo();console.log(JSON.stringify([typing,hist,shapes]));process.exit(0)""" % block)
        self.assertEqual(out, [2, [[1], [1, 2], [1]], [1, 2]])

    def test_new_objects_get_the_colour_that_was_picked(self):
        """With nothing selected a colour changed the layer, and all that was drawn on it."""
        html = _html()
        start = html.index("      window.cblNewStyleV1 = {")
        style = html[start:html.index("      };\n", html.index("put(\"rW\", best.value);", start)) + 9]
        out = self.run_js("""
          var window=globalThis,document={getElementById:function(){return null;}},actLay=1,layers=[{id:1,color:'#ffffff'}],styl={stroke:'#ffffff'},sel=[],shapes=[{id:'old'}],said='';
          var CBL_WEIGHT_OPTIONS=[{value:0.5,label:'Default'},{value:3,label:'0.50mm'}];
          function setHint(t){said=t;} function cblIsDimV1(s){return /^dim/.test(s.type);} function cblWeightLabel(v){return v===3?'0.50mm':'Default';}
          function cblShapeOwnStyleV1(s){return {color:s.cblRawAci!=null,linetype:!!s.cblRawLinetype,lineweight:s.cblRawLineWeight!=null};}
          function cblSetObjectLinetypeV1(l,v){l[0].cblRawLinetype=v;} window.cblSetObjectColorV1=function(l,v){l[0].cblRawAci=1;l[0].stroke=v;}; window.cblWeightPxV1=function(v){return v;};
          %s
          cblNewStyleV1.set('stroke','#ff0000');cblNewStyleV1.set('lineWidth',3);cblNewStyleV1.set('dash','Dashed');
          shapes.push(Object.assign({},styl,{type:'line'}),Object.assign({},styl,{type:'dimlinear'}));cblNewStyleV1.take();
          cblNewStyleV1.set('dash','ByLayer');var left=Object.keys(styl.cblNewV1);cblNewStyleV1.clear();
          console.log(JSON.stringify([shapes,layers,left,'cblNewV1' in styl]))""" % style)
        self.assertEqual(out[0][0], {"id": "old"})
        self.assertEqual({k: out[0][1][k] for k in ("stroke", "cblRawLinetype", "cblRawLineWeight")}, {"stroke": "#ff0000", "cblRawLinetype": "Dashed", "cblRawLineWeight": 50})
        self.assertNotIn("cblNewV1", out[0][1])
        self.assertEqual(out[0][2], {"stroke": "#ffffff", "type": "dimlinear"})
        self.assertEqual((out[1], out[2], out[3]), ([{"id": 1, "color": "#ffffff"}], ["stroke", "weight"], False))

    def test_print_has_one_window(self):
        """Ctrl+P and PRINT printed the page of the browser, not the drawing."""
        html = _html()
        self.assertNotIn("filePrintFit", html)
        self.assertRegex(html, r"PRINT:showPrintModal,PLOT:showPrintModal")

    def test_typed_commands_of_autocad_are_known(self):
        html = _html()
        commands = html[html.index("function execCmd(val){"):html.index("setHint('알 수 없는 명령: '+v);")]
        for name in ("QSAVE", "SAVEAS", "QNEW", "PLOT", "PROPERTIES", "LIST", "REGEN", "OSNAP", "UNITS", "STYLE", "DIMSTYLE", "DTEXT", "MTEXT"):
            self.assertTrue(re.search(r"[{,\s]" + name + ":", commands), name)


def _between(html, start, end):
    at = html.index(start)
    return html[at:html.index(end, at)]


@skipUnless(NODE, "node is required to execute the CAD page helpers")
class CadLargeDrawingTests(SimpleTestCase):
    """A site plan of 690,000 objects took all the memory of the tab; one of 58,000 took 5 s for each move of the mouse."""

    run_js = CadFinalCheckPageTests.run_js

    def test_a_drawing_that_does_not_fit_says_so(self):
        dxf = ["0", "SECTION", "2", "BLOCKS"]
        for name, inner in (("A", None), ("B", "A")):
            dxf += ["0", "BLOCK", "2", name, "10", "0", "20", "0"]
            dxf += ["0", "INSERT", "2", inner, "70", "5", "71", "2"] if inner else ["0", "LINE", "10", "0", "20", "0", "11", "1", "21", "1"] * 100
            dxf += ["0", "ENDBLK"]
        dxf += ["0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"] + ["0", "INSERT", "2", "B", "10", "0", "20", "0"] * 20 + ["0", "ENDSEC", "0", "EOF"]
        out = self.run_js("""
          globalThis.window=globalThis;globalThis.document={getElementById:()=>null,querySelectorAll:()=>[],addEventListener(){}};globalThis.setTimeout=()=>0;globalThis.setInterval=()=>0;
          var room=4e8;Object.defineProperty(globalThis,'performance',{value:{now:()=>0,get memory(){return {jsHeapSizeLimit:room};}}});
          var log=console.log;console.log=console.error=()=>{};globalThis.parseDXF=()=>['old reader'];globalThis.CBL_ACADSHARP_FULL_DXF_ACTIVE=true;
          %s
          var text=%s,out=[];out.push(parseDXF(text).length);room=1000;
          try{parseDXF(text);}catch(e){out.push(e.message,e.cblTooLargeV1);}
          log(JSON.stringify(out));""" % (_single_model_module(_html()), json.dumps("\n".join(dxf))))
        self.assertEqual(out[0], 20 + 20 * 10 * 100)
        self.assertIn("브라우저에서 열 수 없습니다", out[1])
        self.assertEqual(out[2], 20 + 20 * (1 + 10 * 100))

    def test_an_undo_step_shares_what_did_not_change(self):
        html = _html()
        module = _single_model_module(html)
        out = self.run_js("""
          var window=globalThis;%s
          %s
          var shapes=[{id:1,x:0,pts:[{x:1,y:2}]},{id:2,x:5},{id:3,x:7,n:NaN}],first=cblHistoryStepV1();
          shapes[1].x=6;shapes.splice(0,1);shapes.push({id:4});var second=cblHistoryStepV1(first);shapes[0].x=9;var kept=shapes[1];
          var back=cblHistoryBackV1(first);
          console.log(JSON.stringify([first,second,second[1]===first[2],second[0]===first[1],back,back[2]===kept,back[1]===first[1],cblSameV1({a:undefined},{b:undefined}),cblSameV1([1],{0:1})]));"""
                          % (_between(module, "  window.cblTidyV1=(function(){", "  // A browser tab has 4 GB"), _between(html, "function cblCopyShapeV1(s){", "function cloneJ(x){")))
        first = [{"id": 1, "x": 0, "pts": [{"x": 1, "y": 2}]}, {"id": 2, "x": 5}, {"id": 3, "x": 7, "n": None}]
        self.assertEqual(out, [first, [{"id": 2, "x": 6}, first[2], {"id": 4}], True, False, first, True, False, False, False])

    def test_all_layers_in_one_pass_give_what_each_layer_gives(self):
        html = _html()
        functions = "\n".join(_function(html, f) for f in (
            "function cblWeightPxV1(raw,l){", "function cblShapeOwnStyleV1(s){", "function cblIsBlockChildV1(s){",
            "function applyLayerToShapes(l,only){", "function applyAllLayerStyles(){"))
        out = self.run_js("""
          var window=globalThis;function normalizeLayers(){} function normalizeLayer(l){return l;} function getLayers(){return layers;} function getShapes(){return shapes;} function mmToPx(v){return v*6;}
          function effectiveLayerLW(l){return {kind:'mm',mm:l.id/10,raw:l.id*10};}
          %s
          var layers=[1,2,3].map(i=>({id:i,name:'L'+i,color:'#00000'+i,cblLineType:'T'+i,cblRawLineType:'T'+i})),shapes;
          var make=()=>[{},{layId:2},{layId:3,cblRawAci:1,stroke:'#ff0000'},{layId:1,cblRawAci:0,cblBlockName:'B',blockChild:true,cblInsertLayer:'L3',cblInsertAci:256},{type:'group',layId:1,ch:[{layId:2},{layId:3}]},{layId:9},null];
          shapes=make();layers.forEach(l=>applyLayerToShapes(l));var each=JSON.stringify(shapes);shapes=make();applyAllLayerStyles();
          console.log(JSON.stringify([each===JSON.stringify(shapes),shapes[3].stroke,shapes[3].cblLineType,shapes[1].stroke]));""" % functions)
        self.assertEqual(out, [True, "#000003", "T1", "#000002"])

    def test_a_failed_open_leaves_the_open_drawing(self):
        """The objects stayed, but a save went to the file of the drawing that had failed."""
        html = _html()
        out = self.run_js("""
          var window=globalThis,shapes=['old'],layers=['0'],actLay=1,hist=[1],hIdx=0,sel=[],curFile='old.dwg',file='old';window.blocks={};
          window.cblFreeDwgDocumentStateV1=()=>({file:file});window.cblFreeDwgRestoreDocumentStateV1=(s)=>{file=s.file;};function updLayers(){} function updUI(){} function render(){}
          async function cblFreeDwgOpenCoreV1(){curFile='new.dwg';file='new';shapes=[];layers=[];throw new Error('no');}
          %s
          cblFreeDwgOpenFileObjectV1().catch(e=>console.log(JSON.stringify([e.message,shapes,layers,curFile,file])));""" % _function(html, "function cblFreeDwgOpenFileObjectV1(file,handle){"))
        self.assertEqual(out, ["no", ["old"], ["0"], "old.dwg", "old"])

    def test_the_sum_of_a_drawing_tells_a_change(self):
        html = _html()
        out = self.run_js("""
          var window=globalThis,model=[{id:1,x:1,selected:true},{id:2,t:'글자'}];window.layers=[{id:1}];
          function spaceListV1(){return [{shapes:model}];}
          %s
          %s
          var a=cblComputeDocumentRevisionV1();model[0].selected=false;var b=cblComputeDocumentRevisionV1();model[1].t='글짜';var c=cblComputeDocumentRevisionV1();model.reverse();
          console.log(JSON.stringify([a===b,a===c,c===cblComputeDocumentRevisionV1(),a.length<40]));""" % (_function(html, "function cblRevisionCleanV1(value,seen,depth){"), _function(html, "function cblComputeDocumentRevisionV1(saved){")))
        self.assertEqual(out, [True, False, False, True])

    def test_block_texts_are_not_turned_a_second_time(self):
        """A mirrored block's texts got the angle of a block that is not mirrored."""
        turn = _between(_html(), "window.parseDXF.__cblBlockTextParentRotationFixV71) return true;", "__cblBlockTextParentRotationFixV71 = true;")
        self.assertLess(turn.index("if(window.CBL_DXF_SINGLE_MODEL_IMPORT_V1) return ret;"), turn.index("applyRotationFromDxf(src)"))
