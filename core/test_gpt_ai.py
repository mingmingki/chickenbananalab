"""블로그 AI를 모두 GPT로 부르기(2026-12-08 결정: Gemini를 걷어냄)."""

import base64
import importlib
import pathlib
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase

from core import ai_writer, gpt_ai
from core.models import GeminiUsageLog


def text_usage(input_tokens=1200, output_tokens=300, reasoning=40):
    return SimpleNamespace(
        input_tokens=input_tokens, output_tokens=output_tokens, total_tokens=input_tokens + output_tokens,
        input_tokens_details=SimpleNamespace(cached_tokens=0),
        output_tokens_details=SimpleNamespace(reasoning_tokens=reasoning),
    )


def citation(text, cited, url, title):
    """text 안의 cited 위치에 붙는 url_citation."""
    start = text.index(cited)
    return SimpleNamespace(type="url_citation", start_index=start, end_index=start + len(cited), url=url, title=title)


def text_response(text):
    return SimpleNamespace(
        output_text=text,
        output=[SimpleNamespace(type="message", content=[SimpleNamespace(annotations=[])])],
        usage=text_usage(),
    )


def search_response(text, citations=(), searched=True, listed=()):
    """GPT 웹 검색 답. citations는 citation(...) 목록, listed는 검색 결과 (title, url) 목록."""
    output = []
    if searched:
        output.append(SimpleNamespace(
            type="web_search_call",
            action=SimpleNamespace(type="search", sources=[SimpleNamespace(title=t, url=u) for t, u in listed]),
        ))
    output.append(SimpleNamespace(type="message", content=[SimpleNamespace(annotations=list(citations))]))
    return SimpleNamespace(output_text=text, output=output, usage=text_usage(input_tokens=12000))


def image_response(data=b"\xff\xd8\xffjpeg"):
    return SimpleNamespace(
        data=[SimpleNamespace(b64_json=base64.b64encode(data).decode())],
        usage=SimpleNamespace(input_tokens=600, output_tokens=924, total_tokens=1524),
    )


class GptTestCase(TestCase):
    """실제 OpenAI 대신 가짜 클라이언트를 쓰게 한다."""

    def setUp(self):
        self.client = mock.Mock()
        for patcher in (
            mock.patch.object(gpt_ai, "ENABLED", True),
            mock.patch.dict("os.environ", {"OPENAI_BLOG_API_KEY": "test-blog-key"}),
            mock.patch.object(gpt_ai.openai, "OpenAI", return_value=self.client),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)


class GptConfigTests(TestCase):
    def test_tests_never_call_gpt_by_default(self):
        with mock.patch.dict("os.environ", {"OPENAI_BLOG_API_KEY": "real-key-on-a-dev-mac"}):
            module = importlib.reload(gpt_ai)
            self.assertFalse(module.is_configured())
            with self.assertRaises(module.NotConfigured):
                module.generate_text("안녕")
        importlib.reload(gpt_ai)

    def test_other_openai_keys_do_not_turn_it_on(self):
        env = {"OPENAI_BLOG_API_KEY": "", "OPENAI_API_KEY": "x", "OPENAI_QUANTITY_API_KEY": "y"}
        with mock.patch.dict("os.environ", env), mock.patch.object(gpt_ai, "ENABLED", True):
            self.assertFalse(gpt_ai.is_configured())

    def test_defaults_and_old_quality_setting_is_ignored(self):
        # 서버 .env의 OPENAI_IMAGE_QUALITY=high(예전 값)는 사진 화질을 바꾸지 않는다.
        with mock.patch.dict("os.environ", {"OPENAI_IMAGE_QUALITY": "high"}):
            module = importlib.reload(gpt_ai)
            self.assertEqual(
                (module.TEXT_MODEL, module.IMAGE_MODEL, module.IMAGE_QUALITY, module.IMAGE_SIZE),
                ("gpt-6-luna", "gpt-image-2.6-flare", "medium", "1536x864"),
            )
        importlib.reload(gpt_ai)

    def test_no_code_calls_gemini_anymore(self):
        core = pathlib.Path(__file__).resolve().parent
        offenders = []
        for path in core.rglob("*.py"):
            if path.name.startswith("test_") or "migrations" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            for needle in ("from google import genai", "google.genai", "generate_content(", "get_gemini_client"):
                if needle in source:
                    offenders.append(f"{path.relative_to(core)}: {needle}")
        self.assertEqual(offenders, [])


class GenerateTextTests(GptTestCase):
    def test_json_text_is_sent_without_storing_and_logged(self):
        self.client.responses.create.return_value = text_response('{"score": 9}')

        def review_post_value():
            return gpt_ai.generate_text("JSON으로 답해라", json_mode=True)

        self.assertEqual(review_post_value(), '{"score": 9}')
        call = self.client.responses.create.call_args.kwargs
        self.assertEqual(call["model"], "gpt-6-luna")
        self.assertEqual(call["text"], {"format": {"type": "json_object"}})
        self.assertFalse(call["store"])
        self.assertNotIn("temperature", call)  # gpt-6-luna는 temperature를 받지 않는다
        log = GeminiUsageLog.objects.get()
        self.assertEqual((log.feature, log.model, log.prompt_tokens, log.output_tokens, log.thoughts_tokens),
                         ("ai_factcheck", "gpt-6-luna", 1200, 300, 40))

    def test_json_mode_adds_the_json_word_when_the_prompt_lacks_it(self):
        self.client.responses.create.return_value = text_response("{}")
        gpt_ai.generate_text("제목만 다듬어라", json_mode=True)
        self.assertIn("JSON", self.client.responses.create.call_args.kwargs["input"])

    def test_failure_is_logged_and_raised(self):
        self.client.responses.create.side_effect = RuntimeError("Error code: 429 - insufficient_quota")
        with self.assertRaises(RuntimeError):
            gpt_ai.generate_text("안녕")
        log = GeminiUsageLog.objects.get()
        self.assertFalse(log.is_success)
        self.assertIn("429", log.error_message)


class SearchTests(GptTestCase):
    TEXT = "- 국토부가 12월 5일 건설현장 동절기 안전점검을 시작했다. ([molit.go.kr](https://molit.go.kr/a))"

    def test_search_is_limited_and_reads_citations(self):
        cite = citation(self.TEXT, "([molit.go.kr](https://molit.go.kr/a))", "https://molit.go.kr/a", "국토부 보도자료")
        self.client.responses.create.return_value = search_response(self.TEXT, [cite], listed=[("기사", "https://news/a")])

        result = gpt_ai.search("최근 건설 이슈", max_searches=1)

        call = self.client.responses.create.call_args.kwargs
        self.assertEqual(call["tools"], [{"type": "web_search"}])
        self.assertEqual(call["max_tool_calls"], 1)
        self.assertEqual(result.search_calls, 1)
        self.assertEqual(result.sources, [{"title": "국토부 보도자료", "url": "https://molit.go.kr/a"}])
        self.assertEqual(gpt_ai.strip_citations(result.text), "- 국토부가 12월 5일 건설현장 동절기 안전점검을 시작했다.")
        self.assertEqual(GeminiUsageLog.objects.get().metadata, {"web_search_calls": 1})

    def test_search_results_count_when_nothing_is_cited(self):
        self.client.responses.create.return_value = search_response("답", listed=[("기사", "https://news/a")])
        self.assertEqual(gpt_ai.search("질문").sources, [{"title": "기사", "url": "https://news/a"}])

    def test_answer_without_a_search_has_no_sources(self):
        self.client.responses.create.return_value = search_response("기억으로 쓴 답", searched=False)
        result = gpt_ai.search("질문")
        self.assertEqual((result.search_calls, result.sources), (0, []))


class ImageTests(GptTestCase):
    def test_picture_is_a_medium_16_9_jpeg_and_logged_as_image(self):
        self.client.images.generate.return_value = image_response()

        filename, file = ai_writer.make_generated_image_file("겨울 건설현장 안전 점검", prefix="thumb")

        call = self.client.images.generate.call_args.kwargs
        self.assertEqual(
            (call["model"], call["size"], call["quality"], call["output_format"]),
            ("gpt-image-2.6-flare", "1536x864", "medium", "jpeg"),
        )
        # 사진 속 글자 금지 규칙이 그대로 붙는다.
        self.assertIn("ABSOLUTE IMAGE REQUIREMENT", call["prompt"])
        self.assertTrue(filename.endswith(".jpg"))
        self.assertEqual(file.read(), b"\xff\xd8\xffjpeg")
        log = GeminiUsageLog.objects.get()
        self.assertEqual((log.feature, log.model, log.output_tokens), ("ai_image", "gpt-image-2.6-flare", 924))
        self.assertEqual(log.metadata, {"size": "1536x864", "quality": "medium"})


class WriterStepTests(GptTestCase):
    def test_headline_uses_gpt_json(self):
        self.client.responses.create.return_value = text_response(
            '{"title": "겨울철 콘크리트 타설 전 확인할 보온 양생 기준", "thumbnail_text": "겨울 타설 보온 양생"}'
        )
        ai_writer._cbl_generate_title_thumbnail_pair(
            keywords="겨울철 콘크리트 타설", current_title="겨울철 콘크리트 타설 주의사항", category="construction_work",
        )
        call = self.client.responses.create.call_args.kwargs
        self.assertEqual(call["text"], {"format": {"type": "json_object"}})
        self.assertEqual(GeminiUsageLog.objects.get().feature, "ai_headline")

    def test_strict_fact_check_needs_a_real_search(self):
        self.client.responses.create.return_value = search_response("확인 결과", searched=False)
        with self.assertRaises(ValueError):
            ai_writer._cbl_strict_grounded_generate("팩트체크")

        self.client.responses.create.return_value = search_response("확인 결과", listed=[("기사", "https://news/a")])
        text, sources = ai_writer._cbl_strict_grounded_generate("팩트체크")
        self.assertEqual((text, sources), ("확인 결과", [{"title": "기사", "url": "https://news/a"}]))

    def test_translation_does_not_pay_for_search(self):
        self.client.responses.create.return_value = text_response("{}")
        ai_writer.ai_generate_text("번역해라", search=False)
        self.assertNotIn("tools", self.client.responses.create.call_args.kwargs)
