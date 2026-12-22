"""앱 단계 → 할 일·글 초안 → 공개 → 채널별 홍보 → 클릭 → 다음 할 일.

외부에 올리거나 제출하지 않는다. 글은 비공개 초안, 홍보는 복사해 쓸 문구까지만 만든다.
"""
import hashlib
import html
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from urllib.parse import quote, unquote, urlencode, urlsplit

from django.db import transaction
from django.db.models import Count, F, Max, Q, Sum
from django.urls import reverse
from django.utils import timezone

from .business_company import item, month_start
from .business_company_models import BusinessBudget, BusinessWorkItem
from .business_editorial import RESERVE_KRW, blog_rows, upsert_task
from .business_editorial_models import BusinessEditorialRequest
from .business_flow_models import (
    CHANNELS, KINDS, SITES, STAGES, BusinessPolicy, BusinessProject, BusinessPromotion, BusinessPromotionDay,
)
from .models import BusinessJob, Post

MAIN_ORIGIN = "https://www.abchickend.com"
BLOG_ORIGIN = "https://abchickendblog.com"
LINK_HOSTS = {"www.abchickend.com", "abchickendblog.com", "www.abchickendblog.com"}
STAGE_LABELS = dict(STAGES)
MIN_FACTS = 3
DEV_QUIET_DAYS = 7
NEXT_POST_DAYS = 21
REPROMOTE_DAYS = 14

# 단계마다 생기는 할 일: (이름표, 담당, 제목, 설명)
PLAYBOOK = {
    "idea": [
        ("facts", "agent_content", "무엇을 하는 앱인지 적기", "앱 화면에 한 줄 소개와 기능을 3줄 이상 적습니다."),
        ("brief", "agent_app", "개발 지시서로 개발 시작", "앱 화면의 개발 지시서를 복사해 Claude나 GPT에 붙여 넣습니다."),
    ],
    "build": [
        ("facts", "agent_content", "무엇을 하는 앱인지 적기", "앱 화면에 한 줄 소개와 기능을 3줄 이상 적습니다."),
        ("core", "agent_app", "핵심 기능 완성", "처음부터 끝까지 한 번 써 볼 수 있는 상태."),
    ],
    "qa": [
        ("device", "agent_quality", "실제 기기에서 확인", "주요 화면, 결제, 첫 실행을 iPhone과 iPad에서 직접 눌러 봅니다."),
        ("privacy", "agent_quality", "개인정보처리방침 준비", "앱이 쓰는 데이터와 방침 내용이 같은지 확인합니다."),
    ],
    "store": [
        ("listing", "agent_app", "스토어 이름·설명·키워드 정하기", "앱에 없는 기능은 적지 않습니다."),
        ("shots", "agent_app", "스토어 화면 이미지 만들기", "실제 앱 화면으로 만듭니다."),
        ("submit", "agent_app", "심사 제출", "제출은 App Store Connect에서 직접 합니다."),
    ],
    "released": [("link", "agent_app", "스토어 주소 넣기", "앱 화면에 주소를 넣으면 글과 홍보에 함께 쓰입니다.")],
    "growth": [("link", "agent_app", "스토어 주소 넣기", "앱 화면에 주소를 넣으면 글과 홍보에 함께 쓰입니다.")],
}
# 단계에 들어가면 자동으로 맡기는 글: (사이트, 목적)
STAGE_POSTS = {"store": [("main", "devlog")], "released": [("main", "intro"), ("blog", "intro")]}
GROWTH_CYCLE = [("blog", "howto"), ("main", "faq"), ("main", "howto"), ("blog", "faq")]
CATEGORY = {"main": "program", "blog": "tech"}
TOPICS = {
    "devlog": "{name} 개발 이야기", "intro": "{name} 소개", "howto": "{name} 사용법",
    "faq": "{name} 자주 묻는 질문", "update": "{name} 새 소식",
}
DRAFT_TEXT = {
    "QUEUED": "초안을 맡겼습니다. 몇 분 뒤 비공개로 저장됩니다.",
    "ALREADY": "같은 글을 이미 맡겼습니다.",
    "FACTS_NEEDED": f"먼저 확인된 기능을 {MIN_FACTS}줄 이상 적어 주세요.",
    "NOT_RELEASED": "출시한 뒤에 쓸 수 있는 글입니다.",
    "BUDGET": "이번 달 AI 한도를 다 썼습니다.",
    "PAUSED": "AI 콘텐츠 담당이 멈춰 있습니다.",
    "STAGE_NEEDED": "먼저 단계를 골라 주세요.",
}


def clean_name(value):
    name = re.sub(r"\s+", " ", str(value or "")).strip()
    return re.sub(r"(?i)^abchickend\s+", "", name)[:120]


def flow_task_key(project, stage, code):
    # 같은 일(facts, link)이 여러 단계에 나와도 할 일은 하나만 만든다.
    return f"flow:{project.pk}:{code}" if code in ("facts", "link") else f"flow:{project.pk}:{stage}:{code}"


def sync_tasks(project):
    """지금 단계의 할 일을 만들고, 앱 정보로 확인되는 일은 스스로 닫는다."""
    created = 0
    for code, role, title, detail in PLAYBOOK.get(project.stage, []) if project.is_active else []:
        if (code == "facts" and facts_ready(project)) or (code == "link" and project.store_url):
            continue
        _, new = item(flow_task_key(project, project.stage, code), role, "flow", f"{project.name}: {title}",
                      detail, "queued", 2, payload={"project_id": project.pk})
        created += new
    done = [code for code, ok in (("facts", facts_ready(project)), ("link", bool(project.store_url))) if ok]
    if done:
        BusinessWorkItem.objects.filter(key__in=[flow_task_key(project, "", code) for code in done]).exclude(
            status="done").update(status="done", updated_at=timezone.now())
    return created


def facts_ready(project):
    return bool(project.summary.strip()) and len(project.fact_lines) >= MIN_FACTS


def set_stage(project, stage):
    if stage not in STAGE_LABELS or stage == "unset":
        raise ValueError("unknown stage")
    if project.stage == stage:
        return []
    project.stage = stage
    project.stage_changed_at = timezone.now()
    project.save(update_fields=["stage", "stage_changed_at", "updated_at"])
    sync_tasks(project)
    if not BusinessPolicy.current().auto_draft:
        return []
    return [queue_draft(project, site, purpose) for site, purpose in STAGE_POSTS.get(stage, [])]


def project_source(project, purpose):
    """AI가 쓸 수 있는 사실 전부. 여기 없는 내용은 글에 쓰지 못한다."""
    released = project.stage in ("released", "growth")
    lines = [
        f"앱 이름: {project.name}", "만든 곳: ABCHICKEND (운영자가 직접 만든 앱)",
        f"종류: {project.get_kind_display()}", f"한 줄 소개: {project.summary}",
        "지금 상태: " + ("출시함" if released else "아직 출시 전이며 받을 수 없음"),
    ]
    if project.audience:
        lines.append(f"대상: {project.audience}")
    if project.price and released:
        lines.append(f"가격: {project.price}")
    version = str(project.dev.get("version") or "")
    if version and purpose == "update":
        lines.append(f"버전: {version}")
    lines.append("확인된 기능:")
    lines += [f"- {fact}" for fact in project.fact_lines]
    return "\n".join(lines)


def budget_left():
    from .business_company import HARD_CAP_KRW
    budget = BusinessBudget.objects.filter(month=month_start()).first()
    if budget:
        return max(0, min(budget.cap_krw, HARD_CAP_KRW) - budget.reserved_krw)
    return min(BusinessPolicy.current().monthly_cap_krw, HARD_CAP_KRW)


def queue_draft(project, site, purpose, *, now=None, user=None):
    now = now or timezone.now()
    if site not in CATEGORY or purpose not in TOPICS:
        raise ValueError("unknown draft")
    if project.stage == "unset":
        return "STAGE_NEEDED"
    if not facts_ready(project):
        return "FACTS_NEEDED"
    if purpose != "devlog" and project.stage not in ("released", "growth"):
        return "NOT_RELEASED"
    if not BusinessJob.objects.filter(key="agent_content", state="active").exists():
        return "PAUSED"
    if budget_left() < RESERVE_KRW:
        return "BUDGET"
    previous = BusinessEditorialRequest.objects.filter(project=project, target=site, purpose=purpose)
    if previous.filter(state__in=("queued", "running")).exists():
        return "ALREADY"
    # 실패한 글은 다시 맡길 수 있다. 성공한 소개 글은 사이트마다 한 번만.
    saved = previous.filter(state="saved")
    if saved.exists() and (purpose in ("intro", "devlog") or saved.filter(created_at__gte=now - timedelta(days=NEXT_POST_DAYS)).exists()):
        return "ALREADY"
    request_id = uuid.uuid5(uuid.NAMESPACE_URL, f"abchickend-flow:{project.pk}:{site}:{purpose}:{previous.count()}")
    with transaction.atomic():
        request, created = BusinessEditorialRequest.objects.get_or_create(request_id=request_id, defaults=dict(
            requester=user, project=project, purpose=purpose, target=site, mode="ai", category=CATEGORY[site],
            title=TOPICS[purpose].format(name=project.name)[:180], body=project_source(project, purpose)))
        if created:
            upsert_task(request, "queued", "agent_content", f"{project.name} · {request.get_purpose_display()} 초안 대기")
    return "QUEUED" if created else "ALREADY"


# ---------------------------------------------------------------------------
# 공개된 글 → 홍보

def published_post(site, post_id):
    """공개된 글이면 값을, 아니면 None을 돌려준다."""
    if site == "main":
        post = (Post.objects.filter(pk=post_id, is_published=True)
                .only("pk", "title", "slug", "summary", "tags", "views", "content", "created_at").first())
        if post is None:
            return None
        return dict(title=post.title, summary=post.summary, tags=post.tags, views=post.views or 0,
                    url=MAIN_ORIGIN + unquote(post.get_absolute_url()), content=post.content or "", created=post.created_at)
    rows = blog_rows("SELECT title,summary,tags,views,slug,content,created_at FROM core_post WHERE id=? AND is_published=1", (post_id,))
    if not rows:
        return None
    title, summary, tags, views, slug, *rest = rows[0]
    return dict(title=title, summary=summary or "", tags=tags or "", views=views or 0, url=f"{BLOG_ORIGIN}/post/{post_id}/{slug or 'post'}/",
                content=(rest[0] if rest else "") or "", created=read_blog_time(rest[1]) if len(rest) > 1 else None)


def read_blog_time(value):
    """블로그 DB(SQLite)의 created_at 글자를 시간으로. 못 읽으면 None."""
    try:
        moment = datetime.fromisoformat(str(value).replace(" ", "T")[:26])
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else timezone.make_aware(moment, dt_timezone.utc)


def public_post_ids(site, limit=400):
    """홍보할 공개 글 번호(최근 글부터). 검수에서 떨어진 채 공개된 글은 뺀다."""
    if site == "main":
        return list(Post.objects.filter(is_published=True).exclude(ai_review_passed=False)
                    .order_by("-created_at").values_list("pk", flat=True)[:limit])
    return [row[0] for row in blog_rows("SELECT id FROM core_post WHERE is_published=1 ORDER BY created_at DESC LIMIT ?", (limit,))]


def _headings(content, limit=4):
    """본문 h2 소제목(글의 차례). 홍보 문구에 "이 글에서 다루는 것"으로 쓴다."""
    found = []
    for raw in re.findall(r"<h2[^>]*>(.*?)</h2>", content or "", flags=re.I | re.S):
        text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw))).strip(" :·-")
        if 2 <= len(text) <= 60 and text not in found:
            found.append(text)
    return found[:limit]


def _cut(text, limit):
    text = text.strip()
    if len(text) <= limit:
        return text
    cut = text[:limit - 1]
    return (cut[:cut.rfind("\n")] if "\n" in cut[limit // 2:] else cut.rstrip()) + "…"


# business_writer.PROMO_LIMITS와 같은 길이
PROMO_LIMITS = {"naver": 700, "threads": 450, "instagram": 600, "kakao": 180, "shorts": 700}


def promo_text(channel, post):
    """AI 문구가 없는 글(직접 쓴 글, 예전 글)에 쓰는 기본 문구. AI를 부르지 않고 글의 요약·소제목·태그로 만든다.

    2026-12-22: 제목+요약만 있던 문구에 글의 차례(소제목)를 넣어, 무엇을 얻어 가는 글인지 보이게 했다.
    """
    title, summary = post["title"].strip(), re.sub(r"\s+", " ", post["summary"] or "").strip()
    heads = _headings(post.get("content", ""))
    if not heads:
        return old_promo_text(channel, post)
    tags_list = ["#" + re.sub(r"\s+", "", tag) for tag in (post["tags"] or "").split(",") if tag.strip()]
    tags = " ".join(tags_list)
    first = re.split(r"(?<=[.!?요다])\s", summary)[0] if summary else title
    text = {
        "naver": f"{title}\n\n{summary}\n\n이 글에서 정리한 것\n" + "\n".join(f"· {head}" for head in heads) + (f"\n\n{tags}" if tags else ""),
        "threads": f"{title}\n\n{first}\n\n" + "\n".join(f"👉 {head}" for head in heads[:2]),
        "instagram": f"{title}\n\n{summary[:200]}\n\n" + "\n".join(f"✔️ {head}" for head in heads[:3])
                     + "\n\n자세한 내용은 프로필 링크에서 볼 수 있어요." + (f"\n\n{' '.join(tags_list[:8])}" if tags_list else ""),
        "kakao": f"{title}\n{first}",
        "shorts": "\n".join([f"장면 1 / 제목 글자 / {title}"]
                            + [f"장면 {number} / {head} / {head}에 대해 한 문장으로" for number, head in enumerate(heads[:3], start=2)]
                            + [f"장면 {len(heads[:3]) + 2} / 사이트 주소 / 자세한 내용은 글에 있어요."]),
    }[channel]
    return _cut(text, PROMO_LIMITS[channel])


def old_promo_text(channel, post):
    """2026-12-22 전의 기본 문구(제목+요약). 소제목이 없는 글에 쓰고, 예전 문구를 새 문구로 바꿀 때 비교한다."""
    title, summary = post["title"].strip(), re.sub(r"\s+", " ", post["summary"] or "").strip()
    tags = " ".join("#" + re.sub(r"\s+", "", tag) for tag in (post["tags"] or "").split(",") if tag.strip())
    first = re.split(r"(?<=[.!?])\s", summary)[0]
    return {
        "naver": f"{title}\n\n{summary}\n\n{tags}",
        "threads": f"{title}\n\n{first}",
        "instagram": f"{title}\n\n{summary[:300]}\n\n{tags}",
        "kakao": f"{title}\n{first}",
        "shorts": f"장면 1 / 제목 글자 / {title}\n장면 2 / 글의 핵심 화면 / {first}\n장면 3 / 사이트 주소 / 자세한 내용은 글에 있어요.",
    }[channel].strip()


def new_code():
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


def create_promotions(site, post_id, post, project=None, promo=None):
    created = 0
    for channel, _label in CHANNELS:
        if BusinessPromotion.objects.filter(site=site, post_id=post_id, channel=channel).exists():
            continue
        _, new = BusinessPromotion.objects.get_or_create(site=site, post_id=post_id, channel=channel, defaults=dict(
            project=project, post_title=post["title"][:200], target_url=post["url"], code=new_code(),
            body=(promo or {}).get(channel) or promo_text(channel, post)))
        created += new
    return created


# ---------------------------------------------------------------------------
# 2026-12-22 홍보 고도화: 두 사이트의 모든 공개 글 · 숨긴 글 정리 · 예전 문구 바꾸기 · 오늘 올릴 3개

def cover_public_posts(limit=40):
    """두 사이트의 공개 글 가운데 홍보 문구가 없는 글에 문구를 만든다. 한 번에 limit개 글까지."""
    covered = 0
    for site in ("main", "blog"):
        have = set(BusinessPromotion.objects.filter(site=site).values_list("post_id", flat=True))
        for post_id in public_post_ids(site):
            if covered >= limit:
                return covered
            if post_id in have:
                continue
            post = published_post(site, post_id)
            if post and create_promotions(site, post_id, post):
                covered += 1
    return covered


def retire_hidden_posts():
    """숨긴(비공개로 돌린) 글의 올리기 전 문구는 '안 올림'으로 옮긴다. 숨긴 글을 홍보하지 않게."""
    retired = 0
    groups = BusinessPromotion.objects.filter(state="draft").order_by().values_list("site", "post_id").distinct()
    for site, post_id in groups:
        if published_post(site, post_id) is None:
            retired += BusinessPromotion.objects.filter(site=site, post_id=post_id, state="draft").update(
                state="skipped", updated_at=timezone.now())
    return retired


def refresh_old_texts(limit=300):
    """예전 기본 문구(제목+요약) 그대로인 올리기 전 문구를 소제목이 들어간 새 문구로 바꾼다. 고친 문구는 두다."""
    changed = 0
    cache = {}
    for promotion in BusinessPromotion.objects.filter(state="draft").order_by("-pk")[:limit]:
        key = (promotion.site, promotion.post_id)
        if key not in cache:
            cache[key] = published_post(*key)
        post = cache[key]
        if not post or promotion.body.strip() != old_promo_text(promotion.channel, post):
            continue
        body = promo_text(promotion.channel, post)
        if body != promotion.body:
            BusinessPromotion.objects.filter(pk=promotion.pk).update(body=body, updated_at=timezone.now())
            changed += 1
    return changed


def open_links(promotion):
    """'복사하고 열기' 버튼이 열 글쓰기 화면. 올리는 일은 사장님이 직접 한다."""
    text = f"{promotion.body}\n\n{short_url(promotion)}"
    if promotion.channel == "naver":
        return [("네이버 블로그 글쓰기", "https://blog.naver.com/GoBlogWrite.naver")]
    if promotion.channel == "threads":
        return [("스레드에 쓰기", "https://www.threads.net/intent/post?text=" + quote(text[:500])),
                ("X에 쓰기", "https://twitter.com/intent/tweet?text=" + quote(promotion.body[:200]) + "&url=" + quote(short_url(promotion)))]
    if promotion.channel == "shorts":
        return [("유튜브 스튜디오", "https://studio.youtube.com/")]
    return []


PICKS_PER_DAY = 3


def today_picks(now=None, count=PICKS_PER_DAY):
    """오늘 올릴 홍보 글 3개. 날마다 같은 날에는 같은 글이 나온다(새로고침해도 바뀌지 않게).

    점수: 검색으로 찾아온 사람(찾는 사람이 있는 글) > 최근 글 > 조회. 14일 안에 이미 올린 글은 뺀다.
    두 사이트가 모두 있으면 각 사이트에서 하나씩은 고른다.
    """
    from .visit_sources import search_visitors_by_post
    now = now or timezone.now()
    day = timezone.localdate(now)
    try:
        searched = search_visitors_by_post(30)
    except Exception:
        searched = {}
    # 2026-12-22 성장 엔진: 검색 유입이 늘어나는 글·꾸준히 찾는 글을 앞세우고, 채널은 성적 순서로.
    try:
        from .growth_loop import channel_scores, post_states
        states, blog_searched = post_states()
        channel_order = [row["key"] for row in channel_scores()]
    except Exception:
        states, blog_searched, channel_order = {}, {}, [key for key, _label in CHANNELS]
    # 2026-12-22 수익 엔진: 글 아래 도구·앱 상자 클릭이 나온 글(돈으로 이어지는 글)을 앞세운다.
    try:
        from .growth_loop import EARN_BOOST, EARN_CAP, EARN_MIN, post_clicks
        clicked = post_clicks()
    except Exception:
        clicked, EARN_BOOST, EARN_CAP, EARN_MIN = {}, 0, 0, 1
    recent = set(BusinessPromotion.objects.filter(state="posted", posted_at__gte=now - timedelta(days=REPROMOTE_DAYS))
                 .values_list("site", "post_id"))
    groups = (BusinessPromotion.objects.filter(state="draft").order_by().values("site", "post_id")
              .annotate(left=Count("pk")))
    scored = []
    for group in groups:
        key = (group["site"], group["post_id"])
        if key in recent:
            continue
        post = published_post(*key)
        if post is None:
            continue
        found = searched.get(group["post_id"], 0) if group["site"] == "main" else blog_searched.get(key, 0)
        state = states.get(key)
        age = (now - post["created"]).days if post.get("created") else 365
        fresh = max(0, 30 - age) / 3
        views = min(post.get("views") or 0, 2000) / 200
        tie = int(hashlib.sha256(f"{day}:{key}".encode()).hexdigest()[:6], 16) / 16 ** 6
        clicks = clicked.get(key, 0)
        boost = {"rising": 20, "steady": 4}.get(state, 0) + min(clicks, EARN_CAP) * EARN_BOOST
        if state == "rising":
            reason = f"검색 유입이 늘고 있는 글 · 30일 동안 {found}명"
        elif clicks >= EARN_MIN:
            reason = f"읽은 사람이 도구·앱을 30일 동안 {clicks}번 누른 글" + (f" · 검색 {found}명" if found else "")
        elif found:
            reason = f"검색으로 30일 동안 {found}명이 찾아온 글"
        elif age <= 14:
            reason = "최근 2주 안에 올린 새 글"
        elif post.get("views"):
            reason = f"조회 {post['views']:,}회 · 아직 홍보하지 않은 글"
        else:
            reason = "아직 홍보하지 않은 글"
        scored.append((found * 3 + boost + fresh + views + tie, key, post, group["left"], reason))
    scored.sort(key=lambda row: -row[0])
    chosen = []
    for site in ("main", "blog"):
        best = next((row for row in scored if row[1][0] == site), None)
        if best and len(chosen) < count:
            chosen.append(best)
    for row in scored:
        if len(chosen) >= count:
            break
        if row not in chosen:
            chosen.append(row)
    chosen.sort(key=lambda row: -row[0])
    picks = []
    for _score, (site, post_id), post, left, reason in chosen:
        rows = list(BusinessPromotion.objects.filter(site=site, post_id=post_id, state="draft"))
        rows.sort(key=lambda row: channel_order.index(row.channel) if row.channel in channel_order else 99)
        picks.append(dict(site=site, post_id=post_id, title=post["title"], url=post["url"], reason=reason, left=left,
                          site_label=dict(SITES).get(site, site),
                          rows=[dict(row=row, link=short_url(row), opens=open_links(row)) for row in rows]))
    return picks


def sync_published():
    """초안이 각 사이트에서 공개됐는지 보고, 공개됐으면 홍보 문구로 넘긴다."""
    count = 0
    waiting = BusinessEditorialRequest.objects.filter(state="saved", published_at__isnull=True, result_post_id__isnull=False)
    for request in waiting.select_related("project")[:60]:
        post = published_post(request.target, request.result_post_id)
        if post is None:
            continue
        create_promotions(request.target, request.result_post_id, post, request.project, request.promo)
        BusinessEditorialRequest.objects.filter(pk=request.pk).update(
            published_at=timezone.now(), result_url=post["url"], result_title=post["title"][:200])
        BusinessWorkItem.objects.filter(key="editorial:" + request.request_id.hex).update(
            status="done", detail="공개됨 · 홍보 문구를 만들었습니다", updated_at=timezone.now())
        count += 1
    return count


def short_url(promotion):
    return f"{MAIN_ORIGIN}/go/{promotion.code}/"


def destination(promotion):
    """저장된 주소가 우리 사이트일 때만 보낸다. 유입 경로를 알 수 있게 utm을 붙인다."""
    parts = urlsplit(promotion.target_url)
    if parts.scheme != "https" or parts.netloc not in LINK_HOSTS:
        return MAIN_ORIGIN + "/"
    query = urlencode({"utm_source": promotion.channel, "utm_medium": "social", "utm_campaign": f"p{promotion.post_id}"})
    return f"https://{parts.netloc}{parts.path}?{query}"


# 카카오톡·네이버 앱 안에서 연 사람은 세야 한다. middleware의 봇 목록은 그 둘을 봇으로 보므로 따로 둔다.
LINK_BOTS = re.compile(
    r"bot\b|bot/|crawl|spider|slurp|preview|facebookexternalhit|kakaotalk-scrap|yeti|daumoa|headless|curl|wget|python|monitor", re.I)


def count_click(promotion, user_agent, *, now=None):
    if not user_agent or LINK_BOTS.search(user_agent):
        return False
    now = now or timezone.now()
    day = timezone.localdate(now)
    with transaction.atomic():
        BusinessPromotion.objects.filter(pk=promotion.pk).update(clicks=F("clicks") + 1)
        # 2026-12-22 성장 엔진: 짧은 주소로 사람이 들어왔다면 어딘가에 올린 것이다. '올렸어요'를 안 눌러도 올림으로 둔다.
        BusinessPromotion.objects.filter(pk=promotion.pk, state__in=("draft", "skipped")).update(
            state="posted", posted_at=now, updated_at=now)
        row, _ = BusinessPromotionDay.objects.get_or_create(promotion=promotion, day=day)
        BusinessPromotionDay.objects.filter(pk=row.pk).update(clicks=F("clicks") + 1)
    return True


# ---------------------------------------------------------------------------
# 성과 → 다음 할 일

def published_posts(project):
    posts = []
    for request in project.requests.filter(published_at__isnull=False).order_by("-published_at"):
        post = published_post(request.target, request.result_post_id)
        if post:
            posts.append({**post, "request": request})
    return posts


def channel_clicks(queryset):
    rows = {row["channel"]: row for row in queryset.order_by().values("channel").annotate(
        total=Sum("clicks"), posted=Count("pk", filter=Q(state="posted")))}
    return [dict(key=key, label=label, clicks=(rows.get(key) or {}).get("total") or 0,
                 posted=(rows.get(key) or {}).get("posted") or 0) for key, label in CHANNELS]


def grow(now=None):
    """출시한 앱마다 다음 글을 하나씩만 이어 맡긴다. 최근 글이 있으면 쉬어 간다."""
    now = now or timezone.now()
    queued = 0
    if not BusinessPolicy.current().auto_draft:
        return queued
    for project in BusinessProject.objects.filter(is_active=True, stage="growth"):
        requests = project.requests.exclude(state__in=("failed", "blocked"))
        # 아직 공개하지 않은 초안이 있으면 더 쌓지 않는다.
        if requests.filter(published_at__isnull=True).exists():
            continue
        if requests.filter(created_at__gte=now - timedelta(days=NEXT_POST_DAYS)).exists():
            continue
        for site, purpose in [("main", "intro"), ("blog", "intro")] + GROWTH_CYCLE:
            if not requests.filter(target=site, purpose=purpose).exists():
                queued += queue_draft(project, site, purpose, now=now) == "QUEUED"
                break
    return queued


def app_agent():
    created = sum(sync_tasks(project) for project in BusinessProject.objects.filter(is_active=True))
    return {"work_created": created, "drafts_queued": grow()}


def read_time(value):
    # 서버 파이썬 3.10의 fromisoformat은 끝의 Z를 읽지 못한다.
    return datetime.fromisoformat(re.sub(r"Z$", "+00:00", str(value)))


def dev_quiet_days(project, now):
    try:
        last = read_time(project.dev.get("last_commit_at"))
        return (now - last).days if last.tzinfo else None
    except (TypeError, ValueError):
        return None


def edit_url(request):
    if request.target == "main":
        return reverse("post_update", args=[request.result_post_id])
    return f"{BLOG_ORIGIN}/dashboard/posts/{request.result_post_id}/edit/"


def today_actions(now=None, limit=7):
    """사장님이 오늘 할 일. 앞 단계가 막혀 있으면 뒤가 흐르지 않으므로 막힌 순서대로 보여 준다."""
    now = now or timezone.now()
    flow, promo = reverse("business_flow"), reverse("business_promotions")
    actions = []

    def add(group, title, url, button):
        actions.append(dict(group=group, title=title, url=url, button=button, external=url.startswith("http")))

    from .calc_models import BusinessLead
    leads = BusinessLead.objects.filter(state="new").count()
    if leads:
        add("문의", f"새 문의 {leads}건 답장하기", reverse("business_tools") + "#leads", "보기")
    left = budget_left()
    if left < RESERVE_KRW:
        add("예산", "이번 달 AI 한도를 다 써서 새 글을 쓰지 못합니다", flow + "#policy", "한도 보기")
    for request in BusinessEditorialRequest.objects.filter(
            state="saved", published_at__isnull=True, result_post_id__isnull=False).order_by("-finished_at")[:3]:
        add("글", f"초안 읽고 공개하기: {request.result_title or request.title}", edit_url(request), "열기")
    since = now - timedelta(days=REPROMOTE_DAYS)
    # 2026-12-22: 최근에 만든 문구 순서가 아니라, 오늘 올릴 홍보로 고른 글(검색 수요·새 글)을 보여 준다.
    for pick in today_picks(now)[:2]:
        add("홍보", f"오늘 올릴 홍보: {pick['title']} ({pick['left']}곳)", f"{promo}#today", "문구 복사")
    unset = BusinessProject.objects.filter(is_active=True, stage="unset").count()
    if unset:
        add("앱", f"앱 {unset}개의 지금 단계 고르기", flow + "#unset", "고르기")
    for project in BusinessProject.objects.filter(is_active=True).exclude(stage="unset").order_by("-stage_changed_at"):
        page = reverse("business_project", args=[project.pk])
        quiet = dev_quiet_days(project, now)
        if not facts_ready(project):
            add("앱", f"{project.name}: 소개와 기능 적기", page, "적기")
        elif project.stage in ("released", "growth") and not project.store_url:
            add("앱", f"{project.name}: 스토어 주소 넣기", page, "넣기")
        elif project.stage in ("build", "qa") and quiet is not None and quiet >= DEV_QUIET_DAYS:
            add("앱", f"{project.name}: 개발이 {quiet}일째 멈춤", page, "보기")
        elif project.stage == "released" and project.stage_changed_at and project.stage_changed_at < since:
            add("앱", f"{project.name}: 출시 뒤 {REPROMOTE_DAYS}일이 지나 성장 단계로 옮기기", page, "옮기기")
    for row in again(now)[:1]:
        add("홍보", f"반응이 좋았던 {row.get_channel_display()}에 한 번 더: {row.post_title}",
            f"{promo}?state=posted#{row.site}-{row.post_id}", "문구 복사")
    return actions[:limit]


def again(now):
    """올린 지 14일이 넘었고 클릭이 가장 많았던 홍보."""
    return list(BusinessPromotion.objects.filter(
        state="posted", clicks__gt=0, posted_at__lt=now - timedelta(days=REPROMOTE_DAYS)).order_by("-clicks")[:1])


def summary(now=None):
    now = now or timezone.now()
    week = timezone.localdate(now) - timedelta(days=6)
    requests = BusinessEditorialRequest.objects.aggregate(
        writing=Count("pk", filter=Q(state__in=("queued", "running"))),
        drafts=Count("pk", filter=Q(state="saved", published_at__isnull=True)),
        published=Count("pk", filter=Q(published_at__isnull=False)))
    promos = BusinessPromotion.objects.aggregate(
        waiting=Count("pk", filter=Q(state="draft")), posted=Count("pk", filter=Q(state="posted")))
    projects = BusinessProject.objects.filter(is_active=True)
    return dict(
        apps=projects.count(), released=projects.filter(stage__in=("released", "growth")).count(), **requests, **promos,
        clicks=BusinessPromotionDay.objects.filter(day__gte=week).aggregate(n=Sum("clicks"))["n"] or 0)


def brief(project, policy):
    """Claude나 GPT에 그대로 붙여 넣는 개발 지시서."""
    facts = "\n".join(f"- {fact}" for fact in project.fact_lines) or "- (아직 적지 않음)"
    open_tasks = BusinessWorkItem.objects.filter(payload__project_id=project.pk, kind="flow").exclude(status="done")
    prefix = project.name + ": "
    tasks = "\n".join(f"- {task.title.removeprefix(prefix)}" for task in open_tasks) or "- 없음"
    dev = project.dev or {}
    state = f"버전 {dev.get('version') or '?'} ({dev.get('build') or '?'}), 브랜치 {dev.get('branch') or '?'}" if dev else "아직 없음"
    return f"""ABCHICKEND {project.name} 작업 지시

지금 단계: {project.get_stage_display()}
종류: {project.get_kind_display()}
한 줄 소개: {project.summary or '(아직 적지 않음)'}
누구를 위한 앱: {project.audience or '(아직 적지 않음)'}
지금 코드: {state}

기능:
{facts}

남은 일:
{tasks}

공통 규칙:
{policy.app_rules.strip() or '- 없음'}

끝나면 알려 줄 것: 무엇이 달라졌는지, 실제 기기에서 확인한 것과 못 한 것, 글에 써도 되는 새 기능 목록."""


# ---------------------------------------------------------------------------
# 맥에서 보내는 개발 상황

DEV_FIELDS = {"name", "version", "build", "branch", "last_commit_at", "commits_7d", "uncommitted"}


def import_status(payload):
    """tools/app_status_export.py의 결과를 받는다. 커밋 내용이나 경로는 받지 않는다."""
    if not isinstance(payload, dict) or set(payload) != {"version", "observed_at", "apps"} or payload["version"] != 1:
        raise ValueError("format")
    observed = read_time(payload["observed_at"])
    now = timezone.now()
    if observed.tzinfo is None or not now - timedelta(days=2) <= observed <= now + timedelta(minutes=5):
        raise ValueError("time")
    apps = payload["apps"]
    if not isinstance(apps, list) or not 1 <= len(apps) <= 200:
        raise ValueError("apps")
    clean = []
    for app in apps:
        if not isinstance(app, dict) or set(app) != DEV_FIELDS:
            raise ValueError("app")
        name = clean_name(app["name"])
        texts = {key: str(app[key] or "")[:80] for key in ("version", "build", "branch", "last_commit_at")}
        if texts["last_commit_at"] and read_time(texts["last_commit_at"]).tzinfo is None:
            raise ValueError("commit time")
        counts = {key: app[key] for key in ("commits_7d", "uncommitted")}
        if not name or any(type(value) is not int or not 0 <= value <= 100000 for value in counts.values()):
            raise ValueError("app")
        clean.append((name, {**texts, **counts}))
    created = updated = 0
    with transaction.atomic():
        for name, dev in clean:
            project = BusinessProject.objects.filter(name__iexact=name).first()
            if project is None:
                project, created = BusinessProject(name=name), created + 1
            elif project.dev_synced_at and project.dev_synced_at > observed:
                continue
            else:
                updated += 1
            project.dev, project.dev_synced_at = dev, observed
            project.save()
    return created, updated


def set_policy(*, auto_draft, auto_publish, monthly_cap_krw, app_rules):
    """한도를 낮춰도 이미 예약한 금액 아래로는 내려가지 않는다(DB 제약)."""
    from .business_company import HARD_CAP_KRW
    monthly_cap_krw = min(monthly_cap_krw, HARD_CAP_KRW)
    with transaction.atomic():
        policy = BusinessPolicy.current()
        policy.auto_draft, policy.auto_publish = auto_draft, auto_publish
        policy.monthly_cap_krw, policy.app_rules = monthly_cap_krw, app_rules
        policy.save()
        budget = BusinessBudget.objects.filter(month=month_start()).first()
        if budget:
            budget.cap_krw = max(monthly_cap_krw, budget.reserved_krw)
            budget.save(update_fields=["cap_krw", "updated_at"])
    return policy


def board():
    projects = list(BusinessProject.objects.filter(is_active=True))
    return [dict(key=key, label=label, projects=[p for p in projects if p.stage == key]) for key, label in STAGES if key != "unset"]


KIND_CHOICES, STAGE_CHOICES = KINDS, [pair for pair in STAGES if pair[0] != "unset"]
