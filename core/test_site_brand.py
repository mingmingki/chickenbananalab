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
    "AB Chicken D", "ABChickenD", "AB치킨D랩", "ABCHICKEND LAB",
)


class RebrandTextTests(TestCase):
    def test_visible_names_change(self):
        self.assertEqual(rebrand_text("ChickenBanana Lab 운영자"), "ABCHICKEND 운영자")
        self.assertEqual(rebrand_text("치킨바나나랩입니다"), "AB치킨D입니다")
        self.assertEqual(rebrand_text("<title>ChickenBananaCAD</title>"), "<title>ABCHICKEND BIMCAD</title>")
        self.assertEqual(rebrand_text("ChickenBananaProgram"), "ABCHICKEND PROGRAM")
        self.assertEqual(rebrand_text("CHICKENBANANALAB"), "ABCHICKEND")
        self.assertEqual(rebrand_text("ChickenBananaLabPDF"), "ABCHICKEND PDF")
        self.assertEqual(rebrand_text("ChickenBananaLabViewer"), "ABCHICKEND VIEWER")
        self.assertEqual(rebrand_text("'ChickenBananaCAD.dwg'"), "'ABCHICKEND_BIMCAD.dwg'")
        self.assertEqual(rebrand_text("ChickenBananaLab/1.0"), "ABCHICKEND/1.0")

    def test_names_used_for_a_while_also_change(self):
        self.assertEqual(rebrand_text("AB Chicken D Lab 운영자"), "ABCHICKEND 운영자")
        self.assertEqual(rebrand_text("AB Chicken D CAD"), "ABCHICKEND BIMCAD")
        self.assertEqual(rebrand_text("AB Chicken D Program"), "ABCHICKEND PROGRAM")
        self.assertEqual(rebrand_text("ABCHICKEND CAD는 웹에서"), "ABCHICKEND BIMCAD는 웹에서")
        self.assertEqual(rebrand_text("ABCHICKEND BIMCAD #ABCHICKENDCAD"), "ABCHICKEND BIMCAD #ABCHICKENDBIMCAD")
        self.assertEqual(rebrand_text("안녕하세요. AB치킨D랩입니다."), "안녕하세요. AB치킨D입니다.")
        self.assertEqual(rebrand_text("ABCHICKEND LAB"), "ABCHICKEND")
        self.assertEqual(rebrand_text("ABChickenDCAD.dwg"), "ABCHICKEND_BIMCAD.dwg")

    def test_particles_follow_the_new_ending(self):
        # 새 이름은 모음(디)으로 끝나므로 은/이/과/을/으로 가 는/가/와/를/로 가 된다.
        self.assertEqual(rebrand_text("ChickenBanana Lab은 책임을"), "ABCHICKEND는 책임을")
        self.assertEqual(rebrand_text("AB Chicken D Lab이 제공하는"), "ABCHICKEND가 제공하는")
        self.assertEqual(rebrand_text("AB Chicken D Lab과 이용자"), "ABCHICKEND와 이용자")
        self.assertEqual(rebrand_text("ChickenBananaLab을 만들고"), "ABCHICKEND를 만들고")
        self.assertEqual(rebrand_text("치킨바나나랩으로 오세요"), "AB치킨D로 오세요")
        self.assertEqual(rebrand_text("ChickenBanana Lab의 글"), "ABCHICKEND의 글")
        self.assertEqual(rebrand_text("ChickenBanana Lab입니다"), "ABCHICKEND입니다")

    def test_hashtags_stay_one_word(self):
        self.assertEqual(
            rebrand_text("#Revit세팅 #치킨바나나랩 #ChickenBananaLab #자기계발"),
            "#Revit세팅 #AB치킨D #ABCHICKEND #자기계발",
        )
        self.assertEqual(rebrand_text("#ChickenBanana Lab"), "#ABCHICKEND")
        self.assertEqual(rebrand_text("#AB Chicken D Lab #BIM"), "#ABCHICKEND #BIM")
        self.assertEqual(rebrand_text("#ABChickenDLab #AB치킨D랩"), "#ABCHICKEND #AB치킨D")
        self.assertEqual(rebrand_text("#ChickenBananaCAD"), "#ABCHICKENDBIMCAD")
        self.assertEqual(rebrand_text("English guide,ChickenBanana Lab"), "English guide,ABCHICKEND")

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
        self.assertIn('<img class="cbl-brand-logo" src="/static/core/images/abchickend_logo.png" alt="ABCHICKEND"', html)
        self.assertIn("core/images/abchickend_mark.png", html)
        self.assertIn('rel="icon"', html)
        self.assertIn('rel="apple-touch-icon"', html)
        self.assertIn('<meta property="og:site_name" content="ABCHICKEND">', html)
        self.assertIn("<title>소개 - ABCHICKEND</title>", html)
        # 함수 이름(openChickenBananaCutModal 등)은 코드라 남지만, 보이는 이름은 없어야 한다.
        for old in VISIBLE_OLD_NAMES:
            self.assertNotIn(old, html)

    def test_home_shows_no_old_name(self):
        html = self.client.get("/").content.decode("utf-8")
        for old in VISIBLE_OLD_NAMES:
            self.assertNotIn(old, html)


class SearchVerificationTests(TestCase):
    def test_naver_verification_for_both_sites(self):
        html = self.client.get("/").content.decode("utf-8")
        # 새 사이트(abchickend.com)와 옛 사이트(chickenbananalab.com) 소유 확인
        for code in ("94204dea2f57080038744158d259906545efff64", "2f3a0f01feafb2f03232a3fb88f5ae87bd3a1fce"):
            self.assertIn(f'<meta name="naver-site-verification" content="{code}" />', html)


class SwitchSiteBrandCommandTests(TestCase):
    def test_posts_saved_with_the_interim_name_are_renamed_again(self):
        post = Post.objects.create(
            category="bim", title="AB Chicken D Lab 소개",
            content="<p>안녕하세요. AB치킨D랩입니다.</p>", tags="#ABChickenDLab #AB치킨D랩",
        )
        self.run_command("--apply")
        post.refresh_from_db()
        self.assertEqual(post.title, "ABCHICKEND 소개")
        self.assertEqual(post.content, "<p>안녕하세요. AB치킨D입니다.</p>")
        self.assertEqual(post.tags, "#ABCHICKEND #AB치킨D")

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
        self.assertEqual(self.post.title, "ABCHICKEND 가이드")
        self.assertEqual(self.post.summary, "AB치킨D 요약")
        self.assertEqual(self.post.tags, "English guide,ABCHICKEND")
        self.assertEqual(self.post.meta_description, "#BIM #ABCHICKEND")
        self.assertIn("https://www.chickenbananalab.com/bim/", self.post.content)
        self.assertTrue(self.post.is_published)
        site = Site.objects.get(pk=settings.SITE_ID)
        self.assertEqual((site.domain, site.name), ("www.chickenbananalab.com", "ABCHICKEND"))

    @override_settings(SITE_DOMAIN=NEW)
    def test_apply_after_domain_switch_moves_links(self):
        self.run_command("--apply")
        self.post.refresh_from_db()
        self.assertIn(f'href="https://{NEW}/bim/"', self.post.content)
        self.assertEqual(Site.objects.get(pk=settings.SITE_ID).domain, NEW)
        self.untouched.refresh_from_db()
        self.assertEqual(self.untouched.title, "Revit")
