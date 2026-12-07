"""자동글 본문을 GPT로 쓰기(2026-12-08 결정: gpt-6-luna)."""

import json
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase

from core import ai_writer, keyword_quality, post_body_ai
from core.models import GeminiUsageLog

BODY_JSON = json.dumps({"title": "건설현장 위험성평가 점검 항목", "content": "<h2>시점</h2><p>본문</p>"}, ensure_ascii=False)


def fake_openai(output_text=BODY_JSON, error=None):
    client = mock.Mock()
    if error is not None:
        client.responses.create.side_effect = error
    else:
        client.responses.create.return_value = SimpleNamespace(
            output_text=output_text,
            usage=SimpleNamespace(
                input_tokens=4238, output_tokens=2275, total_tokens=6513,
                input_tokens_details=SimpleNamespace(cached_tokens=0),
                output_tokens_details=SimpleNamespace(reasoning_tokens=900),
            ),
        )
    return client


def generate_ai_post(prompt):
    # 사용량 표의 기능 이름은 호출 스택의 함수 이름으로 정해진다.
    return ai_writer.generate_post_body_text(prompt)


class PostBodyModelTests(TestCase):
    def setUp(self):
        patcher = mock.patch.object(post_body_ai, "ENABLED", True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_tests_never_call_gpt_by_default(self):
        import importlib

        with mock.patch.dict("os.environ", {"OPENAI_BLOG_API_KEY": "real-key-on-a-dev-mac"}):
            module = importlib.reload(post_body_ai)
            self.assertFalse(module.is_configured())
        importlib.reload(post_body_ai)

    def test_blog_key_sends_the_body_prompt_to_gpt_and_logs_usage(self):
        client = fake_openai()
        with mock.patch.dict("os.environ", {"OPENAI_BLOG_API_KEY": "test-blog-key"}), \
                mock.patch.object(post_body_ai.openai, "OpenAI", return_value=client) as sdk, \
                mock.patch.object(ai_writer, "gemini_generate_text") as gemini:
            text = generate_ai_post("본문 프롬프트, JSON으로만 답해라")

        self.assertEqual(text, BODY_JSON)
        gemini.assert_not_called()
        self.assertEqual(sdk.call_args.kwargs["api_key"], "test-blog-key")
        call = client.responses.create.call_args.kwargs
        self.assertEqual(call["model"], "gpt-6-luna")
        self.assertEqual(call["text"], {"format": {"type": "json_object"}})
        self.assertFalse(call["store"])
        log = GeminiUsageLog.objects.get()
        self.assertEqual((log.feature, log.model, log.prompt_tokens, log.output_tokens, log.thoughts_tokens),
                         ("ai_post_body", "gpt-6-luna", 4238, 2275, 900))
        self.assertTrue(log.is_success)

    def test_without_a_blog_key_gemini_still_writes(self):
        with mock.patch.dict("os.environ", {"OPENAI_BLOG_API_KEY": ""}), \
                mock.patch.object(post_body_ai.openai, "OpenAI") as sdk, \
                mock.patch.object(ai_writer, "gemini_generate_text", return_value=BODY_JSON) as gemini:
            self.assertEqual(generate_ai_post("본문 프롬프트"), BODY_JSON)
        gemini.assert_called_once_with("본문 프롬프트")
        sdk.assert_not_called()

    def test_other_openai_keys_do_not_switch_the_body(self):
        # 면접 연습·쇼츠 대본·수량산출 키를 넣는다고 블로그 본문이 GPT로 바뀌지 않는다.
        env = {"OPENAI_BLOG_API_KEY": "", "OPENAI_API_KEY": "x", "OPENAI_QUANTITY_API_KEY": "y"}
        with mock.patch.dict("os.environ", env):
            self.assertFalse(post_body_ai.is_configured())

    def test_gpt_failure_is_logged_and_raised(self):
        client = fake_openai(error=RuntimeError("Error code: 401 - Incorrect API key provided: sk-proj-abcdefghijk"))
        with mock.patch.dict("os.environ", {"OPENAI_BLOG_API_KEY": "bad"}), \
                mock.patch.object(post_body_ai.openai, "OpenAI", return_value=client), \
                mock.patch.object(ai_writer, "gemini_generate_text") as gemini:
            with self.assertRaises(RuntimeError):
                generate_ai_post("본문 프롬프트")
        gemini.assert_not_called()
        log = GeminiUsageLog.objects.get()
        self.assertFalse(log.is_success)
        self.assertEqual(log.feature, "ai_post_body")

    def test_model_can_be_changed_with_an_env_setting(self):
        import importlib

        with mock.patch.dict("os.environ", {"OPENAI_POST_BODY_MODEL": "gpt-6.2-sol"}):
            module = importlib.reload(post_body_ai)
            self.assertEqual(module.POST_BODY_MODEL, "gpt-6.2-sol")
        importlib.reload(post_body_ai)
        self.assertEqual(post_body_ai.POST_BODY_MODEL, "gpt-6-luna")

    def test_openai_quota_failure_reads_clearly(self):
        message = ("Error code: 429 - {'error': {'message': 'You exceeded your current quota', "
                   "'type': 'insufficient_quota'}}")
        self.assertIn("OpenAI 크레딧", keyword_quality.friendly_failure(message))
        self.assertIn("API 키", keyword_quality.friendly_failure(
            "Error code: 401 - Incorrect API key provided: sk-proj-abcdefghijk"))
