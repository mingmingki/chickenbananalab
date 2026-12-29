// Subtitles in another language. Browsers that have a translator of their own do it on this device; everywhere else the text goes to a translator by copy and paste. Whole sentences are translated and laid back into their lines.
import { h, btn, seg, dialog, toast, work, pick, save } from "@cut/ui";
import { lines, titleEnd, tick, copy, find, remove, writeSrt } from "@cut/model";

export const KNOWN = [["en", "영어"], ["ja", "일본어"], ["zh", "중국어 간체"], ["zh-Hant", "중국어 번체"], ["es", "스페인어"], ["fr", "프랑스어"], ["de", "독일어"], ["pt", "포르투갈어"], ["it", "이탈리아어"], ["ru", "러시아어"], ["ar", "아랍어"], ["hi", "힌디어"], ["id", "인도네시아어"], ["vi", "베트남어"], ["th", "태국어"], ["tr", "튀르키예어"], ["ko", "한국어"]];
const nameOf = id => KNOWN.find(k => k[0] === id)?.[1] || id;
/** The language of what is written, by its letters. */
export function guess(l) { const s = l.map(t => t.text).join(" "), n = r => (s.match(r) || []).length, a = [["ko", n(/[가-힣]/g)], ["ja", n(/[ぁ-んァ-ヶ]/g) * 2], ["zh", n(/[一-鿿]/g)], ["ru", n(/[а-яё]/gi)], ["ar", n(/[؀-ۿ]/g)], ["hi", n(/[ऀ-ॿ]/g)], ["th", n(/[฀-๿]/g)], ["en", n(/[a-z]/gi) * 0.6]].sort((x, y) => y[1] - x[1]); return a[0][1] ? a[0][0] : "ko"; }
/** Lines that belong to one sentence. Where nobody wrote full stops, every line stands for itself. */
export function groups(l) {
  const ends = s => /[.?!。？！…]$/.test(s.trim()); if (l.filter(t => ends(t.text)).length * 5 < l.length) return l.map((_, i) => [i]); const out = []; let now = [], long = 0;
  l.forEach((t, i) => { const p = now[now.length - 1]; if (p != null && (t.start - titleEnd(l[p]) > 1.2 || now.length >= 5 || long + t.text.length > 160)) { out.push(now); now = []; long = 0; } now.push(i); long += t.text.length; if (ends(t.text)) { out.push(now); now = []; long = 0; } }); if (now.length) out.push(now); return out;
}
export const asked = l => groups(l).map(g => g.map(i => l[i].text.replace(/\s*\n\s*/g, " ")).join(" "));
/** Translated sentences go back into the lines: each gets a share as long as its own, cut between words, best behind a comma. */
export function laid(answers, l) { const out = l.map(() => ""); groups(l).forEach((g, n) => parted((answers[n] || "").trim(), g.map(i => Math.max(1, l[i].text.length))).forEach((x, k) => { out[g[k]] = x; })); return out; }
export function parted(s, share) {
  if (share.length < 2) return [s]; const cuts = []; if (self.Intl?.Segmenter) { for (const x of new Intl.Segmenter(undefined, { granularity: "word" }).segment(s)) if (x.index && x.isWordLike) cuts.push(x.index); } else for (const m of s.matchAll(/\s+/g)) cuts.push(m.index + m[0].length);
  // Marks that open something stay with the word behind them.
  const places = cuts.map(c => { while (c > 0 && "\"'“‘(「『¿¡".includes(s[c - 1])) c--; return c; }), all = share.reduce((a, b) => a + b, 0), ends = []; let sum = 0, last = 0;
  for (const w of share.slice(0, -1)) { sum += w; const goal = (sum / all) * s.length, cost = c => Math.abs(c - goal) - (/[,.;:!?、，。]$/.test(s.slice(0, c).trim()) ? s.length * 0.09 : 0), free = places.filter(c => c > last && c < s.length).sort((a, b) => cost(a) - cost(b)); last = free.length ? free[0] : s.length; ends.push(last); }
  let from = 0; return [...ends, s.length].map(e => { const x = s.slice(from, Math.max(from, e)).trim(); from = Math.max(from, e); return x; });
}
/** Puts translated lines below the old ones, or in their place. A line that got nothing gives its time to the one before it. */
export function translated(p, l, news, below) {
  let before = null; const gone = new Set(); l.forEach((t, i) => { const n = news[i], x = find(p, t.id)?.x; if (!x) return; if (below) { if (n) x.sub = n; return; } if (!n) { if (before) { before.seconds = tick(titleEnd(x) - before.start); gone.add(x.id); } return; } x.text = n; x.sub = ""; x.words = []; before = x; }); if (gone.size) remove(p, gone);
}
const numbered = l => asked(l).map((s, i) => `${i + 1}. ${s}`).join("\n");
/** Reads the answer of a translator: numbered lines, in whatever way it writes the numbers. */
export function answered(text, count) { const out = []; let at = -1; for (const line of text.replace(/\r/g, "").split("\n")) { const m = line.match(/^[\s*>-]*[(（]?([0-9０-９]{1,5})\s*[.)）:、．。]\s*(.*)$/), n = m ? Number(m[1].normalize("NFKC")) : 0; if (m && n >= 1 && n <= count && (n === at + 1 || out[n - 1] === undefined)) { at = n; out[n - 1] = m[2].trim(); } else if (at > 0 && line.trim() && !/^```/.test(line.trim())) out[at - 1] += " " + line.trim(); } return Array.from({ length: count }, (_, i) => (out[i] || "").replace(/\*\*/g, "").trim()); }

export async function translate(app) {
  const l = lines(app.doc.p).map(copy); if (!l.length) { toast("먼저 자막을 만들어 주세요."); app.openTab("lines"); return; } app.player.pause(); const own = "Translator" in self, from0 = guess(l), o = { from: from0, way: "below", to: [from0 === "en" ? "ko" : "en"] }; let hand = !own;
  const box = h("div.stack"), draw = () => {
    const many = o.way === "files", ways = seg([["below", "아래에 함께"], ["instead", "번역으로 바꾸기"], ["files", "자막 파일로"]], o.way, v => { o.way = v; if (v !== "files" || hand) o.to = o.to.slice(0, 1); draw(); }, { wrap: true });
    const tongues = h("div.tongues", KNOWN.filter(k => k[0] !== o.from).map(([k, n]) => h("button", { type: "button", class: o.to.includes(k) ? "on" : "", onclick: () => { o.to = many && !hand ? (o.to.includes(k) ? o.to.filter(x => x !== k) : [...o.to, k]) : [k]; draw(); } }, n)));
    const text = h("textarea.tr-in", { rows: 6, placeholder: "번역된 글을 여기에 붙여 넣으세요. 줄 앞의 번호는 그대로 두세요.", oninput: () => { ready(); } }), got = h("p.note"), all = groups(l).length, ready = () => { const a = answered(text.value, all), n = a.filter(Boolean).length; got.textContent = text.value.trim() ? (n === all ? `${all}문장이 모두 맞습니다.` : `${all}문장 가운데 ${n}문장을 찾았습니다.${n ? " 빠진 줄은 비워 둡니다." : " 번호가 있는지 확인하세요."}`) : ""; go.disabled = !n; o.answer = a; };
    box.replaceChildren(ways, pick("지금 자막의 언어", KNOWN, o.from, v => { o.from = v; o.to = o.to.filter(x => x !== v); if (!o.to.length) o.to = [v === "en" ? "ko" : "en"]; draw(); }), h("h4", many && !hand ? "옮길 언어 (여러 개를 고를 수 있습니다)" : "옮길 언어"), tongues, ...(hand ? [
      h("ol.tr-how", h("li", "번역할 글을 복사합니다. ", btn("번역할 글 복사", async () => { const s = `아래 자막을 ${nameOf(o.to[0])}로 번역해 주세요. 줄 앞의 번호는 그대로 두고, 번역한 글만 써 주세요.\n\n${numbered(l)}`; try { await navigator.clipboard.writeText(s); toast("복사했습니다. 번역기나 AI 채팅에 붙여 넣으세요."); } catch { toast("복사하지 못했습니다.", { bad: true }); } }, { small: true, icon: "copy" })), h("li", "파파고, 구글 번역, ChatGPT 같은 곳에 붙여 넣어 번역합니다."), h("li", "번역된 글을 복사해서 아래에 붙여 넣습니다.")), text, got] : [h("p.note", "이 브라우저에 들어 있는 번역 기능으로 이 기기 안에서 번역합니다. 처음 쓰는 언어는 언어 파일을 내려받습니다.")]),
      h("p.note", many ? "유튜브 스튜디오의 자막 메뉴에 언어별로 올리면, 보는 사람이 자기 말로 볼 수 있습니다." : "번역은 틀릴 수 있습니다. 이름과 숫자는 꼭 한 번 봐 주세요."), own ? h("button.link", { type: "button", onclick: () => { hand = !hand; o.to = o.to.slice(0, 1); draw(); } }, hand ? "브라우저 번역 쓰기" : "다른 번역기로 하기") : h("p.note", "컴퓨터의 크롬 새 버전에서는 단추 하나로 번역됩니다."));
    go.textContent = many ? (o.to.length > 1 ? `${o.to.length}개 언어로 저장` : "자막 파일 저장") : "번역 넣기"; if (!hand) go.textContent = many ? go.textContent : "번역하기"; go.disabled = hand || !o.to.length; if (hand) ready();
  };
  const put = (to, a) => { const news = laid(a, l); if (o.way === "files") { const q = { ...copy(app.doc.p) }; translated(q, l, news, false); q.titles.forEach(t => { t.sub = ""; }); save(new Blob(["﻿" + writeSrt(q)], { type: "application/x-subrip" }), `${(app.doc.p.name || "자막").replace(/[\\/:*?"<>|]/g, " ")}.${to}.srt`); return; } app.doc.change(p => translated(p, l, news, o.way === "below"), { follow: false }); };
  const go = btn("", async () => {
    if (hand) { d.close(); put(o.to[0], o.answer); toast(o.way === "files" ? "자막 파일을 저장했습니다." : `자막을 ${nameOf(o.to[0])}로 옮겼습니다.`, o.way === "files" ? {} : { act: ["되돌리기", () => app.undo()] }); return; }
    // The translator has to be made while the click still counts, so the first one is asked for at once.
    const list = o.to.slice(), says = asked(l), tell = { f: null }, make = to => self.Translator.create({ sourceLanguage: o.from, targetLanguage: to, monitor(m) { m.addEventListener("downloadprogress", e => tell.f?.(e.loaded)); } }), first = make(list[0]); first.catch(() => {}); d.close();
    const r = await work("자막 번역하는 중", async (on, signal) => { const out = []; for (const [n, to] of list.entries()) { tell.f = v => on((n + v * 0.3) / list.length, `${nameOf(to)} 언어 파일을 내려받는 중`); let t; try { t = await (n ? make(to) : first); } catch (e) { console.warn(e); throw new Error(e.name === "NotSupportedError" ? `이 브라우저는 ${nameOf(o.from)}에서 ${nameOf(to)}로 번역하지 못합니다. ‘다른 번역기로 하기’를 써 보세요.` : "번역 기능을 시작하지 못했습니다. 인터넷 연결을 확인하거나 ‘다른 번역기로 하기’를 써 보세요."); } const a = []; for (const [i, s] of says.entries()) { if (signal.aborted) throw new DOMException("그만둠", "AbortError"); a.push(await t.translate(s)); on((n + 0.3 + (0.7 * (i + 1)) / says.length) / list.length, `${nameOf(to)}로 옮기는 중`); } t.destroy?.(); out.push([to, a]); } return out; });
    if (!r) return; for (const [to, a] of r) { put(to, a); if (r.length > 1) await new Promise(ok => setTimeout(ok, 400)); } if (o.way === "files") toast(`자막 파일 ${r.length}개를 저장했습니다.`); else { app.openTab("lines"); app.panels.lines?.go?.(1); toast(`자막을 ${nameOf(list[0])}로 옮겼습니다. 이름과 숫자를 확인하세요.`, { act: ["되돌리기", () => app.undo()] }); }
  }, { main: true }), d = dialog("자막 번역", box, { wide: true, foot: [btn("취소", () => d.close()), go] }); draw();
}
