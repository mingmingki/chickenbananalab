"""Phase 12 regression coverage using synthetic isolated data."""
from unittest.mock import patch
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from . import business_autonomy as autonomy, business_planner as planner, business_pipeline as pipeline
from .business_company_models import BusinessFinanceRecord, BusinessWorkItem
from .business_hq_models import BusinessOpportunity, BusinessProductPlan, BusinessCampaign
from .business_marketing import build_kit
from .models import BusinessJob


class PipelineTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_superuser("pipeline-owner", password="test")
        self.client.force_login(self.owner)
        BusinessJob.objects.filter(key="agent_ceo").update(state="active")

    def candidate(self, key, score, overlap="low"):
        return BusinessOpportunity.objects.create(key=key, title=key, customer="test", problem="test", category="utility",
            total=score, scored_at=timezone.now(), overlap={"level": overlap})

    @patch("core.business_opportunity.overlap", return_value={"level":"low"})
    def test_skip_duplicate_top_and_stale_plan(self, _):
        first = self.candidate("duplicate", 99, "high")
        eligible = self.candidate("eligible", 85)
        other = self.candidate("later", 70)
        self.assertEqual(pipeline.next_candidate(), eligible)
        self.assertEqual(autonomy.app_duties()["plans_created"], 1)
        self.assertEqual(eligible.plans.count(), 1)
        self.assertEqual(first.plans.count(), 0)
        self.assertEqual(pipeline.next_candidate(), other)
        self.assertEqual(autonomy.app_duties()["plans_created"], 0)

    @patch("core.business_opportunity.overlap", return_value={"level":"low"})
    def test_wip_bound_and_halt(self, _):
        for i in range(pipeline.DRAFT_LIMIT):
            planner.create_plan(self.candidate("draft-"+str(i), 50))
        self.candidate("new", 99)
        self.assertIsNone(pipeline.next_candidate())
        autonomy.set_halt(True)
        self.assertEqual(autonomy.app_duties()["plans_created"], 0)
        self.assertEqual(pipeline.reconcile(), 0)

    def test_approval_release_marketing_and_confirmed_revenue(self):
        o = self.candidate("fresh", 80)
        plan = planner.create_plan(o)
        self.assertEqual(pipeline.snapshot(o)["stage"], "approval")
        planner.approve(plan, self.owner)
        o.refresh_from_db()
        self.assertEqual(pipeline.snapshot(o)["stage"], "development")
        self.assertEqual(pipeline.reconcile(), 1)
        self.assertEqual(pipeline.reconcile(), 0)
        self.assertFalse(pipeline.release_ready(plan))
        self.client.post(reverse("business_hq_plan_action", args=[plan.pk]), {"action":"released"})
        plan.refresh_from_db()
        self.assertEqual(plan.state, "approved")
        project = plan.project
        project.stage = "released"
        project.store_url = "https://apps.apple.com/app/id123"
        project.github_repo = "owner/repo"
        project.save()
        for m in plan.spec["milestones"]:
            m["done"] = True
        plan.save()
        self.assertTrue(pipeline.release_ready(plan))
        self.client.post(reverse("business_hq_plan_action", args=[plan.pk]), {"action":"released"})
        plan.refresh_from_db()
        o.refresh_from_db()
        self.assertEqual(plan.state, "released")
        self.assertEqual(pipeline.snapshot(o)["stage"], "marketing")
        kit, _ = build_kit(plan)
        campaign = kit.campaigns.first()
        campaign.state = "posted"
        campaign.save()
        self.assertEqual(pipeline.snapshot(o)["stage"], "revenue")
        record = BusinessFinanceRecord.objects.create(provider="apple", kind="revenue", currency="KRW",
            amount=Decimal("100"), date=timezone.localdate(), status="estimated", reference="synthetic", description="test", project=project)
        self.assertEqual(pipeline.snapshot(o)["stage"], "revenue")
        record.status = "confirmed"
        record.save()
        self.assertEqual(pipeline.snapshot(o)["stage"], "verified")
        self.assertEqual(pipeline.reconcile(), 1)
        self.assertEqual(BusinessWorkItem.objects.filter(key=f"hq:pipeline:{o.pk}").count(), 1)

    def test_one_shot_does_not_resume_worker(self):
        self.candidate("ready", 80)
        job = BusinessJob.objects.get(key="agent_app")
        self.assertEqual(job.state, "paused")
        url = reverse("business_hq_pipeline_action")
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"action":"draft_once"}).status_code, 302)
        job.refresh_from_db()
        self.assertFalse(job.run_requested)
        self.assertEqual(BusinessProductPlan.objects.filter(state="draft").count(), 1)
        self.assertEqual(job.state, "paused")
        secure = Client(enforce_csrf_checks=True)
        secure.force_login(self.owner)
        self.assertEqual(secure.post(url, {"action":"draft_once"}).status_code, 403)
        self.assertContains(self.client.get(reverse("business_hq_pipeline")), "사업 프로세스")
        self.client.logout()
        self.assertEqual(self.client.get(reverse("business_hq_pipeline")).status_code, 302)
