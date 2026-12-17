#!/usr/bin/env python3
"""Read-only ChickenBananaTrade reporter. Copy to audited reporting environment only."""
import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import json
import os
from pathlib import Path
import sys
import urllib.request
import urllib.error

KST=timezone(timedelta(hours=9))
BASIS="realized_events_close_plus_reduce_v1"
DEST="https://www.abchickend.com/api/business-center/trade-snapshot/"
GROUPS=("core","core_c","core_d","candidate_c","fast","legacy")

def dec(v):
    if isinstance(v,bool) or v is None: raise ValueError("invalid numeric field")
    d=Decimal(str(v))
    if not d.is_finite(): raise ValueError("invalid numeric field")
    return d

def monetary_summary(row):
    out={k:str(dec(row[k])) for k in ("gross_pnl","fee","net_pnl")}
    for k in ("realized_event_count","completed_count"):
        if row.get(k) is not None:
            if type(row[k]) is not int or row[k]<0: raise ValueError("invalid count")
            out[k]=row[k]
    if "realized_event_count" not in out: raise ValueError("missing event count")
    for k in ("win_rate","profit_factor"):
        out[k]=str(dec(row[k])) if row.get(k) is not None else None
    return out

def event_time(row):
    t=datetime.fromisoformat(str(row.get("time") or row.get("exit_time")).replace("Z","+00:00"))
    return (t.replace(tzinfo=KST) if t.tzinfo is None else t.astimezone(KST))

def totals(rows):
    g=f=n=Decimal(0)
    for r in rows:
        gross=dec(r.get("pnl") or 0)
        fee=dec(r.get("fee") or 0)
        net=dec(r["okx_net_pnl"]) if r.get("okx_net_pnl") is not None else gross-fee
        g+=gross; f+=fee; n+=net
    return dict(gross_pnl=str(g),fee=str(f),net_pnl=str(n),realized_event_count=len(rows))

def from_sources(summary, records, observed):
    all_time=monetary_summary(summary["total"])
    calculated=totals(records)
    # A position may settle between canonical reads; fail closed rather than mix snapshots.
    if calculated["realized_event_count"]!=all_time["realized_event_count"] or any(abs(dec(calculated[k])-dec(all_time[k]))>Decimal("0.00001") for k in ("gross_pnl","fee","net_pnl")):
        raise ValueError("canonical read changed; retry the snapshot later")
    today=observed.astimezone(KST).date()
    dated=[(r,event_time(r).date()) for r in records]
    return {"version":1,"source":"chickenbananatrade","currency":"USDT","basis":BASIS,
            "observed_at":observed.astimezone(timezone.utc).isoformat(),
            "periods":{"today":totals([r for r,d in dated if d==today]),
                       "month":totals([r for r,d in dated if (d.year,d.month)==(today.year,today.month)]),
                       "all_time":all_time},
            "groups":{key:monetary_summary(summary[key]) for key in GROUPS if key in summary},
            "account":None}

def from_api(payload, observed):
    # Existing endpoint summary is economic CLOSE+REDUCE. Its period field is close-only,
    # so do not display it as the same basis or silently mix the two.
    if payload.get("accounting_basis")!=BASIS: raise ValueError("unsupported accounting basis")
    summary=payload["summary"]
    a=payload.get("accounting_bridge") or {}
    account=None
    if a.get("complete") is True:
        account={"verified":True,"equity_usdt":None,"unrealized_pnl":a.get("open_unrealized_pnl"),
                 "net_capital_flow_usdt":None,"cashflow_adjusted_profit":a.get("account_adjusted_pnl"),
                 "cashflow_adjusted_return_pct":None}
    return {"version":1,"source":"chickenbananatrade","currency":"USDT","basis":BASIS,
            "observed_at":observed.astimezone(timezone.utc).isoformat(),
            "periods":{"today":None,"month":None,"all_time":monetary_summary(summary["total"])},
            "groups":{key:monetary_summary(summary[key]) for key in GROUPS if key in summary},
            "account":account}

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def transmit(payload, key):
    if not isinstance(key,str) or len(key)<32: raise ValueError("dedicated snapshot key not configured")
    body=json.dumps(payload,separators=(",",":"),ensure_ascii=True).encode()
    sig=hmac.new(key.encode(),body,hashlib.sha256).hexdigest()
    req=urllib.request.Request(DEST,data=body,headers={"Content-Type":"application/json","X-ABCHICKEND-Trade-Signature":sig},method="POST")
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=12) as resp:
        if resp.status not in (200,201): raise RuntimeError("snapshot not accepted")
        answer=json.loads(resp.read(512))
        if answer.get("ok") is not True: raise RuntimeError("snapshot not accepted")
    print("Signed aggregate snapshot accepted")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--trader-root",type=Path)
    p.add_argument("--user-dir",type=Path)
    p.add_argument("--api-json",type=Path,help="Trusted, already exported /api/pnl_summary JSON only")
    p.add_argument("--observed-at",help="actual observation timestamp, required with --api-json")
    p.add_argument("--send",action="store_true",help="Explicitly send only aggregate to fixed ABCHICKEND HTTPS endpoint")
    a=p.parse_args()
    if a.api_json:
        if not a.observed_at or a.trader_root or a.user_dir: p.error("API file needs actual --observed-at and no journal paths")
        observed=datetime.fromisoformat(a.observed_at.replace("Z","+00:00"))
        if observed.tzinfo is None: p.error("timestamp must have a timezone")
        payload=from_api(json.loads(a.api_json.read_text()),observed)
    else:
        if not a.trader_root or not a.user_dir or a.observed_at: p.error("explicit trader root and one user directory required")
        if not a.trader_root.is_dir() or not a.user_dir.is_dir() or not (a.user_dir/"trades_log.jsonl").is_file():
            p.error("journal source is missing, no zero snapshot exported")
        # These two methods are the existing read-only, reconciled economic-report
        # source. Do not import web_app, trader, exchange clients or read credentials.
        sys.path.insert(0,str(a.trader_root.resolve()))
        from account_reconciliation_bridge import realized_economic_summary
        from pnl_reconciliation import load_all_records_with_reduces
        observed=datetime.now(timezone.utc)
        records=load_all_records_with_reduces(str(a.user_dir))
        payload=from_sources(realized_economic_summary(str(a.user_dir)),records,observed)
    if a.send:
        transmit(payload,os.environ.get("ABCHICKEND_TRADE_SNAPSHOT_KEY",""))
    else:
        print(json.dumps(payload,ensure_ascii=False,separators=(",",":")))

if __name__=="__main__":
    try: main()
    except (ValueError,KeyError,TypeError,ImportError,OSError,RuntimeError,ArithmeticError):
        print("Trade snapshot failed; no report transmitted.",file=sys.stderr)
        raise SystemExit(1)
