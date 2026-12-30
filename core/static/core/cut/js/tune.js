// The songs of the program: one row with a name, how it sounds and a button to listen, and a window to choose one.
import { h, btn, icon, ib, clock, dialog, toast } from "@cut/ui";
import { drag, heads, part } from "@cut/tiles";
import { MUSIC_GROUPS, SONGS } from "@cut/music";

/** Plays one row after the other. `row(name, seconds, src, add, what, {say, wave, plus})` */
export class Listen {
  constructor(app) {
    this.app = app; this.on = null; const a = (this.audio = new Audio()); a.addEventListener("ended", () => this.stop()); a.addEventListener("error", () => { if (this.on && a.error && a.src) { this.stop(); toast("소리를 불러오지 못했습니다. 인터넷 연결을 확인해 주세요.", { bad: true }); } });
    a.addEventListener("timeupdate", () => { const w = this.on?.querySelector(".sw"); if (!w || !a.duration) return; const k = (a.currentTime / a.duration) * w.childElementCount; [...w.children].forEach((b, i) => b.classList.toggle("on", i < k)); });
  }
  stop() { this.audio.pause(); if (this.on) { this.on.classList.remove("on"); this.on.querySelector(".sw")?.remove(); } this.on = null; }
  async start(r, src, wave) {
    if (this.on === r) { this.stop(); return; } this.stop(); this.app.player.pause(); const a = this.audio; this.on = r; r.classList.add("on"); if (wave) r.querySelector(".sn").append(h("div.sw", { onclick: e => { e.stopPropagation(); const q = e.currentTarget.getBoundingClientRect(); if (a.duration) a.currentTime = a.duration * Math.min(0.99, Math.max(0, (e.clientX - q.left) / q.width)); } }, [...wave].map(c => h("i", { style: { height: Math.max(8, (parseInt(c, 36) / 35) * 100) + "%" } }))));
    a.src = await src(); a.volume = 0.8; a.play().catch(e => { if (e?.name !== "AbortError") this.stop(); });
  }
  row(n, len, src, add, what, o = {}) {
    const go = e => { e.stopPropagation(); this.start(r, src, o.wave); }, r = h("div.srow" + (o.say ? ".song" : ""), { onclick: go, data: o.data }, h("button.pl", { type: "button", "aria-label": n + " 들어 보기", onclick: go }, icon("play", 15), icon("pause", 15)), o.say ? h("div.sn", h("span", n), h("em", o.say)) : h("span", n), h("small", len < 10 ? len.toFixed(1) + "초" : clock(len)), o.label ? btn(o.label, e => { e.stopPropagation(); this.stop(); add(); }, { small: true }) : ib("plus", n + " 넣기", e => { e.stopPropagation(); this.stop(); add(); }, { size: 17 })); return what ? drag(r, what) : r;
  }
  song(s, add, what, o) { return this.row(s.name, s.length, async () => this.app.lib.music + s.id + ".m4a", add, what, { say: s.say, wave: s.wave, ...o }); }
}
/** All songs with their groups, and a field to find one. `f(song)` makes a row; `side` stands beside the field. */
export function songList(head, f, side = null) {
  const rows = SONGS.map(x => [x, f(x)]), sets = MUSIC_GROUPS.map(([g, n]) => part(g, n, h("div.rows", rows.filter(r => r[0].group === g).map(r => r[1])))), none = h("p.none", { hidden: true }, "찾는 곡이 없습니다. 다른 말로 찾아보세요."), s = h("div.pn-s", head, sets, none), bar = heads(s, MUSIC_GROUPS);
  const find = h("input.tx", { type: "search", placeholder: "곡 찾기 (결혼, 피아노, 뉴스 …)", "aria-label": "곡 찾기", onkeydown: e => e.stopPropagation(), oninput: () => {
    const w = find.value.trim().toLowerCase().split(/\s+/).filter(Boolean); let n = 0; for (const [x, e] of rows) { const q = `${x.name} ${x.say} ${MUSIC_GROUPS.find(g => g[0] === x.group)[1]}`.toLowerCase(), ok = w.every(k => q.includes(k)); e.hidden = !ok; if (ok) n++; }
    sets.forEach(t => { t.hidden = !t.querySelector(".srow:not([hidden])"); }); bar.hidden = !!w.length; none.hidden = n > 0; if (head) head.hidden = !!w.length; s.scrollTop = 0;
  } });
  return [h("div.pn-f" + (side ? ".two" : ""), find, side), bar, s];
}

/** A window with all songs. Gives the name of the chosen one, or null. `own()` takes music of the user and says whether there is some. */
export function chooseSong(app, was, own) {
  return new Promise(ok => { let done = null; const L = new Listen(app), d = dialog("배경 음악 고르기", h("div.pn", songList(h("p.note", "목소리보다 작게 깔고, 영상이 끝날 때 함께 끝나게 맞춥니다."), s => L.song(s, () => { done = s.id; d.close(); }, null, { label: s.id === was ? "쓰는 중" : "쓰기" }), own && btn("내 음악 넣기", async () => { L.stop(); if (await own()) d.close(); }, { small: true }))), { wide: true, foot: null, closed: () => { L.stop(); ok(done); } }); d.box.classList.add("bk-d"); });
}
