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
  function work(o) { return o.job === 'split' ? split(o) : pour(o); }
  if (typeof window === 'undefined') { root.onmessage = function (e) { var n = e.data.n, a = work(e.data); root.postMessage(e.data.job ? {n: n, a: a} : {n: n, m: a.m, r: a.r}, a.m ? [a.m.buffer] : []); }; return; }
  var AB = window.AB = window.AB || {}, worker = null, waiting = {}, count = 0;
  AB.pourNow = pour; AB.splitNow = split;
  AB.pour = function (o) {
    if (worker === null) { try { worker = new Worker(AB.pourUrl); worker.onmessage = function (e) { var f = waiting[e.data.n]; delete waiting[e.data.n]; if (f) f[0](e.data.a || e.data); }; worker.onerror = function () { var l = waiting; waiting = {}; worker = false; Object.keys(l).forEach(function (k) { l[k][0](work(l[k][1])); }); }; } catch (x) { worker = false; } }
    if (!worker) return Promise.resolve(work(o)); o.n = ++count; return new Promise(function (yes) { waiting[o.n] = [yes, o]; worker.postMessage(o); });
  };
})(typeof self !== 'undefined' ? self : this);
