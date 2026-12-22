"""글과 내용이 가까운 다른 글을 고른다(관련 글 목록과 본문 속 '함께 보면 좋은 글').

예전에는 같은 카테고리의 최신 글 4개를 보여 줘서 주제가 맞지 않는 글이 많았다. 검색으로 들어온
사람이 다음 글로 넘어가야 체류 시간과 페이지뷰(광고 노출)가 늘고, 본문 속 내부 링크는 검색엔진이
오래된 글까지 다시 찾아오게 한다. 그래서 태그·겨냥 검색어·제목 낱말이 겹치는 정도로 점수를 매긴다.
"""

import re

from django.utils.html import escape

CANDIDATES = 300  # 최근 공개 글 가운데 이만큼만 비교한다(글이 많아져도 빠르게).
BOX_LINKS = 3   # 본문 속 상자
LIST_LINKS = 4  # 글 아래 목록(본문 상자와 겹치지 않는 글)

_WORD_RE = re.compile(r"[0-9A-Za-z가-힣]+")
# 제목에 흔해서 관련성을 말해 주지 못하는 말
_COMMON = {
    "정리", "방법", "총정리", "알아보기", "가이드", "추천", "비교", "확인", "이유", "기준", "알아둘", "점", "것",
    "한눈에", "하는", "법", "꿀팁", "최신", "올해", "지금", "먼저", "따져야", "할", "볼", "때", "전에",
    "현장", "실무", "의미", "달라지는", "쟁점", "기술",
}


def _words(text):
    words = set()
    for word in _WORD_RE.findall(str(text or "").lower()):
        # 조사가 붙은 말(아이폰을, 맥북과)도 앞 두 글자 이상이 같으면 같은 말로 본다.
        word = re.sub(r"(은|는|이|가|을|를|과|와|의|에|로|으로|에서|부터|까지|도|만)$", "", word)
        if len(word) >= 2 and word not in _COMMON:
            words.add(word)
    return words


def _tags(post):
    return {tag.lower() for tag in post.tag_list}


def score(post, other):
    points = 0.0
    points += 3.0 * len(_tags(post) & _tags(other))
    target = (post.target_keyword or "").strip().lower()
    other_target = (getattr(other, "target_keyword", "") or "").strip().lower()
    if target and other_target:
        points += 2.0 * len(_words(target) & _words(other_target))
    points += 1.5 * len(_words(post.title) & _words(other.title))
    if post.category == other.category:
        points += 1.0
    return points


LIGHT_FIELDS = ("id", "slug", "title", "tags", "target_keyword", "category", "created_at")
HUB_BONUS = 1.5


def _hubs():
    try:
        from .growth_loop import hub_ids
        return hub_ids()
    except Exception:
        return set()


def related_ids(post, queryset, limit=4):
    """queryset(공개 글)에서 post와 가까운 글의 id limit개. 점수가 같으면 최신 글 먼저.

    겹치는 것이 없으면 같은 카테고리 최신 글로 채운다. 본문은 읽지 않는다(목록 비교만).
    """
    candidates = list(queryset.exclude(pk=post.pk).only(*LIGHT_FIELDS).order_by("-created_at")[:CANDIDATES])
    scored = [(score(post, other), index, other) for index, other in enumerate(candidates)]
    matched = [item for item in scored if item[0] > 1.0]  # 카테고리만 같은 글(1점)은 관련 글로 치지 않는다.
    # 2026-12-22 성장 엔진: 주제가 가까운 글 가운데 검색으로 찾아오는 글(허브)을 조금 앞세운다.
    # 관련 없는 글을 끌어오지는 않는다(이미 관련 글로 뽑힌 것끼리만 순서를 바꾼다).
    hubs = _hubs()
    if hubs:
        matched = [(points + (HUB_BONUS if other.pk in hubs else 0.0), index, other) for points, index, other in matched]
    matched.sort(key=lambda item: (-item[0], item[1]))
    picked = [other for _score, _index, other in matched[:limit]]
    if len(picked) < limit:
        seen = {other.pk for other in picked}
        picked += [other for other in candidates if other.category == post.category and other.pk not in seen][: limit - len(picked)]
    return [other.pk for other in picked]


def insert_reading_box(content_html, posts):
    """본문 가운데쯤(세 번째 h2 앞, 없으면 끝)에 '함께 보면 좋은 글' 상자를 넣는다."""
    posts = [post for post in posts if post][:BOX_LINKS]
    if not posts:
        return content_html
    items = "".join(
        f'<li><a href="{escape(post.get_absolute_url())}">{escape(post.title)}</a></li>' for post in posts
    )
    box = f'<aside class="read-next" aria-label="함께 보면 좋은 글"><strong>함께 보면 좋은 글</strong><ul>{items}</ul></aside>'
    headings = [match.start() for match in re.finditer(r"<h2[\s>]", content_html)]
    if len(headings) >= 3:
        at = headings[2]
        return content_html[:at] + box + content_html[at:]
    return content_html + box
