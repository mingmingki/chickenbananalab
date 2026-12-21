"""검색 유입을 늘리는 주제 선정·글 페이지 기본기 테스트(시즌 키워드, 분야 가중치, 같은 검색어 중복 방지,
관련 글, 구조화 데이터, RSS, IndexNow, 개인정보처리방침 광고 안내)."""

import json
from datetime import date
from unittest import mock

from django.test import TestCase, override_settings

from core import keyword_opportunity, naver_searchad, seasonal_calendar, trending_topics
from core.management.commands import run_ai_auto_writer as writer
from core.models import AIAutoKeywordQueue, AIAutoWriterSetting, Post


def body(topic):
    paragraph = f"<p>{topic}은 기준과 순서를 먼저 정리하면 현장에서 덜 헤맵니다.</p>"
    return "<h2>하나</h2>" + paragraph * 3 + "<h2>둘</h2>" + paragraph * 3 + "<h2>셋</h2>" + paragraph * 3


class SeasonTests(TestCase):
    def test_december_brings_labor_rates_and_exam_dates(self):
        seeds = seasonal_calendar.seasonal_seeds("construction_work", date(2026, 12, 20))
        self.assertIn("시중노임단가", seeds)
        self.assertIn("건축기사 시험일정", seeds)
        self.assertNotIn("장마철 공사 관리", seeds)

    def test_seed_keywords_put_season_first(self):
        seeds = naver_searchad.seed_keywords("program", date(2027, 1, 10))
        self.assertEqual(seeds[0], "연말정산 PDF 합치기")
        self.assertLessEqual(len(seeds), naver_searchad.SEEDS_PER_CATEGORY)

    def test_question_keywords_score_higher_than_head_terms(self):
        head = keyword_opportunity.score({"keyword": "BIM", "monthly": 40000, "competition": "높음", "ad_depth": 15}, docs=2_000_000)
        question = keyword_opportunity.score({"keyword": "공사일보 양식", "monthly": 3000, "competition": "중간", "ad_depth": 6}, docs=3000)
        self.assertGreater(question, head)


class QueueOrderTests(TestCase):
    def test_construction_and_bim_get_more_and_earlier_slots(self):
        topics = {category: [{"keyword": f"{category}-{n}"} for n in range(5)] for category in ("four_d_five_d", "bim", "program")}
        categories = [category for category, _item in writer.queue_order(topics, keyword_count=2)]
        self.assertEqual(categories[0], "bim")
        self.assertEqual(categories.count("bim"), 4)
        self.assertEqual(categories.count("program"), 3)
        self.assertEqual(categories.count("four_d_five_d"), 2)


class TargetKeywordTests(TestCase):
    def setUp(self):
        setting = AIAutoWriterSetting.load()
        for field in writer.AUTO_NAVER_SETTING_FIELDS.values():
            setattr(setting, field, field == "use_bim")
        setting.save()
        self.setting = setting

    def test_topic_aimed_at_a_taken_search_keyword_is_skipped(self):
        Post.objects.create(category="bim", title="레빗 단축키 모음", content="<p>본문</p>", target_keyword="레빗 단축키")
        topics = [
            {"keyword": "레빗 단축키 바꾸는 방법과 자주 쓰는 키", "reason": "검색 수요 · 실무 가이드", "search_keyword": "레빗단축키"},
            {"keyword": "IFC 내보내기 속성 매핑 점검 순서", "reason": "검색 수요 · 실무 가이드", "search_keyword": "IFC 내보내기"},
        ]
        with mock.patch.object(writer, "recommend_keywords_from_news", return_value=topics), \
                mock.patch.object(writer.topic_overlap, "find_overlaps", return_value={}):
            created = writer.refill_auto_queue_from_today_news(self.setting)
        self.assertEqual(created, 1)
        context = json.loads(AIAutoKeywordQueue.objects.get().news_context)
        self.assertEqual(context["search_keyword"], "IFC 내보내기")

    def test_queue_search_keyword_reads_news_context(self):
        item = AIAutoKeywordQueue(news_context=json.dumps({"search_keyword": "공사일보 양식"}))
        self.assertEqual(writer.queue_search_keyword(item), "공사일보 양식")
        self.assertEqual(writer.queue_search_keyword(AIAutoKeywordQueue(news_context="깨진 값")), "")


class PostPageTests(TestCase):
    def make(self, title, **values):
        values.setdefault("category", "bim")
        values.setdefault("is_published", True)
        return Post.objects.create(title=title, content=body(title), **values)

    def test_detail_has_structured_data_related_links_and_article_og(self):
        post = self.make("레빗 패밀리 만드는 순서", tags="레빗,패밀리")
        close = self.make("레빗 패밀리 매개변수 정리하는 법", tags="레빗,패밀리")
        response = self.client.get(post.get_absolute_url())
        self.assertContains(response, '"@type":"BlogPosting"')
        self.assertContains(response, '"@type":"BreadcrumbList"')
        self.assertContains(response, '<meta property="og:type" content="article">')
        self.assertContains(response, "함께 보면 좋은 글")
        self.assertContains(response, close.get_absolute_url())
        self.assertContains(response, 'type="application/rss+xml"')

    def test_reading_box_and_bottom_list_do_not_repeat_posts(self):
        post = self.make("레빗 패밀리 만드는 순서", tags="레빗,패밀리")
        others = [self.make(f"레빗 패밀리 {n}번째 이야기", tags="레빗,패밀리") for n in range(9)]
        html = self.client.get(post.get_absolute_url()).content.decode()
        box = html.split('class="read-next"', 1)[1].split("</aside>", 1)[0]
        bottom = html.split('class="post-related"', 1)[1].split("</nav>", 1)[0]
        in_box = {other.pk for other in others if f">{other.title}<" in box}
        in_bottom = {other.pk for other in others if f">{other.title}<" in bottom}
        self.assertEqual(len(in_box), 3)
        self.assertEqual(len(in_bottom), 4)
        self.assertFalse(in_box & in_bottom)

    def test_rss_lists_published_posts_only(self):
        self.make("공개 글 레빗 단축키")
        self.make("숨긴 초안", is_published=False)
        response = self.client.get("/rss/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "공개 글 레빗 단축키")
        self.assertNotContains(response, "숨긴 초안")

    def test_privacy_page_names_kakao_adfit(self):
        self.assertContains(self.client.get("/privacy/"), "카카오 애드핏")

    def test_html_is_gzipped(self):
        post = self.make("레빗 패밀리 만드는 순서")
        response = self.client.get(post.get_absolute_url(), HTTP_ACCEPT_ENCODING="gzip")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get("Content-Encoding"), "gzip")


class IndexNowTests(TestCase):
    def test_key_file(self):
        from core import indexnow

        self.assertEqual(self.client.get(f"/{indexnow.key()}.txt").content.decode(), indexnow.key())
        self.assertEqual(self.client.get("/0123456789abcdef.txt").status_code, 404)

    @override_settings(DEBUG=True)
    def test_development_server_never_notifies(self):
        from core import indexnow

        self.assertFalse(indexnow._is_public_site())

    def test_publishing_notifies_once(self):
        from core import indexnow

        with mock.patch.object(indexnow, "ENABLED", True), \
                mock.patch.object(indexnow, "_is_public_site", return_value=True), \
                mock.patch.object(indexnow, "submit") as submit, \
                mock.patch.object(indexnow.threading, "Thread") as thread:
            thread.side_effect = lambda target, args, name: mock.Mock(start=lambda: target(*args))
            with self.captureOnCommitCallbacks(execute=True):
                post = Post.objects.create(category="bim", title="초안", content="<p>a</p>", is_published=False)
            submit.assert_not_called()
            with self.captureOnCommitCallbacks(execute=True):
                post.is_published = True
                post.save()
                post.save()
        submit.assert_called_once()


    def test_view_counts_do_not_notify_but_real_changes_do(self):
        from core import indexnow

        post = Post.objects.create(category="bim", title="공개 글", content="<p>a</p>", is_published=True, slug="indexnow-views")
        with mock.patch.object(indexnow, "notify_post") as notify:
            post.views += 1
            post.save(update_fields=["views"])  # 글을 열 때마다 하는 저장
            post.save(update_fields=["ai_review_note", "updated_at"])
            notify.assert_not_called()
            self.client.get(post.get_absolute_url())  # 글 화면을 열어도 알리지 않는다
            notify.assert_not_called()
            post.save(update_fields=["is_published", "updated_at"])  # 공개 예약이 공개할 때
            post.save(update_fields=["content"])
            post.save()
        self.assertEqual(notify.call_count, 3)


class TopicGuardTests(TestCase):
    def test_protective_fraud_topics_are_allowed(self):
        self.assertFalse(trending_topics.has_blocked_word("전세사기 예방을 위한 등기부등본 확인법"))
        self.assertTrue(trending_topics.has_blocked_word("건설사 대표 사기 혐의"))
