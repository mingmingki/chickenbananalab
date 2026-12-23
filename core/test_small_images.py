"""목록용 작은 사진(WebP): 썸네일을 저장하면 만들어지고, 없으면 원본 주소를 쓴다."""
import io
import os
import shutil
import tempfile
from unittest import mock

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.template import Context, Template
from django.test import TestCase, override_settings
from PIL import Image

from core import small_images
from core.models import Post


def png_bytes(width=1600, height=900, alpha=False):
    """사진처럼 압축이 잘 안 되는 PNG(무작위 점)."""
    mode = "RGBA" if alpha else "RGB"
    image = Image.frombytes(mode, (width, height), os.urandom(width * height * len(mode)))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


class SmallImageTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media, MEDIA_URL="/media/")
        override.enable()
        self.addCleanup(override.disable)

    def make_post(self, name="썸네일.png", **kwargs):
        post = Post(title="사진 글", content="<p>본문</p>", category=Post.CATEGORY_CHOICES[0][0], is_published=True)
        post.thumbnail.save(name, ContentFile(png_bytes(**kwargs)), save=False)
        post.save()
        return post

    def test_saving_a_thumbnail_makes_card_and_main_sizes(self):
        post = self.make_post()
        name = post.thumbnail.name
        for width in (small_images.CARD, small_images.MAIN):
            path = os.path.join(self.media, small_images.small_name(name, width))
            self.assertTrue(os.path.isfile(path))
            with Image.open(path) as image:
                self.assertEqual(image.format, "WEBP")
                self.assertEqual(image.width, width)
            self.assertLess(os.path.getsize(path), post.thumbnail.size)
        url = small_images.small_url(post.thumbnail)
        self.assertTrue(url.startswith("/media/small/800/post_thumbnails/"))
        self.assertTrue(url.endswith(".png.webp"))
        self.assertNotIn("썸네일", url)  # 한글 이름은 주소에서 % 글자로 바뀐다

    def test_transparent_png_gets_a_white_background(self):
        post = self.make_post(name="alpha.png", alpha=True)
        path = os.path.join(self.media, small_images.small_name(post.thumbnail.name, small_images.CARD))
        with Image.open(path) as image:
            self.assertEqual(image.mode, "RGB")

    def test_missing_or_stale_small_picture_falls_back_to_the_original(self):
        post = self.make_post()
        small = os.path.join(self.media, small_images.small_name(post.thumbnail.name, small_images.CARD))
        os.remove(small)
        self.assertEqual(small_images.small_url(post.thumbnail), post.thumbnail.url)
        small_images.make_small(post.thumbnail.name, small_images.CARD)
        old = os.path.getmtime(small) - 100
        os.utime(small, (old, old))
        self.assertEqual(small_images.small_url(post.thumbnail), post.thumbnail.url)
        self.assertEqual(small_images.small_url(""), "")
        self.assertEqual(small_images.small_url("https://example.com/a.jpg"), "https://example.com/a.jpg")

    def test_view_count_saves_do_not_touch_pictures(self):
        post = self.make_post()
        with mock.patch.object(small_images, "make_for_post") as make:
            post.views += 1
            post.save(update_fields=["views"])
        make.assert_not_called()

    def test_filter_and_backfill_command(self):
        post = self.make_post()
        shutil.rmtree(os.path.join(self.media, "small"))
        call_command("make_small_images", stdout=io.StringIO())
        rendered = Template("{% load small_images %}{{ post.thumbnail|small }}|{{ url|small:1280 }}").render(
            Context({"post": post, "url": post.thumbnail.url})
        )
        card, main = rendered.split("|")
        self.assertIn("/media/small/800/", card)
        self.assertIn("/media/small/1280/", main)

    def test_home_and_post_page_use_the_small_pictures_for_visitors(self):
        post = self.make_post()
        home = self.client.get("/").content.decode()
        self.assertIn("/media/small/800/post_thumbnails/", home)
        page = self.client.get(post.get_absolute_url()).content.decode()
        self.assertIn('/media/small/1280/post_thumbnails/', page)
        self.assertIn(f'property="og:image" content="', page)
        self.assertNotIn("/media/small/", page.split('property="og:image"')[1].split(">")[0])
