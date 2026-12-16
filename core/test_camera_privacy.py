from django.test import SimpleTestCase, override_settings
from django.urls import reverse


# Production sets SITE_DOMAIN=www.abchickend.com; the code default would 301 this host.
@override_settings(SITE_DOMAIN="www.abchickend.com")
class CameraPrivacyTests(SimpleTestCase):
    def test_camera_privacy_page(self):
        url = reverse("camera_privacy")
        self.assertEqual(url, "/privacy/camera/")
        response = self.client.get(url, HTTP_HOST="www.abchickend.com")
        self.assertEqual(response.status_code, 200)
        for phrase in ("ABCHICKEND CAMERA PRO 개인정보처리방침", "서버로 보내지 않습니다", "얼굴과 사람 인식",
                       "ABCHICKEND CAMERA PRO Privacy Policy", "does not send your photos, videos or face data",
                       "mailto:abchickend@gmail.com"):
            self.assertContains(response, phrase)
        # 광고 코드가 들어가면 방침의 내용과 맞지 않는다.
        self.assertNotContains(response, "adsbygoogle")
        self.assertNotContains(response, "<script")
