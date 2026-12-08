"""블로그 카테고리 이름과 카테고리별 주제 범위.

2026-12-08까지 여기 있던 '기본 글감' 풀(GPT로 미리 만들어 둔 상시 주제)은 이전 글과
겹치는 주제가 반복돼 추천과 자동글에서 뺐다. 남은 것은 오늘의 추천(trending_topics)과
뉴스 검색이 함께 쓰는 카테고리 이름·범위뿐이다. AIFallbackTopic 행은 기록으로 DB에 남겨 둔다.
"""


CATEGORY_CHOICES = [
    ("construction_work", "건설실무"),
    ("construction_tech", "건설기술"),
    ("construction_real", "건설부동산"),
    ("bim", "REVIT/BIM"),
    ("dynamo_automation", "Dynamo/자동화"),
    ("four_d_five_d", "4D/5D"),
    ("tech_ai_development", "AI·개발"),
    ("tech_data_security", "데이터·보안"),
    ("tech_server_software", "인터넷·서버·소프트"),
    ("program", "업무용 프로그램"),
    ("tool_recommend", "툴소개/툴추천"),
]

CATEGORY_LABELS = dict(CATEGORY_CHOICES)

CATEGORY_GUIDES = {
    "construction_work": "시공, 공법, 자재, 공정, 원가, 품질, 도면검토, 물량산출 등 건설 현장 기술 실무",
    "construction_tech": "스마트건설, 건설 AI, 로봇, 드론, 디지털트윈, 모듈러, 신공법",
    "construction_real": "분양, 청약, 재건축·재개발, 공사비, 주택공급, 건설부동산",
    "bim": "Revit, BIM 모델링, 패밀리, 템플릿, 협업, 물량산출, 간섭검토, IFC",
    "dynamo_automation": "Dynamo, Revit API, Python, 파라미터, 엑셀 연동, BIM 반복업무 자동화",
    "four_d_five_d": "4D·5D BIM, Navisworks, 공정 시뮬레이션, 수량·원가·공정 연동",
    "tech_ai_development": "생성형 AI, Python, Django, API, 소프트웨어 개발, AI 에이전트",
    "tech_data_security": "데이터 보안, 개인정보, 백업, 인증, 취약점, 랜섬웨어, 권한관리",
    "tech_server_software": "서버, 클라우드, 네트워크, DNS, SSL, IPv4·IPv6, 리눅스, 웹서비스",
    "program": "업무용 프로그램, PDF·파일 관리, 문서 자동화, 화면녹화, 협업 소프트웨어",
    "tool_recommend": "AI·생산성·협업·개발·노코드 도구의 비교, 활용법, 추천 기준",
}
