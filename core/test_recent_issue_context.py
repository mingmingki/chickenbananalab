"""본문 작성 전 '최근 이슈' 조회는 실제 웹 검색 출처가 있을 때만 본문에 넣는다."""

from unittest import mock

from core import ai_writer
from core.test_gpt_ai import GptTestCase, citation, search_response

ISSUE_TEXT = "* 2026년 11월 4일 고용노동부가 「사업장 위험성평가에 관한 지침」 전부개정 고시를 시행했다. (고용노동부)"
CITED_TEXT = ISSUE_TEXT + " ([moel.go.kr](https://moel.go.kr/a))"


def cited_response(text=CITED_TEXT):
    marker = "([moel.go.kr](https://moel.go.kr/a))"
    cites = [citation(text, marker, "https://moel.go.kr/a", "moel.go.kr")] if marker in text else []
    return search_response(text, cites)


class RecentIssueContextTests(GptTestCase):
    def lookup(self, response):
        self.client.responses.create.return_value = response
        with mock.patch.object(ai_writer, "USE_WEB_SEARCH", True):
            return ai_writer.build_recent_issue_context(
                category="construction_work", keywords="건설현장 위험성평가",
                planned_title="건설현장 위험성평가 개정 고시에 맞춰 바꿀 점검 항목",
            )

    def test_searched_answer_is_used_without_link_marks(self):
        self.assertEqual(self.lookup(cited_response()), ISSUE_TEXT)
        call = self.client.responses.create.call_args.kwargs
        self.assertEqual(call["model"], ai_writer.RECENT_ISSUE_MODEL)
        self.assertEqual((call["tools"], call["max_tool_calls"]), ([{"type": "web_search"}], 1))

    def test_answer_without_search_evidence_is_not_used(self):
        # 검색을 건너뛴 답은 모델 기억으로 지어낸 '최근 이슈'일 수 있다.
        self.assertEqual(self.lookup(search_response(ISSUE_TEXT, searched=False)), "")

    def test_no_relevant_issue_stays_empty(self):
        self.assertEqual(self.lookup(search_response("NO_RELEVANT_RECENT_ISSUE", listed=[("x", "https://x")])), "")

    def test_search_turned_off_skips_the_lookup(self):
        with mock.patch.object(ai_writer, "USE_WEB_SEARCH", False):
            self.assertEqual(ai_writer.build_recent_issue_context(keywords="건설현장 위험성평가"), "")
        self.client.responses.create.assert_not_called()
