"""홈: 인기 프로그램 · 커뮤니티 최신글 칸 없이 최신 콘텐츠가 한 줄을 다 쓰고, 파일 관리 창은 프로그램 페이지에 있다."""
import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import Post
from .views import HOME_LATEST_LIMIT

CSS = Path(__file__).resolve().parent / "static/core/css/home_layout.css"


class HomeLatestWideTests(TestCase):
    def html(self, path="/"):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def panel(self, html, key):
        return html.split(f'data-cbl-latest-panel="{key}"', 1)[1].split('<div class="cblx-latest-panel"', 1)[0].split("</section>", 1)[0]

    def test_side_boxes_are_gone(self):
        html = self.html()
        for gone in ('<div class="cblx-side-panels">', "커뮤니티 최신글", "인기 프로그램", 'id="cblHomeProgramModal"', "/api/home-programs/"):
            self.assertNotIn(gone, html)
        self.assertIn('href="/community/"', html)  # 위의 커뮤니티 칸은 그대로

    def test_twelve_small_cards_without_summary(self):
        for number in range(HOME_LATEST_LIMIT + 3):
            Post.objects.create(title=f"공정표 {number}", content="요약에만 있는 문장", category="construction_work", is_published=True)
        html = self.html()
        for key in ("all", "architecture"):
            panel = self.panel(html, key)
            self.assertEqual(len(re.findall(r'<a class="cblx-post-card"', panel)), HOME_LATEST_LIMIT, key)
            self.assertNotIn("요약에만 있는 문장", panel)
        self.assertIn("nth-child(n + 9)", CSS.read_text(encoding="utf-8"))

    def test_file_window_is_on_the_program_page_for_staff_only(self):
        self.assertNotIn("cblHomeProgramModal", self.html("/program/"))
        users = get_user_model().objects
        self.client.force_login(users.create_user("member"))
        self.assertNotIn("cblHomeProgramModal", self.html("/program/"))
        self.client.force_login(users.create_user("boss", is_staff=True))
        html = self.html("/program/")
        self.assertIn("data-cbl-home-program-open>파일 관리</button>", html)
        self.assertEqual(html.count('id="cblHomeProgramModal"'), 1)
        self.assertNotIn("cblHomeProgramMiniList", html)
        self.assertNotIn("cblHomeProgramModal", self.html("/"))
