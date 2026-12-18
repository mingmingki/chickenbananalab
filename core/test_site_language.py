import json
import re

from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.utils import translation

from .middleware import SiteLanguageMiddleware
from .models import Post
from .site_language import EN_PATTERNS, EN_TEXT, LANG_COOKIE, has_hangul


def _table(html):
    match = re.search(r'<script id="cbl-lang-table" type="application/json">(.*?)</script>', html, re.S)
    return json.loads(match.group(1)) if match else None


class SiteLanguageSwitchTests(TestCase):
    def test_korean_is_the_default_and_sends_no_english_table(self):
        response = self.client.get("/")
        html = response.content.decode()
        self.assertIn('<html lang="ko">', html)
        self.assertIn("data-cbl-lang-switch", html)
        self.assertIn('data-lang="ko" lang="ko" aria-pressed="true"', html)
        self.assertIn('data-lang="en" lang="en" aria-pressed="false"', html)
        self.assertNotIn("cbl-lang-table", html)
        self.assertNotIn("is-en", html.split("data-cbl-lang-switch")[0][-200:])
        self.assertIn("Cookie", response.headers.get("Vary", ""))
        self.assertNotEqual(response.headers.get("Content-Language"), "en")

    def test_english_cookie_sends_the_table_and_marks_the_page_english(self):
        self.client.cookies[LANG_COOKIE] = "en"
        response = self.client.get("/")
        html = response.content.decode()
        self.assertIn('<html lang="en">', html)
        self.assertIn('class="cbl-lang-switch is-en"', html)
        self.assertIn('data-lang="en" lang="en" aria-pressed="true"', html)
        self.assertEqual(response.headers.get("Content-Language"), "en")
        table = _table(html)
        self.assertIsNotNone(table)
        self.assertEqual(table["text"]["회원가입"], "Sign up")
        self.assertEqual(table["text"]["로그인"], "Log in")
        # The Korean page text itself is unchanged; the browser swaps it.
        self.assertIn(">로그인</a>", html)

    def test_unknown_cookie_value_falls_back_to_korean(self):
        self.client.cookies[LANG_COOKIE] = "fr"
        html = self.client.get("/").content.decode()
        self.assertIn('<html lang="ko">', html)
        self.assertNotIn("cbl-lang-table", html)

    def test_switch_is_on_every_main_page(self):
        for path in ("/", "/latest/", "/about/", "/contact/", "/program/download/", "/community/"):
            html = self.client.get(path).content.decode()
            self.assertIn("data-cbl-lang-switch", html, path)

    def test_middleware_turns_on_django_english_only_for_that_request(self):
        seen = {}

        def view(request):
            seen["lang"] = translation.get_language()
            seen["site_lang"] = request.site_lang
            return HttpResponse("ok")

        middleware = SiteLanguageMiddleware(view)
        factory = RequestFactory()
        before = translation.get_language()

        request = factory.get("/")
        request.COOKIES[LANG_COOKIE] = "en"
        middleware(request)
        self.assertEqual(seen, {"lang": "en", "site_lang": "en"})
        self.assertEqual(translation.get_language(), before)

        middleware(factory.get("/"))
        self.assertEqual(seen["site_lang"], "ko")
        self.assertNotEqual(seen["lang"], "en")

    def test_post_in_english_mode_offers_google_translate(self):
        post = Post.objects.create(title="먹매김 순서", content="<p>본문</p>", is_published=True, category="construction_work")
        url = post.get_absolute_url() if hasattr(post, "get_absolute_url") else f"/post/{post.pk}/"
        html_ko = self.client.get(url, follow=True).content.decode()
        self.assertNotIn("cbl-en-read-note\"", html_ko)
        self.client.cookies[LANG_COOKIE] = "en"
        html_en = self.client.get(url, follow=True).content.decode()
        self.assertIn('class="cbl-en-read-note"', html_en)
        self.assertIn("https://translate.google.com/translate?sl=ko&amp;tl=en&amp;u=https%3A%2F%2F", html_en)

    def test_policy_pages_say_korean_is_official_in_english_mode(self):
        self.client.cookies[LANG_COOKIE] = "en"
        for path in ("/privacy/", "/terms/"):
            html = self.client.get(path).content.decode()
            self.assertIn("the Korean version is the official one", html, path)


class EnglishTableTests(TestCase):
    def test_keys_are_korean_and_values_are_not(self):
        allowed_korean_values = set()
        for key, value in EN_TEXT.items():
            self.assertTrue(has_hangul(key), key)
            self.assertEqual(key, " ".join(key.split()), f"key must be whitespace-squeezed: {key!r}")
            if has_hangul(value):
                allowed_korean_values.add(key)
        self.assertEqual(allowed_korean_values, set())

    def test_patterns_compile_and_translate_examples(self):
        compiled = [(re.compile(p), r) for p, r in EN_PATTERNS]
        examples = {
            "73회 다운로드": "$1 downloads",
            "2026년 12월": "@2 $1",
            "12월 18일 일정": "Events on @1 $2",
            "사업자등록번호 327-18-03227": "Business registration no. $1",
            "· 등록일 2026.12.18 02:27 · 수정일 2026.12.18 04:08 · 조회수 12": "· Published $1 · Updated $2 · Views $3",
        }
        for text, expected in examples.items():
            first = next((r for p, r in compiled if p.search(text)), None)
            self.assertEqual(first, expected, text)

    def test_page_script_is_in_the_head_before_the_body(self):
        self.client.cookies[LANG_COOKIE] = "en"
        html = self.client.get("/").content.decode()
        self.assertLess(html.index("cbl-lang-table"), html.index("<body"))
        self.assertIn("new MutationObserver", html)
