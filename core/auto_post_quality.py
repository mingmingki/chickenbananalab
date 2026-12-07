"""AI로 만든 글이 저장·공개되기 전에 거치는 품질 기준.

애드센스의 "가치가 별로 없는 콘텐츠" 거절은 문장이 사람 같은지가 아니라
독자가 얻는 것이 있는지로 판단한다. 두 단계로 본다.

1. 기계 검사(check_auto_post): 분량, 구성, 따라 할 목록·표, 상투 표현,
   지어낸 경험, 기존 글과의 중복.
2. 가치 검토(review_post_value): Gemini가 애드센스 심사 관점에서 실무 가치,
   독자성, 정확성에 점수를 매긴다. 10점 만점에 7점 미만이거나 치명 문제가
   있으면 미달이다.

시간별 자동글은 미달이면 저장하지 않고, 수동 AI 글·자동 번역은 미달이면
공개할 수 없게 표시한다(Post.ai_review_passed). "공개하기"를 누르면 그때의
내용으로 다시 검토한다.
"""

import html as html_lib
import json
import logging
import os
import re
import sys
import time

from django.utils.html import strip_tags


MIN_PLAIN_CHARS = 1500
MIN_SECTIONS = 3
MIN_LIST_ITEMS = 3
MAX_FILLER_PHRASES = 4
DUPLICATE_SIMILARITY = 0.5
COMPARE_RECENT_POSTS = 300

# AI 글 생성 프롬프트에 붙이는 작성 기준(시간별 자동글, 수동 AI 글 생성).
POST_QUALITY_RULES = """
글 품질 기준 (구글·애드센스의 '도움이 되는 콘텐츠' 기준, 위 지시와 충돌하면 이 기준을 따르세요):
- 이 주제를 검색한 실무자가 이 글 하나로 실제 작업을 끝낼 수 있게 쓰세요. 절차는 순서대로, 판단 기준은 구체적인 조건으로, 예시는 실제 작업 장면으로 씁니다.
- 어디에나 있는 정의·일반론은 짧게 줄이고, 실무에서 막히는 지점, 자주 하는 실수, 확인하는 방법에 분량을 쓰세요.
- 주제에 맞는 순서 목록, 체크리스트, 비교 표 중 하나 이상을 넣으세요.
- 숫자, 법령, 가격, 버전, 날짜는 확실한 것만 쓰고, 불확실하면 단정하지 말고 확인하는 방법을 쓰세요.
- "2026년부터 의무화", "사망자 비중 증가"처럼 연도가 붙은 제도 변경이나 통계는 발표 기관과 시기를 함께 쓰고, 출처를 댈 수 없으면 쓰지 마세요.
- "다음 글에서 ~를 살펴보겠습니다"처럼 아직 없는 글을 예고하지 마세요.
- 형광펜·색 글씨 같은 강조는 글 전체에서 3곳 이하로만 쓰세요.
- 운영자 메모나 경험창고에 없는 개인 경험("제가 현장에서", "직접 써보니", "저희 현장")은 지어내지 마세요.
- 충격·논란 같은 낚시성 도입, 같은 말 반복, "알아보겠습니다/살펴보겠습니다" 같은 상투 표현으로 분량을 채우지 마세요.
- 본문은 공백 포함 1,800~3,000자, h2 소제목 3개 이상으로 쓰세요.
""".strip()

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


_IMAGE_PLACEHOLDER_RE = re.compile(r"\[\[IMAGE_\d+\]\]")


def review_text(html):
    """가치 검토에 보낼 본문. 소제목·목록·표 칸을 줄과 기호로 남긴다.

    plain_text는 글 전체를 한 줄로 붙여, 표 칸이 뒤섞이고 저장 때 사진으로 바뀌는 [[IMAGE_1]]이
    그대로 남았다. 2026-12-08 운영에서 검토 모델이 이를 보고 "표 서식이 깨졌다", "이미지 자리 표시가
    보인다"며 점수를 깎았다.
    """
    text = _IMAGE_PLACEHOLDER_RE.sub("", str(html or ""))
    text = re.sub(r"(?i)<h[23][^>]*>", "\n## ", text)
    text = re.sub(r"(?i)<li[^>]*>", "\n- ", text)
    text = re.sub(r"(?i)<tr[^>]*>", "\n| ", text)
    text = re.sub(r"(?i)</t[dh]>", " | ", text)
    text = re.sub(r"(?i)<(p|br|div|table|ul|ol)[^>]*>", "\n", text)
    text = html_lib.unescape(strip_tags(text)).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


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


def recent_posts_for_comparison(exclude_pk=None):
    from .models import Post

    posts = Post.objects.order_by("-created_at")
    if exclude_pk is not None:
        posts = posts.exclude(pk=exclude_pk)
    return list(posts.values_list("title", "content")[:COMPARE_RECENT_POSTS])


# ---------------------------------------------------------------------------
# 가치 검토 (Gemini)

# 테스트 명령에서는 실제 Gemini를 부르지 않는다(맥북 .env에는 키가 있다).
RUNNING_TESTS = len(sys.argv) > 1 and sys.argv[1] == "test"
VALUE_REVIEW_ENABLED = not RUNNING_TESTS
REVIEW_MODEL = os.getenv("GEMINI_REVIEW_MODEL", "").strip() or "gemini-2.5-flash"
VALUE_PASS_SCORE = 7
REVIEW_TIMEOUT_SECONDS = 60
# Gemini 2.5는 생각(thinking)에 쓰는 토큰도 출력 한도에 들어가서, 한도가 작으면 JSON이 잘린다.
REVIEW_MAX_OUTPUT_TOKENS = 8192
# 일시적인 오류(과부하, 시간 초과 등)는 한 번 더 시도한다.
REVIEW_ATTEMPTS = 2
REVIEW_RETRY_SECONDS = 0 if RUNNING_TESTS else 5
# 가치 검토가 기술적인 이유로 안 됐을 때의 메모 머리말. 글이 나빠서 떨어진 것과 구분한다.
REVIEW_ERROR_PREFIX = "가치 검토를 하지 못했습니다"

logger = logging.getLogger(__name__)
REVIEW_TEXT_LIMIT = 12000


def build_value_review_prompt(title, content, keyword="", reason=""):
    text = review_text(content)[:REVIEW_TEXT_LIMIT]
    return f"""
너는 구글 애드센스 승인 심사 관점으로 블로그 글을 검토하는 편집자다.
이 글을 사이트에 공개해도 되는지 엄격하게 판단한다.
본문은 HTML에서 글자만 옮긴 것이다. ##은 소제목, -는 목록, |는 표의 칸이다. 사진은 저장할 때
따로 들어가므로 서식과 사진은 평가하지 않는다.

사이트: ABCHICKEND — 건설 실무, BIM, IT 자동화 블로그
주제 키워드: {keyword or title}
추천 이유: {reason or "없음"}
제목: {title}

본문:
{text}

평가 항목:
1. practical(0~4): 독자가 이 글만 보고 바로 따라 하거나 판단할 수 있는 구체적 절차·기준·예시·수치가 있는가. 정의와 일반론뿐이면 0~1.
2. original(0~3): 뉴스 기사 요약이나 어디에나 있는 일반론을 다시 엮은 글이 아니라, 이 주제를 실무 관점으로 정리한 고유한 내용이 있는가.
3. accuracy(0~3): 출처 없이 단정한 연도·제도·통계·가격, 과장, 확인되지 않은 주장이 없는가. 하나라도 있으면 1 이하.

critical(하나라도 있으면 공개 불가): 사실로 보기 어려운 단정, 지어낸 개인 경험, 낚시성 제목, 인명 사고·정치·투자 권유·의료 같은 민감 주제, 제목과 다른 내용.

JSON만 반환한다:
{{"practical": 0, "original": 0, "accuracy": 0, "critical": ["치명 문제"], "problems": ["고쳐야 할 점을 구체적으로, 최대 5개"]}}
""".strip()


def _parse_value_review(raw_text):
    text = str(raw_text or "").strip()
    match = re.search(r"\{.*\}", text, flags=re.S)
    try:
        data = json.loads(match.group(0) if match else text)
    except ValueError:
        raise ValueError(f"검토 응답을 JSON으로 읽지 못했습니다: {text[:120]!r}") from None
    if not isinstance(data, dict):
        raise ValueError(f"검토 응답이 JSON 객체가 아닙니다: {text[:120]!r}")

    def score(name, top):
        try:
            return max(0, min(top, int(data.get(name, 0))))
        except (TypeError, ValueError):
            return 0

    def texts(name):
        values = data.get(name) or []
        if isinstance(values, str):
            values = [values]
        return [str(value).strip() for value in values if str(value).strip()][:5]

    total = score("practical", 4) + score("original", 3) + score("accuracy", 3)
    critical = texts("critical")
    return {
        "score": total,
        "passed": total >= VALUE_PASS_SCORE and not critical,
        "critical": critical,
        "problems": texts("problems"),
    }


def review_post_value(title, content, keyword="", reason=""):
    """Gemini 가치 검토. {"score", "passed", "critical", "problems"}를 돌려준다."""
    from google.genai import types

    from .ai_writer import get_gemini_client

    client = get_gemini_client()
    response = client.models.generate_content(
        model=REVIEW_MODEL,
        contents=build_value_review_prompt(title, content, keyword, reason),
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.0,
            max_output_tokens=REVIEW_MAX_OUTPUT_TOKENS,
            http_options=types.HttpOptions(timeout=REVIEW_TIMEOUT_SECONDS * 1000),
        ),
    )
    text = getattr(response, "text", "") or ""
    if not text.strip():
        reasons = [
            str(getattr(candidate, "finish_reason", "") or "")
            for candidate in getattr(response, "candidates", None) or []
        ]
        raise ValueError("검토 응답이 비어 있습니다(finish_reason=" + (", ".join(reasons) or "없음") + ")")
    return _parse_value_review(text)


def experience_vault_has_text():
    try:
        from .models import ExperienceVault

        vault = ExperienceVault.objects.filter(pk=1, is_active=True).first()
        return bool(vault and vault.content.strip())
    except Exception:
        return False


def review_post(
    title, content, keyword="", reason="", exclude_pk=None, allow_first_person=None, existing_posts=None,
):
    """기계 검사와 가치 검토를 차례로 한다. (통과 여부, 결과 메모)를 돌려준다.

    existing_posts를 주지 않으면 최근 글(exclude_pk 글 제외)과 중복을 비교한다.
    """
    if allow_first_person is None:
        allow_first_person = experience_vault_has_text()
    if existing_posts is None:
        existing_posts = recent_posts_for_comparison(exclude_pk)

    problems = check_auto_post(
        title,
        content,
        existing_posts=existing_posts,
        allow_first_person=allow_first_person,
    )
    if problems:
        return False, "품질 검사 미달: " + " / ".join(problems)

    if not VALUE_REVIEW_ENABLED:
        return True, "품질 검사 통과(가치 검토는 하지 않음)"

    review = None
    last_error = None
    for attempt in range(1, REVIEW_ATTEMPTS + 1):
        try:
            review = review_post_value(title, content, keyword, reason)
            break
        except Exception as error:
            last_error = error
            logger.warning("value review attempt %s/%s failed: %r", attempt, REVIEW_ATTEMPTS, error)
            if attempt < REVIEW_ATTEMPTS and REVIEW_RETRY_SECONDS:
                time.sleep(REVIEW_RETRY_SECONDS)
    if review is None:
        detail = re.sub(r"\s+", " ", str(last_error)).strip()[:200]
        return False, (
            f"{REVIEW_ERROR_PREFIX}({type(last_error).__name__}: {detail}). "
            "잠시 뒤 공개하기를 누르면 다시 검토합니다."
        )

    note = f"가치 검토 {review['score']}/10"
    if review["passed"]:
        if review["problems"]:
            note += " 통과 · 보완하면 좋은 점: " + " / ".join(review["problems"])
        else:
            note += " 통과"
        return True, note
    return False, note + " 미달: " + " / ".join(review["critical"] + review["problems"])


def ensure_auto_post_quality(ai_data, allow_first_person=False, keyword="", reason=""):
    """자동글을 검토해 (통과 여부, 결과 메모)를 돌려준다.

    - 기준에 못 미치면 저장하지 않도록 ValueError를 낸다.
    - 가치 검토가 오류로 안 됐으면 (False, 메모)를 돌려준다. 글이 나빠서가 아니므로 초안은
      저장하고, 공개하기를 누를 때 다시 검토한다.
    """
    passed, note = review_post(
        ai_data.get("title", ""),
        ai_data.get("content", ""),
        keyword=keyword,
        reason=reason,
        allow_first_person=allow_first_person,
    )
    if passed:
        return True, note
    if note.startswith(REVIEW_ERROR_PREFIX):
        return False, note
    raise ValueError("품질 기준 미달로 저장하지 않았습니다: " + note)


def review_saved_post(post):
    """저장된 글을 지금 내용으로 다시 검토하고 결과를 글에 적는다."""
    from .models import Post

    passed, note = review_post(post.title, post.content, keyword=post.title, exclude_pk=post.pk)
    Post.objects.filter(pk=post.pk).update(ai_review_passed=passed, ai_review_note=note)
    post.ai_review_passed = passed
    post.ai_review_note = note
    return passed, note
