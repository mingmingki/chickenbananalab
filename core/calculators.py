"""무료 건설 계산기(/calc/)와 사이트 문의 기록.

계산은 모두 브라우저에서 한다(core/partials/calc_script.html). 서버는 페이지를 그리고,
계산 사용·수량산출 버튼·문의 버튼이 눌린 횟수를 하루 단위로 센다.
"""
import hashlib
import re
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Count, F, Sum
from django.urls import reverse
from django.utils import timezone

from .calc_models import BusinessLead, CalcDailyStat
from .worksite_forms import FORM_BY_SLUG

TOOLS = [
    {
        "slug": "concrete", "icon": "▦",
        "ko": {"name": "콘크리트 물량 계산기", "short": "콘크리트 물량",
               "lead": "부재 크기를 넣으면 콘크리트 ㎥와 레미콘 차량 대수가 바로 나옵니다.",
               "title": "콘크리트 물량 계산기 · 레미콘 차량 대수까지",
               "meta": "슬래브·기둥·보·벽·기초 크기를 넣으면 콘크리트 물량(㎥)과 할증 포함 물량, 레미콘 차량 대수를 바로 계산합니다. 원형 기둥도 됩니다."},
        "en": {"name": "Concrete volume calculator", "short": "Concrete volume",
               "lead": "Enter member sizes to get concrete in m³ and the number of ready-mix trucks.",
               "title": "Concrete volume calculator with ready-mix trucks",
               "meta": "Concrete volume in m³ for slabs, columns, beams, walls and footings, with waste allowance and ready-mix truck count."},
    },
    {
        "slug": "rebar-weight", "icon": "≋",
        "ko": {"name": "철근 중량 계산기", "short": "철근 중량",
               "lead": "규격·길이·개수로 철근 무게를 kg과 톤으로 계산합니다.",
               "title": "철근 중량 계산기 · D10~D51 단위중량",
               "meta": "이형철근 규격(D10~D51), 길이, 개수를 넣으면 철근 중량을 kg과 톤으로 계산합니다. 규격별 단위중량(kg/m)과 할증 포함 중량을 함께 보여 줍니다."},
        "en": {"name": "Rebar weight calculator", "short": "Rebar weight",
               "lead": "Rebar weight in kg and tonnes from bar size, length and count.",
               "title": "Rebar weight calculator · D10 to D51",
               "meta": "Weight of deformed bars D10 to D51 in kg and tonnes from length and count, with unit weights and waste allowance."},
    },
    {
        "slug": "formwork", "icon": "▭",
        "ko": {"name": "거푸집 면적 계산기", "short": "거푸집 면적",
               "lead": "슬래브·기둥·보·벽·기초의 거푸집 면적(㎡)을 부재별로 계산합니다.",
               "title": "거푸집 면적 계산기 · 슬래브 기둥 보 벽 기초",
               "meta": "슬래브, 기둥, 보, 벽, 기초 크기를 넣으면 거푸집 면적(㎡)을 부재별 합계와 함께 계산합니다. 보는 슬래브 두께만큼 옆면을 빼고 계산합니다."},
        "en": {"name": "Formwork area calculator", "short": "Formwork area",
               "lead": "Formwork area in m² for slabs, columns, beams, walls and footings.",
               "title": "Formwork area calculator",
               "meta": "Formwork contact area in m² for slabs, columns, beams, walls and footings, with subtotals by member."},
    },
    {
        "slug": "brick", "icon": "▤",
        "ko": {"name": "벽돌 수량 계산기", "short": "벽돌 수량",
               "lead": "벽 크기와 쌓기 두께로 필요한 벽돌 장수를 계산합니다.",
               "title": "벽돌 수량 계산기 · 0.5B 1.0B 1.5B 2.0B",
               "meta": "벽 길이와 높이, 개구부, 쌓기 두께(0.5B~2.0B)를 넣으면 표준형 벽돌(190×90×57) 장수를 할증 포함으로 계산합니다."},
        "en": {"name": "Brick quantity calculator", "short": "Brick count",
               "lead": "Number of bricks from wall size and wall thickness.",
               "title": "Brick quantity calculator",
               "meta": "Number of standard bricks (190×90×57) for a wall from its size, openings and thickness (0.5B to 2.0B), with waste allowance."},
    },
    {
        "slug": "area", "icon": "◫",
        "ko": {"name": "평수 계산기", "short": "평수·면적",
               "lead": "㎡와 평을 바꾸고, 방 크기로 면적을 더해 평수를 구합니다.",
               "title": "평수 계산기 · ㎡ 평 변환과 방 면적 합계",
               "meta": "㎡를 평으로, 평을 ㎡로 바로 바꾸고 방이나 구역의 가로·세로를 넣어 전체 면적과 평수를 계산합니다. 1평은 3.3058㎡입니다."},
        "en": {"name": "Pyeong area calculator", "short": "Pyeong & m²",
               "lead": "Convert m² and pyeong, and add up room sizes.",
               "title": "Pyeong calculator · m² to pyeong",
               "meta": "Convert square metres to pyeong (Korean area unit, 3.3058 m²) and back, and add up room areas."},
    },
]
SLUGS = [tool["slug"] for tool in TOOLS]
BY_SLUG = {tool["slug"]: tool for tool in TOOLS}

# 이형철근 공칭 단면적(㎠) × 강재 7.85 g/㎤ = 단위중량(kg/m). KS D 3504 표의 값과 같다.
REBAR_KG_PER_M = {
    "D10": 0.560, "D13": 0.995, "D16": 1.56, "D19": 2.25, "D22": 3.04, "D25": 3.98,
    "D29": 5.04, "D32": 6.23, "D35": 7.51, "D38": 8.95, "D41": 10.5, "D51": 15.9,
}
# 표준형 벽돌(190×90×57, 줄눈 10mm) 1㎡당 정미 장수.
BRICKS_PER_M2 = {"0.5B": 75, "1.0B": 149, "1.5B": 224, "2.0B": 298}
PYEONG_M2 = 400 / 121

UI = {
    "ko": {
        "hub": "건설 계산기", "hub_title": "건설 계산기 · 콘크리트 철근 거푸집 벽돌 평수",
        "hub_lead": "현장에서 자주 쓰는 물량 계산을 무료로. 가입 없이 바로 씁니다.",
        "hub_meta": "콘크리트 물량, 철근 중량, 거푸집 면적, 벽돌 수량, 평수를 무료로 계산하는 건설 계산기 모음입니다. 가입 없이 바로 쓸 수 있습니다.",
        "open": "계산하기", "inputs": "입력", "result": "결과", "count": "개수", "label": "이름",
        "add": "+ 줄 추가", "remove": "삭제", "loss": "할증률 (%)", "copy": "결과 복사", "copied": "복사됨",
        "copy_fail": "복사하지 못했어요", "reset": "처음 값으로", "net": "정미량", "with_loss": "할증 포함",
        "subtotal": "부재별", "type": "종류", "more": "다른 계산기", "how": "계산 방법",
        "q_title": "구조도면이 있다면 한 번에", "q_text": "CAD·PDF 구조도면을 올리면 콘크리트·거푸집·철근 수량을 엑셀로 정리합니다.",
        "q_button": "AI 수량산출 보기", "beta": "베타",
        "c_title": "회사 업무에 맞춘 자동화", "c_text": "물량 집계, 도면 정리, 엑셀 반복 작업을 회사 방식에 맞춰 자동으로 만들어 드립니다.",
        "c_button": "자동화 문의하기",
        "m3": "㎥", "m2": "㎡", "kg": "kg", "ton": "톤", "piece": "장", "pyeong": "평",
        # 콘크리트
        "box": "직육면체", "cyl": "원기둥", "w": "가로 (m)", "d": "세로 (m)", "h": "높이·두께 (m)", "dia": "지름 (m)",
        "truck": "레미콘 1대 (㎥)", "trucks": "레미콘", "truck_unit": "대", "last_truck": "마지막 차",
        # 철근
        "size": "규격", "length": "길이 (m)", "unit_weight": "단위중량", "total_length": "총 길이",
        # 거푸집
        "slab": "슬래브", "column": "기둥", "beam": "보", "wall": "벽", "footing": "기초",
        "thick": "두께 (m)", "col_h": "높이 (m)", "beam_b": "보 폭 (m)", "beam_d": "보 춤 (m)", "slab_t": "슬래브 두께 (m)",
        "len": "길이 (m)", "wall_h": "높이 (m)", "opening": "뺄 개구부 (㎡)",
        # 벽돌
        "brick_kind": "벽돌", "cement_brick": "시멘트벽돌", "red_brick": "붉은벽돌", "wall_thick": "쌓기 두께",
        "wall_area": "벽 면적",
        # 평수
        "m2_input": "㎡", "py_input": "평", "rooms": "방·구역 면적 더하기", "area_total": "합계",
        "living": "거실", "bedroom": "안방",
        "example": "예시 값이 들어 있어요. 바꿔서 계산하세요.",
        "noscript": "계산하려면 브라우저에서 JavaScript를 켜 주세요.",
        "sw_home": "실무도구", "sw_calc": "건설계산", "sw_forms": "건설양식", "sw_quantity": "AI 수량산출",
    },
    "en": {
        "hub": "Construction calculators", "hub_title": "Construction calculators · concrete, rebar, formwork, brick, pyeong",
        "hub_lead": "Free quantity calculators for the site. No sign-up needed.",
        "hub_meta": "Free calculators for concrete volume, rebar weight, formwork area, brick count and pyeong area. No sign-up needed.",
        "open": "Open", "inputs": "Inputs", "result": "Result", "count": "Count", "label": "Name",
        "add": "+ Add row", "remove": "Remove", "loss": "Waste allowance (%)", "copy": "Copy result", "copied": "Copied",
        "copy_fail": "Could not copy", "reset": "Reset", "net": "Net", "with_loss": "With waste",
        "subtotal": "By member", "type": "Type", "more": "Other calculators", "how": "How it is calculated",
        "q_title": "Have structural drawings?", "q_text": "Upload CAD or PDF structural drawings and get concrete, formwork and rebar quantities in Excel.",
        "q_button": "See AI quantity takeoff", "beta": "Beta",
        "c_title": "Automation for your company", "c_text": "We automate quantity sheets, drawing work and repeated Excel tasks the way your company does them.",
        "c_button": "Ask about automation",
        "m3": "m³", "m2": "m²", "kg": "kg", "ton": "t", "piece": "pcs", "pyeong": "pyeong",
        "box": "Box", "cyl": "Cylinder", "w": "Width (m)", "d": "Depth (m)", "h": "Height / thickness (m)", "dia": "Diameter (m)",
        "truck": "Per truck (m³)", "trucks": "Ready-mix", "truck_unit": "trucks", "last_truck": "Last truck",
        "size": "Size", "length": "Length (m)", "unit_weight": "Unit weight", "total_length": "Total length",
        "slab": "Slab", "column": "Column", "beam": "Beam", "wall": "Wall", "footing": "Footing",
        "thick": "Thickness (m)", "col_h": "Height (m)", "beam_b": "Beam width (m)", "beam_d": "Beam depth (m)", "slab_t": "Slab thickness (m)",
        "len": "Length (m)", "wall_h": "Height (m)", "opening": "Openings to deduct (m²)",
        "brick_kind": "Brick", "cement_brick": "Cement brick", "red_brick": "Clay brick", "wall_thick": "Wall thickness",
        "wall_area": "Wall area",
        "m2_input": "m²", "py_input": "pyeong", "rooms": "Add up rooms", "area_total": "Total",
        "living": "Living room", "bedroom": "Bedroom",
        "example": "Example values are filled in. Change them to calculate.",
        "noscript": "Turn on JavaScript to use the calculator.",
        "sw_home": "Worksite tools", "sw_calc": "Calculators", "sw_forms": "Site forms", "sw_quantity": "AI takeoff",
    },
}

LEAD_TEXT = {
    "ko": {"automation": "업무 자동화 의뢰", "quantity": "자동 수량산출", "cad": "ABCHICKEND CAD", "ad": "광고·제휴", "other": "기타"},
    "en": {"automation": "Custom automation", "quantity": "AI quantity takeoff", "cad": "ABCHICKEND CAD", "ad": "Advertising & partnership", "other": "Other"},
}


def tool_view(tool, lang):
    text = tool["en" if lang == "en" else "ko"]
    return {"slug": tool["slug"], "icon": tool["icon"], **text,
            "url": reverse("calc_tool", args=[tool["slug"]])}


def all_tools(lang):
    return [tool_view(tool, lang) for tool in TOOLS]


# ---------------------------------------------------------------------------
# 사용 기록

SOURCE_RE = re.compile(r"^[a-z0-9-]{1,40}$")


def clean_source(value):
    value = (value or "").strip().lower()[:40]
    return value if SOURCE_RE.match(value) else ""


def record(tool, field, *, now=None):
    """tool의 오늘 집계에서 field(uses, quantity_clicks, contact_clicks)를 1 올린다."""
    if tool not in BY_SLUG or field not in ("uses", "quantity_clicks", "contact_clicks"):
        return False
    day = timezone.localdate(now or timezone.now())
    with transaction.atomic():
        row, _ = CalcDailyStat.objects.get_or_create(tool=tool, day=day)
        CalcDailyStat.objects.filter(pk=row.pk).update(**{field: F(field) + 1})
    return True


def tool_stats(now=None, days=30):
    """센터 화면용: 계산기별 최근 7일·30일 방문(추정 방문자)·계산·버튼 클릭."""
    from .models import VisitLog

    now = now or timezone.now()
    today = timezone.localdate(now)
    rows = []
    for tool in TOOLS:
        slug = tool["slug"]
        path = reverse("calc_tool", args=[slug])
        row = {"slug": slug, "name": tool["ko"]["short"], "url": path}
        for key, span in (("week", 7), ("month", days)):
            since_day = today - timedelta(days=span - 1)
            since = now - timedelta(days=span)
            sums = CalcDailyStat.objects.filter(tool=slug, day__gte=since_day).aggregate(
                uses=Sum("uses"), quantity=Sum("quantity_clicks"), contact=Sum("contact_clicks"))
            visitors = (VisitLog.objects.filter(path=path, created_at__gte=since, is_bot=False)
                        .values("visitor_key").distinct().count())
            row[key] = {"visitors": visitors, "uses": sums["uses"] or 0,
                         "quantity": sums["quantity"] or 0, "contact": sums["contact"] or 0}
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# 문의

LEAD_KEEP_DAYS = 365
LEAD_PER_IP_HOUR = 3
LEAD_PER_DAY = 40
MIN_FILL_SECONDS = 3
MAX_LINKS = 3


def ip_hash(ip):
    return hashlib.sha256(f"{settings.SECRET_KEY}:lead:{ip}".encode()).hexdigest() if ip else ""


def lead_blocked(ip_digest, now=None):
    """같은 곳에서 너무 자주, 또는 하루에 너무 많이 들어오면 받지 않는다."""
    now = now or timezone.now()
    if ip_digest and BusinessLead.objects.filter(ip_hash=ip_digest, created_at__gte=now - timedelta(hours=1)).count() >= LEAD_PER_IP_HOUR:
        return True
    return BusinessLead.objects.filter(created_at__gte=now - timedelta(days=1)).count() >= LEAD_PER_DAY


def looks_like_spam(message):
    return len(re.findall(r"https?://|www\.", message, re.I)) > MAX_LINKS


def purge_old_leads(now=None):
    """개인정보처리방침: 문의 기록은 받은 날부터 1년 뒤 지운다."""
    now = now or timezone.now()
    return BusinessLead.objects.filter(created_at__lt=now - timedelta(days=LEAD_KEEP_DAYS)).delete()[0]


def notify_lead(lead):
    """사장님 텔레그램으로 새 문의 알림(연락처는 보내지 않는다)."""
    try:
        from .telegram_alerts import send_telegram_message_in_background
    except Exception:
        return
    import html

    text = " ".join(lead.message.split())[:160]
    send_telegram_message_in_background(
        "📨 <b>AB치킨D 새 문의</b>\n\n"
        f"종류: {html.escape(lead.get_topic_display())}\n"
        f"들어온 곳: {html.escape(lead.source or '문의하기')}\n"
        f"내용: {html.escape(text)}\n\n"
        "AI 비즈니스 센터 → 도구·문의에서 확인"
    )


def source_label(source):
    if source.startswith("calc-") and source[5:] in BY_SLUG:
        return BY_SLUG[source[5:]]["ko"]["name"]
    if source.startswith("form-") and source[5:] in FORM_BY_SLUG:
        return f"{FORM_BY_SLUG[source[5:]]['title']} 양식 화면"
    return {"calc-hub": "건설 계산기 목록", "contact": "문의하기 화면", "tools": "건설실무 도구 페이지"}.get(source, source or "문의하기 화면")


LEAD_BUTTONS = {"new": "새 문의로 되돌리기", "replied": "답장했어요", "done": "끝냈어요", "spam": "스팸"}


def lead_counts():
    counts = dict(BusinessLead.objects.values_list("state").annotate(n=Count("pk")))
    return {state: counts.get(state, 0) for state in ("new", "replied", "done", "spam")}
