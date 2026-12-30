import io
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase

from . import views as core_views
from .test_cad_dwg_text_validation import EXECUTABLE, _run_writer
from .test_oda_review import find_oda

# An open MLINE of three lines with a corner, a closed one of two lines, scaled by
# 300 with its corners on the upper line, and a LINE.  ezdxf DXF made a DWG by the writer (--dwg-from-dxf).
MLINES = Path(settings.BASE_DIR) / "core" / "test_fixtures" / "cad" / "mline_ac1018.dwg"
MOVE = [1.0, 0.0, 0.0, 1.0, 100.0, 50.0]
ROTATE = [0.0, 1.0, -1.0, 0.0, 1000.0, 0.0]
SCALE = [2.0, 0.0, 0.0, 2.0, 0.0, 0.0]
MIRROR = [-1.0, 0.0, 0.0, 1.0, 0.0, 0.0]


def _apply(matrix, point):
    a, b, c, d, e, f = matrix
    return (round(a * point[0] + c * point[1] + e, 4), round(b * point[0] + d * point[1] + f, 4))


def _lines(mline, matrix=(1, 0, 0, 1, 0, 0)):
    """Where each line of the MLINE goes through at each corner, and where it starts there."""
    out = []
    for vertex in mline.vertices:
        for across, *along in vertex.line_params:
            x, y = (vertex.location[i] + vertex.miter_direction[i] * across for i in (0, 1))
            out.append(_apply(matrix, (x, y)))
            out += [_apply(matrix, (x + vertex.line_direction[0] * d, y + vertex.line_direction[1] * d)) for d in along]
    return out


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadDwgMlineTests(SimpleTestCase):
    """Beams and walls drawn as one MLINE (다중선) can be moved, turned, scaled, mirrored and copied.

    The writer refused all of it, and a copy emptied the original: the library
    copied the corners into the list it had just cleared.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cbl-mline-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        meta = core_views._cbl_free_dwg_acadsharp_metadata_v1(MLINES)
        self.handles = [e["handle"] for e in meta["entities"] if e.get("space") == "modelspace" and e["type"] == "MLINE"]
        self.assertEqual(len(self.handles), 2)

    def read(self, dwg):
        import ezdxf
        return ezdxf.read(io.StringIO(core_views._cbl_free_dwg_to_dxf_text_v1(dwg)[0]))

    def save(self, ops):
        ops_path = self.tmp / "ops.json"
        ops_path.write_text(json.dumps({"ops": ops}), encoding="utf-8")
        output = self.tmp / "out.dwg"
        report = _run_writer([MLINES, output, "AC1018", ops_path])
        core_views._cbl_free_dwg_save_local_validate_v1(MLINES, output, None, ops, report)
        return self.read(MLINES).entitydb, self.read(output), output

    def check(self, matrix, before, after):
        self.assertTrue(_lines(before))
        self.assertEqual(_lines(after), _lines(before, matrix))
        self.assertEqual((after.dxf.style_name, after.dxf.justification, after.is_closed), (before.dxf.style_name, before.dxf.justification, before.is_closed))
        size = (matrix[0] ** 2 + matrix[1] ** 2) ** 0.5 * (1 if matrix[0] * matrix[3] - matrix[1] * matrix[2] > 0 else -1)
        self.assertAlmostEqual(after.dxf.scale_factor, before.dxf.scale_factor * size)
        for vertex in after.vertices:
            # The way across stays a unit vector on the left of the way on.
            (dx, dy, _), (mx, my, _) = vertex.line_direction, vertex.miter_direction
            self.assertAlmostEqual(mx * mx + my * my, 1.0)
            self.assertGreater(dx * my - dy * mx, 0)

    def test_move(self):
        before, doc, _ = self.save([{"type": "move", "handle": h, "delta": [100, 50, 0]} for h in self.handles])
        for h in self.handles:
            self.check(MOVE, before[h], doc.entitydb[h])

    def test_turn_scale_and_mirror(self):
        for matrix in (ROTATE, SCALE, MIRROR):
            before, doc, _ = self.save([{"type": "transform", "handle": h, "matrix": matrix} for h in self.handles])
            for h in self.handles:
                with self.subTest(matrix=matrix, handle=h):
                    self.check(matrix, before[h], doc.entitydb[h])

    def test_a_copy_leaves_the_original(self):
        ops = [{"type": "add_copy", "copyOf": h, "matrix": m, "clientShapeId": "c%d%d" % (i, j)}
               for i, h in enumerate(self.handles) for j, m in enumerate((MOVE, MIRROR))]
        before, doc, _ = self.save(ops)
        after = list(doc.modelspace().query("MLINE"))
        self.assertEqual(len(after), 6)
        for h in self.handles:
            self.check([1, 0, 0, 1, 0, 0], before[h], doc.entitydb[h])
        drawn = [_lines(e) for e in after]
        for h in self.handles:
            for matrix in (MOVE, MIRROR):
                self.assertIn(_lines(before[h], matrix), drawn)

    @skipUnless(find_oda(), "ODA File Converter is needed for this check")
    def test_another_reader_draws_the_same(self):
        import ezdxf
        ops = [{"type": "transform", "handle": h, "matrix": MIRROR} for h in self.handles]
        ops += [{"type": "add_copy", "copyOf": h, "matrix": ROTATE, "clientShapeId": "c%d" % i} for i, h in enumerate(self.handles)]
        _, doc, output = self.save(ops)
        source, target = self.tmp / "in", self.tmp / "dxf"
        source.mkdir(), target.mkdir()
        shutil.copy(output, source / "out.dwg")
        subprocess.run([find_oda(), str(source), str(target), "ACAD2018", "DXF", "0", "1"], capture_output=True, timeout=300)
        other = ezdxf.readfile(target / "out.dxf")
        mine = sorted(_lines(e) for e in doc.modelspace().query("MLINE"))
        self.assertEqual(len(mine), 4)
        self.assertEqual(sorted(_lines(e) for e in other.modelspace().query("MLINE")), mine)
