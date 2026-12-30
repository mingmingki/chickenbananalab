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
        "ko": {"name": "콘크리트 물량 계산기", "short": "콘크리트 물량", "tab": "콘크리트",
               "lead": "부재 크기를 넣으면 콘크리트 ㎥와 레미콘 차량 대수가 바로 나옵니다.",
               "title": "콘크리트 물량 계산기 · 레미콘 차량 대수까지",
               "meta": "슬래브·기둥·보·벽·기초 크기를 넣으면 콘크리트 물량(㎥)과 할증 포함 물량, 레미콘 차량 대수를 바로 계산합니다. 원형 기둥도 됩니다."},
        "en": {"name": "Concrete volume calculator", "short": "Concrete volume", "tab": "Concrete",
               "lead": "Enter member sizes to get concrete in m³ and the number of ready-mix trucks.",
               "title": "Concrete volume calculator with ready-mix trucks",
               "meta": "Concrete volume in m³ for slabs, columns, beams, walls and footings, with waste allowance and ready-mix truck count."},
    },
    {
        "slug": "rebar-weight", "icon": "≋", "guide": "rebar",
        "ko": {"name": "철근 중량 계산기", "short": "철근 중량", "tab": "철근",
               "lead": "규격·길이·개수로 철근 무게를 kg과 톤으로 계산합니다.",
               "title": "철근 중량 계산기 · D10~D51 단위중량",
               "meta": "이형철근 규격(D10~D51), 길이, 개수를 넣으면 철근 중량을 kg과 톤으로 계산합니다. 규격별 단위중량(kg/m)과 할증 포함 중량을 함께 보여 줍니다."},
        "en": {"name": "Rebar weight calculator", "short": "Rebar weight", "tab": "Rebar",
               "lead": "Rebar weight in kg and tonnes from bar size, length and count.",
               "title": "Rebar weight calculator · D10 to D51",
               "meta": "Weight of deformed bars D10 to D51 in kg and tonnes from length and count, with unit weights and waste allowance."},
    },
    {
        "slug": "formwork", "icon": "▭",
        "ko": {"name": "거푸집 면적 계산기", "short": "거푸집 면적", "tab": "거푸집",
               "lead": "슬래브·기둥·보·벽·기초의 거푸집 면적(㎡)을 부재별로 계산합니다.",
               "title": "거푸집 면적 계산기 · 슬래브 기둥 보 벽 기초",
               "meta": "슬래브, 기둥, 보, 벽, 기초 크기를 넣으면 거푸집 면적(㎡)을 부재별 합계와 함께 계산합니다. 보는 슬래브 두께만큼 옆면을 빼고 계산합니다."},
        "en": {"name": "Formwork area calculator", "short": "Formwork area", "tab": "Formwork",
               "lead": "Formwork area in m² for slabs, columns, beams, walls and footings.",
               "title": "Formwork area calculator",
               "meta": "Formwork contact area in m² for slabs, columns, beams, walls and footings, with subtotals by member."},
    },
    {
        "slug": "brick", "icon": "▤",
        "ko": {"name": "벽돌·블록 수량 계산기", "short": "벽돌·블록", "tab": "벽돌·블록",
               "lead": "벽 크기와 쌓기 두께로 벽돌 장수, 블록 개수, 쌓기 몰탈(시멘트·모래·레미탈)을 계산합니다.",
               "title": "벽돌·블록 수량 계산기 · 0.5B 1.0B 블록 쌓기 몰탈까지",
               "meta": "벽 길이와 높이, 개구부, 쌓기 두께(벽돌 0.5B~2.0B, 블록 100·150·190)를 넣으면 벽돌 장수와 블록 개수를 할증 포함으로, 쌓기 몰탈을 시멘트 포대·모래·레미탈 포대로 계산합니다. 표준품셈 기준."},
        "en": {"name": "Brick & block calculator", "short": "Brick & block", "tab": "Brick",
               "lead": "Bricks, concrete blocks and laying mortar from wall size and thickness.",
               "title": "Brick and block calculator with laying mortar",
               "meta": "Number of standard bricks (190×90×57) or 390×190 concrete blocks for a wall, with waste allowance and laying mortar as cement, sand and dry-mortar bags."},
    },
    {
        "slug": "mortar", "icon": "◩",
        "ko": {"name": "몰탈 계산기 · 시멘트 모래 레미탈 환산", "short": "몰탈·레미탈", "tab": "몰탈·레미탈",
               "lead": "미장·바닥 면적과 두께로 몰탈 ㎥, 시멘트 포대, 모래 ㎥, 레미탈 포대를 한 번에 구합니다.",
               "title": "몰탈 계산기 · 시멘트 모래 레미탈 포대 환산",
               "meta": "미장·바닥 면적과 두께를 넣으면 몰탈 체적(㎥), 배합비(1:1~1:5)별 시멘트 40kg 포대 수와 모래 ㎥, 같은 양을 레미탈로 할 때 포대 수를 계산합니다. 국토교통부 표준품셈 배합표 기준."},
        "en": {"name": "Mortar calculator · cement, sand and dry mortar", "short": "Mortar", "tab": "Mortar",
               "lead": "Mortar volume, cement bags, sand and premixed dry-mortar bags from area and thickness.",
               "title": "Mortar calculator · cement, sand and dry-mortar bags",
               "meta": "Mortar volume from area and thickness, with cement (40 kg bags) and sand for 1:1 to 1:5 mixes from the Korean standard estimating guide, and the same volume in premixed dry-mortar bags."},
    },
    {
        "slug": "floor-screed", "icon": "▥", "guide": "screed",
        "ko": {"name": "방통·기포 계산기", "short": "방통·기포", "tab": "방통·기포",
               "lead": "바닥 면적으로 기포콘크리트 시멘트 kg과 방통 레미탈·시멘트·모래 양을 구합니다.",
               "title": "방통·기포 계산기 · 기포 시멘트 kg, 방통 레미탈 포대",
               "meta": "바닥 면적과 기포·방통 두께를 넣으면 기포콘크리트 0.4·0.5·0.6품 시멘트(결합재) kg과 포대 수, 방통 몰탈 ㎥, 바닥용 레미탈 포대·톤, 1:3 시멘트·모래 양을 계산합니다. 평으로도 넣을 수 있습니다."},
        "en": {"name": "Floor screed & foamed concrete calculator", "short": "Floor screed", "tab": "Screed",
               "lead": "Binder for foamed concrete and screed mortar for heated floors, from floor area.",
               "title": "Floor screed and foamed concrete calculator",
               "meta": "Floor area and layer thickness give foamed-concrete binder (0.4/0.5/0.6 grades) in kg and bags, screed mortar volume, floor dry-mortar bags and tonnes, or 1:3 cement and sand."},
    },
    {
        "slug": "tile", "icon": "▦",
        "ko": {"name": "타일 계산기", "short": "타일", "tab": "타일",
               "lead": "타일 크기와 줄눈으로 장수·박스 수, 붙임 몰탈과 줄눈 몰탈 양을 계산합니다.",
               "title": "타일 계산기 · 타일 장수 박스 수, 압착 떠붙이기 몰탈",
               "meta": "바닥·벽 면적과 타일 크기, 줄눈 폭을 넣으면 타일 장수(할증 3% 포함)와 박스 수, 압착·떠붙이기 붙임 몰탈과 줄눈 몰탈의 시멘트·모래 양을 계산합니다. 표준품셈 기준."},
        "en": {"name": "Tile calculator", "short": "Tile", "tab": "Tile",
               "lead": "Tiles and boxes from area, tile size and joint, with bedding and joint mortar.",
               "title": "Tile calculator · tiles, boxes and mortar",
               "meta": "Number of tiles and boxes from floor or wall area, tile size and joint width, with bedding and joint mortar from the Korean standard estimating guide."},
    },
    {
        "slug": "earthwork", "icon": "⛰",
        "ko": {"name": "토량 환산·덤프 계산기", "short": "토량·덤프", "tab": "토량·덤프",
               "lead": "터파기 체적을 흐트러진·다져진 토량으로 바꾸고 덤프트럭 대수를 구합니다.",
               "title": "토량 환산 계산기 · L C 토량환산계수, 덤프트럭 대수",
               "meta": "터파기·성토 체적과 흙 종류를 넣으면 표준품셈 토량환산계수(L, C)로 흐트러진 토량과 다져진 토량, 무게, 15톤·25.5톤 덤프트럭 1회 적재량과 운반 대수를 계산합니다."},
        "en": {"name": "Earthwork & dump truck calculator", "short": "Earthwork", "tab": "Earth",
               "lead": "Bank, loose and compacted volumes with soil factors, and dump-truck trips.",
               "title": "Earthwork volume and dump truck calculator",
               "meta": "Convert bank volume to loose and compacted volume with the Korean standard L and C factors, and count dump-truck trips for 15 t and 25.5 t trucks."},
    },
    {
        "slug": "units", "icon": "⇄",
        "ko": {"name": "건설 단위 환산기", "short": "단위 환산", "tab": "단위 환산",
               "lead": "모래·자갈·레미콘 톤 ⇄ ㎥, 시멘트 포 ⇄ kg, 철근 톤 ⇄ 길이·본수, 평 ⇄ ㎡를 바로 바꿉니다.",
               "title": "건설 단위 환산기 · 톤 루베 변환, 시멘트 포대, 철근 본수",
               "meta": "모래·자갈·흙·레미콘·몰탈의 톤과 ㎥(루베)를 표준품셈 단위중량으로 바꾸고, 시멘트 포대와 kg, 철근 톤과 총 길이·8m·12m 본수, 평과 ㎡를 바로 환산합니다."},
        "en": {"name": "Construction unit converter", "short": "Unit converter", "tab": "Units",
               "lead": "Tonnes ⇄ m³ for sand, gravel and concrete, cement bags ⇄ kg, rebar tonnes ⇄ length, pyeong ⇄ m².",
               "title": "Construction unit converter · tonnes to m³, cement bags, rebar",
               "meta": "Convert tonnes and cubic metres for sand, gravel, soil, concrete and mortar using standard unit weights, cement bags and kg, rebar tonnes and length, and pyeong and m²."},
    },
    {
        "slug": "area", "icon": "◫",
        "ko": {"name": "평수 계산기", "short": "평수·면적", "tab": "평수",
               "lead": "㎡와 평을 바꾸고, 방 크기로 면적을 더해 평수를 구합니다.",
               "title": "평수 계산기 · ㎡ 평 변환과 방 면적 합계",
               "meta": "㎡를 평으로, 평을 ㎡로 바로 바꾸고 방이나 구역의 가로·세로를 넣어 전체 면적과 평수를 계산합니다. 1평은 3.3058㎡입니다."},
        "en": {"name": "Pyeong area calculator", "short": "Pyeong & m²", "tab": "Pyeong",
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

# 국토교통부 건설공사 표준품셈(2025·2026) 9-1-1 모르타르 배합: 몰탈 1㎥당 [시멘트 kg, 모래 ㎥]. 할증이 들어 있는 값.
MORTAR_MIX = {"1:1": [1093, 0.78], "1:2": [680, 0.98], "1:3": [510, 1.10], "1:4": [385, 1.10], "1:5": [320, 1.15]}
MORTAR_USE = {"1:1": "치장줄눈·방수", "1:2": "마감바르기·압착", "1:3": "미장·쌓기·방통", "1:4": "초벌바르기", "1:5": "중요하지 않은 곳"}
CEMENT_BAG_KG = 40          # 표준품셈 1-2-7 "시멘트 40kg 대"
SAND_T_PER_M3 = 1.6         # 표준품셈 1-2-4 모래 건조 1.5~1.7 t/㎥의 가운데 값
# 레미탈(건조 시멘트 모르타르)로 몰탈 1㎥를 만들 때 드는 양(kg). 한일시멘트 제품별 표준사용량.
REMITAL_KG_PER_M3 = {"plaster": 1750, "floor": 1950, "masonry": 1950, "tile": 1900, "self_level": 1600}
# 현장타설 경량 기포콘크리트(KS F 4039) 1㎥당 시멘트(기포용 결합재) kg. 한일 기포용 단위소요량.
FOAM_KG_PER_M3 = {"0.4": 300, "0.5": 400, "0.6": 500}
# 옛 표준품셈(2005) 소규모 현장 용적배합: 콘크리트 1㎥당 [시멘트 kg, 모래 ㎥, 자갈 ㎥]. 할증 포함.
SITE_CONCRETE_MIX = {"1:2:4": [320, 0.45, 0.90], "1:3:6": [220, 0.47, 0.94], "1:4:8": [170, 0.48, 0.96]}
# 벽·쌓기 종류. per: ㎡당 정미 개수, mortar: ㎡당 쌓기 몰탈 ㎥(1:3, 할증 포함, 표준품셈 2-1-1·2-2-1).
# 벽돌 2.0B 몰탈은 2014 품셈 1,000매당 0.36㎥로 계산한 값. 블록 정미 12.5개(390×190, 줄눈 10mm).
WALL_TYPES = [
    ("0.5B", "brick", 75, 0.019, "벽돌 0.5B", "Brick 0.5B"),
    ("1.0B", "brick", 149, 0.049, "벽돌 1.0B", "Brick 1.0B"),
    ("1.5B", "brick", 224, 0.078, "벽돌 1.5B", "Brick 1.5B"),
    ("2.0B", "brick", 298, 0.107, "벽돌 2.0B", "Brick 2.0B"),
    ("B190", "block", 12.5, 0.010, "블록 190", "Block 190"),
    ("B150", "block", 12.5, 0.009, "블록 150", "Block 150"),
    ("B100", "block", 12.5, 0.006, "블록 100", "Block 100"),
]
BLOCK_LOSS = 4  # 표준품셈 1-3-1 콘크리트블록 할증 4%
# 타일 붙임 몰탈 ㎡당 ㎥(할증 포함, 표준품셈 3-2-1·3-2-2)와 배합, 줄눈 몰탈 ㎡당 ㎥(1:1).
TILE_METHODS = [
    ("press_floor_5", 0.005, "1:2", 0.001, "압착 · 바닥 5mm", "Thin-set · floor 5 mm"),
    ("press_floor_6", 0.006, "1:2", 0.001, "압착 · 바닥 6mm", "Thin-set · floor 6 mm"),
    ("press_floor_7", 0.007, "1:2", 0.001, "압착 · 바닥 7mm", "Thin-set · floor 7 mm"),
    ("press_wall_5", 0.006, "1:2", 0.001, "압착 · 벽 5mm", "Thin-set · wall 5 mm"),
    ("press_wall_6", 0.007, "1:2", 0.001, "압착 · 벽 6mm", "Thin-set · wall 6 mm"),
    ("press_wall_7", 0.008, "1:2", 0.001, "압착 · 벽 7mm", "Thin-set · wall 7 mm"),
    ("bed_wall_12", 0.014, "1:3", 0.005, "떠붙이기 · 벽 12mm", "Buttering · wall 12 mm"),
    ("bed_wall_15", 0.017, "1:3", 0.005, "떠붙이기 · 벽 15mm", "Buttering · wall 15 mm"),
    ("bed_wall_18", 0.020, "1:3", 0.005, "떠붙이기 · 벽 18mm", "Buttering · wall 18 mm"),
    ("bed_wall_24", 0.026, "1:3", 0.005, "떠붙이기 · 벽 24mm", "Buttering · wall 24 mm"),
]
TILE_LOSS = 3  # 표준품셈 1-3-1 도기·자기·모자이크 타일 3%
# 표준품셈 1-2-3 체적의 변화율 L·C 범위와 1-2-4 자연상태 단위중량(t/㎥) 범위. 암은 단위중량이 표에 없어 비워 둔다.
SOILS = [
    ("sand", (1.10, 1.20), (0.85, 0.95), (1.7, 1.8), "모래", "Sand"),
    ("sandy", (1.20, 1.30), (0.85, 0.90), (1.7, 1.9), "모래질흙 (사질토)", "Sandy soil"),
    ("clayey", (1.25, 1.35), (0.85, 0.95), (1.5, 1.7), "점질토", "Clayey soil"),
    ("clay", (1.20, 1.45), (0.85, 0.95), (1.7, 1.8), "점토", "Clay"),
    ("gravel", (1.10, 1.20), (1.05, 1.10), (1.7, 1.8), "자갈 (역)", "Gravel"),
    ("gravelly", (1.15, 1.20), (0.90, 1.00), (1.7, 2.0), "역질토 (자갈 섞인 흙)", "Gravelly soil"),
    ("weathered", (1.30, 1.35), (1.00, 1.15), None, "풍화암", "Weathered rock"),
    ("soft_rock", (1.30, 1.50), (1.00, 1.30), None, "연암", "Soft rock"),
    ("hard_rock", (1.70, 2.00), (1.30, 1.50), None, "경암", "Hard rock"),
]
# 덤프트럭: 적재 톤수와 적재함 용적(㎥, 현대 엑시언트 제원표).
DUMP_TRUCKS = [("15", 15, 10, "15톤 덤프 (적재함 10㎥)", "15 t dump (10 m³ body)"),
               ("25.5", 25.5, 17, "25.5톤 덤프 (적재함 17㎥)", "25.5 t dump (17 m³ body)")]
# 표준품셈 1-2-4 재료의 단위중량(t/㎥). 범위가 있는 재료는 가운데 값.
UNIT_WEIGHTS = [
    ("sand_dry", 1.6, "모래 (건조)", "Sand, dry"),
    ("sand_wet", 1.75, "모래 (습기)", "Sand, damp"),
    ("gravel", 1.7, "자갈 (건조)", "Gravel, dry"),
    ("cement", 1.5, "시멘트 (포대 자연상태)", "Cement, loose"),
    ("mortar", 2.1, "시멘트 모르타르", "Cement mortar"),
    ("concrete", 2.3, "콘크리트 (무근)", "Plain concrete"),
    ("rc", 2.4, "철근콘크리트", "Reinforced concrete"),
    ("sandy_soil", 1.8, "모래질흙", "Sandy soil"),
    ("clayey_soil", 1.6, "점질토 (보통)", "Clayey soil"),
    ("gravelly_soil", 1.85, "자갈 섞인 토사", "Soil with gravel"),
    ("water", 1.0, "물", "Water"),
]

UI = {
    "ko": {
        "hub": "건설 계산기", "hub_title": "건설 계산기 · 콘크리트 철근 거푸집 벽돌 몰탈 레미탈 방통 기포 평수",
        "hub_lead": "현장에서 자주 쓰는 물량 계산을 무료로. 가입 없이 바로 씁니다.",
        "hub_meta": "콘크리트 물량, 철근 중량, 거푸집 면적, 벽돌 수량, 몰탈·레미탈 환산, 방통·기포 시멘트, 톤·루베 단위 환산, 평수를 무료로 계산하는 건설 계산기 모음입니다. 국토교통부 표준품셈 기준, 가입 없이 바로 씁니다.",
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
        # 공통 재료
        "area_m2": "면적 (㎡)", "thick_mm": "두께 (mm)", "vol_m3": "체적 (㎥)", "bag_unit": "포",
        "cement": "시멘트", "sand": "모래", "gravel": "자갈", "approx": "약",
        # 콘크리트 현장 비빔
        "site_mix": "현장 비빔 배합 (옛 품셈)", "site_none": "레미콘만 계산", "site_hand": "현장 비빔",
        "site_head": "현장에서 비빌 때 (2005 품셈 용적배합, 할증 포함)",
        # 몰탈·레미탈
        "t_area": "면적 × 두께", "t_box": "가로 × 세로 × 두께", "t_vol": "체적 직접", "ex_wall": "벽 미장", "ex_floor": "바닥 미장",
        "mix": "배합비 (시멘트 : 모래)", "remital_kind": "레미탈 종류", "bag": "레미탈 포대", "spare": "레미탈·몰탈 여유 (%)",
        "mortar_vol": "몰탈 체적", "by_mix": "시멘트 + 모래로 비빌 때 (표준품셈, 할증 포함)", "by_remital": "레미탈로 할 때",
        "spare_short": "여유", "remital": "레미탈", "remital_bulk": "벌크로 주문하면",
        "rk_plaster": "미장용", "rk_floor": "바닥용(방통)", "rk_masonry": "조적용", "rk_tile": "타일 떠붙임용", "rk_self_level": "자동수평(SL)",
        # 방통·기포
        "t_room_box": "가로 × 세로", "t_room_area": "면적 (㎡)", "t_room_py": "평", "ex_rooms": "작은방·주방",
        "foam_mm": "기포 두께 (mm)", "foam_grade": "기포 품", "grade_unit": "품", "screed_mm": "방통 두께 (mm)",
        "agent": "기포제 (L/㎥, 제품 자료)", "floor_area": "바닥 면적", "floor_py": "평수",
        "foam": "기포콘크리트", "foam_vol": "기포 체적 (여유 포함)", "binder": "시멘트(결합재)", "binder_bags": "40kg 포대로",
        "per_m2": "㎡당 시멘트", "agent_total": "기포제", "screed": "방통 몰탈",
        "screed_order": "몰탈 주문량 (여유 포함)", "screed_remital": "바닥용 레미탈", "screed_mix": "1:3 현장 배합",
        # 단위 환산
        "u_weight": "무게 ⇄ 부피 (톤 ⇄ 루베)", "u_material": "재료", "u_ton": "톤", "u_m3": "㎥ (루베)",
        "u_cement": "시멘트 포대 ⇄ kg", "u_bag": "포대", "u_bags": "포대 수", "u_tonnes": "톤으로",
        "u_rebar": "철근 톤 ⇄ 총 길이", "u_len": "총 길이 (m)", "u_8m": "8m 짜리", "u_12m": "12m 짜리", "u_pcs": "본",
        "u_area": "㎡ ⇄ 평",
        # 벽돌·블록
        "ex_brick_wall": "벽돌 벽", "ex_block_wall": "블록 벽", "block_unit": "개", "wall_bricks": "벽돌", "wall_blocks": "블록",
        "lay_mortar": "쌓기 몰탈 (1:3, 표준품셈 할증 포함)", "lay_remital": "조적용 레미탈로 하면",
        # 타일
        "ex_bath_floor": "욕실 바닥", "ex_bath_wall": "욕실 벽", "tile_w": "타일 가로 (mm)", "tile_h": "타일 세로 (mm)",
        "joint": "줄눈 폭 (mm)", "tile_method": "붙이는 방법", "tile_box": "1박스 장수 (선택)", "tile_area": "붙일 면적",
        "per_m2_tiles": "㎡당 장수 (정미)", "boxes": "박스", "box_unit": "박스",
        "bed_mortar": "붙임 몰탈 (할증 포함)", "joint_mortar": "줄눈 몰탈 · 1:1 (할증 포함)",
        # 토량·덤프
        "depth": "깊이 (m)", "t_dig_box": "가로 × 세로 × 깊이", "ex_dig": "터파기", "soil": "흙 종류", "basis": "넣은 체적",
        "basis_bank": "터파기 (자연상태)", "basis_fill": "성토 (다진 뒤)", "L_label": "L (흐트러진 ÷ 자연)",
        "C_label": "C (다진 뒤 ÷ 자연)", "gamma": "자연상태 단위중량 (t/㎥)", "truck_kind": "덤프트럭",
        "need_fill": "필요한 성토 (다진 뒤)", "bank": "자연상태 토량", "loose": "흐트러진 토량 (실어 낼 양)",
        "compacted": "다진 뒤 토량", "weight": "무게", "load": "1회 적재량", "by_weight": "무게 기준", "by_box": "적재함 기준",
        "trips": "덤프 운반", "trip_unit": "대", "no_gamma": "암은 단위중량을 넣으면 나와요",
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
        "area_m2": "Area (m²)", "thick_mm": "Thickness (mm)", "vol_m3": "Volume (m³)", "bag_unit": " bags",
        "cement": "Cement", "sand": "Sand", "gravel": "Gravel", "approx": "about",
        "site_mix": "Site mix (old guide)", "site_none": "Ready-mix only", "site_hand": "Site mix",
        "site_head": "Mixed on site (2005 guide, volume mix, waste included)",
        "t_area": "Area × thickness", "t_box": "Width × depth × thickness", "t_vol": "Volume", "ex_wall": "Wall plaster", "ex_floor": "Floor",
        "mix": "Mix (cement : sand)", "remital_kind": "Dry mortar type", "bag": "Dry-mortar bag", "spare": "Extra for dry mortar (%)",
        "mortar_vol": "Mortar volume", "by_mix": "Cement + sand (standard table, waste included)", "by_remital": "With premixed dry mortar",
        "spare_short": "extra", "remital": "Dry mortar", "remital_bulk": "In bulk",
        "rk_plaster": "Plaster", "rk_floor": "Floor screed", "rk_masonry": "Masonry", "rk_tile": "Tile bedding", "rk_self_level": "Self-levelling",
        "t_room_box": "Width × depth", "t_room_area": "Area (m²)", "t_room_py": "Pyeong", "ex_rooms": "Other rooms",
        "foam_mm": "Foamed concrete (mm)", "foam_grade": "Foamed concrete grade", "grade_unit": "", "screed_mm": "Screed (mm)",
        "agent": "Foaming agent (L/m³, product sheet)", "floor_area": "Floor area", "floor_py": "Pyeong",
        "foam": "Foamed concrete", "foam_vol": "Volume (with extra)", "binder": "Cement (binder)", "binder_bags": "In 40 kg bags",
        "per_m2": "Cement per m²", "agent_total": "Foaming agent", "screed": "Screed mortar",
        "screed_order": "Order volume (with extra)", "screed_remital": "Floor dry mortar", "screed_mix": "1:3 site mix",
        "u_weight": "Weight ⇄ volume", "u_material": "Material", "u_ton": "Tonnes", "u_m3": "m³",
        "u_cement": "Cement bags ⇄ kg", "u_bag": "Bag", "u_bags": "Bags", "u_tonnes": "In tonnes",
        "u_rebar": "Rebar tonnes ⇄ length", "u_len": "Total length (m)", "u_8m": "8 m bars", "u_12m": "12 m bars", "u_pcs": "",
        "u_area": "m² ⇄ pyeong",
        "ex_brick_wall": "Brick wall", "ex_block_wall": "Block wall", "block_unit": "blocks", "wall_bricks": "Bricks", "wall_blocks": "Blocks",
        "lay_mortar": "Laying mortar (1:3, waste included)", "lay_remital": "As masonry dry mortar",
        "ex_bath_floor": "Bathroom floor", "ex_bath_wall": "Bathroom walls", "tile_w": "Tile width (mm)", "tile_h": "Tile length (mm)",
        "joint": "Joint (mm)", "tile_method": "Method", "tile_box": "Tiles per box (optional)", "tile_area": "Area",
        "per_m2_tiles": "Tiles per m² (net)", "boxes": "Boxes", "box_unit": "boxes",
        "bed_mortar": "Bedding mortar (waste included)", "joint_mortar": "Joint mortar · 1:1 (waste included)",
        "depth": "Depth (m)", "t_dig_box": "Width × length × depth", "ex_dig": "Excavation", "soil": "Soil", "basis": "Volume entered is",
        "basis_bank": "Excavation (bank)", "basis_fill": "Fill (compacted)", "L_label": "L (loose ÷ bank)",
        "C_label": "C (compacted ÷ bank)", "gamma": "Bank unit weight (t/m³)", "truck_kind": "Dump truck",
        "need_fill": "Fill needed (compacted)", "bank": "Bank volume", "loose": "Loose volume (to haul)",
        "compacted": "Compacted volume", "weight": "Weight", "load": "Load per trip", "by_weight": "weight limit", "by_box": "body limit",
        "trips": "Dump trips", "trip_unit": "trips", "no_gamma": "enter a unit weight for rock",
    },
}

LEAD_TEXT = {
    "ko": {"automation": "업무 자동화 의뢰", "quantity": "자동 수량산출", "cad": "ABCHICKEND BIMCAD", "ad": "광고·제휴", "other": "기타"},
    "en": {"automation": "Custom automation", "quantity": "AI quantity takeoff", "cad": "ABCHICKEND BIMCAD", "ad": "Advertising & partnership", "other": "Other"},
}


def page_data(lang):
    """계산기 화면(JS)에 넘기는 표값."""
    en = lang == "en"
    return {
        "rebar": REBAR_KG_PER_M, "bricks": BRICKS_PER_M2, "pyeong": PYEONG_M2,
        "mortar_mix": MORTAR_MIX, "mortar_use": {} if en else MORTAR_USE, "cement_bag": CEMENT_BAG_KG,
        "sand_t": SAND_T_PER_M3, "remital": REMITAL_KG_PER_M3, "foam": FOAM_KG_PER_M3, "site_mix": SITE_CONCRETE_MIX,
        "unit_weights": [{"key": key, "t": t, "name": name_en if en else name} for key, t, name, name_en in UNIT_WEIGHTS],
        "walls": [{"key": key, "kind": kind, "per": per, "mortar": mortar, "name": name_en if en else name}
                  for key, kind, per, mortar, name, name_en in WALL_TYPES],
        "block_loss": BLOCK_LOSS, "tile_loss": TILE_LOSS,
        "tile_methods": [{"key": key, "per": per, "mix": mix, "joint": joint, "name": name_en if en else name}
                         for key, per, mix, joint, name, name_en in TILE_METHODS],
        "soils": [{"key": key, "L": list(l), "C": list(c), "g": list(g) if g else None, "name": name_en if en else name}
                  for key, l, c, g, name, name_en in SOILS],
        "trucks": [{"key": key, "ton": ton, "box": box, "name": name_en if en else name} for key, ton, box, name, name_en in DUMP_TRUCKS],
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
        "AI 비즈니스센터 → 도구·문의에서 확인"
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
