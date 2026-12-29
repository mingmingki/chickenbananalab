from django.test import TestCase
from core.business_outreach_bridge import queue_snapshot, record_events
from core.business_company_models import BusinessWorkItem
from core.business_flow_models import BusinessPolicy
from core.models import BusinessJob

class OutreachBridgeTests(TestCase):
    def setUp(self):
        BusinessPolicy.objects.update_or_create(pk=1, defaults={"halted": False})
        BusinessJob.objects.filter(key="agent_distribution").update(state="active")

    def event(self, **kwargs):
        base = dict(channel_key="test-channel", title="Test Channel", region="미국",
                    source_url="https://example.org/", action="published",
                    evidence_type="public_url", evidence="https://example.org/blog/post",
                    detail="Verified public post.", next_action="Follow up")
        return {**base, **kwargs}

    def test_publish_and_duplicate(self):
        self.assertEqual(record_events([self.event()])["added"], 1)
        self.assertEqual(record_events([self.event()])["duplicate_receipts"], 1)
        row = BusinessWorkItem.objects.get(key="community-outreach:test-channel")
        self.assertEqual(row.status, "done")
        self.assertTrue(row.payload["actual_publication"])
        self.assertEqual(row.payload["publication_url"], "https://example.org/blog/post")
        self.assertIsNone(row.payload["clicks"])
        self.assertEqual(BusinessWorkItem.objects.filter(kind="outreach_receipt").count(), 1)

    def test_reply_no_publication_and_no_regression(self):
        reply = self.event(action="reply_sent", evidence_type="gmail_message", evidence="1234567890abcdef")
        record_events([reply])
        row = BusinessWorkItem.objects.get(key="community-outreach:test-channel")
        self.assertFalse(row.payload["actual_publication"])
        self.assertEqual(row.payload["outreach_state"], "followup")
        record_events([self.event()])
        record_events([self.event(action="received", evidence_type="gmail_message", evidence="fedcba0987654321")])
        row.refresh_from_db()
        self.assertTrue(row.payload["actual_publication"])
        self.assertEqual(row.payload["outreach_state"], "published")

    def test_disabled_and_reject_unverified_publication(self):
        BusinessPolicy.objects.filter(pk=1).update(halted=True)
        self.assertFalse(queue_snapshot()["enabled"])
        self.assertEqual(queue_snapshot()["candidates"], [])
        with self.assertRaises(ValueError):
            record_events([self.event(evidence_type="gmail_message", evidence="1234567890abcdef")])
        with self.assertRaises(ValueError):
            record_events([self.event(evidence="https://example.org/?token=private")])
        self.assertFalse(BusinessWorkItem.objects.filter(kind="outreach_receipt").exists())

    def test_decline_stays_blocked(self):
        record_events([self.event(action="policy_declined", evidence_type="gmail_message", evidence="1234567890abcdef", next_action="Do not contact")])
        record_events([self.event(action="reply_sent", evidence_type="gmail_message", evidence="fedcba0987654321")])
        row = BusinessWorkItem.objects.get(key="community-outreach:test-channel")
        self.assertEqual(row.status, "blocked")
        self.assertEqual(row.payload["outreach_state"], "policy_declined")
        self.assertEqual(row.payload["next_action"], "Do not contact")

