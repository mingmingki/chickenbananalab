from unittest.mock import patch, Mock
import uuid,json
from django.test import TestCase,Client
from django.contrib.auth import get_user_model
from django.urls import reverse
from core import business_editorial as ed
from core.business_editorial_models import BusinessEditorialRequest
from core.business_company_models import BusinessWorkItem,BusinessBudget
from core.models import Post,BusinessJob

class EditorialTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_user("editorial-owner",is_superuser=True,is_staff=True)
        self.staff=get_user_model().objects.create_user("editorial-staff",is_staff=True)
        self.client.force_login(self.owner)
    def values(self,target="main",mode="manual"):
        return dict(target=target,mode=mode,category="tech_ai_development" if target=="main" else "tech",title="테스트 글",
                    body="직접 작성 테스트 텍스트입니다. <script>alert(1)</script>",source_url="https://example.com/article")
    def test_staff_owner_and_csrf(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("business_editorial")).status_code,302)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("business_editorial")),"ABCHICKENDBLOG")
        c=Client(enforce_csrf_checks=True);c.force_login(self.owner)
        self.assertEqual(c.post(reverse("business_editorial_submit"),{**self.values(),"request_id":uuid.uuid4()}).status_code,403)
    def test_manual_main_draft_and_idempotency(self):
        nonce=uuid.uuid4()
        url=reverse("business_editorial_submit")
        for _ in range(2):
            self.assertEqual(self.client.post(url,{**self.values(),"request_id":nonce}).status_code,302)
        self.assertEqual(BusinessEditorialRequest.objects.count(),1)
        self.assertEqual(ed.process_next(),"DRAFT_SAVED")
        post=Post.objects.get()
        self.assertFalse(post.is_published)
        self.assertIsNone(post.ai_review_passed)
        self.assertNotIn("<script>",post.content)
        self.assertIn("&lt;script&gt;",post.content)
        self.assertEqual(BusinessBudget.objects.count(),0)
        task=BusinessWorkItem.objects.get(key="editorial:"+nonce.hex)
        self.assertEqual(task.role,"agent_quality")
        self.assertEqual(task.status,"review")
        self.assertEqual(ed.process_next(),"NO_QUEUED_REQUEST")
    def test_blog_request_uses_fixed_orm_bridge(self):
        req,_=ed.queue_request(self.owner,uuid.uuid4(),self.values("blog"))
        with patch.object(ed,"BLOG_DB",Mock(is_file=Mock(return_value=True))),patch.object(ed.subprocess,"run") as run:
            def fake(cmd,**kw):
                self.assertIn("shell",cmd)
                self.assertEqual(cmd[-1],ed.BLOG_BRIDGE_CODE)
                self.assertNotIn("DJANGO_SETTINGS_MODULE",kw["env"])
                payload=json.loads(kw["input"])
                self.assertEqual(payload["category"],"tech")
                self.assertFalse(payload["ai"])
                self.assertNotIn("slug",payload)
                return Mock(stdout='ABC_EDITORIAL_RESULT:'+json.dumps({"id":123,"title":payload["title"],"slug":"test"}))
            run.side_effect=fake
            self.assertEqual(ed.process_next(),"DRAFT_SAVED")
        req.refresh_from_db()
        self.assertEqual(req.result_post_id,123)
        self.assertEqual(Post.objects.count(),0)
    def test_ai_pending_budget_and_private_review(self):
        req,_=ed.queue_request(self.owner,uuid.uuid4(),self.values("main","ai"))
        self.assertEqual(ed.process_next(),"NO_QUEUED_REQUEST")
        BusinessJob.objects.filter(key="agent_content").update(state="active")
        with patch.object(ed,"ai_write",return_value=dict(title="AI 초안",summary="설명 및 메모 기반 요약",content="<p>초안</p>",tags="앱",promo={"kakao":"한번 봐 주세요"},review_passed=False,review_note="센터 검수 5/10 미달",image=None)):
            self.assertEqual(ed.process_next(),"DRAFT_SAVED")
        post=Post.objects.get()
        self.assertFalse(post.is_published);self.assertIs(post.ai_review_passed,False)
        self.assertEqual(post.slug,"ai-초안")
        self.assertEqual(post.ai_review_note,"센터 검수 5/10 미달")
        req.refresh_from_db();self.assertEqual(req.promo,{"kakao":"한번 봐 주세요"})
    def test_invalid_cross_site_category_rejected(self):
        data={**self.values("blog"),"category":"construction_work","request_id":uuid.uuid4()}
        self.client.post(reverse("business_editorial_submit"),data)
        self.assertFalse(BusinessEditorialRequest.objects.exists())
