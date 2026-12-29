from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase
from django.utils import timezone
from .business_app_intel_models import BusinessAppSource
from .business_company_models import BusinessWorkItem
from .business_flow_models import BusinessPolicy, BusinessProject
from .business_outreach_coverage import COVERAGE_KEY
from .business_catalog_autonomy import sync_catalog, prepare_intro, verified_markets
from .business_global_sources import verified_store_metadata
from .mobile_apps import MOBILE_APPS
from .models import BusinessJob
from . import post_tools
from types import SimpleNamespace
import json

class CatalogTests(TestCase):
    def setUp(self):
        self.now=timezone.now()
        BusinessPolicy.objects.update_or_create(pk=1,defaults={"halted":False,"auto_draft":True,"auto_publish":True})
        for name in ("agent_app","agent_content","agent_quality"):
            BusinessJob.objects.update_or_create(key=name,defaults={"state":"active"})
        def listing(code):
            return {a["store_id"]:{"state":"listed","url":"https://apps.apple.com/"+code.lower()+"/app/id"+a["store_id"]} for a in MOBILE_APPS}
        self.cover=BusinessWorkItem.objects.create(key=COVERAGE_KEY,role="agent_distribution",kind="outreach_coverage",title="test",payload={
            "countries":{"KR":{"lookup_state":"checked","last_lookup_success":self.now.isoformat(),"apps":listing("KR")},
                "CN":{"lookup_state":"checked","last_lookup_success":self.now.isoformat(),"apps":listing("CN")}}})
    def test_reconciles_public_catalog_and_exact_apple_report(self):
        p=BusinessProject.objects.create(name="CALCULATOR PRO",stage="released",summary="owner summary",facts="owner facts")
        BusinessAppSource.objects.create(provider="apple",external_id="owned-product-sku",apple_id="6846139109",observed_at=self.now,catalog_at=self.now,versions=[{"state":"READY_FOR_DISTRIBUTION"}])
        ad=BusinessAppSource.objects.create(provider="admob",external_id="6846139109",apple_id="6846139109",observed_at=self.now)
        result=sync_catalog(self.now)
        self.assertEqual(result["linked"],len(MOBILE_APPS))
        self.assertEqual(result["apple_reports"],1)
        p.refresh_from_db();ad.refresh_from_db()
        self.assertEqual(p.summary,"owner summary");self.assertEqual(p.facts,"owner facts")
        self.assertIsNone(ad.project_id)
        self.assertEqual(BusinessProject.objects.filter(stage="released").count(),len(MOBILE_APPS))
        self.assertEqual(sync_catalog(self.now)["changed"],0)
        self.assertEqual(BusinessWorkItem.objects.filter(kind="app_catalog",status="done").count(),len(MOBILE_APPS))
    def test_every_app_is_known_to_the_catalog_and_the_store_lookup(self):
        from .business_catalog_autonomy import PROJECT_NAMES
        from .business_outreach_coverage import APPS
        self.assertEqual(set(PROJECT_NAMES),{a["key"] for a in MOBILE_APPS})
        self.assertEqual(set(APPS),{a["store_id"] for a in MOBILE_APPS})
    def test_conflicts_and_stale_records_fail_closed(self):
        BusinessProject.objects.create(name="CAMERA PRO",stage="qa")
        BusinessProject.objects.create(name="CALCULATOR PRO",stage="released",store_url="https://apps.apple.com/app/id1234567")
        self.assertEqual(sync_catalog(self.now)["blocked"],2)
        self.assertEqual(BusinessProject.objects.get(name="CAMERA PRO").stage,"qa")
        self.assertEqual(BusinessProject.objects.get(name="CALCULATOR PRO").store_url,"https://apps.apple.com/app/id1234567")
        self.assertEqual(verified_markets(self.cover.payload["countries"],"6849810116",self.now+timedelta(days=15)),[])
        self.assertEqual([x[0] for x in verified_markets(self.cover.payload["countries"],"6849810116",self.now)],["KR"])
        BusinessPolicy.objects.filter(pk=1).update(halted=True)
        self.assertTrue(sync_catalog(self.now)["paused"])
    def test_intro_limit_and_no_publication(self):
        from .business_editorial_models import BusinessEditorialRequest
        sync_catalog(self.now)
        self.assertEqual(prepare_intro(self.now),"QUEUED")
        r=BusinessEditorialRequest.objects.get(purpose="intro")
        self.assertEqual(r.state,"queued")
        self.assertIsNone(r.published_at)
        self.assertEqual(prepare_intro(self.now),"PREVIOUS_INTRO_PENDING")
    def test_english_and_localized_title_verification(self):
        p=BusinessProject(name="ABCD English",store_url="https://apps.apple.com/app/id6852311258")
        entry={"trackId":6852311258,"trackName":"ABCD English: ABC & Phonics","bundleId":"com.abchickend.english",
               "sellerName":"Minki Park","trackViewUrl":"https://apps.apple.com/us/app/abcd-english/id6852311258",
               "description":"An official app description for beginning English learners."}
        with patch("core.business_global_sources._fixed_get",return_value=json.dumps({"resultCount":1,"results":[entry]})):
            self.assertIsNotNone(verified_store_metadata(p))
        entry["bundleId"]="other.bundle"
        with patch("core.business_global_sources._fixed_get",return_value=json.dumps({"resultCount":1,"results":[entry]})):
            self.assertIsNone(verified_store_metadata(p))
    def test_relevant_links_only_and_canonical_destinations(self):
        def keys(title):
            return post_tools.keys_for(SimpleNamespace(title=title,tags="",target_keyword="",category="tech_ai_development"))
        self.assertIn("hangul",keys("유아 한글 따라 쓰기"))
        self.assertIn("english",keys("유아 영어 놀이"))
        self.assertIn("pc-pdf",keys("PDF 뷰어 추천"))
        self.assertIn("pc-ss",keys("화면 녹화하는 방법"))
        self.assertEqual(keys("일반적인 영어 문서와 사진"),[])
        self.assertEqual(post_tools.item_for("pc-zip")["url"],"/program/download/#pd-zip")
        self.assertEqual(post_tools.item_for("english")["url"],"https://apps.apple.com/app/id6852311258")
