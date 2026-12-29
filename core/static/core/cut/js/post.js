// What is written below a film when it is shown to others: title, text, tags, cover. Nothing is sent from here; the pages of the services do that with the account of their owner.
import { h, btn, seg, dialog, toast, save, slider, icon } from "@cut/ui";
import { filmSize, filmSeconds, lines, titleEnd, writeSrt, ratio } from "@cut/model";
import { makePicture } from "@cut/export";
import { sentences, opening, plain } from "@cut/pick";

export const SHORES = { tube: ["유튜브", "https://www.youtube.com/upload"], tiktok: ["틱톡", "https://www.tiktok.com/tiktokstudio/upload"], insta: ["인스타그램", "https://www.instagram.com/"] };
/** The words of the tag line: with or without #, divided by commas, blanks or new lines. A comma or a # allows blanks inside. */
export function tagsOf(s) { const l = /[,#，、\n]/.test(s) ? s.split(/[,#，、\n]/) : s.split(/\s+/), seen = new Set(); return l.map(x => x.trim()).filter(x => x && !seen.has(x.toLowerCase()) && seen.add(x.toLowerCase())); }
const hash = w => "#" + w.replace(/[^\p{L}\p{N}\p{M}_]/gu, ""), hashes = (p, most = 99) => tagsOf(p.tags).map(hash).filter(x => x.length > 1).slice(0, most).join(" ");
/** How YouTube counts tags: a comma between them, and two quotation marks for those with a blank. */
const weight = l => l.reduce((n, x) => n + x.length + (x.includes(" ") ? 2 : 0), 0) + Math.max(0, l.length - 1);
export const fitting = l => { const o = []; for (const x of l) { if (weight([...o, x]) > 500) break; o.push(x); } return o; };
/** Times at the beginning of lines, in seconds. */
export const timesIn = s => s.split("\n").flatMap(l => { const w = l.trim().match(/^(\d+(?::\d{1,2}){1,2})(?!\d)/)?.[1].split(":").map(Number); return w && w.slice(1).every(x => x < 60) ? [w.reduce((a, b) => a * 60 + b, 0)] : []; });
const good = (l, long) => l.length >= 3 && l[0] === 0 && [...l.slice(1), long].every((t, i) => t - l[i] >= 10);
/** Without the lines of chapters, which mean nothing outside of YouTube. */
const told = s => (timesIn(s).length < 3 ? s : s.split("\n").filter(l => !timesIn(l).length).join("\n").replace(/\n{3,}/g, "\n\n"));
export const about = p => [p.about.trim(), hashes(p, 3)].filter(Boolean).join("\n\n");
/** The one text of a service that knows no title. */
export const wordsFor = (to, p) => (to === "tube" ? about(p) : [p.title.trim(), told(p.about).trim(), hashes(p, to === "insta" ? 5 : 99)].filter(Boolean).join("\n\n"));
/** The marks of the timeline as lines of a description. A title that begins there gives the name, or else what is said there. */
export function chapters(p) {
  const long = filmSeconds(p), l = [0]; for (const m of p.marks) if (m - l[l.length - 1] >= 10 && long - m >= 10) l.push(m); if (l.length < 3) return ""; const said = sentences(lines(p).map(t => ({ start: t.start, end: titleEnd(t), text: t.text }))), cut = s => { s = plain(s, true).replace(/[.。]+$/, "").trim(); if (s.length <= 28) return s; const w = s.slice(0, 27).split(" "); return (w.length > 1 ? w.slice(0, -1).join(" ") : w[0]) + "…"; };
  return l.map((t, n) => { const s = Math.floor(t), z = v => String(v).padStart(2, "0"), time = long >= 3600 ? `${Math.floor(s / 3600)}:${z(Math.floor(s / 60) % 60)}:${z(s % 60)}` : `${Math.floor(s / 60)}:${z(s % 60)}`, big = p.titles.filter(x => !x.line && x.text.trim() && Math.abs(x.start - t) <= 2.5).sort((a, b) => Math.abs(a.start - t) - Math.abs(b.start - t))[0], talk = said.find(x => x.from >= t - 0.6 && x.from <= t + 4); return `${time} ${big ? cut(big.text) : n && talk ? cut(talk.text) : n ? `장면 ${n + 1}` : "시작"}`; }).join("\n");
}
/** What fits and what does not: [kind, text]. Only what the services say themselves stops anybody. */
export function look(to, f, p) {
  const l = [], tall = f.height > f.width * 1.01, min = Math.floor(f.seconds / 60), n = x => x.toLocaleString("ko-KR"), text = wordsFor(to, p).length;
  if (to === "tube") {
    l.push(f.height >= f.width * 0.99 && f.seconds <= 180 ? ["good", `3분 이하 ${tall ? "세로" : "정사각"} 영상이라 쇼츠로 올라갑니다.`] : tall ? ["mind", "세로 영상이지만 3분이 넘어서 쇼츠가 아닌 일반 영상으로 올라갑니다."] : ["good", "일반 영상으로 올라갑니다."]);
    if (f.seconds > 43200) l.push(["stop", "유튜브는 12시간까지 받습니다."]); else if (f.seconds > 900) l.push(["mind", `${min}분입니다. 15분이 넘는 영상은 전화번호를 인증한 계정만 올릴 수 있습니다.`]);
    if (p.title.length > 100) l.push(["stop", `제목은 100자까지입니다. 지금 ${p.title.length}자입니다.`]); if (text > 5000) l.push(["stop", `설명은 5,000자까지입니다. 지금 ${n(text)}자입니다.`]); if (weight(tagsOf(p.tags)) > 500) l.push(["mind", "태그가 많아서 앞의 것만 복사합니다."]);
    const c = timesIn(p.about); if (c.length) l.push(good(c, f.seconds) ? ["good", `설명의 시간 ${c.length}개가 챕터로 보입니다.`] : ["mind", "챕터로 보이려면 0:00부터 시작해서 3개 이상, 10초 넘게 떨어져 있어야 합니다."]);
  } else {
    l.push(tall ? ["good", "세로 영상이라 화면에 꽉 찹니다."] : ["mind", "가로 영상은 위아래가 비어 작게 보입니다. 세로로 만들면 꽉 찹니다."]);
    if (to === "tiktok") { if (f.seconds > 3600) l.push(["mind", `${min}분입니다. 틱톡은 이렇게 긴 영상을 받지 않을 수 있습니다.`]); if (text > 2200) l.push(["mind", "글이 2,200자를 넘어 뒤가 잘릴 수 있습니다."]); }
    else { if (f.seconds > 180) l.push(["mind", "3분이 넘는 릴스는 새로운 사람에게 추천되지 않습니다."]); if (text > 2200) l.push(["stop", `글은 2,200자까지입니다. 지금 ${n(text)}자입니다.`]); if (tagsOf(p.tags).length > 5) l.push(["mind", "해시태그는 앞의 5개만 넣습니다."]); }
  } return l;
}

// ---- suggestions out of what is said ---------------------------------------
/** Sentences that would make somebody look, best first. */
export function titlesFrom(cues) { const seen = new Set(); return sentences(cues).map(s => plain(s.text)).map(s => ({ text: s.replace(/[.。!]+$/, "").trim(), ...opening(s) })).filter(s => s.open > 0.6 && s.text.length >= 8 && s.text.length <= 45 && !seen.has(s.text) && seen.add(s.text)).sort((a, b) => b.open - a.open).slice(0, 4).map(s => s.text); }
const HANGS = ["에서는", "에서도", "으로는", "에서", "에게", "한테", "으로", "부터", "까지", "처럼", "보다", "하고", "이랑", "이나", "에는", "에도", "과", "와", "은", "는", "이", "가", "을", "를", "의", "로", "도", "만", "에", "랑"], EMPTY = new Set("이것 그것 저것 이거 그거 우리 저희 여기 거기 오늘 내일 지금 정말 진짜 다음 이번 하나 둘 셋 여러분 사람 때문 경우 정도 이야기 영상 시간 생각 이분 우선 마지막 모두 전부 조금 구독 좋아요 첫번째 두번째 세번째 번째 가운데 바로 그냥 the and you that this with for are was have not but they from what your can all just about it's i'm there here will would like know going really because them then when which their been were into some than".split(" "));
/** Nouns that come up again and again. Korean ones show themselves by the little words that hang on them. */
export function tagsFrom(cues, most = 10) {
  const all = new Map(), words = cues.flatMap(c => c.text.split(/[^\p{L}\p{N}]+/u)).filter(Boolean), add = (k, w, hung) => { const o = all.get(k) || { n: 0, hung: new Set(), w }; o.n++; if (hung) o.hung.add(hung); all.set(k, o); };
  for (const w of words) if (/^[가-힣]+$/.test(w)) { const tail = HANGS.find(e => w.endsWith(e) && w.length - e.length >= 2); add(tail ? w.slice(0, -tail.length) : w, tail ? w.slice(0, -tail.length) : w, tail); } else if (/^[a-z][a-z0-9'’]{3,}$/i.test(w)) add(w.toLowerCase(), w.toLowerCase(), "en");
  return [...all].filter(([k, o]) => o.n >= 2 && o.hung.size && k.length >= 2 && k.length <= 12 && !EMPTY.has(k) && (o.hung.has("en") ? o.n >= 3 : o.hung.size >= 2 || (o.n >= 3 && [...o.hung].some(x => "을를에서으로".includes(x))))).sort((a, b) => b[1].n * Math.min(4, b[0].length) - a[1].n * Math.min(4, a[0].length)).slice(0, most).map(x => x[1].w);
}

const put = async (s, tell) => { try { await navigator.clipboard.writeText(s); if (tell) toast(tell); return true; } catch { toast("복사하지 못했습니다. 글을 길게 눌러 복사해 주세요.", { bad: true }); return false; } };
const STEPS = { tube: ["열린 페이지에 저장한 영상 파일을 끌어다 놓거나 ‘파일 선택’을 누르세요.", "설명은 이미 복사했습니다. 설명 칸을 누르고 붙여 넣은 다음, 제목과 태그는 여기에서 하나씩 복사하세요.", "표지와 자막 파일을 올리고 공개 범위를 고르면 끝입니다."], tiktok: ["열린 페이지에 저장한 영상 파일을 끌어다 놓거나 ‘동영상 선택’을 누르세요.", "글은 이미 복사했습니다. 설명 칸을 비우고 붙여 넣으세요."], insta: ["왼쪽의 ‘만들기’를 누르고 저장한 영상 파일을 고르세요.", "글은 이미 복사했습니다. 문구 칸을 누르고 붙여 넣으세요."] };

/** `film`: { file, seconds, width, height, bytes } when it is already made. */
export async function post(app, film) {
  const p = app.doc.p, long = app.player.seconds; if (!(long > 0)) { toast("먼저 영상을 넣어 주세요."); return; } app.player.pause(); const [w, hh] = filmSize(p, 1080), f = film || { seconds: long, width: w, height: hh }, cues = lines(p).map(t => ({ start: t.start, end: titleEnd(t), text: t.text })), name = (p.name || "").trim();
  const o = { title: name, about: "", tags: "", ...p.post }, ideas = titlesFrom(cues), words = tagsFrom(cues); let to = app.prefs.shore || "tube", steps = false; if (!SHORES[to]) to = "tube"; const keep = () => app.doc.aside(q => { q.post = { ...q.post, title: o.title, about: o.about, tags: o.tags }; });
  const area = (k, rows, holder, label) => { const x = h(rows ? "textarea" : "input.tx", { rows: rows || null, type: rows ? null : "text", value: o[k], placeholder: holder, "aria-label": label, oninput: () => { o[k] = x.value; tell(); }, onchange: keep, onkeydown: e => e.stopPropagation() }); return x; }, title = area("title", 0, "영상 제목", "제목"), text = area("about", 6, "무엇을 볼 수 있는 영상인지 첫 두 줄에 적어 주세요.", "설명"), tags = area("tags", 0, "산책, 한강, 브이로그", "태그"), set = (x, k, v) => { x.value = o[k] = v; keep(); tell(); };
  const head = (label, count, copied, say) => { const n = h("small"), b = btn("복사", () => put(copied(), say), { small: true, icon: "copy" }); return { el: h("div.po-h", h("b", label), n, b), tell: () => { n.textContent = count(); b.disabled = !copied(); } }; };
  const a = head("제목", () => (to === "tube" ? `${o.title.length}/100` : ""), () => o.title.trim(), "제목을 복사했습니다."), b = head("설명", () => `${wordsFor(to, o).length.toLocaleString("ko-KR")}/${to === "tube" ? "5,000" : "2,200"}`, () => wordsFor(to, o), "글을 복사했습니다."), c = head("태그", () => (tagsOf(o.tags).length ? `${tagsOf(o.tags).length}개` : ""), () => (to === "tube" ? fitting(tagsOf(o.tags)).join(",") : hashes(o, to === "insta" ? 5 : 99)), "태그를 복사했습니다.");
  const more = h("div.po-c"), tell = () => { a.tell(); b.tell(); c.tell(); b.el.firstChild.textContent = to === "tube" ? "설명" : "글 전체"; const l = look(to, f, o); if (!film) l.push(["mind", "아직 영상 파일을 저장하지 않았습니다. 먼저 내보내면 바로 올릴 수 있습니다."]); hints.replaceChildren(...l.map(([k, t]) => h("p." + k, icon(k === "good" ? "check" : "help", 15), t))); go.disabled = l.some(x => x[0] === "stop"); const has = new Set(tagsOf(o.tags).map(x => x.toLowerCase())), left = words.filter(x => !has.has(x)); more.replaceChildren(...left.map(x => h("button.chip", { type: "button", onclick: () => set(tags, "tags", [...tagsOf(o.tags), x].join(", ")) }, "+ " + x))); more.hidden = !left.length; }, hints = h("div.po-l"), marks = chapters(p);
  // The cover: any picture of the film.
  const pic = h("img", { alt: "표지로 쓸 장면" }), extra = (painter, q, signal) => app.extra(painter, q, signal), tables = id => app.tables.get(id), shot = (t, short, type) => makePicture(app.doc.p, app.lib, t, { short, type, tables, extra }); let at = Math.min(app.player.t, long - 0.05), want = null, busy = false, url = "", over = false;
  const draw = async t => { want = t; if (busy) return; busy = true; while (want != null && !over) { const x = want; want = null; try { const s = await shot(x, 270, "image/jpeg"); if (over) break; if (url) URL.revokeObjectURL(url); pic.src = url = URL.createObjectURL(s); } catch (e) { console.warn(e); } } busy = false; };
  const cover = h("div.po-p", { class: ratio(p) < 1 ? "tall" : "" }, h("div.po-i", pic), slider("표지 장면", at, { min: 0, max: Math.max(0.1, long - 0.05), step: 0.1, say: v => { const s = Math.floor(v); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; }, read: n => Math.floor(n / 100) * 60 + (n % 100), live: v => { at = v; draw(v); }, end: () => {} }), btn("표지 저장", async () => { try { save(await shot(at, 1080, "image/jpeg"), `${file} 표지.jpg`); } catch (e) { console.warn(e); toast("표지를 만들지 못했습니다.", { bad: true }); } }, { small: true, icon: "media" }), cues.length > 0 && btn("자막 저장", () => save(new Blob(["﻿" + writeSrt(p)], { type: "application/x-subrip" }), `${file}.srt`), { small: true, icon: "lines" })), file = (name || "영상").replace(/[\\/:*?"<>|\n]+/g, " ").slice(0, 80);
  const ask = () => { const all = cues.map(x => x.text.replace(/\s+/g, " ")).join(" "), most = 20000; put(`아래는 제 영상에서 하는 말입니다. ${SHORES[to][0]}에 올릴 제목 5개(40자 이하), 설명(첫 두 줄에 핵심, 모두 5문장 이하), 태그 10개를 써 주세요. 영상에 없는 내용은 쓰지 마세요.\n\n${all.slice(0, most)}`, all.length > most ? "앞의 2만 자를 복사했습니다. AI 채팅에 붙여 넣으세요." : "복사했습니다. AI 채팅에 붙여 넣으세요."); };
  const body = h("div.po"), show = () => {
    body.replaceChildren(seg(Object.entries(SHORES).map(([k, [n]]) => [k, n]), to, v => { to = v; steps = false; app.keep("shore", v); show(); }, { wrap: true }), h("div.po-g", cover, h("div.po-w", a.el, title, ideas.length > 0 && !o.title.trim().includes(ideas[0]) && h("div.po-c", ideas.map(x => h("button.chip", { type: "button", onclick: () => set(title, "title", x) }, x))), b.el, text, h("div.row", to === "tube" && btn("챕터 넣기", () => { if (!marks) { toast("타임라인의 깃발 단추로 이야기가 바뀌는 곳을 두 곳 넘게 표시하면 챕터가 됩니다."); return; } if (!o.about.includes(marks)) set(text, "about", (o.about.trim() ? o.about.trim() + "\n\n" : "") + marks); }, { small: true, icon: "flag" }), cues.length > 0 && btn("AI에게 부탁할 글 복사", ask, { small: true, icon: "ai", title: "자막과 부탁하는 말을 함께 복사합니다" })), c.el, tags, more)), hints, ...(steps ? [h("ol.vows.po-s", STEPS[to].map(x => h("li", x)))] : []));
    go.textContent = share ? "앱으로 공유" : steps ? "페이지 다시 열기" : `${SHORES[to][0]} 올리기 페이지 열기`; tell();
  };
  const share = app.phone && film?.file && navigator.canShare?.({ files: [film.file] });
  const go = btn("", () => { keep(); const t = wordsFor(to, o); if (t) put(t); if (share) { toast(t ? `글을 복사했습니다. ${SHORES[to][0]}을 고르고 글 칸에 붙여 넣으세요.` : `${SHORES[to][0]}을 고르세요.`); navigator.share({ files: [film.file] }).catch(() => {}); return; } window.open(SHORES[to][1], "_blank", "noopener"); steps = true; show(); body.querySelector(".po-s")?.scrollIntoView?.({ block: "nearest" }); }, { main: true });
  const d = dialog("올리기 준비", body, { wide: true, closed: () => { over = true; if (url) setTimeout(() => URL.revokeObjectURL(url), 1000); const q = app.doc.p.post || {}; if (["title", "about", "tags"].some(k => (q[k] || (k === "title" ? name : "")) !== o[k])) keep(); }, foot: [film ? btn("닫기", () => d.close()) : btn("먼저 내보내기", () => { d.close(); app.export(); }), go] }); show(); draw(at); return d;
}
