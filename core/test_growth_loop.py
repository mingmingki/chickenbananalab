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
