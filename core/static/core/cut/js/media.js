// Films, photos and sounds of the user. They stay in this browser: nothing is sent to a server.
import { Input, ALL_FORMATS, BlobSource, VideoSampleSink, AudioBufferSink, CanvasSink, EncodedPacketSink } from "mediabunny";
import { uid } from "@cut/model";
import { STICKERS } from "@cut/data";

export const RATE = 48000, PIECE = 96000;
// ---- a small database in the browser
let opened; const SHOPS = ["files", "films", "looks", "waves", "prefs"];
export const db = () => opened || (opened = new Promise((ok, no) => { const r = indexedDB.open("abchickend-cut", 1); r.onupgradeneeded = () => SHOPS.forEach(s => { if (!r.result.objectStoreNames.contains(s)) r.result.createObjectStore(s); }); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); }));
const ask = async (shop, how, f) => { const d = await db(); return new Promise((ok, no) => { const t = d.transaction(shop, how), q = f(t.objectStore(shop)); t.oncomplete = () => ok(q?.result); t.onerror = () => no(t.error); t.onabort = () => no(t.error || new Error("저장 공간이 부족합니다.")); }); };
export const store = { get: (s, k) => ask(s, "readonly", o => o.get(k)), put: (s, k, v) => ask(s, "readwrite", o => o.put(v, k)), del: (s, k) => ask(s, "readwrite", o => o.delete(k)), keys: s => ask(s, "readonly", o => o.getAllKeys()), all: s => ask(s, "readonly", o => o.getAll()) };

export class Trouble extends Error {}
const PHOTO = /\.(jpe?g|png|webp|gif|bmp|avif|heic|heif|svg)$/i, FILM = /\.(mp4|m4v|mov|webm|mkv|ts|avi|3gp|mts|m2ts)$/i, SOUND = /\.(mp3|wav|m4a|aac|flac|ogg|opus|weba|aif?f)$/i;
export const kindOf = f => (/^image\//.test(f.type) || PHOTO.test(f.name) ? "photo" : /^video\//.test(f.type) || FILM.test(f.name) ? "video" : /^audio\//.test(f.type) || SOUND.test(f.name) ? "sound" : null);
const quiet = p => p.catch(() => null);

/** The sound of a film where the browser has no AudioDecoder (Safari before 26): AAC packets get a small header each and go through decodeAudioData. */
class OldEar {
  static async of(track) {
    if (window.AudioDecoder || (await quiet(track.getCodec())) !== "aac") return null; const d = (await quiet(track.getDecoderConfig()))?.description; if (!d) return null; const b = d.buffer ? new Uint8Array(d.buffer, d.byteOffset, d.byteLength) : new Uint8Array(d), type = b[0] >> 3, rate = ((b[0] & 7) << 1) | (b[1] >> 7), sides = (b[1] >> 3) & 15; if (type !== 2 || rate > 12 || !sides) return null;
    const e = new OldEar(); e.sink = new EncodedPacketSink(track); e.rate = rate; e.sides = sides; e.hz = await track.getSampleRate(); return e;
  }
  async *buffers(from, to) {
    let p = (await quiet(this.sink.getPacket(from - 3072 / this.hz))) || (await this.sink.getFirstPacket()); const l = p ? [p, p, p] : [], start = p ? p.timestamp - 3072 / this.hz : 0; for (; p && p.timestamp < to; p = await this.sink.getNextPacket(p)) l.push(p); if (l.length < 4) return; const size = l.reduce((n, x) => n + x.data.byteLength + 7, 0); // the first packet three times more: the decoder needs a run-up
    const all = new Uint8Array(size), { rate, sides } = this; let at = 0; for (const { data } of l) { const n = data.byteLength + 7; all.set([0xFF, 0xF1, 0x40 | (rate << 2) | (sides >> 2), ((sides & 3) << 6) | (n >> 11), (n >> 3) & 255, ((n & 7) << 5) | 31, 0xFC], at); all.set(data, at + 7); at += n; }
    const buffer = await new OfflineAudioContext(2, 1, this.hz).decodeAudioData(all.buffer); const gone = l.length * 1024 - buffer.length; yield { buffer, timestamp: start + (gone > 0 && gone < 3072 ? gone : 0) / this.hz }; // Apple's decoder leaves out its first 2112 numbers
  }
}

/** One file with everything that is needed to read it. */
class Asset {
  constructor(m, blob, song) { this.m = m; this.id = m.id; this.blob = blob; this.song = song || null; this.kind = m.kind; this.turn = 0; this.pieces = new Map(); this.open = this.load(); this.open.catch(() => {}); }
  async load() {
    if (this.song) { const { root, parts } = this.song; await root.open; this.root = root; let at = 0; this.parts = parts.map(([a, z]) => { const p = { a: Math.round(a * RATE), at, n: Math.round((z - a) * RATE) }; at += p.n; return p; }); this.length = at / RATE; return this; }
    if (this.kind === "photo") { const i = await createImageBitmap(this.blob, { imageOrientation: "from-image" }).catch(() => this.drawn()); if (!i) throw new Trouble("이 사진 형식은 이 브라우저에서 열 수 없습니다. JPG나 PNG로 바꿔 주세요."); this.width = i.width; this.height = i.height; const k = (Math.min(screen.width, screen.height) < 600 ? 2560 : 4096) / Math.max(i.width, i.height); /* a phone has less memory */ this.image = k < 1 ? await createImageBitmap(i, { resizeWidth: Math.round(i.width * k), resizeHeight: Math.round(i.height * k), resizeQuality: "high" }) : i; return this; }
    this.input = new Input({ formats: ALL_FORMATS, source: new BlobSource(this.blob, { maxCacheSize: 24 * 1024 * 1024 }) }); let ok = await this.input.canRead().catch(() => false);
    if (ok) {
      const v = this.kind === "video" ? await quiet(this.input.getPrimaryVideoTrack()) : null, a = await quiet(this.input.getPrimaryAudioTrack()); if (this.kind === "video" && !v && !a) throw new Trouble("영상이나 소리가 들어 있지 않은 파일입니다.");
      if (v) { this.codec = await quiet(v.getCodec()); if (!(await v.canDecode().catch(() => false))) throw new Trouble(this.codec === "hevc" ? "이 브라우저는 HEVC(H.265) 영상을 열지 못합니다. 아이폰은 설정 → 카메라 → 포맷에서 ‘높은 호환성’으로 찍거나, H.264 MP4로 바꿔 주세요." : `이 브라우저가 열 수 없는 영상 형식입니다${this.codec ? " (" + this.codec + ")" : ""}. H.264 MP4로 바꿔 주세요.`); this.video = v; this.turn = Math.round((await v.getRotation()) / 90) % 4; this.width = await v.getDisplayWidth(); this.height = await v.getDisplayHeight(); this.first = (await quiet(v.getFirstTimestamp())) || 0; }
      if (a) { if (await a.canDecode().catch(() => false)) this.audio = a; else if ((this.sink = await quiet(OldEar.of(a)))) this.audio = a; if (this.audio) this.hz = await a.getSampleRate(); else this.deaf = !!v; } this.length = (await quiet(this.input.computeDuration())) || 0; if (this.kind === "video" && !v) this.kind = "sound";
    }
    if (!ok || (this.kind === "sound" && !this.audio)) { if (this.blob.size > 300e6) throw new Trouble("이 브라우저가 열 수 없는 파일입니다."); const c = new OfflineAudioContext(2, 1, RATE); try { this.whole = await c.decodeAudioData(await this.blob.arrayBuffer()); } catch { throw new Trouble("이 브라우저가 열 수 없는 파일입니다."); } this.kind = "sound"; this.length = this.whole.duration; }
    return this;
  }
  drawn() { return new Promise(ok => { const u = URL.createObjectURL(this.blob), i = new Image(); i.onload = () => { const w = i.naturalWidth || 1024, h = i.naturalHeight || 1024, c = document.createElement("canvas"); c.width = w; c.height = h; c.getContext("2d").drawImage(i, 0, 0, w, h); URL.revokeObjectURL(u); ok(createImageBitmap(c)); }; i.onerror = () => { URL.revokeObjectURL(u); ok(null); }; i.src = u; }); }
  get hasSound() { return !!(this.audio || this.whole || this.root); }
  async rate() { if (!this.video) return 0; const s = await quiet(this.video.computePacketStats(120)); return s ? Math.round(s.averagePacketRate * 100) / 100 : 30; }

  // ---- sound as numbers: two sides, 48,000 a second, in pieces of two seconds
  piece(i) {
    let p = this.pieces.get(i); if (p) { p.used = performance.now(); return p.v; } p = { used: performance.now() }; p.v = this.make(i).then(d => (p.d = d), () => (p.d = [new Float32Array(PIECE), new Float32Array(PIECE)])); this.pieces.set(i, p);
    if (this.pieces.size > 24) { const old = [...this.pieces].filter(x => x[1].d).sort((a, b) => a[1].used - b[1].used).slice(0, 6); old.forEach(x => this.pieces.delete(x[0])); } return p.v;
  }
  ready(i) { const p = this.pieces.get(i); if (p?.d) { p.used = performance.now(); return p.d; } return null; }
  async make(i) {
    const L = new Float32Array(PIECE), R = new Float32Array(PIECE), a = (i * PIECE) / RATE, b = a + PIECE / RATE; if (i < 0) return [L, R]; if (this.root) return this.joined(i * PIECE, L, R); let hz, l, r, base;
    if (this.whole) { hz = this.whole.sampleRate; l = this.whole.getChannelData(0); r = this.whole.numberOfChannels > 1 ? this.whole.getChannelData(1) : l; base = 0; }
    else if (this.audio) {
      hz = this.hz; const from = Math.max(0, a - 0.02), n = Math.ceil((b - from + 0.04) * hz); l = new Float32Array(n); r = new Float32Array(n); base = from; this.sink = this.sink || new AudioBufferSink(this.audio);
      for await (const { buffer: q, timestamp } of this.sink.buffers(from, b + 0.02)) { const at = Math.round((timestamp - from) * hz), c = q.numberOfChannels, x = q.getChannelData(0), y = c > 1 ? q.getChannelData(1) : x, lo = Math.max(0, -at), hi = Math.min(x.length, n - at); if (hi <= lo) continue; if (c >= 6) { const m = q.getChannelData(2), s = q.getChannelData(4), z = q.getChannelData(5); for (let k = lo; k < hi; k++) { l[at + k] = 0.6 * x[k] + 0.5 * m[k] + 0.35 * s[k]; r[at + k] = 0.6 * y[k] + 0.5 * m[k] + 0.35 * z[k]; } } else { l.set(x.subarray(lo, hi), at + lo); r.set(y.subarray(lo, hi), at + lo); } }
    } else return [L, R];
    if (hz === RATE) { const s = Math.round((a - base) * hz); L.set(l.subarray(s, s + PIECE)); R.set(r.subarray(s, s + PIECE)); } else { const k = hz / RATE, s = (a - base) * hz, end = l.length - 2; for (let j = 0; j < PIECE; j++) { const x = s + j * k, q = Math.floor(x), f = x - q; if (q < 1 || q >= end) { if (q >= 0 && q < l.length) { L[j] = l[q]; R[j] = r[q]; } continue; } for (const [o, d] of [[L, l], [R, r]]) { const p0 = d[q - 1], p1 = d[q], p2 = d[q + 1], p3 = d[q + 2]; o[j] = p1 + 0.5 * f * (p2 - p0 + f * (2 * p0 - 5 * p1 + 4 * p2 - p3 + f * (3 * (p1 - p2) + p3 - p0))); } } }
    return [L, R];
  }
  /** Music that was given another length: its parts one after the other. At a joint both sides are heard for a thirtieth of a second. */
  async joined(from, L, R) {
    const X = 800, l = this.parts, n = L.length; for (let k = 0; k < l.length; k++) {
      const p = l[k], a = Math.max(from, p.at - (k ? X : 0)), z = Math.min(from + n, p.at + p.n + (k + 1 < l.length ? X : 0)), m = z - a; if (m <= 0) continue; const x = new Float32Array(m), y = new Float32Array(m), s = p.a + a - p.at; if (s + m <= 0) continue; await this.root.pcm(Math.max(0, s), m - Math.max(0, -s), x, y, Math.max(0, -s));
      for (let i = 0; i < m; i++) { const t = a + i, u = k ? (t - p.at + X) / (2 * X) : 1, v = k + 1 < l.length ? (p.at + p.n + X - t) / (2 * X) : 1, g = (u < 1 ? Math.sin(u * 1.5707963) : 1) * (v < 1 ? Math.sin(v * 1.5707963) : 1); L[t - from] += x[i] * g; R[t - from] += y[i] * g; }
    } return [L, R];
  }
  /** Copies `n` numbers from place `at` into L and R. Waits for what is not there yet. */
  async pcm(at, n, L, R, off = 0) { const a = Math.floor(at / PIECE), b = Math.floor((at + n - 1) / PIECE); for (let i = a; i <= b; i++) { const d = this.ready(i) || (await this.piece(i)), s = i * PIECE, lo = Math.max(at, s), hi = Math.min(at + n, s + PIECE); L.set(d[0].subarray(lo - s, hi - s), off + lo - at); R.set(d[1].subarray(lo - s, hi - s), off + lo - at); } }
  close() { this.pieces.clear(); this.input?.dispose?.(); this.image?.close?.(); }
}

/** All files that are open, and the queue that makes small pictures and waves of them. */
export class Library extends EventTarget {
  constructor(base, ver, music) { super(); this.base = base; this.music = music || ""; this.songs = new Map(); this.ver = ver ? "?v=" + ver : ""; this.map = new Map(); this.jobs = []; this.looks = new Map(); this.waves = new Map(); this.lost = new Set(); }
  get(id) { return this.map.get(id); }
  /** Opens a file of a project: from memory, from this browser, or from the things that come with the program. */
  async ensure(m) {
    if (!m || m.kind === "table") return null; let a = this.map.get(m.id); if (a) return a.open.catch(() => null); let blob = null;
    if (m.path.startsWith("cut:music/")) { const { planOf } = await import("@cut/music"), plan = planOf(m.path), root = plan && (await this.song(plan.id)); if (root) { a = this.map.get(m.id); if (a) return a.open.catch(() => null); a = new Asset(m, null, { root, parts: plan.parts }); this.map.set(m.id, a); this.lost.delete(m.id); const r = await a.open.catch(() => null); this.tell("open"); return r; } }
    else if (m.path.startsWith("cut:place/")) blob = await import("@cut/place").then(x => { x.setPlaces(this.places); return x.pictureOf(m); }).catch(() => null);
    else if (m.path.startsWith("cut:photo/")) blob = await import("@cut/back").then(x => fetch(x.photoUrl(this.photos, m.path.slice(10)))).then(r => (r.ok ? r.blob() : null)).catch(() => null);
    else if (m.path.startsWith("cut:")) { const s = m.path.slice(4), u = s.startsWith("sticker/") ? "stickers/" + s.slice(8) + ".webp" : "sounds/" + (await import("@cut/data")).SOUNDS[s]?.[0]; blob = await fetch(this.base + u + this.ver).then(r => (r.ok ? r.blob() : null)).catch(() => null); } else blob = (await store.get("files", m.id).catch(() => null))?.blob || null;
    a = this.map.get(m.id); if (a) return a.open.catch(() => null); if (!blob) { if (!this.lost.has(m.id)) { this.lost.add(m.id); this.tell("lost"); } return null; } a = new Asset(m, blob); this.map.set(m.id, a); this.lost.delete(m.id); const r = await a.open.catch(() => null); this.tell("open"); return r;
  }
  /** A piece of the music that comes with the program. All lengths of it are made out of one file. */
  song(id) { let s = this.songs.get(id); if (!s) { s = fetch(this.music + id + ".m4a").then(r => (r.ok ? r.blob() : null)).then(async b => { if (!b) return null; const a = new Asset({ id: "song " + id, kind: "sound" }, b); await a.open; return a; }).catch(() => null).then(a => { if (!a) this.songs.delete(id); return a; }); this.songs.set(id, s); } return s; }
  /** Takes a new file. Gives the entry for the project; the copy for the next time is written behind. */
  async add(file, id = uid()) {
    const kind = kindOf(file); if (!kind) throw new Trouble("영상, 사진, 소리 파일만 넣을 수 있습니다."); const m = { id, kind, name: file.name.replace(/\.[^.]+$/, ""), path: "web:" + file.name, width: 0, height: 0, length: 0, rate: 0, sound: false, bytes: file.size, made: false }, a = new Asset(m, file); await a.open; Object.assign(m, { kind: a.kind, width: a.width || 0, height: a.height || 0, length: a.length || 0, sound: a.hasSound, rate: await a.rate() }); if (m.kind !== "photo" && !(m.length > 0.03)) throw new Trouble("길이를 알 수 없는 파일입니다."); this.map.set(id, a); this.lost.delete(id); this.keep(m, file); return m;
  }
  keep(m, file) { this.saving = (this.saving || Promise.resolve()).then(() => store.put("files", m.id, { id: m.id, name: file.name || m.name, kind: m.kind, bytes: file.size, at: Date.now(), blob: file })).catch(() => { this.tell("full"); }); if (!this.asked) { this.asked = true; navigator.storage?.persist?.().catch(() => {}); } return this.saving; }
  /** Puts a file back in its place when a project is opened somewhere else. */
  async relink(m, file) { const old = this.map.get(m.id); if (old) { old.close(); this.map.delete(m.id); } const a = new Asset({ ...m }, file); await a.open; if ((a.kind === "photo") !== (m.kind === "photo")) throw new Trouble("다른 종류의 파일입니다."); if (m.kind !== "photo" && a.length < m.length - 0.5) throw new Trouble("처음에 쓴 영상보다 짧은 파일입니다."); this.map.set(m.id, a); this.lost.delete(m.id); this.keep(m, file); this.looks.delete(m.id); this.waves.delete(m.id); this.tell("open"); return a; }
  forget(id) { this.map.get(id)?.close(); this.map.delete(id); this.looks.delete(id); this.waves.delete(id); for (const s of ["files", "looks", "waves"]) store.del(s, id).catch(() => {}); store.del("waves", "move|" + id).catch(() => {}); }
  tell(n, d) { this.dispatchEvent(new CustomEvent(n, { detail: d })); }
  job(f, first) { return new Promise((ok, no) => { this.jobs[first ? "unshift" : "push"]({ f, ok, no }); this.work(); }); }
  async work() { if (this.busy) return; this.busy = true; while (this.jobs.length) { while (this.calm) await new Promise(r => setTimeout(r, 200)); const j = this.jobs.shift(); try { j.ok(await j.f()); } catch (e) { j.no(e); } await new Promise(r => setTimeout(r, 0)); } this.busy = false; }

  /** Small pictures along a film: {step, list, w, h}. They come one after the other; "looks" tells about new ones. */
  strip(m) {
    let s = this.looks.get(m.id); if (s) return s; const H = 72, long = m.kind === "photo" ? 0 : m.length, n = m.kind === "photo" ? 1 : Math.max(1, Math.min(160, Math.ceil(long / Math.max(0.5, long / 160)))), k = Math.max(0.3, Math.min(3, m.width / Math.max(1, m.height))); s = { n, step: long / n, w: Math.round(H * k), h: H, list: new Array(n).fill(null) }; this.looks.set(m.id, s);
    this.job(async () => {
      const a = await this.ensure(m); if (!a) { this.looks.delete(m.id); return; } const cv = () => { const c = document.createElement("canvas"); c.width = s.w; c.height = s.h; return c; }; if (a.kind === "photo") { const c = cv(); const g = c.getContext("2d"); g.imageSmoothingQuality = "high"; g.drawImage(a.image, 0, 0, s.w, s.h); s.list[0] = c; this.tell("looks", m.id); return; }
      if (!a.video) return; const old = await store.get("looks", m.id).catch(() => null); if (old && old.n === n) { const i = await createImageBitmap(old.blob); for (let q = 0; q < n; q++) { const c = cv(); c.getContext("2d").drawImage(i, (q % 16) * s.w, Math.floor(q / 16) * s.h, s.w, s.h, 0, 0, s.w, s.h); s.list[q] = c; } this.tell("looks", m.id); return; }
      const sink = new CanvasSink(a.video, { width: s.w, height: s.h, fit: "fill", poolSize: 1 }), order = [0]; for (let d = 1 << Math.ceil(Math.log2(n)); d >= 1; d >>= 1) for (let i = 0; i < n; i += d) if (!order.includes(i)) order.push(i); let told = 0;
      for (const chunk of n > 24 ? [order.slice(0, 16).sort((x, y) => x - y), order.slice(16).sort((x, y) => x - y)] : [order.sort((x, y) => x - y)]) { let i = 0; for await (const w of sink.canvasesAtTimestamps(chunk.map(q => Math.min(long - 0.05, (q + 0.3) * s.step)))) { while (this.calm) await new Promise(r => setTimeout(r, 200)); if (w) { const c = cv(); c.getContext("2d").drawImage(w.canvas, 0, 0, s.w, s.h); s.list[chunk[i]] = c; } i++; if (performance.now() - told > 250) { told = performance.now(); this.tell("looks", m.id); } } }
      this.tell("looks", m.id); const c = document.createElement("canvas"); c.width = s.w * Math.min(16, n); c.height = s.h * Math.ceil(n / 16); const g = c.getContext("2d"); s.list.forEach((x, q) => x && g.drawImage(x, (q % 16) * s.w, Math.floor(q / 16) * s.h)); c.toBlob(b => b && store.put("looks", m.id, { n, blob: b }).catch(() => {}), "image/jpeg", 0.75);
    }).catch(() => { this.looks.delete(m.id); }); return s;
  }
  /** How loud a file is over time, 50 numbers a second, 0 to 255. */
  wave(m) {
    let w = this.waves.get(m.id); if (w) return w; w = { list: new Uint8Array(Math.ceil((m.length || 0) * 50) + 1), done: false }; this.waves.set(m.id, w); if (!m.sound) return w;
    this.job(async () => {
      const a = await this.ensure(m); if (!a || !a.hasSound) { this.waves.delete(m.id); return; } const old = await store.get("waves", m.id).catch(() => null); if (old && old.length === w.list.length) { w.list = old; w.done = true; this.tell("waves", m.id); return; }
      const n = Math.ceil((m.length * RATE) / PIECE); let told = 0; for (let i = 0; i < n; i++) { while (this.calm) await new Promise(r => setTimeout(r, 200)); const d = a.ready(i) || (await a.make(i)); for (let q = 0; q < PIECE / 960; q++) { let top = 0; for (let k = q * 960; k < q * 960 + 960; k += 3) { const v = Math.abs(d[0][k]); if (v > top) top = v; const z = Math.abs(d[1][k]); if (z > top) top = z; } const at = i * (PIECE / 960) + q; if (at < w.list.length) w.list[at] = Math.min(255, Math.round(Math.sqrt(top) * 255)); } if (performance.now() - told > 300) { told = performance.now(); this.tell("waves", m.id); await new Promise(r => setTimeout(r, 0)); } }
      w.done = true; this.tell("waves", m.id); store.put("waves", m.id, w.list).catch(() => {});
    }).catch(() => { this.waves.delete(m.id); }); return w;
  }
  async room() { const e = await navigator.storage?.estimate?.().catch(() => null); return e ? { used: e.usage || 0, all: e.quota || 0 } : null; }
}

/** The frames of one clip, in order. While a film plays they come from a small queue; for a still or an export the exact one is waited for. */
export class Reader {
  constructor(asset, painter) { this.a = asset; this.p = painter; this.sink = new VideoSampleSink(asset.video); this.q = []; this.gen = null; this.last = -1; this.goal = -1; this.waits = []; this.tex = null; this.ts = -1; this.off = 0; this.used = performance.now(); }
  restart(t) { this.stop(); const it = this.sink.samples(Math.max(this.off, t)); this.gen = { it, done: false, from: t }; this.last = -1; this.ts = -1; }
  stop() { const g = this.gen; this.gen = null; this.q.forEach(s => s.close()); this.q = []; if (g) { g.done = true; Promise.resolve(g.it.return?.()).catch(() => {}); } }
  async fill() {
    const g = this.gen; if (!g || g.busy || g.done) return; g.busy = true;
    try { while (g === this.gen && !g.done && (this.q.length < 4 || this.last <= this.goal)) { const r = await g.it.next(); if (g !== this.gen) { r.value?.close(); break; } if (r.done) g.done = true; else { this.last = r.value.timestamp; if (this.q.length && this.last <= this.goal) { this.q.forEach(s => s.close()); this.q = []; } this.q.push(r.value); } this.wake(); } } catch (e) { g.done = true; g.bad = e; } g.busy = false; this.wake();
  }
  wake() { const l = this.waits; this.waits = []; l.forEach(f => f()); }
  /** Puts the frame of this moment on the graphics chip, if it is there. */
  take(t) {
    let s = null; while (this.q.length && this.q[0].timestamp <= t + 0.0005) { s?.close(); s = this.q.shift(); } if (!s && this.ts < 0 && this.q.length) s = this.q.shift(); if (!s) return;
    const f = s.toVideoFrame(); try { this.onframe?.(f, this, s.timestamp); this.tex = this.p.upload(f, f.displayWidth, f.displayHeight, this.tex); this.ts = s.timestamp; this.tex.turn = this.a.turn; this.tex.ts = this.ts; this.tex.mask = this.mask || null; } finally { f.close(); s.close(); }
  }
  /** For a running film: takes what is there and keeps the queue full. */
  want(t) { this.used = performance.now(); t = Math.min(t + this.off, this.off + (this.a.length || 1e9)); if (!this.gen || (this.ts >= 0 && t < this.ts - 0.02) || (this.last >= 0 && t > this.last + 1.5 && !this.gen.done) || (this.gen.from > t + 0.1)) this.restart(t); this.goal = t; this.take(t); this.fill(); return this.tex; }
  /** For a still picture: the exact frame. */
  async exact(t) {
    this.used = performance.now(); t = t + this.off; if (!this.gen || (this.ts >= 0 && t < this.ts - 0.0005) || (this.ts < 0 && this.gen.from > t) || (Math.max(this.last, this.ts, this.gen.from) < t - 2 && !this.gen.done)) this.restart(t); let g = this.gen, stuck = 0; this.goal = t;
    while (g === this.gen && !g.done && this.last <= t + 0.0005) {
      let id; const w = new Promise(r => { this.waits.push(() => r(true)); id = setTimeout(r, 30000, false); }); this.fill(); const came = await w; clearTimeout(id);
      if (!came && g === this.gen && !g.done) { if (++stuck > 1) throw new Trouble("영상 파일을 읽다가 멈췄습니다. 다른 프로그램이나 탭을 닫고 다시 해 주세요."); this.restart(t); g = this.gen; } // a decoder that says nothing for half a minute gets one more try
    } if (g === this.gen) { this.take(t); this.fill(); } return this.tex;
  }
  close() { this.stop(); this.p.drop(this.tex); this.p.drop(this.mask); this.tex = null; this.mask = null; }
}
export { STICKERS };
