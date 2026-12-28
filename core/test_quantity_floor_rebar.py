"""Rebar by storey from CAD: schedule bars on the takeoff's lengths, counts and areas, by the floor
rule, weighed by diameter and steel grade; shown in 3D as thin lines coloured by grade."""
import json
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from core import quantity_calc as qc
from core import quantity_edits as qe
from core import quantity_floor_rebar as fr
from core import quantity_floor_takeoff as ft
from core import quantity_views as views
from core.test_quantity_floor_takeoff import FloorRuleTests, level, plan

CORE = Path(__file__).parent


def links():
    return {
        "plans": [{"drawing_number": "S-2", "kind": "floor_plan", "section": "101동"},
                  {"drawing_number": "S-3", "kind": "floor_plan", "section": "101동"}],
        "schedule_rows": [
            [{"values": {"thickness": "200", "vertical_bar": "HD13@200", "horizontal_bar": "HD10@300"}, "levels_text": "1F - 13F"}],
            [{"values": {"size": "500 X 600", "top_bar": "4-SHD22", "bottom_bar": "3-SHD22", "stirrup": "HD10@200"}}],
            [{"values": {"size": "600 X 600", "main_bar": "12-SHD22", "hoop_mid": "HD10@300"}}],
        ],
        "marks": [
            {"category": "walls", "mark": "W1", "specs": [{"rows": 0}],
             "typical_plans": [{"plan": 0, "drawing_number": "S-2", "count": 1, "measured": {"length_mm": 10000, "widths": {"200": 10000}}}]},
            {"category": "beams", "mark": "G1", "specs": [{"rows": 1}], "occurrences": [{"plan": 1, "count": 1, "measured": {"widths": {"500": 8000}}}]},
            {"category": "columns", "mark": "C1", "specs": [{"rows": 2}], "occurrences": [{"plan": 0, "count": 4}]},
        ],
    }


def model():
    m = FloorRuleTests().model()
    for i, plan in enumerate(m["buildings"][0]["plans"]):
        plan["id"] = f"p{i}"
    return m


def rows(**kwargs):
    rebar = fr.build_rebar(model(), links(), **kwargs)
    return rebar, {r["key"]: r for r in rebar["buildings"][0]["rows"]}


class GradeTests(SimpleTestCase):
    def test_grade_from_the_bar_text_then_the_general_notes(self):
        self.assertEqual(fr.grade_of("HD13@200", 13, None), ("SD400", True))
        self.assertEqual(fr.grade_of("4-SHD22", 22, None), ("SD500", True))
        self.assertEqual(fr.grade_of("UHD16@300", 16, None), ("SD600", True))
        self.assertEqual(fr.grade_of("D19", 19, {"rebar_grade_table": [{"bar_size_max": 16, "fy_mpa": 400}, {"bar_size_max": 99, "fy_mpa": 500}]}),
                         ("SD500", True))
        self.assertEqual(fr.grade_of("D10@200", 10, None), ("SD400", False))  # assumed, said in the notes


class RebarTests(SimpleTestCase):
    def test_walls_columns_beams_and_slab_by_the_floor_rule(self):
        rebar, by_key = rows()
        one = by_key["1"]
        height = 2.85 - 0.21
        lap13, _ = qc.get_splice_length("D13", None, category="전단벽")
        vertical = qc._spacing_bar_count(10, 0.2) * 2 * (height + lap13) * 0.995  # W1: 10 m, two layers
        self.assertGreater(one["kg"]["wall"], vertical)                              # plus the unmarked walls
        self.assertTrue(any("부호 없는 벽" in n for n in one["notes"]))
        self.assertGreater(one["kg"]["column"], 0)                                   # 4 × C1 on the storey's plan
        self.assertGreater(one["kg"]["beam"], 0)                                     # G1 on the plan above
        self.assertEqual(by_key["3"]["kg"]["beam"], 0)                               # the roof plan has no G1
        self.assertGreater(one["kg"]["slab"], 0)
        self.assertIn("D13|SD400", one["by_bar"])
        self.assertIn("D22|SD500", one["by_bar"])
        self.assertAlmostEqual(rebar["with_loss_kg"], rebar["net_kg"] * qc.REBAR_WASTE_FACTOR, delta=0.5)
        # the unmarked walls (140 m) run longer than W1 (10 m): the 3D shows the plain wall bars
        lap10, _ = qc.get_splice_length("D10", None, category="전단벽")
        self.assertEqual(one["draw"]["wall_vertical"], {"d": 10, "s": 0.3, "grade": "SD400", "lap": round(lap10, 3)})
        # the laps the takeoff counts, for the 3D to mark: column main bars, beam top and bottom bars
        self.assertEqual(one["draw"]["stock"], qc.STOCK_BAR_LENGTH_M)
        self.assertGreater(one["draw"]["column"]["lap"], 0)
        self.assertGreater(one["draw"]["beam"]["top"]["lap"], one["draw"]["beam"]["bottom"]["lap"] * 0.99)

    def test_columns_drawn_without_a_mark_take_the_bars_of_the_most_labelled_column(self):
        m = model()
        m["buildings"][0]["plans"][0]["measure"]["col_area"] = 1.8  # five 600×600 outlines, no marks on B1
        takeoff = ft.build_takeoff(m, links())
        b1 = {r["key"]: r for r in takeoff["buildings"][0]["rows"]}["B1"]
        self.assertIn({"kind": "columns_unlabelled", "area": 1.8}, b1["gaps"])
        rebar = fr.build_rebar(m, links(), takeoff)
        row = {r["key"]: r for r in rebar["buildings"][0]["rows"]}["B1"]
        self.assertGreater(row["kg"]["column"], 0)
        self.assertIn("D22|SD500", row["by_bar"])  # C1's 12-SHD22
        self.assertTrue(any("부호 없이 그려진 기둥 단면 1.8㎡" in n and "C1" in n for n in row["notes"]))

    def test_outer_openings_get_their_bars(self):
        m = model()
        m["buildings"][0]["plans"][1]["measure"].update(window_gaps=6.0, window_gap_count=3)
        rebar = fr.build_rebar(m, links())
        one = {r["key"]: r for r in rebar["buildings"][0]["rows"]}["1"]
        self.assertGreater(one["kg"]["opening"], 0)
        self.assertTrue(any("개구부 3곳" in n for n in one["notes"]))

    def test_peoples_fixes_change_the_rebar_too(self):
        _rebar, before = rows()
        fix = qe.clean([{"plan": "p2", "op": "add", "kind": "beam", "a": [0, 0], "b": [10, 0], "w": 0.4, "d": 0.6}])
        _rebar, after = rows(edits=fix)
        self.assertGreater(after["1"]["kg"]["beam"], before["1"]["kg"]["beam"])
        self.assertTrue(any("사람이 고친 부재" in n for n in after["1"]["notes"]))


class RebarApiTests(TestCase):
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
        views._quantity_state().begin_job("fv-1", self.staff.pk, "api_quantity_floor_views", "x")
        views._result_set("fv-1", {"ok": True, "results": {"floor_views": {"model": model()}}})
        views._quantity_state().begin_job("fv-2", self.other.pk, "api_quantity_floor_views", "y")

    def post(self, body):
        return self.client.post("/api/quantity/floor-rebar/", json.dumps(body), content_type="application/json")

    def test_the_owner_gets_rebar_rows(self):
        body = self.post({"floor_job_id": "fv-1", "member_links": links()}).json()
        self.assertEqual([r["key"] for r in body["rebar"]["buildings"][0]["rows"]], ["FT", "B1", "1", "2", "3", "R"])
        self.assertEqual(self.post({"floor_job_id": "fv-2"}).status_code, 404)
        self.client.logout()
        self.assertIn(self.post({"floor_job_id": "fv-1"}).status_code, (302, 401, 403))

    def test_the_excel_gets_a_rebar_sheet(self):
        import openpyxl
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        rebar = fr.build_rebar(model(), links())
        wb = openpyxl.Workbook()
        fill = PatternFill("solid", fgColor="000000")
        side = Side(style="thin")
        views._write_floor_rebar_sheet(wb.active, rebar, fill, fill, Font(), Font(), Alignment(), Alignment(),
                                       Border(left=side, right=side, top=side, bottom=side))
        texts = [c.value for row in wb.active.iter_rows() for c in row if isinstance(c.value, str)]
        self.assertIn("[101동]", texts)
        self.assertIn("직경·강종별 (근사 행 제외)", texts)


class RebarPageTests(SimpleTestCase):
    def test_concrete_is_confirmed_before_the_rebar_and_3d_colours_by_grade(self):
        html = (CORE / "templates" / "core" / "home.html").read_text()
        self.assertIn("레미콘 확정 → 철근 배근", html)
        flow = html[html.index("async function finishQuantityAnalysisFlow(data, cancelRequestedFlag) {"):][:6000]
        self.assertLess(flow.index("takeoffStep(aiFlow)"), flow.index("rebarStep(aiFlow)"))
        self.assertIn("var rebar = await showFloorRebar(flow.data);", html)
        self.assertIn('fetch("/api/quantity/floor-rebar/"', html)
        self.assertIn("mass.viewer.setRebar(rebar);", html)
        js = (CORE / "static" / "core" / "js" / "quantity_mass3d.js").read_text()
        self.assertIn("var GRADE = { SD400: 0x4ade80, SD500: 0xf59e0b, SD600: 0xf43f5e };", js)
        self.assertIn("setRebar: function (rebar) {", js)


class WallDetailTests(SimpleTestCase):
    def test_pieces_ends_and_openings_from_the_wall_faces(self):
        # one wall line 0.2 m thick: two pieces 3 m long with a 1.5 m gap (a door) between them
        walls = [[0, 0, 3, 0], [0, 0.2, 3, 0.2], [4.5, 0, 7.5, 0], [4.5, 0.2, 7.5, 0.2]]
        pieces, openings = fr.wall_pieces(walls)
        self.assertEqual(len(pieces), 2)
        self.assertEqual([round(w, 2) for w in openings], [1.5])
        tally = fr._Tally(None)
        counted = fr._wall_details(tally, walls, 2.64, "D10@300", "D10@300", {"window_gaps": 3.6, "window_gap_count": 2})
        self.assertEqual(counted, (2, 3))  # the door and two windows
        self.assertGreater(tally.kg["opening"], 0)
        self.assertIn("D16|SD400", tally.bars)


class ExtrasAndNotesTests(SimpleTestCase):
    def test_items_the_drawings_leave_out_can_be_switched_off(self):
        m = model()
        m["buildings"][0]["plans"][1]["measure"].update(window_gaps=6.0, window_gap_count=3)
        on = {r["key"]: r for r in fr.build_rebar(m, links())["buildings"][0]["rows"]}
        off = fr.build_rebar(m, links(), extras={"opening": False, "chair": False, "stair": False})
        rows = {r["key"]: r for r in off["buildings"][0]["rows"]}
        self.assertGreater(on["1"]["kg"]["opening"], 0)
        self.assertEqual(rows["1"]["kg"]["opening"], 0)
        self.assertEqual(rows["1"]["kg"]["stair"], 0)
        self.assertFalse(off["extras"]["opening"]["on"])
        self.assertIn(fr.EXTRAS["opening"], off["not_included"])

    def test_what_was_learned_across_projects_is_shown_by_step(self):
        from core import quantity_brain
        rebar_notes = quantity_brain.review_notes("rebar")
        self.assertTrue(any(n["id"] == "opening-bars" and n["status_label"] == "적용" for n in rebar_notes))
        self.assertTrue(all("rebar" in (n.get("applies") or ["rebar"]) for n in rebar_notes))
        reading = {n["id"] for n in quantity_brain.review_notes("reading")}
        self.assertIn("wall-mark-frames", reading)
        self.assertNotIn("opening-bars", reading)


class RetainingWallTests(SimpleTestCase):
    def links(self):
        found = links()
        found["plans"].append({"drawing_number": "S-1", "kind": "floor_plan", "section": "101동"})
        found["schedule_rows"].append([{"levels_text": "B1", "values": {
            "vertical_bar": "HD16@200", "vertical_bar_ext": "HD22@200", "horizontal_bar": "HD13@200",
            "horizontal_bar_ext": "HD13@200", "add_bar": "HD22@200", "thickness": "400"}}])
        found["marks"].append({"category": "walls", "mark": "RW1", "specs": [{"rows": 3}],
                               "occurrences": [{"plan": 2, "drawing_number": "S-1", "count": 2}]})
        return found

    def test_outer_faces_and_add_bars_of_a_section_schedule(self):
        plain, both = {"vertical_bar": "HD16@200", "horizontal_bar": "HD13@200"}, {}
        both.update(plain, vertical_bar_ext="HD22@200")
        one, two = fr._Tally(None), fr._Tally(None)
        fr._wall(one, plain, 10.0, 0.4, 3.0, False)
        fr._wall(two, both, 10.0, 0.4, 3.0, False)
        self.assertGreater(two.kg["wall"], one.kg["wall"])
        self.assertIn("D22|SD400", two.bars)
        three = fr._Tally(None)
        fr._wall(three, dict(both, add_bar="HD22@200"), 10.0, 0.4, 3.0, False)
        self.assertGreater(three.kg["wall"], two.kg["wall"])
        self.assertTrue(any("ADD BAR" in n for n in three.notes))

    def test_labels_away_from_the_walls_take_the_basement_outer_walls(self):
        m = model()
        m["buildings"][0]["plans"][0]["measure"]["outside_faces"] = 60.0
        before = {r["key"]: r for r in fr.build_rebar(m, links())["buildings"][0]["rows"]}["B1"]
        after = {r["key"]: r for r in fr.build_rebar(m, self.links())["buildings"][0]["rows"]}["B1"]
        self.assertGreater(after["kg"]["wall"], before["kg"]["wall"])
        self.assertTrue(any("지하외벽(RW1)" in n and "60m" in n for n in after["notes"]))

    def moved(self):
        """RW1 labelled on the floor's 주심도 (S-9: 3 labels) and its enlarged part (S-10: 1), not on the
        structural plan S-1 the storey is measured on; S-11 is another section's plan of that floor."""
        found = self.links()
        found["marks"][-1]["occurrences"] = [{"plan": 3, "count": 3}, {"plan": 4, "count": 1}, {"plan": 5, "count": 5}]
        found["plans"] += [{"drawing_number": "S-9", "kind": "floor_plan", "section": "101동", "levels": ["B1"]},
                           {"drawing_number": "S-10", "kind": "floor_plan", "section": "101동", "levels": ["B1"]},
                           {"drawing_number": "S-11", "kind": "floor_plan", "section": "102동", "levels": ["B1"]}]
        return found

    def test_walls_labelled_on_another_plan_of_the_floor_count_from_its_key_plan(self):
        self.assertEqual(fr._outer_wall_marks(self.moved(), "101동", "S-1", "B1"), {"RW1": 3})
        self.assertEqual(fr._outer_wall_marks(self.moved(), "101동", "S-1", "B2"), {})  # no plan of B2 names it
        self.assertEqual(fr._outer_wall_marks(self.links(), "101동", "S-1", "B1"), {"RW1": 2})  # its own plan first

    def test_an_open_deck_plan_borrows_the_outer_walls_of_the_basement_below_within_its_walls(self):
        m = model()
        building = m["buildings"][0]
        building["plans"].append(plan(900, 50, outside=80.0))
        building["levels"].insert(0, level("B2", len(building["plans"]) - 1, 3.5, "S-0"))
        building["plans"][0]["measure"]["outside_faces"] = 0.0  # B1: an open outline measures none
        b1 = {r["key"]: r for r in fr.build_rebar(m, self.moved())["buildings"][0]["rows"]}["B1"]
        note = next(n for n in b1["notes"] if "지하외벽(RW1)" in n)
        # 80 m × 0.4 m = 32 m² of outer wall fits in the storey's 50 m² of walls; in 20 m² it is cut down
        self.assertIn("80m", note)
        building["plans"][0]["measure"]["area"] = 20.0
        thin = {r["key"]: r for r in fr.build_rebar(m, self.moved())["buildings"][0]["rows"]}["B1"]
        self.assertTrue(any("지하외벽(RW1)" in n and "80m" not in n for n in thin["notes"]))
        self.assertLess(thin["kg"]["wall"], b1["kg"]["wall"])


class WallMixTests(SimpleTestCase):
    """Wall marks labelled on a storey's plan without measured lines (구미공단4: marks on unit plans,
    rows from 옹벽 배근 일람표 pasted as Excel): each label stands for about one wall piece."""

    def links(self, count=3):
        found = links()
        found["plans"].append({"drawing_number": "S-1", "kind": "floor_plan", "section": "101동"})
        found["schedule_rows"].append([{"levels_text": "B1", "values": {
            "vertical_bar": "HD16@200", "horizontal_bar": "HD13@200", "thickness": "250"}}])
        found["marks"].append({"category": "walls", "mark": "W5", "specs": [{"rows": 3}],
                               "occurrences": [{"plan": 2, "drawing_number": "S-1", "count": count}]})
        return found

    def test_labels_without_lines_take_their_schedule_bars(self):
        self.assertEqual([(c, t) for c, _v, t in fr._wall_mix(self.links(), "101동", "S-1", "B1")], [(3, 0.25)])
        self.assertEqual(fr._wall_mix(self.links(), "101동", "S-2", "B1"), [])  # W1 there is measured: its own run
        before = {r["key"]: r for r in fr.build_rebar(model(), links())["buildings"][0]["rows"]}["B1"]
        after = {r["key"]: r for r in fr.build_rebar(model(), self.links())["buildings"][0]["rows"]}["B1"]
        self.assertGreater(after["kg"]["wall"], before["kg"]["wall"])
        self.assertTrue(any("벽 부호 3곳" in n and "4m" in n for n in after["notes"]))

    def test_the_labels_never_cover_more_than_the_storey_walls(self):
        m = model()
        m["buildings"][0]["plans"][0]["measure"]["area"] = 1.0  # 1 m² of wall: 1000 labels cannot add more
        many = {r["key"]: r for r in fr.build_rebar(m, self.links(1000))["buildings"][0]["rows"]}["B1"]
        note = next(n for n in many["notes"] if "벽 부호 1000곳" in n)
        self.assertIn("(1.0㎡)", note)
        self.assertFalse(any("부호 없는 벽" in n for n in many["notes"]))


class SlabScheduleRebarTests(SimpleTestCase):
    """Slab bars from the slab schedule rows of the marks labelled on the plan above (구미공단4 S-655)."""

    def links(self):
        data = links()
        data["schedule_rows"] += [
            [{"values": {"thickness": "250", "col_1": "HD13@150", "col_3": "HD13@150",
                         "col_a": "HD10+13@150", "col_c": "HD10+13@150"}}],
            [{"values": {"thickness": "150", "col_1": "HD10@300", "col_3": "HD10@300", "col_a": "HD10@300", "col_c": "HD10@300"}}],
        ]
        data["marks"] += [
            {"category": "slabs", "mark": "1S2", "specs": [{"rows": 3}], "occurrences": [{"plan": 1, "count": 3}]},
            {"category": "slabs", "mark": "1S6", "specs": [{"rows": 4}], "occurrences": [{"plan": 1, "count": 1}]},
        ]
        return data

    def test_alternating_bars_are_each_bar_at_twice_the_spacing(self):
        self.assertEqual(fr._slab_texts({"thickness": "250", "col_a": "HD10+13@150", "col_1": "HD13@150"}),
                         ("HD10@300", "HD13@300", "HD13@150"))

    def test_the_labelled_marks_share_the_slab_by_their_label_count(self):
        mix = fr._slab_mix(self.links(), "101동", {"sheet": "S-3", "key": "2"})
        self.assertEqual([(round(share, 2), mark) for share, _texts, mark in mix], [(0.75, "1S2"), (0.25, "1S6")])
        rebar = fr.build_rebar(model(), self.links())
        one = {r["key"]: r for r in rebar["buildings"][0]["rows"]}["1"]
        plain = rows()[1]["1"]
        self.assertGreater(one["kg"]["slab"], plain["kg"]["slab"])  # HD13@150 beats the assumed D10@200
        self.assertTrue(any("1S2 75%" in n for n in one["notes"]))
        self.assertFalse(any("슬래브 배근 일람표를 못 찾아" in n for n in one["notes"]))
