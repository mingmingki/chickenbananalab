"""abchickend.com 글 → 쇼츠(1080×1920 세로 영상). 실제 제작은 core/shorts_engine.py(두 사이트 공용 엔진 v2)가 한다.

- 보통 글: GPT가 글을 읽고 장면 대본을 쓴다(AI 목소리 + 말에 맞춘 자막 + 글 속 사진이 천천히 움직임).
- AB치킨D컷 초안(본문이 'AB치킨D컷 쇼츠 대본' 목록): 대본 한 줄을 한 장면으로 그대로 읽는다.
썸네일·본문 이미지와 본문 속 이 사이트 사진만 쓴다. 바깥 사이트 그림은 쓰지 않는다.

만든 결과(유튜브 제목·설명·해시태그, 자막 파일, 길이)는 영상 옆 같은 이름의 .json 파일에 둔다
(Post에 칸을 늘리지 않으려고. 공개·비공개 저장소의 마이그레이션 번호가 달라서다).

웹 요청 안에서 부르지 않는다. 관리 화면은 대기열에 넣기만 하고, manage.py make_shorts가 따로 만든다(shorts_runs).
다 만들면 AB치킨D컷 편집기(AI 쇼츠 화면, core/shorts_editor_views.py)에서 고치고 다시 만들고 공개한다.
"""

import json
import os
import re
from pathlib import Path

from django.conf import settings

from . import post_voice, shorts_edit, shorts_engine
from .shorts_engine import ShortsError, ffmpeg_bin, has_korean_font  # noqa: F401

TEAL = (10, 163, 148)
YELLOW = (255, 204, 0)
CUT_SCRIPT_MARK = "AB치킨D컷 쇼츠 대본"


def brand():
    domain = getattr(settings, "SITE_DOMAIN", "www.abchickend.com") or "www.abchickend.com"
    return shorts_engine.Brand(
        wordmark=(("ABCHICKEND", shorts_engine.WHITE),),
        domain=domain[4:] if domain.startswith("www.") else domain,
        accent=TEAL,
        highlight=YELLOW,
        voice=os.environ.get("SHORTS_TTS_VOICE", "").strip() or "cedar",
        backdrop_tint=(8, 14, 16),
    )


def _field_path(field):
    try:
        if field and getattr(field, "name", "") and os.path.exists(field.path):
            return field.path
    except (ValueError, NotImplementedError):
        return None
    return None


def script_lines(post):
    """AB치킨D컷 초안이면 본문 목록의 대본 줄들."""
    content = str(getattr(post, "content", "") or "")
    if CUT_SCRIPT_MARK not in content:
        return []
    items = re.findall(r"<li[^>]*>([\s\S]*?)</li>", content, flags=re.I)
    return [shorts_engine.plain_text(item) for item in items if shorts_engine.plain_text(item)]


def _category_label(post):
    try:
        return post.get_category_display() or ""
    except Exception:
        return str(getattr(post, "category", "") or "")


def source_for_post(post):
    pictures = []
    for field, caption in (("thumbnail", "대표 그림"), ("content_image", "본문 그림")):
        path = _field_path(getattr(post, field, None))
        if path:
            pictures.append(shorts_engine.Picture(path, caption))
    pictures += shorts_engine.pictures_from_html(post.content, settings.MEDIA_ROOT, settings.MEDIA_URL)
    domain = getattr(settings, "SITE_DOMAIN", "www.abchickend.com") or "www.abchickend.com"
    tags = [t.strip() for t in str(getattr(post, "tags", "") or "").split(",") if t.strip()]
    return shorts_engine.Source(
        key=str(post.pk),
        # 제목 끝 이모지는 쇼츠 글꼴에 없어 □로 나오고 음성으로도 읽히므로 뗀다(2026-12-19).
        title=post_voice.strip_emojis(post.title),
        category=_category_label(post),
        html=post.content or "",
        summary=getattr(post, "summary", "") or "",
        pictures=pictures,
        script_lines=script_lines(post),
        keyword=next((t for t in reversed(tags) if t not in ("AB치킨D컷", "쇼츠", "자동영상")), ""),
        url=f"https://{domain}/post/{post.pk}/",
    )


def made_info(result):
    """옆 .json에 남길 결과: 대본(장면·시간), 유튜브 글, 쓴 사진, 자막 파일. 편집기가 이걸 띄운다."""
    return shorts_edit.info_from_result(result, settings.MEDIA_ROOT)


def is_cut_draft(post):
    """AB치킨D컷으로 만든 초안(본문이 대본 목록)인지."""
    return CUT_SCRIPT_MARK in str(getattr(post, "content", "") or "")


SOURCE_VIDEO = re.compile(r"^post_videos/shorts_(\d+)_")


def shorts_source(post):
    """이 영상 글을 AB치킨D컷 편집기에서 고칠 때 열 글(쇼츠가 붙은 글). 없으면 None.

    쇼츠 초안이 영상 글이 됐으면 그 글이고, 일반 글의 쇼츠를 따로 올린 영상 글이면
    파일 이름(post_videos/shorts_<원래 글 번호>_...)으로 원래 글을 찾는다.
    """
    if getattr(post, "shorts_video", None):
        return post
    video = getattr(post, "video_file", None)
    match = SOURCE_VIDEO.match(str(video.name or "") if video else "")
    if not match:
        return None
    from .models import Post

    source = Post.objects.filter(pk=int(match.group(1))).first()
    return source if source is not None and source.shorts_video else None


def is_shorts_post(post):
    """세로 쇼츠 영상 글인지: 쇼츠가 붙은 영상 글이거나, 쇼츠 편집기에서 올린 영상 파일."""
    if getattr(post, "post_type", "") != "video":
        return False
    if getattr(post, "shorts_video", None):
        return True
    video = getattr(post, "video_file", None)
    return bool(video) and str(video.name or "").startswith("post_videos/shorts_")


def shorts_article(post):
    """영상 글과 따로 있는 원래 글(공개된 것만). 쇼츠 초안이 영상 글이 된 경우는 None."""
    source = shorts_source(post)
    if source is None or source.pk == post.pk or not source.is_published:
        return None
    return source


def editor_pictures(post):
    """편집기에서 바꿔 끼울 수 있는 글 사진(쓸 수 있는 것만)."""
    return shorts_engine.usable_pictures(source_for_post(post).pictures, limit=shorts_engine.MAX_EDIT_PICTURES)


def _info_path(video_name):
    if not video_name or not str(video_name).endswith(".mp4"):
        return None
    return Path(settings.MEDIA_ROOT) / (str(video_name)[:-4] + ".json")


def make_for_post(post, draft=None):
    """쇼츠 한 편을 만든다. 엔진 결과 dict(video·cover·srt·youtube·plan …)를 돌려주고 옆에 .json을 남긴다.

    draft(편집기에서 고친 대본)를 주면 대본을 새로 쓰지 않고 그대로 만든다. 말이 같은 장면은 목소리를 다시 쓴다.
    """
    from . import gpt_ai

    source = source_for_post(post)
    plan = None
    if draft:
        plan, source.pictures = shorts_edit.engine_inputs(draft, settings.MEDIA_ROOT)
    result = shorts_engine.make_video(
        source, brand(), settings.MEDIA_ROOT, gpt=gpt_ai, plan=plan,
        cache_dir=shorts_edit.voice_dir(settings.BASE_DIR, post.pk),
    )
    info = made_info(result)
    old = made(post)
    for key in ("published_post_id", "published_video", "published_at"):  # 공개해 둔 영상 글을 잊지 않게
        if old.get(key):
            info[key] = old[key]
    path = _info_path(result["video"])
    if path:
        path.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def make_shorts_for_post(post):
    """예전 이름(관리 화면이 웹 요청 안에서 부르던 것). 지금은 make_shorts 명령만 쓴다."""
    return make_for_post(post)


def made(post):
    """만든 결과(.json). 없으면 {}."""
    field = getattr(post, "shorts_video", None)
    path = _info_path(getattr(field, "name", "") if field else "")
    if not path or not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_made(post, info):
    """만든 결과(.json)를 고쳐 쓴다(편집기에서 유튜브 글을 고치거나 공개했을 때)."""
    field = getattr(post, "shorts_video", None)
    path = _info_path(getattr(field, "name", "") if field else "")
    if path and path.parent.exists():
        path.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")


def youtube_text(info):
    youtube = (info or {}).get("youtube") or {}
    return "\n\n".join(part for part in (youtube.get("title", ""), youtube.get("text", "")) if part)


def side_files(video_name):
    """영상과 함께 지울 파일들(.srt, .json)."""
    if not video_name or not str(video_name).endswith(".mp4"):
        return []
    stem = str(video_name)[:-4]
    return [stem + ".srt", stem + ".json"]
