import json
import tempfile
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from core import ai_writer, auto_post_quality as quality, gpt_ai, post_pipeline as pipeline
from core.management.commands import run_ai_auto_writer as writer
from core.management.commands import run_business_content_agent as agent
from core.models import AIAutoKeywordQueue, AIAutoWriterSetting, Post
from core.topic_overlap import SKIP_PREFIX

LAW = "https://www.law.go.kr/LSW/info.do?cls=01&lsJoLnkSeq=1028"
NOTES = "정비구역 지정 내용은 공보에 고시한다. " * 20


def found():
    return pipeline.Research(notes=NOTES, sources=[{"title": "도시정비법 제16조", "url": LAW}])


def body(marker="처음", link=True):
    text = "정비구역 이름으로 관할 구청 공보를 검색하면 지정 고시와 변경 고시가 날짜순으로 나와요. " * 14
    source = f'<p>지정 고시는 <a href="{LAW}">도시정비법 제16조</a>에 따라 공보에 실려요.</p>' if link else ""
    sections = "".join(f"<h2>{marker} {n}단계</h2><p>{text}</p>" for n in range(1, 4))
    return f'<div class="post-body post-theme-teal">\n{sections}{source}<ul><li>고시문</li><li>인가서</li><li>의사록</li></ul>\n</div>'


def verdict(score, problems=(), critical=()):
    return {"score": score, "passed": score >= 8 and not critical, "critical": list(critical), "problems": list(problems)}


class SpecTableTests(SimpleTestCase):
    """2026-12-20 공개된 #843처럼 엉뚱한 글에 컴퓨터 사양표가 들어가지 않는다."""

    def test_recent_titles_in_the_instructions_do_not_force_a_spec_table(self):
        instructions = "최근 글 제목: iOS·iPadOS 27.2 App Replacement\n두 가지를 견주는 제목, 비교표, 노트북, 제품"
        for topic in ("BIM자격증 준비 전 포트폴리오에 어떤 모델 검토 과정을 담을까", "재개발절차 단계별 문서 비교",
                      "철근 현장 비교 방법", "안전 모니터링 시스템 비교", "노트북 화면 캡처가 흐릴 때 배율 맞추기"):
            self.assertFalse(ai_writer.is_product_comparison_topic("bim", topic, "natural", instructions, topic), topic)

    def test_real_computer_comparisons_still_get_one(self):
        for topic in ("맥북 에어 vs XPS 13", "BIM용 노트북 추천", "iPad와 갤럭시탭 차이"):
            self.assertTrue(ai_writer.is_product_comparison_topic("tool_recommend", topic, "natural"), topic)

    def test_a_table_of_placeholders_is_a_problem(self):
        rows = "".join(f"<tr><td>{name}</td><td>제품별 상이</td><td>공식 확인 필요</td></tr>" for name in ("CPU", "메모리", "배터리"))
        problems = quality.check_auto_post("제목", body() + f"<table>{rows}</table>")
        self.assertTrue(any("상이" in problem for problem in problems), problems)
        real = "".join(f"<tr><td>{name}</td><td>{dpi} dpi</td><td>확인 필요</td></tr>" for name, dpi in (("인쇄", 2400), ("웹", 400), ("일반", 1200)))
        self.assertEqual(quality.empty_tables(f"<table>{real}</table>"), 0)


class ResearchTests(SimpleTestCase):
    def search(self, text, sources):
        return mock.patch.object(gpt_ai, "search", return_value=gpt_ai.SearchResult(text=text, sources=sources, search_calls=1))

    def test_notes_carry_numbered_official_sources_only(self):
        text = NOTES + f" 공보에 고시한다. ([law.go.kr]({LAW}&utm_source=openai)) 후기 글. ([블로그](https://blog.naver.com/a/1))"
        with self.search(text, [{"title": "# 도시정비법", "url": LAW + "&utm_source=openai"}, {"title": "후기", "url": "https://blog.naver.com/a/1"}]):
            result = pipeline.research("재개발절차")
        self.assertEqual(result.sources, [{"title": "도시정비법", "url": LAW}])
        self.assertIn("고시한다. [1]", result.notes)
        self.assertIn("[출처 약함]", result.notes)
        self.assertNotIn("blog.naver.com", result.evidence())

    def test_a_topic_without_sources_is_not_written(self):
        with self.search(NOTES, [{"title": "후기", "url": "https://m.blog.naver.com/a/1"}]):
            with self.assertRaises(pipeline.NoEvidence):
                pipeline.research("재개발절차")


class LinkTests(SimpleTestCase):
    def test_only_researched_and_own_links_stay(self):
        html = (f'<p><a href="{LAW.replace("&", "&amp;")}">법</a> <a href="https://fake.example/x">지어낸 자료</a> '
                '<a href="/calc/">계산기</a> <a href="//evil.example">밖</a> 근거 [1].</p>')
        cleaned, dropped = pipeline.keep_known_links(html, {LAW})
        self.assertEqual(dropped, 2)
        self.assertIn('href="https://www.law.go.kr/LSW/info.do?cls=01&amp;lsJoLnkSeq=1028" target="_blank" rel="noopener nofollow"', cleaned)
        self.assertIn('<a href="/calc/">', cleaned)
        self.assertIn("지어낸 자료", cleaned)
        self.assertNotIn("fake.example", cleaned)
        self.assertNotIn("[1]", cleaned)

    def test_the_reviewer_sees_the_address_as_it_is(self):
        for address in (LAW, LAW.replace("&", "&amp;")):
            self.assertIn(LAW, quality.review_text(f'<p><a href="{address}">법</a></p>'))

    def test_sources_are_listed_when_the_body_has_no_link(self):
        self.assertIn("lsJoLnkSeq=1028", pipeline.with_sources(body(link=False), "{}", found()))
        self.assertNotIn("<h2>출처</h2>", pipeline.with_sources(body(), "{}", found()))


@mock.patch.object(quality, "VALUE_REVIEW_ENABLED", True)
class ImproveTests(TestCase):
    def improve(self, reviews, answers, **options):
        data = {"title": "재개발절차, 어디까지 왔는지 보는 문서", "content": body()}
        with mock.patch.object(quality, "review_post_value", side_effect=reviews) as review, \
                mock.patch.object(gpt_ai, "generate_text", side_effect=answers) as gpt:
            result = pipeline.improve(data, found(), keyword="재개발절차", **options)
        return data, result, review, gpt

    def answer(self, marker, title="재개발절차, 어디까지 왔는지 보는 문서"):
        return json.dumps({"title": title, "content": body(marker)}, ensure_ascii=False)

    def test_the_reviewers_points_are_fixed_and_reviewed_again(self):
        data, result, review, gpt = self.improve(
            [verdict(6, ["제50조 근거가 없다"]), verdict(9)], [self.answer("고친")])
        self.assertTrue(result.passed)
        self.assertIn("고친 1단계", data["content"])
        self.assertIn("제50조 근거가 없다", gpt.call_args.args[0])
        self.assertIn(NOTES.strip()[:40], gpt.call_args.args[0])
        self.assertIn(NOTES.strip()[:40], review.call_args.kwargs["evidence"])

    def test_the_best_version_is_kept_when_a_fix_makes_it_worse(self):
        data, result, _review, _gpt = self.improve(
            [verdict(7, ["가"]), verdict(8, ["나"]), verdict(5, ["다"])], [self.answer("두번째"), self.answer("세번째")])
        self.assertTrue(result.passed)
        self.assertEqual(result.score, 8)
        self.assertIn("두번째 1단계", data["content"])

    def test_it_stops_after_two_fixes_and_still_fails(self):
        _data, result, review, gpt = self.improve(
            [verdict(5, ["가"]), verdict(6, ["나"]), verdict(7, ["다"])], [self.answer("둘"), self.answer("셋")])
        self.assertFalse(result.passed)
        self.assertEqual((review.call_count, gpt.call_count), (3, 2))

    def test_a_broken_fix_is_not_used(self):
        for bad in (json.dumps({"title": "x", "content": "<p>짧다</p>"}), "깨진 답"):
            data, result, _review, _gpt = self.improve([verdict(8, ["가"])], [bad])
            self.assertTrue(result.passed)
            self.assertIn("처음 1단계", data["content"])

    def test_the_style_wrapper_survives_a_fix(self):
        bare = body("고친").replace('<div class="post-body post-theme-teal">\n', "").replace("\n</div>", "")
        data, _result, _review, _gpt = self.improve(
            [verdict(6, ["가"]), verdict(9)], [json.dumps({"title": "", "content": bare}, ensure_ascii=False)])
        self.assertTrue(data["content"].startswith('<div class="post-body post-theme-teal">'))
        self.assertTrue(data["content"].rstrip().endswith("</div>"))

    def test_points_that_must_be_fixed_are_fixed_even_with_a_good_score(self):
        data, _result, _review, gpt = self.improve([verdict(10), verdict(9)], [self.answer("풀어 쓴")], always_fix=["말투가 딱딱하다"])
        self.assertIn("말투가 딱딱하다", gpt.call_args.args[0])
        self.assertIn("풀어 쓴 1단계", data["content"])


class HourlyWriterTests(TestCase):
    def setUp(self):
        self.item = AIAutoKeywordQueue.objects.create(category="construction_real", keyword="재개발절차 단계별 문서", status="waiting", news_context="{}")

    def run_writer(self, *args, research=None, **patches):
        ai_data = {"title": "재개발절차, 어디까지 왔는지 보는 문서", "content": body(), "category": "construction_real", "tags": ""}
        research = research or mock.Mock(return_value=found())
        with mock.patch.object(pipeline, "is_ready", return_value=True), mock.patch.object(pipeline, "research", research), \
                mock.patch.object(writer, "ensure_today_auto_keyword_queue", return_value=0), \
                mock.patch.object(writer, "generate_ai_post", return_value=ai_data) as generate:
            out = StringIO()
            call_command("run_ai_auto_writer", *args, stdout=out)
        self.item.refresh_from_db()
        return generate, out.getvalue()

    def test_the_writer_gets_the_notes_and_the_post_keeps_its_source(self):
        generate, _out = self.run_writer("--force")
        self.assertEqual(self.item.status, "done", self.item.error_message)
        prompt = generate.call_args.kwargs["body_prompt"]
        self.assertIn("정비구역 지정 내용은 공보에 고시한다", prompt)
        self.assertIn(LAW, prompt)
        self.assertNotIn("CPU/칩셋", prompt)
        post = Post.objects.get()
        self.assertIn("lsJoLnkSeq=1028", post.content)
        self.assertIn("조사 출처 1개", post.ai_review_note)

    def test_nothing_is_written_without_evidence(self):
        generate, _out = self.run_writer("--force", research=mock.Mock(side_effect=pipeline.NoEvidence("근거로 쓸 자료를 찾지 못해")))
        generate.assert_not_called()
        self.assertEqual(self.item.status, "failed")
        self.assertIn("근거로 쓸 자료", self.item.error_message)

    def test_failed_tries_count_toward_a_daily_cap(self):
        setting = AIAutoWriterSetting.load()
        setting.is_enabled, setting.daily_limit, setting.next_run_at = True, 1, None
        setting.save()
        now = timezone.now()
        AIAutoKeywordQueue.objects.create(category="bim", keyword="겹침", status="failed", started_at=now, error_message=SKIP_PREFIX + "x")
        AIAutoKeywordQueue.objects.create(category="bim", keyword="어제", status="failed", started_at=now - timedelta(days=1, hours=1))
        AIAutoKeywordQueue.objects.create(category="bim", keyword="하나", status="failed", started_at=now)
        self.assertEqual(pipeline.tries_left(setting, now), 1)
        AIAutoKeywordQueue.objects.create(category="bim", keyword="둘", status="failed", started_at=now)
        self.assertEqual(pipeline.tries_left(setting, now), 0)
        generate, out = self.run_writer()
        generate.assert_not_called()
        self.assertIn("다 써 봐서 멈춥니다", out)
        self.assertEqual(self.item.status, "waiting")
        setting.refresh_from_db()
        self.assertGreater(setting.next_run_at, now)


class ResearchedBodyTests(SimpleTestCase):
    def test_a_researched_body_skips_the_old_search_and_the_news_rewrite(self):
        answer = json.dumps({"title": "재개발절차, 어디까지 왔는지 보는 문서", "content": body(), "content_images": []}, ensure_ascii=False)
        with mock.patch.object(pipeline, "write_body", return_value=answer) as write, \
                mock.patch.object(ai_writer, "build_recent_issue_context") as recent, \
                mock.patch.object(ai_writer, "_cblfc25_search_many") as news, \
                mock.patch.object(ai_writer, "generate_post_body_text") as old:
            data = ai_writer.generate_ai_post(category="construction_real", keywords="재개발절차", writing_style="natural",
                                              make_thumbnail=False, body_prompt="조사 메모로 쓴다")
        write.assert_called_once_with("조사 메모로 쓴다")
        for unused in (recent, news, old):
            unused.assert_not_called()
        self.assertEqual(data["_factcheck_status"], "RESEARCHED")
        self.assertIn("lsJoLnkSeq=1028", data["content"])


class ContentEmployeeTests(TestCase):
    def test_the_news_draft_is_rewritten_only_when_it_passes(self):
        draft = ("Rhino 9 도입 점검", body(link=False))
        self.assertEqual(agent.rewrite_like_a_blog(*draft, "source", LAW, 0), draft)

        def better(data, _found, **options):
            self.assertEqual(options["always_fix"], agent.STYLE_FIXES)
            data["title"], data["content"] = "Rhino 9, 뭐가 달라졌을까요", body("새")
            return quality.ReviewResult(passed, "")

        for passed in (True, False):
            with mock.patch.object(pipeline, "is_ready", return_value=True), mock.patch.object(pipeline, "improve", side_effect=better):
                title, _html = agent.rewrite_like_a_blog(*draft, "source", LAW, 0)
            self.assertEqual(title, "Rhino 9, 뭐가 달라졌을까요" if passed else draft[0])


class SavedPostTests(TestCase):
    """미리보기는 글을 바꾸지 않고, 적용은 미리보기 뒤에 바뀐 글을 덮어쓰지 않는다."""

    def test_preview_then_apply(self):
        first = Post.objects.create(category="bim", title="첫 글 제목입니다", content=body("옛"), is_published=True)
        second = Post.objects.create(category="bim", title="둘째 글 제목입니다", content=body("옛"), is_published=True)
        weak = Post.objects.create(category="bim", title="셋째 글 제목입니다", content=body("옛"), is_published=True)

        def improved(post, log=None):
            return body("새"), quality.ReviewResult(post.pk != weak.pk, "가치 검토 9/10 통과", score=9), found()

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(pipeline, "improve_saved", side_effect=improved):
            path = str(Path(folder) / "preview.json")
            call_command("improve_posts", "--ids", f"{first.pk},{second.pk},{weak.pk}", "--out", path, stdout=StringIO())
            first.refresh_from_db()
            self.assertIn("옛 1단계", first.content)
            Post.objects.filter(pk=second.pk).update(content=body("사장님이 고친"))
            call_command("improve_posts", "--apply", path, stdout=StringIO())
        for post, marker in ((first, "새"), (second, "사장님이 고친"), (weak, "옛")):
            post.refresh_from_db()
            self.assertIn(f"{marker} 1단계", post.content)
        self.assertEqual(first.title, "첫 글 제목입니다")
        self.assertIn("조사 출처 1개", first.ai_review_note)

    def test_a_fix_that_loses_a_photo_is_not_used(self):
        photo = '<figure><img src="/media/a.jpg" alt=""></figure>'
        self.assertEqual(pipeline._broken(body() + photo, body("새")), "사진 자리가 바뀜")
        self.assertEqual(pipeline._broken(body() + photo, photo + body("새")), "")


class DailyTryLimitTests(SimpleTestCase):
    def test_tries_are_twice_the_goal_but_at_most_six(self):
        # 2026-12-22 사용자: 하루 시도는 6번까지
        self.assertEqual(pipeline.daily_try_limit(mock.Mock(daily_limit=4)), 6)
        self.assertEqual(pipeline.daily_try_limit(mock.Mock(daily_limit=30)), 6)
        self.assertEqual(pipeline.daily_try_limit(mock.Mock(daily_limit=2)), 4)
