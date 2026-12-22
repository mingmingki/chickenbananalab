"""글 쓰는 AI 직원(시간별 자동글 · 콘텐츠 담당 · 품질 검수)이 함께 지키는 글 규칙.

2026-12-22 애드센스가 두 번째로 "가치가 별로 없는 콘텐츠"로 거절했다. 그때 공개 글 67편 가운데
17편이 정부 계획·예산 발표, 회사 홍보·수주 소식, 제품 출시 소식을 다시 쓴 글이거나, 애플 같은
건설과 상관없는 소식에 "건설·BIM 현장" 이야기를 붙인 글이었다. 사장님 지시로 그런 글을 숨기고
AI 직원들이 다시 쓰지 않게 이 규칙을 넣었다.

- RULES: AI 본부 화면에 보여 주는 규칙(사장님이 읽는 말).
- TOPIC_RULES / WRITING_RULES / REVIEW_CRITICAL: AI에게 주는 지시.
- topic_problem(), title_problem(): 글감과 제목을 AI 없이 먼저 거르는 검사. 걸리면 이유를 돌려준다.
"""
import re

RULES = [
    ("뉴스·보도자료를 옮겨 쓰지 않아요",
     "정부 계획·예산 발표, 회사 홍보·수주 소식, 제품 출시 소식, 평가 결과 발표는 글감으로 쓰지 않아요. "
     "법령·기준·단가가 바뀌어 현장에서 할 일이 달라질 때만, 무엇을 어떻게 바꾸는지 중심으로 써요."),
    ("건설과 상관없는 소식에 건설 이야기를 붙이지 않아요",
     "애플·구글·스마트폰·협업 앱 같은 IT 소식에 \"건설·BIM 현장\"을 억지로 붙인 글은 쓰지 않아요. "
     "IT·도구 분야는 꾸준히 검색되는 사용법 질문만 써요."),
    ("현장에서 바로 쓰는 글만 써요",
     "검색한 실무자가 이 글 하나로 일을 끝낼 수 있게 순서·계산·양식·오류 해결을 써요. "
     "소프트웨어 새 버전도 \"출시 소개\"가 아니라 \"이 기능으로 이 작업을 하는 법\"으로 써요."),
    ("검수에서 막아요",
     "품질 검수 AI 직원은 소식 정리 글과 억지로 건설을 붙인 글을 공개할 수 없는 글로 판정해요."),
]

# 뉴스에서 온 글감도 쓸 수 있는 분야. IT·도구 분야(tech_*, program, tool_recommend)는 검색 수요 글감만 쓴다.
NEWS_OK_CATEGORIES = {
    "construction_work", "construction_tech", "construction_real", "architecture",
    "bim", "dynamo_automation", "four_d_five_d",
}
NEWS_REASON_PREFIXES = ("웹 검색 이슈", "뉴스 이슈")

TOPIC_RULES = (
    "글감 규칙 (사장님 지시, 2026-12-22 애드센스 대응. 다른 기준과 부딪히면 이 규칙을 따른다):\n"
    "- 정부 계획·예산 발표, 회사 홍보·수주·협약·공동검증 소식, 제품·서비스 출시 소식, 기관 평가 결과, 특정 단지·사업장 소식은 주제로 만들지 않는다.\n"
    "- 뉴스에서 온 주제는 법령·기준·고시·단가·품셈이 바뀌어 현장 실무자가 할 일(절차·서류·계산)이 달라질 때만 만들고, "
    "주제문은 '바뀐 뒤 무엇을 어떻게 하는지'로 쓴다.\n"
    "- 건설·BIM 분야가 아닌 IT 소식(스마트폰, 앱스토어, 협업 앱, 일반 AI 서비스)은 뉴스 주제로 만들지 않고, "
    "그런 소식에 건설·BIM 이야기를 붙이지 않는다."
)

WRITING_RULES = (
    "글 규칙 (사장님 지시, 2026-12-22 애드센스 대응):\n"
    "- 발표·보도·공지 내용을 요약하는 글이 아니라, 독자가 현장에서 할 일을 순서·계산·양식으로 끝낼 수 있는 글로 쓴다.\n"
    "- 소식은 첫 문단에 한두 문장으로만 쓰고, 나머지는 실무 절차·판단 기준·예시에 쓴다.\n"
    "- 제목에 '출시', '발표', '확정', '보도', '수주', 금액·가구 수 같은 소식 표현을 앞세우지 말고, 독자가 하려는 일을 쓴다.\n"
    "- 건설과 상관없는 IT 소식에 '건설·BIM 현장' 이야기를 억지로 붙이지 않는다."
)

REVIEW_CRITICAL = (
    "보도자료·발표·회사 소식·제품 출시를 정리한 글(현장에서 할 일이 중심이 아닌 글), "
    "건설·BIM과 관계없는 IT 소식에 건설 이야기를 억지로 붙인 글"
)

# abchickendblog.com에도 같은 규칙을 블로그에 맞게 넣었다(그 저장소의 core/post_rules.py).
# 이 사이트의 글 쓰는 AI 직원(business_writer)이 블로그 글을 쓸 때는 아래 문구를 쓴다.
BLOG_NOTE = (
    "abchickendblog.com 자동글에도 같은 규칙을 블로그에 맞게 넣었어요. 시청률·방송 예고·출연 소식·연예인 근황·"
    "하루 시세 등락·회사 발표 같은 소식 글은 쓰지 않고, 구글 블로그 소식은 국내에서 쓸 수 있는 기능의 사용법만 써요."
)
BLOG_WRITING_RULES = (
    "글 규칙 (사장님 지시, 2026-12-22 애드센스 대응):\n"
    "- 기사·보도자료·회사 발표를 요약하는 글이 아니라, 독자가 이 글로 무엇을 정하고 무엇을 하면 되는지 끝낼 수 있는 글로 쓴다.\n"
    "- 해외 회사의 발표·연구 소식은 국내에서 지금 쓸 수 있는 기능을 쓰는 방법이 있을 때만, 그 사용법을 중심에 둔다. "
    "국내에서 쓸 수 없거나 연구 성과뿐이면 쓰지 않는다.\n"
    "- 소식은 첫 문단에 한두 문장으로만 쓰고, 제목에 '출시', '발표', '공개' 같은 소식 표현을 앞세우지 않는다."
)
BLOG_REVIEW_CRITICAL = (
    "기사·보도자료·회사 발표를 옮긴 것 말고 독자가 쓸 정보가 없는 글, 국내에서 쓸 수 없는 기능이나 연구 성과를 소개한 글"
)
WRITING_RULES_BY_SITE = {"main": WRITING_RULES, "blog": BLOG_WRITING_RULES}
REVIEW_CRITICAL_BY_SITE = {"main": REVIEW_CRITICAL, "blog": BLOG_REVIEW_CRITICAL}

_BRANDS = (
    r"애플|Apple|iOS|iPadOS|macOS|아이폰|iPhone|아이패드|iPad|갤럭시|Galaxy|안드로이드|Android|구글|Google|"
    r"Gemini|제미나이|크롬|Chrome|픽셀|Pixel|앱스토어|App Store|Zoom|줌 |Notion|노션|Slack|슬랙|카카오톡|ChatGPT|챗GPT"
)
_COMPANIES = (
    r"현대건설|삼성물산|GS건설|대우건설|DL이앤씨|포스코이앤씨|현대엔지니어링|롯데건설|현대산업개발|HDC|"
    r"SK에코플랜트|한화건설|호반건설|계룡건설|코오롱글로벌|HL디앤아이|태영건설"
)
_NEWS = [
    (r"보도자료|보도\s*분석|보도에\s*따르면|밝혔다", "보도 내용을 옮긴 글"),
    (r"수주(전|\s*경쟁|\s*1위|\s*실적|\s*순위|액)|[\d.,]+\s*조\s*원?\s*돌파", "회사 수주 소식"),
    (r"(협약|MOU|업무협약|공동\s*검증|공동\s*개발|맞손)", "회사 협력 소식"),
    (r"출시|신제품|정식\s*공개|베타\s*공개", "제품 출시 소식"),
    (r"(계획안|개정안|입법\s*예고)", "확정되지 않은 안을 다룬 소식"),
    (r"(계획|예산|예산안)\s*(\d[\d.,]*\s*(조|억)\s*원?\s*)?(확정|발표|수립)|"
     r"[\d.,]+\s*조\s*원?\s*(규모\s*)?(\S+\s+)?(계획|예산|사업|투입|확정)|예산\s*[\d.,]+\s*조", "정부 계획·예산 발표"),
    (r"매우\s*미흡|평가\s*결과\s*발표|우수\s*기관\s*선정|선정됐|수상", "기관 평가·선정 소식"),
    (r"[\d,]+\s*(만|천)?\s*(가구|세대)(를|을)?\s*(발주|공급|착공|분양|목표|계획|짓)|\d+층\s*·?\s*[\d,]+\s*세대", "특정 사업장 소식"),
    (r"인증[^,，]{0,20}(획득|갱신)", "기관 인증 소식"),
    (r"(구글|Google|메타|Meta|오픈AI|OpenAI|마이크로소프트|Microsoft|엔비디아|NVIDIA|아마존|Amazon|애플|Apple)"
     r"[^,.]{0,12}(발표|연구\s*성과|공개한|공개했)", "해외 회사 발표 소식"),
]


def _company_news(text):
    return re.search(_COMPANIES, text) and re.search(r"도입|확대|공동|개발|수주|선정|협약|발표|보도|돌파|분석|활용", text)


def forced_angle(text):
    """건설과 상관없는 IT 소식에 건설·BIM을 붙였는지. 걸리면 이유, 아니면 빈 문자열."""
    text = str(text or "")
    if not re.search(_BRANDS, text):
        return ""
    construction = re.search(r"건설|BIM|현장|도면|시공", text)
    news = re.search(r"\d+\.\d+|출시|발표|업데이트|신기능|새\s*기능|공개", text)
    leading = re.match(rf"\s*({_BRANDS})[^:：]{{0,40}}[:：]\s*\S", text)
    if construction and (news or leading):
        return "건설과 상관없는 IT 소식에 건설 이야기를 붙인 글"
    return ""


def news_like(text):
    """제목·주제문이 소식 정리형인지. 걸리면 이유, 아니면 빈 문자열."""
    text = str(text or "")
    for pattern, why in _NEWS:
        if re.search(pattern, text):
            return why
    if _company_news(text):
        return "회사 홍보 소식"
    return ""


def title_problem(title):
    """제목 검사(모든 글 쓰는 AI 직원 공통). 걸리면 고칠 점, 아니면 빈 문자열."""
    why = forced_angle(title) or news_like(title)
    return f"글 규칙 위반: {why}. 소식이 아니라 현장에서 할 일을 제목과 본문의 중심에 두세요." if why else ""


def topic_problem(keyword, reason="", category=""):
    """글감 검사(시간별 자동글 추천·대기열). 걸리면 뺄 이유, 아니면 빈 문자열."""
    keyword = str(keyword or "")
    why = forced_angle(keyword)
    if why:
        return why
    if str(reason or "").startswith(NEWS_REASON_PREFIXES):
        if category and category not in NEWS_OK_CATEGORIES:
            return "건설·BIM 밖의 IT 소식"
        why = news_like(keyword)
        if why:
            return why
    return ""
