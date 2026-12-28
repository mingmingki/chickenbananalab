"""Schedules pasted into a drawing as Excel objects (quantity_ole_tables) and the header-table
reading fixes they needed (quantity_schedules)."""
import io
import re
import struct
import zipfile

import openpyxl
from django.test import SimpleTestCase

from core import quantity_feedback as qf
from core import quantity_ole_tables as qo
from core import quantity_schedules as qs

FREE, END, FATSECT = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD


def _compound_file(streams):
    """A version-3 compound file holding ``streams`` ({name: bytes}, each 4096 bytes or more, so
    no mini stream is needed)."""
    sector = 512
    body, fat, entries = [], [FATSECT, END], []
    next_sector = 2
    for name, data in streams.items():
        assert len(data) >= 4096
        count = (len(data) + sector - 1) // sector
        entries.append((name, next_sector, len(data)))
        fat += [next_sector + i + 1 for i in range(count - 1)] + [END]
        body.append(data + b"\0" * (count * sector - len(data)))
        next_sector += count
    assert len(fat) <= 128
    fat += [FREE] * (128 - len(fat))

    def entry(name, kind, start, size, child=FREE, right=FREE):
        raw = (name + "\0").encode("utf-16-le")
        return (raw.ljust(64, b"\0") + struct.pack("<HBB", len(raw), kind, 1) + struct.pack("<III", FREE, right, child)
                + b"\0" * 16 + b"\0" * 4 + b"\0" * 16 + struct.pack("<IQ", start, size))

    directory = entry("Root Entry", 5, END, 0, child=1)
    for n, (name, start, size) in enumerate(entries):
        directory += entry(name, 2, start, size, right=n + 2 if n + 1 < len(entries) else FREE)
    directory = directory.ljust(sector, b"\0")
    header = (bytes.fromhex("d0cf11e0a1b11ae1") + b"\0" * 16 + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6)
              + b"\0" * 6 + struct.pack("<IIIIIIIIII", 0, 1, 1, 0, 4096, END, 0, END, 0, 0))
    header += struct.pack("<108I", *([FREE] * 108))
    assert len(header) == 512
    return header + struct.pack("<128I", *fat) + directory + b"".join(body)


def _ole(workbook, ole_size, corners=(0.0, 1000.0, 2000.0, 0.0), comp=b"Microsoft Excel ExcelML12 Excel.Sheet.12"):
    """OLE2FRAME binary data of ``workbook`` shown over ``corners`` (left, top, right, bottom)."""
    buffer = io.BytesIO()
    workbook.save(buffer)
    package = buffer.getvalue()
    if ole_size:
        source = zipfile.ZipFile(io.BytesIO(package))
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
            for info in source.infolist():
                data = source.read(info.filename)
                if info.filename == "xl/workbook.xml":
                    data = re.sub(rb"(<calcPr[^>]*/>)", rb'\1<oleSize ref="' + ole_size.encode() + b'"/>', data)
                    if b"oleSize" not in data:
                        data = data.replace(b"</workbook>", b'<oleSize ref="' + ole_size.encode() + b'"/></workbook>')
                target.writestr(info, data)
        package = out.getvalue()
    package = package.ljust(4096, b"\0") if len(package) < 4096 else package
    left, top, right, bottom = corners
    head = b"\x80\x55" + struct.pack("<12d", left, top, 0, right, top, 0, right, bottom, 0, left, bottom, 0)
    cfb = _compound_file({"\x01CompObj": comp.ljust(4096, b"\0"), "Package": package})
    head = head.ljust(124, b"\0") + struct.pack("<I", len(cfb))
    return head + cfb


def _wall_list(first_row=1, header=True, marks=(("W1", (("2F ~ 15F", "D10 @300", "D10 @300"), ("1F", "D13 @200", "D10 @250")), 220),
                                                  ("W2", (("1F ~ 15F", "D10 @450", "D10 @350"), ("B1F", "D13 @150", "D10 @220")), 200))):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    row = first_row
    if header:
        for col, label in zip("ABCDE", ("WALL", "층", "두께", "수직철근", "수평철근")):
            sheet[f"{col}{row}"] = label
        row += 1
    for mark, levels, thickness in marks:
        start = row
        for level, vertical, horizontal in levels:
            sheet[f"B{row}"], sheet[f"D{row}"], sheet[f"E{row}"] = level, vertical, horizontal
            row += 1
        sheet[f"A{start}"], sheet[f"C{start}"] = mark, thickness
        for col in "AC":
            sheet.merge_cells(f"{col}{start}:{col}{row - 1}")
            sheet[f"{col}{start}"].alignment = openpyxl.styles.Alignment(horizontal="center", vertical="center")
        row += 1  # an empty row between walls
    return workbook, row - 1


class OleLayoutTests(SimpleTestCase):
    def test_a_pasted_wall_list_reads_like_a_drawn_one(self):
        workbook, last = _wall_list()
        texts = qo.cell_texts(_ole(workbook, f"A1:E{last}"), handle="AB")
        self.assertTrue(texts)
        self.assertTrue(all(t["layer"] == "OLE" and t["insert"] == "AB" for t in texts))
        self.assertTrue(all(0 <= t["x"] <= 2000 and 0 <= t["y"] <= 1000 for t in texts))
        tables = {t["mark"]: t for t in qs.read_tables(texts)}
        self.assertEqual(set(tables), {"W1", "W2"})
        w1 = tables["W1"]
        self.assertEqual(w1["category"], "walls")
        self.assertEqual([r["levels_text"] for r in w1["rows"]], ["2F ~ 15F", "1F"])
        # the thickness merged over both floor rows holds for each of them
        self.assertEqual([r["values"].get("thickness") for r in w1["rows"]], ["220", "220"])
        self.assertEqual(w1["rows"][1]["values"]["vertical_bar"], "D13 @200")
        self.assertEqual(tables["W2"]["rows"][1]["levels"], ["B1"])

    def test_only_the_range_the_drawing_shows_is_read(self):
        workbook, last = _wall_list()
        texts = qo.cell_texts(_ole(workbook, "A1:E3"))
        self.assertIn("W1", {t["text"] for t in texts})
        self.assertNotIn("W2", {t["text"] for t in texts})

    def test_a_part_shown_without_its_header_takes_the_workbook_header(self):
        workbook, last = _wall_list()
        # the second wall only: rows 5-6 (row 1 header, W1 rows 2-3, empty row 4)
        texts = qo.cell_texts(_ole(workbook, f"A5:E{last}", corners=(0.0, 1000.0, 2000.0, 500.0)))
        header = [t for t in texts if t["text"] == "WALL"]
        self.assertEqual(len(header), 1)
        self.assertGreater(header[0]["y"], 1000.0)  # written just above the object
        tables = {t["mark"]: t for t in qs.read_tables(texts)}
        self.assertEqual(set(tables), {"W2"})
        self.assertEqual(tables["W2"]["rows"][0]["values"]["horizontal_bar"], "D10 @350")

    def test_pictures_and_documents_are_not_tables(self):
        workbook, _last = _wall_list()
        self.assertEqual(qo.cell_texts(_ole(workbook, "A1:E3", comp=b"Paintbrush Picture")), [])
        self.assertEqual(qo.cell_texts(b"\x80\x55" + b"\0" * 200), [])

    def test_an_old_excel_object_is_unreadable_not_silent(self):
        data = b"\x80\x55" + struct.pack("<12d", 0, 10, 0, 10, 10, 0, 10, 0, 0, 0, 0, 0)
        data = data.ljust(128, b"\0") + _compound_file({"\x01CompObj": b"Microsoft Excel 97-2003 Biff8".ljust(4096, b"\0"),
                                                         "Workbook": b"\0" * 4096})
        with self.assertRaises(qo.Unreadable):
            qo.cell_texts(data)

    def test_a_damaged_container_is_unreadable(self):
        workbook, _last = _wall_list()
        data = bytearray(_ole(workbook, "A1:E3"))
        data[128 + 48:128 + 52] = struct.pack("<I", 9999)  # the directory points past the end
        with self.assertRaises(qo.Unreadable):
            qo.cell_texts(bytes(data))


def _text(value, x, y, h=10.0):
    return {"text": value, "x": x, "y": y, "h": h}


def _header(x, y):
    return [_text(label, x + i * 100, y) for i, label in enumerate(("WALL", "층", "두께", "수직철근", "수평철근"))]


def _row(x, y, mark, level, thk="200", v="D10 @300", h="D10 @300"):
    return [_text(value, x + i * 100, y) for i, value in enumerate((mark, level, thk, v, h)) if value]


class HeaderTableFixTests(SimpleTestCase):
    def test_a_header_beside_another_tables_rows_is_still_read(self):
        # table A at x=0 is read first; table B's header row shares its height with A's rows
        texts = _header(0, 1000) + _row(0, 960, "A1", "1F") + _row(0, 920, "A2", "2F")
        texts += _header(1000, 960) + _row(1000, 920, "B1", "1F") + _row(1000, 880, "B2", "1F")
        marks = {t["mark"] for t in qs.read_tables(texts)}
        self.assertEqual(marks, {"A1", "A2", "B1", "B2"})

    def test_rows_of_a_table_beside_do_not_end_a_table_before_its_first_row(self):
        texts = _header(0, 1000) + _row(700, 975, "X9", "3F")  # a neighbour's row right under the header
        texts += _row(0, 950, "W1", "1F") + _row(0, 920, "W2", "2F")
        marks = {t["mark"] for t in qs.read_tables(texts)}
        self.assertIn("W1", marks)
        self.assertIn("W2", marks)

    def test_a_drawing_caption_number_is_no_floor_above_a_copied_list(self):
        texts = _header(0, 1000) + _row(0, 960, "W1", "1F") + _row(0, 930, "W2", "2F")
        # a copy of the list beside the header, a caption "1" over it
        texts += [_text("1", 700, 1080)] + _row(600, 1040, "W3", "1F") + _row(600, 1010, "W4", "2F")
        marks = {t["mark"] for t in qs.read_tables(texts)}
        self.assertTrue({"W3", "W4"} <= marks, marks)


class OleFeedbackTests(SimpleTestCase):
    def test_unread_excel_tables_are_told(self):
        items = qf.reading_items({"ole_unread": [{"name": "S-401 일람표.dwg", "count": 2}]}, {})
        found = [i for i in items if i["id"] == "read:ole_tables"]
        self.assertEqual(len(found), 1)
        self.assertIn("2개", found[0]["title"])
        self.assertIn("EXPLODE", found[0]["action"])
