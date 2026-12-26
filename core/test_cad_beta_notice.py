from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase


class CadBetaNoticeTests(TestCase):
    """The beta notice says what a DWG save produces and what the beta cannot do yet."""

    def setUp(self):
        self.client = Client()
        self.client.force_login(get_user_model().objects.create_user(username="cad-beta", password="test-password"))

    def page(self):
        # The site's own domain: any other host (the old chickenbananalab.com on the
        # server, where SITE_DOMAIN is www.abchickend.com) is redirected there.
        response = self.client.get("/tools/cad/?mode=free-dwg", HTTP_HOST=settings.SITE_DOMAIN)
        self.assertEqual(response.status_code, 200)
        return response.content.decode("utf-8")

    def test_notice_says_saves_are_autocad_2004_dwg(self):
        html = self.page()
        self.assertIn('id="cblCadBetaNoticeFormatV1"', html)
        self.assertIn("DWG는 AutoCAD 2004 형식으로 저장됩니다.", html)

    def test_notice_lists_what_the_beta_cannot_do_yet(self):
        html = self.page()
        self.assertIn('id="cblCadBetaNoticeLimitsV1"', html)
        for item in ("3D 객체를 새로 만들거나 합치고 깎기", "3D로 비스듬히 본 뷰포트의 그림", "배치 탭을 새로 만들거나 지우기", "저장이 막힙니다 (원본 파일은 바뀌지 않습니다)"):
            with self.subTest(item=item):
                self.assertIn(item, html)
        # These work now.
        for item in ("블록 속성(ATTRIB) 문자 편집", "객체 하나의 선두께 저장", "다른 블록이 들어간 블록 만들기", "다중 지시선(MULTILEADER) 글자 고치기", "도면 보기와 편집", "외부 참조(XREF) 도면", "3D 객체 편집", "배치(종이)의 내용"):
            with self.subTest(item=item):
                self.assertNotIn(item, html)

    def test_notice_is_injected_once_before_the_closing_body(self):
        html = self.page()
        self.assertEqual(html.count('id="cblCadBetaNoticeV1"'), 1)
        self.assertLess(html.index('id="cblCadBetaNoticeV1"'), html.rindex("</body>"))

    def test_save_messages_name_the_saved_format(self):
        editor = (Path(settings.BASE_DIR) / "core" / "static" / "core" / "tools" / "CBLCAD_VER2.html").read_text(encoding="utf-8")
        self.assertEqual(editor.count("setHint('DWG 저장 완료(AutoCAD 2004 형식): '"), 2)
        self.assertEqual(editor.count("setHint('DWG 다운로드 시작(AutoCAD 2004 형식): '"), 1)
        self.assertNotIn("setHint('DWG 저장 완료: '", editor)

    def test_no_script_blanks_dwg_messages(self):
        # A cleaner for old notices emptied every short text with DWG + 변환/열 수:
        # the AutoCAD 2004 sentence above and "DWG 변환 중..." in the status line.
        editor = (Path(settings.BASE_DIR) / "core" / "static" / "core" / "tools" / "CBLCAD_VER2.html").read_text(encoding="utf-8")
        self.assertNotIn("cleanTextNode", editor)
        self.assertNotIn("walkTextNodes(document.body)", editor)

    def test_a_failed_open_is_told_in_the_browser_mode(self):
        editor = (Path(settings.BASE_DIR) / "core" / "static" / "core" / "tools" / "CBLCAD_VER2.html").read_text(encoding="utf-8")
        start = editor.index("window.cblOpenDwgWithNativePickerV1().catch(function(err){")
        handler = editor[start:start + 500]
        self.assertLess(handler.index("'AbortError') return;"), handler.index("alert('DWG 열기 실패"))
