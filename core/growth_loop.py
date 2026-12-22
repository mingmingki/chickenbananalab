"""성장 엔진(2026-12-22 초고도화): 측정 → 판단 → 행동 → 알림을 매일 스스로 돈다.

1. 측정: 방문 기록에서 글마다 검색으로 들어온 사람을 이번 주·지난주로 나눠 센다. 홍보 링크 클릭, 공유 버튼도 함께 본다.
2. 판단: 글을 '뜨는 글'(검색 유입이 늘어남), '꾸준히 찾는 글', '새 글', '잠자는 글'(30일 동안 밖에서 온 사람 없음)로 나눈다.
   올린 홍보의 클릭으로 채널 성적을 배운다(기록이 적을 때는 기본값에 가깝게).
3. 행동(사이트 안에서만):
   - 본문 속 '함께 보면 좋은 글'과 글 아래 목록에서, 주제가 가까운 글 가운데 검색으로 찾는 글을 앞세운다(related_posts).
   - 오늘 올릴 홍보 3개를 고를 때 뜨는 글·꾸준히 찾는 글을 앞세우고, 채널은 성적 순서로 보여 준다(business_flow.today_picks).
   - 검색으로 찾는 글마다 '다음에 찾아볼 글감'을 하나씩 만들어 자동글 대기열 맨 앞에 넣는다(하루 2개, 대기 6개까지).
     자동글이 꺼져 있으면 쓰지 않고 기다린다. 글 규칙(post_rules)과 이미 쓴 글 중복 검사를 똑같이 거친다.
4. 알림: 아침에 사장님 텔레그램으로 어제까지의 흐름과 오늘 올릴 홍보 3개(복사할 문구와 링크)를 보낸다. 하루 한 번.

수익 엔진(2026-12-22 "수익성 확보해"): 글 아래 도구·앱 상자 클릭(본사이트 PostToolClick, 블로그 PostAppClick)을
글마다 30일 합으로 세어 '돈으로 이어지는 글'을 고른다. 이 글은 오늘 올릴 홍보와 후속 글감에서 앞선다.
전체 긴급 중지 중에는 측정만 2시간마다 계속한다(인터넷·AI·글쓰기·알림은 쉼).

외부 사이트에 글을 올리는 일은 하지 않는다. 홍보 직원(agent_distribution)이 켜져 있을 때만 돈다.
"""
import html
import json
import logging
import re
from collections import Counter, defaultdict
from datetime import timedelta
from urllib.parse import unquote

from django.core.cache import cache
from django.db.models import Count, Sum
from django.utils import timezone

logger = logging.getLogger(__name__)

FOLLOW_UP_PREFIX = "검색 유입 후속"
FOLLOW_UPS_PER_DAY = 2
FOLLOW_UP_WAITING_MAX = 6
FOLLOW_UP_AGAIN_DAYS = 21
TOPIC_AI_KRW = 30
RISING_MIN = 3          # 이번 주 검색 유입이 이만큼은 돼야 '뜨는 글'
RISING_RATIO = 1.5      # 지난주보다 이만큼 늘면 '뜨는 글'
STEADY_MIN = 5          # 30일 검색 유입이 이만큼이면 '꾸준히 찾는 글'
NEW_DAYS = 14
SLEEP_DAYS = 30
BRIEF_AFTER = (8, 30)   # 한국 시간 08:30이 지나면 그날 아침 알림을 보낸다(한 시간마다 도는 온라인 업무에서)
CHANNEL_PRIOR_POSTS = 3  # 채널 성적: 기록이 적으면 '올린 글당 1클릭'에 가깝게 본다
HUBS_CACHE = "growth:hubs:v1"
EARN_MIN = 2            # 30일 동안 도구·앱 클릭이 이만큼이면 '돈으로 이어지는 글'
EARN_BOOST = 2          # 오늘 올릴 홍보 점수: 클릭 하나당(최대 EARN_CAP 클릭까지)
EARN_CAP = 10
MEASURE_EVERY = timedelta(hours=2)
MEASURE_RETRY = timedelta(minutes=10)
_MEASURE_FAILED = {}
SITE_LABELS = {"main": "ABCHICKEND", "blog": "ABCHICKENDBLOG"}
STATE_LABELS = {"rising": "뜨는 글", "steady": "꾸준히 찾는 글", "new": "새 글", "sleeping": "잠자는 글", "normal": "보통"}
GROUP_LABELS = [("search", "검색"), ("sns", "SNS·공유"), ("site", "다른 사이트")]


def _today(now=None):
    return timezone.localdate(now or timezone.now())


# ── 1. 측정 ─────────────────────────────────────────────────────────────

def measure(now=None):
    """30일 방문 기록을 한 번 훑어 글마다(본사이트) 검색·밖 유입을 이번 주·지난주로 나눠 센다."""
    from .models import Post, VisitLog
    from .visit_sources import GROUPS, INTERNAL, POST_PATH, _post_index, source_of
    now = now or timezone.now()
    week_ago, two_weeks_ago, month_ago = now - timedelta(days=7), now - timedelta(days=14), now - timedelta(days=30)
    index = _post_index()
    search7, search_prev7, search30, outside30 = (defaultdict(set) for _ in range(4))
    by_source = defaultdict(Counter)
    groups = {"this": defaultdict(set), "last": defaultdict(set)}
    rows = (VisitLog.objects.filter(created_at__gte=month_ago, is_bot=False)
            .values_list("source", "referer", "user_agent", "path", "visitor_key", "created_at").iterator(chunk_size=2000))
    for row_source, referer, agent, path, visitor, at in rows:
        source = source_of(row_source, referer, agent)
        if source in (INTERNAL, "direct"):
            continue
        group = GROUPS.get(source, "site")
        group = "sns" if group == "share" else group
        if at >= week_ago:
            groups["this"][group].add(visitor)
        elif at >= two_weeks_ago:
            groups["last"][group].add(visitor)
        path = unquote(path or "")
        match = POST_PATH.match(path)
        if not match:
            continue
        post = index.get(path) or index.get(f"/post/{match.group(1)}/")
        if not post:
            continue
        pid = post[0]
        outside30[pid].add(visitor)
        by_source[pid][source] += 1
        if GROUPS.get(source) == "search":
            search30[pid].add(visitor)
            if at >= week_ago:
                search7[pid].add(visitor)
            elif at >= two_weeks_ago:
                search_prev7[pid].add(visitor)
    trend = []
    for key, label in GROUP_LABELS:
        this, last = len(groups["this"][key]), len(groups["last"][key])
        trend.append(dict(key=key, label=label, this=this, last=last, change=_change(this, last)))
    this_total = sum(row["this"] for row in trend)
    last_total = sum(row["last"] for row in trend)
    trend.append(dict(key="all", label="밖에서 온 방문 합계", this=this_total, last=last_total, change=_change(this_total, last_total)))

    trend[-1]["label"] = "본사이트 합계"

    clicks = main_clicks(now)
    posts = {}
    for post in Post.objects.filter(is_published=True).exclude(ai_review_passed=False).only("pk", "title", "created_at", "category"):
        pid = post.pk
        age = max(0, (now - post.created_at).days) if post.created_at else 999
        posts[("main", pid)] = _post_row("main", pid, post.title, post.category, age, len(search7[pid]), len(search_prev7[pid]),
                                         len(search30[pid]), len(outside30[pid]), [k for k, _n in by_source[pid].most_common(3)],
                                         clicks30=clicks.get(pid, 0))
    blog_posts, blog_trend = measure_blog(now)
    posts.update(blog_posts)
    if blog_trend:
        trend.append(blog_trend)
    return dict(trend=trend, posts=posts)


def main_clicks(now=None):
    """본사이트 글마다 30일 도구·앱 상자 클릭 합."""
    from .post_tools_models import PostToolClick
    since = _today(now) - timedelta(days=29)
    rows = (PostToolClick.objects.filter(day__gte=since, post_id__isnull=False).order_by()
            .values("post_id").annotate(n=Sum("clicks")).values_list("post_id", "n"))
    return {pid: n or 0 for pid, n in rows}


def blog_clicks(now=None):
    """블로그 글마다 30일 앱 상자 클릭 합(블로그 DB 읽기 전용, 표가 없으면 빈 사전)."""
    from .business_editorial import blog_rows
    since = (_today(now) - timedelta(days=29)).isoformat()
    rows = blog_rows("SELECT post_id, SUM(clicks) FROM core_postappclick WHERE day >= ? AND post_id IS NOT NULL GROUP BY post_id", (since,))
    return {int(pid): int(n or 0) for pid, n in rows if pid}


def _post_row(site, pid, title, category, age, s7, sp7, s30, o30, sources, history=999, clicks30=0):
    """history: 방문 출처를 센 날수. 지난주와 비교하려면 14일, '잠자는 글'로 보려면 30일 기록이 있어야 한다.
    clicks30: 30일 동안 글 아래 도구·앱 상자 클릭."""
    if history >= 14 and s7 >= RISING_MIN and s7 >= RISING_RATIO * max(1, sp7):
        state = "rising"
    elif s30 >= STEADY_MIN:
        state = "steady"
    elif age < NEW_DAYS:
        state = "new"
    elif history >= SLEEP_DAYS and age >= SLEEP_DAYS and o30 == 0:
        state = "sleeping"
    else:
        state = "normal"
    return dict(site=site, site_label=SITE_LABELS[site], post_id=pid, title=title, category=category, age=age, search7=s7,
                search_prev7=sp7, search30=s30, outside30=o30, state=state, sources=sources, clicks30=clicks30)


def measure_blog(now=None):
    """abchickendblog.com 글(블로그 DB를 읽기 전용으로). 블로그가 2026-12-22부터 남기는 PostVisitSource를 쓴다.

    기록 표가 아직 없거나 읽지 못하면 글 목록만 돌려준다(모두 '새 글'·'보통'·'잠자는 글'로만 나뉨). 트렌드 줄은 기록이 있을 때만.
    """
    from datetime import date, datetime as dt
    from .business_editorial import blog_rows
    from .business_flow import read_blog_time
    now = now or timezone.now()
    today = _today(now)
    search7, search_prev7, search30, outside30 = (defaultdict(set) for _ in range(4))
    by_source = defaultdict(Counter)
    people = {"this": set(), "last": set()}
    rows = blog_rows("SELECT post_id, source, visitor_key, day FROM core_postvisitsource WHERE day >= ?",
                     ((today - timedelta(days=30)).isoformat(),))
    for pid, source, visitor, day in rows:
        try:
            day = day if isinstance(day, date) else dt.strptime(str(day)[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        ago = (today - day).days
        outside30[pid].add(visitor)
        by_source[pid][source] += 1
        if ago < 7:
            people["this"].add(visitor)
        elif ago < 14:
            people["last"].add(visitor)
        if str(source).startswith("search_") or source == "ai_answer":
            search30[pid].add(visitor)
            if ago < 7:
                search7[pid].add(visitor)
            elif ago < 14:
                search_prev7[pid].add(visitor)
    first = blog_rows("SELECT MIN(day) FROM core_postvisitsource")
    try:
        history = (today - dt.strptime(str(first[0][0])[:10], "%Y-%m-%d").date()).days + 1 if first and first[0][0] else 0
    except ValueError:
        history = 0
    clicks = blog_clicks(now)
    posts = {}
    for pid, title, created, category in blog_rows("SELECT id, title, created_at, category FROM core_post WHERE is_published=1"):
        moment = read_blog_time(created)
        age = max(0, (now - moment).days) if moment else 999
        posts[("blog", pid)] = _post_row("blog", pid, title, category, age, len(search7[pid]), len(search_prev7[pid]),
                                         len(search30[pid]), len(outside30[pid]), [k for k, _n in by_source[pid].most_common(3)],
                                         history=history, clicks30=clicks.get(pid, 0))
    trend = None
    if rows and history >= 14:
        this, last = len(people["this"]), len(people["last"])
        trend = dict(key="blog", label="블로그 합계", this=this, last=last, change=_change(this, last))
    return posts, trend


def _change(this, last):
    """지난주 대비 %. 지난주가 0명이면 None(이번 주에 새로 생김) 또는 0(둘 다 0명)."""
    if not last:
        return None if this else 0
    return round((this - last) * 100 / last)


def channel_scores():
    """채널 성적: 올린 홍보 하나당 클릭(기록이 적으면 1클릭에 가깝게). 높은 순."""
    from .business_flow_models import CHANNELS, BusinessPromotion
    rows = {row["channel"]: row for row in BusinessPromotion.objects.filter(state="posted").order_by()
            .values("channel").annotate(posted=Count("pk"), clicks=Sum("clicks"))}
    result = []
    for order, (key, label) in enumerate(CHANNELS):
        row = rows.get(key) or {}
        posted, clicks = row.get("posted") or 0, row.get("clicks") or 0
        score = (clicks + CHANNEL_PRIOR_POSTS) / (posted + CHANNEL_PRIOR_POSTS)
        result.append(dict(key=key, label=label, posted=posted, clicks=clicks, score=round(score, 2),
                           average=round(clicks / posted, 1) if posted else None, learned=posted >= CHANNEL_PRIOR_POSTS, order=order))
    result.sort(key=lambda row: (-row["score"], row["order"]))
    return result


# ── 2. 판단 · 하루 기록 ───────────────────────────────────────────────────

def snapshot(now=None):
    """오늘 기록을 만들거나 고친다(예약 실행기가 2시간마다). 인터넷은 쓰지 않는다."""
    from .promotion_models import GrowthDay
    now = now or timezone.now()
    measured = measure(now)
    posts = list(measured["posts"].values())
    rising = sorted((p for p in posts if p["state"] == "rising"), key=lambda p: (-p["search7"], -p["search30"]))
    steady = sorted((p for p in posts if p["state"] == "steady"), key=lambda p: (-p["search30"], p["age"]))
    sleeping = sorted((p for p in posts if p["state"] == "sleeping"), key=lambda p: -p["age"])
    earners = sorted((p for p in posts if p.get("clicks30", 0) >= EARN_MIN), key=lambda p: (-p["clicks30"], -p["search30"], p["age"]))
    hubs = [p["post_id"] for p in rising + steady if p["site"] == "main"][:30]
    searched = {f"{p['site']}:{p['post_id']}": p["search30"] for p in posts if p["search30"]}
    clicked = {f"{p['site']}:{p['post_id']}": p["clicks30"] for p in posts if p.get("clicks30")}
    day, _ = GrowthDay.objects.get_or_create(day=_today(now))
    data = dict(day.data or {})
    data.update(
        measured_at=now.isoformat(), trend=measured["trend"],
        counts={state: sum(1 for p in posts if p["state"] == state) for state in STATE_LABELS},
        rising=rising[:8], steady=steady[:8], sleeping=sleeping[:8], hubs=hubs, searched=searched,
        earners=earners[:8], earning=len(earners), clicked=clicked, clicks_total=sum(clicked.values()),
        channels=channel_scores(),
    )
    day.data = data
    day.save(update_fields=["data", "updated_at"])
    cache.set(HUBS_CACHE, hubs, 6 * 3600)
    return data


def hub_ids():
    """내부 링크에서 앞세울 글(검색으로 찾는 글). 글 화면마다 불리므로 캐시 → 최근 기록 순으로 읽는다."""
    found = cache.get(HUBS_CACHE)
    if found is not None:
        return set(found)
    from .promotion_models import GrowthDay
    try:
        latest = GrowthDay.objects.only("data").first()
    except Exception:  # 마이그레이션 전 등
        return set()
    hubs = list((latest.data or {}).get("hubs") or []) if latest else []
    cache.set(HUBS_CACHE, hubs, 3600)
    return set(hubs)


def post_states():
    """(사이트, 글 번호) → 상태, (사이트, 글 번호) → 30일 검색 유입. 오늘 올릴 홍보 점수에 쓴다. 기록이 없으면 빈 사전."""
    from .promotion_models import GrowthDay
    latest = GrowthDay.objects.only("data").first()
    if not latest:
        return {}, {}
    data = latest.data or {}
    states = {}
    for state in ("rising", "steady", "sleeping"):
        for row in data.get(state) or []:
            states[(row.get("site", "main"), row["post_id"])] = state
    for pid in data.get("hubs") or []:
        states.setdefault(("main", pid), "steady")
    searched = {}
    for key, count in (data.get("searched") or {}).items():
        site, _sep, pid = key.partition(":")
        if pid.isdigit():
            searched[(site, int(pid))] = count
    return states, searched


def post_clicks():
    """(사이트, 글 번호) → 30일 도구·앱 상자 클릭. 오늘 올릴 홍보 점수에 쓴다."""
    from .promotion_models import GrowthDay
    latest = GrowthDay.objects.only("data").first()
    found = {}
    for key, count in ((latest.data or {}).get("clicked") or {}).items() if latest else ():
        site, _sep, pid = key.partition(":")
        if pid.isdigit():
            found[(site, int(pid))] = count
    return found


def measure_if_stale(now=None):
    """오늘 측정이 없거나 MEASURE_EVERY보다 오래됐으면 다시 잰다. 전체 긴급 중지 중에도 예약 실행기가 부른다.
    사이트 안 기록만 읽고 오늘 기록 한 줄만 고친다(인터넷·AI·글쓰기·알림 없음)."""
    from datetime import datetime
    from .promotion_models import GrowthDay
    now = now or timezone.now()
    day = GrowthDay.objects.filter(day=_today(now)).only("data").first()
    measured = (day.data or {}).get("measured_at") if day else None
    if measured:
        try:
            if now - datetime.fromisoformat(measured) < MEASURE_EVERY:
                return False
        except (TypeError, ValueError):
            pass
    failed = _MEASURE_FAILED.get("at")
    if failed and abs(now - failed) < MEASURE_RETRY:  # 실패하면 30초마다가 아니라 10분 뒤에 다시
        return False
    try:
        snapshot(now)
    except Exception:
        _MEASURE_FAILED["at"] = now
        logger.exception("growth measure failed")
        raise
    _MEASURE_FAILED.pop("at", None)
    return True


# ── 3. 행동: 후속 글감 ────────────────────────────────────────────────────

def _follow_up_prompt(post, row):
    from .business_flow import _headings
    headings = " / ".join(_headings(post.content or "", limit=6)) or "(소제목 없음)"
    return (
        "너는 한국어 실무 블로그의 편집자다. 아래 글은 검색으로 사람들이 꾸준히 찾아오는 글이다.\n"
        "이 글을 읽은 사람이 '다음에 검색해 볼' 실무 질문 하나를 글감으로 골라라.\n"
        "규칙: 소식·발표·출시·행사·시세 정리가 아니라 직접 해 볼 수 있는 방법·판단 기준·계산·점검 순서일 것. "
        "원글과 같은 질문을 되풀이하지 말 것(원글의 한 단계를 깊게 파거나, 바로 다음 단계). 과장·낚시 표현 금지.\n"
        f"원글 제목: {post.title}\n원글 요약: {(post.summary or '')[:300]}\n원글 소제목: {headings}\n"
        f"검색으로 30일 동안 {row['search30']}명이 찾아왔다.\n"
        + (f"이 글을 읽은 사람이 글 아래 계산기·양식·앱을 {row['clicks30']}번 눌렀다. 같은 도구를 쓰게 되는 다음 질문이면 더 좋다.\n"
           if row.get("clicks30") else "")
        +
        'JSON으로만 답해라: {"keyword": "글 제목처럼 쓴 글감(40자 안팎)", "search_keyword": "사람들이 검색창에 칠 말(2~5낱말)", '
        '"angle": "글에서 풀 방향 한 문장"}'
    )


def _waiting_follow_ups():
    from .models import AIAutoKeywordQueue
    return AIAutoKeywordQueue.objects.filter(status="waiting", reason__startswith=FOLLOW_UP_PREFIX)


def follow_up_topics(now=None, ask=None):
    """검색으로 찾는 글마다 다음 글감을 하나씩 자동글 대기열 앞에 넣는다. 인터넷(GPT)이 필요해서 온라인 업무에서 부른다.

    ask: 테스트용 GPT 대신 함수(prompt → JSON 글자).
    """
    from . import post_rules
    from .business_company import reserve_ai
    from .keyword_dedupe import is_duplicate_candidate
    from .models import AIAutoKeywordQueue, Post
    from .promotion_models import GrowthDay
    now = now or timezone.now()
    today = _today(now)
    day = GrowthDay.objects.filter(day=today).first()
    if not day:
        return dict(queued=0, skipped="오늘 측정 전")
    done_today = list((day.data or {}).get("follow_ups") or [])
    room = min(FOLLOW_UPS_PER_DAY - len(done_today), FOLLOW_UP_WAITING_MAX - _waiting_follow_ups().count())
    if room <= 0:
        return dict(queued=0, skipped="오늘 몫을 채움" if len(done_today) >= FOLLOW_UPS_PER_DAY else "대기 글감이 충분함")
    if ask is None:
        from . import gpt_ai
        if not gpt_ai.is_configured():
            return dict(queued=0, skipped="AI 키 없음")
        ask = lambda prompt: gpt_ai.generate_text(prompt, json_mode=True, timeout=60, max_output_tokens=400)  # noqa: E731
    since = now - timedelta(days=FOLLOW_UP_AGAIN_DAYS)
    recent = AIAutoKeywordQueue.objects.filter(created_at__gte=since, reason__startswith=FOLLOW_UP_PREFIX).values_list("reason", flat=True)
    followed = {int(m.group(1)) for reason in recent for m in [re.search(r"원글 #(\d+)", reason or "")] if m}
    candidates, seen = [], set()
    # 뜨는 글 → 돈으로 이어지는 글(도구·앱 클릭) → 꾸준히 찾는 글
    for row in (day.data.get("rising") or []) + (day.data.get("earners") or []) + (day.data.get("steady") or []):
        if row.get("site", "main") == "main" and row["post_id"] not in followed and row["post_id"] not in seen:
            seen.add(row["post_id"])
            candidates.append(row)
    existing = [{"keyword": title, "source_url": ""} for title in Post.objects.values_list("title", flat=True)]
    existing += [{"keyword": keyword, "source_url": ""} for keyword in
                 AIAutoKeywordQueue.objects.filter(status__in=("waiting", "processing")).values_list("keyword", flat=True)]
    queued, notes = [], []
    # 맨 앞에 넣되, 먼저 고른 글(뜨는 글)의 글감이 앞에 오게 한다.
    first = AIAutoKeywordQueue.objects.filter(status="waiting").order_by("order").values_list("order", flat=True).first() or 0
    start = max(0, first - room)
    for row in candidates:
        if len(queued) >= room:
            break
        post = Post.objects.filter(pk=row["post_id"], is_published=True).only("pk", "title", "summary", "content", "category").first()
        if not post:
            continue
        if not reserve_ai(f"growth-topic:{post.pk}:{today}", TOPIC_AI_KRW):
            notes.append("AI 예산이 없어 멈춤")
            break
        try:
            data = json.loads(ask(_follow_up_prompt(post, row)) or "{}")
        except Exception as exc:  # GPT 실패는 다음 시간에 다른 글로
            notes.append(f"#{post.pk} AI 실패: {type(exc).__name__}")
            continue
        keyword = re.sub(r"\s+", " ", str(data.get("keyword") or "")).strip()[:120]
        angle = re.sub(r"\s+", " ", str(data.get("angle") or "")).strip()[:160]
        search_keyword = re.sub(r"\s+", " ", str(data.get("search_keyword") or "")).strip()[:60]
        if len(keyword) < 8:
            notes.append(f"#{post.pk} 글감이 비어 있음")
            continue
        why = post_rules.topic_problem(keyword, "", post.category) or post_rules.news_like(keyword)
        if why:
            notes.append(f"#{post.pk} 글 규칙으로 뺌: {why}")
            continue
        if is_duplicate_candidate({"keyword": keyword, "source_url": ""}, existing):
            notes.append(f"#{post.pk} 이미 쓴 글과 겹쳐 뺌: {keyword}")
            continue
        try:
            from .topic_overlap import find_overlaps
            if find_overlaps([keyword], [item["keyword"] for item in existing]):
                notes.append(f"#{post.pk} 이미 쓴 글과 뜻이 겹쳐 뺌: {keyword}")
                continue
        except Exception:
            pass
        why_this = "꾸준한 검색 수요" if row["search30"] >= STEADY_MIN or row.get("state") == "rising" else "도구·앱 클릭이 많은 글"
        reason = (f"{FOLLOW_UP_PREFIX} · {why_this} · 원글 #{post.pk} '{post.title[:60]}' · "
                  f"검색으로 30일 {row['search30']}명"
                  + (f" · 도구·앱 클릭 {row['clicks30']}번" if row.get("clicks30") else "")
                  + f" · 방향: {angle or '원글 다음 단계'}")
        item = AIAutoKeywordQueue.objects.create(
            category=post.category, keyword=keyword, reason=reason, status="waiting", order=start + len(queued),
            news_context=json.dumps(dict(keyword=keyword, reason=reason, search_keyword=search_keyword, source_post=post.pk),
                                    ensure_ascii=False))
        existing.append({"keyword": keyword, "source_url": ""})
        queued.append(dict(queue_id=item.pk, post_id=post.pk, keyword=keyword, at=now.isoformat()))
    if queued or notes:
        data = dict(day.data or {})
        data["follow_ups"] = done_today + queued
        data["follow_up_notes"] = ((data.get("follow_up_notes") or []) + notes)[-12:]
        GrowthDay.objects.filter(pk=day.pk).update(data=data, updated_at=timezone.now())
    return dict(queued=len(queued), notes=notes)


# ── 4. 알림: 아침 텔레그램 ────────────────────────────────────────────────

def _arrow(change):
    if change is None:
        return "새로 생김"
    return f"+{change}%" if change > 0 else (f"{change}%" if change < 0 else "그대로")


def brief_text(now=None, picks=None):
    """사장님 텔레그램으로 보낼 아침 알림(HTML). 복사할 홍보 문구와 링크를 담는다."""
    from .business_flow import MAIN_ORIGIN, today_picks
    from .promotion_models import GrowthDay
    now = now or timezone.now()
    day = GrowthDay.objects.filter(day=_today(now)).first()
    data = (day.data if day else {}) or {}
    picks = today_picks(now) if picks is None else picks
    e = html.escape
    local = timezone.localtime(now)
    lines = [f"☀️ <b>오늘의 성장 알림</b> ({local.month}월 {local.day}일)", ""]
    trend = {row["key"]: row for row in data.get("trend") or []}
    if trend:
        total = trend.get("all") or {}
        lines.append(f"지난 7일 본사이트에 밖에서 온 사람 <b>{total.get('this', 0)}명</b> (지난주 {total.get('last', 0)}명, {_arrow(total.get('change'))})")
        parts = [f"{row['label']} {row['this']}명" for key, row in trend.items() if key not in ("all", "blog") and row["this"]]
        if parts:
            lines.append("· " + " · ".join(parts))
        blog = trend.get("blog")
        if blog:
            lines.append(f"· 블로그 밖에서 온 사람 {blog['this']}명 (지난주 {blog['last']}명, {_arrow(blog.get('change'))})")
        lines.append("")
    rising = data.get("rising") or []
    if rising:
        lines.append("📈 <b>검색 유입이 늘어난 글</b>")
        for row in rising[:3]:
            where = "[블로그] " if row.get("site") == "blog" else ""
            lines.append(f"· {where}{e(row['title'][:50])} — 이번 주 {row['search7']}명 (지난주 {row['search_prev7']}명)")
        lines.append("")
    earners = data.get("earners") or []
    if earners:
        lines.append("💰 <b>도구·앱으로 이어진 글</b> (30일)")
        for row in earners[:3]:
            where = "[블로그] " if row.get("site") == "blog" else ""
            lines.append(f"· {where}{e(row['title'][:50])} — 클릭 {row['clicks30']}번")
        lines.append("")
    channels = [row for row in data.get("channels") or [] if row.get("learned")]
    if picks:
        lines.append(f"📣 <b>오늘 올릴 홍보 {len(picks)}개</b> (복사해서 올려 주세요)")
        for number, pick in enumerate(picks, 1):
            rows = pick.get("rows") or []
            best = rows[0] if rows else None
            lines.append(f"{number}) [{e(pick['site_label'])}] {e(pick['title'][:60])}")
            lines.append(f"   {e(pick['reason'])}")
            if best:
                promotion = best["row"]
                lines.append(f"   추천 채널: {e(promotion.get_channel_display())}")
                body = promotion.body.strip()
                if len(body) > 420:  # 줄 가운데서 자르지 않는다
                    body = body[:420].rsplit("\n", 1)[0].rstrip() + "\n…"
                lines.append("<pre>" + e(body) + "\n\n" + e(best["link"]) + "</pre>")
        lines.append("")
    if channels:
        lines.append("🏆 채널 성적: " + " · ".join(f"{row['label']} 올린 글당 {row['average']}클릭" for row in channels[:3]))
    waiting = _waiting_follow_ups().count()
    if waiting:
        lines.append(f"✍️ 검색 유입에서 나온 후속 글감 {waiting}개가 자동글 대기열 맨 앞에 있어요(자동글을 켜면 먼저 씁니다).")
    counts = data.get("counts") or {}
    if counts.get("sleeping"):
        lines.append(f"😴 30일 동안 밖에서 아무도 안 온 글 {counts['sleeping']}개")
    lines.append(f"홍보 화면: {MAIN_ORIGIN}/dashboard/business-center/promotions/#today")
    text = "\n".join(lines).strip()
    if len(text) > 3900:  # 텔레그램 한 번에 4096자
        text = text[:3880].rsplit("\n", 1)[0]
        if text.count("<pre>") > text.count("</pre>"):
            text += "</pre>"
        text += "\n…"
    return text


TELEGRAM_REASONS = [
    ("blocked by the user", "텔레그램에서 봇이 차단돼 있어요. 텔레그램에서 봇 대화방을 열고 차단 해제(또는 다시 시작)를 눌러 주세요."),
    ("chat not found", "텔레그램 대화방을 찾지 못했어요. 대화방 번호 설정을 확인해야 해요."),
    ("Unauthorized", "텔레그램 봇 열쇠가 맞지 않아요."),
]


def telegram_send(text):
    """텔레그램으로 보내고 (성공, 못 보낸 까닭)을 돌려준다. 열쇠는 기록하지 않는다."""
    import urllib.error
    import urllib.parse
    import urllib.request
    from django.conf import settings
    token = str(getattr(settings, "TELEGRAM_BOT_TOKEN", "") or "").strip()
    chat_id = str(getattr(settings, "TELEGRAM_CHAT_ID", "") or "").strip()
    if not token or not chat_id:
        return False, "텔레그램 설정이 없어요."
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                                   "disable_web_page_preview": "true"}).encode("utf-8")
    try:
        request = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data, method="POST")
        with urllib.request.urlopen(request, timeout=15) as response:
            return 200 <= response.status < 300, ""
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8")).get("description", "")
        except Exception:
            detail = ""
        for needle, reason in TELEGRAM_REASONS:
            if needle.lower() in detail.lower():
                return False, reason
        return False, f"텔레그램이 받지 않았어요({exc.code})."
    except Exception as exc:
        return False, f"텔레그램에 연결하지 못했어요({type(exc).__name__})."


def send_brief(now=None, send=None):
    """오늘 아침 알림을 아직 안 보냈고 한국 시간 08:30이 지났으면 보낸다. 실패하면 다음 시간에 다시.

    send: 테스트용(글 → 성공 여부 또는 (성공, 까닭)). 못 보낸 까닭은 오늘 기록에 남겨 화면에 보여 준다.
    """
    from .promotion_models import GrowthDay
    now = now or timezone.now()
    local = timezone.localtime(now)
    if (local.hour, local.minute) < BRIEF_AFTER:
        return dict(sent=False, why="아직 아침 전")
    day = GrowthDay.objects.filter(day=_today(now)).first()
    if not day:
        return dict(sent=False, why="오늘 측정 전")
    if day.brief_sent_at:
        return dict(sent=False, why="오늘 이미 보냄")
    answer = (send or telegram_send)(brief_text(now))
    ok, why = answer if isinstance(answer, tuple) else (bool(answer), "" if answer else "텔레그램이 받지 않았어요.")
    data = dict(day.data or {})
    if ok:
        data.pop("brief_error", None)
        GrowthDay.objects.filter(pk=day.pk, brief_sent_at__isnull=True).update(brief_sent_at=now, data=data)
    else:
        data.update(brief_error=why, brief_tried_at=now.isoformat())
        GrowthDay.objects.filter(pk=day.pk).update(data=data, updated_at=timezone.now())
    return dict(sent=bool(ok), why=why)


# ── 화면 ────────────────────────────────────────────────────────────────

def status(now=None):
    """홍보 화면·AI 본부의 '성장 엔진' 카드."""
    from .business_flow_models import BusinessPromotion
    from .promotion_models import GrowthDay, SearchPing
    from .models import AIAutoKeywordQueue
    now = now or timezone.now()
    day = GrowthDay.objects.filter(day=_today(now)).first() or GrowthDay.objects.first()
    data = (day.data if day else {}) or {}
    counts = data.get("counts") or {}
    waiting = list(_waiting_follow_ups().order_by("order", "pk").values("keyword", "reason")[:6])
    for row in waiting:
        found = re.search(r"원글 #(\d+) '([^']*)'", row["reason"] or "")
        row["source"] = found.group(2) if found else ""
    pages_today = SearchPing.objects.filter(sent_at__date=_today(now)).count()
    from .business_company import halted
    stopped = halted()
    steps = [
        dict(label="측정", done=bool(data.get("measured_at")),
             text=f"글 {sum(counts.values())}개의 검색·SNS 유입을 이번 주·지난주로 비교" if counts else "아직 측정 전"),
        dict(label="판단", done=bool(counts),
             text=f"뜨는 글 {counts.get('rising', 0)} · 꾸준히 찾는 글 {counts.get('steady', 0)} · 돈으로 이어지는 글 {data.get('earning', 0)}"
                  f" · 잠자는 글 {counts.get('sleeping', 0)}"),
        dict(label="행동", done=bool(data.get("hubs")) or bool(data.get("follow_ups")),
             text=f"내부 링크에서 앞세울 글 {len(data.get('hubs') or [])}개 · 오늘 후속 글감 {len(data.get('follow_ups') or [])}개"
                  + (f" · 검색엔진 알림 {pages_today}페이지" if pages_today else "")),
        dict(label="알림", done=bool(day and day.brief_sent_at),
             text=(f"텔레그램 보냄 {timezone.localtime(day.brief_sent_at):%H:%M}" if day and day.brief_sent_at
                   else f"못 보냄: {data['brief_error']}" if data.get("brief_error")
                   else "한국 시간 오전 8시 30분 뒤 첫 정시 점검 때 텔레그램으로 보냄")),
    ]
    return dict(day=day.day if day else None, steps=steps, trend=data.get("trend") or [], rising=(data.get("rising") or [])[:5],
                steady=(data.get("steady") or [])[:5], sleeping=(data.get("sleeping") or [])[:5], counts=counts,
                channels=data.get("channels") or [], waiting=waiting, notes=(data.get("follow_up_notes") or [])[-3:],
                posted=BusinessPromotion.objects.filter(state="posted").count(), earners=(data.get("earners") or [])[:5],
                clicks_total=data.get("clicks_total", 0), halted=stopped,
                measured_at=_parse_time(data.get("measured_at")))


def _parse_time(value):
    from datetime import datetime
    try:
        return timezone.localtime(datetime.fromisoformat(value)) if value else None
    except (TypeError, ValueError):
        return None
