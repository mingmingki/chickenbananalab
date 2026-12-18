"""Frames drawing several plans under their own captions (two towers, a roof and its penthouse
roof) are split into one plan each before the pictures, the 3D and the takeoff."""
import json
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from core import quantity_floor_views as fv
from core.test_quantity_sheet_identity import form_doc, xref_host

SCALE = 100.0


def wall_box(msp, x0, y0, x1, y1, t=200, layer="0_STR_CONC"):
    for inset in (0, t):
        a, b, c, d = x0 + inset, y0 + inset, x1 - inset, y1 - inset
        msp.add_lwpolyline([(a, b), (c, b), (c, d), (a, d)], close=True, dxfattribs={"layer": layer})


def drawing(title, captions, boxes, number="S-115"):
    doc = xref_host([(number, title)], scale=SCALE)
    msp = doc.modelspace()
    for box in boxes:
        wall_box(msp, *box)
    for text, x, y in captions:
        msp.add_text(text, dxfattribs={"insert": (x, y), "height": 450, "layer": "0_STR_TEXT"})
    return doc


def run(doc, name="S-115 동 구조평면도.dxf"):
    tmp = tempfile.TemporaryDirectory()
    folder = Path(tmp.name)
    files = []
    for file, item in ((name, doc), ("XR-FORM-A(A3).dxf", form_doc())):
        path = folder / file
        item.saveas(path)
        files.append({"name": file, "dxf": str(path), "raw": str(path)})
    manifest, out = folder / "manifest.json", folder / "out.json"
    manifest.write_text(json.dumps({"files": files, "plans": [name]}), encoding="utf-8")
    fv.main(str(manifest), str(out))
    result = json.loads(out.read_text(encoding="utf-8"))
    tmp.cleanup()
    return result


TWO_TOWERS = [(5000, 15000, 25000, 30000), (45000, 15000, 65000, 30000)]


class FrameSplitTests(SimpleTestCase):
    def test_two_towers_in_one_frame_become_two_buildings(self):
        doc = drawing("101동 3~25층 구조평면도", [("101동 3~25층 구조평면도", 8000, 12000), ("102동 3~25층 구조평면도", 48000, 12000)],
                      TWO_TOWERS)
        result = run(doc)
        buildings = {b["name"]: b for b in result["model"]["buildings"]}
        self.assertEqual(set(buildings), {"101동", "102동"})
        for name in ("101동", "102동"):
            levels = buildings[name]["levels"]
            self.assertEqual([l["key"] for l in levels][:2], ["3", "4"])
            plan = buildings[name]["plans"][0]
            self.assertAlmostEqual(plan["slab_area"], 20 * 15, delta=20)  # one tower each, not both
        views = [v for v in result["views"] if v["discipline"] == "struct"]
        self.assertEqual(sorted(v["building"] for v in views), ["101동", "102동"])
        self.assertEqual(len({v["plan_id"] for v in views}), 2)

    def test_a_roof_and_its_penthouse_roof_in_one_frame_stack(self):
        doc = drawing("101동 지붕, 옥탑지붕 구조평면도",
                      [("지붕층 구조평면도", 8000, 12000), ("옥탑지붕 구조평면도", 48000, 12000)],
                      [(5000, 15000, 25000, 30000), (45000, 15000, 52000, 21000)])
        levels = run(doc)["model"]["buildings"][0]["levels"]
        self.assertEqual([l["key"] for l in levels], ["R", "PHR"])

    def test_one_caption_or_none_leaves_the_frame_whole(self):
        doc = drawing("101동 3~25층 구조평면도", [("101동 3~25층 구조평면도", 8000, 12000)], TWO_TOWERS)
        buildings = run(doc)["model"]["buildings"]
        self.assertEqual([b["name"] for b in buildings], ["101동"])
        self.assertEqual(len(buildings[0]["plans"]), 1)

    def test_notes_that_refer_to_another_plan_are_not_captions(self):
        doc = drawing("101동 3~25층 구조평면도", [("101동 3~25층 구조평면도", 8000, 12000),
                                              ("주차장 부분은 지하1층 주차장 구조평면도 참조", 48000, 12000)], TWO_TOWERS)
        self.assertEqual([b["name"] for b in run(doc)["model"]["buildings"]], ["101동"])


def box_members(*boxes):
    """Member lines (the floor views' tuples) outlining each box."""
    out = []
    for x0, y0, x1, y1 in boxes:
        for a, b, c, d in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
            out.append(("wall", a, b, c, d, None))
    return out


def caption(text, x, y, key):
    return {"text": text, "x": x, "y": y, "key": key}


class CaptionAssignmentTests(SimpleTestCase):
    """Sheets stacking plans (a basement over the ground floor, a roof over its penthouses) with
    each title under its drawing."""

    def test_the_caption_under_a_plan_wins_over_a_nearer_one_of_the_plan_below(self):
        basement = caption("101동 지하1층 구조평면도", 15000, 29500, ("101동", "지하1층"))
        ground = caption("101동 1층 구조평면도", 15000, 9000, ("101동", "1층"))
        upper, lower = [5000, 33000, 25000, 43000], [5000, 12000, 45000, 29000]  # the ground floor reaches the caption above
        picks = {tuple(box): c["key"] for box, c in fv.caption_groups([upper, lower], [basement, ground])}
        self.assertEqual(picks[tuple(upper)], ("101동", "지하1층"))
        self.assertEqual(picks[tuple(lower)], ("101동", "1층"))

    def test_two_penthouses_share_the_caption_centred_under_them(self):
        roof = caption("101동 지붕층 구조평면도", 30000, 27000, ("101동", "지붕·옥탑"))
        penthouse = caption("101동 옥탑층 구조평면도", 30000, 8500, ("101동", "옥탑층"))
        groups = [[0, 30000, 60000, 42000], [0, 12000, 18000, 24000], [40000, 12000, 58000, 24000]]
        keys = [c["key"] for _box, c in fv.caption_groups(groups, [roof, penthouse])]
        self.assertEqual(keys, [("101동", "지붕·옥탑"), ("101동", "옥탑층"), ("101동", "옥탑층")])

    def test_captions_over_their_drawings_are_read_the_other_way(self):
        basement = caption("101동 지하1층 구조평면도", 15000, 45000, ("101동", "지하1층"))
        ground = caption("101동 1층 구조평면도", 15000, 27000, ("101동", "1층"))
        upper, lower = [5000, 31000, 25000, 43000], [5000, 12000, 25000, 25000]
        keys = [c["key"] for _box, c in fv.caption_groups([upper, lower], [basement, ground])]
        self.assertEqual(keys, [("101동", "지하1층"), ("101동", "1층")])


class TwinPlanTests(SimpleTestCase):
    """A foundation sheet drawing the same plan twice (piles, then the mat's bars) counts it once."""

    ROW = {"frame_bbox": [0, 0, 84100, 59400], "drawing_number": "S-202",
           "drawing_title": "101동 지하2층 기초구조평면도(보강:하부근)"}
    CAPTIONS = [caption("101동 지하2층 기초구조평면도(파일)", 15000, 30000, ("101동", "기초")),
                caption("101동 지하2층 기초구조평면도(보강:하부근)", 15000, 12000, ("101동", "기초"))]

    def test_the_copy_under_the_sheets_own_title_is_kept(self):
        members = box_members([5000, 33000, 25000, 43000], [5000, 15000, 25000, 25000])
        out = fv.split_frame(self.ROW, self.CAPTIONS, members)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["drawing_title"], "101동 지하2층 기초구조평면도(보강:하부근)")
        self.assertEqual(out[0]["frame_bbox"], [4500, 14500, 25500, 25500])
        self.assertTrue(out[0]["frame_estimated"])

    def test_different_drawings_of_one_floor_stay_one_frame(self):
        members = box_members([5000, 33000, 25000, 43000], [5000, 15000, 45000, 25000])  # two parts of one floor
        out = fv.split_frame(self.ROW, self.CAPTIONS, members)
        self.assertEqual(out, [self.ROW])

    def test_a_basement_over_the_ground_floor_becomes_two_storeys(self):
        doc = drawing("101동 지하1층 구조평면도",
                      [("101동 지하1층 구조평면도", 8000, 29500), ("101동 1층 구조평면도", 8000, 9000)],
                      [(5000, 33000, 25000, 43000), (5000, 12000, 45000, 29000)])
        building = run(doc)["model"]["buildings"][0]
        levels = {l["key"]: building["plans"][l["plan"]] for l in building["levels"]}
        self.assertEqual(sorted(levels), ["1", "B1"])
        self.assertAlmostEqual(levels["B1"]["slab_area"], 20 * 10, delta=15)
        self.assertAlmostEqual(levels["1"]["slab_area"], 40 * 17, delta=40)


class TitleMarkTests(SimpleTestCase):
    def test_a_small_mark_beside_a_caption_joins_no_plan(self):
        row = {"frame_bbox": [0, 0, 84100, 59400], "drawing_number": "S-205", "drawing_title": "101동 3~25층 구조평면도"}
        second = dict(caption("101동 2층 구조평면도", 15000, 29500, ("101동", "2층")), h=450)
        typical = dict(caption("101동 3~25층 구조평면도", 15000, 9000, ("101동", "3~25층")), h=450)
        plans = [(5000, 33000, 25000, 43000, 4), (5000, 12000, 25000, 22000, 4)]
        members = box_members(*[p[:4] for p in plans for _ in range(p[4])])  # 16 lines a plan
        members += box_members([30000, 28800, 34000, 30800])  # a swatch level with the 2층 caption
        out = {r["drawing_title"]: r["frame_bbox"] for r in fv.split_frame(row, [second, typical], members)}
        self.assertEqual(out["101동 3~25층 구조평면도"], [4500, 11500, 25500, 22500])
        self.assertEqual(out["101동 2층 구조평면도"], [4500, 32500, 25500, 43500])


def line_members(*segments, category="wall"):
    return [(category, min(a, c), min(b, d), max(a, c), max(b, d), [(a, b), (c, d)]) for a, b, c, d in segments]


class TableLineTests(SimpleTestCase):
    BOX = [0, 0, 84100, 59400]

    def test_a_table_on_a_wall_layer_is_left_out(self):
        rows = [(70000, 10000 + 666 * i, 73900, 10000 + 666 * i) for i in range(10)]
        rail = (70000, 10000, 70000, 10000 + 666 * 9)
        found = fv._table_segments(line_members(*rows, rail), self.BOX)
        self.assertEqual(len(found), 11)
        left = fv.LeftOut.find(line_members(*rows, rail), self.BOX)
        self.assertEqual(left.why(70.0, 10.0, 73.9, 10.0), "table")

    def test_wall_faces_are_never_a_table(self):
        faces = []
        for i in range(6):  # six walls 200 thick, 3 m apart: faces pair, rooms between
            y = 10000 + 3200 * i
            faces += [(5000, y, 15000, y), (5000, y + 200, 15000, y + 200)]
        self.assertEqual(fv._table_segments(line_members(*faces), self.BOX), [])

    def test_a_tables_rows_leave_the_plan_measure(self):
        walls = [(5000, 5000, 25000, 5000), (5000, 5200, 25000, 5200), (5000, 5000, 5000, 5200), (25000, 5000, 25000, 5200)]
        rows = [(26000, 5300 + 666 * i, 29900, 5300 + 666 * i) for i in range(10)]
        members = line_members(*walls, *rows, (26000, 5300, 26000, 5300 + 666 * 9))
        box = [0, 0, 40000, 20000]
        bare = fv._plan_model(line_members(*walls), box)["measure"]["area"]
        model = fv._plan_model(members, box, fv.LeftOut.find(members, box))
        self.assertAlmostEqual(model["measure"]["area"], bare, places=2)
        self.assertEqual(model["left_out"], {"table": 11})
