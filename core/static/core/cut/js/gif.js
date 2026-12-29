// A small writer for GIF files: 256 colours a picture, chosen by halving boxes, with a fine pattern against stripes.
class Bytes { constructor() { this.l = []; this.a = new Uint8Array(65536); this.n = 0; } put(b) { if (this.n === this.a.length) { this.l.push(this.a); this.a = new Uint8Array(65536); this.n = 0; } this.a[this.n++] = b; } many(b) { for (const x of b) this.put(x); } word(v) { this.put(v & 255); this.put(v >> 8); } get blob() { return new Blob([...this.l, this.a.subarray(0, this.n)], { type: "image/gif" }); } }
function palette(d) {
  const N = 32768, count = new Uint32Array(N); for (let i = 0; i < d.length; i += 4) count[((d[i] >> 3) << 10) | ((d[i + 1] >> 3) << 5) | (d[i + 2] >> 3)]++; const all = []; for (let i = 0; i < N; i++) if (count[i]) all.push(i); const side = (c, k) => (c >> (10 - 5 * k)) & 31, box = l => { let lo = [31, 31, 31], hi = [0, 0, 0], n = 0; for (const c of l) { n += count[c]; for (let k = 0; k < 3; k++) { const v = side(c, k); if (v < lo[k]) lo[k] = v; if (v > hi[k]) hi[k] = v; } } const w = [0, 1, 2].map(k => (hi[k] - lo[k]) * [1, 1.25, 0.8][k]), k = w.indexOf(Math.max(...w)); return { l, n, k, s: w[k] * Math.sqrt(n) }; };
  let b = [box(all)]; while (b.length < 256) { let m = 0; b.forEach((x, i) => { if (x.l.length > 1 && x.s > (b[m].l.length > 1 ? b[m].s : -1)) m = i; }); const x = b[m]; if (x.l.length < 2) break; x.l.sort((p, q) => side(p, x.k) - side(q, x.k)); let h = 0, i = 0; while (i < x.l.length - 1 && h < x.n / 2) h += count[x.l[i++]]; i = Math.max(1, Math.min(x.l.length - 1, i)); b.splice(m, 1, box(x.l.slice(0, i)), box(x.l.slice(i))); }
  const pal = new Uint8Array(768), near = new Uint8Array(N); b.forEach((x, i) => { const s = [0, 0, 0]; for (const c of x.l) { near[c] = i; for (let k = 0; k < 3; k++) s[k] += side(c, k) * count[c]; } for (let k = 0; k < 3; k++) pal[i * 3 + k] = Math.min(255, Math.round((s[k] / x.n) * 8 + 4)); }); const known = new Uint8Array(N); all.forEach(c => { known[c] = 1; });
  return { pal, at: c => { if (!known[c]) { let best = 1e9, m = 0; const r = side(c, 0) * 8 + 4, g = side(c, 1) * 8 + 4, q = side(c, 2) * 8 + 4; for (let i = 0; i < b.length; i++) { const e = (pal[i * 3] - r) ** 2 + (pal[i * 3 + 1] - g) ** 2 + (pal[i * 3 + 2] - q) ** 2; if (e < best) { best = e; m = i; } } near[c] = m; known[c] = 1; } return near[c]; } };
}
const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map(v => (v / 16 - 0.47) * 10);
export class Gif {
  constructor(w, h, fps) { this.w = w; this.h = h; this.fps = fps; this.i = 0; const o = (this.o = new Bytes()); o.many([71, 73, 70, 56, 57, 97]); o.word(w); o.word(h); o.many([0x70, 0, 0]); o.many([0x21, 0xff, 11, ...[..."NETSCAPE2.0"].map(c => c.charCodeAt(0)), 3, 1, 0, 0, 0]); }
  add(d) {
    const { w, h, o } = this, wait = Math.round(((this.i + 1) * 100) / this.fps) - Math.round((this.i * 100) / this.fps); this.i++; const c = palette(d), px = new Uint8Array(w * h), cl = v => (v < 0 ? 0 : v > 255 ? 255 : v); for (let y = 0, i = 0; y < h; y++) for (let x = 0; x < w; x++, i++) { const e = BAYER[(y & 3) * 4 + (x & 3)], q = i * 4; px[i] = c.at(((cl(d[q] + e) >> 3) << 10) | ((cl(d[q + 1] + e) >> 3) << 5) | (cl(d[q + 2] + e) >> 3)); }
    o.many([0x21, 0xf9, 4, 4]); o.word(wait); o.many([0, 0, 0x2c]); o.word(0); o.word(0); o.word(w); o.word(h); o.put(0x87); o.many(c.pal); o.put(8); this.lzw(px); o.put(0);
  }
  lzw(px) {
    const o = this.o, block = []; let bits = 0, have = 0, size = 9, next = 258; const flush = () => { if (block.length) { o.put(block.length); o.many(block); block.length = 0; } }, out = c => { bits |= c << have; have += size; while (have >= 8) { block.push(bits & 255); if (block.length === 255) flush(); bits >>>= 8; have -= 8; } }; let map = new Map(); out(256); let p = px[0];
    for (let i = 1; i < px.length; i++) { const k = (p << 8) | px[i], q = map.get(k); if (q !== undefined) { p = q; continue; } out(p); if (next < 4096) { map.set(k, next++); if (next > 1 << size && size < 12) size++; } else { out(256); map = new Map(); next = 258; size = 9; } p = px[i]; } out(p); out(257); if (have > 0) block.push(bits & 255); flush();
  }
  done() { this.o.put(0x3b); return this.o.blob; }
}
