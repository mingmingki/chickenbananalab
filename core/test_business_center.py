from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import close_old_connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from .models import AIAutoKeywordQueue, BusinessJob, BusinessJobRun, Post
from . import business_jobs as jobs


class SchedulerTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.job = BusinessJob.objects.get(key="content_inventory")

    def activate(self, **changes):
        BusinessJob.objects.filter(pk=self.job.pk).update(
            state="active", next_run_at=self.now, **changes)

    def test_seeded_jobs_are_paused_and_once_does_nothing(self):
        self.assertEqual(BusinessJob.objects.filter(state="paused").count(), 11)
        call_command("run_business_scheduler", once=True, stdout=StringIO())
        self.assertFalse(BusinessJobRun.objects.exists())

    def test_due_claim_is_idempotent_and_records_real_result(self):
        self.activate()
        self.assertEqual(jobs.tick(now=self.now), 1)
        self.assertEqual(jobs.tick(now=self.now), 0)
        run = BusinessJobRun.objects.get()
        self.assertEqual(run.status, "succeeded")
        self.assertEqual(run.result["posts"], 0)
        self.assertIsNone(run.cost_amount)
        self.assertIsNotNone(run.finished_at)
        self.job.refresh_from_db()
        self.assertEqual(self.job.last_run_at, self.now)
        self.assertEqual(self.job.next_run_at, self.now + timedelta(minutes=1440))
        self.assertIsNone(self.job.claim_token)

    def test_manual_request_is_durable_single_and_keeps_schedule_paused(self):
        self.assertEqual(jobs.request_run(self.job.pk, now=self.now), "QUEUED")
        self.assertEqual(jobs.request_run(self.job.pk, now=self.now), "ALREADY_PENDING")
        self.assertEqual(jobs.tick(now=self.now), 1)
        self.assertEqual(jobs.tick(now=self.now), 0)
        self.job.refresh_from_db()
        self.assertEqual(self.job.state, "paused")
        self.assertEqual(BusinessJobRun.objects.get().trigger, "manual")

    def test_claim_prevents_overlap_and_manual_request(self):
        self.activate()
        run = jobs.claim(self.job.pk, now=self.now)
        self.assertIsNotNone(run)
        self.assertIsNone(jobs.claim(self.job.pk, now=self.now + timedelta(days=2)))
        self.assertEqual(jobs.request_run(self.job.pk, now=self.now), "RUNNING")
        self.assertEqual(BusinessJobRun.objects.count(), 1)

    def test_daily_limit_counts_failed_and_manual_attempts(self):
        self.activate(daily_limit=1)
        with patch.dict(jobs.HANDLERS, {"content_inventory": lambda: 1 / 0}):
            jobs.tick(now=self.now)
        self.assertEqual(jobs.request_run(self.job.pk, now=self.now), "DAILY_LIMIT")
        self.assertEqual(jobs.tick(now=self.now + timedelta(minutes=10)), 0)
        self.assertEqual(BusinessJobRun.objects.count(), 1)
        self.assertEqual(jobs.tick(now=self.now + timedelta(days=1)), 1)

    def test_pause_cancels_pending_and_resume_schedules_without_running(self):
        jobs.request_run(self.job.pk, now=self.now)
        jobs.set_paused(self.job.pk, True, now=self.now)
        self.assertEqual(jobs.tick(now=self.now), 0)
        jobs.set_paused(self.job.pk, False, now=self.now)
        self.assertFalse(BusinessJobRun.objects.exists())
        self.assertEqual(jobs.tick(now=self.now), 1)

    def test_exception_is_sanitized_and_retries_are_bounded(self):
        self.activate()
        with patch.dict(jobs.HANDLERS, {"content_inventory": lambda: (_ for _ in ()).throw(ValueError("secret-token"))}):
            self.assertEqual(jobs.tick(now=self.now), 1)
            self.assertEqual(jobs.tick(now=self.now + timedelta(seconds=59)), 0)
            self.assertEqual(jobs.request_run(self.job.pk, now=self.now), "BACKOFF")
            self.assertEqual(jobs.tick(now=self.now + timedelta(minutes=1)), 1)
            self.assertEqual(jobs.tick(now=self.now + timedelta(minutes=2)), 0)
            self.assertEqual(jobs.tick(now=self.now + timedelta(minutes=3)), 1)
            self.assertEqual(jobs.tick(now=self.now + timedelta(minutes=4)), 0)
        self.assertEqual(BusinessJobRun.objects.count(), 3)
        for run in BusinessJobRun.objects.all():
            self.assertEqual(run.status, "failed")
            self.assertEqual(run.error_code, "HANDLER_ERROR")
            self.assertNotIn("secret-token", run.summary)
        self.job.refresh_from_db()
        self.assertEqual(self.job.retry_attempt, 0)

    def test_pause_while_running_survives_completion(self):
        self.activate()
        run = jobs.claim(self.job.pk, now=self.now)
        jobs.set_paused(self.job.pk, True, now=self.now)
        jobs.execute(run, now=self.now)
        self.job.refresh_from_db()
        self.assertEqual(self.job.state, "paused")
        self.assertIsNone(self.job.next_run_at)

    def test_repeated_resume_does_not_bypass_future_schedule(self):
        self.activate()
        jobs.tick(now=self.now)
        jobs.set_paused(self.job.pk, False, now=self.now + timedelta(minutes=1))
        self.assertEqual(jobs.tick(now=self.now + timedelta(minutes=1)), 0)

    def test_daily_budget_resets_at_seoul_midnight(self):
        local = timezone.localtime(self.now).replace(hour=23, minute=59, second=0, microsecond=0)
        self.activate(daily_limit=1)
        self.assertEqual(jobs.request_run(self.job.pk, now=local), "QUEUED")
        self.assertEqual(jobs.tick(now=local), 1)
        self.assertEqual(jobs.request_run(self.job.pk, now=local + timedelta(seconds=59)), "DAILY_LIMIT")
        self.assertEqual(jobs.request_run(self.job.pk, now=local + timedelta(minutes=1)), "QUEUED")

    def test_manual_paused_failure_has_no_automatic_retry(self):
        jobs.request_run(self.job.pk, now=self.now)
        with patch.dict(jobs.HANDLERS, {"content_inventory": lambda: 1 / 0}):
            self.assertEqual(jobs.tick(now=self.now), 1)
            self.assertEqual(jobs.tick(now=self.now + timedelta(minutes=2)), 0)
        self.job.refresh_from_db()
        self.assertEqual(self.job.retry_attempt, 0)
        self.assertIsNone(self.job.next_run_at)

    def test_unknown_handler_fails_closed_even_if_db_row_is_active(self):
        self.job.key = "shell"
        self.job.state = "active"
        self.job.next_run_at = self.now
        self.job.save()
        jobs.tick(now=self.now)
        run = BusinessJobRun.objects.get()
        self.assertEqual(run.error_code, "HANDLER_NOT_ALLOWED")
        self.job.refresh_from_db()
        self.assertEqual(self.job.state, "paused")


class SafeReportTests(TestCase):
    def setUp(self):
        # bulk_create avoids unrelated publication signals; fixtures are synthetic.
        Post.objects.bulk_create([
            Post(title=" Same ", category="bim", content="", is_published=True),
            Post(title="same", category="bim", content="", is_published=False, ai_review_passed=False),
        ])
        AIAutoKeywordQueue.objects.bulk_create([
            AIAutoKeywordQueue(keyword=" BIM ", category="bim", status="waiting"),
            AIAutoKeywordQueue(keyword="bim", category="bim", status="failed"),
        ])

    def test_inventory_counts_actual_rows_without_changing_content(self):
        result = jobs.content_inventory()
        self.assertEqual(result["posts"], 2)
        self.assertEqual(result["published"], 1)
        self.assertEqual(result["drafts"], 1)
        self.assertEqual(result["queue"]["waiting"], 1)
        self.assertEqual(Post.objects.count(), 2)
        self.assertEqual(AIAutoKeywordQueue.objects.count(), 2)

    def test_quality_report_detects_metadata_problems_without_ai(self):
        result = jobs.duplicate_quality()
        self.assertEqual(result["duplicate_title_groups"], 1)
        self.assertEqual(result["duplicate_keyword_groups"], 1)
        self.assertEqual(result["missing_description"], 2)
        self.assertEqual(result["review_failed"], 1)
        self.assertNotIn("Same", str(result))
        self.assertEqual(Post.objects.filter(is_published=True).count(), 1)


class DashboardTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user("business-staff", is_staff=True)
        self.member = get_user_model().objects.create_user("business-member")
        self.url = reverse("business_center")
        self.job = BusinessJob.objects.get(key="content_inventory")
        self.action = reverse("business_job_action", args=[self.job.pk])

    def test_anonymous_and_members_cannot_read_or_post(self):
        for user in (None, self.member):
            if user:
                self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 302)
            self.assertEqual(self.client.post(self.action, {"action": "run"}).status_code, 302)
        self.assertFalse(BusinessJobRun.objects.exists())
        self.job.refresh_from_db()
        self.assertFalse(self.job.run_requested)

    def test_every_center_layout_links_back_to_the_site_home(self):
        home = 'href="%s"' % reverse("home")
        self.client.force_login(self.staff)
        response = self.client.get(self.url)
        self.assertContains(response, 'class="home-link" ' + home)
        self.assertContains(response, "홈 화면")
        owner = get_user_model().objects.create_superuser("home-link-owner", password="x")
        self.client.force_login(owner)
        for name in ("business_hq_home", "business_growth"):
            page = self.client.get(reverse(name))
            self.assertEqual(page.status_code, 200, name)
            self.assertContains(page, home + ">", msg_prefix=name)
            self.assertContains(page, "홈 화면", msg_prefix=name)

    def test_staff_dashboard_shows_unknowns_and_does_not_initialize_writer(self):
        self.client.force_login(self.staff)
        response = self.client.get(self.url)
        self.assertContains(response, "AI BUSINESS CENTER")
        self.assertContains(response, "미연결")
        self.assertContains(response, "알 수 없음")
        self.assertContains(response, "www.abchickend.com")
        self.assertContains(response, "www.chickenbananalab.com")
        from .models import AIAutoWriterSetting
        self.assertFalse(AIAutoWriterSetting.objects.exists())
        self.assertFalse(BusinessJobRun.objects.exists())

    def test_actions_are_post_only_allowlisted_and_csrf_protected(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.action).status_code, 405)
        self.assertEqual(self.client.post(self.action, {"action": "publish"}).status_code, 400)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)
        self.assertEqual(client.post(self.action, {"action": "run"}).status_code, 403)
        client.get(self.url)
        token = client.cookies["csrftoken"].value
        response = client.post(self.action, {"action": "run"}, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 302)
        self.job.refresh_from_db()
        self.assertTrue(self.job.run_requested)
        self.assertFalse(BusinessJobRun.objects.exists())
        self.assertEqual(self.job.requested_by_id, self.staff.pk)

    def test_paid_and_publish_action_never_queue(self):
        self.client.force_login(self.staff)
        for action in ("paid_ai", "publish", "shell", "run_ai_auto_writer"):
            self.assertEqual(self.client.post(self.action, {"action": action}).status_code, 400)
        self.job.refresh_from_db()
        self.assertFalse(self.job.run_requested)

    def test_post_controls_pause_and_resume_without_executing(self):
        self.client.force_login(self.staff)
        for action, state in (("resume", "active"), ("pause", "paused")):
            self.assertEqual(self.client.post(self.action, {"action": action}).status_code, 302)
            self.job.refresh_from_db()
            self.assertEqual(self.job.state, state)
            self.assertFalse(BusinessJobRun.objects.exists())

    def test_history_shows_actual_report_and_escapes_database_text(self):
        self.client.force_login(self.staff)
        self.job.name = "<script>bad()</script>"
        self.job.save()
        jobs.request_run(self.job.pk)
        jobs.tick()
        response = self.client.get(self.url)
        self.assertContains(response, "&lt;script&gt;bad()&lt;/script&gt;")
        self.assertNotContains(response, "<script>bad()")
        self.assertContains(response, "현재 DB의 메타데이터를 점검했습니다.")
        self.assertContains(response, "전체 콘텐츠")


class ConcurrentClaimTests(TransactionTestCase):
    def test_two_database_connections_claim_only_one_run(self):
        # TransactionTestCase allows actual commits/independent SQLite connections.
        job, _ = BusinessJob.objects.update_or_create(
            key="content_inventory", defaults={"name": "인벤토리", "state": "active", "next_run_at": timezone.now()})
        barrier = Barrier(2)
        now = timezone.now()

        def worker():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                run = jobs.claim(job.pk, now=now)
                return run.pk if run else None
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: worker(), range(2)))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(BusinessJobRun.objects.filter(job=job, status="running").count(), 1)
