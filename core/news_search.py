"""오늘의 키워드가 인터넷에서 기사를 찾고 거르는 기준을 한곳에 모은다.

2026-12-08 사용자 요청: "건설기술인데 계속 안전 이런거만 나오고 있어 ... 인터넷 검색 필터부터
전부 바꿔줘 좀 유기적으로 중요한 기사들에 기술적의견을 더할수 있게".

예전 네이버 검색은 '건설 현장 안전'을 늘 첫 검색어로 쓰고 최신순으로만 골랐다. 그래서
동절기 안전점검, 추락 예방 공모전, 사고 재판 기사가 키워드 자리를 채웠다
(2026-12-08 운영: 건설실무 5개 가운데 4개).

여기서는 세 가지를 한다.
1. 검색어: 카테고리마다 기술·공법·기준·제도·제품 변화 중심으로 찾는다(PROFILES).
2. 거르기: 행사·캠페인·점검·봉사·인사·주식 기사와 사고·재판 기사를 버린다.
   안전 기사는 기준이 바뀌었거나 새 기술이 들어간 것만, 카테고리마다 1개까지 남긴다.
3. 중요도: 여러 언론이 함께 다룬 기사, 기술·제도 내용이 있는 기사를 앞에 놓는다.

뽑힌 기사는 키워드로 바로 쓰지 않고 trending_topics의 '이슈'로 넘긴다. 거기서 GPT가
기사마다 기술적 의견을 담을 글 주제를 만든다(GPT 웹 검색 이슈와 함께).
"""

import html
import math
import re
import sys
from datetime import timedelta
from functools import lru_cache

from django.core.cache import caches
from django.utils import timezone

from .ai_topic_pool import CATEGORY_LABELS
from .keyword_quality import BLOCKED_WORDS


CACHE_VERSION = "v1"
CACHE_SECONDS = 30 * 60
EMPTY_CACHE_SECONDS = 10 * 60
# GPT 웹 검색과 같은 기간. 건설 기술 기사는 한 주에 몇 건 없다.
DAYS = 14
PAGE_SIZE = 50
# 하루에 쓰는 검색어 수. 앞의 FIXED_QUERIES개는 늘 쓰고 나머지는 날짜마다 돌린다.
# 네이버 호출은 0.65초 간격이라 11개 카테고리 × 6개 ≈ 43초 걸린다.
QUERIES_PER_DAY = 6
FIXED_QUERIES = 3
MAX_PER_DOMAIN = 2
MAX_SAFETY = 1
MAX_CANDIDATES = 8

# 테스트 명령에서는 네이버를 부르지 않는다.
ENABLED = not (len(sys.argv) > 1 and sys.argv[1] == "test")

CONSTRUCTION_CATEGORIES = ("construction_work", "construction_tech", "construction_real")

# focus: GPT 웹 검색에 "이런 소식을 찾아라"로 준다.
# queries: 네이버 뉴스 검색어.
# require: 기사에 꼭 있어야 하는 말 묶음. 묶음마다 하나 이상. 앞의 title_groups개 묶음은 제목에,
#          나머지는 제목이나 요약에 있으면 된다(기본 1).
PROFILES = {
    "construction_work": {
        "focus": "새 공법·자재·장비의 현장 적용, 설계·시공 기준(KDS·KCS)과 품질 기준 개정, 공사비·자재값 변화, 공기·원가를 바꾼 시공 사례",
        "queries": [
            "건설신기술", "건설기준 개정", "건설 공사비 지수",
            "건설 자재값", "시공 신공법", "콘크리트 기술 개발", "건설 품질 기준", "공기 단축 공법",
        ],
        "require": [[
            "건설", "공사", "시공", "공법", "자재", "콘크리트", "철근", "철골", "시멘트", "레미콘",
            "공사비", "건축", "토목", "교량", "터널", "설계", "감리", "하자", "현장",
        ]],
    },
    "construction_tech": {
        "focus": "스마트건설·건설 AI·로봇·드론·디지털트윈·모듈러(OSC)·3D프린팅의 개발·실증·도입과 관련 제도",
        "queries": [
            "스마트건설기술", "건설 로봇", "건설 AI",
            "건설 디지털트윈", "모듈러 건축", "탈현장 건설", "건설 3D프린팅", "건설 자동화 장비",
        ],
        "require": [
            ["건설", "건축", "토목", "시공", "현장", "공사", "모듈러", "스마트건설", "콘테크", "OSC", "탈현장"],
            ["AI", "인공지능", "로봇", "드론", "디지털트윈", "모듈러", "3D", "자율", "센서", "스마트",
             "BIM", "플랫폼", "자동화", "탈현장", "OSC", "프리캐스트"],
        ],
        "title_groups": 2,
    },
    "construction_real": {
        "focus": "공사비·건축비 제도, 재건축·재개발 제도 변화, 주택공급 정책, 정비사업 공사비 분쟁처럼 사업성과 시공에 영향을 주는 소식(개별 단지 분양 홍보는 빼고)",
        "queries": [
            "정비사업 공사비", "기본형건축비", "공사비 분쟁",
            "재건축 제도", "재개발 규제", "주택공급 대책", "분양가 공사비", "공사비 검증",
        ],
        "require": [[
            "재건축", "재개발", "정비사업", "공사비", "건축비", "분양가", "주택공급", "주택",
            "부동산", "리모델링", "아파트",
        ]],
    },
    "bim": {
        "focus": "BIM 의무화·가이드라인, Revit·IFC(openBIM) 등 BIM 소프트웨어 새 버전·기능, 공공·민간 BIM 적용 사례",
        "queries": [
            "BIM 의무화", "BIM 설계", "BIM 시공",
            "BIM 가이드라인", "레빗", "openBIM", "오토데스크", "BIM 플랫폼",
        ],
        "require": [["BIM", "레빗", "Revit", "IFC", "openBIM", "오토데스크", "Autodesk", "디지털트윈"]],
    },
    "dynamo_automation": {
        "focus": "Dynamo·Revit API·Python으로 하는 설계 자동화, 생성형 설계·AI 설계 도구의 출시와 적용 사례",
        "queries": [
            "설계 자동화", "BIM 자동화", "생성형 설계",
            "AI 설계 건축", "Revit 자동화", "다이나모", "파라메트릭 설계", "건축 설계 AI",
        ],
        "require": [
            ["BIM", "Revit", "레빗", "다이나모", "Dynamo", "건축 설계", "건축설계", "설계 자동화", "설계자동화",
             "생성형 설계", "파라메트릭"],
            ["자동화", "다이나모", "Dynamo", "API", "생성형", "파라메트릭", "AI", "인공지능", "알고리즘", "파이썬", "Python"],
        ],
    },
    "four_d_five_d": {
        "focus": "BIM 기반 공정(4D)·원가(5D) 관리, 공정 시뮬레이션, 물량·원가 연동 도구와 공공 발주 기준",
        "queries": [
            "4D BIM", "5D BIM", "BIM 공정관리",
            "건설 공정 시뮬레이션", "BIM 원가", "건설 공정관리 플랫폼", "BIM 물량산출", "스마트 공정관리",
        ],
        "require": [
            ["4D", "5D", "공정관리", "공정 관리", "공정률", "공정표", "공정 시뮬레이션", "원가", "물량", "적산",
             "시뮬레이션", "나비스웍스", "Navisworks"],
            ["건설", "건축", "토목", "시공", "현장", "공사", "BIM"],
        ],
    },
    "tech_ai_development": {
        "focus": "생성형 AI 모델·API·AI 에이전트·AI 코딩 도구의 출시와 변경, 개발자에게 영향을 주는 오픈소스·언어·프레임워크 업데이트",
        "queries": [
            "생성형 AI 모델 출시", "AI 에이전트 출시", "AI 코딩 도구",
            "LLM 공개", "오픈소스 AI 모델", "AI API", "파이썬 업데이트", "개발자 AI 도구",
        ],
        "require": [["AI", "인공지능", "LLM", "생성형", "에이전트", "코딩", "개발자", "오픈소스", "파이썬", "Python", "API"]],
    },
    "tech_data_security": {
        "focus": "새 보안 취약점과 패치, 랜섬웨어·정보 유출의 기술적 원인, 인증·개인정보 보호 제도 변경",
        "queries": [
            "보안 취약점 패치", "랜섬웨어 공격", "개인정보 유출 원인",
            "제로트러스트", "보안 업데이트 권고", "인증 보안", "클라우드 보안 위협", "개인정보보호법 개정",
        ],
        "require": [["보안", "취약점", "랜섬웨어", "해킹", "유출", "개인정보", "인증", "패치", "악성코드", "제로트러스트", "암호"]],
    },
    "tech_server_software": {
        "focus": "클라우드·서버·네트워크 장애와 원인, 운영체제·웹서버·DNS·SSL 관련 변경, 데이터센터·클라우드 서비스 출시",
        "queries": [
            "클라우드 장애 원인", "서버 장애", "윈도우 업데이트 오류",
            "리눅스", "데이터센터 구축", "SSL 인증서", "DNS 장애", "클라우드 서비스 출시",
        ],
        "require": [[
            "클라우드", "서버", "네트워크", "데이터센터", "리눅스", "윈도우", "DNS", "SSL", "인증서",
            "IPv6", "도메인", "호스팅", "장애", "운영체제",
        ]],
    },
    "program": {
        "focus": "업무용 프로그램(오피스·PDF·CAD·압축·녹화)의 새 버전·기능·지원 종료와 보안 업데이트",
        "queries": [
            "한컴오피스 업데이트", "MS 오피스 새 기능", "PDF 프로그램",
            "캐드 프로그램", "윈도우 지원 종료", "압축 프로그램 취약점", "업무용 소프트웨어 출시", "엑셀 새 기능",
        ],
        "require": [["프로그램", "소프트웨어", "오피스", "한컴", "엑셀", "워드", "PDF", "캐드", "CAD", "압축", "녹화", "윈도우"]],
    },
    "tool_recommend": {
        "focus": "AI·생산성·협업·노코드 도구의 출시와 주요 기능·요금 변경",
        "queries": [
            "AI 업무 도구 출시", "협업툴 새 기능", "노코드 도구",
            "생산성 앱 출시", "AI 비서 기능", "업무 자동화 툴", "노션 AI", "AI 요약 기능",
        ],
        "require": [["도구", "툴", "앱", "노코드", "협업", "생산성", "비서", "요약", "노션", "슬랙", "업무 자동화"]],
    },
}

# 행사·홍보·인사·주식 기사. 기술적으로 의견을 낼 거리가 없다.
NOISE_WORDS = (
    "캠페인", "점검", "교육", "역량강화", "역량 강화", "안전문화", "안전 문화", "결의대회", "무재해",
    "공모전", "시상", "수상", "장관상", "표창", "봉사", "기부", "성금", "후원", "나눔", "김장", "연탄",
    "장학", "기탁", "부고", "동정", "취임", "선임", "채용", "모집", "기념식", "창립", "체험교육",
    "간담회", "방문", "격려", "위문", "[인사]", "[포토]", "[사진]", "[오늘의", "[위클리", "브리핑",
    "어워즈", "어워드", "최우수", "우수상", "장려상", "성료", "개막", "폐막", "성황",
    "모음", "주요뉴스", "헤드라인", "운세", "관련주", "주가", "증시", "목표가", "상한가", "테마주",
    "ETF", "코스피", "코스닥", "종목", "특징주",
)

# 건설 기사에서 버리는 사고·재판·단속 기사. 애드센스에도 맞지 않는다.
CONSTRUCTION_INCIDENT_WORDS = (
    "사망", "숨져", "숨진", "사고", "추락", "붕괴", "화재", "폭발", "매몰", "끼임", "부상", "중상",
    "참사", "희생", "유족", "징역", "실형", "선고", "재판", "기소", "구속", "검찰", "경찰", "수사",
    "압수수색", "입건", "과태료", "벌금", "적발", "위반",
)

# IT 기사에서 버리는 범죄·재판 기사(보안 사고 자체는 기술 주제라 남긴다)
IT_INCIDENT_WORDS = ("검거", "구속", "기소", "징역", "실형", "선고", "재판", "입건", "사망", "숨져", "숨진")

# 개별 단지 분양 홍보
REAL_ESTATE_AD_WORDS = (
    "가구 분양", "세대 분양", "가구 공급", "견본주택", "모델하우스", "청약 접수", "청약 길잡이",
    "분양 일정", "1순위", "특별공급", "당첨", "경쟁률", "입주자 모집", "분양 나서", "분양한다",
)

# 따옴표로 단지 이름을 적은 분양 기사('세종스마트시티 엘 수자인' 분양)
REAL_ESTATE_AD_RE = re.compile(r"['‘\"“][^'’\"”]{2,30}['’\"”].{0,30}(분양|청약)|(분양|청약).{0,30}['‘\"“][^'’\"”]{2,30}['’\"”]")

# 같은 기사가 여러 카테고리에 걸리면 제목에 그 카테고리 말이 더 많은 쪽에 둔다.
# 같으면 이 순서에서 앞(좁은 카테고리)에 둔다.
CATEGORY_PRIORITY = (
    "four_d_five_d", "dynamo_automation", "bim", "construction_tech", "construction_real",
    "construction_work", "tech_data_security", "tech_server_software", "program", "tool_recommend",
    "tech_ai_development",
)

SAFETY_WORDS = ("안전", "중대재해", "재해", "산재", "위험성평가")
# 안전 기사라도 이런 말이 제목에 있으면 기준 변화나 새 기술 이야기다.
SAFETY_TECH_WORDS = (
    "AI", "인공지능", "로봇", "드론", "센서", "IoT", "웨어러블", "디지털", "스마트", "자동",
    "플랫폼", "BIM", "기술", "개정", "기준", "고시", "의무화", "장비", "시스템",
)

TECH_WORDS = (
    "신기술", "기술", "공법", "개발", "실증", "상용화", "도입", "적용", "특허", "자재", "장비",
    "AI", "인공지능", "로봇", "드론", "디지털트윈", "BIM", "자동화", "플랫폼", "모듈러", "OSC",
    "탈현장", "프리캐스트", "3D", "센서", "데이터", "스마트", "출시", "공개", "업데이트", "버전",
    "기능", "오픈소스", "취약점", "패치", "모델", "API", "에이전트", "클라우드", "표준", "프로토콜",
)
POLICY_WORDS = (
    "국토교통부", "국토부", "국토안전관리원", "건설기술연구원", "조달청", "LH", "과기정통부",
    "과학기술정보통신부", "개인정보위", "개인정보보호위원회", "KISA", "인터넷진흥원",
    "개정", "시행", "의무화", "고시", "입법예고", "가이드라인", "지침", "기준",
)
BUSINESS_WORDS = (
    "수주", "계약", "총판", "제휴", "파트너십", "업무협약", "MOU", "협약", "투자 유치", "매출", "실적", "영업이익",
    "분양", "청약", "브랜드", "광고", "이벤트", "프로모션", "할인",
)


def _cache():
    for alias in ("trending_topics", "external_api", "default"):
        try:
            return caches[alias]
        except Exception:
            continue


def _cache_key(category):
    return f"cbl:news-search:{CACHE_VERSION}:{timezone.localdate():%Y%m%d}:{category}"


def clean(value):
    value = html.unescape(str(value or ""))
    value = re.sub(r"<[^>]+>", " ", value)
    return " ".join(value.split())


@lru_cache(maxsize=None)
def _pattern(word):
    """영문 단어는 앞뒤가 영문이 아닐 때만 맞춘다("AI"가 "said"에 걸리지 않게). 한글은 그대로."""
    escaped = re.escape(word.lower())
    if re.fullmatch(r"[0-9a-z ]+", word.lower()):
        return re.compile(rf"(?<![a-z]){escaped}(?![a-z])")
    return re.compile(escaped)


def _has(text, words):
    lowered = str(text or "").lower()
    return any(_pattern(word).search(lowered) for word in words)


def _count(text, words):
    lowered = str(text or "").lower()
    return sum(1 for word in words if _pattern(word).search(lowered))


def _compact(text):
    return re.sub(r"[^0-9a-z가-힣]+", "", str(text or "").lower())


def _bigrams(text):
    text = _compact(text)
    return {text[i:i + 2] for i in range(len(text) - 1)}


# 같은 소식으로 묶는 기준. 2026-12-08 운영 제목으로 재 보니 같은 소식끼리는 0.13~0.35(여러 기사를
# 거쳐 이어진다), 다른 소식이 '기준 개정'만 겹치면 0.19까지 나왔다.
STORY_THRESHOLD = 0.25


def story_similarity(corpus):
    """제목 두 개가 같은 소식인 정도(0~1)를 재는 함수를 돌려준다.

    두 글자 묶음을 쓰되, corpus(이번에 받은 기사 제목 전체)에 흔한 묶음('건설', '기술')은 가볍게,
    드문 묶음('방수', '45')은 무겁게 본다. 언론마다 제목을 달리 써도 고유명사·수치가 겹치면
    같은 소식으로 본다. 2026-12-08 운영 기사로 맞췄다: 방수공법 신기술 인증 기사 수십 건, 한컴
    '에이전틱 OS' 출시 기사 14건이 각각 한 묶음이 됐다.
    """
    frequency = {}
    documents = [_bigrams(title) for title in corpus]
    for document in documents:
        for gram in document:
            frequency[gram] = frequency.get(gram, 0) + 1
    size = len(documents)

    def weight(gram):
        return math.log((size + 1) / (frequency.get(gram, 0) + 0.5)) ** 2

    def similarity(first, second):
        a, b = _bigrams(first), _bigrams(second)
        shared = a & b
        if not shared:
            return 0.0
        norm = math.sqrt(sum(weight(gram) for gram in a) * sum(weight(gram) for gram in b)) or 1.0
        return sum(weight(gram) for gram in shared) / norm

    return similarity


def group_stories(titles, similarity, threshold=STORY_THRESHOLD):
    """같은 소식을 다룬 제목끼리 묶는다. [[제목 번호, ...], ...]"""
    parent = list(range(len(titles)))

    def root(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for first in range(len(titles)):
        for second in range(first + 1, len(titles)):
            if similarity(titles[first], titles[second]) >= threshold:
                parent[root(second)] = root(first)

    stories = {}
    for index in range(len(titles)):
        stories.setdefault(root(index), []).append(index)
    return list(stories.values())


def covers(text, title, threshold=0.5):
    """긴 설명(text)이 기사 제목(title)의 소식을 이미 담고 있는지."""
    a, b = _bigrams(text), _bigrams(title)
    if not a or not b:
        return False
    return len(a & b) / len(b) >= threshold


def is_safety(text):
    return _has(text, SAFETY_WORDS)


def is_noise(category, title, description=""):
    """기술적으로 의견을 낼 거리가 없거나 애드센스에 맞지 않는 기사인지."""
    text = f"{title} {description}"
    if _has(title, NOISE_WORDS) or _has(text, BLOCKED_WORDS):
        return True
    if category in CONSTRUCTION_CATEGORIES or category in ("bim", "dynamo_automation", "four_d_five_d"):
        if _has(title, CONSTRUCTION_INCIDENT_WORDS):
            return True
    elif _has(title, IT_INCIDENT_WORDS):
        return True
    if category == "construction_real" and (_has(title, REAL_ESTATE_AD_WORDS) or REAL_ESTATE_AD_RE.search(title)):
        return True
    # 안전 기사는 기준이 바뀌었거나 새 기술이 들어간 것만
    if is_safety(title) and not _has(title, SAFETY_TECH_WORDS):
        return True
    return False


def is_relevant(category, title, description=""):
    profile = PROFILES.get(category, {})
    groups = profile.get("require") or []
    in_title = profile.get("title_groups", 1)
    text = f"{title} {description}"
    return all(_has(title if index < in_title else text, group) for index, group in enumerate(groups))


def fit(category, title):
    """제목에 이 카테고리의 말이 몇 개 있는지."""
    words = {word for group in PROFILES[category]["require"] for word in group}
    return _count(title, words)


def owner(title, description=""):
    """이 기사를 둘 카테고리. 어느 카테고리에도 맞지 않으면 None."""
    best = None
    for category in CATEGORY_PRIORITY:
        if not accepts(category, title, description):
            continue
        value = fit(category, title)
        if best is None or value > best[0]:
            best = (value, category)
    return best[1] if best else None


def accepts(category, title, description=""):
    title, description = clean(title), clean(description)
    if not title or is_noise(category, title, description):
        return False
    if not is_relevant(category, title, description):
        return False
    # 기술·제도 내용이 하나도 없는 기사는 의견을 더할 거리가 없다.
    text = f"{title} {description}"
    return _count(text, TECH_WORDS) + _count(text, POLICY_WORDS) > 0


def score(category, article, now):
    text = f"{article['title']} {article['description']}"
    tech = min(_count(text, TECH_WORDS), 3)
    policy = min(_count(text, POLICY_WORDS), 2)
    business = 0 if category == "construction_real" else min(_count(article["title"], BUSINESS_WORDS), 2)
    hours = max(0.0, (now - article["published_at"]).total_seconds() / 3600)
    recency = 2 if hours <= 24 else 1 if hours <= 72 else 0 if hours <= 7 * 24 else -2
    return 3 * min(article["outlets"], 5) + 2 * tech + 2 * policy + recency - 2 * business


def queries_for(category, today=None):
    """늘 쓰는 검색어 FIXED_QUERIES개 + 날짜마다 바뀌는 나머지."""
    queries = list(PROFILES.get(category, {}).get("queries") or [])
    fixed, rest = queries[:FIXED_QUERIES], queries[FIXED_QUERIES:]
    if rest:
        offset = (today or timezone.localdate()).toordinal() % len(rest)
        rest = rest[offset:] + rest[:offset]
    return (fixed + rest)[:QUERIES_PER_DAY]


def _parse_date(value):
    from email.utils import parsedate_to_datetime

    try:
        parsed = parsedate_to_datetime(str(value or ""))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.get_current_timezone())
    return parsed.astimezone(timezone.get_current_timezone())


def _domain(url):
    from urllib.parse import urlparse

    return urlparse(str(url or "")).netloc.lower().removeprefix("www.")


def _fetch(query):
    # 네이버 키 확인, 호출 간격(429 방지), 재시도는 기존 함수를 그대로 쓴다.
    from .naver_news import _cbl_v24_fetch_page

    return _cbl_v24_fetch_page(query=query, start=1, display=PAGE_SIZE)


def rank(category, raw_items, now=None):
    """네이버 기사 목록을 거르고, 같은 소식을 묶고, 중요한 순서로 놓는다."""
    now = now or timezone.localtime()
    oldest = now - timedelta(days=DAYS)
    articles = []
    seen_urls = set()
    for raw in raw_items:
        title = clean(raw.get("title"))
        description = clean(raw.get("description"))
        url = str(raw.get("originallink") or raw.get("link") or "").strip()
        published_at = _parse_date(raw.get("pubDate"))
        if not title or not url or url in seen_urls or published_at is None or published_at < oldest:
            continue
        seen_urls.add(url)
        # 다른 카테고리에 더 맞는 기사는 그쪽에 둔다(같은 소식이 여러 카테고리에 겹치지 않게).
        if owner(title, description) != category:
            continue
        articles.append({
            "title": title,
            "description": description,
            "url": url,
            "domain": _domain(url),
            "published_at": published_at,
        })

    # 같은 소식끼리 묶는다. 여러 언론이 다룬 소식일수록 중요하다.
    similarity = story_similarity([clean(raw.get("title")) for raw in raw_items])
    stories = [
        [articles[index] for index in story]
        for story in group_stories([article["title"] for article in articles], similarity)
    ]

    candidates = []
    for story in stories:
        outlets = len({article["domain"] for article in story})
        lead = max(story, key=lambda article: (
            _count(f"{article['title']} {article['description']}", TECH_WORDS),
            len(article["description"]),
        ))
        candidate = dict(lead, outlets=outlets, category=category)
        candidate["score"] = score(category, candidate, now)
        candidates.append(candidate)
    candidates.sort(key=lambda item: (item["score"], item["published_at"]), reverse=True)

    picked = []
    per_domain = {}
    safety = 0
    for candidate in candidates:
        if per_domain.get(candidate["domain"], 0) >= MAX_PER_DOMAIN:
            continue
        if is_safety(candidate["title"]):
            if safety >= MAX_SAFETY:
                continue
            safety += 1
        per_domain[candidate["domain"]] = per_domain.get(candidate["domain"], 0) + 1
        picked.append(candidate)
        if len(picked) >= MAX_CANDIDATES:
            break
    return picked


def collect(category):
    """카테고리의 중요한 최근 기사(최대 MAX_CANDIDATES개). 쓸 수 없으면 빈 목록."""
    if not ENABLED or category not in PROFILES:
        return []
    cache = _cache()
    cached = cache.get(_cache_key(category))
    if cached is not None:
        return [dict(item) for item in cached]

    raw_items = []
    failures = 0
    queries = queries_for(category)
    for query in queries:
        try:
            raw_items.extend(_fetch(query))
        except Exception as error:
            failures += 1
            print("[NEWS_SEARCH_ERROR]", f"category={category}", f"query={query}", f"{type(error).__name__}: {error}")
    if failures == len(queries):
        return []

    picked = rank(category, raw_items)
    cache.set(_cache_key(category), picked, CACHE_SECONDS if picked else EMPTY_CACHE_SECONDS)
    print("[NEWS_SEARCH]", f"category={category}", f"raw={len(raw_items)}", f"picked={len(picked)}")
    return [dict(item) for item in picked]


def as_issue(candidate):
    """trending_topics가 쓰는 이슈 모양으로 바꾼다."""
    text = candidate["title"]
    if candidate.get("description"):
        text += f" — {candidate['description'][:120]}"
    return {
        "category": candidate["category"],
        "text": text,
        "source": {"uri": candidate["url"], "title": candidate["title"]},
        "origin": "news",
        "outlets": candidate.get("outlets", 1),
    }


def as_recommendation(candidate, now=None):
    """기존 네이버 뉴스 추천(키워드=기사 제목) 모양으로 바꾼다. GPT 주제가 없을 때만 쓰인다."""
    now = now or timezone.localtime()
    published_at = candidate["published_at"]
    when = "오늘 기사" if published_at.date() == now.date() else "최근 기사"
    return {
        "category": CATEGORY_LABELS.get(candidate["category"], candidate["category"]),
        "category_slug": candidate["category"],
        "keyword": candidate["title"][:160],
        "description": candidate.get("description", "")[:200],
        "reason": f"네이버 뉴스 · {when} · 본문 생성 전 팩트체크",
        "source": candidate["domain"],
        "source_url": candidate["url"],
        "published_at": published_at.isoformat(),
    }
