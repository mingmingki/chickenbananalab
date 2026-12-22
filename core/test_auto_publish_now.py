"""시간별 자동글 '검토 통과한 글 바로 공개'(2026-12-08)."""

from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from core.auto_post_quality import REVIEW_ERROR_PREFIX
from core.management.commands import run_ai_auto_writer as writer
from core import natural_post, owner_check
from core.models import AIAutoKeywordQueue, AIAutoWriterSetting, Post, PostPublishPlan
from core.test_auto_post_quality import guide_html


def ai_data():
    return {"title": "Revit 패밀리 정리 순서", "content": guide_html(), "category": "bim", "tags": ""}


class HourlyWriterPublishTests(TestCase):
    def setUp(self):
        self.item = AIAutoKeywordQueue.objects.create(
            category="bim", keyword="Revit 패밀리 정리 순서", status="waiting",
        )

    def run_hourly(self, publish_now, review=(True, "가치 검토 8/10")):
        setting = AIAutoWriterSetting.load()
        setting.publish_immediately = publish_now
        setting.save()
        with mock.patch.object(writer, "ensure_today_auto_keyword_queue", return_value=0), \
                mock.patch.object(writer, "generate_ai_post", return_value=ai_data()), \
                mock.patch.object(writer, "ensure_auto_post_quality", return_value=review):
            out = StringIO()
            call_command("run_ai_auto_writer", "--force", stdout=out)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, "done", self.item.error_message)
        return Post.objects.get(), out.getvalue()

    def test_a_reviewed_post_goes_public_when_the_setting_is_on(self):
        post, out = self.run_hourly(publish_now=True)
        # 저장 즉시 공개하지 않고, 사람이 올리는 시간대에 간격을 두고 공개 예약한다(core.natural_post).
        self.assertFalse(post.is_published)
        self.assertTrue(post.ai_review_passed)
        self.assertIn("/ 공개 예약 ", out)
        plan = PostPublishPlan.objects.get(post=post, state="waiting")
        # GPT 검토만으로는 공개되지 않는다. 운영자가 확인해야 나간다.
        self.assertEqual(natural_post.release_due(now=plan.due_at), 0)
        owner_check.mark(post)
        self.assertEqual(natural_post.release_due(now=plan.due_at), 1)
        post.refresh_from_db()
        self.assertTrue(post.is_published)
        self.assertEqual(post.created_at, plan.due_at)
        self.assertEqual(self.client.get(post.get_absolute_url()).status_code, 200)

    def test_posts_stay_drafts_when_the_setting_is_off(self):
        post, out = self.run_hourly(publish_now=False)
        self.assertFalse(post.is_published)
        self.assertIn("비공개 초안", out)

    def test_a_post_whose_review_errored_stays_a_draft(self):
        post, _ = self.run_hourly(publish_now=True, review=(False, REVIEW_ERROR_PREFIX + " 시간 초과"))
        self.assertFalse(post.is_published)
        self.assertFalse(post.ai_review_passed)

    def test_posts_from_the_write_now_page_stay_drafts(self):
        setting = AIAutoWriterSetting.load()
        setting.publish_immediately = True
        setting.save()
        writer.mark_processing(self.item)
        with mock.patch.object(writer, "generate_ai_post", return_value=ai_data()), \
                mock.patch.object(writer, "ensure_auto_post_quality", return_value=(True, "가치 검토 8/10")):
            writer.Command(stdout=StringIO()).write_item(self.item, setting, schedule=False)
        self.assertFalse(Post.objects.get().is_published)

    def test_new_settings_start_with_drafts(self):
        self.assertFalse(AIAutoWriterSetting.load().publish_immediately)


@override_settings(SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies")
class PublishSettingPageTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("staff", password="x", is_staff=True, is_superuser=True)
        self.client.force_login(user)

    def save(self, **extra):
        data = {"ai_auto_action": "save", "interval_minutes": "30", "daily_limit": "30",
                "keyword_count_per_category": "7", "image_count": "1", "use_bim": "on"}
        data.update(extra)
        return self.client.post("/dashboard/ai-auto-writer/", data)

    def page(self):
        with mock.patch("core.trending_topics._start"), mock.patch("core.trending_topics._fetch_group"):
            return self.client.get("/dashboard/ai-auto-writer/").content.decode("utf-8")

    def test_the_checkbox_turns_publishing_on_and_off(self):
        self.save(publish_immediately="on")
        self.assertTrue(AIAutoWriterSetting.load().publish_immediately)
        html = self.page()
        self.assertIn('name="publish_immediately" checked', html)
        self.assertIn("간격을 두고 공개됩니다", html)

        self.save()
        self.assertFalse(AIAutoWriterSetting.load().publish_immediately)
        html = self.page()
        self.assertNotIn('name="publish_immediately" checked', html)
        self.assertIn("비공개 초안으로 저장되고, 공개하기를 누를 때 한 번 더 검토합니다", html)

    def test_turning_the_writer_on_keeps_the_choice(self):
        self.save(publish_immediately="on", ai_auto_action="start")
        setting = AIAutoWriterSetting.load()
        self.assertTrue(setting.is_enabled)
        self.assertTrue(setting.publish_immediately)
