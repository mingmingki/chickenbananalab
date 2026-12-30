// 움직이는 배경의 작은 그림 두 장(img/live.webp, img/over.webp)을 만든다.
//   node sheets.mjs <열어 볼 편집기 주소> <img 폴더>      예: node sheets.mjs http://127.0.0.1:8953/studio.html ../../core/static/core/cut/img
import { open } from "../cut_ready/lab.mjs"; import fs from "fs"; import path from "path";
const [url, out] = process.argv.slice(2), b = await open({ viewport: { width: 1200, height: 800 } }), p = b.page; await p.goto(url); await p.waitForFunction(() => window.ready);
for (const kind of ["live", "over"]) {
  const u = await p.evaluate(async kind => {
    const { Painter } = await import("@cut/gl"), { LIVE, OVER, newLive, overLive } = await import("@cut/live"), { newClip, newProject } = await import("@cut/model"), W = 288, H = 162, COLS = 8, c = Object.assign(document.createElement("canvas"), { width: W, height: H }), g = new Painter(c, { keep: true });
    const im = new Image(); im.src = "/static/core/cut/img/sample-a.webp"; await im.decode(); const tex = g.upload(im, im.naturalWidth, im.naturalHeight), l = kind === "over" ? LIVE.filter(x => OVER[x.id]) : LIVE, o = Object.assign(document.createElement("canvas"), { width: COLS * W, height: Math.ceil(l.length / COLS) * H }), x = o.getContext("2d");
    const best = { firework: 2.2, news: 2.4, chart: 3, warp: 2, hearts: 3, confetti: 3, stars: 2 }; l.forEach((q, i) => { const t = best[q.id] ?? 2.6; g.frame(newProject(kind === "over" ? { clips: [newClip({ kind: "photo", media: "a", width: tex.w, height: tex.h, to: 60, fill: true })], layers: [{ start: 0, row: 0, clip: Object.assign(newClip({ kind: "color", live: overLive(q.id), blend: "screen", to: 60 })) }] } : { clips: [newClip({ kind: "color", live: newLive(q.id), to: 60 })] }), t, () => tex); x.drawImage(c, (i % COLS) * W, Math.floor(i / COLS) * H); });
    return o.toDataURL("image/webp", 0.82);
  }, kind); const f = path.join(out, kind + ".webp"); fs.writeFileSync(f, Buffer.from(u.split(",")[1], "base64")); console.log(f, fs.statSync(f).size);
}
await b.close(); process.exit(0);
