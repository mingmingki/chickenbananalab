from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import Client,TestCase,RequestFactory
from django.urls import reverse
from django.http import HttpResponse
from django.utils import timezone
from .business_digital import propose,build_product
from .business_pilot import prepare,start,close,results,respond,prepare_initial,review_due,recommendation
from .business_pilot_models import BusinessProductPilot,BusinessProductPilotResponse
from .business_company_models import BusinessAIReservation,BusinessWorkItem
from .business_digital_models import BusinessDigitalProduct
from .models import BusinessJob
from .middleware import VisitLogMiddleware

class ProductPilotTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("pilot_owner","owner@example.test","x")
        self.client.force_login(self.owner)
        self.product,_=propose("household-budget")
    def approved(self):
        self.assertTrue(build_product(self.product.pk))
        self.product.refresh_from_db()
        self.product.state="approved";self.product.approved_by=self.owner
        self.product.approved_at=timezone.now();self.product.review_note="Checked calculations and rights"
        self.product.save(update_fields=["state","approved_by","approved_at","review_note"])
        return self.product
    def pilot(self,active=False):
        self.approved()
        pilot,new=prepare(self.product.pk);self.assertTrue(new)
        if active:
            self.assertTrue(start(pilot.pk,self.owner));pilot.refresh_from_db()
        return pilot
    def test_approval_and_snapshot(self):
        self.assertEqual(prepare(self.product.pk),(None,False))
        p=self.pilot()
        self.assertEqual(prepare(self.product.pk),(p,False))
        self.assertEqual(self.client.get(reverse("business_pilot_survey",args=[p.token])).status_code,404)
        url=reverse("business_pilot_action",args=[p.pk])
        self.assertEqual(self.client.post(url,{"action":"start"}).status_code,400)
        self.assertEqual(self.client.get(reverse("business_pilot_preview",args=[p.pk])).status_code,200)
        self.product.suggested_price_krw=8800;self.product.save(update_fields=["suggested_price_krw"])
        self.assertFalse(start(p.pk,self.owner))
        self.assertEqual(p.state,"draft")
    def test_corrupt_artifact_not_prepared_or_started(self):
        self.approved()
        self.product.artifact=b"bad";self.product.save(update_fields=["artifact"])
        self.assertEqual(prepare(self.product.pk),(None,False))
    def test_public_explicit_and_cookie_dedup(self):
        p=self.pilot()
        action=reverse("business_pilot_action",args=[p.pk])
        jobs=list(BusinessJob.objects.values_list("pk","state","run_requested"))
        self.assertRedirects(self.client.post(action,{"action":"start","reviewed":"yes","publish_confirm":"yes","no_payment":"yes"}),reverse("business_pilot"))
        path=reverse("business_pilot_survey",args=[p.token])
        submit=reverse("business_pilot_submit",args=[p.token])
        c=Client(enforce_csrf_checks=True)
        self.assertEqual(c.post(submit,{"choice":"yes"}).status_code,403)
        response=c.get(path,secure=True)
        self.assertContains(response,"구매 의향 조사")
        self.assertContains(response,"차액 +20,000원")
        self.assertEqual(response["X-Robots-Tag"],"noindex, nofollow")
        self.assertEqual(response.cookies["abc_pilot_response"]["path"],path)
        self.assertTrue(response.cookies["abc_pilot_response"]["httponly"])
        self.assertTrue(response.cookies["abc_pilot_response"]["secure"])
        self.assertEqual(BusinessProductPilotResponse.objects.count(),0)
        csrf=c.cookies["csrftoken"].value
        response=c.post(submit,{"choice":"yes","csrfmiddlewaretoken":csrf},secure=True,HTTP_REFERER="https://testserver"+path)
        self.assertContains(response,"응답이 기록되었습니다.")
        self.assertEqual(BusinessProductPilotResponse.objects.count(),1)
        self.assertContains(c.post(submit,{"choice":"price","csrfmiddlewaretoken":csrf},secure=True,HTTP_REFERER="https://testserver"+path),"중복 집계하지 않았습니다.")
        p.refresh_from_db()
        self.assertEqual(results(p)["yes"],1)
        self.assertEqual(results(p)["total"],1)
        self.assertFalse(results(p)["sufficient"])
        self.assertEqual(self.client.post(submit,{"choice":"yes"}).status_code,400)
        self.assertEqual(Client().post(submit,{"choice":"yes"}).status_code,400)
        self.assertEqual(list(BusinessJob.objects.values_list("pk","state","run_requested")),jobs)
        self.assertEqual(BusinessAIReservation.objects.count(),0)
        self.assertFalse(VisitLogMiddleware(lambda r:HttpResponse()).should_track(RequestFactory().get(path),HttpResponse()))
    def test_expiry_stop_and_repeat(self):
        p=self.pilot(active=True)
        path=reverse("business_pilot_survey",args=[p.token])
        self.assertEqual(Client().get(path).status_code,200)
        self.assertTrue(respond(p.token,"a"*64,"price"))
        self.assertFalse(respond(p.token,"a"*64,"yes"))
        self.assertIsNone(respond(p.token,"b"*64,"invalid"))
        self.assertFalse(close(p.pk))
        past=timezone.now()-timedelta(days=1)
        BusinessProductPilot.objects.filter(pk=p.pk).update(ends_at=past)
        self.assertEqual(Client().get(path).status_code,404)
        self.assertIsNone(respond(p.token,"b"*64,"yes"))
        self.assertTrue(close(p.pk))
        p.refresh_from_db();self.assertEqual(p.state,"completed")
        self.assertIn("표본 부족",recommendation(p))
        self.assertTrue(BusinessWorkItem.objects.filter(key=f"pilot-review:{p.pk}").exists())
        q,new=prepare(self.product.pk);self.assertTrue(new);self.assertNotEqual(q.token,p.token)
        self.assertTrue(close(q.pk,stop=True))
        self.assertFalse(start(q.pk,self.owner))
    def test_ceo_drafts_and_review_never_publish(self):
        self.approved()
        BusinessJob.objects.filter(key="agent_ceo").update(state="paused")
        self.assertEqual(prepare_initial(),0)
        BusinessJob.objects.filter(key="agent_ceo").update(state="active")
        self.assertEqual(prepare_initial(),1)
        self.assertEqual(prepare_initial(),0)
        p=BusinessProductPilot.objects.get()
        self.assertEqual(p.state,"draft")
        self.assertIsNone(p.started_at)
        self.assertTrue(start(p.pk,self.owner))
        self.assertEqual(review_due(timezone.now()+timedelta(days=8)),1)
        p.refresh_from_db();self.assertEqual(p.state,"completed")
        self.assertFalse(results(p)["target_met"])
    def test_permissions_and_csrf(self):
        p=self.pilot()
        page=reverse("business_pilot")
        self.assertContains(self.client.get(page),"구매 의향 실험")
        c=Client();self.assertEqual(c.get(page).status_code,302)
        c.force_login(get_user_model().objects.create_user("staff",is_staff=True))
        self.assertEqual(c.get(page).status_code,302)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post(reverse("business_pilot_action",args=[p.pk]),{"action":"stop"}).status_code,403)
    def test_sample_threshold(self):
        p=self.pilot(active=True)
        for n in range(20):
            self.assertTrue(respond(p.token,f"{n:064x}","yes" if n<5 else "features"))
        self.assertTrue(results(p)["target_met"])
        self.assertEqual(results(p)["pct"],25)

    def test_channel_attribution_first_link_only_and_private_drafts(self):
        from .business_pilot import channel_results
        p=self.pilot()
        board=reverse("business_pilot")
        self.assertNotContains(self.client.get(board),"해외 채널 영어 초안")
        self.assertTrue(start(p.pk,self.owner))
        response=self.client.get(board)
        self.assertContains(response,"해외 채널 영어 초안")
        self.assertContains(response,"src=global")
        self.assertContains(response,"currently in Korean")
        path=reverse("business_pilot_survey",args=[p.token])
        submit=reverse("business_pilot_submit",args=[p.token])
        c=Client()
        self.assertEqual(c.get(path,{"src":"blog"},secure=True).status_code,200)
        self.assertEqual(c.get(path,{"src":"global"},secure=True).status_code,200)
        self.assertEqual(c.post(submit,{"choice":"yes"},secure=True).status_code,200)
        self.assertEqual(c.post(submit,{"choice":"price"},secure=True).status_code,200)
        c2=Client();c2.get(path,{"src":"bad source"},secure=True)
        self.assertEqual(c2.post(submit,{"choice":"price"},secure=True).status_code,200)
        rows={x["label"]:x for x in channel_results(p)}
        self.assertEqual(rows["국내 블로그"]["total"],1)
        self.assertEqual(rows["국내 블로그"]["yes"],1)
        self.assertEqual(rows["해외 커뮤니티"]["total"],0)
        self.assertEqual(rows["직접 링크"]["total"],1)
        self.assertTrue(close(p.pk,stop=True))
        self.assertNotContains(self.client.get(board),"해외 채널 영어 초안")
