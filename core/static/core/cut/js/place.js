// Drawn backgrounds: the 92 places of ABCHICKEND DRAWING as pictures for a film. The places are built and drawn on this machine;
// a project only remembers which place it is ("cut:place/…"), so the picture is there again on every device.
import { h, btn, seg, dialog, toast } from "@cut/ui";
import { Trouble, store } from "@cut/media";
import { uid, clamp } from "@cut/model";

const BAD = "배경 그림을 불러오지 못했습니다. 인터넷 연결을 확인하고 다시 해 주세요.";
const failed = new Map(); let conf = null, AB = null, opening = null, kit = null, idle = 0, line = Promise.resolve();
export const setPlaces = c => { conf = c; };
const url = name => conf.url.replace("*", name);
const script = name => new Promise((ok, no) => { const s = document.createElement("script"); s.src = url(name + ".js"); s.onload = ok; s.onerror = () => { s.remove(); no(new Trouble(BAD)); }; document.head.append(s); });

/** The parts of the drawing program that know the places. They expect a few things of their own page. */
export function places() {
  if (opening) return opening;
  if (!conf?.url) return Promise.reject(new Trouble(BAD));
  const phone = matchMedia("(pointer: coarse)").matches && Math.min(screen.width, screen.height) < 600;
  window.AB = { lang: "ko", T: t => t, keep: { get: (k, d) => d, set() {} }, room: { phone }, hex: c => "#" + (c & 0xffffff).toString(16).padStart(6, "0") };
  opening = (async () => { await Promise.all(["shaders", "places"].map(script)); for (const n of ["engine", "stager", "place"]) await script(n); AB = window.AB; return AB; })().catch(e => { opening = null; throw e; });
  return opening;
}
export const thumb = id => url(`places/${id}.webp`);

// ---- the name of a picture
/** {id, eye, hour, season, weather, style} and the size it is drawn in. Season and weather may be missing: then it is as the place likes it best. */
export const nameOf = (s, w, H) => `cut:place/${s.id}.${s.eye | 0}.${s.hour ?? ""}.${s.season ?? ""}.${s.weather ?? ""}.${s.style | 0}.${w}x${H}`;
export function specOf(path) { const m = path.match(/^cut:place\/([a-z]+)\.(\d+)\.(\d?)\.(\d?)\.(\d?)\.(\d)\.(\d+)x(\d+)$/); if (!m) return null; const n = v => (v === "" ? null : +v); return { id: m[1], eye: +m[2], hour: n(m[3]), season: n(m[4]), weather: n(m[5]), style: +m[6], w: clamp(+m[7], 16, 4096), h: clamp(+m[8], 16, 4096) }; }
/** Bigger than the film by a little, so that it stays sharp while it comes closer. */
export function sizeFor(ratio, short = 1240) { const w = ratio >= 1 ? short * ratio : short, H = ratio >= 1 ? short : short / ratio, k = Math.min(1, 2560 / Math.max(w, H)); return [Math.round((w * k) / 2) * 2, Math.round((H * k) / 2) * 2]; }
export async function placeMedia(s, ratio, short) { const A = await places(), [w, H] = sizeFor(ratio, short), p = A.places.find(x => x.id === s.id); return { id: uid(), kind: "photo", name: p?.ko || "배경", path: nameOf(s, w, H), width: w, height: H, length: 0, rate: 0, sound: false, bytes: 0, made: false }; }

// ---- drawing
class Kit {
  constructor() { this.canvas = document.createElement("canvas"); this.gear = new AB.Gear(this.canvas); this.stager = new AB.Stager(this.gear); this.here = ""; }
  build(q) {
    if (!this.w) this.w = new Worker(url("place-worker.js"));
    return new Promise((ok, no) => { this.w.onmessage = e => (e.data.error ? no(new Trouble(/file|fetch|network/i.test(e.data.error) ? BAD : "이 배경은 그리지 못했습니다. 다른 배경을 골라 주세요.")) : ok(e.data)); this.w.onerror = e => { e.preventDefault(); this.w.terminate(); this.w = null; no(new Trouble(BAD)); }; this.w.postMessage({ files: { places: url("places/places.bin"), signs: url("places/signs.json") }, ...q }); });
  }
  async draw(s, w, H, quality) {
    const g = this.gear, shot = AB.newShot(s.id, s.eye); for (const k of ["hour", "season", "weather"]) if (s[k] != null) shot[k] = s[k]; shot.style = s.style || 0; shot.straight = false; shot.settle();
    const key = [shot.place, shot.season].join(); if (this.here !== key) { this.here = ""; const r = await this.build({ place: shot.spot.n, season: shot.season, words: "ko" }); await this.stager.ready(); this.stager.take({ count: r.count, corners: r.corners, lamps: r.lamps, atlas: AB.placeSigns(r.boards) }, shot.spot); this.here = key; }
    const a = g.picture(w, H), b = g.picture(w, H); try {
      await this.stager.drawLater(shot, Math.sqrt(w * H) / 1750, w * H < 900000 ? 3 : 2, a, b); const c = this.canvas; if (c.width !== w || c.height !== H) { c.width = w; c.height = H; } const out = { f: null, w, h: H, t: null }, turn = [1, 0, 0, -1, 0, H];
      g.aim(out); g.gl.clearColor(1, 1, 1, 1); g.gl.clear(g.gl.COLOR_BUFFER_BIT); g.paste(a, out, turn, 1); g.paste(b, out, turn, 1); if (g.gl.isContextLost()) throw new Error("lost"); return await new Promise((ok, no) => c.toBlob(x => (x ? ok(x) : no(new Error("blob"))), "image/jpeg", quality));
    } finally { g.drop(a); g.drop(b); }
  }
  close() { this.w?.terminate(); try { this.stager.close(); this.gear.gl.getExtension("WEBGL_lose_context")?.loseContext(); } catch { /* gone already */ } }
}
const rest = () => { clearTimeout(idle); idle = setTimeout(() => { kit?.close(); kit = null; }, AB?.room.phone ? 8000 : 60000); };
/** One picture after the other: they share one worker and one drawing board. */
export function draw(s, w, H, quality = 0.92) {
  const job = line.then(async () => { await places(); clearTimeout(idle); try { for (let i = 0; ; i++) { try { kit = kit || new Kit(); return await kit.draw(s, w, H, quality); } catch (e) { kit?.close(); kit = null; if (i || e instanceof Trouble) throw e instanceof Trouble ? e : new Trouble("이 기기에서는 배경 그림을 그리지 못했습니다. 다른 창을 닫고 다시 해 보세요."); } } } finally { rest(); } });
  line = job.catch(() => {}); return job;
}
/** The picture for an entry of a project: kept from the last time, or drawn again. */
export async function pictureOf(m) { const old = await store.get("files", m.id).catch(() => null); if (old?.blob) return old.blob; const s = specOf(m.path); if (!s || performance.now() - (failed.get(m.id) ?? -1e9) < 15000) return null; const blob = await draw(s, s.w, s.h).catch(e => { console.warn(e); failed.set(m.id, performance.now()); return null; }); if (!blob) return null; store.put("files", m.id, { id: m.id, name: m.name, kind: "photo", bytes: blob.size, at: Date.now(), blob }).catch(() => {}); return blob; }

// ---- the window where one is chosen
const HOURS = [[0, "낮"], [1, "저녁"], [2, "밤"]], SEASONS = [[0, "봄"], [1, "여름"], [2, "가을"], [3, "겨울"]], WEATHERS = [[0, "맑음"], [1, "비"], [2, "눈"], [3, "안개"]], STYLES = [[0, "색"], [1, "옅은 색"], [2, "회색"], [3, "망점"]];
/** Gives {id, eye, hour, season, weather, style}, or null when the window is closed. */
export async function choosePlace(app, was, ratio, yes = "이 배경 넣기") {
  let A; try { A = await places(); } catch (e) { toast(e.message, { bad: true }); return null; }
  return new Promise(ok => {
    let s = was ? { eye: 0, style: 0, ...was } : null, done = null, turn = 0, shown = null; const find = h("input.tx", { type: "search", placeholder: "장소 찾기 (카페, 바다, 공사장 …)", "aria-label": "장소 찾기", oninput: () => list(), onkeydown: e => e.stopPropagation() }), grid = h("div.stack"), img = h("img", { alt: "", draggable: false }), spin = h("i.spin"), view = h("div.pl-v", { style: { aspectRatio: String(clamp(ratio, 0.75, 1.9)) } }, img, spin), side = h("div.stack"), body = h("div.stack");
    view.style.setProperty("--r", clamp(ratio, 0.75, 1.9)); const spot = () => A.places.find(p => p.id === s.id), fresh = id => { const p = A.places.find(x => x.id === id); return { id, eye: 0, hour: p.hour, season: p.season, weather: p.weather > 3 ? 0 : p.weather, style: s?.style || 0 }; };
    const see = async () => { const n = ++turn, [w, H] = sizeFor(ratio, 420); view.classList.add("wait"); try { const b = await new Promise((yes2, no) => setTimeout(() => (n === turn ? draw(s, w, H, 0.85).then(yes2, no) : yes2(null)), 60)); if (n !== turn || !b) return; if (shown) URL.revokeObjectURL(shown); shown = URL.createObjectURL(b); img.src = shown; view.classList.remove("wait"); } catch (e) { if (n === turn) { view.classList.remove("wait"); toast(e.message, { bad: true }); } } };
    const set = (k, v) => { s[k] = v; if (k === "weather" && v === 2) s.season = 3; if (k === "season" && v !== 3 && s.weather === 2) s.weather = 0; page(); see(); };
    const list = () => { const w = find.value.trim().toLowerCase(), out = []; A.placeGroups.forEach((g, i) => { const l = A.places.filter(p => p.group === i && (!w || `${p.ko} ${p.en} ${g}`.toLowerCase().includes(w))); if (l.length) out.push(h("div.pl-g", h("h4", g), h("div.pl-l", l.map(p => h("button", { type: "button", class: s?.id === p.id ? "on" : "", onclick: e => { s = fresh(p.id); img.src = thumb(p.id); page(); see(); for (const x of grid.querySelectorAll("button")) x.classList.toggle("on", x === e.currentTarget); body.parentElement.scrollTop = 0; } }, h("img", { src: thumb(p.id), alt: "", loading: "lazy", draggable: false }), h("span", p.ko)))))); }); grid.replaceChildren(...(out.length ? out : [h("p.note", "찾는 장소가 없습니다.")])); };
    const page = () => { d.box.querySelector("footer .main").disabled = !s; if (!s) { body.replaceChildren(find, grid); return; } const p = spot(); side.replaceChildren(h("div.pl-n", h("b", p.ko), btn("다른 장소", () => find.scrollIntoView({ block: "start", behavior: "smooth" }), { small: true, icon: "swap" })), h("div.fld", h("span", "보는 자리"), seg(p.eyes.map((_, i) => [i, String(i + 1)]), s.eye, v => set("eye", v))), ...(p.space ? [] : [h("div.fld", h("span", "시간"), seg(HOURS, s.hour ?? p.hour, v => set("hour", v)))]), ...(p.weathers && !p.space ? [h("div.fld", h("span", "날씨"), seg(WEATHERS, s.weather > 3 ? 0 : s.weather ?? 0, v => set("weather", v))), h("div.fld", h("span", "계절"), seg(SEASONS, s.season ?? p.season, v => set("season", v)))] : []), h("div.fld", h("span", "그림"), seg(STYLES, s.style, v => set("style", v)))); if (!view.isConnected) body.replaceChildren(h("div.pl-s", view, side), find, grid); };
    const d = dialog("배경 그림", body, { wide: true, closed: () => { turn++; if (shown) URL.revokeObjectURL(shown); ok(done); }, foot: [btn("취소", () => d.close()), btn(yes, () => { done = { ...s }; d.close(); }, { main: true, disabled: true })] });
    page(); list(); if (s) { img.src = thumb(s.id); see(); }
  });
}
