from django.test import SimpleTestCase, override_settings
from django.urls import reverse

# Production sets SITE_DOMAIN=www.abchickend.com; the code default would 301 this host.
@override_settings(SITE_DOMAIN="www.abchickend.com")
class CalculatorPrivacyTests(SimpleTestCase):
    def test_calculator_privacy_page(self):
        url = reverse("calculator_privacy")
        self.assertEqual(url, "/privacy/calculator/")
        response = self.client.get(url, HTTP_HOST="www.abchickend.com")
        self.assertEqual(response.status_code, 200)
        for phrase in ("Calculator Pro Privacy Policy", "AdMob", "StoreKit", "non-personalized", "abchickend@gmail.com"):
            self.assertContains(response, phrase)
