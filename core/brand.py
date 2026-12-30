"""사이트 이름과 옛 이름을 새 이름으로 바꾸는 규칙.

새 이름은 띄어 쓰지 않는 ABCHICKEND 이고, 제품은 ABCHICKEND BIMCAD, ABCHICKEND PROGRAM
처럼 뒤에 붙인다. 한글로 쓴 곳은 AB치킨D 로 쓴다.

옛 이름(ChickenBanana Lab, 치킨바나나랩)과 잠시 쓰던 이름(AB Chicken D Lab, AB치킨D랩)은
화면에 보이는 글자에서만 바꾼다. 코드 안의 이름(cblCad, CBL_ 표시, chickenbanana-cut 주소,
저장 키 등)은 저장된 데이터와 주소가 깨지지 않도록 그대로 둔다.
"""

import re

SITE_NAME = "ABCHICKEND"
SITE_NAME_KO = "AB치킨D"
CAD_NAME = "ABCHICKEND BIMCAD"

_PRODUCT_WORDS = "Cut|PDF|SS|ZIP|Viewer|Program|CAD"


def _product(match):
    word = match.group(1).upper()
    return CAD_NAME if word == "CAD" else "ABCHICKEND " + word


# 위에서부터 차례로 적용한다. 더 긴 이름을 먼저 바꾼다.
REPLACEMENTS = [
    # 해시태그는 띄어 쓰면 끊기므로 붙여 쓴다.
    (re.compile(r"#(?:ChickenBanana ?Lab|AB Chicken D Lab|ABChickenDLab)(?![A-Za-z])"), "#ABCHICKEND"),
    (re.compile(r"#(?:ChickenBananaCAD|ABChickenDCAD)(?![A-Za-z])"), "#ABCHICKENDBIMCAD"),
    (re.compile(r"#(?:치킨 ?바나나 ?랩|AB치킨D랩)"), "#AB치킨D"),
    # 외부 요청에 붙이는 프로그램 이름과 기본 파일 이름
    (re.compile(r"(?:ChickenBananaLab|ABChickenDLab)/1\.0"), "ABCHICKEND/1.0"),
    (re.compile(r"(?:ChickenBananaCAD|ABChickenDCAD)\.dwg"), "ABCHICKEND_BIMCAD.dwg"),
    (re.compile(r"(?:ChickenBananaCAD|ABChickenDCAD)_"), "ABCHICKEND_BIMCAD_"),
    (re.compile(r"(?:chickenbananacad|abchickendcad)_calc\.txt"), "abchickend_cad_calc.txt"),
    # 제품 이름: ABCHICKEND BIMCAD, ABCHICKEND PROGRAM, ABCHICKEND PDF ...
    (re.compile(r"(?<![A-Za-z])ChickenBananaLab(Cut|PDF|SS|ZIP|Viewer)(?![A-Za-z])"), _product),
    (re.compile(r"(?<![A-Za-z])ChickenBanana(CAD|Cut|Program)(?![A-Za-z])"), _product),
    (re.compile(r"(?<![A-Za-z])AB Chicken D (" + _PRODUCT_WORDS + r")(?![A-Za-z])"), _product),
    # 2026-12-30 CAD의 이름이 ABCHICKEND BIMCAD가 됐다. 전에 쓴 글에 남은 이름도 함께 바꾼다.
    (re.compile(r"(?<![A-Za-z])ABCHICKEND CAD(?![A-Za-z])"), CAD_NAME),
    (re.compile(r"#ABCHICKENDCAD(?![A-Za-z])"), "#ABCHICKENDBIMCAD"),
    # 사이트 이름
    (re.compile(r"(?<![A-Za-z])ChickenBanana ?Lab(?![A-Za-z])"), SITE_NAME),
    (re.compile(r"(?<![A-Za-z])AB Chicken D(?: Lab)?(?![A-Za-z])"), SITE_NAME),
    (re.compile(r"CHICKENBANANA ?LAB|ABCHICKEND LAB"), SITE_NAME),
    (re.compile(r"CHICKENBANANACUT"), "ABCHICKEND CUT"),
    (re.compile(r"치킨 ?바나나 ?랩|AB치킨D랩"), SITE_NAME_KO),
    (re.compile(r"치킨 ?바나나"), SITE_NAME_KO),
]

# 새 이름은 모음(디)으로 끝나므로 받침 있는 말 뒤에 쓰던 조사를 바꾼다.
_PARTICLES = {"은": "는", "이": "가", "과": "와", "을": "를", "으로": "로"}
_PARTICLE_PATTERN = re.compile(
    r"(ABCHICKEND|AB치킨D)(은|이|과|을|으로)(?=[\s.,!?:;)\]<\"'”’]|$)"
)

LEGACY_DOMAINS = ("www.chickenbananalab.com", "chickenbananalab.com")


def rebrand_text(text):
    """옛 이름을 새 이름으로 바꾼 글자를 돌려준다."""
    if not text:
        return text
    for pattern, new in REPLACEMENTS:
        text = pattern.sub(new, text)
    return _PARTICLE_PATTERN.sub(lambda m: m.group(1) + _PARTICLES[m.group(2)], text)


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
