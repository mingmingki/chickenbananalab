"""'확인하세요·문의하세요·확인되지 않았습니다'가 문단마다 되풀이되는 글을 줄인다.

abchickendblog.com에서 먼저 만들어 2026-12-14 abchickend.com에도 넣었다(두 사이트가 같은 파일).
2026-12-10 운영(생생정보 군포 무쏘 글): 본문이 소제목마다 "전화로 확인하세요", "확인된 정보가 없습니다"를
반복했다. 정보 없이 분량만 채운 글로 보여 애드센스 '가치 없는 콘텐츠' 위험이 커진다.

1. 글쓰기 규칙(POST_QUALITY_RULES, 맛집 글 틀, 팩트체크 편집 규칙)이 먼저 막는다.
2. 그래도 이 모듈이 센 권유 문장이 MAX_REMINDERS를 넘으면 GPT로 한 번 다듬는다.
   소제목 수가 같고, 새 숫자가 없고, 분량이 크게 줄지 않았을 때만 다듬은 글을 쓴다.
   아니면 원래 글을 그대로 둔다(글쓰기를 멈추지 않는다).
"""

import json
import logging
import re

from django.utils.html import strip_tags

from .auto_post_quality import MIN_PLAIN_CHARS

logger = logging.getLogger(__name__)

# 본문 전체에서 이만큼까지는 괜찮다(마지막 '방문 전 체크' 목록 한 묶음 + 문장 속 한두 번).
MAX_REMINDERS = 4
MIN_KEEP_RATIO = 0.7

REMINDER_RE = re.compile(
    r"확인(하세요|해 ?보세요|해 ?주세요|해 ?두세요|하면 (좋|헛걸음|혼동|편)|하는 (편|것)이|하고 (가|방문)|이 필요)"
    r"|문의(하세요|해 ?보세요|하는 편|하면|해야|하기)"
    r"|물어보(세요|면|는 (편|것))"
    r"|확인되지 않|확인된 (정보|내용|안내|자료)(가|는) 없|안내된 (자료|정보|내용)(가|는) 없"
    r"|별도 확인|단정(하기 어렵|할 수 없|하지 않)"
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。])\s+|(?<=[다요])\.?\s+(?=[가-힣A-Z0-9'\"‘“(])")
# 숫자 덩어리(쉼표는 뺀다). "12:00~23:00"은 12·00·23·00으로 나눠 봐서 "12시부터 23시"로 바꿔 써도 새 숫자가 아니다.
_NUMBER_RE = re.compile(r"\d[\d,]*\d|\d")
_IMAGE_RE = re.compile(r"\[\[IMAGE_\d+\]\]")


def plain(html):
    text = re.sub(r"(?i)<(p|li|h[1-6]|tr|div|br)[^>]*>", "\n", str(html or ""))
    return re.sub(r"[ \t]+", " ", strip_tags(text)).strip()


_LAST_LIST_RE = re.compile(r"(?is)<(ul|ol)[\s>].*?</\1>")


def without_final_checklist(html):
    """마지막 소제목 아래 마지막 목록(글 끝 '방문 전 체크' 목록)을 뺀 본문. 권유는 거기 모아 두라고 했다."""
    html = str(html or "")
    last_h2 = max(html.lower().rfind("<h2"), 0)
    lists = list(_LAST_LIST_RE.finditer(html, last_h2))
    if not lists:
        return html
    final = lists[-1]
    return html[: final.start()] + html[final.end():]


def reminder_sentences(html):
    """확인·문의 권유나 '정보가 없다'는 말이 든 문장(목록 한 줄은 한 문장으로 센다).

    글 끝 체크 목록 안의 줄은 세지 않는다.
    """
    found = []
    for line in plain(without_final_checklist(html)).splitlines():
        for sentence in _SENTENCE_SPLIT_RE.split(line):
            sentence = sentence.strip()
            if sentence and REMINDER_RE.search(sentence):
                found.append(sentence)
    return found


def count_reminders(html):
    return len(reminder_sentences(html))


def _numbers(html):
    return {match.replace(",", "").lstrip("0") or "0" for match in _NUMBER_RE.findall(plain(html))}


def tidy_prompt(title, content):
    return f"""
아래는 블로그 글 본문 HTML이다. "확인하세요", "문의하세요", "확인이 필요합니다", "확인되지 않았습니다",
"안내된 자료가 없습니다" 같은 확인 권유와 '모르는 정보' 문장이 문단마다 되풀이돼서 정보 없이 분량만 채운 글로 보인다.
아래 규칙대로 고친 본문을 JSON으로 돌려라.

규칙:
- 꼭 물어볼 것만 글 끝부분의 체크 목록 하나(예: '방문 전 체크', 2~4줄)에 모은다. 그런 목록이 없으면 마지막 소제목 아래
  마지막 문단 앞에 만든다. 그 목록 밖의 문장 속 확인 권유는 글 전체에서 2번 이하로 남긴다.
- "~는 확인되지 않았습니다", "~는 안내된 자료가 없습니다", "단정할 수 없습니다"처럼 모르는 것을 알리는 문장은 지운다.
  꼭 물어볼 만한 것이면 위 목록의 한 줄로 옮긴다.
- 그 밖의 사실, 숫자, 가격, 시간, 이름, 주소, 소제목(h2), 표, 목록, 링크는 그대로 둔다. 새 사실이나 숫자를 더하지 마라.
- 문장이 빠져 어색해진 곳만 자연스럽게 잇는다. HTML 태그와 class, [[IMAGE_1]] 같은 사진 자리 표시는 그대로 둔다.

제목: {title}

본문 HTML:
{content}

JSON만 돌려라: {{"content": "고친 본문 HTML"}}
""".strip()


def _usable(before, after):
    """다듬은 글을 써도 되는지와 그 이유."""
    if not after.strip():
        return False, "빈 본문"
    h2_before = len(re.findall(r"(?i)<h2[\s>]", before))
    h2_after = len(re.findall(r"(?i)<h2[\s>]", after))
    if h2_after != h2_before:
        return False, f"소제목 수가 바뀜({h2_before}→{h2_after})"
    if sorted(_IMAGE_RE.findall(after)) != sorted(_IMAGE_RE.findall(before)):
        return False, "사진 자리 표시가 바뀜"
    added = _numbers(after) - _numbers(before)
    if added:
        return False, "새 숫자: " + ", ".join(sorted(added)[:5])
    length_before, length_after = len(plain(before)), len(plain(after))
    if length_after < max(MIN_PLAIN_CHARS, int(length_before * MIN_KEEP_RATIO)):
        return False, f"분량이 너무 줄어듦({length_before}→{length_after}자)"
    if count_reminders(after) >= count_reminders(before):
        return False, "권유 문장이 줄지 않음"
    return True, ""


def reduce_reminders(title, content):
    """(본문, 로그 한 줄). 권유가 많지 않거나 다듬기에 실패하면 원래 본문을 돌려준다."""
    content = str(content or "")
    before = count_reminders(content)
    if before <= MAX_REMINDERS:
        return content, ""
    try:
        from . import gpt_ai

        raw = gpt_ai.generate_text(tidy_prompt(title, content), json_mode=True)
        match = re.search(r"\{.*\}", str(raw or ""), flags=re.S)
        data = json.loads(match.group(0) if match else raw)
        after_content = str(data.get("content") or "") if isinstance(data, dict) else ""
    except Exception as error:
        logger.warning("reduce_reminders failed: %s", error)
        return content, f"확인 권유 {before}개 · 다듬기 실패({type(error).__name__}), 원래 글 유지"
    ok, why = _usable(content, after_content)
    if not ok:
        return content, f"확인 권유 {before}개 · 다듬은 글을 쓰지 않음({why}), 원래 글 유지"
    return after_content, f"확인 권유 {before}개 → {count_reminders(after_content)}개로 줄임"


# 강조 박스(ai_writer의 post-callout, 예전 이름 cbl-ai-emphasis-box)는 55자 이상 문단에만 붙는다. 그 뒤 팩트체크·다듬기가 문장을 빼면
# "매장 주차가 가능합니다." 한 줄짜리 박스가 남았다(2026-12-10 시험 작성). 짧아진 박스는 일반 문단으로 돌린다.
MIN_BOX_CHARS = 55
BOX_CLASSES = {"post-callout", "cbl-ai-emphasis-box"}
_BOX_P_RE = re.compile(r'(?is)(<p\b[^>]*?)\s*class="([^"]*(?<![\w-])(?:post-callout|cbl-ai-emphasis-box)(?![\w-])[^"]*)"([^>]*>)(.*?)(</p>)')


def unbox_short_paragraphs(content):
    def fix(match):
        inner = match.group(4)
        if len(plain(inner)) >= MIN_BOX_CHARS:
            return match.group(0)
        classes = " ".join(c for c in match.group(2).split() if c not in BOX_CLASSES)
        opening = match.group(1) + (f' class="{classes}"' if classes else "") + match.group(3)
        return opening + inner + match.group(5)

    return _BOX_P_RE.sub(fix, str(content or ""))
