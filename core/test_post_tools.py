"""2026-12-19 "수익화 하게해줘 홍보도 제대로": 글 아래 '이 글과 같이 쓰면 좋은 도구' 상자."""
from datetime import timedelta
from types import SimpleNamespace

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from core import post_tools
from core.models import Post, PostToolClick

BROWSER = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1"


def fake(title, tags="", category="construction_work", target=""):
    return SimpleNamespace(pk=1, title=title, tags=tags, category=category, target_keyword=target)


class PickTests(TestCase):
    def test_specific_calculator_and_form_come_first(self):
        self.assertEqual(post_tools.keys_for(fake("콘크리트 타설 전 확인할 것", "타설 기록")),
                         ["calc-concrete", "form-concrete-pour-record"])
        self.assertEqual(post_tools.keys_for(fake("타일 줄눈 간격, 몇 mm가 맞을까")), ["calc-tile", "forms"])
        self.assertEqual(post_tools.keys_for(fake("위험성평가 쉽게 쓰는 순서")), ["form-risk-assessment", "forms"])

    def test_quantity_cad_and_app(self):
        self.assertEqual(post_tools.keys_for(fake("구조도면 물량산출 실수 줄이기", category="bim")), ["quantity", "cad"])
        self.assertEqual(post_tools.keys_for(fake("DWG 도면을 설치 없이 여는 법", category="program")), ["cad", "app"])
        # 건설 글은 무료 계산기가 먼저, 다른 글은 계산 이야기면 계산기 앱
        self.assertEqual(post_tools.keys_for(fake("견적서 단가 계산할 때 빠뜨리는 것", category="construction_work")),
                         ["forms", "calc"])
        self.assertEqual(post_tools.keys_for(fake("견적서 단가 계산할 때 빠뜨리는 것", category="tech_ai_development")), ["app"])

    def test_real_estate_posts_do_not_get_construction_forms(self):
        self.assertEqual(post_tools.keys_for(fake("전세 계약 갱신 체크리스트", category="realestate")), [])
        self.assertEqual(post_tools.keys_for(fake("도시정비사업 수주 경쟁", category="construction_real")), [])
        self.assertEqual(post_tools.keys_for(fake("청약 가점 계산 방법", category="realestate")), ["app"])

    def test_english_word_matches_whole_word_only(self):
        self.assertEqual(post_tools.keys_for(fake("Decade of AI 이야기", category="tech_ai_development")), [])
        self.assertIn("cad", post_tools.keys_for(fake("AutoCAD 말고 CAD 무료로", category="tech_ai_development")))

    def test_nothing_fits_means_no_box(self):
        self.assertEqual(post_tools.keys_for(fake("요즘 AI 서버 보안 소식", category="tech_data_security")), [])

    def test_every_key_resolves_to_a_real_page(self):
        keys = ["calc", "forms", "quantity", "cad", "app"]
        keys += ["calc-" + slug for slug in post_tools.CALC_WORDS] + ["form-" + slug for slug in post_tools.FORM_WORDS]
        for key in keys:
            item = post_tools.item_for(key)
            self.assertIsNotNone(item, key)
            self.assertTrue(item["title"] and item["text"] and item["cta"] and item["url"], key)
        self.assertIsNone(post_tools.item_for("calc-nope"))
        self.assertIsNone(post_tools.item_for("https://evil.example"))


class PageTests(TestCase):
    def setUp(self):
        self.post = Post.objects.create(title="콘크리트 물량, 레미콘 몇 대 부를까", content="<p>본문</p>", category="construction_work",
                                        is_published=True, slug="concrete-truck-count")

    def test_box_shows_under_the_post_and_links_through_the_counter(self):
        html = self.client.get(self.post.get_absolute_url()).content.decode()
        self.assertIn("이 글과 같이 쓰면 좋은 도구", html)
        self.assertIn(f'href="/go/tool/calc-concrete/?from={self.post.pk}"', html)
        self.assertIn("콘크리트 물량 계산기", html)
        self.assertLess(html.index("이 글과 같이 쓰면 좋은 도구"), html.index("</article>") if "</article>" in html else len(html))

    def test_click_is_counted_and_redirects(self):
        response = self.client.get(f"/go/tool/calc-concrete/?from={self.post.pk}", HTTP_USER_AGENT=BROWSER)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/calc/concrete/")
        self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
        row = PostToolClick.objects.get()
        self.assertEqual((row.tool, row.post_id, row.clicks), ("calc-concrete", self.post.pk, 1))
        self.client.get(f"/go/tool/calc-concrete/?from={self.post.pk}", HTTP_USER_AGENT=BROWSER)
        self.assertEqual(PostToolClick.objects.get().clicks, 2)

    def test_app_goes_to_the_app_store(self):
        response = self.client.get("/go/tool/app/?from=999999", HTTP_USER_AGENT=BROWSER)
        self.assertEqual(response["Location"], post_tools.APP_STORE_URL)
        self.assertIsNone(PostToolClick.objects.get().post_id)  # 없는 글 번호는 기록하지 않는다

    def test_bots_owner_and_unknown_keys_are_not_counted(self):
        self.client.get("/go/tool/calc/", HTTP_USER_AGENT="Googlebot/2.1 (+http://www.google.com/bot.html)")
        self.client.get("/go/tool/calc/")  # 브라우저 정보 없음
        boss = User.objects.create_user("boss", "", "pw", is_staff=True, is_superuser=True)
        self.client.force_login(boss)
        self.client.get("/go/tool/calc/", HTTP_USER_AGENT=BROWSER)
        self.assertEqual(PostToolClick.objects.count(), 0)
        self.assertEqual(self.client.get("/go/tool/nope/").status_code, 404)
        self.assertEqual(self.client.post("/go/tool/calc/").status_code, 405)

    def test_robots_keeps_crawlers_off_the_counter(self):
        self.assertIn("Disallow: /go/", self.client.get("/robots.txt").content.decode())

    def test_owner_sees_the_clicks_on_the_marketing_page(self):
        today = timezone.localdate()
        PostToolClick.objects.create(day=today, tool="app", post_id=self.post.pk, clicks=3)
        PostToolClick.objects.create(day=today - timedelta(days=20), tool="app", post_id=None, clicks=2)
        PostToolClick.objects.create(day=today - timedelta(days=20), tool="cad", post_id=None, clicks=1)
        boss = User.objects.create_user("boss", "", "pw", is_staff=True, is_superuser=True)
        self.client.force_login(boss)
        html = self.client.get("/dashboard/business-center/hq/marketing/").content.decode()
        self.assertIn("글 → 도구·앱 클릭", html)
        self.assertRegex(html, r"ABCHICKEND Calculator Pro</b></td><td[^>]*>3</td><td[^>]*>5</td>")
        self.assertRegex(html, r"ABCHICKEND CAD</b></td><td[^>]*>0</td><td[^>]*>1</td>")


class CleanerAppTests(TestCase):
    """2026-12-22 수익 엔진: 사진·용량 이야기에는 두 번째 앱(클리너), App Store 캠페인 표시는 토큰이 있을 때만."""

    def test_photo_and_storage_posts_get_the_cleaner(self):
        self.assertIn("cleaner", post_tools.keys_for(fake("현장 사진 정리, 날짜별로 모으는 법")))
        self.assertIn("cleaner", post_tools.keys_for(fake("화면 캡처 프로그램 사용법", tags="스크린샷", category="program")))
        self.assertNotIn("cleaner", post_tools.keys_for(fake("콘크리트 타설 전 확인할 것")))
        item = post_tools.item_for("cleaner")
        self.assertEqual(item["url"], post_tools.CLEANER_STORE_URL)
        self.assertIn("PRO 한 번 구매", item["text"])

    def test_store_campaign_only_with_a_token(self):
        self.assertEqual(post_tools.destination("cleaner", 12), post_tools.CLEANER_STORE_URL)
        with self.settings(APPLE_CAMPAIGN_PROVIDER_TOKEN="118000"):
            self.assertEqual(post_tools.destination("cleaner", 12), post_tools.CLEANER_STORE_URL + "?pt=118000&ct=main-post-12&mt=8")
            self.assertEqual(post_tools.destination("app"), post_tools.APP_STORE_URL + "?pt=118000&ct=main&mt=8")
            self.assertEqual(post_tools.destination("calc"), "/calc/")  # 사이트 안 도구에는 붙이지 않는다
            post = Post.objects.create(title="아이폰 현장 사진 정리", content="<p>본문</p>", category="construction_work", is_published=True)
            response = self.client.get(f"/go/tool/cleaner/?from={post.pk}", HTTP_USER_AGENT=BROWSER)
            self.assertEqual(response["Location"], post_tools.CLEANER_STORE_URL + f"?pt=118000&ct=main-post-{post.pk}&mt=8")
        self.assertEqual(PostToolClick.objects.get().tool, "cleaner")


class CompressorAppTests(TestCase):
    """2026-12-26 앱 홍보: 용량 줄이기 글에는 압축 앱, 콘크리트 압축강도 글에는 내지 않는다."""

    def test_size_posts_get_the_compressor_first(self):
        self.assertEqual(post_tools.keys_for(fake("아이폰 사진 용량 줄이는 법, 접수 사이트 200KB 맞추기", category="realestate")),
                         ["compressor", "cleaner"])
        self.assertIn("compressor", post_tools.keys_for(fake("동영상 압축해서 메일로 보내기")))

    def test_concrete_strength_posts_do_not(self):
        self.assertNotIn("compressor", post_tools.keys_for(fake("콘크리트 압축강도 시험 결과 읽는 법", tags="압축강도, 레미콘")))

    def test_every_app_has_a_box(self):
        for key in ("app", "pdf", "notes", "compressor", "cleaner", "camera", "chess", "hangul"):
            item = post_tools.item_for(key)
            self.assertTrue(item["title"].startswith("ABCHICKEND "), key)
            self.assertRegex(item["url"], r"^https://apps\.apple\.com/app/id\d{10}$")
        self.assertEqual(post_tools.item_for("english")["title"], "ABCD English")
        self.assertEqual(post_tools.item_for("english")["url"], "https://apps.apple.com/app/id6852311258")

    def test_pdf_and_notes_apps_only_with_their_own_words(self):
        self.assertIn("pdf", post_tools.keys_for(fake("아이패드 PDF 서명하는 법", category="realestate")))
        self.assertIn("notes", post_tools.keys_for(fake("필기 앱 고르는 법", category="realestate")))
        self.assertEqual(post_tools.keys_for(fake("PDF 뷰어 추천", category="realestate")), ["pc-pdf"])
        self.assertNotIn("notes", post_tools.keys_for(fake("노트북 고르는 법", category="realestate")))
