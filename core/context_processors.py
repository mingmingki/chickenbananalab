from django.conf import settings


def site_identity(request):
    return {
        "site_name": settings.SITE_NAME,
        "site_origin": "https://" + settings.SITE_DOMAIN,
    }
