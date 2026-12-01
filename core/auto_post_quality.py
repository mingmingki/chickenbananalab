"""시간별 AI 자동글을 초안으로 저장하기 전에 확인하는 품질 기준.

애드센스의 "가치가 별로 없는 콘텐츠" 거절은 문장이 사람 같은지가 아니라
독자가 얻는 것이 있는지로 판단한다. 그래서 여기서는 분량, 구성, 실제 절차나
기준의 유무, 반복 표현, 기존 글과의 중복, 지어낸 경험을 본다.
"""

import re

from django.utils.html import strip_tags


MIN_PLAIN_CHARS = 1500
MIN_SECTIONS = 3
MIN_LIST_ITEMS = 3
MAX_FILLER_PHRASES = 4
DUPLICATE_SIMILARITY = 0.5
COMPARE_RECENT_POSTS = 300

# 정보 없이 분량만 늘리는 상투 표현
FILLER_PHRASES = (
    "알아보겠습니다",
    "살펴보겠습니다",
    "알아보도록 하겠습니다",
    "살펴보도록 하겠습니다",
    "정리해 보겠습니다",
    "결론적으로",
    "마무리하며",
    "도움이 되셨길 바랍니다",
    "도움이 되었으면 합니다",
    "참고하시기 바랍니다",
    "많은 관심이 쏠리고 있습니다",
    "주목받고 있습니다",
    "다음번에는",
    "다음 글에서",
)

# 운영자 메모·경험창고 없이 쓰면 지어낸 경험이 되는 1인칭 표현
FIRST_PERSON_MARKERS = (
    "제가 직접",
    "제가 현장에서",
    "현장에서 제가",
    "직접 해보니",
    "직접 해 보니",
    "직접 써보니",
    "직접 써 보니",
    "직접 사용해 보니",
    "직접 사용해보니",
    "제 경험",
    "저희 현장",
    "저희 팀",
    "제가 일하는",
    "실제로 써 본 결과",
)


def plain_text(html):
    text = strip_tags(str(html or ""))
    text = text.replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", text).strip()


def _normalize_title(value):
    return re.sub(r"[^0-9a-z가-힣]+", "", str(value or "").lower())


def _shingles(text, size=5):
    compact = re.sub(r"\s+", "", text)
    return {compact[i:i + size] for i in range(max(len(compact) - size + 1, 0))}


def _similarity(left, right):
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def check_auto_post(title, content, existing_posts=(), allow_first_person=False):
    """품질 기준에 걸린 이유 목록을 돌려준다. 빈 목록이면 통과다.

    existing_posts는 (제목, 본문 HTML) 쌍의 목록이다.
    """
    problems = []
    text = plain_text(content)
    html = str(content or "")

    if len(text) < MIN_PLAIN_CHARS:
        problems.append(f"본문이 {len(text)}자로 짧습니다(최소 {MIN_PLAIN_CHARS}자)")

    sections = len(re.findall(r"<h2[\s>]", html, flags=re.I))
    if sections < MIN_SECTIONS:
        problems.append(f"h2 소제목이 {sections}개입니다(최소 {MIN_SECTIONS}개)")

    list_items = len(re.findall(r"<li[\s>]", html, flags=re.I))
    has_table = bool(re.search(r"<table[\s>]", html, flags=re.I))
    if list_items < MIN_LIST_ITEMS and not has_table:
        problems.append("절차·체크리스트·비교표처럼 따라 할 수 있는 목록이나 표가 없습니다")

    filler_count = sum(text.count(phrase) for phrase in FILLER_PHRASES)
    if filler_count > MAX_FILLER_PHRASES:
        problems.append(f"정보 없는 상투 표현이 {filler_count}번 나옵니다(최대 {MAX_FILLER_PHRASES}번)")

    if not allow_first_person:
        invented = [marker for marker in FIRST_PERSON_MARKERS if marker in text]
        if invented:
            problems.append(
                "운영자 메모 없이 1인칭 경험을 썼습니다: " + ", ".join(invented[:3])
            )

    title_key = _normalize_title(title)
    own_shingles = _shingles(text)
    for other_title, other_content in existing_posts:
        if title_key and title_key == _normalize_title(other_title):
            problems.append(f"같은 제목의 글이 이미 있습니다: {other_title}")
            break
        score = _similarity(own_shingles, _shingles(plain_text(other_content)))
        if score >= DUPLICATE_SIMILARITY:
            problems.append(f"기존 글과 본문이 {score:.0%} 겹칩니다: {other_title}")
            break

    return problems


def recent_posts_for_comparison():
    from .models import Post

    return list(
        Post.objects.order_by("-created_at").values_list("title", "content")[:COMPARE_RECENT_POSTS]
    )


def ensure_auto_post_quality(ai_data, allow_first_person=False):
    """기준에 못 미치면 저장하지 않도록 ValueError를 낸다."""
    problems = check_auto_post(
        ai_data.get("title", ""),
        ai_data.get("content", ""),
        existing_posts=recent_posts_for_comparison(),
        allow_first_person=allow_first_person,
    )
    if problems:
        raise ValueError("품질 기준 미달로 저장하지 않았습니다: " + " / ".join(problems))
