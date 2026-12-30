// Small pictures for the lists: colours, effects and transitions are shown on the film that is being made.
import { Painter } from "@cut/gl";
import { newClip, newProject, mediaOf, sourceAt, places } from "@cut/model";
import { seen } from "@cut/ui";
import { liveCode } from "@cut/live";

const W = 224, H = 126, load = u => new Promise(r => { const i = new Image(); i.onload = () => r(i); i.onerror = () => r(null); i.src = u; });
export class Thumbs {
  constructor(app) { this.app = app; this.key = ""; this.tex = {}; this.samples = Promise.all(["a", "b"].map(n => load(`${app.base}img/sample-${n}.webp?v=${app.pack}`))).then(l => { this.own = l; }); }
  get paint() { if (!this.p) { const c = document.createElement("canvas"); c.width = W; c.height = H; this.p = new Painter(c, { keep: true, tables: id => this.app.tables.get(id) }); } return this.p; }
  /** The picture of a clip that is already in memory. */
  pic(c) { if (!c || (c.kind !== "video" && c.kind !== "photo")) return null; const m = mediaOf(this.app.doc.p, c.media); if (!m || (m.path.startsWith("cut:") && !/^cut:(place|photo)\//.test(m.path))) return null; const s = this.app.lib.strip(m), i = c.kind === "photo" ? 0 : Math.min(s.n - 1, Math.max(0, Math.floor(sourceAt(c, 0.5) / s.step))); return s.list[i] || s.list.find(Boolean) || null; }
  /** Takes the chosen clip and the one after it. Tells whether they are others than before. */
  base() {
    const a = this.app, p = a.doc.p, l = places(p).map(q => p.clips[q.index]), f = a.do.films()[0], c = f?.x || l[0], i = Math.max(0, l.indexOf(c)), A = this.pic(c) || null, B = this.pic(l[a.joint != null ? a.joint + 1 : i + 1]) || null, first = a.joint != null ? this.pic(l[a.joint]) : A, x = first || this.own?.[0], y = B && B !== first ? B : this.own?.[1]; const n = [x, y].map(v => v?._n || (v ? (v._n = ++this.count || (this.count = 1)) : 0)).join("|");
    if (n === this.key || !x || !y) return false; this.key = n; for (const [k, v] of [["a", x], ["b", y]]) this.tex[k] = this.paint.upload(v, v.naturalWidth || v.width, v.naturalHeight || v.height, this.tex[k]); return true;
  }
  clip(k, o = {}) { const t = this.tex[k]; return newClip({ kind: "photo", media: k, width: t.w, height: t.h, to: 2, fill: true, ...o }); }
  shoot(canvas, clips, t) { if (canvas.width !== W) { canvas.width = W; canvas.height = H; } if (!this.tex.a) return; this.paint.frame(newProject({ clips }), t, c => this.tex[c.media]); canvas.getContext("2d").drawImage(this.paint.canvas, 0, 0); }
  look(canvas, id) { if (this.tex.a) this.shoot(canvas, [this.clip("a", id ? { look: id } : {})], 1); }
  table(canvas, id) { if (this.tex.a) this.shoot(canvas, [this.clip("a", { table: id })], 1); }
  effect(canvas, id, t = 1.3) { if (this.tex.a) this.shoot(canvas, [this.clip("a", { effect: id, effectAmount: 60, to: 60 })], t); }
  join(canvas, id, u = { black: 0.3, white: 0.3, flash: 0.24 }[id] || 0.45) { if (this.tex.a) this.shoot(canvas, [this.clip("a", { join: { kind: id, seconds: 1 } }), this.clip("b")], 1 + u); }
  /** A background that moves, `t` seconds after its beginning. Gives false as long as its program is not ready. */
  live(canvas, q, t = 1.4) {
    if (!this.paint.warm("live." + q.id, liveCode(q.id))) return false; if (canvas.width !== W) { canvas.width = W; canvas.height = H; }
    this.paint.frame(newProject({ clips: [newClip({ kind: "color", live: q, to: 3600 })] }), t, () => null); canvas.getContext("2d").drawImage(this.paint.canvas, 0, 0); return true;
  }
  /** One that lies over the film. */
  over(canvas, q, t = 1.4) { if (!this.tex.a || !this.paint.warm("live." + q.id, liveCode(q.id))) return false; if (canvas.width !== W) { canvas.width = W; canvas.height = H; } this.paint.frame(newProject({ clips: [this.clip("a", { to: 3600 })], layers: [{ start: 0, row: 0, clip: newClip({ kind: "color", live: q, blend: "screen", to: 3600 }) }] }), t, c => this.tex[c.media]); canvas.getContext("2d").drawImage(this.paint.canvas, 0, 0); return true; }
  /** The same as a picture that is kept, for the timeline. */
  piece(q) { const k = [q.id, q.c, q.seed].join(), l = (this.pieces = this.pieces || new Map()); let c = l.get(k); if (c) return c; c = document.createElement("canvas"); if (!this.live(c, { ...q, at: 0, pace: 1 }, 1.4)) return null; if (l.size > 80) l.delete(l.keys().next().value); l.set(k, c); return c; }
  /** Plays a small picture as long as the mouse is over it. */
  alive(el, canvas, f, still) { let raf = 0; el.addEventListener("pointerenter", e => { if (e.pointerType !== "mouse" || this.app.player.playing) return; const t0 = performance.now(); let last = 0; const go = n => { raf = requestAnimationFrame(go); if (n - last < 30) return; last = n; f(canvas, (n - t0) / 1000); }; raf = requestAnimationFrame(go); }); el.addEventListener("pointerleave", () => { if (raf) { cancelAnimationFrame(raf); raf = 0; still(); } }); }
  /** Asks all pictures of a list to be drawn again when they come into view. */
  again(el) { this.samples.then(() => { this.base(); el.querySelectorAll("canvas.live").forEach(c => { seen.unobserve(c); seen.observe(c); }); }); }
}
