// 지구: 땅과 바다를 우리가 직접 그린다 (사진을 붙이지 않는다).
//   · 해안선은 나라 다각형에 프랙탈 무늬를 더해, 확대할수록 더 세밀하고 날카롭다
//   · 숲·초원·사막·툰드라·바위산·만년설·계절 눈은 지형 자료(scripts/make-terrain.py)와 실제 높이·비탈에 따라 칠하고,
//     가까이 갈수록 숲 지붕·사구·바위 주름 같은 잔무늬(groundtex.js)가 생긴다. 산은 실제로 솟아 있다(relief.js)
//   · 바다는 깊이에 따라 색이 다르고, 가까이 가면 해안의 얕은 물빛과 물거품, 잔물결 반짝임이 보인다
//   · 낮/밤, 실제 구름, 앤들이 세운 마을의 불빛, 대기
import * as THREE from 'three';
import { R, latLonSphere, drawCountry, traceRings } from './geo.js';
import { PHONE } from '../device.js';
import { WILD_D } from './wildwood.js';
import { HEIGHT_GLSL, PATCH_VERT } from './relief.js';
import { LAND_GLSL, FIELD_GLSL, NOISE3_GLSL, RIVER_GLSL, SHORE_GLSL, WOOD_GLSL, AIR_GLSL } from './groundtex.js';

const LOGV = '#include <common>\n#include <logdepthbuf_pars_vertex>\n';
const LOGF = '#include <logdepthbuf_pars_fragment>\n';

const PHONE_MEM = () => Math.min(screen.width, screen.height) <= 540;

/** 나라 ID 지도(선택용), 땅 모양(R)·고른 나라(G)·호수(B) 그림 */
export function buildEarthTextures(countries) {
  const phone = PHONE_MEM();
  // 1) 국가 ID 지도 (선택/강조용)
  const IW = phone ? 2048 : 4096, IH = IW / 2;
  const idc = document.createElement('canvas'); idc.width = IW; idc.height = IH;
  const ig = idc.getContext('2d', { willReadFrequently: true });
  ig.fillStyle = '#000'; ig.fillRect(0, 0, IW, IH);
  countries.forEach((c, i) => {
    const id = i + 1;
    ig.fillStyle = `rgb(${id & 255},${id >> 8},0)`;
    ig.beginPath(); drawCountry(ig, c, IW, IH); ig.fill('evenodd');
  });
  const idData = ig.getImageData(0, 0, IW, IH).data;

  // 2) 부드러운 마스크: R=육지, G=선택한 나라, B=호수 (선형 보간으로 해안선이 매끈하게)
  //    (내 나라 테두리는 선으로 그리므로 그림에는 넣지 않는다: vectors.js)
  const ov = document.createElement('canvas'); ov.width = phone ? 2048 : 4096; ov.height = ov.width / 2;
  const maskS = document.createElement('canvas'); maskS.width = ov.width; maskS.height = ov.height;
  const mg = maskS.getContext('2d');
  mg.fillStyle = '#fff';
  for (const c of countries) { mg.beginPath(); drawCountry(mg, c, ov.width, ov.height); mg.fill('evenodd'); }
  const ovTex = new THREE.CanvasTexture(ov);
  ovTex.generateMipmaps = true; ovTex.minFilter = THREE.LinearMipmapLinearFilter; ovTex.magFilter = THREE.LinearFilter;
  let lakes = [];
  const paintOverlay = (selIdx = -1, myIdx = -1) => {
    const g = ov.getContext('2d');
    g.globalCompositeOperation = 'source-over';
    g.fillStyle = '#000'; g.fillRect(0, 0, ov.width, ov.height);
    g.drawImage(maskS, 0, 0);
    g.globalCompositeOperation = 'multiply'; g.fillStyle = '#ff0000'; g.fillRect(0, 0, ov.width, ov.height);
    g.globalCompositeOperation = 'lighter';
    if (selIdx >= 0) { g.fillStyle = '#00ff00'; g.beginPath(); drawCountry(g, countries[selIdx], ov.width, ov.height); g.fill('evenodd'); }
    if (lakes.length) { g.fillStyle = '#0000ff'; g.beginPath(); for (const l of lakes) drawCountry(g, l, ov.width, ov.height); g.fill('evenodd'); }
    g.globalCompositeOperation = 'source-over';
    ovTex.needsUpdate = true;
  };
  paintOverlay();

  const idTex = new THREE.CanvasTexture(idc);
  idTex.magFilter = idTex.minFilter = THREE.NearestFilter;
  idTex.generateMipmaps = false;
  /** 호수 모양 (Natural Earth): [{ rings: [[경도, 위도, …], …] }, …] */
  const setLakes = ls => { lakes = ls || []; };

  // 3) 강가: 강줄기 둘레를 번지게 칠해 둔다 — 사막을 흐르는 강(나일·인더스·티그리스) 양쪽에 초록 들판이 생긴다
  const rc = document.createElement('canvas'); rc.width = phone ? 2048 : 4096; rc.height = rc.width / 2;
  const rg = rc.getContext('2d');
  rg.fillStyle = '#000'; rg.fillRect(0, 0, rc.width, rc.height);
  const riverTex = new THREE.CanvasTexture(rc);
  riverTex.generateMipmaps = true; riverTex.minFilter = THREE.LinearMipmapLinearFilter; riverTex.magFilter = THREE.LinearFilter;
  /** lines: [{ rank, pts: [경도, 위도, …] }, …] */
  const setRiverBanks = lines => {
    const k = rc.width / 4096;
    const WIDTH = [2.4, 1.8, 1.3, 1.0];                        // 큰 강일수록 넓은 강가 (4096 그림 기준 칸)
    const byClass = WIDTH.map(() => []);
    for (const l of lines) byClass[l.rank <= 2 ? 0 : l.rank <= 4 ? 1 : l.rank <= 6 ? 2 : 3].push(l.pts);
    rg.lineCap = rg.lineJoin = 'round';
    // 넓고 옅게 → 좁고 진하게 세 번 (흐림 필터 없이도 부드럽게 번진다)
    for (const [wMul, a] of [[2.4, 0.25], [1.5, 0.45], [1.0, 0.9]]) {
      rg.strokeStyle = `rgba(255,255,255,${a})`;
      byClass.forEach((ls, ci) => {
        rg.lineWidth = Math.max(1, WIDTH[ci] * wMul * k);
        rg.beginPath();
        for (const off of [-rc.width, 0, rc.width]) traceRings(rg, ls, rc.width, rc.height, off, { open: true });
        rg.stroke();
      });
    }
    riverTex.needsUpdate = true;
  };
  return { idTex, idData, IW, IH, ovTex, paintOverlay, setLakes, riverTex, setRiverBanks };
}

const TL = new THREE.TextureLoader();
const loadTex = (f, base = '') => new Promise((res, rej) => TL.load(`${base}/textures/earth/${f}`, t => {
  t.wrapS = THREE.RepeatWrapping; t.anisotropy = 8;
  res(t);
}, undefined, rej));
/** 지형 자료 (높이·물·깊이 / 식생·건조함·얼음 / 계절 눈·붉은 정도) + 구름. 실패하면 null */
export function loadEarthData(base = '') {
  return Promise.all(['aux-2k.png', 'terrain-2k.png', 'climate-1k.png', 'clouds-2k.jpg'].map(f => loadTex(f, base)))
    .then(([aux, terrain, climate, clouds]) => ({ aux, terrain, climate, clouds }))
    .catch(() => null);
}

const BLACK = new THREE.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1); BLACK.needsUpdate = true;
// 자료가 오기 전: 높이 0 · 물 0 · 얕은 바다 / 초원 정도
const AUX0 = new THREE.DataTexture(new Uint8Array([0, 0, 40, 255]), 1, 1); AUX0.needsUpdate = true;
const TERR0 = new THREE.DataTexture(new Uint8Array([110, 50, 0, 255]), 1, 1); TERR0.needsUpdate = true;
export function makeEarth(textures) {
  const lightsCanvas = document.createElement('canvas');
  lightsCanvas.width = 2048; lightsCanvas.height = 1024;
  const lightsTex = new THREE.CanvasTexture(lightsCanvas);
  lightsTex.colorSpace = THREE.SRGBColorSpace;

  // 땅의 결 그림(groundtex.js)이 오기 전: 가운데 값
  const MID = new THREE.DataTexture(new Uint8Array([128, 128, 128, 128]), 1, 1); MID.needsUpdate = true;
  const uniforms = {
    auxMap: { value: AUX0 }, terrMap: { value: TERR0 }, climMap: { value: BLACK }, cloudMap: { value: BLACK },
    idMap: { value: textures.idTex }, lightsMap: { value: lightsTex }, ovMap: { value: textures.ovTex }, riverMap: { value: textures.riverTex },
    sunDir: { value: new THREE.Vector3(1, 0, 0) }, hoverId: { value: -1 }, myId: { value: -1 }, lightsFade: { value: 1 },
    season: { value: 0.5 },        // 0 = 북반구 한여름(7월), 1 = 북반구 한겨울(1월)
    doyF: { value: 0.5 },          // 한 해 가운데 어디쯤인가 (0~1, 단풍철을 가리는 데 쓴다)
    imagery: { value: 0 },         // 지형 자료가 들어왔나 (0 → 1 로 서서히)
    relief: { value: 1 },          // 지형 음영 세기
    borderAlpha: { value: 0 },     // (국경선은 이제 선으로 그린다: vectors.js)
    cloudShift: { value: 0 },      // 구름이 흘러간 정도 (구름 그림자와 같이)
    cloudAmt: { value: 0.85 },
    time: { value: 0 },
    camAlt: { value: 20000 },                   // 카메라 높이 (km)
    camUp: { value: new THREE.Vector3(0, 1, 0) }, // 카메라 바로 위 방향
    mtnT: { value: MID }, cnpT: { value: MID }, nseT: { value: MID }, grsT: { value: MID },   // 바위 주름 · 숲 지붕 · 얼룩 · 풀밭 (그림은 모두 합쳐 16장까지만 쓸 수 있다)
    wildK: { value: 0 },                        // 가까이에 진짜 나무가 서 있나 (wildwood.js)
    // 보고 있는 마을의 자리와 강 (townland.js 의 강을 마을 땅 바깥으로 이어 그린다: setTown)
    twC: { value: new THREE.Vector3(0, 0, 0) }, twE: { value: new THREE.Vector3(1, 0, 0) }, twS: { value: new THREE.Vector3(0, 0, 1) }, twA: { value: new THREE.Vector4() }, twB: { value: new THREE.Vector4() }, twO: { value: new THREE.Vector4() }, twL: { value: new THREE.Vector3() }, twSd: { value: 0 }, twH: { value: 0 }, twN: { value: new THREE.Vector2() }, twK: { value: 0 },
    // 실제 지형(비탈·높이·트임·그림자)과 솟은 정도는 relief.js 가 채운다
  };
  const fragmentShader = LOGF + `
      uniform sampler2D terrMap; uniform sampler2D climMap; uniform sampler2D cloudMap;
      uniform sampler2D idMap; uniform sampler2D lightsMap; uniform sampler2D ovMap; uniform sampler2D riverMap;
      uniform sampler2D mtnT; uniform sampler2D cnpT; uniform sampler2D nseT; uniform sampler2D grsT; uniform sampler2D shA; uniform float shK; uniform float wildK;
      uniform vec3 sunDir; uniform float hoverId; uniform float myId; uniform float lightsFade;
      uniform float season; uniform float doyF; uniform float imagery; uniform float relief; uniform float cloudShift; uniform float cloudAmt; uniform float time;
      uniform float camAlt; uniform vec3 camUp;
      uniform vec3 twC; uniform vec3 twE; uniform vec3 twS; uniform vec4 twA; uniform vec4 twB; uniform vec4 twO; uniform vec3 twL; uniform int twSd; uniform float twH; uniform vec2 twN; uniform float twK;
      varying vec2 vUv; varying vec3 vN; varying vec3 vW; varying vec3 vP; varying vec2 vD;
      #ifdef PATCH
        varying float vH;                                   // 솟은 높이 (km)
      #endif
      ${HEIGHT_GLSL}
      ${FIELD_GLSL}
      ${LAND_GLSL}
      ${WOOD_GLSL}
      ${AIR_GLSL}
      // 프랙탈 잡음 (해안선 흔들기). 단계마다 무늬를 돌려(M3) 격자 결이 안 보이게 하고,
      // 화면 한 점(px km)보다 잘아지는 단계는 서서히 지워서 확대·축소할 때 이음매가 생기지 않게 한다.
      float lodW(float s, float px) { return clamp(s / px * 0.5 - 1.0, 0.0, 1.0); }   // 2px 에서 0, 4px 에서 1
      // cut·cs: 실제 해안이 있는 곳(cut → 1)에선 cs 보다 큰 무늬를 빼고 그보다 잔 것만 얹는다
      float fbmCut(vec3 p, float s0, float px, float cut, float cs) {
        px = max(px, 0.02);                       // 40m 보다 잘게는 쌓지 않는다 (그 아래는 마을 땅이 맡는다)
        vec3 q = p / s0; float s = s0, a = 0.5, v = 0.0;
        for (int i = 0; i < MAXOCT; i++) {
          float w = lodW(s, px);
          if (w <= 0.0) break;
          w *= 1.0 - cut * smoothstep(cs, cs * 2.0, s);
          v += a * w * (noise3(q) - 0.5);
          q = M3 * q * 2.0 + 1.7; s *= 0.5; a *= 0.62;
        }
        return v;
      }
      float fbmTo(vec3 p, float s0, float px) { return fbmCut(p, s0, px, 0.0, 1.0); }
      // 화면 한 점보다 잘아지는 무늬는 평균값(0.5)으로 녹인다 — 멀리서 지글거리지 않게
      float nl(vec3 p, float s, float px) { return mix(0.5, noise3(p / s), smoothstep(px * 1.5, px * 5.0, s)); }
      ${RIVER_GLSL}
      ${SHORE_GLSL}
      // 겹마다의 그림 자리 (공으로 그릴 때는 날짜변경선을 넘는 칸을 감는다)
      vec2 lvUv(vec4 o) {
        #ifdef PATCH
          return vD * o.zw + o.xy;
        #else
          return vec2(fract(vD.x + o.x / max(o.z, 1e-6)) * o.z, vD.y * o.w + o.y);
        #endif
      }
      // 비탈에 결 그림을 바르기: 위·동·남 세 쪽에서 비춘 것을 비탈에 맞춰 섞는다 (위에서만 비추면 벼랑에서 길게 늘어진다)
      // (평평한 땅은 위에서 한 번만 읽는다. 갈래의 경계에서는 비율이 0 이라, 밉맵이 어긋나도 눈에 띄지 않는다)
      vec4 triG(sampler2D T, vec3 q, vec3 w) {
        vec4 c = vec4(0.0); vec2 qy = q.xz, qx = q.zy, qz = q.xy;
        if (w.y > 0.0) c += texture2D(T, qy) * w.y;
        if (w.x > 0.0) c += texture2D(T, qx) * w.x;
        if (w.z > 0.0) c += texture2D(T, qz) * w.z;
        return c;
      }
      #define tri(T, k, P) triG(T, gq.P * (k), gw.P)
      // 결 그림을 돌려 읽어 되풀이가 눈에 띄지 않게 (정수 행렬이라 이어진다: 크기 √5 배, 26.6도)
      const mat2 RT = mat2(2.0, -1.0, 1.0, 2.0);
      void main() {
        #include <logdepthbuf_fragment>
        vec3 n = normalize(vN);
        float ndl = dot(n, sunDir);
        float day = smoothstep(-0.15, 0.2, ndl);
        float camD = length(vW);
        // 마을 땅(townland.js)이 빈틈없이 덮고 있는 자리는 어차피 안 보인다 — 비싼 셈을 하지 않는다
        // (비스듬히 멀리서 보면 지구의 둥근 배가 마을 땅 위로 비칠 수 있어, 내려다볼 때만)
        vec3 V = -vW / camD;
        if (twH > 0.5 && dot(V, n) > 0.24) { vec3 h = vP - twC; if (dot(h, h) < 6.0) { gl_FragColor = vec4(vec3(0.20, 0.25, 0.10) * (0.1 + 0.9 * day), 1.0); return; } }
        // 이 점 하나가 덮는 땅의 크기 (km)
        float px = max(length(fwidth(vW)), camD * 0.0006);
        vec4 aux = texture2D(auxMap, vUv);                  // 높이 · 물 · 깊이(호수=1)
        vec3 ov = texture2D(ovMap, vUv).rgb;                // 땅 모양 · 고른 나라 · 호수
        float lat = (vUv.y - 0.5) * 180.0, alat = abs(lat);

        // ── 지형: s = 비탈(동·북, m/m) · 높이(km) · 하늘이 트인 정도 ──
        // 지구 전체 그림(2K) 위에 실제 지형 세 겹을 얹는다 (relief.js 가 미리 셈해 둔 그림. 밉맵이 있어 멀리서도 지글거리지 않는다)
        vec2 tx = vec2(1.0 / 2048.0, 1.0 / 1024.0);
        float hE = texture2D(auxMap, vUv + vec2(tx.x, 0.0)).r - texture2D(auxMap, vUv - vec2(tx.x, 0.0)).r;
        float hN = texture2D(auxMap, vUv + vec2(0.0, tx.y)).r - texture2D(auxMap, vUv - vec2(0.0, tx.y)).r;
        vec4 s = vec4(vec2(hE / max(0.15, cos(lat * 0.01745329)), hN) * 0.164 * imagery, aux.r * 6.4 + 0.01, 1.0);
        vec2 uf = lvUv(oF), um = lvUv(oM), ug = lvUv(oG), dx = dFdx(vD), dy = dFdy(vD);
        float wf = edgeW(uf) * lvA.x, wm = edgeW(um) * lvA.y, wg = edgeW(ug) * lvA.z, sh = 1.0;
        #ifndef PATCH
          if (max(abs(dx.x), abs(dy.x)) > 0.5) { dx.x = 0.0; dy.x = 0.0; }
        #endif
        float tk = 20.0;                                    // 지금 쓰는 그림 한 칸의 크기 (km)
        float mk = 40075.0 * cos(lat * 0.01745329);
        if (wg > 0.0 && max(wf, wm) < 1.0) { s = mix(s, textureGrad(dG, ug, dx * oG.zw, dy * oG.zw), wg); tk = mix(tk, lvT.z * mk, wg); }
        if (wm > 0.0 && wf < 1.0) { s = mix(s, textureGrad(dM, um, dx * oM.zw, dy * oM.zw), wm); tk = mix(tk, lvT.y * mk, wm); }
        if (wf > 0.0) { s = mix(s, textureGrad(dF, uf, dx * oF.zw, dy * oF.zw), wf); tk = mix(tk, lvT.x * mk, wf); }
        if (shK > 0.0) {
          if (wm > 0.0) sh = mix(sh, textureLod(shA, vec2(clamp(um.x, 0.002, 0.998) * 0.5 + 0.5, um.y), 0.0).r, wm);
          if (wf > 0.0) sh = mix(sh, textureLod(shA, vec2(clamp(uf.x, 0.002, 0.998) * 0.5, uf.y), 0.0).r, wf);
          sh = mix(1.0, sh, shK);
        }
        float detW = 1.0 - (1.0 - wf) * (1.0 - wm) * (1.0 - wg);
        // 넓게 본 비탈: 골짜기 바닥·들판처럼 '대체로 평평한 곳'을 가리는 데 쓴다 (높이 자료의 1m 계단무늬에 흔들리지 않게)
        float sw = length(s.xy), cs = smoothstep(0.2, 0.8, lvT.y * mk);      // cs: 넓게 보고 있나 (칸이 큰가)
        if (wm > 0.0) sw = mix(sw, length(textureGrad(dM, um, dx * oM.zw * mix(2.0, 1.0, cs), dy * oM.zw * mix(2.0, 1.0, cs)).xy), wm);
        sw *= clamp(pow(lvT.y * mk / 0.16, 0.8), 0.9, 5.0);          // 넓은 칸으로 재면 비탈이 완만해지는 만큼 되돌린다
        float hmD = s.z * 1000.0;
        // 둘레보다 솟은 정도(km): 넓게 뭉뚱그린 높이와 견준다. 언덕 꼭대기는 평평해도 산이고, 골짜기는 비탈이 없어도 들이 아니다
        float knoll = 0.0;
        if (wm > 0.0 && cs > 0.0) knoll = (s.z - (textureLod(dM, um, 4.2).b * 0.6 + textureLod(dM, um, 5.4).b * 0.4)) * wm * cs;

        // 비탈을 따라 잰 자리(동·위·남, km)와 세 쪽에서 비추는 비율 (tri)
        vec3 gq = vec3(0.0), gw = vec3(0.0, 1.0, 0.0);
        #ifdef CLOSE
          gq = vec3(vD.x * mk, vH, vD.y * mk);
          gw = vec3(abs(s.x) * exK, 1.0, abs(s.y) * exK); gw *= gw; gw *= gw; gw /= gw.x + gw.y + gw.z; gw = max(gw - 0.2, 0.0); gw /= gw.x + gw.y + gw.z;
        #endif
        // 얼룩 잡음: 큰 얼룩(600km) · 중간(40km) · 잔 얼룩(2.4km) — 한 장에 여러 크기가 들어 있어 이걸로 모든 배율을 채운다
        vec4 n1 = texture2D(nseT, vD * 64.0), n2 = texture2D(nseT, RT * vD * 512.0), n3 = texture2D(nseT, vD * 16384.0);
        // 아주 가까이서는 더 잔 얼룩(250m)을 섞는다
        #ifdef CLOSE
          float nearK = smoothstep(9.0, 2.5, camD);
        #else
          const float nearK = 0.0;
        #endif
        vec4 nq = vec4(0.5);
        if (nearK > 0.0) { nq = tri(nseT, 2.439, xyz); n3 = mix(n3, n3 * 0.55 + nq * 0.45, nearK); }
        // 숲 가장자리를 가르는 얼룩은 더 잘게 (너무 매끈하면 숲이 여섯모꼴로 보인다). 가까이서 서는 나무(wildwood.js)와 같은 셈
        vec4 n3w = n3;
        if (camD < 90.0) n3w = mix(texture2D(nseT, vD * 16384.0) * 0.55 + texture2D(nseT, RT * vD * 65536.0) * 0.45, n3, smoothstep(55.0, 90.0, camD));
        // 식생 그림은 한 칸이 20km 라, 얼룩으로 자리를 조금씩 흔들어 읽는다 (네모난 칸이 안 보이게)
        vec2 jt = vUv + (vec2(n2.r, n2.g) - 0.5) * vec2(1.0 / 1024.0, 1.0 / 512.0) * 1.6 * smoothstep(9000.0, 2500.0, camAlt);
        // 멀리서는 큰 얼룩으로 더 넓게 흔들고 뭉뚱그려, 숲·초원·사막이 칼로 자른 듯 갈리지 않게
        #ifdef CLOSE
          const float farK = 0.0;
        #else
          float farK = smoothstep(900.0, 5000.0, camAlt);
        #endif
        jt += (vec2(n1.g, n1.b) - 0.5) * vec2(1.0 / 1024.0, 1.0 / 512.0) * 7.0 * farK;
        vec3 ter = texture2D(terrMap, jt).rgb;              // 식생 · 건조함 · 얼음
        if (farK > 0.0) ter.rg = mix(ter.rg, (textureLod(terrMap, jt, 4.0).rg + textureLod(terrMap, jt, 5.5).rg) * 0.5, farK * 0.6);
        vec3 cli = texture2D(climMap, jt).rgb;              // 계절 눈 · 붉은 정도

        // ── 해안선: 나라 다각형의 부드러운 경계 + 프랙탈 ──
        // 호수: 실제 호수 모양(ov.b)에 잔 프랙탈을 얹어 물가가 자연스럽게
        // (fwidth 는 if 안에서 쓰면 이웃 점이 안 들어온 경우 값이 엉터리가 될 수 있어 밖에서 미리 잰다)
        float lakeAA = fwidth(ov.b) * 1.5 + 0.02;
        float lake = 0.0;
        if (ov.b > 0.004) {
          float lf = ov.b - 0.5 + fbmTo(vP + 17.0, 10.0, px) * 0.5;
          lake = smoothstep(-lakeAA, lakeAA, lf);
        }
        float base = clamp(ov.r - lake, 0.0, 1.0);
        float f = base - 0.5;
        // 잔무늬 셈은 무거우므로 물가(땅과 물이 갈리는 띠)에서만 한다
        float band = smoothstep(0.0, 0.12, base) * smoothstep(1.0, 0.88, base) * (1.0 - detW * detW);
        if (band > 0.0) f += fbmTo(vP, 48.0, px) * 0.8 * band;
        if (detW > 0.0) {
          // 실제 해안: 0m 보다 높으면 땅 (나라 지도에 없는 작은 섬까지). 나라 지도(1:50m)는 해안이 뭉툭하므로
          // 해안 근처에선 실제 높이를 따르고, 안쪽 땅은 바다보다 낮아도(간척지·저지대) 땅으로 둔다
          float inland = smoothstep(0.9, 0.99, ov.r) * smoothstep(-260.0, -180.0, hmD);
          float landD = clamp(max(clamp(s.z / 0.02 + 0.5, 0.0, 1.0), inland) - lake, 0.0, 1.0);
          float fD = landD - 0.5;
          band = smoothstep(0.0, 0.1, landD) * smoothstep(1.0, 0.9, landD) * detW * detW;
          if (band > 0.0) fD += fbmCut(vP + 23.0, 48.0, px, 1.0, tk * 2.5) * 0.7 * band;
          f = mix(f, fD, detW);
        }
        float aa = max(fwidth(f), 1e-4);
        float land = smoothstep(-aa, aa, f);

        // ── 땅 ──
        float hk = max(s.z - 0.01, 0.0);                      // 높이 (km)
        vec2 gr = s.xy;
        float sl = length(gr);                                // 실제 비탈 (m/m)
        float veg = ter.r, dry = ter.g, ice = ter.b, red = cli.g;
        float win = lat > 0.0 ? season : 1.0 - season;        // 0 한여름 ~ 1 한겨울
        float aut = smoothstep(0.11, 0.03, abs(fract(doyF + (lat > 0.0 ? 0.0 : 0.5)) - 0.82)) * smoothstep(25.0, 36.0, alat);

        // 바위 주름: 실제 지형 그림보다 잔 크기만 (가까이 내려갈수록 또렷해진다). 비탈이 셀수록 거칠다
        float rug = smoothstep(0.10, 0.55, sl);
        vec2 gd = gr;
        float cav = 0.5, dkN = smoothstep(90.0, 25.0, camD);
        if (dkN > 0.0 && land > 0.0) {
          vec4 r1 = texture2D(mtnT, vD * 32768.0), r2 = texture2D(mtnT, RT * vD * 32768.0);
          vec2 q1 = (r1.xy - 0.5) * 2.0, q2 = transpose(RT) * (r2.xy - 0.5) * 0.5;
          vec2 q = (q1 + q2) * (0.05 + rug * 0.55) * dkN;
          gd += vec2(q.x, -q.y);
          cav = mix(0.5, r1.a * 0.55 + r2.a * 0.45, dkN);
          if (nearK > 0.0 && rug > 0.01) {
            vec4 r4 = tri(mtnT, 6.6667, xyz);
            gd += (r4.xy - 0.5) * vec2(1.0, -1.0) * rug * 0.8 * nearK;
            cav = mix(cav, r4.a, nearK * 0.45 * smoothstep(0.01, 0.1, rug));
          }
        }
        // 멀리서(실제 지형 그림이 없을 때) 산맥은 잔주름을 얹어 준다
        if (detW < 1.0) {
          vec4 r3 = texture2D(mtnT, vD * 128.0);
          vec2 q3 = (r3.xy - 0.5) * smoothstep(0.35, 1.6, hk) * 0.10 * (1.0 - detW);
          gd += vec2(q3.x, -q3.y);
        }
        float slD = mix(sl, length(gd), 0.6);

        Ground G = landColors(veg, dry + (n2.r - 0.5) * 0.25, red, alat, aut, win * smoothstep(24.0, 38.0, alat), vec2(n2.g * 0.55 + n3.r * 0.45, n1.g * 0.3 + n3.g * 0.7));
        // 숲: 식생 지도 + 얼룩으로 덩어리지고, 비탈엔 더 남아 있고, 나무 한계선 위로는 없다
        float tl = lineKm(alat);
        // 사람 사는 골짜기 바닥은 들판이 된다 (열대 우림은 바닥까지 숲)
        float valley = valleyK(sw, hk) * detW * (1.0 - cs * 0.35) * (1.0 - smoothstep(0.0, 0.05, knoll));
        float fd = woodBase(veg, dry, alat, sign(lat), max(smoothstep(0.05, 0.22, sw) * (1.0 - cs * 0.45), smoothstep(-0.03, 0.09, knoll)), gr.y, valley, vec3(n1.r, n2.r, n3w.r));
        float soft = max(farK, smoothstep(0.15, 0.7, px) * 0.45);       // 멀리서는 숲 가장자리가 칼로 자른 듯하지 않게
        float wood = smoothstep(0.42 - soft * 0.16, 0.60 + soft * 0.20, fd) * treeLine(alat, hk, n3w.g) * (1.0 - smoothstep(0.55, 0.85, dry));
        // (메마르지도 푸르지도 않은 곳은 추수가 끝난 들판이다 — 맨땅이 아니라 풀·밭으로)
        float green = max(smoothstep(0.02, 0.42, veg + (n2.g - 0.5) * 0.3 + (n3.g - 0.5) * 0.15), 1.0 - smoothstep(0.42, 0.84, dry + (n2.g - 0.5) * 0.3 + (n3.g - 0.5) * 0.15));
        vec3 col = mix(G.bare, G.grass, green);
        // 강가의 초록 들판: 메마른 땅일수록 또렷하다 (가장자리는 프랙탈로 들쭉날쭉)
        float rv = texture2D(riverMap, vUv).r;
        float rvAA = fwidth(rv) * 1.5 + 0.025;
        if (rv > 0.01) {
          float re = rv - 0.42 + fbmTo(vP + 40.0, 7.0, px) * 0.5;
          float rb = smoothstep(-rvAA, rvAA, re) * (1.0 - smoothstep(0.04, 0.12, sw));
          col = mix(col, vec3(0.085, 0.145, 0.032), rb * smoothstep(0.2, 0.7, dry) * (1.0 - veg * 0.6) * 0.85);
        }
        // 들녘: 평지·적당히 푸른 땅·온대~열대에 논밭이 모여 있다 (중간 배율부터 보인다)
        float flat0 = (1.0 - smoothstep(0.35, 1.2, hk)) * (1.0 - smoothstep(0.02, 0.07, sw));
        float farm = land * farmAmt(veg, dry, ice, alat, flat0, valley, vec2(n1.g, n2.g));
        if (farm > 0.001) {
          float fall = smoothstep(0.13, 0.05, abs(fract(doyF + (lat > 0.0 ? 0.0 : 0.5)) - 0.78));
          Farm F = farmland(vD * 65536.0, mk / 65536.0, px, fall, smoothstep(0.6, 0.9, win) * smoothstep(20.0, 34.0, alat), G.grass);
          F.col *= mix(mix(vec3(0.78, 0.98, 0.74), vec3(1.26, 1.10, 0.92), smoothstep(0.32, 0.62, n2.b * 0.5 + n3.g * 0.5)), vec3(1.0), F.w);      // 조각이 안 보일 만큼 멀리선 넓은 얼룩으로
          col = mix(col, F.col * (0.9 + n3.r * 0.2), farm * mix(0.58, 0.78, smoothstep(0.35, 0.08, px)));
          col = mix(col, mix(G.bare, G.grass, 0.5), F.dyke * farm * 0.42);
          // 이랑과 고랑 (townland.js 와 같은 셈)
          float sp = mix(1.3, 2.6, fract(F.id * 17.0)), rowK = smoothstep(sp * 0.45, sp * 0.12, px * 1000.0) * (1.0 - F.dyke) * farm;
          if (rowK > 0.0) { float ph = (dot(vD, F.dir) * mk * 1000.0 / sp + (n3.r - 0.5) * 0.35) * 6.2831853; col = mix(col, mix(G.bare * 0.62 + 0.02, col * 1.25, smoothstep(0.25, 0.75, 0.5 - 0.5 * cos(ph))), rowK * 0.42); vec2 fd = F.dir * sin(ph) * rowK * 0.34; gd += vec2(fd.x, -fd.y); }
          wood *= 1.0 - farm * smoothstep(0.35, 0.6, F.w + 0.3) * 0.8;
        }
        // 가까이서: 숲은 나무 하나하나의 둥근 지붕이, 들판엔 풀 얼룩이 보인다
        float cn = smoothstep(26.0, 7.0, camD) * mix(smoothstep(0.25, 1.6, camD), smoothstep(${(WILD_D * 0.45).toFixed(2)}, ${(WILD_D * 0.95).toFixed(2)}, camD), wildK);   // (코앞에선 진짜 나무가 서므로 그림은 녹인다)
        float floorK = wildK * (1.0 - smoothstep(${(WILD_D * 0.45).toFixed(2)}, ${(WILD_D * 0.95).toFixed(2)}, camD));
        vec3 fcol = mix(G.forest, vec3(0.048, 0.046, 0.021) + G.forest * 0.35, floorK * 0.8);      // 나무 밑: 낙엽과 이끼
        vec2 cg = vec2(0.0);
        // 넓은 숲(밀림·침엽수림)을 하늘에서 볼 때: 물골을 따라 짙고, 둔덕은 옅고, 군데군데 다른 나무가 섞인다
        #ifndef CLOSE
        float wideK = wood * smoothstep(9.0, 30.0, camD) * smoothstep(1500.0, 500.0, camD) * (1.0 - smoothstep(0.04, 0.16, sw) * 0.75);
        if (wideK > 0.0) {
          vec4 w1 = texture2D(mtnT, vD * 3072.0 + 0.3), w2 = texture2D(mtnT, RT * vD * 6144.0);
          float dr = w1.a * 0.58 + w2.a * 0.42;
          fcol *= mix(1.0, 0.22 + dr * 1.60, wideK); fcol = mix(fcol, fcol * vec3(1.75, 1.25, 0.80), smoothstep(0.40, 0.62, n2.b * 0.6 + n1.g * 0.4) * wideK * 0.65);
          vec2 wg2 = ((w1.xy - 0.5) * 0.9 + transpose(RT) * (w2.xy - 0.5) * 0.25) * wideK * 0.16; gd += vec2(wg2.x, -wg2.y);
        }
        #endif
        if (cn > 0.0 && wood > 0.0) {
          vec4 c1 = texture2D(cnpT, vD * 131072.0);
          cg = (c1.xy - 0.5) * 1.5 * cn;
          fcol *= mix(1.0, (0.45 + c1.b * 0.9) * (0.8 + c1.a * 0.45), cn);
        }
        wood = mix(smoothstep(0.0, 1.0, wood), smoothstep(0.08, 0.62, wood), smoothstep(40.0, 12.0, camD));      // 가까이선 진짜 나무가 서는 자리(wildwood.js)와 같게
        col = mix(col, fcol, wood);
        gd += vec2(cg.x, -cg.y) * wood;
        // 나무 한계선 위: 풀밭 → 돌밭 → 바위
        float alpK = smoothstep(tl - 0.3, tl + 0.3, hk + (n3.r - 0.5) * 0.5);
        col = mix(col, G.alp, alpK * (1.0 - smoothstep(0.55, 0.85, dry)));
        col = mix(col, mix(G.alp, G.rock * 1.15, 0.8), smoothstep(tl + 0.3, tl + 1.1, hk + (n3.g - 0.5) * 0.8) * 0.92);
        col = mix(col, G.alp * 0.95, smoothstep(56.0, 68.0, alat) * (1.0 - wood) * 0.6);
        // 벼랑엔 바위가 드러난다 (메마른 땅에선 완만해도)
        float rkT = mix(0.62, 0.20, smoothstep(0.35, 0.8, dry) * (1.0 - veg));
        float lk = lushK(veg, dry, treeLine(alat, hk + 0.2, n3.g)) * (1.0 - ice), scr = lk * (1.0 - wood) * land * smoothstep(0.20, 0.48, sl + (n3.r - 0.5) * 0.35);
        col = mix(col, G.forest * mix(0.85, 1.75, n3.g) * (0.62 + cav * 0.7), scr * 0.85);
        rkT = mix(rkT, 0.98, lk);
        float rk = smoothstep(rkT, rkT * 1.7, slD + (cav - 0.5) * 0.35 + (n3.b - 0.4) * 0.25 - wood * 0.18) * mix(1.0, smoothstep(0.05, 0.16, sw), smoothstep(0.35, 0.8, dry) * (1.0 - veg) * detW);
        vec3 rcol = G.rock * (0.62 + cav * 0.8) * mix(vec3(1.0), vec3(1.12, 1.0, 0.86), n2.r);
        col = mix(col, rcol, rk * (1.0 - ice));
        // 사막: 울퉁불퉁한 돌밭은 짙게, 모래벌엔 바람결 사구
        #if defined(CLOSE) && !defined(DRY)
        const float dz = 0.0;
        #else
        float dz = smoothstep(0.45, 0.8, dry) * (1.0 - smoothstep(0.08, 0.3, veg)) * land;
        if (dz > 0.0) {
          float erg = smoothstep(0.36, 0.62, n1.r * 0.6 + n2.r * 0.4 + 0.04) * (1.0 - smoothstep(0.8, 1.6, hk));   // 모래바다
          float stony = smoothstep(mix(0.012, 0.07, erg), mix(0.07, 0.26, erg), sw) * 0.8 + smoothstep(0.40, 0.72, n2.g * 0.6 + n1.g * 0.4) * 0.45 * (1.0 - erg);
          col = mix(col, mix(G.rock * 1.35, G.bare * 0.62, 0.45), clamp(stony, 0.0, 1.0) * dz * 0.8);
          float sandy = dz * (1.0 - smoothstep(0.10, 0.24, sw)) * erg;
          if (sandy > 0.0) {
            // 사구: 바람 부는 쪽은 완만하고 반대쪽은 가파른 물결 두 크기
            vec2 w2 = vec2(0.87, 0.49);
            vec4 w3 = textureLod(nseT, RT * vD * 512.0, 4.0), w4 = textureLod(nseT, vD * 16384.0, 4.0);   // 뭉뚱그린 얼룩으로 물결을 휜다
            float ph = dot(vD, w2) * 26214.4 + (w3.g - 0.5) * 4.5 + (w4.r - 0.5) * 0.9, ph2 = dot(vD, vec2(0.94, 0.34)) * 131072.0 + (w4.g - 0.5) * 4.0 + (w3.r - 0.5) * 18.0;
            float x1 = fract(ph), x2 = fract(ph2);
            float d1 = x1 < 0.72 ? 0.16 : -0.41, d2 = x2 < 0.7 ? 0.12 : -0.28;
            float k1 = smoothstep(0.55, 0.12, px) * smoothstep(0.0, 0.1, min(x1, abs(x1 - 0.72))) , k2 = smoothstep(0.10, 0.025, px) * smoothstep(0.0, 0.12, min(x2, abs(x2 - 0.7)));
            float swell = smoothstep(0.30, 0.62, w3.r * 0.55 + w4.g * 0.45);      // 언덕이 높은 데와 낮은 데
            vec2 dg = w2 * (d1 * k1 * (0.25 + swell) + d2 * k2 * 0.8) * sandy * (0.5 + n2.b);
            gd += vec2(dg.x, -dg.y);
            col = mix(col, G.bare * 1.12, sandy * 0.6);
          }
        }
        #endif
        // 코앞의 땅: 풀잎과 풀 더미, 흙과 잔돌, 바위의 거친 결 (비탈에서도 늘어지지 않는다)
        #ifdef CLOSE
          float closeK = smoothstep(1.25, 0.2, camD) * land;
          if (closeK > 0.0) {
            float gritK = smoothstep(0.55, 0.12, camD), bladeK = smoothstep(0.75, 0.35, camD); vec4 b1 = vec4(0.5), so = vec4(0.5), nz = nq * 0.55 + tri(nseT, 13.7, zyx) * 0.45;
            if (bladeK > 0.0) b1 = tri(grsT, 111.111, xyz);
            if (gritK > 0.0) so = mix(so, tri(mtnT, 136.986, zyx), gritK);
            // 떨기나무와 풀 더미가 무리 지어 (수백 m 밖에서도 풀밭이 밋밋하지 않게)
            float bush = (1.0 - rk) * (1.0 - wood) * smoothstep(0.10, 0.3, veg) * (1.0 - alpK * 0.7) * (1.0 - farm) * closeK * smoothstep(1.4, 0.7, camD); vec4 bs = vec4(0.5);
            if (bush > 0.0) bs = tri(cnpT, 16.129, xyz);
            bush *= smoothstep(0.46, 0.60, nz.r * 0.5 + n3.r * 0.3 + bs.a * 0.24) * smoothstep(0.12, 0.42, bs.b);
            col = mix(col, G.forest * (0.55 + bs.b * 0.9), bush * 0.85); gd += vec2(bs.x - 0.5, 0.5 - bs.y) * 1.3 * bush;
            float open = (1.0 - wood) * (1.0 - rk), dirt = smoothstep(0.56, 0.70, nz.g * 0.7 + n3.g * 0.3 + rug * 0.10 + dz) * open, turf = open * (1.0 - dirt) * (1.0 - smoothstep(0.5, 0.8, dry)) * closeK;
            col = mix(col, mix(G.bare, vec3(0.27, 0.205, 0.125), 0.5) * (0.6 + so.a * 0.8), dirt * closeK * 0.6 * (1.0 - dz * 0.7));
            col *= mix(1.0, 0.52 + 1.30 * b1.b, turf * bladeK); col *= mix(vec3(1.0), mix(vec3(0.84, 0.95, 0.80), vec3(1.18, 1.08, 0.90), b1.a), turf * bladeK * 0.8);
            float lit0 = wood * floorK * closeK, fineK = turf * 0.35 * smoothstep(0.25, 0.05, camD); vec4 b2 = vec4(0.5); if (lit0 + fineK > 0.0) b2 = tri(grsT, 322.58, zyx);                 // 숲 바닥의 낙엽과 풀
            col *= mix(1.0, 0.50 + 1.25 * b2.b, max(lit0, fineK)); col = mix(col, vec3(0.115, 0.080, 0.036) * (0.5 + b2.a), lit0 * smoothstep(0.45, 0.65, nz.g) * 0.36);
            gd += vec2(b2.x - 0.5, 0.5 - b2.y) * 0.8 * lit0;
            col *= mix(1.0, 0.62 + so.a * 0.75, closeK * max(rk, max(dirt, wood * floorK) * 0.8));
            col *= 1.0 + (nz.b - 0.42) * 0.55 * closeK;
            vec2 mg = (b1.xy - 0.5) * 0.95 * turf * bladeK + (so.xy - 0.5) * (rk * 1.3 + dirt * 0.9) * closeK + (nz.rg - 0.5) * 0.35 * closeK;
            gd += vec2(mg.x, -mg.y);
          }
        #endif
        if (nearK > 0.0) {
          // 몇 km 밖의 민둥한 비탈: 돌밭과 풀밭이 얼룩지고 잔 굴곡에 그늘이 진다
          float bk = nearK * (1.0 - wood) * land;
          col = mix(col, G.rock * 1.25, alpK * smoothstep(0.44, 0.60, n3.b * 0.6 + n2.g * 0.4) * bk * 0.55);
          col *= 1.0 + ((n3.b - 0.42) * 0.50 + (n3.r - 0.5) * 0.45) * bk;
          gd += vec2(n3.r - 0.5, n3.g - 0.5) * 0.42 * bk * (0.5 + alpK);
        }
        // 만년설: 적도 쪽은 아주 높은 봉우리만, 극지방으로 갈수록 낮은 산까지. 가파른 벼랑엔 못 쌓이고 그늘진 쪽에 더 남는다
        float sln = max(5.25 - max(alat - 27.0, 0.0) * 0.118, 0.08);
        float cold = win * smoothstep(25.0, 42.0, alat);
        float shade = gr.y * sign(lat) * -1.0;                  // + 면 볕이 덜 드는 쪽
        float sn = smoothstep(-0.30, 0.30, hk - sln + cold * 1.15 + (n3.r - 0.5) * 0.36 + (n2.g - 0.5) * 0.75 + (n1.r - 0.5) * 0.35 - shade * 0.35);
        // 계절 눈: 북반구는 1월, 남반구는 7월에 하얗다 (얼룩덜룩 녹고, 숲에선 나무 사이로 비친다)
        float ss = cli.r * smoothstep(0.15, 0.85, win);
        ss = smoothstep(0.12, 0.55, ss + (n3.g - 0.5) * 0.16 + (n2.r - 0.5) * 0.42 + (n1.b - 0.42) * 0.25 + hk * 0.12) * step(0.02, ss);
        // 가까운 마을에 눈이 왔으면 그 둘레 수십 km 도 하얗고, 녹았으면 여기도 녹아 있다 (townland.js 와 같은 셈)
        if (twN.y > 0.0) ss = mix(ss, smoothstep(0.0, 0.42, twN.x * 1.35 - (n2.g * 0.45 + n3.g * 0.55) * 0.62) * step(0.02, twN.x), twN.y * (1.0 - smoothstep(9.0, 45.0, length(vP - twC))));
        sn = max(sn, ss * (1.0 - wood * 0.45));
        sn *= 1.0 - smoothstep(0.75, 1.35, slD + (cav - 0.5) * 0.7) * 0.92;
        sn = clamp(max(sn, ice * (1.0 - smoothstep(0.7, 1.2, slD) * 0.7)), 0.0, 1.0);
        col = mix(col, SNOWC * (0.93 + n3.r * 0.09), sn);
        gd = mix(gd, gr, sn * 0.55);                            // 눈 덮인 곳은 매끈하게
        // 골짜기는 짙고 능선은 밝게 (흙과 습기의 차이)
        col *= mix(1.0, 0.72 + 0.36 * s.a, detW * (1.0 - sn * 0.6));
        col *= 0.90 + n1.r * 0.10 + n2.r * 0.10;
        // 멀리서 본 대륙: 넓은 숲·초원이 한 가지 색으로 밋밋하지 않게 짙고 옅은 곳을 둔다
        if (farK > 0.0) {
          vec4 n0 = texture2D(nseT, RT * vD * 7.0), nh = texture2D(nseT, vD.yx * 27.0);      // 2,500km · 1,500km 얼룩
          float mot = (n0.r * 0.42 + nh.g * 0.33 + n1.r * 0.25 - 0.5) * 2.0;
          col *= 1.0 + mot * mix(0.46, 0.30, smoothstep(0.4, 0.8, dry)) * farK * (1.0 - sn);
          col = mix(col, col * vec3(1.18, 1.0, 0.78), smoothstep(0.42, 0.70, n0.b * 0.5 + nh.r * 0.5) * 0.7 * farK * (1.0 - sn));
        }
        // 바닷가 모래 (가까이서만)
        float beach = (1.0 - smoothstep(0.0, max(aa * 3.0, 0.02), f)) * smoothstep(1.5, 0.15, px) * (1.0 - ice) * (1.0 - smoothstep(0.05, 0.2, sl) * detW * 0.8);
        col = mix(col, vec3(0.58, 0.47, 0.30), beach * 0.75);

        // ── 마을에서 흘러나온 강 ── 마을 땅(반지름 4.2km) 바깥으로 이어져, 멀어질수록 가늘어지다 들판에 스민다
        float brook = 0.0;
        // 마을의 바다·호수: 지구 지도로는 뭍인 곳에도 마을 앞 물이 있다. 같은 자리에 물을 깔아, 마을 땅이 스며드는 동안에도 물 밑에 논밭이 비치지 않게
        if (twN.y > 0.0 && twO.z + twL.z > 0.5 && land > 0.0) {
          vec3 tq = vP - twC; vec2 tp = vec2(dot(tq, twE), dot(tq, twS)) * 1000.0; float tr = length(tp);
          if (tr < 4600.0) {
            float cd = twO.z > 0.5 ? shoreM(tp, twO, twSd) - 12.0 : -1e4, rim = 3900.0 - tr + (n3.g - 0.5) * 420.0 + (n2.r - 0.5) * 500.0;      // 마을 쪽 물가는 마을 땅이 그리고, 여기선 건너편 물가만 마무리한다
            float in1 = twO.z > 0.5 ? min(cd, rim) : -1e4, in2 = twL.z > 0.0 ? twL.z - length(tp - twL.xy) - 20.0 : -1e4;
            float d = max(in1, in2), aw = max(px * 700.0, 3.0), k = land * twN.y;
            float sand = smoothstep(-62.0, -40.0, rim) * smoothstep(-30.0, 0.0, cd) * step(0.5, twO.z) * k; col = mix(col, vec3(0.46, 0.38, 0.245), sand); wood *= 1.0 - max(sand, step(0.0, d) * k);
            brook = smoothstep(-aw, aw, d) * k;
            col = mix(col, mix(vec3(0.030, 0.17, 0.25), vec3(0.012, 0.075, 0.155), smoothstep(20.0, 500.0, d)), brook); gd = mix(gd, vec2(0.0), brook);
          }
        }
        if (twK > 0.0) {
          vec3 tq = vP - twC; vec2 tp = vec2(dot(tq, twE), dot(tq, twS)) * 1000.0; float tr = length(tp);
          if (tr < 12500.0) {
            float rd = riverM(tp, twA, twB) + (n3.g - 0.5) * 26.0 + riverThin(tr) + smoothstep(0.05, 0.16, sw) * 60.0, rw = max(px * 700.0, 1.5);
            float k = land * twK * (twO.z > 0.5 ? 1.0 - smoothstep(-420.0, -160.0, dot(tp, twO.xy) - twO.w) : 1.0), shoal = 1.0 - smoothstep(4.0, 15.0 + n3.r * 12.0, rd);
            col = mix(col, G.grass * 0.82, (1.0 - smoothstep(12.0, 70.0, rd)) * 0.5 * k * (1.0 - wood));
            col = mix(col, vec3(0.27, 0.235, 0.185), shoal * k);
            float bk = (1.0 - smoothstep(-rw, rw, rd)) * k; brook = max(brook, bk);
            col = mix(col, mix(vec3(0.085, 0.130, 0.105), vec3(0.018, 0.070, 0.085), smoothstep(0.0, 15.0, -rd)), bk);
            gd = mix(gd, vec2(0.0), bk);
          }
        }

        // ── 바다·호수 ──
        float depth = clamp(aux.b / 0.6, 0.0, 1.0);
        depth = mix(depth, pow(smoothstep(0.0, 4200.0, -hmD), 0.6), detW);   // 실제 바다 깊이: 대륙붕·해구·해산이 보인다
        float coastW = smoothstep(-0.3, 0.0, f);
        float snowW = cli.r * smoothstep(0.35, 0.9, win);
        vec3 wcol = mix(vec3(0.030, 0.13, 0.27), vec3(0.010, 0.05, 0.145), smoothstep(0.3, 0.9, depth));
        wcol = mix(wcol, vec3(0.045, 0.23, 0.36), smoothstep(0.35, 0.05, depth) * 0.85);
        wcol = mix(wcol, vec3(0.12, 0.42, 0.47), coastW * 0.6);
        wcol = mix(wcol, vec3(0.035, 0.17, 0.27), lake);
        wcol = mix(wcol, vec3(0.80, 0.86, 0.93), lake * snowW * 0.9);   // 눈 오는 고장의 호수는 겨울에 언다
        wcol *= 1.0 + (n2.r - 0.5) * 0.16;
        wcol = mix(wcol, vec3(0.80, 0.87, 0.94), ice * (1.0 - lake) * smoothstep(48.0, 58.0, alat) * 0.85);   // 극지방의 바다 얼음
        float foam = smoothstep(-max(aa * 4.0, 0.03), 0.0, f) * smoothstep(1.2, 0.12, px);
        wcol = mix(wcol, vec3(0.80, 0.89, 0.93), foam * mix(0.55, 0.3, detW));

        vec3 c0 = mix(wcol, col, land);
        // 나라 강조: 살짝 밝게
        vec4 idc = texture2D(idMap, vUv);
        float id = floor(idc.r * 255.0 + 0.5) + floor(idc.g * 255.0 + 0.5) * 256.0;
        if (hoverId > 0.0 && abs(id - hoverId) < 0.5) c0 *= 1.12;
        c0 *= 1.0 + ov.g * 0.14;
        // 구름 그림자
        float cl = texture2D(cloudMap, vUv + vec2(cloudShift, 0.0)).r;
        float cloudS = 1.0 - smoothstep(0.25, 0.85, cl) * 0.30 * cloudAmt * imagery;

        // ── 빛: 비탈이 햇빛을 받는 만큼 밝고, 골짜기는 하늘이 덜 보여 어둡고, 산 그림자가 드리운다 ──
        vec3 east = cross(vec3(0.0, 1.0, 0.0), n);
        east = length(east) < 1e-4 ? vec3(1.0, 0.0, 0.0) : normalize(east);
        vec3 north = cross(n, east);
        // 넓게 볼수록 비탈을 과장한다 (넓은 칸으로 재면 비탈이 완만해지므로)
        float ex = mix(exK > 0.0 ? max(exK, 1.25) : 1.25, 24.0, smoothstep(-2.3, 4.6, log2(max(tk, px)))) * relief;
        vec3 nb = normalize(n - (east * gd.x + north * gd.y) * ex * land);
        float ndlb = dot(nb, sunDir);
        float up1 = smoothstep(-0.03, 0.10, ndl);                 // 해가 지평선 위에 있나
        vec3 sunC = mix(vec3(1.0, 0.56, 0.30), vec3(1.0, 0.965, 0.90), smoothstep(0.02, 0.38, ndl));
        float lightK = max(mix(ndl, ndlb, land), 0.0) * up1 * mix(1.0, sh, land) * cloudS;
        // 하늘빛: 푸르고, 위를 볼수록·트일수록 밝다
        float skyK = mix(1.0, (0.55 + 0.45 * max(dot(nb, n), 0.0)) * (0.36 + 0.64 * s.a), land);
        vec3 lit = c0 * (sunC * (lightK * 1.42 + 0.055 * up1 * land) + vec3(0.20, 0.235, 0.28) * skyK * (0.35 + 0.65 * smoothstep(-0.05, 0.5, ndl)));
        // 바다: 햇빛 반짝임 (가까이선 잔물결이 반짝인다) + 비스듬히 보면 하늘빛
        float rip = smoothstep(900.0, 30.0, camD);
        // 물결: 큰 너울(900m)·중간(250m)·잔물결(70m)이 서로 다른 빠르기로 움직인다 (화면 점보다 잘면 녹인다)
        vec2 wv = vec2(0.0);
        if (rip > 0.0 && land < 0.99) {
          float tt = time;
          wv += (vec2(nl(vP + vec3(0.0, 0.0, tt * 0.36), 0.9, px), nl(vP + vec3(5.0, tt * 0.36, 0.0), 0.9, px)) - 0.5) * 0.18;
          wv += (vec2(nl(M3 * vP + vec3(tt * 0.11, 0.0, 0.0), 0.25, px), nl(M3 * vP + vec3(9.0, 0.0, tt * 0.11), 0.25, px)) - 0.5) * 0.16;
          wv += (vec2(nl(vP.zxy + vec3(0.0, tt * 0.04, 0.0), 0.07, px), nl(vP.yzx + vec3(tt * 0.04, 3.0, 0.0), 0.07, px)) - 0.5) * 0.12;
        }
        vec3 wn = normalize(n + (east * wv.x + north * wv.y) * rip);
        vec3 Hh = normalize(sunDir + V);
        float spec = pow(max(dot(wn, Hh), 0.0), mix(110.0, 260.0, rip)) * (1.0 - land) * (1.0 - ice) * day * 0.4;
        // 비스듬히 볼수록 물이 하늘을 비춘다 (물결마다 조금씩 다르게)
        float fres = pow(1.0 - max(dot(wn, V), 0.0), 4.0) * max(1.0 - land, brook);
        lit += vec3(0.4, 0.58, 0.8) * fres * mix(0.25, 0.55, smoothstep(300.0, 5.0, camAlt)) * day;
        vec3 lights = texture2D(lightsMap, vUv).rgb;
        vec3 night = c0 * moonK(camAlt) * (0.45 + 0.55 * mix(1.0, max(dot(nb, n), 0.0) * s.a, land)) + lights * 1.8 * land * lightsFade;
        vec3 c = mix(night, lit, day) + spec * vec3(1.0, 0.93, 0.78);
        float rim = pow(1.0 - max(dot(n, V), 0.0), 4.0) * smoothstep(60.0, 900.0, camAlt);
        c += vec3(0.25, 0.5, 1.0) * rim * 0.55 * smoothstep(-0.35, 0.35, ndl);
        // 해 질 녘 띠: 색을 더하지 않고 있던 빛을 붉게 물들인다 (어두운 바다에 붉은 띠가 뜨지 않게)
        c *= mix(vec3(1.0), vec3(1.30, 0.92, 0.72), smoothstep(0.22, 0.02, abs(ndl)) * 0.75);
        // 공기 (groundtex.js 의 AIR_GLSL)
        c = airTint(c, camD, land, camAlt, dot(camUp, sunDir));
        #ifdef DBG
          c = vec3(wf, wm, wg);
        #endif
        gl_FragColor = vec4(c, 1.0);
        #include <colorspace_fragment>
      }`;
  // 휴대폰은 프랙탈을 7단계까지만 (발열·배터리) — 컴퓨터는 10단계
  const defines = { MAXOCT: PHONE ? 7 : 10 };
  const mat = new THREE.ShaderMaterial({
    defines, uniforms,
    vertexShader: LOGV + `
      varying vec2 vUv; varying vec3 vN; varying vec3 vW; varying vec3 vP; varying vec2 vD;
      void main() {
        vUv = uv; vN = normalize(mat3(modelMatrix) * normal); vP = position;
        float la = clamp((uv.y - 0.5) * 3.14159265, -1.5, 1.5);
        vD = vec2(uv.x, 0.5 - log(tan(0.78539816 + la * 0.5)) / 6.2831853);
        vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz - cameraPosition;
        gl_Position = projectionMatrix * viewMatrix * w;
        #include <logdepthbuf_vertex>
      }`,
    fragmentShader,
  });
  /** 솟아오른 땅 그물의 재질 (relief.js 의 그물에 입힌다). close: 코앞의 땅(풀잎·잔돌·낙엽)까지 — 무거우므로 낮게 내려왔을 때만 쓴다. dry: 모래언덕·돌밭까지 (메마른 고장) */
  const patchMaterial = (close, dry) => new THREE.ShaderMaterial({ defines: { ...defines, PATCH: 1, ...(close ? { CLOSE: 1 } : {}), ...(dry ? { DRY: 1 } : {}) }, uniforms, vertexShader: LOGV + HEIGHT_GLSL + PATCH_VERT, fragmentShader });
  const mesh = new THREE.Mesh(latLonSphere(R, 512, 256), mat);
  mesh.name = 'earth';

  // 구름: 실제 구름 사진이 천천히 흘러가고, 잔무늬가 조금씩 바뀐다 (사진이 없으면 절차적 구름)
  const cloudU = { sunDir: uniforms.sunDir, time: { value: 0 }, opacity: { value: 0.85 }, cloudMap: uniforms.cloudMap, imagery: uniforms.imagery, cloudShift: uniforms.cloudShift };
  const clouds = new THREE.Mesh(latLonSphere(R * 1.0045, 256, 128), new THREE.ShaderMaterial({
    uniforms: cloudU, transparent: true, depthWrite: false,
    vertexShader: LOGV + `varying vec3 vP; varying vec3 vN; varying vec2 vUv;
      void main(){ vP = normalize(position); vUv = uv; vN = normalize(mat3(modelMatrix)*normal); gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.0);
      #include <logdepthbuf_vertex>
      }`,
    fragmentShader: LOGF + `uniform vec3 sunDir; uniform float time; uniform float opacity; uniform sampler2D cloudMap; uniform float imagery; uniform float cloudShift;
      varying vec3 vP; varying vec3 vN; varying vec2 vUv;
      ${NOISE3_GLSL}
      float fbm(vec3 p){ float v=0.0; float a=0.5; for(int i=0;i<5;i++){ v+=a*noise3(p); p=p*2.03+vec3(1.7,9.2,3.1); a*=0.5; } return v; }
      void main(){
        #include <logdepthbuf_fragment>
        vec3 q = vP*3.2 + vec3(time*0.012, 0.0, time*0.007);
        float lat = vP.y;
        float th = 0.6 - 0.07*cos(lat*7.0) + 0.05*abs(lat);
        float proc = smoothstep(th, th + 0.16, fbm(q + fbm(q*1.7)*0.9)) * 0.92;
        // 사진 구름 + 시간에 따라 변하는 잔무늬 (구름이 살아 움직이게)
        float img = texture2D(cloudMap, vUv + vec2(cloudShift, 0.0)).r;
        float wob = noise3(vP * 18.0 + vec3(time * 0.02)) - 0.5;
        float real = smoothstep(0.12, 0.85, img + wob * 0.18);
        float a = mix(proc, real, imagery);
        float ndl = dot(normalize(vN), sunDir);
        float lightAmt = smoothstep(-0.2, 0.3, ndl);
        vec3 c = mix(vec3(0.02,0.03,0.05), vec3(1.0), 0.06 + lightAmt*0.94);
        gl_FragColor = vec4(c, a*opacity*(0.25+0.75*lightAmt));
        #include <colorspace_fragment>
      }`,
  }));
  clouds.name = 'clouds';

  // 대기 (바깥쪽 빛무리)
  const atmo = new THREE.Mesh(new THREE.SphereGeometry(R * 1.03, 96, 64), new THREE.ShaderMaterial({
    uniforms: { sunDir: uniforms.sunDir, camAlt: uniforms.camAlt, camUp: uniforms.camUp },
    side: THREE.BackSide, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: LOGV + `varying vec3 vN; varying vec3 vW; void main(){ vN = normalize(mat3(modelMatrix)*normal); vec4 w = modelMatrix*vec4(position,1.0); vW = w.xyz; gl_Position = projectionMatrix*viewMatrix*w;
      #include <logdepthbuf_vertex>
      }`,
    fragmentShader: LOGF + `uniform vec3 sunDir; uniform float camAlt; uniform vec3 camUp; varying vec3 vN; varying vec3 vW;
      void main(){
        #include <logdepthbuf_fragment>
        vec3 V = normalize(cameraPosition - vW);
        // 밖에서 볼 때: 지구 가장자리의 푸른 빛무리 (뒷면 법선과 시선의 각: 가장자리에서 ~0.24, 대기 끝에서 0)
        float k = clamp(dot(normalize(vN), -V) / 0.24, 0.0, 1.0);
        float glow = pow(k, 1.8);
        float sun = smoothstep(-0.45, 0.4, dot(normalize(vN), sunDir));
        vec3 c = mix(vec3(0.1,0.3,1.0), vec3(0.45,0.75,1.0), sun) * glow * (0.08 + sun * 0.9);
        // 대기 안(낮게 날 때): 하늘. 지평선은 밝고 머리 위는 짙푸르며, 해 질 녘엔 해 쪽 지평선이 붉다
        float inside = smoothstep(170.0, 45.0, camAlt);
        if (inside > 0.0) {
          vec3 dir = -V;
          float el = dot(dir, camUp);
          float sunUp = dot(camUp, sunDir);
          float dayK = smoothstep(-0.12, 0.18, sunUp);
          float hz = pow(clamp(1.0 - max(el, 0.0), 0.0, 1.0), 5.0);
          vec3 sky = mix(vec3(0.17, 0.38, 0.75), vec3(0.6, 0.72, 0.85), hz);
          float toward = max(dot(dir, sunDir), 0.0);
          // 노을: 지평선은 주황, 그 위는 분홍, 머리 위로 갈수록 보랏빛 도는 하늘
          float dusk = smoothstep(0.34, 0.03, abs(sunUp - 0.01)), hz2 = pow(clamp(1.0 - max(el, 0.0), 0.0, 1.0), 2.4), side = 0.32 + 0.68 * toward * toward;
          sky = mix(sky, vec3(0.42, 0.36, 0.62), dusk * 0.45 * (1.0 - hz2));
          sky = mix(sky, mix(vec3(0.88, 0.45, 0.50), vec3(1.12, 0.50, 0.17), smoothstep(0.35, 0.95, hz2)), dusk * hz2 * side);
          sky += vec3(1.0, 0.92, 0.75) * (pow(toward, 900.0) * 3.0 + pow(toward, 10.0) * 0.18) * smoothstep(-0.05, 0.05, sunUp);
          vec3 night = vec3(0.008, 0.012, 0.028) + vec3(0.02, 0.03, 0.05) * hz;
          night += vec3(0.42, 0.15, 0.07) * hz2 * hz2 * side * smoothstep(-0.30, -0.04, sunUp);   // 해가 진 뒤 남은 붉은 기운
          c = mix(c, mix(night, sky, dayK), inside);
        }
        gl_FragColor = vec4(c, 1.0);
        #include <colorspace_fragment>
      }`,
  }));
  atmo.name = 'atmosphere';
  atmo.renderOrder = -2;      // 하늘을 먼저: 스르르 옅어지는 마을 땅 뒤로 하늘이 비쳐야 한다

  const group = new THREE.Group();
  group.add(mesh, clouds, atmo);
  return {
    group, mesh, clouds, atmo, uniforms, cloudU, lightsCanvas, lightsTex, patchMaterial,
    /** 보고 있는 마을을 알려 준다 (강과 쌓인 눈을 마을 땅 밖으로 잇는다). k = 0 이면 그리지 않는다 */
    setTown(t, k) {
      const U = uniforms, rv = t?.s.site?.river;
      U.twK.value = rv ? k : 0; U.twH.value = t?.nature?.land.visible && t.g.visible && t.nature.land.material.opacity > 0.999 ? 1 : 0; U.twN.value.set(t?.s.snow || 0, t ? k : 0);
      if (!t) return;
      U.twC.value.copy(t.up).multiplyScalar(R); U.twE.value.copy(t.east); U.twS.value.copy(t.south);
      const co = t.s.site?.coast, lk = t.s.site?.lake; U.twO.value.set(co ? Math.cos(co.a) : 0, co ? Math.sin(co.a) : 0, co ? 1 : 0, co ? co.d : 0); U.twSd.value = t.s.site?.seed | 0; U.twL.value.set(lk?.x || 0, lk?.z || 0, lk?.rad || 0);
      if (!rv) return;
      U.twA.value.set(rv.a, rv.off, rv.w, 1); U.twB.value.set(rv.m, rv.p, rv.p2, 0);
    },
    /** 지형 자료를 받으면 끼운다 */
    setData(d) {
      uniforms.auxMap.value = d.aux; uniforms.terrMap.value = d.terrain; uniforms.climMap.value = d.climate; uniforms.cloudMap.value = d.clouds;
      this.imageryOn = true;
    },
  };
}

/** 정착지 불빛 (밤에 보이는 도시의 빛) */
export function paintLights(earth, settlements) {
  const c = earth.lightsCanvas, g = c.getContext('2d');
  g.clearRect(0, 0, c.width, c.height);
  g.globalCompositeOperation = 'lighter';
  for (const s of settlements) {
    if (s.abandoned) continue;
    const x = (s.lon + 180) / 360 * c.width, y = (90 - s.lat) / 180 * c.height;
    const r = 1.2 + s.level * 1.4 + Math.sqrt(s.pop) * 0.35;
    const a = Math.min(1, 0.25 + s.level * 0.15 + s.pop / 200);
    const rg = g.createRadialGradient(x, y, 0, x, y, r * 3);
    rg.addColorStop(0, `rgba(255,214,140,${a})`); rg.addColorStop(0.35, `rgba(255,170,80,${a * 0.45})`); rg.addColorStop(1, 'rgba(255,140,40,0)');
    g.fillStyle = rg; g.beginPath(); g.arc(x, y, r * 3, 0, Math.PI * 2); g.fill();
  }
  earth.lightsTex.needsUpdate = true;
}

/** 위경도 → 국가 인덱스 (ID 지도 픽셀 조회) */
export function countryIndexAt(textures, lat, lon) {
  const x = Math.floor((lon + 180) / 360 * textures.IW) % textures.IW, y = Math.min(textures.IH - 1, Math.floor((90 - lat) / 180 * textures.IH));
  const o = (y * textures.IW + x) * 4;
  return textures.idData[o] + (textures.idData[o + 1] << 8) - 1;
}
