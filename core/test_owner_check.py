"""운영자 확인: 예약된 자동 글은 사람이 읽고 확인한 뒤에만 공개된다(core.owner_check)."""
from django.contrib.auth import get_user_model
from django.test import TestCase

from . import natural_post, owner_check
from .business_flow_models import BusinessPolicy
from .models import AIAutoKeywordQueue, Post, PostPublishPlan
from .test_natural_post import at, make_post

CLAIM = "원문 자료를 확인해서"


class ReleaseNeedsOwnerCheckTests(TestCase):
    def setUp(self):
        BusinessPolicy.objects.update_or_create(pk=1, defaults={"auto_publish": True, "halted": False})

    def plan(self, post):
        return PostPublishPlan.objects.create(post=post, due_at=at(19, 9), source="business_content")

    def test_unchecked_post_waits_and_checked_post_goes_out(self):
        post = make_post()
        self.plan(post)
        self.assertEqual(natural_post.release_due(now=at(19, 10)), 0)
        self.assertFalse(Post.objects.get(pk=post.pk).is_published)
        self.assertEqual(PostPublishPlan.objects.get(post=post).state, "waiting")
        owner_check.mark(post)
        self.assertEqual(natural_post.release_due(now=at(19, 10)), 1)

    def test_editing_after_the_check_needs_a_new_check(self):
        post = make_post(checked=True)
        self.plan(post)
        Post.objects.filter(pk=post.pk).update(content="<p>바뀐 본문</p>")
        self.assertEqual(natural_post.release_due(now=at(19, 10)), 0)
        self.assertIn(post, owner_check.needs_check())

    def test_many_unchecked_posts_do_not_block_a_checked_one(self):
        for number in range(35):
            self.plan(make_post(f"확인 전 {number}"))
        checked = make_post("확인한 글", checked=True)
        self.plan(checked)
        self.assertEqual(natural_post.release_due(now=at(19, 10)), 1)
        self.assertTrue(Post.objects.get(pk=checked.pk).is_published)


class OwnerCheckPageTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("owner-check", password="x")

    def html(self, post):
        return self.client.get(post.get_absolute_url()).content.decode("utf-8")

    def test_source_check_claim_only_on_checked_or_hand_written_posts(self):
        ai = make_post("AI 초안 글", is_published=True)
        old_auto = make_post("예전 자동 글", is_published=True, ai_review_passed=None)
        AIAutoKeywordQueue.objects.create(category="bim", keyword="예전", generated_post=old_auto)
        hand = make_post("직접 쓴 글", is_published=True, ai_review_passed=None)
        self.assertNotIn(CLAIM, self.html(ai))
        self.assertNotIn(CLAIM, self.html(old_auto))
        self.assertIn(CLAIM, self.html(hand))
        owner_check.mark(ai)
        self.assertIn(CLAIM, self.html(ai))

    def test_button_marks_and_clears_without_changing_publication(self):
        post = make_post()
        url = f"/post/{post.pk}/owner-check/"
        self.client.post(url)
        post.refresh_from_db()
        self.assertFalse(post.owner_checked)            # 로그인하지 않은 방문자는 못 누른다
        self.client.force_login(self.admin)
        self.assertIn("내용 확인함", self.html(post))
        self.client.post(url)
        post.refresh_from_db()
        self.assertTrue(post.owner_checked)
        self.assertFalse(post.is_published)
        self.client.post(url, {"undo": "1"})
        post.refresh_from_db()
        self.assertFalse(post.owner_checked)

    def test_list_shows_only_ai_posts_waiting_for_a_check(self):
        waiting = make_post("확인할 글", is_published=True)
        make_post("이미 확인", is_published=True, checked=True)
        make_post("손으로 씀", is_published=True, ai_review_passed=None)
        self.client.force_login(self.admin)
        response = self.client.get("/dashboard/", {"status": "needs_check"})
        self.assertEqual(list(response.context["posts"]), [waiting])
        self.assertEqual(response.context["needs_check_count"], 1)
