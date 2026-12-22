"""Allowlisted read-only handlers and a database-coordinated scheduler.

No subprocesses, URLs, provider clients, prompts, or user-supplied handler paths.
Claims have no automatic expiry: a slow/live worker must never be overlapped.
"""
from datetime import datetime, time, timedelta
import uuid

from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import Lower, Trim
from django.utils import timezone

from .models import AIAutoKeywordQueue, BusinessJob, BusinessJobRun, Post


def content_inventory():
    data = Post.objects.aggregate(posts=Count("pk"), published=Count("pk", filter=Q(is_published=True)), drafts=Count("pk", filter=Q(is_published=False)))
    data["queue"] = {status: AIAutoKeywordQueue.objects.filter(status=status).count()
                     for status in ("waiting", "processing", "done", "failed")}
    return data


def _duplicate_groups(queryset, field):
    # Count exact lower/trim-normalized metadata groups; never store raw text.
    return (queryset.annotate(normalized=Lower(Trim(field))).exclude(normalized="")
            .values("normalized").annotate(n=Count("pk")).filter(n__gt=1).count())


def duplicate_quality():
    return {
        "duplicate_title_groups": _duplicate_groups(Post.objects.all(), "title"),
        "duplicate_keyword_groups": _duplicate_groups(AIAutoKeywordQueue.objects.all(), "keyword"),
        "missing_title": Post.objects.annotate(value=Trim("title")).filter(value="").count(),
        "missing_summary": Post.objects.annotate(value=Trim("summary")).filter(value="").count(),
        "missing_description": Post.objects.annotate(value=Trim("meta_description")).filter(value="").count(),
        "review_failed": Post.objects.filter(ai_review_passed=False).count(),
        "stale_processing": AIAutoKeywordQueue.objects.filter(status="processing").filter(
            Q(started_at__lt=timezone.now() - timedelta(hours=1)) |
            Q(started_at__isnull=True, created_at__lt=timezone.now() - timedelta(hours=1))).count(),
    }


from .business_company import HANDLERS as COMPANY_HANDLERS
HANDLERS = {"content_inventory": content_inventory, "duplicate_quality": duplicate_quality, **COMPANY_HANDLERS}


def day_bounds(now):
    day = timezone.localtime(now).date()
    zone = timezone.get_current_timezone()
    return (timezone.make_aware(datetime.combine(day, time.min), zone),
            timezone.make_aware(datetime.combine(day + timedelta(days=1), time.min), zone))


def _at_limit(job, now):
    start, end = day_bounds(now)
    return BusinessJobRun.objects.filter(job=job, started_at__gte=start, started_at__lt=end).count() >= job.daily_limit


@transaction.atomic
def request_run(job_id, *, user=None, now=None):
    now = now or timezone.now()
    # First statement is a write: serializes SQLite and locks this row on PG.
    if not BusinessJob.objects.filter(pk=job_id).update(updated_at=now):
        return "NOT_FOUND"
    job = BusinessJob.objects.get(pk=job_id)
    if job.key not in HANDLERS:
        return "HANDLER_NOT_ALLOWED"
    if _halted():
        return "HALTED"
    if job.claim_token:
        return "RUNNING"
    if job.run_requested:
        return "ALREADY_PENDING"
    if _at_limit(job, now):
        return "DAILY_LIMIT"
    if job.retry_attempt and job.next_run_at and job.next_run_at > now:
        return "BACKOFF"
    BusinessJob.objects.filter(pk=job_id).update(run_requested=True, requested_by=user, next_run_at=now)
    return "QUEUED"


@transaction.atomic
def set_paused(job_id, paused, *, now=None):
    now = now or timezone.now()
    if not BusinessJob.objects.filter(pk=job_id).update(updated_at=now):
        return "NOT_FOUND"
    job = BusinessJob.objects.get(pk=job_id)
    if job.key not in HANDLERS:
        return "HANDLER_NOT_ALLOWED"
    if paused:
        BusinessJob.objects.filter(pk=job_id).update(state="paused", run_requested=False, requested_by=None, next_run_at=None, retry_attempt=0)
    elif job.state != "active":
        BusinessJob.objects.filter(pk=job_id).update(state="active", next_run_at=now, retry_attempt=0)
    return "UPDATED"


@transaction.atomic
def claim(job_id, *, now=None):
    now = now or timezone.now()
    token = uuid.uuid4()
    due = Q(run_requested=True) | Q(state="active", next_run_at__lte=now)
    # Conditional UPDATE wins the claim before any mutable state is read.
    if not BusinessJob.objects.filter(due, pk=job_id, claim_token__isnull=True).update(claim_token=token, claimed_at=now, updated_at=now):
        return None
    job = BusinessJob.objects.get(pk=job_id)
    if _at_limit(job, now):
        BusinessJob.objects.filter(pk=job_id, claim_token=token).update(
            claim_token=None, claimed_at=None, run_requested=False, requested_by=None,
            next_run_at=day_bounds(now)[1] if job.state == "active" else None)
        return None
    run = BusinessJobRun.objects.create(
        job=job, token=token, started_at=now, attempt=job.retry_attempt + 1,
        trigger="manual" if job.run_requested else "schedule", requested_by=job.requested_by if job.run_requested else None)
    BusinessJob.objects.filter(pk=job_id).update(run_requested=False, requested_by=None, last_run_at=now)
    return run


def execute(run, *, now=None):
    """Only the worker that received this newly claimed run calls this once."""
    job = run.job
    result, error = {}, ""
    handler = HANDLERS.get(job.key)
    if handler is None:
        error = "HANDLER_NOT_ALLOWED"
    else:
        try:
            result = handler()
        except Exception:
            # Exception text/tracebacks can contain secrets/content. Store code only.
            error = "HANDLER_ERROR"
    finished = now or timezone.now()
    with transaction.atomic():
        # Coordinate completion with pause/resume and retain claim until commit.
        if not BusinessJob.objects.filter(pk=job.pk, claim_token=run.token).update(updated_at=finished):
            return
        job = BusinessJob.objects.get(pk=job.pk)
        retry = bool(error and error != "HANDLER_NOT_ALLOWED" and run.attempt < min(job.max_attempts, 3))
        if error == "HANDLER_NOT_ALLOWED":
            job.state = "paused"
        if job.state == "active":
            delay = timedelta(seconds=60 * (2 ** (run.attempt - 1))) if retry else timedelta(minutes=job.interval_minutes)
            next_run = finished + delay
            if _at_limit(job, finished):
                next_run = max(next_run, day_bounds(finished)[1])
        else:
            next_run = None
        BusinessJobRun.objects.filter(pk=run.pk, status="running").update(
            status="failed" if error else "succeeded", finished_at=finished,
            result=result, error_code=error,
            summary=("허용되지 않은 작업으로 차단했습니다." if error == "HANDLER_NOT_ALLOWED" else
                     "내부 점검에 실패했습니다. 오류 코드와 재시도 시각을 확인하세요." if error else
                     "업무 배정·협업 기록을 갱신했습니다. 외부 쓰기 작업은 실행하지 않았습니다." if job.key.startswith("agent_") else
                     "현재 DB의 메타데이터를 점검했습니다. 콘텐츠와 작성기 큐는 변경하지 않았습니다."))
        BusinessJob.objects.filter(pk=job.pk, claim_token=run.token).update(
            state=job.state, claim_token=None, claimed_at=None, next_run_at=next_run,
            retry_attempt=run.attempt if retry and job.state == "active" else 0)


def _halted():
    from .business_company import halted
    return halted()


def tick(*, now=None):
    """전체 긴급 중지 중에는 예약·수동 요청 모두 꺼내지 않는다. 요청은 재개 후 처리된다.
    다만 성장 엔진의 '측정'(사이트 안 방문·클릭 기록만 읽음)은 2시간마다 계속해 화면 숫자가 멈추지 않게 한다."""
    if _halted():
        try:
            from .growth_loop import measure_if_stale
            measure_if_stale(now)
        except Exception:
            pass
        return 0
    count = 0
    due = Q(run_requested=True) | Q(state="active", next_run_at__lte=now or timezone.now())
    ids = list(BusinessJob.objects.filter(due, claim_token__isnull=True).values_list("pk", flat=True))
    for job_id in ids:
        run = claim(job_id, now=now)
        if run is not None:
            execute(run, now=now)
            count += 1
    return count
