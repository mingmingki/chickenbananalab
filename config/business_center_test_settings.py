"""Standalone, secret-free test settings. Never imports production settings/.env.

Only use through tools/test_business_center.py, which also blocks network access.
"""
from pathlib import Path
from unittest.mock import patch
import tempfile

# Legacy URL/view imports call dotenv directly; prevent even reading .env.
_dotenv_guard = patch("dotenv.load_dotenv", return_value=False)
_dotenv_guard.start()
BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = "business-center-isolated-tests-only"
DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost"]
INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "django.contrib.sites", "django.contrib.sitemaps", "allauth", "allauth.account",
    "allauth.socialaccount", "allauth.socialaccount.providers.google", "core.apps.CoreConfig",
]
MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates",
              "APP_DIRS": True, "OPTIONS": {"context_processors": [
                  "django.template.context_processors.request",
                  "django.contrib.auth.context_processors.auth",
                  "django.contrib.messages.context_processors.messages",
                  "core.context_processors.site_identity",
              ]}}]
_temp = tempfile.TemporaryDirectory(prefix="abc-business-tests-")
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3",
                         "NAME": str(Path(_temp.name) / "unused.sqlite3"),
                         "TEST": {"NAME": str(Path(_temp.name) / "tests.sqlite3")},
                         "OPTIONS": {"timeout": 20}}}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
MEDIA_ROOT = str(Path(_temp.name) / "media")
STATIC_ROOT = str(Path(_temp.name) / "static")
STATIC_URL = "/static/"
MEDIA_URL = "/media/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
USE_TZ = True
TIME_ZONE = "Asia/Seoul"
LANGUAGE_CODE = "ko-kr"
SITE_ID = 1
SITE_NAME = "ABCHICKEND"
SITE_DOMAIN = "www.abchickend.com"
SITE_BUSINESS = {}
SITE_REDIRECT_DOMAINS = []
INDEXNOW_ENABLED = False
TELEGRAM_NOTIFY_VISIT = False
TELEGRAM_NOTIFY_POST_VIEW = False
TELEGRAM_NOTIFY_SIGNUP = False
COUPANG_ADS_ENABLED = False
COUPANG_TOP_AD_ENABLED = False
ADSENSE_CLIENT = ""
ADSENSE_PROGRAM_SLOT = ""
LOGIN_URL = "/accounts/login/"

# Synthetic job page limit for staff visibility regression.
JOB_INTERVIEW_DAILY_LIMIT = 3
