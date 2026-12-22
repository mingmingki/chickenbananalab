import json
import logging
import time as time_module
import traceback
from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.ai_writer import (
    generate_ai_post,
    make_generated_image_file,
    save_inline_image,
    replace_image_placeholders,
)
from core.auto_post_quality import (
    COMMENTARY_QUALITY_RULES,
    POST_QUALITY_RULES,
    ensure_auto_post_quality,
    is_evergreen,
    is_manual,
    opinion_direction,
    owner_request,
    topic_angle,
)
from core import auto_writer_runs, check_reminders, post_pipeline, post_rules, post_voice, topic_overlap, trending_topics
from core.post_sources import add_source_section, sources_from_context
from core.auto_queue_times import today_done_queryset
from core.models import (
    Post,
    ExperienceVault,
    AIAutoWriterSetting,
    AIAutoKeywordQueue,
)
from core.naver_news import recommend_keywords_from_news
from core.keyword_dedupe import unpack_recommendation, is_duplicate_candidate, build_news_context
from core.growth_loop import FOLLOW_UP_PREFIX as GROWTH_FOLLOW_UP_PREFIX
from core.cbl_category_policy import (
    CBL_PUBLIC_CATEGORY_CHOICES,
    cbl_auto_category_prompt_guide,
    cbl_ai_category_guide,
    cbl_resolve_auto_post_category,
)


logger = logging.getLogger(__name__)


# CBL_AUTO_WRITER_CATEGORY_STYLE_START
def cbl_auto_writing_style_by_category(category):
    """
    시간별 자동글은 전부 자연설명형으로 고정한다.
    """
    return "natural"
# CBL_AUTO_WRITER_CATEGORY_STYLE_END


def get_post_field_names():
    return [field.name for field in Post._meta.fields]


def get_queue_field_names():
    return [field.name for field in AIAutoKeywordQueue._meta.fields]


def get_setting_field_names():
    return [field.name for field in AIAutoWriterSetting._meta.fields]


def safe_int(value, default=0, min_value=None, max_value=None):
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default

    if min_value is not None:
        number = max(min_value, number)

    if max_value is not None:
        number = min(max_value, number)

    return number


def normalize_html_spaces(value):
    """
    에디터에서 생기는 &nbsp; / 특수 공백을 일반 공백으로 정리합니다.
    """
    if not isinstance(value, str):
        return value

    targets = [
        "&nbsp;",
        "&amp;nbsp;",
        "&#160;",
        "&amp;#160;",
        "\xa0",
    ]

    for target in targets:
        value = value.replace(target, " ")

    return value


def set_post_optional_seo_fields(post, ai_data):
    """
    Post 모델에 summary, meta_description, thumbnail_prompt 필드가 있을 때만 저장합니다.
    """
    post_field_names = get_post_field_names()
    update_fields = []

    if "summary" in post_field_names:
        post.summary = ai_data.get("summary", "")
        update_fields.append("summary")

    if "meta_description" in post_field_names:
        post.meta_description = ai_data.get("meta_description", "")
        update_fields.append("meta_description")

    if "thumbnail_prompt" in post_field_names:
        post.thumbnail_prompt = ai_data.get("thumbnail_prompt", "")
        update_fields.append("thumbnail_prompt")

    if update_fields:
        if "updated_at" in post_field_names:
            update_fields.append("updated_at")

        post.save(update_fields=update_fields)


def get_today_done_count(now=None):
    """
    오늘 자동 생성 완료된 키워드 수를 계산합니다.
    """
    return today_done_queryset(now).count()


def get_next_day_time(hour=0, minute=10):
    """
    다음 날 지정 시간으로 next_run_at을 잡습니다.
    """
    current_tz = timezone.get_current_timezone()
    tomorrow = timezone.localdate() + timedelta(days=1)
    naive_datetime = datetime.combine(tomorrow, time(hour=hour, minute=minute))

    return timezone.make_aware(naive_datetime, current_tz)


def build_experience_vault_text():
    """
    경험창고가 활성화되어 있으면 자동글 생성 프롬프트에 반영합니다.
    """
    try:
        vault = ExperienceVault.objects.filter(pk=1, is_active=True).first()

        if vault and vault.content.strip():
            return vault.content.strip()[-12000:]

    except Exception:
        return ""

    return ""


# 글 품질 기준은 수동 AI 글 생성과 함께 쓰므로 core/auto_post_quality.py에 둔다.
AUTO_POST_QUALITY_RULES = POST_QUALITY_RULES


def build_auto_extra_prompt(queue_item):
    """
    대기열 키워드와 추천 원문 정보를 자동글 생성 및
    생성 후 팩트체크 프롬프트에 함께 전달합니다.
    """
    reason = (getattr(queue_item, "reason", "") or "").strip()
    news_context = (getattr(queue_item, "news_context", "") or "").strip()
    experience_vault_text = build_experience_vault_text()

    source_context = "\n".join(
        value
        for value in (reason, news_context)
        if value
    ).strip()

    if not source_context:
        source_context = "관련 뉴스 요약 없음"

    try:
        context_data = json.loads(news_context or "{}")
    except (TypeError, ValueError):
        context_data = {}
    search_keyword = str((context_data or {}).get("search_keyword") or "").strip() if isinstance(context_data, dict) else ""
    # 뉴스 이슈가 아니라 꾸준히 검색되는 실무 질문이나 운영자가 직접 정한 주제
    evergreen = is_evergreen(reason)
    # 중요한 기사에 기술 의견을 더하는 해설 글(오늘자 추천의 이슈 주제)
    direction = opinion_direction(reason)
    quality_rules = COMMENTARY_QUALITY_RULES if direction else AUTO_POST_QUALITY_RULES
    if direction:
        focus_line = "- 기사 요약에서 끝내지 말고, 기술적 해석과 의견을 중심에 두고 마지막에 실무자가 지금 확인할 일을 정리"
    else:
        focus_line = "- 기사 요약에서 끝내지 말고, 이 소식이 건설·BIM·IT 실무자에게 무엇을 바꾸는지와 지금 확인할 일을 중심으로 작성"

    if direction:
        direction_lines = (
            "- 이 글은 중요한 기사에 기술자 관점의 의견을 더하는 해설 글로 작성\n"
            f"- 글에서 짚을 기술 의견: {direction}\n"
            "- 기사 사실(누가·언제·무엇을, 수치)은 출처를 밝혀 짧게 정리하고, 분량의 절반 이상을 위 기술 의견의 해석과 근거에 쓸 것\n"
            "- 의견은 근거를 붙여 '~로 본다', '~가 관건이다'처럼 의견임이 드러나게 쓰고, 운영자 개인 경험처럼 쓰지 말 것"
        )
    elif evergreen:
        if is_manual(reason):
            guide_line = "- 운영자가 직접 정한 주제다. 뉴스 해설이 아니라 이 주제를 찾는 실무자의 질문에 바로 답하는 실무 가이드로 작성\n"
        else:
            guide_line = "- 뉴스 해설이 아니라, 이 주제를 검색한 실무자의 질문에 바로 답하는 실무 가이드로 작성\n"
        direction_lines = (
            guide_line
            + "- 프로그램 버전·법령·기준처럼 바뀌는 내용은 확인된 최신 정보만 쓰고, 확인되지 않으면 확인 방법을 안내"
        )
        if topic_angle(reason):
            direction_lines += f"\n- 글의 초점: {topic_angle(reason)}"
    else:
        direction_lines = (
            "- 위 키워드와 관련 뉴스 흐름을 중심으로 작성\n"
            "- 단순 일반론이 아니라 오늘 이슈에서 출발한 글처럼 작성"
        )

    search_block = ""
    if search_keyword:
        search_block = f"""
사람들이 이 주제를 찾을 때 검색창에 치는 말:
{search_keyword}
- 이 검색어로 들어온 사람이 처음 세 문단 안에 원하는 답의 핵심을 얻게 쓸 것
- 제목과 첫 문단에 이 검색어를 자연스럽게 넣되, 같은 말을 억지로 반복하지 말 것
"""

    fallback_source_json = json.dumps({
        "source_title": queue_item.keyword,
        "keyword": queue_item.keyword,
        "reason": reason,
    }, ensure_ascii=False)

    extra_prompt = f"""
이 글은 ABCHICKEND의 시간별 AI 자동글 생성 시스템에서 작성하는 글입니다.

이번 글의 핵심 키워드:
{queue_item.keyword}

관련 뉴스 / 추천 이유:
{source_context}
{search_block}
아래 내부 메타데이터는 팩트체크 전용이며 본문에 절대 출력하지 마세요.
[CBL_FACTCHECK_SOURCE_CONTEXT]
{news_context or fallback_source_json}
[/CBL_FACTCHECK_SOURCE_CONTEXT]

작성 방향:
{direction_lines}
- 기사 제목을 그대로 베끼지 말고, 블로그 운영자가 해석해 정리한 글처럼 작성
- 확인되지 않은 사실은 단정하지 말고 "보도에 따르면", "업계에서는", "~로 보입니다"처럼 조심스럽게 표현
- 첫 문단은 너무 뻔한 "최근 ~가 주목받고 있습니다"로 시작하지 말 것
{focus_line}
- 검색자가 바로 이해할 수 있도록 핵심 요약, 체크포인트, 주의사항을 자연스럽게 포함
- 같은 표현과 문장 구조를 반복하지 말 것
- 본문에는 h2, h3, p, ul, li 태그를 적절히 사용
- 본문 최상단에 h1 태그는 절대 사용하지 말 것

카테고리를 반환하는 경우 아래 canonical 저장값 중 하나만 사용하세요.
표시명이나 legacy 값인 "테크", "tech", "기술 일반"은 반환하지 마세요.
{cbl_auto_category_prompt_guide()}

{quality_rules}
""".strip()

    request_text = owner_request(news_context)
    if request_text:
        extra_prompt += f"""

아래는 운영자가 이번 글에 덧붙인 요청입니다. 위 작성 방향과 품질 규칙, 사실 확인 기준을 지키는 범위에서 반영하세요.
[운영자 추가 요청]
{request_text}
[/운영자 추가 요청]
"""

    if experience_vault_text:
        extra_prompt += f"""

아래는 블로그 운영자가 직접 적어둔 경험창고 내용입니다.
이번 글과 관련 있는 부분만 자연스럽게 참고하세요.
관련 없는 내용은 억지로 넣지 마세요.
1인칭 경험은 여기에 실제로 적힌 것만 쓰고, 없는 경험은 지어내지 마세요.

[경험창고]
{experience_vault_text}
"""

    return extra_prompt

def build_researched_prompt(queue_item, found, writing_guide, planned_title, category, image_count):
    """조사 메모로 쓰는 본문 지시문(core/post_pipeline.py)."""
    reason = getattr(queue_item, "reason", "") or ""
    guide = cbl_ai_category_guide(category)
    return post_pipeline.writing_prompt(
        queue_item.keyword,
        planned_title,
        found,
        writing_guide,
        search_keyword=queue_search_keyword(queue_item),
        category_label=guide.get("label", ""),
        category_focus=guide.get("writing_focus", ""),
        angle=topic_angle(reason),
        commentary=bool(opinion_direction(reason)),
        owner_request=owner_request(getattr(queue_item, "news_context", "") or ""),
        experience=build_experience_vault_text(),
        image_count=image_count,
    )


def queue_search_keyword(queue_item):
    """대기열 항목이 겨냥한 검색어(news_context의 search_keyword). 없으면 빈 문자열."""
    try:
        data = json.loads(getattr(queue_item, "news_context", "") or "{}")
    except (TypeError, ValueError):
        return ""
    return str((data or {}).get("search_keyword") or "").strip() if isinstance(data, dict) else ""


def save_ai_data_to_post(ai_data, queue_item, setting):
    """
    generate_ai_post() 결과를 Post 모델로 저장합니다.
    대표 썸네일 / 본문 이미지 / 태그 / 공개 여부 설정을 반영합니다.
    """
    make_thumbnail = bool(getattr(setting, "make_thumbnail", False))
    include_tags = bool(getattr(setting, "include_tags", True))

    content = ai_data.get("content", "")
    inline_image_blocks = []

    # 본문 이미지 저장
    for image_index, image_data in enumerate(ai_data.get("content_images", []), start=1):
        image_prompt = (image_data.get("prompt") or "").strip()
        caption = (image_data.get("caption") or "").strip()

        if not image_prompt:
            continue

        try:
            image_url = save_inline_image(
                prompt=image_prompt,
                prefix=f"auto-{queue_item.category}-{queue_item.id}-{image_index}",
            )
        except Exception:
            image_url = ""

        if image_url:
            inline_image_blocks.append({
                "url": image_url,
                "caption": caption,
            })

    content = replace_image_placeholders(content, inline_image_blocks)
    content = normalize_html_spaces(content)

    raw_category = ai_data.get("category") or queue_item.category
    canonical_category, category_diagnostics = cbl_resolve_auto_post_category(
        raw_category,
        title=ai_data.get("title", queue_item.keyword),
        summary=ai_data.get("summary", ""),
        content=content,
    )
    logger.info(
        "auto_post_category_resolved raw_category=%r normalized_before=%r "
        "canonical_category=%r legacy_mapping_used=%s fallback_reason=%s",
        raw_category,
        category_diagnostics.get("normalized_before"),
        canonical_category,
        category_diagnostics.get("legacy_mapping_used"),
        category_diagnostics.get("fallback_reason") or "",
    )
    if canonical_category is None:
        logger.error(
            "auto_post_category_rejected raw_category=%r normalized_before=%r "
            "fallback_reason=%s",
            raw_category,
            category_diagnostics.get("normalized_before"),
            category_diagnostics.get("fallback_reason"),
        )
        raise ValueError("자동글 카테고리를 현재 허용 목록으로 안전하게 분류하지 못했습니다.")

    post = Post.objects.create(
        category=canonical_category,
        title=ai_data.get("title", queue_item.keyword),
        thumbnail_text=ai_data.get("thumbnail_text", ""),
        content=content,
        tags=ai_data.get("tags", "") if include_tags else "",
        target_keyword=queue_search_keyword(queue_item)[:100],
        # 먼저 비공개 초안으로 만든다. 바로 공개는 write_item이 가치 검토 결과를 적은 뒤에 한다.
        is_published=False,
    )

    set_post_optional_seo_fields(post, ai_data)

    # 대표 썸네일 이미지 자동 생성
    thumbnail_prompt = (ai_data.get("thumbnail_prompt") or "").strip()

    if make_thumbnail and thumbnail_prompt:
        try:
            thumbnail_filename, thumbnail_file = make_generated_image_file(
                prompt=thumbnail_prompt,
                prefix=f"auto-thumbnail-{post.pk}",
            )

            if thumbnail_filename and thumbnail_file:
                post.thumbnail.save(
                    thumbnail_filename,
                    thumbnail_file,
                    save=True,
                )
        except Exception:
            # 썸네일 생성 실패해도 글 생성 자체는 성공 처리
            pass

    return post



# CBL_AUTO_NAVER_QUEUE_V25_START
AUTO_NAVER_CATEGORY_ORDER = CBL_PUBLIC_CATEGORY_CHOICES

AUTO_NAVER_SETTING_FIELDS = {
    "construction_work": "use_architecture",
    "construction_tech": "use_construction_tech",
    "construction_real": "use_realestate",
    "bim": "use_bim",
    "dynamo_automation": "use_dynamo_automation",
    "four_d_five_d": "use_four_d_five_d",
    "tech_ai_development": "use_tech_ai_development",
    "tech_data_security": "use_tech_data_security",
    "tech_server_software": "use_tech_server_software",
    "program": "use_program",
    "tool_recommend": "use_tool_recommend",
}


def get_enabled_auto_news_categories(setting):
    enabled = []

    for category, label in AUTO_NAVER_CATEGORY_ORDER:
        field_name = AUTO_NAVER_SETTING_FIELDS[category]

        if bool(getattr(setting, field_name, False)):
            enabled.append((category, label))

    return enabled


def _normalize_auto_keyword(value):
    return "".join(str(value or "").lower().split())


# 카테고리별 대기열 가중치. 하루에 쓰는 글 수가 카테고리 수(11개)와 비슷해서, 대기열 앞쪽을
# 실무자가 꾸준히 검색하고 광고 단가가 높은 분야(건설 실무·BIM, 공사비·재건축, 서버·보안)에 더 준다.
# 추가 자리(bonus)는 설정의 카테고리별 주제 수에 더하고, 5개를 넘지 않는다.
AUTO_CATEGORY_WEIGHTS = {
    "construction_work": (2.0, 2),
    "bim": (2.0, 2),
    "construction_real": (1.5, 1),
    "tech_server_software": (1.5, 1),
    "tech_data_security": (1.5, 1),
    "program": (1.5, 1),
    "tech_ai_development": (1.0, 0),
    "construction_tech": (1.0, 0),
    "dynamo_automation": (1.0, 0),
    "tool_recommend": (1.0, 0),
    "four_d_five_d": (0.8, 0),
}


def category_quota(category, keyword_count):
    return min(5, keyword_count + AUTO_CATEGORY_WEIGHTS.get(category, (1.0, 0))[1])


def queue_order(recommended_by_category, keyword_count):
    """[(카테고리, 주제)]를 대기열 순서로. 가중치가 큰 분야가 더 자주, 더 앞에 온다.

    n번째 주제의 자리 = (n + 1) / 가중치. 건설 실무는 0.5, 1.0, 1.5 … 4D·5D는 1.25, 2.5 … 에 놓인다.
    """
    slots = []
    for position, (category, items) in enumerate(recommended_by_category.items()):
        weight = AUTO_CATEGORY_WEIGHTS.get(category, (1.0, 0))[0]
        for index, item in enumerate(items[:category_quota(category, keyword_count)]):
            slots.append(((index + 1) / weight, -weight, position, category, item))
    slots.sort(key=lambda slot: slot[:3])
    return [(category, item) for _place, _weight, _position, category, item in slots]


def refill_auto_queue_from_today_news(setting, replace_waiting=False):
    """오늘자 추천 주제(뉴스 이슈·검색 수요)로 대기열을 채웁니다. 기본 글감은 쓰지 않습니다.

    기존 대기열·모든 글 제목과 카테고리 전체를 비교해 중복 없는 키워드만 저장합니다.
    낱말이 겹치는 주제에 더해, 말만 바꾼 비슷한 주제도 이미 쓴 글과 비교해 뺍니다(topic_overlap).
    replace_waiting이면 대기 중인 키워드를 새 키워드로 바꿉니다. 지우기는 저장 직전에
    해서, 웹 검색·뉴스 수집(1분 안팎)을 하는 동안 SQLite 쓰기 잠금을 잡고 있지 않습니다.
    """
    keyword_count = safe_int(getattr(setting, "keyword_count_per_category", 5), default=5, min_value=1, max_value=5)
    enabled_categories = get_enabled_auto_news_categories(setting)
    if not enabled_categories:
        raise ValueError("시간별 자동작성에 사용할 카테고리가 선택되지 않았습니다.")

    globally_accepted = []
    existing_items = AIAutoKeywordQueue.objects.all()
    if replace_waiting:
        # 2026-12-22 성장 엔진의 후속 글감(검색 유입에서 나온 주제)은 새로 고쳐도 남긴다.
        existing_items = existing_items.exclude(Q(status="waiting") & ~Q(reason__startswith=GROWTH_FOLLOW_UP_PREFIX))
    for queue_item in existing_items.only("keyword", "news_context"):
        source_url = ""
        try:
            source_url = json.loads(queue_item.news_context or "{}").get("source_url", "")
        except Exception:
            pass
        globally_accepted.append({"keyword": queue_item.keyword, "source_url": source_url})
    for title in Post.objects.order_by("-created_at").values_list("title", flat=True):
        globally_accepted.append({"keyword": title, "source_url": ""})

    # 이미 쓴 글·대기열이 겨냥한 검색어. 같은 검색어로 두 글이 겨루면 둘 다 순위가 밀린다.
    taken_targets = {_normalize_auto_keyword(keyword) for keyword in trending_topics.targeted_keywords()}

    recommended_by_category = {}
    for category, category_label in enabled_categories:
        category_items = []
        for raw_item in recommend_keywords_from_news(category) or []:
            candidate = unpack_recommendation(raw_item, category_label)
            if not candidate["keyword"] or is_duplicate_candidate(candidate, globally_accepted):
                continue
            target = _normalize_auto_keyword(candidate.get("search_keyword"))
            if target and target in taken_targets:
                print(f"[자동글 추천] 같은 검색어를 겨냥한 글이 있어 뺌: {candidate['keyword']} ({candidate['search_keyword']})")
                continue
            if target:
                taken_targets.add(target)
            candidate["news_context"] = build_news_context(candidate)
            category_items.append(candidate)
            globally_accepted.append(candidate)
        recommended_by_category[category] = category_items

    # 2026-12-22 글 규칙(core/post_rules.py): 소식 정리형·건설 밖 IT 소식 주제는 대기열에 넣지 않는다.
    for category in list(recommended_by_category):
        kept = []
        for item in recommended_by_category[category]:
            why = post_rules.topic_problem(item.get("keyword"), item.get("reason", ""), category)
            if why:
                print(f"[자동글 추천] 글 규칙으로 뺌: {item.get('keyword')} ({why})")
            else:
                kept.append(item)
        recommended_by_category[category] = kept

    # 이미 쓴 글(과 남겨 둔 대기 키워드)과 뜻이 겹치는 주제를 뺀다.
    flat = [(category, item) for category, _label in enabled_categories for item in recommended_by_category[category]]
    compare_with = topic_overlap.written_titles()
    kept_queue = AIAutoKeywordQueue.objects.filter(status__in=["processing", "waiting"])
    if replace_waiting:
        kept_queue = kept_queue.exclude(Q(status="waiting") & ~Q(reason__startswith=GROWTH_FOLLOW_UP_PREFIX))
    compare_with += list(kept_queue.values_list("keyword", flat=True))
    overlaps = topic_overlap.find_overlaps([item["keyword"] for _category, item in flat], compare_with)
    for index, title in sorted(overlaps.items()):
        print(f"[자동글 추천] 이미 쓴 글과 겹쳐 뺌: {flat[index][1]['keyword']} ≈ {title}")
    recommended_by_category = {
        category: [item for index, (item_category, item) in enumerate(flat) if item_category == category and index not in overlaps]
        for category, _label in enabled_categories
    }

    next_order = int(AIAutoKeywordQueue.objects.order_by("-order").values_list("order", flat=True).first() or 0) + 1
    created_count = 0
    with transaction.atomic():
        if replace_waiting:
            AIAutoKeywordQueue.objects.filter(status="waiting").exclude(reason__startswith=GROWTH_FOLLOW_UP_PREFIX).delete()
        for category, item in queue_order(recommended_by_category, keyword_count):
            AIAutoKeywordQueue.objects.create(category=category, keyword=item["keyword"], reason=item.get("reason", ""), news_context=item.get("news_context", ""), status="waiting", order=next_order)
            created_count += 1
            next_order += 1
    return created_count


def ensure_today_auto_keyword_queue(setting):
    # 오늘 waiting 키워드가 있으면 유지합니다.
    # 대기열이 비었거나 전날 키워드만 남았으면
    # 오늘 네이버 추천으로 자동 교체합니다.
    queue_fields = get_queue_field_names()
    waiting_qs = AIAutoKeywordQueue.objects.filter(
        status="waiting",
    )

    if "created_at" in queue_fields:
        today_waiting_exists = waiting_qs.filter(
            created_at__date=timezone.localdate(),
        ).exists()

        if today_waiting_exists:
            return 0

        waiting_qs.delete()

    elif waiting_qs.exists():
        return 0

    # 대기열을 다 썼다. 오늘 받아 둔 추천으로 먼저 채우고, 새로 쓸 주제가 없으면
    # "추천 새로 받기"처럼 웹 검색을 새로 해서 채운다(1시간에 한 번까지, 검색 1번 약 150원).
    created = refill_auto_queue_from_today_news(setting)
    if created or not trending_topics.claim_fresh_search():
        return created
    print("[자동글 추천] 받아 둔 추천을 다 써서 새로 검색합니다.")
    trending_topics.forget_today()
    return refill_auto_queue_from_today_news(setting)


def refill_with_fresh_search(setting, replace_waiting=False):
    """받아 둔 추천으로 채우고, 새로 쓸 주제가 하나도 없으면 웹 검색을 새로 해서 채운다."""
    created = refill_auto_queue_from_today_news(setting, replace_waiting=replace_waiting)
    if created:
        return created
    trending_topics.forget_today()
    return refill_auto_queue_from_today_news(setting)
# CBL_AUTO_NAVER_QUEUE_V25_END


STALE_PROCESSING_MINUTES = 60
# 한 번 실행에서 이미 쓴 글과 겹쳐 건너뛸 수 있는 키워드 수
MAX_OVERLAP_SKIPS = 5


def skip_overlapping(queue_item, overlap_title):
    """이미 쓴 글과 겹치는 대기 키워드를 쓰지 않고 실패로 남긴다(같은 키워드를 다시 추천받지 않게)."""
    queue_item.status = "failed"
    queue_item.error_message = (topic_overlap.SKIP_PREFIX + overlap_title)[:1000]
    queue_item.finished_at = timezone.now()
    update_fields = ["status", "error_message", "finished_at"]
    if "updated_at" in get_queue_field_names():
        update_fields.append("updated_at")
    queue_item.save(update_fields=update_fields)
# 자동글 생성 페이지에서 고른 글을 쓰기 전에, 시간별 실행이 쓰고 있는 글이 끝나기를 기다리는 시간
SELECTED_WAIT_SECONDS = 15 * 60
SELECTED_WAIT_STEP_SECONDS = 10


def advance_schedule(setting):
    """시간별 자동글의 마지막·다음 실행 시각을 지금 기준으로 옮긴다."""
    setting.last_run_at = timezone.now()
    setting.next_run_at = timezone.now() + timedelta(minutes=setting.interval_minutes)
    update_fields = ["last_run_at", "next_run_at"]
    if "updated_at" in get_setting_field_names():
        update_fields.append("updated_at")
    setting.save(update_fields=update_fields)


def mark_processing(queue_item):
    queue_item.status = "processing"
    queue_item.error_message = ""
    queue_item.started_at = timezone.now()
    queue_item.finished_at = None
    update_fields = ["status", "error_message", "started_at", "finished_at"]
    if "updated_at" in get_queue_field_names():
        update_fields.append("updated_at")
    queue_item.save(update_fields=update_fields)


def parse_item_ids(value):
    ids = []
    for part in str(value or "").split(","):
        part = part.strip()
        if part.isdigit() and int(part) not in ids:
            ids.append(int(part))
    return ids


def wait_until_free(seconds=SELECTED_WAIT_SECONDS):
    """다른 실행이 쓰는 글(processing)이 끝날 때까지 기다린다. 끝나면 True."""
    deadline = time_module.monotonic() + seconds
    while AIAutoKeywordQueue.objects.filter(status="processing").exists():
        if time_module.monotonic() >= deadline:
            return False
        time_module.sleep(SELECTED_WAIT_STEP_SECONDS)
    return True


def recover_stale_processing_items(now=None):
    """
    서버 재시작이나 오류로 processing 상태에 오래 남은 항목을 다시 waiting으로 복구합니다.

    생성 중 항목이 하나라도 있으면 다음 실행을 건너뛰므로, 시작한 지 60분이 지난 항목은
    중단된 것으로 봅니다. 시작 시각을 남기기 전의 항목은 넣은 시각으로 판단합니다.
    """
    now = now or timezone.now()
    stale_time = now - timedelta(minutes=STALE_PROCESSING_MINUTES)

    return AIAutoKeywordQueue.objects.filter(status="processing").filter(
        Q(started_at__lt=stale_time)
        | Q(started_at__isnull=True, created_at__lt=stale_time)
    ).update(
        status="waiting",
        started_at=None,
        error_message="이전 실행이 중단되어 대기 상태로 자동 복구되었습니다.",
    )


class Command(BaseCommand):
    help = "AI 자동글 생성 대기열에서 키워드 1개를 꺼내 글을 자동 생성합니다."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="자동 생성 중지 상태나 next_run_at과 관계없이 1회 실행합니다.",
        )

        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="실제 글을 생성하지 않고 실행 대상만 확인합니다.",
        )

        parser.add_argument(
            "--items",
            default="",
            help="자동글 생성 페이지에서 고른 대기열 번호(쉼표로 구분). 켜짐·실행 시각·하루 한도와 상관없이 지금 차례로 씁니다.",
        )

        parser.add_argument(
            "--refill",
            action="store_true",
            help="대기 중인 키워드를 오늘자 추천 주제로 바꿉니다(자동글 생성 페이지의 '추천 새로 받기').",
        )

    def handle(self, *args, **options):
        force = options.get("force", False)
        dry_run = options.get("dry_run", False)

        now = timezone.now()

        if options.get("refill"):
            self.refill_now()
            return

        item_ids = parse_item_ids(options.get("items"))
        if item_ids:
            self.write_selected(item_ids)
            return

        recovered_count = recover_stale_processing_items()

        if recovered_count:
            self.stdout.write(
                self.style.WARNING(
                    f"processing 상태로 오래 남은 항목 {recovered_count}개를 waiting으로 복구했습니다."
                )
            )

        setting = AIAutoWriterSetting.load()

        setting_field_names = get_setting_field_names()

        make_thumbnail = bool(getattr(setting, "make_thumbnail", False))
        include_tags = bool(getattr(setting, "include_tags", True))
        publish_immediately = bool(getattr(setting, "publish_immediately", False))

        image_count = safe_int(
            getattr(setting, "image_count", 0),
            default=0,
            min_value=0,
            max_value=5,
        )

        if not force and not setting.is_enabled:
            self.stdout.write("AI 자동글 생성이 중지 상태입니다.")
            return

        if not force and setting.next_run_at and setting.next_run_at > now:
            self.stdout.write(
                f"아직 실행 시간이 아닙니다. 다음 실행 예정: {timezone.localtime(setting.next_run_at).strftime('%Y-%m-%d %H:%M')}"
            )
            return

        today_done_count = get_today_done_count()

        if today_done_count >= setting.daily_limit:
            setting.next_run_at = get_next_day_time(hour=0, minute=10)

            update_fields = ["next_run_at"]

            if "updated_at" in setting_field_names:
                update_fields.append("updated_at")

            setting.save(update_fields=update_fields)

            self.stdout.write(
                self.style.WARNING(
                    f"오늘 생성 한도 {setting.daily_limit}개에 도달했습니다. 다음 실행 예정: {timezone.localtime(setting.next_run_at).strftime('%Y-%m-%d %H:%M')}"
                )
            )
            return

        # 떨어진 글도 돈이 든다. 목표 글 수의 두 배까지 써 봤으면 오늘은 멈춘다.
        if not force and not post_pipeline.tries_left(setting):
            setting.next_run_at = get_next_day_time(hour=0, minute=10)
            update_fields = ["next_run_at"]
            if "updated_at" in setting_field_names:
                update_fields.append("updated_at")
            setting.save(update_fields=update_fields)
            self.stdout.write(self.style.WARNING(
                f"오늘 {setting.daily_limit * post_pipeline.TRIES_PER_POST}번을 다 써 봐서 멈춥니다(완성 {today_done_count}개). "
                f"다음 실행 예정: {timezone.localtime(setting.next_run_at).strftime('%Y-%m-%d %H:%M')}"
            ))
            return

        if AIAutoKeywordQueue.objects.filter(status="processing").exists():
            self.stdout.write(
                self.style.WARNING(
                    "이미 생성 중인 키워드가 있습니다. 중복 실행을 방지하기 위해 종료합니다."
                )
            )
            return

        self.fill_queue(setting)

        for _attempt in range(MAX_OVERLAP_SKIPS + 1):
            queue_item = self.pick_next(setting, setting_field_names, now, dry_run, make_thumbnail, include_tags, image_count, publish_immediately)
            if queue_item is None:
                return
            overlap = topic_overlap.overlapping_title(queue_item.keyword)
            if not overlap:
                break
            skip_overlapping(queue_item, overlap)
            self.stdout.write(self.style.WARNING(f"이미 쓴 글과 겹쳐 건너뜁니다: {queue_item.keyword} ≈ {overlap}"))
            if not AIAutoKeywordQueue.objects.filter(status="waiting").exists():
                self.fill_queue(setting)
        else:
            # 겹치는 키워드만 연달아 나왔다. 남은 것은 다음 실행(5분 뒤)에서 이어서 본다.
            return

        self.write_item(queue_item, setting)

    def fill_queue(self, setting):
        """대기열이 비었으면 오늘의 추천 주제로 채운다(다 쓴 날은 새로 검색)."""
        try:
            created_count = ensure_today_auto_keyword_queue(setting)
            if created_count:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"오늘 쓸 키워드 {created_count}개(오늘자 추천 주제)를 "
                        "시간별 자동작성 대기열에 자동 저장했습니다."
                    )
                )
        except Exception as queue_error:
            self.stdout.write(
                self.style.ERROR(
                    "오늘자 네이버 추천키워드 자동 보충 실패: "
                    f"{type(queue_error).__name__}: "
                    f"{queue_error}"
                )
            )

    def pick_next(self, setting, setting_field_names, now, dry_run, make_thumbnail, include_tags, image_count, publish_immediately):
        """다음 대기 키워드를 processing으로 바꿔 돌려준다. 쓸 것이 없거나 dry-run이면 None."""
        with transaction.atomic():
            queue_item = None
            for candidate in (
                AIAutoKeywordQueue.objects
                .select_for_update()
                .filter(status="waiting")
                .order_by("order", "created_at")[:60]
            ):
                # 2026-12-22 글 규칙: 규칙이 생기기 전에 들어온 소식 정리형 주제는 쓰지 않고 넘긴다.
                why = post_rules.topic_problem(candidate.keyword, candidate.reason, candidate.category)
                if not why:
                    queue_item = candidate
                    break
                if not dry_run:
                    AIAutoKeywordQueue.objects.filter(pk=candidate.pk, status="waiting").update(
                        status="failed", error_message=f"글 규칙으로 건너뜀: {why}")
                self.stdout.write(f"[글 규칙] 건너뜀: {candidate.keyword} ({why})")

            if not queue_item:
                setting.next_run_at = now + timedelta(minutes=setting.interval_minutes)

                update_fields = ["next_run_at"]

                if "updated_at" in setting_field_names:
                    update_fields.append("updated_at")

                setting.save(update_fields=update_fields)

                self.stdout.write(
                    self.style.WARNING(
                        "오늘자 추천키워드를 자동으로 확인했지만 새로 사용할 키워드가 없습니다."
                    )
                )
                return None

            if dry_run:
                publish_text = "공개" if publish_immediately else "비공개 초안"

                self.stdout.write(
                    self.style.SUCCESS(
                        "[DRY RUN] 생성 대상: "
                        f"{queue_item.get_category_display()} / {queue_item.keyword} / "
                        f"{publish_text} / "
                        f"썸네일 {'ON' if make_thumbnail else 'OFF'} / "
                        f"본문 이미지 {image_count}장 / "
                        f"태그 {'ON' if include_tags else 'OFF'}"
                    )
                )
                return None

            mark_processing(queue_item)
        return queue_item

    def refill_now(self):
        """자동글 생성 페이지의 '추천 새로 받기': 대기 키워드를 오늘자 추천 주제로 바꾼다."""
        ok, message = False, "추천을 받지 못했습니다."
        try:
            created = refill_with_fresh_search(AIAutoWriterSetting.load(), replace_waiting=True)
            ok, message = True, f"오늘 추천 주제 {created}개를 받았습니다."
            self.stdout.write(self.style.SUCCESS(message))
        except Exception as error:
            traceback.print_exc()
            message = f"추천을 받지 못했습니다: {error}"
            self.stdout.write(self.style.ERROR(message))
        finally:
            auto_writer_runs.finish(ok, message)

    def write_selected(self, item_ids):
        """자동글 생성 페이지에서 고른 대기열 항목을 순서대로 씁니다(시간별과 같은 단계)."""
        setting = AIAutoWriterSetting.load()
        try:
            recover_stale_processing_items()
            for item_id in item_ids:
                if not wait_until_free():
                    self.stdout.write(self.style.ERROR("다른 자동글이 너무 오래 작성 중이라 남은 글을 멈췄습니다."))
                    break
                with transaction.atomic():
                    queue_item = (
                        AIAutoKeywordQueue.objects.select_for_update()
                        .filter(pk=item_id, status="waiting")
                        .first()
                    )
                    if queue_item is None:
                        self.stdout.write(self.style.WARNING(f"{item_id}번 키워드는 대기 중이 아니라 건너뜁니다."))
                        continue
                    mark_processing(queue_item)
                self.write_item(queue_item, setting, schedule=False)
        finally:
            done = AIAutoKeywordQueue.objects.filter(pk__in=item_ids, status="done").count()
            auto_writer_runs.finish(True, f"{len(item_ids)}개 가운데 {done}개를 썼습니다.")

    def improve_draft(self, ai_data, queue_item, found, news_context):
        """조사 메모로 쓴 초안을 검토가 짚은 대로 고쳐 쓴다. (통과 여부, 검토 메모). 끝내 못 미치면 ValueError."""
        ai_data["content"], dropped = post_pipeline.keep_known_links(ai_data.get("content"), found.urls())
        if dropped:
            self.stdout.write(f"[링크] 조사에 없던 주소 {dropped}개를 지웠습니다.")
        result = post_pipeline.improve(
            ai_data,
            found,
            keyword=queue_item.keyword,
            reason=getattr(queue_item, "reason", "") or "",
            allow_first_person=bool(build_experience_vault_text()),
            guide=post_voice.voice_block(),
            finish=lambda content: post_pipeline.with_sources(content, news_context, found),
            log=self.stdout.write,
        )
        if not result.passed and not result.errored:
            raise ValueError("품질 기준 미달로 저장하지 않았습니다: " + result.note)
        return result.passed, f"{result.note} · 조사 출처 {len(found.sources)}개"

    def write_item(self, queue_item, setting, schedule=True):
        """processing으로 바꾼 대기열 항목 하나로 글을 씁니다.

        시간별 실행과 자동글 생성 페이지(--items)가 같은 단계를 거칩니다: 추천 이유·기사 출처로
        지시문 → 본문 → 팩트체크 → 가치 검토(미달이면 저장 안 함) → 사진·썸네일 → 비공개 초안.
        시간별 실행에서 "검토 통과한 글 바로 공개"가 켜져 있으면 가치 검토를 통과한 글을 바로 공개합니다.
        schedule이 False(자동글 생성 페이지)면 시간별 다음 실행 시각은 바꾸지 않고, 글은 초안으로 둡니다.
        """
        make_thumbnail = bool(getattr(setting, "make_thumbnail", False))
        include_tags = bool(getattr(setting, "include_tags", True))
        publish_immediately = schedule and bool(getattr(setting, "publish_immediately", False))
        image_count = safe_int(getattr(setting, "image_count", 0), default=0, min_value=0, max_value=5)

        self.stdout.write(
            self.style.WARNING(
                f"AI 자동글 생성을 시작합니다: {queue_item.get_category_display()} / {queue_item.keyword}"
            )
        )

        try:
            extra_prompt = build_auto_extra_prompt(queue_item)
            # 글 형식·제목 꼴·말투(이모지)를 정한다. 최근 글과 같은 틀로 찍어 내지 않게(2026-12-14).
            recent_titles = post_voice.recent_titles()
            writing_guide, post_format = post_voice.writing_blocks(
                queue_item.keyword,
                commentary=bool(opinion_direction(getattr(queue_item, "reason", ""))),
                titles=recent_titles,
            )
            extra_prompt = f"{extra_prompt}\n\n{writing_guide}"
            self.stdout.write(f"[글 형식] {post_format}")
            # 대기열 주제문이 최근에 많이 쓴 꼴이면 본문을 쓰기 전에 제목 꼴부터 바꾼다(본문이 새 제목에 맞게).
            planned_title, title_log = post_voice.fix_title(queue_item.keyword, keyword=queue_item.keyword, titles=recent_titles)
            if title_log:
                self.stdout.write(f"[제목 꼴] {title_log}")

            generation_category, category_diagnostics = cbl_resolve_auto_post_category(
                queue_item.category,
                title=queue_item.keyword,
                summary=getattr(queue_item, "reason", ""),
            )
            logger.info(
                "auto_post_category_before_generation raw_category=%r "
                "normalized_before=%r canonical_category=%r "
                "legacy_mapping_used=%s fallback_reason=%s",
                queue_item.category,
                category_diagnostics.get("normalized_before"),
                generation_category,
                category_diagnostics.get("legacy_mapping_used"),
                category_diagnostics.get("fallback_reason") or "",
            )
            if generation_category is None:
                raise ValueError(
                    "대기열 카테고리를 현재 허용 목록으로 안전하게 분류하지 못했습니다."
                )

            # 기사에 기술 의견을 더하는 주제는 기술 해설형으로 쓴다.
            if opinion_direction(getattr(queue_item, "reason", "")):
                auto_writing_style = "commentary"
            else:
                auto_writing_style = cbl_auto_writing_style_by_category(generation_category)

            # 자료부터 모은다. 근거가 없는 주제는 여기서 멈춘다(NoEvidence).
            news_context = getattr(queue_item, "news_context", "") or ""
            found = None
            body_options = {}
            if post_pipeline.is_ready():
                found = post_pipeline.research(
                    queue_item.keyword,
                    reason=getattr(queue_item, "reason", "") or "",
                    search_keyword=queue_search_keyword(queue_item),
                    category_label=cbl_ai_category_guide(generation_category).get("label", ""),
                    news_sources=sources_from_context(news_context),
                )
                self.stdout.write(f"[조사] 출처 {len(found.sources)}개 · 메모 {len(found.notes)}자")
                body_options["body_prompt"] = build_researched_prompt(
                    queue_item, found, writing_guide, planned_title, generation_category, image_count,
                )

            ai_data = generate_ai_post(
                category=generation_category,
                keywords=queue_item.keyword,
                writing_style=auto_writing_style,
                extra_prompt=extra_prompt,
                include_tags=include_tags,
                make_thumbnail=make_thumbnail,
                image_count=image_count,
                planned_title=planned_title,
                **body_options,
            )

            factcheck_status = str(
                ai_data.get(
                    "_factcheck_status",
                    "UNKNOWN",
                )
                or "UNKNOWN"
            ).strip()

            factcheck_reason = str(
                ai_data.get(
                    "_factcheck_reason",
                    "",
                )
                or ""
            ).strip()

            self.stdout.write(
                "[자동글 팩트체크] "
                f"status={factcheck_status}"
                + (
                    f" / reason={factcheck_reason[:200]}"
                    if factcheck_reason
                    else ""
                )
            )

            # "확인하세요·문의하세요"가 문단마다 되풀이되면 한 번 다듬고, 짧아진 강조 박스는 풀어 준다.
            tidied, tidy_log = check_reminders.reduce_reminders(ai_data.get("title", ""), ai_data.get("content") or "")
            if tidy_log:
                ai_data["content"] = tidied
                self.stdout.write(f"[확인 권유] {tidy_log}")
            ai_data["content"] = check_reminders.unbox_short_paragraphs(ai_data.get("content") or "")

            # 최근에 많이 쓴 제목 꼴이면 제목만 다시 받고, 넘치거나 표·링크에 들어간 이모지는 걷어 낸다.
            for line in post_voice.polish(ai_data, keyword=queue_item.keyword, titles=recent_titles):
                self.stdout.write(f"[제목·말투] {line}")

            if found:
                review_passed, review_note = self.improve_draft(ai_data, queue_item, found, news_context)
            else:
                # 기사·공고 주소를 본문 끝 '출처'로 붙인 뒤 검토한다(검토가 근거 링크를 보게).
                ai_data["content"] = add_source_section(ai_data.get("content") or "", news_context)
                review_passed, review_note = ensure_auto_post_quality(
                    ai_data,
                    allow_first_person=bool(build_experience_vault_text()),
                    keyword=queue_item.keyword,
                    reason=getattr(queue_item, "reason", "") or "",
                )

            # 다음 글이 같은 형식을 피하도록 검토 메모에 이번 글 형식을 남긴다(post_voice.recent_formats).
            review_note = f"{review_note} · {post_voice.FORMAT_NOTE_PREFIX}{post_format}"

            post = save_ai_data_to_post(
                ai_data=ai_data,
                queue_item=queue_item,
                setting=setting,
            )
            Post.objects.filter(pk=post.pk).update(ai_review_passed=review_passed, ai_review_note=review_note)
            post.ai_review_passed = review_passed
            post.ai_review_note = review_note

            # 가치 검토가 오류로 안 된 글(review_passed False)은 공개하지 않고 초안으로 둔다.
            # 통과한 글도 저장 즉시 공개하지 않고, 사람이 올리는 시간대에 간격을 두고 공개 예약한다.
            plan = None
            if publish_immediately and review_passed:
                from core import natural_post
                plan = natural_post.schedule(post, "hourly_writer")
            published = plan is not None

            queue_item.status = "done"
            # 가치 검토가 오류로 안 된 초안은 관리 화면에서 보이도록 사유를 남긴다.
            queue_item.error_message = "" if review_passed else review_note[:1000]
            queue_item.finished_at = timezone.now()

            queue_field_names = get_queue_field_names()
            queue_update_fields = ["status", "error_message", "finished_at"]

            if "generated_post" in queue_field_names:
                queue_item.generated_post = post
                queue_update_fields.append("generated_post")

            if "updated_at" in queue_field_names:
                queue_update_fields.append("updated_at")

            queue_item.save(update_fields=queue_update_fields)

            if schedule:
                advance_schedule(setting)

            publish_text = (
                "공개 예약 " + timezone.localtime(plan.due_at).strftime("%m-%d %H:%M") if published else "비공개 초안"
            )
            if not review_passed:
                publish_text += "(가치 검토 보류 · 공개 전에 다시 검토)"

            self.stdout.write(
                self.style.SUCCESS(
                    f"AI 자동글 생성 완료: {post.title} / {publish_text} / "
                    f"본문 이미지 {image_count}장 / "
                    f"태그 {'ON' if include_tags else 'OFF'} / "
                    f"썸네일 {'ON' if make_thumbnail else 'OFF'}"
                    + (f" / 다음 실행: {timezone.localtime(setting.next_run_at).strftime('%Y-%m-%d %H:%M')}" if schedule else "")
                )
            )

        except Exception as error:
            traceback.print_exc()

            queue_item.status = "failed"
            queue_item.error_message = str(error)[:1000]
            queue_item.finished_at = timezone.now()

            queue_update_fields = ["status", "error_message", "finished_at"]

            if "updated_at" in get_queue_field_names():
                queue_update_fields.append("updated_at")

            queue_item.save(update_fields=queue_update_fields)

            if schedule:
                advance_schedule(setting)

            self.stdout.write(
                self.style.ERROR(
                    f"AI 자동글 생성 실패: {error}"
                )
            )
