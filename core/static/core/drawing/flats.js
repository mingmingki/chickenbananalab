/* ABCHICKEND DRAWING 웹판 - 자동 밑색: 선으로 막힌 칸을 찾아 선 아래 레이어에 색을 깔고, 칸을 눌러 바꾼다.
   칸의 자리는 저장하지 않는다. 다시 열면 선에서 새로 찾고, 색은 밑색 레이어에 칠해진 것을 읽는다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, R = AB.R;
  Object.assign(AB.icons, {
    flats: '<path d="M4 5.500h16v13H4z"/><path d="M4 13c3.500-2.400 5.500 1.200 9-1.200 2.200-1.500 4-1.800 7-1.300M12.500 12.200v6.300"/><path d="M6.700 16h2.600M15.500 15.200h2.200" stroke-width="2.400"/>',
    same: '<circle cx="6" cy="12" r="3.200"/><circle cx="18" cy="12" r="3.200"/><path d="M9.200 12h5.600M12.600 9.800l2.200 2.200-2.200 2.200"/>'
  });
  // 색 묶음마다 열두 가지. 맞닿은 칸은 서로 다른 번호를 받는다.
  AB.flatTones = [
    {id: 'soft', ko: '은은하게', l: [0xF6D5C6, 0xCFE3F2, 0xE6D6F0, 0xD6EBD3, 0xF9E4B0, 0xF3C6CE, 0xC7E4DE, 0xE9DCC9, 0xBFD0EA, 0xF5D0A9, 0xDDE6B6, 0xD9CCE3]},
    {id: 'clear', ko: '선명하게', l: [0xF4A988, 0x8CC4EA, 0xB79AE0, 0x8FD19E, 0xFFD166, 0xF28DA6, 0x63C7B8, 0xD4A373, 0x7C9BE8, 0xFFB35C, 0xB9D65C, 0xE39BD3]},
    {id: 'gray', ko: '회색', l: [0xE3E3E3, 0xBABABA, 0xF1F1F1, 0xA6A6A6, 0xD0D0D0, 0x929292, 0xDADADA, 0xB0B0B0, 0xEAEAEA, 0x9C9C9C, 0xC5C5C5, 0x888888]},
    {id: 'one', ko: '한 색', l: null}
  ];
  var LAST = {}; AB.flatTones.forEach(function (t) { (t.l || []).forEach(function (c) { LAST[c] = 1; }); });
  function word(c) { return (0xFF000000 | (c & 255) << 16 | (c & 0xFF00) | (c >> 16 & 255)) >>> 0; }
  function same(a, b) { return ['closing', 'small', 'faint', 'out', 'whole'].every(function (n) { return a[n] === b[n]; }); }

  function Flats(k) { this.k = k; this.set = Object.assign({closing: 14, small: 12, faint: 50, tone: 'soft', out: false, whole: false, one: 0xD9DEE3}, AB.keep.get('flats', {})); this.mode = 'paint'; this.clear(); }
  Flats.prototype = {
    clear: function () { this.id = null; this.from = null; this.a = null; this.color = []; this.hand = []; this.hot = 0; this.hotPic = null; this.grab = null; this.held = null; this.busy = 0; this.turn = {}; clearTimeout(this.timer); },
    get sheet() { var k = this.k, i = k.index(this.id); return i < 0 ? null : k.art.sheets[i]; },
    tell: function () { this.k.tell('flats'); },

    // ---- 들어가기와 나가기
    enter: function () {
      var k = this.k, a = k.art, self = this, s = k.sheet, f = k.folder, old = null, src = null; k.onVeil = false; this.clear();
      if (!f && s.flats) { src = a.sheets.concat(a.folders || []).find(function (x) { return x.id === s.flats.from && x.id !== s.id; }); if (src) old = s; else delete s.flats; }
      if (!src) src = f || (this.drawn(s) ? s : a.sheets.slice().reverse().find(function (x) { return !x.form && !x.words && !x.flats && AB.seen(a, x) && self.drawn(x); }));
      if (!src) { k.say(AB.T('먼저 선을 그려 주세요. 선으로 둘러싸인 칸에 색을 깝니다.')); return false; } this.from = src.id;
      if (!old) old = a.sheets.find(function (x) { return x.flats && x.flats.from === src.id; }); if (old) { this.id = old.id; Object.assign(this.set, this.kept(old)); k.layer = old.id; k.tell('layers'); } else if (!k.room()) return false;
      this.split(old ? 'open' : 'new'); return true;
    },
    leave: function () { var k = this.k; if (this.grab) this.up(); if (this.id && k.layer === this.id && k.index(k.drawnOn) >= 0) { k.layer = k.drawnOn; k.tell('layers'); } this.clear(); },
    kept: function (s) { var o = {}, f = s.flats; ['closing', 'small', 'faint', 'out', 'whole'].forEach(function (n) { if (f[n] !== undefined) o[n] = f[n]; }); return o; },
    drawn: function (s) { return !!this.k.engine.sheets.get(s.id) && !!this.k.engine.bounds(this.k.engine.see(s.id)); },
    // 칸을 찾을 그림. 자기가 깐 밑색은 빼고 본다.
    lines: function () {
      var k = this.k, g = k.gear, a = k.art, id = this.id, from = this.from, f = AB.folderOf(a, from), l, b = a.folders || [], x, d;
      if (this.set.whole) l = a.sheets.filter(function (s) { return s.id !== id; });
      else if (f) { l = a.sheets.filter(function (s) { return s.id !== id && AB.within(a, s, from); }); b = b.map(function (o) { return o.id === from ? Object.assign({}, o, {shown: true, opacity: 1, blend: -1, clip: false, folder: undefined}) : o; }); }
      else l = a.sheets.filter(function (s) { return s.id === from; }).map(function (s) { return Object.assign({}, s, {shown: true, opacity: 1, blend: 0, clip: false, folder: undefined}); });
      x = k.merged(l, b); d = g.read(x, k.engine.box()); g.drop(x); return {d: d, paper: this.set.whole && a.paperShown ? AB.rgb(a.paper).slice(0, 3).map(function (v) { return v * 255; }) : [255, 255, 255]};
    },

    // ---- 칸 나누기
    // how: new 처음, open 있던 밑색을 이어서, again 설정을 바꾸어 다시
    split: function (how) {
      var self = this, k = this.k, e = k.engine, u = k.unit, s = this.set, l = this.lines(), turn = this.turn = {}, o = {job: 'split', d: l.d, paper: l.paper, w: e.w, h: e.h, only: e.maskBytes, closing: s.closing * u, small: Math.pow(s.small * u, 2), faint: 0.08 + 0.54 * Math.pow(1 - s.faint / 100, 1.2), pix: how === 'open' ? e.gear.read(e.sheets.get(this.id), e.box()) : null, was: how === 'again' && this.a ? this.a.m : null};
      this.busy++; this.tell(); return AB.pour(o).then(function (a) {
        if (self.turn !== turn || k.closed || k.engine !== e || k.tool !== 'flats') { if (self.turn === turn) self.busy = 0; return false; } self.busy = 0; var in1 = 0, i; for (i = 1; i <= a.n; i++) if (!a.out[i]) in1++;
        if (!a.n || (!in1 && how === 'new')) { self.tell(); k.say(AB.T(a.n ? '막힌 칸을 찾지 못했습니다. 선을 이어 그리거나 틈 막기를 올려 보세요.' : '먼저 선을 그려 주세요. 선으로 둘러싸인 칸에 색을 깝니다.')); if (how === 'new' && !a.n) k.use('brush'); else if (how === 'new') { self.adopt(a, how); self.tell(); } return false; }
        self.adopt(a, how); if (how === 'open') self.redrawn(); else self.lay(how === 'new'); self.tell(); return true;
      }, function (x) { console.error(x); self.busy = 0; self.tell(); });
    },
    // 새로 찾은 칸에 색을 정한다. 손으로 고른 색은 겹치는 칸으로 이어진다.
    adopt: function (a, how) {
      var c = [null], hand = [false], i, w; for (i = 1; i <= a.n; i++) { w = how === 'again' && a.was ? a.was[i] : 0; if (how === 'open') { c.push(a.seen[i] < 0 ? null : a.seen[i]); hand.push(c[i] === null ? !a.out[i] : !LAST[c[i]]); } else if (w && this.hand[w]) { c.push(this.color[w]); hand.push(true); } else { c.push(this.auto(a, i)); hand.push(false); } }
      this.a = a; this.color = c; this.hand = hand; this.hot = 0; this.hotPic = null; a.was = a.seen = null;
    },
    auto: function (a, i) { if (a.out[i] && !this.set.out) return null; var t = AB.flatTones.find(function (t) { return t.id === this.set.tone; }, this) || AB.flatTones[0]; return t.l ? t.l[a.out[i] ? 1 : a.tint[i]] : this.set.one; },
    // 모든 칸을 한 번에 칠한다. 바로 앞에서 한 일이 나누기였으면 되돌리기 한 번으로 묶인다.
    lay: function (fresh) {
      var k = this.k, e = k.engine, a = this.a, c = this.color, n = e.w * e.h, i, s, top = k.past[k.past.length - 1], join = top && top.flats === this && !k.future.length && this.sheet, lut = new Uint32Array(a.n + 1); for (i = 1; i <= a.n; i++) lut[i] = c[i] === null ? 0 : word(c[i]);
      this.own = true; if (!this.sheet) { if (!fresh && !k.room()) { this.own = false; return; } s = AB.newSheet(AB.T('밑색')); this.put(s); }
      else if (!join) { s = k.step([e.keep(this.id)], {flats: this}); this.sheet.flats = this.note(); k.push(s); } else { this.sheet.flats = this.note(); k.later(); }
      var part = !!e.maskBytes, d = part ? e.gear.read(e.sheets.get(this.id), e.box()) : new Uint8Array(n * 4), u = new Uint32Array(d.buffer), m = a.m; if (part) { for (i = 0; i < n; i++) if (m[i]) u[i] = lut[m[i]]; } else for (i = 0; i < n; i++) u[i] = lut[m[i]]; e.write(this.id, e.box(), d); this.own = false; this.redrawn();
    },
    note: function () { var s = this.set; return {from: this.from, closing: s.closing, small: s.small, faint: s.faint, out: s.out, whole: s.whole}; },
    // 선 레이어 바로 아래에 새 레이어
    put: function (n) {
      var k = this.k, a = k.art, from = this.from, f = AB.folderOf(a, from), at = f ? a.sheets.findIndex(function (s) { return AB.within(a, s, from); }) : k.index(from), p = f || a.sheets[at], s = k.step([], {flats: this}); if (at < 0) { at = 0; p = {}; }
      if (p.folder) n.folder = p.folder; if (p.clip) n.clip = true; n.flats = this.note(); k.engine.make(n.id); k.engine.mark(n.id, k.engine.box()); a.sheets.splice(at, 0, n); this.id = n.id; k.layer = n.id; k.push(s); k.tell('layers');
    },
    redrawn: function () { this.k.see(); this.k.tell('small', this.id); },
    // 밀대를 끄는 동안에는 잠깐 기다렸다가 한 번만
    tune: function (f, wait) { var self = this; f(this.set); this.keep(); clearTimeout(this.timer); this.timer = setTimeout(function () { if (self.from) self.split('again'); }, wait === undefined ? 220 : wait); },
    keep: function () { AB.keep.set('flats', this.set); },
    // 색 묶음만 바꾼다. 손으로 고른 색은 그대로.
    tone: function (id) { var s = this.set, i, a = this.a; s.tone = id; if (id === 'one') s.one = this.k.color; this.keep(); if (!a) return; for (i = 1; i <= a.n; i++) if (!this.hand[i]) this.color[i] = this.auto(a, i); this.lay(); this.tell(); },
    // 되돌리기나 다시 하기 뒤: 설정이 달라졌으면 다시 나누고, 아니면 색만 다시 읽는다
    sync: function () {
      if (this.own || !this.from || this.k.tool !== 'flats') return; var k = this.k, s = this.sheet, a = this.a, e = k.engine, self = this; if (this.id && !s) { k.use('brush'); return; } if (!s || !a || this.grab) return;
      if (!same(this.set, Object.assign({}, this.set, this.kept(s)))) { Object.assign(this.set, this.kept(s)); this.keep(); this.split('open'); return; }
      e.gear.readLater(e.sheets.get(this.id), e.box()).then(function (d) { if (self.a !== a) return; for (var i = 1; i <= a.n; i++) { var q = (a.spot[i * 2 + 1] * e.w + a.spot[i * 2]) * 4, c = d[q + 3] < 128 ? null : d[q] << 16 | d[q + 1] << 8 | d[q + 2]; if (c !== self.color[i]) { self.color[i] = c; self.hand[i] = c === null ? !a.out[i] : !LAST[c]; } } self.hotPic = null; self.tell(); });
    },

    // ---- 칸 칠하기
    find: function (p) { var e = this.k.engine, x = Math.floor(p.x), y = Math.floor(p.y); return !this.a || x < 0 || y < 0 || x >= e.w || y >= e.h ? 0 : this.a.m[y * e.w + x]; },
    ready: function () { var k = this.k, s = this.sheet; if (this.busy || !this.a) return false; if (s && !AB.seen(k.art, s)) { k.say(AB.T('밑색 레이어를 숨겨 두었습니다. 눈 단추를 눌러 보이게 해 주세요.')); return false; } return true; },
    down: function (p) { if (!this.ready()) return false; var i = this.find(p); this.grab = {first: i, last: p, done: {}, p: p, color: this.mode === 'same' ? this.color[i] : this.mode === 'clear' ? null : this.k.color, box: null, old: null}; return true; },
    // 지나간 칸을 빠뜨리지 않게 사이를 이어 본다
    drag: function (p) { var g = this.grab, i, n, u = Math.max(2, 6 * this.k.unit); if (!g) return; if (this.mode !== 'same') this.dab(g.first); n = Math.min(400, Math.ceil(Math.hypot(p.x - g.last.x, p.y - g.last.y) / u)); for (i = 1; i <= n; i++) this.dab(this.find({x: g.last.x + (p.x - g.last.x) * i / n, y: g.last.y + (p.y - g.last.y) * i / n})); g.last = p; },
    up: function (tap) {
      var g = this.grab, k = this.k, e = k.engine, p; if (!g) return; if (tap) { if (this.mode === 'same') { if (g.first && g.color !== null) { k.setColor(g.color, true); k.say(AB.T('이 칸의 색을 가져왔습니다.')); } } else this.dab(g.first); } this.grab = null; if (!g.old) return;
      p = new AB.Patch(this.id, g.box); p.pic = k.gear.picture(R.w(g.box), R.h(g.box)); k.gear.copy(g.old.pic, p.pic, g.box, 0, 0); g.old.free(k.gear); this.own = true; k.push(k.step([p])); k.art.strokes++; this.own = false; if (this.mode === 'paint') k.used(g.color); this.redrawn(); this.tell();
    },
    cancel: function () { var g = this.grab, k = this.k, self = this; if (!g) return; this.grab = null; if (g.old) { k.gear.copy(g.old.pic, k.engine.sheets.get(this.id), g.box); k.engine.mark(this.id, g.box); g.old.free(k.gear); Object.keys(g.done).forEach(function (i) { self.color[i] = g.done[i][0]; self.hand[i] = g.done[i][1]; }); this.redrawn(); } },
    // 안쪽에서 끌기 시작했으면 그림의 바깥은 건너뛴다
    dab: function (i) { var g = this.grab, out = this.a.out; if (!i || g.done[i] || (out[i] && g.first && !out[g.first] && !this.set.out) || (this.color[i] === g.color && this.hand[i])) return; if (this.color[i] === g.color) { this.hand[i] = true; return; } if (!g.old) { if (!this.sheet) this.lay(true); g.old = this.k.engine.keep(this.id); } g.done[i] = [this.color[i], this.hand[i]]; g.box = R.join(g.box, this.paint([i], g.color)); this.k.see(); },
    // 고른 칸들의 점만 바꾼다. 바뀐 네모를 돌려준다.
    paint: function (l, c) {
      var a = this.a, e = this.k.engine, b = null, want = new Uint8Array(a.n + 1), self = this, o = e.maskBytes; l.forEach(function (i) { var q = i * 4; want[i] = 1; b = R.join(b, {x0: a.box[q], y0: a.box[q + 1], x1: a.box[q + 2], y1: a.box[q + 3]}); self.color[i] = c; self.hand[i] = true; }); if (R.empty(b)) return null;
      var d = e.gear.read(e.sheets.get(this.id), b), u = new Uint32Array(d.buffer), v = c === null ? 0 : word(c), w = R.w(b), x, y, i = 0, q; for (y = b.y0; y < b.y1; y++) for (x = 0, q = y * e.w + b.x0; x < w; x++, q++, i++) if (want[a.m[q]] && !(o && o[q] < 128)) u[i] = v; e.write(this.id, b, d); return b;
    },
    // 한 색을 쓴 칸을 모두 다른 색으로
    trade: function (from, to) { var l = [], i, k = this.k, p, b = null, a = this.a; if (!this.ready() || from === to || !this.sheet) return; for (i = 1; i <= a.n; i++) if (this.color[i] === from) l.push(i); if (!l.length) return; l.forEach(function (i) { var q = i * 4; b = R.join(b, {x0: a.box[q], y0: a.box[q + 1], x1: a.box[q + 2], y1: a.box[q + 3]}); }); p = k.engine.keep(this.id, b); this.paint(l, to); this.own = true; k.push(k.step([p])); this.own = false; if (this.held === from) this.held = to; k.used(to); this.redrawn(); this.tell(); },
    // 쓴 색들. 넓게 쓴 것부터.
    colors: function () { var by = new Map(), a = this.a, i; if (!a || !this.sheet) return []; for (i = 1; i <= a.n; i++) if (this.color[i] !== null) by.set(this.color[i], (by.get(this.color[i]) || 0) + a.area[i]); return Array.from(by.entries()).sort(function (x, y) { return y[1] - x[1]; }).map(function (x) { return x[0]; }); },
    count: function () { var a = this.a, n = 0, i; if (a) for (i = 1; i <= a.n; i++) if (this.color[i] !== null) n++; return n; },

    // ---- 화면: 가리키는 칸을 칠할 색으로 미리 보여 준다
    hover: function (p) { var i = p && !this.busy ? this.find(p) : 0; if (i === this.hot) return; this.hot = i; this.hotPic = null; },
    picture: function () {
      var i = this.hot, a = this.a, e = this.k.engine, c = this.mode === 'clear' ? 0xFFFFFF : this.mode === 'same' ? this.color[i] : this.k.color, key = i + ' ' + c; if (!i || !a || c === null || c === undefined) return null; if (this.hotPic && this.hotPic.key === key) return this.hotPic;
      var x0 = a.box[i * 4], y0 = a.box[i * 4 + 1], w = a.box[i * 4 + 2] - x0, h = a.box[i * 4 + 3] - y0, z = Math.min(1, 900 / Math.max(w, h)), W = Math.max(1, Math.round(w * z)), H = Math.max(1, Math.round(h * z)), o = document.createElement('canvas'), g, d, u, x, y, v = (word(c) & 0xFFFFFF | 150 << 24) >>> 0; o.width = W; o.height = H; g = o.getContext('2d'); d = g.createImageData(W, H); u = new Uint32Array(d.data.buffer);
      for (y = 0; y < H; y++) for (x = 0; x < W; x++) if (a.m[(y0 + Math.min(h - 1, Math.floor((y + 0.5) / z))) * e.w + x0 + Math.min(w - 1, Math.floor((x + 0.5) / z))] === i) u[y * W + x] = v; g.putImageData(d, 0, 0); this.hotPic = {key: key, pic: o, x: x0, y: y0, w: w, h: h}; return this.hotPic;
    },
    draw: function (g, view) { var q = this.grab ? null : this.picture(), m = view.place; if (!q || !view.hover) return; g.save(); g.transform(m[0], m[1], m[2], m[3], m[4], m[5]); g.imageSmoothingEnabled = false; g.drawImage(q.pic, q.x, q.y, q.w, q.h); g.restore(); }
  };
  AB.Easel.prototype.flatting = function () { return this.flatter || (this.flatter = new Flats(this)); };
  // 파일에 적힌 밑색의 설명: 어느 선에서 나눈 것인지와 나눈 설정
  AB.tidyFlats = function (f) { function n(v, a, b, d) { return typeof v === 'number' && isFinite(v) ? Math.min(b, Math.max(a, v)) : d; } return f && typeof f.from === 'string' ? {from: f.from.replace(/[^\w-]/g, '').slice(0, 40), closing: n(f.closing, 0, 60, 14), small: n(f.small, 0, 80, 12), faint: n(f.faint, 0, 100, 50), out: !!f.out, whole: !!f.whole} : null; };

  // ---------------------------------------------------------------- 칸
  AB.panels.flats = function (d) {
    var h = AB.h, T = AB.T, k = d.easel, f = k.flatting(), self = h('div.form.flatform'), tones = h('div.tones'), used = h('div.usedbox'), s = f.set, dials = h('div');
    AB.flatTones.forEach(function (t) { var b = h('button', {type: 'button', 'data-tone': t.id, title: T(t.ko), onclick: function () { f.tone(t.id); }}, [h('span.dots', (t.l ? t.l.slice(0, 6) : [0, 1, 2, 3, 4, 5]).map(function (c) { return h('i', t.l ? {style: 'background:' + AB.hex(c)} : {'data-one': true}); })), h('b', {text: T(t.ko)})]); tones.appendChild(b); });
    function dial(label, n, max) { dials.appendChild(AB.dial(T(label), {min: 0, max: max, value: s[n]}, function (v) { v = Math.round(v); if (v === s[n]) return; f.tune(function (x) { x[n] = v; }); })); }
    function toggles() { dials.textContent = ''; dial('틈 막기', 'closing', 60); dial('작은 칸 합치기', 'small', 80); dial('연한 선까지 보기', 'faint', 100); dials.appendChild(AB.toggle(T('바깥도 칠하기'), s.out, function (v) { f.tune(function (x) { x.out = v; }, 0); })); dials.appendChild(AB.toggle(T('보이는 그림 모두 보고 나누기'), s.whole, function (v) { f.tune(function (x) { x.whole = v; }, 0); }, T('선이 여러 레이어에 있을 때 켜세요.'))); dials.appendChild(AB.button('turn', T('선을 고친 뒤 다시 나누기'), function () { f.split('again'); }, {kind: 'wide', size: 18, text: true})); self.now = JSON.stringify([s.closing, s.small, s.faint, s.out, s.whole]); }
    // 쓴 색을 누르면 지금 색이 되고, 그다음 다른 색을 고르면 그 색을 쓴 칸을 한꺼번에 바꿀 수 있다
    function colours() {
      var l = f.colors(), row = h('div.swatches'); used.textContent = ''; if (!l.length) return; used.appendChild(h('h4', {text: T('쓴 색') + ' ' + l.length})); l.slice(0, 48).forEach(function (c) { row.appendChild(h('button' + (f.held === c ? '.on' : ''), {type: 'button', style: 'background:' + AB.hex(c), title: AB.hex(c), 'aria-label': AB.hex(c), onclick: function () { f.held = c; k.setColor(c, true); colours(); }})); }); used.appendChild(row);
      if (f.held !== null && l.indexOf(f.held) >= 0 && k.color !== f.held) used.appendChild(h('button.trade', {type: 'button', onclick: function () { f.trade(f.held, k.color); }}, [h('i', {style: 'background:' + AB.hex(f.held)}), AB.icon('right', 16), h('i', {style: 'background:' + AB.hex(k.color)}), h('span', {text: T('이 색을 모두 바꾸기')})])); else used.appendChild(h('p.note', {text: T('색을 누른 뒤 다른 색을 고르면, 그 색을 쓴 칸을 한꺼번에 바꿀 수 있습니다.')}));
    }
    [h('p.note', {text: T('선 아래 레이어에 칸마다 색을 깔았습니다. 색을 고르고 칸을 누르세요. 색이 옆으로 새면 틈 막기를 올리거나 선을 이어 그리세요.')}), tones, used, dials].forEach(function (x) { self.appendChild(x); });
    function draw() { Array.prototype.forEach.call(tones.children, function (b) { b.classList.toggle('on', b.dataset.tone === s.tone); }); self.style.setProperty('--one', AB.hex(s.tone === 'one' ? s.one : k.color)); if (self.now !== JSON.stringify([s.closing, s.small, s.faint, s.out, s.whole]) && !dials.contains(document.activeElement)) toggles(); colours(); }
    toggles(); draw(); self.refresh = draw; return self;
  };
})();
