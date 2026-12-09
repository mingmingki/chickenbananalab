from django.test import TestCase


class BusinessInfoTests(TestCase):
    def test_footer_shows_business_registration_on_every_page(self):
        for path in ("/", "/latest/", "/about/", "/contact/"):
            html = self.client.get(path).content.decode()
            footer = html[html.index('<footer class="cbl-footer-v5">'):]
            self.assertIn("상호 에이비치킨디(ABCHICKEND)", footer, path)
            self.assertIn("대표 박민기", footer, path)
            self.assertIn("사업자등록번호 327-18-03227", footer, path)

    def test_privacy_names_the_protection_officer(self):
        html = self.client.get("/privacy/").content.decode()
        self.assertIn("개인정보 보호책임자</strong>", html)
        self.assertIn("성명: 박민기 (대표)", html)
        self.assertIn("사업자등록번호: 327-18-03227", html)
        self.assertIn("2026년 12월 09일", html)

    def test_terms_contact_shows_operator(self):
        html = self.client.get("/terms/").content.decode()
        self.assertIn("상호: 에이비치킨디(ABCHICKEND)", html)
        self.assertIn("대표자: 박민기", html)
        self.assertIn("mailto:abchickend@gmail.com", html)

    def test_no_address_or_phone_before_mail_order_registration(self):
        for path in ("/", "/privacy/", "/terms/"):
            html = self.client.get(path).content.decode()
            self.assertNotIn("통신판매업", html, path)
            self.assertNotIn("사업장 주소", html, path)
