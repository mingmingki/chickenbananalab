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
CACHE_VERSION = "v1"
LOW_COUNT = 5  # 네이버는 10회 미만을 "< 10"으로만 알려준다.

# 테스트 명령에서는 실제 API를 부르지 않는다.
ENABLED = not (len(sys.argv) > 1 and sys.argv[1] == "test")

# 카테고리마다 꾸준히 검색되는 실무 키워드를 찾을 때 쓰는 출발 키워드(최대 5개)
CATEGORY_SEEDS = {
    "construction_work": ["공사일보", "공정표", "시공계획서", "물량산출", "적산"],
    "construction_tech": ["스마트건설", "드론측량", "디지털트윈", "모듈러건축", "건설로봇"],
    "construction_real": ["재건축", "재개발", "청약", "공사비", "분양"],
    "bim": ["BIM", "레빗", "Revit", "IFC", "간섭검토"],
    "dynamo_automation": ["다이나모", "Dynamo", "RevitAPI", "레빗자동화", "파이썬엑셀"],
    "four_d_five_d": ["4DBIM", "5DBIM", "나비스웍스", "공정시뮬레이션", "공정관리"],
    "tech_ai_development": ["챗GPT", "생성형AI", "파이썬", "장고", "AI에이전트"],
    "tech_data_security": ["랜섬웨어", "개인정보유출", "백업", "보안인증", "2단계인증"],
    "tech_server_software": ["클라우드서버", "리눅스", "DNS", "SSL인증서", "도메인"],
    "program": ["PDF편집", "PDF합치기", "화면녹화", "압축프로그램", "캐드뷰어"],
    "tool_recommend": ["AI툴", "업무자동화", "노코드", "협업툴", "생산성앱"],
}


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


def _stat(row):
    return {
        "keyword": str(row.get("relKeyword") or "").strip(),
        "monthly": to_count(row.get("monthlyPcQcCnt")) + to_count(row.get("monthlyMobileQcCnt")),
        "competition": str(row.get("compIdx") or "").strip(),
    }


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
            stat = by_key.get(normalize(keyword)) or {"keyword": keyword, "monthly": 0, "competition": ""}
            cache.set(_stat_key(keyword), stat, CACHE_SECONDS)
            result[keyword] = stat["monthly"]
    return result


def popular_keywords(category, limit=8, min_monthly=100, exclude=()):
    """카테고리 출발 키워드의 연관 키워드 가운데 월간 검색수가 많은 순서로 돌려준다."""
    seeds = CATEGORY_SEEDS.get(category) or []
    if not seeds or not is_configured():
        return []
    cache = _cache()
    rows = cache.get(_related_key(seeds))
    if rows is None:
        try:
            rows = [_stat(row) for row in fetch_keyword_rows(seeds)]
        except Exception as error:
            print("[SEARCHAD_ERROR]", f"category={category}", f"{type(error).__name__}: {error}")
            return []
        # 연관 키워드 목록은 한 항목으로 둔다(키워드마다 넣지 않는다).
        cache.set(_related_key(seeds), rows, CACHE_SECONDS)

    blocked = [normalize(word) for word in exclude if normalize(word)]
    terms = [normalize(term) for term in CATEGORY_TERMS.get(category, []) if normalize(term)]
    picked = []
    seen = set()
    for stat in sorted(rows, key=lambda item: item["monthly"], reverse=True):
        key = normalize(stat["keyword"])
        if not key or key in seen or stat["monthly"] < min_monthly:
            continue
        if any(word in key for word in blocked):
            continue
        if terms and not any(term in key for term in terms):
            continue
        seen.add(key)
        picked.append(stat)
        if len(picked) >= limit:
            break
    # 고른 검색어는 주제의 검색어로 다시 물어보게 되므로 검색수를 따로 둔다.
    for stat in picked:
        cache.set(_stat_key(stat["keyword"]), stat, CACHE_SECONDS)
    return picked
