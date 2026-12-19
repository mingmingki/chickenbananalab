"""10차 수익 최적화: 사업별 매출·비용·순이익, 손익분기점, 수익 낮은 사업의 개선안.

- 확인된 장부(confirmed)만 손익에 넣는다. API 보고서는 '예상'으로 따로 본다.
- 트레이드는 실현손익(USDT)으로 따로 본다. 환율을 사장님이 적었을 때만 원화로 환산한다.
- 판매 테스트(샌드박스) 주문은 실제 매출이 아니므로 넣지 않는다.
- 매매 전략·주문은 이 화면에서 바꾸지 않는다.
"""
import math
from datetime import timedelta
from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from .business_hq_models import UNITS, BusinessUnitSetting

PROVIDER_UNIT = {
    "adsense": "web_ads", "adfit": "web_ads", "coupang": "affiliate", "admob": "apps", "apple": "apps", "play": "apps",
    "openai": "common", "chatgpt": "common", "claude": "common", "anthropic": "common", "googlecloud": "common",
    "domain": "common", "other": "common",
}
UNIT_PROVIDERS = {unit: [p for p, u in PROVIDER_UNIT.items() if u == unit] for unit, _ in UNITS}
UNIT_LABELS = dict(UNITS)
# 공개된 수수료 기준만. Apple 소규모 사업자 프로그램은 가입해야 15%다.
DEFAULT_FEES = {"apps": (Decimal("15"), "Apple 소규모 사업자 프로그램 15% 기준 · 가입 여부 확인")}


def unit_of(record):
    return record.unit or PROVIDER_UNIT.get(record.provider, "common")


def month_range(today=None):
    today = today or timezone.localdate()
    return today.replace(day=1), today


def _ledger(start, end):
    from .business_company_models import BusinessFinanceRecord
    return BusinessFinanceRecord.objects.filter(status="confirmed", date__gte=start, date__lte=end)


def _sum(rows, unit, kind, currency):
    total = Decimal("0")
    found = False
    for r in rows:
        if unit_of(r) == unit and r.kind == kind and r.currency == currency:
            total += r.amount
            found = True
    return total if found else None


def trade_month():
    """치킨바나나트레이드 이번 달 실현 순손익 (USDT). 수신 전이면 None."""
    from .models import TradeRevenueSnapshot
    snapshot = TradeRevenueSnapshot.objects.first()
    try:
        month = snapshot.payload["periods"]["month"] if snapshot else None
        return (Decimal(str(month["net_pnl"])), snapshot.observed_at) if month else (None, None)
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return None, None


def api_estimates(start, end):
    from .business_connection_models import BusinessRevenueDaily
    rows = BusinessRevenueDaily.objects.filter(day__gte=start, day__lte=end).values("provider", "currency").annotate(total=Sum("amount"))
    result = {}
    for row in rows:
        unit = PROVIDER_UNIT.get(row["provider"], "common")
        result.setdefault(unit, []).append(dict(provider=row["provider"], currency=row["currency"], amount=row["total"]))
    return result


def to_krw(amount, currency, rate):
    if amount is None:
        return None
    if currency == "KRW":
        return amount
    if rate is None:
        return None
    return amount * rate  # USD·USDT 모두 1 USD 기준 환산(추정)


def site_visits(start, end):
    from datetime import datetime, time
    from .models import VisitLog
    zone = timezone.get_current_timezone()
    begin = timezone.make_aware(datetime.combine(start, time.min), zone)
    finish = timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), zone)
    return VisitLog.objects.filter(created_at__gte=begin, created_at__lt=finish, is_bot=False).count()


def average_monthly_cost(unit, today):
    """최근 3개월(이번 달 제외) 확인 비용의 월평균. 자료가 없으면 None."""
    first = today.replace(day=1)
    start = (first - timedelta(days=1)).replace(day=1)
    start = (start - timedelta(days=1)).replace(day=1)
    start = (start - timedelta(days=1)).replace(day=1)
    rows = [r for r in _ledger(start, first - timedelta(days=1)) if unit_of(r) == unit and r.kind == "cost" and r.currency == "KRW"]
    if not rows:
        return None
    months = {(r.date.year, r.date.month) for r in rows}
    return sum((r.amount for r in rows), Decimal("0")) / len(months)


def break_even(unit, revenue_krw, cost_krw, setting, today, visits=None):
    fixed, fixed_basis = None, ""
    if setting and setting.monthly_fixed_krw is not None:
        fixed, fixed_basis = Decimal(setting.monthly_fixed_krw), "사장님 입력"
    else:
        avg = average_monthly_cost(unit, today)
        if avg is not None:
            fixed, fixed_basis = avg, "최근 장부 월평균"
        elif cost_krw is not None:
            fixed, fixed_basis = cost_krw, "이번 달 장부"
    result = dict(fixed=fixed, fixed_basis=fixed_basis, needed=None, needed_label="", progress=None, basis="")
    if fixed is None or fixed <= 0:
        result["basis"] = "고정비 미확인"
        return result
    if revenue_krw is not None:
        result["progress"] = min(100, int(revenue_krw * 100 / fixed))
    fee, fee_note = (setting.fee_pct, "사장님 입력") if setting and setting.fee_pct is not None else DEFAULT_FEES.get(unit, (None, ""))
    if setting and setting.unit_price_krw:
        net = Decimal(setting.unit_price_krw) * (1 - (fee or 0) / 100)
        if net > 0:
            result["needed"] = math.ceil(fixed / net)
            result["needed_label"] = f"월 {result['needed']:,}건 판매 (단가 {setting.unit_price_krw:,}원, 수수료 {fee or 0}% {fee_note})"
            result["basis"] = "계산값"
    elif unit == "web_ads" and visits and revenue_krw:
        rpm = revenue_krw * 1000 / visits
        if rpm > 0:
            result["needed"] = math.ceil(fixed * 1000 / rpm)
            result["needed_label"] = f"월 방문 {result['needed']:,}회 (이번 달 1,000방문당 {rpm:,.0f}원 기준)"
            result["basis"] = "실측 기반 계산"
    if not result["basis"]:
        result["basis"] = "판매 단가 미입력"
    return result


def report(today=None):
    from .business_flow_models import BusinessPolicy
    today = today or timezone.localdate()
    start, end = month_range(today)
    rows = list(_ledger(start, end))
    rate = BusinessPolicy.current().usd_krw_rate
    settings = {s.unit: s for s in BusinessUnitSetting.objects.all()}
    estimates = api_estimates(start, end)
    visits = site_visits(start, end)
    trade_net, trade_at = trade_month()
    units = []
    for unit, label in UNITS:
        revenue = {c: _sum(rows, unit, "revenue", c) for c in ("KRW", "USD")}
        cost = {c: _sum(rows, unit, "cost", c) for c in ("KRW", "USD")}
        if unit == "trade":
            revenue = {"KRW": None, "USD": None}
        revenue_krw = _krw_total(revenue, rate)
        cost_krw = _krw_total(cost, rate)
        net = (revenue_krw or 0) - (cost_krw or 0) if revenue_krw is not None or cost_krw is not None else None
        entry = dict(unit=unit, label=label, short_label=label.split(" (")[0], revenue=revenue, cost=cost, revenue_krw=revenue_krw, cost_krw=cost_krw, net_krw=net,
                     estimates=estimates.get(unit, []), providers=UNIT_PROVIDERS.get(unit, []),
                     known=any(v is not None for v in list(revenue.values()) + list(cost.values())),
                     setting=settings.get(unit))
        if unit == "trade":
            entry.update(trade_usdt=trade_net, trade_at=trade_at, known=trade_net is not None,
                         net_krw=to_krw(trade_net, "USD", rate) if trade_net is not None else None)
        if unit != "common":
            entry["break_even"] = break_even(unit, revenue_krw, cost_krw, settings.get(unit), today,
                                             visits if unit == "web_ads" else None)
        units.append(entry)
    business = [u for u in units if u["unit"] not in ("trade", "common")]
    total_revenue = sum((u["revenue_krw"] or 0 for u in business), Decimal("0"))
    total_cost = sum((u["cost_krw"] or 0 for u in units if u["unit"] != "trade"), Decimal("0"))
    common = next(u for u in units if u["unit"] == "common")
    for u in business:
        share = (u["revenue_krw"] or 0) / total_revenue if total_revenue else Decimal("0")
        u["common_share"] = (common["cost_krw"] or 0) * share
        u["net_after_common"] = (u["net_krw"] - u["common_share"]) if u["net_krw"] is not None else None
    usd_unconverted = rate is None and any((u["revenue"].get("USD") or u["cost"].get("USD")) for u in units)
    totals = dict(revenue_krw=total_revenue, cost_krw=total_cost, business_net_krw=total_revenue - total_cost,
                  trade_usdt=trade_net, trade_krw=to_krw(trade_net, "USD", rate) if trade_net is not None else None,
                  rate=rate, rate_noted=BusinessPolicy.current().fx_noted_on, usd_unconverted=usd_unconverted, visits=visits,
                  any_known=any(u["known"] for u in units))
    totals["all_net_krw"] = (totals["business_net_krw"] + totals["trade_krw"]) if totals["trade_krw"] is not None else None
    # 아낀 돈: 장부 청구액은 이미 줄어 있으므로 순이익에 섞지 않고 '번 돈 + 아낀 돈'으로 따로 둔다.
    from .business_savings import month_saving
    totals["saving_month_krw"] = month_saving(today)
    totals["net_with_saving_krw"] = totals["business_net_krw"] + totals["saving_month_krw"]
    return dict(units=units, totals=totals, month=start, projects=project_breakdown(rows, rate),
                suggestions=suggestions(units, totals, today))


def _krw_total(values, rate):
    parts = [to_krw(values.get(c), c, rate) for c in ("KRW", "USD") if values.get(c) is not None]
    if any(p is None for p in parts):
        parts = [p for p in parts if p is not None]  # USD는 환율 없으면 빼고 따로 표시
    return sum(parts, Decimal("0")) if parts else None


def project_breakdown(rows, rate):
    result = {}
    for r in rows:
        if not r.project_id:
            continue
        entry = result.setdefault(r.project_id, dict(name=r.project.name if r.project else "", revenue=Decimal("0"), cost=Decimal("0")))
        amount = to_krw(r.amount, r.currency, rate)
        if amount is None:
            continue
        entry["revenue" if r.kind == "revenue" else "cost"] += amount
    for entry in result.values():
        entry["net"] = entry["revenue"] - entry["cost"]
    return sorted(result.values(), key=lambda e: e["net"])


def suggestions(units, totals, today):
    """규칙 기반 개선안 (AI 제안). 사실이 아닌 것은 '미확인'으로 말한다."""
    from .business_company import HARD_CAP_KRW, current_budget
    from .business_flow_models import BusinessProject
    from .business_hq_models import BusinessCampaign
    from .business_digital_models import BusinessDigitalProduct
    tips = []

    def tip(unit, title, detail, level="info", link=""):
        tips.append(dict(unit=unit, label=UNIT_LABELS.get(unit, unit), title=title, detail=detail, level=level, link=link))

    by_unit = {u["unit"]: u for u in units}
    ranked = sorted((u for u in units if u["unit"] not in ("common", "trade") and u["net_krw"] is not None), key=lambda u: u["net_krw"])
    if ranked:
        low = ranked[0]
        tip(low["unit"], "수익이 가장 낮은 사업", f"이번 달 순이익 {int(low['net_krw']):,}원. 아래 개선안을 먼저 실행하세요.", "warn")
    for u in units:
        if u["unit"] in ("common", "trade"):
            continue
        if not u["known"] and not u["estimates"]:
            tip(u["unit"], "수익 자료 미연결", f"{', '.join(u['providers']) or '장부'} 정산표 또는 보고서를 연결해야 판단할 수 있습니다. 0원으로 보지 않습니다.",
                "info", "/dashboard/business-center/connections/")
        elif u["net_krw"] is None:
            tip(u["unit"], "달러 기록 환산 전", "환율을 입력하면 원화 손익과 순위에 넣습니다. 그 전에는 비교하지 않습니다.", "info")
        elif u["net_krw"] < 0:
            tip(u["unit"], "비용이 매출보다 큼", "직접 비용 항목을 점검하고, 성과 없는 유료 항목은 중지를 검토하세요.", "warn")
    released = BusinessProject.objects.filter(is_active=True, stage__in=("released", "growth"))
    if released.exists() and not by_unit["apps"]["known"]:
        tip("apps", f"출시 앱 {released.count()}개 매출 미확인", "App Store Connect 보고서 연결 또는 정산 CSV를 올리세요.", "info",
            "/dashboard/business-center/connections/")
    weak = BusinessCampaign.objects.filter(state="posted", clicks__gte=30, conversions=0)
    if weak.exists():
        tip("apps", f"유입은 있는데 전환 0인 채널 {weak.count()}개", "첫 화면·가격·스토어 문구를 고치고 구매 의향 실험으로 가격을 확인하세요.", "warn",
            "/dashboard/business-center/hq/marketing/")
    approved = BusinessDigitalProduct.objects.filter(state="approved", pilots__isnull=True)
    if approved.exists():
        tip("digital", f"판매 준비 승인 상품 {approved.count()}개, 수요 확인 전", "구매 의향 실험을 먼저 시작하세요. 실제 판매는 별도 승인 후.", "info",
            "/dashboard/business-center/pilot/")
    budget = current_budget()
    used = budget.reserved_krw
    if used >= HARD_CAP_KRW * 0.8:
        tip("common", f"AI 예산 {used:,}원 / {HARD_CAP_KRW:,}원 사용", "저가치 AI 작업을 멈추고 이번 달 남은 작업을 줄이세요.", "warn",
            "/dashboard/business-center/hq/ops/")
    if totals["trade_usdt"] is not None and totals["trade_usdt"] < 0:
        tip("trade", "이번 달 투자 손익 음수", "사업 손익과 분리해서 봅니다. 이 화면은 매매 전략을 바꾸지 않습니다.", "info")
    return tips


def save_setting(unit, *, monthly_fixed_krw, unit_price_krw, fee_pct, note):
    if unit not in UNIT_LABELS:
        raise ValueError("unit")
    setting, _ = BusinessUnitSetting.objects.get_or_create(unit=unit)
    setting.monthly_fixed_krw, setting.unit_price_krw, setting.fee_pct, setting.note = monthly_fixed_krw, unit_price_krw, fee_pct, note[:200]
    setting.full_clean()
    setting.save()
    return setting


def set_rate(rate):
    from .business_flow_models import BusinessPolicy
    policy = BusinessPolicy.current()
    if rate is not None and not Decimal("100") <= rate <= Decimal("10000"):
        raise ValueError("rate")
    policy.usd_krw_rate, policy.fx_noted_on = rate, timezone.localdate() if rate is not None else None
    policy.save(update_fields=["usd_krw_rate", "fx_noted_on", "updated_at"])
    return policy


def assign(record, unit, project):
    if unit and unit not in UNIT_LABELS:
        raise ValueError("unit")
    record.unit, record.project = unit or "", project
    record.save(update_fields=["unit", "project"])
    return record


def unassigned_records(limit=30):
    from .business_company_models import BusinessFinanceRecord
    return BusinessFinanceRecord.objects.filter(Q(unit="") | Q(project__isnull=True)).select_related("project")[:limit]
