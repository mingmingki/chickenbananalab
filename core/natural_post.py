"""자동 글이 기계가 쓴 티가 나지 않게 겉모습을 다듬는다.

글 내용·출처·검수는 그대로 두고, 밖에서 보이는 자동화 흔적만 고친다.
1) 본문 HTML class 이름의 ai/human 표시 → 평범한 이름(post-figure 등)
2) 그림 설명의 'AI 생성 … 이미지' → '참고 그림' 등. 실제 사진이 아니라는 뜻은 남긴다.
3) 날짜+16진수 같은 기계식 글 주소 → 제목 주소. 옛 주소는 새 주소로 301 이동.
4) 자동 공개는 저장 즉시 하지 않고, 사람이 글을 올리는 시간(08~23시)에
   간격을 두고 하루 몇 편만 예약한다. 분·초도 매번 다르다.
"""
import random
import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

KST = ZoneInfo("Asia/Seoul")

# ---------------------------------------------------------------- 1) class 이름
CLASS_MAP = {
    "ai-inline-image-block": "post-figure",
    "ai-inline-image-caption": "post-figure-caption",
    "cbl-ai-emphasis-box": "post-callout",
    "cbl-ai-point": "post-point",
    "cbl-ai-highlight": "post-mark",
    "cbl-ai-human-style": "post-body",
}
CLASS_PREFIX_MAP = (("cbl-human-theme-", "post-theme-"), ("cbl-ai-point-", "cbl-point-"))

# 새 이름과 옛 이름을 모두 알아보는 곳(네이버 복사, 강조 박스 정리 등)에서 쓴다.
FIGURE = ("post-figure", "ai-inline-image-block")
FIGURE_CAPTION = ("post-figure-caption", "ai-inline-image-caption")
CALLOUT = ("post-callout", "cbl-ai-emphasis-box")
POINT = ("post-point", "cbl-ai-point")
MARK = ("post-mark", "cbl-ai-highlight")
BODY = ("post-body", "cbl-ai-human-style")

_TAG = re.compile(r"<[a-zA-Z][^<>]*>")
_CLASS_ATTR = re.compile(r"""((?<![\w-])class\s*=\s*)(["'])(.*?)\2""", re.S)
_ALT_ATTR = re.compile(r"""((?<![\w-])alt\s*=\s*)(["'])(.*?)\2""", re.S)
# 그림 설명 요소만 정확히 고른다(바깥 문단을 통째로 잡아 안쪽을 건너뛰지 않게).
_CAPTION_ELEMENTS = (
    re.compile(r"(?is)(<figcaption\b[^>]*>)(.*?)(</figcaption>)"),
    re.compile(r"""(?is)(<(?:p|span|div)\b[^>]*?(?<![\w-])class\s*=\s*["'][^"']*caption[^"']*["'][^>]*>)(.*?)(</(?:p|span|div)>)"""),
    re.compile(r"(?is)(<small\b[^>]*>)(\s*대표\s*이미지.*?)(</small>)"),
)


def neutral_class(name):
    if name in CLASS_MAP:
        return CLASS_MAP[name]
    for old, new in CLASS_PREFIX_MAP:
        if name.startswith(old):
            return new + name[len(old):]
    return name


def _neutral_class_value(value):
    seen, out = set(), []
    for token in value.split():
        token = neutral_class(token)
        if token not in seen:
            seen.add(token)
            out.append(token)
    return " ".join(out)


# ---------------------------------------------------------------- 2) 그림 설명
CAPTION_RULES = (
    (re.compile(r"AI\s*(?:로|가)?\s*생성(?:한|된)?\s*설명용\s*이미지"), "설명용 그림"),
    (re.compile(r"AI\s*생성\s*참고\s*이미지"), "참고 그림"),
    (re.compile(r"AI\s*생성\s*예시\s*이미지"), "예시 그림"),
    (re.compile(r"AI\s*생성\s*이미지"), "그림"),
)


def neutral_caption(text):
    for pattern, repl in CAPTION_RULES:
        text = pattern.sub(repl, text)
    return text


def neutral_markup(html):
    """본문 HTML에서 자동화 흔적(class 이름, 그림 설명 문구)만 바꾼다. 글 내용은 그대로."""
    html = str(html or "")
    if not html or not re.search(r"cbl-ai|cbl-human|ai-inline|AI", html):
        return html

    def fix_tag(match):
        tag = match.group(0)
        tag = _CLASS_ATTR.sub(lambda m: m.group(1) + m.group(2) + _neutral_class_value(m.group(3)) + m.group(2), tag)
        if tag[:4].lower() == "<img":
            tag = _ALT_ATTR.sub(lambda m: m.group(1) + m.group(2) + neutral_caption(m.group(3)) + m.group(2), tag)
        return tag

    html = _TAG.sub(fix_tag, html)
    for pattern in _CAPTION_ELEMENTS:
        html = pattern.sub(lambda m: m.group(1) + neutral_caption(m.group(2)) + m.group(3), html)
    return html


# ---------------------------------------------------------------- 3) 글 주소
_HEX_SEGMENT = re.compile(r"(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{10,}")


def looks_machine(slug):
    """bim-20261217-974c98dc14ca 처럼 16진수 덩어리가 들어간 주소인지."""
    return any(_HEX_SEGMENT.fullmatch(part) for part in str(slug or "").strip("/").split("-"))


# ---------------------------------------------------------------- 4) 공개 시간
WINDOW_START, WINDOW_END = time(8, 0), time(23, 0)   # 한국 시간
FIRST_DELAY_MIN = (12, 55)      # 저장 직후 바로 공개하지 않는다
GAP_MIN = (130, 230)            # 자동 공개 사이 간격
MORNING_SPREAD_MIN = (0, 95)    # 아침 첫 글도 08:00 정각이 아니게
DAILY_MAX = 5

SOURCE_LABELS = {"business_content": "AI 사업센터 뉴스 분석", "hourly_writer": "시간별 자동글"}


def _rng(rng):
    return rng or random.SystemRandom()


def in_window(moment):
    local = timezone.localtime(moment, KST).time()
    return WINDOW_START <= local < WINDOW_END


def _day_start(day, rng):
    start = datetime.combine(day, WINDOW_START, tzinfo=KST)
    return start + timedelta(minutes=rng.randint(*MORNING_SPREAD_MIN))


def plan_time(now, taken, rng=None):
    """다음 자연스러운 공개 시각. taken = 이미 잡힌(또는 공개된) 자동 공개 시각들."""
    rng = _rng(rng)
    taken = sorted(t for t in taken if t)
    start = now + timedelta(minutes=rng.randint(*FIRST_DELAY_MIN))
    if taken:
        start = max(start, taken[-1] + timedelta(minutes=rng.randint(*GAP_MIN)))
    for _ in range(60):
        local = timezone.localtime(start, KST)
        if local.time() < WINDOW_START:
            start = max(start, _day_start(local.date(), rng))
            continue
        if local.time() >= WINDOW_END:
            start = _day_start(local.date() + timedelta(days=1), rng)
            continue
        same_day = sum(1 for t in taken if timezone.localtime(t, KST).date() == local.date())
        if same_day >= DAILY_MAX:
            start = _day_start(local.date() + timedelta(days=1), rng)
            continue
        break
    return (start + timedelta(seconds=rng.randint(0, 59))).replace(microsecond=0)


def _taken(exclude_post_id=None, now=None):
    from .natural_post_models import PostPublishPlan

    since = (now or timezone.now()) - timedelta(days=2)
    plans = PostPublishPlan.objects.filter(state__in=("waiting", "published"))
    if exclude_post_id:
        plans = plans.exclude(post_id=exclude_post_id)
    out = []
    for state, due, published in plans.values_list("state", "due_at", "published_at"):
        moment = published if state == "published" and published else due
        if moment and moment >= since:
            out.append(moment)
    return out


def schedule(post, source, *, now=None, rng=None):
    """검수를 통과한 자동 글을 바로 공개하지 않고, 자연스러운 시간에 공개 예약한다."""
    from .natural_post_models import PostPublishPlan

    if not post.pk or post.is_published or post.ai_review_passed is False:
        return None
    now = now or timezone.now()
    with transaction.atomic():
        plan = PostPublishPlan.objects.select_for_update().filter(post_id=post.pk).first()
        if plan and plan.state == "waiting":
            return plan
        due = plan_time(now, _taken(post.pk, now), rng)
        plan, _ = PostPublishPlan.objects.update_or_create(
            post_id=post.pk,
            defaults={"due_at": due, "source": str(source or "")[:40], "state": "waiting",
                      "published_at": None, "note": ""},
        )
    return plan


def _source_allowed(source, policy_cache):
    """예약을 만든 곳의 '자동 공개' 스위치가 지금도 켜져 있는지."""
    if source == "hourly_writer":
        from .models import AIAutoWriterSetting

        return bool(getattr(AIAutoWriterSetting.load(), "publish_immediately", False))
    return bool(policy_cache.auto_publish)


def release_due(*, now=None, rng=None):
    """예약 시간이 된 글을 한 번에 한 편만 공개한다. 공개한 편수(0/1)를 돌려준다.

    운영자가 읽고 확인한 글만 공개한다(core.owner_check). 확인 전인 글은 예약된 채로 기다린다.
    전체 긴급 중지 중이거나, 밤 시간이거나, 해당 자동 공개 스위치가 꺼져 있으면 기다린다.
    밀려 있던 다른 예약은 한꺼번에 나가지 않게 다시 간격을 두고 잡는다.
    """
    from . import owner_check
    from .business_flow_models import BusinessPolicy
    from .natural_post_models import PostPublishPlan

    now = now or timezone.now()
    policy = BusinessPolicy.current()
    if policy.halted or not in_window(now):
        return 0
    released = 0
    overdue = list(PostPublishPlan.objects.filter(state="waiting", due_at__lte=now).filter(
        # 확인 전인 글이 많이 밀려 있어도 확인한 글이 뒤에서 막히지 않게 여기서 거른다.
        Q(post__owner_checked_at__isnull=False) | Q(post__is_published=True) | Q(post__ai_review_passed=False)
    ).select_related("post")[:30])
    for plan in overdue:
        post = plan.post
        if released:
            # 한 편 공개했으면 나머지 밀린 예약은 다시 간격을 둔다.
            plan.due_at = plan_time(now, _taken(post.pk, now), rng)
            plan.save(update_fields=["due_at", "updated_at"])
            continue
        if post.is_published:
            PostPublishPlan.objects.filter(pk=plan.pk, state="waiting").update(
                state="published", published_at=now, note="이미 공개됨", updated_at=now)
            continue
        if post.ai_review_passed is False:
            PostPublishPlan.objects.filter(pk=plan.pk, state="waiting").update(
                state="cancelled", note="검수 미통과", updated_at=now)
            continue
        if not owner_check.is_checked(post):
            # 확인한 뒤 본문이 바뀌었다. 다시 "확인 필요" 목록에 올린다.
            owner_check.clear(post)
            continue
        if not _source_allowed(plan.source, policy):
            continue
        with transaction.atomic():
            if not PostPublishPlan.objects.filter(pk=plan.pk, state="waiting").update(
                    state="published", published_at=now, note="자동 공개", updated_at=now):
                continue
            post.is_published = True
            post.save(update_fields=["is_published", "updated_at"])
            # 화면의 등록일·검색엔진 발행일이 초안 만든 시각이 아니라 실제 공개 시각이 되게 한다.
            type(post).objects.filter(pk=post.pk).update(created_at=now, updated_at=now)
        released += 1
    return released


def waiting_summary(limit=8):
    """운영 화면용: 공개를 기다리는 자동 글."""
    from .natural_post_models import PostPublishPlan

    rows = []
    for plan in PostPublishPlan.objects.filter(state="waiting").select_related("post")[:limit]:
        rows.append({
            "post_id": plan.post_id, "title": plan.post.title, "due_at": plan.due_at,
            "source": SOURCE_LABELS.get(plan.source, plan.source),
            "checked": plan.post.owner_checked,
        })
    return rows
