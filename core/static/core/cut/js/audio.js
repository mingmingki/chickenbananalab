// The sound of a film. The same numbers go to the loudspeaker and into the finished file.
import { places, clipSeconds, sourceAt, layerEnd, soundSeconds, soundEnd, mediaOf, filmSeconds } from "@cut/model";
import { TUNES } from "@cut/data";
import { RATE } from "@cut/media";

const QUIET = 0.22, TURN = 0.35, clamp = (v, a, b) => (v < a ? a : v > b ? b : v);

// ---- time without another pitch: short pieces laid over each other where they fit best
const SIZE = 2048, HOP = SIZE / 2, SEEK = 480, WIN = new Float32Array(SIZE).map((_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / SIZE));
class Stretch {
  /** `where(i)`: the place in the file (in numbers) for the number `i` of the result. */
  constructor(asset, where) { this.a = asset; this.where = where; this.k = 0; this.prev = null; const n = SIZE + 2 * SEEK; this.L = new Float32Array(n); this.R = new Float32Array(n); this.tl = new Float32Array(SIZE); this.tr = new Float32Array(SIZE); this.ol = new Float32Array(SIZE); this.or = new Float32Array(SIZE); this.out = [new Float32Array(HOP), new Float32Array(HOP)]; this.at = HOP; }
  seek(i) { this.k = Math.floor(i / HOP); this.prev = null; this.ol.fill(0); this.or.fill(0); this.first = true; this.skip = i - this.k * HOP; this.at = HOP; }
  async step() {
    const base = Math.round(this.where(this.k * HOP)) - HOP / 2, L = this.L, R = this.R; await this.a.pcm(base - SEEK, L.length, L, R); let best = SEEK;
    if (this.prev != null) { const { tl, tr } = this; await this.a.pcm(this.prev + HOP, SIZE, tl, tr); const near = this.prev + HOP - base; if (Math.abs(near) <= 2) best = SEEK + near; else { const score = (d, st) => { let c = 0, e = 1e-6; for (let i = 0; i < HOP; i += st) { const x = L[d + i] + R[d + i]; c += x * (tl[i] + tr[i]); e += x * x; } return c / Math.sqrt(e); }; let top = -Infinity; for (let d = 0; d <= 2 * SEEK; d += 8) { const s = score(d, 8); if (s > top) { top = s; best = d; } } const m = best; top = -Infinity; for (let d = Math.max(0, m - 8); d <= Math.min(2 * SEEK, m + 8); d++) { const s = score(d, 3); if (s > top) { top = s; best = d; } } } }
    const { ol, or, out } = this, x = L, y = R; if (this.first) { this.first = false; for (let i = 0; i < HOP; i++) { ol[i] += x[best + i] * (1 - WIN[i]); or[i] += y[best + i] * (1 - WIN[i]); } }
    for (let i = 0; i < SIZE; i++) { ol[i] += x[best + i] * WIN[i]; or[i] += y[best + i] * WIN[i]; } out[0].set(ol.subarray(0, HOP)); out[1].set(or.subarray(0, HOP)); ol.copyWithin(0, HOP); or.copyWithin(0, HOP); ol.fill(0, HOP); or.fill(0, HOP); this.prev = base - SEEK + best; this.k++; this.at = 0;
  }
  async read(n, L, R) { let o = 0; if (this.skip) { while (this.skip > 0) { await this.step(); const z = Math.min(this.skip, HOP); this.at = z; this.skip -= z; } } while (o < n) { if (this.at >= HOP) await this.step(); const z = Math.min(n - o, HOP - this.at); L.set(this.out[0].subarray(this.at, this.at + z), o); R.set(this.out[1].subarray(this.at, this.at + z), o); this.at += z; o += z; } }
}

// ---- voices
class Filter {
  constructor(b0, b1, b2, a0, a1, a2) { this.c = [b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0]; this.s = [new Float64Array(4), new Float64Array(4)]; }
  run(d, side) { const [b0, b1, b2, a1, a2] = this.c, s = this.s[side]; let [x1, x2, y1, y2] = s; for (let i = 0; i < d.length; i++) { const x = d[i], y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2; x2 = x1; x1 = x; y2 = y1; y1 = y; d[i] = y; } s[0] = x1; s[1] = x2; s[2] = y1; s[3] = y2; }
  static cut(f, high) { const w = (2 * Math.PI * f) / RATE, c = Math.cos(w), a = Math.sin(w) / 1.4142; return high ? new Filter((1 + c) / 2, -(1 + c), (1 + c) / 2, 1 + a, -2 * c, 1 - a) : new Filter((1 - c) / 2, 1 - c, (1 - c) / 2, 1 + a, -2 * c, 1 - a); }
  static lift([f, much, wide = 1]) { const w = (2 * Math.PI * f) / RATE, c = Math.cos(w), g = Math.pow(10, much / 40), a = Math.sin(w) * Math.sinh(((Math.log(2) / 2) * wide * 1.4 * w) / Math.sin(w)); return new Filter(1 + a * g, -2 * c, 1 - a * g, 1 + a / g, -2 * c, 1 - a / g); }
}
/** A room: many short echoes that die away. */
class Hall {
  constructor(kind, much) { const [size, damp, late] = { mediumRoom: [0.72, 0.45, 0.012], largeHall: [0.86, 0.3, 0.025], cathedral: [0.93, 0.22, 0.04] }[kind] || [0.8, 0.35, 0.02]; this.wet = much / 100; this.g = size; this.damp = damp; const z = RATE / 44100, line = n => ({ d: new Float32Array(Math.round(n * z)), i: 0, l: 0 }); this.combs = [0, 23].map(s => [1116, 1188, 1277, 1356, 1422, 1491, 1557, 1617].map(n => line(n + s))); this.alls = [0, 23].map(s => [556, 441, 341, 225].map(n => line(n + s))); this.pre = { d: new Float32Array(Math.round(late * RATE)), i: 0 }; }
  run(L, R) {
    const { g, damp, wet, pre } = this, n = L.length; for (let i = 0; i < n; i++) { const inp = pre.d[pre.i]; pre.d[pre.i] = (L[i] + R[i]) * 0.5; if (++pre.i >= pre.d.length) pre.i = 0; for (let s = 0; s < 2; s++) { let o = 0; const cs = this.combs[s], as = this.alls[s]; for (let k = 0; k < 8; k++) { const c = cs[k], y = c.d[c.i]; o += y; c.l = y * (1 - damp) + c.l * damp; c.d[c.i] = inp * 0.03 + c.l * g; if (++c.i >= c.d.length) c.i = 0; } for (let k = 0; k < 4; k++) { const c = as[k], y = c.d[c.i]; c.d[c.i] = o + y * 0.5; o = y - o; if (++c.i >= c.d.length) c.i = 0; } const b = s ? R : L; b[i] = b[i] * (1 - wet * 0.55) + o * wet * 3.2; } }
  }
}
class Voicing {
  constructor(t) { this.t = t; this.f = []; if (t.above) this.f.push(Filter.cut(t.above, true), Filter.cut(t.above, true)); if (t.below) this.f.push(Filter.cut(t.below, false), Filter.cut(t.below, false)); for (const b of t.lift || []) this.f.push(Filter.lift(b)); if (t.echo) { this.line = [0, 1].map(() => new Float32Array(Math.round(t.echo.late * RATE))); this.at = 0; } if (t.hall) this.hall = new Hall(t.hall.kind, t.hall.much); this.phase = 0; this.level = 0; this.noise = 0x12345678; }
  run(L, R) {
    const t = this.t, n = L.length, S = [L, R]; for (const f of this.f) { f.run(L, 0); f.run(R, 1); } const up = 1 - Math.exp(-1 / (0.004 * RATE)), down = 1 - Math.exp(-1 / (0.16 * RATE)), press = t.press || 0, drive = 1 + press * 9, back = (1 / Math.tanh(drive * 0.5)) * 0.5, step = (2 * Math.PI * (t.ring || 0)) / RATE, gain = t.gain || 1;
    for (let i = 0; i < n; i++) {
      let g = gain; if (t.even) { const top = Math.max(Math.abs(L[i]), Math.abs(R[i])); this.level += (top - this.level) * (top > this.level ? up : down); const d = 20 * Math.log10(Math.max(1e-6, this.level)); g *= Math.pow(10, (d > -26 ? -(d + 26) * 0.62 + 9 : 9) / 20); } if (t.ring) { g *= 0.25 + 0.75 * Math.sin(this.phase); this.phase += step; if (this.phase > 6.283185307) this.phase -= 6.283185307; }
      let h = 0; if (t.hiss) { let z = this.noise; z ^= z << 13; z ^= z >>> 17; z ^= z << 5; this.noise = z; h = ((z >>> 0) / 4294967295 - 0.5) * t.hiss; }
      for (let c = 0; c < 2; c++) { let v = S[c][i] * g; if (press) v = v * (1 - press * 0.6) + Math.tanh(v * drive) * back * press * 0.96; v += h; if (t.echo) { const l = this.line[c], o = l[this.at]; l[this.at] = v + o * t.echo.again; v = v * (1 - t.echo.much * 0.35) + o * t.echo.much; } S[c][i] = v > 1 ? 1 : v < -1 ? -1 : v; } if (t.echo && ++this.at >= this.line[0].length) this.at = 0;
    } if (this.hall) this.hall.run(L, R);
  }
}

// ---- less noise: what is always there in every tone is taken away
const FN = 1024, FH = 256, HALF = FN / 2 + 1, hann = new Float32Array(FN).map((_, i) => Math.sqrt(0.5 - 0.5 * Math.cos((2 * Math.PI * i) / FN))), rev = new Uint16Array(FN), cosT = new Float32Array(FN / 2), sinT = new Float32Array(FN / 2); for (let i = 0; i < FN; i++) { let r = 0; for (let b = 0; b < 10; b++) r |= ((i >> b) & 1) << (9 - b); rev[i] = r; } for (let i = 0; i < FN / 2; i++) { cosT[i] = Math.cos((2 * Math.PI * i) / FN); sinT[i] = Math.sin((2 * Math.PI * i) / FN); }
export function fft(re, im) { for (let i = 0; i < FN; i++) { const j = rev[i]; if (j > i) { let t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t; } } for (let s = 2; s <= FN; s <<= 1) { const h = s >> 1, st = FN / s; for (let i = 0; i < FN; i += s) for (let k = 0; k < h; k++) { const c = cosT[k * st], q = -sinT[k * st], a = i + k, b = a + h, x = re[b] * c - im[b] * q, y = re[b] * q + im[b] * c; re[b] = re[a] - x; im[b] = im[a] - y; re[a] += x; im[a] += y; } } }
/** The noise of a file: the quiet moments of every tone, from up to 40 places. */
export function noiseOf(a) {
  return a.noise || (a.noise = (async () => {
    const n = Math.max(1, Math.min(40, Math.floor(a.length / 1.2))), all = Array.from({ length: HALF }, () => []), L = new Float32Array(FN * 8), R = new Float32Array(FN * 8), re = new Float32Array(FN), im = new Float32Array(FN); for (let i = 0; i < n; i++) { await a.pcm(Math.floor(((i + 0.3) / n) * a.length * RATE), L.length, L, R); for (let q = 0; q + FN <= L.length; q += FN) { let e = 0; for (let k = 0; k < FN; k++) { re[k] = (L[q + k] + R[q + k]) * 0.5 * hann[k]; im[k] = 0; e += re[k] * re[k]; } if (e < 1e-9) continue; fft(re, im); for (let k = 0; k < HALF; k++) all[k].push(Math.hypot(re[k], im[k])); } }
    const raw = all.map(l => { if (!l.length) return 0; l.sort((x, y) => x - y); return l[Math.floor(l.length * 0.18)]; }); return Float32Array.from(raw, (_, k) => { let s = 0, w = 0; for (let j = Math.max(0, k - 3); j <= Math.min(HALF - 1, k + 3); j++) { s += raw[j]; w++; } return (s / w) * 1.5; });
  })());
}
class Cleaning {
  constructor(floor, much) { this.floor = floor; this.much = much; this.low = Math.pow(10, (-6 - 24 * much) / 20); this.over = 1 + 1.6 * much; this.S = [0, 1].map(() => ({ inp: new Float32Array(FN), out: new Float32Array(FN), gain: new Float32Array(HALF).fill(1) })); this.n = 0; this.buf = [new Float32Array(FH), new Float32Array(FH)]; this.res = [new Float32Array(FH), new Float32Array(FH)]; this.re = new Float32Array(FN); this.im = new Float32Array(FN); }
  /** The result comes this many numbers late. */
  static late = FN;
  run(L, R) { const S = [L, R]; for (let i = 0; i < L.length; i++) { for (let c = 0; c < 2; c++) { const x = S[c][i]; S[c][i] = this.res[c][this.n]; this.buf[c][this.n] = x; } if (++this.n === FH) { this.n = 0; this.hop(0); this.hop(1); } } }
  hop(c) {
    const s = this.S[c], { re, im, floor, over, low } = this; s.inp.copyWithin(0, FH); s.inp.set(this.buf[c], FN - FH); for (let k = 0; k < FN; k++) { re[k] = s.inp[k] * hann[k]; im[k] = 0; } fft(re, im); const g = s.gain, t = this.tmp || (this.tmp = new Float32Array(HALF)); for (let k = 0; k < HALF; k++) { const m = Math.hypot(re[k], im[k]), q = m > 0 ? 1 - (over * floor[k]) / m : 0; t[k] = k < 2 ? low : Math.max(low, q <= 0 ? 0 : Math.sqrt(q)); }
    for (let k = 0; k < HALF; k++) { const a = t[Math.max(0, k - 1)], b = t[k], d = t[Math.min(HALF - 1, k + 1)], z = (a + 2 * b + d) / 4; g[k] += (z - g[k]) * (z > g[k] ? 0.75 : 0.22); re[k] *= g[k]; im[k] *= g[k]; if (k > 0 && k < HALF - 1) { re[FN - k] = re[k]; im[FN - k] = -im[k]; } }
    for (let k = 0; k < FN; k++) im[k] = -im[k]; fft(re, im); for (let k = 0; k < FN; k++) s.out[k] += (re[k] / FN) * hann[k] * 0.5; this.res[c].set(s.out.subarray(0, FH)); s.out.copyWithin(0, FH); s.out.fill(0, FN - FH);
  }
}

// ---- one thing that sounds
class Player1 {
  constructor(o, a) { Object.assign(this, o); this.a = a; const t = this.tune && TUNES.find(x => x.id === this.tune); this.t = t || null; this.pitch = t?.pitch ? Math.pow(2, t.pitch / 1200) : 1; this.plain = !this.map && this.speed === 1 && this.pitch === 1; }
  /** Begins `i` numbers after its own start. */
  async seek(i) {
    this.i = i; if (this.t) this.v = new Voicing(this.t); if (this.clean > 0) this.c = new Cleaning(await noiseOf(this.a), clamp(this.clean, 0, 100) / 100); if (!this.plain) { const p = this.pitch; this.s = new Stretch(this.a, k => (this.map ? this.map(k / RATE / p) : this.from + (k / RATE / p) * this.speed) * RATE); this.p = i * p; this.s.seek(Math.floor(this.p)); this.frac = this.p - Math.floor(this.p); this.h = null; }
    if (this.c) { const n = Cleaning.late, L = new Float32Array(n), R = new Float32Array(n); await this.raw(n, L, R); this.c.run(L, R); }
  }
  async raw(n, L, R) {
    if (this.plain) { await this.a.pcm(Math.round(this.from * RATE) + this.i, n, L, R); this.i += n; return; } if (this.pitch === 1) { await this.s.read(n, L, R); this.i += n; return; }
    const p = this.pitch; if (!this.h) { this.h = [new Float32Array(2), new Float32Array(2)]; await this.s.read(2, this.h[0], this.h[1]); } const need = Math.floor(this.frac + n * p), A = new Float32Array(need + 2), B = new Float32Array(need + 2); A.set(this.h[0]); B.set(this.h[1]); if (need > 0) { const x = new Float32Array(need), y = new Float32Array(need); await this.s.read(need, x, y); A.set(x, 2); B.set(y, 2); } for (let i = 0; i < n; i++) { const q = this.frac + i * p, k = Math.floor(q), f = q - k; L[i] = A[k] + (A[k + 1] - A[k]) * f; R[i] = B[k] + (B[k + 1] - B[k]) * f; } this.frac = this.frac + n * p - need; this.h = [A.slice(need, need + 2), B.slice(need, need + 2)]; this.i += n;
  }
  async read(n, L, R) { await this.raw(n, L, R); if (this.c) this.c.run(L, R); if (this.v) this.v.run(L, R); }
}

/** Everything that sounds in a film. */
export function things(p) {
  const l = [], total = filmSeconds(p), pl = places(p), talk = [], row = (r, a) => a[r] || {};
  pl.forEach((q, i) => { const c = p.clips[q.index], m = mediaOf(p, c.media); if (c.kind !== "video" || !c.sound || !(c.volume > 0) || p.main.muted || !m?.sound) return; talk.push([q.start, q.end]); l.push({ id: c.id, media: c.media, start: q.start, end: Math.min(total, q.end), from: c.from, speed: c.speed, map: c.bend ? t => sourceAt(c, t) : null, volume: c.volume, up: Math.max(0.006, c.fadeIn, i ? pl[i - 1].join : 0), down: Math.max(0.006, c.fadeOut, q.join), clean: c.clean, tune: c.tune }); });
  for (const x of p.layers) { const c = x.clip, m = mediaOf(p, c.media); if (c.kind !== "video" || !c.sound || !(c.volume > 0) || row(x.row, p.above).muted || !m?.sound) continue; l.push({ id: c.id, media: c.media, start: x.start, end: Math.min(total, layerEnd(x)), from: c.from, speed: c.speed, map: c.bend ? t => sourceAt(c, t) : null, volume: c.volume, up: Math.max(0.006, c.fadeIn), down: Math.max(0.006, c.fadeOut), clean: c.clean, tune: c.tune }); }
  for (const s of p.sounds) if (s.voice && !row(s.row, p.below).muted) talk.push([s.start, soundEnd(s)]); talk.sort((a, b) => a[0] - b[0]);
  for (const s of p.sounds) { if (!(s.volume > 0) || row(s.row, p.below).muted || s.start >= total) continue; l.push({ id: s.id, media: s.media, start: s.start, end: Math.min(total, soundEnd(s)), from: s.from, speed: s.speed, volume: s.volume, up: Math.max(0.006, s.fadeIn), down: Math.max(0.006, s.fadeOut), clean: s.clean, tune: s.tune, talk: s.gives && !s.voice ? talk : null }); }
  return l.filter(x => x.end - x.start > 0.01);
}
const level = (x, t) => { let v = x.volume * clamp((t - x.start) / x.up, 0, 1) * clamp((x.end - t) / x.down, 0, 1); if (x.talk) { let d = 0; for (const [a, b] of x.talk) { if (a - TURN > t) break; const u = Math.min((t - (a - TURN)) / TURN, (b + TURN - t) / TURN); if (u > d) d = u; } v *= 1 - (1 - QUIET) * Math.min(1, d); } return v; };
/** Only what is heard; when it is the same, nothing has to be started again. */
export const soundKey = p => JSON.stringify(things(p).map(x => [x.id, x.media, x.start, x.end, x.from, x.speed, x.volume, x.up, x.down, x.clean, x.tune, x.talk, x.map ? [x.map(0.3), x.map(1), x.map((x.end - x.start) / 2)] : 0]));

export class Mix {
  constructor(p, lib) { this.lib = lib; this.p = p; this.l = things(p).map(x => ({ x, v: null })); this.at = 0; }
  get empty() { return !this.l.length; }
  seek(t) { this.at = Math.round(t * RATE); this.l.forEach(q => { q.v = null; }); }
  /** The next `n` numbers of both sides. */
  async next(n) {
    const L = new Float32Array(n), R = new Float32Array(n), a = this.at, b = a + n; this.at = b;
    for (const q of this.l) {
      const s = Math.round(q.x.start * RATE), e = Math.round(q.x.end * RATE); if (e <= a || s >= b) { if (e <= a) q.v = null; continue; }
      if (!q.v) { const m = mediaOf(this.p, q.x.media), as = this.lib.get(q.x.media) || (await this.lib.ensure(m)); if (!as || !(await as.open.catch(() => null)) || !as.hasSound) { q.x.end = -1; continue; } q.v = new Player1(q.x, as); await q.v.seek(Math.max(0, a - s)); }
      const lo = Math.max(a, s), hi = Math.min(b, e), z = hi - lo, x = new Float32Array(z), y = new Float32Array(z); await q.v.read(z, x, y); const o = lo - a, ST = 64; let g0 = level(q.x, lo / RATE); for (let i = 0; i < z; i += ST) { const w = Math.min(ST, z - i), g1 = level(q.x, (lo + i + w) / RATE), d = (g1 - g0) / w; for (let k = 0; k < w; k++) { const g = g0 + d * k; L[o + i + k] += x[i + k] * g; R[o + i + k] += y[i + k] * g; } g0 = g1; }
    }
    for (const d of [L, R]) for (let i = 0; i < n; i++) { const v = d[i], m = Math.abs(v); if (m > 0.85) d[i] = Math.sign(v) * (0.85 + 0.15 * Math.tanh((m - 0.85) / 0.15)); } return [L, R];
  }
}
export { clipSeconds, soundSeconds };
