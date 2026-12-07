import threading
import time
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

# 1단계(검색) 답
SEARCH_TEXT = "\n".join([
    "construction_work: 고용노동부가 11월 28일 위험성평가 고시를 개정해 12월부터 시행한다.",
    "- **bim**: Autodesk가 12월 2일 Revit 2027을 출시했다.",
    "construction_work: 철거 현장 붕괴로 작업자 사망, 경찰이 원인 조사에 착수했다.",
    "tech: 다른 묶음의 카테고리는 버린다고 적힌 줄이다.",
    "찾은 이슈는 위와 같습니다.",
])
SEARCH_SOURCES = dict(
    chunks=[("https://redirect/1", "moel.go.kr"), ("https://redirect/2", "autodesk.com")],
    supports=[("Autodesk가 12월 2일 Revit 2027을 출시했다.", [1])],
)

# 2단계(주제) 답: 카테고리, 이슈 번호, 주제문, 글 방향, 검색어
TOPIC_TEXT = "\n".join([
    "construction_work\t1\t건설현장 위험성평가 개정 고시에 맞춰 바꿀 점검 항목\t바뀐 기준에 맞춘 점검표\t위험성평가 개정",
    "bim\t2\tRevit 2027 업데이트 후 프로젝트 템플릿에서 먼저 확인할 것\t업그레이드 전 확인 순서\t레빗 2027",
    "bim\t2\t같은 이슈로 만든 두 번째 주제는 버리는 문장\t-\t-",
    "bim\t7\t목록에 없는 번호로 만든 주제는 버리는 문장\t-\t-",
    "bim\t0\tRevit 패밀리 파라미터를 정리하는 순서\t정리 기준과 순서\t레빗 패밀리 파라미터",
    "bim\t\t번호 칸이 빈 줄의 주제도 버리는 문장\t-\t-",
    "construction_work\t0\t철거 현장 붕괴로 작업자 사망, 원인 조사 착수\t사고 경위\t붕괴 사고",
    "설명 문장은 탭이 없어서 버려진다",
])


class ParseIssuesTests(SimpleTestCase):
    def test_grounded_answer_becomes_a_numbered_issue_list(self):
        issues = trending_topics.parse_issues(fake_response(SEARCH_TEXT, **SEARCH_SOURCES), GROUP)

        self.assertEqual([(issue["category"], issue["text"]) for issue in issues], [
            ("construction_work", "고용노동부가 11월 28일 위험성평가 고시를 개정해 12월부터 시행한다."),
            ("bim", "Autodesk가 12월 2일 Revit 2027을 출시했다."),
        ])
        self.assertEqual(issues[1]["source"], {"uri": "https://redirect/2", "title": "autodesk.com"})
        self.assertIsNone(issues[0]["source"])

    def test_answer_without_web_search_is_dropped(self):
        # gemini-2.5-flash는 실제로 gemini-3.5-flash-lite가 답하며 검색하지 않았다(2026-12).
        self.assertEqual(trending_topics.parse_issues(fake_response(SEARCH_TEXT, chunks=()), GROUP), [])

    def test_search_prompt_is_short_and_asks_only_for_recent_issues(self):
        prompt = trending_topics.build_search_prompt(GROUP)
        self.assertIn("Google 검색으로 최근 14일", prompt)
        self.assertIn("construction_work: 건설실무", prompt)
        self.assertIn("인명 사고", prompt)
        self.assertNotIn("TAB", prompt)
        self.assertLess(len(prompt.splitlines()), 10)


class ParseTopicsTests(SimpleTestCase):
    def setUp(self):
        self.issues = trending_topics.parse_issues(fake_response(SEARCH_TEXT, **SEARCH_SOURCES), GROUP)

    def test_topics_point_at_a_searched_issue_or_at_search_demand(self):
        topics = trending_topics.parse_topics(fake_response(TOPIC_TEXT, chunks=()), GROUP, self.issues)

        self.assertEqual(
            [item["keyword"] for item in topics["construction_work"]],
            ["건설현장 위험성평가 개정 고시에 맞춰 바꿀 점검 항목"],
        )
        self.assertEqual([item["keyword"] for item in topics["bim"]], [
            "Revit 2027 업데이트 후 프로젝트 템플릿에서 먼저 확인할 것",
            "Revit 패밀리 파라미터를 정리하는 순서",
        ])
        revit, family = topics["bim"]
        self.assertEqual(revit["source_url"], "https://redirect/2")
        self.assertEqual(revit["source"], "autodesk.com")
        self.assertIn("웹 검색 이슈 · Autodesk가 12월 2일 Revit 2027을 출시했다.", revit["reason"])
        self.assertIn("글 방향: 업그레이드 전 확인 순서", revit["reason"])
        self.assertEqual(revit["category"], "REVIT/BIM")
        self.assertEqual(revit["search_keyword"], "레빗 2027")
        self.assertTrue(family["reason"].startswith("검색 수요"))
        self.assertEqual(family["source_url"], "")
        # 근거 조각이 없는 이슈는 출처 칸을 비운다.
        self.assertEqual(topics["construction_work"][0]["source_url"], "")

    def test_topic_goes_to_the_category_its_issue_came_from(self):
        text = "construction_work\t2\tRevit 2027 업데이트 후 프로젝트 템플릿에서 먼저 확인할 것\t확인 순서\t레빗 2027"
        topics = trending_topics.parse_topics(fake_response(text), GROUP, self.issues)
        self.assertEqual(topics["construction_work"], [])
        self.assertEqual(topics["bim"][0]["category"], "REVIT/BIM")

    def test_four_columns_leave_the_search_term_empty(self):
        topics = trending_topics.parse_topics(
            fake_response("bim\t2\tRevit 2027 업데이트 후 템플릿에서 먼저 확인할 것\t확인 순서"), GROUP, self.issues,
        )
        self.assertEqual(topics["bim"][0]["search_keyword"], "")

    def test_search_term_must_appear_in_the_topic(self):
        # 2026-12-07 운영: "위반건축물 양성화…" 주제에 "청약"(월 42,300회)이 붙어 순위가 올라갔다.
        text = "\n".join([
            "construction_work\t1\t위험성평가 개정 고시로 바뀐 현장 점검표 정리\t점검표\t청약",
            "construction_work\t0\t건설 현장 필수 법정 의무 교육 이수 방법\t교육 종류\t연구실안전교육",
            "construction_work\t0\t건설 현장 드론 4종 자격 취득 가이드\t취득 순서\t드론4종자격증",
            "bim\t0\t실무 도면 검토를 위한 캐드 뷰어 프로그램 활용법\t뷰어 비교\tDWG뷰어",
        ])
        topics = trending_topics.parse_topics(fake_response(text), GROUP, self.issues)

        issue_topic, drone = topics["construction_work"]
        # 이슈 주제는 남기되 엉뚱한 검색어의 검색수는 붙이지 않는다.
        self.assertEqual(issue_topic["search_keyword"], "")
        # 검색 수요 주제는 그 검색어가 주제에 들어 있을 때만 남는다(띄어쓰기·어미 차이는 봐준다).
        self.assertEqual(drone["search_keyword"], "드론4종자격증")
        self.assertEqual(topics["bim"], [])

    def test_topic_prompt_lists_the_issues_and_does_not_search(self):
        prompt = trending_topics.build_prompt(GROUP, self.issues)
        self.assertIn("2. [bim] Autodesk가 12월 2일 Revit 2027을 출시했다.", prompt)
        self.assertIn("이 목록의 사실만 근거로", prompt)
        self.assertIn("실무에서 무엇을 확인·준비·바꿔야 하는지", prompt)
        self.assertIn("인명 사고", prompt)
        self.assertIn("탭 문자로 정확히 5칸", prompt)
        self.assertNotIn("Google 검색으로 최근", prompt)


class SearchDemandTests(SimpleTestCase):
    def test_prompt_lists_popular_searches_only_when_given(self):
        self.assertNotIn("월간 검색수", trending_topics.build_prompt(GROUP))
        prompt = trending_topics.build_prompt(GROUP, popular={"bim": [{"keyword": "레빗 단축키", "monthly": 2400}]})
        self.assertIn("- bim: 레빗 단축키(2,400)", prompt)
        self.assertIn("꾸준한 검색 수요", prompt)
        self.assertIn("이슈 번호는 0", prompt)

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

    def test_topics_without_a_search_term_are_not_looked_up(self):
        # 긴 주제문을 넣으면 검색광고 API가 400을 돌려주어 같은 묶음의 검색수까지 잃었다(2026-12-07 운영).
        items = [
            {"keyword": "주제 A", "search_keyword": "", "reason": "웹 검색 이슈 · A"},
            {"keyword": "주제 B", "search_keyword": "검색어 B", "reason": "검색 수요 · B"},
        ]
        with mock.patch.object(trending_topics.naver_searchad, "is_configured", return_value=True), \
                mock.patch.object(trending_topics.naver_searchad, "monthly_searches",
                                  return_value={"검색어 B": 900}) as lookup:
            ranked = trending_topics.rank_by_searches([dict(item) for item in items])
        lookup.assert_called_once_with(["검색어 B"])
        self.assertEqual([item["keyword"] for item in ranked], ["주제 B", "주제 A"])
        self.assertEqual(ranked[1]["reason"], "웹 검색 이슈 · A")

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


    def test_a_search_still_running_is_not_started_again(self):
        # 검색 한 번에 30~60초가 걸린다. 그동안 다음 카테고리 조회가 같은 검색을 또
        # 시작하거나, 카테고리마다 처음부터 다시 기다리면 안 된다.
        release = threading.Event()
        calls = []

        def slow_fetch(group):
            calls.append(tuple(group))
            release.wait(5)

        with mock.patch.object(trending_topics, "WAIT_SECONDS", 0.2), \
                mock.patch.object(trending_topics, "_fetch_group", side_effect=slow_fetch):
            started = time.monotonic()
            self.assertEqual(trending_topics.trending_topic_items("bim"), [])
            self.assertEqual(trending_topics.trending_topic_items("construction_work"), [])
            self.assertEqual(trending_topics.trending_topic_items("program"), [])
            elapsed = time.monotonic() - started
            release.set()

        self.assertEqual(len(calls), len(trending_topics.CATEGORY_GROUPS))
        # 세 카테고리가 같은 마감(검색 시작 + WAIT_SECONDS)까지만 기다린다.
        self.assertLess(elapsed, 0.6)

    def test_the_button_waits_for_a_search_the_page_already_started(self):
        # 관리 화면을 열 때 검색을 시작해 두면, 곧바로 버튼을 눌러도 그 결과를 기다려 쓴다.
        def fetch(group):
            time.sleep(0.1)
            for category in group:
                self.cache.set(trending_topics._cache_key(category), [{"keyword": f"{category} 주제"}], 60)

        with mock.patch.object(trending_topics, "WAIT_SECONDS", 5), \
                mock.patch.object(trending_topics, "_fetch_group", side_effect=fetch) as fetch_mock:
            trending_topics.warm_up()
            self.assertEqual(trending_topics.trending_topic_items("bim"), [{"keyword": "bim 주제"}])
            self.assertEqual(trending_topics.trending_topic_items("program"), [{"keyword": "program 주제"}])
        self.assertEqual(fetch_mock.call_count, len(trending_topics.CATEGORY_GROUPS))


class FetchGroupTests(SimpleTestCase):
    def setUp(self):
        self.cache = LocMemCache("trending-fetch-test", {})
        self.cache.clear()
        patcher = mock.patch.object(trending_topics, "_cache", return_value=self.cache)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _client(self, *responses):
        models = mock.Mock()
        models.generate_content.side_effect = list(responses)
        return mock.Mock(models=models), models.generate_content

    def test_searches_first_then_writes_topics_without_search(self):
        client, generate = self._client(
            fake_response(SEARCH_TEXT, **SEARCH_SOURCES),
            fake_response(TOPIC_TEXT, chunks=()),
        )
        with mock.patch("core.ai_writer.get_gemini_client", return_value=client), \
                mock.patch.object(trending_topics, "popular_keywords_for", return_value={}):
            topics = trending_topics._fetch_group(GROUP)

        search_call, topic_call = generate.call_args_list
        self.assertEqual(search_call.kwargs["model"], trending_topics.SEARCH_MODEL)
        self.assertTrue(search_call.kwargs["config"].tools)
        self.assertEqual(topic_call.kwargs["model"], trending_topics.TOPIC_MODEL)
        self.assertFalse(topic_call.kwargs["config"].tools)
        self.assertIn("2. [bim] Autodesk", topic_call.kwargs["contents"])
        self.assertEqual(len(topics["bim"]), 2)
        self.assertEqual(len(self.cache.get(trending_topics._cache_key("bim"))), 2)

    def test_ungrounded_search_without_popular_keywords_stops_there(self):
        client, generate = self._client(fake_response(SEARCH_TEXT, chunks=()))
        with mock.patch("core.ai_writer.get_gemini_client", return_value=client), \
                mock.patch.object(trending_topics, "popular_keywords_for", return_value={}):
            topics = trending_topics._fetch_group(GROUP)

        self.assertEqual(generate.call_count, 1)
        self.assertEqual(topics, {})
        self.assertEqual(self.cache.get(trending_topics._cache_key("bim")), [])

    def test_search_uses_a_model_that_really_searches(self):
        # gemini-2.5-flash로 부르면 검색하지 않는 gemini-3.5-flash-lite가 답했다(2026-12-07).
        self.assertNotIn("2.5", trending_topics.SEARCH_MODEL)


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
