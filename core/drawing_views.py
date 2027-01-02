"""ABCHICKEND DRAWING 웹판.

/drawing/      누구나 보는 소개 화면
/drawing/app/  그림판(로그인한 회원). 그림은 쓰는 사람의 브라우저에만 저장되고
               서버로 오지 않는다. 그래서 여기에는 저장이나 올리기 주소가 없다.
"""

from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

# 정적 파일을 고치면 올린다(브라우저가 새 파일을 받게 하는 번호).
VERSION = "20270102-1"

# 그림판이 읽는 스크립트. 순서가 중요하다(뒤 파일이 앞 파일을 쓴다).
SCRIPTS = (
    "words", "ui", "shaders", "engine", "brush", "pour", "forms", "psd",
    "store", "easel", "stack", "lines", "reel", "tween", "view", "panels", "layerview", "flats",
    "linetool", "places", "stager", "place",
    "placeview", "figures", "show", "cast", "actview", "film", "reelview", "dolls",
    "doll", "dollview", "comic", "cuts", "comicview", "toon", "toonview",
    "samples", "lesson", "refer", "app",
)
FONTS = ("jua", "dohyeon", "blackhan", "gaegu", "pen", "brush")


def file_url(name):
    return f"{static('core/drawing/' + name)}?v={VERSION}"


@require_safe
def drawing_intro(request):
    start_url = reverse("drawing_app")
    return render(request, "core/drawing_intro.html", {
        "drawing_version": VERSION,
        "start_url": start_url,
        "google_login_url": reverse("google_login") + "?" + urlencode({"next": start_url}),
    })


@login_required
@never_cache
@require_safe
def drawing_app(request):
    return render(request, "core/drawing.html", {
        "style_url": file_url("drawing.css"),
        "script_urls": [file_url(f"{name}.js") for name in SCRIPTS],
        "drawing_files": {
            "pour": file_url("pour.js"),
            "fonts": {name: file_url(f"fonts/{name}.woff2") for name in FONTS},
            # 입체 배경: 장소를 짓는 일꾼, 장소의 모양, 간판 글자, 작은 그림(*은 장소 이름)
            "scenes": {
                "worker": file_url("place-worker.js"),
                "places": file_url("places/places.bin"),
                "signs": file_url("places/signs.json"),
                "thumbs": file_url("places/*.webp"),
            },
            # 자세 인형과 3D 사물: 모양과 관절 계산, 자세와 사물의 작은 그림(*은 묶음 이름)
            "dolls": {
                "dolls": file_url("dolls/dolls.bin"),
                "pictures": file_url("dolls/*.webp"),
            },
            # 첫 화면의 예시: 작업 파일과 작은 그림(*은 예시 이름)
            "samples": {
                "files": file_url("samples/*"),
                "pictures": file_url("samples/*.webp"),
            },
            # 움직임: 인물을 그리고 관절을 움직이는 일꾼, GIF를 쓰는 일꾼,
            # 영상 파일을 쓰는 것(CUT과 같이 쓴다)
            "figures": {
                "worker": file_url("figure-worker.js"),
                "figures": file_url("figures/figures.bin"),
                "gif": file_url("film-worker.js"),
                "film": f"{static('core/cut/vendor/mediabunny.js')}?v={VERSION}",
            },
        },
    })
