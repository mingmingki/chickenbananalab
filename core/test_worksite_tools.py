"""건설실무 도구 페이지(/tools/)와 양식 내려받기."""
import zipfile
from datetime import timedelta
from io import BytesIO
from urllib.parse import quote

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core import worksite_forms as wf
from core.calc_models import FormDownloadStat
from core.worksite_views import FORM_DIR, download_stats, record_download

BROWSER = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"


def body(response):
    return b"".join(response.streaming_content)


@override_settings(SITE_DOMAIN="www.chickenbananalab.com")
class WorksitePageTests(TestCase):
    def test_page_lists_programs_and_every_form(self):
        response = self.client.get(reverse("worksite_tools"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn('href="/calc/"', html)
        self.assertIn('href="/calc/concrete/"', html)
        self.assertIn('href="/quantity/"', html)
        for form in wf.FORMS:
            self.assertIn(form["title"], html)
            self.assertIn(f'data-wt-open="{form["slug"]}"', html)
            self.assertIn(reverse("worksite_form_download", args=[form["slug"], "pdf"]), html)
        self.assertIn('id="wtFormModal"', html)
        self.assertIn("from=tools#ask", html)

    def test_home_has_tools_card_and_footer_link(self):
        html = self.client.get("/").content.decode("utf-8")
        self.assertIn('href="/tools/"', html)
        self.assertIn("<strong>실무도구</strong>", html)
        self.assertIn("실무도구 · 양식", html)

    def test_sitemap_lists_tools_page(self):
        xml = self.client.get("/sitemap.xml").content.decode("utf-8")
        self.assertIn("/tools/</loc>", xml)
        self.assertNotIn("/tools/forms/", xml)


class FormFileTests(TestCase):
    def test_every_form_has_all_files(self):
        magic = {"pdf": b"%PDF", "docx": b"PK", "hwpx": b"PK", "hwp": bytes.fromhex("d0cf11e0")}
        for form in wf.FORMS:
            preview = FORM_DIR / f"{form['slug']}.jpg"
            self.assertTrue(preview.is_file(), preview)
            self.assertEqual(preview.read_bytes()[:2], b"\xff\xd8")
            for fmt in wf.FORMAT_KEYS:
                path = FORM_DIR / wf.stored_name(form["slug"], fmt)
                self.assertTrue(path.is_file(), path)
                self.assertEqual(path.read_bytes()[: len(magic[fmt])], magic[fmt], path)

    def test_pdfs_are_one_page(self):
        import re

        for form in wf.FORMS:
            data = (FORM_DIR / wf.stored_name(form["slug"], "pdf")).read_bytes()
            self.assertEqual(len(re.findall(rb"/Type\s*/Page[^s]", data)), 1, form["slug"])

    def test_office_files_carry_the_form_title(self):
        for form in wf.FORMS:
            with zipfile.ZipFile(FORM_DIR / wf.stored_name(form["slug"], "docx")) as docx:
                xml = docx.read("word/document.xml").decode("utf-8")
            first_word = form["title"].split(" ")[0]
            self.assertTrue(first_word in xml or " ".join(first_word) in xml, form["slug"])
            with zipfile.ZipFile(FORM_DIR / wf.stored_name(form["slug"], "hwpx")) as hwpx:
                self.assertEqual(hwpx.read("mimetype"), b"application/hwp+zip")
                section = hwpx.read("Contents/section0.xml").decode("utf-8")
            self.assertTrue(first_word in section or " ".join(first_word) in section, form["slug"])


class DownloadTests(TestCase):
    def get(self, slug, fmt, agent=BROWSER):
        return self.client.get(reverse("worksite_form_download", args=[slug, fmt]), HTTP_USER_AGENT=agent)

    def test_download_sends_file_with_korean_name_and_counts(self):
        response = self.get("daily-report", "hwpx")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/hwp+zip")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn(quote("작업일보.hwpx"), response["Content-Disposition"])
        self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
        self.assertTrue(body(response).startswith(b"PK"))
        stat = FormDownloadStat.objects.get(form="daily-report", fmt="hwpx")
        self.assertEqual(stat.count, 1)
        self.get("daily-report", "hwpx")
        stat.refresh_from_db()
        self.assertEqual(stat.count, 2)

    def test_every_format_downloads(self):
        for fmt in wf.FORMAT_KEYS:
            response = self.get("tbm-log", fmt)
            self.assertEqual(response.status_code, 200, fmt)
            self.assertEqual(response["Content-Type"], wf.FORMAT_MIME[fmt])
            body(response)
        self.assertEqual(FormDownloadStat.objects.filter(form="tbm-log").count(), len(wf.FORMAT_KEYS))

    def test_bots_and_staff_are_not_counted(self):
        body(self.get("daily-report", "pdf", agent="Mozilla/5.0 (compatible; Googlebot/2.1)"))
        body(self.get("daily-report", "pdf", agent=""))
        staff = get_user_model().objects.create_user("owner", password="x", is_staff=True)
        self.client.force_login(staff)
        body(self.get("daily-report", "pdf"))
        self.assertFalse(FormDownloadStat.objects.exists())

    def test_head_does_not_count(self):
        response = self.client.head(reverse("worksite_form_download", args=["daily-report", "pdf"]), HTTP_USER_AGENT=BROWSER)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(FormDownloadStat.objects.exists())

    def test_unknown_form_or_format_is_404(self):
        self.assertEqual(self.get("no-such-form", "pdf").status_code, 404)
        self.assertEqual(self.get("daily-report", "exe").status_code, 404)
        self.assertEqual(self.get("daily-report", "jpg").status_code, 404)
        self.assertEqual(self.client.get(reverse("worksite_form_preview", args=["no-such-form"])).status_code, 404)

    def test_preview_image(self):
        response = self.client.get(reverse("worksite_form_preview", args=["risk-assessment"]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertTrue(body(response).startswith(b"\xff\xd8"))

    def test_download_stats_week_and_month(self):
        now = timezone.now()
        record_download("daily-report", "pdf", now=now)
        record_download("daily-report", "docx", now=now)
        record_download("daily-report", "pdf", now=now - timedelta(days=20))
        record_download("tbm-log", "hwpx", now=now - timedelta(days=40))
        rows = {row["slug"]: row for row in download_stats(now=now)}
        self.assertEqual(rows["daily-report"]["week"]["total"], 2)
        self.assertEqual(rows["daily-report"]["month"]["total"], 3)
        self.assertEqual(rows["daily-report"]["month"]["pdf"], 2)
        self.assertEqual(rows["tbm-log"]["month"]["total"], 0)
        self.assertEqual(download_stats(now=now)[0]["slug"], "daily-report")


class CenterTests(TestCase):
    def test_center_tools_page_shows_form_downloads(self):
        owner = get_user_model().objects.create_superuser("boss", "boss@example.com", "x")
        self.client.force_login(owner)
        record_download("inspection-request", "docx")
        response = self.client.get(reverse("business_tools"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn("현장 양식 내려받기", html)
        self.assertIn("검측 요청서", html)
