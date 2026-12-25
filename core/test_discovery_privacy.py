from django.test import TestCase, override_settings
from django.urls import reverse


# Production sets SITE_DOMAIN=www.abchickend.com; the code default would 301 this host.
@override_settings(SITE_DOMAIN="www.abchickend.com")
class DiscoveryPrivacyTests(TestCase):
    def test_discovery_privacy_page(self):
        url = reverse("discovery_privacy")
        self.assertEqual(url, "/privacy/discovery/")
        response = self.client.get(url, HTTP_HOST="www.abchickend.com")
        self.assertEqual(response.status_code, 200)
        for phrase in ("오늘의발견 개인정보처리방침", "(Today Discovery) Privacy Policy", "Google AdMob", "non-personalized", "제휴 링크", "Affiliate links",
                       "쇼핑몰 방문 기록과 로그인 지우기", 'id="ko"', 'id="en"', "mailto:abchickend@gmail.com"):
            self.assertContains(response, phrase)
        html = response.content.decode()
        self.assertLess(html.index('id="ko"'), html.index('id="en"'))
        # The policy page itself carries no ads and no scripts.
        self.assertNotContains(response, "adsbygoogle")
        self.assertNotContains(response, "<script")
