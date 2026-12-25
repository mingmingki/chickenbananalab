// 땅바닥의 겉면: 풀밭 · 맨흙 · 자갈 · 돌길 · 보도블록 · 아스팔트 · 밭과 논.
// 결 그림은 처음 한 번 그래픽 카드로 그린다 (내려받는 그림이 없다). 한 장에 기울기(R·G) · 높이(B) · 알맹이마다의 색(A)이 들어 있어,
// 돌 하나·풀잎 하나가 햇빛을 받아 입체로 보인다. 바닥끼리 만나는 가장자리는 흐리게 번지지 않고, 돌과 흙과 풀이 들쭉날쭉 맞물린다.
import * as THREE from 'three';
import { Pass, NOISE, floatOK } from './groundtex.js';

const S = 1024;
// per 칸마다 되풀이되는 난수 · 구름무늬
const LIB = `${NOISE} varying vec2 vUv;
  vec2 hp(vec2 p, float per) { p = mod(p, per); vec3 q = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973)); q += dot(q, q.yzx + 33.33); return fract((q.xx + q.yz) * q.zy); }
  float fb(vec2 q, float g) { float v = 0.0, a = 0.5; for (int i = 0; i < 6; i++) { v += a * noised(q).x; q = M * q + vec2(2.0, 5.0); a *= g; } return v; }
  // 돌멩이: 칸마다 하나씩, much 만큼만 (x = 높이, y = 돌마다의 색)
  vec2 stones(vec2 uv, float per, float much, float r0, float r1) {
    vec2 q = uv * per, i = floor(q), f = q - i; vec2 best = vec2(0.0, 0.5);
    for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) { vec2 g = vec2(float(x), float(y)), a = hp(i + g, per), b = hp(i + g + 31.0, per);
      if (b.y > much) continue;
      vec2 d = g + 0.15 + a * 0.7 - f; float an = b.x * 6.283, c = cos(an), n = sin(an); d = vec2(d.x * c - d.y * n, (d.x * n + d.y * c) * (1.0 + a.x * 0.7));
      float rad = mix(r0, r1, fract(b.x * 7.3 + a.y)), t = 1.0 - pow(length(pow(abs(d) / rad, vec2(2.6))), 1.3);
      if (t > 0.0) { float h = pow(t, 0.42) * (0.55 + 0.45 * rad / r1); if (h > best.x) best = vec2(h, fract(a.x * 5.1 + b.x)); } }
    return best; }
`;
const DRAW = {
  // 풀밭 (5m): 저마다 누운 풀잎이 겹겹이
  grass: { k: 3.0, P: 5, f: `
    float best = 0.0, id = 0.5;
    for (int L = 0; L < 4; L++) { float per = 34.0 + float(L) * 9.0; vec2 q = vUv * per, i = floor(q), f = q - i;
      for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) { vec2 g = vec2(float(x), float(y)), a = hp(i + g + float(L) * 7.0, per), b = hp(i + g + 41.0 + float(L) * 3.0, per);
        vec2 v = f - g - a; float an = b.x * 6.283, len = 0.5 + 0.45 * b.y; vec2 d = vec2(cos(an), sin(an)), n = vec2(-d.y, d.x);
        float t = clamp(dot(v, d) / len, 0.0, 1.0); vec2 o = v - d * t * len - n * (a.x - 0.5) * 0.45 * t * t;
        float w = 0.115 * (1.0 - t * 0.8), h = (1.0 - smoothstep(w * 0.35, w, length(o))) * (0.30 + 0.70 * t) * (0.55 + 0.15 * float(L));
        if (h > best) { best = h; id = fract(b.y * 3.7 + a.y); } } }
    float bg = fb(vUv * P * 2.0, 0.6);
    h = max(best, 0.10 + bg * 0.16); id2 = best > 0.05 ? id : 0.35 + bg * 0.4;` },
  // 맨흙 (4m): 다져진 흙, 잔돌, 실금
  soil: { k: 5.0, P: 6, f: `
    float n = fb(vUv * P, 0.62), m = fb(vUv * P * 4.0 + 3.0, 0.6); vec2 s1 = stones(vUv, 46.0, 0.16, 0.16, 0.42), s2 = stones(vUv + 0.37, 96.0, 0.30, 0.2, 0.44);
    float crack = smoothstep(0.035, 0.0, abs(noised(vUv * P * 2.0 + 1.0).x + m * 0.12)) * smoothstep(0.0, 0.25, n);
    h = 0.34 + n * 0.32 + m * 0.24 - crack * 0.10; id2 = 0.28 + n * 0.35 + m * 0.25;
    if (s2.x > 0.0) { h = max(h, 0.40 + s2.x * 0.18); id2 = mix(id2, 0.45 + s2.y * 0.35, 0.8); }
    if (s1.x > 0.0) { h = max(h, 0.42 + s1.x * 0.40); id2 = 0.62 + s1.y * 0.38; }` },
  // 자갈 (3m): 크고 작은 조약돌
  gravel: { k: 2.6, P: 6, f: `
    vec2 a = stones(vUv, 40.0, 0.92, 0.34, 0.62), b = stones(vUv + 0.21, 66.0, 1.0, 0.36, 0.60), c = stones(vUv + 0.43, 104.0, 1.0, 0.4, 0.62);
    float g = fb(vUv * P * 5.0, 0.6);
    h = 0.10 + g * 0.08; id2 = 0.2; if (c.x * 0.42 > h) { h = c.x * 0.42; id2 = c.y; } if (b.x * 0.66 > h) { h = b.x * 0.66; id2 = b.y; } if (a.x * 0.95 > h) { h = a.x * 0.95; id2 = a.y; }
    h += g * 0.05;` },
  // 돌길 (6m): 손으로 놓은 네모 둥근 돌, 줄은 맞되 크기와 자리가 저마다 다르다
  cobble: { k: 3.4, P: 6, f: `
    float per = 26.0; vec2 q = vUv * per; q += vec2(noised(vUv * P).x, noised(vUv * P + 2.0).x) * 0.55; vec2 i = floor(q), f = q - i; float d1 = 9.0, d2 = 9.0; vec2 cid = vec2(0.0);
    for (int y = -1; y <= 1; y++) for (int x = -2; x <= 2; x++) { vec2 g = vec2(float(x), float(y)), c = i + g, r = hp(c, per); vec2 v = g + 0.5 + (r - 0.5) * vec2(0.42, 0.26) + vec2(0.5 * mod(c.y, 2.0), 0.0) - f;
      v = abs(v) * vec2(0.92, 1.0); float d = pow(pow(v.x, 3.2) + pow(v.y, 3.2), 1.0 / 3.2); if (d < d1) { d2 = d1; d1 = d; cid = c; } else if (d < d2) d2 = d; }
    float e = d2 - d1, g = fb(vUv * P * 6.0, 0.62), dome = 1.0 - d1 * d1 * 1.3; vec2 r = hp(cid + 77.0, per);
    float st = smoothstep(0.05, 0.26, e); h = mix(0.12 + g * 0.10, 0.50 + 0.34 * dome + (r.x - 0.5) * 0.16 + g * 0.10, st); id2 = mix(0.0, 0.15 + r.y * 0.85, step(0.10, e));` },
  // 보도블록 (3.2m): 40×20cm, 엇갈려 깐다
  paver: { k: 2.4, P: 6, f: `
    vec2 q = vUv * vec2(8.0, 16.0); q.x += 0.5 * mod(floor(q.y), 2.0); vec2 i = floor(q), f = q - i, m = min(f, 1.0 - f) * vec2(0.4, 0.2); float e = min(m.x, m.y), g = fb(vUv * P * 8.0, 0.65); vec2 r = hp(vec2(mod(i.x, 8.0), i.y), 16.0);
    h = mix(0.18, 0.72 + (r.x - 0.5) * 0.07, smoothstep(0.002, 0.014, e)) + g * 0.10; id2 = e < 0.004 ? 0.0 : 0.2 + r.y * 0.8;` },
  // 아스팔트 (4m): 골재 알갱이, 실금
  asphalt: { k: 2.6, P: 6, f: `
    vec2 a = stones(vUv, 150.0, 0.8, 0.3, 0.6), b = stones(vUv + 0.3, 230.0, 1.0, 0.4, 0.62); float g = fb(vUv * P, 0.55), c = smoothstep(0.012, 0.0, abs(noised(vUv * P * 0.5 + 2.0).x + fb(vUv * P * 3.0, 0.6) * 0.10)) * smoothstep(0.05, 0.3, g);
    h = 0.42 + max(a.x * 0.20, b.x * 0.12) + g * 0.14 - c * 0.45; id2 = a.x > 0.25 ? a.y : 0.30 + b.y * 0.2; id2 *= 1.0 - c * 0.8;` },
};

/** 결 그림들. 반환: { grass, soil, gravel, cobble, paver, asphalt, nse } */
export function makeSurfaceTextures(renderer, nse) {
  const half = floatOK(renderer) ? THREE.HalfFloatType : THREE.UnsignedByteType;
  const rt = (type, mip) => {
    const r = new THREE.WebGLRenderTarget(S, S, { type, depthBuffer: false, generateMipmaps: mip, minFilter: mip ? THREE.LinearMipmapLinearFilter : THREE.LinearFilter, magFilter: THREE.LinearFilter, wrapS: THREE.RepeatWrapping, wrapT: THREE.RepeatWrapping, anisotropy: 8 });
    r.texture.colorSpace = THREE.NoColorSpace; return r;
  };
  const tmp = rt(half, false), u = { T: { value: tmp.texture }, k: { value: 1 } }, out = { nse };
  const slope = new Pass(`uniform sampler2D T; uniform float k; varying vec2 vUv;
    void main() { float d = 1.0 / ${S}.0; vec4 c = texture2D(T, vUv);
      float hx = texture2D(T, vUv + vec2(d, 0.0)).r - texture2D(T, vUv - vec2(d, 0.0)).r, hy = texture2D(T, vUv + vec2(0.0, d)).r - texture2D(T, vUv - vec2(0.0, d)).r;
      gl_FragColor = vec4(clamp(vec2(hx, hy) * k + 0.5, 0.0, 1.0), clamp(c.r, 0.0, 1.0), clamp(c.g, 0.0, 1.0)); }`, u);
  for (const [name, d] of Object.entries(DRAW)) {
    const p = new Pass(`${LIB} void main() { float h = 0.0, id2 = 0.5; ${d.f} gl_FragColor = vec4(h, id2, 0.0, 1.0); }`, { P: { value: d.P } }), r = rt(THREE.UnsignedByteType, true);
    p.render(renderer, tmp); u.k.value = d.k; slope.render(renderer, r); p.dispose(); out[name] = r.texture;
  }
  tmp.dispose(); slope.dispose();
  return out;
}

const lin = h => { const c = new THREE.Color(h); return `vec3(${c.r.toFixed(4)}, ${c.g.toFixed(4)}, ${c.b.toFixed(4)})`; };
// 겉면마다: 결 그림 · 한 장이 덮는 넓이(m) · 틈새/어두운 알/밝은 알 색 · 울퉁불퉁함 · 가장자리가 들쭉날쭉한 정도 · 눈이 쌓이는 정도
const KIND = {
  trail: { tex: 'soil', m: 4, gap: '#6b5636', a: '#927a53', b: '#b7a27a', bump: 1.5, edge: 1.0, snow: 0.95 },
  dirt: { tex: 'soil', m: 4, gap: '#66512f', a: '#8d744e', b: '#b39d74', bump: 1.7, edge: 1.0, snow: 0.9, rut: 1 },
  mud: { tex: 'soil', m: 4, gap: '#4d3b24', a: '#725a39', b: '#94805d', bump: 2.2, edge: 0.9, snow: 0.8 },
  yard: { tex: 'soil', m: 4, gap: '#8a744f', a: '#ab946b', b: '#c6b38b', bump: 1.1, edge: 0.8, snow: 0.95 },
  court: { tex: 'gravel', m: 3, gap: '#7d7566', a: '#a19a8b', b: '#c4bdae', bump: 1.0, edge: 0.7, snow: 0.95 },
  gravel: { tex: 'gravel', m: 3, gap: '#5f5748', a: '#857e71', b: '#b5afa2', bump: 1.5, edge: 0.9, snow: 0.85, rut: 0.7 },
  cobble: { tex: 'cobble', m: 6, gap: '#4b4433', a: '#77726a', b: '#a6a095', bump: 1.9, edge: 0.55, snow: 0.8 },
  walk: { tex: 'paver', m: 3.2, gap: '#7c766c', a: '#aba599', b: '#c6c0b4', bump: 1.0, edge: 0.12, snow: 0.7 },
  paver: { tex: 'paver', m: 3.2, gap: '#7c766c', a: '#aba599', b: '#c6c0b4', bump: 1.0, edge: 0, snow: 0.6 },
  asphalt: { tex: 'asphalt', m: 4, gap: '#1f2124', a: '#393c41', b: '#56595e', bump: 0.9, edge: 0, snow: 0.35, wheel: 1 },
  curb: { tex: 'asphalt', m: 3, gap: '#7f7a70', a: '#b1aca1', b: '#c8c3b9', bump: 0.6, edge: 0, snow: 0.4, uvm: 1 },
  pad: { tex: 'soil', m: 4, gap: '#5f4e33', a: '#86734f', b: '#a7946f', bump: 1.3, edge: 0.9, snow: 0.9 },
  slab: { tex: 'asphalt', m: 3, gap: '#6d6b67', a: '#96938d', b: '#aeaba4', bump: 0.6, edge: 0.25, snow: 0.8 },
  lawn: { tex: 'grass', m: 5, gap: '#435a20', a: '#6b8a3a', b: '#97ac56', bump: 1.0, edge: 0.7, snow: 0.95 },
  garden: { tex: 'soil', m: 4, gap: '#3d2f1c', a: '#5f4a2f', b: '#7d6748', bump: 1.8, edge: 0.6, snow: 0.95, crop: 1 },
  field: { tex: 'soil', m: 4, gap: '#4a3a22', a: '#6d5736', b: '#8e7751', bump: 1.8, edge: 0.7, snow: 1, crop: 1 },
  paddy: { tex: 'soil', m: 4, gap: '#3f3522', a: '#5d5034', b: '#7a6c4b', bump: 1.4, edge: 0.6, snow: 1, crop: 2 },
};
export const isSurface = k => !!KIND[k];

/**
 * 겉면 재질. env: { T: 결 그림들, ax: { east, up, south }, snow: {value} }
 * 꼭짓점 색(rgba): rgb = 밝기 얼룩(밭은 작물 색), a = 가장자리(0)에서 안쪽(1)까지. uv = [길을 따라 간 거리 m, 길 폭 방향 0~1 (길이 아니면 9)] — 밭은 이랑 방향으로 돌린 자리(m)
 */
export function surfaceMat(kind, env, { grow = 0.8, wet = 0 } = {}) {
  const K = KIND[kind], solid = !K.edge;
  const mat = new THREE.MeshStandardMaterial({ roughness: kind === 'asphalt' ? 0.9 : 1, transparent: !solid, depthWrite: solid, vertexColors: !solid });
  mat.onBeforeCompile = sh => {
    Object.assign(sh.uniforms, { sT: { value: env.T[K.tex] }, gT: { value: env.T.grass }, nT: { value: env.T.nse }, uSnow: env.snow, uE: { value: env.ax.east }, uS: { value: env.ax.south }, uGrow: { value: grow }, uWet: { value: wet } });
    sh.vertexShader = 'varying vec2 vWp; varying vec2 vRd;\n' + sh.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n  vWp = position.xz; vRd = uv;');
    sh.fragmentShader = `varying vec2 vWp; varying vec2 vRd; uniform sampler2D sT; uniform sampler2D gT; uniform sampler2D nT; uniform float uSnow; uniform vec3 uE; uniform vec3 uS; uniform float uGrow; uniform float uWet;\n` + sh.fragmentShader
      .replace('#include <color_fragment>', '')
      .replace('#include <map_fragment>', `
      vec2 sp = ${K.uvm ? 'vRd' : 'vWp'};
      vec4 s = texture2D(sT, sp / ${K.m.toFixed(2)}), n1 = texture2D(nT, vWp / 53.0), n2 = texture2D(nT, mat2(0.6, -0.8, 0.8, 0.6) * vWp / 11.0);
      ${K.tex === 'soil' || K.tex === 'asphalt' ? `{ vec4 q = texture2D(sT, mat2(0.8, 0.6, -0.6, 0.8) * sp / ${(K.m * 2.7).toFixed(2)}); s = mix(s, q, smoothstep(0.42, 0.58, n2.g) * 0.6); }` : ''}
      vec2 gd = (s.xy - 0.5) * ${(K.bump).toFixed(2)};
      float tone = s.a, hs2 = s.b, water = 0.0;
      vec3 col = mix(${lin(K.a)}, ${lin(K.b)}, clamp(tone + (n1.r - 0.5) * 0.5, 0.0, 1.0));
      col = mix(${lin(K.gap)}, col, smoothstep(0.10, 0.46, hs2));
      col *= 0.90 + (n1.g - 0.5) * 0.34 + (n2.r - 0.5) * 0.26 + 0.12 * hs2;
      ${K.rut ? `if (vRd.y < 2.0) { float wb = (texture2D(nT, vec2(vRd.x / 61.0, 0.3)).r - 0.5) * 0.16, ry = vRd.y + wb, on = smoothstep(0.30, 0.62, texture2D(nT, vec2(vRd.x / 37.0, vRd.y * 0.3)).g + 0.12);
        float a = (ry - 0.31) / 0.075, b = (ry - 0.69) / 0.075, r = (exp(-a * a) + exp(-b * b)) * on * ${K.rut.toFixed(2)}; col *= 1.0 - r * 0.30; col = mix(col, ${lin(K.gap)}, r * 0.22); tone -= r * 0.3;
        float mid = exp(-pow((ry - 0.5) / 0.07, 2.0)) * smoothstep(0.52, 0.64, n2.g + (s.b - 0.4) * 0.3) * ${kind === 'dirt' ? '1.0' : '0.5'}; vec4 g = texture2D(gT, vWp / 3.7); col = mix(col, mix(vec3(0.05, 0.085, 0.018), vec3(0.17, 0.22, 0.06), g.b * 1.2), mid * smoothstep(0.1, 0.3, g.b)); }` : ''}
      ${K.wheel ? `{ float a = abs(abs(vRd.y - 0.5) - 0.25); col *= 1.0 - 0.13 * exp(-pow((a - 0.09) / 0.045, 2.0)) + 0.05 * exp(-pow(a / 0.03, 2.0)); col *= 1.0 - 0.22 * smoothstep(0.42, 0.5, abs(vRd.y - 0.5)) * n2.b; }` : ''}
      ${kind === 'cobble' ? `{ float moss = smoothstep(0.50, 0.66, n2.g * 0.6 + n1.r * 0.4) * (1.0 - smoothstep(0.22, 0.44, hs2)); col = mix(col, vec3(0.055, 0.080, 0.022), moss * 0.8); }` : ''}
      ${kind === 'lawn' ? `{ vec4 q = texture2D(sT, mat2(0.8, 0.6, -0.6, 0.8) * vWp / 11.0); col *= 0.62 + 0.55 * q.b + 0.45 * hs2; }` : ''}
      ${K.crop === 1 ? `{ float row = vRd.y / 1.15 + (texture2D(nT, vRd / 90.0).r - 0.5) * 3.0, c = cos(row * 6.2832), px = fwidth(row); float seen = 1.0 - smoothstep(0.35, 0.9, px); c *= seen;
        vec4 g = texture2D(gT, vWp / 2.1), g2 = texture2D(gT, mat2(0.6, -0.8, 0.8, 0.6) * vWp / 5.3); float leaf = max(g.b, g2.b * 0.9);
        col *= 0.86 + 0.20 * c; float cov = smoothstep(0.0, 0.22, uGrow * 1.25 - 0.42 + c * 0.42 * (1.15 - uGrow * 0.55) + (leaf - 0.42) * 0.7 + (n2.r - 0.5) * 0.5) * step(0.02, uGrow);
        col = mix(col, vColor.rgb * (0.42 + 1.05 * leaf) * (0.80 + 0.26 * c) * (0.72 + 0.56 * n2.r) * (0.86 + 0.28 * n1.g), cov); gd = mix(gd, (g.xy - 0.5) * 1.2, cov); }` : ''}
      ${K.crop === 2 ? `{ vec2 w = vec2(texture2D(nT, vRd / 120.0).r, texture2D(nT, vRd / 120.0 + 0.37).g) - 0.5; vec2 q = (vRd + w * 16.0) / vec2(27.0, 13.0); q.x += 0.43 * mod(floor(q.y), 2.0); vec2 f = abs(fract(q) - 0.5), m = (0.5 - f) * vec2(27.0, 13.0); float bund = 1.0 - smoothstep(0.45, 0.75, min(m.x, m.y) + (n2.r - 0.5) * 0.5);
        vec2 pl = vRd / vec2(0.36, 0.30); vec4 jn = texture2D(nT, floor(pl) / 71.3); pl += (jn.rg - 0.5) * 0.9; float hill = 1.0 - smoothstep(0.08, 0.30 + jn.b * 0.36, length(fract(pl) - 0.5)), seen = 1.0 - smoothstep(0.3, 0.8, fwidth(pl.x) + fwidth(pl.y)); hill = mix(0.32, hill, seen);
        vec4 g = texture2D(gT, vWp / 2.3); vec3 pond = mix(vec3(0.075, 0.095, 0.080), vec3(0.16, 0.20, 0.20), n1.r); water = uWet * (1.0 - bund);
        col = mix(col, pond, water * 0.92); float cov = clamp(mix(hill * 1.1, 1.0, smoothstep(0.5, 0.85, uGrow)) * smoothstep(0.0, 0.25, uGrow) * (0.55 + g.b), 0.0, 1.0) * (1.0 - bund); float rowk = mix(0.62, hill, seen); col = mix(col, vColor.rgb * (0.50 + 0.95 * g.b) * (0.62 + 0.62 * rowk) * (0.80 + 0.40 * n2.r) * (0.90 + 0.22 * n1.g), cov * step(0.02, uGrow)); water *= 1.0 - cov * 0.8;
        col = mix(col, mix(vec3(0.10, 0.125, 0.040), vec3(0.19, 0.155, 0.085), n2.g) * (0.6 + 0.9 * g.b), bund); gd = mix(gd, (g.xy - 0.5) * 1.2, max(cov, bund)); gd *= 1.0 - water; }` : ''}
      float alpha = 1.0;
      ${solid ? '' : `{ ${K.crop ? '' : 'col *= vColor.rgb;'} float e = vColor.a, near = 1.0 - smoothstep(0.02, 0.35, fwidth(vWp.x) + fwidth(vWp.y)), k = e + ((n2.r - 0.5) * 1.05 + (texture2D(nT, vWp / 4.7).g - 0.5) * 0.55 * near + (hs2 - 0.42) * 0.45 * near) * ${K.edge.toFixed(2)};
        float fw = max(fwidth(k) * 0.75, 0.045); alpha = smoothstep(0.5 - fw, 0.5 + fw, k) * smoothstep(0.0, 0.06, e); col *= 1.0 - 0.28 * (1.0 - smoothstep(0.5, 0.78, k)) * near; }`}
      { float sn = step(0.01, uSnow) * smoothstep(0.20, 0.66, uSnow * ${(K.snow * 1.15).toFixed(2)} + (n2.r - 0.5) * 0.55 + (0.45 - hs2) * 0.35); col = mix(col, vec3(0.56, 0.60, 0.66) * (0.94 + n2.g * 0.12), sn); gd *= 1.0 - sn * 0.75; water *= 1.0 - sn; }
      diffuseColor.rgb = col; diffuseColor.a *= alpha;`)
      .replace('#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>\n      roughnessFactor = mix(roughnessFactor, 0.12, water);`)
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>\n      normal = normalize(normal - mat3(viewMatrix) * (uE * gd.x + uS * gd.y));`);
  };
  mat.customProgramCacheKey = () => 'surface-1-' + kind;
  return mat;
}
