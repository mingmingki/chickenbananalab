"""사이트 통계 화면의 숫자 계산.

방문 기록은 13만 줄이 넘는다. 날짜를 SQL 함수로 바꿔 거르면(created_at__date)
SQLite가 모든 줄을 읽어 첫 화면이 7초까지 걸렸다. 시각 범위로 거르고,
날짜별 방문·방문자와 기간 전체 방문자는 한 번 읽어서 함께 센다.
"""
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone

from .models import Post, VisitLog


def post_totals():
    """글 수·조회수·첨부 수를 한 번에 센다. 본문이 커서 글 표를 여러 번 훑으면 느리다."""
    data = Post.objects.aggregate(
        total=Count("id"),
        published=Count("id", filter=Q(is_published=True)),
        views=Sum("views"),
        programs=Count("id", filter=Q(program_file__isnull=False) & ~Q(program_file="")),
        videos=Count("id", filter=Q(video_file__isnull=False) & ~Q(video_file="")),
    )
    data = {key: int(value or 0) for key, value in data.items()}
    data["drafts"] = data["total"] - data["published"]
    return data


def first_visit_date():
    first = VisitLog.objects.filter(is_bot=False).order_by("created_at").values_list("created_at", flat=True).first()
    return timezone.localtime(first).date() if first else None


def visit_stats(start_date, end_date):
    """start_date~end_date(현지 날짜, 둘 다 포함)의 사람 방문.

    돌려주는 값: ({날짜: {"visits": 방문 수, "visitors": 방문자 수}}, 기간 전체 방문자 수)
    """
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(start_date, time.min), tz)
    end = timezone.make_aware(datetime.combine(end_date + timedelta(days=1), time.min), tz)

    visits = Counter()
    visitors = defaultdict(set)
    everyone = set()
    rows = (
        VisitLog.objects.filter(is_bot=False, created_at__gte=start, created_at__lt=end)
        .order_by()
        .values_list("created_at", "visitor_key")
    )
    for created_at, visitor_key in rows.iterator(chunk_size=5000):
        day = timezone.localtime(created_at, tz).date()
        visits[day] += 1
        visitors[day].add(visitor_key)
        everyone.add(visitor_key)

    daily = {day: {"visits": count, "visitors": len(visitors[day])} for day, count in visits.items()}
    return daily, len(everyone)

def admin_home_visit_stats(today):
    """Exact 7/30-day admin totals without transferring individual visit rows.

    Aggregate in the database using timezone-aware date boundaries and indexed
    created_at ranges. The distinct 7/30-day totals count each visitor once,
    independently of the daily counts; bots remain excluded.
    """
    tz = timezone.get_current_timezone()

    def boundary(day):
        return timezone.make_aware(datetime.combine(day, time.min), tz)

    end = boundary(today + timedelta(days=1))
    week_start = today - timedelta(days=6)
    month_start = today - timedelta(days=29)
    people = VisitLog.objects.filter(is_bot=False, created_at__lt=end).order_by()
    week = people.filter(created_at__gte=boundary(week_start))
    aggregations = {"week_visitors": Count("visitor_key", distinct=True)}
    for offset in range(7):
        day = week_start + timedelta(days=offset)
        selected = Q(created_at__gte=boundary(day), created_at__lt=boundary(day + timedelta(days=1)))
        aggregations[f"visits_{offset}"] = Count("pk", filter=selected)
        aggregations[f"visitors_{offset}"] = Count("visitor_key", distinct=True, filter=selected)
    week_result = week.aggregate(**aggregations)
    month_result = people.filter(created_at__gte=boundary(month_start)).aggregate(
        visitors=Count("visitor_key", distinct=True)
    )
    daily = {
        week_start + timedelta(days=offset): {
            "visits": week_result[f"visits_{offset}"],
            "visitors": week_result[f"visitors_{offset}"],
        }
        for offset in range(7) if week_result[f"visits_{offset}"]
    }
    return daily, week_result["week_visitors"], month_result["visitors"]
