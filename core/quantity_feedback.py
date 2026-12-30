"""What a takeoff could not do on these drawings, told to the person who runs it (담당자 확인).

The reading goes on wherever it can: a file that does not open is left out, a mark no schedule
gives takes a default, a storey without a plan above loses its slab. Each of those is noted on the
way (the job's reading, the schedule links, the takeoff and rebar rows, the assumed values); this
module gathers them into one list a person can act on, each item saying

* what was not done (``title``) and how much of the quantity rides on it (``impact``, ``share``);
* why, from what the drawings showed (``why``): the schedule is there but its table was not read,
  or no schedule of that kind was uploaded at all — the two call for different actions;
* what to do (``action``): upload the missing drawing, enter the value, check it on the review page.

Most important first: quantities left out of the totals (``missing``), then the defaults by how much
rides on them (``default``), then what only needs a look (``check``). A person can mark an item
확인했어요 (``clean_checked``; kept with the floor job). The items, without file names, are also kept
per job for staff (quantity_brain.note_gaps): the gaps that come back on many drawings are the next
thing to fix in the reading itself. General rules only: nothing here knows any office's drawings.
"""
from __future__ import annotations

import os
import re
import unicodedata

LEVELS = ("missing", "default", "check")
READING = "도면 읽기"
LEVEL_LABELS = {"missing": "빠짐", "default": "기본값", "check": "확인"}
MAX_EXAMPLES = 12
MAX_CHECKED = 300
SHARE_MIN = 0.01         # a default resting on less than this share of its total is left to the assumed list
OTHER_SHARE_MIN = 0.05   # ... and the defaults that are not about a member kind need this much
WAITING_SHARE = 0.5      # an assumed value whose quantity is mostly kept out of the totals waits for a person
BAR_TEXT = re.compile(r"^\d+-[A-Z]*D\d+|@")  # a bar text read where a mark should be
XREF_FILE = re.compile(r"^x[-_ ]?ref", re.I)  # "XREF-지하주차장평면도.dwg"

# what kind of member a schedule sheet holds, by the words of its title (any office's words)
CATEGORY_WORDS = (
    ("walls", re.compile(r"벽|WALL", re.I)),
    ("columns", re.compile(r"기둥|COLUMN|BUTTRESS", re.I)),
    ("beams", re.compile(r"(?:^|[^가-힣])보(?![강호험류양])|BEAM|GIRDER|거더", re.I)),
    ("slabs", re.compile(r"슬래브|슬라브|SLAB", re.I)),
    ("stairs", re.compile(r"계단(?!실)|STAIR", re.I)),
    ("foundations", re.compile(r"기초|FOOTING|FOUNDATION|매트|PILE|파일", re.I)),
)
CATEGORY_LABELS = {"walls": "벽", "columns": "기둥", "beams": "보", "slabs": "슬래브", "stairs": "계단", "foundations": "기초"}
# the assumed value each member kind falls back to when its schedule gives nothing (rebar, then concrete)
CATEGORY_REBAR = {"walls": "plain_wall_bars", "beams": "beam_bars", "slabs": "slab_bars", "foundations": "foundation_bars",
                  "stairs": "stair_bars"}
CATEGORY_CONCRETE = {"beams": "beam_depth", "slabs": "slab_thickness"}
# other values the drawings should have given; told when much rides on them
OTHER_KEYS = ("grade", "window_height", "parapet", "foundation_thickness", "footing_bars", "door_height",
              "window_opening_height", "ceiling_height", "arch_storey_height", "exterior_finish")


def _name(path):
    return unicodedata.normalize("NFC", os.path.basename(str(path or "")))[:80]


def _examples(values, limit=MAX_EXAMPLES):
    out = []
    for value in values:
        if value and value not in out:
            out.append(value)
    return out[:limit]


def _count(values, unit="개"):
    return f"{len(values)}{unit}"


def _numbers(values, limit=4):
    values = _examples(values, 99)
    return "·".join(values[:limit]) + (f" 외 {len(values) - limit}장" if len(values) > limit else "")


def _storey(label):
    """'1' → 1층, 'B2' → 지하2층; other names as they are."""
    label = str(label or "")
    if re.fullmatch(r"\d+", label):
        return label + "층"
    if re.fullmatch(r"B\d+", label, re.I):
        return "지하" + label[1:] + "층"
    return label


def _t(kg):
    return f"{kg / 1000:,.1f}t" if kg >= 1000 else f"{kg:,.0f}kg"


def _share(share):
    return f"전체의 {share:.0%}" if share >= 0.01 else "전체의 1% 미만"


def item(id, level, topic, title, impact=None, why=None, action=None, examples=(), amount=0.0, unit="", share=None,
         edit=None, review=False):
    """One thing to tell the person. ``edit``: the assumed value (quantity_assumed.EDITABLE key) the
    person can set instead; ``review``: it is fixed on the 2D·3D review page."""
    return {"id": id, "level": level, "level_label": LEVEL_LABELS[level], "topic": topic, "title": title,
            "impact": impact, "why": why, "action": action, "examples": _examples(examples),
            "amount": round(float(amount or 0), 1), "unit": unit, "share": round(share, 4) if share is not None else None,
            "edit": edit, "review": bool(review)}


# ─────────────────────────────────────────────
#  reading: files and sheets
# ─────────────────────────────────────────────

def reading_items(reading, floor_views):
    """Files that did not open, references that were not uploaded, drawings the time did not reach."""
    reading, floor_views = reading or {}, floor_views or {}
    out = []
    failed = [_name(f.get("name")) for f in reading.get("convert_failed") or [] if isinstance(f, dict)]
    failed += [_name(name) for name in floor_views.get("unreadable") or []]
    if failed:
        out.append(item("read:files", "missing", READING, f"도면 파일 {_count(set(failed))}를 열지 못했어요",
                        impact="이 파일에 그려진 층·부재는 수량에 들어가지 않았어요",
                        action="AutoCAD에서 이 파일을 DWG 2018 형식으로 다시 저장(또는 DXF로 내보내기)해 함께 올려 주세요",
                        examples=failed))
    missing = []
    for warning in floor_views.get("warnings") or []:
        if isinstance(warning, dict):
            missing += [_name(ref) for ref in warning.get("missing_xrefs") or []]
    if missing:
        out.append(item("read:xrefs", "missing", READING, f"외부참조(XREF) 파일 {_count(set(missing))}가 올린 파일에 없어요",
                        impact="이 파일을 참조하는 평면에서 그 부분이 비어 있어요",
                        action="참조하는 파일을 함께 압축해 올리거나, 도면에 바인드(Bind)해서 올려 주세요", examples=missing))
    split = [_name(w.get("file")) for w in floor_views.get("warnings") or [] if isinstance(w, dict) and w.get("split_failed")]
    if split:
        out.append(item("read:split", "check", READING, f"도면 {_count(split, '장')}을 층별로 나누지 못했어요",
                        impact="이 파일의 평면이 한 층으로 읽혔을 수 있어요",
                        action="2D·3D 검토에서 이 파일의 층이 맞는지 봐 주세요", examples=split, review=True))
    if floor_views.get("partial"):
        out.append(item("read:partial", "missing", READING, "도면이 많아 정해진 시간 안에 평면을 다 칠하지 못했어요",
                        impact="일부 층·동이 수량에서 빠졌어요 (구조 평면을 먼저 읽었어요)",
                        action="동별로 나눠 올리면 빠짐없이 읽어요"))
    skipped = [_name(n) for n in reading.get("links_skipped") or []]
    if skipped:
        out.append(item("read:schedules_time", "default", READING, f"시간 안에 다 읽지 못한 구조 도면이 {_count(skipped)} 있어요",
                        impact="이 도면의 일람표 값 대신 기본값으로 셌을 수 있어요",
                        action="일람표·배근도 파일만 따로 올리거나 동별로 나눠 올리면 다 읽어요", examples=skipped))
    broken = [_name(n) for n in reading.get("links_failed") or []]
    if broken:
        out.append(item("read:schedules_failed", "default", READING, f"구조 도면 {_count(broken)}에서 일람표를 읽지 못했어요",
                        impact="이 도면의 일람표 값 대신 기본값으로 셌을 수 있어요",
                        action="DWG 2018 형식으로 다시 저장해 올려 주세요", examples=broken))
    ole = [f for f in reading.get("ole_unread") or [] if isinstance(f, dict)]
    if ole:
        count = sum(int(f.get("count") or 0) for f in ole)
        out.append(item("read:ole_tables", "default", READING, f"엑셀로 붙여 넣은 표 {count}개를 읽지 못했어요",
                        impact="그 표가 일람표라면 그 부재는 기본값으로 셌어요",
                        why="엑셀 97-2003 형식으로 붙였거나, 돌려 놓았거나, 파일이 손상된 표예요",
                        action="엑셀 2007 이상(.xlsx)으로 다시 붙이거나, 표를 캐드 글자로 풀어(EXPLODE) 다시 올려 주세요",
                        examples=[_name(f.get("name")) for f in ole]))
    arch = [f for f in (reading.get("arch_failed") or []) + (reading.get("arch_skipped") or []) if isinstance(f, dict)]
    if arch:
        labels = sorted({str(f.get("label") or "건축 일람표") for f in arch})
        out.append(item("read:arch_schedules", "default", READING, f"{'·'.join(labels)} 도면 {_count(arch)}를 읽지 못했어요",
                        impact="창·문 크기와 실 마감을 기본값과 실 이름으로 정했어요",
                        action="DWG 2018 형식으로 다시 저장해 올려 주세요", examples=[_name(f.get("name")) for f in arch]))
    return out


def schedule_sheets(links):
    """[(plan index, drawing number, title, {member kinds by its title}, {kinds it gave values for})] of the
    schedule sheets the reading linked."""
    gave = {}
    for mark in (links or {}).get("marks") or []:
        for spec in mark.get("specs") or []:
            if isinstance(spec, dict) and isinstance(spec.get("plan"), int):
                gave.setdefault(spec["plan"], set()).add(mark.get("category"))
    out = []
    for index, plan in enumerate((links or {}).get("plans") or []):
        if plan.get("kind") != "schedule":
            continue
        title = str(plan.get("drawing_title") or "")
        kinds = {category for category, words in CATEGORY_WORDS if words.search(title)}
        out.append((index, plan.get("drawing_number") or "", title, kinds, gave.get(index, set())))
    return out


def unread_schedules(links):
    """{member kind: [(drawing number, title)]} of schedule sheets that name a kind and gave nothing at
    all (a sheet that gave another kind was read: its title names a kind its table does not hold)."""
    out = {}
    for _index, number, title, kinds, gave in schedule_sheets(links):
        if gave:
            continue
        for kind in kinds:
            out.setdefault(kind, []).append((number, title))
    return out


def sheet_items(links):
    """Sheets the reading could not place: numbers read twice, frames without a number, sheets the
    drawing list does not hold, and schedules whose table gave nothing."""
    issues = [i for i in (links or {}).get("issues") or [] if isinstance(i, dict)]
    out = []
    twice = [f"{i.get('drawing_number')} ({i.get('count')}장)" for i in issues if i.get("reason") == "cad_duplicate_number"]
    if twice:
        out.append(item("sheet:duplicate", "check", READING, f"같은 도면 번호가 여러 장인 도면이 {_count(twice)} 있어요",
                        impact="개정 전 도면이 섞였다면 같은 부재를 두 번 읽었을 수 있어요",
                        action="옛 도면이 섞였으면 최신 도면만 남겨 다시 올려 주세요", examples=twice))
    unnamed = [_name(i.get("file")) for i in issues if i.get("reason") in ("cad_sheet_unidentified", "cad_sheet_title_only", "cad_sheet_conflict")]
    unnamed = [name for name in unnamed if not XREF_FILE.match(name)]  # drawn into the sheets: has no title block of its own
    if unnamed:
        out.append(item("sheet:unnamed", "check", READING, f"도면 번호를 읽지 못한 도면이 {_count(unnamed, '장')} 있어요",
                        impact="이 도면의 부재·일람표가 다른 도면과 연결되지 않았을 수 있어요",
                        action="표제란에 도면 번호가 글자로 적혀 있는지 봐 주세요 (블록 속 그림이나 이미지면 못 읽어요)",
                        examples=unnamed))
    unlisted = [str(i.get("drawing_number") or _name(i.get("file"))) for i in issues if i.get("reason") == "cad_sheet_not_in_index"]
    if unlisted:
        out.append(item("sheet:not_in_index", "check", READING, f"도면목록표에 없는 도면 {_count(unlisted, '장')}은 부재 연결에서 뺐어요",
                        impact="이 도면의 부재·일람표는 수량에 쓰지 않았어요",
                        action="옛 도면이면 그대로 두고, 새로 넣은 도면이면 도면목록표에 올려 다시 올려 주세요", examples=unlisted))
    unread = []
    for _index, number, title, kinds, gave in schedule_sheets(links):
        if kinds and not gave and kinds != {"stairs"}:  # stair schedules are not read at all (see marks:stairs)
            unread.append(f"{number} {title}".strip()[:60])
    if unread:
        out.append(item("sheet:unread_schedules", "default", READING, f"일람표 도면 {_count(unread, '장')}에서 값을 읽지 못했어요",
                        impact="이 일람표의 부재는 기본값으로 셌어요 (아래 부재별 항목에 얼마나 걸렸는지 있어요)",
                        why="표의 칸 구성이 아직 읽지 못하는 형식이에요",
                        action="그 부재의 배근·두께를 '임의로 정한 것'에 넣으면 다시 계산해요", examples=unread))
    return out


# ─────────────────────────────────────────────
#  members: marks no schedule gave
# ─────────────────────────────────────────────

def _undefined(links, category):
    return [m.get("mark") for m in (links or {}).get("marks") or []
            if m.get("category") == category and m.get("occurrences") and not m.get("specs")
            and not BAR_TEXT.search(str(m.get("mark") or ""))]


def _assumed_by_key(*results):
    out = {}
    for result in results:
        for entry in (result or {}).get("assumed") or []:
            if entry.get("key") and entry["key"] not in out:
                out[entry["key"]] = entry
    return out


def _concrete_total(takeoff):
    return sum(float((((b.get("totals") or {}).get("concrete")) or {}).get("total") or 0)
               for b in (takeoff or {}).get("buildings") or [])


def _rebar_gaps(rebar):
    """{member kind: {mark: length m or count}} of marks whose schedule row gave no bars, all storeys."""
    out = {}
    for building in (rebar or {}).get("buildings") or []:
        for row in building.get("rows") or []:
            for category, marks in (row.get("gaps") or {}).items():
                for mark, value in marks.items():
                    out.setdefault(category, {})
                    out[category][mark] = out[category].get(mark, 0.0) + float(value or 0)
    return out


def member_items(links, takeoff=None, rebar=None):
    """Per member kind: marks drawn on the plans that no schedule gave (and why: the schedule was not
    read, or none was uploaded), with what rides on the default they took."""
    if not links:
        return []
    assumed = _assumed_by_key(takeoff, rebar)
    unread = unread_schedules(links)
    have = {}
    for _index, number, _title, kinds, _gave in schedule_sheets(links):
        for kind in kinds:
            have.setdefault(kind, []).append(number)
    rebar_total = float((rebar or {}).get("net_kg") or 0)
    concrete_total = _concrete_total(takeoff)
    unbarred = _rebar_gaps(rebar)
    out = []
    for category in ("walls", "columns", "beams", "slabs", "foundations", "stairs"):
        label = CATEGORY_LABELS[category]
        marks = _undefined(links, category)
        marks += [m for m in sorted(unbarred.get(category, {}), key=lambda m: -unbarred[category][m]) if m not in marks]
        bars = assumed.get(CATEGORY_REBAR.get(category)) if rebar is not None else None
        size = assumed.get(CATEGORY_CONCRETE.get(category))
        bars_share = (float(bars["amount"]) / rebar_total) if bars and rebar_total else 0.0
        size_share = (float(size["amount"]) / concrete_total) if size and concrete_total else 0.0
        not_read = unread.get(category) or []
        if not marks and bars_share < SHARE_MIN and size_share < SHARE_MIN and not (not_read and (bars or size)):
            continue
        impact = []
        if bars and bars_share >= SHARE_MIN / 10:
            impact.append(f"철근 {_t(float(bars['amount']))}({_share(bars_share)})은 기본값으로 셌어요: {bars['value']}")
        if size and size_share >= SHARE_MIN / 10:
            impact.append(f"콘크리트 {float(size['amount']):,.0f}㎥({_share(size_share)})는 기본값으로 셌어요: {size['value']}")
        level = "default"
        if category == "columns" and unbarred.get("columns"):
            level = "missing"
            count = sum(unbarred["columns"].values())
            impact.insert(0, f"주근을 못 찾은 기둥 {count:,.0f}개(층별 합)는 철근을 넣지 않았어요")
        if category == "columns" and _undefined(links, "columns"):
            impact.append("크기를 못 찾은 기둥은 벽으로 셌어요 (콘크리트는 들어가고, 철근은 부호 없는 벽 배근으로)")
        if category == "stairs":
            why = "계단 일람표는 아직 읽지 않아요 — 계단 철근은 계단 평면 1㎡당 무게로 셌어요"
            action = "계단 일람표가 있으면 1㎡당 철근량을 '임의로 정한 것'에서 바꿔 주세요"
        elif not_read:
            why = f"{label} 일람표({_numbers(n for n, _title in not_read)})는 올라왔는데 표를 읽지 못했어요 — 이 부호들이 그 표에 있을 수 있어요"
            action = "그 일람표의 값을 '임의로 정한 것'에 넣어 주세요. 넣으면 다시 계산해요"
        elif not have.get(category):
            why = f"올린 도면에 {label} 일람표가 없어요"
            action = f"{label} 일람표 도면을 함께 올려 주세요" + (" (아니면 '임의로 정한 것'에 값을 넣어 주세요)" if bars or size else "")
        else:
            why = f"{label} 일람표({_numbers(have[category])})에 이 부호가 없어요 — 부호가 다르게 적혔거나 다른 도면에 있을 수 있어요"
            action = "일람표와 평면의 부호를 맞춰 보고, 빠진 일람표가 있으면 함께 올려 주세요"
        if category == "stairs":
            title = "계단 철근은 일람표 대신 1㎡당 무게로 셌어요"
        elif marks:
            title = f"{label} 부호 {len(marks)}개를 일람표에서 못 찾았어요"
        elif not_read:
            title = f"{label} 일람표를 읽지 못해 기본값으로 셌어요"
        else:
            title = f"{label}의 배근·크기를 도면에서 못 찾아 기본값으로 셌어요"
        edit = (CATEGORY_REBAR.get(category) if bars else None) or (CATEGORY_CONCRETE.get(category) if size else None)
        out.append(item(f"marks:{category}", level, "부재 일람표", title, impact=" · ".join(impact) or None, why=why,
                        action=action, examples=marks, amount=float(bars["amount"]) if bars else float(size["amount"]) if size else 0,
                        unit="kg" if bars else "㎥" if size else "", share=max(bars_share, size_share) or None, edit=edit))
    listed_only = []
    for mark in (links or {}).get("marks") or []:
        flags = mark.get("flags") or []  # a mark the plans use without writing it ("그 외 슬래브는 S1") is not missing
        if ("defined_not_on_plans" in flags and "unlabelled_default_on_plans" not in flags
                and mark.get("category") in ("walls", "columns", "beams", "slabs")
                and not BAR_TEXT.search(str(mark.get("mark") or ""))):
            listed_only.append(f"{CATEGORY_LABELS[mark['category']]} {mark.get('mark')}")
    if listed_only:
        out.append(item("marks:listed_only", "check", "부재 일람표", f"일람표에는 있는데 평면에서 못 찾은 부호가 {_count(listed_only)} 있어요",
                        impact="그 부재가 그려진 평면이 빠졌다면 그만큼 수량이 빠졌어요",
                        why="평면도가 빠졌거나, 평면에 부호가 다르게 적혔거나, 상세도에서만 쓰는 부호일 수 있어요",
                        action="그 부호가 그려진 평면도가 올라갔는지 봐 주세요", examples=listed_only))
    return out


# ─────────────────────────────────────────────
#  storeys: levels, rows left out or approximate
# ─────────────────────────────────────────────

LEVEL_REASONS = {"elevation_differs_between_drawings": "도면마다 달라요", "storey_height_out_of_range": "층고로 보기 어려운 값이에요",
                 "section_detail_differs_from_elevation": "단면 상세와 입면이 달라요"}


def level_items(levels):
    """Storey levels the drawings disagree on (the review page sets a storey's height)."""
    found = []
    for conflict in ((levels or {}).get("conflicts") or []) if isinstance(levels, dict) else []:
        reason = LEVEL_REASONS.get(conflict.get("reason"))
        if not reason:
            continue
        values = " / ".join(f"{float(v):g}m" for v in conflict.get("values") or [] if isinstance(v, (int, float)))
        section = conflict.get("section") or ""
        found.append(f"{section + ' ' if section and section != '공통' else ''}{_storey(conflict.get('level'))}: {values} ({reason})")
    if not found:
        return []
    return [item("levels:conflict", "check", "층 높이", f"층 레벨이 맞지 않는 곳이 {_count(found, '곳')} 있어요",
                 impact="층고가 틀리면 벽·기둥 콘크리트와 거푸집이 층고만큼 달라져요",
                 why="단면도·입면도·평면도에 적힌 레벨이 서로 달라요",
                 action="맞는 레벨을 확인하고, 2D·3D 검토에서 그 층의 층고를 고쳐 주세요 (고치면 다시 계산해요)",
                 examples=found, review=True)]


def _where(building, row):
    return f"{building.get('name')} {row.get('label') or row.get('key')}"


def storey_items(takeoff):
    """Storeys the takeoff could not count in full: no plan above, beams not linked, approximate rows."""
    out = []
    no_plan, unlinked, approximate, drawn_cols = [], [], [], []
    approx_m3 = drawn_area = 0.0
    for building in (takeoff or {}).get("buildings") or []:
        for row in building.get("rows") or []:
            for gap in row.get("gaps") or []:
                if gap.get("kind") == "no_plan_above":
                    no_plan.append(_where(building, row))
                elif gap.get("kind") == "beams_unlinked":
                    unlinked.append(_where(building, row))
                elif gap.get("kind") in ("columns_unlabelled", "columns_partly_unlabelled"):
                    drawn_cols.append(_where(building, row))
                    drawn_area += float(gap.get("area") or 0)
            if row.get("approximate") and row.get("key") != "FT":
                approximate.append(_where(building, row))
                approx_m3 += float(((row.get("concrete") or {}).get("total")) or 0)
    if no_plan:
        out.append(item("storeys:no_plan_above", "missing", "층", f"위층 평면이 없어 슬래브·보가 빠진 층이 {_count(no_plan)} 있어요",
                        impact="그 층 위 바닥 슬래브와 보의 콘크리트·거푸집·철근이 빠졌어요",
                        action="빠진 층의 구조평면도를 함께 올려 주세요", examples=no_plan))
    if unlinked:
        out.append(item("storeys:beams_unlinked", "missing", "층", f"보를 일람표 평면과 잇지 못한 층이 {_count(unlinked)} 있어요",
                        impact="그 층의 보 콘크리트·거푸집·철근이 빠졌어요",
                        why="이 층 평면의 보 부호가 어느 일람표와도 이어지지 않았어요",
                        action="그 층 구조평면도와 보 일람표가 함께 올라갔는지 봐 주세요", examples=unlinked))
    if drawn_cols:
        out.append(item("storeys:columns_unlabelled", "check", "층", f"기둥 부호 없이 그려진 단면으로 기둥을 센 층이 {_count(drawn_cols)} 있어요",
                        impact=f"기둥 단면 {drawn_area:,.1f}㎡ (층고만큼 콘크리트·거푸집), 철근은 이 현장에 가장 많은 기둥의 배근으로 가정했어요",
                        why="그 층 평면과 아래층 평면에 기둥 부호가 없거나 일부 기둥에만 있어요",
                        action="기둥 부호가 적힌 평면이나 기둥 일람표가 있으면 함께 올려 주세요", examples=drawn_cols, review=True))
    if approximate:
        out.append(item("storeys:approximate", "check", "층", f"근사로 계산해 합계에서 따로 둔 층이 {_count(approximate)} 있어요",
                        impact=f"콘크리트 {approx_m3:,.0f}㎥는 합계 막대에 넣지 않고 따로 보여요",
                        why="동 평면과 주차장 평면이 겹쳐 그려졌거나, 평면 외곽이 열려 있어요",
                        action="2D·3D 검토에서 그 층을 봐 주세요", amount=approx_m3, unit="㎥", examples=approximate, review=True))
    return out


# ─────────────────────────────────────────────
#  values kept out of the totals, other defaults
# ─────────────────────────────────────────────

WAITING_ACTIONS = {
    "foundation_thickness": "층별 수량 카드의 기초 두께 칸에 두께를 넣으면 합계에 들어가요 (그 위 철근도 함께 들어가요)",
    "unnamed_rooms": "2D·3D 검토에서 그 실의 마감을 고르면 마감 수량에 들어가요",
}


def assumed_items(takeoff=None, rebar=None, arch=None):
    """Assumed values that keep their quantity out of the totals until a person answers, and the other
    values the drawings should have given that carry much of a total."""
    out = []
    totals = {"㎥": _concrete_total(takeoff), "kg": float((rebar or {}).get("net_kg") or 0)}
    member_keys = set(CATEGORY_REBAR.values()) | set(CATEGORY_CONCRETE.values())
    for source in (takeoff, rebar, arch):
        for entry in (source or {}).get("assumed") or []:
            key, amount, left = entry.get("key"), float(entry.get("amount") or 0), float(entry.get("left_out") or 0)
            if entry.get("set"):
                continue
            unit = entry.get("unit") or ""
            amount_text = _t(amount) if unit == "kg" else f"{amount:,.0f}{unit}"
            total = totals.get(unit)
            if left > 0 and left >= WAITING_SHARE * amount and (entry.get("edit") or key in WAITING_ACTIONS):
                left_text = _t(left) if unit == "kg" else f"{left:,.0f}{unit}"
                share = left / total if total else None
                label = re.sub(r"\s*\([^)]*\)$", "", str(entry.get("label") or key))  # "(마감에서 뺐어요)" says it twice
                out.append(item(f"waiting:{key}", "missing", "확인 기다림",
                                (f"이름을 못 읽은 실은 마감 합계에서 빼 두었어요 ({left_text})" if key == "unnamed_rooms"
                                 else f"{label}: 도면에서 못 찾아 합계에서 빼 두었어요 ({left_text})"),
                                impact=(f"{_share(share)}가 합계 밖에 있어요 · " if share else "") +
                                       (f"지금 값 {entry.get('value')}" if key != "unnamed_rooms" else "이름이 안 읽힌 실의 바닥·벽·천장 마감"),
                                action=WAITING_ACTIONS.get(key, "'임의로 정한 것'에서 값을 정하면 합계에 들어가요"),
                                amount=left, unit=unit, share=share, edit=key if entry.get("edit") else None,
                                review=key == "unnamed_rooms"))
                continue
            if key in member_keys or key not in OTHER_KEYS:
                continue
            share = amount / total if total else None
            if share is None or share < OTHER_SHARE_MIN:
                continue
            out.append(item(f"default:{key}", "default", "기본값", f"{entry.get('label')}: 도면에서 못 찾아 기본값으로 셌어요 ({entry.get('value')})",
                            impact=f"{amount_text}({_share(share)})가 이 값에 걸려 있어요",
                            action=("도면의 값을 '임의로 정한 것'에서 골라 주세요. 고르면 다시 계산해요" if entry.get("edit")
                                    else entry.get("change") or "도면의 값을 확인해 주세요"),
                            amount=amount, unit=unit, share=share, edit=key if entry.get("edit") else None))
    return out


def arch_items(arch):
    """The architectural takeoff: schedules not read, rooms left out of the finishes."""
    if not arch or not arch.get("buildings"):
        return []
    out = assumed_items(arch=arch)
    schedule, finish = arch.get("schedule") or {}, arch.get("finish_check") or {}
    if schedule and not schedule.get("read"):
        out.append(item("arch:opening_schedule", "default", "건축", "창호일람표를 찾지 못해 창·문 높이를 기본값으로 봤어요",
                        impact="창·문 크기는 평면 블록 폭과 기본 높이로 셌어요",
                        action="창호일람표 도면을 함께 올려 주세요"))
    if finish and not finish.get("read") and finish.get("by_name"):
        out.append(item("arch:finish_schedule", "default", "건축", "실내재료마감표를 찾지 못해 실 이름으로 마감을 정했어요",
                        impact=f"실 이름 {len(finish['by_name'])}종의 마감을 이름(거실·욕실·발코니 …)으로 정했어요",
                        action="실내재료마감표 도면을 함께 올려 주세요"))
    return out


# ─────────────────────────────────────────────
#  the list
# ─────────────────────────────────────────────

def clean_checked(raw):
    """The item ids a person marked 확인했어요."""
    if not isinstance(raw, list):
        return []
    out = []
    for value in raw[:MAX_CHECKED]:
        if isinstance(value, str) and re.fullmatch(r"[a-z_]+:[a-z_]+", value) and value not in out:
            out.append(value)
    return out


def rank(items, checked=()):
    """Left out first, then defaults by share, then checks; within each, what could not be read
    first (it makes the rest less sure); what a person already checked last."""
    checked = set(checked or ())
    seen, out = set(), []
    for entry in items:
        if entry["id"] in seen:
            continue
        seen.add(entry["id"])
        out.append(dict(entry, checked=entry["id"] in checked))
    return sorted(out, key=lambda e: (e["checked"], LEVELS.index(e["level"]), e["topic"] != READING,
                                      -(e["share"] or 0), -e["amount"]))


def collect(reading=None, floor_views=None, links=None, takeoff=None, rebar=None, arch=None, checked=()):
    """Everything the person should know about this job, most important first."""
    floor_views = floor_views or {}
    items = (reading_items(reading, floor_views) + sheet_items(links) + storey_items(takeoff) +
             level_items(floor_views.get("levels")) + member_items(links, takeoff, rebar) +
             assumed_items(takeoff, rebar) + (arch_items(arch) if arch else []))
    return rank(items, checked)


def summary(items):
    """What staff keep per job: kinds and titles only (no file names, no examples)."""
    return [{"id": e["id"], "level": e["level"], "title": e["title"][:120], "share": e.get("share"),
             "checked": bool(e.get("checked"))} for e in items or []]
