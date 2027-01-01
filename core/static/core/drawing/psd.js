/* ABCHICKEND DRAWING 웹판 - PSD 저장과 열기(8비트 RGB, 레이어·폴더·마스크·겹치기·불투명도·클리핑·투명 잠금·한글 이름). */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {};
  function Out() { this.parts = []; this.length = 0; }
  Out.prototype = {
    raw: function (b) { this.parts.push(b); this.length += b.length; return this; }, text: function (t) { var b = new Uint8Array(t.length); for (var i = 0; i < t.length; i++) b[i] = t.charCodeAt(i); return this.raw(b); },
    n8: function (v) { return this.raw(new Uint8Array([v & 255])); }, n16: function (v) { return this.raw(new Uint8Array([(v >> 8) & 255, v & 255])); }, n32: function (v) { return this.raw(new Uint8Array([(v >>> 24) & 255, (v >>> 16) & 255, (v >>> 8) & 255, v & 255])); }, put: function (o) { var s = this; o.parts.forEach(function (p) { s.parts.push(p); }); this.length += o.length; return this; }, block: function (o) { return this.n32(o.length).put(o); }
  };
  // 한 색판을 줄마다 눌러 담는다(PackBits)
  function pack(p, w, h) {
    var counts = new Uint8Array(h * 2), o = new Uint8Array(h * (w + Math.ceil(w / 128) + 2)), n = 0;
    for (var y = 0; y < h; y++) {
      var a = y * w, z = a + w, from = n, i = a;
      while (i < z) { var r = 1; while (i + r < z && r < 128 && p[i + r] === p[i]) r++; if (r > 2) { o[n++] = 257 - r; o[n++] = p[i]; i += r; continue; } var s = i; i += r; while (i < z && i - s < 128) { if (i + 2 < z && p[i] === p[i + 1] && p[i] === p[i + 2]) break; i++; } if (i - s > 128) i = s + 128; o[n++] = i - s - 1; o.set(p.subarray(s, i), n); n += i - s; }
      counts[y * 2] = (n - from) >> 8; counts[y * 2 + 1] = (n - from) & 255;
    }
    return [counts, o.subarray(0, n).slice()];
  }
  function plane(d, w, r, c) { var W = r.x1 - r.x0, H = r.y1 - r.y0, o = new Uint8Array(W * H); for (var y = 0; y < H; y++) for (var x = 0; x < W; x++) { var k = ((y + r.y0) * w + x + r.x0) * 4, v = d[k + c]; if (c < 3) { var a = d[k + 3]; if (a && a < 255) v = Math.min(255, Math.round(v * 255 / a)); } o[y * W + x] = v; } return o; }
  // plates: 아래에서 위로 [{name, blend, opacity, shown, clip, lock, r, d}] - d는 종이 전체의 알파 곱한 점들
  // part 3은 폴더의 바닥, 1(펼침)과 2(접힘)는 폴더의 머리. veil {d, off}는 마스크: 알파만큼 가린다. 포토샵은 거꾸로 흰 곳을 남긴다.
  AB.writePSD = function (w, h, plates, whole) {
    var o = new Out(); o.text('8BPS').n16(1).raw(new Uint8Array(6)).n16(3).n32(h).n32(w).n16(8).n16(3).n32(0).n32(0);
    var info = new Out(), data = new Out(); info.n16(plates.length & 0xffff);
    plates.forEach(function (p) {
      var r = p.r || {x0: 0, y0: 0, x1: 0, y1: 0}, W = r.x1 - r.x0, H = r.y1 - r.y0, ch = [3, 0, 1, 2].map(function (c) { if (!W || !H) return [new Uint8Array(0), new Uint8Array(0), 0]; var z = pack(plane(p.d, w, r, c), W, H); return [z[0], z[1], 1]; }), ids = [-1, 0, 1, 2], v = p.veil, i, m; if (v) { m = new Uint8Array(w * h); for (i = 0; i < m.length; i++) m[i] = 255 - v.d[i * 4 + 3]; m = pack(m, w, h); ch.push([m[0], m[1], 1]); ids.push(-2); }
      info.n32(r.y0).n32(r.x0).n32(r.y1).n32(r.x1).n16(ids.length); ids.forEach(function (c, i) { info.n16(c & 0xffff).n32(ch[i][0].length + ch[i][1].length + 2); data.n16(ch[i][2]).raw(ch[i][0]).raw(ch[i][1]); });
      var mode = p.blend < 0 ? 'pass' : AB.blendKeys[p.blend] || 'norm'; info.text('8BIM').text(mode).n8(Math.round(p.opacity * 255)).n8(p.clip ? 1 : 0).n8((p.lock ? 1 : 0) | (p.shown ? 0 : 2) | (p.part ? 24 : 0)).n8(0);
      var x = new Out(), plain = String(p.name).replace(/[^\x20-\x7e]/g, '_').slice(0, 31) || 'Layer'; if (v) x.n32(20).n32(0).n32(0).n32(h).n32(w).n8(v.d[3] > 127 && v.d[v.d.length - 1] > 127 ? 0 : 255).n8(v.off ? 2 : 0).n16(0); else x.n32(0); x.n32(0).n8(plain.length).text(plain); while ((x.length) % 4) x.n8(0); var name = String(p.name), u = new Out(); u.n32(name.length); for (i = 0; i < name.length; i++) u.n16(name.charCodeAt(i)); while (u.length % 4) u.n8(0); x.text('8BIM').text('luni').block(u); if (p.part) { x.text('8BIM').text('lsct').n32(p.part === 3 ? 4 : 12).n32(p.part); if (p.part !== 3) x.text('8BIM').text(mode); } info.block(x);
    });
    info.put(data); if (info.length % 2) info.n8(0); var layers = new Out(); layers.block(info).n32(0); o.block(layers);
    var full = {x0: 0, y0: 0, x1: w, y1: h}, z = [0, 1, 2].map(function (c) { return pack(plane(whole, w, full, c), w, h); }); o.n16(1); z.forEach(function (q) { o.raw(q[0]); }); z.forEach(function (q) { o.raw(q[1]); }); return new Blob(o.parts, {type: 'image/vnd.adobe.photoshop'});
  };

  // 열기: {w, h, layers:[{name, blend, opacity, shown, clip, lock, folder, veil, x, y, w, h, d(알파 곱한 점들)}], folders:[{n, name, folder(바깥 폴더), blend(-1은 통과) …}]}
  AB.readPSD = function (buffer) {
    var v = new DataView(buffer), b = new Uint8Array(buffer), at = 0, most = b.length; function n8() { return b[at++]; } function n16() { at += 2; return v.getUint16(at - 2); } function s16() { at += 2; return v.getInt16(at - 2); } function n32() { at += 4; return v.getUint32(at - 4); } function s32() { at += 4; return v.getInt32(at - 4); } function skip() { var n = n32(); at += n; } function text(n) { var t = ''; for (var i = 0; i < n; i++) t += String.fromCharCode(b[at + i]); at += n; return t; } function bad(t) { throw new Error(t); }
    if (text(4) !== '8BPS' || n16() !== 1) bad('PSD 파일이 아닙니다.'); at += 6; var ch = n16(), h = n32(), w = n32(), depth = n16(), mode = n16(); if (depth !== 8 || mode !== 3) bad('8비트 RGB PSD만 열 수 있습니다.'); if (w > 8192 || h > 8192 || !w || !h) bad('그림이 너무 큽니다.'); skip(); skip();
    var size = n32(), end = at + size, layers = [], folders = [];
    function unpack(o, W, H, step, off) { var how = n16(), y, x; if (how === 0) { for (y = 0; y < H; y++) for (x = 0; x < W; x++) o[(y * W + x) * step + off] = b[at++]; } else if (how === 1) { var c = []; for (y = 0; y < H; y++) c.push(n16()); for (y = 0; y < H; y++) { var z = at + c[y], i = y * W, e = i + W; while (at < z && at < most) { var k = n8(); if (k < 128) { for (x = 0; x <= k && i < e; x++) o[i++ * step + off] = b[at + x]; at += k + 1; } else if (k > 128) { var q = n8(); for (x = 0; x < 257 - k && i < e; x++) o[i++ * step + off] = q; } } at = z; } } else bad('이 압축 방식은 아직 열 수 없습니다.'); }
    if (size) {
      var lsize = n32(); if (lsize) {
        var n = Math.abs(s16()), l = [], i; if (n > 400) bad('레이어가 너무 많습니다.');
        for (i = 0; i < n; i++) { var y0 = s32(), x0 = s32(), y1 = s32(), x1 = s32(), c = n16(), chan = []; for (var k = 0; k < c; k++) chan.push([s16(), n32()]); text(4); var key = text(4), op = n8(), clip = n8(), flags = n8(); at++; var extra = n32(), stop = at + extra, ms = n32(), mend = at + ms, veil = null, tie = ''; if (ms >= 18) { veil = {y: s32(), x: s32()}; veil.h = Math.max(0, s32() - veil.y); veil.w = Math.max(0, s32() - veil.x); veil.edge = n8() < 128 ? 1 : 0; veil.off = !!(n8() & 2); } at = mend; skip(); var nl = n8(), name = text(nl), kind = 0; at += (4 - (nl + 1) % 4) % 4; while (at + 12 <= stop) { text(4); var id = text(4), len = n32(), next = at + len + (len % 2); if (id === 'luni') { var m = n32(); name = ''; for (k = 0; k < m && at + 2 <= next; k++) { var u = n16(); if (u) name += String.fromCharCode(u); } } if (id === 'lsct') { kind = n32(); if (len >= 12) { text(4); tie = text(4); } } at = next; } at = stop; l.push({x: x0, y: y0, w: Math.max(0, x1 - x0), h: Math.max(0, y1 - y0), chan: chan, veil: veil, blend: kind && (tie || key) === 'pass' ? -1 : Math.max(0, AB.blendKeys.indexOf(kind && tie || key)), opacity: op / 255, clip: clip > 0, lock: !!(flags & 1), shown: !(flags & 2), name: name, kind: kind}); }
        // 마스크의 점들: 가린 만큼 알파로
        function veiled(x) { var v = x.veil, c = x.chan.find(function (c) { return c[0] === -2; }), m, d, i; if (!v || !c || v.w > 16384 || v.h > 16384) { x.veil = null; return; } d = v.d = new Uint8Array(v.w * v.h * 4); if (!v.w || !v.h) return; m = new Uint8Array(v.w * v.h); unpack(m, v.w, v.h, 1, 0); for (i = 0; i < m.length; i++) d[i * 4 + 3] = 255 - m[i]; }
        var open = [], count = 0; l.forEach(function (x) { var begin = at, s = at, o; if (x.kind === 3) { open.push(++count); x.veil = null; } else { x.chan.forEach(function (c) { at = s; if (c[0] === -2) veiled(x); s += c[1]; }); at = begin; if (x.veil && !x.veil.d) x.veil = null; } if (x.kind === 1 || x.kind === 2) { o = {n: open.pop(), name: x.name, shown: x.shown, opacity: x.opacity, blend: x.blend, clip: x.clip, open: x.kind === 1, folder: open[open.length - 1], veil: x.veil}; if (o.n) folders.push(o); } x.folder = open[open.length - 1]; one(x); });
        function one(x) { var start; if (x.w > 0 && x.h > 0 && x.w <= 16384 && x.h <= 16384 && !x.kind) { var d = new Uint8Array(x.w * x.h * 4); if (!x.chan.some(function (c) { return c[0] === -1; })) for (var i = 3; i < d.length; i += 4) d[i] = 255; x.chan.forEach(function (c) { start = at; var off = c[0] === -1 ? 3 : c[0]; if (off >= 0 && off < 4) unpack(d, x.w, x.h, 4, off); at = start + c[1]; }); for (i = 0; i < d.length; i += 4) { var a = d[i + 3]; if (a < 255) { d[i] = Math.round(d[i] * a / 255); d[i + 1] = Math.round(d[i + 1] * a / 255); d[i + 2] = Math.round(d[i + 2] * a / 255); } } x.d = d; layers.push(x); } else x.chan.forEach(function (c) { at += c[1]; }); delete x.chan; }
      }
    }
    if (!layers.length) { at = end; var f = new Uint8Array(w * h * 4).fill(255), how = n16(), p = Math.min(3, ch), y, x, q; if (how === 0) { for (q = 0; q < p; q++) for (x = 0; x < w * h; x++) f[x * 4 + q] = b[at++]; } else { var counts = []; for (q = 0; q < ch * h; q++) counts.push(n16()); for (q = 0; q < p; q++) for (y = 0; y < h; y++) { var z = at + counts[q * h + y], j = y * w, e = j + w; while (at < z && at < most) { var kk = n8(); if (kk < 128) { for (x = 0; x <= kk && j < e; x++) f[j++ * 4 + q] = b[at + x]; at += kk + 1; } else if (kk > 128) { var g = n8(); for (x = 0; x < 257 - kk && j < e; x++) f[j++ * 4 + q] = g; } } at = z; } } layers.push({name: '배경', blend: 0, opacity: 1, shown: true, clip: false, lock: false, x: 0, y: 0, w: w, h: h, d: f}); }
    return {w: w, h: h, layers: layers, folders: folders};
  };
})();
