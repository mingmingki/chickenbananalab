"""The start cards' project facts (1. 프로젝트 확인): kept, sent to the AI as a hint, compared, exported."""
import io
import json
import re
import tempfile
from pathlib import Path
from unittest.mock import patch

import openpyxl
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from core import quantity_views as views

HOME = Path(__file__).with_name("templates").joinpath("core", "home.html")

FULL = {
    "project_name": "  OO지구   공동주택 신축공사 ", "project_type": "아파트", "structure_type": "철근콘크리트조",
    "building_count": 5, "basement_floors": "2", "above_floors": 25, "parking": "통합 지하주차장",
    "foundation_type": "매트기초", "excavation_type": "CIP등 흙막이공사", "drawing_phase": "실시설계",
}


class CleanProfileTests(SimpleTestCase):
    def test_known_fields_trimmed_and_numbers_in_range(self):
        profile = views._clean_project_profile(json.dumps(dict(FULL, extra="dropped")))
        self.assertEqual(profile["project_name"], "OO지구 공동주택 신축공사")
        self.assertEqual(profile["basement_floors"], 2)
        self.assertEqual(profile["above_floors"], 25)
        self.assertNotIn("extra", profile)
        self.assertEqual(list(profile), [key for key, *_ in views.QUANTITY_PROJECT_PROFILE_FIELDS])

    def test_unknown_and_bad_answers_are_left_out(self):
        profile = views._clean_project_profile({
            "project_name": "", "project_type": "모름", "structure_type": None, "building_count": 0,
            "basement_floors": 0, "above_floors": "2.5", "parking": True, "foundation_type": ["매트"],
            "excavation_type": "x" * 500, "drawing_phase": "-1",
        })
        self.assertEqual(profile, {"basement_floors": 0, "excavation_type": "x" * views.QUANTITY_PROJECT_PROFILE_TEXT_MAX,
                                   "drawing_phase": "-1"})
        self.assertIsNone(views._clean_project_profile({"above_floors": 151, "building_count": -1}))
        self.assertIsNone(views._clean_project_profile("not json"))
        self.assertIsNone(views._clean_project_profile("[1, 2]"))
        self.assertIsNone(views._clean_project_profile(""))
        self.assertIsNone(views._clean_project_profile(None))

    def test_the_ai_reads_them_as_a_hint_not_a_correction(self):
        profile = views._clean_project_profile(FULL)
        self.assertIsNone(views._with_project_profile(None, None))
        self.assertEqual(views._with_project_profile("고쳐주세요", None), "고쳐주세요")
        block = views._with_project_profile(None, profile)
        self.assertTrue(block.startswith("[사용자 기본정보"))
        self.assertIn("정정 내용이 아니므로", block)
        self.assertIn("- 지하 층수: 2개층", block)
        self.assertIn("- 동 수: 5개 동", block)
        both = views._with_project_profile(views._with_drawing_notes("지하 2개층", "메모"), profile)
        self.assertLess(both.index("[사용자 도면 메모"), both.index("[사용자 기본정보"))


class _NoThread:
    started = []

    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        self.args = args

    def start(self):
        _NoThread.started.append(self.args)


class OverviewCheckProfileTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        override = override_settings(QUANTITY_STATE_DB=str(Path(tmp.name) / "state.sqlite3"))
        override.enable()
        self.addCleanup(override.disable)
        staff = get_user_model().objects.create_user("staff", password="staff-pass-1", is_staff=True)
        self.client.force_login(staff)
        _NoThread.started = []

    def post(self, profile=None, job="job-1"):
        data = {"job_id": job, "review_id": "rev-x",
                "structural_pdf": SimpleUploadedFile("s.pdf", b"%PDF-1.4 tiny", content_type="application/pdf")}
        if profile is not None:
            data["project_profile"] = json.dumps(profile)
        with patch.object(views.threading, "Thread", _NoThread):
            return self.client.post("/api/quantity/overview-check/", data)

    def test_profile_is_kept_and_reaches_the_ai_context(self):
        response = self.post(FULL)
        self.assertEqual(response.status_code, 200)
        review_id = response.json()["review_id"]
        self.assertEqual(views._review_get(review_id)["project_profile"]["building_count"], 5)
        context = _NoThread.started[-1][4]
        self.assertIn("[사용자 기본정보", context)
        self.assertIn("기초 형식: 매트기초", context)

    def test_a_changed_profile_is_kept_without_reading_the_drawings_again(self):
        review_id = self.post(FULL).json()["review_id"]
        views._review_update(review_id, overview={"project_name": "x"})
        cached = self.post(dict(FULL, basement_floors=3), job="job-2")
        self.assertTrue(cached.json().get("cache_hit"))
        self.assertEqual(len(_NoThread.started), 1)
        self.assertEqual(views._review_get(review_id)["project_profile"]["basement_floors"], 3)

    def test_all_unknown_sends_nothing(self):
        self.post({"project_type": "모름", "basement_floors": None})
        self.assertIsNone(_NoThread.started[-1][4])


class ExcelProfileTests(SimpleTestCase):
    def build(self, body):
        request = RequestFactory().post("/api/quantity/download-excel/", json.dumps(body), content_type="application/json")
        request.user = get_user_model()(is_staff=True)
        return openpyxl.load_workbook(io.BytesIO(views._build_excel_response(request).content))

    def test_profile_leads_the_workbook_and_the_result_still_opens(self):
        results = {"structural": {"summary": "s", "items": [
            {"category": "콘크리트", "sub_category": "기둥", "quantity": 1, "unit": "㎥", "confidence": "high"}]}}
        book = self.build({"results": results, "project_profile": FULL,
                           "project_profile_checks": ["지하 층수: 입력 2개층 · 도면 개요 3개층", 7, "=HYPERLINK(1)"]})
        self.assertEqual(book.sheetnames[:2], [views.QUANTITY_PROFILE_SHEET, "구조 수량산출"])
        self.assertEqual(book.active.title, "구조 수량산출")
        cells = [c for r in book[views.QUANTITY_PROFILE_SHEET].iter_rows(values_only=True) for c in r if c]
        self.assertIn("OO지구 공동주택 신축공사", cells)
        self.assertIn("25층", cells)
        self.assertIn("지하 층수: 입력 2개층 · 도면 개요 3개층", cells)
        self.assertFalse(any(isinstance(c, str) and c.startswith("=") for c in cells))

    def test_cad_only_keeps_it_and_no_profile_adds_nothing(self):
        takeoff = {"buildings": [{"name": "101동", "rows": []}]}
        book = self.build({"results": {"floor_takeoff": takeoff}, "project_profile": {"basement_floors": 1}})
        self.assertEqual(book.sheetnames[0], views.QUANTITY_PROFILE_SHEET)
        self.assertEqual(book.active.title, "요약")
        plain = self.build({"results": {"floor_takeoff": takeoff}})
        self.assertNotIn(views.QUANTITY_PROFILE_SHEET, plain.sheetnames)


class ProfileCardsTemplateTests(SimpleTestCase):
    def setUp(self):
        self.html = HOME.read_text(encoding="utf-8")

    def test_cards_in_order_and_the_flow_starts_with_the_name(self):
        self.assertIn('var PROFILE_CARDS = ["name", "type", "structure", "scale", "parking", "foundation", "excavation", "phase"];',
                      self.html)
        self.assertIn("askProjectName();\n  }", self.html)  # startFlow
        self.assertIn('return key !== "parking" || state.answers.basementFloors !== 0;', self.html)  # no basement, no parking card
        for title in ("프로젝트 이름을 알려주세요.", "규모를 알려주세요.", "지하주차장은 어떤 형태인가요?",
                      "기초는 어떤 형식인가요?", "올리실 도면은 어느 단계 도면인가요?"):
            self.assertIn(title, self.html)

    def test_payload_keys_are_the_ones_the_server_keeps(self):
        start = self.html.index("function profilePayload() {")
        body = self.html[start:self.html.index("\n  }\n", start)]
        keys = re.findall(r"(\w+): ", body)
        self.assertEqual(keys, [key for key, *_ in views.QUANTITY_PROJECT_PROFILE_FIELDS])

    def test_scale_ranges_match_the_server(self):
        for field, key in (("buildingCount", "building_count"), ("basementFloors", "basement_floors"),
                           ("aboveFloors", "above_floors")):
            low, high = views.QUANTITY_PROJECT_PROFILE_RANGES[key]
            self.assertRegex(self.html, r'\["%s", "[^"]+", "[^"]+", %d, %d,' % (field, low, high))

    def test_profile_travels_and_is_compared(self):
        self.assertIn('fd.append("project_profile", JSON.stringify(profilePayload()));', self.html)
        self.assertIn("project_profile: profilePayload(),", self.html)
        self.assertIn("project_profile_checks: profileCheckLines()", self.html)
        self.assertIn('profileCheckBox("overview", profileOverviewChecks(overview),', self.html)
        self.assertIn('profileCheckBox("general_spec", profileSpecChecks(generalSpec),', self.html)
        self.assertIn("var floorProfile = profileFloorChecks(floors);", self.html)
