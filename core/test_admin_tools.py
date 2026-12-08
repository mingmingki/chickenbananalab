"""관리 도구 정리(2026-12): 추천 키워드 품질, 글 목록 검색·필터, 공통 관리 메뉴."""

import gc
import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from core import gemini_usage, keyword_quality, naver_news
from core.models import AIAutoKeywordQueue, AIFallbackTopic, Post


class GeminiClientStaysOpenTests(SimpleTestCase):
    """trending_topics·auto_post_quality가 get_gemini_client().models.generate_content(...)로
    부르면 Client가 바로 수거되면서 연결이 닫혀, 2026-12-02 호출이 모두
    "Cannot send a request, as the client has been closed."로 실패했다."""

    def test_models_keeps_its_client_alive(self):
        from google import genai

        gemini_usage.install_gemini_usage_tracking()
        models = genai.Client(api_key="test-key").models
        gc.collect()
        self.assertFalse(models._inner._api_client._httpx_client.is_closed)

    def test_keyword_search_and_value_review_calls_are_labelled(self):
        def _fetch_group():
            return gemini_usage._infer_call_context()["feature"]

        def review_post_value():
            return gemini_usage._infer_call_context()["feature"]

        self.assertEqual(_fetch_group(), "naver_keyword_search")
        self.assertEqual(review_post_value(), "ai_factcheck")


class KeywordQualityTests(SimpleTestCase):
    def test_korean_topics_with_product_names_pass(self):
        for keyword in [
            "Revit 파라미터 일괄 수정, Dynamo와 Python으로 업무 효율 높이기",
            "주택도시기금 활용법: 디딤돌대출, 버팀목대출 조건 및 신청 절차",
            "전세사기 예방을 위해 계약 전 확인할 서류",
        ]:
            self.assertTrue(keyword_quality.is_usable_keyword(keyword), keyword)

    def test_english_titles_headlines_and_sensitive_news_fail(self):
        # 2026-12-07 운영 대기열·실패 목록에 실제로 있던 문구
        for keyword in [
            "Did the user ask for this? Securing AI agents against intent",
            "How Cloudflare WAF protects against ruby2shell (CVE-2026-132",
            "IFC 4.4 Integration Plan for ISO voting results",
            '[속보] "더불어근저당이냐, 꼼수에 감탄" 국힘, 李대통령 부동산 거래',
            "건설현장 추락 예방 공모전 16점 선정…수상 영상 전국 현장 배포",
            "경북, 가족친화 사회 조성과 청년농업인 미래 경쟁력 강화…기관 협력·..",
            "아파트 공사장 추락 사고로 작업자 숨져",
        ]:
            self.assertFalse(keyword_quality.is_usable_keyword(keyword), keyword)

    def test_source_kind_reads_items_and_saved_context(self):
        self.assertEqual(keyword_quality.source_kind({"reason": "웹 검색 이슈 · 국토부 발표"}), "trend")
        self.assertEqual(keyword_quality.source_kind({"reason": "검색 수요 · 네이버에서 꾸준히 찾는 주제"}), "demand")
        self.assertEqual(keyword_quality.source_kind({"reason": "x", "fallback_topic_id": 3}), "approved")
        self.assertEqual(keyword_quality.source_kind(json.dumps({"reason": "승인 글감", "topic_id": 3})), "approved")
        self.assertEqual(keyword_quality.source_kind({"reason": "네이버 뉴스 · 오늘 기사"}), "news")
        self.assertEqual(keyword_quality.source_kind({"reason": "공식자료 · Cloudflare · 최근 글"}), "overseas")
        self.assertEqual(keyword_quality.source_kind({"reason": "기본 추천 글감 · 바로 생성 가능"}), "static")
        self.assertEqual(keyword_quality.monthly_searches({"reason": "웹 검색 이슈 · x · 네이버 월 검색 12,300회 (공사일보)"}), 12300)

    def test_failure_text_is_readable_and_hides_keys(self):
        self.assertIn("크레딧", keyword_quality.friendly_failure(
            "429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'Your prepayment credits are depleted'}}"
        ))
        text = keyword_quality.friendly_failure("boom sk-proj-abcdefghijklmnop leaked")
        self.assertNotIn("sk-proj", text)


def _item(keyword, reason, **extra):
    return {"keyword": keyword, "reason": reason, "source": "", "source_url": "", **extra}


class RecommendationOrderTests(TestCase):
    def test_approved_topics_and_clean_news_come_before_fixed_topics(self):
        AIFallbackTopic.objects.create(
            category="bim", title="Revit 일람표에 공유 매개변수 값이 비어 나올 때 확인 순서", status=AIFallbackTopic.STATUS_APPROVED,
        )
        older_layers = [
            _item("How Cloudflare WAF protects against ruby2shell", "공식자료 · Cloudflare · 최근 글"),
            _item("[속보] BIM 의무화 확대…업계 촉각", "네이버 뉴스 · 오늘 기사 · 본문 생성 전 팩트체크"),
            _item("공공 BIM 납품 기준 개정안의 주요 변경 사항", "네이버 뉴스 · 최근 기사 · 본문 생성 전 팩트체크"),
            _item("BIM 모델 검토 체크리스트", "기본 추천 글감 · 바로 생성 가능"),
        ]
        with patch("core.trending_topics.trending_topic_items", return_value=[]), \
                patch.object(naver_news, "_CBL_V30_PREVIOUS_RECOMMEND", return_value=older_layers):
            result = naver_news.recommend_keywords_from_news("bim")

        self.assertEqual([item["keyword"] for item in result], [
            "Revit 일람표에 공유 매개변수 값이 비어 나올 때 확인 순서",
            "공공 BIM 납품 기준 개정안의 주요 변경 사항",
            "BIM 모델 검토 체크리스트",
        ])

    def test_web_search_topics_lead(self):
        trend = _item("공사일보 양식 바뀐 항목과 기성 증빙에 남길 것", "웹 검색 이슈 · 국토부 고시 · 네이버 월 검색 2,400회 (공사일보 양식)")
        with patch("core.trending_topics.trending_topic_items", return_value=[trend]), \
                patch.object(naver_news, "_CBL_V30_PREVIOUS_RECOMMEND", return_value=[]):
            result = naver_news.recommend_keywords_from_news("construction_work")
        self.assertEqual(result[0]["keyword"], trend["keyword"])


class AdminPagesTestCase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("boss", "boss@example.test", "pw", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)


class AutoWriterQueueTests(AdminPagesTestCase):
    def test_queue_shows_where_each_keyword_came_from(self):
        trend = _item("공사일보 양식 바뀐 항목과 기성 증빙에 남길 것", "웹 검색 이슈 · 국토부 고시 · 네이버 월 검색 2,400회 (공사일보 양식)")
        AIAutoKeywordQueue.objects.create(
            category="construction_work", keyword=trend["keyword"], reason=trend["reason"],
            news_context=json.dumps(trend, ensure_ascii=False), status="waiting", order=1,
        )
        AIAutoKeywordQueue.objects.create(
            category="bim", keyword="Revit 시트 번호 일괄 변경", reason="승인 글감",
            news_context=json.dumps({"reason": "승인 글감", "topic_id": 9}, ensure_ascii=False), status="waiting", order=2,
        )
        AIAutoKeywordQueue.objects.create(
            category="bim", keyword="실패한 키워드", status="failed", order=3,
            error_message="Error code: 401 - Incorrect API key provided: sk-proj-abcdefghijklmnop",
        )
        html = self.client.get("/dashboard/ai-auto-writer/").content.decode()

        self.assertIn("최신 이슈", html)
        self.assertIn("네이버 월 2,400회 검색", html)
        self.assertIn("승인 글감", html)
        self.assertNotIn("관련 뉴스:", html)
        self.assertIn("API 키가 맞지 않아", html)
        self.assertNotIn("sk-proj", html)


    def test_opening_the_page_starts_the_keyword_search_in_advance(self):
        with patch("core.trending_topics.warm_up") as warm_up:
            self.client.get("/dashboard/ai-auto-writer/")
        warm_up.assert_called_once_with()


class PostListTests(AdminPagesTestCase):
    def setUp(self):
        super().setUp()
        for number in range(32):
            Post.objects.create(title=f"공개 글 {number}", content="본문", category="bim", is_published=True)
        Post.objects.create(title="Dynamo 초안", content="본문", category="dynamo_automation", is_published=False, ai_review_passed=True)
        Post.objects.create(title="건설 초안", content="본문", category="construction_work", is_published=False)

    def test_list_is_split_into_pages(self):
        response = self.client.get("/dashboard/")
        self.assertEqual(len(response.context["posts"]), 30)
        self.assertEqual(response.context["page"].paginator.num_pages, 2)

    def test_status_search_and_category_filters(self):
        self.assertEqual(self.client.get("/dashboard/?status=draft").context["page"].paginator.count, 2)
        self.assertEqual(
            [post.title for post in self.client.get("/dashboard/?status=review_passed").context["posts"]],
            ["Dynamo 초안"],
        )
        self.assertEqual(
            [post.title for post in self.client.get("/dashboard/?q=건설").context["posts"]],
            ["건설 초안"],
        )
        self.assertEqual(self.client.get("/dashboard/?category=bim").context["page"].paginator.count, 32)

    def test_unpublish_from_the_list_returns_to_the_same_list(self):
        post = Post.objects.filter(is_published=True).first()
        response = self.client.post(f"/post/{post.pk}/unpublish/", {"next": "/dashboard/?status=published&page=2"})
        self.assertRedirects(response, "/dashboard/?status=published&page=2", fetch_redirect_response=False)
        post.refresh_from_db()
        self.assertFalse(post.is_published)

    def test_next_outside_the_list_is_ignored(self):
        post = Post.objects.filter(is_published=True).first()
        response = self.client.post(f"/post/{post.pk}/unpublish/", {"next": "https://evil.example/"})
        self.assertRedirects(response, reverse("post_detail", kwargs={"pk": post.pk}), fetch_redirect_response=False)


class AdminNavTests(AdminPagesTestCase):
    def test_every_admin_page_has_the_shared_menu_with_its_tab_active(self):
        pages = {
            "/dashboard/home/": "관리 홈",
            "/dashboard/": "글 목록",
            "/dashboard/stats/": "사이트 통계",
            "/dashboard/gemini-usage/": "AI 사용량",
            "/dashboard/ai-fallback-topics/": "AI 글감",
            "/dashboard/members/": "회원 관리",
            "/dashboard/ai-auto-writer/": "시간별 자동글",
            "/experience-vault/": "경험창고",
            "/post/add/": "새 글 쓰기",
        }
        for path, label in pages.items():
            html = self.client.get(path).content.decode()
            self.assertIn('class="adm-side"', html, path)
            self.assertRegex(html, r'class="is-active" aria-current="page">' + label + "</a>", path)
            self.assertEqual(html.count('aria-current="page"'), 1, path)

    def test_manage_popup_is_grouped(self):
        html = self.client.get("/about/").content.decode()
        for heading in ("<h3>글 쓰기</h3>", "<h3>글감·AI</h3>", "<h3>운영</h3>"):
            self.assertIn(heading, html)
        self.assertNotIn("<strong>홈페이지 보기</strong>", html)


class GeminiUsagePageTests(AdminPagesTestCase):
    def test_page_opens_when_every_call_in_the_period_failed(self):
        # 2026-12-07 운영: 최근 30일 호출 4건이 모두 실패(토큰 0)라 0으로 나누어 500이 났다.
        from core.models import GeminiUsageLog

        GeminiUsageLog.objects.create(feature="other", model="gemini-2.5-flash", is_success=False, error_type="RuntimeError")
        response = self.client.get("/dashboard/gemini-usage/")
        self.assertEqual(response.status_code, 200)


class AiUsagePageTests(AdminPagesTestCase):
    """2026-12-08 자동글 본문을 GPT로 바꾼 뒤, 사용량 화면이 Gemini와 GPT를 함께 보여 준다."""

    def setUp(self):
        super().setUp()
        from core.models import GeminiUsageLog

        GeminiUsageLog.objects.create(feature="ai_post_body", model="gpt-6-luna", prompt_tokens=4800, output_tokens=2500, total_tokens=7300)
        GeminiUsageLog.objects.create(feature="ai_factcheck", model="gemini-2.5-flash-lite", total_tokens=1200)
        GeminiUsageLog.objects.create(feature="ai_headline", model="gemini-2.5-flash", total_tokens=800, is_success=False)

    def test_models_are_split_by_service(self):
        from core.gemini_usage_views import provider_of

        self.assertEqual(provider_of("gpt-6-luna"), "openai")
        self.assertEqual(provider_of("GPT-6.2-sol"), "openai")
        self.assertEqual(provider_of("gemini-2.5-flash"), "gemini")
        self.assertEqual(provider_of(""), "gemini")

    def test_page_shows_this_month_for_each_service(self):
        response = self.client.get("/dashboard/gemini-usage/")

        self.assertContains(response, "<h1>AI 사용량</h1>", html=False)
        cards = {card["key"]: card for card in response.context["provider_cards"]}
        self.assertEqual((cards["openai"]["calls"], cards["openai"]["total"]), (1, 7300))
        self.assertEqual((cards["gemini"]["calls"], cards["gemini"]["total"], cards["gemini"]["failures"]), (2, 2000, 1))
        models = {row["model"]: row["provider"] for row in response.context["model_rows"]}
        self.assertEqual(models, {"gpt-6-luna": "GPT", "gemini-2.5-flash-lite": "Gemini", "gemini-2.5-flash": "Gemini"})

    def test_service_filter(self):
        gpt = self.client.get("/dashboard/gemini-usage/?provider=openai").context
        self.assertEqual([log.model for log in gpt["page_obj"].object_list], ["gpt-6-luna"])
        self.assertEqual(gpt["filtered_summary"]["total"], 7300)

        gemini = self.client.get("/dashboard/gemini-usage/?provider=gemini").context
        self.assertEqual(sorted(log.model for log in gemini["page_obj"].object_list), ["gemini-2.5-flash", "gemini-2.5-flash-lite"])

        unknown = self.client.get("/dashboard/gemini-usage/?provider=claude").context
        self.assertEqual(unknown["selected_provider"], "")
        self.assertEqual(len(unknown["page_obj"].object_list), 3)
