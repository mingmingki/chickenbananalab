"""7차 참고 사례: 해외 성공 제품의 가격·기능·수익모델·경쟁력.

정적 값은 공식 페이지에서 확인한 날짜(checked_on)와 주소를 함께 둔다. 확인하지 못한 값은
verified=False로 두고 화면에 '미확인'으로 보인다. iOS 앱이 있는 사례는 리서치 직원이
App Store 공개 정보(가격·평점 수)를 따로 받아 실측으로 보여 준다.
"""
from .business_hq_models import BusinessMarketSignal

CHECKED = "2026-12-19"

CASES = {}  # 아래 _case()가 채운다.


def _case(key, **fields):
    fields.setdefault("verified", False)
    fields.setdefault("paid_verified", False)
    fields.setdefault("checked_on", CHECKED)
    fields.setdefault("complaints", [])
    fields.setdefault("prices", [])
    fields.setdefault("features", [])
    fields.setdefault("figure", None)
    fields.setdefault("ios_id", None)
    fields["key"] = key
    CASES[key] = fields


def app_store_ids():
    return [c["ios_id"] for c in CASES.values() if c.get("ios_id")]


def live_app_data():
    rows = BusinessMarketSignal.objects.filter(source="lookup", topic="case")
    return {row.external_id: row for row in rows}


def case_rows():
    live = live_app_data()
    result = []
    for case in CASES.values():
        row = dict(case)
        row["live"] = live.get(case["ios_id"] or "")
        result.append(row)
    return result


# ---------------------------------------------------------------------------
# 공식 페이지 확인값 (2026-12-19 읽기 전용 조사, 가입·양식 제출 없음).
# prices의 ok=False는 공식 페이지에서 확인하지 못한 값이다. lessons는 우리에게 적용할 가설(AI 추정)이다.

def _p(text, ok=True):
    return {"text": text, "ok": ok}


_case("pdfgear", name="PDFgear", category="문서·PDF", url="https://www.pdfgear.com/",
      pricing_url="https://www.pdfgear.com/insights/is-pdfgear-free.htm", model="free", verified=True, paid_verified=False,
      model_note="지금은 전부 무료(투자 기반). 광고·데이터 판매 없음을 밝힘. 유료 고급 기능은 '검토 중'.",
      prices=[_p("유료 요금제 없음 · 가입 없이 무료 (공식 안내)")],
      free_tier="편집·변환·OCR·서명·AI 도우미 모두 무료, 워터마크 없음",
      features=["PDF 편집·주석·변환", "OCR", "PDF와 대화하는 AI 도우미", "전자서명", "합치기·나누기·압축"],
      edge="Acrobat류 구독을 무료로 대체해 검색 유입을 모음",
      complaints=[{"text": "iOS에서 글자 확대 시 서식이 깨진다는 리뷰", "url": "https://apps.apple.com/us/app/id6465897558"},
                  {"text": "'언제까지 무료일지' 의문 (Trustpilot 4.9/5)", "url": "https://www.trustpilot.com/review/pdfgear.com"}],
      ios_id="6465897558",
      figure={"text": "누적 사용자 200만+ (회사 보도자료, 2022, 자체 발표)", "url": "https://www.24-7pressrelease.com/press-release/491072/pdfgear-proudly-announces-the-rollout-of-their-new-pdf-management-tool"},
      lessons="무료 도구로 검색 유입을 먼저 모으는 전략 · PDF PRO 확장 시 '무료 기본 + 일괄 처리 유료' 검토")
_case("photoroom", name="Photoroom", category="사진·커머스", url="https://www.photoroom.com/",
      pricing_url="https://www.photoroom.com/pricing", model="freemium-subscription", verified=True, paid_verified=True,
      model_note="무료 + 크레딧형 Pro·Max·Ultra 구독, 기업 계약, 별도 API 요금",
      prices=[_p("Pro $7.50/월 (연 결제, AI 크레딧 8,000)"), _p("Max $20.99/월 (연 결제)"), _p("Ultra $82.50/월 (연 결제)"),
              _p("월 결제 가격: 페이지 스크립트로만 표시", False)],
      free_tier="기능·크레딧 제한, 개인·비상업용",
      features=["AI 배경 제거", "상품 연출·그림자", "광고용 짧은 영상", "일괄 편집·크기 맞춤", "API"],
      edge="휴대폰 사진 한 장을 판매용 상품 사진으로 바로 바꿔 줌",
      complaints=[{"text": "무료 체험 후 결제·해지 불만 (Trustpilot 3.1/5)", "url": "https://www.trustpilot.com/review/photoroom.com"},
                  {"text": "편집 중 멈춤·종료", "url": "https://www.trustpilot.com/review/photoroom.com"}],
      ios_id="1455009060",
      figure={"text": "'1M+ businesses' (공식 홈페이지, 2026)", "url": "https://www.photoroom.com/"},
      lessons="판매자 사진 작업을 한 번에 · 기기 안 처리로 서버비 없이 상품사진 후보 검토")
_case("zapier", name="Zapier", category="업무 자동화", url="https://zapier.com/",
      pricing_url="https://zapier.com/pricing", model="freemium-subscription", verified=True, paid_verified=True,
      model_note="월 작업량 기준 구독 + 팀 좌석 + 기업 계약",
      prices=[_p("Free $0 · 월 100작업"), _p("Professional $19.99/월부터 (연 결제)"), _p("Team $69/월부터 (연 결제)"),
              _p("월 결제 가격: 페이지에서 확인 못 함", False)],
      free_tier="월 100작업, 2단계 자동화, 1명",
      features=["여러 단계 자동화", "10,000개+ 앱 연결", "AI 에이전트·MCP", "웹훅·조건 분기", "팀 공유·SSO"],
      edge="가장 많은 앱 연결 목록",
      complaints=[{"text": "연간 자동 갱신 후 환불 거절 (Trustpilot 1.2/5)", "url": "https://www.trustpilot.com/review/zapier.com"},
                  {"text": "자동화가 꺼지고 다시 켜지지 않음", "url": "https://www.trustpilot.com/review/zapier.com"}],
      figure={"text": "'3 million+ businesses' (공식 홈페이지, 2026)", "url": "https://zapier.com/"},
      lessons="연결 수 경쟁은 불리 · 소상공인 주문·문의 한 가지 흐름으로 좁혀야 함")
_case("tally", name="Tally", category="폼 빌더", url="https://tally.so/",
      pricing_url="https://tally.so/pricing", model="freemium-subscription", verified=True, paid_verified=True,
      model_note="넓은 무료 + 브랜드 제거·도메인·팀 기능 유료 (공식 블로그: 약 2% 전환)",
      prices=[_p("Free $0"), _p("Pro $24/월 연 결제 · $29 월 결제"), _p("Business $74/월 연 결제 · $89 월 결제")],
      free_tier="폼·응답 무제한(공정 사용), 결제·서명·업로드 포함, Tally 표시",
      features=["문서처럼 쓰는 폼 편집", "조건·계산", "결제·전자서명·업로드", "Notion·시트·API 연동", "EU 호스팅"],
      edge="경쟁사가 유료로 막는 기능을 무료로 넓게 제공, 11명 소규모 팀",
      complaints=[{"text": "환불 불가 정책 (Trustpilot 2.9/5, 표본 20건)", "url": "https://www.trustpilot.com/review/tally.so"}],
      figure={"text": "ARR $5M, 팀 11명, 외부 투자 없음 (공식 블로그, 2026-04-15)", "url": "https://blog.tally.so/the-road-from-4m-to-5m-arr/"},
      lessons="무료를 넓게, 유료는 브랜드·팀 기능만 · 한국어·국내 결제 폼 빌더 후보")
_case("huntr", name="Huntr", category="커리어", url="https://huntr.co/",
      pricing_url="https://huntr.co/pricing", model="freemium-subscription", verified=True, paid_verified=True,
      model_note="무료 지원 현황 관리 + Pro 구독(AI 맞춤 이력서·자기소개서)",
      prices=[_p("Free $0"), _p("Pro $40/월"), _p("Pro 3개월 $90"), _p("Pro 6개월 $160")],
      free_tier="공고 100개 관리, 맞춤 이력서 2개",
      features=["지원 현황 칸반 보드", "크롬 공고 저장·자동 입력", "AI 맞춤 이력서·자기소개서", "면접·연락처 관리"],
      edge="구직 과정 전체를 한곳에서",
      complaints=[{"text": "iOS 앱에서 새 공고 추가 불가 (App Store 리뷰)", "url": "https://apps.apple.com/us/app/id1372389812"},
                  {"text": "실시간 상담 없음 (Trustpilot, 표본 22건)", "url": "https://ca.trustpilot.com/review/huntr.co"}],
      ios_id="1372389812",
      figure={"text": "'500,000+ job seekers' (공식 홈페이지, 2026)", "url": "https://huntr.co/"},
      lessons="모바일 앱이 약한 틈 · 모바일 중심 구직 관리 후보")
_case("gumroad", name="Gumroad", category="크리에이터 커머스", url="https://gumroad.com/",
      pricing_url="https://gumroad.com/pricing", model="transaction-fee", verified=True, paid_verified=True,
      model_note="월 요금 없음, 판매 건당 수수료, 판매자 대신 세금 처리(merchant of record)",
      prices=[_p("직접 판매 10% + $0.50 / 건"), _p("Discover 마켓 판매 30% / 건"), _p("월 요금 없음")],
      free_tier="가입·상품 등록 무료, 판매 시에만 수수료",
      features=["디지털 상품·강의 판매", "멤버십·구독", "세금 대행", "소프트웨어 라이선스 키", "Discover 마켓"],
      edge="월 요금 없이 바로 판매, 세금 처리까지 대행",
      complaints=[{"text": "정산금이 이유 없이 수개월 보류 (Trustpilot 1.4/5)", "url": "https://www.trustpilot.com/review/gumroad.com"},
                  {"text": "사람 상담 연결 어려움", "url": "https://www.trustpilot.com/review/gumroad.com"}],
      ios_id="916819108",
      figure={"text": "지난주 판매자 수익 $1,919,438 (공식 About 실시간 표시, 2026-12-19 확인)", "url": "https://gumroad.com/about"},
      lessons="수수료형은 판매가 있어야 수익 · 정산 신뢰가 핵심 · 국내 결제 판매 페이지 후보")
_case("quizlet", name="Quizlet", category="교육", url="https://quizlet.com/",
      pricing_url="https://apps.apple.com/us/app/id546473125", model="freemium-subscription", verified=False, paid_verified=True,
      model_note="무료 학습 세트 + Plus 등 구독. 웹 가격은 자동 조회 차단(403)으로 미확인",
      prices=[_p("웹 가격: 확인 못 함 (403)", False), _p("App Store 인앱: Plus $9.99 / $44.99 (기간 표시 없음)"),
              _p("App Store 인앱: Plus Unlimited $44.99")],
      free_tier="기본 카드·학습 세트 무료 (세부 구분 미확인)",
      features=["플래시카드·학습 세트", "적응형 학습·모의 시험", "노트로 AI 학습 가이드", "간격 반복"],
      edge="사용자가 만든 방대한 학습 세트와 학생 이용층",
      complaints=[{"text": "핵심 학습 모드 유료 잠금 (Trustpilot 1.4/5)", "url": "https://www.trustpilot.com/review/quizlet.com"},
                  {"text": "카드마다 광고, 앱 멈춤", "url": "https://www.trustpilot.com/review/quizlet.com"}],
      ios_id="546473125",
      figure={"text": "6천만 명 이상 이용 (회사 보도자료, 2026-02-05)", "url": "https://prnewswire.com/news-releases/quizlet-supercharges-studying-with-new-product-innovations-and-strategic-acquisition-302679622.html"},
      lessons="'무료 기능을 잠근다'는 불만이 큼 · 광고 없는 평생 구매 암기 카드 후보")
_case("keepa", name="Keepa", category="쇼핑", url="https://keepa.com/",
      pricing_url="https://keepa.com/data", model="freemium-subscription", verified=False, paid_verified=False,
      model_note="무료 가격 그래프·알림 + 유료 Pro·API. 공식 가격은 스크립트 전용이라 미확인",
      prices=[_p("Pro €29/월 또는 €290/년 (검색엔진 사본, 공식 확인 못 함)", False), _p("API 요금: 확인 못 함", False)],
      free_tier="가격 그래프, 가격 하락·재입고 알림",
      features=["아마존 가격 기록 그래프", "가격 하락·재고 알림", "판매 순위 기록", "바코드 검색", "데이터 API"],
      edge="가장 긴 아마존 가격·순위 기록 데이터",
      complaints=[{"text": "환불 거절 (Trustpilot 1.6/5)", "url": "https://www.trustpilot.com/review/keepa.com"},
                  {"text": "가격 약 50% 인상과 기능 축소", "url": "https://www.trustpilot.com/review/keepa.com"}],
      ios_id="1518541385",
      figure={"text": "크롬 확장 약 500만 사용자 (유료 고객 수 아님)", "url": "https://chromewebstore.google.com/detail/keepa-amazon-price-tracke/neebplgakaahbhdphmkckjjcegoiijjo"},
      lessons="데이터가 자산 · 국내는 공식 제휴 API 없으면 진행 불가")
