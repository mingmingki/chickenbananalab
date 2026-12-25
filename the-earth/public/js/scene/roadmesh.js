// 도로를 진짜 입체로: 아스팔트 노면(차선·정지선·횡단보도·맨홀), 턱이 있는 보도(보도블록·연석),
// 흙길·자갈길·돌길과 오솔길·광장 바닥. 겉면의 결은 surface.js, 마당·밭 같은 나머지 바닥은 groundmesh.js.
// 길의 굽이는 마을 짜임(townplan.js)의 선을 그대로 따른다.
import * as THREE from 'three';
import { ROAD_STYLE } from './roads.js';
import { atLine } from './way.js';
import { surfaceMat } from './surface.js';

// 높이: 노면은 땅에서 0.5m, 보도는 그보다 15cm 높다
export const L0 = 0.5;
const CURB = 0.15;
function lcg(seed) { return () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; }; }
/** 눈: 차선 색을 흰빛으로 섞는다 (u.value 0..1) */
function snowy(mat, u, k) {
  mat.onBeforeCompile = sh => {
    sh.uniforms.uSnow = u;
    sh.fragmentShader = 'uniform float uSnow;\n' + sh.fragmentShader.replace('#include <map_fragment>', `#include <map_fragment>\n  diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.60, 0.63, 0.67), clamp(uSnow * ${k.toFixed(2)}, 0.0, 0.9));`);
  };
  mat.customProgramCacheKey = () => 'roadsnow' + k;
  return mat;
}
export const markMat = snow => snowy(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.6, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 }), snow, 0.5);
/** 겉면마다 가장자리가 들쭉날쭉 섞이는 폭 (m) */
export const RAG = { trail: 1.0, dirt: 1.3, mud: 1.4, gravel: 0.9, cobble: 0.55, walk: 0.14, yard: 0.9, court: 0.7, pad: 1.0, slab: 0.25, lawn: 0.8, garden: 0.5, field: 1.1, paddy: 0.9 };

// ── 기하 ──
export class GB {
  constructor(color = 0) { this.p = []; this.uv = []; this.c = color ? [] : null; this.cn = color; this.i = []; }
  get n() { return this.p.length / 3; }
  geo() {
    if (!this.i.length) return null;
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(this.p, 3));
    g.setAttribute('uv', new THREE.Float32BufferAttribute(this.uv, 2));
    if (this.c) g.setAttribute('color', new THREE.Float32BufferAttribute(this.c, this.cn));
    g.setIndex(this.i);
    g.computeVertexNormals();
    return g;
  }
  quads(base, n, m, h) {
    const v = (i, j) => base + i * (m + 1) + j;
    for (let i = 0; i < n; i++) for (let j = 0; j < m; j++) {
      if (h) this.i.push(v(i, j), v(i, j + 1), v(i + 1, j), v(i + 1, j), v(i, j + 1), v(i + 1, j + 1));
      else this.i.push(v(i, j), v(i + 1, j), v(i, j + 1), v(i + 1, j), v(i + 1, j + 1), v(i, j + 1));
    }
  }
}
/** 길을 따라 가는 띠 (s: 길 위 거리, c: 길 중심에서 옆으로). uv = [길을 따라 간 거리, 폭 방향 0..1] */
export function strip(B, e, s0, s1, c0, c1, lift, hF, col = null, step = 4) {
  if (s1 - s0 < 0.01) return;
  const n = Math.max(1, Math.ceil((s1 - s0) / step)), m = c1 - c0 > 7 ? 2 : 1, base = B.n;
  for (let i = 0; i <= n; i++) {
    const s = s0 + (s1 - s0) * i / n, p = atLine(e, s);
    for (let j = 0; j <= m; j++) {
      const c = c0 + (c1 - c0) * j / m, x = p[0] + p[2] * c, z = p[1] + p[3] * c;
      B.p.push(x, hF(x, z) + lift, z); B.uv.push(s, j / m);
      if (B.c) B.c.push(col[0], col[1], col[2]);
    }
  }
  B.quads(base, n, m, e.h);
}
/** 땅빛의 얼룩: 같은 무늬가 되풀이돼 보이지 않게 자리마다 밝기를 조금 달리한다 */
const tone = (x, z) => 0.96 + 0.06 * Math.sin(x * 0.11 + z * 0.07) + 0.05 * Math.sin(z * 0.19 - x * 0.05);
/** 풀밭과 맞물리는 띠 (흙길·자갈길·돌길·오솔길): 폭이 들쭉날쭉하다. rag = 가장자리가 섞이는 폭(m), to = 어디까지(m) */
export function softStrip(B, e, w, lift, hF, rag, { flare0 = 0, flare1 = 0, fade0 = 0, fade1 = 0, seed = 1, rough = 0.1, to = e.len } = {}) {
  const n = Math.max(2, Math.ceil(to / 2.5)), base = B.n, al = [0, 1, 1, 1, 0], m = 4;
  for (let i = 0; i <= n; i++) {
    const s = to * i / n, p = atLine(e, s), k = 1 + flare0 * Math.exp(-s / 5) + flare1 * Math.exp(-(e.len - s) / 5);
    const a = Math.min(1, fade0 ? s / fade0 : 1, fade1 ? (e.len - s) / fade1 : 1, to < e.len ? (to - s) / 3 : 1);
    for (let j = 0; j <= m; j++) {
      const wob = 1 + rough * (Math.sin(s * 0.31 + seed * 9 + (j < 2 ? 0 : 4)) + 0.6 * Math.sin(s * 0.83 + seed * 5 + (j < 2 ? 2 : 0))), hw = w / 2 * k * wob, o = Math.min(rag / 2, hw * 0.45);
      const c = [-hw - o, -hw + o, 0, hw - o, hw + o][j], x = p[0] + p[2] * c, z = p[1] + p[3] * c;
      B.p.push(x, hF(x, z) + lift, z); B.uv.push(s, c / (2 * hw) + 0.5);
      const q = tone(x, z); B.c.push(q, q, q * 0.99, al[j] * Math.max(0, a));
    }
  }
  B.quads(base, n, m, e.h);
}
/** 둥근 바닥 (길이 만나는 곳·광장·마당·밭): ring = [[각, 반지름], …]. uv·col 을 주면 그 자리 값으로 */
export function softBlob(B, x0, z0, ring, lift, hF, rag, { uv = null, col = null } = {}) {
  const base = B.n, n = ring.length, m = 2 + Math.ceil(Math.max(...ring.map(r => r[1])) / 5);
  for (let i = 0; i <= n; i++) {
    const [a, r] = ring[i % n], c = Math.cos(a), s = Math.sin(a), o = Math.min(rag / 2, r * 0.45);
    for (let j = 0; j <= m; j++) {
      const q = j < m ? (r - o) * j / (m - 1) : r + o, x = x0 + c * q, z = z0 + s * q; B.p.push(x, hF(x, z) + lift, z);
      if (uv) { const u = uv(x, z); B.uv.push(u[0], u[1]); } else B.uv.push(0, 9);
      const k = tone(x, z); if (col) B.c.push(col.r, col.g, col.b, j < m ? 1 : 0); else B.c.push(k, k, k * 0.99, j < m ? 1 : 0);
    }
  }
  B.quads(base, n, m, false);
}
/** 세로 벽 (연석 면): 길 쪽(inward) 또는 바깥쪽을 바라본다 */
function wall(B, e, s0, s1, c, lo, hi, hF, inward) {
  if (s1 - s0 < 0.01) return;
  const n = Math.max(1, Math.ceil((s1 - s0) / 4)), base = B.n;
  for (let i = 0; i <= n; i++) {
    const s = s0 + (s1 - s0) * i / n, p = atLine(e, s), x = p[0] + p[2] * c, z = p[1] + p[3] * c, y = hF(x, z);
    B.p.push(x, y + lo, z, x, y + hi, z);
    B.uv.push(s, y + lo, s, y + hi);
  }
  // 길 쪽을 보게: 가로길은 c>0 이면 뒤집고, 세로길은 c<0 이면 뒤집는다 (바깥쪽이면 반대로)
  let flip = e.h ? c > 0 : c < 0;
  if (!inward) flip = !flip;
  for (let i = 0; i < n; i++) {
    const l0 = base + i * 2, h0 = l0 + 1, l1 = l0 + 2, h1 = l0 + 3;
    if (!flip) B.i.push(l0, l1, h0, l1, h1, h0); else B.i.push(l0, h0, l1, l1, h0, h1);
  }
}

const WHITE = [0.93, 0.93, 0.9], YELLOW = [0.95, 0.75, 0.18], IRON = [0.2, 0.2, 0.21];
const hashK = k => { let h = 7; for (const ch of k) h = (h * 31 + ch.charCodeAt(0)) % 2147483647; return h || 1; };

/**
 * 도로 입체 메시. plan: 마을 짜임, hF(x, z): 그린 자리의 땅 높이, signals: 신호등 교차로.
 * 반환: { grp, snow } — snow.value 를 바꾸면 노면에 눈이 덮인다.
 */
export function buildRoadMeshes(plan, hF, env, { signals = {}, era = 0 } = {}) {
  const grp = new THREE.Group(), snow = { value: 0 }; env = { ...env, snow };
  // 지금 공사 중인 구간은 메시를 비워 둔다 (지면 그림의 공사 표시가 보이게)
  const busy = new Set(plan.works.map(o => o.w.segs[o.ws.i]));
  const B = { trail: new GB(4), dirt: new GB(4), gravel: new GB(4), cobble: new GB(4), plaza: new GB(4), walk: new GB(4), asphalt: new GB(), paver: new GB(), curb: new GB(), mark: new GB(3) };
  const roadAt = (q, d) => { const s = q.on[d]; return s && s.kind === 'road' ? s : null; };
  const sig = new Set(Object.keys(signals || {}));
  const SOFT = ['dirt', 'gravel', 'cobble'], hub = plan.plaza;
  // 오솔길·밭길·마을 밖으로 나가는 길
  for (const e of plan.lanes) {
    const sd = e.X[0] * 0.13 % 7;
    if (e.kind === 'path') softStrip(B.trail, e, e.w, L0 - 0.03, hF, RAG.trail, { seed: sd, rough: 0.12, flare1: 0.7 });
    else if (e.kind === 'walk') softStrip(B.walk, e, e.w, L0 - 0.02, hF, RAG.walk, { seed: sd, rough: 0 });
    else if (e.kind === 'lane') softStrip(B.dirt, e, e.w, L0 - 0.02, hF, RAG.dirt, { seed: sd, rough: 0.09, flare1: 0.8 });
    else softStrip(B[e.gr ? 'gravel' : 'dirt'], e, e.w, L0 - 0.02, hF, RAG.dirt, { seed: sd, rough: 0.07, fade1: e.len * 0.4 });
  }
  const list = plan.shown.filter(e => !busy.has(e.key)).sort((a, b) => a.gr - b.gr);
  for (const e of list) {
    const gr = e.gr, st = ROAD_STYLE[gr], q0 = e.q0, q1 = e.q1, sd = (e.i * 3.1 + e.j * 7.7 + (e.h ? 1 : 0)) % 7;
    const fl = q => (plan.crossing(q) ? 0.55 : 0), end = q => (q.deg === 1 ? 16 : 0);
    if (e.kind === 'path') { softStrip(B.trail, e, e.w, L0 - 0.02, hF, RAG.trail, { seed: sd, rough: 0.14, flare0: fl(q0), flare1: fl(q1), fade0: end(q0), fade1: end(q1) }); continue; }
    const lift = L0 + gr * 0.006 + (e.h ? 0.002 : 0);
    if (gr <= 2) {
      if (gr) softStrip(B.trail, e, e.w + 1.5, L0 - 0.01, hF, 1.7, { seed: sd + 1, rough: 0.07, flare0: fl(q0), flare1: fl(q1) });   // 길섶의 흙
      softStrip(B[SOFT[gr]], e, e.w, lift, hF, RAG[SOFT[gr]], { seed: sd, rough: [0.08, 0.06, 0.035][gr], flare0: fl(q0), flare1: fl(q1), fade0: end(q0), fade1: end(q1) });
      continue;
    }
    // 포장도로·대로
    const [da, db] = e.h ? [1, 3] : [0, 2], len = e.len;                  // 옆길 방향: 가로길 = 남·북, 세로길 = 동·서
    const across = (q, c) => roadAt(q, c > 0 ? da : db), cw = q => Math.max(across(q, 1)?.w || 0, across(q, -1)?.w || 0), cw0 = cw(q0), cw1 = cw(q1);
    strip(B.asphalt, e, 0, len, -e.w / 2, e.w / 2, lift, hF);
    // 보도: 양쪽, 옆길이 갈라지는 교차로에서는 끊긴다
    for (const c of [-1, 1]) {
      const x0 = across(q0, c), x1 = across(q1, c), a0 = x0 ? x0.w / 2 : 0, a1 = len - (x1 ? x1.w / 2 : 0), sl = L0 + CURB + (e.h ? 0 : 0.003);
      strip(B.paver, e, a0, a1, c > 0 ? e.w / 2 : -e.w / 2 - st.side, c > 0 ? e.w / 2 + st.side : -e.w / 2, sl, hF);
      wall(B.curb, e, a0, a1, c * e.w / 2, lift, sl, hF, true);
      wall(B.curb, e, a0, a1, c * (e.w / 2 + st.side), 0.3, sl, hF, false);
    }
    // ── 노면 표시 ──
    const ml = lift + 0.012, w = e.w;
    const paved = q => Math.max(across(q, 1)?.gr ?? -1, across(q, -1)?.gr ?? -1) >= 3;
    const cross0 = cw0 > 0 && paved(q0) || sig.has(`${q0.i},${q0.j}`), cross1 = cw1 > 0 && paved(q1) || sig.has(`${q1.i},${q1.j}`);
    const la = cw0 / 2 + (cross0 ? 5.2 : cw0 ? 0.8 : 0), lb = len - cw1 / 2 - (cross1 ? 5.2 : cw1 ? 0.8 : 0);
    const line = (c, wd, col, dash = 0, gap = 0) => {
      if (!dash) { strip(B.mark, e, la, lb, c - wd / 2, c + wd / 2, ml, hF, col, 4); return; }
      for (let a = la; a < lb; a += dash + gap) strip(B.mark, e, a, Math.min(lb, a + dash), c - wd / 2, c + wd / 2, ml, hF, col, 4);
    };
    if (gr >= 4) {
      line(-0.17, 0.15, YELLOW); line(0.17, 0.15, YELLOW);
      line(-w / 4, 0.14, WHITE, 3, 5); line(w / 4, 0.14, WHITE, 3, 5);
      line(-w / 2 + 0.35, 0.15, WHITE); line(w / 2 - 0.35, 0.15, WHITE);
    } else line(0, 0.15, YELLOW);
    // 횡단보도와 정지선
    for (const [end1, on, c0] of [[0, cross0, cw0], [1, cross1, cw1]]) {
      if (!on) continue;
      const from = end1 ? len - c0 / 2 - 1.2 - 3.2 : c0 / 2 + 1.2;
      for (let c = -w / 2 + 0.55; c < w / 2 - 0.4; c += 1.0) strip(B.mark, e, from, from + 3.2, c, c + 0.5, ml, hF, WHITE, 6);
      // 정지선: 교차로로 들어오는 차선 쪽 절반 (오른쪽 통행)
      const sl = end1 ? from - 1.0 : from + 3.2 + 0.6, into = e.h ? (end1 ? 1 : -1) : (end1 ? -1 : 1);
      strip(B.mark, e, sl, sl + 0.45, into > 0 ? 0.3 : -w / 2 + 0.2, into > 0 ? w / 2 - 0.2 : -0.3, ml, hF, WHITE, 6);
    }
    // 맨홀 뚜껑
    const r = lcg(hashK(e.key));
    for (let a = la + 8 + r() * 20; a < lb - 3; a += 30 + r() * 25) { const c = (r() < 0.5 ? -1 : 1) * w / 4 * (0.7 + r() * 0.5); strip(B.mark, e, a, a + 0.7, c - 0.35, c + 0.35, ml - 0.004, hF, IRON, 6); }
  }
  // 물을 건너는 자리: 돌다리 (양옆에 낮은 난간돌)
  for (const e of list) for (const [a, b] of e.bridges || []) {
    const w = e.w / 2 + (ROAD_STYLE[e.gr].side || 0) + 0.45, top = L0 + 0.95;
    if (e.gr < 3) strip(B.paver, e, a, b, -w, w, L0 - 0.012, hF);
    for (const c of [-1, 1]) {
      wall(B.curb, e, a, b, c * (w - 0.45), L0, top, hF, true); wall(B.curb, e, a, b, c * w, -1.6, top, hF, false);
      strip(B.curb, e, a, b, c > 0 ? w - 0.45 : -w, c > 0 ? w : -w + 0.45, top, hF);
    }
  }
  // 길이 만나는 곳: 모퉁이가 닳아 둥글게 넓어진 자리
  for (const q of plan.nodes()) {
    if (!plan.crossing(q) || !q.i && !q.j && hub.r) continue;
    const rs = q.on.filter(s => s && s.kind === 'road'); if (!rs.length) continue;
    const gr = Math.max(...rs.map(s => s.gr)), w = Math.max(...rs.map(s => s.w));
    if (gr >= 3) continue;
    const ring = []; for (let n = 0; n < 18; n++) { const a = n / 18 * Math.PI * 2; ring.push([a, w * 0.72 * (1 + 0.12 * Math.sin(a * 3 + q.x) + 0.08 * Math.sin(a * 2 + q.z))]); }
    if (gr) softBlob(B.trail, q.x, q.z, ring.map(([a, r]) => [a, r + 0.8]), L0 - 0.008, hF, 1.7);
    softBlob(B[['trail', 'gravel', 'cobble'][gr]], q.x, q.z, ring, L0 + gr * 0.006 + 0.003, hF, RAG[['trail', 'gravel', 'cobble'][gr]]);
  }
  // 광장 바닥: 처음엔 다져진 흙, 나중엔 자갈·돌
  const k = era >= 4 ? 2 : Math.max(0, Math.min(2, hub?.gr ?? 0));
  const base = ['trail', 'gravel', 'cobble'][k];
  if (hub?.r) {
    if (k) softBlob(B.trail, hub.x, hub.z, hub.pts.map(([a, r]) => [a, r + 1]), L0 - 0.01, hF, 1.9);
    softBlob(B.plaza, hub.x, hub.z, hub.pts, hub.gr >= 3 ? L0 - 0.005 : L0 + 0.016, hF, RAG[base]);
  }
  const ORDER = { paver: 0, asphalt: 0, curb: 0, trail: 2, dirt: 2.1, gravel: 2.2, cobble: 2.3, plaza: 2.4, mark: 3 };
  for (const [name, b] of Object.entries(B)) {
    const g = b.geo();
    if (!g) continue;
    const m = new THREE.Mesh(g, name === 'mark' ? markMat(snow) : surfaceMat(name === 'plaza' ? base : name, env));
    m.renderOrder = ORDER[name] ?? 2;
    m.userData.road = true;
    grp.add(m);
  }
  return { grp, snow };
}
