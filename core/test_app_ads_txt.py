from django.test import TestCase, override_settings

LINE = "google.com, pub-7026110887847114, DIRECT, f08c47fec0942fa0"


@override_settings(SITE_DOMAIN="www.abchickend.com")
class AppAdsTxtTests(TestCase):
    def test_app_ads_txt_is_plain_text_with_the_admob_line(self):
        for host in ("www.abchickend.com", "abchickend.com"):
            response = self.client.get("/app-ads.txt", HTTP_HOST=host)
            self.assertEqual(response.status_code, 200, host)
            self.assertEqual(response["Content-Type"], "text/plain", host)
            self.assertEqual(response.content.decode(), LINE + "\n", host)

    def test_bare_domain_serves_app_ads_txt_without_redirect(self):
        response = self.client.head("/app-ads.txt", HTTP_HOST="abchickend.com")
        self.assertEqual(response.status_code, 200)

    def test_ads_txt_is_unchanged(self):
        response = self.client.get("/ads.txt", HTTP_HOST="www.abchickend.com")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode(), LINE + "\n")
        # ads.txt keeps the old behaviour: the bare domain still moves to www.
        response = self.client.get("/ads.txt", HTTP_HOST="abchickend.com")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], "https://www.abchickend.com/ads.txt")

    def test_other_bare_domain_paths_still_move_to_www(self):
        response = self.client.get("/app-ads.txt.bak", HTTP_HOST="abchickend.com")
        self.assertEqual(response.status_code, 301)
