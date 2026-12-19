"""7차 사업 후보와 100점 평가. 8차 중복 방지 검사도 여기서 한다.

점수는 다섯 항목 × 20점. 항목마다 근거 종류를 남긴다.
- data: 공개 API에서 실제로 받은 값(출처·날짜 표시)
- internal: ABCHICKEND가 이미 가진 기술·서비스 목록(내부 자료)
- estimate: AI 추정(규칙 기반). 실측이 생기면 그 부분은 실측으로 바뀐다.
"""
import re
from datetime import timedelta

from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from django.utils.text import slugify

from .business_hq_models import BusinessMarketSignal, BusinessOpportunity, BusinessResearchRun

CRITERIA = [
    ("difficulty", "개발 난이도", "쉬울수록 높음"),
    ("cost", "초기 비용", "적게 들수록 높음"),
    ("competition", "경쟁 강도", "경쟁이 약할수록 높음"),
    ("revenue", "수익 가능성", "높을수록 높음"),
    ("reuse", "기술 활용도", "기존 기술을 많이 쓸수록 높음"),
]
BASIS_LABELS = {"data": "실측", "mixed": "실측+추정", "internal": "내부 자료", "estimate": "AI 추정"}
BASIS_SHORT = {"data": "실측", "mixed": "혼합", "internal": "내부", "estimate": "추정"}
SHORT_LABELS = {"difficulty": "난이도", "cost": "비용", "competition": "경쟁", "revenue": "수익", "reuse": "기술"}

# ABCHICKEND가 이미 만들어 운영 중인 기술 (내부 자료).
SKILLS = {
    "ios": "iOS SwiftUI 앱 개발 (Calculator Pro 출시 등)",
    "storekit": "StoreKit 인앱 결제",
    "admob": "AdMob 앱 광고",
    "pdf": "PDF 처리 (PDF PRO)",
    "vision": "카메라·이미지 처리 (CAMERA PRO)",
    "photos": "사진 보관함 정리 (CLEANER PRO)",
    "macapp": "macOS 앱",
    "django": "Django 웹 서비스 운영 (abchickend.com)",
    "gpt": "GPT 글쓰기·검수 파이프라인",
    "video": "쇼츠 영상 자동 제작 엔진",
    "bim": "BIM·IFC 해석 (BIM PRO)",
    "cad": "CAD·DWG 처리",
    "takeoff": "자동 수량산출",
    "calc": "건설 계산기·양식",
    "payments": "나이스페이 결제 연동 (샌드박스)",
    "affiliate": "쿠팡 파트너스 제휴",
}
NEW_SKILLS = {
    "integrations": "외부 서비스 연결 커넥터",
    "web_editor": "드래그형 웹 편집기",
    "price_data": "공식 상품 가격 데이터 API",
    "srs": "간격 반복 학습 알고리즘",
    "tts": "음성 합성 API",
}
# 사이트에 이미 있는 기능. 같은 사업을 새로 만들지 않도록 비교한다.
SITE_FEATURES = {
    "자동 수량산출": ("/quantity/", ["quantity", "takeoff", "estimating", "수량"]),
    "AI 구인구직": ("/job/", ["job", "career", "구직", "채용"]),
    "AI 쇼츠 편집기": ("/shorts/", ["shorts", "video", "쇼츠", "영상"]),
    "디지털 상품 제작실": ("/dashboard/business-center/digital/", ["digital", "template", "download"]),
    "BIM PRO": ("/bim-pro/", ["bim", "ifc"]),
    "건설 실무도구": ("/tools/", ["construction app", "site diary", "daily report", "실무"]),
}
APP_ALIASES = {
    "PDF PRO": ["pdf"], "CAMERA PRO": ["camera", "photo", "사진", "카메라", "beauty"],
    "CLEANER PRO": ["cleaner", "storage", "duplicate", "정리"], "CALCULATOR PRO": ["calculator", "계산"],
    "PLANNER PRO": ["planner", "todo", "habit", "일정"], "CHESS": ["chess"],
}

F = "free"
P = "paid"
LIBRARY = [
    dict(key="pdf-offline-toolkit", title="오프라인 PDF 편집·변환", title_en="Offline PDF editor & converter",
         category="문서·생산성", customer="PDF를 자주 고치는 직장인·학생", platform="ios",
         problem="무료 PDF 편집기는 워터마크, 파일 업로드, 무거운 구독 결제가 많다.",
         problem_en="Free PDF editors add watermarks, force uploads or push heavy subscriptions.",
         keywords=["pdf editor", "pdf converter", "pdf"], references=["pdfgear"],
         skills=["ios", "pdf", "storekit", "macapp"], effort_weeks=3, cost_krw=150000,
         cost_items=["디자인 자산", "테스트 기기 시간"], competition="high", revenue="mid", existing=["PDF PRO"],
         features=[("PDF 보기·주석·형광펜", "View, annotate and highlight", F), ("페이지 합치기·나누기·회전", "Merge, split and rotate pages", F),
                   ("사진·스캔 → PDF", "Photos and scans to PDF", F), ("문자 인식(OCR) 후 검색", "OCR and search", P),
                   ("여러 파일 일괄 변환", "Batch conversion", P), ("전자서명 무제한 보관", "Unlimited saved signatures", P)],
         price_hint="월 2,900원 또는 평생 19,000원 (가설)"),
    dict(key="ai-product-photo", title="소상공인 상품사진 배경 정리", title_en="Product photo background cleaner",
         category="사진·커머스", customer="스마트스토어·쿠팡 판매자", platform="ios",
         problem="상품 사진 배경 지우기와 마켓 규격 맞추기를 매번 손으로 한다.",
         problem_en="Sellers remove backgrounds and resize product photos by hand for every marketplace.",
         keywords=["background remover", "product photo", "remove background"], references=["photoroom"],
         skills=["ios", "vision", "storekit"], effort_weeks=4, cost_krw=300000,
         cost_items=["기기 내 배경 분리(추가 API 없음)", "마켓 규격 템플릿 제작"], competition="high", revenue="high",
         existing=["CAMERA PRO"],
         features=[("기기 안에서 배경 지우기", "On-device background removal", F), ("흰 배경·그림자 자동", "White background with soft shadow", F),
                   ("마켓별 사진 규격 저장", "Marketplace size presets", F), ("여러 장 한 번에 처리", "Batch processing", P),
                   ("브랜드 배경·로고 템플릿", "Brand background templates", P), ("고해상도 내보내기", "High-resolution export", P)],
         price_hint="월 4,900원 (가설)"),
    dict(key="smb-automation", title="소상공인 주문·문의 자동 정리", title_en="Order & inquiry inbox for small shops",
         category="업무 자동화", customer="1~5인 온라인 판매자·학원·공방", platform="web",
         problem="주문과 문의가 메일·폼·메신저에 흩어져 놓치고, 매번 표에 옮겨 적는다.",
         problem_en="Orders and questions are scattered across email, forms and chat, then copied into sheets by hand.",
         keywords=["workflow automation", "zapier alternative", "automation"], references=["zapier"],
         skills=["django", "gpt"], new_skills=["integrations"], effort_weeks=8, cost_krw=1500000,
         cost_items=["외부 연동 개발", "서버 작업 큐", "문의 분류 AI 호출비"], competition="high", revenue="high", existing=[],
         features=[("메일·폼 문의 한곳에 모으기", "Collect emails and form entries in one inbox", F), ("주문·문의 자동 분류", "Auto-label orders and questions", F),
                   ("구글 시트로 내보내기", "Export to Google Sheets", F), ("답장 초안 AI 작성", "AI reply drafts", P),
                   ("자동 규칙 무제한", "Unlimited automation rules", P), ("팀원 함께 쓰기", "Team seats", P)],
         price_hint="월 9,900원 (가설)"),
    dict(key="form-builder-kr", title="한국어 노코드 신청서·설문 빌더", title_en="No-code forms for Korean teams",
         category="웹 SaaS", customer="강사·모임 운영자·소규모 업체", platform="web",
         problem="기본 설문 도구는 디자인과 결제 연결이 약하고, 해외 폼 빌더는 한국 결제가 불편하다.",
         problem_en="Basic form tools lack design and payments; global builders don't support Korean payment methods.",
         keywords=["form builder", "online forms", "survey"], references=["tally"],
         skills=["django", "payments"], new_skills=["web_editor"], effort_weeks=6, cost_krw=800000,
         cost_items=["편집기 개발", "결제 연동 검수"], competition="mid", revenue="mid", existing=[],
         features=[("문서처럼 쓰는 폼 편집", "Doc-style form editor", F), ("응답 무제한·CSV 내보내기", "Unlimited responses with CSV export", F),
                   ("조건 질문", "Conditional questions", F), ("신청비 결제 연결", "Collect payments", P),
                   ("내 도메인·로고 제거", "Custom domain, no branding", P), ("응답 알림·자동 메일", "Notifications and auto emails", P)],
         price_hint="월 6,900원 (가설)"),
    dict(key="job-application-tracker", title="구직 지원 현황 관리", title_en="Job application tracker",
         category="커리어", customer="이직·취업 준비생", platform="ios",
         problem="지원한 회사, 마감일, 면접 일정이 표와 메모에 흩어져 놓친다.",
         problem_en="Applications, deadlines and interviews are scattered across sheets and notes.",
         keywords=["job tracker", "job application", "job search"], references=["huntr"],
         skills=["django", "gpt", "ios"], effort_weeks=4, cost_krw=300000,
         cost_items=["캘린더 연동", "이력서 문장 AI 호출비"], competition="mid", revenue="mid", existing=["AI 구인구직"],
         features=[("지원 현황 보드", "Kanban board of applications", F), ("마감·면접 알림", "Deadline and interview reminders", F),
                   ("공고 링크 저장", "Save job links", F), ("공고 맞춤 자기소개 초안", "Tailored cover-letter drafts", P),
                   ("면접 질문 연습", "Interview practice", P), ("지원 통계", "Application analytics", P)],
         price_hint="월 3,900원 (가설)"),
    dict(key="creator-storefront", title="디지털 상품 간편 판매 페이지", title_en="Simple storefront for digital products",
         category="크리에이터 커머스", customer="PDF·템플릿·강의를 파는 1인 크리에이터", platform="web",
         problem="국내 결제로 파일을 바로 파는 간단한 도구가 부족하고, 정산과 다운로드 관리가 번거롭다.",
         problem_en="Creators lack a simple way to sell files with local payments and manage downloads.",
         keywords=["sell digital products", "gumroad alternative", "digital downloads"], references=["gumroad"],
         skills=["django", "payments"], effort_weeks=6, cost_krw=1000000,
         cost_items=["PG 가맹 심사(조건 미확인)", "약관·환불 정책 검토"], competition="mid", revenue="high",
         existing=["디지털 상품 제작실"],
         features=[("상품 페이지 만들기", "Product page builder", F), ("구매 후 파일 자동 전달", "Automatic file delivery", F),
                   ("판매 통계", "Sales analytics", F), ("할인 코드", "Discount codes", P),
                   ("구독형 상품", "Memberships", P), ("내 도메인", "Custom domain", P)],
         price_hint="판매 수수료 5% (가설)"),
    dict(key="flashcards-study", title="암기 카드·간격 반복 학습", title_en="Flashcards with spaced repetition",
         category="교육", customer="수험생·어학 학습자", platform="ios",
         problem="직접 만든 단어장을 간격 반복으로 외우고 싶지만 기존 앱은 광고·구독이 무겁다.",
         problem_en="Learners want spaced repetition for their own decks without heavy ads or subscriptions.",
         keywords=["flashcards", "spaced repetition", "vocabulary"], references=["quizlet"],
         skills=["ios", "storekit", "admob", "gpt"], new_skills=["srs"], effort_weeks=4, cost_krw=200000,
         cost_items=["학습 알고리즘 검증", "예문 생성 AI 호출비"], competition="high", revenue="mid", existing=[], related=["PLANNER PRO"],
         features=[("카드 만들기·사진 넣기", "Create cards with photos", F), ("간격 반복 복습", "Spaced repetition reviews", F),
                   ("오늘 복습 알림", "Daily review reminders", F), ("AI 예문·뜻 자동 채우기", "AI examples and meanings", P),
                   ("광고 제거", "No ads", P), ("기기 간 동기화", "Sync across devices", P)],
         price_hint="평생 9,900원 (가설)"),
    dict(key="price-drop-alert", title="가격 변동 기록·하락 알림", title_en="Price history & drop alerts",
         category="쇼핑", customer="온라인 쇼핑 이용자", platform="web",
         problem="같은 상품의 가격 변동을 몰라 비쌀 때 산다.",
         problem_en="Shoppers can't see price history and buy at the wrong time.",
         keywords=["price tracker", "price drop", "price history"], references=["keepa"],
         skills=["django", "affiliate"], new_skills=["price_data"], effort_weeks=6, cost_krw=600000,
         cost_items=["공식 제휴 가격 API만 사용(무단 수집 금지)", "알림 발송"], competition="mid", revenue="mid", existing=[],
         features=[("관심 상품 등록", "Watch products", F), ("가격 그래프", "Price history chart", F),
                   ("목표가 알림", "Target-price alerts", F), ("알림 무제한", "Unlimited alerts", P),
                   ("카테고리 최저가 리포트", "Category low-price reports", P)],
         price_hint="무료 + 제휴 수익 (가설)"),
    dict(key="construction-takeoff", title="건설 물량 자동산출 서비스", title_en="Construction quantity takeoff",
         category="건설·BIM", customer="중소 건설사 공무·견적 담당", platform="web",
         problem="도면에서 물량을 뽑는 데 며칠씩 걸리고 검토 근거가 남지 않는다.",
         problem_en="Quantity takeoff from drawings takes days and leaves no audit trail.",
         keywords=["quantity takeoff", "construction estimating", "bim"], references=[],
         skills=["django", "takeoff", "cad", "bim", "gpt"], effort_weeks=4, cost_krw=300000,
         cost_items=["현장 학습 데이터 검수", "서버 메모리"], competition="low", revenue="high", existing=["자동 수량산출", "BIM PRO"],
         features=[("도면 올리면 물량 초안", "Upload drawings, get draft quantities", F), ("산출 근거 표", "Audit table", F),
                   ("엑셀 내보내기", "Excel export", F), ("현장 맞춤 학습", "Site-specific learning", P),
                   ("여러 도면 일괄 산출", "Batch takeoff", P), ("BIM 물량 비교", "BIM quantity comparison", P)],
         price_hint="월 29,000원 (가설)"),
    dict(key="invoice-quote-kr", title="프리랜서 견적서·거래명세서", title_en="Quotes & invoices for freelancers",
         category="업무 문서", customer="프리랜서·1인 사업자", platform="ios",
         problem="견적서와 거래명세서를 엑셀에서 매번 다시 만든다.",
         problem_en="Freelancers rebuild quotes and invoices in spreadsheets every time.",
         keywords=["invoice maker", "invoice generator", "estimate maker"], references=[],
         skills=["ios", "pdf", "django", "storekit"], effort_weeks=3, cost_krw=150000,
         cost_items=["양식 디자인", "세금 표기 검수"], competition="high", revenue="mid", existing=[], related=["PDF PRO"],
         features=[("견적서·명세서 양식", "Quote and invoice templates", F), ("PDF로 보내기", "Send as PDF", F),
                   ("거래처 저장", "Client list", F), ("로고·도장 넣기", "Logo and stamp", P),
                   ("월별 매출 정리", "Monthly revenue summary", P), ("양식 무제한", "Unlimited documents", P)],
         price_hint="평생 12,000원 (가설)"),
    dict(key="blog-to-shorts", title="블로그 글 → 쇼츠 영상 자동 제작", title_en="Turn blog posts into short videos",
         category="콘텐츠 자동화", customer="블로그 운영자·소상공인 마케터", platform="web",
         problem="글은 있는데 쇼츠로 다시 만들 시간이 없다.",
         problem_en="People have written posts but no time to turn them into short videos.",
         keywords=["text to video", "video generator", "shorts maker"], references=[],
         skills=["django", "gpt", "video"], new_skills=["tts"], effort_weeks=5, cost_krw=1200000,
         cost_items=["음성 합성 비용", "영상 렌더링 서버"], competition="high", revenue="mid", existing=["AI 쇼츠 편집기"],
         features=[("글 주소 넣으면 대본", "Script from a post URL", F), ("자막 맞춘 30초 영상", "30-second captioned video", F),
                   ("세로·가로 규격", "Vertical and horizontal formats", F), ("AI 음성 여러 개", "More AI voices", P),
                   ("워터마크 제거", "No watermark", P), ("한 달 영상 무제한", "Unlimited videos", P)],
         price_hint="월 9,900원 (가설)"),
    dict(key="household-budget", title="가계 월간 예산·지출 기록", title_en="Monthly household budget",
         category="생활 금융", customer="가계 예산을 직접 정리하는 가족", platform="ios",
         problem="계좌 연동 가계부는 부담스럽고, 손으로 쓰는 예산표는 합계가 번거롭다.",
         problem_en="Bank-linked budget apps feel intrusive; manual sheets are tedious.",
         keywords=["budget planner", "expense tracker", "budget"], references=[],
         skills=["ios", "storekit", "admob"], effort_weeks=2, cost_krw=100000,
         cost_items=["디자인"], competition="high", revenue="low", existing=[], related=["디지털 상품 제작실"],
         features=[("항목별 예산·지출", "Budgets by category", F), ("월말 차액 보기", "Month-end difference", F),
                   ("반복 지출", "Recurring expenses", P), ("가족과 함께 쓰기", "Family sharing", P)],
         price_hint="평생 4,900원 (가설)"),
    dict(key="site-daily-report", title="현장 작업일보 모바일", title_en="Construction daily report app",
         category="건설·BIM", customer="현장 기사·소장", platform="ios",
         problem="작업일보와 현장 사진 정리를 퇴근 후 따로 한다.",
         problem_en="Site engineers write daily reports and sort photos after hours.",
         keywords=["construction daily report", "site diary", "construction app"], references=[],
         skills=["ios", "calc", "django", "pdf"], effort_weeks=4, cost_krw=200000,
         cost_items=["현장 시험 사용"], competition="low", revenue="mid", existing=[], related=["디지털 상품 제작실", "건설 실무도구"],
         features=[("오늘 작업·인원·장비 기록", "Log work, crew and equipment", F), ("사진에 위치·공종 표시", "Tag photos by area and trade", F),
                   ("작업일보 PDF", "Daily report PDF", F), ("주간 공정 자동 정리", "Weekly progress summary", P),
                   ("팀 공유", "Team sharing", P)],
         price_hint="월 9,900원 (가설)"),
    dict(key="ai-doc-translate", title="PDF 문서 번역·요약 (한↔영)", title_en="PDF translate & summarize",
         category="문서·AI", customer="해외 자료를 읽는 실무자·학생", platform="ios",
         problem="긴 영문 PDF를 번역기에 나눠 붙이느라 서식과 시간이 날아간다.",
         problem_en="People paste long PDFs into translators piece by piece and lose formatting and time.",
         keywords=["pdf translator", "document translation", "summarize pdf"], references=["pdfgear"],
         skills=["pdf", "gpt", "ios", "django", "storekit"], effort_weeks=4, cost_krw=900000,
         cost_items=["번역·요약 AI 호출비", "긴 문서 처리 서버"], competition="mid", revenue="mid", existing=["PDF PRO"],
         features=[("PDF 요약 3줄", "Three-line summary", F), ("한↔영 쪽별 번역", "Page-by-page KO↔EN translation", F),
                   ("원문 나란히 보기", "Side-by-side view", F), ("긴 문서 무제한", "Unlimited long documents", P),
                   ("용어집 지정", "Custom glossary", P)],
         price_hint="월 4,900원 (가설)"),
]
LIBRARY_BY_KEY = {entry["key"]: entry for entry in LIBRARY}
# 불만·신제품 제목을 후보에 묶을 때 쓰는 연관어 (경쟁 서비스 이름 포함). 조사 검색어는 keywords 첫 항목만 쓴다.
MATCH_TERMS = {
    "pdf-offline-toolkit": ["pdf", "acrobat", "pdfgear"],
    "ai-product-photo": ["background remov", "product photo", "photoroom", "remove.bg"],
    "smb-automation": ["zapier", "workflow automation", "automate", "n8n", "make.com"],
    "form-builder-kr": ["form builder", "typeform", "google forms", "survey", "tally"],
    "job-application-tracker": ["job application", "job search", "job hunt", "cover letter", "huntr"],
    "creator-storefront": ["gumroad", "digital product", "storefront", "lemon squeezy", "sell online"],
    "flashcards-study": ["flashcard", "anki", "quizlet", "spaced repetition", "vocabulary", "study"],
    "price-drop-alert": ["price track", "price drop", "price history", "keepa", "camelcamelcamel"],
    "construction-takeoff": ["takeoff", "construction estimat", "bim", "quantity survey"],
    "invoice-quote-kr": ["invoice", "quote maker", "estimate maker", "billing"],
    "blog-to-shorts": ["shorts", "text to video", "video generator", "reels", "tiktok"],
    "household-budget": ["budget", "expense track", "ynab", "personal finance"],
    "site-daily-report": ["daily report", "site diary", "jobsite", "construction app"],
    "ai-doc-translate": ["translat", "deepl", "summarize pdf"],
}


def match_terms(opportunity):
    return [*opportunity.keywords, *MATCH_TERMS.get(opportunity.key, [])]
DEFAULT_INPUTS = dict(effort_weeks=6, cost_krw=1000000, cost_items=["사장님 입력 후보 · 기본 추정"],
                      competition="mid", revenue="mid", existing=[], related=[], features=[], new_skills=[], platform="web",
                      price_hint="가격 미정", problem_en="", title_en="")
LEVEL = {"low": 0, "mid": 1, "high": 2}


def inputs(opportunity):
    return {**DEFAULT_INPUTS, **LIBRARY_BY_KEY.get(opportunity.key, {})}


def seed_library():
    created = 0
    for entry in LIBRARY:
        _, new = BusinessOpportunity.objects.get_or_create(key=entry["key"], defaults=dict(
            title=entry["title"], title_en=entry["title_en"], category=entry["category"], customer=entry["customer"],
            problem=entry["problem"], keywords=entry["keywords"], references=entry["references"], skills=entry["skills"]))
        created += new
    return created


# ---------------------------------------------------------------------------
# 점수

def _part(score, basis, note, sources=()):
    return dict(score=int(max(0, min(20, round(score)))), basis=basis, note=note, sources=list(sources))


def _day(moment):
    return timezone.localtime(moment).date().isoformat() if moment else ""


def score_difficulty(opportunity, data):
    missing = [NEW_SKILLS.get(s, s) for s in data["new_skills"]] + [s for s in opportunity.skills if s not in SKILLS]
    value = 20 - 2 * data["effort_weeks"] - 2 * len(missing)
    note = f"예상 개발 {data['effort_weeks']}주 (추정)"
    if missing:
        note += " · 새로 익힐 기술: " + ", ".join(missing)
    return _part(max(2, value), "estimate", note)


def score_cost(data):
    cost = data["cost_krw"]
    value = 20 if cost <= 100_000 else 16 if cost <= 500_000 else 12 if cost <= 1_000_000 else 8 if cost <= 3_000_000 else 4
    return _part(value, "estimate", f"초기 비용 약 {cost:,}원 (추정) · " + ", ".join(data["cost_items"]))


def competitors(opportunity, now):
    since = now - timedelta(days=30)
    return list(BusinessMarketSignal.objects.filter(source="appstore", topic=opportunity.key, observed_at__gte=since)
                .order_by("-observed_at")[:15])


def score_competition(opportunity, data, now):
    rows = competitors(opportunity, now)
    counts = sorted((r.metrics.get("rating_count") or 0 for r in rows), reverse=True)[:10]
    if rows:
        total = sum(counts)
        value = 18 if total < 1_000 else 15 if total < 10_000 else 11 if total < 100_000 else 7 if total < 500_000 else 4 if total < 2_000_000 else 2
        top = max(rows, key=lambda r: r.metrics.get("rating_count") or 0)
        note = f"App Store(미국) '{opportunity.keywords[0]}' 상위 {len(counts)}개 앱 평점 수 합계 {total:,}건"
        return _part(value, "data", note, [dict(label=f"최다 평점 앱: {top.title}", url=top.url, date=_day(top.observed_at))]), total
    value = {"low": 15, "mid": 10, "high": 5}[data["competition"]]
    return _part(value, "estimate", f"경쟁 {('약함', '보통', '강함')[LEVEL[data['competition']]]} (추정) · 실측 전"), None


def demand_hits(opportunity):
    run = BusinessResearchRun.objects.filter(query=f"demand:{opportunity.key}", status="ok").first()
    return (run.total_hits, run.started_at) if run else (None, None)


def score_revenue(opportunity, data, market_size, now):
    from .business_cases import CASES
    parts, sources, kinds = [], [], set()
    # 1) 참고 사례가 실제로 돈을 받고 있는지 (공식 가격 페이지 확인값) — 6점
    verified = [CASES[k] for k in opportunity.references if k in CASES and CASES[k].get("paid_verified")]
    if verified:
        parts.append(6)
        kinds.add("data")
        for case in verified[:2]:
            sources.append(dict(label=f"{case['name']} 공식 가격", url=case["pricing_url"], date=case["checked_on"]))
    else:
        parts.append(2 + 2 * LEVEL[data["revenue"]])
        kinds.add("estimate")
    # 2) 시장 크기: 경쟁 앱 평점 수 — 5점
    if market_size is not None:
        parts.append(5 if market_size >= 500_000 else 4 if market_size >= 100_000 else 3 if market_size >= 10_000 else 2 if market_size >= 1_000 else 1)
        kinds.add("data")
    else:
        parts.append((1, 3, 4)[LEVEL[data["revenue"]]])
        kinds.add("estimate")
    # 3) 관심·불만: Hacker News 1년 글 수 + 불만 글 — 5점
    hits, at = demand_hits(opportunity)
    complaints = BusinessMarketSignal.objects.filter(kind="complaint", topic=opportunity.key).count()
    if hits is not None:
        base = 5 if hits >= 2000 else 4 if hits >= 500 else 3 if hits >= 100 else 2 if hits >= 20 else 1 if hits else 0
        parts.append(min(5, base + min(2, complaints)))
        kinds.add("data")
        sources.append(dict(label=f"Hacker News 1년 관련 글 {hits:,}건 · 불만 글 {complaints}건",
                            url="https://hn.algolia.com/?query=" + opportunity.keywords[0].replace(" ", "+"), date=_day(at)))
    else:
        parts.append(1 + LEVEL[data["revenue"]])
        kinds.add("estimate")
    # 4) 우리 실적: 연결된 앱의 확인 매출·클릭 — 4점 (없으면 0, 미확인)
    own = 0
    if opportunity.project_id:
        from .business_company_models import BusinessFinanceRecord
        if BusinessFinanceRecord.objects.filter(project_id=opportunity.project_id, kind="revenue", status="confirmed").exists():
            own = 4
            kinds.add("data")
    parts.append(own)
    basis = "data" if kinds == {"data"} else "mixed" if "data" in kinds else "estimate"
    note = f"참고 사례 {parts[0]}/6 · 시장 크기 {parts[1]}/5 · 관심·불만 {parts[2]}/5 · 우리 실적 {parts[3]}/4"
    return _part(sum(parts), basis, note, sources)


def score_reuse(opportunity):
    """필요 기술 중 이미 가진 비율. 새로 익힐 기술(new_skills)도 분모에 넣는다."""
    required = list(dict.fromkeys([*opportunity.skills, *inputs(opportunity)["new_skills"]]))
    owned = [s for s in required if s in SKILLS]
    if not required:
        return _part(0, "internal", "필요 기술 미입력 · 미확인")
    note = f"보유 기술 {len(owned)}/{len(required)}: " + ", ".join(SKILLS[s].split(" (")[0] for s in owned)
    missing = [NEW_SKILLS.get(s, s) for s in required if s not in SKILLS]
    if missing:
        note += " · 없음: " + ", ".join(missing)
    return _part(20 * len(owned) / len(required), "internal", note)


def score(opportunity, *, now=None):
    now = now or timezone.now()
    data = inputs(opportunity)
    competition, market_size = score_competition(opportunity, data, now)
    parts = dict(difficulty=score_difficulty(opportunity, data), cost=score_cost(data), competition=competition,
                 revenue=score_revenue(opportunity, data, market_size, now), reuse=score_reuse(opportunity))
    opportunity.scores = parts
    opportunity.total = min(100, sum(p["score"] for p in parts.values()))
    opportunity.scored_at = now
    opportunity.overlap = overlap(opportunity)
    opportunity.save(update_fields=["scores", "total", "scored_at", "overlap", "updated_at"])
    return opportunity


def score_all(*, now=None):
    seed_library()
    count = 0
    for opportunity in BusinessOpportunity.objects.exclude(status="dropped"):
        score(opportunity, now=now)
        count += 1
    return count


def breakdown(opportunity):
    """화면용: 항목 이름·점수·근거 배지."""
    rows = []
    for key, label, hint in CRITERIA:
        part = (opportunity.scores or {}).get(key) or dict(score=0, basis="estimate", note="아직 평가 전", sources=[])
        rows.append(dict(key=key, label=label, hint=hint, **part, basis_label=BASIS_LABELS.get(part["basis"], part["basis"]),
                         short=SHORT_LABELS[key], basis_short=BASIS_SHORT.get(part["basis"], ""), pct=part["score"] * 5))
    return rows


# ---------------------------------------------------------------------------
# 8차: 기존 앱·서비스와 겹치는지

def _tokens(text):
    return {t for t in re.split(r"[^0-9a-z가-힣]+", (text or "").lower()) if len(t) >= 2}


def overlap(opportunity):
    """기존 앱·사이트 기능·디지털 상품·진행 중 사업과 겹치는지. existing = 확장 우선(high), related = 일부 겹침(mid).
    이 후보 자신의 기획서로 만든 앱은 비교하지 않는다."""
    from .business_digital_models import BusinessDigitalProduct
    from .business_flow_models import BusinessProject
    data = inputs(opportunity)
    existing = {e.upper() for e in data["existing"]}
    related = {e.upper() for e in data["related"]}
    words = {w.lower() for w in opportunity.keywords} | _tokens(" ".join(opportunity.keywords))
    own = set(opportunity.plans.exclude(project=None).values_list("project_id", flat=True))
    if opportunity.project_id:
        own.add(opportunity.project_id)
    matches = []

    def level(name, hits, strong_hits):
        if name.upper() in existing or strong_hits:
            return "high"
        return "mid" if hits or name.upper() in related else None

    for project in BusinessProject.objects.filter(is_active=True).exclude(pk__in=own):
        aliases = set(APP_ALIASES.get(project.name.upper(), []))
        text = _tokens(" ".join([project.name, project.summary, project.facts]))
        hits = sorted({w for w in words if w in aliases or w in text})
        found = level(project.name, hits, len(hits) >= 2)
        if found:
            matches.append(dict(kind="앱", name=project.name, hits=hits, level=found,
                                url=f"/dashboard/business-center/flow/app/{project.pk}/"))
    for name, (url, aliases) in SITE_FEATURES.items():
        hits = sorted({w for w in words if any(a in w for a in aliases)})
        found = level(name, hits, False)
        if found:
            matches.append(dict(kind="사이트 기능", name=name, hits=hits, level=found, url=url))
    for product in BusinessDigitalProduct.objects.all():
        hits = sorted(words & _tokens(product.title + " " + product.key.replace("-", " ")))
        if product.key == opportunity.key or len(hits) >= 2:
            matches.append(dict(kind="디지털 상품", name=product.title, hits=hits, level="high", url="/dashboard/business-center/digital/"))
    for other in BusinessOpportunity.objects.exclude(pk=opportunity.pk).filter(status__in=("planned", "building", "launched")):
        hits = sorted(words & {w.lower() for w in other.keywords})
        if hits:
            matches.append(dict(kind="진행 중 사업", name=other.title, hits=hits, level="mid", url=f"/dashboard/business-center/hq/opportunity/{other.pk}/"))
    matches.sort(key=lambda m: m["level"] != "high")
    level_all = "high" if any(m["level"] == "high" for m in matches) else "mid" if matches else "none"
    first = matches[0] if matches else None
    advice = (f"새로 만들기보다 「{first['name']}」 확장을 먼저 검토하세요." if level_all == "high" else
              f"기존 「{first['name']}」 기능과 일부 겹칩니다. 차별점을 기획서에 적으세요." if level_all == "mid" else "겹치는 기존 앱·서비스 없음")
    return dict(level=level_all, advice=advice, matches=matches[:8])


# ---------------------------------------------------------------------------
# 불만·미충족 수요 → 사업 후보

def complaint_groups(limit=40, days=180):
    """후보로 묶인 불만을 먼저, 그다음 아직 묶이지 않은 최근 불만."""
    since = timezone.now() - timedelta(days=days)
    recent = BusinessMarketSignal.objects.filter(kind="complaint", observed_at__gte=since).order_by("-published_at", "-pk")
    rows = list(recent.exclude(topic="")[:limit]) + list(recent.filter(topic="")[:limit])
    titles = dict(BusinessOpportunity.objects.values_list("key", "title"))
    groups = {}
    for row in rows:
        groups.setdefault(row.topic, []).append(row)
    return [dict(topic=topic, title=titles.get(topic, "분류 전 (새 사업 후보 가능)"), rows=items)
            for topic, items in sorted(groups.items(), key=lambda kv: (kv[0] == "", -len(kv[1])))]


@transaction.atomic
def create_owner_opportunity(*, title, customer, problem, keyword, category, signal=None, skills=()):
    title, customer, problem = title.strip()[:120], customer.strip()[:200], problem.strip()[:1200]
    keyword = re.sub(r"\s+", " ", keyword.strip().lower())[:40]
    if not (2 <= len(title) and customer and problem and re.fullmatch(r"[0-9a-z가-힣 .+#&'-]{2,40}", keyword)):
        raise ValueError("입력값 확인")
    base = slugify(keyword)[:40] or "idea"
    key, n = base, 1
    while BusinessOpportunity.objects.filter(key=key).exists():
        n += 1
        key = f"{base}-{n}"
    opportunity = BusinessOpportunity.objects.create(
        key=key, title=title, category=category.strip()[:40] or "기타", customer=customer, problem=problem,
        origin="signal" if signal else "owner", keywords=[keyword], references=[],
        skills=[x for x in dict.fromkeys(skills) if x in SKILLS], source_signal=signal)
    if signal is not None and not signal.topic:
        BusinessMarketSignal.objects.filter(pk=signal.pk).update(topic=key)
    from .business_research import reclassify
    reclassify([opportunity])
    return score(opportunity)


def ranking(limit=None):
    rows = BusinessOpportunity.objects.exclude(status="dropped").order_by("-total", "key")
    return list(rows[:limit] if limit else rows)


def signal_counts():
    return dict(BusinessMarketSignal.objects.values_list("source").annotate(n=Count("pk")))

