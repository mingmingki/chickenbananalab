// Turns a text into a voice, beside the page. The model is Supertonic 3 (Supertone, Open RAIL-M), made smaller by tools/cut_voice_pack.py;
// it comes from our own server once and stays in this browser. The ONNX runtime (MIT) comes from jsDelivr. Every file must be exactly the one we know.
const PACK = "s3-dcd23ea462", ORT = "https://cdn.jsdelivr.net/npm/onnxruntime-web@1.31.1/dist/";
const FILES = [
  ["front.bin", 648192, "fa47ee255b366d978fdceea38e631589b4d2464301e941ec34c5bef1d930204c"],
  ["duration_predictor.onnx", 1305158, "6a1ace5d525a9dfe7f7a6273b591797c5d6a15c8a9adef212a13c584da99e125"],
  ["text_encoder.onnx", 10707326, "83ab35671d90b793c15428e6273141736809f2aa37412b7562f940f990557769"],
  ["vector_estimator.onnx", 75422185, "1023d917bb01b7fbd4024e36ef48b16bfc02e8cbae7f94f6536fc037befdfc2e"],
  ["vocoder.onnx", 29387767, "ea85aa7fb6753b4b783cc98dd0fd8223b2b9eda29656c6a6388669fc7326e9ff"],
];
const KIT = {
  gpu: [["ort.webgpu.min.mjs", "329cd956772397a1aedd668e911195d39afefb182f6fc14aafa4f08ac8d8f379"], ["ort-wasm-simd-threaded.asyncify.mjs", "59cf781530e1a16df2a291d78798e3ec1152467edaec402d6f9599d85047c302"], ["ort-wasm-simd-threaded.asyncify.wasm", "ca319e9539cd0f1e291cf56074760121eaf39650f5dbf84b6e52c07f4b2944ec"]],
  cpu: [["ort.wasm.min.mjs", "c21d9c326d453a4a61398270c804d5979e118540597cb0c07f7b3d64e6098234"], ["ort-wasm-simd-threaded.mjs", "30ed0b5cd1182ede931fea448afb567d4dc705ec957af09f108a2be5f770dac3"], ["ort-wasm-simd-threaded.wasm", "4b884c203b0fa48d057be3332c65513ff85aa3c5bddd6946acc0fab7ecda001d"]],
};
const RATE = 44100, HOP = 512 * 6, DEEP = 24 * 6, VOICES = ["F1", "F2", "F3", "F4", "F5", "M1", "M2", "M3", "M4", "M5"], TTL = 50 * 256, DP = 8 * 16, MB = b => Math.round(b / 1e6);
const sum = async b => [...new Uint8Array(await crypto.subtle.digest("SHA-256", b))].map(x => x.toString(16).padStart(2, "0")).join("");

// ---- files
const shelf = () => caches.open("cut-voice").catch(() => null);
/** One file: from this browser, or from the net. When the line breaks or falls silent, it goes on where it stopped. */
async function bring(url, know, size, on) {
  const box = await shelf(), had = await box?.match(url).catch(() => null); if (had) { const b = await had.arrayBuffer(); if (!size || b.byteLength === size) { on?.(b.byteLength); return b; } await box.delete(url).catch(() => {}); }
  let got = 0, parts = [], last = null; for (let tries = 0; tries < 5; tries++) {
    const stop = new AbortController(); let watch = 0; const alive = () => { clearTimeout(watch); watch = setTimeout(() => stop.abort(new Error("network: silent")), 25000); };
    try { alive(); const r = await fetch(url, { signal: stop.signal, ...(got && { headers: { Range: `bytes=${got}-` } }) }); if (!r.ok) throw new Error("network " + r.status); if (got && r.status !== 206) { got = 0; parts = []; } for (const it = r.body.getReader(); ;) { const { done, value } = await it.read(); if (done) break; parts.push(value); got += value.length; alive(); on?.(got); } if (size && got < size) throw new Error("network: short"); last = null; break; }
    catch (e) { last = e; if (!size && got) { got = 0; parts = []; } await new Promise(r => setTimeout(r, 700 * (tries + 1))); } finally { clearTimeout(watch); }
  }
  if (last) throw last; const b = await new Blob(parts).arrayBuffer(); parts = null; if ((await sum(b)) !== know) throw new Error("network: unknown file"); await box?.put(url, new Response(b.slice(0), { headers: { "Content-Type": "application/octet-stream" } })).catch(() => {}); return b;
}
async function tools(kind) {
  const [main, glue, wasm] = await Promise.all(KIT[kind].map(([n, know]) => bring(ORT + n, know))), link = b => URL.createObjectURL(new Blob([b], { type: "text/javascript" })), u = link(main); let ort; try { ort = await import(u); } finally { URL.revokeObjectURL(u); }
  ort.env.wasm.wasmBinary = wasm; ort.env.wasm.wasmPaths = { mjs: link(glue) }; ort.env.wasm.numThreads = 1; ort.env.logLevel = "error"; return ort;
}

// ---- the model
let ort = null, S = null, table = null, voices = null, steps = 8;
const F = (d, s) => new ort.Tensor("float32", d, s);
async function load({ load: from, gpu }) {
  const all = FILES.reduce((n, f) => n + f[1], 0), at = FILES.map(() => 0); let told = 0; const tell = (i, v) => { at[i] = v; const t = performance.now(), a = at.reduce((n, x) => n + x, 0); if (t - told < 120 && a < all) return; told = t; postMessage({ part: a / all, text: `처음 한 번만 내려받습니다 · ${MB(a)} / ${MB(all)} MB` }); };
  const files = {}, base = `${from}${PACK}/`; for (let i = 0; i < FILES.length; i++) { const [n, size, know] = FILES[i]; files[n] = await bring(base + n, know, size, v => tell(i, v)); }
  table = new Int16Array(files["front.bin"].slice(0, 131072)); const f = new Float32Array(files["front.bin"].slice(131072)); voices = Object.fromEntries(VOICES.map((v, i) => [v, [f.slice(i * (TTL + DP), i * (TTL + DP) + TTL), f.slice(i * (TTL + DP) + TTL, (i + 1) * (TTL + DP))]]));
  clean(base); postMessage({ part: 1, text: "목소리를 준비하는 중" }); const open = async (kind, far) => { ort = await tools(kind); S = {}; for (const n of ["duration_predictor", "text_encoder", "vector_estimator", "vocoder"]) S[n] = await ort.InferenceSession.create(new Uint8Array(files[n + ".onnx"]), { executionProviders: [far && n[0] === "v" ? "webgpu" : "wasm"], graphOptimizationLevel: "all" }); };
  if (gpu) try { await open("gpu", true); steps = 12; const { wav } = await speak({ text: "안녕하세요.", lang: "ko", voice: "F1", speed: 1, seed: 1 }, 2); let top = 0; for (const v of wav) { if (!Number.isFinite(v)) throw new Error("webgpu: no number"); if (Math.abs(v) > top) top = Math.abs(v); } if (top < 0.005 || top > 4) throw new Error("webgpu: no sound " + top); postMessage({ ready: "gpu" }); return; } catch (e) { console.warn("webgpu", e); if (/network|fetch|Load failed/i.test(String(e))) throw e; for (const s of Object.values(S || {})) await s.release().catch(() => {}); S = null; }
  await open("cpu", false); steps = 8; postMessage({ ready: "cpu" });
}
/** Files of an older pack are thrown away. */
async function clean(base) { const box = await shelf(); for (const r of (await box?.keys().catch(() => [])) || []) if (r.url.includes("/cut-voice/") ? !r.url.includes(`/${PACK}/`) : !r.url.startsWith(ORT)) box.delete(r).catch(() => {}); }
/** The letters as the model knows them. */
function letters(text, lang) {
  let t = text.normalize("NFKD").replace(/\p{Extended_Pictographic}|[\u{1F1E6}-\u{1F1FF}\u{FE0F}\u{200D}\u{20E3}]/gu, "").replace(/[–‑—−]/g, "-").replace(/[“”«»„]/g, '"').replace(/[‘’´`]/g, "'").replace(/[_[\]|/#→←{}<>^=~]/g, " ").replace(/[♥☆★♡©®™\\]/g, "").replace(/@/g, lang === "ko" ? " 골뱅이 ".normalize("NFKD") : " at ").replace(/\s+([,.!?;:'])/g, "$1").replace(/""+/g, '"').replace(/\s+/g, " ").trim(); if (!/[.!?;:,'")\]}…。」』】〉》]$/.test(t)) t += "."; t = `<${lang}>${t}</${lang}>`;
  const l = []; for (let i = 0; i < t.length; i++) l.push(BigInt(table[t.charCodeAt(i)])); return new ort.Tensor("int64", BigInt64Array.from(l), [1, l.length]);
}
/** The same seed gives the same reading. */
function noise(n, seed) { let a = (seed * 2654435761 + 1) >>> 0; const r = () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }, o = new Float32Array(n); for (let i = 0; i < n; i += 2) { const m = Math.sqrt(-2 * Math.log(1 - r())), w = 2 * Math.PI * r(); o[i] = m * Math.cos(w); if (i + 1 < n) o[i + 1] = m * Math.sin(w); } return o; }
/** `room`: how many seconds there are. The voice hurries (at most half as fast again) when it needs more. */
async function speak({ text, lang, voice, speed, seed, room }, few) {
  const ids = letters(text, lang), n = ids.dims[1], mask = F(new Float32Array(n).fill(1), [1, 1, n]), [a, b] = voices[voice], ttl = F(a, [1, 50, 256]), dp = F(b, [1, 8, 16]);
  const long = (await S.duration_predictor.run({ text_ids: ids, style_dp: dp, text_mask: mask })).duration.data[0]; let k = 1.05 * speed; if (room && long / k > room) k = Math.min(k * 1.5, long / room); const seconds = Math.min(40, Math.max(0.25, long / k)), size = Math.floor(seconds * RATE), L = Math.ceil(size / HOP), emb = (await S.text_encoder.run({ text_ids: ids, style_ttl: ttl, text_mask: mask })).text_emb, lm = F(new Float32Array(L).fill(1), [1, 1, L]), all = few || steps; let x = F(noise(DEEP * L, seed), [1, DEEP, L]);
  for (let i = 0; i < all; i++) { x = (await S.vector_estimator.run({ noisy_latent: x, text_emb: emb, style_ttl: ttl, latent_mask: lm, text_mask: mask, current_step: F(new Float32Array([i]), [1]), total_step: F(new Float32Array([all]), [1]) })).denoised_latent; if (!few) postMessage({ step: (i + 1) / (all + 1) }); }
  return { wav: new Float32Array((await S.vocoder.run({ latent: x })).wav_tts.data.subarray(0, size)), hurry: k / (1.05 * speed) };
}
self.onmessage = async ({ data: d }) => {
  try { if (d.load) await load(d); else if (d.speak) { const r = await speak(d.speak); postMessage(r, [r.wav.buffer]); } }
  catch (e) { console.error(e); postMessage({ bad: String(e?.message || e), net: /network|fetch|Load failed|404|403/i.test(String(e)) }); }
};
