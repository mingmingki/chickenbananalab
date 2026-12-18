"""관리 화면에서 쇼츠 결과(.json)를 읽는 필터. core/shorts_maker.made 참고."""

from django import template
from django.conf import settings

from core import shorts_maker

register = template.Library()


@register.filter
def shorts_info(post):
    return shorts_maker.made(post) if getattr(post, "shorts_video", None) else {}


@register.filter
def shorts_youtube_text(post):
    return shorts_maker.youtube_text(shorts_info(post))


@register.filter
def shorts_srt_url(post):
    srt = shorts_info(post).get("srt")
    return f"{settings.MEDIA_URL}{srt}" if srt else ""
