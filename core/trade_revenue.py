"""Schema for private, read-only trading profit snapshots. No exchange access."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import hmac
import json
import re

SOURCE = "chickenbananatrade"
BASIS = "realized_events_close_plus_reduce_v1"
MAX_BODY = 12288
MAX_AGE = timedelta(minutes=20)
FUTURE_TOLERANCE = timedelta(minutes=2)
STALE_AFTER = timedelta(minutes=30)
GROUPS = ("core", "core_c", "core_d", "candidate_c", "fast", "legacy")
PERIODS = ("today", "month", "all_time")
MONEY = Decimal("0.000001")


class InvalidSnapshot(ValueError):
    pass


def number(value, *, nullable=False):
    if value is None and nullable:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise InvalidSnapshot("invalid number")
    try:
        d = Decimal(str(value))
        if not d.is_finite() or abs(d) > Decimal("1000000000000"):
            raise InvalidSnapshot("invalid number range")
        return format(d.quantize(MONEY), "f")
    except (InvalidOperation, ValueError, OverflowError) as exc:
        raise InvalidSnapshot("invalid number") from exc


def integer(value):
    if type(value) is not int or not 0 <= value <= 100000000:
        raise InvalidSnapshot("invalid count")
    return value


def parse_time(value):
    if not isinstance(value, str) or len(value) > 64:
        raise InvalidSnapshot("invalid timestamp")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError("naive")
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError) as exc:
        raise InvalidSnapshot("invalid timestamp") from exc


def stats(obj, *, optional=False):
    if obj is None and optional:
        return None
    if not isinstance(obj, dict):
        raise InvalidSnapshot("invalid stats")
    fields = {"gross_pnl", "fee", "net_pnl", "realized_event_count", "completed_count", "win_rate", "profit_factor"}
    if set(obj) - fields or not {"gross_pnl","fee","net_pnl","realized_event_count"} <= set(obj):
        raise InvalidSnapshot("invalid stats fields")
    clean = {k: number(obj[k]) for k in ("gross_pnl","fee","net_pnl")}
    clean["realized_event_count"] = integer(obj["realized_event_count"])
    clean["completed_count"] = integer(obj["completed_count"]) if obj.get("completed_count") is not None else None
    for k in ("win_rate","profit_factor"):
        clean[k] = number(obj.get(k), nullable=True)
    if clean["win_rate"] is not None and not 0 <= Decimal(clean["win_rate"]) <= 100:
        raise InvalidSnapshot("invalid win rate")
    if clean["profit_factor"] is not None and Decimal(clean["profit_factor"]) < 0:
        raise InvalidSnapshot("invalid profit factor")
    return clean


def validate_snapshot(obj, *, now=None, enforce_freshness=True):
    now = now or datetime.now(timezone.utc)
    if not isinstance(obj, dict) or set(obj) != {"version","source","currency","basis","observed_at","periods","groups","account"}:
        raise InvalidSnapshot("invalid snapshot fields")
    if type(obj["version"]) is not int or obj["version"] != 1 or obj["source"] != SOURCE or obj["currency"] != "USDT" or obj["basis"] != BASIS:
        raise InvalidSnapshot("unexpected source or accounting basis")
    observed = parse_time(obj["observed_at"])
    if enforce_freshness and (observed < now - MAX_AGE or observed > now + FUTURE_TOLERANCE):
        raise InvalidSnapshot("timestamp outside import window")
    periods = obj["periods"]
    if not isinstance(periods, dict) or set(periods) != set(PERIODS):
        raise InvalidSnapshot("invalid periods")
    normalized = {k:stats(periods[k], optional=k!="all_time") for k in PERIODS}
    groups = obj["groups"]
    if not isinstance(groups,dict) or set(groups)-set(GROUPS):
        raise InvalidSnapshot("invalid groups")
    groups = {k:stats(v) for k,v in groups.items()}
    account = obj["account"]
    if account is not None:
        keys = {"verified","equity_usdt","unrealized_pnl","net_capital_flow_usdt","cashflow_adjusted_profit","cashflow_adjusted_return_pct"}
        if not isinstance(account,dict) or set(account) != keys or account["verified"] is not True:
            raise InvalidSnapshot("unverified account metrics")
        account = {"verified":True, **{k:number(account[k],nullable=True) for k in keys-{"verified"}}}
        if account["equity_usdt"] is not None and Decimal(account["equity_usdt"]) < 0:
            raise InvalidSnapshot("invalid equity")
    return dict(version=1, source=SOURCE, currency="USDT", basis=BASIS,
                observed_at=observed.isoformat(), periods=normalized, groups=groups, account=account)


def signature(body, key):
    return hmac.new(key.encode("utf-8"), body, hashlib.sha256).hexdigest()


def signature_ok(body, key, supplied):
    return isinstance(key,str) and len(key)>=32 and isinstance(supplied,str) and re.fullmatch(r"[0-9a-f]{64}",supplied) is not None and hmac.compare_digest(signature(body,key),supplied)


def digest(snapshot):
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",",":")).encode()).hexdigest()


def display(snapshot, *, now=None):
    if snapshot is None:
        return {"status":"미연결", "connected":False}
    now = now or datetime.now(timezone.utc)
    dt = parse_time(snapshot["observed_at"])
    stale = not -FUTURE_TOLERANCE <= now-dt <= STALE_AFTER
    labels={"today":"오늘 실현 순손익 (KST)","month":"이번 달 실현 순손익 (KST)","all_time":"누적 실현 순손익"}
    def money(v): return None if v is None else format(Decimal(v),",.2f")
    def item(label,values):
        if values is None: return {"label":label,"known":False}
        net=Decimal(values["net_pnl"])
        return {"label":label,"known":True,"net":money(net),"gross":money(values["gross_pnl"]),"fee":money(values["fee"]),"events":values["realized_event_count"],"positive":net>=0,"completed":values["completed_count"],"win_rate":money(values["win_rate"]),"profit_factor":money(values["profit_factor"])}
    return {"status":"갱신 지연" if stale else "최근 동기화", "connected":True,"stale":stale,"observed_at":dt,
            "periods":[item(labels[k],snapshot["periods"][k]) for k in PERIODS],
            "groups":[item(k.upper().replace("_"," "),v) for k,v in snapshot["groups"].items()],
            "accounts":[{"label":label,"value":money((snapshot["account"] or {}).get(k))} for k,label in (
                ("equity_usdt","계좌 평가액"),("unrealized_pnl","미실현 손익"),("net_capital_flow_usdt","순입출금"),
                ("cashflow_adjusted_profit","입출금 조정 계좌손익"),("cashflow_adjusted_return_pct","입출금 조정 수익률 (%)"))]}
