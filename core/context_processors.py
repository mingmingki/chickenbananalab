import re
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.functional import SimpleLazyObject

NOTICE_LIMIT = 8

# AdSense must not run on screens without publisher content: login and sign-up,
# write/edit forms and staff tools. The AdSense crawler ignores robots.txt's
# "User-agent: *" rules, so it fetched /accounts/login/ 45 times on 2026-12-13
# through the login links on posts. The google-adsense-account meta tag stays
# on every page; only the ad script is left out here.
NO_AD_SCRIPT_PREFIXES = (
    "/accounts/",
    "/signup/",
    "/profile/",
    "/post/add/",
    "/dashboard/",
    "/admin/",
    "/upload/",
    "/experience-vault/",
    "/mini-capcut/",
    "/job/start/",
)
NO_AD_SCRIPT_PATTERN = re.compile(r"^/(?:post/\d+/(?:edit|delete)|comments/\d+/delete)/")


def adsense_script_allowed(path):
    path = path or "/"
    return not (path.startswith(NO_AD_SCRIPT_PREFIXES) or NO_AD_SCRIPT_PATTERN.match(path))


def site_identity(request):
    return {
        "site_name": settings.SITE_NAME,
        "site_origin": "https://" + settings.SITE_DOMAIN,
        "site_business": settings.SITE_BUSINESS,
        "coupang_ads_enabled": settings.COUPANG_ADS_ENABLED,
        "coupang_top_ad_enabled": settings.COUPANG_ADS_ENABLED and settings.COUPANG_TOP_AD_ENABLED,
        "adsense_script_enabled": adsense_script_allowed(getattr(request, "path", "")),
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


def site_language(request):
    """site_lang = "ko" | "en" for the header switch; the English table only when needed."""
    from .site_language import english_table, language_from_request

    lang = getattr(request, "site_lang", None) or language_from_request(request)
    context = {"site_lang": lang}
    if lang == "en":
        context["site_lang_table"] = english_table()
    return context
