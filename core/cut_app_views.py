"""맥·윈도우·휴대폰 프로그램(ABCHICKEND CUT)의 로그인.

프로그램 안에는 로그인 창을 두지 않는다. Google이 프로그램 속 창의 로그인을 막고,
비밀번호를 프로그램이 보게 되는 것도 좋지 않기 때문이다. 순서는 이렇다(RFC 8252, PKCE).

1. 프로그램이 비밀 글자(verifier)를 만들고, 그 SHA-256 값(challenge)만 들고
   평소 쓰는 브라우저로 /cut/app/ 을 연다.
2. 브라우저에서 로그인하고 "계속하기"를 누르면 한 번만 쓰는 표(code)를 만들어
   프로그램으로 돌려보낸다. abchickendcut://login 또는 http://127.0.0.1:<port>/login
3. 프로그램이 표와 비밀 글자를 /cut/app/enter/ 에 보내면 로그인(세션 쿠키)을 받는다.
   표를 가로채도 비밀 글자가 없으면 쓸 수 없다.
"""

import base64
import hashlib
import hmac
import json
import re
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib.auth import login
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST, require_http_methods

from .program_access import access
from .program_models import AppTicket

PROGRAM = "cut"
SCHEME = "abchickendcut"
DEVICES = {"mac": "맥 프로그램", "win": "윈도우 프로그램", "iphone": "아이폰 앱", "ipad": "아이패드 앱", "android": "안드로이드 앱"}
LIFE = timedelta(minutes=5)          # 표를 쓸 수 있는 시간
STAY = 180 * 86400                   # 프로그램의 로그인이 이어지는 시간(초). 쓸 때마다 다시 센다
STAY_STAFF = 30 * 86400              # 관리자 아이디는 짧게
CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}")
STATE = re.compile(r"[A-Za-z0-9_-]{16,64}")
VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")


def _sha(text):
    return hashlib.sha256(text.encode()).digest()


def _stay(user):
    return STAY_STAFF if user.is_staff else STAY


def app_of(request):
    """이 로그인이 프로그램의 것이면 기기 이름. 쓸 때마다 로그인 기간을 다시 센다."""
    device = request.session.get("cut_app", "")
    if device:
        request.session.set_expiry(_stay(request.user))
    return device


def _asked(request):
    """프로그램이 보낸 값. 하나라도 이상하면 None."""
    q = request.GET
    device, challenge, state, port = (q.get(k, "") for k in ("device", "challenge", "state", "port"))
    if device not in DEVICES or not CHALLENGE.fullmatch(challenge) or not STATE.fullmatch(state):
        return None
    if port and not (re.fullmatch(r"[0-9]{4,5}", port) and 1024 <= int(port) <= 65535):
        return None
    return {"device": device, "challenge": challenge, "state": state, "port": port}


def _page(request, status=200, **more):
    from .cut_views import versions  # 서로 불러오므로 여기에서
    code, pack = versions()
    return render(request, "core/cut_app.html", {"ver": code, "pack": pack, **more}, status=status)


def _go(url):
    # HttpResponseRedirect는 http(s)와 ftp로만 보낸다.
    response = HttpResponse(status=302)
    response["Location"] = url
    return response


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def cut_app_login(request):
    if request.method != "POST" and "done" in request.GET:
        return _page(request, done=True)
    asked = _asked(request)
    if asked is None:
        return _page(request, 400, wrong=True)
    here = request.get_full_path()
    user = request.user
    allowed = user.is_authenticated and access(user, PROGRAM, using=False).allowed
    if request.method == "POST" and allowed:
        now, code = timezone.now(), secrets.token_urlsafe(32)
        AppTicket.objects.filter(made__lt=now - LIFE).delete()
        AppTicket.objects.create(user=user, program=PROGRAM, device=asked["device"], code=_sha(code).hex(),
                                 challenge=asked["challenge"], made=now)
        back = f"http://127.0.0.1:{asked['port']}/login" if asked["port"] else f"{SCHEME}://login"
        response = _go(back + "?" + urlencode({"code": code, "state": asked["state"]}))
        response["Referrer-Policy"] = "no-referrer"
        return response
    return _page(
        request,
        device=DEVICES[asked["device"]],
        ended=user.is_authenticated and not allowed,
        here=here,
        google_login_url=reverse("google_login") + "?" + urlencode({"next": here}),
        login_url=reverse("login"),
        signup_url=reverse("signup") + "?" + urlencode({"next": here}),
        logout_url=reverse("logout"),
    )


@csrf_exempt  # 브라우저가 아니라 프로그램이 부른다. 아래 머리글을 요구하므로 다른 사이트의 양식으로는 부를 수 없다.
@never_cache
@require_POST
def cut_app_enter(request):
    wrong = JsonResponse({"error": "로그인하지 못했습니다. 다시 로그인해 주세요."}, status=400)
    if request.headers.get("X-ABCHICKEND-App") != PROGRAM:
        return wrong
    try:
        sent = json.loads(request.body[:4096])
        code, verifier = sent["code"], sent["verifier"]
        if not (isinstance(code, str) and isinstance(verifier, str) and VERIFIER.fullmatch(verifier)):
            return wrong
    except (ValueError, KeyError, TypeError):
        return wrong
    ticket = AppTicket.objects.filter(
        code=_sha(code).hex(), program=PROGRAM, made__gte=timezone.now() - LIFE).select_related("user").first()
    # 지운 사람만 쓴다. 같은 표가 두 번 오면 한 번만 통한다.
    if ticket is None or not AppTicket.objects.filter(pk=ticket.pk).delete()[0]:
        return wrong
    answer = base64.urlsafe_b64encode(_sha(verifier)).rstrip(b"=").decode()
    if not hmac.compare_digest(answer, ticket.challenge) or not ticket.user.is_active:
        return wrong
    login(request, ticket.user, backend="django.contrib.auth.backends.ModelBackend")
    request.session["cut_app"] = ticket.device
    request.session.set_expiry(_stay(ticket.user))
    profile = getattr(ticket.user, "profile", None)
    return JsonResponse({
        "name": getattr(profile, "nickname", "") or ticket.user.get_username(),
        "studio": reverse("cut_studio"),
    })
