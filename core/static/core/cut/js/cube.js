// Colour tables of camera makers and colourists (.cube), made into a table of 33 × 33 × 33 for the graphics chip.
import { Trouble } from "@cut/media";
const bad = () => new Trouble("이 색 표(.cube)를 읽을 수 없습니다.");
export function readCube(text) {
  let size = 0, flat = false, low = [0, 0, 0], high = [1, 1, 1]; const v = [];
  for (const line of text.replace(/^﻿/, "").split(/\r?\n/)) {
    const p = line.trim().split(/\s+/); if (!p[0] || p[0][0] === "#") continue; const n = p.slice(1).map(Number).filter(Number.isFinite), k = p[0].toUpperCase();
    if (k === "LUT_3D_SIZE") { size = n[0] | 0; flat = false; if (size < 2 || size > 129) throw bad(); } else if (k === "LUT_1D_SIZE") { size = n[0] | 0; flat = true; if (size < 2 || size > 65536) throw bad(); } else if (k === "DOMAIN_MIN") { if (n.length === 3) low = n; } else if (k === "DOMAIN_MAX") { if (n.length === 3) high = n; } else if (k === "LUT_3D_INPUT_RANGE" || k === "LUT_1D_INPUT_RANGE") { if (n.length === 2) { low = [n[0], n[0], n[0]]; high = [n[1], n[1], n[1]]; } } else if (p.length === 3) { const q = p.map(Number); if (q.every(Number.isFinite)) v.push(q[0], q[1], q[2]); }
  }
  if (!size || v.length !== (flat ? size : size ** 3) * 3 || low.some((l, i) => high[i] - l <= 1e-6)) throw bad(); const S = 33, out = new Uint8Array(S * S * S * 4), place = (x, k) => { const q = Math.min(1, Math.max(0, (x - low[k]) / (high[k] - low[k]))) * (size - 1), i = Math.min(size - 2, Math.floor(q)); return [i, q - i]; }; let o = 0;
  for (let b = 0; b < S; b++) for (let g = 0; g < S; g++) for (let r = 0; r < S; r++) {
    const [x, u] = place(r / 32, 0), [y, w] = place(g / 32, 1), [z, q] = place(b / 32, 2);
    for (let k = 0; k < 3; k++) { let s = 0; if (flat) { const [i, f] = k === 0 ? [x, u] : k === 1 ? [y, w] : [z, q]; s = v[i * 3 + k] * (1 - f) + v[i * 3 + 3 + k] * f; } else for (let d = 0; d < 8; d++) { const a = d & 1, e = (d >> 1) & 1, c = d >> 2, m = (a ? u : 1 - u) * (e ? w : 1 - w) * (c ? q : 1 - q); if (m > 0) s += m * v[((z + c) * size * size + (y + e) * size + x + a) * 3 + k]; } out[o++] = Math.min(255, Math.max(0, Math.round(s * 255))); }
    out[o++] = 255;
  }
  return out;
}
