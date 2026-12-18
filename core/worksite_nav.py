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
