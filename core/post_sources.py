"""자동글 끝에 출처를 붙인다.

2026-12-08 운영: 뉴스·제도 해설 글이 가치 검토에서 "누가 언제 발표했는지 링크가 없다"는 이유로
여러 번 떨어졌다(작성 때 7~8점이던 글이 공개 직전 재검토에서 5~6점). 대기열 항목에 이미 있는
기사·공고 주소를 본문 끝 '출처' 목록으로 붙여, 독자와 검토가 근거를 바로 확인하게 한다.

news_context(JSON)에서 읽는 것
- source_url, source: 추천 주제의 원 기사·자료(제목이 '웹 검색'이면 사이트 주소로 보인다).
- sources: [{"title", "url", "date"}] 운영자가 정한 공식 자료. date는 자료의 게시일(YYYY-MM-DD).
published_at은 추천을 만든 시각이라 게시일로 쓰지 않는다.
"""

import json
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from django.utils import timezone
from django.utils.html import escape

SECTION_TITLE = "출처"
GENERIC_TITLES = {"", "웹 검색"}
WRAPPER_PREFIXES = ('<div class="post-body', '<div class="cbl-ai-human-style')


def _context(news_context):
    try:
        data = json.loads(news_context or "{}")
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def clean_url(url):
    """http(s) 주소만 받고, 검색 도구가 붙인 utm_ 꼬리표는 뗀다. 쓸 수 없으면 빈 문자열."""
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    query = urlencode([(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True) if not key.startswith("utm_")])
    return urlunparse(parsed._replace(query=query, fragment=""))


def sources_from_context(news_context):
    data = _context(news_context)
    raw = []
    if data.get("source_url"):
        raw.append({"title": data.get("source"), "url": data.get("source_url"), "date": ""})
    if isinstance(data.get("sources"), list):
        raw.extend(entry for entry in data["sources"] if isinstance(entry, dict))

    entries, seen = [], set()
    for entry in raw:
        url = clean_url(entry.get("url"))
        key = url.rstrip("/")
        if not url or key in seen:
            continue
        seen.add(key)
        # 검색 결과 제목이 마크다운 머리말("# 금융시장 주요지표")로 올 때가 있다(2026-12-14 시험 글).
        title = " ".join(str(entry.get("title") or "").split()).lstrip("#").strip()[:120]
        if title in GENERIC_TITLES:
            title = urlparse(url).netloc
        entries.append({"title": title, "url": url, "date": str(entry.get("date") or "").strip()[:10]})
    return entries


def add_source_section(content, news_context, checked_on=None):
    """본문에 아직 링크가 없는 출처만 끝에 '출처' 목록으로 붙인다. 붙일 것이 없으면 그대로 돌려준다."""
    content = content or ""
    entries = [
        entry for entry in sources_from_context(news_context)
        if entry["url"] not in content and escape(entry["url"]) not in content
    ]
    if not entries:
        return content
    day = checked_on or timezone.localdate()
    items = "".join(
        f'<li><a href="{escape(entry["url"])}" target="_blank" rel="noopener nofollow">{escape(entry["title"])}</a>'
        + (f" · 게시일 {escape(entry['date'])}" if entry["date"] else "")
        + "</li>"
        for entry in entries
    )
    section = (
        f'\n<h2>{SECTION_TITLE}</h2>\n<ul class="post-sources">{items}</ul>\n'
        + f"<p>위 자료는 {day.year}년 {day.month}월 {day.day}일 기준으로 확인했습니다.</p>\n"
    )
    body = content.rstrip()
    # 자동글 본문은 <div class="post-body ...">(예전 cbl-ai-human-style)로 감싸여 있다. 그 안에 넣어야 글 모양이 이어진다.
    if body.startswith(WRAPPER_PREFIXES) and body.endswith("</div>"):
        return body[: -len("</div>")].rstrip() + section + "</div>"
    return body + section
