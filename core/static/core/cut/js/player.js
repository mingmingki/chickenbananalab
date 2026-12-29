// Shows a film while it is being made: the picture on the canvas, the sound from the loudspeaker, both on one clock.
import { Painter } from "@cut/gl";
import { Library, Reader, RATE } from "@cut/media";
import { Mix, soundKey } from "@cut/audio";
import { ring } from "@cut/ui";
import { places, filmSeconds, filmSize, sourceAt, clipSeconds, layerEnd, mediaOf, frameTime, clamp } from "@cut/model";
import { onFont, loadFonts } from "@cut/letters";

const MANY = Math.min(screen.width, screen.height) < 600 ? 10 : 40;
/** The pictures of all clips for one painter. The player and the export each have their own. */
export class Pictures {
  constructor(painter, lib) { this.p = painter; this.lib = lib; this.readers = new Map(); this.photos = new Map(); this.extra = null; }
  photo(id) { const a = this.lib.get(id), x = this.photos.get(id); const now = performance.now(); if (x && x.of === a) { x.seen = now; return x; } if (!a?.image) return null; if (x) this.p.drop(x); const t = this.p.upload(a.image, a.image.width, a.image.height, null, true); t.of = a; t.seen = now; this.photos.set(id, t); if (this.photos.size > MANY) this.fewer(now); return t; }
  /** A film of many photos: those that were not seen for a while leave the memory of the graphics card. */
  fewer(now) { for (const [k, x] of [...this.photos].sort((a, b) => a[1].seen - b[1].seen).slice(0, this.photos.size - MANY)) if (now - x.seen > 1500) { this.p.drop(x); this.photos.delete(k); } }
  reader(c) { const a = this.lib.get(c.media); let r = this.readers.get(c.id); if (r && r.a !== a) { r.close(); this.readers.delete(c.id); r = null; } if (!r && a?.video) { r = new Reader(a, this.p); this.readers.set(c.id, r); } if (r) this.extra?.attach?.(r, c); return r; }
  at(c, t) { return clamp(sourceAt(c, t), 0, Math.max(0, c.to - 0.0008)); }
  /** What is ready now. With `run` the queue goes on. */
  now(c, t, run) { if (c.kind === "photo") { const x = this.photo(c.media); return x && this.extra ? this.extra.dress(x, c, t, 0) : x; } if (c.kind !== "video") return null; const r = this.reader(c); if (!r) return null; const s = this.at(c, t), x = run ? r.want(s) : r.tex; return x && this.extra ? this.extra.dress(x, c, t, s) : x; }
  async exact(c, t) { if (c.kind === "photo") { if (!this.lib.get(c.media)?.image) await this.lib.ensure(this.media?.(c.media)); this.photo(c.media); await this.extra?.ready?.(c); return; } if (c.kind !== "video") return; if (!this.lib.get(c.media)) await this.lib.ensure(this.media?.(c.media)); else await this.lib.get(c.media).open.catch(() => null); const r = this.reader(c); if (r) { await r.exact(this.at(c, t)); await this.extra?.ready?.(c); } }
  /** Closes what nobody needs. */
  sweep(ids, age = 2500) { const t = performance.now(); for (const [k, r] of this.readers) if (!ids.has(k) && (age === 0 || t - r.used > age)) { r.close(); this.readers.delete(k); } }
  close() { this.readers.forEach(r => r.close()); this.readers.clear(); this.photos.forEach(x => this.p.drop(x)); this.photos.clear(); }
}
/** The films and photos that are seen between two moments, with the time inside each. */
export function onScreen(p, t, pl = places(p), ahead = 0) {
  const l = []; if (!p.main.hidden) for (const q of pl) if (t < q.end && t + ahead >= q.start - 1e-6) l.push([p.clips[q.index], Math.max(0, t - q.start)]); if (!l.length && !ahead && pl.length && t >= pl[pl.length - 1].end - 1e-6 && !p.main.hidden) { const q = pl[pl.length - 1]; l.push([p.clips[q.index], q.end - q.start - 1e-4]); }
  for (const x of p.layers) if (!p.above[x.row]?.hidden && t < layerEnd(x) - 1e-6 && t + ahead >= x.start - 1e-6 && (x.clip.kind === "video" || x.clip.kind === "photo")) l.push([x.clip, Math.max(0, t - x.start)]); return l;
}

export class Player extends EventTarget {
  constructor(canvas, lib, doc) {
    super(); this.canvas = canvas; this.lib = lib; this.doc = doc; this.painter = new Painter(canvas, { keep: true, tables: id => this.tables?.get(id) }); this.pics = new Pictures(this.painter, lib); this.pics.media = id => mediaOf(this.doc.p, id); this.t = 0; this.playing = false; this.volume = 1; this.short = 720; this.without = null; this.size(); this.refresh = this.refresh.bind(this); onFont(() => this.refresh()); lib.addEventListener("open", this.refresh); this.rate = 1;
  }
  get p() { return this.doc.p; }
  get seconds() { return this.long ?? (this.long = filmSeconds(this.p)); }
  size(short = this.short) { this.short = short; const [w, h] = filmSize(this.p, short); if (this.canvas.width !== w || this.canvas.height !== h) { this.canvas.width = w; this.canvas.height = h; return true; } return false; }
  open(doc) { this.pause(); this.pics.close(); this.doc = doc; this.t = 0; this.changed(true); }
  /** The film has changed. */
  changed(all) {
    this.long = null; this.pl = null; this.size(); loadFonts(this.p); if (this.playing && !this.scrub) { const k = soundKey(this.p); if (k !== this.key) { this.key = k; this.again(); } } else { if (this.t > this.seconds) this.t = this.seconds; this.refresh(); }
    const ids = new Set([...this.p.clips.map(c => c.id), ...this.p.layers.map(l => l.clip.id)]); for (const [k, r] of this.pics.readers) if (!ids.has(k)) { r.close(); this.pics.readers.delete(k); } if (all) for (const m of this.p.media) this.lib.ensure(m);
  }
  refresh() { if (this.playing) return; this.stale = true; this.still(); }
  tell(n) { this.dispatchEvent(new Event(n)); }
  seek(t, from) { t = clamp(t, 0, this.seconds); if (this.playing) { this.t = t; this.again(); this.tell("time"); return; } if (t === this.t && !this.stale) return; this.t = t; this.stale = true; this.still(); if (from !== "quiet") this.tell("time"); }
  get where() { return this.pl || (this.pl = places(this.p)); }
  draw(t, run) { this.painter.frame(this.p, t, (c, at) => this.pics.now(c, at, run), { places: this.where, last: true, without: this.without }); }
  async still() {
    if (this.stilling) return; this.stilling = true; try { while (this.stale && !this.playing) { this.stale = false; const t = this.t, l = onScreen(this.p, t, this.where); let ready = true; for (const [c, at] of l) if (c.kind === "video") { const r = this.pics.readers.get(c.id); if (!r || !r.tex) ready = false; } else if (!this.pics.photos.has(c.media)) ready = false; if (ready) this.draw(t); await Promise.all(l.map(([c, at]) => this.pics.exact(c, at).catch(() => {}))); if (this.playing) break; if (this.t === t || !this.stale) this.draw(this.t === t ? t : this.t); this.pics.sweep(new Set(l.map(x => x[0].id))); this.tell("drawn"); } } catch (e) { console.error(e); } this.stilling = false; if (this.stale && !this.playing) this.still();
  }
  sound() { if (!this.ctx) { ring("playback"); const A = window.AudioContext || window.webkitAudioContext; this.ctx = new A({ sampleRate: RATE, latencyHint: "interactive" }); this.out = this.ctx.createGain(); this.eye = this.ctx.createAnalyser(); this.eye.fftSize = 1024; this.out.connect(this.eye); this.eye.connect(this.ctx.destination); } if (this.ctx.state !== "running") this.ctx.resume(); return this.ctx; }
  async play(to) {
    if (this.playing) return; if (!(this.seconds > 0)) return; const c = this.sound(); if (this.t >= this.seconds - 0.03) this.t = 0; this.stop = to; this.playing = true; this.lib.calm = true; this.key = soundKey(this.p); this.tell("play"); this.begin();
  }
  async begin() {
    const run = (this.run = {}), c = this.ctx, t = this.t; this.nodes?.forEach(n => { try { n.stop(); } catch {} }); this.nodes = new Set(); const mix = new Mix(this.p, this.lib); mix.seek(t); const first = mix.next(RATE / 5).catch(() => null), l = onScreen(this.p, t, this.where); this.waiting = setTimeout(() => this.tell("wait"), 350);
    await Promise.all([first, ...l.map(([x, at]) => this.pics.exact(x, at).catch(() => {}))]); clearTimeout(this.waiting); if (run !== this.run) return; this.out.gain.cancelScheduledValues(0); this.out.gain.value = this.volume; this.tell("go");
    let n = 0; const base = { at: c.currentTime + 0.05, t }; this.base = base; const put = d => { if (!d) return; const [L, R] = d, b = c.createBuffer(2, L.length, RATE); b.copyToChannel(L, 0); b.copyToChannel(R, 1); const s = c.createBufferSource(); s.buffer = b; s.connect(this.out); let when = base.at + n / RATE; if (when < c.currentTime) { base.at += c.currentTime - when + 0.03; when = base.at + n / RATE; } s.start(when); n += L.length; this.nodes.add(s); s.onended = () => this.nodes.delete(s); }; put(await first);
    (async () => { while (run === this.run && this.playing) { if (base.at + n / RATE - c.currentTime > 0.7 || t + n / RATE > this.seconds + 0.3) { await new Promise(r => setTimeout(r, 40)); continue; } const d = await mix.next(RATE / 5).catch(() => null); if (run !== this.run) return; put(d || [new Float32Array(RATE / 5), new Float32Array(RATE / 5)]); } })();
    const step = () => { if (run !== this.run || !this.playing) return; const lag = Math.min(0.12, c.outputLatency || c.baseLatency || 0), now = base.t + Math.max(0, c.currentTime - base.at - lag), end = Math.min(this.seconds, this.stop ?? Infinity); if (now >= end) { this.t = end; this.pause(); return; } this.t = Math.max(this.t, now); this.draw(this.t, true); for (const [x] of onScreen(this.p, this.t + 0.001, this.where, 1.2)) { const f = this.where.find(q => q.id === x.id), s = f ? f.start : this.p.layers.find(q => q.clip === x)?.start; if (s > this.t) { if (x.kind === "video") this.pics.reader(x)?.want(this.pics.at(x, 0)); else this.pics.photo(x.media); } } if (++this.count % 60 === 0) this.pics.sweep(new Set(onScreen(this.p, this.t, this.where, 1.5).map(x => x[0].id))); this.tell("time"); this.raf = requestAnimationFrame(step); }; this.count = 0; this.raf = requestAnimationFrame(step);
  }
  again() { cancelAnimationFrame(this.raf); this.begin(); }
  pause() { if (!this.playing) return; this.playing = false; this.run = null; this.lib.calm = false; clearTimeout(this.waiting); cancelAnimationFrame(this.raf); const c = this.ctx; this.out.gain.setTargetAtTime(0, c.currentTime, 0.008); const l = this.nodes; setTimeout(() => l?.forEach(n => { try { n.stop(); } catch {} }), 60); this.t = frameTime(this.p, this.t); this.stale = true; this.tell("pause"); this.tell("time"); this.still(); }
  toggle() { if (this.playing) this.pause(); else this.play(); }
  loud(v) { this.volume = v; if (this.out && this.playing) this.out.gain.value = v; }
  /** A small picture of the film at a moment, for the list of films. */
  async poster(t, short = 360) { const c = document.createElement("canvas"), [w, h] = filmSize(this.p, short); c.width = w; c.height = h; if (!this.playing) { const g = c.getContext("2d"); g.imageSmoothingQuality = "high"; g.drawImage(this.canvas, 0, 0, w, h); } return new Promise(r => c.toBlob(r, "image/jpeg", 0.8)); }
  dispose() { this.pause(); this.pics.close(); this.painter.dispose(); this.ctx?.close(); }
}
export { clipSeconds, Library };
