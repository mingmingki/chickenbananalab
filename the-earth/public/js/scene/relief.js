// 솟아오르는 산: 실제 고도(terrain.js)로 땅을 입체로 만든다.
//   · 지구는 원래 매끈한 공이라 산이 그림자 그림으로만 보였다. 가까이(약 1,800km 아래) 가면 공 대신
//     촘촘한 그물(가운데는 잘게, 바깥으로 갈수록 성기게 — 겹겹의 고리)을 깔고, 그물코마다 실제 높이만큼 들어 올린다.
//     그물코는 땅에 못박혀 있어서(메르카토르 격자에 맞춤) 움직여도 산이 일렁이지 않는다
//   · 높이는 조금 과장한다: 낮은 산이 많은 고장은 더, 히말라야처럼 높은 산맥은 덜
//   · 새 지형 그림이 들어올 때마다 그래픽 카드로 비탈·높이·움푹함(하늘이 얼마나 트였나)을 한 번 셈해 두고, 해가 움직이면 산 그림자를 다시 그린다
//   · 마을·카메라·손가락이 같은 높이를 쓰도록 liftAt(위도, 경도)로 알려 준다
import * as THREE from 'three';
import { R, D2R, llToVec, frameAt } from './geo.js';
import { Pass, floatOK } from './groundtex.js';
import { mercY } from './terrain.js';
import { PHONE } from '../device.js';

const clamp = THREE.MathUtils.clamp, smooth = THREE.MathUtils.smoothstep;
export const EQ = 40075.016686;          // 적도 둘레(km)
export const RINGS = 9;
export const PATCH_ALT = 1800;    // 이보다 높이 올라가면 다시 매끈한 공
const NG = PHONE ? 128 : 192;     // 고리 하나의 한 변 (칸)
export const RING_N = NG;

/** 셰이더들이 함께 쓰는 높이 읽기: vD(기준점에서 잰 메르카토르 자리) → 솟은 높이(km). lod 는 그물코 크기에 맞춘 성긴 정도 */
export const HEIGHT_GLSL = `
  uniform sampler2D dF; uniform sampler2D dM; uniform sampler2D dG; uniform sampler2D auxMap;
  uniform vec4 oF; uniform vec4 oM; uniform vec4 oG; uniform vec3 lvA; uniform vec3 lvT; uniform float exK; uniform float auxK;
  float edgeW(vec2 uv) { vec2 e = min(uv, 1.0 - uv); return smoothstep(0.0, 0.06, min(e.x, e.y)); }
  // d = 기준점에서 잰 자리, cell = 그물코 크기(메르카토르), ll = 등장방형 지도 자리, far = 카메라에서 먼 정도(0~1)
  float liftKm(vec2 d, float cell, vec2 ll, float far) {
    vec2 uf = d * oF.zw + oF.xy, um = d * oM.zw + oM.xy, ug = d * oG.zw + oG.xy;
    float wf = edgeW(uf) * lvA.x, wm = edgeW(um) * lvA.y, wg = edgeW(ug) * lvA.z;
    float h = 0.0;
    if (max(max(wf, wm), wg) < 1.0) h = textureLod(auxMap, ll, 0.0).r * 6.4 * far * auxK;
    if (wg > 0.0 && max(wf, wm) < 1.0) h = mix(h, max(textureLod(dG, ug, max(0.0, log2(cell / lvT.z))).b - 0.01, 0.0), wg);
    if (wm > 0.0 && wf < 1.0) h = mix(h, max(textureLod(dM, um, max(0.0, log2(cell / lvT.y))).b - 0.01, 0.0), wm);
    if (wf > 0.0) h = mix(h, max(textureLod(dF, uf, max(0.0, log2(cell / lvT.x))).b - 0.01, 0.0), wf);
    return h * exK;
  }`;

// 지형 그림 한 장 → 비탈(R 동쪽·G 북쪽, m/m) · 높이(B, km, 해안에서 ±10m 로 뚜렷이 갈린다) · 트임(A)
const DERIVE = `
  uniform sampler2D T; uniform float W; uniform float my0; uniform float myS; uniform float texM; varying vec2 vUv;
  vec4 rd(vec2 uv) { return texture2D(T, uv); }
  float dec(vec4 t) { return (t.r * 65280.0 + t.g * 255.0) / 3.2 - 11000.0; }
  float H(vec2 uv) { return max(dec(rd(uv)), -40.0); }
  float Hd(vec2 uv) { return dec(rd(uv)); }
  void main() {
    float psi = 3.14159265 * (1.0 - 2.0 * (my0 + vUv.y * myS));
    float m = texM / cosh(psi);                         // 한 칸의 실제 크기 (m)
    vec4 c = rd(vUv); float h0 = dec(c), hl = max(h0, -40.0), d = 1.0 / W;
    vec2 g1 = vec2(0.0), g2 = vec2(0.0), g3 = vec2(0.0), g4 = vec2(0.0); float op = 0.0, cb = c.b * 2.0;
    bool sea = h0 < -40.0;
    float lo = h0 > 0.0 ? 0.0 : -12000.0;               // 땅에서 잴 때 바다 밑은 0m 로 (바닷가 벼랑이 과장되지 않게)
    for (int i = 0; i < 8; i++) {
      float a = float(i) * 0.78539816; vec2 dir = vec2(cos(a), sin(a));
      vec4 t1 = rd(vUv + dir * d * 1.2), t2 = rd(vUv + dir * d * 2.6);
      float h1 = max(dec(t1), lo), h2 = max(dec(t2), lo), h3 = max(Hd(vUv + dir * d * 5.5), lo);
      cb += t1.b + t2.b * 0.5;
      g1 += dir * (h1 - h0); g2 += dir * (h2 - h0); g3 += dir * (h3 - h0);
      if (!sea) {
        float h4 = H(vUv + dir * d * 12.0); g4 += dir * (max(h4, max(lo, -40.0)) - hl); float h5 = H(vUv + dir * d * 26.0);
        float s = max(max(max((h1 - hl) / 1.2, (h2 - hl) / 2.6), max((h3 - hl) / 5.5, (h4 - hl) / 12.0)), (h5 - hl) / 26.0) / m;
        s = max(s, 0.0) * 1.6; op += s / sqrt(1.0 + s * s);
      }
    }
    g1 *= 0.25 / (1.2 * m); g2 *= 0.25 / (2.6 * m); g3 *= 0.25 / (5.5 * m); g4 *= 0.25 / (12.0 * m);
    // 평평한 땅은 넓게 재서 1m 단위 계단무늬를 없앤다
    // (칸이 클수록 1m 계단의 비탈은 작으므로 넓게 볼 까닭도 줄어든다)
    float q = clamp(45.0 / m, 0.12, 1.0);
    vec2 g = mix(g3, mix(g2, g1, smoothstep(0.05 * q, 0.16 * q, length(g2))), smoothstep(0.012 * q, 0.05 * q, length(g3) + length(g2) * 0.3));
    // 거의 평평한 벌판(사막·평야)은 더 넓게 재고, 비탈이 거의 없으면 눕힌다 — 1m 계단이 등고선 같은 줄로 보이지 않게
    if (!sea) { float f3 = length(g3); g = mix(g4 * smoothstep(0.0004 * q, 0.004 * q, length(g4)), g, smoothstep(0.005 * q, 0.020 * q, f3)); }
    // 해안선은 '땅 표시'를 한 번 더 번지게 한 값(cb)이 반이 되는 선으로만 정한다: 바닷가 벼랑이 톱니처럼 깨지지 않게 물가로 갈수록 높이를 눌러 준다
    cb /= 14.0;
    float k = cb * 2.0 - 1.0, hz = min((k > 0.0 ? max(h0, 0.0) : h0) * 0.001, max(k, 0.0) * 0.1 / (1.005 - min(cb, 1.0))) + k * 0.01;
    gl_FragColor = vec4(g.x, -g.y, hz, clamp(1.0 - op / 8.0, 0.04, 1.0) * step(0.5, c.a));
  }`;
// 산 그림자: 해 쪽으로 더듬어 가며 더 높은 땅이 가리는지 본다
const SHADOW = `
  uniform sampler2D D; uniform float W; uniform vec2 m0; uniform vec2 mS; uniform float texM; uniform vec3 sun; uniform float ex; varying vec2 vUv;
  void main() {
    float lo = (m0.x + vUv.x * mS.x) * 6.2831853 - 3.14159265, psi = 3.14159265 * (1.0 - 2.0 * (m0.y + vUv.y * mS.y));
    float cl = 1.0 / cosh(psi), sl = tanh(psi), m = texM * cl;
    vec3 up = vec3(cl * sin(lo), sl, cl * cos(lo)), ea = vec3(cos(lo), 0.0, -sin(lo)), no = cross(up, ea);
    vec3 s = vec3(dot(sun, ea), dot(sun, no), dot(sun, up));
    float hz = length(s.xy); vec2 dir = vec2(s.x, -s.y) / max(hz, 1e-4) / W;
    float tanE = max(s.z, 0.02) / max(hz, 1e-4), h0 = max(texture2D(D, vUv).b, 0.0), occ = 0.0, t = 1.6;
    if (s.z > -0.05) for (int i = 0; i < 15; i++) {
      float h = textureLod(D, vUv + dir * t, log2(max(1.0, t * 0.12))).b, dist = t * m * 0.001;
      occ = max(occ, ((h - h0) * ex - dist * tanE) / (dist * 0.16 + 0.004));
      t *= 1.34;
    }
    gl_FragColor = vec4(vec3(1.0 - clamp(occ, 0.0, 1.0)), 1.0);
  }`;

/** 고리 모양 그물: 꼭짓점 (i, j, 고리 번호). 1번 고리부터는 가운데가 비어 있다 */
function ringGeometry(n, rings) {
  const pos = [], idx = [], end = [];
  const a = n / 4 + 1, b = n * 3 / 4;
  for (let r = 0; r < rings; r++) {
    const map = new Int32Array((n + 1) * (n + 1)).fill(-1);
    const v = (i, j) => { const k = j * (n + 1) + i; if (map[k] < 0) { map[k] = pos.length / 3; pos.push(i, j, r); } return map[k]; };
    for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
      if (r && i >= a && i < b && j >= a && j < b) continue;
      const p = v(i, j), q = v(i, j + 1), s = v(i + 1, j), t = v(i + 1, j + 1);
      idx.push(p, q, s, q, t, s);
    }
    end.push(idx.length);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setIndex(new THREE.BufferAttribute(new Uint32Array(idx), 1));
  g.userData.end = end;
  return g;
}

/** 기준점에서 잰 메르카토르 자리 → 지구 위의 자리 (rel = 기준점에서 잰 km, 돌려주는 값 = 위쪽 방향) */
export const PLACE_GLSL = `
  uniform vec4 mRef; uniform vec3 fU; uniform vec3 fE; uniform vec3 fN; uniform vec3 p0v;
  // 기준점에서 잰 자리 d → 기준점의 위·동·북 좌표로 (작은 차이도 정확하게) + 위경도 자리
  vec3 rel; vec2 ll;
  vec3 place(vec2 d) {
    float dl = 6.2831853 * d.x, b = -6.2831853 * d.y;                       // 경도 차 · 메르카토르 높이 차
    float dp = 2.0 * atan(sinh(b * 0.5) / cosh(mRef.z + b * 0.5));          // 위도 차
    float ph = mRef.w + dp, cp = cos(ph), sh = sin(dl * 0.5);
    float e = cp * sin(dl), n = sin(dp) + cp * sin(mRef.w) * 2.0 * sh * sh;
    float um = -(e * e + n * n) / (1.0 + sqrt(max(0.0, 1.0 - e * e - n * n)));
    ll = vec2(mRef.x + d.x, ph / 3.14159265 + 0.5);
    rel = (fE * e + fN * n + fU * um) * ${R}.0;
    return fE * e + fN * n + fU * (1.0 + um);
  }`;
/** 그물의 꼭짓점 셰이더 (earth.js 의 조각 셰이더와 짝) */
export const PATCH_VERT = `
  uniform vec2 ringO[${RINGS}]; uniform float ringC[${RINGS}];
  varying vec2 vUv; varying vec3 vN; varying vec3 vW; varying vec3 vP; varying vec2 vD; varying float vH;
  ${PLACE_GLSL}
  void main() {
    int k = int(position.z + 0.5);
    vec2 g = position.xy; float c = ringC[k];
    vec2 d = ringO[k] + g * c;
    d.y = clamp(d.y, 0.0005 - mRef.y, 0.9995 - mRef.y);
    vec3 dir = place(d);
    float far = smoothstep(30.0, 90.0, length(rel + p0v));
    // 바깥 가장자리로 갈수록 한 단계 성긴 그물의 모양으로 녹아든다 (고리 사이에 틈이 없게)
    vec2 e = abs(g - ${NG / 2}.0) / ${NG / 2}.0;
    float al = smoothstep(0.72, 0.94, max(e.x, e.y));
    float cell = c * (1.0 + al);
    float h = liftKm(d, cell, vec2(fract(ll.x), ll.y), far);
    if (al > 0.0) {
      vec2 o = mod(g, 2.0); o.y = -o.y;
      if (o.x + abs(o.y) > 0.5) { float hc = 0.5 * (liftKm(d + o * c, cell, vec2(fract(ll.x), ll.y), far) + liftKm(d - o * c, cell, vec2(fract(ll.x), ll.y), far)); h = mix(h, hc, al); }
    }
    vUv = ll; vN = dir; vP = dir * ${R}.0; vD = d; vH = h;
    vec3 v = rel + p0v + dir * h; vW = v;                                    // 카메라에서 잰 자리 (작은 떨림이 없다)
    gl_Position = projectionMatrix * vec4(mat3(viewMatrix) * v, 1.0);
    #include <logdepthbuf_vertex>
  }`;

export class Relief {
  constructor(renderer, detail, uniforms) {
    this.renderer = renderer; this.detail = detail; this.U = uniforms;
    this.ok = floatOK(renderer);
    this.E = 1.5; this.K = 0;             // 과장 배율 (부드럽게 따라가는 값 · 지금 쓰는 값)
    this.aux = null;
    this.ref = { mx: 0, my: 0, lat: 0, lon: 0 };
    Object.assign(uniforms, {
      dF: { value: null }, dM: { value: null }, dG: { value: null }, shA: { value: null },
      oF: { value: new THREE.Vector4() }, oM: { value: new THREE.Vector4() }, oG: { value: new THREE.Vector4() },
      lvA: { value: new THREE.Vector3() }, lvT: { value: new THREE.Vector3(1, 1, 1) }, exK: { value: 0 }, auxK: { value: 1 }, shK: { value: 0 },
      ringO: { value: Array.from({ length: RINGS }, () => new THREE.Vector2()) }, ringC: { value: new Array(RINGS).fill(1) },
      mRef: { value: new THREE.Vector4() }, fU: { value: new THREE.Vector3() }, fE: { value: new THREE.Vector3() }, fN: { value: new THREE.Vector3() }, p0v: { value: new THREE.Vector3() },
    });
    const black = new THREE.DataTexture(new Uint8Array([0, 0, 0, 0]), 1, 1); black.needsUpdate = true;
    for (const k of ['dF', 'dM', 'dG', 'shA']) uniforms[k].value = black;
    if (!this.ok) return;
    const W = detail.fine.W;
    this.maps = detail.levels.map(lv => {
      const rt = new THREE.WebGLRenderTarget(W, W, { type: THREE.HalfFloatType, depthBuffer: false, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter, anisotropy: PHONE ? 4 : 8 });
      rt.texture.colorSpace = THREE.NoColorSpace;
      return { lv, rt, ver: -1 };
    });
    uniforms.dF.value = this.maps[0].rt.texture; uniforms.dM.value = this.maps[1].rt.texture; uniforms.dG.value = this.maps[2].rt.texture;
    this.derive = new Pass(DERIVE, { T: { value: null }, W: { value: W }, my0: { value: 0 }, myS: { value: 1 }, texM: { value: 1 } });
    // 그림자: 왼쪽 = 촘촘한 겹, 오른쪽 = 성긴 겹
    this.SS = PHONE ? 512 : 1024;
    this.shRT = new THREE.WebGLRenderTarget(this.SS * 2, this.SS, { depthBuffer: false, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter });
    this.shRT.texture.colorSpace = THREE.NoColorSpace;
    uniforms.shA.value = this.shRT.texture;
    this.shadow = new Pass(SHADOW, { D: { value: null }, W: { value: W }, m0: { value: new THREE.Vector2() }, mS: { value: new THREE.Vector2() }, texM: { value: 1 }, sun: { value: new THREE.Vector3() }, ex: { value: 1.4 } });
    this.shSun = [new THREE.Vector3(), new THREE.Vector3()]; this.shVer = [-1, -1];
    this.geo = ringGeometry(NG, RINGS);
  }
  /** 지구 전체 높이 그림을 CPU 에도 한 부 (타일이 오기 전의 먼 산) */
  setAux(img) {
    try {
      const c = document.createElement('canvas'); c.width = 1024; c.height = 512;
      const g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(img, 0, 0, 1024, 512);
      const d = g.getImageData(0, 0, 1024, 512).data; this.aux = new Uint8Array(1024 * 512);
      for (let i = 0; i < this.aux.length; i++) this.aux[i] = d[i * 4];
    } catch { this.aux = null; }
  }

  /** 그 자리의 땅 높이(m) — 마을 둘레는 고른 높이. n 을 주면 둘레 n km 의 평균 */
  groundM(lat, lon, camD = 0) {
    const mx = (((lon + 180) / 360) % 1 + 1) % 1, my = mercY(lat), o = this._o || (this._o = { w: 0, h: 0 });
    let h = 0;
    if (this.aux && camD > 30) { const x = Math.min(1023, mx * 1024 | 0), y = clamp((90 - lat) / 180 * 512 | 0, 0, 511); h = this.aux[y * 1024 + x] / 255 * 6400 * smooth(camD, 30, 90) * this.U.auxK.value; }
    for (const lv of [this.detail.far, this.detail.mid, this.detail.fine]) { lv.at(mx, my, o); if (o.w > 0) h += (Math.max(0, o.h) - h) * o.w; }
    return h;
  }
  /** 화면에 솟아 있는 높이 (km) */
  liftAt(lat, lon, camD = 0) { return this.K > 0 ? this.groundM(lat, lon, camD) * 0.001 * this.K : 0; }
  /** 둘레 r km 를 뭉뚱그린 높이 (카메라가 산을 넘을 때 덜컹거리지 않게) */
  softLift(lat, lon, r, camD) {
    if (!(this.K > 0)) return 0;
    const dl = r / 111.2, dn = dl / Math.max(0.1, Math.cos(lat * D2R));
    let s = this.liftAt(lat, lon, camD) * 2;
    for (let i = 0; i < 6; i++) { const a = i * Math.PI / 3; s += this.liftAt(lat + Math.sin(a) * dl, lon + Math.cos(a) * dn, camD); }
    return s / 8;
  }

  /** 과장 배율: 둘레 산의 높낮이 차가 작으면 더 크게, 높은 산맥이면 덜 */
  targetE(lat, lon, alt) {
    const r = clamp(alt * 0.35, 6, 220), dl = r / 111.2, dn = dl / Math.max(0.1, Math.cos(lat * D2R));
    let lo = 1e9, hi = -1e9;
    for (let i = 0; i < 24; i++) { const a = i * 2.39996, q = Math.sqrt((i + 0.5) / 24), h = this.groundM(lat + Math.sin(a) * dl * q, lon + Math.cos(a) * dn * q, 100); lo = Math.min(lo, h); hi = Math.max(hi, h); }
    const rel = hi - lo;
    const local = THREE.MathUtils.lerp(1.9, 1.05, smooth(rel, 500, 3600));
    return local * THREE.MathUtils.lerp(1, 2.1, smooth(Math.log10(alt), 1.2, 2.8));
  }

  /** 새로 들어온 지형 그림의 비탈·높이·트임을 셈하고, 해가 움직였으면 그림자도 다시 (한 장면에 하나씩) */
  bake(sunDir, alt) {
    for (const m of this.maps) {
      if (m.ver === m.lv.ver || !m.lv.shown) continue;
      const b = m.lv.box, u = this.derive.u;
      u.T.value = m.lv.tex; u.my0.value = b.y; u.myS.value = b.w; u.texM.value = b.z * EQ * 1000 / m.lv.W;
      this.derive.render(this.renderer, m.rt);
      m.ver = m.lv.ver;
      break;
    }
    const on = alt < 900;
    this.U.shK.value = clamp(this.U.shK.value + (on ? 0.04 : -0.04), 0, 1);
    if (!on) return;
    for (let i = 0; i < 2; i++) {
      const m = this.maps[i];
      if (!m.lv.shown || m.ver !== m.lv.ver) continue;
      if (this.shVer[i] === m.ver && this.shSun[i].dot(sunDir) > 0.99998) continue;
      const b = m.lv.box, u = this.shadow.u;
      u.D.value = m.rt.texture; u.m0.value.set(b.x, b.y); u.mS.value.set(b.z, b.w); u.texM.value = b.z * EQ * 1000 / m.lv.W; u.sun.value.copy(sunDir); u.ex.value = Math.max(1.3, this.K);
      this.shRT.viewport.set(i * this.SS, 0, this.SS, this.SS); this.shRT.scissor.copy(this.shRT.viewport); this.shRT.scissorTest = true;
      this.shadow.render(this.renderer, this.shRT);
      this.shVer[i] = m.ver; this.shSun[i].copy(sunDir);
      break;
    }
  }

  /** 매 장면 (카메라를 옮긴 뒤): 그물을 보고 있는 곳에 깐다. 돌려주는 값: { on: 그물을 쓰나, globe: 공도 보여야 하나 } */
  update(cur, camera, sunDir, dt) {
    const U = this.U, alt = cur.alt, lat = cur.lat, lon = ((cur.lon + 540) % 360) - 180, det = this.detail;
    U.lvA.value.set(...det.levels.map(lv => { const a = lv.amt; return a * a * (3 - 2 * a); }));
    const on = this.ok && alt < PATCH_ALT && Math.abs(lat) < 80;
    if (this.ok) this.bake(sunDir, alt);
    if (this.ok) this.maps.forEach((m, i) => { if (m.ver !== m.lv.ver) U.lvA.value.setComponent(i, 0); });
    // 과장 배율은 천천히 따라간다
    if (on) { const e = this.targetE(lat, lon, alt); this.E += (e - this.E) * (this.jump ? 1 : 1 - Math.exp(-dt * 1.2)); this.jump = false; } else this.jump = true;
    this.K = on ? this.E * (1 - smooth(alt, 650, PATCH_ALT * 0.94)) : 0;
    U.exK.value = this.K;
    // 기준점: 가까운 1/256 칸 모서리 (무늬 그림이 이어지는 자리)
    const mx = (lon + 180) / 360, my = mercY(lat), Q = 256;
    const rf = this.ref; rf.mx = on ? Math.round(mx * Q) / Q : 0; rf.my = on ? Math.round(my * Q) / Q : 0;
    const off = (lv, v) => {
      if (!lv.shown) return v.set(-9, -9, 0, 0);
      let dx = rf.mx - lv.box.x;
      if (on) dx -= Math.round(dx - lv.box.z / 2);      // 날짜변경선을 넘어도 이어지게
      return v.set(dx / lv.box.z, (rf.my - lv.box.y) / lv.box.w, 1 / lv.box.z, 1 / lv.box.w);
    };
    off(det.fine, U.oF.value); off(det.mid, U.oM.value); off(det.far, U.oG.value);
    U.lvT.value.set(...det.levels.map(lv => (lv.box.z || 1) / lv.W * 1.5));
    if (!on) return { on: false, globe: true };
    const psi = Math.PI * (1 - 2 * rf.my), rlat = Math.atan(Math.sinh(psi)), rlon = rf.mx * 2 * Math.PI - Math.PI;
    U.mRef.value.set(rf.mx, rf.my, psi, rlat);
    const f = frameAt(rlat / D2R, rlon / D2R);
    U.fU.value.copy(f.up); U.fE.value.copy(f.east); U.fN.value.copy(f.north);
    U.p0v.value.copy(f.up).multiplyScalar(R).sub(camera.position);
    // 보이는 데까지의 거리: 화면 모서리에서 쏜 직선이 땅과 만나는 가장 먼 곳, 하늘이 보이면 지평선까지
    const foc = llToVec(lat, lon, 1), cp = camera.position, cr = cp.length(), nad = this._n || (this._n = new THREE.Vector3());
    nad.copy(cp).divideScalar(cr);
    const hz = Math.acos(clamp((R - 0.5) / Math.max(cr, R), -1, 1)) + Math.acos(R / (R + 6)) * 0.7;
    let rad = 0; const v = this._v || (this._v = new THREE.Vector3());
    for (const [x, y] of [[-1.05, 1.05], [0, 1.05], [1.05, 1.05], [-1.05, 0], [1.05, 0], [-1.05, -1.05], [1.05, -1.05]]) {
      v.set(x, y, 0.5).unproject(camera).sub(cp).normalize();
      const b = cp.dot(v), disc = b * b - cr * cr + R * R;
      if (disc < 0 || -b < 0) { rad = Math.max(rad, hz + nad.angleTo(foc)); continue; }
      rad = Math.max(rad, v.multiplyScalar(-b - Math.sqrt(disc)).add(cp).normalize().angleTo(foc));
    }
    const cl = Math.cos(lat * D2R), rkm = rad * R * 1.08 + alt * 0.05;
    const c0 = 2 ** Math.round(Math.log2(alt * (PHONE ? 0.0062 : 0.0046) / (EQ * cl)));
    const cell0 = Math.max(c0, 2 ** -21);
    const topLat = Math.min(84.5, Math.abs(lat) + rad / D2R), need = rkm / (EQ * Math.cos((Math.abs(lat) + topLat) / 2 * D2R));
    let n = 1; while (n < RINGS && NG / 2 * cell0 * 2 ** (n - 1) < need) n++;
    for (let k = 0; k < RINGS; k++) {
      const c = cell0 * 2 ** k, s = 2 * c;
      U.ringO.value[k].set(Math.floor(mx / s) * s - NG / 2 * c - rf.mx, Math.floor(my / s) * s - NG / 2 * c - rf.my);
      U.ringC.value[k] = c;
    }
    this.geo.setDrawRange(0, this.geo.userData.end[n - 1]);
    this.rings = n;
    return { on: true, globe: Math.abs(lat) + rad / D2R > 83 };
  }
}
