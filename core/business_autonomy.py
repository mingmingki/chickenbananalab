"""11차 AI 자율 운영: CEO 우선순위·직원 배정, 중복 방지, 실패 복구, 24시간 기록, 긴급 중지.

직원은 기존 예약 작업(BusinessJob) 9명이다. 새 업무는 BusinessWorkItem에 고유 키로 남겨
같은 일을 두 번 만들지 않는다. 외부 게시·결제·매매는 어떤 직원에게도 맡기지 않는다.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from .business_company import HARD_CAP_KRW, current_budget, item
from .business_company_models import ROLES, BusinessAIReservation, BusinessWorkItem
from .business_hq_models import BusinessDecision, BusinessOpportunity, BusinessProductPlan, BusinessResearchRun

logger = logging.getLogger(__name__)

STUCK_AFTER = timedelta(minutes=60)
ROLE_LABELS = dict(ROLES)
OVERLAP_PENALTY = 15


def _active(key):
    from .models import BusinessJob
    return BusinessJob.objects.filter(key=key, state="active").exists()


def priorities(limit=5):
    """CEO 순위: 100점 평가에서 기존 앱과 크게 겹치면 감점, 보류는 제외."""
    rows = []
    for o in BusinessOpportunity.objects.exclude(status__in=("dropped", "launched")):
        penalty = OVERLAP_PENALTY if (o.overlap or {}).get("level") == "high" else 0
        rows.append((o.total - penalty, o, penalty))
    rows.sort(key=lambda r: (-r[0], r[1].key))
    result = []
    for rank, (value, o, penalty) in enumerate(rows[:limit], 1):
        plan = o.plans.order_by("-version").first()
        if plan is None:
            action, role = ("MVP 기획서 작성", "agent_app") if penalty == 0 else ("기존 앱 확장 검토", "agent_app")
        elif plan.state == "draft":
            action, role = "사장님 개발 승인 대기", "agent_ceo"
        elif not hasattr(plan, "marketing_kit"):
            action, role = "마케팅 묶음 작성", "agent_distribution"
        else:
            action, role = "개발 진행 확인", "agent_app"
        estimate_only = all((p or {}).get("basis") == "estimate" for k, p in (o.scores or {}).items() if k in ("competition", "revenue"))
        result.append(dict(rank=rank, key=o.key, pk=o.pk, title=o.title, score=o.total, effective=value, penalty=penalty,
                           action=action, role=role, role_label=ROLE_LABELS.get(role, role), needs_evidence=estimate_only,
                           reason=_reason(o, penalty, estimate_only)))
    return result


def _reason(o, penalty, estimate_only):
    best = max((o.scores or {}).items(), key=lambda kv: kv[1].get("score", 0), default=(None, {}))
    labels = {"difficulty": "개발이 쉬움", "cost": "초기 비용 낮음", "competition": "경쟁 약함", "revenue": "수익 가능성", "reuse": "기존 기술 활용"}
    text = f"{o.total}점 · 강점: {labels.get(best[0], '평가 전')}"
    if penalty:
        text += f" · 기존 앱과 겹쳐 -{penalty}"
    if estimate_only:
        text += " · 실측 근거 부족"
    return text


def assign(now=None):
    """우선순위에 따라 직원에게 일을 나눈다. 같은 일은 열려 있는 동안 다시 만들지 않는다."""
    now = now or timezone.now()
    made = []
    for task in BusinessWorkItem.objects.filter(key__startswith="hq:agent_app:plan:").exclude(status="done"):
        o = BusinessOpportunity.objects.filter(key=task.payload.get("key")).first()
        if not o or o.status != "candidate" or o.plans.exists() or (o.overlap or {}).get("level") == "high":
            task.status, task.detail = "done", "후보 상태가 바뀌어 기획 대기를 종료했습니다."
            task.save(update_fields=["status", "detail", "updated_at"])
    for task in BusinessWorkItem.objects.filter(key__startswith="hq:agent_ceo:approve:").exclude(status="done"):
        o = BusinessOpportunity.objects.filter(key=task.payload.get("key")).first()
        if not o or o.status == "dropped" or not o.plans.filter(state="draft").exists():
            task.status, task.detail = "done", "기획 승인 대기가 종료되었습니다."
            task.save(update_fields=["status", "detail", "updated_at"])
    from .business_pipeline import next_candidate
    candidate = next_candidate()
    top = priorities(3)
    for p in top:
        if p["needs_evidence"] and p["rank"] == 1:
            made.append(_assign("agent_research", f"evidence:{p['key']}", f"근거 보강: {p['title']}",
                                "App Store 경쟁 앱·Hacker News 관심 글을 다시 조사해 추정 점수를 실측으로 바꿉니다.", "queued", 3, p))
        if p["action"] == "사장님 개발 승인 대기":
            made.append(_assign("agent_ceo", f"approve:{p['key']}", f"개발 승인 검토: {p['title']}",
                                "기획서를 보고 개발 승인 또는 보류를 정하세요.", "review", 2, p))
    if candidate:
        made.append(_assign("agent_app", f"plan:{candidate.key}", f"MVP 기획서: {candidate.title}",
                            "제품 직원이 기획서·개발 지시문을 만듭니다. 사장님 승인 전에는 개발하지 않습니다.", "queued", 3,
                            dict(key=candidate.key, pk=candidate.pk)))
    for plan in BusinessProductPlan.objects.filter(state__in=("approved", "building", "released"), marketing_kit__isnull=True)[:3]:
        made.append(_assign("agent_distribution", f"kit:{plan.pk}", f"마케팅 묶음: {plan.title}",
                            "국가별 채널·문구·SEO를 만들고 승인 대기로 둡니다. 올리는 일은 사장님이 합니다.", "queued", 4,
                            dict(key=plan.opportunity.key, plan=plan.pk)))
    from .business_hq_models import BusinessCampaign
    pending = BusinessCampaign.objects.filter(state="draft").count()
    if pending:
        made.append(_assign("agent_distribution", "campaign-review", f"홍보 문구 승인 대기 {pending}건",
                            "승인한 문구만 추적 링크가 켜집니다. 외부 게시는 사장님이 직접 합니다.", "review", 4, {}))
    else:
        _close("agent_distribution", "campaign-review", "승인 대기 문구 없음")
    from .business_revenue import report
    low = next((t for t in report()["suggestions"] if t["title"] == "수익이 가장 낮은 사업"), None)
    if low:
        made.append(_assign("agent_finance", f"improve:{low['unit']}", f"수익 개선: {low['label']}", low["detail"], "review", 3, dict(unit=low["unit"])))
    made += recovery_tasks(now)
    return [m for m in made if m]


def _assign(role, code, title, detail, status, priority, payload):
    key = f"hq:{role}:{code}"[:180]
    open_work = BusinessWorkItem.objects.filter(key=key).exclude(status="done").first()
    if open_work:
        return None
    done = BusinessWorkItem.objects.filter(key=key, status="done").first()
    if done:
        # 사람이 끝낸 일을 같은 날 다시 열지 않는다. 다음 날부터 필요하면 다시 연다.
        if timezone.localdate(done.updated_at) == timezone.localdate():
            return None
        done.status, done.title, done.detail = status, title[:240], detail
        done.save(update_fields=["status", "title", "detail", "updated_at"])
        return dict(role=role, title=title, key=key, reopened=True)
    item(key, role, "hq", title, detail, status, priority, payload={k: v for k, v in payload.items() if k in ("key", "pk", "plan", "unit", "job")})
    return dict(role=role, title=title, key=key)


def _close(role, code, detail):
    BusinessWorkItem.objects.filter(key=f"hq:{role}:{code}").exclude(status="done").update(status="done", detail=detail, updated_at=timezone.now())


def stuck_runs(now=None):
    from .models import BusinessJobRun
    now = now or timezone.now()
    return list(BusinessJobRun.objects.filter(status="running", started_at__lt=now - STUCK_AFTER).select_related("job"))


def failed_jobs(now=None):
    from .models import BusinessJob
    now = now or timezone.now()
    result = []
    for job in BusinessJob.objects.all():
        latest = job.runs.first()
        if latest and latest.status == "failed" and latest.started_at >= now - timedelta(hours=24):
            result.append((job, latest))
    return result


def recovery_tasks(now=None):
    made = []
    for run in stuck_runs(now):
        made.append(_assign("agent_ceo", f"stuck:{run.job.key}", f"복구 필요: {run.job.name} 실행이 1시간 넘게 멈춤",
                            "worker가 종료됐는지 확인한 뒤 AI 본부 운영 화면에서 '멈춘 실행 정리'를 누르세요.", "blocked", 1, dict(job=run.job.key)))
    for job, run in failed_jobs(now):
        made.append(_assign("agent_ceo", f"failed:{job.key}", f"실패 확인: {job.name} ({run.error_code or '오류'})",
                            "재시도는 자동으로 최대 3회까지 합니다. 계속 실패하면 해당 직원을 중지하고 원인을 확인하세요.", "blocked", 2, dict(job=job.key)))
    from .models import BusinessJob
    for job in BusinessJob.objects.all():
        latest = job.runs.first()
        if latest and latest.status == "succeeded":
            _close("agent_ceo", f"failed:{job.key}", "다음 실행 성공으로 자동 종료")
        if not job.claim_token:
            _close("agent_ceo", f"stuck:{job.key}", "실행 잠금 해제 확인으로 자동 종료")
    return made


@transaction.atomic
def recover_run(run_id, *, now=None):
    """1시간 넘게 멈춘 실행만 정리한다: 실패 처리, 잠금 해제, 해당 직원 일시중지. 기록은 남긴다."""
    from .models import BusinessJob, BusinessJobRun
    now = now or timezone.now()
    run = BusinessJobRun.objects.select_for_update().filter(pk=run_id, status="running", started_at__lt=now - STUCK_AFTER).first()
    if run is None:
        return False
    BusinessJobRun.objects.filter(pk=run.pk).update(status="failed", finished_at=now, error_code="WORKER_INTERRUPTED",
                                                    summary="운영자가 멈춘 실행을 정리했습니다. 직원은 일시중지 상태입니다.")
    BusinessJob.objects.filter(pk=run.job_id, claim_token=run.token).update(
        claim_token=None, claimed_at=None, retry_attempt=0, state="paused", run_requested=False, next_run_at=None, updated_at=now)
    return True


def set_halt(on):
    from .business_flow_models import BusinessPolicy
    policy = BusinessPolicy.current()
    policy.halted, policy.halted_at = bool(on), timezone.now() if on else None
    policy.save(update_fields=["halted", "halted_at", "updated_at"])
    return policy


def budget_meter(now=None):
    now = now or timezone.now()
    budget = current_budget()
    cap = min(budget.cap_krw, HARD_CAP_KRW)
    start = now - timedelta(hours=24)
    today = BusinessAIReservation.objects.filter(created_at__gte=start).aggregate(n=Sum("amount_krw"), c=Count("pk"))
    return dict(cap=cap, hard_cap=HARD_CAP_KRW, reserved=budget.reserved_krw, left=max(0, cap - budget.reserved_krw),
                pct=min(100, round(100 * budget.reserved_krw / cap)) if cap else 100,
                day_krw=today["n"] or 0, day_calls=today["c"] or 0, month=budget.month)


def timeline(now=None, hours=24):
    from .models import BusinessJobRun
    now = now or timezone.now()
    since = now - timedelta(hours=hours)
    runs = list(BusinessJobRun.objects.filter(started_at__gte=since).select_related("job").order_by("-started_at")[:200])
    research = list(BusinessResearchRun.objects.filter(started_at__gte=since).order_by("-started_at")[:100])
    return runs, research


def report_24h(now=None):
    from .models import BusinessJobRun
    now = now or timezone.now()
    since = now - timedelta(hours=24)
    runs = BusinessJobRun.objects.filter(started_at__gte=since)
    per_job = {row["job__key"]: row for row in runs.values("job__key").annotate(
        ok=Count("pk", filter=Q(status="succeeded")), failed=Count("pk", filter=Q(status="failed")),
        running=Count("pk", filter=Q(status="running")))}
    work = BusinessWorkItem.objects
    research = BusinessResearchRun.objects.filter(started_at__gte=since)
    meter = budget_meter(now)
    return dict(
        runs=runs.count(), ok=runs.filter(status="succeeded").count(), failed=runs.filter(status="failed").count(),
        per_job=per_job, work_created=work.filter(created_at__gte=since).count(),
        work_done=work.filter(updated_at__gte=since, status="done").count(),
        research_ok=research.filter(status="ok").count(), research_failed=research.filter(status="unavailable").count(),
        signals=research.aggregate(n=Sum("items"))["n"] or 0, ai_krw=meter["day_krw"], ai_calls=meter["day_calls"],
        stuck=len(stuck_runs(now)))


def decide(now=None):
    """CEO의 하루 결정. 같은 날 다시 실행하면 덮어써서 최신 상태를 남긴다."""
    now = now or timezone.now()
    made = assign(now)
    decision, _ = BusinessDecision.objects.update_or_create(day=timezone.localdate(now), defaults=dict(
        priorities=priorities(5), assignments=made, report=_jsonable(report_24h(now))))
    return decision


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


# ---------------------------------------------------------------------------
# 직원별 새 업무. 기존 업무 뒤에 붙고, 하나가 실패해도 다른 업무는 계속한다.

def run_duty(name, fn, errors):
    try:
        return fn()
    except Exception:
        logger.exception("business hq duty failed: %s", name)
        errors.append(name)
        return 0


def research_duties():
    """예약 실행기 안(인터넷 차단)에서 하는 리서치 일: 저장된 자료로 다시 평가만 한다.
    공개 자료 조회는 online_duties()가 별도 서비스(abchickend-business-research)에서 한다."""
    from .business_opportunity import score_all
    errors = []
    scored = run_duty("score", score_all, errors)
    return {"opportunities_scored": scored or 0, "hq_errors": errors}


@transaction.atomic
def app_duties(now=None):
    """CEO가 1순위로 고른 후보의 기획서를 하루 하나까지 만든다. 인터넷이 필요한 AI 보강·GitHub 확인은 online_duties()."""
    from .business_planner import create_plan
    now = now or timezone.now()
    errors = []
    made = 0
    from .business_pipeline import next_candidate
    from .models import BusinessJob
    # Serialize automatic and owner-triggered draft generation using the same existing job row.
    if not _halted() and _active("agent_ceo"):
        BusinessJob.objects.filter(key="agent_app").update(updated_at=now)
        if _halted():
            return {"plans_created": 0, "hq_errors": errors}
        today = timezone.localdate(now)
        if not BusinessProductPlan.objects.filter(created_by="agent_app", created_at__date=today).exists():
            o = next_candidate()
            if o:
                plan = run_duty("plan", lambda: create_plan(o), errors)
                if plan:
                    made = 1
                    _close("agent_app", f"plan:{o.key}", "기획서 작성 완료 · 사장님 개발 승인 대기")
                    _assign("agent_ceo", f"approve:{o.key}", f"개발 승인 검토: {o.title}",
                            "생성된 기획서를 검토하고 개발 승인 또는 보류를 결정하세요.", "review", 2,
                            dict(key=o.key, pk=o.pk, plan=plan.pk))
    return {"plans_created": made, "hq_errors": errors}


def online_duties(now=None):
    """인터넷이 필요한 직원 일. 예약 실행기는 인터넷이 막혀 있어서 별도 1시간 주기 서비스가 부른다.
    화면의 직원 켜기/끄기와 전체 긴급 중지를 그대로 따른다. 외부에 글을 올리는 일은 없다(읽기·조회와,
    홍보 직원이 켜져 있을 때 바뀐 페이지 주소를 검색엔진에 알리는 IndexNow, 사장님 텔레그램 아침 알림, 후속 글감용 GPT만)."""
    from .business_flow_models import BusinessProject
    now = now or timezone.now()
    if _halted():
        return {"halted": True}
    errors = []
    result = {}
    if _active("agent_research"):
        from .business_market import scheduled_scan as chart_scan
        from .business_opportunity import score_all
        from .business_research import scheduled_scan
        scan = run_duty("global_scan", lambda: scheduled_scan(now=now), errors) or {}
        charts = run_duty("market_charts", lambda: chart_scan(now), errors)
        scored = run_duty("score", lambda: score_all(now=now), errors)
        result.update(scan if isinstance(scan, dict) else {}, market_chart_attempts=charts or 0, opportunities_scored=scored or 0)
        from .business_app_growth import refresh_competitors
        result["app_competitors"] = run_duty("app_competitors", refresh_competitors, errors) or "unavailable"
    if _active("agent_app"):
        from .business_planner import process_ai_reviews, sync_github
        result["ai_reviews"] = run_duty("ai_review", lambda: process_ai_reviews(now=now), errors) or 0
        synced = 0
        for project in BusinessProject.objects.exclude(github_repo="")[:3]:
            run_duty("github", lambda: sync_github(project, now=now), errors)
            synced += 1
        result["github_checked"] = synced
    if _active("agent_distribution"):
        from .business_community_outreach import scan_outreach
        result["community_outreach"] = run_duty("community_outreach", lambda: scan_outreach(now), errors) or {}
        # 2026-12-22 홍보 고도화: 계산기·양식·영상 등 글이 아닌 페이지도 바뀌면 검색엔진에 알린다.
        from .search_pages import notify_changed_pages
        result["search_pages"] = run_duty("search_pages", notify_changed_pages, errors) or {}
        # 2026-12-22 성장 엔진: 검색으로 찾는 글의 후속 글감(GPT, 하루 2개) → 아침 텔레그램 알림(하루 1번).
        from . import growth_loop
        from .promotion_models import GrowthDay
        if not GrowthDay.objects.filter(day=timezone.localdate(now)).exists():
            run_duty("growth_snapshot", lambda: growth_loop.snapshot(now), errors)
        result["follow_ups"] = run_duty("follow_ups", lambda: growth_loop.follow_up_topics(now), errors) or {}
        result["brief"] = run_duty("brief", lambda: growth_loop.send_brief(now), errors) or {}
    result["hq_errors"] = errors
    return result


def distribution_duties():
    from .business_marketing import build_kit
    errors = []
    built = 0
    for plan in BusinessProductPlan.objects.filter(state__in=("approved", "building", "released"), marketing_kit__isnull=True)[:1]:
        result = run_duty("kit", lambda: build_kit(plan), errors)
        if result:
            built += 1
            BusinessWorkItem.objects.filter(key=f"hq:agent_distribution:kit:{plan.pk}").exclude(status="done").update(
                status="review", detail="문구를 만들었습니다. 채널별로 승인하세요.", updated_at=timezone.now())
    return {"kits_built": built, "hq_errors": errors}


def finance_duties():
    from .business_revenue import report
    from .business_savings import scan
    errors = []
    data = run_duty("revenue", report, errors) or {}
    found = run_duty("savings", scan, errors) or 0
    return {"revenue_tips": len(data.get("suggestions", [])) if isinstance(data, dict) else 0,
            "saving_candidates": found, "hq_errors": errors}


def ceo_duties():
    errors = []
    from .business_pipeline import reconcile
    decision = run_duty("decide", decide, errors)
    handoffs = run_duty("pipeline", reconcile, errors) or 0
    from .business_dev_execution import reconcile as dev_reconcile
    dev_handoffs = run_duty("dev_handoff", dev_reconcile, errors) or 0
    from .business_app_growth import prepare as prepare_app_growth
    app_growth = run_duty("app_growth", prepare_app_growth, errors) or {}
    return {"app_growth": app_growth, "dev_handoffs": dev_handoffs, "pipeline_handoffs": handoffs, "priorities": len(decision.priorities) if decision else 0,
            "assigned": len(decision.assignments) if decision else 0, "hq_errors": errors}


def merge(result, extra):
    errors = (result.get("hq_errors") or []) + (extra.pop("hq_errors", None) or [])
    merged = {**result, **extra}
    if errors:
        merged["hq_errors"] = errors
    return merged


def employees(jobs):
    """직원 카드: 이름·역할·상태·열린 일·최근 24시간 성과."""
    from .business_ops import EMPLOYEES, THEMES
    report = report_24h()
    counts = dict(BusinessWorkItem.objects.exclude(status="done").values_list("role").annotate(n=Count("pk")))
    hq = dict(BusinessWorkItem.objects.filter(kind="hq").exclude(status="done").values_list("role").annotate(n=Count("pk")))
    by_key = {job.key: job for job in jobs}
    duties = {
        "agent_ceo": "우선순위 결정 · 직원 배정 · 복구", "agent_finance": "사업별 손익 · 손익분기 · 개선안 · 절약 점검",
        "agent_research": "글로벌 시장조사 · 100점 평가", "agent_content": "글 초안 작성 (예산 안에서)",
        "agent_quality": "품질 · SEO 점검", "agent_distribution": "국가별 홍보 문구 · 승인 대기",
        "agent_app": "MVP 기획 · 개발 지시문 · GitHub", "agent_affiliate": "제휴 상품 자료",
        "agent_trade": "실현손익 읽기 전용 확인",
    }
    rows = []
    for i, (key, label) in enumerate(ROLES):
        job = by_key.get(key)
        stats = report["per_job"].get(key, {})
        state = "halted" if _halted() else "running" if job and job.claim_token else "active" if job and job.state == "active" else "paused"
        rows.append(dict(key=key, role=label, name=EMPLOYEES.get(key, ""), color=THEMES[i % len(THEMES)], job=job, state=state,
                         duty=duties.get(key, ""), open=counts.get(key, 0), hq_open=hq.get(key, 0),
                         ok=stats.get("ok", 0), failed=stats.get("failed", 0)))
    return rows


def _halted():
    from .business_company import halted
    return halted()
