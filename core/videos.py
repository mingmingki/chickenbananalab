"""영상(Video) 공용 도구: 목록에 보일 정보, 파일 정리, 다른 곳(유튜브·틱톡·네이버 클립)에 올릴 글.

영상은 글(Post)과 따로 관리한다(core.models.Video). 화면은 core/video_views.py.
"""

import json
import os
import re
import shutil
import subprocess
import uuid

from django.conf import settings
from django.core.files.storage import default_storage
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from .models import Post, Video

# 우리가 만든 파일(영상 하나만 쓴다). 지울 때 같이 지운다. 사람이 올린 예전 파일(post_videos/그 밖)은 남긴다.
OWN_PREFIXES = ("videos/", "video_thumbnails/", "post_videos/shorts_", "post_thumbnails/shorts_")

GROUPS = {
    "construction_work": ("architecture", "건설실무"),
    "construction_tech": ("architecture", "건설기술"),
    "construction_real": ("architecture", "건설부동산"),
    "bim": ("bim", "REVIT/BIM"),
    "dynamo_automation": ("bim", "Dynamo/자동화"),
    "four_d_five_d": ("bim", "4D/5D"),
    "tech_ai_development": ("tech", "AI·개발"),
    "tech_data_security": ("tech", "데이터·보안"),
    "tech_server_software": ("tech", "인터넷·서버·소프트"),
    "tech": ("tech", "테크"),
    "program": ("program", "업무용 프로그램"),
    "tool_recommend": ("program", "툴소개/툴추천"),
}

PLATFORMS = {
    "youtube": "유튜브",
    "tiktok": "틱톡",
    "naver_clip": "네이버 클립",
}


def group_and_label(category):
    return GROUPS.get(str(category or ""), ("architecture", "건설"))


def site_origin():
    domain = getattr(settings, "SITE_DOMAIN", "www.abchickend.com") or "www.abchickend.com"
    return f"https://{domain}"


def public_videos(kind=None):
    no_file = Q(video_file="") | Q(video_file__isnull=True)
    videos = Video.objects.filter(status="public").exclude(no_file & Q(youtube_url=""))
    if kind:
        videos = videos.filter(kind=kind)
    return videos.select_related("source_post").order_by("-created_at", "-id")


def source_article(video):
    """쇼츠를 만든 원래 글(공개된 보통 글만). AB치킨D컷 초안·비공개 글이면 None."""
    post = video.source_post
    if post is None or not post.is_published or post.post_type == "video":
        return None
    from .shorts_maker import is_cut_draft

    return None if is_cut_draft(post) else post


def published_for(post):
    """이 글의 쇼츠를 올려 둔 영상(없으면 None)."""
    if post is None or not post.pk:
        return None
    return Video.objects.filter(source_post=post, kind="shorts").order_by("-id").first()


def editor_post(video):
    """AB치킨D컷 편집기에서 고칠 때 열 글(쇼츠가 붙은 글). 없으면 None."""
    post = video.source_post
    return post if post is not None and post.shorts_video else None


def duration_text(seconds):
    seconds = int(round(float(seconds or 0)))
    if seconds <= 0:
        return ""
    return f"{seconds // 60}:{seconds % 60:02d}"


def iso_duration(seconds):
    seconds = int(round(float(seconds or 0)))
    return f"PT{seconds // 60}M{seconds % 60}S" if seconds > 0 else ""


def description_lines(video):
    return [line.strip() for line in str(video.description or "").splitlines() if line.strip()]


# ------------------------------------------------------------ 다른 곳에 올릴 글
def _tags(video, limit):
    tags = []
    for tag in video.hashtag_list:
        tag = re.sub(r"\s+", "", tag)
        if tag and tag.lower() != "shorts" and tag not in tags:
            tags.append(tag)
    return ["#" + tag for tag in tags[:limit]]


def captions(video):
    """플랫폼마다 붙여 넣을 글. 화면에서 '글 복사'로 쓴다."""
    link = site_origin() + video.get_absolute_url()
    article = source_article(video)
    more = site_origin() + article.get_absolute_url() if article else link
    lines = description_lines(video)
    body = "\n".join(lines)
    first = lines[0] if lines else ""

    yt_title = video.title.strip()
    if video.kind == "shorts" and len(yt_title) + 8 <= 100:
        yt_title += " #Shorts"
    yt_tags = (["#Shorts"] if video.kind == "shorts" else []) + _tags(video, 8)
    youtube_text = "\n\n".join(part for part in (body, f"자세한 내용: {more}", " ".join(yt_tags)) if part)

    tiktok = "\n".join(part for part in (video.title.strip(), first, " ".join(_tags(video, 5))) if part)[:2200]
    naver = "\n".join(part for part in (video.title.strip(), first, f"자세한 내용: {more}", " ".join(_tags(video, 10))) if part)

    return {
        "youtube": {
            "label": "유튜브",
            "title": yt_title[:100],
            "text": youtube_text[:5000],
            "upload_url": "https://www.youtube.com/upload",
            "hint": "휴대폰: '영상 보내기'에서 YouTube 앱을 고르세요. PC: 영상 파일을 받아 YouTube 스튜디오에 올리고 제목·설명을 붙여 넣으세요.",
        },
        "tiktok": {
            "label": "틱톡",
            "text": tiktok,
            "upload_url": "https://www.tiktok.com/upload",
            "hint": "휴대폰: '영상 보내기'에서 TikTok 앱을 고르고 설명에 붙여 넣으세요. PC: 영상 파일을 받아 TikTok 스튜디오에 올리세요.",
        },
        "naver_clip": {
            "label": "네이버 클립",
            "text": naver[:2000],
            "upload_url": "",
            "hint": "휴대폰: '영상 보내기'로 영상을 저장하거나 네이버 앱으로 보낸 뒤, 클립 만들기에서 이 글을 붙여 넣으세요.",
        },
    }


def record_share(video, platform, url):
    """다른 곳에 올린 주소를 남긴다. 빈 주소면 기록을 지운다."""
    shares = dict(video.shares or {})
    url = str(url or "").strip()[:500]
    if url:
        shares[platform] = {"url": url, "at": timezone.localtime().isoformat(timespec="seconds")}
    else:
        shares.pop(platform, None)
    video.shares = shares
    video.save(update_fields=["shares", "updated_at"])
    return shares


# ------------------------------------------------------------ 목록·플레이어에 넘길 정보
def payload(video, can_manage=False):
    group, label = group_and_label(video.category)
    article = source_article(video) if video.kind == "shorts" else None
    if video.video_url:
        source_type, source_url = "file", video.video_url
    elif video.youtube_embed_url:
        source_type, source_url = "youtube", video.youtube_embed_url
    else:
        source_type, source_url = "", ""
    data = {
        "id": video.pk,
        "title": video.title or "제목 없는 영상",
        "description": str(video.description or "")[:3000],
        "category_group": group,
        "category_label": label,
        "kind": "shorts" if video.kind == "shorts" else "video",
        "video_kind": "SHORTS" if video.kind == "shorts" else "VIDEO",
        "source_type": source_type,
        "source_url": source_url,
        "cover_url": video.cover_url,
        "created_at": timezone.localtime(video.created_at).strftime("%Y.%m.%d") if video.created_at else "",
        "views": int(video.views or 0),
        "duration": duration_text(video.duration),
        "detail_url": video.get_absolute_url(),
        "youtube_url": video.youtube_url,
        "article_url": article.get_absolute_url() if article else "",
        "article_title": article.title if article else "",
        "view_url": reverse("video_view_beacon", args=[video.pk]),
        "is_public": video.is_public,
        "can_manage": bool(can_manage),
    }
    if can_manage:
        post = editor_post(video)
        data.update({
            "edit_data_url": reverse("video_post_edit_data_api", kwargs={"pk": video.pk}),
            "update_url": reverse("video_post_update_api", kwargs={"pk": video.pk}),
            "delete_url": reverse("video_library_delete_api", kwargs={"pk": video.pk}),
            "save_url": reverse("video_save_api", args=[video.pk]),
            "share_url": reverse("video_share_api", args=[video.pk]),
            "download_url": reverse("video_download", args=[video.pk]) if video.video_url else "",
            "studio_url": reverse("video_studio") + f"?edit={video.pk}",
            "editor_url": reverse("mini_capcut_editor", args=[post.pk]) if post else "",
            "captions": captions(video),
            "shares": video.shares or {},
            "status": video.status,
        })
    return data


# ------------------------------------------------------------ 파일
def is_own_file(name):
    return bool(name) and str(name).startswith(OWN_PREFIXES)


def _still_used(name, video_pk):
    if Video.objects.exclude(pk=video_pk).filter(video_file=name).exists():
        return True
    if Video.objects.exclude(pk=video_pk).filter(thumbnail=name).exists():
        return True
    return Post.objects.filter(is_published=True).filter(video_file=name).exists()


def delete_files(names, video_pk=None):
    for name in names:
        if not is_own_file(name) or _still_used(name, video_pk):
            continue
        try:
            default_storage.delete(name)
        except OSError:
            pass


def delete_video(video):
    """영상과 우리가 만든 파일을 지운다. 예전 영상 글(비공개로 둔 것)도 같이 지운다."""
    names = [field.name for field in (video.video_file, video.thumbnail) if field and field.name]
    legacy = video.legacy_post_id
    pk = video.pk
    video.delete()
    if legacy:
        Post.objects.filter(pk=legacy, post_type="video").delete()
    delete_files(names, pk)


def link_or_copy(src_name, folder, stem, ext):
    """media 안 파일을 folder에 하드 링크로(안 되면 복사) 둔다. 새 이름(media 기준)."""
    src = os.path.join(settings.MEDIA_ROOT, src_name)
    name = f"{folder}/{stem}_{timezone.localtime():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}{ext}"
    dest = os.path.join(settings.MEDIA_ROOT, name)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        os.link(src, dest)
    except OSError:
        shutil.copyfile(src, dest)
    return name


def _ffprobe():
    found = shutil.which("ffprobe")
    if found:
        return found
    try:
        from .shorts_engine import ffmpeg_bin

        sibling = os.path.join(os.path.dirname(ffmpeg_bin()), "ffprobe")
        return sibling if os.path.exists(sibling) else ""
    except Exception:
        return ""


def probe(path):
    """(가로, 세로, 길이초). 못 읽으면 (0, 0, 0)."""
    tool = _ffprobe()
    if not tool or not path or not os.path.exists(path):
        return 0, 0, 0.0
    try:
        out = subprocess.run(
            [tool, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration",
             "-of", "json", path],
            capture_output=True, text=True, timeout=30, check=False,
        ).stdout
        data = json.loads(out or "{}")
        stream = (data.get("streams") or [{}])[0]
        return int(stream.get("width") or 0), int(stream.get("height") or 0), float((data.get("format") or {}).get("duration") or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0, 0, 0.0


def make_cover(video):
    """표지가 없으면 영상 1초 장면으로 만든다. 만들었으면 True."""
    if video.thumbnail or not video.video_file:
        return False
    try:
        from .shorts_engine import ffmpeg_bin

        src = video.video_file.path
        name = f"video_thumbnails/video_{video.pk}_{uuid.uuid4().hex[:6]}.jpg"
        dest = os.path.join(settings.MEDIA_ROOT, name)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        at = "1" if (video.duration or 0) > 2 else "0"
        subprocess.run([ffmpeg_bin(), "-y", "-v", "error", "-ss", at, "-i", src, "-frames:v", "1", "-q:v", "3", dest],
                       capture_output=True, timeout=60, check=False)
        if os.path.exists(dest) and os.path.getsize(dest) > 0:
            video.thumbnail = name
            return True
    except Exception:
        return False
    return False


def fill_from_file(video):
    """올린 영상 파일로 종류(세로면 쇼츠)·길이·표지를 채운다. 바꾼 칸 이름 목록."""
    changed = []
    try:
        path = video.video_file.path if video.video_file else ""
    except (ValueError, NotImplementedError):
        path = ""
    width, height, seconds = probe(path)
    if seconds:
        video.duration = round(seconds, 2)
        changed.append("duration")
    if width and height:
        video.kind = "shorts" if height > width else "long"
        changed.append("kind")
    if make_cover(video):
        changed.append("thumbnail")
    return changed
