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
            logs = post_voice.polish(data, titles=[], site="construction", rng=_Fixed(0.99))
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


class _Fixed:
    """random 대신 쓰는 고정값(제목 이모지 차례를 정해 두려고)."""

    def __init__(self, value):
        self.value = value

    def random(self):
        return self.value


# 2026-12-19 abchickend.com 최근 제목(사용자: "제목을 좀 이쁘게 … 가끔 이모지도 쓰고 너무 딱딱해")
STIFF_TITLES = [
    "5D BIM 실행예산 관리: 설계변경 수량과 계약·실적원가를 연결해 EAC 예측하기",
    "현대산업개발 HDSeeSite 개발 보도 분석: AI 균열 탐지와 BIM 검측 실무",
    "IFC 파일은 열리는데 납품은 불안하다면, 내보내기 품질 4단계 점검",
    "2027년 최저임금 10,700원 확정｜월급·실수령액 계산 총정리",
    "이준혁 드라마 각성 첫 방송 1월 15일, 출연진·줄거리·방송 시간 정리",
    "콘크리트 타설 실무, 레미콘 도착부터 거푸집 해체까지 숫자로 따라가기",
]
SOFT_TITLES = [
    "건설공사비지수 4.5% 상승, 10억 공사라면 4,500만원은 어디서 늘까",
    "생활의 달인 파주 금곡반점 옛날 탕수육, 오후 2시 전에 가야 하는 이유",
    "전현무계획4 원주 까치둥지 알탕, 알 추가와 곤이 추가는 뭐가 다를까?",
]


class FriendlyTitleTests(SimpleTestCase):
    def test_report_style_titles_are_stiff_and_friendly_ones_are_not(self):
        for title in STIFF_TITLES:
            self.assertTrue(post_voice.stiff_shapes(title), title)
        for title in SOFT_TITLES:
            self.assertEqual(post_voice.stiff_shapes(title), [], title)
        self.assertIn("A: B 보고서 꼴", post_voice.stiff_shapes(STIFF_TITLES[0]))

    def test_shapes_ignore_a_trailing_emoji(self):
        self.assertTrue(post_voice.stiff_shapes("IFC 납품 전 내보내기 품질 4단계 점검 🏗️"))
        self.assertIn("어떻게 ~할까/봐야 할까", post_voice.title_shapes("이 견적은 어떻게 봐야 할까 🤔"))

    def test_emoji_turn_is_sometimes_never_on_serious_news_and_never_three_in_a_row(self):
        plain = ["가", "나", "다", "라"]
        self.assertTrue(post_voice.want_title_emoji("레빗 패밀리", plain, site="construction", rng=_Fixed(0.99)))
        self.assertFalse(post_voice.want_title_emoji("레빗 패밀리", plain[:2], site="construction", rng=_Fixed(0.99)))
        self.assertTrue(post_voice.want_title_emoji("레빗 패밀리", plain[:2], site="construction", rng=_Fixed(0.1)))
        self.assertFalse(post_voice.want_title_emoji("레빗 패밀리", ["가 🏗️", "나 📐", "다"], rng=_Fixed(0.0)))
        self.assertFalse(post_voice.want_title_emoji("물류창고 동바리 붕괴 사고", plain, rng=_Fixed(0.0)))

    def test_friendly_title_with_nothing_to_fix_costs_nothing(self):
        with patch("core.gpt_ai.generate_text") as generate:
            title, log = post_voice.dress_title(SOFT_TITLES[0], titles=["가 🏗️"], site="construction", rng=_Fixed(0.99))
        generate.assert_not_called()
        self.assertEqual((title, log), (SOFT_TITLES[0], ""))

    def test_stiff_title_is_rewritten_and_bad_candidates_are_skipped(self):
        reply = json.dumps({"titles": [
            "EAC 예측, 설계변경 수량부터 보면 쉬워요",            # 주제(5D BIM 실행예산)가 빠졌다
            "5D BIM 실행예산, 설계변경 3건이면 EAC가 달라져요",   # 없던 숫자 3
            "5D BIM 실행예산 총정리, 무조건 알아야 할 EAC",       # 낚시 낱말
            "5D BIM 실행예산 관리, 설계변경 수량과 실적원가를 이으면 EAC가 보여요",
        ]}, ensure_ascii=False)
        with patch("core.gpt_ai.generate_text", return_value=reply) as generate:
            title, log = post_voice.dress_title(STIFF_TITLES[0], titles=["가 🏗️", "나 📐"], site="construction", rng=_Fixed(0.0))
        self.assertEqual(title, "5D BIM 실행예산 관리, 설계변경 수량과 실적원가를 이으면 EAC가 보여요")
        self.assertIn("A: B 보고서 꼴", log)
        self.assertIn("이모지는 넣지 않는다", generate.call_args[0][0])

    def test_emoji_turn_puts_exactly_one_emoji_at_the_end(self):
        reply = json.dumps({"titles": [
            "IFC 🏗️ 납품 전날이라면 품질 4단계만 보면 돼요",
            "IFC 납품 전날이라면 품질 4단계만 보면 돼요 🏗️ 📐",
            "IFC 납품 전날이라면 내보내기 품질 4단계만 보면 돼요 🏗️",
        ]}, ensure_ascii=False)
        with patch("core.gpt_ai.generate_text", return_value=reply) as generate:
            title, _log = post_voice.dress_title(STIFF_TITLES[2], titles=["가", "나", "다", "라"], site="construction", rng=_Fixed(0.99))
        self.assertEqual(title, "IFC 납품 전날이라면 내보내기 품질 4단계만 보면 돼요 🏗️")
        self.assertIn("이모지를 딱 하나", generate.call_args[0][0])

    def test_when_no_rewrite_fits_the_emoji_still_lands_on_the_original(self):
        reply = json.dumps({"titles": ["전혀 다른 제목이에요 🧱"]}, ensure_ascii=False)
        original = "레빗 패밀리 매개변수, 유형과 인스턴스는 이것 하나로 갈려요"
        with patch("core.gpt_ai.generate_text", return_value=reply):
            title, log = post_voice.dress_title(original, titles=["가", "나", "다", "라"], site="construction", rng=_Fixed(0.99))
        self.assertEqual(title, original + " 🧱")
        self.assertIn("이모지만", log)
        with patch("core.gpt_ai.generate_text", side_effect=RuntimeError("down")):
            self.assertEqual(post_voice.dress_title(STIFF_TITLES[1], titles=["가 🏗️", "나 📐"], rng=_Fixed(0.99))[0], STIFF_TITLES[1])

    def test_picks_a_fresh_ending_when_recent_titles_are_all_questions(self):
        reply = json.dumps({"titles": [
            "이준혁 드라마 각성, 1월 15일 첫 방송엔 누가 나올까요?",
            "이준혁 드라마 각성, 1월 15일 첫 방송 전에 줄거리만 알고 가요",
        ]}, ensure_ascii=False)
        questions = ["A는 얼마일까요?", "B는 뭐가 다를까?", "C는 왜 늦을까요?"]
        with patch("core.gpt_ai.generate_text", return_value=reply):
            title, _log = post_voice.dress_title(STIFF_TITLES[4], titles=questions, site="lifestyle", rng=_Fixed(0.99))
        self.assertEqual(title, "이준혁 드라마 각성, 1월 15일 첫 방송 전에 줄거리만 알고 가요")

    def test_counts_written_out_numbers(self):
        self.assertEqual(post_voice._numbers("품질 네 단계와 다섯 가지"), {"4", "5"})
        self.assertIn("10700", post_voice._numbers("최저임금 10,700원"))

    def test_polish_adds_the_title_emoji_but_keeps_summary_and_picture_text_plain(self):
        data = {
            "title": STIFF_TITLES[2], "summary": "요약 ✨", "thumbnail_text": "IFC 품질 🏗️",
            "content": "<h2>1단계 좌표</h2><h2>2단계 속성</h2><h2>3단계 분류</h2><h2>4단계 검사</h2><p>본문 🙂</p>",
        }
        reply = json.dumps({"titles": ["IFC 납품 전날이라면 내보내기 품질 4단계만 보면 돼요 🏗️"]}, ensure_ascii=False)
        with patch("core.gpt_ai.generate_text", return_value=reply):
            logs = post_voice.polish(data, titles=["가", "나", "다", "라"], site="construction", rng=_Fixed(0.99))
        self.assertTrue(data["title"].endswith("🏗️"))
        self.assertEqual(data["summary"], "요약")
        self.assertEqual(data["thumbnail_text"], "IFC 품질")
        self.assertIn("제목 다듬기", logs[0])

    def test_writing_prompt_still_keeps_emojis_out_of_the_first_title(self):
        block = post_voice.title_block([])
        self.assertIn("제목에는 이모지를 넣지 않는다", block)
        self.assertIn("쌍점", block)


class TitleEmojiPictureTextTests(TestCase):
    def test_shorts_use_the_title_without_its_emoji(self):
        from core import shorts_maker

        post = Post.objects.create(category="bim", title="IFC 납품 전날이라면 품질 4단계만 보면 돼요 🏗️", content="<p>본문</p>")
        self.assertEqual(shorts_maker.source_for_post(post).title, "IFC 납품 전날이라면 품질 4단계만 보면 돼요")
