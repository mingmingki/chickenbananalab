/* ABCHICKEND DRAWING 웹판 - 한 장씩 그리는 애니메이션. 책상(Easel)에 붙는 일들이고 화면(DOM)은 모른다.
   폴더 하나(reel)가 필름이고, 그 바로 안의 폴더 하나하나가 한 장이다. 아래 것이 먼저 나온다.
   지금 장만 보이게(shown) 해 두므로 저장 · PSD · 웹툰은 아무것도 몰라도 지금 보이는 대로 나온다. 필름 밖의 레이어는 모든 장에 나온다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, M = AB.M, E = AB.Easel.prototype, T = AB.T, HEAD = '#version 300 es\nprecision highp float; precision highp int; precision highp sampler2D;\n';
  var MOST = 400, HOLD = 48;
  AB.reelWays = [['round', '끝없이', 'loop'], ['swing', '갔다가 돌아오기', 'swing'], ['once', '한 번만', 'once']];
  AB.reelSpeeds = [4, 6, 8, 10, 12, 15, 24, 30];
  // 밝은 색인지
  AB.light = function (c) { c = AB.rgb(c); return c[0] * 0.3 + c[1] * 0.59 + c[2] * 0.11 > 0.5; };
  function num(v, a, b, d) { v = Math.round(Number(v)); return isFinite(v) ? Math.min(b, Math.max(a, v)) : d; }

  // ---------------------------------------------------------------- 그림의 설명에서
  AB.reelOf = function (art) { return (art.folders || []).find(function (f) { return f.reel; }) || null; };
  AB.tidyReel = function (r) { return {fps: num(r.fps, 1, 60, 12), way: AB.reelWays.some(function (w) { return w[0] === r.way; }) ? r.way : 'round'}; };
  // 아래에서 위로 장들(list)과, 레이어마다 든 장(of)
  AB.framesIn = function (art) {
    var r = AB.reelOf(art), o = {list: [], of: {}}, by = {}, had = new Set(); if (!r) return o; art.folders.forEach(function (f) { by[f.id] = f; });
    art.sheets.forEach(function (s) { var f = by[s.folder], n = 0; while (f && f.folder !== r.id && n++ < 12) f = by[f.folder]; if (!f || f === r) return; o.of[s.id] = f; if (!had.has(f)) { had.add(f); o.list.push(f); } }); return o;
  };
  // 필름의 모양을 바로잡는다: 모든 것은 장 안에 있고, 보이는 장은 하나뿐이다. layer: 고른 레이어(있으면 그 장이 보인다)
  AB.squareReel = function (art, layer) {
    var r = null, moved = false, o, now; (art.folders || []).forEach(function (f) { if (f.reel && (r || f.folder)) { delete f.reel; moved = true; } else if (f.reel) r = f; }); if (!r) { (art.folders || []).forEach(function (f) { delete f.hold; }); return moved; }
    art.sheets.forEach(function (s) { if (s.folder !== r.id) return; var f = AB.newFolder(''); f.folder = r.id; f.shown = false; s.folder = f.id; art.folders.push(f); moved = true; });
    o = AB.framesIn(art); now = (layer && o.of[layer]) || o.list.find(function (f) { return f.shown; }) || o.list[0]; r.clip = false; r.open = true;
    art.folders.forEach(function (f) { if (f.folder !== r.id) { delete f.hold; return; } if (f.shown !== (f === now)) { f.shown = f === now; moved = true; } f.blend = -1; f.opacity = 1; f.clip = false; f.open = true; if (f.hold !== undefined) { f.hold = num(f.hold, 1, HOLD, 1); if (f.hold < 2) delete f.hold; } }); return moved;
  };
  // 처음 고를 레이어: 애니메이션이면 지금 장의 맨 위
  AB.firstPick = function (art) { var o = AB.framesIn(art), now = o.list.find(function (f) { return f.shown; }), l = now ? art.sheets.filter(function (s) { return o.of[s.id] === now; }) : art.sheets; return l[l.length - 1].id; };

  // ---------------------------------------------------------------- 양파 껍질: 앞뒤 장을 옅은 색으로 비춰 본다
  AB.shaders.ghost = [HEAD + 'uniform mat3 matrix; uniform vec2 size; out vec2 uv; void main(){ vec2 c=vec2(gl_VertexID&1,gl_VertexID>>1); vec3 p=matrix*vec3(c*size,1.); gl_Position=vec4(p.xy,0.,1.); uv=c; }', HEAD + [
    'in vec2 uv; uniform sampler2D t,over; uniform vec4 tint; uniform float force; uniform int flags; out vec4 o;',
    'vec4 soft(sampler2D s){ vec2 z=vec2(textureSize(s,0)),x=dFdx(uv),y=dFdy(uv); int n=clamp(int(ceil(max(length(x*z),length(y*z))-.05)),1,6); if(n==1) return textureLod(s,uv,0.); vec4 c=vec4(0.); float f=float(n); for(int i=0;i<n;i++) for(int j=0;j<n;j++) c+=textureLod(s,uv+x*((float(i)+.5)/f-.5)+y*((float(j)+.5)/f-.5),0.); return c/(f*f); }',
    // 선은 그 색으로, 칠은 옅게. 밝은 종이에는 곱하고(1) 어두운 종이에는 그냥 얹는다. 지금 장이 덮은 곳은 비운다(2).
    'void main(){ vec4 c=soft(t); float a=c.a*force; vec3 q=c.rgb/max(c.a,.001); float l=dot(q,vec3(.3,.59,.11)); if((flags&2)!=0) a*=1.-soft(over).a; if((flags&1)!=0) o=vec4(mix(vec3(1.),tint.rgb+(1.-tint.rgb)*l*.82,a),1.); else o=vec4(mix(tint.rgb,vec3(1.),l*.55)*a,a); }'
  ].join('\n')];
  var BEFORE = [0.93, 0.27, 0.30, 1], AFTER = [0.10, 0.50, 0.93, 1];
  AB.onion = function (f) { var o = Object.assign({on: true, before: 2, after: 1, force: 0.6, loop: false}, AB.keep.get('onion', {})); if (f) { f(o); AB.keep.set('onion', o); } return o; };
  // m: 종이의 점에서 화면의 점으로
  AB.drawGhosts = function (e, m, W, H, o, bright) {
    var g = e.gear, gl = g.gl, f = M.mul(m, [2 / W, 0, 0, -2 / H, -1, 1]), v = {matrix: [f[0], f[1], 0, f[2], f[3], 0, f[4], f[5], 1], size: [e.w, e.h], over: o.over || null, flags: (bright ? 1 : 0) | (o.over ? 2 : 0)};
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.disable(gl.SCISSOR_TEST); gl.viewport(0, 0, W, H); gl.enable(gl.BLEND); gl.blendEquation(gl.FUNC_ADD); if (bright) gl.blendFunc(gl.DST_COLOR, gl.ZERO); else gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.bindVertexArray(g.vao);
    o.list.forEach(function (x) { v.t = x.pic; v.tint = x.after ? AFTER : BEFORE; v.force = x.force; g.use('ghost', v); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); }); gl.disable(gl.BLEND);
  };

  // ---------------------------------------------------------------- 책상에 붙는 일들
  Object.defineProperties(E, {reel: {get: function () { return this.art.folders ? AB.reelOf(this.art) : null; }}});
  function bare(s) { return !s.words && !s.form && !s.place && !s.doll && !s.flats; }
  function simple(s) { return s.opacity >= 1 && !(s.blend > 0) && !s.clip && (!s.veil || s.veilOff); }
  Object.assign(E, {
    frames: function () { return AB.framesIn(this.art).list; },
    // 목록에 보이는 레이어의 수: 지금 장의 것과 모든 장에 나오는 것
    seenCount: function () { var o = AB.framesIn(this.art), now = o.list.find(function (f) { return f.shown; }); return this.art.sheets.filter(function (s) { return !o.of[s.id] || o.of[s.id] === now; }).length; },
    nowFrame: function () { return this.frames().findIndex(function (f) { return f.shown; }); },
    // 이 레이어(없으면 고른 레이어)가 든 장
    frameOf: function (id) { return AB.framesIn(this.art).of[id || this.layer] || null; },

    // ---- 넘기기. 되돌리기에는 넣지 않는다.
    turnTo: function (i) {
      var l = this.frames(), f = l[i], s, was; if (!f || f.shown) return false; if (this.live) this.end(); this.still(); if (this.cast) this.closeAct(); if (this.tool === 'flats') this.use('brush'); this.settle(true);
      s = this.sheet; was = this.frameOf(); l.forEach(function (x) { x.shown = x === f; }); if (was) this.layer = this.twinOf(f, s, was).id; else if (this.group) this.group = null; this.engine.touch(this.engine.box()); this.tell('layers'); this.tell('small'); this.see(); return true;
    },
    stepFrame: function (d) { var n = this.frames().length, i = this.nowFrame(); return n > 1 && this.turnTo((i + d + n) % n); },
    // 다른 장에서 이 레이어에 해당하는 것: 이름이 같은 것, 없으면 같은 차례
    twinOf: function (f, s, was) { var l = this.inFolder(f.id), i = was ? this.inFolder(was.id).indexOf(s) : 0; return l.find(function (x) { return x.name === s.name; }) || l[Math.max(0, Math.min(i, l.length - 1))]; },

    // ---- 애니메이션 시작과 끝
    // how: 'this' 고른 레이어가 첫 장, 'each' 레이어마다 한 장, 'blank' 그림은 배경으로 두고 빈 장부터
    makeReel: function (how, more) {
      var self = this, r, n; if (this.reel) return false; if (how === 'blank' && !this.room()) return false; r = AB.newFolder(T('애니메이션')); r.reel = AB.tidyReel(more || {});
      this.restack(function (a) {
        var top = AB.layerTree(a.sheets, a.folders), l = a.folders = (a.folders || []).concat([r]), last = null, lone; function frame() { var f = AB.newFolder(''); f.folder = r.id; l.push(f); return f; } function plain(f) { return f.blend < 0 && f.opacity >= 1 && !f.clip && !f.veil; }
        if (how === 'blank') { n = AB.newSheet(T('그림')); n.folder = frame().id; self.engine.make(n.id); self.startLines(n.id); a.sheets.push(n); self.layer = n.id; return; }
        if (how === 'this') { var i = top.findIndex(function (x) { return x.sheet ? x.sheet.id === self.layer : AB.within(a, self.sheet, x.folder.id); }), z = i + 1; while (i > 0 && (top[i].sheet || top[i].folder).clip) i--; while (z < top.length && (top[z].sheet || top[z].folder).clip) z++; lone = top.slice(i, z); last = frame(); lone.forEach(function (x) { (x.sheet || x.folder).folder = last.id; }); return; }
        top.forEach(function (x) { var o = x.sheet || x.folder; if (o.clip && last) { o.folder = last.id; return; } o.shown = true; if (x.folder && plain(o)) { o.folder = r.id; last = o; return; } last = frame(); o.clip = false; o.folder = last.id; });
      }); this.tell('reel'); this.tell('small'); return true;
    },
    // 장들을 보통 폴더로 남기고 애니메이션만 없앤다
    endReel: function () { var r = this.reel; if (!r) return; this.still(); this.settle(true); this.push(this.step()); this.frames().forEach(function (f, i) { if (!f.name) f.name = T('장') + ' ' + (i + 1); delete f.hold; f.open = f.shown; }); delete r.reel; r.open = true; this.later(); this.tell('layers'); this.tell('reel'); this.see(); },
    setReel: function (f, first) { var r = this.reel; if (!r) return; this.acting = true; if (first !== false) this.push(this.step()); this.acting = false; f(r.reel); r.reel = AB.tidyReel(r.reel); this.later(); this.replan(); this.tell('reel'); },
    // 보여 주는 중이면 새 빠르기와 차례로 이어 간다
    replan: function () { var s = this.show; if (!s || !s.plan) return; s.plan = this.reelPlan(); s.length = this.span(); s.at = -1; },

    // ---- 장을 더하고 빼기
    // 지금 장 다음에 같은 레이어들을 가진 빈 장
    freshFrame: function () {
      var self = this, f = this.frames()[this.nowFrame()], r = this.reel, like, own; if (!f) return false; like = this.inFolder(f.id).filter(bare).map(function (s) { return {name: s.name, opacity: s.opacity, blend: s.blend, clip: s.clip}; }); own = this.frameOf() ? this.sheet.name : null; if (!like.length) like = [{name: T('그림')}]; if (AB.partsOf(this.art).length + like.length > this.limit()) { like = like.filter(function (s) { return s.name === own; }).slice(0, 1).concat(like).slice(0, 1); if (!this.room()) return false; }
      this.restack(function (a) { var n = AB.newFolder(''), l = self.inFolder(f.id), made; n.folder = r.id; a.folders.push(n); made = like.map(function (o, i) { var s = Object.assign(AB.newSheet(o.name), o); if (!i) s.clip = false; s.folder = n.id; self.engine.make(s.id); self.startLines(s.id); return s; }); a.sheets.splice.apply(a.sheets, [a.sheets.indexOf(l[l.length - 1]) + 1, 0].concat(made)); self.layer = (made.find(function (s) { return s.name === own; }) || made[made.length - 1]).id; }); this.tell('small'); return true;
    },
    // 지금 장을 그대로 베껴 다음 장으로
    copyFrame: function () { var self = this, f = this.frames()[this.nowFrame()]; if (!f || !this.room(this.partsIn(f).length)) return false; this.restack(function (a) { var own = self.frameOf() ? self.layer : null, names = self.twinFolder(a, f), l; if (own) self.layer = names[own]; else { l = self.inFolder(f.id); self.layer = names[l[l.length - 1].id]; } }); this.tell('small'); return true; },
    // 장 하나의 그림들(마스크까지)
    partsIn: function (f) { var a = this.art; return AB.partsOf({sheets: this.inFolder(f.id), folders: (a.folders || []).filter(function (x) { return AB.within(a, x, f.id); })}); },
    dropFrame: function () {
      var self = this, l = this.frames(), i = this.nowFrame(), f = l[i], next = l[i + 1] || l[i - 1], gone, s = this.sheet, own = this.frameOf(); if (!f) return false; gone = this.inFolder(f.id);
      // 하나뿐인 장은 비우기만 한다
      if (!next) { this.restack(function (a) { var n = AB.newSheet(T('그림')); n.folder = f.id; self.engine.make(n.id); self.startLines(n.id); a.sheets.splice(a.sheets.indexOf(gone[0]), gone.length, n); self.layer = n.id; }); this.tell('small'); return true; }
      this.restack(function (a) { var t = self.twinOf(next, s, own); a.sheets = a.sheets.filter(function (x) { return gone.indexOf(x) < 0; }); f.shown = false; if (own) self.layer = t.id; next.shown = true; }); this.tell('small'); return true;
    },
    // 장들을 이 차례로 다시 놓는다
    orderFrames: function (l) { var self = this; this.restack(function (a) { var o = AB.framesIn(a), at = a.sheets.findIndex(function (s) { return o.of[s.id]; }), all = []; l.forEach(function (f) { all = all.concat(self.inFolder(f.id)); }); a.sheets.splice.apply(a.sheets, [at, all.length].concat(all)); }); },
    moveFrame: function (i, to) { var l = this.frames(), f; to = Math.max(0, Math.min(l.length - 1, to)); if (!l[i] || i === to) return false; f = l.splice(i, 1)[0]; l.splice(to, 0, f); this.orderFrames(l); return true; },
    flipFrames: function () { var l = this.frames(); if (l.length > 1) this.orderFrames(l.reverse()); },
    // 이 장을 몇 칸 동안 보여 줄지
    holdFrame: function (n, first) { var f = this.frames()[this.nowFrame()]; n = num(n, 1, HOLD, 1); if (!f || (f.hold || 1) === n) return; this.acting = true; if (first !== false) this.push(this.step()); this.acting = false; if (n > 1) f.hold = n; else delete f.hold; this.later(); this.replan(); this.tell('reel'); },
    holdAll: function (n) { var l = this.frames(); if (!l.length) return; this.push(this.step()); l.forEach(function (f) { if (n > 1) f.hold = n; else delete f.hold; }); this.later(); this.replan(); this.tell('reel'); },
    // 이 장의 레이어들을 하나로
    pressFrame: function () { var self = this, e = this.engine, f = this.frames()[this.nowFrame()], l = f ? this.inFolder(f.id) : [], x, n; if (l.length < 2) return; this.settle(true); x = this.insideOf(f); n = AB.newSheet(T('합친 그림')); n.folder = f.id; this.restack(function (a) { e.make(n.id); self.gear.copy(x, e.sheets.get(n.id)); self.gear.drop(x); e.mark(n.id, e.box()); a.sheets.splice(a.sheets.indexOf(l[0]), l.length, n); self.layer = n.id; }); this.tell('small', n.id); },

    // ---- 사진이나 영상을 장으로: 빈 장들을 먼저 만들고 그림은 하나씩 채운다
    // n: 몇 장, o: {name, trace: 위에 덧그릴 레이어도} → 그림을 넣을 레이어들의 이름
    emptyShots: function (n, o) {
      var self = this, e = this.engine, r, l, now, each = o.trace ? 2 : 1, ids = [], bare = false; if (!this.reel) this.makeReel(this.art.sheets.length === 1 && !e.bounds(e.sheets.get(this.layer)) ? 'this' : 'blank'); r = this.reel; if (!r) return ids; l = this.frames(); now = l[Math.max(0, this.nowFrame())]; n = Math.min(n, Math.floor((this.limit() - AB.partsOf(this.art).length) / each)); if (n < 1) { this.room(1e6); return ids; }
      bare = l.length === 1 && this.inFolder(now.id).every(function (s) { return !e.bounds(e.sheets.get(s.id)); });
      this.restack(function (a) {
        var mine = self.inFolder(now.id), all = [], i, f, s, t; for (i = 0; i < n; i++) { f = AB.newFolder(''); f.folder = r.id; f.shown = false; a.folders.push(f); s = AB.newSheet(o.name); s.folder = f.id; e.make(s.id); ids.push(s.id); all.push(s); if (o.trace) { s.opacity = 0.45; t = AB.newSheet(T('그림')); t.folder = f.id; e.make(t.id); self.startLines(t.id); all.push(t); } if (!i) self.layer = (t || s).id; }
        a.sheets.splice.apply(a.sheets, [a.sheets.indexOf(mine[mine.length - 1]) + 1, 0].concat(all)); if (bare) a.sheets = a.sheets.filter(function (x) { return mine.indexOf(x) < 0; });
      }); this.tell('reel'); return ids;
    },
    // 그만두어서 비어 있는 장들을 뺀다. 하나도 채우지 못했으면 처음으로 되돌린다.
    dropShots: function (ids, all) { var self = this, o = AB.framesIn(this.art), gone = ids.map(function (id) { return o.of[id]; }).filter(Boolean); if (!gone.length) return; if (all) { this.undo(); return; } this.restack(function (a) { var here = gone.indexOf(o.of[self.layer]) >= 0, left, l; a.sheets = a.sheets.filter(function (s) { return gone.indexOf(o.of[s.id]) < 0; }); if (here) { left = o.list.filter(function (f) { return gone.indexOf(f) < 0; }); l = self.inFolder(left[left.length - 1].id); self.layer = l[l.length - 1].id; } }); this.tell('reel'); },
    fillShot: function (id, c) { var e = this.engine, k = Math.min(e.w / c.width, e.h / c.height); if (!e.sheets.has(id)) return false; e.place(c, id, M.mul(M.size(k), M.move((e.w - c.width * k) / 2, (e.h - c.height * k) / 2))); this.later(); this.tell('small', id); this.see(); return true; },

    // ---- 관절로 움직이는 것을 장으로 바꾼다. 그다음에는 한 장씩 손으로 고칠 수 있다.
    // 이 기기에서 만들 수 있는 장 수와 빠르기 {fps, n}. 안 되면 null
    bakeSize: function (a) { var l = this.art.loop || 3, each = a.sheets.length, free = this.limitWith(true) - AB.partsOf(this.art).length; return [12, 10, 8, 6].map(function (f) { return {fps: f, n: Math.round(l * f)}; }).find(function (o) { return o.n * each <= free; }) || null; },
    bakeAct: function (act, step, gone) {
      var self = this, e = this.engine, g = this.gear, size = this.reel ? null : this.bakeSize(act), made = [], s; if (!size) { if (!this.reel) this.say(T('이 기기에서는 장을 더 만들 수 없습니다. 종이를 작게 하면 더 만들 수 있습니다.')); return Promise.resolve(false); } this.closeAct(); this.still(); this.settle(true); function clean() { if (s) s.close(); s = null; }
      return (AB.act.bends(act) ? this.bodyFor(act) : Promise.resolve(null)).then(function (b) {
        var bodies = {}, i = 0, same = JSON.stringify(self.art.acts), l = act.sheets.filter(function (x) { return e.sheets.has(x); }); bodies[act.id] = b; s = new AB.Show(self, {long: Math.max(e.w, e.h), bodies: bodies, only: act}); return s.ready.then(function next() {
          if (gone() || self.closed || JSON.stringify(self.art.acts) !== same) return false; if (i >= size.n) return put(l); return s.frame(i / size.n).then(function () { var p = s.players[0], one = l.map(function (_, j) { var id = AB.uid(), x; e.make(id); x = e.sheets.get(id); if (p && p.layers[j]) g.paste(p.layers[j].onto, x, M.size(e.w / s.engine.w, e.h / s.engine.h), 0); e.mark(id, e.box()); return id; }); made.push(one); i++; step(i / size.n); return next(); });
        });
      }).then(function (ok) { clean(); if (!ok) made.forEach(function (l) { l.forEach(function (id) { e.remove(id); }); }); return ok; }, function (x) { clean(); made.forEach(function (l) { l.forEach(function (id) { e.remove(id); }); }); throw x; });
      function put(l) {
        self.restack(function (a) {
          var r = AB.newFolder(T('애니메이션')), from = a.sheets.filter(function (x) { return l.indexOf(x.id) >= 0; }), top = AB.foldersAround(a, from[0].folder)[0], at = -1, all = []; r.reel = AB.tidyReel({fps: size.fps}); a.folders = (a.folders || []).concat([r]); a.sheets.forEach(function (x, i) { if (x === from[0] || (top && AB.within(a, x, top.id))) at = i; });
          made.forEach(function (ids, n) { var f = AB.newFolder(''); f.folder = r.id; f.shown = !n; a.folders.push(f); from.forEach(function (x) { var o = Object.assign({}, x, {id: ids[l.indexOf(x.id)], folder: f.id, shown: true, lock: false}); ['veil', 'veilOff', 'doll', 'place', 'words', 'form', 'flats'].forEach(function (k) { delete o[k]; }); all.push(o); }); });
          a.sheets.splice.apply(a.sheets, [at + 1, 0].concat(all)); a.sheets = a.sheets.filter(function (x) { return from.indexOf(x) < 0; }); a.acts = (a.acts || []).filter(function (x) { return x.id !== act.id; }); self.layer = all[from.length - 1].id;
        }); self.tell('reel'); self.tell('small'); return true;
      }
    },

    // ---- 모든 장의 같은 이름 레이어에 한꺼번에
    twins: function () { var s = this.sheet, o = AB.framesIn(this.art).of; return o[s.id] ? this.art.sheets.filter(function (x) { return o[x.id] && x.name === s.name; }) : []; },
    showTwins: function (on) { var l = this.twins(); if (!l.length) return; this.push(this.step()); l.forEach(function (s) { s.shown = on; }); this.engine.touch(this.engine.box()); this.later(); this.tell('layers'); this.tell('reel'); this.see(); },
    paleTwins: function (v, first) { var l = this.twins(); if (!l.length) return; if (first !== false) this.push(this.step()); l.forEach(function (s) { s.opacity = v; }); this.engine.touch(this.engine.box()); this.later(); this.see(); if (first !== false) this.tell('reel'); },
    // 한 장에 그것 하나뿐이면 빈 레이어를 남긴다
    dropTwins: function () { var self = this, l = this.twins(), o = AB.framesIn(this.art); if (!l.length) return; this.restack(function (a) { o.list.forEach(function (f) { var mine = self.inFolder(f.id), n; if (!mine.every(function (s) { return l.indexOf(s) >= 0; })) return; n = AB.newSheet(T('그림')); n.folder = f.id; self.engine.make(n.id); self.startLines(n.id); a.sheets.splice(a.sheets.indexOf(mine[mine.length - 1]) + 1, 0, n); if (mine.some(function (s) { return s.id === self.layer; })) self.layer = n.id; }); a.sheets = a.sheets.filter(function (s) { return l.indexOf(s) < 0; }); if (self.index(self.layer) < 0) { var now = self.inFolder(self.frames()[Math.max(0, self.nowFrame())].id); self.layer = now[now.length - 1].id; } }); this.tell('small'); },
    // 모든 장에 새 레이어 하나씩. 아래(under)면 밑색, 위면 선을 그릴 자리
    addTwins: function (name, under) { var self = this, l = this.frames(), own = this.frameOf(); if (!l.length || !this.room(l.length)) return false; this.restack(function (a) { l.forEach(function (f) { var mine = self.inFolder(f.id), n = AB.newSheet(name), at = a.sheets.indexOf(mine[under ? 0 : mine.length - 1]) + (under ? 0 : 1); n.folder = f.id; self.engine.make(n.id); self.startLines(n.id); a.sheets.splice(at, 0, n); if (own ? f === own : f.shown) self.layer = n.id; }); }); this.tell('small'); return true; },

    // ---- 장의 그림 한 장
    // 안에서 보이는 것들. 장 자신은 풀어 준다.
    insideFrame: function (f) { var a = this.art; function free(s) { s = Object.assign({}, s); if (s.folder === f.id) delete s.folder; return s; } return {sheets: this.inFolder(f.id).map(free), folders: (a.folders || []).filter(function (o) { return AB.within(a, o, f.id); }).map(free)}; },
    // 장 하나를 한 장의 그림으로 만들어 use에 넘긴다. 레이어 하나뿐이면 그대로 쓴다. 넘긴 그림은 그때만 쓸 수 있다.
    withFrame: function (f, use) {
      var e = this.engine, o = this.insideFrame(f), l = o.sheets.filter(function (s) { return s.shown && s.opacity > 0; }), x; if (!l.length) return null; if (!o.folders.length && l.length === 1 && simple(l[0])) { x = e.sheets.get(l[0].id); return x ? use(x, true) : null; }
      e.touch(e.box()); e.compose({paperShown: false, sheets: o.sheets, folders: o.folders}, null); x = use(e.whole, false); e.touch(e.box()); return x;
    },
    // 장의 모습이 달라졌는지 아는 이름
    frameKey: function (f) { var e = this.engine, o = this.insideFrame(f); return JSON.stringify([o.sheets.map(function (s) { return [s.id, s.shown, s.opacity, s.blend, s.clip, s.folder, s.veil, s.veilOff, e.age.get(s.id) || 0, s.veil ? e.age.get(s.veil) || 0 : 0]; }), o.folders.map(function (s) { return [s.id, s.shown, s.opacity, s.blend, s.clip, s.folder, s.veil, s.veilOff]; })]); },
    // 몇 장은 합친 그림으로 들고 있는다
    framePic: function (f) {
      var g = this.gear, e = this.engine, l = this.plates = this.plates || [], i = l.findIndex(function (p) { return p.id === f.id; }), p = i < 0 ? null : l.splice(i, 1)[0], key, out; if (p && (p.engine !== e || !p.pic.t)) { g.drop(p.pic); p = null; } key = p && this.live ? p.key : this.frameKey(f); if (p && p.key === key) { l.unshift(p); return p.pic; }
      out = this.withFrame(f, function (x, own) { if (own) return x; var pic = p ? p.pic : g.picture(e.w, e.h); g.copy(x, pic); l.unshift({id: f.id, key: key, pic: pic, engine: e}); p = null; while (l.length > 8) g.drop(l.pop().pic); return pic; }); if (p) g.drop(p.pic); return out;
    },
    dropPlates: function () { var g = this.gear; (this.plates || []).forEach(function (p) { g.drop(p.pic); }); this.plates = []; },
    frameLook: function (f, long) { var e = this.engine; return this.withFrame(f, function (x) { return e.small(x, long); }); },
    // 비춰 볼 앞뒤 장들. 없으면 null
    ghosts: function () {
      var o = AB.onion(), l, n, i, all, self = this, list = []; if (!o.on || this.show || this.starting || this.trip || this.cast || !this.reel) return null; all = this.reel; if (!all.shown || !all.opacity) return null; l = this.frames(); n = l.length; i = l.findIndex(function (f) { return f.shown; }); if (n < 2 || i < 0) return null;
      function put(k, after, far) { var w = i + (after ? k : -k), f, pic; if (w < 0 || w >= n) { if (!o.loop || k >= n) return; w = (w + n) % n; } if (w === i) return; f = l[w]; pic = self.framePic(f); if (pic) list.push({pic: pic, after: after, force: o.force * [1, 0.6, 0.36][far]}); } for (var k = Math.max(o.before, o.after); k > 0; k--) { if (k <= o.after) put(k, true, k - 1); if (k <= o.before) put(k, false, k - 1); }
      return list.length ? {list: list, over: this.framePic(l[i])} : null;
    },

    // ---------------------------------------------------------------- 보여 주는 차례
    // ticks: 칸마다 몇째 장. 갔다가 돌아올 때 양 끝은 한 번씩만 나온다.
    reelPlan: function () { var r = this.reel, l, t = [], i; if (!r || !r.shown || !(r.opacity > 0)) return null; l = this.frames(); if (!l.length) return null; function put(i) { for (var n = l[i].hold || 1; n > 0; n--) t.push(i); } for (i = 0; i < l.length; i++) put(i); if (r.reel.way === 'swing') for (i = l.length - 2; i > 0; i--) put(i); return {fps: r.reel.fps, way: r.reel.way, ticks: t, seconds: t.length / r.reel.fps, ids: l.map(function (f) { return f.id; })}; },
    // 처음으로 돌아올 때까지의 시간. 날리는 것과 함께면 장들이 몇 바퀴 돌아 맞춘다.
    span: function () { var a = this.art, loop = a.loop || 3, p = this.reelPlan(); if (!p || p.ids.length < 2) return loop; if (!this.moving().length && !a.fall && !a.lens) return p.seconds; return p.seconds * Math.max(1, Math.round(loop / p.seconds)); },
    // 이 장을 펼친 그림의 설명(보여 줄 때만 쓴다)
    artAt: function (id, clear) { var a = this.art, r = this.reel; return Object.assign({}, a, {paperShown: a.paperShown && !clear, folders: a.folders.map(function (f) { return f.folder === r.id ? Object.assign({}, f, {shown: f.id === id}) : f; })}); }
  });
})();
