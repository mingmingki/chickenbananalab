"""Floor-by-floor structural takeoff from CAD plans: "N층 = N층 수직재 + N+1층 바닥 수평재".

Two halves:

* ``measure_plan`` runs inside the floor-views subprocess on the raw member lines of one
  structural plan frame (metres, frame-local). It rasterises the cut concrete walls, finds the
  thin enclosed regions between wall faces (the wall cross-sections), and measures face lengths
  (inside / outside), column outlines, slab openings and stair halls.
* ``build_takeoff`` combines those measures with the storey heights of the floor-views model
  and, when the AI reading has run, the CAD schedules (``member_links``: beam sizes, column
  sizes, measured beam lengths per plan) into rows per building and storey.

A structural plan titled "N층 구조평면도" shows the walls standing on floor N (layer CONC; the
walls below are drawn on CONC_BELOW and are not used) and the slab and beams of floor N. So
row N takes the walls of plan N and the slab and beams of plan N+1. All values are estimates
from drawings; the notes say what was assumed.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

import numpy as np

from .quantity_assumed import CONCRETE, Assumed, clean_overrides, pick, said

TAKEOFF_VERSION = 1

# ── plan measures ──────────────────────────────────────────────────────────

BASE_CELL = 0.02          # 20 mm grid: a 180 mm wall is nine cells across
MAX_CELLS = 6_000_000     # bigger plans (parking decks) use a coarser grid ...
WALL_CELL = 0.05          # ... but none on which the two faces of a 200 mm wall run together ...
MOST_CELLS = 24_000_000   # ... unless it would take more than this (about 450 MB while measuring)
THIN_HALF_WIDTH = 0.45    # enclosed regions thinner than about 0.9 m are wall sections
GROW = 1                  # line thickening that closes hairline gaps at corners
CAP_MIN, CAP_MAX = 0.08, 1.0
JOIN_TOL = 0.012


def _segments_of(paths):
    out = []
    for points in paths:
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            if abs(ax - bx) + abs(ay - by) > 0.005:
                out.append((ax, ay, bx, by))
    return out


def _point_segment_distance(px, py, seg):
    ax, ay, bx, by = seg
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _bucket(index, x0, y0, x1, y1, size=1.0):
    for gx in range(int(math.floor(x0 / size)), int(math.floor(x1 / size)) + 1):
        for gy in range(int(math.floor(y0 / size)), int(math.floor(y1 / size)) + 1):
            yield gx, gy


def wall_caps(segments):
    """Closing lines for open wall ends: two parallel faces that stop side by side 80-1000 mm
    apart with nothing joining them (the end line is often missing where a wall meets an
    opening or a different layer)."""
    grid = {}
    for i, (ax, ay, bx, by) in enumerate(segments):
        for cell in _bucket(i, min(ax, bx) - JOIN_TOL, min(ay, by) - JOIN_TOL, max(ax, bx) + JOIN_TOL, max(ay, by) + JOIN_TOL):
            grid.setdefault(cell, []).append(i)
    ends = []
    for i, (ax, ay, bx, by) in enumerate(segments):
        length = math.hypot(bx - ax, by - ay)
        if length < 0.05:
            continue
        ux, uy = (bx - ax) / length, (by - ay) / length
        for px, py, dx, dy in ((ax, ay, -ux, -uy), (bx, by, ux, uy)):
            joined = False
            for j in grid.get((int(math.floor(px)), int(math.floor(py))), ()):
                if j != i and _point_segment_distance(px, py, segments[j]) <= JOIN_TOL:
                    joined = True
                    break
            if not joined:
                ends.append((px, py, dx, dy))
    near = {}
    for k, (px, py, _dx, _dy) in enumerate(ends):
        near.setdefault((int(math.floor(px)), int(math.floor(py))), []).append(k)
    candidates = []
    for k, (px, py, dx, dy) in enumerate(ends):
        cx, cy = int(math.floor(px)), int(math.floor(py))
        for gx in (cx - 1, cx, cx + 1):
            for gy in (cy - 1, cy, cy + 1):
                for m in near.get((gx, gy), ()):
                    if m <= k:
                        continue
                    qx, qy, ex, ey = ends[m]
                    gap = math.hypot(qx - px, qy - py)
                    if not CAP_MIN <= gap <= CAP_MAX:
                        continue
                    if dx * ex + dy * ey < 0.98:          # both faces end the same way
                        continue
                    if abs((qx - px) * dx + (qy - py) * dy) > 0.02 + 0.05 * gap:  # side by side
                        continue
                    candidates.append((gap, k, m))
    candidates.sort()
    used, caps = set(), []
    for gap, k, m in candidates:
        if k in used or m in used:
            continue
        used.update((k, m))
        caps.append((ends[k][0], ends[k][1], ends[m][0], ends[m][1]))
    return caps


def _shift(a, dx, dy):
    out = np.zeros_like(a)
    h, w = a.shape
    out[max(dy, 0):h + min(dy, 0), max(dx, 0):w + min(dx, 0)] = a[max(-dy, 0):h + min(-dy, 0), max(-dx, 0):w + min(-dx, 0)]
    return out


# Boolean grid algebra goes through explicit ufuncs, never the & | ~ operators: numpy 2.2 on
# Python 3.14 reuses a named local array as a "temporary" for operators and overwrites it.
def _or(*arrays):
    out = arrays[0].copy()
    for other in arrays[1:]:
        np.logical_or(out, other, out=out)
    return out


def _and(*arrays):
    out = arrays[0].copy()
    for other in arrays[1:]:
        np.logical_and(out, other, out=out)
    return out


def _not(a):
    return np.logical_not(a)


def _dil4(a):
    return _or(a, _shift(a, 1, 0), _shift(a, -1, 0), _shift(a, 0, 1), _shift(a, 0, -1))


def _dil8(a):
    return _or(_dil4(a), _shift(a, 1, 1), _shift(a, -1, 1), _shift(a, 1, -1), _shift(a, -1, -1))


def _erode4(a):
    return _and(a, _shift(a, 1, 0), _shift(a, -1, 0), _shift(a, 0, 1), _shift(a, 0, -1))


def _runs(row):
    """[start, end) column runs of True cells in one grid row."""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], row.astype(np.int8), [0]))))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def _fill(seed, mask):
    """Cells of ``mask`` 4-connected to a ``seed`` cell inside it (a flood fill, done on row runs:
    a run touches the runs of the next row it overlaps)."""
    height = mask.shape[0]
    rows = [_runs(mask[y]) for y in range(height)]
    parent = []
    first = []
    for y, runs in enumerate(rows):
        first.append(len(parent))
        parent.extend(range(len(parent), len(parent) + len(runs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for y in range(1, height):
        above, below = rows[y - 1], rows[y]
        i = j = 0
        while i < len(above) and j < len(below):
            a0, a1 = above[i]
            b0, b1 = below[j]
            if max(a0, b0) < min(a1, b1):
                ra, rb = find(first[y - 1] + i), find(first[y] + j)
                if ra != rb:
                    parent[ra] = rb
            if a1 < b1:
                i += 1
            else:
                j += 1
    picked = set()
    seeded = _and(seed, mask)
    for y in np.flatnonzero(seeded.any(axis=1)).tolist():
        for k, (a, b) in enumerate(rows[y]):
            if seeded[y, a:b].any():
                picked.add(find(first[y] + k))
    out = np.zeros_like(mask)
    if picked:
        for y, runs in enumerate(rows):
            for k, (a, b) in enumerate(runs):
                if find(first[y] + k) in picked:
                    out[y, a:b] = True
    return out


def _raster(segments, minx, miny, cell, shape):
    grid = np.zeros(shape, dtype=bool)
    for ax, ay, bx, by in segments:
        n = int(max(abs(bx - ax), abs(by - ay)) / (cell * 0.5)) + 2
        t = np.linspace(0.0, 1.0, n)
        gx = np.clip(((ax + (bx - ax) * t - minx) / cell).astype(int), 0, shape[1] - 1)
        gy = np.clip(((ay + (by - ay) * t - miny) / cell).astype(int), 0, shape[0] - 1)
        grid[gy, gx] = True
    return grid


def _polygon_area(points):
    return abs(sum(points[i][0] * points[i - 1][1] - points[i - 1][0] * points[i][1] for i in range(len(points)))) / 2.0


def _hull(points):
    pts = sorted(set(points))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _clusters(segments, margin):
    """Point lists of groups of lines whose boxes come within ``margin`` of each other."""
    parent = list(range(len(segments)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    grid = {}
    for i, (ax, ay, bx, by) in enumerate(segments):
        for cell in _bucket(i, min(ax, bx) - margin, min(ay, by) - margin, max(ax, bx) + margin, max(ay, by) + margin):
            for j in grid.get(cell, ()):
                cx0, cy0, cx1, cy1 = segments[j]
                if (min(ax, bx) - margin <= max(cx0, cx1) and min(cx0, cx1) <= max(ax, bx) + margin
                        and min(ay, by) - margin <= max(cy0, cy1) and min(cy0, cy1) <= max(ay, by) + margin):
                    parent[find(i)] = find(j)
            grid.setdefault(cell, []).append(i)
    groups = {}
    for i, (ax, ay, bx, by) in enumerate(segments):
        groups.setdefault(find(i), []).extend(((ax, ay), (bx, by)))
    return list(groups.values())


def outline_regions(segments, margin=3.0, min_area=100.0, limit=6):
    """Convex outlines of the buildings drawn above a podium plan (walls of the floor above),
    largest first: the parts of a parking deck that belong to each tower."""
    hulls = []
    for points in _clusters(segments, margin):
        hull = _hull(points)
        if len(hull) >= 3 and _polygon_area(hull) >= min_area:
            hulls.append(hull)
    hulls.sort(key=lambda h: -_polygon_area(h))
    return hulls[:limit]


def _clip(polygon, x0, y0, x1, y1):
    """A convex polygon clipped to a rectangle (Sutherland-Hodgman)."""
    def cut(points, inside, cross):
        out = []
        for i, current in enumerate(points):
            previous = points[i - 1]
            if inside(current):
                if not inside(previous):
                    out.append(cross(previous, current))
                out.append(current)
            elif inside(previous):
                out.append(cross(previous, current))
        return out

    def at_x(x):
        return lambda p, q: (x, p[1] + (q[1] - p[1]) * (x - p[0]) / ((q[0] - p[0]) or 1e-12))

    def at_y(y):
        return lambda p, q: (p[0] + (q[0] - p[0]) * (y - p[1]) / ((q[1] - p[1]) or 1e-12), y)
    points = list(polygon)
    for inside, cross in ((lambda p: p[0] >= x0, at_x(x0)), (lambda p: p[0] <= x1, at_x(x1)),
                          (lambda p: p[1] >= y0, at_y(y0)), (lambda p: p[1] <= y1, at_y(y1))):
        if not points:
            break
        points = cut(points, inside, cross)
    return points


def area_within(rects, polygon):
    """Area of floor rectangles [x0, y0, x1, y1] inside a convex polygon."""
    total = 0.0
    for x0, y0, x1, y1 in rects:
        clipped = _clip(polygon, x0, y0, x1, y1)
        if len(clipped) >= 3:
            total += _polygon_area(clipped)
    return total


def cluster_areas(segments, margin=0.3, min_area=0.5, max_area=80.0):
    """Hull areas of groups of lines that lie together (an opening's cross, a stair's treads)."""
    areas = []
    for points in _clusters(segments, margin):
        hull = _hull(points)
        area = _polygon_area(hull) if len(hull) >= 3 else 0.0
        if min_area <= area <= max_area:
            areas.append(round(area, 2))
    return sorted(areas, reverse=True)


def _inside_convex(polygon, x, y):
    sign = 0
    for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
        cross = (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)
        if cross:
            if sign and (cross > 0) != (sign > 0):
                return False
            sign = cross
    return True


# A tower goes from its own foundation up to its top and takes the members around it that meet it, for
# those hold it up: a column standing this near its outline is the tower's. (The walls there stay parted
# at the outline: along it run the deck's retaining walls.)
REGION_REACH = 1.0
WALL_REACH = 0.3


def _centre(points):
    return sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)


def region_at(polygons, x, y, reach=REGION_REACH):
    """Index of the tower outline a point stands in, else of the nearest one within ``reach``, else None."""
    best = None
    for index, polygon in enumerate(polygons):
        if len(polygon) < 3:
            continue
        if _inside_convex(polygon, x, y):
            return index
        gap = min(_segment_distance(x, y, (*polygon[i - 1][:2], *polygon[i][:2])) for i in range(len(polygon)))
        if gap <= reach and (best is None or gap < best[0]):
            best = (gap, index)
    return best[1] if best else None


ROOM_HALF = 4.0      # m: ground between walls less than twice this apart is inside a tower (a piloti hall)
GROUND_CELL = 0.25   # m


class TowerGround:
    """The ground the towers over a deck stand on, from the lines of their walls: a tower with wings
    leaves the deck between them, inside its convex outline but not under it."""

    def __init__(self, segments):
        lines = np.array([s[:4] for s in segments], dtype=float).reshape(-1, 4)
        self.masks = {}
        if not len(lines):
            return
        edge = 2 * ROOM_HALF + REGION_REACH
        self.x, self.y = min(lines[:, 0].min(), lines[:, 2].min()) - edge, min(lines[:, 1].min(), lines[:, 3].min()) - edge
        wide, high = max(lines[:, 0].max(), lines[:, 2].max()) + edge - self.x, max(lines[:, 1].max(), lines[:, 3].max()) + edge - self.y
        self.cell = max(GROUND_CELL, math.sqrt(wide * high / 4e6))
        drawn = np.zeros((int(high / self.cell) + 1, int(wide / self.cell) + 1), dtype=bool)
        for ax, ay, bx, by in lines:
            t = np.linspace(0.0, 1.0, int(math.hypot(bx - ax, by - ay) / self.cell * 2) + 2)
            drawn[((ay + (by - ay) * t - self.y) / self.cell).astype(int), ((ax + (bx - ax) * t - self.x) / self.cell).astype(int)] = True
        around = self._grown(drawn, ROOM_HALF)
        under = drawn | ~self._grown(~around, ROOM_HALF)
        border = np.zeros_like(under)
        border[0], border[-1], border[:, 0], border[:, -1] = True, True, True, True
        self.under = ~_fill(border & ~under, ~under)  # and a hall its walls close all round

    def _grown(self, mask, reach):
        """The cells within ``reach`` metres of a marked one."""
        steps, out = int(reach / self.cell + 0.5), np.zeros_like(mask)
        rows, columns = mask.shape
        for down in range(-steps, steps + 1):
            side = int(math.sqrt(steps * steps - down * down))
            total = np.concatenate((np.zeros((rows, 1), np.int32), np.cumsum(mask, axis=1, dtype=np.int32)), axis=1)
            at = np.arange(columns)
            row = total[:, np.minimum(at + side + 1, columns)] > total[:, np.maximum(at - side, 0)]
            out[max(down, 0):rows + min(down, 0)] |= row[max(-down, 0):rows - max(down, 0)]
        return out

    def meets(self, x, y, reach):
        """bool array: the points under a tower or within ``reach`` of one."""
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        if not hasattr(self, "under"):
            return np.ones(x.shape, dtype=bool)  # nothing to tell by
        if reach not in self.masks:
            self.masks[reach] = self._grown(self.under, reach)
        mask = self.masks[reach]
        row, column = np.floor((y - self.y) / self.cell).astype(int), np.floor((x - self.x) / self.cell).astype(int)
        inside = (row >= 0) & (row < mask.shape[0]) & (column >= 0) & (column < mask.shape[1])
        return inside & mask[np.where(inside, row, 0), np.where(inside, column, 0)]


def drawn_twice(outlines):
    """Indexes of the column outlines drawn over another one (the same column on two layers, or a
    smaller outline inside a larger): each column is one section."""
    shapes = []
    for index, outline in enumerate(outlines):
        if len(outline) < 3:
            continue
        hull = _hull([tuple(p[:2]) for p in outline])
        shapes.append((-_polygon_area(outline), index, _centre(outline), hull, _box_of(outline)))
    shapes.sort(key=lambda s: (round(s[0], 4), s[1]))
    kept, extra = [], []
    for shape in shapes:
        x, y = shape[2]
        if any(b[0] <= x <= b[2] and b[1] <= y <= b[3] and len(hull) >= 3 and _inside_convex(hull, x, y)
               for _a, _i, _c, hull, b in kept):
            extra.append(shape[1])
        else:
            kept.append(shape)
    return set(extra)


def _box_of(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _hole_mask(polygons, minx, miny, cell, shape):
    """bool grid: cell centres inside any of the (convex) polygons."""
    mask = np.zeros(shape, dtype=bool)
    for polygon in polygons or []:
        if len(polygon) < 3:
            continue
        ys = [p[1] for p in polygon]
        row0 = max(0, int((min(ys) - miny) / cell))
        row1 = min(shape[0] - 1, int((max(ys) - miny) / cell) + 1)
        edges = list(zip(polygon, list(polygon[1:]) + list(polygon[:1])))
        for row in range(row0, row1 + 1):
            y = miny + (row + 0.5) * cell
            xs = [x1 + (y - y1) * (x2 - x1) / (y2 - y1) for (x1, y1), (x2, y2) in edges if (y1 <= y < y2) or (y2 <= y < y1)]
            if len(xs) >= 2:
                c0 = max(0, int((min(xs) - minx) / cell + 0.5))
                c1 = min(shape[1], int((max(xs) - minx) / cell + 0.5))
                if c1 > c0:
                    mask[row, c0:c1] = True
    return mask


def _region_grid(regions, minx, miny, cell, shape):
    """int8 grid: 1 + index of the convex region a cell centre lies in, 0 outside all of them."""
    grid = np.zeros(shape, dtype=np.int8)
    for index, polygon in enumerate(regions or []):
        if len(polygon) < 3:
            continue
        ys = [p[1] for p in polygon]
        row0 = max(0, int((min(ys) - miny) / cell))
        row1 = min(shape[0] - 1, int((max(ys) - miny) / cell) + 1)
        edges = list(zip(polygon, polygon[1:] + polygon[:1]))
        for row in range(row0, row1 + 1):
            y = miny + (row + 0.5) * cell
            xs = []
            for (x1, y1), (x2, y2) in edges:
                if (y1 <= y < y2) or (y2 <= y < y1):
                    xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            if len(xs) >= 2:
                c0 = max(0, int((min(xs) - minx) / cell + 0.5))
                c1 = min(shape[1], int((max(xs) - minx) / cell + 0.5))
                if c1 > c0:
                    segment = grid[row, c0:c1]
                    segment[segment == 0] = index + 1
    return grid


END_LINE_MAX = 0.35       # a wall's end line: no longer than this, between two longer lines it meets square


def end_lines(segments):
    """Indices of the wall end lines: short lines whose two ends each meet a longer line at
    about a right angle (the closing line of a drawn wall rectangle, a door jamb's return)."""
    grid, out = {}, set()
    for i, (ax, ay, bx, by) in enumerate(segments):
        for cell in _bucket(i, min(ax, bx) - JOIN_TOL, min(ay, by) - JOIN_TOL, max(ax, bx) + JOIN_TOL, max(ay, by) + JOIN_TOL):
            grid.setdefault(cell, []).append(i)
    for i, (ax, ay, bx, by) in enumerate(segments):
        length = math.hypot(bx - ax, by - ay)
        if not 0.03 <= length <= END_LINE_MAX:
            continue
        ux, uy = (bx - ax) / length, (by - ay) / length
        met = 0
        for px, py in ((ax, ay), (bx, by)):
            for j in grid.get((int(math.floor(px)), int(math.floor(py))), ()):
                cx, cy, dx, dy = segments[j]
                other = math.hypot(dx - cx, dy - cy)
                if j == i or other <= length + 1e-6 or _point_segment_distance(px, py, segments[j]) > JOIN_TOL:
                    continue
                if abs(ux * (dx - cx) / other + uy * (dy - cy) / other) < 0.2:
                    met += 1
                    break
        if met == 2:
            out.add(i)
    return out


LONE_TURN_DEG = 8.0     # a line this far off the plan's wall directions is a slant
TWIN_GAP = (0.05, 1.0)  # a wall face has its other face this far away, parallel
TWIN_DEG = 4.0


def _angle(seg):
    return math.degrees(math.atan2(seg[3] - seg[1], seg[2] - seg[0])) % 180.0


def _turn(a, b, period=180.0):
    d = abs(a - b) % period
    return min(d, period - d)


def _has_twin(seg, others, length):
    """Another line parallel to ``seg`` a wall's thickness away, running beside it for a while."""
    ux, uy = (seg[2] - seg[0]) / length, (seg[3] - seg[1]) / length
    angle = _angle(seg)
    for other in others:
        if other is seg or _turn(_angle(other), angle) > TWIN_DEG:
            continue
        mx, my = (other[0] + other[2]) / 2.0 - seg[0], (other[1] + other[3]) / 2.0 - seg[1]
        gap = abs(mx * uy - my * ux)
        if not TWIN_GAP[0] <= gap <= TWIN_GAP[1]:
            continue
        a = (other[0] - seg[0]) * ux + (other[1] - seg[1]) * uy
        b = (other[2] - seg[0]) * ux + (other[3] - seg[1]) * uy
        if min(max(a, b), length) - max(min(a, b), 0.0) >= 0.3 * min(length, abs(b - a)):
            return True
    return False


def _spans_a_box(seg, segments, main):
    """A slanted line running corner to corner across a drawn box: two opposite sides of the box
    it spans (in the plan's wall directions) are drawn along most of their length."""
    a = math.radians(main)
    ca, sa = math.cos(a), math.sin(a)

    def turn(x, y):  # into the plan's wall directions
        return x * ca + y * sa, -x * sa + y * ca
    (ax, ay), (bx, by) = turn(seg[0], seg[1]), turn(seg[2], seg[3])
    x0, x1, y0, y1 = min(ax, bx), max(ax, bx), min(ay, by), max(ay, by)
    tol = JOIN_TOL * 4
    sides = {"left": [], "right": [], "bottom": [], "top": []}
    for other in segments:
        (px, py), (qx, qy) = turn(other[0], other[1]), turn(other[2], other[3])
        if abs(px - qx) <= tol:  # runs up the box
            lo, hi = max(min(py, qy), y0), min(max(py, qy), y1)
            for side, at in (("left", x0), ("right", x1)):
                if abs(px - at) <= tol and abs(qx - at) <= tol and hi > lo:
                    sides[side].append((lo, hi))
        elif abs(py - qy) <= tol:  # runs across the box
            lo, hi = max(min(px, qx), x0), min(max(px, qx), x1)
            for side, at in (("bottom", y0), ("top", y1)):
                if abs(py - at) <= tol and abs(qy - at) <= tol and hi > lo:
                    sides[side].append((lo, hi))

    def covered(spans, length):
        total, end = 0.0, None
        for lo, hi in sorted(spans):
            if end is None or lo > end:
                total += hi - lo
                end = hi
            elif hi > end:
                total += hi - end
                end = hi
        return length > 0 and total >= 0.6 * length
    return ((covered(sides["left"], y1 - y0) and covered(sides["right"], y1 - y0))
            or (covered(sides["bottom"], x1 - x0) and covered(sides["top"], x1 - x0)))


def lone_slants(segments):
    """Indexes of slanted lines with no parallel face across a wall's thickness whose both ends
    meet other lines obliquely, running corner to corner across a drawn box: a stair's break line
    or the cross over a shaft drawn on the wall layer. They would cut the stair box into thin
    triangles read as wall sections. A slanted wall keeps both faces; the end line of a wall in a
    turned wing meets its faces square; an arc's chords meet the next chord nearly straight on."""
    weights = Counter()
    for seg in segments:
        length = math.hypot(seg[2] - seg[0], seg[3] - seg[1])
        if length >= 0.3:
            weights[round(_angle(seg)) % 90] += length
    if not weights:
        return set()
    main = weights.most_common(1)[0][0]
    out = set()
    for i, seg in enumerate(segments):
        length = math.hypot(seg[2] - seg[0], seg[3] - seg[1])
        if length < 0.3 or _turn(_angle(seg), main, 90.0) <= LONE_TURN_DEG:
            continue
        angle, met = _angle(seg), 0
        for px, py in ((seg[0], seg[1]), (seg[2], seg[3])):
            turns = [_turn(_angle(other), angle) for j, other in enumerate(segments)
                     if j != i and _point_segment_distance(px, py, other) <= JOIN_TOL * 4]
            if any(t >= 80.0 for t in turns):
                break  # met square: a wall's end or a turned wall
            if any(t >= 15.0 for t in turns):
                met += 1
        if met == 2 and not _has_twin(seg, segments, length) and _spans_a_box(seg, segments, main):
            out.add(i)
    # the rest of the same symbol: short slanted strokes (a break's zigzag) inside a box crossed above
    boxes = [(min(segments[i][0], segments[i][2]) - 0.1, min(segments[i][1], segments[i][3]) - 0.1,
              max(segments[i][0], segments[i][2]) + 0.1, max(segments[i][1], segments[i][3]) + 0.1) for i in out]
    for i, seg in enumerate(segments):
        length = math.hypot(seg[2] - seg[0], seg[3] - seg[1])
        if i in out or not 0.05 <= length <= 1.0 or _turn(_angle(seg), main, 90.0) <= LONE_TURN_DEG:
            continue
        if any(b[0] <= min(seg[0], seg[2]) and max(seg[0], seg[2]) <= b[2] and b[1] <= min(seg[1], seg[3])
               and max(seg[1], seg[3]) <= b[3] for b in boxes) and not _has_twin(seg, segments, length):
            out.add(i)
    return out


def _thin_band(lines, minx, miny, cell, shape):
    """(drawn lines, sections) as grids: the regions the lines enclose that are thinner than about
    0.9 m (wall and beam sections); wider ones are rooms or the outside."""
    drawn = _raster(lines, minx, miny, cell, shape)
    solid = drawn
    for _ in range(GROW):
        solid = _dil8(solid)
    empty = _not(solid)
    border = np.zeros(shape, dtype=bool)
    border[0, :] = border[-1, :] = True
    border[:, 0] = border[:, -1] = True
    outside = _fill(_and(border, empty), empty)
    inner = _and(empty, _not(outside))
    seed = inner
    for _ in range(max(1, int(THIN_HALF_WIDTH / cell))):
        seed = _erode4(seed)
    rooms = _fill(seed, inner)
    band = _and(inner, _not(rooms))
    for _ in range(GROW):
        band = _and(_dil8(band), _or(solid, band))
    return drawn, band


BEAM_STRIP = (0.15, 0.95)  # m between the two sides of one beam


def _beam_strips(beams):
    """The beams as strips between two parallel lines: (x, y, ux, uy, from, to, lowest, highest),
    along the first line and across it."""
    strips = []
    for i, (x0, y0, x1, y1) in enumerate(beams):
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 0.3:
            continue
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        beside = {}
        for j, (a0, b0, a1, b1) in enumerate(beams):
            if j == i or abs(ux * (b1 - b0) - uy * (a1 - a0)) > 0.02 * math.hypot(a1 - a0, b1 - b0):
                continue
            off = ux * ((b0 + b1) / 2 - y0) - uy * ((a0 + a1) / 2 - x0)
            if not BEAM_STRIP[0] <= abs(off) <= BEAM_STRIP[1]:
                continue
            t0, t1 = sorted((ux * (a0 - x0) + uy * (b0 - y0), ux * (a1 - x0) + uy * (b1 - y0)))
            t0, t1 = max(t0, 0.0), min(t1, length)
            if t1 - t0 >= 0.1:
                beside.setdefault(off > 0, []).append((abs(off), t0, t1, off))
        for found in beside.values():
            free = [(0.0, length)]  # each stretch of the line is paired with the nearest line beside it
            for _distance, t0, t1, off in sorted(found):
                left = []
                for a, b in free:
                    if min(b, t1) - max(a, t0) < 0.05:
                        left.append((a, b))
                        continue
                    strips.append((x0, y0, ux, uy, max(a, t0), min(b, t1), min(off, 0.0), max(off, 0.0)))
                    left += [(c, d) for c, d in ((a, t0), (t1, b)) if d - c > 0.05]
                free = left
    return strips


def walls_under_beams(walls, beams, cols=(), section=None):
    """m² of wall section with a beam lying on it (the beam takes the top of the wall there), from
    the lines of a storey's walls and of the beams of the plan above, both in one place. The columns
    close the walls that frame into them; their own section is no wall. ``section``: the m² of these
    walls as measured (the grid here is coarser and only gives the share of them under beams)."""
    walls, beams = [tuple(w[:4]) for w in walls or []], [tuple(b[:4]) for b in beams or []]
    strips = _beam_strips(beams) if walls else []
    if not strips:
        return 0.0
    walls += [side for c in cols or () for side in _sides(c)]
    minx, miny = min(min(s[0], s[2]) for s in walls) - 0.6, min(min(s[1], s[3]) for s in walls) - 0.6
    maxx, maxy = max(max(s[0], s[2]) for s in walls) + 0.6, max(max(s[1], s[3]) for s in walls) + 0.6
    cell = max(0.04, math.sqrt((maxx - minx) * (maxy - miny) / MAX_CELLS))
    if cell > WALL_CELL:
        return 0.0  # too coarse a grid to keep a wall's two faces apart
    shape = (int((maxy - miny) / cell) + 1, int((maxx - minx) / cell) + 1)
    _lines, wall = _thin_band(walls + wall_caps(walls), minx, miny, cell, shape)
    ys, xs = np.nonzero(wall)
    x, y = (xs + 0.5) * cell + minx, (ys + 0.5) * cell + miny
    column, under = np.zeros(len(x), dtype=bool), np.zeros(len(x), dtype=bool)
    for poly in cols or ():
        px, py = [p[0] for p in poly], [p[1] for p in poly]
        column = _or(column, _and(_and(x >= min(px) - cell, x <= max(px) + cell), _and(y >= min(py) - cell, y <= max(py) + cell)))
    for x0, y0, ux, uy, t0, t1, low, high in strips:
        along, across = ux * (x - x0) + uy * (y - y0), ux * (y - y0) - uy * (x - x0)
        under = _or(under, _and(_and(along >= t0, along <= t1), _and(across >= low - cell / 2, across <= high + cell / 2)))
    own, count = _not(column), int(_and(under, _not(column)).sum())
    if section and own.any():
        return round(count / int(own.sum()) * section, 2)
    return round(count * cell * cell, 2)


def gaps_under_beams(gaps, beams):
    """(m, m² of wall section) of the openings in the outer walls with a beam lying over them.
    ``gaps``: [x0, y0, x1, y1, thickness, nx, ny] on the outer face, the step pointing into the wall."""
    gaps, strips = gaps or [], _beam_strips([tuple(b[:4]) for b in beams or []]) if gaps else []
    metres = area = 0.0
    for x0, y0, x1, y1, thick, nx, ny in (g[:7] for g in gaps if strips):
        n = max(2, int(math.hypot(x1 - x0, y1 - y0) / 0.1))
        k = (np.arange(n) + 0.5) / n
        x, y = x0 + (x1 - x0) * k + nx * thick / 2, y0 + (y1 - y0) * k + ny * thick / 2
        under = np.zeros(n, dtype=bool)
        for bx, by, ux, uy, t0, t1, low, high in strips:
            along, across = ux * (x - bx) + uy * (y - by), ux * (y - by) - uy * (x - bx)
            under = _or(under, _and(_and(along >= t0, along <= t1), _and(across >= low - 0.02, across <= high + 0.02)))
        covered = float(under.mean()) * math.hypot(x1 - x0, y1 - y0)
        metres += covered
        area += covered * thick
    return round(metres, 2), round(area, 3)


def _sides(poly):
    return [(poly[i][0], poly[i][1], poly[(i + 1) % len(poly)][0], poly[(i + 1) % len(poly)][1]) for i in range(len(poly))]


def measure_walls(segments, is_outside=None, probe=0.5, regions=None, holes=None, ground=None):
    """Plan area of the cut concrete walls and the length of their faces (all / outside).

    ``holes``: polygons left out of the wall area (columns drawn with the wall lines: their sides
    still close the walls that frame into them, their inside is counted as a column).

    The wall lines are drawn on a fine grid; open wall ends are closed first. Regions enclosed
    by lines that are thinner than about 0.9 m are wall cross-sections; wider ones are rooms or
    the outside. A face is a wall line with wall on one side; it is an outside face when the
    other side is open to the outside.
    """
    if not segments:
        return {"area": 0.0, "faces": 0.0, "outside_faces": 0.0, "caps": 0, "cell": BASE_CELL}
    slants = lone_slants(segments)
    if slants:
        segments = [seg for i, seg in enumerate(segments) if i not in slants]
    caps = wall_caps(segments)
    lines = list(segments) + caps
    xs = [v for s in lines for v in (s[0], s[2])]
    ys = [v for s in lines for v in (s[1], s[3])]
    minx, miny = min(xs) - 0.6, min(ys) - 0.6
    width, height = max(xs) + 0.6 - minx, max(ys) + 0.6 - miny
    cell = max(BASE_CELL, math.sqrt(width * height / MAX_CELLS))
    if cell > WALL_CELL:
        cell = max(WALL_CELL, math.sqrt(width * height / MOST_CELLS))
    shape = (int(height / cell) + 1, int(width / cell) + 1)
    drawn, band = _thin_band(lines, minx, miny, cell, shape)
    if holes:
        band = _and(band, _not(_hole_mask(holes, minx, miny, cell, shape)))
    centre = _and(drawn, _dil8(band), _not(band))
    area = (int(band.sum()) + 0.5 * int(centre.sum())) * cell * cell
    labels = _region_grid(regions, minx, miny, cell, shape) if regions else None
    if regions and ground is not None:
        across = minx + (np.arange(shape[1]) + 0.5) * cell
        for row in np.flatnonzero(labels.any(axis=1)):
            labels[row] *= ground.meets(across, np.full(shape[1], miny + (row + 0.5) * cell), WALL_REACH)
    by_region = [{"area": 0.0, "faces": 0.0, "outside_faces": 0.0} for _ in (regions or [])]
    for index, part in enumerate(by_region):
        inside = np.equal(labels, index + 1)
        part["area"] = (int(np.logical_and(band, inside).sum()) + 0.5 * int(np.logical_and(centre, inside).sum())) * cell * cell

    # faces: sample each line, look a little to both sides
    faces = outside_faces = end_faces = 0.0
    ends = end_lines(segments) | set(range(len(segments), len(lines)))
    outer = []
    reach = (GROW + 2) * cell
    for index_line, (ax, ay, bx, by) in enumerate(lines):
        length = math.hypot(bx - ax, by - ay)
        if length < 0.03:
            continue
        n = max(2, int(length / 0.1))
        t = (np.arange(n) + 0.5) / n
        px, py = ax + (bx - ax) * t, ay + (by - ay) * t
        nx, ny = -(by - ay) / length * reach, (bx - ax) / length * reach
        sides = []
        for sign in (1, -1):
            gx = np.clip(((px + sign * nx - minx) / cell).astype(int), 0, shape[1] - 1)
            gy = np.clip(((py + sign * ny - miny) / cell).astype(int), 0, shape[0] - 1)
            sides.append(band[gy, gx])
        wall_a, wall_b = sides
        is_face = np.not_equal(wall_a, wall_b)
        hits = int(is_face.sum())
        if not hits:
            continue
        faces += length * hits / n
        if index_line in ends:
            end_faces += length * hits / n
        if labels is not None:
            gx = np.clip(((px - minx) / cell).astype(int), 0, shape[1] - 1)
            gy = np.clip(((py - miny) / cell).astype(int), 0, shape[0] - 1)
            owner = labels[gy, gx]
            for index, part in enumerate(by_region):
                part["faces"] += length * int(np.logical_and(is_face, np.equal(owner, index + 1)).sum()) / n
        if is_outside is None:
            continue
        scale = probe / reach
        out = 0
        for k in np.nonzero(is_face)[0]:
            sign = -1.0 if wall_a[k] else 1.0  # step towards the open side
            if is_outside(float(px[k] + sign * nx * scale), float(py[k] + sign * ny * scale)):
                out += 1
        outside_faces += length * out / n
        if out >= 0.6 * n and length >= 0.15:
            wall_side = 1.0 if wall_a.sum() >= wall_b.sum() else -1.0
            if bx < ax - 1e-9 or (abs(bx - ax) <= 1e-9 and by < ay):  # one direction per line, so each gap is met once
                outer.append((bx, by, ax, ay, -wall_side))
            else:
                outer.append((ax, ay, bx, by, wall_side))
    gaps = _window_gaps(outer, band, minx, miny, cell, is_outside, probe) if is_outside else []
    return {"area": round(area, 3), "faces": round(faces, 2), "outside_faces": round(outside_faces, 2),
            "end_faces": round(end_faces, 2), "caps": len(caps), "cell": round(cell, 3),
            "window_gaps": round(sum(g[0] for g in gaps), 2), "window_gap_count": len(gaps),
            "window_gap_area": round(sum(g[0] * g[1] for g in gaps), 3),
            # where each opening is, for the 3D (the wall over and under it): the outer face from
            # end to end, the wall thickness and the way into the wall
            "window_gap_lines": [[round(v, 2) for v in g[2:6]] + [round(g[1], 2), round(g[6], 3), round(g[7], 3)] for g in gaps],
            **({"regions": [{k: round(v, 3) for k, v in part.items()} for part in by_region]} if regions else {})}


GAP_MIN, GAP_MAX = 0.3, 4.0
WALL_THICKNESS_DEFAULT = 0.2


def _wall_depth(band, minx, miny, cell, x, y, ux, uy):
    """Thickness of the wall behind an outer face point, walking inward through wall cells."""
    shape = band.shape
    depth = 0
    for step in range(1, int(1.0 / cell)):
        gx, gy = int((x + ux * step * cell - minx) / cell), int((y + uy * step * cell - miny) / cell)
        if not (0 <= gx < shape[1] and 0 <= gy < shape[0]):
            break
        if band[gy, gx]:
            depth = step
        elif depth:
            break
    return (depth + 1) * cell if depth else WALL_THICKNESS_DEFAULT  # the face line cell is half wall


def _window_gaps(outer, band, minx, miny, cell, is_outside, probe):
    """Openings in the outer walls (windows, balcony sashes): two outer faces on one line whose
    ends stop 0.3-4 m apart with no wall between, the gap lying on the building edge.
    Returns [(length, wall thickness, x0, y0, x1, y1, nx, ny)]: the gap on the outer face and the
    unit step into the wall."""
    found, seen = [], set()
    for i, (ax, ay, bx, by, side) in enumerate(outer):
        length = math.hypot(bx - ax, by - ay)
        ux, uy = (bx - ax) / length, (by - ay) / length
        nx, ny = -uy * side, ux * side  # towards the wall
        t1 = 0.0
        best = None
        for j, (cx, cy, dx, dy, _side) in enumerate(outer):
            if j == i:
                continue
            if abs((cx - ax) * -uy + (cy - ay) * ux) > 0.06 or abs((dx - ax) * -uy + (dy - ay) * ux) > 0.06:
                continue  # not on the same line
            s1, s2 = sorted(((cx - ax) * ux + (cy - ay) * uy, (dx - ax) * ux + (dy - ay) * uy))
            gap = s1 - length
            if GAP_MIN <= gap <= GAP_MAX and (best is None or gap < best[0]):
                best = (gap, j, s1)
        if best is None:
            continue
        gap, j, s1 = best
        key = (min(i, j), max(i, j))
        if key in seen:
            continue
        mx, my = ax + ux * (length + gap / 2), ay + uy * (length + gap / 2)
        if not is_outside(mx - nx * probe, my - ny * probe) or is_outside(mx + nx * probe, my + ny * probe):
            continue  # not on the building edge
        n = max(2, int(gap / cell))
        blocked = 0
        for k in range(1, n):
            px, py = ax + ux * (length + gap * k / n), ay + uy * (length + gap * k / n)
            gx, gy = int((px + nx * 2 * cell - minx) / cell), int((py + ny * 2 * cell - miny) / cell)
            if 0 <= gx < band.shape[1] and 0 <= gy < band.shape[0] and band[gy, gx]:
                blocked += 1
        if blocked > 0.2 * n:
            continue  # a wall runs across: not an opening
        seen.add(key)
        depth_a = _wall_depth(band, minx, miny, cell, bx - ux * 0.1, by - uy * 0.1, nx, ny)
        cx, cy = ax + ux * (s1 + 0.1), ay + uy * (s1 + 0.1)
        depth_b = _wall_depth(band, minx, miny, cell, cx, cy, nx, ny)
        found.append((gap, (depth_a + depth_b) / 2, bx, by, ax + ux * s1, ay + uy * s1, nx, ny))
    return found


def measure_plan(walls, cols, opens, stairs, is_outside=None, above=(), slab_rects=(), holes=()):
    """Takeoff measures of one plan frame. walls/opens/stairs/above: polylines; cols: closed outlines.

    ``above`` are the walls of the floor above drawn on a podium plan; their outlines split the
    plan into tower parts (``regions``: wall section, faces, columns and slab inside each)."""
    regions = outline_regions(_segments_of(above)) if above else []
    ground = TowerGround(_segments_of(above)) if regions else None
    measured = measure_walls(_segments_of(walls), is_outside, regions=regions or None, holes=list(holes) or None, ground=ground)
    if regions:
        _finish_regions(regions, measured["regions"], cols, slab_rects, ground)
    col_area = sum(_polygon_area(c) for c in cols if len(c) >= 3)
    col_perimeter = sum(math.hypot(c[i][0] - c[i - 1][0], c[i][1] - c[i - 1][1]) for c in cols for i in range(len(c)))
    _drop_column_gaps(measured, cols)
    measured.update(
        cols=len(cols), col_area=round(col_area, 3), col_perimeter=round(col_perimeter, 2),
        openings=cluster_areas(_segments_of(opens), margin=0.05, min_area=0.3, max_area=60.0),
        stairs=cluster_areas(_segments_of(stairs), margin=0.4, min_area=4.0, max_area=80.0),
    )
    return measured


def _drop_column_gaps(measured, cols):
    """Take out the "openings" that are a column standing in the wall's line: the wall's outer face
    stops at both its sides."""
    lines = measured.get("window_gap_lines") or []
    kept = []
    for g in lines:
        x, y = (g[0] + g[2]) / 2 + g[5] * g[4] / 2, (g[1] + g[3]) / 2 + g[6] * g[4] / 2
        width = math.hypot(g[2] - g[0], g[3] - g[1])
        column = any(min(p[0] for p in c) - 0.02 <= x <= max(p[0] for p in c) + 0.02 and min(p[1] for p in c) - 0.02 <= y <= max(p[1] for p in c) + 0.02
                     and width <= max(max(p[0] for p in c) - min(p[0] for p in c), max(p[1] for p in c) - min(p[1] for p in c)) + 0.1
                     for c in cols if len(c) >= 3)
        if not column:
            kept.append(g)
    if len(kept) == len(lines):
        return
    widths = [math.hypot(g[2] - g[0], g[3] - g[1]) for g in kept]
    measured.update(window_gap_lines=kept, window_gaps=round(sum(widths), 2), window_gap_count=len(kept),
                    window_gap_area=round(sum(w * g[4] for w, g in zip(widths, kept)), 3))


def _around(points):
    return sum(math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]) for i in range(len(points)))


def _finish_regions(polygons, parts, cols, slab_rects, ground=None):
    """Columns and slab of each region polygon, added to the wall measures of that region. A column
    standing at the outline holds the tower up: it is the tower's (REGION_REACH), told apart as
    ``near`` for a tower that has a basement plan of its own."""
    owner = [region_at(polygons, *_centre(c)) if len(c) >= 3 and (ground is None or ground.meets(*_centre(c), REGION_REACH)) else None for c in cols]
    for index, (polygon, part) in enumerate(zip(polygons, parts)):
        inside = [c for c, region in zip(cols, owner) if region == index]
        near = [c for c in inside if not _inside_convex(polygon, *_centre(c))]
        part.update(polygon=[[round(x, 2), round(y, 2)] for x, y in polygon], hull_area=round(_polygon_area(polygon), 1),
                    col_area=round(sum(_polygon_area(c) for c in inside), 3), col_perimeter=round(sum(map(_around, inside)), 2),
                    slab_area=round(area_within(slab_rects, polygon), 1))
        if near:
            part["near"] = {"col_area": round(sum(_polygon_area(c) for c in near), 3), "col_perimeter": round(sum(map(_around, near)), 2)}
    return parts


def measure_regions(walls, cols, slab_rects, polygons, holes=(), above=()):
    """Region measures of a podium plan for outlines found another way (where the 3D layout set
    each tower on the deck) when the plan draws no walls of the floor above. Same fields as the
    ``regions`` of measure_plan, one per polygon, in the given order. ``above``: the lines of the
    towers' walls over them (TowerGround)."""
    polygons = [list(p) for p in polygons if len(p) >= 3]
    if not polygons:
        return []
    ground = TowerGround(above) if len(above) else None
    measured = measure_walls(_segments_of(walls), None, regions=polygons, holes=list(holes) or None, ground=ground)
    return _finish_regions(polygons, measured.get("regions") or [], cols, slab_rects, ground)


# ── rows by the floor rule ─────────────────────────────────────────────────

SLAB_THICKNESS = 0.21      # assumed; slab schedules are rarely readable from the plans
BEAM_DEPTH_DEFAULT = 0.6   # beams whose schedule gives no depth ("180 X 건축치수", unlabelled runs)
# a beam-framed plan labels nearly all its beam runs (unmarked ≤ about 20 % on the check projects);
# past half unmarked, the "beam" lines are a wall-type floor's dashed walls below and slab edges
UNLABELLED_BEAM_SHARE_MAX = 0.5
WINDOW_HEIGHT = 1.8        # assumed opening height; the wall above and below an outer opening is concrete
ROOF_PARAPET_H = 1.2       # m: the roof's parapet where the roof sheet draws no wall on the roof edge (건축법 난간 1.2m)
ROOF_PARAPET_T = 0.15      # m thick
ROOF_PARAPET_CLEAR = 0.5   # m: a wall of the storey above this near the edge stands there instead
# stairs per m² of the stair found in plan: the hull of the tread lines, so the flights only. Per m²
# of flights: 150 mm waist on the slope (0.18) plus 178 x 260 mm steps (0.09), the landings about
# half the flights again (0.09) → 0.35 m³; soffits on the slope, risers, landings and string sides
# → 2.6 m² of forms (the 경성빌라 hand takeoff: 4.7 m³ and 33 m² per floor for 12.5 m² of flights)
STAIR_CONCRETE_PER_M2 = 0.35
STAIR_FORM_PER_M2 = 2.6
STAIR_STOREY_M = 2.8  # a typical storey when a building has none above ground


def typical_storey(levels):
    """The storey height most floors above ground share (the one the stair rates above are for)."""
    heights = Counter(round(float(l.get("height") or 0), 2) for l in levels
                      if _storey_kind(l.get("key") or "") == "ground" and float(l.get("height") or 0) > 0)
    return heights.most_common(1)[0][0] if heights else STAIR_STOREY_M


def stair_climb(height, typical=STAIR_STOREY_M):
    """How many typical storeys of stair one storey climbs: flights and steps grow with the rise
    (a 6.9 m parking floor under 2.8 m floors has about two and a half storeys of stair in the
    same stairwell)."""
    if not height or not typical:
        return 1.0
    return min(max(float(height) / float(typical), 0.75), 3.0)


def _climb_note(height, climb):
    return f" (층고 {float(height):g}m라 {climb:.1f}배)" if abs(climb - 1.0) >= 0.1 else ""


FORM_KEYS = ("al_vertical", "al_horizontal", "gang", "euro", "plywood", "stair")
FORM_LABELS = {"al_vertical": "AL폼 수직", "al_horizontal": "AL폼 수평", "gang": "갱폼", "euro": "유로폼", "plywood": "합판",
               "stair": "계단"}
CONCRETE_KEYS = ("foundation", "wall", "column", "beam", "slab", "stair")
# parts of the formwork shown apart; each is already counted in one of the FORM_KEYS kinds
FORM_PARTS = ("beam_side", "beam_bottom")
FORM_PART_LABELS = {"beam_side": "보 옆면", "beam_bottom": "보 밑면"}
CONCRETE_LABELS = {"foundation": "기초", "wall": "벽", "column": "기둥", "beam": "보", "slab": "슬래브", "stair": "계단"}
FOUNDATION_DEFAULT_M = {"tower": 1.0, "parking": 0.6, "small": 0.6}  # assumed until the drawing or a person gives it
SMALL_BUILDING = (3, 600.0)  # storeys, m²: a building of its own this small, without a basement, stands on no tower's mat


def small_building(levels, area):
    """A shop, an office or a guard house by its size: a few storeys above ground, nothing below."""
    storeys = [level.get("key") or "" for level in levels or ()]
    return (0 < sum(key.isdigit() for key in storeys) <= SMALL_BUILDING[0] and (area or 0) <= SMALL_BUILDING[1]
            and not any(key.startswith("B") for key in storeys))


def _size(text):
    """(b, h) in metres from a schedule size "500 X 1,300"; h is None for "180 X 건축치수"."""
    numbers = [int(v.replace(",", "")) for v in re.findall(r"\d[\d,]*", str(text or ""))]
    numbers = [v for v in numbers if 50 <= v <= 5000]
    if len(numbers) >= 2:
        b, h = sorted(numbers[:2])
        return b / 1000.0, h / 1000.0
    if len(numbers) == 1:
        return numbers[0] / 1000.0, None
    return None, None


def _schedule_sizes(links, levels=None, spec_rows=None):
    """{(category, mark): (b, h)} from the CAD schedule rows linked to each mark. With ``levels``
    the schedule entry of that level comes first ("-1G1" 400×600 on the B1 plan, "1G1" 500×900 on
    the ground floor); ``spec_rows`` (a dict) gets the rows index each size came from."""
    sizes = {}
    rows = (links or {}).get("schedule_rows") or []
    wanted = set(levels or [])
    for item in (links or {}).get("marks") or []:
        specs = item.get("specs") or []
        if wanted:
            specs = sorted(specs, key=lambda spec: 0 if wanted & set(spec.get("levels") or []) else 1)
        for spec in specs:
            index = spec.get("rows")
            table = rows[index] if isinstance(index, int) and 0 <= index < len(rows) else []
            for row in table:
                b, h = _size((row.get("values") or {}).get("size"))
                if b:
                    sizes[(item.get("category"), item.get("mark"))] = (b, h)
                    if spec_rows is not None:
                        spec_rows[(item.get("category"), item.get("mark"))] = index
                    break
            if (item.get("category"), item.get("mark")) in sizes:
                break
    return sizes


def level_aliases(links, building, level):
    """The schedule levels a plan level stands for: a parking deck with no floor above ground
    calls its roof "R", its schedules call that slab the ground floor ("1G1")."""
    if not level:
        return []
    names = [level]
    if level == "R":
        plans = [p for p in (links or {}).get("plans") or [] if p.get("kind") == "floor_plan"
                 and p.get("section") and p["section"] in (building or "")]  # unnamed frames belong to no one
        if plans and not any(str(l).isdigit() and int(l) >= 1 for p in plans for l in p.get("levels") or []):
            names.append("1")
    return names


def sheet_plans(links, building, sheet, level=None):
    """Indexes of member_links plans drawn on one sheet of one building. Some sets give two
    frames one number ("101동 지하1층" and "101동 지상1층" both S02-002): with ``level`` (a level
    key) only the frames naming that level are kept when any does."""
    plans = (links or {}).get("plans") or []
    wanted = {i for i, p in enumerate(plans) if p.get("drawing_number") == sheet and p.get("kind") == "floor_plan"
              and (p.get("section") or "") in (building or "")}
    if level and len(wanted) > 1:
        named = {i for i in wanted if level in (plans[i].get("levels") or [])}
        if named:
            return named
    return wanted


PODIUM = "podium"


def _mark_sections(links, item):
    """Sections ("101동", "지하주차장") of the schedule sheets that define a mark."""
    plans = (links or {}).get("plans") or []
    found = set()
    for ref in (item.get("definitions") or []) + (item.get("specs") or []):
        index = ref.get("plan")
        if isinstance(index, int) and 0 <= index < len(plans) and plans[index].get("section"):
            found.add(plans[index]["section"])
    return found


def beam_owner(links, item, towers):
    """The tower whose own schedules alone define a beam or column mark ("B201" in 102동 보 일람표), else None:
    the podium's, or shared. A tower plan drawn as an enlarged podium plan carries the podium's
    beams too, and the podium plan carries the towers' beams inside their outlines."""
    named = _mark_sections(links, item)
    owners = {tower for tower in towers if any(section in tower for section in named)}
    if len(owners) == 1 and all(any(section in tower for tower in owners) for section in named):
        return next(iter(owners))
    return None


def podium_owners(links, towers):
    """True when some tower has beam marks of its own (its schedules are its own sheets)."""
    return bool(towers) and any(item.get("category") == "beams" and beam_owner(links, item, towers)
                                for item in (links or {}).get("marks") or [])


def plans_share_marks(links, own, deck):
    """True when a tower's plan and the deck's plan of one level leave each other's members out: the
    drawings refer to each other ("아파트 영역은 아파트 구조 평면도 참조"), so a beam mark counted on
    one is a copy on the other (quantity_member_links ``reference_copies``) and the tower's plan
    counts beams of its own. ``own`` and ``deck``: (building, sheet, level)."""
    mine, theirs = sheet_plans(links, *own), sheet_plans(links, *deck)
    if not mine or not theirs or mine & theirs:
        return False
    counted = crossed = False
    for item in (links or {}).get("marks") or []:
        if item.get("category") != "beams":
            continue
        on = {o.get("plan") for o in item.get("occurrences") or [] if (o.get("measured") or {}).get("widths")}
        copies = {c.get("plan") for c in item.get("reference_copies") or []}
        counted = counted or bool(on & mine)
        crossed = crossed or bool(on & mine and copies & theirs) or bool(on & theirs and copies & mine)
    return counted and crossed


def _keep_for(links, owner, towers):
    if owner == PODIUM:
        return lambda item: beam_owner(links, item, towers) is None
    if owner:
        return lambda item: beam_owner(links, item, towers) == owner
    return None


def column_members(links, source):
    """Columns (and the rest) of a storey's own plan: ``source`` is the row's "columns_from"
    ({building, sheet, level, owner, towers}); a tower's enlarged basement plan also draws the
    podium's columns, which belong to the podium rows. With "sheets" the columns come from those
    sheets of the same level instead (a 주심도 set labelling the columns the framing plan leaves out)."""
    if not links or not source or not source.get("sheet"):
        return None
    keep = _keep_for(links, source.get("owner"), source.get("towers") or [])
    if source.get("sheets"):
        found = [_link_members(links, source.get("building"), sheet, source.get("level"), keep=keep)
                 for sheet in source["sheets"]]
        found = [f for f in found if f]
        if not found:
            return None
        return {"beams": [], "columns": [c for f in found for c in f["columns"]], "left_out_unlabelled_m": 0.0}
    return _link_members(links, source.get("building"), source["sheet"], source.get("level"), keep=keep)


DETAIL_TITLE = re.compile(r"상세|부분|확대|DETAIL|ENLARGED", re.I)


def column_layout_sheets(links, building, sheet, level, on=None):
    """Other sheets of the same level and section that label columns, for a storey whose own plan
    labels none ("지하1층 주심도" beside "지하1층 구조평면도"): the whole-floor sheet, or its enlarged
    parts together, whichever labels more. ``on``: sheets of that level instead ("FDN": the
    foundation sheet under the lowest storey, "주심도 및 기초평면도")."""
    plans = (links or {}).get("plans") or []
    own = sheet_plans(links, building, sheet, level)
    if not own or not level:
        return None
    sections = {plans[i].get("section") for i in own}
    counts = defaultdict(int)
    for item in (links or {}).get("marks") or []:
        if item.get("category") != "columns":
            continue
        for occurrence in item.get("occurrences") or []:
            index = occurrence.get("plan")
            if (isinstance(index, int) and 0 <= index < len(plans) and index not in own
                    and plans[index].get("kind") == "floor_plan" and (on or level) in (plans[index].get("levels") or [])
                    and plans[index].get("section") in sections and plans[index].get("drawing_number")):
                counts[index] += int(occurrence.get("count") or 0)
    counts = {i: n for i, n in counts.items() if not _other_structure(plans[i].get("drawing_title"))
              or _names_building(plans[i])}
    if not counts:
        return None
    groups = defaultdict(dict)
    for index, count in counts.items():
        detail = bool(DETAIL_TITLE.search(str(plans[index].get("drawing_title") or "")))
        number = plans[index]["drawing_number"]
        groups[detail][number] = groups[detail].get(number, 0) + count
    whole, parts = groups.get(False), groups.get(True)
    if whole and (not parts or sum(whole.values()) >= WHOLE_SHEET_SHARE * sum(parts.values())):
        return sorted(whole)  # the enlarged parts overlap at their edges: the whole floor counts each column once
    return sorted(parts or whole)


WHOLE_SHEET_SHARE = 0.6
PLAN_WORDS = re.compile(r"\d+동|지하주차장|주차장|지하|지상|\d+|층|~|구조|평면도|평면|바닥|주심도|상세|기초|지붕|옥탑|부분|확대"
                        r"|[-_.,()\[\]·:]|\s+")


def _names_building(plan):
    """True when the sheet's title gives the very building of its section ("301동 상가 주심도")."""
    section = str(plan.get("section") or "")
    return bool(re.fullmatch(r"\d{2,4}동", section)) and section in re.sub(r"\s+", "", str(plan.get("drawing_title") or ""))


def _other_structure(title):
    """True when a sheet's title names something beyond a building, level and plan kind
    ("주출입문주 주심도": the entrance gate's columns, not the deck's)."""
    return bool(PLAN_WORDS.sub("", str(title or "")))


def beam_members(links, source):
    """Beams and columns of the plan a takeoff row reads its beams from: ``source`` is the row's
    "beams_from" ({building, sheet, level, share, owner, towers}); rebar reads the same."""
    if not links or not source or not source.get("sheet"):
        return None
    keep = _keep_for(links, source.get("owner"), source.get("towers") or [])
    members = _link_members(links, source.get("building"), source["sheet"], source.get("level"), keep=keep,
                            copies=bool(source.get("split")))
    share = float(source.get("share", 1.0))
    if members and share < 1.0:
        members = dict(members, beams=[dict(b, length=b["length"] * share) for b in members["beams"]])
    return members


def _link_members(links, building, sheet, level=None, keep=None, copies=False):
    """Beams and columns placed on one plan sheet of one building, from member_links. With
    ``keep`` only the beam marks it accepts count, and the unmarked lines by the same share; with
    ``copies`` the plan also draws beams another plan counts, and the unmarked lines are shared so."""
    plans = (links or {}).get("plans") or []
    wanted = sheet_plans(links, building, sheet, level)
    if not wanted:
        return None
    spec_rows = {}
    sizes = _schedule_sizes(links, level_aliases(links, building, level), spec_rows)
    # a plan whose "beam" lines are mostly unmarked is a wall-type floor: its dashed walls below and
    # slab edges are no beams, and a marked run there without a schedule depth (a lintel or link
    # beam label, "LB0") is measured along those same lines (a beam-framed floor marks nearly
    # every run)
    wall_type = set()
    for index in wanted:
        family = (plans[index].get("geometry") or {}).get("beams") or {}
        measured = float(family.get("measured_mm") or 0)
        if measured and float((family.get("unlabelled") or {}).get("length_mm") or 0) > UNLABELLED_BEAM_SHARE_MAX * measured:
            wall_type.add(index)
    beams, columns = [], []
    left_out = 0.0
    kept_mm = dropped_mm = 0.0
    for item in links.get("marks") or []:
        category, mark = item.get("category"), item.get("mark")
        accepted = keep is None or category not in ("beams", "columns") or keep(item)
        if copies and category == "beams":
            dropped_mm += sum(sum(((c.get("measured") or {}).get("widths") or {}).values())
                              for c in item.get("reference_copies") or [] if c.get("plan") in wanted)
        for occurrence in item.get("occurrences") or []:
            if occurrence.get("plan") not in wanted:
                continue
            if not accepted:
                if category != "beams":
                    continue
                dropped_mm += sum(((occurrence.get("measured") or {}).get("widths") or {}).values())
                continue
            if category == "beams":
                kept_mm += sum(((occurrence.get("measured") or {}).get("widths") or {}).values())
                measured = occurrence.get("measured") or {}
                b, h = sizes.get((category, mark), (None, None))
                for width, length in (measured.get("widths") or {}).items():
                    if h is None and occurrence.get("plan") in wall_type:
                        left_out += length / 1000.0
                        continue
                    beams.append({"mark": mark, "length": length / 1000.0, "b": b or int(width) / 1000.0, "h": h,
                                  "rows": spec_rows.get((category, mark))})
            elif category == "columns":
                b, h = sizes.get((category, mark), (None, None))
                if b and h:
                    columns.append({"mark": mark, "count": occurrence.get("count") or 0, "b": b, "h": h})
    share = 1.0 if (keep is None and not copies) or not (kept_mm + dropped_mm) else kept_mm / (kept_mm + dropped_mm)
    for index in wanted:
        unlabelled = ((plans[index].get("geometry") or {}).get("beams") or {}).get("unlabelled") or {}
        if index in wall_type:
            left_out += float(unlabelled.get("length_mm") or 0) / 1000.0
            continue
        for width, length in (unlabelled.get("widths") or {}).items():
            if share > 0:
                beams.append({"mark": None, "length": share * length / 1000.0, "b": int(width) / 1000.0, "h": None})
    return {"beams": beams, "columns": columns, "left_out_unlabelled_m": round(left_out, 1)}


def rect_outline(rects, eps=0.02):
    """The parts of the rectangles' edges no other rectangle shares (the slab's outline):
    [(x0, y0, x1, y1)]. The 3D draws the slab sides and the parapets on the same pieces."""
    out = []
    for i, r in enumerate(rects or []):
        sides = ((r[1], (r[0], r[2]), "y", 3), (r[3], (r[0], r[2]), "y", 1),
                 (r[0], (r[1], r[3]), "x", 2), (r[2], (r[1], r[3]), "x", 0))
        for at, span, axis, other in sides:
            parts = [list(span)]
            for j, q in enumerate(rects):
                if j == i or abs(q[other] - at) > eps:
                    continue
                c0, c1 = (q[0], q[2]) if axis == "y" else (q[1], q[3])
                kept = []
                for p0, p1 in parts:
                    if c1 <= p0 + eps or c0 >= p1 - eps:
                        kept.append([p0, p1])
                        continue
                    if c0 > p0 + eps:
                        kept.append([p0, c0])
                    if c1 < p1 - eps:
                        kept.append([c1, p1])
                parts = kept
            for p0, p1 in parts:
                if p1 - p0 > eps:
                    out.append((p0, at, p1, at) if axis == "y" else (at, p0, at, p1))
    return out


def _segment_distance(px, py, line):
    dx, dy = line[2] - line[0], line[3] - line[1]
    length2 = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((px - line[0]) * dx + (py - line[1]) * dy) / length2)) if length2 else 0.0
    return math.hypot(px - (line[0] + dx * t), py - (line[1] + dy * t))


def outer_outline(rects, reach=25.0):
    """The outline pieces that face the open air: from the middle of the piece, outward, no slab
    rectangle within ``reach`` m (a light well, a court or a recess faces the slab again)."""
    rects = rects or []

    def inside(x, y):
        return any(r[0] - 1e-6 <= x <= r[2] + 1e-6 and r[1] - 1e-6 <= y <= r[3] + 1e-6 for r in rects)
    out = []
    for x0, y0, x1, y1 in rect_outline(rects):
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        if y0 == y1:  # horizontal piece: outward is the side with no rectangle right next to it
            nx, ny = 0.0, (1.0 if inside(mx, my - 0.05) else -1.0)
        else:
            nx, ny = (1.0 if inside(mx - 0.05, my) else -1.0), 0.0
        if not any(inside(mx + nx * d, my + ny * d) for d in (0.3 + 0.5 * k for k in range(int(reach / 0.5)))):
            out.append((x0, y0, x1, y1, nx, ny))
    return out


def roof_edge_free(plan, above_plan):
    """m of a roof slab's outer edge (the plan's slab outline facing the open air) with no wall of
    the storey above standing on it: where the parapet runs."""
    walls = [w[:4] for w in (above_plan or {}).get("walls") or [] if len(w) >= 4]
    clear = ROOF_PARAPET_CLEAR
    total = 0.0
    for x0, y0, x1, y1, _nx, _ny in outer_outline(plan.get("slab") or []):
        length = math.hypot(x1 - x0, y1 - y0)
        near = [w for w in walls if min(w[0], w[2]) - clear <= max(x0, x1) and max(w[0], w[2]) + clear >= min(x0, x1)
                and min(w[1], w[3]) - clear <= max(y0, y1) and max(w[1], w[3]) + clear >= min(y0, y1)]
        n = max(1, round(length / 0.25))
        free = 0
        for k in range(n):
            t = (k + 0.5) / n
            px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            if not any(_segment_distance(px, py, w) < clear for w in near):
                free += 1
        total += length * free / n
    return total


def _net_slab(plan):
    """Closed slab area of a plan less its openings and stair halls, or None when the outline is open."""
    if not plan or plan.get("slab_approximate") or not plan.get("slab_area"):
        return None
    measure = plan.get("measure") or {}
    return max(float(plan["slab_area"]) - sum(measure.get("openings") or []) - sum(measure.get("stairs") or []), 0.0)


def _round(values, digits):
    return {k: round(v, digits) for k, v in values.items()}


def _storey_kind(key):
    if key.startswith("B"):
        return "basement"
    if key in ("R", "PH", "PHR"):
        return "roof"
    return "ground"


def _plan_at(building, level):
    plans = building.get("plans") or []
    index = (level or {}).get("plan")
    return plans[index] if isinstance(index, int) and 0 <= index < len(plans) else None


OWN_BASEMENT_RATIO = 2.0  # a tower basement plan up to twice its ground floor is the tower's own, not the deck enlarged


def own_basement(building, level, host_level=None):
    """True when a tower draws this basement level on a plan of its own size (its core and walls),
    not as an enlargement of the parking deck: the tower row keeps that plan; the deck plan only
    gives up what it draws inside the tower's outline."""
    plan = _plan_at(building, level)
    if not plan or (host_level and level.get("sheet") and level.get("sheet") == host_level.get("sheet")):
        return False
    levels = building.get("levels") or []
    ground = next((l for l in levels if l.get("key") == "1"), None) or next((l for l in levels if (l.get("key") or "").isdigit()), None)
    ground_plan = _plan_at(building, ground)
    own, footprint = float(plan.get("hull_area") or 0), float((ground_plan or {}).get("hull_area") or 0)
    return bool(own and footprint) and own <= OWN_BASEMENT_RATIO * footprint


def _takes_deck_part(building, key, host_level):
    """True when a tower's basement row is the part of the deck's plan inside its outline."""
    level = next((l for l in (building or {}).get("levels") or [] if l.get("key") == key), None)
    return bool(level) and not own_basement(building, level, host_level)


def _taken(regions):
    """(walls and columns ㎡, faces m, columns ㎡) the towers' parts take out of a deck plan's measures.
    ``regions``: (region, whether the tower's row counts that part). Columns beside the outline of a
    tower that keeps its own plan stay with the deck, where they are drawn."""
    area = faces = columns = 0.0
    for region, counted in regions:
        near = {} if counted else region.get("near") or {}
        cols = float(region.get("col_area") or 0) - float(near.get("col_area") or 0)
        area += float(region.get("area") or 0) + cols
        faces += float(region.get("faces") or 0) + float(region.get("col_perimeter") or 0) - float(near.get("col_perimeter") or 0)
        columns += cols
    return area, faces, columns


def tower_regions(buildings):
    """(podium building, {tower name: region index}): the tower outlines drawn on the podium's
    basement plans matched to the towers by outline area (each tower's ground-floor plan)."""
    host = sample = None
    for building in buildings:
        if any((l.get("key") or "").isdigit() for l in building.get("levels") or []):
            continue  # a podium has basement levels and a roof only
        for plan in building.get("plans") or []:
            regions = (plan.get("measure") or {}).get("regions")
            if regions:
                host, sample = building, regions
                break
        if host:
            break
    if not host:
        return None, {}
    if any(region.get("name") for region in sample):
        # outlines placed from the 3D layout carry their tower's name: no guessing by area
        return host.get("name"), {region["name"]: i for i, region in enumerate(sample) if region.get("name")}
    towers = []
    for building in buildings:
        levels = building.get("levels") or []
        if building is host or not any((l.get("key") or "").startswith("B") for l in levels):
            continue
        ground = next((l for l in levels if l.get("key") == "1"), None) or next((l for l in levels if (l.get("key") or "").isdigit()), None)
        plan = _plan_at(building, ground)
        if plan and plan.get("hull_area"):
            towers.append((building.get("name"), float(plan["hull_area"])))
    pairs = sorted((abs(math.log(float(region["hull_area"]) / hull)), name, i)
                   for name, hull in towers for i, region in enumerate(sample) if region.get("hull_area"))
    match, used = {}, set()
    for score, name, i in pairs:
        if score <= math.log(1.6) and name not in match and i not in used:
            match[name] = i
            used.add(i)
    return host.get("name"), match


def _ground_slab(building):
    """Closed slab area of a tower's lowest above-ground plan: caps the slab of its podium part."""
    levels = building.get("levels") or []
    ground = next((l for l in levels if l.get("key") == "1"), None) or next((l for l in levels if (l.get("key") or "").isdigit()), None)
    plan = _plan_at(building, ground)
    return _net_slab(plan) if plan else None


def _level_prefix(key):
    """Mark prefix of a level in slab schedules: B1 → "-1", R → "R", 3 → "3"."""
    if key.startswith("B") and key[1:].isdigit():
        return "-" + key[1:]
    return key if key in ("R", "PH") or key.isdigit() else ""


STAIR_SLAB_MARK = re.compile(r"^-?\d{0,2}SS\d")  # stair slabs: the stairs are counted apart
# one slab mark per panel; apartment and parking deck panels run about 10–25 m². A plan labelling
# fewer panels than its slab holds (a typical floor marking only its lift hall, the rooms on the
# unit plans) leaves the rest at the fallback thickness
SLAB_PANEL_M2 = 20.0


def slabs_above(building, links, slab_mm):
    """{storey key: m} of the structural slab over each storey above the ground, where its marks or
    the slab notes give it (the architectural walls stop under it); marks no schedule lists count
    at ``slab_mm``."""
    from .quantity_member_links import own_links
    if not links:
        return {}
    links = own_links(links, building)
    default = (links.get("slab_thickness") or {}).get("default")
    levels, plans, out = building.get("levels") or [], building.get("plans") or [], {}
    for level, above in zip(levels, levels[1:]):
        if _storey_kind(level.get("key") or "") == "basement":
            continue  # under a tower the deck's slab may lie over it
        plan = plans[above["plan"]] if isinstance(above.get("plan"), int) and above["plan"] < len(plans) else {}
        found = slab_thickness_for(links, building.get("name"), above.get("sheet"), above.get("key"), default or slab_mm,
                                   _net_slab(plan) or float(plan.get("slab_area") or 0))
        if found or default:
            out[level["key"]] = found[0] if found else default / 1000.0
    return out


def slab_thickness_for(links, building, sheet, level_key, fallback_mm=None, slab_area=None):
    """(thickness m, note) of the slab drawn on one plan: the slab marks placed on it looked up in
    the slab schedules (plain or with the level prefix, "S2" on B1 → "-1S2"), weighted by count.
    A parking deck's roof ("R" on its plans) is the ground floor slab of its schedules ("1S1").
    Stair slabs do not count; marks the schedules do not list count at ``fallback_mm`` (the
    notes' default or the assumed thickness), so one listed mark does not set a whole floor, and
    so do the panels a plan of ``slab_area`` m² leaves unlabelled (SLAB_PANEL_M2 each)."""
    table = ((links or {}).get("slab_thickness") or {}).get("marks") or {}
    if not table:
        return None
    wanted = sheet_plans(links, building, sheet, level_key)
    prefixes = [p for p in (_level_prefix(level) for level in reversed(level_aliases(links, building, level_key or ""))) if p]
    found, unlabelled = [], None
    for item in links.get("marks") or []:
        if item.get("category") != "slabs":
            continue
        mark = str(item.get("mark") or "").upper()
        if STAIR_SLAB_MARK.match(mark):
            continue
        named = mark if mark in table else next((p + mark for p in prefixes if p + mark in table), None)
        count = sum(o.get("count") or 0 for o in item.get("occurrences") or [] if o.get("plan") in wanted)
        if count and (named or fallback_mm):
            found.append((named, table[named] if named else fallback_mm, count))
        if named and any(d.get("plan") in wanted for d in item.get("unlabelled_default_plans") or []):
            unlabelled = named  # "미표기 슬래브 : S1" on this plan, "RS1" in the roof schedule
    if not any(named for named, _mm, _c in found) and not unlabelled:
        return None
    labelled = sum(c for _m, _mm, c in found)
    if (unlabelled or fallback_mm) and slab_area and labelled < float(slab_area) / SLAB_PANEL_M2:
        found.append((unlabelled, table[unlabelled] if unlabelled else fallback_mm, float(slab_area) / SLAB_PANEL_M2 - labelled))
    total = sum(c for _m, _mm, c in found)
    thickness = sum(mm * c for _m, mm, c in found) / total / 1000.0
    note = "슬래브 두께 {:.0f}mm (일람표 {}".format(thickness * 1000, "·".join(sorted({m for m, _mm, _c in found if m})))
    if any(not m for m, _mm, _c in found):
        note += ", 일람표에 없는 슬래브는 {:.0f}mm".format(fallback_mm)
    return round(thickness, 3), note + ")"


DECK_RISE_MIN_SHARE = 0.25  # of a tower's basement walls cut from the deck, its own plan raises at least this


def _deck_height_walls(plan, region, height, t):
    """(area, faces, height m, rising area) of the walls a tower's basement cut from the deck plan
    leaves at the deck's height: only the walls its own plan draws on up under its ground floor
    (``plan["rise"]``, from quantity_site) reach that floor; the rest stop at the deck roof, where
    the deck stops under the tower. None when the plan gives no such walls, or so few of the
    region's (under DECK_RISE_MIN_SHARE) that it is no basement plan of the tower's own: then
    which walls go on up is not drawn, and all keep the tower's storey height."""
    rise = (plan or {}).get("rise") or {}
    start = float(rise.get("from") or 0)
    if not rise.get("walls") or not 1.5 <= start <= height - 0.3:
        return None
    measured = measure_walls(_segments_of([[[w[0], w[1]], [w[2], w[3]]] for w in rise["walls"]]))
    up_area, up_faces = float(measured.get("area") or 0), float(measured.get("faces") or 0)
    area = float(region.get("area") or 0) - up_area
    faces = float(region.get("faces") or 0) - up_faces
    if up_area < DECK_RISE_MIN_SHARE * float(region.get("area") or 0) or area < 0.5:
        return None
    return area, max(faces, 0.0), max(start - t, 0.0), up_area


def _region(plan, index):
    regions = ((plan or {}).get("measure") or {}).get("regions") or []
    return regions[index] if index is not None and 0 <= index < len(regions) else None


def foundation_specs(links, building, kind=None):
    """(thickness m or None, rebar text or None) read from the foundation plan of a building.
    A plan noting several mat thicknesses ("MAT THK :1000mm", "MAT THK :1500mm") under a podium
    gives the towers (``kind`` "tower") the thickest and the parking deck the thinnest."""
    thickness = rebar = None
    found_all = []
    for plan in (links or {}).get("plans") or []:
        if "FDN" not in (plan.get("levels") or []) or not ((plan.get("section") or "") in (building or "") or
                                                            (building or "") in (plan.get("section") or "")):
            continue
        for spec in plan.get("specs") or []:
            text = str(spec.get("text") or "")
            if spec.get("kind") == "thickness":
                found = re.search(r"THK\.?\s*[:=]?\s*(\d{3,4})|T\s*=\s*(\d{3,4})", text, re.I)
                value = None
                if found:
                    value = int(found.group(1) or found.group(2)) / 1000.0
                else:  # a mat mark carrying its thickness: "101MAT_1.0"
                    found = re.search(r"MAT[_\-\s]?(\d\.\d{1,2})(?![\d.])", text, re.I)
                    if found and 0.3 <= float(found.group(1)) <= 5.0:
                        value = float(found.group(1))
                if value and value not in found_all:
                    found_all.append(value)
                    if thickness is None:
                        thickness = value
            if spec.get("kind") == "rebar" and rebar is None and re.search(r"T\s*[/&,]\s*B|EW", text, re.I) \
                    and not re.search(r"보강|추가|ADD", text, re.I):
                rebar = text
    if rebar is None:
        rebar = _top_and_bottom(links, building)
    if len(found_all) > 1 and kind in ("tower", "parking"):
        thickness = max(found_all) if kind == "tower" else min(found_all)
    return thickness, rebar


def _all_mat_thicknesses(links, building):
    found = []
    for plan in (links or {}).get("plans") or []:
        if "FDN" not in (plan.get("levels") or []) or not ((plan.get("section") or "") in (building or "") or
                                                            (building or "") in (plan.get("section") or "")):
            continue
        for spec in plan.get("specs") or []:
            hit = re.search(r"THK\.?\s*[:=]?\s*(\d{3,4})|T\s*=\s*(\d{3,4})", str(spec.get("text") or ""), re.I)
            if spec.get("kind") == "thickness" and hit:
                found.append(int(hit.group(1) or hit.group(2)) / 1000.0)
    return found


_SPACED_BAR = re.compile(r"[A-Z]{0,3}D\d{2}\s*@\s*\d{2,4}", re.I)


def _top_and_bottom(links, building):
    """A mat's bars noted apart on its plan ("UHD22@300(상부근)", "UHD22@300(하부근)"): the most
    noted of each, as one text "UHD22@300(상부근) + UHD22@300(하부근)"; local strengthening
    (보강근) is not the mat's run."""
    tops, bottoms = Counter(), Counter()
    for plan in (links or {}).get("plans") or []:
        if "FDN" not in (plan.get("levels") or []) or not ((plan.get("section") or "") in (building or "") or
                                                            (building or "") in (plan.get("section") or "")):
            continue
        for spec in plan.get("specs") or []:
            text = str(spec.get("text") or "")
            found = _SPACED_BAR.search(text)
            if spec.get("kind") != "rebar" or not found or re.search(r"보강|추가|ADD", text, re.I):
                continue
            bar = re.sub(r"\s+", "", found.group(0)).upper()
            if re.search(r"상부|상단|TOP", text, re.I):
                tops[bar] += int(spec.get("count") or 1)
            elif re.search(r"하부|하단|BOT", text, re.I):
                bottoms[bar] += int(spec.get("count") or 1)
    if not tops or not bottoms:
        return None
    return f"{tops.most_common(1)[0][0]}(상부근) + {bottoms.most_common(1)[0][0]}(하부근)"


# ── foundation schedule rows: isolated footings, mats, wall footings ──

BAR_KEYS = ("top_bar", "bottom_bar", "extra_bar", "dist_bar", "rebar")
WALL_T_DEFAULT = 0.3  # m, the wall standing on a wall footing when the plan gives no thickness


def _value_m(values, *keys):
    """The first millimetre value among ``keys`` of a schedule row ("2,000", "B=1200"), in metres."""
    for key in keys:
        found = re.search(r"\d+(?:\.\d+)?", str((values or {}).get(key) or "").replace(",", ""))
        if found and 50 <= float(found.group()) <= 10000:
            return float(found.group()) / 1000.0
    return None


def bar_texts(values):
    """{column key: text} of the bar columns of a foundation schedule row that name a bar."""
    return {k: str(v) for k, v in (values or {}).items()
            if isinstance(k, str) and k.startswith(BAR_KEYS) and re.search(r"D\d{2}", str(v or ""), re.I)}


def footing_kind(mark, values):
    """"isolated" (Lx × Ly), "wall" (a WF mark with a width and a depth), "mat" (MAT / MF / FS:
    a mat or a foundation slab) or None."""
    if _value_m(values, "length_x") and _value_m(values, "length_y"):
        return "isolated"
    key = str(mark or "").upper()
    if key.startswith("WF"):
        b, h = _size((values or {}).get("size"))
        width = _value_m(values, "width", "length_x") or b
        depth = _value_m(values, "depth", "thickness") or h
        return "wall" if width and depth else None
    if "MAT" in key or key.startswith(("MF", "FS")):
        return "mat"
    return None


def _foundation_marks(links):
    """[(mark item, first schedule row values, schedule area)] of the foundation marks with a schedule row."""
    pool = (links or {}).get("schedule_rows") or []
    plans = (links or {}).get("plans") or []
    out, seen = [], set()
    for item in (links or {}).get("marks") or []:
        if item.get("category") != "foundations" or item.get("mark") in seen:
            continue
        for spec in item.get("specs") or []:
            index = spec.get("rows")
            rows = pool[index] if isinstance(index, int) and 0 <= index < len(pool) else []
            if rows:
                where = spec.get("plan")
                area = plans[where].get("area") if isinstance(where, int) and 0 <= where < len(plans) else None
                out.append((item, rows[0].get("values") or {}, area))
                seen.add(item.get("mark"))
                break
    return out


def _foundation_plans(links, building):
    plans = (links or {}).get("plans") or []
    return {i for i, p in enumerate(plans) if "FDN" in (p.get("levels") or []) and
            ((p.get("section") or "") in (building or "") or (building or "") in (p.get("section") or ""))}


def _placed(item, wanted):
    return sum(o.get("count") or 0 for o in item.get("occurrences") or [] if o.get("plan") in wanted)


def _natural(mark):
    return re.sub(r"\d+", lambda m: m.group().zfill(6), str(mark or ""))


def footings(links, building):
    """[(mark, count, length x m, length y m, depth m, values)] of the isolated footings marked on the
    building's foundation plans, sized by their schedule rows."""
    wanted = _foundation_plans(links, building)
    out = []
    for item, values, _area in _foundation_marks(links):
        count = _placed(item, wanted)
        lx, ly, depth = _value_m(values, "length_x"), _value_m(values, "length_y"), _value_m(values, "depth", "thickness")
        if count and lx and ly and depth:
            out.append((item.get("mark"), count, lx, ly, depth, values))
    return out


def mat_parts(links, building, kind):
    """(mats, placed, note) of a building's foundation from the foundation schedule: the mat marks
    labelled on its foundation plans (shared by label count), else those naming its number
    ("101MF1"), else the only mat of its kind (tower or parking) in the schedules. Each mat:
    {"mark", "share", "thickness" m or None, "bars" {column: text}}."""
    marks = [(item, values, area) for item, values, area in _foundation_marks(links)
             if footing_kind(item.get("mark"), values) == "mat"]
    if not marks:
        return [], False, None
    wanted = _foundation_plans(links, building)
    chosen = [(item, values, _placed(item, wanted)) for item, values, _area in marks]
    chosen = [c for c in chosen if c[2]]
    placed, note = bool(chosen), None
    if not chosen:
        number = re.search(r"\d{2,4}", building or "")
        chosen = [(item, values, 1) for item, values, _area in marks if number and number.group() in str(item.get("mark"))]
    if not chosen:
        home = "parking" if kind == "parking" else "building"
        pool = [(item, values, 1) for item, values, area in marks
                if (area or ("parking" if str(item.get("mark")).upper().startswith("FS") else "building")) == home]
        if len(pool) == 1:
            chosen = pool
        elif pool:
            note = ("기초 일람표의 매트 부호(" + ", ".join(sorted((i.get("mark") for i, _v, _w in pool), key=_natural))
                    + ")가 이 동 기초 평면에 표기되지 않아 어느 것인지 몰라 쓰지 않았어요")
    total = sum(w for _i, _v, w in chosen) or 1
    mats = [{"mark": item.get("mark"), "share": round(w / total, 4), "thickness": _value_m(values, "thickness", "depth"),
             "bars": bar_texts(values)} for item, values, w in sorted(chosen, key=lambda c: _natural(c[0].get("mark")))]
    return mats, placed, note


def wall_footing_parts(links, building, kind):
    """(wall footings, note) under a building's outer walls: the WF marks labelled on its foundation
    plans (shared by label count), else, for a parking deck when no plan labels any WF, the first
    WF of the schedules (WF marks are often left off the plan). Each: {"mark", "share", "width",
    "depth", "bars", "placed"}."""
    marks = [(item, values, area) for item, values, area in _foundation_marks(links)
             if footing_kind(item.get("mark"), values) == "wall"]
    if not marks:
        return [], None
    wanted = _foundation_plans(links, building)
    chosen = [(item, values, _placed(item, wanted)) for item, values, _area in marks]
    chosen = [c for c in chosen if c[2]]
    note = None
    if not chosen:
        labelled_anywhere = any(o.get("count") for item, _v, _a in marks for o in item.get("occurrences") or [])
        if kind != "parking" or labelled_anywhere:
            return [], None
        pool = sorted([(item, values) for item, values, area in marks if area != "building"], key=lambda c: _natural(c[0].get("mark")))
        if not pool:
            return [], None
        chosen = [(pool[0][0], pool[0][1], 0)]
        if len(pool) > 1:
            note = (f"줄기초 위치가 평면에 없어 {pool[0][0].get('mark')}로 봤어요 (일람표의 "
                    + ", ".join(i.get("mark") for i, _v in pool[1:]) + "도 있어요)")
    total = sum(c[2] for c in chosen) or 1
    parts = []
    for item, values, count in chosen:
        b, h = _size(values.get("size"))
        parts.append({"mark": item.get("mark"), "share": round((count / total) if count else 1.0, 4),
                      "width": _value_m(values, "width", "length_x") or b, "depth": _value_m(values, "depth", "thickness") or h,
                      "bars": bar_texts(values), "placed": count})
    return parts, note


def _outer_walls(plan, area):
    """(length m of the outer wall faces of a plan, approximated?) — the outline when the faces are unread."""
    measure = (plan or {}).get("measure") or {}
    outside = float(measure.get("outside_faces") or 0)
    if outside > 0:
        return outside, False
    polygon = (plan or {}).get("slab_polygon") or []
    if len(polygon) >= 3:
        return sum(math.hypot(polygon[i][0] - polygon[i - 1][0], polygon[i][1] - polygon[i - 1][1]) for i in range(len(polygon))), True
    return float(measure.get("outline") or 0) or 4 * math.sqrt(max(area, 0.0)), True


REGION_SLAB_SHARE = 0.5  # a tower's part of the deck plan holding less slab than this share of its outline: the deck stops there


MAT_OF_FLOOR = (0.35, 1.6)   # a foundation sheet's outline is the mat when it is this share of the lowest floor
FLOOR_OFF_MAT_M2 = 10.0      # m² (and 10 %) of the lowest floor beside the mat worth telling apart


def _floor_off_mat(name, lowest, area, links, slab_m, beam_depth):
    """The part of the ground floor that lies on no mat (over a pit or the deck next door): its slab
    of ``area`` m² and the beams labelled on that floor's own plan, or None when it names none."""
    source = {"building": name, "sheet": lowest.get("sheet"), "level": lowest.get("key"), "share": 1.0}
    beams = ((beam_members(links, source) or {}).get("beams") or []) if links else []
    length = sum(b["length"] for b in beams)
    if length <= 0 or sum(b["length"] for b in beams if b.get("mark")) < 0.5 * length:
        return None
    t, note = slab_m, None
    default = (links.get("slab_thickness") or {}).get("default")
    found = slab_thickness_for(links, name, lowest.get("sheet"), lowest.get("key"), default or slab_m * 1000, area)
    if found:
        t, note = found
    elif default:
        t = default / 1000.0
    concrete = side = 0.0
    for beam in beams:
        drop = max((beam["h"] or beam_depth) - t, 0.0)
        concrete += beam["b"] * drop * beam["length"]
        side += 2 * drop * beam["length"]
    return {"area": round(area, 1), "t": round(t, 3), "slab": area * t, "beam": concrete, "side": side,
            "length": round(length, 1), "beams_from": source, "sheet": lowest.get("sheet"), "key": lowest.get("key"),
            "thickness_note": note}


def _foundation_row(building, plans, levels, host_name, host, match, links, given, learned=None, assumed=None, overrides=None,
                    slab_m=None, beam_depth=BEAM_DEPTH_DEFAULT):
    """The foundation storey: the lowest floor's outline × the mat thickness (the drawing's, a
    person's, else an assumption kept out of the totals)."""
    if not levels:
        return None
    name = building.get("name")
    lowest = levels[0]
    plan = plans[lowest["plan"]] if isinstance(lowest.get("plan"), int) and lowest["plan"] < len(plans) else {}
    notes = []
    area = None
    if match and name in match and host is not None:
        host_lowest = next((l for l in host.get("levels") or [] if l.get("key") == lowest.get("key")), None)
        region = _region(_plan_at(host, host_lowest), match[name]) if host_lowest else None
        # the deck's slab under the tower, unless the deck stops at the tower (its walls drawn on
        # the deck plan, its mat apart): then the tower's own lowest floor
        outline = float((region or {}).get("hull_area") or 0) or _net_slab(plan) or float(plan.get("hull_area") or 0)
        if region and region.get("slab_area") and float(region["slab_area"]) >= REGION_SLAB_SHARE * outline:
            area = float(region["slab_area"])
            notes.append(f"{host_name} 평면에서 이 동 영역을 잘라 기초 면적으로 봤어요")
    if area is None:
        area = _net_slab(plan)
        if area is not None:
            area += sum((plan.get("measure") or {}).get("stairs") or [])  # the mat runs on under the stairs
        if area is None:
            area = float(plan.get("hull_area") or plan.get("slab_area") or 0)
            if area:
                notes.append("맨 아래층 외곽이 열려 있어 바깥 둘레로 근사했어요")
        if match and name == host_name:
            for tower, i in match.items():
                part = _region(plan, i)
                area -= float((part or {}).get("slab_area") or 0)
            area = max(area, 0.0)
    if area <= 0:
        return None
    mat, frame = building.get("mat") or {}, None
    alone = not match or (name not in match and name != host_name)
    if alone and mat.get("area") and MAT_OF_FLOOR[0] * area <= mat["area"] <= MAT_OF_FLOOR[1] * area:
        # the foundation sheet draws the mat itself: wider than the walls, or under a part of the floor
        rest, floor = area - float(mat["area"]), area
        area = float(mat["area"])
        if rest > max(FLOOR_OFF_MAT_M2, 0.1 * floor):
            notes.append(f"맨 아래층 {floor:.0f}㎡ 가운데 기초 평면에 매트가 그려진 {area:.0f}㎡만 기초로 셌어요")
            if (lowest.get("key") or "").isdigit():
                frame = _floor_off_mat(name, lowest, rest, links, slab_m or SLAB_THICKNESS, beam_depth)
    else:
        mat = {}
    kind = "parking" if name == "지하주차장" or not any((l.get("key") or "").isdigit() for l in levels) else "tower"
    podium = bool(match) and (name in match or name == host_name)
    drawn, _rebar = foundation_specs(links, name, kind if podium else None)
    several = podium and len({t for t in _all_mat_thicknesses(links, name)}) > 1
    small = kind == "tower" and not podium and small_building(levels, area)
    usual = None if small else (learned or {}).get(f"foundation:{kind}")  # the median of what people entered on other jobs
    mats, mats_placed, mat_note = mat_parts(links, name, kind) if links else ([], False, None)
    weighed = [(m["share"], m["thickness"]) for m in mats if m["thickness"] and 0.1 <= m["thickness"] <= 5.0]
    listed = (sum(w * t for w, t in weighed) / sum(w for w, _t in weighed)) if weighed else None
    # a mat labelled on this building's plan beats the plan's own text; a schedule mat found
    # otherwise (by its number, or the only one) comes after it
    candidates = [(given, "person"), (listed if mats_placed else None, "schedule"), (drawn, "drawing"),
                  (None if mats_placed else listed, "schedule"), (usual, "learned"), (FOUNDATION_DEFAULT_M["small" if small else kind], "assumed")]
    thickness, source = next((value, why) for value, why in candidates if value)
    thickness = round(thickness, 3)
    perimeter = float(mat.get("outline") or 0) or float((plan.get("measure") or {}).get("outline") or 0) or 4 * math.sqrt(area)
    concrete = dict.fromkeys(CONCRETE_KEYS, 0.0)
    concrete["foundation"] = area * thickness
    form = dict.fromkeys(FORM_KEYS, 0.0)
    standalone = not match or (name not in match and name != host_name)
    if standalone:
        form["plywood"] = perimeter * thickness  # the mat edge; mats inside a parking deck run on into it
    else:
        notes.append("주차장 기초와 이어진 매트라 옆 거푸집은 넣지 않았어요")
    if frame:
        concrete["slab"] += frame["slab"]
        concrete["beam"] += frame["beam"]
        form["plywood"] += frame["area"] + frame["side"]
        notes.append(f"매트가 없는 {frame['area']:.0f}㎡는 {lowest.get('label') or lowest.get('key')} 바닥 슬래브 "
                     f"{frame['t'] * 1000:.0f}mm와 보 {frame['length']:.0f}m로 셌어요")
    if mats:
        notes.append("기초 일람표 " + ", ".join(m["mark"] + (f" {m['thickness'] * 1000:,.0f}mm" if m["thickness"] else "")
                                           + (f" ({m['share']:.0%})" if len(mats) > 1 else "") for m in mats)
                     + (" — 기초 평면 표기 수로 나눴어요" if len(mats) > 1 and mats_placed else "")
                     + ("" if mats_placed else " (평면에 부호가 없어 일람표에서 골랐어요)"))
    elif mat_note:
        notes.append(mat_note)
    feet = footings(links, name)
    for mark, count, lx, ly, depth, _values in feet:
        concrete["foundation"] += count * lx * ly * depth  # footings are cast against the ground
    if feet:
        notes.append("독립기초 " + ", ".join(f"{m} {c}개({lx:.1f}×{ly:.1f}×{d:.2f}m)" for m, c, lx, ly, d, _v in feet) + " 포함")
    walls, wall_note = wall_footing_parts(links, name, kind) if links else ([], None)
    strips = []
    unlabelled = [part for part in walls if not part["placed"]]
    left_out_strips = unlabelled if (overrides or {}).get("wall_footing_place") is False else []
    if left_out_strips:  # a person said the unlabelled wall footing is not there
        walls = [part for part in walls if part["placed"]]
        wall_note = None
    if walls:
        length, rough = _outer_walls(plan, area)
        measure = plan.get("measure") or {}
        faces = float(measure.get("faces") or 0)
        wall_t = min(max(2 * float(measure.get("area") or 0) / faces, 0.15), 0.6) if faces else WALL_T_DEFAULT
        for part in walls:
            run = length * part["share"]
            inside = min(part["width"], (part["width"] + wall_t) / 2)  # under the mat outline, already counted
            concrete["foundation"] += max(run * (part["width"] * part["depth"] - inside * thickness), 0.0)
            strips.append(dict(part, length=round(run, 1)))
        notes.append("줄기초 " + ", ".join(f"{s['mark']} {s['width']:.2f}×{s['depth']:.2f}m × {s['length']:.0f}m" for s in strips)
                     + (" — 외벽 면 길이" if not rough else " — 외벽을 못 읽어 바깥 둘레로 근사")
                     + (", 평면 표기 수로 나눔" if len(strips) > 1 else "")
                     + ("" if any(s["placed"] for s in strips) else " (평면에 부호가 없어 외벽 아래로 봤어요 — 확인해 주세요)")
                     + ". 기초판과 겹치는 부분은 뺐고 옆 거푸집은 넣지 않았어요")
        if wall_note:
            notes.append(wall_note)
    if assumed is not None:
        if source in ("assumed", "learned"):
            assumed.add("foundation_thickness", "기초 두께", f"{thickness:.2f}m" + (" (가정)" if source == "assumed" else " (다른 현장 입력값 중앙값)"),
                        name, "기초", area * thickness, CONCRETE, "산출 화면의 기초 두께 칸에 넣으면 합계에 들어가요", counted=False)
        if mats and not mats_placed:
            assumed.add("mat_pick", "평면에 부호 없는 매트", "일람표 " + ", ".join(m["mark"] for m in mats), name, "기초",
                        change="기초 평면에 매트 부호가 있으면 그 부호를 써요")
        for strip in strips:
            if not strip["placed"]:
                piece = max(strip["length"] * (strip["width"] * strip["depth"] - min(strip["width"], (strip["width"] + wall_t) / 2) * thickness), 0.0)
                assumed.add("wall_footing_place", "줄기초 위치", f"{strip['mark']} {strip['width']:.2f}×{strip['depth']:.2f}m를 외벽 아래 "
                            f"{strip['length']:.0f}m" + (" (외벽을 못 읽어 바깥 둘레)" if rough else ""), name, "기초", piece, CONCRETE,
                            "평면에 줄기초 부호가 있으면 그 동에 넣어요. 위치가 다르면 2D 고치기로 바로잡아 주세요", raw=True)
        for part in left_out_strips:
            assumed.add("wall_footing_place", "줄기초 위치", f"{part['mark']} 뺌 (입력값)", name, "기초",
                        change="평면에 줄기초 부호가 있으면 그 동에는 그대로 넣어요", raw=False, person=True)
    if several and source == "drawing":
        notes.append("기초 평면에 매트 두께가 여럿이라 동 아래는 두꺼운 쪽, 주차장은 얇은 쪽으로 봤어요 — 확인해 주세요")
    notes.insert(0, f"기초 {area:.0f}㎡ × 두께 {thickness:.2f}m" + {"person": " (입력값)", "drawing": " (기초 평면 표기)",
                                                                  "schedule": " (기초 일람표)",
                                                                  "learned": " (다른 현장 입력값의 중앙값 — 확인해 주세요)",
                                                                  "assumed": " (가정값 — 두께를 확인해 주세요)"}[source])
    concrete["total"] = sum(concrete[k] for k in CONCRETE_KEYS)
    form["total"] = sum(form[k] for k in FORM_KEYS)
    return {"key": "FT", "label": "기초", "height": round(thickness, 3), "sheets": {"vertical": None, "horizontal": None},
            "concrete": _round(concrete, 2), "formwork": _round(form, 2),
            "measures": {"vertical_area": 0.0, "faces": 0.0, "outside_faces": 0.0, "slab_area": round(area, 1)},
            "approximate": source in ("assumed", "learned"), "notes": notes, "fixed": None,
            "foundation": {"area": round(area, 1), "thickness": thickness, "source": source, "perimeter": round(perimeter, 1),
                           "footings": [{"mark": m, "count": c, "x": lx, "y": ly, "depth": d, "bars": bar_texts(v)}
                                        for m, c, lx, ly, d, v in feet],
                           "mats": mats, "wall_footings": strips, **({"frame": frame} if frame else {})}}


def _wall_tops_taken(level, beams, unread_m, t, beam_depth):
    """(wall section m² under beams, the beams' mean drop below the slab m, m and m² of the openings
    under beams) of a storey, or None: only where the plan above frames its floor in beams it names (a wall-type floor's "beam" lines
    are mostly the walls below)."""
    section = float(level.get("under_beams") or 0)
    length = sum(b["length"] for b in beams)
    over = level.get("gaps_under_beams") or [0.0, 0.0]
    if (section <= 0 and over[0] <= 0) or length <= 0 or float(unread_m or 0) > 0.1 * length or sum(b["length"] for b in beams if b.get("mark")) < 0.5 * length:
        return None
    drop = sum(max((b["h"] or beam_depth) - t, 0.0) * b["length"] for b in beams) / length
    return (section, drop, float(over[0]), float(over[1])) if drop > 0 else None


SPARSE_WALL_SHARE = 0.02   # a tower floor whose wall section is under 2 % of its slab draws almost no walls
SPARSE_WALL_OF_USUAL = 0.3  # ... or under 30 % of what the building's other plans draw


def _flag_sparse_walls(name, levels, rows):
    """Mark the above-ground storeys of a tower whose plan draws almost no walls: some offices draw
    the walls of the typical floors only on the unit plans (단위세대). The rows keep their values;
    the note asks for the walls to be traced in the 2D fixing."""
    if not re.fullmatch(r"\d{2,4}동", name or ""):
        return
    by_key = {r["key"]: r for r in rows}
    shares = {}
    for level in levels:
        row = by_key.get(level.get("key"))
        if not row or _storey_kind(level.get("key") or "") != "ground" or not level.get("key", "").isdigit():
            continue
        measures = row.get("measures") or {}
        slab = float(measures.get("slab_area") or 0)
        if slab >= 100:
            shares.setdefault(level.get("plan"), (float(measures.get("vertical_area") or 0) / slab, []))[1].append(row)
    if not shares:
        return
    ratios = sorted(share for share, _rows in shares.values())
    usual = ratios[len(ratios) // 2] if len(ratios) >= 3 else None
    for share, plan_rows in shares.values():
        if share < SPARSE_WALL_SHARE or (usual and share < SPARSE_WALL_OF_USUAL * usual):
            for row in plan_rows:
                row["sparse_walls"] = True
                row["notes"].append(f"이 층 평면에는 벽 단면이 슬래브의 {share:.1%}뿐이에요 — 벽이 단위세대 도면에만 그려진 "
                                    "현장일 수 있어요. 빠진 벽은 2D 고치기로 따라 그려 주세요")


def _assumed_items(assumed, overrides):
    from .quantity_assumed import TAKEOFF_KEYS
    assumed.keep_unused(overrides, TAKEOFF_KEYS)
    return assumed.items()


def _building_totals(rows):
    """{"totals", "approximate_totals"} of one building's rows (the approximate ones apart)."""
    totals = {"concrete": dict.fromkeys(CONCRETE_KEYS + ("total",), 0.0), "formwork": dict.fromkeys(FORM_KEYS + ("total",), 0.0)}
    approx = {"concrete": dict.fromkeys(CONCRETE_KEYS + ("total",), 0.0), "formwork": dict.fromkeys(FORM_KEYS + ("total",), 0.0)}
    for block in (totals, approx):
        block["form_parts"] = dict.fromkeys(FORM_PARTS, 0.0)
    for row in rows:
        target = approx if row["approximate"] else totals
        for group in ("concrete", "formwork", "form_parts"):
            for k, v in (row.get(group) or {}).items():
                target[group][k] = target[group].get(k, 0.0) + v
    return {"totals": {g: _round(v, 1) for g, v in totals.items()},
            "approximate_totals": {g: _round(v, 1) for g, v in approx.items()}}


BASEMENT_OUTER_FORMS = ("한 면 (흙막이 합벽)", "양면")


def _basement_outer_forms(buildings, method, overrides, assumed, learned=None):
    """The basement outer walls' earth face: cast against the shoring (합벽, no form) when the pit is
    shored, formed (양면) in an open cut; a person may say which, and where the method leaves it open
    what enough other jobs chose is used. The rows hold the face's area."""
    rows = [(b, r) for b in buildings for r in b["rows"] if (r.get("measures") or {}).get("outer_form")]
    if not rows:
        return
    if method == "오픈컷" and "basement_outer_form" not in (overrides or {}):
        value, source = BASEMENT_OUTER_FORMS[1], "assumed"
    else:
        value, source = pick("basement_outer_form", overrides, learned, BASEMENT_OUTER_FORMS[0])
    both = value == BASEMENT_OUTER_FORMS[1]
    for building, row in rows:
        area = float(row["measures"]["outer_form"])
        if both:
            row["formwork"]["euro"] = round(row["formwork"]["euro"] + area, 2)
            row["formwork"]["total"] = round(row["formwork"]["total"] + area, 2)
        row["notes"].append(f"지하외벽 바깥면 {area:.0f}㎡ " + ("거푸집 넣음 (양면)" if both else "거푸집 없음 (흙막이 합벽, 한 면)"))
        assumed.add("basement_outer_form", "지하외벽 바깥면 거푸집",
                    value + {"person": " (입력값)", "learned": " (다른 현장 입력값)", "assumed": " (굴착 방식으로 정했어요)"}[source],
                    building["name"], row.get("label") or row.get("key"), area, "㎡",
                    "흙막이에 붙여 치면 한 면, 작업 공간을 두고 치면 양면이에요", counted=not row["approximate"],
                    raw=value, person=source == "person")
    for building in {id(b): b for b, _r in rows}.values():
        building.update(_building_totals(building["rows"]))


def build_takeoff(model, links=None, slab_thickness=SLAB_THICKNESS, edits=None, foundations=None, learned=None, overrides=None,
                  opening_heights=None, excavation=None):
    """Rows per building and storey: walls/columns of the storey + slab/beams on top of it.
    ``edits``: people's fixes (quantity_edits.clean), added to the storeys using their plans.
    ``overrides``: values a person set in place of an assumption (quantity_assumed.EDITABLE);
    ``learned``: other jobs' values ({"override:slab_thickness": mm, "foundation:tower": m, ...});
    ``opening_heights``: {(building, storey key or None): m} the height of the outer openings from
    the window and door schedule (quantity_arch_takeoff.outer_opening_heights), used where a
    person has not set one, instead of the assumed height; ``excavation``: the project's
    excavation method as answered (오픈컷 / CIP등 흙막이공사), for the earthwork
    (quantity_site_works, with the outside of the buildings)."""
    opening_heights = opening_heights or {}
    overrides = clean_overrides(overrides)
    slab_mm, slab_from = pick("slab_thickness", overrides, learned, slab_thickness * 1000)
    beam_mm, beam_from = pick("beam_depth", overrides, learned, BEAM_DEPTH_DEFAULT * 1000)
    window_m, window_from = pick("window_height", overrides, learned, WINDOW_HEIGHT)
    parapet_m, parapet_from = pick("parapet", overrides, learned, None)
    roof_parapet_m, roof_parapet_from = pick("roof_parapet", overrides, learned, ROOF_PARAPET_H)
    roof_parapet_m = max(float(roof_parapet_m or 0), 0.0)
    beam_depth = beam_mm / 1000.0
    from . import quantity_edits
    fixes_by_plan = quantity_edits.by_plan(edits)
    buildings = []
    all_buildings = (model or {}).get("buildings") or []
    host_name, match = tower_regions(all_buildings)
    assumed = Assumed()
    host = next((b for b in all_buildings if b.get("name") == host_name), None)
    host_levels = {l.get("key"): l for l in (host or {}).get("levels") or []}
    matched = sorted(match.items(), key=lambda item: item[1])
    towers = [tower for tower, _i in matched]
    owned = bool(links) and podium_owners(links, towers)  # beams split by whose schedule defines them
    splits = {}

    def split_at(key):
        """The towers whose own basement plan of this level and the deck's leave each other's beams out."""
        if key not in splits:
            splits[key] = set()
            deck_level = host_levels.get(key)
            for tower in towers if links and deck_level and not owned else []:
                own = next((b for b in all_buildings if b.get("name") == tower), {})
                sheet = next((l.get("sheet") for l in own.get("levels") or [] if l.get("key") == key), None)
                if sheet and plans_share_marks(links, (tower, sheet, key), (host_name, deck_level.get("sheet"), key)):
                    splits[key].add(tower)
        return splits[key]
    from .quantity_member_links import own_links
    project_links = links
    for building in all_buildings:
        links = own_links(project_links, building) if project_links else project_links
        plans, levels = building.get("plans") or [], building.get("levels") or []
        name = building.get("name")
        rows = []
        given = (foundations or {}).get(name)
        try:
            given = float(given) if given not in (None, "") else None
        except (TypeError, ValueError):
            given = None
        if given is not None and not 0.1 <= given <= 5.0:
            given = None
        ft_row = _foundation_row(building, plans, levels, host_name, host, match, links, given, learned, assumed, overrides,
                                 slab_m=slab_mm / 1000.0, beam_depth=beam_depth)
        if ft_row:
            rows.append(ft_row)
        parapet_carry = 0.0  # m of roof edge the storey below left for this storey's parapet
        for index, level in enumerate(levels):
            key, kind = level.get("key") or "", _storey_kind(level.get("key") or "")
            parapet_here, parapet_carry = parapet_carry, 0.0
            vplan = plans[level["plan"]] if isinstance(level.get("plan"), int) and level["plan"] < len(plans) else {}
            above = levels[index + 1] if index + 1 < len(levels) else None
            hplan = plans[above["plan"]] if above and isinstance(above.get("plan"), int) and above["plan"] < len(plans) else None
            hplan_id = (hplan or {}).get("id")
            measure = vplan.get("measure") or {}
            hmeasure = (hplan or {}).get("measure") or {}
            t = slab_mm / 1000.0
            thickness_note = None
            if above is not None and links:
                source = (name, above.get("sheet"))
                if (kind == "basement" and name in match and _storey_kind(above.get("key") or "") == "basement"
                        and host_levels.get(above.get("key"))):
                    source = (host_name, host_levels[above["key"]].get("sheet"))
                default = ((links.get("slab_thickness") or {}).get("default"))
                found = slab_thickness_for(links, source[0], source[1], above.get("key"),
                                           default if default and kind == "ground" else slab_mm,
                                           _net_slab(hplan) or float((hplan or {}).get("slab_area") or 0))
                if found:
                    t, thickness_note = found
                elif default and kind == "ground":
                    t, thickness_note = default / 1000.0, f"슬래브 두께 {default}mm (슬래브 배근도 주기)"
            height = float(level.get("height") or 0)
            if key == "PHR" and above is None and parapet_m:
                height = float(parapet_m)  # the penthouse roof's parapets, as a person (or other jobs) set them
            on_top = above is None and (key == "PHR" or level.get("open_roof"))
            wall_h = height if on_top else max(height - t, 0.0)  # parapets: no slab above
            notes, approximate = ([thickness_note] if thickness_note else []), kind == "basement"
            if level.get("height_note") and level.get("height_from") != "person":
                notes.append(level["height_note"])
            used = []  # (key, label, value, m³, how to change, edit box value, set by a person) assumed on this storey
            storey_gaps = []  # what this storey could not count, for the person's checklist (quantity_feedback)
            vertical_area = float(measure.get("area") or 0) + float(measure.get("col_area") or 0)
            faces = float(measure.get("faces") or 0) + float(measure.get("col_perimeter") or 0)
            drawn_cols = float(measure.get("col_area") or 0)  # column outlines drawn on the plan (㎡)
            if level.get("open_roof"):
                # nothing stands on this roof but its parapets: no columns, and not the walls of the
                # storey below that its sheet draws again
                own = 1.0 - float(level.get("from_below") or 0)
                vertical_area, faces, drawn_cols = own * float(measure.get("area") or 0), own * float(measure.get("faces") or 0), 0.0
            outside = min(float(measure.get("outside_faces") or 0), faces)
            # podium basements: each tower takes its outline out of the podium plan of the same level
            region = None
            low_area = low_faces = low_h = 0.0  # walls of a tower's basement that stop at the deck roof
            podium_split = kind == "basement" and match and (name in match or name == host_name)
            if podium_split and name in match and own_basement(building, level, host_levels.get(key)):
                approximate = False
                notes.append(f"지하는 이 동 지하 평면으로 계산했어요 ({host_name} 평면의 이 동 영역은 {host_name}에서 뺐어요)")
            elif podium_split and name in match:
                region = _region(_plan_at(host, host_levels.get(key)), match[name])
                if region:
                    vertical_area = float(region.get("area") or 0) + float(region.get("col_area") or 0)
                    faces = float(region.get("faces") or 0) + float(region.get("col_perimeter") or 0)
                    drawn_cols = float(region.get("col_area") or 0)
                    outside = 0.0
                    approximate = False
                    notes.append(f"지하는 {host_name} 평면에서 이 동 영역을 잘라 계산했어요" + (" (동에 맞닿은 기둥 포함)" if region.get("near") else ""))
                    low = _deck_height_walls(vplan, region, height, t)
                    if low:
                        low_area, low_faces, low_h, up_area = low
                        notes.append(f"이 동 영역 벽 중 1층 바닥까지 올라가는 벽 {up_area:.1f}㎡만 층 높이로, 나머지 "
                                     f"{low_area:.1f}㎡는 {host_name} 지붕 높이({low_h + t:.2f}m)까지로 셌어요")
            elif podium_split:
                taken = [(_region(vplan, i), _takes_deck_part(next((b for b in all_buildings if b.get("name") == n), None), key, level)) for n, i in matched]
                taken = [(r, counted) for r, counted in taken if r]
                if taken:
                    area_out, faces_out, cols_out = _taken(taken)
                    vertical_area, faces, drawn_cols = max(vertical_area - area_out, 0.0), max(faces - faces_out, 0.0), drawn_cols - cols_out
                    outside = min(outside, faces)
                    approximate = False
                    notes.append(f"동 지하 영역({', '.join(n for n, _i in matched)})은 각 동 행에서 계산했어요")
            if (match and name == host_name and kind == "roof" and not podium_split
                    and isinstance(level.get("plan"), int) and (measure.get("regions") or [])):
                # the podium roof sheet also draws the towers' ground-floor walls: theirs, not the deck's
                taken = [(r, False) for r in (_region(vplan, i) for _n, i in matched) if r]
                if taken:
                    area_out, faces_out, cols_out = _taken(taken)
                    vertical_area, faces, drawn_cols = max(vertical_area - area_out, 0.0), max(faces - faces_out, 0.0), drawn_cols - cols_out
                    outside = min(outside, faces)
                    if not measure.get("towers_out"):
                        notes.append(f"주차장 지붕 도면의 동 영역 벽({', '.join(n for n, _i in matched)})은 각 동 1층에서 계산했어요")
            standing = measure.get("towers_out") if kind == "roof" else None
            if standing:  # taken out of the plan's measures already (quantity_floor_views.clear_deck_roof)
                parts = [f"벽·기둥 {standing['wall'] + standing['column']:.1f}㎡"] + (
                    [f"계단 {standing['stair']:.0f}㎡"] if standing.get("stair") else [])
                notes.append(f"주차장 지붕 도면에 함께 그려진 {', '.join(standing.get('names') or [])} 1층의 {'와 '.join(parts)}는 "
                             "각 동 1층에서 계산했어요")
            if kind == "basement" and approximate:
                notes.append("지하층은 동 평면과 주차장 평면이 겹쳐 그려져 있어 근사값이에요")

            gaps, gap_area = float(measure.get("window_gaps") or 0), float(measure.get("window_gap_area") or 0)
            columns_from = {"building": name, "sheet": level.get("sheet"), "level": key}
            if owned and kind == "basement" and name in match:
                columns_from.update(owner=name, towers=towers)
            elif owned and podium_split and name == host_name:
                columns_from.update(owner=PODIUM, towers=towers)
            members = column_members(links, columns_from) if links else None
            if links and not (members or {}).get("columns"):
                layout = column_layout_sheets(links, name, level.get("sheet"), key)
                found = column_members(links, dict(columns_from, sheets=layout)) if layout else None
                if (found or {}).get("columns"):
                    columns_from = dict(columns_from, sheets=layout)
                    members = found
                    notes.append(f"기둥은 같은 층 기둥 배치 도면({', '.join(layout)})의 표기로 셌어요")
            if links and index == 0 and name not in match and name != host_name and not (members or {}).get("columns"):
                # the columns of the lowest storey stand on the foundation: its sheet labels them
                layout = column_layout_sheets(links, name, level.get("sheet"), key, on="FDN")
                from_mat = dict(columns_from, sheets=layout, level="FDN")
                found = column_members(links, from_mat) if layout else None
                if (found or {}).get("columns"):
                    columns_from, members = from_mat, found
                    notes.append(f"기둥은 기초 도면({', '.join(layout)})의 표기로 셌어요")
            if links and kind == "basement" and not (members or {}).get("columns"):
                # basement plans often label the columns once, on the lowest floor: they run up
                for lower in reversed(levels[:index]):
                    if _storey_kind(lower.get("key") or "") != "basement" or not lower.get("sheet"):
                        continue
                    found = column_members(links, dict(columns_from, sheet=lower["sheet"], level=lower.get("key")))
                    if (found or {}).get("columns"):
                        columns_from = dict(columns_from, sheet=lower["sheet"], level=lower.get("key"))
                        members = found
                        notes.append(f"이 층 평면에 기둥 표기가 없어 {lower.get('label') or lower.get('key')} 기둥이 이어진다고 봤어요")
                        break
            column_area = sum(c["count"] * c["b"] * c["h"] for c in (members or {}).get("columns") or [])
            if podium_split and column_area > 0 and drawn_cols > 1.05 * column_area:
                # some of the columns drawn here carry no mark: the drawn sections are the columns
                notes.append(f"기둥 부호가 있는 것은 {column_area:.1f}㎡뿐이라 평면에 그려진 기둥 단면 {drawn_cols:.1f}㎡로 셌어요")
                storey_gaps.append({"kind": "columns_partly_unlabelled", "area": round(drawn_cols - column_area, 2)})
                column_area = drawn_cols
            if column_area <= 0 and drawn_cols >= 0.1:
                # no column marks for this storey anywhere: the column outlines drawn on its plan
                column_area = drawn_cols
                notes.append(f"기둥 부호가 없어 평면에 그려진 기둥 단면 {drawn_cols:.1f}㎡로 셌어요")
                storey_gaps.append({"kind": "columns_unlabelled", "area": round(drawn_cols, 2)})
            column_area = min(column_area, vertical_area)
            low_area = min(low_area, max(vertical_area - column_area, 0.0))
            concrete = {"foundation": 0.0, "wall": (vertical_area - column_area - low_area) * wall_h + low_area * low_h,
                        "column": column_area * wall_h, "beam": 0.0, "slab": 0.0, "stair": 0.0}
            form = dict.fromkeys(FORM_KEYS, 0.0)
            parts = dict.fromkeys(FORM_PARTS, 0.0)  # 보 옆면·밑면: already inside the form kinds above
            opening_used = None
            if gaps and kind != "basement":
                # the wall left above and below the openings in the outer walls: their height from the
                # window and door schedule where the architectural plan shows them, else assumed
                listed = None if window_from == "person" else (
                    opening_heights.get((building.get("name"), level.get("key"))) or opening_heights.get((building.get("name"), None)))
                height_m = listed or window_m
                opening_used = height_m
                left = max(wall_h - height_m, 0.0)
                concrete["wall"] += gap_area * left
                form["gang"] += gaps * left
                form["euro" if kind == "roof" else "al_vertical"] += gaps * left
                notes.append(f"창·발코니 개구부 {gaps:.0f}m 위·아래 벽 포함 (개구부 높이 {height_m:g}m" +
                             (" 창호일람표" if listed else ("" if window_from == "person" else " 가정")) + ")")
                if not listed:
                    used.append(("window_height", "외벽 개구부 높이", said(f"{window_m:g}m", window_from) + " — 위·아래는 벽", gap_area * left, "",
                                 window_m, window_from == "person"))
            stair_area = sum(measure.get("stairs") or [])
            climb = stair_climb(height, typical_storey(levels))
            if stair_area and kind != "basement":
                concrete["stair"] = stair_area * STAIR_CONCRETE_PER_M2 * climb
                form["stair"] = stair_area * STAIR_FORM_PER_M2 * climb
                notes.append(f"계단은 평면의 계단 {stair_area:.0f}㎡로 추정" + _climb_note(height, climb))
            elif above is not None and (kind == "ground" or (kind == "basement" and building.get("kind") == "tower")):
                # the stair stacks: typical floors often leave it to the architect's plan, and a tower's
                # core stair runs down through the parking floors (whose plans are read for walls, not
                # stairs: ramps look alike), so the nearest floor above ground that draws it stands in
                drawn = [(abs(i - index), l, sum(((_plan_at(building, l) or {}).get("measure") or {}).get("stairs") or []))
                         for i, l in enumerate(levels) if _storey_kind(l.get("key") or "") == "ground" and i != index]
                drawn = sorted((d for d in drawn if d[2] > 0), key=lambda d: d[0])
                if drawn:
                    _gap, source_level, stair_area = drawn[0]
                    concrete["stair"] = stair_area * STAIR_CONCRETE_PER_M2 * climb
                    form["stair"] = stair_area * STAIR_FORM_PER_M2 * climb
                    notes.append(f"이 층 평면에 계단 선이 없어 {source_level.get('label') or source_level.get('key')}의 계단 "
                                 f"{stair_area:.0f}㎡가 이어진다고 봤어요" + _climb_note(height, climb))
            if concrete["stair"]:
                used.append(("stair_rate", "계단 콘크리트", f"계단 평면 1㎡당 {STAIR_CONCRETE_PER_M2}㎥ (기준층 층고 기준)",
                             concrete["stair"], "", None, False))
            outer_form = 0.0
            if kind == "basement":
                # the outer face of a basement wall is cast against the shoring (합벽): one face formed;
                # an open cut forms both (added back once the excavation method is known)
                low_faces = min(low_faces, max(faces - outside, 0.0))
                form["euro"] += (faces - outside - low_faces) * wall_h + low_faces * low_h
                outer_form = outside * wall_h
            elif kind == "roof":
                form["gang"] += outside * wall_h
                form["euro"] += (faces - outside) * wall_h
            else:
                form["gang"] += outside * wall_h
                form["al_vertical"] += (faces - outside) * wall_h

            slab_area = 0.0
            beam_source, beam_share = (name, above.get("sheet"), above.get("key")) if above else (None, None, None), 1.0
            beam_owner_of = None
            beam_split = False  # the tower's and the deck's plans leave each other's beams out
            if owned and kind == "basement" and name in match:
                beam_owner_of = name  # its plans are enlarged podium plans: the podium's beams are drawn on them too
            elif owned and podium_split and name == host_name:
                beam_owner_of = PODIUM
            next_is_basement = bool(above) and _storey_kind(above.get("key") or "") == "basement"
            podium_next = _plan_at(host, host_levels.get(above.get("key"))) if (above and podium_split) else None
            if region is not None and next_is_basement and podium_next is not None:
                upper_region = _region(podium_next, match[name])
                total = float(podium_next.get("slab_area") or 0)
                slab_area = float((upper_region or {}).get("slab_area") or 0)
                cap = _ground_slab(building)
                if cap:
                    slab_area = min(slab_area, cap)  # the outline hull also spans the notches of an L-shaped tower
                beam_source = (host_name, host_levels[above["key"]].get("sheet"), above["key"])
                beam_share = slab_area / total if total else 0.0
                if owned:
                    # the tower's own plan of the level above, its own beams; else its beams on the podium plan
                    for building_name, sheet in ((name, above.get("sheet")), (host_name, host_levels[above["key"]].get("sheet"))):
                        found = beam_members(links, {"building": building_name, "sheet": sheet, "level": above["key"],
                                                     "owner": name, "towers": towers})
                        if found and found.get("beams"):
                            beam_source, beam_share = (building_name, sheet, above["key"]), 1.0
                            break
                elif name in split_at(above["key"]):
                    beam_source, beam_share, beam_split = (name, above.get("sheet"), above["key"]), 1.0, True
                hplan = None  # handled here
            elif podium_split and name == host_name and hplan is not None and (hmeasure.get("regions") or []):
                upper, cut = _net_slab(hplan), hplan
                if upper is None and (measure.get("regions") or []) and _net_slab(vplan):
                    # the podium roof sheet leaves its outline open: the storey below is its size
                    upper, cut = _net_slab(vplan), vplan
                    notes.append("주차장 지붕 외곽이 열려 있어 아래층 평면 크기에서 동 영역을 뺐어요")
                upper = upper or 0.0
                taken = left_in = 0.0
                split = split_at(above["key"])
                for tower, i in matched:
                    part = float((_region(cut, i) or {}).get("slab_area") or 0)
                    cap = _ground_slab(next((b for b in all_buildings if b.get("name") == tower), {}))
                    taken += min(part, cap) if cap else part
                    left_in += 0.0 if tower in split else (min(part, cap) if cap else part)
                slab_area = max(upper - taken, 0.0)
                beam_split = bool(split) and not owned
                beam_share = 1.0 if owned else (max(upper - left_in, 0.0) / upper if upper else 0.0)
                hplan = None
            elif podium_split and name == host_name and hplan is not None and (measure.get("regions") or []):
                # the podium roof: its sheet often leaves the outline open; the storey below less the
                # tower parts is the roof unless the roof sheet itself shows more
                own = _net_slab(vplan) or 0.0
                for tower, i in matched:
                    part = float((_region(vplan, i) or {}).get("slab_area") or 0)
                    cap = _ground_slab(next((b for b in all_buildings if b.get("name") == tower), {}))
                    own -= min(part, cap) if cap else part
                upper = _net_slab(hplan)
                if upper is None or upper < 0.9 * own:
                    slab_area = max(own, 0.0)
                    notes.append("주차장 지붕은 아래층 평면에서 동 영역을 뺀 크기로 봤어요")
                else:
                    slab_area = upper
            # a tower's penthouse (its walls close a small outline on the roof sheet) with no plan above
            # it, or an empty one: its roof slab covers what its walls close, the stair hall too
            own_roof = (float(vplan.get("slab_area") or 0) if kind == "roof" and key != "PHR" and not vplan.get("slab_approximate")
                        and any((l.get("key") or "").isdigit() for l in levels) else 0.0)
            below_plan = _plan_at(building, levels[index - 1]) if index else None
            below_slab = _net_slab(below_plan) or float((below_plan or {}).get("slab_area") or 0)
            penthouse = own_roof > 0 and below_slab > 0 and own_roof < 0.5 * below_slab
            if slab_area > 0 or (podium_split and region is not None and next_is_basement):
                pass
            elif penthouse and (hplan is None or not (_net_slab(hplan) or hplan.get("slab_area"))):
                slab_area = own_roof
                notes.append("옥탑 지붕 슬래브는 옥탑 벽이 둘러싼 크기로 봤어요 (위 평면이 없거나 비어 있어요)")
            elif hplan is None and len(vplan.get("sub_slabs") or []) >= 2:
                # the roof sheet also draws the penthouse roof: the smallest plan on it
                slab_area = float(vplan["sub_slabs"][-1])
                notes.append("옥탑 지붕은 지붕 도면 안의 가장 작은 평면으로 봤어요")
            elif hplan is not None:
                own = _net_slab(vplan)
                upper = _net_slab(hplan)
                if kind == "roof":
                    # the penthouse on the roof: its own floor or roof plan, never the size of the roof
                    slab_area = upper if upper is not None else float(hplan.get("slab_area") or 0)
                    notes.append("이 층 위 슬래브는 " + (above.get("label") or above.get("key")) + " 평면 크기로 봤어요"
                                 + ("" if upper is not None else " (외곽이 열려 있어 바깥 둘레로 근사)"))
                elif upper is None and own is not None:
                    # a roof sheet draws the walls below as hidden lines, so its outline is open:
                    # the roof slab covers the storey under it
                    slab_area = own
                    notes.append("지붕 슬래브는 바로 아래층 평면 크기로 봤어요")
                elif upper is not None and own is not None and upper < 0.9 * own and kind != "basement":
                    # the floor above is set back: the slab still covers this storey (terraces)
                    slab_area = own
                    notes.append("위층이 들어가 있어 테라스까지 이 층 평면 크기로 슬래브를 잡았어요")
                    if building.get("kind") != "parking" and _storey_kind(above.get("key") or "") == "roof":
                        parapet_carry = roof_edge_free(vplan, hplan)  # the roof's edge: a parapet on the roof storey
                elif upper is not None:
                    slab_area = upper
                else:
                    slab_area = float(hplan.get("slab_area") or 0)
                    approximate = True
                    notes.append("슬래브 외곽이 열려 있어 바깥 둘레로 근사했어요")
            if above is not None and above.get("open_roof") and above.get("parapet") and hplan_id and not parapet_carry:
                parapet_carry = float(above["edge_free"]) if above.get("edge_free") is not None else roof_edge_free(
                    hplan if hplan.get("slab") else vplan, hplan)
            if slab_area > 0:
                slab_area = max(slab_area, 0.0)
                concrete["slab"] = slab_area * t
                soffit = max(slab_area - vertical_area, 0.0)
                form["plywood" if kind in ("basement", "roof") else "al_horizontal"] += soffit
                if kind == "ground":  # slab edge along the outer walls and the open slab outline
                    edge = (outside + float(hmeasure.get("outline") or measure.get("outline") or 0)) * t
                    form["gang"] += edge
            beams_from = None
            beam_draw = None  # the beams' sizes by mark, for the 3D (depth of each beam by the mark beside it)
            if above is not None and (hplan is not None or slab_area > 0):
                beams_from = {"building": beam_source[0], "sheet": beam_source[1], "level": beam_source[2],
                              "share": round(beam_share, 4)}
                if beam_owner_of:
                    beams_from.update(owner=beam_owner_of, towers=towers)
                if beam_split:
                    beams_from.update(split=True)
                above_members = beam_members(links, dict(beams_from, share=1.0)) if links else None
                if above_members and above_members.get("left_out_unlabelled_m"):
                    storey_gaps.append({"kind": "beam_lines", "m": above_members["left_out_unlabelled_m"]})
                    notes.append(f"보 선 {above_members['left_out_unlabelled_m']:.0f}m는 벽식 평면의 부호 없는 선(아래층 벽 점선 등)이거나 "
                                 "일람표에 춤이 없는 부호라 뺐어요")
                if above_members and beam_share < 1.0:
                    above_members = {"beams": [dict(b, length=b["length"] * beam_share) for b in above_members["beams"]],
                                     "columns": above_members["columns"]}
                    notes.append(f"보는 주차장 평면의 보를 슬래브 면적 비율({beam_share:.0%})로 나눴어요")
                elif above_members and beam_split:
                    notes.append("보는 이 동 지하 평면에 부호가 있는 보를 셌어요 (주차장 보는 주차장 행에서)" if name in match else
                                 "보는 주차장 평면에 부호가 있는 보를 셌어요 (동 보는 각 동 행에서)")
                elif above_members and beam_owner_of == PODIUM:
                    notes.append("보는 동 보 일람표에 있는 보를 빼고 셌어요")
                elif above_members and beam_owner_of:
                    notes.append("보는 이 동 보 일람표에 있는 보만 셌어요 (확대 평면의 주차장 보는 주차장 행에서)")
                if above_members is None:
                    if links:
                        storey_gaps.append({"kind": "beams_unlinked"})
                        notes.append("보는 일람표와 연결된 평면을 찾지 못해 빠졌어요")
                else:
                    guessed = guessed_concrete = 0.0
                    by_mark, by_size = {}, defaultdict(float)
                    lies_on = _wall_tops_taken(level, above_members["beams"], above_members.get("left_out_unlabelled_m"), t, beam_depth)
                    if lies_on and concrete["wall"] > 0:
                        # the walls stop at the beam lying on them: counted once, in the beam
                        section, drop, over_m, over_area = lies_on
                        thick = 2 * float(measure.get("area") or 0) / float(measure.get("faces") or 1) or WALL_T_DEFAULT
                        concrete["wall"] = max(concrete["wall"] - section * drop, 0.0)
                        kind_of_form = "euro" if kind in ("basement", "roof") else "al_vertical"
                        form[kind_of_form] = max(form[kind_of_form] - 2 * section / max(thick, 0.1) * drop, 0.0)
                        if section >= 0.1:
                            notes.append(f"보가 얹힌 벽 {section:.1f}㎡는 보 밑까지만 벽으로 셌어요")
                        if opening_used and over_m > 0:  # so does the wall left over the openings
                            less = min(drop, max(wall_h - opening_used, 0.0))
                            concrete["wall"] = max(concrete["wall"] - over_area * less, 0.0)
                            form["gang"] = max(form["gang"] - over_m * less, 0.0)
                            form[kind_of_form] = max(form[kind_of_form] - over_m * less, 0.0)
                    for beam in above_members["beams"]:
                        if beam.get("mark"):
                            by_mark[str(beam["mark"]).upper()] = [round(beam["b"], 3), round(beam["h"], 3) if beam["h"] else None]
                        by_size[(round(beam["b"], 3), round(beam["h"] or beam_depth, 3), 1 if beam["h"] else 0)] += beam["length"]
                    if by_size:  # [b, h, m, 1 when the schedule gave the depth]
                        beam_draw = {"marks": by_mark, "sizes": [[b, h, round(m, 1), k] for (b, h, k), m in sorted(by_size.items())],
                                     "default": round(beam_depth, 3), "t": round(t, 3)}
                    for beam in above_members["beams"]:
                        depth = beam["h"]
                        if depth is None:
                            depth = beam_depth
                            guessed += beam["length"]
                            guessed_concrete += beam["b"] * max(depth - t, 0.0) * beam["length"]
                        drop = max(depth - t, 0.0)
                        concrete["beam"] += beam["b"] * drop * beam["length"]
                        # the sides below the slab; the bottom lies in the slab soffit already, so it is
                        # shown apart (보 밑면) but booked under the soffit's form
                        area = (2 * drop + (0.0 if slab_area > 0 else beam["b"])) * beam["length"]
                        form["plywood" if kind == "basement" else "al_vertical"] += area
                        parts["beam_side"] += 2 * drop * beam["length"]
                        if drop > 0:
                            parts["beam_bottom"] += beam["b"] * beam["length"]
                    if slab_area > 0:  # the soffit's share under the beams, never more than the soffit
                        parts["beam_bottom"] = min(parts["beam_bottom"], soffit)
                    if guessed:
                        notes.append(f"보 {guessed:.0f}m는 춤이 도면에 없어 {beam_mm:.0f}mm로 봤어요")
                        used.append(("beam_depth", "일람표에 춤이 없는 보", said(f"춤 {beam_mm:.0f}mm", beam_from), guessed_concrete,
                                     "보 일람표에 단면이 있으면 그 값을 써요", beam_mm, beam_from == "person"))
            elif slab_area <= 0 and key == "PHR":
                notes.append(f"옥탑 지붕 위 벽은 난간벽으로 보고 높이 {height:.1f}m로 봤어요")
            elif slab_area <= 0 and on_top:  # an open roof: nothing stands over it
                if not level.get("height_note"):
                    notes.append(f"지붕 위 벽은 난간벽으로 보고 높이 {height:.1f}m로 봤어요")
            elif slab_area <= 0:
                storey_gaps.append({"kind": "no_plan_above"})
                notes.append("위층 평면이 없어 이 층 위 슬래브·보는 빠졌어요")
            if not links:
                notes.append("보와 기둥 구분은 AI 판독 뒤 일람표로 채워져요")
            # people's fixes: walls and columns drawn on this storey's plan, beams on the plan above
            fixes = [e for e in fixes_by_plan.get(vplan.get("id"), []) if e["kind"] != "beam"]
            if above is not None and hplan_id:
                fixes += [e for e in fixes_by_plan.get(hplan_id, []) if e["kind"] == "beam"]
            fixed = None
            if fixes:
                added_concrete = added_form = 0.0
                for fix in fixes:
                    concrete_part, form_part = quantity_edits.effect(fix, kind, wall_h, t)
                    for k, v in concrete_part.items():
                        concrete[k] = max(concrete.get(k, 0.0) + v, 0.0)
                        added_concrete += v
                    for k, v in form_part.items():
                        form[k] = max(form.get(k, 0.0) + v, 0.0)
                        added_form += v
                notes.append(quantity_edits.note(fixes, added_concrete, added_form))
                fixed = {"count": len(fixes), "concrete": round(added_concrete, 2), "formwork": round(added_form, 2)}
            edge_h = float(level["parapet"]) if level.get("parapet") and roof_parapet_from != "person" else roof_parapet_m
            if parapet_here > 0 and edge_h > 0:
                # the roof edge of the storey below: no wall drawn on it, so a parapet (both faces formed)
                parapet_concrete = parapet_here * edge_h * ROOF_PARAPET_T
                concrete["wall"] += parapet_concrete
                form["euro"] += 2 * parapet_here * edge_h
                notes.append(f"옥상 가장자리 {parapet_here:.0f}m에 난간벽(파라펫) 높이 {edge_h:.1f}m·두께 "
                             f"{ROOF_PARAPET_T * 1000:.0f}mm를 넣었어요 (지붕 평면에 그 벽이 없어요)")
                used.append(("roof_parapet", "옥상 난간벽(파라펫) 높이",
                             f"{edge_h:.1f}m (단면도 치수)" if level.get("parapet") and roof_parapet_from != "person"
                             else said(f"{edge_h:.1f}m", roof_parapet_from),
                             parapet_concrete, "도면의 난간 높이로 바꿔 주세요 (0이면 빼요)", round(edge_h, 2),
                             roof_parapet_from == "person"))
            concrete["total"] = sum(concrete[k] for k in CONCRETE_KEYS)
            form["total"] = sum(form[k] for k in FORM_KEYS)
            if slab_area > 0 and thickness_note is None:
                used.append(("slab_thickness", "슬래브 두께", said(f"{t * 1000:.0f}mm", slab_from), concrete["slab"],
                             "슬래브 배근도·일람표가 연결되면 그 두께를 써요", round(t * 1000), slab_from == "person"))
            if key == "PHR" and above is None and concrete["wall"] > 0:
                used.append(("parapet", "옥탑 지붕 위 난간벽 높이", said(f"{height:.1f}m", parapet_from if parapet_m else "assumed"),
                             concrete["wall"], "", round(height, 2), parapet_from == "person"))
            for item_key, label, value, amount, change, raw, person in used:
                assumed.add(item_key, label, value, name, level.get("label") or key, amount, CONCRETE, change, counted=not approximate,
                            raw=raw, person=person)
            rows.append({
                "key": key, "label": level.get("label") or key, "height": round(height, 3),
                "elevation": round(float(level["elev"]), 3) if level.get("elev") is not None else None,
                "height_from": level.get("height_from") or "drawing",
                "sheets": {"vertical": level.get("sheet"), "horizontal": above.get("sheet") if above else None},
                "concrete": _round(concrete, 2), "formwork": _round(form, 2),
                "measures": {"vertical_area": round(vertical_area, 2), "faces": round(faces, 1),
                             "outside_faces": round(outside, 1), "slab_area": round(slab_area, 1),
                             "window_gaps": round(gaps, 1), "opening_height": opening_used,
                             **({"roof_parapet": {"m": round(parapet_here, 2), "h": round(edge_h, 2), "t": ROOF_PARAPET_T}}
                                if parapet_here > 0 and edge_h > 0 else {}),
                             **({"outer_form": round(outer_form, 2)} if outer_form else {})},
                **({"form_parts": _round(parts, 2)} if any(parts.values()) else {}),
                "approximate": approximate, "notes": notes, "fixed": fixed, "beams_from": beams_from,
                "columns_from": columns_from, **({"gaps": storey_gaps} if storey_gaps else {}),
                **({"beam_draw": beam_draw} if beam_draw else {}),
            })
        _flag_sparse_walls(name, levels, rows)
        buildings.append(dict({"name": building.get("name"), "rows": rows}, **_building_totals(rows)))
    from . import quantity_site_works as works
    try:  # the earthwork and the outside never cost the takeoff its rows
        earth = works.earthwork(buildings, all_buildings, host_name, match, overrides, learned, excavation, assumed)
        outside_works = works.exterior(buildings, match, overrides, assumed, all_buildings)
    except Exception as exc:
        earth, outside_works = {"error": str(exc)[:200], "groups": []}, {"error": str(exc)[:200], "buildings": []}
    _basement_outer_forms(buildings, (earth or {}).get("method"), overrides, assumed, learned)
    return {
        "version": TAKEOFF_VERSION, "rule": "N층 = N층 벽·기둥 + N+1층 바닥 슬래브·보",
        "earthwork": earth, "exterior": outside_works,
        "assumptions": {"slab_thickness": slab_mm / 1000.0, "beam_depth_default": beam_depth,
                        "window_height": window_m},
        "overrides": overrides,
        "uses_schedules": bool(project_links), "buildings": buildings, "assumed": _assumed_items(assumed, overrides),
        "not_included": ["기초 피트·단차", "발코니 쪽 개구부 위·아래 벽 일부"],
    }
