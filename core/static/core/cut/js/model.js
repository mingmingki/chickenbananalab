// The project and everything that changes it. No drawing and no files here.
// The JSON is the same as in the Mac and Windows programs (.abcut): times are seconds on a grid of 600,
// places and sizes are parts of the picture.
import { LINES_STILL, LINES_SPOKEN, STICKERS, SOUNDS } from "@cut/data";

export const uid = () => (crypto.randomUUID ? crypto.randomUUID() : "10000000-1000-4000-8000-100000000000".replace(/[018]/g, c => (+c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (+c / 4)))).toString(16))).toUpperCase();
export const tick = t => Math.round(t * 600) / 600;
export const half = t => Math.floor(Math.round(t * 600) / 2) / 600;
export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
export const copy = v => (v === undefined ? v : JSON.parse(JSON.stringify(v)));
const now = () => new Date().toISOString().replace(/\.\d+Z$/, "Z");

export const SHAPES = [
  ["wide", "16:9", "유튜브·컴퓨터", 16 / 9], ["tall", "9:16", "쇼츠·릴스·틱톡", 9 / 16], ["square", "1:1", "인스타그램", 1],
  ["portrait", "4:5", "인스타 세로", 0.8], ["classic", "4:3", "옛날 화면", 4 / 3], ["cinema", "2.35:1", "영화 화면", 2.35], ["first", "첫 영상과 같게", "크기 그대로", null]];
export const MOTIONS = [["none", "없음"], ["fade", "서서히"], ["rise", "아래에서"], ["fall", "위에서"], ["left", "왼쪽에서"], ["right", "오른쪽에서"], ["pop", "톡 튀게"], ["grow", "커지며"], ["blur", "흐림에서"], ["letters", "한 글자씩"]];
export const LOOPS = [["none", "없음"], ["pulse", "두근두근"], ["float", "둥실둥실"], ["shake", "덜덜"], ["swing", "갸우뚱"], ["blink", "깜빡깜빡"]];
export const BLENDS = [["normal", "보통"], ["screen", "밝게 겹치기"], ["lighten", "밝은 쪽만"], ["multiply", "어둡게 겹치기"], ["overlay", "진하게"], ["soft", "부드럽게"]];
export const DRIFTS = [["none", "없음"], ["closer", "다가가기"], ["away", "멀어지기"], ["left", "왼쪽으로"], ["right", "오른쪽으로"]];
export const BENDS = [["hero", "가운데 느리게"], ["rush", "가운데 빠르게"], ["start", "느리게 시작"], ["end", "느리게 끝"], ["waves", "빠르다 느리다"]];
export const FIGURES = [["box", "네모"], ["oval", "동그라미"], ["line", "선"], ["arrow", "화살표"]];

export const pose = (o = {}) => ({ x: 0.5, y: 0.5, size: 1, turn: 0, opacity: 1, ...o });
export const letters = (o = {}) => ({ font: "", bold: true, color: 0xFFFFFF, align: "center", spacing: 0, leading: 0, outline: 0, outlineColor: 0, rim: 0, rimColor: 0xFFFFFF, deep: 0, deepColor: 0, shadow: 0.6, shadowColor: 0, box: 0, boxColor: 0, boxRound: 0.22, beat: "color", ...o });
export const newClip = (o = {}) => ({
  id: uid(), kind: "video", media: "", width: 0, height: 0, length: 0, from: 0, to: 3, speed: 1, sound: true, volume: 1, fadeIn: 0, fadeOut: 0, clean: 0, pose: pose(), keys: [], fill: false,
  crop: { left: 0, top: 0, right: 0, bottom: 0 }, quarter: 0, flip: false, over: false, drift: "none", round: 0, feather: 0, rim: 0, rimColor: 0xFFFFFF, blend: "normal", keyAmount: 50, steady: 0,
  amount: 100, light: 0, contrast: 0, saturation: 0, warmth: 0, shade: { highlights: 0, shadows: 0, sharp: 0, vignette: 0 }, effectAmount: 50, enter: "none", leave: "none", loop: "none", turnTime: 0.4,
  join: { kind: "none", seconds: 0.6 }, paint: 0xFFD43B, figure: "box", line: 0, wide: 0.3, tall: 0.3, soft: false, ...o });
export const newTitle = (o = {}) => ({ id: uid(), text: "", start: 0, seconds: 3, row: 0, pose: pose(), keys: [], style: letters(), enter: "fade", leave: "fade", loop: "none", turnTime: 0.4, sub: "", line: false, words: [], ...o });
export const newSound = (o = {}) => ({ id: uid(), media: "", name: "", length: 0, start: 0, row: 0, from: 0, to: 0, speed: 1, volume: 0.8, fadeIn: 0, fadeOut: 0, clean: 0, gives: false, voice: false, ...o });
export const newProject = (o = {}) => ({ format: 1, id: uid(), name: "", created: now(), changed: now(), shape: "wide", rate: 30, backdrop: "blur", color: 0, media: [], clips: [], layers: [], titles: [], sounds: [], main: row(), above: [], below: [], marks: [], ...o });
export const row = () => ({ hidden: false, locked: false, muted: false });
export const clipOf = m => { const photo = m.kind === "photo"; return newClip({ kind: photo ? "photo" : "video", media: m.id, width: m.width, height: m.height, length: photo ? 0 : m.length, to: photo ? 4 : m.length }); };
export const soundOf = (m, start) => newSound({ media: m.id, name: m.name, length: m.length, to: m.length, start });

// ---- one clip -------------------------------------------------------------
export const isStill = c => c.kind !== "video";
export const isFilm = c => c.kind === "video" || c.kind === "photo" || c.kind === "color";
export const LEAST = 0.1;
const STEPS = 480, SUMS = {};
const factor = (k, u) => {
  const mix = (a, b, s) => a * Math.pow(b / a, s), mid = smooth(0.18, 0.42, u) * (1 - smooth(0.58, 0.82, u));
  return k === "hero" ? mix(2.4, 0.4, mid) : k === "rush" ? mix(0.6, 4, mid) : k === "start" ? mix(0.4, 2.2, smooth(0.25, 0.75, u)) : k === "end" ? mix(2.2, 0.4, smooth(0.25, 0.75, u)) : mix(1, 2.2, -Math.cos(4 * Math.PI * u));
};
const sums = k => SUMS[k] || (SUMS[k] = (() => { const l = [0]; for (let i = 0; i < STEPS; i++) l.push(l[i] + 1 / factor(k, (i + 0.5) / STEPS) / STEPS); return l; })());
const sumAt = (b, u) => { const l = sums(b.kind), x = clamp(u, 0, 1) * STEPS, i = Math.min(STEPS - 1, Math.floor(x)); return l[i] + (l[i + 1] - l[i]) * (x - i); };
const bendLength = b => Math.max(0.05, (sumAt(b, b.to) - sumAt(b, b.from)) / Math.max(1e-6, b.to - b.from));
const bendTime = (b, p) => (p <= 0 || p >= 1 ? p : (sumAt(b, b.from + (b.to - b.from) * p) - sumAt(b, b.from)) / Math.max(1e-9, sumAt(b, b.to) - sumAt(b, b.from)));
const bendFilm = (b, t) => {
  if (t <= 0 || t >= 1 || b.to - b.from <= 1e-9) return t;
  const l = sums(b.kind), goal = sumAt(b, b.from) + (sumAt(b, b.to) - sumAt(b, b.from)) * t; let lo = 0, hi = STEPS;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (l[m] <= goal) lo = m; else hi = m; }
  return clamp(((lo + (goal - l[lo]) / (l[lo + 1] - l[lo])) / STEPS - b.from) / (b.to - b.from), 0, 1);
};
export const pace = c => (isStill(c) ? 1 : c.speed / (c.bend ? bendLength(c.bend) : 1));
export const clipSeconds = c => Math.max(0.05, (c.to - c.from) / pace(c));
export const sourceAt = (c, t) => (c.bend && !isStill(c) ? c.from + (c.to - c.from) * bendFilm(c.bend, t / clipSeconds(c)) : c.from + t * (isStill(c) ? 1 : c.speed));
export const timeOf = (c, f) => (c.bend && !isStill(c) ? bendTime(c.bend, (f - c.from) / Math.max(1e-6, c.to - c.from)) * clipSeconds(c) : (f - c.from) / (isStill(c) ? 1 : c.speed));
/** A background that moves has a time of its own. It goes on without a jump when a clip begins later. */
const later = (l, d) => Math.max(0, Math.round(((l.at || 0) + d * (l.pace ?? 1)) * 1000) / 1000);
export function trimStart(c, d) {
  const old = clipSeconds(c);
  if (isStill(c)) { c.from = 0; c.to = clamp(c.to - d, LEAST, 3600); if (c.live) c.live.at = later(c.live, old - clipSeconds(c)); } else c.from = Math.min(c.to - LEAST * pace(c), Math.max(0, c.from + d * pace(c)));
  const moved = old - clipSeconds(c); if (moved) for (const k of c.keys) k.at = tick(k.at - moved);
}
export function trimEnd(c, d) { if (isStill(c)) c.to = clamp(c.to + d, LEAST, 3600); else c.to = Math.max(c.from + LEAST * pace(c), Math.min(c.length || c.to, c.to + d * pace(c))); }
export function runAt(c, speed, bend) {
  if (isStill(c)) return; const old = clipSeconds(c); c.speed = clamp(speed, 0.1, 16); if (bend) c.bend = bend; else delete c.bend;
  const k = clipSeconds(c) / old; for (const x of c.keys) x.at = tick(x.at * k);
}
export function seenSize(c) {
  const w = Math.max(1, c.width), h = Math.max(1, c.height), turned = c.quarter % 2 !== 0, a = turned ? h : w, b = turned ? w : h;
  return [Math.max(1, a * Math.max(0.02, 1 - c.crop.left - c.crop.right)), Math.max(1, b * Math.max(0.02, 1 - c.crop.top - c.crop.bottom))];
}
export function natural(c, W, H) {
  if (c.kind === "color" || c.kind === "tint") return [W, H];
  if (c.kind === "mosaic" || c.kind === "shape") return [Math.max(2, c.wide * W), Math.max(2, c.tall * H)];
  const [w, h] = seenSize(c), a = W / w, b = H / h, k = c.fill ? Math.max(a, b) : Math.min(a, b); return [w * k, h * k];
}

// ---- movement -------------------------------------------------------------
export const mixPose = (a, b, s) => { const m = (p, q) => p + (q - p) * s; return { x: m(a.x, b.x), y: m(a.y, b.y), size: a.size * Math.pow(Math.max(0.001, b.size) / Math.max(0.001, a.size), s), turn: m(a.turn, b.turn), opacity: m(a.opacity, b.opacity) }; };
const after = (keys, t) => { let a = 0, b = keys.length; while (a < b) { const m = (a + b) >> 1; if (keys[m].at > t) b = m; else a = m + 1; } return a < keys.length ? a : -1; };
export function poseAt(x, t) {
  const k = x.keys; if (!k || !k.length) return x.pose; if (t <= k[0].at) return k[0].pose;
  const i = after(k, t); if (i < 0) return k[k.length - 1].pose;
  const a = k[i - 1], b = k[i]; return mixPose(a.pose, b.pose, a.even ? (t - a.at) / Math.max(1e-6, b.at - a.at) : smooth(a.at, b.at, t));
}
const evenAt = (keys, t) => { let i = after(keys, t); if (i < 0) i = keys.length; return i > 0 ? keys[i - 1].even : undefined; };
export const keyNear = (x, t) => x.keys.findIndex(k => Math.abs(k.at - t) < 0.02);
const newKey = (at, p, even) => (even ? { at, pose: p, even: true } : { at, pose: p });
export function setPose(x, t, f) {
  if (!x.keys.length) { f(x.pose); return; }
  const p = { ...poseAt(x, t) }; f(p); const i = keyNear(x, t);
  if (i >= 0) x.keys[i].pose = p; else { x.keys.push(newKey(tick(t), p, evenAt(x.keys, t))); x.keys.sort((a, b) => a.at - b.at); }
}
export function toggleKey(x, t) {
  const i = keyNear(x, t); if (i >= 0) { const p = x.keys[i].pose; x.keys.splice(i, 1); if (!x.keys.length) x.pose = p; } else { x.keys.push(newKey(tick(t), { ...poseAt(x, t) }, evenAt(x.keys, t))); x.keys.sort((a, b) => a.at - b.at); }
}
function cutKeys(x, d) {
  if (!x.keys.length) return [[], []]; const here = { ...poseAt(x, d) }, e = evenAt(x.keys, d);
  return [[...x.keys.filter(k => k.at < d - 0.001), newKey(d, { ...here })], [newKey(0, { ...here }, e), ...x.keys.filter(k => k.at > d + 0.001).map(k => newKey(tick(k.at - d), k.pose, k.even))]];
}
/** How far something has come in, gone out or swung at a moment. Moves are parts of the picture. */
export function act(enter, leave, loop, long, since, left) {
  const a = { alpha: 1, size: 1, x: 0, y: 0, turn: 0, blur: 0, shown: 1 }, whole = Math.max(0.05, since + left), t = Math.min(Math.max(0.05, long), whole / 2.2), out = u => 1 - Math.pow(1 - u, 3);
  const part = (m, u, back) => {
    if (m === "none" || u >= 1) return; u = clamp(u, 0, 1); const e = out(u), s = smooth(0, 1, u), way = back ? -1 : 1;
    if (m === "fade") a.alpha *= s; else if (m === "rise") { a.alpha *= s; a.y += (1 - e) * 0.09 * way; } else if (m === "fall") { a.alpha *= s; a.y -= (1 - e) * 0.09 * way; } else if (m === "left") a.x -= (1 - e) * 1.05 * way; else if (m === "right") a.x += (1 - e) * 1.05 * way;
    else if (m === "pop") { a.alpha *= Math.min(1, u * 3); a.size *= back ? Math.max(0.02, e) : Math.max(0.05, 1 + 2.70158 * Math.pow(u - 1, 3) + 1.70158 * Math.pow(u - 1, 2)); } else if (m === "grow") { a.alpha *= s; a.size *= 0.55 + 0.45 * e; } else if (m === "blur") { a.alpha *= s; a.blur += (1 - s) * 0.05; } else if (m === "letters") { if (back) a.alpha *= s; else a.shown = u; }
  };
  part(enter, since / (enter === "letters" ? Math.min(whole * 0.6, Math.max(t, 0.9)) : t), false); part(leave, left / t, true);
  const w = since * 2 * Math.PI;
  if (loop === "pulse") a.size *= 1 + 0.07 * Math.pow(Math.max(0, Math.sin(w * 1.1)), 2); else if (loop === "float") a.y += 0.012 * Math.sin(w * 0.45);
  else if (loop === "shake") { a.x += 0.0035 * Math.sin(w * 9.1) + 0.002 * Math.sin(w * 14.3); a.y += 0.0035 * Math.cos(w * 8.3); a.turn += 1.1 * Math.sin(w * 7.7); } else if (loop === "swing") a.turn += 6 * Math.sin(w * 0.7); else if (loop === "blink") a.alpha *= 0.5 + 0.5 * smooth(-0.3, 0.3, Math.cos(w * 1.1));
  return a;
}

// ---- the whole film -------------------------------------------------------
export function ratio(p) {
  const r = SHAPES.find(s => s[0] === p.shape)?.[3]; if (r) return r;
  const c = p.clips[0] || p.layers[0]?.clip; if (!c || !(c.width > 0) || !(c.height > 0)) return 16 / 9; return clamp(c.quarter % 2 === 0 ? c.width / c.height : c.height / c.width, 0.4, 2.4);
}
export function filmSize(p, short) { const r = ratio(p), w = r >= 1 ? short * r : short, h = r >= 1 ? short : short / r; return [Math.round(w / 2) * 2, Math.round(h / 2) * 2]; }
/** Where the clips of the main track stand. A transition takes time from both clips, never more than half of either. */
export function places(p) {
  const l = []; let t = 0;
  p.clips.forEach((c, i) => {
    const d = tick(clipSeconds(c)), last = i + 1 >= p.clips.length, j = last || c.join.kind === "none" ? 0 : Math.min(tick(Math.max(0, c.join.seconds)), half(d), half(tick(clipSeconds(p.clips[i + 1]))));
    l.push({ index: i, id: c.id, start: t, end: tick(t + d), join: j }); t = tick(t + d - j);
  });
  return l;
}
export const layerEnd = l => l.start + clipSeconds(l.clip);
export const titleEnd = t => t.start + t.seconds;
export const soundSeconds = s => Math.max(0.05, (s.to - s.from) / s.speed);
export const soundEnd = s => s.start + soundSeconds(s);
export function filmSeconds(p) {
  const pl = places(p); let e = pl.length ? pl[pl.length - 1].end : 0; for (const l of p.layers) e = Math.max(e, layerEnd(l)); for (const t of p.titles) e = Math.max(e, titleEnd(t));
  if (e > 0) return tick(e); for (const s of p.sounds) e = Math.max(e, soundEnd(s)); return tick(e);
}
export const isEmpty = p => !p.clips.length && !p.layers.length && !p.titles.length && !p.sounds.length;
export const frameTime = (p, t) => tick(Math.round(Math.max(0, t) * p.rate) / p.rate);
export const usedMedia = p => { const s = new Set(); const c = x => { for (const k of [x.media, x.forward?.media, x.table]) if (k) s.add(k); }; p.clips.forEach(c); p.layers.forEach(l => c(l.clip)); p.sounds.forEach(x => s.add(x.media)); return s; };
export const mediaOf = (p, id) => p.media.find(m => m.id === id);
export function edges(p, except = new Set()) {
  const s = new Set([0]), l = places(p); l.forEach((x, i) => { if (except.has(x.id)) return; s.add(tick(x.start + (i ? l[i - 1].join / 2 : 0))); s.add(tick(x.end - x.join / 2)); });
  for (const x of p.layers) if (!except.has(x.clip.id)) { s.add(x.start); s.add(tick(layerEnd(x))); } for (const x of p.titles) if (!except.has(x.id)) { s.add(x.start); s.add(tick(titleEnd(x))); } for (const x of p.sounds) if (!except.has(x.id)) { s.add(x.start); s.add(tick(soundEnd(x))); const b = p.media.find(m => m.id === x.media)?.beats; if (b) for (const v of b) if (v >= x.from && v <= x.to) s.add(tick(x.start + (v - x.from) / x.speed)); }
  p.marks.forEach(m => s.add(m)); return [...s].sort((a, b) => a - b);
}
/** Finds a thing by its name: {kind, x, start, end, index, row}. `x` is the clip, the title or the sound itself. */
export function find(p, id) {
  let i = p.clips.findIndex(c => c.id === id); if (i >= 0) { const q = places(p)[i]; return { kind: "clip", x: p.clips[i], start: q.start, end: q.end, index: i, place: q }; }
  i = p.layers.findIndex(l => l.clip.id === id); if (i >= 0) { const l = p.layers[i]; return { kind: "layer", x: l.clip, l, start: l.start, end: layerEnd(l), index: i, row: l.row }; }
  i = p.titles.findIndex(t => t.id === id); if (i >= 0) { const t = p.titles[i]; return { kind: "title", x: t, start: t.start, end: titleEnd(t), index: i, row: t.row }; }
  i = p.sounds.findIndex(s => s.id === id); if (i >= 0) { const s = p.sounds[i]; return { kind: "sound", x: s, start: s.start, end: soundEnd(s), index: i, row: s.row }; }
  return null;
}
export function locked(p, id) { const f = find(p, id); if (!f) return false; if (f.kind === "clip") return p.main.locked; return !!(f.kind === "sound" ? p.below : p.above)[f.row]?.locked; }

// rows
export const upper = p => [...p.layers.map(l => ({ id: l.clip.id, row: l.row, start: l.start, end: layerEnd(l) })), ...p.titles.map(t => ({ id: t.id, row: t.row, start: t.start, end: titleEnd(t) }))];
export const lower = p => p.sounds.map(s => ({ id: s.id, row: s.row, start: s.start, end: soundEnd(s) }));
export const free = (r, a, b, l, except = new Set()) => !l.some(s => s.row === r && !except.has(s.id) && s.start < b - 0.001 && s.end > a + 0.001);
export function room(from, a, b, l, except) { let r = Math.max(0, from); while (!free(r, a, b, l, except)) r++; return r; }
export const topRow = (p, a, b) => upper(p).reduce((m, s) => (s.start < b - 0.001 && s.end > a + 0.001 ? Math.max(m, s.row) : m), -1) + 1;
export function openRow(p, r, up) {
  if (up) { for (const l of p.layers) if (l.row >= r) l.row++; for (const t of p.titles) if (t.row >= r) t.row++; if (r <= p.above.length) p.above.splice(r, 0, row()); } else { for (const s of p.sounds) if (s.row >= r) s.row++; if (r <= p.below.length) p.below.splice(r, 0, row()); }
}
/** A row above the films but below all words of that time, so an effect does not spoil what is to be read. */
export function underRow(p, a, b) {
  const on = (s, e) => s < b - 0.001 && e > a + 0.001, ts = p.titles.filter(t => on(t.start, titleEnd(t))).map(t => t.row); if (!ts.length) return topRow(p, a, b); const low = Math.min(...ts);
  const ground = p.layers.filter(l => l.row < low && on(l.start, layerEnd(l))).reduce((m, l) => Math.max(m, l.row), -1) + 1; for (let r = ground; r < low; r++) if (free(r, a, b, upper(p))) return r; openRow(p, low, true); return low;
}
export function settle(p) {
  const pack = (used, rows) => { const map = {}, out = []; [...used].sort((a, b) => a - b).forEach(r => { map[r] = out.length; out.push(rows[r] || row()); }); return [map, out]; };
  const [u, a] = pack(new Set(upper(p).map(s => s.row)), p.above); for (const l of p.layers) l.row = u[l.row] ?? 0; for (const t of p.titles) t.row = u[t.row] ?? 0; p.above = a;
  const [d, b] = pack(new Set(p.sounds.map(s => s.row)), p.below); for (const s of p.sounds) s.row = d[s.row] ?? 0; p.below = b;
}
export function part(p) {
  const sort = all => { const ends = {}, out = {}, done = [], l = all.slice().sort((x, y) => x.start - y.start || x.row - y.row); l.forEach((s, i) => { if ((ends[s.row] ?? -1) > s.start + 0.001) { s.row = room(s.row, s.start, s.end, done.concat(l.slice(i + 1))); out[s.id] = s.row; } ends[s.row] = Math.max(ends[s.row] || 0, s.end); done.push(s); }); return out; };
  const u = sort(upper(p)), d = sort(lower(p)); for (const l of p.layers) if (u[l.clip.id] != null) l.row = u[l.clip.id]; for (const t of p.titles) if (u[t.id] != null) t.row = u[t.id]; for (const s of p.sounds) if (d[s.id] != null) s.row = d[s.id];
}

// ---- changes --------------------------------------------------------------
const noJoin = () => ({ kind: "none", seconds: 0.6 });
const lastJoin = p => { const n = p.clips.length; if (n) p.clips[n - 1].join = noJoin(); };
export function halves(c, d) {
  const a = copy(c), b = copy(c); b.id = uid(); const whole = clipSeconds(c), cut = sourceAt(c, d);
  if (isStill(c)) { a.from = 0; a.to = d; b.from = 0; b.to = whole - d; if (c.live) b.live.at = later(c.live, d); } else { a.to = cut; b.from = cut; }
  if (c.bend) { const u = c.bend.from + (c.bend.to - c.bend.from) * bendFilm(c.bend, d / whole); a.bend.to = u; b.bend.from = u; }
  [a.keys, b.keys] = copy(cutKeys(c, d)); a.leave = "none"; a.fadeOut = 0; b.enter = "none"; b.fadeIn = 0; a.join = noJoin(); return [a, b];
}
const wordsOf = s => s.split(/\s+/).filter(Boolean);
export { wordsOf };
/** Cuts one thing in two. Nothing is lost, the pieces can be pulled out again. Gives the name of the second piece. */
export function split(p, id, t) {
  const f = find(p, id); if (!f || t - f.start <= 0.05 || f.end - t <= 0.05) return null; const d = tick(t - f.start);
  if (f.kind === "clip") { const [a, b] = halves(f.x, d); p.clips.splice(f.index, 1, a, b); return b.id; }
  if (f.kind === "layer") { const [a, b] = halves(f.x, d); f.l.clip = a; p.layers.splice(f.index + 1, 0, { start: tick(t), row: f.row, clip: b }); return b.id; }
  if (f.kind === "sound") { const a = f.x, b = copy(a); b.id = uid(); const cut = a.from + (t - a.start) * a.speed; a.to = cut; a.fadeOut = 0; b.from = cut; b.start = tick(t); b.fadeIn = 0; p.sounds.splice(f.index + 1, 0, b); return b.id; }
  const a = f.x, b = copy(a), [ka, kb] = copy(cutKeys(a, d)); b.id = uid(); b.seconds = a.seconds - d; b.start = tick(t); a.seconds = d; a.keys = ka; b.keys = kb; a.leave = "none"; b.enter = "none";
  const w = wordsOf(a.text); if (a.line && w.length === a.words.length) { const n = a.words.findIndex(x => x >= d - 0.05); if (n > 0) { b.text = w.slice(n).join(" "); b.words = a.words.slice(n).map(x => Math.max(0, x - d)); a.text = w.slice(0, n).join(" "); a.words = a.words.slice(0, n); } }
  p.titles.splice(f.index + 1, 0, b); return b.id;
}
export function remove(p, ids) { p.clips = p.clips.filter(c => !ids.has(c.id)); p.layers = p.layers.filter(l => !ids.has(l.clip.id)); p.titles = p.titles.filter(t => !ids.has(t.id)); p.sounds = p.sounds.filter(s => !ids.has(s.id)); lastJoin(p); }
/** Puts clips of the main track to another place in the row. Transitions stay between the same places. */
export function moveClips(p, ids, index) {
  const joins = p.clips.map(c => c.join), taken = p.clips.filter(c => ids.has(c.id)), at = p.clips.slice(0, clamp(index, 0, p.clips.length)).filter(c => !ids.has(c.id)).length; if (!taken.length) return;
  p.clips = p.clips.filter(c => !ids.has(c.id)); p.clips.splice(at, 0, ...taken); p.clips.forEach((c, i) => { c.join = joins[i]; }); lastJoin(p);
}
export function insertClips(p, l, index) { if (!l.length) return; p.clips.splice(clamp(index, 0, p.clips.length), 0, ...l); lastJoin(p); }
export function gapAt(p, t) { const l = places(p); let q = null; for (const x of l) if (t >= x.start) q = x; if (!q) return 0; return t > (q.start + q.end) / 2 ? q.index + 1 : q.index; }
/** Things above belong to the clip they begin in: when clips get shorter, move or go, these follow. Music stays where it is (see `tied`). */
export function follow(p, old, except = new Set()) {
  const a = places(old), b = places(p); if (!a.length || !b.length || JSON.stringify(a) === JSON.stringify(b)) return; const end = b[b.length - 1].end;
  const moved = t => {
    let q = null; for (const x of a) if (t >= x.start - 1e-6) q = x; if (!q) return t; if (t > q.end + 1e-6) return Math.max(0, t + end - a[a.length - 1].end); const c = old.clips[q.index], r = b.find(x => x.id === c.id);
    if (r) {
      const n = p.clips[r.index], long = r.end - r.start, inside = isStill(c) ? t - q.start : c.media !== n.media ? ((t - q.start) / Math.max(0.05, q.end - q.start)) * long : timeOf(n, sourceAt(c, t - q.start));
      if (inside > long - 1e-6 && r.index + 1 < p.clips.length) { const m = p.clips[r.index + 1]; if (m.media === c.media && m.kind === c.kind && !old.clips.some(x => x.id === m.id)) return Math.min(end, b[r.index + 1].start + Math.max(0, isStill(c) ? inside - long : timeOf(m, sourceAt(c, t - q.start)))); }
      return r.start + Math.min(Math.max(0, inside), Math.max(0, long - 0.1));
    }
    return Math.min(t, Math.max(0, end - 0.5));
  };
  const were = {}; old.titles.forEach(x => { were[x.id] = x.start; }); old.layers.forEach(x => { were[x.clip.id] = x.start; }); old.sounds.forEach(x => { were[x.id] = x.start; });
  const go = (x, id) => { if (!except.has(id) && were[id] === x.start) x.start = tick(moved(x.start)); };
  p.titles.forEach(x => go(x, x.id)); p.layers.forEach(x => go(x, x.clip.id)); p.sounds.forEach(x => { if (tied(x)) go(x, x.id); }); part(p);
}
/** A voice and a short effect belong to the picture they were put to; music goes its own way. */
export const tied = s => !!s.voice || (!s.gives && (s.to - s.from) / (s.speed || 1) <= 3.5);
export function lift(p, id) { const f = find(p, id); if (f?.kind !== "clip") return false; const c = f.x; c.join = noJoin(); const a = f.start, b = a + clipSeconds(c); p.clips.splice(f.index, 1); lastJoin(p); p.layers.push({ start: a, row: topRow(p, a, b), clip: c }); return true; }
export function lowerDown(p, id) { const f = find(p, id); if (f?.kind !== "layer" || !isFilm(f.x)) return false; p.layers.splice(f.index, 1); f.x.enter = "none"; f.x.leave = "none"; insertClips(p, [f.x], p.clips.length ? gapAt(p, f.start) : 0); return true; }
export function detach(p, id) {
  const f = find(p, id), c = f?.x; if (!f || (f.kind !== "clip" && f.kind !== "layer") || c.kind !== "video" || !c.sound || c.bend) return null; const m = mediaOf(p, c.media); if (!m?.sound) return null;
  const s = soundOf(m, f.start); Object.assign(s, { length: c.length, from: c.from, to: c.to, speed: c.speed, volume: c.volume, fadeIn: c.fadeIn, fadeOut: c.fadeOut, clean: c.clean, voice: true }); if (c.tune) s.tune = c.tune; s.row = room(0, s.start, soundEnd(s), lower(p)); c.sound = false; p.sounds.push(s); return s.id;
}
/** Plays a piece of music again and again until the film ends. */
export function repeatSound(p, id) {
  const end = filmSeconds(p), s = p.sounds.find(x => x.id === id); if (!s || soundEnd(s) >= end - 0.3) return 0; let n = 0, at = tick(soundEnd(s)), last = null; const out = s.fadeOut;
  while (at < end - 0.1 && n < 300) { const c = copy(s); c.id = uid(); c.start = at; c.fadeIn = 0; c.fadeOut = 0; c.to = Math.min(s.to, c.from + (end - at) * c.speed); c.row = room(s.row, c.start, soundEnd(c), lower(p)); at = tick(soundEnd(c)); p.sounds.push(c); last = c; n++; }
  if (last) { s.fadeOut = 0; last.fadeOut = Math.min(Math.max(1, out), soundSeconds(last) / 2); } return n;
}
/** Another file in the same place: length, colours, position and transition stay as far as the new file allows. */
export function swapMedia(p, id, m) {
  const c = find(p, id)?.x; if (!c) return; const long = clipSeconds(c), was = c.kind, k = pace(c); Object.assign(c, { kind: m.kind === "photo" ? "photo" : "video", media: m.id, width: m.width, height: m.height, length: m.kind === "photo" ? 0 : m.length, from: 0, quarter: 0, flip: false, over: false, crop: { left: 0, top: 0, right: 0, bottom: 0 } }); delete c.forward;
  if (m.kind === "photo") { c.speed = 1; delete c.bend; c.to = long; } else { if (was !== "video") { c.sound = true; c.volume = 1; } c.to = Math.min(m.length, long * k); }
}
export function parcel(p, ids) {
  const q = { clips: p.clips.filter(c => ids.has(c.id)), layers: p.layers.filter(l => ids.has(l.clip.id)), titles: p.titles.filter(t => ids.has(t.id)), sounds: p.sounds.filter(s => ids.has(s.id)) };
  const used = usedMedia({ ...newProject(), ...q }); q.media = p.media.filter(m => used.has(m.id)); return copy(q);
}
export function paste(p, q, t) {
  q = copy(q); const made = new Set(); for (const m of q.media) if (!p.media.some(x => x.id === m.id)) p.media.push(m); q.clips.forEach(c => { c.id = uid(); made.add(c.id); }); insertClips(p, q.clips, p.clips.length ? gapAt(p, t) : 0);
  const first = Math.min(...q.layers.map(l => l.start), ...q.titles.map(x => x.start), ...q.sounds.map(s => s.start)), d = Number.isFinite(first) ? t - first : 0;
  for (const l of q.layers) { l.clip.id = uid(); l.start = tick(l.start + d); l.row = room(l.row, l.start, layerEnd(l), upper(p)); p.layers.push(l); made.add(l.clip.id); }
  for (const x of q.titles) { x.id = uid(); x.start = tick(x.start + d); x.row = room(x.row, x.start, titleEnd(x), upper(p)); p.titles.push(x); made.add(x.id); }
  for (const s of q.sounds) { s.id = uid(); s.start = tick(s.start + d); s.row = room(s.row, s.start, soundEnd(s), lower(p)); p.sounds.push(s); made.add(s.id); } return made;
}

// ---- subtitles ------------------------------------------------------------
export const usual = p => (ratio(p) < 1 ? { y: 0.74, size: 0.72 } : { y: 0.88, size: 0.58 });
export const allLines = [...LINES_STILL, ...LINES_SPOKEN];
export function lineStyle(s) { const y = letters({ shadow: 0.3 }); if (s.hot != null) y.hot = s.hot; y.beat = s.beat; s.style && s.style(y); return y; }
export function lineTitle(p, s) { const u = usual(p); return newTitle({ pose: pose({ y: u.y + s.y, size: u.size * s.size }), style: lineStyle(s), enter: s.enter, leave: "none", line: true }); }
export function titleFrom(s, start = 0) { const y = letters(); s.style && s.style(y); return newTitle({ text: s.text, start, pose: pose({ y: s.y, size: s.size }), style: y, enter: s.enter, leave: s.leave, loop: s.loop }); }
export const lines = p => p.titles.filter(t => t.line).sort((a, b) => a.start - b.start);
export function addCues(p, cues, like) {
  if (!cues.length) return []; const plain = like ? copy(like) : lineTitle(p, LINES_STILL[0]); plain.keys = []; const r = topRow(p, cues[0].start, Math.max(...cues.map(c => c.end))), ids = []; let last = -1;
  for (const c of cues) { const x = copy(plain); x.id = uid(); x.text = c.text; x.sub = c.sub || ""; x.start = tick(Math.max(last, c.start)); x.seconds = tick(Math.max(0.2, c.end - x.start)); x.words = (c.words || []).map(w => Math.max(0, w - x.start)); x.line = true; x.row = r; last = titleEnd(x); ids.push(x.id); p.titles.push(x); } return ids;
}
export function dress(p, s, only) {
  const n = lineTitle(p, s), u = usual(p), ys = allLines.map(l => u.y + l.y);
  for (const t of p.titles) if (t.line && (!only || !only.size || only.has(t.id))) { const y = t.pose.y; t.style = copy(n.style); t.enter = n.enter; t.leave = n.leave; t.loop = n.loop; t.pose.size = n.pose.size; if (ys.some(v => Math.abs(v - y) < 0.001)) t.pose.y = n.pose.y; }
}
export function dressed(p) { const t = lines(p)[0]; if (!t) return null; const j = JSON.stringify(Object.entries(t.style).sort()); return allLines.find(s => JSON.stringify(Object.entries(lineStyle(s)).sort()) === j)?.id || null; }
export function styleLike(p, id) { const t = p.titles.find(x => x.id === id); if (!t) return; p.titles = p.titles.map(x => (x.line !== t.line || x.id === id ? x : { ...copy(t), id: x.id, text: x.text, start: x.start, seconds: x.seconds, row: x.row, words: x.words, sub: x.sub, keys: x.keys })); }
export function readCues(whole) {
  const l = whole.replace(/\r\n?/g, "\n").replace(/﻿/g, "").split("\n"), out = []; let i = 0;
  const sec = s => { const q = s.trim().replace(",", ".").split(":"); if (q.length < 2 || q.length > 3) return null; let t = 0; for (const x of q) { const v = Number(x); if (!Number.isFinite(v) || v < 0) return null; t = t * 60 + v; } return t; };
  while (i < l.length) {
    const h = l[i++].split("-->"); if (h.length !== 2) continue; const a = sec(h[0]), b = sec(h[1].trim().split(/\s+/)[0] || ""); if (a == null || b == null || b <= a) continue; const w = [];
    while (i < l.length && l[i].trim() && !l[i].includes("-->")) w.push(l[i++]); if (i < l.length && l[i].includes("-->") && w.length && /^\d+$/.test(w[w.length - 1].trim())) w.pop();
    const t = w.join("\n").replace(/<[^>]*>|\{\\[^}]*\}/g, "").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").trim(); if (t) out.push({ start: a, end: b, text: t, words: [] });
  }
  return out.sort((a, b) => a.start - b.start);
}
export function writeSrt(p) { const t = s => { const m = Math.round(s * 1000), z = (v, n = 2) => String(v).padStart(n, "0"); return `${z(Math.floor(m / 3600000))}:${z(Math.floor(m / 60000) % 60)}:${z(Math.floor(m / 1000) % 60)},${z(m % 1000, 3)}`; }; return lines(p).map((x, i) => `${i + 1}\r\n${t(x.start)} --> ${t(titleEnd(x))}\r\n${(x.sub ? x.text + "\n" + x.sub : x.text).replace(/\n/g, "\r\n")}\r\n`).join("\r\n"); }
/** Spoken words become short lines: a new one after a sentence, a pause, or when it gets too long to read. */
export function linesOf(words, longest, seconds = 5, pause = 0.5) {
  const l = []; let on = []; const text = w => w.map(x => x.text.trim()).filter(Boolean).join(" ");
  const flush = () => { if (on.length) { const t = text(on); if (t) l.push({ start: on[0].start, end: Math.max(on[on.length - 1].end, on[0].start + 0.3), text: t, words: on.map(w => w.start) }); } on = []; };
  for (const w of words) { if (!w.text.trim()) continue; if (on.length && (w.start - on[on.length - 1].end > pause || text([...on, w]).length > longest || w.end - on[0].start > seconds)) flush(); on.push(w); if (/[.?!。？！…]$/.test(w.text.trim())) flush(); }
  flush(); for (let i = 0; i + 1 < l.length; i++) if (l[i + 1].start - l[i].end < 0.35) l[i].end = l[i + 1].start; return l;
}

// ---- taking stretches of time out (silence) --------------------------------
/** A text without some of its words. New lines stay where they are. */
export const without = (s, drop) => { let n = 0; return s.split("\n").map(l => wordsOf(l).filter(() => !drop.has(n++)).join(" ")).filter(Boolean).join("\n"); };
/** `cuts` are [from, to] in film time. Everything above keeps its place in what is said; music plays on. `drop`: words of subtitles that go away with them, { id: Set of numbers }. */
export function takeOut(p, cuts, drop = {}) {
  const old = copy(p), list = []; for (const [a, b] of cuts.slice().sort((x, y) => x[0] - y[0])) { const s = frameTime(p, a), e = frameTime(p, b), n = list[list.length - 1]; if (n && s - n[1] < 0.1) n[1] = Math.max(n[1], e); else if (e - s > 0.05) list.push([s, e]); }
  const gone = [];
  for (const [a, b] of list.reverse()) {
    const pl = places(p); for (const q of pl.slice().reverse()) {
      const before = q.index ? pl[q.index - 1].join : 0, lo = Math.max(a, q.start + before), hi = Math.min(b, q.end - q.join); if (hi - lo < 0.05) continue; const c = p.clips[q.index], s = tick(lo - q.start), e = tick(hi - q.start), long = tick(clipSeconds(c));
      if (s <= 0.12 && e >= long - 0.12) { p.clips.splice(q.index, 1); if (q.index) p.clips[q.index - 1].join = noJoin(); gone.push([q.start, q.end]); continue; }
      let head = null, tail = null, mid = c; if (e < long - 0.02) { const h = halves(mid, e); mid = h[0]; tail = h[1]; } if (s > 0.02) { const h = halves(mid, s); head = h[0]; } const l = [head, tail].filter(Boolean); if (l.length) l[0].id = c.id; if (tail) tail.join = copy(c.join); p.clips.splice(q.index, 1, ...l); gone.push([lo, hi]);
    }
  }
  lastJoin(p); gone.sort((x, y) => x[0] - y[0]); const at = t => { let less = 0; for (const [a, b] of gone) { if (t >= b) less += b - a; else if (t > a) return a - less; else break; } return tick(t - less); };
  const stretch = (start, end) => [at(start), at(end)], left = (a, b) => { const l = []; for (const [x, y] of gone) { if (y <= a || x >= b) continue; if (x - a > 0.05) l.push([a, x]); a = Math.max(a, y); } if (b - a > 0.05) l.push([a, b]); return l; };
  p.titles = p.titles.flatMap(t => { const [a, b] = stretch(t.start, titleEnd(t)); if (b - a < 0.15) return []; const all = wordsOf(t.text), known = all.length === t.words.length, off = known && drop[t.id]; if (off && all.every((_, i) => off.has(i))) return []; const w = t.words.filter((_, i) => !off || !off.has(i)).map(x => Math.max(0, at(t.start + x) - a)); return [{ ...t, text: off ? without(t.text, off) : t.text, start: a, seconds: tick(b - a), words: w }]; });
  p.layers = p.layers.flatMap(l => { const [a, b] = stretch(l.start, layerEnd(l)); if (b - a < 0.15) return []; if (isStill(l.clip)) { l.clip.to = l.clip.from + (b - a); return [{ ...l, start: a }]; } const m = left(l.start, layerEnd(l)); if (m.length === 1 && m[0][1] - m[0][0] > clipSeconds(l.clip) - 0.02) return [{ ...l, start: a }];
    // A film above the main one: what covers everything and says nothing plays on and ends earlier, the others belong to the same moment and are cut as well.
    const c = l.clip, talks = c.sound && c.volume > 0 && mediaOf(p, c.media)?.sound; if (!talks && c.pose.size > 0.95 && !c.keys.length) { trimEnd(c, b - a - clipSeconds(c)); return [{ ...l, start: a }]; } return m.map(([x, y], i) => { let k = c; if (y < layerEnd(l) - 0.02) k = halves(k, tick(y - l.start))[0]; if (x > l.start + 0.02) k = halves(k, tick(x - l.start))[1]; if (!i) k.id = c.id; else if (k.id === c.id) k = { ...copy(k), id: uid() }; return { ...l, start: at(x), clip: k }; }); });
  p.sounds = p.sounds.flatMap(s => { if (!s.voice) return [tied(s) ? { ...s, start: at(s.start) } : s]; const e = soundEnd(s), m = left(s.start, e); return m.map(([x, y], i) => ({ ...copy(s), id: i ? uid() : s.id, start: at(x), from: s.from + (x - s.start) * s.speed, to: Math.min(s.to, s.from + (y - s.start) * s.speed), fadeIn: x > s.start + 0.01 ? 0.02 : s.fadeIn, fadeOut: y < e - 0.01 ? 0.02 : s.fadeOut })); }); p.marks = [...new Set(p.marks.map(at))].sort((a, b) => a - b); part(p); settle(p); return gone.reduce((n, [a, b]) => n + b - a, 0) || filmSeconds(old) - filmSeconds(p);
}

// ---- stickers, finished scenes and styles -----------------------------------
export const stickerMedia = s => ({ id: uid(), kind: "photo", name: s.name, path: "cut:sticker/" + s.id, width: s.w, height: s.h, length: 0, rate: 0, sound: false, bytes: 0, made: false });
export const soundMedia = n => ({ id: uid(), kind: "sound", name: n, path: "cut:" + n, width: 0, height: 0, length: SOUNDS[n][1], rate: 0, sound: true, bytes: 0, made: false });
export const isOwn = m => m.path.startsWith("cut:");
/** The same sticker or sound is only listed once in a project. */
export function own(p, make) { const m = make(), old = p.media.find(x => x.path === m.path); if (old) return old; p.media.push(m); return m; }
export function stickerClip(s, m, W, H, o = {}) {
  const c = clipOf(m); c.to = o.seconds ?? 3; c.enter = s.enter; c.leave = "fade"; c.loop = s.loop; c.turnTime = 0.35; if (s.fill) { c.fill = true; return c; }
  const [nw, nh] = natural(c, W, H), short = Math.min(W, H), k = Math.min(((o.size ?? s.size) * short) / Math.max(nw, nh), (0.94 * W) / nw), w = (nw * k) / W, h = (nh * k) / H; let x = o.x ?? 0.5, y = o.y ?? 0.32;
  if (o.x == null && o.y == null) { if (s.id === "word-ad") { x = (0.03 * short) / W + w / 2; y = (0.04 * short) / H + h / 2; } else if (s.group === "follow") { x = 0.5; y = 0.84; } else if (s.group === "bubbles") [x, y] = s.id.startsWith("note") ? [0.5, 0.78] : W > H ? [0.77, 0.25] : [0.6, 0.17]; else if (s.id === "mark-frame") { x = 0.5; y = 0.5; } else[x, y] = W > H ? [0.74, 0.32] : [0.66, 0.24]; }
  c.pose = pose({ x, y, size: k }); if (o.x == null) c.pose.x = Math.max(Math.min(0.5, w / 2 + 0.01), Math.min(Math.max(0.5, 0.99 - w / 2), x)); return c;
}
/** Puts a finished scene into the film. `box(title, W, H)` measures a title, as parts of the picture. */
export function putBoard(p, b, t, box) {
  const [W, H] = filmSize(p, 1080), short = Math.min(W, H), tall = W < H, ids = new Set(), mine = []; let begin = frameTime(p, t); const parts = b.parts(tall), sticker = id => STICKERS.find(s => s.id === id);
  if (b.paint != null) { const old = copy(p), c = newClip({ kind: "color", paint: b.paint, to: b.seconds }); insertClips(p, [c], !p.clips.length || b.group === "start" ? 0 : b.group === "end" || t >= filmSeconds(p) - 0.05 ? p.clips.length : gapAt(p, t)); follow(p, old); ids.add(c.id); begin = find(p, c.id).start; }
  const ground = topRow(p, begin, begin + b.seconds), rowFor = (a, z) => room(Math.max(ground, mine.filter(s => s.start < z - 0.001 && s.end > a + 0.001).reduce((m, s) => Math.max(m, s.row), -1) + 1), a, z, upper(p));
  const make = q => { const y = letters({ font: q.font, color: q.color, shadow: 0 }), x = newTitle({ text: q.t, start: q.a, seconds: q.b - q.a, pose: pose({ size: q.size }), enter: q.enter, leave: q.leave, loop: q.loop, style: y }); q.f && q.f(y); return x; };
  let rx = 0, ry = 0; for (const q of parts) {
    if (q.kind === "words") { ry = Math.max(ry, Math.abs(q.y) + q.size * 0.08); if (q.x) rx = Math.max(rx, Math.abs(q.x) + Math.min(q.most, box(make(q), 40000, 1000)[0] * 40) / 2); }
    else if (q.kind === "sticker") { const s = sticker(q.id); if (s.fill) continue; const long = Math.max(s.w, s.h); rx = Math.max(rx, Math.abs(q.x) + (q.size * s.w) / long / 2); ry = Math.max(ry, Math.abs(q.y) + (q.size * s.h) / long / 2); } else if (q.kind === "box" && !q.whole) { rx = Math.max(rx, Math.abs(q.x) + q.w / 2); ry = Math.max(ry, Math.abs(q.y) + q.h / 2); }
  }
  const fit = Math.min(1, (W / short / 2 - 0.02) / Math.max(0.01, rx), (H / short / 2 - 0.02) / Math.max(0.01, ry)), X = v => 0.5 + (v * fit * short) / W, Y = v => 0.5 + (v * fit * short) / H;
  const lay = (c, from) => { const a = tick(begin + from), r = rowFor(a, a + clipSeconds(c)); p.layers.push({ start: a, row: r, clip: c }); mine.push({ row: r, start: a, end: a + clipSeconds(c) }); ids.add(c.id); };
  for (const q of parts) {
    if (q.sound) { const m = own(p, () => soundMedia(q.sound)), s = soundOf(m, tick(begin + q.from)); s.volume = q.volume; s.row = room(0, s.start, soundEnd(s), lower(p)); p.sounds.push(s); ids.add(s.id); }
    else if (q.kind === "words") { const x = make(q); x.start = tick(begin + q.a); x.pose.x = X(q.x); x.pose.y = Y(q.y); x.pose.size *= fit; const long = box(x, short * 40, short)[0] * short * 40, most = Math.min(q.most * fit * short, W * 0.84); if (long > most) x.pose.size *= most / long; x.row = rowFor(x.start, titleEnd(x)); p.titles.push(x); mine.push({ row: x.row, start: x.start, end: titleEnd(x) }); ids.add(x.id); }
    else if (q.kind === "sticker") { const s = sticker(q.id), m = own(p, () => stickerMedia(s)), c = stickerClip(s, m, W, H, { x: X(q.x), y: Y(q.y), size: q.size * fit, seconds: q.b - q.a }); q.f && q.f(c); lay(c, q.a); }
    else { const c = newClip({ kind: "shape", to: b.seconds - q.a, paint: q.c, leave: "fade", wide: q.whole ? q.w : (q.w * fit * short) / W, tall: q.whole ? q.h : (q.h * fit * short) / H, pose: q.whole ? pose({ x: q.x, y: q.y }) : pose({ x: X(q.x), y: Y(q.y) }) }); q.f && q.f(c); if (q.whole) c.leave = "none"; lay(c, q.a); }
  }
  return ids;
}
export const STYLES = [
  ["quiet", "잔잔한 하루", "Soft", "fade", 0.9, "fade", { font: "NanumMyeongjo" }], ["trip", "여행 기록", "Sunny", "slide", 0.5, "rise", { font: "Jua" }], ["report", "뉴스·보고", "Faded", "black", 0.6, "fade", { font: "Pretendard", box: 0.7, shadow: 0 }],
  ["mono", "흑백 영화", "Ink", "fade", 1.1, "fade", { font: "NanumMyeongjo", shadow: 0 }], ["city", "도시의 밤", "Teal", "blur", 0.5, "letters", { font: "Black Han Sans" }], ["old", "옛날 필름", "Summer 84", "white", 0.4, "letters", { font: "Song Myung", outline: 0.1, shadow: 0 }],
  ["party", "신나는 축하", "Vivid", "zoom", 0.4, "pop", { font: "Do Hyeon", box: 1, shadow: 0 }], ["wedding", "결혼식", "Pastel", "white", 0.9, "fade", { font: "Nanum Pen" }]];
export function applyStyle(p, s) {
  const k = ["closer", "left", "away", "right"]; p.clips.forEach((c, i) => { if (s) { c.look = s[2]; c.amount = 85; } else { delete c.look; c.amount = 100; } delete c.table; if (c.kind === "photo") c.drift = s ? k[i % 4] : "none"; c.join = s && i < p.clips.length - 1 ? { kind: s[3], seconds: s[4] } : noJoin(); });
  if (s) for (const t of p.titles) if (!t.line) { t.enter = s[5]; t.leave = "fade"; const color = t.style.color; t.style = letters({ ...s[6], color }); }
}

// ---- reading --------------------------------------------------------------
const fill = (d, v) => { const o = { ...d }; for (const k in v || {}) if (v[k] !== null && v[k] !== undefined) o[k] = v[k] !== null && typeof d[k] === "object" && !Array.isArray(d[k]) && d[k] ? fill(d[k], v[k]) : v[k]; return o; };
const num = (...l) => l.every(Number.isFinite);
/** Reads a project from anywhere. What is missing gets its default; what makes no sense is left out. */
export function read(j) {
  if (!j || typeof j !== "object" || !Number.isFinite(j.format)) throw new Error("ABCHICKEND CUT 프로젝트 파일이 아닙니다."); if (j.format > 1) throw new Error("새 버전의 ABCHICKEND CUT에서 만든 프로젝트입니다.");
  const list = v => (Array.isArray(v) ? v.filter(x => x && typeof x === "object") : []), p = fill(newProject(), { ...j, media: [], clips: [], layers: [], titles: [], sounds: [], above: [], below: [], marks: [] });
  p.media = list(j.media).filter(m => m.id).map(m => fill({ id: "", kind: "video", name: "", path: "", width: 0, height: 0, length: 0, rate: 0, sound: false, bytes: 0, made: false }, m)); const has = new Set(p.media.map(m => m.id)), seen = new Set(), name = x => { if (!x.id || seen.has(x.id)) x.id = uid(); seen.add(x.id); return x; };
  const clip = v => { const c = fill(newClip(), v); c.keys = list(v.keys).filter(k => num(k.at)).map(k => ({ ...k, pose: pose(k.pose) })); return name(c); };
  const okClip = c => num(c.from, c.to, c.speed, c.length, c.width, c.height, c.volume, c.wide, c.tall, c.pose.x, c.pose.y, c.pose.size) && c.from >= 0 && c.to > c.from && c.speed >= 0.05 && c.speed <= 20 && c.pose.size > 0 && (!(c.kind === "video" || c.kind === "photo") || (has.has(c.media) && c.width > 0 && c.height > 0));
  p.clips = list(j.clips).map(clip).filter(c => okClip(c) && isFilm(c)); p.layers = list(j.layers).filter(l => l.clip && num(l.start) && l.start >= 0).map(l => ({ start: l.start, row: l.row | 0, clip: clip(l.clip) })).filter(l => okClip(l.clip));
  p.titles = list(j.titles).map(v => { const t = fill(newTitle(), { ...v, style: null }); t.style = letters(v.style || {}); for (const k of ["color2", "hot"]) if (t.style[k] == null) delete t.style[k]; t.keys = list(v.keys).map(k => ({ ...k, pose: pose(k.pose) })); t.words = Array.isArray(v.words) ? v.words.filter(Number.isFinite) : []; return name(t); }).filter(t => num(t.start, t.seconds) && t.start >= 0 && t.seconds > 0);
  p.sounds = list(j.sounds).map(v => name(fill(newSound(), v))).filter(s => num(s.start, s.from, s.to, s.speed, s.volume) && s.start >= 0 && s.to > s.from && has.has(s.media)); p.above = list(j.above).map(r => ({ ...row(), ...r })); p.below = list(j.below).map(r => ({ ...row(), ...r })); p.marks = (Array.isArray(j.marks) ? j.marks : []).filter(m => Number.isFinite(m) && m >= 0).sort((a, b) => a - b);
  if (![24, 25, 30, 50, 60].includes(p.rate)) p.rate = 30; lastJoin(p); part(p); settle(p); return p;
}
/** The text of a project, as the other programs read it. */
export const write = p => { const q = copy(p); q.changed = now(); q.media = q.media.map(m => { const o = {}; for (const k in m) if (!k.startsWith("_")) o[k] = m[k]; return o; }); return JSON.stringify(q); };

/** A project with its history. Every change is one step; quick changes of the same thing (`merge`) are one step together. */
export class Doc extends EventTarget {
  constructor(p) { super(); this.p = p; this.undos = []; this.redos = []; this.last = null; this.dirty = false; }
  change(f, o = {}) {
    const old = JSON.stringify(this.p), before = o.follow || o.follow === undefined ? JSON.parse(old) : null, r = f(this.p); if (before && !o.loose) follow(this.p, before, o.except); if (!o.loose) settle(this.p); const t = performance.now(); if (JSON.stringify(this.p) === old) return r;
    if (!(o.merge && this.last && this.last.key === o.merge && t - this.last.t < 1200)) { this.undos.push(old); if (this.undos.length > 120) this.undos.shift(); } this.last = o.merge ? { key: o.merge, t } : null; this.redos = []; this.dirty = true; this.tell("change"); return r;
  }
  /** Several live steps of one gesture: begin, then `live`, then `end`. */
  begin() { if (this.held != null) this.end(); this.held = JSON.stringify(this.p); }
  live(f) { if (this.held == null) this.begin(); this.p = JSON.parse(this.held); const before = copy(this.p); const r = f(this.p); if (r !== false) follow(this.p, before, r instanceof Set ? r : undefined); this.tell("live"); }
  end() { const h = this.held; this.held = null; if (h == null) return; settle(this.p); if (JSON.stringify(this.p) !== h) { this.undos.push(h); this.redos = []; this.dirty = true; this.last = null; } this.tell("change"); }
  cancel() { if (this.held != null) { this.p = JSON.parse(this.held); this.held = null; this.tell("change"); } }
  /** What does not change the film is no step of its own and stays when steps are taken back. */
  aside(f) { f(this.p); this.dirty = true; this.tell("change"); }
  turn(s) { const q = JSON.parse(s); if (this.p.post) q.post = this.p.post; this.p = q; }
  undo() { if (!this.undos.length) return false; this.redos.push(JSON.stringify(this.p)); this.turn(this.undos.pop()); this.last = null; this.dirty = true; this.tell("change"); return true; }
  redo() { if (!this.redos.length) return false; this.undos.push(JSON.stringify(this.p)); this.turn(this.redos.pop()); this.last = null; this.dirty = true; this.tell("change"); return true; }
  tell(n) { this.dispatchEvent(new Event(n)); }
}
