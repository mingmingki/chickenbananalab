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
