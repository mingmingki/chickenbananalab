// 국경선과 고른 나라·내 나라 테두리, 그리고 강을 그림(텍스처)이 아니라 '선'으로 그린다.
// 그림은 확대하면 계단처럼 깨지지만, 선은 아무리 가까이 가도 또렷하다.
//   · 선은 솟아오른 땅(relief.js)을 그대로 타고 넘는다. 마디마다 그래픽 카드가 그 자리의 높이를 읽어 올린다
//   · 강은 실제 너비(km)로 그려 가까운 쪽은 넓고 먼 쪽은 가늘며, 아주 멀리선 실선으로 남는다. 밤에는 어두워진다
//   · 온 지구의 강을 다 그리지 않도록 30도 조각으로 나눠, 화면에 드는 조각만 그린다
import * as THREE from 'three';
import { R, D2R, llToVec } from './geo.js';
import { mercY } from './terrain.js';
import { HEIGHT_GLSL, RINGS, RING_N } from './relief.js';

const STEP = 0.25;       // 긴 변은 0.25도마다 나눠 지구 곡면과 땅의 높낮이를 따라가게
const CHUNK = 30;        // 조각 크기 (도)

/** [경도, 위도, …] 고리들 → 조각별 선분 (메르카토르 자리 x1,y1,x2,y2 …) */
function segments(rings, close, step = STEP) {
  const chunks = new Map();
  for (const flat of rings) {
    const n = flat.length / 2;
    if (n < 2) continue;
    const same = flat[0] === flat[flat.length - 2] && flat[1] === flat[flat.length - 1];
    const m = close && !same ? n : n - 1;
    for (let k = 0; k < m; k++) {
      const j = (k + 1) % n;
      const lon1 = flat[2 * k], lat1 = flat[2 * k + 1];
      let lon2 = flat[2 * j];
      const lat2 = flat[2 * j + 1];
      if (lon2 - lon1 > 180) lon2 -= 360; else if (lon1 - lon2 > 180) lon2 += 360;
      const steps = Math.max(1, Math.ceil(Math.max(Math.abs(lon2 - lon1), Math.abs(lat2 - lat1)) / step));
      let pl = lon1, pt = lat1;
      for (let s = 1; s <= steps; s++) {
        const t = s / steps, l = lon1 + (lon2 - lon1) * t, la = lat1 + (lat2 - lat1) * t;
        const key = Math.floor((l + 180) / CHUNK) * 100 + Math.floor((la + 90) / CHUNK);
        let c = chunks.get(key);
        if (!c) chunks.set(key, c = []);
        c.push((pl + 180) / 360, mercY(pt), (l + 180) / 360, mercY(la));
        pl = l; pt = la;
      }
    }
  }
  return [...chunks.values()];
}
/** 꺾인 강줄기를 둥글린다 (모서리 깎기 한 번, 양 끝은 그대로) */
function roundOff(p) {
  const n = p.length / 2;
  if (n < 3) return p;
  const out = [p[0], p[1]];
  for (let i = 0; i < n - 1; i++) {
    const x1 = p[2 * i], y1 = p[2 * i + 1], x2 = p[2 * i + 2], y2 = p[2 * i + 3];
    if (Math.abs(x2 - x1) > 180) { out.push(x1, y1, x2, y2); continue; }
    if (i) out.push(x1 + (x2 - x1) * 0.25, y1 + (y2 - y1) * 0.25);
    if (i < n - 2) out.push(x1 + (x2 - x1) * 0.75, y1 + (y2 - y1) * 0.75);
  }
  out.push(p[2 * n - 2], p[2 * n - 1]);
  return out;
}

const QUAD = new Float32Array([-1, 0, 0, 1, 0, 0, -1, 1, 0, 1, 1, 0]);
/** 선 조각들 묶음. o: { color, km(실제 너비), px(최소 굵기), water } */
function lineGroup(chunks, U, size, o) {
  const mat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false,
    uniforms: {
      ...Object.fromEntries(['dF', 'dM', 'dG', 'auxMap', 'oF', 'oM', 'oG', 'lvA', 'lvT', 'exK', 'auxK', 'mRef', 'ringO', 'ringC', 'sunDir', 'camAlt', 'camUp', 'nseT'].map(k => [k, U[k]])),
      res: { value: size }, color: { value: new THREE.Color(o.color) }, opacity: { value: 0 }, km: { value: o.km || 0 }, minPx: { value: o.px }, water: { value: o.water ? 1 : 0 },
    },
    vertexShader: `#include <common>
      #include <logdepthbuf_pars_vertex>
      attribute vec4 seg;
      uniform vec2 ringO[${RINGS}]; uniform float ringC[${RINGS}]; uniform vec4 mRef; uniform vec2 res; uniform float km; uniform float minPx; uniform vec3 sunDir;
      varying vec4 vL; varying float vW1; varying float vDay; varying float vD; varying vec2 vM; varying float vS;
      ${HEIGHT_GLSL}
      vec3 dir0;
      vec4 at(vec2 m) {
        float lo = (m.x - 0.5) * 6.2831853, psi = 3.14159265 * (1.0 - 2.0 * m.y), cl = 1.0 / cosh(psi), sl = tanh(psi);
        dir0 = vec3(cl * sin(lo), sl, cl * cos(lo));
        float h = 0.0;
        if (exK > 0.0) {
          vec2 d = m - mRef.xy; d.x -= floor(d.x + 0.5);
          float cell = ringC[${RINGS - 1}];
          for (int k = 0; k < ${RINGS}; k++) { vec2 e = abs((d - ringO[k]) / ringC[k] / ${RING_N / 2}.0 - 1.0); if (max(e.x, e.y) < 0.8) { cell = ringC[k]; break; } }
          h = liftKm(d, cell, vec2(fract(m.x), 0.5 + asin(clamp(sl, -1.0, 1.0)) / 3.14159265), smoothstep(30.0, 90.0, length(cameraPosition - dir0 * ${R}.0)));
        }
        return modelViewMatrix * vec4(dir0 * (${R}.0 + h), 1.0);
      }
      void main() {
        vec4 a = at(seg.xy); vec3 da = dir0; vec4 b = at(seg.zw);
        vDay = smoothstep(-0.12, 0.22, dot(position.y < 0.5 ? da : dir0, sunDir));
        const float N = 0.05;                                 // 카메라 바로 앞에서 자른다
        if (a.z > -N && b.z > -N) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); vL = vec4(0.0); vW1 = 1.0; vD = 0.0; vM = vec2(0.0); vS = 0.0; return; }
        if (a.z > -N) a = mix(a, b, (-N - a.z) / (b.z - a.z)); else if (b.z > -N) b = mix(b, a, (-N - b.z) / (a.z - b.z));
        vec4 ca = projectionMatrix * a, cb = projectionMatrix * b;
        vec2 pa = ca.xy / ca.w * res * 0.5, pb = cb.xy / cb.w * res * 0.5, dir = pb - pa;
        float L = length(dir); dir = L > 1e-3 ? dir / L : vec2(1.0, 0.0);
        bool st = position.y < 0.5;
        vec4 c = st ? ca : cb;
        float hw = max(km * 0.5 * projectionMatrix[1][1] * res.y * 0.5 / c.w, minPx * 0.5), g = hw * (km > 0.0 ? 1.4 : 1.0) + 1.0;
        vec2 p = (st ? pa : pb) + vec2(-dir.y, dir.x) * position.x * g + dir * (st ? -g : g);
        gl_Position = vec4(p / (res * 0.5) * c.w, c.z, c.w);
        vL = vec4(st ? -g : L + g, position.x * g, hw, L) * c.w; vW1 = c.w; vD = length((st ? a : b).xyz);
        vM = (st ? seg.xy : seg.zw) - mRef.xy; vM.x -= floor(vM.x + 0.5); vS = position.x;
        { vec2 md = seg.zw - seg.xy; vM += vec2(-md.y, md.x) / max(length(md), 1e-9) * position.x * km * 0.7 / 40075.0; }
        #include <logdepthbuf_vertex>
        vFragDepth = 1.0 + gl_Position.w * 0.975;             // 땅 그물보다 살짝 앞으로 (파묻혀 끊기지 않게)
      }`,
    fragmentShader: `#include <common>
      #include <logdepthbuf_pars_fragment>
      uniform vec3 color; uniform float opacity; uniform float water; uniform float camAlt; uniform vec3 camUp; uniform vec3 sunDir;
      uniform sampler2D nseT;
      varying vec4 vL; varying float vW1; varying float vDay; varying float vD; varying vec2 vM; varying float vS;
      void main() {
        vec4 l = vL / vW1;
        float d = length(vec2(l.x - clamp(l.x, 0.0, l.w), l.y)), al = opacity * clamp(l.z - d + 0.5, 0.0, 1.0), sand = 0.0, deep = 0.5;
        if (water > 0.5 && l.z > 1.2) {
          // 넓은 강: 폭이 넓어졌다 좁아지고, 물가가 들쭉날쭉하며, 모래톱과 숲 우거진 섬이 있다
          float wk = smoothstep(1.2, 4.0, l.z); vec4 a = texture2D(nseT, vM * 3072.0), b = texture2D(nseT, vM * 14336.0);
          float hb = l.z * (1.0 + ((a.r - 0.5) * 1.1 + (b.g - 0.5) * 0.7) * wk), e = hb - d, w = (hb - abs(l.y)) / l.z, mid = step(0.0, l.x) * step(l.x, l.w);     // 모래톱은 마디의 옆가에만 (이음매의 둥근 끝에는 없다)
          float isle = smoothstep(0.60, 0.64, a.g * 0.62 + b.r * 0.38) * smoothstep(0.12, 0.30, w) * smoothstep(3.0, 8.0, l.z);
          al = mix(opacity, 1.0, wk) * clamp(e + 0.5, 0.0, 1.0) * (1.0 - isle) * smoothstep(0.0, 0.3, opacity);
          sand = wk * max(mid * (1.0 - smoothstep(0.08, 0.26, w)) * smoothstep(0.44, 0.56, b.b * 0.5 + a.b * 0.5), smoothstep(0.05, 0.5, isle));
          deep = smoothstep(0.05, 0.75, w) + (b.r - 0.5) * 0.4;
        }
        if (al < 0.004) discard;
        #include <logdepthbuf_fragment>
        vec3 c = color;
        if (water > 0.5) {
          c = mix(c, mix(c * vec3(1.9, 1.5, 1.25), c * 0.85, deep), 0.75); c = mix(c, vec3(0.42, 0.34, 0.21), sand * 0.85);
          c *= mix(0.05, 1.45, vDay);
          // 땅과 똑같은 공기 (earth.js)
          float lowK = smoothstep(420.0, 60.0, camAlt), up = dot(camUp, sunDir), hc = max(camAlt, 1.0) / 9.0;
          vec3 T = exp(-vD / mix(30.0, 330.0, smoothstep(0.3, 3.0, camAlt)) * (1.0 - exp(-hc)) / hc * lowK * vec3(0.72, 1.0, 1.45));
          c = c * T + mix(vec3(0.012, 0.018, 0.03), vec3(0.50, 0.66, 0.86), smoothstep(-0.12, 0.18, up)) * (1.0 - T) * 0.92;
        }
        gl_FragColor = vec4(c, al);
        #include <colorspace_fragment>
      }`,
  });
  const grp = new THREE.Group();
  grp.userData.mat = mat;
  for (const seg of chunks) {
    const g = new THREE.InstancedBufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(QUAD, 3)); g.setIndex([0, 1, 2, 2, 1, 3]);
    g.setAttribute('seg', new THREE.InstancedBufferAttribute(new Float32Array(seg), 4));
    g.instanceCount = seg.length / 4;
    // 이 조각을 감싸는 공 (화면 밖·지평선 너머면 안 그린다)
    const v = new THREE.Vector3(), c = new THREE.Vector3(), P = i => llToVec(Math.atan(Math.sinh(Math.PI * (1 - 2 * seg[i + 1]))) / D2R, seg[i] * 360 - 180, 1, v);
    for (let i = 0; i < seg.length; i += 2) c.add(P(i));
    c.normalize();
    let ang = 0; for (let i = 0; i < seg.length; i += 2) ang = Math.max(ang, P(i).angleTo(c));
    g.boundingSphere = new THREE.Sphere(c.clone().multiplyScalar(R), 2 * Math.sin(Math.min(ang, Math.PI) / 2) * R + 20);
    const m = new THREE.Mesh(g, mat);
    m.renderOrder = o.water ? 2 : 3; m.userData.c = c; m.userData.ang = ang;
    m.material.side = THREE.DoubleSide;
    grp.add(m);
  }
  return grp;
}

/** hydro.json 의 차이 부호화 좌표 → [경도, 위도, …] */
export function decodeLine(arr, start, q) {
  const out = [];
  let x = 0, y = 0;
  for (let i = start; i + 1 < arr.length; i += 2) {
    x += arr[i]; y += arr[i + 1];
    out.push(x / q, y / q);
  }
  return out;
}

// 강의 크기 등급 (Natural Earth scalerank) → 실제 너비(km), 보이기 시작하는 높이(km), 멀리서도 지키는 최소 굵기(px)
const RIVER_CLASS = [
  { max: 2, km: 1.1, alt: 9000, minPx: 1.6 },   // 아마존·나일·양쯔강 같은 큰 강
  { max: 4, km: 0.6, alt: 4500, minPx: 1.3 },
  { max: 6, km: 0.3, alt: 1800, minPx: 1.1 },
  { max: 99, km: 0.16, alt: 800, minPx: 1.0 },
];

export class EarthVectors {
  /** U: 지구 셰이더와 함께 쓰는 값 (해 방향·솟은 높이) */
  constructor(parent, countries, borders, renderer, U) {
    this.parent = parent;
    this.countries = countries;
    this.renderer = renderer; this.U = U;
    this.size = new THREE.Vector2();
    this.resize();
    // 나라와 나라 사이 육지 국경 (해안선은 땅 그림에 보인다). 서버가 국경을 안 주면 나라 외곽선
    this.borders = this.group(borders?.length ? segments(borders, false) : segments(countries.flatMap(c => c.rings), true), { color: 0xffffff, px: 1.1 });
    this.sel = null; this.mine = null;
    this.selIdx = -1; this.mineIdx = -1;
  }
  group(chunks, o) { const g = lineGroup(chunks, this.U, this.size, o); g.visible = false; this.parent.add(g); return g; }
  resize() { this.renderer.getDrawingBufferSize(this.size); }
  /** 강 자료(hydro.json)를 받으면 크기 등급별로 선을 만든다 */
  setRivers(hydro) {
    if (!hydro?.rivers || this.rivers) return;
    const groups = RIVER_CLASS.map(() => []);
    for (const r of hydro.rivers) groups[RIVER_CLASS.findIndex(c => r[0] <= c.max)].push(roundOff(decodeLine(r, 1, hydro.q)));
    this.rivers = groups.map((lines, i) => this.group(segments(lines, false), { color: new THREE.Color().setRGB(0.030, 0.088, 0.112), km: RIVER_CLASS[i].km, px: RIVER_CLASS[i].minPx, water: true }));
  }
  outline(idx, color, px) {
    const c = this.countries[idx];
    return c ? this.group(segments(c.rings, true), { color, px }) : null;
  }
  drop(g) { if (g) { this.parent.remove(g); for (const m of g.children) m.geometry.dispose(); g.userData.mat.dispose(); } }
  setSelected(idx) {
    if (idx === this.selIdx) return;
    this.selIdx = idx ?? -1;
    this.drop(this.sel);
    this.sel = this.selIdx >= 0 ? this.outline(this.selIdx, 0xffd36b, 2.6) : null;
  }
  setMine(idx) {
    if (idx === this.mineIdx) return;
    this.mineIdx = idx ?? -1;
    this.drop(this.mine);
    this.mine = this.mineIdx >= 0 ? this.outline(this.mineIdx, 0x63d2ff, 1.8) : null;
  }
  /** 매 프레임: 높이에 따라 선의 진하기 (마을 가까이 내려가면 사라진다), 지평선 너머 조각은 끈다 */
  update(alt, mode, camera) {
    const k = THREE.MathUtils.clamp, up = this._u || (this._u = new THREE.Vector3()), r = Math.max(camera.position.length(), R + 0.01);
    up.copy(camera.position).divideScalar(r);
    const hz = Math.acos(R / r) + 0.06;
    const show = (g, o) => {
      if (!g) return;
      g.visible = o > 0.01; g.userData.mat.uniforms.opacity.value = o;
      if (g.visible) for (const m of g.children) m.visible = up.angleTo(m.userData.c) < hz + m.userData.ang;
    };
    // 강: 높이 올라가면 작은 강부터 사라지고, 마을 높이(수십 km 아래)에선 마을의 강에 자리를 내준다
    this.rivers?.forEach((g, i) => { const c = RIVER_CLASS[i]; show(g, k((c.alt - alt) / (c.alt * 0.35), 0, 1) * k((alt - 20) / 30, 0, 1) * 0.92); });
    const picking = mode === 'pick-country';
    show(this.borders, picking ? k((alt - 40) / 400, 0, 1) * 0.7 : k((alt - 250) / 1500, 0, 1) * 0.4);
    show(this.sel, k((alt - 20) / 200, 0, 1) * 0.95);
    show(this.mine, k((alt - 30) / 300, 0, 1) * (picking ? 0.5 : 0.75));
  }
}
