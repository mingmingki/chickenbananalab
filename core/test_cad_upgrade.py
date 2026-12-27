"""Sheet tabs, the property panel, one print per title frame, letters that can be read (2026-12-27)."""
import io
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase

from . import views as core_views
from .test_cad_dwg_save_integrity import NODE, _html
from .test_cad_dwg_sheets_solids import SHEETS
from .test_cad_dwg_text_validation import EXECUTABLE
from .test_cad_layer_own_style import _function

FIRST, DETAIL, EMPTY, SHAPES = "*Paper_Space", "*Paper_Space0", "*Paper_Space1", "*Paper_Space2"


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadSheetTabsApiTests(SimpleTestCase):
    """New, renamed, copied and deleted sheets of the editor go to the file with the save."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cbl-sheet-tabs-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def post(self, layouts, ops=(), source=None):
        data = {"ops": json.dumps({"ops": list(ops), "layouts": layouts}), "target_version": "AC1018", "filename": "plan.dwg",
                "original_dwg": SimpleUploadedFile("plan.dwg", (source or SHEETS).read_bytes(), content_type="application/acad")}
        request = RequestFactory().post("/api/cblcad/free-dwg-save/?mode=free-dwg", data)
        with patch.object(core_views, "_cbl_is_free_dwg_request", return_value=True), \
                patch.object(core_views, "_cbl_free_dwg_local_find_dwgread_v1", return_value=None), \
                patch.object(core_views, "_cbl_dwg_dxf_emit_log_v1"):
            return core_views.cblcad_free_dwg_save_local_api(request)

    def save(self, layouts, ops=(), source=None):
        """(the saved file, the sheets' new blocks as the editor is told, its DXF)"""
        import ezdxf
        response = self.post(layouts, ops, source)
        self.assertEqual(response.status_code, 200, response.content[:800].decode(errors="replace"))
        saved, dxf = self.tmp / "saved.dwg", self.tmp / "saved.dxf"
        saved.write_bytes(response.content)
        run = subprocess.run([str(EXECUTABLE), "--dxf", str(saved), str(dxf), str(self.tmp / "meta.json")], capture_output=True, timeout=300)
        self.assertEqual(run.returncode, 0, run.stderr[-800:])
        doc = ezdxf.read(io.StringIO(core_views._cbl_decode_dxf_unicode_escapes_v1(core_views._cbl_free_dwg_dxf_text_v1(dxf.read_bytes()))))
        moved = json.loads(response.get("X-CBL-FREE-DWG-OUTPUT-HANDLES") or "{}").get("layouts") or {}
        return saved, moved, doc

    def refused(self, layouts, status):
        response = self.post(layouts)
        self.assertEqual(response.status_code, status, response.content[:300])
        return json.loads(response.content)["error"]

    @staticmethod
    def names(doc):
        return [sheet.name for sheet in sorted((s for s in doc.layouts if s.name != "Model"), key=lambda s: s.dxf.taborder)]

    def test_the_sheets_of_the_test_drawing(self):
        _, moved, doc = self.save(None)
        self.assertEqual((self.names(doc), moved), (["A-101 평면도", "상세", "빈 배치", "모양"], {}))

    def test_a_new_sheet_with_an_object_on_it(self):
        _, moved, doc = self.save({"add": [{"block": "$NEW1", "name": "S-501 기초", "paper": [420, 297]}]},
                                  [{"type": "add_line", "space": "$NEW1", "start": [10, 10, 0], "end": [200, 150, 0], "layer": "0"}])
        self.assertEqual(self.names(doc)[-1], "S-501 기초")
        sheet = doc.layouts.get("S-501 기초")
        self.assertEqual(moved, {"$NEW1": sheet.block_record_name})
        self.assertEqual([tuple(line.dxf.end)[:2] for line in sheet.query("LINE")], [(200, 150)])
        self.assertEqual((sheet.dxf.paper_width, sheet.dxf.paper_height, tuple(sheet.dxf.limmax)[:2]), (420, 297, (420, 297)))

    def test_new_paper_and_a_new_name(self):
        _, moved, doc = self.save({"update": [{"block": DETAIL, "name": "상세도 1", "paper": [594, 841]}]})
        self.assertEqual((self.names(doc), moved), (["A-101 평면도", "상세도 1", "빈 배치", "모양"], {}))
        sheet = doc.layouts.get("상세도 1")
        self.assertEqual((sheet.dxf.paper_width, sheet.dxf.paper_height), (594, 841))

    def test_two_sheets_change_their_names(self):
        _, _, doc = self.save({"update": [{"block": FIRST, "name": "상세"}, {"block": DETAIL, "name": "A-101 평면도"}]})
        self.assertEqual({s.name: s.block_record_name for s in doc.layouts if s.name in ("상세", "A-101 평면도")}, {"상세": FIRST, "A-101 평면도": DETAIL})

    def test_a_new_sheet_takes_the_name_of_a_deleted_one(self):
        _, _, doc = self.save({"add": [{"block": "$NEW1", "name": "모양", "paper": [297, 210]}], "delete": [SHAPES]})
        self.assertEqual(self.names(doc), ["A-101 평면도", "상세", "빈 배치", "모양"])
        self.assertEqual(len(doc.layouts.get("모양").query("CIRCLE HATCH TEXT")), 0)

    def test_the_first_sheet_is_deleted_and_another_takes_its_place(self):
        _, moved, doc = self.save({"delete": [FIRST]}, [{"type": "add_line", "space": DETAIL, "start": [0, 0, 0], "end": [7, 7, 0], "layer": "0"}])
        self.assertEqual((self.names(doc), moved), (["상세", "빈 배치", "모양"], {DETAIL: FIRST}))
        sheet = doc.layouts.get("상세")
        self.assertEqual(sheet.block_record_name.casefold(), FIRST.casefold())
        self.assertIn((7, 7), [tuple(line.dxf.end)[:2] for line in sheet.query("LINE")])

    def test_a_copy_of_a_sheet_that_is_deleted(self):
        """The copy is made from the objects of the old sheet, so that one goes last."""
        _, moved, doc = self.save({"add": [{"block": "$NEW1", "name": "모양 (2)", "like": SHAPES}], "delete": [SHAPES]},
                                  [{"type": "add_copy", "space": "$NEW1", "copyOf": "DD", "inBlock": True, "matrix": [1, 0, 0, 1, 0, 0]}])
        self.assertEqual(self.names(doc), ["A-101 평면도", "상세", "빈 배치", "모양 (2)"])
        sheet = doc.layouts.get("모양 (2)")
        self.assertEqual([i.attribs[0].dxf.text for i in sheet.query("INSERT")], ["주차장 도면"])
        self.assertEqual(moved, {"$NEW1": sheet.block_record_name})

    def test_a_layer_of_a_deleted_sheet_can_go_with_it(self):
        with_layer, _, _ = self.save(None, [{"type": "create_layer", "name": "이 배치만", "color": 1},
                                            {"type": "add_line", "space": EMPTY, "start": [0, 0, 0], "end": [7, 7, 0], "layer": "이 배치만"}])
        source = self.tmp / "layer.dwg"
        shutil.copy(with_layer, source)
        _, _, doc = self.save({"delete": [EMPTY]}, [{"type": "delete_layer", "name": "이 배치만"}], source)
        self.assertNotIn("이 배치만", doc.layers)
        self.assertEqual(self.names(doc), ["A-101 평면도", "상세", "모양"])

    def test_what_cannot_be_saved_says_why(self):
        self.assertIn("이미 있는 이름", self.refused({"add": [{"block": "$NEW1", "name": "상세", "paper": [420, 297]}]}, 422))
        self.assertIn("마지막", self.refused({"delete": [FIRST, DETAIL, EMPTY, SHAPES]}, 422))
        for wrong in ({"add": [{"block": "*Model_Space", "name": "x", "paper": [420, 297]}]}, {"delete": ["*Model_Space"]},
                      {"update": [{"block": FIRST, "name": " "}]}, {"update": [{"block": FIRST, "paper": [1, 9e9]}]}, [1], {"add": 5}):
            with self.subTest(wrong=wrong):
                self.refused(wrong, 400)


class CadSheetTabsPlanTests(SimpleTestCase):
    SOURCE = {"semanticManifest": {"layouts": [{"name": "Model", "associatedBlock": "*Model_Space"}, {"name": "가", "associatedBlock": FIRST}, {"name": "나", "associatedBlock": DETAIL}]}}

    def plan(self, value, ops=()):
        return core_views._cbl_free_dwg_layout_plan_v1(core_views._cbl_free_dwg_layout_changes_v1(value), self.SOURCE, list(ops))

    def test_names_are_freed_first_only_when_needed(self):
        first, last = self.plan({"update": [{"block": FIRST, "name": "다"}]})
        self.assertEqual((first, last), ([{"type": "update_layout", "space": FIRST, "name": "다"}], []))
        first, _ = self.plan({"update": [{"block": FIRST, "name": "나"}, {"block": DETAIL, "name": "가"}]})
        self.assertEqual([op["name"] for op in first], ["CBL 1", "CBL 2", "나", "가"])

    def test_sheets_go_after_the_edits_when_something_is_copied(self):
        self.assertEqual([len(part) for part in self.plan({"delete": [DETAIL]})], [1, 0])
        self.assertEqual([len(part) for part in self.plan({"delete": [DETAIL]}, [{"type": "add_copy", "copyOf": "1A"}])], [0, 1])

    def test_nothing_changed(self):
        for value in (None, {}, [], {"add": [], "update": [], "delete": []}):
            self.assertIsNone(core_views._cbl_free_dwg_layout_changes_v1(value))


@skipUnless(NODE, "node is required to execute the CAD page helpers")
class CadUpgradePageTests(SimpleTestCase):
    def run_js(self, source):
        run = subprocess.run([NODE, "-e", source], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)

    def test_no_letter_is_too_small(self):
        sizes = [float(size) for size in re.findall(r"(?<![-\w])font-size\s*:\s*([\d.]+)px", _html())]
        self.assertGreater(len(sizes), 100)
        self.assertGreaterEqual(min(sizes), 10.5)

    def test_the_canvas_has_the_pixels_of_the_screen(self):
        html = _html()
        self.assertIn('id="cblLettersV1"', html)
        self.assertRegex(html, r"devicePixelRatio")

    def test_dark_letters_of_a_drawing_are_drawn_lighter(self):
        """Blue or dark grey letters could not be read on the black screen; a printed or saved drawing keeps its colours."""
        out = self.run_js("""
          var cblTextLiftOnV1=true,cblTextLiftMapV1={},screen={canvas:{cblSharpV1:{}}},paper={canvas:{}};%s
          console.log(JSON.stringify(['#ffffff','#ffff00','#0000ff','#333333'].map(c=>[cblTextInkV1(c,screen),cblTextInkV1(c,paper)])))""" % _function(_html(), "function cblTextInkV1(color,g){"))
        self.assertEqual(out[0], ["#ffffff", "#ffffff"])
        self.assertEqual(out[1], ["#ffff00", "#ffff00"])
        for (shown, printed), color in zip(out[2:], ("#0000ff", "#333333")):
            self.assertEqual(printed, color)
            self.assertRegex(shown, r"^rgb\(")

    def test_a_point_is_where_the_mouse_is(self):
        """Every point went to the next multiple of ten pixels, seen or not."""
        html = _html()
        out = self.run_js("""var GRID_SZ=10,vScale=1,showGrid=false,snapOn=true;%s
          var free=snpG({x:12.3,y:7.8});showGrid=true;console.log(JSON.stringify([free,snpG({x:12.3,y:7.8})]))""" %
                          (_function(html, "function cblGridStepV1(){") + _function(html, "function snpG(pt){")))
        self.assertEqual(out, [{"x": 12.3, "y": 7.8}, {"x": 10, "y": 10}])

    def test_a_field_takes_a_small_sum(self):
        out = self.run_js("""%s
          console.log(JSON.stringify(['2500+300*2','1,200','45°','','abc','1/0','(2'].map(valueOf)))""" % _function(_html(), "function valueOf(t){"))
        self.assertEqual(out, [3100, 1200, 45, None, None, None, None])

    def test_the_particle_after_a_name(self):
        html = _html()
        at = html.index("window.cblJosaV1=function(")
        out = self.run_js("""var window=globalThis;%s
          console.log(JSON.stringify(['모양','상세','A-101','A-102','모양 (2)','WALL','a.dwg',''].map(t=>cblJosaV1(t))))""" % html[at:html.index("\n  };\n", at) + 5])
        self.assertEqual(out, ["을", "를", "을", "를", "를", "을", "를", "를"])

    def test_new_commands_are_known(self):
        html = _html()
        for text in ("cblPrintFramesV1", "CBL_FRAMES_V1_SCRIPT", "cblSheetMoreV1", "cblSheetAddV1", "모든 배치 인쇄"):
            self.assertIn(text, html)
        self.assertRegex(html, r"PUBLISH\s*:")

    def test_a_changed_tab_is_an_unsaved_change(self):
        out = self.run_js("""
          var window=globalThis,tabs=null;window.CBL_FREE_DWG_ORIGINAL_SHAPES=[];
          function spaceListV1(){return [{shapes:[]}];} function buildOps(){return {ops:[]};}
          window.cblSpacesV1={changes:function(){return tabs;}};
          %s
          var before=hasUnsavedChangesV1();tabs={add:[],update:[],'delete':['*Paper_Space']};
          console.log(JSON.stringify([before,hasUnsavedChangesV1()]))""" % _function(_html(), "function hasUnsavedChangesV1(){"))
        self.assertEqual(out, [False, True])
