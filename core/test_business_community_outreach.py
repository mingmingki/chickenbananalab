from unittest.mock import patch
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from core import business_community_outreach as o
from core.business_company_models import BusinessWorkItem
from core.models import BusinessJob
from core.business_flow_models import BusinessPolicy

class OutreachRulesTests(SimpleTestCase):
    def test_allowlist_and_availability(self):
        with self.assertRaises(ValueError):
            o.fetch_public("https://example.test")
        self.assertTrue(o.pc_available(b"<p>Free PDF SS ZIP Windows Apple Silicon Mac</p>"))
        self.assertFalse(o.pc_available(b"<p>PDF SS ZIP Windows Mac</p>"))

    def test_seller_validation(self):
        self.assertIsNone(o.education_metadata(o.HANGUL,b'{"results":[{"trackId":6851550390,"trackName":"ABCHICKEND Hangul","sellerName":"Other"}]}'))
        self.assertEqual(o.education_metadata(o.HANGUL,b'{"results":[{"trackId":6851550390,"trackName":"ABCHICKEND Hangul","sellerName":"Minki Park"}]}')["name"],"ABCHICKEND Hangul")

class OutreachDailyTests(TestCase):
    def test_no_writes_or_network_when_paused(self):
        BusinessJob.objects.filter(key="agent_distribution").update(state="paused")
        with patch.object(o,"fetch_public") as fetch:
            self.assertTrue(o.scan_outreach()["paused"])
            fetch.assert_not_called()

    def test_daily_unique_and_truthful_outcomes(self):
        BusinessJob.objects.filter(key="agent_distribution").update(state="active")
        BusinessPolicy.objects.filter(pk=1).update(halted=False)
        def fake(url):
            if url == o.PC:
                return b"<p>Free PDF SS ZIP Windows Mac</p>"
            for _,_,_,source,markers,_ in o.CHANNELS:
                if url==source:
                    return ("<p>"+" ".join(markers)+"</p>").encode()
            raise OSError("unknown")
        with patch.object(o,"fetch_public",side_effect=fake) as fetch:
            out=o.scan_outreach()
            self.assertGreater(out["new"],0)
            self.assertLessEqual(out["new"],o.MAX_NEW)
            self.assertEqual(out["spend_krw"],0)
            previous=fetch.call_count
            self.assertTrue(o.scan_outreach()["already_scanned"])
            self.assertEqual(fetch.call_count,previous)
        history=BusinessWorkItem.objects.get(key="community-outreach:devmode")
        self.assertEqual(history.status,"blocked")
        self.assertFalse(history.payload["actual_publication"])
        draft=BusinessWorkItem.objects.get(key="community-outreach:yugatech")
        self.assertEqual(draft.payload["outreach_state"],"draft")
        self.assertEqual(draft.status,"review")
        self.assertTrue(draft.payload["approval_required"])
        self.assertFalse(draft.payload["actual_publication"])

class OutreachScaleTests(TestCase):
    def setUp(self):
        BusinessJob.objects.filter(key="agent_distribution").update(state="active")
        BusinessPolicy.objects.filter(pk=1).update(halted=False)

    def test_ios_owner_and_country(self):
        data = b'{"results":[{"trackId":6846139109,"trackName":"ABCHICKEND Calculator","sellerName":"Minki Park"}]}'
        self.assertEqual(o.ios_metadata(o.CALC,data)["country"],"us")
        self.assertIsNone(o.ios_metadata(o.CAM_MY,data))
        self.assertIsNone(o.ios_metadata(o.CALC,data.replace(b"Minki Park",b"Someone else")))

    def test_v2_news_and_app_validation(self):
        keys={"softonic","appsafari","businesstech_ng"}
        def fake(url):
            if url==o.PC:
                return b"Free PDF SS ZIP Windows Mac"
            if url==o.CALC:
                return b'{"results":[{"trackId":6846139109,"trackName":"ABCHICKEND Calculator","sellerName":"Minki Park"}]}'
            for key,_,_,source,markers,_ in o.CHANNELS:
                if key in keys and url==source:
                    return (" ".join(markers)).encode()
            raise OSError("unavailable")
        with patch.object(o,"fetch_public",side_effect=fake):
            result=o.scan_outreach()
        self.assertEqual(result["new"],3)
        self.assertEqual(result["external_writes"],0)
        self.assertEqual(BusinessWorkItem.objects.get(key="community-outreach:businesstech_ng").payload["outreach_state"],"rule_review")
        self.assertEqual(BusinessWorkItem.objects.get(key="community-outreach:appsafari").payload["products"][0]["country"],"us")

    def test_prior_scan_daily_cap(self):
        day=timezone.localdate().isoformat()
        BusinessWorkItem.objects.create(key="community-outreach:scan:"+day,kind="outreach_scan",role="agent_distribution",
                                        title="previous",status="done",payload={"new":o.MAX_NEW})
        with patch.object(o,"fetch_public") as fetch:
            result=o.scan_outreach()
        self.assertEqual(result["new"],0)
        fetch.assert_not_called()

class RegionalDeskTests(TestCase):
    def setUp(self):
        BusinessJob.objects.filter(key="agent_distribution").update(state="active")
        BusinessPolicy.objects.filter(pk=1).update(halted=False)

    def test_classification(self):
        self.assertEqual(o.regional_desk("북아프리카"),"north_africa")
        self.assertEqual(o.regional_desk("인도네시아"),"southeast_asia")
        self.assertEqual(o.regional_desk("말레이시아·전세계"),"southeast_asia")
        self.assertEqual(o.regional_desk("전세계·macOS"),"global")
        self.assertEqual(o.regional_desk("케냐·아프리카"),"sub_saharan")
        self.assertEqual(o.regional_desk("일본"),"east_asia")
        self.assertEqual(o.regional_desk("유럽"),"europe")

    def test_durable_regional_totals_and_no_publish(self):
        BusinessWorkItem.objects.create(key="sample:regional",role="agent_distribution",
            kind="community_outreach",title="Sample",status="review",
            payload={"region":"모로코","outreach_state":"draft","actual_publication":False})
        result=o.sync_regional_desks()
        self.assertEqual(result["north_africa"]["channels"],1)
        self.assertEqual(result["north_africa"]["published_verified"],0)
        self.assertEqual(BusinessWorkItem.objects.filter(kind="outreach_team").count(),11)
        o.sync_regional_desks()
        self.assertEqual(BusinessWorkItem.objects.filter(kind="outreach_team").count(),11)
        self.assertEqual(BusinessWorkItem.objects.get(key="sample:regional").payload["regional_desk"],"north_africa")
