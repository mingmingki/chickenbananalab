/* ABCHICKEND DRAWING 웹판 - 종이를 보여 주는 화면과 손·펜·마우스. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, R = AB.R, M = AB.M;

  function View(stage, easel, hooks) {
    this.stage = stage; this.easel = easel; this.hooks = hooks || {}; this.gl = stage.querySelector('[data-gl]'); this.top = stage.querySelector('[data-top]'); this.pen = this.top.getContext('2d'); this.place = M.one(); this.need = false; this.fingers = new Map(); this.active = null; this.path = null; this.hover = null; this.penSeen = 0; this.mirrored = false; this.grey = false; this.moved = false; this.guideOpen = false; this.hold = null; this.speed = 0; this.listen(); this.watch();
  }
  View.prototype = {
    watch: function () { var self = this, e = this.easel; e.when('see', function () { self.draw(); }).when('mask', function () { self.ants(); }).when('tool', function () { self.path = null; self.cursor(); self.draw(); if (e.tool === 'move') e.lift(); }).when('tip', function () { self.draw(); }).when('part', function () { self.cursor(); self.draw(); }).when('paper', function () { self.fit(); self.ants(); }); },
    // ---- 크기와 자리
    size: function () { var b = this.stage.getBoundingClientRect(), d = Math.min(3, window.devicePixelRatio || 1); if (!b.width || !b.height) return; var self = this; this.w = b.width; this.h = b.height; this.dpr = d; [this.gl, this.top].forEach(function (c) { var w = Math.round(b.width * d), h = Math.round(b.height * d); if (c.width !== w) c.width = w; if (c.height !== h) c.height = h; }); if (!this.moved) this.fit(); else self.draw(); this.paint(); },
    clear: function () { var i = this.hooks.insets ? this.hooks.insets() : {}; return {x: (i.left || 0) + 16, y: (i.top || 0) + 16, w: Math.max(60, this.w - (i.left || 0) - (i.right || 0) - 32), h: Math.max(60, this.h - (i.top || 0) - (i.bottom || 0) - 32)}; },
    fit: function () { var a = this.easel.art, c = this.clear(), k = Math.min(c.w / a.width, c.h / a.height); this.place = M.mul(M.size(this.mirrored ? -k : k, k), M.move(c.x + c.w / 2 + (this.mirrored ? 1 : -1) * a.width * k / 2, c.y + c.h / 2 - a.height * k / 2)); this.moved = false; this.changed(); },
    full: function () { this.zoomTo(1 / this.dpr); }, zoom: function () { return M.zoom(this.place); }, changed: function () { this.draw(); if (this.hooks.zoomed) this.hooks.zoomed(this.zoom() * (this.dpr || 1)); },
    about: function (x, y, t) { this.place = M.mul(this.place, M.about(x, y, t)); this.moved = true; this.changed(); },
    zoomBy: function (k, x, y) { var z = this.zoom(), n = Math.min(40, Math.max(0.02, z * k)); this.about(x === undefined ? this.w / 2 : x, y === undefined ? this.h / 2 : y, M.size(n / z)); }, zoomTo: function (z) { this.zoomBy(z / this.zoom()); },
    pan: function (x, y) { this.place = M.mul(this.place, M.move(x, y)); this.moved = true; this.changed(); }, turn: function (w) { this.about(this.w / 2, this.h / 2, M.turn(w)); },
    straight: function () { var p = this.place, w = Math.atan2(p[1], p[0]); if (this.mirrored) w = Math.atan2(-p[1], -p[0]); this.turn(-w); },
    mirror: function () { this.mirrored = !this.mirrored; this.about(this.w / 2, this.h / 2, [-1, 0, 0, 1, 0, 0]); },
    rest: function () { var p = this.place, w = Math.atan2(p[1], p[0]), n = Math.round(w / (Math.PI / 2)) * Math.PI / 2; if (w !== n && Math.abs(w - n) < 0.09) this.turn(n - w); var a = this.easel.art, m = M.at(p, a.width / 2, a.height / 2), k = this.zoom() * Math.max(a.width, a.height); if (k < 90 || m.x < -k / 2 || m.y < -k / 2 || m.x > this.w + k / 2 || m.y > this.h + k / 2) this.fit(); },
    paper: function (x, y) { return M.at(M.inv(this.place), x, y); }, screen: function (x, y) { return M.at(this.place, x, y); },

    // ---- 그리기
    draw: function () { if (this.need || this.off) return; this.need = true; var self = this; requestAnimationFrame(function () { self.need = false; self.paint(); }); },
    paint: function () { if (this.off || !this.w || this.easel.closed || this.easel.gear.gl.isContextLost()) return; var e = this.easel, dark = document.documentElement.dataset.look !== 'light'; var f = e.face(), m = f.m ? M.mul(f.m, this.place) : this.place; if (!f.m) e.compose(); f.engine.show(M.mul(m, M.size(this.dpr)), this.gl.width, this.gl.height, {desk: dark ? [0.115, 0.12, 0.13] : [0.83, 0.84, 0.85], dark: dark ? [0.24, 0.24, 0.25, 1] : [0.84, 0.84, 0.85, 1], bright: dark ? [0.31, 0.31, 0.32, 1] : [0.95, 0.95, 0.96, 1], time: (performance.now() / 900) % 60, tile: e.art.guide.tile, grey: this.grey}); this.overlay(); },
    ants: function () { var self = this, on = !!this.easel.engine.mask; if (on && !this.timer) this.timer = setInterval(function () { if (!document.hidden) self.draw(); }, 90); if (!on && this.timer) { clearInterval(this.timer); this.timer = 0; } this.draw(); },
    line: function (f, dash) { var g = this.pen; [['rgba(255,255,255,.95)', 3], ['#0b8f86', 1.4]].forEach(function (s) { g.beginPath(); f(g); g.setLineDash(dash || []); g.strokeStyle = s[0]; g.lineWidth = s[1]; g.stroke(); }); g.setLineDash([]); },
    overlay: function () {
      var g = this.pen, e = this.easel, a = e.art, self = this, d = this.dpr; g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, this.top.width, this.top.height); g.setTransform(d, 0, 0, d, 0, 0); var c = [[0, 0], [a.width, 0], [a.width, a.height], [0, a.height]].map(function (p) { return self.screen(p[0], p[1]); });
      function frame() { c.forEach(function (p, i) { if (i) g.lineTo(p.x, p.y); else g.moveTo(p.x, p.y); }); g.closePath(); }
      g.beginPath(); frame(); g.strokeStyle = 'rgba(0,0,0,.35)'; g.lineWidth = 1; g.stroke();
      var l = e.trip ? [] : AB.guideLines(a.guide, a.width, a.height); if (l.length) { g.save(); g.beginPath(); frame(); g.clip(); g.beginPath(); l.forEach(function (q) { var x = self.screen(q[0], q[1]), y = self.screen(q[2], q[3]); g.moveTo(x.x, x.y); g.lineTo(y.x, y.y); }); g.strokeStyle = 'rgba(13,148,136,.6)'; g.lineWidth = 1; g.stroke(); g.restore(); }
      if (this.guideOpen && (a.guide.mirror !== 'none' || a.guide.grid === 'perspective')) { var o = this.screen(a.width * a.guide.x, a.height * a.guide.y); g.beginPath(); g.arc(o.x, o.y, 9, 0, 7); g.fillStyle = '#fff'; g.fill(); g.lineWidth = 3; g.strokeStyle = '#0b8f86'; g.stroke(); }
      if (e.cast && !e.show && !e.starting) this.drawJoints(g); if (e.part) this.drawFrame(g); if (this.snapLines) this.snapLines.forEach(function (q) { var x = self.screen(q[0], q[1]), y = self.screen(q[2], q[3]); g.beginPath(); g.moveTo(x.x, x.y); g.lineTo(y.x, y.y); g.strokeStyle = '#ec4899'; g.lineWidth = 1; g.stroke(); });
      var p = this.path; if (p && p.length) {
        if (e.tool === 'select') this.line(function (g) { if (e.choice === 'free') p.forEach(function (q, i) { var s = self.screen(q.x, q.y); if (i) g.lineTo(s.x, s.y); else g.moveTo(s.x, s.y); }); else self.shapePath(g, p[0], p[p.length - 1], e.choice === 'oval'); }, [6, 4]);
        if (e.tool === 'shape' && p.length > 1) this.line(function (g) { self.shapePath(g, p[0], p[1], false); }, [6, 4]);
        if (e.tool === 'fill' && p.length > 1) { var s = this.screen(p[0].x, p[0].y), t = this.screen(p[1].x, p[1].y); this.line(function (g) { g.moveTo(s.x, s.y); g.lineTo(t.x, t.y); }); [s, t].forEach(function (q, i) { g.beginPath(); g.arc(q.x, q.y, 7, 0, 7); g.fillStyle = i ? (e.pour.second === 'clear' ? '#fff' : AB.hex(e.other)) : AB.hex(e.color); g.fill(); g.strokeStyle = '#fff'; g.lineWidth = 2; g.stroke(); }); }
      }
      var h = this.hover; if (h && !e.trip && !this.panning && ['brush', 'eraser', 'smudge', 'warp'].indexOf(e.tool) >= 0 && !this.hold) { var r = (e.tool === 'warp' ? e.warp.size : e.tip.size) * e.unit * this.zoom() / 2; if (r > 2) { [['rgba(255,255,255,.9)', 2.4], ['rgba(20,24,28,.85)', 1]].forEach(function (s) { g.beginPath(); g.arc(h.x, h.y, r, 0, 7); g.strokeStyle = s[0]; g.lineWidth = s[1]; g.stroke(); }); } }
    },
    shapePath: function (g, a, b, oval) { var x0 = Math.min(a.x, b.x), y0 = Math.min(a.y, b.y), x1 = Math.max(a.x, b.x), y1 = Math.max(a.y, b.y), self = this, i; if (oval) for (i = 0; i <= 60; i++) { var w = i / 60 * 2 * Math.PI, s = self.screen((x0 + x1) / 2 + Math.cos(w) * (x1 - x0) / 2, (y0 + y1) / 2 + Math.sin(w) * (y1 - y0) / 2); if (i) g.lineTo(s.x, s.y); else g.moveTo(s.x, s.y); } else { [[x0, y0], [x1, y0], [x1, y1], [x0, y1]].forEach(function (q, i) { var s = self.screen(q[0], q[1]); if (i) g.lineTo(s.x, s.y); else g.moveTo(s.x, s.y); }); g.closePath(); } },
    // 옮기는 조각의 틀: 모서리 넷(비율 그대로), 변 넷(늘이기), 위의 손잡이(돌리기)
    knobs: function () { var e = this.easel, b = e.part.bounds, m = M.mul(e.shift, this.place), o = [], cx = (b.x0 + b.x1) / 2, cy = (b.y0 + b.y1) / 2; [[b.x0, b.y0], [cx, b.y0], [b.x1, b.y0], [b.x1, cy], [b.x1, b.y1], [cx, b.y1], [b.x0, b.y1], [b.x0, cy]].forEach(function (p, i) { var s = M.at(m, p[0], p[1]); o.push({x: s.x, y: s.y, lx: p[0], ly: p[1], side: i % 2 === 1, i: i}); }); var t = o[1], z = M.at(m, cx, cy), d = Math.max(1, Math.hypot(t.x - z.x, t.y - z.y)); o.push({x: t.x + (t.x - z.x) / d * 34, y: t.y + (t.y - z.y) / d * 34, turn: true, i: 8, cx: z.x, cy: z.y}); return o; },
    // 관절: 뼈대의 선과 끌 수 있는 점
    drawJoints: function (g) {
      var c = this.easel.cast, self = this, a = c.act; if (!a || !c.now.length || (c.page === 'motion' && c.pose < 0)) return; var l = c.now.map(function (p) { return self.screen(p.x, p.y); }), at = {}; a.joints.forEach(function (j, i) { if (j.part < 15) at[j.part] = i; });
      if (c.person) this.line(function (g) { [[0, 1], [1, 2], [1, 3], [3, 4], [4, 5], [1, 6], [6, 7], [7, 8], [0, 9], [9, 10], [10, 11], [0, 12], [12, 13], [13, 14]].forEach(function (b) { var p = l[at[b[0]]], q = l[at[b[1]]]; if (p && q) { g.moveTo(p.x, p.y); g.lineTo(q.x, q.y); } }); });
      l.forEach(function (p, i) { var on = i === c.chosen; g.beginPath(); g.arc(p.x, p.y, on ? 9.5 : AB.room.touch ? 8.5 : 7, 0, 7); g.fillStyle = on ? '#0b8f86' : a.joints[i].part === 15 ? '#ffd84d' : '#fff'; g.fill(); g.lineWidth = 2.4; g.strokeStyle = on ? '#fff' : '#0b8f86'; g.stroke(); });
    },
    drawFrame: function (g) { var k = this.knobs(); this.line(function (g) { [0, 2, 4, 6].forEach(function (n, i) { if (i) g.lineTo(k[n].x, k[n].y); else g.moveTo(k[n].x, k[n].y); }); g.closePath(); g.moveTo(k[1].x, k[1].y); g.lineTo(k[8].x, k[8].y); }); var small = Math.hypot(k[0].x - k[2].x, k[0].y - k[2].y) < 60 || Math.hypot(k[0].x - k[6].x, k[0].y - k[6].y) < 60; k.forEach(function (p) { if (p.side && small) return; g.beginPath(); if (p.turn) g.arc(p.x, p.y, 8, 0, 7); else if (p.side) g.arc(p.x, p.y, 5, 0, 7); else g.rect(p.x - 6, p.y - 6, 12, 12); g.fillStyle = p.turn ? '#0b8f86' : '#fff'; g.fill(); g.lineWidth = 2; g.strokeStyle = p.turn ? '#fff' : '#0b8f86'; g.stroke(); }); },

    // ---- 손과 펜
    cursor: function () { if (this.easel.trip) { this.top.style.cursor = 'grab'; return; } var t = this.easel.tool, c = {select: 'crosshair', fill: 'crosshair', shape: 'crosshair', text: 'text', hand: 'grab', pick: 'crosshair', move: 'move', act: 'default'}[t] || 'none'; if (this.hold === 'hand' || this.panning) c = 'grab'; if (this.hold === 'pick') c = 'crosshair'; if (c === 'none' && (t === 'warp' ? this.easel.warp.size : this.easel.tip.size) * this.easel.unit * this.zoom() < 7) c = 'crosshair'; this.top.style.cursor = c; },
    spot: function (e) { var b = this.box; return {x: e.clientX - b.left, y: e.clientY - b.top}; },
    contact: function (e, first) {
      var s = this.spot(e), p = this.paper(s.x, s.y), c = {x: p.x, y: p.y, force: 1, lean: 0, roll: 0}, t = e.timeStamp;
      if (e.pointerType === 'pen' && (e.pressure > 0 || this.pressed)) { this.pressed = this.pressed || (e.pressure > 0 && e.pressure !== 0.5); c.force = Math.pow(Math.min(1, e.pressure), AB.keep.get('press', 0.8)); var alt = e.altitudeAngle; if (alt === undefined && (e.tiltX || e.tiltY)) alt = Math.atan(1 / Math.hypot(Math.tan(e.tiltX * Math.PI / 180), Math.tan(e.tiltY * Math.PI / 180))); if (alt !== undefined) c.lean = Math.min(1, Math.max(0, 1 - alt / (Math.PI / 2))); if (e.twist) c.roll = e.twist * Math.PI / 180; this.last = {x: s.x, y: s.y, t: t}; return c; }
      // 마우스와 손가락에는 필압이 없다: 천천히 그으면 굵고 빠르면 가늘다. 처음은 가늘게 들어간다.
      if (AB.keep.get('speed', true)) { if (first) { this.speed = 500; this.grown = 0; } else { var l = this.last, d = Math.hypot(s.x - l.x, s.y - l.y), v = t > l.t ? d / (t - l.t) * 1000 : this.speed; this.speed += (v - this.speed) * 0.22; this.grown += d; this.way = {x: p.x - this.lastPaper.x, y: p.y - this.lastPaper.y}; } c.force = Math.min(1, Math.max(0.3, 1 - (this.speed - 150) / 2600)) * Math.min(1, 0.35 + this.grown / 46); } else c.force = 0.8; this.last = {x: s.x, y: s.y, t: t}; this.lastPaper = p; return c;
    },
    listen: function () {
      var self = this, t = this.top, on = function (n, f, o) { t.addEventListener(n, f, o); }; this.box = t.getBoundingClientRect();
      on('pointerdown', function (e) { self.box = t.getBoundingClientRect(); self.down(e); }); on('pointermove', function (e) { self.go(e); }); on('pointerup', function (e) { self.up(e); }); on('pointercancel', function (e) { self.lost(e); }); on('pointerleave', function () { self.hover = null; self.draw(); }); on('contextmenu', function (e) { e.preventDefault(); });
      ['touchstart', 'touchmove', 'touchend'].forEach(function (n) { on(n, function (e) { e.preventDefault(); }, {passive: false}); });
      on('wheel', function (e) { e.preventDefault(); self.box = t.getBoundingClientRect(); var s = self.spot(e), y = e.deltaY * (e.deltaMode === 1 ? 32 : e.deltaMode === 2 ? 400 : 1), x = e.deltaX * (e.deltaMode === 1 ? 32 : 1), trip = self.easel.trip, wheel = e.deltaMode === 1 || (!e.deltaX && Math.abs(e.deltaY) >= 80 && !e.ctrlKey); if (self.active) return; if (trip) { var q = trip.span() * 0.075; if (e.ctrlKey) trip.walk(0, 0, -y * 0.046); else if (e.shiftKey) trip.walk(0, -(y || x) * q, 0); else trip.walk(x * q, 0, -y * q); return; } if (e.altKey && !e.ctrlKey) self.about(s.x, s.y, M.turn(y * 0.002)); else if (e.ctrlKey || e.metaKey || (wheel && !e.shiftKey)) self.zoomBy(Math.exp(-y * (e.ctrlKey && !wheel ? 0.01 : 0.0016)), s.x, s.y); else if (e.shiftKey && !x) self.pan(-y, 0); else self.pan(-x, -y); }, {passive: false});
      // 맥 사파리의 트랙패드 손짓
      var g0 = null; on('gesturestart', function (e) { e.preventDefault(); g0 = {s: 1, r: 0}; }); on('gesturechange', function (e) { e.preventDefault(); if (!g0 || self.fingers.size) return; if (self.easel.trip) { self.easel.trip.walk(0, 0, Math.log2(e.scale / g0.s) * 3.2); g0 = {s: e.scale, r: e.rotation}; return; } var s = self.spot(e); self.zoomBy(e.scale / g0.s, s.x, s.y); self.about(s.x, s.y, M.turn((e.rotation - g0.r) * Math.PI / 180)); g0 = {s: e.scale, r: e.rotation}; }); on('gestureend', function (e) { e.preventDefault(); g0 = null; if (!self.easel.trip) self.rest(); });
    },
    down: function (e) {
      if (this.hooks.down) this.hooks.down(e); var s = this.spot(e), self = this; if (this.easel.trip) { this.downTrip(e, s); return; } if (e.pointerType === 'pen') { this.penSeen = performance.now(); if (this.active && this.active.type === 'touch') this.drop(); this.fingers.clear(); this.pinch = null; }
      if (e.pointerType === 'touch') { this.fingers.set(e.pointerId, {x: s.x, y: s.y, x0: s.x, y0: s.y}); if (this.active && this.active.type === 'pen') return; if (this.fingers.size > 1) { if (this.active) this.drop(); if (!this.pinch) this.pinch = {t: performance.now(), n: 0, far: 0}; this.pinch.n = Math.max(this.pinch.n, this.fingers.size); return; } }
      if (this.active) return; try { this.top.setPointerCapture(e.pointerId); } catch (x) { /* 이미 끝난 손끝 */ }
      var palm = e.pointerType === 'touch' && this.penSeen && !AB.keep.get('finger', false) && ['hand', 'move'].indexOf(this.easel.tool) < 0, what = this.easel.tool, k = this.easel, p = this.paper(s.x, s.y); if (palm && performance.now() - this.penSeen < 600) return;
      if (e.button === 1 || this.hold === 'hand' || palm) what = 'hand'; else if (e.button === 2 || this.hold === 'pick' || (e.altKey && what !== 'move' && what !== 'select')) what = 'pick'; else if (e.button === 5 || e.buttons === 32) { this.before = k.tool; k.use('eraser'); what = 'eraser'; } else if (e.button > 0) return;
      if (this.guideOpen && what !== 'hand') { var g = k.art.guide, o = this.screen(k.art.width * g.x, k.art.height * g.y); if ((g.mirror !== 'none' || g.grid === 'perspective') && Math.hypot(o.x - s.x, o.y - s.y) < 24) what = 'middle'; }
      if (what === 'act') { what = k.grabJoint(p, (e.pointerType === 'touch' ? 30 : 16) / this.zoom()) ? 'joint' : 'hand'; } else if (what !== 'hand' && what !== 'pick') k.still();
      this.active = {id: e.pointerId, type: e.pointerType, what: what, x: s.x, y: s.y, at: performance.now(), p: p, far: 0}; this.hover = e.pointerType === 'touch' ? null : s;
      switch (what) {
        case 'brush': case 'eraser': case 'smudge': if (!k.begin(this.contact(e, true), e.pointerType !== 'pen')) this.active = null; else { if (e.pointerType === 'touch' && what === 'brush') { clearTimeout(this.pressing); this.pressing = setTimeout(function () { if (self.active && self.active.far < 7) { k.cancel(); self.active.what = 'pick'; self.pickAt(s, true); if (navigator.vibrate) navigator.vibrate(8); } }, 460); } } break;
        case 'pick': this.pickAt(s, e.pointerType === 'touch'); break; case 'hand': this.panning = true; this.cursor(); break;
        case 'select': k.settle(true); if (k.choice === 'wand') { this.active = null; k.wand(p.x, p.y); } else this.path = [p]; break;
        case 'fill': if (k.pour.mode === 'flat') { this.active = null; k.fill(p.x, p.y); } else this.path = [p, p]; break;
        case 'shape': this.path = [p, p]; break; case 'text': break;
        case 'warp': this.lastPush = p; if (k.warp.mode) { k.bend(p); clearInterval(this.pushing); this.pushing = setInterval(function () { if (self.active) k.bend(self.lastPush); }, 33); } break;
        case 'move': if (!k.part && !k.lift()) { this.active = null; break; } this.active.shift = k.shift; this.active.knob = this.knobAt(s, e.pointerType === 'touch' ? 26 : 14); break;
      }
      this.draw();
    },
    // ---- 입체 배경 안에서: 끌면 둘러보고, 두 손가락이나 휠로 걷는다
    downTrip: function (e, s) {
      if (e.pointerType === 'touch') { this.fingers.set(e.pointerId, {x: s.x, y: s.y, x0: s.x, y0: s.y}); if (this.fingers.size > 1) { this.active = null; this.pinch = {trip: true}; return; } } if (this.active) return; try { this.top.setPointerCapture(e.pointerId); } catch (x) { /* 이미 끝난 손끝 */ }
      var paper = e.button === 1 || this.hold === 'hand'; this.active = {id: e.pointerId, type: e.pointerType, what: paper ? 'hand' : 'look', x: s.x, y: s.y, lx: s.x, ly: s.y, far: 0}; this.panning = paper; this.top.style.cursor = 'grabbing';
    },
    knobAt: function (s, r) { var best = null, d = r; this.knobs().forEach(function (k) { var n = Math.hypot(k.x - s.x, k.y - s.y) + (k.side ? 2 : 0); if (n < d) { d = n; best = k; } }); return best; },
    go: function (e) {
      var s = this.spot(e), self = this, k = this.easel; if (e.pointerType === 'pen') this.penSeen = performance.now(); if (e.pointerType !== 'touch') { this.hover = s; }
      if (e.pointerType === 'touch' && this.fingers.has(e.pointerId)) { if (this.pinch) { this.pinched(e.pointerId, s); return; } var f = this.fingers.get(e.pointerId); f.x = s.x; f.y = s.y; }
      var a = this.active; if (!a || a.id !== e.pointerId) { if (e.pointerType !== 'touch' && !k.trip) { if (k.part && k.tool === 'move') { var n = this.knobAt(s, 14); this.top.style.cursor = n ? (n.turn ? 'grab' : 'nwse-resize') : 'move'; } this.draw(); } return; } a.far = Math.max(a.far, Math.hypot(s.x - a.x, s.y - a.y)); var p = this.paper(s.x, s.y);
      switch (a.what) {
        case 'brush': case 'eraser': case 'smudge': if (a.far >= 7) clearTimeout(this.pressing); var l = e.getCoalescedEvents ? e.getCoalescedEvents() : []; if (!l.length) l = [e]; var still = Math.hypot(s.x - (this.stillAt || s).x, s.y - (this.stillAt || s).y); k.extend(l.map(function (x) { return self.contact(x); })); if (!this.stillAt || still > 2.2) { this.stillAt = s; clearTimeout(this.stilling); if (a.what !== 'smudge' && AB.keep.get('snap', true)) this.stilling = setTimeout(function () { if (self.active === a && k.live && a.far > 24 && k.snap() && navigator.vibrate) navigator.vibrate(12); }, 620); } break;
        case 'joint': k.pullJoint(p); break;
        case 'look': if (k.trip) k.trip.pull(s.x - a.lx, s.y - a.ly); a.lx = s.x; a.ly = s.y; break;
        case 'pick': this.pickAt(s, a.type === 'touch'); break; case 'hand': this.pan(s.x - (a.lx === undefined ? a.x : a.lx), s.y - (a.ly === undefined ? a.y : a.ly)); a.lx = s.x; a.ly = s.y; break;
        case 'select': if (k.choice === 'free') { var q = this.path[this.path.length - 1]; if (Math.hypot(q.x - p.x, q.y - p.y) * this.zoom() > 1.5) this.path.push(p); } else this.path = [a.p, e.shiftKey ? this.square(a.p, p) : p]; this.draw(); break;
        case 'fill': this.path = [a.p, p]; k.slope(a.p, p); break; case 'shape': this.path = [a.p, e.shiftKey ? this.square(a.p, p) : p]; this.draw(); break;
        case 'warp': if (!k.warp.mode) k.bend(p, this.lastPush); this.lastPush = p; this.draw(); break; case 'move': this.dragPart(a, s, p, e); break;
        case 'middle': var g = k.art.guide; g.x = Math.min(1, Math.max(0, p.x / k.art.width)); g.y = Math.min(1, Math.max(0, p.y / k.art.height)); if (Math.abs(g.x - 0.5) * k.art.width * this.zoom() < 6) g.x = 0.5; if (Math.abs(g.y - 0.5) * k.art.height * this.zoom() < 6) g.y = 0.5; k.later(); this.draw(); break;
      }
    },
    square: function (a, b) { var d = Math.max(Math.abs(b.x - a.x), Math.abs(b.y - a.y)); return {x: a.x + d * (b.x < a.x ? -1 : 1), y: a.y + d * (b.y < a.y ? -1 : 1)}; },
    dragPart: function (a, s, p, e) {
      var k = this.easel, b = k.part.bounds, z = this.zoom(), n = a.knob, m = a.shift; this.snapLines = null;
      if (!n) { var x = p.x - a.p.x, y = p.y - a.p.y; if (e.shiftKey) { if (Math.abs(x) > Math.abs(y)) y = 0; else x = 0; } var t = M.mul(m, M.move(x, y)), c = M.at(t, (b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2), W = k.art.width, H = k.art.height, l = []; if (Math.abs(c.x - W / 2) * z < 6) { t = M.mul(t, M.move(W / 2 - c.x, 0)); l.push([W / 2, 0, W / 2, H]); } if (Math.abs(c.y - H / 2) * z < 6) { t = M.mul(t, M.move(0, H / 2 - c.y)); l.push([0, H / 2, W, H / 2]); } if (l.length) this.snapLines = l; k.move(t); return; }
      if (n.turn) { var o = M.at(m, (b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2), w = Math.atan2(p.y - o.y, p.x - o.x) - Math.atan2(a.p.y - o.y, a.p.x - o.x), now = Math.atan2(m[1], m[0]) + w, q = Math.round(now / (Math.PI / 12)) * Math.PI / 12, near = Math.round(now / (Math.PI / 4)) * Math.PI / 4; if (e.shiftKey) w += q - now; else if (Math.abs(now - near) < 0.05) w += near - now; k.move(M.mul(m, M.about(o.x, o.y, M.turn(w)))); return; }
      var u = M.at(M.inv(m), p.x, p.y), ax = b.x0 + b.x1 - n.lx, ay = b.y0 + b.y1 - n.ly, dx = n.lx - ax, dy = n.ly - ay, sx, sy; if (e.altKey) { ax = (b.x0 + b.x1) / 2; ay = (b.y0 + b.y1) / 2; dx = n.lx - ax; dy = n.ly - ay; }
      if (n.side) { sx = dx ? (u.x - ax) / dx : 1; sy = dy ? (u.y - ay) / dy : 1; if (Math.abs(dx) < 1e-6) sx = 1; if (Math.abs(dy) < 1e-6) sy = 1; if (n.i % 4 === 1) sx = 1; else sy = 1; } else if (e.shiftKey) { sx = (u.x - ax) / dx; sy = (u.y - ay) / dy; } else sx = sy = ((u.x - ax) * dx + (u.y - ay) * dy) / (dx * dx + dy * dy);
      function ok(v) { return Math.abs(v) < 0.01 ? (v < 0 ? -0.01 : 0.01) : v; } k.move(M.mul(M.about(ax, ay, M.size(ok(sx), ok(sy))), m));
    },
    pinched: function (id, s) {
      var l = Array.from(this.fingers.entries()), f = this.fingers.get(id), a = l[0][1], b = (l[1] || l[0])[1], x0 = (a.x + b.x) / 2, y0 = (a.y + b.y) / 2, d0 = Math.hypot(a.x - b.x, a.y - b.y), w0 = Math.atan2(b.y - a.y, b.x - a.x); f.x = s.x; f.y = s.y; if (this.pinch.trip) { var t = this.easel.trip; if (!t || l.length < 2 || (id !== l[0][0] && id !== l[1][0])) return; var q = t.span() * 0.075, d2 = Math.hypot(a.x - b.x, a.y - b.y); t.walk(-((a.x + b.x) / 2 - x0) * q, ((a.y + b.y) / 2 - y0) * q, d0 > 20 && d2 > 20 ? Math.log2(d2 / d0) * 3.2 : 0); return; } this.pinch.far = Math.max(this.pinch.far, Math.hypot(s.x - f.x0, s.y - f.y0)); if (l.length < 2 || (id !== l[0][0] && id !== l[1][0]) || this.pinch.far < 8) return;
      var x1 = (a.x + b.x) / 2, y1 = (a.y + b.y) / 2, d1 = Math.hypot(a.x - b.x, a.y - b.y), w1 = Math.atan2(b.y - a.y, b.x - a.x), z = this.zoom(), k = d0 > 10 ? Math.min(40, Math.max(0.02, z * d1 / d0)) / z : 1; this.place = M.mul(this.place, M.mul(M.mul(M.mul(M.move(-x0, -y0), M.size(k)), M.turn(w1 - w0)), M.move(x1, y1))); this.moved = true; this.changed();
    },
    up: function (e) {
      this.fingers.delete(e.pointerId); if (e.pointerType === 'touch' && this.pinch) { if (!this.fingers.size) { var q = this.pinch; this.pinch = null; if (q.trip) return; if (q.far < 12 && performance.now() - q.t < 320) { if (q.n === 2) this.easel.undo(); else if (q.n === 3) this.easel.redo(); } else this.rest(); } return; }
      var a = this.active, k = this.easel; if (!a || a.id !== e.pointerId) return; this.active = null; this.stop(); var s = this.spot(e), p = this.paper(s.x, s.y), self = this, l = this.path; this.path = null; this.snapLines = null;
      switch (a.what) {
        case 'brush': case 'eraser': case 'smudge': var v = a.type !== 'pen' && this.way && this.speed > 260 ? this.way : null; if (v) { var z = Math.hypot(v.x, v.y), most = k.tip.size * k.unit * 0.9; if (z > most && z > 0) v = {x: v.x / z * most, y: v.y / z * most}; } k.end(v); if (this.before) { k.use(this.before); this.before = null; } break;
        case 'pick': this.loupe(null); k.used(k.color); if (k.tool === 'pick' && AB.keep.get('pickback', true)) k.use('brush'); break; case 'hand': this.panning = false; this.cursor(); this.rest(); break;
        case 'select': if (a.far < 4) { if (k.join === 'new') k.unselect(); } else if (k.choice === 'free') k.selectPath(function (g) { g.beginPath(); l.forEach(function (q, i) { if (i) g.lineTo(q.x, q.y); else g.moveTo(q.x, q.y); }); g.fill(); }); else k.selectPath(function (g) { var b = l[1] || p, x = Math.min(a.p.x, b.x), y = Math.min(a.p.y, b.y), w = Math.abs(a.p.x - b.x), h = Math.abs(a.p.y - b.y); if (k.choice === 'oval') { g.beginPath(); g.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, 7); g.fill(); } else g.fillRect(Math.round(x), Math.round(y), Math.round(w), Math.round(h)); }); break;
        case 'look': this.cursor(); break; case 'joint': k.dropJoint(); break;
        case 'fill': k.settle(a.far > 6); break; case 'shape': if (this.hooks.shape) this.hooks.shape(a.p, a.far > 8 ? l[1] || p : null); break; case 'text': if (a.far < 12 && this.hooks.text) this.hooks.text(a.p); break; case 'warp': k.settle(true); break; case 'move': if (this.hooks.moved) this.hooks.moved(); break;
      }
      void self; this.draw();
    },
    stop: function () { clearTimeout(this.pressing); clearTimeout(this.stilling); clearInterval(this.pushing); this.stillAt = null; },
    lost: function (e) { this.fingers.delete(e.pointerId); if (!this.fingers.size) this.pinch = null; if (this.active && this.active.id === e.pointerId) this.drop(); },
    // 두 손가락으로 종이를 옮기려던 것이면 첫 손가락이 그은 것은 없던 일로
    drop: function () { var a = this.active, k = this.easel; this.stop(); this.active = null; this.path = null; this.panning = false; this.loupe(null); if (!a) return; if (k.live) k.cancel(); if (a.what === 'fill' || a.what === 'warp') k.settle(false); if (a.what === 'move' && k.part) k.move(a.shift); if (a.what === 'joint') k.dropJoint(false); this.draw(); },
    pickAt: function (s, big) { var k = this.easel, p = this.paper(s.x, s.y); k.still(); k.compose(); var c = k.engine.color(p.x, p.y); if (c !== null) k.setColor(c); this.loupe(s, c === null ? k.color : c, big); },
    loupe: function (s, c, big) { var l = this.ring; if (!s) { if (l) l.hidden = true; return; } if (!l) { l = this.ring = document.createElement('div'); l.className = 'loupe'; this.stage.appendChild(l); } l.hidden = false; l.style.background = AB.hex(c); l.style.left = Math.min(this.w - 46, Math.max(46, s.x)) + 'px'; l.style.top = Math.max(52, s.y - (big ? 78 : 58)) + 'px'; }
  };
  AB.View = View;
})();
