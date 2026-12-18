"""건설실무 양식 파일 만들기: core/worksite_forms.py 레이아웃 → PDF · 한글(HWP/HWPX) · Word · 미리보기.

사이트 서버에서는 돌리지 않는다. 만든 파일은 core/form_files/ 에 넣어 함께 올린다.

준비 (임시 가상환경):
    python3 -m venv /tmp/formgen-venv
    /tmp/formgen-venv/bin/pip install python-hwpx python-docx playwright
    # 글꼴: Noto Sans KR (SIL OFL) — PDF·미리보기에만 쓴다
    curl -L -o /tmp/NotoSansKR.ttf "https://github.com/google/fonts/raw/main/ofl/notosanskr/NotoSansKR%5Bwght%5D.ttf"

실행:
    /tmp/formgen-venv/bin/python tools/worksite_forms/build_forms.py \
        --font /tmp/NotoSansKR.ttf --chrome "<Chromium 실행 파일>" [--only daily-report]
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "core" / "form_files"

spec = importlib.util.spec_from_file_location("worksite_forms", ROOT / "core" / "worksite_forms.py")
wf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wf)

MARGIN = 12  # mm
INFO_H = 8.5
HEAD_H = 7.5
ROW_H = 7.5
TITLE_GAP = 6.5  # 블록 제목 줄
BLOCK_GAP = 3
APPROVAL_LABEL_H = 7
APPROVAL_SIGN_H = 15
SIGNER_W = 21
APPROVAL_TAG_W = 8
FOOTER_TEXT = "AB치킨D 건설실무 양식 · abchickend.com"
MINT = "E6F4F1"
LINE = "6B7280"


def page_size(form):
    return (297, 210) if form["orientation"] == "landscape" else (210, 297)


def content_width(form):
    return page_size(form)[0] - 2 * MARGIN


def spaced_title(title):
    plain = title.replace(" ", "")
    if len(plain) <= 5 and re.fullmatch(r"[가-힣]+", plain):
        return " ".join(plain)
    return title


def grid_rows(block):
    rows = block["rows"]
    if isinstance(rows, int):
        return [""] * rows
    return [f"{index}. {text}" for index, text in enumerate(rows, 1)]


def estimate_height(form):
    """레이아웃 높이(mm) 어림값 — 한 장을 넘지 않게 맞추는 데 쓴다."""
    total = (APPROVAL_LABEL_H + APPROVAL_SIGN_H) if form.get("approval") else 16
    total += BLOCK_GAP
    for kind, data in form["blocks"]:
        if kind == "info":
            total += INFO_H * len(data)
        elif kind == "grid":
            total += TITLE_GAP + HEAD_H + data.get("row_h", ROW_H) * len(grid_rows(data))
        elif kind == "box":
            total += TITLE_GAP + data["height"]
        elif kind == "note":
            total += 5
        total += BLOCK_GAP
    return total + 6  # 바닥 글


def info_layout(form):
    """정보 표: 이름 | 값 | 이름 | 값 (4칸) 비율."""
    return [1.15, 2.6, 1.15, 2.6]


# ---------------------------------------------------------------- HTML / PDF

CSS = """
@font-face { font-family: "Noto Sans KR"; src: url("FONT_URL"); font-weight: 100 900; }
@page { size: A4 ORIENT; margin: MARGINmm; }
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body { font-family: "Noto Sans KR", sans-serif; color: #111827; font-size: 9.5pt; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.sheet { width: WIDTHmm; }
table { width: 100%; border-collapse: collapse; table-layout: fixed; }
td, th { border: 0.6pt solid #4b5563; padding: 0 2mm; vertical-align: middle; font-weight: 400; overflow: hidden; }
th { background: #E6F4F1; font-weight: 700; text-align: center; }
.head td.title { border: 0.6pt solid #4b5563; text-align: center; }
.head .title b { display: block; font-size: 19pt; font-weight: 800; letter-spacing: .02em; }
.head .title small { display: block; margin-top: 1mm; font-size: 9.5pt; color: #374151; }
.head .tag { background: #E6F4F1; text-align: center; font-weight: 700; padding: 0; line-height: 1.5; }
.plain-title { text-align: center; padding: 3mm 0 1mm; }
.plain-title b { font-size: 19pt; font-weight: 800; }
.plain-title small { display: block; font-size: 9.5pt; color: #374151; }
.gap { height: BLOCK_GAPmm; }
.btitle { height: TITLE_GAPmm; display: flex; align-items: flex-end; padding-bottom: 1mm; font-weight: 700; font-size: 10pt; }
.btitle::before { content: ""; display: inline-block; width: 2.2mm; height: 2.2mm; background: #16a394; margin: 0 1.6mm 0.9mm 0; }
td.fill { color: #374151; white-space: pre; }
td.item { text-align: left; }
.note { font-size: 8.5pt; color: #374151; padding-top: 1mm; }
.foot { margin-top: 2mm; text-align: right; font-size: 7.5pt; color: #9ca3af; }
"""


def html_document(form, font_url):
    width = content_width(form)
    css = (
        CSS.replace("FONT_URL", font_url)
        .replace("ORIENT", form["orientation"])
        .replace("MARGIN", str(MARGIN))
        .replace("WIDTH", str(width))
        .replace("BLOCK_GAP", str(BLOCK_GAP))
        .replace("TITLE_GAP", str(TITLE_GAP))
    )
    e = html.escape
    parts = [f"<!doctype html><html lang='ko'><head><meta charset='utf-8'><style>{css}</style></head><body><div class='sheet'>"]

    title = e(spaced_title(form["title"]))
    sub = f"<small>{e(form['subtitle'])}</small>" if form.get("subtitle") else ""
    approval = form.get("approval")
    if approval:
        title_w = width - APPROVAL_TAG_W - SIGNER_W * len(approval)
        cols = "".join(f"<col style='width:{w}mm'>" for w in [title_w, APPROVAL_TAG_W] + [SIGNER_W] * len(approval))
        labels = "".join(f"<th style='height:{APPROVAL_LABEL_H}mm'>{e(name)}</th>" for name in approval)
        signs = "".join(f"<td style='height:{APPROVAL_SIGN_H}mm'></td>" for _ in approval)
        parts.append(
            f"<table class='head'><colgroup>{cols}</colgroup>"
            f"<tr><td class='title' rowspan='2'><b>{title}</b>{sub}</td><td class='tag' rowspan='2'>결<br>재</td>{labels}</tr>"
            f"<tr>{signs}</tr></table>"
        )
    else:
        parts.append(f"<div class='plain-title'><b>{title}</b>{sub}</div>")
    parts.append("<div class='gap'></div>")

    ratios = info_layout(form)
    total = sum(ratios)
    for kind, data in form["blocks"]:
        if kind == "info":
            cols = "".join(f"<col style='width:{r / total * 100:.3f}%'>" for r in ratios)
            rows = []
            for row in data:
                cells = []
                if len(row) == 1:
                    label, value = row[0]
                    cells.append(f"<th>{e(label)}</th><td class='fill' colspan='3'>{e(value)}</td>")
                else:
                    for label, value in row:
                        cells.append(f"<th>{e(label)}</th><td class='fill'>{e(value)}</td>")
                rows.append(f"<tr style='height:{INFO_H}mm'>{''.join(cells)}</tr>")
            parts.append(f"<table><colgroup>{cols}</colgroup>{''.join(rows)}</table>")
        elif kind == "grid":
            parts.append(f"<div class='btitle'>{e(data['title'])}</div>")
            weights = [w for _, w in data["cols"]]
            wsum = sum(weights)
            cols = "".join(f"<col style='width:{w / wsum * 100:.3f}%'>" for w in weights)
            head = "".join(f"<th>{e(name)}</th>" for name, _ in data["cols"])
            row_h = data.get("row_h", ROW_H)
            body = []
            for first in grid_rows(data):
                first_cell = f"<td class='item'>{e(first)}</td>" if first else "<td></td>"
                body.append(f"<tr style='height:{row_h}mm'>{first_cell}{'<td></td>' * (len(weights) - 1)}</tr>")
            parts.append(f"<table><colgroup>{cols}</colgroup><tr style='height:{HEAD_H}mm'>{head}</tr>{''.join(body)}</table>")
        elif kind == "box":
            parts.append(f"<div class='btitle'>{e(data['title'])}</div>")
            parts.append(f"<table><tr><td style='height:{data['height']}mm'></td></tr></table>")
        elif kind == "note":
            parts.append(f"<div class='note'>{e(data)}</div>")
        parts.append("<div class='gap'></div>")
    parts.append(f"<div class='foot'>{e(FOOTER_TEXT)}</div></div></body></html>")
    return "".join(parts)


def build_pdf_and_previews(forms, font_path, chrome, work):
    from playwright.sync_api import sync_playwright

    font_url = Path(font_path).resolve().as_uri()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome) if chrome else p.chromium.launch()
        for form in forms:
            html_path = work / f"{form['slug']}.html"
            html_path.write_text(html_document(form, font_url), encoding="utf-8")
            pw, ph = page_size(form)
            px_w, px_h = round(pw / 25.4 * 96), round(ph / 25.4 * 96)
            page = browser.new_page(viewport={"width": px_w, "height": px_h}, device_scale_factor=1.25)
            page.goto(html_path.as_uri())
            page.evaluate("document.fonts.ready")
            sheet_mm = page.evaluate("document.querySelector('.sheet').getBoundingClientRect().height") * 25.4 / 96
            pdf_path = OUT / wf.stored_name(form["slug"], "pdf")
            page.pdf(path=str(pdf_path), width=f"{pw}mm", height=f"{ph}mm", print_background=True, prefer_css_page_size=True)
            # 미리보기: 종이 한 장 모습 (여백 포함)
            page.add_style_tag(content=f"body {{ padding: {MARGIN}mm; background: #fff; }}")
            page.screenshot(path=str(OUT / f"{form['slug']}.jpg"), type="jpeg", quality=80, full_page=False)
            page.close()
            pages = len(re.findall(rb"/Type\s*/Page[^s]", pdf_path.read_bytes()))
            flag = "" if pages == 1 else "  ← 한 장을 넘음"
            print(f"pdf  {form['slug']}: {pdf_path.stat().st_size // 1024} KB, {pages}쪽, 높이 {sheet_mm:.0f}mm{flag}")
        browser.close()


# ---------------------------------------------------------------- Word

def build_docx(form):
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    doc = Document()
    section = doc.sections[0]
    pw, ph = page_size(form)
    section.orientation = WD_ORIENT.LANDSCAPE if form["orientation"] == "landscape" else WD_ORIENT.PORTRAIT
    section.page_width, section.page_height = Mm(pw), Mm(ph)
    section.left_margin = section.right_margin = Mm(MARGIN)
    section.top_margin = section.bottom_margin = Mm(MARGIN)
    section.header_distance = section.footer_distance = Mm(6)

    normal = doc.styles["Normal"]
    normal.font.name = "맑은 고딕"
    normal.font.size = Pt(9.5)
    rpr = normal.element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.append(fonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        fonts.set(qn(attr), "맑은 고딕")
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = 1.0

    width = content_width(form)

    def shade(cell, color=MINT):
        tc_pr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), color)
        tc_pr.insert_element_before(
            shd, "w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText", "w:vAlign",
            "w:hideMark", "w:headers", "w:cellIns", "w:cellDel", "w:cellMerge", "w:tcPrChange",
        )

    def set_text(cell, text, *, bold=False, size=None, align="left", color=None):
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        para = cell.paragraphs[0]
        para.alignment = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER}[align]
        if text:
            run = para.add_run(text)
            run.bold = bold
            if size:
                run.font.size = Pt(size)
            if color:
                run.font.color.rgb = RGBColor.from_string(color)
        return para

    def new_table(rows, widths_mm):
        table = doc.add_table(rows=rows, cols=len(widths_mm))
        table.style = doc.styles["Table Grid"]
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        tbl_pr = table._tbl.tblPr
        tbl_w = tbl_pr.find(qn("w:tblW"))
        if tbl_w is None:
            tbl_w = OxmlElement("w:tblW")
            tbl_pr.append(tbl_w)
        tbl_w.set(qn("w:type"), "dxa")
        tbl_w.set(qn("w:w"), str(int(sum(widths_mm) / 25.4 * 1440)))
        borders = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            line = OxmlElement(f"w:{edge}")
            line.set(qn("w:val"), "single")
            line.set(qn("w:sz"), "4")
            line.set(qn("w:space"), "0")
            line.set(qn("w:color"), "4B5563")
            borders.append(line)
        tail = ("w:tblCellMar", "w:tblLook", "w:tblCaption", "w:tblDescription", "w:tblPrChange")
        tbl_pr.insert_element_before(borders, "w:shd", "w:tblLayout", *tail)  # autofit=False가 고정 배치를 넣는다
        grid = table._tbl.tblGrid
        for gc, w in zip(grid.findall(qn("w:gridCol")), widths_mm):
            gc.set(qn("w:w"), str(int(w / 25.4 * 1440)))
        for row in table.rows:
            for cell, w in zip(row.cells, widths_mm):
                cell.width = Mm(w)
        return table

    def row_height(row, mm):
        row.height = Mm(mm)
        row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST

    def gap(mm=BLOCK_GAP):
        para = doc.add_paragraph()
        para.paragraph_format.line_spacing = Pt(mm * 2.83)
        return para

    def block_title(text):
        para = doc.add_paragraph()
        para.paragraph_format.space_before = Pt(4)
        para.paragraph_format.space_after = Pt(2)
        mark = para.add_run("■ ")
        mark.font.color.rgb = RGBColor.from_string("16A394")
        mark.font.size = Pt(9)
        run = para.add_run(text)
        run.bold = True
        run.font.size = Pt(10)

    # 제목 + 결재
    title = spaced_title(form["title"])
    approval = form.get("approval")
    first_para = doc.paragraphs[0] if doc.paragraphs else None
    if approval:
        title_w = width - APPROVAL_TAG_W - SIGNER_W * len(approval)
        table = new_table(2, [title_w, APPROVAL_TAG_W] + [SIGNER_W] * len(approval))
        row_height(table.rows[0], APPROVAL_LABEL_H)
        row_height(table.rows[1], APPROVAL_SIGN_H)
        title_cell = table.cell(0, 0).merge(table.cell(1, 0))
        para = set_text(title_cell, title, bold=True, size=19, align="center")
        if form.get("subtitle"):
            sub = title_cell.add_paragraph()
            sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = sub.add_run(form["subtitle"])
            r.font.size = Pt(9.5)
        tag = table.cell(0, 1).merge(table.cell(1, 1))
        set_text(tag, "결\n재", bold=True, align="center")
        shade(tag)
        for i, name in enumerate(approval):
            cell = table.cell(0, 2 + i)
            set_text(cell, name, bold=True, align="center", size=9)
            shade(cell)
    else:
        para = doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = para.add_run(title)
        r.bold = True
        r.font.size = Pt(19)
        if form.get("subtitle"):
            sub = doc.add_paragraph()
            sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
            sub.add_run(form["subtitle"]).font.size = Pt(9.5)
    if first_para is not None and not first_para.text and first_para._p.getparent() is not None:
        first_para._p.getparent().remove(first_para._p)

    ratios = info_layout(form)
    total = sum(ratios)
    for kind, data in form["blocks"]:
        if kind == "info":
            gap(1.5)
            widths = [width * r / total for r in ratios]
            table = new_table(len(data), widths)
            for r_i, row in enumerate(data):
                row_height(table.rows[r_i], INFO_H)
                if len(row) == 1:
                    label, value = row[0]
                    cell = table.cell(r_i, 0)
                    set_text(cell, label, bold=True, align="center")
                    shade(cell)
                    merged = table.cell(r_i, 1).merge(table.cell(r_i, 3))
                    set_text(merged, value, color="374151")
                else:
                    for p_i, (label, value) in enumerate(row):
                        cell = table.cell(r_i, p_i * 2)
                        set_text(cell, label, bold=True, align="center")
                        shade(cell)
                        set_text(table.cell(r_i, p_i * 2 + 1), value, color="374151")
        elif kind == "grid":
            block_title(data["title"])
            weights = [w for _, w in data["cols"]]
            wsum = sum(weights)
            rows = grid_rows(data)
            table = new_table(1 + len(rows), [width * w / wsum for w in weights])
            row_height(table.rows[0], HEAD_H)
            for c_i, (name, _) in enumerate(data["cols"]):
                cell = table.cell(0, c_i)
                set_text(cell, name, bold=True, align="center")
                shade(cell)
            for r_i, first in enumerate(rows, 1):
                row_height(table.rows[r_i], data.get("row_h", ROW_H))
                set_text(table.cell(r_i, 0), first)
                for c_i in range(1, len(weights)):
                    table.cell(r_i, c_i).vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        elif kind == "box":
            block_title(data["title"])
            table = new_table(1, [width])
            row_height(table.rows[0], data["height"])
        elif kind == "note":
            para = doc.add_paragraph()
            para.paragraph_format.space_before = Pt(2)
            run = para.add_run(data)
            run.font.size = Pt(8.5)
            run.font.color.rgb = RGBColor.from_string("374151")

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = footer.add_run(FOOTER_TEXT)
    run.font.size = Pt(7.5)
    run.font.color.rgb = RGBColor.from_string("9CA3AF")

    props = doc.core_properties
    props.title = form["title"]
    props.author = "AB치킨D"
    props.comments = "abchickend.com 건설실무 양식"
    path = OUT / wf.stored_name(form["slug"], "docx")
    doc.save(path)
    print(f"docx {form['slug']}: {path.stat().st_size // 1024} KB")


# ---------------------------------------------------------------- 한글 (HWPX → HWP)

HWP_FONT = "함초롬돋움"


def mm_to_hwp(mm):
    return int(round(mm / 25.4 * 7200))


def build_hwp(form):
    from datetime import datetime, timezone

    from hwpx import HwpxDocument

    doc = HwpxDocument.new(inherit_style=False, seed=7, now=datetime(2026, 12, 18, tzinfo=timezone.utc))
    doc.page.setup(
        paper_size="A4",
        orientation=form["orientation"],
        margin_left_mm=MARGIN, margin_right_mm=MARGIN,
        margin_top_mm=MARGIN, margin_bottom_mm=MARGIN - 2,
        header_margin_mm=0, footer_margin_mm=6,
    )
    width = content_width(form)

    def cell_text(table, row, col, text, *, bold=False, size=9.5, align="LEFT", color=None):
        cell = table.cell(row, col)
        cell.vertical_alignment = "CENTER"
        para = cell.paragraphs[0]
        para.alignment = align
        if text:
            lines = text.split("\n")
            para.add_run(lines[0], bold=bold, size=size, font=HWP_FONT, color=color)
            for line in lines[1:]:
                extra = cell.add_paragraph("")
                extra.alignment = align
                extra.add_run(line, bold=bold, size=size, font=HWP_FONT, color=color)
        return cell

    def new_table(rows, widths_mm, heights_mm):
        table = doc.add_table(rows, len(widths_mm), width=mm_to_hwp(width), treat_as_char=False)
        table.set_column_widths(widths_mm)
        table.set_row_heights([mm_to_hwp(h) for h in heights_mm])
        return table

    def text_para(text, *, bold=False, size=9.5, align="LEFT", color=None):
        para = doc.add_paragraph("")
        para.alignment = align
        if text:
            para.add_run(text, bold=bold, size=size, font=HWP_FONT, color=color)
        return para

    def block_title(text):
        para = doc.add_paragraph("")
        para.add_run("■ ", size=9, font=HWP_FONT, color="#16A394")
        para.add_run(text, bold=True, size=10, font=HWP_FONT)

    title = spaced_title(form["title"])
    approval = form.get("approval")
    if approval:
        title_w = width - APPROVAL_TAG_W - SIGNER_W * len(approval)
        table = new_table(2, [title_w, APPROVAL_TAG_W] + [SIGNER_W] * len(approval), [APPROVAL_LABEL_H, APPROVAL_SIGN_H])
        table.merge_cells(0, 0, 1, 0)
        table.merge_cells(0, 1, 1, 1)
        cell = cell_text(table, 0, 0, title, bold=True, size=19, align="CENTER")
        if form.get("subtitle"):
            sub = cell.add_paragraph("")
            sub.alignment = "CENTER"
            sub.add_run(form["subtitle"], size=9.5, font=HWP_FONT)
        cell_text(table, 0, 1, "결\n재", bold=True, align="CENTER")
        table.set_cell_shading(0, 1, "#" + MINT)
        for i, name in enumerate(approval):
            cell_text(table, 0, 2 + i, name, bold=True, size=9, align="CENTER")
            table.set_cell_shading(0, 2 + i, "#" + MINT)
    else:
        text_para(title, bold=True, size=19, align="CENTER")
        if form.get("subtitle"):
            text_para(form["subtitle"], size=9.5, align="CENTER")

    ratios = info_layout(form)
    total = sum(ratios)
    for kind, data in form["blocks"]:
        if kind == "info":
            table = new_table(len(data), [width * r / total for r in ratios], [INFO_H] * len(data))
            merges = []
            for r_i, row in enumerate(data):
                if len(row) == 1:
                    merges.append(r_i)
                for p_i, (label, value) in enumerate(row):
                    cell_text(table, r_i, p_i * 2, label, bold=True, align="CENTER")
                    table.set_cell_shading(r_i, p_i * 2, "#" + MINT)
                    cell_text(table, r_i, p_i * 2 + 1, value, color="#374151")
            for r_i in merges:
                table.merge_cells(r_i, 1, r_i, 3)
        elif kind == "grid":
            block_title(data["title"])
            weights = [w for _, w in data["cols"]]
            wsum = sum(weights)
            rows = grid_rows(data)
            row_h = data.get("row_h", ROW_H)
            table = new_table(1 + len(rows), [width * w / wsum for w in weights], [HEAD_H] + [row_h] * len(rows))
            for c_i, (name, _) in enumerate(data["cols"]):
                cell_text(table, 0, c_i, name, bold=True, align="CENTER")
                table.set_cell_shading(0, c_i, "#" + MINT)
            for r_i, first in enumerate(rows, 1):
                cell_text(table, r_i, 0, first)
                for c_i in range(1, len(weights)):
                    table.cell(r_i, c_i).vertical_alignment = "CENTER"
        elif kind == "box":
            block_title(data["title"])
            new_table(1, [width], [data["height"]])
        elif kind == "note":
            text_para(data, size=8.5, color="#374151")
    text_para(FOOTER_TEXT, size=7.5, align="RIGHT", color="#9CA3AF")

    doc.package.set_document_metadata(creator="AB치킨D", title=form["title"])
    for fmt in ("hwpx", "hwp"):
        path = OUT / wf.stored_name(form["slug"], fmt)
        path.unlink(missing_ok=True)  # 라이브러리가 있는 .hwp 덮어쓰기를 막는다
        doc.save(path)
        print(f"{fmt:4} {form['slug']}: {path.stat().st_size // 1024} KB")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--font", required=True, help="Noto Sans KR ttf 경로")
    parser.add_argument("--chrome", default="", help="Chromium 실행 파일 (없으면 Playwright 기본)")
    parser.add_argument("--only", default="", help="slug 하나만")
    parser.add_argument("--skip-pdf", action="store_true")
    args = parser.parse_args()

    forms = [f for f in wf.FORMS if not args.only or f["slug"] == args.only]
    if not forms:
        sys.exit("그런 양식이 없습니다")
    OUT.mkdir(parents=True, exist_ok=True)
    for form in forms:
        usable = page_size(form)[1] - 2 * MARGIN
        est = estimate_height(form)
        flag = "  ← 넘칠 수 있음" if est > usable else ""
        print(f"높이 {form['slug']}: {est:.0f} / {usable} mm{flag}")
    for form in forms:
        build_docx(form)
        build_hwp(form)
    if not args.skip_pdf:
        with tempfile.TemporaryDirectory() as tmp:
            build_pdf_and_previews(forms, args.font, args.chrome, Path(tmp))


if __name__ == "__main__":
    main()
