from datetime import timedelta
from unittest.mock import patch, Mock
from django.test import TestCase
from django.utils import timezone
from core import business_autoblog as auto
from core import business_editorial as ed
from core.business_company import month_start
from core.business_company_models import BusinessBudget, BusinessWorkItem
from core.business_editorial_models import BusinessEditorialRequest
from core.models import BusinessJob

URL = "https://blog.google/innovation-and-ai/models-and-research/gemini-models/example/"
TEXT = "A source grounded technical announcement describes supported software features and limitations. " * 15

class AutoBlogTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        BusinessJob.objects.filter(key__in=auto.ROLES).update(state="active")
        self.candidate = ("Official technology announcement", URL, self.now, TEXT)

    def test_url_allowlist(self):
        self.assertTrue(auto.source_allowed(URL))
        for u in (
            "https://blog.google.evil.example/innovation-and-ai/example/",
            "https://blog.google@example.com/innovation-and-ai/example/",
            "https://blog.google:443/innovation-and-ai/example/",
            "https://blog.google/innovation-and-ai/example/?x=1",
            "https://blog.google/innovation-and-ai/../example/",
            "http://blog.google/innovation-and-ai/example/",
            "https://blog.google/products/ads-commerce/example/",
        ):
            self.assertFalse(auto.source_allowed(u), u)

    def test_source_extraction(self):
        html = '<article class="uni-article-wrapper"><script>evil()</script>' + "<p>"+TEXT+"</p></article>"
        evidence = auto.article_text(html)
        self.assertGreaterEqual(len(evidence),600)
        self.assertNotIn("evil",evidence)
        self.assertEqual(auto.article_text("<p>"+TEXT+"</p>"), "")
        with self.assertRaises(ValueError):
            list(auto.feed_entries(b"<!DOCTYPE rss><rss/>", self.now))

    def test_daily_queue_and_private_worker(self):
        with patch.object(auto, "candidates", return_value=iter([self.candidate])):
            self.assertEqual(auto.queue_daily(self.now), "AUTO_BLOG_QUEUED")
            self.assertEqual(auto.queue_daily(self.now), "ALREADY_QUEUED_TODAY")
        request = BusinessEditorialRequest.objects.get()
        self.assertIsNone(request.requester_id)
        self.assertEqual(request.target,"blog")
        self.assertEqual(request.category,"tech")
        self.assertEqual(request.mode,"ai")
        self.assertEqual(request.source_url,URL)
        self.assertIn(TEXT,request.body)
        self.assertEqual(BusinessBudget.objects.count(),0)
        with patch.object(ed,"ai_write",return_value=dict(title="AI 제목",summary="충분한 길이의 요약",content="<p>초안</p>",tags="",promo={},review_passed=True,review_note="",image=None)), patch.object(ed,"write_blog",return_value=(42,"AI 제목","test")) as save:
            self.assertEqual(ed.process_next(),"DRAFT_SAVED")
            self.assertTrue(save.call_args.args[0]["ai"])
        request.refresh_from_db()
        self.assertEqual(request.state,"saved")
        self.assertEqual(BusinessWorkItem.objects.get(key=ed.task_key(request)).status,"review")

    def test_preview_no_write(self):
        with patch.object(auto,"candidates",return_value=iter([self.candidate])):
            self.assertEqual(auto.queue_daily(self.now, discover_only=True),"VERIFIED_SOURCE_AVAILABLE")
        self.assertFalse(BusinessEditorialRequest.objects.exists())

    def test_pause_and_budget_no_network(self):
        BusinessJob.objects.filter(key="agent_quality").update(state="paused")
        with patch.object(auto,"candidates") as candidate:
            self.assertEqual(auto.queue_daily(self.now),"ROLES_PAUSED")
            candidate.assert_not_called()
        BusinessJob.objects.filter(key="agent_quality").update(state="active")
        BusinessBudget.objects.create(month=month_start(), cap_krw=30000, reserved_krw=29600)
        with patch.object(auto,"candidates") as candidate:
            self.assertEqual(auto.queue_daily(self.now),"MONTHLY_BUDGET_BLOCKED")
            candidate.assert_not_called()

    def test_source_duplicate_and_next_day_pending(self):
        with patch.object(auto,"candidates",return_value=iter([self.candidate])):
            self.assertEqual(auto.queue_daily(self.now),"AUTO_BLOG_QUEUED")
        with patch.object(auto,"candidates") as source:
            self.assertEqual(auto.queue_daily(self.now+timedelta(days=1)),"PREVIOUS_AUTO_REQUEST_PENDING")
            source.assert_not_called()
        BusinessEditorialRequest.objects.update(state="saved")
        with patch.object(auto,"candidates",return_value=iter([self.candidate])):
            self.assertEqual(auto.queue_daily(self.now+timedelta(days=1)),"SOURCE_ALREADY_USED")
        self.assertEqual(BusinessEditorialRequest.objects.count(),1)

    def test_source_failure_no_draft(self):
        with patch.object(auto,"candidates",side_effect=OSError):
            self.assertEqual(auto.queue_daily(self.now),"SOURCE_UNAVAILABLE")
        self.assertFalse(BusinessEditorialRequest.objects.exists())
