/* ABCHICKEND DRAWING 웹판 - 말풍선 · 효과음을 놓고 고치는 손과 옆 칸.
   끄는 동안에는 고르고 있는 것만 화면 위에 따로 그리고, 손을 떼면 레이어에 내려놓는다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, M = AB.M, h = AB.h, T = AB.T;
  function body(x) { return x.words || x.form; }
  function plain(s) { return s.shown && (s.words || (s.form && s.form.kind !== 'comic' && AB.canSay(s.form.kind) && s.form.kind !== 'heart' && s.form.kind !== 'cloud')); }
  function clamp(v, a, b) { return Math.min(b, Math.max(a, v)); }

  // ================================================================ 손
  function Talker(easel) { this.k = easel; this.on = null; this.over = null; this.grab = null; this.held = null; this.lines = null; this.tab = AB.keep.get('comicTab', 'talk'); }
  Talker.prototype = {
    form: function () { var f = this.k.sheet.form; return f && f.kind === 'comic' ? f : null; },
    item: function () { var f = this.form(), on = this.on; return f && on ? f.list.find(function (x) { return x.id === on; }) || null : null; },
    kind: function () { var x = this.item(); return !x ? '' : x.words ? 'sound' : x.form.kind === 'mark' ? 'mark' : 'talk'; },
    enter: function () { var k = this.k, l = k.art.sheets, i; this.on = this.over = this.grab = null; if (!this.form()) for (i = l.length - 1; i >= 0; i--) if (AB.seen(k.art, l[i]) && l[i].form && l[i].form.kind === 'comic') { k.layer = l[i].id; k.tell('layers'); break; } },
    choose: function (id, sheet) { var k = this.k; this.land(); if (sheet && sheet !== k.layer) { k.settle(true); k.layer = sheet; k.tell('layers'); } this.on = id; this.over = null; k.tell('comic'); k.see(); },
    show: function (tab) { this.tab = tab; AB.keep.set('comicTab', tab); this.choose(null); },

    // ---- 들었다 놓기. 드는 순간의 레이어를 되돌리기에 쓴다.
    lift: function () { var k = this.k, x = this.item(); if (this.held || !x) return; k.still(); this.held = {id: x.id, step: k.step([k.engine.keep(k.layer)]), was: JSON.stringify(body(x))}; AB.held = x.id; k.redraw(k.sheet); },
    land: function (keep) {
      var o = this.held, k = this.k, x; clearTimeout(this.resting); if (!o) return; this.held = null; this.lines = null; AB.held = null; x = this.item(); if (keep !== false && x && JSON.stringify(body(x)) === o.was) keep = false;
      if (keep === false) { if (x) { if (x.words) x.words = JSON.parse(o.was); else x.form = JSON.parse(o.was); } k.forget(o.step); } else k.push(o.step); k.redraw(k.sheet); k.tell('small', k.layer); k.tell('comic');
    },
    // 칸의 밀대와 글자 입력. last면 바로 내려놓고, 아니면 잠깐 쉬었을 때 내려놓는다.
    edit: function (f, last) { var x = this.item(), self = this; if (!x) return; this.lift(); f(body(x), x); if (x.form) AB.fitSay(x.form, this.k.unit); clearTimeout(this.resting); if (last) { this.land(); return; } this.resting = setTimeout(function () { if (!self.grab) self.land(); }, 900); this.k.see(); },
    // 글꼴을 받은 뒤에 다시 그린다
    font: function (id, f) { var self = this, k = this.k; return AB.loadFont(id).then(function () { if (k.closed) return; if (f) f(); else if (self.form()) { if (!self.held) k.redraw(k.sheet); k.see(); } }); },

    // ---- 넣기 · 복제 · 순서 · 지우기
    spot: function (p) { var f = this.form(), k = this.k, d = 46 * k.unit, m = 80 * k.unit, W = k.art.width, H = k.art.height, x = clamp(p.x, Math.min(m, W / 2), Math.max(W - m, W / 2)), y = clamp(p.y, Math.min(m, H / 2), Math.max(H - m, H / 2)), n = 0; function busy(t) { var q = body(t).place; return Math.abs(q[4] - (x - W / 2)) < d / 2 && Math.abs(q[5] - (y - H / 2)) < d / 2; } while (f && n++ < 40 && f.list.some(busy)) { x += d; y += d; if (x > W - m || y > H - m) { x = Math.max(m, x - d * 6); y = Math.max(m, y - d * 5); } } return [1, 0, 0, 1, x - W / 2, y - H / 2]; },
    // 놓을 레이어: 지금 것이 위 그림에 가려 있으면 가리지 않은 말풍선 레이어로 옮기고, 그것도 없으면 맨 위에 새로 만든다
    home: function (x) { var k = this.k, l = k.art.sheets, i; if (!this.form()) return null; if (!this.covered(k.index(k.layer), x)) return this.form(); for (i = l.length - 1; i > k.index(k.layer); i--) if (AB.seen(k.art, l[i]) && l[i].form && l[i].form.kind === 'comic' && !this.covered(i, x)) { k.layer = l[i].id; k.tell('layers'); return l[i].form; } return null; },
    covered: function (n, x) {
      var k = this.k, W = k.art.width, H = k.art.height, l = k.art.sheets, t = body(x), b = AB.thingBox(x, k.unit), r = Math.max(b[0], b[1]) * M.zoom(t.place) / 2, X = t.place[4] + W / 2, Y = t.place[5] + H / 2, a = {x0: Math.max(0, Math.floor(X - r)), y0: Math.max(0, Math.floor(Y - r)), x1: Math.min(W, Math.ceil(X + r)), y1: Math.min(H, Math.ceil(Y + r))}, i, j, d, c; if (a.x1 <= a.x0 || a.y1 <= a.y0) return false;
      for (i = n + 1; i < l.length; i++) { if (!AB.seen(k.art, l[i]) || l[i].opacity < 0.5 || l[i].blend || (l[i].form && (l[i].form.kind === 'comic' || l[i].form.kind === 'cuts'))) continue; d = k.gear.read(k.engine.sheets.get(l[i].id), a); for (j = 3, c = 0; j < d.length; j += 28) if (d[j] > 128) c++; if (c * 28 > d.length * 0.12) return true; } return false;
    },
    add: function (x, p) {
      var k = this.k, l = k.art.sheets, t = body(x), self = this, font = x.words ? x.words.font : x.form.say && x.form.say.font, f; this.land(); k.settle(true); k.still(); if (!this.form()) this.enter(); t.place = this.spot(p || {x: k.art.width / 2, y: k.art.height / 2}); f = this.home(x);
      if (f) { if (f.list.length >= 200) { k.say(T('한 레이어에는 200개까지 넣을 수 있습니다.')); return false; } k.push(k.step([k.engine.keep(k.layer)])); k.sheet.shown = true; f.list.push(x); k.redraw(k.sheet); k.later(); k.tell('small', k.layer); }
      else { var back = k.layer; f = AB.newComic(k.art, k.unit); f.list.push(x); k.layer = l[l.length - 1].id; if (!k.addThing('form', f, T('말풍선 · 효과음'))) { k.layer = back; return false; } }
      this.on = x.id; if (font) this.font(font); k.tell('comic'); k.see(); return true;
    },
    // 목록을 바꾸는 일은 그 자리에서 한 번에
    list: function (f) { var k = this.k, l; this.land(); l = this.form(); if (!l) return; k.push(k.step([k.engine.keep(k.layer)])); f(l.list); k.redraw(k.sheet); k.later(); k.tell('small', k.layer); k.tell('comic'); k.see(); },
    copy: function () { var x = this.item(), self = this, n; if (!x) return; if (this.form().list.length >= 200) { this.k.say(T('한 레이어에는 200개까지 넣을 수 있습니다.')); return; } this.land(); n = JSON.parse(JSON.stringify(x)); n.id = AB.uid(); this.list(function (l) { var d = 60 * self.k.unit; body(n).place = M.mul(body(n).place, M.move(d, d)); l.splice(l.indexOf(x) + 1, 0, n); self.on = n.id; }); },
    remove: function () { var x = this.item(), self = this; if (!x) return; this.list(function (l) { l.splice(l.indexOf(x), 1); self.on = null; }); },
    can: function (d) { var x = this.item(), l = x && this.form().list, i = x ? l.indexOf(x) : -1; return !!x && i + d >= 0 && i + d < l.length; },
    order: function (d) { var x = this.item(); if (!this.can(d)) return; this.list(function (l) { var i = l.indexOf(x); l.splice(i, 1); l.splice(i + d, 0, x); }); },
    nudge: function (dx, dy) { this.edit(function (t) { t.place = M.mul(t.place, M.move(dx, dy)); }); },
    // 이것만 따로 레이어로: 하나만 움직이거나 겹치는 순서를 달리할 때
    part: function () { var k = this.k, x, f = this.form(), n; this.land(); x = this.item(); if (!x || f.list.length < 2 || !k.room()) return; var s = k.step([k.engine.keep(k.layer)]), i = k.index(k.layer), g = AB.newComic(k.art, k.unit); f.list.splice(f.list.indexOf(x), 1); g.list.push(x); n = AB.newSheet(T('말풍선 · 효과음')); if (k.sheet.folder) n.folder = k.sheet.folder; n.form = g; k.engine.make(n.id); k.art.sheets.splice(i + 1, 0, n); k.redraw(k.sheet); k.tell('small', k.layer); k.layer = n.id; k.redraw(n); k.push(s); k.tell('layers'); k.tell('small', n.id); k.tell('comic'); k.see(); },
    // 따로 있던 글자 레이어나 말풍선 도형을 이 손으로 고칠 수 있게 바꾼다. 레이어의 자리는 그대로다.
    take: function (s) { var k = this.k, x = {id: AB.uid()}, f = AB.newComic(k.art, k.unit); this.land(); k.settle(true); k.layer = s.id; k.push(k.step([k.engine.keep(s.id)])); if (s.words) { x.words = s.words; delete s.words; } else { x.form = s.form; if (!x.form.say) { x.form.say = AB.newSay(); x.form.fit = false; } } body(x).place = M.mul(body(x).place, M.move(-k.art.width / 2, -k.art.height / 2)); f.list.push(x); s.form = f; k.redraw(s); this.on = x.id; k.later(); k.tell('small', s.id); k.tell('layers'); k.tell('comic'); k.see(); return x; },

    // ---- 무엇을 눌렀나
    // 2: 칠해진 곳, 1: 네모 안, 0: 밖. r은 너그러움(종이의 점)
    touch: function (x, p, r) {
      var t = body(x), u = this.k.unit, i = M.inv(t.place), q = M.at(i, p.x, p.y), c = AB.thingCanvas(x, u), m = c.mask, k, a, b, X, Y, R, y; r *= M.zoom(i);
      if (!m) { k = Math.min(1, 110 / Math.max(c.width, c.height)); a = document.createElement('canvas'); a.width = Math.max(1, Math.round(c.width * k)); a.height = Math.max(1, Math.round(c.height * k)); b = a.getContext('2d', {willReadFrequently: true}); b.imageSmoothingQuality = 'high'; b.drawImage(c, 0, 0, a.width, a.height); m = c.mask = {w: a.width, h: a.height, k: k, d: b.getImageData(0, 0, a.width, a.height).data}; }
      k = c.zoom * m.k; X = q.x * k + m.w / 2; Y = q.y * k + m.h / 2; R = clamp(Math.round(r * k), 0, 14); for (y = Math.max(0, Math.floor(Y) - R); y <= Math.min(m.h - 1, Math.floor(Y) + R); y++) for (a = Math.max(0, Math.floor(X) - R); a <= Math.min(m.w - 1, Math.floor(X) + R); a++) if (m.d[(y * m.w + a) * 4 + 3] > 40) return 2;
      b = AB.thingBox(x, u); return Math.abs(q.x) <= b[0] / 2 + r && Math.abs(q.y) <= b[1] / 2 + r ? 1 : 0;
    },
    find: function (p, r) {
      var l = this.k.art.sheets, i, j, s, f, v, loose = null, on = this.item(), W = this.k.art.width, H = this.k.art.height, q = {x: p.x - W / 2, y: p.y - H / 2};
      if (on && this.k.sheet.shown && this.touch(on, q, r)) loose = {item: on, sheet: this.k.sheet};
      for (i = l.length - 1; i >= 0; i--) { s = l[i]; f = s.form; if (!s.shown || !f || f.kind !== 'comic') continue; for (j = f.list.length - 1; j >= 0; j--) { v = this.touch(f.list[j], q, r); if (v === 2) return {item: f.list[j], sheet: s}; if (v && !loose) loose = {item: f.list[j], sheet: s}; } } return loose;
    },
    // 따로 있는 글자 · 말풍선 레이어. talk면 말풍선만 찾는다.
    old: function (p, r, talk) { var l = this.k.art.sheets, i, s, x; for (i = l.length - 1; i >= 0; i--) { s = l[i]; if (!plain(s) || (talk && s.words)) continue; x = s.words ? {words: s.words} : {form: s.form}; if (this.touch(x, p, r)) return s; } return null; },

    // ---- 틀과 손잡이 (화면의 점)
    frame: function (at) {
      var x = this.item(); if (!x) return null; var k = this.k, t = body(x), b = AB.thingBox(x, k.unit), W = k.art.width / 2, H = k.art.height / 2, l = [], z, a, d; function s(u, v) { var q = M.at(t.place, u, v); return at(q.x + W, q.y + H); } z = s(0, 0);
      [[-1, -1], [1, -1], [1, 1], [-1, 1]].forEach(function (c) { var q = s(c[0] * b[0] / 2, c[1] * b[1] / 2), n = Math.hypot(q.x - z.x, q.y - z.y) || 1; l.push({t: 'size', sx: c[0], sy: c[1], x: q.x + (q.x - z.x) / n * 7, y: q.y + (q.y - z.y) / n * 7}); });
      a = {x: (l[0].x + l[1].x) / 2, y: (l[0].y + l[1].y) / 2}; d = Math.hypot(a.x - z.x, a.y - z.y) || 1; l.push({t: 'turn', x: a.x + (a.x - z.x) / d * 28, y: a.y + (a.y - z.y) / d * 28, ax: a.x, ay: a.y});
      if (x.form && AB.forms[t.kind].tail) { var f = t, q; if (t.notail) { f = Object.assign({}, t, {notail: false, reach: 0.02}); } q = AB.tailTip(f, k.unit); if (q) { a = s(q.x, q.y); d = Math.hypot(a.x - z.x, a.y - z.y) || 1; l.push({t: 'tail', off: t.notail, x: a.x + (a.x - z.x) / d * 4, y: a.y + (a.y - z.y) / d * 4}); } }
      l.short = Math.min(Math.hypot(l[0].x - l[1].x, l[0].y - l[1].y), Math.hypot(l[0].x - l[3].x, l[0].y - l[3].y)); return l;
    },
    knob: function (s, at, r) { var l = this.frame(at), best = null, d; if (!l) return null; r = Math.min(r, 9 + l.short * 0.24); d = r; l.slice().reverse().forEach(function (q) { var n = Math.hypot(q.x - s.x, q.y - s.y); if (n < d) { d = n; best = q; } }); return best; },

    // ---- 누르고 끌기. p는 종이의 점, s는 화면의 점, z는 배율. 빈 곳이면 false.
    down: function (p, z, type, s, at) {
      var x = this.item(), touch = type === 'touch', g, o; this.lines = null; g = x && this.k.sheet.shown ? this.knob(s, at, touch ? 25 : 12) : null; if (g) { this.grab = {t: g.t, knob: g, p: p, z: z, id: x.id, sheet: this.k.layer, same: true}; return true; }
      o = this.find(p, (touch ? 8 : 3) / z); if (!o) return false; this.grab = {t: 'move', p: p, z: z, id: o.item.id, sheet: o.sheet.id, same: !!x && x.id === o.item.id && o.sheet.id === this.k.layer}; return true;
    },
    drag: function (p, shift) {
      var g = this.grab, k = this.k, u = k.unit, W = k.art.width / 2, H = k.art.height / 2, x, t, o; if (!g) return; if (!g.o) { if (!g.same) this.choose(g.id, g.sheet); x = this.item(); if (!x) { this.grab = null; return; } this.land(); this.lift(); g.o = JSON.parse(JSON.stringify(body(x))); g.box = AB.thingBox(x, u); } x = this.item(); if (!x || !this.held) return; t = body(x); o = g.o; this.lines = null;
      var i = M.inv(o.place), q = M.at(i, p.x - W, p.y - H), q0 = M.at(i, g.p.x - W, g.p.y - H);
      if (g.t === 'move') { var dx = p.x - g.p.x, dy = p.y - g.p.y, cx = o.place[4], cy = o.place[5], n = 6 / g.z, l = []; if (shift) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0; } if (Math.abs(cx + dx) < n) { dx = -cx; l.push([W, 0, W, H * 2]); } if (Math.abs(cy + dy) < n) { dy = -cy; l.push([0, H, W * 2, H]); } t.place = M.mul(o.place, M.move(dx, dy)); this.lines = l; }
      else if (g.t === 'turn') { var c = {x: o.place[4], y: o.place[5]}, w = Math.atan2(p.y - H - c.y, p.x - W - c.x) - Math.atan2(g.p.y - H - c.y, g.p.x - W - c.x), now = Math.atan2(o.place[1], o.place[0]) + w, step = shift ? Math.PI / 12 : Math.PI / 4, near = Math.round(now / step) * step; if (shift || Math.abs(now - near) < 0.06) w += near - now; t.place = M.mul(o.place, M.about(c.x, c.y, M.turn(w))); }
      else if (g.t === 'tail') { AB.aimTail(t, u, q.x, q.y); }
      else this.scale(x, g, q, q0, u);
      k.see();
    },
    // 모서리 끌기: 맞은편 모서리는 그 자리에 둔다. 풍선은 가로세로를 따로, 글자와 기호는 비율 그대로.
    scale: function (x, g, q, q0, u) {
      var t = body(x), o = g.o, sx = g.knob.sx, sy = g.knob.sy, w = g.box[0], v = g.box[1], ax = -sx * w / 2, ay = -sy * v / 2, W, H; q = {x: q.x + sx * w / 2 - q0.x, y: q.y + sy * v / 2 - q0.y};
      if (this.kind() === 'talk') { var tip = AB.tailTip(o, u); W = Math.max(90 * u, (q.x - ax) * sx); H = Math.max(80 * u, (q.y - ay) * sy); t.width = W / u; t.height = H / u; t.fit = false; var cx = ax + sx * W / 2, cy = ay + sy * H / 2; t.place = M.mul(M.move(cx, cy), o.place); if (tip) AB.aimTail(t, u, tip.x - cx, tip.y - cy); return; }
      var dx = sx * w, dy = sy * v, k = Math.max(0.04, ((q.x - ax) * dx + (q.y - ay) * dy) / (dx * dx + dy * dy)); if (x.words) { k = clamp(o.size * k, 12, 2600) / o.size; t.size = o.size * k; t.edge = o.edge; } else { k = Math.max(k, 24 / Math.min(o.width, o.height)); t.width = o.width * k; t.height = o.height * k; t.edge = o.edge * k; } var b = AB.thingBox(x, u); t.place = M.mul(M.move(ax + sx * b[0] / 2, ay + sy * b[1] / 2), o.place);
    },
    up: function (tap) { var g = this.grab; this.grab = null; this.lines = null; if (!g) return; if (g.o) { this.land(); return; } if (!tap) return; if (g.t !== 'move') return; if (!g.same) this.choose(g.id, g.sheet); else this.k.tell('comictext'); },
    // 빈 곳을 톡: 예전 글자나 말풍선이 있으면 집어 들고, 없으면 놓는다
    tap: function (p, r) { var s = this.old(p, r || 0); if (s) this.take(s); else if (this.on) this.choose(null); },
    cancel: function () { this.grab = null; if (this.held) this.land(false); this.k.see(); },
    // 마우스가 지나는 곳. 손 모양을 돌려준다.
    hover: function (p, z, s, at) { var x = this.item(), g = x && this.k.sheet.shown ? this.knob(s, at, 12) : null, o; this.over = null; if (g) return g.t === 'size' ? (g.sx * g.sy > 0 ? 'nwse-resize' : 'nesw-resize') : 'grab'; o = this.find(p, 3 / z); if (!o) return 'default'; if (!x || o.item.id !== x.id) this.over = o; return 'move'; },

    // ---- 화면 위에 그리기
    paint: function (g, view) {
      var k = this.k, x = this.item(), a = k.art, p = view.place, W = a.width, H = a.height, at = function (x, y) { return view.screen(x, y); }, l, o = this.over;
      function path(l) { [0, 1, 2, 3].forEach(function (i) { if (i) g.lineTo(l[i].x, l[i].y); else g.moveTo(l[i].x, l[i].y); }); g.closePath(); }
      if (this.held && x) { g.save(); g.transform(p[0], p[1], p[2], p[3], p[4], p[5]); g.beginPath(); g.rect(0, 0, W, H); g.clip(); g.translate(W / 2, H / 2); g.globalAlpha = k.sheet.opacity; AB.putThing(g, x, k.unit); g.restore(); }
      (this.lines || []).forEach(function (q) { var s = at(q[0], q[1]), e = at(q[2], q[3]); g.beginPath(); g.moveTo(s.x, s.y); g.lineTo(e.x, e.y); g.strokeStyle = '#ec4899'; g.lineWidth = 1; g.stroke(); });
      if (o && !this.grab && a.sheets.indexOf(o.sheet) >= 0) { var b = AB.thingBox(o.item, k.unit), t = body(o.item).place; l = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(function (c) { var q = M.at(t, c[0] * b[0] / 2, c[1] * b[1] / 2); return at(q.x + W / 2, q.y + H / 2); }); g.save(); g.beginPath(); path(l); g.setLineDash([5, 4]); g.strokeStyle = 'rgba(13,148,136,.75)'; g.lineWidth = 1.5; g.stroke(); g.restore(); }
      l = k.sheet.shown ? this.frame(at) : null; if (!l) return; var move = this.grab && this.grab.o ? this.grab.t : ''; g.save(); if (move === 'move') g.globalAlpha = 0.45; if (move !== 'tail') view.line(function (g) { path(l); }); g.globalAlpha = 1; if (move === 'move') { g.restore(); return; }
      l.forEach(function (q) {
        if (move && move !== q.t) return; g.beginPath(); if (q.t === 'size') { if (l.short < 26 && q.sx * q.sy < 0) return; g.rect(q.x - 6, q.y - 6, 12, 12); g.fillStyle = '#fff'; g.fill(); g.lineWidth = 2; g.strokeStyle = '#0b8f86'; g.stroke(); return; }
        if (q.t === 'turn') { view.line(function (g) { g.moveTo(q.ax, q.ay); g.lineTo(q.x, q.y); }); g.beginPath(); g.arc(q.x, q.y, 8.5, 0, 7); g.fillStyle = '#0b8f86'; g.fill(); g.lineWidth = 2; g.strokeStyle = '#fff'; g.stroke(); g.beginPath(); g.arc(q.x, q.y, 3.6, -0.4, 4.3); g.lineWidth = 1.5; g.stroke(); return; }
        g.shadowColor = 'rgba(0,0,0,.35)'; g.shadowBlur = 3; g.arc(q.x, q.y, 9, 0, 7); g.fillStyle = q.off ? '#fff' : '#f97316'; g.fill(); g.shadowBlur = 0; g.lineWidth = 2.4; g.strokeStyle = q.off ? '#f97316' : '#fff'; g.stroke(); if (q.off) { g.beginPath(); g.moveTo(q.x - 4, q.y); g.lineTo(q.x + 4, q.y); g.moveTo(q.x, q.y - 4); g.lineTo(q.x, q.y + 4); g.stroke(); }
      }); g.restore();
    }
  };
  AB.Talker = Talker;
  AB.Easel.prototype.talking = function () { return this.talker || (this.talker = new Talker(this)); };

  // ================================================================ 작은 그림
  var shots = new Map();
  // 물건 하나를 w × h 안에 꽉 차게. 글꼴을 다 받은 뒤에 그린다.
  function shot(key, w, z, make) {
    var c = shots.get(key); if (c) { shots.delete(key); shots.set(key, c); return c; } c = document.createElement('canvas'); c.width = w * 2; c.height = z * 2; c.style.width = w + 'px'; c.style.height = z + 'px'; shots.set(key, c); if (shots.size > 420) shots.delete(shots.keys().next().value);
    var x = make(), t = body(x), font = x.words ? t.font : t.say && t.say.font; function draw(u) { return x.words ? AB.drawWords(t, u) : AB.drawForm(t, u); }
    (font ? AB.loadFont(font) : Promise.resolve()).then(function () {
      var u = 0.14, a = draw(u), s = document.createElement('canvas'), g, d, x0 = 1e9, y0 = 1e9, x1 = -1, y1 = -1, i, X, Y, k; s.width = a.width; s.height = a.height; g = s.getContext('2d', {willReadFrequently: true}); g.drawImage(a, 0, 0); d = g.getImageData(0, 0, s.width, s.height).data;
      for (i = 3; i < d.length; i += 4) if (d[i] > 20) { X = (i >> 2) % s.width; Y = (i >> 2) / s.width | 0; if (X < x0) x0 = X; if (X > x1) x1 = X; if (Y < y0) y0 = Y; if (Y > y1) y1 = Y; } if (x1 < 0) return; k = Math.min((c.width - 4) / (x1 - x0 + 2), (c.height - 4) / (y1 - y0 + 2), 3); a = draw(u * k); g = c.getContext('2d'); g.drawImage(a, c.width / 2 - a.width / 2 - ((x0 + x1 + 1) / 2 - s.width / 2) * k, c.height / 2 - a.height / 2 - ((y0 + y1 + 1) / 2 - s.height / 2) * k);
    }); return c;
  }
  AB.balloonShot = function (id, w, z) { return shot('b' + id + w, w, z, function () { var f = AB.newBalloon(id, 0.14, T('안녕!'), T('응!')); if (f.line !== null) f.edge = Math.max(14, f.edge * 1.3); return {form: f}; }); };
  AB.soundShot = function (text, look, w, z) { return shot('s' + text + '|' + look + w, w, z, function () { return {words: AB.newSound(text, look)}; }); };
  AB.comicTabs = function () { return [['talk', AB.lang === 'en' ? 'Balloons' : '말풍선'], ['sound', AB.lang === 'en' ? 'Sounds' : '효과음'], ['mark', T('기호')]]; };
  AB.markShot = function (id, w, z) { return shot('m' + id + w, w, z, function () { return {form: AB.newMark(id)}; }); };

  // ================================================================ 옆 칸
  AB.panels.comic = function (d) {
    var k = d.easel, u = k.talking(), self = h('div.form.comicform'), seen = null, group = AB.keep.get('comicGroup', 'hit'), box = null;
    // 보이는 종이의 가운데
    function middle() { var c = d.view.clear(); return d.view.paper(c.x + c.w / 2, c.y + c.h / 2); }
    function put(x, type) { if (!u.add(x, middle())) return; if (type) type(); else if (d.phone()) d.shut(); }
    function talk(id) { var q = AB.balloons.find(function (b) { return b.id === id; }), f = AB.newBalloon(id, k.unit, T('대사를 써 주세요'), T('이어지는 말')), size = AB.keep.get('saySize', 0); f.say.font = AB.keep.get('sayFont', 'sans'); if (size && !(q.say && q.say.size)) f.say.size = size; var tail = f.tail, reach = f.reach; AB.fitSay(f, k.unit); f.tail = tail; f.reach = reach; f.notail = false; put({id: AB.uid(), form: f}, type); }
    function sound(text, look, own) { put({id: AB.uid(), words: AB.newSound(text, look)}, own ? type : null); }
    function type() { if (box) { box.focus(); box.select(); d.reveal(); } }
    self.typeHere = function () { if (box) { box.focus(); var t = box.value; if (t === T('대사를 써 주세요') || t === T('효과음')) box.select(); else box.setSelectionRange(t.length, t.length); d.reveal(); } };

    // ---- 넣을 것 고르기
    function shelf() {
      box = null; self.appendChild(AB.seg(AB.comicTabs(), u.tab, function (v) { u.show(v); draw(true); self.scrollTop = 0; }));
      if (u.tab === 'talk') { self.appendChild(h('p.note', {text: T('고르면 종이에 들어갑니다. 주황색 점을 말하는 사람 쪽으로 끌면 꼬리가 따라갑니다.')})); self.appendChild(h('div.comicgrid.talks', AB.balloons.map(function (b) { return h('button', {type: 'button', 'data-id': b.id, onclick: function () { talk(b.id); }}, [h('span.shot', [AB.balloonShot(b.id, 70, 54)]), h('span', {text: T(b.ko)})]); }))); return; }
      if (u.tab === 'sound') {
        self.appendChild(h('div.chips', AB.sounds.map(function (s) { return AB.chip(T(s[1]), s[0] === group, function () { group = s[0]; AB.keep.set('comicGroup', group); draw(true); }); }))); var l = AB.sounds.find(function (s) { return s[0] === group; }) || AB.sounds[0]; self.appendChild(h('div.comicgrid.sounds', l[2].map(function (w) { var t = AB.lang === 'en' ? w[1] : w[0]; return h('button', {type: 'button', title: t, 'aria-label': t, onclick: function () { sound(t, w[2]); }}, [h('span.shot', [AB.soundShot(t, w[2], 112, 58)])]); })));
        self.appendChild(h('button.wide', {type: 'button', onclick: function () { sound(T('효과음'), AB.keep.get('comicLook', 'heavy'), true); }}, [AB.icon('edit', 18), T('직접 쓰기')])); return;
      }
      self.appendChild(h('div.comicgrid.marks', Object.keys(AB.marks).map(function (n) { var t = T(AB.marks[n].ko); return h('button', {type: 'button', title: t, 'aria-label': t, 'data-id': n, onclick: function () { put({id: AB.uid(), form: AB.newMark(n)}); }}, [h('span.shot', [AB.markShot(n, 52, 52)])]); })));
    }

    // ---- 고른 것 고치기
    function fix(x) {
      var t = body(x), what = u.kind(), say = x.form && x.form.say, rest = h('div'); box = null;
      function pc(v) { return Math.round(v * 100) + '%'; }
      function dial(label, get, set, o) { rest.appendChild(AB.dial(T(label), Object.assign({value: get, show: pc}, o), function (v) { u.edit(function (t) { set(t, v); }); }, function () { u.land(); })); }
      function color(label, c, set) { var e = AB.pickColor(T(label), c, function (v) { u.edit(function (t) { set(t, v); }); }); e.lastChild.onchange = function () { u.land(); }; return e; }
      function flip(label, on, set, note) { return AB.toggle(T(label), on, function (v) { u.edit(function (t) { set(t, v); }, true); draw(true); }, note); }
      function pick(label, on, set, c, paint) { rest.appendChild(h('div.linerow', [flip(label, on, set), on ? dot(c, paint) : null])); }
      function dot(c, set) { var i = h('input', {type: 'color', value: AB.hex(c).toLowerCase(), 'aria-label': T('색'), oninput: function () { u.edit(function (t) { set(t, AB.fromHex(i.value)); }); }, onchange: function () { u.land(); }}); return i; }
      function area(get, set, label) { var e = h('textarea', {rows: '2', 'aria-label': T(label), placeholder: T(label), oninput: function () { u.edit(function (t) { set(t, e.value); }); }, onchange: function () { u.land(); }, onblur: function () { u.land(); }, onclick: function () { if (e.value === T('대사를 써 주세요')) e.select(); }, onkeydown: function (v) { if (v.key === 'Escape') { v.stopPropagation(); e.blur(); } }}); e.value = get; self.appendChild(e); return e; }
      if (what === 'talk') { box = area(say.text, function (t, v) { t.say.text = v; }, '대사'); if (t.kind === 'double') area(say.more || '', function (t, v) { t.say.more = v; }, '이어지는 말'); } if (what === 'sound') box = area(t.text, function (t, v) { t.text = v; }, '효과음');
      self.appendChild(h('div.comicacts', [AB.button('left', T('목록으로'), function () { u.choose(null); }, {kind: 'chip', text: T('목록'), size: 17}), h('span.gap'), AB.button('copy', T('복제'), function () { u.copy(); }, {size: 20}), AB.button('rise', T('앞으로'), function () { u.order(1); }, {size: 20, more: {disabled: !u.can(1)}}), AB.button('sink', T('뒤로'), function () { u.order(-1); }, {size: 20, more: {disabled: !u.can(-1)}}), AB.button('trash', T('지우기'), function () { u.remove(); }, {size: 20})])); self.appendChild(rest);
      function fonts(s, set) { var f = h('select', {'aria-label': T('글꼴'), onchange: function () { var v = f.value; u.font(v, function () { u.edit(function (t) { set(t, v); }, true); draw(true); }); }}, AB.fonts.map(function (x) { return h('option', {value: x[0], text: T(x[1])}); })), own = AB.fonts.find(function (x) { return x[0] === s.font; }); f.value = s.font; rest.appendChild(h('div.two', [f, own && !own[3] ? AB.chip(T('굵게'), s.bold, function () { u.edit(function (t) { var s = t.say || t; s.bold = !s.bold; }, true); draw(true); }) : null])); }
      function outline(names) { pick(names || '테두리', t.line !== null, function (t, v) { t.line = v ? (what === 'sound' ? 0xFFFFFF : 0x111827) : null; }, t.line, function (t, v) { t.line = v; }); if (t.line !== null) dial('테두리 두께', t.edge, function (t, v) { t.edge = v; }, {min: 1, max: what === 'sound' ? 50 : 70, curve: 1.6, show: null}); }
      function whole(a, b) { return {min: a, max: b, step: 1, show: null}; }

      if (what === 'talk') {
        fonts(say, function (t, v) { t.say.font = v; AB.keep.set('sayFont', v); }); dial('글자 크기', say.size, function (t, v) { t.say.size = v; var q = AB.balloons.find(function (b) { return b.id === t.look; }); if (!(q && q.say && q.say.size)) AB.keep.set('saySize', Math.round(v)); }, {min: 24, max: 320, curve: 1.7, show: null}); rest.appendChild(h('div.two', [color('글자 색', say.color, function (t, v) { t.say.color = v; }), color('풍선 색', t.fill === null ? 0xFFFFFF : t.fill, function (t, v) { t.fill = v; })])); outline();
        rest.appendChild(h('h4', {text: T('풍선 모양')})); rest.appendChild(h('div.comicgrid.small', AB.balloons.map(function (b) { return h('button' + (b.id === t.look ? '.on' : ''), {type: 'button', title: T(b.ko), 'aria-label': T(b.ko), 'data-id': b.id, onclick: function () { u.edit(function (t, x) { var n = AB.turnBalloon(t, b.id, k.unit); if (n.kind === 'double' && !n.say.more) n.say.more = T('이어지는 말'); x.form = n; }, true); draw(true); }}, [h('span.shot', [AB.balloonShot(b.id, 46, 38)])]); })));
        var i = AB.forms[t.kind]; if (i.tail) { rest.appendChild(flip('꼬리', !t.notail, function (t, v) { t.notail = !v; if (v) t.reach = Math.max(t.reach, 0.35); })); if (!t.notail) { dial('꼬리 굵기', t.thick, function (t, v) { t.thick = v; }, {min: 0.3, max: 2.6}); if (t.kind !== 'think' && t.kind !== 'wire') dial('꼬리 휘기', t.hook, function (t, v) { t.hook = Math.abs(v) < 0.04 ? 0 : v; }, {min: -1, max: 1}); } } if (i.parts) dial('가시 · 물결 수', t.parts, function (t, v) { t.parts = v; }, whole(i.parts[1], i.parts[2])); if (i.depth !== undefined) dial('깊이', t.depth, function (t, v) { t.depth = v; }, {min: 0, max: 1}); dial('줄 간격', say.lead, function (t, v) { t.say.lead = v; }, {min: 0.9, max: 2.2, show: function (v) { return v.toFixed(2); }}); rest.appendChild(flip('글에 맞춰 크기 바꾸기', !!t.fit, function (t, v) { t.fit = v; }, T('모서리를 끌면 꺼집니다.')));
      } else if (what === 'sound') {
        var some = Array.from(String(t.text || T('효과음')).replace(/\s+/g, '')).slice(0, AB.lang === 'en' ? 5 : 3).join('') || '…'; rest.appendChild(h('div.comicgrid.looks', AB.wordLooks.map(function (l) { return h('button' + (l.id === t.look ? '.on' : ''), {type: 'button', title: T(l.ko), 'aria-label': T(l.ko), 'data-id': l.id, onclick: function () { AB.keep.set('comicLook', l.id); u.font(l.set.font, function () { u.edit(function (t) { AB.dressWords(t, l.id, true); }, true); draw(true); }); }}, [h('span.shot', [AB.soundShot(some, l.id, 62, 40)])]); }))); fonts(t, function (t, v) { t.font = v; });
        dial('크기', t.size, function (t, v) { t.size = v; }, {min: 40, max: 1600, curve: 2, show: null}); [['둥글게 휘기', 'bend', -1, 1], ['물결', 'wave', 0, 1], ['점점 크게', 'grow', -1, 1], ['들쭉날쭉', 'jolt', 0, 1], ['기울이기', 'slant', -1, 1], ['입체 두께', 'deep', 0, 0.5]].forEach(function (q) { dial(q[0], t[q[1]] || 0, function (t, v) { t[q[1]] = Math.abs(v) < 0.03 ? 0 : v; }, {min: q[2], max: q[3], show: q[1] === 'deep' ? function (v) { return Math.round(v * 200) + '%'; } : pc}); }); dial('자간', t.space || 0, function (t, v) { t.space = v; }, {min: -30, max: 80, show: null});
        rest.appendChild(color('글자 색', t.color, function (t, v) { t.color = v; })); pick('아래쪽은 다른 색으로', typeof t.fade === 'number', function (t, v) { t.fade = v ? 0xF0371C : null; }, t.fade, function (t, v) { t.fade = v; }); outline(); pick('바깥 테두리', typeof t.line2 === 'number', function (t, v) { t.line2 = v ? 0x15171C : null; if (v && !t.edge2) t.edge2 = 8; }, t.line2, function (t, v) { t.line2 = v; }); if (typeof t.line2 === 'number') dial('바깥 테두리 두께', t.edge2 === undefined ? 8 : t.edge2, function (t, v) { t.edge2 = v; }, {min: 1, max: 40, show: null});
        rest.appendChild(h('div.linerow', [h('span', {text: T('글자 뒤')}), AB.seg([['', T('없음')], ['burst', T('뾰족')], ['puff', T('몽글')]], t.back || '', function (v) { u.edit(function (t) { t.back = v || null; if (t.backColor === undefined) t.backColor = 0xD92B1F; }, true); draw(true); }), t.back ? dot(typeof t.backColor === 'number' ? t.backColor : 0xD92B1F, function (t, v) { t.backColor = v; }) : null]));
      } else {
        var m = AB.marks[t.mark]; rest.appendChild(h('div.two', [color('색', t.fill === null ? 0xFFFFFF : t.fill, function (t, v) { t.fill = v; }), m.second === undefined ? null : color('둘째 색', t.second === undefined ? m.second : t.second, function (t, v) { t.second = v; })])); outline();
        rest.appendChild(h('div.comicgrid.marks', Object.keys(AB.marks).map(function (n) { var l = T(AB.marks[n].ko); return h('button' + (n === t.mark ? '.on' : ''), {type: 'button', title: l, 'aria-label': l, onclick: function () { u.edit(function (t, x) { var o = AB.newMark(n), s = Math.sqrt(t.width * t.height / (o.width * o.height)); o.width *= s; o.height *= s; o.edge *= s; o.place = t.place; x.form = o; }, true); draw(true); }}, [h('span.shot', [AB.markShot(n, 52, 52)])]); })));
      }
      if (u.form().list.length > 1) self.appendChild(h('button.wide', {type: 'button', onclick: function () { u.part(); }}, [AB.icon('layers', 18), T('이것만 새 레이어로')]));
    }
    // 같은 것을 고치는 동안에는 쓰고 있는 칸을 건드리지 않는다
    function draw(force) { var x = u.item(), key = x ? x.id + u.kind() + (x.form ? x.form.kind : '') : 'shelf' + u.tab; if (!force && key === seen && (!x || self.contains(document.activeElement))) return; var at = key === seen ? self.scrollTop : 0; seen = key; self.textContent = ''; if (x) fix(x); else shelf(); self.scrollTop = at; }
    draw(); self.refresh = draw; self.gone = function () { u.land(); }; return self;
  };
})();
