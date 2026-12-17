"""Fast protocol/exporter tests, no Django setup or real network."""
import importlib.util
from datetime import datetime,timedelta,timezone
from pathlib import Path
import unittest

from core import trade_revenue as p

spec=importlib.util.spec_from_file_location("trade_snapshot_export",Path(__file__).resolve().parents[1]/"tools/trade_snapshot_export.py")
e=importlib.util.module_from_spec(spec)
spec.loader.exec_module(e)

NOW=datetime(2026,12,17,3,tzinfo=timezone.utc)

def valid():
    records=[{"time":"2026-12-17T02:00:00+00:00","pnl":10,"fee":1,"okx_net_pnl":8.5},
             {"time":"2026-12-01T00:00:00+09:00","pnl":-2,"fee":0.5}]
    total={"gross_pnl":8,"fee":1.5,"net_pnl":6,"realized_event_count":2,"completed_count":1,"profit_factor":None,"win_rate":100}
    return e.from_sources({"total":total},records,NOW)

class TradeSnapshotProtocolTests(unittest.TestCase):
    def test_period_and_net_not_double_charged(self):
        s=p.validate_snapshot(valid(),now=NOW)
        self.assertEqual(s["periods"]["today"]["net_pnl"],"8.500000")
        self.assertEqual(s["periods"]["month"]["net_pnl"],"6.000000")
        self.assertEqual(s["periods"]["all_time"]["fee"],"1.500000")
        self.assertIsNone(s["account"])
        self.assertEqual(p.display(s,now=NOW)["status"],"최근 동기화")
        self.assertTrue(p.display(s,now=NOW+timedelta(hours=1))["stale"])
    def test_api_close_only_period_is_not_mixed(self):
        raw={"accounting_basis":e.BASIS,"summary":{"total":valid()["periods"]["all_time"]},"period":{"today":{"net_pnl":999}}}
        s=p.validate_snapshot(e.from_api(raw,NOW),now=NOW)
        self.assertIsNone(s["periods"]["today"])
        self.assertIsNone(s["periods"]["month"])
    def test_invalid_data_and_old_timestamp(self):
        for mutate in (lambda s:s.update(currency="KRW"),lambda s:s.update(observed_at="2000-01-01T00:00:00+00:00"),
                       lambda s:s["periods"]["all_time"].update(net_pnl="NaN"),
                       lambda s:s.update(account={"verified":False}),lambda s:s.update(raw_orders=[])):
            s=valid();mutate(s)
            with self.assertRaises(p.InvalidSnapshot): p.validate_snapshot(s,now=NOW)
    def test_HMAC_and_replay_payload_binding(self):
        body=b"{}";secret="x"*40
        self.assertTrue(p.signature_ok(body,secret,p.signature(body,secret)))
        self.assertFalse(p.signature_ok(body+b" ",secret,p.signature(body,secret)))
        self.assertFalse(p.signature_ok(body,secret,"가"*64))
        self.assertFalse(p.signature_ok(body,"short",p.signature(body,"short")))
    def test_inconsistent_canonical_totals_are_rejected(self):
        with self.assertRaises(ValueError):
            e.from_sources({"total":{"gross_pnl":1,"fee":0,"net_pnl":1,"realized_event_count":1}},[],NOW)

if __name__=="__main__": unittest.main()
