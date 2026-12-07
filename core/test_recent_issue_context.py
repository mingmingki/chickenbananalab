"""본문 작성 전 '최근 이슈' 조회는 실제 검색 근거가 있을 때만 본문에 넣는다."""

from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from core import ai_writer

ISSUE_TEXT = "* 2026년 11월 4일 고용노동부가 「사업장 위험성평가에 관한 지침」 전부개정 고시를 시행했다. (고용노동부)"


def fake_response(text, chunks=1):
    metadata = SimpleNamespace(grounding_chunks=[SimpleNamespace(web=SimpleNamespace(uri="https://x", title="moel.go.kr"))] * chunks)
    return SimpleNamespace(text=text, candidates=[SimpleNamespace(grounding_metadata=metadata, content=None)])


class RecentIssueContextTests(SimpleTestCase):
    def lookup(self, response):
        client = mock.Mock()
        client.models.generate_content.return_value = response
        with mock.patch.object(ai_writer, "get_gemini_client", return_value=client), \
                mock.patch.object(ai_writer, "GEMINI_USE_GOOGLE_SEARCH", True):
            context = ai_writer.build_recent_issue_context(
                category="construction_work", keywords="건설현장 위험성평가",
                planned_title="건설현장 위험성평가 개정 고시에 맞춰 바꿀 점검 항목",
            )
        return context, client.models.generate_content

    def test_searched_answer_is_used(self):
        context, generate = self.lookup(fake_response(ISSUE_TEXT))
        self.assertEqual(context, ISSUE_TEXT)
        call = generate.call_args.kwargs
        self.assertEqual(call["model"], ai_writer.RECENT_ISSUE_MODEL)
        self.assertTrue(call["config"].tools[0].google_search)

    def test_answer_without_search_evidence_is_not_used(self):
        # 검색을 건너뛴 답은 모델 기억으로 지어낸 '최근 이슈'일 수 있다.
        context, _generate = self.lookup(fake_response(ISSUE_TEXT, chunks=0))
        self.assertEqual(context, "")

    def test_no_relevant_issue_stays_empty(self):
        context, _generate = self.lookup(fake_response("NO_RELEVANT_RECENT_ISSUE"))
        self.assertEqual(context, "")

    def test_search_turned_off_skips_the_lookup(self):
        client = mock.Mock()
        with mock.patch.object(ai_writer, "get_gemini_client", return_value=client), \
                mock.patch.object(ai_writer, "GEMINI_USE_GOOGLE_SEARCH", False):
            self.assertEqual(ai_writer.build_recent_issue_context(keywords="건설현장 위험성평가"), "")
        client.models.generate_content.assert_not_called()
