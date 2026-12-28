from django.test import TestCase, override_settings
from django.urls import reverse


# Production sets SITE_DOMAIN=www.abchickend.com; the code default would 301 this host.
@override_settings(SITE_DOMAIN="www.abchickend.com")
class PdfPrivacyTests(TestCase):
    def test_pdf_privacy_page(self):
        url = reverse("pdf_privacy")
        self.assertEqual(url, "/privacy/pdf/")
        response = self.client.get(url, HTTP_HOST="www.abchickend.com")
        self.assertEqual(response.status_code, 200)
        for phrase in ("ABCHICKEND PDF PRO Privacy Policy", "ABCHICKEND PDF PRO 개인정보처리방침", "Google AdMob", "one previous version",
                       "안전 사본", "also deletes its safety copy", 'id="ko"', 'id="en"', "mailto:abchickend@gmail.com"):
            self.assertContains(response, phrase)
        # The app sends plain ad requests, so the page must not promise non-personalized ads.
        self.assertNotContains(response, "non-personalized")
        # The new app has no Mac printing and asks for no local network permission.
        self.assertNotContains(response, "Mac printing")
        self.assertNotContains(response, "local network")
        # The policy page itself carries no ads and no scripts.
        self.assertNotContains(response, "adsbygoogle")
        self.assertNotContains(response, "<script")

    def test_general_policy_links_to_the_app_policy_first(self):
        # App users who land on the general policy see their own policy first.
        html = self.client.get("/privacy/", HTTP_HOST="www.abchickend.com").content.decode()
        self.assertIn('href="/privacy/pdf/"', html)
        self.assertLess(html.index('href="/privacy/pdf/"'), html.index('class="legal-intro"'))
