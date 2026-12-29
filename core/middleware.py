import hashlib

from django.conf import settings
from django.http import HttpResponsePermanentRedirect, JsonResponse
from django.utils import translation
from django.utils.cache import patch_vary_headers

from .models import VisitLog

try:
    from .telegram_alerts import notify_site_visit
except Exception:
    notify_site_visit = None


# 2026-12-22: "kakaotalk"·"naver"가 있으면 카카오톡·네이버 앱 안에서 글을 연 사람까지 봇으로 빠졌다.
# 링크 미리보기(kakaotalk-scrap)와 네이버 수집기(Yeti)만 봇으로 본다.
BOT_KEYWORDS = [
    "bot",
    "spider",
    "crawl",
    "slurp",
    "bingpreview",
    "facebookexternalhit",
    "kakaotalk-scrap",
    "scrap",
    "yeti",
    "daumoa",
    "headless",
    "python-requests",
    "curl/",
    "wget",
    "googlebot",
]


EXCLUDE_PATH_PREFIXES = [
    "/admin/",
    "/static/",
    "/media/",
    "/favicon.ico",
    "/robots.txt",
    "/sitemap.xml",
    "/go/",
    "/cut/api/",
    "/cut/app.webmanifest",
]


def get_client_ip(request):
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")

    if forwarded_for:
        return forwarded_for.split(",")[0].strip()

    return request.META.get("REMOTE_ADDR", "")


def is_bot_request(request):
    user_agent = request.META.get("HTTP_USER_AGENT", "").lower()
    return any(keyword in user_agent for keyword in BOT_KEYWORDS)


def is_internal_user(user):
    if not getattr(user, "is_authenticated", False):
        return False

    if getattr(user, "is_staff", False) or getattr(user, "is_superuser", False):
        return True

    try:
        return bool(user.profile.is_sub_admin)
    except Exception:
        return False


class VisitLogMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        try:
            self.save_visit_log(request, response)
        except Exception:
            pass

        try:
            if notify_site_visit and self.should_track(request, response) and not is_bot_request(request):
                notify_site_visit(request)
        except Exception:
            pass

        return response

    def should_track(self, request, response):
        if request.method != "GET":
            return False

        if response.status_code >= 400:
            return False

        path = request.path or ""

        for prefix in EXCLUDE_PATH_PREFIXES:
            if path.startswith(prefix):
                return False

        if is_internal_user(getattr(request, "user", None)):
            return False

        return True

    def save_visit_log(self, request, response):
        if not self.should_track(request, response):
            return

        path = request.path or ""
        user_agent = request.META.get("HTTP_USER_AGENT", "")
        referer = request.META.get("HTTP_REFERER", "")
        ip_address = get_client_ip(request)
        is_bot = is_bot_request(request)

        visitor_source = f"{ip_address}|{user_agent}|{settings.SECRET_KEY}"
        visitor_key = hashlib.sha256(visitor_source.encode("utf-8")).hexdigest()

        field_names = {field.name for field in VisitLog._meta.fields}

        data = {}

        if "path" in field_names:
            data["path"] = path

        if "user_agent" in field_names:
            data["user_agent"] = user_agent[:500]

        if "ip_address" in field_names:
            data["ip_address"] = ip_address

        if "referer" in field_names:
            data["referer"] = referer[:500]

        if "visitor_key" in field_names:
            data["visitor_key"] = visitor_key

        if "is_bot" in field_names:
            data["is_bot"] = is_bot

        if "source" in field_names:
            from .visit_sources import classify
            data["source"] = classify(referer, user_agent, request.META.get("QUERY_STRING", ""))[:24]

        VisitLog.objects.create(**data)


CAD_API_PREFIX = "/api/cblcad/"


class CadLoginRequiredMiddleware:
    """ABCHICKEND CAD is members-only: reject anonymous calls to every CAD API.

    Enforced by URL prefix rather than per view because the CAD views are
    redefined and re-wrapped many times in views.py and routed from both
    config/urls.py and core/urls.py.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info.startswith(CAD_API_PREFIX) and not request.user.is_authenticated:
            return JsonResponse(
                {"ok": False, "error": "login_required", "message": "로그인 후 이용할 수 있습니다."},
                status=401,
                json_dumps_params={"ensure_ascii": False},
            )
        return self.get_response(request)


class CanonicalDomainMiddleware:
    """옛 도메인과 www 없는 주소로 들어온 요청을 SITE_DOMAIN 으로 301 이동한다.

    - 설정에 적힌 우리 도메인만 이동한다(localhost, 서버 IP, 테스트 주소는 그대로).
    - 폼 전송(POST 등)은 이동하면 내용이 사라지므로 GET/HEAD 만 이동한다.
    - 인증서 발급 확인 경로(/.well-known/)와 AdMob app-ads.txt 는 이동하지 않는다.
      (AdMob 은 앱에 적힌 개발자 웹사이트의 루트 도메인에서 app-ads.txt 를 찾는다.)
    """

    NO_REDIRECT_PATHS = ("/app-ads.txt",)

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        target = (getattr(settings, "SITE_DOMAIN", "") or "").lower()
        hosts = {h.lower() for h in getattr(settings, "SITE_REDIRECT_DOMAINS", [])}
        if target and request.method in ("GET", "HEAD") and not request.path.startswith("/.well-known/") and request.path not in self.NO_REDIRECT_PATHS:
            host = (request.META.get("HTTP_HOST") or "").split(":", 1)[0].strip().lower().rstrip(".")
            if host in hosts and host != target:
                return HttpResponsePermanentRedirect("https://" + target + request.get_full_path())
        return self.get_response(request)


class SiteLanguageMiddleware:
    """Header switch 한국어/English (cookie cbl_lang, see core/site_language.py).

    Korean is the default for everyone, search engines included; only a visitor
    who chose English gets Django's English texts (form errors, password rules)
    and the English page script. The browser language is not used on purpose,
    so one address always shows the same default page.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from .site_language import language_from_request

        lang = language_from_request(request)
        request.site_lang = lang
        if lang == "en":
            with translation.override("en"):
                request.LANGUAGE_CODE = "en"
                response = self.get_response(request)
            response.headers.setdefault("Content-Language", "en")
        else:
            response = self.get_response(request)
        patch_vary_headers(response, ("Cookie",))
        return response
