"""절약: 아낀 돈 계산, 고정비, 재무 직원의 장부 점검, 절약 화면."""
import uuid
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import business_autonomy as autonomy
from . import business_savings as savings
from .business_company_models import BusinessBudget, BusinessFinanceRecord
from .business_flow_models import BusinessPolicy
from .business_hq_models import BusinessSaving

DEC19 = date(2026, 12, 19)


def cost(provider, amount, day, currency="KRW", description="영수증"):
    return BusinessFinanceRecord.objects.create(provider=provider, kind="cost", currency=currency, amount=Decimal(str(amount)),
                                                date=day, status="confirmed", reference=uuid.uuid4().hex[:12], description=description)


def done(title="디스크 삭제", monthly=None, one_time=None, started=DEC19):
    return BusinessSaving.objects.create(key="t:" + uuid.uuid4().hex, title=title, monthly_krw=monthly, one_time_krw=one_time,
                                         state="done", started_on=started)


class AccrualTests(TestCase):
    def test_monthly_saving_builds_up_day_by_day(self):
        s = done(monthly=31000)
        self.assertEqual(savings.accrued(s, date(2026, 12, 1), DEC19), 1000)
        self.assertEqual(savings.accrued(s, date(2026, 12, 1), date(2026, 12, 31)), 13000)
        self.assertEqual(savings.accrued(s, date(2027, 1, 1), date(2027, 1, 31)), 31000)
        self.assertEqual(savings.accrued(s, date(2026, 11, 1), date(2026, 11, 30)), 0)

    def test_one_time_saving_counts_once_and_candidates_count_nothing(self):
        s = done(one_time=21670)
        self.assertEqual(savings.accrued(s, date(2026, 12, 1), DEC19), 21670)
        self.assertEqual(savings.accrued(s, date(2027, 1, 1), date(2027, 1, 31)), 0)
        s.state = "candidate"
        self.assertEqual(savings.accrued(s, date(2026, 12, 1), DEC19), 0)

    def test_summary(self):
        done(monthly=31000)
        done(monthly=1000, started=date(2026, 12, 1))
        BusinessSaving.objects.create(key="c", title="약정 할인", monthly_krw=30000)
        result = savings.summary(DEC19)
        self.assertEqual(result["month_krw"], 1000 + round(1000 * 19 / 31))
        self.assertEqual(result["monthly_krw"], 32000)
        self.assertEqual(result["yearly_krw"], 384000)
        self.assertEqual(result["candidate_monthly_krw"], 30000)


class FixedCostTests(TestCase):
    def setUp(self):
        cost("googlecloud", 68195, date(2026, 12, 1), description="Google Cloud 확인 결제")
        cost("domain", 21670, date(2026, 12, 9), description="abchickendblog.com 도메인 신규 등록 1년")
        cost("claude", "100.73", date(2026, 12, 12), "USD", "Claude Max 결제 영수증")
        cost("chatgpt", 29000, date(2026, 9, 22), description="ChatGPT Plus")

    def test_monthly_equivalents_and_next_charge(self):
        BusinessPolicy.objects.update_or_create(pk=1, defaults={"usd_krw_rate": Decimal("1345.05")})
        fixed = savings.fixed_costs(DEC19)
        rows = {r["provider"]: r for r in fixed["rows"]}
        self.assertEqual((rows["domain"]["cycle"], rows["domain"]["monthly_krw"]), ("연", 1806))
        self.assertEqual(rows["domain"]["next_on"], date(2027, 12, 9))
        self.assertEqual(rows["claude"]["monthly_krw"], 135487)
        self.assertEqual(rows["googlecloud"]["next_on"], date(2027, 1, 1))
        self.assertTrue(rows["chatgpt"]["stale"])   # 석 달 가까이 결제가 없으면 합계에서 뺀다
        self.assertEqual(fixed["monthly_total_krw"], 68195 + 1806 + 135487)
        self.assertFalse(fixed["unconverted"])

    def test_dollars_wait_for_a_rate(self):
        fixed = savings.fixed_costs(DEC19)
        self.assertTrue(fixed["unconverted"])
        self.assertIsNone({r["provider"]: r for r in fixed["rows"]}["claude"]["monthly_krw"])


class ScanTests(TestCase):
    def test_finds_double_charges_price_rises_and_renewals_but_not_upgrades(self):
        cost("claude", 22, date(2026, 11, 25), "USD", "Claude Pro 결제 영수증")
        cost("claude", "100.73", date(2026, 12, 12), "USD", "Claude Max 결제 영수증 (업그레이드 일할 계산 포함)")
        cost("chatgpt", 29000, date(2026, 12, 2))
        cost("chatgpt", 29000, date(2026, 12, 15))
        cost("googlecloud", 60000, date(2026, 11, 1))
        cost("googlecloud", 68195, date(2026, 12, 1))
        cost("domain", 21670, date(2025, 12, 30), description="도메인 1년 갱신")
        self.assertEqual(savings.scan(DEC19), 3)
        found = {s.key.split(":")[0]: s for s in BusinessSaving.objects.all()}
        self.assertEqual(set(found), {"dup", "rise", "renew"})
        self.assertEqual(found["dup"].monthly_krw, 29000)
        self.assertIn("12월에 2번 결제", found["dup"].title)
        self.assertEqual(found["rise"].monthly_krw, 8195)
        self.assertIn("13%", found["rise"].title)
        self.assertEqual((found["renew"].one_time_krw, found["renew"].state, found["renew"].source), (21670, "candidate", "ai"))
        self.assertFalse(BusinessSaving.objects.filter(key__contains="claude").exists())

    def test_rescans_do_not_duplicate_or_revive_dismissed_candidates(self):
        cost("chatgpt", 29000, date(2026, 12, 2))
        cost("chatgpt", 29000, date(2026, 12, 15))
        self.assertEqual(savings.scan(DEC19), 1)
        savings.decide(BusinessSaving.objects.get(), "dismiss")
        self.assertEqual(savings.scan(DEC19), 0)
        self.assertEqual(BusinessSaving.objects.get().state, "dismissed")

    def test_ai_spend_over_80_percent_is_a_candidate(self):
        BusinessBudget.objects.create(month=timezone.localdate().replace(day=1), cap_krw=30000, reserved_krw=25000)
        self.assertEqual(savings.scan(DEC19), 1)
        self.assertEqual(BusinessSaving.objects.get().category, "ai")

    def test_finance_employee_runs_the_scan(self):
        result = autonomy.finance_duties()
        self.assertIn("saving_candidates", result)
        self.assertEqual(result["hq_errors"], [])


class DecisionTests(TestCase):
    def test_done_starts_today_and_reopen_clears_it(self):
        s = BusinessSaving.objects.create(key="k", title="구독 해지", monthly_krw=29000)
        savings.decide(s, "done")
        self.assertEqual((s.state, s.started_on), ("done", timezone.localdate()))
        savings.decide(s, "confirm")
        self.assertTrue(s.confirmed)
        savings.decide(s, "reopen")
        self.assertEqual((s.state, s.started_on), ("candidate", None))
        with self.assertRaises(ValueError):
            savings.decide(s, "delete")

    def test_add_requires_a_title(self):
        with self.assertRaises(ValueError):
            savings.add(title=" ", category="cloud")
        s = savings.add(title="안 쓰는 디스크 삭제", category="cloud", monthly_krw=1080, done=True)
        self.assertEqual((s.state, s.source, s.started_on), ("done", "owner", timezone.localdate()))


class SavingsPageTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_superuser("sv-owner", password="x")

    def test_owner_only(self):
        self.assertEqual(self.client.get(reverse("business_hq_savings")).status_code, 302)
        staff = get_user_model().objects.create_user("sv-staff", password="x", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("business_hq_savings")).status_code, 302)
        self.assertEqual(self.client.post(reverse("business_hq_savings_action"), {"action": "scan"}).status_code, 302)
        self.assertFalse(BusinessSaving.objects.exists())

    def test_record_decide_and_see_it_everywhere(self):
        self.client.force_login(self.owner)
        url = reverse("business_hq_savings_action")
        self.client.post(url, {"action": "add", "title": "자동매매 서버 안 쓰는 디스크 삭제", "category": "cloud",
                               "monthly": "1,080", "state": "done"})
        self.client.post(url, {"action": "add", "title": "구글 클라우드 1년 약정", "category": "cloud", "monthly": "30000",
                               "state": "candidate"})
        candidate = BusinessSaving.objects.get(state="candidate")
        page = self.client.get(reverse("business_hq_savings"))
        self.assertContains(page, "절약 후보 1건")
        self.assertContains(page, "매달 줄어든 돈")
        self.assertContains(page, "₩1,080")
        self.client.post(url, {"action": "dismiss", "saving": candidate.pk})
        self.assertEqual(BusinessSaving.objects.get(pk=candidate.pk).state, "dismissed")
        self.assertContains(self.client.get(reverse("business_hq_savings")), "안 하기로 한 것 1건")
        response = self.client.post(url, {"action": "add", "title": "x", "monthly": "-5"}, follow=True)
        self.assertContains(response, "금액은 0 이상")
        self.assertEqual(self.client.post(url, {"action": "nope"}).status_code, 400)
        self.assertContains(self.client.get(reverse("business_hq_revenue")), "번 돈 + 아낀 돈")
        self.assertContains(self.client.get(reverse("business_hq_home")), "아낀 돈")
        self.assertContains(self.client.post(url, {"action": "scan"}, follow=True), "장부를 점검했습니다")
