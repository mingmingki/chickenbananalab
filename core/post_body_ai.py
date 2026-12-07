"""자동글 본문을 OpenAI(GPT)로 쓴다. 블로그용 키가 없으면 기존 Gemini로 쓴다.

2026-12-08 운영 비교(같은 본문 프롬프트): gemini-2.5-flash 요청은 실제로 3.5-flash-lite가 답해
3번 모두 품질 검사에서 떨어졌다(JSON 깨짐 1, 1500자 미만 2). gpt-6-luna는 통과했고 참고자료 밖의
사실을 지어내지 않았다. 본문 1편 비용은 약 2원으로, 사진 2장(약 260원)에 비하면 작다.

키는 OPENAI_BLOG_API_KEY로 따로 둔다. OPENAI_API_KEY는 면접 연습·쇼츠 대본도 읽으므로, 그 이름에
키를 넣으면 그쪽 기능까지 켜진다. 수량산출 키(OPENAI_QUANTITY_API_KEY)와도 일부러 나눈다.
프롬프트와 본문은 저장하지 않고(store=False) 토큰 수만 사용량 표(GeminiUsageLog)에 남긴다.
"""
import os
import sys
import time

import openai

from . import gemini_usage

POST_BODY_MODEL = os.environ.get("OPENAI_POST_BODY_MODEL", "").strip() or "gpt-6-luna"
REQUEST_TIMEOUT_SEC = 180
MAX_RETRIES = 2
# 테스트 명령에서는 실제 GPT를 부르지 않는다(맥북 .env에 키가 들어갈 수 있다).
ENABLED = not (len(sys.argv) > 1 and sys.argv[1] == "test")


def _api_key():
    return os.environ.get("OPENAI_BLOG_API_KEY", "").strip()


def is_configured():
    return ENABLED and bool(_api_key())


def generate_text(prompt):
    """본문 프롬프트를 보내 JSON 문자열을 돌려준다. 실패하면 오류를 그대로 올린다."""
    started = time.perf_counter()
    context = gemini_usage._infer_call_context(skip_modules=(__name__,))
    common = dict(
        feature=context["feature"], model=POST_BODY_MODEL[:160], tool_tokens=0,
        input_characters=len(prompt), image_inputs=0, callsite=context["callsite"],
        batch_index=context["batch_index"], batch_total=context["batch_total"], metadata={},
    )

    def elapsed_ms():
        return max(0, int((time.perf_counter() - started) * 1000))

    client = openai.OpenAI(api_key=_api_key(), timeout=REQUEST_TIMEOUT_SEC, max_retries=MAX_RETRIES)
    try:
        response = client.responses.create(
            model=POST_BODY_MODEL,
            input=prompt,
            # 본문 프롬프트는 JSON 하나만 돌려달라고 한다. 형식 모드로 깨진 JSON을 막는다.
            text={"format": {"type": "json_object"}},
            store=False,
        )
    except Exception as error:
        gemini_usage._save_usage_log(
            **common, prompt_tokens=0, output_tokens=0, total_tokens=0, cached_tokens=0, thoughts_tokens=0,
            duration_ms=elapsed_ms(), is_success=False,
            error_type=type(error).__name__[:120], error_message=str(error)[:1000],
        )
        raise

    usage = getattr(response, "usage", None)
    input_tokens = getattr(usage, "input_tokens", 0) or 0
    output_tokens = getattr(usage, "output_tokens", 0) or 0
    cached = getattr(getattr(usage, "input_tokens_details", None), "cached_tokens", 0) or 0
    reasoning = getattr(getattr(usage, "output_tokens_details", None), "reasoning_tokens", 0) or 0
    gemini_usage._save_usage_log(
        **common, prompt_tokens=input_tokens, output_tokens=output_tokens,
        total_tokens=getattr(usage, "total_tokens", 0) or input_tokens + output_tokens,
        cached_tokens=cached, thoughts_tokens=reasoning, duration_ms=elapsed_ms(), is_success=True,
        error_type="", error_message="",
    )
    return str(response.output_text or "").strip()
