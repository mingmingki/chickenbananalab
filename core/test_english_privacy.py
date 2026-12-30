from django.test import SimpleTestCase, override_settings
from django.urls import reverse


# Production sets SITE_DOMAIN=www.abchickend.com; the code default would 301 this host.
@override_settings(SITE_DOMAIN="www.abchickend.com")
class EnglishPrivacyTests(SimpleTestCase):
    def test_english_privacy_page(self):
        url = reverse("english_privacy")
        self.assertEqual(url, "/privacy/english/")
        response = self.client.get(url, HTTP_HOST="www.abchickend.com")
        self.assertEqual(response.status_code, 200)
        for phrase in ("ABCD English Privacy Policy", "ABCD English 개인정보처리방침", "child-directed (COPPA)", "어린이 대상(COPPA)",
                       "non-personalized ads only", "Erase all play records", "iPhone, iPad and Android", "iPhone·iPad·안드로이드 앱", "Google (Google Play)", "app set ID", 'id="ko"', 'id="en"', "mailto:abchickend@gmail.com"):
            self.assertContains(response, phrase)
        # The policy page itself carries no ads and no scripts.
        self.assertNotContains(response, "adsbygoogle")
        self.assertNotContains(response, "<script")
