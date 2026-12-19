import hashlib
import hmac
import json
import os
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from core import business_company as company
from core import business_editorial as ed
from core import business_flow as flow
from core import business_writer as writer
from core.business_company_models import BusinessBudget, BusinessFinanceRecord, BusinessWorkItem
from core.business_connection_models import BusinessDataAudit
from core.business_editorial_models import BusinessEditorialRequest
from core.business_flow_models import BusinessPolicy, BusinessProject, BusinessPromotion, BusinessPromotionDay
from core.management.commands import run_business_content_agent as news
from core.models import BusinessJob, Post, PostPublishPlan, VisitLog

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 27_0 like Mac OS X) AppleWebKit/605.1.15"
FACTS = "사진에서 얼굴을 찾아 자동으로 보정\n네 컷 사진 만들기\n인터넷 없이 기기에서 처리"


def answer(**changes):
    body = "현장에서 사진을 정리할 때 순서를 정해 두면 빠진 사진을 바로 찾을 수 있어요. " * 8
    data = {
        "title": "사진 보정 앱을 고를 때 볼 것", "summary": "사진 보정 앱을 고를 때 무엇을 보면 좋은지 세 가지로 정리했어요.", "tags": ["사진", "#앱"],
        "sections": [{"heading": f"소제목 {n}", "paragraphs": [f"{n}번째 내용입니다. " + body], "items": ["하나", "둘", "셋"] if n == 1 else []}
                     for n in range(1, 5)],
        "image": "책상 위 카메라", "promo": {"kakao": "사진 앱 하나 봐 주세요", "threads": "사진 정리 귀찮죠", "unknown": "버림"},
    }
    return json.dumps({**data, **changes}, ensure_ascii=False)


GOOD_REVIEW = json.dumps({"score": 9, "critical": [], "problems": []})
BAD_REVIEW = json.dumps({"score": 4, "critical": ["SOURCE에 없는 가격"], "problems": []})


class FlowCase(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user("flow-owner", is_staff=True, is_superuser=True)
        self.staff = users.create_user("flow-staff", is_staff=True)
        self.client.force_login(self.owner)
        BusinessJob.objects.filter(key="agent_content").update(state="active")

    def project(self, **values):
        return BusinessProject.objects.create(**{"name": "CAMERA PRO", "summary": "사진 보정 앱", "facts": FACTS, "stage": "qa", **values})


class WriterTests(TestCase):
    def write(self, *answers, **options):
        with patch.object(writer.gpt_ai, "generate_text", side_effect=answers) as call, \
                patch.object(writer.gpt_ai, "generate_image", return_value=b"jpeg") as image:
            values = {"site": "blog", "purpose": "general", "topic": "주제", "source": "확인된 사실", **options}
            return writer.write_article(**values), call, image

    def test_passes_first_time(self):
        draft, call, image = self.write(answer(), GOOD_REVIEW, with_image=True)
        self.assertTrue(draft["review_passed"], draft["review_note"])
        self.assertEqual((call.call_count, draft["image"], draft["tags"]), (2, b"jpeg", "사진, 앱"))
        self.assertEqual(set(draft["promo"]), {"kakao", "threads"})
        self.assertIn("확인된 사실", call.call_args_list[1].args[0])

    def test_rewrites_once_with_the_reasons(self):
        draft, call, image = self.write(answer(), BAD_REVIEW, answer(title="고쳐 쓴 사진 앱 글"), GOOD_REVIEW, with_image=True)
        self.assertTrue(draft["review_passed"])
        self.assertEqual(draft["title"], "고쳐 쓴 사진 앱 글")
        self.assertIn("SOURCE에 없는 가격", call.call_args_list[2].args[0])
        self.assertIn("한 번 고쳐 씀", draft["review_note"])

    def test_still_bad_stays_failed_without_image(self):
        draft, call, image = self.write(answer(), BAD_REVIEW, answer(), BAD_REVIEW, with_image=True)
        self.assertFalse(draft["review_passed"])
        self.assertEqual(call.call_count, 4)
        image.assert_not_called()

    def test_failed_rewrite_keeps_first_draft(self):
        draft, _call, _image = self.write(answer(), BAD_REVIEW, "엉뚱한 답")
        self.assertFalse(draft["review_passed"])
        self.assertIn("SOURCE에 없는 가격", draft["review_note"])

    def test_machine_check_uses_site_posts(self):
        rendered = writer.render(json.loads(answer()))
        draft, _call, _image = self.write(answer(), GOOD_REVIEW, answer(), GOOD_REVIEW, existing=[(rendered["title"], "x")])
        self.assertFalse(draft["review_passed"])

    def test_markup_is_escaped(self):
        data = json.loads(answer())
        data["sections"][0]["paragraphs"] = ["<script>alert(1)</script>"]
        data["sections"][0]["items"] = ["<img onerror=x>"]
        html = writer.render(data)["content"]
        self.assertNotIn("<script>", html)
        self.assertNotIn("<img", html)

    def test_bad_shapes(self):
        for changes in ({"sections": []}, {"title": ""}, {"sections": ["x"] * 4}, {"summary": 3}):
            with self.assertRaises(writer.WriterError):
                writer.render(json.loads(answer(**changes)))


class StageTests(FlowCase):
    def test_release_starts_posts_for_both_sites(self):
        project = self.project()
        self.assertEqual(flow.set_stage(project, "released"), ["QUEUED", "QUEUED"])
        requests = BusinessEditorialRequest.objects.order_by("target")
        self.assertEqual([(r.target, r.purpose, r.category) for r in requests], [("blog", "intro", "tech"), ("main", "intro", "program")])
        self.assertIn("네 컷 사진 만들기", requests[0].body)
        self.assertIn("출시함", requests[0].body)
        self.assertTrue(BusinessWorkItem.objects.filter(key=f"flow:{project.pk}:link", status="queued").exists())
        # 되돌렸다가 다시 와도 같은 글을 또 맡기지 않는다.
        flow.set_stage(project, "store")
        self.assertEqual(flow.set_stage(project, "released"), ["ALREADY", "ALREADY"])

    def test_before_release_the_source_says_so(self):
        project = self.project(price="9,900원")
        self.assertEqual(flow.queue_draft(project, "main", "intro"), "NOT_RELEASED")
        self.assertEqual(flow.queue_draft(project, "main", "devlog"), "QUEUED")
        body = BusinessEditorialRequest.objects.get().body
        self.assertIn("아직 출시 전", body)
        self.assertNotIn("9,900원", body)

    def test_guards(self):
        self.assertEqual(flow.queue_draft(self.project(name="A", facts="하나"), "main", "devlog"), "FACTS_NEEDED")
        self.assertEqual(flow.queue_draft(self.project(name="B", stage="unset"), "main", "devlog"), "STAGE_NEEDED")
        project = self.project(name="C")
        BusinessJob.objects.filter(key="agent_content").update(state="paused")
        self.assertEqual(flow.queue_draft(project, "main", "devlog"), "PAUSED")
        BusinessJob.objects.filter(key="agent_content").update(state="active")
        BusinessBudget.objects.create(month=company.month_start(), cap_krw=1000, reserved_krw=600)
        self.assertEqual(flow.queue_draft(project, "main", "devlog"), "BUDGET")
        self.assertFalse(BusinessEditorialRequest.objects.exists())

    def test_auto_draft_can_be_off(self):
        flow.set_policy(auto_draft=False, auto_publish=False, monthly_cap_krw=30000, app_rules="")
        self.assertEqual(flow.set_stage(self.project(), "released"), [])
        self.assertFalse(BusinessEditorialRequest.objects.exists())

    def test_tasks_close_by_themselves(self):
        project = self.project(stage="build", summary="", facts="")
        flow.sync_tasks(project)
        key = f"flow:{project.pk}:facts"
        self.assertEqual(BusinessWorkItem.objects.get(key=key).status, "queued")
        project.summary, project.facts = "소개", FACTS
        project.save()
        flow.sync_tasks(project)
        self.assertEqual(BusinessWorkItem.objects.get(key=key).status, "done")

    def test_failed_draft_can_be_asked_again(self):
        project = self.project()
        self.assertEqual(flow.queue_draft(project, "main", "devlog"), "QUEUED")
        self.assertEqual(flow.queue_draft(project, "main", "devlog"), "ALREADY")
        BusinessEditorialRequest.objects.update(state="failed")
        self.assertEqual(flow.queue_draft(project, "main", "devlog"), "QUEUED")

    def test_growth_adds_one_post_at_a_time(self):
        project = self.project(stage="growth")
        now = timezone.now()
        self.assertEqual(flow.grow(now), 1)
        self.assertEqual(flow.grow(now), 0)
        BusinessEditorialRequest.objects.update(state="saved", published_at=now)
        self.assertEqual(flow.grow(now), 0)
        BusinessEditorialRequest.objects.update(created_at=now - timedelta(days=30))
        self.assertEqual(flow.grow(now), 1)
        self.assertEqual(list(project.requests.order_by("pk").values_list("target", flat=True)), ["main", "blog"])


class PublishToPromotionTests(FlowCase):
    def run_draft(self):
        project = self.project(stage="released", store_url="https://apps.apple.com/kr/app/id1")
        flow.queue_draft(project, "main", "intro")
        with patch.object(writer.gpt_ai, "is_configured", return_value=True), \
                patch.object(writer.gpt_ai, "generate_text", side_effect=[answer(), GOOD_REVIEW]), \
                patch.object(writer.gpt_ai, "generate_image") as image:
            self.assertEqual(ed.process_next(), "DRAFT_SAVED")
            image.assert_not_called()
        return project, Post.objects.get()

    def test_draft_to_promotion_to_click(self):
        project, post = self.run_draft()
        self.assertFalse(post.is_published)
        self.assertTrue(post.ai_review_passed)
        self.assertEqual(post.slug, "사진-보정-앱을-고를-때-볼-것")
        self.assertIn("https://apps.apple.com/kr/app/id1", post.content)
        self.assertEqual(BusinessBudget.objects.get().reserved_krw, ed.RESERVE_KRW)
        self.assertEqual(flow.sync_published(), 0)
        self.assertFalse(BusinessPromotion.objects.exists())

        post.is_published = True
        post.save()
        self.assertEqual(flow.sync_published(), 1)
        self.assertEqual(flow.sync_published(), 0)
        promos = {p.channel: p for p in BusinessPromotion.objects.all()}
        self.assertEqual(len(promos), 5)
        self.assertEqual(promos["kakao"].body, "사진 앱 하나 봐 주세요")
        self.assertIn(post.title, promos["naver"].body)
        self.assertEqual(promos["kakao"].project, project)
        self.assertEqual(BusinessWorkItem.objects.get(kind="editorial_draft").status, "done")

        go = reverse("business_go", args=[promos["kakao"].code])
        visitor = Client()
        response = visitor.get(go, HTTP_USER_AGENT=IPHONE + " KAKAOTALK 26.1")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("https://www.abchickend.com/post/"))
        self.assertIn("utm_source=kakao", response["Location"])
        self.assertIn("noindex", response["X-Robots-Tag"])
        visitor.get(go, HTTP_USER_AGENT=IPHONE + " NAVER(inapp; search; 2000)")
        for robot in ("kakaotalk-scrap/1.0", "facebookexternalhit/1.1", "Mozilla/5.0 (compatible; Yeti/1.1)", ""):
            visitor.get(go, HTTP_USER_AGENT=robot)
        visitor.head(go, HTTP_USER_AGENT=IPHONE)
        self.client.get(go, HTTP_USER_AGENT=IPHONE)  # 사장님이 눌러 본 것은 세지 않는다.
        promos["kakao"].refresh_from_db()
        self.assertEqual(promos["kakao"].clicks, 2)
        self.assertEqual(BusinessPromotionDay.objects.get().clicks, 2)
        self.assertEqual(flow.summary()["clicks"], 2)
        page = self.client.get(reverse("business_project", args=[project.pk]))
        self.assertContains(page, post.title)

    def test_link_only_goes_to_our_sites(self):
        promo = BusinessPromotion(site="main", post_id=1, channel="kakao", code="abc", target_url="https://evil.example/x")
        for url in ("https://evil.example/x", "http://www.abchickend.com/x", "https://www.abchickend.com@evil.example/", "javascript:alert(1)"):
            promo.target_url = url
            self.assertEqual(flow.destination(promo), "https://www.abchickend.com/")
        self.assertEqual(Client().get(reverse("business_go", args=["nothing"])).status_code, 404)

    def test_blog_post_url_and_read_only_lookup(self):
        with patch.object(flow, "blog_rows", return_value=[("제목", "요약", "a, b c", 7, "글-주소")]):
            post = flow.published_post("blog", 78)
        self.assertEqual(post["url"], "https://abchickendblog.com/post/78/글-주소/")
        self.assertIn("#a #bc", flow.promo_text("instagram", post))
        self.assertIsNone(flow.published_post("blog", 78))

    def test_tracking_link_is_not_a_second_visit(self):
        from core.middleware import VisitLogMiddleware
        from django.http import HttpResponse
        from django.test import RequestFactory
        for path in ("/go/abc/", "/latest/"):
            VisitLogMiddleware(lambda request: HttpResponse("x"))(RequestFactory().get(path, HTTP_USER_AGENT=IPHONE))
        self.assertEqual(list(VisitLog.objects.values_list("path", flat=True)), ["/latest/"])

    def test_promotion_buttons(self):
        post = Post.objects.create(title="공개 글", category="bim", content="본문", summary="요약입니다.", is_published=True)
        company.distribution()
        promo = BusinessPromotion.objects.get(post_id=post.pk, channel="naver")
        url = reverse("business_promotion_action", args=[promo.pk])
        self.client.post(url, {"action": "save", "body": "새 문구"})
        self.client.post(url, {"action": "posted", "posted_url": "https://blog.naver.com/x/1"})
        promo.refresh_from_db()
        self.assertEqual((promo.body, promo.state, promo.posted_url), ("새 문구", "posted", "https://blog.naver.com/x/1"))
        self.client.post(url, {"action": "posted", "posted_url": "javascript:alert(1)"})
        promo.refresh_from_db()
        self.assertEqual(promo.posted_url, "https://blog.naver.com/x/1")
        work = BusinessWorkItem.objects.get(key=f"naver:{post.pk}")
        company.distribution()
        work.refresh_from_db()
        self.assertEqual(work.status, "review")
        BusinessPromotion.objects.filter(state="draft").update(state="skipped")
        company.distribution()
        work.refresh_from_db()
        self.assertEqual(work.status, "done")
        for state in ("draft", "posted", "skipped"):
            self.assertEqual(self.client.get(reverse("business_promotions"), {"state": state}).status_code, 200)


class ScreenTests(FlowCase):
    def test_only_the_owner(self):
        project = self.project()
        pages = [reverse("business_flow"), reverse("business_project", args=[project.pk]), reverse("business_promotions")]
        posts = [reverse("business_project_add"), reverse("business_stage_all"), reverse("business_policy"), reverse("business_status_upload"),
                 reverse("business_project_save", args=[project.pk]), reverse("business_project_action", args=[project.pk])]
        for page in pages:
            self.assertEqual(self.client.get(page).status_code, 200)
        for user in (None, self.staff):
            other = Client()
            if user:
                other.force_login(user)
            for url in pages:
                self.assertEqual(other.get(url).status_code, 302, url)
            for url in posts:
                self.assertEqual(other.post(url, {"action": "stage", "stage": "released"}).status_code, 302, url)
        checked = Client(enforce_csrf_checks=True)
        checked.force_login(self.owner)
        for url in posts:
            self.assertEqual(checked.post(url).status_code, 403, url)
        project.refresh_from_db()
        self.assertEqual(project.stage, "qa")

    def test_add_many_and_pick_stage(self):
        self.client.post(reverse("business_project_add"), {"names": "ABCHICKEND Photo Pro\nphoto pro\n\nVoice Pro", "kind": "ios", "stage": "build"})
        self.assertEqual(list(BusinessProject.objects.values_list("name", "stage")), [("Photo Pro", "build"), ("Voice Pro", "build")])
        company.app()
        BusinessProject.objects.all().delete()
        self.assertEqual(company.app()["work_created"], len(company.APPS))
        self.assertFalse(BusinessProject.objects.exclude(stage="unset").exists())
        ids = list(BusinessProject.objects.values_list("pk", flat=True)[:2])
        self.client.post(reverse("business_stage_all"), {"project": ids, "stage": "released"})
        self.assertEqual(BusinessProject.objects.filter(stage="released").count(), 2)
        # 기능을 적지 않은 앱은 유료 글쓰기를 맡기지 않는다.
        self.assertFalse(BusinessEditorialRequest.objects.exists())

    def test_save_app(self):
        project = self.project()
        url = reverse("business_project_save", args=[project.pk])
        values = {"name": "CAMERA PRO", "kind": "ios", "summary": "새 소개", "facts": FACTS}
        self.client.post(url, {**values, "store_url": "https://apps.apple.com/app/id1"})
        project.refresh_from_db()
        self.assertEqual((project.summary, project.store_url), ("새 소개", "https://apps.apple.com/app/id1"))
        self.client.post(url, {**values, "summary": "x", "store_url": "http://apps.apple.com/app/id1"})
        project.refresh_from_db()
        self.assertEqual(project.summary, "새 소개")

    def test_policy_never_goes_below_reserved(self):
        BusinessBudget.objects.create(month=company.month_start(), reserved_krw=4500)
        self.client.post(reverse("business_policy"), {"auto_draft": "on", "monthly_cap_krw": 2000, "app_rules": "한 번 결제"})
        self.assertEqual(BusinessBudget.objects.get().cap_krw, 4500)
        policy = BusinessPolicy.current()
        self.assertEqual((policy.auto_draft, policy.auto_publish, policy.monthly_cap_krw), (True, False, 2000))
        self.assertContains(self.client.get(reverse("business_project", args=[self.project().pk])), "한 번 결제")

    def test_center_shows_flow_and_tasks(self):
        for n in range(25):
            company.item(f"t:{n}", "agent_app", "flow", f"할 일 {n}")
        page = self.client.get(reverse("business_center"))
        self.assertContains(page, "업무함 25건")
        self.assertContains(page, "오늘 할 일")
        self.assertNotContains(page, "유료 작성·발행을 실행하지 않습니다")
        self.assertEqual(len(page.context["company_tasks"]), 20)
        self.assertEqual(len(self.client.get(reverse("business_center"), {"tpage": 2}).context["company_tasks"]), 5)
        work = BusinessWorkItem.objects.get(key="t:0")
        self.client.post(reverse("business_work_action", args=[work.pk]), {"action": "done"})
        self.assertContains(self.client.get(reverse("business_center"), {"tasks": "done"}), "되돌리기")
        response = self.client.post(reverse("business_work_action", args=[work.pk]), {"action": "reopen", "tasks": "done"})
        self.assertIn("tasks=done", response["Location"])
        work.refresh_from_db()
        self.assertEqual(work.status, "review")
        self.client.force_login(self.staff)
        self.assertNotContains(self.client.get(reverse("business_center")), "앱 보드 열기")

    def test_ledger_fix_and_delete(self):
        values = dict(provider="claude", kind="cost", currency="USD", amount="20", date=str(timezone.localdate()), status="confirmed",
                      reference="r1", description="구독")
        self.client.post(reverse("business_finance_record"), values)
        record = BusinessFinanceRecord.objects.get()
        url = reverse("business_finance_edit", args=[record.pk])
        self.assertContains(self.client.get(reverse("business_center")), url)
        other = Client()
        other.force_login(self.staff)
        other.post(url, {"action": "delete"})
        self.assertTrue(BusinessFinanceRecord.objects.exists())
        self.client.post(url, {**values, "action": "save", "amount": "22"})
        record.refresh_from_db()
        self.assertEqual(record.amount, 22)
        self.client.post(url, {"action": "delete"})
        self.assertFalse(BusinessFinanceRecord.objects.exists())
        self.assertEqual(list(BusinessDataAudit.objects.order_by("id").values_list("action", flat=True)), ["ledger_edit", "ledger_delete"])


class AgentTests(FlowCase):
    def test_old_drafts_do_not_flood_the_task_list(self):
        for number in range(30):
            Post.objects.create(title=f"묵은 초안 {number}", content="<p>글</p>", is_published=False)
        for _ in range(3):
            company.quality()
        tasks = BusinessWorkItem.objects.filter(kind="quality").exclude(status="done")
        self.assertEqual(tasks.count(), company.QUALITY_LIMIT)
        post = Post.objects.create(title="나중에 공개된 글", content="<p>글</p>", is_published=True)
        company.quality()
        self.assertTrue(tasks.filter(key=f"quality:{post.pk}").exists())
        self.assertEqual(tasks.count(), company.QUALITY_LIMIT + 1)

    def test_quality_closes_fixed_posts_and_respects_people(self):
        post = Post.objects.create(title="글", category="bim", content="본문", is_published=True, thumbnail="a.jpg", ai_review_passed=False)
        company.quality()
        work = BusinessWorkItem.objects.get(key=f"quality:{post.pk}")
        Post.objects.filter(pk=post.pk).update(ai_review_passed=True, summary="요약", meta_description="설명")
        self.assertEqual(company.quality()["closed"], 1)
        Post.objects.filter(pk=post.pk).update(summary="")
        company.quality()
        work.refresh_from_db()
        self.assertEqual(work.status, "review")
        BusinessWorkItem.objects.filter(pk=work.pk).update(status="done", detail="사람이 닫음")
        company.quality()
        work.refresh_from_db()
        self.assertEqual(work.status, "done")

    def test_old_app_tasks_move_to_the_board(self):
        company.item("app:CHESS", "agent_app", "app", "CHESS 출시·성장", "", "review")
        company.app()
        self.assertEqual(BusinessWorkItem.objects.get(key="app:CHESS").status, "done")

    def test_news_is_published_only_when_the_owner_allows(self):
        import base64
        from io import BytesIO
        from types import SimpleNamespace
        from PIL import Image
        buffer = BytesIO()
        Image.new("RGB", (1200, 675)).save(buffer, "JPEG")
        client = SimpleNamespace(images=SimpleNamespace(generate=lambda **kwargs: SimpleNamespace(
            data=[SimpleNamespace(b64_json=base64.b64encode(buffer.getvalue()).decode())])))
        evidence = "Developers can now offer group purchases for “subscriptions”."
        for allowed in (False, True):
            BusinessPolicy.objects.update_or_create(pk=1, defaults={"auto_publish": allowed})
            work, _ = company.item(f"rss:{'a' * 20}{allowed}", "agent_research", "rss_article", "Group purchases", status="ready",
                                   source_url=f"https://developer.apple.com/news/{allowed}", payload={"evidence": evidence})
            article = {"title": f"BIM 앱 애플 그룹 구매 기능 정리 글 {allowed}", "summary": "애플이 발표한 그룹 구매 기능을 개발자 기준으로 정리했습니다.",
                       "paragraphs": [{"heading": "소제목", "text": "BIM 현장 적용 제안입니다. " * 10, "evidence": 'group purchases for "subscriptions"'}] * 3}
            with patch.object(news, "call_text", side_effect=[article, {"passed": True, "score": 10, "critical": []}]), \
                    patch.object(news, "check_auto_post", return_value=[]):
                self.assertEqual(news.run_one(client, work), "scheduled" if allowed else "draft_passed")
            post = Post.objects.get(title=article["title"])
            # 바로 공개하지 않고 자연스러운 시간에 공개 예약한다.
            self.assertFalse(post.is_published)
            self.assertEqual(PostPublishPlan.objects.filter(post=post, state="waiting").exists(), allowed)
            self.assertNotIn("AI로 생성", post.content)


class DevStatusTests(FlowCase):
    def payload(self, **changes):
        app = dict(name="ABCHICKEND CAMERA PRO", version="1.0", build="9", branch="main",
                   last_commit_at=(timezone.now() - timedelta(days=9)).isoformat(), commits_7d=0, uncommitted=2)
        return {"version": 1, "observed_at": timezone.now().isoformat().replace("+00:00", "Z"), "apps": [{**app, **changes}]}

    def send(self, payload, key="k" * 40, signed=None):
        body = json.dumps(payload).encode()
        signature = hmac.new((signed or key).encode(), body, hashlib.sha256).hexdigest()
        with patch.dict(os.environ, {"ABCHICKEND_APP_STATUS_KEY": key}):
            return Client().post(reverse("business_status_ingress"), body, content_type="application/json",
                                 HTTP_X_ABCHICKEND_APP_SIGNATURE=signature)

    def test_signed_status_updates_the_same_app(self):
        project = self.project(name="Camera Pro", stage="build")
        self.assertEqual(self.send(self.payload()).json(), {"ok": True, "created": 0, "updated": 1})
        project.refresh_from_db()
        self.assertEqual(project.dev["build"], "9")
        self.assertTrue(any("9일째 멈춤" in action["title"] for action in flow.today_actions()))
        self.assertEqual(self.send(self.payload(name="NEW APP")).json()["created"], 1)
        self.assertEqual(BusinessProject.objects.get(name="NEW APP").stage, "unset")

    def test_refuses_bad_status(self):
        self.assertEqual(self.send(self.payload(), signed="x" * 40).status_code, 403)
        self.assertEqual(self.send(self.payload(), key="short").status_code, 404)
        old = {**self.payload(), "observed_at": (timezone.now() - timedelta(days=5)).isoformat()}
        for payload in (old, self.payload(commits_7d="3"), self.payload(last_commit_at="어제"), {**self.payload(), "extra": 1}, [], {}):
            self.assertEqual(self.send(payload).status_code, 400)
        self.assertFalse(BusinessProject.objects.exists())

    def test_upload_file(self):
        file = SimpleUploadedFile("app-status.json", json.dumps(self.payload()).encode())
        self.client.post(reverse("business_status_upload"), {"status": file})
        self.assertEqual(BusinessProject.objects.get().name, "CAMERA PRO")
        self.client.post(reverse("business_status_upload"), {"status": SimpleUploadedFile("x.json", b"{")})
        self.assertEqual(BusinessProject.objects.count(), 1)
