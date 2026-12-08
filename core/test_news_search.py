from datetime import date, timedelta
from email.utils import format_datetime
from unittest import mock

from django.core.cache.backends.locmem import LocMemCache
from django.test import SimpleTestCase
from django.utils import timezone

from core import news_search


def raw(title, url, days_ago=0.1, description="", now=None):
    """네이버 뉴스 API의 기사 한 건 모양."""
    now = now or timezone.localtime()
    return {
        "title": title,
        "description": description,
        "originallink": url,
        "link": url,
        "pubDate": format_datetime(now - timedelta(days=days_ago)),
    }


# 운영에서는 카테고리마다 300건 안팎의 제목을 받는다. 흔한 말과 드문 말을 가르려면
# 이야기와 상관없는 제목도 함께 있어야 한다(목록에서는 걸러진다). '기준 개정'처럼 흔한 말도 섞는다.
FILLER = [
    raw(f"[포토] {place} {phrase} {number}일", f"https://filler.example/{place}-{number}-{index}")
    for index, phrase in enumerate(("건설 현장 기준 개정 설명", "공사비 인상 건설 업계", "건설 기술 인증 현장", "겨울 축제 교통 통제"))
    for place in ("서울", "부산", "대구", "광주", "대전", "울산", "세종", "수원")
    for number in (3, 5, 7)
]


class FilterTests(SimpleTestCase):
    """2026-12-08 운영에서 실제로 나온 제목들."""

    def test_safety_pr_accidents_and_trials_are_dropped(self):
        for title in [
            "남부발전, 건설 안전 뮤지컬 영상으로 장관상 수상",
            "반도 건설 , 협력사 임직원 안전 문화체험교육·외국인 근로자 간담회",
            "6명 숨진 부산 리조트 화재 시공사 삼정 대표들 1심 징역 7년(종합)",
            "대구도시개발공사, 대구대공원 조성 현장 동절기 특별 안전 점검",
            "국토부·고용부, 건설 추락사고 예방 콘텐츠 16점 선정",
            "안성시, 건설 인 역량강화 교육",
        ]:
            with self.subTest(title=title):
                self.assertFalse(news_search.accepts("construction_work", title))

    def test_technical_news_is_kept(self):
        for category, title in [
            ("construction_work", "국토부, 콘크리트 거푸집 존치기간 기준 개정…동절기 품질 강화"),
            ("construction_work", "CJ대한통운 건설부문, 차세대 방수공법 건설신기술 인증"),
            ("construction_tech", "현대건설, 철근 배근 로봇 현장 실증 착수"),
            ("construction_real", "정비사업 공사비 검증 기준 개정…증액 분쟁 줄인다"),
            ("bim", "조달청 \"공공 분야 BIM 활용 확대, 정보 입력 기준 표준화\""),
            ("tech_data_security", "윈도우 서버 원격코드 실행 취약점 긴급 패치"),
        ]:
            with self.subTest(title=title):
                self.assertTrue(news_search.accepts(category, title))

    def test_safety_news_needs_a_rule_change_or_new_technology(self):
        self.assertTrue(news_search.accepts("construction_work", "건설현장 AI 안전관리 시스템 의무화 추진"))
        self.assertFalse(news_search.accepts("construction_work", "건설현장 안전관리 강화 당부"))

    def test_apartment_sales_ads_and_stock_news_are_dropped(self):
        self.assertFalse(news_search.accepts("construction_real", "롯데건설, '서초 롯데캐슬 아트팰리스' 146가구 분양"))
        self.assertFalse(news_search.accepts("construction_real", "[이번주 청약 길잡이] 전국 9666가구 분양"))
        self.assertFalse(news_search.accepts("tech_ai_development", "AI 관련주 급등, 목표가 상향"))
        self.assertFalse(news_search.accepts("tech_data_security", "랜섬웨어 조직 일당 검거"))

    def test_unrelated_categories_do_not_match(self):
        # 생활 기업의 AI 기사는 건설 기술이 아니다.
        self.assertFalse(news_search.accepts("construction_tech", "[오늘의유통] CJ제일제당, AI 제조 혁신"))
        # 보험 설계사·반도체 설계는 건축 설계 자동화가 아니다.
        self.assertFalse(news_search.accepts("dynamo_automation", "한화생명, 'FP AI 비서' 도입… 설계사 업무에 AI 적용"))
        self.assertFalse(news_search.accepts("four_d_five_d", "조달청 내년도 예산 3749억원…혁신조달·인공지능·공정 조달 중점"))

    def test_english_words_match_whole_words_only(self):
        self.assertFalse(news_search._has("He said the domain", ["AI"]))
        self.assertTrue(news_search._has("AI가 바꾸는 현장", ["AI"]))
        self.assertTrue(news_search._has("오픈AI 새 모델", ["AI"]))


class OwnerTests(SimpleTestCase):
    def test_article_goes_to_the_category_it_fits_best(self):
        self.assertEqual(news_search.owner("NHN클라우드 해킹에 악용된 GPU 드라이버 취약점"), "tech_data_security")
        self.assertEqual(news_search.owner("현대건설, 철근 배근 로봇 현장 실증 착수"), "construction_tech")
        self.assertEqual(news_search.owner("CJ대한통운 건설부문, 차세대 방수공법 건설신기술 인증"), "construction_work")
        self.assertEqual(news_search.owner("동원건설산업, AI가 건설현장 공정률 실시간 분석"), "four_d_five_d")
        self.assertIsNone(news_search.owner("오늘의 날씨"))


class RankTests(SimpleTestCase):
    def setUp(self):
        self.now = timezone.localtime()

    def test_story_covered_by_many_outlets_comes_first_once(self):
        items = [
            raw("CJ대한통운 건설부문, 차세대 방수공법 건설신기술 인증", "https://a.example/1"),
            raw("현대엔지니어링 공동개발 방수공법, 건설신기술 인증", "https://b.example/1"),
            raw("CJ 건설, 방수공법 신기술 인증 획득", "https://c.example/1"),
            raw("현대엔지니어링, 방수공법 건설신기술 인증…협력사와 연구개발", "https://d.example/1"),
            raw("국토부, 콘크리트 거푸집 존치기간 기준 개정", "https://e.example/1"),
        ]
        picked = news_search.rank("construction_work", items + FILLER, now=self.now)
        self.assertEqual(len(picked), 2)
        self.assertIn("방수공법", picked[0]["title"])
        self.assertEqual(picked[0]["outlets"], 4)
        self.assertEqual(picked[1]["outlets"], 1)

    def test_old_articles_and_duplicate_urls_are_skipped(self):
        items = [
            raw("국토부, 콘크리트 거푸집 존치기간 기준 개정", "https://e.example/1", days_ago=20),
            raw("현대건설, 철근 배근 로봇 현장 실증 착수", "https://f.example/1"),
            raw("현대건설, 철근 배근 로봇 현장 실증 착수", "https://f.example/1"),
        ]
        picked = news_search.rank("construction_tech", items, now=self.now)
        self.assertEqual([item["url"] for item in picked], ["https://f.example/1"])

    def test_only_one_safety_article(self):
        items = [
            raw("철골 공사 안전 기준 개정 시행", "https://x.example/1"),
            raw("타워크레인 현장 안전 고시 강화", "https://y.example/1"),
            raw("국토부, 콘크리트 거푸집 존치기간 기준 개정", "https://z.example/1"),
        ]
        picked = news_search.rank("construction_work", items + FILLER, now=self.now)
        self.assertEqual(len(picked), 2)
        self.assertEqual(sum(news_search.is_safety(item["title"]) for item in picked), 1)

    def test_at_most_two_articles_per_outlet(self):
        items = [
            raw("국토부, 콘크리트 거푸집 존치기간 기준 개정", "https://a.example/3"),
            raw("시멘트 가격 인상에 공사비 지수 최고치", "https://a.example/4"),
            raw("레미콘 품질 기준 강화…현장 시험 늘린다", "https://a.example/5"),
        ]
        picked = news_search.rank("construction_work", items + FILLER, now=self.now)
        self.assertEqual(len(picked), news_search.MAX_PER_DOMAIN)


class QueryTests(SimpleTestCase):
    def test_safety_is_not_a_search_word_any_more(self):
        for category, profile in news_search.PROFILES.items():
            with self.subTest(category=category):
                self.assertFalse(any("안전" in query for query in profile["queries"]))

    def test_fixed_queries_stay_and_the_rest_rotate_by_day(self):
        monday = news_search.queries_for("construction_work", date(2026, 12, 7))
        tuesday = news_search.queries_for("construction_work", date(2026, 12, 8))
        self.assertEqual(len(monday), news_search.QUERIES_PER_DAY)
        self.assertEqual(monday[:3], news_search.PROFILES["construction_work"]["queries"][:3])
        self.assertEqual(monday[:3], tuesday[:3])
        self.assertNotEqual(monday[3:], tuesday[3:])

    def test_every_category_has_a_profile(self):
        from core.ai_topic_pool import CATEGORY_LABELS

        for category in ["construction_work", "construction_tech", "construction_real", "bim",
                         "dynamo_automation", "four_d_five_d", "tech_ai_development", "tech_data_security",
                         "tech_server_software", "program", "tool_recommend"]:
            self.assertIn(category, news_search.PROFILES)
            self.assertIn(category, CATEGORY_LABELS)


class CollectTests(SimpleTestCase):
    def setUp(self):
        self.cache = LocMemCache("news-search-test", {})
        self.cache.clear()
        for patcher in [
            mock.patch.object(news_search, "ENABLED", True),
            mock.patch.object(news_search, "_cache", return_value=self.cache),
        ]:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_disabled_under_the_test_command(self):
        with mock.patch.object(news_search, "ENABLED", False), \
                mock.patch.object(news_search, "_fetch") as fetch:
            self.assertEqual(news_search.collect("construction_work"), [])
        fetch.assert_not_called()

    def test_results_are_cached_for_the_day(self):
        items = [raw("국토부, 콘크리트 거푸집 존치기간 기준 개정", "https://e.example/1")]
        with mock.patch.object(news_search, "_fetch", return_value=items) as fetch:
            first = news_search.collect("construction_work")
            second = news_search.collect("construction_work")
        self.assertEqual(fetch.call_count, news_search.QUERIES_PER_DAY)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 1)

    def test_when_every_query_fails_nothing_is_cached(self):
        with mock.patch.object(news_search, "_fetch", side_effect=RuntimeError("naver down")):
            self.assertEqual(news_search.collect("construction_work"), [])
        self.assertIsNone(self.cache.get(news_search._cache_key("construction_work")))

    def test_issue_and_recommendation_shapes(self):
        items = [raw("국토부, 콘크리트 거푸집 존치기간 기준 개정", "https://e.example/1", description="동절기 탈형 기준")]
        with mock.patch.object(news_search, "_fetch", return_value=items):
            candidate = news_search.collect("construction_work")[0]
        issue = news_search.as_issue(candidate)
        self.assertEqual(issue["origin"], "news")
        self.assertEqual(issue["source"]["uri"], "https://e.example/1")
        self.assertIn("동절기 탈형 기준", issue["text"])
        recommendation = news_search.as_recommendation(candidate)
        self.assertEqual(recommendation["category_slug"], "construction_work")
        self.assertTrue(recommendation["reason"].startswith("네이버 뉴스 · 오늘 기사"))
