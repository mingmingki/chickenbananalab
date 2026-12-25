from django.test import SimpleTestCase, override_settings
from django.urls import reverse


# Production sets SITE_DOMAIN=www.abchickend.com; the code default would 301 this host.
@override_settings(SITE_DOMAIN="www.abchickend.com")
class SubwayPrivacyTests(SimpleTestCase):
    def test_subway_privacy_page(self):
        url = reverse("subway_privacy")
        self.assertEqual(url, "/privacy/subway/")
        response = self.client.get(url, HTTP_HOST="www.abchickend.com")
        self.assertEqual(response.status_code, 200)
        for phrase in ("ABCHICKEND SUBWAY 개인정보처리방침", "ABCHICKEND SUBWAY Privacy Policy", "화면을 꺼도 잠금화면 갱신", "늦어도 4시간 뒤",
                       "non-personalized ads only", "위치는 ‘가까운 역’을 열 때만 기기 안에서 쓰고", "never leaves the device",
                       "after 4 hours at the latest", 'id="ko"', 'id="en"', "mailto:abchickend@gmail.com"):
            self.assertContains(response, phrase)
        # The policy page itself carries no ads and no scripts.
        self.assertNotContains(response, "adsbygoogle")
        self.assertNotContains(response, "<script")
