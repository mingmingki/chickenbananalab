from django.contrib.auth.models import User
from django.contrib.auth.signals import user_logged_in
from django.db.models.signals import post_save
from django.dispatch import receiver

from .admin_access import is_verified_google_admin
from .models import UserProfile


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.get_or_create(user=instance)


@receiver(user_logged_in)
def prepare_user_after_login(sender, request, user, **kwargs):
    UserProfile.objects.get_or_create(user=user)

    # Not user.email: email sign-up is unverified, so anyone could type an
    # admin address there. Only a Google-verified admin address counts.
    if is_verified_google_admin(user):
        changed = False

        if not user.is_staff:
            user.is_staff = True
            changed = True

        if not user.is_superuser:
            user.is_superuser = True
            changed = True

        if changed:
            user.save(update_fields=["is_staff", "is_superuser"])