"""The takeoff's members opened in the CAD as solids: the data the CAD asks for and, from it, the list
of walls, columns, beams and slabs that quantity_mass3d.js makes."""
import json
import os
import shutil
import subprocess

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from core import quantity_floor_takeoff as ft
from core import quantity_review as review
from core import quantity_views as views
from core.test_quantity_cad_path import state_db
from core.test_quantity_floor_rebar import model
from core.test_quantity_review import stacked

SCRIPT = os.path.join(settings.BASE_DIR, "core", "static", "core", "js", "quantity_mass3d.js")


def box(x0, y0, x1, y1):
    return [[x0, y0, x1, y0, 1], [x1, y0, x1, y1, 1], [x1, y1, x0, y1, 1], [x0, y1, x0, y0, 1]]


def rows(x0, y0, x1, y1, cell=0.15):
    """A slab as the reading keeps it: strips of one cell."""
    count = round((y1 - y0) / cell)
    return [[x0, round(y0 + i * cell, 3), x1, round(y0 + (i + 1) * cell, 3)] for i in range(count)]


def small():
    """1층 with four walls round 6 × 4.5 m, a column and a door, a beam and a slab over it; the roof on top."""
    walls = box(0, 0, 6, 4.5) + box(0.2, 0.2, 5.8, 4.3)
    ground = {"id": "p0", "walls": walls, "cols": [[[2.8, 2.0], [3.2, 2.0], [3.2, 2.4], [2.8, 2.4]]], "beams": [],
              "slab": rows(0, 0, 6, 4.5), "slab_area": 27.0, "marks": []}
    upper = {"id": "p1", "walls": walls, "cols": [], "beams": [[0.2, 2.05, 5.8, 2.05], [0.2, 2.35, 5.8, 2.35]],
             "slab": rows(0, 0, 6, 4.5), "slab_area": 27.0, "marks": [[1.5, 2.6, "G1"]]}
    levels = [{"key": "1", "label": "1층", "elev": 10.0, "height": 3.0, "plan": 0, "sheet": "S-1"},
              {"key": "2", "label": "2층", "elev": 13.0, "height": 3.0, "plan": 1, "sheet": "S-2"}]
    return {"buildings": [{"name": "본동", "levels": levels, "plans": [ground, upper]}]}


def deck(spin):
    """A parking deck of 30 × 30 m whose lowest plan carries a tower's mat as well."""
    empty = {"id": "t0", "walls": [], "cols": [], "beams": [], "slab": [], "slab_area": 0, "hull_area": 90}
    ground = {"id": "t1", "walls": [], "cols": [], "beams": [], "slab": rows(10, 9, 20, 18), "slab_area": 90}
    park = {"id": "d0", "walls": [], "cols": [], "beams": [], "slab": rows(0, 0, 30, 30), "slab_area": 900}
    return {"buildings": [
        {"name": "101동", "kind": "tower", "site": {"placed": True, "on": "지하주차장", "lift": 0.0, "spin": spin},
         "levels": [{"key": "B1", "label": "지하1층", "elev": 0.0, "height": 4.0, "plan": 0},
                    {"key": "1", "label": "1층", "elev": 4.0, "height": 3.0, "plan": 1},
                    {"key": "2", "label": "2층", "elev": 7.0, "height": 3.0, "plan": 1}], "plans": [empty, ground]},
        {"name": "지하주차장", "kind": "parking", "site": {"placed": True, "host": True, "lift": 0.0},
         "levels": [{"key": "B1", "label": "지하1층", "elev": 0.0, "height": 4.0, "plan": 0}], "plans": [park]}]}


def members(m, options=None):
    code = ("globalThis.window=globalThis;(0,eval)(require('fs').readFileSync(process.argv[1],'utf8'));"
            "const q=JSON.parse(require('fs').readFileSync(0,'utf8'));"
            "process.stdout.write(JSON.stringify(cblQuantityMass3D.members(q[0],q[1])));")
    done = subprocess.run(["node", "-e", code, SCRIPT], input=json.dumps([m, options or {}]), capture_output=True, text=True, timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def area(member):
    def loop(p):
        return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1]))) / 2
    return loop(member["loops"][0]) - sum(loop(p) for p in member["loops"][1:])


class MemberListTests(SimpleTestCase):
    def setUp(self):
        if not shutil.which("node"):
            self.skipTest("node is not installed")

    def storey(self, options=None, index=0):
        storey = members(small(), options)[0]["storeys"][index]
        parts = {}
        for m in storey["members"]:
            parts.setdefault(m["part"], []).append(m)
        return storey, parts

    def test_the_parapet_stands_with_the_roof_as_the_takeoff_counts_it(self):
        house = small()
        levels, plans = house["buildings"][0]["levels"], house["buildings"][0]["plans"]
        levels[1].update(key="R", label="지붕층")
        plans[1].update(walls=[], beams=[], slab=[], slab_area=0)
        below, roof = members(house, {"storeys": {"본동": {"1": {"t": 0.2, "parapet": 5.0}, "R": {"parapet": 1.0}}}})[0]["storeys"]
        self.assertEqual([m for m in below["members"] if m["part"] == "parapet"], [])
        rail = [m for m in roof["members"] if m["part"] == "parapet"]
        self.assertGreaterEqual(len(rail), 4)
        self.assertEqual({(round(m["y0"], 2), round(m["y1"], 2)) for m in rail}, {(13.0, 14.0)})

    def test_a_storey_is_its_walls_and_columns_and_what_lies_over_them(self):
        storey, parts = self.storey({"storeys": {"본동": {"1": {"t": 0.2, "beams": {"marks": {"G1": [0.3, 0.7]}, "sizes": [], "default": 0.6, "t": 0.2}}}}})
        self.assertEqual(storey["label"], "1층")
        self.assertEqual(len(parts["wall"]), 4)
        self.assertTrue(all(abs(m["w"] - 0.2) < 1e-6 for m in parts["wall"]))
        self.assertTrue(all((m["y0"], round(m["y1"], 3)) == (10.0, 12.8) for m in parts["wall"] + parts["column"]))  # up to the slab
        self.assertEqual(len(parts["column"]), 1)
        beam, = parts["beam"]
        self.assertEqual((beam["mark"], round(beam["w"], 3), round(beam["h"], 3)), ("G1", 0.3, 0.7))
        self.assertEqual((round(beam["y0"], 3), round(beam["y1"], 3)), (12.3, 12.8))  # 0.7 deep with the slab
        over = [m for m in parts["slab"] if m["y1"] > 12]
        self.assertEqual([(round(m["y0"], 3), round(m["y1"], 3), round(area(m), 1)) for m in over], [(12.8, 13.0, 27.0)])

    def test_the_foundation_lies_under_the_lowest_storey_as_thick_as_the_takeoff_has_it(self):
        _storey, parts = self.storey({"storeys": {"본동": {"1": {"t": 0.2}}}, "foundations": {"본동": 0.8}})
        self.assertEqual([(round(m["y0"], 3), m["y1"], round(area(m), 1)) for m in parts["foundation"]], [(9.2, 10.0, 27.0)])

    def test_the_mat_under_a_tower_is_its_own_and_not_the_decks(self):
        for spin in (0, 9.64):
            with self.subTest(spin=spin):
                tower, park = members(deck(spin), {"foundations": {"101동": 1.0, "지하주차장": 0.3}})
                mine = [m for m in tower["storeys"][0]["members"] if m["part"] == "foundation"]
                theirs = [m for m in park["storeys"][0]["members"] if m["part"] == "foundation"]
                self.assertAlmostEqual(sum(map(area, mine)), 90, delta=3)
                self.assertAlmostEqual(sum(map(area, mine)) + sum(map(area, theirs)), 900, delta=6)
                self.assertEqual({(m["y0"], m["y1"]) for m in mine}, {(-1.0, 0.0)})
                self.assertEqual({(m["y0"], m["y1"]) for m in theirs}, {(-0.3, 0.0)})

    def test_a_basement_drawn_on_the_deck_belongs_to_the_tower_over_it(self):
        site = deck(0)
        plans, levels = site["buildings"][1]["plans"], site["buildings"][1]["levels"]
        plans[0]["walls"] = box(12, 10, 18, 16) + box(12.2, 10.2, 17.8, 15.8) + box(1, 1, 5, 5) + box(1.2, 1.2, 4.8, 4.8)
        levels.append({"key": "R", "label": "지붕", "elev": 4.0, "height": 1.0, "plan": 0})
        tower, park = members(site, {"foundations": {"101동": 1.0, "지하주차장": 0.3}})
        walls = lambda b: [m for m in b["storeys"][0]["members"] if m["part"] == "wall"]
        self.assertEqual((len(walls(tower)), len(walls(park))), (4, 4))   # each once: the tower's part and the deck beside it
        self.assertEqual({m.get("of") for m in walls(tower)}, {"지하주차장"})
        self.assertEqual({m.get("of") for m in walls(park)}, {None})

    def test_what_a_tower_has_on_its_own_plans_is_not_raised_twice(self):
        site = deck(0)
        drawn = box(12, 10, 18, 16) + box(12.2, 10.2, 17.8, 15.8)
        site["buildings"][1]["plans"][0]["walls"] = drawn + box(1, 1, 5, 5) + box(1.2, 1.2, 4.8, 4.8)
        site["buildings"][0]["plans"][0].update(walls=drawn, slab=rows(10, 9, 20, 18), slab_area=90)
        tower, park = members(site, {"foundations": {"101동": 1.0, "지하주차장": 0.3}})
        count = lambda b, part: [m for m in b["storeys"][0]["members"] if m["part"] == part]
        self.assertEqual((len(count(tower, "wall")), len(count(park, "wall"))), (4, 4))
        self.assertAlmostEqual(sum(map(area, count(tower, "foundation"))), 90, delta=1)
        self.assertAlmostEqual(sum(map(area, count(park, "foundation"))), 810, delta=5)

    def test_beams_and_columns_round_a_tower_go_by_their_marks_and_its_outline(self):
        line = lambda x0, x1, y: [[x0, y, x1, y], [x0, y + 0.5, x1, y + 0.5]]
        post = lambda x, y: [[x, y], [x + 0.6, y], [x + 0.6, y + 0.6], [x, y + 0.6]]
        site = deck(0)
        tower, park = site["buildings"]
        tower["plans"][1]["walls"] = box(10, 9, 20, 18)  # its outline
        over = {"id": "d1", "walls": [], "cols": [], "slab": rows(0, 0, 30, 30), "slab_area": 900,
                "beams": line(11, 19, 12) + line(11, 19, 15) + line(21, 28, 12) + line(1, 8, 12) + line(11, 19, 17) + line(1, 8, 20),
                "marks": [[15, 12.6, "AG1"], [15, 15.6, "G1"], [24, 12.6, "AG1"], [4, 12.6, "G1"]]}
        park["plans"].append(over)
        park["plans"][0]["cols"] = [post(20.3, 12), post(23, 12)]
        park["levels"].append({"key": "R", "label": "지붕", "elev": 4.0, "height": 1.0, "plan": 1})
        sizes = lambda mark, h: {"B1": {"t": 0.2, "beams": {"marks": {mark: [0.5, h]}, "sizes": [], "default": 0.6, "t": 0.2}}}
        said = {"storeys": {"101동": sizes("AG1", 0.9), "지하주차장": sizes("G1", 0.7)}, "foundations": {}}
        def beams(b):
            return sorted((m["mark"], round(m["loops"][0][0][0]), round(min(p[1] for p in m["loops"][0])), round(m["h"], 1))
                          for m in b["storeys"][0]["members"] if m["part"] == "beam")
        own, rest = members(site, said)
        # by the mark wherever it is drawn; without one by the outline
        self.assertEqual(beams(own), [("", 11, 17, 0.6), ("AG1", 11, 12, 0.9), ("AG1", 21, 12, 0.9)])
        self.assertEqual(beams(rest), [("", 1, 20, 0.6), ("G1", 1, 12, 0.7), ("G1", 11, 15, 0.7)])
        columns = lambda b: [round(m["loops"][0][0][0], 1) for m in b["storeys"][0]["members"] if m["part"] == "column"]
        self.assertEqual((columns(own), columns(rest)), ([20.3], [23.0]))  # 0.3 m off the outline and 3 m off
        # a tower with two wings: the deck between them lies in its outline but not under it
        tower["plans"][1].update(slab=rows(10, 9, 12.5, 18) + rows(12.5, 9, 20, 10.5), walls=[[10, 9, 20, 9], [10, 9, 10, 18], [10, 18, 12.5, 18], [20, 9, 20, 10.5]])
        park["plans"][0]["cols"] = [post(11, 12), post(13, 13), post(15, 12.5)]
        own, rest = members(site, said)
        self.assertEqual((columns(own), columns(rest)), ([11.0, 13.0], [15.0]))  # under it, 0.8 m from a wing, between the wings
        tower["plans"][1].update(slab=rows(10, 9, 20, 18), walls=box(10, 9, 20, 18))
        # the tower's own plan of the floor draws its beam as well: that one stays, once, and the deck's drawn there stays the deck's
        tower["plans"][1].update(beams=line(11, 19, 12) + line(11, 19, 15), marks=[[15, 12.6, "AG1"], [15, 15.6, "G1"]])
        own, rest = members(site, said)
        self.assertEqual([q for q in beams(own) if q[1:3] == (11, 12)], [("AG1", 11, 12, 0.9)])
        self.assertEqual([q[0] for q in beams(own)].count("G1"), 0)
        self.assertEqual(beams(rest), [("", 1, 20, 0.6), ("G1", 1, 12, 0.7), ("G1", 11, 15, 0.7)])

    def test_a_pier_whose_faces_pair_both_ways_is_one_wall(self):
        m = small()
        m["buildings"][0]["plans"][0]["walls"] = box(1, 1, 1.6, 1.6) + box(3, 3, 3.5, 4)
        walls = [q for q in members(m)[0]["storeys"][0]["members"] if q["part"] == "wall"]
        self.assertAlmostEqual(sum(map(area, walls)), 0.36 + 0.5, delta=0.02)


class SolidsDataTests(TestCase):
    URL = "/api/quantity/floor-solids/fv-1/"

    def setUp(self):
        state_db(self)
        self.staff = get_user_model().objects.create_user("staff", password="staff-pass-1", is_staff=True)
        self.client.force_login(self.staff)
        views._quantity_state().begin_job("fv-1", self.staff.pk, "api_quantity_floor_views", "x")
        views._result_set("fv-1", {"ok": True, "results": {"floor_views": {"model": model(), "views": []}}})

    def test_the_cad_gets_the_model_and_what_the_takeoff_worked_out(self):
        response = self.client.get(self.URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        data = response.json()
        name = model()["buildings"][0]["name"]
        self.assertTrue(data["ok"])
        self.assertEqual([b["name"] for b in data["model"]["buildings"]], [name])
        self.assertIn("core/js/quantity_mass3d", data["script"])
        rows_ = {r["key"]: r for r in ft.build_takeoff(model())["buildings"][0]["rows"]}
        self.assertEqual(data["foundations"][name], rows_["FT"]["height"])
        self.assertAlmostEqual(data["storeys"][name]["1"]["t"], 0.21, delta=0.02)

    def test_storey_heights_and_fixes_saved_before_are_in_it(self):
        name, key = model()["buildings"][0]["name"], model()["buildings"][0]["levels"][1]["key"]
        saved = self.client.post("/api/quantity/floor-edits/", json.dumps({"floor_job_id": "fv-1", "edits": [], "storey_heights": {name: {key: 3.4}}}),
                                 content_type="application/json")
        self.assertEqual(saved.status_code, 200)
        levels = {l["key"]: l for l in self.client.get(self.URL).json()["model"]["buildings"][0]["levels"]}
        self.assertEqual(levels[key]["height"], 3.4)

    def test_only_the_person_who_ran_the_takeoff_gets_it(self):
        self.assertEqual(self.client.get("/api/quantity/floor-solids/none/").status_code, 404)
        self.assertEqual(self.client.post(self.URL).status_code, 405)
        other = get_user_model().objects.create_user("other", password="other-pass-1", is_staff=True)
        self.client.force_login(other)
        self.assertEqual(self.client.get(self.URL).status_code, 404)
        person = get_user_model().objects.create_user("person", password="person-pass-1")
        self.client.force_login(person)
        self.assertEqual(self.client.get(self.URL).status_code, 403)
        self.client.logout()
        self.assertIn(self.client.get(self.URL).status_code, (401, 403))

    def test_a_job_without_plans_says_so(self):
        views._quantity_state().begin_job("fv-2", self.staff.pk, "api_quantity_floor_views", "y")
        views._result_set("fv-2", {"ok": True, "results": {"floor_views": {"model": {"buildings": []}, "views": []}}})
        response = self.client.get("/api/quantity/floor-solids/fv-2/")
        self.assertEqual(response.status_code, 409)
        self.assertIn("3D", response.json()["error"])

    def test_both_result_screens_lead_to_the_cad(self):
        self.assertIn("/tools/cad/?mode=free-dwg&takeoff=fv-1", self.client.get("/quantity/review/fv-1/").content.decode().replace("\\u0026", "&"))
        with open(os.path.join(settings.BASE_DIR, "core", "templates", "core", "home.html"), encoding="utf-8") as handle:
            home = handle.read()
        self.assertIn('id="qty-open-cad"', home)
        self.assertIn('"/tools/cad/?mode=free-dwg&takeoff=" + encodeURIComponent(state.floorJob.id)', home)


class SolidsNumbersTests(SimpleTestCase):
    def test_slab_thickness_comes_from_the_quantities_when_no_beam_gives_it(self):
        takeoff = {"buildings": [{"name": "가", "rows": [
            {"key": "FT", "height": 0.9}, {"key": "1", "measures": {"slab_area": 100, "opening_height": 1.5}, "concrete": {"slab": 18}},
            {"key": "2", "measures": {"slab_area": 0.5}, "concrete": {"slab": 18}, "beam_draw": {"t": 0.25, "marks": {}}},
            {"key": "R", "measures": {"slab_area": 0, "roof_parapet": {"h": 1.1}}, "concrete": {}}]}]}
        data = review.solids_data(stacked(), takeoff, "현장", [{"kind": "wall"}])
        self.assertEqual(data["foundations"], {"가": 0.9})
        first = data["storeys"]["가"]["1"]
        self.assertEqual((first["t"], first["opening"]), (0.18, 1.5))
        self.assertNotIn("parapet", first)
        self.assertEqual(data["storeys"]["가"]["2"]["t"], 0.25)
        self.assertEqual(data["storeys"]["가"]["R"]["parapet"], 1.1)
        self.assertEqual(data["title"], "현장")
        self.assertEqual(len(data["edits"]), 1)

    def test_the_concrete_by_part_goes_along_to_hold_the_solids_against(self):
        takeoff = {"buildings": [{"name": "가", "rows": [
            {"key": "FT", "height": 0.8, "approximate": True, "concrete": {"foundation": 95.0},
             "foundation": {"area": 100.0, "thickness": 0.8}},
            {"key": "1", "measures": {"slab_area": 100}, "notes": ["벽 메모"], "approximate": False,
             "concrete": {"wall": 12.345, "column": 3, "beam": 0, "slab": 18, "stair": 2, "total": 35.3}}]}]}
        rows = review.solids_data(stacked(), takeoff)["storeys"]["가"]
        self.assertEqual(rows["1"]["made"], {"wall": 12.35, "column": 3.0, "beam": 0.0, "slab": 18.0})
        self.assertEqual((rows["1"]["notes"], rows["1"]["approximate"]), (["벽 메모"], False))
        self.assertEqual((rows["FT"]["made"], rows["FT"]["approximate"]), ({"foundation": 80.0}, True))  # the mat, not its footings
