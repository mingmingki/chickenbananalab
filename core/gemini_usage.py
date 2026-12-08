"""AI 사용량 기록(GeminiUsageLog). 이름은 Gemini를 쓰던 때 그대로다.

2026-12-08부터 블로그 AI는 모두 GPT로 부르고(core/gpt_ai.py), 수량산출도 GPT다
(core/quantity_ai.py), AI 면접도 GPT다(core/job_views.py). 모두 여기 _save_usage_log로 토큰 수만 남긴다. 프롬프트, 답,
도면, 키는 저장하지 않는다. 예전에는 Gemini 클라이언트를 감싸 호출을 기록했다.
"""

from __future__ import annotations

import inspect


_db_warning_printed = False


FEATURE_LABELS = {
    "quantity_structural": "AI 수량산출 · 구조 부재",
    "quantity_architectural": "AI 수량산출 · 건축도면",
    "quantity_elevation": "AI 수량산출 · 입면/단면",
    "ai_post_body": "AI 글 · 본문 생성",
    "ai_recent_issue": "AI 글 · 최근 이슈 검색",
    "ai_headline": "AI 글 · 제목/썸네일 문구",
    "ai_factcheck": "AI 글 · 팩트체크",
    "ai_translation": "AI 글 · 번역/다국어",
    "ai_topic_planning": "AI 글 · 주제 기획",
    "ai_keyword_recommendation": "AI 글 · 키워드 추천",
    "ai_fallback_topics": "AI 기본글감 생성",
    "ai_image": "AI 이미지 생성",
    "naver_keyword_search": "오늘의 키워드 · 웹 검색",
    "ai_job_transcribe": "AI 면접 · 음성 받아쓰기",
    "ai_job_interview": "AI 면접 · 결과표 분석",
    "other": "기타 AI 호출",
}


# More-specific functions must be checked before generic wrapper functions.
_FEATURE_STACK_RULES = (
    ("_extract_structural_members_one_batch", "quantity_structural"),
    ("extract_elevation_section_data", "quantity_elevation"),
    ("analyze_with_ai", "quantity_architectural"),
    ("generate_ai_fallback_topics", "ai_fallback_topics"),
    ("generate_image_bytes", "ai_image"),
    ("_cbl_generate_title_thumbnail_pair", "ai_headline"),
    ("_cbl_review_generated_post", "ai_factcheck"),
    ("_cbl_force_grounded_factcheck", "ai_factcheck"),
    ("_cbl_strict_grounded_generate", "ai_factcheck"),
    ("build_recent_issue_context", "ai_recent_issue"),
    ("generate_english_ai_post", "ai_translation"),
    ("generate_post_topics", "ai_topic_planning"),
    ("recommend_today_keywords", "ai_keyword_recommendation"),
    # Today's keyword search (core/trending_topics.py) runs in a worker thread,
    # so its own function is the only name on the stack.
    ("_fetch_group", "naver_keyword_search"),
    ("api_transcribe_answer", "ai_job_transcribe"),
    ("api_analyze_interview", "ai_job_interview"),
    ("review_post_value", "ai_factcheck"),
    ("generate_ai_post", "ai_post_body"),
)


def _safe_int(value):
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _infer_call_context(skip_modules=()):
    names = []
    callsite = ""
    batch_index = None
    batch_total = None
    drawing_type = ""

    frame = inspect.currentframe()
    try:
        frame = frame.f_back if frame else None
        for _ in range(24):
            if frame is None:
                break
            module_name = str(frame.f_globals.get("__name__", ""))
            function_name = str(frame.f_code.co_name or "")
            if module_name != __name__ and module_name not in skip_modules:
                names.append(function_name)
                if not callsite:
                    callsite = f"{module_name}.{function_name}"[:240]

                local_values = frame.f_locals
                if batch_index is None and "batch_idx" in local_values:
                    batch_index = _safe_int(local_values.get("batch_idx")) or None
                if batch_total is None and "total_batches" in local_values:
                    batch_total = _safe_int(local_values.get("total_batches")) or None
                if not drawing_type and "drawing_type" in local_values:
                    drawing_type = str(local_values.get("drawing_type") or "")[:80]
            frame = frame.f_back
    finally:
        del frame

    feature = "other"
    for function_name, feature_name in _FEATURE_STACK_RULES:
        if function_name in names:
            feature = feature_name
            break

    return {
        "feature": feature,
        "callsite": callsite,
        "batch_index": batch_index,
        "batch_total": batch_total,
        "drawing_type": drawing_type,
    }


def _save_usage_log(**values):
    global _db_warning_printed
    try:
        from django.apps import apps

        model = apps.get_model("core", "GeminiUsageLog")
        if model is None:
            return
        model.objects.create(**values)
    except Exception as error:
        # Usage logging must never break a user-facing AI request. This is
        # expected before migration 0030 has been applied.
        if not _db_warning_printed:
            _db_warning_printed = True
            print(
                "[GEMINI_USAGE_LOG_SKIPPED]",
                f"{type(error).__name__}: {str(error)[:240]}",
            )
