// 소개 화면의 움직이는 배경 모음(intro/backs-live.mp4, .webp). node backs-intro.mjs <주소> <intro 폴더>
import { open } from "./lab.mjs"; import fs from "fs"; import { execFileSync as run } from "child_process";
const [url, out] = process.argv.slice(2), b = await open({ viewport: { width: 1200, height: 800 } }), p = b.page; await p.goto(url); await p.waitForFunction(() => window.ready);
const IDS = ["aurora", "rain", "bokeh", "snow", "petals", "firework", "sea", "globe", "sunray"];
const N = 180, names = await p.evaluate(async IDS => { const { Painter } = await import("@cut/gl"), { LIVE, newLive } = await import("@cut/live"), { newClip, newProject } = await import("@cut/model"), W = 540, H = 304, c = Object.assign(document.createElement("canvas"), { width: W, height: H }), g = new Painter(c, { keep: true });
  const o = Object.assign(document.createElement("canvas"), { width: 1600, height: 900 }), x = o.getContext("2d"), l = IDS.map(id => LIVE.find(q => q.id === id)); window.shot = t => { x.fillStyle = "#17171c"; x.fillRect(0, 0, 1600, 900); l.forEach((q, i) => { if (!q) return; g.frame(newProject({ clips: [newClip({ kind: "color", live: newLive(q.id), to: 60 })] }), t + 1.6, () => null); x.drawImage(c, (i % 3) * 536, Math.floor(i / 3) * 302, 528, 297); }); return o.toDataURL("image/jpeg", 0.94); }; return [LIVE.map(q => q.id).join(" "), l.map(q => q?.name)]; }, IDS);
console.log(names);
for (let i = 0; i < N; i++) fs.writeFileSync(`out/bl/${String(i).padStart(3, "0")}.jpg`, Buffer.from((await p.evaluate(t => shot(t), i / 30)).split(",")[1], "base64"));
await b.close();
run("/opt/homebrew/bin/ffmpeg", ["-y", "-v", "error", "-framerate", "30", "-i", "out/bl/%03d.jpg", "-vf", "scale=800:450:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-preset", "slow", "-crf", "25", "-movflags", "+faststart", `${out}/backs-live.mp4`]);
run("/opt/homebrew/bin/cwebp", ["-quiet", "-q", "80", "-resize", "800", "450", "out/bl/000.jpg", "-o", `${out}/backs-live.webp`]); console.log(fs.statSync(`${out}/backs-live.mp4`).size); process.exit(0);
