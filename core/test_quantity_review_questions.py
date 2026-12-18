"""What the drawings did not say, asked on the plans of the review page, and the answers taken in."""
import io
import json
import re

import openpyxl
from django.contrib.auth import get_user_model
from django.test import RequestFactory, SimpleTestCase

from core import quantity_arch_takeoff as at
from core import quantity_review as review
from core import quantity_review_questions as rq
from core.test_quantity_arch import S, ArchTakeoffTests, arch_drawing, form_doc, rect


def views():
    """The test plans with three partition pieces on a layer no rule knows ("PX", 120 mm) and two
    room names: what is left of the floor has no name."""
    from core import quantity_floor_views as fv
    from core.test_quantity_sheet_identity import evidence
    doc = arch_drawing()
    msp = doc.modelspace()
    for i in range(2):
        ox, oy = i * 841 * S + 40 * S, 60 * S
        rect(msp, ox + 25000, oy + 8000, ox + 25120, oy + 14800, "PX")
        rect(msp, ox + 21000, oy + 10000, ox + 24000, oy + 10120, "PX")
        rect(msp, ox + 21000, oy + 10120, ox + 21120, oy + 14800, "PX")
        # a store closed by block walls in the corner, without a name
        rect(msp, ox + 26000, oy + 200, ox + 26100, oy + 3200, "A-조적")
        rect(msp, ox + 26100, oy + 3100, ox + 29800, oy + 3200, "A-조적")
        msp.add_text("침실", dxfattribs={"insert": (ox + 3000, oy + 9000), "height": 300, "layer": "A-ROOM"})
        msp.add_text("거실", dxfattribs={"insert": (ox + 15000, oy + 11000), "height": 300, "layer": "A-ROOM"})
    docs = {"A-101~102 101동 평면도.dxf": doc, "XR-FORM-A(A3).dxf": form_doc()}
    return fv.build_views(docs, evidence(**docs))["views"]


class ReviewQuestionTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.views = views()
        cls.model = ArchTakeoffTests().model()

    def typical(self):
        return next(v for v in self.views if v["floor"] == "2~5층")

    def test_a_layer_drawn_like_walls_is_measured_and_drawn_hidden_in_the_picture(self):
        unread = self.typical()["arch"]["unread_layers"]
        self.assertEqual(set(unread), {"PX"})
        self.assertAlmostEqual(unread["PX"]["length"], 6.8 + 3.0 + 4.68, delta=0.5)
        self.assertAlmostEqual(unread["PX"]["thickness"], 0.12, delta=0.02)
        self.assertIn('class="fv-ask" data-layer="PX"', self.typical()["svg"])
        self.assertTrue(self.typical()["arch"]["openings"][0]["spots"])

    def test_the_questions_point_at_their_spots_on_the_plan(self):
        arch = at.build(self.views, self.model)
        questions = rq.collect(arch, self.views)
        kinds = {q["kind"] for q in questions}
        self.assertTrue({"layer", "room", "opening"} <= kinds)
        layer = next(q for q in questions if q["kind"] == "layer")
        self.assertEqual((layer["layer"], layer["answer"]), ("PX", None))
        width, height = (float(v) for v in re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', self.typical()["svg"]).groups())
        for q in questions:
            for x, y in q["spots"]:
                self.assertTrue(0 <= x <= width and 0 <= y <= height, q["id"])
        opening = next(q for q in questions if q["kind"] == "opening" and q["opening"] == "AW1")
        self.assertIn("창", opening["title"])
        self.assertAlmostEqual(opening["fields"]["h"], 1.5)  # the assumed height, offered to change
        unnamed = [q for q in questions if q["kind"] == "room" and q["title"] == "이름이 없는 실이에요"]
        self.assertTrue(unnamed)

    def test_the_answers_go_into_the_takeoff(self):
        before = at.build(self.views, self.model)
        questions = rq.collect(before, self.views)
        room = next(q for q in questions if q["kind"] == "room" and q["title"] == "이름이 없는 실이에요")
        answers = {"layers": {"PX": "masonry"}, "openings": {"AW1": {"w": 2.0, "h": 1.8}},
                   "rooms": {room["plan_id"]: {room["room"]: "wet"}}}
        after = at.build(self.views, self.model, answers=answers)
        row_before = before["buildings"][0]["rows"][2]
        row_after = after["buildings"][0]["rows"][2]
        added = row_after["walls"]["masonry"]["length"] - row_before["walls"]["masonry"]["length"]
        self.assertAlmostEqual(added, 14.5, delta=0.6)  # the layer's walls are masonry now
        window = next(o for o in row_after["openings"] if o["name"] == "AW1")
        self.assertEqual((window["height"], window["height_from"]), (1.8, "person"))
        self.assertGreater(row_after["finishes"]["floor"].get("바닥타일", 0), row_before["finishes"]["floor"].get("바닥타일", 0))
        again = {q["id"]: q for q in rq.collect(after, self.views, answers)}
        self.assertEqual(again["layer:PX"]["answer"], "masonry")
        self.assertEqual(again[room["id"]]["answer"], "wet")  # still asked, with its answer shown
        none = {"rooms": {room["plan_id"]: {room["room"]: "none"}}}  # no finish: kept out, still shown with its answer
        skipped = at.build(self.views, self.model, answers=none)
        self.assertEqual({q["id"]: q for q in rq.collect(skipped, self.views, none)}[room["id"]]["answer"], "none")
        self.assertLess(skipped["buildings"][0]["rows"][2]["finishes"]["unnamed"]["area"], row_before["finishes"]["unnamed"]["area"])

    def test_answers_are_checked(self):
        clean = rq.clean_answers({"layers": {"PX": "masonry", "Q": "gold"}, "openings": {"AW1": {"w": 2, "h": 30}, "D1": {"w": 0.9, "h": "2.1"}},
                                  "rooms": {"abc": {"1.0,2.0": "wet", "x": "wet", "3.0,4.0": "pool"}}, "other": 1})
        self.assertEqual(clean, {"layers": {"PX": "masonry"}, "openings": {"D1": {"w": 0.9, "h": 2.1}}, "rooms": {"abc": {"1.0,2.0": "wet"}}})
        self.assertEqual(review.clean_feedback({"answers": {"layers": {"PX": "dry"}}})["answers"]["layers"], {"PX": "dry"})


class ReviewPageQuestionTests(SimpleTestCase):
    def test_the_page_carries_the_questions_with_their_plan_and_the_excel_lists_them(self):
        found = views()
        model = ArchTakeoffTests().model()
        arch = at.build(found, model)
        data = review.review_data(model, {"buildings": []}, None, arch, found, title="t",
                                  feedback={"answers": {"layers": {"PX": "alc"}}})
        layer = next(q for q in data["questions"] if q["kind"] == "layer")
        self.assertIsNotNone(layer["picture"])
        self.assertIn('data-layer="PX"', data["pictures"][layer["picture"]]["svg"])
        self.assertEqual(layer["answer"], "alc")
        html = review.render_html(data)
        self.assertIn("도면 검토 요청", html)
        self.assertIn('"questions":', html)
        from core import quantity_views
        from core.test_quantity_site_works import model as tower
        from core import quantity_floor_takeoff as ft
        body = {"results": {"floor_takeoff": json.loads(json.dumps(ft.build_takeoff(tower()))), "floor_arch": json.loads(json.dumps(arch)),
                            "floor_questions": data["questions"]}}
        request = RequestFactory().post("/api/quantity/download-excel/", json.dumps(body, ensure_ascii=False), content_type="application/json")
        request.user = get_user_model()(is_staff=True)
        workbook = openpyxl.load_workbook(io.BytesIO(quantity_views._build_excel_response(request).content))
        self.assertIn("도면 검토 요청", workbook.sheetnames)
        texts = [c for r in workbook["도면 검토 요청"].iter_rows(values_only=True) for c in r if c]
        self.assertIn("ALC", texts)  # the answer given
