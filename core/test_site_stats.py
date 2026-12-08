"""사이트 통계 화면: 방문 기록이 많아도 빨리 열리고, 숫자는 예전과 같아야 한다."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from core import site_stats
from core.models import Post, VisitLog

KST = ZoneInfo("Asia/Seoul")


def visit(when, visitor_key, is_bot=False):
    log = VisitLog.objects.create(path="/", visitor_key=visitor_key, is_bot=is_bot)
    VisitLog.objects.filter(pk=log.pk).update(created_at=when)


class VisitStatsTests(TestCase):
    def test_visits_are_counted_by_korean_day_without_bots(self):
        visit(datetime(2026, 11, 30, 23, 59, 59, tzinfo=KST), "before")
        visit(datetime(2026, 12, 1, 23, 30, tzinfo=KST), "a")
        # 한국 12월 2일 00:30은 UTC로는 12월 1일이다.
        visit(datetime(2026, 12, 2, 0, 30, tzinfo=KST), "a")
        visit(datetime(2026, 12, 2, 10, 0, tzinfo=KST), "b")
        visit(datetime(2026, 12, 2, 11, 0, tzinfo=KST), "b")
        visit(datetime(2026, 12, 2, 12, 0, tzinfo=KST), "bot", is_bot=True)
        visit(datetime(2026, 12, 3, 0, 0, tzinfo=KST), "after")

        daily, visitors = site_stats.visit_stats(date(2026, 12, 1), date(2026, 12, 2))

        self.assertEqual(daily, {
            date(2026, 12, 1): {"visits": 1, "visitors": 1},
            date(2026, 12, 2): {"visits": 3, "visitors": 2},
        })
        self.assertEqual(visitors, 2)

    def test_no_visits(self):
        self.assertEqual(site_stats.visit_stats(date(2026, 12, 1), date(2026, 12, 7)), ({}, 0))
        self.assertIsNone(site_stats.first_visit_date())

    def test_first_visit_date_skips_bots(self):
        visit(datetime(2026, 6, 1, 9, 0, tzinfo=KST), "bot", is_bot=True)
        visit(datetime(2026, 6, 2, 0, 10, tzinfo=KST), "person")
        self.assertEqual(site_stats.first_visit_date(), date(2026, 6, 2))


class PostTotalsTests(TestCase):
    def test_counts_posts_views_and_attachments_in_one_pass(self):
        Post.objects.create(category="bim", title="공개 글", content="본문", views=7, program_file="post_program_files/a.zip")
        Post.objects.create(category="bim", title="초안", content="본문", is_published=False, views=3, video_file="post_videos/a.mp4")
        Post.objects.create(category="bim", title="공개 글 2", content="본문")

        with self.assertNumQueries(1):
            totals = site_stats.post_totals()

        self.assertEqual(totals, {"total": 3, "published": 2, "drafts": 1, "views": 10, "programs": 1, "videos": 1})


class SiteStatsPageTests(TestCase):
    def setUp(self):
        admin = User.objects.create_user("stats-admin", password="pw", is_staff=True)
        self.client.force_login(admin)

    def test_page_shows_todays_and_period_visitors(self):
        now = timezone.localtime()
        visit(now, "x")
        visit(now, "x")
        visit(now - timedelta(days=3), "y")
        visit(now - timedelta(days=10), "z")

        response = self.client.get("/dashboard/stats/?period=7")

        self.assertEqual(response.status_code, 200)
        ctx = response.context
        self.assertEqual(ctx["today_visits"], 2)
        self.assertEqual(ctx["today_visitors"], 1)
        self.assertEqual(ctx["total_visits_30"], 3)
        self.assertEqual(ctx["total_visitors_30"], 2)
        self.assertEqual(len(ctx["daily_visit_rows"]), 7)
        self.assertEqual(ctx["daily_visit_rows"][0]["date"], timezone.localdate())

    def test_all_period_starts_at_the_first_visit(self):
        visit(timezone.localtime() - timedelta(days=40), "old")

        response = self.client.get("/dashboard/stats/?period=all")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["daily_visit_rows"]), 41)
        self.assertEqual(response.context["total_visitors_30"], 1)

    def test_post_lists_do_not_load_the_post_body(self):
        Post.objects.create(category="bim", title="많이 본 글", content="긴 본문" * 1000, views=50)
        for n in range(3):
            Post.objects.create(category="bim", title=f"글 {n}", content="본문", is_published=n % 2 == 0)

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get("/dashboard/stats/")

        # 목록에서 글마다 빠진 칸을 다시 읽지 않는다(2026-12-08 운영에서 글 20개가 20번 더 읽혔다).
        per_post = [q["sql"] for q in queries.captured_queries if 'WHERE "core_post"."id" =' in q["sql"]]
        self.assertEqual(per_post, [])

        top = list(response.context["top_posts"])
        self.assertEqual(top[0].title, "많이 본 글")
        self.assertIn("content", top[0].get_deferred_fields())
        self.assertContains(response, "많이 본 글")
