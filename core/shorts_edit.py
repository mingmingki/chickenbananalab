"""AB치킨D컷 편집기의 'AI 쇼츠' 화면 공용 도구 — abchickend.com과 abchickendblog.com에 같은 파일을 둔다.

흐름: 쇼츠를 자동으로 만든다 → 편집기에 띄운다 → 장면 말(=자막)·이름표·강조어·사진·순서, 위 제목,
유튜브 제목·설명·해시태그를 고친다 → '영상 다시 만들기'(make_shorts가 고친 대본으로 다시 만든다.
GPT 대본은 다시 쓰지 않고, 말이 그대로인 장면은 전에 만든 목소리를 다시 쓴다) → '공개하기'.

편집 초안과 장면 목소리 조각은 BASE_DIR/.shorts_work/<글 번호>/ 에 둔다(media 밖이라 바깥에서 열 수 없다).
사진은 이 사이트 media 폴더 안의 jpg·png·webp만 쓴다.
"""

import json
import os
import re
from datetime import datetime
from pathlib import Path

from .shorts_engine import MAX_EDIT_PICTURES, MAX_NARRATION, MAX_SCRIPT_SCENES, ShortsError

WORK_DIR_NAME = ".shorts_work"
PICTURE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
LIMITS = {"scenes": MAX_SCRIPT_SCENES, "narration": MAX_NARRATION, "label": 10, "emphasis": 12, "headline": 14,
          "title": 100, "description": 1000, "hashtags": 5}


def _text(value, size):
    return " ".join(str(value or "").split())[:size]


# ------------------------------------------------------------------ 폴더·파일

def work_dir(base_dir, key):
    return Path(base_dir) / WORK_DIR_NAME / str(int(key))


def voice_dir(base_dir, key):
    return work_dir(base_dir, key) / "voice"


def _draft_path(base_dir, key):
    return work_dir(base_dir, key) / "edit.json"


def load_draft(base_dir, key):
    path = _draft_path(base_dir, key)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("scenes"), list) else None


def save_draft(base_dir, key, draft, queued=False):
    path = _draft_path(base_dir, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {**draft, "saved_at": now_stamp(), "queued": bool(queued)}
    temp = path.with_suffix(".part")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    temp.replace(path)
    return data


def clear_draft(base_dir, key, before=None):
    """초안을 지운다. before(ISO 시각)를 주면 그보다 늦게 저장한 초안은 남긴다(만드는 동안 새로 저장한 것)."""
    if before is not None:
        draft = load_draft(base_dir, key)
        if draft and str(draft.get("saved_at", "")) > str(before):
            return
    try:
        _draft_path(base_dir, key).unlink()
    except OSError:
        pass


def now_stamp():
    """사이트 시간대(한국 시각) ISO 문자열. 서버 시계가 UTC여도 화면에 한국 시각이 나오게."""
    try:
        from django.utils import timezone

        return timezone.localtime().isoformat(timespec="seconds")
    except Exception:  # 장고 밖에서 부를 때
        return datetime.now().isoformat(timespec="seconds")


def queued_draft(base_dir, key):
    """'영상 다시 만들기'로 넣어 둔 초안(없으면 None). make_shorts가 이걸로 만든다."""
    draft = load_draft(base_dir, key)
    return draft if draft and draft.get("queued") else None


def media_rel(path, media_root):
    """media 폴더 안 파일이면 media 기준 경로, 아니면 ""."""
    try:
        rel = Path(os.path.realpath(path)).relative_to(os.path.realpath(media_root))
    except (TypeError, ValueError):
        return ""
    return rel.as_posix()


def safe_media_path(rel, media_root):
    """편집기가 보낸 사진 경로를 검사한다. media 폴더 안의 그림 파일이면 Path, 아니면 None."""
    rel = str(rel or "").strip().lstrip("/")
    if not rel or ".." in rel.split("/") or "\\" in rel or not rel.lower().endswith(PICTURE_EXTS):
        return None
    root = os.path.realpath(media_root)
    path = os.path.realpath(os.path.join(root, rel))
    if not path.startswith(root + os.sep) or not os.path.isfile(path):
        return None
    return Path(path)


# ------------------------------------------------------------------ 만든 결과 → 저장할 정보

def info_from_result(result, media_root):
    """make_video 결과에서 글에 남길 것: 대본(장면·시간), 유튜브 글, 쓴 사진(media 기준 경로), 자막 파일."""
    plan = result.get("plan") or {}
    keys = ("narration", "captions", "label", "emphasis", "picture", "start", "duration")
    return {
        "engine": result.get("engine"),
        "method": result.get("method"),
        "voice": result.get("voice"),
        "music": result.get("music"),
        "duration": result.get("duration"),
        "seconds": result.get("seconds"),
        "srt": result.get("srt"),
        "look": result.get("look", ""),
        # AI 진행자: 썼는지, 못 썼으면 이유, 추정 비용(USD)
        "presenter": result.get("presenter") or {},
        "made_at": now_stamp(),
        "headline": plan.get("headline"),
        "highlight": plan.get("highlight", ""),
        "scenes": [{k: scene.get(k) for k in keys if k in scene} for scene in plan.get("scenes", [])],
        "youtube": result.get("youtube"),
        # 장면의 picture 번호와 같은 순서. media 밖 그림은 path ""(편집기에서 글자 카드로 보인다)
        "pictures": [
            {"path": media_rel(pic.get("path"), media_root), "caption": pic.get("caption", ""), "credit": pic.get("credit", "")}
            for pic in result.get("pictures") or []
        ],
    }


# ------------------------------------------------------------------ 편집기에 띄울 것

def _picture_item(path, caption, credit, media_url):
    return {"path": path, "caption": _text(caption, 200), "credit": _text(credit, 60),
            "url": (media_url + path) if path else ""}


def _signature(base):
    """영상에 들어가는 것만(유튜브 글 빼고). 초안이 만든 영상과 다른지 볼 때 쓴다."""
    if not base:
        return None
    pictures = base.get("pictures") or []

    def path(index):
        return pictures[index].get("path", "") if isinstance(index, int) and 0 <= index < len(pictures) else ""

    return (
        [_text(line, 40) for line in base.get("headline") or []],
        _text(base.get("highlight"), 12),
        [(_text(s.get("narration"), 200), _text(s.get("label"), 20), _text(s.get("emphasis"), 20), path(s.get("picture")),
          [_text(c, 40) for c in s.get("captions") or []]) for s in base.get("scenes") or []],
    )


def editor_state(info, draft, post_pictures, media_root, media_url):
    """편집기 화면에 넘길 대본·사진 목록. 저장해 둔 초안이 있으면 초안을 띄운다.

    post_pictures: 글에 있는 사진(Picture, 쓸 수 있는 것만) — 바꿔 끼울 수 있게 목록 뒤에 붙인다.
    """
    info = info or {}
    base = draft or info
    pictures = []
    given = base.get("pictures")
    if given is None and not draft:  # 사진 목록을 남기기 전에 만든 영상: 그때와 같은 순서의 글 사진
        given = [{"path": media_rel(pic.path, media_root), "caption": pic.caption, "credit": pic.credit} for pic in post_pictures]
    for item in given or []:
        path = item.get("path", "") if safe_media_path(item.get("path", ""), media_root) else ""
        pictures.append(_picture_item(path, item.get("caption"), item.get("credit"), media_url))
    seen = {item["path"] for item in pictures if item["path"]}
    for pic in post_pictures:
        rel = media_rel(pic.path, media_root)
        if rel and rel not in seen and len(pictures) < MAX_EDIT_PICTURES:
            seen.add(rel)
            pictures.append(_picture_item(rel, pic.caption, pic.credit, media_url))
    youtube = base.get("youtube") or {}
    scenes = []
    for scene in base.get("scenes") or []:
        picture = scene.get("picture")
        scenes.append({
            "narration": scene.get("narration", ""),
            "captions": scene.get("captions") or [],
            "label": scene.get("label", ""),
            "emphasis": scene.get("emphasis", ""),
            "picture": picture if isinstance(picture, int) and 0 <= picture < len(pictures) else -1,
            "duration": scene.get("duration"),
        })
    return {
        "headline": list(base.get("headline") or []),
        "highlight": base.get("highlight", ""),
        "scenes": scenes,
        "pictures": pictures,
        "youtube": {
            "title": youtube.get("title", ""),
            "description": youtube.get("description", ""),
            "hashtags": [tag for tag in youtube.get("hashtags") or [] if tag != "#Shorts"],
        },
        # 이미 목소리를 만든 말(바꾸지 않은 장면은 목소리를 다시 사지 않는다)
        "voiced": [scene.get("narration", "") for scene in info.get("scenes") or []] if info.get("voice") else [],
        "draft_saved_at": draft.get("saved_at", "").replace("T", " ")[:16] if draft else "",
        "draft_queued": bool(draft and draft.get("queued")),
        # 저장해 둔 초안이 지금 영상과 다르면(아직 '영상 다시 만들기'를 안 눌렀으면) True
        "pending_changes": bool(draft) and _signature(draft) != _signature(info),
    }


# ------------------------------------------------------------------ 편집기가 보낸 것

def clean_payload(payload, media_root):
    """편집기가 보낸 대본을 검사해 초안 모양으로. 잘못되면 ShortsError(화면에 그대로 띄울 말)."""
    if not isinstance(payload, dict):
        raise ShortsError("보낸 내용을 읽지 못했어요.")
    pictures = []
    for item in (payload.get("pictures") or [])[:MAX_EDIT_PICTURES]:
        item = item if isinstance(item, dict) else {}
        path = str(item.get("path") or "")
        pictures.append({
            "path": path.strip().lstrip("/") if safe_media_path(path, media_root) else "",
            "caption": _text(item.get("caption"), 200),
            "credit": _text(item.get("credit"), 60),
        })
    raw_scenes = [scene for scene in payload.get("scenes") or [] if isinstance(scene, dict)]
    if len(raw_scenes) > MAX_SCRIPT_SCENES:
        raise ShortsError(f"장면은 {MAX_SCRIPT_SCENES}개까지 넣을 수 있어요.")
    scenes = []
    for number, raw in enumerate(raw_scenes, start=1):
        narration = _text(raw.get("narration"), MAX_NARRATION + 40)
        if not narration:
            continue
        if len(narration) > MAX_NARRATION:
            raise ShortsError(f"{number}번 장면 말이 너무 길어요({len(narration)}자). {MAX_NARRATION}자 안으로 줄여 주세요.")
        try:
            picture = int(raw.get("picture", -1))
        except (TypeError, ValueError):
            picture = -1
        if not 0 <= picture < len(pictures) or not pictures[picture]["path"]:
            picture = -1
        captions = raw.get("captions") if isinstance(raw.get("captions"), list) else []
        scenes.append({
            "narration": narration,
            "captions": [_text(piece, 40) for piece in captions[:20] if _text(piece, 40)],
            "label": _text(raw.get("label"), LIMITS["label"]),
            "emphasis": _text(raw.get("emphasis"), LIMITS["emphasis"]),
            "picture": picture,
        })
    if len(scenes) < 2:
        raise ShortsError("말이 들어간 장면이 2개 이상 있어야 해요.")
    youtube = payload.get("youtube") if isinstance(payload.get("youtube"), dict) else {}
    tags = youtube.get("hashtags")
    if isinstance(tags, str):
        tags = re.split(r"[\s,]+", tags)
    description = str(youtube.get("description") or "").replace("\r\n", "\n")
    return {
        "headline": [_text(line, LIMITS["headline"] + 6) for line in (payload.get("headline") or [])[:2] if _text(line, 40)],
        "highlight": _text(payload.get("highlight"), 12),
        "scenes": scenes,
        "pictures": pictures,
        "youtube": {
            "title": _text(youtube.get("title"), LIMITS["title"]),
            "description": "\n".join(" ".join(line.split()) for line in description.split("\n")).strip()[:LIMITS["description"]],
            "hashtags": [_text(tag, 30) for tag in (tags or [])[:8] if _text(tag, 30)],
        },
    }


def clean_hashtags(values):
    tags = []
    for tag in values or []:
        tag = "#" + re.sub(r"[\s#,]+", "", str(tag))
        if len(tag) > 1 and tag not in tags:
            tags.append(tag[:30])
    return tags[:8]


def apply_youtube(info, youtube, url=""):
    """편집기에서 고친 유튜브 제목·설명·해시태그를 만든 결과(info)에 넣는다. 영상은 그대로다."""
    youtube = youtube if isinstance(youtube, dict) else {}
    old = info.get("youtube") or {}
    tags = youtube.get("hashtags")
    if isinstance(tags, str):
        tags = re.split(r"[\s,]+", tags)
    tags = [tag for tag in clean_hashtags(tags if tags is not None else old.get("hashtags")) if tag != "#Shorts"][:5]
    tags.append("#Shorts")
    title = _text(youtube.get("title"), LIMITS["title"]) or old.get("title", "")
    description = youtube.get("description") if youtube.get("description") is not None else old.get("description", "")
    description = "\n".join(" ".join(line.split()) for line in str(description).replace("\r\n", "\n").split("\n")).strip()
    description = description[:LIMITS["description"]]
    pictures = info.get("pictures") or []
    used = {scene.get("picture") for scene in info.get("scenes") or []}
    credits = sorted({pic.get("credit") for index, pic in enumerate(pictures) if index in used and pic.get("credit")})
    lines = [description]
    if url:
        lines.append(f"전체 글: {url}")
    if credits:
        lines.append("사진: " + ", ".join(credits))
    lines.append(" ".join(tags))
    info["youtube"] = {"title": title, "description": description, "hashtags": tags,
                       "text": "\n\n".join(line for line in lines if line)}
    return info


def engine_inputs(draft, media_root):
    """초안 → (plan, 사진 목록). shorts_engine.make_video(plan=…)과 source.pictures에 넘긴다."""
    from .shorts_engine import Picture

    pictures = []
    for item in draft.get("pictures") or []:
        path = safe_media_path(item.get("path", ""), media_root)
        pictures.append(Picture(str(path) if path else "", item.get("caption", ""), item.get("credit", "")))
    plan = {key: draft.get(key) for key in ("headline", "highlight", "scenes", "youtube")}
    return plan, pictures
