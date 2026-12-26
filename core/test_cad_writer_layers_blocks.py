import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase

from . import views as core_views
from .test_cad_dwg_text_validation import EXECUTABLE, _run_writer

try:
    import ezdxf
except ImportError:  # pragma: no cover - verification dependency only
    ezdxf = None


@skipUnless(EXECUTABLE is not None and ezdxf is not None, "ACadSharp runtime and ezdxf are required")
class CadWriterLayerBlockOpsTests(SimpleTestCase):
    """rename_layer, delete_layer, create_block and standard linetypes, written and checked like a save."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cbl-writer-layers-blocks-"))
        self.original = self.tmp / "original.dwg"
        create = self.tmp / "create.json"
        create.write_text(json.dumps({"ops": [
            {"type": "create_layer", "name": "LYR", "color": 3},
            {"type": "create_layer", "name": "EMPTY", "color": 2},
            {"type": "add_line", "layer": "LYR", "start": [0, 0, 0], "end": [100, 0, 0]},
            {"type": "add_circle", "layer": "0", "center": [50, 50, 0], "radius": 10},
        ]}), encoding="utf-8")
        _run_writer(["--create", self.original, "AC1018", create])

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, ops):
        original_for_ops = core_views._cbl_free_dwg_save_local_json_v1(self.original, None)
        ops = core_views._cbl_normalize_free_dwg_ops_v1(original_for_ops, ops)
        ops_path = self.tmp / "ops.json"
        ops_path.write_text(json.dumps({"ops": ops}), encoding="utf-8")
        output = self.tmp / "saved.dwg"
        run = subprocess.run([str(EXECUTABLE), self.original, output, "AC1018", ops_path], capture_output=True, timeout=300)
        return ops, output, run

    def save(self, ops):
        ops, output, run = self.write(ops)
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8", "replace")[-800:])
        report = json.loads(run.stdout.decode("utf-8", "replace"), strict=False)
        core_views._cbl_free_dwg_save_local_validate_v1(self.original, output, None, ops, report)
        dxf = self.tmp / "saved.dxf"
        run = subprocess.run([str(EXECUTABLE), "--dxf", str(output), str(dxf)], capture_output=True, timeout=300)
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8", "replace")[-800:])
        # The writer's drawings use the Korean code page (kcs5601), a name ezdxf does not know.
        return ezdxf.readfile(str(dxf), encoding="cp949"), report

    def refused(self, ops):
        _, _, run = self.write(ops)
        self.assertNotEqual(run.returncode, 0)
        detail = (run.stderr or run.stdout).decode("utf-8", "replace")
        return core_views._cbl_free_dwg_writer_error_message_v1(detail)

    def layer_names(self, doc):
        return sorted(layer.dxf.name for layer in doc.layers)

    def test_rename_layer_keeps_its_objects_and_colour(self):
        doc, _ = self.save([{"type": "rename_layer", "name": "LYR", "newName": "벽체"}])
        self.assertIn("벽체", self.layer_names(doc))
        self.assertNotIn("LYR", self.layer_names(doc))
        self.assertEqual(doc.layers.get("벽체").color, 3)
        self.assertEqual([line.dxf.layer for line in doc.modelspace().query("LINE")], ["벽체"])

    def test_rename_layer_case_only(self):
        doc, _ = self.save([{"type": "rename_layer", "name": "LYR", "newName": "lyr"}])
        self.assertIn("lyr", self.layer_names(doc))
        self.assertEqual([line.dxf.layer for line in doc.modelspace().query("LINE")], ["lyr"])

    def test_renamed_layer_can_then_be_updated_and_a_new_layer_take_the_old_name(self):
        doc, _ = self.save([
            {"type": "rename_layer", "name": "LYR", "newName": "WALL"},
            {"type": "create_layer", "name": "LYR", "color": 5},
            {"type": "update_layer", "name": "WALL", "aci": 1},
        ])
        self.assertEqual(doc.layers.get("WALL").color, 1)
        self.assertEqual(doc.layers.get("LYR").color, 5)
        self.assertEqual([line.dxf.layer for line in doc.modelspace().query("LINE")], ["WALL"])

    def test_delete_empty_layer(self):
        doc, _ = self.save([{"type": "delete_layer", "name": "EMPTY"}])
        self.assertNotIn("EMPTY", self.layer_names(doc))
        self.assertIn("LYR", self.layer_names(doc))

    def test_delete_layer_after_its_objects_are_deleted(self):
        handle = next(item for item in core_views._cbl_free_dwg_acadsharp_metadata_v1(self.original)["entities"]
                      if item.get("type") == "LINE")["handle"]
        doc, _ = self.save([
            {"type": "delete", "handle": handle, "sourceHandle": handle, "entity": "LINE"},
            {"type": "delete_layer", "name": "LYR"},
        ])
        self.assertNotIn("LYR", self.layer_names(doc))
        self.assertEqual(len(doc.modelspace().query("LINE")), 0)

    def test_refusals(self):
        self.assertIn("레이어(LYR)를 쓰는 객체가 도면에 남아 있어", self.refused([{"type": "delete_layer", "name": "LYR"}]))
        self.assertIn("레이어 0은(는) 지울 수 없습니다", self.refused([{"type": "delete_layer", "name": "0"}]))
        self.assertIn("레이어 0은(는) 이름을 바꿀 수 없습니다", self.refused([{"type": "rename_layer", "name": "0", "newName": "A"}]))
        self.assertIn("같은 이름의 레이어(empty)가 이미 있어", self.refused([{"type": "rename_layer", "name": "LYR", "newName": "empty"}]))
        self.assertIn("레이어 이름(A/B)에 쓸 수 없는 문자가 있습니다", self.refused([{"type": "rename_layer", "name": "LYR", "newName": "A/B"}]))

    def test_a_layer_used_only_in_a_block_definition_is_not_deleted(self):
        _, output, run = self.write([{"type": "create_block", "name": "B", "entities": [
            {"type": "add_line", "layer": "EMPTY", "start": [0, 0, 0], "end": [1, 0, 0]}]}])
        self.assertEqual(run.returncode, 0)
        shutil.copy(output, self.original)
        message = self.refused([{"type": "delete_layer", "name": "EMPTY"}])
        self.assertIn("레이어(EMPTY)를 쓰는 객체가 도면에 남아 있어(블록 정의나 배치 공간 포함)", message)
        self.assertIn("원본 파일은 바뀌지 않았습니다", message)

    def test_create_block_and_insert_it(self):
        block = {"type": "create_block", "name": "BOX", "basePoint": [0, 0, 0], "entities": [
            {"type": "add_lwpolyline", "layer": "LYR", "points": [[-5, -5], [5, -5], [5, 5], [-5, 5]], "closed": True},
            {"type": "add_text", "layer": "0", "text": "문", "insert": [0, 0, 0], "height": 2.5, "rotation": 0},
        ]}
        insert = {"type": "add_insert", "entity": "INSERT", "blockName": "BOX", "layer": "0",
                  "insert": [500, 500, 0], "rotation": 0, "scale": [1, 1, 1]}
        doc, report = self.save([block, insert])
        self.assertEqual(sorted(e.dxftype() for e in doc.blocks.get("BOX")), ["LWPOLYLINE", "TEXT"])
        inserts = [(e.dxf.name, tuple(e.dxf.insert)[:2]) for e in doc.modelspace().query("INSERT")]
        self.assertEqual(inserts, [("BOX", (500.0, 500.0))])
        self.assertEqual(report["editReport"]["applied"][0], {"type": "create_block", "name": "BOX", "entities": 2, "sourceBlocks": [None, None]})

    def test_create_block_refusals(self):
        block = {"type": "create_block", "name": "BOX", "entities": [
            {"type": "add_line", "layer": "0", "start": [0, 0, 0], "end": [1, 0, 0]}]}
        _, _, run = self.write([block, dict(block)])
        self.assertIn("같은 이름의 블록(BOX)이 이미 도면에 있습니다",
                      core_views._cbl_free_dwg_writer_error_message_v1((run.stderr or run.stdout).decode("utf-8", "replace")))
        _, _, run = self.write([dict(block, entities=[{"type": "add_dimension"}])])
        self.assertNotEqual(run.returncode, 0)

    def test_standard_linetypes_are_loaded(self):
        doc, report = self.save([
            {"type": "update_layer", "name": "LYR", "linetype": "Dashed"},
            {"type": "add_line", "layer": "0", "linetype": "HiddenX2", "start": [0, 10, 0], "end": [100, 10, 0]},
            {"type": "add_line", "layer": "0", "linetype": "Dotted", "start": [0, 20, 0], "end": [100, 20, 0]},
        ])
        self.assertEqual(report["editReport"]["loadedLineTypes"], ["DASHED", "HIDDENX2", "DOT"])
        self.assertEqual(doc.layers.get("LYR").dxf.linetype, "DASHED")
        # acadiso.lin: a 12.7 dash and a 6.35 gap (the drawing is metric).
        self.assertEqual([t.value for t in doc.linetypes.get("DASHED").pattern_tags.tags if t.code == 49], [12.7, -6.35])
        self.assertEqual(sorted(line.dxf.linetype for line in doc.modelspace().query("LINE") if line.dxf.layer == "0"),
                         ["DOT", "HIDDENX2"])

    def test_unknown_linetype_is_still_refused(self):
        message = self.refused([{"type": "update_layer", "name": "LYR", "linetype": "MYLINE"}])
        self.assertIn("도면에 없는 선종류(MYLINE)", message)

    def test_a_layer_renamed_then_deleted_is_named_as_the_user_knew_it(self):
        # The editor deletes the file's LYR, which the user had renamed to WALL; the writer names LYR.
        ops = [{"type": "delete_layer", "name": "LYR", "label": "WALL"}]
        normalized, _, run = self.write(ops)
        self.assertEqual(normalized, ops)
        self.assertNotEqual(run.returncode, 0)
        detail = (run.stderr or run.stdout).decode("utf-8", "replace")
        message = core_views._cbl_free_dwg_writer_error_message_v1(detail, normalized)
        self.assertIn("레이어(WALL, 도면 파일의 원래 이름 LYR)를 쓰는 객체가 도면에 남아 있어", message)
        self.assertIn("원래 이름(LYR)으로 레이어를 다시 만들면 저장할 수 있습니다", message)
        self.assertIn("원본 파일은 바뀌지 않았습니다", message)


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadFreeDwgSaveResponseTests(SimpleTestCase):
    """A refused edit is answered 422 with its reason; every delivered save logs one success line."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cbl-free-dwg-save-response-"))
        self.original = self.tmp / "original.dwg"
        create = self.tmp / "create.json"
        create.write_text(json.dumps({"ops": [
            {"type": "create_layer", "name": "LYR", "color": 3},
            {"type": "add_line", "layer": "LYR", "start": [0, 0, 0], "end": [100, 0, 0]},
        ]}), encoding="utf-8")
        _run_writer(["--create", self.original, "AC1018", create])

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def post(self, ops, **fields):
        from unittest.mock import patch

        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import RequestFactory

        logged = []
        data = {"ops": json.dumps({"ops": ops}), "target_version": "AC1018", "filename": "plan.dwg",
                "original_dwg": SimpleUploadedFile("plan.dwg", self.original.read_bytes(), content_type="application/acad")}
        data.update(fields)
        request = RequestFactory().post("/api/cblcad/free-dwg-save/?mode=free-dwg", data)
        with patch.object(core_views, "_cbl_is_free_dwg_request", return_value=True), \
                patch.object(core_views, "_cbl_free_dwg_local_find_dwgread_v1", return_value=None), \
                patch.object(core_views, "_CBL_FREE_DWG_DOWNLOAD_ROOT_V1", self.tmp / "downloads"), \
                patch.object(core_views, "_cbl_dwg_dxf_emit_log_v1", side_effect=lambda m, *a: logged.append(m % a if a else m)):
            response = core_views.cblcad_free_dwg_save_local_api(request)
        return response, logged

    def test_a_refused_edit_is_not_a_server_error(self):
        response, logged = self.post([{"type": "delete_layer", "name": "LYR", "label": "WALL"}])
        self.assertEqual(response.status_code, 422)
        body = json.loads(response.content)
        self.assertEqual((body["ok"], body["refused"]), (False, True))
        self.assertIn("레이어(WALL, 도면 파일의 원래 이름 LYR)를 쓰는 객체가 도면에 남아 있어", body["error"])
        self.assertTrue(any("event=writer_refused" in line for line in logged), logged)

    def test_every_delivery_logs_the_success_line(self):
        for delivery, status in (("token", 200), ("", 200)):
            with self.subTest(delivery=delivery or "binary"):
                response, logged = self.post([{"type": "create_layer", "name": "NEW", "color": 1}], delivery=delivery)
                self.assertEqual(response.status_code, status, response.content[:300])
                success = [line for line in logged if "event=success" in line]
                self.assertEqual(len(success), 1, logged)
                self.assertTrue(success[0].endswith("delivery=" + (delivery or "binary")), success[0])


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadFirstDimensionDefpointsTests(SimpleTestCase):
    """A drawing without DEFPOINTS gets it with its first dimension (as in AutoCAD); the save check allows that layer only."""

    DIMENSION = {"type": "add_dimension", "dimensionKind": "linear", "layer": "0",
                 "firstPoint": [0, 0, 0], "secondPoint": [2000, 0, 0], "definitionPoint": [2000, -500, 0],
                 "textPosition": [1000, -500, 0], "rotation": 0, "measurement": 2000, "overrideText": "",
                 "dimensionStyle": "CBL_DIMSTYLE", "lineColor": 7, "extensionColor": 7, "textColor": 3,
                 "textHeight": 250, "arrowSize": 137.5, "textStyle": "STANDARD", "clientShapeId": "cbl-shape-1"}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cbl-first-dimension-"))
        self.original = self.tmp / "original.dwg"
        create = self.tmp / "create.json"
        create.write_text(json.dumps({"ops": [
            {"type": "create_layer", "name": "LYR", "color": 3},
            {"type": "add_line", "layer": "LYR", "start": [0, 0, 0], "end": [100, 0, 0]},
        ]}), encoding="utf-8")
        _run_writer(["--create", self.original, "AC1018", create])

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def layer_names(self, path):
        return {str(layer.get("name", "")).casefold()
                for layer in core_views._cbl_free_dwg_acadsharp_metadata_v1(path).get("layers", [])}

    def write(self, source, ops, output_name):
        ops = core_views._cbl_normalize_free_dwg_ops_v1(core_views._cbl_free_dwg_save_local_json_v1(source, None), ops)
        ops_path = self.tmp / (output_name + ".json")
        ops_path.write_text(json.dumps({"ops": ops}), encoding="utf-8")
        output = self.tmp / (output_name + ".dwg")
        report = _run_writer([source, output, "AC1018", ops_path])
        return ops, output, report

    def test_the_first_dimension_saves_and_adds_defpoints(self):
        self.assertNotIn("defpoints", self.layer_names(self.original))
        ops, output, report = self.write(self.original, [dict(self.DIMENSION)], "first")
        core_views._cbl_free_dwg_save_local_validate_v1(self.original, output, None, ops, report)
        self.assertIn("defpoints", self.layer_names(output))
        # A second dimension in the saved drawing adds no layer.
        ops, second, report = self.write(output, [dict(self.DIMENSION, clientShapeId="cbl-shape-2")], "second")
        core_views._cbl_free_dwg_save_local_validate_v1(output, second, None, ops, report)
        self.assertEqual(self.layer_names(second), self.layer_names(output))

    def test_a_save_without_a_dimension_may_not_add_defpoints(self):
        _, output, report = self.write(self.original, [dict(self.DIMENSION)], "first")
        line = [{"type": "add_line", "layer": "0", "start": [0, 10, 0], "end": [100, 10, 0], "clientShapeId": "cbl-shape-9"}]
        # Refused (by the structure check before the layer check gets there).
        with self.assertRaisesRegex((RuntimeError, ValueError), "저장 검증 실패"):
            core_views._cbl_free_dwg_save_local_validate_v1(self.original, output, None, line, report)
