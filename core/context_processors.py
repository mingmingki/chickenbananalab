from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.functional import SimpleLazyObject

NOTICE_LIMIT = 8


def site_identity(request):
    return {
        "site_name": settings.SITE_NAME,
        "site_origin": "https://" + settings.SITE_DOMAIN,
        "site_business": settings.SITE_BUSINESS,
        "coupang_ads_enabled": settings.COUPANG_ADS_ENABLED,
        "coupang_top_ad_enabled": settings.COUPANG_ADS_ENABLED and settings.COUPANG_TOP_AD_ENABLED,
    }


def _when(created_at, today):
    day = timezone.localtime(created_at).date()
    if day == today:
        return "오늘"
    if day == today - timedelta(days=1):
        return "어제"
    return f"{day.month}월 {day.day}일"


def _recent_notices():
    from .cbl_category_policy import CBL_CATEGORY_LABELS
    from .models import Post

    posts = (
        Post.objects.filter(is_published=True)
        .only("id", "title", "slug", "category", "created_at", "post_type", "youtube_url", "video_file", "shorts_video")
        .order_by("-created_at", "-id")[:NOTICE_LIMIT]
    )
    today = timezone.localdate()
    notices = []
    for post in posts:
        is_video = post.post_type == "video" or bool(post.youtube_url) or bool(post.video_file) or bool(post.shorts_video)
        notices.append({
            "url": post.get_absolute_url(),
            "title": post.title,
            "label": "동영상" if is_video else CBL_CATEGORY_LABELS.get(post.category, ""),
            "when": _when(post.created_at, today),
            "ts": int(post.created_at.timestamp()),
        })
    return notices


def new_post_notices(request):
    """헤더 알림(종)에 보일 최근 공개 글. 템플릿이 실제로 쓸 때만 조회한다."""
    return {"notice_posts": SimpleLazyObject(_recent_notices)}
