"""관리 화면에서 쇼츠 결과(.json)를 읽는 필터. core/shorts_maker.made 참고."""

from django import template
from django.conf import settings

from core import shorts_maker

register = template.Library()


@register.filter
def shorts_info(post):
    return shorts_maker.made(post) if getattr(post, "shorts_video", None) else {}


@register.filter
def shorts_editor_url(post):
    """영상 글을 고칠 AB치킨D컷 편집기 주소(쇼츠가 아니면 "")."""
    from django.urls import reverse

    source = shorts_maker.shorts_source(post)
    return reverse("mini_capcut_editor", args=[source.pk]) if source else ""


@register.filter
def is_shorts_post(post):
    return shorts_maker.is_shorts_post(post)


@register.filter
def shorts_article(post):
    return shorts_maker.shorts_article(post)


@register.filter
def video_src(post):
    """영상 글에서 재생할 파일 주소."""
    for name in ("video_file", "shorts_video"):
        field = getattr(post, name, None)
        if field:
            return field.url
    return ""


@register.filter
def shorts_youtube_text(post):
    return shorts_maker.youtube_text(shorts_info(post))


@register.filter
def shorts_srt_url(post):
    srt = shorts_info(post).get("srt")
    return f"{settings.MEDIA_URL}{srt}" if srt else ""
