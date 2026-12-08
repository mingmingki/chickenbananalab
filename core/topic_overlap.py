"""이미 쓴 글과 겹치는 새 주제 거르기(2026-12-08).

낱말 비교(keyword_dedupe)는 같은 말을 쓴 주제만 잡는다. "AI 비서 간 업무 맥락 이동은 권한 설계부터"와
"AI 업무 비서의 협업툴 연동은 권한 범위부터"처럼 말만 바꾼 주제는 놓친다. 그래서 제목의 뜻을 비교한다.

1. 제목 임베딩으로 가장 가까운 글을 찾는다. SURE_SCORE 이상이면 같은 글로 보고 뺀다.
   (운영 글 692개로 재 보니 같은 사건·같은 질문을 다룬 글은 0.74~0.91, 서로 다른 글 쌍의 99.9%는 0.59 아래)
2. ASK_SCORE~SURE_SCORE 사이는 분야만 같은 글도 섞여 있어, 그 짝들만 GPT에게 한 번에 묻는다.
3. 임베딩·GPT를 부르지 못하면 아무것도 빼지 않는다(낱말 비교 중복 검사는 따로 돈다).
"""

import json
import logging
import math
import re

from django.utils.html import strip_tags

from . import gpt_ai

logger = logging.getLogger(__name__)

SURE_SCORE = 0.78
ASK_SCORE = 0.55
NEIGHBOURS = 2
MAX_QUESTIONS = 40
TITLE_CHARS = 120

SKIP_PREFIX = "이미 쓴 글과 겹쳐 쓰지 않았습니다: "


def clean_title(value):
    text = re.sub(r"\s+", " ", strip_tags(str(value or ""))).strip()
    return text[:TITLE_CHARS]


def written_titles():
    """이미 쓴 글 제목(공개·비공개 모두, 최근 것부터, 같은 제목은 한 번)."""
    from .models import Post

    titles, seen = [], set()
    for title in Post.objects.order_by("-created_at").values_list("title", flat=True):
        title = clean_title(title)
        if title and title not in seen:
            seen.add(title)
            titles.append(title)
    return titles


def _unit(vector):
    size = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / size for value in vector]


def _vectors(texts):
    """글마다 단위 벡터. 부를 수 없거나 실패하면 None."""
    if not texts or not gpt_ai.is_configured():
        return None
    try:
        return [_unit(vector) for vector in gpt_ai.embed(texts)]
    except Exception as error:
        logger.warning("topic_overlap_embed_failed %s: %s", type(error).__name__, error)
        return None


def _scores(vector, others):
    try:
        import numpy

        if not others:
            return []
        return numpy.asarray(others, dtype=float).dot(numpy.asarray(vector, dtype=float)).tolist()
    except ImportError:
        return [sum(a * b for a, b in zip(vector, other)) for other in others]


def _ask_same(questions):
    """[(후보, [겹칠 수 있는 제목])] 가운데 사실상 같은 글인 번호(0부터)의 집합."""
    lines = [
        "블로그에 새로 쓸 주제 후보가 이미 있는 글(또는 먼저 정한 후보)과 사실상 같은 글이 되는지 판단해줘.",
        "- 같은 글: 같은 사건·발표를 다루거나 같은 독자 질문에 답해서, 새 글을 읽어도 새로 얻을 것이 거의 없다.",
        "- 다른 글: 분야나 낱말만 겹치고 다루는 사건·작업·판단 기준이 다르다. 시리즈의 다른 편처럼 다루는 범위가 다르면 다른 글이다.",
        '같은 글인 번호만 JSON으로 답해: {"same": [번호, ...]}',
        "",
    ]
    for number, (candidate, titles) in enumerate(questions, start=1):
        lines.append(f"{number}. 후보: {candidate}")
        lines.append("   기존: " + " / ".join(titles))
    try:
        answer = json.loads(gpt_ai.generate_text("\n".join(lines), json_mode=True, timeout=60) or "{}")
        numbers = answer.get("same") or []
    except Exception as error:
        logger.warning("topic_overlap_ask_failed %s: %s", type(error).__name__, error)
        return set()
    same = set()
    for number in numbers:
        try:
            index = int(number) - 1
        except (TypeError, ValueError):
            continue
        if 0 <= index < len(questions):
            same.add(index)
    return same


def find_overlaps(candidates, written):
    """candidates 가운데 이미 쓴 글과 겹치는 것의 {번호: 겹치는 글 제목}.

    앞에서 남긴 후보도 비교 대상이라, 같은 묶음에서 비슷한 주제 둘을 다 쓰지 않는다.
    """
    candidates = [clean_title(text) for text in candidates]
    written = [clean_title(text) for text in written if clean_title(text)]
    if not any(candidates):
        return {}
    vectors = _vectors(written + candidates)
    if vectors is None:
        return {}
    written_vectors, candidate_vectors = vectors[:len(written)], vectors[len(written):]

    overlaps, questions, kept, kept_titles = {}, [], [], []
    for index, (candidate, vector) in enumerate(zip(candidates, candidate_vectors)):
        if not candidate:
            continue
        pairs = list(zip(_scores(vector, written_vectors + kept), written + kept_titles))
        near = sorted((pair for pair in pairs if pair[0] >= ASK_SCORE), reverse=True)[:NEIGHBOURS]
        if near and near[0][0] >= SURE_SCORE:
            overlaps[index] = near[0][1]
            continue
        if near:
            questions.append((index, near))
        kept.append(vector)
        kept_titles.append(candidate)

    if questions:
        questions.sort(key=lambda question: question[1][0][0], reverse=True)
        questions = questions[:MAX_QUESTIONS]
        same = _ask_same([(candidates[index], [title for _score, title in near]) for index, near in questions])
        for number in same:
            index, near = questions[number]
            overlaps[index] = near[0][1]

    for index, title in sorted(overlaps.items()):
        logger.info("topic_overlap_skip candidate=%r overlaps=%r", candidates[index], title)
    return overlaps


def overlapping_title(keyword):
    """keyword가 이미 쓴 글과 겹치면 그 글 제목, 아니면 빈 문자열."""
    return find_overlaps([keyword], written_titles()).get(0, "")
