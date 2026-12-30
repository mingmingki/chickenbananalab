"""Small buildings (shops, offices, guard houses): one file with everything in it, one storey, a mat
under a part of the floor, sections without floor names. Made-up drawings, round numbers."""
import io

import ezdxf
from django.test import SimpleTestCase

from core import quantity_arch
from core import quantity_arch_finish_schedule as finish_schedule
from core import quantity_arch_finishes as finishes
from core import quantity_arch_rooms as arch_rooms
from core import quantity_arch_schedule as arch_schedule
from core import quantity_arch_takeoff as arch_takeoff
from core import quantity_facilities as facilities
from core import quantity_floor_rebar as fr
from core import quantity_floor_takeoff as ft
from core import quantity_floor_views as fv
from core import quantity_geometry as geometry
from core import quantity_levels as ql
from core import quantity_member_links as links
from core import quantity_plan_parts as parts
from core import quantity_schedules as qs
from core import quantity_sheet_identity as identity
from core import quantity_site as site


def box(x0, y0, x1, y1):
    return [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)]


def ring(x0, y0, x1, y1, t):
    """The two faces of a wall running round a building."""
    return box(x0, y0, x1, y1) + box(x0 + t, y0 + t, x1 - t, y1 - t)


def square(x, y, side):
    return [(x, y), (x + side, y), (x + side, y + side), (x, y + side)]


def text(value, x, y, h=300.0, **more):
    return {"text": value, "x": x, "y": y, "h": h, **more}


class FileNameTests(SimpleTestCase):
    def test_a_set_named_by_its_building_is_opened_and_asked(self):
        for name in ("S-811~814 301동 근생 구조도.dwg", "A-8750~1766 근린생활시설.dwg"):
            self.assertTrue(fv.may_hold_plans(name), name)
        self.assertFalse(fv.may_hold_plans("S-101 101동 1층 구조평면도.dwg"))  # a plan by its name already
        named, asked = fv.plan_files(["A-8750 근린생활시설.dwg", "S-811~814 301동 근생 구조도.dwg"])
        self.assertEqual((named, asked), ([], ["S-811~814 301동 근생 구조도.dwg", "A-8750 근린생활시설.dwg"]))

    def test_a_site_opens_the_architectural_sets_of_the_facilities_it_takes_off(self):
        named, asked = fv.plan_files(["A-201 101동 1층 평면도.dwg", "A-8750 근린생활시설.dwg", "A-8800 주민공동시설.dwg",
                                      "S-811 301동 근생 구조도.dwg"])
        self.assertEqual((named, asked), (["A-201 101동 1층 평면도.dwg"], ["S-811 301동 근생 구조도.dwg", "A-8750 근린생활시설.dwg"]))

    def test_the_titles_inside_tell_what_a_drawing_holds(self):
        doc = ezdxf.new()
        for i, value in enumerate(("301동 1층 구조평면도", "301동 종단면도", "창호일람표")):
            doc.modelspace().add_text(value, dxfattribs={"insert": (0, 1000 * i), "height": 300})
        stream = io.StringIO()
        doc.write(stream)
        self.assertEqual(fv.sheet_kinds(stream.getvalue()), {"plan", "level", "openings"})


    def test_the_rules_for_small_sheets_stay_off_towers_and_decks(self):
        self.assertTrue(fv.small_set("S-811 301동 근생 구조도.dwg", ["301동 기초평면도", "301동 1층 구조평면도", "301동 지붕층 구조평면도"]))
        self.assertTrue(fv.small_set("S-1 구조도.dwg", ["1층 구조평면도", "2층 구조평면도", "지붕층 구조평면도"]))
        for titles in (["101동 1층 구조평면도", "101동 2~15층 구조평면도", "101동 지붕층 구조평면도"],  # a tower
                       ["지하주차장 지하1층 구조평면도", "지하주차장 지붕층 구조평면도"], ["지하2층 기초구조평면도"],   # its deck
                       ["101동 1층 구조평면도"]):  # one floor of what may be a tower
            self.assertFalse(fv.small_set("S-101 구조평면도.dwg", titles), titles)
        self.assertEqual(fv.floor_of("S-102 101동 2~20층 구조평면도.dwg")["building"], "101동")
        self.assertEqual(fv.floor_of("S-811 1층 구조평면도")["floor"], "1층")
        self.assertFalse(fv.small_set("S-101 101동 1층, 지붕층 구조평면도.dwg", ["101동 1층 구조평면도", "101동 지붕층 구조평면도"],
                                      ["S-102 101동 2~20층 구조평면도.dwg"]))


    def test_a_foundation_plan_and_the_drains_under_it(self):
        self.assertEqual(fv.floor_of("301동 주심도 및 기초평면도")["discipline"], "struct")
        self.assertEqual(fv.floor_of("기초 평면도")["discipline"], "struct")
        self.assertEqual(fv.floor_of("지하2층 기초구조평면도")["discipline"], "struct")
        self.assertEqual(fv.floor_of("기초바닥 영구배수 평면도")["discipline"], "arch")

    def test_a_column_layout_beside_the_framing_plans_is_no_plan_to_ask(self):
        deck, frame = "S-841~854 지하주차장 주심도.dwg", "S-861~877 지하1층 구조평면도.dwg"
        self.assertEqual(fv.plan_files([deck, frame, "S-811 301동 근생 구조도.dwg"]), ([frame], ["S-811 301동 근생 구조도.dwg"]))
        self.assertEqual(fv.plan_files([deck])[1], [deck])  # the only structural set there is
        gate = "S-871 문주 구조도.dwg"  # its "지붕층 구조평면도" is no storey of the site's untitled deck
        self.assertEqual(fv.plan_files([frame, gate]), ([frame], []))
        self.assertEqual(fv.plan_files([gate])[1], [gate])


class FacilityTests(SimpleTestCase):
    def test_which_files_are_of_one_small_building(self):
        self.assertEqual(facilities.facility_of("S-811~814 301동 근생 구조도.dwg"), ("근린생활시설", "301동"))
        self.assertEqual(facilities.facility_of("S-801,802 203동관리사무소 구조도.dwg"), ("관리사무소", "203동"))
        self.assertEqual(facilities.facility_of("A-8750~1766 근린 생활시설.dwg"), ("근린생활시설", None))
        for name in ("101동 및 근린생활시설 입면도.dwg", "101,102동 근생.dwg", "아파트 상가 입면도.dwg", "S-101 101동 구조평면도.dwg",
                     "관리사무소, 경로당.dwg"):
            self.assertIsNone(facilities.facility_of(name), name)

    def test_a_guard_house_drawn_once_is_found_under_another_number(self):
        files = ["A-8150 203동 관리사무소.dwg", "A-8650 307동 경비실.dwg", "A-201 203동 입면도.dwg"]
        self.assertEqual(facilities.own_files(files, "203동", "경비실"), ["A-8650 307동 경비실.dwg"])
        self.assertEqual(facilities.own_files(files, "203동", "관리사무소"), ["A-8150 203동 관리사무소.dwg"])
        two = ["A-8650 307동 경비실.dwg", "A-8660 308동 경비실.dwg"]
        self.assertEqual(facilities.own_files(two, "203동", "경비실"), [])  # which of the two is not known
        self.assertEqual(facilities.split_name("203동 경비실"), ("203동", "경비실"))
        self.assertEqual(facilities.split_name("지하주차장"), ("지하주차장", None))

    def plans(self, *files):
        return [{"floor": {"building": "203동", "floor": "1층"}, "file": f} for f in files]

    def test_a_facility_numbered_like_a_tower_gets_a_name_of_its_own(self):
        plans, _views = fv._name_facilities(self.plans("S-101 203동 구조평면도.dwg", "S-801 203동 관리사무소 구조도.dwg"), [])
        self.assertEqual([p["floor"]["building"] for p in plans], ["203동", "203동 관리사무소"])
        plans, _views = fv._name_facilities(self.plans("S-801 203동 관리사무소 구조도.dwg"), [])
        self.assertEqual(plans[0]["floor"]["building"], "203동")  # nothing to tell it from

    def test_each_facility_reads_its_own_sections(self):
        section = lambda *chain: {"203동": {"elevations": {}, "heights": {}, "uncertain": [], "chains": [list(chain)]}}
        table = {"sections": {"203동": {"elevations": {"1": 10.0, "2": 13.0}, "heights": {}}},
                 "facilities": {"A-8150 203동 관리사무소.dwg": section(0.6, 4.0),
                                "A-8650 307동 경비실.dwg": {"307동": section(0.5, 3.2)["203동"]}}}
        plans, _views = fv._name_facilities(self.plans("S-101 203동 구조평면도.dwg", "S-801 203동 관리사무소 구조도.dwg",
                                                       "S-831 203동 경비실 구조도.dwg"), [])
        own = fv._facility_heights(table, plans)["sections"]
        self.assertEqual(own["203동 관리사무소"]["chains"], [[0.6, 4.0]])
        self.assertEqual(own["203동 경비실"]["chains"], [[0.5, 3.2]])
        self.assertEqual(own["203동"]["elevations"], {"1": 10.0, "2": 13.0})  # the tower keeps its own

    def test_each_facility_reads_its_own_window_schedule(self):
        sheet = lambda name, h: {"types": {"AW-1": {"code": "AW-1", "kind": "window", "width": 2.0, "height": h, "sheet": name}}}
        merged = arch_schedule.merge([sheet("A-8150 203동 관리사무소", 1.1), sheet("A-501 창호일람표", 1.5)])
        self.assertEqual(merged["types"]["AW-1"]["height"], 1.5)
        self.assertEqual(arch_schedule.types_for(merged, "203동 관리사무소")["AW-1"]["height"], 1.1)
        self.assertEqual(arch_schedule.types_for(merged, "203동")["AW-1"]["height"], 1.5)
        self.assertEqual(arch_schedule.types_for(merged, "203동", "관리사무소")["AW-1"]["height"], 1.1)  # its number alone

    def test_a_shop_without_a_tower_of_its_number_says_what_it_is(self):
        plans, views = fv._name_facilities(self.plans("S-801 203동 관리사무소 구조도.dwg"),
                                           [{"building": "203동", "file": "A-8150 관리사무소.dwg"}, {"building": "101동", "file": "A-201 101동.dwg"}])
        self.assertEqual((plans[0]["floor"]["building"], plans[0]["floor"]["facility"]), ("203동", "관리사무소"))
        self.assertEqual([v.get("facility") for v in views], ["관리사무소", None])

    def test_the_schedule_named_after_the_building_comes_first(self):
        files = ["S-201~233 101동 구조평면도.dwg", "S-581 공통 일람표.dwg", "S-651~659 주차장 일람표.dwg", "S-301 102~104동 구조평면도.dwg"]
        ranks = lambda name: [links._file_rank(file, name) for file in files]
        self.assertEqual(ranks("지하주차장"), [2, 1, 0, 2])
        self.assertEqual(ranks("101동"), [0, 1, 2, 2])
        self.assertEqual(ranks("103동"), [2, 1, 2, 0])
        found = {"plans": [{"file": file, "kind": "schedule"} for file in files],
                 "marks": [{"category": "slabs", "mark": "1S1", "specs": [{"plan": i, "rows": i} for i in range(3)]}],
                 "slab_thickness": {"marks": {"1S1": 150}, "default": None,
                                    "files": {files[0]: {"marks": {"1S1": 150}}, files[2]: {"marks": {"1S1": 250}}}}}
        deck, tower = links.own_links(found, {"name": "지하주차장"}), links.own_links(found, {"name": "101동"})
        self.assertEqual([s["rows"] for s in deck["marks"][0]["specs"]], [2, 1, 0])
        self.assertEqual((deck["slab_thickness"]["marks"], tower["slab_thickness"]["marks"]), ({"1S1": 250}, {"1S1": 150}))

    def test_the_same_mark_in_two_sets_is_each_buildings_own(self):
        found = {"plans": [{"file": "a.dwg", "kind": "floor_plan", "section": "501동", "drawing_number": "S-1"},
                           {"file": "a.dwg", "kind": "schedule", "drawing_number": "S-2"},
                           {"file": "b.dwg", "kind": "floor_plan", "section": "101동", "drawing_number": "S-9"},
                           {"file": "c.dwg", "kind": "schedule", "drawing_number": "S-10"}],
                 "marks": [{"category": "walls", "mark": "W1", "specs": [{"plan": 1, "rows": 0}, {"plan": 3, "rows": 1}],
                            "occurrences": [{"plan": 0, "count": 2}, {"plan": 2, "count": 5}]}]}
        found["plans"][0].update(levels=["FDN"], specs=[{"kind": "thickness", "text": "MAT THK : 600"}])
        found["plans"][2].update(levels=["FDN"], specs=[{"kind": "thickness", "text": "MAT THK : 1000"}], section=None)
        self.assertEqual(links.own_sets(found), {"a.dwg"})
        self.assertEqual(ft.foundation_specs(links.own_links(found, {"name": "501동", "levels": [{"sheet": "S-1"}]}), "501동")[0], 0.6)
        self.assertEqual(ft.foundation_specs(links.own_links(found, {"name": "101동", "levels": [{"sheet": "S-9"}]}), "101동")[0], 1.0)
        shop = links.own_links(found, {"name": "501동", "levels": [{"sheet": "S-1"}]})["marks"][0]
        tower = links.own_links(found, {"name": "101동", "levels": [{"sheet": "S-9"}]})["marks"][0]
        self.assertEqual([s["rows"] for s in shop["specs"]], [0])
        self.assertEqual([s["rows"] for s in tower["specs"]], [1])


class OneStoreySheetTests(SimpleTestCase):
    def test_columns_below_and_framing_above_share_a_sheet(self):
        texts = [text("203동 주심도", 1000, 1000), text("203동 구조평면도", 30000, 1000), text("203동 주심도, 구조평면도", 50000, 500, 500, handle="T")]
        row = {"drawing_title": "203동 주심도, 구조평면도, 일람표", "frame_bbox": [0, 0, 60000, 40000], "text_handles": ["T"]}
        for _again in range(2):  # read a second time it says the same
            identity._name_one_storey([row], texts)
            self.assertEqual([t["text"] for t in texts[:2]], ["203동 1층 구조평면도", "203동 지붕층 구조평면도"])
        self.assertEqual(texts[0]["said"], "203동 주심도")
        self.assertTrue(row["with_tables"])

    def test_a_drawing_without_a_caption_is_no_plan_beside_schedules(self):
        captions = [{"text": "1층 구조평면도", "x": 5000, "y": -1000, "h": 300}]
        groups = [(0, 0, 10000, 8000), (30000, -9000, 34000, -5000)]  # the second lies below every caption
        self.assertEqual([c is not None for _b, c in fv.caption_groups(groups, captions, strict=True)], [True, False])
        self.assertTrue(all(c is not None for _b, c in fv.caption_groups(groups, captions)))


class HeightTests(SimpleTestCase):
    def test_heights_from_the_dimensions_beside_a_section(self):
        dims = [{"axis": "y", "ends": [0, 4000], "at": 100}, {"axis": "y", "ends": [4000, 4600], "at": 100},
                {"axis": "y", "ends": [0, 900], "at": 9000}, {"axis": "x", "ends": [0, 8000], "at": 0}]
        chains = ql.height_chains(dims)
        self.assertEqual(chains, [[0.6, 4.0]])
        self.assertEqual(ql.chain_storeys(chains, 1), {"parapet": 0.6, "heights": [[4.0]]})
        self.assertIsNone(ql.chain_storeys([[4.0, 0.6]], 1))  # no parapet tops it

    def drawn(self, chains, elevations=None):
        table = {"sections": {"301동": {"elevations": elevations or {}, "chains": chains}}}
        return fv._drawn_heights(table, "301동", ["1", "R"], [{"model": {"level_marks": []}}], {"1": 0})

    def test_a_section_naming_only_the_ground_floor_still_gives_its_height_by_dimensions(self):
        self.assertEqual(self.drawn([[0.5, 3.2]], {"1": 54.0})["1"]["height"], 3.2)
        self.assertEqual(self.drawn([[0.5, 3.2]])["R"]["height"], 0.5)
        self.assertEqual(self.drawn([[0.5, 3.2]], {"1": 54.0, "R": 57.5}), {})  # the levels themselves say it

    def test_a_towers_chain_is_left_alone(self):
        chain = [0.3, 2.6, 2.7] + [2.85] * 25
        table = {"sections": {"101동": {"elevations": {}, "chains": [chain]}}}
        keys = [str(n) for n in range(1, 26)] + ["R", "PH"]
        self.assertEqual(fv._drawn_heights(table, "101동", keys, [], {}), {})

    def test_a_floor_stepping_under_one_roof(self):
        self.assertEqual(ql.stepped_heights([4.0, 5.0], [51.0, 51.5, 52.0]), 56.0)
        self.assertIsNone(ql.stepped_heights([4.0, 5.0], [51.0, 51.2]))  # two roofs


class MemberTests(SimpleTestCase):
    def test_the_floor_area_ends_at_the_drawn_lines(self):
        rects, _outside = fv._footprint(ring(0.0, 0.0, 10.03, 8.07, 0.2))
        self.assertAlmostEqual(sum((r[2] - r[0]) * (r[3] - r[1]) for r in rects), 10.03 * 8.07, delta=0.05)

    def test_a_multiline_gives_its_two_edges(self):
        doc = ezdxf.new(setup=True)
        line = doc.modelspace().add_mline([(0, 0), (5000, 0)], dxfattribs={"scale_factor": 200})
        self.assertEqual(len(geometry.multiline_lines(line)), 2)

    def test_a_crossed_box_in_a_wall_is_an_opening(self):
        wall = [[(0.0, 0.0), (6.0, 0.0)], [(0.0, 0.2), (6.0, 0.2)], [(2.0, 0.0), (4.0, 0.2)], [(2.0, 0.2), (4.0, 0.0)]]
        left, openings = parts.crossed_openings(wall)
        self.assertEqual([(round(o["length"], 2), round(o["t"], 2)) for o in openings], [(2.0, 0.2)])
        self.assertAlmostEqual(sum(parts._length(line) for line in left), 8.0, places=2)  # two faces of 2 + 2 m
        items = [("W", None, [(x * 1000, y * 1000) for x, y in line]) for line in wall]
        self.assertEqual(len(parts.without_crosses(items)), 2)

    def member(self, category, points):
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        return (category, min(xs), min(ys), max(xs), max(ys), points)

    def test_a_part_section_beside_the_plan_is_left_out(self):
        plan = [self.member("wall", [(a * 1000, b * 1000), (c * 1000, d * 1000)]) for a, b, c, d in ring(5, 5, 25, 15, 0.2)]
        detail = [self.member("beam", [(a * 1000, b * 1000), (c * 1000, d * 1000)]) for a, b, c, d in box(30, 6, 30.4, 6.8)]
        found = parts.detail_drawings(plan + detail, (0, 0, 40000, 20000), [text('"A" 부분 단면도', 29500, 5000)], fv.is_plan_title)
        self.assertEqual(found, set(range(len(plan), len(plan) + 4)))
        bars = [self.member("wall", [(x, 6000), (x, 13000)]) for x in (32000, 32060, 32540, 32600)]
        found = parts.detail_drawings(plan + bars, (0, 0, 40000, 20000), [text("W1 벽체 배근도", 32200, 14300)], fv.is_plan_title)
        self.assertEqual(found, set(range(len(plan), len(plan) + 4)))

    def test_the_building_next_door_is_left_out_by_its_note(self):
        own = [self.member("wall", [(a * 1000, b * 1000), (c * 1000, d * 1000)]) for a, b, c, d in ring(5, 5, 15, 15, 0.2)]
        other = [self.member("wall", [(a * 1000, b * 1000), (c * 1000, d * 1000)]) for a, b, c, d in ring(20, 5, 32, 15, 0.2)]
        marks = [[6, 6, "C1"], [14, 6, "C1"], [6, 14, "C1"], [14, 14, "C1"]]
        note = [text("(아파트구조평면도참조)", 24000, 10000, 200)]
        taken = parts.other_building(own + other, ["S-WALL"] * 8 + ["X-WALL"] * 8, (0, 0, 40000, 20000), note, marks)
        self.assertEqual((len(taken), min(min(s[0], s[2]) for s in taken)), (8, 20.0))
        self.assertEqual(parts.other_building(own + other, ["S-WALL"] * 8 + ["X-WALL"] * 8, (0, 0, 40000, 20000), [], marks), [])

    def test_a_roof_plan_is_set_exactly_on_the_floor_below(self):
        fixed = [list(line) for line in ring(0, 0, 20, 9, 0.2)]
        moving = [[a - 7.83, b - 2.04, c - 7.83, d - 2.04] for a, b, c, d in fixed]
        dx, dy = site.refined(moving, fixed, 7.6, 2.2)  # the grid's place, a cell off
        self.assertAlmostEqual(dx, 7.83, delta=0.011)
        self.assertAlmostEqual(dy, 2.04, delta=0.011)


class TurnedLabelTests(SimpleTestCase):
    """Beam names written along their beams: "RB1" up the sheet beside its beam, "TB1" across it."""

    def lengths(self, turn):
        beam = lambda x0, y0, x1, y1: [(x0, y0, x1, y0, "beams"), (x0, y1, x1, y1, "beams")] if x1 - x0 > y1 - y0 else [
            (x0, y0, x0, y1, "beams"), (x1, y0, x1, y1, "beams")]
        segments = beam(0, 0, 400, 8000) + beam(400, 3800, 3000, 4200)
        labels = [text("RB1", 700, 5200, 250, layer="S-BEAM-NAME", **({"turn": 90.0} if turn else {})),
                  text("TB1", 500, 4350, 250, layer="S-BEAM-NAME")]
        labels = [dict(label, family="beams", mark=label["text"]) for label in labels]
        return {mark: row["length_mm"] for mark, row in geometry.measure(segments, [], labels, "beams")["marks"].items()}

    def test_a_label_across_a_beam_is_the_crossing_beams(self):
        found = self.lengths(turn=True)
        self.assertEqual((found["RB1"], found["TB1"]), (8000, 2600))

    def test_where_all_labels_are_level_the_nearest_counts_as_before(self):
        self.assertIn("RB1", self.lengths(turn=False))

    def test_the_direction_of_a_label_is_read_from_the_drawing(self):
        doc = ezdxf.new()
        msp = doc.modelspace()
        msp.add_text("RB1", dxfattribs={"insert": (0, 0), "height": 250, "rotation": 90})
        msp.add_text("TB1", dxfattribs={"insert": (0, 5000), "height": 250})
        msp.add_mtext("RB2", dxfattribs={"insert": (0, 9000), "char_height": 250, "text_direction": (0, 1, 0)})
        found = {t["text"]: t.get("turn") for t in identity.extract_sheet_evidence(doc)["texts"]}
        self.assertEqual(found, {"RB1": 90.0, "TB1": None, "RB2": 90.0})


class WallsAndBeamsTests(SimpleTestCase):
    def test_a_beam_takes_the_top_of_the_wall_under_it(self):
        wall = box(0.0, 0.0, 6.0, 0.2)
        beam = [(0.0, -0.1, 6.0, -0.1), (0.0, 0.3, 6.0, 0.3)]
        self.assertAlmostEqual(ft.walls_under_beams(wall, beam, section=1.2), 1.2, delta=0.01)
        half = [(0.0, -0.1, 3.0, -0.1), (0.0, 0.3, 3.0, 0.3)]
        self.assertAlmostEqual(ft.walls_under_beams(wall, half, section=1.2), 0.6, delta=0.03)
        self.assertEqual(ft.walls_under_beams(wall, [(0.0, 3.0, 6.0, 3.0), (0.0, 3.4, 6.0, 3.4)]), 0.0)
        column = [square(0.0, -0.15, 0.5)]
        self.assertAlmostEqual(ft.walls_under_beams(wall, beam, column, 1.1), 1.1, delta=0.01)

    def test_and_the_wall_over_an_opening(self):
        gap = [[1.0, 0.0, 3.0, 0.0, 0.2, 0.0, 1.0]]
        metres, area = ft.gaps_under_beams(gap, [(0.0, -0.1, 6.0, -0.1), (0.0, 0.3, 6.0, 0.3)])
        self.assertAlmostEqual(metres, 2.0, delta=0.05)
        self.assertAlmostEqual(area, 0.4, delta=0.02)
        self.assertEqual(ft.gaps_under_beams(gap, [(0.0, 5.0, 6.0, 5.0), (0.0, 5.4, 6.0, 5.4)]), (0.0, 0.0))

    def test_a_column_between_two_walls_is_no_window(self):
        measured = {"window_gap_lines": [[2.0, 0.0, 2.5, 0.0, 0.2, 0.0, 1.0], [4.0, 0.0, 6.0, 0.0, 0.2, 0.0, 1.0]]}
        ft._drop_column_gaps(measured, [square(2.0, -0.15, 0.5)])
        self.assertEqual((measured["window_gap_count"], measured["window_gaps"]), (1, 2.0))

    def test_no_end_bars_where_a_wall_runs_into_a_column(self):
        faces = [(0.5, 0.0, 5.0, 0.0), (0.5, 0.2, 5.0, 0.2)]
        ends = []
        pieces, openings = fr.wall_pieces(faces, [square(0.0, -0.15, 0.5)], (), ends)
        self.assertEqual(([round(length, 1) for length, _t in pieces], openings, ends), ([4.5], [], [1]))

    def test_a_column_or_a_measured_window_in_the_gap_is_no_second_opening(self):
        faces = [(0.0, 0.0, 3.0, 0.0), (0.0, 0.2, 3.0, 0.2), (4.0, 0.0, 7.0, 0.0), (4.0, 0.2, 7.0, 0.2)]
        self.assertEqual([round(w, 2) for w in fr.wall_pieces(faces)[1]], [1.0])
        self.assertEqual(fr.wall_pieces(faces, [[(3.0, -0.2), (4.0, -0.2), (4.0, 0.4), (3.0, 0.4)]])[1], [])
        self.assertEqual(fr.wall_pieces(faces, (), [[3.0, 0.0, 4.0, 0.0, 0.2, 0.0, 1.0]])[1], [])

    def test_a_roof_sheet_drawing_the_walls_below_again_has_no_walls_of_its_own(self):
        lines = [list(line) for line in ring(0, 0, 10, 8, 0.2)]
        roof = {"parapet": 0.6, "open_roof": True}
        fv._note_walls_from_below(roof, {"walls": lines, "slab": [[0, 0, 10, 8]]}, {"walls": lines, "slab": [[0, 0, 10, 8]]})
        self.assertEqual(roof["from_below"], 1.0)
        self.assertAlmostEqual(roof["edge_free"], 36.0, delta=0.5)  # so a parapet stands all round

    def test_the_model_shows_only_what_stands_on_an_open_roof(self):
        lines, curb = [list(line) for line in ring(0, 0, 10, 8, 0.2)], [[4.0, 4.0, 5.0, 4.0], [4.0, 4.2, 5.0, 4.2]]
        below = {"walls": lines, "cols": [square(5.0, 1.0, 0.5)], "slab": [[0, 0, 10, 8]]}
        for clear, left in ((True, (2, 0)), (False, (len(lines) + 2, 1))):  # a plan used by another storey too stays whole
            sheet = {"walls": lines + curb, "cols": [square(5.0, 1.0, 0.5)], "slab": [[0, 0, 10, 8]]}
            fv._note_walls_from_below({"open_roof": True}, sheet, below, clear)
            self.assertEqual((len(sheet["walls"]), len(sheet["cols"])), left)


    def test_nothing_is_missing_over_an_open_roof(self):
        from core.test_quantity_floor_takeoff import level, plan
        roof = dict(level("R", 1, 0.6, "S-2"), open_roof=True)
        model = {"buildings": [{"name": "301동", "levels": [level("1", 0, 4.0, "S-1"), roof], "plans": [plan(200, 12), plan(200, 3)]}]}
        rows = {r["key"]: r for r in ft.build_takeoff(model)["buildings"][0]["rows"]}
        self.assertEqual([gap["kind"] for gap in rows["R"].get("gaps") or []], [])
        self.assertTrue(any("난간벽" in note for note in rows["R"]["notes"]))
        self.assertFalse(any("위층 평면이 없어" in note for note in rows["R"]["notes"]))

    def test_no_wall_is_asked_about_on_an_open_roof(self):
        from core import quantity_review_questions as questions
        arch = {"unread_layers": {"PX": {"length": 40.0, "thickness": 0.1, "spots": []}}}
        views = [{"plan_id": key, "svg": "", "arch": arch} for key in ("p1", "p2")]
        for clear, asked in ((3.8, ["layer:PX"]), (0.6, [])):
            rows = [{"plan_id": "p1", "label": "1층", "clear": clear}, {"plan_id": "p2", "label": "지붕층", "clear": 0.6}]
            found = questions.collect({"buildings": [{"name": "301동", "rows": rows}]}, views)
            self.assertEqual([q["id"] for q in found if q["kind"] == "layer"], asked)
            self.assertTrue(all(q["where"] == "301동 1층" for q in found if q["kind"] == "layer"))


class MatTests(SimpleTestCase):
    def test_the_mat_without_the_walls_drawn_beside_it(self):
        plan = {"slab": [[0, 0, 10, 8], [10, 0, 16, 0.2]]}
        self.assertEqual(parts.mat_outline(plan), {"area": 80.0, "outline": 36.0})
        self.assertIsNone(parts.mat_outline({"slab": [[0, 0, 10, 8]], "slab_approximate": True}))

    def model(self, area, storeys=1, mat=None):
        side = area ** 0.5
        plan = {"slab": [[0, 0, side, side]], "slab_area": area, "hull_area": area, "walls": [], "beams": [], "cols": [], "opens": [],
                "measure": {"area": 4.0, "faces": 40.0, "outside_faces": 20.0, "outline": 4 * side}}
        levels = [{"key": str(n), "label": f"{n}층", "elev": 3.0 * n, "height": 3.0, "plan": 0} for n in range(1, storeys + 1)]
        return {"buildings": [{"name": "301동", "plans": [plan], "levels": levels, **({"mat": mat} if mat else {})}]}

    def foundation(self, model, **more):
        return {r["key"]: r for r in ft.build_takeoff(model, **more)["buildings"][0]["rows"]}["FT"]

    def test_a_small_building_is_not_given_a_towers_mat(self):
        self.assertEqual(self.foundation(self.model(200))["foundation"]["thickness"], 0.6)
        self.assertEqual(self.foundation(self.model(200), learned={"foundation:tower": 1.4})["foundation"]["thickness"], 0.6)
        self.assertEqual(self.foundation(self.model(900))["foundation"]["thickness"], 1.0)
        self.assertEqual(self.foundation(self.model(200, storeys=12))["foundation"]["thickness"], 1.0)
        self.assertTrue(self.foundation(self.model(200))["approximate"])  # still an assumption, kept out of the totals

    def test_only_the_drawn_mat_is_a_foundation(self):
        row = self.foundation(self.model(400, mat={"area": 300.0, "outline": 70.0}))
        self.assertAlmostEqual(row["foundation"]["area"], 300.0)
        self.assertAlmostEqual(row["concrete"]["foundation"], 180.0)


class ScheduleTests(SimpleTestCase):
    def test_a_wall_drawn_as_a_detail_with_its_bars_written_out(self):
        texts = [text("W1 벽체 배근도", 0, 3000, 300), text("(Thk=200mm)", 100, 2500, 250), text("HD13@200(수직근)", 0, 1900, 250),
                 text("HD10@200(수평근)", 0, 1500, 250)]
        found = [t for t in qs.read_tables(texts) if t["mark"] == "W1"]
        self.assertEqual(found[0]["rows"][0]["values"], {"thickness": "200", "vertical_bar": "HD13@200", "horizontal_bar": "HD10@200"})

    def test_a_note_for_the_members_without_a_mark(self):
        match = qs.UNLABELLED.search("표기하지 않은 벽체 : W1")
        self.assertEqual((match.group("word").strip(), match.group("mark")), ("벽체", "W1"))
        self.assertEqual(qs.UNLABELLED.search("1. 표기없는 슬래브 : 1S1").group("mark"), "1S1")
        self.assertIsNone(qs.UNLABELLED.search("미표기 벽체 : 200THK"))

    def test_the_size_written_in_the_circle_of_a_window_type(self):
        texts = [("SSD", 0, 100, 100), ("3.83X3.5", -20, -60, 60), ("SSD-1", 5000, 0, 100), ("4.15X2.8", 5000, -120, 60)]
        types = arch_schedule.read_opening_schedule([t for t in texts if "SSD-1" in t[0] or "4.15" in t[0]], "A-1")["types"]
        self.assertEqual([(t["width"], t["height"]) for t in types.values()], [(4.15, 2.8)])

    def test_an_opening_drawn_on_the_structural_plan_takes_the_type_as_wide_as_it(self):
        model = {"buildings": [{"name": "301동", "levels": [{"key": "1", "plan": 0}, {"key": "R", "plan": 0}],
                                "plans": [{"gaps": [[0, 0, 4.13, 0, 0.2, 0, 1], [6, 0, 7.0, 0, 0.2, 0, 1]]}]}]}
        schedule = {"types": {"SSD-1": {"width": 4.1, "height": 2.8}, "AW-1": {"width": 2.0, "height": 1.2}}}
        self.assertEqual(arch_takeoff.drawn_opening_heights(model, schedule), {("301동", "1"): 2.8})

    def test_the_roof_slab_of_the_note_is_found_under_its_bare_mark(self):
        def row(bar):
            return [{"values": {"thickness": "150", "col_1": bar, "col_3": bar, "col_a": bar, "col_c": bar}}]
        plan = {"kind": "floor_plan", "section": "301동", "drawing_number": "S-2", "levels": ["R"]}
        spec = {"category": "foundations"}  # a slab list reads like a mat's
        ground = dict(plan, drawing_number="S-1", levels=["1"])
        found = {"plans": [plan, ground], "schedule_rows": [row("HD10@250"), row("HD10@150")], "marks": [
            {"category": "slabs", "mark": "RS1", "specs": [], "unlabelled_default_plans": [{"plan": 0}]},
            {"category": "slabs", "mark": "S1", "specs": [dict(spec, schedule_mark="1S1", levels=["1"], rows=0),
                                                          dict(spec, schedule_mark="RS1", levels=["R"], rows=1)]}]}
        self.assertEqual(fr._slab_mix(found, "301동", {"sheet": "S-2", "key": "R"}), [(1.0, ("HD10@150",) * 4, "RS1")])
        found["marks"][0]["unlabelled_default_plans"], found["marks"][1]["occurrences"] = [], [{"plan": 0, "count": 3}]
        self.assertEqual(fr._slab_mix(found, "301동", {"sheet": "S-2", "key": "R"})[0][1], ("HD10@150",) * 4)


def paths(kind, lines, layer="L"):
    return [((kind, layer), min(a, c) * 1000, min(b, d) * 1000, max(a, c) * 1000, max(b, d) * 1000, [(a * 1000, b * 1000), (c * 1000, d * 1000)])
            for a, b, c, d in lines]


def mm(items, at):
    return [(*item[:at], item[at] * 1000, item[at + 1] * 1000) for item in items]


class OneStoreyArchitectureTests(SimpleTestCase):
    """Two shops with glass fronts, a toilet with a stall beside them, another building behind."""
    # two shops of 5 m: concrete side and rear walls, columns 0.4 m wide between the fronts
    frame = (box(0, 8.0, 10.2, 8.2) + box(0, 0.2, 0.2, 8.0) + box(10.0, 0.2, 10.2, 8.0)
             + box(0, 0, 0.4, 0.2) + box(4.9, 0, 5.3, 0.2) + box(9.8, 0, 10.2, 0.2))
    # the partition between them (both faces drawn with two boards) and a lining on the rear wall
    dry = [(x, 0.2, x, 7.8) for x in (5.0, 5.01, 5.19, 5.2)] + [(5.0, 7.8, 5.2, 7.8), (0.2, 7.8, 5.0, 7.8), (5.2, 7.8, 10.0, 7.8)]
    # a toilet: block walls with a door in front, a stall behind a door of its own
    toilet = (box(10.2, 3.8, 14.6, 4.0) + box(14.4, 0.2, 14.6, 3.8) + box(10.2, 0, 11.7, 0.2) + box(12.7, 0, 14.6, 0.2)
              + box(13.0, 0.2, 13.1, 1.4) + box(13.0, 2.2, 13.1, 3.8))
    behind = box(0, 12.0, 6.0, 12.2) + box(0, 16.0, 6.0, 16.2) + box(0, 12.2, 0.2, 16.0) + box(5.8, 12.2, 6.0, 16.0)
    leader = [(12.0, 4.9, 12.0, 2.0)]

    def measured(self, alone=True):
        lines = paths("frame", self.frame) + paths("dry", self.dry) + paths("masonry", self.toilet + self.behind) + paths("other", self.leader)
        tags = mm([("SSD1", 2.6, -1.0), ("SSD2", 7.5, -1.0)], 1)
        printed = {"sizes": mm([(4.4, 3.0, 2.6, -0.7), (4.4, 3.4, 7.5, -0.7)], 2), "letters": [], "ceilings": mm([(3.2, 2.5, 3.5)], 1)}
        doors = [("D1", "door", 12200.0, 100.0, 1000.0, None, True), ("D2", "door", 13050.0, 1800.0, 800.0, None, True),
                 ("D3", "door", 3000.0, 14000.0, 900.0, None, True)]
        names = mm([("근생 101", 2.5, 4.0), ("근생 102", 7.5, 4.0), ("상가화장실", 12.0, 5.2)], 1)
        return quantity_arch.measure(lines, (-2000.0, -2000.0, 20000.0, 18000.0), doors, tags, names, printed, alone=alone)

    def test_a_shop_front_known_by_its_circle_closes_the_shop(self):
        found = {tuple(room["names"]): room for room in self.measured()["rooms"]}
        self.assertEqual({name for names in found for name in names}, {"근생 101", "근생 102", "상가화장실"})
        shop = found[("근생 101",)]
        self.assertAlmostEqual(shop["area"], 4.8 * 7.7, delta=1.5)
        self.assertEqual((shop["class"], shop["ceiling_height"], [o["name"] for o in shop["openings"]]), ("shop", 3.2, ["SSD1"]))

    def test_a_name_beside_its_room_is_led_into_it_and_the_stall_is_the_toilets(self):
        toilets = [room for room in self.measured()["rooms"] if room["names"] == ["상가화장실"]]
        self.assertEqual([room["class"] for room in toilets], ["wet", "wet"])
        self.assertEqual([bool(room.get("part")) for room in toilets], [False, True])

    def test_a_partition_counts_once_and_a_lining_does_not(self):
        dry = self.measured()["walls"]["dry"]
        self.assertAlmostEqual(dry["length"], 7.6, delta=0.2)
        self.assertAlmostEqual(dry["thickness"], 0.2, delta=0.02)

    def test_the_building_drawn_behind_is_left_out(self):
        alone, site_plan = self.measured(), self.measured(alone=False)
        self.assertEqual([o["name"] for o in alone["openings"]], ["D1", "D2", "SSD1", "SSD2"])
        self.assertIn("D3", [o["name"] for o in site_plan["openings"]])
        self.assertGreater(site_plan["walls"]["masonry"]["length"] - alone["walls"]["masonry"]["length"], 15.0)

    def test_the_fronts_of_the_shops_give_the_height_of_the_outer_openings(self):
        arch = self.measured()
        self.assertEqual({o["name"]: o.get("outside") for o in arch["openings"] if o.get("outside")}, {"SSD1": 1, "SSD2": 1})
        view = {"building": "301동", "floor": "1층", "group": "ground", "order": 1, "discipline": "arch", "arch": arch}
        self.assertEqual(arch_takeoff.outer_opening_heights([view], {})[("301동", "1")], 3.2)

    def test_a_block_does_not_take_a_gap_far_from_it(self):
        walls = {"frame": [(0.0, 0.0, 2.0, 0.0), (3.0, 0.0, 5.0, 0.0)]}
        self.assertEqual(quantity_arch._gap_at(2.5, 1.0, 0.9, walls)[0], (2.5, 0.0))
        self.assertIsNone(quantity_arch._gap_at(2.5, 1.0, 0.9, walls, quantity_arch.BLOCK_GAP_REACH_M))
        self.assertIsNone(quantity_arch._gap_at(2.5, 1.0, 2.0, walls))  # a wider window

    def test_layers_that_hold_no_wall_are_not_asked_about(self):
        strips = [line for i in range(4) for line in box(0, i, 5, i + 0.1)]
        self.assertEqual(set(quantity_arch.unread_layers({"PX": strips, "XR$0$INSUL": strips, "TREE": strips, "0-단열재": strips})), {"PX"})


class OneStoreyFinishTests(SimpleTestCase):
    def test_a_plan_titled_by_its_building_alone_is_the_ground_floor(self):
        for title in ("301동 근린생활시설 평면도", "관리사무소 평면도"):
            floor = fv.floor_of(title)
            self.assertEqual((floor["floor"], floor.get("whole")), ("1층", True), title)
        self.assertFalse(fv.floor_of("301동 2층 평면도").get("whole"))

    def test_short_layer_names_are_read_on_architectural_drawings_only(self):
        names = ("BW", "XR$0$CON", "WID", "DOR", "W-GL", "BEAM")
        self.assertEqual([fv.arch_layer_category(n) for n in names], ["masonry", "frame", "opening", "opening", "opening", None])
        self.assertEqual([fv.layer_category(n) for n in names[:3]], [None, None, None])

    def test_shops_and_offices_are_rooms(self):
        self.assertTrue(arch_rooms.is_room_name("근생 101"))
        self.assertEqual([arch_rooms.room_class([n]) for n in ("근생101", "매장", "방풍실", "숙직실", "장애인화장실(여)")],
                         ["shop", "shop", "common", "room", "wet"])

    def test_the_schedule_row_a_name_ends_with(self):
        rows = {"rooms": {"화장실": {"n": 1}, "MDF실": {"n": 2}, "매장": {"n": 3}}}
        self.assertEqual([finish_schedule.match(rows, [n]) for n in ("장애인화장실", "MDF", "창고")], [{"n": 1}, {"n": 2}, None])
        self.assertIn("shop", finishes.RULES)
