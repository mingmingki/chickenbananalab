"""글 점검 화면: 사진·링크·표·글 길이 문제를 찾고, 관리자만 볼 수 있다."""
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from core import post_health
from core.models import Post

LONG_TEXT = "<p>" + ("현장 실무 내용을 자세히 적은 문단입니다. " * 80) + "</p>"


class TableCheckTests(SimpleTestCase):
    def test_table_with_many_empty_cells_is_thin(self):
        html = "<table><tr><th>항목</th><th>값</th></tr><tr><td>A</td><td></td></tr><tr><td>B</td><td>-</td></tr></table>"
        self.assertEqual(post_health.thin_tables(html), 1)

    def test_table_with_one_body_row_is_thin(self):
        html = "<table><tr><th>항목</th><th>값</th></tr><tr><td>A</td><td>1</td></tr></table>"
        self.assertEqual(post_health.thin_tables(html), 1)

    def test_full_table_is_fine(self):
        html = "<table><tr><th>항목</th><th>값</th></tr><tr><td>A</td><td>1</td></tr><tr><td>B</td><td>2</td></tr></table>"
        self.assertEqual(post_health.thin_tables(html), 0)

    def test_media_name_only_for_our_site(self):
        self.assertEqual(post_health.media_name("/media/a/b.jpg"), "a/b.jpg")
        self.assertEqual(post_health.media_name("https://www.abchickend.com/media/a/%EA%B0%80.jpg"), "a/가.jpg")
        self.assertIsNone(post_health.media_name("https://example.com/media/a.jpg"))
        self.assertIsNone(post_health.media_name("data:image/png;base64,AAAA"))


class PostHealthTests(TestCase):
    def setUp(self):
        cache.clear()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        with open(f"{self.media}/ok.jpg", "wb") as handle:
            handle.write(b"jpg")
        users = get_user_model().objects
        self.staff = users.create_user("staff", password="pw", is_staff=True)
        self.member = users.create_user("member", password="pw")

    def make(self, title, content, **extra):
        extra.setdefault("is_published", True)
        extra.setdefault("summary", "요약")
        extra.setdefault("thumbnail", "ok.jpg")
        return Post.objects.create(title=title, content=content, category=Post.CATEGORY_CHOICES[0][0], **extra)

    def keys(self, report, post):
        for row in report["rows"]:
            if row["id"] == post.pk:
                return {p["key"] for p in row["problems"]}
        return set()

    def test_finds_each_problem(self):
        good = self.make("좋은 글", '<img src="/media/ok.jpg">' + LONG_TEXT)
        draft = self.make("비공개 글", LONG_TEXT, is_published=False)
        bad = self.make(
            "문제 글",
            '<img src="/media/missing.jpg"><a href="/post/slug/없는-주소/">x</a>'
            f'<a href="{draft.get_absolute_url()}">y</a><a href="{good.get_absolute_url()}">z</a>'
            "<table><tr><th>a</th></tr><tr><td></td></tr></table><p>짧음</p>",
            summary="", thumbnail="",
        )
        Post.objects.filter(pk=bad.pk).update(summary="", meta_description="")  # 저장할 때 채워지는 요약까지 비운 경우
        no_picture = self.make("사진 없는 글", LONG_TEXT)
        self.make("같은 제목", '<img src="/media/ok.jpg">' + LONG_TEXT)
        twin = self.make("같은 제목", '<img src="/media/ok.jpg">' + LONG_TEXT)

        report = post_health.build_report("published")
        self.assertEqual(self.keys(report, good), set())
        self.assertEqual(
            self.keys(report, bad),
            {"broken_image", "broken_link", "no_thumbnail", "thin_table", "short", "no_description"},
        )
        broken = next(p for row in report["rows"] if row["id"] == bad.pk for p in row["problems"] if p["key"] == "broken_link")
        self.assertTrue(broken["detail"].startswith("2곳"))  # 없는 주소 + 비공개 글, 공개 글 링크는 괜찮다
        self.assertEqual(self.keys(report, no_picture), {"no_image"})
        self.assertEqual(self.keys(report, twin), {"same_title"})
        self.assertEqual(report["checked"], 5)
        self.assertNotIn(draft.pk, [row["id"] for row in report["rows"]])
        self.assertEqual(post_health.build_report("all")["checked"], 6)

    def test_old_slug_that_moves_to_a_public_post_is_not_broken(self):
        from core.natural_post_models import PostSlugRedirect

        target = self.make("새 주소 글", '<img src="/media/ok.jpg">' + LONG_TEXT)
        PostSlugRedirect.objects.create(old_slug="예전-주소", post=target)
        linker = self.make("링크 글", '<img src="/media/ok.jpg"><a href="/post/slug/%EC%98%88%EC%A0%84-%EC%A3%BC%EC%86%8C/">a</a>' + LONG_TEXT)
        self.assertNotIn("broken_link", self.keys(post_health.build_report(), linker))

    def test_page_is_staff_only_and_filters(self):
        self.make("사진 없는 글", LONG_TEXT)
        self.assertEqual(self.client.get("/dashboard/post-check/").status_code, 302)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get("/dashboard/post-check/").status_code, 302)
        self.client.force_login(self.staff)
        html = self.client.get("/dashboard/post-check/?issue=no_image").content.decode()
        self.assertIn("사진 없는 글", html)
        self.assertIn("본문 사진 없음 · 1개", html)
        html = self.client.get("/dashboard/post-check/?issue=broken_link").content.decode()
        self.assertIn("이 항목에 걸린 글이 없습니다", html)
        self.assertIn('href="/dashboard/post-check/"', html)  # 왼쪽 메뉴

    def test_admin_home_shows_the_check_as_a_todo(self):
        self.make("사진 없는 글", LONG_TEXT)
        self.client.force_login(self.staff)
        html = self.client.get("/dashboard/home/").content.decode()
        self.assertIn("공개 글 1개에 손볼 곳이 있습니다", html)
        self.assertIn("본문 사진 없음 1", html)
