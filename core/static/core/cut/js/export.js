// Makes the finished film. Every picture is drawn exactly, one after the other; the file is written in this browser.
import { Output, Mp4OutputFormat, BufferTarget, StreamTarget, CanvasSource, AudioBufferSource, canEncodeVideo, canEncodeAudio, WavOutputFormat } from "mediabunny";
import { Painter } from "@cut/gl";
import { Pictures, onScreen } from "@cut/player";
import { Mix } from "@cut/audio";
import { RATE, Trouble } from "@cut/media";
import { filmSize, filmSeconds, places, mediaOf, usedMedia, isOwn } from "@cut/model";
import { loadFonts, loadFont } from "@cut/letters";

export const SIZES = [[720, "720p", "작게 · 빨리"], [1080, "1080p", "선명하게"], [1440, "1440p", "더 선명하게"], [2160, "4K", "가장 크게"]];
/** Numbers a second for the picture. */
export const bitrate = (w, h, fps, much = 1) => Math.round(Math.min(80e6, Math.pow((w * h) / (1920 * 1080), 0.8) * 10e6 * Math.pow(fps / 30, 0.6) * much));
export const canMake = async (p, short, fps) => { const [w, h] = filmSize(p, short); return canEncodeVideo("avc", { width: w, height: h, bitrate: bitrate(w, h, fps) }).catch(() => false); };
export const aac = async () => { if (await canEncodeAudio("aac", { numberOfChannels: 2, sampleRate: RATE, bitrate: 192000 }).catch(() => false)) return true; const { registerAacEncoder } = await import("@mediabunny/aac-encoder"); registerAacEncoder(); return true; };
// Safari writes ordinary 16…235 pictures but marks them as 0…255; other players would then show a pale film. Only the mark is put right.
const rightRange = (_, meta) => { const c = meta?.decoderConfig, s = c?.colorSpace; if (s?.fullRange && /Apple/.test(navigator.vendor)) c.colorSpace = { primaries: s.primaries, transfer: s.transfer, matrix: s.matrix, fullRange: false }; };
const buffer = (L, R) => { const b = new AudioBuffer({ numberOfChannels: 2, length: L.length, sampleRate: RATE }); b.copyToChannel(L, 0); b.copyToChannel(R, 1); return b; };

/** Music, sounds and stickers of the program: what did not arrive before is asked for once more. Gives the ones that are still missing. */
export async function bring(p, lib) { const used = usedMedia(p), l = p.media.filter(m => isOwn(m) && used.has(m.id)); await Promise.all(l.map(m => lib.ensure(m))); return l.filter(m => lib.lost.has(m.id)); }
export const FAR = "음악이나 스티커, 배경 그림을 받지 못했습니다. 인터넷 연결을 확인하고 다시 해 주세요.";

/** o: {short, fps, much, writable, from, to, extra, tables, on(progress 0…1), signal}. Gives a Blob, or nothing when `writable` was given. */
export async function makeFilm(p, lib, o) {
  const [W, H] = filmSize(p, o.short), fps = o.fps || p.rate, a0 = o.from || 0, end = Math.min(filmSeconds(p), o.to || Infinity), long = end - a0; if (!(long > 0)) throw new Trouble("내보낼 내용이 없습니다."); if (!(await canMake(p, o.short, fps))) throw new Trouble(o.short > 1080 ? "이 기기에서는 이 크기로 만들 수 없습니다. 1080p로 해 보세요." : "이 브라우저에서는 영상을 만들 수 없습니다. 크롬이나 엣지 최신 버전에서 열어 주세요.");
  if ((await bring(p, lib)).length && !o.anyway) throw new Trouble(FAR); const lost = p.media.filter(m => lib.lost.has(m.id) && !isOwn(m)); if (lost.length && !o.anyway) throw Object.assign(new Trouble(`파일을 찾을 수 없습니다: ${lost.slice(0, 3).map(m => m.name).join(", ")}`), { lost });
  await loadFont(""); await loadFonts(p); const canvas = document.createElement("canvas"); canvas.width = W; canvas.height = H; const painter = new Painter(canvas, { keep: false, tables: o.tables }), pics = new Pictures(painter, lib); pics.media = id => mediaOf(p, id); if (o.extra) pics.extra = await o.extra(painter, p, o.signal);
  const target = o.writable ? new StreamTarget(o.writable, { chunked: true, chunkSize: 8 << 20 }) : new BufferTarget(), out = new Output({ format: new Mp4OutputFormat({ fastStart: o.writable ? false : "in-memory" }), target }), video = new CanvasSource(canvas, { codec: "avc", bitrate: bitrate(W, H, fps, o.much), keyFrameInterval: 2, latencyMode: "quality", onEncodedPacket: rightRange }), mix = new Mix(p, lib); let audio = null;
  if (!mix.empty) { await aac(); audio = new AudioBufferSource({ codec: "aac", bitrate: 192000 }); } out.addVideoTrack(video, { frameRate: fps }); if (audio) out.addAudioTrack(audio); let ok = false; const calm = lib.calm; lib.calm = true;
  try {
    await out.start(); const n = Math.max(1, Math.round(long * fps)), pl = places(p); let heard = 0; const whole = Math.round(long * RATE); if (audio) mix.seek(a0);
    for (let i = 0; i < n; i++) {
      if (o.signal?.aborted) throw new DOMException("그만둠", "AbortError"); const t = Math.min(a0 + i / fps, end - 1e-4), l = onScreen(p, t, pl); await Promise.all(l.map(([c, at]) => pics.exact(c, at))); painter.frame(p, t, (c, at) => pics.now(c, at), { places: pl, last: true }); const lostGl = painter.gl.isContextLost(); if (lostGl) throw new Trouble("그래픽 메모리가 부족합니다. 다른 탭을 닫거나 더 작은 크기로 해 보세요.");
      await video.add(i / fps, 1 / fps); if (i % 30 === 0) pics.sweep(new Set(l.map(x => x[0].id)), 0);
      while (audio && heard < whole && heard / RATE < i / fps + 0.5) { const z = Math.min(RATE / 2, whole - heard), [L, R] = await mix.next(z); await audio.add(buffer(L, R)); heard += z; } o.on?.((i + 1) / n * 0.98);
    }
    while (audio && heard < whole) { const z = Math.min(RATE / 2, whole - heard), [L, R] = await mix.next(z); await audio.add(buffer(L, R)); heard += z; } await out.finalize(); ok = true; o.on?.(1); return o.writable ? null : new Blob([target.buffer], { type: "video/mp4" });
  } finally { lib.calm = calm; if (!ok) await out.cancel().catch(() => {}); pics.close(); painter.dispose(); }
}
/** Only the sound, as M4A or WAV. */
export async function makeSound(p, lib, o = {}) {
  const long = filmSeconds(p), mix = new Mix(p, lib); if (mix.empty) throw new Trouble("소리가 없습니다."); if ((await bring(p, lib)).length) throw new Trouble(FAR); const wav = o.kind === "wav", target = new BufferTarget(); if (!wav) await aac(); const out = new Output({ format: wav ? new WavOutputFormat() : new Mp4OutputFormat({ fastStart: "in-memory" }), target }), audio = new AudioBufferSource(wav ? { codec: "pcm-s16" } : { codec: "aac", bitrate: 192000 }); out.addAudioTrack(audio); await out.start(); const whole = Math.round(long * RATE); mix.seek(0);
  for (let at = 0; at < whole; ) { if (o.signal?.aborted) { await out.cancel(); throw new DOMException("그만둠", "AbortError"); } const z = Math.min(RATE, whole - at), [L, R] = await mix.next(z); await audio.add(buffer(L, R)); at += z; o.on?.(at / whole); } await out.finalize(); return new Blob([target.buffer], { type: wav ? "audio/wav" : "audio/mp4" });
}
/** One picture in full size. */
export async function makePicture(p, lib, t, o = {}) {
  const [W, H] = filmSize(p, o.short || 1080), canvas = document.createElement("canvas"); canvas.width = W; canvas.height = H; await loadFont(""); await loadFonts(p); const painter = new Painter(canvas, { keep: true, tables: o.tables }), pics = new Pictures(painter, lib); pics.media = id => mediaOf(p, id); if (o.extra) pics.extra = await o.extra(painter, p, o.signal); const pl = places(p);
  try { await Promise.all(onScreen(p, t, pl).map(([c, at]) => pics.exact(c, at))); painter.frame(p, t, (c, at) => pics.now(c, at), { places: pl, last: true }); return await new Promise(r => canvas.toBlob(r, o.type || "image/png", 0.92)); } finally { pics.close(); painter.dispose(); }
}
/** Moving picture for chats: small, few colours, no sound. */
export async function makeGif(p, lib, o = {}) {
  const { Gif } = await import("@cut/gif"), [w, h] = filmSize(p, o.short || 360), fps = o.fps || 12, end = Math.min(filmSeconds(p), (o.from || 0) + (o.long || 15)), a0 = o.from || 0, n = Math.max(1, Math.round((end - a0) * fps)), canvas = document.createElement("canvas"); canvas.width = w; canvas.height = h; await loadFonts(p); const painter = new Painter(canvas, { keep: true, tables: o.tables }), pics = new Pictures(painter, lib); pics.media = id => mediaOf(p, id); if (o.extra) pics.extra = await o.extra(painter, p, o.signal);
  const pl = places(p), flat = document.createElement("canvas"); flat.width = w; flat.height = h; const g = flat.getContext("2d", { willReadFrequently: true }), gif = new Gif(w, h, fps); try { for (let i = 0; i < n; i++) { if (o.signal?.aborted) throw new DOMException("그만둠", "AbortError"); const t = a0 + i / fps; await Promise.all(onScreen(p, t, pl).map(([c, at]) => pics.exact(c, at))); painter.frame(p, t, (c, at) => pics.now(c, at), { places: pl, last: true }); g.drawImage(canvas, 0, 0); gif.add(g.getImageData(0, 0, w, h).data); o.on?.((i + 1) / n); if (i % 5 === 4) await new Promise(r => setTimeout(r, 0)); } return gif.done(); } finally { pics.close(); painter.dispose(); }
}
