import json
from datetime import timedelta
from email.utils import format_datetime
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from .business_company_models import BusinessWorkItem, BusinessAIReservation
from .business_digital import propose, demand_snapshot, prepare_products, build_product, verified_artifact
from .business_market import COUNTRIES, chart_url, parse_chart, scan, scheduled_scan, latest_charts, opportunity_signals
from .models import BusinessJob

class MarketTest(TestCase):
    def fixture(self,country="us",chart="top-free",now=None):
        now=now or timezone.now()
        return json.dumps({"feed":{"country":country,"id":chart_url(country,chart),
          "updated":format_datetime(now),"results":[
              {"id":"1234567","name":"<script>test</script>","genres":[{"name":"Education"}],"url":"https://untrusted.example"},
              {"id":"1234568","name":"Other","genres":[]}]}}).encode()
    def test_parse_source_date_and_rank(self):
        now=timezone.now()
        out=parse_chart(self.fixture(now=now),"us","top-free",now)
        self.assertEqual(out["rows"][0]["rank"],1)
        self.assertEqual(out["rows"][0]["genres"],["교육"])
        self.assertEqual(out["rows"][0]["url"],"https://apps.apple.com/us/app/id1234567")
        self.assertEqual(out["rows"][1]["genres"],[])
        for bad in (self.fixture(now=now-timedelta(days=3)),self.fixture(country="jp",now=now),b"{}"):
            with self.assertRaises((ValueError,KeyError)):
                parse_chart(bad,"us","top-free",now)
        with self.assertRaises(ValueError):
            chart_url("https://example.org","top-paid")
    def test_chart_dedup_and_failure(self):
        now=timezone.now()
        def source(country,chart):
            if chart=="top-paid":raise OSError("offline")
            return self.fixture(country,chart,now)
        with patch("core.business_market.fetch_chart",side_effect=source) as mocked:
            self.assertEqual(scan("us",now),2)
            self.assertEqual(scan("us",now),0)
            self.assertEqual(mocked.call_count,2)
        self.assertEqual(BusinessWorkItem.objects.get(key__endswith="us:top-free").payload["health"],"ok")
        self.assertEqual(BusinessWorkItem.objects.get(key__endswith="us:top-paid").payload["health"],"unavailable")
        self.assertEqual(BusinessAIReservation.objects.count(),0)
        self.assertIsNone(latest_charts()[1]["charts"][0]["data"])
    def test_scheduled_pause(self):
        with patch("core.business_market.scan") as mocked:
            BusinessJob.objects.filter(key="agent_research").update(state="paused")
            self.assertEqual(scheduled_scan(),0)
            mocked.assert_not_called()
    def test_active_rotation_and_fresh_signal(self):
        now=timezone.now()
        BusinessJob.objects.filter(key="agent_research").update(state="active")
        with patch("core.business_market.fetch_chart",side_effect=lambda c,t:self.fixture(c,t,now)) as source:
            self.assertEqual(scheduled_scan(now),2)
            self.assertEqual(scheduled_scan(now),0)
            country=tuple(COUNTRIES)[timezone.localdate(now).toordinal()%len(COUNTRIES)]
            self.assertEqual([c.args[0] for c in source.call_args_list],[country,country])
        study=next(o for o in opportunity_signals(latest_charts(),now) if o["title"]=="학습 관리")
        self.assertEqual(len(study["evidence"]),2)
        stale=next(o for o in opportunity_signals(latest_charts(),now+timedelta(days=4)) if o["title"]=="학습 관리")
        self.assertEqual(stale["evidence"],[])
        self.assertEqual(BusinessAIReservation.objects.count(),0)
    def test_owner_only_and_no_automation_change(self):
        owner=get_user_model().objects.create_superuser("marketowner","x@example.com","test")
        before=list(BusinessJob.objects.values_list("key","state","run_requested"))
        page=reverse("business_market");action=reverse("business_market_refresh")
        self.assertEqual(self.client.get(page).status_code,302)
        self.assertEqual(self.client.post(action,{"country":"us"}).status_code,302)
        self.client.force_login(owner)
        self.assertContains(self.client.get(page),"아직 조사하지 않음")
        self.assertEqual(self.client.post(action,{"country":"invalid"}).status_code,400)
        with patch("core.business_market.fetch_chart",side_effect=lambda c,t:self.fixture(c,t)):
            self.assertRedirects(self.client.post(action,{"country":"us"}),page)
        response=self.client.get(page)
        self.assertContains(response,"&lt;script&gt;test&lt;/script&gt;")
        self.assertNotContains(response,"<script>test</script>")
        self.assertContains(response,"카테고리 미제공")
        self.assertContains(response,"미국 · 무료 인기 · 1개")
        self.assertContains(response,"학습 관리")
        self.assertEqual(list(BusinessJob.objects.values_list("key","state","run_requested")),before)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(owner)
        self.assertEqual(csrf.post(action,{"country":"us"}).status_code,403)
    def test_general_products_no_fabricated_demand(self):
        keys=["household-budget","study-tracker","seller-inventory"]
        for key in keys:
            self.assertIsNone(demand_snapshot(key)["total"])
            self.assertEqual(propose(key,require_signal=True),(None,False))
        self.assertEqual(prepare_products(),0)
        for key in keys:
            p,new=propose(key)
            self.assertTrue(new);self.assertTrue(build_product(p.pk));p.refresh_from_db()
            self.assertTrue(verified_artifact(p));self.assertEqual(p.state,"review")

    def test_market_proposal_preserves_source_not_demand(self):
        from .business_market import market_product_proposal,prepare_market_product
        from .business_digital_models import BusinessDigitalProduct
        self.assertEqual(market_product_proposal("study-tracker"),(None,False))
        now=timezone.now()
        with patch("core.business_market.fetch_chart",side_effect=lambda c,t:self.fixture(c,t,now)):
            scan("us",now)
        BusinessJob.objects.filter(key="agent_ceo").update(state="paused")
        self.assertEqual(prepare_market_product(),0)
        BusinessJob.objects.filter(key="agent_ceo").update(state="active")
        self.assertEqual(prepare_market_product(),1)
        self.assertEqual(prepare_market_product(),0)
        p=BusinessDigitalProduct.objects.get(key="study-tracker")
        self.assertEqual(p.state,"draft")
        self.assertIsNone(p.demand["total"])
        self.assertEqual(p.demand["market_reference"]["evidence"][0]["source"],chart_url("us","top-free"))
        self.assertEqual(market_product_proposal("study-tracker")[1],False)
        self.assertEqual(market_product_proposal("household-budget"),(None,False))
