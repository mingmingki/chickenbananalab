"""What the editor writes on a solid (its part of the building, name, material ...) stays with it in the DWG."""
import base64
import json
from unittest import skipUnless

from .test_cad_dwg_sheets_solids import SOLIDS, _WriterCase
from .test_cad_dwg_text_validation import EXECUTABLE

# Letters that the code page of a Korean drawing has, some that it lacks, and what looks like a code of AutoCAD.
MEMO = "1층 남쪽 “외벽” — ② 25㎥ ₩, 100%, a^b, 🙂 \\U+AC00"


@skipUnless(EXECUTABLE is not None, "ACadSharp runtime is required")
class CadDwgSolidInfoTests(_WriterCase):
    def written(self, dwg):
        """{handle: fields} as the editor gets them."""
        found = {}
        for line in self.dxf(dwg, "--wires").modelspace().query("LWPOLYLINE"):
            if not line.has_xdata("CBL_WIRES"):
                continue
            values = [value for code, value in line.get_xdata("CBL_WIRES") if code == 1000]
            found.setdefault(values[1], None)
            if values[2:3] != ["INFO"]:
                continue
            pieces = []
            for value in values[3:]:
                if value in ("BREP", "3D"):
                    break
                self.assertLessEqual(len(value), 240)
                pieces.append(value)
            self.assertIsNone(found[values[1]], "the fields come once")
            found[values[1]] = json.loads(base64.b64decode("".join(pieces)))
        return found

    def solids(self, source):
        return [handle for handle in self.written(source)][:3]

    def test_fields_are_written_changed_copied_and_taken_away(self):
        for source in SOLIDS:
            with self.subTest(source.name):
                one, two, three = self.solids(source)
                self.assertEqual(set(self.written(source).values()), {None})
                wall = [["부재", "벽"], ["이름", "W1"], ["재료", "철근콘크리트"], ["메모", MEMO]]
                first = self.save(source, [
                    {"type": "set_properties", "handle": one, "properties": {"info": wall}},
                    {"type": "move", "handle": two, "delta": [100, 0, 0], "properties": {"info": [["이름", "C1"]]}},
                ])
                now = self.written(first)
                self.assertEqual((now[one], now[two], now[three]), (wall, [["이름", "C1"]], None))
                # Saved again without a word about them, they stay; a copy says the same, or what it is told.
                second = self.save(first, [
                    {"type": "add_copy", "copyOf": one, "matrix": [1, 0, 0, 1, 0, 9000]},
                    {"type": "add_copy", "copyOf": one, "matrix": [1, 0, 0, 1, 0, 18000], "properties": {"info": [["이름", "W2"]]}},
                    {"type": "set_properties", "handle": two, "properties": {"info": []}},
                    {"type": "transform", "handle": one, "matrix": [0, 1, -1, 0, 0, 0]},
                ])
                now, fresh = self.written(second), None
                fresh = [value for handle, value in now.items() if handle not in self.written(first)]
                self.assertEqual((now[one], now[two]), (wall, None))
                self.assertCountEqual(fresh, [wall, [["이름", "W2"]]])

    def test_long_fields_come_back_whole(self):
        handle = self.solids(SOLIDS[0])[0]
        fields = [["메모", "가나다라마바사—" * 50], ["영문", "abc-" * 100]] + [[f"항목 {i}", str(i)] for i in range(30)]
        self.assertEqual(self.written(self.save(SOLIDS[0], [{"type": "set_properties", "handle": handle, "properties": {"info": fields}}]))[handle], fields)

    def test_a_line_break_becomes_a_blank(self):
        handle = self.solids(SOLIDS[0])[0]
        saved = self.save(SOLIDS[0], [{"type": "set_properties", "handle": handle, "properties": {"info": [["메모", " 첫 줄\r\n둘째\t줄 "]]}}])
        self.assertEqual(self.written(saved)[handle], [["메모", "첫 줄  둘째 줄"]])

    def test_what_is_no_list_of_fields_is_refused(self):
        handle = self.solids(SOLIDS[0])[0]
        for info in ("벽", [["이름"]], [["", "W1"]], [["이름", 3]], [["가" * 31, "x"]], [["메모", "가" * 4001]], [[str(i), "x"] for i in range(41)]):
            self.refusal(SOLIDS[0], [{"type": "set_properties", "handle": handle, "properties": {"info": info}}])
