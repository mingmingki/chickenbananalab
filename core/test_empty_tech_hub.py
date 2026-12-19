import re

from django.test import TestCase, override_settings

from core.models import Post


def robots_meta(html):
    return re.findall(r'<meta name="robots" content="([^"]+)">', html)


# 테크 글을 모두 비공개로 돌린 뒤에도 빈 테크 구역이 보이지 않아야 한다(애드센스 "가치 없는 콘텐츠").
@override_settings(SITE_DOMAIN="www.chickenbananalab.com")
class EmptyTechHubTests(TestCase):
    def setUp(self):
        Post.objects.create(category="construction_work", title="공사일보 작성법", content="본문", is_published=True)
        Post.objects.create(category="tech_ai_development", title="숨긴 AI 글", content="본문", is_published=False)

    def add_tech_post(self):
        Post.objects.create(category="tech_ai_development", title="AI 코딩 점검", content="본문", is_published=True)

    def test_home_hides_tech_tab_card_and_link_without_tech_posts(self):
        html = self.client.get("/").content.decode("utf-8")
        self.assertNotIn('data-cbl-latest-tab="tech"', html)
        self.assertNotIn('href="/tech/"', html)
        # 테크 칸이 빠지면 5칸(실무도구는 2026-12-19부터 아래 서비스 카드).
        self.assertIn('class="cblx-categories cbl-cat-hard-reset cbl-cat-five" ', html)
        self.assertIn('href="/tools/"', html)
        self.assertIn('data-cbl-latest-tab="bim"', html)

    def test_home_shows_tech_again_once_a_tech_post_is_public(self):
        self.add_tech_post()
        html = self.client.get("/").content.decode("utf-8")
        self.assertIn('data-cbl-latest-tab="tech"', html)
        self.assertIn('href="/tech/"', html)
        self.assertIn('class="cblx-categories cbl-cat-hard-reset" ', html)

    def test_latest_list_hides_empty_group_tabs(self):
        html = self.client.get("/latest/").content.decode("utf-8")
        self.assertNotIn("?cat=tech", html)
        self.assertIn("?cat=architecture", html)
        self.add_tech_post()
        html = self.client.get("/latest/").content.decode("utf-8")
        self.assertIn("?cat=tech", html)

    def test_latest_keeps_the_chosen_tab_even_when_empty(self):
        html = self.client.get("/latest/?cat=tech").content.decode("utf-8")
        self.assertIn("?cat=tech", html)

    def test_tech_page_is_noindex_and_out_of_sitemap_until_it_has_posts(self):
        self.assertEqual(robots_meta(self.client.get("/tech/").content.decode("utf-8")), ["noindex, follow"])
        self.assertNotIn("/tech/</loc>", self.client.get("/sitemap.xml").content.decode("utf-8"))
        self.add_tech_post()
        self.assertEqual(robots_meta(self.client.get("/tech/").content.decode("utf-8")), ["index, follow"])
        self.assertIn("/tech/</loc>", self.client.get("/sitemap.xml").content.decode("utf-8"))
