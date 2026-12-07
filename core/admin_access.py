"""Which logins may become a site admin.

Email sign-up is not verified on this site, so user.email is only what someone
typed. The admin grant follows a Google account whose address Google itself
marks verified, and the local forms refuse admin addresses outright.
"""

from django.conf import settings


def _normalize(email):
    return (email or "").strip().lower()


def admin_emails():
    return {_normalize(email) for email in getattr(settings, "ADMIN_GOOGLE_EMAILS", []) if _normalize(email)}


def is_admin_email(email):
    return _normalize(email) in admin_emails()


def verified_google_emails(user):
    """Addresses that a Google account linked to this user has verified."""
    from allauth.socialaccount.models import SocialAccount

    emails = set()
    for account in SocialAccount.objects.filter(user=user, provider="google"):
        data = account.extra_data or {}
        # Same test allauth's Google provider uses for its own EmailAddress rows.
        if data.get("email_verified") is True or data.get("verified_email") is True:
            email = _normalize(data.get("email"))
            if email:
                emails.add(email)
    return emails


def is_verified_google_admin(user):
    if not getattr(user, "pk", None):
        return False
    return bool(verified_google_emails(user) & admin_emails())
