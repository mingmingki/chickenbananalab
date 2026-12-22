"""2026-12-22 홍보 고도화: 공유 버튼, 방문 출처, 모든 글 홍보 문구, 오늘 올릴 3개, 페이지 검색엔진 알림."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from core import business_flow as flow
from core import post_share, search_pages, visit_sources
from core.business_flow_models import BusinessPromotion
from core.middleware import VisitLogMiddleware
from core.models import Post, Video, VisitLog
from core.promotion_models import PostShareClick, SearchPing

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 27_0 like Mac OS X) AppleWebKit/605.1.15"
KAKAO_APP = IPHONE + " KAKAOTALK 10.9.0"
KAKAO_PREVIEW = "facebookexternalhit/1.1; kakaotalk-scrap/1.0"
CONTENT = "<p>처음</p><h2>준비물 정리</h2><p>a</p><h2>순서대로 따라 하기</h2><p>b</p><h2>자주 하는 실수</h2><p>c</p>"


def visit(path, user_agent=IPHONE, referer=""):
    request = RequestFactory().get(path, HTTP_USER_AGENT=user_agent, HTTP_REFERER=referer)
    VisitLogMiddleware(lambda request: HttpResponse("x"))(request)
    return VisitLog.objects.order_by("-pk").first()


class VisitSourceTests(TestCase):
    def test_classify(self):
        cases = [
            (("", "", "utm_source=share_web&utm_medium=share"), "share"),
            (("", "", "utm_source=naver&utm_medium=social"), "naver_blog"),
            (("https://www.google.com/", "", ""), "search_google"),
            (("https://m.search.naver.com/search.naver?query=x", "", ""), "search_naver"),
            (("https://blog.naver.com/someone/1", "", ""), "naver_blog"),
            (("https://m.search.daum.net/search?q=x", "", ""), "search_daum"),
            (("https://chatgpt.com/", "", ""), "ai_answer"),
            (("https://www.abchickendblog.com/post/1/", "", ""), "sister_blog"),
            (("https://www.abchickend.com/latest/", "", ""), visit_sources.INTERNAL),
            (("", KAKAO_APP, ""), "kakao"),
            (("", IPHONE, ""), "direct"),
            (("https://unknown.example/", "", ""), "other_site"),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                self.assertEqual(visit_sources.classify(*args), expected)

    def test_kakaotalk_readers_are_people_and_previews_are_bots(self):
        reader = visit("/latest/", KAKAO_APP)
        self.assertFalse(reader.is_bot)
        self.assertEqual(reader.source, "kakao")
        preview = visit("/latest/", KAKAO_PREVIEW)
        self.assertTrue(preview.is_bot)

    def test_utm_tag_is_kept_as_source(self):
        row = visit("/latest/?utm_source=share_copy&utm_medium=share")
        self.assertEqual(row.path, "/latest/")
        self.assertEqual(row.source, "share")

    def test_stats_and_post_ranking(self):
        post = Post.objects.create(title="거푸집 존치기간", category="construction_work", content=CONTENT, is_published=True)
        path = post.get_absolute_url()
        VisitLog.objects.create(path=path, visitor_key="a", source="search_naver")
        VisitLog.objects.create(path=path, visitor_key="b", source="kakao")
        VisitLog.objects.create(path=path, visitor_key="c", referer="https://www.google.com/")  # 예전 기록: referer만
        VisitLog.objects.create(path="/latest/", visitor_key="a", source=visit_sources.INTERNAL)
        VisitLog.objects.create(path=path, visitor_key="d", source="search_google", is_bot=True)
        VisitLog.objects.create(path=path, visitor_key="e", source="direct")
        VisitLog.objects.create(path=path, visitor_key="f", referer="https://www.google.com/")
        stats = visit_sources.source_stats(30, now=timezone.now())
        labels = {row["key"]: row["visitors"] for row in stats["rows"]}
        self.assertEqual(labels, {"search_naver": 1, "search_google": 2, "kakao": 1})
        self.assertEqual(stats["rows"][0]["key"], "search_google")  # 많은 순
        self.assertEqual((stats["direct"], stats["total"], stats["rows"][0]["share"]), (1, 4, 50))
        self.assertEqual(stats["search"], 3)
        ranking = visit_sources.post_ranking(30, now=timezone.now())
        self.assertEqual(ranking[0]["post_id"], post.pk)
        self.assertEqual(ranking[0]["visitors"], 4)
        self.assertEqual(visit_sources.search_visitors_by_post(30, now=timezone.now()), {post.pk: 3})


class ShareButtonTests(TestCase):
    def setUp(self):
        self.post = Post.objects.create(title="공개 글", category="construction_work", content=CONTENT, is_published=True)

    def test_post_page_has_share_buttons(self):
        page = Client().get(self.post.get_absolute_url(), follow=True)
        self.assertContains(page, "data-post-share")
        self.assertContains(page, "카카오톡·문자 공유")
        self.assertContains(page, "share.naver.com")
        self.assertContains(page, "utm_source=share_")

    def test_share_click_counts_people_only(self):
        url = reverse("post_share_click", args=[self.post.pk, "share"])
        self.assertEqual(Client(HTTP_USER_AGENT=IPHONE).post(url).status_code, 204)
        Client(HTTP_USER_AGENT="Googlebot/2.1").post(url)
        self.assertEqual(PostShareClick.objects.get().clicks, 1)
        self.assertEqual(Client().get(url).status_code, 405)
        self.assertEqual(Client(HTTP_USER_AGENT=IPHONE).post(reverse("post_share_click", args=[self.post.pk, "fax"])).status_code, 404)
        hidden = Post.objects.create(title="비공개", content="x", is_published=False)
        self.assertEqual(Client(HTTP_USER_AGENT=IPHONE).post(reverse("post_share_click", args=[hidden.pk, "copy"])).status_code, 404)
        stats = post_share.share_stats(30)
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["top"][0]["post_id"], self.post.pk)


class PromotionCoverageTests(TestCase):
    def setUp(self):
        self.post = Post.objects.create(title="철근 배근 검측 순서", category="construction_work", content=CONTENT,
                                        summary="검측 전에 볼 곳을 순서대로 정리했어요. 사진도 같이 남겨요.", tags="철근, 검측",
                                        is_published=True)

    def blog_rows(self, sql, params=()):
        if sql.startswith("SELECT id FROM core_post"):
            return [(7,)]
        if params and params[0] == 7:
            return [("블로그 글", "블로그 요약이에요.", "여행", 30, "blog-post", "<h2>가는 길</h2><h2>주차</h2>", "2026-12-20 01:00:00")]
        return []

    def test_promo_text_uses_headings_and_keeps_old_style_without_them(self):
        post = flow.published_post("main", self.post.pk)
        naver = flow.promo_text("naver", post)
        self.assertIn("이 글에서 정리한 것", naver)
        self.assertIn("· 순서대로 따라 하기", naver)
        for channel, limit in flow.PROMO_LIMITS.items():
            self.assertLessEqual(len(flow.promo_text(channel, post)), limit)
        plain = {**post, "content": "<p>소제목 없는 글</p>"}
        self.assertEqual(flow.promo_text("naver", plain), flow.old_promo_text("naver", plain))

    def test_cover_both_sites_retire_hidden_and_refresh_old_texts(self):
        with patch.object(flow, "blog_rows", side_effect=self.blog_rows):
            self.assertEqual(flow.cover_public_posts(), 2)
            self.assertEqual(BusinessPromotion.objects.filter(site="blog", post_id=7).count(), 5)
            main = flow.published_post("main", self.post.pk)
            old = BusinessPromotion.objects.get(site="main", post_id=self.post.pk, channel="naver")
            old.body = flow.old_promo_text("naver", main)
            old.save()
            edited = BusinessPromotion.objects.get(site="main", post_id=self.post.pk, channel="kakao")
            edited.body = "사장님이 고친 문구"
            edited.save()
            self.assertEqual(flow.refresh_old_texts(), 1)
            old.refresh_from_db()
            edited.refresh_from_db()
            self.assertIn("이 글에서 정리한 것", old.body)
            self.assertEqual(edited.body, "사장님이 고친 문구")
            Post.objects.filter(pk=self.post.pk).update(is_published=False)
            self.assertEqual(flow.retire_hidden_posts(), 5)
        self.assertFalse(BusinessPromotion.objects.filter(site="main", state="draft").exists())

    def test_today_picks_mix_sites_and_skip_recently_posted(self):
        with patch.object(flow, "blog_rows", side_effect=self.blog_rows):
            flow.cover_public_posts()
            picks = flow.today_picks()
            self.assertEqual({pick["site"] for pick in picks}, {"main", "blog"})
            self.assertEqual(picks, flow.today_picks())  # 같은 날에는 같은 글
            BusinessPromotion.objects.filter(site="main").update(state="posted", posted_at=timezone.now())
            BusinessPromotion.objects.filter(site="main", channel="naver").update(state="draft")
            self.assertEqual([pick["site"] for pick in flow.today_picks()], ["blog"])

    def test_open_links_only_open_writing_pages(self):
        with patch.object(flow, "blog_rows", side_effect=self.blog_rows):
            flow.cover_public_posts()
        threads = BusinessPromotion.objects.get(site="main", post_id=self.post.pk, channel="threads")
        labels = [label for label, _url in flow.open_links(threads)]
        self.assertEqual(labels, ["스레드에 쓰기", "X에 쓰기"])
        self.assertTrue(flow.open_links(threads)[0][1].startswith("https://www.threads.net/intent/post?text="))
        self.assertEqual(flow.open_links(BusinessPromotion.objects.get(site="main", post_id=self.post.pk, channel="kakao")), [])


class PromotionPagesTests(TestCase):
    def setUp(self):
        owner = get_user_model().objects.create_superuser("promo-owner", "promo-owner@example.com", "pw")
        self.client.force_login(owner)
        post = Post.objects.create(title="공개 글", category="construction_work", content=CONTENT, summary="요약이에요.", is_published=True)
        flow.create_promotions("main", post.pk, flow.published_post("main", post.pk))

    def test_promotions_page_shows_picks_sources_and_open_buttons(self):
        page = self.client.get(reverse("business_promotions"))
        self.assertContains(page, "오늘 올릴 홍보")
        self.assertContains(page, "어디서 들어왔나")
        self.assertContains(page, "복사하고 스레드에 쓰기")
        self.assertContains(page, "휴대폰 공유 창")

    def test_hq_marketing_shows_sources(self):
        self.assertContains(self.client.get(reverse("business_hq_marketing")), "어디서 들어왔나")


class SearchPagesTests(TestCase):
    def test_sends_only_changed_pages(self):
        with patch.object(search_pages.indexnow, "ENABLED", True), \
                patch.object(search_pages.indexnow, "_is_public_site", return_value=True), \
                patch.object(search_pages.indexnow, "submit") as submit:
            first = search_pages.notify_changed_pages()
            urls = submit.call_args.args[0]
            self.assertTrue(any("/calc/" in url for url in urls))
            self.assertTrue(any("/tools/forms/" in url for url in urls))
            self.assertTrue(any(url.endswith("/about/") for url in urls))
            self.assertEqual(first["pages_changed"], len(urls))
            self.assertEqual(SearchPing.objects.count(), len(urls))
            submit.reset_mock()
            self.assertEqual(search_pages.notify_changed_pages()["pages_changed"], 0)
            submit.assert_not_called()

    def test_nothing_is_recorded_when_sending_is_off(self):
        self.assertEqual(search_pages.notify_changed_pages()["sent"], False)
        self.assertFalse(SearchPing.objects.exists())
