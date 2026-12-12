from django.test import SimpleTestCase
from django.urls import reverse

class CalculatorPrivacyTests(SimpleTestCase):
    def test_calculator_privacy_page(self):
        url = reverse("calculator_privacy")
        self.assertEqual(url, "/privacy/calculator/")
        response = self.client.get(url, HTTP_HOST="www.abchickend.com")
        self.assertEqual(response.status_code, 200)
        for phrase in ("Calculator Pro Privacy Policy", "AdMob", "StoreKit", "non-personalized", "abchickend@gmail.com"):
            self.assertContains(response, phrase)
