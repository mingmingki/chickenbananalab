"""자동글 끝 '출처' 목록(2026-12-08)."""

import json
from datetime import date
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from core.management.commands import run_ai_auto_writer as writer
from core.models import AIAutoKeywordQueue, Post
from core.post_sources import add_source_section, sources_from_context
from core.test_auto_post_quality import guide_html

DAY = date(2026, 12, 8)


def context(**values):
    return json.dumps(values, ensure_ascii=False)


class SourceListTests(SimpleTestCase):
    def test_article_and_official_sources_are_listed_once_without_tracking_tags(self):
        entries = sources_from_context(context(
            source="웹 검색",
            source_url="https://www.molit.go.kr/USR/law/m_46/dtl.jsp?r_id=10202&utm_source=openai",
            sources=[
                {"title": "국토교통부공고 제2026-1606호", "url": "https://www.molit.go.kr/USR/law/m_46/dtl.jsp?r_id=10202", "date": "2026-12-04"},
                {"title": "주소 아님", "url": "javascript:alert(1)"},
                {"title": "SBS Biz", "url": "https://biz.sbs.co.kr/amp/article/20000323687"},
            ],
            published_at="2026-12-08T09:00:00",
        ))
        self.assertEqual(entries, [
            {"title": "www.molit.go.kr", "url": "https://www.molit.go.kr/USR/law/m_46/dtl.jsp?r_id=10202", "date": ""},
            {"title": "SBS Biz", "url": "https://biz.sbs.co.kr/amp/article/20000323687", "date": ""},
        ])

    def test_section_is_added_with_titles_dates_and_the_check_day(self):
        html = add_source_section("<p>본문</p>", context(sources=[
            {"title": "입법예고 <공고>", "url": "https://opinion.lawmaking.go.kr/gcom/ogLmPp/88996", "date": "2026-10-12"},
        ]), checked_on=DAY)
        self.assertIn("<h2>출처</h2>", html)
        self.assertIn('<a href="https://opinion.lawmaking.go.kr/gcom/ogLmPp/88996" target="_blank" rel="noopener nofollow">입법예고 &lt;공고&gt;</a> · 게시일 2026-10-12', html)
        self.assertIn("2026년 12월 8일 기준으로 확인했습니다", html)

    def test_section_goes_inside_the_post_style_wrapper(self):
        body = '<div class="cbl-ai-human-style cbl-human-theme-teal">\n<p>본문</p>\n</div>'
        html = add_source_section(body, context(source="기사", source_url="https://news.example/1"), checked_on=DAY)
        self.assertTrue(html.startswith('<div class="cbl-ai-human-style'))
        self.assertTrue(html.endswith("기준으로 확인했습니다.</p>\n</div>"))
        self.assertEqual(html.count("</div>"), 1)

    def test_links_already_in_the_body_are_not_repeated(self):
        body = '<p>참고: <a href="https://news.example/1">기사</a></p>'
        self.assertEqual(add_source_section(body, context(source_url="https://news.example/1")), body)
        self.assertEqual(add_source_section(body, "{}"), body)
        self.assertEqual(add_source_section(body, "not json"), body)


class WriterSourceTests(TestCase):
    def test_saved_post_ends_with_the_source_list_the_reviewer_sees(self):
        item = AIAutoKeywordQueue.objects.create(
            category="bim", keyword="Revit 패밀리 정리 순서", status="waiting",
            news_context=context(source="한수원 SC 구조 실증 완료", source_url="https://www.inews24.com/view/2031933"),
        )
        ai_data = {"title": "Revit 패밀리 정리 순서", "content": guide_html(), "category": "bim", "tags": ""}
        with mock.patch.object(writer, "generate_ai_post", return_value=ai_data), \
                mock.patch.object(writer, "ensure_auto_post_quality", wraps=writer.ensure_auto_post_quality) as review:
            call_command("run_ai_auto_writer", "--force", stdout=StringIO())
        item.refresh_from_db()
        self.assertEqual(item.status, "done", item.error_message)
        self.assertIn('href="https://www.inews24.com/view/2031933"', review.call_args.args[0]["content"])
        self.assertIn("<h2>출처</h2>", Post.objects.get().content)


class ReviewerSeesLinksTests(SimpleTestCase):
    def test_review_text_keeps_link_addresses(self):
        from core.auto_post_quality import review_text

        html = add_source_section('<p>본문</p>', context(sources=[
            {"title": "국토교통부공고 제2026-1606호", "url": "https://www.molit.go.kr/USR/law/m_46/dtl.jsp?r_id=10202&amp=1", "date": "2026-12-04"},
        ]), checked_on=DAY)
        text = review_text(html)
        self.assertIn("## 출처", text)
        self.assertIn("- 국토교통부공고 제2026-1606호 (https://www.molit.go.kr/USR/law/m_46/dtl.jsp?r_id=10202&amp=1) · 게시일 2026-12-04", text)
        self.assertEqual(review_text('<p>그냥 <a href="#top">위로</a></p>'), "그냥 위로")
