from django.test import TestCase, override_settings

from core.models import Post

HERO_SLIDER_CSS = "/* 1번 화면은 기존 배경 그대로 */"
HERO_MOBILE_CSS = "/* 모바일: 사진을 히어로 상단 기준으로 맞춰서 오버랩 */"
CATEGORY_CARD_CSS = "/* 카테고리 카드 강제 복구"
DISCLOSURE = "쿠팡 파트너스 활동의 일환"


# 새로고침 도중 히어로 2·3번 그림(경력 5년…, CUT·PDF·SS·ZIP·VIEW)이 겹쳐 보이지 않게,
# 첫 화면 CSS가 <head>에도 들어가고 원래 자리(뒤쪽)에도 그대로 남아야 한다.
@override_settings(SITE_DOMAIN="www.chickenbananalab.com")
class HomeFirstPaintTests(TestCase):
    def setUp(self):
        self.html = self.client.get("/").content.decode("utf-8")
        self.head, self.body = self.html.split("</head>", 1)

    def test_first_screen_css_is_in_head(self):
        self.assertIn("CBL_HOME_FIRST_PAINT_START", self.head)
        for marker in (HERO_SLIDER_CSS, HERO_MOBILE_CSS, CATEGORY_CARD_CSS):
            self.assertIn(marker, self.head, marker)

    def test_original_css_still_comes_after_the_hero(self):
        hero = self.body.index("data-cbl-hero-same-slider>")
        for marker in (HERO_SLIDER_CSS, HERO_MOBILE_CSS, CATEGORY_CARD_CSS):
            self.assertEqual(self.html.count(marker), 2, marker)
            self.assertGreater(self.body.rindex(marker), hero, marker)

    def test_other_pages_do_not_carry_the_home_copy(self):
        html = self.client.get("/about/").content.decode("utf-8")
        self.assertNotIn("CBL_HOME_FIRST_PAINT_START", html)
        self.assertNotIn(HERO_SLIDER_CSS, html)


# 애드센스 심사 중에는 제목 바로 아래 쿠팡 배너를 뺀다. 대가성 문구는 글에서 처음 나오는 쿠팡 배너 바로 위에 한 번만 둔다.
@override_settings(SITE_DOMAIN="www.chickenbananalab.com", COUPANG_ADS_ENABLED=True)
class CoupangTopBannerTests(TestCase):
    def setUp(self):
        self.post = Post.objects.create(category="bim", title="Revit 패밀리 정리 방법", content="<p>본문</p>", is_published=True)

    def page(self):
        return self.client.get(self.post.get_absolute_url()).content.decode("utf-8")

    @override_settings(COUPANG_TOP_AD_ENABLED=False)
    def test_disclosure_sits_with_the_bottom_banner_when_top_banner_is_off(self):
        html = self.page()
        self.assertNotIn('data-coupang-slot="top"', html)
        self.assertEqual(html.count(DISCLOSURE), 1)
        self.assertLess(html.index("post-content editor-output"), html.index(DISCLOSURE))
        self.assertLess(html.index(DISCLOSURE), html.index('data-coupang-slot="bottom"'))

    @override_settings(COUPANG_TOP_AD_ENABLED=True)
    def test_disclosure_goes_back_above_the_body_with_the_top_banner(self):
        html = self.page()
        self.assertEqual(html.count(DISCLOSURE), 1)
        self.assertLess(html.index(DISCLOSURE), html.index('data-coupang-slot="top"'))
        self.assertLess(html.index('data-coupang-slot="top"'), html.index("post-content editor-output"))
        self.assertIn('data-coupang-slot="bottom"', html)

    @override_settings(COUPANG_ADS_ENABLED=False, COUPANG_TOP_AD_ENABLED=True)
    def test_no_coupang_at_all_when_coupang_is_off(self):
        html = self.page()
        self.assertNotIn("data-coupang-slot", html)
        self.assertNotIn(DISCLOSURE, html)
