import re

from django.contrib.auth import get_user_model
from django.test import TestCase

from core.models import AIAutoKeywordQueue, Post


def robots_meta(html):
    return re.findall(r'<meta name="robots" content="([^"]+)">', html)


class SitemapAndRobotsTests(TestCase):
    def test_sitemap_lists_current_categories_and_drops_legacy_ones(self):
        response = self.client.get("/sitemap.xml")
        self.assertEqual(response.status_code, 200)
        xml = response.content.decode("utf-8")
        for path in ("/construction-work/", "/bim/", "/program/", "/about/", "/privacy/"):
            self.assertIn(path, xml)
        for path in ("/finance/", "/life/", "/realestate/"):
            self.assertNotIn(path, xml)

    def test_legacy_category_pages_are_noindex(self):
        for path in ("/finance/", "/life/"):
            html = self.client.get(path).content.decode("utf-8")
            self.assertEqual(robots_meta(html), ["noindex, follow"], path)

    def test_current_category_pages_stay_indexable(self):
        html = self.client.get("/bim/").content.decode("utf-8")
        self.assertEqual(robots_meta(html), ["index, follow"])

    def test_search_results_are_noindex(self):
        html = self.client.get("/search/", {"q": "BIM"}).content.decode("utf-8")
        self.assertEqual(robots_meta(html), ["noindex, follow"])


class SiteIdentityTests(TestCase):
    def test_default_description_matches_the_construction_focus(self):
        html = self.client.get("/privacy/").content.decode("utf-8")
        description = re.search(r'<meta name="description" content="([^"]*)">', html)
        self.assertIn("건설 실무, BIM, IT 자동화", description.group(1))
        self.assertNotIn("금융", description.group(1))

    def test_contact_page_describes_the_current_topics(self):
        html = self.client.get("/contact/").content.decode("utf-8")
        self.assertIn("건설 실무, BIM, IT 자동화", html)
        for old in ("금융 이슈", "가족 일상", "금융, 테크"):
            self.assertNotIn(old, html)

    def test_job_chat_offers_no_unfinished_recruiter_mode(self):
        for path in ("/", "/job/"):
            html = self.client.get(path).content.decode("utf-8")
            self.assertNotIn("구인자 — 사람 찾기", html, path)
            self.assertNotIn("구인 기능은 준비 중", html, path)
            self.assertNotIn("구인자 모드는 현재 베타 준비 중", html, path)


class PostDetailTests(TestCase):
    def setUp(self):
        self.post = Post.objects.create(
            category="bim",
            title="Revit 패밀리 정리 방법",
            content="<p>본문</p>",
            is_published=True,
        )

    def test_title_tag_holds_only_the_post_title(self):
        html = self.client.get(self.post.get_absolute_url()).content.decode("utf-8")
        titles = re.findall(r"<title>(.*?)</title>", html, flags=re.S)
        self.assertEqual(titles, ["Revit 패밀리 정리 방법 - ChickenBanana Lab"])

    def test_stuck_location_patch_is_not_rendered(self):
        html = self.client.get(self.post.get_absolute_url()).content.decode("utf-8")
        self.assertNotIn("LOCATION_CARD_RUNTIME_FIX", html)

    def test_byline_links_to_about_page(self):
        html = self.client.get(self.post.get_absolute_url()).content.decode("utf-8")
        self.assertIn('작성 <a class="post-byline" href="/about/">ChickenBanana Lab</a>', html)


class PostAdminCleanupTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username="adsense-admin", password="test-password", email=""
        )
        self.client.force_login(self.admin)
        self.manual = Post.objects.create(
            category="bim", title="직접 쓴 글", content="본문", is_published=True
        )
        self.auto = Post.objects.create(
            category="bim", title="자동 생성 글", content="본문", is_published=True
        )
        AIAutoKeywordQueue.objects.create(
            category="bim", keyword="Revit", generated_post=self.auto
        )
        # 같은 글을 가리키는 대기열이 둘이어도 목록에 한 번만 나와야 한다.
        AIAutoKeywordQueue.objects.create(
            category="bim", keyword="Revit 2", generated_post=self.auto
        )

    def test_filter_separates_auto_written_posts(self):
        response = self.client.get("/admin/core/post/", {"auto_written": "yes"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["cl"].result_list), [self.auto])

        response = self.client.get("/admin/core/post/", {"auto_written": "no"})
        self.assertEqual(list(response.context["cl"].result_list), [self.manual])

    def test_unpublish_action_on_all_filtered_posts(self):
        response = self.client.post(
            "/admin/core/post/?auto_written=yes",
            {
                "action": "unpublish_posts",
                "select_across": "1",
                "index": "0",
                "_selected_action": [self.auto.pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        self.auto.refresh_from_db()
        self.manual.refresh_from_db()
        self.assertFalse(self.auto.is_published)
        self.assertTrue(self.manual.is_published)

    def test_publish_action(self):
        Post.objects.filter(pk=self.manual.pk).update(is_published=False)
        self.client.post(
            "/admin/core/post/",
            {"action": "publish_posts", "_selected_action": [self.manual.pk]},
        )
        self.manual.refresh_from_db()
        self.assertTrue(self.manual.is_published)
