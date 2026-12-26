from django.test import SimpleTestCase, override_settings
from django.urls import reverse


# Production sets SITE_DOMAIN=www.abchickend.com; the code default would 301 this host.
@override_settings(SITE_DOMAIN="www.abchickend.com")
class PassportPrivacyTests(SimpleTestCase):
    def test_passport_privacy_page(self):
        url = reverse("passport_privacy")
        self.assertEqual(url, "/privacy/passport/")
        response = self.client.get(url, HTTP_HOST="www.abchickend.com")
        self.assertEqual(response.status_code, 200)
        for phrase in ("ABCHICKEND PASSPORT PRO Privacy Policy", "ABCHICKEND PASSPORT PRO 개인정보처리방침", "Face data", "얼굴 정보",
                       "never sent or shared", "non-personalized ads only", 'id="ko"', 'id="en"', "mailto:abchickend@gmail.com"):
            self.assertContains(response, phrase)
        # The policy page itself carries no ads and no scripts.
        self.assertNotContains(response, "adsbygoogle")
        self.assertNotContains(response, "<script")
