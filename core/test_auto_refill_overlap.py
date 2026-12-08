"""시간별 자동글: 20·40·50분 간격, 대기열을 다 쓰면 새 추천, 이미 쓴 글과 겹치는 주제 빼기(2026-12-08)."""

from io import StringIO
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache.backends.locmem import LocMemCache
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from core import gpt_ai, topic_overlap, trending_topics
from core.management.commands import run_ai_auto_writer as writer
from core.models import AIAutoKeywordQueue, AIAutoWriterSetting, Post
from core.test_auto_post_quality import guide_html


@override_settings(SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies")
class IntervalChoiceTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("staff", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(user)

    def save_interval(self, minutes):
        self.client.post("/dashboard/ai-auto-writer/", {
            "ai_auto_action": "save", "interval_minutes": str(minutes), "daily_limit": "30",
            "keyword_count_per_category": "7", "image_count": "1", "use_bim": "on",
        })
        return AIAutoWriterSetting.load().interval_minutes

    def test_twenty_forty_and_fifty_minutes_can_be_saved(self):
        for minutes in (10, 20, 30, 40, 50, 60, 120):
            self.assertEqual(self.save_interval(minutes), minutes)
        self.assertEqual(self.save_interval(15), 30)

    def test_the_select_lists_every_interval_and_keeps_the_choice(self):
        self.save_interval(40)
        html = self.client.get("/dashboard/ai-auto-writer/").content.decode("utf-8")
        for label in ("10분마다 1개", "20분마다 1개", "30분마다 1개", "40분마다 1개", "50분마다 1개", "1시간마다 1개", "2시간마다 1개"):
            self.assertIn(label, html)
        self.assertIn('<option value="40" selected>40분마다 1개</option>', html)
        self.assertIn("다 쓰면 추천을 새로 받아 이어서 쓰고", html)


VECTORS = {
    "겨울철 콘크리트 타설 유의사항": [1.0, 0.0, 0.0],
    "동절기 콘크리트 타설 주의할 점": [0.99, 0.141, 0.0],   # 같은 글(0.99)
    "콘크리트 양생 온도 관리 기준": [0.7, 0.714, 0.0],      # 애매(0.70)
    "Revit 패밀리 정리 순서": [0.0, 0.0, 1.0],               # 다른 글
    "Revit 패밀리 정리하는 순서": [0.0, 0.1, 0.995],          # 앞 후보와 같은 글
}


def fake_vectors(texts):
    return [topic_overlap._unit(VECTORS[text]) for text in texts]


class FindOverlapTests(SimpleTestCase):
    def find(self, candidates, same=()):
        with mock.patch.object(topic_overlap, "_vectors", side_effect=fake_vectors), \
                mock.patch.object(topic_overlap, "_ask_same", return_value=set(same)) as ask:
            return topic_overlap.find_overlaps(candidates, ["겨울철 콘크리트 타설 유의사항"]), ask

    def test_a_reworded_topic_is_dropped_without_asking(self):
        overlaps, ask = self.find(["동절기 콘크리트 타설 주의할 점", "Revit 패밀리 정리 순서"])
        self.assertEqual(overlaps, {0: "겨울철 콘크리트 타설 유의사항"})
        ask.assert_not_called()

    def test_a_borderline_topic_is_dropped_only_when_gpt_says_it_is_the_same(self):
        overlaps, ask = self.find(["콘크리트 양생 온도 관리 기준"], same=[0])
        self.assertEqual(overlaps, {0: "겨울철 콘크리트 타설 유의사항"})
        self.assertEqual(ask.call_args.args[0], [("콘크리트 양생 온도 관리 기준", ["겨울철 콘크리트 타설 유의사항"])])

        overlaps, _ = self.find(["콘크리트 양생 온도 관리 기준"], same=[])
        self.assertEqual(overlaps, {})

    def test_two_alike_candidates_in_one_batch_keep_only_the_first(self):
        overlaps, _ = self.find(["Revit 패밀리 정리 순서", "Revit 패밀리 정리하는 순서"])
        self.assertEqual(overlaps, {1: "Revit 패밀리 정리 순서"})

    def test_nothing_is_dropped_when_embeddings_are_unavailable(self):
        with mock.patch.object(topic_overlap, "_vectors", return_value=None):
            self.assertEqual(topic_overlap.find_overlaps(["아무 주제"], ["기존 글"]), {})

    def test_gpt_answer_numbers_map_back_to_questions(self):
        with mock.patch.object(gpt_ai, "generate_text", return_value='{"same": [2, "9", "x"]}'):
            self.assertEqual(topic_overlap._ask_same([("가", ["A"]), ("나", ["B"])]), {1})
        with mock.patch.object(gpt_ai, "generate_text", side_effect=RuntimeError("timeout")):
            self.assertEqual(topic_overlap._ask_same([("가", ["A"])]), set())


class EmbedTests(SimpleTestCase):
    def test_vectors_come_back_in_input_order_across_batches(self):
        def create(model, input, dimensions):
            data = [SimpleNamespace(index=i, embedding=[float(len(text))]) for i, text in enumerate(input)]
            return SimpleNamespace(data=list(reversed(data)), usage=SimpleNamespace(prompt_tokens=3, total_tokens=3))

        client = SimpleNamespace(embeddings=SimpleNamespace(create=mock.Mock(side_effect=create)))
        with mock.patch.object(gpt_ai, "_client", return_value=client), \
                mock.patch.object(gpt_ai, "EMBED_BATCH", 2), \
                mock.patch.object(gpt_ai.gemini_usage, "_save_usage_log"):
            vectors = gpt_ai.embed(["a", "bb", "ccc"])
        self.assertEqual(vectors, [[1.0], [2.0], [3.0]])
        self.assertEqual(client.embeddings.create.call_count, 2)


def recommendation(keyword):
    return {"keyword": keyword, "reason": "검색 수요 · 실무 가이드", "source_url": ""}


class RefillTests(TestCase):
    def setUp(self):
        setting = AIAutoWriterSetting.load()
        for field in writer.AUTO_NAVER_SETTING_FIELDS.values():
            setattr(setting, field, field == "use_bim")
        setting.save()
        self.setting = setting
        Post.objects.create(category="bim", title="Revit 패밀리 정리 순서", content="<p>본문</p>")

    def test_topics_that_overlap_written_posts_are_not_queued(self):
        topics = [recommendation("Revit 패밀리 이름 규칙 정리법"), recommendation("IFC 내보내기 속성 매핑 점검")]

        def overlaps(candidates, written):
            self.assertIn("Revit 패밀리 정리 순서", written)
            return {index: "Revit 패밀리 정리 순서" for index, text in enumerate(candidates) if "패밀리" in text}

        with mock.patch.object(writer, "recommend_keywords_from_news", return_value=topics), \
                mock.patch.object(writer.topic_overlap, "find_overlaps", side_effect=overlaps):
            created = writer.refill_auto_queue_from_today_news(self.setting)
        self.assertEqual(created, 1)
        self.assertEqual(list(AIAutoKeywordQueue.objects.values_list("keyword", flat=True)), ["IFC 내보내기 속성 매핑 점검"])

    def test_an_empty_queue_searches_again_when_saved_topics_are_used_up(self):
        with mock.patch.object(writer, "refill_auto_queue_from_today_news", side_effect=[0, 4]) as refill, \
                mock.patch.object(writer.trending_topics, "claim_fresh_search", return_value=True), \
                mock.patch.object(writer.trending_topics, "forget_today") as forget:
            self.assertEqual(writer.ensure_today_auto_keyword_queue(self.setting), 4)
        self.assertEqual(refill.call_count, 2)
        forget.assert_called_once()

    def test_no_new_search_within_the_hour(self):
        with mock.patch.object(writer, "refill_auto_queue_from_today_news", return_value=0) as refill, \
                mock.patch.object(writer.trending_topics, "claim_fresh_search", return_value=False), \
                mock.patch.object(writer.trending_topics, "forget_today") as forget:
            self.assertEqual(writer.ensure_today_auto_keyword_queue(self.setting), 0)
        refill.assert_called_once()
        forget.assert_not_called()

    def test_saved_topics_are_used_before_a_paid_search(self):
        with mock.patch.object(writer, "refill_auto_queue_from_today_news", return_value=3) as refill, \
                mock.patch.object(writer.trending_topics, "claim_fresh_search") as claim:
            self.assertEqual(writer.ensure_today_auto_keyword_queue(self.setting), 3)
        refill.assert_called_once()
        claim.assert_not_called()

    def test_refresh_button_searches_again_when_nothing_new_is_left(self):
        with mock.patch.object(writer, "refill_auto_queue_from_today_news", side_effect=[0, 2]) as refill, \
                mock.patch.object(writer.trending_topics, "forget_today") as forget, \
                mock.patch.object(writer.auto_writer_runs, "finish") as finish:
            writer.Command(stdout=StringIO()).refill_now()
        self.assertEqual(refill.call_count, 2)
        forget.assert_called_once()
        finish.assert_called_once_with(True, "오늘 추천 주제 2개를 받았습니다.")


class FreshSearchGapTests(SimpleTestCase):
    def setUp(self):
        self.cache = LocMemCache("fresh-search-test", {})
        patcher = mock.patch.object(trending_topics, "_cache", return_value=self.cache)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_one_new_search_per_hour(self):
        self.assertTrue(trending_topics.claim_fresh_search(now=1000.0))
        self.assertFalse(trending_topics.claim_fresh_search(now=1000.0 + 59 * 60))
        self.assertTrue(trending_topics.claim_fresh_search(now=1000.0 + 61 * 60))
        self.assertIsNotNone(trending_topics.last_fresh_search())

    def test_forget_today_drops_saved_topics_but_not_a_search_in_progress(self):
        first, second = trending_topics.CATEGORY_GROUPS[0], trending_topics.CATEGORY_GROUPS[1]
        self.cache.set(trending_topics._cache_key(first[0]), [{"keyword": "a"}])
        self.cache.set(trending_topics._cache_key(second[0]), [{"keyword": "b"}])
        self.cache.set(trending_topics._started_key(second), 1.0)
        trending_topics.forget_today()
        self.assertIsNone(self.cache.get(trending_topics._cache_key(first[0])))
        self.assertIsNotNone(self.cache.get(trending_topics._cache_key(second[0])))


class HourlySkipTests(TestCase):
    def test_a_waiting_keyword_that_overlaps_a_written_post_is_skipped(self):
        setting = AIAutoWriterSetting.load()
        setting.save()
        old = AIAutoKeywordQueue.objects.create(category="bim", keyword="동절기 콘크리트 타설 주의할 점", status="waiting", order=1)
        new = AIAutoKeywordQueue.objects.create(category="bim", keyword="Revit 패밀리 정리 순서", status="waiting", order=2)
        ai_data = {"title": "Revit 패밀리 정리 순서", "content": guide_html(), "category": "bim", "tags": ""}
        overlap = {old.keyword: "겨울철 콘크리트 타설 유의사항"}
        with mock.patch.object(writer, "ensure_today_auto_keyword_queue", return_value=0), \
                mock.patch.object(writer.topic_overlap, "overlapping_title", side_effect=lambda keyword: overlap.get(keyword, "")), \
                mock.patch.object(writer, "generate_ai_post", return_value=ai_data), \
                mock.patch.object(writer, "ensure_auto_post_quality", return_value=(True, "가치 검토 8/10")):
            out = StringIO()
            call_command("run_ai_auto_writer", "--force", stdout=out)
        old.refresh_from_db()
        new.refresh_from_db()
        self.assertEqual(old.status, "failed")
        self.assertEqual(old.error_message, topic_overlap.SKIP_PREFIX + "겨울철 콘크리트 타설 유의사항")
        self.assertEqual(new.status, "done", new.error_message)
        self.assertIn("이미 쓴 글과 겹쳐 건너뜁니다", out.getvalue())
        self.assertEqual(Post.objects.get().title, "Revit 패밀리 정리 순서")
