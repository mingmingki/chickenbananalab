"""Floor-by-floor colored plans: layer materials, floor names, file choice, drawing walk and the job."""
import copy
import io
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import ezdxf
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings

from core import quantity_floor_views as fv
from core import quantity_views as views


class MaterialAndFloorTests(SimpleTestCase):
    def test_layers_map_to_materials_and_noise_is_dropped(self):
        cases = {
            "단위세대-Conc": "frame", "XR-주동 평면도|단위세대-Brick": "masonry", "단위세대-ALC": "alc",
            "단위세대-석고보드": "dry", "WALL-Gboard": "dry", "단위세대-WIN": "opening", "단위세대-DOOR": "opening",
            "0_STR_COL": "frame", "0_STR_WALL": "frame", "0_STR_GIRDER": "beam", "0_STR_BEAM": "beam",
            "0_STR_COL_NAME": None, "단위세대-CEN": None, "A-TEXT": None, "Bubble": None, "HAT": None,
            "점형블럭": None, "단위세대-FUR": None, "0": None,
        }
        for layer, expected in cases.items():
            self.assertEqual(fv.layer_category(layer), expected, layer)

    def test_floor_names_come_from_sheet_titles(self):
        cases = [
            ("101동 지하 2층 평면도", ("101동", "지하2층", "basement")),
            ("102동 지상 3층~지상 7층 평면도", ("102동", "3~7층", "ground")),
            ("101동 지붕, 옥탑층, 옥탑지붕 평면도", ("101동", "지붕·옥탑", "roof")),
            ("지하1층 지하주차장 구조평면도", ("지하주차장", "지하1층", "basement")),
            ("66A형 단위세대 평면도 (확장형)", ("단위세대", "66A형 확장형", "unit")),
            ("74P1형 단위세대 구조평면도", ("단위세대", "74P1형", "unit")),
            ("101동 동기초 구조평면도", ("101동", "기초", "basement")),
        ]
        for title, (building, floor, group) in cases:
            got = fv.floor_of(title)
            self.assertEqual((got["building"], got["floor"], got["group"]), (building, floor, group), title)
        self.assertEqual(fv.floor_of("지하1층 지하주차장 구조평면도")["discipline"], "struct")
        self.assertEqual(fv.floor_of("101동 지상 1층 평면도")["discipline"], "arch")

    def test_only_plan_titles_are_drawn(self):
        self.assertTrue(fv.is_plan_title("101동 지상 1층 평면도"))
        self.assertTrue(fv.is_plan_title("지하2층 지하주차장 구조평면도"))
        for title in ("아파트 보 일람표", "단위세대 단열,방수, 결로방지평면도", "코아 확대평면도",
                      "건물 배치도(인동거리,지반층 평면도)", "주동 단면도"):
            self.assertFalse(fv.is_plan_title(title), title)

    def test_files_are_chosen_by_name_before_they_are_read(self):
        self.assertTrue(fv.is_plan_file("A-401~419 주동 평면도.dwg"))
        self.assertTrue(fv.is_plan_file("S-111~130 동 구조평면도.dwg"))
        self.assertFalse(fv.is_plan_file("A-331~342 단위세대 단열,방수, 결로방지평면도.dwg"))
        self.assertFalse(fv.is_plan_file("S-301 아파트 기둥 일람표.dwg"))
        self.assertTrue(fv.is_reference_file("XR-주동 평면도.dwg"))
        self.assertTrue(fv.is_reference_file("52타입 수정.dxf"))
        self.assertFalse(fv.is_reference_file("S-301 아파트 기둥 일람표.dwg"))

    def test_referenced_xrefs_are_read_from_the_dxf_text(self):
        text = "  0\nBLOCK\n  2\nXR-주동 평면도\n  1\n..\\Xref\\XR-주동 평면도.dwg\n  0\nENDBLK\n"
        self.assertEqual(fv.referenced_files(text), {"xr-주동 평면도"})


def _doc_with_xref():
    xref = ezdxf.new()
    xref.modelspace().add_line((0, 0), (1000, 0), dxfattribs={"layer": "단위세대-Conc"})
    xref.modelspace().add_line((0, 500), (1000, 500), dxfattribs={"layer": "단위세대-Brick"})
    xref.modelspace().add_line((0, 900), (1000, 900), dxfattribs={"layer": "단위세대-FUR"})
    host = ezdxf.new()
    host.add_xref_def("..\\Xref\\XR-PLAN.dwg", "XR-PLAN")
    host.modelspace().add_blockref("XR-PLAN", (5000, 0))
    block = host.blocks.new("WIN1")
    block.add_line((0, 0), (800, 0), dxfattribs={"layer": "0"})
    host.modelspace().add_blockref("WIN1", (5000, 200), dxfattribs={"layer": "단위세대-WIN"})
    return host, xref


class DrawingWalkTests(SimpleTestCase):
    def test_xrefs_are_drawn_in_place_and_block_layer_zero_takes_the_insert_layer(self):
        host, xref = _doc_with_xref()
        out = []
        fv._walk(host, host.modelspace(), ezdxf.math.Matrix44(), None, {"xr-plan": xref}, out)
        cats = sorted(item[0] for item in out)
        self.assertEqual(cats, ["frame", "masonry", "opening"])  # furniture is not drawn
        frame = next(item for item in out if item[0] == "frame")
        self.assertEqual((round(frame[1]), round(frame[3])), (5000, 6000))  # moved with the xref insert

    def test_a_clipped_xref_copy_draws_only_its_window(self):
        from ezdxf import xclip
        host, xref = _doc_with_xref()
        copy = host.modelspace().add_blockref("XR-PLAN", (20000, 0))
        xclip.XClip(copy).set_wcs_clipping_path([(20000, 400), (21000, 600)])  # only the brick line
        out = []
        fv._walk(host, host.modelspace(), ezdxf.math.Matrix44(), None, {"xr-plan": xref}, out)
        far = sorted(item[0] for item in out if item[1] >= 20000)
        self.assertEqual(far, ["masonry"])

    def test_a_sheet_keeps_only_what_crosses_its_frame(self):
        host, xref = _doc_with_xref()
        out = []
        fv._walk(host, host.modelspace(), ezdxf.math.Matrix44(), None, {"xr-plan": xref}, out)
        svg, counts = fv._svg(out, [4000, -100, 8000, 2900])
        self.assertEqual(counts, {"frame": 1, "masonry": 1, "opening": 1})
        self.assertIn('class="fv-frame"', svg)
        self.assertIn('viewBox="0 0 400 300"', svg)
        _empty, none = fv._svg(out, [0, 0, 1000, 1000])
        self.assertEqual(none, {})

    def test_views_are_ordered_by_building_then_floor(self):
        host, xref = _doc_with_xref()
        rows = [
            {"frame_bbox": [4000, -100, 8000, 2900], "drawing_title": title, "drawing_number": number}
            for number, title in (("A-305", "66A형 단위세대 평면도"), ("A-403", "101동 지상 1층 평면도"),
                                  ("A-401", "101동 지하 2층 평면도"), ("A-701", "지하2층 지하주차장 평면도"),
                                  ("S-113", "101동 지상 1층 구조평면도"))
        ]
        with patch("core.quantity_sheet_identity.resolve_cad_sheets", return_value={"plan.dwg": rows}):
            result = fv.build_views({"plan.dwg": host, "XR-PLAN.dwg": xref}, {"plan.dwg": {}})
        order = [(v["building"], v["floor"], v["variant"]) for v in result["views"]]
        self.assertEqual(order, [("101동", "지하2층", "건축평면"), ("101동", "1층", "건축평면"),
                                 ("101동", "1층", "구조평면"), ("지하주차장", "지하2층", "건축평면"),
                                 ("단위세대", "66A형", "건축평면")])
        self.assertEqual(result["warnings"], [])


class BuildingModelTests(SimpleTestCase):
    def square(self, x0, y0, x1, y1):
        return [[x0, y0, x1, y0], [x1, y0, x1, y1], [x1, y1, x0, y1], [x0, y1, x0, y0]]

    def test_the_floor_is_filled_inside_walls_even_with_a_door_gap(self):
        walls = self.square(0, 0, 20, 10)
        walls[0] = [0, 0, 9.5, 0]  # a 0.5 m gap closes by itself
        walls.append([10, 0, 20, 0])
        rects, outside = fv._footprint(walls)
        area = sum((r[2] - r[0]) * (r[3] - r[1]) for r in rects)
        self.assertAlmostEqual(area, 200, delta=12)
        self.assertTrue(outside(-3, 5))
        self.assertFalse(outside(10, 5))

    def test_a_wide_gap_needs_the_slab_edge_line(self):
        walls = self.square(0, 0, 20, 10)
        walls[0] = [0, 0, 8, 0]
        walls.append([9.5, 0, 20, 0])  # a 1.5 m window gap
        open_rects, _ = fv._footprint(walls)
        closed_rects, _ = fv._footprint(walls + [[8, 0, 9.5, 0]])  # the slab edge drawn across it
        area = lambda rects: sum((r[2] - r[0]) * (r[3] - r[1]) for r in rects)
        self.assertLess(area(open_rects), 50)
        self.assertAlmostEqual(area(closed_rects), 200, delta=12)

    def test_outer_faces_are_marked_for_gang_forms(self):
        outer = self.square(0, 0, 20, 10)
        inner = self.square(0.2, 0.2, 19.8, 9.8)
        members = [("wall", min(w[0], w[2]) * 1000, min(w[1], w[3]) * 1000, max(w[0], w[2]) * 1000,
                    max(w[1], w[3]) * 1000, [(w[0] * 1000, w[1] * 1000), (w[2] * 1000, w[3] * 1000)])
                   for w in outer + inner]
        model = fv._plan_model(members, [0, 0, 84100, 59400])
        flags = [w[4] for w in model["walls"]]
        self.assertEqual(flags[:4], [1, 1, 1, 1])
        self.assertEqual(flags[4:], [0, 0, 0, 0])
        self.assertFalse(model["slab_approximate"])
        self.assertAlmostEqual(model["slab_area"], 200, delta=15)

    def test_storeys_stack_on_drawn_elevations_and_ranges_repeat_a_plan(self):
        plans = [
            {"floor": fv.floor_of("101동 지하 1층 구조평면도"), "sheet": "S-112", "model": {"walls": []}},
            {"floor": fv.floor_of("101동 지상 1층 구조평면도"), "sheet": "S-113", "model": {"walls": []}},
            {"floor": fv.floor_of("101동 지상 2층~지상 4층 구조평면도"), "sheet": "S-115", "model": {"walls": []}},
            {"floor": fv.floor_of("101동 지붕 구조평면도"), "sheet": "S-116", "model": {"walls": []}},
        ]
        table = {"sections": {"101동": {"elevations": {"B1": 10.9, "GL": 16.2, "2": 19.45, "3": 22.3}}}}
        model = fv.build_model(plans, table)
        levels = model["buildings"][0]["levels"]
        self.assertEqual([l["key"] for l in levels], ["B1", "1", "2", "3", "4", "R"])
        self.assertEqual([l["elev"] for l in levels[:4]], [10.9, 16.2, 19.45, 22.3])
        self.assertEqual([l["plan"] for l in levels], [0, 1, 2, 2, 2, 3])
        self.assertAlmostEqual(levels[0]["height"], 5.3)
        self.assertTrue(model["heights_from_drawings"])

    def test_level_files_are_sections_and_elevations_of_the_buildings(self):
        self.assertTrue(fv.is_level_file("A-410,424 주동 단면도.dwg"))
        self.assertTrue(fv.is_level_file("A-407~423 동입면도.dwg"))
        self.assertFalse(fv.is_level_file("A-505~531 코아 단면도.dwg"))
        self.assertFalse(fv.is_level_file("A-401~419 주동 평면도.dwg"))
        self.assertEqual(fv.model_category("0_STR_CONC"), "wall")
        self.assertEqual(fv.model_category("0_STR_CORE"), "wall")
        self.assertIsNone(fv.model_category("0_STR_CONC_BELOW"))
        self.assertEqual(fv.model_category("0_STR_GIRDER-APT"), "beam")
        self.assertEqual(fv.model_category("0_STR_OUTLINE"), "outline")


class _NoThread:
    started = []

    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        self.args = args

    def start(self):
        _NoThread.started.append(self.args)


class FloorViewJobTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        override = override_settings(QUANTITY_STATE_DB=str(Path(tmp.name) / "state.sqlite3"))
        override.enable()
        self.addCleanup(override.disable)
        self.staff = get_user_model().objects.create_user("staff", password="staff-pass-1", is_staff=True)
        self.client.force_login(self.staff)
        _NoThread.started = []

    def upload(self, name, data=b"0"):
        return SimpleUploadedFile(name, data, content_type="application/octet-stream")

    def test_the_check_starts_the_floor_job_with_plans_xrefs_and_structural_sheets(self):
        # structural schedules and the window and finish schedules ride along: the CAD-only takeoff reads
        # them without AI; other architectural sheets stay out
        files = [self.upload("A-401~419 주동 평면도.dwg", b"plan"), self.upload("XR-주동 평면도.dwg", b"xref"),
                 self.upload("S-301 아파트 기둥 일람표.dwg", b"schedule"), self.upload("A-501 창호도.dwg", b"window"),
                 self.upload("A-701 실내재료마감표.dwg", b"finish"), self.upload("A-801 계단 상세도.dwg", b"stair")]
        with patch.object(views, "_build_cad_precheck", return_value={"scan": {"cad_count": 3}}), \
                patch.object(views.threading, "Thread", _NoThread):
            response = self.client.post("/api/quantity/check-zip/", {"cad_files": files, "floor_views_job_id": "fv-1"})
        body = response.json()
        self.assertEqual(body["floor_views"], {"started": True, "job_id": "fv-1", "plans": 1})
        job_id, inputs = _NoThread.started[-1]
        self.assertEqual(job_id, "fv-1")
        self.assertEqual(sorted(name for name, _data in inputs),
                         ["A-401~419 주동 평면도.dwg", "A-501 창호도.dwg", "A-701 실내재료마감표.dwg", "S-301 아파트 기둥 일람표.dwg",
                          "XR-주동 평면도.dwg"])
        self.assertEqual(views._quantity_state().get("job", "fv-1")["owner"], str(self.staff.pk))
        self.assertEqual(self.client.post("/api/quantity/progress/?job_id=fv-1").json()["found"], True)

    def test_without_a_plan_no_job_starts(self):
        with patch.object(views, "_build_cad_precheck", return_value={}), \
                patch.object(views.threading, "Thread", _NoThread):
            body = self.client.post("/api/quantity/check-zip/", {
                "cad_files": [self.upload("S-301 아파트 기둥 일람표.dwg")], "floor_views_job_id": "fv-2"}).json()
        self.assertFalse(body["floor_views"]["started"])
        self.assertEqual(_NoThread.started, [])

    def test_the_job_converts_plans_and_their_xrefs_then_renders_apart(self):
        plan_text = "  0\nSECTION\n  1\n..\\Xref\\XR-주동 평면도.dwg\n"
        converted = []

        def fake_convert(path, **_kw):
            converted.append(os.path.basename(path))
            return (plan_text if len(converted) == 1 else "  0\nEOF\n"), {}

        def fake_run(command, **kwargs):
            manifest = json.loads(Path(command[-2]).read_text(encoding="utf-8"))
            self.seen = manifest
            Path(command[-1]).write_text(json.dumps({"views": [{"floor": "1층"}], "warnings": []}), encoding="utf-8")
            return type("Run", (), {"returncode": 0, "stderr": b""})()

        inputs = [("A-401~419 주동 평면도.dwg", b"plan"), ("XR-주동 평면도.dwg", b"xref"),
                  ("XR-지하주차장 평면도.dwg", b"unused"), ("XR-FORM-A(A3).dwg", b"form"),
                  ("A-410,424 주동 단면도.dwg", b"section")]
        with patch.object(views, "_cbl_free_dwg_to_dxf_text_v1", side_effect=fake_convert), \
                patch.object(views.subprocess, "run", side_effect=fake_run):
            views._run_floor_views_job("fv-3", inputs)
        names = sorted(item["name"] for item in self.seen["files"])
        self.assertEqual(names, ["A-401~419 주동 평면도.dwg", "A-410,424 주동 단면도.dwg", "XR-FORM-A(A3).dwg",
                                 "XR-주동 평면도.dwg"])
        self.assertEqual(self.seen["plans"], ["A-401~419 주동 평면도.dwg"])
        self.assertEqual(self.seen["levels"], ["A-410,424 주동 단면도.dwg"])
        result = views._result_get("fv-3")
        self.assertTrue(result["ok"])
        self.assertEqual(result["results"]["floor_views"]["views"], [{"floor": "1층"}])

    def test_a_failed_render_is_reported(self):
        with patch.object(views, "_cbl_free_dwg_to_dxf_text_v1", return_value=("  0\nEOF\n", {})), \
                patch.object(views.subprocess, "run", return_value=type("Run", (), {"returncode": 1, "stderr": b"boom"})()):
            views._run_floor_views_job("fv-4", [("A-401~419 주동 평면도.dwg", b"plan")])
        result = views._result_get("fv-4")
        self.assertFalse(result["ok"])
        self.assertIn("평면도", result["error"])

    def test_a_set_named_by_its_building_is_opened_and_asked_for_its_plans(self):
        name = "S-811 301동 근생 구조도.dwg"
        sheet = lambda title: f"  0\nTEXT\n  1\n{title}\n  0\nEOF\n"
        with patch.object(views, "_render_floor_views") as render, patch.object(views, "_keep_floor_inputs"), \
                patch.object(views, "_cad_member_links", return_value=None):
            with patch.object(views, "_cbl_free_dwg_to_dxf_text_v1", return_value=(sheet("301동 1층 구조평면도"), {})):
                views._run_floor_views_job("fv-5", [(name, b"set")])
            self.assertEqual(render.call_args.args[2]["plans"], [name])
            render.reset_mock()
            with patch.object(views, "_cbl_free_dwg_to_dxf_text_v1", return_value=(sheet("301동 보 일람표"), {})):
                views._run_floor_views_job("fv-6", [(name, b"set")])
            render.assert_not_called()
        self.assertIn("평면도를 찾지 못했어요", views._result_get("fv-6")["error"])


class DrawnColumnTests(SimpleTestCase):
    @staticmethod
    def rect(x, y, w, h):
        return [[(x, y), (x + w, y)], [(x + w, y), (x + w, y + h)], [(x + w, y + h), (x, y + h)], [(x, y + h), (x, y)]]

    def test_four_wall_lines_closing_a_column_shape_are_a_column(self):
        walls = [[(0, 2), (20, 2)], [(0, 2.2), (20, 2.2)]]  # a 200 wall away from it
        found = fv._line_columns(self.rect(5, 5, 0.5, 0.8) + walls)
        self.assertIsNotNone(found)
        left, polys = found
        self.assertEqual(len(polys), 1)
        self.assertEqual(sorted(left), sorted(walls))

    def test_a_duct_between_walls_and_a_long_wall_piece_stay_walls(self):
        duct = self.rect(5, 5, 0.6, 0.6)
        around = [[(4.8, 4.8), (4.8, 5.8)], [(5.8, 4.8), (5.8, 5.8)]]  # wall faces 0.2 outside two sides
        self.assertIsNone(fv._line_columns(duct + around))
        self.assertIsNone(fv._line_columns(self.rect(0, 0, 4.0, 0.2)))  # a wall piece, not a column

    def test_member_marks_are_read_at_the_middle_of_the_word(self):
        texts = [("1TG3", 10000, 5000, 300, 0, "start", 0), ("3,600", 12000, 5000, 300, 0, "start", 0),
                 ("(B1TC2)", 2000, 2000, 300, 90, "start", 0)]
        marks = fv._member_marks(texts, (0, 0, 84100, 59400))
        self.assertEqual([m[2] for m in marks], ["1TG3", "B1TC2"])
        self.assertAlmostEqual(marks[0][0], (10000 + 0.5 * 4 * 300 * 0.8) / 1000, places=2)


class LayoutRegionTests(SimpleTestCase):
    """Tower outlines placed on the deck by the 3D layout stand in for the outlines the deck plans
    do not draw, but only for towers the deck slab actually runs under."""

    @staticmethod
    def tower(name, x0):
        square = [[x0, 0, x0 + 10, 0], [x0 + 10, 0, x0 + 10, 10], [x0 + 10, 10, x0, 10], [x0, 10, x0, 0]]
        return {"name": name, "site": {"placed": True}, "levels": [{"key": "B1", "plan": 0}, {"key": "1", "plan": 1}],
                "plans": [{"walls": []}, {"walls": square}]}

    def test_only_towers_over_the_deck_are_cut_out_of_it(self):
        deck = {"name": "주차장", "levels": [{"key": "B1", "plan": 0}],
                "plans": [{"id": 7, "measure": {"vertical_area": 100.0}}]}
        buildings = [deck, self.tower("101동", 0), self.tower("102동", 40)]
        # the deck slab covers 0..30 x 0..10: all of 101동, none of 102동 (its basement is drawn apart)
        raw = {7: {"wall": [[[0, 0], [30, 0]], [[0, 10], [30, 10]]], "col": [], "slab": [[0, 0, 30, 10]]}}
        self.assertEqual(fv.site_regions(buildings, {"host": "주차장"}, raw), ["101동"])
        regions = deck["plans"][0]["measure"]["regions"]
        self.assertEqual([(r["name"], r["source"], r["slab_area"]) for r in regions], [("101동", "layout", 100.0)])

    def test_no_region_when_no_tower_stands_on_the_deck(self):
        deck = {"name": "주차장", "levels": [{"key": "B1", "plan": 0}],
                "plans": [{"id": 7, "measure": {"vertical_area": 100.0}}]}
        raw = {7: {"wall": [], "col": [], "slab": [[100, 100, 130, 110]]}}
        self.assertEqual(fv.site_regions([deck, self.tower("101동", 0)], {"host": "주차장"}, raw), [])
        self.assertNotIn("regions", deck["plans"][0]["measure"])

    def test_a_tower_whose_basement_walls_the_deck_plans_draw_is_cut_out_without_slab_under_it(self):
        deck = {"name": "주차장", "levels": [{"key": "B1", "plan": 0}],
                "plans": [{"id": 7, "measure": {"vertical_area": 100.0}}]}
        tower = self.tower("102동", 40)
        tower["site"]["levels"] = ["B1"]  # the layout found its B1 walls on the deck's B1 plan
        wall = [[[41, 1], [49, 1]], [[49, 1], [49, 1.2]], [[49, 1.2], [41, 1.2]], [[41, 1.2], [41, 1]]]  # a wall 200 thick
        raw = {7: {"wall": wall, "col": [], "slab": [[0, 0, 30, 10]]}}
        self.assertEqual(fv.site_regions([deck, tower], {"host": "주차장"}, raw), ["102동"])
        region = deck["plans"][0]["measure"]["regions"][0]
        self.assertEqual((region["name"], region["slab_area"]), ("102동", 0.0))

    def test_a_tower_found_on_the_deck_with_nothing_of_it_drawn_there_stays_apart(self):
        deck = {"name": "주차장", "levels": [{"key": "B1", "plan": 0}],
                "plans": [{"id": 7, "measure": {"vertical_area": 100.0}}]}
        tower = self.tower("102동", 40)
        tower["site"]["levels"] = ["B1"]
        raw = {7: {"wall": [[[0, 0], [30, 0]]], "col": [], "slab": [[0, 0, 30, 10]]}}
        self.assertEqual(fv.site_regions([deck, tower], {"host": "주차장"}, raw), [])


class DeckRoofTests(SimpleTestCase):
    """The deck's roof sheet draws the towers' first storeys as well: they are the towers', once."""

    @staticmethod
    def wall(x0, y0, x1, y1, t=0.2):
        if y0 == y1:
            ring = [(x0, y0), (x1, y0), (x1, y0 + t), (x0, y0 + t), (x0, y0)]
        else:
            ring = [(x0, y0), (x0 + t, y0), (x0 + t, y1), (x0, y1), (x0, y0)]
        return [[a, b] for a, b in zip(ring, ring[1:])]

    def deck(self, extra=(), **measure):
        """A deck roof sheet drawn 100 m off the site: a parapet wall of its own at x 60, a tower wall,
        a column of the tower and one of its own, a stair in the tower and one outside it."""
        from core import quantity_floor_takeoff as takeoff
        walls = self.wall(160, 0, 160, 10) + self.wall(100, 5, 110, 5) + list(extra)
        col = lambda x, y: [(x, y), (x + 0.5, y), (x + 0.5, y + 0.5), (x, y + 0.5)]
        treads = lambda x, y: [[(x, y + i * 0.28), (x + 2.5, y + i * 0.28)] for i in range(9)]
        raw = {"wall": walls, "col": [col(103, 1), col(150, 5)], "slab": [[90, -10, 170, 40]], "holes": [], "open": [],
               "stair": treads(105, 6) + treads(152, 20), "above": [], "outside": None}
        plan = {"id": 9, "moved": {"turn": 0, "dx": -100.0, "dy": 0.0}, "walls": [], "slab_area": 4000.0, "slab_approximate": False,
                "measure": dict(takeoff.measure_plan(walls, raw["col"], [], raw["stair"]), outline=12.5, **measure)}
        return {"name": "지하주차장", "levels": [{"key": "R", "plan": 0, "elev": 0.0, "height": 3.0, "label": "지붕"}], "plans": [plan]}, {9: raw}

    def tower(self, stairs=(5.0,)):
        lines = [[a[0] - 100, a[1], b[0] - 100, b[1]] for a, b in self.wall(100, 5, 110, 5) + self.wall(100, 0, 100, 10)
                 + self.wall(110, 0, 110, 10)]
        return {"name": "101동", "site": {"placed": True},
                "levels": [{"key": "1", "plan": 0, "elev": 0.0, "height": 3.0, "label": "1층"}],
                "plans": [{"walls": lines, "cols": [[[3, 1], [3.5, 1], [3.5, 1.5], [3, 1.5]]], "measure": {"stairs": list(stairs)}}]}

    def test_the_towers_first_storey_leaves_the_deck_roof(self):
        from core import quantity_floor_takeoff as takeoff
        deck, raw = self.deck()
        plan = deck["plans"][0]
        before, net = plan["measure"], takeoff._net_slab(plan)
        self.assertAlmostEqual(before["area"], 4.0, delta=0.1)  # the tower's wall and the deck's own
        self.assertEqual((before["cols"], len(before["stairs"])), (2, 2))
        self.assertEqual(fv.clear_deck_roof([deck, self.tower()], {"host": "지하주차장"}, raw), ["101동"])
        after = plan["measure"]
        self.assertAlmostEqual(after["area"], 2.0, delta=0.05)
        self.assertEqual((after["cols"], len(after["stairs"]), after["outline"]), (1, 1, 12.5))
        self.assertAlmostEqual(after["towers_out"]["wall"], 2.0, delta=0.1)
        self.assertAlmostEqual(after["towers_out"]["column"], 0.25, delta=0.01)
        self.assertAlmostEqual(takeoff._net_slab(plan), net, delta=0.2)  # the slab stays open over the tower's stairs
        note = next(n for r in takeoff.build_takeoff({"buildings": [deck]})["buildings"][0]["rows"] for n in r["notes"] if "각 동 1층" in n)
        self.assertIn("101동", note)

    def test_the_stairs_stay_when_the_tower_draws_none(self):
        deck, raw = self.deck()
        fv.clear_deck_roof([deck, self.tower(stairs=())], {"host": "지하주차장"}, raw)
        self.assertEqual(len(deck["plans"][0]["measure"]["stairs"]), 2)

    def test_a_deck_roof_without_the_towers_and_one_with_their_outlines_stay_as_they_are(self):
        deck, raw = self.deck()
        tower = self.tower()
        tower["site"] = {"placed": False}
        before = copy.deepcopy(deck)
        self.assertEqual(fv.clear_deck_roof([deck, tower], {"host": "지하주차장"}, raw), [])
        self.assertEqual(deck, before)
        deck, raw = self.deck(regions=[{"area": 2.0}])
        before = copy.deepcopy(deck)
        self.assertEqual(fv.clear_deck_roof([deck, self.tower()], {"host": "지하주차장"}, raw), [])
        self.assertEqual(deck, before)


class ScheduleReadingOrderTests(SimpleTestCase):
    """A small server reads only so many structural DWGs in the schedule step's time: the files that
    hold member sizes go first, whatever the office calls them (live check 2026-12-28: 2 of 24 were
    read, a drawing list and a design report, before the time ran out)."""

    def test_open_plans_then_schedules_then_details_and_reports_last(self):
        from core import quantity_views as views
        names = ["S00-001 도면목록표.dwg", "S01-001~016 철근콘크리트구조 일반사항.dwg", "S01-021~025 구조계획서.dwg",
                 "S02-001~007 101동 구조평면도.dwg", "S02-101~104 101동 슬라브 배근도.dwg", "S02-201~203 동 기둥 일람표.dwg",
                 "S02-301~323 동 보 일람표.dwg", "S03-001 PHC파일 배치도.dwg", "S03-601 벽체 상세도.dwg",
                 "S03-002 기초평면도.dwg", "S-900 STRUCTURAL CALCULATION 구조계산서.dwg"]
        ordered = [f["name"] for f in views._links_order([{"name": n} for n in names], {"S02-001~007 101동 구조평면도.dwg": {}})]
        self.assertEqual(ordered[0], "S02-001~007 101동 구조평면도.dwg")  # converted for the pictures: no cost
        self.assertEqual(ordered[1:3], ["S02-201~203 동 기둥 일람표.dwg", "S02-301~323 동 보 일람표.dwg"])
        self.assertEqual(ordered[3:5], ["S02-101~104 101동 슬라브 배근도.dwg", "S03-601 벽체 상세도.dwg"])
        self.assertEqual(ordered[5], "S03-002 기초평면도.dwg")
        self.assertEqual(set(ordered[-3:]), {"S00-001 도면목록표.dwg", "S01-021~025 구조계획서.dwg",
                                             "S-900 STRUCTURAL CALCULATION 구조계산서.dwg"})

    def test_one_drawing_cannot_take_the_whole_time(self):
        from core import quantity_views as views
        self.assertLess(views.CAD_LINKS_FILE_SECONDS, views.CAD_LINKS_TIME_BUDGET_SECONDS)
