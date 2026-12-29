"""Persistent agent handoffs. Scheduled workers only; no external actions."""
from datetime import timedelta
from decimal import Decimal
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.utils import timezone
from .business_company_models import BusinessWorkItem, BusinessFinanceRecord, BusinessBudget, BusinessAIReservation, ROLES, PROVIDERS
from .models import AIAutoKeywordQueue, Post, TradeRevenueSnapshot

def month_start():
    return timezone.localdate().replace(day=1)

def item(key, role, kind, title, detail="", status="queued", priority=5, **kwargs):
    work, created = BusinessWorkItem.objects.get_or_create(key=key, defaults=dict(
        role=role, kind=kind, title=title[:240], detail=detail, status=status,
        priority=priority, **kwargs))
    return work, created

# 11차: AI API는 한 달 30,000원을 넘길 수 없다. 화면에서 더 높게 적어도 이 값으로 막는다.
HARD_CAP_KRW = 30000

def current_budget():
    from .business_flow_models import BusinessPolicy
    month = month_start()
    return (BusinessBudget.objects.filter(month=month).first()
            or BusinessBudget.objects.get_or_create(month=month, defaults={"cap_krw": min(BusinessPolicy.current().monthly_cap_krw, HARD_CAP_KRW)})[0])

def halted():
    from .business_flow_models import BusinessPolicy
    return BusinessPolicy.objects.filter(pk=1, halted=True).exists()

@transaction.atomic
def reserve_ai(key, amount_krw):
    """Reserve before a paid call. No retry/refund on unknown provider outcome."""
    if not isinstance(amount_krw, int) or not 0 < amount_krw <= HARD_CAP_KRW or halted():
        return False
    budget = current_budget()
    # First unconditional write locks this budget before testing unique key.
    BusinessBudget.objects.filter(pk=budget.pk).update(updated_at=timezone.now())
    if BusinessAIReservation.objects.filter(key=key).exists():
        return False
    # 예전 달 기록에 한도가 더 높게 남아 있어도 30,000원 위로는 예약하지 않는다.
    if not BusinessBudget.objects.filter(Q(reserved_krw__lte=F("cap_krw")-amount_krw), Q(reserved_krw__lte=HARD_CAP_KRW-amount_krw),
                                         pk=budget.pk).update(reserved_krw=F("reserved_krw")+amount_krw):
        return False
    BusinessAIReservation.objects.create(key=key, budget=budget, amount_krw=amount_krw)
    return True

def finance():
    count = 0
    for key, label in PROVIDERS:
        if key == "other":
            continue
        if not BusinessFinanceRecord.objects.filter(provider=key, date__gte=month_start(), status="confirmed").exists():
            _, created = item(f"finance:{month_start()}:{key}", "agent_finance", "finance", f"{label} 자료 수집",
                "공식 정산 보고서 또는 실제 영수증을 대조해 확인 금액을 입력합니다. 값 미확인 상태이며 0원으로 간주하지 않습니다.", "blocked", 2)
            count += created
        else:
            BusinessWorkItem.objects.filter(key=f"finance:{month_start()}:{key}", status="blocked").update(status="done", updated_at=timezone.now())
    current_budget()
    from .business_autonomy import finance_duties, merge
    return merge({"work_created": count}, finance_duties())

def research():
    count = 0
    for row in AIAutoKeywordQueue.objects.filter(status="waiting").order_by("order", "pk")[:12]:
        _, created = item(f"keyword:{row.pk}", "agent_research", "article", row.keyword,
            "기존 작성기 추천 키워드. 원문·발행일·팩트를 확보한 다음 콘텐츠 담당자에게 전달합니다.",
            "blocked", 4, payload={"queue_id": row.pk})
        count += created
    # App Store 차트·공개 자료 조회는 인터넷이 필요해서 별도 서비스(run_business_online_duties)가 한다.
    from .business_autonomy import merge, research_duties
    return merge({"work_created": count}, research_duties())

def content():
    count = 0
    for work in BusinessWorkItem.objects.filter(kind="article", status="blocked", payload__queue_id__isnull=False)[:30]:
        row = AIAutoKeywordQueue.objects.filter(pk=work.payload["queue_id"]).select_related("generated_post").first()
        if row and row.generated_post_id:
            work.role = "agent_quality"
            work.status = "review"
            work.detail = "기존 작성기 생성글 확인. 원문 출처·문체·썸네일·사실을 검수하세요."
            work.payload = {**work.payload, "post_id": row.generated_post_id}
            work.save(update_fields=["role","status","detail","payload","updated_at"])
            count += 1
    from .business_flow import sync_published
    return {"handoffs": count + sync_published()}

def quality_issues(post):
    issues = []
    if post.ai_review_passed is False: issues.append("AI 품질 미통과")
    if not post.summary: issues.append("요약 누락")
    if not post.meta_description: issues.append("SEO 설명 누락")
    if not post.thumbnail: issues.append("썸네일 누락")
    return issues

QUALITY_FIELDS = ("pk", "title", "is_published", "ai_review_passed", "summary", "meta_description", "thumbnail")
QUALITY_LIMIT = 20
AUTO_CLOSED = "고쳐진 것을 확인해 자동으로 닫음"

def quality():
    """고쳐진 글의 업무는 닫고, 아직 업무가 없는 글을 새로 찾는다."""
    open_items = {work.payload.get("post_id"): work for work in
                  BusinessWorkItem.objects.filter(kind="quality").exclude(status="done")}
    posts = {post.pk: post for post in Post.objects.filter(pk__in=[pk for pk in open_items if pk]).only(*QUALITY_FIELDS)}
    closed = 0
    for pk, work in open_items.items():
        post = posts.get(pk)
        if post is None or not quality_issues(post):
            work.status = "done"
            work.detail = AUTO_CLOSED if post else "글이 지워져 자동으로 닫음"
            work.save(update_fields=["status", "detail", "updated_at"])
            closed += 1
    invalid = Post.objects.filter(Q(ai_review_passed=False)|Q(summary="")|Q(meta_description="")|Q(thumbnail="")|Q(thumbnail__isnull=True))
    # 공개된 글은 모두 본다. 초안은 열린 업무가 적을 때만 채워서 묵은 초안으로 목록이 불어나지 않게 한다.
    # 사람이 완료로 닫은 업무는 다시 열지 않는다.
    open_count = len(open_items) - closed
    known = {work.payload.get("post_id"): work for work in BusinessWorkItem.objects.filter(kind="quality", status="done")}
    count = 0
    for post in invalid.order_by("-is_published", "-views", "-created_at").only(*QUALITY_FIELDS):
        if count >= QUALITY_LIMIT or (not post.is_published and open_count + count >= QUALITY_LIMIT):
            break
        detail = " · ".join(quality_issues(post))
        done = known.get(post.pk)
        if done is not None:
            if done.detail == AUTO_CLOSED:
                done.status, done.detail = "review", detail
                done.save(update_fields=["status", "detail", "updated_at"])
                count += 1
            continue
        _, created = item(f"quality:{post.pk}", "agent_quality", "quality", f"{'공개 글' if post.is_published else '초안'} 고치기: {post.title}",
            detail, "review", 3 if post.is_published else 5, payload={"post_id": post.pk})
        count += created
    return {"work_created": count, "closed": closed}

def distribution():
    """최근 공개 글마다 채널별 홍보 문구와 추적 링크를 만든다. 올리는 일은 사람이 한다."""
    from .business_flow import create_promotions, published_post
    from .business_flow_models import BusinessPromotion
    count = 0
    for pk in Post.objects.filter(is_published=True).exclude(ai_review_passed=False).order_by("-created_at").values_list("pk", flat=True)[:10]:
        post = published_post("main", pk)
        create_promotions("main", pk, post)
        _, created = item(f"naver:{pk}", "agent_distribution", "external", f"홍보하기: {post['title']}",
            "홍보 화면에서 문구를 복사해 올립니다.", "review", 5, source_url=post["url"], payload={"post_id": pk, "channel": "naver"})
        count += created
    # 2026-12-22 홍보 고도화: 두 사이트의 모든 공개 글에 문구, 숨긴 글 문구는 '안 올림', 예전 기본 문구는 새 문구로.
    from .business_flow import cover_public_posts, refresh_old_texts, retire_hidden_posts
    retired = retire_hidden_posts()
    covered = cover_public_posts()
    refreshed = refresh_old_texts()
    # 2026-12-22 성장 엔진: 글마다 검색 유입을 재고(이번 주·지난주) 뜨는 글·잠자는 글을 나눠 오늘 기록에 남긴다.
    from .growth_loop import snapshot
    try:
        growth = snapshot().get("counts") or {}
    except Exception as exc:
        growth = {"error": type(exc).__name__}
    for work in BusinessWorkItem.objects.filter(kind="external").exclude(status="done"):
        promos = BusinessPromotion.objects.filter(site="main", post_id=work.payload.get("post_id"))
        if promos.exists() and not promos.filter(state="draft").exists():
            work.status, work.detail = "done", "채널마다 올렸거나 건너뜀"
            work.save(update_fields=["status", "detail", "updated_at"])
    from .business_autonomy import distribution_duties, merge
    return merge({"work_created": count, "posts_covered": covered, "promos_retired": retired, "promos_refreshed": refreshed, "growth": growth},
                 distribution_duties())

APPS = ["CHESS", "CALCULATOR PRO", "PDF PRO", "CLEANER PRO", "PLANNER PRO", "CAMERA PRO", "BIM", "오늘의 발견"]
def app():
    """Publicly verified catalog reconciliation; other stages remain owner-controlled."""
    from .business_flow import app_agent
    from .business_flow_models import BusinessProject
    seeded = 0
    if not BusinessProject.objects.exists():
        seeded = len(BusinessProject.objects.bulk_create([BusinessProject(name=name) for name in APPS]))
    # 예전에 앱마다 하나씩 만들던 막연한 업무는 앱 보드가 대신한다.
    BusinessWorkItem.objects.filter(key__startswith="app:", role="agent_app").exclude(status="done").update(
        status="done", detail="앱 보드로 옮김", updated_at=timezone.now())
    from .business_catalog_autonomy import sync_catalog, prepare_intro
    catalog = sync_catalog()
    intro = prepare_intro()
    result = app_agent()
    result.update(catalog_sync=catalog, catalog_intro=intro)
    from .business_digital import build_next
    digital_built=build_next()
    from .business_autonomy import app_duties, merge
    return merge({**result, "work_created": result["work_created"] + seeded + digital_built, "digital_built":digital_built}, app_duties())

def affiliate():
    _, created = item("affiliate:catalog", "agent_affiliate","affiliate","제휴 상품 비교 콘텐츠",
        "공식 제휴 데이터와 사용 허가된 상품 이미지만 이용. 가격·스펙·출처 확인, 제휴 수수료 고지. 실제 사용하지 않은 체험 후기 금지.", "blocked", 4)
    return {"work_created": int(created)}

def trade():
    snapshot = TradeRevenueSnapshot.objects.first()
    stale = not snapshot or snapshot.observed_at < timezone.now()-timedelta(minutes=35)
    if stale:
        _, created = item("trade:stale", "agent_trade","trade","거래 손익 갱신 확인",
            "읽기 전용 실현손익 수집이 지연되었거나 아직 미수신. 주문·포지션·전략 변경 금지.", "blocked", 1)
        BusinessWorkItem.objects.filter(key="trade:stale",status="done").update(status="blocked", updated_at=timezone.now())
    else:
        BusinessWorkItem.objects.filter(key="trade:stale",status="blocked").update(status="done",updated_at=timezone.now())
    return {"feed_fresh": not stale}

def ceo():
    counts = dict(BusinessWorkItem.objects.exclude(status="done").values_list("status").annotate(n=Count("pk")))
    budget = current_budget()
    from .business_ops import learn
    observation=learn()
    from .business_growth import review_due, prepare_growth_drafts
    growth_reviews=review_due()
    growth_drafts=prepare_growth_drafts()
    from .business_digital import prepare_products
    digital_drafts=prepare_products()
    from .business_market import prepare_market_product
    market_drafts=prepare_market_product() if not digital_drafts else 0
    from .business_pilot import prepare_initial, review_due as review_pilots
    pilot_drafts=prepare_initial()
    pilot_reviews=review_pilots()
    from .business_autonomy import ceo_duties, merge
    return merge({"open_tasks":sum(counts.values()),"approval_tasks":counts.get("review",0),
            "blocked_tasks":counts.get("blocked",0),"budget_reserved_krw":budget.reserved_krw,
            "growth_reviews":growth_reviews, "growth_drafts":growth_drafts, "digital_drafts":digital_drafts, "market_drafts":market_drafts, "pilot_drafts":pilot_drafts, "pilot_reviews":pilot_reviews, "learning_topics":len(observation["topics"]),"learning_channels":len(observation["channels"])}, ceo_duties())

HANDLERS = dict(zip([r[0] for r in ROLES],
    [ceo,finance,research,content,quality,distribution,app,affiliate,trade]))

DESCRIPTIONS = [
    "업무 병목 · 승인 · 예산 우선순위", "매출 · 청구 · 실제 영수증",
    "키워드 · 출처 확보", "초안 → 공개 → 홍보로 전달",
    "품질 · 썸네일 · SEO 점검", "채널별 홍보 문구 · 추적 링크",
    "앱 단계 · 할 일 · 다음 글", "정식 상품 데이터 · 제휴 표시",
    "실현손익 읽기 전용 검증",
]

def dashboard(jobs):
    month = month_start()
    from .business_connection_models import BusinessRevenueDaily
    api_estimates = list(BusinessRevenueDaily.objects.filter(day__gte=month, day__lte=timezone.localdate()).values("provider","currency").annotate(amount=Sum("amount")).order_by("provider","currency"))
    for estimate in api_estimates: estimate["label"]=dict(PROVIDERS).get(estimate["provider"],estimate["provider"])
    confirmed = BusinessFinanceRecord.objects.filter(date__gte=month, date__lte=timezone.localdate(), status="confirmed")
    totals = []
    for currency in ("KRW","USD"):
        amounts = confirmed.filter(currency=currency).aggregate(revenue=Sum("amount",filter=Q(kind="revenue")),cost=Sum("amount",filter=Q(kind="cost")))
        r,c = amounts["revenue"], amounts["cost"]
        totals.append(dict(currency=currency,revenue=r,cost=c,net=r-c if r is not None and c is not None else None))
    by_key = {job.key:job for job in jobs}
    task_counts = dict(BusinessWorkItem.objects.exclude(status="done").values_list("role").annotate(n=Count("pk")))
    roster = [dict(key=key,name=label,job=by_key.get(key),detail=detail,count=task_counts.get(key,0))
              for (key,label),detail in zip(ROLES,DESCRIPTIONS)]
    sources = [dict(key=key,label=label,records=confirmed.filter(provider=key).count()) for key,label in PROVIDERS if key!="other"]
    return dict(company_roster=roster,
        company_counts=dict(BusinessWorkItem.objects.values_list("status").annotate(n=Count("pk"))),
        company_budget=BusinessBudget.objects.filter(month=month).first(),
        company_month=month, finance_totals=totals, finance_records=BusinessFinanceRecord.objects.all()[:30],
        finance_sources=sources, finance_providers=PROVIDERS, api_estimates=api_estimates)
