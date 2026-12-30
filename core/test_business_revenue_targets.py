from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from django.test import SimpleTestCase
from core.business_revenue_targets import build_report, pct, SCENARIO

class RevenueTargetsTests(SimpleTestCase):
    def row(self,aid,downloads=None,iap=None,amounts=()):
        s=SimpleNamespace(provider="apple",apple_id=aid,status_error="")
        return {"source":s,"stats":{"downloads":downloads,"iap":iap,
                "last":date(2026,12,28) if downloads is not None else None},
                "amounts":list(amounts),"released":True}
    def report(self,rows):
        catalog=[{"key":"pdf","name":"PDF","store_id":"1"},{"key":"camera","name":"Camera","store_id":"2"}]
        return build_report({"start":date(2026,12,23),"end":date(2026,12,29),"sync":[],"rows":rows},
                            catalog,datetime(2026,12,30,tzinfo=timezone.utc))
    def test_missing_is_not_zero(self):
        r=self.report([])
        self.assertIsNone(r["download_units_observed"])
        self.assertIsNone(r["pro_purchases_verified"])
        self.assertIsNone(r["dau_actual"])
        self.assertEqual(r["apps_with_report_rows"],0)
    def test_partial_and_units_are_not_pro(self):
        r=self.report([self.row("1",4,0)])
        self.assertEqual(r["download_units_observed"],"4")
        self.assertEqual(r["net_iap_units_observed"],"0")
        self.assertIsNone(r["pro_gap_verified"])
        self.assertIsNone(r["app_rows"][1]["download_units"])
        self.assertEqual(r["apps_with_report_rows"],1)
    def test_dedup_ambiguity(self):
        r=self.report([self.row("1",4,0),self.row("1",8,0)])
        self.assertIsNone(r["download_units_observed"])
        self.assertEqual(r["app_rows"][0]["coverage"],"ambiguous_source")
    def test_currency_not_combined(self):
        r=self.report([self.row("1",3,1,[{"currency":"USD","amount":Decimal("1.2")}]),
                       self.row("2",4,2,[{"currency":"KRW","amount":Decimal("5000")}])])
        self.assertEqual(r["proceeds_by_currency"],{"KRW":"5000","USD":"1.2"})
        self.assertEqual(r["promotion_focus"],["camera","pdf"])
    def test_rate_requires_valid_denominator(self):
        self.assertEqual(pct(72,216),"33.3")
        self.assertIsNone(pct(0,0))
        self.assertIsNone(pct(3,2))
    def test_scenario_arithmetic(self):
        self.assertEqual(Decimal(SCENARIO["rpm_usd"])*1000*5*30/1000*1400,SCENARIO["ad_krw_per_month"])
        self.assertEqual(5*30*5000,SCENARIO["pro_krw_per_month"])
