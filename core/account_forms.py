"""allauth forms that keep admin addresses out of the local email flows.

Wired through ACCOUNT_FORMS. Only the email sign-up and add-email forms are
replaced: Google sign-in does not use them, so the admin can still sign in
with Google.
"""

from allauth.account.forms import AddEmailForm, SignupForm
from django import forms

from .admin_access import is_admin_email

ADMIN_EMAIL_REFUSED = "이 이메일 주소는 사용할 수 없습니다."


def _refuse_admin_email(email):
    if is_admin_email(email):
        raise forms.ValidationError(ADMIN_EMAIL_REFUSED)
    return email


class CblSignupForm(SignupForm):
    def clean_email(self):
        return _refuse_admin_email(super().clean_email())


class CblAddEmailForm(AddEmailForm):
    def clean_email(self):
        return _refuse_admin_email(super().clean_email())
