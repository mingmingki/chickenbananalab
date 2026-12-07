"""Who becomes a site admin on login.

ADMIN_GOOGLE_EMAILS grants staff and superuser. Email sign-up is not verified
(ACCOUNT_EMAIL_VERIFICATION = "none"), so an address typed into a form proves
nothing: only a Google account that Google itself says owns the address may
get the grant, and nobody may claim an admin address through the local forms.
"""

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

ADMIN = "owner@example.com"
PASSWORD = "Zx!admin-grant-test-41"


@override_settings(ADMIN_GOOGLE_EMAILS=[ADMIN])
class AdminGrantTests(TestCase):
    def _user(self, email, username="someone"):
        return get_user_model().objects.create_user(username=username, email=email, password=PASSWORD)

    def _google(self, user, email, verified=True, uid="google-uid-1"):
        return SocialAccount.objects.create(
            user=user,
            provider="google",
            uid=uid,
            extra_data={"email": email, "email_verified": verified},
        )

    def _reload(self, user):
        user.refresh_from_db()
        return user

    def test_email_signup_with_the_admin_address_is_refused(self):
        response = self.client.post(reverse("account_signup"), {
            "email": ADMIN.upper(),
            "password1": PASSWORD,
            "password2": PASSWORD,
        })

        self.assertEqual(response.status_code, 200)
        self.assertFalse(get_user_model().objects.filter(email__iexact=ADMIN).exists())
        self.assertFalse(get_user_model().objects.filter(is_superuser=True).exists())

    def test_email_signup_with_another_address_still_works(self):
        response = self.client.post(reverse("account_signup"), {
            "email": "member@example.com",
            "password1": PASSWORD,
            "password2": PASSWORD,
        })

        self.assertEqual(response.status_code, 302)
        user = get_user_model().objects.get(email="member@example.com")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_password_login_with_the_admin_address_grants_nothing(self):
        user = self._user(ADMIN)

        self.assertTrue(self.client.login(username="someone", password=PASSWORD))

        user = self._reload(user)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_google_account_verified_for_the_admin_address_is_granted(self):
        user = self._user(ADMIN)
        self._google(user, ADMIN.upper(), verified=True)

        self.client.force_login(user)

        user = self._reload(user)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)

    def test_google_says_the_address_is_not_verified(self):
        user = self._user(ADMIN)
        self._google(user, ADMIN, verified=False)

        self.client.force_login(user)

        user = self._reload(user)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_google_account_for_another_address_does_not_count(self):
        user = self._user(ADMIN)
        self._google(user, "someone-else@example.com", verified=True)

        self.client.force_login(user)

        self.assertFalse(self._reload(user).is_superuser)

    def test_google_admin_address_on_a_user_with_another_email_is_granted(self):
        # The grant follows the Google account, not the editable user.email.
        user = self._user("changed@example.com")
        self._google(user, ADMIN, verified=True)

        self.client.force_login(user)

        self.assertTrue(self._reload(user).is_superuser)

    def test_adding_the_admin_address_to_an_account_is_refused(self):
        user = self._user("member@example.com")
        self.client.force_login(user)

        self.client.post(reverse("account_email"), {"action_add": "", "email": ADMIN})

        self.assertFalse(EmailAddress.objects.filter(email__iexact=ADMIN).exists())
        user = self._reload(user)
        self.assertEqual(user.email, "member@example.com")
        self.assertFalse(user.is_superuser)

    def test_existing_admins_are_never_demoted(self):
        user = self._user("staff@example.com")
        user.is_staff = True
        user.is_superuser = True
        user.save()

        self.client.force_login(user)

        user = self._reload(user)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
