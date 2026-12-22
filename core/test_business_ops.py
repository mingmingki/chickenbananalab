from datetime import timedelta
from io import BytesIO
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from . import business_ops as ops, business_autoblog as auto, business_editorial as ed
from .business_ops_models import BusinessAsset, BusinessLearningDay
from .business_flow_models import BusinessPolicy
from .models import BusinessJob

URL="https://blog.google/products/chrome/example/"
# 순위 학습은 예전 글감(연구·AI 발표)도 주제로 나눈다. 자동 블로그 글감에서는 2026-12-22부터 빠졌다.
AI_URL="https://blog.google/innovation-and-ai/models-and-research/gemini-models/example/"
TEXT="Official technical evidence on software features and limitations. "*30

class OperationsTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("opsowner","owner@example.com","test-only")
        self.client.force_login(self.owner)

    def test_asset_private_deduplicated(self):
        b=BytesIO()
        Image.new("RGB",(64,64),"blue").save(b,"PNG")
        kw=dict(name="test",rights="owned",category="기타")
        a,created=ops.store_asset(b.getvalue(),**kw)
        self.assertTrue(created)
        self.assertFalse(ops.store_asset(b.getvalue(),**kw)[1])
        self.assertEqual(BusinessAsset.objects.count(),1)
        self.assertEqual(bytes(a.data)[:2],b"\xff\xd8")
        with self.assertRaises(ValueError):
            ops.store_asset(b.getvalue(),name="x",rights="licensed",category="기타")
        path=reverse("business_asset_image",kwargs={"pk":a.pk})
        response=self.client.get(path)
        self.assertEqual(response.status_code,200)
        self.assertIn("private",response["Cache-Control"])
        self.assertIn("no-store",response["Cache-Control"])
        self.client.logout()
        self.assertEqual(self.client.get(path).status_code,302)
        self.client.force_login(get_user_model().objects.create_user("ordinary"))
        self.assertEqual(self.client.get(path).status_code,302)

    def test_controls(self):
        qs=BusinessJob.objects.filter(key__in=ops.EMPLOYEES)
        qs.update(state="paused",run_requested=False)
        path=reverse("business_ops_control")
        self.assertEqual(self.client.post(path,{"action":"start"}).status_code,302)
        self.assertEqual(qs.filter(state="active").count(),9)
        self.assertEqual(self.client.post(path,{"action":"pause"}).status_code,302)
        self.assertFalse(qs.filter(state="active").exists())
        self.client.post(path,{"action":"run"})
        self.assertFalse(qs.filter(state="active").exists())
        self.client.post(path,{"action":"publish_on"})
        self.assertTrue(BusinessPolicy.current().auto_publish)
        self.client.post(path,{"action":"publish_off"})
        self.assertFalse(BusinessPolicy.current().auto_publish)

    def test_learning_uses_observed_samples(self):
        now=timezone.now()
        while timezone.localdate(now).day%3==0:
            now+=timedelta(days=1)
        BusinessLearningDay.objects.create(day=timezone.localdate(now),observations={"topics":{
            "AI":{"samples":2,"views_per_day":5},"chrome":{"samples":1,"views_per_day":100}}})
        a=("Chrome","https://blog.google/products/chrome/test/",now,TEXT)
        b=("AI",AI_URL,now-timedelta(hours=3),TEXT)
        self.assertEqual(ops.rank_sources([a,b],now),[b,a])
        snap=ops.learn(now)
        self.assertEqual(len(snap["agents"]),9)
        self.assertEqual(snap["topics"],{})
        self.assertEqual(ops.rank_sources([a,b],now),[a,b])

    def test_auto_publish_fail_closed(self):
        now=timezone.now()
        BusinessJob.objects.filter(key__in=auto.ROLES).update(state="active")
        with patch.object(auto,"candidates",return_value=iter([("Title",URL,now,TEXT)])):
            self.assertEqual(auto.queue_daily(now),"AUTO_BLOG_QUEUED")
        req=ed.BusinessEditorialRequest.objects.get()
        p=dict(note="센터 검수 9/10 통과",content=URL,passed=True,image="data",summary="summary")
        self.assertFalse(ed.eligible_auto_blog(req,p))
        policy=BusinessPolicy.current()
        policy.auto_publish=True
        policy.save()
        self.assertTrue(ed.eligible_auto_blog(req,p))
        for change in ({"passed":False},{"note":"센터 검수 8/10 통과"},{"image":""},{"content":""}):
            self.assertFalse(ed.eligible_auto_blog(req,{**p,**change}))
        req.requester=self.owner
        self.assertFalse(ed.eligible_auto_blog(req,p))
        req.requester=None
        BusinessJob.objects.filter(key="agent_quality").update(state="paused")
        self.assertFalse(ed.eligible_auto_blog(req,p))
