import re

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from core.models import AIAutoKeywordQueue, Post


def robots_meta(html):
    return re.findall(r'<meta name="robots" content="([^"]+)">', html)


@override_settings(SITE_DOMAIN="www.chickenbananalab.com")
class SitemapAndRobotsTests(TestCase):
    def test_sitemap_lists_current_categories_and_drops_legacy_ones(self):
        Post.objects.create(category="construction_work", title="공사일보", content="본문", is_published=True)
        response = self.client.get("/sitemap.xml")
        self.assertEqual(response.status_code, 200)
        xml = response.content.decode("utf-8")
        for path in ("/construction-work/", "/bim/", "/program/", "/about/", "/privacy/"):
            self.assertIn(f"<loc>https://www.chickenbananalab.com{path}</loc>", xml)
        for path in (
            "/finance/", "/life/", "/realestate/",
            "/dynamo-automation/", "/four-d-five-d/", "/tool-recommend/",
            "/construction-tech/",  # 글이 없는 목록 페이지
        ):
            self.assertNotIn(path, xml)
        self.assertNotIn("example.com", xml)
        self.assertNotIn("http://", xml.split("?>", 1)[1].replace("http://www.sitemaps.org", "").replace("http://www.w3.org", ""))

    def test_every_sitemap_page_answers_200(self):
        Post.objects.create(category="construction_work", title="공사일보", content="본문", is_published=True)
        xml = self.client.get("/sitemap.xml").content.decode("utf-8")
        paths = re.findall(r"<loc>https://www\.chickenbananalab\.com([^<]+)</loc>", xml)
        self.assertGreater(len(paths), 10)
        for path in paths:
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_section_pages_redirect_to_their_hub(self):
        for path, hub in (
            ("/dynamo-automation/", "/bim/"),
            ("/four-d-five-d/", "/bim/"),
            ("/tool-recommend/", "/program/"),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 301, path)
            self.assertEqual(response["Location"], hub)

    def test_legacy_category_pages_are_noindex(self):
        for path in ("/finance/", "/life/"):
            html = self.client.get(path).content.decode("utf-8")
            self.assertEqual(robots_meta(html), ["noindex, follow"], path)

    def test_empty_list_only_category_is_noindex_until_it_has_posts(self):
        html = self.client.get("/construction-tech/").content.decode("utf-8")
        self.assertEqual(robots_meta(html), ["noindex, follow"])
        Post.objects.create(category="construction_tech", title="드론 측량", content="본문", is_published=True)
        html = self.client.get("/construction-tech/").content.decode("utf-8")
        self.assertEqual(robots_meta(html), ["index, follow"])

    def test_pages_name_their_canonical_address(self):
        html = self.client.get("/bim/", {"utm_source": "x"}).content.decode("utf-8")
        self.assertIn('<link rel="canonical" href="https://www.chickenbananalab.com/bim/">', html)
        self.assertIn('<meta property="og:url" content="https://www.chickenbananalab.com/bim/">', html)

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
        for path in ("/", "/job/", "/job/start/"):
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
        self.assertEqual(titles, ["Revit 패밀리 정리 방법 - ABCHICKEND"])

    def test_stuck_location_patch_is_not_rendered(self):
        html = self.client.get(self.post.get_absolute_url()).content.decode("utf-8")
        self.assertNotIn("LOCATION_CARD_RUNTIME_FIX", html)

    def test_byline_links_to_about_page(self):
        html = self.client.get(self.post.get_absolute_url()).content.decode("utf-8")
        self.assertIn('작성 <a class="post-byline" href="/about/">ABCHICKEND</a>', html)

    def test_english_post_is_marked_english(self):
        self.assertIn('<html lang="ko">', self.client.get(self.post.get_absolute_url()).content.decode("utf-8"))
        english = Post.objects.create(
            category="bim", title="Revit family cleanup", slug="en-revit-family-cleanup",
            content="<p>body</p>", is_published=True,
        )
        html = self.client.get(english.get_absolute_url()).content.decode("utf-8")
        self.assertIn('<html lang="en">', html)


class AdminPageTitleTests(TestCase):
    def test_admin_page_titles_hold_only_their_names(self):
        admin = get_user_model().objects.create_superuser("title-admin", "", "pw")
        self.client.force_login(admin)
        for path, title in (
            ("/dashboard/", "글 목록 관리 | ABCHICKEND"),
            ("/dashboard/ai-auto-writer/", "시간별 자동글 | ABCHICKEND"),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            titles = re.findall(r"<title>(.*?)</title>", response.content.decode("utf-8"), flags=re.S)
            self.assertEqual(titles, [title], path)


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


class ManageMenuTextTests(TestCase):
    def test_hourly_writer_says_drafts_unless_publish_now_is_on(self):
        from pathlib import Path

        from django.conf import settings

        # 홈페이지 관리 팝업은 2026-12-08에 없앴고, 시간별 자동글 설명은 그 화면에 있다.
        templates = Path(settings.BASE_DIR) / "core/templates/core"
        base = (templates / "base.html").read_text(encoding="utf-8")
        page = (templates / "ai_auto_writer_manage.html").read_text(encoding="utf-8")
        self.assertNotIn("자동 공개합니다", base + page)
        self.assertIn("가치 검토를 통과한 글만 비공개 초안으로 저장되고", page)
