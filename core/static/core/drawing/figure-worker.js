/* ABCHICKEND DRAWING 웹판 - 인물을 그리고 관절을 움직이는 계산을 하는 일꾼. figures.bin은 눌러 담은 WebAssembly다.
   places와 달리 한 번 띄워 계속 쓴다: 움직이는 것마다 그물을 기억하고 있어야 한다. */
'use strict';
var ready = null, x = null, said = '';

function load(url) {
  if (!ready) ready = fetch(url).then(function (r) { if (!r.ok) throw new Error('file ' + r.status); return new Response(r.body.pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer(); }).then(function (b) { return WebAssembly.compile(b); }).then(open).catch(function (e) { ready = null; throw e; });
  return ready;
}
function open(module) { return WebAssembly.instantiate(module, world(module)).then(function (i) { x = i.exports; if (x._initialize) x._initialize(); return x; }); }
// 이 프로그램은 파일도 시계도 쓰지 않는다. 찾는 것에는 "없다"고만 답한다.
function world(module) {
  var o = {}; function view() { return new DataView(x.memory.buffer); }
  WebAssembly.Module.imports(module).forEach(function (i) {
    var m = o[i.module] = o[i.module] || {}, n = i.name; m[n] = function () { return 0; };
    if (n === 'random_get') m[n] = function (p, n) { crypto.getRandomValues(new Uint8Array(x.memory.buffer, p, n)); return 0; };
    if (n === 'proc_exit') m[n] = function (c) { throw new Error('exit ' + c); };
    if (/^(environ|args)_sizes_get$/.test(n)) m[n] = function (a, b) { var v = view(); v.setUint32(a, 0, true); v.setUint32(b, 0, true); return 0; };
    if (/^fd_(prestat|fdstat)/.test(n)) m[n] = function () { return 8; };
    if (n === 'fd_write') m[n] = function (fd, p, n, out) { var v = view(), all = 0; for (var k = 0; k < n; k++) { var a = v.getUint32(p + k * 8, true), z = v.getUint32(p + k * 8 + 4, true); said = (said + new TextDecoder().decode(new Uint8Array(x.memory.buffer, a, z))).slice(-400); all += z; } v.setUint32(out, all, true); return 0; };
  });
  return o;
}

// ---- 주고받기. 받은 것의 처음 넷은 개수, 여덟째부터 알맹이다.
function give(a) { var p = x.ab_room(a.byteLength); new Uint8Array(x.memory.buffer, p, a.byteLength).set(new Uint8Array(a.buffer, a.byteOffset, a.byteLength)); return p; }
function take(p, Kind) { var n = new DataView(x.memory.buffer).getUint32(p, true); return new Kind(x.memory.buffer.slice(p + 8, p + 8 + n * Kind.BYTES_PER_ELEMENT)); }
function text(p) { return new TextDecoder().decode(take(p, Uint8Array)); }
function lend(a, f) { var p = give(a), r = f(p, a.length); x.ab_free(p); return r; }
function words(t, f) { return lend(new TextEncoder().encode(t), f); }

var OPS = {
  choices: function () { return JSON.parse(text(x.ab_choices())); },
  // list: [{doll, shut, mouth, talks}] → 그리는 순서들
  draw: function (q) { return q.list.map(function (l) { return words(l.doll, function (p, n) { return take(x.ab_draw(p, n, l.shut ? 1 : 0, l.mouth || 0, l.talks ? 1 : 0), Float32Array); }); }); },
  info: function (q) { return words(q.doll, function (p, n) { return JSON.parse(text(x.ab_info(p, n))); }); },
  random: function (q) { return text(x.ab_random(q.seed)); },
  drop: function (q) { x.ab_drop(q.seat); return true; },
  act: function (q) { lend(new Float64Array(q.act), function (p, n) { x.ab_act(q.seat, p, n); }); return true; },
  net: function (q) {
    var r = lend(q.data, function (p) { return JSON.parse(text(x.ab_net(q.seat, p, q.w, q.h, q.unit, q.x, q.y, q.skirt))); }); if (!r.count) return null;
    r.rest = take(r.rest, Float32Array); r.index = take(r.index, Uint32Array); r.parts = take(r.parts, Uint8Array); r.under = r.under ? new Uint8Array(take(r.under, Uint32Array).buffer) : null; r.upper = r.upper ? new Uint8Array(take(r.upper, Uint32Array).buffer) : null; return r;
  },
  pose: function (q) { return take(x.ab_pose(q.seat, q.u), Float64Array); },
  bend: function (q) { return lend(new Float64Array(q.at), function (p, n) { return take(x.ab_bend(q.seat, p, n / 2, q.rounds || 5, q.fresh ? 1 : 0), Float32Array); }); },
  // 한 순간의 모든 그물: 관절이 갈 자리를 구하고 그물을 따라오게 한다
  frame: function (q) { return q.seats.map(function (s) { var a = take(x.ab_pose(s.seat, s.u === undefined ? q.u : s.u), Float64Array); return a.length ? lend(a, function (p, n) { return take(x.ab_bend(s.seat, p, n / 2, s.rounds, s.fresh ? 1 : 0), Float32Array); }) : null; }); },
  pull: function (q) { return lend(new Float64Array(q.at), function (p, n) { return take(x.ab_pull(q.seat, q.i, q.x, q.y, p, n / 2), Float64Array); }); },
  // 관절 하나를 끌면 몸이 따라오고, 그물도 바로 따라온다
  drag: function (q) { var at = OPS.pull(q); return {corners: OPS.bend({seat: q.seat, at: at, rounds: q.rounds}), at: at}; },
  guess: function (q) { return lend(q.data, function (p) { return take(x.ab_guess(p, q.w, q.h, q.unit, q.x, q.y, q.person ? 1 : 0), Float64Array); }); },
  alike: function (q) { return words(q.was + '\n' + q.now, function (p, n) { return lend(new Float64Array(q.numbers), function (a, m) { return take(x.ab_alike(p, n, a, m), Float64Array); }); }); }
};
function buffers(r, l) { if (!r || typeof r !== 'object') return l; if (ArrayBuffer.isView(r)) { l.push(r.buffer); return l; } Object.keys(r).forEach(function (k) { buffers(r[k], l); }); return l; }

if (typeof self !== 'undefined') self.onmessage = function (e) {
  var q = e.data; load(q.file).then(function () { var r = OPS[q.op](q); self.postMessage({n: q.n, r: r}, buffers(r, [])); }).catch(function (e) { var t = (e.message || String(e)) + ' ' + said; said = ''; if (e instanceof WebAssembly.RuntimeError) { ready = null; x = null; } self.postMessage({n: q.n, error: t}); });
};
