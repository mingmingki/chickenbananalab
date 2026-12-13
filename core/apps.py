from django.apps import AppConfig
from django.contrib.staticfiles.apps import StaticFilesConfig


class CblStaticFilesConfig(StaticFilesConfig):
    # nginx serves STATIC_ROOT without a login check, so the CAD app HTML must
    # never be collected there; it is served by the login-protected CAD views.
    ignore_patterns = StaticFilesConfig.ignore_patterns + ["CBLCAD_VER2.html*"]


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"

    def ready(self):
        import core.signals  # noqa: F401
        from django.db.models.signals import post_save

        from . import indexnow
        from .models import Post

        # 글을 공개하거나 고치면 검색엔진에 바로 알린다.
        post_save.connect(indexnow.on_post_saved, sender=Post, dispatch_uid="core.indexnow.post_saved")
