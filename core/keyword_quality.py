"""자동글 추천 키워드를 고르고, 어디서 온 키워드인지 알려 준다.

오늘자 키워드 추천은 여러 단계가 이어 붙어 있다. 맨 앞 단계(GPT 웹 검색으로
찾은 최근 이슈를 실무 글 주제로 바꾼 것)가 실패하면 예전 단계가 기사 제목을
그대로 내놓는다. 2026-12 운영 대기열에는 "How Cloudflare WAF protects against ..."
같은 영어 블로그 제목과 "[속보] ..." 같은 헤드라인이 섞여 있었다. 이런 문구로
글을 쓰면 기사 한 건을 옮겨 쓰는 글이 되므로 키워드로 쓰지 않는다.
"""

import json
import re

SOURCE_TREND = "trend"
SOURCE_DEMAND = "demand"
SOURCE_APPROVED = "approved"
SOURCE_NEWS = "news"
SOURCE_OVERSEAS = "overseas"
SOURCE_STATIC = "static"

SOURCE_LABELS = {
    SOURCE_TREND: "최신 이슈",
    SOURCE_DEMAND: "검색 수요",
    SOURCE_APPROVED: "승인 글감",
    SOURCE_NEWS: "국내 뉴스",
    SOURCE_OVERSEAS: "해외·공식 자료",
    SOURCE_STATIC: "기본 글감",
}

# 사건·사고, 정치, 투자 권유처럼 애드센스와 이 사이트 독자에게 맞지 않는 말
BLOCKED_WORDS = (
    "사망", "숨져", "숨진", "참사", "희생자", "유족", "중상",
    "구속", "기소", "체포", "검거", "압수수색", "횡령",
    "탄핵", "여당", "야당", "대선", "총선", "국힘", "민주당", "대통령",
    "주가 급등", "급등주", "종목 추천", "코인 추천", "수익 보장",
    "열애", "이혼", "루머", "카지노", "도박",
)

# 기사 제목에만 쓰는 표시
_HEADLINE_RE = re.compile(r"^\s*\[[^\]]{1,8}\]|…|\.\.|[“”‘’]")
_HANGUL_RE = re.compile(r"[가-힣]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def _text(value):
    return " ".join(str(value or "").split())


def is_usable_keyword(keyword):
    """글 주제로 쓸 만한 한국어 문구인지. 영어 제목·헤드라인·민감 주제는 False."""
    keyword = _text(keyword)
    if not (8 <= len(keyword) <= 70):
        return False
    hangul = len(_HANGUL_RE.findall(keyword))
    latin = len(_LATIN_RE.findall(keyword))
    # "Revit 파라미터 일괄 수정" 같은 제품명 섞인 한국어 주제는 통과,
    # 영어 블로그 제목은 탈락.
    if hangul < 4 or hangul < (hangul + latin) * 0.4:
        return False
    if _HEADLINE_RE.search(keyword):
        return False
    return not any(word in keyword for word in BLOCKED_WORDS)


def source_kind(item):
    """추천 항목(dict) 또는 대기열의 news_context(JSON 문자열)가 어디서 왔는지."""
    if isinstance(item, str):
        try:
            item = json.loads(item or "{}")
        except (TypeError, ValueError):
            item = {}
    if not isinstance(item, dict):
        return SOURCE_STATIC

    reason = _text(item.get("reason"))
    source = _text(item.get("source"))
    if reason.startswith(("웹 검색 이슈", "뉴스 이슈")):
        return SOURCE_TREND
    if reason.startswith("검색 수요"):
        return SOURCE_DEMAND
    if item.get("fallback_topic_id") or item.get("topic_id") or "승인" in source or reason.startswith("승인 글감"):
        return SOURCE_APPROVED
    if reason.startswith("네이버 뉴스"):
        return SOURCE_NEWS
    if reason.startswith(("해외뉴스", "공식자료")):
        return SOURCE_OVERSEAS
    return SOURCE_STATIC


def source_label(item):
    return SOURCE_LABELS[source_kind(item)]


def monthly_searches(item):
    """news_context에 남은 네이버 월간 검색수. 없으면 None."""
    if isinstance(item, str):
        try:
            item = json.loads(item or "{}")
        except (TypeError, ValueError):
            return None
    match = re.search(r"네이버 월 검색 ([\d,]+)회", _text((item or {}).get("reason")))
    return int(match.group(1).replace(",", "")) if match else None


_KEY_RE = re.compile(r"sk-[A-Za-z0-9_\-*]{6,}|AIza[0-9A-Za-z_\-]{10,}")


def friendly_failure(message):
    """대기열 실패 사유를 운영자가 읽을 한 줄로. API 키 조각은 지운다."""
    message = _text(message)
    if "RESOURCE_EXHAUSTED" in message or message.startswith("429"):
        if "prepayment" in message or "credits" in message:
            return "Gemini 선불 크레딧이 바닥나 생성하지 못했습니다(429)."
        return "Gemini 사용 한도를 넘어 생성하지 못했습니다(429)."
    if "insufficient_quota" in message or ("429" in message and "quota" in message):
        return "OpenAI 크레딧(사용 한도)이 부족해 생성하지 못했습니다(429)."
    if "Error code: 429" in message:
        return "OpenAI 요청이 한꺼번에 몰려 생성하지 못했습니다(429). 잠시 뒤 다시 하면 됩니다."
    if "401" in message and ("API key" in message or "api_key" in message):
        return "AI API 키가 맞지 않아 생성하지 못했습니다(401)."
    if "client has been closed" in message:
        return "Gemini 연결이 먼저 닫혀 생성하지 못했습니다(수정됨)."
    return _KEY_RE.sub("[키 숨김]", message)[:220]
