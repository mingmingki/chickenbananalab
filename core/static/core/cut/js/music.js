// The music that comes with the program: pieces made with AI. A piece can be made shorter or longer. It is then cut at beats where it sounds alike, so that it still ends when the film ends.
import { uid, filmSeconds, soundEnd, mediaOf } from "@cut/model";
import { SONGS } from "@cut/songs";

export { SONGS };
export const MUSIC_GROUPS = [["bright", "밝은 일상"], ["cafe", "카페·재즈"], ["calm", "잔잔한"], ["lofi", "로파이"], ["up", "신나는"], ["event", "축하·명절"], ["trip", "여행·계절"], ["work", "회사·제품"], ["news", "뉴스·정보"], ["touch", "감동"], ["grand", "웅장한"], ["fun", "재미있는"], ["kids", "아이·동화"], ["old", "국악·옛이야기"], ["dark", "긴장"], ["rest", "쉼·명상"]];
const HEAD = "cut:music/", AHEAD = 0.03, REST = 1.2, AGAIN = 2.6, RUN = 8, FADE = 4.2, open = new Map(), n36 = (s, i, n) => parseInt(s.slice(i, i + n), 36);
/** The piece a file of a project comes from. */
export const songOf = m => (m?.path?.startsWith(HEAD) ? SONGS.find(s => s.id === m.path.slice(HEAD.length).split("/")[0]) || null : null);
/** The pieces of time `[from, to]` a path stands for: "cut:music/m01" is the whole piece, "cut:music/m01/0-9ix_v1c-2abc" parts of it (thousandths of a second, base 36). */
export function planOf(path) { const [id, p] = path.slice(HEAD.length).split("/"), s = SONGS.find(x => x.id === id); if (!s) return null; return { id, parts: p ? p.split("_").map(q => q.split("-").map(v => parseInt(v, 36) / 1000)) : [[0, s.length]] }; }
/** Beats, places to go on somewhere else, and places to begin. */
function read(s) {
  let o = open.get(s.id); if (o) return o; const b = [s.first / 1000]; for (let i = 0; i < s.beats.length; i += 2) b.push(b[b.length - 1] + n36(s.beats, i, 2) / 1000); const jumps = b.map(() => []); for (let i = 0; i < s.jumps.length; i += 6) jumps[n36(s.jumps, i, 2)].push([n36(s.jumps, i + 2, 2), (n36(s.jumps, i + 4, 1) / 8) ** 2, (n36(s.jumps, i + 5, 1) - 18) / 1000]);
  const starts = []; for (let i = 0; i < s.starts.length; i += 2) starts.push(n36(s.starts, i, 2)); const loud = b.map(t => n36(s.wave, Math.min(s.wave.length - 1, Math.floor((t / s.length) * s.wave.length)), 1) / 35); o = { b, jumps, starts, loud, per: (b[b.length - 1] - b[0]) / (b.length - 1) }; open.set(s.id, o); return o;
}
/**
 * The parts of a piece that last about `want` seconds: the last stroke comes a moment before the end. The fewest and best joints win. A long film hears the piece again from the beginning after its end.
 * When there is no good way to the end, the piece goes on until the film is over: then the last part does not reach the end of the piece, and it has to fade out.
 */
export function arrange(s, want) {
  const { b, jumps, starts, loud, per } = read(s), E = s.end, whole = [[0, s.length]]; if (!(want > 0) || (want - b[E] > 0.45 && want - b[E] < REST + 1)) return whole;
  const N = Math.round((want - REST) / per), room = 8 + Math.ceil(N * 0.02), M = Math.ceil(want / per) + 1, W = E + 1, T = Math.max(M, N + room) + 2, again = Math.ceil((AGAIN + b[0]) / per); if (N < 4 || T * W > 9e6) return want < s.length ? [[0, want]] : whole;
  const cost = new Float32Array(T * W).fill(Infinity), from = new Int32Array(T * W).fill(-1), put = (t, i, c, f) => { if (t >= T) return; const k = t * W + i; if (c < cost[k]) { cost[k] = c; from[k] = f; } }, dull = want < 45 ? i => Math.max(0, 0.6 - loud[i]) * 0.35 : () => 0;
  put(Math.round(b[0] / per), 0, 0, -1); for (const i of starts) if (i && i < E - 4) put(0, i, 1.2, -1); // at the head of a part, or else at the head of any bar
  for (let i = s.one, half = s.bar % 2 ? s.bar : s.bar / 2; i < E - 4; i += half) if (i) put(0, i, (i - s.one) % s.bar ? 2.3 : 1.7, -1);
  for (let t = 0; t < T; t++) { for (let i = 0; i < E; i++) { const c = cost[t * W + i]; if (c === Infinity) continue; put(t + 1, i + 1, c + dull(i), t * W + i); for (const [j, q] of jumps[i]) { const r = Math.min(RUN, E - j); if (r > 0) put(t + r, j + r, c + q + 1.5, t * W + i); } } if (cost[t * W + E] < Infinity) put(t + again, 0, cost[t * W + E] + 4, t * W + E); }
  // Back along the way: a step that is not "one beat on" is a joint.
  const way = best => { const parts = []; let end = best % W === E ? s.length : b[best % W], k = best; for (;;) { const p = from[k]; if (p < 0) break; const t = Math.floor(k / W), i = k % W, u = Math.floor(p / W), h = p % W; if (h === E) { parts.unshift([0, end]); end = Math.min(s.length, b[E] + AGAIN); } else if (!(t === u + 1 && i === h + 1)) { const j = i - (t - u), late = jumps[h].find(x => x[0] === j)?.[2] || 0; parts.unshift([b[j] - AHEAD + late, end]); end = b[h] - AHEAD; } k = p; } const first = k % W; parts.unshift([first ? Math.max(0, b[first] - AHEAD) : 0, end]); return parts.filter(([a, z]) => z - a > 0.02); };
  // Beats are not all equally long, so every way to the end is measured: the last stroke must be heard, and not much too early.
  let best = null, top = Infinity; for (let t = Math.max(0, N - room); t < Math.min(T, N + room); t++) { const c = cost[t * W + E]; if (c >= top) continue; const l = way(t * W + E), off = want - (long(l) - s.length + b[E]); if (off < 0.45) continue; const x = c + (off < REST ? (REST - off) * 1.2 : (off - REST) * 0.7) + (off > 3 ? off : 0); if (x < top) { top = x; best = l; } }
  for (let t = M; t < T; t++) { let k = -1, c = top; for (let i = 0; i < E; i++) if (cost[t * W + i] + FADE < c) { c = cost[t * W + i] + FADE; k = t * W + i; } if (k < 0) continue; const l = way(k); let over = long(l) - want; if (over < 0 && t < T - 1) continue; while (over > 0.001) { const z = l[l.length - 1], n = z[1] - z[0]; if (n > over + 0.5 || l.length < 2) { z[1] -= over; over = 0; } else { l.pop(); over -= n; } } best = l; break; }
  return best ? best.map(([x, y]) => [Math.round(x * 1000) / 1000, Math.round(y * 1000) / 1000]) : want < s.length ? [[0, want]] : whole;
}
const long = parts => parts.reduce((n, [a, z]) => n + z - a, 0);
/** An entry for the list of files of a project. The beats are known, so cuts can lie on them at once. */
export function musicMedia(s, parts = [[0, s.length]]) {
  const whole = parts.length === 1 && parts[0][0] === 0 && parts[0][1] === s.length, { b } = read(s), beats = []; let at = 0; for (const [a, z] of parts) { for (const t of b) if (t >= a - 0.001 && t < z - 0.05 && t <= b[s.end] + 0.01) beats.push(Math.round((at + t - a) * 1000) / 1000); at += z - a; }
  return { id: uid(), kind: "sound", name: s.name, path: HEAD + s.id + (whole ? "" : "/" + parts.map(p => p.map(v => Math.round(v * 1000).toString(36)).join("-")).join("_")), width: 0, height: 0, length: Math.round(long(parts) * 1000) / 1000, rate: 0, sound: true, bytes: 0, made: false, beats };
}
/** Gives a sound of the film another length. `want` = 0: the whole piece as it is. */
export function layMusic(p, x, s, want) {
  const parts = want ? arrange(s, want) : [[0, s.length]], fresh = musicMedia(s, parts), old = p.media.find(m => m.path === fresh.path), m = old || fresh; if (!old) p.media.push(m); const was = x.media, hit = m.length - (s.length - read(s).b[s.end]); Object.assign(x, { media: m.id, name: s.name, length: m.length, from: 0, to: m.length }); x.fadeOut = 0; if (!want) return tidy(p, x, was);
  if (parts[parts.length - 1][1] < s.length - 0.001) { x.to = Math.min(want, m.length); x.fadeOut = Math.round(Math.min(3, want / 4) * 10) / 10; } else if (m.length > want) { x.to = want; x.fadeOut = Math.round(Math.min(1.5, Math.max(0.2, want - hit)) * 10) / 10; }
  return tidy(p, x, was);
}
function tidy(p, x, was) { if (was !== x.media && !p.sounds.some(q => q.media === was)) p.media = p.media.filter(q => q.id !== was || !q.path.startsWith(HEAD)); return x; }
/** The film has become shorter (it was `was` seconds long): music that went to its end still ends with it. */
export function refit(p, was) {
  const long = filmSeconds(p); for (const x of p.sounds) { if (x.voice) continue; const end = soundEnd(x); if (end < was - 0.6 || end <= long + 0.02 || x.start >= long - 1) continue; const s = x.speed === 1 && x.from < 0.05 ? songOf(mediaOf(p, x.media)) : null; if (s) layMusic(p, x, s, long - x.start); else { x.to = x.from + (long - x.start) * x.speed; x.fadeOut = Math.max(x.fadeOut || 0, Math.min(2, (long - x.start) / 3)); } } p.sounds = p.sounds.filter(x => x.voice || x.start < long - 0.1);
}
