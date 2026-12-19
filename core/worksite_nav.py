"""실무도구 화면 위쪽 탭: 건설계산 | 건설양식, 그 아래 계산기 · 양식 탭."""
from django.urls import reverse

from . import calculators as calc
from . import worksite_forms as wf

# 위쪽 탭에 쓰는 짧은 이름. 폰에서는 탭이 4칸씩 2~3줄로 놓이므로 짧게 둔다(전체 이름은 title로).
FORM_TABS = {
    "daily-report": "작업일보", "weekly-schedule": "주간공정표", "meeting-minutes": "회의록",
    "photo-sheet": "사진대지", "tbm-log": "TBM 일지", "risk-assessment": "위험성평가",
    "formwork-shoring-check": "동바리 점검", "material-inspection": "자재 검수",
    "inspection-request": "검측 요청", "rebar-inspection": "철근 검측", "concrete-pour-record": "타설 기록",
}


def switch(section, active="", lang="ko"):
    lang = "en" if lang == "en" else "ko"
    t = calc.UI[lang]
    if section == "calc":
        tabs = [{"slug": tool["slug"], "name": tool[lang].get("tab") or tool[lang]["short"], "full": tool[lang]["name"],
                 "url": reverse("calc_tool", args=[tool["slug"]])}
                for tool in calc.TOOLS]
        tabs.append({"slug": "quantity", "name": t["sw_quantity"], "url": reverse("quantity_main"), "extra": True})
    else:
        tabs = [{"slug": form["slug"], "name": FORM_TABS.get(form["slug"], form["title"]), "full": form["title"],
                 "url": reverse("worksite_form", args=[form["slug"]])}
                for form in wf.FORMS]
    return {
        "section": section,
        "active": active,
        "tabs": tabs,
        "home_url": reverse("worksite_tools"),
        "calc_url": reverse("calc_tool", args=[calc.TOOLS[0]["slug"]]),
        "forms_url": reverse("worksite_form", args=[wf.FORMS[0]["slug"]]),
        "labels": {"home": t["sw_home"], "calc": t["sw_calc"], "forms": t["sw_forms"]},
    }


# 홈 '건설 실무도구' 카드의 바로가기 순서: 현장에서 자주 찾는 것부터.
# 여기 없는 새 계산기·양식도 자동으로 뒤에 붙는다.
HOME_CALC_ORDER = ("concrete", "rebar-weight", "mortar", "floor-screed", "formwork", "brick",
                   "tile", "earthwork", "units", "area")
HOME_FORM_ORDER = ("daily-report", "tbm-log", "risk-assessment", "inspection-request", "concrete-pour-record",
                   "photo-sheet", "meeting-minutes", "weekly-schedule", "rebar-inspection",
                   "formwork-shoring-check", "material-inspection")


def _in_order(tabs, order):
    rank = {slug: index for index, slug in enumerate(order)}
    return sorted(tabs, key=lambda tab: rank.get(tab["slug"], len(rank)))


def home_card():
    """홈 카드에 놓을 계산기 · 양식 바로가기. 이름은 위쪽 탭과 같은 짧은 이름을 쓴다."""
    calc_tabs = [tab for tab in switch("calc")["tabs"] if not tab.get("extra")]
    form_tabs = switch("forms")["tabs"]
    return {
        "calc": _in_order(calc_tabs, HOME_CALC_ORDER),
        "forms": _in_order(form_tabs, HOME_FORM_ORDER),
        "home_url": reverse("worksite_tools"),
        "calc_all_url": reverse("calc_hub"),
        "forms_all_url": reverse("worksite_tools") + "#qi-forms",
    }
