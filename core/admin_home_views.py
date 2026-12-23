"""관리 홈: 오늘 확인할 일과 사이트 상태를 한 화면에 모은다.

숫자는 사이트 통계·AI 사용량 화면과 같은 계산을 쓴다. 방문 기록은 13만 줄이 넘으므로
site_stats의 시각 범위 계산만 쓰고, 글 표는 본문을 읽지 않도록 필요한 칸만 고른다.
"""
from datetime import datetime, time, timedelta
import logging

from django.contrib.auth.decorators import user_passes_test
from django.db.models import Count, Q
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.utils import timezone

from . import post_health
from . import site_stats as stats
from .auto_queue_times import today_done_q
from .gemini_usage_views import OPENAI_MODELS
from .models import AIAutoKeywordQueue, AIAutoWriterSetting, GeminiUsageLog, Post

POST_LIST_FIELDS = ("id", "slug", "title", "category", "views", "is_published", "ai_review_passed", "created_at")
FAILURE_WINDOW_DAYS = 7
logger = logging.getLogger(__name__)


def _admin_required(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser)


def _day_start(day):
    return timezone.make_aware(datetime.combine(day, time.min), timezone.get_current_timezone())


def recent_auto_failures(now=None):
    """최근 7일 동안 시간별 자동글에서 떨어진 키워드 수. 예전 실패 기록은 중복 방지에 쓰여 지우지 않는다."""
    since = (now or timezone.now()) - timedelta(days=FAILURE_WINDOW_DAYS)
    return AIAutoKeywordQueue.objects.filter(
        Q(finished_at__gte=since) | Q(finished_at__isnull=True, created_at__gte=since),
        status="failed",
    ).count()


def published_health():
    """공개 글 점검 요약(10분 캐시). 점검이 실패해도 관리 홈은 그대로 연다."""
    try:
        report = post_health.get_report("published")
    except Exception:
        logger.exception("글 점검 요약을 만들지 못했습니다")
        return None
    return {
        "problem_posts": len(report["rows"]),
        "counts": report["counts"],
        "labels": [(key, label) for key, label, _help in post_health.ISSUES],
    }


def ai_month_calls(month_start):
    data = GeminiUsageLog.objects.filter(created_at__gte=month_start).aggregate(
        calls=Count("id"),
        gpt=Count("id", filter=OPENAI_MODELS),
        failures=Count("id", filter=Q(is_success=False)),
    )
    calls = int(data["calls"] or 0)
    gpt = int(data["gpt"] or 0)
    return {"calls": calls, "gpt": gpt, "gemini": calls - gpt, "failures": int(data["failures"] or 0)}


def todo_items(setting, waiting, failures, review_passed, ai_failures_today, health=None):
    items = []
    auto_url = reverse("ai_auto_writer_manage")
    if not setting.is_enabled:
        detail = f"대기 키워드 {waiting:,}개" if waiting else "대기 키워드 없음"
        if setting.last_run_at:
            last_run = timezone.localtime(setting.last_run_at)
            detail += f" · 마지막 실행 {last_run.month}월 {last_run.day}일"
        items.append({
            "tone": "warn",
            "title": "시간별 자동글이 꺼져 있습니다",
            "detail": detail,
            "url": auto_url,
            "action": "자동글 설정",
        })
    elif not waiting:
        items.append({
            "tone": "warn",
            "title": "자동글 대기 키워드가 비었습니다",
            "detail": "오늘의 추천키워드를 가져와야 다음 글을 만듭니다.",
            "url": auto_url,
            "action": "키워드 채우기",
        })
    if review_passed:
        items.append({
            "tone": "info",
            "title": f"검토 통과 초안 {review_passed:,}개",
            "detail": "가치 검토를 통과한 비공개 글입니다. 공개할지 확인해 주세요.",
            "url": reverse("admin_dashboard") + "?status=review_passed",
            "action": "초안 보기",
        })
    if failures:
        items.append({
            "tone": "muted",
            "title": f"최근 {FAILURE_WINDOW_DAYS}일 자동글 실패 {failures:,}건",
            "detail": "품질·가치 검토에서 떨어진 키워드와 이유를 볼 수 있습니다.",
            "url": auto_url + "#failed",
            "action": "이유 보기",
        })
    if health and health.get("problem_posts"):
        broken = health["counts"].get("broken_image", 0) + health["counts"].get("broken_link", 0)
        top = [
            f"{label} {health['counts'][key]}"
            for key, label in health["labels"]
            if health["counts"].get(key)
        ][:3]
        items.append({
            "tone": "warn" if broken else "info",
            "title": f"공개 글 {health['problem_posts']:,}개에 손볼 곳이 있습니다",
            "detail": " · ".join(top),
            "url": reverse("post_health"),
            "action": "글 점검",
        })
    if ai_failures_today:
        items.append({
            "tone": "warn",
            "title": f"오늘 AI 호출 실패 {ai_failures_today:,}회",
            "detail": "어떤 기능에서 실패했는지 AI 사용량에서 확인합니다.",
            "url": reverse("gemini_usage_dashboard") + "?days=7&status=failed",
            "action": "실패 기록",
        })
    return items


@never_cache
@user_passes_test(_admin_required)
def admin_home(request):
    now = timezone.localtime()
    today = now.date()
    today_start = _day_start(today)
    month_start = _day_start(today.replace(day=1))

    week_daily, week_visitors, month_visitors = stats.admin_home_visit_stats(today)
    today_counts = week_daily.get(today, {"visits": 0, "visitors": 0})

    week_rows = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        counts = week_daily.get(day, {"visits": 0, "visitors": 0})
        week_rows.append({"day": day, "visits": counts["visits"], "visitors": counts["visitors"], "is_today": day == today})
    top = max([row["visits"] for row in week_rows] + [1])
    for row in week_rows:
        row["percent"] = max(2, round(row["visits"] * 100 / top)) if row["visits"] else 0

    totals = stats.post_totals()
    setting = AIAutoWriterSetting.load()
    queue = auto_writer_counts()
    waiting = queue["waiting"]
    failures = queue["failed_recent"]
    review_passed = Post.objects.filter(is_published=False, ai_review_passed=True).count()
    ai_month = ai_month_calls(month_start)
    ai_failures_today = GeminiUsageLog.objects.filter(created_at__gte=today_start, is_success=False).count()

    # Only the video studio / explicit legacy view needs the public-site shell.
    open_video_choice = request.GET.get("video") == "1"
    full_shell = open_video_choice or request.GET.get("full") == "1"
    return render(request, "core/admin_home.html", {
        "admin_home_base": "core/base.html" if full_shell else "core/admin_home_fast_base.html",
        "admin_home_fast_shell": not full_shell,
        "open_video_choice": open_video_choice,
        "today": today,
        "now": now,
        "today_visits": today_counts["visits"],
        "today_visitors": today_counts["visitors"],
        "week_visitors": week_visitors,
        "month_visitors": month_visitors,
        "week_rows": week_rows,
        "totals": totals,
        "ai_month": ai_month,
        "auto_setting": setting,
        "auto_waiting": waiting,
        "auto_done_today": queue["done_today"],
        "todo_items": todo_items(setting, waiting, failures, review_passed, ai_failures_today, published_health()),
        "top_posts": Post.objects.filter(is_published=True).only(*POST_LIST_FIELDS).order_by("-views", "-created_at")[:5],
        "recent_posts": Post.objects.only(*POST_LIST_FIELDS).order_by("-created_at")[:6],
    })


def _provider_label(model_name):
    return "GPT" if str(model_name or "").lower().startswith("gpt") else "Gemini"


def auto_writer_stages(setting):
    """시간별 자동글 한 편이 거치는 단계와, 서버 설정으로 정해진 각 단계의 AI 모델."""
    from . import ai_writer, auto_post_quality, gpt_ai, post_body_ai

    body_model = post_body_ai.POST_BODY_MODEL
    body_note = "블로그용 GPT 키로 씁니다" if post_body_ai.is_configured() else "블로그용 GPT 키가 없어 쓰지 못합니다"

    image_count = int(getattr(setting, "image_count", 0) or 0)
    pictures = []
    if setting.make_thumbnail:
        pictures.append("썸네일")
    if image_count:
        pictures.append(f"본문 {image_count}장")
    image_note = " + ".join(pictures) + " · 검토를 통과한 뒤에만 만듭니다" if pictures else "지금 설정으로는 만들지 않습니다"

    stages = [
        ("최근 이슈 조회", "웹 검색 출처가 붙은 답만 씁니다 · 검색 1번", ai_writer.RECENT_ISSUE_MODEL),
        ("본문 작성", body_note, body_model),
        ("팩트체크", "근거 자료와 본문을 비교합니다", ai_writer.TEXT_MODEL),
        ("가치 검토", f"10점 중 {auto_post_quality.VALUE_PASS_SCORE}점 이상만 저장합니다", auto_post_quality.REVIEW_MODEL),
        ("사진", f"{image_note} · {gpt_ai.IMAGE_QUALITY} 화질 {gpt_ai.IMAGE_SIZE}", ai_writer.IMAGE_MODEL),
    ]
    return [
        {"step": index, "title": title, "note": note, "model": model, "provider": _provider_label(model)}
        for index, (title, note, model) in enumerate(stages, start=1)
    ]


def auto_writer_counts(now=None):
    now = now or timezone.now()
    data = AIAutoKeywordQueue.objects.aggregate(
        waiting=Count("id", filter=Q(status="waiting")),
        done=Count("id", filter=Q(status="done")),
        failed=Count("id", filter=Q(status="failed")),
        done_today=Count("id", filter=today_done_q(now)),
    )
    data = {key: int(value or 0) for key, value in data.items()}
    data["failed_recent"] = recent_auto_failures(now)
    return data
