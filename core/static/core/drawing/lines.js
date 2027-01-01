/* ABCHICKEND DRAWING 웹판 - 그린 획을 기억한다. 붓이 지나간 길을 레이어마다 적어 두고, 적힌 대로 다시 그릴 수 있게 한다.
   길을 되짚으면 처음과 똑같은 점이 나온다. 적힌 것과 점이 어긋나는 일(문지르기, 효과 …)이 생긴 레이어는 적은 것을 버린다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, R = AB.R, M = AB.M, E = AB.Easel.prototype, N = 6;
  var MOST = AB.room.phone ? 160000 : AB.room.touch ? 300000 : 800000, CACHE = (AB.room.phone ? 24 : AB.room.touch ? 60 : 200) * 1048576;
  function scale(m) { return Math.sqrt(Math.abs(m[0] * m[3] - m[1] * m[2])) || 1e-6; }
  function slid(m) { return m[0] === 1 && !m[1] && !m[2] && m[3] === 1; }
  function even(m) { return slid(m) && m[4] === Math.round(m[4]) && m[5] === Math.round(m[5]); }
  function one(m) { return slid(m) && !m[4] && !m[5]; }

  // ---------------------------------------------------------------- 적는 모양
  // 획  {t: 'line', b: 붓, size, color, opacity, seed, unit, erase, lock, wrap: 이어지는 무늬의 종이 크기, after: 그 뒤에 옮긴 자리, ms: 놓인 자리들(대칭이면 여럿), p: 길, cut: 남은 구간, x: 깎인 것들}
  // 넓이 {t: 'area', w, h, r: 네모, bits: 눌러 담은 모양(없으면 전체), raw, color, opacity, erase, lock, ms, x}
  // 깎인 것 {q: 지우개의 획이나 넓이, m: 그 뒤에 옮긴 자리, within: 이 모양 안만 남기기}
  // 한 레이어 {l: 아래에서 위로, off: 그림이 적은 것과 조금 다르다(늘이거나 돌린 뒤), n: 길의 점 수}
  function book(l, off) { var n = 0; l.forEach(function (i) { n += weigh(i); }); return {l: l, off: !!off, n: n}; }
  function weigh(i) { return (i.p ? i.p.length / N : 8) + (i.x ? i.x.length : 0); }
  var brushes = new Map();
  function brush(b) { var c = AB.copyBrush(b), k = JSON.stringify(c), o = brushes.get(k); if (!o) { if (brushes.size > 600) brushes.clear(); brushes.set(k, o = c); } return o; }
  function change(i, o) { return Object.assign({}, i, o); }
  function carry(i, m) { return change(i, {ms: i.wrap ? i.ms : i.ms.map(function (q) { return M.mul(q, m); }), after: i.wrap ? M.mul(i.after || M.one(), m) : null, x: i.x && i.x.map(function (x) { return {q: x.q, m: M.mul(x.m, m), within: x.within}; })}); }
  // 옮기고 늘여도 무늬가 달라지지 않는 붓인지
  function clean(i) { var b = i.b; return !b || ([0, 2, 11].indexOf(b.tip) >= 0 && !b.grain && !b.scatter && !b.turn && !b.vary && !b.speck && !b.light); }

  // ---- 고른 곳이나 채운 곳의 모양: 값과 그 길이를 차례로 적는다
  function bytesOf(s) { var b = atob(s), n = b.length, o = new Uint8Array(n), i; for (i = 0; i < n; i++) o[i] = b.charCodeAt(i); return o; }
  function textOf(o) { var s = '', i; for (i = 0; i < o.length; i += 8192) s += String.fromCharCode.apply(null, o.slice(i, i + 8192)); return btoa(s); }
  function edges(m, w, h) { var x0 = w, x1 = -1, y0 = h, y1 = -1, x, y, i, a; for (y = 0; y < h; y++) { i = y * w; for (x = 0; x < w && !m[i + x]; x++); if (x === w) continue; a = w - 1; while (!m[i + a]) a--; if (x < x0) x0 = x; if (a > x1) x1 = a; if (y < y0) y0 = y; y1 = y; } return x1 < 0 ? null : {x0: x0, y0: y0, x1: x1 + 1, y1: y1 + 1}; }
  function press(m, w, r) { var o = [], v = -1, n = 0, x, y, i; function put() { if (v < 0) return; o.push(v); while (n > 127) { o.push(n & 127 | 128); n >>>= 7; } o.push(n); } for (y = r.y0; y < r.y1; y++) for (x = r.x0, i = y * w + x; x < r.x1; x++, i++) { if (m[i] === v) { n++; continue; } put(); v = m[i]; n = 1; } put(); return textOf(o); }
  function spread(q) { var m = new Uint8Array(q.w * q.h), b = bytesOf(q.bits), r = q.r, W = R.w(r), x = 0, y = r.y0, i = 0, v, n, s, k; while (i < b.length && y < r.y1) { v = b[i++]; n = 0; s = 0; do { k = b[i++]; n += (k & 127) * Math.pow(2, s); s += 7; } while (k & 128); while (n > 0 && y < r.y1) { k = Math.min(n, W - x); if (v) m.fill(v, y * q.w + r.x0 + x, y * q.w + r.x0 + x + k); n -= k; x += k; if (x === W) { x = 0; y++; } } } return m; }
  function area(m, w, h, raw, r) { r = r || (m && edges(m, w, h)); if (m && !r) r = {x0: 0, y0: 0, x1: 1, y1: 1}; return {t: 'area', w: w, h: h, r: r || null, bits: m ? press(m, w, r) : null, raw: !!raw, color: 0, opacity: 1, erase: false, lock: false, ms: [M.one()], x: null}; }
  var masks = new WeakMap(), others = new WeakMap(); function chosen(m, w, h) { var o = masks.get(m); if (!o) masks.set(m, o = area(m, w, h, true)); return o; }
  function unchosen(m, w, h) { var o = others.get(m), n, i; if (!o) { n = new Uint8Array(m.length); for (i = 0; i < n.length; i++) n[i] = 255 - m[i]; others.set(m, o = area(n, w, h, true)); } return o; }
  // 최근에 쓴 모양 몇 개만 펼쳐 둔다
  var opened = []; function openArea(q) { var i = opened.findIndex(function (o) { return o.q === q; }), o = i < 0 ? {q: q, m: spread(q)} : opened.splice(i, 1)[0]; opened.unshift(o); opened.length = Math.min(opened.length, 3); return o.m; }
  function mold(e, q) {
    var l = e.molds || (e.molds = []), i = l.findIndex(function (o) { return o.q === q; }), g = e.gear, o, t; if (i >= 0) { o = l.splice(i, 1)[0]; l.unshift(o); return o.pic; }
    while (l.length > 5) g.drop(l.pop().pic); o = {q: q, pic: g.picture(q.w, q.h, 'r8')}; t = o.pic; g.write(t, {x0: 0, y0: 0, x1: q.w, y1: q.h}, openArea(q)); if (!q.raw) { o.pic = g.picture(q.w, q.h, 'r8'); g.run('fill', o.pic, null, {t: t}); g.drop(t); } l.unshift(o); return o.pic;
  }

  // ---------------------------------------------------------------- 길을 점으로
  function play(i) {
    var b = i.b, w = new AB.Walker(b, i.size, i.seed, i.color), o = [], p = i.p, n, l, q; w.kept = {push: function () {}};
    for (n = 0; n < p.length; n += N) { l = w.push({x: p[n], y: p[n + 1], force: p[n + 2], lean: p[n + 3], roll: p[n + 4], w: p[n + 5]}); for (q = 0; q < l.length; q++) o.push(l[q]); } if (!w.count && p.length) o.push(w.dot()); i.cut && (o = o.filter(function (d) { return d.t >= i.cut[0] && d.t <= i.cut[1]; })); return {l: o, seed: w.seed};
  }
  // 넉넉하게 잡은 둘레. 다시 그릴 자리에 닿지도 않는 획은 점으로 만들 일도 없다.
  var hulls = new WeakMap(); function hull(i) {
    var o = hulls.get(i), b = null, k, w = 0; if (o) return o; if (i.wrap || (i.t === 'area' && !i.bits)) o = 'all'; else {
      if (i.t === 'area') b = i.r; else { for (k = 0; k < i.p.length; k += N) { var x = i.p[k], y = i.p[k + 1]; if (!b) b = {x0: x, y0: y, x1: x, y1: y}; else { if (x < b.x0) b.x0 = x; if (x > b.x1) b.x1 = x; if (y < b.y0) b.y0 = y; if (y > b.y1) b.y1 = y; } if (i.p[k + 5] > w) w = i.p[k + 5]; } w = i.size * Math.max(1, w) * (1.5 + 2 * i.b.scatter + i.b.vary + i.b.light) + 8; b = R.grow(b, w); }
      o = i.ms.reduce(function (r, m) { [[b.x0, b.y0], [b.x1, b.y0], [b.x1, b.y1], [b.x0, b.y1]].forEach(function (c) { var p = M.at(m, c[0], c[1]); r = R.join(r, {x0: p.x - 6, y0: p.y - 6, x1: p.x + 6, y1: p.y + 6}); }); return r; }, null); } hulls.set(i, o); return o;
  }
  var ready = new WeakMap(), used = 0;
  // 칩에 바로 보낼 수 있는 모양. 한 번 만들면 얼마 동안 들고 있는다.
  function form(i, e) {
    var q = ready.get(i), a, all, s; if (q && q.w === e.w && q.h === e.h) return q; q = {w: e.w, h: e.h, look: {erase: i.erase, lock: i.lock, opacity: i.opacity, color: i.color, inks: !!i.b && !i.erase && AB.manyInks(i.b)}, rects: null};
    if (i.t === 'line') {
      a = play(i); all = []; var put = function (l, m) { var z = scale(m), flat = slid(m), near = Math.abs(z - 1) < 1e-9; if (one(m)) { all = all.concat(l); return; } l.forEach(function (d) { var c = AB.moveDab(d, m); if (!near) c.size = Math.max(0.7, d.size * z); if (flat) { c.dx = (d.dx || 0) + d.x - c.x; c.dy = (d.dy || 0) + d.y - c.y; } all.push(c); }); }; i.ms.forEach(function (m) { put(a.l, m); }); if (i.wrap) { s = AB.wrapDabs(all, i.wrap[0], i.wrap[1]); all = []; put(s, i.after || M.one()); } s = AB.packDabs(all); q.box = all.length ? R.grow(s.box, 2) : null; a = {seed: a.seed}; all = null;
      if (q.box) { ['x0', 'y0'].forEach(function (k) { q.box[k] = Math.floor(q.box[k]); }); ['x1', 'y1'].forEach(function (k) { q.box[k] = Math.ceil(q.box[k]); }); q.rects = cells(s, q.box, e); } q.bytes = s.f.byteLength;
      q.lay = function (e, to, b) { e.strike(to, s, i.b, a.seed, i.unit * scale(i.ms[0]) * (i.after ? scale(i.after) : 1), i.b.tip === 12 ? AB.stampOf(e.gear, i.b.stamp) : null, b, q.look.inks && to === e.stroke); };
    } else {
      q.box = i.bits ? i.ms.reduce(function (r, m) { [[i.r.x0, i.r.y0], [i.r.x1, i.r.y0], [i.r.x1, i.r.y1], [i.r.x0, i.r.y1]].forEach(function (c) { var p = M.at(m, c[0], c[1]); r = R.join(r, {x0: Math.floor(p.x) - 4, y0: Math.floor(p.y) - 4, x1: Math.ceil(p.x) + 4, y1: Math.ceil(p.y) + 4}); }); return r; }, null) : {x0: 0, y0: 0, x1: e.w, y1: e.h}; q.bytes = 200;
      q.lay = function (e, to, b) { var g = e.gear; if (!i.bits) { g.wipe(to, b, [1, 1, 1, 1]); return; } var t = mold(e, i); i.ms.forEach(function (m) { if (one(m) && i.w === e.w && i.h === e.h) g.run('copy', to, b, {t: t}); else g.paste(t, to, m, 0, b); }); };
    }
    if (i.x) q.bites = i.x.map(function (x) { var c = one(x.m) ? x.q : carry(x.q, x.m); return {q: form(c, e), within: x.within}; }); used += q.bytes; if (used > CACHE) { ready = new WeakMap(); used = q.bytes; } ready.set(i, q); return q;
  }
  // 획이 지나간 칸(64점)만. 길고 비스듬한 획의 네모는 거의 비어 있다.
  function cells(s, b, e) {
    var S = 64, x0 = Math.max(0, Math.floor(b.x0 / S)), y0 = Math.max(0, Math.floor(b.y0 / S)), x1 = Math.min(Math.ceil(e.w / S), Math.ceil(b.x1 / S)), y1 = Math.min(Math.ceil(e.h / S), Math.ceil(b.y1 / S)), w = x1 - x0, h = y1 - y0, f = s.f, n, x, y, a, o = [], c; if (w < 1 || h < 1 || w * h < 24) return null; c = new Uint8Array(w * h);
    for (n = 0; n < s.n; n++) { var d = n * 10, r = f[d + 2] * 0.72 + 3, xa = Math.max(0, Math.floor((f[d] - r) / S) - x0), xb = Math.min(w - 1, Math.floor((f[d] + r) / S) - x0), ya = Math.max(0, Math.floor((f[d + 1] - r) / S) - y0), yb = Math.min(h - 1, Math.floor((f[d + 1] + r) / S) - y0); for (y = ya; y <= yb; y++) for (x = xa; x <= xb; x++) c[y * w + x] = 1; }
    for (y = 0, n = 0; y < h; y++) for (x = 0; x < w; x++) { if (!c[y * w + x]) continue; a = x; while (x < w && c[y * w + x]) x++; n += x - a; o.push({x0: (x0 + a) * S, y0: (y0 + y) * S, x1: (x0 + x) * S, y1: (y0 + y + 1) * S}); } return n > w * h * 0.6 || o.length > 400 ? null : o;
  }

  // ---------------------------------------------------------------- 길의 모습: 세 점마다 한 자리씩 {자리, 구간, 반지름}
  var tracks = new WeakMap();
  function track(i, c) {
    var all = tracks.get(i), o; if (!all) tracks.set(i, all = []); if (all[c]) return all[c]; var m = i.after ? M.mul(i.ms[c], i.after) : i.ms[c], z = scale(m), p = i.p, n = p.length / N, X = [], Y = [], T = [], W = [], b = i.b, j, k, lo = i.cut ? i.cut[0] : 0, hi = i.cut ? i.cut[1] : n, box = null, r;
    function put(x, y, t, f, w) { if (t < lo - 1e-6 || t > hi + 1e-6) return; var q = M.at(m, x, y); X.push(q.x); Y.push(q.y); T.push(t); r = Math.max(0.35, i.size * (1 - b.sizeBy + b.sizeBy * (0.08 + 0.92 * Math.min(1, Math.max(0, f)))) * w * z / 2); W.push(r); box = R.join(box, {x0: q.x - r, y0: q.y - r, x1: q.x + r, y1: q.y + r}); }
    for (j = 0; j < n; j++) {
      var B = j * N; put(p[B], p[B + 1], j, p[B + 2], p[B + 5]); if (j + 1 >= n) break; var A = Math.max(0, j - 1) * N, C = (j + 1) * N, D = Math.min(n - 1, j + 2) * N, long = Math.hypot(p[C] - p[B], p[C + 1] - p[B + 1]) * z, s = Math.ceil(long / 3); if (long < 0.01) { continue; }
      var us = []; for (k = 1; k < s; k++) us.push(k / s); if (i.cut) i.cut.forEach(function (t) { if (t > j && t < j + 1) us.push(t - j); }); if (i.cut) us.sort(function (a, b) { return a - b; });
      us.forEach(function (u) { put(bend(u, p[A], p[B], p[C], p[D]), bend(u, p[A + 1], p[B + 1], p[C + 1], p[D + 1]), j + u, p[B + 2] + (p[C + 2] - p[B + 2]) * u, p[B + 5] + (p[C + 5] - p[B + 5]) * u); });
    }
    o = {x: Float32Array.from(X), y: Float32Array.from(Y), t: Float32Array.from(T), r: Float32Array.from(W), n: X.length, box: box}; all[c] = o; return o;
  }
  function bend(u, a, b, c, d) { return 0.5 * (2 * b + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u * u + (3 * b - a - 3 * c + d) * u * u * u); }

  // ---- 지우개가 덮은 곳인지. 연하게 문지른 지우개는 가린 것으로 치지 않는다.
  var covers = new WeakMap();
  function weak(q) { return q.opacity < 0.8 || (q.t === 'line' && (q.b.build || q.b.flow < 0.6 || q.b.tip === 5)); }
  function cover(q) {
    var o = covers.get(q); if (o) return o; if (q.t === 'area') { var inv = q.ms.map(M.inv); o = {box: q.bits ? null : 'all', test: function (x, y) { if (!q.bits) return true; var m = openArea(q); return inv.some(function (v) { var p = M.at(v, x, y), a = Math.floor(p.x), b = Math.floor(p.y); return a >= 0 && b >= 0 && a < q.w && b < q.h && m[b * q.w + a] >= 128; }); }}; }
    else {
      var S = 8, grid = new Map(), f = q.b.tip === 1 ? 0.4 : 0.5 + 0.5 * q.b.hardness, l = q.ms.map(function (_, c) { return track(q, c); }), box = null; l.forEach(function (t) { var i; for (i = 0; i < t.n; i++) S = Math.max(S, t.r[i] * f); box = R.join(box, t.box); });
      l.forEach(function (t) { var i, k; for (i = 0; i < t.n; i++) { k = Math.floor(t.x[i] / S) * 65536 + Math.floor(t.y[i] / S); if (!grid.has(k)) grid.set(k, []); grid.get(k).push(t.x[i], t.y[i], t.r[i] * f); } });
      o = {box: box, test: function (x, y) { var a = Math.floor(x / S), b = Math.floor(y / S), i, j, n, g; for (i = -1; i < 2; i++) for (j = -1; j < 2; j++) { g = grid.get((a + i) * 65536 + b + j); if (g) for (n = 0; n < g.length; n += 3) { var dx = g[n] - x, dy = g[n + 1] - y; if (dx * dx + dy * dy < g[n + 2] * g[n + 2]) return true; } } return false; }};
    }
    // 고른 곳 안에서만 문지른 지우개
    if (q.x) { var bare = o.test, l2 = q.x.map(function (x) { return {c: cover(one(x.m) ? x.q : moved(x)), within: x.within}; }); o.test = function (x, y) { return bare(x, y) && l2.every(function (n) { return n.c.test(x, y) === !!n.within; }); }; }
    covers.set(q, o); return o;
  }
  function meets(a, b) { return a && b && (a === 'all' || b === 'all' || !R.empty(R.meet(a, b))); }

  // ---------------------------------------------------------------- 한 레이어에 보이는 선들
  // 하나는 {i: 몇째, c: 몇째 자리, it, t: 길의 모습, runs: [[처음, 끝] …] 보이는 구간}
  var scenes = new WeakMap();
  function scene(o) {
    var s = scenes.get(o); if (s) return s; s = {all: [], rubs: []}; o.l.forEach(function (it, i) { if (it.erase && !it.lock && !weak(it)) s.rubs.push([i, it]); }); o.l.forEach(function (it, i) { if (it.t !== 'line' || it.erase || it.lock) return; it.ms.forEach(function (_, c) { var t = track(it, c); if (t.n) s.all.push({i: i, c: c, it: it, t: t, runs: null}); }); }); scenes.set(o, s); return s;
  }
  // 같은 획에 같은 지우개면 전에 본 것을 쓴다
  var seen = new WeakMap();
  function runs(s, a) {
    if (a.runs) return a.runs; var later = s.rubs.filter(function (r) { return r[0] > a.i && meets(cover(r[1]).box || 'all', a.t.box); }).map(function (r) { return r[1]; }), old = seen.get(a.t); if (old && old.l.length === later.length && old.l.every(function (q, i) { return q === later[i]; })) return (a.runs = old.runs); a.runs = look(a, later); seen.set(a.t, {l: later, runs: a.runs}); return a.runs;
  }
  function look(a, later) {
    var t = a.t, n = t.n, off = new Uint8Array(n), i, o = [], from = -1; function hide(c, inside) { if (c.box && !meets(c.box, t.box)) { if (inside) off.fill(1); return; } for (var i = 0; i < n; i++) if (!off[i] && c.test(t.x[i], t.y[i]) !== !!inside) off[i] = 1; }
    later.forEach(function (q) { hide(cover(q)); }); (a.it.x || []).forEach(function (x) { if (!x.within && weak(x.q)) return; hide(cover(one(x.m) ? x.q : moved(x)), x.within); });
    for (i = 0; i <= n; i++) { if (i < n && !off[i]) { if (from < 0) from = i; } else if (from >= 0) { var b = i - 1, long = 0, k; for (k = from + 1; k <= b; k++) long += Math.hypot(t.x[k] - t.x[k - 1], t.y[k] - t.y[k - 1]); if (long >= 3 || b - from === n - 1) o.push([from, b]); from = -1; } } return o;
  }
  var laid = new WeakMap(); function moved(x) { var q = laid.get(x); if (!q) laid.set(x, q = carry(x.q, x.m)); return q; }

  // ---------------------------------------------------------------- 저장: 레이어의 조각들 사이에 (-1, -1)이라는 이름으로 함께 넣는다
  var names = new WeakMap(), count = 0, words = new WeakMap(); function nameOf(o) { var n = names.get(o); if (!n) names.set(o, n = ++count); return n; }
  function round(v, k) { return Math.round(v * k) / k; }
  function write(i, sub) { // sub: 이 획이 기대는 붓과 지우개를 모은다
    var s = words.get(i), p, n, l, a, k, last; if (i.b) sub.b.set(nameOf(i.b), i.b); (i.x || []).forEach(function (x) { var d = nameOf(x.q); if (!sub.q.has(d)) sub.q.set(d, write(x.q, sub)); }); if (s) return s;
    var ms = i.ms.every(one) && i.ms.length === 1 ? 0 : i.ms.map(function (m) { return m.map(function (v, k) { return round(v, k < 4 ? 1e6 : 1e4); }); }), x = i.x ? i.x.map(function (x) { return [nameOf(x.q), one(x.m) ? 0 : x.m.map(function (v, k) { return round(v, k < 4 ? 1e6 : 1e4); }), x.within ? 1 : 0]; }) : 0, flags = (i.erase ? 1 : 0) | (i.lock ? 2 : 0) | (i.raw ? 8 : 0);
    if (i.t === 'area') a = [1, i.w, i.h, i.r ? [i.r.x0, i.r.y0, i.r.x1, i.r.y1] : 0, i.bits || 0, i.color, round(i.opacity, 1000), flags, ms, x];
    else { p = i.p; n = p.length / N; l = []; [64, 64, 1024, 256, 256, 1024].forEach(function (z, c) { var o = [], same = true, v, first; last = 0; for (k = 0; k < n; k++) { v = Math.round(p[k * N + c] * z); if (k && v !== first) same = false; else if (!k) first = v; o.push(v - last); last = v; } l.push(same ? first : o); }); a = [0, nameOf(i.b), i.size, i.color, i.opacity, i.seed, i.unit, flags, ms, i.cut || 0, x, n].concat(l); if (i.wrap) a.push(i.wrap, i.after || 0); }
    s = JSON.stringify(a); words.set(i, s); return s;
  }
  AB.packLines = function (o) { if (!o || !o.l.length) return Promise.resolve(null); var sub = {b: new Map(), q: new Map()}, l = o.l.map(function (i) { return write(i, sub); }); return AB.pack(new TextEncoder().encode('{"v":1,"off":' + !!o.off + ',"b":' + JSON.stringify(Array.from(sub.b.entries())) + ',"q":[' + Array.from(sub.q.entries()).map(function (e) { return '[' + e[0] + ',' + e[1] + ']'; }).join() + '],"l":[' + l.join() + ']}')); };
  function num(v, a, b) { if (typeof v !== 'number' || !isFinite(v)) throw new Error('lines'); return Math.min(b, Math.max(a, v)); }
  function matrix(m) { if (!m) return M.one(); if (!Array.isArray(m) || m.length !== 6) throw new Error('lines'); return m.map(function (v) { return num(v, -1e6, 1e6); }); }
  function safeBrush(b) { var o = AB.copyBrush(b || {}), d = AB.copyBrush({}); Object.keys(d).forEach(function (k) { if (k === 'id' || k === 'ko' || k === 'group') { o[k] = String(o[k] || '').slice(0, 60); return; } if (k === 'stamp') { o.stamp = typeof o.stamp === 'string' && /^data:image\/(png|webp|jpeg);base64,[A-Za-z0-9+\/=]{1,400000}$/.test(o.stamp) ? o.stamp : null; return; } if (typeof d[k] === 'boolean') o[k] = !!o[k]; else o[k] = num(o[k], k === 'angle' ? -720 : 0, k === 'grainScale' || k === 'size' || k === 'angle' ? 2000 : 30); }); o.spacing = Math.max(0.01, o.spacing); o.tip = Math.round(o.tip) % 13; return brush(o); }
  function read(a, B, Q, w, h) {
    var f, x, ms; function marks(l) { return Array.isArray(l) && l.length ? l.slice(0, 2000).map(function (x) { var q = Q.get(x[0]); if (!q) throw new Error('lines'); return {q: q, m: matrix(x[1]), within: !!x[2]}; }) : null; } function places(m) { return m ? m.slice(0, 64).map(matrix) : [M.one()]; }
    if (a[0] === 1) { var r = a[3] ? {x0: num(a[3][0], 0, 8191) | 0, y0: num(a[3][1], 0, 8191) | 0, x1: num(a[3][2], 1, 8192) | 0, y1: num(a[3][3], 1, 8192) | 0} : null; f = num(a[7], 0, 15); w = num(a[1], 1, 8192) | 0; h = num(a[2], 1, 8192) | 0; if (r && (r.x1 > w || r.y1 > h || R.empty(r))) throw new Error('lines'); return {t: 'area', w: w, h: h, r: r, bits: r && typeof a[4] === 'string' && /^[A-Za-z0-9+\/=]*$/.test(a[4]) ? a[4] : null, raw: !!(f & 8), color: num(a[5], 0, 0xFFFFFF) | 0, opacity: num(a[6], 0, 1), erase: !!(f & 1), lock: !!(f & 2), ms: places(a[8]), x: marks(a[9])}; }
    var b = B.get(a[1]), n = num(a[11], 1, 400000) | 0, p = new Float32Array(n * N); if (!b) throw new Error('lines'); f = num(a[7], 0, 15); [64, 64, 1024, 256, 256, 1024].forEach(function (z, c) { var l = a[12 + c], v = 0, k; if (Array.isArray(l) && l.length !== n) throw new Error('lines'); for (k = 0; k < n; k++) { v = Array.isArray(l) ? v + l[k] : l; p[k * N + c] = num(v, -4e7, 4e7) / z; } }); x = marks(a[10]); ms = places(a[8]);
    return {t: 'line', b: b, size: num(a[2], 0.01, 20000), color: num(a[3], 0, 0xFFFFFF) | 0, opacity: num(a[4], 0, 1), seed: num(a[5], 0, 4294967295), unit: num(a[6], 0.001, 100), erase: !!(f & 1), lock: !!(f & 2), wrap: a[18] ? [num(a[18][0], 16, 8192), num(a[18][1], 16, 8192)] : null, after: a[18] && a[19] ? matrix(a[19]) : null, ms: ms, cut: a[9] ? [num(a[9][0], 0, n), num(a[9][1], 0, n)] : null, x: x, p: p};
  }
  // 읽을 수 없는 것이면 적은 것이 없는 레이어로 본다
  AB.unpackLines = function (d) { var h = new Uint8Array(d, 0, Math.min(4, d.byteLength)), bare = h[0] === 123 && h[1] === 34 && h[2] === 118 && h[3] === 34; return (bare ? Promise.resolve(new TextDecoder().decode(d)) : new Response(new Blob([d]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).text()).then(function (t) { var j = JSON.parse(t), B = new Map(), Q = new Map(), l; if (j.v !== 1) return null; (j.b || []).forEach(function (b) { B.set(b[0], safeBrush(b[1])); }); (j.q || []).forEach(function (q) { Q.set(q[0], read(q[1], B, Q)); }); l = j.l.map(function (a) { return read(a, B, Q); }); l = book(l, j.off); return l.n > MOST * 2 ? null : l; }).catch(function () { return null; }); };

  // ---------------------------------------------------------------- 지우개에서 떼어 내기
  // 획보다 나중에 지나간 지우개를 획에 새겨 둔다. 그러면 획을 어디로 옮겨도 지운 자리가 따라온다.
  function loose(it, later, e) { var b = form(it, e).box, x = (it.x || []).slice(), n = x.length, soft = false; later.forEach(function (q) { if (!q.erase || q.lock || !meets(b, form(q, e).box)) return; if (weak(q)) soft = true; x.push({q: q, m: M.one(), within: false}); }); return {it: x.length > n ? change(it, {x: x}) : it, soft: soft, cut: x.length > n}; }
  // 고른 곳 안에 있는지: 2 모두, 1 조금, 0 없음
  function inside(it, m, w, h) { var all = true, any = false; if (it.t !== 'line') return 1; function look(x, y) { x = Math.floor(x); y = Math.floor(y); var v = x < 0 || y < 0 || x >= w || y >= h ? 0 : m[y * w + x]; if (v) any = true; if (v < 250) all = false; } it.ms.forEach(function (_, c) { var t = track(it, c), i, r; for (i = 0; i < t.n; i++) { r = t.r[i] + 1; look(t.x[i], t.y[i]); look(t.x[i] - r, t.y[i]); look(t.x[i] + r, t.y[i]); look(t.x[i], t.y[i] - r); look(t.x[i], t.y[i] + r); } }); return all ? 2 : any ? 1 : 0; }
  function eraseAll(e, q) { var o = area(null, e.w, e.h); o.erase = true; o.x = [{q: q, m: M.one(), within: true}]; return o; }

  AB.lines = {loose: loose, hull: hull, N: N, scale: scale, slid: slid, even: even, one: one, book: book, brush: brush, change: change, carry: carry, clean: clean, area: area, chosen: chosen, unchosen: unchosen, form: form, track: track, scene: scene, runs: runs, cover: cover, weak: weak, meets: meets, bend: bend, play: play, weigh: weigh};

  // ---------------------------------------------------------------- 책상에 붙는 일들
  Object.assign(E, {
    // 빈 레이어는 여기서부터 적는다
    startLines: function (id) { this.paths.set(id, book([])); this.trustLines(id); },
    trustLines: function (id) { var e = this.engine; if (id) { e.trust.set(id, e.age.get(id) || 0); return; } this.paths.forEach(function (_, i) { e.trust.set(i, e.age.get(i) || 0); }); },
    // 적은 것과 점이 어긋난 레이어의 것을 버린다. patches에 바꾸기 전의 점이 있으면 아직은 맞는 것이다.
    siftLines: function (patches) { var self = this, e = this.engine; if (!this.paths.size) return; this.paths.forEach(function (_, id) { var t = e.trust.get(id), p; if (t === (e.age.get(id) || 0) && self.index(id) >= 0) return; if (patches && t !== undefined && (p = patches.find(function (q) { return q.id === id; })) && p.age === t) return; self.paths.delete(id); }); },
    // 이 레이어에 적힌 것. 어긋났으면 null
    linesOf: function (id) { var o = this.paths.get(id), e = this.engine; return o && e.trust.get(id) === (e.age.get(id) || 0) ? o : null; },
    noteLine: function (id, it) { var o = this.paths.get(id); if (!o) return; if (it.erase && it.lock) { this.trustLines(id); return; } if (o.n + weigh(it) > MOST) { this.paths.delete(id); return; } this.paths.set(id, {l: o.l.concat([it]), off: o.off, n: o.n + weigh(it)}); this.trustLines(id); },
    setLines: function (id, l, off) { this.paths.set(id, book(l, off)); this.trustLines(id); },
    // 방금 그은 획
    recall: function (l) { var w = this.walkers[0], e = this.engine; if (this.onVeil || this.tool === 'smudge' || !this.paths.has(l.sheet) || !w || !w.kept.length) return null; return {t: 'line', b: brush(this.tipNow), size: w.size, color: l.color, opacity: l.opacity, seed: w.born, unit: this.unit, erase: !!l.erase, lock: !!l.lock, wrap: this.art.guide.tile ? [e.w, e.h] : null, after: null, ms: this.copies.slice(), p: Float32Array.from(w.kept), cut: null, x: this.withinMask()}; },
    withinMask: function () { var e = this.engine; return e.maskBytes ? [{q: chosen(e.maskBytes, e.w, e.h), m: M.one(), within: true}] : null; },
    // 한 번에 칠한 넓이
    recallArea: function (m, r, l) { var e = this.engine, o; if (this.onVeil || !this.paths.has(l.sheet)) return null; o = area(m, e.w, e.h, false, r && e.area(r)); o.color = l.color; o.opacity = l.opacity; o.erase = !!l.erase; o.lock = !!l.lock; o.x = this.withinMask(); return o; },
    formsOf: function (l, r) { var e = this.engine; if (r) l = l.filter(function (i) { return meets(hull(i), r); }); return l.map(function (i) { return form(i, e); }); },
    // 적힌 대로 레이어를 다시 그린다. 레이어의 나이는 그린 만큼 들고, 적은 것은 그대로 믿는다.
    redrawLines: function (id, r) { var e = this.engine, o = this.paths.get(id), x = e.sheets.get(id); if (!o || !x) return; r = e.replay(x, r || e.box(), this.formsOf(o.l, r)); if (r) e.mark(id, r); this.trustLines(id); },
    // 레이어가 통째로 옮겨졌다: 적은 것도 같이. 늘이거나 돌렸으면 흐려지지 않게 적힌 대로 새로 그린다.
    carryLines: function (ids, m) {
      var self = this, e = this.engine; ids.forEach(function (id) { var o = self.paths.get(id), t = e.trust.get(id), l, fine; if (!o || t === undefined) return; l = o.l.map(function (i) { return carry(i, m); }); if (!l.length) { self.startLines(id); return; } fine = l.length < 4000 && (slid(m) || o.l.every(clean));
        self.setLines(id, l, o.off || !even(m)); if (fine && (o.off || !even(m))) { self.paths.set(id, book(l, false)); self.redrawLines(id); } });
    },
    // 레이어를 베낀 것에도 적은 것을 옮긴다
    copyLines: function (from, to) { var o = this.linesOf(from); if (o) { this.paths.set(to, o); this.trustLines(to); } },
    // 고른 곳만 옮겼다: 안에 든 획은 따라가고, 걸친 획은 둘로 나뉜다. 옮긴 것은 맨 위에 얹힌다.
    shiftLines: function (id, m) {
      var o = this.paths.get(id), e = this.engine, k = e.maskBytes, rest = [], go = [], off, bad = !k; if (!o) return; var sel = k && chosen(k, e.w, e.h), way = [{q: sel, m: M.one()}]; off = o.off || !even(m);
      o.l.forEach(function (it, i) { if (bad) return; if (it.erase || !meets(form(it, e).box, sel.r)) { rest.push(it); return; } if (it.lock || it.wrap) { bad = true; return; } var s = inside(it, k, e.w, e.h), a; if (!s) { rest.push(it); return; } a = loose(it, o.l.slice(i + 1), e); if (a.soft) { bad = true; return; } if (a.cut) off = true; if (s === 2) { go.push(carry(a.it, m)); return; } rest.push(change(it, {x: (it.x || []).concat([{q: sel, m: M.one(), within: false}])})); go.push(carry(change(a.it, {x: (a.it.x || []).concat([{q: way[0].q, m: M.one(), within: true}])}), m)); });
      if (bad) this.paths.delete(id); else this.setLines(id, rest.concat(go), off);
    },
    // 고른 곳을 새 레이어로 나눴다
    partLines: function (o, from, to) { var e = this.engine, m = e.maskBytes, q; if (!o || !m) return; q = chosen(m, e.w, e.h); if (from) this.setLines(from, o.l.concat([eraseAll(e, q)]), o.off); this.setLines(to, o.l.filter(function (i) { return meets(form(i, e).box, q.r); }).concat([eraseAll(e, unchosen(m, e.w, e.h))]), o.off); },
    // 아래 레이어와 합칠 때 적은 것도 합칠 수 있으면 그 목록을, 아니면 null
    joinLines: function (a, b) {
      var x = this.linesOf(a.id), y = this.linesOf(b.id), e = this.engine, l = [], soft = false, cut = false; function plain(s) { return !s.veil && !s.words && !s.form; } if (!x || !y || !plain(a) || !plain(b) || b.opacity < 1 || b.blend || (b.clip && !a.clip) || y.l.some(function (i) { return i.lock; })) return null;
      y.l.forEach(function (it, i) { if (it.erase || soft) return; var q = loose(it, y.l.slice(i + 1), e); if (q.soft) soft = true; if (q.cut) cut = true; l.push(q.it); }); return soft ? null : {l: x.l.concat(l), off: x.off || y.off || cut};
    },
    // 도장 붓의 그림은 읽는 데 시간이 걸린다
    stampsReady: function (o) { var g = this.gear, seen = []; o.l.forEach(function (i) { if (i.b && i.b.stamp && seen.indexOf(i.b.stamp) < 0) seen.push(i.b.stamp); }); return Promise.all(seen.map(function (s) { return new Promise(function (yes) { var n = 0; (function look() { if (AB.stampOf(g, s) || n++ > 60) yes(); else setTimeout(look, 25); })(); }); })); }
  });
})();
