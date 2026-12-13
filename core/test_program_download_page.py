"""/program/download/: the page that replaced the home "프로그램 리스트" popup (2026-12-13)."""
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings

from .models import ProgramDownload
from .program_downloads import _ensure_programs, _version_from_filename

MEDIA_ROOT = tempfile.mkdtemp(prefix="program-download-page-")


@override_settings(MEDIA_ROOT=MEDIA_ROOT, COUPANG_ADS_ENABLED=True, ADSENSE_PROGRAM_SLOT="")
class ProgramDownloadPageTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        # 같은 파일 이름을 다시 저장하면 Django가 이름 중간에 임의 글자를 붙이므로 매번 비운다.
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)
        _ensure_programs()
        pdf = ProgramDownload.objects.get(slug="chickenbananalab-pdf")
        pdf.mac_file.save("ChickenBananaLabPDF_v1.2.2_macOS_arm64.dmg", ContentFile(b"x" * 2048), save=False)
        pdf.mac_is_public = True
        pdf.mac_download_count = 57
        pdf.windows_file.save("ChickenBananaLabPDF_Setup_v1.2.2.exe", ContentFile(b"y" * 1024), save=False)
        pdf.windows_is_public = False
        pdf.save()
        self.staff = get_user_model().objects.create_user("staff", password="pw-staff-1", is_staff=True)

    def page(self):
        response = self.client.get("/program/download/")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_visitors_see_only_public_files_with_counted_links(self):
        html = self.page()
        self.assertIn("ABCHICKEND PDF", html)
        self.assertIn('href="/api/program-downloads/chickenbananalab-pdf/mac/get/"', html)
        self.assertIn("57회 다운로드", html)
        self.assertIn("v1.2.2", html)
        self.assertIn("Apple 실리콘(M1 이후) Mac용", html)
        # the hidden Windows file and programs with no public file stay out
        self.assertNotIn("/api/program-downloads/chickenbananalab-pdf/windows/get/", html)
        self.assertNotIn("ChickenBananaLabPDF_Setup_v1.2.2.exe", html)
        self.assertNotIn("ABCHICKEND SS", html)
        self.assertNotIn("data-pd-upload", html)
        self.assertIn("프로그램 <b>1개</b>", html)

    def test_ad_area_sits_below_the_list(self):
        html = self.page()
        self.assertLess(html.index('id="pd-list"'), html.index('class="pd-ads"'))
        self.assertIn('data-coupang-slot="program"', html)
        self.assertIn("쿠팡 파트너스 활동의 일환으로", html)
        self.assertIn("ads-partners.coupang.com/g.js", html)
        self.assertNotIn('class="adsbygoogle"', html)

    @override_settings(ADSENSE_PROGRAM_SLOT="1234567890")
    def test_adsense_unit_renders_once_a_slot_is_set(self):
        html = self.page()
        self.assertIn('class="adsbygoogle"', html)
        self.assertIn('data-ad-slot="1234567890"', html)
        self.assertIn('data-ad-client="ca-pub-7026110887847114"', html)

    @override_settings(COUPANG_ADS_ENABLED=False)
    def test_no_ad_area_without_any_ad(self):
        html = self.page()
        self.assertNotIn('class="pd-ads"', html)
        self.assertNotIn("ads-partners.coupang.com", html)

    def test_staff_get_manage_buttons_and_every_program(self):
        self.client.force_login(self.staff)
        html = self.page()
        for name in ("ABCHICKEND CUT", "ABCHICKEND SS", "ABCHICKEND ZIP", "ABCHICKEND VIEWER"):
            self.assertIn(name, html)
        self.assertIn('data-pd-upload data-slug="chickenbananalab-pdf" data-platform="windows"', html)
        self.assertIn("비공개", html)
        self.assertIn("csrfmiddlewaretoken", html)

    def test_counted_download_still_redirects_to_the_file(self):
        response = self.client.get("/api/program-downloads/chickenbananalab-pdf/mac/get/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            ProgramDownload.objects.get(slug="chickenbananalab-pdf").mac_download_count, 58
        )

    def test_popup_is_gone_and_home_links_to_the_page(self):
        home = self.client.get("/").content.decode()
        self.assertNotIn('id="cblProgramDownloadModal"', home)
        self.assertNotIn("CBL_PROGRAM_DOWNLOAD_MANAGE_SCRIPT", home)
        self.assertIn('href="/program/download/"', home)

    def test_sitemap_lists_the_page(self):
        xml = self.client.get("/sitemap.xml").content.decode()
        self.assertIn("/program/download/</loc>", xml)

    def test_version_parsing(self):
        self.assertEqual(_version_from_filename("ChickenBananaLabSS_v1.4.2_macOS_arm64.dmg"), "v1.4.2")
        self.assertEqual(_version_from_filename("ChickenBananaLabZIP_Setup_v1.2.1.exe"), "v1.2.1")
        self.assertEqual(_version_from_filename("tool.exe"), "")
