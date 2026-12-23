from django.test import SimpleTestCase, override_settings
from django.urls import reverse


# Production sets SITE_DOMAIN=www.abchickend.com; the code default would 301 this host.
@override_settings(SITE_DOMAIN="www.abchickend.com")
class NotesPrivacyTests(SimpleTestCase):
    def test_notes_privacy_page(self):
        url = reverse("notes_privacy")
        self.assertEqual(url, "/privacy/notes/")
        response = self.client.get(url, HTTP_HOST="www.abchickend.com")
        self.assertEqual(response.status_code, 200)
        for phrase in ("ABCHICKEND NOTES PRO Privacy Policy", "shown on the Home Screen as ABCHICKEND NOTES PRO", "non-personalized ads only", "Google AdMob",
                       "Apple Intelligence writes it on your device", "iOS recognises the speech on your device", "cut out of its photo on your device",
                       "ABCHICKEND NOTES PRO 개인정보처리방침", "개인 맞춤이 아닌 광고만", "기기 안의 Apple Intelligence가 씁니다", 'id="ko"',
                       "mailto:abchickend@gmail.com"):
            self.assertContains(response, phrase)
        # The policy page itself carries no ads and no scripts.
        self.assertNotContains(response, "adsbygoogle")
        self.assertNotContains(response, "<script")
