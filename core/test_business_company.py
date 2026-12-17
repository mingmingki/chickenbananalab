from decimal import Decimal
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from .business_company import reserve_ai, finance, app, distribution, item, dashboard
from .business_company_models import BusinessBudget, BusinessAIReservation, BusinessFinanceRecord, BusinessWorkItem
from .models import BusinessJob, Post
from .management.commands.run_business_content_agent import trusted, render_draft

class CompanyTests(TestCase):
    def test_budget_hard_reservation_and_idempotency(self):
        self.assertTrue(reserve_ai("one",29000))
        self.assertFalse(reserve_ai("one",500))
        self.assertFalse(reserve_ai("two",1001))
        self.assertTrue(reserve_ai("two",1000))
        self.assertEqual(BusinessBudget.objects.get().reserved_krw,30000)
        self.assertEqual(BusinessAIReservation.objects.count(),2)

    def test_jobs_durable_and_idempotent(self):
        self.assertEqual(BusinessJob.objects.filter(key__startswith="agent_").count(),9)
        first=app()["work_created"]
        self.assertGreater(first,0)
        self.assertEqual(app()["work_created"],0)
        finance()
        self.assertEqual(finance()["work_created"],0)

    def test_external_approval_never_publishes(self):
        post=Post.objects.create(title="published test",category="tech_ai_development",content="test",is_published=True)
        distribution()
        work=BusinessWorkItem.objects.get(key=f"naver:{post.pk}")
        self.assertEqual(work.status,"review")
        url=reverse("business_work_action",args=[work.pk])
        self.assertEqual(self.client.post(url,{"action":"approve"}).status_code,302)
        self.client.force_login(get_user_model().objects.create_user("staff-co",is_staff=True))
        self.assertEqual(self.client.post(url,{"action":"approve"}).status_code,302)
        work.refresh_from_db()
        self.assertEqual(work.status,"ready")
        self.assertEqual(Post.objects.count(),1)

    def test_ledger_currency_and_unknown(self):
        BusinessFinanceRecord.objects.create(provider="claude",kind="cost",currency="USD",amount=Decimal("5"),date=timezone.localdate(),status="confirmed",reference="one",description="test")
        d=dashboard(list(BusinessJob.objects.all()))["finance_totals"]
        self.assertIsNone(d[0]["cost"])
        self.assertEqual(d[1]["cost"],Decimal("5"))
        self.assertIsNone(d[1]["net"])

    def test_source_trust_and_evidence(self):
        self.assertTrue(trusted("https://developer.apple.com/news/item"))
        for url in ["http://developer.apple.com/news/item","https://developer.apple.com.evil.test/news/item","https://developer.apple.com/news/item?x=1"]:
            self.assertFalse(trusted(url))
        with self.assertRaises(ValueError):
            render_draft({"title":"x","summary":"y","paragraphs":[]},"source","https://developer.apple.com/news/item")

    def test_unmatched_evidence_keeps_only_unverified_draft(self):
        data={"title":"A sufficiently long news title","summary":"A sufficiently descriptive summary of the release.", "paragraphs":[{"heading":"Heading", "text":"This is an adequate paragraph for a private draft, but not verified.", "evidence":"Missing source evidence here."}]*3}
        title,summary,content,evidence_ok=render_draft(data,"Actual official evidence from the feed.","https://developer.apple.com/news/item")
        self.assertFalse(evidence_ok)
        self.assertIn("Apple Developer",content)
