// Draws one moment of a film on the graphics chip. The preview, the small pictures and the export use the same code.
import * as S from "@cut/shaders";
import { LOOKS } from "@cut/data";
import { act, clamp, smooth, poseAt, natural, places, sourceAt, clipSeconds, layerEnd, titleEnd, isFilm } from "@cut/model";
import { spriteLayer, shapeImage, shapeRoom, mouldMask, joinMask, chance } from "@cut/draw";
import { Letters } from "@cut/letters";
import { liveOf, liveCode } from "@cut/live";

const M3 = (a, b, c, d, e, f) => new Float32Array([a, b, 0, c, d, 0, e, f, 1]); // x' = a x + c y + e, y' = b x + d y + f
const mul = (p, q) => { const o = new Float32Array(9); for (let c = 0; c < 3; c++) for (let r = 0; r < 3; r++) o[c * 3 + r] = p[r] * q[c * 3] + p[3 + r] * q[c * 3 + 1] + p[6 + r] * q[c * 3 + 2]; return o; };
export const ID = M3(1, 0, 0, 1, 0, 0), QUART = [ID, M3(0, -1, 1, 0, 0, 1), M3(-1, 0, 0, -1, 1, 1), M3(0, 1, -1, 0, 1, 0)];
export const hex = c => [((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255];
const fract = x => x - Math.floor(x), noise = n => fract(Math.sin(n * 127.1 + 311.7) * 43758.5453);
/** How much red, green and blue change when light of another temperature is made neutral. */
const WARM = {};
function warmth(w) {
  const k = Math.round(w); if (!k) return [1, 1, 1]; if (WARM[k]) return WARM[k];
  const white = T => { const x = T <= 7000 ? -4.607e9 / T ** 3 + 2.9678e6 / T ** 2 + 0.09911e3 / T + 0.244063 : -2.0064e9 / T ** 3 + 1.9018e6 / T ** 2 + 0.24748e3 / T + 0.23704, y = -3 * x * x + 2.87 * x - 0.275, X = x / y, Z = (1 - x - y) / y; return [3.2406 * X - 1.5372 - 0.4986 * Z, -0.9689 * X + 1.8758 + 0.0415 * Z, 0.0557 * X - 0.204 + 1.057 * Z]; };
  const a = white(6500), b = white(6500 + k * (k > 0 ? 38 : 24)), g = a.map((v, i) => v / b[i]), l = 0.2126 * g[0] + 0.7152 * g[1] + 0.0722 * g[2]; return (WARM[k] = g.map(v => v / l));
}
const LOOK = Object.fromEntries(LOOKS.map(l => [l.id, l]));

export class Painter {
  constructor(canvas, opt = {}) {
    this.canvas = canvas; const gl = (this.gl = canvas.getContext("webgl2", { alpha: false, antialias: false, depth: false, stencil: false, preserveDrawingBuffer: !!opt.keep, powerPreference: "high-performance" }));
    if (!gl) throw new Error("이 브라우저에서는 영상 화면을 그릴 수 없습니다. 크롬·엣지·사파리 최신 버전에서 열어 주세요.");
    this.progs = new Map(); this.pool = new Map(); this.busy = []; this.pics = new Map(); this.images = opt.images || (() => null); this.tables = opt.tables || (() => null); this.words = new Letters(); this.short = 1; this.tick = 0;
    this.quad = gl.createVertexArray(); gl.bindVertexArray(this.quad); gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.disable(gl.DEPTH_TEST); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1); this.max = Math.min(4096, gl.getParameter(gl.MAX_TEXTURE_SIZE)); this.white = this.solid([1, 1, 1, 1]);
  }
  solid(c) { const gl = this.gl, x = this.texture(1, 1); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(c.map(v => v * 255))); return x; }
  texture(w, h) { const gl = this.gl, tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, tex); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR); return { tex, w, h }; }
  /** A picture from outside: canvas, bitmap, or frame of a film. */
  upload(src, w, h, old, mip) {
    const gl = this.gl, x = old || this.texture(w, h); gl.bindTexture(gl.TEXTURE_2D, x.tex); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); x.w = w; x.h = h; x.mip = false; if (mip) this.mip(x); return x;
  }
  mip(x) { if (x.mip) return x; const gl = this.gl; gl.bindTexture(gl.TEXTURE_2D, x.tex); gl.generateMipmap(gl.TEXTURE_2D); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); x.mip = true; return x; }
  drop(x) { if (x) { this.gl.deleteTexture(x.tex); if (x.fb) this.gl.deleteFramebuffer(x.fb); } }
  /** A picture to draw into; it goes back to the pool when the frame is done. */
  rt(w, h) {
    w = Math.max(1, Math.min(this.max, Math.round(w))); h = Math.max(1, Math.min(this.max, Math.round(h))); const k = w + "x" + h, l = this.pool.get(k), gl = this.gl; let x = l && l.pop();
    if (!x) { x = this.texture(w, h); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null); x.fb = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, x.fb); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, x.tex, 0); }
    else if (x.mip) { gl.bindTexture(gl.TEXTURE_2D, x.tex); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); }
    x.mip = false; x.k = k; x.used = this.tick; this.busy.push(x); return x;
  }
  sweep() {
    this.tick++; for (const x of this.busy) { let l = this.pool.get(x.k); if (!l) this.pool.set(x.k, (l = [])); l.push(x); } this.busy = [];
    if (this.tick % 90 === 0) { for (const [k, l] of this.pool) { const keep = l.filter(x => this.tick - x.used < 120); l.filter(x => this.tick - x.used >= 120).forEach(x => this.drop(x)); if (keep.length) this.pool.set(k, keep); else this.pool.delete(k); } for (const [k, x] of this.pics) if (this.tick - x.used > 400) { this.drop(x); this.pics.delete(k); } }
  }
  begin(fs) {
    const gl = this.gl, sh = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
    const id = gl.createProgram(), a = sh(gl.VERTEX_SHADER, S.VS), b = sh(gl.FRAGMENT_SHADER, fs); gl.attachShader(id, a); gl.attachShader(id, b); gl.bindAttribLocation(id, 0, "p"); gl.linkProgram(id); return [id, b];
  }
  /** Begins to make a program without waiting for it. True as soon as it can be used. */
  warm(name, fs) {
    if (this.progs.has(name)) return true; const gl = this.gl; if (this.par === undefined) { this.par = gl.getExtension("KHR_parallel_shader_compile"); this.soon = new Map(); } const w = this.soon.get(name); if (!w) { this.soon.set(name, this.begin(fs)); return false; }
    return !this.par || !!gl.getProgramParameter(w[0], this.par.COMPLETION_STATUS_KHR);
  }
  prog(name, fs) {
    let p = this.progs.get(name); if (p) return p; const gl = this.gl, [id, b] = this.soon?.get(name) || this.begin(fs); this.soon?.delete(name);
    if (!gl.getProgramParameter(id, gl.LINK_STATUS)) throw new Error(`[${name}] ${gl.getShaderInfoLog(b) || gl.getProgramInfoLog(id)}`);
    p = { id, u: {} }; const n = gl.getProgramParameter(id, gl.ACTIVE_UNIFORMS); let unit = 0; for (let i = 0; i < n; i++) { const q = gl.getActiveUniform(id, i), nm = q.name.replace("[0]", ""); p.u[nm] = { at: gl.getUniformLocation(id, q.name), type: q.type, size: q.size }; if (q.type === gl.SAMPLER_2D || q.type === gl.SAMPLER_3D) p.u[nm].unit = unit++; } this.progs.set(name, p); return p;
  }
  /** Draws with a program. `to` is a picture from `rt`, or null for the screen. */
  run(name, fs, to, set, o = {}) {
    const gl = this.gl, p = this.prog(name, fs), W = to ? to.w : this.canvas.width, H = to ? to.h : this.canvas.height; gl.bindFramebuffer(gl.FRAMEBUFFER, to ? to.fb : null); gl.viewport(0, 0, W, H); gl.useProgram(p.id); gl.bindVertexArray(this.quad);
    if (o.blend) { gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); } else gl.disable(gl.BLEND);
    const all = { M: M3(W, 0, 0, H, 0, 0), O: [W, H], F: to ? 1 : -1, R: [W, H], S: this.short, ...set };
    for (const k in p.u) {
      const u = p.u[k]; let v = all[k]; if (u.unit != null) { gl.activeTexture(gl.TEXTURE0 + u.unit); if (u.type === gl.SAMPLER_3D) gl.bindTexture(gl.TEXTURE_3D, (v || this.noTable()).tex); else gl.bindTexture(gl.TEXTURE_2D, (v || this.white).tex); gl.uniform1i(u.at, u.unit); continue; }
      if (v == null) v = u.type === gl.FLOAT || u.type === gl.INT ? 0 : u.type === gl.FLOAT_VEC2 ? [0, 0] : u.type === gl.FLOAT_VEC3 ? [0, 0, 0] : u.type === gl.FLOAT_VEC4 ? new Float32Array(4 * u.size) : ID;
      if (u.type === gl.FLOAT) gl.uniform1f(u.at, v); else if (u.type === gl.INT) gl.uniform1i(u.at, v); else if (u.type === gl.FLOAT_VEC2) gl.uniform2fv(u.at, v); else if (u.type === gl.FLOAT_VEC3) gl.uniform3fv(u.at, v); else if (u.type === gl.FLOAT_VEC4) gl.uniform4fv(u.at, v); else gl.uniformMatrix3fv(u.at, false, v);
    }
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4); if (to) to.mip = false; return to;
  }
  noTable() { if (!this.no3) { const gl = this.gl, tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_3D, tex); gl.texImage3D(gl.TEXTURE_3D, 0, gl.RGBA8, 1, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4)); this.no3 = { tex }; } return this.no3; }
  table3(id) {
    const d = this.tables(id); if (!d) return null; this.t3 = this.t3 || new Map(); let x = this.t3.get(id); if (x) return x; const gl = this.gl, tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_3D, tex); for (const k of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T, gl.TEXTURE_WRAP_R]) gl.texParameteri(gl.TEXTURE_3D, k, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texImage3D(gl.TEXTURE_3D, 0, gl.RGBA8, 33, 33, 33, 0, gl.RGBA, gl.UNSIGNED_BYTE, d); x = { tex }; this.t3.set(id, x); return x;
  }
  /** Drawn pictures are kept by name. */
  pic(k, make) { let x = this.pics.get(k); if (!x) { const c = make(); if (!c) return null; x = this.upload(c, c.width, c.height); x.meta = c.meta; this.pics.set(k, x); } x.used = this.tick; return x; }

  // ---- small tools
  copy(x, w, h) { const o = this.rt(w, h); return this.run("copy", S.COPY, o, { T: x, A: 1 }); }
  half(x) { const o = this.rt(Math.max(1, Math.ceil(x.w / 2)), Math.max(1, Math.ceil(x.h / 2))); return this.run("half", S.HALF, o, { T: x, D: [1 / o.w, 1 / o.h] }); }
  blur(x, r) { // r in points of x
    if (r < 0.4) return x; const w = x.w; let y = x; while (r * (y.w / w) > 5 && Math.min(y.w, y.h) > 24) y = this.half(y); const g = Math.max(0.5, r * (y.w / w));
    const a = this.rt(y.w, y.h); this.run("blur", S.BLUR, a, { T: y, D: [1 / y.w, 0], G: g }); const b = this.rt(y.w, y.h); return this.run("blur", S.BLUR, b, { T: a, D: [0, 1 / y.h], G: g });
  }
  blocks(x, g) { if (g <= 1.5) return x; this.mip(x); const o = this.rt(x.w, x.h); return this.run("blocks", S.BLOCKS, o, { T: x, g, L: Math.log2(g) }); }
  mixed(a, b, u) { const o = this.rt(a.w, a.h); return this.run("mix", S.MIX, o, { T: a, B: b, a: u }); }
  /** A background that moves (live.js) at a moment of its own time. */
  live(q, t, w, h) { return this.run("live." + q.id, liveCode(q.id), this.rt(w, h), { A: hex(q.c[0]), B: hex(q.c[1]), C: hex(q.c[2]), t: (q.at || 0) + t * (q.pace ?? 1), K: q.seed || 0 }); }
  fill(c, w, h) { const o = this.rt(w, h); return this.run("fill", S.FILL, o, { C: [...hex(c), 1] }); }

  // ---- one film
  /** From the finished picture of a clip back to the file: moves inside, cuts, turns. */
  way(c, t, src) {
    let m = ID; if (c.drift && c.drift !== "none") { const u = clamp(t / Math.max(0.1, clipSeconds(c)), 0, 1); let z = 1.14, dx = 0; if (c.drift === "closer") z = 1 + 0.14 * u; else if (c.drift === "away") z = 1.14 - 0.14 * u; else if (c.drift === "left") dx = (0.5 - u) * 0.12; else dx = (u - 0.5) * 0.12; m = M3(1 / z, 0, 0, 1 / z, 0.5 - 0.5 / z - dx / z, 0.5 - 0.5 / z); }
    const k = c.crop, w = Math.max(0.02, 1 - k.left - k.right), h = Math.max(0.02, 1 - k.top - k.bottom); m = mul(M3(w, 0, 0, h, k.left, k.top), m); m = mul(QUART[((c.quarter % 4) + 4) % 4], m); if (c.over) m = mul(M3(1, 0, 0, -1, 0, 1), m); if (c.flip) m = mul(M3(-1, 0, 0, 1, 1, 0), m);
    if (src.calm) m = mul(src.calm, m); return [mul(QUART[(src.turn || 0) % 4], m), m];
  }
  colours(c) {
    const l = c.look && c.amount > 0 ? LOOK[c.look] : null, s = c.shade, q = { con: c.contrast / 100, sat: c.saturation / 100, light: (c.light / 100) * 2.2, warm: warmth(c.warmth), sh: [s.shadows / 100, s.highlights / 100], much: c.amount / 100 };
    if (l) { const z = [0, 0, 0]; Object.assign(q, { useLook: 1, lc: l.contrast || 0, lf: l.fade || 0, ls: l.saturation ?? 1, lw: l.warm || 0, lg: l.green || 0, lgr: l.greens || 0, lbl: l.blues || 0, ll: l.lift || 0, ld: l.dark || z, lb: l.bright || z, lm: l.mono ? [...l.mono, 1] : [0, 0, 0, 0] }); }
    const t = c.table ? this.table3(c.table) : null; if (t && c.amount > 0) { q.useTable = 1; q.Q = t; q.tmuch = c.amount / 100; } q.plain = !l && !t && !c.contrast && !c.saturation && !c.light && !c.warmth && !s.shadows && !s.highlights ? 1 : 0; return q;
  }
  film(c, t, W, H, out, src) {
    const p = poseAt(c, t), [nw, nh] = natural(c, W, H), w = nw * p.size, h = nh * p.size; if (w < 0.5 || h < 0.5) return; const a = act(c.enter, c.leave, c.loop, c.turnTime, t, clipSeconds(c) - t), alpha = clamp(p.opacity * a.alpha, 0, 1); if (alpha < 0.002) return;
    const place = (iw, ih) => { const k = a.size, r = ((p.turn + a.turn) * Math.PI) / 180, co = Math.cos(r) * k, si = Math.sin(r) * k; return mul(M3(co, si, -si, co, (p.x + a.x) * W, (p.y + a.y) * H), M3(iw, 0, 0, ih, -iw / 2, -ih / 2)); };
    if (c.kind === "shape") { const kmax = Math.max(1, ...(c.keys.length ? c.keys.map(k => k.pose.size) : [c.pose.size])), sw = nw * kmax, sh = nh * kmax, name = `shape|${c.figure}|${c.paint}|${c.line}|${c.round}|${Math.round(sw * 2)}|${Math.round(sh * 2)}`, x = this.pic(name, () => shapeImage(c, sw, sh, Math.min(W, H))); if (!x) return; const rm = shapeRoom(c, Math.min(W, H)) * 2; let y = x; if (a.blur > 0) y = this.blur(this.copy(x, x.w, x.h), a.blur * this.short); this.lay(out, y, place(w + rm * p.size, h + rm * p.size), alpha, c.blend); return; }
    let x; const plainForm = !c.round && !c.mould && !c.feather && !c.rim;
    if (c.kind === "color" && liveOf(c.live?.id)) x = this.live(c.live, t, Math.min(1.5 * W, w), Math.min(1.5 * H, h));
    else if (c.kind === "color") { if (plainForm && !a.blur && !c.effect && !(c.look || c.table) && c.blend === "normal") { this.run("fill", S.FILL, out, { C: [...hex(c.paint), alpha], M: place(w, h) }, { blend: true }); return; } x = this.fill(c.paint, Math.min(1.5 * W, w), Math.min(1.5 * H, h)); }
    const vig = c.shade.vignette / 100, sharp = c.shade.sharp / 100, fx = c.effect && c.effectAmount > 0;
    const set = this.colours(c); if (!x) {
      if (!src || !src.tex) return; const [U, V0] = this.way(c, t, src); Object.assign(set, { T: src, U, V0 }); if (c.key != null) { const [r, g, b] = hex(c.key), hi = Math.max(r, g, b), d = hi - Math.min(r, g, b); let hh = 0; if (d > 1e-6) hh = 60 * (hi === r ? (g - b) / d + (g < b ? 6 : 0) : hi === g ? (b - r) / d + 2 : (r - g) / d + 4); set.useKey = 1; set.key = [hh, c.keyAmount, 0, 0]; }
      if (c.back && src.mask) { { const s = this.rt(...(src.w > src.h ? [768, 768 * src.h / src.w] : [768 * src.w / src.h, 768])); set.K = this.run("refine", S.REFINE, s, { T: src, K: src.mask, U: QUART[(src.turn || 0) % 4], N: [src.mask.w, src.mask.h] }); } set.useMask = c.back.kind === "gone" ? 1 : c.back.kind === "paint" ? 2 : 3; set.back = [...hex(c.back.paint ?? 0xF3EDE2), 1]; if (set.useMask === 3) { let s = this.copy(src, Math.min(320, src.w), Math.min(320, src.w) * (src.h / src.w)); set.BB = this.blur(s, (0.01 + 0.045 * ((c.back.amount ?? 50) / 100)) * Math.min(s.w, s.h) * 1.6); } }
      if (w < src.w * 0.55 || h < src.h * 0.55) this.mip(src);
      if (!fx && !sharp && plainForm && !a.blur && c.blend === "normal") { this.run("film", S.FILM, out, { ...set, A: alpha, M: place(w, h), R: [w, h], vig, vb: [0, 0, 1, 1] }, { blend: true }); return; }
      const k = Math.min(1, (1.6 * W) / w, (1.6 * H) / h); x = this.rt(w * Math.max(k, Math.min(1, 640 / Math.max(w, h))), h * Math.max(k, Math.min(1, 640 / Math.max(w, h)))); this.run("film", S.FILM, x, { ...set, A: 1 });
    } else if (!set.plain) { const y = this.rt(x.w, x.h); x = this.run("film", S.FILM, y, { ...set, T: x, U: ID, V0: ID, A: 1 }); }
    x = this.finish(x, c, t, sharp, vig); if (!plainForm) x = this.form(x, c); let m = place(w, h);
    if (a.blur > 0) { const e = 0.2, y = this.rt(x.w * (1 + 2 * e), x.h * (1 + 2 * e)); this.clear(y); this.run("copy", S.COPY, y, { T: x, A: 1, M: M3(x.w, 0, 0, x.h, x.w * e, x.h * e) }); x = this.blur(y, a.blur * Math.min(W, H) * (x.w / w)); m = place(w * (1 + 2 * e), h * (1 + 2 * e)); }
    this.lay(out, x, m, alpha, c.blend);
  }
  finish(x, c, t, sharp, vig) {
    if (sharp > 0) { const y = this.rt(x.w, x.h); x = this.run("sharp", S.SHARP, y, { T: x, a: sharp, r: Math.max(1, Math.max(x.w, x.h) * 0.0011) }); } if (c.effect && c.effectAmount > 0) x = this.effect(c.effect, c.effectAmount, t, x); if (vig > 0) { const y = this.rt(x.w, x.h); x = this.run("vign", S.VIGN, y, { T: x, a: vig }); } return x;
  }
  clear(x) { const gl = this.gl; gl.bindFramebuffer(gl.FRAMEBUFFER, x.fb); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); }
  form(x, c) { const [w, h] = [x.w, x.h], k = Math.min(1, 1000 / Math.max(w, h)), n = `${c.mould || "box"}|${Math.round(w * k)}|${Math.round(h * k)}|${c.mould ? 0 : c.round}|${c.feather}|${c.rim}|${c.rimColor}`, m = this.pic("mould|" + n, () => mouldMask(c, Math.round(w * k), Math.round(h * k), false)), ring = c.rim > 0 && c.feather < 1 ? this.pic("ring|" + n, () => mouldMask(c, Math.round(w * k), Math.round(h * k), true)) : null, y = this.rt(w, h); return this.run("mask", S.MASK, y, { T: x, K: m, C: ring || this.white, ring: ring ? 1 : 0 }); }
  /** Lays a picture on another one. Colours that meet in another way need a copy of what lies below. */
  lay(out, x, M, alpha, blend) {
    if (!blend || blend === "normal") { this.run("copy", S.COPY, out, { T: x, A: alpha, M }, { blend: true }); return; }
    const y = this.rt(out.w, out.h); this.clear(y); this.run("copy", S.COPY, y, { T: x, A: alpha, M }); const z = this.rt(out.w, out.h); this.run("blend", S.BLEND, z, { T: out, B: y, k: ["normal", "screen", "lighten", "multiply", "overlay", "soft"].indexOf(blend) }); this.run("copy", S.COPY, out, { T: z, A: 1 });
  }

  // ---- effects
  effect(id, amount, t, x) {
    const a = Math.min(1, amount / 100), w = x.w, h = x.h, S0 = this.short, short = Math.min(w, h); this.short = short; const go = (n, o = {}, from = x) => { const y = this.rt(w, h); return this.run("fx." + n, S.FX[n], y, { T: from, a, t, ...o }); }, L = (...l) => { const f = new Float32Array(32); l.forEach((r, i) => f.set(r, i * 4)); return f; };
    const drawn = kind => this.upload(spriteLayer(kind, w, h, a, t), 1, 1, this.sprites || (this.sprites = this.texture(1, 1))); let o = x;
    switch (id) {
      case "blur": o = this.copy(this.blur(x, short * 0.045 * a), w, h); break; case "mosaic": o = this.blocks(x.fb ? x : this.copy(x, w, h), Math.max(2, short * 0.08 * a)); break;
      case "glow": o = go("glow", { B: this.blur(x, short * 0.03) }); break;
      case "shake": { const d = short * 0.03 * a; o = go("turn", { P: [1 + 0.08 * a, 0.012 * a * Math.sin(t * 29), d * Math.sin(t * 41) * Math.cos(t * 13), d * Math.cos(t * 37) * Math.sin(t * 17 + 1)] }); break; }
      case "pulse": o = go("turn", { P: [1 + 0.16 * a * Math.exp(-fract(t * 2) * 5), 0, 0, 0] }); break; case "flash": o = go("flash", { P: [2.6 * a * Math.exp(-fract(t * 1.5) * 7), 0, 0, 0] }); break; case "rgb": o = go("rgb", { P: [short * 0.02 * a, 0, 0, 0] }); break;
      case "glitch": { const n = Math.floor(t * 12); if (noise(n * 1.7) >= 0.35 + 0.45 * a) { o = go("rgb", { P: [short * 0.004 * a, 0, 0, 0] }); break; } o = go("glitch", { P: [short * 0.018 * a, 0, 0, 0], L: L(...[0, 1, 2, 3, 4].map(k => { const q = n + k * 7.3; return [noise(q), 0.02 + 0.1 * noise(q + 1), (noise(q + 2) - 0.5) * 0.22 * a, 1]; })) }); break; }
      case "vhs": o = go("vhs", { P: [fract(t * 0.23), 0, 0, 0] }); break; case "old": o = go("old", { P: [(noise(Math.floor(t * 12)) - 0.5) * 0.35 * a, 0, 0, 0] }); break;
      case "snow": case "petals": case "leaves": case "hearts": case "confetti": case "rush": case "rec": case "reel": case "print": o = go("over", { B: drawn(id) }); break; case "rain": o = go("rain", { B: drawn(id) }); break; case "sparkle": case "bokeh": o = go("light", { B: drawn(id) }); break; case "fireworks": o = go("fire", { B: drawn(id) }); break;
      case "leak": o = go("leak", { L: L(...[[0.05, 0.85, 0.8], [0.98, 0.3, 0.65], [0.2, 0.05, 0.6]].map(([lx, ly, r], k) => [lx + 0.16 * Math.sin(t * 0.5 + k), 1 - (ly + 0.12 * Math.cos(t * 0.43 + k)), r, a * (0.55 + 0.45 * Math.sin(t * (0.9 + 0.37 * k) + k * 2.1))])) }); break;
      case "cinema": { const u = Math.min(1, t / 0.5); o = go("cinema", { P: [(w > h ? 0.256 : 0.2) * a * (1 - Math.pow(1 - u, 3)), 0, 0, 0] }); break; }
      case "finder": o = go("finder", { P: [w / 2 + short * 0.02 * Math.sin(t * 0.9), h / 2 - short * 0.016 * Math.cos(t * 0.7), short * (0.62 - 0.26 * a), 0] }); break;
      case "center": o = go("center", { B: this.blur(x, short * 0.03 * a) }); break; case "tilt": o = go("tilt", { B: this.blur(x, short * 0.028 * a) }); break; case "suck": o = go("suck", { P: [0.16 * a * (0.55 + 0.45 * (0.5 + 0.5 * Math.sin(t * 3.2))), 0, 0, 0] }); break; case "kaleido": o = go("kaleido", { P: [w * 0.06 * Math.sin(t * 0.5), t * 0.35, 0, 0] }); break;
      case "sketch": o = go("sketch", { B: this.blur(x, Math.max(1.5, short * 0.009)) }); break; case "comic": o = go("comic", { B: this.blur(x, Math.max(1.5, short * 0.007)) }); break; case "neon": { const e = go("edge"); o = go("neon", { B: e, C: this.blur(e, short * 0.012) }); break; }
      case "disco": { const l = [[1, 0.1, 0.45], [0.15, 0.35, 1], [0.95, 0.75, 0.1], [0.1, 0.95, 0.6], [0.7, 0.15, 1]], n = Math.floor(t * 1.9), k = fract(t * 1.9); o = go("disco", { L: L([0.5 - 0.4 * Math.sin(t * 1.3), 0.8, 0.95, Math.min(1, 1.5 * a) * (1 - 0.55 * k)], [0.5 + 0.45 * Math.sin(t * 1.6), 0, 0.75, Math.min(1, 1.3 * a)], [...l[n % 5], 0], [...l[(n + 2) % 5], 0]) }); break; }
      default: if (S.FX[id]) o = go(id); }
    this.short = S0; return o;
  }

  // ---- transitions
  join(kind, u, a, b) {
    const W = a.w, H = a.h, s = u * u * (3 - 2 * u), o = this.rt(W, H), set = { T: a, B: b, u, s }; let k = kind;
    if (["heart", "blinds", "tiles", "brush", "drops"].includes(kind)) { k = "mask"; set.K = this.upload(joinMask(kind, W, H, u), 1, 1, this.masks || (this.masks = this.texture(1, 1))); }
    if (kind === "blur" || kind === "pixel") { this.mip(a); this.mip(b); }
    if (kind === "glitch") { const l = new Float32Array(48), n = Math.floor(u * 9), fresh = chance(n * 3.1) < s || u > 0.9, m = Math.ceil(9 * Math.sin(Math.PI * u)); for (let i = 0; i < m; i++) { const q = n * 11 + i * 7.3; l.set([chance(q), 0.02 + 0.13 * chance(q + 1), (chance(q + 2) - 0.5) * 0.3 * Math.sin(Math.PI * u), (chance(q + 3) < 0.6) !== fresh ? 1 : 0], i * 4); } l[44] = fresh && u > 0.1 ? 1 : 0; set.L = l; set.n = m; }
    if (kind === "cube" || kind === "flip") { const l = new Float32Array(48); if (kind === "cube") { const t = (s * Math.PI) / 2; l.set([Math.PI / 2 - t, W / 2, 1, 1], 0); l.set([-t, W / 2, 1, 0], 4); } else { const t = s * Math.PI; l.set(t < Math.PI / 2 ? [-t, 0, 1, 0] : [Math.PI - t, 0, 1, 1], 0); } k = "space"; set.L = l; }
    if (!S.JOIN[k]) return b; return this.run("join." + k, S.JOIN[k], o, set);
  }

  // ---- the whole picture
  canvasOf(p, q, t, W, H, src) {
    const c = p.clips[q.index], at = t - q.start, o = this.rt(W, H), x = src(c, at); const ps = poseAt(c, at), [nw, nh] = natural(c, W, H), whole = c.kind === "video" && nw * ps.size >= W - 1 && nh * ps.size >= H - 1 && ps.x === 0.5 && ps.y === 0.5 && !ps.turn && ps.opacity > 0.999 && c.key == null && c.back?.kind !== "gone" && !c.round && !c.mould && !c.feather && c.enter === "none" && c.leave === "none";
    if (p.backdrop === "blur" && !whole && c.kind !== "color" && c.key == null && c.back?.kind !== "gone" && x && x.tex) {
      const e = 160 / Math.max(W, H), s = this.rt(W * e, H * e), [U, V0] = this.way(c, at, x), k = Math.max(s.w / nw, s.h / nh) * 1.08, w = nw * k, h = nh * k; this.mip(x); this.run("film", S.FILM, s, { ...this.colours(c), T: x, U, V0, A: 1, M: M3(w, 0, 0, h, (s.w - w) / 2, (s.h - h) / 2) }); this.run("ground", S.GROUND, o, { T: this.blur(s, 6) });
    } else this.run("fill", S.FILL, o, { C: [...(p.backdrop === "color" ? hex(p.color) : [0, 0, 0]), 1] });
    this.film(c, at, W, H, o, x); return o;
  }
  /** `src(clip, seconds since its start)` gives the picture of a film or photo that is ready now. */
  frame(p, t, src, o = {}) {
    const W = this.canvas.width, H = this.canvas.height, pl = o.places || places(p); this.short = Math.min(W, H); let out = null;
    if (!p.main.hidden) { let n = -1; pl.forEach((q, i) => { if (t >= q.start - 1e-6) n = i; }); if (n >= 0) { const q = pl[n], b = pl[n - 1]; if (b && b.end > t && b.join > 0) out = this.join(p.clips[b.index].join.kind, clamp((t - q.start) / b.join, 0, 1), this.canvasOf(p, b, t, W, H, src), this.canvasOf(p, q, t, W, H, src)); else if (t < q.end - 1e-6 || (o.last && n === pl.length - 1)) out = this.canvasOf(p, q, Math.min(t, q.end - 1e-4), W, H, src); } }
    if (!out) out = this.fill(p.backdrop === "color" ? p.color : 0, W, H);
    const seen = r => !p.above[r]?.hidden, items = [...p.layers.filter(l => seen(l.row) && t >= l.start - 1e-6 && t < layerEnd(l) - 1e-6).map(l => ({ r: l.row, l })), ...p.titles.filter(x => seen(x.row) && x.id !== o.without && t >= x.start - 1e-6 && t < titleEnd(x) - 1e-6).map(x => ({ r: x.row, x }))].sort((a, b) => a.r - b.r);
    for (const i of items) out = i.x ? this.title(i.x, t, W, H, out) : this.layer(i.l, t, W, H, out, src);
    if (o.to) { this.run("copy", S.COPY, o.to, { T: out, A: 1 }); } else this.run("copy", S.COPY, null, { T: out, A: 1 }); this.sweep(); return out;
  }
  layer(l, t, W, H, out, src) {
    const c = l.clip, at = t - l.start, left = layerEnd(l) - t;
    if (c.kind === "tint") { const a = act(c.enter, c.leave, "none", c.turnTime, at, left), alpha = clamp(poseAt(c, at).opacity * a.alpha, 0, 1), y = this.rt(W, H), set = this.colours(c); let x = set.plain ? out : this.run("film", S.FILM, y, { ...set, T: out, U: ID, V0: ID, A: 1 }); x = this.finish(x, c, at, c.shade.sharp / 100, c.shade.vignette / 100); return alpha > 0.999 ? x : this.mixed(out, x, alpha); }
    if (c.kind === "mosaic") {
      const p = poseAt(c, at), [nw, nh] = natural(c, W, H), short = Math.min(W, H), much = clamp(c.amount, 0, 100) / 100, a = act(c.enter === "none" ? "none" : "fade", c.leave === "none" ? "none" : "fade", "none", c.turnTime, at, left), m = { ...c, paint: 0xFFFFFF, line: 0, figure: c.figure === "oval" ? "oval" : "box" };
      const s = this.pic(`shape|m|${m.figure}|${c.round}|${Math.round(nw * 2)}|${Math.round(nh * 2)}`, () => shapeImage(m, nw, nh, short)), below = c.soft ? this.blur(out, short * (0.006 + much * 0.05)) : this.blocks(out, Math.max(3, short * (0.008 + much * 0.06))), r = (p.turn * Math.PI) / 180, co = Math.cos(r) * p.size, si = Math.sin(r) * p.size, iw = nw + 2, ih = nh + 2, y = this.copy(out, W, H);
      this.run("cover", S.COVER, y, { T: below, K: s, A: clamp(p.opacity * a.alpha, 0, 1), M: mul(M3(co, si, -si, co, p.x * W, p.y * H), M3(iw, 0, 0, ih, -iw / 2, -ih / 2)), R: [W, H] }, { blend: true }); return y;
    }
    this.film(c, at, W, H, out, isFilm(c) && c.kind !== "color" ? src(c, at) : null); return out;
  }
  title(x, t, W, H, out) {
    const since = t - x.start, p = poseAt(x, since), a = act(x.enter, x.leave, x.loop, x.turnTime, since, titleEnd(x) - t), big = x.keys.length ? Math.max(...x.keys.map(k => k.pose.size)) : p.size, alpha = clamp(p.opacity * a.alpha, 0, 1); if (alpha < 0.002) return out;
    const n = [...x.text].length, r = this.words.key(x, W, H, big, a.shown >= 1 ? Infinity : Math.floor(a.shown * n) + 1, since); let i = this.pic(r, () => this.words.draw(x, W, H, big, a.shown >= 1 ? Infinity : Math.floor(a.shown * n) + 1, since)); if (!i) return out;
    const m = i.meta, k = (p.size / big) * a.size, th = ((p.turn + a.turn) * Math.PI) / 180, co = Math.cos(th) * k, si = Math.sin(th) * k; let X = p.x * W + a.x * W, Y = p.y * H + a.y * H, y = i, w = i.w, h = i.h, ox = -m.w / 2 - m.dx, oy = -m.h / 2 - m.dy;
    if (a.blur > 0) { const e = Math.round(m.h), z = this.rt(w + 2 * e, h + 2 * e); this.clear(z); this.run("copy", S.COPY, z, { T: i, A: 1, M: M3(w, 0, 0, h, e, e) }); y = this.blur(z, a.blur * Math.min(W, H) * 0.6); w += 2 * e; h += 2 * e; ox -= e; oy -= e; } else if (k === 1 && !th) { X = Math.round(X + ox) - ox; Y = Math.round(Y + oy) - oy; }
    this.run("copy", S.COPY, out, { T: y, A: alpha, M: mul(M3(co, si, -si, co, X, Y), M3(w, 0, 0, h, ox, oy)) }, { blend: true }); return out;
  }
  dispose() { this.gl.getExtension("WEBGL_lose_context")?.loseContext(); }
}
export { smooth, sourceAt };
