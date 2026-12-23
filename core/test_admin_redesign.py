"""2026-12-08 관리 화면 새 디자인: 관리 홈, 글 여러 개 한 번에 처리, 자동글 화면, AI 사용량."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from core import admin_home_views
from core.models import AIAutoKeywordQueue, AIAutoWriterSetting, GeminiUsageLog, Post, VisitLog


class AdminTestCase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("boss", "boss@example.test", "pw", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)


class AdminHomeTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        for number in range(7):
            Post.objects.create(title=f"공개 글 {number}", content="본문", category="bim", is_published=True, views=number * 10)
        Post.objects.create(title="검토 통과 초안", content="본문", category="bim", is_published=False, ai_review_passed=True)
        Post.objects.create(title="그냥 초안", content="본문", category="bim", is_published=False)
        now = timezone.now()
        VisitLog.objects.create(path="/", visitor_key="a")
        VisitLog.objects.create(path="/", visitor_key="a")
        VisitLog.objects.create(path="/", visitor_key="b")
        VisitLog.objects.create(path="/", visitor_key="robot", is_bot=True)
        old = VisitLog.objects.create(path="/", visitor_key="c")
        VisitLog.objects.filter(pk=old.pk).update(created_at=now - timedelta(days=10))
        GeminiUsageLog.objects.create(feature="ai_post_body", model="gpt-6-luna", total_tokens=100)
        GeminiUsageLog.objects.create(feature="ai_factcheck", model="gemini-2.5-flash-lite", total_tokens=50)
        GeminiUsageLog.objects.create(feature="ai_headline", model="gemini-2.5-flash", is_success=False)

    def test_numbers_on_the_home(self):
        response = self.client.get("/dashboard/home/")
        self.assertEqual(response.status_code, 200)
        context = response.context
        self.assertEqual(context["today_visits"], 3)
        self.assertEqual(context["today_visitors"], 2)
        self.assertEqual(context["week_visitors"], 2)
        self.assertEqual(context["month_visitors"], 3)
        self.assertEqual(context["totals"]["published"], 7)
        self.assertEqual(context["totals"]["drafts"], 2)
        self.assertEqual(context["ai_month"], {"calls": 3, "gpt": 1, "gemini": 2, "failures": 1})
        self.assertEqual([post.title for post in context["top_posts"]][:2], ["공개 글 6", "공개 글 5"])
        self.assertEqual(len(context["week_rows"]), 7)
        self.assertTrue(context["week_rows"][-1]["is_today"])

    def test_todo_list_says_what_needs_a_look(self):
        AIAutoKeywordQueue.objects.create(category="bim", keyword="대기 키워드", status="waiting", order=1)
        html = self.client.get("/dashboard/home/").content.decode()
        self.assertIn("시간별 자동글이 꺼져 있습니다", html)
        self.assertIn("대기 키워드 1개", html)
        self.assertIn("검토 통과 초안 1개", html)
        self.assertIn("오늘 AI 호출 실패 1회", html)

    def test_nothing_to_do(self):
        Post.objects.filter(ai_review_passed=True).update(ai_review_passed=None)
        GeminiUsageLog.objects.filter(is_success=False).delete()
        setting = AIAutoWriterSetting.load()
        setting.is_enabled = True
        setting.save()
        AIAutoKeywordQueue.objects.create(category="bim", keyword="대기 키워드", status="waiting", order=1)
        with patch.object(admin_home_views, "published_health", return_value=None):  # 글 점검은 test_post_health
            html = self.client.get("/dashboard/home/").content.decode()
        self.assertIn("지금 확인할 일이 없습니다.", html)

    def test_home_does_not_read_each_post_again(self):
        with CaptureQueriesContext(connection) as queries:
            self.client.get("/dashboard/home/")
        per_post = [q["sql"] for q in queries.captured_queries if 'WHERE "core_post"."id" =' in q["sql"]]
        self.assertEqual(per_post, [])
        self.assertLess(len(queries.captured_queries), 25)

    def test_only_staff_can_open_it(self):
        self.client.logout()
        self.assertEqual(self.client.get("/dashboard/home/").status_code, 302)
        User.objects.create_user("member", "", "pw")
        self.client.login(username="member", password="pw")
        self.assertEqual(self.client.get("/dashboard/home/").status_code, 302)

    def test_account_menu_goes_straight_to_the_admin_home(self):
        html = self.client.get("/about/").content.decode()
        self.assertIn('<a class="cbl-acct-link" href="/dashboard/home/" data-prerender-on-open>홈페이지 관리</a>', html)
        self.assertNotIn('id="manageModal"', html)
        self.assertNotIn("홈페이지 관리 팝업은 없앴다", html)  # 템플릿 주석이 화면에 새지 않는다
        # 관리 홈은 가벼운 모드에서 시작하고 영상 도구는 클릭할 때 원래 모달을 연다.
        home = self.client.get("/dashboard/home/").content.decode()
        self.assertIn('href="/dashboard/videos/"', home)  # 영상은 글과 따로 '영상 관리'에서
        self.assertNotIn('id="videoUploadChoiceModal"', home)
        video = self.client.get("/dashboard/home/?video=1")
        self.assertEqual(video.status_code, 200)
        self.assertTrue(video.context["open_video_choice"])
        self.assertContains(video, 'id="videoUploadChoiceModal"')
        self.assertContains(video, 'id="videoPostUploadModal"')
        self.assertContains(video, 'id="chickenBananaCutModal"')

    def test_account_menu_prerenders_the_admin_home(self):
        # 계정 메뉴에 손이 가면 관리 홈을 미리 그려 둔다(미국 서버라 열 때마다 1초 가까이 걸렸다).
        html = self.client.get("/about/").content.decode()
        self.assertIn('accountMenuButton.addEventListener("pointerenter", prerenderAccountMenuPage);', html)
        self.assertIn('if (accountDropdown.classList.toggle("active")) prerenderAccountMenuPage();', html)
        self.assertIn('rules.type = "speculationrules";', html)
        self.assertEqual(html.count("data-prerender-on-open"), 2)  # 링크 하나 + 스크립트가 찾는 이름
        self.client.logout()
        self.assertNotIn("data-prerender-on-open>", self.client.get("/about/").content.decode())

    def test_ai_post_page_opens_from_the_admin_screens(self):
        # 2026-12-08: 자동글 생성은 팝업이 아니라 관리 화면 안 페이지다.
        home = self.client.get("/dashboard/home/").content.decode()
        # 왼쪽 메뉴 하나, 관리 홈 머리글 버튼 하나
        self.assertEqual(home.count('href="/dashboard/ai-post/"'), 2)
        # 글 목록: 왼쪽 메뉴 하나. 2026-12-23부터 관리 화면은 방문자용 머리글(프로필 메뉴) 대신 관리 머리글을 쓴다.
        dashboard = self.client.get("/dashboard/").content.decode()
        self.assertEqual(dashboard.count('href="/dashboard/ai-post/"'), 1)
        self.assertIn('class="site-header adm-topbar"', dashboard)
        self.assertNotIn('<header class="site-header cbl-header-v7">', dashboard)
        self.assertNotIn('<footer class="cbl-footer-v5">', dashboard)
        self.assertIn('class="site-header adm-topbar"', home)
        for url in ("/dashboard/home/", "/dashboard/", "/about/"):
            html = self.client.get(url).content.decode()
            self.assertNotIn("aiPostModal", html, url)
            self.assertNotIn("openAiPostModal", html, url)
        for old_url in ("/ai-post/generate/", "/dashboard/ai-fallback-topics/"):
            self.assertEqual(self.client.get(old_url).status_code, 404, old_url)


class RecentFailureTests(TestCase):
    def test_only_the_last_seven_days_count(self):
        now = timezone.now()
        AIAutoKeywordQueue.objects.create(category="bim", keyword="오늘", status="failed", finished_at=now)
        old = AIAutoKeywordQueue.objects.create(category="bim", keyword="예전", status="failed", finished_at=now - timedelta(days=30))
        undated = AIAutoKeywordQueue.objects.create(category="bim", keyword="시각 없음", status="failed")
        AIAutoKeywordQueue.objects.filter(pk=undated.pk).update(created_at=now - timedelta(days=30))
        AIAutoKeywordQueue.objects.create(category="bim", keyword="완료", status="done", finished_at=now)
        self.assertEqual(admin_home_views.recent_auto_failures(), 1)
        self.assertTrue(AIAutoKeywordQueue.objects.filter(pk=old.pk).exists())


class BulkActionTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        self.public = [
            Post.objects.create(title=f"공개 {n}", content="본문", category="bim", is_published=True) for n in range(3)
        ]
        self.human_draft = Post.objects.create(title="직접 쓴 초안", content="본문", category="bim", is_published=False)
        self.ai_drafts = [
            Post.objects.create(title=f"AI 초안 {n}", content="본문", category="bim", is_published=False, ai_review_passed=True)
            for n in range(7)
        ]

    def post(self, action, posts, **extra):
        data = {"action": action, "ids": [post.pk for post in posts], "next": "/dashboard/?status=draft", **extra}
        return self.client.post("/dashboard/posts/bulk/", data)

    def test_unpublish_many(self):
        response = self.post("unpublish", self.public[:2])
        self.assertRedirects(response, "/dashboard/?status=draft", fetch_redirect_response=False)
        self.assertEqual(Post.objects.filter(is_published=True).count(), 1)

    def test_change_category(self):
        self.post("category", self.public, category="construction_work")
        self.assertEqual(Post.objects.filter(category="construction_work").count(), 3)

    def test_category_must_be_a_public_one(self):
        self.post("category", self.public, category="finance")
        self.post("category", self.public, category="")
        self.assertEqual(Post.objects.filter(category="bim", is_published=True).count(), 3)

    def test_publish_does_not_review_passed_ai_posts_again(self):
        # 2026-12-14: 검토 통과 글은 공개할 때 GPT로 다시 검토하지 않는다(비용).
        with patch("core.auto_post_quality.review_saved_post") as reviewed:
            response = self.post("publish", [self.human_draft] + self.ai_drafts)
        reviewed.assert_not_called()
        self.assertEqual(Post.objects.filter(is_published=True, title__startswith="AI 초안").count(), 7)
        self.assertTrue(Post.objects.get(pk=self.human_draft.pk).is_published)
        messages = [str(message) for message in response.wsgi_request._messages]
        self.assertTrue(any("8개 글을 공개했습니다" in message for message in messages), messages)

    def test_publish_reviews_only_failed_ai_posts_and_stops_at_the_limit(self):
        Post.objects.filter(title__startswith="AI 초안").update(ai_review_passed=False)

        def review(post):
            passed = post.title != "AI 초안 6"
            Post.objects.filter(pk=post.pk).update(ai_review_passed=passed)
            post.ai_review_passed = passed
            return passed, "" if passed else "가치 검토 4/10 미달"

        ai_drafts = list(Post.objects.filter(title__startswith="AI 초안").order_by("-created_at"))
        with patch("core.auto_post_quality.review_saved_post", side_effect=review) as reviewed:
            response = self.post("publish", [self.human_draft] + ai_drafts)
        self.assertEqual(reviewed.call_count, 5)
        published = set(Post.objects.filter(is_published=True).values_list("title", flat=True))
        self.assertIn("직접 쓴 초안", published)
        self.assertNotIn("AI 초안 6", published)
        self.assertEqual(Post.objects.filter(is_published=True, title__startswith="AI 초안").count(), 4)
        messages = [str(message) for message in response.wsgi_request._messages]
        self.assertTrue(any("품질 검토를 통과하지 못해 1개" in message for message in messages), messages)
        self.assertTrue(any("남은 2개" in message for message in messages), messages)

    def test_publish_confirm_mentions_review_only_for_failed_drafts(self):
        Post.objects.filter(title="AI 초안 0").update(ai_review_passed=False)
        html = self.client.get("/dashboard/?status=draft").content.decode()
        self.assertNotIn("품질 검토를 한 번 더", html)
        self.assertEqual(html.count("검토를 통과하지 못한 글이라 지금 내용으로 다시 검토합니다."), 1)

    def test_nothing_chosen(self):
        response = self.client.post("/dashboard/posts/bulk/", {"action": "unpublish"})
        self.assertRedirects(response, "/dashboard/", fetch_redirect_response=False)
        self.assertEqual(Post.objects.filter(is_published=True).count(), 3)

    def test_outside_next_is_ignored_and_get_is_refused(self):
        response = self.client.post("/dashboard/posts/bulk/", {"action": "unpublish", "ids": [self.public[0].pk], "next": "https://evil.example/"})
        self.assertRedirects(response, "/dashboard/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/dashboard/posts/bulk/").status_code, 405)

    def test_members_cannot_use_it(self):
        self.client.logout()
        User.objects.create_user("member", "", "pw")
        self.client.login(username="member", password="pw")
        self.post("unpublish", self.public)
        self.assertEqual(Post.objects.filter(is_published=True).count(), 3)

    def test_list_has_the_bulk_form(self):
        html = self.client.get("/dashboard/").content.decode()
        self.assertIn('id="bulkForm"', html)
        self.assertIn(f'name="ids" value="{self.public[0].pk}" form="bulkForm"', html)
        self.assertIn('value="construction_work"', html)
        self.assertNotIn('<option value="finance">', html)


class AutoWriterPageTests(AdminTestCase):
    def setUp(self):
        super().setUp()
        setting = AIAutoWriterSetting.load()
        setting.interval_minutes = 60
        setting.daily_limit = 12
        setting.use_bim = True
        setting.save()
        self.waiting = AIAutoKeywordQueue.objects.create(category="bim", keyword="Revit 시트 정리", status="waiting", order=1)
        self.done = AIAutoKeywordQueue.objects.create(category="bim", keyword="끝난 키워드", status="done", order=0, finished_at=timezone.now())

    def test_remove_one_keyword_keeps_the_settings(self):
        self.client.post("/dashboard/ai-auto-writer/", {"ai_auto_action": "remove_keyword", "queue_id": self.waiting.pk})
        self.assertFalse(AIAutoKeywordQueue.objects.filter(pk=self.waiting.pk).exists())
        setting = AIAutoWriterSetting.load()
        self.assertEqual((setting.interval_minutes, setting.daily_limit, setting.use_bim), (60, 12, True))

    def test_only_waiting_keywords_can_be_removed(self):
        self.client.post("/dashboard/ai-auto-writer/", {"ai_auto_action": "remove_keyword", "queue_id": self.done.pk})
        self.assertTrue(AIAutoKeywordQueue.objects.filter(pk=self.done.pk).exists())

    def test_switch_starts_with_the_form_settings(self):
        self.client.post("/dashboard/ai-auto-writer/", {
            "ai_auto_action": "start", "interval_minutes": "120", "daily_limit": "12",
            "keyword_count_per_category": "5", "use_bim": "on",
        })
        setting = AIAutoWriterSetting.load()
        self.assertTrue(setting.is_enabled)
        self.assertEqual(setting.interval_minutes, 120)

    def test_page_shows_status_and_each_stage_model(self):
        with patch("core.post_body_ai.is_configured", return_value=True):
            response = self.client.get("/dashboard/ai-auto-writer/")
        html = response.content.decode()
        self.assertEqual(response.context["ai_auto_done_today"], 1)
        self.assertIn("자동 생성 꺼짐", html)
        self.assertIn('aria-checked="false"', html)
        self.assertIn("/ 하루 최대 12편", html)
        stages = response.context["ai_auto_stages"]
        self.assertEqual([stage["title"] for stage in stages], ["최근 이슈 조회", "본문 작성", "팩트체크", "가치 검토", "사진"])
        # 2026-12-08부터 모든 단계가 GPT다.
        self.assertEqual({stage["provider"] for stage in stages}, {"GPT"})
        self.assertIn("medium 화질 1536x864", stages[4]["note"])
        self.assertIn('name="queue_id" value="%d"' % self.waiting.pk, html)

    def test_body_stage_says_when_the_gpt_key_is_missing(self):
        with patch("core.post_body_ai.is_configured", return_value=False):
            stages = self.client.get("/dashboard/ai-auto-writer/").context["ai_auto_stages"]
        self.assertEqual(stages[1]["provider"], "GPT")
        self.assertIn("키가 없어 쓰지 못합니다", stages[1]["note"])


class AiUsageModelTableTests(AdminTestCase):
    def test_model_rows_have_input_and_output(self):
        GeminiUsageLog.objects.create(feature="ai_post_body", model="gpt-6-luna", prompt_tokens=4800, output_tokens=2500, total_tokens=7300)
        GeminiUsageLog.objects.create(feature="naver_keyword_search", model="gemini-2.5-flash", prompt_tokens=10, output_tokens=5, total_tokens=40)
        response = self.client.get("/dashboard/gemini-usage/")
        rows = {row["model"]: row for row in response.context["model_rows"]}
        self.assertEqual(rows["gpt-6-luna"]["prompt_fmt"], "4,800")
        self.assertEqual(rows["gpt-6-luna"]["output_fmt"], "2,500")
        cards = {card["key"]: card for card in response.context["provider_cards"]}
        self.assertEqual(cards["openai"]["uses"], "본문 생성")
        self.assertEqual(cards["gemini"]["uses"], "웹 검색")
        self.assertIn("생각하는 토큰", response.content.decode())


class AdminHeaderTests(TestCase):
    """관리 화면은 모두 같은 관리 머리글을 쓰고, 방문자 화면은 그대로다(2026-12-23)."""

    def setUp(self):
        self.staff = User.objects.create_user("staff-head", password="pw", is_staff=True)

    def test_admin_pages_share_the_admin_header(self):
        self.client.force_login(self.staff)
        for url in ("/dashboard/", "/dashboard/home/", "/dashboard/post-check/", "/dashboard/stats/",
                    "/dashboard/ai-auto-writer/", "/dashboard/members/", "/dashboard/gemini-usage/", "/post/add/"):
            html = self.client.get(url).content.decode()
            self.assertEqual(html.count('class="site-header adm-topbar"'), 1, url)
            self.assertNotIn('<header class="site-header cbl-header-v7">', html, url)
            self.assertIn('content="noindex, nofollow"', html, url)

    def test_visitor_pages_keep_the_site_header_and_footer(self):
        html = self.client.get("/").content.decode()
        self.assertIn('<header class="site-header cbl-header-v7">', html)
        self.assertIn('<footer class="cbl-footer-v5">', html)
        self.assertNotIn("adm-topbar", html)
