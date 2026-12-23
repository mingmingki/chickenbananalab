"""목록·카드에 쓰는 작은 사진(WebP)을 만들고 주소를 돌려준다.

2026-12-23 첫 화면이 사진만 약 4MB(썸네일 1장 150KB 안팎, PNG 1장 1.7MB)를 받던 것을 줄인다.
원본은 그대로 두고(검색·공유 미리보기, 네이버 복사용) media/small/<폭>/<원본 이름>.webp 를 따로 만든다.
작은 사진이 없거나 원본보다 오래됐으면 원본 주소를 그대로 쓰므로 화면이 깨지지 않는다.
"""
import logging
import os
from urllib.parse import quote, unquote

from django.conf import settings

logger = logging.getLogger(__name__)

CARD = 800  # 목록·카드(휴대폰 2배 화면 기준)
MAIN = 1280  # 글 화면 맨 위 큰 사진
QUALITY = 80
SMALL_DIR = "small"
SOURCE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _media_root():
    return str(settings.MEDIA_ROOT)


def media_name(value):
    """FieldFile 또는 /media/… 주소 → 저장소 안 이름. 우리 media가 아니면 None."""
    if not value:
        return None
    name = getattr(value, "name", None)
    if name is not None:
        return name or None
    url = str(value)
    media_url = settings.MEDIA_URL or "/media/"
    if url.startswith(media_url):
        return unquote(url[len(media_url):].split("?", 1)[0]) or None
    return None


def small_name(name, width):
    return f"{SMALL_DIR}/{int(width)}/{name}.webp"


def _path(name):
    return os.path.join(_media_root(), name)


def _fresh(source_path, small_path):
    try:
        return os.path.getmtime(small_path) >= os.path.getmtime(source_path)
    except OSError:
        return False


def make_small(name, width):
    """작은 사진을 만든다. 만들었거나 이미 있으면 True, 쓸 수 없으면 False."""
    if not name or name.startswith(SMALL_DIR + "/"):
        return False
    if os.path.splitext(name)[1].lower() not in SOURCE_EXTS:
        return False
    source = _path(name)
    target = _path(small_name(name, width))
    if not os.path.isfile(source):
        return False
    if _fresh(source, target):
        return True
    try:
        from PIL import Image, ImageOps

        with Image.open(source) as image:
            image = ImageOps.exif_transpose(image)
            if image.mode in ("RGBA", "LA", "P"):
                image = image.convert("RGBA")
                background = Image.new("RGB", image.size, (255, 255, 255))
                background.paste(image, mask=image.split()[-1])
                image = background
            elif image.mode != "RGB":
                image = image.convert("RGB")
            if image.width > width:
                height = max(1, round(image.height * width / image.width))
                image = image.resize((int(width), height), Image.LANCZOS)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            temp = target + ".tmp"
            image.save(temp, "WEBP", quality=QUALITY, method=4)
        if os.path.getsize(temp) >= os.path.getsize(source):
            os.remove(temp)  # 원본이 이미 더 작으면 원본을 쓴다.
            return False
        os.replace(temp, target)
        return True
    except Exception as exc:  # 사진이 아니거나 깨진 파일: 원본을 그대로 쓴다
        logger.warning("작은 사진을 만들지 못했습니다: %s (%s)", name, exc)
        try:
            os.remove(target + ".tmp")
        except OSError:
            pass
        return False


def small_url(value, width=CARD):
    """작은 사진이 준비돼 있으면 그 주소, 아니면 원래 주소."""
    if not value:
        return ""
    name = media_name(value)
    original = getattr(value, "url", None) if hasattr(value, "name") else str(value)
    if not name:
        return original or ""
    target = small_name(name, width)
    if _fresh(_path(name), _path(target)):
        return (settings.MEDIA_URL or "/media/") + quote(target)
    return original or ""


def make_for_post(post):
    """글 썸네일의 카드용·큰 사진을 만든다(저장할 때 부른다)."""
    name = media_name(getattr(post, "thumbnail", None))
    if not name:
        return
    make_small(name, CARD)
    make_small(name, MAIN)
    cover = media_name(getattr(post, "shorts_cover", None))
    if cover:
        make_small(cover, CARD)


def make_for_video(video):
    name = media_name(getattr(video, "thumbnail", None))
    if name:
        make_small(name, CARD)


def on_post_saved(sender, instance, update_fields=None, **kwargs):
    """조회수만 바뀐 저장(update_fields=["views"])에는 아무것도 하지 않는다."""
    if update_fields is not None and not ({"thumbnail", "shorts_cover"} & set(update_fields)):
        return
    make_for_post(instance)


def on_video_saved(sender, instance, update_fields=None, **kwargs):
    if update_fields is not None and "thumbnail" not in set(update_fields):
        return
    make_for_video(instance)
