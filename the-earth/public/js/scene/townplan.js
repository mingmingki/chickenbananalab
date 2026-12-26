// 마을 짜임: 서버의 바둑판(길·집 자리)을 사람이 살며 저절로 생긴 마을처럼 앉힌다. 모두 '그린 자리'(warp.js) 좌표(m)로 낸다.
//   · 길: 만나는 곳이 저마다 조금씩 비껴 있고, 구간마다 다르게 굽는다. 모퉁이는 둥글게 돌아 나간다. 옛 마을 둘레길은 오솔길이 되거나 풀에 묻힌다.
//   · 집: 가까운 길을 보고 앉되 물러난 만큼도 트인 각도도 집마다 다르다. 서로·길·물과 겹치지 않게 밀어낸다.
//   · 집 앞에서 길까지 오솔길, 밭으로 가는 샛길, 마을 밖으로 이어지는 길, 빈터의 나무.
// 화면에서만 옮긴다 — 서버의 자리(제자리)는 그대로이고, 사람·차·짐승은 plan.P 로 같은 짜임 위에 옮겨 그린다.
import { rnd, ss } from './warp.js';
import { ROAD_STYLE, workState } from './roads.js';
import { yardKind } from './buildings.js';
import { polyline, atLine } from './way.js';

const CELL = 20, BW = 100, OFF = 10, TAU = Math.PI * 2;
const blockOf = v => Math.floor((v - OFF) / BW);
const E = 0, S = 1, WW = 2, N = 3;                                      // 교차로에서 나가는 네 방향
const DIR = [[1, 0], [0, 1], [-1, 0], [0, -1]];
const keyAt = (i, j, d) => (d === E ? `h,${i},${j}` : d === WW ? `h,${i - 1},${j}` : d === S ? `v,${i},${j}` : `v,${i},${j - 1}`);
const HUTS = new Set(['hut', 'campfire']);
const FREE = new Set(['hut', 'cottage', 'house', 'brickhouse', 'granary', 'seodang', 'forge', 'workshop', 'kiln', 'lumberyard']);
const YARDS = new Set(['school', 'middle', 'high']);                      // 앞에 운동장이 있다
const SHORE = new Set(['dock', 'mine', 'powerplant', 'harbor', 'port']);
const norm = (x, z) => { const l = Math.hypot(x, z) || 1; return [x / l, z / l]; };
const turnV = ([x, z], a) => { const c = Math.cos(a), s = Math.sin(a); return [x * c - z * s, x * s + z * c]; };

/** 건물이 차지한 칸 수 (서버가 보내지 않으므로 자리와 크기로 되짚는다) */
function cellsOf(b) {
  const one = (c, w) => { let n = Math.max(1, Math.ceil((w - 1) / CELL)); const odd = Math.abs(((c / CELL) % 1 + 1) % 1 - 0.5) < 0.1; if (odd !== (n % 2 === 1)) n++; return n; };
  return [one(b.x, b.w), one(b.z, b.d)];
}

/**
 * id: 마을 번호, W: 마을 생김새(warp.js), roads: { 길: 등급 }, blds: 건물(제자리), works: 진행 중인 길 공사, era: 시대
 * water(x, z): 그 그린 자리가 물인가, high(x, z): 그린 자리의 땅 높이
 */
export function planTown({ id, W, roads = {}, blds = [], works = [], era = 0, water, high }) {
  const H = (k, i = 0, j = 0) => { const v = Math.sin(id * 12.9898 + k * 78.233 + i * 37.719 + j * 11.135) * 43758.5453; return v - Math.floor(v); };
  const Hs = (k, i, j) => H(k, i, j) * 2 - 1;
  const homes = blds.filter(b => b.type !== 'farm' && !b.infra);
  const dev = new Set(), devK = (bi, bj) => dev.has(bi + ',' + bj);
  for (const b of homes) if (b.type !== 'campfire') dev.add(blockOf(b.x) + ',' + blockOf(b.z));
  const working = new Set(); for (const w of works) for (const k of w.segs || []) working.add(k);
  const old = era < 5;

  // ── 1. 어느 길이 길답게 보이나 ──
  const seg = new Map();                                                 // 길 → { gr, kind: 'road' | 'path', w }
  const sides = k => { const [o, a, b] = k.split(','), i = +a, j = +b; return o === 'h' ? [devK(i, j - 1), devK(i, j)] : [devK(i - 1, j), devK(i, j)]; };
  for (const k of Object.keys(roads)) {
    const gr = roads[k], [o, a, b] = k.split(','), i = +a, j = +b, [s0, s1] = sides(k);
    const main = o === 'h' ? j === 0 : i === 0, edge = s0 !== s1, none = !s0 && !s1;
    let kind = 'road', w = ROAD_STYLE[gr].w;
    if (gr <= 2) w = [[4.4, 3.2], [5.6, 4.2], [6.8, 5.2]][gr][main ? 0 : 1] * (0.92 + H(61, i + (o === 'h' ? 0 : 50), j) * 0.16);
    if (old && gr === 0 && !working.has(k)) {                            // 사람이 다녀 저절로 난 흙길: 둘레는 오솔길이 되거나 풀에 묻힌다
      const v = H(60, i + (o === 'h' ? 0 : 50), j);
      if (none) kind = main && v < 0.6 ? 'path' : null;
      else if (edge && !main) kind = v < 0.24 ? 'road' : v < 0.54 ? 'path' : null;
      if (kind) { let wet = 0; for (let n = 0; n <= 8; n++) { const p = W.P(i * BW + OFF + (o === 'h' ? n / 8 * BW : 0), j * BW + OFF + (o === 'v' ? n / 8 * BW : 0)); if (water(p[0], p[1])) wet++; } if (wet >= 2) kind = null; }   // 물을 건너는 흙길은 없다
    }
    if (kind) seg.set(k, { gr, kind, w: kind === 'path' ? 1.9 : w, main });
  }
  for (const k of working) if (!seg.has(k) && roads[k] == null) seg.set(k, { gr: -1, kind: 'site', w: 5, main: false });   // 이제 막 닦는 길

  // ── 2. 길이 만나는 곳 ──
  const nodes = new Map();
  const node = (i, j) => {
    const nk = i + ',' + j; let q = nodes.get(nk);
    if (q) return q;
    const x = i * BW + OFF, z = j * BW + OFF, p = W.P(x, z);
    let hi = 0, deg = 0; const on = [];
    for (let d = 0; d < 4; d++) { const s = seg.get(keyAt(i, j, d)); on[d] = s && s.kind !== 'site' ? s : null; if (on[d]) { deg++; hi = Math.max(hi, s.gr); } }
    if (i || j) {
      // 마을 가장자리: 옆길이 만나는 데는 바깥으로 부풀고, 모퉁이는 안으로 당겨진다 (네모난 둘레가 둥글어진다)
      const n = devK(i, j) + devK(i - 1, j) + devK(i, j - 1) + devK(i - 1, j - 1), out = hi >= 3 ? 0 : n === 2 ? 13 : n === 1 ? -13 : 0, o = norm(p[0] - OFF, p[1] - OFF);
      const amp = hi >= 3 ? 8 : 9, ox = Hs(62, i, j) * amp + o[0] * out, oz = Hs(63, i, j) * amp + o[1] * out;
      if (!water(p[0] + ox, p[1] + oz)) { p[0] += ox; p[1] += oz; }
    }
    q = { i, j, x: p[0], z: p[1], on, deg, hi, tan: null };
    nodes.set(nk, q);
    return q;
  };
  // 물속을 따라가는 길은 없다: 곧게 건너는 길(다리)만 남기고, 물속에서 꺾이거나 끝나는 길은 물가에서 끊는다
  const cut = new Map();                                                 // 길 → 물에 잠긴 끝 (0 | 1)
  for (let go = true; go;) {
    go = false; nodes.clear(); cut.clear();
    const drop = k => { seg.delete(k); go = true; };
    for (const k of [...seg.keys()]) {
      const [o, a, b] = k.split(','), i = +a, j = +b, q0 = node(i, j), q1 = o === 'h' ? node(i + 1, j) : node(i, j + 1), w0 = water(q0.x, q0.z), w1 = water(q1.x, q1.z);
      if (w0 && w1) { drop(k); continue; }
      if (!w0 && !w1) continue;
      const q = w0 ? q0 : q1, d = (o === 'h' ? E : S) + (w0 ? 2 : 0), m = node(q.i + DIR[d][0], q.j + DIR[d][1]);   // 물속 만남에서 맞은편으로 곧장 나가는 길
      if (q.on[d] && !water(m.x, m.z)) continue;
      cut.set(k, w0 ? 0 : 1);
    }
  }
  const tans = q => {
    if (q.tan) return q.tan;
    const u = DIR.map(([dx, dz]) => { const m = node(q.i + dx, q.j + dz); return norm(m.x - q.x, m.z - q.z); }), out = u.map(v => v.slice());
    const jit = q.hi >= 3 ? 0.17 : q.hi === 2 ? 0.26 : 0.36;
    for (const [a, b, k] of [[E, WW, 64], [S, N, 65]]) {
      if (q.on[a] && q.on[b] || !q.on[a] && !q.on[b]) { const t = turnV(norm(u[a][0] - u[b][0], u[a][1] - u[b][1]), Hs(k, q.i, q.j) * jit); out[a] = t; out[b] = [-t[0], -t[1]]; }
      else for (const d of [a, b]) if (q.on[d]) out[d] = turnV(u[d], Hs(k, q.i, q.j) * jit);
    }
    // 모퉁이: 꺾지 않고 둥글게 돌아 나간다
    const hd = q.on[E] ? E : WW, vd = q.on[S] ? S : N;
    if (q.deg === 2 && q.on[hd] && q.on[vd]) { const t = turnV(norm(u[hd][0] - u[vd][0], u[hd][1] - u[vd][1]), Hs(66, q.i, q.j) * 0.15); out[hd] = t; out[vd] = [-t[0], -t[1]]; q.bend = true; }
    return (q.tan = out);
  };

  // ── 3. 길의 굽이 ──
  const edges = new Map();
  const edge = k => {
    let e = edges.get(k);
    if (e) return e;
    const [o, a, b] = k.split(','), i = +a, j = +b, h = o === 'h', q0 = node(i, j), q1 = h ? node(i + 1, j) : node(i, j + 1), s = seg.get(k);
    const t0 = tans(q0)[h ? E : S], back = tans(q1)[h ? WW : N], t1 = [-back[0], -back[1]];
    const dx = q1.x - q0.x, dz = q1.z - q0.z, L = Math.hypot(dx, dz), nx = -dz / L, nz = dx / L, g = s ? s.gr : 1;
    const hk = h ? 0 : 50, big = g >= 4 ? 5 : g === 3 ? 7.5 : g === 2 ? 8 : 9;
    const make = f => {
      const pts = [], b1 = Hs(67, i + hk, j) * big * f, b2 = Hs(68, i + hk, j) * big * 0.8 * f, M = 36;
      for (let n = 0; n <= M; n++) {
        const t = n / M, t2 = t * t, t3 = t2 * t, sn = Math.sin(Math.PI * t), w = sn * sn, bow = w * b1 + w * Math.sin(TAU * t) * b2 * 1.4;
        const h0 = 2 * t3 - 3 * t2 + 1, h1 = (t3 - 2 * t2 + t) * (q0.bend ? 0.75 : 1), h2 = -2 * t3 + 3 * t2, h3 = (t3 - t2) * (q1.bend ? 0.75 : 1), m0 = f ? t0 : [dx / L, dz / L], m1 = f ? t1 : m0;
        pts.push([h0 * q0.x + h1 * m0[0] * L + h2 * q1.x + h3 * m1[0] * L + nx * bow, h0 * q0.z + h1 * m0[1] * L + h2 * q1.z + h3 * m1[1] * L + nz * bow]);
      }
      return pts;
    };
    let pts = make(1);
    if (s && s.kind !== 'site') { let wet = 0; for (let n = 2; n < 36; n += 4) if (water(pts[n][0], pts[n][1])) wet++; if (wet) { const p0 = make(0); let w0 = 0; for (let n = 2; n < 36; n += 4) if (water(p0[n][0], p0[n][1])) w0++; if (w0 < wet) pts = p0; } }
    e = Object.assign(polyline(pts, h), { key: k, i, j, gr: s ? s.gr : null, kind: s ? s.kind : null, w: s ? s.w : 5, main: !!s?.main, q0, q1 });
    edges.set(k, e);
    return e;
  };
  for (const k of seg.keys()) edge(k);
  /** 물에 잠긴 끝을 물가에서 끊는다 (남는 길이 짧으면 그리지 않는다) */
  const trim = e => {
    const end = cut.get(e.key); if (end == null) return e;
    const len = Math.round(e.len), dry = s => { const p = atLine(e, end ? s : e.len - s); return !water(p[0], p[1]); };
    let s = 0; while (s < len && dry(s)) s += 2;
    s -= 9; if (s < 22) return null;
    const pts = []; for (let n = 0; n <= 36; n++) pts.push(atLine(e, end ? n / 36 * s : e.len - s + n / 36 * s));
    const p = pts[end ? 36 : 0], tip = { i: 'w', j: 'w', x: p[0], z: p[1], on: [], deg: 1, hi: e.gr, tan: null };
    return Object.assign({}, e, polyline(pts, e.h), end ? { q1: tip } : { q0: tip });
  };
  /** 공사 중인 길: 물속이면 없는 셈 치고, 한쪽이 물에 잠겼으면 물가까지만 닦는다 */
  const workEdge = k => {
    const e = edge(k), w0 = water(e.q0.x, e.q0.z), w1 = water(e.q1.x, e.q1.z);
    if (w0 !== w1 && !cut.has(k)) cut.set(k, w0 ? 0 : 1);
    return !(w0 && w1) && trim(e) || { ...e, len: 0 };
  };
  const shown = [...seg.keys()].map(edge).filter(e => e.kind !== 'site').map(trim).filter(Boolean);
  // 물을 건너는 자리에는 다리를 놓는다: [시작, 끝] (길 위 거리)
  for (const e of shown) {
    e.bridges = [];
    if (e.kind !== 'road') continue;
    let s0 = null; for (let s = 0; s <= e.len + 3; s += 3) { const p = atLine(e, Math.min(s, e.len)), wet = s <= e.len && water(p[0], p[1]); if (wet && s0 == null) s0 = s; if (!wet && s0 != null) { e.bridges.push([Math.max(0, s0 - 7), Math.min(e.len, s + 4)]); s0 = null; } }
  }

  // ── 4. 블록 안: 네 둘레길의 굽이를 안쪽까지 이어 받고, 가운데는 소용돌이처럼 조금 돌려 줄을 흩뜨린다 ──
  const pk = (i, j) => (i + 5000) * 10000 + j + 5000, blocks = new Map();   // 사람과 짐승이 장면마다 묻는다 — 블록의 네 길을 기억해 둔다
  const block = (bi, bj) => {
    let o = blocks.get(pk(bi, bj));
    if (!o) {
      const hard = (roads[`h,${bi},${bj}`] ?? 0) >= 3 || (roads[`v,${bi},${bj}`] ?? 0) >= 3, a = Hs(69, bi, bj) * (hard ? 0.26 : 0.42);
      blocks.set(pk(bi, bj), o = { turn: a + Math.sign(a) * (hard ? 0.06 : 0.12), c0: edge(`h,${bi},${bj}`), c1: edge(`h,${bi},${bj + 1}`), d0: edge(`v,${bi},${bj}`), d1: edge(`v,${bi + 1},${bj}`) });
    }
    return o;
  };
  const inner = (bi, bj, u, v) => {
    const { turn, c0, c1, d0, d1 } = block(bi, bj), du = u - 0.5, dv = v - 0.5, rho = Math.max(Math.abs(du), Math.abs(dv)) * 2, th = turn * (1 - ss(0.15, 0.95, rho)), c = Math.cos(th), s = Math.sin(th);
    u = 0.5 + du * c - dv * s; v = 0.5 + du * s + dv * c;
    const A = atLine(c0, u * c0.len), B = atLine(c1, u * c1.len), C = atLine(d0, v * d0.len), D = atLine(d1, v * d1.len);
    const { q0, q1 } = c0, r0 = c1.q0, r1 = c1.q1, iu = 1 - u, iv = 1 - v;
    return [iv * A[0] + v * B[0] + iu * C[0] + u * D[0] - (iu * iv * q0.x + u * iv * q1.x + iu * v * r0.x + u * v * r1.x),
      iv * A[1] + v * B[1] + iu * C[1] + u * D[1] - (iu * iv * q0.z + u * iv * q1.z + iu * v * r0.z + u * v * r1.z)];
  };
  const live = new Set([...dev].map(k => pk(...k.split(',').map(Number))));
  for (const [k, s] of seg) if (s.kind !== 'path') { const [a, b] = sides(k); if (!a && !b) { const [, i, j] = k.split(',').map(Number); live.add(pk(i, j)); } }
  /** 제자리 → 그린 자리 (집마다의 앉음새는 빼고) */
  const base = (x, z) => {
    const bi = blockOf(x), bj = blockOf(z), u = (x - OFF - bi * BW) / BW, v = (z - OFF - bj * BW) / BW;
    if (live.has(pk(bi, bj))) return inner(bi, bj, u, v);
    let d = 9e9;
    for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) if ((a || b) && live.has(pk(bi + a, bj + b))) d = Math.min(d, Math.hypot(a < 0 ? u : a > 0 ? 1 - u : 0, b < 0 ? v : b > 0 ? 1 - v : 0) * BW);
    const p = W.P(x, z);
    if (d >= 45) return p;
    const q = inner(bi, bj, u, v), k = 1 - ss(0, 45, d);
    return [p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k];
  };
  const frame = (f, x, z) => { const a = f(x + 1.5, z), b = f(x - 1.5, z), c = f(x, z + 1.5), d = f(x, z - 1.5); return Math.atan2((c[0] - d[0]) - (a[1] - b[1]), (a[0] - b[0]) + (c[1] - d[1])); };

  // ── 5. 광장 ──
  const hub = node(0, 0), hubW = Math.max(0, ...hub.on.map(s => (s ? s.gr : 0)));
  const plaza = { x: hub.x, z: hub.z, r: era <= 0 ? 0 : [0, 10, 13, 16, 18][Math.min(4, era)], gr: hubW, pts: [] };
  for (let n = 0; n < 40; n++) { const a = n / 40 * TAU; plaza.pts.push([a, plaza.r * (1 + 0.15 * Math.sin(a * 2 + H(70) * 6) + 0.09 * Math.sin(a * 3 + H(71) * 6) + 0.05 * Math.sin(a * 5 + H(72) * 6))]); }

  const near = (e, x, z) => {   // 길에서 가장 가까운 자리: [떨어진 거리(옆 방향 +), nx, nz, 길 위 거리]
    let bd = 1e18, bi = 0; for (let n = 0; n < e.n; n++) { const d = (e.X[n] - x) ** 2 + (e.Z[n] - z) ** 2; if (d < bd) { bd = d; bi = n; } }
    let best = null;
    for (const n of [bi - 1, bi]) { if (n < 0 || n >= e.n - 1) continue; const ax = e.X[n], az = e.Z[n], vx = e.X[n + 1] - ax, vz = e.Z[n + 1] - az, t = Math.min(1, Math.max(0, ((x - ax) * vx + (z - az) * vz) / (vx * vx + vz * vz || 1))), qx = ax + vx * t, qz = az + vz * t, d = Math.hypot(x - qx, z - qz); if (!best || d < best[0]) best = [d, qx, qz, e.L[n] + (e.L[n + 1] - e.L[n]) * t, e.NX[n], e.NZ[n]]; }
    return best;
  };
  // ── 6. 집터: 블록마다 열여섯 자리. 빈 자리도 집 한 채로 쳐서, 새 집이 서도 이웃이 움직이지 않는다 ──
  const occ = new Map(), sites = [], siteOf = new Map(), byCell = new Map();
  const put = (x, z, r, b, o = {}) => { const s = { x, z, r, b, ...o }; sites.push(s); if (b) siteOf.set(b.id, s); return s; };
  for (const b of [...blds].sort((a, c) => a.id - c.id)) {
    if (b.infra) continue;
    const [cw, cd] = cellsOf(b), ci = Math.round(b.x / CELL - cw / 2), cj = Math.round(b.z / CELL - cd / 2);
    const far = b.type === 'farm', fire = b.type === 'campfire', multi = cw > 1 || cd > 1;
    for (let a = 0; a < cw; a++) for (let c = 0; c < cd; c++) { occ.set((ci + a) + ',' + (cj + c), b.id); byCell.set(pk(ci + a, cj + c), b.id); }
    const r = far ? Math.max(b.w, b.d) * 0.62 : fire ? 4 : Math.max(yardKind(b) ? 9.2 : 6, Math.hypot(b.w, b.d * (YARDS.has(b.type) ? 1.96 : 1)) * 0.47 + 0.6);
    put(b.x, b.z, r, b, { cw, cd, far, fire, multi, m: far ? 6 : multi ? 4 : 1, shore: SHORE.has(b.type) });
  }
  for (const k of dev) {
    const [bi, bj] = k.split(',').map(Number);
    for (let a = 1; a <= 4; a++) for (let c = 1; c <= 4; c++) { const i = bi * 5 + a, j = bj * 5 + c; if (!occ.has(i + ',' + j)) put(i * CELL + CELL / 2, j * CELL + CELL / 2, 7.4, null, { m: 1, cw: 1, cd: 1 }); }
  }
  const hubR = plaza.r;
  for (const s of sites) {
    const p = base(s.x, s.z), hk = s.x * 0.37 + s.z * 0.11;
    s.px = p[0]; s.pz = p[1];
    if (s.shore) {
      [s.px, s.pz] = W.P(s.x, s.z); s.fix = true;
      if (s.b.type === 'dock') {                                          // 부두는 물가에 바짝, 물을 보고 앉는다
        let best = null;
        for (let r = 6; r < 110 && !best?.free; r += 3) for (let n = 0; n < 28 && !best?.free; n++) {
          const a = n / 28 * TAU, sn = Math.sin(a), cs = Math.cos(a); if (!water(s.px + sn * r, s.pz + cs * r) || !water(s.px + sn * (r + 9), s.pz + cs * (r + 9))) continue;
          const k = Math.max(0, r - s.b.d / 2 - 1.5), x = s.px + sn * k, z = s.pz + cs * k, free = !shown.some(e => [-0.4, 0, 0.4].some(f => near(e, x + cs * s.b.w * f, z - sn * s.b.w * f)[0] < e.w / 2 + s.b.d / 2 + 2));
          if (!best || free) best = { x, z, a, free };
        }
        if (best) { s.px = best.x; s.pz = best.z; s.face = best.a; }
      }
    }
    else if (s.fire && hubW < 3 && Math.hypot(s.x - OFF, s.z - OFF) < 60) { const a = H(73) * TAU; s.px = hub.x + Math.cos(a) * hubR * 0.3; s.pz = hub.z + Math.sin(a) * hubR * 0.3; s.fix = true; s.hub = true; }
    else if (!s.multi && !s.far) { const a = H(74, hk) * TAU, k = Math.sqrt(H(75, hk)) * 6.5; s.px += Math.cos(a) * k; s.pz += Math.sin(a) * k; }
    s.sx = s.px; s.sz = s.pz;
    // 이 집터를 둘러싼 네 길 (안쪽이 +)
    const bi = blockOf(s.x), bj = blockOf(s.z);
    s.lim = s.fix || s.far && !dev.has(bi + ',' + bj) ? [] : [[`h,${bi},${bj}`, 1], [`h,${bi},${bj + 1}`, -1], [`v,${bi},${bj}`, 1], [`v,${bi + 1},${bj}`, -1]].filter(([k]) => seg.has(k)).map(([k, sg]) => [edge(k), sg]);
  }
  const pairs = [];
  { const grid = new Map(), g = v => Math.floor(v / 40); sites.forEach((s, i) => { const k = g(s.x) + ',' + g(s.z); (grid.get(k) || grid.set(k, []).get(k)).push(i); });
    sites.forEach((s, i) => { const R = s.r > 14 ? 2 : 1; for (let a = -R; a <= R; a++) for (let b = -R; b <= R; b++) for (const j of grid.get((g(s.x) + a) + ',' + (g(s.z) + b)) || []) if (j !== i && (j > i || sites[j].r <= 14 && R === 2)) pairs.push([i, j]); }); }
  const roomFor = (e, s) => e.w / 2 + (e.gr >= 3 ? ROAD_STYLE[e.gr].side : 0) + (s.far ? 2 : 1.6) + s.r * (s.multi ? 0.92 : 0.86);
  for (let it = 0; it < 30; it++) {
    for (const [i, j] of pairs) {
      const a = sites[i], b = sites[j], dx = b.px - a.px, dz = b.pz - a.pz, d = Math.hypot(dx, dz) || 0.01, need = a.r + b.r + (a.b && b.b ? 1.4 : 0);
      if (d >= need) continue;
      const push = (need - d) * 0.5, ma = a.fix ? 0 : 1 / a.m, mb = b.fix ? 0 : 1 / b.m, t = ma + mb || 1;
      a.px -= dx / d * push * ma / t; a.pz -= dz / d * push * ma / t; b.px += dx / d * push * mb / t; b.pz += dz / d * push * mb / t;
    }
    for (const s of sites) {
      if (s.fix) continue;
      if (it < 22) { s.px += (s.sx - s.px) * 0.04; s.pz += (s.sz - s.pz) * 0.04; }
      for (const [e, sg] of s.lim) {
        const [d, qx, qz, , nx, nz] = near(e, s.px, s.pz), side = ((s.px - qx) * nx + (s.pz - qz) * nz) * sg, need = roomFor(e, s), sd = side >= 0 ? d : -d;
        if (sd < need) { const k = (need - sd) * 0.7; s.px += nx * sg * k; s.pz += nz * sg * k; }
      }
      if (s.far) for (const e of shown) {                                  // 밭은 길을 비켜난다 (어느 쪽이든)
        if (Math.abs((e.X[0] + e.X[e.n - 1]) / 2 - s.px) > 130 || Math.abs((e.Z[0] + e.Z[e.n - 1]) / 2 - s.pz) > 130) continue;
        const [d, qx, qz] = near(e, s.px, s.pz), need = e.w / 2 + 2 + Math.max(s.b.w, s.b.d) * 0.68;
        if (d < need) { const k = (need - d) * 0.6 / (d || 1); s.px += (s.px - qx) * k; s.pz += (s.pz - qz) * k; }
      }
      if (hubR && !s.hub) { const dx = s.px - hub.x, dz = s.pz - hub.z, d = Math.hypot(dx, dz) || 1, need = hubR * 1.12 + s.r * 0.9; if (d < need) { s.px += dx / d * (need - d); s.pz += dz / d * (need - d); } }
    }
  }
  for (const s of sites) if (s.b && !s.fix && water(s.px, s.pz)) [s.px, s.pz] = W.P(s.x, s.z);

  // ── 7. 집이 바라보는 쪽 ──
  const facing = s => {
    let b = null;
    for (const e of shown) { if (Math.abs(e.i * BW - s.x) > 260 || Math.abs(e.j * BW - s.z) > 260) continue; const q = near(e, s.px, s.pz), d = q[0] * (e.kind === 'path' ? 1.25 : 1); if (!b || d < b.d) b = { d, x: q[1], z: q[2] }; }
    if (hubR) { const d = Math.hypot(hub.x - s.px, hub.z - s.pz) - hubR; if (!b || d < b.d - 3) b = { d, x: hub.x, z: hub.z }; }
    return b;
  };
  const place = new Map();
  for (const s of sites) {
    const b = s.b;
    if (!b) continue;
    const al = frame(base, s.x, s.z), f = facing(s), v = rnd(b.id, 81), v2 = rnd(b.id, 82) * 2 - 1;
    const want = f ? Math.atan2(f.x - s.px, f.z - s.pz) : al;
    let rot;
    if (s.far) rot = al + v2 * 0.4;
    else if (s.face != null) rot = s.face;
    else if (HUTS.has(b.type)) rot = want + v2 * 0.9;
    else if (s.multi) { const step = s.cw === s.cd && !s.shore ? Math.PI / 2 : Math.PI; rot = al + Math.round((want - al) / step) * step + v2 * 0.07; }
    else rot = want + v2 * (FREE.has(b.type) ? 0.24 : 0.1) + (b.type === 'cottage' && v < 0.16 ? Math.PI / 2 : 0);
    let turn = rot - al; turn -= Math.round(turn / Math.PI) * Math.PI;    // 문은 앞뒤 어느 쪽으로도 드나든다 (서버): 반 바퀴는 돌지 않아도 된다
    const k = s.far ? 1.2 : 1, back = YARDS.has(b.type) ? b.d * 0.48 : 0;
    place.set(b.id, { x: s.px - Math.sin(rot) * back, z: s.pz - Math.cos(rot) * back, rot, w: b.w * k, d: b.d * k, r: s.r, base: al + turn, hw: s.cw * CELL / 2, hd: s.cd * CELL / 2, far: s.far, k });
  }

  // ── 8. 밭 둘레: 땅 생긴 대로 둥그스름하게 ──
  const farms = [];
  for (const s of sites) {
    if (!s.far) continue;
    const p = place.get(s.b.id), pts = [], M = 22, c = Math.cos(p.rot), sn = Math.sin(p.rot);
    for (let n = 0; n < M; n++) {
      const a = n / M * TAU, ca = Math.cos(a), sa = Math.sin(a), q = 1 / Math.pow(Math.pow(Math.abs(ca), 3.2) + Math.pow(Math.abs(sa), 3.2), 1 / 3.2);
      const wob = 1 + 0.07 * Math.sin(a * 2 + rnd(s.b.id, 91) * 6) + 0.05 * Math.sin(a * 3 + rnd(s.b.id, 92) * 6) + 0.03 * Math.sin(a * 5 + rnd(s.b.id, 93) * 6);
      const lx = ca * q * p.w / 2 * wob, lz = sa * q * p.d / 2 * wob;
      pts.push([p.x + lx * c + lz * sn, p.z - lx * sn + lz * c]);
    }
    farms.push({ b: s.b, ...p, pts });
  }

  // ── 9. 길 그물 (가까운 길 찾기·나무 비우기에 쓴다) ──
  const net = [], hash = new Map(), HC = 8, hk = (x, z) => Math.floor(x / HC) + ',' + Math.floor(z / HC);
  const addNet = (x, z, hw, main = true) => { const n = [x, z, hw, main]; net.push(n); const k = hk(x, z); (hash.get(k) || hash.set(k, []).get(k)).push(n); };
  const lay = (e, hw, main) => { const st = 2.5, n = Math.max(1, Math.round(e.len / st)); for (let k = 0; k <= n; k++) { const p = atLine(e, e.len * k / n); addNet(p[0], p[1], hw, main); } };
  for (const e of shown) lay(e, e.w / 2 + (e.gr >= 3 ? ROAD_STYLE[e.gr].side : 0), true);
  if (hubR) for (const [a, r] of plaza.pts) for (const k of [1, 0.6, 0.2]) addNet(hub.x + Math.cos(a) * r * k, hub.z + Math.sin(a) * r * k, 3, k === 1);
  const real = sites.filter(s => s.b);
  const clear = (ax, az, bx, bz, skip) => {   // 두 자리 사이에 집이나 밭이 가로막지 않나
    const vx = bx - ax, vz = bz - az, L2 = vx * vx + vz * vz || 1;
    for (const s of real) { if (s === skip || s.hub) continue; const t = Math.min(1, Math.max(0, ((s.px - ax) * vx + (s.pz - az) * vz) / L2)), d = Math.hypot(ax + vx * t - s.px, az + vz * t - s.pz); if (d < s.r * (s.far ? 0.8 : 0.9) + 0.7) return false; }
    return true;
  };
  const reach = (x, z, skip, max, fx = 0, fz = 0) => {
    const c = [];
    for (const n of net) { if (!n[3]) continue; const dx = n[0] - x, dz = n[1] - z, d = Math.hypot(dx, dz); if (d > max + n[2]) continue; c.push([Math.max(0, d - n[2]) + (d > 1 && (dx * fx + dz * fz) / d < -0.1 ? 14 : 0), n]); }
    c.sort((a, b) => a[0] - b[0]);
    for (let i = 0, tried = 0; i < c.length && tried < 60; i += i < 12 ? 2 : 6, tried++) if (clear(x, z, c[i][1][0], c[i][1][1], skip)) return c[i][1];
    return null;
  };
  const wander = (x0, z0, x1, z1, fx, fz, wob, seed) => {   // 문 앞에서 앞으로 몇 걸음 나와 휘어 가는 선
    const L = Math.hypot(x1 - x0, z1 - z0), cx = x0 + fx * L * 0.42, cz = z0 + fz * L * 0.42, n = Math.max(3, Math.ceil(L / 2.4)), nx = -(z1 - z0) / (L || 1), nz = (x1 - x0) / (L || 1), pts = [];
    for (let k = 0; k <= n; k++) { const t = k / n, i = 1 - t, w = Math.sin(Math.PI * t) ** 2 * Math.sin(t * 5 + seed * 6) * wob; pts.push([i * i * x0 + 2 * i * t * cx + t * t * x1 + nx * w, i * i * z0 + 2 * i * t * cz + t * t * z1 + nz * w]); }
    return pts;
  };
  const lanes = [];                                                      // { kind: 'path'(흙) | 'walk'(보도블록) | 'lane'(밭길) | 'out'(마을 밖), w, ...polyline }
  if (homes.length < 500) {
    const list = real.filter(s => !s.far && !s.fire && !s.shore).map(s => {
      const p = place.get(s.b.id), fx = Math.sin(p.rot), fz = Math.cos(p.rot), out = yardKind(s.b) ? Math.max(p.d / 2 + 2, Math.min(9, p.r)) : p.d / 2 + 0.6;
      const x = p.x + fx * out, z = p.z + fz * out; let d = 1e9; for (const n of net) d = Math.min(d, Math.hypot(n[0] - x, n[1] - z) - n[2]);
      return { s, x, z, fx, fz, d };
    }).sort((a, b) => a.d - b.d);
    for (const { s, x, z, fx, fz } of list) {
      const t = reach(x, z, s, 70, fx, fz);
      if (!t) continue;
      const L = Math.hypot(t[0] - x, t[1] - z);
      if (L < 1.2) continue;
      const e = Object.assign(polyline(wander(x - fx * 1.5, z - fz * 1.5, t[0], t[1], fx, fz, Math.min(2.2, L * 0.06), rnd(s.b.id, 84))), { kind: old ? 'path' : 'walk', w: 1.3 + rnd(s.b.id, 85) * 0.6 });
      lanes.push(e); lay(e, e.w / 2, true);
    }
  }
  for (const f of farms) {                                                // 밭으로 가는 샛길
    const s = siteOf.get(f.b.id); let bx = 0, bz = 0, bd = 1e9;
    for (const n of net) { if (!n[3]) continue; const d = Math.hypot(n[0] - f.x, n[1] - f.z); if (d < bd) { bd = d; bx = n[0]; bz = n[1]; } }
    if (bd > 260 || bd < 1) continue;
    let ex = f.x, ez = f.z, ed = 1e9; for (const [x, z] of f.pts) { const d = Math.hypot(x - bx, z - bz); if (d < ed) { ed = d; ex = x; ez = z; } }
    const [fx, fz] = norm(ex - f.x, ez - f.z), t = reach(ex, ez, s, 200) || [bx, bz, 1];
    const L = Math.hypot(t[0] - ex, t[1] - ez);
    if (L < 2) continue;
    const pts = wander(ex, ez, t[0], t[1], fx, fz, Math.min(9, L * 0.09), rnd(f.b.id, 86));
    if (pts.some(p => water(p[0], p[1]))) continue;
    const e = Object.assign(polyline(pts), { kind: 'lane', w: 2.4 + rnd(f.b.id, 87) * 0.5 });
    lanes.push(e); lay(e, e.w / 2, true);
  }

  // ── 10. 마을 밖으로 나가는 길: 물과 비탈을 비켜 굽이굽이 가다가 들판에 스민다 ──
  if (homes.length > 2 && shown.length) {
    const ends = [];
    for (let d = 0; d < 4; d++) {
      let i = 0, j = 0, g = 0; for (;;) { const s = seg.get(keyAt(i, j, d)); if (!s || s.kind === 'site') break; g = s.gr; i += DIR[d][0]; j += DIR[d][1]; }
      if (!i && !j) continue;
      const q = node(i, j), t = tans(q)[d];
      ends.push({ q, dir: norm(q.x - hub.x + t[0] * 60, q.z - hub.z + t[1] * 60), g, o: H(76, d) });
    }
    ends.sort((a, b) => a.o - b.o);
    let made = 0;
    for (const { q, dir, g, o } of ends) {
      if (made >= 3 || g >= 3 && made >= 2) break;
      const L = 420 + H(77, q.i, q.j) * 380, st = 9, out = Math.atan2(dir[1], dir[0]), go = off => {
        const a0 = out + Hs(78, q.i, q.j) * 0.3 + off, pts = [[q.x, q.z]]; let x = q.x, z = q.z, a = out, hit = 0;
        for (let s = st; s < L; s += st) {
          const wish = a0 + 0.55 * Math.sin(s / 62 + o * 6) + 0.3 * Math.sin(s / 27 + o * 17); let da = wish - a; da = Math.atan2(Math.sin(da), Math.cos(da));
          a += Math.max(-0.16, Math.min(0.16, da * 0.35));
          const h0 = high(x, z), bad = t => { let c = 0; for (const r of [14, 30]) { const nx = x + Math.cos(t) * r, nz = z + Math.sin(t) * r; if (water(nx, nz)) c += 40 / r; else c += Math.max(0, Math.abs(high(nx, nz) - h0) / r - 0.12) * 3; for (const w of real) if (Math.hypot(nx - w.px, nz - w.pz) < w.r + 4) c += 1; } return c; };
          let best = a, bc = bad(a); if (bc > 0.15) for (const dt of [0.18, -0.18, 0.36, -0.36, 0.6, -0.6, 0.9, -0.9]) { const c = bad(a + dt) + Math.abs(dt) * 0.15; if (c < bc) { bc = c; best = a + dt; } }
          a = best; const nx = x + Math.cos(a) * st, nz = z + Math.sin(a) * st;
          if (water(nx, nz) || bc > 2.4) break;
          for (const w of real) if (Math.hypot(nx - w.px, nz - w.pz) < w.r + 3) hit++;
          x = nx; z = nz; pts.push([x, z]);
        }
        return { pts, hit };
      };
      let pts = [];
      for (const off of [0, 0.45, -0.45, 0.9, -0.9]) { const g2 = go(off); if (!g2.hit && g2.pts.length > pts.length) pts = g2.pts; if (pts.length * st > L * 0.8) break; }   // 집과 밭을 비켜 가는 쪽으로
      if (pts.length < 14) continue;
      const e = Object.assign(polyline(pts), { kind: 'out', w: [3.6, 4.4, 5, 6, 6][Math.max(0, g)], gr: Math.min(1, g) });
      lanes.push(e); lay(e, e.w / 2, true); made++;
    }
  }

  // ── 11. 묻기: 길 위인가, 집·밭 자리인가 ──
  const onWay = (x, z, m = 0) => { const a = Math.floor(x / HC), b = Math.floor(z / HC); for (let i = a - 1; i <= a + 1; i++) for (let j = b - 1; j <= b + 1; j++) for (const n of hash.get(i + ',' + j) || []) if ((n[0] - x) ** 2 + (n[1] - z) ** 2 < (n[2] + m) ** 2) return true; return false; };
  const bh = new Map(), BC = 32;
  for (const s of real) { const k = Math.floor(s.px / BC) + ',' + Math.floor(s.pz / BC); (bh.get(k) || bh.set(k, []).get(k)).push(s); }
  const onLot = (x, z, m = 0) => { const a = Math.floor(x / BC), b = Math.floor(z / BC); for (let i = a - 1; i <= a + 1; i++) for (let j = b - 1; j <= b + 1; j++) for (const s of bh.get(i + ',' + j) || []) if ((s.px - x) ** 2 + (s.pz - z) ** 2 < (s.r * (s.far ? 1.05 : 1) + m) ** 2) return true; return false; };

  // ── 12. 마을 안의 나무: 빈터에는 몇 그루씩, 집 뒤꼍에 한두 그루, 광장 가에 큰 정자나무 ──
  const trees = [];
  const tree = (x, z, s, r) => { if (!onWay(x, z, 1.6) && !water(x, z)) trees.push([x, z, s, r]); };
  for (const s of sites) {
    const h = s.x * 0.41 + s.z * 0.17;
    if (!s.b) { const n = Math.floor(H(90, h) * (old ? 5 : 3)); for (let k = 0; k < n; k++) { const a = H(91, h, k) * TAU, r = Math.sqrt(H(92, h, k)) * 11, x = s.px + Math.cos(a) * r, z = s.pz + Math.sin(a) * r; if (!onLot(x, z, 1.5)) tree(x, z, 0.55 + H(93, h, k) * 0.7, H(94, h, k)); } }
    else if (!s.far && !s.fire && old) { const p = place.get(s.b.id), n = Math.floor(rnd(s.b.id, 95) * 2.6); for (let k = 0; k < n; k++) { const a = p.rot + Math.PI + (rnd(s.b.id, 96 + k) - 0.5) * 2.6, r = s.r + 1.5 + rnd(s.b.id, 98 + k) * 3, x = p.x + Math.sin(a) * r, z = p.z + Math.cos(a) * r; let ok = true; for (const o of bh.get(Math.floor(x / BC) + ',' + Math.floor(z / BC)) || []) if (o !== s && Math.hypot(o.px - x, o.pz - z) < o.r + 0.5) ok = false; if (ok) tree(x, z, 0.45 + rnd(s.b.id, 100 + k) * 0.5, rnd(s.b.id, 102 + k)); } }
  }
  if (hubR && hubW < 3) {
    let ba = 0, bs = -9; for (let n = 0; n < 24; n++) { const a = n / 24 * TAU; let m = 9; for (let d = 0; d < 4; d++) if (hub.on[d]) { const t = tans(hub)[d]; m = Math.min(m, Math.abs(Math.atan2(Math.sin(a - Math.atan2(t[1], t[0])), Math.cos(a - Math.atan2(t[1], t[0]))))); } if (m > bs) { bs = m; ba = a; } }
    plaza.tree = [hub.x + Math.cos(ba) * hubR * 0.86, hub.z + Math.sin(ba) * hubR * 0.86];
  }

  // ── 13. 사람·차·짐승이 다니는 자리: 길과 블록의 짜임 위에, 집 둘레에서는 그 집의 앉음새를 따른다 ──
  const P = (x, z) => {
    const q = base(x, z), ci = Math.floor(x / CELL), cj = Math.floor(z / CELL);
    let sw = 0, dx = 0, dz = 0; const seen = [];
    for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) {
      const bid = byCell.get(pk(ci + a, cj + b)); if (bid == null || seen.includes(bid)) continue;
      seen.push(bid);
      const p = place.get(bid), s = siteOf.get(bid), lx = x - s.x, lz = z - s.z, m = Math.max(Math.abs(lx) / p.hw, Math.abs(lz) / p.hd), w = 1 - ss(0.82, 1.14, m);
      if (w <= 0) continue;
      const c = Math.cos(p.base), n = Math.sin(p.base), ax = lx * p.k, az = lz * p.k;
      sw += w; dx += w * (p.x + ax * c + az * n - q[0]); dz += w * (p.z - ax * n + az * c - q[1]);
    }
    const k = 1 / Math.max(1, sw);
    return [q[0] + dx * k, q[1] + dz * k];
  };
  let reachR = hubR;
  for (const e of shown) for (let n = 0; n < e.n; n += 6) reachR = Math.max(reachR, Math.hypot(e.X[n], e.Z[n]));
  for (const d of real.filter(s => !s.far).map(s => Math.hypot(s.px, s.pz) + s.r).sort((a, b) => a - b)) { if (d > reachR + 160) break; reachR = Math.max(reachR, d); }   // 산속 광산처럼 외딴 건물은 빼고
  { const core = reachR; for (const f of farms) { const d = Math.hypot(f.x, f.z) + Math.max(f.w, f.d) * 0.6; f.lone = d > core + 110; if (!f.lone) reachR = Math.max(reachR, d); } }   // 멀리 떨어진 밭은 따로 그린다
  const crossing = q => q.deg >= 3 || q.deg === 2 && !q.bend && !(q.on[E] && q.on[WW]) && !(q.on[S] && q.on[N]);
  return {
    P, base, W, edge: workEdge, seg, shown, node: k => { const [i, j] = k.split(',').map(Number); return node(i, j); }, nodes: () => [...nodes.values()].filter(q => q.deg && !water(q.x, q.z)), crossing, place, farms, lanes, plaza, trees, onWay, onLot, reachR,
    /** 제자리에서 h 쪽을 볼 때, 그린 자리에서 보는 쪽 */
    dir(x, z, h) { const s = Math.sin(h) * 0.6, c = Math.cos(h) * 0.6, a = P(x - s, z - c), b = P(x + s, z + c); return Math.atan2(b[0] - a[0], b[1] - a[1]); },
    rot: (x, z) => frame(P, x, z),
    /** 네거리의 앉은 각 (신호등) */
    nodeRot(q) { const t = tans(q); let c = 0, s = 0; for (let d = 0; d < 4; d++) if (q.on[d]) { const a = Math.atan2(t[d][1], t[d][0]) - d * Math.PI / 2; c += Math.cos(a); s += Math.sin(a); } return -Math.atan2(s, c); },
    near,
    works: works.map(w => ({ w, ws: workState(w) })).filter(o => o.ws && workEdge(o.w.segs[o.ws.i]).len),
  };
}

/** 아직 짜이지 않은 마을 (건물 소식이 오기 전): 생김새만 따른다 */
export const barePlan = W => ({ P: W.P, base: W.P, W, rot: W.rot, dir: (x, z, h) => h + W.rot(x, z), place: new Map(), farms: [], lanes: [], shown: [], trees: [], onWay: () => false, onLot: () => false, reachR: 60 });
