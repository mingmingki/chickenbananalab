import json
import random
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from core import check_reminders, post_voice
from core.auto_post_quality import VALUE_PASS_SCORE, build_value_review_prompt, review_saved_post
from core.models import Post

# 2026-12-14 abchickend.com 최근 자동글 제목(41/55가 이런 꼴이었다)
TEMPLATE_TITLES = [
    "Navisworks 공정 시뮬레이션 날짜 속성 오류를 찾는 점검 순서",
    "Revit IFC 내보내기 전 속성 매핑, 누락과 오류를 줄이는 검증 순서",
    "DWG 뷰어 도면의 글꼴·선종류가 달라지는 원인과 점검 순서",
    "건설공사비지수 하락, 견적 단가 인하 전 확인할 자재·계약 조건",
    "드론 측량 데이터를 공정 진척률에 연결하기 전 확인할 기준",
    "레빗 패밀리 유형·인스턴스 매개변수, 적용 범위로 구분하는 기준",
]


class TitleShapeTests(SimpleTestCase):
    def test_template_endings_are_found(self):
        self.assertIn("~점검 순서/기준/법", post_voice.title_shapes(TEMPLATE_TITLES[0]))
        self.assertIn("~확인할 기준/점/것", post_voice.title_shapes(TEMPLATE_TITLES[4]))
        self.assertEqual(post_voice.title_shapes("레빗 패밀리 매개변수, 유형과 인스턴스는 이것 하나로 갈려요"), [])
        self.assertIn("~검토법/검토 기준", post_voice.title_shapes("건설 견적서에서 누락 공종을 줄이는 항목별 검토법"))
        self.assertIn("~하는 법/순서/방법", post_voice.title_shapes("건설 견적서 누락 공종 줄이는 법, 물량·단가를 항목별로 대조하는 순서"))
        shapes = post_voice.title_shapes("건설현장 로봇 투입 전, 임무별 동선과 기존 장비 연동 검토 기준")
        self.assertIn("~기준(으로 끝남)", shapes)
        self.assertIn("~전(에) 확인/점검/검토", shapes)
        self.assertIn("~확인(하는) 법/순서", post_voice.title_shapes("건설기계 대금 직접지급의 현장 적용범위 확인법"))

    def test_shapes_used_twice_in_recent_titles_are_overused(self):
        overused = post_voice.overused_shapes(TEMPLATE_TITLES)
        self.assertIn("~점검 순서/기준/법", overused)
        self.assertIn("~확인할 기준/점/것", overused)
        self.assertEqual(post_voice.overused_shapes(TEMPLATE_TITLES[:1]), [])

    def test_title_block_lists_recent_titles_and_bans_overused_shapes(self):
        block = post_voice.title_block(TEMPLATE_TITLES)
        self.assertIn(TEMPLATE_TITLES[0], block)
        self.assertIn("이번 제목에는 쓰지 마라", block)
        self.assertIn("~점검 순서/기준/법", block)

    def test_topic_rule_names_shapes_that_already_fill_the_site(self):
        rule = post_voice.topic_shape_rule(TEMPLATE_TITLES + ["Revit 링크 모델이 밀릴 때 공유 좌표 점검 순서"])
        self.assertIn("~점검 순서/기준/법", rule)
        self.assertNotIn("쓰지 말 꼴", post_voice.topic_shape_rule(TEMPLATE_TITLES[:2]))


class FixTitleTests(SimpleTestCase):
    def test_fresh_shape_is_kept_without_calling_gpt(self):
        with patch("core.gpt_ai.generate_text") as generate:
            title, log = post_voice.fix_title("공유 좌표가 틀어지는 이유, 대부분 링크 방식 하나 때문이에요", titles=TEMPLATE_TITLES)
        generate.assert_not_called()
        self.assertEqual(log, "")
        self.assertTrue(title.startswith("공유 좌표"))

    def test_overused_shape_gets_a_new_title(self):
        reply = json.dumps({"titles": ["Revit 공유 좌표 점검 순서", "링크 모델이 밀릴 때 원인은 대부분 세 가지 🙂"]})
        with patch("core.gpt_ai.generate_text", return_value=reply):
            title, log = post_voice.fix_title("Revit 링크 모델이 밀릴 때 공유 좌표 점검 순서", titles=TEMPLATE_TITLES)
        self.assertEqual(title, "링크 모델이 밀릴 때 원인은 대부분 세 가지")
        self.assertIn("→", log)

    def test_rewrite_prompt_limits_numbers_to_the_body(self):
        before = post_voice.title_rewrite_prompt("A 점검 순서", "A", ["~점검 순서/기준/법"], TEMPLATE_TITLES)
        self.assertIn("새로 넣지 않는다", before)
        after = post_voice.title_rewrite_prompt("A 점검 순서", "A", ["~점검 순서/기준/법"], TEMPLATE_TITLES, ["1단계 준비", "2단계 확인"])
        self.assertIn("1단계 준비", after)
        self.assertIn("소제목에 그대로 나온 것만", after)

    def test_keeps_the_title_when_gpt_fails_or_repeats_the_shape(self):
        original = "Revit 링크 모델이 밀릴 때 공유 좌표 점검 순서"
        with patch("core.gpt_ai.generate_text", side_effect=RuntimeError("down")):
            self.assertEqual(post_voice.fix_title(original, titles=TEMPLATE_TITLES)[0], original)
        with patch("core.gpt_ai.generate_text", return_value=json.dumps({"titles": ["공유 좌표 점검 순서 정리"]})):
            title, log = post_voice.fix_title(original, titles=TEMPLATE_TITLES)
        self.assertEqual(title, original)
        self.assertIn("원래 제목 유지", log)


class FormatTests(SimpleTestCase):
    def test_avoids_the_last_two_formats(self):
        rng = random.Random(1)
        for _ in range(50):
            name = post_voice.pick_format("BIM 모델 납품", recent=["비교형", "계산형"], rng=rng)
            self.assertNotIn(name, ("비교형", "계산형", "의견형"))

    def test_topic_words_favor_a_matching_format(self):
        rng = random.Random(2)
        picks = [post_voice.pick_format("철근 물량 단가 계산", recent=[], rng=rng) for _ in range(300)]
        self.assertGreater(picks.count("계산형"), 300 / 6 * 1.5)

    def test_commentary_uses_commentary_formats(self):
        rng = random.Random(3)
        for _ in range(30):
            self.assertIn(post_voice.pick_format("공사비 지수", commentary=True, recent=[], rng=rng), post_voice.COMMENTARY_FORMATS)

    def test_writing_blocks_carry_format_title_value_and_voice_rules(self):
        with patch.object(post_voice, "recent_formats", return_value=[]):
            text, name = post_voice.writing_blocks("레빗 패밀리 만들기", titles=TEMPLATE_TITLES, site="construction")
        self.assertIn(f"이번 글 형식: {name}", text)
        self.assertIn("이 글만의 내용", text)
        self.assertIn("이모지", text)
        self.assertIn("🐥", text)
        self.assertIn("직접 가 보니", text)  # 지어낸 경험 금지


class EmojiTests(SimpleTestCase):
    def test_caps_total_and_repeats_and_clears_tables_and_links(self):
        html = (
            "<h2>🔍 원인부터</h2><p>헷갈려요 😊</p><p>또 😊</p><p>또또 😊</p>"
            "<table><tr><td>값 ✅</td></tr></table><p><a href=\"/x\">링크 👀</a> 끝 💡</p><p>원인 → 해결 ❶</p>"
        )
        tidied, removed = post_voice.tidy_emojis(html, limit=4)
        self.assertEqual(tidied.count("😊"), 2)
        self.assertNotIn("✅", tidied)
        self.assertNotIn("👀", tidied)
        self.assertIn("🔍", tidied)
        self.assertIn("💡", tidied)
        self.assertIn("→", tidied)
        self.assertIn("❶", tidied)
        self.assertIn('</a> 끝', tidied)
        self.assertEqual(removed, 3)

    def test_polish_keeps_emojis_out_of_title_and_meta(self):
        data = {"title": "레빗 패밀리 🐥 만들기, 처음엔 이 세 가지만", "summary": "요약 ✨", "meta_description": "설명 😊", "content": "<p>본문 🙂</p>"}
        with patch("core.gpt_ai.generate_text") as generate:
            logs = post_voice.polish(data, titles=[], site="construction")
        generate.assert_not_called()
        self.assertEqual(data["title"], "레빗 패밀리 만들기, 처음엔 이 세 가지만")
        self.assertEqual(data["summary"], "요약")
        self.assertEqual(data["meta_description"], "설명")
        self.assertIn("🙂", data["content"])
        self.assertIn("이모지 1개", logs[-1])

    @override_settings(SITE_DOMAIN="www.abchickendblog.com", POST_VOICE_PROFILE="")
    def test_blog_domain_uses_the_lifestyle_voice(self):
        self.assertEqual(post_voice.profile(), "lifestyle")
        self.assertIn("🍜", post_voice.voice_block())
        self.assertIn("2인 기준 총액", post_voice.info_gain_block())

    def test_categories_with_their_own_template_skip_the_format(self):
        text, name = post_voice.writing_blocks("맛집", titles=[], site="lifestyle", with_format=False)
        self.assertEqual(name, post_voice.OWN_TEMPLATE_FORMAT)
        self.assertNotIn("이번 글 형식", text)
        self.assertIn("이 글만의 내용", text)


class RecentFormatTests(TestCase):
    def test_reads_formats_from_review_notes_and_keeps_them_on_re_review(self):
        post = Post.objects.create(
            category="bim", title="글", content="<p>본문</p>", ai_review_passed=True,
            ai_review_note="가치 검토 8/10 통과 · 글 형식: 비교형",
        )
        Post.objects.create(category="bim", title="글2", content="<p>본문</p>", ai_review_note="가치 검토 9/10 통과 · 글 형식: 계산형")
        self.assertEqual(post_voice.recent_formats(), ["계산형", "비교형"])
        with patch("core.auto_post_quality.review_post", return_value=(True, "가치 검토 9/10 통과")):
            passed, note = review_saved_post(post)
        self.assertTrue(passed)
        self.assertIn("글 형식: 비교형", note)


class ReviewPromptTests(SimpleTestCase):
    def test_pass_score_is_eight(self):
        self.assertEqual(VALUE_PASS_SCORE, 8)

    def test_prompt_shows_recent_titles_and_asks_for_concrete_material(self):
        prompt = build_value_review_prompt("제목", "<p>본문</p>", recent_titles=TEMPLATE_TITLES)
        self.assertIn(TEMPLATE_TITLES[0], prompt)
        self.assertIn("두 가지 이상이 없으면 최대 2", prompt)
        self.assertIn("같은 틀", prompt)
        self.assertIn("감점하지 마라", prompt)
        self.assertNotIn("해결 절차와 확인 기준을 설명하는지", prompt)


class ReminderTests(SimpleTestCase):
    def test_counts_reminders_outside_the_final_checklist(self):
        html = (
            "<h2>A</h2><p>운영 시간은 확인하세요. 가격도 문의하세요.</p>"
            "<h2>B</h2><p>주차는 확인되지 않았습니다.</p>"
            "<h2>체크</h2><ul><li>전화로 확인하세요</li><li>휴무일 확인하세요</li></ul>"
        )
        self.assertEqual(check_reminders.count_reminders(html), 3)

    def test_few_reminders_leave_the_text_alone(self):
        html = "<h2>A</h2><p>확인하세요.</p>"
        with patch("core.gpt_ai.generate_text") as generate:
            self.assertEqual(check_reminders.reduce_reminders("제목", html), (html, ""))
        generate.assert_not_called()


class SourceTitleTests(SimpleTestCase):
    def test_markdown_heading_marks_are_dropped_from_source_titles(self):
        from core.post_sources import add_source_section

        # abchickend.com은 source, abchickendblog.com은 source_title도 읽는다.
        context = json.dumps({"source": "# 금융시장 주요지표", "source_title": "# 금융시장 주요지표", "source_url": "https://www.kiri.or.kr/report/1"}, ensure_ascii=False)
        html = add_source_section("<p>본문</p>", context)
        self.assertIn(">금융시장 주요지표</a>", html)
        self.assertNotIn("# 금융시장", html)
