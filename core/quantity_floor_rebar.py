"""Rebar by storey from CAD: the schedules' bars laid on the lengths, counts and areas the floor
takeoff measured (no AI). Same rule as the concrete: storey N = walls and columns of plan N +
the slab and beams of plan N+1.

- walls, by mark: the schedule row whose floor range covers the storey gives the vertical and
  horizontal bars; two layers when the wall is 180 mm or thicker; vertical bars run the storey
  height plus a lap, horizontal bars run the wall plus a lap every 10 m (stock bar). Walls the
  plan does not mark take the storey's most used wall row (or the default).
- columns: main bars × (storey height + lap) + hoops round the section less cover.
- beams (plan above): top and bottom bars (rows for the ends and the middle each cover half the
  span) anchored at both ends + stirrups at their spacing.
- slab (plan above): the slab area × each bar layer at its spacing (default two layers, two ways).
Laps and anchorages come from quantity_calc (the general notes' tables when read, else the
KDS formula, marked as an estimate). Steel grade from the bar text (HD = SD400, SHD = SD500,
UHD = SD600, SD___), else the general notes' grade table, else SD400 (said so in the notes).
Weights by the KS unit weights; the total with the 3 % cutting and loss allowance is given too.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from . import quantity_calc as qc
from . import quantity_schedules as sch
from .quantity_assumed import REBAR, Assumed, clean_overrides, pick, said

REBAR_VERSION = 1
KINDS = ("foundation", "wall", "opening", "column", "beam", "slab", "stair")
KIND_LABELS = {"foundation": "기초", "wall": "벽", "opening": "개구부·단부 보강", "column": "기둥", "beam": "보", "slab": "슬래브",
               "stair": "계단"}
STAIR_KG_PER_M2 = 35.0  # stair flights and landings per m² of stair plan (an assumption, said in the notes)
FOUNDATION_BARS = "D16@300"  # top and bottom, each way, when the foundation plan gives none
FOOTING_BARS = "D16@300"     # bottom bars of a footing (isolated or wall) when its schedule row gives none
WALL_FOOTING_DIST = "D13@300"  # distribution bars along a wall footing when its row gives none
COVER_M = 0.04
HOOK_M = 0.2               # two 135° hooks of a stirrup or hoop, roughly
DOUBLE_LAYER_MIN_M = 0.18  # walls this thick get bars at both faces
COUNTED_WALL_PIECE_M = 1.5  # a wall listed by bar count ("12 - D13") is a pier about this long
DEFAULTS = {
    "wall": {"vertical_bar": "D10@300", "horizontal_bar": "D10@300"},  # the usual unmarked wall (W0)
    "slab": ["D10@200", "D10@200", "D10@200", "D10@200"],  # top and bottom, both ways
    "beam": {"top_bar": "3-D19", "bottom_bar": "3-D19", "stirrup": "D10@200"},
    "column": {"main_bar": "8-D19", "hoop_mid": "D10@200"},
}
GRADE_COLORS = {"SD400": "#4ade80", "SD500": "#f59e0b", "SD600": "#f43f5e"}
# standard details around an opening in a wall: 2 bars each side (full storey height), 2 bars
# above and below running 0.6 m past it, and U-bars closing the two wall ends at the
# horizontal bar spacing
OPENING_BAR = "D16"
OPENING_BARS = 2
OPENING_EXTEND_M = 0.6
OPENING_WIDTH_M = 1.8      # average opening width when only the total is known (older results)
U_BAR_LEG_M = 0.3


def _key(text):
    return re.sub(r"\s+", "", str(text or "")).upper()


def _default_keys():
    """Bar texts the tool puts in on its own (each listed as its own assumption): their grade is
    part of that default, not a grade missing from the drawings."""
    texts = [FOUNDATION_BARS, FOUNDATION_BARS + "(T/B, EW)", FOOTING_BARS, WALL_FOOTING_DIST, OPENING_BAR, "D16", "D13"]
    for value in DEFAULTS.values():
        texts.extend(value.values() if isinstance(value, dict) else value)
    return {_key(text) for text in texts}


DEFAULT_KEYS = _default_keys()


TRANSFER_MARK = re.compile(r"^\d*T(?:W?G|C|B)\d", re.I)  # transfer girders and columns: TG1, 1TG2, TWG1, TC1, TB1


def grade_of(text, diameter, general_spec):
    """(grade, from the drawing?) of one bar text such as 'HD13@200' or '4-SHD19'."""
    key = _key(text)
    if "UHD" in key:
        return "SD600", True
    if "SHD" in key:
        return "SD500", True
    match = re.search(r"SD\s*(\d{3})", key)
    if match:
        return "SD" + match.group(1), True
    spec = general_spec or {}
    # the drawing's own rule by bar size ("fy = 500 MPa(HD16이상)") comes before the habit of
    # reading HD as SD400: offices write HD for every deformed bar whatever its grade
    if spec.get("rebar_grade_table") or spec.get("rebar_grade"):
        return "SD%d" % int(qc._rebar_fy_mpa(spec, f"D{diameter}")), True
    if re.search(r"(^|[^A-Z])HD\d", key):
        return "SD400", True
    return spec.get("_default_grade") or "SD400", False  # a person may set the grade of unmarked bars


class _Tally:
    """kg by member kind and by (diameter, grade), with the notes of what was assumed."""

    def __init__(self, general_spec):
        self.spec = general_spec
        self.kg = dict.fromkeys(KINDS, 0.0)
        self.bars = defaultdict(float)
        self.notes = []
        self.guessed_grade = False
        self.guessed_kg = 0.0
        self.estimated_laps = False
        self.transfer = False  # tallying a transfer storey member (TG, TC …): its own grade rule

    def add(self, kind, text, diameter, length_m):
        if not diameter or length_m <= 0:
            return
        size = f"D{diameter}"
        weight, error = qc.rebar_weight(size, length_m)
        if error:
            self.note(f"{size}는 단위중량을 몰라 뺐어요")
            return
        spec = self.spec
        if self.transfer and (spec or {}).get("_transfer_grade_table"):
            spec = dict(spec, rebar_grade_table=spec["_transfer_grade_table"])
        grade, known = grade_of(text, diameter, spec)
        if not known and _key(text) not in DEFAULT_KEYS:  # a drawn bar written without its grade
            self.guessed_grade = True
            self.guessed_kg += weight
        self.kg[kind] += weight
        self.bars[f"{size}|{grade}"] += weight

    def note(self, text):
        if text not in self.notes:
            self.notes.append(text)

    def total(self):
        return sum(self.kg.values())

    def assumed_common(self, used):
        """The grade and lap assumptions every storey can share, onto ``used``."""
        grade = (self.spec or {}).get("_default_grade")
        source = ((self.spec or {}).get("_default_grade_from") or "person") if grade else "assumed"
        if self.guessed_kg or grade:
            used.append(("grade", "강종 표기 없는 철근", said(grade or "SD400", source), self.guessed_kg,
                         "구조일반사항의 강종 표를 읽으면 그 값을 써요", grade or "SD400", source == "person"))
        if self.estimated_laps:
            used.append(("laps", "이음·정착길이", "KDS 공식 추정", 0.0, "구조일반사항의 이음·정착 표를 읽으면 그 값을 써요", None, False))

    def lap(self, diameter, category, top=False):
        length, source = qc.get_splice_length(f"D{diameter}", self.spec, top_bar=top, category=category)
        if source == qc.EXCLUDED_SOURCE:
            self.note(f"D{diameter} 이음길이를 일반사항에서 못 찾아 뺐어요")
            return 0.0
        self.estimated_laps = self.estimated_laps or source.startswith("추정")
        return length

    def anchor(self, diameter, category, top=False, hook=True):
        length, source = qc.get_anchorage_length(f"D{diameter}", self.spec, top_bar=top, hook=hook, category=category)
        if source == qc.EXCLUDED_SOURCE:
            self.note(f"D{diameter} 정착길이를 일반사항에서 못 찾아 뺐어요")
            return 0.0
        self.estimated_laps = self.estimated_laps or source.startswith("추정")
        return length


# ── schedule rows ──

def _typical_column(links):
    """(mark, schedule values, b, h) of the column the plans label most often with bars in its
    schedule row, for columns drawn without a mark; the default column when none is read."""
    from . import quantity_floor_takeoff as ft
    best = None
    for item in (links or {}).get("marks") or []:
        if item.get("category") != "columns" or not item.get("mark"):
            continue
        count = int(item.get("label_total") or 0) or sum(int(o.get("count") or 0) for o in item.get("occurrences") or [])
        rows = _rows_of(links, "columns", item["mark"])
        values = next((r.get("values") or {} for r in rows if (r.get("values") or {}).get("main_bar")), None)
        b, h = ft._size((values or {}).get("size")) if values else (None, None)
        if values and b and h and count and (best is None or count > best[0]):
            best = (count, item["mark"], values, b, h)
    if best:
        return best[1], best[2], best[3], best[4]
    return None, dict(DEFAULTS["column"]), 0.5, 0.5


def _rows_of(links, category, mark, index=None):
    """Schedule rows of a mark: those of one schedule entry (``index``, as the takeoff chose it by
    level), else the first entry's; a column or wall listed again for other floors ("C202" 지상2층~
    and 지하2층~) gives all its rows, so the row of the storey can be picked."""
    pool = (links or {}).get("schedule_rows") or []
    if isinstance(index, int) and 0 <= index < len(pool) and pool[index]:
        return pool[index]
    found = []
    for item in (links or {}).get("marks") or []:
        if item.get("category") != category or item.get("mark") != mark:
            continue
        for spec in item.get("specs") or []:
            index = spec.get("rows")
            rows = pool[index] if isinstance(index, int) and 0 <= index < len(pool) else (spec.get("rows") or [])
            if isinstance(rows, list) and rows:
                if category not in ("columns", "walls"):
                    return rows
                found += [row for row in rows if row not in found]
    return found


def _row_for_level(rows, level_key):
    """The row whose floor range covers the storey, else the only/first row."""
    covering = [r for r in rows if level_key in (sch.parse_level_text(r.get("levels_text") or "") or [])]
    return (covering or rows or [None])[0]


def _spaced(text):
    found = sch.parse_spaced(text or "")
    return (found[0], found[1] / 1000.0) if found and found[1] else None


def _bars(text):
    return sch.parse_bars(text or "")


def _plans_of(links, building, sheet, level=None):
    from . import quantity_floor_takeoff as ft
    return ft.sheet_plans(links, building, sheet, level)


def _wall_runs(links, building, sheet, level=None):
    """[(mark, length m, thickness m)] of marked walls on one plan sheet."""
    wanted = _plans_of(links, building, sheet, level)
    runs = []
    if not wanted:
        return runs
    for item in (links or {}).get("marks") or []:
        if item.get("category") != "walls":
            continue
        typical = item.get("typical_plans") or []
        seen = {place.get("plan") for place in typical}
        # marks placed on a floor plan itself (not through a unit plan) count the same way
        places = typical + [p for p in item.get("occurrences") or [] if p.get("plan") not in seen]
        for place in places:
            if place.get("plan") not in wanted:
                continue
            for width, length in ((place.get("measured") or {}).get("widths") or {}).items():
                try:
                    runs.append((item.get("mark"), float(length) / 1000.0, float(width) / 1000.0))
                except (TypeError, ValueError):
                    continue
    return runs


WALL_PIECE_PER_LABEL_M = 4.0  # wall length one mark label stands for when its lines are not measured (an assumption)


def _wall_mix(links, building, sheet, level=None):
    """[(label count, row values, thickness m)] of the marked walls labelled on one storey's plans
    whose lines were not measured (a label placed on a unit plan or away from its wall line), with
    the storey's schedule row; most labelled first."""
    wanted = _plans_of(links, building, sheet, level)
    if not wanted:
        return []
    found, kept = Counter(), {}
    for item in (links or {}).get("marks") or []:
        if item.get("category") != "walls":
            continue
        typical = item.get("typical_plans") or []
        seen = {place.get("plan") for place in typical}
        places = typical + [p for p in item.get("occurrences") or [] if p.get("plan") not in seen]
        count = sum(p.get("count") or 1 for p in places
                    if p.get("plan") in wanted and not (p.get("measured") or {}).get("widths"))
        if not count:
            continue
        values = (_row_for_level(_rows_of(links, "walls", item.get("mark")), level or "") or {}).get("values") or {}
        if not (_spaced(values.get("vertical_bar")) or _bars(values.get("vertical_bar"))) or not _spaced(values.get("horizontal_bar")):
            continue
        thickness = (sch.parse_mm(values.get("thickness")) or 200) / 1000.0
        key = (values.get("vertical_bar"), values.get("horizontal_bar"), round(thickness, 3))
        found[key] += count
        kept.setdefault(key, (values, thickness))
    return [(count, kept[key][0], kept[key][1]) for key, count in found.most_common()]


def _outer_wall_marks(links, building, sheet, level=None):
    """{mark: labels} of basement outer walls (rows with outer-face bars, from a 지하외벽 section
    schedule) labelled on one plan away from any wall line: their length is the plan's outer walls.
    When the storey's plan names none, the walls may be labelled on another plan of that floor (구미공단4
    labels them on the 주심도 S-601, not the 기초구조평면도 S-621 the storey is measured on): the plan of
    the floor labelling the most, so a plan and its enlarged parts are not counted twice."""
    wanted = _plans_of(links, building, sheet, level)
    if not wanted:
        return Counter()
    by_plan = defaultdict(Counter)
    for item in (links or {}).get("marks") or []:
        if item.get("category") != "walls":
            continue
        rows = _rows_of(links, "walls", item.get("mark"))
        if not any((r.get("values") or {}).get("vertical_bar_ext") for r in rows):
            continue
        for place in item.get("occurrences") or []:
            if not (place.get("measured") or {}).get("widths"):
                by_plan[place.get("plan")][item.get("mark")] += place.get("count") or 1
    found = Counter()
    for index in wanted:
        found.update(by_plan.get(index) or {})
    if found or not level:
        return found
    plans = (links or {}).get("plans") or []
    sections = {plans[index].get("section") or "" for index in wanted if 0 <= index < len(plans)}
    floor = [index for index in by_plan if isinstance(index, int) and 0 <= index < len(plans)
             and plans[index].get("kind") == "floor_plan" and (plans[index].get("levels") or []) == [level]
             and (plans[index].get("section") or "") in sections]
    best = max(floor, key=lambda index: (sum(by_plan[index].values()), -index), default=None)
    return Counter(by_plan[best]) if best is not None else found


def _basement_outer_faces(levels, plans, index):
    """Outer wall faces of the nearest other basement storey (below first): a deck plan drawn open
    where it joins the towers' basements measures none, its outer walls stand over those below."""
    from . import quantity_floor_takeoff as ft
    order = list(range(index - 1, -1, -1)) + list(range(index + 1, len(levels)))
    for other in order:
        level = levels[other]
        if ft._storey_kind(level.get("key") or "") != "basement" or not isinstance(level.get("plan"), int):
            continue
        plan = plans[level["plan"]] if level["plan"] < len(plans) else {}
        found = float((plan.get("measure") or {}).get("outside_faces") or 0)
        if found > 0:
            return found
    return 0.0


# ── members ──

ADD_BAR_SHARE = 0.5  # a retaining wall's ADD BAR (outer face, extra verticals): half the storey, an assumption


def _wall(tally, values, length, thickness, height, top_storey):
    """Bars of a wall run. A section schedule may give the outer face its own bars
    (``vertical_bar_ext`` / ``horizontal_bar_ext``) and extra outer verticals (``add_bar``)."""
    layers = 2 if thickness >= DOUBLE_LAYER_MIN_M else 1
    vertical, horizontal = values.get("vertical_bar"), values.get("horizontal_bar")
    faces = [(vertical, horizontal)] * layers
    if layers == 2:
        faces = [(vertical, horizontal), (values.get("vertical_bar_ext") or vertical, values.get("horizontal_bar_ext") or horizontal)]
    for face_vertical, face_horizontal in faces:
        v, h = _spaced(face_vertical), _spaced(face_horizontal)
        if v:
            dia, spacing = v
            each = height + (tally.anchor(dia, "전단벽") if top_storey else tally.lap(dia, "전단벽"))
            tally.add("wall", face_vertical, dia, qc._spacing_bar_count(length, spacing) * each)
        elif _bars(face_vertical):
            # a short or boundary wall listed by bar count ("12 - D13"): that many bars per piece,
            # one piece for every wall-pier length of run
            pieces = max(1, round(length / COUNTED_WALL_PIECE_M))
            for count, dia in _bars(face_vertical):
                each = height + (tally.anchor(dia, "전단벽") if top_storey else tally.lap(dia, "전단벽"))
                tally.add("wall", face_vertical, dia, count * pieces * each / layers)
        if h:
            dia, spacing = h
            laps = max(0, math.ceil(length / qc.STOCK_BAR_LENGTH_M) - 1)
            each = length + laps * tally.lap(dia, "전단벽")
            tally.add("wall", face_horizontal, dia, qc._spacing_bar_count(height, spacing) * each)
    add = _spaced(values.get("add_bar"))
    if add:
        dia, spacing = add
        each = ADD_BAR_SHARE * height + tally.anchor(dia, "전단벽")
        tally.add("wall", values.get("add_bar"), dia, qc._spacing_bar_count(length, spacing) * each)
        tally.note(f"지하외벽 보강근(ADD BAR)은 벽 높이의 {ADD_BAR_SHARE:.0%} 길이에 정착길이를 더해 봤어요")
    return layers


def hoop_end_zone(b, h, height):
    """The length at each end of a column where the end hoop spacing holds: the larger of a sixth of
    the height, the column's larger side and 450mm (KDS 14 20 80), never more than half the height."""
    return min(max(height / 6, max(b, h), 0.45), height / 2)


def _column(tally, values, b, h, count, height):
    for bars_count, dia in _bars(values.get("main_bar")):
        tally.add("column", values.get("main_bar"), dia, count * bars_count * (height + tally.lap(dia, "기둥")))
    perimeter = max(2 * (b + h) - 8 * COVER_M, 0.4) + HOOK_M
    end_text, mid_text = values.get("hoop_end"), values.get("hoop_mid")
    end, mid = _spaced(end_text), _spaced(mid_text)
    if end and mid and end != mid:
        # the end zones top and bottom at the end spacing, the middle at the middle spacing
        zone = hoop_end_zone(b, h, height)
        middle = max(height - 2 * zone, 0.0)
        tally.add("column", end_text, end[0], count * 2 * qc._spacing_bar_count(zone, end[1]) * perimeter)
        if middle > 0:
            inner = max(math.ceil(middle / mid[1] - 1e-9) - 1, 0)  # the zone ends hold the end zones' last hoops
            tally.add("column", mid_text, mid[0], count * inner * perimeter)
        tally.note("기둥 띠철근은 위·아래 끝(높이의 1/6·기둥 큰 변·450mm 중 큰 값)은 단부 간격, 가운데는 중앙 간격으로 셌어요")
        return
    hoop_text = mid_text or end_text or values.get("hoop")
    hoop = _spaced(hoop_text)
    if hoop:
        dia, spacing = hoop
        tally.add("column", hoop_text, dia, count * qc._spacing_bar_count(height, spacing) * perimeter)


def _beam(tally, rows, length, b, h):
    ends = [r for r in rows if re.search(r"단부|양단|END", str(r.get("position") or ""), re.I)]
    middle = [r for r in rows if re.search(r"중앙|CENTER|MID", str(r.get("position") or ""), re.I)]
    zones = [(ends[0], 0.5), (middle[0], 0.5)] if ends and middle else [(rows[0], 1.0)]
    for row, share in zones:
        values = row.get("values") or row
        for key, top in (("top_bar", True), ("bottom_bar", False)):
            for count, dia in _bars(values.get(key)):
                anchors = 2 * tally.anchor(dia, "보", top=top) * share
                laps = max(0, math.ceil(length / qc.STOCK_BAR_LENGTH_M) - 1) * tally.lap(dia, "보", top=top) * share
                tally.add("beam", values.get(key), dia, count * (length * share + anchors + laps))
        stirrup = _spaced(values.get("stirrup"))
        if stirrup:
            dia, spacing = stirrup
            perimeter = max(2 * (b + h) - 8 * COVER_M, 0.4) + HOOK_M
            tally.add("beam", values.get("stirrup"), dia, qc._spacing_bar_count(length * share, spacing) * perimeter)


def _openings(tally, measure, height, horizontal, thickness):
    """Reinforcement round the outer wall openings the plan measured (windows, balcony sashes)."""
    total = float((measure or {}).get("window_gaps") or 0)
    if total <= 0:
        return 0
    count = int((measure or {}).get("window_gap_count") or max(1, round(total / OPENING_WIDTH_M)))
    dia = int(OPENING_BAR[1:])
    vertical = count * 2 * OPENING_BARS * (height + tally.lap(dia, "전단벽"))
    flat = 2 * OPENING_BARS * (total + count * 2 * OPENING_EXTEND_M)
    tally.add("opening", OPENING_BAR, dia, vertical + flat)
    h = _spaced(horizontal)
    if h:
        u_bar = 2 * U_BAR_LEG_M + thickness
        tally.add("opening", horizontal, h[0], count * 2 * qc._spacing_bar_count(height, h[1]) * u_bar)
    return count


# standard wall details, per straight wall piece (between corners, crossings and openings):
# U- or C-bars closing both ends at the horizontal bar spacing (back = wall thickness, legs = one
# anchorage each), and vertical bars at the ends; per opening (a gap between two pieces on one
# line, or a window in an outer wall): 2 bars on each side and 2 above and below, at both wall
# faces, running a lap length past it.
END_VERTICAL_BARS = 6
OPENING_HEIGHT_M = 2.1
OPENING_LAP_M = 0.5
OPENING_LAYERS = 2
OPENING_MIN_M, OPENING_MAX_M = 0.5, 5.0


def _on_column(x, y, cols, reach=0.15):
    return any(min(p[0] for p in c) - reach <= x <= max(p[0] for p in c) + reach
               and min(p[1] for p in c) - reach <= y <= max(p[1] for p in c) + reach for c in cols or () if len(c) >= 3)


def wall_pieces(walls, cols=(), gaps=(), ends=None):
    """(pieces [(length m, thickness m)], openings [width m]) of a plan's wall face lines: faces
    paired into straight pieces; a gap of 0.5–5 m between two pieces on one line is an opening,
    unless a column stands in it or it is one of the measured openings of the outer walls
    (``gaps``). ``ends`` collects the free ends of each piece (0–2): not those at a column."""
    from . import quantity_geometry as geometry
    segments = [(w[0] * 1000, w[1] * 1000, w[2] * 1000, w[3] * 1000) for w in walls or []]
    if not segments:
        return [], []
    found = [p for p in geometry.pieces(segments, "walls") if 100 <= p["width"] <= 600 and p["t2"] - p["t1"] >= 150]
    lines = defaultdict(list)
    for p in found:
        lines[(round(p["angle"]) % 180, round(p["offset"] / 60), round(p["width"] / 40))].append(p)
    openings = []

    def point(p, t):  # m, on the middle line of the piece
        c, s = math.cos(math.radians(p["angle"])), math.sin(math.radians(p["angle"]))
        return (t * c - p["offset"] * s) / 1000.0, (t * s + p["offset"] * c) / 1000.0
    for row in lines.values():
        row.sort(key=lambda p: p["t1"])
        for a, b in zip(row, row[1:]):
            gap = (b["t1"] - a["t2"]) / 1000.0
            if OPENING_MIN_M <= gap <= OPENING_MAX_M:
                x, y = point(a, (a["t2"] + b["t1"]) / 2)
                if _on_column(x, y, cols, 0.0) or any(
                        math.hypot((g[0] + g[2]) / 2 - x, (g[1] + g[3]) / 2 - y) <= 0.4 for g in gaps or ()):
                    continue
                openings.append(gap)
    if ends is not None:
        ends.extend(sum(1 for t in (p["t1"], p["t2"]) if not _on_column(*point(p, t), cols)) for p in found)
    return [((p["t2"] - p["t1"]) / 1000.0, p["width"] / 1000.0) for p in found], openings


def _wall_details(tally, walls, height, vertical, horizontal, measure=None, cols=(), gaps=()):
    """Standard end and opening bars of one storey's walls; returns (pieces, openings) counted. A
    wall running into a column has no end there: its bars are anchored in the column."""
    ends = []
    pieces, openings = wall_pieces(walls, cols, gaps if measure else (), ends)
    windows = int((measure or {}).get("window_gap_count") or 0)
    if windows:
        width = float((measure or {}).get("window_gaps") or 0) / windows
        openings = openings + [width] * windows
    h, v = _spaced(horizontal), _spaced(vertical)
    if h:
        legs = 2 * tally.anchor(h[0], "전단벽", hook=False)
        rows = qc._spacing_bar_count(height, h[1])
        tally.add("opening", horizontal, h[0], sum(rows * (t + legs) * free for (_length, t), free in zip(pieces, ends)))
    if v:
        tally.add("opening", vertical, v[0], sum(ends) / 2 * END_VERTICAL_BARS * (height + tally.lap(v[0], "전단벽")))
    if openings:
        dia = int(OPENING_BAR[1:])
        bars = OPENING_BARS * 2 * OPENING_LAYERS  # two sides (or above and below) at both faces
        tally.add("opening", OPENING_BAR, dia, sum(bars * (OPENING_HEIGHT_M + 2 * OPENING_LAP_M) + bars * (w + 2 * OPENING_LAP_M)
                                                   for w in openings))
    return len(pieces), len(openings)


def _project_wall_rows(links):
    """Every wall schedule row weighted by the wall length drawn with its mark (on any plan)."""
    weighted = []
    for item in (links or {}).get("marks") or []:
        if item.get("category") != "walls":
            continue
        length = sum(float((p.get("measured") or {}).get("length_mm") or 0) for p in item.get("typical_plans") or []) / 1000.0
        rows = _rows_of(links, "walls", item.get("mark"))
        if rows and length > 0:
            weighted.append((rows, length))
    return weighted


def _noted_wall_rows(links):
    """Rows of the wall mark the drawing's notes give to walls drawn without a mark."""
    for item in (links or {}).get("marks") or []:
        if item.get("category") == "walls" and item.get("unlabelled_default_plans"):
            rows = _rows_of(links, "walls", item.get("mark"))
            if rows:
                return item.get("mark"), rows
    return None, []


def _project_wall_spec(weighted, level_key):
    """(vertical, horizontal, thickness) most used for walls on the storey, by length."""
    used = Counter()
    for rows, length in weighted:
        values = (_row_for_level(rows, level_key) or {}).get("values") or {}
        if values.get("vertical_bar") and values.get("horizontal_bar"):
            thickness = (sch.parse_mm(values.get("thickness")) or 200) / 1000.0
            used[(values["vertical_bar"], values["horizontal_bar"], thickness)] += length
    return used.most_common(1)[0][0] if used else None


def _most_used(counter, fallback):
    return counter.most_common(1)[0][0] if counter else fallback


EXTRAS = {"opening": "개구부·벽 끝 보강근 (표준 상세)", "chair": "기초 고임철근(우마)", "stair": "계단 철근 (면적당)"}


def _assumed_items(assumed, overrides):
    from .quantity_assumed import REBAR_KEYS
    assumed.keep_unused(overrides, REBAR_KEYS)
    return assumed.items()


def build_rebar(model, links=None, takeoff=None, general_spec=None, edits=None, extras=None, overrides=None, learned=None):
    """Rebar rows per building and storey, in step with ``takeoff`` (quantity_floor_takeoff).
    ``extras``: {"opening", "chair", "stair": bool} — items the drawings do not show, added from
    standard details unless switched off. ``overrides``: values a person set in place of an
    assumption (quantity_assumed.EDITABLE); ``learned``: other jobs' values."""
    extras = {key: (extras or {}).get(key, True) is not False for key in EXTRAS}
    overrides = clean_overrides(overrides)
    wall_bar, wall_from = pick("plain_wall_bars", overrides, learned, DEFAULTS["wall"]["vertical_bar"])
    slab_bar, slab_from = pick("slab_bars", overrides, learned, DEFAULTS["slab"][0])
    stair_kg, stair_from = pick("stair_bars", overrides, learned, STAIR_KG_PER_M2)
    if links and not (general_spec or {}).get("rebar_grade_table"):
        # the grade by bar size the structural drawings write (read with the schedules); the transfer
        # storey's beams and columns may have their own ("전이층 보, 기둥 주근의 D16이상")
        if links.get("rebar_grade_table"):
            general_spec = dict(general_spec or {}, rebar_grade_table=links["rebar_grade_table"])
        if links.get("rebar_grade_transfer"):
            general_spec = dict(general_spec or {}, _transfer_grade_table=links["rebar_grade_transfer"])
    grade, grade_from = pick("grade", overrides, learned, None)
    if grade:  # the grade of every bar written without one
        general_spec = dict(general_spec or {}, _default_grade=grade, _default_grade_from=grade_from)
    assumed = Assumed()
    from . import quantity_edits
    from . import quantity_floor_takeoff as ft
    fixes_by_plan = quantity_edits.by_plan(edits)
    takeoff = takeoff or ft.build_takeoff(model, links, edits=edits, overrides=overrides, learned=learned)
    beam_depth = float((takeoff.get("assumptions") or {}).get("beam_depth_default") or ft.BEAM_DEPTH_DEFAULT)
    rows_by = {(b.get("name"), r.get("key")): r for b in takeoff.get("buildings") or [] for r in b.get("rows") or []}
    from .quantity_member_links import own_links
    project_links, read_for = links, None
    out_buildings, overall = [], defaultdict(float)
    for building in (model or {}).get("buildings") or []:
        links = own_links(project_links, building) if project_links else project_links
        if read_for is None or links is not read_for[0]:
            project_walls, typical_column, (noted_mark, noted_rows) = (_project_wall_rows(links), _typical_column(links),
                                                                       _noted_wall_rows(links))
            read_for = (links,)
        name, plans, levels = building.get("name"), building.get("plans") or [], building.get("levels") or []
        rows = []
        ft_row = rows_by.get((name, "FT"))
        if ft_row and ft_row.get("foundation"):
            rows.append(_foundation_rebar(ft_row, links, name, general_spec, overall, extras["chair"], assumed, overrides, learned))
        for index, level in enumerate(levels):
            key = level.get("key") or ""
            row = rows_by.get((name, key))
            if not row:
                continue
            above = levels[index + 1] if index + 1 < len(levels) else None
            vplan = plans[level["plan"]] if isinstance(level.get("plan"), int) and level["plan"] < len(plans) else {}
            hplan = plans[above["plan"]] if above and isinstance(above.get("plan"), int) and above["plan"] < len(plans) else None
            tally = _Tally(general_spec)
            guesses = []  # (key, label, value, kg, how to change, edit box value, set by a person) assumed on this storey
            unbarred = {"walls": Counter(), "columns": Counter(), "beams": Counter()}  # marks whose schedule row gave no bars
            concrete = row.get("concrete") or {}
            slab_area = float((row.get("measures") or {}).get("slab_area") or 0)
            t = (float(concrete.get("slab") or 0) / slab_area) if slab_area else (0.0 if key == "PHR" and above is None else ft.SLAB_THICKNESS)
            height = max(float(row.get("height") or 0) - t, 0.0)
            top_storey = above is None or ft._storey_kind(above.get("key") or "") == "roof" and index + 2 >= len(levels)
            draw = {}

            # walls: marked runs by their rows, the rest by the storey's most used row
            used = Counter()
            marked_area = 0.0
            for mark, length, thickness in (_wall_runs(links, name, level.get("sheet"), key) if links else []):
                values = (_row_for_level(_rows_of(links, "walls", mark), key) or {}).get("values") or {}
                if not values.get("vertical_bar") and not values.get("horizontal_bar"):
                    unbarred["walls"][mark] += length
                    continue
                _wall(tally, values, length, thickness, height, top_storey)
                used[(values.get("vertical_bar"), values.get("horizontal_bar"), thickness)] += length
                marked_area += length * thickness
            wall_area = max(float(concrete.get("wall") or 0) / height if height else 0.0, 0.0)
            outer = _outer_wall_marks(links, name, level.get("sheet"), key) if links and ft._storey_kind(key) == "basement" else {}
            outer_length = float((vplan.get("measure") or {}).get("outside_faces") or 0)
            borrowed = bool(outer) and outer_length <= 0
            if borrowed:
                outer_length = _basement_outer_faces(levels, plans, index)
            if outer and outer_length > 0:
                labels = sum(outer.values())
                picked = []
                for mark, count in outer.items():
                    values = (_row_for_level(_rows_of(links, "walls", mark), key) or {}).get("values") or {}
                    thickness = (sch.parse_mm(values.get("thickness")) or 400) / 1000.0
                    picked.append((values, thickness, outer_length * count / labels))
                # outer faces borrowed from another storey: never more outer wall than this storey's walls leave
                wanted_area = sum(length * thickness for _values, thickness, length in picked)
                scale = 1.0
                if borrowed:
                    scale = min(1.0, max(wall_area - marked_area, 0.0) / wanted_area) if wanted_area else 0.0
                for values, thickness, length in picked:
                    _wall(tally, values, length * scale, thickness, height, top_storey)
                    used[(values.get("vertical_bar"), values.get("horizontal_bar"), thickness)] += length * scale
                    marked_area += length * scale * thickness
                tally.note(f"지하외벽({', '.join(sorted(outer))}) 부호가 벽선에서 떨어져 있어 바깥 벽 {outer_length * scale:.0f}m를 "
                           "표기 수만큼 나눠 그 배근으로 봤어요")
            parapet = (row.get("measures") or {}).get("roof_parapet") or {}
            if parapet.get("m") and height:
                # the roof parapet the takeoff added: its own run and height, not the storey's
                wall_area = max(wall_area - float(parapet["m"]) * float(parapet["h"]) * float(parapet["t"]) / height, 0.0)
            rest_area = max(wall_area - marked_area, 0.0)
            noted = (_row_for_level(noted_rows, key) or {}).get("values") or {}
            noted_spec = ((noted.get("vertical_bar"), noted.get("horizontal_bar"), (sch.parse_mm(noted.get("thickness")) or 200) / 1000.0)
                          if noted.get("vertical_bar") and noted.get("horizontal_bar") else None)
            # walls drawn without a mark are the plain wall type: the drawing's noted default, else
            # D10@300 each way (the marked rows belong to the special walls that carry the mark)
            project = noted_spec
            fallback = project or (wall_bar, wall_bar, 0.2)
            vertical, horizontal, thickness = fallback
            if parapet.get("m"):
                _wall(tally, {"vertical_bar": vertical, "horizontal_bar": horizontal}, float(parapet["m"]), float(parapet["t"]),
                      float(parapet["h"]), True)
                tally.note(f"옥상 난간벽 {float(parapet['m']):.0f}m(높이 {float(parapet['h']):.1f}m)는 미표기 벽 배근({vertical}·{horizontal})으로 봤어요")
            # marks labelled on the storey's plans whose lines were not measured (labels on a unit
            # plan, beside the wall): each label stands for about one wall piece, with its schedule
            # row's bars; the rest stays the plain wall type
            mix = _wall_mix(links, name, level.get("sheet"), key) if links and rest_area > 0.05 else []
            if mix:
                labels = sum(count for count, _values, _t in mix)
                share_area = rest_area
                covered = 0.0
                for count, values, mix_thickness in mix:
                    length = min(count * WALL_PIECE_PER_LABEL_M, max(share_area - covered, 0.0) / mix_thickness)
                    if length <= 0:
                        break
                    _wall(tally, values, length, mix_thickness, height, top_storey)
                    used[(values.get("vertical_bar"), values.get("horizontal_bar"), mix_thickness)] += length
                    covered += length * mix_thickness
                rest_area = max(rest_area - covered, 0.0)
                tally.note(f"벽 부호 {labels}곳(일람표 {len(mix)}종)은 벽선 길이를 따로 못 재서 한 곳을 약 "
                           f"{WALL_PIECE_PER_LABEL_M:.0f}m로 보고 그 층 일람표 배근으로 셌어요 ({covered:.1f}㎡)")
            if rest_area > 0.05:
                rest_length = rest_area / max(thickness, 0.1)
                before = tally.total()
                _wall(tally, {"vertical_bar": vertical, "horizontal_bar": horizontal}, rest_length, thickness, height, top_storey)
                if not noted_spec:
                    guesses.append(("plain_wall_bars", "부호 없는 벽 배근", said(f"{wall_bar} 양방향", wall_from), tally.total() - before,
                                 "도면 주기에 미표기 벽 배근이 있으면 그 값을 써요", wall_bar, wall_from == "person"))
                source = (f"도면 주기의 미표기 벽 {noted_mark} 배근" if noted_spec
                          else "입력한 미표기 벽 배근" if wall_from == "person"
                          else "다른 현장에서 정한 미표기 벽 배근" if wall_from == "learned" else "미표기 벽 기본 배근")
                tally.note(f"부호 없는 벽 {rest_length:.0f}m는 {source}({vertical}·{horizontal})으로 봤어요")
            pieces = opened = 0
            if extras["opening"] and not level.get("open_roof"):  # parapets have no openings and no such ends
                pieces, opened = _wall_details(tally, vplan.get("walls"), height, vertical, horizontal,
                                               vplan.get("measure") if ft._storey_kind(key) != "basement" else None,
                                               vplan.get("cols"), vplan.get("gaps"))
                if not pieces:
                    opened = _openings(tally, vplan.get("measure"), height, horizontal, thickness) if ft._storey_kind(key) != "basement" else 0
            if pieces or opened:
                guesses.append(("opening_bars", "개구부·벽 끝 보강근", "표준 상세 (양면 2-D16, U·C형 바)", tally.kg["opening"],
                             "추가 항목에서 끌 수 있어요", None, False))
                tally.note(f"벽 {pieces}토막 끝에 U·C형 바와 수직보강근 {END_VERTICAL_BARS}가닥, 개구부 {opened}곳에 보강근(양면 2-D16 둘레)을 넣었어요")
            # the 3D draws the bars of the walls that run longest on the storey
            rest_run = rest_area / max(thickness, 0.1) if rest_area > 0.05 else 0.0
            shown = _most_used(used, None) if used and sum(used.values()) >= rest_run else (vertical, horizontal, thickness)
            draw["wall"] = {"vertical": shown[0], "horizontal": shown[1], "layers": 2 if shown[2] >= DOUBLE_LAYER_MIN_M else 1}

            # columns on this storey's plan
            if not links:
                members = None
            elif row.get("columns_from"):
                members = ft.column_members(links, row["columns_from"])
            else:
                members = ft._link_members(links, name, level.get("sheet"), key)
            column_used, barred = Counter(), []
            for column in (members or {}).get("columns") or []:
                values = (_row_for_level(_rows_of(links, "columns", column["mark"]), key) or {}).get("values") or {}
                if values.get("main_bar"):
                    tally.transfer = bool(TRANSFER_MARK.match(column["mark"] or ""))
                    _column(tally, values, column["b"], column["h"], column["count"], height)
                    tally.transfer = False
                    picked = (values.get("main_bar"), values.get("hoop_end"), values.get("hoop_mid") or values.get("hoop"),
                              bool(TRANSFER_MARK.match(column["mark"] or "")))
                    column_used[picked] += column["count"]
                    barred.append((column["count"], column, values))
                else:
                    unbarred["columns"][column["mark"]] += column["count"]
            drawn = sum(float(g.get("area") or 0) for g in row.get("gaps") or [] if g.get("kind") == "columns_unlabelled")
            if drawn > 0 and not column_used:
                # columns drawn without a mark (the takeoff counted their section): the bars of the
                # column the project's plans label most often, over the same section
                mark, values, cb, ch = typical_column
                _column(tally, values, cb, ch, drawn / max(cb * ch, 0.01), height)
                column_used[(values.get("main_bar"), values.get("hoop_end"), values.get("hoop_mid") or values.get("hoop"), False)] += 1
                tally.note(f"부호 없이 그려진 기둥 단면 {drawn:.1f}㎡는 " +
                           (f"이 현장에 가장 많은 기둥 {mark}의 배근으로 봤어요" if mark else "기본 배근(8-D19, D10@200)으로 봤어요"))
            more = sum(float(g.get("area") or 0) for g in row.get("gaps") or [] if g.get("kind") == "columns_partly_unlabelled")
            if more > 0 and barred:
                # the drawn columns that carry no mark beside those that do: the storey's most used column
                _count, column, values = max(barred, key=lambda item: item[0])
                tally.transfer = bool(TRANSFER_MARK.match(column["mark"] or ""))
                _column(tally, values, column["b"], column["h"], more / max(column["b"] * column["h"], 0.01), height)
                tally.transfer = False
                tally.note(f"부호 없이 그려진 기둥 단면 {more:.1f}㎡는 이 층에 가장 많은 기둥 {column['mark']}의 배근으로 봤어요")
            if column_used:
                main, end, mid, transfer = _most_used(column_used, None)
                draw["column"] = {"main": main, "hoop_end": end, "hoop_mid": mid, "transfer": transfer}

            # beams and the slab on top of the storey (plan above): the beams the takeoff row read,
            # with its podium share or owner (a tower's basement reads the podium plan's beams)
            source = row.get("beams_from")
            if above is not None and (hplan is not None or source):
                if not links:
                    above_members = None
                elif source:
                    above_members = ft.beam_members(links, source)
                else:
                    above_members = ft._link_members(links, name, above.get("sheet"), above.get("key"))
                beam_used = Counter()
                for beam in (above_members or {}).get("beams") or []:
                    rows_ = _rows_of(links, "beams", beam["mark"], beam.get("rows")) if beam.get("mark") else []
                    depth = beam["h"] or beam_depth
                    if rows_:
                        tally.transfer = bool(TRANSFER_MARK.match(beam.get("mark") or ""))
                        _beam(tally, rows_, beam["length"], beam["b"], depth)
                        tally.transfer = False
                        first = rows_[0].get("values") or rows_[0]
                        beam_used[(first.get("stirrup"), first.get("top_bar"), first.get("bottom_bar"),
                                   bool(TRANSFER_MARK.match(beam.get("mark") or "")))] += beam["length"]
                    else:
                        if beam.get("mark"):
                            unbarred["beams"][beam["mark"]] += beam["length"]
                        before = tally.total()
                        _beam(tally, [{"values": DEFAULTS["beam"]}], beam["length"], beam["b"], depth)
                        guesses.append(("beam_bars", "부호 없는 보 배근", "3-D19 상·하부, D10@200 늑근", tally.total() - before,
                                     "보 부호와 일람표가 연결되면 그 배근을 써요", None, False))
                        tally.note("부호 없는 보는 기본 배근(3-D19 상·하부, D10@200 늑근)으로 봤어요")
                if beam_used:
                    stirrup, top_bar, bottom_bar, transfer = _most_used(beam_used, None)
                    draw["beam"] = {"stirrup": stirrup or DEFAULTS["beam"]["stirrup"], "top": top_bar, "bottom": bottom_bar,
                                    "transfer": transfer}
                if slab_area > 0:
                    mix = _slab_mix(links, name, above)
                    layers = list(mix[0][1]) if mix else []
                    guessed_slab = not layers
                    if guessed_slab:
                        layers = [slab_bar] * 4  # top and bottom, both ways
                        mix = [(1.0, layers)]
                        tally.note(f"슬래브 배근 일람표를 못 찾아 {slab_bar} 상·하부 양방향으로 봤어요")
                    elif len(mix) > 1:
                        tally.note("슬래브 배근은 일람표의 슬래브 부호별 배근을 평면 표기 수 비율로 나눠 봤어요 ("
                                   + ", ".join(f"{mark} {share:.0%}" for share, _texts, mark in mix[:4]) + ")")
                    before = tally.total()
                    for share, texts, *_mark in mix:
                        for text in texts:
                            bar = _spaced(text)
                            if bar:
                                tally.add("slab", text, bar[0], slab_area * share / bar[1] * 1.0)
                    if guessed_slab:
                        guesses.append(("slab_bars", "슬래브 배근", said(f"{slab_bar} 상·하부 양방향", slab_from), tally.total() - before,
                                     "슬래브 일람표가 연결되면 그 배근을 써요", slab_bar, slab_from == "person"))
                    draw["slab"] = {"bars": layers}

            stair_area = float(concrete.get("stair") or 0) / ft.STAIR_CONCRETE_PER_M2 if concrete.get("stair") else 0.0
            if stair_area and extras["stair"]:
                tally.kg["stair"] += stair_area * stair_kg
                tally.bars["D13|" + grade_of("D13", 13, general_spec)[0]] += stair_area * stair_kg
                tally.note(f"계단 철근은 계단 평면 1㎡당 {stair_kg:g}kg(D13, 기준층 층고 기준)으로 봤어요")
                guesses.append(("stair_bars", "계단 철근", said(f"{stair_kg:g}kg/㎡ (D13)", stair_from), stair_area * stair_kg,
                             "추가 항목에서 끌 수 있어요", stair_kg, stair_from == "person"))

            # people's fixes: added members take the storey's usual bars, taken-out ones give them back
            fixes = [e for e in fixes_by_plan.get(vplan.get("id"), []) if e["kind"] != "beam"]
            if hplan is not None and above is not None:
                fixes += [e for e in fixes_by_plan.get(hplan.get("id"), []) if e["kind"] == "beam"]
            for fix in fixes:
                sign = -1.0 if fix["op"] == "remove" else 1.0
                part = _Tally(general_spec)
                if fix["kind"] == "opening":
                    # the wall bars across the opening come out, the bars round it go in
                    width, high = quantity_edits.length(fix), min(fix["h"], height)
                    _wall(part, {"vertical_bar": vertical, "horizontal_bar": horizontal}, width, fix["t"], high, False)
                    sign = -1.0
                    if extras["opening"]:
                        round_it = _Tally(general_spec)
                        _openings(round_it, {"window_gaps": width, "window_gap_count": 1}, high, horizontal, fix["t"])
                        for kind in KINDS:
                            tally.kg[kind] += round_it.kg[kind]
                        for bar, kg in round_it.bars.items():
                            tally.bars[bar] += kg
                elif fix["kind"] == "wall":
                    _wall(part, {"vertical_bar": vertical, "horizontal_bar": horizontal}, quantity_edits.length(fix), fix["t"], height, top_storey)
                elif fix["kind"] == "beam":
                    _beam(part, [{"values": DEFAULTS["beam"]}], quantity_edits.length(fix), fix["w"], fix["d"])
                else:
                    _column(part, {"main_bar": (draw.get("column") or {}).get("main") or DEFAULTS["column"]["main_bar"],
                                   "hoop_mid": DEFAULTS["column"]["hoop_mid"]}, fix["w"], fix["h"], 1, height)
                for kind in KINDS:
                    tally.kg[kind] += sign * part.kg[kind]
                for bar, kg in part.bars.items():
                    tally.bars[bar] += sign * kg
            if fixes:
                tally.note(f"사람이 고친 부재 {len(fixes)}개를 같은 층의 배근으로 더하거나 뺐어요")

            if tally.guessed_grade:
                tally.note("강종 표기가 없는 철근은 SD400으로 봤어요 (구조일반사항 확인 필요)")
            if tally.estimated_laps:
                tally.note("이음·정착길이는 KDS 공식 추정값이에요 (일반사항 표를 읽으면 그 값을 써요)")
            if row.get("approximate"):
                tally.note("콘크리트가 근사인 층이라 철근도 근사예요")
            tally.assumed_common(guesses)
            for item_key, label, value, amount, change, raw, person in guesses:
                assumed.add(item_key, label, value, name, row.get("label") or key, amount, REBAR, change,
                            counted=not row.get("approximate"), raw=raw, person=person)
            kg = {k: round(max(v, 0.0), 1) for k, v in tally.kg.items()}
            kg["total"] = round(sum(kg[k] for k in KINDS), 1)
            bars = {b: round(max(v, 0.0), 1) for b, v in sorted(tally.bars.items(), key=_bar_order) if v > 0.05}
            if not row.get("approximate"):
                for b, v in bars.items():
                    overall[b] += v
            gaps = {category: {mark: round(v, 1) for mark, v in marks.items()} for category, marks in unbarred.items() if marks}
            rows.append({"key": key, "label": row.get("label"), "kg": kg, "by_bar": bars, "notes": tally.notes,
                         "approximate": bool(row.get("approximate")), "draw": _draw_spec(draw, general_spec),
                         **({"gaps": gaps} if gaps else {})})
        totals = dict.fromkeys(KINDS + ("total",), 0.0)
        by_bar = defaultdict(float)
        for r in rows:
            if r["approximate"]:
                continue
            for k in totals:
                totals[k] += r["kg"][k]
            for b, v in r["by_bar"].items():
                by_bar[b] += v
        out_buildings.append({"name": name, "rows": rows, "totals": {k: round(v, 1) for k, v in totals.items()},
                              "by_bar": {b: round(v, 1) for b, v in sorted(by_bar.items(), key=_bar_order)}})
    net = sum(overall.values())
    return {
        "version": REBAR_VERSION, "rule": "N층 = N층 벽·기둥 + N+1층 바닥 슬래브·보",
        "buildings": out_buildings,
        "by_bar": {b: round(v, 1) for b, v in sorted(overall.items(), key=_bar_order)},
        "net_kg": round(net, 1), "loss_factor": qc.REBAR_WASTE_FACTOR, "with_loss_kg": round(net * qc.REBAR_WASTE_FACTOR, 1),
        "grade_colors": GRADE_COLORS,
        "extras": {key: {"label": label, "on": extras[key]} for key, label in EXTRAS.items()},
        "not_included": [label for key, label in EXTRAS.items() if not extras[key]],
        "assumed": _assumed_items(assumed, overrides),
    }


def _all_spaced(text):
    """Every spaced bar in one cell: "HD19@300 + HD22@600" → [(19, 0.3), (22, 0.6)]."""
    return [(int(d), int(sp.replace(",", "")) / 1000.0) for d, sp in re.findall(r"[A-Z]{0,3}D(\d{2})@(\d[\d,]*)", _key(text))
            if int(sp.replace(",", "")) >= 50]


def _counted(text):
    """Bars given by number: "5-HD13" → [(5, 13)]."""
    return sch.parse_bars(text or "")


def _ways(key, text, keys):
    """How many times one cell's bars cover the area: once for a direction column (_x/_y) or for a
    numbered rebar column when its pair is there (RE-BAR 1 / 2), else both ways; twice more when
    the cell says top and bottom."""
    if key.endswith(("_x", "_y")) or (key in ("rebar_1", "rebar_2") and {"rebar_1", "rebar_2"} <= set(keys)):
        ways = 1
    else:
        ways = 2
    if not key.startswith(("top_bar", "bottom_bar")) and re.search(r"T/?B|상하부|상·하부|TOP.*BOT", _key(text)):
        ways *= 2
    return ways


def _mat_bars(tally, area, bars, extra_on=True):
    """Lay a mat's schedule bars over ``area``; returns (the texts used — empty when none read —,
    kg of the reinforcing bars laid over the whole mat)."""
    side = math.sqrt(max(area, 0.0))
    laps = max(0, math.ceil(side / qc.STOCK_BAR_LENGTH_M) - 1)
    used, extra = [], 0.0
    for key, text in bars.items():
        if key.startswith("extra_bar") and not extra_on:
            continue  # a person said the reinforcing bars are not over the whole mat
        for diameter, spacing in _all_spaced(text):
            run = area / spacing * (1 + laps * tally.lap(diameter, "기초") / max(side, 1.0))
            before = tally.total()
            tally.add("foundation", text, diameter, _ways(key, text, bars) * run)
            if key.startswith("extra_bar"):
                extra += tally.total() - before
            used.append(text)
    return used, extra


def _wall_footing_bars(tally, strip, used=None):
    """A wall footing's bars: spaced bars across its width (bottom, top) at their spacing along the run,
    distribution bars along the run (spaced across the width, or by number), laps every stock length."""
    run, width, depth = strip["length"], strip["width"], strip["depth"]
    if run <= 0 or not width:
        return
    across, along, counted = [], [], []
    for key, text in (strip.get("bars") or {}).items():
        lengthwise = key.startswith("dist_bar") or key in ("rebar_2", "rebar_y")
        for bar in _all_spaced(text):
            (along if lengthwise else across).append((text, bar))
        for number, diameter in _counted(text):
            counted.append((text, number, diameter))
    guessed = []
    if not across:
        across = [(FOOTING_BARS, _spaced(FOOTING_BARS))]
        guessed.append("하부 " + FOOTING_BARS)
        tally.note(f"줄기초 {strip['mark']} 하부근을 못 읽어 {FOOTING_BARS}로 봤어요")
    if not along and not counted:
        along = [(WALL_FOOTING_DIST, _spaced(WALL_FOOTING_DIST))]
        guessed.append("배력 " + WALL_FOOTING_DIST)
        tally.note(f"줄기초 {strip['mark']} 길이방향 배력근을 못 읽어 {WALL_FOOTING_DIST}로 봤어요")
    before = tally.total()
    bar_length = max(width - 2 * COVER_M, 0.1) + HOOK_M
    for text, (diameter, spacing) in across:
        tally.add("foundation", text, diameter, (run / spacing + 1) * bar_length)
    laps = max(0, math.ceil(run / qc.STOCK_BAR_LENGTH_M) - 1)
    for text, (diameter, spacing) in along:
        bars = qc._spacing_bar_count(max(width - 2 * COVER_M, 0.1), spacing)
        tally.add("foundation", text, diameter, bars * (run + laps * tally.lap(diameter, "기초")))
    for text, number, diameter in counted:
        tally.add("foundation", text, diameter, number * (run + laps * tally.lap(diameter, "기초")))
    if guessed and used is not None:
        used.append(("wall_footing_bars", "줄기초 배근", ", ".join(guessed), tally.total() - before,
                     "기초 일람표의 줄기초 행에 배근이 있으면 그 값을 써요", None, False))


def _frame_bars(tally, frame, links, name, used):
    """The beams and the slab of the ground floor beside the mat (quantity_floor_takeoff._floor_off_mat)."""
    from . import quantity_floor_takeoff as ft
    for beam in (ft.beam_members(links, frame["beams_from"]) or {}).get("beams") or []:
        rows = _rows_of(links, "beams", beam["mark"], beam.get("rows")) if beam.get("mark") else []
        before = tally.total()
        _beam(tally, rows or [{"values": DEFAULTS["beam"]}], beam["length"], beam["b"], beam["h"] or ft.BEAM_DEPTH_DEFAULT)
        if not rows:
            used.append(("beam_bars", "부호 없는 보 배근", "3-D19 상·하부, D10@200 늑근", tally.total() - before,
                         "보 부호와 일람표가 연결되면 그 배근을 써요", None, False))
    mix = _slab_mix(links, name, frame) or [(1.0, [DEFAULTS["slab"][0]] * 4)]
    for share, texts, *_mark in mix:
        for text in texts:
            bar = _spaced(text)
            if bar:
                tally.add("slab", text, bar[0], frame["area"] * share / bar[1])


def _foundation_rebar(row, links, name, general_spec, overall, chairs_on=True, assumed=None, overrides=None, learned=None):
    """Mat bars (the foundation schedule's rows when its mats are linked, else the foundation plan
    text, else the default; layers × ways at the spacing over the area, laps every stock length),
    wall footings and isolated footings' bars, for the foundation storey."""
    from . import quantity_floor_takeoff as ft
    info = row["foundation"]
    tally = _Tally(general_spec)
    used = []  # (key, label, value, kg, how to change, edit box value, set by a person) assumed on the foundation storey
    overrides = overrides or {}
    extra_on = overrides.get("mat_extra_bars") is not False
    mat_bar, mat_from = pick("foundation_bars", overrides, learned, FOUNDATION_BARS)
    area = info["area"]
    left = area
    for mat in info.get("mats") or []:
        part = area * mat["share"]
        texts, extra = _mat_bars(tally, part, mat.get("bars") or {}, extra_on)
        if texts:
            left -= part
            tally.note(f"매트 {mat['mark']} 배근은 기초 일람표 값({' / '.join(dict.fromkeys(texts))})을 썼어요")
            if extra:
                tally.note("일람표의 보강근도 매트 전체에 깔았어요 (보강 구역이 따로 그려져 있으면 확인해 주세요)")
                used.append(("mat_extra_bars", "매트 보강근 범위", "매트 전체", extra,
                             "보강 구역이 따로 그려져 있으면 빼고, 그 구역은 따로 더해 주세요", True, False))
            elif not extra_on and any(k.startswith("extra_bar") for k in mat.get("bars") or {}):
                tally.note("일람표의 보강근은 입력에 따라 뺐어요")
                used.append(("mat_extra_bars", "매트 보강근 범위", "뺌 (입력값)", 0.0, "", False, True))
    if left > 0.5:
        _thickness, text = ft.foundation_specs(links, name)
        bar = _spaced(text) if text else None
        guessed_mat = not bar
        if guessed_mat:
            text, bar = mat_bar + "(T/B, EW)", _spaced(mat_bar)
            tally.note(f"기초 배근 표기를 못 찾아 {mat_bar} 상·하부 양방향으로 봤어요")
        key = _key(text)
        layers = (2 if re.search(r"T[/&,]?B|TOP.*BOT|상부.*하부", key) else 1) * 2  # each way unless told otherwise
        side = math.sqrt(max(area, 0.0))
        laps = max(0, math.ceil(side / qc.STOCK_BAR_LENGTH_M) - 1)
        run = left / bar[1] * (1 + laps * tally.lap(bar[0], "기초") / max(side, 1.0))
        before = tally.total()
        tally.add("foundation", text, bar[0], layers * run)
        if guessed_mat:
            used.append(("foundation_bars", "기초 매트 배근", said(f"{mat_bar} 상·하부 양방향", mat_from), tally.total() - before,
                         "기초 일람표나 기초 평면에 배근이 있으면 그 값을 써요", mat_bar, mat_from == "person"))
    # chair bars holding the top mat: one per 1.5 m square, legs the mat depth less the covers,
    # plus half as many fixing bars (the SK manual's rule, D16)
    if chairs_on:
        height = max(info["thickness"] - 0.1, 0.2)
        chairs = math.ceil(area / (1.5 * 1.5))
        before = tally.total()
        tally.add("foundation", "D16", 16, chairs * (2 * height + 0.8) + math.ceil(chairs * 0.5) * 2 * height)
        used.append(("chair_bars", "고임철근(우마)", "D16, 1.5m 간격", tally.total() - before, "추가 항목에서 끌 수 있어요", None, False))
        tally.note(f"고임철근(우마) D16 {chairs}개를 1.5m 간격으로 넣었어요")
    for strip in info.get("wall_footings") or []:
        _wall_footing_bars(tally, strip, used)
    if info.get("frame"):
        _frame_bars(tally, info["frame"], links, name, used)
    guessed = []
    for foot in info.get("footings") or []:
        bars = foot.get("bars") or {}
        x_text = next((bars[k] for k in ("bottom_bar_x", "rebar_1", "rebar_x", "bottom_bar", "rebar") if k in bars and _all_spaced(bars[k])), None)
        y_text = next((bars[k] for k in ("bottom_bar_y", "rebar_2", "rebar_y") if k in bars and _all_spaced(bars[k])), None) or x_text
        if not x_text:
            x_text = y_text = FOOTING_BARS
            guessed.append(foot["mark"])
        before = tally.total()
        for text, across, along in ((x_text, foot["y"], foot["x"]), (y_text, foot["x"], foot["y"])):
            diameter, spacing = _all_spaced(text)[0]  # bars running along one side, spaced across the other
            tally.add("foundation", text, diameter, foot["count"] * qc._spacing_bar_count(across, spacing) * along)
        if guessed and guessed[-1] == foot["mark"]:
            used.append(("footing_bars", "독립기초 배근", f"하부 양방향 {FOOTING_BARS}", tally.total() - before,
                         "기초 일람표의 독립기초 행에 배근이 있으면 그 값을 써요", None, False))
    if guessed:
        tally.note(f"독립기초 {', '.join(guessed)}는 일람표 배근을 못 읽어 하부 양방향 {FOOTING_BARS}로 봤어요")
    if row.get("approximate"):
        tally.note("기초 두께가 가정값이라 철근도 근사예요")
    tally.assumed_common(used)
    if assumed is not None:
        for item_key, label, value, amount, change, raw, person in used:
            assumed.add(item_key, label, value, name, "기초", amount, REBAR, change, counted=not row.get("approximate"),
                        raw=raw, person=person)
    kg = {k: round(max(v, 0.0), 1) for k, v in tally.kg.items()}
    kg["total"] = round(sum(kg[k] for k in KINDS), 1)
    bars = {b: round(v, 1) for b, v in sorted(tally.bars.items(), key=_bar_order) if v > 0.05}
    if not row.get("approximate"):
        for b, v in bars.items():
            overall[b] += v
    return {"key": "FT", "label": "기초", "kg": kg, "by_bar": bars, "notes": tally.notes,
            "approximate": bool(row.get("approximate")), "draw": {}}


def _bar_order(item):
    size, _sep, grade = item[0].partition("|")
    return (int(size[1:]) if size[1:].isdigit() else 99, grade)


ALTERNATE_BARS = re.compile(r"^([A-Z]{0,3})D(\d{2})\+(?:[A-Z]{0,3}D)?(\d{2})@(\d[\d,]*)$")


def _slab_texts(values):
    """Spaced bar texts of a slab schedule row; alternating bars ("HD10+13@150") are each bar at
    twice the spacing."""
    texts = []
    for value in values.values():
        if not isinstance(value, str):
            continue
        key = re.sub(r"\s+", "", value).upper()
        alternate = ALTERNATE_BARS.match(key)
        if alternate:
            prefix, a, b, spacing = alternate.groups()
            spacing = int(spacing.replace(",", "")) * 2
            texts += [f"{prefix}D{a}@{spacing}", f"{prefix}D{b}@{spacing}"]
        elif sch.parse_spaced(value):
            texts.append(value)
    return tuple(texts)


def _slab_row(links, mark, levels):
    """The schedule values of a slab mark: of its entries the one listed for the storey ("RS1" for
    the roof, "1S1" for the ground floor), and a mark a plan writes with its prefix ("표기하지 않은
    슬래브 : RS1") finds the entry the list files under the bare one."""
    own, prefixed = [], []
    for item in (links or {}).get("marks") or []:
        if item.get("category") == "slabs":
            for spec in item.get("specs") or []:
                if item.get("mark") == mark:
                    own.append(spec)
                elif spec.get("schedule_mark") == mark:
                    prefixed.append(spec)
    pool = (links or {}).get("schedule_rows") or []
    order = list(reversed(levels))  # a deck's roof is the ground floor of its schedules ("1S1") before a roof

    def rank(spec):
        named = spec.get("levels") or []
        return min([order.index(level) for level in named if level in order] or [len(order) if not named else len(order) + 1])
    for spec in sorted(own or prefixed, key=rank):
        index = spec.get("rows")
        rows = pool[index] if isinstance(index, int) and 0 <= index < len(pool) else index
        if isinstance(rows, list) and rows:
            return (_row_for_level(rows, levels[0] if levels else "") or {}).get("values") or {}
    return {}


def _slab_mix(links, building, above):
    """[(share, bar texts, mark)] of the slab marks labelled on the plan above that have schedule
    rows, by their label count, most used first."""
    found, marks, defaults = Counter(), {}, []
    wanted = _plans_of(links, building, above.get("sheet"), above.get("key"))
    if not wanted:
        return []
    from .quantity_floor_takeoff import level_aliases
    levels = level_aliases(links, building, above.get("key") or "")
    for item in (links or {}).get("marks") or []:
        if item.get("category") != "slabs":
            continue
        count = sum(o.get("count") or 1 for o in (item.get("typical_plans") or []) + (item.get("occurrences") or [])
                    if o.get("plan") in wanted)
        if not count and any(d.get("plan") in wanted for d in item.get("unlabelled_default_plans") or []):
            defaults.append(item.get("mark"))  # "표기하지 않은 슬래브 : RS1"
        if not count:
            continue
        texts = _slab_texts(_slab_row(links, item.get("mark"), levels))
        if texts:
            found[texts] += count
            marks.setdefault(texts, item.get("mark"))
    for mark in defaults if not found else ():  # no panel carries a mark: the plan's own default
        texts = _slab_texts(_slab_row(links, mark, levels))
        if texts:
            return [(1.0, texts, mark)]
    total = sum(found.values())
    return [(count / total, texts, marks[texts]) for texts, count in found.most_common()] if total else []


def _slab_layers(links, building, above):
    """Bar texts of the slab marks drawn on the plan above (their schedule rows), most used first."""
    mix = _slab_mix(links, building, above)
    return list(mix[0][1]) if mix else []


def _draw_lap(diameter, spec, category, top=False):
    """The lap the 3D marks on a bar (m), as the takeoff counts it; None when it is left out."""
    try:
        length, source = qc.get_splice_length(f"D{diameter}", spec, top_bar=top, category=category)
    except (TypeError, ValueError):
        return None
    if source == qc.EXCLUDED_SOURCE or not length:
        return None
    return round(float(length), 3)


def _draw_spec(draw, general_spec):
    """What the 3D draws for a storey: bar spacing (m), the grade colour of walls, slab, beams, and
    the laps the takeoff counts (columns and wall verticals at every storey, beams past a stock bar)."""
    out = {"stock": qc.STOCK_BAR_LENGTH_M}
    wall = draw.get("wall") or {}
    for part in ("vertical", "horizontal"):
        bar = _spaced(wall.get(part))
        if bar:
            grade, _known = grade_of(wall.get(part), bar[0], general_spec)
            out["wall_" + part] = {"d": bar[0], "s": bar[1], "grade": grade}
            if part == "vertical":
                lap = _draw_lap(bar[0], general_spec, "전단벽")
                if lap:
                    out["wall_vertical"]["lap"] = lap
    if wall:
        out["wall_layers"] = wall.get("layers", 2)
    slab = (draw.get("slab") or {}).get("bars") or []
    bar = _spaced(slab[0]) if slab else None
    if bar:
        grade, _known = grade_of(slab[0], bar[0], general_spec)
        out["slab"] = {"d": bar[0], "s": bar[1], "grade": grade}
    def spec_for(part):
        if part.get("transfer") and (general_spec or {}).get("_transfer_grade_table"):
            return dict(general_spec, rebar_grade_table=general_spec["_transfer_grade_table"])
        return general_spec

    def counted(text, spec):
        bars = _bars(text)
        if not bars:
            return None
        count, dia = bars[0]
        return {"n": count, "d": dia, "grade": grade_of(text, dia, spec)[0]}

    beam = draw.get("beam") or {}
    stirrup = beam.get("stirrup")
    bar = _spaced(stirrup)
    if bar:
        grade, _known = grade_of(stirrup, bar[0], spec_for(beam))
        out["beam"] = {"d": bar[0], "s": bar[1], "grade": grade}
        for part in ("top", "bottom"):
            main = counted(beam.get(part), spec_for(beam))
            if main:
                lap = _draw_lap(main["d"], spec_for(beam), "보", top=part == "top")
                out["beam"][part] = dict(main, **({"lap": lap} if lap else {}))
    column = draw.get("column") or {}
    main = counted(column.get("main"), spec_for(column))
    if main:
        out["column"] = dict(main)
        lap = _draw_lap(main["d"], spec_for(column), "기둥")
        if lap:
            out["column"]["lap"] = lap
        end, mid = _spaced(column.get("hoop_end")), _spaced(column.get("hoop_mid"))
        hoop = mid or end
        if hoop:
            out["column"]["hoop"] = {"d": hoop[0], "s_mid": hoop[1], "s_end": (end or hoop)[1],
                                     "grade": grade_of(column.get("hoop_mid") or column.get("hoop_end"), hoop[0], spec_for(column))[0]}
    return out
