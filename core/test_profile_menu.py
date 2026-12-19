"""2026-12-19 "프로필 누르면 abchickendblog처럼": 주메인 프로필 메뉴를 블로그와 같은 흰 카드로.

운영자에게는 이름 옆 '운영자' 표시와 블로그와 같은 관리 메뉴 6개(새 글 쓰기 … 영상 관리)를 보이고,
원래 있던 홈페이지 관리·AI 비즈니스 센터는 그대로 남긴다. 일반 회원은 이름과 내 정보·로그아웃만 본다.
"""
import re

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import UserProfile

STAFF_LINKS = [
    ("/post/add/", "새 글 쓰기"),
    ("/dashboard/stats/", "사이트 통계"),
    ("/dashboard/ai-post/", "지금 자동글 쓰기"),
    ("/dashboard/ai-auto-writer/", "시간별 자동글"),
    ("/dashboard/", "글 목록 관리"),
    ("/dashboard/videos/", "영상 관리"),
    ("/dashboard/home/", "홈페이지 관리"),
    ("/dashboard/business-center/", "AI 비즈니스 센터"),
]


def menu_of(html):
    match = re.search(r'<div class="cbl-acct-pop" id="accountDropdown">(.*?)\n          </div>', html, re.S)
    assert match, "프로필 메뉴가 화면에 없다"
    return match.group(1)


class ProfileMenuTests(TestCase):
    def test_staff_menu_matches_the_blog(self):
        boss = User.objects.create_user("boss", "boss@example.test", "pw", is_staff=True, is_superuser=True)
        self.client.force_login(boss)
        html = self.client.get("/about/").content.decode()
        menu = menu_of(html)

        self.assertIn('<b>boss</b><span class="cbl-acct-role">운영자</span><small>boss@example.test</small>', menu)
        self.assertNotIn("회원 계정", menu)
        # 블로그와 같은 순서의 관리 메뉴 → 원래 있던 주메인 메뉴 → 내 정보 → 로그아웃
        order = [menu.index(f'href="{href}"') for href, _ in STAFF_LINKS]
        self.assertEqual(order, sorted(order))
        for href, label in STAFF_LINKS:
            self.assertRegex(menu, rf'href="{re.escape(href)}"[^>]*>{label}</a>')
        self.assertLess(menu.index("AI 비즈니스 센터"), menu.index("내 정보"))
        self.assertLess(menu.index("내 정보"), menu.index("로그아웃"))
        self.assertIn('onclick="openAccountModal()">내 정보</button>', menu)
        self.assertIn(f'action="{reverse("logout")}"', menu)
        self.assertEqual(menu.count("<hr>"), 2)
        # 메뉴의 주소는 모두 실제로 열린다(운영자 화면). 새 글 쓰기는 지도 키가 있어야 그려져서
        # 시험 환경에서는 주소가 맞는지만 본다.
        self.assertEqual(reverse("post_create"), "/post/add/")
        for href, _ in STAFF_LINKS[1:]:
            self.assertIn(self.client.get(href).status_code, (200, 302), href)

    def test_member_sees_only_name_my_info_and_logout(self):
        member = User.objects.create_user("member", "", "pw")
        self.client.force_login(member)
        menu = menu_of(self.client.get("/about/").content.decode())

        self.assertIn("<b>member</b><small>member</small>", menu)
        self.assertNotIn("운영자", menu)
        self.assertNotIn("<hr>", menu)
        for href, label in STAFF_LINKS:
            self.assertNotIn(label, menu)
        self.assertIn("내 정보", menu)
        self.assertIn("로그아웃", menu)

    def test_nickname_is_shown_when_set(self):
        member = User.objects.create_user("member2", "m2@example.test", "pw")
        UserProfile.objects.update_or_create(user=member, defaults={"nickname": "치킨러버"})
        self.client.force_login(member)
        menu = menu_of(self.client.get("/about/").content.decode())
        self.assertIn("<b>치킨러버</b><small>m2@example.test</small>", menu)

    def test_logged_out_visitor_has_no_menu(self):
        html = self.client.get("/about/").content.decode()
        self.assertNotIn('id="accountDropdown"', html)
        self.assertIn("로그인", html)

    def test_new_menu_texts_have_english(self):
        from core.site_language import EN_TEXT

        for text in ("운영자", "내 정보", "새 글 쓰기", "사이트 통계", "지금 자동글 쓰기", "시간별 자동글", "글 목록 관리", "영상 관리"):
            self.assertIn(text, EN_TEXT)

    def test_css_version_bumped_and_style_present(self):
        from pathlib import Path

        css = (Path(__file__).resolve().parent / "static/core/css/style.css").read_text(encoding="utf-8")
        self.assertIn(".cbl-acct-pop.active { display: grid; gap: 2px; }", css)
        html = self.client.get("/about/").content.decode()
        self.assertIn("core/css/style.css?v=20261219-profile", html)
