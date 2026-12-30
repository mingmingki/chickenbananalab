from pathlib import Path
import os
import sys
from dotenv import load_dotenv

from config.apple_login import apple_app
from config.secret_key import resolve_secret_key


BASE_DIR = Path(__file__).resolve().parent.parent

# .env 파일 로드
load_dotenv(BASE_DIR / ".env", override=True)


# ================================
# 기본 설정
# ================================

# Production must be non-debug unless a local developer explicitly opts in.
DEBUG = os.getenv("DJANGO_DEBUG", "False") == "True"

SECRET_KEY = resolve_secret_key(os.getenv("DJANGO_SECRET_KEY"), debug=DEBUG, argv=sys.argv)

ALLOWED_HOSTS = [
    "*",
]


# ================================
# 사이트 주소 (도메인)
# ================================
# 사이트 주소 기준(canonical, 사이트맵, robots.txt)과 옛 주소 이동에 쓰는 도메인.
# 새 도메인(www.abchickend.com)의 DNS와 SSL 인증서가 준비되면 .env에
# SITE_DOMAIN=www.abchickend.com 을 넣고 서버를 다시 시작한다.
SITE_DOMAIN = os.getenv("SITE_DOMAIN", "www.chickenbananalab.com").strip().lower() or "www.chickenbananalab.com"
COUPANG_ADS_ENABLED = os.getenv("COUPANG_ADS_ENABLED", "True").strip().lower() in ("true", "1", "yes", "on")
# 글 제목 바로 아래 쿠팡 배너. 애드센스 심사 중에는 본문보다 광고가 먼저 보이지 않게 꺼 둔다.
# 승인 뒤 다시 켜려면 .env에 COUPANG_TOP_AD_ENABLED=True 를 넣고 서버를 다시 시작한다.
COUPANG_TOP_AD_ENABLED = os.getenv("COUPANG_TOP_AD_ENABLED", "False").strip().lower() in ("true", "1", "yes", "on")

# AI 영상 면접(/job/start/)은 유료 AI를 쓴다. 회원 한 명이 하루에 볼 수 있는 횟수(관리자 계정은 제한 없음).
JOB_INTERVIEW_DAILY_LIMIT = int(os.getenv("JOB_INTERVIEW_DAILY_LIMIT", "3"))

# 애드센스 게시자 ID(base.html 머리의 자동 광고 스크립트와 같은 값)와
# /program/download/ 아래 광고 자리에 넣을 디스플레이 광고 단위 ID.
# 광고 단위 ID가 비어 있으면 그 자리는 그리지 않고, 자동 광고만 동작한다.
ADSENSE_CLIENT = os.getenv("ADSENSE_CLIENT", "ca-pub-7026110887847114").strip()
ADSENSE_PROGRAM_SLOT = os.getenv("ADSENSE_PROGRAM_SLOT", "").strip()

SITE_NAME = "ABCHICKEND"
# Digital store sandbox: disabled by default; NICEPAY sandbox only; no production endpoint.
ABC_STORE_NICE_SANDBOX_ENABLED = os.getenv("ABC_STORE_NICE_SANDBOX_ENABLED", "False") == "True"
ABC_STORE_NICE_SANDBOX_CLIENT_KEY = os.getenv("ABC_STORE_NICE_SANDBOX_CLIENT_KEY", "")
ABC_STORE_NICE_SANDBOX_SECRET_KEY = os.getenv("ABC_STORE_NICE_SANDBOX_SECRET_KEY", "")
ABC_STORE_NICE_SANDBOX_ORIGIN = os.getenv("ABC_STORE_NICE_SANDBOX_ORIGIN", "")


# IndexNow: 운영 서버(DEBUG 아님)에서 글을 공개하면 네이버·빙에 바로 알린다.
# 키는 INDEXNOW_KEY, 없으면 core/indexnow.py가 SECRET_KEY에서 만든다. 끄려면 INDEXNOW_ENABLED=False
INDEXNOW_KEY = os.getenv("INDEXNOW_KEY", "")
INDEXNOW_ENABLED = os.getenv("INDEXNOW_ENABLED", "True") == "True"
# 사업자등록 정보. 푸터와 개인정보처리방침·이용약관의 운영자 안내에 쓴다.
# 주소·전화번호는 통신판매업 신고 전에는 싣지 않는다.
SITE_BUSINESS = {
    "name": "에이비치킨디(ABCHICKEND)",
    "owner": "박민기",
    "registration_number": "327-18-03227",
    "email": "abchickend@gmail.com",
}
# 웹 프로그램의 요금. "free" = 로그인만 하면 무료,
# "trial" = 처음 쓴 날부터 한 달 무료, 그 뒤에는 구독(core/program_access.py).
PROGRAM_PLANS = {"cut": "free", "drawing": "free"}
# "trial" 로 바꿀 때 적는다. 그전부터 쓰던 사람의 한 달은 이 날부터 센다. 예: {"cut": "2027-03-01"}
PROGRAM_TRIAL_FROM = {}
# 이 주소들로 들어온 GET 요청은 SITE_DOMAIN의 같은 경로로 301 이동한다.
SITE_REDIRECT_DOMAINS = [
    "chickenbananalab.com",
    "www.chickenbananalab.com",
    "abchickend.com",
    "www.abchickend.com",
]


# ================================
# 카카오 지도 API / 네이버 API
# ================================

KAKAO_JAVASCRIPT_KEY = os.getenv("KAKAO_JAVASCRIPT_KEY", "")

NAVER_CLIENT_ID = os.getenv("NAVER_CLIENT_ID", "")
NAVER_CLIENT_SECRET = os.getenv("NAVER_CLIENT_SECRET", "")


# ================================
# 텔레그램 알림
# 실제 토큰/채팅ID는 .env에만 넣고,
# settings.py에서는 읽어오기만 함
# ================================

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

TELEGRAM_NOTIFY_VISIT = os.getenv("TELEGRAM_NOTIFY_VISIT", "1") == "1"
TELEGRAM_NOTIFY_POST_VIEW = os.getenv("TELEGRAM_NOTIFY_POST_VIEW", "1") == "1"
TELEGRAM_NOTIFY_SIGNUP = os.getenv("TELEGRAM_NOTIFY_SIGNUP", "1") == "1"


# ================================
# 앱 설정
# ================================

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    # staticfiles with the CAD app HTML excluded from collectstatic (members-only via /tools/cad/)
    "core.apps.CblStaticFilesConfig",

    "django.contrib.sites",
    "django.contrib.sitemaps",

    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "allauth.socialaccount.providers.apple",

    "core.apps.CoreConfig",
]


MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",

    # HTML을 압축해 보낸다(홈 650KB 안팎 → 약 1/6). 정적 파일은 nginx가 따로 보낸다.
    "django.middleware.gzip.GZipMiddleware",

    # 옛 도메인·www 없는 주소 → SITE_DOMAIN 으로 301
    "core.middleware.CanonicalDomainMiddleware",

    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",

    # 머리글의 한국어/English 스위치(쿠키 cbl_lang). 기본은 한국어.
    "core.middleware.SiteLanguageMiddleware",

    # ABCHICKEND CAD API는 로그인 사용자만 (/api/cblcad/*)
    "core.middleware.CadLoginRequiredMiddleware",

    "core.middleware.VisitLogMiddleware",

    # django-allauth 필수 미들웨어
    "allauth.account.middleware.AccountMiddleware",

    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


ROOT_URLCONF = "config.urls"

WSGI_APPLICATION = "config.wsgi.application"


# ================================
# 템플릿 설정
# ================================

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            BASE_DIR / "templates",
        ],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.site_identity",
                "core.social_login.buttons",
                "core.context_processors.new_post_notices",
                "core.context_processors.site_language",
            ],
        },
    },
]


# ================================
# 데이터베이스
# ================================

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        # The AI writer cron and web requests share this file; wait for a busy
        # writer instead of failing with "database is locked" after 5 s.
        "OPTIONS": {"timeout": 20},
    }
}


# ================================
# 비밀번호 검증
# ================================

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


# ================================
# 언어 / 시간
# ================================

LANGUAGE_CODE = "ko-kr"

TIME_ZONE = "Asia/Seoul"

USE_I18N = True

USE_TZ = True


# ================================
# Static / Media
# ================================

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"


# ================================
# 업로드 용량 제한
# ================================

DATA_UPLOAD_MAX_MEMORY_SIZE = 500 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 500 * 1024 * 1024

# Local free-DWG endpoint cap; enforced before converter subprocess execution.
CBLCAD_FREE_DWG_MAX_UPLOAD_BYTES = 200 * 1024 * 1024

FILE_UPLOAD_HANDLERS = [
    "django.core.files.uploadhandler.MemoryFileUploadHandler",
    "django.core.files.uploadhandler.TemporaryFileUploadHandler",
]


# ================================
# 기본 PK
# ================================

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ================================
# 로그인 / 로그아웃
# ================================

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "/profile/setup/"
LOGOUT_REDIRECT_URL = "/"

ACCOUNT_SIGNUP_REDIRECT_URL = "/profile/setup/"
SOCIALACCOUNT_LOGIN_REDIRECT_URL = "/profile/setup/"


# ================================
# Google Login / django-allauth
# ================================

SITE_ID = 1

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*"]

# Email sign-up is unverified, so these forms refuse ADMIN_GOOGLE_EMAILS
# addresses; the admin grant itself needs a Google-verified address
# (core/admin_access.py).
ACCOUNT_FORMS = {
    "signup": "core.account_forms.CblSignupForm",
    "add_email": "core.account_forms.CblAddEmailForm",
}

SOCIALACCOUNT_AUTO_SIGNUP = True
SOCIALACCOUNT_LOGIN_ON_GET = True

SOCIALACCOUNT_EMAIL_AUTHENTICATION = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = True

SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "SCOPE": [
            "profile",
            "email",
        ],
        "AUTH_PARAMS": {
            "access_type": "online",
            "prompt": "select_account",
        },
        "VERIFIED_EMAIL": True,
    }
}

ACCOUNT_ADAPTER = "core.social_login.AccountAdapter"
SOCIALACCOUNT_ADAPTER = "core.social_login.SocialAdapter"

# Apple 로그인. 네 값이 모두 있을 때만 켜지고, 그때만 화면에 단추가 보인다.
#   APPLE_LOGIN_CLIENT_ID  Services ID (예: com.example.web)
#   APPLE_LOGIN_TEAM_ID    팀 ID
#   APPLE_LOGIN_KEY_ID     Sign in with Apple 키의 ID
#   APPLE_LOGIN_KEY_FILE   그 키 파일(.p8)의 자리. 저장소 밖에 둔다.
APPLE_LOGIN = apple_app(os.environ)
if APPLE_LOGIN:
    SOCIALACCOUNT_PROVIDERS["apple"] = {"APPS": [APPLE_LOGIN]}


# ================================
# 관리자 Google 이메일
# ================================

ADMIN_GOOGLE_EMAILS = [
    "pminki3@gmail.com",
]
# ================================
# 텔레그램 알림
# ================================

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

TELEGRAM_NOTIFY_VISIT = os.getenv("TELEGRAM_NOTIFY_VISIT", "1") == "1"
TELEGRAM_NOTIFY_POST_VIEW = os.getenv("TELEGRAM_NOTIFY_POST_VIEW", "1") == "1"
TELEGRAM_NOTIFY_SIGNUP = os.getenv("TELEGRAM_NOTIFY_SIGNUP", "1") == "1"

# CBL_EXTERNAL_API_SHARED_CACHE_START
_CBL_EXTERNAL_API_CACHE_DIR = BASE_DIR / ".django_cache" / "external_api"

if "CACHES" not in globals():
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "cbl-default-cache",
        }
    }

CACHES["external_api"] = {
    "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
    "LOCATION": str(_CBL_EXTERNAL_API_CACHE_DIR),
    "TIMEOUT": 300,
    "OPTIONS": {
        "MAX_ENTRIES": 1000,
        "CULL_FREQUENCY": 3,
    },
}
# CBL_EXTERNAL_API_SHARED_CACHE_END

# 오늘자 키워드의 웹 검색 결과(묶음마다 Gemini 검색 30초·토큰)를 3시간 둔다.
# 자주 바뀌는 external_api 캐시와 나눠, 다른 기능이 캐시를 채워도 지워지지 않게 한다.
CACHES["trending_topics"] = {
    "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
    "LOCATION": str(BASE_DIR / ".django_cache" / "trending_topics"),
    "TIMEOUT": 3 * 60 * 60,
    "OPTIONS": {
        "MAX_ENTRIES": 500,
        "CULL_FREQUENCY": 3,
    },
}

# CBL_QUANTITY_FILE_LOGGING_START
# 사업개요 자동판독(quantity_overview_locator 등 core.quantity_views 로거)이 콘솔에만
# 찍히고 파일로 남지 않아서, 실제 서버에서 실패한 원인을 나중에 재구성할 수 없었다
# (2026-07-27) — 로그 파일 핸들러를 추가해 다음에도 같은 문제가 생기면 페이지별
# 판독 근거(text_score/predicted_type/selection_reason 등)를 그대로 확인할 수 있게 한다.
_CBL_LOG_DIR = BASE_DIR / "logs"
_CBL_LOG_DIR.mkdir(parents=True, exist_ok=True)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "cbl_verbose": {
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        },
    },
    "handlers": {
        "cbl_quantity_overview_file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(_CBL_LOG_DIR / "quantity_overview.log"),
            "maxBytes": 10 * 1024 * 1024,  # 10MB
            "backupCount": 3,
            "formatter": "cbl_verbose",
            "level": "INFO",
        },
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "cbl_verbose",
            "level": "INFO",
        },
    },
    "loggers": {
        "core.quantity_views": {
            "handlers": ["cbl_quantity_overview_file", "console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}
# CBL_QUANTITY_FILE_LOGGING_END

# 2026-12-22 수익 엔진: App Store Connect 앱 분석 '캠페인 링크'의 제공자 토큰(pt). 있으면 글마다 설치·구매를 나눠 본다.
APPLE_CAMPAIGN_PROVIDER_TOKEN = os.getenv("APPLE_CAMPAIGN_PROVIDER_TOKEN", "")
