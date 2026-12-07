"""Gemini가 구글 검색으로 찾은 최근 이슈를 애드센스에 맞는 실무 글 주제로 바꾼다.

오늘자 키워드 추천과 시간별 자동글이 함께 쓴다. 네이버 뉴스 제목을 그대로
키워드로 쓰면 기사 한 건을 다시 쓰는 글이 되기 쉬워서, 여기서는 이슈를 근거로
"실무자가 무엇을 확인·준비해야 하는지"를 다루는 주제문을 만든다.

두 단계로 나눈다(2026-12).
1. 검색: 짧은 질문으로 최근 이슈만 찾게 한다. 검색 근거(grounding)가 없는 답은 버린다.
2. 주제: 1단계 이슈 목록과 네이버 인기 검색어로 주제문을 만든다(검색 없음).
한 번에 검색과 형식을 함께 시키면 모델이 검색을 건너뛰고 기억으로 답했다.
또 gemini-2.5-flash로 부르면 실제로는 gemini-3.5-flash-lite가 답하는데, 이 모델은
검색을 하지 않는다. 그래서 검색 단계는 기본으로 gemini-flash-latest를 쓴다.

- 카테고리를 묶어 한 번에 검색하고, 묶음은 동시에 돌린다.
- 결과는 작업자 프로세스끼리 나눠 쓰는 캐시에 몇 시간 둔다.
- 실패하거나 검색 근거가 없으면 이슈 주제는 비고, 기존 추천(승인 글감 등)이 이어받는다.
"""

import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from django.core.cache import caches
from django.utils import timezone

from . import naver_searchad
from .ai_topic_pool import CATEGORY_GUIDES, CATEGORY_LABELS


SEARCH_MODEL = os.getenv("GEMINI_KEYWORD_SEARCH_MODEL", "").strip() or "gemini-flash-latest"
TOPIC_MODEL = os.getenv("GEMINI_KEYWORD_TOPIC_MODEL", "").strip() or "gemini-flash-lite-latest"
TOPICS_PER_CATEGORY = 5
CACHE_SECONDS = 3 * 60 * 60
FAILURE_CACHE_SECONDS = 10 * 60
# 검색이 붙은 호출은 30초 안팎 걸린다.
SEARCH_TIMEOUT_SECONDS = 60
TOPIC_TIMEOUT_SECONDS = 40
# 검색을 시작한 뒤 이 시간까지만 결과를 기다린다(운영 nginx는 300초까지 기다린다).
# 2026-12-07 운영에서 묶음마다 28~60초 걸렸다. 덜 끝난 묶음은 끝나는 대로 캐시에 들어간다.
WAIT_SECONDS = 90
IN_FLIGHT_SECONDS = SEARCH_TIMEOUT_SECONDS + TOPIC_TIMEOUT_SECONDS + 30
CACHE_VERSION = "v4"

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
    for alias in ("trending_topics", "external_api", "default"):
        try:
            return caches[alias]
        except Exception:
            continue


def _cache_key(category):
    return f"cbl:trending-topics:{CACHE_VERSION}:{timezone.localdate():%Y%m%d}:{category}"


def build_search_prompt(group, now=None):
    """1단계: 최근 이슈만 찾게 하는 짧은 질문. 길게 형식을 정하면 검색을 건너뛴다."""
    now = now or timezone.localtime()
    lines = [
        f"오늘은 {now:%Y년 %m월 %d일}이다.",
        "Google 검색으로 최근 14일 안에 한국에서 실제로 발표·시행·출시된 일을 찾아서 알려줘. 아래 분야마다 최대 5개씩.",
        "",
    ]
    lines += [
        f"- {category}: {CATEGORY_LABELS[category]} ({CATEGORY_GUIDES[category]})"
        for category in group
    ]
    lines += [
        "",
        "정부·공공기관·기업의 공식 발표를 먼저 찾고, 인명 사고·범죄·정치 공방·연예·투자 권유·루머는 빼줘.",
        "한 줄에 하나씩 '분야값: 누가 언제 무엇을 했는지'로만 써줘. 찾지 못한 분야는 쓰지 마.",
    ]
    return "\n".join(lines)


def build_prompt(group, issues=(), now=None, popular=None):
    """2단계: 검색으로 확인한 이슈(issues)와 인기 검색어(popular)로 글 주제를 만든다.

    popular: {카테고리: [{"keyword", "monthly"}, ...]} 네이버에서 많이 검색되는 관련 검색어.
    """
    now = now or timezone.localtime()
    lines = [
        "너는 ABCHICKEND(건설 실무·BIM·IT 자동화 블로그)의 주제 편집자다.",
        f"현재 시각: {now:%Y-%m-%d %H:%M}",
        "",
    ]
    if issues:
        lines += [
            "아래는 Google 검색으로 확인한 최근 14일 이슈다. 이 목록의 사실만 근거로 쓰고, 목록에 없는 사실을 보태지 않는다.",
            *[f"{number}. [{issue['category']}] {issue['text']}" for number, issue in enumerate(issues, start=1)],
            "",
            "이슈마다, 그 이슈를 계기로 이 카테고리의 독자(건설·BIM·IT 실무자)가 바로 써먹을 수 있는 블로그 글 주제를 하나씩 만든다.",
        ]
    else:
        lines += ["검색으로 확인한 최근 이슈는 없다."]
    lines += ["", "카테고리:"]
    lines += [
        f"- {category}: {CATEGORY_LABELS[category]} / {CATEGORY_GUIDES[category]}"
        for category in group
    ]
    lines += [
        "",
        "주제 기준 (구글 애드센스의 '도움이 되는 콘텐츠' 기준):",
        "1. 뉴스 요약이 아니라 '그래서 실무에서 무엇을 확인·준비·바꿔야 하는지'를 다루는 주제로 만든다.",
        "2. 인명 사고·피해자 중심 사건, 범죄, 정치 공방, 연예·가십, 특정 종목·코인 투자 권유, 의료 조언, 루머·추측, 성인·도박은 제외한다.",
        "3. 계획·검토·추진 중인 일을 확정된 것처럼 쓰지 않는다.",
        "4. 주제문은 18~45자, 검색창에 칠 법한 자연스러운 한국어 문장으로 쓴다. 쉼표로 명사를 나열하지 말고, 기사 제목을 그대로 쓰지 않는다.",
        "5. 같은 이슈를 두 번 쓰지 않는다.",
        f"6. 카테고리마다 최대 {TOPICS_PER_CATEGORY}개. 억지로 채우지 않는다.",
        "7. 검색어 칸에는 이 글을 찾을 사람이 네이버·구글 검색창에 실제로 칠 2~4단어 하나를 쓴다(예: 공사일보 양식, 레빗 패밀리 만들기). 주제와 직접 관계없는 인기 검색어를 붙이지 않는다.",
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
            "8. 이슈가 모자란 카테고리는 위 검색어 가운데 실무 글로 풀 수 있는 것을 골라 꾸준한 검색 수요 주제로 채운다. 이때 이슈 번호는 0이다.",
            "9. 검색수가 많아도 위 2번에서 제외한 주제나 특정 상품 광고성 주제는 쓰지 않는다.",
        ]
    lines += [
        "",
        "출력 형식: 설명이나 머리말 없이 한 줄에 하나, 탭 문자로 정확히 5칸.",
        "category<TAB>이슈 번호<TAB>주제문<TAB>글 방향(독자가 얻을 것, 60자 이내)<TAB>검색어",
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


_ISSUE_LINE_RE = re.compile(r"^[\s\-*•·\d.)]*\**\s*\[?([a-z_]+)\]?\s*\**\s*[:：]\s*(.+)$")


def _line_sources(line, chunks, supports):
    line = line.strip()
    sources = []
    for text, indexes in supports:
        if text in line or line in text:
            sources += [chunks[i] for i in indexes if 0 <= i < len(chunks)]
    return sources


def parse_issues(response, group):
    """1단계 답에서 [{"category", "text", "source"}]를 뽑는다. 검색 근거가 없으면 빈 목록."""
    chunks, supports = _grounding(response)
    if not chunks:
        return []

    issues = []
    per_category = {}
    for raw_line in _response_text(response).splitlines():
        match = _ISSUE_LINE_RE.match(raw_line)
        if not match:
            continue
        category = match.group(1).lower()
        text = _clean(match.group(2).replace("**", ""))
        if category not in group or len(text) < 10 or any(word in text for word in BLOCKED_WORDS):
            continue
        if per_category.get(category, 0) >= TOPICS_PER_CATEGORY:
            continue
        per_category[category] = per_category.get(category, 0) + 1
        sources = _line_sources(raw_line, chunks, supports)
        issues.append({"category": category, "text": text[:200], "source": sources[0] if sources else None})
    return issues


# 네이버 인기 검색어는 제품명을 한글로 적는다(레빗, 다이나모 ...).
_NAME_ALIASES = {
    "revit": "레빗", "dynamo": "다이나모", "autocad": "오토캐드", "navisworks": "나비스웍스",
    "autodesk": "오토데스크", "sketchup": "스케치업", "excel": "엑셀", "python": "파이썬",
}


def _compact(text):
    text = re.sub(r"[^0-9a-z가-힣]+", "", str(text or "").lower())
    for name, korean in _NAME_ALIASES.items():
        text = text.replace(name, korean)
    return text


def mentions(topic, term):
    """검색어가 주제문에 실제로 들어 있는지. 띄어쓰기·어미 차이는 두 글자 묶음 80%로 봐준다.

    2026-12-07 운영에서 모델이 "위반건축물 양성화 특별조치법" 주제에 "청약"(월 42,300회)을
    붙여, 상관없는 검색수가 대기열에 표시되고 순위까지 올라갔다.
    """
    topic, term = _compact(topic), _compact(term)
    if not term:
        return False
    if term in topic:
        return True
    pairs = {term[i:i + 2] for i in range(len(term) - 1)}
    return bool(pairs) and sum(pair in topic for pair in pairs) >= 0.8 * len(pairs)


def parse_topics(response, group, issues=(), now=None):
    """2단계 답에서 카테고리별 주제 목록을 만든다. 이슈 번호가 맞지 않는 줄은 버린다."""
    now = now or timezone.localtime()
    result = {category: [] for category in group}
    seen = set()
    used_issues = set()
    for raw_line in _response_text(response).splitlines():
        fields = [_clean(field) for field in raw_line.split("\t")]
        if len(fields) not in (4, 5):
            continue
        category, number, keyword, angle = fields[:4]
        term = fields[4] if len(fields) == 5 else ""
        # 주제문에 없는 검색어의 검색수는 이 주제의 수요가 아니다.
        matched = bool(term) and mentions(keyword, term)
        search_keyword = term if matched else ""
        category = category.lower()
        if category not in result or len(result[category]) >= TOPICS_PER_CATEGORY:
            continue
        key = re.sub(r"[^0-9a-z가-힣]+", "", keyword.lower())
        if not key or key in seen or not is_acceptable_topic(keyword):
            continue

        number = re.sub(r"[^0-9]", "", number)
        if number and number != "0":
            index = int(number)
            if not (1 <= index <= len(issues)) or index in used_issues:
                continue
            used_issues.add(index)
            issue = issues[index - 1]
            # 이슈를 찾은 분야를 따른다(모델이 옆 카테고리로 옮겨 적기도 했다).
            if issue["category"] in result:
                category = issue["category"]
            if len(result[category]) >= TOPICS_PER_CATEGORY:
                continue
            reason = f"웹 검색 이슈 · {issue['text'][:90]}"
            source = issue.get("source")
        elif number == "0":
            if not matched:
                continue
            reason = "검색 수요 · 네이버에서 꾸준히 찾는 주제"
            source = None
        else:
            continue
        seen.add(key)

        if angle:
            reason += f" · 글 방향: {angle}"
        result[category].append({
            "category": CATEGORY_LABELS[category],
            "category_slug": category,
            "keyword": keyword,
            "reason": reason,
            "source": (source or {}).get("title") or ("Google 검색" if source is not None else ""),
            "source_url": (source or {}).get("uri", ""),
            "published_at": now.isoformat(),
            "search_keyword": search_keyword,
        })
    return result


def rank_by_searches(items):
    """네이버 월간 검색수를 붙이고 많이 검색되는 주제부터 놓는다. 검색광고 키가 없으면 그대로 둔다.

    검색어가 있는 주제만 조회한다. 주제문 전체를 넣으면 검색광고 API가 400을 돌려주어
    같은 묶음의 다른 검색어 수까지 잃었다(2026-12-07 운영).
    """
    terms = [item["search_keyword"] for item in items if item.get("search_keyword")]
    if not terms or not naver_searchad.is_configured():
        return items
    counts = naver_searchad.monthly_searches(terms)
    if not counts:
        return items
    for item in items:
        term = item.get("search_keyword")
        count = counts.get(term) if term else None
        if count is None:
            continue
        item["monthly_searches"] = count
        if count > 0:
            item["reason"] += f" · 네이버 월 검색 {count:,}회 ({term})"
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
    search_response = client.models.generate_content(
        model=SEARCH_MODEL,
        contents=build_search_prompt(group),
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            http_options=types.HttpOptions(timeout=SEARCH_TIMEOUT_SECONDS * 1000),
        ),
    )
    issues = parse_issues(search_response, group)
    popular = popular_keywords_for(group)

    topics = {}
    if issues or any(popular.values()):
        topic_response = client.models.generate_content(
            model=TOPIC_MODEL,
            contents=build_prompt(group, issues, popular=popular),
            config=types.GenerateContentConfig(
                temperature=0.3,
                # 새 모델은 생각에 쓴 토큰도 이 한도에 넣는다(4096이면 답이 잘렸다).
                max_output_tokens=8192,
                http_options=types.HttpOptions(timeout=TOPIC_TIMEOUT_SECONDS * 1000),
            ),
        )
        topics = parse_topics(topic_response, group, issues)
        topics = {category: rank_by_searches(items) for category, items in topics.items()}

    cache = _cache()
    for category in group:
        items = topics.get(category, [])
        cache.set(_cache_key(category), items, CACHE_SECONDS if items else FAILURE_CACHE_SECONDS)
    print(
        "[TRENDING_TOPICS]",
        f"issues={len(issues)}",
        "counts=" + ",".join(f"{category}:{len(topics.get(category, []))}" for category in group),
    )
    return topics


def _remember_failure(group, error):
    print("[TRENDING_TOPICS_ERROR]", ",".join(group), f"{type(error).__name__}: {error}")
    cache = _cache()
    for category in group:
        cache.set(_cache_key(category), [], FAILURE_CACHE_SECONDS)


def _started_key(group):
    return f"trending_topics:{CACHE_VERSION}:started:{group[0]}"


def _start(groups):
    """캐시가 빈 묶음의 검색을 백그라운드에서 시작하고 바로 돌아온다."""
    cache = _cache()
    pending = []
    for group in groups:
        if all(cache.get(_cache_key(category)) is not None for category in group):
            continue
        # 시작 시각을 남겨 두면 다른 카테고리·다른 요청이 같은 검색을 또 시작하지 않고,
        # 모두 같은 시각(시작 + WAIT_SECONDS)까지만 기다린다.
        if not cache.add(_started_key(group), time.time(), IN_FLIGHT_SECONDS):
            continue
        # 검색 중에는 빈 결과로 표시해 둔다. 끝나면 결과(또는 실패 표시)로 덮어쓴다.
        for category in group:
            cache.set(_cache_key(category), [], IN_FLIGHT_SECONDS)
        pending.append(group)
    if not pending:
        return

    executor = ThreadPoolExecutor(max_workers=len(pending))
    for group in pending:
        executor.submit(_fetch_group, group).add_done_callback(_finish(group))
    executor.shutdown(wait=False)


def _finish(group):
    def record(future):
        error = future.exception()
        if error is not None:
            _remember_failure(group, error)
        _cache().delete(_started_key(group))
    return record


def _wait_for(groups):
    """진행 중인 검색이 끝나거나 시작 후 WAIT_SECONDS가 지날 때까지 기다린다."""
    cache = _cache()
    while True:
        now = time.time()
        deadlines = [
            started + WAIT_SECONDS
            for started in (cache.get(_started_key(group)) for group in groups)
            if started and now < started + WAIT_SECONDS
        ]
        if not deadlines:
            return
        time.sleep(max(0.01, min(0.2, max(deadlines) - now)))


def refresh(groups=None):
    """캐시가 빈 묶음을 동시에 검색하고, 진행 중인 검색을 제한 시간까지 기다린다."""
    groups = groups or CATEGORY_GROUPS
    _start(groups)
    _wait_for(groups)


def warm_up():
    """자동글 관리 화면을 열 때 부른다. 버튼을 누르기 전에 검색을 미리 시작해 둔다."""
    if not ENABLED:
        return
    try:
        _start(CATEGORY_GROUPS)
    except Exception as error:
        print("[TRENDING_TOPICS_ERROR] warm_up", f"{type(error).__name__}: {error}")


def trending_topic_items(category):
    """카테고리의 웹 검색 이슈 주제. 쓸 수 없으면 빈 목록."""
    if not ENABLED or category not in CATEGORY_LABELS:
        return []
    cache = _cache()
    group = next((group for group in CATEGORY_GROUPS if category in group), [category])
    if cache.get(_cache_key(category)) is None or cache.get(_started_key(group)):
        # 추천 화면은 카테고리를 차례로 부르므로, 처음 비었을 때 모든 묶음을
        # 한꺼번에 검색해 두어야 묶음마다 기다리지 않는다.
        try:
            refresh()
        except Exception as error:
            _remember_failure(group, error)
    items = cache.get(_cache_key(category))
    return [dict(item) for item in (items or [])]
