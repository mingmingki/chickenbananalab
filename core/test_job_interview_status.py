from pathlib import Path
from unittest.mock import Mock, patch

from django.conf import settings
from django.test import TestCase

from core import job_views


class JobInterviewStatusTests(TestCase):
    def _get(self, path, available):
        with patch("core.job_views.interview_analysis_available", return_value=available):
            return self.client.get(path)

    def test_interview_page_follows_availability(self):
        # 준비 중이면 면접 화면이 '준비 중' 안내만 하고 역할 선택을 내놓지 않는다(스크립트의 reset()).
        self.assertContains(self._get("/job/start/", False), "var JOB_INTERVIEW_READY = false;")
        self.assertContains(self._get("/job/start/", True), "var JOB_INTERVIEW_READY = true;")

    def test_intro_page_starts_the_interview_page_without_a_popup(self):
        html = self.client.get("/job/").content.decode()
        self.assertIn('data-qi-start-url="/job/start/"', html)
        self.assertIn('data-qi-can-start="true"', html)
        self.assertIn("core/css/quantity_intro.css", html)
        self.assertNotIn("cblAiJobMessengerModal", html)
        self.assertEqual(self.client.get("/ai-construction-jobs/").status_code, 200)

    def test_interview_runs_on_its_own_page_not_a_home_popup(self):
        page = self._get("/job/start/", True).content.decode()
        self.assertIn('<div id="cblAiJobMessengerModal" class="job-page">', page)
        self.assertNotIn("cblOpenAiJobChat", page)
        self.assertIn('href="/job/"', page)
        home = self._get("/", True).content.decode()
        self.assertNotIn('id="cblAiJobMessengerModal"', home)
        self.assertNotIn("cblOpenAiJobChat", home)
        self.assertNotIn("JOB_INTERVIEW_READY", home)

    def test_availability_needs_both_the_key_and_the_package(self):
        with patch("core.job_views._openai_api_key", return_value=""), patch("core.job_views.OpenAI", Mock()):
            self.assertFalse(job_views.interview_analysis_available())
        with patch("core.job_views._openai_api_key", return_value="value"), patch("core.job_views.OpenAI", None):
            self.assertFalse(job_views.interview_analysis_available())
        with patch("core.job_views._openai_api_key", return_value="value"), patch("core.job_views.OpenAI", Mock()):
            self.assertTrue(job_views.interview_analysis_available())

    def test_failed_analysis_returns_no_result_and_leaves_no_report(self):
        with patch("core.job_views.get_openai_client", return_value=None):
            response = self.client.post(
                "/api/job/analyze/",
                data={"profile": {}, "answers": [{"q_index": 0, "question": "질문", "answer": "답변"}]},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 503)
        payload = response.json()
        self.assertFalse(payload["ok"])
        self.assertNotIn("result", payload)
        self.assertEqual(self.client.get("/api/job/download-report/").status_code, 404)


class JobInterviewReportSourceTests(TestCase):
    def test_report_script_keeps_no_made_up_values(self):
        source = (Path(settings.BASE_DIR) / "core/templates/core/job_start.html").read_text(encoding="utf-8")
        for fallback in ("data.result || {}", "grade: 'B'", "r.grade || 'B'", "scores[key] || 3"):
            with self.subTest(fallback=fallback):
                self.assertNotIn(fallback, source)
