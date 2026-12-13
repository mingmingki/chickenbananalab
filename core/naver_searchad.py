"""네이버 검색광고 API(키워드 도구)로 키워드의 월간 검색수를 가져온다.

시간별 자동글과 오늘자 키워드 추천이 "사람들이 실제로 많이 찾는 주제"를 먼저 쓰도록,
주제 후보마다 네이버 월간 검색수(PC+모바일)를 붙이는 데 쓴다.

- 서버 .env 에 NAVER_SEARCHAD_CUSTOMER_ID, NAVER_SEARCHAD_API_KEY, NAVER_SEARCHAD_SECRET_KEY 가
  모두 있을 때만 동작한다. 없거나 요청이 실패하면 아무 값도 돌려주지 않고, 추천은 예전처럼 동작한다.
- 결과는 작업자 프로세스끼리 나눠 쓰는 캐시에 7일 둔다(월간 검색수는 자주 바뀌지 않는다).
"""

import base64
import hashlib
import hmac
import os
import re
import sys
import time

import requests
from django.core.cache import caches

BASE_URL = "https://api.searchad.naver.com"
KEYWORD_TOOL_PATH = "/keywordstool"
HINTS_PER_REQUEST = 5  # 키워드 도구가 한 번에 받는 힌트 키워드 수
REQUEST_TIMEOUT_SECONDS = 10
CACHE_SECONDS = 7 * 24 * 60 * 60
CACHE_VERSION = "v2"  # v2: 경쟁도·광고 노출 수·클릭 수도 둔다
LOW_COUNT = 5  # 네이버는 10회 미만을 "< 10"으로만 알려준다.

# 테스트 명령에서는 실제 API를 부르지 않는다.
ENABLED = not (len(sys.argv) > 1 and sys.argv[1] == "test")

# 카테고리마다 꾸준히 검색되는 키워드를 찾을 때 쓰는 출발 키워드(최대 5개).
# 머리 키워드(BIM·청약) 대신 '답을 찾는' 중간 키워드로 시작해야 연관 키워드도 긴 검색어가 나온다.
# 시즌 키워드는 seasonal_calendar가 날짜에 맞춰 앞에 더한다(seed_keywords).
CATEGORY_SEEDS = {
    "construction_work": ["공사일보 양식", "공정표 작성법", "물량산출 방법", "건설 원가계산", "시공계획서 작성"],
    "construction_tech": ["스마트건설 기술", "드론 측량 비용", "디지털트윈 건설", "모듈러 주택 가격", "건설 로봇"],
    "construction_real": ["재건축 절차", "재개발 조건", "공사비 인상", "리모델링 비용", "건축비 평당"],
    "bim": ["레빗 독학", "BIM 자격증", "레빗 단축키", "IFC 변환", "BIM 간섭검토"],
    "dynamo_automation": ["다이나모 기초", "레빗 API", "파이썬 엑셀 자동화", "엑셀 매크로", "레빗 자동화"],
    "four_d_five_d": ["4D BIM", "5D BIM", "나비스웍스 사용법", "공정 시뮬레이션", "공정관리 프로그램"],
    "tech_ai_development": ["챗GPT 사용법", "파이썬 독학", "장고 배포", "AI 에이전트 만들기", "생성형 AI 활용"],
    "tech_data_security": ["랜섬웨어 예방", "개인정보 유출 조회", "백업 방법", "2단계 인증 설정", "비밀번호 관리"],
    "tech_server_software": ["클라우드 서버 비용", "리눅스 명령어", "DNS 설정", "SSL 인증서 발급", "도메인 구매"],
    "program": ["PDF 합치기", "PDF 용량 줄이기", "화면 녹화 프로그램", "압축 프로그램 추천", "캐드 뷰어 무료"],
    "tool_recommend": ["AI 툴 추천", "업무 자동화 툴", "노코드 툴", "협업툴 비교", "생산성 앱 추천"],
}
SEEDS_PER_CATEGORY = 10  # 시즌 키워드 포함, 키워드 도구 2번까지


# 연관 검색어에는 카테고리와 상관없는 말(예: BIM → 내일배움카드, 국민취업지원제도)도 섞여 나온다.
# 아래 단어 가운데 하나라도 들어간 검색어만 그 카테고리의 인기 검색어로 쓴다(띄어쓰기 없이, 소문자).
CATEGORY_TERMS = {
    "construction_work": ["공사", "공정", "시공", "물량", "품질", "원가", "견적", "감리", "현장", "도면", "건설", "적산", "공법", "자재"],
    "construction_tech": ["스마트건설", "드론", "디지털트윈", "모듈러", "로봇", "건설기술", "3d프린팅", "측량", "건설ai"],
    "construction_real": ["재건축", "재개발", "청약", "분양", "공사비", "주택", "아파트", "건축비", "리모델링"],
    "bim": ["bim", "레빗", "revit", "ifc", "간섭", "오토데스크", "autodesk", "캐드", "cad", "모델링", "패밀리", "나비스웍스"],
    "dynamo_automation": ["다이나모", "dynamo", "revitapi", "레빗", "revit", "파이썬", "python", "자동화", "엑셀", "매크로"],
    "four_d_five_d": ["4d", "5d", "나비스웍스", "navisworks", "공정", "시뮬레이션", "원가", "bim"],
    "tech_ai_development": ["gpt", "챗gpt", "chatgpt", "ai", "인공지능", "파이썬", "python", "장고", "django", "개발", "코딩", "에이전트", "제미나이", "gemini"],
    "tech_data_security": ["보안", "랜섬웨어", "개인정보", "백업", "인증", "해킹", "유출", "비밀번호", "백신", "악성코드"],
    "tech_server_software": ["서버", "클라우드", "리눅스", "linux", "dns", "ssl", "도메인", "호스팅", "네트워크", "aws", "윈도우"],
    "program": ["pdf", "녹화", "압축", "캐드", "cad", "뷰어", "변환", "편집", "프로그램", "엑셀"],
    "tool_recommend": ["ai", "툴", "도구", "앱", "자동화", "노코드", "협업", "생산성", "노션"],
}


def credentials():
    customer_id = os.getenv("NAVER_SEARCHAD_CUSTOMER_ID", "").strip()
    api_key = os.getenv("NAVER_SEARCHAD_API_KEY", "").strip()
    secret_key = os.getenv("NAVER_SEARCHAD_SECRET_KEY", "").strip()
    if customer_id and api_key and secret_key:
        return customer_id, api_key, secret_key
    return None


def is_configured():
    return ENABLED and credentials() is not None


def normalize(keyword):
    """키워드 도구는 띄어쓰기 없는 키워드로 비교하므로 띄어쓰기와 대소문자를 없앤다."""
    return re.sub(r"\s+", "", str(keyword or "")).lower()


def signature(timestamp, method, uri, secret_key):
    message = f"{timestamp}.{method}.{uri}".encode("utf-8")
    digest = hmac.new(secret_key.encode("utf-8"), message, hashlib.sha256).digest()
    return base64.b64encode(digest).decode("ascii")


def to_count(value):
    """월간 검색수 칸은 숫자이거나 "< 10" 같은 글자다."""
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value or "").strip()
    if text.startswith("<"):
        return LOW_COUNT
    digits = re.sub(r"[^0-9]", "", text)
    return int(digits) if digits else 0


def _cache():
    try:
        return caches["external_api"]
    except Exception:
        return caches["default"]


def _stat_key(keyword):
    return f"cbl:searchad:{CACHE_VERSION}:stat:{normalize(keyword)}"


def _related_key(seeds):
    return f"cbl:searchad:{CACHE_VERSION}:related:" + ",".join(sorted(normalize(s) for s in seeds))


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _stat(row):
    return {
        "keyword": str(row.get("relKeyword") or "").strip(),
        "monthly": to_count(row.get("monthlyPcQcCnt")) + to_count(row.get("monthlyMobileQcCnt")),
        # 검색광고 경쟁도(낮음·중간·높음)와 평균 노출 광고 수. 광고주가 몰릴수록 애드센스 단가가 높다.
        "competition": str(row.get("compIdx") or "").strip(),
        "ad_depth": _to_float(row.get("plAvgDepth")),
        "clicks": _to_float(row.get("monthlyAvePcClkCnt")) + _to_float(row.get("monthlyAveMobileClkCnt")),
    }


def keyword_stats(keywords):
    """키워드별 전체 통계 {원래 키워드: stat}. monthly_searches와 같은 캐시를 쓴다."""
    monthly_searches(keywords)
    cache = _cache()
    result = {}
    for keyword in keywords:
        cached = cache.get(_stat_key(keyword)) if normalize(keyword) else None
        if cached is not None:
            result[keyword] = cached
    return result


def fetch_keyword_rows(hints):
    """키워드 도구를 한 번 부른다. 힌트 키워드와 연관 키워드의 행 목록을 돌려준다."""
    creds = credentials()
    if not creds:
        return []
    customer_id, api_key, secret_key = creds
    hints = [normalize(hint) for hint in hints if normalize(hint)][:HINTS_PER_REQUEST]
    if not hints:
        return []
    timestamp = str(int(time.time() * 1000))
    response = requests.get(
        BASE_URL + KEYWORD_TOOL_PATH,
        params={"hintKeywords": ",".join(hints), "showDetail": "1"},
        headers={
            "X-Timestamp": timestamp,
            "X-API-KEY": api_key,
            "X-Customer": customer_id,
            "X-Signature": signature(timestamp, "GET", KEYWORD_TOOL_PATH, secret_key),
        },
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return (response.json() or {}).get("keywordList") or []


def monthly_searches(keywords):
    """키워드별 네이버 월간 검색수(PC+모바일). {원래 키워드: 검색수}. 모르는 키워드는 빠진다."""
    if not is_configured():
        return {}
    cache = _cache()
    result = {}
    missing = []
    for keyword in keywords:
        if not normalize(keyword):
            continue
        cached = cache.get(_stat_key(keyword))
        if cached is not None:
            result[keyword] = cached["monthly"]
        elif keyword not in missing:
            missing.append(keyword)

    for start in range(0, len(missing), HINTS_PER_REQUEST):
        batch = missing[start:start + HINTS_PER_REQUEST]
        try:
            rows = fetch_keyword_rows(batch)
        except Exception as error:
            print("[SEARCHAD_ERROR]", f"{type(error).__name__}: {error}")
            break
        # 키워드 도구는 연관 키워드를 수백 개 돌려준다. 그걸 모두 캐시에 넣으면
        # external_api 캐시(최대 1000개)가 몇 분마다 가득 차 무작위로 지워져서,
        # 다른 기능의 캐시까지 날아갔다(2026-12-07). 물어본 키워드만 넣는다.
        by_key = {}
        for row in rows:
            stat = _stat(row)
            if stat["keyword"]:
                by_key[normalize(stat["keyword"])] = stat
        for keyword in batch:
            stat = by_key.get(normalize(keyword)) or {"keyword": keyword, "monthly": 0, "competition": "", "ad_depth": 0.0, "clicks": 0.0}
            cache.set(_stat_key(keyword), stat, CACHE_SECONDS)
            result[keyword] = stat["monthly"]
    return result


def seed_keywords(category, today=None):
    """시즌 키워드를 앞에, 기본 출발 키워드를 뒤에 두고 겹치지 않게 SEEDS_PER_CATEGORY개까지."""
    from .seasonal_calendar import seasonal_seeds

    seeds = []
    for seed in seasonal_seeds(category, today) + list(CATEGORY_SEEDS.get(category) or []):
        if normalize(seed) and normalize(seed) not in {normalize(s) for s in seeds}:
            seeds.append(seed)
    return seeds[:SEEDS_PER_CATEGORY]


def related_rows(seeds):
    """출발 키워드들의 연관 키워드 통계 목록(5개씩 나눠 묻고 7일 캐시)."""
    if not seeds or not is_configured():
        return []
    cache = _cache()
    rows = cache.get(_related_key(seeds))
    if rows is not None:
        return rows
    rows = []
    for start in range(0, len(seeds), HINTS_PER_REQUEST):
        try:
            rows += [_stat(row) for row in fetch_keyword_rows(seeds[start:start + HINTS_PER_REQUEST])]
        except Exception as error:
            print("[SEARCHAD_ERROR]", "seeds=" + ",".join(seeds[start:start + HINTS_PER_REQUEST]), f"{type(error).__name__}: {error}")
            if not rows:
                return []
            break
    cache.set(_related_key(seeds), rows, CACHE_SECONDS)
    return rows


def _fits_category(key, category, seeds):
    terms = [normalize(term) for term in CATEGORY_TERMS.get(category, []) if normalize(term)]
    if any(term in key for term in terms):
        return True
    # 시즌 키워드(자동차세 연납 등)는 카테고리 단어에 없을 수 있어, 출발 키워드의 첫 낱말도 인정한다.
    heads = {normalize(str(seed).split()[0]) for seed in seeds if str(seed).split()}
    return any(head and len(head) >= 2 and head in key for head in heads)


def opportunity_keywords(category, limit=10, exclude=(), taken=(), today=None):
    """검색 기회 점수가 높은 연관 키워드 [{keyword, monthly, competition, ad_depth, docs, score}].

    exclude: 들어 있으면 빼는 말. taken: 이미 글이 겨냥한 검색어(같으면 뺀다).
    """
    from . import keyword_opportunity

    seeds = seed_keywords(category, today)
    rows = related_rows(seeds)
    if not rows:
        return []
    fitting = [row for row in rows if _fits_category(normalize(row.get("keyword")), category, seeds)]
    picked = keyword_opportunity.rank(fitting, limit=limit, exclude=exclude, taken=taken)
    cache = _cache()
    for stat in picked:
        cache.set(_stat_key(stat["keyword"]), {k: stat.get(k) for k in ("keyword", "monthly", "competition", "ad_depth", "clicks")}, CACHE_SECONDS)
    return picked
