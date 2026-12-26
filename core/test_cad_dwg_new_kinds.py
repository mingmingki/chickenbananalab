"""Kinds the editor can draw since 2026-12-26 (HATCH, ELLIPSE, SPLINE, LEADER,
POINT) and edits of the old POLYLINE, written to DWG by the ACadSharp runtime."""
import io
import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase

from . import views as core_views
from .test_cad_dwg_text_validation import EXECUTABLE, _run_writer
from .test_oda_review import find_oda

BASE = {"layer": "0", "aci": 256}
SQUARE = [[0, 0], [1000, 0], [1000, 1000], [0, 1000]]
HOLE = [[300, 300], [700, 300], [700, 700], [300, 700]]
# ANSI31 of acadiso.pat at scale 20, as a DWG stores it (turned and scaled).
STEP = 3.175 * 20 / math.sqrt(2)
ANSI31 = {"pattern": "ANSI31", "angle": 0, "scale": 20,
          "lines": [{"angle": math.pi / 4, "base": [0, 0], "offset": [-STEP, STEP], "dashes": []}]}


def _r(point):
    return (round(point[0], 4) + 0.0, round(point[1], 4) + 0.0)


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadDwgNewKindsTests(SimpleTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cbl-new-kinds-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def start(self):
        """A drawing with one line."""
        ops, dwg = self.tmp / "create.json", self.tmp / "start.dwg"
        ops.write_text(json.dumps({"ops": [{"type": "add_line", **BASE, "start": [0, 0, 0], "end": [5000, 0, 0]}]}), encoding="utf-8")
        _run_writer(["--create", dwg, "AC1018", ops])
        return dwg

    def heavy(self, **kind):
        """A drawing with one old POLYLINE (three vertices, widths, an arc)."""
        import ezdxf

        doc = ezdxf.new("R2004")
        if kind.get("polyline3d"):
            doc.modelspace().add_polyline3d([(0, 0, 10), (100, 0, 20), (100, 50, 30)])
        else:
            attribs = {"flags": kind.get("flags", 0)}
            doc.modelspace().add_polyline2d(
                [(0, 0, 5, 5, 0.5), (100, 0, 5, 9, 0), (100, 50, 0, 0, 0)], format="xyseb", dxfattribs=attribs)
        dxf, dwg = self.tmp / "heavy.dxf", self.tmp / "heavy.dwg"
        doc.saveas(dxf)
        _run_writer(["--dwg-from-dxf", dxf, dwg])
        return dwg

    def read(self, dwg):
        import ezdxf

        return ezdxf.read(io.StringIO(core_views._cbl_free_dwg_to_dxf_text_v1(dwg)[0]))

    def save(self, source, ops):
        path, output = self.tmp / "ops.json", self.tmp / "out.dwg"
        path.write_text(json.dumps({"ops": ops}), encoding="utf-8")
        report = _run_writer([source, output, "AC1018", path])
        core_views._cbl_free_dwg_save_local_validate_v1(source, output, None, ops, report)
        return output

    def only(self, dwg, kind):
        found = list(self.read(dwg).modelspace().query(kind))
        self.assertEqual(len(found), 1, kind)
        return found[0]

    def refused(self, source, ops):
        path = self.tmp / "ops.json"
        path.write_text(json.dumps({"ops": ops}), encoding="utf-8")
        run = subprocess.run([str(EXECUTABLE), str(source), str(self.tmp / "x.dwg"), "AC1018", str(path)], capture_output=True, timeout=300)
        self.assertNotEqual(run.returncode, 0)
        return (run.stderr + run.stdout).decode("utf-8", "replace")

    # HATCH

    def test_pattern_hatch_keeps_its_lines_islands_and_arcs(self):
        op = {"type": "add_hatch", **BASE, **ANSI31, "aci": 3, "seed": [100, 100],
              "paths": [{"points": SQUARE, "bulges": [0, 0.25, 0, 0]}, {"points": HOLE}]}
        hatch = self.only(self.save(self.start(), [op]), "HATCH")
        self.assertEqual((hatch.dxf.pattern_name, hatch.dxf.solid_fill, hatch.dxf.color), ("ANSI31", 0, 3))
        self.assertAlmostEqual(hatch.dxf.pattern_scale, 20)
        self.assertAlmostEqual(hatch.dxf.pattern_angle, 0)
        self.assertEqual(len(hatch.pattern.lines), 1)
        line = hatch.pattern.lines[0]
        self.assertAlmostEqual(line.angle, 45)
        self.assertAlmostEqual(line.offset.x, -STEP, places=6)
        self.assertAlmostEqual(line.offset.y, STEP, places=6)
        self.assertEqual(len(hatch.paths.paths), 2)
        outer, island = hatch.paths.paths
        self.assertEqual([_r(v) for v in outer.vertices], [_r(p) for p in SQUARE])
        self.assertAlmostEqual(outer.vertices[1][2], 0.25)
        self.assertEqual([_r(v) for v in island.vertices], [_r(p) for p in HOLE])
        self.assertTrue(outer.path_type_flags & 1)

    def test_solid_hatch(self):
        op = {"type": "add_hatch", **BASE, "solid": True, "paths": [{"points": SQUARE}]}
        hatch = self.only(self.save(self.start(), [op]), "HATCH")
        self.assertEqual((hatch.dxf.solid_fill, hatch.dxf.pattern_name), (1, "SOLID"))

    def test_broken_hatches_are_refused(self):
        source = self.start()
        for change in ({"paths": []}, {"paths": [{"points": SQUARE[:2]}]}, {"lines": []},
                       {"lines": [{"angle": 0, "base": [0, 0], "offset": [5, 0], "dashes": []}]}, {"pattern": "A<B"}):
            self.assertIn("InvalidData", self.refused(source, [{"type": "add_hatch", **BASE, **ANSI31, "paths": [{"points": SQUARE}], **change}]))

    # ELLIPSE, SPLINE, LEADER, POINT

    def test_ellipse_spline_leader_and_point(self):
        ops = [
            {"type": "add_ellipse", **BASE, "center": [100, 200, 0], "majorAxis": [0, 50, 0], "ratio": 0.4},
            {"type": "add_spline", **BASE, "degree": 3, "controlPoints": [[0, 0], [10, 20], [30, 20], [40, 0]], "knots": [0, 0, 0, 0, 1, 1, 1, 1]},
            {"type": "add_leader", **BASE, "points": [[0, 0], [100, 100], [200, 100]], "dimensionStyle": "CBL_LEADER", "arrowSize": 30, "textHeight": 25},
            {"type": "add_point", **BASE, "point": [7, 8, 0]},
        ]
        model = self.read(self.save(self.start(), ops)).modelspace()
        ellipse = model.query("ELLIPSE")[0]
        self.assertEqual((_r(ellipse.dxf.center), _r(ellipse.dxf.major_axis), round(ellipse.dxf.ratio, 6)), ((100, 200), (0, 50), 0.4))
        self.assertAlmostEqual(ellipse.dxf.end_param, 2 * math.pi, places=6)
        spline = model.query("SPLINE")[0]
        self.assertEqual([_r(p) for p in spline.control_points], [(0, 0), (10, 20), (30, 20), (40, 0)])
        self.assertEqual(list(spline.knots), [0, 0, 0, 0, 1, 1, 1, 1])
        leader = model.query("LEADER")[0]
        self.assertEqual([_r(p) for p in leader.vertices], [(0, 0), (100, 100), (200, 100)])
        self.assertEqual((leader.dxf.dimstyle, leader.dxf.has_arrowhead), ("CBL_LEADER", 1))
        self.assertEqual(_r(model.query("POINT")[0].dxf.location), (7, 8))

    def test_broken_ellipse_and_spline_are_refused(self):
        source = self.start()
        self.refused(source, [{"type": "add_ellipse", **BASE, "center": [0, 0, 0], "majorAxis": [10, 0, 0], "ratio": 2}])
        self.refused(source, [{"type": "add_spline", **BASE, "controlPoints": [[0, 0], [1, 1], [2, 0], [3, 3]], "knots": [0, 1]}])

    # The old POLYLINE

    def test_old_polyline_moves_turns_and_scales(self):
        source = self.heavy()
        handle = self.only(source, "POLYLINE").dxf.handle
        moved = self.only(self.save(source, [{"type": "move", "handle": handle, "delta": [10, 20, 0]}]), "POLYLINE")
        self.assertEqual([_r(v.dxf.location) for v in moved.vertices], [(10, 20), (110, 20), (110, 70)])
        # Turned a quarter, twice as large, and mirrored.
        turned = self.only(self.save(source, [{"type": "transform", "handle": handle, "matrix": [0, 2, 2, 0, 0, 0]}]), "POLYLINE")
        self.assertEqual([_r(v.dxf.location) for v in turned.vertices], [(0, 0), (0, 200), (100, 200)])
        self.assertAlmostEqual(turned.vertices[0].dxf.bulge, -0.5)
        self.assertEqual([(v.dxf.start_width, v.dxf.end_width) for v in turned.vertices][:2], [(10, 10), (10, 18)])

    def test_old_polyline_takes_new_vertices_and_keeps_its_widths(self):
        source = self.heavy()
        handle = self.only(source, "POLYLINE").dxf.handle
        op = {"type": "update", "handle": handle, "entity": "POLYLINE", **BASE, "closed": True,
              "points": [[0, 0, 0], [50, -20, 0], [100, 0, 0], [100, 80, 0]], "bulges": [0, 0, 0.25, 0]}
        poly = self.only(self.save(source, [op]), "POLYLINE")
        self.assertEqual([_r(v.dxf.location) for v in poly.vertices], [(0, 0), (50, -20), (100, 0), (100, 80)])
        self.assertEqual([round(v.dxf.bulge, 6) for v in poly.vertices], [0, 0, 0.25, 0])
        self.assertEqual([(v.dxf.start_width, v.dxf.end_width) for v in poly.vertices], [(5, 5), (5, 5), (5, 9), (9, 9)])
        self.assertTrue(poly.is_closed)
        self.assertFalse(poly.dxf.flags & 32)
        shorter = self.only(self.save(source, [{**op, "points": [[0, 0, 0], [100, 50, 0]], "bulges": [0, 0], "closed": False}]), "POLYLINE")
        self.assertEqual([_r(v.dxf.location) for v in shorter.vertices], [(0, 0), (100, 50)])

    def test_curve_fit_polyline_moves_but_takes_no_new_vertices(self):
        source = self.heavy(flags=4)
        handle = self.only(source, "POLYLINE").dxf.handle
        self.save(source, [{"type": "move", "handle": handle, "delta": [1, 1, 0]}])
        self.assertIn("NotSupported", self.refused(source, [{"type": "update", "handle": handle, "entity": "POLYLINE", **BASE, "points": [[0, 0, 0], [1, 1, 0]]}]))

    def test_curve_fit_polyline_takes_a_layer(self):
        source = self.heavy(flags=4)
        handle = self.only(source, "POLYLINE").dxf.handle
        points = [[*_r(v.dxf.location), 0] for v in self.only(source, "POLYLINE").vertices]
        saved = self.save(source, [{"type": "update", "handle": handle, "entity": "POLYLINE", "layer": "0", "aci": 1, "points": points, "bulges": [0.5, 0, 0], "closed": False}])
        self.assertEqual(self.only(saved, "POLYLINE").dxf.color, 1)

    def test_lwpolyline_widths_follow_an_edit_and_a_scale(self):
        import ezdxf

        doc = ezdxf.new("R2004")
        doc.modelspace().add_lwpolyline([(0, 0, 5, 9), (100, 0, 9, 9), (100, 50, 0, 0)], format="xyse")
        dxf, dwg = self.tmp / "wide.dxf", self.tmp / "wide.dwg"
        doc.saveas(dxf)
        _run_writer(["--dwg-from-dxf", dxf, dwg])
        handle = self.only(dwg, "LWPOLYLINE").dxf.handle
        op = {"type": "update", "handle": handle, "entity": "LWPOLYLINE", **BASE, "points": [[0, 0, 0], [100, 0, 0], [100, 20, 0], [100, 50, 0]], "bulges": [0, 0, 0, 0]}
        poly = self.only(self.save(dwg, [op]), "LWPOLYLINE")
        self.assertEqual([(p[2], p[3]) for p in poly.get_points()], [(5, 9), (9, 9), (9, 9), (0, 0)])
        poly = self.only(self.save(dwg, [{"type": "transform", "handle": handle, "matrix": [2, 0, 0, 2, 0, 0]}]), "LWPOLYLINE")
        self.assertEqual([(p[2], p[3]) for p in poly.get_points()], [(10, 18), (18, 18), (0, 0)])
        wide = self.save(self.start(), [{"type": "add_lwpolyline", **BASE, "points": [[0, 0, 0], [9, 0, 0]], "width": 3}])
        self.assertEqual(self.only(wide, "LWPOLYLINE").dxf.const_width, 3)

    def test_3d_polyline_keeps_its_heights(self):
        source = self.heavy(polyline3d=True)
        handle = self.only(source, "POLYLINE").dxf.handle
        self.save(source, [{"type": "transform", "handle": handle, "matrix": [0, 1, -1, 0, 0, 0]}])
        op = {"type": "update", "handle": handle, "entity": "POLYLINE", **BASE, "points": [[0, 0, 0], [90, 0, 0], [100, 50, 0]]}
        poly = self.only(self.save(source, [op]), "POLYLINE")
        self.assertEqual([tuple(round(c, 4) for c in v.dxf.location) for v in poly.vertices], [(0, 0, 10), (90, 0, 20), (100, 50, 30)])

    # Another program reads the files

    @skipUnless(find_oda(), "ODA File Converter is required")
    def test_oda_reads_every_new_kind(self):
        import ezdxf

        ops = [
            {"type": "add_hatch", **BASE, **ANSI31, "paths": [{"points": SQUARE, "bulges": [0, 0.25, 0, 0]}, {"points": HOLE}]},
            {"type": "add_hatch", **BASE, "solid": True, "paths": [{"points": SQUARE}]},
            {"type": "add_ellipse", **BASE, "center": [100, 200, 0], "majorAxis": [0, 50, 0], "ratio": 0.4},
            {"type": "add_spline", **BASE, "degree": 3, "controlPoints": [[0, 0], [10, 20], [30, 20], [40, 0]], "knots": [0, 0, 0, 0, 1, 1, 1, 1]},
            {"type": "add_leader", **BASE, "points": [[0, 0], [100, 100], [200, 100]], "dimensionStyle": "CBL_LEADER", "arrowSize": 30, "textHeight": 25},
            {"type": "add_point", **BASE, "point": [7, 8, 0]},
        ]
        source, target = self.tmp / "in", self.tmp / "audited"
        source.mkdir()
        shutil.copy(self.save(self.start(), ops), source / "new.dwg")
        # The last argument audits the file: an object with an error is erased.
        subprocess.run([find_oda(), str(source), str(target), "ACAD2018", "DXF", "0", "1"], capture_output=True, timeout=300)
        model = ezdxf.readfile(target / "new.dxf").modelspace()
        self.assertEqual(sorted(e.dxftype() for e in model), ["ELLIPSE", "HATCH", "HATCH", "LEADER", "LINE", "POINT", "SPLINE"])
        pattern = next(h for h in model.query("HATCH") if not h.dxf.solid_fill)
        self.assertEqual((pattern.dxf.pattern_name, len(pattern.paths.paths), len(pattern.pattern.lines)), ("ANSI31", 2, 1))
