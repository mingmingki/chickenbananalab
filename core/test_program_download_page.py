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

    def test_sections_are_ordered_pc_mobile_then_ads(self):
        html = self.page()
        self.assertIn("PC 프로그램 다운로드</h2>", html)
        self.assertIn("MOBILE 프로그램 다운로드</h2>", html)
        self.assertLess(html.index('id="pd-list"'), html.index('id="pd-mobile"'))
        self.assertLess(html.index('id="pd-pdf"'), html.index('id="pd-mobile"'))
        self.assertLess(html.index('id="pd-mobile"'), html.index('class="pd-ads"'))
        self.assertIn('data-coupang-slot="program"', html)
        self.assertIn("쿠팡 파트너스 활동의 일환으로", html)
        self.assertIn("ads-partners.coupang.com/g.js", html)
        self.assertNotIn('class="adsbygoogle"', html)

    def test_visitors_get_the_released_mobile_app_and_official_store_link(self):
        html = self.page()
        self.assertIn('id="pd-mobile"', html)
        mobile = html.split('id="pd-mobile"', 1)[1].split("</section>", 1)[0]
        self.assertEqual(mobile.count("<article "), 1)
        self.assertIn("ABCHICKEND Calculator Pro", mobile)
        self.assertIn("iPhone", mobile)
        self.assertIn("iPad", mobile)
        self.assertIn('href="https://apps.apple.com/kr/app/id6846139109"', mobile)
        self.assertIn("무료 다운로드", mobile)
        self.assertIn("선택", mobile)
        self.assertIn("앱 내 구입", mobile)
        self.assertIn("기본", mobile)
        self.assertIn("공학용", mobile)
        self.assertIn("필기", mobile)
        self.assertNotIn("data-pd-", mobile)
        self.assertNotIn(" download", mobile)

    @override_settings(COUPANG_ADS_ENABLED=False)
    def test_mobile_app_remains_public_without_pc_files_or_ads(self):
        ProgramDownload.objects.update(mac_is_public=False, windows_is_public=False)
        html = self.page()
        self.assertIn('class="pd-empty"', html)
        self.assertIn("ABCHICKEND Calculator Pro", html)
        self.assertIn('href="https://apps.apple.com/kr/app/id6846139109"', html)
        self.assertNotIn('class="pd-ads"', html)

    def test_hero_and_seo_include_pc_and_mobile_downloads(self):
        html = self.page()
        hero = html.split('<section class="pd-hero">', 1)[1].split("</section>", 1)[0]
        for text in ("Mac", "Windows", "iPhone", "iPad", "모바일"):
            self.assertIn(text, hero)
        self.assertRegex(html, r"<title>[^<]*PC[^<]*모바일[^<]*</title>")
        for attribute in ('name="description"', 'property="og:title"', 'property="og:description"'):
            self.assertRegex(html, rf'<meta {attribute} content="[^"]*모바일[^"]*">')

    def test_public_windows_and_mac_keep_counted_download_controls(self):
        pdf = ProgramDownload.objects.get(slug="chickenbananalab-pdf")
        pdf.windows_is_public = True
        pdf.windows_download_count = 23
        pdf.save()
        html = self.page()
        for platform, count in (("mac", 57), ("windows", 23)):
            self.assertIn(f'href="/api/program-downloads/chickenbananalab-pdf/{platform}/get/"', html)
            self.assertIn(f'download data-pd-download="chickenbananalab-pdf:{platform}"', html)
            self.assertIn(f"{count}회 다운로드", html)
        self.assertIn("ChickenBananaLabPDF_Setup_v1.2.2.exe", html)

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
        for name in ("ABCHICKEND CUT", "ABCHICKEND PDF", "ABCHICKEND SS", "ABCHICKEND ZIP", "ABCHICKEND VIEWER"):
            self.assertIn(name, html)
        for slug in ("cut", "pdf", "ss", "zip", "viewer"):
            for platform in ("mac", "windows"):
                for control in ("upload", "publish", "delete", "file"):
                    self.assertIn(
                        f'data-pd-{control} data-slug="chickenbananalab-{slug}" data-platform="{platform}"',
                        html,
                    )
        self.assertIn('data-platform="mac" data-action="hidden"', html)
        self.assertIn('data-platform="windows" data-action="public"', html)
        self.assertIn("ABCHICKEND Calculator Pro", html)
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
