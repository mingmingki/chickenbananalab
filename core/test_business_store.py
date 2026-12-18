import base64,hashlib,json
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch,MagicMock
from django.contrib.auth import get_user_model
from django.test import Client,TestCase,override_settings
from django.urls import reverse
from django.utils import timezone
from django.db import IntegrityError,transaction
from .business_digital import propose,build_product
from .business_store_models import BusinessTestListing,BusinessTestOrder
from .business_company_models import BusinessFinanceRecord,BusinessAIReservation
from .models import BusinessJob
from . import business_store as store
from . import business_store_gateway as gateway
from . import business_store_views as views

TEST_CONFIG=dict(ABC_STORE_NICE_SANDBOX_ENABLED=True,ABC_STORE_NICE_SANDBOX_CLIENT_KEY="S2_fakeclient1234567890",ABC_STORE_NICE_SANDBOX_SECRET_KEY="fakesecret1234567890",ABC_STORE_NICE_SANDBOX_ORIGIN="https://www.abchickend.com",SITE_DOMAIN="www.abchickend.com")
@override_settings(**TEST_CONFIG)
class StoreTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("storeowner","owner@example.test","unused")
        self.client.force_login(self.owner)
        self.product,_=propose("household-budget")
    def approved(self):
        self.assertTrue(build_product(self.product.pk))
        self.product.refresh_from_db()
        self.product.state="approved";self.product.approved_by=self.owner
        self.product.approved_at=timezone.now();self.product.review_note="Checked calculations and rights"
        self.product.save(update_fields=["state","approved_by","approved_at","review_note"])
        return self.product
    def listing(self):
        self.approved()
        l,new=store.prepare_listing(self.product.pk);self.assertTrue(new)
        self.assertTrue(store.set_listing(l.pk,True));l.refresh_from_db()
        return l
    def order(self):
        l=self.listing()
        o,new=store.make_order(l.pk,self.owner);self.assertTrue(new)
        return o
    def payment(self,o,key="TestPaymentTid001",status="paid",balance=None,**kwargs):
        if balance is None:balance=o.amount_krw
        edi="2026-12-19T12:00:00+09:00"
        signature=hashlib.sha256((key+str(o.amount_krw)+edi+TEST_CONFIG["ABC_STORE_NICE_SANDBOX_SECRET_KEY"]).encode()).hexdigest()
        return dict(resultCode="0000",tid=key,orderId=o.order_id,amount=o.amount_krw,
                    currency="KRW",payMethod="card",status=status,balanceAmt=balance,ediDate=edi,signature=signature,**kwargs)
    def auth(self,o):
        token="FAKEAUTHTOKEN"
        client=TEST_CONFIG["ABC_STORE_NICE_SANDBOX_CLIENT_KEY"]
        amount=str(o.amount_krw)
        sign=hashlib.sha256((token+client+amount+TEST_CONFIG["ABC_STORE_NICE_SANDBOX_SECRET_KEY"]).encode()).hexdigest()
        return dict(authResultCode="0000",clientId=client,authToken=token,signature=sign,
                    orderId=o.order_id,amount=amount,tid="TestPaymentTid001",mallReserved=views.sign_state(o))
    def test_config_fail_closed(self):
        self.assertIsNotNone(gateway.config())
        with self.assertRaises(gateway.GatewayError):
            gateway._request("https://other.example/confirm","POST",{})
        for overrides in ({"ABC_STORE_NICE_SANDBOX_ENABLED":False},{"ABC_STORE_NICE_SANDBOX_SECRET_KEY":"live_sk_not_allowed"},
                          {"ABC_STORE_NICE_SANDBOX_CLIENT_KEY":"live_ck_not_allowed"},
                          {"ABC_STORE_NICE_SANDBOX_ORIGIN":"https://other.example"},{"ABC_STORE_NICE_SANDBOX_ORIGIN":"https://www.abchickend.com/path"}):
            with self.settings(**overrides):self.assertIsNone(gateway.config())
        with self.settings(ABC_STORE_NICE_SANDBOX_ENABLED=False):
            with self.assertRaises(gateway.GatewayError):
                gateway._request(gateway.API+"/TestPaymentTid001","POST",{})
            l=self.listing();self.assertEqual(store.make_order(l.pk,self.owner),(None,False))
    def test_listing_only_approved_snapshot(self):
        self.assertEqual(store.prepare_listing(self.product.pk),(None,False))
        l=self.listing();self.assertTrue(store.valid_listing(l))
        self.assertEqual(store.prepare_listing(self.product.pk),(l,False))
        self.product.suggested_price_krw=8800;self.product.save(update_fields=["suggested_price_krw"])
        self.assertEqual(store.make_order(l.pk,self.owner),(None,False))
        self.assertFalse(store.set_listing(l.pk,True))
        self.assertEqual(l.price_krw,6600)
    def test_corrupt_listing_disallowed(self):
        l=self.listing()
        l.artifact=b"bad";l.save(update_fields=["artifact"])
        self.assertFalse(store.set_listing(l.pk,True))
        self.assertEqual(store.make_order(l.pk,self.owner),(None,False))
    def test_order_identity_price_and_duplicate(self):
        o=self.order()
        self.assertEqual(store.make_order(o.listing_id,self.owner),(o,False))
        with patch("core.business_store.gateway.confirm") as confirm:
            self.assertFalse(store.verify_order(o.pk,self.owner,o.order_id,"1","TestPaymentTid001"))
            self.assertFalse(store.verify_order(o.pk,self.owner,"another","6600","TestPaymentTid001"))
            self.assertFalse(store.verify_order(o.pk,self.owner,o.order_id,"6600","http://bad"))
            confirm.assert_not_called()
        with patch("core.business_store.gateway.confirm",return_value=self.payment(o)) as confirm:
            self.assertTrue(store.verify_order(o.pk,self.owner,o.order_id,"6600","TestPaymentTid001"))
            self.assertFalse(store.verify_order(o.pk,self.owner,o.order_id,"6600","TestPaymentTid001"))
            confirm.assert_called_once()
        o.refresh_from_db();self.assertEqual(o.state,"approved")
        self.assertEqual(o.payment_key,"TestPaymentTid001")
        self.assertEqual(store.metrics(self.owner)["simulated"],6600)
        self.assertEqual(BusinessFinanceRecord.objects.count(),0)
    def test_provider_mismatch_and_unknown_never_grant(self):
        o=self.order()
        invalid=self.payment(o);invalid["amount"]=1
        with patch("core.business_store.gateway.confirm",return_value=invalid):
            self.assertFalse(store.verify_order(o.pk,self.owner,o.order_id,"6600","TestPaymentTid001"))
        o.refresh_from_db();self.assertEqual(o.state,"pending")
        with patch("core.business_store.gateway.lookup",side_effect=gateway.GatewayError()):
            self.assertIsNone(store.download(o.pk,self.owner))
        with patch("core.business_store.gateway.lookup",return_value=self.payment(o)):
            self.assertTrue(store.reconcile(o.pk,self.owner))
        o.refresh_from_db();self.assertEqual(o.state,"approved")
    def test_timeout_recovered_by_lookup_only(self):
        o=self.order()
        with patch("core.business_store.gateway.confirm",side_effect=gateway.GatewayError()) as confirm:
            self.assertFalse(store.verify_order(o.pk,self.owner,o.order_id,"6600","TestPaymentTid001"))
            self.assertFalse(store.verify_order(o.pk,self.owner,o.order_id,"6600","TestPaymentTid001"))
            confirm.assert_called_once()
        o.refresh_from_db();self.assertEqual(o.state,"pending")
        with patch("core.business_store.gateway.lookup",return_value=self.payment(o)) as lookup:
            data,name=store.download(o.pk,self.owner);self.assertEqual(data,bytes(o.listing.artifact));self.assertTrue(name.endswith(".zip"))
            lookup.assert_called_once()
        o.refresh_from_db();self.assertEqual(o.downloads,1)
    def test_revoked_and_partial_cancel(self):
        o=self.order()
        with patch("core.business_store.gateway.confirm",return_value=self.payment(o)):
            self.assertTrue(store.verify_order(o.pk,self.owner,o.order_id,"6600","TestPaymentTid001"))
        with patch("core.business_store.gateway.lookup",return_value=self.payment(o,status="partialCancelled",balance=100)):
            self.assertIsNone(store.download(o.pk,self.owner))
        o.refresh_from_db();self.assertEqual(o.state,"revoked")
        with patch("core.business_store.gateway.lookup",return_value=self.payment(o)) as lookup:
            self.assertIsNone(store.download(o.pk,self.owner));lookup.assert_not_called()
        self.assertEqual(store.metrics(self.owner)["simulated"],0)
    def test_permissions_and_return_get_no_side_effect(self):
        o=self.order()
        url=reverse("business_test_order",args=[o.token])
        callback=reverse("business_test_return",args=[o.token])
        action=reverse("business_test_order_action",args=[o.token])
        dl=reverse("business_test_download",args=[o.token])
        data=self.auth(o)
        self.assertEqual(Client().get(url).status_code,404)
        other=get_user_model().objects.create_superuser("other","other@example.test","unused")
        c=Client();c.force_login(other);self.assertEqual(c.get(url).status_code,404)
        self.assertEqual(c.post(dl).status_code,404)
        self.assertEqual(self.client.get(dl).status_code,405)
        response=self.client.get(url)
        self.assertContains(response,"S2_fakeclient1234567890")
        self.assertNotContains(response,"fakesecret1234567890")
        self.assertEqual(response["Referrer-Policy"],"no-referrer")
        self.assertContains(response,"https://sandbox-pay.nicepay.co.kr/v1/js/")
        self.assertNotContains(response,"tosspayments")
        with patch("core.business_store.gateway.confirm") as confirm:
            self.assertEqual(self.client.get(callback,data).status_code,405)
            self.assertEqual(self.client.post(callback,"amount=1",content_type="application/x-www-form-urlencoded").status_code,400)
            from urllib.parse import urlencode
            no_session=Client(enforce_csrf_checks=True)
            for bad in ({"signature":"0"*64},{"mallReserved":"invalid"},{"clientId":"other"},{"orderId":"other"},{"tid":"../"}):
                self.assertEqual(no_session.post(callback,urlencode({**data,**bad}),content_type="application/x-www-form-urlencoded").status_code,400)
            returned=no_session.post(callback,urlencode(data),content_type="application/x-www-form-urlencoded")
            self.assertEqual(returned.status_code,303)
            ticket=parse_qs(urlsplit(returned["Location"]).query)["auth"][0]
            self.assertContains(self.client.get(returned["Location"]),"아직 결제 승인이 아닙니다")
            self.assertEqual(c.get(returned["Location"]).status_code,404)
            confirm.assert_not_called()
        o.refresh_from_db();self.assertEqual(o.state,"created")
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        action_data={"action":"confirm","test_only":"yes","auth_ticket":ticket}
        self.assertEqual(csrf.post(action,action_data).status_code,403)
        self.assertEqual(self.client.post(action,{"action":"confirm",**data}).status_code,400)
        self.assertEqual(self.client.post(action,{**action_data,"auth_ticket":"tampered"}).status_code,400)
        before=list(BusinessJob.objects.values_list("pk","state","run_requested"))
        with patch("core.business_store.gateway.confirm",return_value=self.payment(o)):
            self.assertRedirects(self.client.post(action,action_data),url)
        with patch("core.business_store.gateway.lookup",return_value=self.payment(o)):
            self.assertEqual(self.client.post(dl).status_code,200)
            self.assertEqual(c.post(dl).status_code,404)
        self.assertEqual(list(BusinessJob.objects.values_list("pk","state","run_requested")),before)
        self.assertEqual(BusinessAIReservation.objects.count(),0)
        self.assertEqual(BusinessFinanceRecord.objects.count(),0)
    def test_gateway_request_shape_no_live_key(self):
        o=self.order();o.payment_key="TestPaymentTid001"
        mock=MagicMock();mock.__enter__.return_value.geturl.return_value=gateway.API+"/TestPaymentTid001"
        mock.__enter__.return_value.read.return_value=json.dumps(self.payment(o)).encode()
        with patch("core.business_store_gateway.build_opener") as opener:
            opener.return_value.open.return_value=mock
            self.assertEqual(gateway.confirm(o)["status"],"paid")
            request=opener.return_value.open.call_args.args[0]
            self.assertEqual(request.get_method(),"POST")
            self.assertEqual(request.full_url,gateway.API+"/TestPaymentTid001")
            self.assertEqual(json.loads(request.data),{"amount":6600})
            self.assertEqual(request.get_header("Authorization"),"Basic "+base64.b64encode(b"S2_fakeclient1234567890:fakesecret1234567890").decode())
            self.assertIsNone(request.get_header("Idempotency-key"))
    def test_legacy_toss_configuration_rejected(self):
        with self.settings(ABC_STORE_NICE_SANDBOX_ENABLED=False,ABC_STORE_TEST_ENABLED=True,
                           ABC_STORE_TEST_CLIENT_KEY="test_ck_fakevalue123",ABC_STORE_TEST_SECRET_KEY="test_sk_fakevalue123"):
            self.assertIsNone(gateway.config())
    def test_signature_required_for_provider_result(self):
        o=self.order()
        response=self.payment(o);response["signature"]="0"*64
        with patch("core.business_store.gateway.confirm",return_value=response):
            self.assertFalse(store.verify_order(o.pk,self.owner,o.order_id,"6600","TestPaymentTid001"))
        o.refresh_from_db();self.assertEqual(o.state,"pending")
        with patch("core.business_store.gateway.lookup",return_value=response):
            self.assertIsNone(store.download(o.pk,self.owner))
    def test_board_and_listing_owner_only(self):
        page=reverse("business_test_store")
        self.assertEqual(Client().get(page).status_code,302)
        self.approved();self.assertContains(self.client.get(page),"검수 완료 상품")
        r=self.client.post(reverse("business_test_listing_prepare",args=[self.product.pk]));self.assertRedirects(r,page)
        l=BusinessTestListing.objects.get()
        self.assertFalse(l.enabled)
        action=reverse("business_test_listing_action",args=[l.pk])
        self.assertEqual(self.client.post(action,{"action":"enable"}).status_code,400)
        self.assertRedirects(self.client.post(action,{"action":"enable","test_only":"yes"}),page)
        self.assertContains(self.client.get(page),"가상 승인액")
        with self.settings(ABC_STORE_NICE_SANDBOX_ENABLED=False):
            self.assertContains(self.client.get(page),"결제 테스트 비활성화")
            self.assertEqual(self.client.post(reverse("business_test_order_create",args=[l.pk]),{"test_only":"yes"}).status_code,400)
