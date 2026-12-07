"""Page speed for real visitors, and what AdSense review looks for.

Visit and post-view alerts go to Telegram. They used to be sent inside the
request, so a visitor waited for the Telegram API (about 0.35 s from the
server) before getting the page. They are now sent in the background.
"""

import threading
import time
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from core import telegram_alerts

PUBLISHER = "ca-pub-7026110887847114"
BROWSER = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 Safari/605.1.15"


class SlowTelegram:
    """Stands in for the network call and records what would be sent."""

    def __init__(self, delay=0.8):
        self.delay = delay
        self.messages = []
        self.done = threading.Event()

    def __call__(self, message):
        time.sleep(self.delay)
        self.messages.append(message)
        self.done.set()
        return True


@override_settings(TELEGRAM_NOTIFY_VISIT=True, TELEGRAM_NOTIFY_POST_VIEW=True)
class TelegramAlertsDoNotDelayPagesTests(SimpleTestCase):
    def setUp(self):
        telegram_alerts.cache.clear()

    def _request(self, path):
        request = RequestFactory().get(path, HTTP_USER_AGENT=BROWSER, REMOTE_ADDR="203.0.113.7")
        request.user = AnonymousUser()
        return request

    def test_visit_alert_returns_before_telegram_answers(self):
        slow = SlowTelegram()
        with patch.object(telegram_alerts, "send_telegram_message", slow):
            started = time.monotonic()
            telegram_alerts.notify_site_visit(self._request("/about/"))
            elapsed = time.monotonic() - started
            self.assertTrue(slow.done.wait(5), "the alert was never sent")

        self.assertLess(elapsed, 0.3)
        self.assertEqual(len(slow.messages), 1)
        self.assertIn("/about/", slow.messages[0])

    def test_post_view_alert_returns_before_telegram_answers(self):
        class Post:
            pk = 7
            id = 7
            title = "Revit 패밀리 정리"

            def get_absolute_url(self):
                return "/post/7/"

        slow = SlowTelegram()
        with patch.object(telegram_alerts, "send_telegram_message", slow):
            started = time.monotonic()
            telegram_alerts.notify_post_view(self._request("/post/7/"), Post())
            elapsed = time.monotonic() - started
            self.assertTrue(slow.done.wait(5), "the alert was never sent")

        self.assertLess(elapsed, 0.3)
        self.assertIn("Revit 패밀리 정리", slow.messages[0])

    def test_a_failing_send_does_not_reach_the_visitor(self):
        def broken(message):
            raise RuntimeError("telegram down")

        with patch.object(telegram_alerts, "send_telegram_message", broken):
            telegram_alerts.notify_site_visit(self._request("/contact/"))


class DatabaseWaitsInsteadOfFailingTests(SimpleTestCase):
    def test_sqlite_waits_for_a_busy_writer(self):
        # The AI writer cron and web requests write to the same SQLite file;
        # the 5 s default gave "database is locked" a few times a day.
        self.assertGreaterEqual(settings.DATABASES["default"].get("OPTIONS", {}).get("timeout", 5), 20)


class AdSenseReviewTests(TestCase):
    def test_pages_carry_the_adsense_account_meta_tag(self):
        html = self.client.get("/about/").content.decode()
        self.assertIn(f'<meta name="google-adsense-account" content="{PUBLISHER}">', html)
        self.assertIn(f"adsbygoogle.js?client={PUBLISHER}", html)

    def test_ads_txt_names_the_publisher(self):
        response = self.client.get("/ads.txt")
        self.assertEqual(response.status_code, 200)
        self.assertIn("google.com, pub-7026110887847114, DIRECT, f08c47fec0942fa0", response.content.decode())

    def test_privacy_policy_has_the_google_ad_disclosures(self):
        html = self.client.get("/privacy/").content.decode()
        # AdSense program policies: third-party vendors including Google use
        # cookies, Google's advertising cookies, and how to opt out.
        self.assertIn("Google을 포함한 제3자 공급업체", html)
        self.assertIn("광고 쿠키", html)
        self.assertIn('href="https://adssettings.google.com/"', html)
        self.assertIn('href="https://www.aboutads.info/choices/"', html)
        self.assertIn('href="https://policies.google.com/technologies/partner-sites?hl=ko"', html)

    def test_favicon_ico_at_the_root_is_found(self):
        response = self.client.get("/favicon.ico")
        self.assertEqual(response.status_code, 301)
        self.assertTrue(response["Location"].endswith("/static/core/images/favicon.ico"))
