"""What a structural plan sheet draws besides the building's own members.

A small building's sheet is rarely only its plan. It may draw the walls of the building it stands
against, with a note saying whose they are ("(아파트구조평면도참조)"), a part section or a reinforcement
detail beside the plan ('"A"부분 단면도', "W1 벽체 배근도"), and its openings as a crossed box inside the wall. Read as members, the first two
add walls the building does not have and the last fills its shop windows with concrete.

Pure geometry on the member lines of one frame: a note alone never removes a line, the lines
around it have to look like someone else's.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

# a note standing in a plan that sends the reader to another building's plans
OTHER_PLAN = re.compile(r"(?P<whose>아파트|주동|본동|기존|인접|\d{3,4}\s*동)[^/,]{0,12}평면도[^/,]{0,6}(참\s*조|참\s*고)")
RAYS = 24                  # looked at from the note in this many directions ...
RAY_REACH_M = 15.0         # ... this far
RAY_SHARE = 0.5            # a layer met by this share of the rays that meet a wall is the other building's
OWN_MARGIN_M = 0.3         # lines this near the building's own outline stay its own (a shared wall)
OWN_MARKS_MIN = 4          # the building has to show members of its own ...
FOREIGN_MARKS_MAX = 0.05   # ... and none of them among the lines taken for the other's
DETAIL_CAPTION = re.compile(r"부분\s*(단면|상세|확대)|단면\s*(상세)?도|상세도|배근\s*(상세)?도|DETAIL|SECTION", re.I)
DETAIL_GAP_M = 1.0
DETAIL_REACH_M = 4.0       # a detail's lines lie within this of its caption
DETAIL_SHARE = 0.25        # and are no more than this of what the plan draws
CROSS_THICK_M = (0.08, 0.4)     # a wall's thickness; a crossed box as deep as a column is a cut column
CROSS_LENGTH_M = (0.4, 14.0)
CROSS_RATIO = 2.0


def _meet(ox, oy, dx, dy, seg):
    """Distance along a ray to a segment, or None."""
    ax, ay, bx, by = seg
    ex, ey = bx - ax, by - ay
    det = dx * ey - dy * ex
    if abs(det) < 1e-12:
        return None
    t = ((ax - ox) * ey - (ay - oy) * ex) / det
    u = ((ax - ox) * dy - (ay - oy) * dx) / det
    return t if t > 0 and -1e-9 <= u <= 1 + 1e-9 else None


def _local(points, box):
    return [((x - box[0]) / 1000.0, (y - box[1]) / 1000.0) for x, y in points]


def local_segments(lines, box):
    """Drawing-coordinate polylines as frame-local segments in metres."""
    out = []
    for points in lines:
        local = _local(points, box)
        out.extend((a[0], a[1], b[0], b[1]) for a, b in zip(local, local[1:]))
    return out


def _in_box(item, box):
    return not (item[3] < box[0] or item[1] > box[2] or item[4] < box[1] or item[2] > box[3])


def other_building(members, layers, box, texts, marks, own=None):
    """The segments (frame-local metres) of one frame that belong to the building next door.

    ``members``: the member lines (category, x0, y0, x1, y1, points) with ``layers``, the layer of
    each; ``texts``: {"text", "x", "y", "h"} of the drawing; ``marks``: this frame's member marks as
    [x, y, mark] in its metres; ``own``: this building's name ("301동"), whose own notes do not count."""
    from .quantity_floor_views import _footprint
    notes = []
    for text in texts or ():
        value = re.sub(r"\s+", "", str(text.get("text") or ""))
        found = OTHER_PLAN.search(value) if len(value) <= 40 else None
        if not found or (own and found.group("whose") == own):
            continue
        x, y, h = float(text["x"]), float(text["y"]), float(text.get("h") or 0)
        if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
            notes.append(((x + 0.4 * h * len(value) - box[0]) / 1000.0, (y + 0.5 * h - box[1]) / 1000.0))
    if not notes or len(marks or ()) < OWN_MARKS_MIN:
        return []
    walls, others = defaultdict(list), []
    for item, layer in zip(members, layers):
        if not _in_box(item, box):
            continue
        segments = [seg for seg in local_segments([item[5]], box) if abs(seg[0] - seg[2]) + abs(seg[1] - seg[3]) > 0.005]
        if item[0] in ("wall", "col"):
            walls[layer].extend(segments)
        elif item[0] in ("beam", "outline"):
            others.extend(segments)
    foreign = set()
    for ox, oy in notes:
        met = Counter()
        for k in range(RAYS):
            dx, dy = math.cos(2 * math.pi * (k + 0.5) / RAYS), math.sin(2 * math.pi * (k + 0.5) / RAYS)
            best = None
            for layer, segments in walls.items():
                for seg in segments:
                    t = _meet(ox, oy, dx, dy, seg)
                    if t is not None and t <= RAY_REACH_M and (best is None or t < best[0]):
                        best = (t, layer)
            if best:
                met[best[1]] += 1
        if met:
            layer, count = met.most_common(1)[0]
            if count >= RAY_SHARE * sum(met.values()):
                foreign.add(layer)
    if not foreign or not (set(walls) - foreign or others):
        return []
    own_lines = [seg for layer, segments in walls.items() if layer not in foreign for seg in segments] + others
    rects, outside = _footprint(own_lines)
    if not rects:
        return []

    def is_own(x, y):
        return any(not outside(x + ax, y + ay) for ax in (-OWN_MARGIN_M, 0.0, OWN_MARGIN_M) for ay in (-OWN_MARGIN_M, 0.0, OWN_MARGIN_M))
    if any(is_own(x, y) and all(outside(x + ax, y + ay) is False for ax in (-1.0, 1.0) for ay in (-1.0, 1.0)) for x, y in notes):
        return []  # the note stands within this building: it speaks of something else
    taken = []
    for layer in foreign:
        for ax, ay, bx, by in walls[layer]:
            n = max(1, int(math.hypot(bx - ax, by - ay) / 0.5))
            steps = [((k + 0.5) / n) for k in range(n)]
            inside = sum(1 for t in steps if is_own(ax + (bx - ax) * t, ay + (by - ay) * t))
            if inside < 0.5 * n:
                taken.append((ax, ay, bx, by))
    if not taken:
        return []
    beside = sum(1 for x, y, _mark in marks if not is_own(x, y) and any(_near(x, y, seg) <= 1.0 for seg in taken))
    if beside > FOREIGN_MARKS_MAX * len(marks):
        return []  # members of this building are named there
    return taken


def _near(x, y, seg):
    ax, ay, bx, by = seg
    ex, ey = bx - ax, by - ay
    size = ex * ex + ey * ey
    t = 0.0 if not size else min(1.0, max(0.0, ((x - ax) * ex + (y - ay) * ey) / size))
    return math.hypot(x - ax - ex * t, y - ay - ey * t)


def detail_drawings(members, box, texts, is_plan_title):
    """Indexes of the member lines of one frame that draw a part section or a detail under its own
    caption, apart from the plan."""
    captions = []
    for text in texts or ():
        value = str(text.get("text") or "").strip()
        if len(value) > 40 or not DETAIL_CAPTION.search(value) or is_plan_title(value) or re.search(r"참\s*조|참\s*고", value):
            continue
        x, y, h = float(text["x"]), float(text["y"]), float(text.get("h") or 0)
        if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
            captions.append((x, y, x + 0.8 * h * len(value), y + h))
    if not captions:
        return set()
    inside = [i for i, item in enumerate(members) if _in_box(item, box)]
    groups = _groups([members[i] for i in inside], DETAIL_GAP_M * 1000.0)
    if len(groups) < 2:
        return set()
    size = [sum(_length(members[inside[i]][5]) for i in group) for group in groups]
    main = max(range(len(groups)), key=lambda g: size[g])
    plan = _extent([members[inside[i]] for i in groups[main]])
    out = set()
    for caption in captions:
        best = None
        for g, group in enumerate(groups):
            if g == main or size[g] > DETAIL_SHARE * size[main]:
                continue
            x0, y0, x1, y1 = _extent([members[inside[i]] for i in group])
            if plan[0] < (x0 + x1) / 2 < plan[2] and plan[1] < (y0 + y1) / 2 < plan[3]:
                continue  # within the plan: a column or a wall of it
            gap = math.hypot(max(x0 - caption[2], caption[0] - x1, 0.0), max(y0 - caption[3], caption[1] - y1, 0.0))
            if gap <= DETAIL_REACH_M * 1000.0 and (best is None or gap < best[0]):
                best = (gap, g)
        if best:
            out.update(inside[i] for i in groups[best[1]])
    return out


def _extent(items):
    return (min(i[1] for i in items), min(i[2] for i in items), max(i[3] for i in items), max(i[4] for i in items))


def _length(points):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:]))


def _groups(items, gap):
    """Indexes of the items lying within about ``gap`` of each other, group by group: the
    ``gap``-sized cells their lines pass through, joined where cells touch."""
    cells = defaultdict(set)
    for i, item in enumerate(items):
        for (ax, ay), (bx, by) in zip(item[5], item[5][1:]):
            n = int(math.hypot(bx - ax, by - ay) / (gap / 2)) + 1
            for k in range(n + 1):
                cells[(math.floor((ax + (bx - ax) * k / n) / gap), math.floor((ay + (by - ay) * k / n) / gap))].add(i)
    seen, taken, groups = set(), set(), []
    for start in cells:
        if start in seen:
            continue
        seen.add(start)
        stack, group = [start], []
        while stack:
            cx, cy = stack.pop()
            for i in cells[(cx, cy)]:
                if i not in taken:
                    taken.add(i)
                    group.append(i)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    near = (cx + dx, cy + dy)
                    if near in cells and near not in seen:
                        seen.add(near)
                        stack.append(near)
        if group:
            groups.append(group)
    return groups


def crossed_openings(lines):
    """Openings drawn as a box with its two diagonals inside a wall: (the wall lines left, [opening]).

    ``lines``: wall polylines in metres. An opening is {"ends": (x0, y0, x1, y1) along its middle,
    "t": wall thickness, "length"}. The box's faces, ends and diagonals are left out of the walls."""
    openings = [{"ends": ends, "t": t, "length": length}
                for ends, t, length, _a, _b in _crosses((a[0], a[1], b[0], b[1]) for line in lines for a, b in zip(line, line[1:]))]
    if not openings:
        return lines, []

    def in_opening(x, y, o, slack):
        x0, y0, x1, y1 = o["ends"]
        ux, uy = (x1 - x0) / o["length"], (y1 - y0) / o["length"]
        along, across = (x - x0) * ux + (y - y0) * uy, (y - y0) * ux - (x - x0) * uy
        return -slack <= along <= o["length"] + slack and abs(across) <= o["t"] / 2 + slack
    left = []
    for line in lines:
        run = [line[0]]
        for a, b in zip(line, line[1:]):
            pieces = [(a, b)]
            for o in openings:
                if in_opening(*a, o, 0.02) and in_opening(*b, o, 0.02) and not _is_end(a, b, o):
                    pieces = []
                    break
                pieces = [p for piece in pieces for p in _cut(*piece, o)]
            if pieces == [(a, b)]:
                run.append(b)
                continue
            if len(run) >= 2:
                left.append(run)
            left.extend([p, q] for p, q in pieces)
            run = [b]
        if len(run) >= 2:
            left.append(run)
    return left, openings


def without_crosses(items, unit=0.001):
    """The (layer, linetype, points) lines of a drawing without the diagonals of its crossed boxes: a
    layer drawing walls and their openings keeps the look of walls (its lines run in pairs)."""
    slanted = {}
    for i, (_layer, _lt, points) in enumerate(items):
        if len(points) == 2:
            (ax, ay), (bx, by) = points
            if min(abs(ax - bx), abs(ay - by)) > 0.05 / unit:
                slanted[(ax * unit, ay * unit, bx * unit, by * unit)] = i
    gone = {slanted[seg] for _e, _t, _l, a, b in _crosses(slanted) for seg in (a, b)}
    return [item for i, item in enumerate(items) if i not in gone] if gone else items


def _crosses(segments):
    """[(ends along the middle, thickness, length, diagonal, diagonal)] of the boxes as thin as a
    wall whose two diagonals are among the segments (metres)."""
    by_middle = defaultdict(list)
    for seg in segments:
        length = math.hypot(seg[2] - seg[0], seg[3] - seg[1])
        if CROSS_LENGTH_M[0] <= length <= CROSS_LENGTH_M[1] + 1:
            by_middle[(round((seg[0] + seg[2]) / 2 / 0.05), round((seg[1] + seg[3]) / 2 / 0.05))].append((seg, length))
    openings, used = [], set()
    for (cx, cy), items in sorted(by_middle.items()):
        near = [item for dx in (0, 1) for dy in (-1, 0, 1) if (dx, dy) != (0, -1) for item in by_middle.get((cx + dx, cy + dy), ())]
        for i, (a, la) in enumerate(near):
            for b, lb in near[i + 1:]:
                if a in used or b in used or abs(la - lb) > 0.02 * max(la, lb):
                    continue
                if math.hypot((a[0] + a[2] - b[0] - b[2]) / 2, (a[1] + a[3] - b[1] - b[3]) / 2) > 0.03:
                    continue
                # the four corners: the box's long and short side
                p, q = (a[0], a[1]), (a[2], a[3])
                r, s = (b[0], b[1]), (b[2], b[3])
                one, two = math.hypot(p[0] - r[0], p[1] - r[1]), math.hypot(p[0] - s[0], p[1] - s[1])
                if one > two:
                    r, s, one, two = s, r, two, one
                if not (CROSS_THICK_M[0] <= one <= CROSS_THICK_M[1] and CROSS_LENGTH_M[0] <= two <= CROSS_LENGTH_M[1] and two >= CROSS_RATIO * one):
                    continue
                ends = ((p[0] + r[0]) / 2, (p[1] + r[1]) / 2, (q[0] + s[0]) / 2, (q[1] + s[1]) / 2)
                openings.append((ends, one, two, a, b))
                used.update((a, b))
    return openings


def _is_end(a, b, o):
    """A short line across the wall at the opening's end: the end of the wall beside it."""
    x0, y0, x1, y1 = o["ends"]
    ux, uy = (x1 - x0) / o["length"], (y1 - y0) / o["length"]
    along = abs((b[0] - a[0]) * ux + (b[1] - a[1]) * uy)
    at = ((a[0] + b[0]) / 2 - x0) * ux + ((a[1] + b[1]) / 2 - y0) * uy
    return along <= 0.02 and (abs(at) <= 0.03 or abs(at - o["length"]) <= 0.03)


def _cut(a, b, o):
    """A wall face running past an opening without the part along it."""
    x0, y0, x1, y1 = o["ends"]
    length = o["length"]
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    ta, tb = (a[0] - x0) * ux + (a[1] - y0) * uy, (b[0] - x0) * ux + (b[1] - y0) * uy
    sa, sb = (a[1] - y0) * ux - (a[0] - x0) * uy, (b[1] - y0) * ux - (b[0] - x0) * uy
    if abs(sa - sb) > 0.02 or abs(abs(sa) - o["t"] / 2) > 0.03 or abs(tb - ta) < 0.05:
        return [(a, b)]
    lo, hi = min(ta, tb), max(ta, tb)
    if hi <= 0.02 or lo >= length - 0.02:
        return [(a, b)]
    at = lambda t: (a[0] + (b[0] - a[0]) * (t - ta) / (tb - ta), a[1] + (b[1] - a[1]) * (t - ta) / (tb - ta))
    pieces = []
    if lo < -0.02:
        pieces.append((at(lo), at(0.0)))
    if hi > length + 0.02:
        pieces.append((at(length), at(hi)))
    return pieces


# ── the mat on a foundation sheet ──

MAT_CELL = 0.1
MAT_MIN_SIDE = 1.5    # m: a narrower strip on a foundation sheet is a wall drawn on it, no mat
MAT_PART_SHARE = 0.1  # another part of the mat has this share of the largest one at least


def mat_outline(plan):
    """{"area": m², "outline": m} of the mat a foundation sheet draws, from its slab outline: the
    strips of the walls beside it are no mat, pits and shafts inside it lie on the mat. None without
    a closed outline."""
    import numpy as np

    from .quantity_floor_takeoff import _and, _dil8, _erode4, _fill, _not, _or
    rects = (plan or {}).get("slab") or []
    if not rects or plan.get("slab_approximate"):
        return None
    minx, miny = min(r[0] for r in rects) - 1.0, min(r[1] for r in rects) - 1.0
    width, height = max(r[2] for r in rects) + 1.0 - minx, max(r[3] for r in rects) + 1.0 - miny
    cell = max(MAT_CELL, math.sqrt(width * height / 2e6))
    drawn = np.zeros((int(height / cell) + 2, int(width / cell) + 2), dtype=bool)
    for x0, y0, x1, y1 in (r[:4] for r in rects):
        drawn[int(round((y0 - miny) / cell)):int(round((y1 - miny) / cell)),
              int(round((x0 - minx) / cell)):int(round((x1 - minx) / cell))] = True
    border = np.zeros_like(drawn)
    border[0, :] = border[-1, :] = True
    border[:, 0] = border[:, -1] = True
    empty = _not(drawn)
    solid = _not(_fill(_and(border, empty), empty))  # holes inside it belong to the mat
    steps = max(1, int(MAT_MIN_SIDE / 2 / cell))
    left = solid
    for _ in range(steps):
        left = _erode4(left)
    parts = []
    while left.any() and len(parts) < 40:
        seed = np.zeros_like(left)
        seed[np.unravel_index(int(np.argmax(left)), left.shape)] = True
        part = _fill(seed, left)
        left = _and(left, _not(part))
        for _ in range(steps):
            part = _and(_dil8(part), solid)
        parts.append((int(part.sum()), part))
    if not parts:
        return None
    least = MAT_PART_SHARE * max(n for n, _part in parts)
    mat = _or(*[part for n, part in parts if n >= least])
    edges = int(np.logical_xor(mat[1:, :], mat[:-1, :]).sum()) + int(np.logical_xor(mat[:, 1:], mat[:, :-1]).sum())
    return {"area": round(int(mat.sum()) * cell * cell, 1), "outline": round(edges * cell, 1)}
