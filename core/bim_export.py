"""BIM PRO 엑셀 내보내기 — 산출 근거·계산식·검증·수동조정·실행예산을 한 파일에."""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import bim_engine as be

NAVY = "0B1F33"
TEAL = "0FA3A3"
HEAD_FILL = PatternFill("solid", fgColor=NAVY)
SUB_FILL = PatternFill("solid", fgColor="E6F4F4")
EST_FILL = PatternFill("solid", fgColor="FFF4D6")
ADJ_FILL = PatternFill("solid", fgColor="FDE7E7")
HEAD_FONT = Font(bold=True, color="FFFFFF")
BOLD = Font(bold=True)
THIN = Side(style="thin", color="C8D3DC")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")

METHOD_NOTES = [
    ("콘크리트", "IFC 형상(개구부 공제 후)의 닫힌 메시 체적. 다층 재료는 콘크리트 층 두께 비율을 곱한다. "
               "현장타설 콘크리트끼리 겹친 체적은 우선순위(기초>기둥>벽>보>슬래브>계단>기타)가 낮은 부재에서 공제한다. "
               "두 부재가 모두 볼록하면 교차 체적을 정확히, 아니면 격자 표본으로 추정한다."),
    ("거푸집", "부재 표면 중 상부면 제외. 기초·기둥·벽은 바닥에 놓인 밑면 제외(밑면보다 높은 아랫면은 포함), "
             "보·계단·슬래브는 하부 포함(BASESLAB 하부 제외). 개구부 마구리는 포함. "
             "다른 콘크리트 부재와 맞닿은 면은 공제 — 같은 평면에서 마주 보면 다각형 교차로 정확히, "
             "상대 부재 속에 묻힌 면은 상대가 볼록하면 평면 절단으로 정확히, 아니면 표본점으로 추정."),
    ("철근", "IFC 철근 객체(IfcReinforcingBar 등)만 실측(모델값)으로 쓴다. KS 호칭(D10~D38)과 맞으면 KS 단위중량, "
           "아니면 π/4·d²·7,850kg/㎥ × 길이. 철근 형상 체적과 공칭 체적의 비로 세트(여러 본) 여부를 검산한다. "
           "철근 중심·경로 점이 들어 있는 부재에 배정한다."),
    ("철근 추정", "철근 객체가 없는 부재는 실측 철근이 '없음'이다. 추정 범위는 국내 RC 통상 철근콘크리트비 참고범위(kg/㎥)"
               "× 콘크리트로 만든 참고값이며 실측 합계·예산 합계에 넣지 않는다."),
    ("재질 판정", "재질명으로 현장타설 콘크리트/프리캐스트/콘크리트 아님/미확인을 나눈다. 미확인·프리캐스트는 합계에서 빠지며 "
               "수동 조정으로 포함할 수 있다."),
    ("미구현", "외부 단가 DB(조달청·물가정보 등) 자동 연동, 철근 이음·정착 상세 산출(철근 객체가 없는 경우), "
             "거푸집 종류별 세분(합판/유로폼/알폼 등), 동바리·비계, 단면 캡(절단면 채움), BCF 이슈 교환은 아직 없다."),
]


def _head(ws, row, headers, widths=None):
    for i, h in enumerate(headers, 1):
        c = ws.cell(row=row, column=i, value=h)
        c.fill = HEAD_FILL
        c.font = HEAD_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = BORDER
    if widths:
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = ws.cell(row=row + 1, column=1)


def _row(ws, row, values, fmt=None, fill=None):
    for i, v in enumerate(values, 1):
        c = ws.cell(row=row, column=i, value=v)
        c.border = BORDER
        if isinstance(v, float) and fmt:
            c.number_format = fmt.get(i, "#,##0.000")
        elif isinstance(v, str) and len(v) > 40:
            c.alignment = WRAP
        if fill is not None:
            c.fill = fill


def build_workbook(project_name, version, result, adjustments, unit_prices, budget_settings,
                   compare=None, base_label=None) -> bytes:
    adj_list = [{"key": a["element_key"], "field": a["field"], "value": a["value"], "reason": a["reason"]}
                for a in adjustments if a["active"]]
    summary = be.summarize(result, adj_list)
    budget = be.build_budget(summary, unit_prices or {}, budget_settings or {})
    storeys = {s["k"]: s["name"] for s in result["storeys"]}
    el_by_k = {el["k"]: el for el in result["elements"]}
    wb = Workbook()

    # ── 요약 ──
    ws = wb.active
    ws.title = "요약"
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 60
    t = summary["totals"]
    meta = result["meta"]
    rows = [
        ("ABCHICKEND BIM PRO 수량산출서", None),
        ("프로젝트", project_name),
        ("모델", f"{version['label'] or ''} {version['original_name']}".strip()),
        ("IFC 스키마 / 작성 프로그램", f"{meta.get('schema')} / {meta.get('application') or '-'}"),
        ("해석 엔진", result.get("engine")),
        ("객체 수", f"부재 {meta['counts']['elements']} · 철근 {meta['counts']['rebars']} · 개구부 {meta['counts']['openings']}"),
        ("", None),
        ("현장타설 콘크리트 (㎥)", round(t["conc"], 3)),
        ("거푸집 (㎡)", round(t["form"], 3)),
        ("철근 — IFC 실측 (ton)", round(t["rebar_kg"] / 1000, 4) if summary["rebar_source"] == "measured" else "IFC 철근 객체 없음 (실측값 없음)"),
        ("  └ 부재 미배정 철근 (kg)", round(summary["rebar_unhosted_kg"], 2)),
        ("  └ 합계 제외 부재 안 철근 (kg, 합계 미포함)", round(summary["rebar_excluded_kg"], 2)),
        ("철근 추정 범위 (ton, 참고 — 실측 아님)", f"{t['est_lo'] / 1000:.3f} ~ {t['est_hi'] / 1000:.3f}  (철근 객체가 없는 포함 부재만)"),
        ("합계 제외 부재 수 (재질 미확인·프리캐스트 등)", summary["excluded_count"]),
        ("수동 조정 수 (유효)", len(adj_list)),
    ]
    for i, (k, v) in enumerate(rows, 1):
        ws.cell(row=i, column=1, value=k)
        ws.cell(row=i, column=2, value=v)
        if i == 1:
            ws.cell(row=i, column=1).font = Font(bold=True, size=14, color=NAVY)
        elif k:
            ws.cell(row=i, column=1).font = BOLD
    ws.cell(row=13, column=1).fill = EST_FILL
    ws.cell(row=13, column=2).fill = EST_FILL
    r = len(rows) + 2
    ws.cell(row=r, column=1, value="모델 검증").font = Font(bold=True, color=NAVY)
    for f in result["flags"]:
        r += 1
        ws.cell(row=r, column=1, value={"warn": "주의", "info": "참고", "error": "오류"}.get(f["lv"], f["lv"]))
        ws.cell(row=r, column=2, value=f["msg"]).alignment = WRAP

    # ── 층별·부재별 ──
    ws = wb.create_sheet("층별·부재별")
    _head(ws, 1, ["층", "부재", "개수", "콘크리트(㎥)", "거푸집(㎡)", "철근 실측(kg)", "철근 실측(ton)",
                  "철근 객체 있는 부재", "철근 추정 하한(kg)·참고", "철근 추정 상한(kg)·참고", "수동조정 부재"],
          [16, 10, 8, 14, 14, 15, 14, 12, 18, 18, 12])
    r = 1
    for ln in summary["lines"]:
        r += 1
        _row(ws, r, [ln["storey_name"], ln["cat"], ln["n"], ln["conc"], ln["form"], ln["rebar_kg"],
                     round(ln["rebar_kg"] / 1000, 4), ln["rebar_n_el"], ln["est_lo"], ln["est_hi"], ln["adjusted"]])
        for col in (9, 10):
            ws.cell(row=r, column=col).fill = EST_FILL
    r += 1
    _row(ws, r, ["합계", "", t["n"], t["conc"], t["form"], t["rebar_kg"], round(t["rebar_kg"] / 1000, 4), "",
                 t["est_lo"], t["est_hi"], ""])
    for col in range(1, 12):
        ws.cell(row=r, column=col).font = BOLD
    r += 2
    ws.cell(row=r, column=1, value="※ 철근 합계에는 부재 미배정 철근이 포함된다. 노란 칸(추정)은 철근 객체가 없는 부재의 참고 범위로 실측 합계와 무관하다.")

    # ── 객체별 산출근거 ──
    ws = wb.create_sheet("객체별 산출근거")
    _head(ws, 1, ["층", "부재", "IFC 클래스", "이름", "타입", "GlobalId", "재질", "재질 판정", "합계 포함",
                  "콘크리트 자동(㎥)", "콘크리트 적용(㎥)", "콘크리트 계산식", "거푸집 자동(㎡)", "거푸집 적용(㎡)",
                  "거푸집 규칙", "거푸집 계산식", "철근 실측(kg)", "철근 계산식", "수동조정", "검증 메모"],
          [12, 8, 16, 30, 22, 24, 30, 36, 8, 12, 12, 50, 12, 12, 22, 60, 12, 40, 16, 50])
    r = 1
    for row in summary["rows"]:
        el = el_by_k.get(row["k"])
        if el is None:
            continue
        if not row["included"] and row["conc0"] is None:
            continue
        r += 1
        fill = ADJ_FILL if row["adjusted"] else None
        _row(ws, r, [
            storeys.get(el["storey"], "층 미지정"), el["cat"], el["cls"], el["name"], el["type"], el["guid"],
            ", ".join(el["mat"]["names"]), el["mat"]["basis"], "포함" if row["included"] else "제외",
            row["conc0"], row["conc"] if row["included"] else None, (el.get("conc") or {}).get("formula", ""),
            row["form0"], row["form"] if row["included"] else None,
            (el.get("form") or {}).get("rule", ""), (el.get("form") or {}).get("formula", ""),
            row["rebar"], (el.get("rebar") or {}).get("formula", "철근 객체 없음"),
            ", ".join(be.ADJUST_FIELDS.get(a, a) for a in row["adjusted"]),
            " / ".join(f["msg"] for f in el["flags"]),
        ], fill=fill)

    # ── 철근(IFC) ──
    ws = wb.create_sheet("철근(IFC 실측)")
    _head(ws, 1, ["이름", "클래스", "KS 호칭", "지름(mm)", "길이(m)", "본수", "중량(kg)", "계산 근거", "배정 부재", "층", "메모"],
          [36, 18, 8, 9, 9, 6, 10, 50, 30, 12, 40])
    r = 1
    for b in result.get("bars", []):
        r += 1
        host = el_by_k.get(b["host"]) if b["host"] else None
        _row(ws, r, [b["name"], b["cls"], b["ks"], b["d_mm"], b["L_m"], b["n"], b["kg"], b["basis"],
                     f"{host['cat']} {host['name']}" if host else "미배정", storeys.get(b["storey"], "층 미지정"),
                     " / ".join(b["flags"])])
    if not result.get("bars"):
        ws.cell(row=2, column=1, value="IFC에 철근 객체가 없습니다 — 실측 철근 수량이 없습니다.")

    # ── 검증 ──
    ws = wb.create_sheet("검증")
    _head(ws, 1, ["구분", "수준", "대상", "내용"], [16, 8, 40, 90])
    r = 1
    for f in result["flags"]:
        r += 1
        _row(ws, r, ["모델 전체", f["lv"], "", f["msg"]])
    for o in result["openings"]:
        host = el_by_k.get(o["host"])
        desc = f"면적 {o['area']}㎡ ({o['basis']}), 채움: {', '.join(o['fill']) or '없음'}"
        checks = o["checks"] or [{"lv": "ok", "msg": "이상 없음"}]
        for c in checks:
            r += 1
            _row(ws, r, ["개구부", c["lv"], f"{o['name']} → {(host or {}).get('cat', '')} {(host or {}).get('name', o['host'])}",
                         desc + " — " + c["msg"]])
    for o in result["overlaps"]:
        r += 1
        _row(ws, r, ["부재 겹침", o["lv"], f"{o['a_cat']} {o['a_name']} ↔ {o['b_cat']} {o['b_name']}",
                     f"겹침 {o['vol']}㎥ ({o.get('how', '')}), {o['b_cat']} '{o['b_name']}'에서 {o['deducted']}㎥ 공제"
                     + (" — 같은 종류 부재끼리 겹침(모델 오류 의심)" if o["same_cat"] else "")])
    for d in result["duplicates"]:
        r += 1
        _row(ws, r, ["중복 객체", "warn", d["cls"], f"같은 위치·형상 {len(d['keys'])}개: {', '.join(d['keys'])}"])
    for el in result["elements"]:
        for f in el["flags"]:
            if f["code"] in ("V1", "D1"):
                continue
            r += 1
            _row(ws, r, ["부재", f["lv"], f"{el['cat']} {el['name'] or el['k']}", f["msg"]])

    # ── 수동조정 ──
    ws = wb.create_sheet("수동조정")
    _head(ws, 1, ["일시", "상태", "부재", "항목", "원래값", "조정값", "사유", "작성자"], [18, 8, 36, 18, 12, 12, 50, 14])
    r = 1
    for a in adjustments:
        r += 1
        el = el_by_k.get(a["element_key"])
        _row(ws, r, [a["created_at"], "유효" if a["active"] else "취소",
                     f"{el['cat']} {el['name']}" if el else a["element_key"],
                     be.ADJUST_FIELDS.get(a["field"], a["field"]), a["original_value"], a["value"], a["reason"],
                     a.get("created_by") or ""])
    if not adjustments:
        ws.cell(row=2, column=1, value="수동 조정 없음")

    # ── 실행예산 ──
    ws = wb.create_sheet("실행예산")
    _head(ws, 1, ["품명", "규격", "단위", "수량", "수량 근거", "재료비 단가", "노무비 단가", "경비 단가", "합계 단가",
                  "재료비", "노무비", "경비", "합계", "상태", "단가 출처"],
          [16, 22, 6, 12, 40, 12, 12, 12, 12, 14, 14, 14, 16, 12, 20])
    r = 1
    money = {i: "#,##0" for i in range(6, 14)}
    money[4] = "#,##0.000"
    for ln in budget["lines"]:
        r += 1
        up = ln["unit_price"] or {}
        am = ln["amount"] or {}
        _row(ws, r, [ln["name"], ln["spec"], ln["unit"], ln["qty"], ln["qty_basis"], up.get("material"),
                     up.get("labor"), up.get("expense"), up.get("total"), am.get("material"), am.get("labor"),
                     am.get("expense"), am.get("total"), ln["status"] + (f" — {ln['note']}" if ln["note"] else ""),
                     ln["source"]], fmt=money)
    r += 1
    tot = budget["total"]
    _row(ws, r, ["합계(단가 입력된 항목만)", "", "", None, "", None, None, None, None, tot["material"], tot["labor"],
                 tot["expense"], tot["total"], "미완성 — 단가 미입력 항목 있음" if budget["missing"] else "", ""], fmt=money)
    for col in range(1, 16):
        ws.cell(row=r, column=col).font = BOLD
    if budget["reference"]:
        ref = budget["reference"]
        r += 2
        ws.cell(row=r, column=1, value=ref["label"]).fill = EST_FILL
        ws.cell(row=r, column=5, value=f"철근 추정 {ref['lo_t']}~{ref['hi_t']}ton → {ref['lo']:,}~{ref['hi']:,}원 (참고, 합계 미포함)").fill = EST_FILL
    r += 2
    ws.cell(row=r, column=1, value=f"할증: 콘크리트 {budget['loss']['concrete']}% · 거푸집 {budget['loss']['formwork']}% · 철근 {budget['loss']['rebar']}%")
    ws.cell(row=r + 1, column=1, value="단가는 사용자가 입력·불러온 값이며 BIM PRO가 만든 시세가 아니다.")

    # ── 설계변경 비교 ──
    if compare is not None:
        ws = wb.create_sheet("설계변경 비교")
        _head(ws, 1, ["부재", "변경 전(㎥)", "변경 후(㎥)", "증감(㎥)", "거푸집 전(㎡)", "거푸집 후(㎡)", "증감(㎡)",
                      "철근 전(kg)", "철근 후(kg)", "증감(kg)"], [10, 12, 12, 12, 12, 12, 12, 12, 12, 12])
        r = 1
        for c in compare["by_cat"]:
            r += 1
            _row(ws, r, [c["cat"], c["conc_old"], c["conc_new"], round(c["conc_new"] - c["conc_old"], 3),
                         c["form_old"], c["form_new"], round(c["form_new"] - c["form_old"], 3),
                         c["rebar_old"], c["rebar_new"], round(c["rebar_new"] - c["rebar_old"], 2)])
        r += 2
        ws.cell(row=r, column=1, value=f"기준 모델: {base_label} → 비교 모델: {version['label'] or version['original_name']}").font = BOLD
        r += 1
        _head(ws, r, ["상태", "부재", "클래스", "이름", "GlobalId", "변경 내용", "콘크리트 증감", "거푸집 증감", "철근 증감"])
        for ch in compare["changes"]:
            r += 1
            _row(ws, r, [{"added": "추가", "removed": "삭제", "modified": "변경"}[ch["status"]], ch["cat"], ch["cls"],
                         ch["name"], ch["guid"], ", ".join(ch["reasons"]), ch["d_conc"], ch["d_form"], ch["d_rebar"]])

    # ── 산출 기준·한계 ──
    ws = wb.create_sheet("산출 기준·한계")
    ws.column_dimensions["A"].width = 14
    ws.column_dimensions["B"].width = 120
    for i, (k, v) in enumerate(METHOD_NOTES, 1):
        ws.cell(row=i, column=1, value=k).font = BOLD
        ws.cell(row=i, column=2, value=v).alignment = WRAP

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
