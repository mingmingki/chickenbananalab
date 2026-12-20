"""Phase 12: evidence-based business handoff; no external writes or paid calls."""
from collections import Counter
from django.utils import timezone

from .business_company import halted
from .business_company_models import BusinessFinanceRecord, BusinessWorkItem
from .business_flow_models import BusinessProject
from .business_hq_models import BusinessOpportunity, BusinessProductPlan, BusinessCampaign

DRAFT_LIMIT = 3
STAGES = (
    ("research", "시장조사"), ("candidate", "사업 후보"), ("approval", "기획 승인"),
    ("development", "개발·검증"), ("launch", "출시 확인"), ("marketing", "홍보"),
    ("revenue", "수익 검증"), ("verified", "매출 증빙"), ("hold", "보류·중복"),
)


def next_candidate():
    """Do not let an existing draft or overlapping top-ranked candidate starve the queue."""
    if BusinessProductPlan.objects.filter(state="draft").count() >= DRAFT_LIMIT:
        return None
    candidates = BusinessOpportunity.objects.filter(status="candidate", scored_at__isnull=False, plans__isnull=True).order_by("-total", "key")
    from .business_opportunity import overlap
    for o in candidates:
        if (o.overlap or {}).get("level") != "high" and overlap(o).get("level") != "high":
            return o
    return None


def release_ready(plan):
    """Owner-confirmed milestones and app board release evidence; never infer from commits."""
    if not plan.project_id or plan.project.stage not in ("released", "growth"):
        return False
    from .business_planner import MILESTONES
    milestones = {m.get("key"): m.get("done") is True for m in plan.spec.get("milestones", [])}
    return bool((plan.project.store_url or plan.project.page_url).startswith("https://") and
                all(milestones.get(key) for key, _ in MILESTONES))


def evidence(project):
    if not project:
        return {"revenue_count": 0, "cost_count": 0}
    records = BusinessFinanceRecord.objects.filter(project=project, status="confirmed")
    return {"revenue_count": records.filter(kind="revenue").count(),
            "cost_count": records.filter(kind="cost").count()}


def snapshot(o):
    plan = o.plans.select_related("project").order_by("-version").first()
    project = plan.project if plan and plan.project_id else o.project
    counts = evidence(project)
    campaigns = BusinessCampaign.objects.filter(kit__plan=plan) if plan else BusinessCampaign.objects.none()
    draft = campaigns.filter(state="draft").count()
    approved = campaigns.filter(state="approved").count()
    posted = campaigns.filter(state="posted").count()
    if o.status == "dropped" or (plan and plan.state == "dropped"):
        stage, role, action, status = "hold", "agent_ceo", "보류 상태 · 재개 여부 검토", "done"
    elif not plan:
        if (o.overlap or {}).get("level") == "high":
            stage, role, action, status = "hold", "agent_ceo", "기존 앱 확장 우선 검토", "review"
        elif not o.scored_at:
            stage, role, action, status = "research", "agent_research", "시장 근거 수집·평가", "queued"
        else:
            stage, role, action, status = "candidate", "agent_app", "후보 순위에 따라 MVP 기획", "queued"
    elif plan.state == "draft":
        stage, role, action, status = "approval", "agent_ceo", "기획서와 가격 가설 승인", "review"
    elif plan.state != "released":
        if not project or not project.github_repo:
            stage, role, action, status = "development", "agent_app", "승인된 Claude/Codex 지시문 전달 · GitHub 저장소 연결", "ready"
        elif project.stage not in ("released", "growth"):
            stage, role, action, status = "development", "agent_app", "개발·테스트 증빙 및 일정 체크 · 앱 보드 단계 갱신", "review"
        else:
            stage, role, action, status = "launch", "agent_ceo", "완료 체크와 출시 링크 확인 후 출시 표시", "review"
    elif not release_ready(plan):
        stage, role, action, status = "launch", "agent_ceo", "기존 출시 기록의 완료 체크·출시 링크 확인", "review"
    elif not posted:
        stage, role, action, status = "marketing", "agent_distribution", (
            "홍보 문구 생성" if not campaigns.exists() else
            "홍보 문구 승인" if draft else "승인 문구 직접 게시·주소 기록" if approved else "홍보 채널 재검토"), "review"
    elif not counts["revenue_count"]:
        stage, role, action, status = "revenue", "agent_finance", "프로젝트별 공식 매출 증빙을 연결하고 비용도 확인", "blocked"
    else:
        stage, role, action, status = "verified", "agent_finance", "매출 증빙 확인 · 비용·전환과 순이익 별도 검토", "review"
    return dict(key=o.key, title=o.title, opportunity_id=o.pk, plan_id=plan.pk if plan else None,
                project_id=project.pk if project else None, score=o.total, stage=stage,
                stage_label=dict(STAGES)[stage], role=role, action=action, status=status,
                plan_state=plan.state if plan else "", draft=draft, approved=approved, posted=posted, **counts)


def overview():
    """Database-only view. No synthetic conversion, revenue, or release events."""
    rows = [snapshot(o) for o in BusinessOpportunity.objects.select_related("project").order_by("-total", "key")]
    counts = Counter(row["stage"] for row in rows)
    jobs = {}
    from .models import BusinessJob
    jobs = dict(BusinessJob.objects.values_list("key", "state"))
    for row in rows:
        row["worker_paused"] = jobs.get(row["role"]) != "active"
    projects = []
    for project in BusinessProject.objects.filter(is_active=True, stage__in=("released", "growth")):
        projects.append(dict(id=project.pk, name=project.name, **evidence(project)))
    return {"rows": rows, "stages": [{"label": label, "n": counts[key]} for key, label in STAGES],
            "draft_limit": DRAFT_LIMIT, "draft_count": BusinessProductPlan.objects.filter(state="draft").count(),
            "app_paused": jobs.get("agent_app") != "active", "projects": projects, "halted": halted()}


def reconcile():
    """One current internal work item for each approved venture; close superseded work.
    Never changes project/plan state, approves ads or posts externally.
    """
    if halted():
        return 0
    changed = 0
    active_keys = set()
    for o in BusinessOpportunity.objects.select_related("project").exclude(status="dropped"):
        row = snapshot(o)
        if row["stage"] not in ("development", "launch", "marketing", "revenue", "verified"):
            continue
        key = f"hq:pipeline:{o.pk}"
        active_keys.add(key)
        values = dict(role=row["role"], kind="hq", title=(f'{row["stage_label"]}: {o.title}')[:240],
                      detail=row["action"], status=row["status"], priority=2,
                      payload={"opportunity": o.pk, "plan": row["plan_id"], "stage": row["stage"]})
        work, created = BusinessWorkItem.objects.get_or_create(key=key, defaults=values)
        if created:
            changed += 1
        elif any(getattr(work, k) != v for k, v in values.items()):
            # If the owner closed this exact task, do not reopen it until objective stage changes.
            if work.status == "done" and work.payload == values["payload"]:
                continue
            for k, v in values.items():
                setattr(work, k, v)
            work.save(update_fields=[*values.keys(), "updated_at"])
            changed += 1
    changed += BusinessWorkItem.objects.filter(key__startswith="hq:pipeline:").exclude(key__in=active_keys).exclude(status="done").update(
        status="done", detail="사업이 보류되었거나 흐름에서 제외됨", updated_at=timezone.now())
    return changed
