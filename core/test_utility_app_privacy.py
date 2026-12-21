from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils.html import escape
from .app_privacy_data import APP_PRIVACY_POLICIES


@override_settings(SITE_DOMAIN="www.abchickend.com")
class UtilityAppPrivacyTests(SimpleTestCase):
    def test_all_22_app_policy_pages(self):
        self.assertEqual(len(APP_PRIVACY_POLICIES), 22)
        for slug, policy in APP_PRIVACY_POLICIES.items():
            with self.subTest(slug=slug):
                url = reverse("utility_app_privacy", kwargs={"slug": slug})
                self.assertEqual(url, f"/privacy/{slug}/")
                response = self.client.get(url, HTTP_HOST="www.abchickend.com")
                self.assertEqual(response.status_code, 200)
                for phrase in (policy["brand"] + " Privacy Policy",
                               policy["brand"] + " 개인정보처리방침",
                               "Google AdMob", "non-personalized ads only",
                               'id="ko"', "mailto:abchickend@gmail.com"):
                    self.assertContains(response, phrase)
                for fact in policy["facts"]:
                    for text in fact:
                        self.assertContains(response, escape(text))
                self.assertNotContains(response, "adsbygoogle")
                self.assertNotContains(response, "<script")

    def test_unknown_app_returns_404(self):
        self.assertEqual(self.client.get("/privacy/not-an-app/", HTTP_HOST="www.abchickend.com").status_code, 404)

