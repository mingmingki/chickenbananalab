"""AI 진행자 — 쇼츠 아래쪽에 AI 사람이 나와 우리 목소리(내레이션)에 맞춰 입을 움직이며 설명한다.

shorts_engine.make_video가 목소리를 다 만든 뒤 부른다. 두 사이트에 같은 파일을 둔다.

켜는 법(서버 환경 변수. 키 값은 코드·기록·화면 어디에도 남기지 않는다):
    SHORTS_PRESENTER=heygen      진행자 쓰기(없으면 꺼짐)
    HEYGEN_API_KEY               HeyGen API 키
    SHORTS_PRESENTER_ID          HeyGen 아바타 ID(사진으로 만든 포토 아바타도 avatar_id)
    SHORTS_PRESENTER_RATE        초당 비용 추정(USD, 기본 0.05 — 요금표가 엔진마다 0.0167~0.10)
    SHORTS_PRESENTER_TIMEOUT     HeyGen이 다 만들 때까지 기다릴 최대 초(기본 900)
하나라도 없거나 HeyGen이 실패하면 진행자 없이 그대로 만들고, 이유를 info["presenter"]에 남긴다.

HeyGen API — developers.heygen.com 문서(2026-12 확인)대로:
    POST https://api.heygen.com/v3/assets        multipart file=목소리.wav            → asset_id
         (MP3·WAV, 32MB까지. 서버 파일 경로는 못 쓰니 올려서 asset_id로 넘긴다)
    POST https://api.heygen.com/v3/videos        {"type": "avatar", "avatar_id": …, "audio_asset_id": …,
                                                  "aspect_ratio": "9:16", "resolution": "720p",
                                                  "background": {"type": "color", "value": "#00FF00"}}  → video_id
         (audio_asset_id를 주면 script 없이 그 소리에 입을 맞춘다. 영상 길이 = 소리 길이)
    GET  https://api.heygen.com/v3/videos/{id}   status가 completed면 video_url을 받는다(failed면 실패)
    머리글 x-api-key.
초록 바탕 영상을 받아 ffmpeg chromakey로 바탕을 빼고 화면 아래쪽에 겹친다(shorts_engine.encode).
같은 목소리·같은 아바타로 다시 만들면 전에 받은 진행자 영상을 다시 쓴다(돈을 두 번 쓰지 않게).
"""

import hashlib
import logging
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

GREEN = "#00FF00"
DEFAULT_RATE = 0.05
DEFAULT_TIMEOUT = 900
POLL_SECONDS = 8


class PresenterError(RuntimeError):
    pass


@dataclass
class PresenterClip:
    path: str
    provider: str
    avatar: str
    seconds: float
    cost_usd: float
    cached: bool = False


def _env(name, default=""):
    return os.environ.get(name, "").strip() or default


def _float_env(name, default):
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


def _pick(data, *names):
    """응답에서 값 찾기: 맨 위나 data 안. 버전마다 감싸는 모양이 조금씩 달라서."""
    if not isinstance(data, dict):
        return None
    for holder in (data, data.get("data") if isinstance(data.get("data"), dict) else {}):
        for name in names:
            value = holder.get(name)
            if value not in (None, ""):
                return value
    return None


def _error_text(response):
    try:
        data = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"
    message = _pick(data, "message", "error", "detail")
    if isinstance(message, dict):
        message = message.get("message") or message.get("code")
    return f"HTTP {response.status_code}: {str(message or '')[:200]}".strip(": ")


class HeyGenPresenter:
    """HeyGen 아바타가 우리 목소리 파일에 입을 맞춘 초록 바탕 세로 영상을 만든다."""

    name = "heygen"
    API = "https://api.heygen.com"

    def __init__(self, api_key, avatar_id, rate=DEFAULT_RATE, timeout=DEFAULT_TIMEOUT, poll=POLL_SECONDS, session=None):
        self._key = api_key  # 머리글에만 쓴다. 로그·오류 글에 넣지 않는다.
        self.avatar = avatar_id
        self.rate = rate
        self.timeout = timeout
        self.poll = poll
        self._session = session

    def __repr__(self):  # 키가 찍히지 않게
        return f"HeyGenPresenter(avatar={self.avatar!r})"

    def session(self):
        if self._session is None:
            import requests

            self._session = requests.Session()
        return self._session

    def _headers(self, json_body=False):
        headers = {"x-api-key": self._key, "accept": "application/json"}
        if json_body:
            headers["content-type"] = "application/json"
        return headers

    def upload_audio(self, audio_path):
        path = Path(audio_path)
        kind = "audio/wav" if path.suffix.lower() == ".wav" else "audio/mpeg"
        with open(path, "rb") as handle:
            response = self.session().post(f"{self.API}/v3/assets", headers=self._headers(),
                                           files={"file": (path.name, handle, kind)}, timeout=120)
        if response.status_code >= 300:
            raise PresenterError("목소리 올리기 실패 " + _error_text(response))
        asset = _pick(response.json(), "asset_id", "id")
        if not asset:
            raise PresenterError("목소리 올리기 응답에 asset_id가 없어요.")
        return str(asset)

    def create(self, asset_id):
        body = {
            "type": "avatar",
            "avatar_id": self.avatar,
            "audio_asset_id": asset_id,
            "aspect_ratio": "9:16",
            "resolution": "720p",
            "background": {"type": "color", "value": GREEN},
        }
        response = self.session().post(f"{self.API}/v3/videos", headers=self._headers(True), json=body, timeout=60)
        if response.status_code >= 300:
            raise PresenterError("진행자 영상 요청 실패 " + _error_text(response))
        video_id = _pick(response.json(), "video_id", "id")
        if not video_id:
            raise PresenterError("진행자 영상 요청 응답에 video_id가 없어요.")
        return str(video_id)

    def wait(self, video_id, sleep=time.sleep):
        deadline = time.monotonic() + self.timeout
        while True:
            response = self.session().get(f"{self.API}/v3/videos/{video_id}", headers=self._headers(), timeout=30)
            if response.status_code >= 300:
                raise PresenterError("진행자 영상 상태 확인 실패 " + _error_text(response))
            data = response.json()
            status = str(_pick(data, "status") or "").lower()
            if status in ("completed", "complete", "succeeded", "success", "done"):
                url = _pick(data, "video_url", "url")
                if not url:
                    raise PresenterError("다 만든 진행자 영상 주소가 없어요.")
                return str(url)
            if status in ("failed", "error", "cancelled", "canceled"):
                reason = _pick(data, "failure_message", "error", "message") or status
                if isinstance(reason, dict):
                    reason = reason.get("message") or reason.get("code") or status
                raise PresenterError(f"HeyGen이 진행자 영상을 못 만들었어요: {str(reason)[:200]}")
            if time.monotonic() >= deadline:
                raise PresenterError(f"진행자 영상이 {self.timeout}초 안에 끝나지 않았어요.")
            sleep(self.poll)

    def download(self, url, out_path):
        # 받은 주소(미리 서명된 파일 주소)에는 키를 보내지 않는다.
        response = self.session().get(url, stream=True, timeout=180)
        if response.status_code >= 300:
            raise PresenterError(f"진행자 영상 받기 실패 HTTP {response.status_code}")
        temp = Path(str(out_path) + ".part")
        with open(temp, "wb") as handle:
            for chunk in response.iter_content(chunk_size=1 << 16):
                if chunk:
                    handle.write(chunk)
        if temp.stat().st_size < 10000:
            temp.unlink()
            raise PresenterError("받은 진행자 영상이 너무 작아요.")
        temp.replace(out_path)
        return str(out_path)

    def make(self, audio_path, out_path, sleep=time.sleep):
        asset = self.upload_audio(audio_path)
        video_id = self.create(asset)
        logger.info("쇼츠 진행자 요청 heygen video=%s", video_id)
        return self.download(self.wait(video_id, sleep=sleep), out_path)


def from_env():
    """(진행자, 이유). 꺼져 있거나 설정이 모자라면 (None, 이유)."""
    kind = _env("SHORTS_PRESENTER").lower()
    if not kind or kind in ("0", "off", "none", "false"):
        return None, "진행자 꺼짐(SHORTS_PRESENTER 없음)"
    if kind != "heygen":
        return None, f"모르는 진행자 서비스({kind[:20]})"
    key = _env("HEYGEN_API_KEY")
    if not key:
        return None, "HEYGEN_API_KEY가 없어요"
    avatar = _env("SHORTS_PRESENTER_ID")
    if not avatar:
        return None, "SHORTS_PRESENTER_ID(아바타)가 없어요"
    timeout = int(max(60, _float_env("SHORTS_PRESENTER_TIMEOUT", DEFAULT_TIMEOUT)))
    return HeyGenPresenter(key, avatar, rate=_float_env("SHORTS_PRESENTER_RATE", DEFAULT_RATE), timeout=timeout), ""


def cache_name(audio_path, provider):
    digest = hashlib.sha1()
    digest.update(f"{getattr(provider, 'name', '')}|{getattr(provider, 'avatar', '')}|".encode("utf-8"))
    with open(audio_path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 16), b""):
            digest.update(block)
    return f"presenter_{digest.hexdigest()[:20]}.mp4"


def prune_cache(cache_dir, keep):
    if not cache_dir or not Path(cache_dir).is_dir():
        return
    for path in Path(cache_dir).glob("presenter_*.mp4"):
        if path.name != keep:
            try:
                path.unlink()
            except OSError:
                pass


def make_clip(provider, audio_path, seconds, work, cache_dir=None, sleep=time.sleep):
    """진행자 영상(초록 바탕 mp4)을 만든다. cache_dir에 같은 목소리로 만든 것이 있으면 그걸 쓴다."""
    name = cache_name(audio_path, provider)
    rate = float(getattr(provider, "rate", DEFAULT_RATE) or 0)
    base = dict(provider=getattr(provider, "name", "presenter"), avatar=str(getattr(provider, "avatar", "")),
                seconds=round(seconds, 1))
    if cache_dir:
        cached = Path(cache_dir) / name
        if cached.exists() and cached.stat().st_size >= 10000:
            return PresenterClip(path=str(cached), cost_usd=0.0, cached=True, **base)
    out = Path(work) / name
    provider.make(str(audio_path), str(out), sleep=sleep)
    if cache_dir:
        try:
            Path(cache_dir).mkdir(parents=True, exist_ok=True)
            target = Path(cache_dir) / name
            shutil.move(str(out), str(target))
            out = target
            prune_cache(cache_dir, name)
        except OSError as error:
            logger.warning("쇼츠 진행자 영상 보관 실패: %s", error)
    return PresenterClip(path=str(out), cost_usd=round(seconds * rate, 2), **base)
