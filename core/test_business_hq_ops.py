"""10~11차: 수익 최적화, AI 자율 운영(예산 강제 한도·긴급 중지·CEO 배정·복구), AI 본부 화면."""
import json
import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from . import business_autonomy as autonomy
from . import business_jobs
from . import business_opportunity as opp
from . import business_revenue as revenue
from .business_company import HANDLERS, HARD_CAP_KRW, current_budget, reserve_ai
from .business_company_models import BusinessBudget, BusinessFinanceRecord, BusinessWorkItem
from .business_flow import set_policy
from .business_flow_models import BusinessPolicy, BusinessProject
from .business_hq_models import BusinessDecision, BusinessOpportunity, BusinessProductPlan, BusinessUnitSetting
from .models import BusinessJob, BusinessJobRun, TradeRevenueSnapshot

TODAY = timezone.localdate()


def ledger(provider, kind, amount, currency="KRW", status="confirmed", **extra):
    return BusinessFinanceRecord.objects.create(provider=provider, kind=kind, currency=currency, amount=Decimal(amount),
                                                date=TODAY, status=status, reference=uuid.uuid4().hex[:12], description="t", **extra)


class BudgetAndHaltTests(TestCase):
    def test_hard_cap_holds_even_if_budget_row_allows_more(self):
        BusinessBudget.objects.create(month=TODAY.replace(day=1), cap_krw=100000, reserved_krw=0)
        self.assertTrue(reserve_ai("a", 29000))
        self.assertFalse(reserve_ai("b", 1001))
        self.assertTrue(reserve_ai("c", 1000))
        self.assertFalse(reserve_ai("d", 1))
        self.assertEqual(current_budget().reserved_krw, HARD_CAP_KRW)
        self.assertFalse(reserve_ai("e", 30001))

    def test_policy_cap_is_clamped_and_form_rejects_more(self):
        policy = set_policy(auto_draft=False, auto_publish=False, monthly_cap_krw=90000, app_rules="")
        self.assertEqual(policy.monthly_cap_krw, HARD_CAP_KRW)
        owner = get_user_model().objects.create_superuser("cap-owner", password="x")
        self.client.force_login(owner)
        self.client.post(reverse("business_policy"), {"monthly_cap_krw": 50000})
        self.assertEqual(BusinessPolicy.current().monthly_cap_krw, HARD_CAP_KRW)

    def test_global_halt_blocks_scheduler_requests_and_ai_reservations(self):
        job = BusinessJob.objects.get(key="agent_finance")
        business_jobs.set_paused(job.pk, False)
        autonomy.set_halt(True)
        self.assertEqual(business_jobs.tick(), 0)
        self.assertEqual(business_jobs.request_run(job.pk), "HALTED")
        self.assertFalse(reserve_ai("halted", 100))
        self.assertFalse(BusinessJobRun.objects.exists())
        autonomy.set_halt(False)
        self.assertEqual(business_jobs.tick(), 1)
        self.assertEqual(BusinessJobRun.objects.get().status, "succeeded")


class RevenueTests(TestCase):
    def test_units_use_confirmed_ledger_and_keep_currencies_apart(self):
        ledger("adsense", "revenue", "12000")
        ledger("adfit", "revenue", "3000")
        ledger("coupang", "revenue", "5000", status="estimated")
        ledger("admob", "revenue", "10", currency="USD")
        ledger("openai", "cost", "9000")
        ledger("apple", "revenue", "4000", unit="digital")
        data = revenue.report()
        units = {u["unit"]: u for u in data["units"]}
        self.assertEqual(units["web_ads"]["revenue_krw"], Decimal("15000"))
        self.assertIsNone(units["affiliate"]["revenue_krw"])
        self.assertEqual(units["digital"]["revenue_krw"], Decimal("4000"))
        self.assertIsNone(units["apps"]["revenue_krw"])
        self.assertTrue(data["totals"]["usd_unconverted"])
        tips = {(t["unit"], t["title"]) for t in data["suggestions"]}
        self.assertIn(("apps", "달러 기록 환산 전"), tips)
        self.assertNotIn(("apps", "수익이 가장 낮은 사업"), tips)
        self.assertEqual(data["totals"]["business_net_krw"], Decimal("10000"))
        self.assertEqual(units["web_ads"]["common_share"], Decimal("9000") * Decimal("15000") / Decimal("19000"))
        revenue.set_rate(Decimal("1400"))
        data = revenue.report()
        self.assertEqual({u["unit"]: u for u in data["units"]}["apps"]["revenue_krw"], Decimal("14000"))
        with self.assertRaises(ValueError):
            revenue.set_rate(Decimal("5"))

    def test_trade_realized_pnl_is_separate_and_only_converted_with_rate(self):
        stats = {"net_pnl": "-12.5", "gross_pnl": "-10", "fee": "2.5", "realized_event_count": 3}
        TradeRevenueSnapshot.objects.create(observed_at=timezone.now(), payload={"periods": {"month": stats}}, digest="d")
        data = revenue.report()
        trade = {u["unit"]: u for u in data["units"]}["trade"]
        self.assertEqual(trade["trade_usdt"], Decimal("-12.5"))
        self.assertIsNone(trade["net_krw"])
        self.assertIsNone(data["totals"]["all_net_krw"])
        self.assertTrue(any(t["unit"] == "trade" and "전략" in t["detail"] for t in data["suggestions"]))
        revenue.set_rate(Decimal("1000"))
        self.assertEqual(revenue.report()["totals"]["trade_krw"], Decimal("-12500"))

    def test_break_even_from_owner_inputs_and_default_app_fee(self):
        revenue.save_setting("apps", monthly_fixed_krw=85000, unit_price_krw=10000, fee_pct=None, note="")
        ledger("apple", "revenue", "17000")
        units = {u["unit"]: u for u in revenue.report()["units"]}
        b = units["apps"]["break_even"]
        self.assertEqual((b["needed"], b["progress"]), (10, 20))
        self.assertIn("15", b["needed_label"])
        self.assertEqual(units["affiliate"]["break_even"]["basis"], "고정비 미확인")
        with self.assertRaises(Exception):
            revenue.save_setting("apps", monthly_fixed_krw=1, unit_price_krw=1, fee_pct=Decimal("95"), note="")

    def test_suggestions_point_at_missing_data_and_lowest_business(self):
        ledger("adsense", "revenue", "1000")
        ledger("googlecloud", "cost", "500", unit="web_ads")
        ledger("coupang", "revenue", "9000")
        BusinessProject.objects.create(name="Released", stage="released")
        tips = revenue.report()["suggestions"]
        titles = [t["title"] for t in tips]
        self.assertEqual(tips[0]["unit"], "web_ads")
        self.assertIn("출시 앱 1개 매출 미확인", titles)
        self.assertIn("수익 자료 미연결", titles)


class AutonomyTests(TestCase):
    def setUp(self):
        opp.score_all()

    def test_ceo_assigns_without_duplicates_and_records_decision(self):
        first = autonomy.decide()
        open_count = BusinessWorkItem.objects.filter(kind="hq").exclude(status="done").count()
        self.assertTrue(first.priorities)
        self.assertTrue(any(a["role"] == "agent_app" for a in first.assignments))
        second = autonomy.decide()
        self.assertEqual(second.assignments, [])
        self.assertEqual(BusinessWorkItem.objects.filter(kind="hq").exclude(status="done").count(), open_count)
        self.assertEqual(BusinessDecision.objects.count(), 1)
        self.assertIn("runs", second.report)

    def test_ceo_handler_includes_new_duties(self):
        result = HANDLERS["agent_ceo"]()
        self.assertGreater(result["priorities"], 0)
        self.assertNotIn("hq_errors", result)

    def test_app_duty_creates_at_most_one_plan_per_day_only_when_ceo_active(self):
        autonomy.decide()
        self.assertEqual(autonomy.app_duties()["plans_created"], 0)
        BusinessJob.objects.filter(key="agent_ceo").update(state="active")
        self.assertEqual(autonomy.app_duties()["plans_created"], 1)
        self.assertEqual(autonomy.app_duties()["plans_created"], 0)
        plan = BusinessProductPlan.objects.get()
        self.assertEqual((plan.created_by, plan.state), ("agent_app", "draft"))
        top = next(p for p in autonomy.priorities(20) if p["key"] == plan.opportunity.key)
        self.assertEqual((top["action"], top["role"]), ("사장님 개발 승인 대기", "agent_ceo"))

    def test_failures_become_recovery_tasks_and_stuck_runs_can_be_cleared(self):
        job = BusinessJob.objects.get(key="agent_trade")
        now = timezone.now()
        BusinessJobRun.objects.create(job=job, status="failed", trigger="schedule", started_at=now - timedelta(minutes=5),
                                      finished_at=now, error_code="HANDLER_ERROR")
        token = uuid.uuid4()
        stuck = BusinessJobRun.objects.create(job=BusinessJob.objects.get(key="agent_app"), token=token, status="running",
                                              trigger="schedule", started_at=now - timedelta(minutes=30))
        BusinessJob.objects.filter(key="agent_app").update(claim_token=token, claimed_at=now - timedelta(minutes=30), state="active")
        autonomy.decide()
        self.assertTrue(BusinessWorkItem.objects.filter(key="hq:agent_ceo:failed:agent_trade", status="blocked").exists())
        self.assertFalse(autonomy.recover_run(stuck.pk))
        later = now + timedelta(minutes=45)
        self.assertEqual(len(autonomy.stuck_runs(later)), 1)
        self.assertTrue(autonomy.recover_run(stuck.pk, now=later))
        stuck.refresh_from_db()
        app_job = BusinessJob.objects.get(key="agent_app")
        self.assertEqual((stuck.status, stuck.error_code, app_job.state, app_job.claim_token), ("failed", "WORKER_INTERRUPTED", "paused", None))

    def test_sub_duty_failure_is_reported_not_hidden(self):
        BusinessJob.objects.filter(key="agent_research").update(state="active")
        with patch("core.business_research.scheduled_scan", side_effect=RuntimeError("boom")), \
                patch("core.business_market.scheduled_scan", return_value=0), \
                patch("core.business_app_growth.refresh_competitors", return_value="ok"), \
                self.assertLogs("core.business_autonomy", level="ERROR"):
            result = autonomy.online_duties()
        self.assertEqual(result["hq_errors"], ["global_scan"])
        self.assertGreater(result["opportunities_scored"], 0)

    def test_scheduler_handlers_never_touch_the_network(self):
        # 예약 실행기는 인터넷이 막혀 있다(PrivateNetwork). 조회는 별도 서비스에서만.
        BusinessJob.objects.filter(key__in=["agent_research", "agent_app", "agent_ceo"]).update(state="active")
        with patch("core.business_research.scheduled_scan") as scan, patch("core.business_market.scheduled_scan") as charts, \
                patch("core.business_planner.process_ai_reviews") as review, patch("core.business_planner.sync_github") as github:
            HANDLERS["agent_research"]()
            HANDLERS["agent_app"]()
        for mock in (scan, charts, review, github):
            mock.assert_not_called()

    def test_online_duties_follow_employee_switches_and_halt(self):
        BusinessProject.objects.create(name="Repo", github_repo="octo/app")
        with patch("core.business_research.scheduled_scan", return_value={"research_requests": 4}) as scan, \
                patch("core.business_market.scheduled_scan", return_value=2) as charts, \
                patch("core.business_app_growth.refresh_competitors", return_value="ok") as competitors, \
                patch("core.business_planner.process_ai_reviews", return_value=1) as review, \
                patch("core.business_planner.sync_github") as github:
            self.assertEqual(autonomy.online_duties(), {"hq_errors": []})
            BusinessJob.objects.filter(key="agent_research").update(state="active")
            result = autonomy.online_duties()
            self.assertEqual((result["research_requests"], result["market_chart_attempts"]), (4, 2))
            self.assertNotIn("github_checked", result)
            review.assert_not_called()
            BusinessJob.objects.filter(key="agent_app").update(state="active")
            result = autonomy.online_duties()
            self.assertEqual((result["ai_reviews"], result["github_checked"]), (1, 1))
            autonomy.set_halt(True)
            calls = scan.call_count
            self.assertEqual(autonomy.online_duties(), {"halted": True})
            self.assertEqual(scan.call_count, calls)
        self.assertEqual(charts.call_count, 2)
        self.assertEqual(competitors.call_count, 2)
        github.assert_called_once()

    def test_online_duties_command_prints_json(self):
        from io import StringIO
        from django.core.management import call_command
        out = StringIO()
        call_command("run_business_online_duties", stdout=out)
        self.assertEqual(json.loads(out.getvalue()), {"hq_errors": []})


class HQViewTests(TestCase):
    PAGES = ["business_hq_home", "business_hq_research", "business_hq_products", "business_hq_marketing",
             "business_hq_revenue", "business_hq_ops"]

    def setUp(self):
        self.owner = get_user_model().objects.create_superuser("hq-owner", password="x")

    def test_pages_are_owner_only(self):
        for name in self.PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 302)
        staff = get_user_model().objects.create_user("hq-staff", password="x", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("business_hq_home")).status_code, 302)
        self.client.force_login(self.owner)
        for name in self.PAGES:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200, name)
            self.assertContains(response, "AI 비즈니스센터")

    def test_full_flow_through_screens(self):
        self.client.force_login(self.owner)
        self.client.get(reverse("business_hq_research"))
        o = BusinessOpportunity.objects.get(key="flashcards-study")
        self.assertEqual(self.client.get(reverse("business_hq_opportunity", args=[o.pk])).status_code, 200)
        response = self.client.post(reverse("business_hq_opportunity_action", args=[o.pk]), {"action": "plan"})
        plan = BusinessProductPlan.objects.get()
        self.assertRedirects(response, reverse("business_hq_plan", args=[plan.pk]))
        page = self.client.get(reverse("business_hq_plan", args=[plan.pk]))
        self.assertContains(page, "Codex 개발 지시문")
        self.client.post(reverse("business_hq_plan_action", args=[plan.pk]), {"action": "kit"})
        self.assertFalse(hasattr(BusinessProductPlan.objects.get(), "marketing_kit"))
        self.client.post(reverse("business_hq_plan_action", args=[plan.pk]), {"action": "approve"})
        self.client.post(reverse("business_hq_plan_action", args=[plan.pk]), {"action": "kit"})
        plan.refresh_from_db()
        campaign = plan.marketing_kit.campaigns.first()
        self.client.post(reverse("business_hq_campaign_action", args=[campaign.pk]), {"action": "approve", "body": "수정한 문구"})
        campaign.refresh_from_db()
        self.assertEqual((campaign.state, campaign.body), ("approved", "수정한 문구"))
        self.assertContains(self.client.get(reverse("business_hq_marketing") + "?state=approved"), "문구+링크 복사")
        record = ledger("apple", "revenue", "5000")
        self.client.post(reverse("business_hq_revenue_action"), {"action": "assign", "record": record.pk, "unit": "apps", "project": plan.project_id})
        record.refresh_from_db()
        self.assertEqual((record.unit, record.project_id), ("apps", plan.project_id))
        self.client.post(reverse("business_hq_revenue_action"), {"action": "setting", "unit": "apps", "fixed": "50,000", "price": "6600", "fee_pct": "15"})
        self.assertEqual(BusinessUnitSetting.objects.get(unit="apps").monthly_fixed_krw, 50000)
        self.client.post(reverse("business_hq_ops_action"), {"action": "halt"})
        self.assertTrue(BusinessPolicy.current().halted)
        self.assertContains(self.client.get(reverse("business_hq_home")), "전체 긴급 중지 중")
        self.client.post(reverse("business_hq_ops_action"), {"action": "start_all"})
        self.assertFalse(BusinessJob.objects.filter(key="agent_ceo", state="active").exists())
        self.client.post(reverse("business_hq_ops_action"), {"action": "resume_all"})
        self.client.post(reverse("business_hq_ops_action"), {"action": "decide"})
        self.assertEqual(BusinessDecision.objects.count(), 1)

    def test_post_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(reverse("business_hq_ops_action"), {"action": "halt"}).status_code, 403)
        self.assertFalse(BusinessPolicy.current().halted)

    def test_manual_scan_view_uses_fixed_groups(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(reverse("business_hq_research_scan"), {"group": "https://evil.example"}).status_code, 400)
        with patch("core.business_research.fetch", side_effect=__import__("core.business_research", fromlist=["x"]).ResearchError("NETWORK_UNAVAILABLE")):
            response = self.client.post(reverse("business_hq_research_scan"), {"group": "github"}, follow=True)
        self.assertContains(response, "0건 수집")
