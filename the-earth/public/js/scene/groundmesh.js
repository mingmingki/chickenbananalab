// 길 말고 나머지 바닥: 마당 · 집 둘레 · 텃밭 · 밭과 논 · 모닥불 자리 · 길 공사 구간. 겉면의 결은 surface.js.
// 예전엔 마을 땅 전체를 그림 한 장(1m 에 점 한두 개)에 칠해 덮어서 가까이 가면 뿌옜다 → 이제 모양마다 그물을 깔고 점마다 셈해서 칠한다.
import * as THREE from 'three';
import { GB, RAG, L0, softBlob, softStrip, strip, markMat } from './roadmesh.js';
import { ROAD_STYLE } from './roads.js';
import { surfaceMat } from './surface.js';
import { yardPoly, yardKind } from './buildings.js';
import { atLine } from './way.js';

const TAU = Math.PI * 2, hash = k => { const v = Math.sin(k * 12.9898) * 43758.5453; return v - Math.floor(v); };
const ring = (hw, hd, p = 5, n = 32) => Array.from({ length: n }, (_, i) => { const a = i / n * TAU, c = Math.abs(Math.cos(a)) / hw, s = Math.abs(Math.sin(a)) / hd; return [a, 1 / Math.pow(c ** p + s ** p, 1 / p)]; });
const C = h => new THREE.Color(h);
// 작물: 봄엔 싹, 여름엔 무성하고, 가을엔 누렇고, 겨울엔 빈 밭
const FIELD = { 봄: [0.42, ['#7f9a45', '#8fa352']], 여름: [0.95, ['#5b7a30', '#74883c']], 가을: [0.88, ['#b39a50', '#a58c44']], 겨울: [0, ['#83735a', '#766750']] };
const PADDY = { 봄: [0.36, '#7fa648', 1], 여름: [0.95, '#77a43c', 0], 가을: [0.95, '#d0ad52', 0], 겨울: [0, '#85765b', 0] };

/**
 * plan: 마을 짜임 · vis: 그린 자리의 건물들 · env: { T, ax, snow } · kindOf(type): 건물 쓰임새
 * rice: 벼농사 고장 · dry: 메마른 고장 (집 둘레에만 풀밭을 가꾼다) · season: '봄'… 반환: { grp, shapes } — shapes 는 풀이 나면 안 되는 자리 [x, z, [[각, 반지름]…]]
 */
export function buildGround(plan, vis, hF, env, { era = 0, season = '여름', rice = false, dry = false, kindOf = () => null } = {}) {
  const grp = new THREE.Group(), B = {}, shapes = [];
  const b4 = k => (B[k] ||= new GB(4)), lay = (k, x, z, r, lift, o, rag = RAG[k]) => { softBlob(b4(k), x, z, r, L0 + lift, hF, rag, o); shapes.push([x, z, r]); };
  const [fg, fc] = FIELD[season] || FIELD.여름, [pg, pc, wet] = PADDY[season] || PADDY.여름;
  // 밭과 논: 둘레의 밭둑 + 이랑 방향으로 돌린 자리(uv)
  for (const { b, x, z, rot, pts } of plan.farms) {
    const r = pts.map(([px, pz]) => [Math.atan2(pz - z, px - x), Math.hypot(px - x, pz - z)]);
    const t = rot + (hash(b.id * 31 + 17) - 0.5) * (rice ? 0.2 : 1.2), c = Math.cos(t), s = Math.sin(t), ox = hash(b.id * 9) * 90, oz = hash(b.id * 41) * 90, uv = (X, Z) => [(X - x) * c - (Z - z) * s + ox, (X - x) * s + (Z - z) * c + oz];
    softBlob(b4('trail'), x, z, r.map(([a, q]) => [a, q + 1.1]), L0 - 0.055, hF, 2.2);
    if (!b.done) lay('mud', x, z, r, -0.05);
    else lay(rice ? 'paddy' : 'field', x, z, r, -0.05, { uv, col: C(rice ? pc : fc[hash(b.id) < 0.5 ? 0 : 1]) });
  }
  for (const b of vis) {
    if (b.type === 'farm') continue;
    if (b.type === 'campfire') { if (b.done && !plan.plaza?.r) lay('trail', b.x, b.z, ring(6.5, 6, 2, 20).map(([a, r], i) => [a, r * (0.85 + 0.3 * hash(b.id + i * 7))]), -0.06, undefined, 6); continue; }
    // 건물이 틀어 앉은 만큼 돌린다
    const c = Math.cos(b.rot), s = Math.sin(b.rot), at = (lx, lz) => [b.x + lx * c + lz * s, b.z - lx * s + lz * c], turn = r => r.map(([a, q]) => [a - b.rot, q]);
    if (yardKind(b)) {
      // 옛 집 마당 (담장은 buildings.js 가 세운다) + 한쪽에 텃밭
      const yp = yardPoly(b), side = hash(b.id * 29) < 0.5 ? -1 : 1, reach = Math.min(...yp.filter(([x, z]) => x * side > 0 && Math.abs(z) < Math.abs(x) * 0.9).map(([x]) => Math.abs(x)), 99), gw = Math.min(1.7, (reach - b.w / 2 - 1) / 2);
      lay(era >= 4 ? 'court' : 'yard', b.x, b.z, turn(yp.map(([x, z]) => [Math.atan2(z, x), Math.hypot(x, z)])), -0.05);
      if (hash(b.id * 23) < 0.7 && gw > 0.75) {
        const [gx, gz] = at(side * (b.w / 2 + 0.5 + gw), 0);
        const inside = l => [[-gw, l], [gw, l], [-gw, -l], [gw, -l]].every(([x, z]) => { const px = side * (b.w / 2 + 0.5 + gw) + x; let o = false; yp.forEach(([x1, z1], i) => { const [x2, z2] = yp[(i + 1) % yp.length]; if ((z1 > z) !== (z2 > z) && px < (x2 - x1) * (z - z1) / (z2 - z1) + x1) o = !o; }); return o; });
        const gl = [2.6, 2.1, 1.6, 1.2].find(inside); if (!gl) continue;
        lay('garden', gx, gz, turn(ring(gw, gl, 7, 24)), -0.043, { uv: (X, Z) => [(X - gx) * s + (Z - gz) * c, ((X - gx) * c - (Z - gz) * s) * 1.5], col: C(season === '겨울' ? '#7d6c52' : season === '가을' ? '#8a8a3c' : '#5a7a2e') });
      }
    } else {
      const w = b.w / 2 + 2.4, d = b.d / 2 + 2.4, kind = kindOf(b.type), trim = era >= 4;
      if (trim && dry && (kind === 'home' || kind === 'civic')) lay('lawn', b.x, b.z, turn(ring(w + 2.5, d + 2.5)), -0.055);
      lay(trim ? 'slab' : 'pad', b.x, b.z, turn(ring(w, d, trim ? 14 : 5, trim ? 48 : 32)), -0.045);
    }
  }
  // 길 공사: 파헤친 흙 위에 새 노면이 앞에서부터 깔린다. 다음 구간은 주황 측량 표시
  const mark = new GB(3), OR = [0.95, 0.35, 0.06], pz = plan.plaza, off = (e, s) => { const p = atLine(e, s); return !pz?.r || Math.hypot(p[0] - pz.x, p[1] - pz.z) > pz.r * 1.1; };   // 광장 안에는 표시하지 않는다
  for (const { w, ws } of plan.works) {
    const st = ROAD_STYLE[w.grade], e = plan.edge(w.segs[ws.i]);
    if (!st) continue;
    softStrip(b4('mud'), e, st.w + 1.2, L0 - 0.02, hF, RAG.mud, { seed: e.i + e.j * 3, rough: 0.05 });
    const to = e.len * ws.frac, k = ['dirt', 'gravel', 'cobble', 'gravel', 'gravel'][w.grade];
    if (to > 2) softStrip(b4(k), e, st.w * 0.94, L0 - 0.005, hF, RAG[k], { seed: e.i, rough: 0.03, to });
    for (let j = ws.i + 1; j < w.segs.length; j++) { const f = plan.edge(w.segs[j]); for (const c of [-1, 1]) for (let a = 1; a < f.len - 1; a += 4.5) if (off(f, a)) strip(mark, f, a, a + 1.4, c * st.w / 2 - 0.09, c * st.w / 2 + 0.09, L0 + 0.03, hF, OR, 4); }
  }
  const ORDER = { trail: 1, lawn: 1.1, yard: 1.2, court: 1.2, pad: 1.3, slab: 1.3, field: 1.4, paddy: 1.4, garden: 1.5, mud: 2.34 };
  for (const [k, g] of Object.entries(B)) {
    const m = new THREE.Mesh(g.geo(), surfaceMat(k, env, { grow: k === 'paddy' ? pg : k === 'garden' ? (season === '겨울' ? 0 : 0.8) : fg, wet: k === 'paddy' ? wet : 0 }));
    m.renderOrder = ORDER[k] ?? 2.36; grp.add(m);
  }
  const mg = mark.geo(); if (mg) { const m = new THREE.Mesh(mg, markMat(env.snow)); m.renderOrder = 3; grp.add(m); }
  return { grp, shapes };
}
