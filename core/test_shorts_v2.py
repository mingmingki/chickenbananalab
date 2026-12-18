"""쇼츠 v2(core/shorts_engine.py + shorts_maker + make_shorts) 테스트."""

import json
import shutil
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from . import shorts_engine as E
from . import shorts_maker
from .models import Post

TEMP_MEDIA = tempfile.mkdtemp(prefix="abc-main-shorts-")


def tearDownModule():
    shutil.rmtree(TEMP_MEDIA, ignore_errors=True)


def _result(name="a"):
    return {
        "engine": 2, "video": f"shorts/{name}.mp4", "cover": f"shorts_covers/{name}.jpg", "srt": f"shorts/{name}.srt",
        "plan": {"headline": ["철근"], "scenes": [{"narration": "철근", "label": "철근", "picture": 0, "start": 0, "duration": 2}]},
        "method": "gpt", "voice": "cedar", "music": "", "duration": 36.0, "seconds": 90,
        "youtube": {"title": "철근 검측 체크", "description": "설명", "hashtags": ["#철근", "#Shorts"], "text": "설명\n\n#철근 #Shorts"},
    }


@override_settings(MEDIA_ROOT=TEMP_MEDIA, SITE_DOMAIN="www.abchickend.com", BASE_DIR=Path(TEMP_MEDIA))
class ShortsV2Tests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user("shortstaff", password="x", is_staff=True)
        self.post = Post.objects.create(category="construction_work", title="철근 검측 체크포인트",
                                        content="<h2>피복</h2><p>피복 두께를 확인합니다. 부족하면 재시공입니다.</p>", is_published=True)

    def test_button_queues_and_launches(self):
        self.client.force_login(self.staff)
        with mock.patch("core.shorts_runs.launch") as launch:
            response = self.client.post(reverse("post_generate_shorts", args=[self.post.pk]), {"next": "/dashboard/?tab=all"})
        # 만드는 동안 AB치킨D컷 편집기(AI 쇼츠 화면)가 열린다
        self.assertRedirects(response, reverse("mini_capcut_editor", args=[self.post.pk]), fetch_redirect_response=False)
        launch.assert_called_once()
        self.post.refresh_from_db()
        self.assertEqual(self.post.shorts_status, "queued")

    def test_button_does_not_double_queue(self):
        Post.objects.filter(pk=self.post.pk).update(shorts_status="processing")
        self.client.force_login(self.staff)
        with mock.patch("core.shorts_runs.launch") as launch:
            self.client.post(reverse("post_generate_shorts", args=[self.post.pk]))
        launch.assert_not_called()

    def test_button_needs_staff(self):
        with mock.patch("core.shorts_runs.launch") as launch:
            response = self.client.post(reverse("post_generate_shorts", args=[self.post.pk]))
        self.assertEqual(response.status_code, 302)
        launch.assert_not_called()
        self.post.refresh_from_db()
        self.assertEqual(self.post.shorts_status, "none")

    def test_command_saves_info_and_dashboard_shows_copy(self):
        Post.objects.filter(pk=self.post.pk).update(shorts_status="queued")

        def fake_make(post):
            result = _result("a")
            path = Path(TEMP_MEDIA) / "shorts" / "a.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(shorts_maker.made_info(result), ensure_ascii=False), encoding="utf-8")
            return result

        with mock.patch("core.shorts_maker.make_for_post", side_effect=fake_make):
            call_command("make_shorts", stdout=StringIO())
        self.post.refresh_from_db()
        self.assertEqual(self.post.shorts_status, "done")
        self.assertEqual(self.post.shorts_video.name, "shorts/a.mp4")
        info = shorts_maker.made(self.post)
        self.assertEqual(info["voice"], "cedar")
        self.assertTrue(shorts_maker.youtube_text(info).startswith("철근 검측 체크\n\n설명"))
        self.client.force_login(self.staff)
        response = self.client.get("/dashboard/")
        self.assertContains(response, "유튜브용 제목·설명 복사")
        self.assertContains(response, "/media/shorts/a.srt")
        self.assertContains(response, "쇼츠 다시 만들기")

    def test_command_records_failure(self):
        Post.objects.filter(pk=self.post.pk).update(shorts_status="queued")
        with mock.patch("core.shorts_maker.make_for_post", side_effect=E.ShortsError("ffmpeg 없음")):
            call_command("make_shorts", stdout=StringIO())
        self.post.refresh_from_db()
        self.assertEqual(self.post.shorts_status, "failed")
        self.assertIn("ffmpeg", self.post.shorts_error)

    def test_remake_deletes_old_side_files(self):
        folder = Path(TEMP_MEDIA) / "shorts"
        folder.mkdir(parents=True, exist_ok=True)
        for name in ("old.mp4", "old.srt", "old.json"):
            (folder / name).write_text("x", encoding="utf-8")
        Post.objects.filter(pk=self.post.pk).update(shorts_status="queued", shorts_video="shorts/old.mp4")
        with mock.patch("core.shorts_maker.make_for_post", return_value=_result("new")):
            call_command("make_shorts", stdout=StringIO())
        for name in ("old.mp4", "old.srt", "old.json"):
            self.assertFalse((folder / name).exists(), name)

    def test_cut_generate_makes_draft_and_queues_video(self):
        self.client.force_login(self.staff)
        with mock.patch("core.shorts_runs.launch") as launch:
            response = self.client.post(reverse("chickenbanana_cut_generate"), {
                "category": "construction_work", "title": "철근 검측 쇼츠", "keyword": "철근 검측",
                "scripts": ["철근 검측, 뭘 먼저 볼까요?", "피복 두께부터 봐요.", "사진 기록까지 남기면 끝이에요."],
            })
        launch.assert_called_once()
        post = Post.objects.get(title="철근 검측 쇼츠")
        self.assertRedirects(response, reverse("mini_capcut_editor", args=[post.pk]), fetch_redirect_response=False)
        self.assertFalse(post.is_published)
        self.assertEqual(post.shorts_status, "queued")
        self.assertIn("철근 검측", post.tags)
        self.assertEqual(shorts_maker.script_lines(post), ["철근 검측, 뭘 먼저 볼까요?", "피복 두께부터 봐요.", "사진 기록까지 남기면 끝이에요."])
        self.assertEqual(shorts_maker.source_for_post(post).keyword, "철근 검측")

    def test_cut_generate_editor_only(self):
        self.client.force_login(self.staff)
        with mock.patch("core.shorts_runs.launch") as launch:
            response = self.client.post(reverse("chickenbanana_cut_generate"), {
                "category": "bim", "title": "편집기만", "scripts": ["하나입니다", "둘입니다"], "open_editor": "on",
            })
        launch.assert_not_called()
        post = Post.objects.get(title="편집기만")
        self.assertRedirects(response, reverse("mini_capcut_editor", args=[post.pk]) + "?mode=timeline", fetch_redirect_response=False)

    def test_cut_ai_script_uses_blog_key(self):
        self.client.force_login(self.staff)
        fake = json.dumps({"title": "철근 검측 30초", "scripts": [f"대본 {i}" for i in range(1, 11)]}, ensure_ascii=False)
        with mock.patch("core.gpt_ai.is_configured", return_value=True), mock.patch("core.gpt_ai.generate_structured", return_value=fake):
            data = self.client.post(reverse("chickenbanana_cut_ai_script"), {"category": "construction_work", "keyword": "철근 검측"}).json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["title"], "철근 검측 30초")
        self.assertEqual(len(data["scripts"]), 10)
        self.assertFalse(data["fallback"])

    def test_source_uses_own_media_only(self):
        from PIL import Image

        path = Path(TEMP_MEDIA) / "post_content_images" / "rebar.jpg"
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (1200, 800), (90, 90, 90)).save(path)
        post = Post(pk=99, category="construction_work", title="철근", content=(
            '<figure><img src="/media/post_content_images/rebar.jpg"><figcaption>AI 생성 참고 이미지</figcaption></figure>'
            '<img src="https://example.com/other.jpg">'))
        source = shorts_maker.source_for_post(post)
        self.assertEqual([Path(p.path).name for p in source.pictures], ["rebar.jpg"])
        self.assertEqual(source.pictures[0].credit, "AI 생성 이미지")
        self.assertEqual(source.url, "https://www.abchickend.com/post/99/")
        self.assertEqual(shorts_maker.brand().voice, "cedar")


@override_settings(MEDIA_ROOT=TEMP_MEDIA, BASE_DIR=Path(TEMP_MEDIA))
@unittest.skipUnless(E.ffmpeg_bin() and E.has_korean_font(), "ffmpeg와 한글 글꼴이 있는 곳에서만")
class ShortsV2RenderTests(TestCase):
    def test_cut_script_renders_text_cards_without_gpt(self):
        post = Post.objects.create(category="bim", title="Revit 패밀리 정리", is_published=False, content=(
            "<h2>AB치킨D컷 쇼츠 대본</h2><ol><li>패밀리 이름부터 정리해요.</li><li>매개변수는 공유로 묶어요.</li>"
            "<li>마지막으로 폴더를 나눠요.</li></ol>"))
        with mock.patch("core.gpt_ai.is_configured", return_value=False):
            result = shorts_maker.make_for_post(post)
        self.assertEqual(result["method"], "script")
        self.assertEqual(len(result["plan"]["scenes"]), 3)
        self.assertGreater((Path(TEMP_MEDIA) / result["video"]).stat().st_size, 10000)
        info = json.loads((Path(TEMP_MEDIA) / (result["video"][:-4] + ".json")).read_text(encoding="utf-8"))
        self.assertEqual(info["method"], "script")
        self.assertTrue((Path(TEMP_MEDIA) / result["srt"]).exists())
