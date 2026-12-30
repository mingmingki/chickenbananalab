// The first screen after signing in: write a text or bring films, go on with a film, or begin with a template.
import { h, btn, icon, menu, files, touch, goOut } from "@cut/ui";
import { SHAPES } from "@cut/model";
import { SAMPLES } from "@cut/scene";
import { SONGS } from "@cut/music";
import { TEMPLATES } from "@cut/templates";
import { templateCard } from "@cut/gallery";
import { backCount } from "@cut/back";

const ACCEPT = "video/*,image/*,audio/*,.mov,.mkv,.heic";
/** Builds the screen. `list`: where the films go once they are known. */
export function home(app) {
  const list = h("div.films"), name = app.conf.name || "", src = f => `${app.base}${f}?v=${app.pack}`;
  const me = h("button.me", { type: "button", onclick: e => menu(e.currentTarget, [{ name: name || "내 계정", off: true, icon: "user", go() {} }, "-", { name: "사용법", icon: "help", go: () => app.help() }, { name: "CUT 소개 보기", icon: "star", go: () => goOut(app.conf.home || "/cut/") }, { name: "ABCHICKEND 홈", icon: "back", go: () => goOut("/") }, { name: "로그아웃", icon: "logout", go: () => app.leave() }, ...(app.conf.app && window.cutNative ? ["-", { name: "버전 " + cutNative.version, off: true, icon: "check", go() {} }] : [])]) }, h("i.me-i", [...(name || "나")][0].toUpperCase()), h("span", name || "내 계정"));

  // ---- a text becomes a short
  const area = h("textarea", { rows: 3, maxlength: 3000, placeholder: "예) 잠이 안 와서 새벽까지 뒤척이시나요?\n첫째, 자기 한 시간 전에는 휴대폰을 보지 마세요.", "aria-label": "쇼츠로 만들 글", onkeydown: e => e.stopPropagation(), oninput: () => fit() }), fit = () => { go.classList.toggle("off", !area.value.trim()); }, go = btn("쇼츠 만들기", () => { const text = area.value.trim(); app.create("tall", ["story", { text, title: SAMPLES.find(s => s[2] === text)?.[1] || "", go: !!text }]); }, { main: true, icon: "bolt" });
  const film = i => { const v = h("video", { src: src(`intro/short${i}.mp4`), poster: src(`intro/short${i}.webp`), muted: true, loop: true, playsinline: true, preload: "none", "aria-hidden": "true", tabindex: "-1" }); v.muted = true; return h("div.hm-f.f" + i, v); }, films = [2, 1, 3].map(film);
  const hero = h("section.hm-hero", h("div.hm-l", h("p.hm-hi", name ? `${name}님, 반갑습니다` : "반갑습니다"), h("h1", "글만 쓰면", h("br"), "쇼츠 한 편이 나옵니다"), h("div.hm-in", area, h("div.hm-go", h("div.hm-ex", SAMPLES.map(s => h("button", { type: "button", onclick: () => { area.value = s[2]; fit(); area.scrollTop = 0; } }, s[0]))), go)), h("p.hm-s", "목소리, 자막, 배경, 음악까지 한 번에 놓습니다.")), h("div.hm-v", { "aria-hidden": "true" }, films)); fit();
  const watch = new IntersectionObserver(l => { for (const e of l) { const v = e.target.firstChild; if (e.isIntersecting && !document.hidden) v.play().catch(() => {}); else v.pause(); } }); if (!matchMedia("(prefers-reduced-motion: reduce)").matches) films.forEach((f, i) => { if (!app.phone || i === 1) watch.observe(f); });

  // ---- other ways to begin
  const bring = async l => { if (l.length) app.create(null, a => a.take(l)); }, begin = async () => bring(await files(ACCEPT));
  const way = (cls, ic, n, t, f) => h("button.hm-w.w" + cls, { type: "button", onclick: f }, h("i", icon(ic, 22)), h("b", n), h("small", t));
  const ways = h("section.hm-ws", way("a", "media", "영상·사진 넣기", "골라서 바로 편집", begin), way("b", "board", "템플릿", `완성형 ${TEMPLATES.length}가지`, () => app.templates()), way("c", "speak", "글을 목소리로", "AI가 읽어 줍니다", () => app.create("tall", "speak")), way("d", "scenery", "배경 고르기", "사진 · 움직임 · 그림", () => app.create("tall", a => a.openTab("back"))), touch() ? way("e", "cam", "카메라", "지금 찍어서 편집", () => app.create("tall", "camera")) : way("e", "screen", "화면 녹화", "화면을 찍어 설명 영상", () => app.create("wide", "screen")), way("f", "sound", "배경 음악", `AI로 만든 ${SONGS.length}곡`, () => app.create(null, a => a.openTab("sound"))));
  const shapes = h("div.hm-sh", h("span", "빈 화면으로 시작"), ["tall", "wide", "square", "portrait"].map(k => SHAPES.find(s => s[0] === k)).map(([k, n, use, r]) => h("button", { type: "button", title: use, onclick: () => app.create(k) }, h("i", { style: { aspectRatio: r } }), n)));

  // ---- films, templates, material
  const mine = h("section.hm-my", h("div.home-t", h("h2", "내 영상"), h("span.sp"), btn("파일 열기", () => app.openFile(), { small: true, icon: "folder" })), list);
  const shelf = h("section", h("div.home-t", h("h2", "템플릿으로 시작"), h("span.sp"), btn("모두 보기", () => app.templates(), { small: true })), h("div.tpl-row", TEMPLATES.map(T => templateCard(app, T, T => app.templates(T)))));
  const wave = SONGS.slice(0, 1).flatMap(s => [...s.wave]).map(c => h("i", { style: { height: Math.max(10, (parseInt(c, 36) / 35) * 100) + "%" } }));
  const stuff = h("section", h("div.home-t", h("h2", "골라 쓰는 재료")), h("div.hm-m",
    h("button", { type: "button", onclick: () => app.create("tall", a => { a.openTab("back"); a.panels.back.go("photo"); }) }, h("span.hm-p", { style: { backgroundImage: `url("${src("img/backs.webp")}")` } }), h("b", `사진 배경 ${backCount.photo}장`), h("small", "하늘, 바다, 도시, 카페, 현장")),
    h("button", { type: "button", onclick: () => app.create("tall", a => { a.openTab("back"); a.panels.back.go("live"); }) }, h("span.hm-p", { style: { backgroundImage: `url("${src("img/moves.webp")}")` } }), h("b", `움직이는 배경 ${backCount.live}개`), h("small", "오로라, 눈, 벚꽃, 뉴스, 종이")),
    h("button", { type: "button", onclick: () => app.create("tall", a => a.openTab("sound")) }, h("span.hm-p.hm-wave", wave), h("b", `배경 음악 ${SONGS.length}곡`), h("small", "영상 길이에 맞춰 끝납니다"))));
  const main = h("main", hero, ways, shapes, mine, shelf, stuff, h("p.home-n", "영상과 사진은 이 브라우저에만 저장됩니다. 서버에는 편집한 내용(자른 자리, 글자, 효과)만 저장해 다른 기기에서도 목록이 보입니다."));
  const el = h("div.home", { ondragover: e => { if (e.dataTransfer?.types.includes("Files")) { e.preventDefault(); el.classList.add("over"); } }, ondragleave: e => { if (e.target === el || !el.contains(e.relatedTarget)) el.classList.remove("over"); }, ondrop: e => { el.classList.remove("over"); const l = [...(e.dataTransfer?.files || [])]; if (l.length) { e.preventDefault(); bring(l); } } }, h("header.home-h", h(app.conf.app ? "span.brand" : "a.brand", { href: app.conf.app ? null : app.conf.home || "/cut/" }, h("img", { src: src("img/icon.webp"), alt: "", width: 34, height: 34 }), h("b", "ABCHICKEND CUT"), h("i", "무료")), h("span.sp"), me), main);
  return { el, list, /** The films are known: people who have some see them first. */ known(l) { if (l.length) list.replaceChildren(...l.map(f => app.filmCard(f))); else { list.replaceChildren(h("button.none", { type: "button", onclick: begin }, h("i", icon("plus", 24)), h("b", "첫 영상을 만들어 보세요"), h("p", "휴대폰이나 컴퓨터에 있는 영상과 사진을 넣으면 시작됩니다."))); } } };
}
