"""Gemini가 구글 검색으로 찾은 최근 이슈를 애드센스에 맞는 실무 글 주제로 바꾼다.

오늘자 키워드 추천과 시간별 자동글이 함께 쓴다. 네이버 뉴스 제목을 그대로
키워드로 쓰면 기사 한 건을 다시 쓰는 글이 되기 쉬워서, 여기서는 이슈를 근거로
"실무자가 무엇을 확인·준비해야 하는지"를 다루는 주제문을 만든다.

- 카테고리를 묶어 한 번에 검색하고, 묶음은 동시에 돌린다(요청당 제한 시간 있음).
- 결과는 작업자 프로세스끼리 나눠 쓰는 캐시에 몇 시간 둔다.
- 실패하거나 검색을 하지 않은 응답은 버리고, 기존 추천(네이버 뉴스 등)이 이어받는다.
"""

import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor, wait

from django.core.cache import caches
from django.utils import timezone

from . import naver_searchad
from .ai_topic_pool import CATEGORY_GUIDES, CATEGORY_LABELS


MODEL = os.getenv("GEMINI_KEYWORD_SEARCH_MODEL", "").strip() or "gemini-2.5-flash"
TOPICS_PER_CATEGORY = 5
CACHE_SECONDS = 3 * 60 * 60
FAILURE_CACHE_SECONDS = 10 * 60
REQUEST_TIMEOUT_SECONDS = 25
CACHE_VERSION = "v3"

CATEGORY_GROUPS = [
    ["construction_work", "construction_tech", "construction_real", "bim"],
    ["dynamo_automation", "four_d_five_d", "tech_ai_development", "tech_data_security"],
    ["tech_server_software", "program", "tool_recommend"],
]

# 애드센스·구글 기준에서 피해야 하는 주제의 흔한 표현
BLOCKED_WORDS = (
    "사망", "숨져", "숨진", "참사", "희생자", "유족", "중상",
    "구속", "기소", "체포", "압수수색", "횡령", "사기",
    "탄핵", "여당", "야당", "대선", "총선",
    "주가 급등", "급등주", "종목 추천", "코인 추천", "수익 보장",
    "열애", "이혼", "루머", "카지노", "도박",
)

# 테스트 명령에서는 실제 Gemini를 부르지 않는다(맥북 .env에는 키가 있다).
ENABLED = not (len(sys.argv) > 1 and sys.argv[1] == "test")


def _cache():
    try:
        return caches["external_api"]
    except Exception:
        return caches["default"]


def _cache_key(category):
    return f"cbl:trending-topics:{CACHE_VERSION}:{timezone.localdate():%Y%m%d}:{category}"


def build_prompt(group, now=None, popular=None):
    """popular: {카테고리: [{"keyword", "monthly"}, ...]} 네이버에서 많이 검색되는 관련 검색어."""
    now = now or timezone.localtime()
    lines = [
        "너는 ABCHICKEND(건설 실무·BIM·IT 자동화 블로그)의 주제 편집자다.",
        f"현재 시각: {now:%Y-%m-%d %H:%M}",
        "",
        "Google 검색으로 최근 14일 안에 한국에서 실제로 발표·시행·출시·보도된 일 가운데,",
        "아래 카테고리의 독자(건설·BIM·IT 실무자)가 지금 찾아볼 만한 이슈를 찾는다.",
        "찾은 이슈마다, 그 이슈를 계기로 실무자가 바로 써먹을 수 있는 블로그 글 주제를 하나씩 만든다.",
        "",
        "카테고리:",
    ]
    lines += [
        f"- {category}: {CATEGORY_LABELS[category]} / {CATEGORY_GUIDES[category]}"
        for category in group
    ]
    lines += [
        "",
        "주제 기준 (구글 애드센스의 '도움이 되는 콘텐츠' 기준):",
        "1. 뉴스 요약이 아니라 '그래서 실무에서 무엇을 확인·준비·바꿔야 하는지'를 다루는 주제로 만든다.",
        "2. 정부·공공기관·기업의 공식 발표를 우선하고, 없으면 주요 언론 2곳 이상에서 확인된 내용만 쓴다.",
        "3. 인명 사고·피해자 중심 사건, 범죄, 정치 공방, 연예·가십, 특정 종목·코인 투자 권유, 의료 조언, 루머·추측, 성인·도박은 제외한다.",
        "4. 계획·검토·추진 중인 일을 확정된 것처럼 쓰지 않는다.",
        "5. 주제문은 18~45자, 검색창에 칠 법한 자연스러운 한국어 문장으로 쓴다. 쉼표로 명사를 나열하지 말고, 기사 제목을 그대로 쓰지 않는다.",
        "6. 같은 이슈를 두 카테고리에 넣지 않는다.",
        f"7. 카테고리마다 최대 {TOPICS_PER_CATEGORY}개. 최근 이슈를 찾지 못한 카테고리는 억지로 채우지 말고 찾은 만큼만 쓴다.",
        "8. 검색어 칸에는 이 글을 찾을 사람이 네이버·구글 검색창에 실제로 칠 2~4단어를 쓴다(예: 공사일보 양식, 레빗 패밀리 만들기).",
    ]
    popular_lines = [
        f"- {category}: " + ", ".join(f"{item['keyword']}({item['monthly']:,})" for item in (popular or {}).get(category, []))
        for category in group
        if (popular or {}).get(category)
    ]
    if popular_lines:
        lines += [
            "",
            "참고: 네이버에서 최근 한 달 많이 검색된 관련 검색어(괄호는 월간 검색수):",
            *popular_lines,
            "9. 최근 이슈가 모자란 카테고리는 위 검색어 가운데 실무 글로 풀 수 있는 것을 골라 꾸준히 찾는 주제로 채운다.",
            "   이때 근거 이슈 칸에는 '꾸준한 검색 수요'라고 쓰고, 최신 버전·기준은 Google 검색으로 확인해 반영한다.",
            "10. 검색수가 많아도 위 3번에서 제외한 주제나 특정 상품 광고성 주제는 쓰지 않는다.",
        ]
    lines += [
        "",
        "출력 형식: 설명이나 머리말 없이 한 줄에 하나, 탭 문자로 정확히 5칸.",
        "category<TAB>주제문<TAB>근거 이슈(누가·언제·무엇, 60자 이내)<TAB>글 방향(독자가 얻을 것, 60자 이내)<TAB>검색어",
        "category에는 위 영문 값만 쓴다.",
    ]
    return "\n".join(lines)


def _response_text(response):
    try:
        text = response.text
        if text:
            return text
    except Exception:
        pass
    parts = []
    for candidate in getattr(response, "candidates", None) or []:
        content = getattr(candidate, "content", None)
        for part in getattr(content, "parts", None) or []:
            if getattr(part, "text", None):
                parts.append(part.text)
    return "\n".join(parts)


def _grounding(response):
    """(검색 출처 목록, 문장 조각별 출처 번호 목록)을 돌려준다."""
    candidates = getattr(response, "candidates", None) or []
    metadata = getattr(candidates[0], "grounding_metadata", None) if candidates else None
    chunks = []
    for chunk in getattr(metadata, "grounding_chunks", None) or []:
        web = getattr(chunk, "web", None)
        if web is not None and getattr(web, "uri", None):
            chunks.append({
                "uri": web.uri,
                "title": getattr(web, "title", "") or getattr(web, "domain", "") or "",
            })
    supports = []
    for support in getattr(metadata, "grounding_supports", None) or []:
        segment = getattr(support, "segment", None)
        text = (getattr(segment, "text", "") or "").strip()
        indexes = list(getattr(support, "grounding_chunk_indices", None) or [])
        if text and indexes:
            supports.append((text, indexes))
    return chunks, supports


def _clean(value):
    return " ".join(str(value or "").replace("\t", " ").split()).strip(" -*\"'")


def is_acceptable_topic(keyword):
    if not (12 <= len(keyword) <= 60):
        return False
    if keyword.count(",") + keyword.count("、") >= 2:
        return False
    return not any(word in keyword for word in BLOCKED_WORDS)


def parse_topics(response, group, now=None):
    """응답에서 카테고리별 주제 목록을 만든다. 구글 검색을 안 한 응답은 버린다."""
    chunks, supports = _grounding(response)
    if not chunks:
        return {}

    now = now or timezone.localtime()
    result = {category: [] for category in group}
    seen = set()
    for raw_line in _response_text(response).splitlines():
        fields = [_clean(field) for field in raw_line.split("\t")]
        if len(fields) not in (4, 5):
            continue
        category, keyword, issue, angle = fields[:4]
        search_keyword = fields[4] if len(fields) == 5 and fields[4] else keyword
        category = category.lower()
        if category not in result or len(result[category]) >= TOPICS_PER_CATEGORY:
            continue
        key = re.sub(r"[^0-9a-z가-힣]+", "", keyword.lower())
        if not key or key in seen or not is_acceptable_topic(keyword):
            continue
        if any(word in issue for word in BLOCKED_WORDS):
            continue
        seen.add(key)

        line_text = raw_line.strip()
        sources = []
        for text, indexes in supports:
            if text in line_text or line_text in text:
                sources += [chunks[i] for i in indexes if 0 <= i < len(chunks)]
        source = sources[0] if sources else None

        reason = f"웹 검색 이슈 · {issue}"
        if angle:
            reason += f" · 글 방향: {angle}"
        result[category].append({
            "category": CATEGORY_LABELS[category],
            "category_slug": category,
            "keyword": keyword,
            "reason": reason,
            "source": (source or {}).get("title") or "Google 검색",
            "source_url": (source or {}).get("uri", ""),
            "published_at": now.isoformat(),
            "trend_issue": issue,
            "trend_angle": angle,
            "search_keyword": search_keyword,
        })
    return result


def rank_by_searches(items):
    """네이버 월간 검색수를 붙이고 많이 검색되는 주제부터 놓는다. 검색광고 키가 없으면 그대로 둔다."""
    if not items or not naver_searchad.is_configured():
        return items
    counts = naver_searchad.monthly_searches([item.get("search_keyword") or item["keyword"] for item in items])
    if not counts:
        return items
    for item in items:
        count = counts.get(item.get("search_keyword") or item["keyword"])
        if count is None:
            continue
        item["monthly_searches"] = count
        if count > 0:
            item["reason"] += f" · 네이버 월 검색 {count:,}회 ({item.get('search_keyword') or item['keyword']})"
    return sorted(items, key=lambda item: item.get("monthly_searches", -1), reverse=True)


def popular_keywords_for(group):
    if not naver_searchad.is_configured():
        return {}
    return {
        category: naver_searchad.popular_keywords(category, exclude=BLOCKED_WORDS)
        for category in group
    }


def _fetch_group(group):
    from google.genai import types

    from .ai_writer import get_gemini_client

    client = get_gemini_client()
    response = client.models.generate_content(
        model=MODEL,
        contents=build_prompt(group, popular=popular_keywords_for(group)),
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.3,
            max_output_tokens=4096,
            http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_SECONDS * 1000),
        ),
    )
    topics = parse_topics(response, group)
    topics = {category: rank_by_searches(items) for category, items in topics.items()}
    cache = _cache()
    for category in group:
        items = topics.get(category, [])
        cache.set(_cache_key(category), items, CACHE_SECONDS if items else FAILURE_CACHE_SECONDS)
    print(
        "[TRENDING_TOPICS]",
        "counts=" + ",".join(f"{category}:{len(topics.get(category, []))}" for category in group),
    )
    return topics


def _remember_failure(group, error):
    print("[TRENDING_TOPICS_ERROR]", ",".join(group), f"{type(error).__name__}: {error}")
    cache = _cache()
    for category in group:
        cache.set(_cache_key(category), [], FAILURE_CACHE_SECONDS)


def refresh(groups=None):
    """캐시가 빈 묶음만 동시에 검색한다. 제한 시간 안에 끝난 묶음만 기다린다."""
    cache = _cache()
    pending = [
        group for group in (groups or CATEGORY_GROUPS)
        if any(cache.get(_cache_key(category)) is None for category in group)
    ]
    if not pending:
        return

    executor = ThreadPoolExecutor(max_workers=len(pending))
    futures = {executor.submit(_fetch_group, group): group for group in pending}
    done, _not_done = wait(futures, timeout=REQUEST_TIMEOUT_SECONDS + 5)
    for future in done:
        error = future.exception()
        if error is not None:
            _remember_failure(futures[future], error)
    # 끝나지 않은 묶음은 끝나는 대로 캐시에 들어가므로 기다리지 않는다.
    executor.shutdown(wait=False)


def trending_topic_items(category):
    """카테고리의 웹 검색 이슈 주제. 쓸 수 없으면 빈 목록."""
    if not ENABLED or category not in CATEGORY_LABELS:
        return []
    cache = _cache()
    items = cache.get(_cache_key(category))
    if items is None:
        # 추천 화면은 카테고리를 차례로 부르므로, 처음 비었을 때 모든 묶음을
        # 한꺼번에 검색해 두어야 묶음마다 기다리지 않는다.
        try:
            refresh()
        except Exception as error:
            group = next((group for group in CATEGORY_GROUPS if category in group), [category])
            _remember_failure(group, error)
        items = cache.get(_cache_key(category))
    return [dict(item) for item in (items or [])]
