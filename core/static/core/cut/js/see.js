// Looks at films: people, faces, movement. Everything happens in this browser; no picture is sent anywhere.
import { Painter, QUART } from "@cut/gl";
import * as S from "@cut/shaders";
import { Pictures, onScreen } from "@cut/player";
import { store, Trouble } from "@cut/media";
import { VideoSampleSink } from "mediabunny";
import { Grey, between, apart, calmWay, calmAt, Eye, calm, fewKeys } from "@cut/flow";
import { clamp, tick, pose, copy, newProject, newClip, places, filmSeconds, filmSize, ratio as filmRatio, clipSeconds, seenSize, mediaOf, isOwn, isFilm, LEAST } from "@cut/model";

const rest = () => new Promise(r => setTimeout(r, 0)), stopped = s => { if (s?.aborted) throw new DOMException("그만둠", "AbortError"); };
const board = (w, h) => { const c = document.createElement("canvas"); c.width = w; c.height = h; return c; };

// ---- the helpers that know people and faces; loaded when somebody asks for them
const kits = {}; let lib = null;
async function kit(app, name) {
  return kits[name] || (kits[name] = (async () => {
    const at = `${app.conf.base}vendor/vision/`, v = `?v=${app.pack}`, V = await (lib = lib || import("@mediapipe/tasks-vision")), files = { wasmLoaderPath: at + "vision_wasm_internal.js" + v, wasmBinaryPath: at + "vision_wasm_internal.wasm" + v }, make = async delegate => { const o = f => ({ baseOptions: { modelAssetPath: at + f + v, delegate }, runningMode: "IMAGE" }); return name === "face" ? V.FaceDetector.createFromOptions(files, { ...o("blaze_face_full_range.tflite"), minDetectionConfidence: 0.45, minSuppressionThreshold: 0.3 }) : name === "near" ? V.FaceDetector.createFromOptions(files, { ...o("blaze_face_short_range.tflite"), minDetectionConfidence: 0.5, minSuppressionThreshold: 0.3 }) : V.ImageSegmenter.createFromOptions(files, { ...o(name === "wide" ? "selfie_segmenter_landscape.tflite" : "selfie_segmenter.tflite"), outputConfidenceMasks: true, outputCategoryMask: false }); };
    return make("CPU"); // as quick as the graphics chip for these small models, and Safari needs up to 20 s to get the chip ready
  })().catch(e => { delete kits[name]; lib = null; console.error(e); throw new Trouble("사람을 찾는 도구를 불러오지 못했습니다. 인터넷 연결을 확인하고 다시 해 주세요."); }));
}

// ---- a person without the background
class People {
  constructor(plain, wide) { this.plain = plain; this.wide = wide; this.cv = board(16, 16); this.g = this.cv.getContext("2d"); }
  static async make(app) { const [a, b] = await Promise.all([kit(app, "plain"), kit(app, "wide")]); return new People(a, b); }
  /** Where people are, 0 to 1, in the upright picture. `old` is the mask of the frame before: edges tremble less with it. */
  mask(img, iw, ih, turn = 0, old, ts = 0) {
    const [W, H] = turn % 2 ? [ih, iw] : [iw, ih], k = 320 / Math.max(W, H), w = Math.max(16, Math.round(W * k)), h = Math.max(16, Math.round(H * k)), g = this.g; if (this.cv.width !== w || this.cv.height !== h) { this.cv.width = w; this.cv.height = h; } g.save(); g.translate(w / 2, h / 2); g.rotate((turn * Math.PI) / 2); const [a, b] = turn % 2 ? [h, w] : [w, h]; g.drawImage(img, -a / 2, -b / 2, a, b); g.restore();
    const r = (W / H > 1.2 ? this.wide : this.plain).segment(this.cv), l = r.confidenceMasks, m = l[l.length - 1], f = m.getAsFloat32Array().slice(), mw = m.width, mh = m.height; r.close(); if (old && old.w === mw && old.h === mh && ts > old.ts && ts - old.ts < 0.12) for (let i = 0; i < f.length; i++) { const d = Math.abs(f[i] - old.f[i]), u = d > 0.5 ? 0 : 0.45 * (1 - d * 2); f[i] = f[i] * (1 - u) + old.f[i] * u; } const d = new Uint8Array(f.length); for (let i = 0; i < f.length; i++) d[i] = f[i] * 255; return { f, d, w: mw, h: mh, ts };
  }
}
const lay = (p, m, old) => { const gl = p.gl, x = old || p.texture(m.w, m.h); gl.bindTexture(gl.TEXTURE_2D, x.tex); gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, m.w, m.h, 0, gl.RED, gl.UNSIGNED_BYTE, m.d); x.w = m.w; x.h = m.h; return x; };

/** What the pictures of a film get besides their colours: masks of people and a calm place. One for every painter. */
export class Extra {
  constructor(app, painter, people) { this.app = app; this.p = painter; this.people = people; this.ways = new Map(); }
  attach(r, c) {
    if (!c.back || !this.people) { r.onframe = null; if (r.mask) { this.p.drop(r.mask); r.mask = null; r.was = null; if (r.tex) r.tex.mask = null; } return; }
    if (!r.onframe) { r.onframe = (f, q, ts) => { try { q.was = this.people.mask(f, f.displayWidth, f.displayHeight, q.a.turn, q.was, ts); q.mask = lay(this.p, q.was, q.mask); } catch (e) { console.warn(e); } }; if (r.tex && !r.mask) { r.stop(); r.ts = -1; r.last = -1; } }
  }
  dress(x, c) {
    if (c.kind === "photo" && c.back && this.people && !x.mask) { const i = x.of.image; x.mask = lay(this.p, this.people.mask(i, i.width, i.height)); }
    if (c.kind === "video") { const a = this.app.lib.get(c.media), k = a ? a.width / a.height : 1, w = c.steady > 0 ? this.way(c, k) : null; x.calm = w ? calmAt(w, x.ts, k) : null; } return x;
  }
  way(c, k) { const key = `${c.media}|${c.from}|${c.to}|${c.steady}`, old = this.ways.get(c.id); if (old && old.key === key) return old.w; const l = rows(c); if (!l) return old?.w || null; const w = calmWay(l, c.steady, k); this.ways.set(c.id, { key, w }); return w; }
}
export const wants = p => [...p.clips, ...p.layers.map(l => l.clip)].filter(c => c.back || (c.kind === "video" && c.steady > 0));
/** For an export: everything is there before the first picture is drawn. */
export async function extra(app, painter, p, signal) { const l = wants(p); if (!l.length) return null; const people = l.some(c => c.back) ? await People.make(app) : null; await measure(app, p, null, signal); return new Extra(app, painter, people); }
/** For the preview: brings what is missing, then draws again. */
export async function tend(app) {
  const p = app.doc.p, l = wants(p), P = app.player; if (!l.length) return; const need = l.some(c => c.back); if (!P.pics.extra) P.pics.extra = new Extra(app, P.painter, null); const x = P.pics.extra; if (need && !x.people) { x.people = await People.make(app); P.pics.readers.forEach(r => { r.onframe = null; }); P.refresh(); } if (missing(p, app.lib).length && !app.measuring) { app.measuring = true; try { await measure(app, p); } catch (e) { console.warn(e); } app.measuring = false; P.refresh(); }
}

// ---- trembling
const PIECE = 10, moves = new Map(), partsOf = c => { const a = Math.floor(Math.max(0, c.from) / PIECE), b = Math.floor(Math.max(0, c.to - 0.001) / PIECE); return Array.from({ length: b - a + 1 }, (_, i) => a + i); };
const rows = c => { const m = moves.get(c.media); if (!m) return null; const l = []; for (const i of partsOf(c)) { if (!m[i]) return null; for (let k = 0; k < m[i].length; k += 6) { const at = m[i][k]; if (at > c.from - 0.05 && at < c.to + 0.05) l.push(m[i].subarray(k, k + 6)); } } return l; };
const missing = (p, lib) => { const l = [], had = new Set(); for (const c of wants(p)) if (c.kind === "video" && c.steady > 0 && !lib.lost.has(c.media)) for (const i of partsOf(c)) { const k = c.media + "|" + i; if (!moves.get(c.media)?.[i] && !had.has(k)) { had.add(k); l.push([c.media, i]); } } return l; };
/** Measures how the camera moved in every film that needs it. What was measured once is kept. */
export async function measure(app, p, on, signal) {
  for (const id of new Set(missing(p, app.lib).map(x => x[0]))) if (!moves.has(id)) moves.set(id, (await store.get("waves", "move|" + id).catch(() => null)) || {}); const l = missing(p, app.lib); if (!l.length) return; const look = new Look(); let done = 0;
  try { for (const [id, part] of l) {
    const a = app.lib.get(id) || (await app.lib.ensure(mediaOf(p, id))); await a?.open.catch(() => null); if (!a?.video) { moves.get(id)[part] = new Float64Array(0); continue; } const from = part * PIECE, to = Math.min(a.length, from + PIECE), k = 480 / Math.max(a.width, a.height), w = Math.max(32, Math.round(a.width * k) & ~3), h = Math.max(32, Math.round(a.height * k) & ~3), out = []; let last = null, n = 0;
    for await (const s of new VideoSampleSink(a.video).samples(Math.max(0, from - 0.35), to)) { const at = s.timestamp, f = s.toVideoFrame(); let g; try { g = Grey.of(look.read(f, f.displayWidth, f.displayHeight, a.turn, w, h), w, h); } finally { f.close(); s.close(); } stopped(signal); const m = last && between(last, g); if (at >= from - 1e-4 && at < from + PIECE - 1e-4) out.push(at, m?.x || 0, m?.y || 0, m?.turn || 0, m?.grow || 0, !m && last && apart(last, g) > 22 ? 1 : 0); last = g; if (++n % 4 === 0) { on?.((done + clamp((at - from) / Math.max(0.1, to - from), 0, 1)) / l.length); await rest(); } }
    const m = moves.get(id); m[part] = Float64Array.from(out); store.put("waves", "move|" + id, m).catch(() => {}); done++;
  } } finally { look.close(); }
}
/** Makes frames small and gives their numbers. */
export class Look {
  constructor() { this.p = new Painter(board(16, 16)); }
  read(img, iw, ih, turn, w, h) { const p = this.p, gl = p.gl; this.t = p.upload(img, iw, ih, this.t, true); const o = p.rt(w, h), d = new Uint8Array(w * h * 4); p.run("film", S.FILM, o, { T: this.t, U: QUART[turn % 4], A: 1, plain: 1 }); gl.bindFramebuffer(gl.FRAMEBUFFER, o.fb); gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, d); p.sweep(); return d; }
  close() { this.p.dispose(); }
}

// ---- moments of the finished film, to be looked at
/** Only the films and photos: words, shapes, stickers and what already covers something would be in the way. */
const bare = p => { const q = copy(p), k = c => { c.sound = false; delete c.back; }; q.titles = []; q.sounds = []; q.layers = q.layers.filter(l => isFilm(l.clip) && l.clip.kind !== "color" && !isOwn(mediaOf(p, l.clip.media) || { path: "" })); q.clips.forEach(k); q.layers.forEach(l => k(l.clip)); return q; };
export class Film {
  constructor(app, p, w, h) { this.p = p; this.w = w; this.h = h; this.canvas = board(w, h); this.painter = new Painter(this.canvas, { keep: true, tables: id => app.tables.get(id) }); this.pics = new Pictures(this.painter, app.lib); this.pics.media = id => mediaOf(p, id); this.pl = places(p); this.long = filmSeconds(p); this.px = new Uint8Array(w * h * 4); this.app = app; this.n = 0; }
  static async make(app, p, w, h, signal) { const f = new Film(app, p, w, h); f.calm = app.lib.calm; app.lib.calm = true; try { f.pics.extra = await extra(app, f.painter, p, signal); } catch (e) { f.close(); throw e; } return f; }
  async at(t) { const l = onScreen(this.p, t, this.pl); await Promise.all(l.map(([c, at]) => this.pics.exact(c, at).catch(() => {}))); this.painter.frame(this.p, t, (c, at) => this.pics.now(c, at), { places: this.pl, last: true }); if (++this.n % 30 === 0) this.pics.sweep(new Set(l.map(x => x[0].id)), 0); return this.canvas; }
  grey() { const { w, h, px } = this, gl = this.painter.gl; gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px); const d = new Float32Array(w * h); for (let y = 0; y < h; y++) { let j = (h - 1 - y) * w * 4; for (let i = y * w, e = i + w; i < e; i++, j += 4) d[i] = px[j] * 0.299 + px[j + 1] * 0.587 + px[j + 2] * 0.114; } return new Grey(w, h, d); }
  close() { this.app.lib.calm = this.calm; this.pics.close(); this.painter.dispose(); }
}
const sized = (p, long) => { const r = filmRatio(p); return filmSize(p, r >= 1 ? long / r : long * r); };
/** Moments at which the picture may jump, and those at which another film begins. */
const jumpsOf = p => { const l = places(p); return l.slice(1).map((q, i) => q.start + l[i].join / 2); }, scenesOf = p => jumpsOf(p).filter((_, i) => p.clips[i].kind !== p.clips[i + 1].kind || p.clips[i].media !== p.clips[i + 1].media);

// ---- faces
const over = (a, b) => { const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y); if (w <= 0 || h <= 0) return 0; const s = w * h; return s / (a.w * a.h + b.w * b.h - s); };
const inside = (a, b) => { const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y); return w <= 0 || h <= 0 ? 0 : (w * h) / Math.min(a.w * a.h, b.w * b.h); };
export class Faces {
  constructor(far, near) { this.far = far; this.near = near; this.cv = board(384, 384); this.g = this.cv.getContext("2d"); }
  static async make(app) { const [a, b] = await Promise.all([kit(app, "face"), kit(app, "near")]); return new Faces(a, b); }
  /** Faces in a part of a picture, in points of the whole. */
  part(img, x, y, w, h, least = 0.5, near) { const k = 384 / Math.max(w, h), a = Math.round(w * k), b = Math.round(h * k), g = this.g; g.fillStyle = "#000"; g.fillRect(0, 0, 384, 384); g.drawImage(img, x, y, w, h, 0, 0, a, b); return (near ? this.near : this.far).detect(this.cv).detections.map(d => ({ sure: d.categories[0]?.score || 0, x: x + d.boundingBox.originX / k, y: y + d.boundingBox.originY / k, w: d.boundingBox.width / k, h: d.boundingBox.height / k, eyes: d.keypoints?.slice(0, 3) })).filter(d => d.sure >= least && d.w > 4); }
  /** All faces, in parts of the picture. `known`: where faces were just now. `deep`: 0 a quick look, 1 also in halves, 2 also far away. */
  find(img, W, H, known = [], deep = 2) {
    const short = Math.min(W, H), l = this.part(img, 0, 0, W, H, 0.6); l.push(...this.part(img, 0, 0, W, H, 0.6, true)); for (const b of known) { const s = clamp(Math.max(b.w * W, b.h * H) * 2.4, 40, short), x = clamp((b.x + b.w / 2) * W - s / 2, 0, W - s), y = clamp((b.y + b.h / 2) * H - s / 2, 0, H - s); l.push(...this.part(img, x, y, s, s, 0.5, true), ...this.part(img, x, y, s, s, 0.55)); }
    const tiles = (s, least) => { const n = Math.max(1, Math.ceil((W - s) / (s * 0.6)) + 1), m = Math.max(1, Math.ceil((H - s) / (s * 0.6)) + 1); for (let j = 0; j < m; j++) for (let i = 0; i < n; i++) l.push(...this.part(img, n > 1 ? ((W - s) * i) / (n - 1) : (W - s) / 2, m > 1 ? ((H - s) * j) / (m - 1) : (H - s) / 2, s, s, least)); }; if (deep > 0) tiles(short, 0.6); if (deep > 1) tiles(short * 0.5, 0.68);
    const out = []; for (const d of l.sort((a, b) => b.sure - a.sure)) { const b = { x: d.x / W, y: d.y / H, w: d.w / W, h: d.h / H, sure: d.sure }; if (!out.some(o => over(o, b) > 0.25 || inside(o, b) > 0.6)) out.push(b); } return out;
  }
}
const FAST = 12, portrait = (img, W, H, b) => { const s = Math.min(W, H, Math.max(b.w * W, b.h * H) * 1.7), c = board(160, 160); c.getContext("2d").drawImage(img, clamp((b.x + b.w / 2) * W - s / 2, 0, W - s), clamp((b.y + b.h / 2) * H - s / 2, 0, H - s), s, s, 0, 0, 160, 160); return c; };
/** Every face of a film with its way through the picture. A face that is turned away for a moment is followed until it is seen again. */
export async function faces(app, p, on, signal) {
  const q = bare(p), [W, H] = sized(q, 960), eyes = await Faces.make(app), film = await Film.make(app, q, W, H, signal), jumps = jumpsOf(q), scenes = scenesOf(q), n = Math.max(1, Math.floor(film.long * FAST)); let live = [], before = null, last = -1; const done = [];
  try {
    for (let i = 0; i < n; i++) {
      stopped(signal); const t = i / FAST, img = await film.at(t), jump = jumps.some(x => x > last && x <= t + 1e-6), fresh = scenes.some(x => x > last && x <= t + 1e-6), g = film.grey(), ahead = x => { const b = x.spots[x.sure], a = x.spots[Math.max(0, x.sure - 4)], d = b.at - a.at, k = d > 0.05 ? Math.min(1.5, t - b.at) / d : 0; return { ...b, x: b.x + (b.x + b.w / 2 - a.x - a.w / 2) * k, y: b.y + (b.y + b.h / 2 - a.y - a.h / 2) * k }; };
      const found = eyes.find(img, W, H, fresh ? [] : live.map(ahead), i === 0 || jump ? 2 : i % 6 === 0 ? 2 : i % 3 === 0 ? 1 : 0), pairs = []; if (!fresh) live.forEach((x, a) => { for (const b of [x.spots[x.spots.length - 1], ahead(x)]) found.forEach((f, k) => { const o = over(b, f), far = Math.hypot((b.x + b.w / 2 - f.x - f.w / 2) * W, (b.y + b.h / 2 - f.y - f.h / 2) * H) / Math.max(1, Math.max(b.w, f.w) * W), like = Math.min(b.w, f.w) / Math.max(b.w, f.w); if (jump ? o > 0.35 : (o > 0.1 || far < 0.9) && like > 0.45) pairs.push([o - far * 0.5, a, k]); }); });
      const A = new Set(), N = new Set(); for (const [, a, k] of pairs.sort((x, y) => y[0] - x[0])) { if (A.has(a) || N.has(k)) continue; A.add(a); N.add(k); const f = found[k], x = live[a]; again(x, { at: t, x: f.x, y: f.y, w: f.w, h: f.h }); x.seen = t; x.eye = null; x.hits.push(f.sure); const v = f.sure * f.w * f.h; if (v > x.best * 1.3) { x.best = v; x.image = portrait(img, W, H, f); } }
      // Not found this time: it is followed by its looks for a while, but never into another scene.
      for (let a = live.length - 1; a >= 0; a--) { if (A.has(a)) continue; const x = live[a]; if (!jump && before && t - x.seen < 2) { x.eye = x.eye || new Eye(before, x.spots[x.spots.length - 1]); const b = x.eye.next(g), mx = b && b.x + b.w / 2, my = b && b.y + b.h / 2; if (b && x.eye.sure > 0.35 && mx > 0 && mx < 1 && my > 0 && my < 1 && !found.some(f => over(f, b) > 0.3)) { x.spots.push({ at: t, x: b.x, y: b.y, w: b.w, h: b.h }); continue; } } done.push(x); live.splice(a, 1); }
      found.forEach((f, k) => { if (!N.has(k)) live.push({ spots: [{ at: t, x: f.x, y: f.y, w: f.w, h: f.h }], sure: 0, seen: t, eye: null, hits: [f.sure], best: f.sure * f.w * f.h, image: portrait(img, W, H, f) }); }); before = g; last = t; on?.((i + 1) / n); if (i % 3 === 0) await rest();
    }
  } finally { film.close(); }
  // A single picture can be a mistake; two in a row hardly ever are.
  return [...done, ...live].map(x => { while (x.spots.length > 1 && x.spots[x.spots.length - 1].at > x.seen + 0.7) x.spots.pop(); return x; }).filter(x => x.seen - x.spots[0].at >= 1.5 / FAST || film.long < 0.3).sort((a, b) => a.spots[0].at - b.spots[0].at).map((x, id) => ({ id, spots: x.spots, image: x.image, doubt: Math.max(...x.hits) < 0.76 && !eyes.part(x.image, 0, 0, 160, 160, 0.5, true).length && !eyes.part(x.image, 0, 0, 160, 160, 0.5).length, start: x.spots[0].at, end: x.spots[x.spots.length - 1].at }));
}
/** Found again. Behind something else the follower may have run away with that, so the way between is drawn anew. */
function again(x, s) { const a = x.sure, n = x.spots.length; x.spots.push(s); x.sure = n; if (n - a < 2) return; const from = x.spots[a], e = x.spots[n - 1], dx = s.x + s.w / 2 - e.x - e.w / 2, dy = s.y + s.h / 2 - e.y - e.h / 2; for (let i = a + 1; i < n; i++) { const b = x.spots[i], u = (b.at - from.at) / (s.at - from.at); if (s.at - from.at <= 1.2) for (const k of ["x", "y", "w", "h"]) b[k] = from[k] + (s[k] - from[k]) * u; else { b.x += dx * u; b.y += dy * u; } } }
const mid = l => l.slice().sort((a, b) => a - b)[l.length >> 1];
const toKeys = (l, start, off, much) => fewKeys(l, off, much).map(k => ({ at: tick(Math.max(0, k.at - start)), pose: pose({ x: k.x, y: k.y, size: Math.max(0.01, k.size), ...(k.more || {}) }), even: true }));
/** A mosaic over a whole head: a face as it is found ends at the brows and the chin. */
export function cover(f, p, soft) {
  const l = calm(f.spots), grow = 1.5, r = filmRatio(p), end = filmSeconds(p), jumps = jumpsOf(p), wide = Math.max(0.01, mid(l.map(b => b.w)) * grow), shape = clamp(mid(l.map(b => b.h / Math.max(0.001, b.w))), 0.5, 2.2), across = (wide / grow) * (r >= 1 ? r : 1);
  // Large faces need large squares: about eight for the width of a face, otherwise it can still be recognised.
  const c = newClip({ kind: "mosaic", figure: "oval", round: 1, soft, wide, tall: wide * shape * 1.12, amount: Math.round(clamp(((across / 8 - 0.008) / 0.06) * 100, 35, 100) / 5) * 5 }), low = jumps.filter(x => x <= f.start + 0.02).pop() ?? 0, high = Math.min(end, jumps.find(x => x > f.end + 0.02) ?? end), a = tick(Math.max(low, f.start - 0.2)), b = tick(Math.min(high, f.end + 0.27)); c.from = 0; c.to = Math.max(LEAST, b - a);
  c.keys = toKeys(l.map(s => ({ at: s.at, x: s.x + s.w / 2, y: s.y + s.h / 2 - wide * shape * 0.05, size: (s.w * grow) / wide })), a, 0.0025, wide); c.pose = copy(c.keys[0]?.pose || pose()); return { start: a, row: 0, clip: c };
}

// ---- anything that lies in a box
/** Follows what lies in a box at a moment, first to the end and then back to the beginning. It stops where the thing is lost or the scene changes. */
export async function chase(app, p, box, t, from, to, on, signal) {
  const q = bare(p), [W, H] = sized(q, 640), film = await Film.make(app, q, W, H, signal), jumps = jumpsOf(q), low = Math.max(from, jumps.filter(x => x <= t + 1e-3).pop() ?? 0), high = Math.min(to, film.long, jumps.find(x => x > t + 1e-3) ?? film.long), all = Math.max(0.1, high - low), D = 1 / 15, good = (b, e) => b && e.sure > 0.3 && b.w > 0.003 && b.h > 0.003 && b.x + b.w > 0.01 && b.x < 0.99 && b.y + b.h > 0.01 && b.y < 0.99, ahead = [], back = [];
  try {
    await film.at(t); const first = film.grey(); let e = new Eye(first, box); ahead.push({ at: t, ...box }); for (let s = t + D, k = 0; s < high - 1e-3; s += D, k++) { stopped(signal); await film.at(s); const b = e.next(film.grey()); if (!good(b, e)) break; ahead.push({ at: s, ...b }); on?.((s - t) / all); if (k % 4 === 0) await rest(); }
    // Films are read forwards, so the way back is walked in short pieces, each from its end.
    e = new Eye(first, box); let end = t, lost = false; while (end > low + 0.01 && !lost) { const n = Math.max(1, Math.round((end - Math.max(low, end - 1.4)) / D)), l = []; for (let k = n; k >= 1; k--) { const s = end - k * D; if (s < low - 1e-3) continue; stopped(signal); await film.at(Math.max(0, s)); l.push([s, film.grey()]); } if (!l.length) break; for (const [s, g] of l.reverse()) { const b = e.next(g); if (!good(b, e)) { lost = true; break; } back.push({ at: Math.max(0, s), ...b }); } end = l[l.length - 1][0]; on?.((high - t + t - end) / all); await rest(); }
  } finally { film.close(); } return [...back.reverse(), ...ahead];
}
/** The keys of a thing that lay over `box` and shall stay there. It grows and shrinks with what is below, but keeps its own shape. */
export function chaseKeys(l, box, ps, start, much = 0.3) { const dx = ps.x - box.x - box.w / 2, dy = ps.y - box.y - box.h / 2; return toKeys(calm(l).map(s => { const k = Math.sqrt((s.w * s.h) / Math.max(1e-9, box.w * box.h)); return { at: s.at, x: s.x + s.w / 2 + dx * k, y: s.y + s.h / 2 + dy * k, size: ps.size * k, more: { turn: ps.turn, opacity: ps.opacity } }; }), start, 0.0025, much); }

// ---- another shape for the film, with what matters in the middle
const SLOW = 8;
export const needsAim = (c, r) => { if (c.kind !== "video" && c.kind !== "photo") return false; const [w, h] = seenSize(c), a = w / h; return Math.max(a / r, r / a) > 1.06; };
/** New places for every clip of the main track that does not have the shape of the film. Gives {id: clip}. */
export async function aim(app, p, on, signal) { const r = filmRatio(p), l = p.clips.filter(c => needsAim(c, r)), all = Math.max(0.1, l.reduce((n, c) => n + clipSeconds(c), 0)), out = {}; let gone = 0; if (!l.length) return out; const eyes = await Faces.make(app), people = await People.make(app); for (const c of l) { stopped(signal); const long = clipSeconds(c), pts = await points(app, p, c, eyes, people, v => on?.((gone + long * v) / all), signal); out[c.id] = aimed(c, pts, r); gone += long; } return out; }
async function points(app, p, c, eyes, people, on, signal) {
  const k = copy(c), [sw, sh] = seenSize(c), r = sw / sh; Object.assign(k, { pose: pose(), keys: [], fill: true, enter: "none", leave: "none", loop: "none", join: { kind: "none", seconds: 0.6 }, round: 0, feather: 0, rim: 0, sound: false }); for (const x of ["key", "mould", "back"]) delete k[x]; if (c.kind === "photo") { k.to = k.from + 0.5; k.drift = "none"; }
  const W = r >= 1 ? 640 : Math.round(320 * r) * 2, H = r >= 1 ? Math.round(320 / r) * 2 : 640, q = newProject({ clips: [k], media: p.media, shape: "first" }), film = await Film.make(app, q, W, H, signal), small = board(24, 24), g2 = small.getContext("2d", { willReadFrequently: true }), half = board(96, 96), g1 = half.getContext("2d"), l = [], n = c.kind === "photo" ? 1 : Math.max(1, Math.ceil(film.long * SLOW)); let before = null, last = null, main = null, quiet = 0;
  const worth = b => b.w * b.h * (1 - 0.5 * Math.abs(b.x + b.w / 2 - 0.5)), far = (a, b) => Math.hypot(a.x + a.w / 2 - b.x - b.w / 2, a.y + a.h / 2 - b.y - b.h / 2), choose = bs => { if (!bs.length) return null; const top = bs.reduce((a, b) => (worth(b) > worth(a) ? b : a)); if (!main) return top; const same = bs.reduce((a, b) => (far(b, main) < far(a, main) ? b : a)); return far(same, main) >= Math.max(0.12, main.w * 1.2) ? top : worth(top) > worth(same) * 2.2 ? top : same; };
  g1.imageSmoothingQuality = g2.imageSmoothingQuality = "high"; try {
    for (let i = 0; i < n; i++) {
      stopped(signal); const t = Math.min(i / SLOW, film.long - 0.01), img = await film.at(t); g1.drawImage(img, 0, 0, 96, 96); g2.drawImage(half, 0, 0, 96, 96, 0, 0, 24, 24); const px = g2.getImageData(0, 0, 24, 24).data; let d = 0; if (before) { for (let z = 0; z < px.length; z++) d += Math.abs(px[z] - before[z]); d /= 24 * 24 * 3; } const g = film.grey(), fresh = !!before && d > 24 && !between(last, g), was = before; before = px; last = g; if (fresh) { main = null; quiet = 0; }
      let boxes = eyes.find(img, W, H, main?.face ? [main] : [], i === 0 || fresh || i % 8 === 0 ? 1 : 0).filter(b => b.sure > 0.55).map(b => ({ ...b, face: true })), body = false; if (!boxes.length) { const b = bodyOf(people.mask(img, W, H)); if (b) { boxes = [b]; body = true; } } const b = choose(boxes), o = l[l.length - 1];
      if (b) { main = b; quiet = 0; l.push({ at: t, x: b.x + b.w / 2, y: body ? b.y + b.h * 0.3 : b.y + b.h / 2, sure: true, fresh, face: body ? 0 : b.w }); } else { quiet++; if (quiet > 4 || !main) { main = null; if (fresh || !l.length || quiet % 4 === 1 || !o) { const e = eyeOf(px, was); l.push({ at: t, x: e.x, y: e.y, sure: false, fresh, face: 0 }); } else l.push({ ...o, at: t, sure: false, fresh, face: 0 }); } else l.push({ ...o, at: t, fresh, face: 0 }); } on?.((i + 1) / n); if (i % 3 === 0) await rest();
    }
  } finally { film.close(); } return l;
}
/** The largest person in a mask, without a few lost points at the rims. */
function bodyOf(m) { const X = new Float32Array(m.w), Y = new Float32Array(m.h); let s = 0; for (let y = 0; y < m.h; y++) for (let x = 0; x < m.w; x++) { const v = m.f[y * m.w + x]; if (v > 0.6) { X[x]++; Y[y]++; s++; } } if (s < m.w * m.h * 0.015) return null; const span = l => { let a = 0, i = 0; while (a < s * 0.04) a += l[i++]; let b = 0, j = l.length - 1; while (b < s * 0.04) b += l[j--]; return [i - 1, j + 2]; }, [x0, x1] = span(X), [y0, y1] = span(Y); let c = 0, i = 0; while (c < s / 2) c += X[i++]; const w = (x1 - x0) / m.w; return { x: clamp(i / m.w - w / 2, 0, 1 - w), y: y0 / m.h, w, h: (y1 - y0) / m.h }; }
/** What catches the eye when nobody is there: edges, strong colours, what moves, and the middle a little more. */
function eyeOf(px, was) { let sx = 0, sy = 0, s = 0; const at = (x, y) => (y * 24 + x) * 4, L = i => px[i] * 0.3 + px[i + 1] * 0.59 + px[i + 2] * 0.11, all = []; for (let y = 1; y < 23; y++) for (let x = 1; x < 23; x++) { const i = at(x, y), e = Math.abs(L(at(x + 1, y)) - L(at(x - 1, y))) + Math.abs(L(at(x, y + 1)) - L(at(x, y - 1))), c = Math.max(px[i], px[i + 1], px[i + 2]) - Math.min(px[i], px[i + 1], px[i + 2]), m = was ? Math.abs(px[i] - was[i]) + Math.abs(px[i + 1] - was[i + 1]) : 0; all.push([(e + c * 0.5 + m * 1.5) * (1.2 - Math.hypot(x - 11.5, y - 11.5) / 20), x, y]); } const top = all.map(a => a[0]).sort((a, b) => b - a)[Math.floor(all.length * 0.15)]; for (const [v, x, y] of all) if (v >= top) { sx += x * v; sy += y * v; s += v; } return s ? { x: (sx / s + 0.5) / 24, y: (sy / s + 0.5) / 24 } : { x: 0.5, y: 0.5 }; }

/** Stands still as long as the subject stays within `room` of the middle; then moves as little as it must. */
const still = (l, room) => { const o = []; let i = 0; while (i < l.length) { let lo = l[i] - room, hi = l[i] + room, j = i + 1; while (j < l.length) { const a = Math.max(lo, l[j] - room), b = Math.min(hi, l[j] + room); if (a > b) break; lo = a; hi = b; j++; } const p = o[o.length - 1], v = p != null ? Math.min(hi, Math.max(lo, p)) : j < l.length ? (l[j] > hi ? hi : lo) : (lo + hi) / 2; for (; i < j; i++) o.push(v); } return o; };
const soft = (l, wide) => { const r = Math.ceil(wide * 2.5); if (r < 1 || l.length < 2) return l; const w = []; for (let k = -r; k <= r; k++) w.push(Math.exp(-(k * k) / (2 * wide * wide))); return l.map((_, i) => { let s = 0, n = 0; for (let k = -r; k <= r; k++) { s += l[clamp(i + k, 0, l.length - 1)] * w[k + r]; n += w[k + r]; } return s / n; }); };
const median = (l, r) => l.map((_, i) => { const a = l.slice(Math.max(0, i - r), i + r + 1).sort((x, y) => x - y); return a[a.length >> 1]; });
/** Fills the picture with the clip and moves it so that the points stay in sight. */
export function aimed(from, l, ratio) {
  const c = copy(from), [sw, sh] = seenSize(c), r = sw / sh; c.fill = true; c.keys = []; c.pose = pose(); if (!l.length) return c; const wide = Math.max(1, r / ratio), high = Math.max(1, ratio / r);
  // A face that is large already would burst the picture. Then the clip stays a little smaller and the rest is filled as for any other clip.
  const fs = l.map(p => p.face).filter(v => v > 0).sort((a, b) => a - b), big = fs.length ? fs[Math.floor((fs.length * 3) / 4)] * wide : 0, k = big > 0.8 && fs.length * 3 > l.length ? Math.max(0.6, 0.72 / big) : 1, across = wide * k, up = high * k, hold = (v, w) => (w > 1 ? Math.min(w / 2, Math.max(1 - w / 2, v)) : 0.5), X = f => hold(0.5 + (0.5 - f) * across, across), Y = (f, sure) => hold((sure ? 0.42 : 0.5) + (0.5 - f) * up, up); c.pose.size = k;
  if (c.kind === "photo") { const p = l[l.length - 1]; c.pose.x = X(p.x); c.pose.y = Y(p.y, p.sure); return c; } const keys = []; let i = 0;
  while (i < l.length) {
    let j = i + 1; while (j < l.length && !l[j].fresh) j++; const part = l.slice(i, j), a = i === 0 ? 0 : part[0].at, sure = part.some(p => p.sure), room = sure ? 0.13 : 0.24, calmed = v => soft(still(median(v, 2), room), 0.42 * SLOW), xs = calmed(part.map(p => X(p.x))), ys = calmed(part.map(p => Y(p.y, p.sure))); let way = fewKeys(part.map((p, z) => ({ at: z ? p.at : a, x: hold(xs[z], across), y: hold(ys[z], up), size: k })), 0.004, 0).map(q => ({ at: tick(q.at), pose: pose({ x: q.x, y: q.y, size: k }), even: true })); if (way.length === 2 && Math.abs(way[0].pose.x - way[1].pose.x) < 0.004 && Math.abs(way[0].pose.y - way[1].pose.y) < 0.004) way = [way[0]];
    // Another scene inside the same file: the camera is already there when it begins.
    const o = keys[keys.length - 1]; if (o && way.length) { if (part[0].at - o.at > 0.01) keys.push({ at: tick(part[0].at - 1 / 600), pose: { ...o.pose }, even: true }); way[0].at = tick(part[0].at); } keys.push(...way); i = j;
  }
  c.pose = copy(keys[0].pose); if (keys.length > 1) c.keys = keys; return c;
}
