"""ABCHICKEND BIM PRO — 엔진 계산식과 작업공간 API 시험.

시험 모델은 core.bim_testkit가 코드로 만든 IFC(치수를 아는 모델)다. 정답은 손으로 계산한 값이다.
"""
import gzip
import io
import json
import os
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings

try:
    import ifcopenshell  # noqa: F401
    HAS_IFC = True
except ImportError:  # pragma: no cover
    HAS_IFC = False

from unittest import skipUnless

from . import bim_engine as be


class MaterialClassificationTests(SimpleTestCase):
    def test_single_names(self):
        cases = {
            "콘크리트 25-24-150": "cip",
            "Concrete - Cast-in-Place Concrete - 35 MPa": "cip",
            "Stahlbeton": "cip",
            "Masonry - Concrete Block": "non_concrete",
            "Concrete, Sand/Cement Screed": "non_concrete",
            "CL Concrete_ panels": "precast",
            "Metal - Steel - 345 MPa": "non_concrete",
            "Softwood, Lumber": "non_concrete",
            "Default": "unknown",
        }
        for name, expect in cases.items():
            got = be.classify_material([(name, None, None)], "IfcMaterial")
            self.assertEqual(got["class"], expect, name)

    def test_strength_is_read_from_names(self):
        self.assertEqual(be.classify_material([("콘크리트 25-24-150", None, None)], "IfcMaterial")["fck"], 24)
        self.assertEqual(be.classify_material([("Concrete C30/37", None, None)], "IfcMaterial")["fck"], 30)
        self.assertEqual(be.classify_material([("Concrete - 35 MPa", None, None)], "IfcMaterial")["fck"], 35)

    def test_layered_material_uses_thickness_ratio(self):
        layers = [("Concrete - Cast In Situ", 200.0, None), ("Rigid insulation", 50.0, None), ("Gypsum board", 12.5, None)]
        got = be.classify_material(layers, "IfcMaterialLayerSet", length_scale=0.001)
        self.assertEqual(got["class"], "cip")
        self.assertAlmostEqual(got["ratio"], 200 / 262.5, places=3)
        self.assertIn("두께", got["basis"])

    def test_no_material_is_unknown_not_concrete(self):
        got = be.classify_material([], None)
        self.assertEqual(got["class"], "unknown")
        self.assertEqual(got["ratio"], 0.0)


@skipUnless(HAS_IFC, "ifcopenshell 없음")
class EngineQuantityTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from .bim_testkit import build_sample_ifc

        cls.tmp = tempfile.mkdtemp()
        cls.path = build_sample_ifc(os.path.join(cls.tmp, "base.ifc"))
        cls.result, cls.props, cls.geo, cls.rgeo = be.analyze_ifc(cls.path)
        cls.by_name = {el["name"]: el for el in cls.result["elements"]}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)
        super().tearDownClass()

    def test_concrete_and_formwork_match_hand_calculation(self):
        from .bim_testkit import EXPECTED

        for name, exp in EXPECTED.items():
            if not isinstance(exp, dict):
                continue
            el = self.by_name[name]
            if "conc" in exp:
                self.assertAlmostEqual(el["conc"]["m3"], exp["conc"], places=3, msg=f"{name} 콘크리트")
            if "form" in exp:
                self.assertAlmostEqual(el["form"]["m2"], exp["form"], places=3, msg=f"{name} 거푸집")

    def test_formulas_explain_the_numbers(self):
        s1 = self.by_name["S1"]
        self.assertIn("개구부 0.2000㎥", s1["conc"]["formula"])
        self.assertIn("맞닿은 면 0.250㎡", s1["form"]["formula"])
        w1 = self.by_name["W1"]
        self.assertIn("개구부 마구리 1.000㎡", w1["form"]["formula"])

    def test_overlap_is_deducted_from_lower_priority_member(self):
        self.assertEqual(len(self.result["overlaps"]), 1)
        o = self.result["overlaps"][0]
        self.assertEqual((o["a_cat"], o["b_cat"]), ("기둥", "보"))
        self.assertAlmostEqual(o["vol"], 0.12, places=4)
        self.assertAlmostEqual(self.by_name["B2"]["conc"]["overlap"], 0.12, places=4)
        self.assertAlmostEqual(self.by_name["C4"]["conc"]["overlap"], 0.0, places=6)

    def test_material_rules(self):
        self.assertEqual(self.by_name["C5"]["mat"]["class"], "unknown")
        self.assertTrue(any(f["code"] == "M1" for f in self.by_name["C5"]["flags"]))
        self.assertEqual(self.by_name["SB"]["mat"]["class"], "non_concrete")
        self.assertNotIn("conc", self.by_name["SB"])
        self.assertEqual(self.by_name["B1"]["mat"]["fck"], 24)

    def test_rebar_is_measured_from_ifc_bars_and_hosted(self):
        from .bim_testkit import EXPECTED

        bars = self.result["bars"]
        self.assertEqual(len(bars), 4)
        self.assertTrue(all(b["ks"] == "D13" for b in bars))
        self.assertTrue(all(b["host"] == self.by_name["B1"]["k"] for b in bars))
        self.assertAlmostEqual(self.by_name["B1"]["rebar"]["kg"], EXPECTED["B1_rebar_kg"], places=2)
        self.assertNotIn("rebar", self.by_name["C1"])

    def test_openings_are_checked(self):
        ops = {o["name"]: o for o in self.result["openings"]}
        self.assertEqual(ops["W1-door-opening"]["fill"], ["IfcDoor 'D1'"])
        self.assertAlmostEqual(ops["W1-door-opening"]["area"], 2.0, places=3)
        self.assertTrue(any("채움 객체 없음" in c["msg"] for c in ops["S1-opening"]["checks"]))

    def test_storeys_and_geometry_buffer(self):
        names = [s["name"] for s in self.result["storeys"]]
        self.assertEqual(names, ["1F", "2F"])
        self.assertEqual(self.result["storeys"][1]["elev"], 3.0)
        g = self.result["geometry"]
        self.assertEqual(len(self.geo), g["vertices"] * 12 + g["indices"] * 4)
        self.assertEqual(g["index_offset_bytes"], g["vertices"] * 12)
        rg = self.result["rebar_geometry"]
        self.assertEqual(len(self.rgeo), rg["vertices"] * 12 + rg["indices"] * 4)

    def test_summary_keeps_estimates_apart_from_measured_rebar(self):
        from .bim_testkit import EXPECTED

        s = be.summarize(self.result)
        self.assertEqual(s["rebar_source"], "measured")
        self.assertAlmostEqual(s["totals"]["rebar_kg"], EXPECTED["B1_rebar_kg"], places=2)
        conc = sum(v["conc"] for k, v in EXPECTED.items() if isinstance(v, dict) and "conc" in v)
        self.assertAlmostEqual(s["totals"]["conc"], conc, places=3)
        beams = [l for l in s["lines"] if l["cat"] == "보"][0]
        self.assertEqual(beams["rebar_n_el"], 1)  # B1만 실측
        self.assertEqual(beams["est_n_el"], 1)  # B2는 추정 범위에만
        self.assertGreater(s["totals"]["est_hi"], s["totals"]["est_lo"])

    def test_adjustments_include_unknown_and_override_values(self):
        c5 = self.by_name["C5"]["k"]
        b1 = self.by_name["B1"]["k"]
        base = be.summarize(self.result)["totals"]["conc"]
        s = be.summarize(self.result, [
            {"key": c5, "field": "include", "value": 1, "reason": "구조도 확인"},
            {"key": b1, "field": "concrete_m3", "value": 2.0, "reason": "현장 실측"},
        ])
        self.assertAlmostEqual(s["totals"]["conc"], base + 0.75 + (2.0 - 1.32), places=3)
        row = [r for r in s["rows"] if r["k"] == b1][0]
        self.assertEqual(row["adjusted"], ["concrete_m3"])

    def test_budget_never_prices_estimated_rebar(self):
        s = be.summarize(self.result)
        prices = {"concrete_material": {"material": 100000}, "formwork": {"labor": 30000},
                  "rebar_material": {"material": 900000}, "rebar_work": {"labor": 500000}}
        b = be.build_budget(s, prices, {"loss": {"rebar": 3}})
        lines = {l["key"]: l for l in b["lines"]}
        self.assertEqual(lines["concrete_material"]["amount"]["total"], round(100000 * s["totals"]["conc"]))
        self.assertAlmostEqual(lines["rebar_material"]["qty"], s["totals"]["rebar_kg"] / 1000 * 1.03, places=4)
        self.assertEqual(lines["concrete_placing"]["status"], "단가 미입력")
        self.assertFalse(b["complete"])


@skipUnless(HAS_IFC, "ifcopenshell 없음")
class EngineCompareAndNoRebarTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from .bim_testkit import build_sample_ifc

        cls.tmp = tempfile.mkdtemp()
        cls.base = be.analyze_ifc(build_sample_ifc(os.path.join(cls.tmp, "a.ifc")))[0]
        cls.new = be.analyze_ifc(build_sample_ifc(os.path.join(cls.tmp, "b.ifc"), "changed"))[0]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)
        super().tearDownClass()

    def test_design_change_comparison(self):
        cmp = be.compare_results(self.base, self.new)
        by_name = {(c["name"], c["status"]) for c in cmp["changes"]}
        self.assertIn(("B1", "modified"), by_name)
        self.assertIn(("W1", "removed"), by_name)
        self.assertIn(("D1", "removed"), by_name)
        self.assertIn(("C6", "added"), by_name)
        b1 = [c for c in cmp["changes"] if c["name"] == "B1"][0]
        self.assertAlmostEqual(b1["d_conc"], 5.5 * 0.4 * 0.1, places=3)
        walls = [c for c in cmp["by_cat"] if c["cat"] == "벽"][0]
        self.assertAlmostEqual(walls["conc_new"] - walls["conc_old"], -2.6, places=3)

    def test_model_without_rebar_reports_none_not_zero(self):
        res = json.loads(json.dumps(self.base))
        res["bars"] = []
        for el in res["elements"]:
            el.pop("rebar", None)
        s = be.summarize(res)
        self.assertEqual(s["rebar_source"], "none")
        b = be.build_budget(s, {"rebar_material": {"material": 900000}}, {})
        line = [l for l in b["lines"] if l["key"] == "rebar_material"][0]
        self.assertIsNone(line["qty"])
        self.assertIn("실측 수량 없음", line["qty_basis"])
        self.assertIsNotNone(b["reference"])  # 추정 기반 참고금액은 따로


@skipUnless(HAS_IFC, "ifcopenshell 없음")
class BimApiTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from .bim_testkit import build_sample_ifc

        cls.tmp = tempfile.mkdtemp()
        cls.ifc_path = build_sample_ifc(os.path.join(cls.tmp, "sample.ifc"))
        cls.data_dir = os.path.join(cls.tmp, "data")
        cls._override = override_settings(BIM_DATA_DIR=cls.data_dir, BIM_PROCESS_INLINE=True)
        cls._override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._override.disable()
        shutil.rmtree(cls.tmp, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="bim-user", password="pw-12345")
        self.other = User.objects.create_user(username="bim-other", password="pw-12345")

    def _upload(self, label="Rev.0"):
        self.client.force_login(self.user)
        pid = self.client.post("/api/bim/projects/", {"name": "시험 프로젝트"}).json()["project"]["id"]
        with open(self.ifc_path, "rb") as f:
            r = self.client.post(f"/api/bim/projects/{pid}/upload/", {"file": SimpleUploadedFile("sample.ifc", f.read()), "label": label})
        self.assertEqual(r.status_code, 200, r.content)
        return pid, r.json()["version"]["id"]

    def test_page_opens_for_everyone_and_asks_login(self):
        html = self.client.get("/bim-pro/").content.decode()
        self.assertIn("ABCHICKEND BIM PRO", html)
        self.assertIn("로그인 후 IFC를 불러올 수 있습니다", html)
        self.client.force_login(self.user)
        self.assertIn("IFC 불러오기", self.client.get("/bim-pro/").content.decode())

    def test_existing_bim_category_page_is_untouched(self):
        # /bim/ 은 기존 BIM 글 카테고리 — BIM PRO는 /bim-pro/ 에 따로 둔다
        html = self.client.get("/bim/", follow=True).content.decode()
        self.assertNotIn("bp-top", html)
        self.assertNotIn("bim_pro.js", html)

    def test_apis_need_login(self):
        for url in ("/api/bim/projects/", "/api/bim/versions/1/status/", "/api/bim/versions/1/takeoff/"):
            self.assertEqual(self.client.get(url).status_code, 401, url)

    def test_upload_process_and_read_results(self):
        pid, vid = self._upload()
        st = self.client.get(f"/api/bim/versions/{vid}/status/").json()["version"]
        self.assertEqual(st["status"], "ready", st)
        r = self.client.get(f"/api/bim/versions/{vid}/result/")
        self.assertEqual(r["Content-Encoding"], "gzip")
        result = json.loads(gzip.decompress(b"".join(r.streaming_content)))
        self.assertEqual(result["meta"]["schema"], "IFC4")
        geo = self.client.get(f"/api/bim/versions/{vid}/geometry/main/")
        raw = gzip.decompress(b"".join(geo.streaming_content))
        self.assertEqual(len(raw), result["geometry"]["vertices"] * 12 + result["geometry"]["indices"] * 4)
        key = result["elements"][0]["k"]
        props = self.client.get(f"/api/bim/versions/{vid}/props/{key}/").json()["props"]
        self.assertIn("attributes", props)
        take = self.client.get(f"/api/bim/versions/{vid}/takeoff/").json()
        self.assertAlmostEqual(take["summary"]["totals"]["rebar_kg"], 21.492, places=2)
        # 원본은 공개 media가 아닌 데이터 폴더에
        self.assertTrue(os.path.exists(os.path.join(self.data_dir, str(pid), str(vid), "model.ifc")))

    def test_other_users_cannot_see_the_model(self):
        _pid, vid = self._upload()
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(f"/api/bim/versions/{vid}/status/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/bim/versions/{vid}/result/").status_code, 404)
        self.assertEqual(self.client.get("/api/bim/projects/").json()["projects"], [])

    def test_rejects_non_ifc(self):
        self.client.force_login(self.user)
        pid = self.client.post("/api/bim/projects/", {"name": "p"}).json()["project"]["id"]
        r = self.client.post(f"/api/bim/projects/{pid}/upload/", {"file": SimpleUploadedFile("a.ifc", b"not a step file")})
        self.assertEqual(r.status_code, 400)
        r = self.client.post(f"/api/bim/projects/{pid}/upload/", {"file": SimpleUploadedFile("a.dwg", b"AC1027")})
        self.assertEqual(r.status_code, 400)

    def test_adjustment_needs_reason_and_keeps_history(self):
        _pid, vid = self._upload()
        result = self.client.get(f"/api/bim/versions/{vid}/takeoff/").json()
        c5 = [r for r in result["summary"]["rows"] if r["name"] == "C5"][0]["k"]
        r = self.client.post(f"/api/bim/versions/{vid}/adjust/", {"keys": c5, "field": "include", "value": "1", "reason": ""})
        self.assertEqual(r.status_code, 400)
        r = self.client.post(f"/api/bim/versions/{vid}/adjust/", {"keys": c5, "field": "include", "value": "1", "reason": "구조도 확인"})
        self.assertEqual(r.json()["created"], 1)
        take = self.client.get(f"/api/bim/versions/{vid}/takeoff/").json()
        row = [r for r in take["summary"]["rows"] if r["k"] == c5][0]
        self.assertTrue(row["included"])
        aid = take["adjustments"][0]["id"]
        self.client.post(f"/api/bim/versions/{vid}/adjust/", {"action": "cancel", "id": aid})
        take = self.client.get(f"/api/bim/versions/{vid}/takeoff/").json()
        self.assertFalse(take["adjustments"][0]["active"])
        self.assertFalse([r for r in take["summary"]["rows"] if r["k"] == c5][0]["included"])

    def test_prices_excel_and_compare(self):
        pid, vid = self._upload("변경 전")
        data = {"prices": {"concrete_material": {"material": "120000", "source": "시험"}}, "loss": {"rebar": "3"}}
        self.assertEqual(self.client.post(f"/api/bim/projects/{pid}/prices/", {"data": json.dumps(data)}).status_code, 200)
        csv_body = "코드,품명,재료비,노무비,경비\nformwork,거푸집,0,25000,0\n".encode("utf-8-sig")
        r = self.client.post(f"/api/bim/projects/{pid}/prices/import/", {"file": SimpleUploadedFile("p.csv", csv_body)})
        self.assertEqual(r.json()["imported"], 1)
        bad = self.client.post(f"/api/bim/projects/{pid}/prices/", {"data": json.dumps({"prices": {"unknown": {"material": 1}}})})
        self.assertEqual(bad.status_code, 400)
        take = self.client.get(f"/api/bim/versions/{vid}/takeoff/").json()
        lines = {l["key"]: l for l in take["budget"]["lines"]}
        self.assertEqual(lines["concrete_material"]["status"], "산출")
        self.assertEqual(lines["formwork"]["unit_price"]["labor"], 25000)
        with open(self.ifc_path, "rb") as f:
            vid2 = self.client.post(f"/api/bim/projects/{pid}/upload/", {"file": SimpleUploadedFile("same.ifc", f.read()), "label": "변경 후"}).json()["version"]["id"]
        cmp = self.client.get(f"/api/bim/versions/{vid2}/compare/?base={vid}").json()["compare"]
        self.assertEqual(cmp["counts"], {"added": 0, "removed": 0, "modified": 0})
        x = self.client.get(f"/api/bim/versions/{vid2}/excel/?base={vid}")
        self.assertEqual(x.status_code, 200)
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(x.content))
        for name in ("요약", "층별·부재별", "객체별 산출근거", "철근(IFC 실측)", "검증", "수동조정", "실행예산", "설계변경 비교", "산출 기준·한계"):
            self.assertIn(name, wb.sheetnames)
        tmpl = self.client.get("/api/bim/prices/template/")
        self.assertEqual(tmpl.status_code, 200)


@skipUnless(HAS_IFC, "ifcopenshell 없음")
class BimChildProcessTests(TestCase):
    """운영에서는 해석이 웹 밖 자식 프로세스(manage.py bim_analyze)에서 돈다."""

    def setUp(self):
        from .bim_models import BimModelVersion, BimProject
        from .bim_testkit import build_sample_ifc

        self.tmp = tempfile.mkdtemp()
        self._ov = override_settings(BIM_DATA_DIR=self.tmp)
        self._ov.enable()
        user = get_user_model().objects.create_user(username="bim-child", password="pw-12345")
        p = BimProject.objects.create(owner=user, name="p")
        self.v = BimModelVersion.objects.create(project=p, original_name="m.ifc", status="processing")
        from .bim_views import version_dir

        os.makedirs(version_dir(self.v), exist_ok=True)
        build_sample_ifc(os.path.join(version_dir(self.v), "model.ifc"))

    def tearDown(self):
        self._ov.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_management_command_analyzes_the_model(self):
        from django.core.management import call_command

        call_command("bim_analyze", str(self.v.id))
        self.v.refresh_from_db()
        self.assertEqual(self.v.status, "ready", self.v.error)
        self.assertEqual(self.v.schema, "IFC4")

    def test_child_killed_for_memory_marks_error_and_keeps_web(self):
        import subprocess
        from unittest import mock

        from . import bim_views

        done = subprocess.CompletedProcess(args=[], returncode=-9, stdout="", stderr="")
        with mock.patch("subprocess.run", return_value=done) as run:
            bim_views._run_child(self.v.id)
        self.assertIn("bim_analyze", run.call_args[0][0])
        self.v.refresh_from_db()
        self.assertEqual(self.v.status, "error")
        self.assertIn("메모리", self.v.error)

    def test_child_timeout_marks_error(self):
        import subprocess
        from unittest import mock

        from . import bim_views

        with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="x", timeout=1)):
            bim_views._run_child(self.v.id)
        self.v.refresh_from_db()
        self.assertEqual(self.v.status, "error")
        self.assertIn("끝나지 않아", self.v.error)
