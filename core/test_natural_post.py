"""자동 글 흔적 정리(core.natural_post): class 이름, 그림 설명, 기계식 주소, 자연스러운 공개 시간."""
import json
import random
from datetime import datetime, timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from . import natural_post, owner_check
from .business_flow_models import BusinessPolicy
from .models import AIAutoWriterSetting, Post, PostPublishPlan, PostSlugRedirect

KST = natural_post.KST
OLD_HTML = """<div class="cbl-ai-human-style cbl-human-theme-teal">
<p>도입 문단입니다.</p>
<p class="cbl-ai-emphasis-box">강조 문단입니다.</p>
<p><strong class="cbl-ai-point cbl-point-teal">핵심</strong> 그리고 <span class="cbl-ai-highlight cbl-highlight-sky">형광펜</span></p>
<div class="ai-inline-image-block">
    <img src="/media/post_inline_images/a.jpg" alt="AI 생성 참고 이미지 · 현장 점검 장면">
    <p class="ai-inline-image-caption">설계변경 객체를 대조하는 모습을 표현한 AI 생성 이미지입니다.</p>
</div>
<p>정책 기사: AI 생성 이미지에는 표시 의무가 있는지 살펴봅니다.</p>
<p><small>대표 이미지: AI로 생성한 설명용 이미지이며 실제 제품이나 발표 현장 사진이 아닙니다.</small></p>
<p class="info-table editor-image-wrap">다른 class는 그대로</p>
</div>"""


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=KST)


def make_post(title="Revit 패밀리 정리 순서", **extra):
    values = {"category": "bim", "content": "<p>본문</p>", "is_published": False, "ai_review_passed": True}
    values.update(extra)
    checked = values.pop("checked", False)
    post = Post.objects.create(title=title, **values)
    if checked:
        owner_check.mark(post)
    return post


class MarkupTests(TestCase):
    def test_ai_class_names_become_plain_names(self):
        html = natural_post.neutral_markup(OLD_HTML)
        for old in ("cbl-ai-", "cbl-human-", "ai-inline-image"):
            self.assertNotIn(old, html)
        for new in ('class="post-body post-theme-teal"', 'class="post-callout"', 'class="post-point cbl-point-teal"',
                    'class="post-mark cbl-highlight-sky"', 'class="post-figure"', 'class="post-figure-caption"'):
            self.assertIn(new, html)
        self.assertIn('class="info-table editor-image-wrap"', html)

    def test_picture_captions_say_illustration_but_keep_not_a_photo(self):
        html = natural_post.neutral_markup(OLD_HTML)
        self.assertIn('alt="참고 그림 · 현장 점검 장면"', html)
        self.assertIn("대조하는 모습을 표현한 그림입니다.", html)
        self.assertIn("대표 이미지: 설명용 그림이며 실제 제품이나 발표 현장 사진이 아닙니다.", html)
        # 그림 설명이 아닌 본문 문장은 건드리지 않는다.
        self.assertIn("정책 기사: AI 생성 이미지에는 표시 의무가", html)

    def test_clean_html_is_left_alone_and_running_twice_changes_nothing(self):
        plain = '<p class="lead">AI 도구 비교</p>'
        self.assertEqual(natural_post.neutral_markup(plain), plain)
        once = natural_post.neutral_markup(OLD_HTML)
        self.assertEqual(natural_post.neutral_markup(once), once)

    def test_saving_a_post_cleans_the_body(self):
        post = make_post(content=OLD_HTML)
        post.refresh_from_db()
        self.assertNotIn("cbl-ai-", post.content)
        self.assertIn("post-figure", post.content)


class SlugTests(TestCase):
    def test_machine_slugs_are_recognised(self):
        for slug in ("bim-20261217-974c98dc14ca", "news-bc-0f3c2a9b8d7e6f5a4b3c2d1e0f9a8b7c", "x-3f2a1b0c9d"):
            self.assertTrue(natural_post.looks_machine(slug), slug)
        for slug in ("bimforum-2026-lod-사양-초안-공개-의견-수렴", "ipad-pro-m5", "post-12", "2026-lod", "콘크리트-타설-실무", "deadbeef"):
            self.assertFalse(natural_post.looks_machine(slug), slug)

    def test_machine_slug_becomes_title_slug_and_old_address_moves_permanently(self):
        post = make_post("5D BIM 실행예산 관리", slug="bim-20261217-974c98dc14ca", is_published=True)
        self.assertEqual(post.slug, "5d-bim-실행예산-관리")
        self.assertTrue(PostSlugRedirect.objects.filter(old_slug="bim-20261217-974c98dc14ca", post=post).exists())
        response = self.client.get("/post/slug/bim-20261217-974c98dc14ca/")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], post.get_absolute_url())
        self.assertEqual(self.client.get(post.get_absolute_url()).status_code, 200)
        self.assertEqual(self.client.get("/post/slug/없는-주소/").status_code, 404)

    def test_partial_saves_do_not_touch_the_address(self):
        post = make_post("제목", is_published=True)
        Post.objects.filter(pk=post.pk).update(slug="bim-20261217-bf9fadd4dd8b")
        post.refresh_from_db()
        post.views = 3
        post.save(update_fields=["views"])
        post.refresh_from_db()
        self.assertEqual(post.slug, "bim-20261217-bf9fadd4dd8b")
        self.assertFalse(PostSlugRedirect.objects.exists())


class PlanTimeTests(TestCase):
    def test_daytime_post_waits_a_little_and_never_lands_on_a_round_time(self):
        for seed in range(40):
            now = at(19, 10)
            due = natural_post.plan_time(now, [], random.Random(seed))
            self.assertGreaterEqual(due, now + timedelta(minutes=12))
            self.assertLessEqual(due, now + timedelta(minutes=56))
            self.assertEqual(due.microsecond, 0)

    def test_gap_after_the_last_auto_post(self):
        for seed in range(40):
            last = at(19, 11, 7)
            due = natural_post.plan_time(at(19, 10), [last], random.Random(seed))
            self.assertGreaterEqual(due - last, timedelta(minutes=130))
            self.assertLessEqual(due - last, timedelta(minutes=231))

    def test_night_posts_wait_for_the_morning(self):
        for seed in range(40):
            for now in (at(19, 22, 50), at(20, 3)):
                due = natural_post.plan_time(now, [], random.Random(seed)).astimezone(KST)
                self.assertEqual(due.date().day, 20)
                self.assertTrue(at(20, 8) <= due < at(20, 9, 36), due)

    def test_at_most_five_a_day(self):
        taken = [at(19, h, 13) for h in (8, 11, 14, 17, 20)]
        due = natural_post.plan_time(at(19, 20, 30), taken, random.Random(3)).astimezone(KST)
        self.assertEqual(due.date().day, 20)


class ScheduleAndReleaseTests(TestCase):
    def setUp(self):
        BusinessPolicy.objects.update_or_create(pk=1, defaults={"auto_publish": True, "halted": False})

    def test_schedule_skips_public_or_failed_posts_and_reuses_a_waiting_plan(self):
        self.assertIsNone(natural_post.schedule(make_post("공개 글", is_published=True), "business_content"))
        self.assertIsNone(natural_post.schedule(make_post("미통과", ai_review_passed=False), "business_content"))
        post = make_post()
        first = natural_post.schedule(post, "business_content", now=at(19, 10))
        again = natural_post.schedule(post, "business_content", now=at(19, 15))
        self.assertEqual(first.pk, again.pk)
        self.assertEqual(first.due_at, again.due_at)

    def test_release_publishes_one_post_and_spreads_the_backlog(self):
        posts = [make_post(f"글 {i}", checked=True) for i in range(3)]
        for post in posts:
            PostPublishPlan.objects.create(post=post, due_at=at(19, 9), source="business_content")
        now = at(19, 10, 4)
        self.assertEqual(natural_post.release_due(now=now, rng=random.Random(1)), 1)
        first = Post.objects.get(pk=posts[0].pk)
        self.assertTrue(first.is_published)
        self.assertEqual(first.created_at, now)   # 화면 등록일 = 실제 공개 시각
        waiting = list(PostPublishPlan.objects.filter(state="waiting").order_by("due_at"))
        self.assertEqual(len(waiting), 2)
        self.assertGreaterEqual(waiting[0].due_at - now, timedelta(minutes=130))
        self.assertGreaterEqual(waiting[1].due_at - waiting[0].due_at, timedelta(minutes=130))
        self.assertEqual(natural_post.release_due(now=now + timedelta(minutes=1)), 0)

    def test_nothing_goes_out_at_night_when_halted_or_when_auto_publish_is_off(self):
        post = make_post(checked=True)
        PostPublishPlan.objects.create(post=post, due_at=at(19, 1), source="business_content")
        self.assertEqual(natural_post.release_due(now=at(19, 2)), 0)            # 밤
        BusinessPolicy.objects.filter(pk=1).update(halted=True)
        self.assertEqual(natural_post.release_due(now=at(19, 10)), 0)           # 전체 긴급 중지
        BusinessPolicy.objects.filter(pk=1).update(halted=False, auto_publish=False)
        self.assertEqual(natural_post.release_due(now=at(19, 10)), 0)           # 자동 공개 꺼짐
        post.refresh_from_db()
        self.assertFalse(post.is_published)
        self.assertEqual(PostPublishPlan.objects.get(post=post).state, "waiting")
        BusinessPolicy.objects.filter(pk=1).update(auto_publish=True)
        self.assertEqual(natural_post.release_due(now=at(19, 10)), 1)

    def test_hourly_writer_posts_follow_the_writer_switch(self):
        post = make_post(checked=True)
        PostPublishPlan.objects.create(post=post, due_at=at(19, 9), source="hourly_writer")
        BusinessPolicy.objects.filter(pk=1).update(auto_publish=False)
        self.assertEqual(natural_post.release_due(now=at(19, 10)), 0)
        setting = AIAutoWriterSetting.load()
        setting.publish_immediately = True
        setting.save()
        self.assertEqual(natural_post.release_due(now=at(19, 10)), 1)

    def test_posts_published_by_hand_or_failed_later_are_closed_out(self):
        by_hand, failed = make_post("직접 공개"), make_post("나중에 미통과")
        for post in (by_hand, failed):
            PostPublishPlan.objects.create(post=post, due_at=at(19, 9), source="business_content")
        Post.objects.filter(pk=by_hand.pk).update(is_published=True)
        Post.objects.filter(pk=failed.pk).update(ai_review_passed=False)
        self.assertEqual(natural_post.release_due(now=at(19, 10)), 0)
        self.assertEqual(PostPublishPlan.objects.get(post=by_hand).state, "published")
        self.assertEqual(PostPublishPlan.objects.get(post=failed).state, "cancelled")
        self.assertFalse(Post.objects.get(pk=failed.pk).is_published)

    def test_editorial_command_releases_due_posts(self):
        post = make_post(checked=True)
        PostPublishPlan.objects.create(post=post, due_at=at(19, 9), source="business_content")
        from unittest.mock import patch
        with patch("core.natural_post.timezone.now", return_value=at(19, 10)):
            out = StringIO()
            call_command("run_business_editorial", stdout=out)
        self.assertIn("natural_publish:1", out.getvalue())
        self.assertTrue(Post.objects.get(pk=post.pk).is_published)

    def test_ops_page_lists_waiting_posts(self):
        post = make_post("예약된 글")
        PostPublishPlan.objects.create(post=post, due_at=at(19, 15), source="business_content")
        self.client.force_login(get_user_model().objects.create_superuser("np-owner", password="x"))
        response = self.client.get(reverse("business_hq_ops"))
        self.assertContains(response, "자동 글 공개 예약 1건")
        self.assertContains(response, "예약된 글")


class NaturalizeCommandTests(TestCase):
    def test_dry_run_changes_nothing_and_apply_cleans_body_and_address(self):
        post = make_post("2027 BIM 물량산출 실무", is_published=True)
        Post.objects.filter(pk=post.pk).update(content=OLD_HTML, slug="bim-20261217-bf9fadd4dd8b")
        before = Post.objects.get(pk=post.pk)

        out = StringIO()
        call_command("naturalize_posts", stdout=out)
        report = json.loads(out.getvalue())
        self.assertFalse(report["applied"])
        self.assertEqual(report["markup_posts"], 1)
        self.assertEqual(report["slugs"][0]["new"], "2027-bim-물량산출-실무")
        self.assertEqual(Post.objects.get(pk=post.pk).content, OLD_HTML)

        call_command("naturalize_posts", "--apply", stdout=StringIO())
        after = Post.objects.get(pk=post.pk)
        self.assertNotIn("cbl-ai-", after.content)
        self.assertEqual(after.slug, "2027-bim-물량산출-실무")
        self.assertEqual((after.created_at, after.updated_at, after.is_published), (before.created_at, before.updated_at, True))
        self.assertEqual(self.client.get("/post/slug/bim-20261217-bf9fadd4dd8b/")["Location"], after.get_absolute_url())

        out = StringIO()
        call_command("naturalize_posts", stdout=out)
        self.assertEqual(json.loads(out.getvalue())["markup_posts"], 0)
