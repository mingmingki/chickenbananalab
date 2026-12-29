// Writes the used part of a film from its last picture to its first, sound included. Only a few pictures are in memory at a time.
import { Output, Mp4OutputFormat, BufferTarget, CanvasSource, AudioBufferSource, VideoSampleSink, canEncodeVideo } from "mediabunny";
import { bitrate, aac } from "@cut/export";
import { RATE, Trouble } from "@cut/media";
import { clamp } from "@cut/model";

export const LONGEST = 300;
export async function backwards(a, from, to, on, signal) {
  from = Math.max(0, from); to = Math.min(a.length, to); const long = to - from; if (long > LONGEST) throw new Trouble("거꾸로 돌리기는 한 번에 5분까지 됩니다. 먼저 클립을 나눠 주세요."); if (!a.video || long < 0.1) throw new Trouble("이 영상을 읽을 수 없습니다.");
  const k = Math.min(1, 1920 / Math.max(a.width, a.height)), W = Math.round((a.width * k) / 2) * 2, H = Math.round((a.height * k) / 2) * 2, fps = clamp(Math.round((await a.rate()) || 30), 10, 60), n = Math.max(2, Math.floor(long * fps)), rate = Math.round(bitrate(W, H, fps) * 1.4); if (!(await canEncodeVideo("avc", { width: W, height: H, bitrate: rate }).catch(() => false))) throw new Trouble("이 브라우저에서는 영상을 만들 수 없습니다. 크롬이나 엣지 최신 버전에서 열어 주세요.");
  const cv = document.createElement("canvas"); cv.width = W; cv.height = H; const g = cv.getContext("2d", { alpha: false }), target = new BufferTarget(), out = new Output({ format: new Mp4OutputFormat({ fastStart: "in-memory" }), target }), video = new CanvasSource(cv, { codec: "avc", bitrate: rate, keyFrameInterval: 1 }), sink = new VideoSampleSink(a.video), pool = []; let sound = null; if (a.hasSound) { await aac(); sound = new AudioBufferSource({ codec: "aac", bitrate: 192000 }); } out.addVideoTrack(video, { frameRate: fps }); if (sound) out.addAudioTrack(sound); let ok = false, heard = 0, shown = 0; const all = Math.floor((n / fps) * RATE);
  const speak = async until => { while (sound && heard < all && heard / RATE < until) { const z = Math.min(RATE, all - heard), L = new Float32Array(z), R = new Float32Array(z); await a.pcm(Math.round(to * RATE) - heard - z, z, L, R); L.reverse(); R.reverse(); const b = new AudioBuffer({ numberOfChannels: 2, length: z, sampleRate: RATE }); b.copyToChannel(L, 0); b.copyToChannel(R, 1); await sound.add(b); heard += z; } };
  try {
    await out.start(); const chunk = clamp(Math.floor(120e6 / (W * H * 4)), 4, 30);
    for (let end = n; end > 0; ) {
      if (signal?.aborted) throw new DOMException("그만둠", "AbortError"); const start = Math.max(0, end - chunk), times = Array.from({ length: end - start }, (_, i) => from + (start + i + 0.5) / fps); let i = 0; for await (const s of sink.samplesAtTimestamps(times)) { const c = pool[i] || (pool[i] = new OffscreenCanvas(W, H)), q = c.getContext("2d", { alpha: false }); if (s) { s.draw(q, 0, 0, W, H); s.close(); } i++; }
      for (let j = i - 1; j >= 0; j--) { g.drawImage(pool[j], 0, 0); await video.add(shown / fps, 1 / fps); shown++; } await speak(shown / fps + 1); end = start; on?.((1 - end / n) * 0.98);
    }
    await speak(Infinity); await out.finalize(); ok = true; on?.(1); return new Blob([target.buffer], { type: "video/mp4" });
  } finally { if (!ok) await out.cancel().catch(() => {}); }
}
