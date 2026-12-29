"""Floor-by-floor takeoff: wall sections measured on CAD lines, rows by the floor rule, API, Excel."""
import io
import json
import tempfile
from pathlib import Path

import numpy as np
import openpyxl
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from core import quantity_floor_takeoff as ft
from core import quantity_floor_views as fv
from core import quantity_views as views

HOME = Path(__file__).with_name("templates").joinpath("core", "home.html")


def box(x0, y0, x1, y1):
    return [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)]


class WallMeasureTests(SimpleTestCase):
    def test_a_closed_wall_gives_its_section_and_both_faces(self):
        measured = ft.measure_walls(box(0, 0, 5, 0.2))
        self.assertAlmostEqual(measured["area"], 1.0, delta=0.06)
        self.assertAlmostEqual(measured["faces"], 10.4, delta=0.5)

    def test_rooms_between_walls_are_not_counted(self):
        # a 4 x 3 m room drawn as the inner faces of four 0.2 m walls
        lines = box(0, 0, 4.4, 3.4) + box(0.2, 0.2, 4.2, 3.2)
        measured = ft.measure_walls(lines)
        self.assertAlmostEqual(measured["area"], 4.4 * 3.4 - 4.0 * 3.0, delta=0.15)

    def test_a_stair_break_line_on_the_wall_layer_is_not_a_wall(self):
        # a stairwell's 200 mm walls round a 1.3 x 1.9 m flight, its break line drawn corner to
        # corner on the wall layer: the two thin triangles are no wall sections
        walls = box(0, 0, 1.7, 2.3) + box(0.2, 0.2, 1.5, 2.1)
        plain = ft.measure_walls(walls)["area"]
        broken = walls + [(0.2, 0.2, 1.5, 2.1)]
        self.assertEqual(ft.lone_slants(broken), {len(walls)})
        self.assertAlmostEqual(ft.measure_walls(broken)["area"], plain, delta=0.05)

    def test_a_slanted_wall_keeps_both_faces(self):
        # a 200 mm wall at 30 degrees between two straight walls: its faces are parallel twins
        import math
        dx, dy = math.cos(math.radians(30)), math.sin(math.radians(30))
        nx, ny = -dy * 0.2, dx * 0.2
        lines = box(-3, -0.1, 0, 0.1) + [(0, -0.1 + 0, 4 * dx, 4 * dy - 0.1), (nx, ny - 0.1, 4 * dx + nx, 4 * dy + ny - 0.1)]
        self.assertEqual(ft.lone_slants(lines), set())

    def test_an_open_wall_end_is_closed_before_measuring(self):
        lines = [(0, 0, 5, 0), (0, 0.2, 5, 0.2), (0, 0, 0, 0.2)]  # the right end line is missing
        self.assertEqual(len(ft.wall_caps(lines)), 1)
        self.assertAlmostEqual(ft.measure_walls(lines)["area"], 1.0, delta=0.06)

    def test_collinear_wall_ends_across_a_door_are_not_joined(self):
        lines = [(0, 0, 2, 0), (3, 0, 5, 0)]
        self.assertEqual(ft.wall_caps(lines), [])

    def test_outside_faces_use_the_building_outline(self):
        lines = box(0, 0, 4.4, 3.4) + box(0.2, 0.2, 4.2, 3.2)
        outside = lambda x, y: not (0 <= x <= 4.4 and 0 <= y <= 3.4)
        measured = ft.measure_walls(lines, outside)
        self.assertAlmostEqual(measured["outside_faces"], 2 * (4.4 + 3.4), delta=0.6)
        self.assertAlmostEqual(measured["faces"], 2 * (4.4 + 3.4) + 2 * (4.0 + 3.0), delta=1.0)

    def test_an_opening_between_outer_walls_on_one_line_is_found(self):
        # a 10 x 6 m building: the bottom wall has a 1.5 m window, the slab edge runs across it
        lines = [(0, 0, 4, 0), (0, 0.2, 4, 0.2), (4, 0, 4, 0.2), (5.5, 0, 10, 0), (5.5, 0.2, 10, 0.2), (5.5, 0, 5.5, 0.2),
                 (0, 0, 0, 6), (0.2, 0.2, 0.2, 5.8), (10, 0, 10, 6), (9.8, 0.2, 9.8, 5.8),
                 (0, 6, 10, 6), (0.2, 5.8, 9.8, 5.8)]
        outside = lambda x, y: not (0 <= x <= 10 and 0 <= y <= 6)
        measured = ft.measure_walls(lines, outside)
        self.assertAlmostEqual(measured["window_gaps"], 1.5, delta=0.01)
        self.assertAlmostEqual(measured["window_gap_area"], 1.5 * 0.2, delta=0.03)
        self.assertEqual(ft.measure_walls(lines)["window_gaps"], 0)  # no outline, no openings

    def test_grid_algebra_never_overwrites_its_inputs(self):
        a = np.zeros((5, 5), bool)
        a[2, 2] = True
        before = a.copy()
        ft._or(a, ft._shift(a, 1, 0))
        ft._and(a, ft._not(a))
        ft._dil8(a)
        self.assertTrue(np.array_equal(a, before))

    def test_an_opening_cross_and_a_stair_give_hull_areas(self):
        cross = [(0, 0, 2, 2.5), (0, 2.5, 2, 0)]
        self.assertEqual(ft.cluster_areas(cross, margin=0.05, min_area=0.3), [5.0])
        treads = [(10, y / 4, 12.5, y / 4) for y in range(0, 21)]  # 2.5 x 5 m of treads
        self.assertAlmostEqual(ft.cluster_areas(treads, margin=0.4, min_area=4.0)[0], 12.5, delta=0.1)


    def test_a_very_large_deck_keeps_its_thin_walls(self):
        # 230 x 200 m: on a grid of 6 million cells the two faces of a 200 wall run together
        lines = box(0, 0, 230, 200) + box(0.2, 0.2, 229.8, 199.8)
        for i in range(1, 20):
            x = i * 11.03
            lines += box(x, 10, x + 0.2, 190)
        area = 2 * (230 + 199.6) * 0.2 + 19 * 180 * 0.2
        measured = ft.measure_walls(lines)
        self.assertAlmostEqual(measured["area"], area, delta=0.05 * area)
        self.assertLessEqual(measured["cell"], 0.05)


class PlanModelTests(SimpleTestCase):
    def test_the_plan_model_carries_the_takeoff_measures(self):
        def path(category, points):
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            return (category, min(xs), min(ys), max(xs), max(ys), points)
        mm = lambda pts: [(x * 1000, y * 1000) for x, y in pts]
        paths = [path("wall", mm([(0, 0), (10, 0), (10, 0.2), (0, 0.2), (0, 0)])),
                 path("wall", mm([(0, 6), (10, 6), (10, 6.2), (0, 6.2), (0, 6)])),
                 path("outline", mm([(0, 0), (0, 6.2)])), path("outline", mm([(10, 0), (10, 6.2)])),
                 path("open", mm([(4, 2), (6, 4)])), path("open", mm([(4, 4), (6, 2)]))]
        model = fv._plan_model(paths, (-1000, -1000, 11000, 7200))
        measure = model["measure"]
        self.assertAlmostEqual(measure["area"], 4.0, delta=0.2)
        self.assertEqual(measure["openings"], [4.0])
        self.assertAlmostEqual(measure["outline"], 12.4, delta=0.01)
        self.assertGreater(measure["outside_faces"], 15)

    def test_plans_drawn_apart_in_one_frame_are_measured_one_by_one(self):
        lines = [list(s) for s in box(0, 0, 10, 8) + box(30, 0, 34, 4)]
        lines += [[0, 4, 10, 4]] * 10 + [[30, 2, 34, 2]] * 10  # enough lines to count as plans
        self.assertEqual([round(a) for a in fv._separate_slabs(lines)], [84, 18])


def plan(slab_area, area, faces=100.0, outside=40.0, outline=20.0, approximate=False, openings=(), stairs=(), sub=None):
    data = {"slab_area": slab_area, "slab_approximate": approximate,
            "measure": {"area": area, "faces": faces, "outside_faces": outside, "outline": outline,
                        "col_area": 0, "col_perimeter": 0, "openings": list(openings), "stairs": list(stairs)}}
    if sub:
        data["sub_slabs"] = sub
    return data


def level(key, plan_index, height=2.85, sheet=None):
    return {"key": key, "label": key + "층", "elev": 0, "height": height, "plan": plan_index, "sheet": sheet}


class FloorRuleTests(SimpleTestCase):
    def model(self):
        plans = [plan(900, 50, approximate=True), plan(500, 30, openings=[5], stairs=[10]),
                 plan(460, 28), plan(60, 8, approximate=True, sub=[45.0, 20.0])]
        levels = [level("B1", 0, 3.5, "S-1"), level("1", 1, sheet="S-2"), level("2", 2, sheet="S-3"),
                  level("3", 2, sheet="S-3"), level("R", 3, sheet="S-4")]
        return {"buildings": [{"name": "101동", "levels": levels, "plans": plans}]}

    def rows(self, links=None):
        return {r["key"]: r for r in ft.build_takeoff(self.model(), links)["buildings"][0]["rows"]}

    def test_a_storey_takes_its_walls_and_the_slab_of_the_floor_above(self):
        rows = self.rows()
        one = rows["1"]
        self.assertAlmostEqual(one["concrete"]["wall"], 30 * (2.85 - 0.21), places=1)
        self.assertEqual(one["sheets"], {"vertical": "S-2", "horizontal": "S-3"})
        self.assertAlmostEqual(one["concrete"]["slab"], 460 * 0.21, places=1)
        self.assertAlmostEqual(one["formwork"]["gang"], 40 * 2.64 + (40 + 20) * 0.21, places=1)
        self.assertAlmostEqual(one["formwork"]["al_vertical"], 60 * 2.64, places=1)
        self.assertAlmostEqual(one["formwork"]["al_horizontal"], 460 - 30, places=1)

    def test_basements_are_approximate_and_left_out_of_the_totals(self):
        take = ft.build_takeoff(self.model())["buildings"][0]
        basement = [r for r in take["rows"] if r["key"] == "B1"][0]
        self.assertTrue(basement["approximate"])
        self.assertGreater(basement["formwork"]["euro"], 0)
        ground = sum(r["concrete"]["total"] for r in take["rows"] if not r["approximate"])
        self.assertAlmostEqual(take["totals"]["concrete"]["total"], ground, places=0)
        self.assertGreater(take["approximate_totals"]["concrete"]["total"], 0)

    def test_the_slab_under_a_roof_sheet_covers_the_storey_below(self):
        rows = self.rows()
        self.assertAlmostEqual(rows["3"]["concrete"]["slab"], 460 * 0.21, places=1)  # not 45 m² from the sheet
        self.assertAlmostEqual(rows["R"]["concrete"]["slab"], 20 * 0.21, places=1)   # penthouse roof: smallest plan

    def test_a_set_back_floor_above_keeps_this_storeys_slab(self):
        model = self.model()
        model["buildings"][0]["plans"][2]["slab_area"] = 300  # floor 2 set back against floor 1 (485 net)
        rows = {r["key"]: r for r in ft.build_takeoff(model)["buildings"][0]["rows"]}
        self.assertAlmostEqual(rows["1"]["concrete"]["slab"], (500 - 5 - 10) * 0.21, places=1)

    def test_schedules_give_beam_and_column_sizes(self):
        links = {
            "plans": [{"drawing_number": "S-3", "kind": "floor_plan", "section": "101동",
                       "geometry": {"beams": {"unlabelled": {"widths": {"400": 2000}}}}},
                      {"drawing_number": "S-2", "kind": "floor_plan", "section": "101동"}],
            "schedule_rows": [[{"values": {"size": "500 X 1,300"}}], [{"values": {"size": "400 X 900"}}]],
            "marks": [
                {"category": "beams", "mark": "TG1", "specs": [{"rows": 0}],
                 "occurrences": [{"plan": 0, "count": 1, "measured": {"widths": {"500": 10000}}}]},
                {"category": "columns", "mark": "C1", "specs": [{"rows": 1}], "occurrences": [{"plan": 1, "count": 5}]},
            ],
        }
        one = self.rows(links)["1"]
        self.assertAlmostEqual(one["concrete"]["column"], 5 * 0.4 * 0.9 * 2.64, places=1)
        self.assertAlmostEqual(one["concrete"]["wall"], (30 - 1.8) * 2.64, places=1)
        expected_beams = 0.5 * (1.3 - 0.21) * 10 + 0.4 * (0.6 - 0.21) * 2
        self.assertAlmostEqual(one["concrete"]["beam"], expected_beams, places=2)
        self.assertTrue(any("춤이 도면에 없어" in n for n in one["notes"]))
        # what the 3D draws each beam with: the depth of its mark, else of its width
        draw = one["beam_draw"]
        self.assertEqual(draw["marks"], {"TG1": [0.5, 1.3]})
        self.assertIn([0.5, 1.3, 10.0, 1], draw["sizes"])
        self.assertEqual(draw["default"], 0.6)

    def test_beam_bottoms_lie_in_the_slab_soffit(self):
        links = {
            "plans": [{"drawing_number": "S-3", "kind": "floor_plan", "section": "101동"},
                      {"drawing_number": "S-2", "kind": "floor_plan", "section": "101동"}],
            "schedule_rows": [[{"values": {"size": "500 X 1,300"}}]],
            "marks": [{"category": "beams", "mark": "TG1", "specs": [{"rows": 0}],
                       "occurrences": [{"plan": 0, "count": 1, "measured": {"widths": {"500": 10000}}}]}],
        }
        one = self.rows(links)["1"]
        sides = 2 * (1.3 - 0.21) * 10  # the bottom (0.5 x 10 m) is in the 460 - 30 m² soffit
        self.assertAlmostEqual(one["formwork"]["al_horizontal"], 460 - 30, places=1)
        self.assertAlmostEqual(one["formwork"]["al_vertical"], 60 * 2.64 + sides, places=1)

    def test_basement_outer_walls_are_cast_against_the_shoring(self):
        b1 = lambda take: next(r for r in take["buildings"][0]["rows"] if r["key"] == "B1")  # noqa: E731
        wall_h = 3.5 - 0.21
        shored = ft.build_takeoff(self.model(), excavation="CIP등 흙막이공사")
        self.assertAlmostEqual(b1(shored)["formwork"]["euro"], (100 - 40) * wall_h, places=1)  # 40 m outer face: no form
        self.assertTrue(any("합벽" in n for n in b1(shored)["notes"]))
        item = next(a for a in shored["assumed"] if a["key"] == "basement_outer_form")
        self.assertEqual(item["edit"]["value"], "한 면 (흙막이 합벽)")
        self.assertAlmostEqual(item["amount"], 40 * wall_h, places=1)
        open_cut = ft.build_takeoff(self.model(), excavation="오픈컷")
        self.assertAlmostEqual(b1(open_cut)["formwork"]["euro"], 100 * wall_h, places=1)
        person = ft.build_takeoff(self.model(), excavation="CIP등 흙막이공사", overrides={"basement_outer_form": "양면"})
        self.assertAlmostEqual(b1(person)["formwork"]["euro"], 100 * wall_h, places=1)
        # what enough other jobs chose is used where the method leaves it open, never over an open cut
        learned = ft.build_takeoff(self.model(), excavation="CIP등 흙막이공사", learned={"override:basement_outer_form": "양면"})
        self.assertAlmostEqual(b1(learned)["formwork"]["euro"], 100 * wall_h, places=1)
        self.assertIn("다른 현장 입력값", next(a for a in learned["assumed"] if a["key"] == "basement_outer_form")["value"])
        open_learned = ft.build_takeoff(self.model(), excavation="오픈컷", learned={"override:basement_outer_form": "한 면 (흙막이 합벽)"})
        self.assertAlmostEqual(b1(open_learned)["formwork"]["euro"], 100 * wall_h, places=1)
        take = person["buildings"][0]
        self.assertAlmostEqual(take["approximate_totals"]["formwork"]["total"],
                               sum(r["formwork"]["total"] for r in take["rows"] if r["approximate"]), places=0)

    def test_openings_add_the_wall_above_and_below_and_stairs_are_estimated(self):
        model = self.model()
        model["buildings"][0]["plans"][1]["measure"].update(window_gaps=20.0, window_gap_area=4.0)
        one = {r["key"]: r for r in ft.build_takeoff(model)["buildings"][0]["rows"]}["1"]
        left = 2.85 - 0.21 - ft.WINDOW_HEIGHT
        self.assertAlmostEqual(one["concrete"]["wall"], 30 * 2.64 + 4.0 * left, places=2)
        self.assertAlmostEqual(one["formwork"]["gang"], 40 * 2.64 + 20 * left + (40 + 20) * 0.21, places=1)
        self.assertAlmostEqual(one["concrete"]["stair"], 10 * ft.STAIR_CONCRETE_PER_M2, places=2)
        self.assertAlmostEqual(one["formwork"]["stair"], 10 * ft.STAIR_FORM_PER_M2, places=2)
        self.assertTrue(any("개구부" in n for n in one["notes"]))

    def test_a_floor_without_stair_lines_takes_the_nearest_drawn_stair(self):
        rows = {r["key"]: r for r in ft.build_takeoff(self.model())["buildings"][0]["rows"]}
        # floor 2 draws no stair; floor 1's 10 m² stacks above it
        self.assertAlmostEqual(rows["2"]["concrete"]["stair"], 10 * ft.STAIR_CONCRETE_PER_M2, places=2)
        self.assertTrue(any("계단 선이 없어" in n for n in rows["2"]["notes"]))
        self.assertEqual(rows["B1"]["concrete"]["stair"], 0)  # basements keep to their own plans

    def test_a_towers_stair_runs_down_its_basements_and_grows_with_the_storey_height(self):
        model = self.model()
        model["buildings"][0]["kind"] = "tower"
        model["buildings"][0]["levels"][1]["height"] = 4.0  # a tall ground floor under 2.85 m floors
        rows = {r["key"]: r for r in ft.build_takeoff(model)["buildings"][0]["rows"]}
        self.assertAlmostEqual(rows["2"]["concrete"]["stair"], 10 * ft.STAIR_CONCRETE_PER_M2, places=2)
        self.assertAlmostEqual(rows["1"]["concrete"]["stair"], 10 * ft.STAIR_CONCRETE_PER_M2 * 4.0 / 2.85, places=2)
        self.assertAlmostEqual(rows["B1"]["concrete"]["stair"], 10 * ft.STAIR_CONCRETE_PER_M2 * 3.5 / 2.85, places=2)
        self.assertAlmostEqual(rows["B1"]["formwork"]["stair"], 10 * ft.STAIR_FORM_PER_M2 * 3.5 / 2.85, places=2)
        self.assertTrue(any("층고 3.5m" in n for n in rows["B1"]["notes"]))

    def test_the_window_schedule_height_replaces_the_assumed_opening_height(self):
        model = self.model()
        model["buildings"][0]["plans"][1]["measure"].update(window_gaps=20.0, window_gap_area=4.0)
        listed = ft.build_takeoff(model, opening_heights={("101동", "1"): 1.5})
        one = {r["key"]: r for r in listed["buildings"][0]["rows"]}["1"]
        self.assertAlmostEqual(one["concrete"]["wall"], 30 * 2.64 + 4.0 * (2.64 - 1.5), places=2)
        self.assertTrue(any("개구부 높이 1.5m 창호일람표" in n for n in one["notes"]))
        self.assertNotIn("window_height", {a["key"] for a in listed["assumed"]})
        # the building's own height serves its storeys without an architectural plan
        whole = ft.build_takeoff(model, opening_heights={("101동", None): 1.2})
        one = {r["key"]: r for r in whole["buildings"][0]["rows"]}["1"]
        self.assertAlmostEqual(one["concrete"]["wall"], 30 * 2.64 + 4.0 * (2.64 - 1.2), places=2)
        # a height a person set wins over the schedule
        person = ft.build_takeoff(model, overrides={"window_height": 2.0}, opening_heights={("101동", "1"): 1.5})
        one = {r["key"]: r for r in person["buildings"][0]["rows"]}["1"]
        self.assertAlmostEqual(one["concrete"]["wall"], 30 * 2.64 + 4.0 * (2.64 - 2.0), places=2)

    def test_columns_labelled_only_on_the_column_layout_sheets(self):
        # 구미공단4: 지하1층 구조평면도 labels the beams, the 주심도 set (whole floor + enlarged parts) the columns
        links = {
            "plans": [{"drawing_number": "S-2", "kind": "floor_plan", "section": "101동", "levels": ["1"]},
                      {"drawing_number": "S-608", "kind": "floor_plan", "section": "101동", "levels": ["1"],
                       "drawing_title": "지상1층 주심도"},
                      {"drawing_number": "S-609", "kind": "floor_plan", "section": "101동", "levels": ["1"],
                       "drawing_title": "지상1층 상세주심도-1"},
                      {"drawing_number": "S-610", "kind": "floor_plan", "section": "101동", "levels": ["1"],
                       "drawing_title": "지상1층 상세주심도-2"},
                      {"drawing_number": "S-611", "kind": "floor_plan", "section": "102동", "levels": ["1"],
                       "drawing_title": "102동 지상1층 주심도"}],
            "schedule_rows": [[{"values": {"size": "400 X 900"}}]],
            "marks": [{"category": "columns", "mark": "C1", "specs": [{"rows": 0}],
                       "occurrences": [{"plan": 1, "count": 3}, {"plan": 2, "count": 2}, {"plan": 3, "count": 2},
                                       {"plan": 4, "count": 9}]}],
        }
        # the enlarged parts overlap at their edges: the whole-floor sheet counts each column once
        self.assertEqual(ft.column_layout_sheets(links, "101동", "S-2", "1"), ["S-608"])
        one = self.rows(links)["1"]
        self.assertAlmostEqual(one["concrete"]["column"], 3 * 0.4 * 0.9 * 2.64, places=1)
        self.assertEqual(one["columns_from"]["sheets"], ["S-608"])
        self.assertTrue(any("기둥 배치 도면(S-608)" in n for n in one["notes"]))
        # a whole-floor sheet labelling only a few columns gives way to its enlarged parts
        links["marks"][0]["occurrences"][0]["count"] = 1
        self.assertEqual(ft.column_layout_sheets(links, "101동", "S-2", "1"), ["S-609", "S-610"])
        # another structure's 주심도 (the entrance gate's) never stands in for the building's
        self.assertTrue(ft._other_structure("주출입문주 주심도, 지붕층 구조 평면도"))
        self.assertFalse(ft._other_structure("102동  지하2층 상세 주심도"))

    def test_schedule_sizes_read_millimetres(self):
        self.assertEqual(ft._size("500 X 1,300"), (0.5, 1.3))
        self.assertEqual(ft._size("180 X 건축치수"), (0.18, None))


class PodiumSplitTests(SimpleTestCase):
    def test_tower_outlines_on_a_podium_plan_become_regions(self):
        walls = [box(0, 0, 20, 0.3), box(30, 0, 50, 0.3)]
        walls = [[(a, b), (c, d)] for seg in walls for a, b, c, d in seg]
        above = [[(-1, -1), (10, -1)], [(10, -1), (10, 10)], [(10, 10), (-1, 10)], [(-1, 10), (-1, -1)]]
        measured = ft.measure_plan(walls, [], [], [], above=above, slab_rects=[[0, 0, 50, 20]])
        region = measured["regions"][0]
        self.assertEqual(region["hull_area"], 121.0)
        self.assertAlmostEqual(region["slab_area"], 100.0, places=1)
        # only the wall part inside the outline: half of the first of two equal walls
        self.assertAlmostEqual(region["area"], measured["area"] / 4, delta=0.1)
        self.assertAlmostEqual(measured["area"], 40 * 0.3, delta=0.9)

    def model(self):
        region = {"hull_area": 700.0, "area": 20.0, "faces": 100.0, "col_area": 0, "col_perimeter": 0, "slab_area": 650.0}
        podium = {"name": "주차장", "levels": [level("B1", 0, 3.5, "P-1"), level("R", 1, 3.0, "P-2")],
                  "plans": [plan(3000, 80, faces=500, outside=100) | {"measure": dict(plan(3000, 80, faces=500, outside=100)["measure"], regions=[region])},
                            plan(2000, 10)]}
        tower = {"name": "101동", "levels": [level("B1", 0, 5.0, "T-1"), level("1", 1, sheet="T-2"), level("2", 1, sheet="T-2")],
                 "plans": [plan(2800, 60, approximate=True), plan(600, 30) | {"hull_area": 690.0}]}
        return {"buildings": [tower, podium]}

    def test_a_tower_takes_its_part_of_the_podium_and_the_podium_keeps_the_rest(self):
        self.assertEqual(ft.tower_regions(self.model()["buildings"]), ("주차장", {"101동": 0}))
        take = {b["name"]: {r["key"]: r for r in b["rows"]} for b in ft.build_takeoff(self.model())["buildings"]}
        tower, podium = take["101동"]["B1"], take["주차장"]["B1"]
        self.assertFalse(tower["approximate"])
        self.assertAlmostEqual(tower["concrete"]["wall"], 20 * (5.0 - 0.21), places=1)  # the tower's own storey height
        self.assertAlmostEqual(podium["measures"]["vertical_area"], 80 - 20, places=1)
        self.assertFalse(podium["approximate"])
        self.assertAlmostEqual(tower["concrete"]["slab"], 600 * 0.21, places=1)  # the tower's own ground floor

    def test_the_tower_mat_is_its_part_of_the_deck_unless_the_deck_stops_at_it(self):
        model = self.model()
        model["buildings"][0]["plans"][0] = plan(640, 60)  # the tower's own closed basement outline
        foundation = {b["name"]: b["rows"][0] for b in ft.build_takeoff(model)["buildings"]}
        self.assertAlmostEqual(foundation["101동"]["foundation"]["area"], 650.0, places=1)  # the deck under it
        model["buildings"][1]["plans"][0]["measure"]["regions"][0]["slab_area"] = 40.0  # the deck stops at the tower
        foundation = {b["name"]: b["rows"][0] for b in ft.build_takeoff(model)["buildings"]}
        self.assertAlmostEqual(foundation["101동"]["foundation"]["area"], 640.0, places=1)
        self.assertAlmostEqual(foundation["주차장"]["foundation"]["area"], 3000 - 40, places=1)

    def test_deck_walls_the_towers_own_plan_does_not_raise_stop_at_the_deck_roof(self):
        model = self.model()
        rise = [[a, b, c, d, 1] for a, b, c, d in box(0, 0, 20, 0.3)]  # its own plan: these go on up
        model["buildings"][0]["plans"][0]["rise"] = {"from": 3.5, "walls": rise, "cols": []}
        up = ft.measure_walls(ft._segments_of([[[a, b], [c, d]] for a, b, c, d, _f in rise]))["area"]
        take = {b["name"]: {r["key"]: r for r in b["rows"]} for b in ft.build_takeoff(model)["buildings"]}
        tower = take["101동"]["B1"]
        self.assertAlmostEqual(tower["concrete"]["wall"], up * (5.0 - 0.21) + (20 - up) * (3.5 - 0.21), places=1)
        self.assertTrue(any("1층 바닥까지 올라가는 벽" in n for n in tower["notes"]))
        # its own plan raising a few walls only (under a quarter): which go up is not drawn, all go up
        model["buildings"][0]["plans"][0]["rise"]["walls"] = [[a, b, c, d, 1] for a, b, c, d in box(0, 0, 3, 0.3)]
        tower = {r["key"]: r for r in ft.build_takeoff(model)["buildings"][0]["rows"]}["B1"]
        self.assertAlmostEqual(tower["concrete"]["wall"], 20 * (5.0 - 0.21), places=1)

    def test_without_a_matching_outline_basements_stay_approximate(self):
        model = self.model()
        model["buildings"][0]["plans"][1]["hull_area"] = 5000.0
        take = {b["name"]: b for b in ft.build_takeoff(model)["buildings"]}
        self.assertTrue(take["101동"]["rows"][0]["approximate"])

    def test_an_open_podium_roof_outline_takes_the_storey_below_less_the_towers(self):
        model = self.model()
        podium = model["buildings"][1]
        region = dict(podium["plans"][0]["measure"]["regions"][0])
        podium["plans"][1] = plan(2000, 10, approximate=True)  # the roof sheet leaves its outline open
        podium["plans"][1]["measure"]["regions"] = [region]
        take = {b["name"]: {r["key"]: r for r in b["rows"]} for b in ft.build_takeoff(model)["buildings"]}
        roof_slab = take["주차장"]["B1"]["measures"]["slab_area"]
        self.assertAlmostEqual(roof_slab, 3000 - 600, places=1)  # the tower part is capped at its ground slab
        self.assertTrue(any("지붕 외곽이 열려" in n for n in take["주차장"]["B1"]["notes"]))

    def test_the_podium_roof_leaves_the_tower_walls_drawn_on_it_to_the_towers(self):
        model = self.model()
        podium = model["buildings"][1]
        region = dict(podium["plans"][0]["measure"]["regions"][0], area=4.0, faces=20.0)
        podium["plans"][1]["measure"]["regions"] = [region]
        take = {b["name"]: {r["key"]: r for r in b["rows"]} for b in ft.build_takeoff(model)["buildings"]}
        self.assertAlmostEqual(take["주차장"]["R"]["measures"]["vertical_area"], 10 - 4, places=1)
        self.assertTrue(any("각 동 1층에서" in n for n in take["주차장"]["R"]["notes"]))


def podium_links():
    """A podium and two towers: 102동's enlarged ground-floor plan also draws the podium's G1; the
    podium roof plan draws B201 inside the tower outline. B201 is in 102동's own schedule, G1 in
    the podium's (unsectioned) one, S1 is drawn twice with one number (B1 and ground floor)."""
    return {
        "plans": [{"drawing_number": "T-2", "kind": "floor_plan", "section": "102동", "levels": ["1"]},
                  {"drawing_number": "P-2", "kind": "floor_plan", "section": "주차장", "levels": ["R"]},
                  {"drawing_number": "T-9", "kind": "schedule", "section": "102동"},
                  {"drawing_number": "P-9", "kind": "schedule", "section": None},
                  {"drawing_number": "S1", "kind": "floor_plan", "section": "101동", "levels": ["B1"]},
                  {"drawing_number": "S1", "kind": "floor_plan", "section": "101동", "levels": ["1"]},
                  {"drawing_number": "T-8", "kind": "schedule", "section": "101동"}],
        "schedule_rows": [[{"values": {"size": "500 X 900"}}], [{"values": {"size": "400 X 700"}}]],
        "marks": [
            {"category": "beams", "mark": "B201", "definitions": [{"plan": 2}], "specs": [{"plan": 2, "rows": 0}],
             "occurrences": [{"plan": 0, "count": 2, "measured": {"widths": {"500": 10000}}},
                             {"plan": 1, "count": 2, "measured": {"widths": {"500": 9000}}}]},
            {"category": "beams", "mark": "G1", "definitions": [{"plan": 3}], "specs": [{"plan": 3, "rows": 1}],
             "occurrences": [{"plan": 0, "count": 5, "measured": {"widths": {"400": 30000}}},
                             {"plan": 1, "count": 9, "measured": {"widths": {"400": 60000}}}]},
            {"category": "beams", "mark": "B101", "definitions": [{"plan": 6}], "specs": [{"plan": 6, "rows": 0}],
             "occurrences": [{"plan": 4, "count": 1, "measured": {"widths": {"500": 4000}}},
                             {"plan": 5, "count": 3, "measured": {"widths": {"500": 12000}}}]},
        ],
    }


class PodiumBeamTests(SimpleTestCase):
    def test_one_number_on_two_frames_is_told_apart_by_level(self):
        links = podium_links()
        self.assertEqual(ft.sheet_plans(links, "101동", "S1"), {4, 5})
        self.assertEqual(ft.sheet_plans(links, "101동", "S1", "1"), {5})
        self.assertEqual(ft.sheet_plans(links, "101동", "S1", "3"), {4, 5})  # no frame names it: both
        self.assertEqual(sum(b["length"] for b in ft._link_members(links, "101동", "S1", "1")["beams"]), 12.0)

    def test_beams_belong_to_the_building_whose_schedule_defines_them(self):
        links = podium_links()
        towers = ["101동", "102동"]
        self.assertEqual(ft.beam_owner(links, links["marks"][0], towers), "102동")
        self.assertIsNone(ft.beam_owner(links, links["marks"][1], towers))
        self.assertTrue(ft.podium_owners(links, towers))
        tower = ft.beam_members(links, {"building": "102동", "sheet": "T-2", "level": "1", "owner": "102동", "towers": towers})
        self.assertEqual([(b["mark"], b["length"]) for b in tower["beams"]], [("B201", 10.0)])
        podium = ft.beam_members(links, {"building": "주차장", "sheet": "P-2", "level": "R", "owner": ft.PODIUM, "towers": towers})
        self.assertEqual([(b["mark"], b["length"]) for b in podium["beams"]], [("G1", 60.0)])
        half = ft.beam_members(links, {"building": "주차장", "sheet": "P-2", "level": "R", "share": 0.5})
        self.assertEqual(sum(b["length"] for b in half["beams"]), (9 + 60) / 2)

    def test_a_mark_takes_the_schedule_entry_of_its_level(self):
        links = podium_links()
        links["schedule_rows"].append([{"values": {"size": "400 X 600"}}])
        links["marks"][1]["specs"] = [{"plan": 3, "rows": 1, "schedule_mark": "2G1", "levels": ["2"]},
                                      {"plan": 3, "rows": 0, "schedule_mark": "1G1", "levels": ["1"]},
                                      {"plan": 3, "rows": 2, "schedule_mark": "-1G1", "levels": ["B1"]}]
        # the deck's roof plan says "R"; with no storey above ground on the deck, its schedules call it "1"
        self.assertEqual(ft.level_aliases(links, "주차장", "R"), ["R", "1"])
        self.assertEqual(ft.level_aliases(links, "102동", "R"), ["R"])
        roof = ft._link_members(links, "주차장", "P-2", "R")
        self.assertEqual({(b["b"], b["h"]) for b in roof["beams"] if b["mark"] == "G1"}, {(0.5, 0.9)})
        links["plans"][1]["levels"] = ["B1"]
        lower = ft._link_members(links, "주차장", "P-2", "B1")
        self.assertEqual({(b["b"], b["h"]) for b in lower["beams"] if b["mark"] == "G1"}, {(0.4, 0.6)})
        self.assertEqual({b["rows"] for b in lower["beams"] if b["mark"] == "G1"}, {2})  # rebar reads the same entry

    def test_without_schedules_of_their_own_towers_take_beams_by_slab_share(self):
        links = podium_links()
        for plan_ in links["plans"]:
            if plan_["kind"] == "schedule":
                plan_["section"] = None
        self.assertFalse(ft.podium_owners(links, ["101동", "102동"]))


class TowerBoundaryTests(SimpleTestCase):
    """A tower goes from its foundation to its top with the members that meet it; the rest is the deck's."""

    def site(self, col_area=0.0):
        region = {"hull_area": 700.0, "area": 20.0, "faces": 100.0, "col_area": col_area, "col_perimeter": 0, "slab_area": 650.0}
        parted = lambda: plan(3000, 80, faces=500, outside=100) | {"measure": dict(plan(3000, 80, faces=500, outside=100)["measure"], col_area=col_area, regions=[dict(region)])}
        deck = {"name": "주차장", "levels": [level("B2", 0, 3.5, "P-1"), level("B1", 1, 3.5, "P-2"), level("R", 2, 3.0, "P-3")],
                "plans": [parted(), parted(), plan(2000, 10)]}
        tower = {"name": "101동", "levels": [level("B2", 0, 3.5, "T-1"), level("B1", 1, 5.0, "T-2"), level("1", 2, sheet="T-3"), level("2", 2, sheet="T-3")],
                 "plans": [plan(2800, 60, approximate=True), plan(2800, 60, approximate=True), plan(600, 30) | {"hull_area": 690.0}]}
        return {"buildings": [tower, deck]}

    def links(self, copies=True):
        beam = lambda mark, on, copy, metres, rows: {
            "category": "beams", "mark": mark, "definitions": [{"plan": 2}], "specs": [{"plan": 2, "rows": rows}],
            "occurrences": [{"plan": on, "count": 3, "measured": {"widths": {"500": metres * 1000}}}],
            "reference_copies": [{"plan": copy, "count": 1, "measured": {"widths": {"500": 10000}}}] if copies else []}
        return {"plans": [{"drawing_number": "T-2", "kind": "floor_plan", "section": "101동", "levels": ["B1"],
                           "geometry": {"beams": {"unlabelled": {"widths": {"400": 5000}}}}},
                          {"drawing_number": "P-2", "kind": "floor_plan", "section": "주차장", "levels": ["B1"]},
                          {"drawing_number": "S-1", "kind": "schedule", "section": None}],
                "schedule_rows": [[{"values": {"size": "500 X 900"}}], [{"values": {"size": "500 X 600"}}]],
                "marks": [beam("AG1", 0, 1, 40, 0), beam("G1", 1, 0, 120, 1)]}

    def rows_(self, links, **kwargs):
        return {b["name"]: {r["key"]: r for r in b["rows"]} for b in ft.build_takeoff(self.site(**kwargs), links)["buildings"]}

    def test_the_towers_beams_are_counted_on_its_plan_and_the_decks_on_the_decks(self):
        links = self.links()
        self.assertTrue(ft.plans_share_marks(links, ("101동", "T-2", "B1"), ("주차장", "P-2", "B1")))
        take = self.rows_(links)
        tower, deck = take["101동"]["B2"], take["주차장"]["B2"]
        self.assertEqual(set(tower["beam_draw"]["marks"]), {"AG1"})
        self.assertEqual(set(deck["beam_draw"]["marks"]), {"G1"})
        t = deck["beam_draw"]["t"]
        self.assertAlmostEqual(deck["concrete"]["beam"], 120 * 0.5 * (0.6 - t), delta=0.1)  # all of them, not the deck's share of the slab
        marked = 40 * 0.5 * (0.9 - t)
        self.assertGreater(tower["concrete"]["beam"], marked - 0.1)
        self.assertLess(tower["concrete"]["beam"], marked + 5 * 0.4 * (0.6 - t))  # the unmarked lines by the marks' share (40 of 50 m)
        self.assertTrue(any("이 동 지하 평면에 부호가 있는 보" in n for n in tower["notes"]))
        self.assertTrue(any("동 보는 각 동 행에서" in n for n in deck["notes"]))

    def test_plans_that_do_not_refer_to_each_other_part_the_beams_by_the_slab(self):
        links = self.links(copies=False)
        self.assertFalse(ft.plans_share_marks(links, ("101동", "T-2", "B1"), ("주차장", "P-2", "B1")))
        take = self.rows_(links)
        self.assertEqual(set(take["101동"]["B2"]["beam_draw"]["marks"]), {"G1"})
        self.assertTrue(any("슬래브 면적 비율" in n for n in take["주차장"]["B2"]["notes"]))

    def test_a_column_at_the_outline_is_the_towers(self):
        square = lambda x, y: [(x, y), (x + 0.5, y), (x + 0.5, y + 1), (x, y + 1)]
        outline = [(0, 0), (20, 0), (20, 10), (0, 10)]
        parts = ft.measure_regions([[(1, 1), (19, 1)]], [square(5, 5), square(20.4, 5), square(23, 5)], [[0, 0, 40, 10]], [outline])
        self.assertAlmostEqual(parts[0]["col_area"], 1.0, places=3)  # inside and 0.65 m off; not the one 3 m off
        self.assertEqual(parts[0]["near"], {"col_area": 0.5, "col_perimeter": 3.0})
        self.assertEqual(ft.region_at([outline, [(21, 0), (40, 0), (40, 10), (21, 10)]], 20.8, 5), 1)  # the nearer of two towers
        self.assertIsNone(ft.region_at([outline], 23, 5))

    def test_the_deck_between_the_wings_of_a_tower_is_the_decks(self):
        # an L of two wings 10 m wide and 30 m long, with cross walls; the deck runs between them
        wing = box(0, 0, 30, 10) + box(0, 0, 10, 30) + [(0, 5, 30, 5), (5, 0, 5, 30)]
        above = [[(a, b), (c, d)] for a, b, c, d in wing]
        ground = ft.TowerGround(wing)
        self.assertEqual(ground.meets([5, 25, 7, 25, 10.8, 20, -5], [2, 7, 25, 10.8, 25, 20, 5], 1.0).tolist(), [True, True, True, True, True, False, False])
        square = lambda x, y: [(x - 0.5, y - 0.5), (x + 0.5, y - 0.5), (x + 0.5, y + 0.5), (x - 0.5, y + 0.5)]
        walls = [[(a, b), (c, d)] for a, b, c, d in box(2, 2, 8, 2.2) + box(15, 14, 19, 14.2)]
        measured = ft.measure_plan(walls, [square(5, 7), square(14, 18), square(40, 40)], [], [], above=above, slab_rects=[[0, 0, 50, 50]])
        region, = measured["regions"]
        self.assertAlmostEqual(region["col_area"], 1.0, places=3)
        self.assertAlmostEqual(region["area"], 1.2, delta=0.1)  # the 6 m wall under the tower, not the 4 m between its wings
        self.assertAlmostEqual(measured["area"], 2.0, delta=0.15)
        self.assertEqual(ft.TowerGround([]).meets([1], [1], 0.3).tolist(), [True])  # nothing to tell by
        hall = ft.TowerGround(box(0, 0, 20, 20))
        self.assertTrue(hall.meets([10], [10], 0.3)[0])  # its walls close all round

    def test_a_column_beside_a_tower_with_its_own_basement_plan_stays_with_the_deck(self):
        site = self.site(col_area=5.0)
        for plan_ in site["buildings"][1]["plans"][:2]:
            plan_["measure"]["regions"][0]["near"] = {"col_area": 2.0, "col_perimeter": 8.0}
            plan_["measure"]["col_area"] = 9.0
        drawn = lambda: {b["name"]: {r["key"]: r["concrete"]["column"] / (r["height"] - 0.25) for r in b["rows"] if r["key"] == "B2"} for b in ft.build_takeoff(site)["buildings"]}
        area = {name: rows["B2"] for name, rows in drawn().items()}
        self.assertAlmostEqual(area["101동"] + area["주차장"], 9.0, delta=0.2)
        self.assertAlmostEqual(area["주차장"], 4.0, delta=0.1)       # 9 less the tower's 5
        site["buildings"][0]["plans"][0] = plan(640, 60) | {"hull_area": 700.0}  # the tower's own plan of B2
        self.assertAlmostEqual(drawn()["주차장"]["B2"], 6.0, delta=0.1)  # 9 less the 3 inside

    def test_a_column_drawn_over_another_is_one_column(self):
        big, small_ = [(0, 0), (1, 0), (1, 1), (0, 1)], [(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)]
        beside = [(1, 0), (2, 0), (2, 1), (1, 1)]
        self.assertEqual(ft.drawn_twice([small_, big, beside, big]), {0, 3})
        self.assertEqual(ft.drawn_twice([[(0, 0), (1, 1)]]), set())

    def test_drawn_columns_without_a_mark_beside_marked_ones_count_too(self):
        links = self.links()
        links["schedule_rows"].append([{"values": {"size": "500 X 1000", "main_bar": "12-SHD22", "hoop_mid": "HD10@300"}}])
        links["plans"].append({"drawing_number": "T-1", "kind": "floor_plan", "section": "101동", "levels": ["B2"]})
        links["marks"].append({"category": "columns", "mark": "TC1", "definitions": [{"plan": 2}], "specs": [{"plan": 2, "rows": 2}],
                               "occurrences": [{"plan": 3, "count": 4}]})
        site = self.site(col_area=5.0)
        takeoff = ft.build_takeoff(site, links)
        row = {r["key"]: r for r in takeoff["buildings"][0]["rows"]}["B2"]
        t = row["beam_draw"]["t"]
        self.assertAlmostEqual(row["concrete"]["column"], 5.0 * (3.5 - t), delta=0.05)  # 2 ㎡ carry a mark, 5 ㎡ are drawn
        self.assertAlmostEqual(row["concrete"]["wall"], 20.0 * (3.5 - t), delta=0.05)
        self.assertIn({"kind": "columns_partly_unlabelled", "area": 3.0}, row["gaps"])
        from core import quantity_floor_rebar as fr
        bars = {r["key"]: r for r in fr.build_rebar(site, links, takeoff)["buildings"][0]["rows"]}["B2"]
        self.assertTrue(any("단면 3.0㎡는 이 층에 가장 많은 기둥 TC1" in n for n in bars["notes"]))


class SlabThicknessTests(SimpleTestCase):
    def texts(self):
        t = lambda text, x, y: {"text": text, "x": x, "y": y, "h": 120.0}
        return [t("MARK", 2060, 11660), t("THK.", 3620, 11776), t("(mm)", 3600, 11544),
                t("RS1", 2190, 10370), t("C", 3005, 10370), t("250", 3692, 10370),
                t("-1S2", 2166, 8750), t("C", 3005, 8750), t("150", 3692, 8750),
                t("D10@300", 4446, 8615), t("-  : THK.210", 30000, 18600), t("-  : THK.180 (욕실부분)", 30000, 18370),
                t("미표기 내수압 : FS1(THK. 300)", 30000, 18000)]

    def test_a_slab_schedule_and_its_notes_give_thickness_by_mark(self):
        from core import quantity_schedules as qs
        self.assertEqual(qs.read_slab_thickness(self.texts()), {"marks": {"RS1": 250, "-1S2": 150}, "default": 210})
        self.assertIn("slab_thickness", qs.read_sheet_content(self.texts(), "주차장 슬래브 배근도"))
        self.assertNotIn("slab_thickness", qs.read_sheet_content(self.texts(), "지하2층 구조평면도"))

    def links(self):
        return {"slab_thickness": {"marks": {"-1S2": 150, "RAS1": 250}, "default": 210},
                "plans": [{"drawing_number": "S-2", "kind": "floor_plan", "section": "101동"}],
                "marks": [{"category": "slabs", "mark": "S2", "occurrences": [{"plan": 0, "count": 3}]},
                          {"category": "slabs", "mark": "RAS1", "occurrences": [{"plan": 0, "count": 1}]}]}

    def test_plan_marks_take_the_level_prefix_and_are_weighted_by_count(self):
        t, note = ft.slab_thickness_for(self.links(), "101동", "S-2", "B1")
        self.assertAlmostEqual(t, (3 * 150 + 250) / 4 / 1000, places=3)
        self.assertIn("-1S2", note)
        self.assertIsNone(ft.slab_thickness_for(self.links(), "101동", "S-9", "B1"))

    def test_unlabelled_panels_take_the_plans_unlabelled_default_slab(self):
        links = self.links()
        links["slab_thickness"]["marks"]["-1S1"] = 150
        links["marks"] = [{"category": "slabs", "mark": "RAS1", "occurrences": [{"plan": 0, "count": 1}]},
                          {"category": "slabs", "mark": "S1", "occurrences": [],
                           "unlabelled_default_plans": [{"plan": 0, "note": "2. 미표기 슬래브 : S1"}]}]
        t, note = ft.slab_thickness_for(links, "101동", "S-2", "B1", 210, 400)
        self.assertAlmostEqual(t, (250 + 19 * 150) / 20 / 1000, places=3)  # "S1" on B1 is "-1S1", not the 210 default
        self.assertIn("-1S1", note)
        self.assertNotIn("일람표에 없는", note)

    def test_rows_use_the_drawn_thickness_and_the_notes_default_above_ground(self):
        model = FloorRuleTests().model()
        model["buildings"][0]["levels"][1]["sheet"] = "S-2"
        links = self.links()
        links["plans"][0]["drawing_number"] = "S-2x"  # the B1 row's slab (plan of floor 1) has no marks here
        rows = {r["key"]: r for r in ft.build_takeoff(model, links)["buildings"][0]["rows"]}
        self.assertTrue(any("210mm" in n for n in rows["1"]["notes"]))  # ground floor: the notes' default
        self.assertAlmostEqual(rows["1"]["concrete"]["wall"], 30 * (2.85 - 0.21), places=1)
        links["plans"][0]["drawing_number"] = "S-2"
        b1 = {r["key"]: r for r in ft.build_takeoff(model, links)["buildings"][0]["rows"]}["B1"]
        # the slab on top of B1 is drawn on the floor-1 plan: prefix "1", so only RAS1 (250) is known;
        # the three S2 the schedules do not list for that floor keep the assumed 210, and so do the
        # 16 more panels its 400 m² holds unlabelled
        self.assertAlmostEqual(b1["concrete"]["wall"], 50 * (3.5 - round((250 + 19 * 210) / 20 / 1000, 3)), places=1)
        self.assertTrue(any("212mm" in n and "일람표에 없는 슬래브는 210mm" in n for n in b1["notes"]))


class _Shim:
    pass


@override_settings()
class FloorTakeoffApiTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        override = override_settings(QUANTITY_STATE_DB=str(Path(tmp.name) / "state.sqlite3"))
        override.enable()
        self.addCleanup(override.disable)
        users = get_user_model().objects
        self.staff = users.create_user("staff", password="staff-pass-1", is_staff=True)
        self.other = users.create_user("other", password="other-pass-1", is_staff=True)
        self.client.force_login(self.staff)
        model = FloorRuleTests().model()
        views._quantity_state().begin_job("fv-1", self.staff.pk, "api_quantity_floor_views", "x")
        views._result_set("fv-1", {"ok": True, "results": {"floor_views": {"model": model}}})
        views._quantity_state().begin_job("fv-2", self.other.pk, "api_quantity_floor_views", "y")
        views._result_set("fv-2", {"ok": True, "results": {"floor_views": {"model": model}}})

    def post(self, body):
        return self.client.post("/api/quantity/floor-takeoff/", json.dumps(body), content_type="application/json")

    def test_the_owner_gets_rows_by_the_floor_rule(self):
        response = self.post({"floor_job_id": "fv-1"})
        self.assertEqual(response.status_code, 200)
        takeoff = response.json()["takeoff"]
        self.assertEqual(takeoff["rule"], "N층 = N층 벽·기둥 + N+1층 바닥 슬래브·보")
        self.assertFalse(takeoff["uses_schedules"])
        self.assertEqual([r["key"] for r in takeoff["buildings"][0]["rows"]], ["FT", "B1", "1", "2", "3", "R"])

    def test_someone_elses_or_missing_job_is_not_found(self):
        self.assertEqual(self.post({"floor_job_id": "fv-2"}).status_code, 404)
        self.assertEqual(self.post({"floor_job_id": "nope"}).status_code, 404)
        self.assertEqual(self.post({}).status_code, 404)
        self.assertEqual(self.client.post("/api/quantity/floor-takeoff/", "{", content_type="application/json").status_code, 400)

    def test_member_links_switch_the_schedules_on(self):
        links = {"marks": [{"category": "columns", "mark": "C1", "specs": [], "occurrences": []}], "plans": [], "schedule_rows": []}
        self.assertTrue(self.post({"floor_job_id": "fv-1", "member_links": links}).json()["takeoff"]["uses_schedules"])

    def test_only_staff_may_ask(self):
        self.client.logout()
        self.assertIn(self.post({"floor_job_id": "fv-1"}).status_code, (302, 401, 403))

    def test_the_excel_gets_a_floor_sheet(self):
        takeoff = self.post({"floor_job_id": "fv-1"}).json()["takeoff"]
        response = self.client.post("/api/quantity/download-excel/", json.dumps({"results": {"floor_takeoff": takeoff}}),
                                    content_type="application/json")
        self.assertEqual(response.status_code, 200)
        workbook = openpyxl.load_workbook(io.BytesIO(response.content))
        self.assertIn("층별 집계(N층 기준)", workbook.sheetnames)
        sheet = workbook["층별 집계(N층 기준)"]
        texts = [c.value for row in sheet.iter_rows() for c in row if isinstance(c.value, str)]
        self.assertIn("[101동]", texts)
        self.assertIn("콘크리트 계(㎥)", texts)
        self.assertIn("근사 행 합계(참고)", texts)


class TakeoffPageTests(SimpleTestCase):
    def test_the_takeoff_card_follows_the_3d_review_and_rides_along_to_excel(self):
        html = HOME.read_text()
        finish = html.index("async function finishQuantityAnalysisFlow(data, cancelRequestedFlag) {")
        body = html[finish:finish + 5000]
        self.assertLess(body.index("massSteps(false)"), body.index("takeoffStep(aiFlow)"))
        self.assertLess(body.index("takeoffStep(aiFlow)"), body.index("lastAnalysisResults = data.results || {};"))
        self.assertIn("if (takeoff) results.floor_takeoff = takeoff; else delete results.floor_takeoff;", html)
        self.assertIn('fetch("/api/quantity/floor-takeoff/"', html)
        self.assertIn("quantity_mass3d.js' %}?v=20261229-cad3d", html)
        self.assertIn("quantity_deck.css' %}?v=20261229-b1pit", html)

    def test_the_3d_view_puts_the_slab_of_plan_n_plus_1_on_top_of_storey_n(self):
        js = Path(__file__).with_name("static").joinpath("core", "js", "quantity_mass3d.js").read_text()
        self.assertIn("function topPlans(b, index)", js)
        self.assertIn("var next = index + 1 < b.levels.length ? b.plans[b.levels[index + 1].plan] : null;", js)

    def test_the_3d_beams_take_their_depth_from_the_takeoff(self):
        js = Path(__file__).with_name("static").joinpath("core", "js", "quantity_mass3d.js").read_text()
        for needle in ("function beamDrop(sizes, name, key, plan, bm, t)", "function markDepth(info, plan, bm)",
                       "function planDepths(info, plan)", "outer.setBeamSizes = function (takeoff)"):
            self.assertIn(needle, js)
        self.assertIn("viewer.setBeamSizes(takeoff)", HOME.read_text())
        review = Path(__file__).with_name("static").joinpath("core", "js", "quantity_review.js").read_text()
        self.assertIn("beamSizes: beamSizes", review)


class FoundationTests(SimpleTestCase):
    def test_the_foundation_is_the_lowest_outline_times_the_mat_thickness(self):
        model = FloorRuleTests().model()  # lowest storey B1: plan of 900 m²
        assumed = {r["key"]: r for r in ft.build_takeoff(model)["buildings"][0]["rows"]}["FT"]
        self.assertTrue(assumed["approximate"])                    # thickness not known: out of the totals
        self.assertEqual(assumed["foundation"]["source"], "assumed")
        given = {r["key"]: r for r in ft.build_takeoff(model, foundations={"101동": 1.2})["buildings"][0]["rows"]}["FT"]
        self.assertFalse(given["approximate"])
        self.assertAlmostEqual(given["concrete"]["foundation"], 900 * 1.2, places=1)
        self.assertGreater(given["formwork"]["plywood"], 0)         # a standalone mat has its edge formed

    def test_drawn_thickness_and_footings_from_the_foundation_plan(self):
        links = {"plans": [{"drawing_number": "S-501", "kind": "floor_plan", "section": "101동", "levels": ["FDN"],
                            "specs": [{"kind": "thickness", "text": '내수압 슬래브 "FS1" THK. 300'},
                                      {"kind": "rebar", "text": "D13@300(T/B)"}]}],
                 "schedule_rows": [[{"values": {"length_x": "2,000", "length_y": "2,000", "depth": "600"}}]],
                 "marks": [{"category": "foundations", "mark": "F1", "specs": [{"rows": 0}], "occurrences": [{"plan": 0, "count": 10}]}]}
        row = {r["key"]: r for r in ft.build_takeoff(FloorRuleTests().model(), links)["buildings"][0]["rows"]}["FT"]
        self.assertEqual(row["foundation"]["source"], "drawing")
        self.assertAlmostEqual(row["concrete"]["foundation"], 900 * 0.3 + 10 * 2 * 2 * 0.6, places=1)
        from core import quantity_floor_rebar as fr
        rebar = {r["key"]: r for r in fr.build_rebar(FloorRuleTests().model(), links)["buildings"][0]["rows"]}["FT"]
        self.assertIn("D13|SD400", rebar["by_bar"])
        self.assertTrue(any("고임철근" in n for n in rebar["notes"]))


class LearnedFoundationTests(SimpleTestCase):
    def test_what_people_entered_elsewhere_replaces_the_fixed_assumption_but_still_asks(self):
        model = FloorRuleTests().model()
        row = {r["key"]: r for r in ft.build_takeoff(model, learned={"foundation:tower": 1.4})["buildings"][0]["rows"]}["FT"]
        self.assertEqual((row["foundation"]["source"], row["foundation"]["thickness"]), ("learned", 1.4))
        self.assertTrue(row["approximate"])  # still to be confirmed for this drawing


class SlabScheduleFormTests(SimpleTestCase):
    """Slab schedules as 오정613 draws them: a SLAB NO. column with "THK.(mm)", cells naming two
    marks or a note in brackets, a deck slab list with "150mm" beside the mark and a note per mark."""

    def texts(self):
        t = lambda text, x, y, h=120.0: {"text": text, "x": x, "y": y, "h": h}
        return [t("SLAB NO.", 1554, 11370), t("THK.(mm)", 3336, 11370), t("TYPE", 5021, 11370),
                t("RS1 (근생)", 1490, 10771), t("150", 3559, 10770), t("B", 5146, 10770), t("HD10@400", 6108, 10770),
                t("1S1", 1755, 9871), t("200", 3559, 9870), t("1S5", 1755, 8671), t("150", 3559, 8670),
                t("-1LS1, 1LS1", 1406, 7471), t("150", 3559, 7470),
                t("DS1", 22307, 11760, 90.0), t("150mm", 22874, 11760, 90.0), t("N10085-120", 23489, 11760, 78.0),
                t("DS2", 22307, 11340, 90.0), t("150mm", 22874, 11340, 90.0),
                t("SS1: THK 150 (B1 ~ 1F)", 5319, 5735, 150.0)]

    def test_slab_no_columns_deck_lists_and_mark_notes(self):
        from core import quantity_schedules as qs
        found = qs.read_slab_thickness(self.texts())
        self.assertEqual(found["marks"], {"RS1": 150, "1S1": 200, "1S5": 150, "-1LS1": 150, "1LS1": 150,
                                          "DS1": 150, "DS2": 150, "SS1": 150})
        self.assertIsNone(found["default"])
        for title in ("슬라브 일람표(RC)", "데크상세도 및 슬래브 배근도"):
            self.assertIn("slab_thickness", qs.read_sheet_content(self.texts(), title))

    def test_a_parking_roof_takes_the_ground_floor_marks(self):
        links = {"slab_thickness": {"marks": {"1S1": 200, "RS1": 150}},
                 "plans": [{"drawing_number": "P-1", "kind": "floor_plan", "section": "주차장", "levels": ["B1"]},
                           {"drawing_number": "P-R", "kind": "floor_plan", "section": "주차장", "levels": ["R"]},
                           {"drawing_number": "T-R", "kind": "floor_plan", "section": "101동", "levels": ["R"]},
                           {"drawing_number": "T-3", "kind": "floor_plan", "section": "101동", "levels": ["3"]}],
                 "marks": [{"category": "slabs", "mark": "S1", "occurrences": [{"plan": 1, "count": 4}, {"plan": 2, "count": 2}]}]}
        self.assertEqual(ft.slab_thickness_for(links, "주차장", "P-R", "R")[0], 0.2)
        self.assertEqual(ft.slab_thickness_for(links, "101동", "T-R", "R")[0], 0.15)

    def test_stair_slabs_do_not_set_a_floor_and_unlisted_marks_keep_the_default(self):
        links = {"slab_thickness": {"marks": {"SS1": 150, "2S1": 180}},
                 "plans": [{"drawing_number": "T-3", "kind": "floor_plan", "section": "101동", "levels": ["3"]},
                           {"drawing_number": "T-2", "kind": "floor_plan", "section": "101동", "levels": ["2"]}],
                 "marks": [{"category": "slabs", "mark": "SS1", "occurrences": [{"plan": 0, "count": 2}, {"plan": 1, "count": 2}]},
                           {"category": "slabs", "mark": "S1", "occurrences": [{"plan": 0, "count": 6}, {"plan": 1, "count": 3}]},
                           {"category": "slabs", "mark": "S2", "occurrences": [{"plan": 1, "count": 1}]}]}
        self.assertIsNone(ft.slab_thickness_for(links, "101동", "T-3", "3", 210))  # only the stair slab is listed
        t, note = ft.slab_thickness_for(links, "101동", "T-2", "2", 210)
        self.assertAlmostEqual(t, round((3 * 180 + 210) / 4 / 1000, 3))
        self.assertIn("일람표에 없는 슬래브는 210mm", note)
        self.assertAlmostEqual(ft.slab_thickness_for(links, "101동", "T-2", "2")[0], 0.18)  # no fallback: listed marks only

    def test_a_plan_labelling_a_few_panels_leaves_the_rest_at_the_fallback(self):
        links = {"slab_thickness": {"marks": {"ES1": 150}},
                 "plans": [{"drawing_number": "T-3", "kind": "floor_plan", "section": "101동", "levels": ["3"]}],
                 "marks": [{"category": "slabs", "mark": "ES1", "occurrences": [{"plan": 0, "count": 4}]}]}
        # 400 m² of slab holds about 20 panels; the 4 lift hall panels are 150, the other 16 stay 210
        t, note = ft.slab_thickness_for(links, "101동", "T-3", "3", 210, 400.0)
        self.assertAlmostEqual(t, (4 * 150 + 16 * 210) / 20 / 1000, places=3)
        self.assertIn("일람표에 없는 슬래브는 210mm", note)
        # a deck labelling every panel keeps the listed thickness
        links["marks"][0]["occurrences"][0]["count"] = 25
        self.assertEqual(ft.slab_thickness_for(links, "101동", "T-3", "3", 210, 400.0)[0], 0.15)
