/* ABCHICKEND DRAWING 웹판 - 선 고치기: 이미 그린 선을 당기고, 골라 옮기고, 굵기를 바꾸고, 자르고, 잇는다.
   lines.js가 적어 둔 길을 고친 뒤 그 자리만 다시 그린다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, R = AB.R, M = AB.M, L = AB.lines, N = L.N;
  Object.assign(AB.icons, {
    lines: '<path d="M5 17.500C5 7.500 19 16.500 19 6.500"/><path d="M3 17.500h4v4H3zM17 2.500h4v4h-4z"/><circle cx="12" cy="12" r="2.100" fill="currentColor"/>',
    pull: '<path d="M2.500 19.500h3.500c3.500 0 3-8.500 6-8.500s2.500 8.500 6 8.500h3.500"/><path d="M12 7.500V2.500M9.300 5.200 12 2.500l2.700 2.700"/>',
    pickline: '<path d="M3 15.500c5 0 3.500-11 11-11"/><path d="m11 10.500 3.300 10 2-4.300 4.200-2z" fill="currentColor"/>',
    thick: '<path d="M3.500 12c3-3.500 5.500-3.500 8.500 0s5.500 3.500 8.500 0" stroke-width="4.600"/>',
    thin: '<path d="M3.500 12c3-3.500 5.500-3.500 8.500 0s5.500 3.500 8.500 0" stroke-width="1"/>',
    even: '<path d="M3 8.500l2.500-2 2 2.800 2.500-3 2.300 3 2.400-2.800 2.300 2.600L21 6.500" stroke-width="1.300"/><path d="M3 17c4-2.600 7-2.600 9.500-1.200S18 17.400 21 15.500" stroke-width="2.200"/>',
    cutline: '<path d="M3 12h5.500M15.500 12H21"/><path d="M12 3v18"/><path d="m10.300 10.300 3.400 3.400M13.700 10.300l-3.400 3.400" stroke-width="1.300"/>',
    joinline: '<path d="M3 15.500c2.500 0 4-.8 5.300-2.300M21 8.500c-2.500 0-4 .8-5.300 2.300"/><path d="M9.800 12.300l4.400-.6" stroke-dasharray="1.500 2"/><circle cx="12" cy="12" r="5.300" stroke-width="1.200"/>'
  });
  AB.lineModes = [['pull', '당기기', 'pull'], ['pick', '고르기', 'pickline'], ['rub', '굵기 · 매끈하게', 'thick', '굵기 바꾸기'], ['cut', '선 지우기', 'cutline'], ['join', '잇기', 'joinline']];
  function clamp(v, a, b) { return Math.min(b, Math.max(a, v)); }
  function shade(d, r) { return d >= r ? 0 : 0.5 + 0.5 * Math.cos(Math.PI * d / r); }

  // ---------------------------------------------------------------- 길의 점들을 다루는 셈
  function mix(l, t) { var n = l.length, j = clamp(Math.floor(t), 0, n - 1), u = clamp(t - j, 0, 1), b = l[j], c = l[Math.min(n - 1, j + 1)], a = l[Math.max(0, j - 1)], d = l[Math.min(n - 1, j + 2)], o = {x: L.bend(u, a.x, b.x, c.x, d.x), y: L.bend(u, a.y, b.y, c.y, d.y)}; ['force', 'lean', 'roll', 'w'].forEach(function (k) { o[k] = b[k] + (c[k] - b[k]) * u; }); return o; }
  // 획의 길을 점 목록으로. 잘린 획이면 남은 구간만.
  function points(it) {
    var p = it.p, n = p.length / N, l = [], i; for (i = 0; i < n; i++) { var q = i * N; l.push({x: p[q], y: p[q + 1], force: p[q + 2], lean: p[q + 3], roll: p[q + 4], w: p[q + 5]}); } if (n > 1 && l[n - 1].x === l[n - 2].x && l[n - 1].y === l[n - 2].y) l.pop();
    if (it.cut) { var a = Math.max(0, it.cut[0]), b = Math.min(l.length - 1, it.cut[1]), o = [mix(l, a)]; for (i = Math.floor(a) + 1; i < b - 0.02; i++) if (i > a + 0.02) o.push(l[i]); o.push(mix(l, b)); l = o; } return l;
  }
  function shaped(it, l) { var n = l.length, p = new Float32Array((n + 1) * N), i; function put(i, q) { i *= N; p[i] = Math.round(q.x * 64) / 64; p[i + 1] = Math.round(q.y * 64) / 64; p[i + 2] = Math.round(q.force * 1024) / 1024; p[i + 3] = q.lean; p[i + 4] = q.roll; p[i + 5] = Math.round(q.w * 1024) / 1024; } for (i = 0; i < n; i++) put(i, l[i]); put(n, l[n - 1]); return L.change(it, {p: p, cut: null}); }
  // 점 목록으로 새 획 하나
  function fresh(l, b, size, color, seed, unit, opacity) { return shaped({t: 'line', b: b, size: size, color: color, opacity: opacity === undefined ? 1 : opacity, seed: seed, unit: unit, erase: false, lock: false, wrap: null, after: null, ms: [M.one()], p: null, cut: null, x: null}, l); }
  // 점 사이가 step보다 넓으면 곡선을 따라 채운다
  function dense(l, z, step) { var o = [], i, k, n; for (i = 0; i < l.length; i++) { o.push(l[i]); if (i + 1 === l.length) break; n = Math.ceil(Math.hypot(l[i + 1].x - l[i].x, l[i + 1].y - l[i].y) * z / step); for (k = 1; k < n; k++) o.push(mix(l, i + k / n)); } return o; }
  function world(l, m) { return l.map(function (q) { return M.at(m, q.x, q.y); }); }
  function arcs(l) { var o = [0], i; for (i = 1; i < l.length; i++) o.push(o[i - 1] + Math.hypot(l[i].x - l[i - 1].x, l[i].y - l[i - 1].y)); return o; }
  // 길이 h만큼 앞뒤를 고르게 섞은 자리. 끝은 그대로 있는다.
  function calmed(l, s, h) {
    var n = l.length, X = [0], Y = [0], i, all = s[n - 1]; for (i = 1; i < n; i++) { var d = s[i] - s[i - 1]; X.push(X[i - 1] + (l[i].x + l[i - 1].x) / 2 * d); Y.push(Y[i - 1] + (l[i].y + l[i - 1].y) / 2 * d); }
    function sum(A, k, t) { var lo = 0, hi = n - 1, m; while (hi - lo > 1) { m = (lo + hi) >> 1; if (s[m] <= t) lo = m; else hi = m; } var d = s[hi] - s[lo], u = d ? (t - s[lo]) / d : 0, a = l[lo][k], b = l[hi][k]; return A[lo] + (a + (a + (b - a) * u)) / 2 * d * u; }
    return l.map(function (q, i) { var r = Math.min(h, s[i], all - s[i]); if (r < 0.01) return q; return {x: (sum(X, 'x', s[i] + r) - sum(X, 'x', s[i] - r)) / (2 * r), y: (sum(Y, 'y', s[i] + r) - sum(Y, 'y', s[i] - r)) / (2 * r)}; });
  }
  // 고른 선만 옮긴다. 이어지는 무늬는 옮긴 자리에서 다시 이어진다.
  function sent(it, m) { var o = L.carry(it, m); return it.wrap ? L.change(o, {ms: it.ms.map(function (q) { return M.mul(q, m); }), after: null}) : o; }

  // ---------------------------------------------------------------- 도구
  function Liner(k) { this.k = k; this.set = Object.assign({mode: 'pull', range: 220, rub: 'thick', size: 110, cut: 'cross', gap: 24, add: false, fat: true}, AB.keep.get('lines', {})); this.mind = new WeakMap(); this.clear(); }
  Liner.prototype = {
    clear: function () { this.sel = []; this.hot = null; this.grab = null; this.path = null; this.holes = null; this.base = null; this.eyed = this.book(); },
    keep: function () { AB.keep.set('lines', this.set); },
    tell: function () { this.k.tell('lines'); },
    // 칸이나 말풍선 레이어에서 왔으면 마지막에 그리던 레이어로 간다. 새 레이어는 만들지 않는다.
    enter: function () {
      var k = this.k, l = k.art.sheets, f = k.sheet.form, i; this.clear(); if (f && (f.kind === 'cuts' || f.kind === 'comic')) { var fit = function (s) { return AB.seen(k.art, s) && !s.words && !s.form; }; i = k.index(k.drawnOn); if (i < 0 || !fit(l[i])) for (i = l.length - 1; i >= 0 && !fit(l[i]); i--); if (i >= 0) k.pick(l[i].id); this.eyed = this.book(); }
      if (k.onVeil || k.group) { k.group = null; k.onVeil = false; k.tell('layers'); }
    },
    leave: function () { var e = this.k.engine, g = this.k.gear; this.land(); this.clear(); e.bites.forEach(function (x) { g.drop(x); }); e.bites = []; },
    use: function (m) { this.land(); this.set.mode = m; this.keep(); this.hot = null; this.holes = null; if (m !== 'pick') this.sel = []; this.eyed = this.book(); this.tell(); this.k.see(); },
    get id() { return this.k.layer; },
    book: function () { return this.k.linesOf(this.id); },
    // 이 레이어에서 할 수 있는 일: ready 고칠 선이 있다, none 적힌 선이 없다, empty 아직 그린 것이 없다, off 안 보이는 레이어
    state: function () { var k = this.k, s = k.sheet, o; if (!AB.seen(k.art, s)) return 'off'; if (s.words || s.form) return 'none'; o = this.book(); if (o && L.scene(o).all.length) return 'ready'; var e = k.engine, age = s.id + ' ' + (e.age.get(s.id) || 0), w = this.blank; if (!w || w.age !== age || w.e !== e) w = this.blank = {e: e, age: age, any: !!e.bounds(e.see(s.id))}; return w.any ? 'none' : 'empty'; },
    count: function () { var o = this.book(); return o ? L.scene(o).all.length : 0; },

    // ---- 찾기: 가장 가까운 선. 겹치면 위에 있는 것
    near: function (o, p, reach, most) {
      var s = L.scene(o), best = null, i; s.all.forEach(function (a) { var b = a.t.box, t = a.t; if (p.x < b.x0 - reach || p.y < b.y0 - reach || p.x > b.x1 + reach || p.y > b.y1 + reach) return; L.runs(s, a).forEach(function (r, k) { var d = 1e9, at = 0; for (i = r[0]; i <= r[1]; i++) { var v = Math.hypot(t.x[i] - p.x, t.y[i] - p.y) - t.r[i] * 0.9; if (v < d) { d = v; at = i; } } d = Math.max(0, d); if (d <= reach && (!best || d <= best.d + 0.01)) best = {a: a, it: a.it, c: a.c, k: k, run: r, at: at, d: d}; }); });
      return best && (!most || best.d <= most) ? best : null;
    },
    find: function (p, zoom, touch) { var o = this.book(); return o && AB.seen(this.k.art, this.k.sheet) ? this.near(o, p, (touch ? 24 : 12) / zoom) : null; },
    // 다른 레이어의 선을 눌렀으면 그 레이어로 간다
    elsewhere: function (p, zoom, touch) { var k = this.k, l = k.art.sheets, i, o, h; for (i = l.length - 1; i >= 0; i--) { if (l[i].id === this.id || !AB.seen(k.art, l[i]) || !(o = k.linesOf(l[i].id)) || !(h = this.near(o, p, (touch ? 20 : 9) / zoom))) continue; this.sel = []; k.pick(l[i].id); this.tell(); return this.find(p, zoom, touch); } return null; },

    // ---- 떼어 내기: 대칭으로 함께 그려졌거나 지우개로 나뉜 것에서 고른 것만 한 획으로 만든다
    // picks: {it, c: 몇째 자리, k: 몇째 구간}. 나중에 지나간 지우개는 획에 새겨 맨 뒤로 보낸다.
    own: function (o, picks) {
      var s = L.scene(o), e = this.k.engine, last = -1, by = new Map(), got = [], put = new Map(), adds = [], out = []; o.l.forEach(function (q, i) { if (q.erase && !q.lock) last = i; }); picks.forEach(function (p, n) { if (!by.has(p.it)) by.set(p.it, []); by.get(p.it).push({p: p, n: n}); });
      by.forEach(function (list, it) {
        var i = o.l.indexOf(it), base = it.after ? L.change(it, {ms: it.ms.map(function (m) { return M.mul(m, it.after); }), wrap: null, after: null}) : it, l = [], rest = base.ms.filter(function (_, c) { return !list.some(function (x) { return x.p.c === c; }); }); if (rest.length) l.push(L.change(base, {ms: rest}));
        base.ms.forEach(function (m, c) { if (!list.some(function (x) { return x.p.c === c; })) return; var a = s.all.find(function (a) { return a.it === it && a.c === c; }), rs = L.runs(s, a), one = base.ms.length > 1 ? L.change(base, {ms: [m]}) : base, t = a.t.t; rs.forEach(function (r, k) { var q = rs.length < 2 ? one : L.change(one, {cut: [k ? (t[rs[k - 1][1]] + t[r[0]]) / 2 : it.cut ? it.cut[0] : 0, k + 1 < rs.length ? (t[r[1]] + t[rs[k + 1][0]]) / 2 : it.cut ? it.cut[1] : it.p.length / N]}), want = list.find(function (x) { return x.p.c === c && x.p.k === k; }); if (!want) { l.push(q); return; } if (last > i) { q = L.loose(q, o.l.slice(i + 1), e).it; adds.push([i, q]); } else l.push(q); got[want.n] = q; }); });
        put.set(i, l);
      });
      adds.sort(function (a, b) { return a[0] - b[0]; }); o.l.forEach(function (q, i) { if (put.has(i)) out = out.concat(put.get(i)); else out.push(q); if (i === last) adds.forEach(function (a) { out.push(a[1]); }); }); return {l: out, got: got};
    },

    // ---- 끄는 동안 다시 그리기
    // got: 계속 바뀔 획들. 그 아래와 위는 그림 한 장씩으로 만들어 두어 빠르게 얹는다.
    start: function (l, got) {
      var k = this.k, e = k.engine, g = k.gear, o = this.book(), at = got.map(function (q) { return l.indexOf(q); }), lo = Math.min.apply(null, at), hi = Math.max.apply(null, at), v = {id: this.id, l: l.slice(), at: at, got: got.slice(), before: e.keep(this.id), box: null, whole: o.off, under: null, over: null, rest: null};
      if (got.length) { v.lo = lo; v.hi = hi; v.under = g.picture(e.w, e.h); v.rest = l.slice(hi + 1); if (v.rest.length && v.rest.every(function (q) { return !q.erase && !q.lock; })) v.over = g.picture(e.w, e.h); this.ground(v, R.grow(this.boxes(got) || {x0: 0, y0: 0, x1: 1, y1: 1}, Math.max(e.w, e.h) / 8)); } return v;
    },
    // 이 둘레 안의 아래 그림과 위 그림. 둘레를 벗어나면 넓혀서 다시 만든다.
    ground: function (v, zone) { var k = this.k, e = k.engine, g = k.gear, r = e.area(zone); v.zone = zone; if (!r) return; g.wipe(v.under); e.replay(v.under, r, k.formsOf(v.l.slice(0, v.lo), r), true); if (v.over) { g.wipe(v.over); e.replay(v.over, r, k.formsOf(v.rest, r), true); } },
    // 많이 골랐으면 끄는 동안에는 고른 것들의 그림 한 장을 옮겨 보여 주고, 놓을 때 획대로 그린다
    float: function (l, got) { var k = this.k, e = k.engine, g = k.gear, v = {id: this.id, l: l.slice(), at: got.map(function (q) { return l.indexOf(q); }), got: got.slice(), before: e.keep(this.id), box: null, whole: this.book().off, under: g.picture(e.w, e.h), pic: g.picture(e.w, e.h), home: this.boxes(got)}, all = e.box(), on = new Set(got); g.wipe(v.under); e.replay(v.under, all, k.formsOf(l.filter(function (q) { return !on.has(q); })), true); g.wipe(v.pic); e.replay(v.pic, all, k.formsOf(got), true); return v; },
    fly: function (v, m) {
      var k = this.k, e = k.engine, g = k.gear, x = e.sheets.get(v.id), b = v.home, now = b && [[b.x0, b.y0], [b.x1, b.y0], [b.x1, b.y1], [b.x0, b.y1]].reduce(function (r, c) { var p = M.at(m, c[0], c[1]); return R.join(r, {x0: Math.floor(p.x) - 2, y0: Math.floor(p.y) - 2, x1: Math.ceil(p.x) + 2, y1: Math.ceil(p.y) + 2}); }, null), r = v.whole ? e.box() : R.join(v.last || b, now); v.whole = false; v.last = now; r = r && e.area(r); if (!r) return; g.copy(v.under, x, r); g.paste(v.pic, x, m, 1, r); e.mark(v.id, r); v.box = R.join(v.box, r); k.see();
    },
    // 바뀐 획들로 갈아 끼우고 그 자리만 다시 그린다
    turn: function (v, next) { var e = this.k.engine, r = null; v.got.forEach(function (q, i) { var n = next[i]; r = R.join(r, R.join(L.form(q, e).box, L.form(n, e).box)); v.l[v.at[i]] = n; }); v.got = next; this.paint(v, r); },
    paint: function (v, r) {
      var k = this.k, e = k.engine, g = k.gear, x = e.sheets.get(v.id); if (v.whole) { r = e.box(); v.whole = false; } r = r && e.area(r); if (!r) return;
      if (!v.under) e.replay(x, r, k.formsOf(v.l, r)); else { if (r.x0 < v.zone.x0 || r.y0 < v.zone.y0 || r.x1 > v.zone.x1 || r.y1 > v.zone.y1) this.ground(v, R.grow(R.join(v.zone, r), Math.max(e.w, e.h) / 4)); g.copy(v.under, x, r); e.replay(x, r, k.formsOf(v.l.slice(v.lo, v.hi + 1), r), true); if (v.over) g.run('copy', x, r, {t: v.over}, 1); else if (v.rest && v.rest.length) e.replay(x, r, k.formsOf(v.rest, r), true); } e.mark(v.id, r); v.box = R.join(v.box, r); k.see();
    },
    free: function (v) { var g = this.k.gear; if (v.under) g.drop(v.under); if (v.over) g.drop(v.over); if (v.pic) g.drop(v.pic); v.under = v.over = v.pic = null; },
    // 굳히기: 바뀐 자리를 처음부터 차례대로 한 번 더 그려 어긋남이 없게 한다
    commit: function (v, tag) { var k = this.k, e = k.engine, s; this.free(v); if (!v.box) { v.before.free(k.gear); return false; } e.replay(e.sheets.get(v.id), v.box, k.formsOf(v.l, v.box)); e.mark(v.id, v.box); s = k.step([e.crop(v.before, v.box)], tag ? {lines: tag} : null); k.setLines(v.id, v.l, false); k.push(s); k.art.strokes++; this.holes = null; k.tell('small', v.id); k.see(); this.tell(); return true; },
    undo: function (v) { var k = this.k, e = k.engine; this.free(v); if (v.box) { k.gear.copy(v.before.pic, e.sheets.get(v.id), v.box); e.mark(v.id, v.box); k.trustLines(v.id); } v.before.free(k.gear); k.see(); },
    // 한 번에 바꾸기. tag가 같으면 되돌리기 한 번으로 묶는다.
    swap: function (l, r, tag) {
      var k = this.k, e = k.engine, o = this.book(), top = k.past[k.past.length - 1], more = tag && top && top.lines === tag && !k.future.length, s; r = o.off || (tag && !more) ? e.box() : r && e.area(r); if (r && !more) s = k.step([e.keep(this.id, r)], tag ? {lines: tag} : null); else if (!more) s = k.step(); if (r) { e.replay(e.sheets.get(this.id), r, k.formsOf(l, r)); e.mark(this.id, r); }
      k.setLines(this.id, l, false); if (s) k.push(s); else k.later(); this.holes = null; k.tell('small', this.id); k.see(); this.tell();
    },
    boxes: function (l) { var e = this.k.engine; return l.reduce(function (r, q) { return R.join(r, L.form(q, e).box); }, null); },

    // ---- 손
    down: function (p, zoom, type, add) {
      var touch = type === 'touch', m = this.set.mode, k = this.k, h, g; this.land(); if (k.cast) return false; this.hot = null; g = this.grab = {mode: m, p: p, last: p, zoom: zoom, touch: touch, add: !!add || this.set.add, live: null, moved: false, todo: []};
      if (m === 'pull' || m === 'pick') { h = this.find(p, zoom, touch); if (m === 'pick' && this.sel.length && this.held(p) && !(h && !this.has(h))) { g.what = 'move'; g.hit = h; return true; } if (!h) h = this.elsewhere(p, zoom, touch); g.hit = h; if (!h && m === 'pull') { this.grab = null; return false; } if (h) { this.hot = h; g.what = m === 'pull' ? 'pull' : 'move'; if (m === 'pick' && !this.has(h)) { if (!g.add) this.sel = []; this.sel.push({it: h.it, c: h.c, k: h.k}); g.fresh = true; } } else { g.what = 'lasso'; this.path = [p]; } this.k.see(); return true; }
      if (this.state() !== 'ready') { h = this.elsewhere(p, zoom, touch); if (!h) { this.grab = null; return false; } } g.what = m; if (m === 'join') { g.hole = this.holeAt(p, zoom, touch); if (!g.hole) { this.grab = null; return false; } return true; }
      if (m === 'rub') { g.live = this.start(this.book().l, []); g.todo.push(p); this.work(); } if (m === 'cut') { g.live = this.start(this.book().l, []); g.todo.push(p); this.work(); } return true;
    },
    // 움직이는 손은 화면 한 장에 한 번만 셈한다
    drag: function (p, square) { var g = this.grab, self = this; if (!g) return; g.moved = true; g.square = !!square; if (g.what === 'lasso') { this.path.push(p); this.k.see(); return; } g.todo.push(p); if (!g.tick) g.tick = requestAnimationFrame(function () { g.tick = 0; if (self.grab === g) self.work(); }); },
    work: function () { var g = this.grab, l; if (g && g.wanted) { l = g.wanted; g.wanted = null; this.to(l); return; } if (!g || !g.todo.length) return; l = g.todo; g.todo = []; if (g.what === 'pull') this.pull(l[l.length - 1]); else if (g.what === 'move') this.carry(l[l.length - 1]); else if (g.what === 'rub') this.rub(l); else if (g.what === 'cut') this.slice(l); g.last = l[l.length - 1]; },
    up: function (tap) {
      var g = this.grab, v, self = this; if (!g) return; if (g.tick) { cancelAnimationFrame(g.tick); g.tick = 0; } if (!tap || g.what === 'rub' || g.what === 'cut') this.work(); this.grab = null; v = g.live;
      if (g.what === 'lasso') { var l = this.path; this.path = null; if (tap || l.length < 3) { if (!g.add) this.sel = []; } else this.within(l, g.add); this.tell(); this.k.see(); return; }
      if (g.what === 'join') { if (tap && g.hole) this.join([g.hole]); return; }
      if (g.what === 'move' && !v) { if (tap && g.hit && !g.fresh) { if (g.add) this.sel = this.sel.filter(function (s) { return !(s.it === g.hit.it && s.c === g.hit.c && s.k === g.hit.k); }); else this.sel = [{it: g.hit.it, c: g.hit.c, k: g.hit.k}]; } else if (tap && !g.hit && !g.knob) this.sel = []; this.tell(); this.k.see(); return; }
      if (v) { var old = this.k.paths.get(v.id), m = g.what === 'move'; if (m) { if (v.pic) { v.got = g.first.map(function (q) { return self.sentTo(q, g.hold.shift); }); v.at.forEach(function (n, i) { v.l[n] = v.got[i]; }); v.box = R.join(v.box, this.boxes(v.got)); } this.sel = v.got.map(function (q) { return {it: q, c: 0, k: 0}; }); } if (!this.commit(v) && g.what === 'cut' && tap) this.k.say(AB.T('지울 선을 누르거나 문지르세요.')); if (m) this.recollect(old, g.from); } this.hot = null;
    },
    cancel: function () { var g = this.grab; if (!g) return; if (g.tick) cancelAnimationFrame(g.tick); this.grab = null; this.path = null; if (g.live) this.undo(g.live); if (g.from) this.sel = g.from; this.hot = null; this.k.see(); },
    // 저장하거나 다른 일을 하기 전에 하던 것을 굳힌다
    land: function () { if (this.grab) this.up(!this.grab.moved); },

    // ---- 당기기: 잡은 곳에서 멀어질수록 덜 따라온다. 끝을 잡지 않았으면 선의 양 끝은 그대로 있는다.
    pull: function (p) {
      var g = this.grab, w = g.way, h = g.hit; if (!w) {
        var r = this.own(this.book(), [h]), it = r.got[0], m = it.ms[0], z = L.scale(m), reach = Math.max(12 / g.zoom, this.set.range * this.k.unit), l = dense(points(it), z, Math.max(3, reach / 14)), W = world(l, m), s = arcs(W), all = s[s.length - 1], i, at = 0, d = 1e9, v; if (l.length < 2) { l = [l[0], Object.assign({}, l[0])]; W = world(l, m); s = [0, 0]; all = 0; }
        for (i = 0; i < W.length; i++) { v = Math.hypot(W[i].x - g.p.x, W[i].y - g.p.y); if (v < d) { d = v; at = i; } } var a = W[0], b = W[W.length - 1], loop = all > 40 && Math.hypot(a.x - b.x, a.y - b.y) < Math.max(3, h.a.t.r[h.at] * 1.5), end = Math.max((g.touch ? 20 : 11) / g.zoom, Math.min(reach * 0.12, all * 0.08)), head = s[at] < end, tail = all - s[at] < end, up = head || loop ? reach : Math.min(reach, s[at]), down = tail || loop ? reach : Math.min(reach, all - s[at]);
        w = g.way = {it: it, l: l, W: W, inv: M.inv(m), k: s.map(function (x) { var d = x - s[at], n = d < 0 ? shade(-d, up || 1e-6) : shade(d, down || 1e-6); if (loop) n = Math.max(n, shade(all - Math.abs(d), Math.min(reach, all / 2))); return n; })}; if (!d && !up && !down) w.k[at] = 1; w.k[at] = 1; g.live = this.start(r.l, [it]);
      }
      var dx = p.x - g.p.x, dy = p.y - g.p.y; if (g.square) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0; } this.turn(g.live, [shaped(w.it, w.l.map(function (q, i) { var k = w.k[i]; if (!k) return q; var t = M.at(w.inv, w.W[i].x + dx * k, w.W[i].y + dy * k); return Object.assign({}, q, {x: t.x, y: t.y}); }))]); this.hot = null;
    },

    // ---- 고르기
    // 지금도 있는 것만. 되돌리기 뒤에는 없어진 획이 있을 수 있다.
    chosen: function () { var o = this.book(), s, self = this, l; if (!(this.grab && this.grab.live) && o !== this.eyed) { this.eyed = o; if (o && this.mind.has(o)) this.sel = this.mind.get(o).slice(); } if (!this.sel.length) return []; if (!o) { this.sel = []; return []; } if (this.grab && this.grab.live) return this.sel; s = L.scene(o); l = this.sel.filter(function (q) { var a = s.all.find(function (a) { return a.it === q.it && a.c === q.c; }); return a && L.runs(s, a)[q.k]; }); if (l.length !== self.sel.length) self.sel = l; return l; },
    // 되돌리거나 다시 하면 그때 골랐던 것이 다시 골라지게
    recollect: function (old, sel) { var o = this.book(); if (old && sel) this.mind.set(old, sel.slice()); if (o) { this.mind.set(o, this.sel.slice()); this.eyed = o; } },
    has: function (h) { return this.chosen().some(function (s) { return s.it === h.it && s.c === h.c && s.k === h.k; }); },
    // 고른 것들의 길: [길의 모습, 처음, 끝]
    traces: function () { var o = this.grab && this.grab.live ? null : this.book(), v = this.grab && this.grab.live, s = o && L.scene(o); return (v ? v.got.map(function (q) { var t = L.track(q, 0); return [t, 0, t.n - 1]; }) : this.chosen().map(function (q) { var a = s.all.find(function (a) { return a.it === q.it && a.c === q.c; }), r = L.runs(s, a)[q.k]; return [a.t, r[0], r[1]]; })); },
    frame: function () {
      var g = this.grab, b = null, self = this; if (this.set.mode !== 'pick') return null; if (g && g.live && g.hold) return g.hold; if (!this.chosen().length || this.path) return null;
      this.traces().forEach(function (t) { for (var i = t[1]; i <= t[2]; i++) { var r = t[0].r[i]; b = R.join(b, {x0: t[0].x[i] - r, y0: t[0].y[i] - r, x1: t[0].x[i] + r, y1: t[0].y[i] + r}); } }); if (!b) return null; var z = this.zoom || 1, least = (AB.room.touch ? 84 : 52) / z, x = Math.max(7 / z, (least - b.x1 + b.x0) / 2), y = Math.max(7 / z, (least - b.y1 + b.y0) / 2); b = {x0: b.x0 - x, y0: b.y0 - y, x1: b.x1 + x, y1: b.y1 + y}; return {part: {bounds: b}, shift: M.one(), art: this.k.art, move: function (m) { self.want(m); }};
    },
    held: function (p) { var f = this.frame(), b = f && f.part.bounds, q = 4 / (this.grab ? this.grab.zoom : 1); return !!b && p.x > b.x0 - q && p.y > b.y0 - q && p.x < b.x1 + q && p.y < b.y1 + q; },
    // 틀의 손잡이를 잡았다
    knob: function (p, n, zoom) { var f = this.frame(); this.land(); this.grab = {mode: 'pick', what: 'move', p: p, last: p, zoom: zoom, todo: [], live: null, knob: n, hold: f, moved: false}; },
    carry: function (p) { var g = this.grab, x = p.x - g.p.x, y = p.y - g.p.y; if (g.square) { if (Math.abs(x) > Math.abs(y)) y = 0; else x = 0; } if (!g.hold) g.hold = this.frame(); this.to(M.move(x, y)); },
    want: function (m) { var g = this.grab, self = this; if (!g) return; g.wanted = m; g.moved = true; if (!g.tick) g.tick = requestAnimationFrame(function () { g.tick = 0; if (self.grab === g) self.work(); }); },
    to: function (m) { var g = this.grab, self = this, r; if (!g) return; if (!g.live) { if (!g.hold) g.hold = this.frame(); g.from = this.chosen().slice(); r = this.own(this.book(), g.from); g.first = r.got; g.live = r.got.reduce(function (n, q) { return n + L.weigh(q) * q.ms.length; }, 0) > (AB.room.touch ? 900 : 2500) ? this.float(r.l, r.got) : this.start(r.l, r.got); } g.hold.shift = m; g.moved = true; if (g.live.pic) this.fly(g.live, m); else this.turn(g.live, g.first.map(function (q) { return self.sentTo(q, m); })); },
    sentTo: function (q, m) { var o = sent(q, m); return this.set.fat ? o : L.change(o, {size: q.size / L.scale(m)}); },
    // 둘러싼 선들: 절반 넘게 들어오면 고른다
    within: function (l, add) {
      var o = this.book(), s, self = this, b = null; if (!o) return; s = L.scene(o); l.forEach(function (p) { b = R.join(b, {x0: p.x, y0: p.y, x1: p.x, y1: p.y}); }); function inside(x, y) { var c = false, i, j; if (x < b.x0 || x > b.x1 || y < b.y0 || y > b.y1) return false; for (i = 0, j = l.length - 1; i < l.length; j = i++) if (l[i].y > y !== l[j].y > y && x < (l[j].x - l[i].x) * (y - l[i].y) / (l[j].y - l[i].y) + l[i].x) c = !c; return c; }
      if (!add) this.sel = []; s.all.forEach(function (a) { if (!L.meets(a.t.box, R.grow(b, 1))) return; L.runs(s, a).forEach(function (r, k) { var n = 0, all = 0, i, step = Math.max(1, Math.floor((r[1] - r[0]) / 60)); for (i = r[0]; i <= r[1]; i += step) { all++; if (inside(a.t.x[i], a.t.y[i])) n++; } if (n * 2 > all && !self.has({it: a.it, c: a.c, k: k})) self.sel.push({it: a.it, c: a.c, k: k}); }); });
    },
    all: function () { var o = this.book(), self = this, s; this.sel = []; if (!o) return; s = L.scene(o); s.all.forEach(function (a) { L.runs(s, a).forEach(function (_, k) { self.sel.push({it: a.it, c: a.c, k: k}); }); }); this.tell(); this.k.see(); },
    none: function () { this.sel = []; this.tell(); this.k.see(); },
    // 고른 것들을 f대로 바꾼다
    change: function (f, tag) { var l = this.chosen(), pick = l, was = this.book(), r, old, now; if (!l.length) return; if (tag && this.base && this.base.tag === tag && this.base.now.every(function (q, i) { return l[i] && l[i].it === q; })) { r = this.base; } else { r = this.own(this.book(), l); r = this.base = {l: r.l, got: r.got, tag: tag, now: r.got}; } old = r.now; now = r.got.map(f); l = r.l.map(function (q) { var i = r.got.indexOf(q); return i < 0 ? q : now[i]; }); this.sel = now.map(function (q) { return {it: q, c: 0, k: 0}; }); this.swap(l, R.join(this.boxes(old), this.boxes(now)), tag); r.now = now; if (!tag) this.base = null; this.recollect(was, pick); },
    paintSel: function () { var c = this.k.color; this.k.used(c); this.change(function (q) { return L.change(q, {color: c}); }); },
    brushSel: function () { var k = this.k, b = L.brush(k.brush), u = k.unit; this.change(function (q) { return L.change(q, {b: b, size: b.size * u / L.scale(q.ms[0]), opacity: b.opacity, unit: u}); }); },
    // 지금의 몇 배로
    fatten: function (v, first) { if (first) this.turnNo = (this.turnNo || 0) + 1; this.change(function (q) { return L.change(q, {size: q.size * v}); }, 'fat' + this.turnNo); },
    smoothSel: function () { var u = this.k.unit; this.change(function (q) { var m = q.ms[0], z = L.scale(m), l = dense(points(q), z, 5), W = world(l, m), s = arcs(W), h = Math.min(s[s.length - 1] / 6, 34 * u), v = M.inv(m), c = calmed(calmed(W, s, h), s, h / 2); return shaped(q, l.map(function (p, i) { var t = M.at(v, c[i].x, c[i].y); return Object.assign({}, p, {x: t.x, y: t.y}); })); }); },
    remove: function () { var l = this.chosen(), was = this.book(), r; if (!l.length) return; r = this.own(this.book(), l); this.sel = []; this.swap(r.l.filter(function (q) { return r.got.indexOf(q) < 0; }), this.boxes(r.got)); this.recollect(was, l); },
    copy: function () { var l = this.chosen(), was = this.book(), r, n, d = 26 * this.k.unit; if (!l.length) return; r = this.own(this.book(), l); n = r.got.map(function (q) { return sent(q, M.move(d, d)); }); this.swap(r.l.concat(n), R.join(this.boxes(r.got), this.boxes(n))); this.sel = n.map(function (q) { return {it: q, c: 0, k: 0}; }); this.recollect(was, l); this.tell(); this.k.see(); },
    // 고른 선만 새 레이어로
    lift: function () {
      var k = this.k, e = k.engine, l = this.chosen(), r, n, b, s, from = this.id, left; if (!l.length || !k.room()) return; r = this.own(this.book(), l); left = r.l.filter(function (q) { return r.got.indexOf(q) < 0; }); b = k.paths.get(from).off ? e.box() : e.area(this.boxes(r.got)); if (!b) return;
      this.mind.set(this.book(), l.slice()); s = k.step([e.keep(from, b)]); e.replay(e.sheets.get(from), b, k.formsOf(left, b)); e.mark(from, b); k.setLines(from, left, false); n = k.nextTo(AB.newSheet(k.freeName())); e.make(n.id); k.art.sheets.splice(k.index(from) + 1, 0, n); k.setLines(n.id, r.got, false); k.redrawLines(n.id); k.layer = n.id; k.push(s); this.sel = r.got.map(function (q) { return {it: q, c: 0, k: 0}; }); this.recollect(); k.tell('layers'); k.tell('small'); k.see(); this.tell();
    },
    nudge: function (x, y) { this.change(function (q) { return sent(q, M.move(x, y)); }); },

    // ---- 문지르기: 지나간 곳의 선만 굵게 · 가늘게 · 매끈하게
    rub: function (todo) {
      var g = this.grab, v = g.live, k = this.k, e = k.engine, rad = this.set.size * k.unit / 2, how = this.set.rub, self = this, region = null; todo.forEach(function (p) {
        var from = g.last, go = Math.hypot(p.x - from.x, p.y - from.y), many = g.begun ? Math.min(60, Math.max(1, Math.ceil(go * 4 / rad))) : 1, force = g.begun ? go / many / rad : 0.3, s = L.scene(v.book || (v.book = L.book(v.l))), jobs = [], spots = [], j, lx = Math.min(p.x, from.x) - rad, hx = Math.max(p.x, from.x) + rad, ly = Math.min(p.y, from.y) - rad, hy = Math.max(p.y, from.y) + rad; g.begun = true; g.last = p; if (!force) return;
        // 빨리 지나가도 고르게: 지나온 길을 잘게 나누어 머문 만큼 더한다
        for (j = 1; j <= many; j++) spots.push([from.x + (p.x - from.x) * j / many, from.y + (p.y - from.y) * j / many]); function touch(x, y) { var f = 0, k; for (k = 0; k < many; k++) f += shade(Math.hypot(x - spots[k][0], y - spots[k][1]), rad); return f * force; }
        s.all.forEach(function (a) { var b = a.t.box, t = a.t, i; if (hx < b.x0 || lx > b.x1 || hy < b.y0 || ly > b.y1) return; if (L.runs(s, a).some(function (r) { for (i = r[0]; i <= r[1]; i++) if (t.x[i] > lx && t.x[i] < hx && t.y[i] > ly && t.y[i] < hy && touch(t.x[i], t.y[i])) return true; return false; })) jobs.push(a); });
        if (!jobs.length) return; var l = v.l; jobs.forEach(function (a) {
          var it = a.it, c = a.c, at = l.indexOf(it), base = it, n, z, m; if (at < 0) return; if (it.after) base = L.change(it, {ms: it.ms.map(function (m) { return M.mul(m, it.after); }), wrap: null, after: null}); m = base.ms[c]; z = L.scale(m); region = R.join(region, L.form(it, e).box); var put = [], one = base.ms.length > 1 ? L.change(base, {ms: [m]}) : base; if (base.ms.length > 1) put.push(L.change(base, {ms: base.ms.filter(function (_, i) { return i !== c; })}));
          // 잘린 획은 남은 구간만 가진 획으로 바꾼다
          var q = points(one), W; if (!(a.it === it && v.dense && v.dense.has(it))) q = dense(q, z, Math.max(3, rad / 7)); W = world(q, m);
          if (how === 'even') { var S = arcs(W), C = calmed(W, S, Math.min(rad * 0.7, S[S.length - 1] / 3)), I = M.inv(m); q = q.map(function (o, i) { var f = Math.min(1, touch(W[i].x, W[i].y) * 1.6); if (!f) return o; var t = M.at(I, W[i].x + (C[i].x - W[i].x) * f, W[i].y + (C[i].y - W[i].y) * f); return Object.assign({}, o, {x: t.x, y: t.y}); }); }
          else q = q.map(function (o, i) { var f = touch(W[i].x, W[i].y); if (!f) return o; return Object.assign({}, o, {w: clamp(o.w * Math.pow(how === 'thick' ? 1.55 : 0.62, f), 0.03, 14)}); });
          n = shaped(one, q); (v.dense || (v.dense = new WeakSet())).add(n); put.push(n); region = R.join(region, L.form(n, e).box); l = l.slice(0, at).concat(put, l.slice(at + 1));
          // 같은 획의 다른 자리도 고치는 중이면 남은 것을 가리키게
          jobs.forEach(function (b) { if (b !== a && b.it === it && put.length > 1) { b.it = put[0]; if (b.c > c) b.c--; } });
        }); v.l = l; v.book = null;
      }); if (region) self.paint(v, region);
    },

    // ---- 지우기: 누른 선을 다른 선과 만나는 곳까지, 또는 통째로
    // 이 구간에서 다른 선과 만나는 자리들(길의 몇째 점인지)
    meets: function (s, a, r) {
      var key = r[0] + ':' + r[1], m = a.cross || (a.cross = {}), t = a.t, o = []; if (m[key]) return m[key]; function seg(i, u, j) { var ax = t.x[i], ay = t.y[i], bx = t.x[i + 1] - ax, by = t.y[i + 1] - ay, cx = u.x[j], cy = u.y[j], dx = u.x[j + 1] - cx, dy = u.y[j + 1] - cy, d = bx * dy - by * dx, p, q; if (Math.abs(d) < 1e-9) return; p = ((cx - ax) * dy - (cy - ay) * dx) / d; q = ((cx - ax) * by - (cy - ay) * bx) / d; if (p >= 0 && p < 1 && q >= 0 && q < 1) o.push([i + p, Math.max(0, t.r[i] - u.r[j])]); }
      s.all.forEach(function (b) { var u = b.t; if (!L.meets(t.box, u.box)) return; L.runs(s, b).forEach(function (w) { var mine = b === a && w[0] === r[0], i, j, x0, x1, y0, y1; for (i = r[0]; i < r[1]; i++) { x0 = Math.min(t.x[i], t.x[i + 1]); x1 = Math.max(t.x[i], t.x[i + 1]); y0 = Math.min(t.y[i], t.y[i + 1]); y1 = Math.max(t.y[i], t.y[i + 1]); for (j = mine ? i + 3 : w[0]; j < w[1]; j++) { if ((u.x[j] < x0 && u.x[j + 1] < x0) || (u.x[j] > x1 && u.x[j + 1] > x1) || (u.y[j] < y0 && u.y[j + 1] < y0) || (u.y[j] > y1 && u.y[j + 1] > y1)) continue; var n = o.length; seg(i, u, j); if (mine && o.length > n) o.push([j, 0]); } }
        // 끝이 닿기만 한 선
        if (!mine) [w[0], w[1]].forEach(function (e) { var d = 1e9, at = -1, i, v; for (i = r[0]; i <= r[1]; i++) { v = Math.hypot(t.x[i] - u.x[e], t.y[i] - u.y[e]); if (v < d) { d = v; at = i; } } if (d < t.r[at] + Math.max(u.r[e], 1) + 1) o.push([at, 0]); }); }); });
      o.sort(function (a, b) { return a[0] - b[0]; }); return (m[key] = o);
    },
    // 지워질 구간 [처음, 끝]
    span: function (s, h) { var r = h.run, lo = r[0], hi = r[1], t = h.a.t, near = Math.max(2, t.r[h.at] / 3); if (this.set.cut === 'whole') return [lo, hi]; this.meets(s, h.a, r).forEach(function (c) { var back = c[1] / 3; if (c[0] <= h.at - near * 0.2 && c[0] + back > lo) lo = Math.min(h.at, c[0] + back); if (c[0] > h.at + near * 0.2 && c[0] - back < hi) hi = Math.max(h.at, c[0] - back); }); return [lo, hi]; },
    slice: function (todo) {
      var g = this.grab, v = g.live, e = this.k.engine, self = this, region = null; todo.forEach(function (p) { var n = Math.max(1, Math.ceil(Math.hypot(p.x - g.last.x, p.y - g.last.y) * g.zoom / 5)), i, x; for (i = 1; i <= n; i++) { x = {x: g.last.x + (p.x - g.last.x) * i / n, y: g.last.y + (p.y - g.last.y) * i / n}; var b = v.book || (v.book = L.book(v.l)), h = self.near(b, x, (g.touch ? 14 : 7) / g.zoom); if (!h) continue; region = R.join(region, L.form(h.it, e).box); v.l = self.without(b, h); v.book = null; } g.last = p; }); if (region) this.paint(v, region);
    },
    // 고른 구간만 뺀 목록. 남은 조각은 똑같은 모습으로 남는다.
    without: function (o, h) {
      var s = L.scene(o), w = this.span(s, h), it = h.it, a = h.a, at = o.l.indexOf(it), t = a.t, put = [], n = it.p.length / N, lo = it.cut ? it.cut[0] : 0, hi = it.cut ? it.cut[1] : n, rs = L.runs(s, a), base = it; function time(i) { var j = Math.floor(i); return j + 1 < t.n ? t.t[j] + (t.t[j + 1] - t.t[j]) * (i - j) : t.t[t.n - 1]; }
      if (it.ms.length > 1) { base = it.after ? L.change(it, {ms: it.ms.map(function (m) { return M.mul(m, it.after); }), wrap: null, after: null}) : it; put.push(L.change(base, {ms: base.ms.filter(function (_, i) { return i !== h.c; })})); base = L.change(base, {ms: [base.ms[h.c]]}); } var k = h.k, c0 = w[0] <= h.run[0] + 0.01 ? (k ? (t.t[rs[k - 1][1]] + t.t[h.run[0]]) / 2 : lo) : time(w[0]), c1 = w[1] >= h.run[1] - 0.01 ? (k + 1 < rs.length ? (t.t[h.run[1]] + t.t[rs[k + 1][0]]) / 2 : hi) : time(w[1]);
      if (c0 > lo + 1e-4) put.push(L.change(base, {cut: [lo, c0]})); if (c1 < hi - 1e-4) put.push(L.change(base, {cut: [c1, hi]})); return o.l.slice(0, at).concat(put, o.l.slice(at + 1));
    },

    // ---- 잇기: 끊어진 끝과 그 가까이의 끝이나 선
    gaps: function (o) {
      o = o || this.book(); var reach = this.set.gap * this.k.unit, s, ends = [], out = []; if (!o) return []; if (this.holes && this.holes.o === o && this.holes.reach === reach) return this.holes.l; s = L.scene(o); var W = this.k.engine.w, H = this.k.engine.h;
      s.all.forEach(function (a) { var t = a.t; L.runs(s, a).forEach(function (r, k) { var long = 0, i; for (i = r[0] + 1; i <= r[1]; i++) long += Math.hypot(t.x[i] - t.x[i - 1], t.y[i] - t.y[i - 1]); if (long < 4) return; [0, 1].forEach(function (side) { var at = side ? r[1] : r[0], step = side ? -1 : 1, i = at, d = 0, want = Math.min(long / 2, Math.max(8, t.r[at] * 3)), mid = 0, n = 0, j, fat; while (i + step >= r[0] && i + step <= r[1] && d < want) { d += Math.hypot(t.x[i + step] - t.x[i], t.y[i + step] - t.y[i]); i += step; } for (j = Math.round(r[0] + (r[1] - r[0]) * 0.2); j <= r[0] + (r[1] - r[0]) * 0.8; j++) { mid += t.r[j]; n++; } mid = n ? mid / n : t.r[at]; fat = at; d = 0; while (t.r[fat] < mid * 0.75 && d < mid * 6 && d < long / 3 && fat + step >= r[0] && fat + step <= r[1]) { d += Math.hypot(t.x[fat + step] - t.x[fat], t.y[fat + step] - t.y[fat]); fat += step; } if (t.x[at] < 1 || t.y[at] < 1 || t.x[at] > W - 1 || t.y[at] > H - 1) return; var dx = t.x[at] - t.x[i], dy = t.y[at] - t.y[i], q = Math.hypot(dx, dy) || 1; ends.push({a: a, t: t, r: r, k: k, at: at, in_: fat, x: t.x[at], y: t.y[at], dx: dx / q, dy: dy / q, long: long, side: side}); }); }); });
      // 이미 다른 선에 닿아 있는 끝은 뺀다
      ends.forEach(function (e) { e.best = null; s.all.forEach(function (b) { var u = b.t, x = b.t.box, g = reach + 2; if (e.shut || e.x < x.x0 - g || e.y < x.y0 - g || e.x > x.x1 + g || e.y > x.y1 + g) return; L.runs(s, b).forEach(function (w) { var mine = b === e.a && w[0] === e.r[0], d = 1e9, at = -1, i, v, from = e.at; for (i = w[0]; i <= w[1]; i++) { v = Math.hypot(u.x[i] - e.x, u.y[i] - e.y); if (mine && Math.abs(i - from) * 3 < reach * 2.2 + e.t.r[e.in_] * 3) continue; if (v < d) { d = v; at = i; } } if (at < 0) return; if (d < u.r[at] + Math.min(e.t.r[e.at], 2) + 0.7) { e.shut = true; return; } d -= u.r[at]; if (d > reach || e.long < reach * 1.6) return; var vx = u.x[at] - e.x, vy = u.y[at] - e.y, q = Math.hypot(vx, vy) || 1, c = (vx * e.dx + vy * e.dy) / q; if (c < 0.55 && d > reach * 0.25) return; var score = d * (2.1 - c); if (!e.best || score < e.best.score) e.best = {score: score, t: u, at: at, d: d}; }); }); });
      var free = ends.filter(function (e) { return !e.shut; }), pairs = []; free.forEach(function (a, i) { for (var j = i + 1; j < free.length; j++) { var b = free[j], vx = b.x - a.x, vy = b.y - a.y, d = Math.hypot(vx, vy); if (d > reach + a.t.r[a.in_] || (a.a === b.a && a.k === b.k && a.long < reach * 2.5)) continue; var q = d || 1, c = (vx * a.dx + vy * a.dy) / q, e = -(vx * b.dx + vy * b.dy) / q; if (d > reach * 0.25 && (c < 0.1 || e < 0.1)) continue; pairs.push({a: a, b: b, score: d * (3 - c - e) * 0.5}); } });
      pairs.sort(function (a, b) { return a.score - b.score; }); pairs.forEach(function (p) { if (p.a.done || p.b.done) return; if ((p.a.best && p.a.best.score < p.score * 0.45) || (p.b.best && p.b.best.score < p.score * 0.45)) return; p.a.done = p.b.done = true; out.push({a: p.a, b: p.b, x: (p.a.x + p.b.x) / 2, y: (p.a.y + p.b.y) / 2}); });
      free.forEach(function (e) { if (e.done || !e.best) return; out.push({a: e, to: e.best, x: (e.x + e.best.t.x[e.best.at]) / 2, y: (e.y + e.best.t.y[e.best.at]) / 2}); }); this.holes = {o: o, reach: reach, l: out}; return out;
    },
    holeAt: function (p, zoom, touch) { var best = null, d = (touch ? 30 : 18) / zoom; this.gaps().forEach(function (h) { var v = Math.min(Math.hypot(h.x - p.x, h.y - p.y), Math.hypot(h.a.x - p.x, h.a.y - p.y)); if (v < d) { d = v; best = h; } }); return best; },
    // 두 끝의 굵기와 방향을 이어받는 짧은 획
    bridge: function (h) {
      var a = h.a, t = a.t, it = a.a.it, i = a.in_, u = h.b ? h.b.t : h.to.t, j = h.b ? h.b.in_ : h.to.at, x0 = t.x[i], y0 = t.y[i], x1 = u.x[j], y1 = u.y[j], d = Math.hypot(x1 - x0, y1 - y0), ex = h.b ? -h.b.dx : (x1 - x0) / (d || 1), ey = h.b ? -h.b.dy : (y1 - y0) / (d || 1), n = Math.max(3, Math.ceil(d / 3)), l = [], k, r0 = t.r[i], r1 = h.b ? u.r[j] : Math.min(r0, u.r[j]), q = mix(points(L.change(it, {cut: null})), t.t[i]), b = it.b, size = it.size * L.scale(it.ms[a.a.c]) * (it.after ? L.scale(it.after) : 1), base = Math.max(0.2, size * (1 - b.sizeBy + b.sizeBy * (0.08 + 0.92 * clamp(q.force, 0, 1))) / 2); if (!isFinite(d)) return null;
      for (k = 0; k <= n; k++) { var v = k / n, v2 = v * v, v3 = v2 * v, A = 2 * v3 - 3 * v2 + 1, B = v3 - 2 * v2 + v, C = -2 * v3 + 3 * v2, D = v3 - v2; l.push({x: A * x0 + B * a.dx * d + C * x1 + D * ex * d, y: A * y0 + B * a.dy * d + C * y1 + D * ey * d, force: q.force, lean: q.lean, roll: q.roll, w: clamp((r0 + (r1 - r0) * v) / base, 0.03, 14)}); }
      return fresh(l, b, size, it.color, (Math.random() * 4294967295) >>> 0, it.unit, it.opacity);
    },
    join: function (l) { var o = this.book(), n = l.map(this.bridge, this).filter(Boolean); if (!o || !n.length) return 0; this.swap(o.l.concat(n), this.boxes(n)); return n.length; },
    // 이으면 새로 닿는 끝이 생길 수 있어 몇 번 더 본다
    joinAll: function () { var o = this.book(), all = [], i, l, n; if (!o) return 0; for (i = 0; i < 4; i++) { l = this.gaps(L.book(o.l.concat(all))).map(this.bridge, this).filter(Boolean); if (!l.length) break; all = all.concat(l); } this.holes = null; n = all.length; if (n) this.swap(o.l.concat(all), this.boxes(all)); this.k.say(n ? AB.T('끊긴 곳을 이었습니다.') + ' (' + n + ')' : AB.T('이 거리 안에는 끊긴 곳이 없습니다. 거리를 늘려 보세요.')); return n; },

    // ---- 그림에서 선 찾기: 적힌 선이 없는 그림(예전 그림, 사진, 스캔)에서 선을 찾아 새 레이어에 그린다
    seek: function () {
      var self = this, k = this.k, e = k.engine, u = k.unit, s = k.sheet, id = s.id; if (this.seeking) return Promise.resolve(0); if (!k.room()) return Promise.resolve(0); this.seeking = true; this.tell(); var size = Math.min(e.w, e.h);
      return AB.pour({job: 'trace', d: e.gear.read(e.see(id), e.box()), w: e.w, h: e.h, fine: 0.5, least: Math.max(5, size / 190), most: Math.max(9, 30 * u)}).then(function (a) {
        self.seeking = false; if (k.closed || k.engine !== e || k.index(id) < 0) return 0; var b = L.brush(Object.assign(AB.copyBrush(AB.brush('Fine liner')), {spacing: 0.05, sizeBy: 0, smooth: 0})), l = [], n; if (a.m) { n = L.area(a.m, e.w, e.h, false, a.r); n.color = a.c; l.push(n); }
        a.lines.forEach(function (q, i) { var p = q.p, n = p.length / 3, r = [], j, o = [], size; for (j = 0; j < n; j++) r.push(p[j * 3 + 2] + 0.45); size = Math.max(0.8, r.slice().sort(function (a, b) { return a - b; })[n >> 1] * 2); for (j = 0; j < n; j++) o.push({x: p[j * 3], y: p[j * 3 + 1], force: 0.5, lean: 0, roll: 0, w: clamp(r[j] * 2 / size, 0.05, 14)}); l.push(fresh(o, b, size, q.c, i + 1, u)); });
        if (!a.lines.length) { self.tell(); k.say(AB.T('선을 찾지 못했습니다. 선이 또렷한 레이어를 골라 주세요.')); return 0; } k.settle(true); var step = k.step(), at = k.index(id), t = AB.newSheet(AB.T('찾은 선')); k.layer = id; k.nextTo(t); e.make(t.id); k.art.sheets.splice(at + 1, 0, t); k.art.sheets[at].shown = false; k.setLines(t.id, l, false); k.redrawLines(t.id); k.layer = t.id; k.push(step); k.tell('layers'); k.tell('small', t.id); e.touch(e.box()); k.see(); self.tell(); k.say(AB.T('찾은 선을 새 레이어에 그렸습니다. 원래 레이어는 숨겨 두었습니다.')); return a.lines.length;
      }, function (x) { console.error(x); self.seeking = false; self.tell(); return 0; });
    },

    // ---- 화면
    hover: function (p, zoom) { var m = this.set.mode, h = null; if (!p || this.grab) { this.hot = null; return; } this.zoom = zoom; if (m === 'pull' || m === 'pick' || m === 'cut') h = this.find(p, zoom, false); if (m === 'join') { h = this.holeAt(p, zoom, false); } this.hot = h; },
    pointer: function () { var m = this.set.mode, h = this.hot; return m === 'rub' ? 'none' : m === 'pull' ? h ? 'grab' : 'default' : m === 'pick' ? h ? 'pointer' : 'crosshair' : m === 'join' ? h ? 'pointer' : 'default' : 'crosshair'; },
    draw: function (g, view) {
      var self = this, p = view.place, m = this.set.mode, u = this.k.unit, o = this.book(), h = this.hot, G = this.grab; function trace(t, a, b) { var i, n = Math.max(1, Math.floor(1.5 / view.zoom())); g.save(); g.transform(p[0], p[1], p[2], p[3], p[4], p[5]); g.beginPath(); g.moveTo(t.x[a], t.y[a]); for (i = a + n; i < b; i += n) g.lineTo(t.x[i], t.y[i]); g.lineTo(t.x[b] + 0.01, t.y[b]); g.restore(); }
      function glow(t, a, b, c, w) { a = clamp(Math.round(a), 0, t.n - 1); b = clamp(Math.round(b), 0, t.n - 1); trace(t, a, b); g.lineCap = g.lineJoin = 'round'; g.strokeStyle = 'rgba(255,255,255,.9)'; g.lineWidth = w + 2.4; g.stroke(); g.strokeStyle = c; g.lineWidth = w; g.stroke(); g.lineCap = 'butt'; g.lineJoin = 'miter'; }
      function glowAll(l) { if (!l.length) return; var step = Math.max(1, Math.floor((l.length > 200 ? 4 : 1.5) / view.zoom())); g.save(); g.transform(p[0], p[1], p[2], p[3], p[4], p[5]); g.beginPath(); l.forEach(function (q) { var t = q[0], i; if (!t.n) return; g.moveTo(t.x[q[1]], t.y[q[1]]); for (i = q[1] + step; i < q[2]; i += step) g.lineTo(t.x[i], t.y[i]); g.lineTo(t.x[q[2]] + 0.01, t.y[q[2]]); }); g.restore(); g.lineCap = g.lineJoin = 'round'; if (l.length < 200) { g.strokeStyle = 'rgba(255,255,255,.9)'; g.lineWidth = 4.2; g.stroke(); } g.strokeStyle = '#0b8f86'; g.lineWidth = 1.8; g.stroke(); g.lineCap = 'butt'; g.lineJoin = 'miter'; }
      function dot(x, y, r, fill, edge) { var s = view.screen(x, y); g.beginPath(); g.arc(s.x, s.y, r, 0, 7); g.fillStyle = fill; g.fill(); g.lineWidth = 2; g.strokeStyle = edge; g.stroke(); }
      if (m === 'pick' && !(G && G.live && G.live.pic)) glowAll(this.traces());
      if (m === 'join' && o && !G) { this.gaps().forEach(function (q) { var a = view.screen(q.a.x, q.a.y), t = q.b ? {x: q.b.x, y: q.b.y} : {x: q.to.t.x[q.to.at], y: q.to.t.y[q.to.at]}, b = view.screen(t.x, t.y), c = view.screen(q.x, q.y), on = h === q, r = Math.max(9, Math.hypot(a.x - b.x, a.y - b.y) / 2 + 5); g.beginPath(); g.moveTo(a.x, a.y); g.lineTo(b.x, b.y); g.setLineDash([3, 3]); g.strokeStyle = '#db2777'; g.lineWidth = 1.6; g.stroke(); g.setLineDash([]); g.beginPath(); g.arc(c.x, c.y, r, 0, 7); g.fillStyle = on ? 'rgba(219,39,119,.28)' : 'rgba(219,39,119,.1)'; g.fill(); g.strokeStyle = '#fff'; g.lineWidth = 3.4; g.stroke(); g.strokeStyle = '#db2777'; g.lineWidth = on ? 2.4 : 1.6; g.stroke(); }); return; }
      if (G && G.live && m === 'pull') { var t2 = L.track(G.live.got[0], 0); if (t2.n) { trace(t2, 0, t2.n - 1); g.strokeStyle = 'rgba(11,143,134,.75)'; g.lineWidth = 1.2; g.stroke(); } return; }
      if (m === 'rub') { var v = view.hover || (G && G.touch ? view.screen(G.last.x, G.last.y) : null); if (v) [['rgba(255,255,255,.9)', 2.6], ['#0b8f86', 1.3]].forEach(function (s) { g.beginPath(); g.arc(v.x, v.y, self.set.size * u * view.zoom() / 2, 0, 7); g.strokeStyle = s[0]; g.lineWidth = s[1]; g.stroke(); }); return; }
      if (!h || !h.a || !o || (G && m !== 'pull')) return; var t = h.a.t, r = h.run, i, d, far = this.set.range * u; if (m === 'cut') { var w = this.span(L.scene(o), h); glow(t, w[0], w[1], '#dc2626', 2.6); return; } if (m === 'pick') { if (!this.has(h)) glow(t, r[0], r[1], 'rgba(11,143,134,.65)', 1.4); return; }
      // 당기기: 따라 움직일 구간을 굵게
      var a = h.at, b = h.at; for (i = h.at, d = 0; i > r[0] && d < far; i--) d += Math.hypot(t.x[i] - t.x[i - 1], t.y[i] - t.y[i - 1]); a = i; for (i = h.at, d = 0; i < r[1] && d < far; i++) d += Math.hypot(t.x[i + 1] - t.x[i], t.y[i + 1] - t.y[i]); b = i; glow(t, r[0], r[1], 'rgba(11,143,134,.5)', 1); glow(t, a, b, '#0b8f86', 2.2); dot(t.x[r[0]], t.y[r[0]], 3.4, '#fff', '#0b8f86'); dot(t.x[r[1]], t.y[r[1]], 3.4, '#fff', '#0b8f86'); dot(t.x[h.at], t.y[h.at], 5.4, '#0b8f86', '#fff');
    }
  };
  AB.Liner = Liner; AB.freshLine = fresh;
  AB.Easel.prototype.lining = function () { return this.liner || (this.liner = new Liner(this)); };
})();
