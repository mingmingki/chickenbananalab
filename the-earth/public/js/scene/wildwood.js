// 야생의 숲: 마을 바깥의 산과 들로 가까이 내려가면(약 2km 아래) 그림이던 숲이 진짜 나무가 된다.
//   · 나무는 땅에 못박힌 격자(약 10~19m 마다 한 그루)에 서므로 움직여도 따라오지 않는다
//   · 어디에 어떤 색의 나무가 서는지는 지구 셰이더(earth.js)와 똑같은 셈(WOOD_GLSL)을 작은 그림 한 장에 미리 해 둔다.
//     그래서 멀리서 숲이던 곳에 나무가 서고, 들·논밭·바위·물에는 서지 않는다
//   · 나무 8×8 그루를 한 묶음으로, 화면에 드는 묶음만 그린다. 가까운 묶음은 줄기까지, 먼 묶음은 둥근 지붕만
import * as THREE from 'three';
import { R, D2R, llToVec } from './geo.js';
import { mercY } from './terrain.js';
import { HEIGHT_GLSL, PLACE_GLSL, EQ } from './relief.js';
import { Pass, LAND_GLSL, FIELD_GLSL, RIVER_GLSL, WOOD_GLSL, AIR_GLSL } from './groundtex.js';
import { PHONE } from '../device.js';

const W = 256, C = 8;                         // 미리 셈해 두는 자리 수(한 변) · 묶음 한 변의 그루 수
export const WILD_D = PHONE ? 1.5 : 2.2;      // 나무가 서는 거리 (km)
const NEAR_D = PHONE ? 0.34 : 0.6, MAXN = PHONE ? 70 : 160, MAXF = PHONE ? 260 : 620;
const clamp = THREE.MathUtils.clamp;

/** 나무 한 묶음의 그물. 꼭짓점 = (묶음 속 자리 0~7, 0~7) + (둘레 각, 마디 번호) */
function chunkGeo(sides, rings) {
  const slot = [], pr = [], idx = [];
  for (let k = 0; k < C * C; k++) {
    const b = pr.length / 3;
    for (let r = 0; r < rings.length; r++) for (let i = 0; i < sides; i++) { slot.push(k % C, k / C | 0); pr.push((i + (r % 2) * 0.5) / sides * Math.PI * 2, rings[r], i); }
    slot.push(k % C, k / C | 0); pr.push(0, 6, 0);
    const tip = b + rings.length * sides;
    for (let r = 0; r < rings.length; r++) for (let i = 0; i < sides; i++) {
      const a = b + r * sides + i, n = b + r * sides + (i + 1) % sides;
      if (r === rings.length - 1) { idx.push(a, n, tip); continue; }
      const o = r % 2, u = b + (r + 1) * sides + (i + o) % sides, v = b + (r + 1) * sides + (i + 1 + o) % sides;
      idx.push(a, n, u, n, v, u);
    }
  }
  const g = new THREE.InstancedBufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pr, 3)); g.setAttribute('slot', new THREE.Float32BufferAttribute(slot, 2));
  g.setIndex(idx);
  return g;
}

/** 나무 밑 그림자: 나무마다 납작한 여섯모 판 (꼭짓점마다 땅 높이를 읽어 비탈에 붙는다) */
function shadeGeo() {
  const slot = [], pr = [], idx = [];
  for (let k = 0; k < C * C; k++) {
    const b = pr.length / 3;
    slot.push(k % C, k / C | 0); pr.push(0, 0, 0);
    for (let i = 0; i < 7; i++) { slot.push(k % C, k / C | 0); pr.push(i / 7 * Math.PI * 2, 1, i); idx.push(b, b + 1 + i, b + 1 + (i + 1) % 7); }
  }
  const g = new THREE.InstancedBufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pr, 3)); g.setAttribute('slot', new THREE.Float32BufferAttribute(slot, 2)); g.setIndex(idx);
  return g;
}

export class WildWood {
  constructor(renderer, relief, earth, parent) {
    this.renderer = renderer; this.relief = relief; this.U = earth.uniforms;
    this.ok = relief.ok && renderer.capabilities.maxVertexTextures >= 5;
    this.U.wildK = { value: 0 };
    if (!this.ok) return;
    const U = this.U, pick = ks => Object.fromEntries(ks.map(k => [k, U[k]]));
    this.rt = new THREE.WebGLRenderTarget(W, W, { depthBuffer: false, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter });
    this.rt.texture.colorSpace = THREE.NoColorSpace;
    this.win = { value: new THREE.Vector4() };             // 그림의 왼쪽 위 칸 (기준점에서 잰 칸 번호) · 칸 크기(메르카토르) · 칸 크기(m)
    this.town = { value: new THREE.Vector4(0, 0, -1, 0) }; // 가까운 마을 (기준점에서 잰 메르카토르 자리, 비워 둘 반지름 km, 강이 흘러나오나)
    this.pass = new Pass(`#define PATCH 1
      uniform vec4 win; uniform vec4 town; uniform vec4 mRef; uniform sampler2D terrMap; uniform sampler2D climMap; uniform sampler2D ovMap; uniform sampler2D nseT; uniform float season; uniform float doyF;
      uniform vec4 twA; uniform vec4 twB; varying vec2 vUv;
      ${HEIGHT_GLSL}
      ${LAND_GLSL}
      ${FIELD_GLSL}
      ${RIVER_GLSL}
      ${WOOD_GLSL}
      const mat2 RT = mat2(2.0, -1.0, 1.0, 2.0);
      void main() {
        gl_FragColor = vec4(0.0);
        vec2 cell = floor(vUv * ${W}.0) + win.xy, jr = hf(cell), d = (cell + 0.12 + jr * 0.76) * win.z;
        float psi = 3.14159265 * (1.0 - 2.0 * (mRef.y + d.y)), cl = 1.0 / cosh(psi), lat = asin(clamp(tanh(psi), -1.0, 1.0)) * 57.29578, alat = abs(lat), mk = 40075.0 * cl;
        vec2 uv = vec2(fract(mRef.x + d.x), lat / 180.0 + 0.5);
        float edge = town.z > 0.0 ? length(d - town.xy) * mk - town.z : 9.0;      // 마을 땅 안쪽은 마을 나무가 선다
        if (edge < -0.35) return;
        vec2 uf = d * oF.zw + oF.xy, um = d * oM.zw + oM.xy;
        vec4 s = mix(textureLod(dM, um, 0.0), textureLod(dF, uf, 0.0), edgeW(uf) * lvA.x);
        if (edgeW(um) * lvA.y < 0.5) return;
        float sw = length(textureLod(dM, um, 0.0).xy) * clamp(pow(lvT.y * mk / 0.16, 0.8), 0.9, 5.0), hk = max(s.z - 0.01, 0.0), sl = length(s.xy);
        if (s.z < 0.0115 || texture2D(ovMap, uv).b > 0.4) return;                                  // 바다·물가·호수
        vec4 n1 = textureLod(nseT, d * 64.0, 0.0), n2 = textureLod(nseT, RT * d * 512.0, 0.0), n3 = textureLod(nseT, d * 16384.0, 0.0) * 0.55 + textureLod(nseT, RT * d * 65536.0, 0.0) * 0.45;
        vec2 jt = uv + (vec2(n2.r, n2.g) - 0.5) * vec2(1.0 / 1024.0, 1.0 / 512.0) * 1.6;
        vec3 ter = texture2D(terrMap, jt).rgb; float red = texture2D(climMap, jt).g, veg = ter.r, dry = ter.g;
        float win1 = lat > 0.0 ? season : 1.0 - season, aut = smoothstep(0.11, 0.03, abs(fract(doyF + (lat > 0.0 ? 0.0 : 0.5)) - 0.82)) * smoothstep(25.0, 36.0, alat);
        Ground G = landColors(veg, dry + (n2.r - 0.5) * 0.25, red, alat, aut, win1 * smoothstep(24.0, 38.0, alat), vec2(n2.g * 0.55 + n3.r * 0.45, n1.g * 0.3 + n3.g * 0.7));
        float valley = valleyK(sw, hk);
        float wood = smoothstep(0.42, 0.60, woodAmt(veg, dry, alat, sign(lat), sw, s.y, valley, vec3(n1.r, n2.r, n3.r))) * treeLine(alat, hk, n3.g) * (1.0 - smoothstep(0.55, 0.85, dry)) * (1.0 - ter.b);
        float farm = farmAmt(veg, dry, ter.b, alat, (1.0 - smoothstep(0.35, 1.2, hk)) * (1.0 - smoothstep(0.02, 0.07, sw)), valley, vec2(n1.g, n2.g));
        // 숲 가장자리는 성기게 흩어지고, 들판에는 외따로 선 나무가 드문드문
        vec2 h = hf(cell + 77.0);
        float lone = 0.035 * smoothstep(0.12, 0.35, veg) * treeLine(alat, hk, n3.g) * (1.0 - smoothstep(0.5, 0.8, dry)) * smoothstep(0.45, 0.62, n2.b + n3.b * 0.2);
        float p = max(smoothstep(0.08, 0.62, wood) * 1.02 * (1.0 - farm), lone * (1.0 - farm * 0.8)) * (1.0 - smoothstep(0.85, 1.35, sl));
        if (town.w > 0.5) { vec2 tp = (d - town.xy) * mk * 1000.0; float r = length(tp); if (r < 12500.0 && riverM(tp, twA, twB) + riverThin(r) < 14.0) return; }
        p *= mix(0.03, 1.0, smoothstep(-0.10, 1.15, edge + (n3.r - 0.5) * 1.1 + (n2.r - 0.5) * 0.6));                          // 마을 땅 가장자리로 갈수록 성기게 흩어진다 (숲이 벽처럼 시작하지 않게)
        if (h.x > p) return;
        vec3 c = G.forest * (0.74 + h.y * 0.62) * mix(vec3(1.0), vec3(1.25, 1.06, 0.72), fract(h.y * 7.3) * 0.55);
        gl_FragColor = vec4(sqrt(clamp(c * 2.0, 0.0, 1.0)), 0.35 + 0.65 * fract(h.x * 91.7 + jr.x));
      }`, { win: this.win, town: this.town, ...pick(['mRef', 'terrMap', 'climMap', 'ovMap', 'nseT', 'season', 'doyF', 'twA', 'twB', 'dF', 'dM', 'dG', 'auxMap', 'oF', 'oM', 'oG', 'lvA', 'lvT', 'exK', 'auxK']) });
    const mat = this.mat = new THREE.ShaderMaterial({
      uniforms: { win: this.win, mask: { value: this.rt.texture }, sizeK: { value: 0 }, ...pick(['mRef', 'fU', 'fE', 'fN', 'p0v', 'sunDir', 'camAlt', 'camUp', 'shA', 'shK', 'doyF', 'season', 'climMap', 'dF', 'dM', 'dG', 'auxMap', 'oF', 'oM', 'oG', 'lvA', 'lvT', 'exK', 'auxK', 'time', 'nseT', 'twN', 'twC']) },
      vertexShader: `#include <common>
        #include <logdepthbuf_pars_vertex>
        attribute vec2 slot; attribute vec2 org; uniform vec4 win; uniform sampler2D mask; uniform sampler2D shA; uniform float shK; uniform float sizeK; uniform float time; uniform float season; uniform sampler2D climMap; uniform vec3 sunDir; uniform vec2 twN; uniform vec3 twC;
        varying vec3 vC; varying vec3 vW; varying float vAo; varying float vSh; varying vec3 vUp; varying float vSn; varying vec4 vL; varying vec3 vCen;
        ${HEIGHT_GLSL}
        ${PLACE_GLSL}
        vec2 hf(vec2 p) { p = mod(p, 256.0); vec3 q = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973)); q += dot(q, q.yzx + 33.33); return fract((q.xx + q.yz) * q.zy); }
        void main() {
          vec2 cell = org + slot, jr = hf(cell), w = cell - win.xy;
          vec4 t = w.x < 0.0 || w.y < 0.0 || w.x >= ${W}.0 || w.y >= ${W}.0 ? vec4(0.0) : texelFetch(mask, ivec2(w), 0);
          gl_Position = vec4(2.0, 2.0, 2.0, 1.0); vC = vec3(0.0); vW = vec3(0.0); vAo = vSh = vSn = 0.0; vL = vec4(0.0); vCen = vec3(0.0); vUp = vec3(0.0, 1.0, 0.0);
          if (t.a > 0.0) {
          vec2 d = (cell + 0.12 + jr * 0.76) * win.z;
          vec3 up = place(d); float h = liftKm(d, 0.0, ll, 0.0);
          vec3 b = rel + p0v + up * h; float dist = length(b);
          // 멀어지는 나무는 한 그루씩 작아지며 숲 그림 속으로 녹아든다
          vec2 h2 = hf(cell + 131.0);
          float k = sizeK * smoothstep(0.0, 0.25, (1.0 - dist / ${WILD_D.toFixed(2)}) * 1.6 - h2.x * 0.5);
          if (k > 0.0) {
          float alat = abs(ll.y - 0.5) * 180.0, cold = smoothstep(42.0, 60.0, alat), pine = step(h2.y, mix(0.26, 0.92, max(cold, smoothstep(0.5, 1.2, h / max(exK, 0.5) * step(24.0, alat)))) * smoothstep(12.0, 26.0, alat));
          float cm = win.w * 0.001, S = cm * (0.62 + 0.55 * t.a) * k * (1.0 + 0.45 * smoothstep(0.25, 1.1, dist)), rr = position.y;
          // 마디마다의 반지름과 높이: 넓은잎나무는 둥글게, 바늘잎나무는 뾰족하게
          vec2 q0 = rr < 0.5 ? vec2(0.075, -0.16) : rr < 1.5 ? vec2(0.06, 0.24) : rr < 2.5 ? vec2(0.80, 0.33) : rr < 3.5 ? vec2(1.02, 0.52) : rr < 4.5 ? vec2(0.90, 0.76) : rr < 5.5 ? vec2(0.50, 0.96) : vec2(0.0, 1.05);
          vec2 q1 = rr < 0.5 ? vec2(0.07, -0.16) : rr < 1.5 ? vec2(0.05, 0.13) : rr < 2.5 ? vec2(1.0, 0.14) : rr < 3.5 ? vec2(0.46, 0.46) : rr < 4.5 ? vec2(0.74, 0.42) : rr < 5.5 ? vec2(0.22, 0.80) : vec2(0.0, 1.08);
          vec2 q = mix(q0, q1, pine);
          float bump = rr > 1.5 && rr < 5.8 ? 0.80 + 0.40 * hf(vec2(position.z * 3.0 + rr * 17.0, cell.x + cell.y * 5.0)).x : 1.0;
          #ifdef SHADE
            // 해 반대쪽으로 길게 눕는 그림자
            float se = dot(sunDir, up), sx = dot(sunDir, fE), sn = dot(sunDir, fN), hz = max(length(vec2(sx, sn)), 1e-3), tall = mix(0.75, 1.0, pine) * S * min(hz / max(se, 0.18), 3.2), rs = mix(0.70, 0.50, pine) * S * rr;
            vec2 o = vec2(cos(position.x), sin(position.x)) * rs, away = -vec2(sx, sn) / hz; o += away * (tall * 0.5 + dot(o, away) * tall * 0.45 / max(S * 0.6, 1e-6));
            vec2 dd = d + vec2(o.x, -o.y) / (win.w * 0.001) * win.z; vec3 u2 = place(dd); float h3 = liftKm(dd, 0.0, ll, 0.0);
            vW = rel + p0v + u2 * (h3 + 0.0004); vAo = 1.0 - rr; vSh = k * smoothstep(0.06, 0.25, se) * (1.0 - smoothstep(${(NEAR_D * 0.6).toFixed(2)}, ${NEAR_D.toFixed(2)}, dist)); vUp = up;
            vec2 us = d * oF.zw + oF.xy; vSh *= mix(1.0, textureLod(shA, vec2(clamp(us.x, 0.002, 0.998) * 0.5, us.y), 0.0).r, shK * edgeW(us) * lvA.x);
            gl_Position = projectionMatrix * vec4(mat3(viewMatrix) * vW, 1.0);
          #else
          float a = position.x + jr.x * 6.28, rad = q.x * bump * mix(0.72, 0.46, pine) * S, y = q.y * mix(0.98, 1.55, pine) * S * (0.86 + 0.3 * h2.x);
          y += rr > 1.5 && rr < 5.8 ? (bump - 1.0) * 0.22 * S : 0.0;
          vec2 sway = vec2(sin(time * 1.3 + cell.x), cos(time * 1.1 + cell.y)) * y * y / max(S, 1e-6) * 0.012;
          vec3 v = b + fE * (cos(a) * rad + sway.x) + fN * (sin(a) * rad + sway.y) + up * y;
          vC = t.rgb * t.rgb * 0.5;
          if (rr < 1.5) vC = mix(vec3(0.075, 0.056, 0.038), vC, 0.25);
          vAo = rr < 1.5 ? 0.45 : mix(0.52, 1.12, clamp((q.y - 0.15) / 0.85, 0.0, 1.0));
          vec2 uf = d * oF.zw + oF.xy; vSh = mix(1.0, textureLod(shA, vec2(clamp(uf.x, 0.002, 0.998) * 0.5, uf.y), 0.0).r, shK * edgeW(uf) * lvA.x);
          float wn = ll.y > 0.5 ? season : 1.0 - season; vSn = smoothstep(0.12, 0.55, textureLod(climMap, vec2(fract(ll.x), ll.y), 0.0).r * smoothstep(0.15, 0.85, wn) + h * 0.12) * step(0.05, wn) * smoothstep(0.2, 0.6, q.y);
          vSn = mix(vSn, smoothstep(0.15, 0.6, twN.x) * smoothstep(0.2, 0.6, q.y), twN.y * (1.0 - smoothstep(9.0, 45.0, length(up * ${R}.0 - twC))));
          vUp = up; vW = v; vL = vec4(vec3(cos(a) * rad, y, sin(a) * rad) / S + jr.xyx * 3.0, rr);
          vCen = b + up * (mix(0.62, 0.30, pine) * S);
          gl_Position = projectionMatrix * vec4(mat3(viewMatrix) * v, 1.0);
          #endif
          } }
          #include <logdepthbuf_vertex>
          #ifdef SHADE
            vFragDepth = 1.0 + gl_Position.w * 0.985;
          #endif
        }`,
      fragmentShader: `#include <common>
        #include <logdepthbuf_pars_fragment>
        uniform vec3 sunDir; uniform float camAlt; uniform vec3 camUp;
        varying vec3 vC; varying vec3 vW; varying float vAo; varying float vSh; varying vec3 vUp; varying float vSn; varying vec4 vL; varying vec3 vCen; uniform sampler2D nseT;
        ${AIR_GLSL}
        void main() {
          #include <logdepthbuf_fragment>
          #ifdef SHADE
            float sa = smoothstep(0.0, 0.75, vAo) * vSh * 0.52; if (sa < 0.01) discard; gl_FragColor = vec4(0.006, 0.010, 0.012, sa); return;
          #endif
          vec3 N = normalize(cross(dFdx(vW), dFdy(vW))); if (dot(N, vW) > 0.0) N = -N;
          // 잎 덩어리: 가까이서 보면 둥근 잎 뭉치가 오톨도톨하고, 각진 면은 부드럽게 둥글린다
          vec2 lu = vec2(vL.x + vL.z * 0.62, vL.y + vL.z * 0.31); vec4 lf = texture2D(nseT, lu * 0.21), l2 = texture2D(nseT, lu.yx * 0.67 + 0.3); lf = vec4(lf.rg * 0.55 + l2.rg * 0.45, lf.b * 0.6 + l2.b * 0.4, 1.0); float leaf = smoothstep(1.5, 2.2, vL.w), rim; { vec3 vd = normalize(vW), ra = vW - vCen; ra -= vUp * dot(ra, vUp); rim = max(abs(dot(ra, vd)) / max(length(ra), 1e-6), abs(dot(vUp, vd)) * 1.3); }
          if (leaf > 0.5 && rim < (lf.b - 0.28) * 0.9 * smoothstep(0.05, 0.22, length(vW))) discard;                 // 가장자리는 잎이 들쭉날쭉
          N = normalize(mix(N, normalize(vW - vCen), 0.55 * leaf)); N = normalize(N + (vec3(lf.x, lf.y, l2.r) - 0.5) * 1.5 * leaf);
          float ndl = dot(vUp, sunDir), day = smoothstep(-0.15, 0.2, ndl), up1 = smoothstep(-0.03, 0.10, ndl), nu = dot(N, vUp);
          vec3 c0 = mix(vC * mix(1.0, 0.56 + lf.b * 1.05, leaf), vec3(0.74, 0.80, 0.88), vSn * smoothstep(0.05, 0.6, nu)) * vAo * 1.12, sunC = mix(vec3(1.0, 0.56, 0.30), vec3(1.0, 0.965, 0.90), smoothstep(0.02, 0.38, ndl));
          float l = max((dot(N, sunDir) + 0.25) / 1.25, 0.0) * up1 * vSh;
          vec3 lit = c0 * (sunC * l * 1.55 + vec3(0.20, 0.235, 0.28) * (0.80 + 0.45 * nu) * (0.35 + 0.65 * smoothstep(-0.05, 0.5, ndl)));
          vec3 c = mix(c0 * moonK(camAlt) * (0.75 + 0.35 * nu), lit, day);
          c *= mix(vec3(1.0), vec3(1.30, 0.92, 0.72), smoothstep(0.22, 0.02, abs(ndl)) * 0.75);
          gl_FragColor = vec4(airTint(c, length(vW), 1.0, camAlt, dot(camUp, sunDir)), 1.0);
          #include <colorspace_fragment>
        }`,
    });
    // 가까운 묶음(줄기까지) · 먼 묶음(지붕만)
    this.sets = [[7, [0, 1, 2, 3, 4, 5], MAXN], [5, [2, 4], MAXF]].map(([n, rings, cap]) => {
      const g = chunkGeo(n, rings), org = new THREE.InstancedBufferAttribute(new Float32Array(cap * 2), 2).setUsage(THREE.DynamicDrawUsage);
      g.setAttribute('org', org); g.instanceCount = 0;
      const m = new THREE.Mesh(g, mat); m.frustumCulled = false; m.visible = false; m.name = 'wildwood';
      parent.add(m);
      return { m, g, org, cap };
    });
    { // 가까운 묶음의 그림자
      const sm = new THREE.ShaderMaterial({ defines: { SHADE: 1 }, uniforms: mat.uniforms, vertexShader: mat.vertexShader, fragmentShader: mat.fragmentShader, transparent: true, depthWrite: false });
      const g = shadeGeo(); g.setAttribute('org', this.sets[0].org); g.instanceCount = 0;
      const m = new THREE.Mesh(g, sm); m.frustumCulled = false; m.visible = false; m.renderOrder = 1; parent.add(m); this.shade = { m, g };
    }
    this.memo = new Map(); this.key = ''; this.fr = new THREE.Frustum(); this.pm = new THREE.Matrix4(); this.sp = new THREE.Sphere();
  }
  /** 식생 자료를 CPU 에도 (사막·얼음 위에선 아예 셈하지 않는다) */
  setVeg(img) {
    try {
      const c = document.createElement('canvas'); c.width = 512; c.height = 256;
      const g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(img, 0, 0, 512, 256);
      this.veg = g.getImageData(0, 0, 512, 256).data;
    } catch { this.veg = null; }
  }
  bare(lat, lon) {
    if (!this.veg) return false;
    const x = Math.floor((lon + 180) / 360 * 512) & 511, y = clamp(Math.floor((90 - lat) / 180 * 256), 0, 255), o = (y * 512 + x) * 4;
    return this.veg[o] < 26 || this.veg[o + 1] > 225 || this.veg[o + 2] > 140;
  }
  /** 메마른 고장인가 (둘레 어디든 건조함이 보이면) */
  dry(lat, lon) {
    if (!this.veg) return true;
    for (let j = -1; j <= 1; j++) for (let i = -1; i <= 1; i++) { const x = Math.floor((lon + 180) / 360 * 512 + i) & 511, y = clamp(Math.floor((90 - lat) / 180 * 256) + j, 0, 255); if (this.veg[(y * 512 + x) * 4 + 1] > 90) return true; }
    return false;
  }
  hide() { this.U.wildK.value = 0; this.k = 0; if (this.ok) for (const s of [...this.sets, this.shade]) s.m.visible = false; }

  /** 매 장면 (relief.update 뒤에). town: 가장 가까운 마을 { up, s } | null */
  update(camera, alt, town, dt) {
    if (!this.ok) return;
    const rl = this.relief, det = rl.detail, fine = det.fine, cp = camera.position, cr = cp.length();
    const lat = Math.asin(cp.y / cr) / D2R, lon = Math.atan2(cp.x, cp.z) / D2R;
    const agl = cr - R - rl.liftAt(lat, lon, 0);
    if (!(rl.K > 0) || agl > WILD_D || !fine.shown || !det.mid.shown || fine.z < 10 || Math.abs(lat) > 72 || this.bare(lat, lon)) return this.hide();
    // 새 지형이 들어와 솟는 동안엔 나무를 거둔다
    this.k = clamp((this.k || 0) + (fine.amt >= 1 && det.mid.amt >= 1 ? dt * 1.5 : -dt * 4), 0, 1);
    this.mat.uniforms.sizeK.value = this.k * this.k * (3 - 2 * this.k);
    this.U.wildK.value = this.mat.uniforms.sizeK.value * THREE.MathUtils.smoothstep(WILD_D - agl, 0, 0.5);
    const cl = Math.cos(lat * D2R), cs = cl > 0.62 ? 2 ** -21 : 2 ** -20, cm = cs * EQ * 1000 * cl, ref = rl.ref;
    const mx = (lon + 180) / 360, my = mercY(lat); let dx = mx - ref.mx; dx -= Math.round(dx);
    const ci = Math.floor(dx / cs / C), cj = Math.floor((my - ref.my) / cs / C);       // 카메라 바로 아래 묶음
    // 마을 자리는 비운다 (마을 땅에는 마을의 나무가 선다)
    let tx = 0, ty = 0, tr = -1;
    if (town) { tx = (town.s.lon + 180) / 360 - ref.mx; tx -= Math.round(tx); ty = mercY(town.s.lat) - ref.my; tr = 4.1; }
    // 셈해 둔 그림이 낡았으면 다시
    const w0 = this.w0 || (this.w0 = { i: 1e9, j: 1e9 }), key = `${ref.mx},${ref.my},${cs},${fine.ver},${det.mid.ver},${Math.round(this.U.doyF.value * 90)},${town ? town.s.id : 0},${this.U.imagery.value >= 1}`;
    if (key !== this.key || Math.abs(ci - w0.i) > 3 || Math.abs(cj - w0.j) > 3) {
      if (fine.amt >= 1 && det.mid.amt >= 1 && this.U.lvA.value.x > 0) {
        if (key !== this.key) this.memo.clear();
        this.key = key; w0.i = ci; w0.j = cj;
        this.win.value.set(ci * C - W / 2, cj * C - W / 2, cs, cm); this.town.value.set(tx, ty, tr, town?.s.site?.river && this.U.twK.value > 0 ? 1 : 0);
        this.pass.render(this.renderer, this.rt);
      } else if (key !== this.key) return this.hide();
    }
    // 화면에 드는 묶음 고르기
    this.fr.setFromProjectionMatrix(this.pm.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
    const chunk = C * cm / 1000, n = Math.min(W / 2 / C - 4, Math.ceil(WILD_D / chunk)), list = this.list || (this.list = []); list.length = 0;
    for (let j = -n; j <= n; j++) for (let i = -n; i <= n; i++) {
      const gx = ci + i, gy = cj + j, id = gx * 100003 + gy; let e = this.memo.get(id);
      if (!e) {
        const x = (gx + 0.5) * C * cs, y = (gy + 0.5) * C * cs, la = Math.atan(Math.sinh(Math.PI * (1 - 2 * (ref.my + y)))) / D2R, lo = (ref.mx + x) * 360 - 180;
        const off = tr > 0 && Math.hypot(x - tx, y - ty) * EQ * cl < tr - chunk;
        e = { off, v: llToVec(la, lo, 1), h: off ? 0 : rl.groundM(la, lo) / 1000, gx: gx * C, gy: gy * C };
        if (this.memo.size > 6000) this.memo.clear();
        this.memo.set(id, e);
      }
      if (e.off || e.h <= 0.002) continue;
      this.sp.center.copy(e.v).multiplyScalar(R + e.h * rl.K + 0.01); this.sp.radius = chunk * 1.25;
      const d = this.sp.center.distanceTo(cp);
      if (d - chunk > WILD_D || !this.fr.intersectsSphere(this.sp)) continue;
      list.push([d, e]);
    }
    list.sort((a, b) => a[0] - b[0]);
    const [A, B] = this.sets; let na = 0, nb = 0;
    for (const [d, e] of list) {
      if (d < NEAR_D && na < A.cap) A.org.setXY(na++, e.gx, e.gy); else if (nb < B.cap) B.org.setXY(nb++, e.gx, e.gy);
    }
    for (const [s, k] of [[A, na], [B, nb]]) { s.g.instanceCount = k; s.m.visible = k > 0; s.org.clearUpdateRanges(); s.org.addUpdateRange(0, k * 2); s.org.needsUpdate = k > 0; }
    this.shade.g.instanceCount = na; this.shade.m.visible = na > 0 && this.U.sunDir.value.dot(this.U.camUp.value) > 0.05;
    this.count = na + nb;
  }
}
