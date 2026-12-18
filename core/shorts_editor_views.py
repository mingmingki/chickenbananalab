"""AB치킨D컷 편집기 — AI 쇼츠 화면: 자동으로 만든 쇼츠를 띄워 고치고, 다시 만들고, 영상 글로 올린다.

    /mini-capcut/post/<글>/                  편집기. 쇼츠가 있거나 만드는 중이면 이 화면(타임라인은 ?mode=timeline)
    /mini-capcut/post/<글>/shorts/save/      고친 대본 저장(render=true면 다시 만들기 대기열, fresh=true면 AI로 새로)
    /mini-capcut/post/<글>/shorts/status/    만드는 중인지(화면이 4초마다 묻는다)
    /mini-capcut/post/<글>/shorts/publish/   영상 글로 올리기(= 예전 '동영상 올리기'와 같은 영상 글)
    /mini-capcut/shorts/upload/              장면에 넣을 사진 올리기

공개하기:
- AB치킨D컷 초안(본문이 대본 목록)이나 이미 영상 글이면 그 글을 영상 글로 바꿔 올린다.
- 보통 글이면 원래 글은 그대로 두고, 이 쇼츠로 영상 글을 하나 따로 만든다(다시 누르면 그 영상 글을 고친다).
영상 파일은 post_videos/ 에 하드 링크로 둔다(쇼츠를 다시 만들어도 올린 글 영상이 사라지지 않고, 디스크도 안 는다).
"""

import html
import json
import os
import shutil
import uuid

from django.conf import settings
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.files.storage import default_storage
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from PIL import Image, UnidentifiedImageError

from . import shorts_edit, shorts_maker, shorts_runs
from .models import Post
from .shorts_engine import ShortsError

ACCENT = "#0aa394"
MAKING = ("queued", "processing")
METHOD_TEXT = {"gpt": "GPT 대본", "script": "AB치킨D컷 대본", "fallback": "글 문장 대본", "edited": "편집한 대본"}
UPLOAD_LIMIT = 15 * 1024 * 1024


def _staff(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser)


def staff_only(view):
    return login_required(user_passes_test(_staff)(view))


def has_shorts(post):
    return post.shorts_status == "done" and bool(post.shorts_video)


def wants_editor(post):
    """편집기를 열 때 AI 쇼츠 화면으로 띄울 글인지(쇼츠가 있거나, 만드는 중이거나, 실패했거나)."""
    return post.shorts_status in ("done", "queued", "processing", "failed")


def _public_url(post):
    domain = getattr(settings, "SITE_DOMAIN", "www.abchickend.com") or "www.abchickend.com"
    return f"https://{domain}/post/{post.pk}/"


def _published_target(post, info):
    """이 쇼츠를 올려 둔 영상 글(없으면 None)."""
    if shorts_maker.is_cut_draft(post) or post.post_type == "video":
        return post if post.video_file else None
    pk = info.get("published_post_id")
    return Post.objects.filter(pk=pk).first() if pk else None


def _made_text(info, post):
    stamp = str(info.get("made_at") or "")
    if stamp:
        return stamp.replace("T", " ")[5:16].replace("-", ".")
    if post.shorts_created_at:
        return timezone.localtime(post.shorts_created_at).strftime("%m.%d %H:%M")
    return ""


def editor_context(post):
    info = shorts_maker.made(post) if has_shorts(post) else {}
    draft = shorts_edit.load_draft(settings.BASE_DIR, post.pk)
    plan = shorts_edit.editor_state(info, draft, shorts_maker.editor_pictures(post), settings.MEDIA_ROOT, settings.MEDIA_URL)
    video = {}
    if has_shorts(post):
        duration = info.get("duration") or 0
        srt = info.get("srt")
        video = {
            "url": post.shorts_video.url,
            "cover": post.shorts_cover.url if post.shorts_cover else "",
            "srt": f"{settings.MEDIA_URL}{srt}" if srt else "",
            "duration_text": f"{duration:.0f}초" if duration else "-",
            "voice_text": "AI 목소리" if info.get("voice") else "목소리 없음",
            "method_text": METHOD_TEXT.get(info.get("method"), "자동 대본"),
            "made_text": _made_text(info, post),
        }
    target = _published_target(post, info)
    own = shorts_maker.is_cut_draft(post) or post.post_type == "video"
    if own:
        note = "이 글이 영상 글(영상 + 설명 + 장면 내용)로 바뀌어 올라가요."
        title = post.title
    else:
        note = "원래 글은 그대로 두고, 이 쇼츠로 영상 글을 따로 올려요(원래 글 링크 포함)."
        title = target.title if target else ((info.get("youtube") or {}).get("title") or post.title)
    if target:
        note += f" 지금 올라간 영상 글: {'공개' if target.is_published else '비공개'}."
        if info.get("published_video") and post.shorts_video and info.get("published_video") != post.shorts_video.name:
            note += " 영상을 다시 만들었으면 '공개하기'를 한 번 더 눌러야 올린 글 영상도 바뀌어요."
    return {
        "accent": ACCENT,
        "post": {"id": post.pk, "title": post.title, "public_url": _public_url(post), "is_published": post.is_published},
        "status": post.shorts_status,
        "error": (post.shorts_error or "")[:500],
        "video": video,
        "plan": plan,
        "limits": shorts_edit.LIMITS,
        "publish": {
            "title": title,
            "title_editable": True,
            "title_label": "영상 글 제목",
            "visibility": "public",
            "button": "영상 글로 올리기",
            "url": target.get_absolute_url() if target and target.is_published else "",
            "note": note,
            "confirm": "abchickend.com에 영상 글로 공개할까요?",
        },
        "urls": {
            "save": reverse("shorts_editor_save", args=[post.pk]),
            "status": reverse("shorts_editor_status", args=[post.pk]),
            "publish": reverse("shorts_editor_publish", args=[post.pk]),
            "upload": reverse("shorts_editor_upload"),
            "back": "/dashboard/",
            "timeline": reverse("mini_capcut_editor", args=[post.pk]) + "?mode=timeline",
        },
    }


def _json_body(request):
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


@staff_only
@require_POST
def shorts_editor_save(request, post_id):
    post = get_object_or_404(Post, pk=post_id)
    data = _json_body(request)
    if data is None:
        return JsonResponse({"ok": False, "error": "보낸 내용을 읽지 못했어요."}, status=400)
    wants_video = bool(data.get("render") or data.get("fresh"))
    if wants_video and post.shorts_status in MAKING:
        return JsonResponse({"ok": False, "error": "지금 영상을 만드는 중이에요. 다 되면 다시 눌러 주세요."}, status=409)
    if data.get("fresh"):
        shorts_edit.clear_draft(settings.BASE_DIR, post.pk)
        started = shorts_runs.queue(post)
        return JsonResponse({"ok": started, "status": "queued" if started else post.shorts_status,
                             "message": "AI가 대본부터 새로 만들어요.",
                             "error": "" if started else "만들기를 시작하지 못했어요. 잠시 뒤 다시 눌러 주세요."})
    try:
        draft = shorts_edit.clean_payload(data.get("plan"), settings.MEDIA_ROOT)
    except ShortsError as error:
        return JsonResponse({"ok": False, "error": str(error)}, status=400)
    render_now = bool(data.get("render"))
    shorts_edit.save_draft(settings.BASE_DIR, post.pk, draft, queued=render_now)
    if not render_now:
        return JsonResponse({"ok": True, "status": post.shorts_status,
                             "message": "고친 내용을 저장했어요. 영상에 넣으려면 '영상 다시 만들기'를 누르세요."})
    started = shorts_runs.queue(post)
    if not started:  # 이 사이트에는 대기열을 도는 타이머가 없다. 못 띄웠으면 그대로 알린다.
        return JsonResponse({"ok": False, "error": "만들기를 시작하지 못했어요. 고친 내용은 저장했으니 잠시 뒤 다시 눌러 주세요."})
    return JsonResponse({"ok": True, "status": "queued", "message": "고친 대본으로 다시 만들어요."})


@staff_only
def shorts_editor_status(request, post_id):
    post = get_object_or_404(Post.objects.only("pk", "shorts_status", "shorts_error"), pk=post_id)
    return JsonResponse({"ok": True, "status": post.shorts_status, "error": (post.shorts_error or "")[:500]})


def _video_content(description, scenes, article=None):
    parts = [f"<p>{html.escape(line)}</p>" for line in str(description or "").split("\n") if line.strip()]
    lines = [scene.get("narration", "") for scene in scenes or [] if scene.get("narration")]
    if lines:
        parts.append("<h2>영상 내용</h2>")
        parts.append("<ol>" + "".join(f"<li>{html.escape(line)}</li>" for line in lines) + "</ol>")
    if article is not None and article.is_published:
        parts.append(f'<p>전체 글: <a href="{html.escape(article.get_absolute_url())}">{html.escape(article.title)}</a></p>')
    return "\n".join(parts) or "<p>영상으로 정리했습니다.</p>"


def _link_or_copy(src_name, folder, stem, ext):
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


def _ours(name, folder):
    return bool(name) and str(name).startswith(f"{folder}/shorts_")


@staff_only
@require_POST
def shorts_editor_publish(request, post_id):
    post = get_object_or_404(Post, pk=post_id)
    data = _json_body(request)
    if data is None:
        return JsonResponse({"ok": False, "error": "보낸 내용을 읽지 못했어요."}, status=400)
    if not has_shorts(post):
        return JsonResponse({"ok": False, "error": "먼저 영상을 만들어 주세요."}, status=400)
    if post.shorts_status in MAKING:
        return JsonResponse({"ok": False, "error": "영상을 만드는 중이에요. 다 되면 공개해 주세요."}, status=409)
    if not os.path.exists(os.path.join(settings.MEDIA_ROOT, post.shorts_video.name)):
        return JsonResponse({"ok": False, "error": "영상 파일이 없어요. '영상 다시 만들기'를 눌러 주세요."}, status=400)
    title = " ".join(str(data.get("title") or "").split())[:200]
    if not title:
        return JsonResponse({"ok": False, "error": "영상 글 제목을 넣어 주세요."}, status=400)
    want_public = data.get("visibility") == "public"

    info = shorts_maker.made(post)
    info = shorts_edit.apply_youtube(info, data.get("youtube"), _public_url(post)) if info else {}
    youtube = info.get("youtube") or {}
    own = shorts_maker.is_cut_draft(post) or post.post_type == "video"
    target = post if own else _published_target(post, info)
    if target is None:
        target = Post(category=post.category, post_type="video", title=title, content="")

    target.post_type = "video"
    target.title = title
    target.content = _video_content(youtube.get("description"), info.get("scenes"), None if own else post)
    target.summary = ""
    target.meta_description = ""
    tags = [tag.lstrip("#") for tag in youtube.get("hashtags") or [] if tag != "#Shorts"]
    if tags:
        target.tags = ",".join(dict.fromkeys(tags))[:300]
    elif not target.tags:
        target.tags = post.tags

    old_video = target.video_file.name if target.video_file else ""
    old_thumb = target.thumbnail.name if target.thumbnail else ""
    new_video = not old_video or info.get("published_video") != post.shorts_video.name
    if new_video:
        target.video_file = _link_or_copy(post.shorts_video.name, "post_videos", f"shorts_{post.pk}", ".mp4")
    # 표지: 직접 넣은 썸네일은 그대로 두고, 없거나 예전에 쇼츠 표지로 넣은 것만 바꾼다.
    if post.shorts_cover and (not old_thumb or (new_video and _ours(old_thumb, "post_thumbnails"))):
        target.thumbnail = _link_or_copy(post.shorts_cover.name, "post_thumbnails", f"shorts_{post.pk}", ".jpg")

    if want_public and target.ai_review_passed is False:
        from .auto_post_quality import review_saved_post

        passed, note = review_saved_post(target)
        if not passed:
            return JsonResponse({"ok": False, "error": f"AI 검토를 통과하지 못해 공개하지 않았어요: {note[:200]}"})
    target.is_published = want_public
    target.save()
    for name, folder, now in ((old_video, "post_videos", target.video_file.name), (old_thumb, "post_thumbnails", target.thumbnail.name)):
        if name and name != now and _ours(name, folder):
            try:
                default_storage.delete(name)
            except OSError:
                pass

    if info:
        info.update(published_post_id=target.pk, published_video=post.shorts_video.name,
                    published_at=timezone.now().isoformat(timespec="seconds"))
        shorts_maker.save_made(post, info)
    if want_public and not target.is_published:
        return JsonResponse({"ok": False, "error": "AI 검토를 통과하지 못한 글이라 공개하지 않았어요."})
    return JsonResponse({
        "ok": True,
        "message": "영상 글로 공개했어요." if want_public else "영상 글을 비공개로 저장했어요.",
        "url": target.get_absolute_url(),
        "post_id": target.pk,
    })


@staff_only
@require_POST
def shorts_editor_upload(request):
    upload = request.FILES.get("file")
    if not upload:
        return JsonResponse({"ok": False, "error": "사진을 골라 주세요."}, status=400)
    if upload.size > UPLOAD_LIMIT:
        return JsonResponse({"ok": False, "error": "사진은 15MB까지 올릴 수 있어요."}, status=400)
    ext = (upload.name.rsplit(".", 1)[-1] if "." in upload.name else "").lower()
    if ext not in ("jpg", "jpeg", "png", "webp"):
        return JsonResponse({"ok": False, "error": "jpg·png·webp 사진만 올릴 수 있어요."}, status=400)
    try:
        with Image.open(upload) as img:
            img.verify()
        upload.seek(0)
        with Image.open(upload) as img:
            width, height = img.size
    except (UnidentifiedImageError, OSError, ValueError):
        return JsonResponse({"ok": False, "error": "사진 파일을 열지 못했어요."}, status=400)
    if min(width, height) < 280:
        return JsonResponse({"ok": False, "error": "사진이 너무 작아요(가로·세로 280px 이상)."}, status=400)
    upload.seek(0)
    name = default_storage.save(f"shorts_uploads/{timezone.localtime():%Y%m}/{uuid.uuid4().hex}.{ext}", upload)
    return JsonResponse({"ok": True, "path": name, "url": default_storage.url(name)})
