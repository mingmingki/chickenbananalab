import gzip
from datetime import date
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase, SimpleTestCase, Client
from django.urls import reverse
from django.utils import timezone
from . import business_app_intel as intel, business_dev_execution as dev
from .business_app_intel_models import BusinessAppSource, BusinessAppDaily, BusinessDevExecution
from .business_connection_models import BusinessDataConnection
from .business_flow_models import BusinessProject, BusinessPolicy
from .business_data import DataError

class AppParsers(SimpleTestCase):
    def test_apple_parent_refunds_and_free_downloads(self):
        day=date(2026,12,19)
        head="SKU\tTitle\tProduct Type Identifier\tParent Identifier\tApple Identifier\tUnits\tDeveloper Proceeds\tCurrency of Proceeds\tBegin Date\tEnd Date"
        tail="\t12/19/2026\t12/19/2026"
        content="\n".join([head,"test.sku\tApp\t1F\t\t1234567890\t3\t0\t"+tail,"iap.sku\tPro\tIA1\ttest.sku\t1234567891\t2\t5\tUSD"+tail,"iap.sku\tPro\tIA1\ttest.sku\t1234567891\t-1\t5\tUSD"+tail])
        rows=intel.apple_app_rows(gzip.compress(content.encode()),"123",day)
        self.assertEqual(sum(r["downloads"] for r in rows),3)
        self.assertEqual(sum(r["iap_units"] for r in rows),1)
        self.assertEqual(sum(r["proceeds"] for r in rows),5)
        self.assertEqual({r["external_id"] for r in rows},{"test.sku"})
    def test_admob_app_identity(self):
        day=date(2026,12,19)
        d={"year":2026,"month":12,"day":19}
        report=[{"header":{"dateRange":{"startDate":d,"endDate":d},"localizationSettings":{"currencyCode":"USD"}}},{"row":{"dimensionValues":{"DATE":{"value":"20261219"},"APP":{"value":"ca-app-pub-1234567890123456~12345","displayLabel":"App"}},"metricValues":{"ESTIMATED_EARNINGS":{"microsValue":"150000"},"AD_REQUESTS":{"integerValue":"5"},"MATCHED_REQUESTS":{"integerValue":"3"},"IMPRESSIONS":{"integerValue":"2"}}}},{"footer":{"matchingRowCount":"1"}}]
        rows=intel.admob_app_rows(report,"accounts/pub-1234567890123456",day,day)
        self.assertEqual(rows[0]["requests"],5)
        with self.assertRaises(DataError):intel.admob_app_rows(report,"accounts/pub-9999999999999999",day,day)

class AppIntelTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser(username="owner",email="owner@example.com",password="a-long-test-pass")
        self.project=BusinessProject.objects.create(name="App",github_repo="owner/app")
        self.source=BusinessAppSource.objects.create(provider="apple",external_id="abc",apple_id="1234567890",observed_at=timezone.now(),catalog_at=timezone.now(),versions=[{"state":"WAITING_FOR_REVIEW","version":"1.0"}],project=self.project)
    def test_release_requires_verified_status(self):
        self.assertFalse(intel.apply_release(self.source))
        self.source.versions=[{"state":"READY_FOR_DISTRIBUTION","version":"1.0"}];self.source.save()
        self.assertTrue(intel.apply_release(self.source))
        self.project.refresh_from_db();self.assertEqual(self.project.stage,"released")
    def test_revision_guard(self):
        c=BusinessDataConnection.objects.create(provider="apple",sealed="fake",state="connected")
        BusinessDataConnection.objects.filter(pk=c.pk).update(sealed="",state="disconnected")
        self.assertFalse(intel.persist_daily(c,[timezone.localdate()],[]))
    def test_owner_enforcement_and_board(self):
        path=reverse("business_hq_apps")
        self.assertEqual(self.client.get(path).status_code,302)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(path).status_code,200)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post(reverse("business_hq_apps_action"),{"action":"link","source":self.source.pk,"project":""}).status_code,403)
    def test_ticket_verification_and_acceptance(self):
        t=BusinessDevExecution.objects.create(key="test",project=self.project,repo="owner/app",title="App",prompt="test")
        self.assertTrue(dev.handoff(t,"codex"))
        self.assertFalse(dev.record(t,"1","bad",1,0))
        self.assertTrue(dev.record(t,"1","a"*40,3,0))
        self.assertFalse(dev.accept(t))
        with patch.object(dev.planner,"_github",return_value={"head":{"sha":"a"*40},"base":{"repo":{"full_name":"owner/app"}},"state":"open"}):
            self.assertTrue(dev.verify(t))
        t.refresh_from_db()
        self.assertTrue(dev.accept(t))
    def test_no_approved_plan_no_ticket(self):
        self.assertEqual(dev.reconcile(),0)
        self.assertEqual(BusinessDevExecution.objects.count(),0)

    def test_marketing_only_verified_release(self):
        self.assertEqual(intel.marketing_drafts(),[])
        self.source.name="App";self.source.versions=[{"state":"READY_FOR_DISTRIBUTION","version":"1.0"}];self.source.save()
        drafts=intel.marketing_drafts()
        self.assertEqual(len(drafts),1)
        self.assertIn("https://apps.apple.com/app/id1234567890",drafts[0]["en"])
        self.assertTrue(drafts[0]["missing_facts"])
