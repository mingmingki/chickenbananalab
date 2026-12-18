"""쇼츠 엔진 v3(글자 줄인 화면, 끝 안내 카드) + AI 진행자(core/shorts_presenter.py) 테스트. 바깥 호출은 모두 가짜."""

import array
import json
import math
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings

from . import shorts_engine as E
from . import shorts_maker, shorts_presenter as P
from .models import Post

TEMP_MEDIA = tempfile.mkdtemp(prefix="abc-main-shorts-v3-")
SECRET = "sk-test-not-a-real-key-123"
ORIGINAL_MAKE = E.make_video


def tearDownModule():
    shutil.rmtree(TEMP_MEDIA, ignore_errors=True)


class FakeResponse:
    def __init__(self, status=200, data=None, body=b""):
        self.status_code = status
        self._data = data
        self._body = body

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data

    def iter_content(self, chunk_size=1):
        for start in range(0, len(self._body), chunk_size):
            yield self._body[start:start + chunk_size]


class FakeSession:
    """HeyGen 대신: 부른 주소·머리글·본문을 기억하고 정해 둔 응답을 돌려준다."""

    def __init__(self, statuses=("processing", "completed"), create_status=200):
        self.calls = []
        self.statuses = list(statuses)
        self.create_status = create_status

    def post(self, url, headers=None, files=None, json=None, timeout=None):
        self.calls.append(("POST", url, dict(headers or {}), json, bool(files)))
        if url.endswith("/v3/assets"):
            return FakeResponse(200, {"data": {"asset_id": "asset-1", "url": "https://files.example/asset-1.wav"}})
        if url.endswith("/v3/videos"):
            if self.create_status >= 300:
                return FakeResponse(self.create_status, {"error": {"message": "avatar not found"}})
            return FakeResponse(200, {"data": {"video_id": "vid-9"}})
        raise AssertionError(url)

    def get(self, url, headers=None, timeout=None, stream=False):
        self.calls.append(("GET", url, dict(headers or {}), None, False))
        if url.endswith("/v3/videos/vid-9"):
            status = self.statuses.pop(0) if self.statuses else "completed"
            data = {"data": {"status": status}}
            if status == "completed":
                data["data"]["video_url"] = "https://files.example/vid-9.mp4"
            if status == "failed":
                data["data"]["failure_message"] = "lip sync failed"
            return FakeResponse(200, data)
        if url == "https://files.example/vid-9.mp4":
            return FakeResponse(200, body=b"\x00" * 20000)
        raise AssertionError(url)


class PresenterUnitTests(SimpleTestCase):
    def test_off_unless_all_settings_are_there(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(P.from_env()[0], None)
        with mock.patch.dict(os.environ, {"SHORTS_PRESENTER": "heygen"}, clear=True):
            provider, reason = P.from_env()
            self.assertIsNone(provider)
            self.assertIn("HEYGEN_API_KEY", reason)
        with mock.patch.dict(os.environ, {"SHORTS_PRESENTER": "heygen", "HEYGEN_API_KEY": SECRET}, clear=True):
            provider, reason = P.from_env()
            self.assertIsNone(provider)
            self.assertIn("SHORTS_PRESENTER_ID", reason)
            self.assertNotIn(SECRET, reason)
        env = {"SHORTS_PRESENTER": "heygen", "HEYGEN_API_KEY": SECRET, "SHORTS_PRESENTER_ID": "avatar-7",
               "SHORTS_PRESENTER_RATE": "0.0167"}
        with mock.patch.dict(os.environ, env, clear=True):
            provider, reason = P.from_env()
        self.assertEqual(reason, "")
        self.assertEqual(provider.avatar, "avatar-7")
        self.assertAlmostEqual(provider.rate, 0.0167)
        self.assertNotIn(SECRET, repr(provider))

    def test_heygen_upload_create_wait_download(self):
        work = Path(tempfile.mkdtemp(prefix="abc-presenter-"))
        self.addCleanup(shutil.rmtree, work, True)
        audio = work / "voice.wav"
        audio.write_bytes(b"RIFF....WAVE")
        session = FakeSession()
        provider = P.HeyGenPresenter(SECRET, "avatar-7", session=session)
        out = provider.make(str(audio), str(work / "p.mp4"), sleep=lambda s: None)
        self.assertEqual(Path(out).stat().st_size, 20000)
        urls = [(method, url) for method, url, *_ in session.calls]
        self.assertEqual(urls, [
            ("POST", "https://api.heygen.com/v3/assets"),
            ("POST", "https://api.heygen.com/v3/videos"),
            ("GET", "https://api.heygen.com/v3/videos/vid-9"),
            ("GET", "https://api.heygen.com/v3/videos/vid-9"),
            ("GET", "https://files.example/vid-9.mp4"),
        ])
        body = session.calls[1][3]
        self.assertEqual(body["type"], "avatar")
        self.assertEqual(body["avatar_id"], "avatar-7")
        self.assertEqual(body["audio_asset_id"], "asset-1")
        self.assertEqual(body["aspect_ratio"], "9:16")
        self.assertEqual(body["background"], {"type": "color", "value": "#00FF00"})
        self.assertNotIn("script", body)
        for method, url, headers, *_ in session.calls[:4]:
            self.assertEqual(headers.get("x-api-key"), SECRET)
        self.assertNotIn("x-api-key", session.calls[4][2])  # 받은 파일 주소에는 키를 보내지 않는다

    def test_heygen_errors_name_the_step_without_the_key(self):
        work = Path(tempfile.mkdtemp(prefix="abc-presenter-"))
        self.addCleanup(shutil.rmtree, work, True)
        audio = work / "voice.wav"
        audio.write_bytes(b"RIFF")
        provider = P.HeyGenPresenter(SECRET, "avatar-7", session=FakeSession(create_status=404))
        with self.assertRaises(P.PresenterError) as caught:
            provider.make(str(audio), str(work / "p.mp4"), sleep=lambda s: None)
        self.assertIn("avatar not found", str(caught.exception))
        self.assertNotIn(SECRET, str(caught.exception))
        provider = P.HeyGenPresenter(SECRET, "avatar-7", session=FakeSession(statuses=("failed",)))
        with self.assertRaises(P.PresenterError) as caught:
            provider.make(str(audio), str(work / "p.mp4"), sleep=lambda s: None)
        self.assertIn("lip sync failed", str(caught.exception))

    def test_captions_are_one_short_line(self):
        chunks = E.short_lines(["설계가 구체화되면 지반조사와 터널 조건을 대조하세요", "짧은 말"])
        self.assertGreater(len(chunks), 2)
        self.assertTrue(all(len(chunk) <= 17 for chunk in chunks))
        self.assertEqual("".join(chunks).replace(" ", ""), "설계가구체화되면지반조사와터널조건을대조하세요짧은말")
        self.assertTrue(all(len(chunk) <= E.CAPTION_CHARS + 5 for chunk in E.caption_chunks(
            "신규 사업은 예비타당성조사 등을 거쳐야 설계와 공사에 들어가요. 계획만으로 일정을 추정하면 안 돼요.")))


def _tone_pcm(seconds):
    samples = array.array("h", (int(4000 * math.sin(i / 9.0)) for i in range(int(E.TTS_RATE * seconds))))
    return samples.tobytes()


class GreenClip:
    """HeyGen 대신 ffmpeg로 만든 초록 바탕 영상(가운데 흰 상자 = 사람 자리)."""

    name = "fake"
    avatar = "avatar-test"
    rate = 0.05

    def __init__(self, fail=False):
        self.calls = 0
        self.fail = fail

    def make(self, audio_path, out_path, sleep=None):
        self.calls += 1
        if self.fail:
            raise P.PresenterError("HeyGen 요청 실패 HTTP 401")
        subprocess.run([E.ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x00FF00:s=360x640:d=12:r=25",
                        "-vf", "drawbox=x=110:y=260:w=140:h=380:color=white:t=fill", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", out_path], check=True)
        return out_path


@override_settings(MEDIA_ROOT=TEMP_MEDIA, BASE_DIR=Path(TEMP_MEDIA))
@unittest.skipUnless(E.ffmpeg_bin() and E.has_korean_font(), "ffmpeg와 한글 글꼴이 있는 곳에서만")
class ShortsV3RenderTests(TestCase):
    def _post(self):
        return Post.objects.create(category="bim", title="Revit 패밀리 정리", is_published=False, content=(
            "<h2>AB치킨D컷 쇼츠 대본</h2><ol><li>패밀리 이름부터 정리해요.</li><li>매개변수는 공유로 묶어요.</li></ol>"))

    def _make(self, post, presenter):
        """GPT 대본은 없이(대본 줄 그대로), 목소리는 가짜 소리로, 진행자는 주어진 것으로 make_for_post를 돌린다."""
        class On:
            def is_configured(self):
                return True

        def run(source, brand, media_root, **kwargs):
            kwargs.update(gpt=On(), presenter=presenter)
            return ORIGINAL_MAKE(source, brand, media_root, **kwargs)

        with mock.patch("core.shorts_engine.scene_voice", side_effect=lambda gpt, text, voice, cache_dir=None: _tone_pcm(1.4)), \
                mock.patch("core.shorts_engine.make_video", side_effect=run):
            return shorts_maker.make_for_post(post)

    def test_v3_video_with_presenter_and_cache(self):
        post = self._post()
        clip = GreenClip()
        result = self._make(post, clip)
        self.assertEqual(result["engine"], 3)
        self.assertTrue(result["presenter"]["used"])
        self.assertEqual(result["presenter"]["cost_usd"], round(result["presenter"]["seconds"] * 0.05, 2))
        self.assertGreater((Path(TEMP_MEDIA) / result["video"]).stat().st_size, 10000)
        self.assertIn("end_card", result["plan"])
        self.assertAlmostEqual(result["duration"], result["plan"]["end_card"] + E.END_CARD_SECONDS, places=2)
        info = json.loads((Path(TEMP_MEDIA) / (result["video"][:-4] + ".json")).read_text(encoding="utf-8"))
        self.assertTrue(info["presenter"]["used"])
        self.assertEqual(info["look"], "v3")
        # 같은 목소리로 다시 만들면 진행자 영상을 다시 사지 않는다
        again = self._make(post, clip)
        self.assertEqual(clip.calls, 1)
        self.assertTrue(again["presenter"]["cached"])
        self.assertEqual(again["presenter"]["cost_usd"], 0.0)

    def test_presenter_failure_still_makes_the_video(self):
        result = self._make(self._post(), GreenClip(fail=True))
        self.assertFalse(result["presenter"]["used"])
        self.assertIn("401", result["presenter"]["reason"])
        self.assertGreater((Path(TEMP_MEDIA) / result["video"]).stat().st_size, 10000)

    def test_without_voice_no_presenter_call(self):
        clip = GreenClip()
        with mock.patch("core.gpt_ai.is_configured", return_value=False):
            result = shorts_maker.make_for_post(self._post())
        self.assertFalse(result["presenter"]["used"])
        self.assertEqual(clip.calls, 0)

