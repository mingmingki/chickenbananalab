"""2026-12-22 성장 엔진(core/growth_loop.py): 측정 → 판단 → 행동 → 알림."""
import json
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core import business_flow as flow
from core import growth_loop, related_posts
from core.business_flow_models import BusinessPromotion
from core.management.commands import run_ai_auto_writer as writer
from core.models import AIAutoKeywordQueue, AIAutoWriterSetting, Post, VisitLog
from core.promotion_models import GrowthDay

KST = ZoneInfo("Asia/Seoul")
CONTENT = "<p>처음</p><h2>준비물</h2><p>a</p><h2>순서</h2><p>b</p>"


def visits(post, count, days_ago, source="search_naver", prefix="v"):
    for number in range(count):
        row = VisitLog.objects.create(path=post.get_absolute_url(), visitor_key=f"{prefix}{post.pk}-{days_ago}-{number}", source=source)
        VisitLog.objects.filter(pk=row.pk).update(created_at=timezone.now() - timedelta(days=days_ago, hours=1))


class GrowthTestCase(TestCase):
    def setUp(self):
        cache.clear()
        now = timezone.now()
        self.rising = Post.objects.create(title="거푸집 존치기간 계산하는 법", category="construction_work", content=CONTENT,
                                          summary="날씨별 존치기간을 정리했어요.", tags="거푸집,존치기간", is_published=True)
        self.steady = Post.objects.create(title="철근 피복 두께 확인 순서", category="construction_work", content=CONTENT,
                                          summary="피복 두께 확인 순서예요.", tags="철근,피복", is_published=True)
        self.sleeping = Post.objects.create(title="오래된 조용한 글", category="bim", content=CONTENT, is_published=True)
        self.fresh = Post.objects.create(title="새로 쓴 글", category="bim", content=CONTENT, is_published=True)
        Post.objects.filter(pk__in=[self.rising.pk, self.steady.pk]).update(created_at=now - timedelta(days=60))
        Post.objects.filter(pk=self.sleeping.pk).update(created_at=now - timedelta(days=90))
        visits(self.rising, 4, 2)               # 이번 주 검색 4명
        visits(self.rising, 1, 9)               # 지난주 1명
        visits(self.steady, 3, 12)              # 30일 검색 6명, 이번 주는 0명
        visits(self.steady, 3, 20)
        visits(self.fresh, 2, 1, source="kakao")


class MeasureTests(GrowthTestCase):
    def test_states_trend_and_hubs(self):
        data = growth_loop.snapshot()
        states = {row["post_id"]: row["state"] for row in data["rising"] + data["steady"] + data["sleeping"]}
        self.assertEqual(states[self.rising.pk], "rising")
        self.assertEqual(states[self.steady.pk], "steady")
        self.assertEqual(states[self.sleeping.pk], "sleeping")
        self.assertEqual(data["counts"]["new"], 1)
        self.assertEqual(data["hubs"], [self.rising.pk, self.steady.pk])
        trend = {row["key"]: row for row in data["trend"]}
        self.assertEqual((trend["search"]["this"], trend["search"]["last"]), (4, 4))  # 지난주: 뜨는 글 1 + 꾸준한 글 3
        self.assertEqual(trend["sns"]["this"], 2)
        self.assertEqual((trend["all"]["this"], trend["all"]["change"]), (6, 50))
        self.assertIsNone(trend["sns"]["change"])  # 지난주 0명 → 새로 생김
        self.assertEqual(trend["site"]["change"], 0)  # 둘 다 0명 → 그대로
        self.assertEqual(growth_loop.hub_ids(), {self.rising.pk, self.steady.pk})
        cache.clear()
        self.assertEqual(growth_loop.hub_ids(), {self.rising.pk, self.steady.pk})  # 캐시가 비면 기록에서 읽는다
        self.assertEqual(GrowthDay.objects.count(), 1)
        growth_loop.snapshot()
        self.assertEqual(GrowthDay.objects.count(), 1)  # 하루 한 줄

    def test_related_posts_prefer_searched_posts_among_related_only(self):
        base = Post.objects.create(title="거푸집 해체 전 확인", category="construction_work", content=CONTENT, tags="거푸집,존치기간", is_published=True)
        newer = Post.objects.create(title="거푸집 동바리 점검", category="construction_work", content=CONTENT, tags="거푸집,존치기간", is_published=True)
        published = Post.objects.filter(is_published=True)
        with patch.object(related_posts, "_hubs", return_value=set()):
            self.assertEqual(related_posts.related_ids(base, published, limit=1), [newer.pk])
        with patch.object(related_posts, "_hubs", return_value={self.rising.pk, self.sleeping.pk}):
            picked = related_posts.related_ids(base, published, limit=4)
        self.assertEqual(picked[0], self.rising.pk)
        self.assertNotIn(self.sleeping.pk, picked[:2])  # 관련 없는 허브는 끌어오지 않는다


class PicksAndChannelsTests(GrowthTestCase):
    def test_channels_learn_from_posted_promos(self):
        self.assertEqual([row["key"] for row in growth_loop.channel_scores()][:2], ["naver", "threads"])
        flow.create_promotions("main", self.steady.pk, flow.published_post("main", self.steady.pk))
        BusinessPromotion.objects.filter(channel="threads").update(state="posted", clicks=30, posted_at=timezone.now())
        BusinessPromotion.objects.filter(channel="naver").update(state="posted", clicks=0, posted_at=timezone.now())
        scores = growth_loop.channel_scores()
        self.assertEqual(scores[0]["key"], "threads")
        self.assertEqual(scores[-1]["key"], "naver")

    def test_rising_post_goes_first_with_channels_in_learned_order(self):
        for post in (self.rising, self.steady, self.fresh):
            flow.create_promotions("main", post.pk, flow.published_post("main", post.pk))
        growth_loop.snapshot()
        with patch.object(growth_loop, "channel_scores", return_value=[dict(key=k) for k in ["kakao", "threads", "naver", "instagram", "shorts"]]):
            picks = flow.today_picks()
        self.assertEqual(picks[0]["post_id"], self.rising.pk)
        self.assertTrue(picks[0]["reason"].startswith("검색 유입이 늘고 있는 글"))
        self.assertEqual([row["row"].channel for row in picks[0]["rows"]][:2], ["kakao", "threads"])


class FollowUpTests(GrowthTestCase):
    def ask(self, keywords):
        answers = iter(keywords)
        return lambda prompt: json.dumps({"keyword": next(answers), "search_keyword": "존치기간 계산", "angle": "기온별 계산 순서"})

    def run_follow_ups(self, keywords, **kwargs):
        with patch("core.business_company.reserve_ai", return_value=True), \
                patch("core.topic_overlap.find_overlaps", return_value={}):
            return growth_loop.follow_up_topics(ask=self.ask(keywords), **kwargs)

    def test_queues_follow_ups_at_the_front_once_per_post(self):
        AIAutoKeywordQueue.objects.create(category="bim", keyword="기존 대기 주제", status="waiting", order=5)
        self.assertEqual(self.run_follow_ups(["x"])["queued"], 0)  # 오늘 측정 전에는 하지 않는다
        growth_loop.snapshot()
        result = self.run_follow_ups(["겨울철 거푸집 존치기간 기온별 계산 순서", "철근 피복 스페이서 간격 정하는 법"])
        self.assertEqual(result["queued"], 2)
        first = AIAutoKeywordQueue.objects.filter(status="waiting").order_by("order", "created_at").first()
        self.assertTrue(first.reason.startswith(growth_loop.FOLLOW_UP_PREFIX))
        self.assertIn(f"원글 #{self.rising.pk}", first.reason)
        self.assertIn("꾸준한 검색 수요", first.reason)  # 자동글이 소식이 아닌 실무 글로 쓴다
        self.assertEqual(json.loads(first.news_context)["source_post"], self.rising.pk)
        self.assertEqual(self.run_follow_ups(["또 다른 글감 하나 더 써 보기"])["queued"], 0)  # 하루 2개
        self.assertEqual(len(growth_loop.status()["waiting"]), 2)

    def test_rule_breaking_and_duplicate_topics_are_dropped(self):
        growth_loop.snapshot()
        result = self.run_follow_ups(["거푸집 신제품 출시 예정 소식 정리", "철근 피복 두께 확인 순서"])
        self.assertEqual(result["queued"], 0)
        self.assertEqual(len(result["notes"]), 2)
        self.assertFalse(AIAutoKeywordQueue.objects.exists())

    def test_writer_refresh_keeps_follow_ups(self):
        setting = AIAutoWriterSetting.load()
        for field in writer.AUTO_NAVER_SETTING_FIELDS.values():
            setattr(setting, field, field == "use_bim")
        setting.save()
        kept = AIAutoKeywordQueue.objects.create(category="bim", keyword="후속 주제", status="waiting",
                                                 reason=growth_loop.FOLLOW_UP_PREFIX + " · 원글 #1")
        old = AIAutoKeywordQueue.objects.create(category="bim", keyword="예전 추천", status="waiting", reason="검색 수요")
        with patch.object(writer, "recommend_keywords_from_news", return_value=[]):
            writer.refill_auto_queue_from_today_news(setting, replace_waiting=True)
        self.assertTrue(AIAutoKeywordQueue.objects.filter(pk=kept.pk).exists())
        self.assertFalse(AIAutoKeywordQueue.objects.filter(pk=old.pk).exists())


class BriefTests(GrowthTestCase):
    def at(self, hour, minute=0):
        return datetime(2026, 12, 23, hour, minute, tzinfo=KST)

    def test_sends_once_after_the_morning(self):
        flow.create_promotions("main", self.rising.pk, flow.published_post("main", self.rising.pk))
        sent = []
        send = lambda text: sent.append(text) or True  # noqa: E731
        growth_loop.snapshot(self.at(7))
        self.assertFalse(growth_loop.send_brief(self.at(7, 50), send=send)["sent"])
        self.assertTrue(growth_loop.send_brief(self.at(9, 10), send=send)["sent"])
        self.assertFalse(growth_loop.send_brief(self.at(10, 10), send=send)["sent"])
        self.assertEqual(len(sent), 1)
        text = sent[0]
        self.assertIn("오늘의 성장 알림", text)
        self.assertIn("오늘 올릴 홍보", text)
        self.assertIn("<pre>", text)
        self.assertIn("/go/", text)
        self.assertIn("거푸집 존치기간 계산하는 법", text)
        self.assertLess(len(text), 4000)

    def test_failed_send_is_retried_next_time_and_shows_why(self):
        growth_loop.snapshot(self.at(8))
        blocked = growth_loop.TELEGRAM_REASONS[0][1]
        self.assertFalse(growth_loop.send_brief(self.at(9), send=lambda text: (False, blocked))["sent"])
        self.assertEqual(growth_loop.status(self.at(9))["steps"][3]["text"], "못 보냄: " + blocked)
        self.assertTrue(growth_loop.send_brief(self.at(10), send=lambda text: True)["sent"])
        self.assertTrue(growth_loop.status(self.at(10))["steps"][3]["text"].startswith("텔레그램 보냄"))

    def test_telegram_reason_from_the_api(self):
        import io
        import urllib.error
        error = urllib.error.HTTPError("https://api.telegram.org", 403, "Forbidden", {},
                                       io.BytesIO(b'{"ok":false,"description":"Forbidden: bot was blocked by the user"}'))
        with self.settings(TELEGRAM_BOT_TOKEN="t", TELEGRAM_CHAT_ID="1"), patch("urllib.request.urlopen", side_effect=error):
            self.assertEqual(growth_loop.telegram_send("x"), (False, growth_loop.TELEGRAM_REASONS[0][1]))
        with self.settings(TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID=""):
            self.assertEqual(growth_loop.telegram_send("x"), (False, "텔레그램 설정이 없어요."))

    def test_long_promo_is_cut_at_a_line_break(self):
        flow.create_promotions("main", self.rising.pk, flow.published_post("main", self.rising.pk))
        long_body = "첫 줄\n" + ("가" * 300) + "\n" + ("나" * 300)
        BusinessPromotion.objects.filter(post_id=self.rising.pk).update(body=long_body)
        growth_loop.snapshot()
        text = growth_loop.brief_text()
        self.assertIn("가" * 300 + "\n…", text)
        self.assertNotIn("나" * 10, text)


class GrowthPagesTests(GrowthTestCase):
    def test_engine_card_on_promotions_and_hq(self):
        owner = get_user_model().objects.create_superuser("growth-owner", "growth-owner@example.com", "pw")
        self.client.force_login(owner)
        growth_loop.snapshot()
        for name in ("business_promotions", "business_hq_marketing"):
            page = self.client.get(reverse(name))
            self.assertContains(page, "성장 엔진")
            self.assertContains(page, "검색 유입이 늘어난 글")
            self.assertContains(page, "거푸집 존치기간 계산하는 법")


class BlogSideTests(GrowthTestCase):
    """블로그 글: 블로그 DB(PostVisitSource)를 읽기 전용으로 읽는다."""

    def blog_rows(self, history_days):
        today = timezone.localdate()
        visits = [(92, "search_naver", f"n{i}", (today - timedelta(days=1)).isoformat()) for i in range(4)]
        visits += [(92, "search_google", "g1", (today - timedelta(days=9)).isoformat())]
        visits += [(93, "search_naver", f"s{i}", (today - timedelta(days=3 if i < 3 else 10)).isoformat()) for i in range(6)]
        visits += [(93, "kakao", "k1", today.isoformat())]
        first = (today - timedelta(days=history_days - 1)).isoformat()

        def rows(sql, params=()):
            if "MIN(day)" in sql:
                return [(first,)]
            if "FROM core_postvisitsource" in sql:
                return visits
            if sql.startswith("SELECT id, title, created_at, category"):
                return [(92, "짬뽕 맛집 후기", "2026-10-01 03:00:00", "food"), (93, "모니터 고르는 법", "2026-10-02 03:00:00", "tech"),
                        (94, "조용한 블로그 글", "2026-09-01 03:00:00", "travel")]
            if sql.startswith("SELECT title,summary"):
                return [("블로그 글", "요약이에요.", "여행", 3, "blog", "<h2>가는 길</h2>", "2026-10-01 03:00:00")]
            if sql.startswith("SELECT id FROM core_post"):
                return [(92,), (93,), (94,)]
            return []
        return rows

    def test_blog_posts_join_the_engine_after_enough_history(self):
        with patch.object(flow, "blog_rows", side_effect=self.blog_rows(40)), \
                patch("core.business_editorial.blog_rows", side_effect=self.blog_rows(40)):
            data = growth_loop.snapshot()
        rising = {(row["site"], row["post_id"]) for row in data["rising"]}
        steady = {(row["site"], row["post_id"]) for row in data["steady"]}
        sleeping = {(row["site"], row["post_id"]) for row in data["sleeping"]}
        self.assertIn(("blog", 92), rising)
        self.assertIn(("blog", 93), steady)
        self.assertIn(("blog", 94), sleeping)
        self.assertNotIn(92, data["hubs"])  # 내부 링크 앞세우기는 본사이트 글만
        blog = {row["key"]: row for row in data["trend"]}["blog"]
        self.assertEqual((blog["this"], blog["last"]), (8, 4))
        self.assertEqual(data["searched"]["blog:93"], 6)

    def test_new_records_do_not_call_old_blog_posts_asleep_or_rising(self):
        with patch("core.business_editorial.blog_rows", side_effect=self.blog_rows(1)):
            data = growth_loop.snapshot()
        blog_states = {row["post_id"]: row["state"] for row in data["rising"] + data["steady"] + data["sleeping"] if row["site"] == "blog"}
        self.assertEqual(blog_states, {92: "steady", 93: "steady"})  # 30일 검색 5명 이상은 꾸준히 찾는 글, 뜨는 글·잠자는 글은 아님
        self.assertNotIn("blog", {row["key"] for row in data["trend"]})

    def test_blog_pick_uses_blog_search_visitors(self):
        rows = self.blog_rows(40)
        with patch.object(flow, "blog_rows", side_effect=rows), patch("core.business_editorial.blog_rows", side_effect=rows):
            flow.cover_public_posts()
            growth_loop.snapshot()
            picks = flow.today_picks()
        blog_pick = next(pick for pick in picks if pick["site"] == "blog")
        self.assertEqual(blog_pick["post_id"], 92)
        self.assertTrue(blog_pick["reason"].startswith("검색 유입이 늘고 있는 글"))


class AutoPostedTests(GrowthTestCase):
    def test_first_real_click_marks_the_promo_posted(self):
        flow.create_promotions("main", self.rising.pk, flow.published_post("main", self.rising.pk))
        promo = BusinessPromotion.objects.get(post_id=self.rising.pk, channel="threads")
        self.assertFalse(flow.count_click(promo, "Googlebot/2.1"))
        promo.refresh_from_db()
        self.assertEqual(promo.state, "draft")
        self.assertTrue(flow.count_click(promo, "Mozilla/5.0 (iPhone; CPU iPhone OS 27_0 like Mac OS X)"))
        promo.refresh_from_db()
        self.assertEqual((promo.state, promo.clicks), ("posted", 1))
        first = promo.posted_at
        flow.count_click(promo, "Mozilla/5.0 (iPhone; CPU iPhone OS 27_0 like Mac OS X)")
        promo.refresh_from_db()
        self.assertEqual((promo.posted_at, promo.clicks), (first, 2))  # 처음 들어온 때를 남긴다



class EarningTests(GrowthTestCase):
    """2026-12-22 수익 엔진: 글 아래 도구·앱 상자 클릭 → 돈으로 이어지는 글 → 홍보·후속 글감에서 앞세움."""

    def clicks(self, post, count, days_ago=1, tool="calc"):
        from core.models import PostToolClick
        PostToolClick.objects.create(day=timezone.localdate() - timedelta(days=days_ago), tool=tool, post_id=post.pk, clicks=count)

    def test_clicked_posts_become_earners_and_lead_todays_picks(self):
        self.clicks(self.fresh, 6)
        self.clicks(self.fresh, 4, days_ago=5, tool="app")
        self.clicks(self.sleeping, 1)
        self.clicks(self.steady, 9, days_ago=40)  # 30일 밖은 세지 않는다
        data = growth_loop.snapshot()
        self.assertEqual([row["post_id"] for row in data["earners"]], [self.fresh.pk])
        self.assertEqual(data["earners"][0]["clicks30"], 10)
        self.assertEqual(data["clicked"], {f"main:{self.fresh.pk}": 10, f"main:{self.sleeping.pk}": 1})
        self.assertEqual((data["earning"], data["clicks_total"]), (1, 11))
        for post in (self.steady, self.fresh):
            flow.create_promotions("main", post.pk, flow.published_post("main", post.pk))
        picks = flow.today_picks()
        self.assertEqual(picks[0]["post_id"], self.fresh.pk)
        self.assertTrue(picks[0]["reason"].startswith("읽은 사람이 도구·앱을 30일 동안 10번 누른 글"))
        card = growth_loop.status()
        self.assertEqual(card["earners"][0]["post_id"], self.fresh.pk)
        self.assertIn("돈으로 이어지는 글 1", card["steps"][1]["text"])
        self.assertIn("도구·앱으로 이어진 글", growth_loop.brief_text(picks=[]))

    def test_blog_app_clicks_count_too(self):
        rows = BlogSideTests.blog_rows(self, 40)

        def with_clicks(sql, params=()):
            if "FROM core_postappclick" in sql:
                return [(93, 3), (92, 1)]
            return rows(sql, params)
        with patch("core.business_editorial.blog_rows", side_effect=with_clicks):
            data = growth_loop.snapshot()
        self.assertEqual([(row["site"], row["post_id"], row["clicks30"]) for row in data["earners"]], [("blog", 93, 3)])
        self.assertEqual(growth_loop.post_clicks()[("blog", 92)], 1)

    def test_earner_gets_a_follow_up_after_the_rising_post(self):
        self.clicks(self.fresh, 5)
        growth_loop.snapshot()
        answers = iter(["겨울철 거푸집 존치기간 기온별 계산 순서", "BIM 모델 물량 엑셀로 뽑는 순서"])
        with patch("core.business_company.reserve_ai", return_value=True), patch("core.topic_overlap.find_overlaps", return_value={}):
            result = growth_loop.follow_up_topics(ask=lambda prompt: json.dumps({"keyword": next(answers), "angle": "순서"}))
        self.assertEqual(result["queued"], 2)
        reasons = list(AIAutoKeywordQueue.objects.order_by("order").values_list("reason", flat=True))
        self.assertIn(f"원글 #{self.rising.pk}", reasons[0])
        self.assertIn(f"원글 #{self.fresh.pk}", reasons[1])
        self.assertIn("도구·앱 클릭이 많은 글", reasons[1])
        self.assertIn("도구·앱 클릭 5번", reasons[1])


class HaltedMeasureTests(GrowthTestCase):
    """전체 긴급 중지 중에도 측정(사이트 안 기록 읽기)만은 2시간마다 계속한다."""

    def test_scheduler_keeps_measuring_while_halted(self):
        from core import business_jobs
        from core.business_flow_models import BusinessPolicy
        BusinessPolicy.objects.update_or_create(pk=1, defaults={"halted": True})
        now = timezone.now()
        self.assertEqual(business_jobs.tick(now=now), 0)
        day = GrowthDay.objects.get()
        first = day.data["measured_at"]
        business_jobs.tick(now=now + timedelta(minutes=30))
        day.refresh_from_db()
        self.assertEqual(day.data["measured_at"], first)  # 2시간 안에는 다시 재지 않는다
        later = now + timedelta(hours=2, minutes=1)
        if timezone.localdate(later) == timezone.localdate(now):
            business_jobs.tick(now=later)
            day.refresh_from_db()
            self.assertNotEqual(day.data["measured_at"], first)
        self.assertEqual(AIAutoKeywordQueue.objects.count(), 0)  # 글감·알림 같은 일은 하지 않는다
        self.assertIsNone(day.brief_sent_at)
        self.assertTrue(growth_loop.status(now)["halted"])
        owner = get_user_model().objects.create_superuser("halt-owner", "halt-owner@example.com", "pw")
        self.client.force_login(owner)
        self.assertContains(self.client.get(reverse("business_promotions")), "측정만")

    def test_failed_measure_waits_before_trying_again(self):
        now = timezone.now()
        with patch.object(growth_loop, "snapshot", side_effect=RuntimeError("x")) as broken:
            with self.assertRaises(RuntimeError):
                growth_loop.measure_if_stale(now)
            self.assertFalse(growth_loop.measure_if_stale(now + timedelta(minutes=1)))
            self.assertEqual(broken.call_count, 1)
        self.assertTrue(growth_loop.measure_if_stale(now + timedelta(minutes=11)))
