"""App Store에 나온 ABCHICKEND 앱 목록 (2026-12-26 "어플홍보를 좀하자").

/program/download/ 의 모바일 칸과 글 아래 도구 상자(core/post_tools.py)가 같이 쓴다.
새 앱이 승인되면 여기에 한 줄만 더하고 아이콘을 static/core/images/apps/<icon>.webp 로 넣는다.

- 설명은 App Store 소개글에 있는 기능만 쓴다. 유료(PRO) 기능은 PRO라고 적는다.
- key는 /go/tool/<key>/ 클릭 집계 이름이다. "app"(계산기)은 예전 집계와 이어지도록 그대로 둔다.
"""

MOBILE_APPS = [
    {
        "key": "app",
        "icon": "calculator",
        "store_id": "6846139109",
        "name": "ABCHICKEND Calculator Pro",
        "tagline": "공학용 · 건설 계산까지 되는 계산기",
        "features": [
            "일상에 필요한 기본 계산과 공학용 계산",
            "단위 변환 15종, 건설·금융·도형 등 전문 계산 도구 44개",
            "PRO: 손글씨로 수식을 쓰는 필기 계산, 광고 없음",
        ],
        "requires": "iOS 17 이상",
        "note": "무료 다운로드 · PRO는 선택 구매(앱 내 구입, 한 번 결제)",
        "box_text": "iPhone·iPad 계산기 · 공학용 계산, 단위 변환, 건설 계산 도구 · 무료(PRO 한 번 구매)",
        "box_icon": "⌗",
    },
    {
        "key": "pdf",
        "icon": "pdf-pro",  # 화면 위치 이름(#pd-pdf-pro)도 된다. #pd-pdf 는 PC 프로그램이 쓴다.
        "store_id": "6852885685",
        "name": "ABCHICKEND PDF PRO",
        "tagline": "PDF 읽기 · 필기 · 문서 정리",
        "features": [
            "여러 PDF를 탭으로 열어 두고 파일 이름과 글자 검색",
            "펜·형광펜·밑줄로 표시하기, 사진과 스캔으로 PDF 만들기",
            "PRO: 고친 내용 저장, 합치기·나누기, 서명, 글자 인식(OCR), 광고 없음",
        ],
        "requires": "iOS 17 이상",
        "note": "무료 다운로드 · PRO는 선택 구매(앱 내 구입, 한 번 결제)",
        "box_text": "iPhone·iPad PDF 앱 · 읽기와 필기, 글자 검색, 사진과 스캔으로 PDF 만들기 · 무료(PRO 한 번 구매)",
        "box_icon": "▥",
    },
    {
        "key": "notes",
        "icon": "notes",
        "store_id": "6852309766",
        "name": "ABCHICKEND NOTES PRO",
        "tagline": "필기 노트 · PDF 필기와 녹음",
        "features": [
            "Apple Pencil이나 손가락으로 쓰는 노트, 개수 제한 없음",
            "PDF 위에 필기, 식 뒤에 =를 쓰면 답, 쓰면서 녹음하고 다시 듣기",
            "PRO: 녹음 시간 제한 없음, 손글씨 검색, 용지 73가지, 광고 없음",
        ],
        "requires": "iOS 18 이상",
        "note": "무료 다운로드 · PRO는 선택 구매(앱 내 구입, 한 번 결제)",
        "box_text": "iPhone·iPad 필기 노트 · PDF 필기, = 뒤에 답, 녹음 다시 듣기 · 무료(PRO 한 번 구매)",
        "box_icon": "✎",
    },
    {
        "key": "compressor",
        "icon": "compressor",
        "store_id": "6850429385",
        "name": "ABCHICKEND COMPRESSOR PRO",
        "tagline": "사진 · 동영상 용량 줄이기",
        "features": [
            "접수 사이트에 맞춰 200KB처럼 정한 용량으로 사진 줄이기",
            "메신저와 메일에 맞게 동영상 줄이기, 원본은 그대로",
            "PRO: 개수 제한 없는 일괄 압축, 4K, 광고 없음",
        ],
        "requires": "iOS 18 이상",
        "note": "무료 다운로드 · PRO는 선택 구매(앱 내 구입, 한 번 결제)",
        "box_text": "iPhone·iPad 사진·동영상 용량 줄이기 · 200KB처럼 정한 용량에 맞추기 · 무료(PRO 한 번 구매)",
        "box_icon": "⇲",
    },
    {
        "key": "cleaner",
        "icon": "cleaner",
        "store_id": "6847222019",
        "name": "ABCHICKEND PHOTO CLEANER PRO",
        "tagline": "사진 정리 · 저장공간 확보",
        "features": [
            "똑같은 사진, 흐린 사진, 스크린샷, 큰 동영상 찾기",
            "밀어서 남길 사진과 지울 사진 고르기, 지우기 전 한 번 더 확인",
            "PRO: 비슷한 사진 정리, 중복 연락처 합치기, 광고 없음",
        ],
        "requires": "iOS 17 이상",
        "note": "무료 다운로드 · PRO는 선택 구매(앱 내 구입, 한 번 결제)",
        "box_text": "iPhone·iPad 사진·동영상 정리 · 똑같은 사진, 흐린 사진, 스크린샷, 큰 동영상 찾기 · 무료(PRO 한 번 구매)",
        "box_icon": "▣",
    },
    {
        "key": "camera",
        "icon": "camera",
        "store_id": "6849810116",
        "name": "ABCHICKEND CAMERA PRO",
        "tagline": "필름 느낌 카메라 · 사진 보정",
        "features": [
            "필름 필터 90종을 화면으로 보면서 바로 촬영",
            "얼굴 스티커, 메이크업, 네 컷 사진, 날짜 표시",
            "PRO: 잡티·물체 지우개, 여러 장 한 번에 보정, 광고 없음",
        ],
        "requires": "iOS 17 이상",
        "note": "무료 다운로드 · PRO는 선택 구매(앱 내 구입, 한 번 결제)",
        "box_text": "iPhone·iPad 필름 카메라 · 필터 90종, 얼굴 스티커, 네 컷 사진 · 무료(PRO 한 번 구매)",
        "box_icon": "◉",
    },
    {
        "key": "chess",
        "icon": "chess",
        "store_id": "6840839326",
        "name": "ABCHICKEND Chess",
        "tagline": "배우면서 두는 체스",
        "features": [
            "컴퓨터와 연습, 한 기기로 둘이서, 온라인 대국",
            "규칙부터 배우는 단계별 강의와 체스 퍼즐",
            "연습과 강의는 로그인 없이 오프라인에서도",
        ],
        "requires": "iOS 16 이상",
        "note": "완전 무료 · 광고 없음 · 앱 내 구입 없음",
        "box_text": "iPhone·iPad 체스 · 컴퓨터 대국, 온라인 대국, 강의와 퍼즐 · 완전 무료, 광고 없음",
        "box_icon": "♞",
    },
    {
        "key": "hangul",
        "icon": "hangul",
        "store_id": "6851550390",
        "name": "ABCHICKEND 한글",
        "tagline": "3~7세 한글 놀이 · 쓰기와 첫 낱말",
        "features": [
            "획 순서대로 따라 쓰기, 소리 찾기, 글자 만들기",
            "그림 낱말 카드, 이야기책, 게임, 색칠, 가나다 악기 (로그인 없이 바로)",
            "전체 이용권: 낱말 473개, 이야기책 60권, 게임 10가지, 광고 없음",
        ],
        "requires": "iOS 17 이상",
        "note": "무료 다운로드 · 전체 이용권은 선택 구매(앱 내 구입, 한 번 결제)",
        "box_text": "iPhone·iPad 유아 한글 · 따라 쓰기, 소리 찾기, 낱말 카드, 이야기책 · 무료(전체 이용권 한 번 구매)",
        "box_icon": "가",
    },
    {
        "key": "english",
        "icon": "english",
        "store_id": "6852311258",
        "name": "ABCD English",
        "tagline": "3~6세 영어 놀이 · 알파벳과 첫 단어",
        "features": [
            "알파벳 따라 쓰기, 글자 소리 듣기, 단어 만들기",
            "그림책 읽기, 노래, 색칠, 낱말 놀이 (화면과 음성은 모두 영어)",
            "전체 이용권: 단어 카드 435개, 그림책 30편, 놀이 10가지, 광고 없음",
        ],
        "requires": "iOS 17 이상",
        "note": "무료 다운로드 · 전체 이용권은 선택 구매(앱 내 구입, 한 번 결제)",
        "box_text": "iPhone·iPad 유아 영어 · 알파벳 따라 쓰기, 글자 소리, 그림책, 노래 · 무료(전체 이용권 한 번 구매)",
        "box_icon": "Aa",
    },
]

APP_BY_KEY = {app["key"]: app for app in MOBILE_APPS}


def store_url(key):
    # Country-neutral official URL: visitors go to their own storefront, not a forced KR store.
    return "https://apps.apple.com/app/id" + APP_BY_KEY[key]["store_id"]


def page_apps():
    """다운로드 페이지용 목록. 주소는 App Store 공식 주소, 누르면 /go/tool/ 이 클릭을 센다."""
    from django.urls import reverse

    return [{**app, "store_url": store_url(app["key"]), "href": reverse("post_tool_go", args=[app["key"]]),
             "icon_path": f"core/images/apps/{app['icon']}.webp"} for app in MOBILE_APPS]
