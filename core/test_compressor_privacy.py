from django.test import SimpleTestCase, override_settings
from django.urls import reverse


# Production sets SITE_DOMAIN=www.abchickend.com; the code default would 301 this host.
@override_settings(SITE_DOMAIN="www.abchickend.com")
class CompressorPrivacyTests(SimpleTestCase):
    def test_compressor_privacy_page(self):
        url = reverse("compressor_privacy")
        self.assertEqual(url, "/privacy/compressor/")
        response = self.client.get(url, HTTP_HOST="www.abchickend.com")
        self.assertEqual(response.status_code, 200)
        for phrase in ("ABCHICKEND COMPRESSOR PRO Privacy Policy", "non-personalized ads only", "Google AdMob",
                       "ABCHICKEND COMPRESSOR PRO 개인정보처리방침", "개인 맞춤이 아닌 광고만", 'id="ko"',
                       "mailto:abchickend@gmail.com"):
            self.assertContains(response, phrase)
        # The policy page itself carries no ads and no scripts.
        self.assertNotContains(response, "adsbygoogle")
        self.assertNotContains(response, "<script")
