"""자동글 생성 페이지(/dashboard/ai-post/).

2026-12-08 사용자 요청("시간별자동글쓰기랑 자동글쓰기랑 기준은 동일하게 맞추고 디벨롭을 하자"):
예전 자동글 생성 팝업은 키워드 글자만 넘겨서, 추천 키워드를 골라도 기사 출처·기술 의견 방향이
빠지고 검토 기준도 시간별 자동글과 달랐다. 이 페이지는 시간별 자동글의 대기열을 그대로 보여 주고,
고른 주제를 같은 명령(run_ai_auto_writer --items)으로 지금 쓴다. 직접 적은 주제도 대기열에 넣어
같은 단계(지시문 → 본문 → 팩트체크 → 가치 검토 → 사진)를 거친다. 한국어만 쓴다.
"""

import json
import re
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from . import auto_writer_runs
from .admin_home_views import _admin_required, auto_writer_stages
from .auto_post_quality import (
    MANUAL_REASON,
    VALUE_PASS_SCORE,
    is_evergreen,
    is_manual,
    opinion_direction,
    topic_angle,
)
from .cbl_category_policy import CBL_PUBLIC_CATEGORY_CHOICES
from .keyword_dedupe import is_duplicate_candidate
from .models import AIAutoKeywordQueue, AIAutoWriterSetting, Post
from .management.commands.run_ai_auto_writer import STALE_PROCESSING_MINUTES

MAX_PER_RUN = 5
MAX_REQUEST_CHARS = 1000
CATEGORY_LABELS = dict(CBL_PUBLIC_CATEGORY_CHOICES)
_MONTHLY_RE = re.compile(r"네이버 월 검색 ([\d,]+)회")
STATUS_LABELS = {
    "waiting": "차례 기다리는 중",
    "processing": "쓰는 중",
    "done": "저장함",
    "failed": "저장 안 함",
}


def _context_data(item):
    try:
        data = json.loads(item.news_context or "{}")
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def describe_item(item):
    """대기열 항목을 카드 한 장에 보일 내용으로 바꾼다."""
    reason = str(item.reason or "")
    parts = [part.strip() for part in reason.split(" · ")]
    monthly = _MONTHLY_RE.search(reason)
    if opinion_direction(reason):
        kind, kind_label = "commentary", "기술 해설"
    elif is_manual(reason):
        kind, kind_label = "manual", "직접 정한 주제"
    elif is_evergreen(reason):
        kind, kind_label = "guide", "실무 가이드"
    else:
        kind, kind_label = "issue", "이슈"

    if reason.startswith("뉴스 이슈") and len(parts) >= 3:
        source_text = f"{parts[1]} · {parts[2]}"
    elif reason.startswith("웹 검색 이슈") and len(parts) >= 2:
        source_text = f"웹 검색 · {parts[1]}"
    elif kind == "guide":
        source_text = "네이버에서 꾸준히 찾는 주제"
    else:
        source_text = ""
    return {
        "id": item.pk,
        "keyword": item.keyword,
        "category": item.category,
        "category_label": CATEGORY_LABELS.get(item.category, item.category),
        "kind": kind,
        "kind_label": kind_label,
        "angle": topic_angle(reason),
        "source_text": source_text,
        "source_url": str(_context_data(item).get("source_url") or ""),
        "monthly": monthly.group(1) if monthly else "",
    }


def run_rows(item_ids):
    items = AIAutoKeywordQueue.objects.filter(pk__in=item_ids).select_related("generated_post")
    by_id = {item.pk: item for item in items}
    rows = []
    for item_id in item_ids:
        item = by_id.get(item_id)
        if item is None:
            continue
        post = item.generated_post if item.status == "done" else None
        note = ""
        if item.status == "failed":
            note = str(item.error_message or "").replace("품질 기준 미달로 저장하지 않았습니다: ", "")[:160]
        elif post is not None and not post.ai_review_passed:
            note = "가치 검토가 끝나지 않아 공개 전에 다시 검토해요."
        rows.append({
            "id": item.pk,
            "keyword": item.keyword,
            "status": item.status,
            "label": STATUS_LABELS.get(item.status, item.status),
            "note": note,
            "post_title": post.title if post else "",
            "post_url": reverse("post_update", args=[post.pk]) if post else "",
            "review_passed": bool(post and post.ai_review_passed),
        })
    return rows


def current_run():
    """지금 돌거나 하루 안에 끝난 작업. 없으면 None."""
    data = auto_writer_runs.read()
    started = auto_writer_runs.started_at(data) if data else None
    if not started or timezone.now() - started > timedelta(days=1):
        return None
    run = {
        "kind": data.get("kind", ""),
        "running": auto_writer_runs.is_running(data),
        "started": timezone.localtime(started),
        "message": data.get("message", ""),
        "ok": data.get("ok", True),
        "item_ids": [int(item_id) for item_id in data.get("item_ids", [])],
    }
    run["rows"] = run_rows(run["item_ids"]) if run["kind"] == auto_writer_runs.KIND_WRITE else []
    return run


def is_busy():
    # 서버가 멈춰 processing에 남은 항목(1시간 넘게)은 시간별 실행이 되돌리므로 막지 않는다.
    recent = timezone.now() - timedelta(minutes=STALE_PROCESSING_MINUTES)
    return auto_writer_runs.is_running() or AIAutoKeywordQueue.objects.filter(
        status="processing", started_at__gte=recent,
    ).exists()


def topic_groups(exclude_ids=()):
    waiting = list(
        AIAutoKeywordQueue.objects.filter(status="waiting")
        .exclude(pk__in=list(exclude_ids))
        .order_by("order", "created_at")
    )
    groups = {category: [] for category, _label in CBL_PUBLIC_CATEGORY_CHOICES}
    for item in waiting:
        groups.setdefault(item.category, []).append(describe_item(item))
    newest = max((item.created_at for item in waiting), default=None)
    return (
        [
            {"category": category, "label": CATEGORY_LABELS.get(category, category), "items": items}
            for category, items in groups.items()
            if items
        ],
        len(waiting),
        timezone.localtime(newest).date() if newest else None,
    )


def _start_refill(request):
    auto_writer_runs.start(auto_writer_runs.KIND_REFILL)
    messages.success(request, "오늘 추천을 새로 받는 중이에요. 1분쯤 걸려요.")
    return redirect("ai_post_page")


def _start_write(request):
    selected = []
    for value in request.POST.getlist("queue_ids"):
        if str(value).isdigit() and int(value) not in selected:
            selected.append(int(value))
    typed = []
    for line in str(request.POST.get("manual_keywords", "")).splitlines():
        line = " ".join(line.split())[:120]
        if line and line not in typed:
            typed.append(line)
    category = str(request.POST.get("manual_category", ""))
    owner_text = str(request.POST.get("owner_request", "")).strip()[:MAX_REQUEST_CHARS]

    if not selected and not typed:
        messages.error(request, "쓸 주제를 1개 이상 고르거나 적어 주세요.")
        return redirect("ai_post_page")
    if len(selected) + len(typed) > MAX_PER_RUN:
        messages.error(request, f"한 번에 {MAX_PER_RUN}편까지 쓸 수 있어요. 지금 {len(selected) + len(typed)}편이에요.")
        return redirect("ai_post_page")
    if typed and category not in CATEGORY_LABELS:
        messages.error(request, "직접 정한 주제의 카테고리를 골라 주세요.")
        return redirect("ai_post_page")

    items = {item.pk: item for item in AIAutoKeywordQueue.objects.filter(pk__in=selected, status="waiting")}
    if len(items) != len(selected):
        messages.error(request, "고른 주제 가운데 이미 쓰였거나 바뀐 것이 있어요. 목록을 다시 확인해 주세요.")
        return redirect("ai_post_page")

    # 직접 정한 주제도 이미 쓴 글과 겹치면 가치 검토에서 떨어지므로 미리 알린다.
    existing = [{"keyword": title, "source_url": ""} for title in Post.objects.values_list("title", flat=True)]
    existing += [{"keyword": keyword, "source_url": ""} for keyword in AIAutoKeywordQueue.objects.filter(status="waiting").values_list("keyword", flat=True)]
    for keyword in typed:
        if is_duplicate_candidate({"keyword": keyword, "source_url": ""}, existing):
            messages.error(request, f"'{keyword}'와 비슷한 글이나 대기 주제가 이미 있어요. 다른 주제로 적어 주세요.")
            return redirect("ai_post_page")

    run_ids = list(selected)
    created_ids = []
    if owner_text:
        for item in items.values():
            data = _context_data(item)
            data["owner_request"] = owner_text
            item.news_context = json.dumps(data, ensure_ascii=False)
            item.save(update_fields=["news_context"])
    first_order = AIAutoKeywordQueue.objects.order_by("order").values_list("order", flat=True).first() or 0
    for index, keyword in enumerate(typed):
        context = {"keyword": keyword, "reason": MANUAL_REASON}
        if owner_text:
            context["owner_request"] = owner_text
        created = AIAutoKeywordQueue.objects.create(
            category=category,
            keyword=keyword,
            reason=MANUAL_REASON,
            news_context=json.dumps(context, ensure_ascii=False),
            status="waiting",
            # order는 0 이상만 된다(PositiveIntegerField). 운영 대기열은 0부터라 앞에 끼울 자리가 없으면 0.
            order=max(0, first_order - len(typed) + index),
        )
        run_ids.append(created.pk)
        created_ids.append(created.pk)

    try:
        auto_writer_runs.start(auto_writer_runs.KIND_WRITE, run_ids)
    except Exception:
        # 시작하지 못한 직접 입력 주제가 대기열에 남아 나중에 시간별 실행이 쓰지 않게 한다.
        AIAutoKeywordQueue.objects.filter(pk__in=created_ids, status="waiting").delete()
        raise
    messages.success(request, f"{len(run_ids)}편 쓰기를 시작했어요. 1편에 1분 안팎 걸려요.")
    return redirect("ai_post_page")


@user_passes_test(_admin_required)
def ai_post_page(request):
    if request.method == "POST":
        if is_busy():
            messages.error(request, "지금 다른 자동글을 쓰거나 추천을 받는 중이에요. 끝난 뒤에 다시 시작해 주세요.")
            return redirect("ai_post_page")
        try:
            if request.POST.get("action") == "refill":
                return _start_refill(request)
            return _start_write(request)
        except Exception as error:
            messages.error(request, f"작업을 시작하지 못했어요: {type(error).__name__}")
            return redirect("ai_post_page")

    run = current_run()
    groups, total, list_day = topic_groups(exclude_ids=run["item_ids"] if run and run["running"] else ())
    setting = AIAutoWriterSetting.load()
    return render(request, "core/ai_post_page.html", {
        "run": run,
        "busy": is_busy(),
        "groups": groups,
        "total": total,
        "list_day": list_day,
        "stale": bool(list_day and list_day != timezone.localdate()),
        "setting": setting,
        "stages": auto_writer_stages(setting),
        "pass_score": VALUE_PASS_SCORE,
        "categories": CBL_PUBLIC_CATEGORY_CHOICES,
        "max_per_run": MAX_PER_RUN,
    })


@user_passes_test(_admin_required)
def ai_post_status(request):
    run = current_run()
    if run is None:
        return JsonResponse({"running": False, "kind": "", "rows": []})
    return JsonResponse({
        "running": run["running"],
        "kind": run["kind"],
        "message": run["message"],
        "rows": run["rows"],
    })
