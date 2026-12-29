"""로그인한 회원이 웹 프로그램(CUT, DRAWING)을 쓸 수 있는지 정하는 한 곳.

지금은 모두 무료다(settings.PROGRAM_PLANS = {"cut": "free", ...}).
나중에 값을 "trial" 로 바꾸면 처음 쓴 날부터 TRIAL_DAYS 일은 무료, 그 뒤에는
paid_until 이 남아 있는 사람만 쓴다. 무료이던 때부터 쓰던 사람의 한 달은
settings.PROGRAM_TRIAL_FROM 에 적은 날부터 센다. 결제 기능은 아직 없다.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.conf import settings
from django.db import IntegrityError
from django.utils import timezone

from .program_models import ProgramMember

TRIAL_DAYS = 30
SEEN_EVERY = timedelta(hours=1)


@dataclass(frozen=True)
class Access:
    allowed: bool
    plan: str            # "free", "trial", "paid", "ended", "none"
    until: datetime = None

    @property
    def days_left(self):
        if not self.until:
            return None
        return max(0, -(-(self.until - timezone.now()).total_seconds() // 86400))


def plan_of(program):
    return getattr(settings, "PROGRAM_PLANS", {}).get(program, "free")


def _trial_from(program):
    day = getattr(settings, "PROGRAM_TRIAL_FROM", {}).get(program)
    return timezone.make_aware(datetime.strptime(day, "%Y-%m-%d")) if day else None


def remember(user, program):
    """처음 쓴 날과 마지막으로 쓴 때를 적어 둔다."""
    now = timezone.now()
    try:
        member, _ = ProgramMember.objects.get_or_create(
            user=user, program=program, defaults={"started": now, "seen": now})
    except IntegrityError:
        member = ProgramMember.objects.get(user=user, program=program)
    if now - member.seen > SEEN_EVERY:
        member.seen = now
        member.save(update_fields=["seen"])
    return member


def access(user, program, using=True):
    """이 회원이 지금 이 프로그램을 쓸 수 있는가. using=False 는 묻기만 하고 쓴 날을 적지 않는다."""
    if not user.is_authenticated:
        return Access(False, "none")
    member = remember(user, program) if using else ProgramMember.objects.filter(user=user, program=program).first()
    if plan_of(program) != "trial" or user.is_staff:
        return Access(True, "free")
    if member is None:
        return Access(True, "trial")
    now = timezone.now()
    if member.paid_until and member.paid_until > now:
        return Access(True, "paid", member.paid_until)
    start = member.started
    counted = _trial_from(program)
    if counted and counted > start:
        start = counted
    end = start + timedelta(days=TRIAL_DAYS)
    return Access(end > now, "trial" if end > now else "ended", end)
