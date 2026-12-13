import base64
import hashlib
import hmac
from datetime import date
from unittest import mock

from django.core.cache.backends.locmem import LocMemCache
from django.test import SimpleTestCase

from core import naver_searchad as searchad

KEYS = {
    "NAVER_SEARCHAD_CUSTOMER_ID": "1234567",
    "NAVER_SEARCHAD_API_KEY": "access-license",
    "NAVER_SEARCHAD_SECRET_KEY": "secret",
}


def response(rows):
    fake = mock.Mock()
    fake.json.return_value = {"keywordList": rows}
    fake.raise_for_status.return_value = None
    return fake


class SearchAdBasicsTests(SimpleTestCase):
    def test_counts_handle_the_under_ten_marker(self):
        self.assertEqual(searchad.to_count(1230), 1230)
        self.assertEqual(searchad.to_count("< 10"), searchad.LOW_COUNT)
        self.assertEqual(searchad.to_count("2,400"), 2400)
        self.assertEqual(searchad.to_count(None), 0)

    def test_signature_is_hmac_sha256_of_time_method_and_path(self):
        expected = base64.b64encode(
            hmac.new(b"secret", b"1700000000000.GET./keywordstool", hashlib.sha256).digest()
        ).decode()
        self.assertEqual(searchad.signature("1700000000000", "GET", "/keywordstool", "secret"), expected)

    def test_not_configured_without_all_three_keys(self):
        with mock.patch.object(searchad, "ENABLED", True), mock.patch.dict("os.environ", {}, clear=True):
            self.assertFalse(searchad.is_configured())
            self.assertEqual(searchad.monthly_searches(["공사일보 양식"]), {})
            self.assertEqual(searchad.opportunity_keywords("bim"), [])


class SearchAdLookupTests(SimpleTestCase):
    def setUp(self):
        self.cache = LocMemCache("searchad-test", {})
        self.cache.clear()
        for patcher in (
            mock.patch.object(searchad, "ENABLED", True),
            mock.patch.object(searchad, "_cache", return_value=self.cache),
            mock.patch.dict("os.environ", KEYS),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_monthly_searches_adds_pc_and_mobile_and_caches(self):
        rows = [
            {"relKeyword": "공사일보양식", "monthlyPcQcCnt": 1200, "monthlyMobileQcCnt": 2000, "compIdx": "중간"},
            {"relKeyword": "레빗단축키", "monthlyPcQcCnt": "< 10", "monthlyMobileQcCnt": 30},
        ]
        with mock.patch.object(searchad.requests, "get", return_value=response(rows)) as get:
            counts = searchad.monthly_searches(["공사일보 양식", "레빗 단축키", "없는 키워드"])
            self.assertEqual(counts, {"공사일보 양식": 3200, "레빗 단축키": 35, "없는 키워드": 0})
            params = get.call_args.kwargs["params"]
            self.assertEqual(params["hintKeywords"], "공사일보양식,레빗단축키,없는키워드")
            headers = get.call_args.kwargs["headers"]
            self.assertEqual(headers["X-Customer"], "1234567")
            self.assertEqual(headers["X-API-KEY"], "access-license")
            # 두 번째부터는 캐시에서 꺼낸다.
            self.assertEqual(searchad.monthly_searches(["공사일보 양식"]), {"공사일보 양식": 3200})
            self.assertEqual(get.call_count, 1)

    def test_requests_go_five_hints_at_a_time(self):
        keywords = [f"키워드{i}" for i in range(7)]
        with mock.patch.object(searchad.requests, "get", return_value=response([])) as get:
            searchad.monthly_searches(keywords)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(len(get.call_args_list[0].kwargs["params"]["hintKeywords"].split(",")), 5)

    def test_api_error_returns_what_it_has(self):
        with mock.patch.object(searchad.requests, "get", side_effect=RuntimeError("401")):
            self.assertEqual(searchad.monthly_searches(["공사일보 양식"]), {})

    def test_opportunity_keywords_are_scored_filtered_and_cached(self):
        rows = [
            {"relKeyword": "BIM", "monthlyPcQcCnt": 3000, "monthlyMobileQcCnt": 1000},
            {"relKeyword": "레빗단축키", "monthlyPcQcCnt": 800, "monthlyMobileQcCnt": 700},
            {"relKeyword": "레빗사망사고", "monthlyPcQcCnt": 5000, "monthlyMobileQcCnt": 0},
            {"relKeyword": "레빗강좌무료", "monthlyPcQcCnt": 20, "monthlyMobileQcCnt": 30},
        ]
        with mock.patch.object(searchad.requests, "get", return_value=response(rows)) as get:
            picked = searchad.opportunity_keywords("bim", exclude=("사망",), today=date(2026, 6, 1))
            # 답을 찾는 긴 검색어(단축키)가 검색수만 많은 머리 키워드보다 앞선다. 월 150회 미만은 뺀다.
            self.assertEqual([item["keyword"] for item in picked], ["레빗단축키", "BIM"])
            self.assertEqual(picked[1]["monthly"], 4000)
            calls = get.call_count
            searchad.opportunity_keywords("bim", today=date(2026, 6, 1))
            self.assertEqual(get.call_count, calls)
            # 연관 키워드로 받은 검색수는 다음 조회에 그대로 쓴다.
            self.assertEqual(searchad.monthly_searches(["레빗 단축키"]), {"레빗 단축키": 1500})
            self.assertEqual(get.call_count, calls)


    def test_hundreds_of_related_keywords_take_few_cache_entries(self):
        # 2026-12-07 운영: 연관 키워드마다 캐시에 넣어 external_api 캐시가 몇 분마다
        # 1000개를 넘겨 무작위로 지워졌다.
        rows = [{"relKeyword": f"레빗연관{i}", "monthlyPcQcCnt": 200 + i, "monthlyMobileQcCnt": 0} for i in range(300)]
        with mock.patch.object(searchad.requests, "get", return_value=response(rows)):
            searchad.opportunity_keywords("bim", limit=8)
            searchad.monthly_searches(["공사일보 양식", "레빗 단축키"])
        self.assertLessEqual(len(self.cache._cache), 12)


class CategoryRelevanceTests(SearchAdLookupTests):
    def test_only_keywords_about_the_category_are_kept(self):
        # 실제 서버에서 BIM 출발 키워드로 받은 연관 검색어
        rows = [
            {"relKeyword": "내일배움카드", "monthlyPcQcCnt": 33900, "monthlyMobileQcCnt": 100000},
            {"relKeyword": "국민취업지원제도", "monthlyPcQcCnt": 21000, "monthlyMobileQcCnt": 70000},
            {"relKeyword": "오토데스크", "monthlyPcQcCnt": 9000, "monthlyMobileQcCnt": 2410},
            {"relKeyword": "IFC", "monthlyPcQcCnt": 4000, "monthlyMobileQcCnt": 6320},
            {"relKeyword": "국비지원", "monthlyPcQcCnt": 5000, "monthlyMobileQcCnt": 5050},
            {"relKeyword": "캐드", "monthlyPcQcCnt": 6000, "monthlyMobileQcCnt": 3300},
            {"relKeyword": "레빗국비지원", "monthlyPcQcCnt": 100, "monthlyMobileQcCnt": 200},
        ]
        with mock.patch.object(searchad.requests, "get", return_value=response(rows)):
            picked = [item["keyword"] for item in searchad.opportunity_keywords("bim")]
        self.assertEqual(set(picked), {"오토데스크", "IFC", "캐드", "레빗국비지원"})
