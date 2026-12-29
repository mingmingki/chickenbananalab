/* ABCHICKEND DRAWING 웹판 - 채우기와 요술봉. 화면이 멈추지 않게 따로 도는 일꾼(Worker) 안에서 계산한다. */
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
  if (typeof window === 'undefined') { root.onmessage = function (e) { var a = pour(e.data); root.postMessage({n: e.data.n, m: a.m, r: a.r}, [a.m.buffer]); }; return; }
  var AB = window.AB = window.AB || {}, worker = null, waiting = {}, count = 0;
  AB.pourNow = pour;
  AB.pour = function (o) {
    if (worker === null) { try { worker = new Worker(AB.pourUrl); worker.onmessage = function (e) { var f = waiting[e.data.n]; delete waiting[e.data.n]; if (f) f[0](e.data); }; worker.onerror = function () { var l = waiting; waiting = {}; worker = false; Object.keys(l).forEach(function (k) { l[k][0](pour(l[k][1])); }); }; } catch (x) { worker = false; } }
    if (!worker) return Promise.resolve(pour(o)); o.n = ++count; return new Promise(function (yes) { waiting[o.n] = [yes, o]; worker.postMessage(o); });
  };
})(typeof self !== 'undefined' ? self : this);
