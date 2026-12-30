"""담당자 확인: what a takeoff could not do on the drawings is told to the person, with how much rides
on it, why and what to do; staff see the same gaps across jobs (without file names)."""
import io
import json
import os
import tempfile
from pathlib import Path

import openpyxl
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from core import quantity_feedback as qf
from core import quantity_views as views
from core import test_quantity_floor_takeoff as base
from core.quantity_brain import Brain
from core.test_quantity_cad_path import state_db

HOME = Path(__file__).parent / "templates" / "core" / "home.html"
REVIEW_JS = Path(__file__).parent / "static" / "core" / "js" / "quantity_review.js"


def plan(number, title, kind="floor_plan"):
    return {"drawing_number": number, "drawing_title": title, "kind": kind}


def mark(category, name, plan_index=0, specs=None, flags=None):
    return {"category": category, "mark": name, "occurrences": [{"plan": plan_index, "count": 1}],
            "specs": specs or [], "flags": flags or []}


def links_with(plans, marks, issues=None):
    return {"plans": plans, "marks": marks, "issues": issues or []}


def rebar_with(assumed, net_kg=10000.0, rows=None):
    return {"net_kg": net_kg, "assumed": assumed, "buildings": [{"name": "101동", "rows": rows or []}]}


def assumed(key, label, value, amount, unit="kg", left_out=0.0, edit=True, set_=False):
    out = {"key": key, "label": label, "value": value, "amount": amount, "unit": unit, "left_out": left_out, "set": set_}
    if edit:
        out["edit"] = {"kind": "bar", "value": value}
    return out


class ReadingTests(SimpleTestCase):
    def test_files_that_did_not_open_and_references_not_uploaded_are_told_with_their_names(self):
        items = qf.reading_items({"convert_failed": [{"name": "zip/S-101 1층 구조평면도.dwg", "kind": "plan"}]},
                                 {"unreadable": ["S-102 2층 구조평면도.dwg"],
                                  "warnings": [{"file": "S-101.dwg", "missing_xrefs": ["XR-코어"]}]})
        by_id = {i["id"]: i for i in items}
        self.assertEqual(by_id["read:files"]["level"], "missing")
        self.assertEqual(by_id["read:files"]["examples"], ["S-101 1층 구조평면도.dwg", "S-102 2층 구조평면도.dwg"])
        self.assertIn("2개", by_id["read:files"]["title"])
        self.assertIn("DWG 2018", by_id["read:files"]["action"])
        self.assertEqual(by_id["read:xrefs"]["examples"], ["XR-코어"])

    def test_schedules_the_time_did_not_reach_are_told(self):
        items = qf.reading_items({"links_skipped": ["S-501 슬래브 일람표.dwg"], "links_failed": ["S-502.dwg"],
                                  "arch_failed": [{"name": "A-601 창호일람표.dwg", "label": "창호일람표"}]}, {})
        self.assertEqual({i["id"] for i in items}, {"read:schedules_time", "read:schedules_failed", "read:arch_schedules"})
        self.assertTrue(all(i["level"] == "default" for i in items))

    def test_nothing_to_tell_gives_nothing(self):
        self.assertEqual(qf.reading_items({}, {}), [])
        self.assertEqual(qf.collect(), [])


class ScheduleSheetTests(SimpleTestCase):
    def test_a_schedule_that_gave_nothing_is_unread_and_one_that_gave_another_kind_was_read(self):
        links = links_with(
            [plan("S-101", "1층 구조평면도"), plan("S-595", "공통 벽체 일람표-1", "schedule"),
             plan("S-331", "103동 기둥일람표", "schedule"), plan("S-233", "101동 옹벽 배근 일람표", "schedule")],
            [mark("walls", "CW1"), mark("beams", "G1", specs=[{"plan": 2}])])
        unread = qf.unread_schedules(links)
        self.assertEqual(unread, {"walls": [("S-595", "공통 벽체 일람표-1"), ("S-233", "101동 옹벽 배근 일람표")]})
        item = {i["id"]: i for i in qf.sheet_items(links)}["sheet:unread_schedules"]
        self.assertIn("2장", item["title"])
        self.assertEqual(item["examples"], ["S-595 공통 벽체 일람표-1", "S-233 101동 옹벽 배근 일람표"])

    def test_a_stair_hall_is_a_place_not_a_member_kind(self):
        links = links_with([plan("S02-501", "슬라브 배근 일람표-2 (101동,102동 계단실)", "schedule")], [])
        self.assertEqual(qf.schedule_sheets(links)[0][3], {"slabs"})
        self.assertNotIn("stairs", qf.unread_schedules(links))

    def test_sheet_issues(self):
        links = links_with([], [], issues=[{"reason": "cad_duplicate_number", "drawing_number": "S-111", "count": 2},
                                           {"reason": "cad_sheet_unidentified", "file": "x/S-101~112 평면도.dwg"},
                                           {"reason": "cad_sheet_unidentified", "file": "x/XREF-평면도.dwg"},  # an xref has no title block
                                           {"reason": "cad_sheet_not_in_index", "drawing_number": "S-999", "file": "a.dwg"},
                                           {"reason": "drawing_index_unread", "prefix": "S"}])
        by_id = {i["id"]: i for i in qf.sheet_items(links)}
        self.assertEqual(set(by_id), {"sheet:duplicate", "sheet:unnamed", "sheet:not_in_index"})
        self.assertEqual(by_id["sheet:duplicate"]["examples"], ["S-111 (2장)"])
        self.assertEqual(by_id["sheet:unnamed"]["examples"], ["S-101~112 평면도.dwg"])


class MemberTests(SimpleTestCase):
    def test_marks_no_schedule_gave_say_whether_the_schedule_was_there_and_what_rides_on_the_default(self):
        unread = links_with([plan("S-101", "평면도"), plan("S-595", "공통 벽체 일람표", "schedule")],
                            [mark("walls", "CW1"), mark("walls", "CW2")])
        rebar = rebar_with([assumed("plain_wall_bars", "부호 없는 벽 배근", "D10@300 양방향", 2500.0)])
        item = {i["id"]: i for i in qf.member_items(unread, {}, rebar)}["marks:walls"]
        self.assertEqual(item["level"], "default")
        self.assertEqual(item["title"], "벽 부호 2개를 일람표에서 못 찾았어요")
        self.assertIn("S-595", item["why"])
        self.assertIn("읽지 못했어요", item["why"])
        self.assertIn("2.5t(전체의 25%)", item["impact"])
        self.assertEqual(item["edit"], "plain_wall_bars")
        self.assertEqual(item["examples"], ["CW1", "CW2"])
        self.assertAlmostEqual(item["share"], 0.25)
        none = links_with([plan("S-101", "평면도")], [mark("walls", "CW1")])
        item = {i["id"]: i for i in qf.member_items(none, {}, rebar)}["marks:walls"]
        self.assertIn("올린 도면에 벽 일람표가 없어요", item["why"])
        self.assertIn("함께 올려 주세요", item["action"])

    def test_columns_whose_schedule_row_gave_no_bars_are_left_out(self):
        links = links_with([plan("S-201", "기둥 일람표", "schedule")], [mark("columns", "C1", specs=[{"plan": 0}])])
        rebar = rebar_with([], rows=[{"key": "1", "gaps": {"columns": {"C1": 4}}}, {"key": "2", "gaps": {"columns": {"C1": 4}}}])
        item = {i["id"]: i for i in qf.member_items(links, {}, rebar)}["marks:columns"]
        self.assertEqual(item["level"], "missing")
        self.assertIn("기둥 8개", item["impact"])

    def test_bar_texts_and_marks_a_note_names_for_the_rest_are_not_missing(self):
        links = links_with([plan("S-201", "기둥 일람표", "schedule")],
                           [dict(mark("columns", "4-UHD22"), flags=["defined_not_on_plans"], occurrences=[]),
                            dict(mark("slabs", "1S1"), flags=["defined_not_on_plans", "unlabelled_default_on_plans"], occurrences=[]),
                            dict(mark("beams", "G9"), flags=["defined_not_on_plans"], occurrences=[])])
        item = {i["id"]: i for i in qf.member_items(links, {}, None)}["marks:listed_only"]
        self.assertEqual(item["examples"], ["보 G9"])

    def test_small_defaults_with_no_marks_are_left_to_the_assumed_list(self):
        links = links_with([plan("S-101", "평면도")], [])
        rebar = rebar_with([assumed("beam_bars", "부호 없는 보 배근", "3-D19", 50.0)])
        self.assertEqual(qf.member_items(links, {}, rebar), [])


class StoreyAndValueTests(SimpleTestCase):
    def test_storeys_left_out_and_level_conflicts(self):
        takeoff = {"buildings": [{"name": "101동", "rows": [
            {"key": "15", "label": "15층", "gaps": [{"kind": "no_plan_above"}]},
            {"key": "B1", "label": "지하1층", "approximate": True, "concrete": {"total": 120.0}},
            {"key": "FT", "label": "기초", "approximate": True, "concrete": {"total": 900.0}}]}]}
        by_id = {i["id"]: i for i in qf.storey_items(takeoff)}
        self.assertEqual(by_id["storeys:no_plan_above"]["examples"], ["101동 15층"])
        self.assertEqual(by_id["storeys:no_plan_above"]["level"], "missing")
        self.assertEqual(by_id["storeys:approximate"]["examples"], ["101동 지하1층"])  # the foundation row is told on its own
        takeoff["buildings"][0]["rows"][1]["gaps"] = [{"kind": "columns_unlabelled", "area": 5.9}]
        drawn = {i["id"]: i for i in qf.storey_items(takeoff)}["storeys:columns_unlabelled"]
        self.assertEqual(drawn["examples"], ["101동 지하1층"])
        self.assertIn("5.9㎡", drawn["impact"])
        self.assertTrue(drawn["review"])
        levels = {"conflicts": [{"section": "101동", "level": "1", "values": [10.2, 10.9], "reason": "elevation_differs_between_drawings"},
                                {"section": "공통", "level": "B2", "values": [1.1], "reason": "several_elevations_in_one_drawing"}]}
        item = qf.level_items(levels)[0]
        self.assertEqual(item["examples"], ["101동 1층: 10.2m / 10.9m (도면마다 달라요)"])
        self.assertTrue(item["review"])

    def test_a_value_that_keeps_its_quantity_out_of_the_totals_waits_for_the_person(self):
        takeoff = {"buildings": [{"name": "101동", "totals": {"concrete": {"total": 8000.0}}, "rows": []}],
                   "assumed": [assumed("foundation_thickness", "기초 두께", "1.00m (가정)", 2000.0, "㎥", left_out=2000.0, edit=False)]}
        rebar = rebar_with([assumed("chair_bars", "고임철근(우마)", "D16", 900.0, left_out=800.0, edit=False),
                            assumed("grade", "강종 표기 없는 철근", "SD400", 1500.0)])
        by_id = {i["id"]: i for i in qf.assumed_items(takeoff, rebar)}
        waiting = by_id["waiting:foundation_thickness"]
        self.assertEqual(waiting["level"], "missing")
        self.assertAlmostEqual(waiting["share"], 0.25)
        self.assertIn("기초 두께 칸", waiting["action"])
        self.assertNotIn("waiting:chair_bars", by_id)  # it follows the foundation, nothing to enter for it
        self.assertEqual(by_id["default:grade"]["level"], "default")
        self.assertIn("15%", by_id["default:grade"]["impact"])

    def test_left_out_first_then_defaults_by_share_then_checks_and_checked_last(self):
        items = [qf.item("c:a", "check", "t", "c"), qf.item("d:a", "default", "t", "d1", share=0.1),
                 qf.item("d:b", "default", "t", "d2", share=0.3), qf.item("m:a", "missing", "t", "m")]
        self.assertEqual([i["id"] for i in qf.rank(items)], ["m:a", "d:b", "d:a", "c:a"])
        self.assertEqual([i["id"] for i in qf.rank(items, ["m:a"])], ["d:b", "d:a", "c:a", "m:a"])
        self.assertTrue(qf.rank(items, ["m:a"])[-1]["checked"])

    def test_checked_ids_are_cleaned(self):
        self.assertEqual(qf.clean_checked(["marks:walls", "marks:walls", "<x>", 3, "read:files"]), ["marks:walls", "read:files"])
        self.assertEqual(qf.clean_checked("marks:walls"), [])

    def test_staff_keep_no_file_names(self):
        item = qf.item("read:files", "missing", "도면 읽기", "도면 파일 1개를 열지 못했어요", examples=["비밀현장 S-101.dwg"])
        kept = qf.summary([item])
        self.assertNotIn("비밀현장", json.dumps(kept, ensure_ascii=False))


class BrainGapTests(SimpleTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.brain = Brain(os.path.join(tmp.name, "brain.sqlite3"), seed=None)

    def test_gaps_count_jobs_per_item_and_a_job_keeps_its_latest_list(self):
        walls = {"id": "marks:walls", "level": "default", "title": "벽 부호 3개", "share": 0.2}
        self.brain.note_gaps("job-1", "structure", [walls, {"id": "read:files", "level": "missing", "title": "파일"}])
        self.brain.note_gaps("job-1", "structure", [walls])  # the same job again: replaced, not added
        self.brain.note_gaps("job-2", "structure", [dict(walls, title="벽 부호 9개", share=0.4, checked=True)])
        gaps = self.brain.gaps()
        self.assertEqual([g["id"] for g in gaps], ["marks:walls"])
        self.assertEqual(gaps[0]["jobs"], 2)
        self.assertEqual(gaps[0]["checked"], 1)
        self.assertEqual(gaps[0]["title"], "벽 부호 9개")
        self.assertAlmostEqual(gaps[0]["share"], 0.4)
        self.assertEqual(self.brain.summary()["events"], 0)  # never counted as answers


class FeedbackApiTests(TestCase):
    def setUp(self):
        state_db(self)
        self.staff = get_user_model().objects.create_user("staff", password="staff-pass-1", is_staff=True)
        self.client.force_login(self.staff)
        views._quantity_state().begin_job("fv-1", self.staff.pk, "api_quantity_floor_views", "x")
        views._result_set("fv-1", {"ok": True, "results": {"floor_views": {
            "model": base.FloorRuleTests().model(), "unreadable": ["S-102 2층 구조평면도.dwg"]}}})
        views._quantity_state().put("floor_reading", "fv-1", {"links_skipped": ["S-501 슬래브 일람표.dwg"]})

    def post(self, url, body):
        return self.client.post(url, json.dumps(body), content_type="application/json")

    def test_the_results_carry_the_list_and_a_checked_item_is_kept_with_the_job(self):
        takeoff = self.post("/api/quantity/floor-takeoff/", {"floor_job_id": "fv-1"}).json()["takeoff"]
        ids = [i["id"] for i in takeoff["feedback"]]
        self.assertEqual(ids[0], "read:files")  # left out first
        self.assertIn("read:schedules_time", ids)
        saved = self.post("/api/quantity/floor-edits/", {"floor_job_id": "fv-1", "checked": ["read:files", "bad id"]}).json()
        self.assertEqual(saved["checked"], ["read:files"])
        rebar = self.post("/api/quantity/floor-rebar/", {"floor_job_id": "fv-1"}).json()["rebar"]
        files = {i["id"]: i for i in rebar["feedback"]}["read:files"]
        self.assertTrue(files["checked"])
        self.assertEqual(rebar["feedback"][-1]["id"], "read:files")  # checked goes last
        # other edits keep the checked list
        self.post("/api/quantity/floor-edits/", {"floor_job_id": "fv-1", "overrides": {"slab_thickness": 250}})
        self.assertEqual(self.post("/api/quantity/floor-edits/", {"floor_job_id": "fv-1"}).json()["checked"], ["read:files"])
        # staff see it on the learning page, without the file name
        gaps = views._brain().gaps()
        self.assertIn("read:files", [g["id"] for g in gaps])
        self.assertNotIn("S-102", json.dumps(gaps, ensure_ascii=False))

    def test_the_review_page_shows_the_list(self):
        html = self.client.get("/quantity/review/fv-1/").content.decode("utf-8")
        self.assertIn('"checklist":[', html)
        self.assertIn("window.cblQuantityChecklist", html)

    def test_the_learning_page_lists_the_gaps(self):
        self.post("/api/quantity/floor-takeoff/", {"floor_job_id": "fv-1"})
        html = self.client.get("/quantity/learning/").content.decode("utf-8")
        self.assertIn("현장에서 못 한 것", html)
        self.assertIn("read:files", html)


class FeedbackExcelTests(SimpleTestCase):
    def test_the_cad_only_excel_has_the_list_after_the_summary(self):
        from django.test import RequestFactory
        takeoff = {"buildings": [{"name": "101동", "rows": [], "totals": {"concrete": {"total": 1.0}, "formwork": {"total": 1.0}}}]}
        items = qf.rank([qf.item("read:files", "missing", "도면 읽기", "도면 파일 1개를 열지 못했어요",
                                 action="다시 저장해 올려 주세요", examples=["S-101.dwg"])])
        body = json.dumps({"results": {"floor_takeoff": takeoff, "floor_feedback": items}}, ensure_ascii=False)
        request = RequestFactory().post("/api/quantity/download-excel/", data=body, content_type="application/json")
        response = views._build_excel_response(request)
        self.assertEqual(response.status_code, 200)
        book = openpyxl.load_workbook(io.BytesIO(response.content))
        self.assertEqual(book.sheetnames[:2], ["요약", "담당자 확인"])
        sheet = book["담당자 확인"]
        self.assertEqual(sheet["A2"].value, "빠짐")
        self.assertEqual(sheet["B2"].value, "도면 파일 1개를 열지 못했어요")
        self.assertEqual(sheet["F2"].value, "S-101.dwg")


class FeedbackPageTests(SimpleTestCase):
    def test_the_summary_card_and_the_review_page_show_the_list(self):
        html = HOME.read_text(encoding="utf-8")
        self.assertIn("quantity_checklist.js", html)
        self.assertIn("function quantityChecklist(takeoff, rebar, arch)", html)
        self.assertIn("flow.data.results.floor_feedback = checklist", html)
        self.assertIn('quantityPost("/api/quantity/floor-edits/", { floor_job_id: job.id, checked: ids })', html)
        review = REVIEW_JS.read_text(encoding="utf-8")
        self.assertIn("function renderChecklist()", review)
        self.assertIn("checked: ids", review)
