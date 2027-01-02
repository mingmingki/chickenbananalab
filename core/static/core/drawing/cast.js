/* ABCHICKEND DRAWING 웹판 - 움직이게 하기: 관절, 자세, 동작, 준비된 인물. 책상(Easel)에 붙는 일들이고 화면(DOM)은 모른다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, M = AB.M, A = AB.act, E = AB.Easel.prototype, seats = 0, LONG = 640, MARGIN = 6;
  function copy(l) { return l.map(function (p) { return {x: p.x, y: p.y}; }); }
  function flat(l) { var o = []; l.forEach(function (p) { o.push(p.x, p.y); }); return o; }
  function spots(d) { var o = []; for (var i = 0; i < d.length; i += 2) o.push({x: d[i], y: d[i + 1]}); return o; }
  function limits(d, w, h) { var u = new Uint32Array(d.buffer), x0 = w, x1 = -1, y0 = h, y1 = -1; for (var y = 0; y < h; y++) for (var x = 0, r = y * w; x < w; x++) if (u[r + x] >>> 24) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; y1 = y; } return x1 < 0 ? null : {x0: x0, y0: y0, x1: x1 + 1, y1: y1 + 1}; }

  // 관절과 자세를 잡고 있는 하나
  function Cast(easel, act, fresh) { this.easel = easel; this.id = act.id; this.draft = fresh ? act : null; this.page = 'joints'; this.now = copy(act.joints); this.chosen = -1; this.pose = -1; this.move = act.moves.length ? act.moves[act.moves.length - 1].kind : null; this.busy = false; this.body = null; this.view = null; this.corners = null; this.seen = JSON.stringify(act.joints); }
  Cast.prototype = {
    get act() { var id = this.id; return (this.easel.art.acts || []).find(function (a) { return a.id === id; }) || this.draft; },
    get bent() { var j = this.act ? this.act.joints : [], n = this.now; return n.length === j.length && n.some(function (p, i) { return p.x !== j[i].x || p.y !== j[i].y; }); },
    get person() { return A.person(this.act); }, get skirt() { return this.act.skirt === null ? !!(this.body && this.body.hem) : this.act.skirt; },
    hide: function () { if (this.view) this.view.close(); this.view = null; this.corners = null; }
  };

  Object.assign(E, {
    actOf: function (id) { return (this.art.acts || []).find(function (a) { return a.sheets.indexOf(id) >= 0; }) || null; },
    // 지금 정말로 움직이는 것들
    moving: function () { var self = this; var of = this.reel && AB.framesIn(this.art).of; return (this.art.acts || []).filter(function (a) { return !A.still(a) && a.sheets.some(function (i) { return self.index(i) >= 0 && !(of && of[i]); }); }); },
    lively: function () { return this.moving().length > 0 || !!this.art.fall || !!this.art.lens || this.plays(); },
    // 한 장씩 넘길 것이 있나
    plays: function () { var r = this.reel; return !!r && r.shown && r.opacity > 0 && this.frames().length > 1; },
    // 화면에 보일 그림: 움직이는 동안에는 작은 사본, 아니면 그림 그대로
    face: function () { var s = this.show || (this.cast && this.cast.view); return s && !s.closed ? {engine: s.engine, m: M.inv(s.scale)} : {engine: this.engine, m: null}; },

    // 이 레이어들을 합친 작은 그림: 칠한 만큼만, 긴 쪽 640점
    figure: function (l) {
      var self = this, g = this.gear, e = this.engine, w = e.w, h = e.h, k = Math.min(1, LONG / Math.max(w, h)), a = Math.max(1, Math.floor(w * k)), b = Math.max(1, Math.floor(h * k)); function small(w, h, m) { var o = g.picture(w, h); g.wipe(o); l.forEach(function (id) { var s = e.sheets.get(id), x = self.art.sheets[self.index(id)], v = x && !x.veilOff && e.sheets.get(x.veil), t; if (!s) return; if (!v) { g.paste(s, o, m, 1); return; } t = g.picture(w, h); g.wipe(t); g.paste(s, t, m, 1); g.paste(v, t, m, 4); g.paste(t, o, M.one(), 1); g.drop(t); }); var d = g.read(o, {x0: 0, y0: 0, x1: w, y1: h}); g.drop(o); return d; }
      var r = limits(small(a, b, M.size(a / w, b / h)), a, b); if (!r) return null; var x0 = (r.x0 - 1) / k, y0 = (r.y0 - 1) / k, x1 = (r.x1 + 1) / k, y1 = (r.y1 + 1) / k, unit = Math.max(1, Math.max(x1 - x0, y1 - y0) / (LONG - 2 * MARGIN)), W = Math.ceil((x1 - x0) / unit) + 2 * MARGIN, H = Math.ceil((y1 - y0) / unit) + 2 * MARGIN, x = x0 - MARGIN * unit, y = y0 - MARGIN * unit;
      return {data: small(W, H, M.mul(M.move(-x, -y), M.size(1 / unit))), w: W, h: H, unit: unit, x: x, y: y, box: {x0: Math.max(0, x0), y0: Math.max(0, y0), x1: Math.min(w, x1), y1: Math.min(h, y1)}};
    },
    // 그물은 관절이나 칠이 바뀔 때까지 기억한다
    bodyFor: function (a) {
      var self = this, e = this.engine, nets = this.nets = this.nets || {}, l = a.sheets.filter(function (i) { return e.sheets.has(i); }), key = JSON.stringify([a.joints, l, a.skirt, l.map(function (i) { return e.age.get(i) || 0; })]), n = nets[a.id]; if (!a.joints.length) return Promise.resolve(null); if (n && n.key === key && n.engine === e) return n.body; var f = this.figure(l); if (!f) return Promise.resolve(null);
      var seat = ++seats, old = n, skirt = a.skirt === null ? -1 : a.skirt ? 1 : 0; n = nets[a.id] = {key: key, engine: e}; AB.figures.ask('act', {seat: seat, act: A.numbers(a)}).catch(function () { /* 아래에서 알게 된다 */ });
      n.body = AB.figures.ask('net', {seat: seat, data: f.data, w: f.w, h: f.h, unit: f.unit, x: f.x, y: f.y, skirt: skirt}, [f.data.buffer]).then(function (r) { if (old) old.body.then(function (b) { if (b) b.close(); }, function () { /* 없던 것 */ }); if (!r || self.closed) return null; return new AB.Body(self.gear, seat, r, f); }); n.body.catch(function () { if (nets[a.id] === n) delete nets[a.id]; }); return n.body;
    },
    // 동작이나 세기만 바뀌었으면 그물은 그대로 두고 숫자만 다시 알린다
    tellBody: function (a) { var n = (this.nets || {})[a.id]; if (n) n.body.then(function (b) { if (b && b.net) AB.figures.ask('act', {seat: b.seat, act: A.numbers(a)}).catch(function () { /* 다음에 다시 */ }); }, function () { /* 그물이 없다 */ }); },

    // ---------------------------------------------------------------- 보여 주기
    showSize: function () { return AB.room.phone ? 1000 : AB.room.touch ? 1300 : 1600; },
    perform: function () {
      var self = this, me = this.run = {}, c = this.cast; if (!this.show) this.settle(true); if (!this.lively()) { this.still(); return Promise.resolve(); } this.starting = true; if (c) { c.chosen = -1; } this.tell('act'); if (!this.began) this.began = performance.now();
      return this.stageShow(this.showSize(), function () { return self.run !== me; }).then(function (s) {
        if (!s) return; if (self.run !== me || self.closed) { s.close(); return; } if (self.show) self.show.close(); if (self.cast) self.cast.hide(); self.show = s; self.starting = false; self.tell('act'); self.see(); var busy = false, last = 0;
        requestAnimationFrame(function step(t) { if (self.run !== me || self.closed) return; requestAnimationFrame(step); if (busy || t - last < (s.exact ? 9 : 30)) return; last = t; busy = true; s.length = self.span(); var turns = (performance.now() - self.began) / 1000 / s.length; if (s.plan && s.plan.way === 'once' && turns >= 1) { self.still(); return; } s.frame(turns % 1).then(function () { busy = false; self.see(); }, function (e) { console.error(e); if (self.run === me) { self.still(); self.say(AB.T('움직임을 보여 주지 못했습니다. 다시 눌러 주세요.')); } }); });
      }).catch(function (e) { console.error(e); if (self.run === me) { self.still(); self.say(AB.T('움직임을 준비하지 못했습니다. 인터넷 연결을 확인해 주세요.')); } });
    },
    // 보여 주거나 파일로 만들 준비. 첫 장면까지 그려서 준다.
    stageShow: function (long, gone, clear) { var self = this, b = {}; return this.moving().filter(A.bends).reduce(function (p, a) { return p.then(function () { return gone() ? null : self.bodyFor(a).then(function (x) { b[a.id] = x; }); }); }, Promise.resolve()).then(function () { if (gone() || self.closed) return null; var s = new AB.Show(self, {long: long, bodies: b, clear: clear}); return s.ready.then(function () { return s.frame(0); }).then(function () { return s; }, function (e) { s.close(); throw e; }); }); },
    still: function () { var was = this.show || this.starting; this.run = null; this.began = 0; this.starting = false; if (this.show) this.show.close(); this.show = null; if (was) { this.tell('act'); this.see(); } },

    // ---------------------------------------------------------------- 움직이게 하기 시작과 끝
    openAct: function () {
      this.still(); this.settle(true); if (this.engine.mask) { var n = this.art.sheets.length; this.split(true); if (this.art.sheets.length === n) return false; } var a = this.actOf(this.layer), fresh = !a, l = this.art.sheets, i = this.index(this.layer);
      if (!a && this.folder) a = AB.newAct(this.inFolder(this.group).map(function (s) { return s.id; }), this.folder.name); if (!a) { if (l[i].clip) { var b = AB.baseOf(this.art, i); if (b >= 0) i = b; } var ids = [l[i].id]; for (var k = i + 1; k < l.length && l[k].clip; k++) ids.push(l[k].id); a = AB.newAct(ids); } if (!this.figure(a.sheets)) return false;
      if (this.cast) this.cast.hide(); var c = this.cast = new Cast(this, a, fresh); this.tool = 'act'; c.page = a.joints.length ? (A.still(a) ? 'pose' : 'motion') : a.moves.length ? 'motion' : 'joints'; this.tell('tool'); this.tell('act'); if (a.joints.length) this.build(); return true;
    },
    closeAct: function () { var c = this.cast; if (!c) return; this.still(); c.hide(); this.cast = null; if (this.tool === 'act') { this.tool = 'brush'; this.tell('tool'); } this.tell('act'); this.see(); },
    // first가 false면(밀대를 끄는 동안) 되돌리기 한 칸을 더 만들지 않는다
    changeAct: function (f, first) {
      var c = this.cast, a, art = this.art; if (!c) return; this.acting = true; if (first !== false) this.push(this.step()); this.acting = false; a = c.act; if (c.draft === a) { c.draft = null; art.acts = (art.acts || []).filter(function (o) { return !o.sheets.some(function (i) { return a.sheets.indexOf(i) >= 0; }); }).concat([a]); } f(a); c.seen = JSON.stringify(a.joints); this.later(); this.tellBody(a); if (first !== false) this.tell('act');
    },
    changeMotion: function (f, first) { this.acting = true; if (first !== false) this.push(this.step()); this.acting = false; f(this.art); this.later(); var s = this.show; if (s) { s.fall = this.art.fall; s.lens = this.art.lens; s.length = this.span(); } if (!this.lively()) this.still(); else if (!s && !this.starting) this.perform(); if (first !== false) this.tell('act'); },
    // 고른 움직임은 바로 보인다
    startAct: function (f) { this.showPose(-1); this.changeAct(f); if (!this.lively()) this.still(); else this.perform(); },
    // 되돌리기나 레이어가 바뀐 뒤에 맞춘다
    syncAct: function () { var c = this.cast, a = c && c.act, self = this; if (!c) return; if (!a || !a.sheets.some(function (i) { return self.index(i) >= 0; })) { this.closeAct(); return; } var s = JSON.stringify(a.joints); if (s !== c.seen) { c.seen = s; c.pose = -1; c.chosen = -1; c.now = copy(a.joints); c.hide(); this.build(); } if (c.pose >= a.poses.length) this.showPose(-1); this.tell('act'); },
    togglePart: function (id) { var c = this.cast, a = c && c.act; if (!a) return; if (a.sheets.length === 1 && a.sheets[0] === id) return; this.still(); this.changeAct(function (a) { var i = a.sheets.indexOf(id); if (i >= 0) a.sheets.splice(i, 1); else a.sheets.push(id); }); this.art.acts = this.art.acts.filter(function (o) { if (o.id === a.id) return true; o.sheets = o.sheets.filter(function (i) { return a.sheets.indexOf(i) < 0; }); return o.sheets.length; }); if (a.joints.length) this.build(); },

    // ---------------------------------------------------------------- 관절
    setJoints: function (kind) {
      var self = this, c = this.cast, f; if (!c) return; this.still(); c.hide(); c.chosen = -1; c.pose = -1; function put(l) { self.changeAct(function (a) { a.joints = l; a.poses = []; a.routine = null; a.skirt = null; }); c.now = copy(l); }
      if (kind === 'none') { put([]); c.page = 'motion'; this.tell('act'); return; } f = this.figure(c.act.sheets); if (!f) return; c.busy = true; this.tell('act');
      AB.figures.ask('guess', {data: f.data, w: f.w, h: f.h, unit: f.unit, x: f.x, y: f.y, person: kind === 'person'}, [f.data.buffer]).then(function (d) { if (self.cast !== c) return; var l = []; for (var i = 0; i < d.length; i += 3) l.push({part: d[i], x: d[i + 1], y: d[i + 2], depth: 0}); if (!l.length) { c.busy = false; self.say(AB.T('관절을 놓을 자리를 찾지 못했습니다.')); self.tell('act'); return; } put(l); self.build(); }, function (e) { self.actFailed(c, e); });
    },
    actFailed: function (c, e) { console.error(e); if (this.cast !== c) return; c.busy = false; this.say(AB.T('움직임을 준비하지 못했습니다. 인터넷 연결을 확인해 주세요.')); this.tell('act'); },
    // 이 관절들에 맞는 그물. 될 때까지는 그린 그대로 보인다.
    build: function () { var self = this, c = this.cast, me; if (!c) return; c.hide(); c.body = null; me = c.job = {}; this.see(); if (!c.act.joints.length) { c.busy = false; this.tell('act'); return; } c.busy = true; this.tell('act'); this.bodyFor(c.act).then(function (b) { if (self.cast !== c || c.job !== me) return; c.body = b; c.busy = false; if (!b) self.say(AB.T('이 그림은 관절로 움직일 수 없습니다.')); self.tell('act'); if (b) self.bendAct(); }, function (e) { if (c.job === me) self.actFailed(c, e); }); },
    // near: 이만큼 가까우면 관절을 잡은 것. 그림 위의 빈 곳을 누르면 새 점이 생긴다.
    grabJoint: function (p, near) {
      var c = this.cast, best = near, i = -1; if (!c || c.busy || (c.page === 'motion' && c.pose < 0)) return false; if (this.show) return false; c.now.forEach(function (q, n) { var d = Math.hypot(q.x - p.x, q.y - p.y); if (d < best) { best = d; i = n; } }); if (i >= 0) { c.chosen = i; c.held = {i: i, was: copy(c.now)}; this.tell('act'); this.see(); return true; }
      if (c.page !== 'joints' || c.now.length >= 40 || !this.shows(c.act.sheets, p)) { if (c.chosen >= 0) { c.chosen = -1; this.tell('act'); this.see(); } return false; } this.changeAct(function (a) { a.joints.push({part: 15, x: p.x, y: p.y, depth: 0}); a.poses.forEach(function (l) { l.push({x: p.x, y: p.y}); }); }); c.now = copy(c.act.joints); c.chosen = c.now.length - 1; c.held = {i: c.chosen, was: copy(c.now), fresh: true}; this.see(); return true;
    },
    // 이 레이어들에 칠한 것이 여기 있나
    shows: function (l, p) { var e = this.engine, g = this.gear, s = Math.max(6, Math.min(e.w, e.h) / 60), r = {x0: Math.max(0, Math.floor(p.x - s)), y0: Math.max(0, Math.floor(p.y - s)), x1: Math.min(e.w, Math.ceil(p.x + s)), y1: Math.min(e.h, Math.ceil(p.y + s))}; if (r.x1 <= r.x0 || r.y1 <= r.y0) return false; return l.some(function (id) { var x = e.sheets.get(id); if (!x) return false; var d = g.read(x, r); for (var i = 3; i < d.length; i += 4) if (d[i] > 20) return true; return false; }); },
    pullJoint: function (p) { var c = this.cast, h = c && c.held; if (!h) return; h.moved = true; if (c.page === 'joints') { c.now[h.i] = {x: p.x, y: p.y}; this.see(); return; } c.want = {i: h.i, x: p.x, y: p.y}; this.dragAct(); },
    // 끄는 동안에는 늘 가장 새 자리만 계산한다
    dragAct: function () {
      var self = this, c = this.cast, b = c && c.body; if (!c || c.asking || !b || (!c.want && !c.again)) return; var w = c.want, q = {seat: b.seat, at: flat(c.now), rounds: 5}; c.want = null; c.again = false; c.asking = true; if (w) Object.assign(q, w);
      AB.figures.ask(w ? 'drag' : 'bend', q).then(function (r) { c.asking = false; if (self.cast !== c || c.body !== b) return; if (w && !c.again) c.now = spots(r.at); if (!c.again) self.lay(w ? r.corners : r); self.dragAct(); if (!c.asking && c.done) { var f = c.done; c.done = null; f(); } }, function (e) { c.asking = false; console.error(e); });
    },
    lay: function (corners) { var c = this.cast, o = {}; if (this.show || !c.body || !corners.length) return; if (!c.view) { o[c.id] = c.body; c.view = new AB.Show(this, {long: this.showSize(), only: c.act, bodies: o}); } c.corners = corners; o = {}; o[c.id] = corners; c.view.draw(null, o); this.see(); },
    // 관절이 지금 있는 자리대로 보여 준다
    bendAct: function () { var c = this.cast; if (!c) return; c.want = null; if (!c.body || !c.bent) { c.hide(); this.see(); return; } c.again = true; this.dragAct(); },
    // 끌던 손을 뗐다. 두 번째 손가락이 와서 그만두면 keep이 false다.
    dropJoint: function (keep) {
      var self = this, c = this.cast, h = c && c.held; if (!h) return; c.held = null; if (keep === false) { c.want = null; c.now = h.was; if (c.page !== 'joints') this.bendAct(); this.see(); return; } if (!h.moved && !h.fresh) return;
      if (c.page === 'joints') { var p = c.now[h.i]; this.changeAct(function (a) { a.joints[h.i].x = p.x; a.joints[h.i].y = p.y; a.poses.forEach(function (l) { l[h.i] = {x: p.x, y: p.y}; }); }, !h.fresh); this.build(); return; }
      function own() { if (self.cast !== c) return; if (c.pose >= 0 && c.act.poses[c.pose]) self.changeAct(function (a) { a.poses[c.pose] = copy(c.now); }); self.tell('act'); } if (c.asking || c.want) c.done = own; else own();
    },
    removeJoint: function () { var c = this.cast, i = c ? c.chosen : -1; if (i < 0 || c.act.joints[i].part !== 15) return; this.changeAct(function (a) { a.joints.splice(i, 1); a.poses.forEach(function (l) { l.splice(i, 1); }); }); c.now = copy(c.act.joints); c.chosen = -1; if (!c.now.length) c.page = 'joints'; this.build(); },
    // 팔이나 다리 하나를 통째로 앞이나 뒤에
    setDepth: function (d) { var c = this.cast, i = c ? c.chosen : -1; if (i < 0) return; function limb(p) { return p === 4 || p === 5 ? 1 : p === 7 || p === 8 ? 2 : p === 10 || p === 11 ? 3 : p === 13 || p === 14 ? 4 : 0; } this.changeAct(function (a) { var l = limb(a.joints[i].part); a.joints.forEach(function (j, k) { if (k === i || (l && limb(j.part) === l)) j.depth = d; }); }); this.build(); },
    setSkirt: function (v) { this.changeAct(function (a) { a.skirt = v; }); this.build(); },

    // ---------------------------------------------------------------- 자세
    straighten: function () { var c = this.cast; if (!c) return; c.now = copy(c.act.joints); c.want = null; if (c.pose >= 0) this.changeAct(function (a) { a.poses[c.pose] = copy(c.now); }); this.bendAct(); this.tell('act'); },
    // 이 자세가 그림이 된다. 한 번 되돌리면 전으로 돌아간다.
    keepPose: function () { var self = this, c = this.cast; if (!c || !c.bent || !c.corners || c.asking) return false; var e = this.engine, a = c.act, l = a.sheets.filter(function (i) { return e.sheets.has(i); }), v = l.map(function (i) { return self.art.sheets[self.index(i)].veil; }).filter(Boolean), s = this.step(l.concat(v).map(function (i) { return e.keep(i); })), to = copy(c.now); this.press(a, c.body, c.corners); this.acting = true; this.push(s); this.acting = false; this.changeAct(function (a) { to.forEach(function (p, i) { a.joints[i].x = p.x; a.joints[i].y = p.y; }); }, false); c.pose = -1; c.now = copy(to); this.tell('small'); this.tell('layers'); this.build(); return true; },
    press: function (a, body, corners) { var self = this, e = this.engine, g = this.gear; a.sheets.forEach(function (i) { var x = e.sheets.get(i), s = self.art.sheets[self.index(i)]; if (!x || !s) return; if (s.veil) self.sink(s); var o = g.picture(e.w, e.h); AB.drawBent(g, x, o, {W: e.w, H: e.h, body: body, corners: corners}); g.copy(o, x); g.drop(o); e.mark(i, e.box()); delete s.words; delete s.form; if (s.place) AB.unplace(self.art, s); if (s.doll) s.over = true; }); },
    addPose: function () { var c = this.cast, now; if (!c || !c.act.joints.length) return; now = copy(c.now); this.changeAct(function (a) { if (!a.poses.length) a.poses = [copy(a.joints)]; a.poses.push(now); a.routine = null; if (a.times > 4) a.times = 2; }); c.pose = c.act.poses.length - 1; c.move = null; this.tell('act'); },
    showPose: function (n) { var c = this.cast; if (!c) return; if (n >= 0) this.still(); c.pose = n; c.chosen = -1; c.now = copy(n >= 0 && c.act.poses[n] ? c.act.poses[n] : c.act.joints); this.bendAct(); },
    removePose: function (n) { var c = this.cast; if (!c || !c.act.poses[n]) return; this.changeAct(function (a) { a.poses.splice(n, 1); if (a.poses.length === 1) a.poses = []; }); this.showPose(-1); this.tell('act'); },

    // ---------------------------------------------------------------- 준비된 인물
    // 새 레이어에 서서 바로 움직인다. at: {x, foot(발이 닿는 높이), high} 종이의 점
    addDoll: function (doll, name, at, quiet) {
      var self = this, w = this.art.width, h = this.art.height, K = AB.figures.wide / AB.figures.high; if (!this.room()) return Promise.resolve(null); this.still(); if (this.cast) this.closeAct(); this.settle(true); var n = (this.art.acts || []).filter(function (a) { return a.doll; }).length, high = at ? at.high : Math.min(h * 0.76, w * 0.86 / K), wide = high * K, side = [0, 1, -1, 0.5, -0.5][n % 5] * Math.max(0, Math.min((w - wide) / 2, wide * 0.72)), x = at ? at.x - wide / 2 : (w - wide) / 2 + side, y = at ? at.foot - high : h > w * 2.4 ? (h - high) / 2 : h * 0.94 - high;
      return Promise.all([AB.figures.info(doll), AB.figures.picture(doll, Math.max(64, Math.min(4096, high)))]).then(function (r) {
        if (self.closed) return null; var i = r[0], c = r[1], s = self.step(), sheet = AB.newSheet(name), t = [wide / AB.figures.wide, 0, 0, high / AB.figures.high, x, y], a = AB.newAct([sheet.id], name); self.engine.make(sheet.id); self.engine.place(c, sheet.id, M.mul(M.size(wide / c.width, high / c.height), M.move(x, y))); if (self.frameOf()) { var of = AB.framesIn(self.art).of, top = 0; self.art.sheets.forEach(function (x, i) { if (of[x.id]) top = i + 1; }); self.art.sheets.splice(top, 0, sheet); } else { self.nextTo(sheet); self.art.sheets.splice(self.index(self.layer) + 1, 0, sheet); } self.layer = sheet.id;
        a.joints = i.joints.map(function (j) { return {part: j[0], x: j[1], y: j[2], depth: 0}; }); a.poses = i.poses.map(function (l) { return l.map(function (p) { return {x: p[0], y: p[1]}; }); }); A.carry(a, t); A.lie(a, t); a.doll = doll; a.blinks = true; a.skirt = i.person ? i.skirt : null; if (i.person) { a.routine = 'idle'; a.times = 1; } self.art.acts = (self.art.acts || []).concat([a]); self.push(s); self.tell('layers'); self.tell('small', sheet.id); self.see(); if (quiet) return a; if (self.openAct()) self.perform(); return a;
      });
    },
    // 다른 옷, 다른 머리, 다른 얼굴. 자세는 그대로 두고, 한 번 되돌리면 전으로 돌아간다.
    dress: function (look) {
      var self = this, c = this.cast, a = c && c.act, t = a && A.frame(a), id = a && a.sheets.find(function (i) { return self.index(i) >= 0; }); if (!t || !id || !a.doll) return Promise.resolve(false); var on = !!this.show || this.starting, was = a.doll, high = Math.hypot(t[2], t[3]) * AB.figures.high, sets = [a.joints].concat(a.poses), q = t.concat([a.joints.length], a.joints.map(function (j) { return j.part; }), [sets.length]); sets.forEach(function (l) { q = q.concat(flat(l)); }); c.busy = true; this.tell('act');
      return Promise.all([AB.figures.info(was), AB.figures.info(look), AB.figures.picture(look, Math.max(64, Math.min(4096, high))), AB.figures.ask('alike', {was: was, now: look, numbers: q})]).then(function (r) {
        if (self.cast !== c || c.act !== a) return false; self.still(); self.showPose(-1); var n = a.joints.length, all = spots(r[3]), to = all.slice(0, n), stood = r[0].joints.map(function (j) { var p = M.at(t, j[1], j[2]); return {part: j[0], x: p.x, y: p.y}; }), far = Math.hypot(t[2], t[3]) * 24, posed = a.joints.some(function (j) { var s = stood.find(function (s) { return s.part === j.part; }); return j.part < 15 && s && Math.hypot(s.x - j.x, s.y - j.y) > far; }), e = self.engine, s = self.step([e.keep(id)].concat(self.art.sheets[self.index(id)].veil ? [e.keep(self.art.sheets[self.index(id)].veil)] : [])), pic = r[2], sheet = self.art.sheets[self.index(id)], poses = a.poses.map(function (l, i) { return all.slice((i + 1) * n, (i + 2) * n); });
        e.place(pic, id, M.mul(M.size(AB.figures.wide / pic.width, AB.figures.high / pic.height), t)); delete sheet.words; delete sheet.form; if (sheet.place) AB.unplace(self.art, sheet); self.acting = true; self.push(s); self.acting = false;
        self.changeAct(function (a) { a.joints = a.joints.map(function (j) { var k = r[1].joints.find(function (x) { return x[0] === j.part; }), p = k && j.part < 15 ? M.at(t, k[1], k[2]) : j; return {part: j.part, x: p.x, y: p.y, depth: j.depth}; }); a.poses = poses; a.doll = look; a.skirt = r[1].skirt; }, false); c.now = copy(a.joints); self.tell('small', id); if (!posed) return true;
        // 키가 달라지면 관절도 다른 곳에 있다. 새 몸으로 같은 자세를 다시 잡는다.
        return self.bodyFor(a).then(function (b) { if (!b || self.cast !== c) return true; return AB.figures.ask('bend', {seat: b.seat, at: flat(to), rounds: 5}).then(function (corners) { if (self.cast !== c) return true; self.press(a, b, corners); self.changeAct(function (a) { to.forEach(function (p, i) { a.joints[i].x = p.x; a.joints[i].y = p.y; }); }, false); c.now = copy(to); return true; }); });
      }).then(function (ok) { if (self.cast === c) { self.build(); if (ok && on) self.perform(); } self.tell('layers'); self.tell('small', id); return ok; }, function (e) { self.actFailed(c, e); return false; });
    }
  });
})();
