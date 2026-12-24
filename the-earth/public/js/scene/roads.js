// 도로: 구간마다 등급이 다르다 (흙길·자갈길·돌길·포장도로·대로).
// 지면 캔버스에 노면·길섶·인도를 그리고, 가로등·가로수·신호등·공사 고깔은 3D로 세운다. 길의 굽이는 마을 짜임(townplan.js)을 따른다.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { atLine, offLine, eachStep } from './way.js';

export const ROAD_STYLE = [
  { w: 5, col: '#9c8563' },
  { w: 6.5, col: '#9b958a', speck: true },
  { w: 7.5, col: '#8e8a83', cobble: true },
  { w: 9, col: '#43464c', side: 2.2, sideCol: '#bdb8ae', center: '#e9c547' },
  { w: 13, col: '#36393f', side: 3.2, sideCol: '#c9c3b8', center: '#f2c94c', lanes: true, cross: true },
];
const rnd = seed => () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
const keyHash = k => { let h = 7; for (const ch of k) h = (h * 31 + ch.charCodeAt(0)) % 2147483647; return h || 1; };

/** 진행 중인 도로 공사: 지금 공사 중인 구간과 진척 */
export function workState(w) {
  const n = w.segs?.length || 0;
  if (!n) return null;
  const t = Math.min(n, (w.p || 0) * n);
  const i = Math.min(n - 1, Math.floor(t));
  return { i, frac: t - i, n };
}

// 신호등 주기 (서버 traffic.js 와 같음): 남북 초록 40초 · 노랑 5 · 동서 초록 40 · 노랑 5
export const SIGNAL_CYCLE = 90;
export function signalPhase(off, axis, clockMin) {
  const t = (((clockMin * 60 + off) % SIGNAL_CYCLE) + SIGNAL_CYCLE) % SIGNAL_CYCLE;
  if (axis === 'v') return t < 40 ? 'g' : t < 45 ? 'y' : 'r';
  return t < 45 ? 'r' : t < 85 ? 'g' : 'y';
}
/** 쌓인 눈(0~1)이 땅을 덮는 정도: 옅은 눈은 얼룩만 지고 녹는다 (마을 땅 셰이더와 같은 기준) */
export const snowCover = s => Math.min(0.85, Math.max(0, (s * 1.35 - 0.3) / 0.45));
/** 지면 캔버스에 도로를 그린다: 또렷한 노면은 입체 길(roadmesh.js)이 덮고, 이 그림은 길섶(밟힌 흙)과 멀리서 보는 바탕 */
export function paintRoads(g, px, sc, plan, snow) {
  const line = (e, s0 = 0, s1 = e.len, c = 0) => { g.beginPath(); const n = Math.max(2, Math.ceil((s1 - s0) / 4)); for (let i = 0; i <= n; i++) { const p = offLine(e, s0 + (s1 - s0) * i / n, c); if (i) g.lineTo(px(p[0]), px(p[1])); else g.moveTo(px(p[0]), px(p[1])); } };
  const stroke = (e, w, style, s0, s1, c) => { g.strokeStyle = style; g.lineWidth = Math.max(1, w * sc); line(e, s0, s1, c); g.stroke(); };
  g.save(); g.lineCap = 'round'; g.lineJoin = 'round';
  const low = e => (e.gr ?? 0) <= 2, all = [...plan.lanes, ...plan.shown].sort((a, b) => (a.gr ?? -1) - (b.gr ?? -1));
  // 길섶: 밟혀서 풀이 성긴 흙이 풀밭으로 번진다
  for (const e of all) if (low(e) && e.kind !== 'walk') { const k = e.kind === 'path' ? 1.4 : 2.6; stroke(e, e.w + k, 'rgba(140,116,80,0.16)'); stroke(e, e.w + k * 0.45, 'rgba(140,116,80,0.26)'); }
  for (const e of all) {
    const st = ROAD_STYLE[Math.max(0, e.gr ?? 0)];
    if (st.side) stroke(e, e.w + st.side * 2, st.sideCol);
    stroke(e, e.w * (low(e) ? 0.85 : 1), e.kind === 'walk' ? '#bdb8ae' : low(e) && e.kind !== 'road' ? 'rgba(156,133,99,0.85)' : st.col);
    if (st.center) stroke(e, 0.25, st.center);
  }
  // 공사 구간: 새 노면이 앞에서부터 깔리고, 파헤친 흙이 양옆에 쌓인다. 다음 구간은 측량 표시
  for (const { w, ws } of plan.works) {
    const st = ROAD_STYLE[w.grade], e = plan.edge(w.segs[ws.i]);
    if (!st) continue;
    stroke(e, st.w + 1.4, 'rgba(122,96,62,0.8)');
    if (ws.frac > 0.02) stroke(e, st.w * 0.9, st.col, 0, e.len * ws.frac);
    for (const c of [-1, 1]) stroke(e, 1.6, 'rgba(112,86,54,0.55)', 0, e.len, c * (st.w / 2 + 0.6));
    g.setLineDash([1.5 * sc, 3 * sc]);
    for (let j = ws.i + 1; j < w.segs.length; j++) for (const c of [-1, 1]) { const f = plan.edge(w.segs[j]); stroke(f, 0.35, 'rgba(255,140,26,0.7)', 0, f.len, c * st.w / 2); }
    g.setLineDash([]);
  }
  // 눈: 흙길은 하얗게 덮이고, 포장도로는 제설이 되어 덜 쌓인다
  const cover = snowCover(snow);
  if (cover > 0.02) for (const e of all) stroke(e, e.w + (ROAD_STYLE[Math.max(0, e.gr ?? 0)].side || 0) * 2, `rgba(206,211,219,${cover * ((e.gr ?? 0) >= 3 ? 0.4 : 1)})`);
  g.restore();
}

// ── 3D 소품 ──
const PG = {
  pole: new THREE.CylinderGeometry(0.12, 0.16, 1, 6).translate(0, 0.5, 0),
  head: new THREE.BoxGeometry(1.4, 0.3, 0.5),
  // 나무 수관: 둥근 덩어리 몇 개가 뭉친 모양 (위는 밝게, 아래 그늘은 어둡게)
  crown: (() => {
    const blobs = [[0, 0, 0, 0.82], [0.42, -0.12, 0.2, 0.6], [-0.38, -0.08, 0.25, 0.58], [0.05, 0.18, -0.4, 0.6], [-0.1, 0.4, 0.05, 0.52], [0.3, 0.05, -0.3, 0.5]];
    const g = mergeGeometries(blobs.map(([x, y, z, r]) => new THREE.IcosahedronGeometry(r, 1).translate(x, y, z)));
    const p = g.attributes.position, c = new Float32Array(p.count * 3);
    for (let i = 0; i < p.count; i++) { const k = 0.72 + 0.32 * Math.min(1, Math.max(0, (p.getY(i) + 0.7) / 1.4)); c[i * 3] = c[i * 3 + 1] = c[i * 3 + 2] = k; }
    g.setAttribute('color', new THREE.BufferAttribute(c, 3));
    return g;
  })(),
  trunk: new THREE.CylinderGeometry(0.15, 0.22, 1, 5).translate(0, 0.5, 0),
  signal: new THREE.BoxGeometry(0.5, 1.4, 0.5),
  cone: new THREE.ConeGeometry(0.3, 0.8, 8).translate(0, 0.4, 0),
  lantern: new THREE.BoxGeometry(0.6, 0.7, 0.6),
  grate: new THREE.BoxGeometry(1.2, 0.04, 1.2).translate(0, 0.02, 0),
  bench: (() => { const a = new THREE.BoxGeometry(1.8, 0.07, 0.45).translate(0, 0.45, 0), b = new THREE.BoxGeometry(1.8, 0.4, 0.06).translate(0, 0.72, -0.2), l1 = new THREE.BoxGeometry(0.08, 0.45, 0.4).translate(-0.8, 0.22, 0), l2 = l1.clone().translate(1.6, 0, 0); return mergeGeometries([a, b, l1, l2]); })(),
  bin: new THREE.CylinderGeometry(0.24, 0.22, 0.9, 10).translate(0, 0.45, 0),
  hydrant: (() => mergeGeometries([new THREE.CylinderGeometry(0.11, 0.13, 0.55, 8).translate(0, 0.27, 0), new THREE.SphereGeometry(0.115, 8, 5, 0, Math.PI * 2, 0, Math.PI / 2).translate(0, 0.55, 0), new THREE.CylinderGeometry(0.05, 0.05, 0.32, 6).rotateZ(Math.PI / 2).translate(0, 0.36, 0)]))(),
  bollard: new THREE.CylinderGeometry(0.08, 0.09, 0.8, 8).translate(0, 0.4, 0),
  upole: new THREE.CylinderGeometry(0.13, 0.17, 1, 7).translate(0, 0.5, 0),
  uarm: new THREE.BoxGeometry(1.7, 0.1, 0.1),
};
const PM = {
  pole: new THREE.MeshStandardMaterial({ color: 0x5b636b, roughness: 0.6, metalness: 0.4 }),
  wood: new THREE.MeshStandardMaterial({ color: 0x4a3626, roughness: 1 }),
  head: new THREE.MeshStandardMaterial({ color: 0xfff3cf, emissive: 0xffe2a0, emissiveIntensity: 0 }),
  lantern: new THREE.MeshStandardMaterial({ color: 0xffd9a0, emissive: 0xffb860, emissiveIntensity: 0 }),
  crown: new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.9, vertexColors: true, flatShading: true }),
  trunk: new THREE.MeshStandardMaterial({ color: 0x5b4330, roughness: 1 }),
  signal: new THREE.MeshStandardMaterial({ color: 0x2b2f33, emissive: 0x33ff66, emissiveIntensity: 0.6 }),
  cone: new THREE.MeshStandardMaterial({ color: 0xff7a1a, roughness: 0.6 }),
  grate: new THREE.MeshStandardMaterial({ color: 0x3a3c3e, roughness: 0.6, metalness: 0.4 }),
  bench: new THREE.MeshStandardMaterial({ color: 0x8a6a48, roughness: 0.85 }),
  bin: new THREE.MeshStandardMaterial({ color: 0x3f5f4a, roughness: 0.6, metalness: 0.2 }),
  hydrant: new THREE.MeshStandardMaterial({ color: 0xc8322b, roughness: 0.5 }),
  bollard: new THREE.MeshStandardMaterial({ color: 0x4d5257, roughness: 0.5, metalness: 0.3 }),
  upole: new THREE.MeshStandardMaterial({ color: 0x9a968e, roughness: 0.9 }),
  wire: new THREE.LineBasicMaterial({ color: 0x1d1f22, transparent: true, opacity: 0.75 }),
};
export const roadLampMats = [PM.head, PM.lantern];

const SG = {
  pole: new THREE.CylinderGeometry(0.11, 0.14, 1, 8).translate(0, 0.5, 0),
  arm: new THREE.BoxGeometry(1, 0.12, 0.12).translate(0.5, 0, 0),
  box: new THREE.BoxGeometry(1.35, 0.42, 0.36),
  lamp: new THREE.CircleGeometry(0.14, 12),
  trench: new THREE.BoxGeometry(1, 0.06, 0.7),
  found: new THREE.BoxGeometry(1.1, 0.5, 1.1).translate(0, 0.25, 0),
  slab: new THREE.BoxGeometry(3.2, 0.16, 1.6).translate(0, 0.08, 0),
  roof: new THREE.BoxGeometry(3.2, 0.1, 1.5),
  glass: new THREE.BoxGeometry(3.0, 1.9, 0.04),
  bench: new THREE.BoxGeometry(2.0, 0.08, 0.42),
  sign: new THREE.BoxGeometry(0.62, 0.62, 0.05),
};
const SM = {
  metal: new THREE.MeshStandardMaterial({ color: 0x8a9096, roughness: 0.5, metalness: 0.5 }),
  dark: new THREE.MeshStandardMaterial({ color: 0x22262a, roughness: 0.7 }),
  trench: new THREE.MeshStandardMaterial({ color: 0x4a3b2c, roughness: 1 }),
  conc: new THREE.MeshStandardMaterial({ color: 0xb8b4ab, roughness: 0.95 }),
  slab: new THREE.MeshStandardMaterial({ color: 0xc9c4ba, roughness: 0.9 }),
  roof: new THREE.MeshStandardMaterial({ color: 0x2f5d8a, roughness: 0.6 }),
  glass: new THREE.MeshStandardMaterial({ color: 0xa9cbe0, transparent: true, opacity: 0.35, roughness: 0.1 }),
  bench: new THREE.MeshStandardMaterial({ color: 0x7b5a3a, roughness: 0.9 }),
  sign: new THREE.MeshStandardMaterial({ color: 0x1f6fd1, emissive: 0x1f6fd1, emissiveIntensity: 0.25 }),
};
const LAMP_COL = { r: 0xff3b30, y: 0xffc107, g: 0x2ee66b };
/** 신호등 한 곳 (네거리 한가운데가 원점인 묶음 안에). hr·vr: 동서·남북 길의 폭, stage: 공사 단계 (99 = 완공). lamps 에 깜빡일 재질을 모은다 */
function signalProps(grp, hr, vr, { off, lamps, stage, blink = false }) {
  const x0 = 0, z0 = 0, hAt = () => 0, hw = Math.max(hr, 6) / 2, hv = Math.max(vr, 6) / 2;
  // 모서리 네 곳: [x부호, z부호, 담당 방향(남북 v / 동서 h)]
  const corners = [[1, 1, 'v'], [-1, -1, 'v'], [-1, 1, 'h'], [1, -1, 'h']];
  const mats = {};
  for (const axis of ['v', 'h']) {
    mats[axis] = {};
    for (const c of ['r', 'y', 'g']) mats[axis][c] = new THREE.MeshStandardMaterial({ color: 0x111111, emissive: LAMP_COL[c], emissiveIntensity: 0.04 });
    if (stage >= 4) lamps.push({ off, axis, mats: mats[axis], blink, done: stage >= 99 });
  }
  for (const [sx, sz, axis] of corners) {
    const cx = x0 + sx * (hv + 1.4), cz = z0 + sz * (hw + 1.4);
    if (stage >= 1 && stage < 99) { const tr = new THREE.Mesh(SG.trench, SM.trench); tr.position.set(x0 + sx * (hv + 1.4) / 2, hAt(cx, cz) + 0.05, cz); tr.scale.x = hv + 1.4; grp.add(tr); }
    if (stage >= 2) { const f = new THREE.Mesh(SG.found, SM.conc); f.position.set(cx, hAt(cx, cz) - 0.2, cz); grp.add(f); }
    if (stage < 3) continue;
    const pole = new THREE.Mesh(SG.pole, SM.metal); pole.position.set(cx, hAt(cx, cz), cz); pole.scale.y = 6.2; grp.add(pole);
    // 가로대: 담당 방향의 들어오는 차선 위로 뻗는다
    const arm = new THREE.Mesh(SG.arm, SM.metal);
    const reach = axis === 'v' ? hv + 0.6 : hw + 0.6;
    arm.position.set(cx, hAt(cx, cz) + 5.9, cz);
    arm.scale.x = reach;
    arm.rotation.y = axis === 'v' ? (sx > 0 ? Math.PI : 0) : (sz > 0 ? Math.PI / 2 : -Math.PI / 2);
    grp.add(arm);
    if (stage < 4) continue;
    const hx = axis === 'v' ? cx - sx * reach * 0.7 : cx, hz = axis === 'h' ? cz - sz * reach * 0.7 : cz;
    const head = new THREE.Group();
    head.position.set(hx, hAt(cx, cz) + 5.6, hz);
    // 남북 담당은 남북을 바라보고, 동서 담당은 동서를 바라본다 (들어오는 차를 향해)
    head.rotation.y = axis === 'v' ? (sz > 0 ? Math.PI : 0) : (sx > 0 ? -Math.PI / 2 : Math.PI / 2);
    if (axis === 'v') head.rotation.y = sz > 0 ? 0 : Math.PI;
    head.add(new THREE.Mesh(SG.box, SM.dark));
    ['r', 'y', 'g'].forEach((c, i) => { const l = new THREE.Mesh(SG.lamp, mats[axis][c]); l.position.set(-0.42 + i * 0.42, 0, 0.185); head.add(l); const l2 = l.clone(); l2.position.z = -0.185; l2.rotation.y = Math.PI; head.add(l2); });
    grp.add(head);
  }
}
/** 버스 정류장: 승강장 블록, 지붕·유리벽·의자, 파란 표지판 (길 쪽 = +z) */
function stopProps(grp, stage) {
  const x = 0, y = 0, z = 0;
  if (stage >= 1) { const sl = new THREE.Mesh(SG.slab, SM.slab); sl.position.set(x, y, z); grp.add(sl); }
  if (stage >= 2) {
    const sp = new THREE.Mesh(SG.pole, SM.metal); sp.position.set(x + 1.9, y, z); sp.scale.y = 2.8; grp.add(sp);
    const sg = new THREE.Mesh(SG.sign, SM.sign); sg.position.set(x + 1.9, y + 2.6, z); grp.add(sg);
    for (const dx of [-1.4, 1.4]) { const p = new THREE.Mesh(SG.pole, SM.metal); p.position.set(x + dx, y + 0.16, z - 0.6); p.scale.y = 2.4; grp.add(p); }
    const rf = new THREE.Mesh(SG.roof, SM.roof); rf.position.set(x, y + 2.6, z - 0.1); grp.add(rf);
    const gl = new THREE.Mesh(SG.glass, SM.glass); gl.position.set(x, y + 1.15, z - 0.7); grp.add(gl);
    const bn = new THREE.Mesh(SG.bench, SM.bench); bn.position.set(x, y + 0.6, z - 0.4); grp.add(bn);
  }
}

/** 길가 소품. plan: 마을 짜임, hF(x, z): 그린 자리의 땅 높이 */
export function buildRoadProps(plan, works, hF, extra = {}) {
  const grp = new THREE.Group();
  const hAt = (x, z) => hF(x, z) + 0.62; // 보도 위 (입체 노면·보도 높이)
  const lights = [], lanterns = [], trees = [], cones = [], hydrants = [], benches = [], bins = [], bollards = [], upoles = [], wires = [];
  // 길가 물건 하나: [x, z, 길 가운데를 보는 각 (물건의 +x 가 길 쪽)]
  const side = (e, s, c) => { const p = atLine(e, s), k = c > 0 ? -1 : 1; return [p[0] + p[2] * c, p[1] + p[3] * c, Math.atan2(-p[3] * k, p[2] * k)]; };
  const facing = (e, s, c) => { const a = side(e, s, c); a[2] += Math.PI / 2; return a; };   // 물건의 +z 가 길 쪽
  // 네거리 한복판·횡단보도와 보도 위에는 세우지 않는다
  const cross0 = (q, h) => { const s = (h ? [1, 3] : [0, 2]).map(d => q.on[d]).filter(Boolean); return s.length ? Math.max(...s.map(x => x.w / 2 + (x.gr >= 3 ? ROAD_STYLE[x.gr].side + 4.6 : 1.5))) : 0; };
  for (const e of plan.shown) {
    if (e.kind !== 'road') continue;
    const lo = cross0(e.q0, e.h), hi = e.len - cross0(e.q1, e.h), put = (list, s, c, f = side) => { if (s > lo && s < hi) list.push(f(e, s, c)); };
    const gr = e.gr, st = ROAD_STYLE[gr], hw = e.w / 2, off = hw + (st.side || 1) * 0.6, r = rnd(keyHash(e.key) + 5), jit = k => (r() - 0.5) * k;
    if (gr >= 3) eachStep(e, gr >= 4 ? 25 : 33, s => { for (const c of gr >= 4 ? [-1, 1] : [1]) put(lights, s, c * off); });
    if (gr === 2) { let alt = r() < 0.5 ? 1 : -1; eachStep(e, 38, s => { put(lanterns, s + jit(12), alt * (off + 0.2)); alt = -alt; }); }
    if (gr >= 4) eachStep(e, 13, s => { for (const c of [-1, 1]) put(trees, s, c * (off + 0.8)); });
    // 보통 포장도로: 가로수가 양쪽에 엇갈려
    if (gr === 3) { let alt = 1; eachStep(e, 17, s => { alt = -alt; put(trees, s + jit(3), alt * (off + 0.35)); }); }
    if (gr >= 3) {
      const so = hw + st.side * 0.35, any = () => (r() < 0.5 ? -1 : 1);
      // 소화전 · 벤치(대로) · 휴지통
      eachStep(e, 70, s => put(hydrants, s + jit(30), any() * so));
      if (gr >= 4) eachStep(e, 50, s => put(benches, s + 9, any() * (hw + st.side * 0.72), facing));
      eachStep(e, 100, s => put(bins, s - 40, any() * so));
    }
    // 전봇대와 전깃줄 (산업·근대: 한쪽 길가를 따라)
    if ((extra.era === 4 || extra.era === 5) && gr >= 2) {
      const c = -(hw + (st.side ? st.side * 0.15 : 0.8)), hub = q => (!q.i && !q.j ? plan.plaza.r + 1 : 0), a = hub(e.q0), b = e.len - hub(e.q1), n = Math.max(1, Math.round((b - a) / 32)), ps = [];   // 광장 위로는 전깃줄을 걸지 않는다
      for (let i = 0; i <= n; i++) { const p = atLine(e, a + (b - a) * i / n); ps.push([p[0] + p[2] * c, p[1] + p[3] * c, Math.atan2(-p[3], p[2]), p[2], p[3]]); }
      for (const p of ps) upoles.push(p);
      for (let i = 1; i < ps.length; i++) wires.push([ps[i - 1], ps[i]]);
    }
    // 교차로 모퉁이: 볼라드 (대로)
    if (gr >= 4 && e.h) for (const end of [0, 1]) for (const c of [-1, 1]) for (let b = 0; b < 3; b++) bollards.push(offLine(e, end ? e.len - hw - 0.6 - b * 1.1 : hw + 0.6 + b * 1.1, c * (hw + 0.35)));
  }
  // (신호등은 저절로 생기지 않는다 — 관청 교통과가 세운 것만 아래에서 그린다)
  for (const { w, ws } of plan.works) { const e = plan.edge(w.segs[ws.i]), st = ROAD_STYLE[w.grade]; if (st) eachStep(e, 4, s => { for (const c of [-1, 1]) cones.push(offLine(e, s, c * (st.w / 2 + 0.5))); }); }
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), v = new THREE.Vector3(), sc = new THREE.Vector3(), yAx = new THREE.Vector3(0, 1, 0);
  const inst = (geo, mat, list, fn) => {
    if (!list.length) return null;
    const im = new THREE.InstancedMesh(geo, mat, list.length);
    list.forEach((it, i) => { fn(it, v, sc); q.setFromAxisAngle(yAx, it[2] || 0); m4.compose(v, q, sc); im.setMatrixAt(i, m4); });
    im.frustumCulled = false;
    grp.add(im);
    return im;
  };
  inst(PG.pole, PM.pole, lights, ([x, z], p, s) => { p.set(x, hAt(x, z), z); s.set(1, 8, 1); });
  inst(PG.head, PM.head, lights, ([x, z, a], p, s) => { p.set(x + Math.cos(a) * 0.6, hAt(x, z) + 8, z - Math.sin(a) * 0.6); s.set(1, 1, 1); });
  inst(PG.pole, PM.wood, lanterns, ([x, z], p, s) => { p.set(x, hAt(x, z), z); s.set(1, 3.2, 1); });
  inst(PG.lantern, PM.lantern, lanterns, ([x, z], p, s) => { p.set(x, hAt(x, z) + 3.4, z); s.set(1, 1, 1); });
  inst(PG.trunk, PM.trunk, trees, ([x, z], p, s) => { p.set(x, hAt(x, z), z); s.set(1, 2.4, 1); });
  const crowns = inst(PG.crown, PM.crown, trees, ([x, z], p, s) => { p.set(x, hAt(x, z) + 3.6, z); s.set(1.9, 2.2, 1.9); });
  inst(PG.grate, PM.grate, trees, ([x, z], p, s) => { p.set(x, hAt(x, z) - 0.01, z); s.set(1, 1, 1); });
  inst(PG.hydrant, PM.hydrant, hydrants, ([x, z], p, s) => { p.set(x, hAt(x, z), z); s.set(1, 1, 1); });
  inst(PG.bin, PM.bin, bins, ([x, z], p, s) => { p.set(x, hAt(x, z), z); s.set(1, 1, 1); });
  inst(PG.bollard, PM.bollard, bollards, ([x, z], p, s) => { p.set(x, hAt(x, z), z); s.set(1, 1, 1); });
  inst(PG.bench, PM.bench, benches, ([x, z], p, s) => { p.set(x, hAt(x, z), z); s.set(1, 1, 1); });
  if (upoles.length) {
    inst(PG.upole, PM.upole, upoles, ([x, z], p, s) => { p.set(x, hAt(x, z) - 0.6, z); s.set(1, 9.6, 1); });
    inst(PG.uarm, PM.upole, upoles, ([x, z], p, s) => { p.set(x, hAt(x, z) + 8.2, z); s.set(1, 1, 1); });   // 가로대는 길과 직각으로
    // 전깃줄: 가로대 양 끝과 가운데에서 다음 전봇대로, 가운데가 살짝 처진다
    const wp = [];
    for (const [a, b] of wires) for (const o of [-0.75, 0, 0.75]) {
      const ya = hAt(a[0], a[1]) + 8.25, yb = hAt(b[0], b[1]) + 8.25, at = f => [a[0] + a[3] * o + (b[0] + b[3] * o - a[0] - a[3] * o) * f, ya + (yb - ya) * f - Math.sin(f * Math.PI) * 0.7, a[1] + a[4] * o + (b[1] + b[4] * o - a[1] - a[4] * o) * f];
      for (let k = 1, p0 = at(0); k <= 6; k++) { const p1 = at(k / 6); wp.push(...p0, ...p1); p0 = p1; }
    }
    const wg = new THREE.BufferGeometry(); wg.setAttribute('position', new THREE.Float32BufferAttribute(wp, 3));
    const wl = new THREE.LineSegments(wg, PM.wire); wl.frustumCulled = false; grp.add(wl);
  }
  const lamps = [];
  const spot = (x, z, rot) => { const g = new THREE.Group(); g.position.set(x, hAt(x, z), z); g.rotation.y = rot; grp.add(g); return g; };
  const cross = (k, o) => { const n = plan.node(k), w = (a, b) => Math.max(n.on[a]?.w || 0, n.on[b]?.w || 0); signalProps(spot(n.x, n.z, plan.nodeRot(n)), w(0, 2), w(1, 3), { lamps, ...o }); return n; };
  // 정류장: 가까운 길의 가장자리에, 길 쪽을 보고
  const stop = (x, z, stage) => {
    const [px, pz] = plan.base(x, z); let b = null, be = null;
    for (const e of plan.shown) { if (e.kind !== 'road') continue; const n = plan.near(e, px, pz); if (!b || n[0] < b[0]) { b = n; be = e; } }
    if (!b) { stopProps(spot(px, pz, 0), stage); return [px, pz]; }
    const c = ((px - b[1]) * b[4] + (pz - b[2]) * b[5] >= 0 ? 1 : -1) * (be.w / 2 + 1.2), p = facing(be, b[3], c);
    stopProps(spot(p[0], p[1], p[2]), stage);
    return p;
  };
  // 다 지은 신호등: 네 모서리 기둥 + 길 위로 뻗은 가로대 + 가로형 3구 신호등 (빨강·노랑·초록)
  for (const [node, sg] of Object.entries(extra.signals || {})) cross(node, { off: sg.off, stage: 99 });
  // 공사 중인 신호등·정류장: 단계에 따라
  for (const w of works) {
    if (!w.project) continue;
    if (w.type === 'signal') {
      const n = cross(w.node, { off: 0, stage: w.stage, blink: w.stage >= 7 }), r = Math.max(6, ...n.on.map(s => s?.w || 0)) / 2 + 2.2;
      for (let k = 0; k < 14; k++) { const an = k / 14 * Math.PI * 2; cones.push([n.x + Math.cos(an) * r, n.z + Math.sin(an) * r]); }
    } else if (w.type === 'busstop') {
      const [x, z] = stop(w.x, w.z, w.stage);
      for (const [dx, dz] of [[-2, -1.2], [2, -1.2], [-2, 1.2], [2, 1.2]]) cones.push([x + dx, z + dz]);
    }
  }
  for (const st of extra.stops || []) if (st.built) stop(st.pos[0], st.pos[1], 99);
  inst(PG.cone, PM.cone, cones, ([x, z], p, s) => { p.set(x, hAt(x, z), z); s.set(1, 1, 1); });
  return { grp, crowns, nTrees: trees.length, lamps, treePos: trees };
}
