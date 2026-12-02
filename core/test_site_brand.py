from io import StringIO

from django.conf import settings
from django.contrib.sites.models import Site
from django.core.management import call_command
from django.test import TestCase, override_settings

from core.brand import move_links_to_domain, rebrand_text
from core.models import Post

NEW = "www.abchickend.com"
VISIBLE_OLD_NAMES = (
    "ChickenBanana Lab", "ChickenBananaLab", "CHICKENBANANALAB", "CHICKENBANANA LAB",
    "ChickenBananaCAD", ">ChickenBananaCut<", "치킨바나나",
)


class RebrandTextTests(TestCase):
    def test_visible_names_change(self):
        self.assertEqual(rebrand_text("ChickenBanana Lab 운영자"), "AB Chicken D Lab 운영자")
        self.assertEqual(rebrand_text("ChickenBananaLab은"), "AB Chicken D Lab은")
        self.assertEqual(rebrand_text("치킨바나나랩입니다"), "AB치킨D랩입니다")
        self.assertEqual(rebrand_text("<title>ChickenBananaCAD</title>"), "<title>AB Chicken D CAD</title>")
        self.assertEqual(rebrand_text("CHICKENBANANALAB"), "ABCHICKEND LAB")
        self.assertEqual(rebrand_text("ChickenBananaLabPDF"), "AB Chicken D PDF")
        self.assertEqual(rebrand_text("'ChickenBananaCAD.dwg'"), "'ABChickenDCAD.dwg'")
        self.assertEqual(rebrand_text("ChickenBananaLab/1.0"), "ABChickenDLab/1.0")

    def test_hashtags_stay_one_word(self):
        self.assertEqual(
            rebrand_text("#Revit세팅 #치킨바나나랩 #ChickenBananaLab #자기계발"),
            "#Revit세팅 #AB치킨D랩 #ABChickenDLab #자기계발",
        )
        self.assertEqual(rebrand_text("#ChickenBanana Lab"), "#ABChickenDLab")
        self.assertEqual(rebrand_text("#AB Chicken D Lab #BIM"), "#ABChickenDLab #BIM")
        self.assertEqual(rebrand_text("#ChickenBananaCAD"), "#ABChickenDCAD")
        # 쉼표로 나눈 태그는 띄어 쓴 이름 그대로 둔다.
        self.assertEqual(rebrand_text("English guide,ChickenBanana Lab"), "English guide,AB Chicken D Lab")

    def test_code_names_stay(self):
        for text in (
            "openChickenBananaCutModal()",
            "chickenBananaCutForm",
            "CBL_CHICKENBANANA_CUT_MODAL_V2_START",
            "/chickenbanana-cut/generate/",
            "chickenbananalab@gmail.com",
            "cblCadState",
        ):
            self.assertEqual(rebrand_text(text), text)

    def test_links_move_only_for_our_domain(self):
        self.assertEqual(
            move_links_to_domain('<a href="https://www.chickenbananalab.com/bim/">', NEW),
            f'<a href="https://{NEW}/bim/">',
        )
        self.assertEqual(move_links_to_domain("http://chickenbananalab.com", NEW), f"https://{NEW}")
        self.assertEqual(
            move_links_to_domain("https://chickenbananalab.com.example.org/", NEW),
            "https://chickenbananalab.com.example.org/",
        )


class CanonicalDomainMiddlewareTests(TestCase):
    @override_settings(SITE_DOMAIN=NEW)
    def test_old_domain_moves_to_new_domain_with_path(self):
        response = self.client.get("/bim/?page=2", HTTP_HOST="www.chickenbananalab.com")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], f"https://{NEW}/bim/?page=2")
        response = self.client.get("/about/", HTTP_HOST="chickenbananalab.com")
        self.assertEqual(response["Location"], f"https://{NEW}/about/")

    @override_settings(SITE_DOMAIN=NEW)
    def test_bare_new_domain_moves_to_www(self):
        response = self.client.get("/", HTTP_HOST="abchickend.com")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], f"https://{NEW}/")

    @override_settings(SITE_DOMAIN=NEW)
    def test_site_domain_other_hosts_and_forms_are_not_moved(self):
        self.assertEqual(self.client.get("/about/", HTTP_HOST=NEW).status_code, 200)
        self.assertEqual(self.client.get("/about/", HTTP_HOST="127.0.0.1:8000").status_code, 200)
        self.assertEqual(self.client.get("/about/").status_code, 200)
        response = self.client.post("/search/", HTTP_HOST="www.chickenbananalab.com")
        self.assertNotEqual(response.status_code, 301)
        response = self.client.get("/.well-known/acme-challenge/x", HTTP_HOST="www.chickenbananalab.com")
        self.assertNotEqual(response.status_code, 301)

    @override_settings(SITE_DOMAIN="www.chickenbananalab.com")
    def test_before_the_switch_new_domain_points_to_current_domain(self):
        self.assertEqual(self.client.get("/about/", HTTP_HOST="www.chickenbananalab.com").status_code, 200)
        response = self.client.get("/about/", HTTP_HOST="www.abchickend.com")
        self.assertEqual(response["Location"], "https://www.chickenbananalab.com/about/")


@override_settings(SITE_DOMAIN=NEW)
class SiteAddressTests(TestCase):
    def test_canonical_sitemap_and_robots_follow_site_domain(self):
        Post.objects.create(category="bim", title="Revit", content="<p>본문</p>", is_published=True)
        html = self.client.get("/bim/").content.decode("utf-8")
        self.assertIn(f'<link rel="canonical" href="https://{NEW}/bim/">', html)
        self.assertIn(f'<meta property="og:url" content="https://{NEW}/bim/">', html)
        xml = self.client.get("/sitemap.xml").content.decode("utf-8")
        self.assertIn(f"<loc>https://{NEW}/bim/</loc>", xml)
        self.assertNotIn("chickenbananalab.com", xml)
        robots = self.client.get("/robots.txt").content.decode("utf-8")
        self.assertIn(f"Sitemap: https://{NEW}/sitemap.xml", robots)


class SiteIdentityTests(TestCase):
    def test_header_title_and_icons_use_the_new_name(self):
        html = self.client.get("/about/").content.decode("utf-8")
        self.assertIn("AB<span class=\"cbl-brand-chicken\">CHICKEN</span>D LAB", html)
        self.assertIn("core/images/abchickend_mark.png", html)
        self.assertIn('rel="icon"', html)
        self.assertIn('rel="apple-touch-icon"', html)
        self.assertIn('<meta property="og:site_name" content="AB Chicken D Lab">', html)
        # 함수 이름(openChickenBananaCutModal 등)은 코드라 남지만, 보이는 이름은 없어야 한다.
        for old in VISIBLE_OLD_NAMES:
            self.assertNotIn(old, html)

    def test_home_shows_no_old_name(self):
        html = self.client.get("/").content.decode("utf-8")
        for old in VISIBLE_OLD_NAMES:
            self.assertNotIn(old, html)


class SwitchSiteBrandCommandTests(TestCase):
    def setUp(self):
        self.post = Post.objects.create(
            category="bim",
            title="ChickenBanana Lab 가이드",
            summary="치킨바나나랩 요약",
            content='<p>자세한 내용은 <a href="https://www.chickenbananalab.com/bim/">BIM</a></p>',
            tags="English guide,ChickenBanana Lab",
            meta_description="#BIM #ChickenBananaLab",
            is_published=True,
        )
        self.untouched = Post.objects.create(category="bim", title="Revit", content="<p>본문</p>")

    def run_command(self, *args):
        out = StringIO()
        call_command("switch_site_brand", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_changes_nothing(self):
        output = self.run_command()
        self.assertIn("바뀔 글: 1개", output)
        self.assertIn("미리보기", output)
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, "ChickenBanana Lab 가이드")

    @override_settings(SITE_DOMAIN="www.chickenbananalab.com")
    def test_apply_renames_and_keeps_links_until_domain_switch(self):
        self.run_command("--apply")
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, "AB Chicken D Lab 가이드")
        self.assertEqual(self.post.summary, "AB치킨D랩 요약")
        self.assertEqual(self.post.tags, "English guide,AB Chicken D Lab")
        self.assertEqual(self.post.meta_description, "#BIM #ABChickenDLab")
        self.assertIn("https://www.chickenbananalab.com/bim/", self.post.content)
        self.assertTrue(self.post.is_published)
        site = Site.objects.get(pk=settings.SITE_ID)
        self.assertEqual((site.domain, site.name), ("www.chickenbananalab.com", "AB Chicken D Lab"))

    @override_settings(SITE_DOMAIN=NEW)
    def test_apply_after_domain_switch_moves_links(self):
        self.run_command("--apply")
        self.post.refresh_from_db()
        self.assertIn(f'href="https://{NEW}/bim/"', self.post.content)
        self.assertEqual(Site.objects.get(pk=settings.SITE_ID).domain, NEW)
        self.untouched.refresh_from_db()
        self.assertEqual(self.untouched.title, "Revit")
