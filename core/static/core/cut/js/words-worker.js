// Turns speech into words, beside the page so that nothing gets stuck. The model comes from Hugging Face once and stays in this browser.
// The program that runs the model (@huggingface/transformers 4.4.0, Apache-2.0) comes from jsDelivr; it is only started when it is exactly the file we know.
const FROM = "https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.4.0/dist/transformers.min.js", KNOWN = "18d9d80795bc14f6ff6e31809c83213a3b851d61b59a259ffa4e1de835729f56"; let kit = null;
const tools = () => kit || (kit = (async () => {
  const r = await fetch(FROM); if (!r.ok) throw new Error("network " + r.status); const b = await r.arrayBuffer(), sum = [...new Uint8Array(await crypto.subtle.digest("SHA-256", b))].map(x => x.toString(16).padStart(2, "0")).join(""); if (sum !== KNOWN) throw new Error("network: unknown file");
  const u = URL.createObjectURL(new Blob([b], { type: "text/javascript" })); try { const m = await import(u); m.env.allowLocalModels = false; return m; } finally { URL.revokeObjectURL(u); }
})().catch(e => { kit = null; throw e; }));
const SIZES = {
  quick: { id: "onnx-community/whisper-base_timestamped", gpu: { encoder_model: "fp16", decoder_model_merged: "q4" }, soft: { encoder_model: "fp32", decoder_model_merged: "q4" }, cpu: { encoder_model: "quantized", decoder_model_merged: "quantized" } },
  good: { id: "onnx-community/whisper-small_timestamped", gpu: { encoder_model: "fp16", decoder_model_merged: "q4" }, soft: { encoder_model: "q4", decoder_model_merged: "q4" }, cpu: { encoder_model: "quantized", decoder_model_merged: "quantized" } },
  best: { id: "onnx-community/whisper-large-v3-turbo_timestamped", gpu: { encoder_model: "q4f16", decoder_model_merged: "q4" }, soft: { encoder_model: "q4", decoder_model_merged: "q4" }, cpu: { encoder_model: "quantized", decoder_model_merged: "quantized" } },
};
let run = null;
async function load({ load: size, gpu, f16 }) {
  const m = SIZES[size], files = {}; let told = 0; const progress_callback = p => { if (p.status !== "progress" || !p.total) return; files[p.file] = [p.loaded, p.total]; const t = performance.now(); if (t - told < 120) return; told = t; const l = Object.values(files), a = l.reduce((n, x) => n + x[0], 0), b = l.reduce((n, x) => n + x[1], 0); postMessage({ part: b > 5e6 ? a / b : 0, text: `처음 한 번만 내려받습니다 · ${Math.round(a / 1e6)} / ${Math.round(b / 1e6)} MB` }); };
  const { pipeline } = await tools(), go = (device, dtype) => pipeline("automatic-speech-recognition", m.id, { device, dtype, progress_callback });
  if (gpu) try { run = await go("webgpu", f16 ? m.gpu : m.soft); await run(new Float32Array(16000), { language: "korean", task: "transcribe" }); postMessage({ ready: "gpu" }); return; } catch (e) { console.warn("webgpu", e); if (/fetch|network|Load failed/i.test(String(e))) throw e; run = null; }
  run = await go("wasm", m.cpu); postMessage({ ready: "cpu" });
}
self.onmessage = async ({ data: d }) => {
  try { if (d.load) await load(d); else if (d.hear) { const r = await run(d.hear, { language: d.lang, task: "transcribe", return_timestamps: "word" }); postMessage({ words: (r.chunks || []).map(c => ({ text: c.text, from: c.timestamp[0], to: c.timestamp[1] })) }); } }
  catch (e) { console.error(e); postMessage({ bad: String(e?.message || e), net: /fetch|network|Load failed|404|403/i.test(String(e)) }); }
};
