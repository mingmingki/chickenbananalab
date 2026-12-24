// 길 하나 = 굽은 선 (그린 자리, m). 마을 짜임(townplan.js)이 만들고, 노면(roadmesh.js)·소품(roads.js)이 이 선을 따라 놓인다.
const norm = (x, z) => { const l = Math.hypot(x, z) || 1; return [x / l, z / l]; };
const along = (e, i) => (e.h ? [e.NZ[i], -e.NX[i]] : [-e.NZ[i], e.NX[i]]);   // 옆 방향 → 길 방향

/** 꺾은선 → 길이를 재 둔 길. h: 옆(n)의 방향 규칙 (가로길 n = 남쪽, 세로길 n = 동쪽) */
export function polyline(pts, h = true) {
  const n = pts.length, X = new Float64Array(n), Z = new Float64Array(n), L = new Float64Array(n), NX = new Float64Array(n), NZ = new Float64Array(n);
  for (let i = 0; i < n; i++) { X[i] = pts[i][0]; Z[i] = pts[i][1]; if (i) L[i] = L[i - 1] + Math.hypot(X[i] - X[i - 1], Z[i] - Z[i - 1]); }
  for (let i = 0; i < n; i++) { const a = Math.max(0, i - 1), b = Math.min(n - 1, i + 1), [tx, tz] = norm(X[b] - X[a], Z[b] - Z[a]); NX[i] = h ? -tz : tz; NZ[i] = h ? tx : -tx; }
  return { h, n, X, Z, L, NX, NZ, len: L[n - 1] };
}
/** 길을 따라 s(m) 간 자리: [x, z, nx, nz] (n = 옆 방향) */
export function atLine(e, s) {
  const { L, n } = e;
  if (s <= 0) return [e.X[0] + along(e, 0)[0] * s, e.Z[0] + along(e, 0)[1] * s, e.NX[0], e.NZ[0]];
  if (s >= e.len) { const t = along(e, n - 1); return [e.X[n - 1] + t[0] * (s - e.len), e.Z[n - 1] + t[1] * (s - e.len), e.NX[n - 1], e.NZ[n - 1]]; }
  let lo = 0, hi = n - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (L[m] <= s) lo = m; else hi = m; }
  const k = (s - L[lo]) / (L[hi] - L[lo] || 1);
  return [e.X[lo] + (e.X[hi] - e.X[lo]) * k, e.Z[lo] + (e.Z[hi] - e.Z[lo]) * k, e.NX[lo] + (e.NX[hi] - e.NX[lo]) * k, e.NZ[lo] + (e.NZ[hi] - e.NZ[lo]) * k];
}
/** 옆으로 c(m) 비킨 자리 [x, z] */
export function offLine(e, s, c) { const p = atLine(e, s); return [p[0] + p[2] * c, p[1] + p[3] * c]; }
/** 길을 step 마다 나눈 자리 */
export function eachStep(e, step, fn) { for (let s = step / 2; s < e.len; s += step) fn(s); }
