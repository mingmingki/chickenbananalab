import json
import re
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from core import naver_export
from core.models import Post

ORIGIN = "https://www.abchickend.com"

AI_POST = """<div class="cbl-ai-human-style cbl-human-theme-violet">
<p>첫 문단 <mark class="yellow-highlight">핵심 문장</mark>과 <span class="blue-point">파란 글씨</span>.</p>
<p class="cbl-ai-emphasis-box"><a href="https://example.com/a" target="_blank">출처 링크</a>를 함께 보세요.</p>
<h2>소제목 하나</h2>
<ul>
<li><strong class="cbl-ai-point cbl-point-violet">코드 리뷰:</strong> 새 의존성을 읽습니다.</li>
<li>두 번째 <span class="cbl-ai-highlight cbl-highlight-sky">하늘색</span> 항목
  <ul><li>안쪽 항목</li></ul>
</li>
</ul>
<ol><li>하나</li><li>둘</li></ol>
<p>
<div class="ai-inline-image-block">
    <img src="/media/post_inline_images/a.jpg" alt="흐름 그림">
    <p class="ai-inline-image-caption">흐름 그림 설명</p>
</div>
</p>
<table class="info-table"><thead><tr><th>항목</th><th>내용</th></tr></thead>
<tbody><tr><td>응답</td><td><b>필수</b> 필드</td></tr></tbody></table>
<blockquote><p>인용 문단</p></blockquote>
<script>alert(1)</script><button>눌러</button><input value="x">
<h2>출처</h2>
<ul class="post-sources"><li><a href="https://example.com/src">자료 제목</a></li></ul>
</div>"""


def build(content, tags=""):
    post = SimpleNamespace(content=content, tag_list=[t.strip() for t in tags.split(",") if t.strip()])
    return naver_export.build(post, ORIGIN)


class NaverExportTests(TestCase):
    def setUp(self):
        self.out = build(AI_POST, "애플 Xcode, 에이전틱 코딩,AI 개발, 애플 Xcode")
        self.html = self.out["html"]

    def test_no_css_classes_scripts_or_form_controls_survive(self):
        self.assertNotIn("class=", self.html)
        self.assertNotIn("<script", self.html)
        self.assertNotIn("alert(1)", self.html)
        self.assertNotIn("<button", self.html)
        self.assertNotIn("<input", self.html)
        self.assertNotIn("눌러", self.html)

    def test_emphasis_box_uses_theme_colours_inline(self):
        self.assertIn(
            '<div style="border-left:4px solid #7c3aed;padding:1em 1.25em;background-color:#f7f3fe;border-radius:4px;">'
            '<p style="margin:0;line-height:1.8;"><a href="https://example.com/a"',
            self.html,
        )

    def test_point_and_highlight_text_keep_their_look(self):
        self.assertIn('<span style="background-color:#fde68a;font-weight:bold;">핵심 문장</span>', self.html)
        self.assertIn('<span style="font-weight:bold;color:#1d4ed8;">파란 글씨</span>', self.html)
        self.assertIn(
            '<strong style="font-weight:bold;color:#7c3aed;text-decoration:underline;">코드 리뷰:</strong>', self.html
        )
        self.assertIn('<span style="background-color:#d1e5fe;font-weight:bold;">하늘색</span>', self.html)

    def test_headings_get_a_spacer_and_inline_size(self):
        self.assertIn('<p>&nbsp;</p>\n<h2 style="font-size:1.5em;font-weight:bold;line-height:1.4;">소제목 하나</h2>', self.html)

    def test_lists_become_bulleted_paragraphs(self):
        self.assertNotIn("<ul", self.html)
        self.assertNotIn("<li", self.html)
        self.assertIn("• <strong", self.html)
        self.assertIn("&nbsp;&nbsp;&nbsp;&nbsp;◦ 안쪽 항목</p>", self.html)
        self.assertIn(">1. 하나</p>", self.html)
        self.assertIn(">2. 둘</p>", self.html)
        self.assertIn('• <a href="https://example.com/src" style="color:#2563eb;text-decoration:underline;">자료 제목</a>', self.html)

    def test_images_are_absolute_with_caption_below(self):
        self.assertIn(
            '<div style="text-align:center;"><img src="https://www.abchickend.com/media/post_inline_images/a.jpg" '
            'alt="흐름 그림" style="max-width:100%;height:auto;"></div>\n'
            '<p style="text-align:center;font-size:0.85em;color:#6b7280;line-height:1.6;">흐름 그림 설명</p>',
            self.html,
        )
        self.assertEqual(self.html.count("<img"), 1)
        self.assertEqual(self.html.count("흐름 그림 설명"), 1)

    def test_tables_and_quotes_are_styled_inline(self):
        self.assertIn('<th style="border:1px solid #94a3b8;padding:8px 10px;text-align:center;background-color:#e0f2fe;font-weight:bold;">항목</th>', self.html)
        self.assertIn('<td style="border:1px solid #94a3b8;padding:8px 10px;text-align:center;"><strong style="font-weight:bold;">필수</strong> 필드</td>', self.html)
        self.assertIn('background-color:#f7f3fe;border-radius:4px;"><p style="line-height:1.8;">인용 문단</p></div>', self.html)

    def test_tags_end_the_post_as_hashtags_without_spaces(self):
        self.assertTrue(self.html.endswith('<p>&nbsp;</p>\n<p style="line-height:1.8;">#애플Xcode #에이전틱코딩 #AI개발</p>'))
        self.assertTrue(self.out["text"].endswith("#애플Xcode #에이전틱코딩 #AI개발"))

    def test_plain_text_keeps_reading_order(self):
        text = self.out["text"]
        self.assertLess(text.index("첫 문단"), text.index("소제목 하나"))
        self.assertIn("• 코드 리뷰: 새 의존성을 읽습니다.\n• 두 번째 하늘색 항목", text)
        self.assertIn("항목 | 내용", text)
        self.assertNotIn("<", text)

    def test_plain_editor_posts_and_empty_content_work(self):
        out = build('<p>그냥 글</p><div class="editor-image-wrap"><img class="editor-inserted-image" src="https://cdn.example.com/x.png"></div><p></p><p>&nbsp;</p>')
        self.assertEqual(
            out["html"],
            '<p style="line-height:1.8;">그냥 글</p>\n'
            '<div style="text-align:center;"><img src="https://cdn.example.com/x.png" alt="" style="max-width:100%;height:auto;"></div>',
        )
        self.assertEqual(build("")["html"], "")
        self.assertEqual(build("", "")["text"], "")

    def test_javascript_links_are_dropped(self):
        out = build('<p><a href="javascript:alert(1)">눌러 보기</a></p>')
        self.assertEqual(out["html"], '<p style="line-height:1.8;">눌러 보기</p>')


@override_settings(SITE_DOMAIN="www.abchickend.com")
class NaverCopyButtonTests(TestCase):
    def setUp(self):
        self.post = Post.objects.create(
            category="tech_ai_development",
            title="네이버 복사 테스트",
            content=AI_POST,
            tags="애플 Xcode,AI 개발",
            is_published=True,
        )
        self.staff = get_user_model().objects.create_user("boss", password="pw", is_staff=True)

    def page(self, user=None, post=None):
        if user:
            self.client.force_login(user)
        return self.client.get((post or self.post).get_absolute_url(), HTTP_HOST="www.abchickend.com").content.decode()

    def test_staff_sees_the_button_with_the_copy_data(self):
        html = self.page(self.staff)
        self.assertIn('id="cbl-copy-naver-btn"', html)
        self.assertIn("네이버 블로그용 복사", html)
        data = json.loads(re.search(r'<script id="cbl-naver-copy-data" type="application/json">(.*?)</script>', html, re.S).group(1))
        self.assertIn("https://www.abchickend.com/media/post_inline_images/a.jpg", data["html"])
        self.assertTrue(data["text"].endswith("#애플Xcode #AI개발"))

    def test_thumbnail_posts_offer_separate_native_png_and_body_copy(self):
        Post.objects.filter(pk=self.post.pk).update(thumbnail="thumbnails/x.png")
        self.post.refresh_from_db()
        html = self.page(self.staff)
        self.assertIn('data-has-thumbnail="true"', html)
        self.assertIn('id="cbl-copy-naver-body-btn"', html)
        self.assertIn('네이버 블로그용 복사 (1. 사진)', html)
        self.assertIn('2. 네이버 본문 복사', html)
        self.assertIn('new ClipboardItem({ "image/png": createThumbnailBlob() })', html)
        self.assertIn('bindNaverCopy(naverBodyButton, copyNaverFormattedBody', html)
        self.assertNotIn('async function naverThumbnailHtml', html)
        self.assertIn("writeHtmlToClipboard(", html)

    def test_no_thumbnail_keeps_body_only_button(self):
        html = self.page(self.staff)
        self.assertIn('data-has-thumbnail="false"', html)
        self.assertNotIn('id="cbl-copy-naver-body-btn"', html)

    def test_visitors_never_get_the_button_or_data(self):
        html = self.page()
        self.assertNotIn('id="cbl-copy-naver-btn"', html)
        self.assertNotIn('<script id="cbl-naver-copy-data"', html)
        regular = get_user_model().objects.create_user("reader", password="pw")
        self.client.force_login(regular)
        html = self.client.get(self.post.get_absolute_url(), HTTP_HOST="www.abchickend.com").content.decode()
        self.assertNotIn('id="cbl-copy-naver-btn"', html)

    def test_drafts_do_not_show_the_naver_button(self):
        self.post.is_published = False
        self.post.save()
        html = self.page(self.staff)
        self.assertNotIn('id="cbl-copy-naver-btn"', html)
        self.assertIn('id="cbl-copy-body-btn"', html)


class NaverTitleTests(TestCase):
    def test_title_is_left_out_of_the_copy(self):
        post = SimpleNamespace(content="<p>본문</p>", tag_list=["태그"], title='제목 <b>&</b> "따옴표"')
        out = naver_export.build(post, ORIGIN)
        self.assertEqual(out["title"], '제목 <b>&</b> "따옴표"')
        self.assertNotIn("title_html", out)
        self.assertNotIn("제목", out["html"])
        self.assertEqual(out["text"], "본문\n\n#태그")


def png_bytes(colour=(255, 0, 0), size=(40, 20)):
    from io import BytesIO

    from PIL import Image

    buffer = BytesIO()
    Image.new("RGBA", size, colour).save(buffer, "PNG")
    return buffer.getvalue()


@override_settings(SITE_DOMAIN="www.abchickend.com")
class NaverThumbnailUploadTests(TestCase):
    def setUp(self):
        import shutil
        import tempfile

        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.post = Post.objects.create(category="bim", title="썸네일 글", content="<p>본문</p>", is_published=True)
        self.other = Post.objects.create(category="bim", title="다른 글", content="<p>본문</p>", is_published=True)
        self.staff = get_user_model().objects.create_user("boss", password="pw", is_staff=True)

    def upload(self, data, post=None, user="staff", name="thumbnail.png"):
        from django.core.files.uploadedfile import SimpleUploadedFile

        if user == "staff":
            self.client.force_login(self.staff)
        url = reverse_thumb(post or self.post)
        return self.client.post(url, {"image": SimpleUploadedFile(name, data, content_type="image/png")}, HTTP_HOST="www.abchickend.com")

    def files(self):
        import os

        folder = os.path.join(self.media, "naver_thumbnails")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def test_staff_upload_is_saved_and_gets_a_public_address(self):
        response = self.upload(png_bytes())
        self.assertEqual(response.status_code, 200)
        url = response.json()["url"]
        self.assertRegex(url, rf"^https://www\.abchickend\.com/media/naver_thumbnails/post-{self.post.pk}-[0-9a-f]{{16}}\.png$")
        self.assertEqual(self.files(), [url.rsplit("/", 1)[1]])

    def test_only_the_latest_picture_per_post_is_kept(self):
        first = self.upload(png_bytes((255, 0, 0))).json()["url"]
        other = self.upload(png_bytes((0, 0, 255)), post=self.other).json()["url"]
        again = self.upload(png_bytes((255, 0, 0))).json()["url"]
        self.assertEqual(first, again)
        second = self.upload(png_bytes((0, 255, 0))).json()["url"]
        self.assertNotEqual(first, second)
        self.assertEqual(self.files(), sorted([second.rsplit("/", 1)[1], other.rsplit("/", 1)[1]]))

    def test_visitors_and_members_cannot_upload(self):
        self.assertEqual(self.upload(png_bytes(), user=None).status_code, 403)
        member = get_user_model().objects.create_user("reader", password="pw")
        self.client.force_login(member)
        self.assertEqual(self.upload(png_bytes(), user=None).status_code, 403)
        self.assertEqual(self.files(), [])

    def test_only_real_png_pictures_are_accepted(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse_thumb(self.post), HTTP_HOST="www.abchickend.com").status_code, 405)
        self.assertEqual(self.client.post(reverse_thumb(self.post), {}, HTTP_HOST="www.abchickend.com").status_code, 400)
        self.assertEqual(self.upload(b"\xff\xd8\xff\xe0 jpeg").status_code, 400)
        self.assertEqual(self.upload(b"\x89PNG\r\n\x1a\n broken").status_code, 400)
        self.assertEqual(self.files(), [])

    def test_page_data_offers_thumbnail_upload_only_when_a_thumbnail_is_shown(self):
        self.client.force_login(self.staff)
        html = self.client.get(self.post.get_absolute_url(), HTTP_HOST="www.abchickend.com").content.decode()
        data = json.loads(re.search(r'<script id="cbl-naver-copy-data" type="application/json">(.*?)</script>', html, re.S).group(1))
        self.assertNotIn("thumbnail_upload_url", data)
        self.assertEqual(data["title"], "썸네일 글")
        Post.objects.filter(pk=self.post.pk).update(thumbnail="thumbnails/x.png", thumbnail_text="글자")
        html = self.client.get(self.post.get_absolute_url(), HTTP_HOST="www.abchickend.com").content.decode()
        data = json.loads(re.search(r'<script id="cbl-naver-copy-data" type="application/json">(.*?)</script>', html, re.S).group(1))
        self.assertEqual(data["thumbnail_upload_url"], reverse_thumb(self.post))
        self.assertNotIn("title_html", data)
        self.assertNotIn("썸네일 글", data["html"] + data["text"])


def reverse_thumb(post):
    from django.urls import reverse

    return reverse("post_naver_thumbnail", args=[post.pk])
