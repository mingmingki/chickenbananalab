"""건설실무 도구 페이지(/tools/)와 양식 내려받기."""
import zipfile
from datetime import timedelta
from io import BytesIO
from urllib.parse import quote

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core import calculators as calc
from core import worksite_forms as wf
from core.calc_models import FormDownloadStat
from core.worksite_views import FORM_DIR, download_stats, record_download

BROWSER = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"


def body(response):
    return b"".join(response.streaming_content)


@override_settings(SITE_DOMAIN="www.chickenbananalab.com")
class WorksitePageTests(TestCase):
    def test_landing_has_two_entries(self):
        response = self.client.get(reverse("worksite_tools"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn('href="/calc/concrete/">시작하기</a>', html)
        self.assertIn('href="/tools/forms/daily-report/">사용하기</a>', html)
        self.assertIn("건설계산 시작하기", html)
        self.assertIn("건설양식 사용하기", html)
        for form in wf.FORMS:
            self.assertIn(f'href="/tools/forms/{form["slug"]}/"', html)
        self.assertIn("from=tools#ask", html)

    def test_form_page_has_tabs_preview_and_downloads(self):
        for form in wf.FORMS:
            response = self.client.get(reverse("worksite_form", args=[form["slug"]]))
            self.assertEqual(response.status_code, 200, form["slug"])
            html = response.content.decode("utf-8")
            self.assertIn(f"<h1>{form['title']} 양식", html)
            self.assertIn(f'href="/tools/forms/{form["slug"]}/" class="is-on" aria-current="page"', html)
            self.assertEqual(html.count('aria-current="page"'), 1)
            for other in wf.FORMS:
                self.assertIn(f'href="/tools/forms/{other["slug"]}/"', html)
            self.assertIn(reverse("worksite_form_preview", args=[form["slug"]]), html)
            for fmt in wf.FORMAT_KEYS:
                self.assertIn(reverse("worksite_form_download", args=[form["slug"], fmt]), html)
            self.assertIn("양식 구성", html)
            self.assertIn(f"from=form-{form['slug']}#ask", html)

    def test_form_page_lists_check_items(self):
        html = self.client.get(reverse("worksite_form", args=["rebar-inspection"])).content.decode("utf-8")
        self.assertIn("피복두께, 스페이서 설치", html)
        self.assertIn("시공자 · 검측자 · 감리 · 감독", html)

    def test_every_form_page_has_a_how_to_guide(self):
        from core import worksite_form_guides as guides
        self.assertEqual(set(guides.GUIDES), {form["slug"] for form in wf.FORMS})
        for form in wf.FORMS:
            guide = guides.GUIDES[form["slug"]]
            for key in ("when", "fields", "mistakes", "example"):
                self.assertTrue(guide[key], (form["slug"], key))
            html = self.client.get(f"/tools/forms/{form['slug']}/").content.decode()
            self.assertIn(f"{form['title']} 쓰는 법", html)
            self.assertIn("현장에서 자주 틀리는 곳", html)
            self.assertIn("작성 예시", html)

    def test_guide_links_only_public_posts(self):
        from core.models import Post
        public = Post.objects.create(pk=836, category="construction_work", title="파이프 서포트 설치", content="<p>본문</p>", is_published=True)
        Post.objects.create(pk=833, category="construction_work", title="숨긴 동바리 글", content="<p>본문</p>", is_published=False)
        html = self.client.get("/tools/forms/formwork-shoring-check/").content.decode()
        self.assertIn("같이 읽으면 좋은 글", html)
        self.assertIn(public.get_absolute_url(), html)
        self.assertNotIn("숨긴 동바리 글", html)
        html = self.client.get("/tools/forms/daily-report/").content.decode()
        self.assertNotIn("같이 읽으면 좋은 글", html)

    def test_forms_index_redirects_to_first_form(self):
        response = self.client.get("/tools/forms/")
        self.assertRedirects(response, "/tools/forms/daily-report/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/tools/forms/no-such-form/").status_code, 404)

    def test_calculator_pages_have_the_same_tabs(self):
        html = self.client.get("/calc/rebar-weight/").content.decode("utf-8")
        self.assertIn('class="wt-seg-tab is-on" href="/calc/concrete/" aria-current="true">건설계산</a>', html)
        self.assertIn('class="wt-seg-tab" href="/tools/forms/daily-report/">건설양식</a>', html)
        self.assertIn('href="/calc/rebar-weight/" class="is-on" aria-current="page" title="철근 중량 계산기">철근</a>', html)
        self.assertIn('href="/quantity/" class=" is-extra">AI 수량산출', html)
        hub = self.client.get("/calc/").content.decode("utf-8")
        self.assertIn("wt-seg-tab is-on", hub)
        self.assertNotIn('aria-current="page"', hub)

    def test_inquiry_from_a_form_page_gets_a_readable_label(self):
        from core.calculators import source_label

        self.assertEqual(source_label("form-tbm-log"), "TBM 일지 양식 화면")

    def test_home_has_tools_card_and_footer_link(self):
        html = self.client.get("/").content.decode("utf-8")
        self.assertIn('href="/tools/"', html)
        # 2026-12-19: 위 카테고리 칸이 아니라 아래 서비스 카드(건설 실무도구)에 있다.
        self.assertNotIn("<strong>실무도구</strong>", html)
        section = html[html.index('<section class="cbl-svc-group"'):html.index("</section>", html.index('<section class="cbl-svc-group"'))]
        card = section[section.index("cbl-svc-card--tools"):]
        self.assertIn('<h2 class="cbl-svc-title">건설 실무도구<span class="cbl-tools-badge">무료</span></h2>', card)
        self.assertIn('class="cbl-svc-btn" href="/tools/"', card)
        # 계산기와 양식은 카드에서 바로 열린다. 넘치는 것은 +N(전체 목록)으로 간다.
        for tool in calc.TOOLS:
            self.assertIn(f'href="/calc/{tool["slug"]}/"', card)
        for form in wf.FORMS:
            self.assertIn(f'href="/tools/forms/{form["slug"]}/"', card)
        self.assertIn('href="/calc/" aria-label="건설계산 전체 보기"', card)
        self.assertIn('href="/tools/#qi-forms" aria-label="건설양식 전체 보기"', card)
        self.assertIn("실무도구 · 양식", html)

    def test_home_card_shortcuts_list_every_tool_once_in_site_order(self):
        from core import worksite_nav

        data = worksite_nav.home_card()
        self.assertEqual(sorted(tab["slug"] for tab in data["calc"]), sorted(tool["slug"] for tool in calc.TOOLS))
        self.assertEqual(sorted(tab["slug"] for tab in data["forms"]), sorted(form["slug"] for form in wf.FORMS))
        self.assertEqual([tab["slug"] for tab in data["calc"][:3]], ["concrete", "rebar-weight", "mortar"])
        self.assertEqual([tab["slug"] for tab in data["forms"][:2]], ["daily-report", "tbm-log"])
        self.assertNotIn("quantity", [tab["slug"] for tab in data["calc"]])
        self.assertEqual(data["calc"][2]["name"], "몰탈·레미탈")

    def test_sitemap_lists_tools_page(self):
        xml = self.client.get("/sitemap.xml").content.decode("utf-8")
        self.assertIn("/tools/</loc>", xml)
        for form in wf.FORMS:
            self.assertIn(f"/tools/forms/{form['slug']}/</loc>", xml)
        self.assertNotIn("/preview.jpg", xml)
        self.assertNotIn("/pdf/</loc>", xml)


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
