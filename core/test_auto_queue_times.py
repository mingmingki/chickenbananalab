from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from core.admin_home_views import auto_writer_counts
from core.management.commands import run_ai_auto_writer as writer
from core.models import AIAutoKeywordQueue, AIAutoWriterSetting
from core.test_auto_post_quality import guide_html


def make_item(status, *, created_at=None, started_at=None, finished_at=None, keyword="키워드"):
    item = AIAutoKeywordQueue.objects.create(category="bim", keyword=keyword, status=status)
    AIAutoKeywordQueue.objects.filter(pk=item.pk).update(
        created_at=created_at or timezone.now(),
        started_at=started_at,
        finished_at=finished_at,
    )
    item.refresh_from_db()
    return item


class TodayDoneCountTests(TestCase):
    def setUp(self):
        local_now = timezone.localtime()
        self.now = local_now.replace(hour=15, minute=0, second=0, microsecond=0)
        self.today_morning = self.now.replace(hour=1)
        self.yesterday = self.now - timedelta(days=1)

    def test_counts_by_finish_time_with_created_time_for_old_rows(self):
        make_item("done", created_at=self.yesterday, finished_at=self.today_morning, keyword="어제 넣고 오늘 끝남")
        make_item("done", created_at=self.today_morning, finished_at=None, keyword="완료 시각 없는 오늘 항목")
        make_item("done", created_at=self.today_morning, finished_at=self.yesterday, keyword="어제 끝남")
        make_item("done", created_at=self.yesterday, finished_at=None, keyword="완료 시각 없는 어제 항목")
        make_item("failed", created_at=self.today_morning, finished_at=self.today_morning, keyword="실패")
        make_item("waiting", created_at=self.today_morning, keyword="대기")

        self.assertEqual(writer.get_today_done_count(self.now), 2)
        self.assertEqual(auto_writer_counts(self.now)["done_today"], 2)

    def test_midnight_is_local_time(self):
        midnight = self.now.replace(hour=0)
        make_item("done", created_at=self.yesterday, finished_at=midnight, keyword="자정")
        make_item("done", created_at=self.yesterday, finished_at=midnight - timedelta(seconds=1), keyword="자정 직전")

        self.assertEqual(writer.get_today_done_count(self.now), 1)


class StaleProcessingTests(TestCase):
    def test_only_items_stuck_for_an_hour_go_back_to_waiting(self):
        now = timezone.now()
        old_start = make_item("processing", started_at=now - timedelta(minutes=61), keyword="멈춤")
        fresh = make_item("processing", started_at=now - timedelta(minutes=10), keyword="진행 중")
        legacy_old = make_item(
            "processing", created_at=now - timedelta(hours=3), started_at=None, keyword="시작 시각 없는 예전 항목"
        )
        legacy_new = make_item("processing", created_at=now, started_at=None, keyword="시작 시각 없는 새 항목")

        self.assertEqual(writer.recover_stale_processing_items(now), 2)

        for item in (old_start, fresh, legacy_old, legacy_new):
            item.refresh_from_db()
        self.assertEqual(old_start.status, "waiting")
        self.assertIsNone(old_start.started_at)
        self.assertIn("자동 복구", old_start.error_message)
        self.assertEqual(legacy_old.status, "waiting")
        self.assertEqual(fresh.status, "processing")
        self.assertEqual(legacy_new.status, "processing")


class WriterRunTimesTests(TestCase):
    def setUp(self):
        AIAutoWriterSetting.load()
        self.item = AIAutoKeywordQueue.objects.create(
            category="bim", keyword="Revit 패밀리 정리 순서", news_context="{}", status="waiting",
        )

    def run_writer(self, content):
        ai_data = {"title": "Revit 패밀리 정리 순서", "content": content, "category": "bim", "tags": ""}
        with mock.patch.object(writer, "generate_ai_post", return_value=ai_data):
            call_command("run_ai_auto_writer", "--force", stdout=StringIO())
        self.item.refresh_from_db()

    def test_done_item_keeps_start_and_finish_time(self):
        before = timezone.now()
        self.run_writer(guide_html())

        self.assertEqual(self.item.status, "done", self.item.error_message)
        self.assertGreaterEqual(self.item.started_at, before)
        self.assertGreaterEqual(self.item.finished_at, self.item.started_at)
        self.assertEqual(writer.get_today_done_count(), 1)

    def test_failed_item_keeps_finish_time(self):
        self.run_writer("<p>짧은 글</p>")

        self.assertEqual(self.item.status, "failed")
        self.assertIsNotNone(self.item.started_at)
        self.assertIsNotNone(self.item.finished_at)

    def test_item_stuck_in_processing_no_longer_blocks_the_writer(self):
        stuck = make_item(
            "processing", started_at=timezone.now() - timedelta(hours=2), keyword="멈춘 키워드"
        )
        AIAutoKeywordQueue.objects.filter(pk=self.item.pk).delete()
        self.item = stuck

        self.run_writer(guide_html())

        self.assertEqual(self.item.status, "done", self.item.error_message)
        self.assertIsNotNone(self.item.finished_at)
