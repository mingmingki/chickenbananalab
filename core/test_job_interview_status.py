from pathlib import Path
import json
import re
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
        # 준비 중이면 '준비 중' 안내와 돌아가기만 보이고 시작하기 버튼을 내놓지 않는다.
        closed = self._get("/job/start/", False)
        self.assertContains(closed, 'data-ready="false"')
        self.assertContains(closed, "AI 면접은 지금 준비 중이에요.")
        self.assertNotContains(closed, "data-jb-start")
        opened = self._get("/job/start/", True)
        self.assertContains(opened, 'data-ready="true"')
        self.assertContains(opened, "data-jb-start")
        self.assertNotContains(opened, "준비 중")

    def test_intro_page_starts_the_interview_page_without_a_popup(self):
        html = self.client.get("/job/").content.decode()
        self.assertIn('data-qi-start-url="/job/start/"', html)
        self.assertIn('data-qi-can-start="true"', html)
        self.assertIn("core/css/quantity_intro.css", html)
        self.assertNotIn("cblAiJobMessengerModal", html)
        self.assertEqual(self.client.get("/ai-construction-jobs/").status_code, 200)

    def test_interview_is_a_full_screen_stage_not_a_chat_popup(self):
        # 2026-12-16: 채팅창 상자 대신 AI 수량산출처럼 화면 전체에서 한 단계씩 진행한다.
        page = self._get("/job/start/", True).content.decode()
        self.assertIn('<div id="jobStage" class="jb-stage"', page)
        for old in ("cblAiJobMessengerModal", "cblOpenAiJobChat", "job-input-area", "CBL 봇"):
            self.assertNotIn(old, page)
        for step in ("프로필 입력", "장비 확인", "AI 영상 면접", "AI 결과표"):
            self.assertIn(step, page)
        for asset in ("css/job_stage.css", "css/quantity_stage.css", "css/quantity_deck.css", "js/job_stage.js"):
            self.assertIn("core/" + asset, page)
        self.assertIn('href="/job/"', page)
        self.assertIn("csrfmiddlewaretoken", page)  # 로그인하지 않은 사람도 답변을 보낼 수 있어야 한다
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
    def setUp(self):
        core = Path(settings.BASE_DIR) / "core"
        self.source = "".join((core / name).read_text(encoding="utf-8") for name in (
            "templates/core/job_start.html", "static/core/js/job_stage.js"))

    def test_report_script_keeps_no_made_up_values(self):
        source = self.source
        for fallback in ("data.result || {}", "grade: 'B'", "r.grade || 'B'", "scores[key] || 3"):
            with self.subTest(fallback=fallback):
                self.assertNotIn(fallback, source)

    def test_page_has_no_old_draft_report_or_openai_wording(self):
        # 예전 글자 면접용 '리포트 초안'(늘 A등급)은 호출되지 않는 코드였고 지웠다.
        for text in ("리포트 초안", "OpenAI"):
            with self.subTest(text=text):
                self.assertNotIn(text, self.source)

    def test_script_calls_the_existing_interview_apis(self):
        for path in ("/api/job/transcribe-answer/", "/api/job/analyze/", "/api/job/download-report/"):
            with self.subTest(path=path):
                self.assertIn(f'"{path}"', self.source)

    def test_every_career_and_field_has_questions_in_the_page(self):
        bank = json.loads(re.search(r"var questionBank = (\{.*?\n  \});", self.source, re.S).group(1))
        self.assertEqual(set(bank), set(job_views.JOB_FIELDS))
        for field, group in bank.items():
            self.assertEqual(set(group), set(job_views.CAREER_LEVELS), field)
            for career, questions in group.items():
                self.assertGreaterEqual(len(questions), 4, (field, career))
