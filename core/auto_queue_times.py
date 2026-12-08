"""시간별 자동글 대기열의 '오늘 만든 글' 기준을 한곳에 둡니다.

자동글 명령(run_ai_auto_writer)과 관리 화면이 같은 숫자를 보여 주도록 둘 다 여기서 셉니다.
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from .models import AIAutoKeywordQueue


def local_day_range(now=None):
    local_now = timezone.localtime(now or timezone.now())
    day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return day_start, day_start + timedelta(days=1)


def today_done_q(now=None):
    """오늘 끝난 완료 항목 조건입니다.

    완료 시각(finished_at)이 오늘인 항목을 셉니다. 완료 시각을 남기기 전에
    끝난 항목은 finished_at이 비어 있으므로 오늘 넣은 키워드로 대신 셉니다.
    """
    day_start, day_end = local_day_range(now)
    return Q(status="done") & (
        Q(finished_at__gte=day_start, finished_at__lt=day_end)
        | Q(finished_at__isnull=True, created_at__gte=day_start, created_at__lt=day_end)
    )


def today_done_queryset(now=None):
    return AIAutoKeywordQueue.objects.filter(today_done_q(now))
