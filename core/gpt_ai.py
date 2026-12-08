"""블로그 AI 기능(글·웹 검색·사진)을 GPT(OpenAI)로 부른다.

2026-12-08 사용자 요청으로 Gemini를 모두 걷어내고 이 모듈로 모았다.
- 글: Responses API, 기본 gpt-6-luna. 이 모델은 temperature를 받지 않는다.
- 웹 검색: 같은 모델에 web_search 도구를 준다. 검색 1번에 $0.01이 붙고(Gemini 검색은 하루
  1,500번까지 무료였다), 그대로 두면 한 답에 검색·페이지 열기를 4번까지 해서 횟수를 묶는다.
- 사진: gpt-image-2.6-flare 중간 화질, 16:9(1536x864), JPEG. 운영 시험(2026-12-08)에서
  Gemini(1K) 한 장 약 126원, GPT 중간 화질 약 54원이었고, Gemini는 "글자 넣지 말 것"을 어기고
  간판·로고를 그렸다. JPEG는 같은 사진 PNG의 약 1/20 크기다.

키는 OPENAI_BLOG_API_KEY만 쓴다(post_body_ai.py 설명 참고). 프롬프트와 답은 저장하지 않고
(store=False) 토큰 수만 사용량 표(GeminiUsageLog)에 남긴다. 모델과 화질은 OPENAI_BLOG_* 이름으로
바꿀 수 있다. 서버 .env에 예전부터 있는 OPENAI_IMAGE_QUALITY=high는 일부러 읽지 않는다.
"""
import base64
import os
import re
import sys
import time
from dataclasses import dataclass, field

import openai

from . import gemini_usage


def _env(name, default):
    return os.environ.get(name, "").strip() or default


TEXT_MODEL = _env("OPENAI_BLOG_TEXT_MODEL", "gpt-6-luna")
SEARCH_MODEL = _env("OPENAI_BLOG_SEARCH_MODEL", TEXT_MODEL)
IMAGE_MODEL = _env("OPENAI_BLOG_IMAGE_MODEL", "gpt-image-2.6-flare")
# AI 면접(core/job_views.py) 답변 받아쓰기
TRANSCRIBE_MODEL = _env("OPENAI_BLOG_TRANSCRIBE_MODEL", "gpt-4o-mini-transcribe")
# 글 제목끼리 뜻이 얼마나 가까운지 잴 때 쓴다(이미 쓴 글과 겹치는 주제 거르기).
EMBED_MODEL = _env("OPENAI_BLOG_EMBED_MODEL", "text-embedding-3-small")
EMBED_DIMENSIONS = 512
EMBED_BATCH = 1000
IMAGE_QUALITY = _env("OPENAI_BLOG_IMAGE_QUALITY", "medium")
IMAGE_SIZE = _env("OPENAI_BLOG_IMAGE_SIZE", "1536x864")
IMAGE_FORMAT = "jpeg"
IMAGE_EXTENSION = ".jpg"
IMAGE_COMPRESSION = 85

REQUEST_TIMEOUT_SEC = 180
MAX_RETRIES = 2
# 테스트 명령에서는 실제 GPT를 부르지 않는다(맥북 .env에 키가 들어갈 수 있다).
ENABLED = not (len(sys.argv) > 1 and sys.argv[1] == "test")


class NotConfigured(RuntimeError):
    """OPENAI_BLOG_API_KEY가 없거나 테스트 중이라 GPT를 부를 수 없다."""


@dataclass
class SearchResult:
    text: str
    # [{"title", "url"}] 답에 인용된 출처(없으면 검색 결과 목록) — 순서대로, 중복 없이
    sources: list = field(default_factory=list)
    # [{"start", "end", "title", "url"}] 답 글자 위치별 인용
    citations: list = field(default_factory=list)
    search_calls: int = 0


def _api_key():
    return os.environ.get("OPENAI_BLOG_API_KEY", "").strip()


def is_configured():
    return ENABLED and bool(_api_key())


def _client(timeout=None):
    if not is_configured():
        raise NotConfigured("OPENAI_BLOG_API_KEY가 없어 GPT를 부를 수 없습니다.")
    return openai.OpenAI(
        api_key=_api_key(),
        timeout=timeout or REQUEST_TIMEOUT_SEC,
        max_retries=MAX_RETRIES,
    )


def _detail(usage, group, name):
    return getattr(getattr(usage, group, None), name, 0) or 0


def _call(model, prompt, send, read_usage, metadata=None):
    """send(client)를 부르고 성공·실패를 사용량 표에 남긴다."""
    started = time.perf_counter()
    context = gemini_usage._infer_call_context(skip_modules=(__name__,))
    common = dict(
        feature=context["feature"], model=str(model)[:160], tool_tokens=0,
        input_characters=len(prompt or ""), image_inputs=0, callsite=context["callsite"],
        batch_index=context["batch_index"], batch_total=context["batch_total"],
    )

    def elapsed_ms():
        return max(0, int((time.perf_counter() - started) * 1000))

    try:
        response = send()
    except Exception as error:
        gemini_usage._save_usage_log(
            **common, prompt_tokens=0, output_tokens=0, total_tokens=0, cached_tokens=0,
            thoughts_tokens=0, duration_ms=elapsed_ms(), is_success=False, metadata=dict(metadata or {}),
            error_type=type(error).__name__[:120], error_message=str(error)[:1000],
        )
        raise

    values, extra = read_usage(response)
    gemini_usage._save_usage_log(
        **common, **values, duration_ms=elapsed_ms(), is_success=True,
        error_type="", error_message="", metadata={**(metadata or {}), **extra},
    )
    return response


def _text_usage(response):
    usage = getattr(response, "usage", None)
    prompt_tokens = getattr(usage, "input_tokens", 0) or 0
    output_tokens = getattr(usage, "output_tokens", 0) or 0
    calls = sum(1 for item in getattr(response, "output", None) or [] if getattr(item, "type", "") == "web_search_call")
    values = dict(
        prompt_tokens=prompt_tokens,
        output_tokens=output_tokens,
        total_tokens=getattr(usage, "total_tokens", 0) or prompt_tokens + output_tokens,
        cached_tokens=_detail(usage, "input_tokens_details", "cached_tokens"),
        thoughts_tokens=_detail(usage, "output_tokens_details", "reasoning_tokens"),
    )
    return values, ({"web_search_calls": calls} if calls else {})


def generate_text(prompt, *, json_mode=False, model=None, timeout=None, max_output_tokens=None):
    """프롬프트를 보내 답 글을 돌려준다. json_mode면 JSON 객체 하나만 받는다."""
    prompt = str(prompt or "")
    model = model or TEXT_MODEL
    if json_mode and "json" not in prompt.lower():
        # JSON 형식 모드는 입력에 'JSON'이라는 말이 있어야 한다.
        prompt += "\n\nJSON 객체 하나로만 답해라."
    kwargs = dict(model=model, input=prompt, store=False)
    if json_mode:
        kwargs["text"] = {"format": {"type": "json_object"}}
    if max_output_tokens:
        kwargs["max_output_tokens"] = max_output_tokens

    client = _client(timeout)
    response = _call(model, prompt, lambda: client.responses.create(**kwargs), _text_usage)
    return str(getattr(response, "output_text", "") or "").strip()


def _embed_usage(response):
    usage = getattr(response, "usage", None)
    prompt_tokens = getattr(usage, "prompt_tokens", 0) or 0
    values = dict(
        prompt_tokens=prompt_tokens,
        output_tokens=0,
        total_tokens=getattr(usage, "total_tokens", 0) or prompt_tokens,
        cached_tokens=0,
        thoughts_tokens=0,
    )
    return values, {"inputs": len(getattr(response, "data", None) or [])}


def embed(texts, *, model=None, timeout=None):
    """글마다 뜻을 나타내는 숫자 목록(임베딩)을 순서대로 돌려준다."""
    model = model or EMBED_MODEL
    texts = [str(text or " ") for text in texts]
    client = _client(timeout)
    vectors = []
    for start in range(0, len(texts), EMBED_BATCH):
        batch = texts[start:start + EMBED_BATCH]
        response = _call(
            model,
            "\n".join(batch),
            lambda: client.embeddings.create(model=model, input=batch, dimensions=EMBED_DIMENSIONS),
            _embed_usage,
        )
        vectors.extend(item.embedding for item in sorted(response.data, key=lambda item: item.index))
    return vectors


def generate_structured(messages, *, schema, name, model=None, timeout=None, max_output_tokens=None):
    """messages(역할별 입력)를 보내 schema에 맞는 JSON 글을 돌려준다(AI 면접 결과표)."""
    model = model or TEXT_MODEL
    kwargs = dict(
        model=model, input=messages, store=False,
        text={"format": {"type": "json_schema", "name": name, "schema": schema, "strict": True}},
    )
    if max_output_tokens:
        kwargs["max_output_tokens"] = max_output_tokens
    prompt = "\n".join(str(item.get("content", "")) for item in messages)

    client = _client(timeout)
    response = _call(model, prompt, lambda: client.responses.create(**kwargs), _text_usage)
    return str(getattr(response, "output_text", "") or "").strip()


def _transcribe_usage(response):
    usage = getattr(response, "usage", None)
    prompt_tokens = getattr(usage, "input_tokens", 0) or 0
    output_tokens = getattr(usage, "output_tokens", 0) or 0
    values = dict(
        prompt_tokens=prompt_tokens,
        output_tokens=output_tokens,
        total_tokens=getattr(usage, "total_tokens", 0) or prompt_tokens + output_tokens,
        cached_tokens=0,
        thoughts_tokens=0,
    )
    seconds = getattr(usage, "seconds", None)
    return values, ({"audio_seconds": seconds} if seconds else {})


def transcribe(file, *, prompt="", language="ko", model=None, timeout=None):
    """음성 파일(이름, 바이트, 형식)을 글로 옮긴다(AI 면접 답변 받아쓰기)."""
    model = model or TRANSCRIBE_MODEL
    client = _client(timeout)
    response = _call(
        model, prompt,
        lambda: client.audio.transcriptions.create(
            model=model, file=file, language=language, response_format="json", prompt=prompt,
        ),
        _transcribe_usage,
    )
    return str(getattr(response, "text", "") or "").strip()


def _add_source(sources, seen, title, url):
    url = str(url or "").strip()
    if url and url not in seen:
        seen.add(url)
        sources.append({"title": str(title or "").strip(), "url": url})


def read_search_response(response):
    """Responses API 답에서 글·인용·출처·검색 횟수를 뽑는다."""
    citations = []
    cited, cited_seen = [], set()
    listed, listed_seen = [], set()
    calls = 0
    for item in getattr(response, "output", None) or []:
        kind = getattr(item, "type", "")
        if kind == "web_search_call":
            calls += 1
            for source in getattr(getattr(item, "action", None), "sources", None) or []:
                _add_source(listed, listed_seen, getattr(source, "title", ""), getattr(source, "url", ""))
        elif kind == "message":
            for part in getattr(item, "content", None) or []:
                for note in getattr(part, "annotations", None) or []:
                    if getattr(note, "type", "") != "url_citation":
                        continue
                    title, url = getattr(note, "title", ""), getattr(note, "url", "")
                    citations.append({
                        "start": getattr(note, "start_index", 0) or 0,
                        "end": getattr(note, "end_index", 0) or 0,
                        "title": str(title or ""),
                        "url": str(url or ""),
                    })
                    _add_source(cited, cited_seen, title, url)
    text = str(getattr(response, "output_text", "") or "").strip()
    sources = cited if cited else (listed if calls else [])
    return SearchResult(text=text, sources=sources, citations=citations, search_calls=calls)


def search(prompt, *, model=None, timeout=None, max_searches=1):
    """웹 검색을 붙여 묻는다. 검색을 안 했으면 sources가 빈다(지어낸 답을 거르는 데 쓴다)."""
    prompt = str(prompt or "")
    model = model or SEARCH_MODEL
    kwargs = dict(
        model=model, input=prompt, store=False,
        tools=[{"type": "web_search"}],
        max_tool_calls=max(1, int(max_searches)),
        include=["web_search_call.action.sources"],
    )
    client = _client(timeout)
    response = _call(model, prompt, lambda: client.responses.create(**kwargs), _text_usage)
    return read_search_response(response)


_CITATION_RE = re.compile(r"\s*\(\[[^\]]*\]\([^)]*\)\)")
_LINK_RE = re.compile(r"\[([^\]]*)\]\((https?://[^)]*)\)")


def strip_citations(text):
    """답 끝에 붙는 '([도메인](주소))' 인용 표시를 지우고, 남은 링크는 글자만 남긴다."""
    text = _CITATION_RE.sub("", str(text or ""))
    return _LINK_RE.sub(r"\1", text).strip()


def _image_usage(response):
    usage = getattr(response, "usage", None)
    prompt_tokens = getattr(usage, "input_tokens", 0) or 0
    output_tokens = getattr(usage, "output_tokens", 0) or 0
    values = dict(
        prompt_tokens=prompt_tokens,
        output_tokens=output_tokens,
        total_tokens=getattr(usage, "total_tokens", 0) or prompt_tokens + output_tokens,
        cached_tokens=0,
        thoughts_tokens=0,
    )
    return values, {}


def generate_image(prompt, *, size=None, quality=None, timeout=None):
    """사진 한 장을 만들어 JPEG 바이트로 돌려준다. 못 만들면 None."""
    prompt = str(prompt or "").strip()
    if not prompt:
        return None
    size = size or IMAGE_SIZE
    quality = quality or IMAGE_QUALITY
    client = _client(timeout)
    response = _call(
        IMAGE_MODEL,
        prompt,
        lambda: client.images.generate(
            model=IMAGE_MODEL, prompt=prompt, size=size, quality=quality, n=1,
            output_format=IMAGE_FORMAT, output_compression=IMAGE_COMPRESSION,
        ),
        _image_usage,
        metadata={"size": size, "quality": quality},
    )
    data = getattr(response, "data", None) or []
    encoded = getattr(data[0], "b64_json", "") if data else ""
    return base64.b64decode(encoded) if encoded else None
