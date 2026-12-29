// The film as a text: words that are taken away here are cut out of the film as well. The text is that of the subtitles.
import { h, btn, clock, toast, menu, check } from "@cut/ui";
import { lines, titleEnd, wordsOf, places, sourceAt, clipSeconds, layerEnd, soundEnd, mediaOf, takeOut, filmSeconds, copy } from "@cut/model";
import { refit } from "@cut/music";

/** Little words people say while they think; and those that often are such words. */
const SURE = new Set("어 음 으 엄 흠 아 에 어어 으음 음음 어음 um uh uhm erm hmm mm".split(" ")), MAYBE = new Set("그 저 뭐 막 이제 인제 약간 그냥 그러니까 like so well".split(" "));
const bare = w => w.toLowerCase().replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "");
/** The words of the subtitles and the pauses between them, in the time of the film. */
export function runs(p) {
  const out = []; let last = null; for (const t of lines(p)) {
    const e = titleEnd(t), w = wordsOf(t.text); if (last != null && t.start - last > 0.5) out.push({ kind: "pause", from: last, to: t.start, text: `쉼 ${(t.start - last).toFixed(1)}초` });
    if (w.length && w.length === t.words.length) w.forEach((x, i) => { const a = t.start + t.words[i]; out.push({ kind: "word", id: t.id, i, first: !i, from: a, to: Math.max(a, i + 1 < w.length ? t.start + t.words[i + 1] : e), text: x }); }); else out.push({ kind: "line", id: t.id, first: true, from: t.start, to: e, text: w.join(" ") || "…" }); last = e;
  } return out;
}
export const fillers = (l, more) => l.flatMap((r, i) => (r.kind === "word" && (SURE.has(bare(r.text)) || (more && MAYBE.has(bare(r.text)))) ? [i] : []));
/** How loud the voices are at a moment of the film, 0 to 255, as far as it was measured. */
export function loudness(app, p) {
  const pl = places(p), wave = (id, s) => { const m = mediaOf(p, id); if (!m?.sound) return 0; const w = app.lib.wave(m); return w.done ? w.list[Math.round(s * 50)] || 0 : null; };
  return t => { let v = 0; const add = x => { if (x == null) v = null; else if (v != null) v = Math.max(v, x); }; for (const q of pl) if (t >= q.start && t < q.end) { const c = p.clips[q.index]; if (c.kind === "video" && c.sound && c.volume > 0) add(wave(c.media, sourceAt(c, t - q.start))); } for (const l of p.layers) if (l.clip.kind === "video" && l.clip.sound && l.clip.volume > 0 && t >= l.start && t < layerEnd(l)) add(wave(l.clip.media, sourceAt(l.clip, t - l.start))); for (const s of p.sounds) if (s.voice && t >= s.start && t < soundEnd(s)) add(wave(s.media, s.from + (t - s.start) * s.speed)); return v; };
}
/** The quietest moment close to another one, so a cut does not go through a sound. */
export function calm(t, level, within = 0.08) { let best = t, low = Infinity; for (let k = -4; k <= 4; k++) { const x = t + (k * within) / 4, v = x < 0 ? null : level(x); if (v == null) continue; const n = v + Math.abs(k) * 2; if (n < low) { low = n; best = x; } } return best; }
/** Takes words out of the film. Gives the seconds that went away. */
export function cutRuns(p, l, on, level) {
  const cuts = [], drop = {}; let last = -9; for (const i of [...on].sort((a, b) => a - b)) { const r = l[i]; if (r.kind === "word") (drop[r.id] ||= new Set()).add(r.i); const n = cuts[cuts.length - 1]; if (n && i === last + 1 && r.from - n[1] < 0.5) n[1] = Math.max(n[1], r.to); else cuts.push([r.from, r.to]); last = i; }
  const was = filmSeconds(p), edge = cuts.map(([a, b]) => { const x = a < 0.02 ? 0 : calm(a, level), y = b > was - 0.02 ? was : calm(b, level); return y - x > 0.05 ? [x, y] : [a, b]; }); takeOut(p, edge, drop); refit(p, was); return was - filmSeconds(p);
}

export function script(app) {
  let l = [], on = new Set(), from = null, shown = "", now = -1, spans = [], drag = false, hand = "mouse"; const page = h("div.sc-p", { role: "textbox", "aria-readonly": "true", "aria-label": "영상의 글", tabindex: 0 }), say = h("span"), listen = btn("들어 보기", () => play(), { small: true, icon: "play" }), cut = btn("잘라 내기", () => go(), { small: true, main: true, icon: "cut" }), foot = h("div.sc-f", say, listen, cut);
  const top = h("div.row2", btn("군말 찾기", () => { const n = fillers(l, app.prefs.fillers); if (!n.length) { toast("군말을 찾지 못했습니다. 자동 자막이 ‘어’, ‘음’을 빼고 적는 때도 있습니다."); return; } on = new Set(n); from = null; draw(); reveal(spans[n[0]], true); toast(`‘어’, ‘음’ 같은 말 ${n.length}개를 골랐습니다. 확인하고 잘라 내세요.`); }, { small: true, icon: "search" }), btn("쉬는 곳", () => app.smart("silence"), { small: true, icon: "cut" }));
  /** Brings a word into sight without moving anything else on the screen. */
  const reveal = (s, middle) => { const q = page.closest(".pn-s"); if (!s || !q) return; const r = s.getBoundingClientRect(), b = q.getBoundingClientRect(), low = b.bottom - foot.offsetHeight - 8; if (middle || r.top < b.top + 4 || r.bottom > low) q.scrollTop += r.top - (b.top + (low - b.top) * (middle || app.player.playing ? 0.3 : r.top < b.top + 4 ? 0.1 : 0.8)); };
  const draw = () => { spans.forEach((s, i) => s.classList.toggle("on", on.has(i))); const long = [...on].reduce((n, i) => n + l[i].to - l[i].from, 0); say.textContent = on.size ? `${on.size}개 · ${long.toFixed(1)}초` : app.phone ? "낱말을 누르고, 끝 낱말을 한 번 더 누르세요." : "낱말을 누르거나 끌어서 고르세요."; listen.style.display = cut.style.display = on.size ? "" : "none"; };
  const range = (a, b) => { on = new Set(); for (let i = Math.min(a, b); i <= Math.max(a, b); i++) on.add(i); draw(); }, at = i => { app.player.pause(); app.player.seek(l[i].from + 0.01); }, pickAt = e => { const s = e.target.closest?.("[data-n]"); return s ? +s.dataset.n : null; };
  const play = () => { const n = [...on].sort((a, b) => a - b); app.player.pause(); app.player.seek(Math.max(0, l[n[0]].from - 0.6)); app.player.play(Math.min(app.player.seconds, l[n[n.length - 1]].to + 0.6)); };
  const go = () => { if (!on.size) return; app.player.pause(); const back = l[Math.min(...on)].from, level = loudness(app, app.doc.p), n = app.doc.change(p => cutRuns(p, l, on, level), { follow: false }); on = new Set(); from = null; app.player.seek(Math.max(0, back - 0.05)); toast(n > 0.05 ? `${n.toFixed(1)}초를 잘라 냈습니다.` : "글자를 지웠습니다.", { act: ["되돌리기", () => app.undo()] }); };
  page.addEventListener("pointerdown", e => { hand = e.pointerType; const i = pickAt(e); if (i == null) return; if (e.pointerType === "mouse") { if (e.button) return; e.preventDefault(); page.focus({ preventScroll: true }); if (e.shiftKey && from != null) { range(from, i); return; } from = i; range(i, i); at(i); drag = true; } });
  page.addEventListener("pointermove", e => { if (!drag) return; const i = pickAt({ target: document.elementFromPoint(e.clientX, e.clientY) || page }); if (i != null) range(from, i); }); addEventListener("pointerup", () => { drag = false; });
  // With a finger the page has to scroll, so words are tapped: one, and then the last one.
  page.addEventListener("click", e => { const t = e.target.closest?.("[data-t]"); if (t) { const n = l.flatMap((r, i) => (r.id === t.dataset.t ? [i] : [])); on = new Set(n); from = n[0]; draw(); at(n[0]); return; } if (hand === "mouse") return; const i = pickAt(e); if (i == null) return; if (on.has(i)) { on = new Set(); from = null; draw(); return; } if (from != null && on.size) range(from, i); else { from = i; range(i, i); at(i); } });
  page.addEventListener("contextmenu", e => { const i = pickAt(e); if (i == null) return; e.preventDefault(); if (!on.has(i)) { from = i; range(i, i); } menu(e, [{ name: "이 말 잘라 내기", icon: "cut", go }, { name: "들어 보기", icon: "play", go: play }]); });
  page.addEventListener("keydown", e => { if (e.key === "Backspace" || e.key === "Delete") { e.preventDefault(); e.stopPropagation(); go(); } else if (e.key === "Escape" && on.size) { e.stopPropagation(); on = new Set(); from = null; draw(); } else if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && from != null) { e.preventDefault(); e.stopPropagation(); const d = e.key === "ArrowLeft" ? -1 : 1, n = [...on].sort((a, b) => a - b), i = Math.max(0, Math.min(l.length - 1, e.shiftKey ? (n[0] === from ? n[n.length - 1] : n[0]) + d : from + d)); if (e.shiftKey) range(from, i); else { from = i; range(i, i); at(i); } reveal(spans[i]); } });
  const update = () => {
    const p = app.doc.p, k = JSON.stringify(lines(p).map(t => [t.id, t.start, t.seconds, t.text, t.words])); if (k === shown) return; shown = k; l = runs(p); on = new Set([...on].filter(i => i < l.length)); if (from != null && !on.size) from = null; now = -1; spans = []; const rows = []; let row = null;
    l.forEach((r, i) => { const s = h(r.kind === "pause" ? "i" : "span", { data: { n: i } }, r.text); spans.push(s); if (r.kind === "pause") { rows.push(h("p.sc-r", h("b"), h("div", s))); row = null; return; } if (r.first) { row = h("div"); rows.push(h("p.sc-r", h("b", { data: { t: r.id } }, clock(r.from)), row)); } row.append(s, " "); }); page.replaceChildren(...rows); draw(); for (const m of p.media) if (m.sound) app.lib.wave(m);
  };
  const time = () => { const t = app.player.t; let a = 0, b = l.length; while (a < b) { const m = (a + b) >> 1; if (l[m].from > t + 0.001) b = m; else a = m + 1; } const n = a > 0 && t < l[a - 1].to ? a - 1 : -1; if (n === now) return; spans[now]?.classList.remove("now"); now = n; const s = spans[n]; if (s) { s.classList.add("now"); if (app.player.playing) reveal(s); } };
  return { el: h("div.sc", top, h("p.note", "자막의 글에서 낱말을 지우면 영상도 그만큼 잘립니다."), page, check("‘그’, ‘뭐’, ‘이제’도 군말로 찾기", !!app.prefs.fillers, v => app.keep("fillers", v)), foot), update, time };
}
