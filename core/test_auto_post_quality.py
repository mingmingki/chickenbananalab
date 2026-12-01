import json
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from core.auto_post_quality import check_auto_post
from core.management.commands import run_ai_auto_writer as writer
from core.models import AIAutoKeywordQueue, AIAutoWriterSetting, AIFallbackTopic, Post


def guide_html(topic="Revit 패밀리 정리", extra=""):
    paragraph = (
        f"<p>{topic} 작업은 프로젝트 템플릿을 열고 사용하지 않는 패밀리 목록을 뽑는 데서 시작한다. "
        "패밀리 이름 규칙, 매개변수 공유 여부, 중첩 패밀리 사용처를 차례로 확인해야 파일이 가벼워지고 "
        "협업자가 같은 기준으로 모델을 고칠 수 있다. 정리 전에는 반드시 중앙 파일을 백업하고 "
        "로컬 사본에서 먼저 시험한 뒤 동기화한다.</p>"
    )
    sections = "".join(
        f"<h2>{index}단계 확인 사항</h2>" + paragraph * 3
        for index in range(1, 4)
    )
    checklist = "<ol><li>중앙 파일 백업</li><li>미사용 패밀리 목록 추출</li><li>이름 규칙 정리</li></ol>"
    return sections + checklist + extra


class QualityCheckTests(TestCase):
    def test_a_practical_guide_passes(self):
        self.assertEqual(check_auto_post("Revit 패밀리 정리 순서", guide_html()), [])

    def test_short_post_without_sections_or_lists_fails(self):
        problems = check_auto_post("짧은 글", "<p>짧은 소개만 있는 글입니다.</p>")
        self.assertEqual(len(problems), 3)
        self.assertIn("본문이", problems[0])
        self.assertIn("h2 소제목이 0개", problems[1])
        self.assertIn("목록이나 표가 없습니다", problems[2])

    def test_a_table_counts_as_followable_structure(self):
        html = guide_html().replace("<ol>", "<table><tr><td>").replace("</ol>", "</td></tr></table>")
        self.assertEqual(check_auto_post("표가 있는 글", html), [])

    def test_filler_phrases_fail(self):
        filler = "<p>" + "자세히 알아보겠습니다. " * 5 + "</p>"
        problems = check_auto_post("상투 표현", guide_html(extra=filler))
        self.assertEqual(len(problems), 1)
        self.assertIn("상투 표현이 5번", problems[0])

    def test_invented_first_person_experience_fails_without_owner_note(self):
        html = guide_html(extra="<p>제가 현장에서 써 보니 시간이 절반으로 줄었습니다.</p>")
        problems = check_auto_post("경험", html)
        self.assertEqual(len(problems), 1)
        self.assertIn("제가 현장에서", problems[0])
        self.assertEqual(check_auto_post("경험", html, allow_first_person=True), [])

    def test_same_title_or_copied_body_fails(self):
        html = guide_html()
        problems = check_auto_post("Revit 패밀리 정리!", html, existing_posts=[("revit 패밀리 정리", "<p>다른 글</p>")])
        self.assertIn("같은 제목의 글", problems[0])

        problems = check_auto_post("새 제목", html, existing_posts=[("예전 글", html)])
        self.assertIn("100% 겹칩니다", problems[0])

        other = guide_html(topic="Navisworks 간섭 검토").replace("패밀리", "모델")
        self.assertEqual(check_auto_post("새 제목", html, existing_posts=[("다른 주제", other[:300])]), [])


class TopicFirstQueueTests(TestCase):
    def setUp(self):
        self.setting = AIAutoWriterSetting.load()
        for field in writer.AUTO_NAVER_SETTING_FIELDS.values():
            setattr(self.setting, field, field == "use_bim")
        self.setting.keyword_count_per_category = 3
        self.setting.save()
        self.plain = AIFallbackTopic.objects.create(
            category="bim", title="Revit 뷰 템플릿 관리 기준",
            normalized_title="revit뷰템플릿관리기준", status=AIFallbackTopic.STATUS_APPROVED,
        )
        self.noted = AIFallbackTopic.objects.create(
            category="bim", title="Revit 공유 매개변수 파일 운영법",
            normalized_title="revit공유매개변수파일운영법", status=AIFallbackTopic.STATUS_APPROVED,
            owner_note="현장에서 공유 매개변수 파일을 하나로 합쳤더니 일람표 오류가 줄었다.",
        )
        AIFallbackTopic.objects.create(
            category="bim", title="검토 전 글감", normalized_title="검토전글감",
            status=AIFallbackTopic.STATUS_PENDING,
        )

    def news(self, *_args):
        return [{"keyword": "BIM 의무화 확대 발표", "reason": "뉴스", "source_url": "https://news.example/1"}]

    def test_approved_topics_come_first_with_noted_ones_leading(self):
        with mock.patch.object(writer, "recommend_keywords_from_news", side_effect=self.news):
            created = writer.refill_auto_queue_from_today_news(self.setting)

        self.assertEqual(created, 3)
        queue = list(AIAutoKeywordQueue.objects.order_by("order"))
        self.assertEqual(
            [item.keyword for item in queue],
            ["Revit 공유 매개변수 파일 운영법", "Revit 뷰 템플릿 관리 기준", "BIM 의무화 확대 발표"],
        )
        self.assertEqual(json.loads(queue[0].news_context)["topic_id"], self.noted.pk)
        self.assertNotIn("topic_id", json.loads(queue[2].news_context))

    def test_news_is_not_fetched_when_topics_fill_the_day(self):
        self.setting.keyword_count_per_category = 2
        self.setting.save()
        with mock.patch.object(writer, "recommend_keywords_from_news") as news:
            writer.refill_auto_queue_from_today_news(self.setting)
        news.assert_not_called()

    def test_topic_prompt_carries_the_owner_note_and_quality_rules(self):
        item = AIAutoKeywordQueue.objects.create(
            category="bim", keyword=self.noted.title,
            news_context=json.dumps({"keyword": self.noted.title, "topic_id": self.noted.pk}),
        )
        prompt = writer.build_auto_extra_prompt(item)
        self.assertIn("[운영자 메모]", prompt)
        self.assertIn("일람표 오류가 줄었다", prompt)
        self.assertIn("1인칭 경험은 이 메모에 있는 것만", prompt)
        self.assertIn("1,800~3,000자", prompt)
        self.assertNotIn("관련 뉴스", prompt)

    def test_news_prompt_also_carries_the_quality_rules(self):
        item = AIAutoKeywordQueue.objects.create(category="bim", keyword="BIM 의무화 확대 발표", news_context="{}")
        prompt = writer.build_auto_extra_prompt(item)
        self.assertIn("관련 뉴스", prompt)
        self.assertIn("지어내지 마세요", prompt)
        self.assertNotIn("사람이 직접 정리한 개인 블로그 글처럼", prompt)


class AutoWriterQualityGateTests(TestCase):
    def setUp(self):
        self.setting = AIAutoWriterSetting.load()
        self.item = AIAutoKeywordQueue.objects.create(
            category="bim", keyword="Revit 패밀리 정리 순서", news_context="{}", status="waiting",
        )

    def run_writer(self, content):
        ai_data = {"title": "Revit 패밀리 정리 순서", "content": content, "category": "bim", "tags": ""}
        with mock.patch.object(writer, "generate_ai_post", return_value=ai_data):
            call_command("run_ai_auto_writer", "--force", stdout=StringIO())
        self.item.refresh_from_db()

    def test_weak_draft_is_not_saved(self):
        self.run_writer("<p>짧은 글</p>")
        self.assertEqual(self.item.status, "failed")
        self.assertIn("품질 기준 미달", self.item.error_message)
        self.assertFalse(Post.objects.exists())

    def test_good_draft_is_saved_unpublished(self):
        self.run_writer(guide_html())
        self.assertEqual(self.item.status, "done", self.item.error_message)
        post = Post.objects.get()
        self.assertFalse(post.is_published)
        self.assertEqual(self.item.generated_post, post)


class OwnerNotePageTests(TestCase):
    def test_owner_note_is_saved_from_the_topic_page(self):
        admin = get_user_model().objects.create_superuser("topic-admin", "", "pw")
        self.client.force_login(admin)
        topic = AIFallbackTopic.objects.create(
            category="bim", title="Revit 링크 모델 관리", normalized_title="revit링크모델관리",
        )
        response = self.client.post(
            "/dashboard/ai-fallback-topics/?page=2",
            {"action": "save_note", "topic_id": topic.pk, "owner_note": "  링크는 상대 경로로 건다.  "},
        )
        self.assertRedirects(response, "/dashboard/ai-fallback-topics/?page=2", fetch_redirect_response=False)
        topic.refresh_from_db()
        self.assertEqual(topic.owner_note, "링크는 상대 경로로 건다.")

        html = self.client.get("/dashboard/ai-fallback-topics/").content.decode("utf-8")
        self.assertIn("메모 있음", html)
        self.assertIn('name="owner_note"', html)


class DraftPostImportTests(TestCase):
    def test_every_bundled_draft_passes_the_quality_check(self):
        from core.management.commands.import_draft_posts import DEFAULT_DIR, read_draft

        files = sorted(DEFAULT_DIR.glob("*.html"))
        self.assertEqual(len(files), 5)
        for path in files:
            draft = read_draft(path)
            self.assertEqual(check_auto_post(draft["title"], draft["content"]), [], path.name)
            self.assertLessEqual(len(draft["meta_description"]), 160, path.name)
            self.assertNotIn("<h1", draft["content"], path.name)

    def test_import_adds_unpublished_drafts_once(self):
        out = StringIO()
        call_command("import_draft_posts", stdout=out)
        self.assertEqual(Post.objects.count(), 5)
        self.assertFalse(Post.objects.filter(is_published=True).exists())
        self.assertIn("넣은 초안 5개", out.getvalue())

        out = StringIO()
        call_command("import_draft_posts", stdout=out)
        self.assertEqual(Post.objects.count(), 5)
        self.assertIn("건너뜀 5개", out.getvalue())

    def test_dry_run_adds_nothing(self):
        call_command("import_draft_posts", "--dry-run", stdout=StringIO())
        self.assertFalse(Post.objects.exists())

    def test_imported_draft_renders_for_admin(self):
        call_command("import_draft_posts", stdout=StringIO())
        admin = get_user_model().objects.create_superuser("draft-admin", "", "pw")
        self.client.force_login(admin)
        post = Post.objects.get(category="dynamo_automation")
        response = self.client.get(post.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertIn("Element.SetParameterByName", response.content.decode("utf-8"))
