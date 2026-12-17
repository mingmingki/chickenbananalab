"""관리자용 동영상·쇼츠·자동글 도구가 방문자와 일반 회원 페이지 소스에 섞여 나가지 않는지 본다."""
from django.contrib.auth.models import User
from django.test import TestCase

from core.models import Post

STAFF_ONLY = (
    'id="videoUploadChoiceModal"',
    'id="videoPostUploadModal"',
    'id="chickenBananaCutModal"',
    "쇼츠 자동생성",
    "자동글",
    "대본 10개",
)


class StaffToolsHiddenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.post = Post.objects.create(
            title="철근 배근 순서", content="<p>본문</p>", category="construction_work", is_published=True
        )
        User.objects.create_user("member", "", "pw")
        User.objects.create_user("boss", "", "pw", is_staff=True)

    def pages(self):
        return ("/", "/about/", "/latest/", "/community/", "/job/", "/quantity/", "/contact/", self.post.get_absolute_url())

    def assert_hidden(self):
        for url in self.pages():
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            html = response.content.decode()
            for text in STAFF_ONLY:
                self.assertNotIn(text, html, url)

    def test_guest_pages_have_no_staff_tools(self):
        self.assert_hidden()

    def test_member_pages_have_no_staff_tools(self):
        self.client.login(username="member", password="pw")
        self.assert_hidden()

    def test_staff_still_get_the_tools(self):
        self.client.login(username="boss", password="pw")
        # The lightweight home retains the staff-only video action, but loads
        # its original three modals on demand rather than on every entry.
        home = self.client.get("/dashboard/home/")
        self.assertContains(home, 'href="/dashboard/home/?video=1"')
        self.assertNotContains(home, 'id="videoUploadChoiceModal"')
        for url in ("/", "/about/", "/dashboard/home/?video=1"):
            html = self.client.get(url).content.decode()
            for text in STAFF_ONLY[:3]:
                self.assertIn(text, html, url)
        self.client.logout()
        self.assertEqual(self.client.get("/dashboard/home/?video=1").status_code, 302)
