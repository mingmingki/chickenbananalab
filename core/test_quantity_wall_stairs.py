"""Stairs drawn on the wall layer: counted as stairs, not as walls standing tread to tread."""
import math

from django.test import SimpleTestCase

from core import quantity_floor_views as views


def turned(lines, degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return [[(x * c - y * s, x * s + y * c) for x, y in line] for line in lines]


def box(x0, y0, x1, y1):
    return [[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]]


def flight(x0, y0, count=9, step=0.26, width=1.25):
    """Treads running up in x, each line drawn twice (step and nosing)."""
    out = []
    for i in range(count):
        for shift in (0.0, 0.02):
            out.append([(x0 + i * step + shift, y0), (x0 + i * step + shift, y0 + width)])
    return out


def stairwell():
    """A room of 0.2 m walls with two flights, a double handrail between them and an arrow."""
    walls = box(0, 0, 5, 3.0) + box(0.2, 0.2, 4.8, 2.8)
    rail = [[(1.0, 1.46), (3.1, 1.46)], [(1.0, 1.54), (3.1, 1.54)]]
    arrow = [[(1.1, 0.8), (3.0, 0.8)], [(1.1, 0.8), (1.25, 0.9)], [(1.1, 0.8), (1.25, 0.7)]]
    return walls, flight(1.0, 0.2) + flight(1.0, 1.55) + rail + arrow


def model(lines):
    paths = []
    for line in lines:
        points = [(x * 1000.0 + 5000, y * 1000.0 + 5000) for x, y in line]
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        paths.append(("wall", min(xs), min(ys), max(xs), max(ys), points))
    return views._plan_model(paths, (0, 0, 40000, 40000))


class WallLayerStairTests(SimpleTestCase):
    def test_the_treads_become_a_stair_and_the_walls_round_them_stay(self):
        walls, stair = stairwell()
        for degrees in (0, 9.5, 90, 133):
            with self.subTest(degrees=degrees):
                left, stairs = views._wall_layer_stairs(turned(walls + stair, degrees))
                length = lambda lines: sum(math.dist(a, b) for line in lines for a, b in zip(line, line[1:]))
                self.assertAlmostEqual(length(left), length(walls), places=3)
                self.assertEqual(len(stairs), len(stair))

    def test_the_stairwell_is_not_solid_concrete(self):
        walls, stair = stairwell()
        plain, drawn = model(walls)["measure"], model(walls + stair)["measure"]
        self.assertAlmostEqual(drawn["area"], plain["area"], delta=0.05)
        self.assertAlmostEqual(drawn["area"], 5 * 3 - 4.6 * 2.6, delta=0.1)
        self.assertEqual(plain["stairs"], [])
        self.assertEqual(len(drawn["stairs"]), 1)
        self.assertAlmostEqual(drawn["stairs"][0], 2.1 * 2.6, delta=0.3)

    def test_walls_and_other_rows_of_lines_are_left_alone(self):
        rows = {
            "벽 네 개": [l for i in range(4) for l in box(i * 3, 0, i * 3 + 0.2, 3)],
            "간격이 넓은 벽": [[(i * 0.6, 0), (i * 0.6, 2)] for i in range(9)],
            "간격이 고르지 않은 선": [[(x, 0), (x, 2)] for x in (0, 0.24, 0.55, 0.80, 1.12, 1.36, 1.68)],
            "길이가 다른 선": [[(i * 0.26, 0), (i * 0.26, 1 + i * 0.3)] for i in range(9)],
            "다섯 줄": flight(0, 0, count=5),
            "긴 선": [[(i * 0.26, 0), (i * 0.26, 9)] for i in range(9)],
        }
        for name, lines in rows.items():
            with self.subTest(name=name):
                self.assertIsNone(views._wall_layer_stairs(lines))
