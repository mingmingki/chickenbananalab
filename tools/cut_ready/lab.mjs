import { chromium } from "playwright-core";
import os from "os"; import path from "path"; import fs from "fs";
export async function open(o={}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "cutlab-"));
  const ctx = await chromium.launchPersistentContext(dir, { executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", headless: true, timeout: 180000, viewport: o.viewport || { width: 1440, height: 900 }, deviceScaleFactor: o.dpr || 1, hasTouch: !!o.touch, isMobile: !!o.mobile, acceptDownloads: true, args: [...(o.args||[]), "--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist", "--autoplay-policy=no-user-gesture-required", "--disable-background-networking", "--no-first-run"] });
  const page = ctx.pages()[0] || await ctx.newPage(); page.setDefaultTimeout(o.wait || 180000); page.on("console", m => { if (m.type() !== "debug") console.log("  [" + m.type() + "]", m.text().slice(0, 600)); }); page.on("pageerror", e => console.log("  [pageerror]", String(e.stack || e).slice(0, 900)));
  return { ctx, page, close: async () => { await ctx.close().catch(() => {}); fs.rmSync(dir, { recursive: true, force: true }); } };
}
