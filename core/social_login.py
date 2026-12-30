"""Google·Apple 로그인에 딸린 일.

버튼은 core/partials/social_login.html 하나를 여러 화면이 함께 쓴다.
"""

import logging

from allauth.account.adapter import DefaultAccountAdapter
from allauth.core import context
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.providers.base import AuthError
from django.conf import settings
from django.shortcuts import render
from django.utils.http import url_has_allowed_host_and_scheme

logger = logging.getLogger(__name__)

# Apple이 보내는 것 가운데 이것만 적어 둔다. 토큰은 로그인할 때만 쓰고 남기지 않는다.
APPLE_KEEPS = ("sub", "email", "email_verified", "is_private_email", "name")
CANCELLED = {"access_denied", "user_cancelled_authorize", "user_cancelled_login"}


def shown_name(user, nickname=""):
    """본인에게 보여 줄 이름: 별명, 이름, 아이디 차례. Apple에서 이메일을 가리면 아이디가 뜻 없는 글자가 된다."""
    first, last = user.first_name.strip(), user.last_name.strip()
    korean = any("가" <= letter <= "힣" for letter in first + last)
    name = last + first if korean else f"{first} {last}".strip()
    return nickname or name or user.get_username()


def buttons(request):
    """화면에서 {% if apple_login %}."""
    return {"apple_login": bool(getattr(settings, "APPLE_LOGIN", None))}


class AccountAdapter(DefaultAccountAdapter):
    def is_safe_url(self, url):
        """로그인한 뒤에는 우리 사이트 안으로만 돌아간다(ALLOWED_HOSTS가 *이면 allauth는 아무 곳이나 받는다)."""
        request = context.request
        hosts = {request.get_host()} if request else set()
        return url_has_allowed_host_and_scheme(url, allowed_hosts=hosts, require_https=bool(request and request.is_secure()))


class SocialAdapter(DefaultSocialAccountAdapter):
    def pre_social_login(self, request, sociallogin):
        super().pre_social_login(request, sociallogin)
        account = sociallogin.account
        if account.provider == "apple":
            data = account.extra_data or {}
            account.extra_data = {key: data[key] for key in APPLE_KEEPS if key in data}
            if account.pk:
                account.save(update_fields=["extra_data"])

    def on_authentication_error(self, request, provider, error=None, exception=None, extra_context=None):
        """창을 닫았거나 실패했을 때: 가려던 곳을 기억한 채로 다시 고르게 한다."""
        super().on_authentication_error(
            request, provider, error=error, exception=exception, extra_context=extra_context
        )
        if error != AuthError.CANCELLED and request.GET.get("error") not in CANCELLED:
            logger.warning("social login failed: %s %s %r", getattr(provider, "id", provider), error, exception)
        state = (extra_context or {}).get("state") or {}
        raise ImmediateHttpResponse(
            render(request, "core/login_unfinished.html", {"next": state.get("next") or ""}, status=401)
        )
