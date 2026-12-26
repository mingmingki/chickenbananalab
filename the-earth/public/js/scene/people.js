// 사람 모형. 머리가 조금 큰 만화 비율(다섯 등신)에 얼굴(눈·눈썹·코·입·볼)이 있고, 무릎과 팔꿈치가 굽는다.
// 걸으면 디딘 발이 땅에 붙은 채 몸이 넘어가고, 뛰면 팔을 접고, 서 있으면 숨 쉬듯 흔들리며 이따금 둘레를 본다.
// 눈은 깜빡이고, 이야기할 땐 입을 벌리고, 놀 땐 눈웃음을 짓는다. 고른 앤은 이쪽을 돌아보며 손을 흔든다 (pose.wave·look).
// 나이에 따라 몸의 비율이 다르다: 아기는 앉아 있거나 기어 다니고, 아이는 머리가 크고 다리가 짧고,
//   어른은 체격이 저마다 다르고, 어르신은 머리가 세고 등이 굽고 지팡이를 짚는다.
// 옷은 시대(원시 가죽옷 → 한복 → 양복·교복 → 오늘날 옷 → 우주 시대)·계절·성별·나이·직업에 따라 입는다. 비 오면 우산.
// 모양은 모두 grid()로 떠낸 매끈한 곡면이고, 같은 모양끼리 한 번에 그린다(InstancedMesh). 멀리 있는 사람은 얼굴·장식을 뺀다.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

// 키 1.7m 어른의 뼈대 (m). 다리 = 허벅지 + 정강이(발바닥까지), 팔 = 위팔 + 아래팔 + 손
const HIP = 0.82, THIGH = 0.39, SHIN = HIP - THIGH, SHOULDER = 1.222, ARM_X = 0.158, UPARM = 0.235, FORE = 0.215;
const HEAD_Y = 1.482, HX = 0.146, HY = 0.166, HZ = 0.152, NECK = 1.32;   // 머리 가운데와 반지름, 고개가 도는 점
const D = Math.PI / 180, TAU = Math.PI * 2;
const mix = (a, b, k) => a + (b - a) * k, clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), smooth = x => { x = clamp(x); return x * x * (3 - 2 * x); };
/** 꺾은 선 [[x, y], …]에서 x 자리의 값 */
const at = (pts, x) => { let i = 1; while (i < pts.length - 1 && (pts[i][0] - x) * (pts[1][0] - pts[0][0]) < 0) i++; const [x0, y0] = pts[i - 1], [x1, y1] = pts[i]; return mix(y0, y1, smooth((x - x0) / (x1 - x0))); };

// ── 모양 뜨기 ──
/** (u, v) 그물로 곡면을 뜬다. fn(u, v) → [x, y, z, 밝기 또는 색]. closed: u 방향이 한 바퀴 이어진다 */
let coarse = false;   // 멀리서 볼 성긴 모양을 뜨는 중
function grid(nu, nv, fn, closed = true) {
  if (coarse && nu > 7) nu = Math.max(6, Math.round(nu * 0.45));
  const pos = [], col = [], idx = [], nn = closed ? nu : nu + 1;
  for (let j = 0; j <= nv; j++) for (let i = 0; i < nn; i++) { const [x, y, z, c = 1] = fn(i / nu, j / nv); pos.push(x, y, z); Array.isArray(c) ? col.push(...c) : col.push(c, c, c); }
  for (let j = 0; j < nv; j++) for (let i = 0; i < nu; i++) { const a = j * nn + i, b = j * nn + (i + 1) % nn, c = a + nn, d = b + nn; idx.push(a, c, b, b, c, d); }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  g.setIndex(idx); g.computeVertexNormals();
  return g;
}
const merge = (...gs) => mergeGeometries(gs.flat());
/** 둥근 덩어리. k<1 이면 상자에 가깝게 */
const blob = (cx, cy, cz, rx, ry, rz, { nu = 10, nv = 6, c = 1, k = 1 } = {}) => grid(nu, nv, (u, v) => {
  const t = u * TAU, f = v * Math.PI, pw = x => Math.sign(x) * Math.abs(x) ** k;
  return [cx + rx * pw(Math.sin(f)) * pw(Math.sin(t)), cy + ry * pw(Math.cos(f)), cz + rz * pw(Math.sin(f)) * pw(Math.cos(t)), c];
});
/** 위가 굵고 아래가 가는 팔다리 마디 (양 끝이 둥글다). 위 끝이 원점 */
const limb = (r0, r1, len, { bulge = 0, nu = 9 } = {}) => {
  const p = [[r0, 0], [r0 * 0.72, r0 * 0.7], [0, r0], [-len * 0.35, mix(r0, r1, 0.3) + bulge], [-len, r1], [-len - r1 * 0.7, r1 * 0.72], [-len - r1, 0]];
  return grid(nu, p.length - 1, (u, v) => { const [y, r] = p[Math.round(v * (p.length - 1))], t = u * TAU; return [r * Math.sin(t), y, r * Math.cos(t)]; });
};
// 옷의 옆모습 [높이, 반지름] (위 → 아래)
const PROF = {
  torso: [[1.318, 0.064], [1.304, 0.076], [1.284, 0.118], [1.25, 0.152], [1.18, 0.157], [1.05, 0.144], [0.95, 0.141], [0.86, 0.154], [0.77, 0.162], [0.772, 0.14]],
  coat: [[1.326, 0.068], [1.31, 0.084], [1.29, 0.13], [1.254, 0.166], [1.18, 0.171], [1.04, 0.158], [0.93, 0.158], [0.78, 0.178], [0.6, 0.205], [0.53, 0.212], [0.535, 0.19]],
  robe: [[1.326, 0.068], [1.31, 0.084], [1.29, 0.13], [1.254, 0.166], [1.18, 0.171], [1.04, 0.16], [0.93, 0.166], [0.7, 0.205], [0.4, 0.255], [0.13, 0.292], [0.135, 0.27]],
  skirtS: [[0.95, 0.15], [0.89, 0.164], [0.77, 0.192], [0.6, 0.22], [0.46, 0.242]],
  skirtL: [[1.13, 0.152], [1.08, 0.166], [0.95, 0.196], [0.7, 0.256], [0.4, 0.315], [0.15, 0.35], [0.035, 0.358]],
};
// 앞뒤 두께의 비율: 몸통은 납작하고 치맛자락은 둥글다
const deep = lo => y => mix(0.74, lo, smooth((1.0 - y) / 0.6));
PROF.torso.dz = deep(0.8); PROF.coat.dz = deep(0.86); PROF.robe.dz = deep(0.9); PROF.skirtS.dz = deep(0.92); PROF.skirtL.dz = y => mix(0.8, 0.95, smooth((1.1 - y) / 0.7));
const rAt = (pf, y) => at(pf, y);
/** 옷 한 벌: 아래로 갈수록 주름이 깊어진다 (주름 골은 살짝 어둡게) */
const cloth = (pf, { nu = 18, folds = 0, amp = 0 } = {}) => grid(nu, pf.length - 1, (u, v) => {
  const [y, r] = pf[Math.round(v * (pf.length - 1))], t = u * TAU, w = folds ? Math.cos(t * folds + Math.sin(t * 2) * 0.7) : 0, k = smooth((pf[0][0] - 0.3 - y) / (pf[0][0] - 0.3 - pf.at(-1)[0])), q = r + w * amp * k;
  return [q * Math.sin(t), y, q * Math.cos(t) * pf.dz(y), (1 - 0.1 * v) * (1 + w * 0.1 * k)];
});
/** 옷 위에 붙는 띠: path = [[각도, 높이], …] */
const strip = (path, w, pf, off = 0.006, c = 1) => {
  const P = path.map(([a, y]) => { const r = rAt(pf, y) + off; return new THREE.Vector3(r * Math.sin(a * D), y, r * Math.cos(a * D) * pf.dz(y) + off * 0.25 * Math.cos(a * D)); });
  const N = path.map(([a, y]) => new THREE.Vector3(Math.sin(a * D) * pf.dz(y), 0.15, Math.cos(a * D)).normalize());
  const n = P.length - 1, T = new THREE.Vector3(), B = new THREE.Vector3();
  return grid(1, n, (u, v) => { const i = Math.round(v * n); T.copy(P[Math.min(n, i + 1)]).sub(P[Math.max(0, i - 1)]).normalize(); B.crossVectors(T, N[i]).normalize().multiplyScalar(w * (0.5 - u)); return [P[i].x + B.x, P[i].y + B.y, P[i].z + B.z, c]; }, false);
};
/** 옷 앞에 붙는 천 조각: half(v) = 가운데에서 양옆으로 몇 도 */
const patch = (y0, y1, half, pf, off = 0.005, c = 1, n = 6) => grid(6, n, (u, v) => { const y = mix(y0, y1, v), a = (u * 2 - 1) * half(v) * D, r = rAt(pf, y) + off; return [r * Math.sin(a), y, r * Math.cos(a) * pf.dz(y) + off * 0.25, c]; }, false);
/** 옷을 한 바퀴 두르는 띠 */
const ring = (y0, y1, pf, off = 0.005, c = 1) => grid(18, 1, (u, v) => { const y = mix(y0, y1, v), r = rAt(pf, y) + off, t = u * TAU; return [r * Math.sin(t), y, r * Math.cos(t) * (pf.dz(y) + 0.01), c]; });

// ── 얼굴 ──
/** 머리 겉면: f = 정수리에서 내려온 각, t = 앞에서 돈 각, k = 부풀림 */
const skull = (f, t, k = 1) => {
  const s = Math.sin(f), c = Math.cos(f), low = Math.max(0, -c), jaw = 1 - 0.24 * low * low + 0.035 * Math.exp(-(((low - 0.3) / 0.22) ** 2));
  return [HX * k * s * Math.sin(t) * jaw, HEAD_Y + HY * k * c, HZ * k * s * Math.cos(t) * (1 - 0.1 * low * low * Math.max(0, -Math.cos(t))) + (Math.cos(t) > 0 ? 0.01 * low * s : 0)];
};
/** 얼굴 앞면의 (x, y) 자리를 겉면 위로 올린다 (off 만큼 띄워서) */
const onFace = (x, y, off) => { const f = Math.acos(clamp(y / HY, -1, 1)); let t = 0; for (let i = 0; i < 6; i++) { const p = skull(f, t); t += (x - p[0]) / (HX * Math.max(0.3, Math.sin(f))); } const p = skull(f, t), l = Math.hypot(p[0] / HX, (p[1] - HEAD_Y) / HY, p[2] / HZ); return [p[0] + off * p[0] / HX / l, p[1] + off * (p[1] - HEAD_Y) / HY / l, p[2] + off * p[2] / HZ / l]; };
const disc = (cx, cy, rx, ry, off, c, rot = 0, n = 12) => grid(n, 2, (u, v) => { const t = -u * TAU, r = v, x = Math.cos(t) * rx * r, y = Math.sin(t) * ry * r; return [...onFace(cx + x * Math.cos(rot) - y * Math.sin(rot), cy + x * Math.sin(rot) + y * Math.cos(rot), off + (1 - r) * 0.002), c]; });
/** 활짝 웃는 입: 위는 조금 처진 직선, 아래는 둥근 반달 */
const grin = (y0, rx, ry, off, c) => grid(16, 2, (u, v) => { const t = -u * TAU, x = Math.cos(t), y = Math.sin(t); return [...onFace(x * rx * v, y0 - 0.004 * (1 - x * x) * v + (y > 0 ? 0 : y * ry * v) - ry * 0.3 * (1 - v), off + (1 - v) * 0.002), c]; });
/** 얼굴에 그은 줄: pts [[x, y], …], 가운데가 굵다 */
const stroke = (pts, w, off, c) => { const n = pts.length - 1; return grid(1, n, (u, v) => { const i = Math.round(v * n), a = pts[Math.max(0, i - 1)], b = pts[Math.min(n, i + 1)], dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1, k = w * (0.35 + 0.65 * Math.sin(Math.PI * v)) * (u - 0.5); return [...onFace(pts[i][0] - dy / l * k, pts[i][1] + dx / l * k, off), c]; }, false); };
const arc = (cx, cy, rx, ry, a0, a1, n = 6) => Array.from({ length: n + 1 }, (_, i) => { const a = mix(a0, a1, i / n) * D; return [cx + Math.cos(a) * rx, cy + Math.sin(a) * ry]; });

// ── 머리 모양 ──
/**
 * 머리카락: line = 이마선([앞에서 돈 각, 정수리에서 내려온 각]…), vol = 부피, drop = 늘어뜨린 길이([각, m]…), bump = 곱슬, top = 정수리가 빈 정도
 */
function hair({ line, vol = 0.09, drop = null, bump = 0, freq = 7, top = 0, wave = 0, nu = 26, nv = 10, flare = 0 }) {
  return grid(nu, nv, (u, v) => {
    const t = u * TAU, d = Math.abs(((u + 0.5) % 1) - 0.5) * 360, L = drop ? Math.max(0, at(drop, d)) : 0;
    const end = (at(line, d) + (wave ? Math.sin(t * 9 + 0.7) * wave * Math.max(0, Math.cos(t)) : 0)) * D, st = top * D, all = end - st + L / HY, s = v * all, f = st + Math.min(s, end - st), down = Math.max(0, s - (end - st)) * HY, q = s / all;
    const lump = bump ? bump * (Math.sin(t * freq + f * 5) * Math.sin(f * freq * 1.3 + t * 2) + 0.4 * Math.sin(t * freq * 2.1 + f * 9)) : 0;
    const body = 1.025 + vol * Math.sqrt(Math.max(0, 1 - q ** (L ? 9 : 5))) * (0.75 + 0.25 * Math.cos(f)) + lump * Math.min(1, (1 - q) * 5);
    const p = skull(f, t, body), k = 1 + flare * (down / (L || 1)) - (L ? 0.1 * (down / L) ** 3 : 0);
    return [p[0] * k, p[1] - down, p[2] * k, (0.78 + 0.34 * Math.max(0, Math.cos(f - 0.5))) * (1 + 0.1 * Math.sin(t * 11 + f * 3)) - 0.12 * q];
  });
}
const MAN = [[0, 52], [38, 58], [66, 84], [92, 88], [128, 116], [180, 122]], WOMAN = [[0, 46], [30, 56], [62, 86], [92, 98], [180, 118]], BANGS = [[0, 71], [34, 73], [58, 88], [92, 98], [180, 118]];

const GEO = {};
function geos(lo = false) {
  if (GEO[lo]) return GEO[lo];
  coarse = lo;
  const two = f => merge(f(-1), f(1)), INK = [0.045, 0.03, 0.028], W = [1.15, 1.15, 1.15], LIP = [0.72, 0.27, 0.26], coatP = PROF.coat, han = [1.33, 1.29, 1.26, 1.18, 1.13, 1.05, 0.95, 0.85, 0.75].map(y => [y, Math.max(rAt(coatP, y), y < 1.14 ? rAt(PROF.skirtL, y) : 0)]);
  han.dz = PROF.skirtL.dz;
  const waist = [1.33, 1.28, 1.2, 1.1, 1.0, 0.95, 0.89, 0.77, 0.6, 0.5].map(y => [y, Math.max(rAt(PROF.torso, y), y < 0.96 ? rAt(PROF.skirtS, y) : 0)]);
  waist.dz = y => Math.max(PROF.torso.dz(y), PROF.skirtS.dz(y));
  const lens = (sx, r) => grid(14, 4, (u, v) => { const a = u * TAU, b = v * TAU, k = r + Math.cos(b) * 0.0045, p = onFace(sx * 0.054, 0.004, 0.024); return [p[0] + Math.cos(a) * k, p[1] + Math.sin(a) * k * 0.92, p[2] + Math.sin(b) * 0.0045 - Math.abs(Math.cos(a)) * 0.004 * sx * Math.sign(Math.cos(a)), 1]; });
  const G = {
    thigh: limb(0.072, 0.058, THIGH, { bulge: 0.006 }),
    shin: limb(0.058, 0.042, SHIN - 0.07, { bulge: 0.006 }),
    shoe: grid(12, 4, (u, v) => { const t = u * TAU, f = v * 0.5 * Math.PI, z = Math.cos(t), s = Math.sin(f) ** 0.7; return [0.05 * s * Math.sin(t) * (1 + 0.12 * z), -SHIN + (v === 1 ? 0 : 0.012 + 0.07 * Math.cos(f) * (z > 0 ? 1 - 0.35 * z * s : 1)), 0.032 + s * z * (z > 0 ? 0.098 : 0.07), v === 1 ? 0.55 : 1]; }),
    torso: cloth(PROF.torso), coat: cloth(PROF.coat, { folds: 5, amp: 0.006 }), robe: cloth(PROF.robe, { nu: 27, folds: 9, amp: 0.016 }),
    skirtS: cloth(PROF.skirtS, { nu: 30, folds: 10, amp: 0.014 }), skirtL: cloth(PROF.skirtL, { nu: 36, folds: 12, amp: 0.02 }),
    upper: limb(0.06, 0.046, UPARM), fore: limb(0.046, 0.034, FORE), sleeve: limb(0.068, 0.06, 0.1), bell: (() => { const p = [[0.056, 0], [0.04, 0.041], [0, 0.057], [-0.07, 0.07], [-0.135, 0.08], [-FORE + 0.012, 0.062], [-FORE + 0.004, 0.05], [-FORE + 0.02, 0.03]]; return grid(12, p.length - 1, (u, v) => { const i = Math.round(v * (p.length - 1)), [y, r] = p[i], t = u * TAU, z = Math.cos(t); return [r * 0.84 * Math.sin(t), y - (i > 2 && i < 6 ? 0.012 * Math.max(0, -z) : 0), r * z * (z < 0 ? 1.12 : 0.96), i > 4 ? 0.8 : 1]; }); })(),
    hand: merge(blob(0, -FORE - 0.036, 0, 0.026, 0.046, 0.033, { nu: 8, nv: 5 }), blob(0, -FORE - 0.022, 0.03, 0.012, 0.024, 0.012, { nu: 5, nv: 3 })),
    head: merge(
      grid(20, 13, (u, v) => { const f = v * Math.PI, t = u * TAU, p = skull(f, t), b = Math.exp(-(((Math.abs(p[0]) - 0.082) / 0.03) ** 2) - (((p[1] - HEAD_Y + 0.045) / 0.03) ** 2)) * (p[2] > 0 ? 1 : 0), k = 1 + 0.16 * smooth((v - 0.5) / 0.3); return [...p, [k, k * (1 - 0.17 * b), k * (1 - 0.17 * b)]]; }),
      grid(9, 1, (u, v) => { const t = u * TAU; return [0.055 * Math.sin(t), mix(1.38, 1.27, v), 0.054 * Math.cos(t) - 0.008, 0.86]; }),
      two(s => blob(s * (HX + 0.002), HEAD_Y - 0.008, -0.008, 0.017, 0.032, 0.024, { nu: 7, nv: 4, c: [0.96, 0.88, 0.86] })),
      blob(0, HEAD_Y - 0.03, HZ + 0.003, 0.014, 0.015, 0.014, { nu: 7, nv: 4, c: [1, 0.9, 0.88] })),
    // 눈: 뜬 눈(반짝이는 점) · 속눈썹 있는 눈 · 감은 눈 · 눈웃음
    eyes: two(s => merge(disc(s * 0.054, 0.002, 0.0165, 0.0245, 0.004, INK, 0, 16), disc(s * 0.054 + 0.006, 0.012, 0.0058, 0.0072, 0.0085, W, 0, 8), disc(s * 0.054 - 0.006, -0.01, 0.003, 0.0036, 0.0085, [0.8, 0.75, 0.75], 0, 6))),
    lash: two(s => merge(stroke(arc(s * 0.054, -0.002, 0.021, 0.031, s > 0 ? 25 : 155, s > 0 ? 150 : 30), 0.007, 0.009, INK), stroke([[s * 0.071, 0.012], [s * 0.078, 0.017], [s * 0.084, 0.024]], 0.006, 0.007, INK))),
    shut: two(s => stroke(arc(s * 0.054, 0.004, 0.02, 0.01, 200, 340), 0.007, 0.006, INK)),
    joy: two(s => stroke(arc(s * 0.054, -0.008, 0.02, 0.019, 165, 15), 0.008, 0.006, INK)),
    brow: two(s => stroke([[s * 0.031, 0.043], [s * 0.045, 0.05], [s * 0.06, 0.051], [s * 0.078, 0.043]], 0.011, 0.006, 1)),
    smile: stroke(arc(0, -0.056, 0.029, 0.017, 200, 340, 8), 0.0075, 0.006, LIP),
    calm: stroke(arc(0, -0.066, 0.02, 0.004, 200, 340, 4), 0.0065, 0.006, LIP),
    open: merge(grin(-0.053, 0.032, 0.03, 0.005, [0.4, 0.09, 0.1]), disc(0, -0.0735, 0.015, 0.0075, 0.009, [0.95, 0.42, 0.42], 0, 8), grin(-0.0545, 0.024, 0.0075, 0.009, W)),
    glass: merge(lens(-1, 0.036), lens(1, 0.036), stroke([[-0.018, 0.008], [0, 0.012], [0.018, 0.008]], 0.008, 0.026, 1)),
    hair: {
      short: hair({ line: MAN, vol: 0.11, bump: 0.012, wave: 5 }),
      side: hair({ line: [[0, 60], [38, 62], [66, 84], [92, 88], [128, 116], [180, 122]], vol: 0.15, bump: 0.02, freq: 4, wave: 9 }),
      crop: hair({ line: MAN, vol: 0.035 }),
      curly: hair({ line: MAN, vol: 0.18, bump: 0.05, freq: 9, nu: 30, nv: 12 }),
      perm: hair({ line: [[0, 52], [60, 86], [95, 104], [180, 128]], vol: 0.2, bump: 0.045, freq: 10, nu: 32, nv: 12 }),
      bald: hair({ line: MAN.map(([a, f]) => [a, a < 50 ? 74 : f]), top: 68, vol: 0.05 }),
      long: hair({ line: WOMAN, vol: 0.1, drop: [[0, 0], [58, 0], [82, 0.14], [110, 0.27], [180, 0.33]], nv: 13 }),
      bangs: hair({ line: BANGS, vol: 0.1, wave: 4, drop: [[0, 0], [54, 0], [76, 0.12], [110, 0.24], [180, 0.28]], nv: 13 }),
      bob: hair({ line: BANGS, vol: 0.13, wave: 3, drop: [[0, 0], [52, 0], [74, 0.08], [180, 0.09]], nv: 12, flare: 0.06 }),
      bun: merge(hair({ line: WOMAN, vol: 0.07 }), blob(0, HEAD_Y + 0.17, -0.085, 0.062, 0.055, 0.06, { c: 0.95 })),
      jjok: merge(hair({ line: [[0, 42], [30, 58], [62, 86], [92, 96], [180, 126]], vol: 0.075 }), blob(0, HEAD_Y - 0.09, -0.152, 0.062, 0.045, 0.045, { c: 0.92 })),
      sangtu: merge(hair({ line: MAN, vol: 0.05 }), blob(0, HEAD_Y + 0.2, -0.01, 0.026, 0.045, 0.026, { c: 0.95 }), blob(0, HEAD_Y + 0.172, -0.01, 0.034, 0.012, 0.034, { c: 0.6 })),
      pony: merge(hair({ line: WOMAN.map(([a, f]) => [a, a > 90 ? 108 : f]), vol: 0.075 }), grid(8, 7, (u, v) => { const t = u * TAU, r = (0.018 + 0.036 * Math.sin(Math.min(1, v * 1.35 + 0.12) * Math.PI * 0.92)) * (v === 1 ? 0 : 1); return [r * Math.sin(t), HEAD_Y + 0.07 - 0.29 * v ** 1.3, -0.15 - 0.075 * Math.sin(v * 2.4) + r * Math.cos(t), 1 - v * 0.2]; })),
      braid: merge(hair({ line: [[0, 42], [30, 58], [62, 86], [92, 96], [180, 122]], vol: 0.065 }), grid(8, 16, (u, v) => { const t = u * TAU, r = (0.03 - 0.009 * v) * (1 + 0.22 * Math.abs(Math.sin(v * 22))) * (v === 1 ? 0.2 : 1); return [r * Math.sin(t), HEAD_Y - 0.08 - 0.4 * v, -0.155 - 0.02 * Math.sin(v * 3) + r * Math.cos(t), 0.95 - 0.15 * Math.abs(Math.cos(v * 22))]; })),
      wild: hair({ line: [[0, 58], [40, 62], [66, 86], [95, 100], [180, 122]], vol: 0.16, bump: 0.035, freq: 5, wave: 12, drop: [[0, 0], [56, 0], [80, 0.06], [180, 0.16]], nv: 13, flare: 0.1 }),
    },
    hat: {
      cap: merge(hair({ line: [[0, 62], [60, 66], [180, 78]], vol: 0.15 }), grid(10, 2, (u, v) => { const t = (u - 0.5) * 2.2; return [Math.sin(t) * (0.15 + 0.012 * v), HEAD_Y + 0.082 - 0.022 * v * Math.cos(t), Math.cos(t) * 0.13 + 0.115 * v * Math.cos(t) ** 0.6, 0.8]; }, false)),
      hard: merge(grid(16, 7, (u, v) => { const p = skull(v * 72 * D, u * TAU, 1.2); return [p[0], p[1], p[2], Math.abs(Math.sin(u * TAU)) < 0.2 ? 1.08 : 1]; }), grid(18, 1, (u, v) => { const t = u * TAU, r = 1.13 + v * (0.14 + 0.14 * Math.max(0, Math.cos(t))); return [HX * r * Math.sin(t), HEAD_Y + 0.066 - 0.012 * v, HZ * r * Math.cos(t), 0.92]; })),
      gat: merge(grid(26, 2, (u, v) => { const t = u * TAU, r = mix(0.09, 0.325, v); return [r * Math.sin(t), HEAD_Y + 0.105 + 0.02 * (1 - v) - 0.014 * Math.sin(v * 3), r * Math.cos(t), 1.4]; }), grid(16, 3, (u, v) => { const t = u * TAU, r = [0, 0.088, 0.094, 0.108][Math.round(v * 3)]; return [r * Math.sin(t), HEAD_Y + [0.285, 0.285, 0.2, 0.115][Math.round(v * 3)], r * Math.cos(t)]; })),
      beanie: merge(hair({ line: [[0, 66], [60, 74], [180, 92]], vol: 0.17 }), blob(0, HEAD_Y + 0.22, -0.01, 0.036, 0.034, 0.036, { c: 1.15 })),
      straw: grid(22, 5, (u, v) => { const t = u * TAU, r = [0.001, 0.08, 0.13, 0.15, 0.24, 0.33][Math.round(v * 5)], y = [0.225, 0.215, 0.16, 0.1, 0.082, 0.05][Math.round(v * 5)]; return [r * Math.sin(t), HEAD_Y + y, r * Math.cos(t), v > 0.5 && v < 0.7 ? 0.62 : 0.95 + 0.06 * Math.sin(t * 11)]; }),
      toque: grid(18, 5, (u, v) => { const t = u * TAU, k = Math.round(v * 5), r = [0.001, 0.13, 0.165, 0.15, 0.143, 0.146][k], w = k && k < 4 ? 1 + 0.05 * Math.sin(t * 9) : 1; return [r * w * Math.sin(t), HEAD_Y + [0.345, 0.34, 0.285, 0.19, 0.175, 0.075][k], r * w * Math.cos(t) * 1.03, k > 3 ? 0.94 : 1]; }),
    },
    // 수염: 짧은 턱수염 · 콧수염 · 길게 늘어뜨린 수염 (머리카락 색)
    beard: (() => {
      const mous = two(s => stroke([[s * 0.003, -0.047], [s * 0.016, -0.046], [s * 0.032, -0.053], [s * 0.042, -0.063]], 0.017, 0.009, 0.95));
      const chin = grid(16, 5, (u, v) => { const a = (u - 0.5) * 190 * D, side = Math.abs(u - 0.5) * 2, f = mix(mix(121, 92, side ** 1.6), 164, v) * D; return [...skull(f, a, 1.02 + 0.075 * Math.sin(Math.min(1, v * 1.3 + 0.12) * Math.PI * 0.75)), 0.95 - v * 0.15]; }, false);
      const tail = grid(9, 5, (u, v) => { const t = u * TAU, r = 0.05 * (1 - v) ** 0.7; return [r * 1.1 * Math.sin(t), HEAD_Y - 0.135 - 0.2 * v, 0.105 - 0.02 * v + r * 0.6 * Math.cos(t), 1 - v * 0.1]; });
      return { short: chin, mous, long: merge(chin, mous, tail) };
    })(),
    // 장식: 한복 동정·고름, 셔츠 깃과 넥타이, 허리띠, 줄무늬, 형광띠, 목도리, 앞치마, 두건 모자, 구슬 목걸이, 댕기
    git: merge(strip([[-165, 1.312], [-100, 1.312], [-58, 1.292], [-36, 1.255], [-16, 1.19], [8, 1.115]], 0.026, coatP, 0.004), strip([[165, 1.312], [100, 1.312], [58, 1.292], [36, 1.255], [17, 1.195], [2, 1.145]], 0.026, coatP, 0.0035)),
    goreum: merge(strip([[10, 1.125], [13, 1.05], [12, 0.94], [15, 0.8]], 0.03, han, 0.014), strip([[10, 1.125], [2, 1.06], [4, 0.96], [0, 0.86]], 0.028, han, 0.011, 0.9), strip([[10, 1.125], [28, 1.145], [36, 1.115], [26, 1.095], [10, 1.12]], 0.024, han, 0.012), blob(0.03, 1.122, 0.128, 0.018, 0.014, 0.012, { nu: 7, nv: 4 })),
    shirt: merge(patch(1.305, 1.02, v => 34 * (1 - v) ** 0.8 + 1.5, coatP, 0.004), two(s => strip([[s * 62, 1.318], [s * 30, 1.3], [s * 10, 1.262]], 0.03, coatP, 0.009))),
    tie: merge(patch(1.262, 1.235, () => 5.5, coatP, 0.011, 1.05, 1), patch(1.235, 0.99, v => (v > 0.9 ? 1 : 3.6 + 3 * v), coatP, 0.009)),
    belt: ring(0.945, 0.9, waist, 0.006), stripe: ring(1.15, 1.07, PROF.torso, 0.0035),
    hivis: merge(ring(1.04, 1.005, PROF.torso, 0.004), ring(0.93, 0.895, PROF.torso, 0.004), two(s => strip([[s * 48, 1.285], [s * 38, 1.2], [s * 36, 1.04]], 0.03, PROF.torso, 0.005)), two(s => strip([[s * 130, 1.285], [s * 142, 1.2], [s * 144, 1.04]], 0.03, PROF.torso, 0.005))),
    scarf: merge(grid(14, 6, (u, v) => { const t = u * TAU, b = v * TAU; return [(0.083 + 0.032 * Math.cos(b)) * Math.sin(t), 1.32 - 0.02 * Math.cos(t) + 0.034 * Math.sin(b), (0.083 + 0.032 * Math.cos(b)) * Math.cos(t), 0.92 + 0.1 * Math.sin(t * 8 + b)]; }), strip([[24, 1.29], [20, 1.24], [17, 1.15], [16, 1.03]], 0.055, coatP, 0.026, 0.95)),
    apron: merge(patch(1.13, 0.94, v => mix(34, 58, smooth(v * 1.6 - 0.5)), waist, 0.007), patch(0.94, 0.53, () => 60, waist, 0.009, 0.97), two(s => strip([[s * 32, 1.13], [s * 44, 1.24], [s * 70, 1.312]], 0.016, waist, 0.007))),
    // 외투 앞섶과 단추
    front: merge(strip([[3, 1.27], [3, 1.1], [3, 0.9], [3, 0.7], [3, 0.55]], 0.012, coatP, 0.005, 0.8), [1.14, 1.0, 0.86].map(y => blob(-0.012, y, rAt(coatP, y) * coatP.dz(y) + 0.004, 0.009, 0.009, 0.005, { nu: 7, nv: 3, c: 0.55 }))),
    hood: grid(12, 6, (u, v) => { const t = mix(62, 298, u) * D, b = v * TAU, k = Math.sin(u * Math.PI) ** 0.5; return [(0.088 + 0.034 * k * Math.cos(b)) * Math.sin(t), 1.305 + 0.045 * k * Math.sin(b), (0.088 + 0.034 * k * Math.cos(b)) * Math.cos(t) - 0.015, 0.9]; }, false),
    beads: merge(Array.from({ length: 9 }, (_, i) => { const a = (i - 4) * 15, y = 1.285 - 0.075 * Math.cos(a * 1.4 * D), r = rAt(coatP, y) + 0.008; return blob(r * Math.sin(a * D), y, r * Math.cos(a * D) * coatP.dz(y), 0.012, i === 4 ? 0.024 : 0.012, 0.012, { nu: 6, nv: 4 }); })),
    // 뒤에서 묶은 머리띠와 어깨띠 (내 앤의 색)
    band: merge(grid(22, 1, (u, v) => { const t = u * TAU, f = (62 + 16 * (1 - Math.cos(t)) / 2 + v * 9) * D; return [...skull(f, t, 1.15), 1 - 0.12 * v]; }), blob(0, HEAD_Y + 0.012, -HZ * 1.16, 0.02, 0.018, 0.014, { nu: 7, nv: 4, c: 0.9 }), two(s => grid(1, 4, (u, v) => [s * (0.008 + 0.036 * v) + (u - 0.5) * (0.018 + 0.016 * v), HEAD_Y + 0.008 - 0.15 * v, -HZ * 1.17 - 0.035 * Math.sin(v * 2.4) - 0.008 * Math.abs(s * u), 0.92 - 0.1 * v], false))),
    sash: merge(strip([[-60, 1.272], [-46, 1.235], [-28, 1.17], [0, 1.08], [30, 1.0], [62, 0.955], [92, 0.935], [120, 0.945], [150, 1.0], [180, 1.09], [206, 1.18], [226, 1.245], [238, 1.272]], 0.05, waist, 0.007)),
    daenggi: merge(blob(0, HEAD_Y - 0.47, -0.16, 0.034, 0.013, 0.018, { nu: 8, nv: 4 }), blob(0, HEAD_Y - 0.54, -0.158, 0.022, 0.07, 0.01, { nu: 8, nv: 4, k: 0.7 })),
    pack: merge(blob(0, 1.08, -0.165, 0.135, 0.165, 0.07, { nu: 14, nv: 8, k: 0.55 }), blob(0, 1.02, -0.225, 0.09, 0.075, 0.03, { nu: 12, nv: 6, k: 0.55, c: 0.86 }), two(s => strip([[s * 150, 1.27], [s * 90, 1.29], [s * 52, 1.262], [s * 44, 1.14], [s * 62, 1.0]], 0.032, coatP, 0.007, 0.8))),
    // 지팡이: 손잡이가 원점, 아래로 1m (손 높이에 맞춰 늘인다)
    cane: merge(grid(7, 1, (u, v) => { const t = u * TAU, r = 0.0125; return [r * Math.sin(t), -v, r * Math.cos(t)]; }), blob(0, 0.004, 0.012, 0.016, 0.014, 0.05, { nu: 8, nv: 4 })),
    // 우산: 쥔 손이 원점
    umbrella: merge(grid(16, 4, (u, v) => { const t = u * TAU, r = 0.64 * Math.sin(v * 1.35) / Math.sin(1.35), rib = 1 - 0.05 * v * Math.abs(Math.sin(t * 4)) ; return [r * rib * Math.sin(t), 0.98 - 0.25 * v * v + (v === 1 ? 0.02 * Math.abs(Math.sin(t * 4)) : 0), r * rib * Math.cos(t), 1 - 0.12 * Math.abs(Math.cos(t * 4)) ** 8]; }), grid(6, 1, (u, v) => { const t = u * TAU; return [0.01 * Math.sin(t), mix(1.03, -0.09, v), 0.01 * Math.cos(t), 0.2]; })),
    hammer: merge(grid(6, 1, (u, v) => { const t = u * TAU; return [0.013 * Math.sin(t), 0.013 * Math.cos(t), mix(0.3, -0.06, v), [0.75, 0.55, 0.36]]; }), blob(0, 0, 0.3, 0.03, 0.065, 0.032, { nu: 8, nv: 5, k: 0.5, c: [0.42, 0.44, 0.47] })),
  };
  coarse = false;
  return (GEO[lo] = G);
}

// ── 옷 고르기 ──
const hash = (n, k = 1) => { let h = ((n * 2654435761) ^ (k * 40503)) >>> 0; h ^= h >>> 15; h = Math.imul(h, 2246822519) >>> 0; h = (h ^ (h >>> 13)) >>> 0; return (h % 10000) / 10000; };
const P = {
  hide: ['#8b6a45', '#7a5c3a', '#a07c52', '#6e5236', '#94785a'],
  hanM: ['#efe9dc', '#e4dccb', '#d8cfbd', '#f2eee4', '#c9bea8', '#4a5677', '#6b5a45'],
  hanF: ['#f4efe4', '#f2d7d9', '#e9d27a', '#c7dbe9', '#f0e4c8', '#e8c3c8'],
  chima: ['#b83b3b', '#2c3e70', '#d98ca6', '#7a5c8f', '#e8e2d4', '#1f5e5b', '#c25b7a'],
  ind: ['#f2f2ee', '#8a8f96', '#2e3a59', '#5b4a3a', '#d8d2c2', '#6b7b5e', '#3b3b3f'],
  indF: ['#f4e9e1', '#c9d8e6', '#e8c9c9', '#f0e6c8', '#9fb7a5', '#7d8fb3'],
  modern: ['#ffffff', '#1d1d1f', '#2b4c7e', '#c0392b', '#e6b800', '#7f8c8d', '#16a085', '#e67e22', '#8e44ad', '#f5f0e6', '#5d8aa8', '#d35d6e'],
  today: ['#f5f5f2', '#222326', '#bfc6cc', '#e8d9c4', '#9aa59b', '#4a6fa5', '#d97b66', '#2f3e46', '#e0b0b0', '#ffffff', '#6d5d6e', '#c9a66b'],
  space: ['#e8eef3', '#c9d6e0', '#1b2a38', '#59d0ff', '#ff6fb5', '#ffffff', '#9aa8ff'],
  jeans: ['#3b5b8c', '#2c3e50', '#46658f', '#1d1d1f', '#7f8c8d', '#c8b99a', '#4a4a4f'],
  winter: ['#1d1d1f', '#3a3a3c', '#4b5563', '#6b4f3a', '#2e3a59', '#7a2e2e', '#c8bfb0', '#e9e4da', '#455a3e'],
  suit: ['#1f2533', '#2b2f36', '#3b4250', '#45403a'],
  pack: ['#2e3a59', '#c0392b', '#1d1d1f', '#e6b800', '#16a085', '#d35d6e'],
  umbrella: ['#1d1d1f', '#2b4c7e', '#c0392b', '#f1c40f', '#7f8c8d', '#e8e8e8', '#16a085', '#d35d6e'],
  // 아이 옷은 밝고, 어르신 옷은 차분하다
  kid: ['#ff6b6b', '#ffd43b', '#69db7c', '#4dabf7', '#f783ac', '#ff922b', '#9775fa', '#3bc9db', '#a9e34b'],
  kidHan: ['#e84a5f', '#f9c74f', '#90be6d', '#43aa8b', '#f8961e', '#577590', '#f15bb5'],
  elder: ['#6b6256', '#8a7f72', '#4f5a5e', '#7a6a5a', '#5c5045', '#8e8a80', '#3e4a52'],
  kkot: ['#d9465f', '#3f7f8a', '#e3a53c', '#7a4f8c'],
  goreum: ['#c2334d', '#2f4a8a', '#7a2f5c', '#d9606f', '#2d6a5a'],
  shoe: ['#f4f4f2', '#f4f4f2', '#1f1f22', '#c9cdd2', '#7a5236', '#3a5a8a', '#c0453b'],
  shoeOld: ['#2a211b', '#4a3426', '#1d1d1f', '#6b4a32'],
  tie: ['#8c2f39', '#2b4c7e', '#3d5a45', '#5a3d6b', '#b07a2a', '#23262d'],
  cane: ['#6e5236', '#5b4330', '#8a6a48', '#3b3b3f'],
};
const pk = (arr, id, k) => arr[Math.floor(hash(id, k) * arr.length) % arr.length];
const OFFICE = /clerk|office|banker|lawyer|paralegal|cpa|tax_acct|marketer|salesrep|hr|broker|analyst|insurer|realtor|appraiser|planner|programmer|data_sci|ai_eng|designer|architect|official|journalist|pd|editor|copywriter|announcer|store_mgr|ent_mgr|tv_writer/;
const MEDIC = /doctor|nurse|pharmacist|dentist|hygienist|kmd|vet|radiologist|labtech|physio|scientist|chemist|researcher|pharma_res/;
const SITE = /builder|laborer|lumberjack|steelworker|welder|miner|worker|assembler|operator|machinist|engineer|rebar|plasterer|electrician|plumber|crane_op|excavator|site_mgr|civil_eng|forklift|fab_op|semi_eng|painter/;
const COOK = /cook|chef|baker/;
const FARM = /farmer|peasant|rancher|gatherer/;

// 플레이어가 고르는 좋아하는 색 여덟
export const FAV = ['#ff6b57', '#ffc72e', '#33c98d', '#4aa8f5', '#8f72ff', '#ff86ba', '#f4f0e6', '#33333c'];
const SHADE = 'top';   // 장식 색 = 겉옷보다 조금 짙게
/**
 * 한 사람의 옷차림. a: 앤 메타 (g 성별, lk 생김새, jk 직업, sc 학교), age, era, season, duty(근무 중), school(수업 중), rain
 */
export function dress(id, a, age, era, season, duty, school, rain) {
  const F = a.g === 'F', col = c => new THREE.Color(c);
  const skin = col(a.lk?.skin || '#e0b896');
  const hc = col(a.lk?.hair || '#222');
  if (age > 50) hc.lerp(new THREE.Color('#c9c9c9'), Math.min(0.9, (age - 50) / 28));
  // 몸의 비율: 아이는 다리·팔이 짧고, 어른은 체격이 저마다 (마른·보통·통통·어깨 넓은), 어르신은 조금 작아진다
  const legK = age < 1.5 ? 0.55 : age < 4 ? 0.58 + age * 0.02 : age < 13 ? 0.64 + (age - 4) * 0.027 : age < 17 ? 0.88 + (age - 13) * 0.03 : 1;
  const bodyR = hash(id, 9);
  const build = age < 8 ? 1.04 + bodyR * 0.1 : age < 13 ? 0.96 + bodyR * 0.1 : age < 18 ? 0.86 + bodyR * 0.12 : bodyR < 0.2 ? 0.86 + bodyR * 0.2 : bodyR < 0.72 ? 0.95 + (bodyR - 0.2) * 0.2 : 1.08 + (bodyR - 0.72) * (age > 32 ? 1.1 : 0.55);
  const wide = (F ? 0.9 : 1) * (!F && age >= 18 && hash(id, 26) < 0.3 ? 1.08 : 1);
  const s = { skin, hairCol: hc, trims: [], sleeveK: 1, pantK: 1, bell: false, shoe: null, sock: null, glass: null, calm: hash(id, 40) < 0.4, lash: F && age >= 5 && age < 62, browCol: hc.clone().multiplyScalar(0.72), ribbon: col('#c8323c'), noSleeve: false, hairStyle: 'short', top: null, bottom: null, torso: 'torso', bot: 'pants', legBare: false, armBare: false, hat: null, hatCol: null, pack: false, packCol: null, umbrella: null, wide, build, legK, armK: 0.78 + legK * 0.22, beard: null, cane: null };
  const summer = season === '여름', winter = season === '겨울';
  // 머리 모양
  if (F) s.hairStyle = age < 13 ? pk(['pony', 'bob', 'bangs'], id, 2) : age > 60 ? pk(['perm', 'perm', 'bob', 'bun'], id, 2) : age > 45 ? pk(['perm', 'bob', 'bun', 'pony'], id, 2) : pk(['long', 'bangs', 'bangs', 'bob', 'pony', 'bun'], id, 2);
  else s.hairStyle = age > 52 && hash(id, 3) < 0.4 ? 'bald' : age < 13 ? pk(['side', 'short', 'side'], id, 2) : pk(['short', 'side', 'crop', 'short', 'side', 'curly'], id, 2);
  // 시대별 기본 옷
  if (era <= 0) {
    s.top = col(pk(P.hide, id, 4)); s.bottom = s.top.clone(); s.bot = 'skirtS'; s.legBare = true; s.armBare = true;
    s.hairStyle = F ? pk(['wild', 'long', 'wild'], id, 2) : age > 52 && hash(id, 3) < 0.3 ? 'bald' : hash(id, 5) < 0.65 ? 'wild' : 'curly';
    s.noSleeve = true; s.shoe = col('#5a4129'); s.trims.push(['belt', col('#4a3522')]);
    if (hash(id, 41) < 0.6) s.trims.push(['beads', col('#efe6cf')]);
  } else if (era <= 3) {
    if (F) { s.top = col(pk(P.hanF, id, 4)); s.bottom = col(pk(P.chima, id, 6)); s.bot = 'skirtL'; s.hairStyle = age >= 18 ? 'jjok' : age >= 5 ? 'braid' : 'bob'; }
    else {
      s.top = col(pk(P.hanM, id, 4)); s.bottom = col(pk(P.hanM, id, 6)).lerp(new THREE.Color('#ffffff'), 0.2);
      s.pantK = 1.28; s.sock = col('#f1eee6'); s.hairStyle = age >= 5 ? 'braid' : 'crop';
      if (age >= 18) { s.hairStyle = 'sangtu'; if (era >= 2 && !duty && hash(id, 7) < 0.6) { s.hat = 'gat'; s.hatCol = col('#1a1a1a'); } }
      if (age >= 40 && hash(id, 8) < 0.5) s.torso = 'robe';
      else s.torso = 'coat';
    }
    // 저고리: 흰 동정, 고름, 넓은 소매, 짚신이나 꽃신
    s.sleeveK = 1.14; s.bell = true; s.shoe = col(era >= 2 && F ? pk(P.kkot, id, 42) : '#b99a62');
    s.trims.push(['git', col('#fbfaf5')], ['goreum', F ? col(pk(P.goreum, id, 43)) : s.top.clone().multiplyScalar(0.86)]);
    if (summer && duty && FARM.test(a.jk || '')) { s.hat = 'straw'; s.hatCol = col('#d8c08a'); s.armBare = !F; }
  } else {
    const pal = era === 4 ? (F ? P.indF : P.ind) : era === 5 ? P.modern : era === 6 ? P.today : P.space;
    s.top = col(pk(pal, id, 4));
    s.bottom = col(era >= 5 ? pk(P.jeans, id, 6) : pk(P.ind, id, 6));
    if (F && hash(id, 10) < (era === 4 ? 0.6 : 0.35)) { s.bot = 'skirtS'; s.legBare = summer || hash(id, 11) < 0.3; s.bottom = col(pk(pal, id, 12)); }
    if (summer) {
      s.armBare = hash(id, 13) < 0.8;
      if (s.bot === 'pants' && (age < 14 || hash(id, 14) < (F ? 0.3 : 0.4))) { s.bot = 'shorts'; s.legBare = true; }
    }
    s.shoe = col(pk(era >= 5 ? P.shoe : P.shoeOld, id, 44)); s.sock = s.bot === 'skirtS' && !s.legBare ? col('#3a3336') : null;
    const plain = !winter && !school && !(duty && a.jk);
    if (plain && era >= 5) { const h = hash(id, 45); if (h < 0.24) s.trims.push(['stripe', col(pk(P.modern, id, 46))]); else if (h < 0.44 && !summer) s.trims.push(['hood', s.top.clone().multiplyScalar(0.9)]); }
    if (winter) { s.torso = 'coat'; s.trims.push(['front', SHADE]); if (hash(id, 47) < 0.5) s.trims.push(['scarf', col(pk(P.modern, id, 48))]); s.top = col(pk(P.winter, id, 15)); s.armBare = false; s.legBare = false; if (age < 40 && hash(id, 16) < 0.35) { s.hat = 'beanie'; s.hatCol = col(pk(P.modern, id, 17)); } }
    else if (season === '가을' && hash(id, 18) < 0.4) { s.torso = 'coat'; s.trims = [['front', SHADE]]; s.top = col(pk(P.winter, id, 19)).lerp(new THREE.Color('#c8b49a'), 0.35); }
    // 학생: 교복과 책가방
    if (school && age >= 7 && age < 19) {
      if (age >= 12) { s.top = col(era === 4 ? '#1b1b22' : '#26324f'); s.bottom = col(F ? '#3d4a63' : '#3a3f4a'); s.bot = F ? 'skirtS' : 'pants'; s.legBare = false; s.torso = winter ? 'coat' : 'torso'; s.armBare = summer; }
      s.pack = true; s.packCol = col(pk(P.pack, id, 20));
      if (age >= 12) s.trims.push(['shirt', col('#ffffff')], ['tie', col(F ? '#a63a46' : '#8a2f3b')]);
    }
    // 근무복
    if (duty && a.jk) {
      const j = a.jk;
      if (j === 'police') { s.top = col('#1f2a44'); s.bottom = col('#1f2a44'); s.hat = 'cap'; s.hatCol = col('#1f2a44'); s.torso = 'torso'; s.armBare = summer; s.trims = [['belt', col('#15171c')], ['tie', col('#11151f')]]; s.shoe = col('#15161a'); }
      else if (j === 'firefighter') { s.top = col('#3a3f45'); s.bottom = col('#3a3f45'); s.hat = 'hard'; s.hatCol = col('#c62828'); s.torso = 'coat'; s.armBare = false; s.trims = [['hivis', col('#f3e36a')]]; s.shoe = col('#1d1d1f'); }
      else if (j === 'soldier') { s.top = col('#4b5d3a'); s.bottom = col('#4b5d3a'); s.hat = 'cap'; s.hatCol = col('#3e4d30'); s.torso = 'torso'; s.trims = [['belt', col('#2c3323')]]; s.shoe = col('#2a241d'); s.hairStyle = F ? 'bun' : 'crop'; }
      else if (MEDIC.test(j)) { s.torso = 'coat'; s.top = col('#f7f7f5'); s.armBare = false; s.trims = [['shirt', col(pk(['#a9c7dd', '#7fb8ae', '#c7d5e6'], id, 49))]]; }
      else if (COOK.test(j)) { s.top = col('#f7f7f5'); s.hat = 'toque'; s.hatCol = col('#ffffff'); s.torso = 'torso'; s.armBare = false; s.trims = [['apron', col(pk(['#2f3a4a', '#a8433a', '#f0efe9'], id, 50))]]; }
      else if (SITE.test(j)) { s.top = col(hash(id, 21) < 0.5 ? '#f39c12' : '#c6e03a'); s.bottom = col('#3a3f4a'); s.hat = 'hard'; s.hatCol = col(hash(id, 22) < 0.7 ? '#f2c94c' : '#ffffff'); s.torso = 'torso'; s.bot = 'pants'; s.legBare = false; s.trims = [['hivis', col('#f4f6e6')]]; s.shoe = col('#6a4a2c'); }
      else if (OFFICE.test(j) && era >= 4 && !summer) { s.torso = 'coat'; s.top = col(pk(P.suit, id, 23)); s.bottom = s.top.clone(); s.armBare = false; if (s.bot === 'shorts') { s.bot = 'pants'; s.legBare = false; } s.shoe = col('#221d1a'); s.trims = [['shirt', col('#ffffff')]]; if (!F || hash(id, 51) < 0.25) s.trims.push(['tie', col(pk(P.tie, id, 52))]); }
      else if (FARM.test(j) && summer) { s.hat = 'straw'; s.hatCol = col('#d8c08a'); }
      else if (j === 'chef' || j === 'barista' || j === 'server') { s.top = col(j === 'barista' ? '#3b2e26' : '#f7f7f5'); s.trims = [['apron', col(j === 'barista' ? '#6b4a34' : '#26282c')]]; }
    }
  }
  // 아이: 밝은 옷 (원시 시대 아이는 여름엔 거의 벗고 다닌다), 어르신: 차분한 옷
  if (age < 13 && !school) {
    if (era <= 0) { if (summer || age < 6) { s.top = skin.clone(); s.armBare = true; } s.legBare = true; }
    else if (era <= 3) { if (!duty) s.top = col(pk(P.kidHan, id, 27)); }
    else if (!s.umbrella && s.torso !== 'coat') s.top = col(pk(P.kid, id, 27));
  }
  if (age >= 62 && era >= 1 && !duty && s.torso !== 'coat') s.top = col(pk(P.elder, id, 28)).lerp(s.top, 0.35);
  // 수염: 옛날일수록, 나이 들수록 많이 기른다
  if (!F && age >= 20) {
    const r = hash(id, 29), p = era <= 0 ? 0.6 : era <= 3 ? (age >= 30 ? 0.65 : 0.25) : era === 4 ? 0.3 : 0.12;
    if (r < p) s.beard = era >= 1 && era <= 3 && age >= 50 ? 'long' : r < p * 0.35 ? 'mous' : 'short';
  }
  // 지팡이: 일흔이 넘은 어르신 중 다수
  if (age >= 70 && hash(id, 31) < 0.65) s.cane = col(pk(P.cane, id, 32));
  if (rain && era >= 4) s.umbrella = col(pk(P.umbrella, id, 24));
  else if (rain && era >= 2 && hash(id, 25) < 0.5) { s.hat = s.hat || 'straw'; s.hatCol = s.hatCol || col('#c9b07a'); }
  // 안경: 근대부터, 나이 들수록 많이
  if (era >= 4 && age >= 7 && hash(id, 53) < (age > 55 ? 0.45 : 0.16)) s.glass = col(pk(['#1b1b1d', '#5a3b24', '#8b8f95'], id, 54));
  if (age < 5 && s.torso === 'torso') s.trims = s.trims.filter(x => x[0] === 'stripe');
  for (const x of s.trims) if (x[1] === SHADE) x[1] = (s.torso === 'coat' ? s.top : s.bottom).clone().multiplyScalar(0.8);
  if (s.torso !== 'coat') s.trims = s.trims.filter(x => x[0] !== 'front');
  // 플레이어가 고른 꾸밈: 머리 모양, 좋아하는 색 (원시 시대엔 머리띠와 구슬, 옷감이 생긴 뒤로는 윗옷. 일할 땐 근무복)
  if (a.lk?.hs && age >= 3 && !(s.hat === 'cap' && duty)) s.hairStyle = a.lk.hs === 'sangtu' && F ? 'jjok' : a.lk.hs;
  if (a.lk?.c != null && age < 1.3) s.top = col(FAV[a.lk.c] || FAV[0]);   // 아기는 옷 한 벌이 그 색
  if (a.lk?.c != null && age >= 1.3) {
    const c = col(FAV[a.lk.c] || FAV[0]);
    if (era <= 0) { s.band = c; s.trims = s.trims.filter(x => x[0] !== 'beads'); s.trims.push(['beads', c], ['sash', c]); }
    else if (era <= 3) { const g = s.trims.find(x => x[0] === 'goreum'); if (!duty) { if (F) s.bottom = c.clone(); else s.top = c.clone().lerp(col('#e8e0d0'), 0.35); } if (g) g[1] = F ? c.clone().lerp(col('#ffffff'), 0.35) : c; }
    else if (!duty && !(school && age >= 12)) { s.top = c.clone(); for (const x of s.trims) if (x[0] === 'hood' || x[0] === 'front') x[1] = c.clone().multiplyScalar(0.85); }
    else if (s.pack) s.packCol = c;
  }
  if (!s.shoe) s.shoe = col('#3a3029');
  if (!s.top) s.top = col('#cccccc');
  if (!s.bottom) s.bottom = col('#555555');
  return s;
}

// ── 그리기 ──
const WHITE = new THREE.Color(1, 1, 1);
const PAIRS = new Set(['thigh', 'shin', 'shoe', 'upper', 'fore', 'sleeve', 'bell', 'hand']);
const SKIN = new Set(['head', 'hand']), TWOSIDED = new Set(['skirtS', 'skirtL', 'robe', 'coat', 'umbrella', 'git', 'goreum', 'shirt', 'tie', 'apron', 'hood', 'scarf', 'pack', 'hivis', 'front', 'sash', 'band', 'hat_cap', 'hat_gat', 'hat_straw', 'hat_hard']);
const SNUG = new Set(['stripe', 'hivis', 'belt', 'apron', 'sash']);   // 홑옷·치마 위에 맞춰 뜬 장식
const FACE = new Set(['eyes', 'lash', 'shut', 'joy', 'brow', 'smile', 'calm', 'open', 'glass']);
const _glow = new THREE.Color();
export class People {
  constructor(parent) {
    this.parent = parent; this.cap = 0; this.m = {}; this.cache = new Map(); this.mats = null;
    this.M = Object.fromEntries(['up', 'tmp', 'r', 'out', 'head', 'hip', 'knee', 'sh', 'el', 'hold'].map(k => [k, new THREE.Matrix4()]));
  }
  ensure(n) {
    if (this.cap >= n && this.cap) return;
    for (const m of Object.values(this.m)) { this.parent.remove(m); m.dispose(); }
    this.m = {}; this.cap = Math.max(32, 2 ** Math.ceil(Math.log2(n + 1)));
    if (this.mats) return;
    const mat = (r, side = THREE.FrontSide) => new THREE.MeshStandardMaterial({ vertexColors: true, roughness: r, side });
    this.mats = {
      cloth: mat(0.88), cloth2: mat(0.88, THREE.DoubleSide), skin: mat(0.62), hair: mat(0.66, THREE.DoubleSide), face: mat(0.95, THREE.DoubleSide),
      blob: new THREE.MeshBasicMaterial({ color: 0x0c1018, transparent: true, opacity: 0.32, depthWrite: false }), pick: new THREE.MeshBasicMaterial({ visible: false }),
    };
  }
  /** 처음 쓰는 모양은 그때 만든다 (안 쓰는 옷·모자는 자리도 차지하지 않는다) */
  make(key) {
    const M = this.mats, lo = key[0] === '~', full = key, G = geos(lo); key = key.replace('~', '');
    const [kind, sub] = key.split('_');
    const geo = key === 'blob' ? new THREE.CircleGeometry(0.3, 14).rotateX(-Math.PI / 2).translate(0, 0.03, 0) : key === 'pick' ? new THREE.CapsuleGeometry(0.3, 1.1, 2, 6).translate(0, 0.9, 0) : sub ? G[kind][sub] : G[key];
    const mat = M[key] || (SKIN.has(key) ? M.skin : FACE.has(key) ? M.face : kind === 'hair' || kind === 'beard' ? M.hair : TWOSIDED.has(key) ? M.cloth2 : M.cloth);
    const im = new THREE.InstancedMesh(geo, mat, this.cap * (PAIRS.has(key) ? 2 : 1));
    im.count = 0; im.frustumCulled = false; im.visible = false; this.parent.add(im);
    return (this.m[full] = im);
  }
  begin() { for (const m of Object.values(this.m)) m.count = 0; }
  put(key, mat, color) {
    if (this.lo) key = '~' + key;
    const im = this.m[key] || this.make(key), i = im.count++;
    im.setMatrixAt(i, mat); im.setColorAt(i, this.glow && key !== 'pick' ? _glow.copy(color).multiplyScalar(this.glow) : color);
  }
  /** 옷차림 (바뀔 때만 다시 고른다) */
  spec(id, key, make) {
    const c = this.cache.get(id);
    if (c && c.key === key) return c.s;
    const s = make();
    this.cache.set(id, { key, s });
    if (this.cache.size > 4000) this.cache.clear();
    return s;
  }
  /** 몸통에 붙은 장식들 */
  trims(up, s) {
    const { out, r } = this.M, thin = s.torso === 'torso' ? 0.925 : 1;   // 장식은 외투 겉에 맞춰 떴으므로 홑옷이면 그만큼 줄인다
    out.copy(up).multiply(r.makeScale(s.wide * s.build * thin, 1, s.build * thin));
    for (const [k, c] of s.trims) if (!SNUG.has(k)) this.put(k, out, c);
    const w = s.bot === 'skirtS' ? 1.01 : s.wide;   // 치마를 입었으면 치마허리에 맞춘다
    out.copy(up).multiply(r.makeScale(w * s.build, 1, s.build * (w > 1 ? 1.02 : 1)));
    for (const [k, c] of s.trims) if (SNUG.has(k)) this.put(k, out, c);
  }
  /** 팔 하나. a: 앞뒤(앞이 -), z: 옆으로 벌림, e: 팔꿈치 굽힘(-) → el 에 아래팔 자리를 남긴다 */
  arm(up, s, sx, a, z, e, armK, det) {
    const { sh, el, out, r, tmp } = this.M, w = s.sleeveK, fat = 0.5 + s.build * 0.5;
    sh.copy(up).multiply(tmp.makeTranslation(sx * ARM_X * s.wide * s.build, SHOULDER, 0)).multiply(r.makeRotationZ(sx * z)).multiply(tmp.makeRotationX(a));
    const bare = s.armBare, k = (bare ? 0.86 : w) * fat;
    out.copy(sh).multiply(r.makeScale(k, armK, k)); this.put('upper', out, bare ? s.skin : s.top);
    if (bare && !s.noSleeve) { out.copy(sh).multiply(r.makeScale(fat, armK, fat)); this.put('sleeve', out, s.top); }
    el.copy(sh).multiply(tmp.makeTranslation(0, -UPARM * armK, 0)).multiply(r.makeRotationX(e));
    out.copy(el).multiply(r.makeScale(k, armK, k)); this.put(s.bell && !bare ? 'bell' : 'fore', out, bare ? s.skin : s.top);
    if (det) { out.copy(el).multiply(r.makeScale(1, armK, 1)); this.put('hand', out, s.skin); }
  }
  /** 다리 하나. a: 엉덩이(앞이 -), k: 무릎 굽힘(+), f: 발목 */
  leg(base, s, x, y, z, a, k, legK, det) {
    const { hip, knee, out, r, tmp } = this.M, b = s.build, shin = s.legBare ? 0.84 : s.pantK, th = s.legBare && s.bot !== 'shorts' ? 0.86 : s.pantK;
    hip.copy(base).multiply(tmp.makeTranslation(x, y, z)).multiply(r.makeRotationX(a));
    out.copy(hip).multiply(tmp.makeScale(b * th, legK, b * th)); this.put('thigh', out, s.legBare && s.bot !== 'shorts' ? s.skin : s.bottom);
    knee.copy(hip).multiply(tmp.makeTranslation(0, -THIGH * legK, 0)).multiply(r.makeRotationX(k));
    out.copy(knee).multiply(tmp.makeScale(b * shin, legK, b * shin)); this.put('shin', out, s.legBare ? s.skin : s.sock || s.bottom);
    if (det) { const g = 0.4 + legK * 0.6; out.copy(knee).multiply(tmp.makeTranslation(0, -SHIN * (legK - g), 0)).multiply(r.makeScale(g, g, g)); this.put('shoe', out, s.shoe); }
  }
  /**
   * base: 발 위치·방향·키 (Matrix4), s: 옷차림,
   * pose: { walk, run, t(초), id, age, talk, work, play, wave(손 흔들기 0~1), look(고개를 돌릴 각), det: 0 멀리 · 1 보통 · 2 얼굴까지 }
   */
  add(base, s, pose) {
    const { up, tmp, r, out, head, el, hold } = this.M, { age, id, t } = pose, det = pose.det ?? 2;
    this.lo = false; this.put('pick', base, s.skin); this.put('blob', base, WHITE);
    this.lo = det === 0;   // 멀리 있는 사람은 성긴 모양으로
    // 아기: 멈춰 있으면 앉고, 움직이면 긴다
    if (age < 1.3) return this.baby(base, s, pose, det);
    const legK = s.legK || 1, armK = s.armK || 1, kid = age < 12, old = age > 65, walk = pose.walk, run = pose.run;
    const ph = t * (run ? 12 : old ? 5.6 : kid ? 9.5 : 7.6) + id * 1.7, amp = walk ? (run ? 0.85 : old ? 0.28 : kid ? 0.55 : 0.47) : 0, sn = Math.sin(ph), wob = Math.sin(t * 0.9 + id * 2.3);
    // 몸통: 두 발이 벌어지면 낮아지고, 어깨는 발과 엇갈려 돈다. 어르신은 등이 굽는다. 서 있으면 숨 쉬듯 좌우로 흔들린다
    const stoop = age > 74 ? 0.24 : age > 66 ? 0.13 : age > 58 ? 0.05 : 0;
    const dip = walk ? (Math.cos(amp * sn) - 1) * HIP * legK * 0.75 + (run ? Math.abs(Math.cos(ph)) * 0.05 : kid ? Math.abs(Math.cos(ph)) * 0.025 : 0) : 0, hipY = HIP * legK + dip;
    const lean = stoop + (run ? 0.2 : walk ? 0.05 : 0) + (pose.work ? 0.16 + 0.1 * Math.sin(t * 7 + id) : 0), sway = walk ? sn * 0.035 : wob * 0.018;
    up.copy(base).multiply(tmp.makeTranslation(walk ? 0 : wob * 0.008, hipY, 0)).multiply(r.makeRotationY(walk ? sn * 0.12 : 0)).multiply(tmp.makeRotationX(lean)).multiply(r.makeRotationZ(sway)).multiply(tmp.makeTranslation(0, -HIP, 0));
    // 다리: 앞으로 내딛는 동안 무릎을 굽힌다
    for (const sx of [-1, 1]) {
      const q = sx < 0 ? ph : ph + Math.PI, sw = Math.max(0, Math.cos(q + 0.45));
      const a = walk ? -amp * Math.sin(q) - (run ? 0.18 : 0.06) - sw * amp * 0.35 : pose.play ? -0.25 - 0.2 * Math.sin(t * 6 + id) : sx * 0.012, k = walk ? 0.1 + sw ** 1.3 * (run ? 1.5 : amp * 1.75) : pose.play ? 0.5 + 0.4 * Math.sin(t * 6 + id) : 0.02 + (old ? 0.08 : 0);
      this.leg(base, s, sx * 0.072 * s.build, hipY, 0, a, k, legK, det);
    }
    // 몸통과 옷
    out.copy(up).multiply(tmp.makeScale(s.wide * s.build, 1, s.build)); this.put(s.torso, out, s.top);
    if (s.bot === 'skirtS' || s.bot === 'skirtL') { const l = s.bot === 'skirtL' ? legK : 0.4 + 0.6 * legK, k = 1 + (walk ? 0.04 : 0); out.copy(base).multiply(tmp.makeTranslation(0, hipY, 0)).multiply(r.makeRotationY(walk ? -sn * 0.1 : 0)).multiply(tmp.makeRotationZ(walk ? sn * 0.03 : wob * 0.01)).multiply(r.makeScale(s.build * k, l, s.build * k * (walk ? 1.07 : 1))).multiply(tmp.makeTranslation(0, -HIP, 0)); this.put(s.bot, out, s.bottom); }
    if (s.pack) { out.copy(up).multiply(tmp.makeScale(s.wide * s.build, 1, s.build)); this.put('pack', out, s.packCol); }
    if (det && s.trims.length) this.trims(up, s);
    // 팔: 걸을 땐 다리와 엇갈려, 말할 땐 손짓, 일할 땐 망치질, 우산을 든 손은 위로, 지팡이 짚은 손은 앞으로
    const wv = pose.wave || 0;
    for (const sx of [-1, 1]) {
      const q = sx < 0 ? ph : ph + Math.PI, fw = Math.sin(q);
      let a = walk ? fw * amp * (run ? 1 : 0.8) : 0.02 + wob * 0.02, z = (kid ? 0.16 : 0.1) + (s.bell ? 0.05 : 0), e = walk ? (run ? -1.45 : -0.28 - Math.max(0, -fw) * 0.35) : -0.14;
      if (pose.talk) { const g = Math.sin(t * (2.6 + sx * 0.5) + id + sx); a = -0.3 - 0.22 * g; e = -1.05 - 0.45 * Math.sin(t * 3.4 + id * 1.3 - sx); z = 0.12 + 0.1 * g; }
      if (pose.play) { a = -0.15; z = 2.35 + Math.sin(t * 9 + id + sx) * 0.25; e = -0.2; }
      if (pose.work) { a = sx > 0 ? -1.15 + Math.sin(t * 7 + id) * 0.75 : -0.75; e = sx > 0 ? -0.95 + Math.sin(t * 7 + id - 0.5) * 0.45 : -0.6; }
      if (s.umbrella && sx < 0) { a = -0.42; e = -1.5; z = 0.02; }
      if (s.cane && sx > 0) { a = -0.38 - (walk ? sn * 0.1 : 0); e = -0.42; z = 0.12; }
      if (wv && sx > 0) { a = mix(a, -0.25, wv); z = mix(z, 2.35 + Math.sin(t * 9) * 0.1, wv); e = mix(e, 0, wv); }
      this.arm(up, s, sx, a, z, e, armK, det);
      if (sx > 0 && pose.work && det) { hold.copy(el).multiply(tmp.makeTranslation(0, -(FORE + 0.035) * armK, 0)); this.put('hammer', hold, WHITE); }
      if (s.umbrella && sx < 0 || s.cane && sx > 0 && !wv) {   // 손에 든 것은 늘 곧게 선다
        hold.copy(el).multiply(tmp.makeTranslation(0, -(FORE + 0.035) * armK, 0));
        const px = hold.elements[12], py = hold.elements[13], pz = hold.elements[14], h = py - base.elements[13], sy = Math.hypot(base.elements[4], base.elements[5], base.elements[6]) || 1;
        out.copy(base).setPosition(px, py, pz);
        if (sx < 0) this.put('umbrella', out, s.umbrella); else { out.multiply(tmp.makeRotationX(-0.1)).multiply(r.makeScale(1, h / sy, 1)); this.put('cane', out, s.cane); }
      }
    }
    // 머리 (아이는 머리가 크다): 서 있으면 이따금 둘레를 보고, 말할 땐 끄덕인다
    const hk = age < 3 ? 1.4 : age < 13 ? 1.37 - (age - 3) * 0.024 : age < 18 ? 1.12 - (age - 13) * 0.02 : 1.02;
    const idle = walk ? 0 : Math.sin(t * 0.31 + id * 1.9) * smooth(Math.abs(Math.sin(t * 0.17 + id)) * 2 - 0.7) * 0.6, yaw = pose.look != null ? clamp(pose.look, -1.2, 1.2) : idle, nod = pose.talk ? Math.sin(t * 2.9 + id) * 0.07 : pose.wave ? -0.06 : 0;
    head.copy(up).multiply(tmp.makeTranslation(0, NECK, 0)).multiply(r.makeRotationY(yaw)).multiply(tmp.makeRotationX(nod - lean * 0.75)).multiply(r.makeRotationZ(pose.talk ? wob * 0.09 : wob * 0.03 + wv * 0.1)).multiply(tmp.makeScale(hk, hk, hk)).multiply(r.makeTranslation(0, -NECK, 0));
    this.drawHead(head, s, pose, det);
  }
  drawHead(head, s, pose, det) {
    this.put('head', head, s.skin);
    const hs = s.hat && s.hat !== 'gat' && s.hat !== 'straw' && /curly|perm|bun|sangtu|side/.test(s.hairStyle) ? 'crop' : s.hairStyle;
    if (hs) this.put('hair_' + hs, head, s.hairCol);
    if (s.beard) this.put('beard_' + s.beard, head, s.hairCol);
    if (s.hat) this.put('hat_' + s.hat, head, s.hatCol);
    if (hs === 'braid' && det) this.put('daenggi', head, s.ribbon);
    if (s.band && !s.hat && det) this.put('band', head, s.band);
    if (det < 2) return;
    const { t, id } = pose, joy = pose.joy || pose.play || pose.wave > 0.3 || pose.talk && Math.sin(t * 0.7 + id * 3) > 0.55, blink = (t + id * 0.37) % 3.9 < 0.13;
    this.put(joy ? 'joy' : blink ? 'shut' : 'eyes', head, WHITE);
    if (s.lash && !joy && !blink) this.put('lash', head, WHITE);
    this.put('brow', head, s.browCol);
    this.put(pose.play || pose.joy || pose.wave > 0.3 || pose.talk && Math.sin(t * 8.5 + id) + Math.sin(t * 5.3 + id * 2) > 0.2 ? 'open' : s.calm ? 'calm' : 'smile', head, WHITE);
    if (s.glass) this.put('glass', head, s.glass);
  }
  /** 아기: 엉덩이를 땅에 붙이고 앉아 있거나, 손발로 긴다 */
  baby(base, s, pose, det) {
    const { up, tmp, r, head } = this.M, crawl = pose.walk, ph = pose.t * 7 + pose.id, b = s.build, wob = Math.sin(pose.t * 1.6 + pose.id), hipY = crawl ? 0.36 : 0.13;
    up.copy(base).multiply(tmp.makeTranslation(0, hipY, 0)).multiply(r.makeRotationX(crawl ? 1.3 : 0.06)).multiply(tmp.makeRotationZ(crawl ? Math.sin(ph) * 0.06 : wob * 0.05)).multiply(r.makeScale(1, 0.86, 1)).multiply(tmp.makeTranslation(0, -HIP, 0));
    this.M.out.copy(up).multiply(tmp.makeScale(b * 1.12, 1, b * 1.2)); this.put('torso', this.M.out, s.top);
    for (const sx of [-1, 1]) {
      const q = Math.sin(ph + (sx > 0 ? Math.PI : 0));
      this.leg(base, s, sx * 0.095, hipY, crawl ? -0.02 : 0.03, crawl ? -0.05 + q * 0.3 : -1.35 - wob * 0.05 * sx, crawl ? 1.5 : 0.35, 0.56, det);
      this.arm(up, s, sx, crawl ? -1.35 - q * 0.35 : -0.75 + Math.sin(pose.t * 2.3 + pose.id + sx) * 0.3, 0.16, crawl ? -0.1 : -0.5, 0.86, det);
    }
    head.copy(up).multiply(tmp.makeTranslation(0, NECK, 0)).multiply(r.makeRotationX(crawl ? -1.05 : 0)).multiply(tmp.makeRotationY(pose.look != null ? clamp(pose.look, -1, 1) : wob * 0.25)).multiply(r.makeScale(1.42, 1.6, 1.42)).multiply(tmp.makeTranslation(0, -NECK, 0));
    this.drawHead(head, s, pose, det);
  }
  end() {
    if (this.m.pick) this.m.pick.boundingSphere = null;   // 사람이 옮겨 다니니 고를 때마다 다시 잰다
    for (const m of Object.values(this.m)) {
      m.visible = m.count > 0; if (!m.count) continue;
      // 쓴 만큼만 올린다
      m.instanceMatrix.clearUpdateRanges(); m.instanceMatrix.addUpdateRange(0, m.count * 16); m.instanceMatrix.needsUpdate = true;
      if (m.instanceColor) { m.instanceColor.clearUpdateRanges(); m.instanceColor.addUpdateRange(0, m.count * 3); m.instanceColor.needsUpdate = true; }
    }
  }
  dispose() { for (const m of Object.values(this.m)) { this.parent.remove(m); m.dispose(); } this.m = {}; this.cap = 0; }
}
