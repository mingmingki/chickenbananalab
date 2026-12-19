from datetime import date, datetime, timezone as dt_timezone
from io import StringIO
from unittest import mock

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from core import auto_post_quality as quality
from core.management.commands import run_ai_auto_writer as writer
from core.models import AIAutoKeywordQueue, Post
from core.test_auto_post_quality import guide_html


PASS = {"score": 8, "passed": True, "critical": [], "problems": ["현장 사진을 넣으면 더 좋다"]}
FAIL = {"score": 4, "passed": False, "critical": [], "problems": ["어디에나 있는 일반론이다", "출처 없는 2026년 제도 단정"]}


def value_review(result):
    """가치 검토를 켜고 Gemini 대신 정해진 결과를 돌려준다."""
    return mock.patch.multiple(
        quality,
        VALUE_REVIEW_ENABLED=True,
        review_post_value=mock.Mock(return_value=result) if isinstance(result, dict) else mock.Mock(side_effect=result),
    )


class ValueReviewParseTests(TestCase):
    def test_scores_add_up_and_need_eight_without_critical_problems(self):
        review = quality._parse_value_review(
            '{"practical": 3, "original": 2, "accuracy": 3, "critical": [], "problems": ["사례 보강"]}'
        )
        self.assertEqual(review, {"score": 8, "passed": True, "critical": [], "problems": ["사례 보강"]})

        # 2026-12-14부터 7점은 떨어진다(애드센스 '가치가 별로 없는 콘텐츠' 거절 뒤 기준을 올렸다).
        review = quality._parse_value_review(
            '{"practical": 3, "original": 2, "accuracy": 2, "critical": [], "problems": []}'
        )
        self.assertEqual(review["score"], 7)
        self.assertFalse(review["passed"])

        review = quality._parse_value_review(
            '```json\n{"practical": 4, "original": 3, "accuracy": 3, "critical": ["지어낸 경험"], "problems": []}\n```'
        )
        self.assertFalse(review["passed"])
        self.assertEqual(review["critical"], ["지어낸 경험"])

    def test_unreadable_answer_says_what_came_back(self):
        for raw in ("", "검토할 수 없습니다", '{"practical": 3, "original"'):
            with self.assertRaisesRegex(ValueError, "JSON"):
                quality._parse_value_review(raw)

    def test_out_of_range_scores_are_clamped(self):
        review = quality._parse_value_review('{"practical": 9, "original": -2, "accuracy": "x"}')
        self.assertEqual(review["score"], 4)
        self.assertFalse(review["passed"])

    def test_prompt_judges_like_an_adsense_reviewer(self):
        prompt = quality.build_value_review_prompt("제목", guide_html(), keyword="키워드")
        for text in ("구글 애드센스 승인 심사", "practical(0~4)", "original(0~3)", "accuracy(0~3)", "critical"):
            self.assertIn(text, prompt)

    def test_reviewer_is_told_today_so_recent_dates_are_not_future(self):
        # 2026-12-09 운영: 날짜를 모르는 검토 모델이 "12월 9일 보도"와 확인일을 "미래 날짜"라며
        # 떨어뜨려, 실패 19건 중 13건이 이 이유였다.
        prompt = quality.build_value_review_prompt("제목", guide_html(), keyword="키워드", today=date(2026, 12, 10))
        self.assertIn("오늘 날짜: 2026년 12월 10일 (한국 시간)", prompt)
        self.assertIn("'미래 날짜'라고 하거나 사실이 아니라고 보지 마라", prompt)
        self.assertIn("'확인일'", prompt)

    def test_today_is_the_korean_date_even_when_utc_is_still_yesterday(self):
        # 서버는 UTC다. 한국 2026-12-10 01:06은 UTC로 12-09 16:06이다.
        seoul_morning = datetime(2026, 12, 9, 16, 6, tzinfo=dt_timezone.utc)
        with mock.patch("django.utils.timezone.now", return_value=seoul_morning):
            self.assertIn("2026년 12월 10일", quality.today_note())


    def test_reviewer_sees_tables_and_lists_without_image_placeholders(self):
        # 2026-12-08 운영: 한 줄로 붙인 본문을 받은 검토 모델이 "표 서식이 깨졌다",
        # "[[IMAGE_1]]이 보인다"며 점수를 깎았다.
        html = (
            "<h2>점검 순서</h2><p>먼저 확인합니다.</p>[[IMAGE_1]]"
            "<ul><li>작업 시작 시점</li><li>조치 담당자</li></ul>"
            "<table class='info-table'><tr><th>항목</th><th>기준</th></tr>"
            "<tr><td>평가 시점</td><td>작업 전&nbsp;완료</td></tr></table>"
        )
        prompt = quality.build_value_review_prompt("제목", html, keyword="키워드")
        self.assertNotIn("[[IMAGE_1]]", prompt)
        self.assertIn("## 점검 순서", prompt)
        self.assertIn("- 작업 시작 시점", prompt)
        self.assertIn("| 평가 시점 | 작업 전 완료 |", prompt)
        self.assertIn("서식과 사진은 평가하지 않는다", prompt)


class ReviewPostTests(TestCase):
    def test_mechanical_problems_fail_before_asking_gemini(self):
        with value_review(PASS):
            passed, note = quality.review_post("짧은 글", "<p>짧다</p>")
            quality.review_post_value.assert_not_called()
        self.assertFalse(passed)
        self.assertIn("품질 검사 미달", note)

    def test_value_review_decides_after_the_mechanical_check(self):
        with value_review(PASS):
            self.assertEqual(
                quality.review_post("Revit 패밀리 정리 순서", guide_html()),
                (True, "가치 검토 8/10 통과 · 보완하면 좋은 점: 현장 사진을 넣으면 더 좋다"),
            )
        with value_review(FAIL):
            passed, note = quality.review_post("Revit 패밀리 정리 순서", guide_html())
        self.assertFalse(passed)
        self.assertEqual(note, "가치 검토 4/10 미달: 어디에나 있는 일반론이다 / 출처 없는 2026년 제도 단정")

    def test_review_error_does_not_pass_and_names_the_error(self):
        with value_review(RuntimeError("quota exceeded")):
            passed, note = quality.review_post("Revit 패밀리 정리 순서", guide_html())
            self.assertEqual(quality.review_post_value.call_count, 2)
        self.assertFalse(passed)
        self.assertIn("가치 검토를 하지 못했습니다(RuntimeError: quota exceeded)", note)

    def test_a_passing_second_try_counts(self):
        with value_review([RuntimeError("503 overloaded"), PASS]):
            passed, note = quality.review_post("Revit 패밀리 정리 순서", guide_html())
        self.assertTrue(passed)
        self.assertIn("가치 검토 8/10 통과", note)

    def test_a_saved_post_is_not_compared_with_itself(self):
        post = Post.objects.create(category="bim", title="Revit 패밀리 정리 순서", content=guide_html(), is_published=False)
        passed, _note = quality.review_saved_post(post)
        self.assertTrue(passed)


class AutoWriterValueGateTests(TestCase):
    def setUp(self):
        self.item = AIAutoKeywordQueue.objects.create(
            category="bim", keyword="Revit 패밀리 정리 순서", news_context="{}", status="waiting",
        )

    def run_writer(self):
        ai_data = {"title": "Revit 패밀리 정리 순서", "content": guide_html(), "category": "bim", "tags": ""}
        with mock.patch.object(writer, "generate_ai_post", return_value=ai_data):
            call_command("run_ai_auto_writer", "--force", stdout=StringIO())
        self.item.refresh_from_db()

    def test_low_value_draft_is_not_saved(self):
        with value_review(FAIL):
            self.run_writer()
        self.assertEqual(self.item.status, "failed")
        self.assertIn("가치 검토 4/10 미달", self.item.error_message)
        self.assertFalse(Post.objects.exists())

    def test_draft_is_kept_unreviewed_when_the_review_cannot_run(self):
        with value_review(RuntimeError("timeout")):
            self.run_writer()
        self.assertEqual(self.item.status, "done")
        self.assertIn("가치 검토를 하지 못했습니다", self.item.error_message)
        post = Post.objects.get()
        self.assertFalse(post.is_published)
        self.assertFalse(post.ai_review_passed)
        self.assertIn("RuntimeError: timeout", post.ai_review_note)

    def test_passing_draft_keeps_its_review(self):
        with value_review(PASS):
            self.run_writer()
        post = Post.objects.get()
        self.assertFalse(post.is_published)
        self.assertTrue(post.ai_review_passed)
        self.assertIn("가치 검토 8/10 통과", post.ai_review_note)


class PublishGateTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("review-admin", "", "pw")
        self.client.force_login(self.admin)

    def ai_draft(self, **fields):
        values = {"category": "bim", "title": "Revit 패밀리 정리 순서", "content": guide_html(), "is_published": False}
        values.update(fields)
        return Post.objects.create(ai_review_passed=values.pop("ai_review_passed", False), **values)

    def test_failed_ai_post_cannot_be_saved_as_published(self):
        post = self.ai_draft()
        post.is_published = True
        post.save()
        post.refresh_from_db()
        self.assertFalse(post.is_published)

    def test_publish_button_reviews_the_current_content(self):
        post = self.ai_draft()
        with value_review(FAIL):
            response = self.client.post(f"/post/{post.pk}/publish/", follow=True)
        post.refresh_from_db()
        self.assertFalse(post.is_published)
        self.assertIn("품질 검토를 통과하지 못해 공개하지 않았습니다", response.content.decode("utf-8"))

        with value_review(PASS):
            self.client.post(f"/post/{post.pk}/publish/")
        post.refresh_from_db()
        self.assertTrue(post.is_published)
        self.assertTrue(post.ai_review_passed)

    def test_passed_ai_post_publishes_without_another_review(self):
        # 2026-12-14: 검토 통과 글은 공개하기를 눌러도 GPT 검토를 다시 하지 않는다.
        post = self.ai_draft(ai_review_passed=True, ai_review_note="가치 검토 8/10 통과 · 글 형식: 계산형")
        with value_review(FAIL):
            self.client.post(f"/post/{post.pk}/publish/")
            quality.review_post_value.assert_not_called()
        post.refresh_from_db()
        self.assertTrue(post.is_published)
        self.assertTrue(post.ai_review_passed)
        self.assertEqual(post.ai_review_note, "가치 검토 8/10 통과 · 글 형식: 계산형")

    def test_admin_action_publishes_passed_ai_posts_without_review(self):
        good = self.ai_draft(ai_review_passed=True)
        with value_review(FAIL):
            self.client.post("/admin/core/post/", {"action": "publish_posts", "_selected_action": [good.pk]})
            quality.review_post_value.assert_not_called()
        good.refresh_from_db()
        self.assertTrue(good.is_published)

    def test_human_post_publishes_without_review(self):
        post = Post.objects.create(category="bim", title="공지", content="<p>짧은 공지</p>", is_published=False)
        with value_review(FAIL):
            self.client.post(f"/post/{post.pk}/publish/")
            quality.review_post_value.assert_not_called()
        post.refresh_from_db()
        self.assertTrue(post.is_published)

    def test_admin_bulk_publish_skips_ai_posts_that_fail(self):
        weak = self.ai_draft()
        human = Post.objects.create(category="bim", title="공지", content="<p>공지</p>", is_published=False)
        with value_review(FAIL):
            self.client.post(
                "/admin/core/post/",
                {"action": "publish_posts", "_selected_action": [weak.pk, human.pk]},
            )
        weak.refresh_from_db()
        human.refresh_from_db()
        self.assertFalse(weak.is_published)
        self.assertTrue(human.is_published)

    def test_post_page_shows_the_review_to_admins_only(self):
        post = self.ai_draft(ai_review_note="가치 검토 4/10 미달: 일반론")
        html = self.client.get(post.get_absolute_url()).content.decode("utf-8")
        self.assertIn("AI 글 품질 검토 미달", html)
        self.assertIn("가치 검토 4/10 미달: 일반론", html)

        published = Post.objects.create(category="bim", title="공개 글", content="<p>본문</p>", is_published=True)
        self.client.logout()
        html = self.client.get(published.get_absolute_url()).content.decode("utf-8")
        self.assertNotIn("비공개로 전환", html)
        self.assertNotIn("post-admin-publish-box", html)
        self.assertNotIn("품질 검토", html)


def varied_guide_html():
    # 수동 생성 경로는 같은 문단이 되풀이되면 지우므로 문단마다 내용을 다르게 둔다.
    steps = ["템플릿", "패밀리", "매개변수", "뷰", "일람표", "시트", "워크셋", "링크", "백업"]
    paragraphs = [
        f"<p>{index}번째로 {name} 항목을 점검한다. {name} 이름 규칙과 사용처를 목록으로 뽑고, "
        f"쓰지 않는 {name}은 지우기 전에 다른 파일에서 참조하는지 확인한다. 정리 결과는 "
        f"{name} 기준표에 기록해 두면 다음 프로젝트에서 같은 작업을 반복하지 않아도 된다. "
        f"확인이 끝난 {name}은 담당자와 날짜를 함께 적어 두고 팀 공용 폴더에 올린다.</p>"
        for index, name in enumerate(steps, start=1)
    ]
    sections = "".join(
        f"<h2>{part}부 확인 사항</h2>" + "".join(paragraphs[part * 3 - 3:part * 3])
        for part in (1, 2, 3)
    )
    return sections + "<ol><li>중앙 파일 백업</li><li>미사용 항목 목록 추출</li><li>이름 규칙 정리</li></ol>"


class SelectedWriteReviewTests(TestCase):
    """자동글 생성 페이지에서 고른 주제도 시간별 자동글과 같은 가치 검토를 거친다(2026-12-08)."""

    def setUp(self):
        import tempfile
        from pathlib import Path as _Path

        from core import auto_writer_runs

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = mock.patch.object(auto_writer_runs, "state_path", return_value=_Path(folder.name) / "run.json")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.item = AIAutoKeywordQueue.objects.create(
            category="bim", keyword="Revit 패밀리 정리 순서", reason=quality.MANUAL_REASON,
            news_context="{}", status="waiting",
        )

    def run_selected(self, review):
        ai_data = {"title": "Revit 패밀리 정리 순서", "content": varied_guide_html(), "tags": "", "category": "bim"}
        with mock.patch.object(writer, "generate_ai_post", return_value=ai_data), value_review(review):
            call_command("run_ai_auto_writer", "--items", str(self.item.pk), stdout=StringIO())
        self.item.refresh_from_db()

    def test_weak_post_is_not_saved_like_the_hourly_writer(self):
        self.run_selected(FAIL)
        self.assertEqual(self.item.status, "failed")
        self.assertIn("가치 검토 4/10 미달", self.item.error_message)
        self.assertFalse(Post.objects.exists())

    def test_passing_post_is_saved_private_with_its_review(self):
        self.run_selected(PASS)
        post = Post.objects.get()
        self.assertFalse(post.is_published)
        self.assertTrue(post.ai_review_passed)
        self.assertEqual(self.item.generated_post, post)


class EarlierAutoDraftMigrationTests(TestCase):
    def test_unpublished_auto_drafts_must_pass_review_before_publishing(self):
        import importlib

        migration = importlib.import_module("core.migrations.0039_post_ai_review")
        draft = Post.objects.create(category="bim", title="예전 자동글", content="<p>x</p>", is_published=False)
        live = Post.objects.create(category="bim", title="공개된 자동글", content="<p>x</p>", is_published=True)
        human = Post.objects.create(category="bim", title="직접 쓴 글", content="<p>x</p>", is_published=False)
        for post in (draft, live):
            AIAutoKeywordQueue.objects.create(category="bim", keyword=post.title, generated_post=post)

        migration.mark_earlier_auto_drafts(apps, None)

        draft.refresh_from_db()
        live.refresh_from_db()
        human.refresh_from_db()
        self.assertIs(draft.ai_review_passed, False)
        self.assertIsNone(live.ai_review_passed)
        self.assertIsNone(human.ai_review_passed)


class AutoWriterManagePageTests(TestCase):
    def setUp(self):
        from core.models import AIAutoWriterSetting

        self.admin = get_user_model().objects.create_superuser("manage-admin", "", "pw")
        self.client.force_login(self.admin)
        setting = AIAutoWriterSetting.load()
        for field in writer.AUTO_NAVER_SETTING_FIELDS.values():
            setattr(setting, field, field == "use_bim")
        setting.save()
        self.stale = AIAutoKeywordQueue.objects.create(
            category="bim", keyword="한신공영, 견본주택 개관", status="waiting", order=1,
        )

    def test_page_says_what_really_happens(self):
        AIAutoKeywordQueue.objects.create(
            category="bim", keyword="떨어진 키워드", status="failed",
            error_message="품질 기준 미달로 저장하지 않았습니다: 가치 검토 4/10 미달: 일반론",
        )
        html = self.client.get("/dashboard/ai-auto-writer/").content.decode("utf-8")
        self.assertNotIn("바로 공개합니다", html)
        self.assertIn("비공개 초안으로 저장되고, 공개하기를 누를 때 한 번 더 검토합니다", html)
        # 바로 공개는 처음에 꺼져 있고, 운영자가 체크해서 켠다.
        self.assertIn('<input type="checkbox" name="publish_immediately" >', html)
        self.assertIn("검토 통과한 글 자동 공개", html)
        self.assertIn("검토에서 떨어진 키워드", html)
        self.assertIn("가치 검토 4/10 미달: 일반론", html)

    def test_todays_keywords_replace_the_old_queue_in_the_writers_order(self):
        news = [{"keyword": "Revit 2027 업데이트 후 템플릿에서 확인할 것", "reason": "웹 검색 이슈", "source_url": ""}]
        with mock.patch.object(writer, "recommend_keywords_from_news", return_value=news):
            self.client.post("/dashboard/ai-auto-writer/", {
                "ai_auto_action": "keywords", "use_bim": "on", "keyword_count_per_category": "5",
            })
        waiting = list(AIAutoKeywordQueue.objects.filter(status="waiting").order_by("order"))
        self.assertEqual(
            [item.keyword for item in waiting],
            ["Revit 2027 업데이트 후 템플릿에서 확인할 것"],
        )
        self.assertFalse(AIAutoKeywordQueue.objects.filter(pk=self.stale.pk).exists())


class ReviewPublishedAutoPostsTests(TestCase):
    def setUp(self):
        self.old = Post.objects.create(category="bim", title="먼저 쓴 글", content=guide_html(), is_published=True)
        self.copy = Post.objects.create(category="bim", title="나중에 베낀 글", content=guide_html(), is_published=True)
        self.short = Post.objects.create(category="bim", title="짧은 자동글", content="<p>짧다</p>", is_published=True)
        self.human = Post.objects.create(category="bim", title="직접 쓴 짧은 글", content="<p>짧다</p>", is_published=True)
        for post in (self.old, self.copy, self.short):
            AIAutoKeywordQueue.objects.create(category="bim", keyword=post.title, generated_post=post, status="done")

    def run_review(self, *args):
        out = StringIO()
        with value_review(PASS):
            call_command("review_auto_posts", *args, stdout=out)
        for post in (self.old, self.copy, self.short, self.human):
            post.refresh_from_db()
        return out.getvalue()

    def test_report_only_by_default(self):
        output = self.run_review()
        self.assertIn("검토 3개 · 미달 2개. 아무것도 바꾸지 않았습니다", output)
        self.assertTrue(all(p.is_published for p in (self.old, self.copy, self.short)))

    def test_unpublish_keeps_the_first_of_two_copies_and_leaves_human_posts(self):
        output = self.run_review("--unpublish")
        self.assertIn("미달 2개를 비공개로 돌렸습니다", output)
        self.assertTrue(self.old.is_published)
        self.assertTrue(self.old.ai_review_passed)
        self.assertFalse(self.copy.is_published)
        self.assertIn("겹칩니다", self.copy.ai_review_note)
        self.assertFalse(self.short.is_published)
        self.assertTrue(self.human.is_published)
        self.assertIsNone(self.human.ai_review_passed)


COMMENTARY_REASON = "뉴스 이슈 · 언론 23곳 · 기술 의견 방향: SC 구조가 공기를 줄이는 조건과 접합부 품질 관리 · 네이버 월 검색 1,200회"


class CommentaryReviewTests(TestCase):
    def test_opinion_direction_is_read_from_the_reason(self):
        self.assertEqual(quality.opinion_direction(COMMENTARY_REASON), "SC 구조가 공기를 줄이는 조건과 접합부 품질 관리")
        self.assertTrue(quality.is_commentary(COMMENTARY_REASON))
        self.assertEqual(quality.opinion_direction("웹 검색 이슈 · Autodesk 2027 출시"), "")
        self.assertFalse(quality.is_commentary(""))
        self.assertFalse(quality.is_commentary(None))

    def test_commentary_rules_ask_for_reasoned_opinions_not_a_how_to(self):
        self.assertNotEqual(quality.COMMENTARY_QUALITY_RULES, quality.POST_QUALITY_RULES)
        self.assertIn("기술적 해석과 의견", quality.COMMENTARY_QUALITY_RULES)
        self.assertNotIn("실제 작업을 끝낼 수 있게", quality.COMMENTARY_QUALITY_RULES)
        self.assertIn("지어내지 마세요", quality.COMMENTARY_QUALITY_RULES)

    def test_reviewer_judges_commentary_as_commentary(self):
        commentary = quality.build_value_review_prompt("SC 구조 공기 단축", guide_html(), "SC 구조", COMMENTARY_REASON)
        guide = quality.build_value_review_prompt("Revit 패밀리 정리 순서", guide_html(), "Revit 패밀리", "웹 검색 이슈 · Autodesk 2027 출시")
        self.assertIn("기술 의견을 더하는 해설 글", commentary)
        self.assertNotIn("기술 의견을 더하는 해설 글", guide)

    def test_saved_auto_post_is_reviewed_with_its_queue_reason(self):
        post = Post.objects.create(category="construction_tech", title="SC 구조 공기 단축을 어떻게 볼까", content=guide_html(), is_published=False)
        AIAutoKeywordQueue.objects.create(
            category="construction_tech", keyword="SC 구조 공기 단축", reason=COMMENTARY_REASON,
            news_context="{}", status="done", generated_post=post,
        )
        with value_review(PASS):
            quality.review_saved_post(post)
            args = quality.review_post_value.call_args.args
        self.assertEqual(args[2], "SC 구조 공기 단축")
        self.assertEqual(args[3], COMMENTARY_REASON)

    def test_post_without_queue_item_is_reviewed_by_its_title(self):
        post = Post.objects.create(category="bim", title="Revit 패밀리 정리 순서", content=guide_html(), is_published=False)
        with value_review(PASS):
            quality.review_saved_post(post)
            args = quality.review_post_value.call_args.args
        self.assertEqual(args[2:], ("Revit 패밀리 정리 순서", ""))


class CommentaryWriterTests(TestCase):
    def make_item(self, reason):
        return AIAutoKeywordQueue.objects.create(
            category="construction_tech", keyword="SC 구조 공기 단축", reason=reason, news_context="{}", status="waiting",
        )

    def test_commentary_topic_asks_for_the_technical_opinion(self):
        prompt = writer.build_auto_extra_prompt(self.make_item(COMMENTARY_REASON))
        self.assertIn("글에서 짚을 기술 의견: SC 구조가 공기를 줄이는 조건과 접합부 품질 관리", prompt)
        self.assertIn("기술자 관점의 의견을 더하는 해설 글", prompt)
        self.assertIn("기술적 해석과 의견", prompt)
        self.assertNotIn("실제 작업을 끝낼 수 있게", prompt)
        self.assertNotIn("오늘 이슈에서 출발한 글처럼", prompt)

    def test_other_topics_keep_the_practical_guide_rules(self):
        prompt = writer.build_auto_extra_prompt(self.make_item("웹 검색 이슈 · Autodesk 2027 출시"))
        self.assertNotIn("글에서 짚을 기술 의견", prompt)
        self.assertIn("실제 작업을 끝낼 수 있게", prompt)

    def run_writer(self, reason):
        self.make_item(reason)
        ai_data = {"title": "SC 구조 공기 단축을 어떻게 볼까", "content": guide_html(), "category": "construction_tech", "tags": ""}
        with value_review(PASS), mock.patch.object(writer, "generate_ai_post", return_value=ai_data) as generate:
            call_command("run_ai_auto_writer", "--force", stdout=StringIO())
        return generate.call_args.kwargs

    def test_writer_uses_the_commentary_style_for_opinion_topics(self):
        self.assertEqual(self.run_writer(COMMENTARY_REASON)["writing_style"], "commentary")

    def test_writer_keeps_the_category_style_for_other_topics(self):
        kwargs = self.run_writer("웹 검색 이슈 · Autodesk 2027 출시")
        self.assertNotEqual(kwargs["writing_style"], "commentary")


class CommentaryStyleTests(TestCase):
    def test_commentary_style_is_known_to_the_writer(self):
        from core import ai_writer

        self.assertIn("commentary", ai_writer.STYLE_WRITING_RULES)
        self.assertIn("기술적으로 무엇을 뜻하는지", ai_writer.COMMENTARY_STRUCTURE_PATTERN)
        self.assertIn("확인할 것", ai_writer.COMMENTARY_STRUCTURE_PATTERN)


class ReaderVoiceRuleTests(TestCase):
    def test_writer_and_fact_check_are_told_not_to_mention_the_search_results(self):
        from core import ai_writer
        import inspect

        for rules in (quality.POST_QUALITY_RULES, quality.COMMENTARY_QUALITY_RULES):
            self.assertIn('"검색 결과"', rules)
            self.assertIn("보도에 따르면", rules)
        self.assertIn("Never mention the search results", inspect.getsource(ai_writer))


EVERGREEN_REASON = "검색 수요 · 네이버에서 꾸준히 찾는 주제 · 기술 의견 방향: 병합 뒤 페이지 순서와 크기가 원본 의도대로 유지되는지 확인한다 · 네이버 월 검색 54,930회 (PDF합치기)"


class EvergreenTopicTests(TestCase):
    """검색 수요 주제에도 방향이 붙지만, 뉴스가 없으니 해설 글이 아니라 실무 가이드로 쓴다."""

    def make_item(self):
        return AIAutoKeywordQueue.objects.create(
            category="program", keyword="현장 제출용 PDF 합치기에서 페이지 순서와 도면 크기를 검수하는 법",
            reason=EVERGREEN_REASON, news_context="{}", status="waiting",
        )

    def test_search_demand_topics_are_not_commentary(self):
        self.assertTrue(quality.is_evergreen(EVERGREEN_REASON))
        self.assertFalse(quality.is_commentary(EVERGREEN_REASON))
        self.assertEqual(quality.opinion_direction(EVERGREEN_REASON), "")
        self.assertEqual(quality.topic_angle(EVERGREEN_REASON), "병합 뒤 페이지 순서와 크기가 원본 의도대로 유지되는지 확인한다")
        self.assertFalse(quality.is_evergreen(COMMENTARY_REASON))

    def test_search_demand_topic_is_written_as_a_practical_guide_with_its_focus(self):
        prompt = writer.build_auto_extra_prompt(self.make_item())
        self.assertIn("실무자의 질문에 바로 답하는 실무 가이드", prompt)
        self.assertIn("글의 초점: 병합 뒤 페이지 순서와 크기가 원본 의도대로 유지되는지 확인한다", prompt)
        self.assertNotIn("글에서 짚을 기술 의견", prompt)
        self.assertIn("실제 작업을 끝낼 수 있게", prompt)

    def test_writer_does_not_use_the_commentary_style_for_search_demand_topics(self):
        self.make_item()
        ai_data = {"title": "PDF 합치기 검수", "content": guide_html(), "category": "program", "tags": ""}
        with value_review(PASS), mock.patch.object(writer, "generate_ai_post", return_value=ai_data) as generate:
            call_command("run_ai_auto_writer", "--force", stdout=StringIO())
        self.assertNotEqual(generate.call_args.kwargs["writing_style"], "commentary")

    def test_reviewer_does_not_judge_search_demand_topics_as_commentary(self):
        prompt = quality.build_value_review_prompt("PDF 합치기 검수", guide_html(), "PDF합치기", EVERGREEN_REASON)
        self.assertNotIn("기술 의견을 더하는 해설 글", prompt)
