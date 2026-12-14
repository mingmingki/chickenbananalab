"""자동글의 글 형식·제목·말투(이모지)를 정한다. abchickend.com과 abchickendblog.com이 같은 파일을 쓴다.

2026-12-14 점검:
- abchickend.com은 애드센스에서 '가치가 별로 없는 콘텐츠'로 거절됐다. 최근 8일 자동글 55개 중
  41개 제목이 "~확인할 기준", "점검 순서", "검증 기준", "~하는 법"으로 끝났고, 본문도 모두
  체크리스트형이었다. 한 글씩 보면 괜찮아도 사이트 전체가 같은 틀로 찍어 낸 글처럼 보인다.
- 사용자 요청: "최대한 사람이 쓴 것처럼, 중간중간 귀여운 이모지도".

이 모듈이 하는 일:
1. 글 형식을 여섯 가지 가운데 주제에 맞게 고르되, 최근 글에서 쓴 형식은 피한다.
2. 최근 제목에서 자주 쓴 끝맺음을 찾아 이번 제목에는 못 쓰게 하고, 그래도 나오면 제목만 다시 받는다.
3. 사람이 쓴 것 같은 말투와 이모지 규칙을 주고, 이모지가 넘치거나 제목·표·링크에 들어가면 걷어 낸다.
지어낸 경험("직접 가 보니")은 여기서도 허락하지 않는다. 말투만 사람처럼 쓴다.
"""

import json
import logging
import random
import re

from django.conf import settings

logger = logging.getLogger(__name__)


def profile():
    """construction(abchickend.com) 또는 lifestyle(abchickendblog.com)."""
    value = str(getattr(settings, "POST_VOICE_PROFILE", "") or "").strip()
    if value:
        return value
    return "lifestyle" if "abchickendblog" in str(getattr(settings, "SITE_DOMAIN", "")) else "construction"


# ---------------------------------------------------------------------------
# 1. 글 형식

FORMAT_NOTE_PREFIX = "글 형식: "

ARTICLE_FORMATS = {
    "사례형": (
        "구체적인 상황 하나를 처음부터 끝까지 따라가며 설명한다. \"예를 들어 ~라면\"처럼 예시 상황임이 드러나게 쓰고, "
        "그 상황에서 무엇을 보고 어떻게 판단하는지 장면마다 짚는다. 상황 속 이름·수치는 예시값임을 밝힌다."
    ),
    "계산형": (
        "숫자로 직접 따져 본다. 가정값(면적, 단가, 기간, 금액 등)을 먼저 밝히고, 계산 과정을 단계별로 보여 준 뒤 "
        "결과가 무엇을 뜻하는지 해석한다. 조건이 바뀌면 결과가 어떻게 달라지는지도 한 번 더 계산한다."
    ),
    "비교형": (
        "선택지 2~4개를 <table class=\"info-table\"> 표 하나로 비교하고, 표 아래에서 '이럴 땐 A, 저럴 땐 B'처럼 "
        "상황별로 무엇을 고를지 의견을 분명히 말한다. 표에 확인되지 않은 값은 넣지 않는다."
    ),
    "따라하기형": (
        "처음 하는 사람이 그대로 따라 할 수 있게 단계별로 쓴다. 프로그램이면 메뉴 경로(예: 관리 탭 > 프로젝트 단위)·"
        "설정값·명령까지 적고, 단계마다 '여기서 자주 막히는 부분'을 한두 문장 붙인다."
    ),
    "문제해결형": (
        "독자가 겪는 증상에서 시작한다. 소제목을 증상이나 상황으로 나누고, 각각 원인 → 바로 해 볼 일 → 그래도 안 될 때 "
        "순서로 쓴다. 흔한 실수와 그 결과를 구체적으로 적는다."
    ),
    "문답형": (
        "이 주제로 사람들이 실제로 묻는 질문 5~7개를 소제목으로 삼아 각각 바로 답한다. 첫 문장에 답을 먼저 쓰고, "
        "그다음 이유와 예시를 붙인다. 질문은 검색창에 치는 말투로 쓴다."
    ),
}

# 기사에 의견을 더하는 해설 글은 아래 형식 가운데서 고른다.
COMMENTARY_FORMATS = ("의견형", "계산형", "비교형")
ARTICLE_FORMATS["의견형"] = (
    "소식의 핵심 사실은 앞에서 짧게 정리하고, 분량 대부분을 '그래서 이걸 어떻게 봐야 하나'에 쓴다. "
    "근거를 붙인 의견을 분명하게 말하고(\"개인적으로는 ~가 관건이라고 봐요\"), 반대 시각이나 한계도 한 번 짚는다."
)

# 주제문에 이런 말이 있으면 그 형식을 더 자주 고른다.
FORMAT_HINTS = (
    ("비교형", re.compile(r"비교|차이|vs|VS|고르|선택|추천|어느|뭐가 나")),
    ("계산형", re.compile(r"계산|비용|금액|단가|가격|요금|얼마|수수료|이자|세금|공제|수익|원가|견적")),
    ("문제해결형", re.compile(r"오류|에러|안 될|안될|문제|해결|원인|깨짐|느려|실패|막힐")),
    ("따라하기형", re.compile(r"방법|만들기|설정|설치|사용법|하는 법|순서|단축키|작성")),
    ("사례형", re.compile(r"현장|상황|사례|경우|여행|코스|동선|맛집")),
)


def recent_formats(limit=6):
    """최근 자동글 검토 메모에 적힌 글 형식(최근 것부터)."""
    try:
        from .models import Post

        notes = (
            Post.objects.exclude(ai_review_note="")
            .order_by("-created_at")
            .values_list("ai_review_note", flat=True)[: limit * 3]
        )
    except Exception:
        return []
    found = []
    for note in notes:
        match = re.search(re.escape(FORMAT_NOTE_PREFIX) + r"(\S+)", note or "")
        if match and match.group(1) in ARTICLE_FORMATS:
            found.append(match.group(1))
        if len(found) >= limit:
            break
    return found


def pick_format(topic, commentary=False, recent=None, rng=None):
    rng = rng or random
    choices = list(COMMENTARY_FORMATS) if commentary else [name for name in ARTICLE_FORMATS if name != "의견형"]
    recent = list(recent if recent is not None else recent_formats())
    # 바로 앞 두 글의 형식은 피한다(고를 게 남을 때만).
    fresh = [name for name in choices if name not in recent[:2]] or choices
    weights = []
    for name in fresh:
        weight = 1.0
        for hinted, pattern in FORMAT_HINTS:
            if hinted == name and pattern.search(str(topic or "")):
                weight += 2.0
        # 최근 여섯 글에 많이 나온 형식은 덜 고른다.
        weight /= 1 + recent.count(name)
        weights.append(weight)
    return rng.choices(fresh, weights=weights, k=1)[0]


def format_block(name):
    return f"""
이번 글 형식: {name}
- {ARTICLE_FORMATS[name]}
- 이 형식이 아래의 다른 구성 지시(도입 방식, 소제목 흐름)와 겹치면 이 형식을 따른다.
- 모든 글을 체크리스트로 끝내지 않는다. 체크 목록은 이 형식에 꼭 필요할 때만 쓴다.
""".strip()


# ---------------------------------------------------------------------------
# 2. 제목

# (보여 줄 이름, 찾는 식). 2026-12-14 abchickend.com 최근 제목에서 되풀이된 끝맺음.
TITLE_PATTERNS = (
    ("~확인할 기준/점/것", re.compile(r"확인할[^,]{0,15}?(기준|점|것|조건|사항|부분)")),
    ("~점검 순서/기준/법", re.compile(r"점검\s*(순서|기준|법|하는 법|포인트|사항|방법)")),
    ("~검증 기준/순서/법", re.compile(r"검증\s*(기준|순서|법|하는 법|방법|체크리스트)")),
    ("~기준과 순서/절차", re.compile(r"기준과\s*(순서|절차|방법)")),
    ("~하는 법/순서/방법", re.compile(r"는\s*(법|순서|방법)(?=$|[,\s?!.])")),
    ("체크리스트", re.compile(r"체크리스트")),
    ("어떻게 ~할까/봐야 할까", re.compile(r"어떻게.{0,25}(까|나)\s*\??$")),
    ("~전(에) 확인/점검/검토", re.compile(r"전(에)?[,\s]\s*.{0,25}(확인|점검|검토|검증)|(확인|점검|검토|검증).{0,6}전\s*$")),
    ("~기준(으로 끝남)", re.compile(r"기준[은는이]?\s*[?!.]?$")),
    ("~따져야/봐야/챙겨야 할", re.compile(r"(따져야|봐야|살펴야|챙겨야|살필)\s*(할|것)")),
    ("~확인(하는) 법/순서", re.compile(r"확인(하는)?\s*(법|순서|방법)")),
    ("~검토법/검토 기준", re.compile(r"검토\s*(법|기준|순서|방법|포인트|사항)")),
)
TITLE_WINDOW = 20
TITLE_REPEAT_LIMIT = 2


def recent_titles(limit=TITLE_WINDOW, exclude_pk=None):
    """최근 글 제목(초안 포함, 최근 것부터). 자동글이 어떤 틀로 쏠리는지 보려는 것이다."""
    try:
        from .models import Post

        queryset = Post.objects.order_by("-created_at")
        if exclude_pk:
            queryset = queryset.exclude(pk=exclude_pk)
        return [title for title in queryset.values_list("title", flat=True)[:limit] if title]
    except Exception:
        return []


def title_shapes(title):
    return [label for label, pattern in TITLE_PATTERNS if pattern.search(str(title or ""))]


def overused_shapes(titles, limit=TITLE_REPEAT_LIMIT):
    """최근 제목에서 limit번 이상 나온 끝맺음."""
    counts = {}
    for title in titles:
        for label in title_shapes(title):
            counts[label] = counts.get(label, 0) + 1
    return [label for label, _pattern in TITLE_PATTERNS if counts.get(label, 0) >= limit]


def title_block(titles):
    banned = overused_shapes(titles)
    lines = ["제목 규칙:"]
    if titles:
        lines.append("- 이 사이트 최근 글 제목(이것들과 같은 틀로 쓰지 마라):")
        lines += [f"  · {title}" for title in titles[:12]]
    if banned:
        lines.append("- 최근 제목에 너무 많이 쓴 꼴이라 이번 제목에는 쓰지 마라: " + ", ".join(banned))
        lines.append("- 위 세부 제목이 이런 꼴이면 같은 뜻을 다른 꼴로 바꿔라.")
    lines += [
        "- 제목 꼴을 돌려 가며 쓴다: 결론을 먼저 말하는 제목, 숫자가 든 제목, 독자의 질문 그대로인 제목, "
        "두 가지를 견주는 제목, 상황을 그리는 제목.",
        "- 블로그 제목답게 쓴다. \"~해야 한다\", \"~이다\"처럼 보고서·기사체 평서문으로 끝내지 않는다.",
        "- 제목에는 이모지를 넣지 않는다.",
    ]
    return "\n".join(lines)


def topic_shape_rule(titles):
    """주제 추천 단계의 주제문 꼴 규칙. 주제문이 곧 글 제목의 바탕이 된다."""
    banned = overused_shapes(list(titles)[:40], limit=3)
    rule = (
        "- 주제문 꼴을 섞는다: 결론을 먼저 말하는 꼴, 숫자가 든 꼴, 독자 질문 그대로인 꼴, 두 가지를 견주는 꼴, "
        "상황을 그리는 꼴. 같은 끝맺음을 두 번 넘게 쓰지 않는다."
    )
    if banned:
        rule += " 이미 있는 글에 너무 많아 쓰지 말 꼴: " + ", ".join(banned) + "."
    return rule


def title_rewrite_prompt(title, keyword, banned, titles, headings=()):
    recent = "\n".join(f"- {item}" for item in titles[:12]) or "- 없음"
    if headings:
        body_line = "이 글의 소제목:\n" + "\n".join(f"- {item}" for item in headings[:10]) + "\n"
        number_rule = "- 숫자(단계 수, 개수, 금액)는 위 소제목에 그대로 나온 것만 쓴다. 없으면 숫자를 넣지 않는다."
    else:
        body_line = "아직 본문을 쓰기 전이다. 이 제목에 맞춰 본문을 쓴다.\n"
        number_rule = "- 지금 제목에 없는 숫자(단계 수, 개수, 금액, 연도)를 새로 넣지 않는다."
    return f"""
블로그 글 제목을 고쳐라. 지금 제목이 이 사이트에서 너무 자주 쓴 꼴({", ".join(banned)})로 끝난다.

지금 제목: {title}
핵심 키워드: {keyword or title}
{body_line}최근 글 제목:
{recent}

규칙:
- 뜻과 핵심 키워드는 그대로 두고 꼴만 바꾼다. 내용에 없는 약속(순위, 'BEST', '총정리')을 더하지 않는다.
{number_rule}
- 위 꼴({", ".join(banned)})과 최근 제목들의 끝맺음을 쓰지 않는다.
- 22~50자, 자연스러운 한국어, 이모지·따옴표·괄호 없이.
- 블로그 제목답게 쓴다. "~해야 한다", "~이다", "~줄어든다"처럼 보고서·기사체 평서문으로 끝내지 않는다.
- 결론을 먼저 말하는 꼴, 독자 질문 꼴, 두 가지를 견주는 꼴, 상황을 그리는 꼴처럼 서로 다른 꼴로 세 개를 낸다.

JSON만: {{"titles": ["제목1", "제목2", "제목3"]}}
""".strip()


def headings_of(html):
    return [re.sub(r"<[^>]+>", "", item).strip() for item in re.findall(r"(?is)<h2[^>]*>(.*?)</h2>", str(html or ""))]


def fix_title(title, keyword="", titles=None, headings=()):
    """(제목, 로그). 이번 제목이 최근에 많이 쓴 꼴이면 GPT로 다른 꼴의 제목을 받는다.

    다시 받은 제목도 같은 꼴이거나 실패하면 원래 제목을 그대로 둔다(글쓰기를 멈추지 않는다).
    """
    titles = list(titles if titles is not None else recent_titles())
    banned = [label for label in title_shapes(title) if label in overused_shapes(titles)]
    if not banned:
        return title, ""
    try:
        from . import gpt_ai

        raw = gpt_ai.generate_text(title_rewrite_prompt(title, keyword, banned, titles, headings), json_mode=True)
        match = re.search(r"\{.*\}", str(raw or ""), flags=re.S)
        data = json.loads(match.group(0) if match else raw)
        candidates = [strip_emojis(str(item)).strip() for item in (data.get("titles") or [])] if isinstance(data, dict) else []
    except Exception as error:
        logger.warning("fix_title failed: %s", error)
        return title, f"제목 꼴 반복({', '.join(banned)}) · 다시 받기 실패, 원래 제목 유지"
    overused = set(overused_shapes(titles))
    for candidate in candidates:
        if 12 <= len(candidate) <= 60 and not (set(title_shapes(candidate)) & overused):
            return candidate, f"제목 꼴 반복({', '.join(banned)}) → {candidate}"
    return title, f"제목 꼴 반복({', '.join(banned)}) · 다시 받은 제목도 같은 꼴, 원래 제목 유지"


# ---------------------------------------------------------------------------
# 3. 이 글만의 내용 · 말투 · 이모지

_INFO_GAIN_ITEMS = {
    "construction": (
        "숫자로 직접 계산해 보는 예시(가정값을 밝힌다)",
        "구체적인 상황 예시 하나를 끝까지 따라가는 설명(\"예를 들어 ~라면\"으로 예시임을 밝힌다)",
        "프로그램 메뉴 경로, 설정값, 명령어, 서식 항목처럼 그대로 따라 할 수 있는 세부",
        "출처가 있는 값으로 만든 비교표",
        "흔한 실수 → 그 결과 → 바로잡는 법을 한 묶음으로",
        "판단이 갈리는 지점에 대한 근거 있는 의견(\"개인적으로는 ~ 쪽이 낫다고 봐요, 이유는 ~\")",
    ),
    "lifestyle": (
        "돈·시간을 직접 계산해 보는 예시(예: 2인 기준 총액, 왕복 이동 시간, 할인 전후 금액. 가정값을 밝힌다)",
        "구체적인 상황 하나를 끝까지 따라가는 설명(예: \"주말 점심에 아이와 간다면\", 바람·계획임이 드러나게)",
        "메뉴·옵션·요금제·코스처럼 고를 게 여럿일 때 상황별로 무엇을 고를지 분명히 말하는 기준",
        "출처가 있는 값으로 만든 비교표",
        "사람들이 자주 하는 실수 → 그 결과 → 피하는 법을 한 묶음으로",
        "앱·사이트에서 실제로 누르는 메뉴 경로나 신청 순서처럼 그대로 따라 할 수 있는 세부",
    ),
}


def info_gain_block(site=None):
    items = _INFO_GAIN_ITEMS.get(site or profile(), _INFO_GAIN_ITEMS["construction"])
    return "\n".join(
        ["이 글만의 내용 (검색 결과 1~10위 글과 똑같으면 이 글이 있을 이유가 없다):",
         "- 아래 가운데 두 가지 이상을 반드시 넣는다."]
        + [f"  · {item}" for item in items]
        + ["- 어디서나 볼 수 있는 정의·배경 설명은 세 문장 이하로 줄인다."]
    )


INFO_GAIN_RULES = info_gain_block("construction")

_EMOJI_SETS = {
    "construction": "🐥 🐣 💡 📌 ✅ ⚠️ 🔍 🛠️ 🏗️ 📐 📏 🧱 📊 🙂 😊 😅 🤔 👀 👍 ✨ 🙌",
    "lifestyle": "😊 🙂 😋 🤤 😅 🤔 👀 ✨ 💡 📌 ✅ 👍 🙌 🎉 🍜 ☕ 🍰 ✈️ 🚗 📸 🌊 ⛰️ 📺 🍿 📱 💻 🏠 📍 💰 🧾 🎮 🛍️ 🛒 ⚽",
}
EMOJI_LIMITS = {"construction": 7, "lifestyle": 9}
SAME_EMOJI_LIMIT = 2


def voice_block(site=None):
    site = site or profile()
    limit = EMOJI_LIMITS.get(site, 7)
    if site == "construction":
        tone = "현장 일을 잘 아는 선배가 후배에게 차근차근 알려 주는 말투"
    else:
        tone = "궁금한 걸 대신 알아봐 준 친구가 편하게 알려 주는 말투"
    return f"""
말투 (사람이 직접 쓴 블로그처럼):
- {tone}로 쓴다. 해요체를 중심으로 하고 가끔 "~죠", "~거든요"를 섞는다. "~더라고요"는 겪은 일처럼 들려서 쓰지 않는다.
- 짧은 문장과 긴 문장을 섞는다. 가끔 한 줄짜리 공감 문장을 넣는다(예: "이거 은근히 자주 헷갈려요.").
- 글 중간에 독자에게 한두 번 말을 건다(예: "혹시 지금 이 단계에서 막히셨나요?").
- 의견은 돌려 말하지 말고 근거와 함께 분명히 말한다("저라면 ~부터 볼 것 같아요"는 괜찮다).
- 해 보지 않은 일을 해 본 것처럼 쓰지 않는다("직접 가 보니", "써 보니", "제 현장에서는" 금지). 말투만 사람처럼 쓴다.
- 이모지: 글 전체에 4~{limit}개만, 소제목 맨 앞이나 문단 끝에 가볍게 붙인다. 한 문단에 하나까지, 같은 이모지는 두 번까지.
  어울리는 것: {_EMOJI_SETS.get(site, _EMOJI_SETS["construction"])}
  제목, 표, 링크, 숫자·금액 바로 옆, 출처 목록, 주의·안전 문장에는 넣지 않는다.
""".strip()


def _ranges(*pairs):
    return "".join(chr(low) if low == high else f"{chr(low)}-{chr(high)}" for low, high in pairs)


# 화살표(→)와 동그라미 숫자(❶)는 본문에서 쓰므로 이모지로 보지 않는다. 글자로 적으면 편집기가 바꿔 버려 코드값으로 쓴다.
_EMOJI_CHARS = _ranges(
    (0x1F300, 0x1FAFF), (0x2600, 0x26FF), (0x2702, 0x2775), (0x2794, 0x27BF),
    (0x2B50, 0x2B50), (0x2B55, 0x2B55), (0x3297, 0x3297), (0x3299, 0x3299),
)
_FLAGS = _ranges((0x1F1E6, 0x1F1FF))
_SKIN = _ranges((0x1F3FB, 0x1F3FF))
_VS16 = chr(0xFE0F)
_ZWJ = chr(0x200D)
EMOJI_RE = re.compile(
    f"(?:[{_FLAGS}]{{2}}|[{_EMOJI_CHARS}](?:{_VS16}|[{_SKIN}])?(?:{_ZWJ}[{_EMOJI_CHARS}]{_VS16}?)*)"
)
_NO_EMOJI_BLOCK_RE = re.compile(r"(?is)<(table|a|code|pre)\b.*?</\1>")


def strip_emojis(text):
    cleaned = EMOJI_RE.sub("", str(text or ""))
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def _strip_emojis_in_html(fragment):
    return EMOJI_RE.sub("", fragment)


def tidy_emojis(html, limit=None, site=None):
    """(본문, 지운 개수). 표·링크·코드 안 이모지는 지우고, 남은 것은 limit개·같은 것 두 개까지만 둔다."""
    site = site or profile()
    limit = EMOJI_LIMITS.get(site, 7) if limit is None else limit
    html = str(html or "")
    total_before = len(EMOJI_RE.findall(html))
    html = _NO_EMOJI_BLOCK_RE.sub(lambda match: _strip_emojis_in_html(match.group(0)), html)

    kept = 0
    seen = {}

    def keep_or_drop(match):
        nonlocal kept
        emoji = match.group(0)
        key = emoji.replace(_VS16, "")
        if kept >= limit or seen.get(key, 0) >= SAME_EMOJI_LIMIT:
            return ""
        kept += 1
        seen[key] = seen.get(key, 0) + 1
        return emoji

    parts = re.split(r"(<[^>]+>)", html)
    for index, part in enumerate(parts):
        if part.startswith("<"):
            continue
        parts[index] = EMOJI_RE.sub(keep_or_drop, part)
    html = "".join(parts)
    # 이모지를 지우고 남은 겹친 공백과 닫는 태그 앞 공백만 정리한다.
    html = re.sub(r"[ \t]+(</)", r"\1", html)
    html = re.sub(r"[ \t]{2,}", " ", html)
    return html, total_before - len(EMOJI_RE.findall(html))


# 카테고리 글 틀(장소 정보 표, 방송 정보 등)이 따로 있는 카테고리는 형식을 돌리지 않는다(abchickendblog.com).
OWN_TEMPLATE_FORMAT = "카테고리 틀"


def writing_blocks(topic, commentary=False, titles=None, site=None, rng=None, with_format=True):
    """(글쓰기 지시문, 고른 형식). 자동글 지시문(extra_prompt)에 붙인다.

    with_format이 False면 형식은 고르지 않고(카테고리 글 틀을 따른다) 제목·내용·말투 규칙만 붙인다.
    """
    titles = list(titles if titles is not None else recent_titles())
    blocks = []
    if with_format:
        name = pick_format(topic, commentary=commentary, rng=rng)
        blocks.append(format_block(name))
    else:
        name = OWN_TEMPLATE_FORMAT
    blocks += [title_block(titles), info_gain_block(site), voice_block(site)]
    return "\n\n".join(blocks), name


def polish(ai_data, keyword="", titles=None, site=None):
    """생성된 글에 제목 꼴·이모지 정리를 한다. 로그 줄 목록을 돌려준다."""
    logs = []
    title = strip_emojis(ai_data.get("title", ""))
    new_title, log = fix_title(title, keyword=keyword, titles=titles, headings=headings_of(ai_data.get("content")))
    if log:
        logs.append(log)
    ai_data["title"] = new_title
    for field in ("summary", "meta_description", "thumbnail_text"):
        if ai_data.get(field):
            ai_data[field] = strip_emojis(ai_data[field])
    content, removed = tidy_emojis(ai_data.get("content") or "", site=site)
    ai_data["content"] = content
    count = len(EMOJI_RE.findall(content))
    logs.append(f"이모지 {count}개" + (f" (넘친 {removed}개 지움)" if removed else ""))
    return logs
