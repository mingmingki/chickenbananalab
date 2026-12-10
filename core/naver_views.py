"""네이버 블로그용 복사에 쓰는 관리자 전용 API."""

import hashlib
from io import BytesIO

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST
from PIL import Image

from .models import Post

THUMB_DIR = "naver_thumbnails"
THUMB_MAX_BYTES = 20 * 1024 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _is_admin(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser)


def _fail(message, status=400):
    return JsonResponse({"ok": False, "error": message}, status=status)


@require_POST
def post_naver_thumbnail(request, pk):
    """화면에서 그린 '글자 넣은 썸네일' PNG 를 저장하고 공개 주소를 돌려준다.

    네이버 편집기는 붙여넣은 사진을 주소로 가져가므로, 클립보드 HTML 에 넣을 주소가 필요하다.
    글마다 최신 그림 하나만 남긴다(내용이 같으면 같은 파일 이름).
    """
    if not _is_admin(request.user):
        return _fail("관리자만 쓸 수 있습니다.", status=403)
    post = get_object_or_404(Post, pk=pk)

    upload = request.FILES.get("image")
    if not upload:
        return _fail("썸네일 그림이 없습니다.")
    if upload.size > THUMB_MAX_BYTES:
        return _fail("썸네일 그림이 너무 큽니다.")
    data = upload.read()
    if not data.startswith(PNG_SIGNATURE):
        return _fail("PNG 그림만 받을 수 있습니다.")
    try:
        with Image.open(BytesIO(data)) as image:
            image.verify()
    except Exception:
        return _fail("그림을 읽지 못했습니다.")

    prefix = f"post-{post.pk}-"
    name = f"{THUMB_DIR}/{prefix}{hashlib.sha256(data).hexdigest()[:16]}.png"
    try:
        _, files = default_storage.listdir(THUMB_DIR)
    except FileNotFoundError:
        files = []
    for old in files:
        if old.startswith(prefix) and f"{THUMB_DIR}/{old}" != name:
            default_storage.delete(f"{THUMB_DIR}/{old}")
    if not default_storage.exists(name):
        name = default_storage.save(name, ContentFile(data))

    url = default_storage.url(name)
    if url.startswith("/"):
        url = "https://" + settings.SITE_DOMAIN + url
    return JsonResponse({"ok": True, "url": url})
