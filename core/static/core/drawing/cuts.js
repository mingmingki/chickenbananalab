/* ABCHICKEND DRAWING 웹판 - 칸 나누기: 종이 위를 그어 만화 칸을 나누고, 칸 사이의 선을 끌어 옮긴다.
   칸은 숫자(모서리 자리)로 적어 두고 그때그때 다시 그린다. 그림은 칸 레이어 아래에 있다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, M = AB.M;
  AB.forms.cuts = {ko: '만화 칸', size: [2048, 2048], hidden: true};

  // ---------------------------------------------------------------- 볼록한 다각형 [[x, y], …]
  function clip(p, nx, ny, c) { var o = [], n = p.length; for (var i = 0; i < n; i++) { var a = p[i], b = p[(i + 1) % n], da = nx * a[0] + ny * a[1] - c, db = nx * b[0] + ny * b[1] - c; if (da <= 0) o.push(a); if ((da < 0 && db > 0) || (da > 0 && db < 0)) { var t = da / (da - db); o.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]); } } return tidy(o); }
  function tidy(p) { var o = p.filter(function (a, i) { var b = p[(i + 1) % p.length]; return Math.hypot(a[0] - b[0], a[1] - b[1]) > 0.02; }); return o.length > 2 ? o : []; }
  function area(p) { var s = 0; for (var i = 0; i < p.length; i++) { var a = p[i], b = p[(i + 1) % p.length]; s += a[0] * b[1] - b[0] * a[1]; } return Math.abs(s) / 2; }
  function middle(p) { var x = 0, y = 0; p.forEach(function (a) { x += a[0]; y += a[1]; }); return [x / p.length, y / p.length]; }
  function inside(p, x, y) { var pos = 0, neg = 0; for (var i = 0; i < p.length; i++) { var a = p[i], b = p[(i + 1) % p.length], d = (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]); if (d > 0) pos++; else if (d < 0) neg++; } return !(pos && neg); }
  function bounds(p) { var x = p.map(function (a) { return a[0]; }), y = p.map(function (a) { return a[1]; }); return {x0: Math.min.apply(null, x), y0: Math.min.apply(null, y), x1: Math.max.apply(null, x), y1: Math.max.apply(null, y)}; }
  // 변의 바깥쪽을 보는 방향과 거리: nx*x + ny*y <= c 가 안쪽
  function side(p, i) { var a = p[i], b = p[(i + 1) % p.length], l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, n = [(b[1] - a[1]) / l, -(b[0] - a[0]) / l], m = middle(p); if (n[0] * (m[0] - a[0]) + n[1] * (m[1] - a[1]) > 0) n = [-n[0], -n[1]]; return [n[0], n[1], n[0] * a[0] + n[1] * a[1]]; }
  function onRim(a, b, W, H) { var e = 0.6; return (a[0] < e && b[0] < e) || (a[1] < e && b[1] < e) || (a[0] > W - e && b[0] > W - e) || (a[1] > H - e && b[1] > H - e); }
  function hull(l) { l = l.slice().sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; }); function half(l) { var o = []; l.forEach(function (p) { while (o.length > 1) { var a = o[o.length - 2], b = o[o.length - 1], k = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]); if (k <= 0.03 * Math.hypot(p[0] - a[0], p[1] - a[1])) o.pop(); else break; } o.push(p); }); o.pop(); return o; } return half(l).concat(half(l.slice().reverse())); }

  // ---------------------------------------------------------------- 칸의 설명 ↔ 점
  // cells: [{p: [x, y, …] (0~1), free: 손으로 따로 그린 칸}]
  AB.newCuts = function (art, unit) { var f = AB.newForm('box'); f.kind = 'cuts'; f.width = art.width / unit; f.height = art.height / unit; f.place = [1, 0, 0, 1, art.width / 2, art.height / 2]; f.gap = 34; f.gapY = 60; f.margin = 60; f.round = 0; f.edge = 9; f.cells = [{p: [0, 0, 1, 0, 1, 1, 0, 1]}]; var k = AB.keep.get('cuts', null); if (k) ['gap', 'gapY', 'margin', 'round', 'edge', 'fill', 'line'].forEach(function (n) { if (k[n] !== undefined) f[n] = k[n]; }); return AB.tidyCuts(f); };
  AB.tidyCuts = function (f) {
    function num(v, a, b, d) { return typeof v === 'number' && isFinite(v) ? Math.min(b, Math.max(a, v)) : d; } f.gap = num(f.gap, 0, 900, 34); f.gapY = num(f.gapY, 0, 900, 60); f.margin = num(f.margin, 0, 700, 60); f.round = num(f.round, 0, 400, 0); f.edge = num(f.edge, 0.5, 120, 9); f.fill = f.fill === null ? null : num(f.fill, 0, 0xFFFFFF, 0xFFFFFF) | 0; f.line = f.line === null ? null : num(f.line, 0, 0xFFFFFF, 0x111827) | 0;
    f.cells = (Array.isArray(f.cells) ? f.cells : []).slice(0, 80).map(function (c) { var p = c && Array.isArray(c.p) ? c.p.slice(0, 40).map(function (v) { return num(v, 0, 1, 0); }) : []; if (p.length % 2) p.pop(); var o = {p: p}; if (c && c.free) o.free = true; return o; }).filter(function (c) { return c.p.length > 5; }); return f;
  };
  function spread(f, W, H) { return f.cells.map(function (c) { var o = []; for (var i = 0; i < c.p.length; i += 2) o.push([c.p[i] * W, c.p[i + 1] * H]); o.free = !!c.free; return o; }); }
  function fold(l, W, H) { return l.map(function (p) { var o = {p: []}; p.forEach(function (a) { o.p.push(+(a[0] / W).toFixed(6), +(a[1] / H).toFixed(6)); }); if (p.free) o.free = true; return o; }); }
  // 칸 사이와 바깥 여백만큼 안으로 들인 모양. 여백이 없으면 선이 종이 끝에 걸리지 않게 조금 밖으로 낸다.
  function shrink(p, f, W, H, u) { var o = p; for (var i = 0; i < p.length; i++) { var s = side(p, i), rim = onRim(p[i], p[(i + 1) % p.length], W, H), d = p.free ? 0 : rim ? (f.margin ? f.margin * u : -(f.edge * u * 2 + 2)) : (Math.abs(s[0]) * f.gap + Math.abs(s[1]) * f.gapY) * u / 2; if (d < 0) o = push(o, s, -d); else if (d > 0) o = clip(o, s[0], s[1], s[2] - d); if (!o.length) return []; } return o; }
  function push(p, s, d) { return p.map(function (a) { return Math.abs(s[0] * a[0] + s[1] * a[1] - s[2]) < 0.6 ? [a[0] + s[0] * d, a[1] + s[1] * d] : a; }); }
  function trace(g, p, r, move) { var n = p.length, m = move || function (a) { return a; }; if (r > 0.5) { var q = p.map(m), s = [(q[0][0] + q[n - 1][0]) / 2, (q[0][1] + q[n - 1][1]) / 2]; g.moveTo(s[0], s[1]); q.forEach(function (a, i) { var b = q[(i + 1) % n], z = q[(i + n - 1) % n], k = Math.min(r, Math.hypot(a[0] - b[0], a[1] - b[1]) / 2, Math.hypot(a[0] - z[0], a[1] - z[1]) / 2); g.arcTo(a[0], a[1], b[0], b[1], k); }); g.closePath(); return; } p.forEach(function (a, i) { var q = m(a); if (i) g.lineTo(q[0], q[1]); else g.moveTo(q[0], q[1]); }); g.closePath(); }
  function css(c) { return '#' + ('000000' + c.toString(16)).slice(-6); }

  // 칸 레이어의 그림: 바깥을 종이 색으로 덮고 칸 안을 비운다
  AB.drawCuts = function (f, w, h, u) {
    var X = Math.ceil(w / 2), Y = Math.ceil(h / 2), c = document.createElement('canvas'), g; c.width = X * 2; c.height = Y * 2; g = c.getContext('2d'); g.translate(X - w / 2, Y - h / 2); if (f.fill !== null) { g.fillStyle = css(f.fill); g.fillRect(-2, -2, w + 4, h + 4); } g.lineJoin = f.round ? 'round' : 'miter'; g.lineWidth = Math.max(0.5, f.edge * u);
    spread(f, w, h).forEach(function (p) { var q = shrink(p, f, w, h, u); if (!q.length) return; g.beginPath(); trace(g, q, f.round * u); if (p.free && f.fill !== null) { g.save(); g.strokeStyle = g.fillStyle = css(f.fill); g.lineWidth = Math.max(f.gap, f.edge) * u * 2; g.fill(); g.stroke(); g.restore(); } g.globalCompositeOperation = 'destination-out'; g.fill(); g.globalCompositeOperation = 'source-over'; if (f.line !== null) { g.strokeStyle = css(f.line); g.stroke(); } }); return c;
  };
  // 읽는 순서(위에서 아래로, 왼쪽에서 오른쪽으로)로 놓은 칸들의 네모. 종이의 점으로.
  AB.cutBoxes = function (art, f) {
    var u = Math.min(art.width, art.height) / 2048, W = f.width * u, H = f.height * u, l = spread(f, W, H).map(function (p) { return shrink(p, f, W, H, u); }).filter(function (p) { return p.length; }).map(function (p) { var b = bounds(p.map(function (a) { var q = M.at(f.place, a[0] - W / 2, a[1] - H / 2); return [q.x, q.y]; })); return {x0: Math.max(0, Math.round(b.x0)), y0: Math.max(0, Math.round(b.y0)), x1: Math.min(art.width, Math.round(b.x1)), y1: Math.min(art.height, Math.round(b.y1))}; }).filter(function (b) { return b.x1 - b.x0 > 7 && b.y1 - b.y0 > 7; }), o = [];
    while (l.length) { var first = l.reduce(function (a, b) { return b.y0 < a.y0 ? b : a; }), row = l.filter(function (b) { return Math.min(b.y1, first.y1) - Math.max(b.y0, first.y0) > 0.5 * Math.min(b.y1 - b.y0, first.y1 - first.y0); }).sort(function (a, b) { return a.x0 - b.x0; }); o = o.concat(row); l = l.filter(function (b) { return row.indexOf(b) < 0; }); } return o;
  };

  // ---------------------------------------------------------------- 나누기
  // 선 a + t·u 가 칸 안을 지나는 구간
  function chord(p, a, u) { var t0 = -1e9, t1 = 1e9; for (var i = 0; i < p.length; i++) { var s = side(p, i), k = s[0] * u[0] + s[1] * u[1], d = s[2] - s[0] * a[0] - s[1] * a[1]; if (Math.abs(k) < 1e-9) { if (d < 0) return null; } else if (k > 0) t1 = Math.min(t1, d / k); else t0 = Math.max(t0, d / k); } return t1 - t0 > 1 ? [t0, t1] : null; }
  function thin(p, W, H) { if (!p.length) return true; var b = bounds(p); return area(p) / Math.max(b.x1 - b.x0, b.y1 - b.y0, 1) < 0.035 * Math.min(W, H); }
  // 그은 선이 지나간 칸들을 둘로. 조금만 지나친 칸은 그대로 둔다.
  function slice(l, a, b, W, H) {
    var d = Math.hypot(b[0] - a[0], b[1] - a[1]); if (d < 1) return null; var u = [(b[0] - a[0]) / d, (b[1] - a[1]) / d], hits = [], best = null; l.forEach(function (p, i) { var c = chord(p, a, u); if (!c) return; var o = Math.min(c[1], d) - Math.max(c[0], 0); if (o <= 0) return; var x = {i: i, c: c, o: o, part: o / (c[1] - c[0])}; if (x.part > 0.45) hits.push(x); if (!best || o > best.o) best = x; });
    if (!hits.length && best && best.o > d * 0.5) hits = [best]; var o = [], lines = [], n = [-u[1], u[0]], c = n[0] * a[0] + n[1] * a[1]; l.forEach(function (p, i) { var x = hits.find(function (h) { return h.i === i; }); if (!x) { o.push(p); return; } var A = clip(p, n[0], n[1], c), B = clip(p, -n[0], -n[1], -c); if (thin(A, W, H) || thin(B, W, H)) { o.push(p); return; } A.free = B.free = p.free; if (p.free) { A = apart(A, n, c, W); B = apart(B, [-n[0], -n[1]], -c, W); A.free = B.free = true; } var first = [A, B].sort(function (p, q) { var a = middle(p), b = middle(q); return Math.abs(u[0]) > Math.abs(u[1]) ? a[1] - b[1] : a[0] - b[0]; }); o.push(first[0], first[1]); lines.push([[a[0] + u[0] * x.c[0], a[1] + u[1] * x.c[0]], [a[0] + u[0] * x.c[1], a[1] + u[1] * x.c[1]]]); }); return lines.length ? {cells: o, lines: lines} : null;
  }
  // 따로 그린 칸은 스스로 사이를 둔다
  function apart(p, n, c, W) { var q = clip(p, n[0], n[1], c - W * 0.009); return q.length ? q : p; }

  // ---------------------------------------------------------------- 선 옮기기
  function edges(l) { var o = []; l.forEach(function (p, c) { p.forEach(function (a, i) { o.push({c: c, i: i, a: a, b: p[(i + 1) % p.length]}); }); }); return o; }
  function nearest(l, x, y, r) { var best = null; edges(l).forEach(function (e) { var dx = e.b[0] - e.a[0], dy = e.b[1] - e.a[1], q = dx * dx + dy * dy, t = q ? Math.min(1, Math.max(0, ((x - e.a[0]) * dx + (y - e.a[1]) * dy) / q)) : 0, d = Math.hypot(e.a[0] + dx * t - x, e.a[1] + dy * t - y); if (d < r && (!best || d < best.d - 0.01)) { best = e; best.d = d; } }); return best; }
  // 한 줄로 이어진 변들은 같이 움직인다
  function line(l, e, W) {
    var d = Math.hypot(e.b[0] - e.a[0], e.b[1] - e.a[1]) || 1, u = [(e.b[0] - e.a[0]) / d, (e.b[1] - e.a[1]) / d], tol = Math.max(0.8, W * 0.0012), all = edges(l).filter(function (x) { return Math.abs(off(x.a)) < tol && Math.abs(off(x.b)) < tol; }).map(function (x) { var s = along(x.a), t = along(x.b); return {c: x.c, i: x.i, t0: Math.min(s, t), t1: Math.max(s, t)}; }), t0 = 0, t1 = d, more = true, o = [];
    function off(p) { return (p[0] - e.a[0]) * -u[1] + (p[1] - e.a[1]) * u[0]; } function along(p) { return (p[0] - e.a[0]) * u[0] + (p[1] - e.a[1]) * u[1]; }
    while (more) { more = false; all = all.filter(function (x) { if (x.t0 <= t1 + tol * 2 && x.t1 >= t0 - tol * 2) { o.push(x); t0 = Math.min(t0, x.t0); t1 = Math.max(t1, x.t1); more = true; return false; } return true; }); } return {list: o, u: u, from: [e.a[0] + u[0] * t0, e.a[1] + u[1] * t0], to: [e.a[0] + u[0] * t1, e.a[1] + u[1] * t1]};
  }
  function carry(l, g, a, b, W, H) {
    var d = Math.hypot(b[0] - a[0], b[1] - a[1]); if (d < 1) return null; var n = [-(b[1] - a[1]) / d, (b[0] - a[0]) / d], c = n[0] * a[0] + n[1] * a[1], o = l.slice(), done = {}, bad = false;
    g.list.forEach(function (x) { if (done[x.c] || bad) return; done[x.c] = true; var p = l[x.c], m = middle(p), old = [-g.u[1], g.u[0]], s = old[0] * (m[0] - g.from[0]) + old[1] * (m[1] - g.from[1]) > 0 ? -1 : 1, q = [[0, 0], [W, 0], [W, H], [0, H]]; p.forEach(function (_, i) { if (i === x.i || !q.length) return; var h = side(p, i); q = clip(q, h[0], h[1], h[2]); }); if (q.length) q = clip(q, s * n[0], s * n[1], s * c); if (thin(q, W, H)) { bad = true; return; } q.free = p.free; o[x.c] = q; }); return bad ? null : o;
  }
  // 두 칸을 하나로: 합친 모양이 반듯해야 한다
  function partner(l, i) { var best = null, a = l[i]; if (!a) return null; l.forEach(function (b, j) { if (j === i || !!b.free !== !!a.free) return; var h = hull(a.concat(b)), s = area(h), k = area(a) + area(b); if (Math.abs(s - k) > k * 0.012) return; if (!best || k > best.k) best = {j: j, k: k, p: h}; }); return best; }

  // ---------------------------------------------------------------- 미리 만든 모양. 종이를 선으로 나누거나(cuts) 칸을 놓는다(boxes).
  AB.cutStyles = [
    {ko: '한 칸', cuts: []}, {ko: '두 줄', cuts: [[0, .5, 1, .5]]}, {ko: '세 줄', cuts: [[0, .333, 1, .333], [0, .667, 1, .667]]}, {ko: '네 줄', cuts: [[0, .25, 1, .25], [0, .5, 1, .5], [0, .75, 1, .75]]},
    {ko: '네 칸', cuts: [[0, .5, 1, .5], [.5, 0, .5, 1]]}, {ko: '여섯 칸', cuts: [[0, .333, 1, .333], [0, .667, 1, .667], [.5, 0, .5, 1]]}, {ko: '위를 넓게', cuts: [[0, .55, 1, .55], [.5, .55, .5, 1]]}, {ko: '아래를 넓게', cuts: [[0, .45, 1, .45], [.5, 0, .5, .45]]},
    {ko: '가운데를 넓게', cuts: [[0, .3, 1, .3], [0, .7, 1, .7], [.55, 0, .55, .3], [.42, .7, .42, 1]]}, {ko: '왼쪽을 크게', cuts: [[.6, 0, .6, 1], [.6, .5, 1, .5]]}, {ko: '오른쪽을 크게', cuts: [[.4, 0, .4, 1], [0, .36, .4, .36], [0, .68, .4, .68]]}, {ko: '엇갈리게', cuts: [[0, .333, 1, .333], [0, .667, 1, .667], [.62, 0, .62, .333], [.38, .333, .38, .667], [.62, .667, .62, 1]]},
    {ko: '비스듬히 둘', cuts: [[0, .57, 1, .43]]}, {ko: '비스듬히 셋', cuts: [[0, .37, 1, .27], [0, .66, 1, .74]]}, {ko: '번개', cuts: [[0, .4, 1, .3], [0, .62, 1, .74], [.56, 0, .46, .4], [.44, .62, .56, 1]]}, {ko: '세로로 셋', cuts: [[.36, 0, .3, 1], [.7, 0, .64, 1]]},
    {ko: '웹툰 두 칸', tall: true, boxes: [[.06, .05, .94, .43], [.06, .57, .94, .95]]}, {ko: '웹툰 세 칸', tall: true, boxes: [[.06, .03, .94, .27], [.06, .38, .94, .62], [.06, .73, .94, .97]]}, {ko: '웹툰 엇갈림', tall: true, boxes: [[.05, .03, .74, .29], [.26, .37, .95, .63], [.05, .71, .74, .97]]}, {ko: '웹툰 꽉 찬 칸', tall: true, boxes: [[0, .04, 1, .34], [.1, .42, .66, .62], [0, .7, 1, .96]]}
  ];
  AB.cutsOf = function (s, W, H) { var l = [[[0, 0], [W, 0], [W, H], [0, H]]]; if (s.boxes) return s.boxes.map(function (b) { return [[b[0] * W, b[1] * H], [b[2] * W, b[1] * H], [b[2] * W, b[3] * H], [b[0] * W, b[3] * H]]; }); s.cuts.forEach(function (c) { var r = slice(l, [c[0] * W, c[1] * H], [c[2] * W, c[3] * H], W, H); if (r) l = r.cells; }); return l; };
  AB.cutStylePicture = function (s, w, h, color) { var f = AB.tidyCuts({fill: null, line: color, edge: 1.4, gap: 3.4, gapY: 3.4, margin: 2.4, round: 0, cells: fold(AB.cutsOf(s, w, h), w, h)}), k = 2, c; f.edge *= 1; c = AB.drawCuts(f, w * k, h * k, k); return c; };

  // ================================================================ 칸 나누는 손
  function Cutter(easel) { this.k = easel; this.mode = AB.keep.get('cutMode', 'slice'); this.on = -1; this.plan = null; this.hot = null; this.grab = null; }
  Cutter.prototype = {
    form: function () { var f = this.k.sheet.form; return f && f.kind === 'cuts' ? f : null; },
    // 칸 레이어를 찾아 고른다. 예전 '만화 칸' 도형은 나눌 수 있는 칸으로 바꾼다.
    enter: function () { var k = this.k, s = k.sheet, l = k.art.sheets; this.on = -1; this.plan = this.hot = this.grab = null; if (!s.form || (s.form.kind !== 'cuts' && s.form.kind !== 'frames')) { s = null; for (var i = l.length - 1; i >= 0 && !s; i--) if (l[i].form && AB.seen(k.art, l[i]) && (l[i].form.kind === 'cuts' || l[i].form.kind === 'frames')) s = l[i]; if (s) { k.layer = s.id; k.tell('layers'); } } if (s && s.form.kind === 'frames') this.adopt(s.form); },
    adopt: function (f) { var u = this.k.unit, W = f.width * u, H = f.height * u, g = f.gap * u, l = AB.framesOf(f, W, H, u).map(function (r) { var x = r[0] + W / 2, y = r[1] + H / 2; function at(v, m) { return v < g * 0.75 ? 0 : v > m - g * 0.75 ? m : v; } var a = at(x - g / 2, W), b = at(y - g / 2, H), c = at(x + r[2] + g / 2, W), d = at(y + r[3] + g / 2, H); return [[a, b], [c, b], [c, d], [a, d]]; }); this.k.editThing(function (t) { t.kind = 'cuts'; t.gapY = t.gap; t.margin = t.gap; t.round = 0; t.cells = fold(l, W, H); AB.tidyCuts(t); }, true); this.k.tell('layers'); },
    // 그림 붓을 들면 그리던 레이어로 돌아간다. 없으면 칸이나 말풍선 아래의 그릴 수 있는 레이어로.
    step: function () { var k = this.k, l = k.art.sheets, i = k.index(k.layer), f = k.sheet.form, b = k.index(k.drawnOn); if (!f || (f.kind !== 'cuts' && f.kind !== 'comic')) return; function free(s) { return AB.seen(k.art, s) && !s.words && !s.form && !s.place && !s.doll; } if (b >= 0 && free(l[b])) { k.layer = l[b].id; k.tell('layers'); return; } for (var j = i - 1; j >= 0; j--) if (free(l[j])) { k.layer = l[j].id; k.tell('layers'); return; } if (!k.room()) return; var s = k.step(), n = AB.newSheet(k.freeName()); if (k.sheet.folder) n.folder = k.sheet.folder; k.engine.make(n.id); l.splice(i, 0, n); k.layer = n.id; k.push(s); k.tell('layers'); },
    size: function () { var f = this.form() || this.fresh(), u = this.k.unit; return {f: f, u: u, W: f.width * u, H: f.height * u}; },
    fresh: function () { return AB.newCuts(this.k.art, this.k.unit); },
    cells: function () { var s = this.size(); return spread(s.f, s.W, s.H); },
    from: function (p) { var s = this.size(), q = M.at(M.inv(s.f.place), p.x, p.y); return [q.x + s.W / 2, q.y + s.H / 2]; },
    keep: function (l, on) { var s = this.size(), c = fold(l, s.W, s.H); this.plan = this.hot = null; if (this.form()) this.k.editThing(function (f) { f.cells = c; }, true); else { s.f.cells = c; var all = this.k.art.sheets, i = all.length - 1; while (i > 0 && all[i].form && all[i].form.kind === 'comic') i--; this.k.layer = all[i].id; if (!this.k.addThing('form', s.f, AB.T('칸'))) return false; } this.on = on === undefined ? -1 : on; this.k.tell('cut'); this.k.see(); return true; },
    // 미리 만든 모양으로 바꾼다
    style: function (i) { var s = this.size(), x = AB.cutStyles[i]; if (x) this.keep(AB.cutsOf(x, s.W, s.H)); },
    set: function (f, first) { var k = this.k; if (!this.form()) return; k.editThing(f, first); var t = this.form(), o = {}; ['gap', 'gapY', 'margin', 'round', 'edge', 'fill', 'line'].forEach(function (n) { o[n] = t[n]; }); AB.keep.set('cuts', o); },
    choose: function (i) { this.on = i; this.k.tell('cut'); this.k.see(); }, use: function (m) { this.mode = m; this.hot = this.plan = null; AB.keep.set('cutMode', m); this.k.tell('cut'); this.k.see(); },
    chosen: function () { var f = this.form(); if (!f || this.on >= f.cells.length) this.on = -1; return f && this.on >= 0; },
    remove: function () { if (!this.chosen()) return; var l = this.cells(); l.splice(this.on, 1); this.keep(l); },
    canJoin: function () { return this.chosen() && !!partner(this.cells(), this.on); },
    join: function () { if (!this.chosen()) return; var l = this.cells(), p = partner(l, this.on); if (!p) return; var free = l[this.on].free, at = Math.min(this.on, p.j), a = this.on; p.p.free = free; l = l.filter(function (_, i) { return i !== a && i !== p.j; }); l.splice(at, 0, p.p); this.keep(l, at); },
    // 고른 칸 안에만 그리게 한다
    within: function () { if (!this.chosen()) return; var s = this.size(), q = shrink(this.cells()[this.on], s.f, s.W, s.H, s.u), k = this.k, was = k.join; if (!q.length) return; k.join = 'new'; k.selectPath(function (g) { g.beginPath(); trace(g, q, s.f.round * s.u, function (a) { var p = M.at(s.f.place, a[0] - s.W / 2, a[1] - s.H / 2); return [p.x, p.y]; }); g.fill(); }); k.join = was; k.use('brush'); },

    // ---- 손: p는 종이의 점, z는 화면에서의 배율
    snap: function (l, v, axis, W, H, z) { var best = 7 / z, o = v; function near(x) { var d = Math.abs(x - v); if (d < best) { best = d; o = x; } } near((axis ? H : W) / 2); near(0); near(axis ? H : W); l.forEach(function (p) { p.forEach(function (a) { near(a[axis]); }); var b = bounds(p); near(axis ? (b.y0 + b.y1) / 2 : (b.x0 + b.x1) / 2); }); return o; },
    // 거의 반듯한 선은 반듯하게, 다른 선이나 가운데 가까이에서는 거기에 맞춘다
    straight: function (a, b, l, W, H, z, hard) { var w = Math.atan2(b[1] - a[1], b[0] - a[0]), q = Math.round(w / (Math.PI / 2)) * Math.PI / 2, d = Math.hypot(b[0] - a[0], b[1] - a[1]); if (hard) { q = Math.round(w / (Math.PI / 12)) * Math.PI / 12; b = [a[0] + Math.cos(q) * d, a[1] + Math.sin(q) * d]; if (Math.abs(Math.sin(2 * q)) > 0.01) return [a, b]; } else if (Math.abs(w - q) > 0.1) return [a, b]; if (Math.abs(Math.cos(q)) > 0.5) { var y = this.snap(l, (a[1] + b[1]) / 2, 1, W, H, z); return [[a[0], y], [b[0], y]]; } var x = this.snap(l, (a[0] + b[0]) / 2, 0, W, H, z); return [[x, a[1]], [x, b[1]]]; },
    reach: function (z, touch) { var s = this.size(); return (touch ? 22 : 11) / z + Math.max(s.f.gap, s.f.gapY) * s.u / 2; },
    hover: function (p, z) { if (this.mode !== 'line' || !this.form()) { this.hot = null; return; } var l = this.cells(), q = this.from(p), e = nearest(l, q[0], q[1], this.reach(z)); this.hot = e ? line(l, e, this.size().W) : null; },
    down: function (p, z, type) { var s = this.size(), l = this.cells(), q = this.from(p); this.grab = {p: q, z: z, l: l, W: s.W, H: s.H}; this.plan = null; if (this.mode === 'line' && this.form()) { var e = nearest(l, q[0], q[1], this.reach(z, type === 'touch')); if (!e) return; var g = this.grab.g = line(l, e, s.W), d = Math.hypot(g.to[0] - g.from[0], g.to[1] - g.from[1]), t = ((q[0] - g.from[0]) * g.u[0] + (q[1] - g.from[1]) * g.u[1]) / d; this.grab.end = d * z < 130 ? 0 : t < 0.17 ? -1 : t > 0.83 ? 1 : 0; this.hot = g; } },
    drag: function (p, hard) {
      var o = this.grab; if (!o) return; var q = this.from(p), l = o.l, W = o.W, H = o.H; if (this.mode === 'slice') { var s = this.straight(o.p, q, l, W, H, o.z, hard); this.plan = {kind: 'slice', a: s[0], b: s[1], r: slice(l, s[0], s[1], W, H)}; return; }
      if (this.mode === 'box') { var x0 = this.snap(l, Math.min(o.p[0], q[0]), 0, W, H, o.z), y0 = this.snap(l, Math.min(o.p[1], q[1]), 1, W, H, o.z), x1 = this.snap(l, Math.max(o.p[0], q[0]), 0, W, H, o.z), y1 = this.snap(l, Math.max(o.p[1], q[1]), 1, W, H, o.z); x0 = Math.max(0, x0); y0 = Math.max(0, y0); x1 = Math.min(W, x1); y1 = Math.min(H, y1); this.plan = {kind: 'box', p: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], ok: x1 - x0 > W * 0.05 && y1 - y0 > Math.min(W, H) * 0.05}; return; }
      var g = o.g; if (!g) return; var dx = q[0] - o.p[0], dy = q[1] - o.p[1], n = [-g.u[1], g.u[0]], a = g.from, b = g.to, k = dx * n[0] + dy * n[1]; if (!o.end) { a = [a[0] + n[0] * k, a[1] + n[1] * k]; b = [b[0] + n[0] * k, b[1] + n[1] * k]; var flat = Math.abs(n[1]) > 0.9999 ? 1 : Math.abs(n[0]) > 0.9999 ? 0 : -1; if (flat >= 0) { var others = l.map(function (p, i) { return g.list.some(function (x) { return x.c === i; }) ? [] : p; }).filter(function (p) { return p.length; }), v = this.snap(others, a[flat], flat, W, H, o.z); a = a.slice(); b = b.slice(); a[flat] = b[flat] = v; } } else { var end = [(o.end < 0 ? a : b)[0] + n[0] * k, (o.end < 0 ? a : b)[1] + n[1] * k], fix = o.end < 0 ? b : a, w = Math.atan2(end[1] - fix[1], end[0] - fix[0]), r = Math.round(w / (Math.PI / 2)) * Math.PI / 2; if (Math.abs(w - r) < 0.02) { if (Math.abs(Math.cos(r)) > 0.5) end[1] = fix[1]; else end[0] = fix[0]; } if (o.end < 0) a = end; else b = end; }
      var c = carry(l, g, a, b, W, H); if (c) this.plan = {kind: 'line', a: a, b: b, cells: c};
    },
    up: function (far, p) {
      var o = this.grab, n = this.plan; this.grab = null; this.plan = null; if (!o) return; if (far < 6) { this.tap(o.p); return; } if (!n) { this.k.see(); return; }
      if (n.kind === 'slice') { if (n.r) this.keep(n.r.cells); else { this.k.say(AB.T('칸을 가로질러 길게 그어 주세요.')); this.k.see(); } } else if (n.kind === 'line') this.keep(n.cells, this.on); else if (n.ok) { var l = this.form() ? o.l.slice() : []; n.p.free = true; l.push(n.p); this.keep(l, l.length - 1); } else this.k.see(); void p;
    },
    // 톡 누르면 그 칸을 고른다. 위에 따로 놓인 칸이 먼저다.
    tap: function (q) { if (!this.form()) { this.k.see(); return; } var l = this.cells(), i = -1; l.forEach(function (p, n) { if (inside(p, q[0], q[1])) i = n; }); this.choose(i === this.on ? -1 : i); },
    cancel: function () { this.grab = this.plan = null; this.k.see(); },

    // ---- 화면 위의 안내: at(종이의 점) → 화면의 점
    paint: function (g, at) {
      var s = this.size(), self = this, n = this.plan; function to(a) { var p = M.at(s.f.place, a[0] - s.W / 2, a[1] - s.H / 2), q = at(p.x, p.y); return [q.x, q.y]; } function path(p) { g.beginPath(); trace(g, p, 0, to); } function strong(f, w, c, dash) { [['rgba(255,255,255,.92)', w + 2.4], [c || '#0b8f86', w]].forEach(function (x) { g.beginPath(); f(); g.setLineDash(dash || []); g.lineCap = 'round'; g.lineJoin = 'round'; g.strokeStyle = x[0]; g.lineWidth = x[1]; g.stroke(); }); g.setLineDash([]); } function seg(a, b) { a = to(a); b = to(b); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); } g.save();
      if (this.chosen() && !n) { var q = shrink(this.cells()[this.on], s.f, s.W, s.H, s.u); if (q.length) { path(q); g.fillStyle = 'rgba(13,148,136,.13)'; g.fill(); strong(function () { trace(g, q, 0, to); }, 2.2); } }
      if (n && n.kind === 'slice') { strong(function () { seg(n.a, n.b); }, 1.2, n.r ? '#0b8f86' : '#e11d48', [5, 5]); if (n.r) strong(function () { n.r.lines.forEach(function (l) { seg(l[0], l[1]); }); }, 3); }
      if (n && n.kind === 'line') { n.cells.forEach(function (p) { var q = shrink(p, s.f, s.W, s.H, s.u); if (q.length) strong(function () { trace(g, q, 0, to); }, 1.4); }); strong(function () { seg(n.a, n.b); }, 3); }
      if (n && n.kind === 'box') { path(n.p); g.fillStyle = n.ok ? 'rgba(13,148,136,.16)' : 'rgba(225,29,72,.1)'; g.fill(); strong(function () { trace(g, n.p, 0, to); }, 2, n.ok ? '#0b8f86' : '#e11d48'); }
      if (this.mode === 'line' && !n && this.form()) { var l = this.cells(), seen = []; if (AB.room.touch) edges(l).forEach(function (e) { var a = to(e.a), b = to(e.b), m = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]; if (seen.some(function (x) { return Math.hypot(x[0] - m[0], x[1] - m[1]) < 26; })) return; seen.push(m); g.beginPath(); g.arc(m[0], m[1], 6, 0, 7); g.fillStyle = '#fff'; g.fill(); g.lineWidth = 2.4; g.strokeStyle = '#0b8f86'; g.stroke(); }); var h = this.hot; if (h) { strong(function () { seg(h.from, h.to); }, 3); [h.from, h.to].forEach(function (a) { var p = to(a); g.beginPath(); g.arc(p[0], p[1], 5, 0, 7); g.fillStyle = '#fff'; g.fill(); g.lineWidth = 2.2; g.strokeStyle = '#0b8f86'; g.stroke(); }); } }
      void self; g.restore();
    }
  };
  AB.Cutter = Cutter;
  AB.Easel.prototype.cutting = function () { return this.cutter || (this.cutter = new Cutter(this)); };

  // ---------------------------------------------------------------- 옆 칸: 미리 만든 모양과 칸 사이
  AB.panels.cuts = function (d) {
    var h = AB.h, T = AB.T, k = d.easel, c = k.cutting(), self = h('div.form.cutform'), grid = h('div.cutgrid'), set = h('div'), long = k.art.height > k.art.width * 1.5, list = AB.cutStyles.map(function (s, i) { return [s, i]; }); if (long) list.sort(function (a, b) { return (b[0].tall ? 1 : 0) - (a[0].tall ? 1 : 0) || a[1] - b[1]; });
    self.appendChild(h('p.note', {text: T('모양을 고르거나, 종이 위를 그어 나누세요.')})); list.forEach(function (x) { var tall = x[0].tall, p = AB.cutStylePicture(x[0], tall ? 24 : 34, 44, 0x9fb4b2); p.style.width = (tall ? 24 : 34) + 'px'; grid.appendChild(h('button', {type: 'button', title: T(x[0].ko), 'aria-label': T(x[0].ko), onclick: function () { c.style(x[1]); if (d.phone()) d.shut(); }}, [p])); }); self.appendChild(grid); self.appendChild(set);
    function draw() {
      var f = c.form(); set.textContent = ''; if (!f) return; function dial(label, n, max, o) { set.appendChild(AB.dial(T(label), Object.assign({min: 0, max: max, value: f[n], curve: 1.8}, o || {}), function (v, first) { c.set(function (x) { x[n] = v; }, first); })); } function dot(n) { var i = h('input', {type: 'color', value: AB.hex(f[n]).toLowerCase(), 'aria-label': T('색')}), first = true; i.oninput = function () { var v = AB.fromHex(i.value); c.set(function (x) { x[n] = v; }, first); first = false; }; i.onchange = function () { first = true; }; return i; }
      dial('위아래 칸 사이', 'gapY', 500); dial('양옆 칸 사이', 'gap', 300); dial('바깥 여백', 'margin', 400); dial('모서리 둥글게', 'round', 260); set.appendChild(h('div.linerow', [AB.toggle(T('테두리'), f.line !== null, function (v) { c.set(function (x) { x.line = v ? 0x111827 : null; }, true); draw(); }), f.line !== null ? dot('line') : null])); if (f.line !== null) dial('테두리 두께', 'edge', 60, {min: 1}); set.appendChild(h('div.linerow', [AB.toggle(T('칸 바깥 덮기'), f.fill !== null, function (v) { c.set(function (x) { x.fill = v ? k.art.paper : null; }, true); draw(); }, T('칸 밖으로 나간 그림을 가립니다.')), f.fill !== null ? dot('fill') : null]));
    }
    draw(); self.refresh = draw; return self;
  };
})();
