// Finished films: a template makes a whole film out of photos, films and a few words. It is cut on the beats of a piece of music and ends together with it.
import { newProject, newClip, newTitle, clipOf, soundOf, letters, pose, tick, filmSize, topRow, room, lower, soundEnd, titleEnd, clipSeconds, seenSize, natural, isStill, own, stickerMedia, soundMedia, stickerClip, read, write, clamp } from "@cut/model";
import { STICKERS } from "@cut/data";
import { SONGS, arrange, musicMedia } from "@cut/music";
import { TEMPLATES } from "@cut/templates";

export { TEMPLATES };
const NONE = { kind: "none", seconds: 0.6 }, DRIFT = ["closer", "left", "away", "right"]; /** How many pictures a page takes. */ const NEED = { full: 1, card: 1, side: 1, step: 1, rank: 1, duo: 2, split: 2, trio: 3, strip: 3, stack: 3, quad: 4, quick: 4 };
export const songFor = T => SONGS.find(s => s.id === T.song) || SONGS[0];

/** A film that is being put together. Places on the screen are parts of its width and height, 0 to 1. Sizes of texts are the same in every shape. */
export class Reel {
  constructor(shape, box, T = {}) { this.p = newProject({ shape }); [this.W, this.H] = filmSize(this.p, 1080); this.short = Math.min(this.W, this.H); this.tall = this.W < this.H; this.box = box; this.T = T; this.main = []; this.turn = 0; this.beats = []; this.pace = 1; this.voice = 0; }
  /** The beats from `a` up to `b`. */
  hits(a, b) { return this.beats.filter(t => t >= a - 0.02 && t < b - 0.08); }
  /** The time `n` beats after `a`, counted in the speed of the template: with a much slower piece it can be half a beat. */
  beat(a, n) { const B = this.beats, i = B.findIndex(t => t >= a - 0.02), x = n * this.pace, m = this.pace < 1 ? x : Math.round(x); if (i < 0) return a + n * 0.5; const u = Math.min(B.length - 1, i + m), f = Math.floor(u); return f === u ? B[f] : B[f] + (B[f + 1] - B[f]) * (u - f); }
  /** `n` times from `a` on, `step` beats apart. When the page is too short for that, it is divided into equal parts, on beats if there are enough. */
  times(a, b, n, step = 1) {
    const l = Array.from({ length: n }, (_, i) => (i ? this.beat(a, i * step) : a)); if (n < 2 || (l[n - 1] < b - (0.6 * (b - a)) / n && l.every((t, i) => !i || t > l[i - 1] + 0.1))) return l;
    const h = this.hits(a, b); return h.length >= n ? l.map((_, i) => (i ? h[Math.floor((i * h.length) / n)] : a)) : l.map((_, i) => a + (i * (b - a)) / n);
  }
  // ---- pictures
  clip(s, seconds, o = {}) {
    const c = clipOf(s.m); if (isStill(c)) c.to = seconds; else { const long = c.length, want = Math.min(long, seconds); c.from = clamp(s.at * long - want / 2, 0, long - want); c.to = c.from + want; if (want < seconds) c.speed = Math.max(0.1, want / seconds); c.volume = this.voice; if (!this.voice) c.sound = false; }
    const l = o.look === undefined ? this.T.look : o.look; if (l) { c.look = l; c.amount = this.T.amount || 85; } c.pose = pose(); for (const k of ["round", "feather", "rim", "rimColor", "enter", "leave", "loop", "turnTime", "drift", "flip", "blend"]) if (o[k] !== undefined) c[k] = o[k]; if (!isStill(c)) c.drift = "none"; return c;
  }
  row(c, a, b, join) { this.main.push({ c, a, b, join }); return c; }
  /** A picture that fills the screen. Much too wide or too high ones are looked over slowly. */
  full(s, a, b, o = {}) {
    const c = this.clip(s, b - a, o), i = this.turn++; c.fill = true; const [w, h] = natural(c, this.W, this.H), x = w / this.W, y = h / this.H, long = b - a, k = (at, X, Y, size = 1) => ({ at: tick(at), pose: pose({ x: X, y: Y, size }) });
    if (o.punch) { const l = this.hits(a, b); c.keys = []; l.forEach((t, n) => { const z = n % (o.punch === true ? 1 : o.punch) ? 1.02 : 1.13, u = Math.max(0, t - a); if (u > 0.05) c.keys.push(k(u - 0.03, 0.5, 0.5)); c.keys.push(k(u, 0.5, 0.5, z)); c.keys.push(k(Math.min(long, u + 0.26), 0.5, 0.5)); }); c.keys = c.keys.filter((q, n, l) => !n || q.at > l[n - 1].at + 0.01); if (c.keys.length < 2) c.keys = []; }
    else if (o.still) c.drift = "none"; else if (x > 1.45) { const d = Math.min(((x - 1) / 2) * 0.82, 0.075 * long * x), way = i % 2 ? -1 : 1; c.keys = [{ ...k(0, 0.5 + d * way, 0.5), even: true }, { ...k(long, 0.5 - d * way, 0.5), even: true }]; } else if (y > 1.45) { const e = (y - 1) / 2, d = Math.min(e * 0.4, 0.05 * long * y), m = 0.5 + e * 0.3; c.keys = [{ ...k(0, 0.5, m - d), even: true }, { ...k(long, 0.5, m + d), even: true }]; } else if (isStill(c)) c.drift = o.drift || DRIFT[i % 4];
    return this.row(c, a, b, o.join);
  }
  paper(colour, a, b, join) { return this.row(newClip({ kind: "color", paint: colour, to: b - a }), a, b, join); }
  /** Something over the main row, on top of everything that is there at this time. */
  lay(c, a) { a = tick(Math.max(0, a)); this.p.layers.push({ start: a, row: topRow(this.p, a, a + clipSeconds(c)), clip: c }); return c; }
  /** A picture in a frame with its middle at `x`, `y`. It is cut to the form of the frame. */
  pic(s, x, y, w, h, a, b, o = {}) {
    const c = this.clip(s, b - a, { drift: DRIFT[this.turn++ % 4], enter: "fade", leave: "none", turnTime: 0.45, ...o }), [pw, ph] = seenSize(c), r = (w * this.W) / (h * this.H), q = pw / ph; if (q > r) { const k = (1 - r / q) / 2; c.crop = { left: k, right: k, top: 0, bottom: 0 }; } else { const k = 1 - q / r; c.crop = { left: 0, right: 0, top: k * 0.36, bottom: k * 0.64 }; }
    c.pose = pose({ x, y, size: (w * this.W) / natural(c, this.W, this.H)[0], turn: o.turn || 0 }); return this.lay(c, a);
  }
  /** The largest frame of a picture's own form inside a room of `w` by `h`. */
  frame(s, w, h) { const r = s.m.width / s.m.height, W = w * this.W, H = h * this.H, k = Math.min(W / r, H); return [(k * r) / this.W, k / this.H]; }
  shape(colour, x, y, w, h, a, b, o = {}) { const c = newClip({ kind: "shape", figure: o.figure || "box", paint: colour, wide: w, tall: h, to: b - a, enter: o.enter || "fade", leave: o.leave || "none", loop: o.loop || "none", round: o.round || 0, line: o.line || 0, turnTime: o.turnTime || 0.45, pose: pose({ x, y, opacity: o.opacity ?? 1, turn: o.turn || 0 }) }); return this.lay(c, a); }
  tint(effect, amount, a, b, o = {}) { return this.lay(newClip({ kind: "tint", effect, effectAmount: amount, to: b - a, enter: o.enter || "none", leave: o.leave || "none" }), a); }
  /** The whole screen darker, so that white letters can be read. */
  shade(much, a, b, o = {}) { return this.shape(o.color || 0, 0.5, 0.5, 1, 1, a, b, { enter: "none", ...o, opacity: much }); }
  /** A picture that fills the screen, out of focus. */
  haze(s, a, b, o = {}) { const c = this.full(s, a, b, { ...o, still: true }); this.tint("blur", o.blur || 70, a, b); if (o.dark !== 0) this.shade(o.dark || 0.25, a, b, { color: o.color }); return c; }
  stick(id, x, y, size, a, b, o = {}) { const s = STICKERS.find(q => q.id === id), c = stickerClip(s, own(this.p, () => stickerMedia(s)), this.W, this.H, { x, y, size, seconds: b - a }); for (const k of ["enter", "leave", "loop"]) if (o[k]) c[k] = o[k]; if (o.turn) c.pose.turn = o.turn; return this.lay(c, a); }
  noise(name, t, volume = 0.6) { const s = soundOf(own(this.p, () => soundMedia(name)), tick(Math.max(0, t))); s.volume = volume; s.row = room(0, s.start, soundEnd(s), lower(this.p)); this.p.sounds.push(s); }
  // ---- words
  size(x) { const m = this.box(x, 40000, 1000); return [m[0] * 40, m[1]]; }
  /** Texts under each other: `[text, size, style]`. It knows how large it is before it is laid, so that something can go behind it. Long texts get a second line, then smaller letters. */
  block(items, o = {}) {
    const most = ((o.most ?? 0.86) * this.W) / this.short, l = items.filter(i => i && String(i[0] ?? "").trim()).map(([t, size, s = {}]) => {
      const { gap, enter, leave, loop, ...y } = s, x = newTitle({ text: String(t).trim(), pose: pose({ size }), enter: enter || o.enter || "rise", leave: leave || o.leave || "fade", loop: loop || "none", style: letters({ font: o.font || "", color: o.color ?? 0xFFFFFF, shadow: o.shadow ?? 0, align: o.align || "center", ...y }) }); let [w, h] = this.size(x);
      if (w > most * 1.08 && !x.text.includes("\n")) { const c = x.text, m = c.length / 2; let at = -1; for (let i = 0; i < c.length; i++) if (c[i] === " " && (at < 0 || Math.abs(i - m) < Math.abs(at - m))) at = i; if (at > 0) { x.text = c.slice(0, at) + "\n" + c.slice(at + 1); [w, h] = this.size(x); } } if (w > most) { x.pose.size *= most / w; [w, h] = this.size(x); } return { x, w, h, gap: gap ?? o.gap ?? 0.012 };
    }), h = l.reduce((n, q, i) => n + q.h + (i ? q.gap : 0), 0), w = Math.max(0, ...l.map(q => q.w)), R = this;
    return { w: (w * this.short) / this.W, h: (h * this.short) / this.H, lines: l,
      /** Lays the texts from `a` to `b` with the middle of the whole block at `cx`, `cy`; every line a little later than the one before. */
      put(cx, cy, a, b, late = o.late ?? 0.14) { let y = cy - (h * R.short) / R.H / 2; const left = cx - (w * R.short) / R.W / 2; l.forEach((q, i) => { y += i ? (q.gap * R.short) / R.H : 0; const tall = (q.h * R.short) / R.H, wide = (q.w * R.short) / R.W; q.x.start = tick(a + i * late); q.x.seconds = tick(Math.max(0.3, b - a - i * late)); q.x.pose.x = q.x.style.align === "left" ? left + wide / 2 : q.x.style.align === "right" ? left + (w * R.short) / R.W - wide / 2 : cx; q.x.pose.y = y + tall / 2; y += tall; q.x.row = topRow(R.p, q.x.start, titleEnd(q.x)); R.p.titles.push(q.x); }); return this; },
      /** The same with the upper edge of the block at `top`. */
      under(top, cx, a, b, late) { return this.put(cx, Math.min(top, 0.97 - this.h) + this.h / 2, a, b, late); } };
  }
  say(text, x, y, size, a, b, o = {}) { const { enter, leave, loop, most, ...s } = o; return this.block([[text, size, s]], { enter, leave, most, ...(loop ? {} : {}) }).put(x, y, a, b); }
}

// ---- the pages of a film ------------------------------------------------------
export const SCENES = {
  full(R, s, a, b, o) { R.full(s[0], a, b, o); },
  /** The whole picture in a frame, with itself out of focus behind it. */
  card(R, s, a, b, o) { o.paper != null ? R.paper(o.paper, a, b, o.join) : R.haze(s[0], a, b, o); const [w, h] = R.frame(s[0], R.tall ? 0.88 : 0.8, R.tall ? 0.66 : 0.8); R.pic(s[0], 0.5, 0.5, w, h, a, b, { enter: "grow", rim: o.rim ?? 0.02, rimColor: o.rimColor ?? 0xFFFFFF, round: o.round ?? 0, ...(o.pic || {}) }); },
  duo(R, s, a, b, o) { const g = o.gap ?? 0.012, m = R.times(a, b, 2, o.step || 2)[1]; R.paper(o.paper ?? 0xFFFFFF, a, b, o.join); if (R.tall) { const h = 0.5 - (g * R.W) / R.H / 2; R.pic(s[0], 0.5, h / 2, 1, h, a, b, { enter: "left" }); R.pic(s[1], 0.5, 1 - h / 2, 1, h, m, b, { enter: "right" }); } else { const w = 0.5 - (g * R.H) / R.W / 2; R.pic(s[0], w / 2, 0.5, w, 1, a, b, { enter: "fall" }); R.pic(s[1], 1 - w / 2, 0.5, w, 1, m, b, { enter: "rise" }); } },
  trio(R, s, a, b, o) { const g = o.gap ?? 0.012; R.paper(o.paper ?? 0xFFFFFF, a, b, o.join); const at = R.times(a, b, 3, o.step); s.slice(0, 3).forEach((q, i) => { const t = at[i]; if (R.tall) { const gh = (g * R.W) / R.H, h = (1 - 2 * gh) / 3; R.pic(q, 0.5, h / 2 + i * (h + gh), 1, h, t, b, { enter: i % 2 ? "right" : "left" }); } else { const gw = (g * R.H) / R.W, w = (1 - 2 * gw) / 3; R.pic(q, w / 2 + i * (w + gw), 0.5, w, 1, t, b, { enter: i % 2 ? "rise" : "fall" }); } }); },
  quad(R, s, a, b, o) { const g = o.gap ?? 0.014, gx = R.tall ? g : (g * R.H) / R.W, gy = R.tall ? (g * R.W) / R.H : g, w = (1 - 3 * gx) / 2, h = (1 - 3 * gy) / 2; const at = R.times(a, b, 4, o.step); R.paper(o.paper ?? 0xFFFFFF, a, b, o.join); s.slice(0, 4).forEach((q, i) => R.pic(q, gx + w / 2 + (i % 2) * (w + gx), gy + h / 2 + (i > 1) * (h + gy), w, h, at[i], b, { enter: "pop", round: o.round || 0 })); },
  /** Photos that fall on a table one after the other. */
  stack(R, s, a, b, o) {
    if (o.paper != null) R.paper(o.paper, a, b, o.join); else R.haze(s[0], a, b, o); const n = Math.min(s.length, 3), spots = R.tall ? [[0.4, 0.27, -6], [0.6, 0.5, 5], [0.42, 0.74, -3]] : [[0.21, 0.47, -5], [0.5, 0.54, 3], [0.79, 0.47, 6]], on = R.times(a, b, n, o.step || 2);
    s.slice(0, n).forEach((q, i) => { const wide = q.m.width >= q.m.height, S = R.short, w = (R.tall ? (wide ? 0.74 : 0.52) : wide ? 0.66 : 0.5) * S, h = (R.tall ? (wide ? 0.52 : 0.64) : wide ? 0.5 : 0.62) * S, [x, y, t] = spots[i], at = on[i]; R.pic(q, x, y, w / R.W, h / R.H, at, b, { enter: "pop", rim: 0.045, rimColor: 0xFFFFFF, turn: t, drift: "none" }); if (o.noise !== false) R.noise("찰칵", at, 0.35); });
  },
  /** Three pictures that go past like a strip of film. */
  strip(R, s, a, b, o) { R.paper(o.paper ?? 0x111114, a, b, o.join); const long = b - a; s.slice(0, 3).forEach((q, i) => { const w = R.tall ? 0.86 : 0.5, h = R.tall ? 0.3 : 0.62, c = R.pic(q, 0.5, 0.5, w, h, a, b, { enter: "none", drift: "none", round: o.round ?? 0.04 }), at = u => (R.tall ? { ...c.pose, y: 0.5 + (i - 1 + 0.35 - u * 0.7) * 0.325 } : { ...c.pose, x: 0.5 + (i - 1 + 0.4 - u * 0.8) * 0.53 }); c.keys = [{ at: 0, pose: at(0), even: true }, { at: tick(long), pose: at(1), even: true }]; }); },
  /** Quick cuts, one on every beat. */
  quick(R, s, a, b, o) { const n = Math.min(4, s.length), l = [...R.times(a, b, n, o.step), b]; for (let i = 0; i < n; i++) R.full(s[i], l[i], l[i + 1], { ...o, punch: 1, join: i === n - 1 ? o.join : undefined }); },
  /** Before and after. */
  split(R, s, a, b, o) { const m = R.times(a, b, 2, o.step || 4)[1]; R.full(s[0], a, m, { still: true, join: { kind: R.tall ? "down" : "wipe", seconds: 0.5 } }); R.full(s[1], m, b, { join: o.join, drift: "closer" }); },
  side(R, s, a, b, o, i) { const say = o.say?.(i), left = i % 2 === 0; R.paper(o.paper ?? 0xFFFFFF, a, b, o.join); if (R.tall) { R.pic(s[0], 0.5, 0.31, 1, 0.62, a, b, { enter: "fall" }); say && R.block(say, { most: 0.84, ...o.words }).put(0.5, 0.8, a + 0.2, b); } else { R.pic(s[0], left ? 0.28 : 0.72, 0.5, 0.56, 1, a, b, { enter: left ? "left" : "right" }); say && R.block(say, { most: 0.36, ...o.words }).put(left ? 0.78 : 0.22, 0.5, a + 0.2, b); } }
};

/** What is shown of the files: every photo once, films at more than one place when there are few files. Each is { m, at } with the place as a part of the film. */
export function shots(media, want) {
  const l = media.filter(m => m.kind === "photo" || m.kind === "video"), n = l.map(() => 1); let more = want - l.length;
  while (more > 0) { let best = -1, top = 5; l.forEach((m, i) => { const left = m.kind === "video" ? m.length / (n[i] + 1) : 0; if (left > top) { top = left; best = i; } }); if (best < 0) break; n[best]++; more--; }
  return l.flatMap((m, i) => Array.from({ length: n[i] }, (_, k) => ({ m, at: (k + 0.5) / n[i] })));
}

/** Makes the film. `words`: the texts by their names; `o`: { shape, song, voice, box } with `box` measuring a title. */
export function make(T, media, words, o) {
  const R = new Reel(o.shape || T.shape, o.box, T), s = o.song || songFor(T), all = shots(media, T.count || 10); if (!all.length) return null; R.voice = o.voice ? 0.9 : 0;
  const w = {}; for (const f of T.fields) { const v = words?.[f.id] ?? f.value; w[f.id] = f.many ? String(v).split("\n").map(x => x.trim()).filter(Boolean) : String(v).trim(); } const lines = w[T.fields.find(f => f.many)?.id] || [];
  // Beats of a quicker or slower piece count half or double, so that every picture stays about as long.
  const per = 60 / s.bpm, k = 2 ** Math.round(Math.log2(60 / (T.bpm || s.bpm) / per)), bar = s.bar === 3 || s.bar === 6 ? 3 : 4, count = n => Math.max(1, Math.round(((n * k) / 4) * bar)), plan = []; R.pace = (k * bar) / 4;
  const first = T.open(R, w), rest = all.length > (first.uses || 0) ? all.slice(first.uses || 0) : [], pool = T.perLine && lines.length ? lines.map((_, i) => (rest.length ? rest : all)[i % (rest.length || all.length)]) : rest; plan.push({ beats: count(first.beats), go: (a, b) => first.go(all, a, b) }); let i = 0;
  while (pool.length) { let [kind, beats, x = {}] = T.body[i % T.body.length]; if ((NEED[kind] || 1) > pool.length) { kind = T.rest || "full"; beats = Math.min(beats, T.restBeats || 4); x = {}; } const l = pool.splice(0, kind === "quick" ? Math.min(4, pool.length) : NEED[kind] || 1), n = i++, j = T.joins?.[n % T.joins.length]; plan.push({ beats: count(beats), go: (a, b) => { const q = { join: j && j !== "none" ? { kind: j, seconds: T.joinTime || 0.4 } : undefined, ...x }; (SCENES[kind] || T.scenes[kind])(R, l, a, b, q, n, w); T.each?.(R, n, a, b, w, lines[n], l, kind); } }); }
  // The last page: long enough to read, and no longer than `T.last` seconds together with the last sound of the piece.
  const last = T.close(R, w), tail = T.tail || 2.2, stay = T.last || 5.8; let hold = count(last.beats); while (hold - 2 >= 4 && hold * per + tail > stay) hold -= 2; plan.push({ beats: hold, end: true, go: (a, b) => last.go(all, a, b) });
  // The music in the length of the film, and the pages on its beats.
  const total = plan.reduce((n, q) => n + q.beats, 0), one = s.one || 0, want = (one + total) * per + 1.2, parts = arrange(s, want), m = musicMedia(s, parts), B = m.beats, over = parts[parts.length - 1][1] >= s.length - 0.001, from = parts[0][0] === 0 ? one : 0; R.beats = B; let left = B.length - 1 - from - total;
  if (over) { const q = plan[plan.length - 1]; q.beats += left; for (let z = plan.length - 2; q.beats < 4 && z >= 0; z--) { const g = Math.min(4 - q.beats, Math.max(0, plan[z].beats - Math.max(2, z ? 2 : plan[z].beats * 0.75))) | 0; plan[z].beats -= g; q.beats += g; }
    // Beats left over go to the pages in the middle, two at a time, the shortest page first.
    const mid = plan.slice(1, -1); while (mid.length && q.beats - 2 >= 4 && (q.beats - 1) * per + tail > stay) { const l = mid.reduce((x, y) => (y.beats <= x.beats ? y : x)); l.beats += 2; q.beats -= 2; } }
  const end = over ? Math.min(m.length, B[B.length - 1] + tail) : Math.min(want, m.length); let at = from, a = 0; plan.forEach((q, n) => { at += q.beats; const b = q.end ? end : Math.min(end - 0.5, B[Math.min(B.length - 1, at)]); q.go(a, b); a = b; });
  // The main row: a change of pictures lies around the beat, half before it and half after.
  const M = R.main; M.forEach((q, n) => { const l = M[n + 1], j = l && q.join && q.join.kind !== "none" ? Math.min(q.join.seconds, 0.6 * (q.b - q.a), 0.6 * (l.b - l.a)) : 0; q.j = j; const long = tick(q.b - q.a + ((M[n - 1]?.j || 0) + j) / 2), c = q.c, was = clipSeconds(c); if (isStill(c)) c.to = long; else { const d = (long - was) * c.speed; c.to = Math.min(c.length, c.to + d); if (c.to - c.from < long * c.speed - 0.001) { c.from = Math.max(0, c.to - long * c.speed); if (c.to - c.from < long * c.speed - 0.001) c.speed = Math.max(0.1, (c.to - c.from) / long); } } const back = (M[n - 1]?.j || 0) / 2; for (const x of c.keys) x.at = x.at <= 0.001 ? 0 : tick(x.at + back); c.join = j ? { kind: q.join.kind, seconds: tick(j) } : { ...NONE }; });
  const p = R.p; p.clips = M.map(q => q.c); T.over?.(R, end, w); const used = new Set([...p.clips, ...p.layers.map(l => l.clip)].map(c => c.media)); p.media = [...media.filter(x => used.has(x.id)), ...p.media, m];
  const x = soundOf(m, 0); x.volume = o.voice ? 0.55 : 0.8; x.gives = !!o.voice; x.to = Math.min(m.length, end); x.fadeOut = over ? Math.max(0.2, Math.min(1.5, x.to - B[B.length - 1] || 0.2)) : 2.5; x.row = p.sounds.reduce((n, q) => Math.max(n, q.row + 1), 0); p.sounds.push(x); p.name = w.title || T.name; return read(JSON.parse(write(p)));
}
