/* ABCHICKEND DRAWING 웹판 - 자세 인형과 3D 사물: 종이 위에서 관절을 끌어 자세를 잡고, 보이는 그대로 레이어에 그린다.
   몸과 사물의 모양과 관절 계산은 dolls.bin(WebAssembly)이, 그리기는 stager.js가 한다. 모두 이 브라우저 안에서 한다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, M = AB.M, T = AB.T, N = AB.dollNames;
  var HEAD = 19, DOLL = 69, THING = 9, SEEN = 24, PAINT = '~doll'; AB.dollMost = 4; AB.thingMost = 12;
  function clamp(v, a, b) { return Math.min(b, Math.max(a, v)); } function num(v, a, b, d) { return typeof v === 'number' && isFinite(v) ? clamp(v, a, b) : d; } function short(n) { return Math.round(n * 1e5) / 1e5; }
  function index(l, id) { return l.findIndex(function (r) { return r[0] === id; }); }
  AB.dollName = function (r) { return AB.lang === 'en' ? r[2] : r[1]; };

  // ---------------------------------------------------------------- 문: 장면은 숫자의 줄로 오간다
  // 앞 19칸: 그림 크기 둘, 배경에 서 있는지, 바닥 높이, 그림자, 바라보는 곳 셋, 거리, 눈의 자리 셋, 돌기, 기울기, 화각, 세로선, 선만, 인형 수, 사물 수
  // 인형 69칸: 몸, 살집, 자리 셋, 왼손, 오른손, 색, 자세, 뼈 열다섯의 돌기. 사물 9칸: 무엇, 자리 셋, 돌기, 크기, 색, 누가 들었는지, 왼손인지
  function world(m, hold) {
    var o = {}; function seen() { return new DataView(hold.x.memory.buffer); } function none(a, b) { seen().setUint32(a, 0, true); seen().setUint32(b, 0, true); return 0; }
    function said(fd, p, n, out) { var v = seen(), all = 0; for (var k = 0; k < n; k++) { var z = v.getUint32(p + k * 8 + 4, true); hold.said = (hold.said + new TextDecoder().decode(new Uint8Array(hold.x.memory.buffer, v.getUint32(p + k * 8, true), z))).slice(-400); all += z; } v.setUint32(out, all, true); return 0; }
    function dice(p, n) { var a = new Uint8Array(hold.x.memory.buffer, p, n); for (var k = 0; k < n; k++) a[k] = (k * 73 + 41) & 255; return 0; }
    WebAssembly.Module.imports(m).forEach(function (i) { (o[i.module] = o[i.module] || {})[i.name] = i.name === 'random_get' ? dice : i.name === 'proc_exit' ? function (c) { throw new Error('exit ' + c); } : /^(environ|args)_sizes_get$/.test(i.name) ? none : /^fd_(prestat|fdstat)/.test(i.name) ? function () { return 8; } : i.name === 'fd_write' ? said : function () { return 0; }; }); return o;
  }
  function Door(hold) { this.hold = hold; this.x = hold.x; }
  Door.prototype = {
    raw: function (p) { var b = this.x.memory.buffer; return [b, p + 8, new DataView(b).getUint32(p, true)]; }, list: function (p) { var r = this.raw(p); return Array.from(new Float64Array(r[0], r[1], r[2])); },
    give: function (l, f) { var x = this.x, p = x.ab_room(l.length * 8), r; new Float64Array(x.memory.buffer, p, l.length).set(l); try { r = f(p, l.length); } finally { x.ab_free(p); } return r; },
    set: function (v) { return this.give(v, this.x.ab_set); }, get: function () { return this.list(this.x.ab_get()); }, act: function (c, l) { var x = this.x; return this.give(l || [], function (p, n) { return x.ab_do(c, p, n); }); }, see: function () { return this.list(this.x.ab_see()); },
    build: function () { var x = this.x, l = this.list(x.ab_build()), c = x.ab_corners(), lamps = []; for (var i = 7; i + 6 < l.length; i += 7) lamps.push(l.slice(i, i + 7)); var r = this.raw(x.ab_boards()); return {count: l[0], room: l.slice(1, 7), lamps: lamps, corners: new Uint8Array(x.memory.buffer, c, l[0] * 32), signs: new TextDecoder().decode(new Uint8Array(r[0], r[1], r[2]))}; }
  };
  var door = null;
  AB.openDolls = function () {
    if (!door) door = fetch(AB.dollFiles.dolls).then(function (r) { if (!r.ok) throw new Error('file ' + r.status); return new Response(r.body.pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer(); }).then(function (b) { return WebAssembly.compile(b); }).then(function (m) { var hold = {x: null, said: ''}; return WebAssembly.instantiate(m, world(m, hold)).then(function (i) { hold.x = i.exports; hold.x._initialize(); return new Door(hold); }); }).catch(function (e) { door = null; throw e; });
    return door;
  };

  // ---------------------------------------------------------------- 레이어에 남는 말. 나중에 다시 열어 고칠 수 있다.
  function front() { var s = AB.newShot('roof'); s.sky = false; s.hour = 0; s.season = 1; s.weather = 0; s.hand = 0.2; return s; }
  function dollAt(i) { return HEAD + i * DOLL; } function thingAt(v, i) { return HEAD + v[17] * DOLL + i * THING; }
  function note(v, shot, moved, pair) {
    var s = JSON.parse(JSON.stringify(shot)), o = {v: 1, shot: s, cam: v.slice(9, 16).map(short), mid: v.slice(5, 8).map(short), far: short(v[8]), fixed: !!v[2], pair: pair || '', floor: short(v[3]), shadow: !!v[4], paper: [v[0], v[1]], moved: moved.map(function (n) { return Math.round(n * 1e6) / 1e6; }), dolls: [], things: []}, i, a; s.pair = ''; s.box = null; s.cut = '';
    for (i = 0; i < v[17]; i++) { a = v.slice(dollAt(i), dollAt(i + 1)); o.dolls.push({kind: N.kinds[a[0]][0], wide: short(a[1]), at: a.slice(2, 5).map(short), left: N.hands[a[5]][0], right: N.hands[a[6]][0], color: a[7], pose: a[8] < 0 ? '' : N.poses[a[8]][0], turns: a.slice(9).map(short)}); }
    for (i = 0; i < v[18]; i++) { a = v.slice(thingAt(v, i), thingAt(v, i + 1)); o.things.push({kind: N.things[a[0]][0], at: a.slice(1, 4).map(short), turn: short(a[4]), size: short(a[5]), color: a[6], by: a[7], left: !!a[8]}); } return o;
  }
  // 저장된 것이나 다른 곳에서 온 것을 믿을 수 있는 값으로. 쓸 수 없으면 null
  AB.tidyDoll = function (o) {
    if (!o || typeof o !== 'object') return null; var s = AB.tidyShot(o.shot); if (!s) return null; s.sky = false; s.pair = ''; s.box = null; s.cut = ''; function three(l, d) { l = Array.isArray(l) ? l : []; return [0, 1, 2].map(function (i) { return num(l[i], -1000, 1000, d[i]); }); } function list(l, n) { return Array.isArray(l) ? l.slice(0, n) : []; }
    var dolls = list(o.dolls, AB.dollMost).map(function (d) { if (!d || !Array.isArray(d.turns) || d.turns.length !== 60) return null; return {kind: N.kinds[Math.max(0, index(N.kinds, d.kind))][0], wide: num(d.wide, 0, 1, 0.5), at: three(d.at, [0, 0.94, 0]), left: N.hands[Math.max(0, index(N.hands, d.left))][0], right: N.hands[Math.max(0, index(N.hands, d.right))][0], color: Math.round(num(d.color, 0, 0xFFFFFF, 0xF0DFCF)), pose: index(N.poses, d.pose) < 0 ? '' : d.pose, turns: d.turns.map(function (t) { return num(t, -1.01, 1.01, 0); })}; }).filter(Boolean);
    var things = list(o.things, AB.thingMost).map(function (t) { if (!t || index(N.things, t.kind) < 0) return null; return {kind: t.kind, at: three(t.at, [0, 0, 0]), turn: num(t.turn, -1e5, 1e5, 0), size: num(t.size, 0.05, 20, 1), color: Math.round(num(t.color, -1, 0xFFFFFF, -1)), by: Math.round(num(t.by, -1, dolls.length - 1, -1)), left: !!t.left}; }).filter(Boolean); if (!dolls.length && !things.length) return null;
    var c = Array.isArray(o.cam) ? o.cam : [], p = Array.isArray(o.paper) ? o.paper : [], m = Array.isArray(o.moved) && o.moved.length === 6 && o.moved.every(function (n) { return typeof n === 'number' && isFinite(n); }) && Math.abs(o.moved[0] * o.moved[3] - o.moved[1] * o.moved[2]) > 1e-6 ? o.moved.slice() : M.one();
    return {v: 1, shot: JSON.parse(JSON.stringify(s)), cam: [num(c[0], -1000, 1000, 0), num(c[1], -1000, 1000, 1.5), num(c[2], -1000, 1000, 6), num(c[3], -720, 720, 0), num(c[4], -89, 89, 0), num(c[5], 5, 150, 30), c[6] ? 1 : 0], mid: three(o.mid, [0, 0.9, 0]), far: num(o.far, 0.1, 100, 6), fixed: !!o.fixed, pair: String(o.pair || '').replace(/[^\w-]/g, '').slice(0, 60), floor: num(o.floor, -50, 200, 0), shadow: o.shadow !== false, paper: [num(p[0], 8, 16384, 1024), num(p[1], 8, 16384, 1024)], moved: m, dolls: dolls, things: things};
  };
  function numbers(o) {
    var v = [o.paper[0], o.paper[1], o.fixed ? 1 : 0, o.floor, o.shadow ? 1 : 0].concat(o.mid, [o.far], o.cam, [o.shot.style === 4 ? 1 : 0, o.dolls.length, o.things.length]);
    o.dolls.forEach(function (d) { v.push(index(N.kinds, d.kind), d.wide); v = v.concat(d.at, [index(N.hands, d.left), index(N.hands, d.right), d.color, index(N.poses, d.pose)], d.turns); }); o.things.forEach(function (t) { v.push(index(N.things, t.kind)); v = v.concat(t.at, [t.turn, t.size, t.color, t.by, t.left ? 1 : 0]); }); return v;
  }
  AB.dollTitle = function (o) { var l = o.things || []; return (o.dolls || []).length ? T('자세 인형') : l.length === 1 ? AB.dollName(N.things[Math.max(0, index(N.things, l[0].kind))]) : T('3D 사물'); };

  // ---------------------------------------------------------------- 그리기
  // 장소에서 빛만 가져온다: 비도 눈도 하늘도 그리지 않는다.
  function lit(shot, v) { var s = shot.copy(), l = shot.light(); s.x = v[9]; s.y = v[10]; s.z = v[11]; s.turn = v[12]; s.tilt = v[13]; s.lens = v[14]; s.straight = !!v[15]; s.sky = false; s.weather = 0; s.light = function () { return l; }; s.white = function () { return false; }; return s; }
  function dress(stager, b, shot, had) { stager.change({count: b.count, corners: b.corners, lamps: b.lamps, atlas: had === b.signs ? null : AB.placeSigns(JSON.parse(b.signs))}, Object.assign({}, shot.spot, {body: b.room})); return b.signs; }
  // 작은 그림 한 장을 캔버스로(내 자세, 목록의 그림)
  AB.dollPicture = function (d, gear, stager, v, shot, w, h, scale) { d.set(v); var b = d.build(), p = gear.picture(w, h), l = gear.picture(w, h), c; dress(stager, b, shot, null); stager.draw(lit(shot, v), scale, 2, p, l); gear.paste(l, p, M.one(), 1); c = AB.toCanvas(gear.read(p, {x0: 0, y0: 0, x1: w, y1: h}), w, h); gear.drop(p); gear.drop(l); return c; };
  AB.dollScene = function (d, w, h, what) { // what: {kind, pose} | {duo} | {thing} | {own: 인형 69칸, kind}
    var v = [w, h, 0, 0, 0, 0, 0.9, 0, 6, 0, 1.5, 6, 28, -8, 30, 0, 0, 1, 0, what.kind || 0, 0.5, 0, 0.94, 0, 0, 0, 0xF0DFCF, 0], i; for (i = 0; i < 15; i++) v.push(0, 0, 0, 1); if (what.thing !== undefined) { v[17] = 0; v = v.slice(0, HEAD); } d.set(v);
    if (what.thing !== undefined) d.act(19, [what.thing, -1]); else if (what.duo !== undefined) { d.act(11, [what.duo]); v = d.get(); v[12] = AB.duoTurn(what.duo); d.set(v); } else if (what.own) d.act(26, [0].concat(what.own)); else d.act(10, [0, what.pose || 0]); d.act(0); var s = front(); s.line = 5; return {v: d.get(), shot: s};
  };
  // 둘의 자세가 가장 잘 보이는 쪽
  AB.duoTurn = function (n) { return {hug: -30, dance: -30, hands: 20}[N.duos[n][0]] || 12; };

  // ---------------------------------------------------------------- 자세 잡기: 책상 위의 종이에 바로 보여 준다
  // o: {sheet: 고칠 레이어, things: 사물부터, box: 인형이 들어갈 자리 [x, y, w, h]}
  function Poser(easel, o) {
    var g = easel.gear, e = easel.engine, a = easel.art, was = o.sheet && easel.index(o.sheet) >= 0 ? AB.tidyDoll(a.sheets[easel.index(o.sheet)].doll) : null, w = was ? null : AB.placeWindow(easel), b = w ? w.box : was ? null : o.box; this.easel = easel; this.gear = g; this.on = {}; this.old = was ? o.sheet : ''; this.only = !!o.things;
    this.stager = g.stager || (g.stager = new AB.Stager(g)); this.stager.mapSize = 2048; this.home = b || [0, 0, a.width, a.height]; this.picked = !!w; this.was = was; this.shot = was ? AB.tidyShot(was.shot) : front(); this.moved = was ? was.moved : M.move(this.home[0], this.home[1]); this.v = null; this.who = 0; this.thing = -1; this.joint = -1; this.whole = false; this.past = []; this.future = []; this.before = null; this.hold = null; this.mine = '';
    if (!was) { var k = AB.keep.get('dollLook', {}); this.shot.style = Math.round(num(k.style, 0, 4, 0)); this.shot.line = num(k.line, 1, 10, 3.2); } this.trace = {doll: AB.keep.get('dollTrace', true), thing: AB.keep.get('thingTrace', false)}; this.ground = was && was.fixed && this.grounds().some(function (p) { return p.pair === was.pair; }) ? was.pair : ''; this.painted = !!(was && a.sheets[easel.index(o.sheet)].over);
    this.ready = false; this.busy = false; this.gone = false; this.dirty = false; this.most = AB.room.phone ? 760 : 1100; this.calm = AB.room.phone ? 1400 : 1800; this.small = null; this.cut = null; this.moving = 0; this.signs = null; this.built = null; this.seen = null; e.make(PAINT); this.build();
  }
  Poser.prototype = Object.assign(Object.create(AB.Scout.prototype), {
    // ---- 불러오기
    build: function () {
      var self = this; this.loading = true; this.failed = false; Promise.all([AB.openDolls(), this.stager.ready()]).then(function (l) {
        if (self.gone) return; var d = self.door = l[0], v; if (self.was) d.set(numbers(self.was)); else { v = [self.home[2], self.home[3], 0, 0, 1, 0, 0.9, 0, 6, 0, 1.5, 6, 28, -8, 30, 0, self.shot.style === 4 ? 1 : 0, self.only ? 0 : 1, 0]; if (!self.only) { v.push(0, 0.5, 0, 0.94, 0, 0, 0, 0xF0DFCF, 0); for (var i = 0; i < 15; i++) v.push(0, 0, 0, 1); } d.set(v); if (!self.only) { d.act(10, [0, 0]); d.act(0); } }
        self.v = d.get(); self.whole = !self.was && !self.only; self.ready = true; self.loading = false; self.fresh(); self.tell('state'); self.tell('change'); self.tell('open');
      }).catch(function (e) { if (self.gone) return; console.error(e); self.loading = false; self.failed = true; self.tell('state'); });
    },
    // ---- 세는 것
    dolls: function () { return this.v ? this.v[17] : 0; }, things: function () { return this.v ? this.v[18] : 0; }, empty: function () { return !this.dolls() && !this.things(); }, fixed: function () { return !!(this.v && this.v[2]); },
    doll: function (n) { return this.v[dollAt(this.who) + n]; }, item: function () { var i = this.thing; if (i < 0 || i >= this.things()) return null; var a = this.v.slice(thingAt(this.v, i), thingAt(this.v, i + 1)); return {i: i, kind: a[0], name: N.things[a[0]], turn: a[4], size: a[5], color: a[6], by: a[7], left: a[8]}; },
    itemKind: function (i) { return N.things[this.v[thingAt(this.v, i)]]; }, itemHeld: function (i) { return this.v[thingAt(this.v, i) + 7] >= 0; },
    // 한 손가락이 돌리고 두 손가락이 옮기는 것
    active: function () { return this.item() ? [1, this.thing] : this.dolls() ? [0, this.who] : null; },

    // ---- 바꾸기. 끄는 동안은 되돌리기 한 칸만 쓴다.
    fresh: function () { this.door.set(this.v); this.seen = this.door.see(); this.look(); }, state: function () { return {v: this.v, shot: this.shot.copy(), moved: this.moved, ground: this.ground}; },
    run: function (c, l, from) { var d = this.door; d.set(from || this.v); var r = d.act(c, l); if (r !== -1) this.v = d.get(); return r; },
    write: function (i, x) { var v = this.v.slice(); v[i] = x; this.door.set(v); this.v = this.door.get(); },
    live: function (f) { if (!this.ready || this.busy) return; if (!this.before) this.before = this.state(); f.call(this); this.fresh(); this.tell('moved'); },
    same: function (a, b) { if (a.length !== b.length || a[2] !== b[2] || a[3] !== b[3] || a[4] !== b[4]) return false; for (var i = 17; i < a.length; i++) if (a[i] !== b[i]) return false; return true; },
    done: function () { var b = this.before; this.before = null; if (!b) return; if (this.same(b.v, this.v)) { this.tell('change'); return; } this.past.push(b); if (this.past.length > 80) this.past.shift(); this.future = []; this.tell('change'); },
    change: function (f) { if (!this.ready || this.busy) return; this.done(); this.live(f); this.done(); this.tidy(); this.tell('change'); },
    tidy: function () { this.who = clamp(this.who, 0, Math.max(0, this.dolls() - 1)); if (this.thing >= this.things()) this.thing = -1; if (!this.dolls()) { this.joint = -1; this.whole = false; } },
    undo: function () { this.done(); if (this.past.length) { this.future.push(this.state()); this.back(this.past.pop()); } }, redo: function () { this.done(); if (this.future.length) { this.past.push(this.state()); this.back(this.future.pop()); } },
    // 자세를 되돌리지, 둘러보던 것을 되돌리지 않는다
    back: function (p) { var v = p.v.slice(), now = this.v; if (!v[2] && !now[2]) for (var i = 0; i < 17; i++) { if (i !== 3 && i !== 4) v[i] = now[i]; } else { this.shot = p.shot; this.moved = p.moved; this.ground = p.ground; } this.v = v; this.tidy(); this.fresh(); this.tell('change'); },

    // ---- 할 수 있는 일
    fit: function () { this.change(function () { this.run(0); }); }, fitted: function () { if (!this.fixed() && this.dolls() === 1) this.run(0); },
    pose: function (n) { this.change(function () { this.run(10, [this.who, n]); this.fitted(); }); }, duo: function (n) { this.change(function () { this.run(11, [n]); if (!this.fixed()) { this.write(12, AB.duoTurn(n)); this.write(13, -8); this.run(0); } }); this.choose(null); this.who = 0; this.tell('change'); },
    mirror: function () { this.change(function () { this.run(12, [this.who]); }); }, land: function () { this.change(function () { this.run(13, [this.who]); }); }, kind: function (n) { this.change(function () { this.run(14, [this.who, n]); this.fitted(); }); },
    face: function (turn, tilt) { this.change(function () { this.write(12, turn); this.write(13, tilt); this.run(0); }); }, setDoll: function (n, x, live) { var f = function () { this.write(dollAt(this.who) + n, x); }; if (live) this.live(f); else this.change(f); },
    more: function () { var n = -1; this.change(function () { n = this.run(17); this.run(0); }); if (n >= 0) this.choose({t: 'whole', i: n}); }, less: function () { var w = this.who; this.change(function () { this.run(18, [w]); }); this.choose(null); this.who = Math.max(0, w - 1); this.tidy(); this.tell('change'); },
    add: function (kind) { var n = -1; this.change(function () { n = this.run(19, [kind, this.dolls() ? this.who : -1]); if (n >= 0) this.run(0); }); if (n >= 0) this.choose({t: 'thing', i: n}); return n >= 0; }, drop: function () { var i = this.thing; if (i < 0) return; this.thing = -1; this.change(function () { this.run(20, [i]); }); },
    twin: function () { var i = this.thing, n = -1; this.change(function () { n = this.run(21, [i]); }); if (n >= 0) this.choose({t: 'thing', i: n}); }, seat: function () { var i = this.thing; this.change(function () { this.run(22, [this.who, i]); }); }, give: function (who, left) { var i = this.thing; this.change(function () { this.run(23, [i, who, left ? 1 : 0]); }); },
    setThing: function (n, x, live) { var i = this.thing, f = function () { this.write(thingAt(this.v, i) + n, x); }; if (i < 0) return; if (live) this.live(f); else this.change(f); },
    setLook: function (k, x) { if (this.busy) return; this.shot[k] = x; if (k === 'style' && this.v) this.write(16, x === 4 ? 1 : 0); if (!this.fixed()) AB.keep.set('dollLook', {style: this.shot.style, line: this.shot.line}); this.look(); this.tell('change'); },
    widen: function (d) { this.live(function () { this.run(9, [d]); }); }, floor: function (y) { this.live(function () { this.write(3, y); }); }, shadow: function (on) { this.change(function () { this.write(4, on ? 1 : 0); }); },
    copyOf: function () { return this.v.slice(dollAt(this.who), dollAt(this.who + 1)).map(short); }, wear: function (own) { this.change(function () { this.run(26, [this.who].concat(own)); this.fitted(); }); },
    // 지금 자세의 작은 그림
    portrait: function () { var k = AB.dollScene(this.door, 168, 200, {own: this.copyOf(), kind: this.doll(0)}), c = AB.dollPicture(this.door, this.gear, this.stager, k.v, k.shot, 168, 200, 0.34); this.built = null; this.signs = null; this.fresh(); return c; },

    // ---- 배경 안에 세우기: 배경과 같은 눈으로 본다
    grounds: function () { var l = []; this.easel.art.sheets.forEach(function (s) { if (s.place && !l.some(function (p) { return p.pair === s.place.pair; })) l.push(s.place); }); return l; },
    enter: function (place) {
      var s = AB.tidyShot(place), a = this.easel.art, b, w; if (!s) return; b = s.box || [0, 0, a.width, a.height]; w = s.spot.walk; this.change(function () { if (this.fixed()) this.run(25); var v = this.v.slice(); v[0] = b[2]; v[1] = b[3]; this.v = v; this.moved = M.move(b[0], b[1]); this.run(24, [s.x, s.y, s.z, s.turn, s.tilt, s.lens, s.straight ? 1 : 0].concat(w)); s.pair = ''; s.box = null; s.cut = ''; s.sky = false; this.shot = s; this.ground = place.pair; this.write(16, s.style === 4 ? 1 : 0); }); if (this.dolls() && !this.item()) { this.whole = true; this.joint = -1; } this.tell('change'); this.tell('frame');
    },
    leave: function () { if (!this.fixed()) return; var h = this.home; this.change(function () { var o = this.shot, v = this.v.slice(); v[0] = h[2]; v[1] = h[3]; this.v = v; this.moved = M.move(h[0], h[1]); this.run(25); var s = front(); s.style = o.style; s.line = o.line; s.ink = o.ink; this.shot = s; this.ground = ''; }); this.tell('frame'); },

    // ---- 종이와 그림 사이
    toPaper: function (x, y) { return M.at(this.moved, x * this.v[0], y * this.v[1]); }, toPart: function (p) { var q = M.at(M.inv(this.moved), p.x, p.y); return [q.x / this.v[0], q.y / this.v[1]]; },
    part: function (dx, dy) { var v = this.view, a = this.toPart(v.paper(0, 0)), b = this.toPart(v.paper(dx, dy)); return [b[0] - a[0], b[1] - a[1]]; },
    // 그림이 놓이는 네모(종이의 점)
    frame: function () { var self = this, h = this.home, l = this.v ? [[0, 0], [1, 0], [1, 1], [0, 1]].map(function (c) { return self.toPaper(c[0], c[1]); }) : [{x: h[0], y: h[1]}, {x: h[0] + h[2], y: h[1] + h[3]}], x = l.map(function (p) { return p.x; }), y = l.map(function (p) { return p.y; }), a = this.easel.art, x0 = Math.max(0, Math.min.apply(null, x)), y0 = Math.max(0, Math.min.apply(null, y)), x1 = Math.min(a.width, Math.max.apply(null, x)), y1 = Math.min(a.height, Math.max.apply(null, y)); return x1 - x0 > 20 && y1 - y0 > 20 ? [x0, y0, x1 - x0, y1 - y0] : [0, 0, a.width, a.height]; },
    // 화면 위의 손잡이들: 관절의 점, 발밑의 인형 단추, 사물 단추. 화면의 점으로 답한다.
    marks: function () {
      var s = this.seen, v = this.view, self = this, out = [], n = this.dolls(), i, j, p, q, own; if (!s || !v || this.busy) return out; var c = [[0, 0], [1, 0], [1, 1], [0, 1]].map(function (k) { var a = self.toPaper(k[0], k[1]); return v.screen(a.x, a.y); }), xs = c.map(function (k) { return k.x; }), ys = c.map(function (k) { return k.y; }), x0 = Math.min.apply(null, xs), x1 = Math.max.apply(null, xs), y0 = Math.min.apply(null, ys), y1 = Math.max.apply(null, ys);
      function at(k) { if (!isFinite(s[k]) || !isFinite(s[k + 1])) return null; var a = self.toPaper(s[k], s[k + 1]); return v.screen(a.x, a.y); } function hold(v, a, b) { return b < a ? (a + b) / 2 : clamp(v, a, b); } function knob(p, d) { return {x: hold(hold(p.x, x0 + 16, x1 - 16), 18, v.w - 18), y: hold(hold(p.y + d, y0 + 16, y1 - 16), 18, v.h - 18)}; }
      var knobs = []; for (i = 0; i < n; i++) { own = i === this.who; for (j = 0; j < N.bones.length; j++) { p = at(i * SEEN + j * 2); if (p) out.push({t: 'joint', i: i, b: N.bones[j], x: p.x, y: p.y, rx: p.x, ry: p.y, own: own, on: own && this.thing < 0 && this.joint === N.bones[j]}); } p = at(i * SEEN + 22); if (p) { q = knob(p, 26); knobs.push(q); out.push({t: 'whole', i: i, x: q.x, y: q.y, rx: p.x, ry: p.y, own: own, on: own && this.thing < 0 && this.whole}); } }
      for (i = 0; i < this.things(); i++) { j = n * SEEN + i * 6; p = at(j); if (p) { q = knob(p, 16); knobs.forEach(function (k) { if (Math.hypot(k.x - q.x, k.y - q.y) < 36) q = {x: k.x + (k.x + 52 > Math.min(x1, v.w) ? -38 : 38), y: k.y}; }); out.push({t: 'thing', i: i, x: q.x, y: q.y, rx: p.x, ry: p.y, own: true, on: this.thing === i}); } var l = [[0, 1], [2, 1], [2, 3], [0, 3]].map(function (k) { var x = s[j + 2 + k[0]], y = s[j + 2 + k[1]]; if (!isFinite(x) || !isFinite(y)) return null; var a = self.toPaper(x, y); return v.screen(a.x, a.y); }); if (l.every(Boolean)) out.push({t: 'body', i: i, x0: Math.min(l[0].x, l[1].x, l[2].x, l[3].x), y0: Math.min(l[0].y, l[1].y, l[2].y, l[3].y), x1: Math.max(l[0].x, l[1].x, l[2].x, l[3].x), y1: Math.max(l[0].y, l[1].y, l[2].y, l[3].y)}); }
      return out;
    },
    // body: 톡 누른 때에는 사물의 몸도 찾는다. 끌 때에는 단추만 잡아서 큰 버스 옆에서도 둘러볼 수 있다.
    find: function (s, touch, body) { var best = null, d = 1, l = this.marks(); l.forEach(function (m) { if (m.t === 'body') return; var r = m.t === 'joint' ? (m.own ? touch ? 32 : 15 : touch ? 20 : 10) : m.on ? touch ? 30 : 19 : touch ? 24 : 17, k = Math.hypot(m.x - s.x, m.y - s.y) / r; if (k < d) { d = k; best = m; } }); if (!best && body) l.filter(function (m) { return m.t === 'body' && s.x > m.x0 - 6 && s.x < m.x1 + 6 && s.y > m.y0 - 6 && s.y < m.y1 + 6; }).sort(function (a, b) { return (a.x1 - a.x0) * (a.y1 - a.y0) - (b.x1 - b.x0) * (b.y1 - b.y0); }).slice(0, 1).forEach(function (m) { best = {t: 'thing', i: m.i}; }); return best; },
    choose: function (m) { this.thing = -1; this.joint = -1; this.whole = false; if (m) { if (m.t === 'thing') this.thing = m.i; else { this.who = m.i; if (m.t === 'whole') this.whole = true; else this.joint = m.b; } } this.tell('change'); this.easel.see(); },

    // ---- 손
    grab: function (s, type) { if (!this.ready || this.busy) return false; this.done(); var m = this.find(s, type === 'touch'); this.hold = m && {m: m, x: m.rx - s.x, y: m.ry - s.y}; if (m) this.choose(m); return !!m; },
    drag: function (s, dx, dy) {
      if (!this.ready || this.busy) return; this.stir(); var h = this.hold, d, q, a; if (h) { q = this.toPart(this.view.paper(s.x + h.x, s.y + h.y)); this.live(function () { var from = this.before.v, m = h.m; if (m.t === 'joint') this.run(1, [m.i, m.b, q[0], q[1]], from); else this.run(2, [m.t === 'thing' ? 1 : 0, m.i, q[0], q[1]], from); }); return; }
      d = this.part(dx, dy); var turn = 200 * Math.min(1, Math.abs(1 / (this.part(1, 0)[0] || 1e-3)) / 200); this.live(function () { if (this.fixed()) { a = this.active(); if (a) this.run(4, [a[0], a[1], d[0] * turn]); } else this.run(3, [-d[0] * turn, -d[1] * turn * this.v[1] / this.v[0]]); });
    },
    let: function (s, type) { var h = this.hold; this.hold = null; if (s && !h) this.choose(this.find(s, type === 'touch', true)); this.done(); },
    two: function (dx, dy, k) { if (!this.ready || this.busy) return; this.stir(); var d = this.part(dx, dy), a = this.active(); this.live(function () { if (this.fixed()) { if (!a) return; if (dx || dy) this.run(6, [a[0], a[1], d[0], d[1]]); if (k !== 1) this.run(8, [a[0], a[1], k]); } else { if (dx || dy) this.run(5, d); if (k !== 1) this.run(7, [k]); } }); },
    wheel: function (x, y, e, mouse) { var self = this; clearTimeout(this.wheeling); this.wheeling = setTimeout(function () { if (!self.gone) self.done(); }, 260); if (e.ctrlKey) this.two(0, 0, Math.exp(-y * 0.01)); else if (mouse && !e.shiftKey) this.two(0, 0, Math.exp(-y * 0.0013)); else if (mouse) this.two(-(x || y), 0, 1); else this.two(-x, -y, 1); },
    // 고른 관절이나 사물을 조금씩 돌리고 굽힌다. 누르고 있으면 점점 빨라진다.
    nudge: function (x, y) { if (!this.ready || this.busy) return; var t = this.item(), b = this.whole ? 0 : this.joint; if (!t && (b < 0 || !this.dolls())) return; this.live(function () { if (t) { if (x) this.run(4, [1, t.i, x]); if (y && t.by < 0) { var i = thingAt(this.v, t.i) + 2; this.write(i, clamp(this.v[i] + y * 0.008, -5, 20)); } return; } if (x) this.run(15, [this.who, b, x]); if (y && !this.whole) this.run(16, [this.who, b, y]); }); },
    press: function (k, way) { this.held = this.held || {}; if (way) this.held[k] = way; else if (this.held[k]) { delete this.held[k]; if (!Object.keys(this.held).length) this.done(); } if (this.walking || !Object.keys(this.held).length) return; var self = this, n = 0, t = performance.now(); this.walking = true; (function go(now) { var l = Object.values(self.held); if (!l.length || self.gone || self.busy) { self.walking = false; return; } var dt = Math.min(3, Math.max(0, (now || t) - t) / 16); t = now || t; if (dt) { var f = Math.min(2.4, 1 + n++ * 0.05) * dt, x = 0, y = 0; l.forEach(function (w) { x += w[0]; y += w[1]; }); self.stir(); self.nudge(x * f, y * f); } requestAnimationFrame(go); })(); },
    walk: function () { /* 인형 앞에서는 걷지 않는다 */ }, pull: function (dx, dy) { this.drag(null, dx, dy); },

    // ---- 보여 주기(그리는 순서는 Scout.render와 같다)
    area: function () { return {x0: 0, y0: 0, x1: Math.round(this.v[0]), y1: Math.round(this.v[1])}; }, zoom: function () { return this.view ? this.view.zoom() * M.zoom(this.moved) : 1; }, isOld: function () { return this.old && this.easel.index(this.old) >= 0; },
    aim: function () { var v = this.v, b = this.built, on = v[4] && v[10] > v[3] + 0.06 && !v[16]; if (!b || b.on !== on || b.place !== this.shot.place || !this.same(b.v, v)) { this.door.set(v); this.signs = dress(this.stager, this.door.build(), this.shot, this.signs); this.built = {v: v, on: on, place: this.shot.place}; } return lit(this.shot, v); },
    put_: function (p, l) { var g = this.gear, e = this.easel.engine, x = e.sheets.get(PAINT); g.wipe(x); this.lay(x, p, l); e.touch(e.box()); }, lay: function (x, p, l) { var m = M.mul(M.size(this.v[0] / p.w, this.v[1] / p.h), this.moved); if (this.shot.style !== 4) this.gear.paste(p, x, m, 1); this.gear.paste(l, x, m, 1); },
    // 새 인형은 고른 레이어 바로 위에, 배경에 선 인형은 그 배경의 선 위에
    spot: function () { var l = this.easel.art.sheets, at = Math.max(0, this.easel.index(this.easel.layer)) + 1, g = this.ground; if (g) l.forEach(function (s, i) { if (s.place && s.place.pair === g) at = Math.max(at, i + 1); }); while (at < l.length && l[at].clip) at++; return at; },
    shows: function () { return this.mine || (this.fixed() ? 'full' : 'pale'); },
    art: function () { var a = Object.assign({}, this.easel.art), old = this.old, k = {full: 1, pale: 0.35, none: 0}[this.shows()], at = this.isOld() ? this.easel.index(old) : this.spot(), me = AB.newSheet(''), l = a.sheets.filter(function (s) { return s.id !== old; }).map(function (s) { return k === 1 ? s : Object.assign({}, s, {opacity: s.opacity * k}); }); me.id = PAINT; if (this.ready) l.splice(at, 0, me); a.sheets = l; return a; },

    // ---- 넣기. 되돌리기 한 번이면 없던 일이 된다.
    pale: function () { return this.old ? false : this.dolls() ? this.trace.doll : this.trace.thing; },
    put: function () {
      var self = this, k = this.easel, e = k.engine, g = this.gear; if (this.busy || !this.ready || this.gone || this.empty()) return Promise.resolve(false); this.done(); if (!this.isOld() && !k.room()) return Promise.resolve(null); clearTimeout(this.still); this.moving = 0; var s = this.aim(), W = Math.max(8, Math.round(this.v[0])), H = Math.max(8, Math.round(this.v[1])), p = g.picture(W, H), l = g.picture(W, H); this.busy = true; this.tell('state');
      return this.stager.drawLater(s, k.unit, W * H < 900000 ? 3 : 2, p, l).then(function () {
        if (self.gone) { g.drop(p); g.drop(l); return false; } var old = self.isOld(), x, list, step, trace = self.pale(), at = self.spot(), what = note(self.v, self.shot, self.moved, self.fixed() ? self.ground : ''), picked = self.picked; if (old) { step = k.step([e.keep(self.old)]); x = k.art.sheets[k.index(self.old)]; list = [x]; } else { step = k.step([]); x = AB.newSheet(AB.dollTitle(what)); if (k.art.sheets[at - 1] === k.sheet) k.nextTo(x); e.make(x.id); list = [x]; if (trace) { x.opacity = 0.45; if (k.art.sheets.length + 1 < k.limit()) { var top = AB.newSheet(k.freeName()); if (x.folder) top.folder = x.folder; e.make(top.id); list.push(top); } } k.art.sheets.splice.apply(k.art.sheets, [at, 0].concat(list)); k.layer = list[list.length - 1].id; }
        x.doll = what; delete x.over; var t = e.sheets.get(x.id); g.wipe(t); self.lay(t, p, l); g.drop(p); g.drop(l); list.forEach(function (s) { e.mark(s.id, e.box()); }); k.push(step); AB.keep.set('dollTrace', self.trace.doll); AB.keep.set('thingTrace', self.trace.thing); self.close(); if (picked) { e.setMask(null); k.tell('mask'); } e.touch(e.box()); k.tell('layers'); k.tell('small'); k.see(); return true;
      }).catch(function (x) { if (!self.gone) console.error(x); g.drop(p); g.drop(l); self.busy = false; if (self.gone) return false; self.tell('state'); self.look(); return false; });
    },
    close: function () { if (this.gone) return; clearTimeout(this.wheeling); this.easel.engine.remove(PAINT); AB.Scout.prototype.close.call(this); }
  });
  AB.Poser = Poser;
})();
