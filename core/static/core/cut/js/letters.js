// Titles: line breaks, outlines, shadows, boxes and words that follow a voice. Drawn on a canvas, then moved by the graphics chip.
import { FONTS } from "@cut/data";
import { poseAt, wordsOf } from "@cut/model";

const FALL = '"Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR","Noto Sans JP",sans-serif', UNIT = 0.1, WIDEST = 0.94, SMALL = 0.68;
const css = (c, a = 1) => `rgba(${(c >> 16) & 255},${(c >> 8) & 255},${c & 255},${a})`;
export const board = (w, h) => { w = Math.max(1, Math.round(w)); h = Math.max(1, Math.round(h)); if (typeof document === "undefined") return new OffscreenCanvas(w, h); const c = document.createElement("canvas"); c.width = w; c.height = h; return c; };

// ---- fonts
const state = new Map(); let base = "/static/core/cut/fonts/", ver = ""; const heard = new Set();
export const fontsFrom = (b, v) => { base = b; ver = v || ""; };
export const onFont = f => heard.add(f);
/** The plain font is Pretendard, so a film looks the same on every device. */
const family = id => (FONTS.some(f => f.id === id) ? id : id ? id : "Pretendard");
export function loadFont(id) {
  const n = family(id), f = FONTS.find(x => x.id === n); if (!f) return Promise.resolve(); let s = state.get(n); if (s) return s.wait; s = { done: false }; state.set(n, s);
  s.wait = Promise.all(f.files.map(([stem, w]) => { const face = new FontFace("cut " + n, `url("${base}${stem}.woff2${ver ? "?v=" + ver : ""}") format("woff2")`, { weight: f.files.length === 1 ? "100 900" : w === "bold" || +w >= 600 ? "600 900" : "100 500" }); return face.load().then(x => { (typeof document === "undefined" ? self : document).fonts.add(x); }); })).then(() => { s.done = true; kept.clear(); heard.forEach(h => h(n)); }, () => { state.delete(n); }); return s.wait;
}
export const loadFonts = p => Promise.all([...new Set(p.titles.map(t => t.style.font || ""))].map(loadFont));
const ready = id => !!state.get(family(id))?.done;
const fontOf = (y, size) => { const n = family(y.font); if (!state.has(n)) loadFont(n); return `${y.bold ? 700 : 500} ${size}px "cut ${n}","${n}",${FALL}`; };

// ---- measuring
const pen = board(8, 8).getContext("2d"), kept = new Map();
const keep = (k, f) => { let v = kept.get(k); if (v === undefined) { if (kept.size > 400) kept.clear(); v = f(); kept.set(k, v); } return v; };
const wide = (g, s, gap) => { let w = g.measureText(s).width; if (gap) w += gap * Math.max(0, [...s].length); return w; };
/** Places of all words: runs with their own baseline, and the size of the whole. Numbers are pixels. */
function layout(t, p, W) {
  const y = t.style, k = ["L", t.text, t.sub, y.font, y.bold, y.align, y.spacing, y.leading, p.toFixed(2), W, ready(y.font)].join("|"); return keep(k, () => {
    const lines = [], most = W * WIDEST, gap = y.spacing * p; let word = 0, at = 0, tall = 0;
    const lay = (text, size, main, before) => {
      pen.font = fontOf(y, size); const m = pen.measureText("가힣Ag"), up = m.fontBoundingBoxAscent ?? size * 0.95, down = m.fontBoundingBoxDescent ?? size * 0.25, space = wide(pen, " ", gap), full = up + down, lh = y.leading < 0 ? full * Math.max(0.6, 1 + y.leading) : full; let first = true;
      for (const para of text.split("\n")) {
        let line = { runs: [], w: 0 }; const push = () => { tall += first ? before : 0; first = false; tall += lh; lines.push({ ...line, base: tall - down, up, down, size }); tall += Math.max(0, y.leading + 0.12) * p; line = { runs: [], w: 0 }; };
        for (const m of para.matchAll(/\S+/g)) {
          let s = m[0], from = at + m.index, w = wide(pen, s, gap); if (line.runs.length && line.w + space + w - gap > most) push();
          while (w - gap > most && [...s].length > 1) { const c = [...s]; let n = c.length - 1; while (n > 1 && wide(pen, c.slice(0, n).join(""), gap) - gap > most) n--; const a = c.slice(0, n).join(""); line.runs.push({ s: a, x: 0, w: wide(pen, a, gap), word: main ? word : -1, from: main ? from : -1 }); line.w = line.runs[0].w; push(); s = c.slice(n).join(""); from += a.length; w = wide(pen, s, gap); }
          const x = line.runs.length ? line.w + space : 0; line.runs.push({ s, x, w, word: main ? word : -1, from: main ? from : -1 }); line.w = x + w; if (main) word++;
        }
        push(); at += para.length + 1;
      }
    };
    lay(t.text, p, true, 0); if (t.sub) lay(t.sub, p * SMALL, false, p * 0.06); tall -= Math.max(0, y.leading + 0.12) * p;
    const w = Math.ceil(Math.max(1, ...lines.map(l => l.w - gap))) + 2, runs = []; for (const l of lines) { const off = y.align === "left" ? 1 : y.align === "right" ? w - 1 - (l.w - gap) : (w - (l.w - gap)) / 2; for (const r of l.runs) runs.push({ ...r, x: r.x + off, y: l.base, size: l.size, up: l.up, down: l.down }); }
    return { w, h: Math.ceil(tall), runs, words: word };
  });
}
/** Handwriting reaches over its own line. Every word counts, because each one can stand at the edge. */
function spill(t) {
  const y = t.style; return keep(["S", t.text, y.font, y.bold, ready(y.font)].join("|"), () => { pen.font = fontOf(y, 100); let x = 0, h = 0; const f = pen.measureText("가"), up = f.fontBoundingBoxAscent ?? 95, down = f.fontBoundingBoxDescent ?? 25; for (const w of wordsOf(t.text).slice(0, 60)) { const m = pen.measureText(w); x = Math.max(x, m.actualBoundingBoxLeft, m.actualBoundingBoxRight - m.width); h = Math.max(h, m.actualBoundingBoxAscent - up, m.actualBoundingBoxDescent - down); } return [x / 100, h / 100]; });
}
function pad(t, p) { const y = t.style, [sx, sy0] = spill(t), sy = sy0 + Math.max(0, -y.leading) * 1.25, o = y.outline + y.rim + y.deep, e = Math.max(o, y.shadow > 0 ? 0.16 : 0); return y.box > 0 ? [p * Math.max(0.42, sx + o + 0.15), p * Math.max(0.2, sy + o + 0.1)] : [p * (sx + e + 0.06), p * (sy + e + 0.06)]; }
const points = (W, H, k) => Math.max(3, UNIT * k * Math.min(W, H));
const bare = w => w.replace(/^[.,·…"“”'‘’]+|[.,·…"“”'‘’]+$/g, "") || w;
/** Size of a title as parts of the picture, for the frame around it. */
export function measure(t, W, H, k) {
  if (t.style.hot != null && t.style.beat === "alone") { const w = wordsOf(t.text).sort((a, b) => b.length - a.length)[0]; if (w) return measure({ ...t, text: bare(w), sub: "", style: { ...t.style, beat: "color" } }, W, H, k); }
  const p = points(W, H, k ?? t.pose.size), l = layout(t, p, W), [mx, my] = pad(t, p); return [(l.w + 2 * mx) / W, (l.h + 2 * my) / H];
}
/** The word that is spoken at a moment. Without known times the words share the time evenly. */
export function wordAt(t, since) { const n = wordsOf(t.text).length; if (!n) return -1; if (t.words.length === n) { let i = t.words.findIndex(x => x > since + 0.02); if (i < 0) i = n; return Math.max(0, i - 1); } return Math.min(n - 1, Math.max(0, Math.floor((since / Math.max(0.1, t.seconds)) * n))); }
const begins = (t, w) => { const n = wordsOf(t.text).length; return w <= 0 || !n ? 0 : t.words.length === n ? t.words[w] - 0.02 : (t.seconds * w) / n; };
const ink = c => (((c >> 16) & 255) * 0.299 + ((c >> 8) & 255) * 0.587 + (c & 255) * 0.114 > 150 ? 0x14141A : 0xFFFFFF);
const LONG = { grow: 0.16, show: 0.18, box: 0.14, pen: 0.2, alone: 0.17 };

export class Letters {
  /** A name for the picture of this moment: the same name means the same picture. */
  key(t, W, H, big, shown, since) {
    const y = t.style; let k = `T|${W}|${H}|${big.toFixed(3)}|${t.text}|${t.sub}|${JSON.stringify(y)}|${ready(y.font)}|${shown === Infinity ? "" : shown}`; if (y.hot != null && wordsOf(t.text).length) { const w = wordAt(t, since), u = since - begins(t, w), long = LONG[y.beat] || 0; k += `|${w}|${u < long ? Math.round(u * 60) : ""}`; } return k;
  }
  draw(t, W, H, big, shown, since) {
    const y = t.style, words = wordsOf(t.text); if (!words.length) return null; const hot = y.hot != null, w = hot ? wordAt(t, since) : -1, u = hot ? since - begins(t, w) : 9, out = (long, much = 1.70158) => { const v = Math.min(1, Math.max(0, u / long)) - 1; return 1 + (much + 1) * v * v * v + much * v * v; };
    if (hot && y.beat === "alone") return this.alone(t, W, H, big, words[w], out(LONG.alone, 2.2));
    const p = points(W, H, big), l = layout(t, p, W), [mx, my] = pad(t, p), ww = Math.min(8000, Math.ceil(l.w + 2 * mx)), hh = Math.min(8000, Math.ceil(l.h + 2 * my)), beat = hot ? y.beat : "", own = beat === "grow" || beat === "show" || beat === "box", extra = own || beat === "pen" ? Math.ceil(p * 0.45) : 0, c = board(ww + 2 * extra, hh + 2 * extra), g = c.getContext("2d"); g.translate(extra, extra);
    if (y.box > 0) { g.fillStyle = css(y.boxColor, Math.min(1, y.box)); const q = Math.min(y.boxRound * Math.min(p * 1.4, hh), ww / 2, hh / 2); g.beginPath(); g.roundRect(0, 0, ww, hh, q); g.fill(); }
    const spot = own || beat === "pen" ? this.spot(l, w, mx, my, y, p) : null;
    if (beat === "pen" && spot) { const v = Math.min(1, Math.max(0.02, u / LONG.pen)), k = 1 - (1 - v) * (1 - v), r = [spot.x - p * 0.07, spot.y + spot.h * 0.52, spot.w + p * 0.14, spot.h * 0.56]; g.save(); g.beginPath(); g.rect(r[0], r[1], r[2] * k, r[3]); g.clip(); g.fillStyle = css(y.hot); g.beginPath(); g.roundRect(...r, Math.min(p * 0.06, r[3] / 2)); g.fill(); g.restore(); }
    if (beat === "box" && spot) { const k = 0.75 + 0.25 * out(LONG.box), r = [spot.x - p * 0.15, spot.y - p * 0.13, spot.w + p * 0.3, spot.h + p * 0.26]; g.save(); g.globalAlpha = Math.min(1, Math.max(0.2, u / 0.06)); g.translate(r[0] + r[2] / 2, r[1] + r[3] / 2); g.scale(k, k); g.fillStyle = css(y.hot); g.beginPath(); g.roundRect(-r[2] / 2, -r[3] / 2, r[2], r[3], Math.min(p * 0.26, r[3] / 2)); g.fill(); g.restore(); }
    const colour = r => (r.word < 0 ? null : beat === "sung" ? (r.word <= w ? y.hot : null) : beat === "color" && r.word === w ? y.hot : null), sung = beat === "sung";
    const seen = r => (own && r.word === w ? false : beat === "show" && r.word > w ? false : true); this.write(g, c, extra, t, l, mx, my, p, { seen, colour, shown, plain: sung });
    if (own && spot) { const cx = spot.x + spot.w / 2, cy = spot.y + spot.h / 2; let k = 1, al = 1; if (beat === "grow") k = 1 + (Math.min(1.16, 1 + (p * 0.34) / Math.max(1, spot.w)) - 1) * out(LONG.grow); else if (beat === "show") { k = 0.6 + 0.4 * out(LONG.show); al = Math.min(1, Math.max(0, u / 0.07)); } if (al > 0.01) this.write(g, c, extra, t, l, mx, my, p, { seen: r => r.word === w, colour: () => (beat === "box" ? ink(y.hot) : y.hot), shown, plain: true, bald: beat === "box", zoom: [k, cx, cy], alpha: al }); }
    c.meta = { w: ww, h: hh, dx: extra, dy: extra }; return c;
  }
  alone(t, W, H, big, word, k) {
    const x = { ...t, text: bare(word), sub: "", words: [], style: { ...t.style, beat: "color", color: t.style.hot, hot: undefined } }, a = this.draw(x, W, H, big, Infinity, 0); if (!a) return null; const m = a.meta, p = points(W, H, big); let s = null; if (t.sub) s = this.draw({ ...t, text: t.sub, sub: "", words: [], style: { ...t.style, hot: undefined, color2: undefined } }, W, H, big * SMALL * 0.6, Infinity, 0);
    const over = Math.ceil(0.12 * Math.max(m.w, m.h)), side = Math.max(over, s ? Math.ceil((s.width - m.w) / 2) + 2 : 0), low = Math.max(over, s ? s.height + 2 : 0), c = board(m.w + 2 * side, m.h + over + low), g = c.getContext("2d"); if (s) g.drawImage(s, Math.round(side + (m.w - s.width) / 2), Math.round(over + m.h - p * 0.12)); g.translate(side + m.w / 2, over + m.h / 2); g.scale(k, k); g.drawImage(a, -m.w / 2 - m.dx, -m.h / 2 - m.dy); c.meta = { w: m.w, h: m.h, dx: side, dy: over }; return c;
  }
  spot(l, w, mx, my, y, p) { const r = l.runs.filter(r => r.word === w); if (!r.length) return null; pen.font = fontOf(y, p); const m = pen.measureText("가힣Ag"), up = m.actualBoundingBoxAscent, h = up + m.actualBoundingBoxDescent, x0 = Math.min(...r.map(q => q.x)), x1 = Math.max(...r.map(q => q.x + q.w)) - y.spacing * p, y0 = Math.min(...r.map(q => q.y)) - up, y1 = Math.max(...r.map(q => q.y)) - up + h; return { x: x0 + mx, y: y0 + my, w: x1 - x0, h: y1 - y0 }; }
  /** Outline, rim, depth and letters throw one shadow together, so they are drawn on their own sheet first. */
  write(g, c, extra, t, l, mx, my, p, o) {
    const y = t.style, gap = y.spacing, runs = l.runs.filter(o.seen), one = this.sheet && this.sheet.width >= c.width && this.sheet.height >= c.height ? this.sheet : (this.sheet = board(Math.max(c.width, this.sheet?.width || 0), Math.max(c.height, this.sheet?.height || 0))), q = one.getContext("2d"); q.setTransform(1, 0, 0, 1, 0, 0); q.clearRect(0, 0, one.width, one.height); q.translate(extra, extra); if (o.zoom) { const [k, cx, cy] = o.zoom; q.translate(cx, cy); q.scale(k, k); q.translate(-cx, -cy); } q.lineJoin = "round"; q.lineCap = "round"; q.textBaseline = "alphabetic";
    const each = f => { for (const r of runs) { let s = r.s; if (r.from >= 0 && o.shown !== Infinity) { const n = o.shown - [...t.text.slice(0, r.from)].length; if (n <= 0) continue; s = [...s].slice(0, n).join(""); } q.font = fontOf(y, r.size); if (!gap) f(s, r.x + mx, r.y + my, r); else { let x = r.x + mx; for (const ch of s) { f(ch, x, r.y + my, r); x += q.measureText(ch).width + gap * p; } } } };
    const coat = (wide, color, off = 0) => { q.strokeStyle = q.fillStyle = css(color); each((s, x, yy, r) => { if (wide > 0) { q.lineWidth = 2 * wide * r.size; q.strokeText(s, x + off, yy + off); } q.fillText(s, x + off, yy + off); }); };
    if (!o.bald) { if (y.deep > 0) { const far = y.deep * p * 0.75, n = Math.max(2, Math.min(40, Math.ceil(far))); for (let i = n; i >= 1; i--) coat(y.outline + y.rim, y.deepColor, (far * i) / n); } if (y.rim > 0) coat(y.outline + y.rim, y.rimColor); if (y.outline > 0) coat(y.outline, y.outlineColor); }
    let paint = css(y.color); if (y.color2 != null && !o.plain) { paint = q.createLinearGradient(0, my, 0, my + l.h); paint.addColorStop(0.15, css(y.color)); paint.addColorStop(0.85, css(y.color2)); } each((s, x, yy, r) => { const h = o.colour(r); q.fillStyle = h == null ? paint : css(h); q.fillText(s, x, yy); });
    g.save(); g.setTransform(1, 0, 0, 1, 0, 0); if (o.alpha != null) g.globalAlpha = o.alpha; if (y.shadow > 0 && !o.bald) { g.shadowColor = css(y.shadowColor, Math.min(1, y.shadow)); g.shadowBlur = p * 0.12; g.shadowOffsetY = p * 0.04; } g.drawImage(one, 0, 0, c.width, c.height, 0, 0, c.width, c.height); g.restore();
  }
}
/** A picture of a style for the lists: `t` is a title, `W` × `H` the size in pixels. */
export function sample(t, W, H, k = 1) { const l = new Letters(), S = Math.min(W, H) * 60; let s = (t.pose.size * k) / 6; const [w, h] = measure(t, S, S, s), fit = Math.min(1, (W * 0.9) / (w * S), (H * 0.9) / (h * S)); s *= fit; return l.draw(t, S, S, s, Infinity, t.seconds * 0.4); }
export { poseAt };
