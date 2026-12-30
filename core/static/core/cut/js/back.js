// Backgrounds: photos, moving ones, drawn places and colours. The list on the left, and the window in which one is chosen for a scene.
// A background is written down as {photo: name}, {live: {…}}, {place: {…}} or {color: number}.
import { h, ib, icon, seg, dialog, toast, css, num } from "@cut/ui";
import { card, drag, sprite, heads, part, grid } from "@cut/tiles";
import { LIVE, LIVE_GROUPS, OVER, newLive, overLive, liveOf } from "@cut/live";
import { PHOTOS, PHOTO_GROUPS, PHOTO_PACK } from "@cut/photos";
import { isOwn, mediaOf, uid, natural, filmSize, clamp } from "@cut/model";
import * as P from "@cut/place";

const HEAD = "cut:photo/", COLS = 8, OVERS = LIVE.filter(l => OVER[l.id]), GRADS = liveOf("grad").sets, PLACES = 92;
export const COLOURS = [0xFFFFFF, 0xF3EDE2, 0xFCE7EC, 0xE4F1FF, 0xE6F7EE, 0xFFF4C7, 0xD9D9DE, 0x9A9AA8, 0x000000, 0x16171F, 0x1B2A4A, 0x2B2140, 0xFFD43B, 0xFF8A2B, 0xE11D2E, 0xFF5A76, 0xFF8FB8, 0x8B6BFF, 0x6B46E5, 0x2563EB, 0x2D9CDB, 0x20C9A0, 0x0F766E, 0x7BC043];
export const backCount = { photo: PHOTOS.length, live: LIVE.length, place: PLACES };

// ---- photos that come with the program
export const photoOf = m => (m?.path?.startsWith(HEAD) ? PHOTOS.find(x => x.id === m.path.slice(HEAD.length)) || null : null);
export const photoUrl = (root, id, small) => `${root}${PHOTO_PACK}/${id}${small ? "-s" : ""}.webp`;
export const photoMedia = id => { const x = PHOTOS.find(q => q.id === id); return { id: uid(), kind: "photo", name: x.name, path: HEAD + id, width: x.w, height: x.h, length: 0, rate: 0, sound: false, bytes: 0, made: false }; };
/** Where the middle of a clip belongs. A tall film shows only a part of a wide photo: the part with its subject (x.at, from tools/cut_back/focus.py). */
function spot(p, c) {
  const at = c.fill && c.kind === "photo" && photoOf(mediaOf(p, c.media))?.at; if (!at) return [0.5, 0.5]; const [W, H] = filmSize(p, 1080), [w, h] = natural(c, W, H), one = (f, k) => (k > 1.001 ? 0.5 + clamp((0.5 - f) * k, (1 - k) / 2, (k - 1) / 2) : 0.5);
  return c.quarter ? [0.5, 0.5] : [one(c.flip ? 1 - at[0] : at[0], w / W), one(c.over ? 1 - at[1] : at[1], h / H)];
}
/** Nobody has moved this clip. Ask before its picture or the shape of the film changes, and `aim` afterwards. */
export const atRest = (p, c) => { const [x, y] = spot(p, c); return !c.keys.length && c.pose.size === 1 && !c.pose.turn && Math.abs(c.pose.x - x) < 0.002 && Math.abs(c.pose.y - y) < 0.002; };
export const aim = (p, c) => { [c.pose.x, c.pose.y] = spot(p, c); };
/** Is this clip a background out of this list? */
export const isBack = (p, c) => c.kind === "color" || (c.kind === "photo" && /^cut:(photo|place)\//.test(mediaOf(p, c.media)?.path || ""));
/** What a clip shows, as the list knows it. */
export function backOf(p, c) { if (c.kind === "color") return c.live ? { live: c.live } : { color: c.paint }; const m = mediaOf(p, c.media), x = photoOf(m); return x ? { photo: x.id } : { place: P.specOf(m.path) }; }
const keyOf = x => (!x ? "" : x.photo ? "photo:" + x.photo : x.live ? (x.live.id === "grad" ? "grad:" + x.live.c.join() : "live:" + x.live.id) : x.place ? "place:" + x.place.id : "color:" + x.color);

/** The lists themselves. o: {now: () => background or null, pick: (background, over), over: can lie on a film, mode} */
export function shelf(app, o) {
  const top = h("div.pn-t"), box = h("div.pn-x"), el = h("div.pn", top, box), made = {}, view = new Set(), t0 = performance.now(), calm = matchMedia("(prefers-reduced-motion: reduce)").matches; let mode = o.mode || "photo", over = false, timer = 0, slow = 0;
  const watch = new IntersectionObserver(l => { for (const e of l) if (e.isIntersecting) view.add(e.target); else view.delete(e.target); }, { rootMargin: "30px" });
  const tell = (x, name, inner, cls, go) => { const e = card(name, inner, go || (() => o.pick(x, over)), o.drag ? { what: "back", id: { ...x, over } } : null, { data: { k: keyOf(x) }, bare: cls === "ph" || cls === "ink", cls }); return e; };

  const photos = () => {
    const tiles = PHOTOS.map(x => [x, tell({ photo: x.id }, x.name, h("img", { src: photoUrl(app.conf.photos, x.id, true), alt: "", loading: "lazy", draggable: false }), "ph")]), none = h("p.none", { hidden: true }, "찾는 사진이 없습니다. 다른 말로 찾아보세요."), sets = PHOTO_GROUPS.map(([g, n]) => part(g, n, grid(3, tiles.filter(t => t[0].group === g).map(t => t[1]))));
    const from = h("p.note", "CC0 사진이라 수익을 내는 영상에도 쓸 수 있습니다. ", h("a", { href: app.conf.photoTerms, target: "_blank", rel: "noopener" }, "사진이 온 곳")), body = h("div.pn-s", sets, none, from), bar = heads(body, PHOTO_GROUPS), find = h("input.tx", { type: "search", placeholder: "사진 찾기 (바다, 커피, 서울 …)", "aria-label": "사진 찾기", onkeydown: e => e.stopPropagation(), oninput: () => { const w = find.value.trim().toLowerCase().split(/\s+/).filter(Boolean); let n = 0; for (const [x, e] of tiles) { const q = `${x.name} ${x.words} ${PHOTO_GROUPS.find(g => g[0] === x.group)[1]}`.toLowerCase(), ok = w.every(k => q.includes(k)); e.hidden = !ok; if (ok) n++; } sets.forEach(s => { s.hidden = !s.querySelector(".tile:not([hidden])"); }); bar.hidden = !!w.length; none.hidden = n > 0; body.scrollTop = 0; } });
    return [h("div.pn-f", find), bar, body];
  };
  const moving = () => {
    const l = over ? OVERS : LIVE, one = x => { const i = over ? OVERS.indexOf(x) : LIVE.indexOf(x), c = h("canvas.lv"), q = over ? overLive(x.id) : newLive(x.id); c._go = (t, ready) => (over ? app.thumbs.over(c, q, t, ready) : app.thumbs.live(c, q, t)); watch.observe(c); return tell({ live: q }, x.name, [sprite(app, over ? "over" : "live", i, COLS, Math.ceil(l.length / COLS)), c]); };
    const body = h("div.pn-s", over ? [h("p.note", "지금 화면 위에 겹쳐 보입니다. 밝은 것만 비치고 검은 곳은 투명합니다."), grid(2, l.map(one))] : LIVE_GROUPS.map(([g, n]) => part(g, n, grid(2, l.filter(x => x.group === g).map(one))))); return over ? [body] : [heads(body, LIVE_GROUPS), body];
  };
  const places = () => {
    const body = h("div.pn-s", h("p.note", "불러오는 중…")), out = h("div.pn-x", body);
    P.setPlaces(app.conf.places); P.places().then(A => { const G = A.placeGroups.map((n, i) => ["p" + i, n]); body.replaceChildren(...A.placeGroups.map((n, i) => part("p" + i, n, grid(3, A.places.filter(p => p.group === i).map(p => tell({ place: { id: p.id } }, p.ko, h("img", { src: P.thumb(p.id), alt: "", loading: "lazy", draggable: false }), "spot"))))) ); out.prepend(heads(body, G)); mark(); }).catch(e => { made.place = null; body.replaceChildren(h("p.none", e.message)); });
    return [out];
  };
  const colours = () => { const any = h("input", { type: "color", value: "#6b46e5", "aria-label": "다른 색 고르기", onchange: () => o.pick({ color: num(any.value) }) }); return [h("div.pn-s", part("one", "한 가지 색", h("div.papers", COLOURS.map(c => tell({ color: c }, css(c), h("i", { style: { background: css(c) } }), "ink")), h("label.ink", { title: "다른 색 고르기" }, any))), part("two", "물든 색", grid(3, GRADS.map((c, i) => tell({ live: newLive("grad", i) }, "물든 색 " + (i + 1), h("i.gr", { style: { backgroundImage: `linear-gradient(to top right, ${c.map(css).join()})` } }), "ph")))))]; };

  /** Small films in the list: only what can be seen, one program after the other, and more slowly when the machine has to work hard. */
  const play = () => {
    timer = 0; if (!el.isConnected || mode !== "live" || slow > 5) return; let wait = 66;
    if (!document.hidden && !app.player.playing && view.size) { const a = performance.now(), t = ((a - t0) / 1000 + 1.4) % 900; let next = false; for (const c of view) { if (!c._on && next) continue; if (c._go(t)) { if (!c._on) { c._on = true; c.classList.add("on"); } } else next = true; } const cost = performance.now() - a; slow = cost > 45 ? slow + 1 : Math.max(0, slow - 0.5); wait = Math.max(66, cost * 4); }
    timer = setTimeout(play, wait);
  };
  const run = () => { if (!calm && !timer && mode === "live") timer = setTimeout(play, 60); };
  const mark = () => { const k = keyOf(o.now?.()); for (const e of box.querySelectorAll("[data-k]")) e.classList.toggle("on", e.dataset.k === k); };
  const show = () => {
    const k = mode + (mode === "live" && over ? "+" : ""), old = box.firstChild; if (old) old._top = old.querySelector(".pn-s")?.scrollTop; if (!made[k]) made[k] = h("div.pn-x", { photo: photos, live: moving, place: places, color: colours }[mode]()); box.replaceChildren(made[k]); const s = made[k].querySelector(".pn-s"); if (s && made[k]._top) s.scrollTop = made[k]._top;
    top.replaceChildren(...[o.head?.(), seg([["photo", "사진"], ["live", "움직임"], ["place", "그림"], ["color", "색"]], mode, m => { mode = m; show(); }), mode === "live" && o.over && seg([[false, "배경으로"], [true, "영상 위에 겹치기"]], over, v => { over = v; show(); })].filter(Boolean)); mark(); run();
  };
  return { el, show, mark, stop: () => { clearTimeout(timer); timer = 0; }, go: m => { mode = m; show(); }, get mode() { return mode; } };
}

/** The panel in the editor. */
export function backs(app) {
  const chosen = () => app.do.some().find(f => (f.kind === "clip" || f.kind === "layer") && isBack(app.doc.p, f.x)), now = () => { const f = chosen(); return f ? backOf(app.doc.p, f.x) : null; };
  const head = () => (chosen() ? h("div.bk-now", icon("swap", 16), h("span", "고른 배경을 바꿉니다"), h("button", { type: "button", onclick: () => app.select(null) }, "새로 넣기")) : null);
  const s = shelf(app, { now, head, over: true, drag: true, pick: (x, over) => (x.place ? app.smart("place", x.place) : app.do.back({ ...x, over })) }); let was = null;
  return { el: s.el, close: s.stop, go: s.go, update: () => { const k = !!chosen(); if (was !== k) { was = k; s.show(); } else { s.mark(); if (s.mode === "live") s.go("live"); } } };
}

/** A window to choose one for a scene. Gives the background, or null. `ratio`: the shape of the film. */
export function chooseBack(app, was, ratio) {
  return new Promise(ok => {
    let done = null; const s = shelf(app, { now: () => was, mode: was?.photo ? "photo" : was?.live && was.live.id !== "grad" ? "live" : was?.place ? "place" : was ? "color" : "photo", pick: async x => { if (x.place) { P.setPlaces(app.conf.places); const y = await P.choosePlace(app, was?.place?.id === x.place.id ? was.place : x.place, ratio, "이 배경 쓰기"); if (!y) return; x = { place: y }; } done = x; d.close(); } });
    const d = dialog("배경 고르기", s.el, { wide: true, foot: null, closed: () => { s.stop(); ok(done); } }); d.box.classList.add("bk-d"); s.show();
  });
}
