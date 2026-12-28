"""3D solids of the CAD page: their bodies, saving them, and viewports that look from the side."""
import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.test import RequestFactory, SimpleTestCase

from . import views as core_views
from .test_cad_dwg_sheets_solids import OTHER_SHEET, SHEET, SHEETS, SOLIDS, _WriterCase
from .test_cad_dwg_text_validation import EXECUTABLE

NODE = shutil.which("node")
PAGE = Path(settings.BASE_DIR) / "core" / "static" / "core" / "tools" / "CBLCAD_VER2.html"
_CACHE = {}
# A cone over an ellipse, cut off, as the converter hands it over: 6 by 3 below, 2.4 by 1.2 above, 4 high.
_LEAN = math.hypot(1, 0.45)
OVAL_CONE = {
    "m": [1, 0, 0, 0, 1, 0, 0, 0, 1, 10, 20, 0, 1], "V": [3, 0, 0, 1.2, 0, 4],
    "E": [[0, 0, 0, 0, 0, 0, 0, 1, 3, 0, 0, 0.5, 0, 2 * math.pi], [1, 1, 0, 0, 4, 0, 0, 1, 1.2, 0, 0, 0.5, 0, 2 * math.pi]],
    "S": [["c", 0, 0, 0, 0, 0, 1, 3, 0, 0, 0.5, -0.45 / _LEAN, 1 / _LEAN], ["p", 0, 0, 0, 0, 0, -1], ["p", 0, 0, 4, 0, 0, 1]],
    "F": [[0, 1, [1], [-2]], [1, 1, [-1]], [2, 1, [2]]],
}


def _kernel():
    """The script of the page that calculates with solids."""
    if "kernel" not in _CACHE:
        html = PAGE.read_text(encoding="utf-8")
        _CACHE["html"] = html
        _CACHE["kernel"] = re.search(r'<script id="CBL_SOLID_V1_SCRIPT">(.*?)</script>', html, re.S).group(1)
    return _CACHE["kernel"]


class _SolidCase(_WriterCase):
    def js(self, source):
        file = self.tmp / "run.js"
        file.write_text("var window=globalThis;function cloneJ(o){return JSON.parse(JSON.stringify(o));}\n" + _kernel()
                        + "\nvar K=window.cblSolidV1,out;function say(B){var m=K.measure(B),b=K.bounds(B);return {v:m.v,a:m.a,at:m.c,box:b.map(function(x,i){return x+B.at[i%3];}),bad:K.check(B)||null};}\n"
                        + source + "\nconsole.log(JSON.stringify(out));", encoding="utf-8")
        run = subprocess.run([NODE, str(file)], capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        return json.loads(run.stdout)


@skipUnless(NODE, "node is required to execute the CAD page helpers")
class CadSolidKernelTests(_SolidCase):
    def test_the_shapes(self):
        out = self.js("""out=[K.box([0,0,0],4,5,6),K.wedge([0,0,0],4,5,6),K.cone([0,0,0],3,3,10),K.cone([0,0,0],3,0,10),K.sphere([1,2,3],3),K.torus([0,0,0],10,2)].map(say);""")
        for one, volume in zip(out, (120, 60, 90 * math.pi, 30 * math.pi, 36 * math.pi, 80 * math.pi ** 2)):
            self.assertAlmostEqual(one["v"], volume, delta=volume * 1e-5)
            self.assertIsNone(one["bad"])

    def test_joined_cut_and_common(self):
        out = self.js("""var a=K.box([0,0,0],10,10,10),b=K.box([5,5,5],10,10,10),c=K.cone([5,5,-1],2,2,12);
          out=[K.boolean(a,b,'union'),K.boolean(a,b,'subtract'),K.boolean(a,b,'intersect'),K.boolean(a,c,'subtract')].map(say);""")
        for one, volume in zip(out, (1875, 875, 125, 1000 - 40 * math.pi)):
            self.assertAlmostEqual(one["v"], volume, delta=volume * 1e-5)
            self.assertIsNone(one["bad"])

    def test_sliced(self):
        out = self.js("""out=K.slice(K.box([0,0,0],10,10,10),[0,0,4],[0,0,1],true).map(say);""")
        self.assertEqual(sorted(round(one["v"], 6) for one in out), [400, 600])

    def test_nothing_in_common(self):
        out = self.js("""out=K.boolean(K.box([0,0,0],1,1,1),K.box([5,5,5],1,1,1),'intersect');""")
        self.assertIsNone(out)


@skipUnless(NODE and EXECUTABLE is not None, "node and the ACadSharp runtime are required")
class CadSolidSaveTests(_SolidCase):
    """A new solid is written as a real 3D solid and read back as the same body."""

    def bodies(self, dwg):
        """{handle: volume, area, middle and box of the solid} as the editor reads them."""
        texts = {}
        for line in self.dxf(dwg, "--wires").modelspace().query("LWPOLYLINE"):
            if not line.has_xdata("CBL_WIRES"):
                continue
            values = [value for code, value in line.get_xdata("CBL_WIRES") if code == 1000]
            if values[0] == "3DSOLID" and "BREP" in values[2:3]:
                texts[values[1]] = "".join(values[3:values.index("3D")] if "3D" in values else values[3:])
        return self.js("var t=%s;out={};Object.keys(t).forEach(function(h){out[h]=t[h].charAt(0)==='!'?t[h]:say(K.read(JSON.parse(t[h])));});" % json.dumps(texts))

    def assertSame(self, one, two):
        for key in ("at", "box"):
            for a, b in zip(one[key], two[key]):
                self.assertAlmostEqual(a, b, delta=1e-3)
        self.assertAlmostEqual(one["v"], two["v"], delta=one["v"] * 1e-5)

    def test_new_solids_come_back(self):
        made = self.js("""var box=K.box([100,0,5],40,30,20);
          out=[box,K.boolean(box,K.cone([120,15,-5],6,6,50),'subtract'),K.sphere([300,0,0],20),K.torus([400,0,7],20,4)].map(function(B){return{sat:K.sat(B),is:say(B)};});""")
        before = self.bodies(SOLIDS[0])
        saved = self.save(SOLIDS[0], [{"type": "add_solid", "layer": "0", "sat": one["sat"], "clientShapeId": f"solid-{i}"} for i, one in enumerate(made)])
        after = {handle: body for handle, body in self.bodies(saved).items() if handle not in before}
        self.assertEqual(len(after), len(made))
        for one, handle in zip(made, sorted(after, key=lambda h: int(h, 16))):
            self.assertSame(one["is"], after[handle])

        # Moved up and turned in a second save; a copy lower.
        first = min(after, key=lambda h: int(h, 16))
        again = self.save(saved, [{"type": "add_copy", "copyOf": first, "entity": "3DSOLID", "matrix": [1, 0, 0, 1, 0, -500], "lift": -5, "clientShapeId": "low"},
                                  {"type": "transform", "handle": first, "entity": "3DSOLID", "matrix": [0, 1, -1, 0, 0, 0], "lift": 12.5}])
        bodies = self.bodies(again)
        x1, y1, z1, x2, y2, z2 = after[first]["box"]
        for value, wanted in zip(bodies[first]["box"], (-y2, x1, z1 + 12.5, -y1, x2, z2 + 12.5)):
            self.assertAlmostEqual(value, wanted, delta=1e-3)
        [low] = [body for handle, body in bodies.items() if handle not in after and handle not in before]
        for value, wanted in zip(low["box"], (x1, y1 - 500, z1 - 5, x2, y2 - 500, z2 - 5)):
            self.assertAlmostEqual(value, wanted, delta=1e-3)

    def test_a_broken_solid_is_not_written(self):
        _, run = self.write(SOLIDS[0], [{"type": "add_solid", "layer": "0", "sat": "nothing", "clientShapeId": "x"}])
        self.assertNotEqual(run.returncode, 0)

    def written(self, bodies):
        """The bodies of a script [{sat, is}], and what the editor reads after they were saved: [(body, read)]."""
        made = self.js(bodies)
        before = self.bodies(SOLIDS[0])
        saved = self.save(SOLIDS[0], [{"type": "add_solid", "layer": "0", "sat": one["sat"], "clientShapeId": f"solid-{i}"} for i, one in enumerate(made)])
        after = {handle: body for handle, body in self.bodies(saved).items() if handle not in before}
        self.assertEqual(len(after), len(made))
        return [(one, after[handle]) for one, handle in zip(made, sorted(after, key=lambda h: int(h, 16)))]

    def test_round_faces_that_cross_keep_their_curve(self):
        """Two pipes that cross aslant met in many small planes."""
        pairs = self.written("""var a=K.cone([0,0,0],10,10,60),b=K.placed(K.cone([0,0,-40],6,6,80),[[1,0,0],[0,Math.cos(1),Math.sin(1)],[0,-Math.sin(1),Math.cos(1)]],[2,0,30]),s=K.sphere([9,0,30],8);
          out=[K.boolean(a,b,'subtract'),K.boolean(a,b,'union'),K.boolean(a,s,'subtract')].map(function(B){return{sat:K.sat(B),is:say(B),faces:B.F.length,flat:!!B.flat};});""")
        for one, read in pairs:
            self.assertEqual((one["flat"], one["is"]["bad"], read["bad"]), (False, None, None))
            self.assertLess(one["faces"], 12)
            self.assertIn("intcurve-curve", one["sat"])
            self.assertAlmostEqual(one["is"]["v"], read["v"], delta=read["v"] * 1e-4)
        whole, hole, both = 6000 * math.pi, pairs[0][1]["v"], pairs[1][1]["v"]
        self.assertLess(hole, whole)
        self.assertAlmostEqual(both - hole, 36 * math.pi * 80, delta=36 * math.pi * 80 * 2e-3)

    def test_an_oval_cone_is_worked_with(self):
        """It was refused; now it is a free surface that is cut, joined and saved."""
        shape = json.dumps(OVAL_CONE)
        pairs = self.written("""var c=K.read(%s),r=K.boolean(c,K.box([10,20,0.5],5,0.6,0.7),'subtract');
          out=[c,r].map(function(B){return{sat:K.sat(B),is:say(B),faces:B.F.length,flat:!!B.flat};});""" % shape)
        volume = math.pi * 0.5 * 4 / 3 * (9 + 3.6 + 1.44)
        for (one, read), faces in zip(pairs, (3, 8)):
            self.assertEqual((one["flat"], one["faces"], one["is"]["bad"], read["bad"]), (False, faces, None, None))
            self.assertIn("spline-surface", one["sat"])
            self.assertAlmostEqual(one["is"]["v"], read["v"], delta=read["v"] * 1e-4)
        self.assertAlmostEqual(pairs[0][1]["v"], volume, delta=volume * 1e-3)
        self.assertLess(pairs[1][1]["v"], pairs[0][1]["v"])

    def test_an_oval_cone_of_the_file_is_read(self):
        """The converter refused a cone surface over an ellipse."""
        sat = (Path(__file__).parent / "test_fixtures" / "cad" / "oval_cone.sat").read_text()
        before = self.bodies(SOLIDS[0])
        after = self.bodies(self.save(SOLIDS[0], [{"type": "add_solid", "layer": "0", "sat": sat, "clientShapeId": "oval"}]))
        [body] = [body for handle, body in after.items() if handle not in before]
        volume = math.pi * 0.5 * 4 / 3 * (9 + 3.6 + 1.44)
        self.assertIsNone(body["bad"])
        self.assertAlmostEqual(body["v"], volume, delta=volume * 1e-3)


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadNewDrawingSheetTests(_WriterCase):
    """A drawing made here has a sheet from the start, and its sheets can be changed before it is saved."""

    def post(self, ops, layouts):
        request = RequestFactory().post("/api/cblcad/free-dwg-save/?mode=free-dwg",
                                        {"ops": json.dumps({"ops": ops, "layouts": layouts}), "target_version": "AC1018", "filename": "new.dwg"})
        with patch.object(core_views, "_cbl_is_free_dwg_request", return_value=True), \
                patch.object(core_views, "_cbl_free_dwg_local_find_dwgread_v1", return_value=None):
            response = core_views.cblcad_free_dwg_save_local_api(request)
        self.assertEqual(response.status_code, 200, response.content[:400])
        saved = self.tmp / "saved.dwg"
        saved.write_bytes(b"".join(response.streaming_content) if response.streaming else response.content)
        return self.dxf(saved)

    line = {"type": "add_line", "layer": "0", "aci": 256, "linetype": "Continuous", "start": [0, 0, 0], "end": [100, 50, 0]}

    def test_the_first_sheet(self):
        doc = self.post([self.line, dict(self.line, space="*Paper_Space")], None)
        self.assertEqual(doc.layout_names_in_taborder(), ["Model", "배치1"])
        self.assertEqual((len(doc.modelspace().query("LINE")), len(doc.layout("배치1").query("LINE"))), (1, 1))
        paper = doc.layout("배치1").dxf
        self.assertEqual((round(paper.paper_width), round(paper.paper_height)), (420, 297))

    def test_the_sheets_are_changed_before_the_first_save(self):
        doc = self.post([self.line, dict(self.line, space="$NEW1")],
                        {"update": [{"block": "*Paper_Space", "name": "평면도", "paper": [594, 420]}],
                         "add": [{"block": "$NEW1", "name": "단면도", "like": "*Paper_Space", "paper": [297, 210]}]})
        self.assertEqual(doc.layout_names_in_taborder(), ["Model", "평면도", "단면도"])
        self.assertEqual([len(doc.layout(name).query("LINE")) for name in ("평면도", "단면도")], [0, 1])


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadViewDirectionTests(_WriterCase):
    def views(self, dwg, block):
        doc = self.dxf(dwg)
        sheet = next(layout for layout in doc.layouts if layout.name != "Model" and layout.block_record_name == block)
        return {view.dxf.handle: view.dxf for view in sheet.query("VIEWPORT")}

    def test_a_viewport_looks_from_the_front(self):
        old = self.views(SHEETS, SHEET)["D4"]
        saved = self.save(SHEETS, [
            {"type": "update", "space": SHEET, "handle": "D4", "entity": "VIEWPORT", "center": [old.center.x, old.center.y], "width": old.width, "height": old.height,
             "viewHeight": old.view_height, "viewCenter": [10, 20], "twist": 0, "viewDirection": [0, -1, 0], "viewTarget": [100, 200, 300]},
            {"type": "add_viewport", "space": OTHER_SHEET, "layer": "0", "center": [100, 100], "width": 80, "height": 60, "viewHeight": 6000, "viewCenter": [0, 0],
             "twist": 0, "on": True, "viewDirection": [-1, -1, 1], "viewTarget": [0, 0, 0], "clientShapeId": "v1"},
        ])
        front = self.views(saved, SHEET)["D4"]
        self.assertEqual((tuple(front.view_direction_vector), tuple(front.view_target_point), tuple(front.view_center_point)[:2]), ((0, -1, 0), (100, 200, 300), (10, 20)))
        before = self.views(SHEETS, OTHER_SHEET)
        [new] = [view for handle, view in self.views(saved, OTHER_SHEET).items() if handle not in before]
        self.assertEqual(tuple(new.view_direction_vector), (-1, -1, 1))

    def test_an_edit_without_a_direction_keeps_it(self):
        old = self.views(SHEETS, SHEET)["D4"]
        saved = self.save(SHEETS, [{"type": "update", "space": SHEET, "handle": "D4", "entity": "VIEWPORT", "center": [old.center.x, old.center.y],
                                    "width": old.width / 2, "height": old.height, "viewHeight": old.view_height, "viewCenter": [10, 20]}])
        self.assertEqual(tuple(self.views(saved, SHEET)["D4"].view_direction_vector), tuple(old.view_direction_vector))

    def test_no_direction_is_not_written(self):
        _, run = self.write(SHEETS, [{"type": "update", "space": SHEET, "handle": "D4", "entity": "VIEWPORT", "center": [0, 0], "width": 10, "height": 10,
                                      "viewHeight": 10, "viewCenter": [0, 0], "viewDirection": [0, 0, 0]}])
        self.assertNotEqual(run.returncode, 0)


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadFrozenLayerAndHeightTests(_WriterCase):
    def drawing(self):
        import ezdxf
        doc = ezdxf.new("R2004")
        doc.layers.add("ICE").freeze()
        doc.layers.add("WATER")
        doc.modelspace().add_line((0, 0, 100), (50, 0, 300), dxfattribs={"layer": "ICE"})
        doc.modelspace().add_circle((10, 20, 40), 5, dxfattribs={"layer": "WATER"})
        source, dwg = self.tmp / "ice.dxf", self.tmp / "ice.dwg"
        doc.saveas(source)
        run = subprocess.run([str(EXECUTABLE), "--dwg-from-dxf", str(source), str(dwg)], capture_output=True, timeout=300)
        self.assertEqual(run.returncode, 0, run.stderr[-800:])
        return dwg

    def test_a_frozen_layer_is_shown_again(self):
        dwg = self.drawing()
        self.assertTrue(self.dxf(dwg).layers.get("ICE").is_frozen())
        shown = self.dxf(self.save(dwg, [{"type": "update_layer", "name": "ICE", "on": True}])).layers.get("ICE")
        self.assertEqual((shown.is_frozen(), shown.is_off()), (False, False))

    def test_a_frozen_layer_stays_frozen(self):
        """Hidden in the editor, it was switched off as well and came back as neither."""
        layers = self.dxf(self.save(self.drawing(), [{"type": "update_layer", "name": "ICE", "on": False}, {"type": "update_layer", "name": "WATER", "on": False}])).layers
        self.assertEqual([(layers.get(name).is_frozen(), layers.get(name).is_off()) for name in ("ICE", "WATER")], [(True, False), (False, True)])

    def test_a_scaled_object_lies_as_much_higher(self):
        dwg = self.drawing()
        [line] = self.dxf(dwg).modelspace().query("LINE")
        [circle] = self.dxf(dwg).modelspace().query("CIRCLE")
        saved = self.dxf(self.save(dwg, [
            {"type": "update", "handle": line.dxf.handle, "entity": "LINE", "start": [0, 0, 0], "end": [100, 0, 0], "heightScale": 2},
            {"type": "update", "handle": circle.dxf.handle, "entity": "CIRCLE", "center": [20, 40, 0], "radius": 10, "heightScale": 2},
        ]))
        after = saved.entitydb[line.dxf.handle].dxf
        self.assertEqual((tuple(after.start), tuple(after.end)), ((0, 0, 200), (100, 0, 600)))
        self.assertEqual(tuple(saved.entitydb[circle.dxf.handle].dxf.center), (20, 40, 80))


class CadArrayBlockRowTests(SimpleTestCase):
    def test_an_array_of_a_block_is_a_reference_with_its_linetype(self):
        report = {"entities": [{"handle": "2A", "type": "MINSERT", "layer": {"name": "0", "handle": "10"}, "linetype": "HIDDEN",
                                "block": {"name": "문", "handle": "20"}, "insert": {"rotation": 0, "scale": [1, 1, 1]}}]}
        rows = core_views._cbl_build_original_source_layer_manifest_v1(report)
        [row] = rows["inserts"]
        self.assertEqual((row["insertHandle"], row["referencedBlockName"], row["linetype"]), ("2A", "문", "HIDDEN"))


class CadLimitsPageTests(SimpleTestCase):
    def test_the_page_has_the_new_parts(self):
        _kernel()
        html = _CACHE["html"]
        for text in ("CBL_VIEW3D_V1_SCRIPT", "cblSolidsV1", "rt-solid", "앞 (정면)", "CBL_WHOLE_BLOCKS_V1", "viewDirection"):
            self.assertIn(text, html)
