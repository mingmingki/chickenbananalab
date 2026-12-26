// 땅의 결 그림: 바위 주름 · 숲 지붕(나무 수관) · 얼룩 잡음을 처음 한 번 그래픽 카드로 그려 둔다 (내려받는 그림이 없다).
// 세 장 모두 상하좌우가 이어지는 타일이고 작은 그림(밉맵)까지 있어서, 멀리서도 지글거리지 않고 아주 가볍다.
// 지구(earth.js)와 마을 땅(townland.js)이 같은 그림과 같은 색표(LAND_GLSL)를 써서 둘이 이어져 보인다.
import * as THREE from 'three';
import { PHONE } from '../device.js';

/** 화면 가득 한 번 칠하기 (그림을 만드는 데 쓴다) */
export class Pass {
  constructor(fragmentShader, uniforms, defines = {}) {
    this.scene = new THREE.Scene();
    this.cam = new THREE.Camera();
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute([-1, -1, 0, 3, -1, 0, -1, 3, 0], 3));
    this.mat = new THREE.ShaderMaterial({ defines, uniforms, depthTest: false, depthWrite: false, vertexShader: 'varying vec2 vUv; void main(){ vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }', fragmentShader });
    const m = new THREE.Mesh(g, this.mat); m.frustumCulled = false;
    this.scene.add(m);
    this.u = uniforms;
  }
  render(renderer, target) {
    const rt = renderer.getRenderTarget(), ac = renderer.autoClear;
    renderer.autoClear = false;
    renderer.setRenderTarget(target);
    renderer.render(this.scene, this.cam);
    renderer.setRenderTarget(rt);
    renderer.autoClear = ac;
  }
  dispose() { this.scene.children[0].geometry.dispose(); this.mat.dispose(); }
}
/** 반정밀도 실수 그림에 그릴 수 있는 기기인가 (요즘 기기는 거의 다 된다) */
export const floatOK = renderer => renderer.extensions.has('EXT_color_buffer_float') || renderer.extensions.has('EXT_color_buffer_half_float');

// 상하좌우로 이어지는 기울기 잡음: 격자를 주기 P 로 감고, 단계마다 정수 행렬(2,1,-1,2)로 돌려 키우면 이음매가 안 생긴다
export const NOISE = `
  uniform float P;
  vec2 hs(vec2 p) { p = mod(p, P); vec3 q = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973)); q += dot(q, q.yzx + 33.33); return fract((q.xx + q.yz) * q.zy); }
  vec2 hg(vec2 p) { return hs(p) * 2.0 - 1.0; }
  vec3 noised(vec2 p) {
    vec2 i = floor(p), f = p - i, u = f*f*f*(f*(f*6.0-15.0)+10.0), du = 30.0*f*f*(f*(f-2.0)+1.0);
    vec2 ga = hg(i), gb = hg(i + vec2(1,0)), gc = hg(i + vec2(0,1)), gd = hg(i + vec2(1,1));
    float a = dot(ga, f), b = dot(gb, f - vec2(1,0)), c = dot(gc, f - vec2(0,1)), d = dot(gd, f - vec2(1,1));
    return vec3(a + u.x*(b-a) + u.y*(c-a) + u.x*u.y*(a-b-c+d),
      ga + u.x*(gb-ga) + u.y*(gc-ga) + u.x*u.y*(ga-gb-gc+gd) + du*(u.yx*(a-b-c+d) + vec2(b,c) - a));
  }
  const mat2 M = mat2(2.0, -1.0, 1.0, 2.0);`;

export function makeGroundTextures(renderer) {
  const S = 512, fl = floatOK(renderer);
  const out = (type, mip) => {
    const rt = new THREE.WebGLRenderTarget(S, S, { type, depthBuffer: false, generateMipmaps: mip, minFilter: mip ? THREE.LinearMipmapLinearFilter : THREE.LinearFilter, magFilter: THREE.LinearFilter, wrapS: THREE.RepeatWrapping, wrapT: THREE.RepeatWrapping, anisotropy: mip ? (PHONE ? 4 : 8) : 1 });
    rt.texture.colorSpace = THREE.NoColorSpace;
    return rt;
  };
  const tmp = out(fl ? THREE.HalfFloatType : THREE.UnsignedByteType, false);
  // 높이 → 기울기(R·G)와 높이(B), 덤(A)
  const slopeU = { T: { value: tmp.texture }, k: { value: 1 } };
  const slope = new Pass(`uniform sampler2D T; uniform float k; varying vec2 vUv;
    void main() { float d = 1.0 / ${S}.0; vec4 c = texture2D(T, vUv);
      float hx = texture2D(T, vUv + vec2(d, 0.0)).r - texture2D(T, vUv - vec2(d, 0.0)).r, hy = texture2D(T, vUv + vec2(0.0, d)).r - texture2D(T, vUv - vec2(0.0, d)).r;
      gl_FragColor = vec4(clamp(vec2(hx, hy) * k + 0.5, 0.0, 1.0), c.r, c.g); }`, slopeU);

  // 1) 바위 주름: 뾰족한 산등성이가 물길에 깎인 모양 (비탈이 심한 곳일수록 잔 능선이 덜 생긴다)
  const mtnH = new Pass(`${NOISE} varying vec2 vUv;
    void main() { vec2 q = vUv * P; vec2 d = vec2(0.0); float a = 0.5, v = 0.0, w = 1.0, cav = 0.0;
      for (int i = 0; i < 5; i++) { vec3 n = noised(q); float r = 1.0 - abs(n.x) * 1.9; r = r * r * 0.9; float sg = n.x > 0.0 ? -1.0 : 1.0;
        d += n.yz * sg * a; float e = 1.0 / (1.0 + dot(d, d) * 1.1);
        v += a * r * e * w; cav += (r - 0.45) * a; w = clamp(0.35 + r * 0.9, 0.0, 1.0);
        q = M * q + vec2(1.0, 3.0); a *= 0.52; }
      gl_FragColor = vec4(clamp(v * 1.25, 0.0, 1.0), clamp(cav * 0.8 + 0.5, 0.0, 1.0), 0.0, 1.0); }`, { P: { value: 5 } });
  const mtn = out(THREE.UnsignedByteType, true);
  mtnH.render(renderer, tmp); slopeU.k.value = 5; slope.render(renderer, mtn);

  // 2) 숲 지붕: 둥근 수관이 다닥다닥 (A = 나무마다 다른 색)
  const cnpH = new Pass(`${NOISE} varying vec2 vUv;
    void main() { vec2 q = vUv * P, i = floor(q), f = q - i; float h = 0.0, id = 0.5;
      for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) { vec2 g = vec2(float(x), float(y)), r = hs(i + g), r2 = hs(i + g + 17.0);
        vec2 dv = g + 0.15 + r * 0.7 - f; float rad = 0.5 + r2.x * 0.32, dd = dot(dv, dv) / (rad * rad);
        float t = sqrt(max(0.0, 1.0 - dd)) * (0.62 + r2.y * 0.38); if (t > h) { h = t; id = r2.x * 0.5 + r.y * 0.5; } }
      gl_FragColor = vec4(h, id, 0.0, 1.0); }`, { P: { value: 26 } });
  const cnp = out(THREE.UnsignedByteType, true);
  cnpH.render(renderer, tmp); slopeU.k.value = 1.1; slope.render(renderer, cnp);

  // 3) 얼룩: 서로 다른 구름무늬 둘(R·G), 뭉게뭉게 덩어리(B), 아주 고운 알갱이(A)
  const nseP = new Pass(`${NOISE} varying vec2 vUv;
    float fb(vec2 q, float g) { float v = 0.0, a = 0.5; for (int i = 0; i < 6; i++) { v += a * noised(q).x; q = M * q + vec2(2.0, 5.0); a *= g; } return v; }
    void main() { vec2 q = vUv * P; vec2 w = vec2(fb(q + 3.0, 0.5), fb(q + vec2(1.0, 4.0), 0.5)) * 0.9;
      float a = fb(q + w, 0.5), b = fb(q + w.yx + vec2(2.0, 1.0), 0.52);
      float c = 0.0, am = 0.5; vec2 p = q * 2.0; for (int i = 0; i < 5; i++) { c += am * (1.0 - abs(noised(p).x) * 2.2); p = M * p + 1.0; am *= 0.55; }
      float gr = hs(floor(vUv * ${S}.0)).x;
      gl_FragColor = vec4(clamp(vec3(a * 1.15 + 0.5, b * 1.1 + 0.5, c * 0.85), 0.0, 1.0), gr); }`, { P: { value: 5 } });
  const nse = out(THREE.UnsignedByteType, true);
  nseP.render(renderer, nse);

  tmp.dispose(); for (const p of [slope, mtnH, cnpH, nseP]) p.dispose();
  return { mtn: mtn.texture, cnp: cnp.texture, nse: nse.texture };
}

/** 땅 색표 (빛 세기와 같은 자리의 '선형' 색). 지구와 마을 땅이 함께 쓴다.
 *  veg 푸름 · dry 메마름 · red 붉은 땅 · alat 위도(절댓값) · aut 단풍 · win 겨울 · r 얼룩(0~1) */
export const LAND_GLSL = `
  // 푸른 고장의 비탈은 떨기나무와 풀로 덮이고, 바위는 아주 가파른 벼랑에서만 드러난다 (low: 나무 한계선 아래)
  float lushK(float veg, float dry, float low) { return smoothstep(0.22, 0.48, veg) * (1.0 - smoothstep(0.45, 0.75, dry)) * low; }
  struct Ground { vec3 forest; vec3 grass; vec3 bare; vec3 rock; vec3 alp; };
  const vec3 SNOWC = vec3(0.80, 0.86, 0.95);
  Ground landColors(float veg, float dry, float red, float alat, float aut, float win, vec2 r) {
    Ground G;
    float trop = 1.0 - smoothstep(16.0, 30.0, alat), cold = smoothstep(46.0, 60.0, alat);
    // 숲: 열대는 짙은 초록, 온대는 여러 색이 섞이고, 추운 고장은 검푸른 바늘잎
    vec3 f = mix(vec3(0.062, 0.102, 0.022), vec3(0.030, 0.088, 0.018), trop);
    f = mix(f, vec3(0.030, 0.060, 0.026), max(cold, smoothstep(0.45, 0.7, r.x) * 0.75 * (1.0 - trop)));
    f *= 0.72 + r.y * 0.60;
    float decid = (1.0 - trop) * (1.0 - cold * 0.7);
    vec3 fall = mix(vec3(0.20, 0.075, 0.018), vec3(0.23, 0.15, 0.03), r.y);
    f = mix(f, fall, aut * decid * smoothstep(0.25, 0.6, r.x + r.y * 0.4) * 0.85);
    f = mix(f, vec3(0.085, 0.066, 0.044), win * decid * smoothstep(0.75, 0.4, r.x) * 0.8);
    G.forest = f;
    // 풀밭: 촉촉한 초록 → 누런 마른풀
    vec3 g = mix(vec3(0.115, 0.185, 0.040), vec3(0.165, 0.205, 0.060), r.x);
    g = mix(g, vec3(0.30, 0.255, 0.105), smoothstep(0.22, 0.62, dry) * 0.95);
    g = mix(g, vec3(0.245, 0.195, 0.095), max(win * 0.8, aut * 0.45) * (1.0 - trop));
    g = mix(g, vec3(0.175, 0.165, 0.085), cold * 0.7);
    G.grass = g * (0.88 + r.y * 0.24);
    // 맨땅: 모래 · 붉은 사막
    vec3 b = mix(vec3(0.56, 0.41, 0.225), vec3(0.45, 0.205, 0.085), smoothstep(0.15, 0.85, red));
    G.bare = mix(vec3(0.27, 0.205, 0.125), b, smoothstep(0.35, 0.8, dry)) * (0.86 + r.x * 0.28);
    // 바위: 회갈색, 메마른 곳은 붉은 갈색
    G.rock = mix(vec3(0.175, 0.162, 0.150), mix(vec3(0.27, 0.20, 0.14), vec3(0.30, 0.15, 0.08), red), smoothstep(0.35, 0.85, dry)) * (0.78 + r.y * 0.44);
    // 나무가 못 사는 높은 곳의 풀밭
    G.alp = mix(vec3(0.150, 0.150, 0.066), vec3(0.23, 0.185, 0.115), smoothstep(0.2, 0.6, dry)) * (0.85 + r.x * 0.3);
    return G;
  }`;

/** 3차원 구름무늬 */
export const NOISE3_GLSL = `
  // 격자 번호를 1024 로 감아서 해시한다 — 땅을 아주 가까이서 볼 때(좌표가 수십만 칸) 숫자 정밀도가 무너져 줄무늬가 생기지 않게
  float hash3(vec3 p){ p = mod(p, 1024.0); p = fract(p*0.3183099+.1); p *= 17.0; return fract(p.x*p.y*p.z*(p.x+p.y+p.z)); }
  float noise3(vec3 x){ vec3 i=floor(x); vec3 f=fract(x); f=f*f*(3.0-2.0*f);
    return mix(mix(mix(hash3(i),hash3(i+vec3(1,0,0)),f.x),mix(hash3(i+vec3(0,1,0)),hash3(i+vec3(1,1,0)),f.x),f.y),
               mix(mix(hash3(i+vec3(0,0,1)),hash3(i+vec3(1,0,1)),f.x),mix(hash3(i+vec3(0,1,1)),hash3(i+vec3(1,1,1)),f.x),f.y),f.z); }`;
/** 논밭: 지구(earth.js)와 마을 땅(townland.js)이 같은 자리(메르카토르 자리 × 65536)에서 같은 조각을 그려, 마을 가장자리에서 밭이 끊기지 않는다.
 *  큰 들(약 500m, 들쭉날쭉한 여러모꼴)마다 결의 방향이 다르고, 그 안을 반듯한 밭뙈기로 나눈다. 들 사이엔 농로, 밭 사이엔 둑 */
export const FARM_K = 65536;
export const FIELD_GLSL = `
${NOISE3_GLSL}
  const mat3 M3 = mat3(0.00, 0.80, 0.60, -0.80, 0.36, -0.48, -0.60, -0.48, 0.64);
  // 칸 번호를 256 으로 감는다: 기준점(1/256 칸마다)이 바뀌어도 같은 밭이 나온다
  vec2 hf(vec2 p) { p = mod(p, 256.0); vec3 q = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973)); q += dot(q, q.yzx + 33.33); return fract((q.xx + q.yz) * q.zy); }
  struct Farm { vec3 col; float dyke; float w; float id; vec2 dir; };
  // m: 자리 (들 한 칸 = 1) · km: 한 칸의 실제 크기 · px: 화면 한 점의 크기(km) · fall: 추수철 · win: 겨울 정도 · grass: 그 고장의 풀빛
  Farm farmland(vec2 m, float km, float px, float fall, float win, vec3 grass) {
    Farm F;
    m += vec2(sin(m.y * 0.7363) + 0.45 * sin(m.y * 2.0862 + 1.3), sin(m.x * 0.6136 + 0.8) + 0.45 * sin(m.x * 2.3317)) * 0.13;     // 농로를 구불구불하게 (주기 256 의 약수)
    vec2 c = floor(m), f = m - c, id = c, br = 0.1 + hf(c) * 0.8 - f; float d1 = dot(br, br), d2 = 9.0;      // 제 칸부터
    for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) if (x != 0 || y != 0) {
      vec2 g = vec2(float(x), float(y)), nb = max(abs(g + 0.5 - f) - 0.4, 0.0); if (dot(nb, nb) >= d2) continue;      // 아무리 가까워도 지금 것보다 먼 칸은 건너뛴다
      vec2 r = g + 0.1 + hf(c + g) * 0.8 - f; float d = dot(r, r);
      if (d < d1) { d2 = d1; d1 = d; br = r; id = c + g; } else if (d < d2) d2 = d;
    }
    vec2 a = hf(id + 57.0), b = hf(id + 131.0);
    float an = a.x * 3.1416, wd = mix(0.13, 0.27, b.x), ln = mix(0.32, 0.72, b.y), pick = a.y;
    vec2 dir = vec2(cos(an), sin(an)), q = vec2(dot(-br, dir), dot(-br, vec2(-dir.y, dir.x)));
    float j = floor(q.y / ln + 0.5); q.x += (hf(vec2(j + 9.0, pick * 200.0)).x - 0.5) * wd * 1.4;
    float i = floor(q.x / wd); vec2 e = vec2(min(fract(q.x / wd), 1.0 - fract(q.x / wd)) * wd, (0.5 - abs(q.y / ln + 0.5 - floor(q.y / ln + 0.5) - 0.5)) * ln);
    vec2 h = hf(id * 3.0 + vec2(i * 7.0 + 11.0, j * 13.0 + 29.0));
    float wB = smoothstep(px * 2.3, px * 9.0, km), wP = smoothstep(px * 2.0, px * 6.0, km * 0.2);      // 들·밭뙈기가 화면에 보일 만한가
    vec3 crop = vec3(0.090, 0.160, 0.036), light = vec3(0.185, 0.225, 0.070), soil = vec3(0.190, 0.140, 0.082), gold = vec3(0.33, 0.255, 0.095);
    // 계절: 봄·여름은 초록, 가을은 누렇게, 겨울은 갈아엎은 흙빛
    #define CROP(c) ((c) < 0.42 ? crop : (c) < 0.70 ? light : (c) < 0.84 ? soil : gold)
    vec3 fc = mix(CROP(pick), CROP(h.x), wP * 0.72);
    fc = mix(fc, mix(gold, soil, step(0.6, mix(pick, h.y, wP))), fall * 0.7);
    fc = mix(fc, mix(soil, grass, 0.35), win * 0.75);
    F.col = mix((crop + light) * 0.5, fc, max(wB, 0.16)) * (1.0 + (h.y - 0.5) * 0.24 * wP);
    float aw = max(px * 1.1, 0.0016) / km, ar = max(px * 1.1, 0.0028) / km;
    F.dyke = max((1.0 - smoothstep(aw * 0.5, aw * 1.5, min(e.x, e.y))) * wP * 0.8, (1.0 - smoothstep(ar * 0.5, ar * 1.5, (sqrt(d2) - sqrt(d1)) * 0.5)) * wB);   // 둑·농로
    F.w = wB; F.id = h.x; F.dir = dir;
    return F;
  }
  // 이 고장에 논밭이 얼마나 있나 (flat0: 평평하고 낮은 땅 · valley: 골짜기 바닥 · nz: 큰 얼룩)
  float farmAmt(float veg, float dry, float ice, float alat, float flat0, float valley, vec2 nz) {
    float k = flat0 * max(smoothstep(0.16, 0.38, veg), 1.0 - smoothstep(0.42, 0.62, dry)) * (1.0 - smoothstep(0.42, 0.58, veg) * (1.0 - smoothstep(10.0, 20.0, alat))) * (1.0 - smoothstep(0.82, 0.96, veg) * mix(1.0, 0.25, valley * smoothstep(14.0, 28.0, alat))) * (1.0 - smoothstep(0.5, 0.78, dry)) * (1.0 - ice) * (1.0 - smoothstep(54.0, 63.0, alat));
    // 식생이 옅은데 메마르지도 않은 온대 평야(프랑스·폴란드·팜파스)는 거의 다 밭이다
    float plain = (1.0 - smoothstep(0.22, 0.5, veg)) * (1.0 - smoothstep(0.44, 0.62, dry)) * smoothstep(22.0, 32.0, alat);
    return k * smoothstep(0.38, 0.56, nz.x * 0.45 + nz.y * 0.55 + (min(veg, 0.7) - 0.45) * 0.2 * (1.0 - plain) + plain * 0.13);
  }`;

/** 마을 강까지의 거리(m, 음수 = 강물)와 멀어질수록 가늘어지는 정도 — shared/terrain.js 의 강과 같은 물길 */
export const RIVER_GLSL = `
  float riverM(vec2 p, vec4 a, vec4 b) {
    float c = cos(a.x), s = sin(a.x), u = p.x * c + p.y * s, v = -p.x * s + p.y * c;
    return abs(v - (a.y + b.x * sin(u / 950.0 + b.y) + b.x * 0.35 * sin(u / 330.0 + b.z))) - a.z * 0.85;
  }
  float riverThin(float r) { return smoothstep(2400.0, 10500.0, r) * 40.0; }`;

/** 마을 앞바다의 물가 (shared/terrain.js 의 해안과 같은 셈): 바다 쪽으로 들어간 거리(m) */
export const SHORE_GLSL = `
  float th2(int ix, int iy, int s) { uint h = uint(ix) * 374761393u ^ uint(iy) * 668265263u ^ uint(s) * 1442695041u; h = (h ^ (h >> 13u)) * 1274126177u; h ^= h >> 16u; return float(h) / 4294967296.0; }
  float tvn(vec2 p, int s) { vec2 i = floor(p), f = p - i, u = f * f * (3.0 - 2.0 * f); int x = int(i.x), y = int(i.y);
    float a = th2(x, y, s), b = th2(x + 1, y, s), c = th2(x, y + 1, s), d = th2(x + 1, y + 1, s);
    return a + (b - a) * u.x + (c - a) * u.y + (a - b - c + d) * u.x * u.y; }
  float shoreM(vec2 p, vec4 co, int seed) { float v = 0.0, a = 0.5, f = 1.0; for (int i = 0; i < 5; i++) { v += a * tvn(p / 650.0 * f, seed + 21 + i * 17); a *= 0.5; f *= 2.03; } return dot(p, co.xy) - co.w + (v / 0.96875 - 0.5) * 760.0; }`;

/** 어디에 숲이 있나 — 지구 그림(earth.js)과 가까이서 서는 나무(wildwood.js)가 같은 셈을 쓴다 */
export const WOOD_GLSL = `
  // 사람 사는 골짜기 바닥은 들판이 된다
  float valleyK(float sw, float hk) { return (1.0 - smoothstep(0.025, 0.10, sw)) * (1.0 - smoothstep(0.7, 1.8, hk)); }
  // 식생 + 얼룩으로 덩어리지고, 비탈엔 더 남아 있다 (열대 우림과 북쪽 침엽수림은 바닥까지 숲). steep: 비탈져서 남은 정도 · gy: 북쪽 비탈
  float woodBase(float veg, float dry, float alat, float hemi, float steep, float gy, float valley, vec3 n) {
    return veg + (n.x - 0.5) * 0.24 + (n.y - 0.5) * 0.46 + (n.z - 0.5) * 0.24 + steep * 0.40 * (1.0 - smoothstep(0.08, 0.36, dry)) + (1.0 - smoothstep(12.0, 22.0, alat)) * 0.30 * smoothstep(0.3, 0.5, veg) - valley * mix(0.12, 0.55, smoothstep(12.0, 28.0, alat)) * (1.0 - 0.8 * smoothstep(50.0, 58.0, alat)) - max(-gy * hemi, 0.0) * 0.12;
  }
  float woodAmt(float veg, float dry, float alat, float hemi, float sw, float gy, float valley, vec3 n) { return woodBase(veg, dry, alat, hemi, smoothstep(0.05, 0.22, sw), gy, valley, n); }
  // 나무 한계선: 추운 고장일수록 낮다
  float lineKm(float alat) { return mix(3.9, 0.35, smoothstep(22.0, 68.0, alat)); }
  float treeLine(float alat, float hk, float n) { float tl = lineKm(alat); return 1.0 - smoothstep(tl - 0.35, tl + 0.15, hk + (n - 0.5) * 0.5); }`;

/** 공기: 멀리 있는 땅일수록 푸르스름하게 물든다. 공기는 낮은 곳에 짙으므로, 높이서 내려다보면 맑고 낮게 멀리 보면 뿌옇다 */
export const AIR_GLSL = `
  // 달빛: 마을 높이로 내려오면 마을의 밤빛(scene.js 의 LIT.night)과 같은 밝기로
  vec3 moonK(float alt) { return mix(vec3(0.05, 0.065, 0.11), vec3(0.085, 0.20, 0.48), smoothstep(60.0, 6.0, alt)); }
  vec3 airTint(vec3 c, float dist, float land, float alt, float sunUp) {
    float lowK = smoothstep(420.0, 60.0, alt);
    if (lowK <= 0.0) return c;
    vec3 hzc = mix(vec3(0.012, 0.018, 0.03), vec3(0.50, 0.66, 0.86), smoothstep(-0.12, 0.18, sunUp));
    hzc = mix(hzc, vec3(0.85, 0.55, 0.38), smoothstep(0.3, 0.0, abs(sunUp)) * smoothstep(-0.15, 0.05, sunUp) * 0.45);
    float hc = max(alt, 1.0) / 9.0;
    float tau = dist / mix(30.0, 330.0, smoothstep(0.3, 3.0, alt)) * (1.0 - exp(-hc)) / hc * lowK;
    vec3 T = exp(-tau * vec3(0.72, 1.0, 1.45));
    return c * T + hzc * (1.0 - T) * mix(1.0, 0.92, land);
  }`;
