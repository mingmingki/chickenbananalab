// Listens to a film: where somebody speaks, where the beat is, and what is said. Nothing leaves this browser.
import { Mix, fft } from "@cut/audio";
import { RATE, Trouble } from "@cut/media";
import { copy, filmSeconds, mediaOf, places } from "@cut/model";

const rest = () => new Promise(r => setTimeout(r, 0)), stopped = s => { if (s?.aborted) throw new DOMException("그만둠", "AbortError"); };

// ---- the voices of a film
export const anyVoice = p => { const loud = c => c.kind === "video" && c.sound && c.volume > 0 && mediaOf(p, c.media)?.sound; return p.clips.some(loud) || p.layers.some(l => loud(l.clip)) || p.sounds.some(s => s.voice); };
/** The film with nothing but what is said in it. */
export function voices(p, clean = 60) { const q = copy(p); q.sounds = q.sounds.filter(s => s.voice); q.main.muted = false; const plain = c => { delete c.tune; c.volume = c.volume > 0 ? 1 : 0; c.fadeIn = 0; c.fadeOut = 0; c.clean = Math.max(c.clean || 0, clean); }; q.clips.forEach(plain); q.layers.forEach(l => plain(l.clip)); q.sounds.forEach(plain); return q; }
/** Goes through the voices once: how loud they are a hundred times a second, in decibels, and (if wanted) the sound itself with 16,000 numbers a second. */
export async function listen(p, lib, o = {}) {
  const q = voices(p, o.clean), long = filmSeconds(p), mix = new Mix(q, lib), n = Math.ceil(long * 100), levels = new Float32Array(n).fill(-100), keep = o.sound ? new Float32Array(Math.ceil(long * 16000)) : null; if (mix.empty) throw new Trouble("말소리가 들어 있는 영상이나 녹음이 없습니다."); mix.seek(0);
  // A soft filter before two of three numbers are left out, so high tones do not come back as wrong ones.
  const F = 24, taps = Float32Array.from({ length: 2 * F + 1 }, (_, i) => { const x = i - F, c = 7200 / RATE, s = x === 0 ? 2 * c : Math.sin(2 * Math.PI * c * x) / (Math.PI * x); return s * (0.54 + 0.46 * Math.cos((Math.PI * x) / F)); }); let tail = new Float32Array(2 * F), out = 0; const size = 48000;
  for (let at = 0; at < n * 480; at += size) {
    stopped(o.signal); const [L, R] = await mix.next(size); for (let i = 0; i < size; i++) L[i] = (L[i] + R[i]) * 0.5; for (let i = 0; i < 100; i++) { const k = at / 480 + i; if (k >= n) break; let s = 0; for (let j = i * 480; j < i * 480 + 480; j++) s += L[j] * L[j]; levels[k] = 10 * Math.log10(Math.max(1e-10, s / 480)); }
    if (keep) { const x = new Float32Array(2 * F + size); x.set(tail); x.set(L, 2 * F); for (let i = 0; i < size; i += 3) { if (out >= keep.length) break; let s = 0; for (let k = 0; k <= 2 * F; k++) s += x[i + k] * taps[k]; keep[out++] = s; } tail = x.slice(size); } o.on?.(Math.min(1, (at + size) / (n * 480))); await rest();
  }
  return { levels, sound: keep };
}

export const EARS = [["soft", "숨소리도 남기기", 38], ["usual", "보통", 30], ["hard", "작은 소리도 자르기", 22]];
/** Stretches in which somebody speaks. The loudness of the voice is measured around every second, so a quiet speaker is not taken for silence. */
export function speech(l, ear = "usual") {
  const below = EARS.find(e => e[0] === ear)[2], n = Math.ceil(l.length / 100); if (!n) return []; const tops = Array.from({ length: n }, (_, i) => { let m = -100; for (let k = i * 100; k < Math.min(l.length, i * 100 + 100); k++) if (l[k] > m) m = l[k]; return m; }), high = s => { s = s.slice().sort((a, b) => a - b); return s[Math.floor((s.length - 1) * 0.8)]; }, spoken = tops.filter(v => v > -48); if (!spoken.length) return []; const all = high(spoken);
  const near = tops.map((_, i) => { const s = tops.slice(Math.max(0, i - 8), i + 9).filter(v => v > -48); return Math.min(all + 3, Math.max(all - 16, s.length ? high(s) : all)); }), out = []; let from = null;
  for (let i = 0; i <= l.length; i++) { const on = i < l.length && l[i] > Math.max(-52, near[Math.floor(i / 100)] - below); if (on) { if (from == null) from = i; } else if (from != null) { const a = from / 100, b = i / 100, z = out[out.length - 1]; from = null; if (z && a - z[1] < 0.12) z[1] = b; else out.push([a, b]); } } return out.filter(r => r[1] - r[0] > 0.07);
}
/** The holes between them that are long enough. A little room stays before and behind every sentence. */
export function holes(s, end, least, before, after) { if (!s.length) return []; const l = []; let at = 0; for (const [a, b] of [...s, [end, end]]) { if (a - at >= least) { const x = at === 0 ? 0 : at + after, y = a >= end ? end : a - before; if (y - x > 0.05) l.push([x, y]); } at = Math.max(at, b); } return l; }
/** Pictures without a single word are left alone: they were put there to be looked at. */
export function onlySpoken(l, p, s) { let out = l; for (const q of places(p)) { if (s.some(([a, b]) => Math.min(b, q.end) - Math.max(a, q.start) > 0.15)) continue; out = out.flatMap(([a, b]) => (q.end <= a || q.start >= b ? [[a, b]] : [[a, Math.min(b, q.start)], [Math.max(a, q.end), b]].filter(x => x[1] - x[0] > 0.05))); } return out; }

// ---- the beat
const LOW = RATE / 2, HOP = 512, WIN = 1024, STEP = HOP / LOW;
/** Finds the beats of a file, in seconds of the file. */
export async function beatsOf(a, on, signal) {
  const n = Math.floor((a.length * LOW - WIN) / HOP); if (n < 2 / STEP) return []; const shape = Float32Array.from({ length: WIN }, (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / WIN)), re = new Float32Array(WIN), im = new Float32Array(WIN), before = new Float32Array(WIN / 2), raw = new Float32Array(n), block = 64, L = new Float32Array((block * HOP + WIN) * 2), R = new Float32Array(L.length);
  for (let b = 0; b < n; b += block) { stopped(signal); await a.pcm(b * HOP * 2, L.length, L, R); for (let q = 0; q < block && b + q < n; q++) { const s = q * HOP * 2; for (let i = 0; i < WIN; i++) { const j = s + i * 2; re[i] = (L[j] + L[j + 1] + R[j] + R[j + 1]) * 0.25 * shape[i]; im[i] = 0; } fft(re, im); let sum = 0; for (let k = 1; k < WIN / 2; k++) { const v = Math.log1p(Math.hypot(re[k], im[k]) * 4), d = v - before[k]; if (d > 0) sum += d; before[k] = v; } raw[b + q] = sum; } if (b % 1024 === 0) { on?.(b / n); await rest(); } }
  return beatRow(raw).map(i => Math.max(0, i * STEP + (WIN * 0.72) / LOW));
}
function beatRow(raw) {
  const n = raw.length, near = Math.floor(0.6 / STEP), sums = new Float64Array(n + 1); for (let i = 0; i < n; i++) sums[i + 1] = sums[i] + raw[i]; const o = new Float64Array(n); let e = 0; for (let i = 0; i < n; i++) { const a = Math.max(0, i - near), b = Math.min(n, i + near + 1); o[i] = Math.max(0, raw[i] - (sums[b] - sums[a]) / (b - a)); e += o[i] * o[i]; } const spread = Math.sqrt(e / n); if (spread <= 0.05) return []; for (let i = 0; i < n; i++) o[i] /= spread;
  // How long one beat is: between 60 and 200 a minute, the usual speeds a little more likely.
  const low = Math.floor(60 / 200 / STEP), high = Math.floor(1 / STEP), same = lag => { let s = 0; for (let i = lag; i < n; i++) s += o[i] * o[i - lag]; return s / (n - lag); }, table = []; for (let lag = low - 1; lag <= high + 1; lag++) table.push(same(lag)); let best = low, top = -1; for (let lag = low; lag <= high; lag++) { const bpm = 60 / (lag * STEP), v = table[lag - low + 1] * Math.exp(-0.5 * (Math.log2(bpm / 120) / 0.8) ** 2); if (v > top) { top = v; best = lag; } } if (top <= 0.05) return [];
  const a = table[best - low], b = table[best - low + 1], c = table[best - low + 2], bow = a - 2 * b + c, period = best + (Math.abs(bow) > 1e-9 ? Math.min(0.5, Math.max(-0.5, (0.5 * (a - c)) / bow)) : 0);
  // The best chain of moments: each on new sound, each one beat after the last.
  const score = o.slice(), from = new Int32Array(n).fill(-1), n2 = Math.round(period / 2), far = Math.round(period * 2), cost = Array.from({ length: far + 1 }, (_, d) => (d ? -90 * Math.log(d / period) ** 2 : 0)); for (let t = n2; t < n; t++) { let m = -Infinity, k = -1; for (let d = n2; d <= far && t - d >= 0; d++) { const v = score[t - d] + cost[d]; if (v > m) { m = v; k = t - d; } } if (k >= 0 && m > 0) { score[t] += m; from[t] = k; } }
  let t = Math.max(0, n - far); for (let i = t; i < n; i++) if (score[i] > score[t]) t = i; const l = []; while (t >= 0) { l.push(t); t = from[t]; } l.reverse(); const heard = i => { for (let k = Math.max(0, i - 2); k <= Math.min(n - 1, i + 2); k++) if (o[k] > 0.4) return true; return false; }; while (l.length && !heard(l[0])) l.shift(); while (l.length && !heard(l[l.length - 1])) l.pop(); return l;
}

// ---- words
/** Pieces of at most 25 seconds that begin and end in silence. */
export function pieces(s, long) { const l = []; for (const [a, b] of s) { const z = l[l.length - 1]; if (z && a - z[1] < 0.9 && b - z[0] < 25) z[1] = b; else l.push([a, b]); } return l.flatMap(([a, b]) => { const o = []; while (b - a > 27) { o.push([a, a + 25]); a += 25; } o.push([a, b]); return o; }).map(([a, b]) => [Math.max(0, a - 0.2), Math.min(long, b + 0.25)]).filter(([a, b]) => b - a > 0.3); }
/** Sentences a speech model writes when it hears nothing. */
const GHOST = [/시청\s*해?\s*주?셔서\s*감사/, /구독\s*(과|하고|,)?\s*좋아요/, /다음\s*(영상|시간)에서?\s*(만나|봬|뵙)/, /^\s*(감사합니다|thank you( for watching)?|thanks for watching|you|bye)[.!\s]*$/i, /ご視聴ありがとう/, /字幕|MBC\s*뉴스|한글\s*자막/, /subtitles? by/i];
let worker = null, now = null;
export const canFast = async () => { try { const a = await navigator.gpu?.requestAdapter(); return a ? { f16: a.features.has("shader-f16") } : null; } catch { return null; } };
/** Loads the model once and keeps it. `on(part, text)` tells how far it is. */
export async function wake(conf, size, on, signal) {
  const gpu = await canFast(), key = size + (gpu ? "g" : "c"); if (now === key && worker) return; worker?.terminate(); worker = new Worker(`${conf.base}js/words-worker.js?v=${conf.ver}`, { type: "module" }); now = null;
  await new Promise((ok, no) => { const w = worker, end = () => { signal?.removeEventListener("abort", quit); }, quit = () => { w.terminate(); if (worker === w) worker = null; no(new DOMException("그만둠", "AbortError")); }; signal?.addEventListener("abort", quit); w.onmessage = ({ data: d }) => { if (d.part != null) on?.(d.part, d.text); else if (d.ready) { end(); now = key; ok(); } else if (d.bad) { end(); w.terminate(); worker = null; no(new Trouble(d.net ? "말소리를 알아듣는 파일을 내려받지 못했습니다. 인터넷 연결을 확인하고 다시 해 주세요." : "이 기기에서는 자동 자막을 시작하지 못했습니다. ‘빠르게’로 해 보거나 크롬 최신 버전을 써 주세요.")); } }; w.onerror = () => { end(); worker = null; no(new Trouble("이 브라우저에서는 자동 자막을 쓸 수 없습니다. 크롬이나 엣지 최신 버전에서 열어 주세요.")); }; w.postMessage({ load: size, gpu: !!gpu, f16: !!gpu?.f16 }); });
}
const hear = (sound, lang, signal) => new Promise((ok, no) => { const w = worker, quit = () => { w.terminate(); worker = null; now = null; no(new DOMException("그만둠", "AbortError")); }, end = () => signal?.removeEventListener("abort", quit); signal?.addEventListener("abort", quit); w.onmessage = ({ data: d }) => { if (d.words) { end(); ok(d.words); } else if (d.bad) { end(); no(new Trouble("말소리를 알아듣는 중에 메모리가 부족했습니다. ‘빠르게’로 다시 해 보세요.")); } }; w.postMessage({ hear: sound, lang }, [sound.buffer]); });
/** What is said, word by word, in seconds of the film. */
export async function wordsOf(sound, levels, lang, on, signal) {
  const s = speech(levels, "usual"), l = pieces(s, sound.length / 16000), all = l.reduce((n, [a, b]) => n + b - a, 0), out = []; let done = 0;
  for (const [a, b] of l) {
    stopped(signal); const part = sound.slice(Math.round(a * 16000), Math.round(b * 16000)); let top = 0; for (let i = 0; i < part.length; i++) { const v = Math.abs(part[i]); if (v > top) top = v; } if (top > 0.001) { const g = Math.min(12, 0.7 / top); if (g > 1.2) for (let i = 0; i < part.length; i++) part[i] *= g; }
    const words = await hear(part, lang, signal), text = words.map(w => w.text).join("").trim(); const talk = s.reduce((n, [x, y]) => n + Math.max(0, Math.min(y, b) - Math.max(x, a)), 0); if (text && !(GHOST.some(g => g.test(text)) && (talk < 2.5 || text.length > 14)) && !loops(words)) out.push(...tidy(words, a, b, s)); done += b - a; on?.(done / all, text);
  }
  return out;
}
/** The same words again and again: the model has lost its way. */
const loops = w => { const t = w.map(x => x.text.trim()); if (t.length < 12) return false; const m = {}; t.forEach(x => { m[x] = (m[x] || 0) + 1; }); return Math.max(...Object.values(m)) > t.length * 0.6; };
/** Times that fit to what is heard: no word before its sentence begins, none longer than it can be. */
function tidy(words, a, b, s) {
  const l = []; let last = a; for (const w of words) { const t = w.text.trim(); if (!t) continue; let x = Math.max(last, a + (w.from ?? 0)), y = Math.max(x + 0.04, a + (w.to ?? w.from ?? 0)); const near = s.find(([p, q]) => x < q + 0.05 && y > p - 0.05); if (near) { if (x < near[0] - 0.05) x = Math.min(near[0], y - 0.04); if (y > near[1] + 0.4 && near[1] > x) y = near[1] + 0.1; } if (y - x > 2) y = x + 2; if (/^[.,?!。、…]+$/.test(t) && l.length) { l[l.length - 1].text += t; continue; } x = Math.min(x, b); l.push({ text: t, start: x, end: Math.min(b, Math.max(x + 0.04, y)) }); last = l[l.length - 1].start; } return l;
}
