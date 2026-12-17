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

@transaction.atomic
def reserve_ai(key, amount_krw):
    """Reserve before a paid call. No retry/refund on unknown provider outcome."""
    if not isinstance(amount_krw, int) or not 0 < amount_krw <= 30000:
        return False
    budget, _ = BusinessBudget.objects.get_or_create(month=month_start())
    # First unconditional write locks this budget before testing unique key.
    BusinessBudget.objects.filter(pk=budget.pk).update(updated_at=timezone.now())
    if BusinessAIReservation.objects.filter(key=key).exists():
        return False
    if not BusinessBudget.objects.filter(pk=budget.pk, reserved_krw__lte=F("cap_krw")-amount_krw).update(reserved_krw=F("reserved_krw")+amount_krw):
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
    BusinessBudget.objects.get_or_create(month=month_start())
    return {"work_created": count}

def research():
    count = 0
    for row in AIAutoKeywordQueue.objects.filter(status="waiting").order_by("order", "pk")[:12]:
        _, created = item(f"keyword:{row.pk}", "agent_research", "article", row.keyword,
            "기존 작성기 추천 키워드. 원문·발행일·팩트를 확보한 다음 콘텐츠 담당자에게 전달합니다.",
            "blocked", 4, payload={"queue_id": row.pk})
        count += created
    return {"work_created": count}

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
    return {"handoffs": count}

def quality():
    count = 0
    invalid = Post.objects.filter(Q(ai_review_passed=False)|Q(summary="")|Q(meta_description="")|Q(thumbnail="")|Q(thumbnail__isnull=True))
    for post in invalid.order_by("-created_at").only("pk","title","is_published","ai_review_passed","summary","meta_description","thumbnail")[:20]:
        issues = []
        if post.ai_review_passed is False: issues.append("AI 품질 미통과")
        if not post.summary: issues.append("요약 누락")
        if not post.meta_description: issues.append("SEO 설명 누락")
        if not post.thumbnail: issues.append("썸네일 누락")
        _, created = item(f"quality:{post.pk}", "agent_quality","quality", f"수정 검토: {post.title}",
            " · ".join(issues)+" / 기존 공개 상태는 건드리지 않음. 수정 후 출처·이미지 권리·품질 재검토.",
            "review", 3, payload={"post_id":post.pk})
        count += created
    return {"work_created": count}

def distribution():
    count = 0
    # Recent public posts only. One durable draft task per post; not a claim of publication.
    for post in Post.objects.filter(is_published=True).exclude(ai_review_passed=False).order_by("-created_at").only("id","title","summary","slug")[:10]:
        _, created = item(f"naver:{post.pk}", "agent_distribution","external", f"네이버 배포 검토: {post.title}",
            "네이버용 요약 초안: "+(post.summary or "")[:500]+" / 중복·출처·이미지 확인 후 승인. 외부 자동 게시 없음.",
            "review", 5, source_url="https://www.abchickend.com"+post.get_absolute_url(), payload={"post_id":post.pk,"channel":"naver"})
        count += created
    return {"work_created": count}

APPS = ["CHESS", "CALCULATOR PRO", "PDF PRO", "CLEANER PRO", "PLANNER PRO", "CAMERA PRO", "BIM", "오늘의 발견"]
def app():
    count = 0
    for name in APPS:
        _, created = item(f"app:{name}", "agent_app", "app", f"ABCHICKEND {name} 출시·성장",
            "실제 스토어 출시/심사 상태, 오류, 설치·유료 전환, 광고 상태와 공식 링크를 확인. ASO·홍보 초안 및 다음 개선을 준비합니다. 상태 미검증.", "review", 4)
        count += created
    return {"work_created":count}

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
    budget, _ = BusinessBudget.objects.get_or_create(month=month_start())
    return {"open_tasks":sum(counts.values()),"approval_tasks":counts.get("review",0),
            "blocked_tasks":counts.get("blocked",0),"budget_reserved_krw":budget.reserved_krw}

HANDLERS = dict(zip([r[0] for r in ROLES],
    [ceo,finance,research,content,quality,distribution,app,affiliate,trade]))

DESCRIPTIONS = [
    "업무 병목 · 승인 · 예산 우선순위", "매출 · 청구 · 실제 영수증",
    "키워드 · 출처 확보", "기존 작성기 결과 인수 · 편집으로 전달",
    "품질 · 썸네일 · SEO 점검", "네이버 · 외부 채널 승인 큐",
    "스토어 심사 · 출시 · 성장", "정식 상품 데이터 · 제휴 표시",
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
    return dict(company_roster=roster, company_tasks=BusinessWorkItem.objects.exclude(status="done")[:50],
        company_counts=dict(BusinessWorkItem.objects.values_list("status").annotate(n=Count("pk"))),
        company_budget=BusinessBudget.objects.filter(month=month).first(),
        company_month=month, finance_totals=totals, finance_records=BusinessFinanceRecord.objects.all()[:30],
        finance_sources=sources, finance_providers=PROVIDERS, api_estimates=api_estimates)
