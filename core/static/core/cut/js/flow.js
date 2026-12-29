// How pictures move: points that are followed from frame to frame. Used against trembling and to follow a thing.
import { clamp } from "@cut/model";

/** A small grey picture and two that are half and a quarter as large. */
export class Grey {
  constructor(w, h, d, levels = 3) {
    this.w = w; this.h = h; this.d = d; this.half = null; if (levels < 2 || w <= 60 || h <= 40) return; const a = w >> 1, b = h >> 1, o = new Float32Array(a * b);
    for (let y = 0; y < b; y++) { const p = y * 2 * w, q = p + w; for (let x = 0; x < a; x++) { const i = x * 2; o[y * a + x] = (d[p + i] + d[p + i + 1] + d[q + i] + d[q + i + 1]) * 0.25; } } this.half = new Grey(a, b, o, levels - 1);
  }
  static of(rgba, w, h) { const d = new Float32Array(w * h); for (let i = 0, j = 0; i < d.length; i++, j += 4) d[i] = rgba[j] * 0.299 + rgba[j + 1] * 0.587 + rgba[j + 2] * 0.114; return new Grey(w, h, d); }
}
/** Places with an edge in both directions, spread over the whole picture. */
export function corners(g, across = 18, down = 11) {
  const l = [], { w, h, d } = g, rim = 10;
  for (let r = 0; r < down; r++) for (let c = 0; c < across; c++) {
    const x0 = rim + Math.floor(((w - 2 * rim) * c) / across), x1 = rim + Math.floor(((w - 2 * rim) * (c + 1)) / across), y0 = rim + Math.floor(((h - 2 * rim) * r) / down), y1 = rim + Math.floor(((h - 2 * rim) * (r + 1)) / down); let best = 60, ax = 0, ay = 0;
    for (let y = y0; y < y1; y += 2) for (let x = x0; x < x1; x += 2) { const low = edge(d, w, x, y); if (low > best) { best = low; ax = x; ay = y; } } if (ax > 0) l.push([ax, ay]);
  }
  return l;
}
function edge(d, w, x, y) { let a = 0, b = 0, m = 0; for (let v = -2; v <= 2; v += 2) for (let u = -2; u <= 2; u += 2) { const i = (y + v) * w + x + u, gx = d[i + 1] - d[i - 1], gy = d[i + w] - d[i - w]; a += gx * gx; b += gy * gy; m += gx * gy; } return (a + b) / 2 - Math.sqrt(((a - b) / 2) ** 2 + m * m); }

const R = 6, SIDE = 2 * R + 1, N = SIDE * SIDE, GX = new Float32Array(N), GY = new Float32Array(N), SV = new Float32Array(N);
/** Where a place of one picture is in the next, from coarse to fine. Gives [x, y] or null. */
export function follow(a, b, px0, py0) {
  const A = [], B = []; for (let m = a, n = b; m && n; m = m.half, n = n.half) { A.push(m); B.push(n); } let dx = 0, dy = 0;
  for (let level = A.length - 1; level >= 0; level--) {
    const s = A[level].d, t = B[level].d, w = A[level].w, h = A[level].h, k = 1 << level, ix = Math.floor(px0 / k), iy = Math.floor(py0 / k); dx *= 2; dy *= 2; if (level === A.length - 1) dx = dy = 0; if (ix - R <= 1 || iy - R <= 1 || ix + R >= w - 2 || iy + R >= h - 2) { if (level === 0) return null; continue; }
    let gxx = 0, gyy = 0, gxy = 0, n = 0; for (let y = -R; y <= R; y++) for (let i = (iy + y) * w + ix - R, e = i + SIDE; i < e; i++, n++) { const u = (s[i + 1] - s[i - 1]) * 0.5, v = (s[i + w] - s[i - w]) * 0.5; GX[n] = u; GY[n] = v; SV[n] = s[i]; gxx += u * u; gyy += v * v; gxy += u * v; }
    const det = gxx * gyy - gxy * gxy; if (det <= 1) { if (level === 0) return null; continue; } let good = false;
    for (let z = 0; z < 10; z++) {
      const fx = ix + dx, fy = iy + dy, x0 = Math.floor(fx), y0 = Math.floor(fy); if (x0 - R <= 0 || y0 - R <= 0 || x0 + R >= w - 2 || y0 + R >= h - 2) { good = false; break; } const ax = fx - x0, ay = fy - y0, q00 = (1 - ax) * (1 - ay), q10 = ax * (1 - ay), q01 = (1 - ax) * ay, q11 = ax * ay; let bx = 0, by = 0; n = 0;
      for (let y = -R; y <= R; y++) for (let j = (y0 + y) * w + x0 - R, e = j + SIDE; j < e; j++, n++) { const v = SV[n] - (t[j] * q00 + t[j + 1] * q10 + t[j + w] * q01 + t[j + w + 1] * q11); bx += v * GX[n]; by += v * GY[n]; }
      const ux = (gyy * bx - gxy * by) / det, uy = (gxx * by - gxy * bx) / det; dx += ux; dy += uy; good = true; if (ux * ux + uy * uy < 0.0004) break;
    }
    if (level === 0) {
      if (!good) return null; const fx = ix + dx, fy = iy + dy, x0 = Math.floor(fx), y0 = Math.floor(fy); if (x0 - R <= 0 || y0 - R <= 0 || x0 + R >= w - 2 || y0 + R >= h - 2) return null; const ax = fx - x0, ay = fy - y0; let ms = 0, mt = 0, ss = 0, tt = 0, st = 0; n = 0;
      for (let y = -R; y <= R; y++) for (let j = (y0 + y) * w + x0 - R, e = j + SIDE; j < e; j++, n++) { const p = SV[n], q = (t[j] * (1 - ax) + t[j + 1] * ax) * (1 - ay) + (t[j + w] * (1 - ax) + t[j + w + 1] * ax) * ay; ms += p; mt += q; ss += p * p; tt += q * q; st += p * q; }
      const va = ss / N - ((ms / N) * ms) / N, vb = tt / N - ((mt / N) * mt) / N; if (st / N - ((ms / N) * mt) / N < 0.75 * Math.sqrt(Math.max(1, va * vb))) return null;
    }
  }
  return Math.abs(dx) < a.w * 0.3 && Math.abs(dy) < a.h * 0.3 ? [px0 + dx, py0 + dy] : null;
}
/** How different two pictures are, 0 to 255. */
export function apart(a, b) { const x = a.half?.half || a.half, y = b.half?.half || b.half; if (!x || !y || x.d.length !== y.d.length) return 255; let s = 0; for (let i = 0; i < x.d.length; i++) s += Math.abs(x.d[i] - y.d[i]); return s / x.d.length; }

/** The one movement most points agree on: {x, y} in parts of the width, turn, growth as a logarithm. Null after a cut. */
export function between(a, b) {
  if (a.w !== b.w || a.h !== b.h) return null; const cx = a.w / 2, cy = a.h / 2, F = [], T = [], all = corners(a);
  for (const [x, y] of all) { const q = follow(a, b, x, y); if (!q) continue; const r = follow(b, a, q[0], q[1]); if (!r || Math.hypot(r[0] - x, r[1] - y) >= 0.7) continue; F.push([x - cx, y - cy]); T.push([q[0] - cx, q[1] - cy]); } const n = F.length; if (n < 10 || n * 5 < all.length) return null;
  const fit = l => { let mx = 0, my = 0, nx = 0, ny = 0; for (const i of l) { mx += F[i][0]; my += F[i][1]; nx += T[i][0]; ny += T[i][1]; } const k = l.length; mx /= k; my /= k; nx /= k; ny /= k; let s = 0, p = 0, q = 0; for (const i of l) { const x = F[i][0] - mx, y = F[i][1] - my, u = T[i][0] - nx, v = T[i][1] - ny; s += x * x + y * y; p += x * u + y * v; q += x * v - y * u; } if (s <= 1) return null; const A = p / s, B = q / s; return [A, B, nx - A * mx + B * my, ny - B * mx - A * my]; };
  const near = (m, far) => { const l = []; for (let i = 0; i < n; i++) { const [x, y] = F[i]; if (Math.hypot(m[0] * x - m[1] * y + m[2] - T[i][0], m[1] * x + m[0] * y + m[3] - T[i][1]) < far) l.push(i); } return l; };
  let seed = 1, best = []; const pick = () => { seed = (Math.imul(seed, 1103515245) + 12345) >>> 0; return (seed >>> 8) % n; };
  for (let z = 0; z < 80; z++) { const i = pick(), j = pick(); if (i === j || Math.hypot(F[i][0] - F[j][0], F[i][1] - F[j][1]) <= cx * 0.25) continue; const m = fit([i, j]); if (!m) continue; const l = near(m, 0.8); if (l.length > best.length) { best = l; if (l.length > n * 0.9) break; } }
  if (best.length < Math.max(8, n * 0.3)) return null; let m = fit(best); if (!m) return null; for (let z = 0; z < 2; z++) { const l = near(m, 0.6); if (l.length >= 8) m = fit(l) || m; } return { x: m[2] / a.w, y: m[3] / a.w, turn: Math.atan2(m[1], m[0]), grow: Math.log(Math.max(0.2, Math.hypot(m[0], m[1]))) };
}

// ---- the calm way of a camera
/** What has to be done to every frame of a clip, and how much larger the picture must be so that no edge shows. `l`: rows of [at, x, y, turn, grow, cut]. */
export function calmWay(l, much, ratio) {
  const at = l.map(f => f[0]), none = () => [0, 0, 0, 0]; if (l.length < 3) return { at, fix: l.map(none), zoom: 1 }; const wide = 0.25 + (1.15 * much) / 100, most = 1.06 + (0.2 * much) / 100, fix = []; let i = 0;
  while (i < l.length) {
    let j = i + 1; while (j < l.length && !l[j][5]) j++; const path = [], sum = none(); for (let k = i; k < j; k++) { if (k > i) for (let z = 0; z < 4; z++) sum[z] += l[k][z + 1]; path.push(sum.slice()); } const n = path.length, step = n > 1 ? (l[j - 1][0] - l[i][0]) / (n - 1) : 1 / 30, r = Math.max(1, Math.round((wide * 2.5) / Math.max(0.001, step))), w = Array.from({ length: r + 1 }, (_, k) => Math.exp(-(((k * step) / wide) ** 2) / 2));
    // Beyond its ends the way goes on as it went, turned about its last place, so a pan is not held back there.
    const get = (k, z) => (k < 0 ? path[0][z] * 2 - path[Math.min(n - 1, -k)][z] : k >= n ? path[n - 1][z] * 2 - path[Math.max(0, 2 * n - 2 - k)][z] : path[k][z]);
    for (let k = 0; k < n; k++) { const o = none(); for (let z = 0; z < 4; z++) { let s = path[k][z] * w[0], c = w[0]; for (let d = 1; d <= r; d++) { s += (get(k - d, z) + get(k + d, z)) * w[d]; c += w[d] * 2; } o[z] = s / c - path[k][z]; } fix.push(o); } i = j;
  }
  const need = m => { const c = Math.cos(Math.abs(m[2])), s = Math.sin(Math.abs(m[2])), g = Math.exp(m[3]), x = 2 * Math.abs(m[0]), y = 2 * Math.abs(m[1]); return Math.max((c + s / ratio) / Math.max(0.05, g - x * c - y * s), (c + s * ratio) / Math.max(0.05, g - ratio * (y * c + x * s))); };
  const zoom = Math.min(most, fix.reduce((a, m) => Math.max(a, need(m)), 1)); return { at, zoom, fix: fix.map(m => { if (need(m) <= zoom) return m; let a = 0, b = 1; for (let z = 0; z < 14; z++) { const k = (a + b) / 2; if (need(m.map(v => v * k)) > zoom) b = k; else a = k; } return m.map(v => v * a); }) };
}
/** The matrix from the calm picture back to the file, for the frame that is on the screen at `t`. Places are parts of the picture. */
export function calmAt(way, t, ratio) {
  if (!way.at.length) return null; let a = 0, b = way.at.length; while (a < b) { const m = (a + b) >> 1; if (way.at[m] > t + 0.0015) b = m; else a = m + 1; } const [x, y, turn, grow] = way.fix[Math.max(0, a - 1)], z = way.zoom, k = 1 / (z * Math.exp(grow)), c = Math.cos(turn) * k, s = Math.sin(turn) * k, mx = 0.5 + x * z, my = 0.5 + y * z * ratio;
  return new Float32Array([c, -s * ratio, 0, s / ratio, c, 0, 0.5 - c * mx - (s / ratio) * my, 0.5 + s * ratio * mx - c * my, 1]);
}

// ---- one thing that is followed
const T = 20;
const patch = (g, b) => { const o = new Float32Array(T * T), { w, h, d } = g; let s = 0; for (let j = 0; j < T; j++) for (let i = 0; i < T; i++) { const x = clamp((b.x + (b.w * (i + 0.5)) / T) * w - 0.5, 0, w - 1.01), y = clamp((b.y + (b.h * (j + 0.5)) / T) * h - 0.5, 0, h - 1.01), x0 = Math.floor(x), y0 = Math.floor(y), u = x - x0, v = y - y0, q = y0 * w + x0; s += o[j * T + i] = (d[q] * (1 - u) + d[q + 1] * u) * (1 - v) + (d[q + w] * (1 - u) + d[q + w + 1] * u) * v; } s /= T * T; let e = 0; for (let i = 0; i < o.length; i++) { o[i] -= s; e += o[i] * o[i]; } e = Math.sqrt(e) || 1; for (let i = 0; i < o.length; i++) o[i] /= e; return o; };
const like = (a, b) => { let s = 0; for (let i = 0; i < a.length; i++) s += a[i] * b[i]; return s; };
const mid = l => { l.sort((a, b) => a - b); return l[l.length >> 1]; };
/** Watches one thing from picture to picture. Boxes are {x, y, w, h} in parts of the picture, from the upper left corner. */
export class Eye {
  constructor(g, box) { this.g = g; this.box = { ...box }; this.first = patch(g, box); this.last = this.first; this.sure = 1; this.miss = 0; }
  next(g) {
    const a = this.g, b = this.box, pts = [], n = 11, W = g.w, H = g.h; for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { const x = (b.x + b.w * (0.08 + (0.84 * i) / (n - 1))) * W, y = (b.y + b.h * (0.08 + (0.84 * j) / (n - 1))) * H; if (x < 9 || y < 9 || x > W - 10 || y > H - 10) continue; const q = follow(a, g, x, y); if (!q) continue; const r = follow(g, a, q[0], q[1]); if (r && Math.hypot(r[0] - x, r[1] - y) < 1.2) pts.push([x, y, q[0], q[1]]); }
    let box = null; if (pts.length >= 6) {
      const dx = mid(pts.map(p => p[2] - p[0])), dy = mid(pts.map(p => p[3] - p[1])), l = []; for (let i = 0; i < pts.length; i++) for (let j = i + 1; j < pts.length; j += 1 + (pts.length >> 4)) { const p = pts[i], q = pts[j], d = Math.hypot(p[0] - q[0], p[1] - q[1]); if (d > 3) l.push(Math.hypot(p[2] - q[2], p[3] - q[3]) / d); } const k = l.length > 8 ? clamp(mid(l), 0.9, 1.1) : 1, off = mid(pts.map(p => Math.hypot(p[2] - p[0] - dx, p[3] - p[1] - dy))); if (off < Math.max(4, b.w * W * 0.2)) box = { x: b.x + dx / W - (b.w * (k - 1)) / 2, y: b.y + dy / H - (b.h * (k - 1)) / 2, w: b.w * k, h: b.h * k };
    }
    const look = (from, reach, step, sizes) => { let top = -1, at = null; for (const k of sizes) for (let j = -reach; j <= reach; j++) for (let i = -reach; i <= reach; i++) { const q = { w: from.w * k, h: from.h * k }; q.x = from.x + from.w / 2 - q.w / 2 + i * step * from.w; q.y = from.y + from.h / 2 - q.h / 2 + j * step * from.h; const p = patch(g, q), v = Math.max(like(p, this.first), like(p, this.last) * 0.96) - (Math.abs(i) + Math.abs(j)) * 0.002; if (v > top) { top = v; at = q; } } return [top, at]; };
    if (!box) { const [v, q] = look(b, 6, 0.12, [0.92, 1, 1.09]); if (v > 0.72) box = q; else { this.sure = 0; this.miss++; this.g = g; return null; } }
    // Small steps add up to large mistakes, so it is held against how it looked in the beginning.
    const [v, q] = look(box, 2, 0.035, [0.985, 1, 1.015]); if (v > 0.55) { const m = v > 0.8 ? 0.7 : 0.35; for (const k of ["x", "y", "w", "h"]) box[k] += (q[k] - box[k]) * m; } this.sure = Math.max(0, Math.min(1, (v + 0.25) * Math.min(1, 0.4 + pts.length / 40))); if (v > 0.8) this.last = patch(g, box); this.g = g; this.box = box; return { ...box };
  }
}

// ---- from places to keys
/** Takes the trembling out of boxes: the middle one of three, then a soft mean over a third of a second. Rows are {at, x, y, w, h}. */
export function calm(l) {
  if (l.length < 3) return l; const vals = f => { const v = l.map(f), m = v.map((x, i) => (i === 0 || i === v.length - 1 ? x : [v[i - 1], x, v[i + 1]].sort((a, b) => a - b)[1])); return m.map((_, i) => { const r = Math.min(2, i, m.length - 1 - i), w = [1, 0.75, 0.35]; let s = 0, n = 0; for (let k = -r; k <= r; k++) { s += m[i + k] * w[Math.abs(k)]; n += w[Math.abs(k)]; } return s / n; }); };
  const x = vals(b => b.x + b.w / 2), y = vals(b => b.y + b.h / 2), w = vals(b => b.w), h = vals(b => b.h); return l.map((b, i) => ({ at: b.at, x: x[i] - w[i] / 2, y: y[i] - h[i] / 2, w: w[i], h: h[i] }));
}
/** As few keys as the way needs. Rows are {at, x, y, size}: the middle of the thing. */
export function fewKeys(l, off = 0.0025, much = 1) {
  if (l.length < 3) return l; const keep = new Set([0, l.length - 1]), open = [[0, l.length - 1]]; while (open.length) { const [a, b] = open.pop(); if (b - a < 2) continue; let worst = 0, at = a; for (let i = a + 1; i < b; i++) { const u = (l[i].at - l[a].at) / Math.max(1e-6, l[b].at - l[a].at), m = k => l[a][k] + (l[b][k] - l[a][k]) * u, s = l[a].size * Math.pow(l[b].size / l[a].size, u), d = Math.max(Math.abs(m("x") - l[i].x), Math.abs(m("y") - l[i].y), (Math.abs(s - l[i].size) * much) / 2); if (d > worst) { worst = d; at = i; } } if (worst > off) { keep.add(at); open.push([a, at], [at, b]); } } return [...keep].sort((a, b) => a - b).map(i => l[i]);
}
