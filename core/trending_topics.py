"""최근 중요한 기사를 찾아, 기술적 의견을 더할 수 있는 실무 글 주제로 바꾼다.

오늘자 키워드 추천과 시간별 자동글이 함께 쓴다. 네이버 뉴스 제목을 그대로
키워드로 쓰면 기사 한 건을 다시 쓰는 글이 되기 쉬워서, 여기서는 이슈를 근거로
"이 소식이 기술적으로 무엇을 뜻하고 현장에서 무엇이 달라지는지"를 다루는 주제문을 만든다.

두 단계로 나눈다(2026-12).
1. 이슈 찾기: GPT 웹 검색(검색 출처가 없는 답은 버린다)과 네이버 뉴스(core/news_search.py가
   거르고 중요도 순으로 고른 기사)를 함께 쓴다. 둘 중 하나가 실패해도 나머지로 이어 간다.
2. 주제: 1단계 이슈 목록과 네이버 인기 검색어로 주제문을 만든다(검색 없음).
한 번에 검색과 형식을 함께 시키면 모델이 검색을 건너뛰고 기억으로 답했다(Gemini 때).
2026-12-08부터 두 단계 모두 GPT(core/gpt_ai.py)로 한다. 검색은 1번에 $0.01이 붙어서
묶음마다 2번까지만 검색하게 한다.

- 카테고리를 묶어 한 번에 검색하고, 묶음은 동시에 돌린다.
- 결과는 작업자 프로세스끼리 나눠 쓰는 캐시에 몇 시간 둔다.
- 실패하거나 검색 근거가 없으면 그 카테고리 추천은 빈다. 2026-12-08부터 기본 글감으로 채우지 않는다.
- 주제 단계에는 카테고리마다 이미 쓴 글 제목을 보여 주어, 같은 주제를 처음부터 내지 않게 한다.
"""

import os
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from django.core.cache import caches
from django.db import connections as db_connections
from django.utils import timezone

from . import gpt_ai, keyword_opportunity, naver_searchad, news_search, post_rules, post_voice
from .ai_topic_pool import CATEGORY_GUIDES, CATEGORY_LABELS


SEARCH_MODEL = gpt_ai.SEARCH_MODEL
TOPIC_MODEL = gpt_ai.TEXT_MODEL
# 묶음(카테고리 3~4개)마다 검색 횟수 상한
SEARCH_CALLS_PER_GROUP = 2
TOPICS_PER_CATEGORY = 5
# 검색 기회 키워드가 있는 카테고리는 검색 수요 주제를 이만큼 이상, 뉴스 주제는 이만큼까지만 만든다.
# 뉴스 해설 글은 며칠 지나면 검색이 끊겨서, 꾸준히 찾는 실무 질문(공사일보 양식, 레빗 단축키 등)을 먼저 채운다.
SEARCH_TOPICS_MIN = 2
# 2026-12-22 글 규칙(core/post_rules.py): 뉴스 주제는 법령·기준·단가 변경만이라 카테고리마다 1개까지.
NEWS_TOPICS_MAX = 1
OPPORTUNITIES_PER_CATEGORY = 8
# 주제 단계에 넘기는 카테고리별 이슈 수(웹 검색 이슈 먼저, 나머지를 네이버 기사로)
ISSUES_PER_CATEGORY = 6
# 안전 주제는 기준이 바뀌었거나 새 기술일 때만, 카테고리마다 이만큼까지
MAX_SAFETY_TOPICS = 1
CACHE_SECONDS = 3 * 60 * 60
FAILURE_CACHE_SECONDS = 10 * 60
# 검색이 붙은 호출은 30초 안팎 걸린다.
SEARCH_TIMEOUT_SECONDS = 60
TOPIC_TIMEOUT_SECONDS = 40
# 검색을 시작한 뒤 이 시간까지만 결과를 기다린다(운영 nginx는 300초까지 기다린다).
# 2026-12-07 운영에서 묶음마다 28~60초 걸렸다. 덜 끝난 묶음은 끝나는 대로 캐시에 들어간다.
WAIT_SECONDS = 90
IN_FLIGHT_SECONDS = SEARCH_TIMEOUT_SECONDS + TOPIC_TIMEOUT_SECONDS + 30
CACHE_VERSION = "v7"
# 주제 단계에 보여 주는 카테고리별 기존 글 제목 수(최근 것부터)
WRITTEN_TITLES_PER_CATEGORY = 25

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

# 막는 말이 들어 있어도 독자를 지키는 정보 글이면 허용한다(전세사기 예방, 보이스피싱 대응 등).
ALLOWED_PHRASES = ("전세사기", "전세 사기", "사기 예방", "사기 문자", "사기 피해 예방", "사기 수법", "보이스피싱", "스미싱")


def has_blocked_word(text):
    text = str(text or "")
    for phrase in ALLOWED_PHRASES:
        text = text.replace(phrase, " ")
    return any(word in text for word in BLOCKED_WORDS)


# 테스트 명령에서는 실제 GPT를 부르지 않는다(맥북 .env에 키가 들어갈 수 있다).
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
    """1단계: 기술적으로 의견을 낼 만한 중요한 최근 소식만 찾게 하는 짧은 질문.

    길게 형식을 정하면 검색을 건너뛰므로 찾을 것·뺄 것·줄 형식만 적는다.
    """
    now = now or timezone.localtime()
    lines = [
        f"오늘은 {now:%Y년 %m월 %d일}이다.",
        "웹 검색으로 최근 14일 안에 나온 기사·발표 가운데, 아래 분야 실무자가 기술적으로 의견을 낼 만한 중요한 소식을 찾아줘. 분야마다 최대 4개.",
        "",
    ]
    lines += [
        f"- {category}: {CATEGORY_LABELS[category]} — {news_search.PROFILES[category]['focus']}"
        for category in group
    ]
    lines += [
        "",
        "중요한 소식: 새 기술·공법·자재·장비의 도입과 실증, 설계·시공 기준과 제도의 개정·시행, 공사비·자재값처럼 현장 판단을 바꾸는 수치, 여러 언론이 함께 다룬 대형 사업의 기술적 쟁점, 주요 소프트웨어의 새 버전·기능.",
        "빼줘: 안전점검·캠페인·교육·공모전·시상·봉사·기부·인사·행사 기사, 인명 사고·범죄·재판·정치 공방·연예·투자 권유·루머, 단순 수주·분양 홍보.",
        "안전 소식은 기준이 바뀌었거나 새 기술이 들어온 것만, 분야마다 1개까지. 국내 소식을 먼저 찾고, 해외 소식은 국내 실무에 영향이 있을 때만.",
        "한 줄에 하나씩 '분야값: 누가 언제 무엇을 했는지 / 기술적으로 볼 점'으로만 써줘. 찾지 못한 분야는 쓰지 마.",
    ]
    return "\n".join(lines)


def written_titles_for(group):
    """카테고리별로 이미 쓴 글 제목(최근 것부터, 비공개 초안 포함).

    목록을 못 읽어도 추천은 이어 간다(제목 없이 주제를 만든다).
    """
    from .models import Post

    titles = {category: [] for category in group}
    try:
        rows = list(
            Post.objects.filter(category__in=group).order_by("-created_at").values_list("category", "title")
        )
    except Exception as error:
        print("[TRENDING_WRITTEN_TITLES_ERROR]", ",".join(group), f"{type(error).__name__}: {error}")
        return titles
    for category, title in rows:
        title = re.sub(r"<[^>]+>", "", str(title or "")).strip()[:80]
        if title and len(titles[category]) < WRITTEN_TITLES_PER_CATEGORY:
            titles[category].append(title)
    return titles


def build_prompt(group, issues=(), now=None, popular=None, written=None):
    """2단계: 검색으로 확인한 이슈(issues)와 인기 검색어(popular)로 글 주제를 만든다.

    popular: {카테고리: [{"keyword", "monthly"}, ...]} 네이버에서 많이 검색되는 관련 검색어.
    written: {카테고리: [제목, ...]} 이미 쓴 글. 같은 주제를 다시 내지 않게 보여 준다.
    """
    now = now or timezone.localtime()
    lines = [
        "너는 ABCHICKEND(건설기술·BIM·IT 자동화 블로그)의 주제 편집자다. 이 블로그는 중요한 기사에 현장 기술자의 의견을 더하는 글을 쓴다.",
        f"현재 시각: {now:%Y-%m-%d %H:%M}",
        "",
    ]
    if issues:
        lines += [
            "아래는 웹 검색과 네이버 뉴스로 확인한 최근 이슈다('언론 N곳'은 그 소식을 다룬 언론 수). 이 목록의 사실만 근거로 쓰고, 목록에 없는 사실을 보태지 않는다.",
            *[_issue_line(number, issue) for number, issue in enumerate(issues, start=1)],
            "",
            "이 가운데 기술적으로 의견을 더할 거리가 있는 중요한 이슈를 골라, 이슈마다 블로그 글 주제를 하나씩 만든다. 기술 내용이 없는 홍보·행사성 이슈는 건너뛴다.",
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
        "1. 뉴스 요약이나 일반론 가이드가 아니라, 이 소식이 기술적으로 무엇을 뜻하는지·현장에서 무엇이 달라지는지·어떤 한계나 쟁점이 있는지에 의견을 담을 수 있는 주제로 만든다.",
        "2. 인명 사고·피해자 중심 사건, 범죄, 정치 공방, 연예·가십, 특정 종목·코인 투자 권유, 의료 조언, 루머·추측, 성인·도박은 제외한다. 안전 주제는 기준 개정이나 새 기술일 때만, 카테고리마다 1개까지.",
        "3. 계획·검토·추진 중인 일을 확정된 것처럼 쓰지 않는다.",
        "4. 주제문은 18~45자, 검색창에 칠 법한 자연스러운 한국어 문장으로 쓴다. 쉼표로 명사를 나열하지 말고, 기사 제목을 그대로 쓰지 않는다.",
        "5. 같은 이슈를 두 번 쓰지 않는다.",
        post_rules.TOPIC_RULES,
        f"6. 카테고리마다 최대 {TOPICS_PER_CATEGORY}개. 억지로 채우지 않는다.",
        "7. 검색어 칸에는 이 글을 찾을 사람이 네이버·구글 검색창에 실제로 칠 2~4단어 하나를 쓴다(예: 공사일보 양식, 레빗 패밀리 만들기). 주제와 직접 관계없는 인기 검색어를 붙이지 않는다.",
    ]
    # 2026-12-14: 주제문이 "~확인할 기준", "점검 순서"로만 끝나 사이트 전체가 같은 틀로 보였다.
    lines += [post_voice.topic_shape_rule([title for titles in (written or {}).values() for title in titles])]
    written_lines = [
        f"- {category}: " + " / ".join((written or {}).get(category, []))
        for category in group
        if (written or {}).get(category)
    ]
    if written_lines:
        lines += [
            "",
            "이 블로그에 이미 있는 글(카테고리별 최근 제목):",
            *written_lines,
            "- 위 글과 같은 질문에 답하거나 같은 내용을 다루는 주제는 만들지 않는다. 표현만 바꾼 주제도 같은 주제다.",
            "- 같은 이슈를 다시 다룰 때는 위 글에 없는 새 사실(개정·발표·수치)이 있을 때만, 그 새 사실을 주제로 삼는다.",
        ]
    popular_lines = [
        f"- {category}: " + " / ".join(
            f"{item['keyword']}({keyword_opportunity.describe(item)})" for item in (popular or {}).get(category, [])
        )
        for category in group
        if (popular or {}).get(category)
    ]
    if popular_lines:
        lines += [
            "",
            "검색 기회 키워드: 네이버에서 꾸준히 검색되고(월 검색수), 이미 쌓인 블로그 글이 적고(블로그 문서), 광고 단가가 붙는(광고경쟁) 검색어다. 기회 점수가 높은 것부터 놓았다.",
            *popular_lines,
            f"8. 위에 검색 기회 키워드가 있는 카테고리는 그 가운데 실무 글로 답할 수 있는 것을 골라 검색 수요 주제를 {SEARCH_TOPICS_MIN}개 이상 먼저 만든다. 이때 이슈 번호는 0이고, 검색어 칸에는 고른 키워드를 그대로 쓰며, 주제문은 그 검색어로 찾는 실무자가 궁금한 것(방법·양식·기준·비용·오류 해결)에 바로 답하는 문장으로 만든다.",
            f"9. 그 카테고리의 뉴스 이슈 주제는 {NEWS_TOPICS_MAX}개까지만 만든다. 검색수가 많아도 위 2번에서 제외한 주제나 특정 상품 광고성 주제는 쓰지 않는다.",
            "10. 이미 있는 글과 같은 검색어를 겨냥하는 주제는 만들지 않는다(같은 검색어로 글 두 개가 겨루면 둘 다 밀린다).",
        ]
    lines += [
        "",
        "출력 형식: 설명이나 머리말 없이 한 줄에 하나, 탭 문자로 정확히 5칸.",
        "category<TAB>이슈 번호<TAB>주제문<TAB>기술 의견 방향(글에서 짚을 기술적 판단, 60자 이내)<TAB>검색어",
        "category에는 위 영문 값만 쓴다.",
    ]
    return "\n".join(lines)


def _issue_line(number, issue):
    line = f"{number}. [{issue['category']}] {issue['text']}"
    if issue.get("origin") == "news":
        line += f" (네이버 뉴스 · 언론 {issue.get('outlets', 1)}곳)"
    return line


def _response_text(response):
    if isinstance(response, str):
        return response
    return str(getattr(response, "text", "") or "")


def _line_spans(text):
    """[(줄, 시작, 끝)] — 인용 위치를 줄에 맞추는 데 쓴다."""
    spans = []
    position = 0
    for line in text.split("\n"):
        spans.append((line, position, position + len(line)))
        position += len(line) + 1
    return spans


def _sources_by_line(result):
    """{줄 번호: [출처]} — 줄 안에 붙은 인용(url_citation)을 그 줄의 출처로 본다."""
    by_line = {}
    spans = _line_spans(_response_text(result))
    for citation in getattr(result, "citations", None) or []:
        for index, (_line, start, end) in enumerate(spans):
            if start <= citation["start"] <= end:
                by_line.setdefault(index, []).append({"uri": citation["url"], "title": citation["title"]})
                break
    return by_line


def _clean(value):
    return " ".join(str(value or "").replace("\t", " ").split()).strip(" -*\"'")


def is_acceptable_topic(keyword):
    if not (12 <= len(keyword) <= 60):
        return False
    if keyword.count(",") + keyword.count("、") >= 2:
        return False
    return not has_blocked_word(keyword)


_ISSUE_LINE_RE = re.compile(r"^[\s\-*•·\d.)]*\**\s*\[?([a-z_]+)\]?\s*\**\s*[:：]\s*(.+)$")


def parse_issues(result, group):
    """1단계 답에서 [{"category", "text", "source"}]를 뽑는다. 검색 출처가 없으면 빈 목록."""
    if not getattr(result, "sources", None):
        return []

    by_line = _sources_by_line(result)
    issues = []
    per_category = {}
    safety = {}
    for index, raw_line in enumerate(_response_text(result).split("\n")):
        match = _ISSUE_LINE_RE.match(gpt_ai.strip_citations(raw_line))
        if not match:
            continue
        category = match.group(1).lower()
        text = _clean(match.group(2).replace("**", ""))
        if category not in group or len(text) < 10 or has_blocked_word(text):
            continue
        # 웹 검색 답에도 네이버 기사와 같은 거르기(행사·사고·안전 홍보)를 쓴다.
        headline = re.split(r"\s+/\s+", text, maxsplit=1)[0]
        if news_search.is_noise(category, headline):
            continue
        if per_category.get(category, 0) >= TOPICS_PER_CATEGORY:
            continue
        if news_search.is_safety(headline):
            if safety.get(category, 0) >= MAX_SAFETY_TOPICS:
                continue
            safety[category] = safety.get(category, 0) + 1
        per_category[category] = per_category.get(category, 0) + 1
        sources = by_line.get(index) or []
        issues.append({
            "category": category,
            "text": text[:240],
            "source": sources[0] if sources else None,
            "origin": "web",
        })
    return issues


def news_issues_for(group):
    """카테고리마다 news_search가 고른 네이버 기사를 이슈로. 실패하면 빈 목록."""
    issues = []
    for category in group:
        try:
            issues += [news_search.as_issue(item) for item in news_search.collect(category)]
        except Exception as error:
            print("[TRENDING_NEWS_ERROR]", f"category={category}", f"{type(error).__name__}: {error}")
    return issues


def merge_issues(web_issues, news_issues, group):
    """카테고리마다 웹 검색 이슈를 먼저, 남는 자리를 같은 소식이 아닌 네이버 기사로 채운다."""
    merged = []
    for category in group:
        web = [issue for issue in web_issues if issue["category"] == category]
        picked = web[:ISSUES_PER_CATEGORY]
        safety = sum(1 for issue in picked if news_search.is_safety(issue["text"]))
        for issue in news_issues:
            if len(picked) >= ISSUES_PER_CATEGORY:
                break
            if issue["category"] != category:
                continue
            title = issue["source"]["title"]
            if any(news_search.covers(other["text"], title) for other in picked):
                continue
            if news_search.is_safety(title):
                if safety >= MAX_SAFETY_TOPICS:
                    continue
                safety += 1
            picked.append(issue)
        merged += picked
    return merged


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


def parse_topics(response, group, issues=(), now=None, news_limits=None):
    """2단계 답에서 카테고리별 주제 목록을 만든다. 이슈 번호가 맞지 않는 줄은 버린다.

    news_limits: {카테고리: 뉴스 주제 상한}. 검색 수요 주제 자리를 남겨 두는 데 쓴다.
    """
    now = now or timezone.localtime()
    result = {category: [] for category in group}
    seen = set()
    used_issues = set()
    safety = {}
    news_counts = {}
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
            if news_counts.get(category, 0) >= (news_limits or {}).get(category, TOPICS_PER_CATEGORY):
                continue
            news_counts[category] = news_counts.get(category, 0) + 1
            if issue.get("origin") == "news":
                reason = f"뉴스 이슈 · 언론 {issue.get('outlets', 1)}곳 · {issue['source']['title'][:90]}"
            else:
                reason = f"웹 검색 이슈 · {issue['text'][:90]}"
            source = issue.get("source")
        elif number == "0":
            if not matched:
                continue
            reason = "검색 수요 · 네이버에서 꾸준히 찾는 주제"
            source = None
        else:
            continue
        # 2026-12-22 글 규칙: 소식 정리형 주제, 건설·BIM 밖의 IT 소식, 억지로 건설을 붙인 주제는 뺀다.
        if post_rules.topic_problem(keyword, reason, category):
            continue
        if news_search.is_safety(keyword):
            if safety.get(category, 0) >= MAX_SAFETY_TOPICS:
                continue
            safety[category] = safety.get(category, 0) + 1
        seen.add(key)

        if angle:
            reason += f" · 기술 의견 방향: {angle}"
        result[category].append({
            "category": CATEGORY_LABELS[category],
            "category_slug": category,
            "keyword": keyword,
            "reason": reason,
            "source": (source or {}).get("title") or ("웹 검색" if source is not None else ""),
            "source_url": (source or {}).get("uri", ""),
            "published_at": now.isoformat(),
            "search_keyword": search_keyword,
        })
    return result


def rank_by_opportunity(items, opportunities=()):
    """주제마다 검색 기회 점수(수요·블로그 문서 수·광고 단가·정보 의도)를 붙이고 높은 순서로 놓는다.

    검색광고 키가 없으면 그대로 둔다. 검색어가 있는 주제만 조회한다. 주제문 전체를 넣으면
    검색광고 API가 400을 돌려주어 같은 묶음의 다른 검색어 수까지 잃었다(2026-12-07 운영).
    opportunities: 이미 점수를 매긴 검색 기회 키워드(다시 묻지 않는다).
    """
    terms = [item["search_keyword"] for item in items if item.get("search_keyword")]
    if not terms or not naver_searchad.is_configured():
        return items
    known = {naver_searchad.normalize(item["keyword"]): item for item in opportunities or ()}
    missing = [term for term in terms if naver_searchad.normalize(term) not in known]
    stats = naver_searchad.keyword_stats(missing) if missing else {}
    for item in items:
        term = item.get("search_keyword")
        if not term:
            continue
        stat = known.get(naver_searchad.normalize(term)) or stats.get(term)
        if not stat:
            continue
        stat = dict(stat)
        if "docs" not in stat and stat.get("monthly"):
            stat["docs"] = keyword_opportunity.blog_document_count(term)
        stat["score"] = keyword_opportunity.score(stat, stat.get("docs"))
        item["monthly_searches"] = int(stat.get("monthly") or 0)
        item["opportunity_score"] = stat["score"]
        if item["monthly_searches"] > 0:
            # "네이버 월 검색 N회"는 대기열 화면(keyword_quality.monthly_searches)이 읽는다.
            item["reason"] += f" · 네이버 월 검색 {item['monthly_searches']:,}회 ({term})"
            item["reason"] += keyword_opportunity.describe_extra(stat)
    return sorted(items, key=lambda item: item.get("opportunity_score", -1), reverse=True)


def popular_keywords_for(group):
    """카테고리별 검색 기회 키워드. 이미 쓴 글의 검색어는 뺀다."""
    if not naver_searchad.is_configured():
        return {}
    taken = targeted_keywords()
    result = {}
    for category in group:
        # 건설 쪽 검색어는 '건설안전기사'처럼 안전이 많아, 검색 수요 주제에서는 뺀다.
        exclude = news_search.SAFETY_WORDS if category in news_search.CONSTRUCTION_CATEGORIES else ()
        picked = naver_searchad.opportunity_keywords(category, limit=OPPORTUNITIES_PER_CATEGORY + 6, exclude=exclude, taken=taken)
        result[category] = [item for item in picked if not has_blocked_word(item["keyword"])][:OPPORTUNITIES_PER_CATEGORY]
    return result


# 이보다 오래된 글의 검색어는 새해 판(2027 연말정산 등)을 다시 쓸 수 있게 비교에서 뺀다.
TARGET_KEYWORD_DAYS = 300


def targeted_keywords():
    """최근 글과 대기열이 겨냥한 검색어. 같은 검색어로 글을 또 쓰지 않게 뺀다."""
    from .models import AIAutoKeywordQueue, Post

    keywords = []
    try:
        since = timezone.now() - timedelta(days=TARGET_KEYWORD_DAYS)
        keywords += list(
            Post.objects.filter(created_at__gte=since).exclude(target_keyword="").values_list("target_keyword", flat=True)
        )
        for context in AIAutoKeywordQueue.objects.exclude(status="failed").values_list("news_context", flat=True):
            if '"search_keyword"' not in str(context or ""):
                continue
            try:
                value = (json.loads(context) or {}).get("search_keyword")
            except (TypeError, ValueError, AttributeError):
                value = ""
            if value:
                keywords.append(str(value).strip())
    except Exception as error:
        print("[TRENDING_TARGETED_ERROR]", f"{type(error).__name__}: {error}")
    return [keyword for keyword in dict.fromkeys(keywords) if keyword]


def _fetch_group(group):
    # 네이버 기사 수집(무료, 40초 안팎)은 GPT 검색과 함께 돌린다.
    with ThreadPoolExecutor(max_workers=1) as pool:
        news_future = pool.submit(news_issues_for, group)
        try:
            search_result = gpt_ai.search(
                build_search_prompt(group),
                timeout=SEARCH_TIMEOUT_SECONDS,
                max_searches=SEARCH_CALLS_PER_GROUP,
            )
            web_issues = parse_issues(search_result, group)
        except gpt_ai.NotConfigured:
            raise
        except Exception as error:
            # 웹 검색이 실패해도 네이버 기사로 주제를 만든다.
            print("[TRENDING_SEARCH_ERROR]", ",".join(group), f"{type(error).__name__}: {error}")
            web_issues = []
        news_issues = news_future.result()
    issues = merge_issues(web_issues, news_issues, group)
    popular = popular_keywords_for(group)
    news_limits = {category: NEWS_TOPICS_MAX if popular.get(category) else TOPICS_PER_CATEGORY for category in group}

    topics = {}
    if issues or any(popular.values()):
        topic_text = gpt_ai.generate_text(
            build_prompt(group, issues, popular=popular, written=written_titles_for(group)),
            model=TOPIC_MODEL,
            timeout=TOPIC_TIMEOUT_SECONDS,
            # 생각(reasoning)에 쓴 토큰도 이 한도에 들어간다.
            max_output_tokens=8192,
        )
        topics = parse_topics(topic_text, group, issues, news_limits=news_limits)
        topics = {category: rank_by_opportunity(items, popular.get(category)) for category, items in topics.items()}

    cache = _cache()
    for category in group:
        items = topics.get(category, [])
        cache.set(_cache_key(category), items, CACHE_SECONDS if items else FAILURE_CACHE_SECONDS)
    print(
        "[TRENDING_TOPICS]",
        f"issues={len(issues)}",
        f"web={len(web_issues)}",
        f"news={len(news_issues)}",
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
        executor.submit(_fetch_group_in_thread, group).add_done_callback(_finish(group))
    executor.shutdown(wait=False)


def _fetch_group_in_thread(group):
    # 작업 스레드는 기존 글 제목을 읽으며 DB 연결을 연다. 요청이 아니라 Django가 닫아 주지 않으므로
    # 끝날 때 이 스레드의 연결을 직접 닫는다.
    try:
        return _fetch_group(group)
    finally:
        db_connections.close_all()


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


FRESH_SEARCH_KEY = "cbl:auto-writer:fresh-search-at"
# 대기열을 다 썼을 때 시간별 자동글이 새로 검색하는 최소 간격(검색 1번 약 150원)
FRESH_SEARCH_GAP_SECONDS = 60 * 60


def forget_today(groups=None):
    """오늘 받아 둔 추천을 지워, 다음에 추천을 읽을 때 새로 검색하게 한다(검색 중인 묶음은 둔다)."""
    cache = _cache()
    for group in groups or CATEGORY_GROUPS:
        if cache.get(_started_key(group)):
            continue
        for category in group:
            cache.delete(_cache_key(category))


def last_fresh_search():
    """시간별 자동글이 마지막으로 추천을 새로 검색한 시각(없으면 None)."""
    value = _cache().get(FRESH_SEARCH_KEY)
    if not value:
        return None
    return datetime.fromtimestamp(value, tz=dt_timezone.utc)


def claim_fresh_search(now=None):
    """새 검색을 해도 되면 시각을 적고 True. 마지막 새 검색 뒤 1시간이 안 됐으면 False."""
    now = now or time.time()
    cache = _cache()
    last = cache.get(FRESH_SEARCH_KEY)
    if last and now - last < FRESH_SEARCH_GAP_SECONDS:
        return False
    cache.set(FRESH_SEARCH_KEY, now, 2 * 24 * 60 * 60)
    return True


def refresh(groups=None):
    """캐시가 빈 묶음을 동시에 검색하고, 진행 중인 검색을 제한 시간까지 기다린다."""
    groups = groups or CATEGORY_GROUPS
    _start(groups)
    _wait_for(groups)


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
