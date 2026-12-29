"""/program/download/: the page that replaced the home "프로그램 리스트" popup (2026-12-13)."""
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings

from .mobile_apps import MOBILE_APPS
from .models import ProgramDownload
from .post_tools_models import PostToolClick
from .program_downloads import PROGRAM_DEFINITIONS, _ensure_programs, _version_from_filename
from .site_language import EN_TEXT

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

    def test_visitors_get_every_released_app_with_counted_links_to_the_store(self):
        html = self.page()
        mobile = html.split('id="pd-mobile"', 1)[1].split("</section>", 1)[0]
        self.assertEqual(mobile.count("<article "), len(MOBILE_APPS))
        for app in MOBILE_APPS:
            self.assertIn(app["name"], mobile)
            self.assertIn(f'href="/go/tool/{app["key"]}/"', mobile)
            self.assertIn(f'data-store-url="https://apps.apple.com/kr/app/id{app["store_id"]}"', mobile)
            self.assertIn(f'core/images/apps/{app["icon"]}.webp', mobile)
            self.assertIsNotNone(finders.find(f'core/images/apps/{app["icon"]}.webp'), app["icon"])
        for text in ("iPhone", "iPad", "무료 다운로드", "선택", "앱 내 구입", "공학용", "PRO: 손글씨"):
            self.assertIn(text, mobile)
        self.assertNotIn("data-pd-", mobile)
        self.assertNotIn(" download", mobile)
        self.assertIn(f"모바일 앱 <b>{len(MOBILE_APPS)}개</b>", html)

    def test_every_app_text_has_an_english_version(self):
        for app in MOBILE_APPS:
            for text in (app["tagline"], app["note"], app["box_text"], *app["features"]):
                self.assertIn(text, EN_TEXT)

    def test_store_link_counts_a_person_and_opens_the_app_store(self):
        for app in MOBILE_APPS:
            response = self.client.get(f'/go/tool/{app["key"]}/', HTTP_USER_AGENT="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1")
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response["Location"], f'https://apps.apple.com/kr/app/id{app["store_id"]}')
        self.assertEqual(PostToolClick.objects.filter(post_id=None).count(), len(MOBILE_APPS))

    @override_settings(COUPANG_ADS_ENABLED=False)
    def test_mobile_app_remains_public_without_pc_files_or_ads(self):
        ProgramDownload.objects.update(mac_is_public=False, windows_is_public=False)
        html = self.page()
        self.assertIn('class="pd-empty"', html)
        self.assertIn("ABCHICKEND Calculator Pro", html)
        self.assertIn('href="/go/tool/app/"', html)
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

    def upload(self, mac="", windows=""):
        for key, stem in (("pdf", "PDF"), ("ss", "SS"), ("zip", "ZIP")):
            program = ProgramDownload.objects.get(slug=f"chickenbananalab-{key}")
            program.mac_file.save(mac.format(stem), ContentFile(b"x" * 2048), save=False)
            program.windows_file.save(windows.format(stem), ContentFile(b"y"), save=False)
            program.mac_is_public = program.windows_is_public = True
            program.save()

    def check_new(self, html, which, platforms):
        """Words and pictures of the new editions are on the page, exist, and have English."""
        for definition in PROGRAM_DEFINITIONS:
            new = definition.get("new")
            if not new or definition["slug"].endswith("-cut"):      # CUT has a test of its own
                continue
            self.assertIn(definition["app_icon"], html)
            self.assertIsNotNone(finders.find(definition["app_icon"]))
            texts = [f if isinstance(f, str) else f[which] for f in new["features"]]
            for platform in platforms:
                path, alt = new["shots"][platform]
                self.assertIn(path, html)
                self.assertIsNotNone(finders.find(path), path)
                texts += [alt, new["requires"][platform]]
            for text in (*texts, "새로 만들었어요"):
                self.assertIn(text, html)
                self.assertIn(text, EN_TEXT)

    def test_new_mac_edition_shows_its_own_features_logo_and_picture(self):
        old = self.page()
        self.assertNotIn("새로 만들었어요", old)          # 1.x file: old text only
        self.assertIn("암호가 걸린 PDF 열기", old)
        self.upload("ABCHICKEND_{}_v2.0.0_macOS_universal.dmg", "ChickenBananaLab{}_Setup_v1.2.2.exe")
        html = self.page()
        self.assertEqual(html.count("새로 만들었어요"), 3)
        self.assertEqual(html.count("Mac 2.0 <"), 0)
        self.assertEqual(html.count("Mac v2.0 <"), 3)
        self.assertEqual(html.count("Windows 기능 보기"), 3)
        self.assertEqual(html.count("macOS 14 이상"), 3)
        self.assertNotIn("Windows 10 이상", html)
        self.assertNotIn("pd-shot-tabs\"", html)
        self.assertIn("Apple 실리콘·Intel Mac 공용", html)
        self.assertIn("ABCHICKEND_PDF_v2.0.0_macOS_universal.dmg", html)
        self.assertIn("v2.0.0", html)
        self.check_new(html, "mac", ["mac"])
        self.assertIn("Windows 기능 보기", EN_TEXT)
        self.assertIn("Apple 실리콘·Intel Mac 공용", EN_TEXT)

    def test_both_new_editions_share_one_list_and_have_a_picture_each(self):
        self.upload("ABCHICKEND_{}_v2.0.0_macOS_universal.dmg", "ABCHICKEND_{}_v2.0.0_Windows_x64_Setup.exe")
        html = self.page()
        self.assertEqual(html.count("새로 만들었어요"), 3)
        self.assertEqual(html.count("Mac·Windows v2.0 <"), 3)
        self.assertNotIn("Windows 기능 보기", html)
        self.assertNotIn("Mac 기능 보기", html)
        self.assertEqual(html.count("macOS 14 이상"), 3)
        self.assertEqual(html.count("Windows 10 이상"), 3)
        self.assertEqual(html.count("64비트 Windows용"), 3)
        self.assertEqual(html.count('data-pd-shot="windows"'), 3)
        self.assertEqual(html.count('data-pd-picture="windows" hidden'), 3)
        self.assertIn("function showShot", html)          # visitors get the switch, not only staff
        self.assertIn("Finder·탐색기 오른쪽 클릭 메뉴에서 바로 압축·풀기", html)
        self.check_new(html, "both", ["mac", "windows"])

    def test_new_windows_edition_alone(self):
        self.upload("ChickenBananaLab{}_v1.2.2_macOS_arm64.dmg", "ABCHICKEND_{}_v2.0.0_Windows_x64_Setup.exe")
        html = self.page()
        self.assertEqual(html.count("Windows v2.0 <"), 3)
        self.assertEqual(html.count("Mac 기능 보기"), 3)
        self.assertNotIn("macOS 14 이상", html)
        self.check_new(html, "windows", ["windows"])
        self.assertIn("Mac 기능 보기", EN_TEXT)

    def test_cut_shows_its_features_for_the_systems_it_has(self):
        new = next(d for d in PROGRAM_DEFINITIONS if d["slug"].endswith("-cut"))["new"]
        cut = ProgramDownload.objects.get(slug="chickenbananalab-cut")
        self.assertNotIn(new["features"][0], self.page())
        for platform, name in (("mac", "ABCHICKEND_CUT_v1.0.0_macOS_universal.dmg"), ("windows", "ABCHICKEND_CUT_v1.0.0_Windows_x64_Setup.exe")):
            getattr(cut, f"{platform}_file").save(name, ContentFile(b"x"), save=False)
            setattr(cut, f"{platform}_is_public", True)
            cut.save()
            html = self.page()
            self.assertIn(name, html)
            self.assertIn("core/images/programs/cut.webp", html)
            for feature in new["features"]:
                for text in ([feature] if isinstance(feature, str) else feature.values()):
                    self.assertIn(text, EN_TEXT)
                if isinstance(feature, str):
                    self.assertIn(feature, html)
            for system, (path, alt) in new["shots"].items():
                self.assertIsNotNone(finders.find(path), path)
                self.assertIn(alt, EN_TEXT)
                self.assertEqual(path in html, bool(getattr(cut, f"{system}_file")))
        self.assertIn("Mac·Windows v1.0 <", html)

    def test_new_mac_text_waits_for_a_public_new_file(self):
        pdf = ProgramDownload.objects.get(slug="chickenbananalab-pdf")
        pdf.mac_file.save("ABCHICKEND_PDF_v2.0.0_macOS_universal.dmg", ContentFile(b"x"), save=False)
        pdf.mac_is_public, pdf.windows_is_public = False, True
        pdf.save()
        html = self.page()
        self.assertNotIn("새로 만들었어요", html)
        self.assertIn("암호가 걸린 PDF 열기", html)
