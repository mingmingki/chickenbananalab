from datetime import timedelta
from pathlib import Path
import json
import random
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from core import gpt_ai, job_questions, job_views
from core.models import GeminiUsageLog, JobInterviewAttempt
from core.test_gpt_ai import GptTestCase, text_response


def member(username="member", **extra):
    """로그인한 회원의 브라우저."""
    browser = Client()
    browser.force_login(User.objects.create_user(username, password=None, **extra))
    return browser


def begin(browser, **body):
    """질문을 받아 면접을 시작한다."""
    with patch("core.job_views.interview_analysis_available", return_value=True):
        return browser.post(
            "/api/job/questions/", {"career": "중견", "field": "공사", "mode": "practice", **body},
            content_type="application/json",
        )


def send_answer(browser, attempt, q_index=0, text="답변"):
    """가짜 받아쓰기로 답변 하나를 보낸다. transcribed = AI를 불렀는지."""
    media = SimpleUploadedFile("a.webm", b"webm-bytes", content_type="audio/webm")
    with patch("core.job_views.interview_analysis_available", return_value=True), \
            patch.object(gpt_ai, "transcribe", return_value=text) as transcribe:
        response = browser.post(
            "/api/job/transcribe-answer/", {"media": media, "attempt": attempt, "q_index": q_index, "duration": 42})
    response.transcribed = transcribe.called
    return response


class JobInterviewStatusTests(TestCase):
    def setUp(self):
        self.client = member()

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

    def test_intro_page_starts_the_interview_page_after_login(self):
        html = self.client.get("/job/").content.decode()
        self.assertIn('data-qi-start-url="/job/start/"', html)
        self.assertIn('data-qi-can-start="true"', html)
        guest = Client().get("/job/").content.decode()
        self.assertIn('data-qi-can-start="false"', guest)
        self.assertIn('id="qiLoginModal"', guest)
        self.assertIn('<input type="hidden" name="next" value="/job/start/">', guest)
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
        self.assertIn("csrfmiddlewaretoken", page)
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
        attempt = begin(self.client).json()["attempt"]
        send_answer(self.client, attempt)
        with patch("core.job_views.interview_analysis_available", return_value=False):
            response = self.client.post("/api/job/analyze/", {"attempt": attempt}, content_type="application/json")
        self.assertEqual(response.status_code, 503)
        payload = response.json()
        self.assertFalse(payload["ok"])
        self.assertNotIn("result", payload)
        self.assertEqual(self.client.get("/api/job/download-report/").status_code, 404)


class JobInterviewAccessTests(TestCase):
    """유료 AI를 쓰므로 로그인한 회원만, 하루 정해진 횟수까지만 면접을 본다."""

    def test_guests_are_sent_to_login_and_cannot_call_the_apis(self):
        guest = Client()
        self.assertRedirects(
            guest.get("/job/start/"), reverse("login") + "?next=/job/start/", fetch_redirect_response=False)
        self.assertEqual(begin(guest).status_code, 401)
        answer = send_answer(guest, 1)
        self.assertEqual((answer.status_code, answer.transcribed), (401, False))
        with patch.object(gpt_ai, "generate_structured") as generate:
            self.assertEqual(guest.post("/api/job/analyze/", {}, content_type="application/json").status_code, 401)
        generate.assert_not_called()

    def test_an_interview_counts_when_the_first_answer_goes_to_the_ai(self):
        browser = member()
        for left in (3, 2, 1):
            self.assertContains(self._start_page(browser), f'data-remaining="{left}"')
            begin(browser)  # 질문만 보고 나가면 세지 않는다
            attempt = begin(browser).json()["attempt"]
            for q_index in range(5):
                self.assertEqual(send_answer(browser, attempt, q_index).status_code, 200)
        page = self._start_page(browser)
        self.assertContains(page, 'data-ready="false"')
        self.assertContains(page, "오늘 볼 수 있는 면접 3번을 모두 봤어요.")
        self.assertEqual(begin(browser).status_code, 429)
        JobInterviewAttempt.objects.update(used_at=timezone.now() - timedelta(days=1))
        self.assertEqual(begin(browser).status_code, 200)

    def test_questions_drawn_in_advance_do_not_get_past_the_limit(self):
        browser = member()
        attempt = begin(browser).json()["attempt"]
        self._use(3)
        answer = send_answer(browser, attempt)
        self.assertEqual((answer.status_code, answer.transcribed), (429, False))

    def test_staff_have_no_daily_limit(self):
        browser = member("boss", is_staff=True)
        self._use(5)
        self.assertContains(self._start_page(browser), 'data-remaining=""')
        self.assertEqual(send_answer(browser, begin(browser).json()["attempt"]).status_code, 200)

    def test_answers_need_the_running_interview_of_the_same_member(self):
        first, second = member("first"), member("second")
        attempt = begin(first).json()["attempt"]
        self.assertEqual(send_answer(second, attempt).status_code, 409)
        self.assertEqual(send_answer(first, "x").status_code, 409)
        for q_index in (-1, 5, "x"):
            self.assertEqual(send_answer(first, attempt, q_index).status_code, 400)
        begin(first)
        self.assertEqual(send_answer(first, attempt).status_code, 409)  # 새 면접을 시작하면 앞 면접은 끝난다

    def test_ai_calls_of_one_interview_are_capped(self):
        browser = member()
        attempt = begin(browser).json()["attempt"]
        send_answer(browser, attempt)
        JobInterviewAttempt.objects.update(transcribe_count=15, analyze_count=5)
        answer = send_answer(browser, attempt)
        self.assertEqual((answer.status_code, answer.transcribed), (429, False))
        with patch("core.job_views.interview_analysis_available", return_value=True), \
                patch.object(gpt_ai, "generate_structured") as generate:
            response = browser.post("/api/job/analyze/", {"attempt": attempt}, content_type="application/json")
        self.assertEqual(response.status_code, 429)
        generate.assert_not_called()

    def test_the_record_keeps_questions_but_no_answers(self):
        browser = member()
        attempt = begin(browser, field="BIM", career="신입", mode="real").json()["attempt"]
        send_answer(browser, attempt, text="비밀 답변")
        row = JobInterviewAttempt.objects.get()
        self.assertEqual((row.field, row.career, row.mode, row.transcribe_count), ("BIM", "신입", "real", 1))
        self.assertNotIn("비밀 답변", str(JobInterviewAttempt.objects.values().get()))

    def _use(self, times):
        for _ in range(times):
            JobInterviewAttempt.objects.create(
                user=User.objects.get(), career="중견", field="공사", mode="real", used_at=timezone.now())

    def _start_page(self, browser):
        with patch("core.job_views.interview_analysis_available", return_value=True):
            return browser.get("/job/start/")


class JobQuestionTests(TestCase):
    def test_every_field_and_career_has_enough_distinct_questions(self):
        for field in job_views.JOB_FIELDS:
            for career in job_views.CAREER_LEVELS:
                for kind in job_questions.ORDER[1:]:
                    questions = job_questions.pool(kind, field, career)
                    with self.subTest(field=field, career=career, kind=kind):
                        self.assertGreaterEqual(len(questions), 4)  # 최근 세 번을 빼도 하나는 남는다
                        self.assertEqual(len(questions), len(set(questions)))

    def test_one_question_of_each_kind_in_the_usual_order(self):
        chosen = job_questions.pick("공무", "시니어", rng=random.Random(1))
        self.assertEqual([item["kind"] for item in chosen], ["intro", "motive", "knowledge", "situation", "experience"])

    def test_questions_of_the_last_three_interviews_are_not_repeated(self):
        browser = member()
        seen = []
        for _ in range(4):
            data = begin(browser).json()
            self.assertEqual([item["panel"] for item in data["questions"]], ["인사", "인사", "실무", "실무", "실무"])
            seen += [item["question"] for item in data["questions"][1:]]
        self.assertEqual(len(seen), len(set(seen)))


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
        browser = member()
        attempt = begin(browser).json()["attempt"]
        response = browser.post("/api/job/transcribe-answer/", {"media": media, "attempt": attempt, "q_index": 0})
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
        browser = member()
        drawn = begin(browser).json()
        send_answer(browser, drawn["attempt"], 2, text="피복두께를 먼저 봅니다.")
        response = browser.post(
            "/api/job/analyze/",
            data={"attempt": drawn["attempt"], "answers": [{"q_index": 0, "question": "질문", "answer": "브라우저가 꾸민 답"}]},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["remaining"], 2)
        result = response.json()["result"]
        self.assertEqual((result["overall_score"], result["grade"]), (80, "A"))
        kwargs = self.client.responses.create.call_args.kwargs
        self.assertEqual(kwargs["model"], job_views.INTERVIEW_MODEL)
        self.assertEqual(kwargs["text"]["format"]["name"], "construction_interview_report")
        self.assertIs(kwargs["text"]["format"]["schema"], job_views.INTERVIEW_RESULT_SCHEMA)
        self.assertTrue(kwargs["text"]["format"]["strict"])
        self.assertEqual((kwargs["max_output_tokens"], kwargs["store"]), (2400, False))
        self.assertEqual([item["role"] for item in kwargs["input"]], ["system", "user"])
        prompt = kwargs["input"][1]["content"]
        self.assertIn(f"질문 3 [직무 지식]: {drawn['questions'][2]['question']}", prompt)
        self.assertIn("피복두께를 먼저 봅니다.", prompt)
        self.assertIn("전체 5문항 중 1문항", prompt)
        self.assertNotIn("브라우저가 꾸민 답", prompt)  # 서버가 받아쓴 답변만 평가한다
        self.assertEqual(browser.get("/api/job/download-report/")["Content-Type"], "application/pdf")
        self.assertEqual(GeminiUsageLog.objects.get().feature, "ai_job_interview")

    def test_a_gpt_error_is_logged_and_gives_no_result(self):
        self.client.responses.create.side_effect = RuntimeError("down")
        browser = member()
        attempt = begin(browser).json()["attempt"]
        send_answer(browser, attempt)
        response = browser.post("/api/job/analyze/", {"attempt": attempt}, content_type="application/json")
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
        for path in ("/api/job/questions/", "/api/job/transcribe-answer/", "/api/job/analyze/", "/api/job/download-report/"):
            with self.subTest(path=path):
                self.assertIn(f'"{path}"', self.source)

    def test_screen_shows_whose_turn_it_is(self):
        for turn in ("ask", "think", "answer"):
            self.assertIn(f'data-turn="{turn}"', self.source)
        for text in ("AI 면접관", "생각할 시간", "내 답변", "면접관 질문과 내 답변"):
            self.assertIn(text, self.source)
        # 시간은 서버의 한 곳(job_questions.MODES)에서만 정한다
        self.assertIn('{{ job_modes|json_script:"jobModes" }}', self.source)
        self.assertEqual([mode["think"] for mode in job_questions.MODES.values()], [60, 30])
