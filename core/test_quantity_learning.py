"""The site keeps learning from people checking the takeoff: choices as well as numbers and layer
names, carried to new drawings once enough jobs agree, and a staff page (학습 현황) that shows what
was learned and takes a wrong answer out."""
import json
import os
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from core import quantity_brain as qb
from core import quantity_floor_rebar as fr
from core import quantity_learning as ql
from core import quantity_views as views
from core import test_quantity_floor_takeoff as base
from core.quantity_assumed import pick
from core.quantity_brain import Brain


class ChoiceLearningTests(SimpleTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.brain = Brain(os.path.join(tmp.name, "brain.sqlite3"), seed=None)

    def test_a_choice_is_carried_once_two_jobs_agree_and_a_split_is_not(self):
        self.brain.learn_choice("override:grade", "SD500", owner=1, job="fv-1")
        self.assertEqual(qb.trusted_choices(self.brain.knowledge()), {})  # one job is not enough
        self.brain.learn_choice("override:grade", "SD400", owner=1, job="fv-2")
        self.brain.learn_choice("override:grade", "SD500", owner=1, job="fv-2")  # the job's latest answer counts
        known = self.brain.knowledge()
        self.assertEqual(known["choices"]["override:grade"], {"value": "SD500", "jobs": 2, "total": 2, "share": 1.0})
        self.assertEqual(qb.trusted_choices(known), {"override:grade": "SD500"})
        self.assertEqual(qb.trusted_choices(self.brain.knowledge(exclude_job="fv-2")), {})  # a job's own answer is not "other jobs"
        self.brain.learn_choice("override:grade", "SD600", job="fv-3")
        self.assertEqual(qb.trusted_choices(self.brain.knowledge()), {})  # 2 of 3 is a split
        self.brain.learn_choice("override:mat_extra_bars", False, job="fv-1")
        self.brain.learn_choice("override:mat_extra_bars", False, job="fv-2")
        self.assertIs(qb.trusted_choices(self.brain.knowledge())["override:mat_extra_bars"], False)
        self.brain.learn_choice("override:grade", 3, job="fv-4")  # not a choice: not kept
        self.assertEqual(self.brain.summary()["kinds"]["choice"], 6)

    def test_forget_takes_wrong_answers_out_and_the_summary_counts(self):
        self.brain.learn({"A-CONC": "wall"}, owner=1, job="fv-1")
        self.brain.learn_value("override:slab_thickness", 250, owner=2, job="fv-2")
        events = self.brain.events()
        self.assertEqual([e["kind"] for e in events], ["value", "confirm"])
        self.assertTrue(all(isinstance(e["id"], int) for e in events))
        self.assertEqual(self.brain.events(kind="confirm")[0]["payload"], {"A-CONC": "wall"})
        summary = self.brain.summary()
        self.assertEqual((summary["events"], summary["jobs"], summary["owners"]), (2, 2, 2))
        self.assertEqual(self.brain.forget([str(events[0]["id"]), True, "x", None]), 1)
        self.assertNotIn("override:slab_thickness", self.brain.knowledge()["values"])
        self.assertEqual(self.brain.forget([]), 0)

    def test_pick_uses_a_learned_choice_only_for_the_carried_keys_and_only_if_valid(self):
        learned = {"override:grade": "SD500", "override:slab_bars": "hd13@200", "override:mat_extra_bars": False,
                   "override:excavation_method": "오픈컷", "override:plain_wall_bars": "nonsense"}
        self.assertEqual(pick("grade", {}, learned, None), ("SD500", "learned"))
        self.assertEqual(pick("grade", {"grade": "SD600"}, learned, None), ("SD600", "person"))
        self.assertEqual(pick("slab_bars", {}, learned, "D10@200"), ("HD13@200", "learned"))
        self.assertEqual(pick("plain_wall_bars", {}, learned, "D10@300"), ("D10@300", "assumed"))
        self.assertEqual(pick("excavation_method", {}, learned, None), (None, "assumed"))  # site-bound: never carried


class LearnedChoicesInRebarTests(SimpleTestCase):
    def test_a_learned_grade_and_mat_bars_are_used_and_shown_as_learned(self):
        model = base.FloorRuleTests().model()
        rebar = fr.build_rebar(model, extras={"chair": False}, learned={"override:grade": "SD500", "override:foundation_bars": "D19@250"})
        self.assertTrue(any(key.endswith("|SD500") for key in rebar["by_bar"]))
        self.assertFalse(any(key.endswith("|SD400") for key in rebar["by_bar"]))
        self.assertIn("D19|SD500", rebar["buildings"][0]["rows"][0]["by_bar"])
        items = {a["key"]: a for a in rebar["assumed"]}
        self.assertIn("다른 현장 입력값", items["grade"]["value"])
        self.assertFalse(items["grade"]["set"])  # not set by a person on this job
        self.assertIn("다른 현장 입력값", items["foundation_bars"]["value"])


def _state(test):
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    override = override_settings(QUANTITY_STATE_DB=str(Path(tmp.name) / "state.sqlite3"))
    override.enable()
    test.addCleanup(override.disable)


class LearningAcrossJobsApiTests(TestCase):
    def setUp(self):
        _state(self)
        users = get_user_model().objects
        self.staff = users.create_user("staff", password="staff-pass-1", is_staff=True)
        self.client.force_login(self.staff)
        for job in ("fv-1", "fv-2", "fv-3"):
            views._quantity_state().begin_job(job, self.staff.pk, "api_quantity_floor_views", "x")
            views._result_set(job, {"ok": True, "results": {"floor_views": {"model": base.FloorRuleTests().model()}}})

    def save(self, job, overrides):
        return self.client.post("/api/quantity/floor-edits/", json.dumps({"floor_job_id": job, "overrides": overrides}),
                                content_type="application/json").json()

    def test_choices_people_set_on_two_jobs_start_the_third(self):
        self.save("fv-1", {"grade": "SD500", "slab_bars": "D13@200", "excavation_method": "오픈컷"})
        self.save("fv-1", {"grade": "SD500", "slab_bars": "D13@200", "excavation_method": "오픈컷"})  # saved again: nothing new
        self.assertEqual(views._brain().summary()["kinds"], {"choice": 3})
        self.assertNotIn("override:grade", views._learned_values("fv-3"))
        self.save("fv-2", {"grade": "SD500", "slab_bars": "D13@200", "excavation_method": "오픈컷"})
        learned = views._learned_values("fv-3")
        self.assertEqual((learned["override:grade"], learned["override:slab_bars"]), ("SD500", "D13@200"))
        rebar = self.client.post("/api/quantity/floor-rebar/", json.dumps({"floor_job_id": "fv-3"}),
                                 content_type="application/json").json()["rebar"]
        self.assertTrue(any(key.endswith("|SD500") for key in rebar["by_bar"]))
        self.assertIn("다른 현장 입력값", {a["key"]: a for a in rebar["assumed"]}["slab_bars"]["value"])
        # the method is kept as an answer but site-bound, so not used on the third job
        self.assertEqual(views._learned_values("fv-3").get("override:excavation_method"), "오픈컷")
        self.assertEqual(pick("excavation_method", {}, views._learned_values("fv-3"), None), (None, "assumed"))


class LearningPageTests(TestCase):
    def setUp(self):
        _state(self)
        users = get_user_model().objects
        self.staff = users.create_user("staff", password="staff-pass-1", is_staff=True)
        self.member = users.create_user("member", password="member-pass-1")
        brain = views._brain()
        brain.learn({"0_STR_CONC": "wall", "X-NOTE": None}, owner=self.staff.pk, job="fv-1", kind="correct")
        brain.learn({"0_STR_CONC": "wall"}, owner=self.staff.pk, job="fv-2")
        brain.learn_value("override:slab_thickness", 250, owner=self.staff.pk, job="fv-1")
        brain.learn_choice("override:grade", "SD500", owner=self.staff.pk, job="fv-1")
        brain.learn_choice("override:grade", "SD500", owner=self.staff.pk, job="fv-2")
        views._quantity_state().begin_job("fv-1", self.staff.pk, "api_quantity_floor_views", "x")

    def test_only_staff_see_it(self):
        self.assertEqual(self.client.get("/quantity/learning/").status_code, 302)  # to the login page
        self.client.force_login(self.member)
        self.assertEqual(self.client.get("/quantity/learning/").status_code, 403)
        self.assertEqual(self.client.post("/api/quantity/learning/forget/", json.dumps({"ids": [1]}),
                                          content_type="application/json").status_code, 403)

    def test_the_page_shows_what_was_learned_and_what_is_used(self):
        self.client.force_login(self.staff)
        response = self.client.get("/quantity/learning/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("수량산출 학습 현황", html)
        self.assertIn("0_STR_CONC", html)
        self.assertIn("새 도면에 씀", html)
        self.assertIn("슬래브 두께", html)
        self.assertIn("250mm", html)
        self.assertIn("강종 표기 없는 철근", html)
        self.assertIn("staff", html)  # who answered
        self.assertIn("수량산출 학습", html)  # the side menu link
        choice_only = self.client.get("/quantity/learning/?kind=choice").content.decode()
        self.assertIn("강종 표기 없는 철근 = SD500", choice_only)
        self.assertNotIn("레이어 2개: 0_STR_CONC", choice_only)

    def test_a_wrong_answer_can_be_taken_out(self):
        self.client.force_login(self.staff)
        wrong = views._brain().events(kind="correct")[0]["id"]
        answer = self.client.post("/api/quantity/learning/forget/", json.dumps({"ids": [wrong]}), content_type="application/json")
        self.assertEqual(answer.json(), {"ok": True, "forgotten": 1})
        self.assertEqual(views._brain().events(kind="correct"), [])
        self.assertEqual(self.client.post("/api/quantity/learning/forget/", json.dumps({"ids": []}),
                                          content_type="application/json").status_code, 400)


class LearningPageDataTests(SimpleTestCase):
    def test_lines_read_as_a_person_would(self):
        self.assertEqual(ql.event_text("choice", {"name": "override:mat_extra_bars", "value": False}), "매트 보강근 범위 = 빼기")
        self.assertEqual(ql.event_text("value", {"name": "foundation:tower", "value": 1.2}), "기초 두께 (주동) = 1.2m")
        self.assertEqual(ql.event_text("confirm", {"A": "beam", "B": None}), "레이어 2개: A → 보, B → 부재 아님")
