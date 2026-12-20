"""Owner-controlled development tickets; no remote command or paid agent execution."""
import re
from django.db import transaction
from django.utils import timezone
from . import business_planner as planner
from .business_company import halted
from .business_app_intel_models import BusinessDevExecution
from .business_hq_models import BusinessProductPlan

SHA = re.compile(r"[0-9a-f]{40}")
RULES = ("작업 전 작업트리와 GitHub 원본을 확인하고 별도 브랜치를 사용하세요. "
         "기존 기능 보존, 테스트 및 실제 변경 근거를 제출하세요. 지출·실거래·외부 게시·스토어 제출·실서버 배포는 승인 없이 금지.")

def plan_allowed(plan):
    return bool(plan and plan.state in ("approved","building","released") and plan.approved_at and plan.approved_by_id)

def allowed(ticket):
    return (not halted() and ticket.repo == ticket.project.github_repo and planner.REPO_RE.fullmatch(ticket.repo)
            and (not ticket.plan_id or plan_allowed(ticket.plan)))

@transaction.atomic
def reconcile():
    if halted(): return 0
    count=0
    for t in BusinessDevExecution.objects.filter(plan__isnull=False).exclude(state__in=["accepted","cancelled"]).select_related("plan"):
        if not plan_allowed(t.plan):
            t.state="cancelled"; t.save(update_fields=["state","updated_at"])
    for p in BusinessProductPlan.objects.filter(state__in=["approved","building"],approved_at__isnull=False,approved_by__isnull=False,project__isnull=False).select_related("project"):
        if not planner.REPO_RE.fullmatch(p.project.github_repo or ""):continue
        _,created=BusinessDevExecution.objects.get_or_create(key=f"plan:{p.pk}",defaults=dict(project=p.project,plan=p,title=p.title,repo=p.project.github_repo,prompt=(p.prompt_codex or p.prompt_claude)+"\n\n"+RULES))
        count+=int(created)
    return count

def improvement(source_id):
    from .business_app_intel import source_rows
    if halted():return False
    for row in source_rows()["rows"]:
        s=row["source"]
        if s.pk!=source_id or not row["tip"] or not s.project_id or not planner.REPO_RE.fullmatch(s.project.github_repo or ""):continue
        _,created=BusinessDevExecution.objects.get_or_create(key=f"source:{s.pk}:{timezone.localdate()}",defaults=dict(project=s.project,title=f"{s.project.name} · {row['tip']}"[:180],repo=s.project.github_repo,prompt=f"{s.project.name}\n{row['tip']}\n공급사: {s.provider}, 기간 및 원본 지표: {row['stats']}\n집계 누락·환불·정책 제약을 먼저 검증하고 원인과 개선안을 제출하세요.\n{RULES}"))
        return created
    return False

@transaction.atomic
def handoff(ticket,engine):
    if not allowed(ticket) or ticket.state!="ready" or engine not in ("codex","claude"):return False
    ticket.engine=engine;ticket.state="handed";ticket.save(update_fields=["engine","state","updated_at"]);return True

@transaction.atomic
def record(ticket,pr,sha,passed,failed):
    if not allowed(ticket) or ticket.state not in ("handed","qa","blocked"):return False
    if not re.fullmatch(r"[1-9][0-9]{0,9}",str(pr)) or not SHA.fullmatch(sha):return False
    if not all(type(n) is int and 0<=n<=100000 for n in (passed,failed)):return False
    ticket.evidence=dict(pr=int(pr),sha=sha,passed=passed,failed=failed,verified=False)
    ticket.state="qa" if passed and not failed else "blocked"
    ticket.save(update_fields=["state","evidence","updated_at"]);return True

def verify(ticket):
    if not allowed(ticket) or ticket.state not in ("qa","blocked"):return False
    e=ticket.evidence
    try:
        pr=planner._github(f"/repos/{ticket.repo}/pulls/{int(e['pr'])}")
        ok=(pr["head"]["sha"]==e["sha"] and pr["base"]["repo"]["full_name"].lower()==ticket.repo.lower()
            and (pr.get("state")=="open" or pr.get("merged") is True))
    except (planner.GitHubError,KeyError,TypeError,ValueError):ok=False
    # A result can change while the read-only API request is in flight.
    old=dict(e)
    with transaction.atomic():
        t=BusinessDevExecution.objects.select_for_update().get(pk=ticket.pk)
        if t.evidence!=old or t.state not in ("qa","blocked") or not allowed(t):return False
        t.evidence={**old,"verified":bool(ok),"verified_at":timezone.now().isoformat()}
        t.save(update_fields=["evidence","updated_at"])
    return bool(ok)

@transaction.atomic
def accept(ticket):
    if not allowed(ticket) or ticket.state!="qa" or not ticket.evidence.get("verified") or not ticket.evidence.get("passed") or ticket.evidence.get("failed"):return False
    ticket.state="accepted";ticket.save(update_fields=["state","updated_at"]);return True
