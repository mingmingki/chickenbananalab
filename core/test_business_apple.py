import base64
import gzip
import json
import os
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, Client
from django.urls import reverse
from core import business_data as data
from core.business_connection_models import BusinessDataConnection, BusinessRevenueDaily
from core.business_company_models import BusinessFinanceRecord

CONFIG = "/dashboard/business-center/connections/apple/configure/"
ISSUER = "12345678-1234-1234-1234-123456789012"
KID = "A1B2C3D4E5"
VENDOR = "80012345"
HEADER = "Provider\tProvider Country\tSKU\tDeveloper\tTitle\tVersion\tProduct Type Identifier\tUnits\tDeveloper Proceeds\tBegin Date\tEnd Date\tCustomer Currency\tCountry Code\tCurrency of Proceeds\tApple Identifier\tCustomer Price\tPromo Code\tParent Identifier\tSubscription\tPeriod\tCategory\tCMB\tDevice\tSupported Platforms\tProceeds Reason\tPreserved Pricing\tClient\tOrder Type\n"

def report(day, entries):
    dt=day.strftime("%m/%d/%Y")
    lines=[]
    for units, proceeds, cur in entries:
        lines.append("\t".join(["APPLE","US","demo","Example","Demo","1.0","1F",str(units),str(proceeds),dt,dt,cur,"US",cur,"12345","2.99","","","","","Utilities","","iPhone","iOS","","","",""]))
    return gzip.compress((HEADER+"\n".join(lines)+"\n").encode())

class AppleReportTests(TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{"ABC_BUSINESS_DATA_FERNET_KEY":Fernet.generate_key().decode()});self.env.start();self.addCleanup(self.env.stop)
        self.owner=get_user_model().objects.create_user("apple-owner",is_superuser=True,is_staff=True)
        self.staff=get_user_model().objects.create_user("apple-staff",is_staff=True)
        self.private=ec.generate_private_key(ec.SECP256R1())
        self.pem=self.private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
        self.day=date(2026,12,17)

    def form(self,pem=None):
        return {"issuer_id":ISSUER,"key_id":KID,"vendor_number":VENDOR,"private_key":SimpleUploadedFile("AuthKey_Test.p8",self.pem if pem is None else pem),"confirm":"yes"}

    def test_secure_registration_owner_only_and_csrf(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(CONFIG,self.form()).status_code,302)
        self.assertFalse(BusinessDataConnection.objects.filter(provider="apple").exists())
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(CONFIG,self.form(b"not a key")).status_code,302)
        self.assertFalse(BusinessDataConnection.objects.filter(provider="apple").exists())
        self.assertEqual(self.client.post(CONFIG,self.form()).status_code,302)
        row=BusinessDataConnection.objects.get(provider="apple")
        self.assertEqual(row.state,"authorized")
        self.assertNotIn("PRIVATE KEY",row.sealed)
        self.assertTrue(row.requested)
        self.assertNotContains(self.client.get(reverse("business_connections")),self.pem.decode().strip())
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post(CONFIG,self.form()).status_code,403)

    def test_refunds_currencies_and_dates(self):
        self.assertTrue(callable(getattr(data,"parse_apple",None)))
        rows=data.parse_apple(report(self.day,[(100,"0.70","USD"),(-50,"0.70","USD"),(50,"0.42","GBP")]),VENDOR,self.day)
        totals={r[2]:r[3] for r in rows}
        self.assertEqual(totals,{"USD":Decimal("35"),"GBP":Decimal("21")})
        with self.assertRaises(data.DataError): data.parse_apple(report(self.day,[(1,1,"USD")]),VENDOR,self.day-timedelta(days=1))
        with self.assertRaises(data.DataError): data.parse_apple(report(self.day,[(0,1,"USD")]),VENDOR,self.day)
        with self.assertRaises(data.DataError): data.parse_apple(b"invalid",VENDOR,self.day)

    def test_signed_token_has_read_only_scope(self):
        self.assertTrue(callable(getattr(data,"apple_token",None)))
        token=data.apple_token({"issuer_id":ISSUER,"key_id":KID,"vendor_number":VENDOR,"private_key":self.pem.decode()},{"filter[frequency]":"DAILY"})
        head,payload,sig=token.split(".")
        dec=lambda s:base64.urlsafe_b64decode(s+"="*((-len(s))%4))
        h=json.loads(dec(head));p=json.loads(dec(payload))
        self.assertEqual(h["alg"],"ES256");self.assertEqual(h["kid"],KID)
        self.assertEqual(p["scope"],["GET /v1/salesReports?filter[frequency]=DAILY"]);self.assertEqual(p["iss"],ISSUER)
        self.assertEqual(p["aud"],"appstoreconnect-v1");self.assertLessEqual(p["exp"]-p["iat"],1200)
        s=dec(sig);self.private.public_key().verify(utils.encode_dss_signature(int.from_bytes(s[:32],"big"),int.from_bytes(s[32:],"big")),(head+"."+payload).encode(),ec.ECDSA(hashes.SHA256()))

    def test_download_token_scope_matches_actual_query(self):
        from urllib.parse import parse_qs
        from unittest.mock import MagicMock
        creds={"issuer_id":ISSUER,"key_id":KID,"vendor_number":VENDOR,"private_key":self.pem.decode()}
        content=report(self.day,[(2,"0.70","USD")])
        def respond(method,url,**kwargs):
            self.assertEqual(method,"GET")
            self.assertEqual(url,"https://api.appstoreconnect.apple.com/v1/salesReports")
            self.assertFalse(kwargs["allow_redirects"])
            payload=kwargs["headers"]["Authorization"].split(" ")[1].split(".")[1]
            claims=json.loads(base64.urlsafe_b64decode(payload+"="*((-len(payload))%4)))
            scope=claims["scope"][0]
            path,_,query=scope.partition("?")
            self.assertEqual(path,"GET /v1/salesReports")
            expected={"filter[frequency]":"DAILY","filter[reportType]":"SALES","filter[reportSubType]":"SUMMARY","filter[vendorNumber]":VENDOR,"filter[reportDate]":self.day.isoformat(),"filter[version]":"1_0"}
            self.assertEqual(kwargs["params"],expected)
            self.assertEqual(parse_qs(query),{key:[value] for key,value in expected.items()})
            self.assertEqual(len(claims["scope"]),1)
            response=MagicMock()
            response.__enter__.return_value=response
            response.status_code=200
            response.iter_content.return_value=[content]
            return response
        with patch.object(data.requests,"request",side_effect=respond):
            self.assertEqual(data.download_apple(creds,self.day),content)

    def test_report_sync_only_successful_days_no_double_count(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(CONFIG,self.form()).status_code,302)
        conn=BusinessDataConnection.objects.get(provider="apple")
        # A prior day with missing API response must not be replaced by zero.
        BusinessRevenueDaily.objects.create(provider="apple",account_digest="legacy",day=self.day-timedelta(days=1),currency="USD",amount="2")
        with patch.object(data,"apple_report_end",return_value=self.day),patch.object(data,"download_apple",side_effect=lambda creds,d: report(d,[(2,"0.70","USD")]) if d==self.day else None):
            self.assertEqual(data.sync("apple"),"OK")
            conn.refresh_from_db();self.assertEqual(conn.state,"connected")
            self.assertEqual(BusinessRevenueDaily.objects.get(provider="apple",day=self.day).amount,Decimal("1.4"))
            self.assertEqual(BusinessRevenueDaily.objects.get(provider="apple",day=self.day-timedelta(days=1)).amount,Decimal("2"))
            conn.requested=True;conn.save(update_fields=["requested"])
            self.assertEqual(data.sync("apple"),"OK")
        self.assertEqual(BusinessRevenueDaily.objects.count(),2)
        self.assertEqual(BusinessFinanceRecord.objects.count(),0)
        self.client.post(reverse("business_connection_action",args=["apple"]),{"action":"disconnect"})
        conn.refresh_from_db();self.assertEqual(conn.sealed,"");self.assertEqual(conn.state,"disconnected")

    def test_apple_all_missing_not_success(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(CONFIG,self.form()).status_code,302)
        with patch.object(data,"apple_report_end",return_value=self.day),patch.object(data,"download_apple",return_value=None):
            self.assertNotEqual(data.sync("apple"),"OK")
        self.assertIsNone(BusinessDataConnection.objects.get(provider="apple").last_success)
        self.assertFalse(BusinessRevenueDaily.objects.exists())
