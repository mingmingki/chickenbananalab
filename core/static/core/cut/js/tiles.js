// Small cards for the lists: something to look at, a name, and what happens when it is pressed or dragged into the film.
import { h } from "@cut/ui";

export const drag = (el, what) => { el.draggable = true; el.addEventListener("dragstart", e => { e.dataTransfer.setData("text/cut", JSON.stringify(what)); e.dataTransfer.effectAllowed = "copy"; }); return el; };
export const card = (name, inner, go, what, o = {}) => { const e = h("button.tile" + (o.cls ? "." + o.cls : ""), { type: "button", title: o.title || name, onclick: go, data: o.data, "aria-label": o.bare ? name : null }, h("span.tile-p", inner), !o.bare && h("span.tile-n", name)); return what ? drag(e, what) : e; };
/** One picture out of a sheet of pictures: place `i` in rows of `cols`. */
export const sprite = (app, sheet, i, cols, rows) => h("i.spr", { style: { backgroundImage: `url("${app.base}img/${sheet}.webp?v=${app.pack}")`, backgroundSize: `${cols * 100}% ${rows * 100}%`, backgroundPosition: `${cols > 1 ? ((i % cols) / (cols - 1)) * 100 : 0}% ${rows > 1 ? (Math.floor(i / cols) / (rows - 1)) * 100 : 0}%` } });
/** The row of names above a long list. It shows where one is and jumps to the others. */
export const heads = (el, groups) => { const bar = h("div.chips", groups.map(([k, n], i) => h("button", { type: "button", class: i ? "" : "on", onclick: () => { const s = el.querySelector(`[data-g="${k}"]`); s && el.scrollTo({ top: s.offsetTop - el.offsetTop - 4, behavior: "smooth" }); } }, n))); el.addEventListener("scroll", () => { let at = 0; groups.forEach(([k], i) => { const s = el.querySelector(`[data-g="${k}"]`); if (s && s.offsetTop - el.offsetTop - 60 <= el.scrollTop) at = i; }); [...bar.children].forEach((b, i) => b.classList.toggle("on", i === at)); }, { passive: true }); return bar; };
export const part = (key, name, ...kids) => h("section.set", { data: { g: key } }, name && h("h4", name), kids);
export const grid = (n, ...kids) => h("div.tiles.n" + n, kids);
