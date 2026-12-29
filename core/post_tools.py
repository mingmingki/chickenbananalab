"""글 아래 '이 글과 같이 쓰면 좋은 도구' 상자 (2026-12-19 "수익화 하게해줘 홍보도 제대로").

검색으로 글 하나만 읽고 나가는 사람을 사이트의 무료 도구(계산기·양식·수량산출·CAD)와
ABCHICKEND 앱(Calculator Pro: 앱 광고 + Pro 구매)으로 이어 준다.

- 글 제목·태그·카테고리에 맞는 것만 최대 2개. 맞는 게 없으면 상자를 내지 않는다.
- 설명은 각 도구 화면이 스스로 쓰는 말만 빌려 쓴다(없는 기능을 약속하지 않는다).
- 누르면 /go/tool/<key>/?from=<글 번호> 를 거쳐 가며 사람의 클릭만 하루 단위로 센다.
"""
import re

from django.db import transaction
from django.db.models import F, Sum
from django.urls import reverse
from django.utils import timezone

from . import calculators as calc
from .mobile_apps import APP_BY_KEY, store_url
from .worksite_forms import FORM_BY_SLUG

APP_STORE_URL = store_url("app")
CLEANER_STORE_URL = store_url("cleaner")  # 2026-12-22 수익 엔진: App Store에 나온 두 번째 앱
STORE_KEYS = set(APP_BY_KEY)  # 앱 목록은 core/mobile_apps.py
CAMPAIGN_MAX = 40  # App Store 캠페인 이름 길이 한도
MAX_ITEMS = 2

# 계산기 slug → 제목·태그에서 찾는 말
CALC_WORDS = {
    "concrete": ("콘크리트", "레미콘", "타설", "슬럼프"),
    "rebar-weight": ("철근", "배근", "정착길이", "이음길이"),
    "formwork": ("거푸집", "형틀"),
    "brick": ("벽돌", "조적", "블록쌓기"),
    "mortar": ("레미탈", "몰탈", "모르타르", "미장"),
    "floor-screed": ("방통", "방바닥", "기포콘크리트", "기포 콘크리트"),
    "tile": ("타일", "줄눈"),
    "earthwork": ("토공", "토량", "터파기", "성토", "절토", "되메우기"),
    "area": ("면적", "평수", "평형", "제곱미터"),
}
# 양식 slug → 찾는 말
FORM_WORDS = {
    "daily-report": ("작업일보", "공사일보"),
    "weekly-schedule": ("공정표", "주간 공정", "공정관리", "공정 관리"),
    "meeting-minutes": ("회의록",),
    "photo-sheet": ("사진대지", "사진 대지"),
    "tbm-log": ("TBM", "작업 전 안전", "안전점검회의"),
    "risk-assessment": ("위험성평가", "위험성 평가"),
    "formwork-shoring-check": ("동바리",),
    "material-inspection": ("자재 검수", "자재검수", "반입 검사"),
    "inspection-request": ("검측",),
    "rebar-inspection": ("배근 검사", "배근검사", "철근 검측"),
    "concrete-pour-record": ("타설 기록", "타설일지", "타설 일지"),
}
QUANTITY_WORDS = ("수량산출", "물량산출", "물량 산출", "수량 산출", "적산", "내역서", "물량")
CAD_WORDS = ("CAD", "캐드", "DWG", "dwg", "도면")
FORMS_WORDS = ("양식", "서식", "견적서", "체크리스트", "일지")
CALC_HINT_WORDS = ("계산", "산출", "단가", "견적", "수량", "물량", "면적", "환산")
# 현장 사진·휴대폰 용량 이야기 → 사진·동영상 정리 앱
CLEANER_WORDS = ("현장 사진", "공사 사진", "사진대지", "사진 대지", "사진 정리", "사진정리", "저장공간", "저장 공간", "용량 부족",
                 "아이폰", "iPhone", "아이패드", "iPad", "스크린샷", "중복 사진")
# 용량 줄이기 이야기 → 압축 앱. '압축'만으로 찾으면 콘크리트 압축강도 글에 걸리므로 쓰지 않는다.
COMPRESSOR_WORDS = ("용량 줄이", "용량줄이", "사진 압축", "사진압축", "동영상 압축", "동영상압축", "영상 압축", "사진 용량", "동영상 용량",
                    "이미지 용량", "첨부 용량", "용량 제한", "용량 초과")

# Only precise product intent; no generic "영어", "사진" or "PDF" matches.
APP_PROMOTION_WORDS = {
    "pdf": ("아이패드 PDF", "아이폰 PDF", "iPad PDF", "PDF 필기", "PDF 서명"),
    "notes": ("아이패드 필기", "필기 앱", "필기앱", "노트 앱", "디지털 노트 필기", "note taking app"),
    "camera": ("필름 카메라", "필름카메라", "카메라 필터", "레트로 카메라", "film camera"),
    "chess": ("체스 게임", "체스 퍼즐", "체스 배우", "체스 규칙", "체스 대국", "chess puzzle"),
    "hangul": ("유아 한글", "한글 놀이", "한글 따라 쓰기", "한글 따라쓰기", "한글 학습", "한글떼기"),
    "english": ("유아 영어", "알파벳 따라 쓰기", "파닉스 놀이", "영어 놀이", "ABC phonics", "alphabet tracing"),
    "pc-pdf": ("PDF 뷰어", "PDF 페이지 추출", "PDF 인쇄", "PDF 이미지 저장", "pdf viewer"),
    "pc-ss": ("화면 녹화", "화면 캡처", "스크린 녹화", "screen recording", "screen capture"),
    "pc-zip": ("ZIP 압축", "압축 파일 풀기", "압축파일 풀기", "압축 해제 프로그램", "zip extractor"),
}
PC_ITEMS = {
    "pc-pdf": ("ABCHICKEND PDF", "PDF 열기·검색·인쇄·페이지 추출", "pdf", "▤"),
    "pc-ss": ("ABCHICKEND SS", "PC 화면 캡처·녹화", "ss", "◉"),
    "pc-zip": ("ABCHICKEND ZIP", "압축 파일 만들기·풀기", "zip", "▧"),
}
# 양식 모음은 건설 현장 글에만 (전세 계약 '체크리스트' 같은 부동산 글에는 내지 않는다)
SITE_WORK_CATEGORIES = {"architecture", "construction_work", "construction_tech", "bim", "four_d_five_d", "dynamo_automation"}

# 카테고리별로 아무 낱말도 안 맞을 때 내는 기본 도구 (부동산·시장 소식 글은 없음)
CATEGORY_DEFAULTS = {
    "construction_work": ("forms", "calc"),
    "construction_tech": ("calc", "forms"),
    "bim": ("quantity", "cad"),
    "four_d_five_d": ("quantity", "cad"),
    "dynamo_automation": ("cad", "quantity"),
    "program": ("cad", "app"),
    "tool_recommend": ("app", "cad"),
}


def _calc_item(slug):
    tool = calc.BY_SLUG.get(slug)
    if not tool:
        return None
    ko = tool["ko"]
    return {"title": ko["name"], "text": ko["lead"], "cta": "계산하기", "icon": tool.get("icon") or "＝",
            "url": reverse("calc_tool", args=[slug])}


def _form_item(slug):
    form = FORM_BY_SLUG.get(slug)
    if not form:
        return None
    return {"title": f"{form['title']} 양식", "text": f"{form['summary']} · PDF·한글·Word", "cta": "받기", "icon": "▤",
            "url": reverse("worksite_form", args=[slug])}


def _fixed_item(key):
    if key == "calc":
        return {"title": "무료 건설 계산기", "text": "콘크리트·철근·타일·토량·면적을 치수만 넣고 바로 계산해요.",
                "cta": "계산하기", "icon": "＝", "url": reverse("calc_hub")}
    if key == "forms":
        return {"title": "무료 건설 양식", "text": "작업일보·위험성평가·검측 요청서 등을 PDF·한글·Word로 받아요.",
                "cta": "받기", "icon": "▤", "url": reverse("worksite_forms")}
    if key == "quantity":
        return {"title": "AI 구조도면 수량산출 (BETA)", "text": "도면 업로드부터 AI 판독, 도면 근거 검토, 엑셀 정리까지.",
                "cta": "살펴보기", "icon": "▦", "url": reverse("quantity_main")}
    if key == "cad":
        return {"title": "ABCHICKEND CAD", "text": "설치 없이 웹에서 DWG 도면을 열어 보는 CAD.",
                "cta": "열기", "icon": "◫", "url": reverse("webcad_tool")}
    if key in PC_ITEMS:
        name,description,anchor,icon=PC_ITEMS[key]
        return {"title":name,"text":description+" · 무료 PC 프로그램 안내","cta":"프로그램 보기","icon":icon,
                "url":reverse("program_download_page")+"#pd-"+anchor}
    if key in APP_BY_KEY:
        app = APP_BY_KEY[key]
        return {"title": app["name"], "text": app["box_text"], "cta": "App Store", "icon": app["box_icon"], "url": store_url(key)}
    return None


def item_for(key):
    """키(calc-concrete, form-daily-report, calc, forms, quantity, cad, 앱 키)의 상자 항목. 모르는 키는 None."""
    key = str(key or "")
    if key.startswith("calc-"):
        found = _calc_item(key[5:])
    elif key.startswith("form-"):
        found = _form_item(key[5:])
    else:
        found = _fixed_item(key)
    if found:
        found = {**found, "key": key}
    return found


def _has(text, words):
    for word in words:
        if re.fullmatch(r"[A-Za-z]+", word):
            if re.search(rf"(?<![A-Za-z]){re.escape(word)}(?![A-Za-z])", text, re.I):
                return True
        elif word in text:
            return True
    return False


def keys_for(post):
    """글에 맞는 도구 키를 맞는 순서대로(최대 MAX_ITEMS개)."""
    title = str(getattr(post, "title", "") or "")
    tags = str(getattr(post, "tags", "") or "")
    target = str(getattr(post, "target_keyword", "") or "")
    text = " ".join((title, tags, target))
    picked = []

    def add(key):
        if key not in picked and len(picked) < MAX_ITEMS and item_for(key):
            picked.append(key)

    # 1) 콕 집어 맞는 계산기·양식 (제목에 있는 것을 먼저)
    for source in (title, text):
        for slug, words in CALC_WORDS.items():
            if _has(source, words):
                add(f"calc-{slug}")
        for slug, words in FORM_WORDS.items():
            if _has(source, words):
                add(f"form-{slug}")
    # 2) 수량산출·CAD·양식 모음
    if _has(text, QUANTITY_WORDS):
        add("quantity")
    if _has(text, CAD_WORDS):
        add("cad")
    if _has(text, FORMS_WORDS) and str(getattr(post, "category", "") or "") in SITE_WORK_CATEGORIES:
        add("forms")
    if _has(text, COMPRESSOR_WORDS):
        add("compressor")
    if _has(text, CLEANER_WORDS):
        add("cleaner")
    for key, words in APP_PROMOTION_WORDS.items():
        if _has(text, words):
            add(key)
    # 3) 카테고리 기본
    for key in CATEGORY_DEFAULTS.get(str(getattr(post, "category", "") or ""), ()):
        add(key)
    # 4) 계산 이야기인데 자리가 남으면 계산기 앱
    if _has(text, CALC_HINT_WORDS):
        add("app")
    return picked


def pick(post):
    """글 상세 화면용 항목 목록. 누르면 /go/tool/<key>/?from=<글 번호> 로 간다."""
    if not getattr(post, "pk", None):
        return []
    items = []
    for key in keys_for(post):
        found = item_for(key)
        href = reverse("post_tool_go", args=[key]) + f"?from={post.pk}"
        items.append({**found, "href": href, "external": found["url"].startswith("http")})
    return items


def destination(key, post_id=None):
    """누른 뒤 보낼 주소. App Store 앱은 APPLE_CAMPAIGN_PROVIDER_TOKEN이 있으면 글 번호를 캠페인 이름으로 붙인다
    (App Store Connect에서 글마다 설치·구매를 본다)."""
    from urllib.parse import urlencode

    from django.conf import settings

    found = item_for(key)
    if not found:
        return None
    token = str(getattr(settings, "APPLE_CAMPAIGN_PROVIDER_TOKEN", "") or "").strip()
    if key not in STORE_KEYS or not token:
        return found["url"]
    campaign = f"main-post-{post_id}" if post_id else "main"
    return found["url"] + "?" + urlencode({"pt": token, "ct": campaign[:CAMPAIGN_MAX], "mt": "8"})


def record_click(key, post_id=None, *, now=None):
    """도구 클릭을 오늘 집계에 1 더한다."""
    from .post_tools_models import PostToolClick

    if not item_for(key):
        return False
    day = timezone.localdate(now or timezone.now())
    post_id = post_id if isinstance(post_id, int) and post_id > 0 else None
    with transaction.atomic():
        row, _ = PostToolClick.objects.get_or_create(day=day, tool=key[:40], post_id=post_id)
        PostToolClick.objects.filter(pk=row.pk).update(clicks=F("clicks") + 1)
    return True


def click_summary(days=7, *, now=None, limit=8):
    """최근 days일 도구별 클릭 수 (많은 순)."""
    from datetime import timedelta

    from .post_tools_models import PostToolClick

    since = timezone.localdate(now or timezone.now()) - timedelta(days=days - 1)
    rows = (PostToolClick.objects.filter(day__gte=since).values("tool").annotate(n=Sum("clicks")).order_by("-n", "tool")[:limit])
    out = []
    for row in rows:
        found = item_for(row["tool"])
        out.append({"tool": row["tool"], "title": found["title"] if found else row["tool"], "clicks": row["n"]})
    return out
