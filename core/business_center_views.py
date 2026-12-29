"""Staff operations UI. Requests queue work; web requests never run a handler."""
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from .admin_home_views import _admin_required
from .auto_queue_times import today_done_q
from . import business_flow, business_jobs, trade_revenue, business_site_metrics, business_company
from .business_company_models import ROLES, BusinessWorkItem
from . import business_org
from .models import AIAutoKeywordQueue, AIAutoWriterSetting, BusinessJob, BusinessJobRun, GeminiUsageLog, Post, TradeRevenueSnapshot

RESULT_LABELS = {
    "work_created": "신규 업무", "handoffs": "인수인계", "closed": "자동으로 닫음", "drafts_queued": "맡긴 초안", "open_tasks": "미완료 업무",
    "learning_topics": "학습 주제 표본 그룹", "learning_channels": "성과 수집 채널", "approval_tasks": "승인 대기", "blocked_tasks": "자료 필요", "budget_reserved_krw": "예산 예약 KRW", "feed_fresh": "거래 피드 최신",
    "posts": "전체 콘텐츠", "published": "공개", "drafts": "초안",
    "duplicate_title_groups": "중복 제목 그룹", "duplicate_keyword_groups": "중복 키워드 그룹",
    "missing_title": "제목 누락", "missing_summary": "요약 누락",
    "missing_description": "검색 설명 누락", "review_failed": "기존 AI 검토 미통과",
    "stale_processing": "1시간 이상 처리 중",
    "research_requests": "공개 조사 요청", "research_ok": "조사 성공", "opportunities_scored": "사업 평가",
    "plans_created": "MVP 기획서", "ai_reviews": "AI 보강", "github_checked": "GitHub 확인", "kits_built": "마케팅 묶음",
    "revenue_tips": "수익 개선안", "priorities": "우선순위", "assigned": "새 배정",
}
JOB_DETAIL = {
    "content_inventory": "공개 글·초안과 작성기 큐 상태를 집계합니다.",
    "duplicate_quality": "중복 제목·키워드, 누락 메타데이터와 지연 큐를 점검합니다.",
}
QUEUE_LABELS = {"waiting": "대기", "processing": "처리 중", "done": "완료", "failed": "실패"}


def task_page(request):
    """업무함: 상태와 담당으로 거르고 20건씩 넘긴다."""
    show = "done" if request.GET.get("tasks") == "done" else "open"
    role = request.GET.get("role", "")
    role = role if role in dict(ROLES) else ""
    rows = BusinessWorkItem.objects.filter(status="done").order_by("-updated_at", "-id") if show == "done" else BusinessWorkItem.objects.exclude(status="done")
    specialist = request.GET.get("specialist", "")
    specialist = specialist if specialist in business_org.LABELS else ""
    # A specific desk determines its parent role, avoiding contradictory filters.
    if specialist:
        role = business_org.DESK_ROLES[specialist]
    rows = business_org.with_desk(rows)
    if role:
        rows = rows.filter(role=role)
    if specialist:
        rows = rows.filter(specialist_key=specialist)
    page = Paginator(rows, 20).get_page(request.GET.get("tpage"))
    for work in page:
        work.specialist_label = business_org.LABELS.get(work.specialist_key, work.get_role_display())
    return {"task_show": show, "task_role": role, "task_roles": ROLES, "task_specialist": specialist,
            "task_specialists": business_org.specialist_choices(), "company_tasks": page}


@never_cache
@user_passes_test(_admin_required)
@require_GET
def business_center(request):
    now = timezone.now()
    start, end = business_jobs.day_bounds(now)
    queue = dict(AIAutoKeywordQueue.objects.values_list("status").annotate(n=Count("pk")))
    definitions = list(BusinessJob.objects.all())
    for job in definitions:
        job.allowed = job.key in business_jobs.HANDLERS
        job.detail = JOB_DETAIL.get(job.key, "")
        job.today_runs = job.runs.filter(started_at__gte=start, started_at__lt=end).count()
        job.latest = job.runs.first()
    page = Paginator(BusinessJobRun.objects.select_related("job", "requested_by"), 20).get_page(request.GET.get("page"))
    for run in page:
        run.metrics = [(label, run.result[key]) for key, label in RESULT_LABELS.items() if key in run.result]
        run.queue_metrics = [(label, run.result.get("queue", {}).get(key, 0)) for key, label in QUEUE_LABELS.items()] if "queue" in run.result else []
        run.duration = round((run.finished_at - run.started_at).total_seconds(), 2) if run.finished_at else None
    latest_trade = TradeRevenueSnapshot.objects.first()
    main_metrics = business_site_metrics.main_site_metrics(start, end)
    blog_metrics = business_site_metrics.blog_site_metrics(timezone.localdate(now))
    company = business_company.dashboard(definitions)
    from .business_ops import context
    ops = context(definitions)
    from .business_catalog_autonomy import performance
    ops["ops_catalog"] = performance(now)
    desks = business_org.board()
    for agent in company["company_roster"]:
        agent["performance"]=ops["ops_agent_metrics"].get(agent["key"],{})
        agent["specialists"]=desks.get(agent["key"], [])
    company["specialist_total"] = len(business_org.LABELS)
    return render(request, "core/business_center.html", {
        "revenue_known": any(total["revenue"] is not None for total in company["finance_totals"]),
        "trade": trade_revenue.display(latest_trade.payload if latest_trade else None),
        "trade_empty_labels": ["오늘 실현 순손익 (KST)", "이번 달 실현 순손익 (KST)", "누적 실현 순손익"],
        # 담당자 작업은 위쪽 조직 카드에 있으므로 여기에는 내부 점검만 보인다.
        "now": now, "jobs": [job for job in definitions if not job.key.startswith("agent_")], "history": page,
        **company, **ops, **task_page(request),
        "flow_summary": business_flow.summary(now), "flow_actions": business_flow.today_actions(now, limit=5),
        "sites": [
            {"domain": "www.abchickend.com", "icon": "A", "detail": "ABCHICKEND 메인 DB", "metrics": main_metrics},
            {"domain": "abchickendblog.com", "icon": "B", "detail": "ABCHICKENDBLOG 독립 DB", "metrics": blog_metrics},
            {"domain": "www.chickenbananalab.com", "icon": "C", "detail": "메인 도메인 별칭 · 중복 합산하지 않음", "alias": True},
        ],
        "totals": main_metrics, "blog_metrics": blog_metrics,
        "queue_rows": [{"label": label, "count": queue.get(key, 0), "key": key} for key, label in QUEUE_LABELS.items()],
        "writer_setting": AIAutoWriterSetting.objects.filter(pk=1).first(),
        "writer_done_today": AIAutoKeywordQueue.objects.filter(today_done_q(now)).count(),
        "ai_today": GeminiUsageLog.objects.filter(created_at__gte=start, created_at__lt=end).aggregate(calls=Count("pk"), failures=Count("pk", filter=Q(is_success=False)), tokens=Sum("total_tokens")),
    })


@never_cache
@user_passes_test(_admin_required)
@require_POST
@csrf_protect
def business_job_action(request, pk):
    action = request.POST.get("action")
    if action not in {"run", "pause", "resume"}:
        return HttpResponseBadRequest("허용되지 않은 작업입니다.")
    get_object_or_404(BusinessJob, pk=pk)
    if action == "run":
        code = business_jobs.request_run(pk, user=request.user)
    else:
        code = business_jobs.set_paused(pk, action == "pause")
    labels = {
        "QUEUED": "내부 점검을 요청했습니다. worker가 실행하며 예약 상태는 유지됩니다.",
        "UPDATED": "예약 상태를 변경했습니다. 진행 중인 점검은 완료 후 종료됩니다.",
        "RUNNING": "이미 실행 중입니다. 중복 실행하지 않습니다.",
        "ALREADY_PENDING": "이미 실행 대기 중입니다.",
        "DAILY_LIMIT": "오늘 실행 한도에 도달했습니다. 재시도와 수동 실행도 한도에 포함됩니다.",
        "BACKOFF": "재시도 대기 중입니다. 다음 실행 시각까지 기다려 주세요.",
        "HANDLER_NOT_ALLOWED": "이 작업은 실행 허용 목록에 없습니다.",
        "HALTED": "전체 긴급 중지 중입니다. 자율 운영에서 재개한 뒤 요청하세요.",
        "NOT_FOUND": "작업을 찾을 수 없습니다.",
    }
    if code in {"QUEUED", "UPDATED"}:
        messages.success(request, labels[code])
    else:
        messages.warning(request, labels[code])
    return redirect("business_center")
