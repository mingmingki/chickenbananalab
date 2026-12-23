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

        # 목록용 작은 사진(WebP)을 썸네일이 바뀔 때 만든다. 2026-12-23.
        from . import small_images
        from .models import Video

        post_save.connect(small_images.on_post_saved, sender=Post, dispatch_uid="core.small_images.post_saved")
        post_save.connect(small_images.on_video_saved, sender=Video, dispatch_uid="core.small_images.video_saved")
