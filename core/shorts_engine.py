"""자동 쇼츠 엔진 v3 — abchickend.com과 abchickendblog.com에 같은 파일을 둔다(진행자는 shorts_presenter.py).

1) 대본: GPT가 글을 읽고 장면 5~8개(내레이션·장면 이름·강조어·사진 번호), 첫 2초 훅 제목 2줄,
   유튜브 제목·설명·해시태그를 쓴다. 글에 있는 사실만 쓴다. GPT를 못 쓰면 소제목·문장으로 만든다.
   AB치킨D컷 대본(줄 목록)이 있으면 그 줄을 그대로 읽는다.
2) 목소리: 장면마다 gpt-4o-mini-tts로 읽힌다(PCM 24kHz). 앞뒤 무음을 잘라 길이를 재고,
   그 길이로 장면·자막 시간을 정한다. 목소리를 못 만들면 글자 수로 시간을 정하고 소리 없이 만든다.
3) 그림(v3, 유튜브 쇼츠처럼 글자를 줄였다): 사진이 화면을 가득 채우고 천천히 움직인다(넓은 사진은 옆으로,
   긴 세로 사진은 위아래로 훑고, 나머지는 다가가거나 물러난다. 도식은 자르지 않고 통째로).
   글자는 첫 2.5초 훅 제목과, 말에 맞춰 한 줄씩 크게 바뀌는 자막(강조어 노랑)뿐이다. 이름표·진행 막대·
   맨 위 사이트 이름은 없앴고, 왼쪽 위에 흐린 사이트 이름, 오른쪽 위에 사진 출처(AI 생성 이미지 등)를 작게 둔다.
   끝 1.5초는 '자세한 내용은 사이트 주소' 카드. 유튜브 쇼츠의 아래(약 1500px 아래)에는 글자를 두지 않는다.
4) AI 진행자(선택): 환경 변수로 켜면(shorts_presenter.from_env) HeyGen 아바타가 우리 목소리에 입을 맞춘
   영상을 받아 초록 바탕을 빼고 화면 아래쪽에 겹친다. 자막은 진행자 머리 위로 옮긴다. 안 되면 진행자 없이.
5) 배경음: media/shorts_bgm/ 에 음원(mp3·m4a·wav)을 넣어 두면 작게 깔고, 말할 때는 더 줄인다.
   저작권이 확인된 음원만 넣는다. 없으면 목소리만 넣는다.

외부 사이트 그림(유튜브 표지·쿠팡 상품 그림 등)은 쓰지 않는다.

6) 편집기: AB치킨D컷 편집기에서 장면 말·이름·강조어·사진·순서, 훅 제목, 유튜브 글을 고치면
   그 대본(edited_plan)으로 다시 만든다. GPT 대본은 다시 쓰지 않고, 말이 그대로인 장면은 전에 만든
   목소리(cache_dir)와 진행자 영상을 다시 쓴다. 사진 번호가 -1인 장면은 사진 대신 글자 카드(장면 이름)로 보여 준다.

웹 요청 안에서 부르지 않는다(한 편에 1~3분, 진행자를 쓰면 HeyGen을 기다리는 몇 분 더).
사이트별 연결은 shorts_maker.make_for_post가 한다. 서버 Python이 3.10이라 그 문법만 쓴다.
"""

import array
import hashlib
import html as html_lib
import json
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
import wave
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

logger = logging.getLogger(__name__)

ENGINE_VERSION = 3
WIDTH, HEIGHT, FPS = 1080, 1920, 30
COVER_SIZE = (900, 1600)

# 화면 배치 v3(1080×1920). 사진이 화면을 가득 채우고, 글자는 첫 제목(2.5초)과 자막 한 줄뿐.
# 유튜브 쇼츠 아래 가림 영역(약 1500px 아래)과 오른쪽 버튼 자리에는 글자를 두지 않는다.
CORNER_Y = 170                 # 왼쪽 위 흐린 사이트 이름, 오른쪽 위 사진 출처
HOOK_TOP = 300                 # 첫 제목 위치
HOOK_SECONDS, HOOK_FADE = 2.5, 0.35
CAPTION_MAX_W = 940
CAPTION_FONT_MAX = 96          # 짧은 자막은 이 크기로 한 줄
CAPTION_FONT_ONE_LINE_MIN = 72 # 이보다 작아져야 한 줄에 들어가면 두 줄로
CAPTION_FONT_TWO_LINES = 80
END_CARD_SECONDS = 1.5         # 끝 안내 카드 '자세한 내용은 사이트에서'
# 진행자(AI 사람)가 나올 때: 화면 아래쪽에 진행자, 자막은 진행자 머리 위
PRESENTER_H = 1150
PRESENTER_X = 30
PRESENTER_CAPTION_CENTER = 790
SAFE_BOTTOM = 1500
CAPTION_CHARS = 13             # 자동으로 자막을 나눌 때 한 조각 글자 수(대략)

TTS_RATE = 24000  # gpt-4o-mini-tts pcm = 24kHz 16bit mono
SCENE_GAP = 0.24  # 장면 사이 숨 고르기(초)
CROSSFADE_FRAMES = 7
POP_FRAMES = 4
MAX_SCENES = 8          # GPT 대본
MAX_SCRIPT_SCENES = 12  # AB치킨D컷 대본(한 줄 = 한 장면), 편집기도 이만큼
MAX_NARRATION = 120     # 편집기에서 한 장면에 쓸 수 있는 말(글자)
MAX_EDIT_PICTURES = 30
MIN_SCENES = 4

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)


class ShortsError(RuntimeError):
    pass


def _env(name, default):
    return os.environ.get(name, "").strip() or default


TTS_MODEL = _env("SHORTS_TTS_MODEL", "gpt-4o-mini-tts")
# 쇼츠는 조금 빠른 말이 낫다. 받은 목소리를 ffmpeg atempo로 이만큼 빠르게(음높이는 그대로).
try:
    TTS_TEMPO = min(1.35, max(0.9, float(_env("SHORTS_TTS_TEMPO", "1.12"))))
except ValueError:
    TTS_TEMPO = 1.12
TTS_INSTRUCTIONS = _env(
    "SHORTS_TTS_INSTRUCTIONS",
    "한국어 정보 쇼츠 내레이터. 밝고 또렷한 표준어로, 친근하지만 차분하게 읽는다. "
    "말끝을 늘이지 말고 문장 사이를 짧게 끊어 조금 빠른 속도로 읽는다. 영어 제품명은 자연스러운 한국식 발음으로 읽는다.",
)


@dataclass
class Brand:
    """사이트마다 다른 것: 이름, 주소, 색, 목소리."""
    wordmark: tuple            # ((글자, 색), ...) 예: (("abchickend", WHITE), ("blog", YELLOW))
    domain: str                # "abchickendblog.com"
    accent: tuple              # 이름표·진행 막대
    highlight: tuple           # 강조어(노랑)
    voice: str = "marin"
    end_label: str = "전체 글"
    fallback_image: str = ""   # 사진이 하나도 없을 때
    backdrop_tint: tuple = (10, 10, 12)


@dataclass
class Picture:
    path: str
    caption: str = ""
    credit: str = ""           # 화면에 작게 띄울 출처(없으면 안 띄움)


@dataclass
class Source:
    key: str                   # 파일 이름에 쓰는 글 번호
    title: str
    category: str
    html: str
    summary: str = ""
    pictures: list = field(default_factory=list)
    script_lines: list = field(default_factory=list)   # AB치킨D컷 대본이면 이 줄을 그대로 읽는다
    keyword: str = ""
    url: str = ""


# ------------------------------------------------------------------ 글자

FONT_CANDIDATES = (
    ("/usr/share/fonts/truetype/nanum/NanumSquareEB.ttf", 0),
    ("/usr/share/fonts/truetype/nanum/NanumSquare_acEB.ttf", 0),
    ("/usr/share/fonts/truetype/nanum/NanumGothicExtraBold.ttf", 0),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc", 1),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 1),
    ("/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf", 0),
    ("/System/Library/Fonts/AppleSDGothicNeo.ttc", 8),
)
_font_cache = {}


def font_spec():
    custom = os.environ.get("SHORTS_FONT", "").strip()
    if custom and os.path.exists(custom):
        return custom, 0
    for path, index in FONT_CANDIDATES:
        if os.path.exists(path):
            return path, index
    return None, 0


def has_korean_font():
    return font_spec()[0] is not None


def _font(size):
    if size in _font_cache:
        return _font_cache[size]
    path, index = font_spec()
    font = None
    if path:
        try:
            font = ImageFont.truetype(path, size, index=index)
        except OSError:
            font = None
    if font is None:
        font = ImageFont.load_default()
    _font_cache[size] = font
    return font


def plain_text(value):
    text = str(value or "")
    text = re.sub(r"<(script|style)[\s\S]*?</\1>", " ", text, flags=re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</(p|li|h[1-6]|div|tr)>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html_lib.unescape(text).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def _one_line(value):
    return " ".join(plain_text(value).split())


def _limit(text, size):
    text = _one_line(text)
    return text if len(text) <= size else text[: size - 1].rstrip() + "…"


def _text_w(draw, text, font, stroke=0):
    if not text:
        return 0
    box = draw.textbbox((0, 0), text, font=font, stroke_width=stroke)
    return box[2] - box[0]


def _wrap_words(draw, text, font, max_w, stroke=0):
    """낱말 단위로 줄을 바꾼다. 한 낱말이 너무 길면 글자 단위로 자른다."""
    lines, line = [], ""
    for word in text.split():
        test = f"{line} {word}".strip()
        if _text_w(draw, test, font, stroke) <= max_w:
            line = test
            continue
        if line:
            lines.append(line)
        line = ""
        if _text_w(draw, word, font, stroke) <= max_w:
            line = word
            continue
        for ch in word:
            if _text_w(draw, line + ch, font, stroke) <= max_w:
                line += ch
            else:
                lines.append(line)
                line = ch
    if line:
        lines.append(line)
    return lines


def _segments(line, keyword, base, mark):
    """줄 안의 강조어만 다른 색으로: [(글자, 색)]."""
    if not keyword or keyword not in line:
        return [(line, base)]
    parts, rest = [], line
    while keyword in rest:
        head, rest = rest.split(keyword, 1)
        if head:
            parts.append((head, base))
        parts.append((keyword, mark))
    if rest:
        parts.append((rest, base))
    return parts


def _rich_lines_image(lines, font, keyword, base, mark, stroke, line_gap, align_w):
    """여러 줄 자막을 투명 그림 하나로 그린다(가운데 정렬)."""
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    ascent, descent = font.getmetrics()
    line_h = ascent + descent + stroke * 2
    height = len(lines) * line_h + max(0, len(lines) - 1) * line_gap + stroke * 2
    img = Image.new("RGBA", (align_w, height + 8), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    y = stroke
    for line in lines:
        x = (align_w - _text_w(probe, line, font, stroke)) / 2 + stroke
        for text, color in _segments(line, keyword, base, mark):
            draw.text((x, y), text, font=font, fill=color + (255,), stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
            x += _text_w(probe, text, font)
        y += line_h + line_gap
    return img


# ------------------------------------------------------------------ 글에서 재료 모으기

def sentences(text):
    text = plain_text(text)
    parts = re.split(r"(?<=[.!?。])\s+|\n+", text)
    result = []
    for part in parts:
        part = part.strip(" -•·")
        if len(part) >= 10 and part not in result:
            result.append(part)
    return result


def sections(content):
    """본문을 소제목(h2)별로: (머리말 문장들, [(소제목, 문장들)]). 출처·표·그림·관련 글 칸은 뺀다."""
    content = re.sub(r"<(section|div|aside)[^>]*(post-sources|related|coupang)[\s\S]*?</\1>", " ", str(content or ""), flags=re.I)
    content = re.sub(r"<table[\s\S]*?</table>|<figure[\s\S]*?</figure>", " ", content, flags=re.I)
    pieces = re.split(r"<h2[^>]*>([\s\S]*?)</h2>", content, flags=re.I)
    intro = sentences(pieces[0]) if pieces else []
    found = []
    for index in range(1, len(pieces), 2):
        heading = _one_line(pieces[index])
        body = sentences(pieces[index + 1] if index + 1 < len(pieces) else "")
        if heading and body and not re.search(r"출처|참고|자주 묻는|FAQ|함께 보면", heading):
            found.append((heading, body))
    return intro, found


def body_for_prompt(content, limit=6500):
    """GPT에게 줄 본문: 소제목은 '## '로 표시하고 표는 칸을 ' | '로 잇는다."""
    content = re.sub(r"<(section|div|aside)[^>]*(post-sources|related|coupang)[\s\S]*?</\1>", " ", str(content or ""), flags=re.I)
    content = re.sub(r"<figure[\s\S]*?</figure>", " ", content, flags=re.I)
    content = re.sub(r"<h[23][^>]*>", "\n## ", content, flags=re.I)
    content = re.sub(r"</t[dh]>", " | ", content, flags=re.I)
    text = plain_text(content)
    return text[:limit]


def credit_from_caption(caption):
    """사진 설명에서 화면에 띄울 출처를 뽑는다. 예: '사진: 홍길동 · CC BY 4.0', 'AI 생성 이미지'. 없으면 ""."""
    caption = _one_line(caption)
    if not caption:
        return ""
    if re.search(r"AI\s?생성", caption, re.I):
        return "AI 생성 이미지"
    if re.search(r"(참고|예시|설명용)\s?그림", caption):
        return "참고 그림"
    author = re.search(r"사진\s?[:：]\s?([^·|/,]+)", caption)
    license = re.search(r"(CC0|CC BY(?:-SA)?(?: \d\.\d)?|퍼블릭 도메인|Public Domain)", caption, re.I)
    parts = []
    if author:
        parts.append("사진: " + author.group(1).strip())
    if license:
        parts.append(license.group(1).strip())
    if not parts:
        source = re.search(r"출처\s?[:：]\s?([^·|]+)", caption)
        if source:
            parts.append("출처: " + source.group(1).strip())
    return _limit(" · ".join(parts), 48)


def pictures_from_html(content, media_root, media_url="/media/"):
    """본문 그림 중 이 사이트 media 폴더에 있는 파일만 (경로, 설명)으로. 바깥 주소는 쓰지 않는다."""
    found = []
    media_root = Path(media_root)
    for match in re.finditer(r"<figure[\s\S]*?</figure>|<img[^>]+>", str(content or ""), flags=re.I):
        block = match.group(0)
        src = re.search(r"<img[^>]+src=[\"']([^\"']+)[\"']", block, flags=re.I)
        if not src:
            continue
        url = html_lib.unescape(src.group(1)).split("?")[0]
        url = re.sub(r"^https?://(www\.)?abchickend(blog)?\.com", "", url)
        if not url.startswith(media_url):
            continue
        rel = url[len(media_url):]
        if ".." in rel or rel.lower().endswith((".svg", ".gif")):
            continue
        path = media_root / rel
        if not path.exists():
            continue
        cap = re.search(r"<figcaption[^>]*>([\s\S]*?)</figcaption>", block, flags=re.I)
        alt = re.search(r"alt=[\"']([^\"']*)[\"']", block, flags=re.I)
        caption = _one_line(cap.group(1) if cap else (alt.group(1) if alt else ""))
        found.append(Picture(str(path), caption=caption, credit=credit_from_caption(caption)))
    return found


def usable_pictures(pictures, limit=10):
    """너무 작거나 열 수 없는 그림, 같은 파일은 뺀다. 설명이 있는 쪽을 남긴다."""
    seen, result = {}, []
    for pic in pictures:
        if not pic or not pic.path:
            continue
        key = os.path.realpath(pic.path)
        if key in seen:
            if pic.caption and not seen[key].caption:
                seen[key].caption, seen[key].credit = pic.caption, pic.credit
            continue
        try:
            with Image.open(pic.path) as img:
                w, h = img.size
        except (OSError, ValueError):
            continue
        if min(w, h) < 280:
            continue
        seen[key] = pic
        result.append(pic)
        if len(result) >= limit:
            break
    return result


# ------------------------------------------------------------------ 대본

PLAN_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "headline": {"type": "array", "items": {"type": "string"}},
        "highlight": {"type": "string"},
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "narration": {"type": "string"},
                    "captions": {"type": "array", "items": {"type": "string"}},
                    "label": {"type": "string"},
                    "emphasis": {"type": "string"},
                    "picture": {"type": "integer"},
                },
                "required": ["narration", "captions", "label", "emphasis", "picture"],
            },
        },
        "youtube_title": {"type": "string"},
        "description": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["headline", "highlight", "scenes", "youtube_title", "description", "hashtags"],
}


def _picture_list_text(pictures):
    if not pictures:
        return "(그림 없음 — picture는 모두 0)"
    lines = []
    for index, pic in enumerate(pictures):
        cap = pic.caption or ("대표 그림" if index == 0 else "본문 그림")
        lines.append(f"{index}: {_limit(cap, 70)}")
    return "\n".join(lines)


def plan_prompt(source, brand):
    first_person = "직접 촬영" in source.html or "직접 가 " in source.html or "제가 " in source.html
    return (
        f"한국어 블로그 {brand.domain}의 글을 세로 쇼츠(35~50초) 대본으로 바꾼다.\n\n"
        f"[글 제목] {source.title}\n[카테고리] {source.category}\n"
        f"[요약] {_limit(source.summary, 300) or '(없음)'}\n"
        f"[본문]\n{body_for_prompt(source.html)}\n\n"
        f"[쓸 수 있는 그림 번호]\n{_picture_list_text(source.pictures)}\n\n"
        "규칙:\n"
        "- 장면 5~7개. 장면 하나의 narration은 소리 내어 읽을 1~2문장, 20~60자. 전체 narration 합계 200~300자(약 35~45초).\n"
        "- 1장면은 3초 안에 손가락을 멈추게 하는 질문이나 의외의 사실. '안녕하세요' 같은 인사, 채널 소개는 쓰지 않는다.\n"
        "- 가운데 장면들은 글의 핵심을 하나씩: 숫자·조건·방법·주의할 점처럼 바로 쓸 수 있는 내용. 한 장면에 한 가지만.\n"
        "- 마지막 장면은 한 줄 결론 뒤에 '자세한 내용은 블로그 글에서 확인하세요'처럼 짧게 맺는다.\n"
        "- 글에 있는 사실만 쓴다. 숫자·가격·날짜·이름은 글에 적힌 그대로. 글에 없는 정보를 지어내지 않는다.\n"
        + ("- 글에 글쓴이가 직접 겪은 내용이 있으니 그 내용에 한해 1인칭으로 말해도 된다.\n" if first_person else
           "- 직접 가 보거나 먹어 보거나 써 본 척하지 않는다.\n")
        + "- 말투: 친근한 존댓말 구어체(~요, ~죠). 짧은 문장. 괄호, 이모지, 특수기호는 쓰지 않는다.\n"
        "- captions: 그 장면 narration을 앞에서부터 그대로 잘라 만든 화면 자막 조각들(한 번에 한 줄씩 크게 뜬다). 한 조각 4~13자, "
        "구·절 같은 뜻 단위로 끊는다(낱말 중간, '엄지 / 휠'처럼 붙어 다니는 말 사이, 영어 제품명 중간에서 끊지 않는다). "
        "조각을 모두 이으면 narration과 글자가 같아야 한다(띄어쓰기·문장부호만 달라도 된다).\n"
        "- label: 장면 이름 2~7자(예: 충전, 맥 호환, 가격, 결론). 사진이 없는 장면의 글자 카드 제목으로만 쓴다. 1장면 label은 주제를 한 단어로.\n"
        "- emphasis: 그 장면 narration 안에 글자 그대로 들어 있는 2~8자 핵심어 하나(자막에서 색을 바꾼다). 없으면 빈 문자열.\n"
        "- picture: 그 장면 내용에 가장 맞는 그림 번호. 같은 번호를 연달아 쓰지 않는다(그림이 하나뿐이면 0).\n"
        "- headline: 영상 첫 2초 동안 사진 위에 크게 뜨는 훅 제목 2줄(표지에도 쓴다). 한 줄 4~11자. 두 줄을 이어 읽으면 자연스러운 한 문장이나 구가 되게 "
        "(예: '맥에서 쓰기 좋은' / 'MX Master 3S'). 제품·장소 이름은 자르지 않는다. "
        "highlight는 headline 안에 글자 그대로 들어 있는 핵심어 하나.\n"
        "- youtube_title: 40자 이내, 검색될 말을 앞쪽에. #Shorts는 붙이지 않는다.\n"
        "- description: 영상 설명 2~3문장(글 링크는 따로 붙인다).\n"
        "- hashtags: 3~5개, 각각 '#'로 시작, 띄어쓰기 없이.\n"
        "- 투자 권유, 과장 광고 문구, 연예인 사생활, 확인 안 된 수치는 쓰지 않는다.\n"
    )


def _clean_scene(raw, index, picture_count):
    narration = _one_line(raw.get("narration", ""))
    narration = re.sub(r"[()\[\]{}<>#*_~`]", "", narration).strip()
    if not narration:
        return None
    label = _limit(raw.get("label", ""), 10) or f"포인트 {index}"
    emphasis = _one_line(raw.get("emphasis", ""))
    if not emphasis or emphasis not in narration or len(emphasis) > 12:
        emphasis = ""
    try:
        picture = int(raw.get("picture", 0))
    except (TypeError, ValueError):
        picture = 0
    if picture_count:
        picture = picture % picture_count
    else:
        picture = 0
    scene = {"narration": narration, "label": label, "emphasis": emphasis, "picture": picture}
    captions = clean_captions(raw.get("captions"), narration)
    if captions:
        scene["captions"] = captions
    return scene


def _bare(text):
    return re.sub(r"[\s.,!?·…'\"“”‘’~:;-]", "", str(text or ""))


def clean_captions(pieces, narration):
    """GPT가 나눈 자막 조각을 쓴다. 이어 붙인 글자가 내레이션과 다르거나 너무 길면 버린다(None)."""
    if not isinstance(pieces, list):
        return None
    pieces = [_one_line(piece).strip(" ,.") for piece in pieces if _one_line(piece).strip(" ,.")]
    if not pieces or _bare("".join(pieces)) != _bare(narration):
        return None
    if any(len(piece) > 24 for piece in pieces):
        return None
    split = []
    for piece in pieces:  # 한 조각 안에서 문장이 끝나면 거기서 나눈다("잡아요. 영구 수준점은")
        split.extend(part.strip(" ,.") for part in re.split(r"(?<=[.?!])\s+", piece) if part.strip(" ,."))
    return split


def _headline_from_title(title):
    title = re.sub(r"^\s*\[[^\]]+\]\s*", "", _one_line(title))
    title = re.split(r"[,?!:…·|—\-]", title)[0].strip() or title
    words = title.split()
    if len(title) <= 11 or len(words) < 2:
        return [_limit(title, 14)]
    best, best_diff = None, 999
    for cut in range(1, len(words)):
        a, b = " ".join(words[:cut]), " ".join(words[cut:])
        diff = abs(len(a) - len(b))
        if max(len(a), len(b)) <= 14 and diff < best_diff:
            best, best_diff = [a, b], diff
    if best:
        return best
    return [_limit(" ".join(words[: len(words) // 2]), 14), _limit(" ".join(words[len(words) // 2:]), 14)]


def normalize_plan(data, source, max_scenes=MAX_SCENES):
    pictures = len(source.pictures)
    scenes = []
    for index, raw in enumerate(data.get("scenes") or [], start=1):
        scene = _clean_scene(raw if isinstance(raw, dict) else {}, index, pictures)
        if scene:
            scenes.append(scene)
    scenes = scenes[:max_scenes]
    if len(scenes) < 2:
        raise ShortsError("대본 장면이 너무 적어요(2장면 이상).")
    # 같은 그림이 연달아 나오지 않게(그림이 2장 이상일 때)
    if pictures > 1:
        for prev, cur in zip(scenes, scenes[1:]):
            if cur["picture"] == prev["picture"]:
                cur["picture"] = (cur["picture"] + 1) % pictures
    headline = [_limit(line, 14) for line in (data.get("headline") or []) if _one_line(line)][:2]
    if not headline:
        headline = _headline_from_title(source.title)
    highlight = _one_line(data.get("highlight", ""))
    if highlight and not any(highlight in line for line in headline):
        highlight = ""
    return {
        "headline": headline,
        "highlight": highlight,
        "scenes": scenes,
        "youtube": {
            "title": _limit(data.get("youtube_title") or source.title, 60),
            "description": _one_line(data.get("description", ""))[:600],
            "hashtags": _hashtags(data.get("hashtags")),
        },
    }


def fallback_plan(source):
    """GPT 없이: 머리말·소제목 첫 문장으로 대본을 만든다."""
    intro, found = sections(source.html)
    summary = sentences(source.summary) or intro
    pictures = len(source.pictures) or 1

    def speak(text, size=80):
        text = _one_line(text)
        if len(text) <= size:
            return text
        cut = max(text.rfind(" ", 0, size), 30)
        return text[:cut].rstrip(" ,") + "."

    scenes = [{"narration": speak(summary[0] if summary else f"{source.title}, 핵심만 짧게 정리했어요."),
               "label": _limit(source.category, 8) or "오늘의 주제", "emphasis": "", "picture": 0}]
    for index, (heading, body) in enumerate(found[: MAX_SCENES - 2], start=1):
        scenes.append({"narration": speak(body[0]), "label": _limit(heading, 8), "emphasis": "", "picture": index % pictures})
    if len(scenes) < MIN_SCENES:
        for sentence in (summary[1:] + intro[1:])[: MIN_SCENES - len(scenes)]:
            scenes.append({"narration": speak(sentence), "label": f"포인트 {len(scenes)}", "emphasis": "", "picture": len(scenes) % pictures})
    scenes.append({"narration": "자세한 내용은 블로그 글에서 확인하세요.", "label": "전체 글", "emphasis": "", "picture": 0})
    return normalize_plan({"scenes": scenes, "headline": [], "highlight": "", "youtube_title": source.title,
                           "description": summary[0] if summary else "", "hashtags": [source.category]}, source)


SCRIPT_EXTRA_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "headline": {"type": "array", "items": {"type": "string"}},
        "highlight": {"type": "string"},
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "label": {"type": "string"},
                    "emphasis": {"type": "string"},
                    "captions": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["label", "emphasis", "captions"],
            },
        },
        "youtube_title": {"type": "string"},
        "description": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["headline", "highlight", "scenes", "youtube_title", "description", "hashtags"],
}


def script_extra_prompt(source, lines):
    numbered = "\n".join(f"{index + 1}. {line}" for index, line in enumerate(lines))
    return (
        f"쇼츠 대본 {len(lines)}줄이 있다. 대본 글자는 바꾸지 않고, 화면에 띄울 것만 정한다.\n"
        f"[제목] {source.title}\n[카테고리] {source.category}\n[대본]\n{numbered}\n\n"
        f"- scenes: 대본 줄마다 하나씩, 정확히 {len(lines)}개, 순서 그대로.\n"
        "- label: 그 줄의 장면 이름 2~7자(예: 자주 하는 실수, 체크포인트, 결론). 사진 없는 장면의 글자 카드 제목. 1줄은 주제를 한 단어로.\n"
        "- emphasis: 그 줄 안에 글자 그대로 들어 있는 2~8자 핵심어 하나. 없으면 빈 문자열.\n"
        "- captions: 그 줄을 앞에서부터 그대로 잘라 만든 자막 조각들(한 번에 한 줄). 한 조각 4~13자, 뜻 단위로 끊고, "
        "이으면 그 줄과 글자가 같아야 한다.\n"
        "- headline: 영상 첫 2초에 크게 뜨는 훅 제목 2줄(표지에도 쓴다). 한 줄 4~11자. 이어 읽으면 자연스러운 구. "
        "highlight는 headline 안에 글자 그대로 들어 있는 핵심어.\n"
        "- youtube_title 40자 이내(#Shorts 빼고), description 2문장, hashtags 3~5개('#'로 시작, 띄어쓰기 없이).\n"
    )


def script_plan(source, gpt=None):
    """AB치킨D컷 대본(줄 목록)을 그대로 읽는다. GPT가 있으면 이름표·강조어·자막 조각·제목만 붙인다."""
    lines = [_one_line(line) for line in source.script_lines if _one_line(line)][:MAX_SCRIPT_SCENES]
    if not lines:
        raise ShortsError("대본이 비어 있어요.")
    if len(lines) == 1:
        lines.append("자세한 내용은 블로그에서 확인하세요.")
    pictures = len(source.pictures) or 1
    scenes = []
    for index, line in enumerate(lines):
        last = index == len(lines) - 1 and index > 0
        label = "오늘의 주제" if index == 0 else ("정리" if last else f"포인트 {index}")
        scenes.append({"narration": line, "label": label, "emphasis": "", "picture": index % pictures})
    tags = [t for t in (source.keyword, source.category, "쇼츠") if t]
    data = {"scenes": scenes, "headline": [], "highlight": "", "youtube_title": source.title,
            "description": lines[0], "hashtags": tags}
    if gpt is not None and gpt.is_configured():
        try:
            extra = json.loads(gpt.generate_structured(
                [{"role": "user", "content": script_extra_prompt(source, lines)}],
                schema=SCRIPT_EXTRA_SCHEMA, name="shorts_script_extra", timeout=120, max_output_tokens=6000,
            ))
            for scene, more in zip(scenes, extra.get("scenes") or []):
                if isinstance(more, dict):
                    scene["label"] = _one_line(more.get("label")) or scene["label"]
                    scene["emphasis"] = _one_line(more.get("emphasis"))
                    scene["captions"] = more.get("captions")
            for key in ("headline", "highlight", "youtube_title", "description", "hashtags"):
                if extra.get(key):
                    data[key] = extra[key]
        except Exception as error:  # 이름표가 없어도 대본대로 만든다.
            logger.warning("쇼츠 대본 이름표 GPT 실패 %s: %s", source.key, error)
    return normalize_plan(data, source, max_scenes=MAX_SCRIPT_SCENES)


def make_plan(source, brand, gpt=None):
    """대본을 만든다. (plan, 방법) 방법 = "gpt" | "script" | "fallback"."""
    if source.script_lines:
        return script_plan(source, gpt), "script"
    if gpt is not None and gpt.is_configured():
        try:
            raw = gpt.generate_structured(
                [{"role": "user", "content": plan_prompt(source, brand)}],
                schema=PLAN_SCHEMA, name="shorts_plan", timeout=150, max_output_tokens=8000,
            )
            return normalize_plan(json.loads(raw), source), "gpt"
        except Exception as error:  # 대본 GPT가 실패해도 글로 만든다.
            logger.warning("쇼츠 대본 GPT 실패 %s: %s", source.key, error)
    if len(sections(source.html)[1]) + len(sentences(source.summary)) < 2 and not sentences(source.html):
        raise ShortsError("쇼츠를 만들 본문이 부족해요.")
    return fallback_plan(source), "fallback"


def _hashtags(values, limit=5):
    tags = []
    for tag in values or []:
        tag = "#" + re.sub(r"[\s#,]+", "", str(tag))
        if len(tag) > 1 and tag not in tags:
            tags.append(tag[:30])
    return tags[:limit]


def edited_plan(data, source):
    """편집기에서 고친 대본 → 엔진 plan. 사진 번호는 source.pictures(편집기 목록 순서) 기준, -1이면 글자 카드.

    source.pictures는 쓸 수 있는 사진만 남기고, 장면 번호도 거기에 맞춰 고친다.
    """
    given = list(source.pictures)
    usable = usable_pictures(given, limit=MAX_EDIT_PICTURES)
    index_of = {os.path.realpath(pic.path): index for index, pic in enumerate(usable)}
    scenes = []
    for raw in (data.get("scenes") or [])[:MAX_SCRIPT_SCENES]:
        if not isinstance(raw, dict):
            continue
        narration = re.sub(r"[<>{}\[\]#*_~`|\\]", "", _one_line(raw.get("narration", ""))).strip()[:MAX_NARRATION]
        if not narration:
            continue
        try:
            wanted = int(raw.get("picture", -1))
        except (TypeError, ValueError):
            wanted = -1
        picture = -1
        if 0 <= wanted < len(given) and given[wanted] and given[wanted].path:
            picture = index_of.get(os.path.realpath(given[wanted].path), -1)
        emphasis = _one_line(raw.get("emphasis", ""))
        if not emphasis or emphasis not in narration or len(emphasis) > 12:
            emphasis = ""
        scene = {
            "narration": narration,
            "label": _limit(raw.get("label", ""), 10) or f"포인트 {len(scenes) + 1}",
            "emphasis": emphasis,
            "picture": picture,
        }
        captions = clean_captions(raw.get("captions"), narration)
        if captions:
            scene["captions"] = captions
        scenes.append(scene)
    if len(scenes) < 2:
        raise ShortsError("장면이 2개 이상 있어야 해요.")
    headline = [_limit(line, 14) for line in (data.get("headline") or []) if _one_line(line)][:2]
    if not headline:
        headline = _headline_from_title(source.title)
    highlight = _one_line(data.get("highlight", ""))
    if highlight and not any(highlight in line for line in headline):
        highlight = ""
    youtube = data.get("youtube") if isinstance(data.get("youtube"), dict) else {}
    description = "\n".join(_one_line(line) for line in str(youtube.get("description") or "").splitlines())
    source.pictures = usable
    return {
        "headline": headline,
        "highlight": highlight,
        "scenes": scenes,
        "youtube": {
            "title": _limit(youtube.get("title") or source.title, 60),
            "description": re.sub(r"\n{3,}", "\n\n", description).strip()[:1000],
            "hashtags": _hashtags(youtube.get("hashtags")),
        },
    }


# ------------------------------------------------------------------ 목소리

def _trim_pcm(pcm, threshold=420, keep=0.05):
    """앞뒤 무음을 잘라 낸다(24kHz 16bit mono)."""
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) // 2 * 2])
    if not samples:
        return pcm
    step = 48
    start, end = 0, len(samples)
    for i in range(0, len(samples), step):
        if abs(samples[i]) > threshold:
            start = i
            break
    for i in range(len(samples) - 1, -1, -step):
        if abs(samples[i]) > threshold:
            end = i
            break
    margin = int(TTS_RATE * keep)
    start, end = max(0, start - margin), min(len(samples), end + margin)
    if end <= start:
        return pcm
    return samples[start:end].tobytes()


def synthesize(gpt, text, voice):
    """한 장면을 읽힌다. PCM bytes(24kHz 16bit mono)."""
    client = gpt._client(timeout=90)
    started = time.perf_counter()

    def send():
        return client.audio.speech.create(
            model=TTS_MODEL, voice=voice, input=text, instructions=TTS_INSTRUCTIONS, response_format="pcm",
        )

    response = gpt._call(TTS_MODEL, text, send, lambda r: (dict(prompt_tokens=0, output_tokens=0, total_tokens=0,
                                                                  cached_tokens=0, thoughts_tokens=0), {"tts_chars": len(text)}))
    pcm = response.read() if hasattr(response, "read") else bytes(response.content)
    if len(pcm) < TTS_RATE // 4:
        raise ShortsError("목소리가 너무 짧게 왔어요.")
    logger.info("쇼츠 목소리 %d자 %.1f초 (%.1f초 걸림)", len(text), len(pcm) / 2 / TTS_RATE, time.perf_counter() - started)
    return _speed_up(_trim_pcm(pcm))


def _speed_up(pcm, tempo=None):
    tempo = TTS_TEMPO if tempo is None else tempo
    binary = ffmpeg_bin()
    if abs(tempo - 1.0) < 0.01 or not binary:
        return pcm
    result = subprocess.run(
        [binary, "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(TTS_RATE), "-ac", "1", "-i", "pipe:0",
         "-filter:a", f"atempo={tempo:.3f}", "-f", "s16le", "-ar", str(TTS_RATE), "-ac", "1", "pipe:1"],
        input=pcm, capture_output=True, timeout=120,
    )
    if result.returncode != 0 or len(result.stdout) < TTS_RATE // 4:
        return pcm
    return result.stdout


def voice_key(text, voice):
    """같은 말·목소리·설정이면 같은 이름(다시 만들 때 목소리를 또 사지 않으려고)."""
    raw = "|".join((TTS_MODEL, voice or "", f"{TTS_TEMPO:.3f}", TTS_INSTRUCTIONS, _one_line(text)))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def scene_voice(gpt, text, voice, cache_dir=None):
    """한 장면 목소리. cache_dir에 같은 말로 만든 것이 있으면 그대로 쓴다."""
    path = Path(cache_dir) / f"{voice_key(text, voice)}.pcm" if cache_dir else None
    if path is not None and path.exists() and path.stat().st_size >= TTS_RATE // 2:
        return path.read_bytes()
    pcm = synthesize(gpt, text, voice)
    if path is not None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".part")
            temp.write_bytes(pcm)
            temp.replace(path)
        except OSError as error:
            logger.warning("쇼츠 목소리 저장 실패: %s", error)
    return pcm


def prune_voice_cache(cache_dir, keep):
    """지금 영상에 쓰지 않는 목소리 파일을 지운다."""
    if not cache_dir or not Path(cache_dir).is_dir():
        return
    for path in Path(cache_dir).glob("*.pcm"):
        if path.stem not in keep:
            try:
                path.unlink()
            except OSError:
                pass


def voice_track(plan, gpt, voice, work, cache_dir=None, require_voice=False):
    """장면마다 목소리를 만들고 한 파일로 잇는다. 장면 길이(초)를 plan에 적는다. 목소리를 썼으면 True.

    require_voice면 목소리를 못 만들 때 소리 없는 영상 대신 오류를 낸다(편집기에서 다시 만들 때).
    """
    use_voice = gpt is not None and gpt.is_configured() and bool(voice)
    pieces = []
    if use_voice:
        try:
            for scene in plan["scenes"]:
                pieces.append(scene_voice(gpt, scene["narration"], voice, cache_dir))
        except Exception as error:
            if require_voice:
                raise ShortsError(f"AI 목소리를 만들지 못했어요({type(error).__name__}). 잠시 뒤 다시 눌러 주세요.") from error
            logger.warning("쇼츠 목소리 실패, 소리 없이 만든다: %s", error)
            use_voice, pieces = False, []
    silence = lambda seconds: b"\x00\x00" * int(TTS_RATE * seconds)
    out = bytearray()
    t = 0.0
    for index, scene in enumerate(plan["scenes"]):
        lead = 0.12 if index == 0 else 0.0
        if use_voice:
            speech = pieces[index]
            speech_sec = len(speech) / 2 / TTS_RATE
        else:
            speech = b""
            speech_sec = min(6.0, max(2.2, len(scene["narration"].replace(" ", "")) / 7.0))
        tail = SCENE_GAP + (0.45 if index == len(plan["scenes"]) - 1 else 0.0)
        scene["start"] = round(t, 3)
        scene["speech_start"] = round(t + lead, 3)
        scene["speech_end"] = round(t + lead + speech_sec, 3)
        scene["duration"] = round(lead + speech_sec + tail, 3)
        t += scene["duration"]
        out += silence(lead) + (speech or silence(speech_sec)) + silence(tail)
    # 끝 안내 카드('자세한 내용은 사이트에서') 동안은 조용히
    plan["end_card"] = round(t, 3)
    out += silence(END_CARD_SECONDS)
    t += END_CARD_SECONDS
    path = work / "voice.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(TTS_RATE)
        wav.writeframes(bytes(out))
    plan["total"] = round(t, 3)
    return path, use_voice


# ------------------------------------------------------------------ 자막 나누기

# 이 말로 끝나는 낱말 뒤는 자막을 끊기 좋은 자리(조사·연결 어미)
_BREAK_ENDINGS = (
    "면", "고", "서", "데", "며", "니까", "지만", "는데", "도", "요", "죠", "은", "는", "이", "가", "을", "를",
    "에", "로", "와", "과", "에서", "까지", "부터", "만", "처럼", "보다", "라서", "려면", "하면", "다면",
)


def _break_cost(left, right):
    if left.endswith((",", "，")):
        return -40
    cost = 0 if left.endswith(_BREAK_ENDINGS) else 28
    if re.search(r"[A-Za-z0-9]$", left) and re.match(r"[A-Za-z0-9]", right or ""):
        cost += 400  # 영어·숫자 이름(USB-A to USB-C, MX Master 3S) 중간
    return cost


def _split_sentence(words, max_chars):
    """낱말 목록을 자막 조각으로(동적 계획: 길이가 고르고, 끊기 좋은 자리에서)."""
    n = len(words)
    ideal = max_chars * 0.75
    best = [0.0] + [math.inf] * n
    back = [0] * (n + 1)
    for i in range(1, n + 1):
        for j in range(i - 1, -1, -1):
            chunk = " ".join(words[j:i])
            if len(chunk) > max_chars + 6 and i - j > 1:
                break
            cost = (len(chunk) - ideal) ** 2 / 4
            if len(chunk) > max_chars:
                cost += (len(chunk) - max_chars) * 12
            if i < n:
                cost += _break_cost(words[i - 1], words[i])
            if best[j] + cost < best[i]:
                best[i], back[i] = best[j] + cost, j
    pieces, i = [], n
    while i > 0:
        pieces.append(" ".join(words[back[i]:i]))
        i = back[i]
    return list(reversed(pieces))


def caption_chunks(narration, max_chars=CAPTION_CHARS):
    """내레이션을 화면 자막 조각으로(GPT 조각이 없을 때). 문장마다 뜻 단위로 나눈다."""
    out = []
    for sentence in re.split(r"(?<=[.!?。])\s+", narration.strip()):
        words = sentence.split()
        if not words:
            continue
        if len(sentence) <= max_chars + 3:
            out.append(sentence)
        else:
            out.extend(_split_sentence(words, max_chars))
    cleaned = [re.sub(r"[.,。，]+$", "", chunk.strip()) for chunk in out]
    return [chunk for chunk in cleaned if chunk] or [narration]


def short_lines(chunks, limit=CAPTION_CHARS + 3):
    """자막은 한 번에 한 줄(12~14자 안팎). GPT·편집기 조각이 길면 뜻 단위로 한 번 더 나눈다."""
    out = []
    for chunk in chunks:
        words = str(chunk).split()
        if len(chunk) <= limit or len(words) < 2:
            out.append(chunk)
        else:
            out.extend(_split_sentence(words, CAPTION_CHARS))
    return out


def caption_timeline(plan):
    """[(시작, 끝, 글자, 장면번호, 강조어)] — 장면의 말하는 구간을 글자 수 비율로 나눈다."""
    items = []
    for index, scene in enumerate(plan["scenes"]):
        chunks = scene.get("captions") or caption_chunks(scene["narration"])
        chunks = short_lines(chunks)
        weights = [len(_bare(c)) + 1.5 for c in chunks]
        total = sum(weights) or 1
        start, end = scene["speech_start"], scene["speech_end"]
        span = max(end - start, 0.6)
        t = start
        for chunk, weight in zip(chunks, weights):
            d = span * weight / total
            items.append([round(t, 3), round(t + d, 3), chunk, index, scene.get("emphasis", "")])
            t += d
        # 마지막 조각은 장면 끝까지 남긴다
        items[-1][1] = round(scene["start"] + scene["duration"], 3)
    return items


def srt_text(timeline):
    def stamp(seconds):
        ms = int(round(seconds * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    blocks = []
    for number, (start, end, text, _scene, _emph) in enumerate(timeline, start=1):
        blocks.append(f"{number}\n{stamp(start)} --> {stamp(end)}\n{text}\n")
    return "\n".join(blocks)


# ------------------------------------------------------------------ 그림

def _open_rgb(path):
    try:
        img = Image.open(path)
        img = ImageOps.exif_transpose(img)
        return img.convert("RGB")
    except (OSError, ValueError):
        return None


def _cover_fit(img, w, h):
    scale = max(w / img.width, h / img.height)
    size = (max(w, int(math.ceil(img.width * scale))), max(h, int(math.ceil(img.height * scale))))
    img = img.resize(size, Image.LANCZOS)
    left, top = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((left, top, left + w, top + h))


def _blurred_fill(image, darken=0.5, tint=BLACK):
    """그림을 작게 줄여 흐리게 한 화면 가득 배경(그림이 화면보다 작을 때 남는 곳)."""
    small = _cover_fit(image, WIDTH // 6, HEIGHT // 6).filter(ImageFilter.GaussianBlur(9))
    fill = small.resize((WIDTH, HEIGHT), Image.BILINEAR)
    return Image.blend(fill, Image.new("RGB", (WIDTH, HEIGHT), tint), darken)


def _fit_font(draw, lines, max_w, start, smallest, stroke=0):
    size = start
    while size > smallest:
        font = _font(size)
        if all(_text_w(draw, line, font, stroke) <= max_w for line in lines):
            return font
        size -= 4
    return _font(smallest)


def _pill(text, font, fill, fg=WHITE, pad_x=26, pad_y=12):
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    w = _text_w(probe, text, font)
    ascent, descent = font.getmetrics()
    h = ascent + descent
    img = Image.new("RGBA", (w + pad_x * 2, h + pad_y * 2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((0, 0, img.width - 1, img.height - 1), radius=img.height // 2, fill=fill + (240,) if len(fill) == 3 else fill)
    draw.text((pad_x, pad_y), text, font=font, fill=fg + (255,))
    return img


def is_diagram(image):
    """흰 바탕에 글자·선이 많은 도식(표·그래프·설명 그림)인지. 이런 그림은 자르지 않고 통째로 보여 준다."""
    small = image.convert("L").resize((96, 96), Image.BILINEAR)
    pixels = list(small.getdata()) if not hasattr(small, "get_flattened_data") else list(small.get_flattened_data())
    bright = sum(1 for value in pixels if value >= 232) / len(pixels)
    return bright >= 0.42


def needs_contain(image):
    """화면 가득 자르면 안 되는 그림: 도식이거나, 세로 화면에 넣으면 대부분 잘리는 아주 넓은 그림."""
    ratio = image.width / max(1, image.height)
    return is_diagram(image) or ratio > 2.1


@dataclass
class Layout:
    """글자·그림 자리(1080×1920). 진행자가 나오면 자막을 진행자 머리 위로 올린다."""
    caption_center: int = 1235      # 자막 한가운데. 유튜브 아래 가림 영역(약 1500px 아래)보다 위
    contain_center: int = 700       # 자르지 않는 그림(도식)의 한가운데(자막 위, 아래 그늘에 덜 걸리게)
    contain_max_h: int = 900
    card_top: int = 560             # 글자 카드(사진 없는 장면)의 'POINT' 줄 위치
    presenter_h: int = 0            # 진행자 영상 높이(0이면 진행자 없음)
    presenter_x: int = 0
    presenter_y: int = 0


def layout_for(presenter):
    if not presenter:
        return Layout()
    height = PRESENTER_H
    return Layout(caption_center=PRESENTER_CAPTION_CENTER, contain_center=470, contain_max_h=560, card_top=300,
                  presenter_h=height, presenter_x=PRESENTER_X, presenter_y=HEIGHT - height)


def contain_frame(image, layout):
    """그림 전체가 보이게 폭에 맞춰 넣고, 남는 곳은 그 그림을 흐리게 깔아 채운 화면 한 장."""
    pad = 40
    scale = min((WIDTH - pad * 2) / image.width, layout.contain_max_h / image.height, 2.2)
    fitted = image.resize((max(1, int(image.width * scale)), max(1, int(image.height * scale))), Image.LANCZOS)
    card = _blurred_fill(image, darken=0.55)
    top = int(min(max(layout.contain_center - fitted.height / 2, 200), HEIGHT - fitted.height - 40))
    card.paste(fitted, ((WIDTH - fitted.width) // 2, top))
    return card


class Motion:
    """사진 한 장을 화면 가득(1080×1920) 천천히 움직인다(Ken Burns). 원본에서 바로 잘라 키워 기억을 덜 쓴다.

    넓은 사진은 옆으로 훑고, 길쭉한 세로 사진은 위아래로 훑고, 그 사이는 천천히 다가가거나 물러난다.
    도식처럼 자르면 안 되는 그림은 contain_frame으로 통째로 넣고 4%만 다가간다.
    """

    def __init__(self, image, pattern, contain=False, layout=None, gentle=False):
        self.pattern = pattern
        if contain:
            self.image = contain_frame(image, layout or Layout())
            self.mode = "gentle"
        elif gentle:  # 이미 화면 크기로 만든 카드(글자 카드)
            self.image = image
            self.mode = "gentle"
        else:
            self.image = image
            ratio = image.width / max(1, image.height)
            self.mode = "hpan" if ratio > 0.8 else ("vpan" if ratio < 0.5 else "zoom")

    def box(self, progress):
        p = progress * progress * (3 - 2 * progress)  # 부드럽게 시작·끝
        W, H = self.image.size
        aspect = WIDTH / HEIGHT
        forward = self.pattern % 2 == 0
        if self.mode == "gentle":
            z, cx, cy = 1.0 + 0.04 * p, 0.5, 0.5
            vis_w, vis_h = W / z, H / z
        elif self.mode == "hpan":
            z = 1.04 + 0.04 * p
            vis_h = H / z
            vis_w = vis_h * aspect
            span = 0.55  # 쓸 수 있는 좌우 거리의 이만큼만 움직인다
            cx = 0.5 + (span / 2) * ((2 * p - 1) if forward else (1 - 2 * p))
            cy = 0.5
        elif self.mode == "vpan":
            z = 1.03
            vis_w = W / z
            vis_h = vis_w / aspect
            cx = 0.5
            cy = 0.5 + 0.38 * ((2 * p - 1) if forward else (1 - 2 * p))
        else:
            kind = self.pattern % 3
            z = (1.0 + 0.11 * p) if kind == 0 else ((1.11 - 0.11 * p) if kind == 1 else 1.05 + 0.04 * p)
            cover = min(W / aspect, H)  # 화면 비율로 가장 크게 볼 때의 높이
            vis_h = cover / z
            vis_w = vis_h * aspect
            cx = 0.5 + (0.04 * (p - 0.5) if kind == 2 else 0.0)
            cy = 0.47
        vis_w, vis_h = min(vis_w, W), min(vis_h, H)
        left = min(max(cx * W - vis_w / 2, 0.0), W - vis_w)
        top = min(max(cy * H - vis_h / 2, 0.0), H - vis_h)
        return left, top, left + vis_w, top + vis_h

    def frame(self, progress):
        # 소수점 상자로 잘라 바로 키운다: affine transform보다 빠르고 계단 현상이 적다.
        return self.image.resize((WIDTH, HEIGHT), Image.BILINEAR, box=self.box(progress))


def text_card(label, index, total, brand, top=560):
    """사진이 없는 장면(편집기에서 '글자 카드'): 화면 가득 이름표를 크게 쓴 카드."""
    w, h = WIDTH, HEIGHT
    dark = tuple(max(0, int(c * 0.22)) for c in brand.accent)
    card = Image.new("RGB", (w, h), dark)
    draw = ImageDraw.Draw(card)
    for y in range(0, h, 2):  # 위는 브랜드 색, 아래는 어둡게
        t = y / h
        color = tuple(int(a * max(0.0, 0.8 - t) + b * min(1.0, 0.2 + t)) for a, b in zip(brand.accent, dark))
        draw.rectangle((0, y, w, y + 1), fill=color)
    big = _font(420)
    number = f"{index + 1:02d}"
    nw = _text_w(draw, number, big)
    draw.text((w - nw - 30, 1380), number, font=big, fill=tuple(min(255, c + 22) for c in dark))
    small = _font(44)
    draw.text((84, top), f"POINT {index + 1:02d} / {total:02d}", font=small, fill=brand.highlight)
    draw.rectangle((84, top + 68, 200, top + 77), fill=brand.highlight)
    lines = _wrap_words(draw, label, _font(130), w - 168)[:2]
    font = _fit_font(draw, lines, w - 168, 140, 80)
    y = top + 130
    for line in lines:
        draw.text((84, y), line, font=font, fill=WHITE)
        y += font.getmetrics()[0] + font.getmetrics()[1] + 12
    return card


def _vertical_mask(stops):
    """세로 그라데이션 마스크(검게 덮을 정도). stops: [(y, 0~255), ...]."""
    column = Image.new("L", (1, HEIGHT))
    stops = sorted(stops)
    for y in range(HEIGHT):
        value = 0
        for (y0, a0), (y1, a1) in zip(stops, stops[1:]):
            if y0 <= y <= y1:
                value = a0 + (a1 - a0) * ((y - y0) / max(1, y1 - y0))
                break
        column.putpixel((0, y), int(max(0, min(255, value))))
    return column.resize((WIDTH, HEIGHT))


def _scaled_alpha(img, factor):
    if factor >= 0.999:
        return img
    alpha = img.getchannel("A").point(lambda v: int(v * factor))
    faded = img.copy()
    faded.putalpha(alpha)
    return faded


def caption_image(text, emphasis, brand):
    """자막 한 조각: 되도록 한 줄로 크게(글자 수에 맞춰 줄이고), 그래도 길면 두 줄."""
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    stroke = 9
    size = CAPTION_FONT_MAX
    while size >= CAPTION_FONT_ONE_LINE_MIN:
        font = _font(size)
        if _text_w(probe, text, font, stroke) <= CAPTION_MAX_W:
            return _rich_lines_image([text], font, emphasis, WHITE, brand.highlight, stroke, 12, WIDTH)
        size -= 4
    font = _font(CAPTION_FONT_TWO_LINES)
    lines = _wrap_words(probe, text, font, CAPTION_MAX_W, stroke)[:2]
    font = _fit_font(probe, lines, CAPTION_MAX_W, CAPTION_FONT_TWO_LINES, 56, stroke)
    return _rich_lines_image(lines, font, emphasis, WHITE, brand.highlight, stroke, 12, WIDTH)


def hook_image(plan, brand):
    lines = [line for line in plan.get("headline") or [] if line][:2]
    if not lines:
        return None
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    stroke = 7
    font = _fit_font(probe, lines, WIDTH - 110, 120, 72, stroke)
    return _rich_lines_image(lines, font, plan.get("highlight", ""), WHITE, brand.highlight, stroke, 16, WIDTH)


def corner_mark(brand):
    """왼쪽 위에 아주 흐린 사이트 이름(워터마크)."""
    text = "".join(part for part, _color in brand.wordmark) or brand.domain
    font = _font(30)
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    img = Image.new("RGBA", (_text_w(probe, text, font) + 8, 48), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((2, 4), text, font=font, fill=(255, 255, 255, 120), stroke_width=1, stroke_fill=(0, 0, 0, 90))
    return img


def end_card(base, brand):
    """마지막 1.5초: '자세한 내용은 사이트에서'. base는 마지막 장면 그림."""
    card = Image.blend(base.filter(ImageFilter.GaussianBlur(18)), Image.new("RGB", (WIDTH, HEIGHT), BLACK), 0.62)
    draw = ImageDraw.Draw(card)
    mark = _font(70)
    total_w = sum(_text_w(draw, text, mark) for text, _ in brand.wordmark)
    x = (WIDTH - total_w) / 2
    for text, color in brand.wordmark:
        draw.text((x, 700), text, font=mark, fill=color)
        x += _text_w(draw, text, mark)
    lead = _font(62)
    line = "자세한 내용은"
    draw.text(((WIDTH - _text_w(draw, line, lead, 5)) / 2, 850), line, font=lead, fill=WHITE, stroke_width=5, stroke_fill=BLACK)
    domain = _font(84)
    draw.text(((WIDTH - _text_w(draw, brand.domain, domain, 6)) / 2, 950), brand.domain, font=domain,
              fill=brand.highlight, stroke_width=6, stroke_fill=BLACK)
    draw.rounded_rectangle(((WIDTH - 140) / 2, 1090, (WIDTH + 140) / 2, 1100), radius=5, fill=brand.accent)
    return card


class Renderer:
    """v3 화면: 사진이 화면을 가득 채우고 천천히 움직인다. 글자는 첫 2.5초 제목과 말에 맞춘 자막 한 줄뿐.

    오른쪽 위에 사진 출처(AI 생성 이미지 등)를 작게, 왼쪽 위에 흐린 사이트 이름, 끝에 1.5초 안내 카드.
    진행자 영상은 ffmpeg에서 겹치므로(encode) 여기서는 자막 자리만 진행자 위로 옮긴다.
    """

    def __init__(self, source, brand, plan, timeline, layout=None):
        self.source, self.brand, self.plan, self.timeline = source, brand, plan, timeline
        self.layout = layout or Layout()
        # source.pictures와 같은 순서(장면의 사진 번호가 가리키는 자리). 열지 못한 사진은 None.
        self.images = [(_open_rgb(pic.path), pic) for pic in source.pictures]
        if not any(img is not None for img, _ in self.images) and brand.fallback_image:
            img = _open_rgb(brand.fallback_image)
            if img is not None:
                self.images = [(img, Picture(brand.fallback_image))]
        self.cards = not any(img is not None for img, _ in self.images)  # 사진이 하나도 없으면 장면마다 글자 카드
        self.motions = []
        self.credits = []
        credit_font = _font(26)
        total = len(plan["scenes"])
        contain = {}
        for index, scene in enumerate(plan["scenes"]):
            key = scene.get("picture")
            key = key % len(self.images) if isinstance(key, int) and key >= 0 and self.images else -1
            if self.cards or key < 0 or self.images[key][0] is None:
                img, pic = text_card(scene["label"], index, total, brand, top=self.layout.card_top), Picture("")
                self.motions.append(Motion(img, 0, gentle=True))
            else:
                img, pic = self.images[key]
                if key not in contain:
                    contain[key] = needs_contain(img)
                self.motions.append(Motion(img, index, contain=contain[key], layout=self.layout))
            self.credits.append(_pill(pic.credit, credit_font, (0, 0, 0, 120), pad_x=14, pad_y=6) if pic.credit else None)
        self.captions = [(start, end, caption_image(text, emphasis, brand)) for start, end, text, _i, emphasis in timeline]
        self.hook = hook_image(plan, brand)
        self.mark = corner_mark(brand)
        self.black = Image.new("RGB", (WIDTH, HEIGHT), BLACK)
        center = self.layout.caption_center
        # 자막 둘레와 화면 아래(유튜브 제목 자리)를 살짝 어둡게, 위는 제목이 뜰 때만 어둡게
        self.shade = _vertical_mask([(0, 70), (240, 0), (center - 330, 0), (center - 120, 70), (center + 140, 110),
                                     (HEIGHT, 150)])
        self.hook_shade = _vertical_mask([(0, 190), (640, 120), (900, 0), (HEIGHT, 0)])
        self.end_start = float(plan.get("end_card") or 0) or None
        self._end = None

    def _scene_at(self, t):
        for index, scene in enumerate(self.plan["scenes"]):
            if t < scene["start"] + scene["duration"] or index == len(self.plan["scenes"]) - 1:
                return index
        return len(self.plan["scenes"]) - 1

    def _picture(self, index, t):
        scene = self.plan["scenes"][index]
        progress = min(1.0, max(0.0, (t - scene["start"]) / max(scene["duration"], 0.1)))
        return self.motions[index].frame(progress)

    def _end_card(self):
        if self._end is None:
            last = len(self.plan["scenes"]) - 1
            self._end = end_card(self.motions[last].frame(1.0), self.brand)
        return self._end

    def frame(self, n, with_caption=True):
        t = n / FPS
        if self.end_start is not None and t >= self.end_start:
            last = len(self.plan["scenes"]) - 1
            fade = min(1.0, (t - self.end_start) / 0.25)
            card = self._end_card()
            return card if fade >= 1.0 else Image.blend(self._picture(last, t), card, fade)
        index = self._scene_at(t)
        scene = self.plan["scenes"][index]
        frame = self._picture(index, t)
        since = t - scene["start"]
        if index > 0 and since < CROSSFADE_FRAMES / FPS:
            prev = self._picture(index - 1, scene["start"] - 0.001)
            frame = Image.blend(prev, frame, min(1.0, since * FPS / CROSSFADE_FRAMES))
        frame.paste(self.black, (0, 0), self.shade)
        if self.hook is not None and t < HOOK_SECONDS:
            fade = min(1.0, (HOOK_SECONDS - t) / HOOK_FADE)
            shade = self.hook_shade if fade >= 0.999 else self.hook_shade.point(lambda v: int(v * fade))
            frame.paste(self.black, (0, 0), shade)
            hook = _scaled_alpha(self.hook, fade)
            frame.paste(hook, (0, HOOK_TOP), hook)
        frame.paste(self.mark, (40, CORNER_Y), self.mark)
        credit = self.credits[index]
        if credit is not None:
            frame.paste(credit, (WIDTH - credit.width - 36, CORNER_Y), credit)
        if with_caption:
            for start, end, img in self.captions:
                if start <= t < end:
                    k = (t - start) * FPS
                    if k < POP_FRAMES:
                        scale = 0.88 + 0.12 * (k / POP_FRAMES)
                        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.BILINEAR)
                    x = (WIDTH - img.width) // 2
                    frame.paste(img, (x, self.layout.caption_center - img.height // 2), img)
                    break
        return frame

    def cover(self):
        """표지(썸네일): 첫 장면 사진 + 제목 크게."""
        frame = self.motions[0].frame(0.0)
        frame.paste(self.black, (0, 0), self.shade)
        if self.hook is not None:
            frame.paste(self.black, (0, 0), self.hook_shade)
            frame.paste(self.hook, (0, HOOK_TOP), self.hook)
        credit = self.credits[0]
        if credit is not None:
            frame.paste(credit, (WIDTH - credit.width - 36, CORNER_Y), credit)
        return frame


# ------------------------------------------------------------------ ffmpeg

def ffmpeg_bin():
    for candidate in (shutil.which("ffmpeg"), "/usr/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/opt/homebrew/bin/ffmpeg"):
        if candidate and os.path.exists(candidate):
            return candidate
    return None


def pick_bgm(media_root, key):
    folder = Path(media_root) / "shorts_bgm"
    if not folder.is_dir():
        return None
    files = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".mp3", ".m4a", ".wav", ".aac", ".ogg"))
    if not files:
        return None
    digest = int(hashlib.sha1(str(key).encode()).hexdigest(), 16)
    return files[digest % len(files)]


def presenter_filter(index, layout, until):
    """진행자 영상(초록 바탕)에서 바탕을 빼고 화면 아래쪽에 겹치는 ffmpeg 필터. 끝 안내 카드 때는 숨긴다."""
    enable = f":enable='lt(t,{until:.3f})'" if until else ""
    return (
        # 세로(9:16)가 아니게 오면 가운데를 세로로 잘라 쓴다
        f"[{index}:v]fps={FPS},crop=w='min(iw,ih*9/16)':h=ih,chromakey=0x00FF00:0.17:0.07,despill=type=green,"
        f"scale=-2:{layout.presenter_h},format=yuva420p[pk];"
        f"[0:v][pk]overlay={layout.presenter_x}:{layout.presenter_y}:eof_action=pass{enable}[v];"
    )


def encode(renderer, voice_path, total, out_path, bgm=None, has_voice=True, presenter=None):
    binary = ffmpeg_bin()
    if not binary:
        raise ShortsError("서버에 ffmpeg가 없어요.")
    frames = int(math.ceil(total * FPS))
    cmd = [binary, "-hide_banner", "-loglevel", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "-",
           "-i", str(voice_path)]
    video_map, video_filter = "0:v", ""
    if presenter:
        cmd += ["-i", str(presenter)]
        video_filter = presenter_filter(2, renderer.layout, renderer.end_start)
        video_map = "[v]"
    bgm_index = 3 if presenter else 2
    if bgm:
        fade_at = max(0.0, total - 1.8)
        cmd += ["-stream_loop", "-1", "-i", str(bgm)]
        audio = (
            "[1:a]aresample=48000,asplit=2[v1][v2];"
            f"[{bgm_index}:a]aresample=48000,volume=0.22,afade=t=out:st={fade_at:.2f}:d=1.8[b];"
            "[b][v1]sidechaincompress=threshold=0.015:ratio=12:attack=20:release=400[bd];"
            "[v2][bd]amix=inputs=2:duration=first:dropout_transition=0,"
            "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]"
        )
    elif has_voice:
        audio = "[1:a]aresample=48000,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]"
    else:
        audio = "[1:a]aresample=48000[a]"
    cmd += ["-filter_complex", video_filter + audio, "-map", video_map, "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-threads", "2",
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-t", f"{total:.3f}",
            "-movflags", "+faststart", str(out_path)]
    with tempfile.TemporaryFile() as errors:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errors)
        try:
            for n in range(frames):
                proc.stdin.write(renderer.frame(n).tobytes())
            proc.stdin.close()
            code = proc.wait(timeout=900)
        except (BrokenPipeError, OSError):
            proc.kill()
            proc.wait()
            code = proc.returncode or 1
        except Exception:
            proc.kill()
            proc.wait()
            raise
        if code != 0:
            errors.seek(0)
            raise ShortsError("ffmpeg 오류: " + errors.read().decode("utf-8", "replace")[-1500:])


# ------------------------------------------------------------------ 바깥에서 부르는 함수

def _presenter_clip(presenter, voice_path, total, work, cache_dir):
    """(진행자 영상 PresenterClip 또는 None, info에 남길 dict). 실패해도 쇼츠는 진행자 없이 만든다."""
    from . import shorts_presenter

    if presenter is False:
        return None, {"used": False, "reason": "이번 영상은 진행자 없이"}
    if presenter is None:
        presenter, reason = shorts_presenter.from_env()
        if presenter is None:
            return None, {"used": False, "reason": reason}
    try:
        clip = shorts_presenter.make_clip(presenter, voice_path, total, work, cache_dir=cache_dir)
    except Exception as error:  # 진행자가 안 돼도 영상은 만든다.
        message = str(error) or type(error).__name__
        logger.warning("쇼츠 진행자 실패, 진행자 없이 만든다: %s", message[:300])
        return None, {"used": False, "provider": getattr(presenter, "name", ""), "reason": message[:300]}
    return clip, {"used": True, "provider": clip.provider, "avatar": clip.avatar, "seconds": clip.seconds,
                  "cost_usd": clip.cost_usd, "cached": clip.cached}


def make_video(source, brand, media_root, gpt=None, out_dir=None, use_bgm=True, plan=None, cache_dir=None,
               presenter=None):
    """쇼츠 한 편을 만든다.

    결과 dict: video·cover·srt(media 기준 경로), plan(장면·시간), method(gpt|script|fallback|edited),
    voice(목소리 이름, 없으면 ""), duration(초), youtube(제목·설명·해시태그), pictures(쓴 사진 목록),
    seconds(만드는 데 걸린 시간).
    plan을 주면(편집기에서 고친 대본) 대본을 새로 쓰지 않고 그대로 만든다. 사진 번호는 source.pictures 기준.
    cache_dir를 주면 장면 목소리를 거기에 두고, 말이 같은 장면은 다음에 다시 쓴다.
    out_dir를 주면 그 폴더에 파일을 두고 경로도 그 폴더 기준으로 돌려준다(시험용).
    presenter: None이면 환경 변수대로(shorts_presenter.from_env), False면 진행자 없이, 진행자 객체면 그걸로.
    진행자는 목소리가 있을 때만 나온다. 결과 presenter에 썼는지·이유·추정 비용을 남긴다.
    """
    started = time.monotonic()
    if not has_korean_font():
        raise ShortsError("서버에 한글 글꼴이 없어요.")
    media_root = Path(media_root)
    stages = {}
    tick = time.monotonic()
    if plan is not None:
        plan, method = edited_plan(plan, source), "edited"
    else:
        source.pictures = usable_pictures(source.pictures)
        plan, method = make_plan(source, brand, gpt)
    stages["plan"] = round(time.monotonic() - tick, 1)
    root = Path(out_dir) if out_dir else media_root
    video_dir = root / "shorts"
    cover_dir = root / "shorts_covers"
    for folder in (video_dir, cover_dir):
        folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"shorts_{source.key}_{stamp}"
    video_path, cover_path, srt_path = video_dir / f"{name}.mp4", cover_dir / f"{name}.jpg", video_dir / f"{name}.srt"
    work = Path(tempfile.mkdtemp(prefix=f"shorts_{source.key}_"))
    try:
        tick = time.monotonic()
        voice_path, has_voice = voice_track(plan, gpt, brand.voice, work, cache_dir=cache_dir,
                                            require_voice=method == "edited")
        stages["voice"] = round(time.monotonic() - tick, 1)
        tick = time.monotonic()
        if has_voice:
            clip, presenter_info = _presenter_clip(presenter, voice_path, plan["total"], work, cache_dir)
        else:
            clip, presenter_info = None, {"used": False, "reason": "목소리가 없어 진행자 없이"}
        stages["presenter"] = round(time.monotonic() - tick, 1)
        tick = time.monotonic()
        timeline = caption_timeline(plan)
        renderer = Renderer(source, brand, plan, timeline, layout=layout_for(clip))
        renderer.cover().resize(COVER_SIZE, Image.LANCZOS).save(cover_path, quality=90)
        bgm = pick_bgm(media_root, source.key) if use_bgm else None
        encode(renderer, voice_path, plan["total"], video_path, bgm=bgm, has_voice=has_voice,
               presenter=clip.path if clip else None)
        srt_path.write_text(srt_text(timeline), encoding="utf-8")
        stages["render"] = round(time.monotonic() - tick, 1)
    except Exception:
        for path in (video_path, cover_path, srt_path):
            try:
                path.unlink()
            except OSError:
                pass
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if has_voice:
        prune_voice_cache(cache_dir, {voice_key(scene["narration"], brand.voice) for scene in plan["scenes"]})
    youtube = dict(plan["youtube"])
    tags = youtube.get("hashtags") or []
    if "#Shorts" not in tags:
        tags = tags + ["#Shorts"]
    youtube["hashtags"] = tags
    lines = [youtube.get("description", "")]
    if source.url:
        lines.append(f"전체 글: {source.url}")
    used = {scene.get("picture") for scene in plan["scenes"]}
    credits = sorted({pic.credit for index, pic in enumerate(source.pictures) if pic.credit and index in used})
    if credits:
        lines.append("사진: " + ", ".join(credits))
    lines.append(" ".join(tags))
    youtube["text"] = "\n\n".join(line for line in lines if line)
    return {
        "engine": ENGINE_VERSION,
        "video": video_path.relative_to(root).as_posix(),
        "cover": cover_path.relative_to(root).as_posix(),
        "srt": srt_path.relative_to(root).as_posix(),
        "plan": plan,
        "method": method,
        "voice": brand.voice if has_voice else "",
        "music": bgm.name if bgm else "",
        "duration": plan["total"],
        "youtube": youtube,
        "pictures": [{"path": pic.path, "caption": pic.caption, "credit": pic.credit} for pic in source.pictures],
        "seconds": round(time.monotonic() - started, 1),
        "stages": stages,
        "presenter": presenter_info,
        "look": "v3",
    }
