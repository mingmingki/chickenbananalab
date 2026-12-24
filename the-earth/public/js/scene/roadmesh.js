// 도로를 진짜 입체로: 아스팔트 노면(차선·정지선·횡단보도·맨홀), 턱이 있는 보도(보도블록·연석),
// 흙길·자갈길·돌길과 오솔길·광장 바닥. 지면 캔버스(멀리서 보는 그림) 위에 얹혀, 가까이 가도 선이 또렷하다.
// 길의 굽이는 마을 짜임(townplan.js)의 선을 그대로 따른다.
import * as THREE from 'three';
import { ROAD_STYLE } from './roads.js';
import { atLine } from './way.js';

// 높이: 지면 막(+0.45) 바로 위에 노면, 보도는 15cm 높다
const L0 = 0.5, CURB = 0.15;

// ── 결이 있는 타일 그림 (한 번만 만든다) ──
let TEX = null;
function lcg(seed) { return () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; }; }
function canvasTex(S, draw) {
  const c = document.createElement('canvas'); c.width = c.height = S;
  draw(c.getContext('2d'), S);
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return t;
}
function grain(g, S, [r, gg, b], amp, seed) {
  const im = g.getImageData(0, 0, S, S), d = im.data, rn = lcg(seed);
  for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) {
    const i = (y * S + x) * 4, n = (rn() - 0.5) * amp;
    d[i] = Math.max(0, Math.min(255, d[i] + n)); d[i + 1] = Math.max(0, Math.min(255, d[i + 1] + n)); d[i + 2] = Math.max(0, Math.min(255, d[i + 2] + n));
  }
  g.putImageData(im, 0, 0);
  void r; void gg; void b;
}
function textures() {
  if (TEX) return TEX;
  TEX = {
    // 아스팔트 (5m): 골재 알갱이, 땜질 자국, 가는 균열
    asphalt: canvasTex(256, (g, S) => {
      g.fillStyle = '#3e4146'; g.fillRect(0, 0, S, S);
      const r = lcg(11);
      // 얼룩은 아주 옅게 (반복 무늬가 눈에 띄지 않게)
      for (let i = 0; i < 9; i++) { g.fillStyle = `rgba(${r() < 0.5 ? '25,27,30' : '85,87,90'},${0.025 + r() * 0.03})`; g.beginPath(); g.ellipse(r() * S, r() * S, 12 + r() * 40, 8 + r() * 30, r() * 3, 0, Math.PI * 2); g.fill(); }
      grain(g, S, [0, 0, 0], 22, 7);
      for (let i = 0; i < 900; i++) { g.fillStyle = r() < 0.6 ? 'rgba(170,170,165,0.55)' : 'rgba(15,15,15,0.5)'; g.fillRect(r() * S, r() * S, 1, 1); }
      g.strokeStyle = 'rgba(18,18,20,0.55)'; g.lineWidth = 1;
      for (let k = 0; k < 3; k++) { let x = r() * S, y = r() * S; g.beginPath(); g.moveTo(x, y); for (let s = 0; s < 14; s++) { x += (r() - 0.5) * 14; y += (r() - 0.3) * 10; g.lineTo(x, y); } g.stroke(); }
    }),
    // 보도블록 (4m, 50cm 블록): 블록마다 색이 조금씩 다르고 줄눈이 있다
    paver: canvasTex(256, (g, S) => {
      const r = lcg(23), n = 8, t = S / n;
      g.fillStyle = '#8f8a82'; g.fillRect(0, 0, S, S);
      for (let j = 0; j < n; j++) for (let i = 0; i < n * 2; i++) {
        const off = (j % 2) * t / 2, x = i * t - off, k = 0.95 + r() * 0.08;
        g.fillStyle = `rgb(${Math.round(196 * k)},${Math.round(190 * k)},${Math.round(181 * k)})`;
        g.fillRect(x + 1.5, j * t + 1.5, t - 3, t - 3);
      }
      grain(g, S, [0, 0, 0], 12, 29);
    }),
    // 돌길 (3m): 둥근 돌
    cobble: canvasTex(256, (g, S) => {
      g.fillStyle = '#4c463e'; g.fillRect(0, 0, S, S);
      const r = lcg(31), n = 11, t = S / n;
      for (let j = 0; j <= n; j++) for (let i = 0; i <= n; i++) {
        const cx = (i + (j % 2) * 0.5) * t + (r() - 0.5) * 3, cy = j * t + (r() - 0.5) * 3, v = 118 + r() * 50;
        g.fillStyle = `rgb(${v},${v - 6},${v - 14})`;
        g.beginPath(); g.ellipse(cx, cy, t * 0.44, t * 0.4, r() * 3, 0, Math.PI * 2); g.fill();
        g.fillStyle = 'rgba(255,255,255,0.12)'; g.beginPath(); g.ellipse(cx - 2, cy - 3, t * 0.22, t * 0.14, 0, 0, Math.PI * 2); g.fill();
        // 가장자리를 이어 붙여도 이음매가 안 보이게 반대편에도
        if (i === 0 || j === 0) { g.fillStyle = `rgb(${v},${v - 6},${v - 14})`; g.beginPath(); g.ellipse(cx + (i === 0 ? S : 0), cy + (j === 0 ? S : 0), t * 0.44, t * 0.4, 0, 0, Math.PI * 2); g.fill(); }
      }
      grain(g, S, [0, 0, 0], 14, 37);
    }),
    // 자갈길 (4m)
    gravel: canvasTex(256, (g, S) => {
      g.fillStyle = '#968f82'; g.fillRect(0, 0, S, S);
      const r = lcg(41);
      for (let i = 0; i < 2600; i++) { const v = 90 + r() * 120; g.fillStyle = `rgba(${v},${v - 4},${v - 10},0.8)`; g.fillRect(r() * S, r() * S, 1 + r() * 2, 1 + r() * 2); }
      grain(g, S, [0, 0, 0], 16, 43);
    }),
    // 흙길 (6m, v = 길 폭 방향 0..1): 바퀴 자국 두 줄
    dirt: canvasTex(256, (g, S) => {
      g.fillStyle = '#9c8563'; g.fillRect(0, 0, S, S);
      const r = lcg(53);
      // 바퀴 자국: 곧은 줄이 아니라 얕고 깊은 자리가 얼룩얼룩 이어진다
      for (const v of [0.32, 0.68]) for (let x = 0; x < S; x += 4) { const y = v * S + Math.sin(x / S * Math.PI * 4 + v * 9) * 5, a = 0.05 + 0.10 * (0.5 + 0.5 * Math.sin(x / S * Math.PI * 6 + v * 20)) * (0.6 + r() * 0.8); g.fillStyle = `rgba(80,60,38,${a})`; g.fillRect(x, y - 8, 4, 16); g.fillStyle = `rgba(80,60,38,${a * 0.6})`; g.fillRect(x, y - 14, 4, 28); }
      for (let i = 0; i < 700; i++) { g.fillStyle = r() < 0.5 ? 'rgba(70,52,30,0.35)' : 'rgba(210,190,150,0.3)'; g.fillRect(r() * S, r() * S, 2, 2); }
      for (let i = 0; i < 40; i++) { g.fillStyle = 'rgba(92,120,60,0.55)'; g.fillRect(r() * S, S * 0.47 + (r() - 0.5) * 18, 2, 3); }
      grain(g, S, [0, 0, 0], 18, 59);
    }),
    // 오솔길 (5m): 발길에 다져진 맨흙, 가장자리는 풀에 묻힌다
    trail: canvasTex(256, (g, S) => {
      g.fillStyle = '#9f8862'; g.fillRect(0, 0, S, S);
      const r = lcg(71);
      for (let i = 0; i < 26; i++) { g.fillStyle = r() < 0.5 ? 'rgba(120,96,64,0.16)' : 'rgba(196,174,134,0.16)'; g.beginPath(); g.ellipse(r() * S, r() * S, 10 + r() * 34, 6 + r() * 16, 0, 0, Math.PI * 2); g.fill(); }
      for (let i = 0; i < 800; i++) { g.fillStyle = r() < 0.5 ? 'rgba(78,58,34,0.32)' : 'rgba(214,196,158,0.3)'; g.fillRect(r() * S, r() * S, 1 + r() * 2, 1 + r() * 2); }
      grain(g, S, [0, 0, 0], 18, 73);
    }),
    // 연석·콘크리트
    curb: canvasTex(64, (g, S) => { g.fillStyle = '#bdb8ae'; g.fillRect(0, 0, S, S); grain(g, S, [0, 0, 0], 14, 61); }),
  };
  return TEX;
}

/** 눈: 노면 색을 흰빛으로 섞는다 (u.value 0..1) */
function snowy(mat, u, k) {
  mat.onBeforeCompile = sh => {
    sh.uniforms.uSnow = u;
    sh.fragmentShader = 'uniform float uSnow;\n' + sh.fragmentShader.replace('#include <map_fragment>', `#include <map_fragment>\n  diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.60, 0.63, 0.67), clamp(uSnow * ${k.toFixed(2)}, 0.0, 0.9));`);
  };
  mat.customProgramCacheKey = () => 'roadsnow' + k;
  return mat;
}

// ── 기하 ──
class GB {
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
/** 길을 따라 가는 띠 (s: 길 위 거리, c: 길 중심에서 옆으로). uv: { t } = 땅에 고정, 숫자 = 길이 방향 반복 길이(폭 방향 0..1) */
function strip(B, e, s0, s1, c0, c1, lift, hF, uv, col = null, step = 4) {
  if (s1 - s0 < 0.01) return;
  const n = Math.max(1, Math.ceil((s1 - s0) / step)), m = c1 - c0 > 7 ? 2 : 1, base = B.n;
  for (let i = 0; i <= n; i++) {
    const s = s0 + (s1 - s0) * i / n, p = atLine(e, s);
    for (let j = 0; j <= m; j++) {
      const c = c0 + (c1 - c0) * j / m, x = p[0] + p[2] * c, z = p[1] + p[3] * c;
      B.p.push(x, hF(x, z) + lift, z);
      if (typeof uv === 'number') B.uv.push(s / uv, j / m); else B.uv.push(x / uv.t, z / uv.t);
      if (B.c) B.c.push(col[0], col[1], col[2]);
    }
  }
  B.quads(base, n, m, e.h);
}
/** 땅빛의 얼룩: 같은 무늬가 되풀이돼 보이지 않게 자리마다 밝기를 조금 달리한다 */
const tone = (x, z) => 0.95 + 0.07 * Math.sin(x * 0.11 + z * 0.07) + 0.06 * Math.sin(z * 0.19 - x * 0.05) + 0.04 * Math.sin(x * 0.37 + z * 0.29);
/** 풀밭으로 번지는 띠 (흙길·자갈길·돌길·오솔길): 폭이 들쭉날쭉하고, 양 끝과 가장자리가 흐려진다 */
function softStrip(B, e, w, lift, hF, uv, { flare0 = 0, flare1 = 0, fade0 = 0, fade1 = 0, seed = 1, rough = 0.1, edge = 0.18 } = {}) {
  const n = Math.max(2, Math.ceil(e.len / 2.5)), base = B.n, cs = [-1, -1 + edge * 2, 0, 1 - edge * 2, 1], al = [0, 1, 1, 1, 0], m = 4;
  for (let i = 0; i <= n; i++) {
    const s = e.len * i / n, p = atLine(e, s), k = 1 + flare0 * Math.exp(-s / 5) + flare1 * Math.exp(-(e.len - s) / 5);
    const a = Math.min(1, fade0 ? s / fade0 : 1, fade1 ? (e.len - s) / fade1 : 1);
    for (let j = 0; j <= m; j++) {
      const wob = 1 + rough * (Math.sin(s * 0.31 + seed * 9 + (j < 2 ? 0 : 4)) + 0.6 * Math.sin(s * 0.83 + seed * 5 + (j < 2 ? 2 : 0))), c = cs[j] * w / 2 * k * wob, x = p[0] + p[2] * c, z = p[1] + p[3] * c;
      B.p.push(x, hF(x, z) + lift, z);
      if (typeof uv === 'number') B.uv.push(s / uv, (cs[j] + 1) / 2); else B.uv.push(x / uv.t, z / uv.t);
      const q = tone(x, z); B.c.push(q, q, q * 0.99, al[j] * Math.max(0, a));
    }
  }
  B.quads(base, n, m, e.h);
}
/** 둥근 바닥 (길이 만나는 곳·광장): ring = [[각, 반지름], …] */
function softBlob(B, x0, z0, ring, lift, hF, t, soft = 1.6) {
  const base = B.n, n = ring.length;
  for (let i = 0; i <= n; i++) {
    const [a, r] = ring[i % n], c = Math.cos(a), s = Math.sin(a);
    for (let j = 0; j <= 3; j++) { const q = j < 3 ? Math.max(0, r - soft) * j / 2 : r, x = x0 + c * q, z = z0 + s * q; B.p.push(x, hF(x, z) + lift, z); B.uv.push(x / t, z / t); const k = tone(x, z); B.c.push(k, k, k * 0.99, j < 3 ? 1 : 0); }
  }
  B.quads(base, n, 3, false);
}
/** 세로 벽 (연석 면): 길 쪽(inward) 또는 바깥쪽을 바라본다 */
function wall(B, e, s0, s1, c, lo, hi, hF, inward) {
  if (s1 - s0 < 0.01) return;
  const n = Math.max(1, Math.ceil((s1 - s0) / 4)), base = B.n;
  for (let i = 0; i <= n; i++) {
    const s = s0 + (s1 - s0) * i / n, p = atLine(e, s), x = p[0] + p[2] * c, z = p[1] + p[3] * c, y = hF(x, z);
    B.p.push(x, y + lo, z, x, y + hi, z);
    B.uv.push(s / 2, 0, s / 2, 0.25);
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
export function buildRoadMeshes(plan, hF, { signals = {}, era = 0 } = {}) {
  const T = textures(), grp = new THREE.Group(), snow = { value: 0 };
  // 지금 공사 중인 구간은 메시를 비워 둔다 (지면 그림의 공사 표시가 보이게)
  const busy = new Set(plan.works.map(o => o.w.segs[o.ws.i]));
  const B = { trail: new GB(4), dirt: new GB(4), gravel: new GB(4), cobble: new GB(4), plaza: new GB(4), walk: new GB(4), asphalt: new GB(), paver: new GB(), curb: new GB(), mark: new GB(3) };
  const roadAt = (q, d) => { const s = q.on[d]; return s && s.kind === 'road' ? s : null; };
  const sig = new Set(Object.keys(signals || {}));
  const SOFT = [['dirt', 6], ['gravel', 4], ['cobble', { t: 3 }]], hub = plan.plaza;
  // 오솔길·밭길·마을 밖으로 나가는 길
  for (const e of plan.lanes) {
    const sd = e.X[0] * 0.13 % 7;
    if (e.kind === 'path') softStrip(B.trail, e, e.w + 0.5, L0 - 0.03, hF, 5, { seed: sd, rough: 0.12, edge: 0.24, flare1: 0.7 });
    else if (e.kind === 'walk') softStrip(B.walk, e, e.w + 0.2, L0 - 0.02, hF, { t: 4 }, { seed: sd, rough: 0, edge: 0.05 });
    else if (e.kind === 'lane') softStrip(B.dirt, e, e.w, L0 - 0.02, hF, 6, { seed: sd, rough: 0.09, flare1: 0.8 });
    else softStrip(B[e.gr ? 'gravel' : 'dirt'], e, e.w, L0 - 0.02, hF, e.gr ? 4 : 6, { seed: sd, rough: 0.07, fade1: e.len * 0.4 });
  }
  const list = plan.shown.filter(e => !busy.has(e.key)).sort((a, b) => a.gr - b.gr);
  for (const e of list) {
    const gr = e.gr, st = ROAD_STYLE[gr], q0 = e.q0, q1 = e.q1, sd = (e.i * 3.1 + e.j * 7.7 + (e.h ? 1 : 0)) % 7;
    const fl = q => (plan.crossing(q) ? 0.55 : 0), end = q => (q.deg === 1 ? 16 : 0);
    if (e.kind === 'path') { softStrip(B.trail, e, e.w + 0.5, L0 - 0.02, hF, 5, { seed: sd, rough: 0.14, edge: 0.24, flare0: fl(q0), flare1: fl(q1), fade0: end(q0), fade1: end(q1) }); continue; }
    const lift = L0 + gr * 0.006 + (e.h ? 0.002 : 0);
    if (gr <= 2) {
      if (gr) softStrip(B.dirt, e, e.w + 1.7, L0 - 0.01, hF, 6, { seed: sd + 1, rough: 0.09, flare0: fl(q0), flare1: fl(q1) });   // 길섶의 흙
      softStrip(B[SOFT[gr][0]], e, e.w, lift, hF, SOFT[gr][1], { seed: sd, rough: [0.08, 0.06, 0.035][gr], edge: gr === 2 ? 0.05 : 0.1, flare0: fl(q0), flare1: fl(q1), fade0: end(q0), fade1: end(q1) });
      continue;
    }
    // 포장도로·대로
    const [da, db] = e.h ? [1, 3] : [0, 2], len = e.len;                  // 옆길 방향: 가로길 = 남·북, 세로길 = 동·서
    const across = (q, c) => roadAt(q, c > 0 ? da : db), cw = q => Math.max(across(q, 1)?.w || 0, across(q, -1)?.w || 0), cw0 = cw(q0), cw1 = cw(q1);
    strip(B.asphalt, e, 0, len, -e.w / 2, e.w / 2, lift, hF, { t: 7 });
    // 보도: 양쪽, 옆길이 갈라지는 교차로에서는 끊긴다
    for (const c of [-1, 1]) {
      const x0 = across(q0, c), x1 = across(q1, c), a0 = x0 ? x0.w / 2 : 0, a1 = len - (x1 ? x1.w / 2 : 0), sl = L0 + CURB + (e.h ? 0 : 0.003);
      strip(B.paver, e, a0, a1, c > 0 ? e.w / 2 : -e.w / 2 - st.side, c > 0 ? e.w / 2 + st.side : -e.w / 2, sl, hF, { t: 4 });
      wall(B.curb, e, a0, a1, c * e.w / 2, lift, sl, hF, true);
      wall(B.curb, e, a0, a1, c * (e.w / 2 + st.side), 0.3, sl, hF, false);
    }
    // ── 노면 표시 ──
    const ml = lift + 0.012, w = e.w;
    const paved = q => Math.max(across(q, 1)?.gr ?? -1, across(q, -1)?.gr ?? -1) >= 3;
    const cross0 = cw0 > 0 && paved(q0) || sig.has(`${q0.i},${q0.j}`), cross1 = cw1 > 0 && paved(q1) || sig.has(`${q1.i},${q1.j}`);
    const la = cw0 / 2 + (cross0 ? 5.2 : cw0 ? 0.8 : 0), lb = len - cw1 / 2 - (cross1 ? 5.2 : cw1 ? 0.8 : 0);
    const line = (c, wd, col, dash = 0, gap = 0) => {
      if (!dash) { strip(B.mark, e, la, lb, c - wd / 2, c + wd / 2, ml, hF, 1, col, 4); return; }
      for (let a = la; a < lb; a += dash + gap) strip(B.mark, e, a, Math.min(lb, a + dash), c - wd / 2, c + wd / 2, ml, hF, 1, col, 4);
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
      for (let c = -w / 2 + 0.55; c < w / 2 - 0.4; c += 1.0) strip(B.mark, e, from, from + 3.2, c, c + 0.5, ml, hF, 1, WHITE, 6);
      // 정지선: 교차로로 들어오는 차선 쪽 절반 (오른쪽 통행)
      const sl = end1 ? from - 1.0 : from + 3.2 + 0.6, into = e.h ? (end1 ? 1 : -1) : (end1 ? -1 : 1);
      strip(B.mark, e, sl, sl + 0.45, into > 0 ? 0.3 : -w / 2 + 0.2, into > 0 ? w / 2 - 0.2 : -0.3, ml, hF, 1, WHITE, 6);
    }
    // 맨홀 뚜껑
    const r = lcg(hashK(e.key));
    for (let a = la + 8 + r() * 20; a < lb - 3; a += 30 + r() * 25) { const c = (r() < 0.5 ? -1 : 1) * w / 4 * (0.7 + r() * 0.5); strip(B.mark, e, a, a + 0.7, c - 0.35, c + 0.35, ml - 0.004, hF, 1, IRON, 6); }
  }
  // 물을 건너는 자리: 돌다리 (양옆에 낮은 난간돌)
  for (const e of list) for (const [a, b] of e.bridges || []) {
    const w = e.w / 2 + (ROAD_STYLE[e.gr].side || 0) + 0.45, top = L0 + 0.95;
    if (e.gr < 3) strip(B.paver, e, a, b, -w, w, L0 - 0.012, hF, { t: 4 });
    for (const c of [-1, 1]) {
      wall(B.curb, e, a, b, c * (w - 0.45), L0, top, hF, true); wall(B.curb, e, a, b, c * w, -1.6, top, hF, false);
      strip(B.curb, e, a, b, c > 0 ? w - 0.45 : -w, c > 0 ? w : -w + 0.45, top, hF, { t: 2 });
    }
  }
  // 길이 만나는 곳: 모퉁이가 닳아 둥글게 넓어진 자리
  for (const q of plan.nodes()) {
    if (!plan.crossing(q) || !q.i && !q.j && hub.r) continue;
    const rs = q.on.filter(s => s && s.kind === 'road'); if (!rs.length) continue;
    const gr = Math.max(...rs.map(s => s.gr)), w = Math.max(...rs.map(s => s.w));
    if (gr >= 3) continue;
    const ring = []; for (let n = 0; n < 18; n++) { const a = n / 18 * Math.PI * 2; ring.push([a, w * 0.72 * (1 + 0.12 * Math.sin(a * 3 + q.x) + 0.08 * Math.sin(a * 2 + q.z))]); }
    if (gr) softBlob(B.trail, q.x, q.z, ring.map(([a, r]) => [a, r + 1]), L0 - 0.008, hF, 5, 1.2);
    softBlob(B[['trail', 'gravel', 'cobble'][gr]], q.x, q.z, ring, L0 + gr * 0.006 + 0.003, hF, [5, 4, 3][gr], gr === 2 ? 0.5 : 1.4);
  }
  // 광장 바닥: 처음엔 다져진 흙, 나중엔 자갈·돌
  const k = era >= 4 ? 2 : Math.max(0, Math.min(2, hub?.gr ?? 0));
  if (hub?.r) {
    if (k) softBlob(B.trail, hub.x, hub.z, hub.pts.map(([a, r]) => [a, r + 1.6]), L0 - 0.01, hF, 5, 2);
    softBlob(B.plaza, hub.x, hub.z, hub.pts, hub.gr >= 3 ? L0 - 0.005 : L0 + 0.016, hF, [5, 4, 3][k], k === 2 ? 0.6 : 3.4);
  }
  const soft = (map, k) => snowy(new THREE.MeshStandardMaterial({ map, roughness: 1, transparent: true, vertexColors: true, depthWrite: false }), snow, k);
  const mats = {
    trail: soft(T.trail, 0.95), dirt: soft(T.dirt, 0.9), gravel: soft(T.gravel, 0.85), cobble: soft(T.cobble, 0.8), plaza: soft(T[['trail', 'gravel', 'cobble'][k]], 0.85), walk: soft(T.paver, 0.7),
    asphalt: snowy(new THREE.MeshStandardMaterial({ map: T.asphalt, roughness: 0.92 }), snow, 0.35),
    paver: snowy(new THREE.MeshStandardMaterial({ map: T.paver, roughness: 0.9 }), snow, 0.6),
    curb: snowy(new THREE.MeshStandardMaterial({ map: T.curb, roughness: 0.85 }), snow, 0.4),
    mark: snowy(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.6, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 }), snow, 0.5),
  };
  const ORDER = { trail: 2, dirt: 2.1, gravel: 2.2, cobble: 2.3, plaza: 2.4, mark: 3 };
  for (const [name, b] of Object.entries(B)) {
    const g = b.geo();
    if (!g) { mats[name].dispose(); continue; }
    const m = new THREE.Mesh(g, mats[name]);
    m.renderOrder = ORDER[name] ?? 2;
    m.userData.road = true;
    grp.add(m);
  }
  return { grp, snow };
}
