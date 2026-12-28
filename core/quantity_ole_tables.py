"""Tables pasted into a drawing as Excel objects (OLE2FRAME), read as the texts a person sees.

Schedules are often made in Excel and pasted into the drawing: the sheet then holds no text,
only an embedded workbook. Its cells are laid out here over the object's rectangle the way Excel
draws them (column widths, row heights, merged cells, alignment), so the ordinary schedule
readers read them like any table drawn with texts. Only the range the drawing shows
(the workbook's ``oleSize``) is read: one workbook pasted several times shows a different part
each time.

Excel 2007 and later objects keep the workbook as a zip (``Package`` stream); older ones
(BIFF ``Workbook`` streams) are not read and are counted as unread so the person can be told.
"""
import io
import math
import re
import struct
import zipfile

CFB_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")
HEADER_BYTES = 128  # 2 bytes, the four corners (12 doubles), more flags, then the compound file
FREE, END_OF_CHAIN = 0xFFFFFFFF, 0xFFFFFFFE
MAX_CELLS = 6000
MAX_PACKAGE_BYTES = 20 * 1024 * 1024
LAYER = "OLE"


class Unreadable(Exception):
    """An Excel object whose cells could not be read (old format, damaged, too large)."""


# ── compound file (the OLE container) ───────────────────────────────────────

def _streams(blob):
    """{name: bytes} of the compound file's top-level streams."""
    if blob[:8] != CFB_SIGNATURE or len(blob) < 512:
        raise ValueError("not a compound file")
    sector = 1 << struct.unpack_from("<H", blob, 30)[0]
    mini = 1 << struct.unpack_from("<H", blob, 32)[0]
    fat_sectors, dir_start = struct.unpack_from("<I", blob, 44)[0], struct.unpack_from("<I", blob, 48)[0]
    mini_cutoff, minifat_start = struct.unpack_from("<I", blob, 56)[0], struct.unpack_from("<I", blob, 60)[0]
    difat_start, difat_count = struct.unpack_from("<I", blob, 68)[0], struct.unpack_from("<I", blob, 72)[0]
    if sector not in (512, 4096) or mini != 64:
        raise ValueError("unexpected sector size")
    count = max(0, (len(blob) - sector) // sector + 1)

    def read(number):
        start = (number + 1) * sector
        if number >= count or start >= len(blob):
            raise ValueError("sector out of range")
        return blob[start:start + sector]

    difat = [s for s in struct.unpack_from("<109I", blob, 76)]
    next_difat = difat_start
    for _ in range(difat_count):
        if next_difat >= END_OF_CHAIN:
            break
        data = read(next_difat)
        entries = struct.unpack(f"<{sector // 4}I", data)
        difat += entries[:-1]
        next_difat = entries[-1]
    fat = []
    for number in [s for s in difat if s < END_OF_CHAIN][:fat_sectors]:
        fat += struct.unpack(f"<{sector // 4}I", read(number))

    def chain(start, table):
        seen, out = set(), []
        while start < END_OF_CHAIN and start < len(table):
            if start in seen:
                raise ValueError("loop in sector chain")
            seen.add(start)
            out.append(start)
            start = table[start]
        return out

    directory = b"".join(read(s) for s in chain(dir_start, fat))
    entries = []
    for offset in range(0, len(directory) - 127, 128):
        raw = directory[offset:offset + 128]
        name_len = struct.unpack_from("<H", raw, 64)[0]
        name = raw[:max(0, name_len - 2)].decode("utf-16-le", errors="replace")
        kind = raw[66]
        start = struct.unpack_from("<I", raw, 116)[0]
        size = struct.unpack_from("<Q", raw, 120)[0] & (0xFFFFFFFF if sector == 512 else 0xFFFFFFFFFFFFFFFF)
        entries.append((name, kind, start, size))
    if not entries or entries[0][1] != 5:
        raise ValueError("no root entry")
    root = entries[0]
    mini_stream = b"".join(read(s) for s in chain(root[2], fat))[:root[3]] if root[3] else b""
    minifat = []
    for number in chain(minifat_start, fat):
        minifat += struct.unpack(f"<{sector // 4}I", read(number))
    out = {}
    for name, kind, start, size in entries[1:]:
        if kind != 2 or size > MAX_PACKAGE_BYTES:
            continue
        if size < mini_cutoff:
            data = b"".join(mini_stream[s * mini:(s + 1) * mini] for s in chain(start, minifat))
        else:
            data = b"".join(read(s) for s in chain(start, fat))
        out[name] = data[:size]
    return out


# ── the workbook laid over the drawing ──────────────────────────────────────

def _corners(data):
    """(left, bottom, right, top) of the object in drawing units, or None when it is rotated."""
    values = struct.unpack_from("<12d", data, 2)
    if not all(math.isfinite(v) for v in values):
        return None
    xs, ys = values[0::3], values[1::3]
    left, right, bottom, top = min(xs), max(xs), min(ys), max(ys)
    if right - left <= 0 or top - bottom <= 0:
        return None
    upper_left, upper_right = (values[0], values[1]), (values[3], values[4])
    if abs(upper_left[1] - upper_right[1]) > 1e-6 * (right - left + top - bottom):
        return None  # rotated: not laid out here
    return left, bottom, right, top


def _cell_ref(ref):
    from openpyxl.utils.cell import range_boundaries
    return range_boundaries(ref.replace("$", ""))  # (min_col, min_row, max_col, max_row)


def _column_px(sheet, letter):
    dimension = sheet.column_dimensions.get(letter)
    if dimension is not None and dimension.hidden:
        return 0.0
    width = dimension.width if dimension is not None and dimension.width else None
    if width is None:
        width = sheet.sheet_format.defaultColWidth or (sheet.sheet_format.baseColWidth or 8) + 5 / 7
    return math.floor(((256 * width + math.floor(128 / 7)) / 256) * 7)


def _row_px(sheet, number):
    dimension = sheet.row_dimensions.get(number)
    if dimension is not None and dimension.hidden:
        return 0.0
    height = dimension.height if dimension is not None and dimension.height else None
    return (height or sheet.sheet_format.defaultRowHeight or 15) * 96 / 72


def _text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return ""
    if isinstance(value, float):
        if not math.isfinite(value):
            return ""
        value = int(value) if value.is_integer() else round(value, 4)
    return str(value).strip()


def _width(text, height):
    from .quantity_schedules import _width as schedule_width
    return schedule_width(text, height)


def _visible_range(package, sheet):
    try:
        workbook_xml = zipfile.ZipFile(io.BytesIO(package)).read("xl/workbook.xml").decode("utf-8", "replace")
    except (KeyError, zipfile.BadZipFile):
        workbook_xml = ""
    found = re.search(r'<oleSize\s+ref="([^"]+)"', workbook_xml)
    if found:
        try:
            return _cell_ref(found.group(1))
        except (ValueError, TypeError):
            pass
    return 1, 1, max(1, min(sheet.max_column, 60)), max(1, min(sheet.max_row, 300))


def cell_texts(data, handle=None):
    """Texts ({"text", "x", "y", "h", "layer", "insert"}) of one OLE2FRAME's binary data; [] when
    the object is not an Excel table. Raises Unreadable for an Excel object that cannot be read."""
    if len(data) <= HEADER_BYTES:
        return []
    start = data.find(CFB_SIGNATURE, 0, HEADER_BYTES + 64)
    if start < 0:
        return []
    try:
        streams = _streams(data[start:])
    except (ValueError, struct.error) as exc:
        raise Unreadable(str(exc)) from exc
    comp = streams.get("\x01CompObj", b"")
    if "Package" not in streams:
        if b"Excel" in comp or "Workbook" in streams or "Book" in streams:
            raise Unreadable("old Excel format")
        return []  # a picture, a document: not a table
    if b"Excel" not in comp and b"Sheet" not in comp:
        return []
    box = _corners(data)
    if box is None:
        raise Unreadable("rotated or empty frame")
    import openpyxl
    try:
        workbook = openpyxl.load_workbook(io.BytesIO(streams["Package"]), data_only=True)
    except Exception as exc:  # a damaged or unexpected package
        raise Unreadable(str(exc)[:120]) from exc
    sheet = workbook.active
    min_col, min_row, max_col, max_row = _visible_range(streams["Package"], sheet)
    if (max_col - min_col + 1) * (max_row - min_row + 1) > MAX_CELLS * 4:
        raise Unreadable("too many cells")
    from openpyxl.utils import get_column_letter
    col_px = [_column_px(sheet, get_column_letter(c)) for c in range(min_col, max_col + 1)]
    row_px = [_row_px(sheet, r) for r in range(min_row, max_row + 1)]
    total_w, total_h = sum(col_px), sum(row_px)
    if total_w <= 0 or total_h <= 0:
        return []
    left, bottom, right, top = box
    sx, sy = (right - left) / total_w, (top - bottom) / total_h
    col_edge = [0.0]
    for px in col_px:
        col_edge.append(col_edge[-1] + px)
    row_edge = [0.0]
    for px in row_px:
        row_edge.append(row_edge[-1] + px)

    merged, covered = {}, set()
    for rng in sheet.merged_cells.ranges:
        a, b, c, d = rng.min_col, rng.min_row, rng.max_col, rng.max_row
        if c < min_col or a > max_col or d < min_row or b > max_row:
            continue
        merged[(a, b)] = (max(a, min_col), max(b, min_row), min(c, max_col), min(d, max_row))
        for col in range(a, c + 1):
            for row in range(b, d + 1):
                if (col, row) != (a, b):
                    covered.add((col, row))

    from .quantity_schedules import _header_label

    texts = _carried_header(sheet, min_col, min_row, max_col, max_row, left, top, sx, sy, col_edge, handle)
    visible_cols = max_col - min_col + 1
    for row in sheet.iter_rows(min_row=min_row, max_row=max_row, min_col=min_col, max_col=max_col):
        for cell in row:
            col, number = cell.column, cell.row
            if (col, number) in covered:
                continue
            value = _text(cell.value)
            if not value:
                continue
            c0, r0, c1, r1 = merged.get((col, number), (col, number, col, number))
            if c0 > c1 or r0 > r1:
                continue
            # A data cell merged down over several rows (a mark beside its floor rows, one thickness
            # for three floor ranges) holds for each of them: it is written on every row it spans,
            # so the readers need not guess which row a centred value belongs to. Headers and wide
            # note cells stay one text in the middle, as drawn.
            lines = [line.strip() for line in value.splitlines() if line.strip()][:6]
            spread = (r1 > r0 and r1 - r0 < 40 and len(lines) == 1 and not _header_label(value)
                      and (c1 - c0 + 1) <= max(1, min(8, visible_cols // 2)))
            bands = [(r, r) for r in range(r0, r1 + 1)] if spread else [(r0, r1)]
            x0 = left + col_edge[c0 - min_col] * sx
            x1 = left + col_edge[c1 - min_col + 1] * sx
            size = (cell.font.sz if cell.font is not None and cell.font.sz else 11) * 96 / 72
            vertical = (cell.alignment.vertical if cell.alignment is not None else None) or "bottom"
            if spread:
                vertical = "center"
            for top_row, bottom_row in bands:
                y_top = top - row_edge[top_row - min_row] * sy
                y_bottom = top - row_edge[bottom_row - min_row + 1] * sy
                if x1 - x0 <= 0 or y_top - y_bottom <= 0:
                    continue
                line_h = min(size * sy, (y_top - y_bottom) / max(1, len(lines)) * 0.8)
                block_h = line_h * (1.6 * len(lines) - 0.6)
                if vertical in ("center", "distributed", "justify"):
                    first = (y_top + y_bottom) / 2 + block_h / 2 - line_h
                elif vertical == "top":
                    first = y_top - 2 * sy - line_h
                else:
                    first = y_bottom + 2 * sy + block_h - line_h
                for n, line in enumerate(lines):
                    # centred in its cell whatever the alignment: the cell is the column, and a
                    # left-aligned value in a narrow column would otherwise sit nearer the next header
                    x = (x0 + x1) / 2 - _width(line, line_h) / 2
                    texts.append({"text": line, "x": x, "y": first - n * 1.6 * line_h, "h": line_h,
                                  "layer": LAYER, "insert": handle})
                    if len(texts) >= MAX_CELLS:
                        return texts
    return texts


def _header_count(sheet, row, min_col, max_col):
    from .quantity_schedules import _header_label
    return sum(1 for col in range(min_col, max_col + 1) if _header_label(_text(sheet.cell(row=row, column=col).value)))


def _carried_header(sheet, min_col, min_row, max_col, max_row, left, top, sx, sy, col_edge, handle):
    """A long list pasted in parts (the next part on the next sheet, no header of its own): the
    workbook's header row above the shown range, written just above the object so the part
    reads as the table it is. [] when the shown range has its own header."""
    if any(_header_count(sheet, r, min_col, max_col) >= 3 for r in range(min_row, min(max_row, min_row + 40) + 1)):
        return []
    header = next((r for r in range(min_row - 1, max(0, min_row - 400), -1)
                   if _header_count(sheet, r, min_col, max_col) >= 3), None)
    if header is None:
        return []
    spans = {}
    for rng in sheet.merged_cells.ranges:
        if rng.min_row <= header <= rng.max_row and rng.max_col >= min_col and rng.min_col <= max_col:
            spans[(rng.min_col, rng.min_row)] = (max(rng.min_col, min_col), min(rng.max_col, max_col))
            for col in range(rng.min_col, rng.max_col + 1):
                if (col, header) != (rng.min_col, rng.min_row):
                    spans.setdefault((col, header), None)
    band = _row_px(sheet, header) * sy
    texts = []
    for col in range(min_col, max_col + 1):
        key = (col, header)
        if key in spans and spans[key] is None:
            continue  # inside a merged header cell
        anchor = next(((a, b) for (a, b), span in spans.items() if span and a == col and b <= header), None)
        cell = sheet.cell(row=anchor[1], column=col) if anchor else sheet.cell(row=header, column=col)
        value = _text(cell.value)
        if not value or "\n" in value:
            continue
        c0, c1 = spans.get(anchor, (col, col)) if anchor else (col, col)
        x0, x1 = left + col_edge[c0 - min_col] * sx, left + col_edge[c1 - min_col + 1] * sx
        size = (cell.font.sz if cell.font is not None and cell.font.sz else 11) * 96 / 72
        h = min(size * sy, band * 0.8)
        texts.append({"text": value, "x": (x0 + x1) / 2 - _width(value, h) / 2, "y": top + band / 2 - h / 2, "h": h,
                      "layer": LAYER, "insert": handle})
    return texts


def entity_texts(entity):
    """cell_texts of an ezdxf OLE2FRAME entity."""
    try:
        data = entity.binary_data()
    except Exception as exc:
        raise Unreadable(str(exc)[:120]) from exc
    return cell_texts(data, entity.dxf.get("handle"))
