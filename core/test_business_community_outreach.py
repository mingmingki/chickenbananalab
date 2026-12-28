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
