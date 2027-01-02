/* ABCHICKEND DRAWING 웹판 - 책상 위의 그림 한 장: 레이어, 도구, 되돌리기, 자동 저장. 화면(DOM)은 모른다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, R = AB.R, M = AB.M;

  // ---------------------------------------------------------------- 그림의 설명
  AB.newSheet = function (name) { return {id: AB.uid(), name: name || '', shown: true, opacity: 1, blend: 0, lock: false, clip: false}; };
  AB.newArt = function (w, h, name) { var t = Date.now(); return {id: AB.uid(), name: name || '', created: t, changed: t, width: w, height: h, sheets: [AB.newSheet(AB.T('레이어') + ' 1')], paper: 0xFFFFFF, paperShown: true, guide: AB.newGuide(), strokes: 0}; };
  AB.clone = function (a) { var t = a.thumb; a.thumb = undefined; var o = JSON.parse(JSON.stringify(a)); a.thumb = t; if (t) o.thumb = t; return o; };
  function num(v, a, b, d) { v = Number(v); return isFinite(v) ? Math.min(b, Math.max(a, v)) : d; }
  // 다른 곳에서 온 설명을 믿을 수 있는 값으로 다듬는다
  AB.tidyArt = function (a) {
    var g = AB.newGuide(); if (a.guide) for (var k in g) if (typeof a.guide[k] === typeof g[k]) g[k] = a.guide[k];
    var o = {id: String(a.id || AB.uid()), name: String(a.name || '').slice(0, 80), created: num(a.created, 0, 1e15, Date.now()), changed: num(a.changed, 0, 1e15, Date.now()), width: num(a.width, 16, 8192, 2048) | 0, height: num(a.height, 16, 8192, 2048) | 0, paper: num(a.paper, 0, 0xFFFFFF, 0xFFFFFF) | 0, paperShown: a.paperShown !== false, guide: g, strokes: num(a.strokes, 0, 1e9, 0), sheets: []};
    function part(x, s) { function id(v) { return typeof v === 'string' ? v.replace(/[^\w-]/g, '').slice(0, 40) : ''; } if (id(s.folder)) x.folder = id(s.folder); if (id(s.veil)) { x.veil = id(s.veil); if (s.veilOff) x.veilOff = true; } }
    if (Array.isArray(a.folders) && a.folders.length) o.folders = a.folders.slice(0, 500).map(function (f) { f = f || {}; var x = AB.newFolder(String(f.name || '').slice(0, 60)); x.id = String(f.id || x.id).replace(/[^\w-]/g, ''); x.shown = f.shown !== false; x.opacity = num(f.opacity, 0, 1, 1); x.blend = num(f.blend, -1, 15, -1) | 0; x.clip = !!f.clip; x.open = f.open !== false; part(x, f); if (f.hold > 1) x.hold = num(f.hold, 1, 48, 1) | 0; if (f.reel && typeof f.reel === 'object') x.reel = AB.tidyReel(f.reel); return x; });
    (a.sheets || []).slice(0, 500).forEach(function (s) { var x = AB.newSheet(String(s.name || '').slice(0, 60)); x.id = String(s.id || x.id).replace(/[^\w-]/g, ''); x.shown = s.shown !== false; x.opacity = num(s.opacity, 0, 1, 1); x.blend = num(s.blend, 0, 15, 0) | 0; x.lock = !!s.lock; x.clip = !!s.clip; part(x, s); if (s.words && typeof s.words.text === 'string') x.words = AB.tidyWords(s.words); if (s.form && AB.isForm(s.form.kind)) { x.form = Object.assign(AB.newForm(s.form.kind), s.form); if (s.form.kind === 'cuts') AB.tidyCuts(x.form); if (s.form.kind === 'comic') AB.tidyComic(x.form); } if (s.place) { var p = AB.tidyShot(s.place); if (p && p.pair) { x.place = Object.assign({}, p); x.over = !!s.over; } } if (s.doll && AB.tidyDoll) { var q = AB.tidyDoll(s.doll); if (q) { x.doll = q; x.over = !!s.over; } } if (s.flats && AB.tidyFlats) { var v = AB.tidyFlats(s.flats); if (v) x.flats = v; } o.sheets.push(x); });
    if (!o.sheets.length) o.sheets.push(AB.newSheet(AB.T('레이어') + ' 1')); if (a.thumb) o.thumb = a.thumb; AB.tidyFolders(o); AB.squareReel(o); return AB.tidyMotion(a, o);
  };

  // 이 기기에서 편하게 쓸 수 있는 메모리
  var touch = navigator.maxTouchPoints > 1, phone = touch && Math.min(screen.width, screen.height) < 600;
  AB.room = {phone: phone, touch: touch, layers: (phone ? 380 : touch ? 800 : 2600) * 1048576, chip: (phone ? 70 : touch ? 150 : 420) * 1048576, bag: (phone ? 90 : touch ? 200 : 700) * 1048576};
  AB.layerLimit = function (w, h) { return Math.max(3, Math.min(60, Math.floor(AB.room.layers / (w * h * 4)) - 5)); };

  function Easel(gear, art) {
    this.gear = gear; this.art = art; this.engine = new AB.Engine(gear, art.width, art.height); this.layer = AB.firstPick(art); this.on = {};
    this.tool = 'brush'; this.past = []; this.future = []; this.live = null; this.walkers = []; this.part = null; this.shift = M.one(); this.job = Promise.resolve(); this.saving = null; this.unsaved = false; this.gone = []; this.count = 0; this.paths = new Map(); this.filed = new Map();
    var k = AB.keep; function kept(n, id, f) { var b = k.get('tool.' + n); if (b && b.id) return AB.copyBrush(b); b = AB.copyBrush(AB.brush(id)); if (f) f(b); return b; }
    this.brush = kept('brush', 'Ink pen'); this.rubber = kept('eraser', 'Fine liner', function (b) { b.size = 80; b.smooth = 0.15; }); this.finger = kept('smudge', 'Airbrush', function (b) { b.size = 120; b.opacity = 0.7; b.hardness = 0.3; });
    this.color = k.get('color', 0x1F2937); this.other = k.get('color2', 0xFFFFFF); this.recent = k.get('colors', []); this.steady = k.get('steady', 0);
    this.choice = 'free'; this.join = 'new'; this.pour = Object.assign({tol: 32, closing: 0, under: 1, all: true, near: true, mode: 'flat', second: 'clear'}, k.get('pour', {})); this.warp = {mode: 0, size: 300, force: 0.6}; this.form = null;
  }
  Easel.prototype = {
    // ---- 알림
    when: function (n, f) { (this.on[n] = this.on[n] || []).push(f); return this; }, tell: function (n, v) { if (n === 'layers') { AB.tidyFolders(this.art); if (AB.squareReel(this.art, this.layer)) this.engine.touch(this.engine.box()); } (this.on[n] || []).forEach(function (f) { f(v); }); }, say: function (t) { this.tell('toast', t); },
    get unit() { return Math.min(this.art.width, this.art.height) / 2048; },
    get sheet() { var i = this.index(this.layer); return this.art.sheets[i < 0 ? 0 : i]; },
    // 지금 고른 레이어. 다른 레이어를 고르면 폴더나 마스크를 고른 것은 풀린다.
    get layer() { return this.chosen; }, set layer(v) { if (v !== this.chosen) { this.group = null; this.onVeil = false; } this.chosen = v; },
    index: function (id) { return this.art.sheets.findIndex(function (s) { return s.id === id; }); },
    get tip() { return this.tool === 'eraser' ? this.rubber : this.tool === 'smudge' ? this.finger : this.brush; },
    setTip: function (f) { f(this.tip); AB.keep.set('tool.' + (this.tool === 'eraser' || this.tool === 'smudge' ? this.tool : 'brush'), this.tip); this.tell('tip'); },
    choose: function (b) { b = AB.copyBrush(b); if (this.tool === 'eraser') this.rubber = b; else if (this.tool === 'smudge') this.finger = b; else { if (this.tool !== 'brush') this.use('brush'); this.brush = b; } this.setTip(function () {}); },
    use: function (t) { if (t === this.tool) return; if (this.live) this.end(); this.settle(true); if (this.tool === 'flats') this.flatting().leave(); if (this.tool === 'lines') this.lining().leave(); if (this.cast) { this.tool = t; this.closeAct(); } else this.still(); var over = {cut: 1, comic: 1, flats: 1}; if (over[t] && !over[this.tool]) this.drawnOn = this.layer; if (['brush', 'eraser', 'smudge', 'fill', 'warp', 'shape', 'text', 'flats'].indexOf(t) >= 0) this.cutting().step(); this.tool = t; if (t === 'cut') this.cutting().enter(); if (t === 'comic') this.talking().enter(); if (t === 'flats' && !this.flatting().enter()) this.tool = 'brush'; if (t === 'lines') this.lining().enter(); this.tell('tool'); },
    setColor: function (c, done) { this.color = c; AB.keep.set('color', c); if (done) this.used(c); this.tell('color'); },
    swapColor: function () { var c = this.color; this.color = this.other; this.other = c; AB.keep.set('color', this.color); AB.keep.set('color2', this.other); this.tell('color'); },
    used: function (c) { if (this.recent[0] === c) return; this.recent = [c].concat(this.recent.filter(function (x) { return x !== c; })).slice(0, 16); AB.keep.set('colors', this.recent); this.tell('recent'); },
    see: function () { this.tell('see'); }, compose: function () { var t = this.trip; if (t) { t.render(); return this.engine.compose(t.art(), null); } return this.engine.compose(this.art, this.live); },

    // ---- 열기와 저장
    load: function () {
      var self = this, e = this.engine, T = AB.tileSide; this.fonts = AB.artFonts(this.art); AB.partsOf(this.art).forEach(function (id) { e.make(id); });
      return AB.partsOf(this.art).reduce(function (p, id) { return p.then(function () { return AB.store.tiles(self.art.id, id); }).then(function (l) { var s = self.art.sheets[self.index(id)], own = s && !s.words && !s.form && !s.place && !s.doll; if (own && !l.length) self.paths.set(id, AB.lines.book([])); return Promise.all(l.map(function (t) { if (t.x < 0) return own ? AB.unpackLines(t.d).then(function (o) { if (o) self.paths.set(id, o); }) : null; var r = {x0: t.x * T, y0: t.y * T, x1: Math.min(e.w, (t.x + 1) * T), y1: Math.min(e.h, (t.y + 1) * T)}; if (R.empty(r)) return null; return AB.unpack(t.d, R.w(r) * R.h(r) * 4).then(function (d) { if (d.length === R.w(r) * R.h(r) * 4) e.write(id, r, d); }); })); }); }, Promise.resolve()).then(function () { return Promise.all(Array.from(self.paths.values()).map(function (o) { return self.stampsReady(o); })); }).then(function () { e.changed.clear(); self.trustLines(); self.filed = new Map(self.paths); e.touch(e.box()); });
    },
    later: function () { var self = this; this.unsaved = true; this.tell('save'); clearTimeout(this.timer); this.timer = setTimeout(function () { if (self.live || self.part || (self.talker && self.talker.grab) || (self.liner && self.liner.grab)) self.later(); else self.save(); }, 1400); },
    save: function () {
      var self = this; if (this.closed) return Promise.resolve(); if (this.talker) this.talker.land(); if (this.liner) this.liner.land(); if (this.saving) return this.saving.then(function () { return self.unsaved ? self.save() : null; }); if (!this.unsaved) return Promise.resolve();
      clearTimeout(this.timer); this.unsaved = false; var e = this.engine, T = AB.tileSide, jobs = [], tiles = [], gone = this.gone, filed = this.filed, now; this.gone = []; gone.forEach(function (id) { filed.delete(id); }); this.siftLines(); now = new Map(this.paths);
      e.changed.forEach(function (r, id) {
        var x = e.sheets.get(id); if (!x) return; var a = {x0: Math.floor(r.x0 / T) * T, y0: Math.floor(r.y0 / T) * T, x1: Math.min(e.w, Math.ceil(r.x1 / T) * T), y1: Math.min(e.h, Math.ceil(r.y1 / T) * T)}, W = R.w(a);
        jobs.push(self.gear.readLater(x, a).then(function (d) { var l = [], u = new Uint32Array(d.buffer); for (var y = a.y0; y < a.y1; y += T) for (var q = a.x0; q < a.x1; q += T) { var w = Math.min(T, a.x1 - q), h = Math.min(T, a.y1 - y), o = new Uint32Array(w * h), any = 0; for (var j = 0; j < h; j++) { var s = (y - a.y0 + j) * W + q - a.x0, row = u.subarray(s, s + w); o.set(row, j * w); } for (j = 0; j < o.length; j++) if (o[j]) { any = 1; break; } (function (tx, ty) { if (any) l.push(AB.pack(new Uint8Array(o.buffer)).then(function (z) { tiles.push({sheet: id, x: tx, y: ty, d: z}); })); else tiles.push({sheet: id, x: tx, y: ty, d: null}); })(q / T, y / T); } return Promise.all(l); }));
      });
      // 적어 둔 획은 조각들 사이에 (-1, -1)로
      this.art.sheets.forEach(function (s) { var o = now.get(s.id); if (o !== filed.get(s.id)) jobs.push(AB.packLines(o).then(function (z) { tiles.push({sheet: s.id, x: -1, y: -1, d: z}); })); });
      var was = new Map(e.changed); e.changed.clear(); this.art.changed = Date.now(); this.art.thumb = this.thumb(); var art = AB.clone(this.art);
      this.saving = Promise.all(jobs).then(function () { return AB.store.save(art, tiles, gone); }).then(function () { self.saving = null; self.failed = false; self.filed = now; self.tell('save'); }, function (x) { self.filed = filed; was.forEach(function (r, id) { if (e.sheets.has(id)) e.changed.set(id, R.join(e.changed.get(id), r)); }); self.gone = gone.concat(self.gone); self.saving = null; self.unsaved = true; self.failed = true; self.tell('save', x); }); this.tell('save'); return this.saving;
    },
    thumb: function () { var l = this.live; if (this.trip || (this.show && this.show.plan)) return this.art.thumb; if (!l) this.compose(); var c = this.engine.small(this.engine.whole, 420), o = document.createElement('canvas'); o.width = c.width; o.height = c.height; var g = o.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, o.width, o.height); g.drawImage(c, 0, 0); return o.toDataURL('image/jpeg', 0.82); },
    close: function () { clearTimeout(this.timer); this.closeAct(); this.still(); if (this.trip) this.trip.close(); this.closed = true; var nets = this.nets || {}; this.nets = {}; Object.keys(nets).forEach(function (k) { nets[k].body.then(function (b) { if (b) b.close(); }, function () { /* 없던 것 */ }); }); this.past.concat(this.future).forEach(this.forget, this); this.past = []; this.future = []; this.dropPart(); this.dropPlates(); this.engine.close(); },

    // ---- 되돌리기
    step: function (patches, more) { patches = (patches || []).filter(Boolean); this.siftLines(patches); return Object.assign({art: AB.clone(this.art), paths: new Map(this.paths), layer: this.layer, patches: patches}, more || {}); },
    push: function (s) { this.siftLines(); if (!this.acting) this.still(); this.future.forEach(this.forget, this); this.future = []; this.past.push(s); this.trim(); this.later(); this.tell('undo'); },
    forget: function (s) { var g = this.gear; s.patches.forEach(function (p) { p.free(g); }); },
    trim: function () {
      while (this.past.length > 120) this.forget(this.past.shift()); var self = this, chip = 0, bag = 0, i, all = this.past; for (i = all.length - 1; i >= 0; i--) { all[i].patches.forEach(function (p) { chip += p.onChip(); bag += p.inBag(); }); if (bag > AB.room.bag && i < all.length - 3) { all.splice(0, i + 1).forEach(self.forget, self); break; } }
      if (chip > AB.room.chip && !this.stowing) { var p = null; for (i = 0; i < all.length - 2 && !p; i++) p = all[i].patches.find(function (x) { return x.pic && !x.busy; }) || null; if (p) { this.stowing = true; p.stow(this.gear).then(function () { self.stowing = false; if (!self.closed) self.trim(); }); } }
    },
    go: function (from, to) { var self = this; this.job = this.job.then(function () { if (self.closed) return null; self.still(); if (self.talker) self.talker.land(); if (self.liner && self.liner.grab) { self.liner.cancel(); return null; } if (from === 'past' && self.cast && self.cast.pose < 0 && self.cast.bent) { self.straighten(); return null; } if (self.live) { self.cancel(); return null; } if (self.part) { self.settle(from === 'future'); if (from === 'past') return null; } if (self.engine.stage) { self.settle(false); if (from === 'past') return null; } var s = self[from].pop(); if (!s) return null; return self.apply(s).then(function (b) { self[to].push(b); self.trim(); self.later(); self.tell('undo'); self.tell('layers'); self.syncAct(); self.see(); }); }).catch(function (e) { console.error(e); }); return this.job; },
    undo: function () { return this.go('past', 'future'); }, redo: function () { return this.go('future', 'past'); },
    apply: function (s) {
      if (s.full) return this.exchange(s); var self = this, e = this.engine, back = this.step(), now = AB.partsOf(this.art), then = AB.partsOf(s.art);
      now.forEach(function (id) { if (then.indexOf(id) < 0) { var p = e.keep(id); if (p) back.patches.push(p); } }); then.forEach(function (id) { if (now.indexOf(id) < 0) { e.make(id); self.gone = self.gone.filter(function (g) { return g !== id; }); e.mark(id, e.box()); } });
      return s.patches.reduce(function (q, p) { return q.then(function () { return e.swap(p); }).then(function (b) { if (b && now.indexOf(p.id) >= 0) back.patches.push(b); else if (b) b.free(self.gear); p.free(self.gear); }); }, Promise.resolve()).then(function () { now.forEach(function (id) { if (then.indexOf(id) < 0) { e.remove(id); e.changed.delete(id); self.gone.push(id); } }); self.adopt(s); e.touch(e.box()); return back; });
    },
    adopt: function (s) { var n = this.art.strokes, t = this.art.thumb, name = this.art.name; this.art = s.art; this.paths = new Map(s.paths); this.trustLines(); this.art.strokes = n; this.art.thumb = t; this.art.name = name; this.layer = this.index(s.layer) >= 0 ? s.layer : this.art.sheets[this.art.sheets.length - 1].id; if (this.group && !this.folder) this.group = null; if (this.onVeil && !this.veil) this.onVeil = false; },
    // 종이 크기가 바뀌는 일은 모든 레이어를 통째로 바꾼다
    whole: function () { var e = this.engine; return this.step(AB.partsOf(this.art).map(function (id) { return e.keep(id); }), {full: true}); },
    exchange: function (s) { var self = this, back = this.whole(), old = this.engine; this.engine = new AB.Engine(this.gear, s.art.width, s.art.height); this.adopt(s); AB.partsOf(s.art).forEach(function (id) { self.engine.make(id); }); old.close(); return s.patches.reduce(function (q, p) { return q.then(function () { return self.engine.swap(p); }).then(function (b) { if (b) b.free(self.gear); p.free(self.gear); }); }, Promise.resolve()).then(function () { self.rewrite(); self.trustLines(); self.tell('paper'); return back; }); },
    rewrite: function () { var e = this.engine, l = AB.partsOf(this.art); l.forEach(function (id) { e.mark(id, e.box()); }); this.gone = this.gone.concat(l); },

    // ---- 긋기
    paintable: function (whole) {
      if (this.folder && !this.onVeil && !whole) { this.say(AB.T('폴더에는 바로 그릴 수 없습니다. 안에 있는 레이어를 골라 주세요.')); return false; }
      if (!this.folder && !this.sheet.shown) { this.say(AB.T('숨긴 레이어입니다. 눈 단추를 눌러 보이게 해 주세요.')); return false; } if (!AB.seen(this.art, this.folder || this.sheet)) { this.say(AB.T('숨긴 폴더입니다. 폴더의 눈 단추를 눌러 주세요.')); return false; }
      if (this.onVeil && (this.folder || this.sheet).veilOff) { this.say(AB.T('꺼 둔 마스크입니다. 마스크를 켜고 그려 주세요.')); return false; } return true;
    },
    begin: function (c, soft) {
      if (this.live) return false; this.still(); this.settle(true); if (!this.paintable()) return false; var b = AB.copyBrush(this.tip), g = this.art.guide, seed = (Math.random() * 4294967295) >>> 0; b.smooth = Math.min(0.98, Math.max(b.smooth, this.steady)); this.snapped = false; this.soft = !!soft; this.rail = g.stick && g.grid !== 'none' && this.tool !== 'smudge' ? {from: c, way: null} : null;
      var ink = this.tool === 'brush' ? AB.tint(b, this.color, Math.random() * 2 - 1, Math.random() * 2 - 1) : this.color; this.copies = AB.mirrorCopies(g, this.art.width, this.art.height); this.walkers = [new AB.Walker(b, b.size * this.unit, seed, ink)]; this.from = this.copies.map(function () { return null; }); this.tipNow = b; this.live = Object.assign({sheet: this.layer, color: ink, opacity: b.opacity, erase: this.tool === 'eraser', lock: this.sheet.lock, inks: AB.manyInks(b) && this.tool === 'brush'}, this.onVeil ? {sheet: this.target, color: 0, erase: this.tool === 'brush', lock: false, inks: false} : null);
      if (this.tool === 'smudge') this.engine.beginSmudge(this.target); if (this.tool === 'brush' && !this.onVeil) this.used(this.color); this.extend([c]); return true;
    },
    extend: function (l) { if (!this.live || this.snapped) return; var d = [], self = this; l.forEach(function (c) { c = self.along(c); if (c) d = d.concat(self.walkers[0].add(c)); }); this.print(d); },
    along: function (c) { var r = this.rail; if (!r) return c; var x = c.x - r.from.x, y = c.y - r.from.y; if (r.way === null) { if (!x && !y) return c; if (Math.hypot(x, y) <= 14 * this.unit) return null; var w = Math.atan2(y, x), best = 9; AB.guideWays(this.art.guide, r.from, this.art.width, this.art.height).forEach(function (a) { var o = Math.abs(Math.sin(a - w)); if (o < best) { best = o; r.way = a; } }); if (r.way === null) { this.rail = null; return c; } } var t = x * Math.cos(r.way) + y * Math.sin(r.way), o = Object.assign({}, c); o.x = r.from.x + Math.cos(r.way) * t; o.y = r.from.y + Math.sin(r.way) * t; return o; },
    print: function (d) {
      if (!this.live || !d.length) return; var self = this, l = this.live, b = this.tipNow;
      if (this.tool === 'smudge') this.copies.forEach(function (t, i) { var m = i ? d.map(function (x) { return AB.moveDab(x, t); }) : d; self.engine.smudge(m, self.from[i], l.sheet, l.opacity / Math.max(0.05, b.flow), b.hardness, l.lock); self.from[i] = m[m.length - 1]; });
      else { var all = d; this.copies.forEach(function (t, i) { if (i) all = all.concat(d.map(function (x) { return AB.moveDab(x, t); })); }); if (this.art.guide.tile) all = AB.wrapDabs(all, this.art.width, this.art.height); this.engine.stamp(all, b, this.walkers[0].seed, this.unit, b.tip === 12 ? AB.stampOf(this.gear, b.stamp) : null); } this.see();
    },
    // 손을 멈추고 있으면 깨끗한 선이나 도형이 된다
    snap: function () { if (!this.live || this.snapped || this.rail || (this.tool !== 'brush' && this.tool !== 'eraser')) return false; var w = this.walkers[0], f = AB.figure(w.track); if (!f) return false; this.engine.clear(); var force = 0; w.track.forEach(function (c) { force += c.force / w.track.length; }); var n = AB.along(f.points, w.brush, w.size, Math.floor(w.seed * 1000) + 1, force, this.live.color); this.walkers = [n.walker]; this.print(n.dabs); this.snapped = true; this.say(AB.T('도형을 반듯하게 다듬었습니다.')); return true; },
    end: function (tail) { var l = this.live; if (!l) return; if (!this.snapped) this.print(this.walkers[0].end(this.soft && this.tipNow.sizeBy > 0.4 ? tail : null)); this.live = null; var it = this.recall(l), p = this.tool === 'smudge' ? this.engine.endSmudge(l.sheet, true) : this.engine.finish(l); this.done(p, l.sheet, it); },
    cancel: function () { var l = this.live; if (!l) return; this.live = null; if (this.tool === 'smudge') this.engine.endSmudge(l.sheet, false); else this.engine.clear(); this.see(); },
    // it: 방금 한 일을 적은 것. 'bare'면 레이어가 비었다는 뜻
    done: function (p, id, it) { this.see(); if (!p) return; var s = this.step([p]), x = this.art.sheets[this.index(id)]; if (it === 'bare') this.startLines(id); else if (it) this.noteLine(id, it); this.push(s); this.art.strokes++; if (x && (x.place || x.doll)) x.over = true; if (x && (x.words || x.form)) { this.say(AB.T(x.words ? '글자 레이어가 그림으로 바뀌었습니다. 되돌리면 다시 글자로 고칠 수 있습니다.' : '도형 레이어가 그림으로 바뀌었습니다. 되돌리면 다시 도형으로 고칠 수 있습니다.')); delete x.words; delete x.form; this.tell('layers'); } this.tell('small', id); },

    // ---- 채우기
    fill: function (x, y) {
      var self = this, e = this.engine, o = this.pour; if (!this.paintable() || x < 0 || y < 0 || x >= e.w || y >= e.h || this.filling) return Promise.resolve(); this.compose(); this.filling = true; var pic = o.all || this.onVeil ? e.whole : e.sheets.get(this.layer), id = this.target, veil = this.onVeil, c = veil ? 0 : this.color;
      return AB.pour({d: e.gear.read(pic, e.box()), w: e.w, h: e.h, x: Math.floor(x), y: Math.floor(y), tol: Math.round(o.tol * 1.6), only: e.maskBytes, closing: Math.round(o.closing * this.unit), under: Math.round(o.under * 3 * this.unit), all: !o.near}).then(function (a) { self.filling = false; if (!a.r || self.closed || self.engine !== e || !e.sheets.has(id)) return; var how = {sheet: id, color: c, opacity: self.brushOpacity || 1, lock: !veil && self.sheet.lock, erase: veil}, it = self.recallArea(a.m, a.r, how); e.cover(a.m, a.r); self.done(e.finish(how), id, it); if (!veil) self.used(c); }, function () { self.filling = false; });
    },
    paint: function (color) { if (!this.paintable()) return; this.settle(true); var how = {sheet: this.target, color: this.onVeil ? 0 : color === undefined ? this.color : color, opacity: 1, lock: !this.onVeil && this.sheet.lock, erase: this.onVeil}, it = this.recallArea(null, null, how); this.engine.cover(null); this.done(this.engine.finish(how), this.target, it); },
    wipeSheet: function () { if (!this.paintable()) return; this.settle(true); var how = {sheet: this.target, color: 0, opacity: 1, erase: !this.onVeil}, it = this.onVeil ? null : this.engine.mask ? this.recallArea(null, null, how) : 'bare'; this.engine.cover(null); this.done(this.engine.finish(how), this.target, it); },
    // 끌어서 두 색을 잇는다
    slope: function (a, b) { if (!this.paintable()) return false; var v = this.onVeil, f = v ? [0, 0, 0, 0] : AB.rgb(this.color), s = v ? [0, 0, 0, 1] : this.pour.second === 'clear' ? [0, 0, 0, 0] : AB.rgb(this.other); this.trying = 'ramp'; this.engine.ramp(this.target, {a: [a.x, a.y], b: [b.x, b.y], first: f, second: s, flags: (this.pour.mode === 'round' ? 1 : 0) | (v ? 8 : this.sheet.lock ? 2 : 0)}); this.see(); return true; },

    // ---- 고르기
    setMask: function (m) { var old = this.engine.maskBytes; if (this.join !== 'new' && old && m) { var o = new Uint8Array(m.length), i; if (this.join === 'add') for (i = 0; i < m.length; i++) o[i] = Math.max(m[i], old[i]); else if (this.join === 'less') for (i = 0; i < m.length; i++) o[i] = Math.min(old[i], 255 - m[i]); else for (i = 0; i < m.length; i++) o[i] = Math.min(old[i], m[i]); m = o; } else if (this.join === 'less' && !old) m = null; this.engine.setMask(m); this.tell('mask'); this.see(); },
    selectPath: function (draw) { var e = this.engine, c = document.createElement('canvas'); c.width = e.w; c.height = e.h; var g = c.getContext('2d', {willReadFrequently: true}); g.fillStyle = '#fff'; draw(g); var d = g.getImageData(0, 0, e.w, e.h).data, m = new Uint8Array(e.w * e.h); for (var i = 0, k = 3; i < m.length; i++, k += 4) m[i] = d[k]; this.setMask(m); },
    wand: function (x, y) { var self = this, e = this.engine; if (x < 0 || y < 0 || x >= e.w || y >= e.h) { if (this.join === 'new') this.setMask(null); return Promise.resolve(); } this.compose(); return AB.pour({d: e.gear.read(this.pour.all ? e.whole : e.sheets.get(this.layer), e.box()), w: e.w, h: e.h, x: Math.floor(x), y: Math.floor(y), tol: Math.round(this.pour.tol * 1.6), closing: Math.round(this.pour.closing * this.unit), all: !this.pour.near}).then(function (a) { if (self.engine === e) self.setMask(a.m); }); },
    invert: function () { var m = this.engine.maskBytes; if (!m) return; var o = new Uint8Array(m.length); for (var i = 0; i < m.length; i++) o[i] = 255 - m[i]; this.engine.setMask(o); this.tell('mask'); this.see(); },
    unselect: function () { this.settle(true); this.engine.setMask(null); this.tell('mask'); this.see(); }, selectAll: function () { this.engine.setMask(new Uint8Array(this.engine.w * this.engine.h).fill(255)); this.tell('mask'); this.see(); },
    // 레이어에 칠해진 곳만 고르기
    selectPaint: function (id) { var e = this.engine, d = e.gear.read(e.sheets.get(id || this.layer), e.box()), m = new Uint8Array(e.w * e.h); for (var i = 0, k = 3; i < m.length; i++, k += 4) m[i] = d[k]; e.setMask(m); this.tell('mask'); this.see(); },
    erasePart: function () { if (!this.paintable()) return; this.wipeSheet(); },
    split: function (cut) { if (this.folder) { this.paintable(); return; } var e = this.engine, id = this.layer, i = this.index(id); if (!e.mask || !this.room()) return; this.settle(true); var p = e.lift(id); if (!p) { this.say(AB.T('고른 곳에 칠한 것이 없습니다.')); return; } var s = this.step(cut ? [e.keep(id)] : []), n = this.nextTo(AB.newSheet(this.sheet.name + ' ' + AB.T('조각'))); e.make(n.id); this.gear.copy(p.pic, e.sheets.get(n.id)); e.mark(n.id, e.box()); if (cut) { this.gear.copy(p.rest, e.sheets.get(id)); e.mark(id, e.box()); if (this.sheet.place || this.sheet.doll) this.sheet.over = true; } this.gear.drop(p.pic); this.gear.drop(p.rest); this.art.sheets.splice(i + 1, 0, n); this.partLines(s.paths.get(id), cut ? id : null, n.id); this.layer = n.id; this.push(s); this.engine.setMask(null); this.tell('mask'); this.tell('layers'); this.tell('small'); this.see(); },

    // ---- 입체 배경: 둘러보는 동안에는 다른 일을 하지 않는다
    travel: function () { if (this.trip) return this.trip; if (this.live) this.end(); this.closeAct(); this.still(); this.settle(true); this.trip = new AB.Scout(this, this.standing()); this.see(); return this.trip; },
    // 자세 인형과 3D 사물도 같은 자리에서 한다. o: {sheet: 고칠 레이어, things: 사물부터, box: 놓일 자리}
    pose: function (o) { if (this.trip) return this.trip; if (this.live) this.end(); this.closeAct(); this.still(); this.settle(true); this.trip = new AB.Poser(this, o || {}); this.see(); return this.trip; },
    // 고른 곳이 있으면 새 배경, 없으면 이 레이어의 배경이나 하나뿐인 배경을 고친다
    standing: function () { if (this.engine.mask && AB.placeWindow(this)) return null; if (this.sheet.place) return this.sheet.place; var l = this.art.sheets.filter(function (s) { return s.place; }); return l.length && l.every(function (s) { return s.place.pair === l[0].place.pair; }) ? l[0].place : null; },

    // ---- 옮기기 · 크기 · 돌리기
    lift: function () {
      if (this.part) return true; if (!this.paintable(true)) return false; this.still(); this.settle(true); var e = this.engine, f = this.folder, v = this.veil, id = this.target, p, x;
      if (this.onVeil) p = e.mask ? e.lift(id) : e.veilPart(id); else if (f) { id = f.id; x = this.insideOf(f); e.sheets.set(id, x); p = e.lift(id); e.sheets.delete(id); this.gear.drop(x); } else p = e.lift(id);
      if (!p) { this.say(AB.T(this.onVeil ? '고른 곳에 가린 것이 없습니다.' : f ? '이 폴더에는 아직 그린 것이 없습니다.' : '이 레이어에는 아직 그린 것이 없습니다.')); return false; }
      p.id = id; p.what = this.onVeil ? 'veil' : f ? 'folder' : 'sheet'; if (v && !this.onVeil && !e.mask) p.also = e.veilPart(v); this.part = p; this.shift = M.one(); e.move(p, id, this.shift); this.tell('part'); this.see(); return true;
    },
    move: function (m) { if (!this.part) return; this.shift = m; this.engine.move(this.part, this.part.id, m); this.tell('shift'); this.see(); },
    dropPart: function () { var g = this.gear; function free(p) { g.drop(p.pic); if (p.rest) g.drop(p.rest); if (p.also) free(p.also); } if (this.part) free(this.part); this.part = null; },
    flip: function (x) { if (!this.lift()) return; var b = this.part.bounds, c = M.at(this.shift, (b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2); this.move(M.mul(this.shift, M.about(c.x, c.y, x ? [-1, 0, 0, 1, 0, 0] : [1, 0, 0, -1, 0, 0]))); },
    turnPart: function (w) { if (!this.lift()) return; var b = this.part.bounds, c = M.at(this.shift, (b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2); this.move(M.mul(this.shift, M.about(c.x, c.y, M.turn(w)))); },
    fitPart: function () { if (!this.lift()) return; var b = this.part.bounds, w = this.art.width, h = this.art.height, k = Math.min(w / R.w(b), h / R.h(b)); this.move(M.mul(M.mul(M.move(-(b.x0 + b.x1) / 2, -(b.y0 + b.y1) / 2), M.size(k)), M.move(w / 2, h / 2))); },
    // 해 보던 것을 굳히거나 버린다
    settle: function (keep) {
      var e = this.engine; if (this.talker) this.talker.land(); if (this.part) {
        var m = this.shift, still = m[0] === 1 && !m[1] && !m[2] && m[3] === 1 && !m[4] && !m[5], o = this.part, list = o.what === 'sheet' ? [this.sheet] : o.what === 'folder' ? this.inFolder(o.id) : [], p; if (still) keep = false; this.dropPart(); this.shift = M.one();
        if (o.what !== 'folder') p = e.settle(keep); else { e.leave(); p = keep ? this.carryAll(o.id, m) : []; }
        if (p.length) { var was = this.step(p); if (!e.mask) this.carryLines(list.map(function (x) { return x.id; }), m); else if (o.what === 'sheet') this.shiftLines(o.id, m); this.push(was); this.followed(list, m); if (e.mask) this.shiftMask(m); this.tell('small', list.length === 1 ? list[0].id : undefined); this.tell('layers'); } this.tell('part'); this.see(); return;
      }
      if (e.stage) { var q = this.target, y = this.onVeil || this.folder ? {} : this.sheet, s = e.settle(keep && e.stage.id === q); this.trying = null; if (s.length) { this.push(this.step(s)); if (y.place || y.doll) y.over = true; if (y.words || y.form) { delete y.words; delete y.form; } this.tell('small', q); } this.tell('settled'); this.see(); }
    },
    // 점이 옮겨진 레이어들의 글자 · 도형 · 배경 · 인형 · 움직임도 같이 옮긴다
    followed: function (list, m) {
      var e = this.engine, self = this, done = {}; list.forEach(function (x) {
        var q = e.mask ? null : self.actOf(x.id); if (q && !done[q.id] && list.some(function (s) { return s.id === self.leads(q); })) { done[q.id] = true; AB.act.carry(q, m); }
        var t = x.words || x.form; if (t && !e.mask) { t.place = M.mul(t.place, m); self.redraw(x); } else if (t) { delete x.words; delete x.form; } if (x.place) AB.unplace(self.art, x); if (x.doll) { if (e.mask) x.over = true; else x.doll.moved = M.mul(x.doll.moved, m); } });
    },
    shiftMask: function (m) { var e = this.engine, g = this.gear, a = g.picture(e.w, e.h); g.wipe(a); g.paste(e.mask, a, m, 0); var d = g.read(a, e.box()), o = new Uint8Array(e.w * e.h); g.drop(a); for (var i = 0, k = 0; i < o.length; i++, k += 4) o[i] = d[k]; e.setMask(o); this.tell('mask'); },

    // ---- 글자와 도형
    redraw: function (s) { var t = s.words || s.form; if (!t) return; if (t.kind === 'comic') AB.bakeComic(t, this.art, this.unit); var k = Math.min(8, Math.max(0.05, (M.zoom(t.place) + Math.hypot(t.place[2], t.place[3])) / 2)), c = s.words ? AB.drawWords(t, this.unit * k) : AB.drawForm(t, this.unit * k); this.engine.place(c, s.id, M.mul(M.mul(M.move(-c.width / 2, -c.height / 2), M.size(1 / k)), t.place)); this.see(); },
    addThing: function (what, t, name) { if (!this.room()) return null; this.settle(true); var s = this.step(), n = this.nextTo(AB.newSheet(name)); n[what] = t; this.engine.make(n.id); this.art.sheets.splice(this.index(this.layer) + 1, 0, n); this.layer = n.id; this.redraw(n); this.push(s); this.tell('layers'); this.tell('small', n.id); return n; },
    // 고치는 동안에는 되돌리기 한 칸만 쓴다
    editThing: function (f, first) { var s = this.sheet, t = s.words || s.form; if (!t) return; if (first) this.push(this.step([this.engine.keep(s.id)])); f(t); if (s.words) s.name = (t.text || AB.T('글자')).split('\n')[0].slice(0, 24); this.redraw(s); this.later(); this.tell('small', s.id); },

    // ---- 레이어
    limit: function () { return this.limitWith(!!this.reel); },
    limitWith: function (reel) { var a = this.art; return reel ? Math.max(4, Math.min(400, Math.floor(AB.room.layers / (a.width * a.height * 4)) - 10)) : AB.layerLimit(a.width, a.height); },
    room: function (n) { if (AB.partsOf(this.art).length + (n || 1) <= this.limit()) return true; this.say(AB.T(this.reel ? '이 기기에서는 장을 더 만들 수 없습니다. 종이를 작게 하면 더 만들 수 있습니다.' : '이 크기의 종이에서는 레이어를 더 만들 수 없습니다.') + ' (' + this.limit() + ')'); return false; },
    pick: function (id, veil) { veil = !!veil; if (id === this.layer && !this.group && veil === this.onVeil) return; this.settle(true); this.layer = id; this.group = null; this.onVeil = veil && !!this.sheet.veil; if (this.cast && this.cast.act && this.cast.act.sheets.indexOf(id) < 0) this.closeAct(); this.tell('layers'); },
    // 움직이는 것의 첫 레이어. 이것이 옮겨지면 관절도 간다.
    leads: function (a) { var self = this; return a.sheets.find(function (i) { return self.index(i) >= 0; }); },
    freeName: function () { var n = 1, l = this.art.sheets, w = AB.T('레이어') + ' '; while (l.some(function (s) { return s.name === w + n; })) n++; return w + n; },
    // 새 레이어는 고른 레이어와 같은 폴더에
    nextTo: function (n) { var f = this.folder; f = f ? (f.open ? f.id : f.folder) : this.sheet.folder; if (f) n.folder = f; return n; },
    add: function () { if (!this.room()) return; this.settle(true); var s = this.step(), n = this.nextTo(AB.newSheet(this.freeName())); this.engine.make(n.id); this.art.sheets.splice(this.index(this.layer) + 1, 0, n); this.layer = n.id; this.startLines(n.id); this.push(s); this.tell('layers'); this.see(); },
    // 레이어 줄을 바꾸는 일. 없어진 그림은 되돌리기에 담고, patches에는 바꿀 그림의 옛 점들을 미리 담아 준다.
    restack: function (f, patches) {
      this.settle(true); var self = this, e = this.engine, s = this.step(patches), was = AB.partsOf(this.art), at = Math.max(0, this.index(this.layer)), now; f(this.art); AB.tidyFolders(this.art); now = AB.partsOf(this.art);
      was.forEach(function (id) { if (now.indexOf(id) >= 0) return; var p = e.keep(id); if (p && !s.patches.some(function (q) { return q.id === id; })) s.patches.push(p); else if (p) p.free(self.gear); e.remove(id); e.changed.delete(id); self.gone.push(id); });
      if (this.index(this.layer) < 0) this.layer = this.art.sheets[Math.max(0, Math.min(this.art.sheets.length - 1, at - 1))].id; if (this.group && !this.folder) this.group = null; if (this.onVeil && !this.veil) this.onVeil = false; this.push(s); e.touch(e.box()); this.tell('layers'); this.see();
    },
    remove: function (id) {
      var self = this, f = id ? null : this.folder, l = f ? this.inFolder(f.id) : [this.art.sheets[this.index(id || this.layer)]], own = f ? null : this.frameOf(l[0].id); if (own && this.inFolder(own.id).length === 1) { if (!l[0].veil && !l[0].words && !l[0].form) { this.wipeSheet(); this.say(AB.T('이 장의 하나뿐인 레이어라 그림만 지웠습니다. 장을 지우려면 아래의 장을 한 번 더 누르세요.')); return; } this.emptySheet(l[0]); return; } if (l.length < this.art.sheets.length) { this.restack(function (a) { a.sheets = a.sheets.filter(function (s) { return l.indexOf(s) < 0; }); }); return; }
      if (!f && !this.sheet.folder && !this.sheet.veil) { this.wipeSheet(); return; } if (this.reel) { this.dropFrame(); return; } var n = AB.newSheet(AB.T('레이어') + ' 1'); this.restack(function (a) { self.engine.make(n.id); a.sheets = [n]; self.startLines(n.id); });
    },
    duplicate: function () {
      if (this.folder) { this.duplicateFolder(); return; } var o = this.sheet, e = this.engine; if (!this.room(o.veil ? 2 : 1)) return; this.settle(true); var s = this.step(), n = JSON.parse(JSON.stringify(o)); n.id = AB.uid(); if (o.veil) { n.veil = AB.uid(); e.duplicate(o.veil, n.veil); } delete n.place; delete n.flats; if (n.form && n.form.list) n.form.list.forEach(function (x) { x.id = AB.uid(); }); n.name = o.name + ' ' + AB.T('사본'); e.duplicate(o.id, n.id); this.art.sheets.splice(this.index(o.id) + 1, 0, n); this.copyLines(o.id, n.id); this.layer = n.id; this.copyAct(o.id, n.id); this.push(s); this.tell('layers'); this.tell('small'); this.see();
    },
    copyAct: function (from, to) { var a = this.actOf(from); if (a && a.sheets.length === 1) { a = JSON.parse(JSON.stringify(a)); a.id = AB.uid(); a.sheets = [to]; this.art.acts.push(a); } },
    order: function (id, to) { var i = this.index(id), l = this.art.sheets; to = Math.max(0, Math.min(l.length - 1, to)); if (i === to || i < 0) return; this.settle(true); this.push(this.step()); var x = l.splice(i, 1)[0]; l.splice(to, 0, x); this.engine.touch(this.engine.box()); this.tell('layers'); this.see(); },
    // 이름 · 보이기 · 불투명도처럼 점을 바꾸지 않는 것
    change: function (id, f, first) { if (first !== false) this.push(this.step()); f(this.art.sheets[this.index(id)]); this.engine.touch(this.engine.box()); this.later(); this.tell('layers'); this.see(); },
    changeArt: function (f, first) { if (first !== false) this.push(this.step()); f(this.art); this.engine.touch(this.engine.box()); this.later(); this.tell('layers'); this.see(); },
    merged: function (list, folders) { var e = this.engine; e.touch(e.box()); e.compose({paperShown: false, sheets: list, folders: folders}, null); var x = this.gear.picture(e.w, e.h); this.gear.copy(e.whole, x); e.touch(e.box()); return x; },
    // 합친 것을 a에 굳힌다. 마스크는 그림에 녹는다.
    pressed: function (a, x) { var e = this.engine; this.gear.copy(x, e.sheets.get(a.id)); this.gear.drop(x); e.mark(a.id, e.box()); delete a.words; delete a.form; delete a.doll; delete a.veil; delete a.veilOff; AB.unplace(this.art, a); },
    mergeDown: function () {
      if (this.folder) { this.mergeFolder(); return; } this.settle(true); var i = this.index(this.layer), b = this.art.sheets[i], a = this.art.sheets[i - 1], e = this.engine, self = this; if (!a || (b.folder && !AB.within(this.art, a, b.folder))) { if (b.folder) this.say(AB.T('폴더 안에서 맨 아래 레이어입니다.')); return; }
      if (a.folder !== b.folder) { this.say(AB.T('아래가 폴더입니다. 폴더를 먼저 하나로 합쳐 주세요.')); return; } var x = this.merged([Object.assign({}, a, {opacity: 1, blend: 0, clip: false, shown: true}), Object.assign({}, b, {clip: b.clip && !a.clip, shown: true})]);
      var both = this.joinLines(a, b); this.restack(function (art) { self.pressed(a, x); AB.unplace(art, b); art.sheets.splice(i, 1); self.layer = a.id; if (both) self.setLines(a.id, both.l, both.off); }, [e.keep(a.id)]); this.tell('small', a.id);
    },
    // 모두 지우고 빈 레이어 하나로
    startOver: function () { var self = this, n = AB.newSheet(AB.T('레이어') + ' 1'); this.closeAct(); this.still(); this.restack(function (a) { self.engine.make(n.id); self.startLines(n.id); a.sheets = [n]; delete a.folders; self.layer = n.id; }); this.tell('small'); this.tell('reel'); },
    // 이 레이어 자리에 빈 레이어를
    emptySheet: function (s) { var self = this, n = AB.newSheet(AB.T('그림')); if (s.folder) n.folder = s.folder; this.restack(function (a) { self.engine.make(n.id); self.startLines(n.id); a.sheets.splice(a.sheets.indexOf(s), 1, n); self.layer = n.id; }); this.tell('small', n.id); },
    flatten: function () { if (this.reel) { this.pressFrame(); return; } this.settle(true); if (AB.partsOf(this.art).length < 2) return; var self = this, e = this.engine, x = this.merged(this.art.sheets, this.art.folders), n = AB.newSheet(AB.T('합친 그림')); this.restack(function (a) { e.make(n.id); self.gear.copy(x, e.sheets.get(n.id)); self.gear.drop(x); e.mark(n.id, e.box()); a.sheets = [n]; self.layer = n.id; }); this.tell('small', n.id); },

    // ---- 색 고치기 · 효과 · 밀기
    tune: function (v) { if (!this.paintable()) return; this.still(); this.trying = 'tune'; this.engine.tune(this.target, Object.assign({}, v, {blur: v.blur * this.unit})); this.see(); },
    effect: function (v) { if (!this.paintable()) return; this.still(); this.trying = 'effect'; this.engine.effect(this.target, v); this.see(); },
    bend: function (p, q) { if (!this.paintable()) return; var w = this.warp, l = [], size = w.size * this.unit, n = 1; if (w.mode === 0 && q) { var d = Math.hypot(p.x - q.x, p.y - q.y); if (d < 0.2) return; n = Math.max(1, Math.min(24, Math.ceil(d / (size * 0.12)))); for (var i = 1; i <= n; i++) l.push({at: [q.x + (p.x - q.x) * i / n, q.y + (p.y - q.y) * i / n], push: [(p.x - q.x) / n, (p.y - q.y) / n], size: size, strength: w.force, mode: 0}); } else if (w.mode) l.push({at: [p.x, p.y], push: [0, 0], size: size, strength: w.force * (w.mode > 2 && w.mode < 5 ? 0.06 : w.mode === 5 ? 0.12 : 0.045), mode: w.mode}); if (l.length) { this.trying = 'warp'; this.engine.bend(this.target, l); this.see(); } },

    // ---- 종이
    // how: {w, h, m: 옛 점 → 새 점}. 글자와 도형은 새 크기로 다시 그린다.
    remake: function (w, h, m) {
      this.closeAct(); this.still(); this.settle(true); this.unselectQuiet(); var s = this.whole(), old = this.engine, self = this, u = this.unit, n = new AB.Engine(this.gear, w, h); AB.partsOf(this.art).forEach(function (id) { n.make(id); var v = self.index(id) < 0; if (v) self.gear.wipe(n.sheets.get(id), null, [0, 0, 0, old.edge(id)]); self.gear.paste(old.sheets.get(id), n.sheets.get(id), m, v ? 0 : 1); }); this.art.width = w; this.art.height = h; this.engine = n; old.close();
      var k = u / this.unit; this.art.sheets.forEach(function (x) { var t = x.words || x.form; if (t) { t.place = M.mul(M.mul(M.size(k), t.place), m); self.redraw(x); } if (x.place) AB.carryPlace(x.place, m); if (x.doll) x.doll.moved = M.mul(x.doll.moved, m); }); (this.art.acts || []).forEach(function (a) { AB.act.carry(a, m); }); this.rewrite(); this.trustLines(); this.carryLines(Array.from(this.paths.keys()), m); this.push(s); this.tell('paper'); this.tell('layers'); this.tell('small'); this.see();
    },
    unselectQuiet: function () { this.engine.setMask(null); this.tell('mask'); },
    resize: function (w, h) { this.remake(w, h, M.size(w / this.art.width, h / this.art.height)); }, crop: function (x, y, w, h) { this.remake(w, h, M.move(-x, -y)); },
    turnPaper: function (right) { var w = this.art.width, h = this.art.height; this.remake(h, w, right ? [0, 1, -1, 0, h, 0] : [0, -1, 1, 0, 0, w]); }, flipPaper: function (x) { var w = this.art.width, h = this.art.height; this.remake(w, h, x ? [-1, 0, 0, 1, w, 0] : [1, 0, 0, -1, 0, h]); },
    trimBox: function () { this.settle(true); var x = this.merged(this.art.sheets, this.art.folders), r = this.engine.bounds(x); this.gear.drop(x); return r; },

    // ---- 들여오기와 내보내기
    bring: function (img, name) { if (!this.room()) return; this.settle(true); var w = img.width, h = img.height, W = this.art.width, H = this.art.height, k = Math.min(1, W / w, H / h), c = img, s = this.step(), n = this.nextTo(AB.newSheet(name || AB.T('사진'))); if (Math.max(w, h) > this.gear.most || k < 0.5) { c = document.createElement('canvas'); c.width = Math.round(w * k); c.height = Math.round(h * k); var g = c.getContext('2d'); g.imageSmoothingQuality = 'high'; g.drawImage(img, 0, 0, c.width, c.height); k = 1; } this.engine.make(n.id); this.engine.place(c, n.id, M.mul(M.size(k), M.move((W - c.width * k) / 2, (H - c.height * k) / 2))); this.art.sheets.splice(this.index(this.layer) + 1, 0, n); this.layer = n.id; this.push(s); this.tell('layers'); this.tell('small', n.id); this.use('move'); this.lift(); this.see(); },
    // 완성된 그림을 캔버스로. clear면 종이 없이.
    canvas: function (clear, scale) { this.settle(true); var e = this.engine, a = this.art, d; if (clear) { var x = this.merged(a.sheets, a.folders); d = e.gear.read(x, e.box()); this.gear.drop(x); this.compose(); } else { this.compose(); d = e.gear.read(e.whole, e.box()); } var c = AB.toCanvas(d, e.w, e.h, clear ? undefined : '#fff'); if (scale && scale !== 1) { var o = document.createElement('canvas'); o.width = Math.max(1, Math.round(e.w * scale)); o.height = Math.max(1, Math.round(e.h * scale)); var g = o.getContext('2d'); g.imageSmoothingQuality = 'high'; g.drawImage(c, 0, 0, o.width, o.height); return o; } return c; },
    psd: function () {
      this.settle(true); this.compose(); var e = this.engine, g = this.gear, box = e.box(), plates = [], shots = this.frames(); if (this.art.paperShown) { var c = AB.rgb(this.art.paper), d = new Uint8Array(e.w * e.h * 4), u = new Uint32Array(d.buffer); new Uint8Array(d.buffer, 0, 4).set([c[0] * 255, c[1] * 255, c[2] * 255, 255]); u.fill(u[0]); plates.push({name: AB.T('종이'), blend: 0, opacity: 1, shown: true, clip: false, lock: false, r: box, d: d}); }
      function plate(s, more) { return Object.assign({name: s.name, blend: s.blend, opacity: s.opacity, shown: s.shown, clip: s.clip, lock: s.lock, veil: s.veil ? {d: g.read(e.sheets.get(s.veil), box), off: !!s.veilOff} : null}, more); }
      (function put(l) { l.forEach(function (n) { var s = n.sheet, f = n.folder, x; if (s) { x = e.sheets.get(s.id); plates.push(plate(s, {r: e.bounds(x), d: g.read(x, box)})); return; } plates.push({name: '</Layer group>', blend: 0, opacity: 1, shown: true, part: 3}); put(n.kids); plates.push(plate(f, {name: f.name || (shots.indexOf(f) < 0 ? '' : AB.T('장') + ' ' + (shots.indexOf(f) + 1)), part: f.open ? 1 : 2})); }); })(AB.layerTree(this.art.sheets, this.art.folders)); return AB.writePSD(e.w, e.h, plates, g.read(e.whole, box));
    }
  };
  AB.Easel = Easel;

  // PSD를 새 그림으로
  AB.artFromPSD = function (gear, p, name) {
    var a = AB.newArt(p.w, p.h, name), most = AB.layerLimit(p.w, p.h), have = 0, l = [], into = {}; a.sheets = []; if (p.folders && p.folders.length) a.folders = p.folders.map(function (f) { var o = AB.newFolder(f.name.slice(0, 60)); ['shown', 'opacity', 'blend', 'clip', 'open'].forEach(function (k) { o[k] = f[k]; }); into[f.n] = o; return o; });
    if (a.folders) p.folders.forEach(function (f, i) { if (into[f.folder]) a.folders[i].folder = into[f.folder].id; if (f.veil && have < most) { have++; a.folders[i].veil = AB.uid(); l.push([a.folders[i].veil, f.veil]); if (f.veil.off) a.folders[i].veilOff = true; } });
    p.layers.forEach(function (x) { if (have + (x.veil ? 2 : 1) > most) return; var s = AB.newSheet(x.name.slice(0, 60)); s.shown = x.shown; s.opacity = x.opacity; s.blend = x.blend; s.clip = x.clip; s.lock = x.lock; if (into[x.folder]) s.folder = into[x.folder].id; a.sheets.push(s); l.push([s.id, x]); have++; if (x.veil) { s.veil = AB.uid(); if (x.veil.off) s.veilOff = true; l.push([s.veil, x.veil]); have++; } }); if (!a.sheets.length) a.sheets.push(AB.newSheet(AB.T('레이어') + ' 1')); AB.tidyFolders(a);
    a.paperShown = false; var e = new Easel(gear, a), parts = AB.partsOf(a); l.forEach(function (n) { if (parts.indexOf(n[0]) < 0) return; e.engine.make(n[0]); var x = n[1]; if (x.edge) gear.wipe(e.engine.sheets.get(n[0]), null, [0, 0, 0, 1]); if (!x.w || !x.h) { e.engine.mark(n[0], e.engine.box()); return; } if (x.edge !== undefined) { var t = gear.picture(x.w, x.h); gear.write(t, {x0: 0, y0: 0, x1: x.w, y1: x.h}, x.d); gear.paste(t, e.engine.sheets.get(n[0]), M.move(x.x, x.y), 0); gear.drop(t); e.engine.mark(n[0], e.engine.box()); return; } e.engine.place(AB.toCanvas(x.d, x.w, x.h), n[0], M.move(x.x, x.y)); }); e.unsaved = true; return e.save().then(function () { e.close(); return a; });
  };

  // 내가 만든 붓 끝(그림)
  var stamps = {};
  AB.stampOf = function (gear, data) { if (!data) return null; var s = stamps[data]; if (s && s.gear === gear) return s.pic; stamps[data] = {gear: gear, pic: null}; var i = new Image(); i.onload = function () { var c = document.createElement('canvas'); c.width = c.height = 256; var g = c.getContext('2d'); g.drawImage(i, 0, 0, 256, 256); stamps[data].pic = gear.from(c); }; i.src = data; return null; };
})();
