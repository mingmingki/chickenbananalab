"""AB치킨D컷 편집기 — AI 쇼츠 화면(abchickend.com): 띄우기, 고친 대본 저장·다시 만들기, 영상 글로 올리기."""

import io
import json
import os
import shutil
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from . import shorts_edit, shorts_maker
from . import shorts_engine as E
from .models import Post

TEMP_ROOT = tempfile.mkdtemp(prefix="abc-main-shorts-edit-")
TEMP_MEDIA = str(Path(TEMP_ROOT) / "media")


def tearDownModule():
    shutil.rmtree(TEMP_ROOT, ignore_errors=True)


def _image(rel, size=(1200, 800), color=(90, 90, 90)):
    path = Path(TEMP_MEDIA) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


def _file(rel, data=b"video"):
    path = Path(TEMP_MEDIA) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _info():
    return {
        "engine": 2, "method": "script", "voice": "cedar", "duration": 21.0, "srt": "shorts/s.srt",
        "made_at": "2026-12-18T09:00:00", "headline": ["철근 검측", "체크포인트"], "highlight": "철근",
        "scenes": [
            {"narration": "철근 검측, 뭘 먼저 볼까요?", "captions": ["철근 검측,", "뭘 먼저 볼까요?"], "label": "주제",
             "emphasis": "철근", "picture": 0, "start": 0, "duration": 3.0},
            {"narration": "피복 두께부터 봐요.", "captions": [], "label": "피복", "emphasis": "피복", "picture": -1,
             "start": 3.0, "duration": 2.5},
        ],
        "youtube": {"title": "철근 검측 체크", "description": "현장에서 바로 보는 순서.", "hashtags": ["#철근", "#Shorts"],
                    "text": "현장에서 바로 보는 순서.\n\n#철근 #Shorts"},
        "pictures": [{"path": "post_content_images/rebar.jpg", "caption": "", "credit": ""}],
    }


@override_settings(MEDIA_ROOT=TEMP_MEDIA, BASE_DIR=Path(TEMP_ROOT), SITE_DOMAIN="www.abchickend.com")
class MainShortsEditorTests(TestCase):
    def setUp(self):
        _image("post_content_images/rebar.jpg")
        _file("shorts/s.mp4")
        _image("shorts_covers/s.jpg", size=(450, 800))
        (Path(TEMP_MEDIA) / "shorts" / "s.json").write_text(json.dumps(_info(), ensure_ascii=False), encoding="utf-8")
        self.staff = get_user_model().objects.create_user("editstaff", password="x", is_staff=True)
        self.client.force_login(self.staff)
        self.cut = Post.objects.create(
            category="construction_work", title="철근 검측 쇼츠", is_published=False, tags="AB치킨D컷,쇼츠,철근",
            content="<h2>AB치킨D컷 쇼츠 대본</h2><ol><li>철근 검측, 뭘 먼저 볼까요?</li><li>피복 두께부터 봐요.</li></ol>",
            shorts_status="done", shorts_video="shorts/s.mp4", shorts_cover="shorts_covers/s.jpg", shorts_created_at=timezone.now(),
        )

    def _json(self, name, body, pk=None):
        return self.client.post(reverse(name, args=[pk or self.cut.pk]), json.dumps(body), content_type="application/json")

    def _plan(self, post=None):
        state = shorts_edit.editor_state(shorts_maker.made(post or self.cut), None, [], TEMP_MEDIA, "/media/")
        return {k: state[k] for k in ("headline", "highlight", "scenes", "pictures", "youtube")}

    def test_editor_opens_shorts_screen(self):
        response = self.client.get(reverse("mini_capcut_editor", args=[self.cut.pk]))
        self.assertContains(response, "AB치킨D컷 편집기")
        self.assertContains(response, 'id="shorts-editor-data"')
        self.assertContains(response, "/media/shorts/s.mp4")
        self.assertContains(response, "영상 글로 올리기")
        self.assertContains(response, "?mode=timeline")
        self.assertNotContains(response, "mini_capcut_editor.js")
        data = response.context["shorts_editor"]
        self.assertEqual(data["plan"]["scenes"][0]["captions"], ["철근 검측,", "뭘 먼저 볼까요?"])
        self.assertEqual(data["plan"]["pictures"][0]["url"], "/media/post_content_images/rebar.jpg")
        self.assertEqual(data["video"]["srt"], "/media/shorts/s.srt")
        # 예전 타임라인 편집기
        response = self.client.get(reverse("mini_capcut_editor", args=[self.cut.pk]) + "?mode=timeline")
        self.assertContains(response, "mini_capcut_editor.js")
        self.assertContains(response, "AI 쇼츠 화면")

    def test_editor_needs_staff(self):
        self.client.logout()
        response = self.client.get(reverse("mini_capcut_editor", args=[self.cut.pk]))
        self.assertEqual(response.status_code, 302)
        response = self._json("shorts_editor_save", {"plan": self._plan()})
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(shorts_edit.load_draft(TEMP_ROOT, self.cut.pk))

    def test_save_render_and_status(self):
        plan = self._plan()
        plan["scenes"][1]["narration"] = "피복 두께를 자로 재요."
        response = self._json("shorts_editor_save", {"plan": plan})
        self.assertTrue(response.json()["ok"])
        self.assertFalse(shorts_edit.load_draft(TEMP_ROOT, self.cut.pk)["queued"])
        page = self.client.get(reverse("mini_capcut_editor", args=[self.cut.pk]))
        self.assertTrue(page.context["shorts_editor"]["plan"]["pending_changes"])
        with mock.patch("core.shorts_runs.launch") as launch:
            response = self._json("shorts_editor_save", {"plan": plan, "render": True})
        launch.assert_called_once()
        self.assertEqual(response.json()["status"], "queued")
        self.assertEqual(self.client.get(reverse("shorts_editor_status", args=[self.cut.pk])).json()["status"], "queued")
        response = self._json("shorts_editor_save", {"fresh": True})
        self.assertEqual(response.status_code, 409)

    def test_launch_failure_is_reported(self):
        with mock.patch("core.shorts_runs.launch", side_effect=OSError("no")):
            response = self._json("shorts_editor_save", {"plan": self._plan(), "render": True})
        self.assertFalse(response.json()["ok"])
        self.assertIn("저장했으니", response.json()["error"])

    def test_make_one_with_draft_keeps_published_link(self):
        info = _info()
        info.update(published_post_id=123, published_video="shorts/s.mp4")
        (Path(TEMP_MEDIA) / "shorts" / "s.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        plan = self._plan()
        plan["scenes"][0]["narration"] = "철근 검측은 순서가 있어요."
        shorts_edit.save_draft(TEMP_ROOT, self.cut.pk, shorts_edit.clean_payload(plan, TEMP_MEDIA), queued=True)
        Post.objects.filter(pk=self.cut.pk).update(shorts_status="queued")

        def fake_video(source, brand, media_root, gpt=None, plan=None, cache_dir=None, **kwargs):
            self.assertEqual(plan["scenes"][0]["narration"], "철근 검측은 순서가 있어요.")
            self.assertEqual(Path(cache_dir), Path(TEMP_ROOT) / ".shorts_work" / str(self.cut.pk) / "voice")
            _file("shorts/t.mp4")
            return {"engine": 2, "video": "shorts/t.mp4", "cover": "shorts_covers/s.jpg", "srt": "shorts/t.srt",
                    "method": "edited", "voice": "cedar", "duration": 20, "plan": {"headline": ["a"], "scenes": [{"narration": "x"}]},
                    "youtube": {"title": "t"}, "pictures": []}

        with mock.patch("core.shorts_engine.make_video", side_effect=fake_video):
            call_command("make_shorts", stdout=StringIO())
        self.cut.refresh_from_db()
        self.assertEqual(self.cut.shorts_status, "done")
        self.assertEqual(self.cut.shorts_video.name, "shorts/t.mp4")
        made = shorts_maker.made(self.cut)
        self.assertEqual(made["method"], "edited")
        self.assertEqual(made["published_post_id"], 123)
        self.assertIsNone(shorts_edit.load_draft(TEMP_ROOT, self.cut.pk))

    def test_publish_cut_draft_becomes_video_post(self):
        response = self._json("shorts_editor_publish", {
            "title": "철근 검측 30초 정리", "visibility": "public",
            "youtube": {"title": "철근 검측 체크", "description": "현장 순서를 정리했어요.", "hashtags": "#철근 #검측"},
        })
        data = response.json()
        self.assertTrue(data["ok"], data)
        self.cut.refresh_from_db()
        self.assertEqual(self.cut.post_type, "video")
        self.assertTrue(self.cut.is_published)
        self.assertEqual(self.cut.title, "철근 검측 30초 정리")
        self.assertTrue(self.cut.video_file.name.startswith("post_videos/shorts_"))
        self.assertTrue(self.cut.thumbnail.name.startswith("post_thumbnails/shorts_"))
        self.assertTrue((Path(TEMP_MEDIA) / self.cut.video_file.name).exists())
        self.assertIn("영상 내용", self.cut.content)
        self.assertIn("현장 순서를 정리했어요.", self.cut.content)
        self.assertNotIn(shorts_maker.CUT_SCRIPT_MARK, self.cut.content)
        self.assertEqual(self.cut.tags, "철근,검측")
        made = shorts_maker.made(self.cut)
        self.assertEqual(made["published_post_id"], self.cut.pk)
        self.assertIn("전체 글: https://www.abchickend.com/post/", made["youtube"]["text"])
        page = self.client.get(self.cut.get_absolute_url())
        self.assertContains(page, self.cut.video_file.url)
        # 플레이어 모양(세로 쇼츠가 화면 밖으로 넘치지 않게)은 영상 글에만 붙는다
        self.assertContains(page, "core/css/video_post.css")
        # 같은 영상으로 다시 누르면 파일을 또 만들지 않는다
        first = self.cut.video_file.name
        self._json("shorts_editor_publish", {"title": "철근 검측 30초 정리", "visibility": "private"})
        self.cut.refresh_from_db()
        self.assertEqual(self.cut.video_file.name, first)
        self.assertFalse(self.cut.is_published)

    def test_publish_article_makes_separate_video_post_once(self):
        article = Post.objects.create(category="construction_work", title="철근 검측 체크포인트", is_published=True,
                                      content="<p>본문</p>" * 5, shorts_status="done", shorts_video="shorts/s.mp4",
                                      shorts_cover="shorts_covers/s.jpg")
        data = self._json("shorts_editor_publish", {"title": "철근 검측 쇼츠", "visibility": "public"}, pk=article.pk).json()
        self.assertTrue(data["ok"], data)
        video = Post.objects.get(pk=data["post_id"])
        self.assertNotEqual(video.pk, article.pk)
        self.assertEqual(video.post_type, "video")
        self.assertEqual(video.category, article.category)
        self.assertIn(article.get_absolute_url(), video.content)
        self.assertNotContains(self.client.get(article.get_absolute_url()), "core/css/video_post.css")
        article.refresh_from_db()
        self.assertEqual(article.post_type, "article")
        self.assertEqual(article.title, "철근 검측 체크포인트")
        # 다시 만든 영상을 또 올리면 같은 영상 글을 고치고, 예전 링크 파일은 지운다
        old_file = Path(TEMP_MEDIA) / video.video_file.name
        _file("shorts/u.mp4", b"new")
        info = shorts_maker.made(article)
        (Path(TEMP_MEDIA) / "shorts" / "u.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        Post.objects.filter(pk=article.pk).update(shorts_video="shorts/u.mp4")
        data = self._json("shorts_editor_publish", {"title": "철근 검측 쇼츠 2", "visibility": "public"}, pk=article.pk).json()
        self.assertEqual(data["post_id"], video.pk)
        video.refresh_from_db()
        self.assertEqual(video.title, "철근 검측 쇼츠 2")
        self.assertEqual((Path(TEMP_MEDIA) / video.video_file.name).read_bytes(), b"new")
        self.assertFalse(old_file.exists())
        self.assertEqual(Post.objects.filter(post_type="video").count(), 1)

    def test_article_short_stays_off_the_site_until_published(self):
        article = Post.objects.create(category="construction_work", title="철근 검측 체크포인트", is_published=True,
                                      content="<p>본문</p>" * 5, shorts_status="done", shorts_video="shorts/s.mp4",
                                      shorts_cover="shorts_covers/s.jpg")
        visitor = self.client_class()
        # 쇼츠를 만들기만 한 글은 영상 목록에 먼저 나가지 않고, 글 목록에 그대로 남는다
        self.assertEqual(visitor.get(reverse("video_library_api"), {"id": article.pk}).json()["items"], [])
        self.assertContains(visitor.get(reverse("content_list")), "철근 검측 체크포인트")
        data = self._json("shorts_editor_publish", {"title": "철근 검측 쇼츠", "visibility": "public"}, pk=article.pk).json()
        self.assertTrue(data["ok"], data)
        # 올린 영상 글은 세로 쇼츠로 뜬다(작은 가로 상자가 아니라)
        items = visitor.get(reverse("video_library_api"), {"id": data["post_id"]}).json()["items"]
        self.assertEqual([(item["kind"], item["video_kind"]) for item in items], [("shorts", "SHORTS")])
        self.assertEqual(visitor.get(reverse("video_library_api"), {"id": article.pk}).json()["items"], [])
        self.assertContains(visitor.get(reverse("content_list")), "철근 검측 체크포인트")
        home = visitor.get(reverse("home")).content.decode()
        card = home[home.index(f'data-cbl-video-id="{data["post_id"]}"'):]
        self.assertIn("SHORTS", card[:card.index("</a>")])

    def test_staff_can_fix_or_delete_published_short(self):
        article = Post.objects.create(category="construction_work", title="철근 검측 체크포인트", is_published=True,
                                      content="<p>본문</p>" * 5, shorts_status="done", shorts_video="shorts/s.mp4",
                                      shorts_cover="shorts_covers/s.jpg")
        data = self._json("shorts_editor_publish", {"title": "철근 검측 쇼츠", "visibility": "public"}, pk=article.pk).json()
        video = Post.objects.get(pk=data["post_id"])
        editor_url = reverse("mini_capcut_editor", args=[article.pk])
        self.assertEqual(shorts_maker.shorts_source(video), article)
        self.assertEqual(shorts_maker.shorts_source(self.cut), self.cut)
        self.assertIsNone(shorts_maker.shorts_source(Post(post_type="video", video_file="post_videos/clip.mp4")))
        # 관리자: 영상 창 데이터에 편집기·삭제 주소, 영상 글 화면에 버튼
        item = self.client.get(reverse("video_library_api"), {"id": video.pk}).json()["items"][0]
        self.assertEqual(item["editor_url"], editor_url)
        self.assertTrue(item["delete_url"])
        page = self.client.get(video.get_absolute_url())
        self.assertContains(page, editor_url)
        self.assertContains(page, "cbl-video-post-delete")
        self.assertContains(self.client.get(reverse("home")), 'id="cblVideoViewerActions"')
        # 방문자: 아무 버튼도 없다
        visitor = self.client_class()
        item = visitor.get(reverse("video_library_api"), {"id": video.pk}).json()["items"][0]
        self.assertNotIn("editor_url", item)
        self.assertNotContains(visitor.get(video.get_absolute_url()), "cbl-video-post-delete")
        self.assertNotContains(visitor.get(reverse("home")), 'id="cblVideoViewerActions"')
        # 지우면 영상 글과 올리며 만든 파일만 없어지고, 원래 글의 쇼츠는 남아 다시 올릴 수 있다
        files = [Path(TEMP_MEDIA) / video.video_file.name, Path(TEMP_MEDIA) / video.thumbnail.name]
        self.assertTrue(all(path.exists() for path in files))
        self.assertEqual(visitor.post(reverse("video_library_delete_api", args=[video.pk])).status_code, 302)
        self.assertTrue(self.client.post(reverse("video_library_delete_api", args=[video.pk])).json()["ok"])
        self.assertFalse(Post.objects.filter(pk=video.pk).exists())
        self.assertFalse(any(path.exists() for path in files))
        self.assertTrue((Path(TEMP_MEDIA) / "shorts" / "s.mp4").exists())
        self.assertEqual(self.client.get(editor_url).status_code, 200)
        again = self._json("shorts_editor_publish", {"title": "철근 검측 쇼츠", "visibility": "public"}, pk=article.pk).json()
        self.assertTrue(again["ok"], again)
        self.assertNotEqual(again["post_id"], video.pk)

    def test_shorts_look_like_youtube_shorts(self):
        article = Post.objects.create(category="construction_work", title="철근 검측 체크포인트", is_published=True,
                                      content="<p>본문 첫 줄입니다.</p>" * 5, shorts_status="done", shorts_video="shorts/s.mp4",
                                      shorts_cover="shorts_covers/s.jpg")
        data = self._json("shorts_editor_publish", {
            "title": "철근 검측 쇼츠", "visibility": "public",
            "youtube": {"description": "현장 순서를 정리했어요.", "hashtags": "#철근"},
        }, pk=article.pk).json()
        short = Post.objects.get(pk=data["post_id"])
        _file("post_videos/wide.mp4")
        wide = Post.objects.create(category="program", title="가로 영상", post_type="video", is_published=True,
                                   content="<p>가로 영상 설명</p>", video_file="post_videos/wide.mp4")
        self.assertTrue(shorts_maker.is_shorts_post(short))
        self.assertFalse(shorts_maker.is_shorts_post(wide))
        self.assertFalse(shorts_maker.is_shorts_post(article))
        visitor = self.client_class()
        # 홈: 쇼츠는 세로 카드 줄(누르면 전체 화면 플레이어), 가로 영상은 원래 카드
        home = visitor.get(reverse("home")).content.decode()
        shelf = home[home.index('class="cbl-shorts-shelf"'):]
        shelf = shelf[:shelf.index("</div>")]
        self.assertIn(f'data-cbl-shorts-open="{short.pk}"', shelf)
        self.assertIn(f'data-cbl-shorts-src="{short.video_file.url}"', shelf)
        self.assertNotIn(f'data-cbl-video-id="{wide.pk}"', shelf)
        self.assertIn(f'data-cbl-video-id="{wide.pk}"', home)
        self.assertIn("core/js/shorts_player.js", home)
        # 쇼츠 영상 글 화면: 영상이 먼저, 제목 하나, 설명은 '더보기'에 한 번만
        page = visitor.get(short.get_absolute_url()).content.decode()
        self.assertIn('class="cbl-shorts-watch"', page)
        self.assertEqual(page.count("<h1"), 1)
        self.assertEqual(page.count("<h2>영상 내용</h2>"), 1)
        self.assertNotIn("영상 해설·정보", page)
        self.assertIn(article.get_absolute_url(), page)
        self.assertIn(f'data-cbl-shorts-open="{short.pk}"', page)
        wide_page = visitor.get(wide.get_absolute_url()).content.decode()
        self.assertNotIn('class="cbl-shorts-watch"', wide_page)
        self.assertIn("cbl-video-post-player", wide_page)
        # 플레이어 목록: 쇼츠는 원래 글 주소를 같이 준다
        items = {item["id"]: item for item in visitor.get(reverse("video_library_api")).json()["items"]}
        self.assertEqual(items[short.pk]["article_url"], article.get_absolute_url())
        self.assertEqual(items[wide.pk]["article_url"], "")
        self.assertEqual([i["id"] for i in visitor.get(reverse("video_library_api"), {"kind": "shorts"}).json()["items"]], [short.pk])

    def test_publish_needs_video_and_title(self):
        empty = Post.objects.create(category="bim", title="빈 글", content="<p>x</p>")
        self.assertEqual(self._json("shorts_editor_publish", {"title": "t", "visibility": "public"}, pk=empty.pk).status_code, 400)
        self.assertEqual(self._json("shorts_editor_publish", {"title": " ", "visibility": "public"}).status_code, 400)

    def test_upload_picture(self):
        buffer = io.BytesIO()
        Image.new("RGB", (800, 600), (1, 2, 3)).save(buffer, "PNG")
        data = self.client.post(reverse("shorts_editor_upload"),
                                {"file": SimpleUploadedFile("현장.png", buffer.getvalue(), content_type="image/png")}).json()
        self.assertTrue(data["ok"])
        self.assertTrue(data["path"].startswith("shorts_uploads/"))
        self.assertIsNotNone(shorts_edit.safe_media_path(data["path"], TEMP_MEDIA))
        bad = self.client.post(reverse("shorts_editor_upload"), {"file": SimpleUploadedFile("a.gif", b"GIF89a")})
        self.assertEqual(bad.status_code, 400)

    def test_dashboard_links_editor(self):
        response = self.client.get("/dashboard/")
        self.assertContains(response, "AB치킨D컷 편집기에서 고치기·올리기")
        self.assertContains(response, reverse("mini_capcut_editor", args=[self.cut.pk]))
