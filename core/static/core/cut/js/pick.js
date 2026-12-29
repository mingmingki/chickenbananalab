// Short films out of a long one. The parts are found by what is said and how it is said; the person chooses. Whether people will like them, nobody can know here.
import { copy, uid, write, newTitle, pose, tick, filmSeconds, ratio, lines, allLines, lineTitle, addCues, dress, takeOut, settle, topRow, titleEnd, letters } from "@cut/model";
import { speech, holes, onlySpoken } from "@cut/hear";
import { refit } from "@cut/music";

export const LONG = { half: { name: "30초 안팎", goal: 30, from: 18, to: 38 }, one: { name: "1분 안팎", goal: 52, from: 35, to: 59 }, three: { name: "3분까지", goal: 130, from: 70, to: 175 } };
export const WHY = { asks: "질문으로 시작", hook: "눈길 끄는 첫마디", number: "숫자가 나옴", dense: "쉬지 않고 말함", loud: "목소리에 힘이 있음", topic: "한 가지 이야기" };
/** Words that lean on what was said before are a bad beginning. */
const LEANING = new Set("그래서 그리고 근데 그런데 그러니까 그러면 그럼 하지만 그렇지만 그러다가 그러다 그래도 또한 아무튼 어쨌든 왜냐하면 따라서 그래가지고 and but so then because also anyway".split(" "));
/** The end of a film is no beginning. */
const LEAVING = ["다음에 또", "다음 영상에서", "봐 주셔서", "봐주셔서", "시청해", "구독", "안녕히", "see you", "thanks for watching", "subscribe"];
const HOOKS = ["비밀", "이유", "방법", "꿀팁", "실수", "절대", "사실은", "알고 보니", "처음으로", "드디어", "충격", "놀라", "대박", "진짜로", "가장", "제일", "최고", "최악", "반전", "주의", "꼭", "모르", "결국", "secret", "why", "how to", "never", "mistake", "best", "worst", "actually"];
const ENDS = ["니다", "니까요", "니까", "어요", "아요", "해요", "에요", "예요", "네요", "세요", "군요", "래요", "대요", "까요", "거든요", "잖아요", "지요", "죠", "이야", "거야", "했다", "였다", "었다", "았다", "한다", "이다"];
const COMMON = new Set("이거 그거 저거 이제 그냥 정말 진짜 너무 우리 여기 거기 저희 제가 오늘 지금 이렇 그렇 있는 있어 있습 없는 하는 하고 해서 합니 했습 때문 그래 그런 이런 많이 조금 같아 같은 약간 about there their really would could becaus things".split(" "));
const bare = w => w.toLowerCase().replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, ""), head = s => bare(s.trim().split(/\s+/)[0] || "");
const ends = s => /[.?!。？！…]$/.test(s) || ENDS.some(e => (s.split(/\s+/).pop() || "").endsWith(e));
const asks = s => /[?？]/.test(s) || ["까요", "나요", "니까", "을까", "일까"].some(e => s.replace(/[^\p{L}\p{N}]+$/u, "").endsWith(e)) || ["왜 ", "어떻게 ", "무엇", "혹시 "].some(e => s.startsWith(e));
/** The beginning of a word is enough to know it again; Korean hangs its little words behind. */
export const stems = s => s.toLowerCase().split(/[^\p{L}]+/u).flatMap(w => (/[가-힣]/.test(w) ? (w.length >= 2 && !LEANING.has(w) ? [w.slice(0, 2)] : []) : w.length >= 5 ? [w.slice(0, 6)] : []));

/** What is said, sentence by sentence. Where nobody wrote full stops, the endings of Korean sentences and the pauses tell. */
export function sentences(cues) {
  const out = []; let now = null; cues.forEach((c, i) => {
    const t = c.text.replace(/\s+/g, " ").trim(); if (!t) return; if (now) { now.to = c.end; now.text += " " + t; } else now = { from: c.start, to: c.end, text: t, ends: false };
    const gap = i + 1 < cues.length ? cues[i + 1].start - c.end : 9, full = ends(t); if (full || gap > 0.9 || (now.to - now.from > 14 && gap > 0.2)) { now.ends = full || gap > 0.9; out.push(now); now = null; }
  }); if (now) out.push(now); return out;
}
/** Without the sounds and little words people begin with. */
export function plain(s, all) { let w = s.trim().split(/\s+/); while (w.length > 2 && (/^(음+|어+|아|자|네|그|저)[,.…]*$/.test(w[0]) || (all && LEANING.has(bare(w[0]))))) w = w.slice(1); return w.join(" "); }
/** How well a film can begin with this sentence, and why. */
export function opening(s) { const low = s.toLowerCase(), why = []; let open = 0; if (asks(s)) { open += 1; why.push("asks"); } if (HOOKS.some(h => low.includes(h))) { open += 0.7; why.push("hook"); } if (/\d/.test(s)) { open += 0.35; why.push("number"); } if (LEANING.has(head(s))) open -= 1.1; if (s.length < 5) open -= 0.4; if (LEAVING.some(x => low.includes(x))) open -= 1; return { open, why }; }
/** The best parts, the best one first: { from, to, first, text, why, score }. They hardly overlap. */
export function parts(cues, levels, film, want, most = 8) {
  const l = sentences(cues), R = LONG[want]; if (!l.length) return []; const words = l.map(x => stems(x.text).filter(w => !COMMON.has(w))), whole = {}; words.flat().forEach(w => { whole[w] = (whole[w] || 0) + 1; });
  // The voice of every second, and how strong it usually is.
  const talk = levels?.length ? speech(levels) : [], strong = (a, b) => { const i = Math.max(0, Math.floor(a * 100)), j = Math.min(levels?.length || 0, Math.floor(b * 100)), s = []; if (j - i <= 100) return null; for (let k = i; k < j; k += 5) if (levels[k] > -50) s.push(levels[k]); s.sort((x, y) => x - y); return s.length > 20 ? s[Math.floor((s.length * 3) / 4)] : null; }, usual = strong(0, film);
  const talks = (i, j) => { const a = l[i].from, b = l[j].to; let t = 0; if (talk.length) for (const [x, y] of talk) t += Math.max(0, Math.min(b, y) - Math.max(a, x)); else for (let k = i; k <= j; k++) t += l[k].to - l[k].from; return t / Math.max(0.1, b - a); }, all = [];
  l.forEach((s, i) => {
    if (i && !l[i - 1].ends) return; const first = s.text, { open, why } = opening(first); let best = null;
    for (let j = i; j < l.length && l[j].to - s.from <= R.to; j++) {
      const long = l[j].to - s.from; if (long < R.from) continue; const gap = j + 1 < l.length ? l[j + 1].from - l[j].to : 2, reasons = why.slice(); let score = open + (l[j].ends ? 0.6 : -0.6) + Math.min(0.35, gap * 0.35) - (Math.abs(long - R.goal) / R.goal) * 0.6; if (j + 1 < l.length && LEANING.has(head(l[j + 1].text))) score -= 0.25;
      const full = talks(i, j); score += (Math.min(0.95, full) - 0.7) * 1.6; if (full > 0.86) reasons.push("dense"); const v = usual == null ? null : strong(s.from, l[j].to); if (v != null) { score += Math.max(-0.5, Math.min(0.7, (v - usual) * 0.22)); if (v - usual > 1.4) reasons.push("loud"); }
      // Words that belong to this part and hardly to the rest: one story, told to its end.
      const here = {}; for (let k = i; k <= j; k++) for (const w of words[k]) here[w] = (here[w] || 0) + 1; const own = Object.entries(here).filter(x => x[1] >= 3).map(([w, n]) => (n / whole[w]) * Math.min(1, n / 5)).sort((a, b) => b - a).slice(0, 3).reduce((n, x) => n + x, 0); if (film > long * 1.6) { score += own * 0.45; if (own > 1.1) reasons.push("topic"); }
      if (!best || score > best.score) best = { from: s.from, to: l[j].to, first, text: l.slice(i, j + 1).map(x => x.text).join(" "), why: reasons, score };
    } if (best) all.push(best);
  });
  const out = []; for (const p of all.sort((a, b) => b.score - a.score)) { if (out.length >= most) break; if (out.every(o => Math.max(0, Math.min(o.to, p.to) - Math.max(o.from, p.from)) < Math.min(o.to - o.from, p.to - p.from) * 0.15)) out.push(p); }
  // A breath before and after, but nothing of what others say.
  return out.map((p, id) => { const before = l.filter(x => x.to <= p.from + 0.01).pop()?.to ?? 0, after = l.find(x => x.from >= p.to - 0.01)?.from ?? film; return { ...p, id, from: Math.max(0, Math.min(p.from, before), p.from - 0.15), to: Math.min(film, Math.max(p.to, Math.min(after - 0.03, p.to + 0.4))) }; });
}
/** The first words, short enough to be read at once, on two lines at most. */
export function headline(s) {
  const l = []; for (const w of s.split(/\s+/).filter(Boolean)) { if (l.length && [...l, w].join(" ").length > 24) break; l.push(w); } const trim = x => x.replace(/^[.,。、 ]+|[.,。、 ]+$/g, ""), t = trim(l.join(" ")); if (t.length <= 12 || l.length < 2) return t;
  let best = 1, off = Infinity; for (let i = 1; i < l.length; i++) { const d = Math.abs(l.slice(0, i).join(" ").length - l.slice(i).join(" ").length); if (d < off) { off = d; best = i; } } return l.slice(0, best).join(" ") + "\n" + trim(l.slice(best).join(" "));
}
/** A part of a film as a film of its own. `o`: { name, tall, cues (used when there are no subtitles yet), look (id of a subtitle style, "" = none or as it is), still (stretches without a voice that go away as well), head } */
export function short(film, x, o) {
  const p = copy(film), all = filmSeconds(p); p.id = uid(); p.name = o.name; p.post = { title: x.first.replace(/[.。]+$/, "").slice(0, 100), about: "", tags: film.post?.tags || "" }; if (o.tall) p.shape = "tall"; const look = allLines.find(s => s.id === o.look);
  if (look) { if (lines(p).length) dress(p, look); else addCues(p, o.cues.filter(c => c.start >= x.from - 0.3 && c.end <= x.to + 0.6), lineTitle(p, look)); }
  const gone = (o.still || []).map(([a, b]) => [Math.max(a, x.from), Math.min(b, x.to)]).filter(([a, b]) => b - a > 0.05); if (x.from > 0.05) gone.push([0, x.from]); if (x.to < all - 0.05) gone.push([x.to, all]); takeOut(p, gone);
  refit(p, all); const long = filmSeconds(p);
  if (o.head) { const tall = ratio(p) < 1, t = newTitle({ text: headline(x.first), start: 0, seconds: tick(long), pose: pose({ y: tall ? 0.15 : 0.13, size: tall ? 1 : 0.9 }), enter: "none", leave: "none", loop: "none", style: letters({ font: "Black Han Sans", outline: 0.14, outlineColor: 0x101014, shadow: 0.3 }) }); t.row = topRow(p, 0, titleEnd(t)); p.titles.push(t); } settle(p); return p;
}
/** The pauses that go away when a short film is made tighter. */
export const pauses = (p, levels) => { const s = speech(levels); return onlySpoken(holes(s, filmSeconds(p), 0.6, 0.12, 0.18), p, s); };
export const packed = p => write(p);
