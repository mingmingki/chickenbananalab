"""BIM PRO 시험용 IFC를 코드로 만든다 (치수를 알고 있어 정답을 손으로 계산할 수 있는 모델).

실제 프로젝트 데이터가 아니라 엔진 계산식을 검증하기 위한 시험 모델이다 — 화면이나 결과에
'완성된 예시'로 쓰지 않는다. 단위는 일부러 mm로 둬서 단위 환산도 함께 시험한다.

배치 (모든 치수 m, 좌표는 부재 범위):
  1층(EL 0)
    F1 기초   x -1..1,   y -1..1,   z -0.5..0     콘크리트 24MPa
    C1 기둥   x -0.25..0.25, y -0.25..0.25, z 0..3
    C2 기둥   x 9.75..10.25, y -0.25..0.25, z 0..3
    C3 기둥   x 15.75..16.25, y -0.25..0.25, z 0..3
    B1 보     x 10.25..15.75, y -0.2..0.2, z 2.4..3.0   (기둥 사이 순경간) + 철근 D13 4본 5.4m
    C4 기둥   x 19.75..20.25, y -0.25..0.25, z 0..3
    B2 보     x 19.75..22.0, y -0.2..0.2, z 2.4..3.0   (C4와 0.5×0.4×0.6 = 0.12㎥ 겹침)
    W1 벽     x 0..5, y 5..5.2, z 0..3, 문 개구부 x 1..2, z 0..2 (IfcDoor로 채움)
    C5 기둥   x 30..30.5, y 0..0.5, z 0..3   재질 없음(재질 미확인)
    SB 철골보 x 30..34, y 2..2.2, z 2.7..3.0  재질 Steel
  2층(EL 3)
    S1 슬래브 x -2..2, y -2..2, z 3..3.2, 개구부 x 0.5..1.5, y 0.5..1.5
"""
from __future__ import annotations

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.guid

MM = 1000.0


def _box_rep(f, body, dx, dy, dz):
    """원점(0,0,0)~(dx,dy,dz) 상자 — 사각 단면 돌출(mm)."""
    pos2d = f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((dx * MM / 2, dy * MM / 2)))
    prof = f.createIfcRectangleProfileDef("AREA", None, pos2d, dx * MM, dy * MM)
    solid = f.createIfcExtrudedAreaSolid(
        prof, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))),
        f.createIfcDirection((0.0, 0.0, 1.0)), dz * MM)
    return f.createIfcShapeRepresentation(body, "Body", "SweptSolid", [solid])


def _place(f, x, y, z, rel=None):
    return f.createIfcLocalPlacement(rel, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((x * MM, y * MM, z * MM))))


def _product_shape(f, rep):
    return f.createIfcProductDefinitionShape(None, None, [rep])


def build_sample_ifc(path: str, variant: str = "base") -> str:
    """시험 IFC를 path에 쓴다. variant="changed"는 설계변경 후 모델(보 B1 춤 0.7m, 벽 W1 삭제, 기둥 C6 추가)."""
    f = ifcopenshell.api.run("project.create_file", version="IFC4")
    project = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcProject", name="BIM PRO 시험 모델")
    length = ifcopenshell.api.run("unit.add_si_unit", f, unit_type="LENGTHUNIT", prefix="MILLI")
    area = ifcopenshell.api.run("unit.add_si_unit", f, unit_type="AREAUNIT")
    volume = ifcopenshell.api.run("unit.add_si_unit", f, unit_type="VOLUMEUNIT")
    ifcopenshell.api.run("unit.assign_unit", f, units=[length, area, volume])
    model = ifcopenshell.api.run("context.add_context", f, context_type="Model")
    body = ifcopenshell.api.run("context.add_context", f, context_type="Model", context_identifier="Body",
                                target_view="MODEL_VIEW", parent=model)
    site = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcSite", name="대지")
    building = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcBuilding", name="시험동")
    s1 = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="1F")
    s2 = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="2F")
    s1.Elevation = 0.0
    s2.Elevation = 3000.0
    ifcopenshell.api.run("aggregate.assign_object", f, products=[site], relating_object=project)
    ifcopenshell.api.run("aggregate.assign_object", f, products=[building], relating_object=site)
    ifcopenshell.api.run("aggregate.assign_object", f, products=[s1, s2], relating_object=building)

    conc = ifcopenshell.api.run("material.add_material", f, name="콘크리트 25-24-150")
    steel = ifcopenshell.api.run("material.add_material", f, name="Steel SS275")

    # GlobalId는 이름에서 만든다(_stable_guid) — 설계변경 비교 시험이 같은 객체를 같은 ID로 찾게
    def element(cls, name, box, storey, material=None, predefined=None):
        x0, y0, z0, dx, dy, dz = box
        el = ifcopenshell.api.run("root.create_entity", f, ifc_class=cls, name=name, predefined_type=predefined)
        el.GlobalId = _stable_guid(name)
        el.ObjectPlacement = _place(f, x0, y0, z0)
        el.Representation = _product_shape(f, _box_rep(f, body, dx, dy, dz))
        ifcopenshell.api.run("spatial.assign_container", f, products=[el], relating_structure=storey)
        if material is not None:
            ifcopenshell.api.run("material.assign_material", f, products=[el], material=material)
        return el

    def opening(host, name, box):
        x0, y0, z0, dx, dy, dz = box
        op = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcOpeningElement", name=name)
        op.GlobalId = _stable_guid(name)
        op.ObjectPlacement = _place(f, x0, y0, z0)
        op.Representation = _product_shape(f, _box_rep(f, body, dx, dy, dz))
        ifcopenshell.api.run("feature.add_feature", f, feature=op, element=host)
        return op

    element("IfcFooting", "F1", (-1, -1, -0.5, 2, 2, 0.5), s1, conc, "PAD_FOOTING")
    element("IfcColumn", "C1", (-0.25, -0.25, 0, 0.5, 0.5, 3), s1, conc)
    element("IfcColumn", "C2", (9.75, -0.25, 0, 0.5, 0.5, 3), s1, conc)
    element("IfcColumn", "C3", (15.75, -0.25, 0, 0.5, 0.5, 3), s1, conc)
    b1_depth = 0.7 if variant == "changed" else 0.6
    b1 = element("IfcBeam", "B1", (10.25, -0.2, 3.0 - b1_depth, 5.5, 0.4, b1_depth), s1, conc)
    element("IfcColumn", "C4", (19.75, -0.25, 0, 0.5, 0.5, 3), s1, conc)
    element("IfcBeam", "B2", (19.75, -0.2, 2.4, 2.25, 0.4, 0.6), s1, conc)
    element("IfcColumn", "C5", (30, 0, 0, 0.5, 0.5, 3), s1, None)
    element("IfcBeam", "SB", (30, 2, 2.7, 4, 0.2, 0.3), s1, steel)
    if variant != "changed":
        w1 = element("IfcWall", "W1", (0, 5, 0, 5, 0.2, 3), s1, conc)
        op = opening(w1, "W1-door-opening", (1, 4.9, 0, 1, 0.4, 2))
        door = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcDoor", name="D1")
        door.GlobalId = _stable_guid("D1")
        door.ObjectPlacement = _place(f, 1, 5.05, 0)
        door.Representation = _product_shape(f, _box_rep(f, body, 1, 0.1, 2))
        ifcopenshell.api.run("spatial.assign_container", f, products=[door], relating_structure=s1)
        ifcopenshell.api.run("feature.add_filling", f, opening=op, element=door)
    else:
        element("IfcColumn", "C6", (40, 0, 0, 0.5, 0.5, 3), s1, conc)
    slab = element("IfcSlab", "S1", (-2, -2, 3, 4, 4, 0.2), s2, conc, "FLOOR")
    opening(slab, "S1-opening", (0.5, 0.5, 2.9, 1, 1, 0.4))

    # B1 하부근 D13 4본 (지름 12.7mm, 길이 5.4m) — 보 안에 들어 있다
    y_list = (-0.15, -0.05, 0.05, 0.15)
    for i, y in enumerate(y_list):
        z = 3.0 - b1_depth + 0.05
        line = f.createIfcPolyline([f.createIfcCartesianPoint((10.3 * MM, y * MM, z * MM)),
                                    f.createIfcCartesianPoint((15.7 * MM, y * MM, z * MM))])
        solid = f.createIfcSweptDiskSolid(line, 12.7 / 2, None, None, None)
        rep = f.createIfcShapeRepresentation(body, "Body", "AdvancedSweptSolid", [solid])
        bar = f.createIfcReinforcingBar(
            _stable_guid(f"B1-bar-{i}"), None, f"B1 하부근 D13-{i + 1}", None, None,
            _place(f, 0, 0, 0), _product_shape(f, rep), None, "SD400", 12.7, 126.7, 5400.0, "MAIN", "TEXTURED")
        ifcopenshell.api.run("spatial.assign_container", f, products=[bar], relating_structure=s1)
    f.write(path)
    return path


def _stable_guid(tag: str) -> str:
    import hashlib

    h = hashlib.md5(("bimpro-test:" + tag).encode("utf-8")).hexdigest()
    return ifcopenshell.guid.compress(h)


# 손으로 계산한 정답 (위 배치 기준)
EXPECTED = {
    "F1": {"conc": 2.0, "form": 4.0},  # 측면 4×2×0.5
    "C1": {"conc": 0.75, "form": 6.0},  # 측면 4×0.5×3 (밑면은 기초 위, 윗면은 슬래브 아래 — 둘 다 원래 제외)
    "C2": {"conc": 0.75, "form": 6.0 - 0.24},  # 보 B1 끝면 0.4×0.6 맞닿음
    "C3": {"conc": 0.75, "form": 6.0 - 0.24},
    "B1": {"conc": 5.5 * 0.4 * 0.6, "form": 5.5 * 0.4 + 2 * 5.5 * 0.6},  # 끝면 2×0.24는 기둥과 맞닿아 공제
    # C4: 동쪽 면 중 보 B2가 관통하는 0.4×0.6은 보 속에 묻혀 공제
    "C4": {"conc": 0.75, "form": 6.0 - 0.24},
    # B2: 하부 0.9 + 측면 2.7 + 끝면 0.48 − 기둥 C4 속(하부 0.2 + 측면 0.6) − C4 서쪽 면과 겹친 끝면 0.24
    "B2": {"conc": 2.25 * 0.4 * 0.6 - 0.12, "overlap": 0.12, "form": 4.08 - 0.8 - 0.24},
    # 벽: 양면 (15−2)×2 + 마구리 2×0.6 + 개구부 마구리(문틀 양옆 2×2×0.2 + 인방 밑 1×0.2)
    "W1": {"conc": (5 * 3 - 1 * 2) * 0.2, "form": 26.0 + 1.2 + 0.8 + 0.2},
    # 슬래브: 하부 (16−1) − 기둥 C1 윗면 0.25 + 측면 4×4×0.2 + 개구부 마구리 4×1×0.2
    "S1": {"conc": (16 - 1) * 0.2, "form": 15.0 - 0.25 + 3.2 + 0.8},
    "B1_rebar_kg": 0.995 * 5.4 * 4,  # KS D13 단위중량 × 길이 × 4본
}
