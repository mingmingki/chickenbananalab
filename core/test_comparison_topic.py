"""제품 사양표(CPU·메모리·배터리)는 글 주제가 제품 비교일 때만 넣는다."""

from django.test import SimpleTestCase

from core import ai_writer

RECENT = """최근 글 제목(같은 틀 금지):
- iOS·iPadOS 27.2 App Replacement: 건설·BIM 현장 앱 이전 실무
- 맥북 에어와 노트북 비교 추천
제품 비교 글이면 차이를 표로 정리한다."""


class ComparisonTopicTests(SimpleTestCase):
    def test_recent_titles_do_not_force_spec_table(self):
        # 2026-12-20 글 843에 CPU·메모리 표가 들어간 상황 그대로
        self.assertFalse(ai_writer.is_product_comparison_topic(
            "bim", "BIM자격증", "natural", RECENT, "BIM자격증 포트폴리오, 수정 전후까지 보여주기"))
        content = "<h2>검토 항목</h2><p>본문</p>"
        self.assertEqual(ai_writer.ensure_required_comparison_table(
            content, "bim", "BIM자격증", "natural", RECENT, "BIM자격증 포트폴리오"), content)

    def test_construction_equipment_gets_no_cpu_table(self):
        self.assertFalse(ai_writer.is_product_comparison_topic(
            "construction_work", "건설장비 비교", "natural", "", "굴착기와 로더 장비 차이"))

    def test_real_device_comparison_still_gets_table(self):
        self.assertTrue(ai_writer.is_product_comparison_topic(
            "tech", "맥북 에어 노트북 비교", "natural", "", "맥북 에어 vs XPS 13"))
