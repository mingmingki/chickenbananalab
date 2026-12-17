from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
import os,uuid
from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.test import TestCase,Client
from django.urls import reverse
from django.utils import timezone
from core import business_data as data
from core.business_connection_models import BusinessDataConnection,BusinessRevenueDaily,BusinessDataAudit
from core.business_company_models import BusinessFinanceRecord

class BusinessDataTests(TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{"ABC_BUSINESS_DATA_FERNET_KEY":Fernet.generate_key().decode()});self.env.start();self.addCleanup(self.env.stop)
        self.owner=get_user_model().objects.create_user("owner-connect",is_superuser=True,is_staff=True)
        self.staff=get_user_model().objects.create_user("staff-connect",is_staff=True)
        self.url=reverse("business_connections")
        self.client_id="123456789012-abcdef.apps.googleusercontent.com"
        self.secret="GOCSPX-synthetic-only-secret"

    def test_owner_controls_and_secrets_never_echo(self):
        for user in (self.staff,self.owner):
            self.client.force_login(user)
            response=self.client.get(self.url)
            self.assertEqual(response.status_code,200 if user==self.owner else 302)
        url=reverse("business_google_configure")
        self.client.post(url,{"client_id":self.client_id,"client_secret":self.secret,"confirm":"yes"})
        row=BusinessDataConnection.objects.get(provider="google_client")
        self.assertNotIn(self.secret,row.sealed)
        self.assertEqual(data.get_client()["client_secret"],self.secret)
        self.assertNotContains(self.client.get(self.url),self.secret)
        c=Client(enforce_csrf_checks=True);c.force_login(self.owner)
        self.assertEqual(c.post(url,{"client_id":self.client_id,"client_secret":self.secret,"confirm":"yes"}).status_code,403)

    def test_oauth_scope_state_and_disconnection(self):
        self.client.force_login(self.owner)
        data.configure_client(self.client_id,self.secret,self.owner)
        r=self.client.post(reverse("business_google_start",args=["admob"]))
        self.assertEqual(r.status_code,302)
        self.assertIn("admob.report",r["Location"])
        self.assertIn("code_challenge_method=S256",r["Location"])
        state=self.client.session["bc_oauth"]["state"]
        with patch.object(data,"exchange_code",return_value="synthetic-refresh-only") as exchange:
            self.client.get(reverse("business_google_callback"),{"state":"wrong","code":"synthetic"})
            exchange.assert_not_called()
            self.client.post(reverse("business_google_start",args=["admob"]))
            state=self.client.session["bc_oauth"]["state"]
            self.client.get(reverse("business_google_callback"),{"state":state,"code":"synthetic"})
            exchange.assert_called_once()
        row=BusinessDataConnection.objects.get(provider="admob")
        self.assertEqual(row.state,"authorized");self.assertNotIn("synthetic-refresh-only",row.sealed)
        self.client.post(reverse("business_connection_action",args=["admob"]),{"action":"disconnect"})
        row.refresh_from_db();self.assertEqual(row.sealed,"");self.assertEqual(row.state,"disconnected")

    def test_admob_and_adsense_parser_and_revision_guard(self):
        day=timezone.localdate()-timedelta(days=1);a="accounts/pub-1234567890123456"
        admob=[{"header":{"dateRange":{"startDate":data.dct(day),"endDate":data.dct(day)},"localizationSettings":{"currencyCode":"USD"}}},
               {"row":{"dimensionValues":{"DATE":{"value":day.strftime("%Y%m%d")}},"metricValues":{"ESTIMATED_EARNINGS":{"microsValue":"6500000"}}}},
               {"footer":{"matchingRowCount":"1"}}]
        google=[{"name":"DATE"},{"name":"ESTIMATED_EARNINGS","currencyCode":"KRW"}]
        adsense={"startDate":data.dct(day),"endDate":data.dct(day),"headers":google,"rows":[{"cells":[{"value":day.isoformat()},{"value":"1234.50"}]}],"totalMatchedRows":"1"}
        rows=data.parse_admob(admob,a,day,day)
        self.assertEqual(rows[0][3],Decimal("6.5"));self.assertEqual(data.parse_adsense(adsense,a,day,day)[0][3],Decimal("1234.50"))
        with self.assertRaises(data.DataError):data.parse_admob(admob[:-1],a,day,day)
        data.save_grant("admob","synthetic-refresh",self.owner)
        connection=BusinessDataConnection.objects.get(provider="admob")
        self.assertTrue(data.replace_report("admob",connection.revision,day,day,rows,1))
        self.assertEqual(BusinessRevenueDaily.objects.count(),1)
        self.assertTrue(data.replace_report("admob",connection.revision,day,day,rows,1))
        self.assertEqual(BusinessRevenueDaily.objects.count(),1)
        data.disconnect("admob",self.owner)
        self.assertFalse(data.replace_report("admob",connection.revision,day,day,[],1))
        self.assertEqual(BusinessRevenueDaily.objects.count(),1)

    def test_ledger_csv_atomic_duplicate_conflict(self):
        header=",".join(data.CSV_FIELDS)+"\n"
        raw=(header+"coupang,revenue,KRW,1000,2026-11-01,confirmed,abc1,example verified\n").encode()
        self.assertEqual(data.import_csv(raw,self.owner),(1,0))
        self.assertEqual(data.import_csv(raw,self.owner),(0,1))
        conflict=(header+"adfit,revenue,KRW,300,2026-11-01,confirmed,new1,new\ncoupang,revenue,KRW,2000,2026-11-01,confirmed,abc1,example verified\n").encode()
        with self.assertRaises(data.DataError):data.import_csv(conflict,self.owner)
        self.assertEqual(BusinessFinanceRecord.objects.count(),1)

    def test_real_adapter_mocked_provider_read_only_and_no_double_count(self):
        end=timezone.localdate()-timedelta(days=1);start=min(end.replace(day=1),end-timedelta(days=7))
        data.configure_client(self.client_id,self.secret,self.owner)
        data.save_grant("admob","synthetic-refresh",self.owner)
        account="accounts/pub-1234567890123456"
        report=[{"header":{"dateRange":{"startDate":data.dct(start),"endDate":data.dct(end)},"localizationSettings":{"currencyCode":"USD"}}},
                {"row":{"dimensionValues":{"DATE":{"value":end.strftime("%Y%m%d")}},"metricValues":{"ESTIMATED_EARNINGS":{"microsValue":"1000000"}}}},{"footer":{"matchingRowCount":"1"}}]
        def mock_request(method,url,**kw):
            if url=="https://oauth2.googleapis.com/token":
                assert method=="POST" and kw["data"]["grant_type"]=="refresh_token"
                return {"access_token":"synthetic-access-token"}
            if url=="https://admob.googleapis.com/v1/accounts":
                assert method=="GET"
                return {"account":[{"name":account,"currencyCode":"USD"}]}
            if url=="https://admob.googleapis.com/v1/"+account+"/networkReport:generate":
                assert method=="POST" and kw["body"]["reportSpec"]["metrics"]==["ESTIMATED_EARNINGS"]
                return report
            raise AssertionError("unexpected provider call")
        with patch.object(data,"request_json",side_effect=mock_request):
            self.assertEqual(data.sync("admob"),"OK")
        self.assertEqual(BusinessRevenueDaily.objects.get().amount,Decimal("1"))
        self.assertEqual(BusinessFinanceRecord.objects.count(),0)
        self.assertEqual(data.sync("admob"),"NOT_DUE")
