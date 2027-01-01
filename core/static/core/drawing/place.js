/* ABCHICKEND DRAWING 웹판 - 입체 배경: 장소 안을 걸어 다니며 보고, 그 모습을 그림 뒤에 놓는다.
   장소의 모양은 places.bin(WebAssembly)이 만들고 stager.js가 만화처럼 그린다. 모두 이 브라우저 안에서 한다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, M = AB.M, R = AB.R, T = AB.T, RAD = Math.PI / 180;
  function clamp(v, a, b) { return Math.min(b, Math.max(a, v)); }

  // ---------------------------------------------------------------- 장소의 목록(places.js)
  var byId = {}; AB.places.forEach(function (p, i) { p.n = i; byId[p.id] = p; });
  AB.placeName = function (p) { return AB.lang === 'en' ? p.en : p.ko; };
  AB.placeGroups = ['학교', '집', '동네', '가게와 일터', '오가는 길', '자연', '운동과 놀이', '옛날과 상상'];
  AB.hours = [[0, '낮', 'sun'], [1, '저녁', 'dusk'], [2, '밤', 'moon']]; AB.seasons = [[0, '봄', 'flower'], [1, '여름', 'tree'], [2, '가을', 'leaf'], [3, '겨울', 'flake']];
  AB.weathers = [[0, '맑음', 'sun'], [1, '비', 'rain'], [2, '눈', 'flake'], [3, '안개', 'fog'], [4, '꽃잎', 'flower']]; AB.placeStyles = [[0, '색'], [1, '옅은 색'], [2, '회색'], [3, '망점'], [4, '선만']];

  // ---------------------------------------------------------------- 어디에서 어떻게 보는지. 레이어에 남아 나중에 다시 고칠 수 있다.
  function Shot() {}
  var FIRST = {place: 'classroom', x: 0, y: 1.5, z: 0, turn: 0, tilt: 0, lens: 58, hour: 0, season: 1, weather: 0, style: 0, lamps: true, clouds: 0.5, line: 3.2, ink: 0x23202E, hand: 0.35, straight: false, sky: true, words: 'ko', orb: null, orbAt: null, pair: '', box: null, cut: ''};
  var LIMITS = {x: [-400, 400], y: [-50, 200], z: [-400, 400], turn: [-360, 360], tilt: [-70, 70], lens: [18, 100], hour: [0, 2], season: [0, 3], weather: [0, 4], style: [0, 4], clouds: [0, 1], line: [1, 10], ink: [0, 0xFFFFFF], hand: [0, 1]}, WHOLE = {hour: 1, season: 1, weather: 1, style: 1, ink: 1};
  AB.newShot = function (id, n) { var s = Object.assign(new Shot(), FIRST), p; s.place = byId[id] ? id : FIRST.place; p = s.spot; s.season = p.season; s.hour = p.hour; s.weather = p.weather; s.stand(p.eyes[Math.min(n || 0, p.eyes.length - 1)]); s.words = AB.keep.get('placeWords', AB.lang === 'en' ? 'en' : 'ko'); return s; };
  // 저장된 것이나 다른 곳에서 온 것을 믿을 수 있는 값으로
  AB.tidyShot = function (o) {
    if (!o || !byId[o.place]) return null; var s = AB.newShot(o.place), k; for (k in LIMITS) if (typeof o[k] === 'number' && isFinite(o[k])) { s[k] = clamp(o[k], LIMITS[k][0], LIMITS[k][1]); if (WHOLE[k]) s[k] = Math.round(s[k]); }
    ['lamps', 'straight', 'sky'].forEach(function (k) { if (typeof o[k] === 'boolean') s[k] = o[k]; }); if (typeof o.words === 'string' && o.words.length < 8) s.words = o.words; if (typeof o.orb === 'boolean') s.orb = o.orb; if (typeof o.orbAt === 'number' && isFinite(o.orbAt)) s.orbAt = o.orbAt; s.pair = String(o.pair || '').replace(/[^\w-]/g, '').slice(0, 60);
    if (Array.isArray(o.box) && o.box.length === 4 && o.box.every(function (v) { return typeof v === 'number' && isFinite(v); }) && o.box[2] >= 8 && o.box[3] >= 8) { s.box = o.box.map(Math.round); if (typeof o.cut === 'string' && /^data:image\/png;base64,/.test(o.cut)) s.cut = o.cut; } return s;
  };
  function vec(a, b, k) { return [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k]; } function dot(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; } function mul(a, k) { return [a[0] * k, a[1] * k, a[2] * k]; } function plus(a, k) { return [a[0] + k, a[1] + k, a[2] + k]; }
  Shot.prototype = {
    get spot() { return byId[this.place]; },
    copy: function () { return Object.assign(new Shot(), this); },
    stand: function (e) { this.x = e[0]; this.y = e[1]; this.z = e[2]; this.turn = e[3]; this.tilt = e[4]; this.lens = e[5]; },
    // 준비된 자리 가운데 몇 번째인지. 움직였으면 -1
    eye: function () { var s = this; return this.spot.eyes.findIndex(function (e) { return e[0] === s.x && e[1] === s.y && e[2] === s.z && e[3] === s.turn && e[4] === s.tilt; }); },
    // 봄에는 꽃잎, 가을에는 잎이 진다. 창도 하늘도 없는 곳에는 철과 날씨가 없다.
    settle: function () { var p = this.spot; if (!p.weathers) { this.season = p.season; this.weather = p.weather; } if (this.weather === 4 && this.season !== 0 && this.season !== 2) this.weather = 0; },
    orbMay: function () { return this.spot.weathers && this.hour !== 0 && (this.weather === 0 || this.weather === 4); },
    orbSeen: function () { return this.orbMay() && (this.orb === null ? this.hour === 2 || this.spot.group === 5 : this.orb); },
    orbWay: function () { var a = (this.orbAt === null ? this.spot.eyes[0][3] - 15 : this.orbAt) * RAD, h = (this.hour === 2 ? 18 : 7.5) * RAD; return [-Math.sin(a) * Math.cos(h), Math.sin(h), -Math.cos(a) * Math.cos(h)]; },
    white: function () { return this.spot.weathers && (this.season === 3 || this.weather === 2); },
    axes: function () { var a = this.turn * RAD, b = this.tilt * RAD, f = [-Math.sin(a) * Math.cos(b), Math.sin(b), -Math.cos(a) * Math.cos(b)], r = [Math.cos(a), 0, -Math.sin(a)]; return [r, [r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0]], f]; },
    // 오른쪽, 위, 앞으로 몇 미터. 벽은 지나지 못한다.
    walk: function (right, up, on) {
      function stay(v, by, l, h) { return Math.min(Math.max(h, v), Math.max(Math.min(l, v), v + by)); }
      var a = this.turn * RAD, w = this.spot.walk; this.x = stay(this.x, Math.cos(a) * right - Math.sin(a) * on, w[0], w[3]); this.z = stay(this.z, -Math.sin(a) * right - Math.cos(a) * on, w[2], w[5]); this.y = stay(this.y, up, w[1], w[4]);
    },
    look: function (dx, dy) { this.turn = (this.turn + dx) % 360; this.tilt = clamp(this.tilt + dy, -70, 70); },
    // 앞으로 곧게 뻗은 선이 만나는 곳(그림의 몇 분의 몇). 그림 밖이면 null
    vanishing: function (w, h) {
      var t = Math.tan(this.lens * RAD / 2), k = Math.sqrt(w / h), tx = t * k, ty = t / k, a = this.turn * RAD, x = this.axes(), r = x[0], u = x[1], f = x[2], shift = 0; if (this.straight && Math.abs(this.tilt) < 60) { shift = Math.tan(this.tilt * RAD); f = [-Math.sin(a), 0, -Math.cos(a)]; u = [0, 1, 0]; r = [Math.cos(a), 0, -Math.sin(a)]; }
      return [[0, 0, -1], [0, 0, 1], [1, 0, 0], [-1, 0, 0]].map(function (d) { var z = dot(d, f); return z > 0.05 ? {x: (dot(d, r) / z / tx + 1) / 2, y: (1 - (dot(d, u) / z - shift) / ty) / 2} : null; }).filter(function (p) { return p && p.x >= 0 && p.x <= 1 && p.y >= 0 && p.y <= 1; }).sort(function (p, q) { return Math.hypot(p.x - 0.5, p.y - 0.5) - Math.hypot(q.x - 0.5, q.y - 0.5); })[0] || null;
    },
    // 빛의 색. 수는 빨강 · 초록 · 파랑의 몫이다.
    light: function () {
      var p = this.spot, i = p.inside, l;
      if (this.hour === 0) l = {beam: i ? [-0.84, 0.44, -0.3] : [0.3, 0.78, 0.54], power: 1, light: i ? [1.2, 1.14, 1] : [1.05, 1.02, 0.96], shade: i ? [0.96, 0.955, 0.985] : [0.66, 0.71, 0.86], zenith: [0.33, 0.6, 0.93], horizon: [0.79, 0.91, 0.98], haze: [0.8, 0.9, 0.98], thick: i ? 0.001 : 0.0065};
      else if (this.hour === 1) l = {beam: i ? [-0.88, 0.3, -0.34] : [0.34, 0.5, 0.8], power: 1, light: [1.12, 0.84, 0.6], shade: i ? [0.86, 0.72, 0.735] : [0.58, 0.49, 0.68], zenith: [0.38, 0.42, 0.74], horizon: [1, 0.71, 0.5], haze: [0.98, 0.7, 0.58], thick: i ? 0.001 : 0.009};
      else { var on = this.lamps && i; l = {beam: i ? [-0.8, 0.5, -0.3] : [0.4, 0.8, 0.4], power: on ? 0 : 0.5, light: on ? [0.95, 0.92, 0.88] : [0.5, 0.58, 0.86], shade: on ? [0.82, 0.8, 0.84] : [0.27, 0.31, 0.5], zenith: [0.05, 0.08, 0.2], horizon: [0.17, 0.21, 0.42], haze: [0.13, 0.17, 0.34], thick: i ? 0.001 : 0.007}; }
      if (p.space) { l.zenith = [0.03, 0.04, 0.09]; l.horizon = [0.06, 0.07, 0.16]; l.haze = [0.05, 0.06, 0.12]; l.thick = 0; return l; }
      // 앞에 낮게 뜬 해는 모든 것을 뒤에서 비춘다
      if (!i && this.hour === 1 && this.orbSeen()) { var o = this.orbWay(); l.beam = [o[0], 0.42, o[2]]; l.shade = [0.62, 0.48, 0.62]; l.light = [1.2, 0.86, 0.56]; l.horizon = [1, 0.74, 0.47]; }
      function grey(v, k, to) { var g = dot(v, [0.3, 0.59, 0.11]) * (to === undefined ? 1 : to); return vec(mul(v, 1 - k), [g * 0.96, g, g * 1.05], k); } var k, night = this.hour === 2;
      if (this.weather === 1) { l.power *= i ? 0.12 : 0.1; k = night ? 0.4 : 0.7; l.shade = plus(grey(l.shade, k, 1.02), i ? 0 : 0.03); l.light = mul(l.shade, 1.12); l.zenith = grey(l.zenith, k, 0.86); l.horizon = grey(l.horizon, k, 0.84); l.haze = grey(l.haze, k, 0.86); l.thick = i ? 0.004 : l.thick * 2.1; }
      else if (this.weather === 2) { l.power *= 0.25; k = night ? 0.35 : 0.6; l.shade = plus(grey(l.shade, k, 1.1), i ? 0 : 0.05); l.light = mul(l.shade, 1.12); l.zenith = grey(l.zenith, k, 1.12); l.horizon = grey(l.horizon, k, 0.98); l.haze = grey(l.haze, k, 0.99); l.thick = i ? 0.006 : l.thick * 2.6; }
      else if (this.weather === 3) { l.power *= 0.15; k = night ? 0.35 : 0.55; l.shade = plus(grey(l.shade, k, 1.12), i ? 0 : 0.04); l.light = mul(l.shade, 1.1); l.haze = grey(l.haze, k, 0.97); l.horizon = l.haze; l.zenith = vec(mul(grey(l.zenith, k, 1.15), 0.45), l.haze, 0.55); l.thick = i ? 0.03 : l.thick * 9; }
      return l;
    }
  };
  // 종이가 바뀌면 칸도 따라간다
  AB.carryPlace = function (s, m) { if (!s.box) return; var b = s.box, p = M.at(m, b[0], b[1]), q = M.at(m, b[0] + b[2], b[1] + b[3]); s.box = [Math.min(p.x, q.x), Math.min(p.y, q.y), Math.abs(q.x - p.x), Math.abs(q.y - p.y)].map(Math.round); if (m[1] || m[0] < 0 || m[3] < 0) s.cut = ''; };
  // 레이어를 합치거나 옮기면 더는 고칠 수 있는 배경이 아니다
  AB.unplace = function (art, s) { var p = s && s.place && s.place.pair; if (p) art.sheets.forEach(function (x) { if (x.place && x.place.pair === p) delete x.place; }); };

  // ---------------------------------------------------------------- 장소를 짓는 일꾼
  function Mill() { this.w = null; this.busy = null; this.next = null; }
  Mill.prototype = {
    ask: function (q) { var self = this; return new Promise(function (yes, no) { if (self.next) self.next.no(new Error('old')); self.next = {q: q, yes: yes, no: no}; self.step(); }); },
    step: function () {
      if (this.busy || !this.next) return; var self = this, j = this.busy = this.next; this.next = null; function done(f, v) { if (self.busy !== j) return; self.busy = null; f(v); self.step(); }
      if (!this.w) { try { this.w = new Worker(AB.placeFiles.worker); } catch (e) { done(j.no, e); return; } } this.w.onmessage = function (e) { if (e.data.error) done(j.no, new Error(e.data.error)); else done(j.yes, e.data); }; this.w.onerror = function (e) { e.preventDefault(); self.stop(); done(j.no, new Error(e.message || 'worker')); };
      this.w.postMessage(Object.assign({files: AB.placeFiles}, j.q));
    },
    stop: function () { if (this.w) this.w.terminate(); this.w = null; }
  };
  var mill = new Mill();

  // 간판의 글자를 큰 종이 한 장에 적는다
  var FACE = '-apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Malgun Gothic", "Noto Sans KR", "Segoe UI", Roboto, sans-serif';
  AB.placeSigns = function (l) {
    var c = document.createElement('canvas'), W = 2048, H = l.length ? 2048 : 4, g; c.width = W; c.height = H; g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, W, H); g.textAlign = 'left'; g.textBaseline = 'alphabetic';
    function box(s, z) { g.font = '700 ' + z + 'px ' + FACE; var m = g.measureText(s), a = m.actualBoundingBoxLeft, b = m.actualBoundingBoxRight, u = m.actualBoundingBoxAscent, d = m.actualBoundingBoxDescent; return {w: a + b, h: u + d, x: (b - a) / 2, y: (d - u) / 2}; }
    l.forEach(function (b) {
      var text = b[0], x = b[3], y = b[4], w = b[5], h = b[6], up = !!b[7]; g.fillStyle = AB.hex(b[2]); g.fillRect(x - 2, y - 2, w + 4, h + 4); if (!text) return; g.save(); g.beginPath(); g.rect(x, y, w, h); g.clip(); g.translate(x + w / 2, y + h / 2); g.fillStyle = AB.hex(b[1]);
      if (up && /[⺀-￿]/.test(text)) { var one = Array.from(text.replace(/[ \n]/g, '')), step = Math.min(h * 0.92 / one.length, w * 1.05), z = Math.min(step * 0.9, w * 0.76); one.forEach(function (s, i) { var k = box(s, z); g.fillText(s, -k.x, (i - (one.length - 1) / 2) * step - k.y); }); }
      else { var long = up ? h : w, high = up ? w : h, rows = text.split('\n'), row = high * 0.9 / rows.length; if (up) g.rotate(Math.PI / 2); rows.forEach(function (s, i) { var k = box(s, 100); if (!(k.w > 0 && k.h > 0)) return; k = box(s, Math.min(long * 0.88 / k.w, row * 0.74 / k.h) * 100); g.fillText(s, -k.x, (i - (rows.length - 1) / 2) * row - k.y); }); }
      g.restore();
    }); return c;
  };

  // ---------------------------------------------------------------- 고른 칸: 네모와 그 테두리
  // 칸 안에 그려 둔 것이 구멍이 되지 않게 메우고, 가장자리는 둘레의 선 밑으로 조금 들어간다.
  AB.placeWindow = function (easel) {
    var e = easel.engine, m = e.maskBytes, w = e.w, h = e.h, x0 = w, x1 = -1, y0 = h, y1 = -1, x, y, i; if (!m) return null; for (y = 0; y < h; y++) for (x = 0, i = y * w; x < w; x++, i++) if (m[i] > 127) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; y1 = y; } if (x1 - x0 < 15 || y1 - y0 < 15) return null;
    var full = true; for (y = y0; full && y <= y1; y++) for (x = x0; x <= x1; x++) if (m[y * w + x] <= 127) { full = false; break; } if (full) return x0 === 0 && y0 === 0 && x1 === w - 1 && y1 === h - 1 ? null : {box: [x0, y0, x1 - x0 + 1, y1 - y0 + 1], cut: ''};
    x0 = Math.max(0, x0 - 6); y0 = Math.max(0, y0 - 6); x1 = Math.min(w - 1, x1 + 6); y1 = Math.min(h - 1, y1 + 6); var a = x1 - x0 + 1, b = y1 - y0 + 1, o = new Uint8Array(a * b), l = new Int32Array(a * b), n = 0; for (y = 0; y < b; y++) for (x = 0; x < a; x++) if (m[(y + y0) * w + x + x0] > 127) o[y * a + x] = 255; function add(i) { if (o[i] === 0) { o[i] = 1; l[n++] = i; } } for (x = 0; x < a; x++) { add(x); add((b - 1) * a + x); } for (y = 0; y < b; y++) { add(y * a); add(y * a + a - 1); }
    while (n) { i = l[--n]; x = i % a; if (x > 0) add(i - 1); if (x < a - 1) add(i + 1); if (i >= a) add(i - a); if (i < a * (b - 1)) add(i + a); }
    var d = new Uint8Array(a * b * 4); for (i = 0; i < a * b; i++) if (o[i] !== 1) d[i * 4] = d[i * 4 + 1] = d[i * 4 + 2] = d[i * 4 + 3] = 255; var g = easel.gear, p = g.picture(a, b); g.write(p, {x0: 0, y0: 0, x1: a, y1: b}, d); var q = g.widen(p, 5); d = g.read(q, {x0: 0, y0: 0, x1: a, y1: b}); g.drop(p); g.drop(q); return {box: [x0, y0, a, b], cut: AB.toCanvas(d, a, b).toDataURL('image/png')};
  };

  // ---------------------------------------------------------------- 둘러보기: 책상 위의 종이에 바로 보여 준다
  var PAINT = '~paint', LINES = '~lines';
  function Scout(easel, was) {
    var g = easel.gear, e = easel.engine, s = was ? AB.tidyShot(was) : null, w = s ? null : AB.placeWindow(easel), k = AB.keep; this.easel = easel; this.gear = g; this.old = !!s; this.own = {}; this.shot = s || AB.newShot(k.get('place', 'classroom')); if (w) { this.shot.box = w.box; this.shot.cut = w.cut; } if (!s) { var l = k.get('placeLook', {}), t = AB.tidyShot(Object.assign({}, this.shot, l)); if (t) { t.stand(t.spot.eyes[0]); this.shot = t; } } else { var p = s.spot; ['hour', 'season', 'weather'].forEach(function (n) { if (s[n] !== p[n]) this.own[n] = s[n]; }, this); }
    this.stager = g.stager || (g.stager = new AB.Stager(g)); this.split = k.get('placeSplit', true); this.front = true; this.follow = false; this.above = false; this.ready = false; this.busy = false; this.gone = false; this.dirty = false; this.most = AB.room.phone ? 760 : 1100; this.calm = AB.room.phone ? 1500 : 1900; this.turn = 0; this.small = null; this.cut = null; this.moving = 0; this.on = {};
    e.make(PAINT); e.make(LINES); if (this.shot.cut) this.loadCut(); this.painted = this.mine().some(function (x) { return x.over; }); this.covered = !s && this.hides(); this.above = this.covered; this.build();
  }
  Scout.prototype = {
    when: function (n, f) { this.on[n] = f; return this; }, tell: function (n, v) { if (this.on[n]) this.on[n](v); },
    area: function () { var b = this.shot.box, a = this.easel.art; return b ? {x0: Math.max(0, b[0]), y0: Math.max(0, b[1]), x1: Math.min(a.width, b[0] + b[2]), y1: Math.min(a.height, b[1] + b[3])} : {x0: 0, y0: 0, x1: a.width, y1: a.height}; },
    loadCut: function () { var self = this, i = new Image(), b = this.shot.box; i.onload = function () { if (self.gone) return; var g = self.gear, e = self.easel.engine, x = g.from(i); self.cut = g.picture(e.w, e.h); g.wipe(self.cut); g.paste(x, self.cut, M.mul(M.size(b[2] / x.w, b[3] / x.h), M.move(b[0], b[1])), 0); g.drop(x); self.look(); }; i.src = this.shot.cut; },

    // ---- 바꾸기
    change: function (f) { if (this.busy) return; var s = this.shot, a = [s.place, s.words, s.season].join(); f(s); s.settle(); this.tell('change'); if ([s.place, s.words, s.season].join() !== a) this.build(); else this.look(); },
    // 손으로 고른 때 · 철 · 날씨는 다음 장소에도 따라간다. 나머지는 그 장소가 좋아하는 대로.
    choose: function (n, v) { this.own[n] = v; this.change(function (s) { s[n] = v; }); },
    go: function (id) { if (this.busy) return; var o = this.shot, n = AB.newShot(id), own = this.own; ['style', 'lamps', 'clouds', 'line', 'ink', 'hand', 'straight', 'sky', 'words', 'orb', 'pair', 'box', 'cut'].forEach(function (k) { n[k] = o[k]; }); if (!n.spot.space) { ['hour', 'season', 'weather'].forEach(function (k) { if (own[k] !== undefined) n[k] = own[k]; }); n.settle(); } this.shot = n; this.tell('change'); this.build(); },
    build: function () { var s = this.shot, n = ++this.turn, self = this; this.loading = true; this.tell('state'); mill.ask({place: s.spot.n, season: s.season, words: s.words}).then(function (r) { return self.stager.ready().then(function () { return r; }); }).then(function (r) { if (self.turn !== n || self.gone) return; self.stager.take({count: r.count, corners: r.corners, lamps: r.lamps, atlas: AB.placeSigns(r.boards)}, self.shot.spot); self.ready = true; self.loading = false; self.failed = false; self.tell('state'); self.look(); }).catch(function (e) { if (self.turn !== n || self.gone || e.message === 'old') return; console.error(e); self.loading = false; self.failed = true; self.tell('state'); }); },
    look: function () { this.dirty = true; this.easel.see(); },
    stir: function () { var self = this; this.moving = performance.now(); clearTimeout(this.still); this.still = setTimeout(function () { self.moving = 0; self.look(); }, 200); },
    span: function () { var a = this.area(), z = this.zoom ? this.zoom() : 1; return this.shot.lens / Math.max(100, Math.sqrt(R.w(a) * R.h(a)) * z); },
    pull: function (dx, dy) { if (this.busy) return; var k = this.span(); this.stir(); this.shot.look(dx * k, dy * k); this.moved(); }, walk: function (right, up, on) { if (this.busy) return; this.stir(); this.shot.walk(right, up, on); this.moved(); }, moved: function () { this.tell('moved'); this.look(); },
    // 누르고 있으면 점점 빨리 걷는다
    press: function (k, way) { this.held = this.held || {}; if (way) this.held[k] = way; else delete this.held[k]; if (!this.walking && Object.keys(this.held).length) { var self = this, v = 0.045, t = performance.now(); this.walking = true; (function go(n) { var l = Object.values(self.held); if (!l.length || self.gone || self.busy) { self.walking = false; return; } var dt = Math.min(3, Math.max(0, (n || t) - t) / 16); t = n || t; if (dt) { var d = [0, 0, 0]; l.forEach(function (w) { d[0] += w[0]; d[1] += w[1]; d[2] += w[2]; }); self.walk(d[0] * v * dt, d[1] * v * dt, d[2] * v * dt); v = Math.min(0.11, v + 0.003 * dt); } requestAnimationFrame(go); })(); } },

    // ---- 그림 속의 자리
    mine: function () { var p = this.shot.pair; return p ? this.easel.art.sheets.filter(function (x) { return x.place && x.place.pair === p; }) : []; },
    ground: function () { var l = this.easel.art.sheets, m = this.mine(), i, at = 0; if (m.length) return l.indexOf(m[0]); if (this.above) return l.length; if (this.shot.box) { for (i = 0; i < l.length; i++) if (l[i].place) at = i + 1; while (at < l.length && l[at].clip) at++; } return at; },
    layers: function () { var k = this.easel, have = k.art.sheets.length - this.mine().length, want = this.split && this.shot.style !== 4 ? 2 : 1; return Math.min(want, k.limit() - have); },
    sheets: function (n, ids) { var s = this.shot, m = this.mine(), name = AB.placeName(s.spot).slice(0, 40), l = []; for (var i = 0; i < n; i++) { var x = AB.newSheet(name); if (m.length === n) Object.assign(x, m[i]); else if (m.length) { x.opacity = m[0].opacity; x.blend = m[0].blend; x.shown = m[0].shown; if (m[0].folder) x.folder = m[0].folder; } x.name = i === 1 || s.style === 4 ? name + ' ' + T('선') : name; x.id = ids[i]; delete x.place; delete x.over; l.push(x); } return l; },
    // 화면에 보일 레이어들: 아직 넣지 않은 배경이 제자리에 끼어 있다
    art: function () { var a = Object.assign({}, this.easel.art), l = a.sheets, m = this.mine(), at = this.ground(), n = Math.max(1, this.layers()), add = this.sheets(n, n === 2 ? [PAINT, LINES] : [this.shot.style === 4 ? LINES : PAINT]).map(function (x) { x.shown = true; return x; }), before = l.slice(0, at).filter(function (x) { return m.indexOf(x) < 0; }), after = l.slice(at).filter(function (x) { return m.indexOf(x) < 0; }); a.sheets = before.concat(this.ready ? add : [], this.front ? after : []); return a; },
    // 배경을 뒤에 놓으면 그림에 다 가려 보이지 않는지
    hides: function () { var k = this.easel, g = this.gear, e = k.engine, l = k.art.sheets.slice(this.ground()), self = this; if (!l.length) return false; var x = k.merged(l), b = this.area(), n = 96, y = g.picture(n, n); g.wipe(y); g.paste(x, y, M.mul(M.move(-b.x0, -b.y0), M.size(n / R.w(b), n / R.h(b))), 0); var d = g.read(y, {x0: 0, y0: 0, x1: n, y1: n}), all = n * n, full = 0; g.drop(x); g.drop(y); for (var i = 3; i < d.length; i += 4) if (d[i] > 235) full++; void self; e.touch(e.box()); return full > all * 0.92; },

    // ---- 보여 주기
    put_: function (p, l) {
      var g = this.gear, e = this.easel.engine, b = this.area(), m = M.mul(M.size(R.w(b) / p.w, R.h(b) / p.h), M.move(b.x0, b.y0)), cut = this.cut, two = this.layers() === 2; function put(id, list) { var x = e.sheets.get(id), t = cut ? e.scratch() : x; g.wipe(t); list.forEach(function (q, i) { g.paste(q, t, m, i ? 1 : 0); }); if (cut) g.run('lift', x, null, {t: t, mask: cut, keep: 1}); }
      if (this.shot.style !== 4) put(PAINT, two ? [p] : [p, l]); if (two || this.shot.style === 4) put(LINES, [l]); e.touch(e.box());
    },
    // 앞의 그림이 다 그려졌을 때만 다음 것을 맡긴다. 느린 기기에서는 움직이는 동안 더 작게 그린다.
    render: function () {
      if (!this.dirty || !this.ready || this.busy || this.gone) return; var gl = this.gear.gl, self = this, now = performance.now(); if (this.fence) { var w = gl.clientWaitSync(this.fence, 0, 0); if (w === gl.TIMEOUT_EXPIRED && now - this.began < 3000) { this.easel.see(); return; } gl.deleteSync(this.fence); this.fence = null; if (this.moving && this.wasMoving) { var ms = now - this.began; if (ms > 45) this.most = Math.max(340, this.most * 0.84); else if (ms < 22) this.most = Math.min(AB.room.phone ? 900 : 1300, this.most * 1.05); } }
      this.dirty = false; var b = this.area(), W = R.w(b), H = R.h(b), z = (this.zoom ? this.zoom() : 1) * Math.min(3, window.devicePixelRatio || 1), k = Math.min(1, Math.max(0.05, z), (this.moving ? this.most : this.calm) / Math.max(W, H)), p = Math.max(8, Math.round(W * k)), q = Math.max(8, Math.round(H * k)), s = this.small; if (!s || s[0].w !== p || s[0].h !== q) { if (s) s.forEach(function (x) { self.gear.drop(x); }); s = this.small = [this.gear.picture(p, q), this.gear.picture(p, q)]; }
      // 선은 조금 세게 보여 준다: 작은 화면에서 가는 선은 사라진다
      this.stager.draw(this.aim ? this.aim() : this.shot, Math.max(0.3, this.easel.unit * p / W), 2, s[0], s[1]); this.put_(s[0], s[1]); this.began = now; this.wasMoving = this.moving; this.fence = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0); gl.flush(); this.drawn = (this.drawn || 0) + 1;
    },

    // ---- 넣기. 되돌리기 한 번이면 없던 일이 된다.
    put: function () {
      var self = this, k = this.easel, e = k.engine, g = this.gear, s = this.shot, n = this.layers(), only = s.style === 4; if (this.busy || !this.ready || this.loading || this.gone) return Promise.resolve(false); if (n < 1) { k.room(); return Promise.resolve(null); } clearTimeout(this.still); this.moving = 0; this.busy = true; this.tell('state');
      var b = this.area(), W = R.w(b), H = R.h(b), whole = !s.box && !this.cut, p = whole ? e.sheets.get(PAINT) : g.picture(W, H), l = whole ? e.sheets.get(LINES) : g.picture(W, H);
      return this.stager.drawLater(s, k.unit, W * H < 900000 ? 3 : 2, p, l).then(function () {
        if (self.gone) return false; if (!whole) { self.put_(p, l); g.drop(p); g.drop(l); } else if (n === 1 && !only) g.paste(l, p, M.one(), 1); var was = self.mine(), at = self.ground(), old = k.step(was.map(function (x) { return e.keep(x.id); })), ids = [AB.uid(), AB.uid()].slice(0, n), add = self.sheets(n, ids), top = self.above && !was.length, now = k.art.sheets.slice(), from = n === 2 ? [PAINT, LINES] : [only ? LINES : PAINT]; s.pair = s.pair || AB.uid(); var note = Object.assign({}, s);
        add.forEach(function (x, i) { x.place = JSON.parse(JSON.stringify(note)); e.sheets.set(x.id, e.sheets.get(from[i])); e.sheets.delete(from[i]); }); now = now.slice(0, at).filter(function (x) { return was.indexOf(x) < 0; }).concat(add, now.slice(at).filter(function (x) { return was.indexOf(x) < 0; })); was.forEach(function (x) { e.remove(x.id); e.changed.delete(x.id); k.gone.push(x.id); }); k.art.sheets = now; if (top || k.index(k.layer) < 0) k.layer = add[add.length - 1].id;
        add.forEach(function (x) { e.mark(x.id, e.box()); }); k.push(old); AB.keep.set('place', s.place); AB.keep.set('placeLook', {style: s.style, line: s.line, hand: s.hand, ink: s.ink, clouds: s.clouds, straight: s.straight}); if (self.follow) self.lead(); var box = !self.old && s.box; self.close(); if (box) { e.setMask(null); k.tell('mask'); } e.touch(e.box()); k.tell('layers'); k.tell('small'); k.see(); return true;
      }).catch(function (x) { if (!self.gone) console.error(x); if (!whole) { g.drop(p); g.drop(l); } self.busy = false; if (self.gone) return false; self.tell('state'); self.look(); return false; });
    },
    // 원근 안내선의 가운데를 장소의 선이 모이는 곳에 둔다
    lead: function () { var k = this.easel, b = this.area(), q = this.shot.vanishing(R.w(b), R.h(b)), g = k.art.guide; if (!q) { k.say(T('선이 그림 밖에서 모여 안내선을 놓지 못했습니다.')); return; } g.grid = 'perspective'; g.x = (b.x0 + q.x * R.w(b)) / k.art.width; g.y = (b.y0 + q.y * R.h(b)) / k.art.height; },
    close: function () { if (this.gone) return; this.gone = true; clearTimeout(this.still); var g = this.gear, e = this.easel.engine; [PAINT, LINES].forEach(function (id) { e.remove(id); }); if (this.small) this.small.forEach(function (x) { g.drop(x); }); if (this.cut) g.drop(this.cut); if (this.fence) g.gl.deleteSync(this.fence); this.fence = this.small = this.cut = null; this.stager.close(); if (this.easel.trip === this) this.easel.trip = null; e.touch(e.box()); this.easel.see(); this.tell('closed'); }
  };
  AB.Scout = Scout; AB.stopMill = function () { mill.stop(); };
})();
