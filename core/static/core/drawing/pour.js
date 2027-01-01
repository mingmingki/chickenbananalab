/* ABCHICKEND DRAWING 웹판 - 채우기, 요술봉, 자동 밑색의 칸 나누기. 화면이 멈추지 않게 따로 도는 일꾼(Worker) 안에서 계산한다. */
(function (root) {
  'use strict';
  // 이어져 있고 색이 비슷한 곳
  function flood(d, w, h, x, y, tol, only) {
    var m = new Uint8Array(w * h), x0 = x, x1 = x, y0 = y, y1 = y; if (x < 0 || y < 0 || x >= w || y >= h) return {m: m, r: null};
    var o = (y * w + x) * 4, c0 = d[o], c1 = d[o + 1], c2 = d[o + 2], c3 = d[o + 3], stack = [x, y];
    function same(i) { if (m[i] || (only && only[i] < 128)) return false; var q = i * 4; return Math.abs(d[q] - c0) <= tol && Math.abs(d[q + 1] - c1) <= tol && Math.abs(d[q + 2] - c2) <= tol && Math.abs(d[q + 3] - c3) <= tol; }
    while (stack.length) {
      var sy = stack.pop(), sx = stack.pop(), row = sy * w; if (!same(row + sx)) continue; var a = sx, z = sx; while (a > 0 && same(row + a - 1)) a--; while (z < w - 1 && same(row + z + 1)) z++; m.fill(255, row + a, row + z + 1);
      if (a < x0) x0 = a; if (z > x1) x1 = z; if (sy < y0) y0 = sy; if (sy > y1) y1 = sy;
      for (var k = -1; k < 2; k += 2) { var ny = sy + k; if (ny < 0 || ny >= h) continue; var open = false, r = ny * w; for (var i = a; i <= z; i++) { var s = same(r + i); if (s && !open) stack.push(i, ny); open = s; } }
    }
    return m[y * w + x] ? {m: m, r: {x0: x0, y0: y0, x1: x1 + 1, y1: y1 + 1}} : {m: m, r: null};
  }
  // 이어져 있지 않아도 색이 비슷한 곳 모두
  function every(d, w, h, x, y, tol, only) { var m = new Uint8Array(w * h), o = (y * w + x) * 4, c0 = d[o], c1 = d[o + 1], c2 = d[o + 2], c3 = d[o + 3], n = w * h, x0 = w, x1 = -1, y0 = h, y1 = -1; for (var i = 0, q = 0; i < n; i++, q += 4) if (Math.abs(d[q] - c0) <= tol && Math.abs(d[q + 1] - c1) <= tol && Math.abs(d[q + 2] - c2) <= tol && Math.abs(d[q + 3] - c3) <= tol && !(only && only[i] < 128)) { m[i] = 255; var a = i % w, b = (i / w) | 0; if (a < x0) x0 = a; if (a > x1) x1 = a; if (b < y0) y0 = b; if (b > y1) y1 = b; } return {m: m, r: x1 < 0 ? null : {x0: x0, y0: y0, x1: x1 + 1, y1: y1 + 1}}; }
  // 값이 v인 가장 가까운 점까지의 거리(3이 한 점)
  function distance(m, w, h, v) {
    var f = new Int32Array(w * h).fill(1000000), x, y, i, b;
    for (y = 0; y < h; y++) for (x = 0; x < w; x++) { i = y * w + x; if (m[i] === v) { f[i] = 0; continue; } b = f[i]; if (x > 0) b = Math.min(b, f[i - 1] + 3); if (y > 0) { b = Math.min(b, f[i - w] + 3); if (x > 0) b = Math.min(b, f[i - w - 1] + 4); if (x < w - 1) b = Math.min(b, f[i - w + 1] + 4); } f[i] = b; }
    for (y = h - 1; y >= 0; y--) for (x = w - 1; x >= 0; x--) { i = y * w + x; b = f[i]; if (x < w - 1) b = Math.min(b, f[i + 1] + 3); if (y < h - 1) { b = Math.min(b, f[i + w] + 3); if (x < w - 1) b = Math.min(b, f[i + w + 1] + 4); if (x > 0) b = Math.min(b, f[i + w - 1] + 4); } f[i] = b; } return f;
  }
  function spread(m, same, w, h, most) {
    var cost = new Int32Array(w * h).fill(0x7fffffff), rings = [], n = w * h, i, c, k, x, y; for (i = 0; i <= most; i++) rings.push([]);
    for (i = 0; i < n; i++) if (m[i]) { x = i % w; if ((x > 0 && !m[i - 1]) || (x < w - 1 && !m[i + 1]) || (i >= w && !m[i - w]) || (i < w * (h - 1) && !m[i + w])) { cost[i] = 0; rings[0].push(i); } }
    var ways = [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [1, -1], [-1, 1], [-1, -1]];
    for (c = 0; c <= most; c++) for (k = 0; k < rings[c].length; k++) { i = rings[c][k]; if (cost[i] !== c) continue; x = i % w; y = (i / w) | 0; for (var q = 0; q < 8; q++) { var a = x + ways[q][0], b = y + ways[q][1]; if (a < 0 || b < 0 || a >= w || b >= h) continue; var j = b * w + a; if (m[j] || !same[j]) continue; if (q > 3 && !same[y * w + a] && !same[b * w + x]) continue; var e = c + (q > 3 ? 4 : 3); if (e <= most && e < cost[j]) { cost[j] = e; rings[e].push(j); } } }
    rings.forEach(function (r) { r.forEach(function (i) { m[i] = 255; }); });
  }
  // 색이 둘레의 선 아래로 조금 들어간다. 선 가운데까지만, 반대쪽으로는 나가지 않는다.
  function climb(m, r, d, w, h, seed, tol, only, steps) {
    var s = seed * 4, edge = [], x, y, i; function off(i) { var q = i * 4; return Math.max(Math.abs(d[q] - d[s]), Math.abs(d[q + 1] - d[s + 1]), Math.abs(d[q + 2] - d[s + 2]), Math.abs(d[q + 3] - d[s + 3])); }
    function ends(i, height) { var x = i % w, y = (i / w) | 0; for (var q = 0; q < 4; q++) { var dx = [1, -1, 0, 0][q], dy = [0, 0, 1, -1][q]; for (var k = 1; k < 3; k++) { var a = x + dx * k, b = y + dy * k; if (a < 0 || b < 0 || a >= w || b >= h) break; var j = b * w + a; if (!m[j] && off(j) + 12 < height) return true; } } return false; }
    for (y = Math.max(0, r.y0); y < Math.min(h, r.y1); y++) for (x = Math.max(0, r.x0); x < Math.min(w, r.x1); x++) { i = y * w + x; if (m[i] && ((x > 0 && !m[i - 1]) || (x < w - 1 && !m[i + 1]) || (y > 0 && !m[i - w]) || (y < h - 1 && !m[i + w]))) edge.push(i); }
    for (var t = 0; t < steps && edge.length; t++) { var fresh = new Set(); edge.forEach(function (i) { var low = off(i), x = i % w, y = (i / w) | 0; function look(j) { if (m[j] || (only && only[j] < 128)) return; var n = off(j); if (n > tol && n + 12 >= low && !ends(j, n)) fresh.add(j); } if (x > 0) look(i - 1); if (x < w - 1) look(i + 1); if (y > 0) look(i - w); if (y < h - 1) look(i + w); }); fresh.forEach(function (j) { m[j] = 255; }); edge = Array.from(fresh); }
  }
  function pour(o) {
    var d = o.d, w = o.w, h = o.h, x = o.x, y = o.y, tol = o.tol, only = o.only || null, closing = o.closing || 0, under = o.under || 0, a; if (x < 0 || y < 0 || x >= w || y >= h) return {m: new Uint8Array(w * h), r: null};
    if (o.all) return every(d, w, h, x, y, tol, only);
    if (closing > 0) {
      var n = w * h, same = new Uint8Array(n), p = (y * w + x) * 4, i, q; for (i = 0, q = 0; i < n; i++, q += 4) if (!(only && only[i] < 128) && Math.abs(d[q] - d[p]) <= tol && Math.abs(d[q + 1] - d[p + 1]) <= tol && Math.abs(d[q + 2] - d[p + 2]) <= tol && Math.abs(d[q + 3] - d[p + 3]) <= tol) same[i] = 255;
      var reach = Math.floor(closing * 1.5), far = distance(same, w, h, 0); if (far[y * w + x] <= reach) return pour(Object.assign({}, o, {closing: 0})); var open = new Uint8Array(n * 4); for (i = 0; i < n; i++) if (far[i] > reach) open.fill(255, i * 4, i * 4 + 4);
      a = flood(open, w, h, x, y, 0); if (!a.r) return a; spread(a.m, same, w, h, Math.floor(reach * 1.5) + 4); var g = closing * 2 + 2; a.r = {x0: Math.max(0, a.r.x0 - g), y0: Math.max(0, a.r.y0 - g), x1: Math.min(w, a.r.x1 + g), y1: Math.min(h, a.r.y1 + g)};
    } else a = flood(d, w, h, x, y, tol, only);
    if (under > 0 && a.r) { climb(a.m, a.r, d, w, h, y * w + x, tol, only, under); a.r = {x0: Math.max(0, a.r.x0 - under), y0: Math.max(0, a.r.y0 - under), x1: Math.min(w, a.r.x1 + under), y1: Math.min(h, a.r.y1 + under)}; }
    return a;
  }
  // ---------------------------------------------------------------- 자동 밑색: 선으로 막힌 칸들로 나눈다
  // 선에서 가장 먼 곳부터 물이 차오르듯 넓힌다. 두 칸이 만나는 목이 틈보다 좁으면 그 자리에서 나누고, 넓으면 한 칸으로 잇는다.
  // 색은 선 아래 가운데까지 자라고, 아주 작은 칸은 가장 길게 맞닿은 칸에 붙는다.
  function split(o) {
    var W = o.w, H = o.h, step = W * H > 9e6 ? 2 : 1, w = Math.ceil(W / step), h = Math.ceil(H / step), n = w * h, d = o.d, P = o.paper || [255, 255, 255], only = o.only || null, ink = new Uint8Array(n), x, y, i, j, q, v, s, t, c;
    for (y = 0, q = 0; y < H; y++) { var row = ((y / step) | 0) * w; for (x = 0; x < W; x++, q += 4) { v = 255 - d[q + 3]; var r = Math.abs(d[q] + P[0] * v / 255 - P[0]), g = Math.abs(d[q + 1] + P[1] * v / 255 - P[1]), b = Math.abs(d[q + 2] + P[2] * v / 255 - P[2]); v = Math.max(r, g, b) * 0.5 + (r * 0.3 + g * 0.59 + b * 0.11) * 0.5; i = row + ((x / step) | 0); if (v > ink[i]) ink[i] = v; } } d = o.d = null;
    var off = null; if (only) { off = new Uint8Array(n); for (y = 0; y < h; y++) for (x = 0; x < w; x++) if (only[y * step * W + Math.min(W - 1, x * step)] < 128) off[y * w + x] = 1; }
    // 선으로 볼 진하기: 이 그림에서 진한 선의 몇 할
    var many = new Float64Array(256), sum = 0; for (i = 0; i < n; i++) if (ink[i] > 12 && !(off && off[i])) { many[ink[i]]++; sum++; } if (!sum) return {n: 0}; for (v = 255, s = 0; v > 12; v--) { s += many[v]; if (s >= sum * 0.12) break; } var bar = Math.min(140, Math.max(13, v * (o.faint || 0.35)));
    for (i = 0; i < n; i++) ink[i] = ink[i] >= bar || (off && off[i]) ? 1 : 0;
    // 먼 곳부터 차례로 세운다
    var far = distance(ink, w, h, 1), top = 0, free = 0; for (i = 0; i < n; i++) if (!ink[i]) { free++; if (far[i] >= 1000000) far[i] = 3 * (w + h); if (far[i] > top) top = far[i]; } if (!free) return {n: 0};
    var at = new Int32Array(top + 2), order = new Int32Array(free); for (i = 0; i < n; i++) if (!ink[i]) at[top - far[i] + 1]++; for (i = 1; i < at.length; i++) at[i] += at[i - 1]; for (i = 0; i < n; i++) if (!ink[i]) order[at[top - far[i]]++] = i; at = null;
    var lab = new Int32Array(n), up = new Int32Array(1024), peak = new Int32Array(1024), spot = new Int32Array(1024), count = 0, neck = Math.round((o.closing || 0) / step * 1.5); function root(a) { while (up[a] !== a) { up[a] = up[up[a]]; a = up[a]; } return a; } function more(a) { var b = new Int32Array(a.length * 2); b.set(a); return b; }
    for (j = 0; j < free; j++) {
      i = order[j]; x = i % w; y = (i / w) | 0; s = far[i]; var best = 0, high = -1, near = 0, l = [];
      for (var dy = -1; dy < 2; dy++) { if (y + dy < 0 || y + dy >= h) continue; for (var dx = -1; dx < 2; dx++) { if ((!dx && !dy) || x + dx < 0 || x + dx >= w) continue; q = i + dy * w + dx; t = lab[q]; if (!t || (dx && dy && ink[i + dx] && ink[i + dy * w])) continue; t = root(t); if (l.indexOf(t) < 0) l.push(t); c = far[q] * 2 + (dx && dy ? 0 : 1); if (c > high) { high = c; best = t; } } }
      if (!best) { count++; if (count >= up.length) { up = more(up); peak = more(peak); spot = more(spot); } up[count] = count; peak[count] = s; spot[count] = i; lab[i] = count; continue; }
      for (q = 0; q < l.length; q++) { t = l[q]; if (t === best) continue; near = Math.min(peak[t], peak[best]); if (s >= neck || s * 2 >= near) { if (peak[t] > peak[best]) { up[best] = t; best = t; } else up[t] = best; } } lab[i] = best;
    } order = null;
    var id = new Int32Array(count + 1), N = 0; for (i = 1; i <= count; i++) if (up[i] === i) id[i] = ++N; for (i = 0; i < n; i++) if (lab[i]) lab[i] = id[root(lab[i])]; var home = new Int32Array(N + 1); for (i = 1; i <= count; i++) if (id[i]) home[id[i]] = spot[i]; up = peak = spot = id = null;
    var size = new Float64Array(N + 1); for (i = 0; i < n; i++) size[lab[i]]++;
    // 선 아래로: 가장 가까운 칸의 것이 된다
    var cost = far; for (i = 0; i < n; i++) cost[i] = lab[i] ? 0 : 1000000; function take(i, j, k) { if (lab[j] && cost[j] + k < cost[i]) { cost[i] = cost[j] + k; lab[i] = lab[j]; } }
    for (y = 0; y < h; y++) for (x = 0; x < w; x++) { i = y * w + x; if (!cost[i]) continue; if (x > 0) take(i, i - 1, 3); if (y > 0) { take(i, i - w, 3); if (x > 0) take(i, i - w - 1, 4); if (x < w - 1) take(i, i - w + 1, 4); } }
    for (y = h - 1; y >= 0; y--) for (x = w - 1; x >= 0; x--) { i = y * w + x; if (!cost[i]) continue; if (x < w - 1) take(i, i + 1, 3); if (y < h - 1) { take(i, i + w, 3); if (x < w - 1) take(i, i + w + 1, 4); if (x > 0) take(i, i + w - 1, 4); } } cost = far = null; if (off) for (i = 0; i < n; i++) if (off[i]) lab[i] = 0;
    // 그림의 바깥: 위 귀퉁이에 닿거나 한쪽 끝을 절반 넘게 차지한 칸
    var edge = [new Float64Array(N + 1), new Float64Array(N + 1), new Float64Array(N + 1)]; for (x = 0; x < w; x++) edge[0][lab[x]]++; for (y = 0; y < h; y++) { edge[1][lab[y * w]]++; edge[2][lab[y * w + w - 1]]++; } var out = new Uint8Array(N + 1); for (i = 1; i <= N; i++) if (edge[0][i] > w * 0.5 || edge[1][i] > h * 0.5 || edge[2][i] > h * 0.5) out[i] = 1; [0, w - 1].forEach(function (x) { var a = lab[x]; if (a && (edge[0][a] > w * 0.03 || edge[x ? 2 : 1][a] > h * 0.03)) out[a] = 1; });
    // 맞닿은 길이. 선 없이 맞닿은 곳은 더 친하다.
    var ties = []; for (i = 0; i <= N; i++) ties.push(null); function tie(a, b, k) { var m = ties[a] || (ties[a] = new Map()); m.set(b, (m.get(b) || 0) + k); }
    function meet(i, j) { var a = lab[i], b = lab[j]; if (a !== b && a && b) { var k = ink[i] || ink[j] ? 1 : 6; tie(a, b, k); tie(b, a, k); } } for (y = 0; y < h; y++) for (x = 0, i = y * w; x < w; x++, i++) { if (x < w - 1) meet(i, i + 1); if (y < h - 1) meet(i, i + w); }
    var into = new Int32Array(N + 1), l2 = []; for (i = 1; i <= N; i++) { into[i] = i; l2.push(i); } function end(a) { while (into[a] !== a) { into[a] = into[into[a]]; a = into[a]; } return a; } l2.sort(function (a, b) { return size[a] - size[b]; }); var least = (o.small || 0) / (step * step), left = N;
    l2.forEach(function (a) { if (end(a) !== a || !ties[a] || (size[a] >= least && left <= 60000)) return; var to = 0, most = 0; ties[a].forEach(function (k, b) { b = end(b); if (b === a) return; if (out[b] && !out[a]) k *= 0.3; if (k > most) { most = k; to = b; } }); if (!to) return; into[a] = to; size[to] += size[a]; if (out[a]) out[to] = 1; if (!ties[to]) ties[to] = new Map(); ties[a].forEach(function (k, b) { b = end(b); if (b !== to) { tie(to, b, k); tie(b, to, k); } }); ties[a] = null; left--; });
    // 넓은 칸부터 번호를 새로 매긴다
    var big = []; for (i = 1; i <= N; i++) if (into[i] === i) big.push(i); big.sort(function (a, b) { return size[b] - size[a]; }); if (big.length > 65000) big.length = 65000; var name = new Int32Array(N + 1), K = big.length; big.forEach(function (a, k) { name[a] = k + 1; }); for (i = 1; i <= N; i++) if (into[i] !== i) name[i] = name[end(i)];
    var m = new Uint16Array(W * H), box = new Int32Array((K + 1) * 4), area = new Float64Array(K + 1), spots = new Int32Array((K + 1) * 2), outer = new Uint8Array(K + 1), tint = new Uint8Array(K + 1); for (i = 1; i <= K; i++) { box[i * 4] = W; box[i * 4 + 1] = H; }
    for (y = 0, i = 0; y < H; y++) { q = ((y / step) | 0) * w; for (x = 0; x < W; x++, i++) { t = name[lab[q + ((x / step) | 0)]]; if (!t) continue; m[i] = t; area[t]++; t *= 4; if (x < box[t]) box[t] = x; if (y < box[t + 1]) box[t + 1] = y; if (x >= box[t + 2]) box[t + 2] = x + 1; if (y >= box[t + 3]) box[t + 3] = y + 1; } }
    // 맞닿은 칸끼리는 다른 색 번호(0~11)
    big.forEach(function (a, k) { k++; outer[k] = out[a]; spots[k * 2] = Math.min(W - 1, (home[a] % w) * step); spots[k * 2 + 1] = Math.min(H - 1, ((home[a] / w) | 0) * step); if (outer[k]) return; var used = new Float64Array(12), f = (k * 5) % 12, pick = -1; if (ties[a]) ties[a].forEach(function (z, b) { b = name[end(b)]; if (b && b < k && !outer[b]) used[tint[b]] += z; }); for (var e = 0; e < 12; e++) { var u = (f + e) % 12; if (pick < 0 || used[u] < used[pick]) pick = u; } tint[k] = pick; });
    var a = {n: K, m: m, box: box, area: area, spot: spots, out: outer, tint: tint, was: null, seen: null, share: null}; if (o.was) a.was = matches(m, o.was, K, area); if (o.pix) a.seen = colours(m, o.pix, W, H, K); return a;
  }
  // 새 칸마다 가장 많이 겹치는 옛 칸
  function matches(m, was, K, area) { var by = new Map(), best = new Int32Array(K + 1), most = new Float64Array(K + 1), n = m.length, i = 0; while (i < n) { var a = m[i], b = was[i], s = i; while (i < n && m[i] === a && was[i] === b) i++; if (a && b) { var k = a * 65536 + b; by.set(k, (by.get(k) || 0) + i - s); } } by.forEach(function (c, k) { var a = Math.floor(k / 65536); if (c > most[a] && c > area[a] * 0.5) { most[a] = c; best[a] = k % 65536; } }); return best; }
  // 칸마다 지금 칠해져 있는 색(없으면 -1)
  function colours(m, d, W, H, K) { var u = new Uint32Array(d.buffer, d.byteOffset, W * H), by = new Map(), o = new Int32Array(K + 1).fill(-1), most = new Float64Array(K + 1), skip = W * H > 2e6 ? 2 : 1; for (var y = 0; y < H; y += skip) { var i = y * W, z = i + W; while (i < z) { var a = m[i], c = u[i], s = i; while (i < z && m[i] === a && u[i] === c) i++; if (a) { var k = a * 4294967296 + c; by.set(k, (by.get(k) || 0) + i - s); } } } by.forEach(function (c, k) { var a = Math.floor(k / 4294967296), v = k - a * 4294967296; if (c > most[a]) { most[a] = c; var al = v >>> 24; o[a] = al < 128 ? -1 : Math.min(255, Math.round((v & 255) * 255 / al)) << 16 | Math.min(255, Math.round((v >>> 8 & 255) * 255 / al)) << 8 | Math.min(255, Math.round((v >>> 16 & 255) * 255 / al)); } }); return o; }
  // ---------------------------------------------------------------- 그림에서 선 찾기: 가느다란 뼈대만 남긴 뒤 따라가며 길과 굵기를 적는다
  // o: {d, w, h, fine: 얼마나 연한 선까지(0~1), least: 버릴 만큼 짧은 길이, most: 선으로 볼 가장 굵은 반지름}. 더 굵은 곳은 칠한 넓이로 본다.
  function trace(o) {
    var w = o.w, h = o.h, d = o.d, n = w * h, ink = new Uint8Array(n), i, q, x, y, v, s = 0, k, clear; for (i = 0, q = 3; i < n; i += 7, q += 28) s += d[q]; clear = s / Math.ceil(n / 7) < 190;
    // 둘레의 밝기보다 어두운 곳. paper: 종이까지 찍힌 그림이라 빈 곳을 흰 종이로 본다
    function darker(paper) {
      var lum = new Uint8Array(n), W1 = w + 1, sum = new Float64Array(W1 * (h + 1)), of = new Float64Array(W1 * (h + 1)), rad = Math.max(paper ? 8 : 6, Math.round(Math.min(w, h) / (paper ? 36 : 110))), t; for (y = 0, i = 0, q = 0; y < h; y++) { s = t = 0; for (x = 0; x < w; x++, i++, q += 4) { v = d[q] * 0.3 + d[q + 1] * 0.59 + d[q + 2] * 0.11; k = d[q + 3]; if (paper) { v += 255 - k; k = 255; } lum[i] = k ? Math.min(255, v * 255 / k) : 255; s += v; t += k; sum[(y + 1) * W1 + x + 1] = sum[y * W1 + x + 1] + s; of[(y + 1) * W1 + x + 1] = of[y * W1 + x + 1] + t; } }
      for (y = 0, i = 0; y < h; y++) { var y0 = Math.max(0, y - rad) * W1, y1 = Math.min(h, y + rad + 1) * W1; for (x = 0; x < w; x++, i++) { if (!paper && d[i * 4 + 3] < 110) { ink[i] = 0; continue; } var x0 = Math.max(0, x - rad), x1 = Math.min(w, x + rad + 1), a = (sum[y1 + x1] - sum[y0 + x1] - sum[y1 + x0] + sum[y0 + x0]) * 255 / Math.max(1, of[y1 + x1] - of[y0 + x1] - of[y1 + x0] + of[y0 + x0]); v = paper ? Math.max((Math.max(a, 120) * 0.985 - lum[i]) * 1.6, lum[i] < 110 ? (110 - lum[i]) * 2.4 : 0) : (0.97 - (lum[i] + 6) / (a + 6)) * 340; ink[i] = v < 0 ? 0 : v > 255 ? 255 : v; } }
    }
    var filled = false; if (!clear) darker(true); else {
      for (i = 0, q = 3; i < n; i++, q += 4) ink[i] = d[q];
      // 선이 아니라 색까지 칠한 그림이면 그 속의 어두운 선을 찾는다
      var solid = new Uint8Array(n), on = 0, fat = 0, light = 0, dist, tone = new Float64Array(256); for (i = 0; i < n; i++) solid[i] = ink[i] >= 128 ? 1 : 0; dist = distance(solid, w, h, 0); for (i = 0, q = 0; i < n; i++, q += 4) if (solid[i]) { on++; if (dist[i] > o.most * 3) fat++; tone[Math.min(255, Math.round((d[q] * 0.3 + d[q + 1] * 0.59 + d[q + 2] * 0.11) * 255 / d[q + 3]))]++; } for (v = 0, s = 0; v < 255 && s < on * 0.1; v++) s += tone[v]; for (v += 50; v < 256; v++) light += tone[v]; filled = fat > on * 0.3 && light > on * 0.15; if (filled) { darker(false); // 어두운 색이 칠해진 곳의 둘레도 선이다
        var band = Math.max(6, Math.min(w, h) / 130); for (i = 0, q = 0; i < n; i++, q += 4) if (solid[i] && dist[i] <= band && d[q] * 0.3 + d[q + 1] * 0.59 + d[q + 2] * 0.11 < 95) ink[i] = 255; } solid = dist = null;
    }
    // 진한 선의 몇 할부터 선으로 볼지
    var many = new Float64Array(256), all = 0; for (i = 0; i < n; i++) if (ink[i] > 10) { many[ink[i]]++; all++; } if (!all) return {lines: [], m: null}; for (v = 255, s = 0; v > 10; v--) { s += many[v]; if (s >= all * 0.2) break; } var bar = Math.min(clear && !filled ? 128 : 150, Math.max(12, v * (0.62 - 0.5 * (o.fine === undefined ? 0.5 : o.fine)))), m = new Uint8Array(n); for (i = 0; i < n; i++) m[i] = ink[i] >= bar ? 1 : 0;
    // 잡티: 아주 작은 조각은 버리고, 바늘구멍은 메운다
    function specks(val, most) { var seen = new Uint8Array(n), st = [], l, j, k; for (i = 0; i < n; i++) { if (m[i] !== val || seen[i]) continue; st.length = 0; l = []; st.push(i); seen[i] = 1; while (st.length) { j = st.pop(); if (l.length <= most) l.push(j); var X = j % w, Y = (j / w) | 0; for (k = 0; k < 8; k++) { if (val === 0 && k > 3) break; var a = X + DX[k], b = Y + DY[k]; if (a < 0 || b < 0 || a >= w || b >= h) continue; var z = b * w + a; if (!seen[z] && m[z] === val) { seen[z] = 1; st.push(z); } } } if (l.length <= most) for (k = 0; k < l.length; k++) m[l[k]] = val ? 0 : 1; } }
    var DX = [1, -1, 0, 0, 1, 1, -1, -1], DY = [0, 0, 1, -1, 1, -1, 1, -1]; specks(1, Math.max(3, o.least)); specks(0, 3);
    // 가장자리까지의 거리. 선의 가운데에서는 반지름이다.
    var far = distance(m, w, h, 0), area = null, most = o.most * 3, cores = []; for (i = 0; i < n; i++) if (m[i] && far[i] > most) cores.push(i);
    if (cores.length) { // 넓게 칠한 곳: 굵은 가운데에서 제 반지름만큼 퍼진 자리
      area = new Uint8Array(n); var reach = new Int32Array(n).fill(-1), top = 0, rings; cores.forEach(function (i) { if (far[i] > top) top = far[i]; }); rings = []; for (i = 0; i <= top + 4; i++) rings.push([]); cores.forEach(function (i) { reach[i] = far[i]; rings[far[i]].push(i); });
      for (v = top; v >= 0; v--) for (k = 0; k < rings[v].length; k++) { i = rings[v][k]; if (reach[i] !== v) continue; area[i] = 255; x = i % w; y = (i / w) | 0; for (q = 0; q < 8; q++) { var a1 = x + DX[q], b1 = y + DY[q]; if (a1 < 0 || b1 < 0 || a1 >= w || b1 >= h) continue; var j = b1 * w + a1, t = v - (q > 3 ? 4 : 3); if (t >= 0 && m[j] && t > reach[j]) { reach[j] = t; rings[t].push(j); } } }
      // 칠한 곳 속의 뼈대는 쓰지 않는다. 가장자리에서 조금 들어온 데까지만 선이 닿는다.
      var deep = distance(area, w, h, 0); for (i = 0; i < n; i++) if (area[i] && deep[i] > 9) m[i] = 0; reach = rings = deep = null;
    }
    var bone = new Uint8Array(m); thin(bone, w, h); for (x = 0; x < w; x++) bone[x] = bone[(h - 1) * w + x] = 0; for (y = 0; y < h; y++) bone[y * w] = bone[y * w + w - 1] = 0; if (area) for (i = 0; i < n; i++) if (area[i] && far[i] > 9 && bone[i] && !edgeOf(area, i, w)) bone[i] = 0;
    // 마디: 이웃이 둘이 아닌 점. 붙어 있는 갈림 점들은 한 마디로.
    var AX = [1, 1, 0, -1, -1, -1, 0, 1], AY = [0, 1, 1, 1, 0, -1, -1, -1], R = AX.map(function (a, k) { return AY[k] * w + a; }), pts = []; for (i = 0; i < n; i++) if (bone[i]) pts.push(i); function turns(i) { var c = 0, k; for (k = 0; k < 8; k++) if (!bone[i + R[k]] && bone[i + R[(k + 1) % 8]]) c++; return c; } function count(i) { var c = 0, k; for (k = 0; k < 8; k++) if (bone[i + R[k]]) c++; return c; }
    var node = new Int32Array(n), nodes = [null], paths = []; pts.forEach(function (i) { if (turns(i) !== 2) node[i] = -1; });
    pts.forEach(function (i) { if (node[i] !== -1) return; var id = nodes.length, st = [i], l = []; node[i] = id; while (st.length) { var j = st.pop(); l.push(j); for (var k = 0; k < 8; k++) if (node[j + R[k]] === -1) { node[j + R[k]] = id; st.push(j + R[k]); } } var sx = 0, sy = 0, r = 0; l.forEach(function (j) { sx += j % w; sy += (j / w) | 0; r = Math.max(r, far[j]); }); nodes.push({x: sx / l.length, y: sy / l.length, r: r / 3, l: l, ways: []}); });
    var gone = new Uint8Array(n); function follow(from, first) { var l = from ? [] : [first], prev = -1, i = first, k, j, id = 0; if (from) l.push(i); gone[i] = 1; for (;;) { var next = -1, end = 0; for (k = 0; k < 8; k++) { j = i + R[(k * 2 + (k > 3 ? 1 : 0)) % 8]; if (!bone[j] || j === prev) continue; if (node[j] > 0) { if (!(from === node[j] && l.length < 3)) end = node[j]; continue; } if (!gone[j] && next < 0) next = j; } if (end && (next < 0 || l.length > 1)) { id = end; break; } if (next < 0) break; prev = i; i = next; gone[i] = 1; l.push(i); } return {l: l, a: from, b: id}; }
    nodes.forEach(function (c, id) { if (!c) return; c.l.forEach(function (j) { for (var k = 0; k < 8; k++) { var z = j + R[k]; if (bone[z] && !node[z] && !gone[z]) paths.push(follow(id, z)); } }); if (c.l.length === 1 && !count(c.l[0])) paths.push({l: [c.l[0]], a: 0, b: 0, dot: true}); }); pts.forEach(function (i) { if (bone[i] && !gone[i] && !node[i]) { var p = follow(0, i); p.loop = p.l.length > 6; paths.push(p); } });
    // 자리와 반지름의 목록으로. 양 끝은 마디의 자리에 닿게 한다.
    paths = paths.map(function (p) { var l = p.l.map(function (i) { return [i % w, (i / w) | 0, Math.max(0.5, far[i] / 3 - 0.3)]; }); function at(id) { var c = nodes[id]; return [c.x, c.y, Math.max(0.5, l.length ? Math.min(c.r - 0.3, l[l.length >> 1][2] * 1.25) : c.r - 0.3)]; } if (p.a) l.unshift(at(p.a)); if (p.b) l.push(at(p.b)); return {l: l, a: p.a, b: p.b, loop: p.loop, dot: p.dot, long: len(l)}; }); function len(l) { var s = 0, i; for (i = 1; i < l.length; i++) s += Math.hypot(l[i][0] - l[i - 1][0], l[i][1] - l[i - 1][1]); return s; }
    function link() { nodes.forEach(function (c) { if (c) c.ways = []; }); paths.forEach(function (p) { if (p.a) nodes[p.a].ways.push([p, 0]); if (p.b) nodes[p.b].ways.push([p, 1]); }); } link();
    // 굵은 선에 돋는 잔가지
    for (k = 0; k < 2; k++) { paths = paths.filter(function (p) { var A = p.a ? nodes[p.a].ways.length : 0, B = p.b ? nodes[p.b].ways.length : 0, r; if (p.loop || p.dot || p.a === p.b) return p.loop || p.dot || p.long > 6; if (!((A < 2 && B > 2) || (B < 2 && A > 2))) return true; r = nodes[B > 2 ? p.b : p.a].r; return p.long > r * 1.5 + 2.5; }); link(); }
    // 갈림길에서는 가장 곧게 이어지는 둘을 한 선으로
    function way(p, end) { var l = p.l, n = l.length, i = end ? n - 1 : 0, s = end ? -1 : 1, want = Math.max(7, l[n >> 1][2] * 3), d = 0, j = i; while (j + s >= 0 && j + s < n && d < want) { d += Math.hypot(l[j + s][0] - l[j][0], l[j + s][1] - l[j][1]); j += s; } var x = l[i][0] - l[j][0], y = l[i][1] - l[j][1], q = Math.hypot(x, y) || 1; return [x / q, y / q]; }
    var joins = new Map(); function keyOf(p, e) { return p.no * 2 + e; } paths.forEach(function (p, i) { p.no = i; }); nodes.forEach(function (c) { if (!c || c.ways.length < 2) return; var l = [], i, j; for (i = 0; i < c.ways.length; i++) for (j = i + 1; j < c.ways.length; j++) { if (c.ways[i][0] === c.ways[j][0]) continue; var a = way(c.ways[i][0], c.ways[i][1]), b = way(c.ways[j][0], c.ways[j][1]), dot = -(a[0] * b[0] + a[1] * b[1]), ra = mid(c.ways[i][0]), rb = mid(c.ways[j][0]); l.push([dot - Math.abs(Math.log(ra / rb)) * 0.18, i, j, dot]); } l.sort(function (a, b) { return b[0] - a[0]; }); var used = {}; l.forEach(function (t) { if (used[t[1]] || used[t[2]] || t[3] < (c.ways.length === 2 ? 0.2 : 0.6)) return; used[t[1]] = used[t[2]] = 1; var a = c.ways[t[1]], b = c.ways[t[2]]; joins.set(keyOf(a[0], a[1]), b); joins.set(keyOf(b[0], b[1]), a); }); }); function mid(p) { return p.l[p.l.length >> 1][2]; }
    var out = [], used = {}; paths.forEach(function (p) {
      if (used[p.no]) return; if (p.loop || p.dot) { used[p.no] = 1; out.push({l: p.l, loop: p.loop, dot: p.dot}); return; } var at = p, e = 0, guard = 0, t, chain, loop = false; while ((t = joins.get(keyOf(at, e))) && guard++ < 5000) { at = t[0]; e = 1 - t[1]; if (at === p) { loop = true; break; } } if (loop) { at = p; e = 0; } chain = []; var first = at; guard = 0;
      for (;;) { used[at.no] = 1; var l = e ? at.l.slice().reverse() : at.l; chain = chain.concat(chain.length ? l.slice(1) : l); t = joins.get(keyOf(at, 1 - e)); if (!t || t[0] === first || used[t[0].no] || guard++ > 5000) { loop = loop && !!t && t[0] === first; break; } at = t[0]; e = t[1]; } out.push({l: chain, loop: loop});
    });
    // 계단 모양을 펴고 점을 줄인다
    var lines = []; out.forEach(function (c) {
      var l = c.l, n = l.length, s = [0], i, j, r = 0, p; if (c.dot || n < 2) { p = l[0]; if (p[2] >= 1) lines.push(pack([p, [p[0] + 0.02, p[1], p[2]]])); return; } for (i = 1; i < n; i++) s.push(s[i - 1] + Math.hypot(l[i][0] - l[i - 1][0], l[i][1] - l[i - 1][1])); for (i = 0; i < n; i++) r += l[i][2] / n; if (!c.loop && s[n - 1] < Math.max(o.least * 0.5, r)) return;
      function soft(l, win, wide) { var X = [], i, a = 0, b = 0; for (i = 0; i < n; i++) { var q = c.loop ? win : Math.min(win, s[i], s[n - 1] - s[i]), S = [0, 0, 0], k = 0, W = c.loop ? win : Math.max(q, Math.min(wide, 4)), R = 0, K = 0; while (s[i] - s[a] > Math.max(win, wide)) a++; for (j = a; j < n && s[j] - s[i] <= Math.max(win, wide); j++) { var g = Math.abs(s[j] - s[i]), f; if (g <= q + 0.01) { f = 1 - g / (q + 1); S[0] += l[j][0] * f; S[1] += l[j][1] * f; k += f; } if (g <= wide) { f = 1 - g / (wide + 1); R += l[j][2] * f; K += f; } } void b; void W; X.push([S[0] / k, S[1] / k, R / K]); } return X; }
      var w0 = Math.min(Math.max(3.5, r * 1.1), 9); l = soft(soft(l, w0, Math.max(5, r * 2)), w0 * 0.7, 4);
      // 뼈대는 선 끝에서 반지름만큼 짧다
      if (!c.loop) { [0, n - 1].forEach(function (e) { var k = e ? Math.max(0, n - 1 - 6) : Math.min(n - 1, 6), a = l[e], b = l[k], q = Math.hypot(a[0] - b[0], a[1] - b[1]), R = a[2], g; if (q < 1) return; for (g = 0; g < R * 1.2 + 1; g += 0.5) { var X = Math.round(a[0] + (a[0] - b[0]) / q * (g + 0.5)), Y = Math.round(a[1] + (a[1] - b[1]) / q * (g + 0.5)); if (X < 0 || Y < 0 || X >= w || Y >= h || ink[Y * w + X] < bar) break; } g = Math.max(0, g - R * 0.9); if (g > 0.4) { var z = [a[0] + (a[0] - b[0]) / q * g, a[1] + (a[1] - b[1]) / q * g, Math.max(0.5, a[2] * 0.85)]; if (e) l.push(z); else l.unshift(z); } }); }
      // 곧은 곳은 듬성듬성, 굽은 곳은 촘촘하게
      p = [l[0]]; var last = 0; for (i = 1; i < l.length - 1; i++) { var a = l[last], b = l[i + 1], ux = b[0] - a[0], uy = b[1] - a[1], q = Math.hypot(ux, uy), off = 0; if (q < 2.5) continue; for (j = last + 1; j <= i; j++) off = Math.max(off, Math.abs(ux * (l[j][1] - a[1]) - uy * (l[j][0] - a[0])) / q); if (off > 0.28 || q > 26 || Math.abs(l[i][2] - a[2]) > 0.35 + a[2] * 0.1) { p.push(l[i]); last = i; } } p.push(l[l.length - 1]); if (c.loop) p.push(l[0].slice()); lines.push(pack(p));
    });
    // 선마다 평균 색
    function pack(l) { var o = new Float32Array(l.length * 3), c = [0, 0, 0, 0], i; l.forEach(function (p, k) { o[k * 3] = p[0] + 0.5; o[k * 3 + 1] = p[1] + 0.5; o[k * 3 + 2] = p[2]; i = (Math.min(h - 1, Math.max(0, Math.round(p[1]))) * w + Math.min(w - 1, Math.max(0, Math.round(p[0])))) * 4; var f = p[2] * (d[i + 3] ? 1 : 0); c[0] += d[i] * f; c[1] += d[i + 1] * f; c[2] += d[i + 2] * f; c[3] += d[i + 3] * f; }); return {p: o, c: color(c)}; }
    function color(c) { function v(i) { return Math.min(255, Math.round(c[i] * 255 / (c[3] || 1))); } return v(0) << 16 | v(1) << 8 | v(2); }
    var tint = 0, box = null; if (area) { var C = [0, 0, 0, 0]; box = {x0: w, y0: h, x1: 0, y1: 0}; for (i = 0; i < n; i++) if (area[i]) { x = i % w; y = (i / w) | 0; if (x < box.x0) box.x0 = x; if (x >= box.x1) box.x1 = x + 1; if (y < box.y0) box.y0 = y; if (y >= box.y1) box.y1 = y + 1; if (far[i] > 6) { q = i * 4; C[0] += d[q]; C[1] += d[q + 1]; C[2] += d[q + 2]; C[3] += d[q + 3]; } } tint = color(C); } return {lines: lines, m: filled ? null : area, r: box, c: tint};
  }
  function edgeOf(a, i, w) { return !a[i - 1] || !a[i + 1] || !a[i - w] || !a[i + w] || !a[i - 2] || !a[i + 2] || !a[i - 2 * w] || !a[i + 2 * w]; }
  // 한 점 굵기가 될 때까지 바깥부터 벗긴다(Zhang-Suen)
  function thin(m, w, h) {
    var l = [], n = w * h, i, k, a, left = true, pass, gone; for (i = w + 1; i < n - w - 1; i++) if (m[i]) l.push(i); var R = [-w, -w + 1, 1, w + 1, w, w - 1, -1, -w - 1];
    while (left) { left = false; for (pass = 0; pass < 2; pass++) { gone = []; for (k = 0; k < l.length; k++) { i = l[k]; var x = i % w; if (!x || x === w - 1) continue; var b = 0, c = 0, p = 0, v; for (a = 0; a < 8; a++) { v = m[i + R[a]]; if (v) b++; if (!v && m[i + R[(a + 1) & 7]]) c++; p |= v << a; } if (b < 2 || b > 6 || c !== 1) continue; if (pass ? (p & 1 && p & 4 && p & 64) || (p & 1 && p & 16 && p & 64) : (p & 1 && p & 4 && p & 16) || (p & 4 && p & 16 && p & 64)) continue; gone.push(i); } if (gone.length) { left = true; for (k = 0; k < gone.length; k++) m[gone[k]] = 0; l = l.filter(function (i) { return m[i]; }); } } }
    // 계단에서 겹친 점 하나씩 더
    l.forEach(function (i) { var N = m[i - w], S = m[i + w], E = m[i + 1], W = m[i - 1]; if ((N && E && !m[i + w - 1] && !S && !W) || (E && S && !m[i - w - 1] && !N && !W) || (S && W && !m[i - w + 1] && !N && !E) || (W && N && !m[i + w + 1] && !S && !E)) m[i] = 0; });
  }
  function work(o) { return o.job === 'split' ? split(o) : o.job === 'trace' ? trace(o) : pour(o); }
  if (typeof window === 'undefined') { root.onmessage = function (e) { var n = e.data.n, a = work(e.data); root.postMessage(e.data.job ? {n: n, a: a} : {n: n, m: a.m, r: a.r}, a.m ? [a.m.buffer] : []); }; return; }
  var AB = window.AB = window.AB || {}, worker = null, waiting = {}, count = 0;
  AB.pourNow = pour; AB.splitNow = split; AB.traceNow = trace;
  AB.pour = function (o) {
    if (worker === null) { try { worker = new Worker(AB.pourUrl); worker.onmessage = function (e) { var f = waiting[e.data.n]; delete waiting[e.data.n]; if (f) f[0](e.data.a || e.data); }; worker.onerror = function () { var l = waiting; waiting = {}; worker = false; Object.keys(l).forEach(function (k) { l[k][0](work(l[k][1])); }); }; } catch (x) { worker = false; } }
    if (!worker) return Promise.resolve(work(o)); o.n = ++count; return new Promise(function (yes) { waiting[o.n] = [yes, o]; worker.postMessage(o); });
  };
})(typeof self !== 'undefined' ? self : this);
