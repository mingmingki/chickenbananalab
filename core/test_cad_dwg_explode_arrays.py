"""Taking blocks and arrays apart, scaled leaders, attributes of DXF files and files that cannot be opened."""
import io
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase

from . import views as core_views
from .test_cad_dwg_text_validation import EXECUTABLE, _run_writer

try:
    import ezdxf
except ImportError:  # pragma: no cover - verification dependency only
    ezdxf = None


@skipUnless(EXECUTABLE is not None and ezdxf is not None, "ACadSharp runtime and ezdxf are required")
class CadDwgExplodeTests(SimpleTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cbl-explode-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def drawing(self, build):
        doc = ezdxf.new("R2004", setup=True)
        build(doc)
        dxf, dwg = self.tmp / "in.dxf", self.tmp / "in.dwg"
        doc.saveas(dxf)
        _run_writer(["--dwg-from-dxf", dxf, dwg])
        return dwg

    def save(self, dwg, ops):
        fields = {"ops": json.dumps({"ops": ops}), "target_version": "AC1018", "filename": "in.dwg", "delivery": "binary",
                  "original_dwg": SimpleUploadedFile("in.dwg", dwg.read_bytes(), content_type="application/acad")}
        with patch.object(core_views, "_cbl_is_free_dwg_request", return_value=True), \
                patch.object(core_views, "_cbl_free_dwg_local_find_dwgread_v1", return_value=None):
            response = core_views.cblcad_free_dwg_save_local_api(RequestFactory().post("/api/cblcad/free-dwg-save/?mode=free-dwg", fields))
        self.assertEqual(response.status_code, 200, response.content[:600].decode("utf-8", "replace"))
        out = self.tmp / "out.dwg"
        out.write_bytes(response.content)
        return ezdxf.read(io.StringIO(core_views._cbl_free_dwg_to_dxf_text_v1(out)[0]))

    def entities(self, dwg, kind, space="modelspace"):
        meta = core_views._cbl_free_dwg_acadsharp_metadata_v1(dwg)
        return [e for e in meta["entities"] if e["type"] == kind and str(e.get("space")) == space]

    def test_the_pieces_of_a_block_are_cloned_from_the_block(self):
        def build(doc):
            block = doc.blocks.new("DOOR")
            block.add_ellipse((50, 0), (40, 0), 0.5)
            block.add_text("문", height=20).set_placement((0, 30))
            doc.modelspace().add_blockref("DOOR", (1000, 500))

        dwg = self.drawing(build)
        insert = self.entities(dwg, "INSERT")[0]["handle"]
        ellipse, text = (self.entities(dwg, kind, "block:DOOR")[0]["handle"] for kind in ("ELLIPSE", "TEXTENTITY"))
        move = [1, 0, 0, 1, 1000, 500]
        saved = self.save(dwg, [
            {"type": "delete", "handle": insert, "entity": "INSERT"},
            {"type": "add_copy", "copyOf": ellipse, "inBlock": True, "entity": "ELLIPSE", "matrix": move, "clientShapeId": "a"},
            {"type": "add_copy", "copyOf": text, "inBlock": True, "entity": "TEXT", "matrix": move, "clientShapeId": "b"},
        ])
        self.assertEqual(sorted(e.dxftype() for e in saved.modelspace()), ["ELLIPSE", "TEXT"])
        self.assertEqual(tuple(saved.modelspace().query("ELLIPSE")[0].dxf.center)[:2], (1050, 500))
        self.assertEqual(saved.modelspace().query("TEXT")[0].dxf.text, "문")
        # The block itself stays in the drawing.
        self.assertEqual(len(saved.blocks.get("DOOR")), 2)

    def array(self):
        def build(doc):
            doc.blocks.new("COL").add_circle((0, 0), 100)
            doc.modelspace().add_blockref("COL", (0, 0), dxfattribs={
                "column_count": 3, "row_count": 2, "column_spacing": 6000, "row_spacing": 5000})
            doc.modelspace().add_line((0, 0), (1, 1))

        return self.drawing(build)

    def test_an_array_can_be_deleted_and_taken_apart(self):
        dwg = self.array()
        handle = self.entities(dwg, "MINSERT")[0]["handle"]
        saved = self.save(dwg, [{"type": "delete", "handle": handle, "entity": "INSERT"}])
        self.assertEqual([e.dxftype() for e in saved.modelspace()], ["LINE"])
        circle = self.entities(dwg, "CIRCLE", "block:COL")[0]["handle"]
        apart = [{"type": "add_copy", "copyOf": circle, "inBlock": True, "entity": "CIRCLE",
                  "matrix": [1, 0, 0, 1, 6000 * c, 5000 * r], "clientShapeId": "%d-%d" % (c, r)} for c in range(3) for r in range(2)]
        saved = self.save(dwg, [{"type": "delete", "handle": handle, "entity": "INSERT"}] + apart)
        self.assertEqual(sorted(tuple(e.dxf.center)[:2] for e in saved.modelspace().query("CIRCLE")),
                         sorted((6000 * c, 5000 * r) for c in range(3) for r in range(2)))

    def test_a_scaled_leader_keeps_its_arrow_in_proportion(self):
        def build(doc):
            doc.modelspace().add_leader([(0, 0), (100, 100), (200, 100)], dimstyle="EZDXF")

        dwg = self.drawing(build)
        leader = self.entities(dwg, "LEADER")[0]["handle"]
        before = ezdxf.read(io.StringIO(core_views._cbl_free_dwg_to_dxf_text_v1(dwg)[0]))
        old = before.dimstyles.get(before.modelspace().query("LEADER")[0].dxf.dimstyle).dxf.dimscale
        saved = self.save(dwg, [{"type": "transform", "handle": leader, "matrix": [3, 0, 0, 3, 0, 0]}])
        entity = saved.modelspace().query("LEADER")[0]
        self.assertEqual(tuple(entity.vertices[-1])[:2], (600, 300))
        self.assertAlmostEqual(saved.dimstyles.get(entity.dxf.dimstyle).dxf.dimscale, 3 * (old or 1))
        # The other dimensions of that style are left alone.
        self.assertAlmostEqual(saved.dimstyles.get("EZDXF").dxf.dimscale, old)

    def test_attributes_of_a_dxf_that_names_the_block_as_their_owner(self):
        doc = ezdxf.new("R2004", setup=True)
        doc.blocks.new("DOOR").add_attdef("NO", (0, 0), dxfattribs={"height": 5})
        insert = doc.modelspace().add_blockref("DOOR", (100, 0))
        insert.add_attrib("NO", "A-7", (100, 0), dxfattribs={"height": 5})
        dxf, dwg = self.tmp / "in.dxf", self.tmp / "in.dwg"
        doc.saveas(dxf)
        text = dxf.read_text(encoding="cp1252")
        owner, layout = "330\n%s\n" % insert.dxf.handle, "330\n%s\n" % doc.modelspace().layout_key
        self.assertIn(owner, text)
        dxf.write_text(text.replace(owner, layout), encoding="cp1252")
        _run_writer(["--dwg-from-dxf", dxf, dwg])
        saved = ezdxf.read(io.StringIO(core_views._cbl_free_dwg_to_dxf_text_v1(dwg)[0]))
        self.assertEqual([a.dxf.text for a in saved.modelspace().query("INSERT")[0].attribs], ["A-7"])


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadUnreadableDrawingTests(SimpleTestCase):
    """A file that cannot be opened is explained in plain words, without the converter's details."""

    def open(self, data):
        fields = {"dwg_file": SimpleUploadedFile("plan.dwg", data, content_type="application/acad")}
        with patch.object(core_views, "_cbl_is_free_dwg_request", return_value=True):
            response = core_views.cblcad_free_dwg_local_api(RequestFactory().post("/api/cblcad/free-dwg/?mode=free-dwg&format=acadsharp-dxf", fields))
        return response.status_code, json.loads(response.content)["error"]

    def test_messages(self):
        for data, words in ((b"%PDF-1.7 not a drawing" * 20, "DWG 도면 파일이 아니거나"),
                            (b"AC1009" + b"\0" * 400, "아주 오래된 DWG 형식"),
                            (b"AC1018" + b"\0" * 400, "이 도면은 열 수 없습니다")):
            with self.subTest(words):
                status, error = self.open(data)
                self.assertEqual(status, 422)
                self.assertIn(words, error)
                self.assertNotRegex(error, r"ACadSharp|Exception|\bat \w")
