"""AB치킨D컷 편집기 — AI 쇼츠 화면(abchickend.com): 띄우기, 고친 대본 저장·다시 만들기, 영상으로 올리기.

영상(쇼츠·가로 영상)은 글과 따로 관리한다(Video, /shorts/, /videos/, /dashboard/videos/)."""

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
from .models import Post, Video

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
        self.assertContains(response, "영상으로 올리기")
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

    def _article(self, title="철근 검측 체크포인트", video="shorts/s.mp4"):
        return Post.objects.create(category="construction_work", title=title, is_published=True,
                                   content="<p>본문 첫 줄입니다.</p>" * 5, shorts_status="done", shorts_video=video,
                                   shorts_cover="shorts_covers/s.jpg", tags="철근,검측")

    def test_publish_cut_draft_makes_a_video_not_a_post(self):
        response = self._json("shorts_editor_publish", {
            "title": "철근 검측 30초 정리", "visibility": "public",
            "youtube": {"title": "철근 검측 체크", "description": "현장 순서를 정리했어요.", "hashtags": "#철근 #검측"},
        })
        data = response.json()
        self.assertTrue(data["ok"], data)
        video = Video.objects.get(pk=data["video_id"])
        self.assertEqual((video.kind, video.status, video.title), ("shorts", "public", "철근 검측 30초 정리"))
        self.assertEqual(video.source_post, self.cut)
        self.assertEqual(video.description, "현장 순서를 정리했어요.")
        self.assertEqual(video.hashtags, "철근,검측")
        self.assertEqual(video.duration, 21.0)
        self.assertTrue(video.video_file.name.startswith("videos/shorts_"))
        self.assertTrue(video.thumbnail.name.startswith("video_thumbnails/shorts_"))
        self.assertTrue((Path(TEMP_MEDIA) / video.video_file.name).exists())
        self.assertIsNotNone(video.published_at)
        self.assertEqual(data["url"], f"/shorts/{video.pk}/")
        # 초안 글은 글로 남고(비공개), 영상 글로 바뀌지 않는다
        self.cut.refresh_from_db()
        self.assertEqual((self.cut.post_type, self.cut.is_published), ("article", False))
        self.assertEqual(Post.objects.filter(post_type="video").count(), 0)
        made = shorts_maker.made(self.cut)
        self.assertEqual(made["published_video_id"], video.pk)
        self.assertNotIn("published_post_id", made)
        page = self.client_class().get(video.get_absolute_url())
        self.assertContains(page, video.video_file.url)
        self.assertEqual(page.context["items"][0]["article_url"], "")  # 초안은 '원래 글'이 아니다
        # 같은 영상으로 다시 누르면 파일을 또 만들지 않는다
        first = video.video_file.name
        self._json("shorts_editor_publish", {"title": "철근 검측 30초 정리", "visibility": "private"})
        video.refresh_from_db()
        self.assertEqual(video.video_file.name, first)
        self.assertEqual(video.status, "private")
        self.assertEqual(Video.objects.count(), 1)

    def test_publish_article_makes_one_video_and_updates_it(self):
        article = self._article()
        data = self._json("shorts_editor_publish", {"title": "철근 검측 쇼츠", "visibility": "public"}, pk=article.pk).json()
        self.assertTrue(data["ok"], data)
        video = Video.objects.get(pk=data["video_id"])
        self.assertEqual(video.category, article.category)
        article.refresh_from_db()
        self.assertEqual((article.post_type, article.title), ("article", "철근 검측 체크포인트"))
        # 다시 만든 영상을 또 올리면 같은 영상을 고치고, 예전 링크 파일은 지운다
        old_file = Path(TEMP_MEDIA) / video.video_file.name
        _file("shorts/u.mp4", b"new")
        info = shorts_maker.made(article)
        (Path(TEMP_MEDIA) / "shorts" / "u.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        Post.objects.filter(pk=article.pk).update(shorts_video="shorts/u.mp4")
        data = self._json("shorts_editor_publish", {"title": "철근 검측 쇼츠 2", "visibility": "public"}, pk=article.pk).json()
        self.assertEqual(data["video_id"], video.pk)
        video.refresh_from_db()
        self.assertEqual(video.title, "철근 검측 쇼츠 2")
        self.assertEqual((Path(TEMP_MEDIA) / video.video_file.name).read_bytes(), b"new")
        self.assertFalse(old_file.exists())
        self.assertEqual(Video.objects.count(), 1)
        # 편집기는 올린 영상과 영상 관리를 알려 준다
        editor = self.client.get(reverse("mini_capcut_editor", args=[article.pk])).context["shorts_editor"]
        self.assertEqual(editor["publish"]["url"], video.get_absolute_url())
        self.assertIn(f"?edit={video.pk}", editor["publish"]["studio_url"])

    def test_videos_stay_out_of_post_lists(self):
        article = self._article()
        visitor = self.client_class()
        # 쇼츠를 만들기만 한 글은 영상 목록에 먼저 나가지 않고, 글 목록에 그대로 남는다
        self.assertEqual(visitor.get(reverse("video_library_api")).json()["items"], [])
        data = self._json("shorts_editor_publish", {"title": "철근 검측 쇼츠 영상", "visibility": "public"}, pk=article.pk).json()
        items = visitor.get(reverse("video_library_api"), {"kind": "shorts"}).json()["items"]
        self.assertEqual([(i["id"], i["kind"], i["video_kind"]) for i in items], [(data["video_id"], "shorts", "SHORTS")])
        self.assertEqual(items[0]["article_url"], article.get_absolute_url())
        self.assertEqual(items[0]["detail_url"], f"/shorts/{data['video_id']}/")
        latest = visitor.get(reverse("content_list")).content.decode()
        self.assertIn("철근 검측 체크포인트", latest)
        self.assertNotIn("철근 검측 쇼츠 영상", latest)
        self.assertRedirects(visitor.get(reverse("content_list"), {"type": "video"}), reverse("video_home"),
                             fetch_redirect_response=False)
        self.assertNotContains(self.client.get("/dashboard/"), "철근 검측 쇼츠 영상")
        home = visitor.get(reverse("home")).content.decode()
        shelf = home[home.index('class="cbl-shorts-shelf"'):]
        shelf = shelf[:shelf.index("</div>")]
        self.assertIn(f'data-cbl-shorts-open="{data["video_id"]}"', shelf)
        self.assertIn(f'href="/shorts/{data["video_id"]}/"', shelf)
        self.assertIn('href="/videos/" data-cbl-video-more', home)
        # 쇼츠는 검색에 내지 않는다: 사이트맵에 없고 화면은 noindex
        self.assertNotIn(f'/shorts/{data["video_id"]}/', visitor.get("/sitemap.xml").content.decode())

    def test_shorts_and_video_pages(self):
        article = self._article()
        data = self._json("shorts_editor_publish", {
            "title": "철근 검측 쇼츠", "visibility": "public",
            "youtube": {"description": "현장 순서를 정리했어요.\n둘째 줄", "hashtags": "#철근"},
        }, pk=article.pk).json()
        short = Video.objects.get(pk=data["video_id"])
        _file("videos/wide.mp4")
        wide = Video.objects.create(kind="long", status="public", title="가로 영상", description="가로 영상 설명",
                                    category="program", video_file="videos/wide.mp4", duration=125)
        hidden = Video.objects.create(kind="shorts", status="private", title="숨긴 쇼츠", video_file="videos/hidden.mp4")
        visitor = self.client_class()
        # 쇼츠 화면: 플레이어만(사이트 글·광고 없음), 검색용 정보는 있다
        page = visitor.get(f"/shorts/{short.pk}/")
        html = page.content.decode()
        self.assertEqual(page.status_code, 200)
        self.assertIn("<title>철근 검측 쇼츠 | ABCHICKEND 쇼츠</title>", html)
        self.assertIn('"@type": "VideoObject"', html)
        self.assertIn('property="og:video"', html)
        self.assertIn('id="cbl-shorts-items"', html)
        self.assertIn("core/js/shorts_player.js", html)
        self.assertNotIn("adsbygoogle.js", html)
        self.assertNotIn("site-header", html)
        self.assertIn('<meta name="robots" content="noindex, follow">', html)
        self.assertIn('<meta name="robots" content="noindex, follow">', visitor.get("/shorts/").content.decode())
        self.assertIn('<meta name="robots" content="noindex, follow">', visitor.get("/videos/").content.decode())
        self.assertIn(f"/videos/{wide.pk}/", visitor.get("/sitemap.xml").content.decode())
        self.assertNotIn(f"/shorts/{short.pk}/", visitor.get("/sitemap.xml").content.decode())
        self.assertEqual([item["id"] for item in page.context["items"]], [short.pk])
        self.assertEqual(visitor.get("/shorts/").context["items"][0]["id"], short.pk)
        self.assertEqual(visitor.get(f"/shorts/{hidden.pk}/").status_code, 404)
        staff_page = self.client.get(f"/shorts/{hidden.pk}/")
        self.assertContains(staff_page, '<meta name="robots" content="noindex, nofollow">')
        self.assertRedirects(visitor.get(f"/shorts/{wide.pk}/"), f"/videos/{wide.pk}/", fetch_redirect_response=False)
        # 가로 영상 화면: 영상 → 제목 하나 → 접힌 설명. 광고 없음. 방문자가 보면 조회수가 오른다
        html = visitor.get(f"/videos/{wide.pk}/").content.decode()
        self.assertEqual(html.count("<h1"), 1)
        self.assertIn('<video src="/media/videos/wide.mp4"', html)
        self.assertIn("2:05", html)
        self.assertNotIn("adsbygoogle.js", html)
        wide.refresh_from_db()
        self.assertEqual(wide.views, 1)
        # 쇼츠는 화면에서 2초 넘게 본 것만 센다
        self.assertTrue(visitor.post(reverse("video_view_beacon", args=[short.pk])).json()["ok"])
        visitor.post(reverse("video_view_beacon", args=[hidden.pk]))
        short.refresh_from_db()
        hidden.refresh_from_db()
        self.assertEqual((short.views, hidden.views), (1, 0))
        # 영상 모음
        html = visitor.get("/videos/").content.decode()
        self.assertIn(f'data-cbl-shorts-open="{short.pk}"', html)
        self.assertIn(f'href="/videos/{wide.pk}/"', html)
        self.assertNotIn("숨긴 쇼츠", html)

    def test_staff_manage_share_and_delete(self):
        article = self._article()
        data = self._json("shorts_editor_publish", {"title": "철근 검측 쇼츠", "visibility": "public",
                                                    "youtube": {"description": "현장 순서", "hashtags": "#철근 #검측"}},
                          pk=article.pk).json()
        video = Video.objects.get(pk=data["video_id"])
        editor_url = reverse("mini_capcut_editor", args=[article.pk])
        visitor = self.client_class()
        # 관리자에게만 편집기·삭제·올릴 글
        item = self.client.get(reverse("video_library_api"), {"id": video.pk}).json()["items"][0]
        self.assertEqual(item["editor_url"], editor_url)
        self.assertTrue(item["delete_url"] and item["share_url"] and item["download_url"])
        captions = item["captions"]
        self.assertEqual(captions["youtube"]["title"], "철근 검측 쇼츠 #Shorts")
        self.assertIn("#Shorts #철근 #검측", captions["youtube"]["text"])
        self.assertIn(f"https://www.abchickend.com{article.get_absolute_url()}", captions["youtube"]["text"])
        self.assertIn("#철근 #검측", captions["tiktok"]["text"])
        self.assertIn("네이버 클립", captions["naver_clip"]["label"])
        public_item = visitor.get(reverse("video_library_api"), {"id": video.pk}).json()["items"][0]
        self.assertNotIn("editor_url", public_item)
        self.assertNotIn("captions", public_item)
        # 영상 관리 화면
        studio = self.client.get(reverse("video_studio"))
        self.assertContains(studio, "철근 검측 쇼츠")
        self.assertContains(studio, "쇼츠 만들기")
        self.assertContains(studio, editor_url)
        self.assertEqual(visitor.get(reverse("video_studio")).status_code, 302)
        # 고치기·공개 상태·올린 주소
        save = reverse("video_save_api", args=[video.pk])
        self.assertEqual(visitor.post(save, "{}", content_type="application/json").status_code, 302)
        saved = self.client.post(save, json.dumps({"title": "철근 검측 순서", "status": "private", "hashtags": "#철근 피복"}),
                                 content_type="application/json").json()
        self.assertTrue(saved["ok"], saved)
        video.refresh_from_db()
        self.assertEqual((video.title, video.status, video.hashtags), ("철근 검측 순서", "private", "철근,피복"))
        self.assertEqual(visitor.get(reverse("video_library_api"), {"id": video.pk}).json()["items"], [])
        share = reverse("video_share_api", args=[video.pk])
        bad = self.client.post(share, json.dumps({"platform": "youtube", "url": "youtube.com/x"}), content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        ok = self.client.post(share, json.dumps({"platform": "youtube", "url": "https://youtube.com/shorts/abc"}),
                              content_type="application/json").json()
        self.assertEqual(ok["shares"]["youtube"]["url"], "https://youtube.com/shorts/abc")
        download = self.client.get(reverse("video_download", args=[video.pk]))
        self.assertEqual(download.status_code, 200)
        self.assertIn("attachment", download["Content-Disposition"])
        self.assertEqual(visitor.get(reverse("video_download", args=[video.pk])).status_code, 302)
        # 지우면 영상과 올리며 만든 파일만 없어지고, 원래 글의 쇼츠는 남아 다시 올릴 수 있다
        files = [Path(TEMP_MEDIA) / video.video_file.name, Path(TEMP_MEDIA) / video.thumbnail.name]
        self.assertTrue(all(path.exists() for path in files))
        self.assertEqual(visitor.post(reverse("video_library_delete_api", args=[video.pk])).status_code, 302)
        self.assertTrue(self.client.post(reverse("video_library_delete_api", args=[video.pk])).json()["ok"])
        self.assertFalse(Video.objects.filter(pk=video.pk).exists())
        self.assertFalse(any(path.exists() for path in files))
        self.assertTrue((Path(TEMP_MEDIA) / "shorts" / "s.mp4").exists())
        again = self._json("shorts_editor_publish", {"title": "철근 검측 쇼츠", "visibility": "public"}, pk=article.pk).json()
        self.assertTrue(again["ok"], again)
        self.assertNotEqual(again["video_id"], video.pk)

    def test_studio_starts_making_a_short(self):
        article = Post.objects.create(category="bim", title="레빗 패밀리 정리", is_published=True, content="<p>본문</p>")
        with mock.patch("core.shorts_runs.queue", return_value=True) as queue:
            data = self.client.post(reverse("video_studio_make"), json.dumps({"post_id": article.pk}),
                                    content_type="application/json").json()
        self.assertTrue(data["ok"], data)
        queue.assert_called_once()
        self.assertEqual(data["editor_url"], reverse("mini_capcut_editor", args=[article.pk]))
        Post.objects.filter(pk=article.pk).update(shorts_status="processing")
        status = self.client.get(reverse("video_studio_status"), {"ids": str(article.pk)}).json()
        self.assertEqual(status["items"], [{"id": article.pk, "status": "processing", "error": ""}])
        self.assertContains(self.client.get(reverse("video_studio")), "만드는 중")

    def test_studio_tells_whether_the_ai_presenter_is_on(self):
        with mock.patch.dict(os.environ, {"SHORTS_PRESENTER": "", "HEYGEN_API_KEY": "", "SHORTS_PRESENTER_ID": ""}):
            page = self.client.get(reverse("video_studio")).content.decode()
        self.assertIn("AI 진행자 <b>꺼짐</b>", page)
        env = {"SHORTS_PRESENTER": "heygen", "HEYGEN_API_KEY": "secret-test-key-123", "SHORTS_PRESENTER_ID": "avatar-1"}
        with mock.patch.dict(os.environ, env):
            page = self.client.get(reverse("video_studio")).content.decode()
        self.assertIn('<b class="is-on">켜짐</b>', page)
        self.assertNotIn("secret-test-key-123", page)

    def test_upload_window_makes_a_video(self):
        upload = SimpleUploadedFile("현장.mp4", b"not really a video", content_type="video/mp4")
        response = self.client.post(reverse("video_post_upload"), {
            "title": "현장 브리핑", "category": "bim", "content": "첫 줄\n둘째 줄", "tags": "BIM, Revit",
            "is_published": "on", "video_file": upload,
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        data = response.json()
        self.assertTrue(data["ok"], data)
        video = Video.objects.get(pk=data["video_id"])
        self.assertEqual((video.title, video.status, video.category, video.hashtags), ("현장 브리핑", "public", "bim", "BIM,Revit"))
        self.assertTrue(video.video_file.name.startswith("videos/"))
        self.assertEqual(Post.objects.filter(title="현장 브리핑").count(), 0)
        edit = self.client.get(reverse("video_post_edit_data_api", args=[video.pk])).json()
        self.assertEqual((edit["title"], edit["content"], edit["tags"], edit["is_published"]), ("현장 브리핑", "첫 줄\n둘째 줄", "BIM, Revit", True))
        response = self.client.post(reverse("video_post_update_api", args=[video.pk]), {
            "title": "현장 브리핑 2", "category": "bim", "content": "", "tags": "", "youtube_url": "",
        }, HTTP_REFERER="https://www.abchickend.com/dashboard/videos/")
        self.assertRedirects(response, reverse("video_studio") + f"?saved={video.pk}", fetch_redirect_response=False)
        video.refresh_from_db()
        self.assertEqual((video.title, video.status), ("현장 브리핑 2", "private"))
        missing = self.client.post(reverse("video_post_upload"), {"title": "빈 영상"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(missing.status_code, 400)

    def test_old_video_posts_move_to_videos(self):
        import glob
        import importlib

        from django.apps import apps

        article = self._article()
        _file(f"post_videos/shorts_{article.pk}_20261218_141411_aaaaaa.mp4")
        legacy = Post.objects.create(
            category="construction_work", title="예전 쇼츠 영상 글", post_type="video", is_published=True, views=12,
            content="<p>설명 첫 줄</p><h2>영상 내용</h2><ol><li>장면 하나</li></ol><p>전체 글: <a href='/post/1/'>x</a></p>",
            video_file=f"post_videos/shorts_{article.pk}_20261218_141411_aaaaaa.mp4", tags="철근",
        )
        long_post = Post.objects.create(category="bim", title="예전 가로 영상", post_type="video", is_published=True,
                                        content="<p>다이나모 설명</p>", video_file="post_videos/dynamo.mp4")
        name = sorted(glob.glob(str(Path(__file__).parent / "migrations" / "*_video.py")))[-1]
        migration = importlib.import_module("core.migrations." + Path(name).stem)
        migration.copy_video_posts(apps, None)
        short = Video.objects.get(legacy_post_id=legacy.pk)
        self.assertEqual((short.kind, short.status, short.views, short.source_post), ("shorts", "public", 12, article))
        self.assertEqual(short.description, "설명 첫 줄")
        self.assertEqual(short.duration, 21.0)
        wide = Video.objects.get(legacy_post_id=long_post.pk)
        self.assertEqual((wide.kind, wide.video_file.name), ("long", "post_videos/dynamo.mp4"))
        legacy.refresh_from_db()
        self.assertFalse(legacy.is_published)
        # 예전 글 주소는 영상으로 보낸다(검색·공유 링크가 끊기지 않게)
        visitor = self.client_class()
        self.assertRedirects(visitor.get(f"/post/{legacy.pk}/"), f"/shorts/{short.pk}/", status_code=301, fetch_redirect_response=False)
        if legacy.slug:
            self.assertRedirects(visitor.get(legacy.get_absolute_url()), f"/shorts/{short.pk}/", status_code=301, fetch_redirect_response=False)
        self.assertRedirects(visitor.get(f"/post/{long_post.pk}/"), f"/videos/{wide.pk}/", status_code=301, fetch_redirect_response=False)
        migration.copy_video_posts(apps, None)  # 두 번 돌려도 하나씩
        self.assertEqual(Video.objects.count(), 2)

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
