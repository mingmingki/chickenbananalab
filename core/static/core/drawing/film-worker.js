/* ABCHICKEND DRAWING 웹판 - 움직이는 GIF를 쓰는 일꾼.
   한 바퀴 전체의 색을 먼저 보고 색 255개를 한 번만 고른다. 그래서 가만히 있는 곳이 반짝이지 않고,
   앞 장면과 달라진 곳만 적으므로 파일도 작다. */
'use strict';
var N = 32768, count = new Uint32Array(N), sums = new Float64Array(N * 3), pal = null, near = null, known = null, last = null, W = 0, H = 0, fps = 20, clear = false, made = 0, out = null, CLEAR = 255;
var BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map(function (v) { return (v / 16 - 0.47) * 9; });
function Bytes() { this.l = []; this.a = new Uint8Array(65536); this.n = 0; }
Bytes.prototype = {put: function (b) { if (this.n === this.a.length) { this.l.push(this.a); this.a = new Uint8Array(65536); this.n = 0; } this.a[this.n++] = b; }, many: function (b) { for (var i = 0; i < b.length; i++) this.put(b[i]); }, word: function (v) { this.put(v & 255); this.put(v >> 8 & 255); }, blob: function () { return new Blob(this.l.concat([this.a.subarray(0, this.n)]), {type: 'image/gif'}); }};
// 받는 점들은 투명도가 이미 곱해져 있다
function straight(d) { if (!clear) return d; for (var i = 0; i < d.length; i += 4) { var a = d[i + 3]; if (a > 0 && a < 255) { d[i] = Math.min(255, d[i] * 255 / a); d[i + 1] = Math.min(255, d[i + 1] * 255 / a); d[i + 2] = Math.min(255, d[i + 2] * 255 / a); } } return d; }
function seen(d) { straight(d); for (var i = 0; i < d.length; i += 4) if (!clear || d[i + 3] > 127) { var c = d[i] >> 3 << 10 | d[i + 1] >> 3 << 5 | d[i + 2] >> 3; count[c]++; sums[c * 3] += d[i]; sums[c * 3 + 1] += d[i + 1]; sums[c * 3 + 2] += d[i + 2]; } }
function side(c, k) { return c >> 10 - 5 * k & 31; }
// 가장 넓은 상자를 반으로 나누기를 되풀이한다. 드물어도 뚜렷한 색(볼, 눈동자)이 남도록 개수는 제곱근으로 센다.
function box(l) { var lo = [31, 31, 31], hi = [0, 0, 0], n = 0, w = [], k; l.forEach(function (c) { n += count[c]; for (k = 0; k < 3; k++) { var v = side(c, k); if (v < lo[k]) lo[k] = v; if (v > hi[k]) hi[k] = v; } }); for (k = 0; k < 3; k++) w.push((hi[k] - lo[k]) * [1, 1.25, 0.8][k]); k = w.indexOf(Math.max.apply(0, w)); return {l: l, n: n, k: k, s: w[k] * Math.pow(n, 0.4)}; }
function choose() {
  var all = [], i; for (i = 0; i < N; i++) if (count[i]) all.push(i); if (!all.length) { all.push(N - 1); count[N - 1] = 1; sums[N * 3 - 3] = sums[N * 3 - 2] = sums[N * 3 - 1] = 255; } var b = [box(all)]; while (b.length < 255) { var m = -1; b.forEach(function (x, i) { if (x.l.length > 1 && (m < 0 || x.s > b[m].s)) m = i; }); if (m < 0) break; var x = b[m], h = 0; x.l.sort(function (p, q) { return side(p, x.k) - side(q, x.k); }); i = 0; while (i < x.l.length - 1 && h < x.n / 2) h += count[x.l[i++]]; i = Math.max(1, Math.min(x.l.length - 1, i)); b.splice(m, 1, box(x.l.slice(0, i)), box(x.l.slice(i))); }
  pal = new Uint8Array(768); near = new Uint8Array(N); known = new Uint8Array(N); b.forEach(function (x, i) { var s = [0, 0, 0], k; x.l.forEach(function (c) { near[c] = i; known[c] = 1; for (k = 0; k < 3; k++) s[k] += sums[c * 3 + k]; }); for (k = 0; k < 3; k++) pal[i * 3 + k] = Math.round(s[k] / x.n); }); pal.used = b.length;
}
function at(c) { if (known[c]) return near[c]; var best = 1e9, m = 0, r = side(c, 0) * 255 / 31, g = side(c, 1) * 255 / 31, q = side(c, 2) * 255 / 31; for (var i = 0; i < pal.used; i++) { var x = pal[i * 3] - r, y = pal[i * 3 + 1] - g, z = pal[i * 3 + 2] - q, e = x * x + y * y + z * z; if (e < best) { best = e; m = i; } } near[c] = m; known[c] = 1; return m; }
// 고른 색과 거의 같으면 그대로, 색이 서서히 변하는 곳만 무늬를 섞는다(고르게 칠한 곳에 얼룩이 생기지 않는다)
function ink(r, g, b, e) { var m = at(r >> 3 << 10 | g >> 3 << 5 | b >> 3), p = m * 3; if (Math.abs(pal[p] - r) + Math.abs(pal[p + 1] - g) + Math.abs(pal[p + 2] - b) < 6) return m; return at(cl(r + e) >> 3 << 10 | cl(g + e) >> 3 << 5 | cl(b + e) >> 3); }
function cl(v) { return v < 0 ? 0 : v > 255 ? 255 : v; }
function begin(q) { choose(); W = q.w; H = q.h; fps = q.fps; made = 0; last = null; out = new Bytes(); out.many([71, 73, 70, 56, 57, 97]); out.word(W); out.word(H); out.many([0xf7, CLEAR, 0]); out.many(pal); out.many([0x21, 0xff, 11]); out.many('NETSCAPE2.0'.split('').map(function (c) { return c.charCodeAt(0); })); out.many([3, 1, 0, 0, 0]); }
function add(d) {
  straight(d); var px = new Uint8Array(W * H), x, y, i = 0, x0 = W, y0 = H, x1 = -1, y1 = -1;
  for (y = 0; y < H; y++) for (x = 0; x < W; x++, i++) { var q = i * 4, e = BAYER[(y & 3) * 4 + (x & 3)]; px[i] = clear && d[q + 3] < 128 ? CLEAR : ink(d[q], d[q + 1], d[q + 2], e); if (clear ? px[i] !== CLEAR : !last || px[i] !== last[i]) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; y1 = y; } }
  if (x1 < 0) { x0 = y0 = 0; x1 = y1 = 0; } var w = x1 - x0 + 1, h = y1 - y0 + 1, part = new Uint8Array(w * h), wait = Math.round((made + 1) * 100 / fps) - Math.round(made * 100 / fps); for (y = 0; y < h; y++) for (x = 0; x < w; x++) { i = (y + y0) * W + x + x0; part[y * w + x] = !clear && last && px[i] === last[i] ? CLEAR : px[i]; }
  out.many([0x21, 0xf9, 4, (clear ? 2 : 1) << 2 | 1]); out.word(wait); out.many([CLEAR, 0, 0x2c]); out.word(x0); out.word(y0); out.word(w); out.word(h); out.many([0, 8]); lzw(part); out.put(0); last = px; made++;
}
function lzw(px) {
  var block = new Uint8Array(255), n = 0, bits = 0, have = 0, size = 9, next = 258, first = new Int32Array(4096).fill(-1), nextOf = new Int32Array(4096), byteOf = new Uint8Array(4096); function flush() { if (n) { out.put(n); for (var i = 0; i < n; i++) out.put(block[i]); n = 0; } } function write(c) { bits |= c << have; have += size; while (have >= 8) { block[n++] = bits & 255; if (n === 255) flush(); bits >>>= 8; have -= 8; } }
  write(256); var p = px[0]; for (var i = 1; i < px.length; i++) { var v = px[i], q = first[p]; while (q >= 0 && byteOf[q] !== v) q = nextOf[q]; if (q >= 0) { p = q; continue; } write(p); if (next < 4096) { byteOf[next] = v; nextOf[next] = first[p]; first[p] = next++; if (next > 1 << size && size < 12) size++; } else { write(256); first.fill(-1); next = 258; size = 9; } p = v; } write(p); write(257); if (have > 0) { block[n++] = bits & 255; } flush();
}
self.onmessage = function (e) { var q = e.data, r = true; try { if (q.op === 'open') { clear = !!q.clear; count.fill(0); sums.fill(0); } else if (q.op === 'seen') seen(q.d); else if (q.op === 'begin') begin(q); else if (q.op === 'add') add(q.d); else if (q.op === 'done') { out.put(0x3b); r = out.blob(); out = last = null; } self.postMessage({n: q.n, r: r}); } catch (x) { self.postMessage({n: q.n, error: x.message || String(x)}); } };
