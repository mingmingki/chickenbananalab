"""The 상신빌라 review round: steel grades read from the drawings, column hoop zones, beam bottom
formwork shown apart, the roof parapet, towers standing turned on the parking, the drawing's words
under the floor layout and the outer openings kept for the 3D."""
import math

from django.test import SimpleTestCase

from core import quantity_floor_rebar as fr
from core import quantity_floor_takeoff as ft
from core import quantity_floor_views as fv
from core import quantity_schedules as sch
from core import quantity_site as site


class GradeRuleTests(SimpleTestCase):
    def test_bar_size_rules_are_read_from_the_general_notes(self):
        rules = sch.read_rebar_grades([{"text": "D13 이하  : SD400 (SD400S)"}, {"text": "D16 이상  : SD600 (SD600S)"},
                                       {"text": "철근 이음 길이표 SD400 SD500 SD600"}])
        self.assertEqual(rules, [(400, None, 13, None), (600, 16, None, None)])
        table = sch.rebar_grade_table(rules)
        self.assertEqual([(r["bar_size_max"], r["grade"]) for r in table], [(13, "SD400"), (None, "SD600")])

    def test_strength_written_as_fy_and_the_transfer_members_apart(self):
        rules = sch.read_rebar_grades([{"text": "fy = 500 MPa (HD16이상)"},
                                       {"text": "전이층 보, 기둥 주근의 D16이상 : fy = 600 MPa"}])
        self.assertEqual(rules, [(500, 16, None, None), (600, 16, None, "transfer")])
        tables = sch.rebar_grade_tables(rules)
        self.assertEqual(tables["general"][-1]["grade"], "SD500")
        self.assertEqual(tables["transfer"][-1]["grade"], "SD600")
        self.assertEqual(tables["general"][0], {"bar_size_max": 13, "fy_mpa": 400, "grade": "SD400"})

    def test_the_drawings_rule_comes_before_reading_hd_as_sd400(self):
        spec = {"rebar_grade_table": sch.rebar_grade_table([(600, 16, None, None)])}
        self.assertEqual(fr.grade_of("HD19", 19, spec)[0], "SD600")
        self.assertEqual(fr.grade_of("HD10@200", 10, spec)[0], "SD400")
        self.assertEqual(fr.grade_of("4-SHD22", 22, spec)[0], "SD500")  # written on the bar itself
        self.assertEqual(fr.grade_of("HD19", 19, None)[0], "SD400")

    def test_transfer_marks(self):
        for mark in ("TG1", "1TG2", "TC1", "TWG3", "TB1"):
            self.assertTrue(fr.TRANSFER_MARK.match(mark), mark)
        for mark in ("G1", "C1", "WG1", "B1", "TW1"):
            self.assertFalse(fr.TRANSFER_MARK.match(mark), mark)


class HoopZoneTests(SimpleTestCase):
    def kg(self, values):
        tally = fr._Tally(None)
        fr._column(tally, values, 0.6, 0.6, 1, 3.0)
        return tally.kg["column"]

    def test_the_end_zone_is_the_larger_of_a_sixth_the_side_and_450(self):
        self.assertAlmostEqual(fr.hoop_end_zone(0.6, 0.6, 3.0), 0.6)
        self.assertAlmostEqual(fr.hoop_end_zone(0.4, 0.4, 3.6), 0.6)
        self.assertAlmostEqual(fr.hoop_end_zone(0.3, 0.3, 2.4), 0.45)
        self.assertAlmostEqual(fr.hoop_end_zone(2.0, 2.0, 3.0), 1.5)  # never past the middle

    def test_closer_hoops_at_both_ends(self):
        uniform = self.kg({"main_bar": "8-D22", "hoop_mid": "D10@200"})
        zoned = self.kg({"main_bar": "8-D22", "hoop_end": "D10@100", "hoop_mid": "D10@200"})
        ends_only = self.kg({"main_bar": "8-D22", "hoop_end": "D10@100"})
        self.assertGreater(zoned, uniform)
        self.assertLess(zoned, self.kg({"main_bar": "8-D22", "hoop_mid": "D10@100"}))
        self.assertGreater(ends_only, uniform)  # one spacing written: the whole height at it


class BeamFormPartsTests(SimpleTestCase):
    def model(self):
        plans = [{"slab_area": 500, "slab_approximate": False,
                  "measure": {"area": 30, "faces": 100.0, "outside_faces": 40.0, "outline": 20.0, "col_area": 0, "col_perimeter": 0}},
                 {"slab_area": 460, "slab_approximate": False,
                  "measure": {"area": 28, "faces": 100.0, "outside_faces": 40.0, "outline": 20.0, "col_area": 0, "col_perimeter": 0}}]
        levels = [{"key": "1", "label": "1층", "elev": 0, "height": 2.85, "plan": 0, "sheet": "S-2"},
                  {"key": "2", "label": "2층", "elev": 2.85, "height": 2.85, "plan": 1, "sheet": "S-3"}]
        return {"buildings": [{"name": "101동", "levels": levels, "plans": plans}]}

    def test_beam_sides_and_bottoms_are_shown_apart_but_counted_once(self):
        links = {
            "plans": [{"drawing_number": "S-3", "kind": "floor_plan", "section": "101동"},
                      {"drawing_number": "S-2", "kind": "floor_plan", "section": "101동"}],
            "schedule_rows": [[{"values": {"size": "500 X 1,300"}}]],
            "marks": [{"category": "beams", "mark": "TG1", "specs": [{"rows": 0}],
                       "occurrences": [{"plan": 0, "count": 1, "measured": {"widths": {"500": 10000}}}]}],
        }
        take = ft.build_takeoff(self.model(), links)
        one = next(r for r in take["buildings"][0]["rows"] if r["key"] == "1")
        self.assertAlmostEqual(one["form_parts"]["beam_side"], 2 * (1.3 - 0.21) * 10, places=1)
        self.assertAlmostEqual(one["form_parts"]["beam_bottom"], 0.5 * 10, places=1)
        self.assertAlmostEqual(one["formwork"]["al_horizontal"], 460 - 30, places=1)  # the bottom is in here
        self.assertAlmostEqual(take["buildings"][0]["totals"]["form_parts"]["beam_bottom"], 5.0, places=1)
        self.assertAlmostEqual(one["formwork"]["total"], sum(one["formwork"][k] for k in ft.FORM_KEYS), places=1)


def rect_walls(x0, y0, x1, y1):
    return [[x0, y0, x1, y0], [x1, y0, x1, y1], [x1, y1, x0, y1], [x0, y1, x0, y0]]


class RoofParapetTests(SimpleTestCase):
    def test_the_outline_of_touching_rectangles(self):
        pieces = ft.rect_outline([[0, 0, 10, 5], [10, 0, 20, 5]])
        self.assertAlmostEqual(sum(math.hypot(p[2] - p[0], p[3] - p[1]) for p in pieces), 2 * (20 + 5), places=3)

    def test_a_court_inside_the_roof_gets_no_parapet(self):
        ring = [[0, 0, 30, 5], [0, 25, 30, 30], [0, 5, 5, 25], [25, 5, 30, 25]]  # a 20 x 20 court in the middle
        outer = ft.outer_outline(ring)
        self.assertAlmostEqual(sum(math.hypot(p[2] - p[0], p[3] - p[1]) for p in outer), 120, places=1)

    def model(self):
        plan = lambda area, slab, walls=(): {"slab_area": area, "slab_approximate": False, "slab": slab, "walls": list(walls),  # noqa: E731
                                              "measure": {"area": 8, "faces": 80.0, "outside_faces": 40.0, "outline": 0.0,
                                                          "col_area": 0, "col_perimeter": 0}}
        plans = [plan(400, [[0, 0, 20, 20]]), plan(40, [[0, 0, 5, 8]], rect_walls(0, 0, 5, 8))]
        levels = [{"key": "12", "label": "12층", "elev": 0, "height": 2.85, "plan": 0},
                  {"key": "13", "label": "13층", "elev": 2.85, "height": 2.85, "plan": 0},
                  {"key": "R", "label": "지붕층", "elev": 5.7, "height": 2.9, "plan": 1}]
        return {"buildings": [{"name": "101동", "levels": levels, "plans": plans}]}

    def test_the_roof_edge_no_wall_stands_on_gets_a_parapet_on_the_roof_storey(self):
        take = ft.build_takeoff(self.model())
        rows = {r["key"]: r for r in take["buildings"][0]["rows"]}
        parapet = rows["R"]["measures"]["roof_parapet"]
        self.assertAlmostEqual(parapet["m"], 80 - 13, delta=1.2)  # the penthouse walls stand on 13 m of the edge
        self.assertAlmostEqual(parapet["h"], ft.ROOF_PARAPET_H)
        self.assertNotIn("roof_parapet", rows["13"]["measures"])
        item = next(a for a in take["assumed"] if a["key"] == "roof_parapet")
        self.assertAlmostEqual(item["amount"], parapet["m"] * 1.2 * ft.ROOF_PARAPET_T, places=1)
        off = ft.build_takeoff(self.model(), overrides={"roof_parapet": 0})
        off_rows = {r["key"]: r for r in off["buildings"][0]["rows"]}
        self.assertNotIn("roof_parapet", off_rows["R"]["measures"])
        self.assertAlmostEqual(rows["R"]["concrete"]["wall"] - off_rows["R"]["concrete"]["wall"],
                               parapet["m"] * 1.2 * ft.ROOF_PARAPET_T, places=2)

    def test_the_parapet_gets_its_own_bars(self):
        model = self.model()
        take = ft.build_takeoff(model)
        rebar = fr.build_rebar(model, None, take)
        row = next(r for r in rebar["buildings"][0]["rows"] if r["key"] == "R")
        self.assertTrue(any("옥상 난간벽" in n for n in row["notes"]))


class SpinTests(SimpleTestCase):
    def test_a_tower_drawn_square_but_standing_turned_is_found(self):
        square = [[0, 0, 10, 0], [10, 0, 10, 6], [10, 6, 0, 6], [0, 6, 0, 0]] * 3
        turned = site._spin(square, 9.6)
        spins = site._spins(square, turned)
        self.assertTrue(any(abs(s - 9.6) < 0.6 for s in spins), spins)
        self.assertEqual(site._spins(square, square), [])

    def test_spun_lines_follow_the_site_spin(self):
        building = {"site": {"spin": 90.0}}
        (x0, y0, x1, y1), = site.spun_lines(building, [[1, 0, 2, 0]])
        self.assertAlmostEqual(x0, 0, places=6)
        self.assertAlmostEqual(y0, 1, places=6)
        self.assertEqual(site.spun_lines({}, [[1, 0, 2, 0, "x"]]), [[1, 0, 2, 0]])

    def test_moving_a_plan_turns_the_openings_way_into_the_wall(self):
        plan = {"walls": [], "gaps": [[0, 0, 2, 0, 0.2, 0.0, 1.0]]}
        site.move_plan(plan, 1, 5.0, 0.0)
        gap = plan["gaps"][0]
        self.assertEqual(gap[:5], [5.0, 0.0, 5.0, 2.0, 0.2])
        self.assertAlmostEqual(gap[5], -1.0)
        self.assertAlmostEqual(gap[6], 0.0)


class DrawingWordsTests(SimpleTestCase):
    def test_words_inside_the_frame_are_drawn_under_the_layout(self):
        texts = [("거실", 1500.0, 2500.0, 300.0, 0.0, None, 0.0), ("밖 <&>", 99000.0, 99000.0, 300.0, 0.0, None, 0.0),
                 ("W1", 500.0, 500.0, 200.0, 90.0, "middle", 0.5)]
        svg = fv._text_svg(texts, (0.0, 0.0, 10000.0, 10000.0))
        self.assertIn('class="fv-text"', svg)
        self.assertIn(">거실</text>", svg)
        self.assertNotIn("밖", svg)
        self.assertIn('text-anchor="middle"', svg)
        self.assertIn("rotate(", svg)


class OpeningLinesTests(SimpleTestCase):
    def test_each_outer_opening_keeps_where_it_is(self):
        lines = [(0, 0, 4, 0), (0, 0.2, 4, 0.2), (4, 0, 4, 0.2), (5.5, 0, 10, 0), (5.5, 0.2, 10, 0.2), (5.5, 0, 5.5, 0.2),
                 (0, 0, 0, 6), (0.2, 0.2, 0.2, 5.8), (10, 0, 10, 6), (9.8, 0.2, 9.8, 5.8),
                 (0, 6, 10, 6), (0.2, 5.8, 9.8, 5.8)]
        measured = ft.measure_walls(lines, lambda x, y: not (0 <= x <= 10 and 0 <= y <= 6))
        (x0, y0, x1, y1, thick, nx, ny), = measured["window_gap_lines"]
        self.assertAlmostEqual(abs(x1 - x0), 1.5, delta=0.01)
        self.assertAlmostEqual(y0, 0.0, delta=0.01)
        self.assertAlmostEqual(thick, 0.2, delta=0.06)
        self.assertAlmostEqual(ny, 1.0)  # into the wall, away from the outside
