// The templates: a wall with small films to choose from, and the page where photos and words are given to one of them.
import { h, icon, ib, btn, seg, check, files, menu, toast, clock, pick } from "@cut/ui";
import { TEMPLATES, TEMPLATE_GROUPS, SHOWN } from "@cut/templates";
import { make, songFor } from "@cut/ready";
import { SONGS } from "@cut/music";
import { measure, loadFont, loadFonts } from "@cut/letters";
import { write, filmSeconds, isOwn, uid } from "@cut/model";

const RATIO = { tall: "9/16", wide: "16/9", square: "1/1" }, NAMES = { tall: "세로 9:16", wide: "가로 16:9", square: "정사각 1:1" };
const poster = (app, T) => `${app.base}ready/${T.id}.webp?v=${app.pack}`, film = (app, T) => (app.conf.ready ? `${app.conf.ready}${SHOWN}/${T.id}.mp4` : "");
/** One template on the wall. The film moves while the mouse is over it. */
export function templateCard(app, T, go) {
  let v = null; const pic = h("span.tpl-p", { style: { aspectRatio: RATIO[T.shape] } }, h("img", { src: poster(app, T), alt: "", loading: "lazy", draggable: false, onerror: e => e.currentTarget.remove() }), h("b.len", T.group === "short" || T.shape === "tall" ? "세로" : "가로")), off = () => { v?.remove(); v = null; };
  return h("button.tpl-c." + T.shape, { type: "button", onclick: () => { off(); go(T); }, onpointerenter: e => { if (e.pointerType !== "mouse" || v || !film(app, T)) return; v = h("video", { src: film(app, T), muted: true, loop: true, playsInline: true }); v.muted = true; pic.append(v); v.play().catch(off); }, onpointerleave: off }, pic, h("b.tpl-n", T.name));
}
/** The wall itself, or at once the page of one template. With an open film its files are used. */
export function gallery(app, first) {
  const page = h("div.tpl", { role: "dialog", "aria-modal": "true", "aria-label": "템플릿", tabindex: -1, onkeydown: e => { e.stopPropagation(); if (e.key === "Escape") close(); } }), close = () => { clear?.(); page.remove(); }; let clear = null, at = "all", top = 0; app.player?.pause(); app.root.append(page);
  const wall = () => { clear?.(); clear = null; const rows = h("div.tpl-w"), chips = h("div.chips"), show = g => { at = g; rows.replaceChildren(...TEMPLATES.filter(T => g === "all" || T.group === g).map(T => templateCard(app, T, open))); [...chips.children].forEach(b => b.classList.toggle("on", b.dataset.g === g)); rows.scrollTop = 0; }; chips.append(...[["all", "전체"], ...TEMPLATE_GROUPS].map(([g, n]) => h("button", { type: "button", data: { g }, onclick: () => show(g) }, n)));
    page.replaceChildren(h("header.tpl-h", ib("back", "닫기", close), h("h2", "템플릿"), h("span.note", "사진과 영상을 넣으면 음악 박자에 맞춰 완성합니다")), chips, rows); show(at); rows.scrollTop = top; page.focus({ preventScroll: true }); };
  const open = T => { top = page.querySelector(".tpl-w")?.scrollTop || 0; clear = one(app, T, page, wall, close); }; first ? open(first) : wall(); return close;
}
/** The page of one template. */
function one(app, T, page, back, close) {
  const inside = !!app.film, media = inside ? app.doc.p.media.filter(m => (m.kind === "photo" || m.kind === "video") && !isOwn(m) && !app.lib.lost.has(m.id)).map(m => JSON.parse(JSON.stringify(m))) : [], words = {}, own = songFor(T); let shape = T.shape, song = own, voice = false, busy = false, gone = false; T.fields.forEach(f => { words[f.id] = f.value; });
  const src = film(app, T), v = h("video", { src: src || null, poster: poster(app, T), playsInline: true, loop: true, preload: "metadata" }), play = h("button.tpl-play", { type: "button", "aria-label": "보기", onclick: () => { v.paused ? v.play().catch(() => toast("보기 영상을 불러오지 못했습니다.", { bad: true })) : v.pause(); } }, icon("play", 30)), see = h("div.tpl-v", { style: { aspectRatio: RATIO[T.shape] } }, v, src && play); v.addEventListener("play", () => see.classList.add("on")); v.addEventListener("pause", () => see.classList.remove("on"));
  const tune = new Audio(), hear = ib("play", "음악 들어 보기", () => { if (tune.paused) { v.pause(); tune.src = app.lib.music + song.id + ".m4a"; tune.volume = 0.8; tune.play().catch(() => {}); } else tune.pause(); }, { size: 17 }), icons = () => hear.replaceChildren(icon(tune.paused ? "play" : "pause", 17)); tune.addEventListener("play", icons); tune.addEventListener("pause", icons); v.addEventListener("play", () => tune.pause());
  // ---- the files
  const strip = h("div.tpl-f"), say = h("p.note"), sound = h("div"), draw = () => {
    strip.replaceChildren(h("button.tpl-add", { type: "button", onclick: add }, icon("plus", 22), h("span", media.length ? "더 넣기" : "사진·영상 넣기")), ...media.map((m, i) => { const c = h("canvas", { width: 132, height: 132 }), s = app.lib.strip(m), pic = s.list[Math.floor(s.n / 3)] || s.list.find(Boolean); if (pic) { const g = c.getContext("2d"), k = Math.max(132 / pic.width, 132 / pic.height), w = pic.width * k, q = pic.height * k; g.drawImage(pic, (132 - w) / 2, (132 - q) / 2, w, q); }
      const move = d => { media.splice(i, 1); media.splice(i + d, 0, m); draw(); }; return h("button.tpl-i", { type: "button", "aria-label": `${i + 1}번째 ${m.name}`, onclick: e => menu(e.currentTarget, [{ name: "앞으로 옮기기", icon: "back", off: !i, go: () => move(-1) }, { name: "뒤로 옮기기", icon: "last", off: i + 1 === media.length, go: () => move(1) }, "-", { name: "빼기", icon: "trash", danger: true, go: () => { media.splice(i, 1); draw(); } }]) }, c, h("b", String(i + 1)), m.kind === "video" && h("i.len", clock(m.length))); }));
    const n = media.length, much = T.count || 10; say.textContent = !n ? `사진이나 영상 ${much}개쯤이 알맞습니다. 적거나 많아도 됩니다.` : n < much ? `${n}개를 넣었습니다. ${much}개쯤이면 더 좋습니다.` : `${n}개를 넣었습니다. 넣은 순서대로 나옵니다.`; sound.replaceChildren(...(media.some(m => m.kind === "video" && m.sound) ? [check("영상 소리도 함께 넣기", voice, x => { voice = x; }, "켜면 음악이 작아집니다.")] : [])); go.querySelector("span").textContent = n ? "영상 만들기" : "사진·영상 고르기";
  };
  async function add() { const l = await files("video/*,image/*,.mkv,.mov,.m4v,.webm,.heic"); if (!l.length || gone) return; const r = await app.read(l); if (gone) return; const bad = r.filter(m => m.kind === "sound" || m.kind === "table"); media.push(...r.filter(m => !bad.includes(m))); if (bad.length) toast("음악은 넣을 수 없습니다. 사진이나 영상을 골라 주세요."); draw(); }
  async function finish() {
    if (busy) return; if (!media.length) { await add(); if (!media.length) return; } busy = true; go.disabled = true; try {
      const o = { shape, song, voice, box: measure }, list = JSON.parse(JSON.stringify(media)); await Promise.all(["", "Pretendard"].map(loadFont)); let p = make(T, list, words, o); await loadFonts(p); p = make(T, list, words, o); if (!p) throw new Error("사진이나 영상을 넣어 주세요."); clear(); close();
      if (inside) { app.doc.change(q => { const { id, created, name } = q, more = q.media.filter(m => !isOwn(m) && !p.media.some(x => x.id === m.id)); for (const k of Object.keys(q)) delete q[k]; Object.assign(q, p, { id, created, name: name || p.name, media: [...p.media, ...more] }); }, { follow: false }); app.begun(`‘${T.name}’(으)로 만들었습니다. 글자나 사진을 누르면 바꿀 수 있습니다.`, true); }
      else { p.id = uid(); await app.cloud.keep({ id: p.id, name: p.name, json: write(p), seconds: filmSeconds(p), changed: Date.now(), rev: 0 }); app.born = { id: p.id, say: `‘${T.name}’(으)로 만들었습니다. 글자나 사진을 누르면 바꿀 수 있습니다.` }; location.hash = "film=" + p.id; }
    } catch (e) { console.error(e); busy = false; go.disabled = false; toast(/[가-힣]/.test(e.message) ? e.message : "템플릿으로 만들지 못했습니다. 다른 사진으로 해 보세요.", { bad: true }); }
  }
  const go = h("button.b.main.tpl-go", { type: "button", onclick: finish }, icon("ai", 19), h("span", "영상 만들기")), clear = () => { gone = true; v.pause(); tune.pause(); v.removeAttribute("src"); app.lib.removeEventListener("looks", draw); }, near = [own, ...SONGS.filter(s => s.group === own.group && s !== own)];
  const field = f => h("label.tpl-l", h("span", f.name), f.many ? h("textarea", { rows: Math.min(5, Math.max(3, f.value.split("\n").length)), value: f.value, oninput: e => { words[f.id] = e.target.value; } }) : h("input.tx", { type: "text", maxlength: 80, value: f.value, oninput: e => { words[f.id] = e.target.value; }, onfocus: e => { if (e.target.value === f.value) e.target.select(); } }));
  page.replaceChildren(h("header.tpl-h", ib("back", "템플릿 목록", back), h("h2", T.name), h("span.note", T.say)), h("div.tpl-d", h("div.tpl-s", see), h("div.tpl-o", h("section", h("h4", "사진·영상"), strip, say, sound), h("section", h("h4", "글자"), h("div.tpl-t", T.fields.map(field))), h("section", h("h4", "화면"), seg(Object.entries(NAMES), shape, k => { shape = k; page.querySelectorAll(".tpl-o .seg button").forEach((b, i) => b.classList.toggle("on", Object.keys(NAMES)[i] === k)); })), h("section.tpl-m", h("h4", "음악"), h("div.row", pick("", near.map(s => [s.id, s.name]), song.id, id => { const was = !tune.paused; song = SONGS.find(s => s.id === id) || own; tune.pause(); if (was) hear.click(); }), hear)))), h("footer.tpl-b", inside && app.doc.p.clips.length ? h("span.note", "지금 편집하던 내용이 바뀝니다. 되돌리기로 돌아올 수 있습니다.") : null, go));
  app.lib.addEventListener("looks", draw); draw(); page.focus({ preventScroll: true }); return clear;
}
