from datetime import datetime, timedelta, timezone
from django.test import SimpleTestCase
from core.business_outreach_health import cycle_state, record_cycle

class OutreachHealthTests(SimpleTestCase):
    def setUp(self):
        self.now = datetime(2026,12,30,8,tzinfo=timezone.utc)
        self.good = {"at":self.now,"mail":"ok","outcome":"complete"}
    def test_no_heartbeat(self):
        self.assertEqual(cycle_state(True,None,self.now),"missing")
    def test_stale_heartbeat(self):
        self.assertEqual(cycle_state(True,{**self.good,"at":self.now-timedelta(hours=11)},self.now),"stale")
    def test_halted(self):
        self.assertEqual(cycle_state(False,self.good,self.now),"paused")
    def test_verified(self):
        self.assertEqual(cycle_state(True,self.good,self.now),"connected")
    def test_partial(self):
        self.assertEqual(cycle_state(True,{**self.good,"outcome":"partial"},self.now),"partial")
    def test_missing_mail(self):
        self.assertEqual(cycle_state(True,{**self.good,"mail":"unavailable"},self.now),"partial")
    def test_bad_cycle(self):
        with self.assertRaises(ValueError): record_cycle("bad/id","ok","complete")
    def test_false_complete(self):
        with self.assertRaises(ValueError): record_cycle("test-cycle","unavailable","complete")
