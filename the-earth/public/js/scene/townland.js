// 마을 둘레의 땅 (반지름 4.2km): 풀밭 · 숲 바닥 · 바위 · 모래 · 눈을 화면의 점마다 섞어 칠하고, 강은 땅에 스며든 물길로 그린다.
//   · 땅의 높낮이는 서버와 똑같은 셈(shared/terrain.js)을 그래픽 카드에서 한 번 더 해서 아주 촘촘한 그림(한 칸 8~11m)으로 만든다.
//     이 그림의 비탈·트임·숲·강에서 색과 빛을 정하므로, 그물(삼각형)이 성겨도 산 주름이 또렷하다
//   · 색표와 결 그림은 지구와 같은 것(groundtex.js)이라 마을 땅과 지구가 이어져 보인다
import * as THREE from 'three';
import { Pass, LAND_GLSL, FIELD_GLSL, RIVER_GLSL, FARM_K } from './groundtex.js';
import { TERRAIN_R as TR } from '../shared/terrain.js';
import { mercY } from './terrain.js';
import { PHONE } from '../device.js';

const S = PHONE ? 768 : 1024;      // 땅 그림 한 변

// shared/terrain.js 의 sample·forest 를 그대로 옮긴 것 (여기를 고치면 거기도, 거기를 고치면 여기도)
const TERRAIN_GLSL = `
  uniform int uSeed; uniform float uMtn; uniform float uMdir; uniform vec3 uCoast; uniform vec4 uRivA; uniform vec4 uRivB; uniform vec4 uLake; uniform float uFor;
  float h2(int ix, int iy, int s) { uint h = uint(ix) * 374761393u ^ uint(iy) * 668265263u ^ uint(s) * 1442695041u; h = (h ^ (h >> 13u)) * 1274126177u; h ^= h >> 16u; return float(h) / 4294967296.0; }
  float vn(vec2 p, int s) { vec2 i = floor(p), f = p - i, u = f * f * (3.0 - 2.0 * f); int x = int(i.x), y = int(i.y);
    float a = h2(x, y, s), b = h2(x + 1, y, s), c = h2(x, y + 1, s), d = h2(x + 1, y + 1, s);
    return a + (b - a) * u.x + (c - a) * u.y + (a - b - c + d) * u.x * u.y; }
  float fbm(vec2 p, int s, int oct) { float v = 0.0, a = 0.5, f = 1.0, n = 0.0; for (int i = 0; i < oct; i++) { v += a * vn(p * f, s + i * 17); n += a; a *= 0.5; f *= 2.03; } return v / n; }
  float ridge(vec2 p, int s, int oct) { float v = 0.0, a = 0.5, f = 1.0, n = 0.0; for (int i = 0; i < oct; i++) { float r = 1.0 - abs(vn(p * f, s + i * 31) * 2.0 - 1.0); r *= r; v += a * r; n += a; a *= 0.5; f *= 2.1; } return v / n; }
  float sm(float a, float b, float x) { return smoothstep(a, b, x); }
  float rivD = 999.0, shoreD = 999.0;      // 강까지 · 바닷가/호숫가까지 거리 (m)
  float height(vec2 p) {
    float r = length(p);
    float h = 3.0 + fbm(p / 1100.0, uSeed, 5) * 42.0 * sm(150.0, 950.0, r) + (fbm(p / 240.0, uSeed + 5, 3) - 0.5) * 6.0 * sm(60.0, 380.0, r);
    float bias = (p.x * cos(uMdir) + p.y * sin(uMdir)) / ${TR}.0;
    h += pow(ridge(p / 2600.0, uSeed + 9, 5), 2.1) * uMtn * sm(850.0, 2500.0, r * (1.0 + bias * 0.45));
    h *= 1.0 - sm(${(TR * 0.8).toFixed(1)}, ${TR}.0, r);
    if (uCoast.z > 0.5) {
      float over = p.x * cos(uCoast.x) + p.y * sin(uCoast.x) + (fbm(p / 650.0, uSeed + 21, 5) - 0.5) * 760.0 - uCoast.y;
      shoreD = min(shoreD, -80.0 - over);
      if (over > -260.0) { float t = sm(-260.0, 40.0, over); h = h * (1.0 - t) + (-1.5 - max(0.0, over) * 0.06) * t; }
    }
    if (uRivA.w > 0.5) {
      float c = cos(uRivA.x), s = sin(uRivA.x), u = p.x * c + p.y * s, v = -p.x * s + p.y * c;
      float ct = uRivA.y + uRivB.x * sin(u / 950.0 + uRivB.y) + uRivB.x * 0.35 * sin(u / 330.0 + uRivB.z), d = abs(v - ct), w = uRivA.z;
      h *= 0.22 + 0.78 * sm(w, w + 650.0, d);
      if (d < w + 14.0) { float t = sm(w * 0.55, w + 14.0, d); h = min(h, 0.0) < -2.4 ? h : -2.4 * (1.0 - t) + h * t; }      // (바다 밑에선 물길을 따로 두지 않는다)
      rivD = d - w * 0.85;
    }
    if (uLake.w > 0.5) {
      float d = length(p - uLake.xy) + (fbm(p / 300.0, uSeed + 33, 5) - 0.5) * 120.0;
      shoreD = min(shoreD, d - uLake.z);
      if (d < uLake.z + 40.0) { float t = sm(uLake.z - 30.0, uLake.z + 40.0, d); h = -2.0 * (1.0 - t) + h * t; }
    }
    return h;
  }
  float forest(vec2 p, float h) { if (h < 1.2 || h > 520.0) return 0.0; return clamp((fbm(p / 520.0, uSeed + 77, 4) + uFor + (h > 60.0 ? 0.08 : 0.0) - 0.5) * 3.2, 0.0, 1.0); }`;

let bakeP = null, slopeP = null;
const passes = () => {
  bakeP ||= new Pass(`${TERRAIN_GLSL} varying vec2 vUv;
    void main() { vec2 p = (vUv * 2.0 - 1.0) * ${TR}.0; float h = height(p); gl_FragColor = vec4(h, forest(p, h), clamp(rivD, -60.0, 400.0), clamp(shoreD, -60.0, 400.0)); }`,
    { uSeed: { value: 1 }, uMtn: { value: 200 }, uMdir: { value: 0 }, uCoast: { value: new THREE.Vector3() }, uRivA: { value: new THREE.Vector4() }, uRivB: { value: new THREE.Vector4() }, uLake: { value: new THREE.Vector4() }, uFor: { value: 0 } });
  slopeP ||= new Pass(`uniform sampler2D T; varying vec2 vUv;
    float H(vec2 d) { return texture2D(T, vUv + d / ${S}.0).r; }
    void main() { float m = ${2 * TR}.0 / ${S}.0, h0 = max(H(vec2(0.0)), -0.3), op = 0.0; vec2 g1 = vec2(0.0), g2 = vec2(0.0);
      for (int i = 0; i < 8; i++) { float a = float(i) * 0.78539816; vec2 dir = vec2(cos(a), sin(a)); float s = 0.0;
        float h1 = H(dir), h2 = H(dir * 2.4); g1 += dir * (h1 - h0); g2 += dir * (h2 - h0);
        s = max((h1 - h0) / 1.0, (h2 - h0) / 2.4); s = max(s, (H(dir * 6.0) - h0) / 6.0); s = max(s, (H(dir * 14.0) - h0) / 14.0); s = max(s, (H(dir * 30.0) - h0) / 30.0);
        s = max(s, 0.0) / m * 1.5; op += s / sqrt(1.0 + s * s); }
      vec2 g = mix(g2 * 0.25 / (2.4 * m), g1 * 0.25 / m, 0.65);
      gl_FragColor = vec4(g, h0, 1.0 - op / 8.0); }`, { T: { value: null } });
};
const target = () => {
  const rt = new THREE.WebGLRenderTarget(S, S, { type: THREE.HalfFloatType, depthBuffer: false, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter, anisotropy: PHONE ? 4 : 8 });
  rt.texture.colorSpace = THREE.NoColorSpace;
  return rt;
};
/** 이 마을 땅의 그림 두 장: a = 높이 · 숲 · 강까지 거리 / b = 비탈(x·z) · 높이 · 트임 */
export function bakeLand(renderer, site) {
  passes();
  const s = site || { seed: 1, mtn: 200, mdir: 0 }, u = bakeP.u, rv = s.river, lk = s.lake, co = s.coast;
  u.uSeed.value = s.seed; u.uMtn.value = s.mtn; u.uMdir.value = s.mdir;
  u.uCoast.value.set(co?.a || 0, co?.d || 0, co ? 1 : 0);
  u.uRivA.value.set(rv?.a || 0, rv?.off || 0, rv?.w || 0, rv ? 1 : 0); u.uRivB.value.set(rv?.m || 0, rv?.p || 0, rv?.p2 || 0, 0);
  u.uLake.value.set(lk?.x || 0, lk?.z || 0, lk?.rad || 0, lk ? 1 : 0);
  u.uFor.value = s.biome === 'desert' ? -0.35 : s.biome === 'snow' ? -0.15 : s.biome === 'tropical' ? 0.12 : 0;
  const a = target(), b = target();
  bakeP.render(renderer, a);
  slopeP.u.T.value = a.texture; slopeP.render(renderer, b);
  return { a, b, dispose() { a.dispose(); b.dispose(); } };
}
/** 강 한가운데까지의 거리 − 강 너비 (m). 음수 = 강물 */
export function riverDist(site, x, z) {
  const rv = site?.river;
  if (!rv) return Infinity;
  const c = Math.cos(rv.a), s = Math.sin(rv.a), u = x * c + z * s, v = -x * s + z * c;
  return Math.abs(v - (rv.off + rv.m * Math.sin(u / 950 + rv.p) + rv.m * 0.35 * Math.sin(u / 330 + rv.p2))) - rv.w * 0.85;
}

const N = PHONE ? 176 : 240, n1 = N + 1, at = i => { const u = i / N * 2 - 1; return TR * (0.42 * u + 0.58 * u * u * u); };
const cellAt = v => { const q = v / TR; let u = q / 0.42; for (let k = 0; k < 6; k++) u -= (0.42 * u + 0.58 * u * u * u - q) / (0.42 + 1.74 * u * u); return (u + 1) / 2 * N; };
/** 땅 그물의 면이 지나는 높이 (제자리 x, z): 그물눈 사이의 언덕배기는 실제 높이보다 높이 떠 있을 수 있어, 길과 집은 이것보다 낮게 두지 않는다 */
export function landH(T, cache, x, z) {
  const fi = cellAt(x), fj = cellAt(z), i = Math.floor(fi), j = Math.floor(fj), u = fi - i, v = fj - j;
  if (i < 0 || j < 0 || i >= N || j >= N) return 0;
  const h = (a, b) => { const k = b * n1 + a; let y = cache.get(k); if (y === undefined) { y = Math.max(0, T.height(at(a), at(b))); cache.set(k, y); } return y; };
  const a = h(i + 1, j), b = h(i, j + 1);
  if (u + v <= 1) { const o = h(i, j); return o + (a - o) * u + (b - o) * v; }
  const c = h(i + 1, j + 1); return c + (b - c) * (1 - u) + (a - c) * (1 - v);
}
/** 땅 그물: 가운데는 촘촘, 바깥은 성기게. 한꺼번에 하면 화면이 멈칫하므로 조금씩 만든다 (yield) */
export function* landGrid(T, W) {
  const pos = new Float32Array(n1 * n1 * 3), op = new Float32Array(n1 * n1 * 2);
  for (let j = 0; j <= N; j++) {
    const z = at(j);
    for (let i = 0; i <= N; i++) {
      const x = at(i), k = j * n1 + i, sm = T.sample(x, z), rr = Math.hypot(x, z);
      // 물길은 땅에 칠하므로 바닥을 물 높이로 메우고, 가장자리는 지구 표면 아래로 살짝 가라앉혀 절벽 없이 이어지게
      const h = (sm.water === 'river' ? Math.max(0.15, sm.h) : sm.h) - 60 * Math.min(1, Math.max(0, (rr - TR * 0.955) / (TR * 0.045)));
      const [wx, wz] = W.P(x, z);
      pos[k * 3] = wx; pos[k * 3 + 1] = h; pos[k * 3 + 2] = wz; op[k * 2] = x; op[k * 2 + 1] = z;
    }
    if (j % 4 === 3) yield;
  }
  const idx = [];
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
    const cx = (at(i) + at(i + 1)) / 2, cz = (at(j) + at(j + 1)) / 2;
    if (cx * cx + cz * cz > TR * TR) continue;
    const a = j * n1 + i, b = a + n1;
    idx.push(a, b, a + 1, b, b + 1, a + 1);
  }
  yield;
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(op, 2));      // 휘기 전 자리 (m) — 땅 그림과 강을 읽는 좌표
  geo.setIndex(idx);
  geo.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(n1 * n1 * 3).map((_, i) => (i % 3 === 1 ? 1 : 0)), 3));   // 실제 빛은 땅 그림의 비탈로
  geo.computeBoundingSphere();
  return geo;
}

/** 여러 마을이 함께 쓰는 값 (계절·시각) */
export const landShared = { doyF: { value: 0.5 }, season: { value: 0.5 }, time: { value: 0 }, day: { value: 1 } };

// 공기: 먼 산일수록 푸르스름하게 (earth.js 와 같은 셈)
const AIR = `{ float hc = max(camAlt, 1.0) / 9.0, tau = dist * 0.001 / mix(30.0, 330.0, smoothstep(0.3, 3.0, camAlt)) * (1.0 - exp(-hc)) / hc;
      vec3 T = exp(-tau * vec3(0.72, 1.0, 1.45)); outgoingLight = outgoingLight * T + mix(vec3(0.012, 0.018, 0.03), vec3(0.50, 0.66, 0.86), day) * (1.0 - T) * 0.92; }
      `;
const HEAD = (gt, geoU, map, t) => ({
  camAlt: geoU.camAlt,
  uA: { value: map.a.texture }, uB: { value: map.b.texture }, nseT: { value: gt.nse }, mtnT: { value: gt.mtn }, cnpT: { value: gt.cnp }, grsT: { value: gt.grass }, soiT: { value: gt.soil },
  terrMap: geoU.terrMap, climMap: geoU.climMap, uGeo: { value: new THREE.Vector2((t.s.lon + 180) / 360, 0.5 + t.s.lat / 180) },
  uBio: { value: { desert: new THREE.Vector4(0.04, 0.8, 1, 0), tropical: new THREE.Vector4(0.62, 0, 0.12, 0), snow: new THREE.Vector4(0.3, 0, 0.3, 0) }[t.s.site?.biome] || new THREE.Vector4(0.5, 0, 0.42, 0) },
  uLat: { value: t.s.lat }, uSnow: t.snowU, uE: { value: t.east }, uUp: { value: t.up }, uS: { value: t.south }, doyF: landShared.doyF, season: landShared.season, time: landShared.time, day: landShared.day,
  // 지구에서의 자리 (논밭과 큰 얼룩을 지구 땅과 똑같은 자리에 그리려고): 논밭 칸 번호 · 얼룩 그림의 자리 · 한 바퀴 길이(m)
  uFm: { value: new THREE.Vector2((t.s.lon + 180) / 360 * 256 % 1 * FARM_K / 256, mercY(t.s.lat) * 256 % 1 * FARM_K / 256) }, uM64: { value: new THREE.Vector4(...[64, 512].flatMap(k => [(t.s.lon + 180) / 360 * k % 1, mercY(t.s.lat) * k % 1])) }, uMk: { value: 40075016 * Math.cos(t.s.lat * Math.PI / 180) },
  uVil: t.vilU ||= { value: 330 }, uHk: t.hkU ||= { value: 0 },          // 집들이 모인 넓이(m) · 그 고장의 높이(km)
  uRiver: { value: t.s.site?.river ? 1 : 0 }, uSea: { value: t.s.site?.coast || t.s.site?.lake ? 1 : 0 },
});

/** 땅 재질: 햇빛·안개·그림자는 다른 물건과 똑같이 받고, 색과 비탈만 점마다 정한다 */
export function landMaterial(gt, geoU, map, t) {
  const mat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.96, metalness: 0, transparent: true });
  const U = HEAD(gt, geoU, map, t);
  mat.onBeforeCompile = sh => {
    Object.assign(sh.uniforms, U);
    sh.vertexShader = 'varying vec2 vOp; varying vec2 vWp; varying float vY;\n' + sh.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n  vOp = uv; vWp = position.xz; vY = position.y;');
    sh.fragmentShader = `varying vec2 vOp; varying vec2 vWp; varying float vY;
      uniform sampler2D uA; uniform sampler2D uB; uniform sampler2D nseT; uniform sampler2D mtnT; uniform sampler2D cnpT; uniform sampler2D grsT; uniform sampler2D soiT; uniform sampler2D terrMap; uniform sampler2D climMap;
      uniform vec2 uGeo; uniform vec4 uBio; uniform float uLat; uniform float uSnow; uniform vec3 uE; uniform vec3 uUp; uniform vec3 uS; uniform float doyF; uniform float season; uniform float time; uniform float day; uniform float uRiver; uniform float uSea; uniform float camAlt; uniform vec2 uFm; uniform vec4 uM64; uniform float uMk; uniform float uVil; uniform float uHk;
      ${LAND_GLSL}
      ${FIELD_GLSL}
      ${RIVER_GLSL}
      ` + sh.fragmentShader
      .replace('#include <map_fragment>', `
      vec2 mUv = vOp / ${2 * TR}.0 + 0.5;
      vec4 A = texture2D(uA, mUv), B = texture2D(uB, mUv);
      float dist = length(vViewPosition) * 1000.0;            // 카메라까지 (m)
      // 강은 마을에서 멀어질수록 가늘어지고, 마을 땅 바깥은 지구(earth.js)가 이어 그린다
      float thin = uRiver * riverThin(length(vOp));
      float hgt = B.b, sl = length(B.xy), alat = abs(uLat);
      vec3 ter = texture2D(terrMap, uGeo).rgb; float red = texture2D(climMap, uGeo).g;
      float rim = smoothstep(${(TR * 0.5).toFixed(1)}, ${(TR * 0.93).toFixed(1)}, length(vOp));                       // 가장자리로 갈수록 그 고장의 본디 땅으로
      float veg = mix(max(ter.r, uBio.x), ter.r, rim), dry = mix(clamp(ter.g, uBio.y, uBio.z), ter.g, rim);
      float win = uLat > 0.0 ? season : 1.0 - season, aut = smoothstep(0.11, 0.03, abs(fract(doyF + (uLat > 0.0 ? 0.0 : 0.5)) - 0.82)) * smoothstep(25.0, 36.0, alat);
      // 얼룩: 큰 것(1.9km) · 중간(310m) · 잔 것(47m) · 아주 잔 것(7m)
      vec4 n1 = texture2D(nseT, vWp / 1900.0), n2 = texture2D(nseT, mat2(0.8, 0.6, -0.6, 0.8) * vWp / 310.0), n3 = texture2D(nseT, vWp / 47.0), n4 = texture2D(nseT, mat2(0.6, -0.8, 0.8, 0.6) * vWp / 7.3);
      float close = smoothstep(900.0, 120.0, dist), mid = smoothstep(4500.0, 900.0, dist);
      Ground G = landColors(veg, dry + (n2.r - 0.5) * 0.25, red, alat, aut, win * smoothstep(24.0, 38.0, alat), vec2(n1.r * 0.35 + n2.g * 0.65, n2.r * 0.35 + n3.g * 0.65));
      // 들판: 짙은 풀·옅은 풀·누런 풀·맨흙이 얼룩얼룩
      vec3 g0 = G.grass;
      vec3 lush = mix(g0, vec3(0.075, 0.145, 0.030), 0.62 * (1.0 - smoothstep(0.35, 0.7, dry))), pale = mix(g0, vec3(0.31, 0.29, 0.125), 0.55);
      float ptc = n1.g * 0.35 + n2.r * 0.40 + n3.r * 0.25;
      vec3 col = mix(lush, g0, smoothstep(0.36, 0.50, ptc));
      col = mix(col, pale, smoothstep(0.53, 0.68, ptc) * 0.85);
      // 가까이서: 풀잎 하나하나와 풀 더미 — 맨흙은 풀 사이로 드러난다
      vec4 b1 = texture2D(grsT, vWp / 4.6), b2 = texture2D(grsT, mat2(0.8, 0.6, -0.6, 0.8) * vWp / 11.3), so = texture2D(soiT, vWp / 4.0), n5 = texture2D(nseT, mat2(0.8, 0.6, -0.6, 0.8) * vWp / 19.0);
      float blade = b1.b * 0.62 + b2.b * 0.38, clump = n5.b;
      float dirt = smoothstep(0.62, 0.70, n2.g * 0.50 + n3.g * 0.28 + n4.g * 0.20 + (0.34 - blade) * 0.16 * close + smoothstep(0.35, 0.75, dry) * 0.16);
      col = mix(col, mix(G.bare, vec3(0.27, 0.205, 0.125), 0.5) * mix(1.0, 0.55 + so.a * 0.95, close), dirt * 0.72);
      col = mix(col, G.bare, smoothstep(0.55, 0.8, dry) * 0.75);
      // 논밭: 마을을 벗어난 평평한 땅에. 지구 땅의 논밭과 같은 자리·같은 색이라 마을 땅 끝에서 끊기지 않는다
      float farm = 0.0, furrow = 0.0;
      {
        vec2 vd = vWp / uMk;
        vec4 e1 = texture2D(nseT, uM64.xy + vd * 64.0), e2 = texture2D(nseT, mat2(2.0, -1.0, 1.0, 2.0) * (uM64.zw + vd * 512.0));
        float vr = length(vWp - 10.0) + (n2.r - 0.5) * 130.0;
        float flat0 = (1.0 - smoothstep(0.13, 0.24, sl)) * (1.0 - smoothstep(60.0, 110.0, hgt)) * smoothstep(1.6, 3.0, hgt) * smoothstep(uVil, uVil + 16.0, vr);
        farm = flat0 * farmAmt(veg, dry, 0.0, alat, 1.0, 1.0, mix(vec2(e1.g, e2.g), vec2(0.36 + n1.b * 0.34, 0.32 + n2.b * 0.60), 1.0 - smoothstep(2300.0, 3500.0, vr))) * (1.0 - smoothstep(0.22, 0.34, A.g + (n2.r - 0.5) * 0.3));
        if (uRiver > 0.5) farm *= smoothstep(34.0, 62.0, A.b);
        if (uSea > 0.5) farm *= smoothstep(40.0, 90.0, A.a);
        if (farm > 0.004) {
          float px = max(length(fwidth(vWp)) * 0.0007, dist * 0.0000012);
          Farm F = farmland(uFm + vWp / uMk * 65536.0, uMk / 65536000.0, px, aut, smoothstep(0.6, 0.9, win) * smoothstep(20.0, 34.0, alat), G.grass);
          // 가까이서: 이랑과 고랑 — 조각마다 결의 방향과 넓이가 다르다
          float sp = mix(1.3, 2.6, fract(F.id * 17.0)); vec2 fd = F.dir;
          float ph = dot(vWp, fd) / sp + (n3.r - 0.5) * 0.35, rowK = smoothstep(sp * 0.45, sp * 0.12, px * 1000.0) * (1.0 - F.dyke), row = 0.5 - 0.5 * cos(ph * 6.2831853);
          vec3 fc = max(vec3(0.02), mix(vec3(0.125, 0.165, 0.052), F.col, 1.15)) * (0.86 + n3.r * 0.28);
          fc = mix(fc, mix(G.bare * 0.62 + 0.02, fc * 1.25, smoothstep(0.25, 0.75, row)), rowK * 0.48);
          fc = mix(fc, mix(G.bare, g0, 0.45) * 0.95, F.dyke * 0.62);                       // 밭둑: 풀이 난 흙길
          col = mix(col, fc, farm * mix(0.66, 0.94, smoothstep(0.03, 0.006, px)));
          furrow = farm * rowK * cos(ph * 6.2831853 - 1.5708) * 0.34;
          B.xy += fd * furrow; dirt *= 1.0 - farm;
        }
      }
      // 숲: 짙은 바닥 위로 둥근 나무 지붕이 덮인다 (멀리선 이 무늬만으로 빽빽한 숲으로 보인다)
      float fr = A.g + (n2.r - 0.5) * 0.55 + (n3.r - 0.5) * 0.30 * mid;
      float wood = smoothstep(0.26, 0.46, fr) * smoothstep(1.0, 4.0, hgt);
      vec4 c1 = texture2D(cnpT, vWp / 214.0);
      float roof = smoothstep(500.0, 1400.0, dist);           // 가까이선 진짜 나무가 서 있으므로 바닥은 낙엽·이끼로
      vec3 fl = mix(vec3(0.085, 0.078, 0.036), G.forest * 1.05, 0.55 + n3.b * 0.4);
      vec3 fcol = mix(fl, G.forest * mix(1.0, 0.42 + c1.b * 0.95, smoothstep(9000.0, 2500.0, dist)) * (0.8 + c1.a * 0.45), roof);
      col = mix(col, fcol, wood);
      vec2 gd = B.xy;
      { float tl = mix(3.9, 0.35, smoothstep(22.0, 68.0, alat)), alp = smoothstep(tl - 0.3, tl + 0.3, uHk + (n2.r - 0.5) * 0.5) * rim * (1.0 - wood * 0.6); col = mix(col, G.alp, alp * (1.0 - smoothstep(0.55, 0.85, dry))); col = mix(col, G.bare * 1.04, rim * smoothstep(0.55, 0.8, dry) * (1.0 - wood) * 0.8); }
      gd += (c1.xy - 0.5) * 1.15 * wood * roof * smoothstep(9000.0, 2500.0, dist);
      // 바위: 가파른 곳과 높은 곳
      vec4 r1 = texture2D(mtnT, vWp / 620.0), r2 = texture2D(mtnT, mat2(0.6, -0.8, 0.8, 0.6) * vWp / 118.0);
      float rug = smoothstep(0.14, 0.55, sl), cav = r1.a * 0.55 + r2.a * 0.45;
      gd += ((r1.xy - 0.5) * 1.5 + (mat2(0.6, 0.8, -0.8, 0.6) * (r2.xy - 0.5)) * 1.1 * smoothstep(5000.0, 1500.0, dist)) * (0.03 + rug * 0.85);
      float slD = mix(sl, length(gd), 0.55);
      float hi = smoothstep(230.0, 420.0, hgt + (n2.g - 0.5) * 160.0);
      col = mix(col, G.alp, hi * (1.0 - wood) * 0.8);
      float lk = lushK(veg, dry, 1.0 - hi), scr = lk * (1.0 - wood) * smoothstep(0.24, 0.55, sl + (n3.r - 0.5) * 0.32 + (n2.g - 0.5) * 0.2);
      col = mix(col, G.forest * mix(0.85, 1.75, n3.g) * (0.62 + cav * 0.7), scr * 0.85);
      float rk = smoothstep(0.46 + 0.40 * lk, 0.80 + 0.70 * lk, slD + (cav - 0.5) * 0.45 + (n3.b - 0.4) * 0.2 - wood * 0.16 + hi * 0.14);
      col = mix(col, G.rock * (0.62 + cav * 0.85) * mix(vec3(1.0), vec3(1.12, 1.0, 0.86), n2.r), rk);
      // 물가: 바다·호수의 모래톱
      float wet = uSea * (1.0 - smoothstep(16.0, 34.0, A.a + (n2.g - 0.5) * 50.0 + (n3.r - 0.5) * 16.0)) * (1.0 - smoothstep(3.0, 9.0, hgt)) * (1.0 - rk);
      col = mix(col, mix(vec3(0.60, 0.49, 0.31), vec3(0.34, 0.27, 0.17), smoothstep(0.7, -0.2, hgt)) * (0.92 + n4.r * 0.16), wet);
      // 풀잎의 밝고 어두움, 더미마다 다른 빛깔 (멀어지면 평균으로 돌아간다)
      float turf = close * (1.0 - wet) * (1.0 - rk), sand = smoothstep(0.55, 0.8, dry) * (1.0 - wood), gr = turf * (1.0 - dirt * 0.85) * (1.0 - sand * 0.8) * (1.0 - farm * 0.65);
      col *= mix(1.0, 0.72 + so.a * 0.42 + (n4.r - 0.5) * 0.30 + (n5.g - 0.5) * 0.30, turf * sand);
      col *= mix(1.0, 0.50 + 1.35 * blade, gr); col *= mix(vec3(1.0), mix(vec3(0.86, 0.96, 0.80), vec3(1.16, 1.07, 0.92), b1.a * 0.6 + b2.a * 0.4), gr * 0.8);
      col *= 1.0 + (clump - 0.38) * 0.42 * mid * (1.0 - wet) + (n4.b - 0.38) * 0.34 * close;
      gd += ((b1.xy - 0.5) * 0.85 + mat2(0.8, -0.6, 0.6, 0.8) * (b2.xy - 0.5) * 0.6) * gr + (so.xy - 0.5) * 1.1 * turf * max(dirt * 0.85, sand * 0.7);
      gd += (vec2(n4.r, n4.g) - 0.5) * 0.30 * close;
      col *= 0.70 + 0.34 * B.a;
      // 강: 둔치의 자갈밭 → 젖은 흙 → 얕은 물 → 깊은 물 (마을에서 멀어질수록 실개천으로 가늘어져 들판에 스민다)
      float water = 0.0, foam = 0.0;
      if (uRiver > 0.5) {
        float wob = (n2.g - 0.5) * 9.0 + (n3.r - 0.5) * 7.0 * mid, rd = A.b + wob + thin + uSea * 90.0 * smoothstep(20.0, -40.0, A.a), fw = max(fwidth(A.b), 0.3);
        float grav = (1.0 - smoothstep(3.0, 9.0 + n2.r * 10.0, rd));
        col = mix(col, lush * 0.9, (1.0 - smoothstep(12.0, 60.0, rd)) * 0.55 * (1.0 - wood));
        col = mix(col, mix(vec3(0.36, 0.32, 0.26), vec3(0.235, 0.20, 0.155), n4.g) * (0.8 + n4.a * 0.4 * close + 0.2 * (1.0 - close)), grav);
        water = 1.0 - smoothstep(-fw, fw, rd);
        float dp = smoothstep(0.0, 15.0, -rd);
        vec2 fv = vec2(time * 0.012, time * 0.009);
        float rp = texture2D(nseT, vWp / 23.0 + fv).r + texture2D(nseT, vWp.yx / 11.0 - fv * 1.7).g - 1.0;
        vec3 wc = mix(vec3(0.105, 0.150, 0.110), vec3(0.018, 0.070, 0.085), dp);
        wc *= 1.0 + rp * 0.35 * mid;
        foam = smoothstep(0.30, 0.55, rp + (1.0 - dp) * 0.25) * (1.0 - dp) * close * 0.35;
        col = mix(col, mix(wc, vec3(0.7), foam), water);
        gd = mix(gd, vec2(rp, -rp) * 0.05 * mid, water);
      }
      // 눈: 옅게 쌓이면 얼룩지고, 많이 오면 다 덮인다. 벼랑과 물에는 못 쌓인다
      float sn = smoothstep(0.0, 0.42, uSnow * 1.35 - (n2.g * 0.45 + n3.g * 0.35 + n4.r * 0.2) * 0.62 + (hi - rk * 0.6) * 0.15) * step(0.02, uSnow);
      sn *= (1.0 - smoothstep(0.65, 1.15, slD)) * (1.0 - water) * (1.0 - wood * roof * 0.35) * smoothstep(0.0, 1.0, hgt);
      col = mix(col, SNOWC * (0.62 + n4.r * 0.06 + n2.r * 0.05), sn);
      gd = mix(gd, B.xy, sn * 0.6);
      vec3 gN = normalize(mat3(viewMatrix) * (uUp - uE * gd.x - uS * gd.y));
      diffuseColor.rgb = col;
      // 가장자리는 지구 땅으로 스르르
      float rr = length(vOp) + (n1.r - 0.5) * 700.0 + (n2.r - 0.5) * 260.0;
      diffuseColor.a *= (1.0 - smoothstep(${(TR * 0.78).toFixed(1)}, ${(TR * 0.98).toFixed(1)}, rr)) * (1.0 - smoothstep(${(TR * 0.88).toFixed(1)}, ${(TR * 0.965).toFixed(1)}, length(vOp)));`)
      .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\n      roughnessFactor = mix(roughnessFactor, 0.16, water * (1.0 - foam));')
      .replace('#include <opaque_fragment>', AIR + '#include <opaque_fragment>')
      .replace('#include <normal_fragment_maps>', '#include <normal_fragment_maps>\n      normal = gN;')
      .replace('#include <emissivemap_fragment>', `#include <emissivemap_fragment>
      totalEmissiveRadiance += diffuseColor.rgb * vec3(0.30, 0.36, 0.44) * (0.13 + 0.87 * smoothstep(0.1, 0.55, sl)) * (0.05 + 0.95 * day);      // 그늘진 비탈에도 하늘빛이 든다
      { float fz = pow(1.0 - clamp(dot(gN, normalize(vViewPosition)), 0.0, 1.0), 3.0); totalEmissiveRadiance += water * mix(vec3(0.012, 0.018, 0.032), vec3(0.30, 0.42, 0.56), day) * (0.10 + 0.75 * fz); }`);
  };
  mat.customProgramCacheKey = () => 'town-land-9';
  return mat;
}

/** 바다·호수: 얕은 곳은 맑은 옥빛, 깊어질수록 짙푸르고, 물가엔 물거품이 드나든다 */
export function waterMaterial(gt, geoU, map, t) {
  const mat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.14, metalness: 0, transparent: true });
  const U = HEAD(gt, geoU, map, t);
  mat.onBeforeCompile = sh => {
    Object.assign(sh.uniforms, U);
    sh.vertexShader = 'varying vec2 vWp;\n' + sh.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n  vWp = position.xz;');
    sh.fragmentShader = `varying vec2 vWp; uniform sampler2D uA; uniform sampler2D nseT; uniform vec3 uE; uniform vec3 uUp; uniform vec3 uS; uniform float time; uniform float day; uniform float camAlt;\n` + sh.fragmentShader
      .replace('#include <map_fragment>', `
      vec4 A = texture2D(uA, vWp / ${2 * TR}.0 + 0.5);
      float dist = length(vViewPosition) * 1000.0, mid = smoothstep(4500.0, 600.0, dist);
      vec2 fv = vec2(time * 0.006, time * 0.0045);
      vec4 w1 = texture2D(nseT, vWp / 190.0 + fv), w2 = texture2D(nseT, vWp.yx / 46.0 - fv * 2.3), w3 = texture2D(nseT, vWp / 13.0 + fv.yx * 5.0);
      float dp = -A.r + (w1.r - 0.5) * 0.7;
      vec3 col = mix(vec3(0.10, 0.34, 0.33), vec3(0.030, 0.17, 0.25), smoothstep(0.6, 3.5, dp));
      col = mix(col, vec3(0.012, 0.075, 0.155), smoothstep(3.0, 30.0, dp));
      float sway = 0.35 + 0.25 * sin(time * 0.5 + w1.g * 9.0);
      float foam = (1.0 - smoothstep(0.0, sway + 0.35, dp + (w3.r - 0.5) * 0.7)) * smoothstep(-0.7, 0.0, dp) * mid;
      col = mix(col, vec3(0.82, 0.88, 0.90), foam * 0.8);
      col *= 1.0 + (w2.r - 0.5) * 0.25 * mid;
      vec2 gd = ((w1.rg - 0.5) * 0.05 + (w2.rg - 0.5) * 0.09 + (w3.rg - 0.5) * 0.10 * smoothstep(1200.0, 200.0, dist)) * mid;
      vec3 gN = normalize(mat3(viewMatrix) * (uUp - uE * gd.x - uS * gd.y));
      diffuseColor.rgb = col;
      diffuseColor.a *= max(foam, mix(0.55, 0.95, smoothstep(0.2, 4.0, dp))) * (1.0 - smoothstep(${(TR * 0.72).toFixed(1)}, ${(TR * 0.94).toFixed(1)}, length(vWp) + (w1.r - 0.5) * 500.0));`)
      .replace('#include <opaque_fragment>', AIR + '#include <opaque_fragment>')
      .replace('#include <normal_fragment_maps>', '#include <normal_fragment_maps>\n      normal = gN;')
      .replace('#include <emissivemap_fragment>', `#include <emissivemap_fragment>
      { float fz = pow(1.0 - clamp(dot(gN, normalize(vViewPosition)), 0.0, 1.0), 3.0); totalEmissiveRadiance += mix(vec3(0.012, 0.018, 0.032), vec3(0.30, 0.42, 0.56), day) * (0.05 + 0.8 * fz) * (1.0 - foam); }`);
  };
  mat.customProgramCacheKey = () => 'town-water-3';
  return mat;
}
