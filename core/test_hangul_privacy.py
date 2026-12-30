from django.test import SimpleTestCase, override_settings
from django.urls import reverse


# Production sets SITE_DOMAIN=www.abchickend.com; the code default would 301 this host.
@override_settings(SITE_DOMAIN="www.abchickend.com")
class HangulPrivacyTests(SimpleTestCase):
    def test_hangul_privacy_page(self):
        url = reverse("hangul_privacy")
        self.assertEqual(url, "/privacy/hangul/")
        response = self.client.get(url, HTTP_HOST="www.abchickend.com")
        self.assertEqual(response.status_code, 200)
        for phrase in ("ABCHICKEND 한글 개인정보처리방침", "ABCHICKEND 한글 Privacy Policy", "어린이 대상(COPPA)",
                       "non-personalized ads only", "놀이 기록 모두 지우기", "iPhone, iPad and Android", "iPhone·iPad·안드로이드 앱", "Google(Google Play)", "앱 세트 ID", "로그인이나 계정이 없고", 'id="ko"', 'id="en"', "mailto:abchickend@gmail.com"):
            self.assertContains(response, phrase)
        # The policy page itself carries no ads and no scripts.
        self.assertNotContains(response, "adsbygoogle")
        self.assertNotContains(response, "<script")
