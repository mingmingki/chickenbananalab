"""ABCHICKEND CUT 웹판.

/cut/                    누구나 보는 소개 화면과 로그인
/cut/studio/             영상 편집기(로그인한 회원)
/cut/app/                맥·윈도우·휴대폰 프로그램의 로그인(core/cut_app_views.py)
/cut/voice/              AI 목소리("글을 목소리로")를 쓰는 조건
/cut/music/              AI로 만든 배경 음악을 쓰는 조건
/cut/photos/             배경 사진이 온 곳과 쓰는 조건
/cut/app.webmanifest     컴퓨터·휴대폰에 프로그램처럼 설치할 때 쓰는 정보
/cut/api/films/          편집한 내용을 저장하는 곳

영상·사진·소리 파일은 쓰는 사람의 브라우저에만 있다. 서버에는 자른 자리, 글자,
효과 같은 편집 내용(JSON)만 온다. 영상을 만드는 일도 브라우저가 한다.
"""

import hashlib
import json
import math
import re
import zlib
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import cache_control, never_cache
from django.views.decorators.http import require_safe

from .cut_app_views import app_of
from .drawing_views import file_url as drawing_file
from .program_access import access
from .program_models import CutFilm
from .social_login import shown_name

FOLDER = Path(__file__).resolve().parent / "static" / "core" / "cut"

# 다른 이름으로 불러오는 스크립트(import map). 나머지는 js/ 폴더의 파일 이름을 그대로 쓴다.
VENDOR = {
    "mediabunny": "vendor/mediabunny.js",
    "@mediabunny/aac-encoder": "vendor/aac-encoder.js",
    "@mediapipe/tasks-vision": "vendor/vision/vision.js",
}
WORKERS = {"words-worker", "voice-worker"}

# 소개 화면에 적는 개수(js/data.js의 목록 길이). 목록을 늘리면 함께 고친다.
COUNTS = {
    "titles": 50, "lines": 21, "stickers": 152, "fonts": 18, "looks": 45,
    "effects": 44, "joins": 32, "voices": 10, "boards": 35, "sounds": 42,
    "songs": 152, "templates": 21,
    "places": 92, "themes": 6, "live": 62, "photos": 505,
}

MAX_FILMS = 200
MAX_FILM = 3 * 1024 * 1024        # 편집 내용 하나(줄이기 전)
MAX_STORED = 30 * 1024 * 1024     # 한 사람이 저장하는 전체(줄인 뒤)
KEY = re.compile(r"^[0-9A-Fa-f-]{8,36}$")


# ───────────── 화면 ─────────────

def _hash(paths):
    h = hashlib.sha256()
    for path in sorted(paths):
        h.update(path.relative_to(FOLDER).as_posix().encode())
        h.update(path.read_bytes())
    return h.hexdigest()[:10]


@lru_cache(maxsize=1)
def _versions():
    """(자주 바뀌는 js·css, 거의 안 바뀌는 큰 파일)의 번호. 파일이 바뀌면 번호도 바뀐다."""
    code = [p for folder in ("js", "css", "intro") for p in (FOLDER / folder).glob("*.*")]
    pack = [p for folder in ("fonts", "stickers", "sounds", "voices", "img", "ready", "vendor") for p in (FOLDER / folder).rglob("*") if p.is_file()]
    return _hash(code), _hash(pack)


@lru_cache(maxsize=1)
def _music():
    code = (FOLDER / "js" / "songs.js").read_text(encoding="utf-8")
    return re.search(r'export const PACK="([\w-]+)"', code).group(1)


def music_url():
    """배경 음악이 있는 자리. 곡은 저장소에 없고 서버의 media/cut-music/<이름>/ 에 있다(tools/cut_music/)."""
    if settings.DEBUG:
        _music.cache_clear()
    return f"{settings.MEDIA_URL}cut-music/{_music()}/"


def versions():
    if settings.DEBUG:
        _versions.cache_clear()
    return _versions()


def import_map():
    code, pack = versions()
    names = {f"@cut/{p.stem}": f"{static('core/cut/js/' + p.name)}?v={code}"
             for p in sorted((FOLDER / "js").glob("*.js")) if p.stem not in WORKERS}
    names.update({name: f"{static('core/cut/' + path)}?v={pack}" for name, path in VENDOR.items()})
    return {"imports": names}


@require_safe
def cut_intro(request):
    studio = reverse("cut_studio")
    ended = request.user.is_authenticated and not access(request.user, "cut", using=False).allowed
    code, pack = versions()
    return render(request, "core/cut.html", {
        "studio_url": studio,
        "google_login_url": reverse("google_login") + "?" + urlencode({"next": studio}),
        "login_url": reverse("login"),
        "signup_url": reverse("signup") + "?" + urlencode({"next": studio}),
        "ended": ended,
        "counts": COUNTS,
        "music": music_url(),
        "ver": code,
        "pack": pack,
    })


@login_required
@never_cache
@require_safe
def cut_studio(request):
    if not access(request.user, "cut").allowed:
        return redirect("cut_intro")
    code, pack = versions()
    profile = getattr(request.user, "profile", None)
    return render(request, "core/cut_studio.html", {
        "import_map": json.dumps(import_map(), ensure_ascii=False),
        "style_url": f"{static('core/cut/css/studio.css')}?v={code}",
        "pack": pack,
        "conf": {
            "base": static("core/cut/"),
            "ver": code,
            "pack": pack,
            "api": reverse("cut_films"),
            "user": request.user.pk,
            "name": shown_name(request.user, getattr(profile, "nickname", "")),
            "home": reverse("cut_intro"),
            # 맥·윈도우·휴대폰 프로그램 안에서 열었으면 그 기기 이름("mac", "win", …), 브라우저면 빈 글자.
            "app": app_of(request),
            "login": reverse("login") + "?" + urlencode({"next": reverse("cut_studio")}),
            "logout": reverse("logout"),
            "csrf": get_token(request),
            # 목소리를 만드는 파일. 저장소에 없고 서버의 media/cut-voice/ 에 있다(tools/cut_voice_pack.py).
            "voice": f"{settings.MEDIA_URL}cut-voice/",
            "voiceTerms": reverse("cut_voice"),
            "music": f"{settings.MEDIA_URL}cut-music/",
            "musicTerms": reverse("cut_music"),
            # 배경 사진. 저장소에 없고 서버의 media/cut-photos/ 에 있다(tools/cut_back/).
            "photos": f"{settings.MEDIA_URL}cut-photos/",
            "photoTerms": reverse("cut_photos"),
            # 템플릿을 보여 주는 짧은 영상. 저장소에 없고 서버의 media/cut-ready/ 에 있다(tools/cut_ready/).
            "ready": f"{settings.MEDIA_URL}cut-ready/",
            # 배경 그림은 DRAWING 웹판의 입체 배경을 그대로 쓴다. *는 파일 이름이 들어갈 자리.
            "places": {"url": drawing_file("*")},
        },
    })


@require_safe
def cut_voice(request):
    """AI 목소리를 쓰는 조건. 모델의 허가(Open RAIL-M)가 쓰는 사람에게도 이 조건을 지키게 하라고 정한다."""
    return render(request, "core/cut_voice.html")


@require_safe
def cut_music(request):
    """AI로 만든 배경 음악을 쓰는 조건."""
    return render(request, "core/cut_music.html", {"songs": COUNTS["songs"]})


@lru_cache(maxsize=1)
def photo_sources():
    """배경 사진마다 이름, 찍은 사람, 원본이 있는 자리(tools/cut_back/pack.py가 만든다)."""
    return json.loads((Path(__file__).resolve().parent / "cut_photos.json").read_text(encoding="utf-8"))


@require_safe
def cut_photos(request):
    """배경 사진이 온 곳과 쓰는 조건."""
    return render(request, "core/cut_photos.html", {"photos": photo_sources(), "counts": COUNTS})


@require_safe
@cache_control(public=True, max_age=86400)
def cut_manifest(request):
    _, pack = versions()
    icon = lambda size, purpose="any": {  # noqa: E731
        "src": f"{static(f'core/cut/img/app-{size}.png')}?v={pack}", "sizes": f"{size}x{size}",
        "type": "image/png", "purpose": purpose}
    return JsonResponse({
        "id": reverse("cut_studio"),
        "name": "ABCHICKEND CUT",
        "short_name": "CUT",
        "description": "브라우저에서 바로 쓰는 영상 편집기",
        "lang": "ko",
        "start_url": reverse("cut_studio"),
        "scope": reverse("cut_intro"),
        "display": "standalone",
        "background_color": "#121215",
        "theme_color": "#1c1c21",
        "icons": [icon(192), icon(512), icon(512, "maskable")],
    }, content_type="application/manifest+json", json_dumps_params={"ensure_ascii": False})


# ───────────── 편집 내용 저장 ─────────────

def _err(message, status, **extra):
    return JsonResponse({"error": message, **extra}, status=status)


def _row(film):
    return {"id": film.key, "name": film.name, "seconds": film.seconds, "rev": film.rev, "changed": film.changed.isoformat()}


@never_cache
def cut_films(request):
    """이 사람이 만든 영상 목록."""
    if not request.user.is_authenticated:
        return _err("로그인이 필요합니다.", 401)
    if request.method != "GET":
        return _err("지원하지 않는 요청입니다.", 405)
    films = CutFilm.objects.filter(owner=request.user).defer("data")
    return JsonResponse({"films": [_row(f) for f in films]})


@never_cache
def cut_film(request, key):
    if not request.user.is_authenticated:
        return _err("로그인이 필요합니다.", 401)
    if not KEY.match(key):
        return _err("없는 영상입니다.", 404)
    film = CutFilm.objects.filter(owner=request.user, key=key)
    if request.method == "GET":
        film = film.first()
        if not film:
            return _err("없는 영상입니다.", 404)
        return JsonResponse({**_row(film), "film": zlib.decompress(bytes(film.data)).decode("utf-8")})
    if request.method == "DELETE":
        film.delete()
        return JsonResponse({"ok": True})
    if request.method == "PUT":
        return _save(request, key)
    return _err("지원하지 않는 요청입니다.", 405)


def _read(request):
    """보낸 내용을 확인한다. (값, 오류 응답) 가운데 하나를 준다."""
    big = _err("편집한 내용이 너무 커서 서버에 저장할 수 없습니다.", 413)
    try:
        if int(request.META.get("CONTENT_LENGTH") or 0) > MAX_FILM * 2:
            return None, big
        sent = json.loads(request.body)
        text, name, seconds, rev = sent["film"], sent.get("name") or "", sent.get("seconds") or 0, sent.get("rev") or 0
        if not (isinstance(text, str) and isinstance(name, str) and isinstance(json.loads(text), dict)):
            raise ValueError
        seconds, rev = float(seconds), int(rev)
        if not math.isfinite(seconds):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None, _err("저장할 내용을 읽지 못했습니다.", 400)
    raw = text.encode("utf-8", "replace")
    if len(raw) > MAX_FILM:
        return None, big
    return {"data": zlib.compress(raw, 6), "name": name.strip()[:80], "seconds": max(0.0, min(seconds, 1e6)), "rev": rev}, None


def _save(request, key):
    if not access(request.user, "cut").allowed:
        return _err("무료로 쓰는 기간이 끝났습니다.", 402)
    sent, error = _read(request)
    if error:
        return error
    now, rev = timezone.now(), sent.pop("rev")
    sent["size"] = len(sent["data"])
    mine = CutFilm.objects.filter(owner=request.user)
    other = mine.exclude(key=key).aggregate(n=Sum("size"))["n"] or 0
    if other + sent["size"] > MAX_STORED:
        return _err("저장할 수 있는 양을 넘었습니다. 쓰지 않는 영상을 지워 주세요.", 413)
    for _ in range(3):
        film = mine.filter(key=key).defer("data").first()
        if film is None:
            if mine.count() >= MAX_FILMS:
                return _err(f"영상은 {MAX_FILMS}개까지 저장할 수 있습니다. 쓰지 않는 영상을 지워 주세요.", 429)
            try:
                with transaction.atomic():
                    film = CutFilm.objects.create(owner=request.user, key=key, rev=max(0, rev) + 1, changed=now, **sent)
            except IntegrityError:
                continue
            return JsonResponse({"rev": film.rev, "changed": film.changed.isoformat()})
        # 다른 기기가 먼저 고쳤으면 덮어쓰지 않고 알린다. rev -1 은 "그래도 이 기기 것으로".
        if rev not in (-1, film.rev):
            return _err("다른 기기에서도 고쳤습니다.", 409, rev=film.rev, changed=film.changed.isoformat())
        if mine.filter(pk=film.pk, rev=film.rev).update(rev=F("rev") + 1, changed=now, **sent):
            return JsonResponse({"rev": film.rev + 1, "changed": now.isoformat()})
    return _err("잠시 뒤에 다시 저장해 주세요.", 503)
