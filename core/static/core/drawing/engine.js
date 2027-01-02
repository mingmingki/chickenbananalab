/* ABCHICKEND DRAWING 웹판 - 그림 엔진(WebGL2).
   레이어의 점을 바꾸는 일은 모두 여기를 지나고, 바뀐 네모를 기억해 그 부분만 다시 그리고 저장한다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {};

  // ---------------------------------------------------------------- 네모와 행렬
  var R = AB.R = {
    of: function (x0, y0, x1, y1) { return {x0: x0, y0: y0, x1: x1, y1: y1}; },
    w: function (r) { return r.x1 - r.x0; }, h: function (r) { return r.y1 - r.y0; },
    empty: function (r) { return !r || r.x1 <= r.x0 || r.y1 <= r.y0; },
    join: function (a, b) { if (!a) return b; if (!b) return a; return {x0: Math.min(a.x0, b.x0), y0: Math.min(a.y0, b.y0), x1: Math.max(a.x1, b.x1), y1: Math.max(a.y1, b.y1)}; },
    meet: function (a, b) { return {x0: Math.max(a.x0, b.x0), y0: Math.max(a.y0, b.y0), x1: Math.min(a.x1, b.x1), y1: Math.min(a.y1, b.y1)}; },
    grow: function (r, n) { return {x0: r.x0 - n, y0: r.y0 - n, x1: r.x1 + n, y1: r.y1 + n}; }
  };
  // [a,b,c,d,e,f] 캔버스 행렬과 같은 순서. mul(p, q)는 p를 먼저, 그다음 q를 한다.
  var M = AB.M = {
    one: function () { return [1, 0, 0, 1, 0, 0]; },
    mul: function (p, q) { return [p[0] * q[0] + p[1] * q[2], p[0] * q[1] + p[1] * q[3], p[2] * q[0] + p[3] * q[2], p[2] * q[1] + p[3] * q[3], p[4] * q[0] + p[5] * q[2] + q[4], p[4] * q[1] + p[5] * q[3] + q[5]]; },
    move: function (x, y) { return [1, 0, 0, 1, x, y]; }, size: function (x, y) { return [x, 0, 0, y === undefined ? x : y, 0, 0]; },
    turn: function (w) { var c = Math.cos(w), s = Math.sin(w); return [c, s, -s, c, 0, 0]; },
    inv: function (m) { var d = m[0] * m[3] - m[1] * m[2]; if (Math.abs(d) < 1e-12) return M.one(); return [m[3] / d, -m[1] / d, -m[2] / d, m[0] / d, (m[2] * m[5] - m[3] * m[4]) / d, (m[1] * m[4] - m[0] * m[5]) / d]; },
    at: function (m, x, y) { return {x: m[0] * x + m[2] * y + m[4], y: m[1] * x + m[3] * y + m[5]}; },
    about: function (x, y, t) { return M.mul(M.mul(M.move(-x, -y), t), M.move(x, y)); },
    zoom: function (m) { return Math.hypot(m[0], m[1]); }
  };
  AB.rgb = function (c) { return [((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255, 1]; };

  // ---------------------------------------------------------------- 그래픽 칩
  function Gear(canvas) {
    var gl = this.gl = canvas.getContext('webgl2', {alpha: false, antialias: false, depth: false, stencil: false, premultipliedAlpha: true, preserveDrawingBuffer: false, powerPreference: 'high-performance'});
    if (!gl) throw new Error('webgl2');
    this.canvas = canvas; this.half = !!(gl.getExtension('EXT_color_buffer_float') || gl.getExtension('EXT_color_buffer_half_float')); gl.getExtension('OES_texture_float_linear');
    this.programs = {}; this.most = gl.getParameter(gl.MAX_TEXTURE_SIZE); this.vao = gl.createVertexArray(); this.dabs = gl.createVertexArray(); this.dabBuffer = gl.createBuffer();
    gl.bindVertexArray(this.dabs); gl.bindBuffer(gl.ARRAY_BUFFER, this.dabBuffer);
    [[0, 4, gl.FLOAT, false, 0], [1, 3, gl.FLOAT, false, 16], [2, 4, gl.UNSIGNED_BYTE, true, 28], [3, 2, gl.FLOAT, false, 32]].forEach(function (a) { gl.enableVertexAttribArray(a[0]); gl.vertexAttribPointer(a[0], a[1], a[2], a[3], 40, a[4]); gl.vertexAttribDivisor(a[0], 1); });
    gl.bindVertexArray(null); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1); gl.pixelStorei(gl.PACK_ALIGNMENT, 1); gl.disable(gl.DITHER);
    this.blank = this.picture(1, 1); this.wipe(this.blank);
  }
  Gear.prototype = {
    program: function (n) {
      var o = this.programs[n]; if (o) return o; var gl = this.gl, s = AB.shaders[n], p = gl.createProgram();
      [[gl.VERTEX_SHADER, s[0]], [gl.FRAGMENT_SHADER, s[1]]].forEach(function (x) { var h = gl.createShader(x[0]); gl.shaderSource(h, x[1]); gl.compileShader(h); gl.attachShader(p, h); });
      gl.linkProgram(p);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS) && !gl.isContextLost()) { var t = gl.getAttachedShaders(p).map(function (h) { return gl.getShaderInfoLog(h); }).join('\n'); throw new Error('shader ' + n + ': ' + gl.getProgramInfoLog(p) + t); }
      o = {p: p, u: {}, units: 0}; var c = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) || 0; gl.useProgram(p);
      for (var i = 0; i < c; i++) { var a = gl.getActiveUniform(p, i), l = gl.getUniformLocation(p, a.name), u = {l: l, t: a.type}; if (a.type === gl.SAMPLER_2D) { u.unit = o.units++; gl.uniform1i(l, u.unit); } o.u[a.name] = u; }
      return (this.programs[n] = o);
    },
    use: function (n, v) {
      var gl = this.gl, o = this.program(n); gl.useProgram(o.p);
      for (var k in o.u) {
        var u = o.u[k], x = v[k];
        if (u.unit !== undefined) { gl.activeTexture(gl.TEXTURE0 + u.unit); gl.bindTexture(gl.TEXTURE_2D, (x || this.blank).t); continue; }
        if (x === undefined) x = u.t === gl.FLOAT || u.t === gl.INT ? 0 : u.t === gl.FLOAT_VEC2 ? [0, 0] : [0, 0, 0, 0];
        if (u.t === gl.FLOAT) gl.uniform1f(u.l, x); else if (u.t === gl.INT) gl.uniform1i(u.l, x); else if (u.t === gl.FLOAT_VEC2) gl.uniform2f(u.l, x[0], x[1]); else if (u.t === gl.FLOAT_VEC4) gl.uniform4f(u.l, x[0], x[1], x[2], x[3]); else if (u.t === gl.FLOAT_MAT3) gl.uniformMatrix3fv(u.l, false, x);
      }
    },
    picture: function (w, h, f) {
      var gl = this.gl, t = gl.createTexture(), k = f || 'rgba8'; if (!this.half && (k === 'r16f' || k === 'rg16f')) k = k === 'r16f' ? 'r8' : 'rgba8';
      var d = {rgba8: [gl.RGBA8, 4], r8: [gl.R8, 1], r16f: [gl.R16F, 2], rg16f: [gl.RG16F, 4]}[k];
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t); gl.texStorage2D(gl.TEXTURE_2D, 1, d[0], w, h);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      var b = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, b); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
      return {t: t, f: b, w: w, h: h, k: k, bytes: w * h * d[1]};
    },
    drop: function (x) { if (x && x.t) { this.gl.deleteTexture(x.t); this.gl.deleteFramebuffer(x.f); x.t = null; } },
    aim: function (x, r) { var gl = this.gl; gl.bindFramebuffer(gl.FRAMEBUFFER, x.f); gl.viewport(0, 0, x.w, x.h); if (r) { gl.enable(gl.SCISSOR_TEST); gl.scissor(r.x0, r.y0, r.x1 - r.x0, r.y1 - r.y0); } else gl.disable(gl.SCISSOR_TEST); },
    wipe: function (x, r, c) { var gl = this.gl; this.aim(x, r); c = c || [0, 0, 0, 0]; gl.clearColor(c[0], c[1], c[2], c[3]); gl.clear(gl.COLOR_BUFFER_BIT); },
    // how: 0 덮어쓰기, 1 위에 얹기, 2 가장 센 값, 3 투명 잠금
    how: function (n) {
      var gl = this.gl; if (!n) { gl.disable(gl.BLEND); return; } gl.enable(gl.BLEND);
      if (n === 2) { gl.blendEquation(gl.MAX); gl.blendFunc(gl.ONE, gl.ONE); } else { gl.blendEquation(gl.FUNC_ADD); if (n === 3) gl.blendFuncSeparate(gl.DST_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ZERO, gl.ONE); else gl.blendFunc(n === 4 ? gl.ZERO : gl.ONE, gl.ONE_MINUS_SRC_ALPHA); }
    },
    // rects가 있으면 r 안에서 그 네모들만 칠한다(길게 비스듬한 획의 빈 곳을 건너뛴다)
    run: function (n, to, r, v, how, rects) { var gl = this.gl, l, i, q; r = r || {x0: 0, y0: 0, x1: to.w, y1: to.h}; if (R.empty(r)) return; this.aim(to, r); this.how(how || 0); v.box = [r.x0, r.y0, r.x1 - r.x0, r.y1 - r.y0]; v.target = [to.w, to.h]; this.use(n, v); gl.bindVertexArray(this.vao); if (!rects) { gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); return; } l = this.program(n).u.box.l; for (i = 0; i < rects.length; i++) { q = rects[i]; if (q.x1 <= r.x0 || q.y1 <= r.y0 || q.x0 >= r.x1 || q.y0 >= r.y1) continue; gl.uniform4f(l, q.x0, q.y0, q.x1 - q.x0, q.y1 - q.y0); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); } },
    copy: function (a, b, r, x, y) { var gl = this.gl; r = r || {x0: 0, y0: 0, x1: a.w, y1: a.h}; if (R.empty(r)) return; if (x === undefined) { x = r.x0; y = r.y0; } gl.disable(gl.SCISSOR_TEST); gl.bindFramebuffer(gl.READ_FRAMEBUFFER, a.f); gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, b.f); gl.blitFramebuffer(r.x0, r.y0, r.x1, r.y1, x, y, x + r.x1 - r.x0, y + r.y1 - r.y0, gl.COLOR_BUFFER_BIT, gl.NEAREST); },
    // 그림 하나를 다른 그림 위에 행렬대로 얹는다
    paste: function (a, b, m, how, r) { var gl = this.gl; this.aim(b, r); this.how(how === undefined ? 1 : how); var f = M.mul(m, [2 / b.w, 0, 0, 2 / b.h, -1, -1]); this.use('quad', {matrix: [f[0], f[1], 0, f[2], f[3], 0, f[4], f[5], 1], size: [a.w, a.h], t: a}); gl.bindVertexArray(this.vao); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); },
    read: function (x, r) { var gl = this.gl, w = r.x1 - r.x0, h = r.y1 - r.y0, o = new Uint8Array(w * h * 4); gl.bindFramebuffer(gl.FRAMEBUFFER, x.f); gl.readPixels(r.x0, r.y0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, o); return o; },
    // 화면이 멈추지 않게, 칩이 다 옮겨 준 다음에 받는다
    readLater: function (x, r) {
      var gl = this.gl, w = r.x1 - r.x0, h = r.y1 - r.y0, n = w * h * 4, b = gl.createBuffer();
      gl.bindBuffer(gl.PIXEL_PACK_BUFFER, b); gl.bufferData(gl.PIXEL_PACK_BUFFER, n, gl.STREAM_READ); gl.bindFramebuffer(gl.FRAMEBUFFER, x.f); gl.readPixels(r.x0, r.y0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, 0); gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
      var s = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0); gl.flush();
      return new Promise(function (yes, no) {
        (function look() {
          if (gl.isContextLost()) { no(new Error('lost')); return; } var a = gl.clientWaitSync(s, 0, 0); if (a === gl.TIMEOUT_EXPIRED) { setTimeout(look, 6); return; }
          gl.deleteSync(s); if (a === gl.WAIT_FAILED) { gl.deleteBuffer(b); no(new Error('wait')); return; } var o = new Uint8Array(n); gl.bindBuffer(gl.PIXEL_PACK_BUFFER, b); gl.getBufferSubData(gl.PIXEL_PACK_BUFFER, 0, o); gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null); gl.deleteBuffer(b); yes(o);
        })();
      });
    },
    write: function (x, r, d) { var gl = this.gl; gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, x.t); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.texSubImage2D(gl.TEXTURE_2D, 0, r.x0, r.y0, r.x1 - r.x0, r.y1 - r.y0, x.k === 'r8' ? gl.RED : gl.RGBA, gl.UNSIGNED_BYTE, d); },
    // 캔버스나 사진을 텍스처로
    from: function (i, w, h) { var gl = this.gl, x = this.picture(w || i.width, h || i.height); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, x.t); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, i); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); return x; },
    // 흐린 그림 하나를 만든다. 많이 흐릴수록 작게 줄여서 한다.
    blur: function (a, sigma) {
      var f = 1; while (sigma / f > 9 && f < 32) f *= 2; var w = Math.max(1, Math.ceil(a.w / f)), h = Math.max(1, Math.ceil(a.h / f)), x = a, own = false;
      if (f > 1) { x = this.picture(w, h); this.wipe(x); this.paste(a, x, M.size(w / a.w, h / a.h), 0); own = true; }
      var y = this.picture(w, h), z = this.picture(w, h), s = Math.max(0.3, sigma / f); this.run('blur', y, null, {t: x, way: [1, 0], sigma: s}); this.run('blur', z, null, {t: y, way: [0, 1], sigma: s}); this.drop(y); if (own) this.drop(x); return z;
    },
    widen: function (a, r) { var n = Math.max(1, Math.ceil(r / 6)), s = r / n, x = a; for (var i = 0; i < n; i++) { var y = this.picture(a.w, a.h); this.run('grow', y, null, {t: x, r: s}); if (x !== a) this.drop(x); x = y; } return x; }
  };
  AB.Gear = Gear;

  // ---------------------------------------------------------------- 되돌리기에 쓰는 옛 점들
  // 새것은 칩에 두고(아주 빠르다), 많아지면 천천히 눌러 담아 보통 메모리로 옮긴다.
  function Patch(id, r) { this.id = id; this.r = r; this.pic = null; this.packed = null; this.size = 0; this.busy = null; this.age = -1; }
  Patch.prototype = {
    onChip: function () { return this.pic ? this.pic.bytes : 0; }, inBag: function () { return this.packed ? this.packed.byteLength : 0; },
    stow: function (g) { var p = this; if (!p.pic || p.busy) return p.busy || Promise.resolve(); var x = p.pic; p.busy = g.readLater(x, {x0: 0, y0: 0, x1: x.w, y1: x.h}).then(AB.pack).then(function (z) { if (p.pic === x) { p.packed = z; p.pic = null; g.drop(x); } p.busy = null; }, function () { p.busy = null; }); return p.busy; },
    free: function (g) { var x = this.pic; this.pic = null; this.packed = null; if (x) g.drop(x); }
  };
  AB.pack = function (d) { if (typeof CompressionStream === 'undefined') return Promise.resolve(d.buffer.slice(d.byteOffset, d.byteOffset + d.byteLength)); return new Response(new Blob([d]).stream().pipeThrough(new CompressionStream('deflate-raw'))).arrayBuffer(); };
  AB.unpack = function (b, n) { if (b.byteLength === n) return Promise.resolve(new Uint8Array(b)); return new Response(new Blob([b]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer().then(function (a) { return new Uint8Array(a); }); };

  // ---------------------------------------------------------------- 그림 한 장
  function Engine(gear, w, h) {
    this.gear = gear; this.w = w; this.h = h; this.sheets = new Map(); this.whole = gear.picture(w, h); this.stroke = gear.picture(w, h, 'r16f'); this.inks = null; this.spare = null; this.mask = null; this.maskBytes = null; this.stage = null; this.field = null;
    this.pool = []; this.leased = this.lent = 0; this.side = null; this.dirty = this.box(); this.touched = null; this.smudged = null; this.changed = new Map(); this.age = new Map(); this.trust = new Map(); this.bites = []; gear.wipe(this.whole); gear.wipe(this.stroke);
  }
  Engine.prototype = {
    box: function () { return {x0: 0, y0: 0, x1: this.w, y1: this.h}; },
    area: function (r) { if (!r) return null; var a = {x0: Math.max(0, Math.floor(r.x0 - 2)), y0: Math.max(0, Math.floor(r.y0 - 2)), x1: Math.min(this.w, Math.ceil(r.x1 + 2)), y1: Math.min(this.h, Math.ceil(r.y1 + 2))}; return R.empty(a) ? null : a; },
    touch: function (r) { var a = this.area(r); if (a) this.dirty = R.join(this.dirty, a); },
    mark: function (id, r) { var a = this.area(r); if (a) { this.changed.set(id, R.join(this.changed.get(id), a)); this.age.set(id, (this.age.get(id) || 0) + 1); this.touch(a); } },
    scratch: function () { return this.spare || (this.spare = this.gear.picture(this.w, this.h)); },
    close: function () { var g = this.gear, self = this; this.sheets.forEach(function (x) { g.drop(x); }); this.sheets.clear();['whole', 'stroke', 'inks', 'spare', 'mask'].forEach(function (k) { if (self[k]) g.drop(self[k]); self[k] = null; }); this.pool.forEach(function (x) { g.drop(x); }); this.pool = []; this.bites.forEach(function (x) { g.drop(x); }); this.bites = []; (this.molds || []).forEach(function (o) { g.drop(o.pic); }); this.molds = null; this.leave(); },

    // ---- 레이어
    make: function (id) { if (this.sheets.has(id)) return; var x = this.gear.picture(this.w, this.h); this.gear.wipe(x); this.sheets.set(id, x); },
    remove: function (id) { var x = this.sheets.get(id); if (x) { this.gear.drop(x); this.sheets.delete(id); this.touch(this.box()); } },
    duplicate: function (a, b) { this.make(b); this.gear.copy(this.sheets.get(a), this.sheets.get(b)); this.mark(b, this.box()); },
    // 바꾸기 전의 점들을 떠 둔다
    keep: function (id, r) { var a = r || this.box(), x = this.sheets.get(id); if (!a || !x) return null; var p = new Patch(id, a); p.age = this.age.get(id) || 0; p.pic = this.gear.picture(a.x1 - a.x0, a.y1 - a.y0); this.gear.copy(x, p.pic, a, 0, 0); return p; },
    // 통째로 떠 둔 것에서 바뀐 네모만 남긴다
    crop: function (b, r) { var p = new Patch(b.id, r); p.age = b.age; p.pic = this.gear.picture(r.x1 - r.x0, r.y1 - r.y0); this.gear.copy(b.pic, p.pic, r, 0, 0); b.free(this.gear); return p; },
    // 떠 둔 점들을 되돌려 놓고, 그 자리에 있던 것을 돌려준다
    swap: function (p) {
      var self = this, g = this.gear, x = this.sheets.get(p.id); if (!x) { this.make(p.id); x = this.sheets.get(p.id); }
      function put() { return self.keep(p.id, p.r); }
      if (p.pic) { var a = put(); g.copy(p.pic, x, {x0: 0, y0: 0, x1: p.pic.w, y1: p.pic.h}, p.r.x0, p.r.y0); this.mark(p.id, p.r); return Promise.resolve(a); }
      if (!p.packed) return Promise.resolve(null);
      return AB.unpack(p.packed, (p.r.x1 - p.r.x0) * (p.r.y1 - p.r.y0) * 4).then(function (d) { var b = put(); g.write(x, p.r, d); self.mark(p.id, p.r); return b; });
    },
    write: function (id, r, d) { var x = this.sheets.get(id); if (x) { this.gear.write(x, r, d); this.mark(id, r); } },
    // 캔버스나 사진을 레이어에 놓는다. m은 사진의 점에서 종이로 가는 행렬
    place: function (i, id, m, clear) { var x = this.sheets.get(id); if (!x) return; var g = this.gear, a = g.from(i); if (clear !== false) g.wipe(x); g.paste(a, x, m || M.one()); g.drop(a); this.mark(id, this.box()); },
    // 칠이 들어 있는 네모
    bounds: function (x) {
      var w = x.w, h = x.h, d = this.gear.read(x, {x0: 0, y0: 0, x1: w, y1: h}), r = null, i, j;
      var u = new Uint32Array(d.buffer), x0 = w, x1 = -1, y0 = h, y1 = -1; for (j = 0; j < h; j++) { var a = j * w, b = a + w; for (i = a; i < b && (u[i] >>> 24) === 0; i++); if (i === b) continue; var k = b - 1; while ((u[k] >>> 24) === 0) k--; x0 = Math.min(x0, i - a); x1 = Math.max(x1, k - a); if (y0 === h) y0 = j; y1 = j; }
      if (x1 >= 0) r = {x0: x0, y0: y0, x1: x1 + 1, y1: y1 + 1}; return r;
    },

    // ---- 긋기
    stamp: function (l, b, seed, unit, print) { if (!l.length) return; var p = AB.packDabs(l), box = this.area(p.box); if (!box) return; this.strike(this.stroke, p, b, seed, unit, print, box, AB.manyInks(b)); this.touched = R.join(this.touched, box); this.touch(box); },
    strike: function (to, p, b, seed, unit, print, box, many) {
      var g = this.gear, gl = g.gl, v = {canvas: [this.w, this.h], tip: b.tip === 12 && !print ? 0 : b.tip, hardness: b.hardness, grain: b.grain, grainScale: b.grainScale * unit, strokeSeed: seed, print: print};
      gl.bindVertexArray(g.dabs); gl.bindBuffer(gl.ARRAY_BUFFER, g.dabBuffer); gl.bufferData(gl.ARRAY_BUFFER, p.f, gl.STREAM_DRAW);
      g.aim(to, box); g.how(b.build || b.flow < 1 || b.flowBy > 0 || b.tip === 1 ? 1 : 2); g.use('dab', v); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, p.n);
      if (many) { if (!this.inks) { this.inks = g.picture(this.w, this.h); g.wipe(this.inks); gl.bindVertexArray(g.dabs); } g.aim(this.inks, box); g.how(1); g.use('dabInk', v); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, p.n); }
      gl.bindVertexArray(null);
    },
    look: function (l) { return {flags: (l.erase ? 2 : 0) | (l.lock ? 4 : 0) | (this.mask ? 16 : 0) | (l.inks && this.inks ? 64 : 0), strokeOpacity: l.opacity, color: AB.rgb(l.color), stroke: this.stroke, mask: this.mask, inks: this.inks}; },
    // 획이 레이어의 일부가 된다. 바꾸기 전의 점들을 돌려준다.
    finish: function (l) { var r = this.touched, x = this.sheets.get(l.sheet); if (!r || !x) { this.clear(); return null; } var old = this.keep(l.sheet, r), v = this.look(l); if (!(l.erase && l.lock)) this.gear.run('stroke', x, r, v, l.erase ? 4 : l.lock ? 3 : 1); this.mark(l.sheet, r); this.clear(); return old; },
    clear: function () { var r = this.touched; if (!r) return; this.touch(r); this.touched = null; this.gear.wipe(this.stroke, r); if (this.inks) this.gear.wipe(this.inks, r); },
    // 넓이를 한 번에 칠한다. m이 없으면 전체
    cover: function (m, r) { var g = this.gear; this.clear(); if (!m) { g.wipe(this.stroke, null, [1, 1, 1, 1]); this.touched = this.box(); } else { var a = g.picture(this.w, this.h, 'r8'); g.write(a, this.box(), m); this.touched = this.area(R.grow(r, 3)); g.run('fill', this.stroke, this.touched, {t: a}); g.drop(a); } this.touch(this.touched); },
    // 문지르기: 점마다 지나온 자리의 물감을 조금씩 끌고 온다
    beginSmudge: function (id) { this.smudged = null; this.before = this.keep(id); },
    smudge: function (l, from, id, strength, hardness, lock) {
      var x = this.sheets.get(id); if (!x || !l.length) return; var g = this.gear, s = this.scratch(), old = from || l[0], i;
      for (i = 0; i < l.length; i++) { var d = l[i], h = Math.max(3, d.size) / 2 + 2, o = this.area({x0: d.x - h, y0: d.y - h, x1: d.x + h, y1: d.y + h}); if (o) { var bx = old.x - d.x, by = old.y - d.y, p = this.area({x0: Math.min(o.x0, o.x0 + bx), y0: Math.min(o.y0, o.y0 + by), x1: Math.max(o.x1, o.x1 + bx), y1: Math.max(o.y1, o.y1 + by)}); g.copy(x, s, p); g.run('smudge', x, o, {from: s, mask: this.mask, at: [d.x, d.y], back: [bx, by], size: d.size, hardness: Math.min(0.7, hardness), strength: strength * d.alpha, flags: (this.mask ? 1 : 0) | (lock ? 2 : 0), room: [p.x0, p.y0, p.x1, p.y1]}); this.smudged = R.join(this.smudged, o); this.mark(id, o); } old = d; }
    },
    endSmudge: function (id, keep) {
      var b = this.before, r = this.smudged; this.before = null; this.smudged = null; if (!b) return null; if (!r) { b.free(this.gear); return null; } if (!keep) { this.gear.copy(b.pic, this.sheets.get(id), r); this.mark(id, r); b.free(this.gear); return null; }
      return this.crop(b, r);
    },

    // ---- 적어 둔 획들로 다시 그리기
    // 네모 안을 비우고 아래에서 위로 다시 쌓는다. l의 하나: {box, rects, look, lay(그릴 곳, 네모), bites}
    replay: function (x, r, l, keep) { var i; r = this.area(r); if (!r) return null; if (!keep) this.gear.wipe(x, r); for (i = 0; i < l.length; i++) this.again(x, r, l[i]); return r; },
    again: function (x, r, q) {
      var g = this.gear, b = q.box && R.meet(q.box, r), v; if (!b || R.empty(b) || (q.look.erase && q.look.lock)) return; this.carve(q, this.stroke, b, 0);
      v = this.look(q.look); v.mask = null; v.flags &= ~16; g.run('stroke', x, b, v, q.look.erase ? 4 : q.look.lock ? 3 : 1, q.rects); g.wipe(this.stroke, b); if (this.inks) g.wipe(this.inks, b);
    },
    // 획 하나를 깎인 자리까지 셈해서 to에. 깎은 지우개도 깎여 있을 수 있어 겹마다 종이를 하나씩 쓴다.
    carve: function (q, to, b, deep) { var g = this.gear, self = this; q.lay(this, to, b); (q.bites || []).forEach(function (m) { if (!m.within && !(m.q.box && !R.empty(R.meet(m.q.box, b)))) return; var o = self.bites[deep] || (self.bites[deep] = self.fresh('r16f')); self.carve(m.q, o, b, deep + 1); g.run('nibble', to, b, {stroke: o, strokeOpacity: m.q.look.opacity, flags: m.within ? 1 : 0}, 4); g.wipe(o, b); }); },
    fresh: function (k) { var x = this.gear.picture(this.w, this.h, k); this.gear.wipe(x); return x; },

    // ---- 모든 레이어를 한 장으로
    see: function (id) { return this.stage && this.stage.id === id ? this.stage.pic : this.side && this.side.id === id ? this.side.pic : this.sheets.get(id); },
    compose: function (art, live) {
      var r = this.dirty; if (!r || R.empty(r)) return false; this.dirty = null; var g = this.gear, c = art.paperShown ? AB.rgb(art.paper) : [0, 0, 0, 0]; g.wipe(this.whole, r, c); this.leased = this.lent = 0;
      this.pile(AB.layerTree(art.sheets, art.folders), this.whole, r, live); while (this.pool.length > this.lent) g.drop(this.pool.pop()); return true;
    },
    // 폴더 하나를 따로 그릴 종이. 빌린 차례의 거꾸로 돌려준다.
    lease: function () { var n = this.leased++; this.lent = Math.max(this.lent, this.leased); return this.pool[n] || (this.pool[n] = this.gear.picture(this.w, this.h)); },
    // 한 층의 레이어와 폴더를 아래에서 위로 쌓는다. 마스크(veil)는 알파만큼 가리는 그림이다.
    pile: function (list, out, r, live) {
      var g = this.gear, self = this, base = null, held = false; function node(i) { var n = list[i]; return n && (n.sheet || n.folder); } function veil(s) { return s.veil && !s.veilOff ? self.see(s.veil) : null; }
      list.forEach(function (n, i) {
        var s = node(i), f = n.folder, on = s.clip && base, up = node(i + 1), holds = !s.clip && up && up.clip, t, v, x, own = false; if (!s.clip) { if (held) self.leased--; held = false; base = null; }
        if (!s.shown || s.opacity <= 0 || (on && base.off)) { if (!s.clip) base = {off: true}; return; } x = veil(s); v = live ? self.look(live) : {flags: 0}; v.opacity = s.opacity; v.baseOpacity = 1; if (x) { v.veil = x; v.flags |= 128 | (live && live.sheet === s.veil ? 256 : 0); }
        if (f) {
          t = self.see(f.id); if (!t && s.blend < 0 && !s.clip && !holds) { if (s.opacity >= 1 && !x) { self.pile(n.kids, out, r, live); return; } t = self.lease(); g.copy(out, t, r); self.pile(n.kids, out, r, live); var u = self.scratch(); g.copy(out, u, r); v.base = t; v.layer = u; g.run('through', out, r, v, 0); self.leased--; return; }
          if (!t) { t = self.lease(); own = true; g.wipe(t, r); self.pile(n.kids, t, r, live); }
        } else { t = self.see(s.id); if (!t) return; if (live && live.sheet === s.id) v.flags |= 1; }
        v.layer = t; if (on) { v.base = base.pic; v.baseOpacity = base.opacity; v.flags |= 8 | (live && live.sheet === base.id ? 32 : 0); if (base.veil) { v.baseVeil = base.veil; v.flags |= 512 | (live && live.sheet === base.over ? 1024 : 0); } }
        if (!(s.blend > 0)) g.run('layer', out, r, v, 1); else { var w = self.scratch(); g.copy(out, w, r); v.below = w; v.mode = s.blend; g.run('layerBlend', out, r, v, 0); }
        if (!s.clip) base = {pic: t, opacity: s.opacity, id: s.id, veil: x, over: s.veil}; if (own) { if (holds) held = true; else self.leased--; }
      }); if (held) this.leased--;
    },
    show: function (m, W, H, o) { var g = this.gear, gl = g.gl; gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.disable(gl.SCISSOR_TEST); gl.viewport(0, 0, W, H); gl.disable(gl.BLEND); var c = o.desk; gl.clearColor(c[0], c[1], c[2], 1); gl.clear(gl.COLOR_BUFFER_BIT); gl.bindVertexArray(g.vao); var n = o.tile ? 1 : 0;
      for (var y = -n; y <= n; y++) for (var x = -n; x <= n; x++) { var f = M.mul(M.mul(M.move(x * this.w, y * this.h), m), [2 / W, 0, 0, -2 / H, -1, 1]); g.use('show', {matrix: [f[0], f[1], 0, f[2], f[3], 0, f[4], f[5], 1], size: [this.w, this.h], t: this.whole, mask: this.mask, scale: M.zoom(m), time: o.time || 0, flags: (this.mask ? 1 : 0) | (o.grey ? 2 : 0), dark: o.dark, bright: o.bright}); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); } },
    color: function (x, y) { x = Math.floor(x); y = Math.floor(y); if (x < 0 || y < 0 || x >= this.w || y >= this.h) return null; var d = this.gear.read(this.whole, {x0: x, y0: y, x1: x + 1, y1: y + 1}); if (!d[3]) return null; function n(i) { return Math.min(255, Math.round(d[i] * 255 / d[3])); } return n(0) << 16 | n(1) << 8 | n(2); },
    // 작은 그림 하나를 캔버스로
    small: function (x, long) { var k = Math.min(1, long / Math.max(x.w, x.h)), w = Math.max(1, Math.round(x.w * k)), h = Math.max(1, Math.round(x.h * k)), g = this.gear, s = g.picture(w, h); g.wipe(s); g.paste(x, s, M.size(w / x.w, h / x.h), 0); var d = g.read(s, {x0: 0, y0: 0, x1: w, y1: h}); g.drop(s); return AB.toCanvas(d, w, h); },
    picture: function (id) { return id ? this.see(id) : this.whole; },

    // ---- 고른 곳
    setMask: function (m) { this.touch(this.box()); if (m) { var any = false; for (var i = 0; i < m.length; i++) if (m[i]) { any = true; break; } if (!any) m = null; } if (!m) { if (this.mask) this.gear.drop(this.mask); this.mask = null; this.maskBytes = null; return; } if (!this.mask) this.mask = this.gear.picture(this.w, this.h, 'r8'); this.gear.write(this.mask, this.box(), m); this.maskBytes = m; },

    // ---- 떼어 옮기기
    lift: function (id) { var x = this.sheets.get(id), g = this.gear; if (!x) return null; var a = g.picture(this.w, this.h), b = g.picture(this.w, this.h); if (this.mask) { g.run('lift', a, null, {t: x, mask: this.mask, keep: 1}); g.run('lift', b, null, {t: x, mask: this.mask, keep: 0}); } else { g.copy(x, a); g.wipe(b); } var r = this.bounds(a); if (!r) { g.drop(a); g.drop(b); return null; } return {pic: a, rest: b, bounds: r}; },
    stand: function (id) { if (!this.stage || this.stage.id !== id) { this.leave(); this.stage = {id: id, pic: this.gear.picture(this.w, this.h)}; } this.touch(this.box()); return this.stage.pic; },
    // p: 떼어 낸 것. rest가 없으면(마스크를 통째로 옮길 때) 바깥은 가장자리와 같은 값이다. also는 함께 따라가는 마스크.
    move: function (p, id, m) { this.lay(p, this.stand(id), m); var a = p.also; if (!a) return; if (!this.side) this.side = {id: a.id, pic: this.gear.picture(this.w, this.h)}; this.lay(a, this.side.pic, m); },
    lay: function (p, o, m) { var g = this.gear; if (p.rest) g.copy(p.rest, o); else g.wipe(o, null, [0, 0, 0, p.edge]); g.paste(p.pic, o, m, p.rest ? 1 : 0); },
    // 마스크의 네 귀퉁이가 가려져 있으면 종이 밖도 가려진 것으로 본다
    edge: function (id) { var x = this.sheets.get(id), g = this.gear, n = 0; [[0, 0], [x.w - 1, 0], [0, x.h - 1], [x.w - 1, x.h - 1]].forEach(function (p) { n += g.read(x, {x0: p[0], y0: p[1], x1: p[0] + 1, y1: p[1] + 1})[3]; }); return n > 510 ? 1 : 0; },
    veilPart: function (id) { var x = this.sheets.get(id), a = this.gear.picture(this.w, this.h); this.gear.copy(x, a); return {id: id, pic: a, rest: null, edge: this.edge(id), bounds: this.box()}; },
    leave: function () { var g = this.gear, any = this.stage || this.side; if (this.stage) g.drop(this.stage.pic); if (this.side) g.drop(this.side.pic); this.stage = this.side = null; if (any) this.touch(this.box()); if (this.field) { g.drop(this.field[0]); g.drop(this.field[1]); this.field = null; } },
    // 미리 보던 것을 굳힌다. 바꾸기 전의 점들을 돌려준다.
    settle: function (keep) { var self = this, l = [this.stage, this.side].filter(Boolean), old = []; if (keep) l.forEach(function (s) { old.push(self.keep(s.id)); self.gear.copy(s.pic, self.sheets.get(s.id)); self.mark(s.id, self.box()); }); this.leave(); return old; },

    // ---- 색 고치기 · 효과 · 그러데이션
    masked: function (id, o) { if (!this.mask) return; var g = this.gear, s = this.scratch(); g.copy(o, s); g.run('masked', o, null, {old: this.sheets.get(id), fresh: s, mask: this.mask}); },
    tune: function (id, v) {
      var x = this.sheets.get(id), g = this.gear; if (!x) return; var o = this.stand(id), plain = !(v.blur > 0 || v.sharp > 0); g.run('tune', o, null, {t: x, mask: this.mask, hue: v.hue, saturation: v.saturation, light: v.light, contrast: v.contrast, warmth: v.warmth, flags: plain && this.mask ? 1 : 0}); if (plain) return;
      if (v.blur > 0) { var b = g.blur(o, v.blur); g.paste(b, o, M.size(this.w / b.w, this.h / b.h), 0); g.drop(b); }
      if (v.sharp > 0) { var c = g.blur(o, 2.5), s = this.scratch(); g.copy(o, s); g.run('sharpen', o, null, {t: s, soft: c, force: v.sharp}); g.drop(c); } this.masked(id, o);
    },
    effect: function (id, e) {
      var x = this.sheets.get(id), g = this.gear, k = AB.effects[e.kind]; if (!x) return; var o = this.stand(id), size = AB.effectPixels(e, Math.min(this.w, this.h)), way = e.angle * Math.PI / 180, c = AB.rgb(e.color), d = AB.rgb(e.second);
      if (k.n !== undefined) g.run('fx', o, null, {t: x, mode: k.n, size: size, force: k.force === false ? 1 : e.force, angle: way, color: c, second: d});
      else { var s = e.kind === 'outline' ? g.widen(x, size) : g.blur(x, e.kind === 'shadow' ? Math.max(0.5, size * 0.5) : size); g.run('join', o, null, {t: x, soft: s, mode: e.kind === 'glow' ? 0 : e.kind === 'shadow' ? 1 : 2, force: e.force, shift: [Math.cos(way) * size, Math.sin(way) * size], color: c}); g.drop(s); }
      this.masked(id, o);
    },
    ramp: function (id, v) { var x = this.sheets.get(id); if (!x) return; var o = this.stand(id); this.gear.run('ramp', o, null, {t: x, mask: this.mask, a: v.a, b: v.b, first: v.first, second: v.second, flags: v.flags | (this.mask ? 4 : 0)}); },
    bend: function (id, l) {
      var x = this.sheets.get(id), g = this.gear, self = this, r = null; if (!x || !g.half) return; if (!this.stage || this.stage.id !== id || !this.field) { this.leave(); var o = this.stand(id), w = Math.max(8, (this.w + 3) >> 2), h = Math.max(8, (this.h + 3) >> 2); g.copy(x, o); this.field = [g.picture(w, h, 'rg16f'), g.picture(w, h, 'rg16f')]; g.wipe(this.field[0]); g.wipe(this.field[1]); }
      l.forEach(function (b) { b.canvas = [self.w, self.h]; b.old = self.field[0]; g.run('bend', self.field[1], null, b); self.field.reverse(); var s = b.size / 2 + 6; r = R.join(r, {x0: b.at[0] - s, y0: b.at[1] - s, x1: b.at[0] + s, y1: b.at[1] + s}); });
      r = this.area(r); if (r) { g.run('bent', this.stage.pic, r, {t: x, field: this.field[0], mask: this.mask, flags: this.mask ? 1 : 0}); this.dirty = R.join(this.dirty, r); }
    }
  };
  AB.Engine = Engine; AB.Patch = Patch;
  // 점들을 칩에 보낼 모양으로 담고, 차지하는 네모를 함께 낸다
  AB.packDabs = function (l) {
    var n = l.length, f = new Float32Array(n * 10), u = new Uint8Array(f.buffer), i, x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (i = 0; i < n; i++) { var d = l[i], o = i * 10; f[o] = d.x; f[o + 1] = d.y; f[o + 2] = d.size; f[o + 3] = d.angle; f[o + 4] = d.alpha; f[o + 5] = d.squash; f[o + 6] = d.seed; u[o * 4 + 28] = (d.tint >> 16) & 255; u[o * 4 + 29] = (d.tint >> 8) & 255; u[o * 4 + 30] = d.tint & 255; u[o * 4 + 31] = 255; f[o + 8] = d.dx || 0; f[o + 9] = d.dy || 0; var r = d.size * 0.72 + 2; if (d.x - r < x0) x0 = d.x - r; if (d.x + r > x1) x1 = d.x + r; if (d.y - r < y0) y0 = d.y - r; if (d.y + r > y1) y1 = d.y + r; }
    return {f: f, n: n, box: {x0: x0, y0: y0, x1: x1, y1: y1}};
  };

  // 알파를 곱한 점들 → 캔버스
  AB.toCanvas = function (d, w, h, paper) { var c = document.createElement('canvas'); c.width = w; c.height = h; var x = c.getContext('2d'), i = x.createImageData(w, h), o = i.data, n = w * h * 4; for (var k = 0; k < n; k += 4) { var a = d[k + 3]; if (a === 255) { o[k] = d[k]; o[k + 1] = d[k + 1]; o[k + 2] = d[k + 2]; o[k + 3] = 255; } else if (a) { var q = 255 / a; o[k] = d[k] * q + 0.5; o[k + 1] = d[k + 1] * q + 0.5; o[k + 2] = d[k + 2] * q + 0.5; o[k + 3] = a; } } x.putImageData(i, 0, 0); if (paper !== undefined) { x.globalCompositeOperation = 'destination-over'; x.fillStyle = paper; x.fillRect(0, 0, w, h); } return c; };
  // ---------------------------------------------------------------- 폴더
  // 레이어는 늘 한 줄(sheets)로 있고, 각자 어느 폴더에 있는지(folder)만 적는다. 한 폴더의 것들은 줄에서도 붙어 있다.
  // 마스크(veil)는 레이어처럼 저장되는 그림 한 장이고, 그 알파만큼 가린다.
  function book(l) { var o = {}; (l || []).forEach(function (f) { o[f.id] = f; }); return o; }
  function path(by, id) { var l = [], f = by[id]; while (f && l.length < 12) { l.unshift(f); f = by[f.folder]; } return l; }
  AB.newFolder = function (name) { return {id: AB.uid(), name: name || '', shown: true, opacity: 1, blend: -1, clip: false, open: true}; };
  AB.folderOf = function (art, id) { return (art.folders || []).find(function (f) { return f.id === id; }) || null; };
  // 바깥 폴더부터 차례로
  AB.foldersAround = function (art, id) { return id ? path(book(art.folders), id) : []; };
  AB.within = function (art, x, id) { return AB.foldersAround(art, x.folder).some(function (f) { return f.id === id; }); };
  AB.seen = function (art, s) { return s.shown && AB.foldersAround(art, s.folder).every(function (f) { return f.shown; }); };
  // [{sheet} 또는 {folder, kids}] 아래에서 위로
  AB.layerTree = function (sheets, folders) {
    var top = [], open = [], by = folders && folders.length ? book(folders) : null; if (!by) return sheets.map(function (s) { return {sheet: s}; });
    sheets.forEach(function (s) { var p = s.folder ? path(by, s.folder) : [], n = 0, o; while (n < open.length && n < p.length && open[n].folder === p[n]) n++; open.length = n; for (; n < p.length; n++) { o = {folder: p[n], kids: []}; (n ? open[n - 1].kids : top).push(o); open.push(o); } (n ? open[n - 1].kids : top).push({sheet: s}); }); return top;
  };
  // 모든 폴더가 한 번씩만 열리고 닫히면 바르다
  function neat(art, by) { var open = [], shut = {}, used = 0, i, k, n, p; for (i = 0; i < art.sheets.length; i++) { p = path(by, art.sheets[i].folder); n = 0; while (n < open.length && n < p.length && open[n] === p[n]) n++; for (k = n; k < open.length; k++) shut[open[k].id] = 1; open.length = n; for (; n < p.length; n++) { if (shut[p[n].id]) return false; open.push(p[n]); used++; } } return used === art.folders.length; }
  // 없는 폴더를 가리키지 않고, 폴더 사이에 끼어든 레이어는 그 폴더에 들어가고, 빈 폴더는 없어진다
  AB.tidyFolders = function (art) {
    var l = art.folders, by, n; if (!l) return art; by = book(l); l.forEach(function (f) { var p = f, n = 0; if (f.folder && !by[f.folder]) delete f.folder; while (p && p.folder && n++ < 8) p = by[p.folder]; if (n > 7) delete f.folder; }); art.sheets.forEach(function (s) { if (s.folder && !by[s.folder]) delete s.folder; }); if (neat(art, by)) return art;
    function chain(s) { return path(by, s.folder); } l.slice().sort(function (a, b) { return path(by, a.id).length - path(by, b.id).length; }).forEach(function (f) {
      var a = -1, z = -1, up = path(by, f.id); art.sheets.forEach(function (s, i) { if (chain(s).indexOf(f) >= 0) { if (a < 0) a = i; z = i; } }); for (var i = a; i >= 0 && i <= z; i++) { var s = art.sheets[i], c = chain(s); if (c.indexOf(f) >= 0) continue; var g = c.find(function (x) { return up.indexOf(x) < 0; }); if (g) g.folder = f.id; else s.folder = f.id; } });
    art.folders = l.filter(function (f) { return art.sheets.some(function (s) { return chain(s).indexOf(f) >= 0; }); }); n = art.folders.length; if (!n) delete art.folders; return art;
  };
  // 점이 들어 있는 그림들의 이름: 레이어, 레이어의 마스크, 폴더의 마스크
  AB.partsOf = function (art) { var l = art.sheets.map(function (s) { return s.id; }); art.sheets.concat(art.folders || []).forEach(function (s) { if (s.veil) l.push(s.veil); }); return l; };
  // 모두 새 이름으로. names[옛 이름]은 새 이름
  AB.renameParts = function (o) { var names = {}, l = o.sheets.concat(o.folders || []); function name(n) { return names[n] || (names[n] = AB.uid()); } l.forEach(function (s) { s.id = name(s.id); if (s.veil) s.veil = name(s.veil); }); l.forEach(function (s) { if (s.folder) s.folder = names[s.folder]; if (!s.folder) delete s.folder; if (s.flats) { if (names[s.flats.from]) s.flats.from = names[s.flats.from]; else delete s.flats; } }); return names; };
  // 아래에 맞춘 레이어가 따르는 것. 같은 폴더 안에서만 찾고, 폴더에 맞췄으면 -1
  AB.baseOf = function (art, i) { var f = art.sheets[i].folder || null; for (var n = i - 1; n >= 0; n--) { var s = art.sheets[n]; if ((s.folder || null) === f) { if (!s.clip) return n; continue; } var c = AB.foldersAround(art, s.folder), k = f ? c.findIndex(function (x) { return x.id === f; }) : -1; if (f && k < 0) return -1; if (!c[k + 1].clip) return -1; } return -1; };
})();
