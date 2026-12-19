import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

CSS = Path(settings.BASE_DIR) / "core" / "static" / "core" / "css" / "business_center.css"
TEMPLATES = Path(settings.BASE_DIR) / "core" / "templates" / "core"


class BusinessSidebarScrollTests(SimpleTestCase):
    """2026-12-19 사용자: AI 비즈니스 센터 왼쪽 칸이 휠로 안 내려간다(메뉴가 화면보다 길다)."""

    def test_desktop_sidebar_scrolls_on_its_own(self):
        css = CSS.read_text(encoding="utf-8")
        rule = re.search(r"(?<![\w-])\.sidebar\{[^}]*height:100vh[^}]*\}", css).group(0)
        self.assertIn("overflow-y:auto", rule)
        self.assertIn("overscroll-behavior:contain", rule)

    def test_pages_ask_for_the_new_stylesheet(self):
        for name in ("business_center", "business_editorial", "business_connections", "business_assets", "business_flow_base"):
            html = (TEMPLATES / f"{name}.html").read_text(encoding="utf-8")
            self.assertIn("business_center.css' %}?v=20261219-sidebar-scroll", html, name)
