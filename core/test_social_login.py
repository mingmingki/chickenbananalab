"""Google·Apple 로그인: 단추, 돌아올 주소, 회원 연결, 남기지 않는 것."""

import tempfile
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.providers.apple.client import AppleOAuth2Client
from allauth.socialaccount.providers.apple.views import AppleOAuth2Adapter
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from config.apple_login import apple_app
from core.social_login import shown_name

SECRET = ec.generate_private_key(ec.SECP256R1())
PEM = SECRET.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
).decode()
APP = {"client_id": "com.example.web", "secret": "KEY1234567", "key": "TEAM123456", "settings": {"certificate_key": PEM}}
ON = {"APPLE_LOGIN": APP, "SOCIALACCOUNT_PROVIDERS": {**settings.SOCIALACCOUNT_PROVIDERS, "apple": {"APPS": [APP]}}}
OFF = {
    "APPLE_LOGIN": None,
    "SOCIALACCOUNT_PROVIDERS": {k: v for k, v in settings.SOCIALACCOUNT_PROVIDERS.items() if k != "apple"},
}
WHO = {"sub": "001234.abc", "email": "someone@example.com", "email_verified": "true"}


class AppleSettingsTests(TestCase):
    def test_all_four_values_are_needed(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "key.p8"
            file.write_text(PEM)
            env = {
                "APPLE_LOGIN_CLIENT_ID": "com.example.web", "APPLE_LOGIN_TEAM_ID": "TEAM123456",
                "APPLE_LOGIN_KEY_ID": "KEY1234567", "APPLE_LOGIN_KEY_FILE": str(file),
            }
            self.assertEqual(apple_app(env), APP)
            for name in env:
                self.assertIsNone(apple_app({**env, name: ""}), name)
            self.assertIsNone(apple_app({**env, "APPLE_LOGIN_KEY_FILE": str(file) + "x"}))
            file.write_text("something else")
            self.assertIsNone(apple_app(env))


class NameTests(TestCase):
    def test_name_shown_to_the_member(self):
        user = User(username="x7k2", first_name="민아", last_name="김")
        self.assertEqual(shown_name(user), "김민아")
        self.assertEqual(shown_name(user, "치킨왕"), "치킨왕")
        self.assertEqual(shown_name(User(username="a", first_name="Mina", last_name="Kim")), "Mina Kim")
        self.assertEqual(shown_name(User(username="only-id")), "only-id")


class ButtonTests(TestCase):
    PAGES = ("/cut/", "/accounts/login/?next=/cut/studio/", "/signup/?next=/cut/studio/", "/drawing/", "/quantity/")

    @override_settings(**OFF)
    def test_no_apple_button_without_a_key(self):
        for page in self.PAGES:
            html = self.client.get(page, follow=True).content.decode()
            self.assertIn("/accounts/google/login/", html, page)
            self.assertNotIn("/accounts/apple/login/", html, page)

    @override_settings(**ON)
    def test_both_buttons_lead_back(self):
        for page in self.PAGES:
            html = self.client.get(page, follow=True).content.decode()
            self.assertIn("Google로 계속하기", html, page)
            self.assertIn("Apple로 계속하기", html, page)
        html = self.client.get("/cut/").content.decode()
        for name in ("google", "apple"):
            self.assertEqual(html.count(f'href="/accounts/{name}/login/?next=%2Fcut%2Fstudio%2F"'), 1)

    @override_settings(**ON)
    def test_members_do_not_see_them(self):
        self.client.force_login(User.objects.create_user("member"))
        self.assertNotIn("/accounts/apple/login/", self.client.get("/cut/").content.decode())


@override_settings(**ON)
class AppleLoginTests(TestCase):
    def begin(self, next_url="/cut/studio/"):
        response = self.client.get(reverse("apple_login") + "?" + urlencode({"next": next_url}))
        self.assertEqual(response.status_code, 302)
        address = urlsplit(response["Location"])
        self.assertEqual((address.netloc, address.path), ("appleid.apple.com", "/auth/authorize"))
        return {k: v[0] for k, v in parse_qs(address.query).items()}

    def finish(self, state, who=WHO, user="", error=""):
        """Apple은 다른 사이트에서 오는 POST로 돌아온다. 그때는 로그인 쿠키가 실리지 않는다."""
        other = self.client_class()
        form = {"state": state, "error": error} if error else {"state": state, "code": "c0de", "id_token": "x", "user": user}
        posted = other.post("/accounts/apple/login/callback/", form)
        self.assertEqual(posted.status_code, 302)
        for name, cookie in other.cookies.items():
            self.client.cookies[name] = cookie.value
        with (
            mock.patch.object(AppleOAuth2Client, "get_access_token", return_value={
                "access_token": "secret-access", "refresh_token": "secret-refresh", "id_token": "secret-id", "expires_in": 3600,
            }),
            mock.patch.object(AppleOAuth2Adapter, "get_verified_identity_data", return_value=dict(who)),
        ):
            address = urlsplit(posted["Location"])
            return self.client.get(address.path + "?" + address.query)

    def test_what_apple_is_asked(self):
        asked = self.begin()
        self.assertEqual(asked["client_id"], "com.example.web")
        self.assertTrue(asked["redirect_uri"].endswith("/accounts/apple/login/callback/"))
        self.assertEqual(asked["response_mode"], "form_post")
        self.assertEqual(set(asked["scope"].split()), {"name", "email"})

    def test_secret_is_signed_with_the_key(self):
        client = AppleOAuth2Client(None, "com.example.web", "KEY1234567", "POST", "", "")
        secret = client.generate_client_secret()
        self.assertEqual(jwt.get_unverified_header(secret)["kid"], "KEY1234567")
        claims = jwt.decode(secret, SECRET.public_key(), algorithms=["ES256"], audience="https://appleid.apple.com")
        self.assertEqual((claims["iss"], claims["sub"]), ("TEAM123456", "com.example.web"))

    def test_new_member_comes_back_to_the_whole_address(self):
        there = "/cut/app/?device=Mac+mini&challenge=a_b-c&state=x%2Fy&port=51234"
        response = self.finish(
            self.begin(there)["state"], user='{"name": {"firstName": "Mina", "lastName": "Kim"}, "email": "someone@example.com"}'
        )
        self.assertRedirects(response, there, fetch_redirect_response=False)
        account = SocialAccount.objects.get(provider="apple")
        self.assertEqual((account.uid, account.user.email, account.user.first_name), ("001234.abc", "someone@example.com", "Mina"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), account.user.pk)
        self.assertNotIn("secret", str(account.extra_data))
        self.assertFalse(account.user.is_staff or account.user.is_superuser)

    def test_second_login_is_the_same_member(self):
        self.finish(self.begin()["state"])
        self.client.logout()
        self.finish(self.begin()["state"], who={**WHO, "email": "changed@example.com"})
        self.assertEqual(SocialAccount.objects.filter(provider="apple").count(), 1)
        self.assertEqual(User.objects.count(), 1)
        self.assertNotIn("secret", str(SocialAccount.objects.get().extra_data))

    def test_google_member_with_the_same_address_keeps_the_account(self):
        user = User.objects.create_user("mina", email="someone@example.com")
        EmailAddress.objects.create(user=user, email=user.email, verified=True, primary=True)
        SocialAccount.objects.create(user=user, provider="google", uid="1", extra_data={"email": user.email, "email_verified": True})
        self.finish(self.begin()["state"])
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertEqual(set(user.socialaccount_set.values_list("provider", flat=True)), {"google", "apple"})

    @override_settings(ADMIN_GOOGLE_EMAILS=["boss@example.com"])
    def test_apple_alone_never_makes_an_admin(self):
        self.finish(self.begin()["state"], who={**WHO, "email": "boss@example.com"})
        user = SocialAccount.objects.get().user
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_closed_window_offers_the_buttons_again(self):
        response = self.finish(self.begin("/cut/studio/?x=1")["state"], error="user_cancelled_authorize")
        self.assertContains(response, "로그인을 마치지 못했습니다", status_code=401)
        self.assertContains(response, "/accounts/apple/login/?next=%2Fcut%2Fstudio%2F%3Fx%3D1", status_code=401)
        self.assertFalse(User.objects.exists())

    def test_no_address_from_apple_is_asked_for(self):
        response = self.finish(self.begin()["state"], who={"sub": "001234.noaddress"})
        self.assertRedirects(response, reverse("socialaccount_signup"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("socialaccount_signup")), "한 가지만 더 적어 주세요")
        response = self.client.post(reverse("socialaccount_signup"), {"email": "later@example.com"})
        self.assertRedirects(response, "/cut/studio/", fetch_redirect_response=False)
        self.assertEqual(SocialAccount.objects.get().user.email, "later@example.com")

    def test_answer_nobody_asked_for(self):
        response = self.finish("invented")
        self.assertEqual(response.status_code, 401)
        self.assertFalse(User.objects.exists())

    def test_other_sites_are_not_a_way_back(self):
        for there in ("https://evil.example/", "//evil.example/", "/\\evil.example/", "javascript:alert(1)"):
            response = self.finish(self.begin(there)["state"])
            self.assertEqual(response.status_code, 302)
            self.assertNotIn("evil", response["Location"])
            self.assertTrue(response["Location"].startswith("/"), response["Location"])
            self.client.logout()
        # 같은 사이트의 온전한 주소는 받는다.
        response = self.finish(self.begin("http://testserver/cut/studio/")["state"])
        self.assertTrue(response["Location"].endswith("/cut/studio/"))
