"""Outreach execution watchdog; evidence-based, no network, no AI spend."""
from collections import Counter
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
import re

from django.db.models import Max, Sum
from django.utils import timezone

from .business_company import halted
from .business_company_models import BusinessWorkItem, BusinessFinanceRecord, BusinessBudget
from .business_connection_models import BusinessDataConnection, BusinessRevenueDaily
from .models import BusinessJob

KST = ZoneInfo("Asia/Seoul")
HEALTH_KEY = "community-outreach:execution-health:v1"
ACTIONS = ("published", "submitted", "sent", "reply_sent", "received", "policy_declined", "auth_blocked", "reconcile")
MAIL_STATES = {"ok", "unavailable", "not_checked"}
OUTCOMES = {"complete", "partial", "blocked"}
PROVIDERS = ("apple", "admob", "adsense", "adfit", "coupang")
CYCLE_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,100}$")

def cycle_state(enabled, last, now):
    if not enabled:
        return "paused"
    if not last:
        return "missing"
    if now - last["at"] > timedelta(hours=10):
        return "stale"
    if last["mail"] != "ok" or last["outcome"] != "complete":
        return "partial"
    return "connected"

def record_cycle(cycle_id, mail, outcome):
    if not CYCLE_ID.fullmatch(cycle_id or "") or mail not in MAIL_STATES or outcome not in OUTCOMES:
        raise ValueError("invalid cycle id, mail state or outcome")
    if outcome == "complete" and mail != "ok":
        raise ValueError("complete requires verified Gmail access")
    item, created = BusinessWorkItem.objects.get_or_create(
        key="outreach-cycle:" + cycle_id,
        defaults={"role": "agent_distribution", "kind": "outreach_cycle", "title": "외부 홍보 실행 점검",
                  "detail": "외부 실행 연결 보고: 게시 및 매출 증빙과 별도입니다.",
                  "status": "done" if outcome == "complete" else "review", "priority": 9,
                  "payload": {"mail": mail, "outcome": outcome}})
    if item.kind != "outreach_cycle" or (item.payload or {}) != {"mail": mail, "outcome": outcome}:
        raise ValueError("cycle id already used for different report")
    return created

def snapshot(now=None):
    now = now or timezone.now()
    day = now.astimezone(KST).date()
    start = datetime.combine(day, time.min, KST)
    end = start + timedelta(days=1)
    enabled = not halted() and BusinessJob.objects.filter(key="agent_distribution", state="active").exists()
    receipts = BusinessWorkItem.objects.filter(kind="outreach_receipt")
    today = Counter(r.get("action") for r in receipts.filter(created_at__gte=start, created_at__lt=end).values_list("payload", flat=True))
    counts = {a: today.get(a, 0) for a in ACTIONS}
    queue = Counter((p or {}).get("outreach_state", "unknown") for p in BusinessWorkItem.objects.filter(kind="community_outreach").values_list("payload", flat=True))
    latest = BusinessWorkItem.objects.filter(kind="outreach_cycle").order_by("-created_at").first()
    pulse = {"at": latest.created_at, "mail": (latest.payload or {}).get("mail"), "outcome": (latest.payload or {}).get("outcome")} if latest else None
    connections = {c["provider"]: c for c in BusinessDataConnection.objects.filter(provider__in=PROVIDERS).values("provider", "state", "last_success", "last_message")}
    dates = {r["provider"]: r["latest"] for r in BusinessRevenueDaily.objects.filter(provider__in=PROVIDERS).values("provider").annotate(latest=Max("day"))}
    totals = list(BusinessRevenueDaily.objects.filter(day__gte=day-timedelta(days=6), day__lte=day, provider__in=PROVIDERS).values("provider", "currency").annotate(total=Sum("amount")).order_by("provider", "currency"))
    ledger = list(BusinessFinanceRecord.objects.filter(date__gte=day-timedelta(days=6), date__lte=day, provider__in=PROVIDERS, status="confirmed").values("provider", "kind", "currency").annotate(total=Sum("amount")).order_by("provider", "kind", "currency"))
    revenue = {}
    for provider in PROVIDERS:
        conn = connections.get(provider, {})
        revenue[provider] = {"state": conn.get("state", "unverified"), "latest_report_day": dates[provider].isoformat() if provider in dates else None,
                             "last_success": conn["last_success"].isoformat() if conn.get("last_success") else None,
                             "error": conn.get("last_message") if conn.get("state") == "error" else None,
                             "estimated_7d": {r["currency"]: str(r["total"]) for r in totals if r["provider"] == provider},
                             "confirmed_7d": [{"kind": r["kind"], "currency": r["currency"], "amount": str(r["total"])} for r in ledger if r["provider"] == provider]}
    budget = BusinessBudget.objects.filter(month=day.replace(day=1)).values("cap_krw", "reserved_krw").first()
    last_receipt = receipts.aggregate(latest=Max("created_at"))["latest"]
    return {"date_kst": day.isoformat(), "as_of": now.isoformat(), "enabled": enabled,
            "connector_state": cycle_state(enabled, pulse, now),
            "last_cycle": {**pulse, "at": pulse["at"].isoformat()} if pulse else None,
            "last_receipt_at": last_receipt.isoformat() if last_receipt else None,
            "today_receipts": counts, "queue": dict(queue), "receipts_total": receipts.count(),
            "revenue_sources": revenue, "ai_budget": budget,
            "note": "증빙 등록일 기준. 제출/메일/공개는 별개이며 매출 귀속 아님. 미조회는 0원이 아님."}

def persist_health(now=None):
    data = snapshot(now)
    c = data["today_receipts"]
    state = data["connector_state"]
    errors = [p for p,r in data["revenue_sources"].items() if r["state"] == "error"]
    labels = {"paused":"일시정지", "missing":"외부 실행 연결 보고 없음", "stale":"외부 실행 10시간 이상 미확인",
              "partial":"외부 실행 부분 완료/연결 문제", "connected":"Gmail 및 외부 실행 회차 보고 정상"}
    desc = (f"{data['date_kst']} · {labels[state]} | 오늘 증빙: 공개 {c['published']}건, 접수 {c['submitted']}건, "
            f"메일 발신 {c['sent']}건, 답장 {c['reply_sent']}건, 수신 {c['received']}건. "
            f"정산 API 오류: {', '.join(errors) or '확인된 오류 없음'}. 실측 매출과 귀속 미확인 구분.")
    BusinessWorkItem.objects.update_or_create(key=HEALTH_KEY, defaults={
        "role": "agent_distribution", "kind": "outreach_health", "title": "글로벌 홍보 실행·매출 연결 상태",
        "detail": desc, "priority": 1, "status": "blocked" if state in {"missing","stale"} else "review" if state in {"partial","paused"} or errors else "done",
        "payload": data})
    return data
