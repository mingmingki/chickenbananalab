"""절약: 아낀 돈도 번 돈이다.

- 고정비 목록: 확인된 장부의 비용 기록에서 출처별 최근 결제·주기·다음 결제일을 본다.
- 절약 후보: 재무 AI 직원이 장부를 점검해 찾는다(같은 달 두 번 결제, 요금 인상, 연간 갱신 임박, AI 사용료 80%).
  서버·구독처럼 장부 밖의 후보는 사장님이나 운영자가 직접 적는다.
- 아낀 돈: '절약함'으로 바꾼 날부터 매달 줄어드는 돈을 날짜만큼 쌓는다. 장부의 청구액은 이미 줄어든
  값이라 아낀 돈은 장부 순이익에 더하지 않고 '번 돈 + 아낀 돈'으로 따로 보여 준다.
- 실제 해지·삭제·약정은 여기서 하지 않는다. 사람이 하고 기록만 남긴다.
"""
import calendar
import re
import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from .business_hq_models import SAVING_CATEGORIES, BusinessSaving

UPGRADE_WORDS = re.compile(r"업그레이드|일할|upgrade|prorat", re.I)
YEARLY_WORDS = re.compile(r"1년|연간|연 결제|annual|year", re.I)
PROVIDER_CATEGORY = {"googlecloud": "cloud", "domain": "domain", "chatgpt": "subscription", "claude": "subscription",
                     "openai": "ai", "anthropic": "ai"}
RISE_PCT = 10
RENEW_DAYS = 30
CATEGORY_LABELS = dict(SAVING_CATEGORIES)


def _labels():
    from .business_company_models import PROVIDERS
    return dict(PROVIDERS)


def _rate():
    from .business_flow_models import BusinessPolicy
    return BusinessPolicy.current().usd_krw_rate


def _krw(amount, currency, rate):
    from .business_revenue import to_krw
    value = to_krw(amount, currency, rate)
    return int(value.quantize(Decimal("1"))) if value is not None else None


def _add_months(day, months):
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _costs(since):
    from .business_company_models import BusinessFinanceRecord
    return list(BusinessFinanceRecord.objects.filter(status="confirmed", kind="cost", date__gte=since).order_by("date", "pk"))


def _money(amount, currency):
    return f"{int(amount):,}원" if currency == "KRW" else f"${amount:,.2f}"


def _yearly(record):
    return record.provider == "domain" or bool(YEARLY_WORDS.search(record.description or ""))


# ------------------------------------------------------------------ 고정비
def fixed_costs(today=None):
    """출처별 최근 결제 기준 고정비. 월 환산 합계는 원화로 바꿀 수 있는 것만 더한다."""
    today = today or timezone.localdate()
    rate, labels = _rate(), _labels()
    latest = {}
    for record in _costs(today - timedelta(days=400)):
        latest[record.provider] = record
    rows, total, unconverted = [], 0, False
    for provider, record in latest.items():
        yearly = _yearly(record)
        amount_krw = _krw(record.amount, record.currency, rate)
        monthly = round(amount_krw / 12) if (amount_krw is not None and yearly) else amount_krw
        next_on = _add_months(record.date, 12 if yearly else 1)
        stale = (today - record.date).days > (400 if yearly else 45)
        if monthly is None:
            unconverted = True
        elif not stale:
            total += monthly
        rows.append(dict(provider=provider, label=labels.get(provider, provider), category=PROVIDER_CATEGORY.get(provider, "other"),
                         cycle="연" if yearly else "월", amount=record.amount, currency=record.currency, amount_krw=amount_krw,
                         monthly_krw=monthly, last_on=record.date, next_on=next_on, stale=stale,
                         description=record.description))
    rows.sort(key=lambda r: (r["stale"], -(r["monthly_krw"] or 0)))
    return dict(rows=rows, monthly_total_krw=total, unconverted=unconverted, rate=rate)


# ------------------------------------------------------------------ 아낀 돈 계산
def accrued(saving, start, end):
    """start~end 사이에 아낀 돈(원). 매달 줄어드는 돈은 그 달 날짜 수로 나눠 하루씩 쌓는다."""
    if saving.state != "done" or not saving.started_on:
        return 0
    total = Decimal("0")
    if saving.one_time_krw and start <= saving.started_on <= end:
        total += saving.one_time_krw
    if saving.monthly_krw:
        day = max(start, saving.started_on)
        while day <= end:
            days_in_month = calendar.monthrange(day.year, day.month)[1]
            month_end = min(end, date(day.year, day.month, days_in_month))
            total += Decimal(saving.monthly_krw) * ((month_end - day).days + 1) / days_in_month
            day = month_end + timedelta(days=1)
    return int(total.quantize(Decimal("1")))


def summary(today=None):
    today = today or timezone.localdate()
    month_start = today.replace(day=1)
    done = list(BusinessSaving.objects.filter(state="done"))
    candidates = list(BusinessSaving.objects.filter(state="candidate"))
    first = min((s.started_on for s in done if s.started_on), default=today)
    return dict(
        month_krw=sum(accrued(s, month_start, today) for s in done),
        total_krw=sum(accrued(s, first, today) for s in done),
        monthly_krw=sum(s.monthly_krw or 0 for s in done),
        yearly_krw=sum(s.monthly_krw or 0 for s in done) * 12,
        done=done, candidates=candidates,
        candidate_monthly_krw=sum(s.monthly_krw or 0 for s in candidates),
        dismissed=list(BusinessSaving.objects.filter(state="dismissed")[:10]),
    )


def month_saving(today=None):
    today = today or timezone.localdate()
    start = today.replace(day=1)
    return sum(accrued(s, start, today) for s in BusinessSaving.objects.filter(state="done"))


# ------------------------------------------------------------------ AI 점검
def _candidate(key, title, category, detail, monthly=None, one_time=None):
    _, created = BusinessSaving.objects.get_or_create(key=key[:120], defaults=dict(
        title=title[:140], category=category, detail=detail[:300], monthly_krw=monthly, one_time_krw=one_time,
        state="candidate", source="ai"))
    return created


def scan(today=None):
    """장부로 찾을 수 있는 절약 후보를 만든다. 이미 있는 후보(안 함 포함)는 다시 만들지 않는다."""
    from .business_company import HARD_CAP_KRW, current_budget
    today = today or timezone.localdate()
    rate, labels = _rate(), _labels()
    records = _costs(today - timedelta(days=400))
    by_provider = {}
    for record in records:
        by_provider.setdefault(record.provider, []).append(record)
    made = 0
    for provider, rows in by_provider.items():
        label, category = labels.get(provider, provider), PROVIDER_CATEGORY.get(provider, "other")
        # 1) 같은 달에 같은 곳 결제가 두 번 이상 (업그레이드 일할 계산은 제외)
        months = {}
        for r in rows:
            months.setdefault((r.date.year, r.date.month), []).append(r)
        for (year, month), same in months.items():
            if len(same) < 2 or any(UPGRADE_WORDS.search(r.description or "") for r in same):
                continue
            amounts = [_krw(r.amount, r.currency, rate) for r in same]
            smallest = min((a for a in amounts if a is not None), default=None)
            made += _candidate(f"dup:{provider}:{year}-{month:02d}", f"{label} {month}월에 {len(same)}번 결제", category,
                               " · ".join(f"{r.date:%m.%d} {_money(r.amount, r.currency)}" for r in same)
                               + " — 겹친 구독인지 확인하세요.", monthly=smallest)
        # 2) 요금 인상 (월 결제, 같은 통화, 10% 이상)
        monthly_rows = [r for r in rows if not _yearly(r)]
        if len(monthly_rows) >= 2:
            before, after = monthly_rows[-2], monthly_rows[-1]
            if (after.currency == before.currency and after.amount > before.amount * (1 + Decimal(RISE_PCT) / 100)
                    and not UPGRADE_WORDS.search(after.description or "")):
                pct = int((after.amount / before.amount - 1) * 100)
                diff = _krw(after.amount - before.amount, after.currency, rate)
                made += _candidate(f"rise:{provider}:{after.date:%Y-%m-%d}", f"{label} 요금이 {pct}% 올랐습니다", category,
                                   f"{before.date:%m.%d} {_money(before.amount, before.currency)} → {after.date:%m.%d} {_money(after.amount, after.currency)}"
                                   " — 요금제·부가세·환율을 확인하세요.", monthly=diff)
        # 3) 연간 결제 자동 갱신이 30일 안
        last = rows[-1]
        if _yearly(last):
            renew = _add_months(last.date, 12)
            if today <= renew <= today + timedelta(days=RENEW_DAYS):
                made += _candidate(f"renew:{provider}:{renew:%Y-%m-%d}", f"{label} {renew:%m.%d} 자동 갱신 예정", category,
                                   f"{last.description or label} — 계속 쓰지 않으면 갱신 전에 해지하세요.",
                                   one_time=_krw(last.amount, last.currency, rate))
    # 4) AI 사용료가 한도의 80% 이상
    used = current_budget().reserved_krw
    if used >= HARD_CAP_KRW * 0.8:
        made += _candidate(f"ai:{today:%Y-%m}", f"AI 사용료 {used:,}원 / {HARD_CAP_KRW:,}원", "ai",
                           "성과 없는 AI 작업을 멈추면 이번 달 남은 비용을 아낄 수 있습니다.")
    return made


# ------------------------------------------------------------------ 사람의 결정
def add(*, title, category, monthly_krw=None, one_time_krw=None, done=False, detail="", started_on=None):
    title = (title or "").strip()
    if not title:
        raise ValueError("title")
    if category not in CATEGORY_LABELS:
        category = "other"
    saving = BusinessSaving(key="owner:" + uuid.uuid4().hex, title=title[:140], category=category, monthly_krw=monthly_krw,
                            one_time_krw=one_time_krw, detail=(detail or "")[:300], source="owner")
    if done:
        saving.state, saving.started_on, saving.decided_at = "done", started_on or timezone.localdate(), timezone.now()
    saving.save()
    return saving


def decide(saving, action):
    if action == "done":
        saving.state = "done"
        saving.started_on = saving.started_on or timezone.localdate()
    elif action == "dismiss":
        saving.state = "dismissed"
    elif action == "reopen":
        saving.state, saving.started_on = "candidate", None
    elif action == "confirm":
        saving.confirmed = not saving.confirmed
    else:
        raise ValueError("action")
    saving.decided_at = timezone.now()
    saving.save(update_fields=["state", "started_on", "confirmed", "decided_at", "updated_at"])
    return saving


def open_count():
    return BusinessSaving.objects.filter(Q(state="candidate")).count()
