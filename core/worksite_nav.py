"""실무도구 화면 위쪽 탭: 건설계산 | 건설양식, 그 아래 계산기 · 양식 탭."""
from django.urls import reverse

from . import calculators as calc
from . import worksite_forms as wf


def switch(section, active="", lang="ko"):
    lang = "en" if lang == "en" else "ko"
    t = calc.UI[lang]
    if section == "calc":
        tabs = [{"slug": tool["slug"], "name": tool[lang]["short"], "url": reverse("calc_tool", args=[tool["slug"]])}
                for tool in calc.TOOLS]
        tabs.append({"slug": "quantity", "name": t["sw_quantity"], "url": reverse("quantity_main"), "extra": True})
    else:
        tabs = [{"slug": form["slug"], "name": form["title"], "url": reverse("worksite_form", args=[form["slug"]])}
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
