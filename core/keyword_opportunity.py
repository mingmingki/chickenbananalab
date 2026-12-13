"""검색 기회 점수: 사람들이 찾고, 경쟁이 덜하고, 광고 단가가 붙는 키워드를 먼저 고른다.

자동글이 뉴스 위주로 주제를 고르면 글이 며칠 만에 검색에서 사라지고, 큰 언론사와 같은 검색어로
겨루게 된다. 그래서 네이버 검색광고 키워드 도구의 연관 키워드마다 아래 네 가지를 보고 점수를 매긴다.

- 수요: 월간 검색수(PC+모바일). 너무 적으면 찾는 사람이 없고, 너무 많으면(머리 키워드) 새 블로그가
  1페이지에 오를 수 없어서 범위 밖은 뺀다.
- 쉬움: 네이버 블로그 문서 수 ÷ 월간 검색수. 검색 한 번에 이미 쌓인 글이 적을수록 들어갈 틈이 있다.
- 광고 가치: 검색광고 경쟁도(compIdx)와 평균 노출 광고 수(plAvgDepth). 광고주가 몰리는 검색어일수록
  애드센스 단가가 높다.
- 정보 의도: 방법·신청·조건·비용처럼 답을 찾는 말이 들어간 긴 검색어는 글 하나로 답하기 좋다.

문서 수는 네이버 검색 API(블로그)로 세고, 키(NAVER_CLIENT_ID·SECRET)가 없거나 실패하면 모르는 값으로
두고 점수를 매긴다. 결과는 7일 캐시한다.
"""

import math
import re
import sys

import requests
from django.conf import settings
from django.core.cache import caches

BLOG_SEARCH_URL = "https://openapi.naver.com/v1/search/blog.json"
REQUEST_TIMEOUT_SECONDS = 8
CACHE_SECONDS = 7 * 24 * 60 * 60
CACHE_VERSION = "v1"

# 이 범위 밖의 월간 검색수는 주제 후보에서 뺀다.
MIN_MONTHLY = 150
MAX_MONTHLY = 60000

# 답을 찾는 검색어에 흔한 말(띄어쓰기 없이 비교).
INTENT_WORDS = (
    "방법", "신청", "조건", "대상", "기간", "일정", "비용", "가격", "요금", "계산", "서류", "차이", "비교",
    "추천", "순위", "정리", "뜻", "확인", "조회", "환급", "지원금", "혜택", "준비물", "코스", "시간",
    "예약", "해지", "변경", "발급", "기준", "금액", "지급일", "사용법", "단축키", "설정", "후기",
    "양식", "서식", "작성법", "단가", "계산식", "공식", "명령어", "오류", "해결", "독학", "자격증", "시험",
)

COMPETITION_VALUE = {"높음": 1.0, "중간": 0.75, "낮음": 0.5}

# 테스트 명령에서는 실제 API를 부르지 않는다.
ENABLED = not (len(sys.argv) > 1 and sys.argv[1] == "test")


def _cache():
    for alias in ("external_api", "default"):
        try:
            return caches[alias]
        except Exception:
            continue


def _compact(text):
    return re.sub(r"\s+", "", str(text or "")).lower()


def _doc_key(keyword):
    return f"cbl:blogdocs:{CACHE_VERSION}:{_compact(keyword)}"


def credentials():
    client_id = str(getattr(settings, "NAVER_CLIENT_ID", "") or "").strip()
    client_secret = str(getattr(settings, "NAVER_CLIENT_SECRET", "") or "").strip()
    if client_id and client_secret:
        return client_id, client_secret
    return None


def blog_document_count(keyword):
    """네이버 블로그 검색 결과 수. 모르면 None."""
    keyword = str(keyword or "").strip()
    if not keyword or not ENABLED:
        return None
    cache = _cache()
    cached = cache.get(_doc_key(keyword))
    if cached is not None:
        return cached if cached >= 0 else None
    creds = credentials()
    if not creds:
        return None
    try:
        response = requests.get(
            BLOG_SEARCH_URL,
            params={"query": keyword, "display": 1},
            headers={"X-Naver-Client-Id": creds[0], "X-Naver-Client-Secret": creds[1]},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        total = int((response.json() or {}).get("total") or 0)
    except Exception as error:
        print("[BLOG_DOCS_ERROR]", keyword, f"{type(error).__name__}: {error}")
        # 실패도 잠깐 기억해 같은 검색어를 계속 부르지 않는다.
        cache.set(_doc_key(keyword), -1, 60 * 60)
        return None
    cache.set(_doc_key(keyword), total, CACHE_SECONDS)
    return total


def has_intent(keyword):
    key = _compact(keyword)
    return any(word in key for word in INTENT_WORDS)


def in_range(monthly):
    return MIN_MONTHLY <= int(monthly or 0) <= MAX_MONTHLY


def score(stat, docs=None):
    """0~100. stat: {"keyword", "monthly", "competition", "ad_depth"}."""
    monthly = max(int(stat.get("monthly") or 0), 0)
    # 수요: 150회 ≈ 0.5, 1천 ≈ 0.7, 2만 ≈ 1.0
    demand = min(1.0, math.log10(monthly + 1) / 4.3) if monthly else 0.0

    # 쉬움: 검색 1회당 블로그 문서 수. 1 → 0.77, 10 → 0.49, 100 → 0.33, 모르면 0.6
    if docs is None or not monthly:
        ease = 0.6
    else:
        ratio = docs / max(monthly, 1)
        ease = 1.0 / (1.0 + math.log10(1.0 + ratio))

    # 광고 가치: 경쟁도와 평균 노출 광고 수(최대 15)
    competition = COMPETITION_VALUE.get(str(stat.get("competition") or "").strip(), 0.7)
    depth = min(float(stat.get("ad_depth") or 0.0), 15.0) / 15.0
    value = 0.6 * competition + 0.4 * depth

    longtail = 1.0 if has_intent(stat.get("keyword")) else (0.5 if len(_compact(stat.get("keyword"))) >= 7 else 0.0)

    total = 0.40 * demand + 0.25 * ease + 0.25 * value + 0.10 * longtail
    return round(total * 100, 1)


def describe(item):
    """주제 편집자(GPT)와 대기열 화면에 보여 줄 짧은 설명."""
    return " · ".join([f"월 {int(item.get('monthly') or 0):,}회"] + _detail_parts(item))


def describe_extra(item):
    """월 검색수 뒤에 붙일 ' · 광고경쟁 … · 기회 …점'. 없으면 빈 문자열."""
    parts = _detail_parts(item)
    return (" · " + " · ".join(parts)) if parts else ""


def _detail_parts(item):
    parts = []
    if item.get("competition"):
        parts.append(f"광고경쟁 {item['competition']}")
    docs = item.get("docs")
    if docs is not None:
        parts.append(f"블로그 문서 {_short_number(docs)}")
    if item.get("score") is not None:
        parts.append(f"기회 {item['score']:.0f}점")
    return parts


def _short_number(value):
    value = int(value)
    if value >= 10000:
        return f"{value / 10000:.1f}만".replace(".0만", "만")
    return f"{value:,}"


def rank(stats, limit=10, docs_lookups=15, exclude=(), taken=()):
    """범위 안의 키워드에 점수를 매겨 높은 순서로 돌려준다.

    exclude: 들어 있으면 빼는 말. taken: 이미 글이 겨냥한 검색어(띄어쓰기 무시하고 같으면 뺀다).
    문서 수 조회는 1차 점수(문서 수 없이)가 높은 docs_lookups개만 한다(검색 API 하루 한도 보호).
    """
    blocked = [_compact(word) for word in exclude if _compact(word)]
    seen = {_compact(word) for word in taken if _compact(word)}
    candidates = []
    for stat in stats:
        key = _compact(stat.get("keyword"))
        if not key or key in seen or not in_range(stat.get("monthly")):
            continue
        if any(word in key for word in blocked):
            continue
        seen.add(key)
        item = dict(stat)
        item["score"] = score(item)
        candidates.append(item)
    candidates.sort(key=lambda item: item["score"], reverse=True)
    for item in candidates[:docs_lookups]:
        docs = blog_document_count(item["keyword"])
        item["docs"] = docs
        item["score"] = score(item, docs)
    candidates.sort(key=lambda item: item["score"], reverse=True)
    return candidates[:limit]
