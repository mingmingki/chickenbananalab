from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from core import site_stats
from core.models import VisitLog

class AdminHomeLatencyTests(TestCase):
    def test_aggregate_matches_old_calculation_with_duplicate_visitors_bots_and_boundaries(self):
        today = date(2026,12,17)
        tz = ZoneInfo("Asia/Seoul")
        for days,hour,person,bot in [
            (0,0,"a",False),(0,23,"a",False),(1,23,"a",False),
            (6,0,"b",False),(7,23,"c",False),(29,0,"d",False),
            (30,23,"excluded",False),(0,12,"bot",True),(-1,0,"future",False),
        ]:
            value = datetime.combine(today-timedelta(days=days),datetime.min.time()).replace(hour=hour,tzinfo=tz)
            row = VisitLog.objects.create(path="/",visitor_key=person,is_bot=bot)
            VisitLog.objects.filter(pk=row.pk).update(created_at=value)
        with timezone.override(tz):
            expected_week, expected_7 = site_stats.visit_stats(today-timedelta(days=6),today)
            _, expected_30 = site_stats.visit_stats(today-timedelta(days=29),today)
            with self.assertNumQueries(2):
                actual = site_stats.admin_home_visit_stats(today)
            self.assertEqual(actual,(expected_week,expected_7,expected_30))
            self.assertEqual(actual[1:],(2,4))

    def test_lightweight_staff_page_and_full_video_fallback(self):
        staff=User.objects.create_user("latency-staff",password="pw",is_staff=True)
        self.client.force_login(staff)
        url=reverse("admin_home")
        r=self.client.get(url)
        self.assertEqual(r.status_code,200)
        self.assertContains(r,"기존 화면")
        self.assertContains(r,'href="/dashboard/videos/"')  # 영상은 '영상 관리'에서 따로
        self.assertContains(r,"AI 비즈니스 센터")
        self.assertNotContains(r,'id="videoUploadChoiceModal"')
        self.assertLess(len(r.content),50000)
        self.assertIn("no-store",r.headers["Cache-Control"])
        full=self.client.get(url+"?video=1")
        self.assertContains(full,'id="videoUploadChoiceModal"')
        self.assertContains(full,"openVideoUploadChoiceModal();")
        self.assertTrue(full.context["open_video_choice"])
        self.assertGreater(len(full.content),len(r.content)*3)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code,302)
