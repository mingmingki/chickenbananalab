"""자동글 생성 페이지(/dashboard/ai-post/)와 그 페이지가 띄우는 명령(2026-12-08).

페이지는 시간별 자동글의 대기열을 그대로 보여 주고, 고른 주제를 같은 명령
(run_ai_auto_writer --items)으로 쓴다. 실제 프로세스는 띄우지 않고 _launch를 바꿔 끼운다.
"""

import json
import tempfile
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from core import auto_writer_runs
from core.auto_post_quality import MANUAL_REASON
from core.management.commands import run_ai_auto_writer as writer
from core.models import AIAutoKeywordQueue, AIAutoWriterSetting, Post
from core.test_auto_post_quality import guide_html

PAGE = "/dashboard/ai-post/"
STATUS = "/dashboard/ai-post/status/"
ISSUE_REASON = (
    "뉴스 이슈 · 언론 11곳 · 한수원, SC 구조 실증으로 원전 공기 40% 단축 · "
    "기술 의견 방향: 철근콘크리트 대비 시공 순서 차이 · 네이버 월 검색 1,200회 (강판콘크리트)"
)
GUIDE_REASON = "검색 수요 · 네이버에서 꾸준히 찾는 주제 · 네이버 월 검색 2,400회 (공사일보 양식)"


class RunStateMixin:
    """작업 상태 파일을 임시 폴더에 두고, 백그라운드 명령은 띄우지 않는다."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state_file = Path(folder.name) / "auto_writer_run.json"
        for patcher in (
            mock.patch.object(auto_writer_runs, "state_path", return_value=self.state_file),
            mock.patch.object(auto_writer_runs, "_launch"),
        ):
            started = patcher.start()
            self.addCleanup(patcher.stop)
        self.launch = started

    def state(self):
        return json.loads(self.state_file.read_text(encoding="utf-8"))


class AiPostPageTests(RunStateMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.admin = get_user_model().objects.create_superuser("ai-post-admin", "", "pw")
        self.client.force_login(self.admin)
        self.issue = AIAutoKeywordQueue.objects.create(
            category="construction_work", keyword="강판콘크리트(SC) 구조가 원전 공기를 줄이는 원리",
            reason=ISSUE_REASON, status="waiting", order=1,
            news_context=json.dumps({"source_url": "https://news.example/3"}),
        )
        self.guide = AIAutoKeywordQueue.objects.create(
            category="construction_work", keyword="공사일보 양식에 꼭 남길 항목", reason=GUIDE_REASON,
            status="waiting", order=2, news_context="{}",
        )
        self.bim = AIAutoKeywordQueue.objects.create(
            category="bim", keyword="Revit 2027 템플릿에서 먼저 확인할 것", reason="웹 검색 이슈 · Autodesk 발표",
            status="waiting", order=3, news_context="{}",
        )

    def test_page_shows_todays_topics_by_category_with_where_they_came_from(self):
        response = self.client.get(PAGE)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("<h1>자동글 생성</h1>", html)
        self.assertIn('class="is-active" aria-current="page">자동글 생성</a>', html)
        self.assertIn(self.issue.keyword, html)
        self.assertIn("기술 해설", html)
        self.assertIn("언론 11곳 · 한수원, SC 구조 실증으로 원전 공기 40% 단축", html)
        self.assertIn("철근콘크리트 대비 시공 순서 차이", html)
        self.assertIn("실무 가이드", html)
        self.assertIn("2,400", html)
        self.assertIn('name="queue_ids" value="%d"' % self.bim.pk, html)
        self.assertIn('name="manual_keywords"', html)
        self.assertIn('name="owner_request"', html)
        self.assertNotIn("기본 글감", html)
        # 언어 고르기는 없다(한국어만).
        self.assertNotIn('name="language"', html)

    def test_only_admins_can_open_it(self):
        self.client.logout()
        self.assertEqual(self.client.get(PAGE).status_code, 302)
        member = get_user_model().objects.create_user("member", "", "pw")
        self.client.force_login(member)
        self.assertEqual(self.client.get(PAGE).status_code, 302)
        self.assertEqual(self.client.post(PAGE, {"action": "refill"}).status_code, 302)
        self.launch.assert_not_called()

    def test_selected_and_typed_topics_start_one_writer_run(self):
        response = self.client.post(PAGE, {
            "action": "write",
            "queue_ids": [str(self.issue.pk), str(self.bim.pk)],
            "manual_category": "bim",
            "manual_keywords": "Revit 링크 모델 상대 경로 관리\n\n",
            "owner_request": "발주처 입장도 한 문단 넣어 줘",
        })
        self.assertRedirects(response, PAGE, fetch_redirect_response=False)

        typed = AIAutoKeywordQueue.objects.get(keyword="Revit 링크 모델 상대 경로 관리")
        self.assertEqual(typed.reason, MANUAL_REASON)
        self.assertEqual(typed.status, "waiting")
        self.assertLess(typed.order, self.issue.order)
        self.assertEqual(json.loads(typed.news_context)["owner_request"], "발주처 입장도 한 문단 넣어 줘")
        self.issue.refresh_from_db()
        context = json.loads(self.issue.news_context)
        self.assertEqual(context["owner_request"], "발주처 입장도 한 문단 넣어 줘")
        self.assertEqual(context["source_url"], "https://news.example/3")

        ids = [self.issue.pk, self.bim.pk, typed.pk]
        self.launch.assert_called_once_with(["--items", ",".join(str(item_id) for item_id in ids)])
        self.assertEqual(self.state()["kind"], "write")
        self.assertEqual(self.state()["item_ids"], ids)

    def test_typed_topic_starts_when_the_queue_already_begins_at_zero(self):
        # 2026-12-08 운영: 대기열 맨 앞 order가 0이라 -1을 넣다가 저장이 막혔다.
        AIAutoKeywordQueue.objects.filter(pk=self.issue.pk).update(order=0)
        self.client.post(PAGE, {
            "action": "write", "manual_category": "construction_work",
            "manual_keywords": "겨울철 콘크리트 타설 시 유의사항\n거푸집 존치기간 판단 기준",
        })
        typed = list(AIAutoKeywordQueue.objects.filter(reason=MANUAL_REASON).order_by("pk"))
        self.assertEqual([item.order for item in typed], [0, 0])
        self.launch.assert_called_once_with(["--items", f"{typed[0].pk},{typed[1].pk}"])

    def test_run_panel_and_status_show_progress(self):
        self.client.post(PAGE, {"action": "write", "queue_ids": [str(self.bim.pk)]})
        post = Post.objects.create(title="Revit 2027 템플릿 점검", content="본문", category="bim", ai_review_passed=True)
        AIAutoKeywordQueue.objects.filter(pk=self.bim.pk).update(status="done", generated_post=post)

        status = self.client.get(STATUS).json()
        self.assertTrue(status["running"])
        self.assertEqual(status["rows"][0]["label"], "저장함")
        self.assertEqual(status["rows"][0]["post_url"], f"/post/{post.pk}/edit/")

        html = self.client.get(PAGE).content.decode()
        self.assertIn('id="apRun"', html)
        self.assertIn('data-running="1"', html)
        # 쓰는 중인 주제는 고를 목록에서 뺀다.
        self.assertNotIn('name="queue_ids" value="%d"' % self.bim.pk, html)

        auto_writer_runs.finish(True, "1개 가운데 1개를 썼습니다.")
        self.assertFalse(self.client.get(STATUS).json()["running"])

    def test_a_second_run_waits_for_the_first(self):
        self.client.post(PAGE, {"action": "write", "queue_ids": [str(self.bim.pk)]})
        self.client.post(PAGE, {"action": "write", "queue_ids": [str(self.guide.pk)]})
        self.assertEqual(self.launch.call_count, 1)

    def test_item_left_processing_by_a_crash_does_not_block_the_page(self):
        AIAutoKeywordQueue.objects.filter(pk=self.guide.pk).update(
            status="processing", started_at=timezone.now() - timedelta(hours=3),
        )
        self.client.post(PAGE, {"action": "write", "queue_ids": [str(self.bim.pk)]})
        self.launch.assert_called_once()

    def test_limits_and_mistakes_are_refused_before_starting(self):
        Post.objects.create(title="Revit 링크 모델 상대 경로 관리", content="본문", category="bim")
        cases = [
            {"action": "write"},
            {"action": "write", "manual_category": "bim", "manual_keywords": "\n".join(f"Revit 주제 {n}번" for n in range(6))},
            {"action": "write", "manual_keywords": "카테고리 없이 적은 주제"},
            {"action": "write", "manual_category": "bim", "manual_keywords": "Revit 링크 모델 상대 경로 관리"},
            {"action": "write", "manual_category": "bim", "manual_keywords": "revit 2027 템플릿에서 먼저 확인할 것"},
            {"action": "write", "queue_ids": ["999999"]},
        ]
        for data in cases:
            response = self.client.post(PAGE, data, follow=True)
            self.assertEqual(len(list(response.context["messages"])), 1, data)
        self.launch.assert_not_called()
        self.assertFalse(AIAutoKeywordQueue.objects.filter(reason=MANUAL_REASON).exists())

    def test_typed_topics_are_removed_when_the_run_cannot_start(self):
        self.launch.side_effect = OSError("no shell")
        response = self.client.post(PAGE, {
            "action": "write", "manual_category": "bim", "manual_keywords": "Revit 링크 모델 상대 경로 관리",
        }, follow=True)
        self.assertIn("작업을 시작하지 못했어요", response.content.decode())
        self.assertFalse(AIAutoKeywordQueue.objects.filter(reason=MANUAL_REASON).exists())
        self.assertTrue(self.state()["finished_at"])
        self.assertFalse(self.state()["ok"])

    def test_refill_button_starts_the_same_refill_as_the_hourly_writer(self):
        self.client.post(PAGE, {"action": "refill"})
        self.launch.assert_called_once_with(["--refill"])
        self.assertEqual(self.state()["kind"], "refill")


class WriterCommandFromPageTests(RunStateMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.setting = AIAutoWriterSetting.load()
        self.setting.is_enabled = False  # 운영처럼 시간별 자동글이 꺼져 있어도 고른 글은 쓴다.
        self.setting.next_run_at = None
        self.setting.save()
        self.first = AIAutoKeywordQueue.objects.create(
            category="bim", keyword="Revit 패밀리 정리 순서", reason=MANUAL_REASON, news_context="{}", status="waiting", order=1,
        )
        self.untouched = AIAutoKeywordQueue.objects.create(
            category="bim", keyword="다음 시간별 주제", news_context="{}", status="waiting", order=2,
        )
        auto_writer_runs._write({"kind": "write", "item_ids": [self.first.pk], "started_at": timezone.now().isoformat()})

    def test_selected_item_is_written_without_moving_the_hourly_schedule(self):
        ai_data = {"title": "Revit 패밀리 정리 순서", "content": guide_html(), "category": "bim", "tags": ""}
        with mock.patch.object(writer, "generate_ai_post", return_value=ai_data):
            call_command("run_ai_auto_writer", "--items", f"{self.first.pk},{self.first.pk}", stdout=StringIO())

        self.first.refresh_from_db()
        self.untouched.refresh_from_db()
        self.setting.refresh_from_db()
        self.assertEqual(self.first.status, "done", self.first.error_message)
        self.assertFalse(self.first.generated_post.is_published)
        self.assertEqual(self.untouched.status, "waiting")
        self.assertIsNone(self.setting.next_run_at)
        self.assertEqual(Post.objects.count(), 1)
        self.assertTrue(self.state()["ok"])
        self.assertIn("1개 가운데 1개를 썼습니다", self.state()["message"])

    def test_item_no_longer_waiting_is_skipped(self):
        AIAutoKeywordQueue.objects.filter(pk=self.first.pk).update(status="done")
        with mock.patch.object(writer, "generate_ai_post") as generate:
            call_command("run_ai_auto_writer", "--items", str(self.first.pk), stdout=StringIO())
        generate.assert_not_called()
        self.assertTrue(self.state()["finished_at"])

    def test_refill_replaces_waiting_topics_and_records_the_result(self):
        for field in writer.AUTO_NAVER_SETTING_FIELDS.values():
            setattr(self.setting, field, field == "use_bim")
        self.setting.save()
        news = [{"keyword": "BIM 의무화 확대 발표", "reason": "웹 검색 이슈 · 국토부", "source_url": ""}]
        with mock.patch.object(writer, "recommend_keywords_from_news", return_value=news):
            call_command("run_ai_auto_writer", "--refill", stdout=StringIO())
        self.assertEqual(
            list(AIAutoKeywordQueue.objects.filter(status="waiting").values_list("keyword", flat=True)),
            ["BIM 의무화 확대 발표"],
        )
        self.assertTrue(self.state()["ok"])
        self.assertIn("1개", self.state()["message"])

    def test_refill_failure_is_recorded(self):
        with mock.patch.object(writer, "refill_auto_queue_from_today_news", side_effect=RuntimeError("quota")):
            call_command("run_ai_auto_writer", "--refill", stdout=StringIO())
        self.assertFalse(self.state()["ok"])
        self.assertIn("quota", self.state()["message"])
        self.assertEqual(AIAutoKeywordQueue.objects.filter(status="waiting").count(), 2)


class RunStateTests(RunStateMixin, TestCase):
    def test_a_run_without_an_end_stops_counting_after_two_hours(self):
        auto_writer_runs._write({"kind": "write", "item_ids": [], "started_at": timezone.now().isoformat()})
        self.assertTrue(auto_writer_runs.is_running())
        old = (timezone.now() - timedelta(hours=3)).isoformat()
        auto_writer_runs._write({"kind": "write", "item_ids": [], "started_at": old})
        self.assertFalse(auto_writer_runs.is_running())

    def test_broken_state_file_reads_as_no_run(self):
        self.state_file.write_text("{not json", encoding="utf-8")
        self.assertEqual(auto_writer_runs.read(), {})
        self.assertFalse(auto_writer_runs.is_running())
