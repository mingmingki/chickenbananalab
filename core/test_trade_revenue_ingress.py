"""Database endpoint tests, run only in the isolated business center settings."""
import json
import os
from datetime import datetime,timezone
from unittest.mock import patch
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from .models import TradeRevenueSnapshot
from . import trade_revenue as p

class TradeSnapshotIngressTests(TestCase):
    def body(self):
        total={"gross_pnl":"10.00","fee":"1.00","net_pnl":"9.00","realized_event_count":2}
        return json.dumps({"version":1,"source":p.SOURCE,"currency":"USDT","basis":p.BASIS,
                           "observed_at":datetime.now(timezone.utc).isoformat(),
                           "periods":{"today":total,"month":total,"all_time":total},"groups":{},"account":None}).encode()
    def test_disabled_bad_signature_and_signed_idempotent_ingress(self):
        url=reverse("trade_snapshot_ingress")
        body=self.body()
        key="fixture-HMAC-only-"+"x"*32
        with patch.dict(os.environ,{"ABCHICKEND_TRADE_SNAPSHOT_KEY":""}):
            self.assertEqual(self.client.post(url,body,content_type="application/json").status_code,404)
        with patch.dict(os.environ,{"ABCHICKEND_TRADE_SNAPSHOT_KEY":key}):
            self.assertEqual(self.client.get(url).status_code,405)
            self.assertEqual(self.client.post(url,body,content_type="application/json").status_code,403)
            kw=dict(content_type="application/json",HTTP_X_ABCHICKEND_TRADE_SIGNATURE=p.signature(body,key))
            self.assertEqual(self.client.post(url,body,**kw).status_code,201)
            self.assertEqual(self.client.post(url,body,**kw).status_code,200)
            self.assertEqual(TradeRevenueSnapshot.objects.count(),1)
            bad=json.loads(body);bad["periods"]["today"]["net_pnl"]="999"
            bad=json.dumps(bad).encode()
            self.assertEqual(self.client.post(url,bad,content_type="application/json",HTTP_X_ABCHICKEND_TRADE_SIGNATURE=p.signature(bad,key)).status_code,409)
    def test_staff_only_dashboard_displays_aggregate(self):
        clean=p.validate_snapshot(json.loads(self.body()))
        TradeRevenueSnapshot.objects.create(observed_at=p.parse_time(clean["observed_at"]),payload=clean,digest=p.digest(clean))
        url=reverse("business_center")
        self.assertEqual(self.client.get(url).status_code,302)
        self.client.force_login(get_user_model().objects.create_user("trade-staff",is_staff=True))
        r=self.client.get(url)
        self.assertContains(r,"치킨바나나트레이드")
        self.assertContains(r,"9.00")
        self.assertContains(r,"USDT")
