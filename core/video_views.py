"""영상 화면 — 글과 따로 관리하는 영상(쇼츠·가로 영상).

공개 화면
    /shorts/                 쇼츠 전체 화면(유튜브 쇼츠처럼 위아래로 넘긴다)
    /shorts/<번호>/          그 쇼츠부터 보는 전체 화면(공유 주소)
    /videos/                 영상 모음(쇼츠 줄 + 가로 영상)
    /videos/<번호>/          가로 영상 보기
    /api/videos/             영상 목록(홈 동영상 칸·쇼츠 플레이어가 쓴다)
    /api/videos/<번호>/view/ 재생 수 세기

관리(직원만)
    /dashboard/videos/       영상 관리: 쇼츠 만들기 → AB치킨D컷에서 고치기 → 올리기, 공개·비공개, 수정, 삭제,
                             유튜브·틱톡·네이버 클립에 올릴 글과 영상 보내기
"""

import json
import os
import re

from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import F, Q
from django.http import FileResponse, Http404, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import videos as video_tools
from .models import Post, Video

VIDEO_EXTS = (".mp4", ".webm", ".ogg", ".mov", ".m4v")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif")
VIDEO_LIMIT = 500 * 1024 * 1024
IMAGE_LIMIT = 15 * 1024 * 1024
MAKING = ("queued", "processing")


def _staff(user):
    return bool(user.is_authenticated and (user.is_staff or user.is_superuser))


def staff_only(view):
    return login_required(user_passes_test(_staff)(view))


def _internal(user):
    from .views import is_internal_user

    return is_internal_user(user)


def _decorate(items):
    """템플릿용: 분류 이름·길이 글자."""
    for video in items:
        video.group, video.label = video_tools.group_and_label(video.category)
        video.length = video_tools.duration_text(video.duration)
    return items


def _visible_or_404(request, pk):
    video = get_object_or_404(Video.objects.select_related("source_post"), pk=pk)
    if not video.is_public and not _staff(request.user):
        raise Http404("없는 영상입니다.")
    return video


# ------------------------------------------------------------ 공개 화면
def _shorts_page(request, current, others):
    staff = _staff(request.user)
    videos = ([current] if current is not None else []) + list(others)
    items = [video_tools.payload(video, staff) for video in videos if video.video_url]
    context = {
        "video": current,
        "items": items,
        "staff": staff,
        "origin": video_tools.site_origin(),
    }
    if current is not None:
        lines = video_tools.description_lines(current)
        context.update({
            "summary": (lines[0] if lines else current.title)[:155],
            "iso_duration": video_tools.iso_duration(current.duration),
            "article": video_tools.source_article(current),
        })
    return render(request, "core/shorts_page.html", context)


def shorts_feed(request):
    return _shorts_page(request, None, video_tools.public_videos("shorts")[:60])


def shorts_watch(request, pk):
    video = _visible_or_404(request, pk)
    if video.kind != "shorts":
        return redirect(video.get_absolute_url())
    others = video_tools.public_videos("shorts").exclude(pk=video.pk)[:60]
    return _shorts_page(request, video, others)


def video_home(request):
    shorts = _decorate(list(video_tools.public_videos("shorts")[:30]))
    longs = _decorate(list(video_tools.public_videos("long")[:30]))
    return render(request, "core/videos.html", {"shorts": shorts, "longs": longs, "staff": _staff(request.user)})


def video_watch(request, pk):
    video = _visible_or_404(request, pk)
    if video.kind == "shorts":
        return redirect(video.get_absolute_url())
    if video.is_public and not _internal(request.user):
        Video.objects.filter(pk=video.pk).update(views=F("views") + 1)
        video.views += 1
    _decorate([video])
    lines = video_tools.description_lines(video)
    return render(request, "core/video_watch.html", {
        "video": video,
        "item": video_tools.payload(video, _staff(request.user)),
        "lines": lines,
        "summary": (lines[0] if lines else video.title)[:155],
        "iso_duration": video_tools.iso_duration(video.duration),
        "more": _decorate(list(video_tools.public_videos("long").exclude(pk=video.pk)[:8])),
        "shorts": _decorate(list(video_tools.public_videos("shorts")[:12])),
        "origin": video_tools.site_origin(),
        "staff": _staff(request.user),
    })


@csrf_exempt
@require_POST
def video_view_beacon(request, pk):
    """쇼츠 화면이 한 편을 2초 넘게 틀면 부른다(같은 화면에서 한 편에 한 번)."""
    if not _internal(request.user):
        Video.objects.filter(pk=pk, status="public").update(views=F("views") + 1)
    return JsonResponse({"ok": True})


@require_GET
def video_library_api(request):
    """영상 목록. kind(shorts|video|all)·category·q·id로 좁힌다. 직원은 id로 비공개 영상도 받는다."""
    staff = _staff(request.user)
    videos = video_tools.public_videos()
    requested = str(request.GET.get("id", "") or "").strip()
    if requested.isdigit():
        videos = (Video.objects.select_related("source_post") if staff else videos).filter(pk=int(requested))
    query = " ".join(str(request.GET.get("q", "") or "").split())[:100]
    if query:
        videos = videos.filter(Q(title__icontains=query) | Q(description__icontains=query) | Q(hashtags__icontains=query))
    kind = str(request.GET.get("kind", "all") or "all").strip().lower()
    if kind == "shorts":
        videos = videos.filter(kind="shorts")
    elif kind == "video":
        videos = videos.filter(kind="long")
    else:
        kind = "all"
    category = str(request.GET.get("category", "all") or "all").strip()
    items = []
    for video in videos[:200]:
        item = video_tools.payload(video, staff)
        if category != "all" and item["category_group"] != category:
            continue
        if item["source_url"]:
            items.append(item)
    return JsonResponse({"ok": True, "items": items, "count": len(items), "kind": kind, "can_upload": staff})


# ------------------------------------------------------------ 관리 화면
def _made_not_published():
    """쇼츠를 다 만들었지만 아직 영상으로 올리지 않은 글."""
    posts = (
        Post.objects.filter(shorts_status="done")
        .exclude(Q(shorts_video="") | Q(shorts_video__isnull=True))
        .exclude(made_videos__kind="shorts")
        .order_by("-shorts_created_at", "-id")
    )
    return list(posts[:30])


@staff_only
def video_studio(request):
    from .shorts_maker import CUT_SCRIPT_MARK

    status = request.GET.get("status", "")
    videos = Video.objects.select_related("source_post").order_by("-created_at", "-id")
    counts = {
        "all": videos.count(),
        "public": videos.filter(status="public").count(),
        "private": videos.filter(status="private").count(),
        "shorts": videos.filter(kind="shorts").count(),
        "long": videos.filter(kind="long").count(),
    }
    if status in ("public", "private"):
        videos = videos.filter(status=status)
    elif status in ("shorts", "long"):
        videos = videos.filter(kind=status)
    else:
        status = ""
    videos = _decorate(list(videos[:200]))
    items = {video.pk: video_tools.payload(video, True) for video in videos}

    query = " ".join(str(request.GET.get("q", "") or "").split())[:100]
    articles = (
        Post.objects.filter(is_published=True)
        .exclude(post_type="video")
        .exclude(content__contains=CUT_SCRIPT_MARK)
        .only("id", "title", "category", "created_at", "shorts_status", "shorts_video", "thumbnail")
        .order_by("-created_at", "-id")
    )
    if query:
        articles = articles.filter(Q(title__icontains=query) | Q(tags__icontains=query))
    making = list(Post.objects.filter(shorts_status__in=MAKING).only("id", "title", "shorts_status").order_by("-id")[:20])
    failed = list(
        Post.objects.filter(shorts_status="failed", is_published=True)
        .only("id", "title", "shorts_error").order_by("-id")[:10]
    )
    from . import shorts_presenter

    presenter, _reason = shorts_presenter.from_env()  # 켜졌는지만 본다(키 값은 쓰지 않음)
    return render(request, "core/video_studio.html", {
        "presenter_on": presenter is not None,
        "videos": videos,
        "items": items,
        "counts": counts,
        "status": status,
        "query": query,
        "articles": list(articles[:12]),
        "made": _made_not_published(),
        "making": making,
        "failed": failed,
        "category_choices": [(key, label) for key, (_group, label) in video_tools.GROUPS.items() if key != "tech"],
        "edit_id": request.GET.get("edit", ""),
        "saved_id": request.GET.get("saved", ""),
    })


def _json_body(request):
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


@staff_only
@require_POST
def studio_make(request):
    """글 하나로 쇼츠 만들기를 대기열에 넣는다(1~3분). 다 되면 AB치킨D컷 편집기에서 고치고 올린다."""
    from . import shorts_edit, shorts_runs
    from django.conf import settings

    data = _json_body(request) or request.POST
    try:
        post = Post.objects.get(pk=int(data.get("post_id") or 0))
    except (Post.DoesNotExist, TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "글을 찾지 못했어요."}, status=404)
    editor = reverse("mini_capcut_editor", args=[post.pk])
    if post.shorts_status in MAKING:
        return JsonResponse({"ok": True, "status": post.shorts_status, "message": "이미 만드는 중이에요.", "editor_url": editor})
    shorts_edit.clear_draft(settings.BASE_DIR, post.pk)
    started = shorts_runs.queue(post)
    if not started:
        return JsonResponse({"ok": False, "error": "만들기를 시작하지 못했어요. 잠시 뒤 다시 눌러 주세요."})
    return JsonResponse({"ok": True, "status": "queued", "message": "쇼츠를 만들기 시작했어요(1~3분).", "editor_url": editor})


@staff_only
@require_GET
def studio_status(request):
    ids = [int(x) for x in str(request.GET.get("ids", "")).split(",") if x.strip().isdigit()][:30]
    rows = Post.objects.filter(pk__in=ids).values("id", "shorts_status", "shorts_error")
    return JsonResponse({"ok": True, "items": [
        {"id": row["id"], "status": row["shorts_status"], "error": (row["shorts_error"] or "")[:300]} for row in rows
    ]})


def _set_status(video, status):
    if status not in ("public", "private"):
        return
    video.status = status
    if status == "public" and not video.published_at:
        video.published_at = timezone.now()


@staff_only
@require_POST
def video_save_api(request, pk):
    """영상 관리에서 고친 제목·설명·해시태그·분류·공개 상태를 저장한다(보낸 칸만)."""
    video = get_object_or_404(Video, pk=pk)
    data = _json_body(request)
    if data is None:
        return JsonResponse({"ok": False, "error": "보낸 내용을 읽지 못했어요."}, status=400)
    if "title" in data:
        title = " ".join(str(data.get("title") or "").split())[:200]
        if not title:
            return JsonResponse({"ok": False, "error": "제목을 넣어 주세요."}, status=400)
        video.title = title
    if "description" in data:
        video.description = str(data.get("description") or "").strip()[:5000]
    if "hashtags" in data:
        tags = [tag.lstrip("#") for tag in re.split(r"[,\s]+", str(data.get("hashtags") or "")) if tag.strip("#")]
        video.hashtags = ",".join(dict.fromkeys(tags))[:300]
    if "category" in data and str(data.get("category") or "") in video_tools.GROUPS:
        video.category = str(data.get("category"))
    if "kind" in data and data.get("kind") in ("shorts", "long"):
        video.kind = data.get("kind")
    if "status" in data:
        _set_status(video, data.get("status"))
    video.save()
    return JsonResponse({"ok": True, "item": video_tools.payload(video, True)})


@staff_only
@require_POST
def video_share_api(request, pk):
    video = get_object_or_404(Video, pk=pk)
    data = _json_body(request)
    if data is None or data.get("platform") not in video_tools.PLATFORMS:
        return JsonResponse({"ok": False, "error": "어디에 올렸는지 알 수 없어요."}, status=400)
    url = str(data.get("url") or "").strip()
    if url and not re.match(r"^https?://", url):
        return JsonResponse({"ok": False, "error": "올린 영상 주소(https://...)를 붙여 넣어 주세요."}, status=400)
    shares = video_tools.record_share(video, data["platform"], url)
    return JsonResponse({"ok": True, "shares": shares})


@staff_only
def video_download(request, pk):
    video = get_object_or_404(Video, pk=pk)
    try:
        path = video.video_file.path if video.video_file else ""
    except (ValueError, NotImplementedError):
        path = ""
    if not path or not os.path.exists(path):
        raise Http404("영상 파일이 없습니다.")
    stem = re.sub(r"[\\/:*?\"<>|\n\r\t]+", " ", video.title).strip()[:60] or f"abchickend_{video.pk}"
    ext = os.path.splitext(path)[1] or ".mp4"
    return FileResponse(open(path, "rb"), as_attachment=True, filename=f"{stem}{ext}")


@staff_only
@require_POST
def video_library_delete_api(request, pk):
    video = get_object_or_404(Video, pk=pk)
    video_tools.delete_video(video)
    return JsonResponse({"ok": True, "id": pk})


# ------------------------------------------------------------ 예전 '동영상 올리기' 창(base.html)과 같은 칸
def _form_error(message, status=400):
    return JsonResponse({"ok": False, "error": message}, status=status)


def _check_upload(upload, exts, limit, what):
    if not upload:
        return ""
    ext = os.path.splitext(upload.name or "")[1].lower()
    if ext not in exts:
        return f"{what} 파일 형식을 확인해 주세요({', '.join(e.lstrip('.') for e in exts)})."
    if upload.size > limit:
        return f"{what} 파일이 너무 커요({limit // (1024 * 1024)}MB까지)."
    if exts is IMAGE_EXTS:
        try:
            from PIL import Image

            with Image.open(upload) as image:
                image.verify()
        except Exception:
            return f"{what} 파일을 열지 못했어요."
        finally:
            upload.seek(0)
    return ""


def _apply_form(video, request, creating):
    post = request.POST
    title = " ".join(str(post.get("title") or "").split())[:200]
    if not title:
        return "제목을 넣어 주세요."
    upload = request.FILES.get("video_file")
    thumb = request.FILES.get("thumbnail")
    youtube = str(post.get("youtube_url") or "").strip()[:500]
    error = _check_upload(upload, VIDEO_EXTS, VIDEO_LIMIT, "영상") or _check_upload(thumb, IMAGE_EXTS, IMAGE_LIMIT, "썸네일")
    if error:
        return error
    if youtube and not re.match(r"^https?://", youtube):
        return "유튜브 주소를 확인해 주세요."
    if creating and not upload and not youtube:
        return "영상 파일이나 유튜브 주소를 넣어 주세요."
    video.title = title
    video.description = str(post.get("content") or "").strip()[:5000]
    tags = [tag.lstrip("#") for tag in re.split(r"[,\s]+", str(post.get("tags") or "")) if tag.strip("#")]
    video.hashtags = ",".join(dict.fromkeys(tags))[:300]
    if str(post.get("category") or "") in video_tools.GROUPS:
        video.category = str(post.get("category"))
    _set_status(video, "public" if post.get("is_published") else "private")
    if upload:
        video.youtube_url = ""  # 파일을 올리면 파일로 튼다
    elif youtube:
        video.youtube_url = youtube
    return ""


def _save_files(video, request):
    old = [field.name for field in (video.video_file, video.thumbnail) if field and field.name]
    upload = request.FILES.get("video_file")
    thumb = request.FILES.get("thumbnail")
    if upload:
        video.video_file = upload
    if thumb:
        video.thumbnail = thumb
    if upload and not thumb and video.thumbnail and video_tools.is_own_file(video.thumbnail.name) and "video_thumbnails/video_" in video.thumbnail.name:
        video.thumbnail = None  # 예전 영상에서 뽑은 표지는 새 영상으로 다시 뽑는다
    if not upload and not video.video_file and video.youtube_url:
        video.kind = "shorts" if "/shorts/" in video.youtube_url else "long"
    video.save()
    if upload:
        changed = video_tools.fill_from_file(video)
        if changed:
            video.save()
    now = [field.name for field in (video.video_file, video.thumbnail) if field and field.name]
    video_tools.delete_files([name for name in old if name not in now], video.pk)


def _after_save_url(request, video):
    referer = str(request.META.get("HTTP_REFERER") or "")
    if "/dashboard/videos/" in referer:
        return reverse("video_studio") + f"?saved={video.pk}"
    return video.get_absolute_url()


@staff_only
@require_POST
def video_post_upload(request):
    """'동영상 올리기' 창: 영상 파일(또는 유튜브 주소)로 영상을 하나 만든다. 세로 영상이면 쇼츠가 된다."""
    video = Video(kind="long")
    error = _apply_form(video, request, creating=True)
    if error:
        return _form_error(error)
    _save_files(video, request)
    return JsonResponse({"ok": True, "post_id": video.pk, "video_id": video.pk, "redirect_url": _after_save_url(request, video)})


@staff_only
def video_post_edit_data_api(request, pk):
    video = get_object_or_404(Video, pk=pk)
    return JsonResponse({
        "ok": True,
        "id": video.pk,
        "title": video.title,
        "category": video.category,
        "content": video.description,
        "tags": ", ".join(video.hashtag_list),
        "is_published": video.is_public,
        "source_type": "file" if video.video_url else ("youtube" if video.youtube_url else "file"),
        "video_url": video.video_url,
        "youtube_url": video.youtube_url,
        "thumbnail_url": video.cover_url,
        "csrf_token": get_token(request),
    })


@staff_only
@require_POST
def video_post_update_api(request, pk):
    video = get_object_or_404(Video, pk=pk)
    error = _apply_form(video, request, creating=False)
    if error:
        return _form_error(error)
    _save_files(video, request)
    url = _after_save_url(request, video)
    if request.headers.get("X-Requested-With") != "XMLHttpRequest":
        return redirect(url)
    return JsonResponse({"ok": True, "post_id": video.pk, "video_id": video.pk, "redirect_url": url})
