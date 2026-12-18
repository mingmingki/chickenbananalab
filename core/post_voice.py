"""자동글의 글 형식·제목·말투(이모지)를 정한다. abchickend.com과 abchickendblog.com이 같은 파일을 쓴다.

2026-12-14 점검:
- abchickend.com은 애드센스에서 '가치가 별로 없는 콘텐츠'로 거절됐다. 최근 8일 자동글 55개 중
  41개 제목이 "~확인할 기준", "점검 순서", "검증 기준", "~하는 법"으로 끝났고, 본문도 모두
  체크리스트형이었다. 한 글씩 보면 괜찮아도 사이트 전체가 같은 틀로 찍어 낸 글처럼 보인다.
- 사용자 요청: "최대한 사람이 쓴 것처럼, 중간중간 귀여운 이모지도".

이 모듈이 하는 일:
1. 글 형식을 여섯 가지 가운데 주제에 맞게 고르되, 최근 글에서 쓴 형식은 피한다.
2. 최근 제목에서 자주 쓴 끝맺음을 찾아 이번 제목에는 못 쓰게 하고, 그래도 나오면 제목만 다시 받는다.
3. 사람이 쓴 것 같은 말투와 이모지 규칙을 주고, 이모지가 넘치거나 표·링크에 들어가면 걷어 낸다.
4. (2026-12-19) 글을 다 쓴 뒤 보고서처럼 딱딱한 제목은 블로그 말투로 다듬고, 가끔 제목 끝에 이모지 하나를 붙인다.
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
    # 제목 끝 이모지 때문에 "~까$" 같은 끝맺음을 놓치지 않게 이모지를 떼고 본다.
    bare = strip_emojis(title)
    return [label for label, pattern in TITLE_PATTERNS if pattern.search(bare)]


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
        "- 말 걸듯 부드럽게 쓴다(예: \"~ 얼마나 늘었을까?\", \"~ 뭐가 다를까요\", \"~, 이것부터 보면 돼요\"). "
        "\"A: B\"처럼 쌍점이나 ｜로 나눈 보고서 제목, \"~분석\", \"~전망\", \"~실무\", \"~총정리\"로 끝나는 제목은 쓰지 않는다.",
        "- 제목에는 이모지를 넣지 않는다(이모지는 글을 다 쓴 뒤 따로 붙인다).",
    ]
    return "\n".join(lines)


def topic_shape_rule(titles):
    """주제 추천 단계의 주제문 꼴 규칙. 주제문이 곧 글 제목의 바탕이 된다."""
    banned = overused_shapes(list(titles)[:40], limit=3)
    rule = (
        "- 주제문 꼴을 섞는다: 결론을 먼저 말하는 꼴, 숫자가 든 꼴, 독자 질문 그대로인 꼴, 두 가지를 견주는 꼴, "
        "상황을 그리는 꼴. 같은 끝맺음을 두 번 넘게 쓰지 않는다. \"A: B\"처럼 쌍점으로 나눈 보고서 꼴은 쓰지 않는다."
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
# 2-1. 제목 말투와 제목 이모지 (2026-12-19)
#
# 사용자: "자동글 제목을 좀 이쁘게 쓸 수는 없나? 가끔 이모지도 쓰고 너무 딱딱해".
# 12-19에 본 abchickend.com 최근 제목은 "5D BIM 실행예산 관리: ~ EAC 예측하기", "~ 보도 분석: ~ 검측 실무",
# "~ 내보내기 품질 4단계 점검"처럼 보고서 제목이 많았다. 글을 다 쓴 뒤(대표 그림을 만든 뒤) 딱딱한 제목만
# 블로그 말투로 한 번 다듬고, 가끔 제목 끝에 이모지 하나를 붙인다. 그림 글자(대표 그림, 쇼츠, 네이버 썸네일)는
# 이모지가 없는 제목으로 만든다. 글꼴에 이모지가 없어 □로 나오기 때문이다.

TITLE_EMOJI_RATE = {"construction": 0.35, "lifestyle": 0.5}
TITLE_EMOJI_SETS = {
    "construction": "🏗️ 🧱 📐 📏 🧮 💰 💸 💡 🛠️ 🔧 📊 🏢 🏠 🚧 👷 🤔 👀 ✨ 🙌",
    "lifestyle": "😋 🤤 🍜 🍰 ☕ 🍓 🍗 ✈️ 🧳 🏖️ ⛄ 🎄 📺 🍿 🎬 📱 💻 🎮 🛒 💸 💰 🏠 🤔 👀 ✨ 💡 🙌",
}
# 사고·재해·피해처럼 무거운 소식에는 제목 이모지를 붙이지 않는다.
SERIOUS_TITLE_RE = re.compile(
    r"사고|사망|숨져|숨진|붕괴|참사|재해|화재|부상|추락|희생|유족|피해자|범죄|사기|소송|폭락|파산|부도|리콜|식중독|대장균|감염|지진|침수|산재|"
    r"상장폐지|손실|증발|해킹|유출|침해|미흡|징계|처벌"
)
# 낚시 제목 낱말. 다듬은 제목에 들어가면 버린다.
CLICKBAIT_RE = re.compile(r"충격|경악|역대급|무조건|꼭\s*보세요|모르면\s*손해|BEST|베스트|총정리|대박|소름|난리")
# 보고서·기사 제목처럼 딱딱하게 들리는 꼴. 이 꼴이면 글을 다 쓴 뒤 제목을 한 번 다듬는다.
STIFF_TITLE_PATTERNS = (
    ("A: B 보고서 꼴", re.compile(r"^[^:：]{2,}[:：]\s*\S")),
    ("｜로 나눈 꼴", re.compile(r"[｜|]")),
    (
        "보고서 낱말로 끝남",
        re.compile(
            r"(분석|전망|현황|실무|동향|확인\s*사항|유의\s*사항|체크리스트|방안|과제|대응|시사점|가이드|요약|정리|"
            r"변화|영향|관리|설정|구축|확정|시행|발표|공개|검토|점검|검증|기준|조건|방법|순서|절차|확인법|"
            r"수렴|개최|출시|돌파|추진|도입|착수|선정|강화|완화|개정|확대|축소|상승|하락|증가|감소|체결|모집|계획|"
            r"계산|비교|확인|과정|[가-힣]법|는\s*법|할\s*(점|것들?)|볼\s*것|[하보가오읽쓰찾르]기)\s*[.]?$"
        ),
    ),
    ("'~실무,'로 시작", re.compile(r"^.{0,24}실무\s*[,:：]")),
)
_TITLE_STOP_TERMS = {
    "실무", "분석", "전망", "현황", "정리", "총정리", "점검", "검증", "검토", "기준", "방법", "순서", "절차", "확인",
    "확인할", "확인사항", "체크리스트", "가이드", "보도", "관련", "대한", "위한", "하는", "있는", "없는", "까지", "부터",
}
_TITLE_PARTICLE_RE = re.compile(r"(으로|에서|에게|까지|부터|보다|처럼|이나|과|와|은|는|이|가|을|를|의|에|로|도|만)$")


def stiff_shapes(title):
    bare = strip_emojis(title)
    return [label for label, pattern in STIFF_TITLE_PATTERNS if pattern.search(bare)]


def has_title_emoji(title):
    return bool(EMOJI_RE.search(str(title or "")))


def want_title_emoji(title, titles, site=None, rng=None):
    """이번 제목 끝에 이모지를 붙일지. '가끔'이라 확률로 정하되 세 번 연달아 붙이거나 너무 오래 쉬지는 않는다."""
    site = site or profile()
    rng = rng or random
    if SERIOUS_TITLE_RE.search(str(title or "")):
        return False
    recent = [has_title_emoji(item) for item in list(titles or [])[:4]]
    if len(recent) >= 2 and all(recent[:2]):
        return False
    if len(recent) >= 4 and not any(recent):
        return True
    return rng.random() < TITLE_EMOJI_RATE.get(site, 0.35)


def _key_terms(title):
    terms = []
    for word in re.findall(r"[0-9A-Za-z가-힣]+", strip_emojis(title)):
        if len(word) > 2:
            word = _TITLE_PARTICLE_RE.sub("", word)
        if len(word) >= 2 and word not in _TITLE_STOP_TERMS and word not in terms:
            terms.append(word)
    return terms


_COUNT_WORDS = {"한": "1", "두": "2", "세": "3", "네": "4", "다섯": "5", "여섯": "6", "일곱": "7", "여덟": "8", "아홉": "9", "열": "10"}
_COUNT_WORD_RE = re.compile(r"(?<![가-힣])(한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*(가지|단계|개|곳|편|팀|명|번)")


def _numbers(text):
    """글 속 숫자 모음. '네 단계', '다섯 가지'처럼 글자로 쓴 개수도 숫자로 센다."""
    text = str(text or "")
    found = {item.replace(",", "") for item in re.findall(r"\d[\d,.]*\d|\d", text)}
    found |= {_COUNT_WORDS[match.group(1)] for match in _COUNT_WORD_RE.finditer(text)}
    return found


def title_dress_prompt(title, keyword, titles, headings=(), site=None, with_emoji=False, reasons=()):
    site = site or profile()
    recent = "\n".join(f"- {item}" for item in list(titles)[:12]) or "- 없음"
    heading_lines = "\n".join(f"- {item}" for item in list(headings)[:10]) or "- 없음"
    if site == "construction":
        tone = "현장 일을 잘 아는 선배가 후배에게 말 걸듯"
    else:
        tone = "궁금한 걸 대신 알아봐 준 친구가 알려 주듯"
    why = f"지금 제목이 딱딱하거나 자주 쓴 꼴이다({', '.join(reasons)}).\n" if reasons else ""
    if with_emoji:
        emoji_rule = (
            "- 제목 맨 끝에 한 칸 띄우고 글 내용과 어울리는 이모지를 딱 하나 붙인다. "
            f"이 가운데서 고른다: {TITLE_EMOJI_SETS.get(site, TITLE_EMOJI_SETS['construction'])}"
        )
    else:
        emoji_rule = "- 이모지는 넣지 않는다."
    return f"""
블로그 글 제목을 사람이 쓴 블로그 제목처럼 다듬어라. {why}
지금 제목: {title}
핵심 키워드: {keyword or title}
이 글의 소제목:
{heading_lines}
최근 글 제목(이것들과 다른 꼴로):
{recent}

규칙:
- 뜻, 핵심 키워드, 고유명사는 그대로 둔다. 숫자(금액, 개수, 날짜, 단계 수)는 지금 제목이나 위 소제목에 있는 것만 쓴다.
- {tone} 부드럽게 쓴다. 이런 꼴을 섞는다:
  · 독자 질문 그대로: "모듈러주택 가격, 설치비까지 넣으면 얼마일까?"
  · 결론 먼저: "레빗 공유 좌표가 틀어지는 이유, 대부분 링크 방식 하나예요"
  · 상황 그리기: "IFC 납품 전날이라면 이 네 가지만 보면 돼요"
  · 숫자로 짚기: "공사비 4.5% 올랐다면, 10억 공사에서 4,500만 원은 어디서 늘까"
- 끝을 "~요", "~까?", "~죠", "~이유", "~차이"처럼 말하듯 맺는다. "A: B"처럼 쌍점이나 ｜로 나누지 않는다.
  "~분석", "~전망", "~실무", "~정리", "~하는 법", "~점검", "~기준", "~하기"로 끝내지 않는다.
- 글의 주제(누가·무엇)는 제목 앞쪽에 그대로 남긴다. 주제를 빼고 숫자만 남기지 않는다.
- 뜻이 바뀌면 안 된다. 이런 제목은 버린다:
  · 숫자 두 개를 관계없이 견주는 제목(예: 예산 69.4조 가운데 SOC 21.4조인데 "69.4조, 21.4조와 왜 다를까요?")
  · 같은 것을 가리키는 두 말을 다른 것처럼 견주는 제목, 본문이 답하지 않는 질문
- 낚시 제목은 안 된다: "충격", "역대급", "무조건", "꼭 보세요", "총정리", "BEST", 본문에 없는 약속.
- 18~45자, 따옴표·괄호 없이. 느낌표는 쓰지 않는다. 맞춤법과 띄어쓰기를 바르게 쓴다.
{emoji_rule}
- 네 개를 낸다. 질문 꼴은 그 가운데 하나만, 나머지는 결론 먼저·상황 그리기·숫자로 짚기 꼴로. 가장 자연스러운 것을 맨 앞에.

JSON만: {{"titles": ["제목1", "제목2", "제목3", "제목4"]}}
""".strip()


def _dressed_title_ok(candidate, original, headings, overused, with_emoji):
    bare = strip_emojis(candidate)
    emojis = EMOJI_RE.findall(candidate)
    if not 14 <= len(bare) <= 52:
        return False
    if with_emoji:
        if len(emojis) != 1 or not candidate.rstrip().endswith(emojis[0]):
            return False
    elif emojis:
        return False
    if stiff_shapes(bare) or (set(title_shapes(bare)) & set(overused)) or CLICKBAIT_RE.search(bare):
        return False
    if "!" in bare:
        return False
    allowed = _numbers(original) | _numbers(" ".join(headings))
    if not _numbers(bare) <= allowed:
        return False
    terms = _key_terms(original)
    if terms:
        squeezed = re.sub(r"\s+", "", bare)
        # 주제(맨 앞 낱말, 숫자 말고)는 꼭 남아야 하고, 핵심 낱말도 절반 넘게 남아야 한다.
        subject = next((term for term in terms if not term[0].isdigit()), "")
        if subject and subject not in squeezed:
            return False
        kept = sum(1 for term in terms if term in squeezed)
        if kept / len(terms) < 0.5:
            return False
    return True


_QUESTION_END_RE = re.compile(r"(\?|까요?|나요)\s*$")


def title_ending(title):
    """제목 끝맺음 갈래: 질문 / 요 / 그밖. 다듬은 제목이 한 갈래로 쏠리지 않게 고를 때 쓴다."""
    bare = strip_emojis(title).rstrip(" .")
    if _QUESTION_END_RE.search(bare):
        return "질문"
    if bare.endswith("요") or bare.endswith("죠"):
        return "요"
    return "그밖"


def _by_fresh_ending(candidates, titles):
    """최근 제목 5개에서 덜 쓴 끝맺음 갈래가 앞에 오게 줄을 세운다(같으면 받은 순서)."""
    used = {}
    for item in list(titles)[:5]:
        kind = title_ending(item)
        used[kind] = used.get(kind, 0) + 1
    return sorted(candidates, key=lambda item: used.get(title_ending(item), 0))


def _with_emoji(title, emoji):
    return f"{strip_emojis(title)} {emoji}".strip()


def dress_title(title, keyword="", titles=None, headings=(), site=None, rng=None):
    """(제목, 로그). 다 쓴 글의 제목을 블로그 말투로 다듬고, 가끔 끝에 이모지 하나를 붙인다.

    딱딱하지도 않고 자주 쓴 꼴도 아니며 이모지도 안 붙일 차례면 GPT를 부르지 않는다.
    다시 받은 제목이 모두 규칙에 안 맞으면 원래 제목을 두고, 이모지 차례면 받은 이모지만 붙인다.
    """
    site = site or profile()
    title = strip_emojis(title)
    titles = list(titles if titles is not None else recent_titles())
    overused = overused_shapes(titles)
    reasons = stiff_shapes(title) + [label for label in title_shapes(title) if label in overused]
    with_emoji = want_title_emoji(f"{title} {keyword}", titles, site=site, rng=rng)
    if not reasons and not with_emoji:
        return title, ""
    try:
        from . import gpt_ai

        raw = gpt_ai.generate_text(
            title_dress_prompt(title, keyword, titles, headings, site=site, with_emoji=with_emoji, reasons=reasons),
            json_mode=True,
        )
        match = re.search(r"\{.*\}", str(raw or ""), flags=re.S)
        data = json.loads(match.group(0) if match else raw)
        candidates = [" ".join(str(item).split()) for item in (data.get("titles") or [])] if isinstance(data, dict) else []
    except Exception as error:
        logger.warning("dress_title failed: %s", error)
        return title, "제목 다듬기 실패, 원래 제목 유지"
    good = [item for item in candidates if _dressed_title_ok(item, title, headings, overused, with_emoji)]
    if good:
        candidate = _by_fresh_ending(good, titles)[0]
        return candidate, f"제목 다듬기({', '.join(reasons) or '이모지 차례'}) → {candidate}"
    if with_emoji:
        allowed = set(TITLE_EMOJI_SETS.get(site, TITLE_EMOJI_SETS["construction"]).split())
        for candidate in candidates:
            for emoji in EMOJI_RE.findall(candidate):
                if emoji in allowed or emoji.replace(_VS16, "") in {item.replace(_VS16, "") for item in allowed}:
                    return _with_emoji(title, emoji), f"다듬은 제목이 규칙에 안 맞아 원래 제목에 이모지만 붙임 → {emoji}"
    return title, "다듬은 제목이 규칙에 안 맞아 원래 제목 유지"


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


def polish(ai_data, keyword="", titles=None, site=None, rng=None):
    """생성된 글에 제목 다듬기(말투·꼴·가끔 이모지)와 본문 이모지 정리를 한다. 로그 줄 목록을 돌려준다.

    대표 그림과 그림 글자는 이 앞(generate_ai_post)에서 이모지 없는 제목으로 이미 만들어졌다.
    """
    logs = []
    title = strip_emojis(ai_data.get("title", ""))
    titles = list(titles if titles is not None else recent_titles())
    new_title, log = dress_title(
        title, keyword=keyword, titles=titles, headings=headings_of(ai_data.get("content")), site=site, rng=rng
    )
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
