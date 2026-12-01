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
    def test_scores_add_up_and_need_seven_without_critical_problems(self):
        review = quality._parse_value_review(
            '{"practical": 3, "original": 2, "accuracy": 2, "critical": [], "problems": ["사례 보강"]}'
        )
        self.assertEqual(review, {"score": 7, "passed": True, "critical": [], "problems": ["사례 보강"]})

        review = quality._parse_value_review(
            '```json\n{"practical": 4, "original": 3, "accuracy": 3, "critical": ["지어낸 경험"], "problems": []}\n```'
        )
        self.assertFalse(review["passed"])
        self.assertEqual(review["critical"], ["지어낸 경험"])

    def test_out_of_range_scores_are_clamped(self):
        review = quality._parse_value_review('{"practical": 9, "original": -2, "accuracy": "x"}')
        self.assertEqual(review["score"], 4)
        self.assertFalse(review["passed"])

    def test_prompt_judges_like_an_adsense_reviewer(self):
        prompt = quality.build_value_review_prompt("제목", guide_html(), keyword="키워드")
        for text in ("구글 애드센스 승인 심사", "practical(0~4)", "original(0~3)", "accuracy(0~3)", "critical"):
            self.assertIn(text, prompt)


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

    def test_review_error_does_not_pass(self):
        with value_review(RuntimeError("quota")):
            passed, note = quality.review_post("Revit 패밀리 정리 순서", guide_html())
        self.assertFalse(passed)
        self.assertIn("가치 검토를 하지 못했습니다(RuntimeError)", note)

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


class ManualGenerateReviewTests(TestCase):
    def test_manual_ai_post_is_reviewed_and_kept_private_when_weak(self):
        admin = get_user_model().objects.create_superuser("manual-admin", "", "pw")
        self.client.force_login(admin)
        ai_data = {"title": "Revit 패밀리 정리 순서", "content": varied_guide_html(), "tags": "", "category": "bim"}
        with mock.patch("core.views.generate_ai_post", return_value=ai_data), value_review(FAIL):
            self.client.post("/ai-post/generate/", {"keywords": "Revit 패밀리 정리 순서", "category": "bim"})
        post = Post.objects.get()
        self.assertFalse(post.is_published)
        self.assertFalse(post.ai_review_passed)
        self.assertIn("가치 검토 4/10 미달", post.ai_review_note)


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
