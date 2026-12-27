import io
import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase

from . import views as core_views
from .test_cad_dwg_text_validation import EXECUTABLE

FIXTURES = Path(settings.BASE_DIR) / "core" / "test_fixtures" / "cad"
# Four sheets drawn with ezdxf and converted to DWG by ODA.  The sheet "모양"
# (*Paper_Space2) has a viewport clipped by a circle (D3, D2), a plain one that
# hides two layers (D4), texts, a hatch and a block with an attribute (DD).
SHEETS = FIXTURES / "sheets_ac1018.dwg"
SHEET, OTHER_SHEET = "*Paper_Space2", "*Paper_Space0"
# A cube, a lying cylinder, a cone, a REGION, a BODY, a MESH, a polyface and a
# polygon mesh, a 3D polyline and a sloped line (ezdxf, DWG by ODA).  In
# AC1032 the solids' data is in the AcDs section.
SOLIDS = [FIXTURES / "solids_ac1018.dwg", FIXTURES / "solids_ac1032.dwg"]
TILTED = FIXTURES / "ocs_extrusion_ac1018.dwg"


class _WriterCase(SimpleTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cbl-sheets-solids-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.writes = 0

    def write(self, source, ops):
        self.writes += 1
        ops_path, output = self.tmp / "ops.json", self.tmp / f"saved{self.writes}.dwg"
        ops_path.write_text(json.dumps({"ops": ops}), encoding="utf-8")
        return output, subprocess.run([str(EXECUTABLE), str(source), str(output), "AC1018", str(ops_path)], capture_output=True, timeout=300)

    def save(self, source, ops):
        """The saved DWG, after the check every save of the site goes through."""
        output, run = self.write(source, ops)
        self.assertEqual(run.returncode, 0, run.stderr.decode(errors="replace")[-800:])
        self.report = json.loads(run.stdout)
        try:
            core_views._cbl_free_dwg_save_local_validate_v1(source, output, None, ops, self.report)
        except core_views._CBLFreeDwgSaveValidationError as error:
            self.fail(f"{error} {json.dumps(error.diagnostics, ensure_ascii=False)[:1500]}")
        return output

    def refusal(self, source, ops):
        _, run = self.write(source, ops)
        self.assertNotEqual(run.returncode, 0)
        return core_views._cbl_free_dwg_writer_error_message_v1((run.stderr or run.stdout).decode(errors="replace"), ops)

    def dxf(self, dwg, *flags):
        import ezdxf
        out = self.tmp / "read.dxf"
        run = subprocess.run([str(EXECUTABLE), "--dxf", str(dwg), str(out), str(self.tmp / "meta.json"), *flags], capture_output=True, timeout=300)
        self.assertEqual(run.returncode, 0, run.stderr[-800:])
        return ezdxf.read(io.StringIO(core_views._cbl_decode_dxf_unicode_escapes_v1(core_views._cbl_free_dwg_dxf_text_v1(out.read_bytes()))))


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadDwgSheetEditTests(_WriterCase):
    """Objects and viewports of a sheet are edited like those of the model."""

    def sheet(self, dwg, block=SHEET):
        doc = self.dxf(dwg)
        return next(layout for layout in doc.layouts if layout.name != "Model" and layout.block_record_name == block)

    def test_objects_of_a_sheet_are_added_changed_and_deleted_there(self):
        ops = [
            {"type": "add_line", "space": SHEET, "start": [0, 0, 0], "end": [50, 60, 0], "layer": "도곽"},
            {"type": "add_text", "space": SHEET, "insert": [20, 380, 0], "height": 5, "text": "새 글자", "layer": "0"},
            {"type": "move", "space": SHEET, "handle": "D5", "delta": [5, 5, 0]},
            {"type": "update", "space": SHEET, "handle": "D6", "entity": "TEXT", "text": "고친 글자"},
            {"type": "delete", "space": SHEET, "handle": "D7"},
            {"type": "add_copy", "space": SHEET, "copyOf": "DD", "matrix": [1, 0, 0, 1, -200, 0]},
            {"type": "add_line", "start": [0, 0, 0], "end": [1, 1, 0], "layer": "0"},
        ]
        saved = self.save(SHEETS, ops)
        sheet = self.sheet(saved)
        texts = {t.dxf.text: tuple(t.dxf.insert)[:2] for t in sheet.query("TEXT")}
        self.assertEqual(texts["노랑 글자"], (305, 65))
        self.assertEqual(texts["새 글자"], (20, 380))
        self.assertIn("고친 글자", texts)
        self.assertNotIn("흰 글자", texts)
        self.assertNotIn("주황 글자", texts)
        [line] = sheet.query("LINE")
        self.assertEqual((tuple(line.dxf.start)[:2], tuple(line.dxf.end)[:2]), ((0, 0), (50, 60)))
        self.assertEqual(sorted((i.dxf.insert.x, i.attribs[0].dxf.text, i.attribs[0].dxf.insert.x) for i in sheet.query("INSERT")),
                         [(240, "주차장 도면", 245), (440, "주차장 도면", 445)])
        self.assertEqual(len(self.dxf(saved).modelspace().query("LINE")), len(self.dxf(SHEETS).modelspace().query("LINE")) + 1)
        self.assertEqual(len(self.sheet(saved, OTHER_SHEET)), len(self.sheet(SHEETS, OTHER_SHEET)))

    def test_a_clipped_viewport_goes_with_its_outline(self):
        saved = self.save(SHEETS, [
            {"type": "move", "space": SHEET, "handle": "D3", "delta": [30, -20, 0]},
            {"type": "add_copy", "space": SHEET, "copyOf": "D3", "matrix": [1, 0, 0, 1, 250, -150]},
        ])
        sheet = self.sheet(saved)
        circles = {c.dxf.handle: tuple(c.dxf.center)[:2] for c in sheet.query("CIRCLE")}
        views = {tuple(v.dxf.center)[:2]: circles[v.dxf.clipping_boundary_handle] for v in sheet.query("VIEWPORT") if v.dxf.get("clipping_boundary_handle", "0") != "0"}
        self.assertEqual(views, {(180, 200): (180, 200), (430, 50): (430, 50)})
        saved = self.save(SHEETS, [{"type": "delete", "space": SHEET, "handle": "D3"}])
        self.assertEqual(len(self.sheet(saved).query("CIRCLE")), 0)

    def test_viewports_scale_turn_and_change(self):
        saved = self.save(SHEETS, [
            {"type": "transform", "space": SHEET, "handle": "D4", "matrix": [.5, 0, 0, .5, 300, 100]},
            {"type": "add_copy", "space": SHEET, "copyOf": "D4", "matrix": [0, 1, -1, 0, 500, 0]},
            {"type": "update", "space": OTHER_SHEET, "handle": "C2", "center": [120, 150, 0], "width": 100, "height": 80,
             "viewCenter": [3000, 4500], "viewHeight": 4000, "on": False},
            {"type": "delete", "space": OTHER_SHEET, "handle": "C3"},
        ])
        views = {v.dxf.handle: v for v in self.sheet(saved).query("VIEWPORT")}
        half = views["D4"].dxf
        # The frame is half as big and still shows the same.
        self.assertEqual((half.center.x, half.center.y, half.width, half.height, half.view_height), (510, 210, 120, 100, 6000))
        [turned] = [v for h, v in views.items() if h not in ("CF", "D3", "D4")]
        self.assertEqual((turned.dxf.width, turned.dxf.height, turned.dxf.view_height, turned.dxf.view_twist_angle), (100, 120, 7200, 90))
        self.assertEqual({str(name) for name in turned.frozen_layers}, {str(name) for name in views["D4"].frozen_layers})
        self.assertEqual(len(turned.frozen_layers), 2)
        others = {v.dxf.handle: v.dxf for v in self.sheet(saved, OTHER_SHEET).query("VIEWPORT")}
        self.assertEqual((others["C2"].width, others["C2"].height, others["C2"].view_height), (100, 80, 4000))
        self.assertNotIn("C3", others)

    def test_a_viewport_at_a_slant_shows_the_model_turned(self):
        view = {"center": [150, 220], "width": 200, "height": 200, "viewHeight": 5000, "viewCenter": [2400, 6800], "twist": math.atan2(.6, .8), "on": True}
        saved = self.save(SHEETS, [
            {"type": "transform", "space": SHEET, "handle": "D4", "matrix": [.8, .6, -.6, .8, 0, 0]},
            # What it shows now comes with the edit; its outline is turned by the matrix.
            {"type": "transform", "space": SHEET, "handle": "D3", "matrix": [1, 0, 0, 1, 0, 0], "viewport": view},
            {"type": "add_copy", "space": SHEET, "copyOf": "D3", "matrix": [1, 0, 0, 1, 250, -150], "viewport": {**view, "center": [400, 70], "frozenLayers": ["벽"]}},
        ])
        views = {v.dxf.handle: v for v in self.sheet(saved).query("VIEWPORT")}
        turned = views["D4"].dxf
        self.assertEqual((turned.width, turned.height, turned.view_height), (240, 200, 6000))
        self.assertAlmostEqual(turned.view_twist_angle, math.degrees(math.atan2(.6, .8)), 6)
        self.assertAlmostEqual(turned.view_center_point.x, .8 * 7000 - .6 * 2000, 6)
        self.assertEqual((views["D3"].dxf.view_height, views["D3"].dxf.view_center_point.y), (5000, 6800))
        [copy] = [v for h, v in views.items() if h not in ("CF", "D3", "D4")]
        self.assertEqual((copy.dxf.center.x, copy.dxf.view_height, len(copy.frozen_layers), len(views["D3"].frozen_layers)), (400, 5000, 1, 0))

    def test_a_new_viewport(self):
        saved = self.save(SHEETS, [{"type": "add_viewport", "space": SHEET, "center": [100, 60, 0], "width": 80, "height": 60,
                                    "viewCenter": [3000, 2000], "viewHeight": 6000, "layer": "도곽", "viewLocked": True, "frozenLayers": ["벽"]}])
        new = next(v for v in self.sheet(saved).query("VIEWPORT") if v.dxf.width == 80)
        self.assertEqual((new.dxf.layer, new.dxf.height, new.dxf.view_height, new.dxf.view_center_point.x), ("도곽", 60, 6000, 3000))
        self.assertEqual(new.dxf.flags & 0x4000, 0x4000)
        self.assertEqual(len(new.frozen_layers), 1)

    def test_the_first_viewport_of_a_sheet_never_opened_is_a_window(self):
        # The sheet of this drawing has no viewport: the frame of the sheet comes first.
        saved = self.save(SOLIDS[0], [{"type": "add_viewport", "space": "*Paper_Space", "center": [100, 60, 0], "width": 80, "height": 60,
                                       "viewCenter": [3000, 2000], "viewHeight": 6000, "layer": "0"}])
        views = list(self.sheet(saved, "*Paper_Space").query("VIEWPORT"))
        self.assertEqual([(v.dxf.id, v.dxf.width == 80) for v in views], [(1, False), (2, True)])

    def test_what_cannot_be_saved_says_so(self):
        self.assertIn("종이 자체", self.refusal(SHEETS, [{"type": "delete", "space": SHEET, "handle": "CF"}]))
        self.assertIn("배치가 도면 파일에 없어", self.refusal(SHEETS, [{"type": "delete", "space": "*Paper_Space9", "handle": "D5"}]))

    def test_a_lost_sheet_object_stops_the_save(self):
        output, run = self.write(SHEETS, [{"type": "delete", "space": SHEET, "handle": "D7"}])
        with self.assertRaises(core_views._CBLFreeDwgSaveValidationError):
            core_views._cbl_free_dwg_save_local_validate_v1(SHEETS, output, None, [], json.loads(run.stdout))
        with self.assertRaises(core_views._CBLFreeDwgSaveValidationError):
            core_views._cbl_free_dwg_save_local_validate_v1(
                SHEETS, output, None, [{"type": "delete", "space": SHEET, "handle": "D3"}], json.loads(run.stdout))


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadDwgSolidTests(_WriterCase):
    """Solids, regions and meshes are drawn by their edges and moved, turned, scaled, mirrored, copied and deleted."""

    def wires(self, dwg):
        """{(kind, handle): (box, number of lines, layer)} of the picture the editor gets."""
        result = {}
        for line in self.dxf(dwg, "--wires").modelspace().query("LWPOLYLINE"):
            if not line.has_xdata("CBL_WIRES"):
                continue
            kind, handle, *more = [value for code, value in line.get_xdata("CBL_WIRES") if code == 1000]
            if "3D" in more:  # for pictures from the side
                continue
            xs, ys = zip(*[(p[0], p[1]) for p in line.get_points()])
            box, count, _ = result.get((kind, handle), ((math.inf, math.inf, -math.inf, -math.inf), 0, ""))
            result[(kind, handle)] = ((min(box[0], *xs), min(box[1], *ys), max(box[2], *xs), max(box[3], *ys)), count + 1, line.dxf.layer)
        return result

    def assertBox(self, box, wanted, message=None):
        for value, expected in zip(box, wanted):
            self.assertAlmostEqual(value, expected, 1, message)

    def test_every_kind_is_drawn_and_only_for_the_editor(self):
        for source in SOLIDS:
            kinds = sorted(kind for kind, _ in self.wires(source))
            self.assertEqual(kinds, ["3DSOLID", "3DSOLID", "3DSOLID", "BODY", "MESH", "POLYFACE", "POLYGONMESH", "REGION"], source.name)
            cube = next(value for (kind, _), value in self.wires(source).items() if kind == "3DSOLID")
            self.assertBox(cube[0], (0, 0, 1000, 1000))
            self.assertEqual(cube[1], 4)
            self.assertFalse([e for e in self.dxf(source).modelspace() if e.has_xdata("CBL_WIRES")])

    def test_an_unedited_save_keeps_them(self):
        for source in SOLIDS:
            self.assertEqual(self.wires(self.save(source, [])), self.wires(source), source.name)

    def test_turn_and_scale(self):
        for source in SOLIDS:
            before = self.wires(source)
            ops = [{"type": "transform", "handle": handle, "matrix": [0, 2, -2, 0, 100, 200]} for _, handle in before]
            after = self.wires(self.save(source, ops))
            for key, (box, count, _) in before.items():
                self.assertBox(after[key][0], (100 - 2 * box[3], 200 + 2 * box[0], 100 - 2 * box[1], 200 + 2 * box[2]), f"{source.name} {key}")
                self.assertEqual(after[key][1], count)

    def test_mirrored_copy_move_layer_and_delete(self):
        for source in SOLIDS:
            before = self.wires(source)
            handles = [handle for _, handle in before]
            saved = self.save(source, [{"type": "add_copy", "copyOf": h, "matrix": [-1, 0, 0, 1, 0, -20000]} for h in handles]
                              + [{"type": "move", "handle": h, "delta": [10, 20, 0], "properties": {"layer": "0"}} for h in handles])
            after = self.wires(saved)
            self.assertEqual(len(after), 2 * len(before))
            for key, (box, count, _) in before.items():
                self.assertBox(after[key][0], (box[0] + 10, box[1] + 20, box[2] + 10, box[3] + 20))
                self.assertEqual(after[key][2], "0")
            boxes = [value[0] for key, value in after.items() if key not in before]
            for box, _, _ in before.values():
                self.assertTrue(any(all(abs(a - b) < 0.1 for a, b in zip(copy, (-box[2], box[1] - 20000, -box[0], box[3] - 20000))) for copy in boxes))
            # The first save is edited and saved again.
            self.assertEqual(self.wires(self.save(saved, [{"type": "delete", "handle": h} for _, h in after])), {})

    def test_a_binary_transform_record_has_the_fields_of_acis(self):
        # Attributes, the record's number, then the numbers as one string: with one
        # more reference other programs dropped the whole solid.
        [[_, handle], *_] = [key for key in self.wires(SOLIDS[0]) if key[0] == "3DSOLID"]
        saved = self.save(SOLIDS[0], [{"type": "transform", "handle": handle, "matrix": [0, 1, -1, 0, 0, 0]}])
        self.assertEqual(len(self.wires(saved)), 8)

    def test_heights_stay(self):
        doc = self.dxf(SOLIDS[0])
        line = max(doc.modelspace().query("LINE"), key=lambda e: abs(e.dxf.end.z - e.dxf.start.z))
        self.assertGreater(abs(line.dxf.end.z - line.dxf.start.z), 1)
        start, end = line.dxf.start, line.dxf.end
        saved = self.save(SOLIDS[0], [{"type": "update", "handle": line.dxf.handle, "entity": "LINE",
                                       "start": [start.x, start.y, 0], "end": [end.x, end.y, 0], "properties": {"aci": 1}}])
        after = self.dxf(saved).entitydb[line.dxf.handle]
        self.assertEqual((after.dxf.start.z, after.dxf.end.z), (start.z, end.z))


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadDwgTiltedArcTests(_WriterCase):
    """An arc in a tilted plane stays an arc when it is copied, turned, scaled or mirrored."""

    def plan(self, arc):
        """Points of the arc seen from above."""
        return [(p.x, p.y) for p in arc.flattening(0.001)]

    def test_copy_turn_scale_and_mirror(self):
        arc = next(a for a in self.dxf(TILTED).modelspace().query("ARC") if a.dxf.layer == "ARC_TILT")
        for matrix in ([1, 0, 0, 1, 500, 0], [0, 1, -1, 0, 0, 0], [1.5, 0, 0, 1.5, 10, 20], [-1, 0, 0, 1, 0, 0]):
            a, b, c, d, e, f = matrix
            saved = self.save(TILTED, [{"type": "add_copy", "copyOf": arc.dxf.handle, "matrix": matrix}])
            copy = next(x for x in self.dxf(saved).modelspace().query("ARC") if x.dxf.layer == "ARC_TILT" and x.dxf.handle != arc.dxf.handle)
            wanted = [(a * x + c * y + e, b * x + d * y + f) for x, y in self.plan(arc)]
            got = self.plan(copy)
            for x, y in (wanted[0], wanted[-1], wanted[len(wanted) // 2]):
                self.assertLess(min(math.hypot(x - u, y - v) for u, v in got), 1.0, matrix)
