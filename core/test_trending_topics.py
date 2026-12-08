import threading
import time
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.cache.backends.locmem import LocMemCache
from django.test import SimpleTestCase, TestCase

from core import gpt_ai, naver_news, trending_topics
from core.test_gpt_ai import citation, search_response


GROUP = ["construction_work", "bim"]

# 1단계(검색) 답
SEARCH_TEXT = "\n".join([
    "construction_work: 고용노동부가 11월 28일 위험성평가 고시를 개정해 12월부터 시행한다.",
    "- **bim**: Autodesk가 12월 2일 Revit 2027을 출시했다. ([autodesk.com](https://redirect/2))",
    "construction_work: 철거 현장 붕괴로 작업자 사망, 경찰이 원인 조사에 착수했다.",
    "tech: 다른 묶음의 카테고리는 버린다고 적힌 줄이다.",
    "찾은 이슈는 위와 같습니다.",
])
BIM_CITE = "([autodesk.com](https://redirect/2))"


def search_result(text=SEARCH_TEXT, searched=True):
    """GPT 웹 검색 답(gpt_ai.SearchResult). bim 줄에만 인용이 붙는다."""
    cites = [citation(text, BIM_CITE, "https://redirect/2", "autodesk.com")] if searched and BIM_CITE in text else []
    listed = [("moel.go.kr", "https://redirect/1")] if searched else []
    return gpt_ai.read_search_response(search_response(text, cites, searched=searched, listed=listed))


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
        issues = trending_topics.parse_issues(search_result(), GROUP)

        self.assertEqual([(issue["category"], issue["text"]) for issue in issues], [
            ("construction_work", "고용노동부가 11월 28일 위험성평가 고시를 개정해 12월부터 시행한다."),
            ("bim", "Autodesk가 12월 2일 Revit 2027을 출시했다."),
        ])
        self.assertEqual(issues[1]["source"], {"uri": "https://redirect/2", "title": "autodesk.com"})
        self.assertIsNone(issues[0]["source"])

    def test_answer_without_web_search_is_dropped(self):
        # 검색하지 않은 답은 모델 기억으로 지어낸 이슈일 수 있다.
        self.assertEqual(trending_topics.parse_issues(search_result(searched=False), GROUP), [])

    def test_search_prompt_is_short_and_asks_only_for_recent_issues(self):
        prompt = trending_topics.build_search_prompt(GROUP)
        self.assertIn("웹 검색으로 최근 14일", prompt)
        self.assertIn("construction_work: 건설실무 — 새 공법", prompt)
        self.assertIn("기술적으로 의견을 낼 만한 중요한 소식", prompt)
        self.assertIn("안전점검·캠페인", prompt)
        self.assertIn("인명 사고", prompt)
        self.assertNotIn("TAB", prompt)
        self.assertLessEqual(len(prompt.splitlines()), 10)

    def test_safety_pr_and_extra_safety_issues_are_dropped(self):
        text = "\n".join([
            "construction_work: 국토부가 12월 3일 거푸집 존치기간 기준을 개정했다 / 동절기 탈형 시점 판단이 바뀐다.",
            "construction_work: 대구도시개발공사가 동절기 특별 안전 점검을 했다.",
            "construction_work: 고용노동부가 위험성평가 고시를 개정했다 / 점검표가 바뀐다.",
            "construction_work: 국토부가 AI 안전관리 시스템 의무화 기준을 냈다 / 센서 설치 기준.",
        ])
        issues = trending_topics.parse_issues(search_result(text), GROUP)
        self.assertEqual([issue["text"].split()[0] for issue in issues], ["국토부가", "고용노동부가"])
        self.assertIn("거푸집", issues[0]["text"])
        self.assertTrue(all(issue["origin"] == "web" for issue in issues))


class ParseTopicsTests(SimpleTestCase):
    def setUp(self):
        self.issues = trending_topics.parse_issues(search_result(), GROUP)

    def test_topics_point_at_a_searched_issue_or_at_search_demand(self):
        topics = trending_topics.parse_topics(TOPIC_TEXT, GROUP, self.issues)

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
        self.assertIn("기술 의견 방향: 업그레이드 전 확인 순서", revit["reason"])
        self.assertEqual(revit["category"], "REVIT/BIM")
        self.assertEqual(revit["search_keyword"], "레빗 2027")
        self.assertTrue(family["reason"].startswith("검색 수요"))
        self.assertEqual(family["source_url"], "")
        # 근거 조각이 없는 이슈는 출처 칸을 비운다.
        self.assertEqual(topics["construction_work"][0]["source_url"], "")

    def test_topic_goes_to_the_category_its_issue_came_from(self):
        text = "construction_work\t2\tRevit 2027 업데이트 후 프로젝트 템플릿에서 먼저 확인할 것\t확인 순서\t레빗 2027"
        topics = trending_topics.parse_topics(text, GROUP, self.issues)
        self.assertEqual(topics["construction_work"], [])
        self.assertEqual(topics["bim"][0]["category"], "REVIT/BIM")

    def test_four_columns_leave_the_search_term_empty(self):
        topics = trending_topics.parse_topics(
            "bim\t2\tRevit 2027 업데이트 후 템플릿에서 먼저 확인할 것\t확인 순서", GROUP, self.issues,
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
        topics = trending_topics.parse_topics(text, GROUP, self.issues)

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
        self.assertIn("기술적으로 무엇을 뜻하는지", prompt)
        self.assertIn("기술 의견 방향", prompt)
        self.assertIn("인명 사고", prompt)
        self.assertIn("탭 문자로 정확히 5칸", prompt)
        self.assertNotIn("웹 검색으로 최근 14일 안에", prompt)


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
        written = mock.patch.object(trending_topics, "written_titles_for", return_value={})
        written.start()
        self.addCleanup(written.stop)

    def test_searches_first_then_writes_topics_without_search(self):
        with mock.patch.object(gpt_ai, "search", return_value=search_result()) as search, \
                mock.patch.object(gpt_ai, "generate_text", return_value=TOPIC_TEXT) as write, \
                mock.patch.object(trending_topics, "popular_keywords_for", return_value={}):
            topics = trending_topics._fetch_group(GROUP)

        self.assertIn("웹 검색으로 최근 14일", search.call_args.args[0])
        self.assertEqual(search.call_args.kwargs["max_searches"], trending_topics.SEARCH_CALLS_PER_GROUP)
        self.assertIn("2. [bim] Autodesk", write.call_args.args[0])
        self.assertEqual(write.call_args.kwargs["model"], trending_topics.TOPIC_MODEL)
        self.assertEqual(len(topics["bim"]), 2)
        self.assertEqual(len(self.cache.get(trending_topics._cache_key("bim"))), 2)

    def test_ungrounded_search_without_popular_keywords_stops_there(self):
        with mock.patch.object(gpt_ai, "search", return_value=search_result(searched=False)), \
                mock.patch.object(gpt_ai, "generate_text") as write, \
                mock.patch.object(trending_topics, "popular_keywords_for", return_value={}):
            topics = trending_topics._fetch_group(GROUP)

        write.assert_not_called()
        self.assertEqual(topics, {})
        self.assertEqual(self.cache.get(trending_topics._cache_key("bim")), [])

    def test_search_and_topics_use_gpt(self):
        self.assertTrue(trending_topics.SEARCH_MODEL.startswith("gpt"))
        self.assertTrue(trending_topics.TOPIC_MODEL.startswith("gpt"))


class RecommendOrderTests(SimpleTestCase):
    def test_only_todays_topics_without_placeholders_or_repeats(self):
        trending = [
            {"keyword": "Revit 2027 업데이트 후 프로젝트 템플릿에서 먼저 확인할 것"},
            {"keyword": "REVIT/BIM 실무 핵심 주제 1"},
            {"keyword": "revit 2027 업데이트 후 프로젝트 템플릿에서 먼저 확인할 것"},
            {"keyword": "BIM 간섭검토에서 자주 놓치는 부분"},
        ]
        with mock.patch("core.trending_topics.trending_topic_items", return_value=trending), \
                mock.patch.object(naver_news, "_CBL_V30_PREVIOUS_RECOMMEND") as older:
            result = naver_news.recommend_keywords_from_news("bim")

        self.assertEqual(
            [item["keyword"] for item in result],
            ["Revit 2027 업데이트 후 프로젝트 템플릿에서 먼저 확인할 것", "BIM 간섭검토에서 자주 놓치는 부분"],
        )
        # 2026-12-08: 기본 글감·고정 글감·기사 제목 단계는 부르지 않는다.
        older.assert_not_called()

    def test_at_most_five_topics(self):
        trending = [{"keyword": f"BIM 주제 {letter}"} for letter in "가나다라마바사"]
        with mock.patch("core.trending_topics.trending_topic_items", return_value=trending):
            self.assertEqual(len(naver_news.recommend_keywords_from_news("bim")), 5)

    def test_search_failure_leaves_the_recommendations_empty(self):
        with mock.patch("core.trending_topics.trending_topic_items", side_effect=RuntimeError("down")), \
                mock.patch.object(naver_news, "_CBL_V30_PREVIOUS_RECOMMEND") as older:
            result = naver_news.recommend_keywords_from_news("bim")
        self.assertEqual(result, [])
        older.assert_not_called()


class RecommendButtonTests(SimpleTestCase):
    def test_button_text_has_no_second_sparkle(self):
        # 스타일시트가 ::before로 ✨를 붙이므로 글자에는 넣지 않는다.
        base = (Path(settings.BASE_DIR) / "core/templates/core/base.html").read_text(encoding="utf-8")
        self.assertNotIn("✨ 오늘자 키워드 추천", base)


def news_issue(category, title, outlets=1, url="https://news.example/1"):
    return {
        "category": category,
        "text": f"{title} — 요약",
        "source": {"uri": url, "title": title},
        "origin": "news",
        "outlets": outlets,
    }


class NewsIssueTests(SimpleTestCase):
    def test_web_issues_come_first_and_news_fills_without_repeating_a_story(self):
        web = trending_topics.parse_issues(search_result(), GROUP)
        news = [
            news_issue("bim", "Autodesk가 Revit 2027을 출시했다", url="https://news.example/dup"),
            news_issue("bim", "조달청, 공공 BIM 정보 입력 기준 표준화", 2, "https://news.example/2"),
            news_issue("construction_work", "한수원, SC 구조 실증으로 원전 공기 40% 단축", 11, "https://news.example/3"),
        ]
        merged = trending_topics.merge_issues(web, news, GROUP)
        self.assertEqual(
            [(issue["category"], issue["origin"]) for issue in merged],
            [("construction_work", "web"), ("construction_work", "news"), ("bim", "web"), ("bim", "news")],
        )
        self.assertNotIn("https://news.example/dup", [issue["source"]["uri"] for issue in merged if issue["source"]])

    def test_only_one_safety_issue_per_category(self):
        news = [
            news_issue("construction_work", "건설현장 AI 안전관리 시스템 의무화", url="https://news.example/a"),
            news_issue("construction_work", "스마트 안전장비 기준 개정 시행", url="https://news.example/b"),
        ]
        merged = trending_topics.merge_issues([], news, GROUP)
        self.assertEqual(len(merged), 1)

    def test_news_issue_topic_names_the_outlets_and_keeps_the_article(self):
        issues = [news_issue("construction_work", "한수원, SC 구조 실증으로 원전 공기 40% 단축", 11)]
        text = "construction_work\t1\t강판콘크리트(SC) 구조가 원전 공기를 줄이는 원리\t철근콘크리트 대비 시공 순서 차이\t강판콘크리트 구조"
        topic = trending_topics.parse_topics(text, GROUP, issues)["construction_work"][0]
        self.assertTrue(topic["reason"].startswith("뉴스 이슈 · 언론 11곳 · 한수원"))
        self.assertIn("기술 의견 방향: 철근콘크리트 대비 시공 순서 차이", topic["reason"])
        self.assertEqual(topic["source_url"], "https://news.example/1")
        from core.keyword_quality import SOURCE_TREND, source_kind
        self.assertEqual(source_kind(topic), SOURCE_TREND)

    def test_issue_line_shows_outlets_for_news(self):
        line = trending_topics._issue_line(3, news_issue("bim", "조달청, 공공 BIM 기준 표준화", 2))
        self.assertEqual(line, "3. [bim] 조달청, 공공 BIM 기준 표준화 — 요약 (네이버 뉴스 · 언론 2곳)")

    def test_second_safety_topic_is_dropped(self):
        issues = [
            news_issue("construction_work", "AI 안전관리 시스템 의무화", url="https://news.example/a"),
            news_issue("construction_work", "스마트 안전장비 기준 개정", url="https://news.example/b"),
        ]
        text = "\n".join([
            "construction_work\t1\tAI 안전관리 시스템 의무화로 바뀌는 현장 장비 기준\t센서 설치 위치\t-",
            "construction_work\t2\t스마트 안전장비 기준 개정 후 현장에서 확인할 점\t장비 사양\t-",
        ])
        self.assertEqual(len(trending_topics.parse_topics(text, GROUP, issues)["construction_work"]), 1)

    def test_demand_topics_skip_safety_searches_in_construction(self):
        with mock.patch("core.naver_searchad.is_configured", return_value=True), \
                mock.patch("core.naver_searchad.popular_keywords", return_value=[]) as popular:
            trending_topics.popular_keywords_for(["construction_work", "bim"])
        excludes = {call.args[0]: call.kwargs["exclude"] for call in popular.call_args_list}
        self.assertIn("안전", excludes["construction_work"])
        self.assertNotIn("안전", excludes["bim"])


class FetchGroupNewsTests(SimpleTestCase):
    def setUp(self):
        self.cache = LocMemCache("trending-news-test", {})
        self.cache.clear()
        patcher = mock.patch.object(trending_topics, "_cache", return_value=self.cache)
        patcher.start()
        self.addCleanup(patcher.stop)
        written = mock.patch.object(trending_topics, "written_titles_for", return_value={})
        written.start()
        self.addCleanup(written.stop)

    def test_news_articles_still_become_topics_when_web_search_fails(self):
        news = [news_issue("construction_work", "한수원, SC 구조 실증으로 원전 공기 40% 단축", 11)]
        text = "construction_work\t1\t강판콘크리트(SC) 구조가 원전 공기를 줄이는 원리\t시공 순서 차이\t강판콘크리트"
        with mock.patch.object(gpt_ai, "search", side_effect=RuntimeError("timeout")), \
                mock.patch.object(trending_topics, "news_issues_for", return_value=news), \
                mock.patch.object(gpt_ai, "generate_text", return_value=text) as write, \
                mock.patch.object(trending_topics, "popular_keywords_for", return_value={}):
            topics = trending_topics._fetch_group(GROUP)
        self.assertIn("(네이버 뉴스 · 언론 11곳)", write.call_args.args[0])
        self.assertEqual(len(topics["construction_work"]), 1)

    def test_missing_gpt_key_still_fails_the_group(self):
        with mock.patch.object(gpt_ai, "search", side_effect=gpt_ai.NotConfigured("no key")), \
                mock.patch.object(trending_topics, "news_issues_for", return_value=[]):
            with self.assertRaises(gpt_ai.NotConfigured):
                trending_topics._fetch_group(GROUP)


class LegacyNaverChainTests(SimpleTestCase):
    def test_naver_collect_uses_the_new_filter(self):
        from django.utils import timezone
        candidate = {
            "category": "construction_work", "title": "한수원, SC 구조 실증으로 원전 공기 40% 단축",
            "description": "강판콘크리트", "url": "https://news.example/3", "domain": "news.example",
            "published_at": timezone.localtime(), "outlets": 11, "score": 19,
        }
        with mock.patch("core.news_search.collect", return_value=[candidate]):
            items = naver_news._cbl_v24_collect("construction_work")
        self.assertEqual(items[0]["keyword"], candidate["title"])
        self.assertEqual(items[0]["source_url"], "https://news.example/3")
        self.assertTrue(items[0]["reason"].startswith("네이버 뉴스 · 오늘 기사"))

    def test_overseas_sources_are_not_fetched(self):
        self.assertEqual(naver_news._cbl_v28_fetch_gdelt("bim"), [])
        self.assertEqual(naver_news._cbl_v28_fetch_official("bim"), [])

    def test_news_item_filter_drops_safety_pr(self):
        self.assertFalse(naver_news._cbl_v26_is_good_news_item(
            "construction_work", {"keyword": "대구도시개발공사, 대구대공원 조성 현장 동절기 특별 안전 점검"},
        ))
        self.assertTrue(naver_news._cbl_v26_is_good_news_item(
            "construction_work", {"keyword": "신공법 도입 전에 시공성을 검토하는 기준", "source": "CBL 기본추천"},
        ))

    def test_fallback_topics_no_longer_lead_with_safety(self):
        fallback = naver_news.CBL_TODAY_FALLBACK_KEYWORDS_V25["construction_work"]
        self.assertNotIn("건설 안전관리 실무 체크포인트", fallback)
        self.assertFalse(any("안전" in keyword for keyword in fallback))



class WrittenTitlesTests(TestCase):
    """주제 단계가 이미 쓴 글을 보고 같은 주제를 다시 내지 않게 한다(2026-12-08)."""

    def test_titles_are_listed_per_category_newest_first_without_tags(self):
        from core.models import Post

        Post.objects.create(title="BIM 간섭검토 기본", content="본문", category="bim", is_published=True)
        Post.objects.create(title="<b>Revit 2027</b> 템플릿 점검", content="본문", category="bim", is_published=False)
        Post.objects.create(title="공사일보 양식", content="본문", category="construction_work", is_published=True)
        Post.objects.create(title="다른 카테고리 글", content="본문", category="program", is_published=True)

        titles = trending_topics.written_titles_for(GROUP)

        self.assertEqual(titles["bim"], ["Revit 2027 템플릿 점검", "BIM 간섭검토 기본"])
        self.assertEqual(titles["construction_work"], ["공사일보 양식"])
        self.assertNotIn("program", titles)

    def test_prompt_shows_written_titles_and_forbids_repeats(self):
        prompt = trending_topics.build_prompt(GROUP, written={"bim": ["Revit 2027 템플릿 점검", "BIM 간섭검토 기본"]})
        self.assertIn("이 블로그에 이미 있는 글(카테고리별 최근 제목):", prompt)
        self.assertIn("- bim: Revit 2027 템플릿 점검 / BIM 간섭검토 기본", prompt)
        self.assertIn("표현만 바꾼 주제도 같은 주제다", prompt)
        self.assertNotIn("이미 있는 글", trending_topics.build_prompt(GROUP))

    def test_topic_stage_receives_the_written_titles(self):
        cache = LocMemCache("trending-written-test", {})
        with mock.patch.object(trending_topics, "_cache", return_value=cache), \
                mock.patch.object(trending_topics, "written_titles_for", return_value={"bim": ["BIM 간섭검토 기본"]}), \
                mock.patch.object(trending_topics, "news_issues_for", return_value=[]), \
                mock.patch.object(gpt_ai, "search", return_value=search_result()), \
                mock.patch.object(gpt_ai, "generate_text", return_value=TOPIC_TEXT) as write, \
                mock.patch.object(trending_topics, "popular_keywords_for", return_value={}):
            trending_topics._fetch_group(GROUP)
        self.assertIn("- bim: BIM 간섭검토 기본", write.call_args.args[0])
