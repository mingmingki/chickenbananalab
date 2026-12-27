from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from core.app_privacy_data import APP_PRIVACY_POLICIES


# Production sets SITE_DOMAIN=www.abchickend.com; the code default would 301 this host.
@override_settings(SITE_DOMAIN="www.abchickend.com")
class UtilityAppPrivacyTests(SimpleTestCase):
    def get(self, slug):
        return self.client.get(f"/privacy/{slug}/", HTTP_HOST="www.abchickend.com")

    def test_every_app_has_a_complete_page(self):
        self.assertEqual(set(APP_PRIVACY_POLICIES), {"converter", "teleprompter", "invoice", "voice", "drawing", "planner"})
        for slug, policy in APP_PRIVACY_POLICIES.items():
            with self.subTest(slug):
                self.assertEqual(reverse("utility_app_privacy", args=[slug]), f"/privacy/{slug}/")
                response = self.get(slug)
                self.assertEqual(response.status_code, 200)
                for phrase in (f"{policy['brand']} Privacy Policy", f"{policy['brand']} 개인정보처리방침", policy["effective_en"], policy["effective_ko"],
                               "non-personalized ads only", "개인 맞춤이 아닌 광고만", 'id="ko"', "mailto:abchickend@gmail.com"):
                    self.assertContains(response, phrase)
                for fact in policy["facts"]:
                    self.assertEqual(len(fact), 4)
                    for text in fact:
                        self.assertContains(response, text, html=False)
                # The policy page itself carries no ads and no scripts.
                self.assertNotContains(response, "adsbygoogle")
                self.assertNotContains(response, "<script")

    def test_unknown_names_are_404_and_other_apps_keep_their_own_page(self):
        self.assertEqual(self.get("nothing-here").status_code, 404)
        self.assertEqual(reverse("notes_privacy"), "/privacy/notes/")
        self.assertContains(self.get("notes"), "ABCHICKEND NOTES PRO Privacy Policy")
        self.assertContains(self.get("compressor"), "COMPRESSOR")
