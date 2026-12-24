// 마을의 생김새: 서버의 길·집 자리는 20m 바둑판이지만, 화면에서는 마을마다 다른 모양으로 옮겨 그린다.
//   · 넓게 벌리고(집 사이에 뜰과 샛길이 들어갈 자리), 한쪽으로 길쭉하게, 네모난 둘레를 둥글게, 통째로 비스듬히 돌리고, 굽이치게 한다.
//   · 땅·강·숲도 같은 함수로 옮기므로 집이 물이나 벼랑에 빠지지 않는다. 마을에서 멀어지면 옮김이 0이 되어 지구 땅과 그대로 이어진다.
// 길마다의 굽이와 집마다의 앉음새는 townplan.js 가 이 위에 얹는다.
// 말: '제자리' = 서버의 바둑판 좌표(m), '그린 자리' = 화면에 그리는 좌표(m)
import { TERRAIN_R } from '../shared/terrain.js';

const frac = v => v - Math.floor(v);
export const rnd = (seed, k) => frac(Math.sin(seed * 12.9898 + k * 78.233) * 43758.5453);
export const ss = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

const C = 10;                                 // 마을 한복판(광장)의 제자리
const R0 = TERRAIN_R * 0.22, R1 = TERRAIN_R * 0.86;
export const SPREAD = 1.4;                    // 마을을 벌리는 정도

/** 마을마다 다른 생김새 (seed = 정착지 번호) */
export function makeWarp(seed) {
  const waves = [];
  const add = (k, lam0, lam1, a0, a1) => {
    const lam = lam0 + rnd(seed, k) * (lam1 - lam0), amp = a0 + rnd(seed, k + 1) * (a1 - a0);
    const dir = rnd(seed, k + 2) * Math.PI * 2, ph = rnd(seed, k + 3) * Math.PI * 2, axis = rnd(seed, k + 4) * Math.PI * 2;
    const kx = Math.cos(dir) * 2 * Math.PI / lam, kz = Math.sin(dir) * 2 * Math.PI / lam;
    waves.push({ kx, kz, ph, ax: Math.cos(axis) * amp, az: Math.sin(axis) * amp, s0: Math.sin(kx * C + kz * C + ph) });
  };
  add(1, 330, 470, 17, 25); add(11, 270, 380, 14, 20); add(21, 190, 260, 7, 11); add(31, 120, 165, 3, 5);
  const ea = rnd(seed, 51) * Math.PI, ec = Math.cos(ea), es = Math.sin(ea), e = 0.04 + rnd(seed, 52) * 0.10;   // 길쭉한 마을
  const round = 0.30 + rnd(seed, 53) * 0.35;                                                               // 네모 → 둥글게
  const turn = (rnd(seed, 54) < 0.5 ? -1 : 1) * (0.20 + rnd(seed, 55) * 0.38);                              // 통째로 돌린 각
  let k0 = 1;                                                                                              // 겹치지 않게 줄이는 정도
  const P = (x, z) => {
    let qx = x - C, qz = z - C;
    const r = Math.hypot(qx, qz);
    if (r >= R1) return [x, z];
    const f = r <= R0 ? 1 : 1 - ss(R0, R1, r), u = r / 330, u2 = u * u, near = f / Math.sqrt(Math.sqrt(1 + u2 * u2));   // 마을 밖은 벌리지 않고 밀려나기만 한다 (산이 눌리지 않게)
    // 네모(바둑판의 둘레)를 둥글게: 대각선 쪽을 안으로 당긴다
    if (r > 20) {
      const x2 = qx * qx, z2 = qz * qz, m = Math.cbrt(Math.sqrt(x2 * x2 * x2 + z2 * z2 * z2)) / r;
      const s = 1 + (m - 1) * round * k0 * ss(20, 110, r) * (1 - ss(450, 1100, r)); qx *= s; qz *= s;
    }
    // 벌리기 + 한쪽으로 길쭉하게
    const a = qx * ec + qz * es, b = -qx * es + qz * ec, sa = 1 + (SPREAD * (1 + e) - 1) * near, sb = 1 + (SPREAD * (1 - e) - 1) * near;
    qx = a * sa * ec - b * sb * es; qz = a * sa * es + b * sb * ec;
    // 돌리기
    const th = turn * (1 - ss(170, 1500, r)), c = Math.cos(th), n = Math.sin(th), tx = qx * c + qz * n; qz = -qx * n + qz * c; qx = tx;
    // 굽이
    let dx = 0, dz = 0;
    for (const w of waves) { const s = Math.sin(w.kx * x + w.kz * z + w.ph) - w.s0; dx += w.ax * s; dz += w.az * s; }
    const wf = k0 * f * (0.35 + 0.65 * ss(0.15, 0.8, near));
    return [C + qx + dx * wf, C + qz + dz * wf];
  };
  /** 그 자리의 늘어남·돌아감 [∂X/∂x, ∂X/∂z, ∂Z/∂x, ∂Z/∂z] */
  const jac = (x, z) => { const [ax, az] = P(x + 1, z), [bx, bz] = P(x - 1, z), [cx, cz] = P(x, z + 1), [dx, dz] = P(x, z - 1); return [(ax - bx) / 2, (cx - dx) / 2, (az - bz) / 2, (cz - dz) / 2]; };
  /** 가장 좁아지는 쪽의 배율 */
  const tight = (x, z) => { const [a, b, c, d] = jac(x, z), s = a * a + b * b + c * c + d * d, det = a * d - b * c; return det <= 0 ? 0 : Math.sqrt(Math.max(0, (s - Math.sqrt(Math.max(0, s * s - 4 * det * det))) / 2)); };
  // 집들이 서로 겹치지 않도록, 너무 좁아지는 데가 있으면 굽이를 조금 줄인다
  for (let n = 0; n < 7; n++) {
    let lo = 9;
    for (let x = -210; x <= 230; x += 22) for (let z = -210; z <= 230; z += 22) lo = Math.min(lo, tight(x, z));
    if (lo > 1.0) break;
    k0 *= 0.86;
  }
  /** 그 자리에서 땅이 돌아간 각 (three.js rotation.y 와 같은 방향) */
  const rot = (x, z) => { const [a, b, c, d] = jac(x, z); return Math.atan2(b - c, a + d); };
  /** 그린 자리 → 제자리 (바로 앞에서 푼 자리가 가까우면 거기서 이어 푼다) */
  let lx = C, lz = C, lwx = C, lwz = C;
  const solve = (wx, wz) => {
    const r = Math.hypot(wx - C, wz - C);
    if (r > R1) return [wx, wz];
    let x, z;
    if (Math.abs(wx - lwx) + Math.abs(wz - lwz) < 40) { x = lx; z = lz; } else { const k = r < 400 ? SPREAD : 1.1; x = C + (wx - C) / k; z = C + (wz - C) / k; }
    for (let i = 0; i < 12; i++) {
      const [px, pz] = P(x, z), ex = wx - px, ez = wz - pz;
      if (ex * ex + ez * ez < 4e-4) break;
      const [ax, az] = P(x + 1, z), [bx, bz] = P(x, z + 1), a = ax - px, b = bx - px, c = az - pz, d = bz - pz, det = Math.max(0.2, a * d - b * c);
      x += (d * ex - b * ez) / det; z += (-c * ex + a * ez) / det;
    }
    lx = x; lz = z; lwx = wx; lwz = wz;
    return [x, z];
  };
  // 땅 높이를 재느라 한 마을에서 수만 번 부른다 — 24m 눈마다 풀어 둔 것 사이를 잇고 한 번만 바로잡는다 (오차 0.1m 안쪽)
  const Q = 24, memo = new Map();
  const at = (i, j) => { const k = i * 4096 + j; let v = memo.get(k); if (!v) memo.set(k, v = solve(i * Q, j * Q)); return v; };
  const inv = (wx, wz) => {
    if (Math.hypot(wx - C, wz - C) > R1) return [wx, wz];
    const i = Math.floor(wx / Q), j = Math.floor(wz / Q), u = wx / Q - i, v = wz / Q - j, o = at(i, j), e = at(i + 1, j), s = at(i, j + 1), q = at(i + 1, j + 1);
    const m = (k, a, b) => (o[k] * (1 - a) + e[k] * a) * (1 - b) + (s[k] * (1 - a) + q[k] * a) * b, x = m(0, u, v), z = m(1, u, v);
    const [px, pz] = P(x, z), ex = (wx - px) / Q, ez = (wz - pz) / Q, du = k => (e[k] - o[k]) * (1 - v) + (q[k] - s[k]) * v, dv = k => (s[k] - o[k]) * (1 - u) + (q[k] - e[k]) * u;
    return [x + du(0) * ex + dv(0) * ez, z + du(1) * ex + dv(1) * ez];
  };
  return { P, inv, solve, rot, jac, tight };
}
