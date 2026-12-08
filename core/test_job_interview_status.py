from pathlib import Path
import json
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase

from core import gpt_ai, job_views
from core.models import GeminiUsageLog
from core.test_gpt_ai import GptTestCase, text_response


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

    def test_availability_follows_the_blog_gpt_key(self):
        # 2026-12-08 "지피티로": 면접도 블로그 GPT 키(OPENAI_BLOG_API_KEY)만 본다.
        others = {"OPENAI_API_KEY": "x", "OPENAI_KEY": "x", "OPENAI_QUANTITY_API_KEY": "x"}
        with patch.object(gpt_ai, "ENABLED", True):
            with patch.dict("os.environ", {**others, "OPENAI_BLOG_API_KEY": ""}):
                self.assertFalse(job_views.interview_analysis_available())
            with patch.dict("os.environ", {"OPENAI_BLOG_API_KEY": "blog-key"}):
                self.assertTrue(job_views.interview_analysis_available())
        with patch.dict("os.environ", {"OPENAI_BLOG_API_KEY": "blog-key"}):
            self.assertFalse(job_views.interview_analysis_available())  # 테스트 명령에서는 꺼져 있다

    def test_failed_analysis_returns_no_result_and_leaves_no_report(self):
        with patch("core.job_views.interview_analysis_available", return_value=False):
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


ANALYSIS = {
    "scores": {"expertise": 4, "field_response": 4, "problem_solving": 3, "communication": 4, "growth_potential": 5},
    "summary": "요약",
}


class JobInterviewGptTests(GptTestCase):
    """받아쓰기·결과표 분석이 블로그 GPT 모듈(core/gpt_ai.py)로 가고 사용량 표에 남는다."""

    def test_answer_is_transcribed_with_the_blog_key_and_logged(self):
        self.client.audio.transcriptions.create.return_value = SimpleNamespace(
            text=" 거푸집 존치기간을 지켰습니다. ",
            usage=SimpleNamespace(input_tokens=90, output_tokens=12, total_tokens=102, seconds=None),
        )
        media = SimpleUploadedFile("a.webm", b"webm-bytes", content_type="audio/webm")
        response = Client().post("/api/job/transcribe-answer/", {"media": media, "q_index": 0, "question": "질문"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"]["answer"], "거푸집 존치기간을 지켰습니다.")
        kwargs = self.client.audio.transcriptions.create.call_args.kwargs
        self.assertEqual((kwargs["model"], kwargs["language"]), (gpt_ai.TRANSCRIBE_MODEL, "ko"))
        self.assertEqual(kwargs["file"], ("a.webm", b"webm-bytes", "audio/webm"))
        self.assertEqual(gpt_ai.openai.OpenAI.call_args.kwargs["api_key"], "test-blog-key")
        log = GeminiUsageLog.objects.get()
        self.assertEqual((log.feature, log.total_tokens, log.is_success), ("ai_job_transcribe", 102, True))

    def test_report_is_analysed_with_a_strict_schema_and_logged(self):
        self.client.responses.create.return_value = text_response(json.dumps(ANALYSIS, ensure_ascii=False))
        response = Client().post(
            "/api/job/analyze/",
            data={"profile": {"field": "공사"}, "answers": [{"q_index": 0, "question": "질문", "answer": "답변"}]},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        result = response.json()["result"]
        self.assertEqual((result["overall_score"], result["grade"]), (80, "A"))
        kwargs = self.client.responses.create.call_args.kwargs
        self.assertEqual(kwargs["model"], job_views.INTERVIEW_MODEL)
        self.assertEqual(kwargs["text"]["format"]["name"], "construction_interview_report")
        self.assertIs(kwargs["text"]["format"]["schema"], job_views.INTERVIEW_RESULT_SCHEMA)
        self.assertTrue(kwargs["text"]["format"]["strict"])
        self.assertEqual((kwargs["max_output_tokens"], kwargs["store"]), (2400, False))
        self.assertEqual([item["role"] for item in kwargs["input"]], ["system", "user"])
        self.assertEqual(GeminiUsageLog.objects.get().feature, "ai_job_interview")

    def test_a_gpt_error_is_logged_and_gives_no_result(self):
        self.client.responses.create.side_effect = RuntimeError("down")
        response = Client().post(
            "/api/job/analyze/",
            data={"profile": {}, "answers": [{"q_index": 0, "question": "질문", "answer": "답변"}]},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("result", response.json())
        log = GeminiUsageLog.objects.get()
        self.assertEqual((log.feature, log.is_success), ("ai_job_interview", False))


class JobInterviewReportSourceTests(TestCase):
    def test_report_script_keeps_no_made_up_values(self):
        source = (Path(settings.BASE_DIR) / "core/templates/core/job_start.html").read_text(encoding="utf-8")
        for fallback in ("data.result || {}", "grade: 'B'", "r.grade || 'B'", "scores[key] || 3"):
            with self.subTest(fallback=fallback):
                self.assertNotIn(fallback, source)

    def test_page_has_no_old_draft_report_or_openai_wording(self):
        # 예전 글자 면접용 '리포트 초안'(늘 A등급)은 호출되지 않는 코드였고 지웠다.
        source = (Path(settings.BASE_DIR) / "core/templates/core/job_start.html").read_text(encoding="utf-8")
        for text in ("리포트 초안", "OpenAI", "function showQuestion"):
            with self.subTest(text=text):
                self.assertNotIn(text, source)
