"""목록용 작은 사진(WebP)을 한꺼번에 만든다. 이미 최신이면 건너뛴다.

    python manage.py make_small_images
"""
from django.core.management.base import BaseCommand

from core import small_images
from core.models import Post, Video


class Command(BaseCommand):
    help = "글·영상 썸네일의 목록용 작은 사진(WebP)을 만든다."

    def handle(self, *args, **options):
        made = 0
        for post in Post.objects.exclude(thumbnail="").exclude(thumbnail__isnull=True).only("id", "thumbnail", "shorts_cover").iterator():
            small_images.make_for_post(post)
            made += 1
        for post in Post.objects.exclude(shorts_cover="").exclude(shorts_cover__isnull=True).only("id", "thumbnail", "shorts_cover").iterator():
            small_images.make_for_post(post)
        for video in Video.objects.exclude(thumbnail="").exclude(thumbnail__isnull=True).only("id", "thumbnail").iterator():
            small_images.make_for_video(video)
            made += 1
        self.stdout.write(f"checked {made} thumbnails")
