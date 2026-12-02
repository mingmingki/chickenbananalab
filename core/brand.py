"""사이트 이름과 옛 이름을 새 이름으로 바꾸는 규칙.

옛 이름(ChickenBanana Lab, 치킨바나나랩)은 화면에 보이는 글자에서만 바꾼다.
코드 안의 이름(cblCad, CBL_ 표시, chickenbanana-cut 주소, 저장 키 등)은
저장된 데이터와 주소가 깨지지 않도록 그대로 둔다.
"""

import re

SITE_NAME = "AB Chicken D Lab"
SITE_NAME_KO = "AB치킨D랩"
CAD_NAME = "AB Chicken D CAD"

# 위에서부터 차례로 적용한다. 더 긴 이름을 먼저 바꾼다.
REPLACEMENTS = [
    # 해시태그는 띄어 쓰면 #AB 에서 끊기므로 붙여 쓴다. 띄어 쓴 채로 저장된 것도 고친다.
    (re.compile(r"#(?:ChickenBanana ?Lab|AB Chicken D Lab)(?![A-Za-z])"), "#ABChickenDLab"),
    (re.compile(r"#ChickenBananaCAD(?![A-Za-z])"), "#ABChickenDCAD"),
    (re.compile(r"ChickenBananaLab/1\.0"), "ABChickenDLab/1.0"),
    (re.compile(r"ChickenBananaCAD\.dwg"), "ABChickenDCAD.dwg"),
    (re.compile(r"ChickenBananaCAD_"), "ABChickenDCAD_"),
    (re.compile(r"chickenbananacad_calc\.txt"), "abchickendcad_calc.txt"),
    (re.compile(r"(?<![A-Za-z])ChickenBananaLab(?=Cut|PDF|SS|ZIP|Viewer)"), "AB Chicken D "),
    (re.compile(r"(?<![A-Za-z])ChickenBananaCAD(?![A-Za-z])"), CAD_NAME),
    (re.compile(r"(?<![A-Za-z])ChickenBananaCut(?![A-Za-z])"), "AB Chicken D Cut"),
    (re.compile(r"(?<![A-Za-z])ChickenBanana ?Lab(?![A-Za-z])"), SITE_NAME),
    (re.compile(r"CHICKENBANANA ?LAB"), "ABCHICKEND LAB"),
    (re.compile(r"CHICKENBANANACUT"), "ABCHICKEND CUT"),
    (re.compile(r"치킨 ?바나나"), "AB치킨D"),
]

LEGACY_DOMAINS = ("www.chickenbananalab.com", "chickenbananalab.com")


def rebrand_text(text):
    """옛 이름을 새 이름으로 바꾼 글자를 돌려준다."""
    if not text:
        return text
    for pattern, new in REPLACEMENTS:
        text = pattern.sub(new, text)
    return text


def move_links_to_domain(text, domain):
    """글 안의 옛 도메인 링크를 새 도메인으로 바꾼다.

    도메인 뒤에 글자가 더 붙은 다른 주소(chickenbananalab.com.example 등)는 건드리지 않는다.
    """
    if not text or not domain:
        return text
    pattern = re.compile(
        r"(https?://)(?:www\.)?chickenbananalab\.com(?![\w.-])",
        flags=re.IGNORECASE,
    )
    return pattern.sub("https://" + domain, text)
