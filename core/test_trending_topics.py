from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.core.cache.backends.locmem import LocMemCache
from django.test import SimpleTestCase

from core import naver_news, trending_topics


def fake_response(text, chunks=(("https://example.go.kr/a", "molit.go.kr"),), supports=()):
    metadata = SimpleNamespace(
        grounding_chunks=[SimpleNamespace(web=SimpleNamespace(uri=uri, title=title, domain=title)) for uri, title in chunks],
        grounding_supports=[
            SimpleNamespace(segment=SimpleNamespace(text=segment), grounding_chunk_indices=list(indexes))
            for segment, indexes in supports
        ],
    )
    return SimpleNamespace(
        text=text,
        candidates=[SimpleNamespace(grounding_metadata=metadata, content=None)],
    )


GROUP = ["construction_work", "bim"]
LINES = "\n".join([
    "construction_work\t건설현장 위험성평가 개정 고시에 맞춰 바꿀 점검 항목\t고용노동부 고시 개정(11월 말)\t바뀐 기준에 맞춘 점검표",
    "bim\tRevit 2027 업데이트 후 프로젝트 템플릿에서 먼저 확인할 것\tAutodesk 2027 버전 출시\t업그레이드 전 확인 순서",
    "construction_work\t철거 현장 붕괴로 작업자 사망, 원인 조사 착수\t사고 보도\t사고 경위",
    "bim\tBIM, 협업, 모델링, 템플릿 정리\t-\t-",
    "설명 문장은 탭이 없어서 버려진다",
    "tech\t다른 묶음의 카테고리는 버린다\t-\t-",
])


class ParseTopicsTests(SimpleTestCase):
    def test_turns_grounded_lines_into_recommendations(self):
        response = fake_response(
            LINES,
            chunks=[("https://redirect/1", "moel.go.kr"), ("https://redirect/2", "autodesk.com")],
            supports=[("Revit 2027 업데이트 후 프로젝트 템플릿에서 먼저 확인할 것", [1])],
        )
        topics = trending_topics.parse_topics(response, GROUP)

        self.assertEqual(
            [item["keyword"] for item in topics["construction_work"]],
            ["건설현장 위험성평가 개정 고시에 맞춰 바꿀 점검 항목"],
        )
        bim = topics["bim"]
        self.assertEqual([item["keyword"] for item in bim], ["Revit 2027 업데이트 후 프로젝트 템플릿에서 먼저 확인할 것"])
        self.assertEqual(bim[0]["source_url"], "https://redirect/2")
        self.assertEqual(bim[0]["source"], "autodesk.com")
        self.assertIn("웹 검색 이슈 · Autodesk 2027 버전 출시", bim[0]["reason"])
        self.assertIn("글 방향: 업그레이드 전 확인 순서", bim[0]["reason"])
        self.assertEqual(bim[0]["category"], "REVIT/BIM")
        # 근거 조각이 없는 줄은 출처 칸을 비운다.
        self.assertEqual(topics["construction_work"][0]["source_url"], "")

    def test_answer_without_web_search_is_dropped(self):
        self.assertEqual(trending_topics.parse_topics(fake_response(LINES, chunks=()), GROUP), {})

    def test_prompt_asks_for_practical_angles_and_excludes_risky_topics(self):
        prompt = trending_topics.build_prompt(GROUP)
        self.assertIn("Google 검색", prompt)
        self.assertIn("최근 14일", prompt)
        self.assertIn("실무에서 무엇을 확인·준비·바꿔야 하는지", prompt)
        self.assertIn("인명 사고", prompt)
        self.assertIn("construction_work: 건설실무", prompt)


class SearchDemandTests(SimpleTestCase):
    def test_fifth_column_is_the_search_phrase(self):
        text = "bim\tRevit 패밀리 파라미터를 정리하는 순서\t꾸준한 검색 수요\t정리 기준과 순서\t레빗 패밀리 파라미터"
        topics = trending_topics.parse_topics(fake_response(text), GROUP)
        self.assertEqual(topics["bim"][0]["search_keyword"], "레빗 패밀리 파라미터")
        # 4칸 답도 그대로 받고, 검색어는 주제문을 쓴다.
        topics = trending_topics.parse_topics(fake_response(LINES), GROUP)
        self.assertEqual(topics["bim"][0]["search_keyword"], topics["bim"][0]["keyword"])

    def test_prompt_lists_popular_searches_only_when_given(self):
        self.assertNotIn("월간 검색수", trending_topics.build_prompt(GROUP))
        prompt = trending_topics.build_prompt(GROUP, popular={"bim": [{"keyword": "레빗 단축키", "monthly": 2400}]})
        self.assertIn("- bim: 레빗 단축키(2,400)", prompt)
        self.assertIn("꾸준한 검색 수요", prompt)
        self.assertIn("탭 문자로 정확히 5칸", prompt)

    def test_topics_are_ranked_by_monthly_searches(self):
        items = [
            {"keyword": "주제 A", "search_keyword": "검색어 A", "reason": "웹 검색 이슈 · A"},
            {"keyword": "주제 B", "search_keyword": "검색어 B", "reason": "웹 검색 이슈 · B"},
            {"keyword": "주제 C", "search_keyword": "검색어 C", "reason": "웹 검색 이슈 · C"},
        ]
        with mock.patch.object(trending_topics.naver_searchad, "is_configured", return_value=True), \
                mock.patch.object(trending_topics.naver_searchad, "monthly_searches",
                                  return_value={"검색어 A": 40, "검색어 B": 3200}):
            ranked = trending_topics.rank_by_searches([dict(item) for item in items])
        self.assertEqual([item["keyword"] for item in ranked], ["주제 B", "주제 A", "주제 C"])
        self.assertIn("네이버 월 검색 3,200회 (검색어 B)", ranked[0]["reason"])
        self.assertNotIn("monthly_searches", ranked[2])

    def test_without_searchad_keys_nothing_changes(self):
        items = [{"keyword": "주제 A", "reason": "A"}, {"keyword": "주제 B", "reason": "B"}]
        with mock.patch.object(trending_topics.naver_searchad, "is_configured", return_value=False):
            self.assertEqual(trending_topics.rank_by_searches(items), items)
            self.assertEqual(trending_topics.popular_keywords_for(GROUP), {})


class TrendingItemsTests(SimpleTestCase):
    def setUp(self):
        self.cache = LocMemCache("trending-test", {})
        self.cache.clear()  # 같은 이름의 LocMemCache는 테스트끼리 저장소를 나눠 쓴다.
        patches = [
            mock.patch.object(trending_topics, "ENABLED", True),
            mock.patch.object(trending_topics, "_cache", return_value=self.cache),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_one_search_round_serves_every_category_until_the_cache_expires(self):
        calls = []

        def fetch(group):
            calls.append(tuple(group))
            for category in group:
                items = [{"keyword": f"{category} 이슈 주제를 실무로 풀어 쓴 글"}] if category == "bim" else []
                self.cache.set(trending_topics._cache_key(category), items, 60)

        with mock.patch.object(trending_topics, "_fetch_group", side_effect=fetch):
            self.assertEqual(trending_topics.trending_topic_items("bim"), [{"keyword": "bim 이슈 주제를 실무로 풀어 쓴 글"}])
            self.assertEqual(trending_topics.trending_topic_items("program"), [])
            trending_topics.trending_topic_items("bim")

        self.assertEqual(sorted(calls), sorted(tuple(group) for group in trending_topics.CATEGORY_GROUPS))

    def test_failure_falls_back_quietly_and_is_not_retried_at_once(self):
        with mock.patch.object(trending_topics, "_fetch_group", side_effect=RuntimeError("quota")) as fetch:
            self.assertEqual(trending_topics.trending_topic_items("bim"), [])
            self.assertEqual(trending_topics.trending_topic_items("bim"), [])
        self.assertEqual(fetch.call_count, len(trending_topics.CATEGORY_GROUPS))

    def test_disabled_under_the_test_command(self):
        with mock.patch.object(trending_topics, "ENABLED", False), \
                mock.patch.object(trending_topics, "_fetch_group") as fetch:
            self.assertEqual(trending_topics.trending_topic_items("bim"), [])
        fetch.assert_not_called()


class RecommendOrderTests(SimpleTestCase):
    def test_web_issues_lead_and_placeholders_are_dropped(self):
        trending = [{"keyword": "Revit 2027 업데이트 후 프로젝트 템플릿에서 먼저 확인할 것"}]
        previous = [
            {"keyword": "BIM 의무화 확대 발표"},
            {"keyword": "REVIT/BIM 실무 핵심 주제 1"},
            {"keyword": "revit 2027 업데이트 후 프로젝트 템플릿에서 먼저 확인할 것"},
            {"keyword": "BIM 간섭검토에서 자주 놓치는 부분"},
        ]
        with mock.patch("core.trending_topics.trending_topic_items", return_value=trending), \
                mock.patch.object(naver_news, "_CBL_V30_PREVIOUS_RECOMMEND", return_value=previous):
            result = naver_news.recommend_keywords_from_news("bim")

        self.assertEqual(
            [item["keyword"] for item in result],
            [
                "Revit 2027 업데이트 후 프로젝트 템플릿에서 먼저 확인할 것",
                "BIM 의무화 확대 발표",
                "BIM 간섭검토에서 자주 놓치는 부분",
            ],
        )

    def test_search_failure_keeps_the_previous_recommendations(self):
        previous = [{"keyword": "BIM 의무화 확대 발표"}]
        with mock.patch("core.trending_topics.trending_topic_items", side_effect=RuntimeError("down")), \
                mock.patch.object(naver_news, "_CBL_V30_PREVIOUS_RECOMMEND", return_value=previous):
            result = naver_news.recommend_keywords_from_news("bim")
        self.assertEqual(result, previous)


class RecommendButtonTests(SimpleTestCase):
    def test_button_text_has_no_second_sparkle(self):
        # 스타일시트가 ::before로 ✨를 붙이므로 글자에는 넣지 않는다.
        base = (Path(settings.BASE_DIR) / "core/templates/core/base.html").read_text(encoding="utf-8")
        self.assertNotIn("✨ 오늘자 키워드 추천", base)
