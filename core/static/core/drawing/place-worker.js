/* ABCHICKEND DRAWING 웹판 - 장소를 짓는 일꾼. places.bin은 눌러 담은 WebAssembly다.
   장소마다 새로 띄우고 버려서 메모리가 쌓이지 않는다. */
'use strict';
var ready = null, module = null, signs = null;

function get(url) { return fetch(url).then(function (r) { if (!r.ok) throw new Error('file ' + r.status); return r; }); }
function load(f) {
  if (!ready) ready = Promise.all([get(f.places).then(function (r) { return new Response(r.body.pipeThrough(new DecompressionStream('deflate-raw'))).arrayBuffer(); }).then(function (b) { return WebAssembly.compile(b); }), get(f.signs).then(function (r) { return r.json(); })]).then(function (l) { module = l[0]; signs = l[1]; }).catch(function (e) { ready = null; throw e; });
  return ready;
}
// 이 프로그램은 파일도 시계도 쓰지 않는다. 찾는 것에는 "없다"고만 답한다.
function world(hold) {
  var o = {}; WebAssembly.Module.imports(module).forEach(function (i) { var m = o[i.module] = o[i.module] || {}; m[i.name] = i.name === 'random_get' ? function (p, n) { var a = new Uint8Array(hold.x.memory.buffer, p, n); for (var k = 0; k < n; k++) a[k] = (k * 73 + 41) & 255; return 0; } : i.name === 'proc_exit' ? function (c) { throw new Error('exit ' + c); } : /^(environ|args)_sizes_get$/.test(i.name) ? function (a, b) { var v = new DataView(hold.x.memory.buffer); v.setUint32(a, 0, true); v.setUint32(b, 0, true); return 0; } : /^fd_(prestat|fdstat)/.test(i.name) ? function () { return 8; } : i.name === 'fd_write' ? function (fd, p, n, out) { var v = new DataView(hold.x.memory.buffer), all = 0, t = ''; for (var k = 0; k < n; k++) { var a = v.getUint32(p + k * 8, true), z = v.getUint32(p + k * 8 + 4, true); t += new TextDecoder().decode(new Uint8Array(hold.x.memory.buffer, a, z)); all += z; } hold.said = (hold.said + t).slice(-400); v.setUint32(out, all, true); return 0; } : function () { return 0; }; }); return o;
}
function build(q) {
  var hold = {x: null, said: ''}; return WebAssembly.instantiate(module, world(hold)).then(function (i) {
    var x = hold.x = i.exports; try {
      if (x._initialize) x._initialize(); var l = signs[q.words]; if (!q.words) x.ab_words(0, -1); else if (l) { var t = new TextEncoder().encode(signs.en.map(function (w, n) { return w + '\u0001' + l[n]; }).join('\u0002')), p = x.ab_room(t.length); new Uint8Array(x.memory.buffer, p, t.length).set(t); x.ab_words(p, t.length); }
      var a = x.ab_build(q.place, q.season), n = new DataView(x.memory.buffer).getUint32(a, true), r = JSON.parse(new TextDecoder().decode(new Uint8Array(x.memory.buffer, a + 4, n))); if (!r.count) throw new Error('empty'); var c = x.ab_corners(); r.corners = x.memory.buffer.slice(c, c + r.count * 32); return r;
    } catch (e) { throw new Error((e.message || 'wasm') + ' ' + hold.said); }
  });
}
self.onmessage = function (e) { var q = e.data; load(q.files).then(function () { return build(q); }).then(function (r) { self.postMessage(r, [r.corners]); }).catch(function (x) { self.postMessage({error: x.message || String(x)}); }); };
