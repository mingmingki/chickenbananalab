// 정착지 렌더링: 지면(도로·광장·밭), 건물(시대별 양식, 공사 중 비계, 밤의 창문 불빛), 앤들(사람 모형·점)
import * as THREE from 'three';
import { R, frameAt, llToVec, localToLL } from './geo.js';
import { glowTexture } from './space.js';
import { Terrain, TERRAIN_R } from '../shared/terrain.js';
import { makeBuilding, BGEO, yardPoly, yardKind, bRot, shapeOf } from './buildings.js';
import { paintRoads, buildRoadProps, roadLampMats, signalPhase, ROAD_STYLE } from './roads.js';
import { TownVehicles } from './vehicles.js';
import { buildRoadMeshes } from './roadmesh.js';
import { People, dress } from './people.js';
import { makeWarp, straightField } from './warp.js';
import { TreeSet, pickSpecies } from './flora.js';
import { Fauna } from './fauna.js';
import { treeColor, seasonOfMonth, WX } from './weather.js';
import { dateOf } from '../state.js';
import { PHONE } from '../device.js';

const CELL = 20, BLOCK = 5;
const mod = (n, m) => ((n % m) + m) % m;
const hash = n => { let h = (n * 2654435761) >>> 0; h ^= h >>> 15; return (h % 1000) / 1000; };

function prismGeometry() {
  const s = new THREE.Shape();
  s.moveTo(-0.5, 0); s.lineTo(0.5, 0); s.lineTo(0, 1); s.closePath();
  const g = new THREE.ExtrudeGeometry(s, { depth: 1, bevelEnabled: false });
  g.translate(0, 0, -0.5);
  return g;
}
const G = {
  box: new THREE.BoxGeometry(1, 1, 1).translate(0, 0.5, 0),
  cone: new THREE.ConeGeometry(0.74, 1, 10).translate(0, 0.5, 0),
  pyr: new THREE.ConeGeometry(0.72, 1, 4).rotateY(Math.PI / 4).translate(0, 0.5, 0),
  dome: new THREE.SphereGeometry(0.5, 24, 12, 0, Math.PI * 2, 0, Math.PI / 2),
  prism: prismGeometry(),
  cyl: new THREE.CylinderGeometry(0.5, 0.5, 1, 16).translate(0, 0.5, 0),
  flame: new THREE.ConeGeometry(0.5, 1, 7).translate(0, 0.5, 0),
  torus: new THREE.TorusGeometry(1, 0.22, 10, 40).rotateX(Math.PI / 2),
};

// 창문 타일 (낮: 유리 / 밤: 켜진 창)
function windowTextures() {
  const S = 128;
  const a = document.createElement('canvas'); a.width = a.height = S;
  const e = document.createElement('canvas'); e.width = e.height = S;
  const ga = a.getContext('2d'), ge = e.getContext('2d');
  ga.fillStyle = '#fff'; ga.fillRect(0, 0, S, S);
  ge.fillStyle = '#000'; ge.fillRect(0, 0, S, S);
  for (let i = 0; i < 2; i++) for (let j = 0; j < 2; j++) {
    const x = i * 64 + 16, y = j * 64 + 14, w = 32, h = 34;
    ga.fillStyle = '#5d7389'; ga.fillRect(x, y, w, h);
    ga.fillStyle = 'rgba(255,255,255,0.35)'; ga.fillRect(x + 3, y + 3, 8, h - 6);
    if (Math.random() < 0.72) { ge.fillStyle = Math.random() < 0.5 ? '#ffd98a' : '#ffe9bd'; ge.fillRect(x, y, w, h); }
  }
  ga.fillStyle = '#ddd'; ga.fillRect(0, 0, 6, 6);
  const ta = new THREE.CanvasTexture(a), te = new THREE.CanvasTexture(e);
  for (const t of [ta, te]) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; }
  return { map: ta, emissive: te };
}

/** 벽 크기에 맞춘 UV (창문이 늘어나지 않게) */
function boxWithUV(w, h, d) {
  const g = new THREE.BoxGeometry(w, h, d).translate(0, h / 2, 0);
  const uv = g.attributes.uv;
  const spans = [[d, h], [d, h], null, null, [w, h], [w, h]];
  for (let f = 0; f < 6; f++) for (let k = 0; k < 4; k++) {
    const i = f * 4 + k;
    if (!spans[f]) { uv.setXY(i, 0.01, 0.01); continue; }
    uv.setXY(i, uv.getX(i) * spans[f][0] / 12, uv.getY(i) * spans[f][1] / 7);
  }
  return g;
}

// 땅의 결: 풀잎·흙 알갱이 무늬를 아주 잘게 겹쳐, 가까이 가도 뭉개져 보이지 않게
let DETAIL = null;
function detailTex() {
  if (DETAIL) return DETAIL;
  const S = 256, c = document.createElement('canvas'); c.width = c.height = S;
  const g = c.getContext('2d');
  g.fillStyle = '#808080'; g.fillRect(0, 0, S, S);
  let seed = 977; const r = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  for (let i = 0; i < 2600; i++) {
    const x = r() * S, y = r() * S, l = 2 + r() * 6, a = -Math.PI / 2 + (r() - 0.5) * 1.2, v = r() < 0.5 ? 40 + r() * 50 : 170 + r() * 60;
    g.strokeStyle = `rgba(${v},${v},${v},0.55)`; g.lineWidth = 1 + r();
    for (const dx of [0, -S, S]) for (const dy of [0, -S, S]) { g.beginPath(); g.moveTo(x + dx, y + dy); g.lineTo(x + dx + Math.cos(a) * l, y + dy + Math.sin(a) * l); g.stroke(); }
  }
  for (let i = 0; i < 60; i++) { const v = r() < 0.5 ? 90 : 160; g.fillStyle = `rgba(${v},${v},${v},0.12)`; g.beginPath(); g.arc(r() * S, r() * S, 6 + r() * 20, 0, Math.PI * 2); g.fill(); }
  DETAIL = new THREE.CanvasTexture(c);
  DETAIL.wrapS = DETAIL.wrapT = THREE.RepeatWrapping; DETAIL.anisotropy = 8;
  return DETAIL;
}
/** 재질에 땅의 결을 입힌다 (k: 미터당 반복, amp: 세기). 멀리선 평균이 1이라 색이 그대로다 */
function withDetail(mat, k = 1 / 2.5, amp = 0.34) {
  const tex = detailTex();
  mat.onBeforeCompile = sh => {
    sh.uniforms.uDetail = { value: tex };
    sh.vertexShader = 'varying vec2 vDetailUv;\n' + sh.vertexShader.replace('#include <uv_vertex>', `#include <uv_vertex>\n  vDetailUv = position.xz * ${k.toFixed(4)};`);
    sh.fragmentShader = 'uniform sampler2D uDetail;\nvarying vec2 vDetailUv;\n' + sh.fragmentShader.replace('#include <map_fragment>', `#include <map_fragment>\n  { float d1 = texture2D(uDetail, vDetailUv).r, d2 = texture2D(uDetail, vDetailUv * 0.137 + 0.31).r; diffuseColor.rgb *= ${(1 - amp * 0.5).toFixed(3)} + ${amp.toFixed(3)} * (d1 * 0.65 + d2 * 0.35); }`);
  };
  mat.customProgramCacheKey = () => 'gdetail' + k + amp;
  return mat;
}

function biomeGround(lat) {
  const a = Math.abs(lat);
  if (a > 64) return '#a7ae98';
  if (a > 50) return '#5e8250';
  if (a > 36) return '#6f954f';
  if (a > 22) return '#9a9a5e';
  return '#5e9146';
}

export class Cities {
  constructor(parent, meta, earthMesh) {
    this.meta = meta;
    this.earthMesh = earthMesh;
    this.ray = new THREE.Raycaster();
    this.root = new THREE.Group(); this.root.name = 'cities';
    parent.add(this.root);
    this.towns = new Map();
    this.mats = new Map();
    this.win = windowTextures();
    this.winMats = [];
    this.markerTex = glowTexture('rgba(255,236,190,1)', 'rgba(255,180,90,0.45)', 64);
    this.flameMats = [];
    this.smoke = [];
    this.cranes = [];
    this.lineMats = new Map();
    this.wallMats = new Map();
    this.smokeTex = glowTexture('rgba(200,200,200,0.9)', 'rgba(150,150,150,0.25)', 64);
    const self = this;
    this.bctx = {
      mat: (c, o) => self.mat(c, o),
      wallMat: (st, hex, tex) => self.wallMat(st, hex, tex),
      lineMat: c => self.lineMat(c),
      flames: this.flameMats, cranes: this.cranes,
      smokeAt: (grp, x, y, z, k, fire) => self.smokeAt(grp, x, y, z, k, fire),
      lamp: m => m, glowTex: this.markerTex,
      detailMat: () => (self._detailMat ||= new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.82 })),
      roofMat: () => (self._roofMat ||= new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.9, side: THREE.DoubleSide, flatShading: true })),
      lite: PHONE,
    };
    this.selected = null;
    this.night = 0;
    this.selMarker = this.makeSelMarker();
  }

  mat(color, opts = {}) {
    const key = color + JSON.stringify(opts);
    let m = this.mats.get(key);
    if (!m) {
      if (opts.windows) {
        m = new THREE.MeshStandardMaterial({ color, map: this.win.map, emissiveMap: this.win.emissive, emissive: 0xffffff, emissiveIntensity: 0, roughness: opts.glass ? 0.35 : 0.85, metalness: opts.glass ? 0.3 : 0 });
        this.winMats.push(m);
      } else if (opts.basic) m = new THREE.MeshBasicMaterial({ color, transparent: !!opts.opacity, opacity: opts.opacity ?? 1, depthWrite: !opts.opacity });
      else m = new THREE.MeshStandardMaterial({ color, roughness: 0.9, metalness: 0, transparent: !!opts.opacity, opacity: opts.opacity ?? 1, emissive: opts.emissive || 0x000000, emissiveIntensity: opts.emissive ? 1 : 0 });
      this.mats.set(key, m);
    }
    return m;
  }

  wallMat(st, hex, tex) {
    const key = st + hex;
    let m = this.wallMats.get(key);
    if (!m) {
      m = new THREE.MeshStandardMaterial({ map: tex.map, emissiveMap: tex.emissive, emissive: 0xffffff, emissiveIntensity: 0, roughness: st === 'glass' ? 0.25 : 0.88, metalness: st === 'glass' ? 0.35 : 0 });
      m.onBeforeCompile = sh => {
        sh.vertexShader = 'varying float vWallY;\n' + sh.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n  vWallY = position.y;');
        sh.fragmentShader = 'varying float vWallY;\n' + sh.fragmentShader.replace('#include <map_fragment>', '#include <map_fragment>\n  diffuseColor.rgb *= mix(0.5, 1.0, smoothstep(0.0, 4.0, vWallY)) * mix(1.0, 1.07, smoothstep(8.0, 45.0, vWallY));');
      };
      m.customProgramCacheKey = () => 'wall-ao';
      this.wallMats.set(key, m); this.winMats.push(m);
    }
    return m;
  }
  lineMat(c) {
    let m = this.lineMats.get(c);
    if (!m) { m = new THREE.LineBasicMaterial({ color: c }); this.lineMats.set(c, m); }
    return m;
  }
  /** 굴뚝·불난 건물의 연기: 피어오르며 흩어지는 스프라이트 몇 개 */
  smokeAt(grp, x, y, z, k = 1, fire = false) {
    const n = fire ? 7 : 4;
    for (let i = 0; i < n; i++) {
      const spr = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.smokeTex, color: fire ? 0x3a3532 : 0xd8d8d8, transparent: true, depthWrite: false, opacity: 0 }));
      spr.position.set(x, y, z);
      grp.add(spr);
      this.smoke.push({ spr, x, y, z, k, ph: i / n, sp: fire ? 0.35 : 0.12 + Math.random() * 0.05 });
    }
  }

  makeSelMarker() {
    const g = new THREE.Group();
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.7, 0.95, 32).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: 0x58b4ff, transparent: true, opacity: 0.9, depthWrite: false, side: THREE.DoubleSide }));
    ring.position.y = 0.05;
    const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.25, 60, 8, 1, true).translate(0, 30, 0), new THREE.MeshBasicMaterial({ color: 0x7ec8ff, transparent: true, opacity: 0.22, depthWrite: false, blending: THREE.AdditiveBlending }));
    g.add(ring, beam);
    g.visible = false;
    return g;
  }

  /** 정착지 목록을 반영 */
  syncTowns(state) {
    for (const s of state.settlements.values()) {
      let t = this.towns.get(s.id);
      if (!t) { t = this.makeTown(s); this.towns.set(s.id, t); state.dirty.buildings.add(s.id); }
      t.s = s;
      // 신호등이 켜지거나 정류장이 생기면 길 소품을 다시
      const tk = Object.keys(s.signals || {}).join() + '|' + (s.bus?.stops || []).map(x => (x.built ? 1 : 0)).join('');
      if (tk !== t.trafficKey) { t.trafficKey = tk; state.dirty.buildings.add(s.id); }
      t.marker.scale.setScalar(0.012 + s.level * 0.005 + Math.min(0.012, s.pop * 0.0004));
      t.marker.material.opacity = s.abandoned ? 0.25 : 1;
    }
  }

  makeTown(s) {
    const { up, east, north } = frameAt(s.lat, s.lon);
    const south = north.clone().negate();
    const g = new THREE.Group();
    g.matrixAutoUpdate = false;
    // 지구 다각형 면은 실제 구보다 최대 ~200m 낮다 → 렌더링된 지표 위에 정확히 앉힌다
    this.ray.set(up.clone().multiplyScalar(R + 5), up.clone().negate());
    const hit = this.ray.intersectObject(this.earthMesh, false)[0];
    const base = hit ? hit.point.length() + 0.0008 : R;
    const m = new THREE.Matrix4().makeBasis(east, up, south);
    m.multiply(new THREE.Matrix4().makeScale(0.001, 0.001, 0.001));
    m.setPosition(up.clone().multiplyScalar(base));
    g.matrix.copy(m);
    g.matrixWorldNeedsUpdate = true;
    this.root.add(g);
    const marker = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.markerTex, transparent: true, depthWrite: false, depthTest: true, blending: THREE.AdditiveBlending, sizeAttenuation: false }));
    marker.position.copy(up).multiplyScalar(R + 2);
    this.root.add(marker);
    const t = { s, g, marker, base, center: up.clone().multiplyScalar(base), up, east, south, bver: 0, buildings: new THREE.Group(), bmap: new Map(), ground: null, anns: null, dots: null, ids: [], groundKey: '' };
    t.terrain = new Terrain(s.site);
    // 마을 전체를 함께 휘는 물결 (warp.js): 움막 시절 흙길 동네는 구불구불, 길을 닦은 동네는 반듯하게
    { const sf = straightField(s.roads); t.W = makeWarp(s.id, sf.S); t.warpKey = sf.key; }
    const hc = new Map();
    t.hAt = (x, z) => {
      const k = Math.round(x / 2) * 100003 + Math.round(z / 2);
      let h = hc.get(k);
      if (h === undefined) { h = Math.max(0, t.terrain.height(x, z)); if (hc.size > 50000) hc.clear(); hc.set(k, h); }
      return h;
    };
    g.add(t.buildings);
    return t;
  }

  /** 자연: 산과 언덕(지형), 물(바다·강·호수), 숲. 가까워졌을 때 한 번 만든다 */
  buildNature(t) {
    const T = t.terrain, N = 168, TR = TERRAIN_R, step = 2 * TR / N;
    const pos = new Float32Array((N + 1) * (N + 1) * 3), col = new Float32Array((N + 1) * (N + 1) * 3), H = new Float32Array((N + 1) * (N + 1));
    for (let j = 0; j <= N; j++) for (let i = 0; i <= N; i++) {
      const x = -TR + i * step, z = -TR + j * step, k = j * (N + 1) + i;
      const rr = Math.hypot(x, z);
      // 가장자리는 지구 표면 아래로 살짝 가라앉혀 절벽 없이 이어지게
      const sm = T.sample(x, z);
      const h = (sm.water === 'river' ? Math.max(0.15, sm.h) : sm.h) - 60 * Math.min(1, Math.max(0, (rr - TR * 0.955) / (TR * 0.045)));
      H[k] = h; pos[k * 3] = x; pos[k * 3 + 1] = h; pos[k * 3 + 2] = z;
    }
    const grass = new THREE.Color(biomeGround(t.s.lat)), forest = new THREE.Color('#2f5a2e'), sand = new THREE.Color('#d9c89a'), rock = new THREE.Color('#7b7166'),
      snow = new THREE.Color('#eef1f4'), wet = new THREE.Color('#6d6a52'), cc = new THREE.Color(), muted = new THREE.Color(biomeGround(t.s.lat)).lerp(new THREE.Color('#8a9a78'), 0.5);
    const snowLine = t.s.site?.biome === 'snow' ? 180 : t.s.site?.biome === 'tropical' ? 900 : 520;
    const rv0 = t.s.site?.river;
    const snowMask = new Float32Array((N + 1) * (N + 1));
    for (let j = 0; j <= N; j++) for (let i = 0; i <= N; i++) {
      const k = j * (N + 1) + i, h = H[k], x = pos[k * 3], z = pos[k * 3 + 2];
      const hx = H[j * (N + 1) + Math.min(N, i + 1)] - H[j * (N + 1) + Math.max(0, i - 1)], hz = H[Math.min(N, j + 1) * (N + 1) + i] - H[Math.max(0, j - 1) * (N + 1) + i];
      const slope = Math.hypot(hx, hz) / (2 * step);
      const fr = T.forest(x, z, h);
      if (h < 0.4 && !(T.sample(x, z).water === 'river' || (rv0 && h > 0))) cc.copy(wet).lerp(sand, 0.4);
      else if (h < 2.2 && t.s.site?.coast) cc.copy(sand);
      else { cc.copy(grass).lerp(forest, Math.min(1, fr * 1.3)); if (t.s.site?.biome === 'desert') cc.lerp(sand, 0.55); }
      cc.lerp(rock, Math.min(1, Math.max(0, (slope - 0.35) * 2.2) + Math.max(0, (h - 260) / 300)));
      if (h > snowLine) cc.lerp(snow, Math.min(1, (h - snowLine) / 120));
      const edge = Math.min(1, Math.max(0, (Math.hypot(x, z) - TR * 0.8) / (TR * 0.17)));
      cc.lerp(muted, edge * 0.7);
      const n = 0.92 + ((i * 928371 + j * 1237) % 97) / 97 * 0.12;
      col[k * 3] = cc.r * n; col[k * 3 + 1] = cc.g * n; col[k * 3 + 2] = cc.b * n;
      snowMask[k] = h < 0.4 ? 0 : Math.max(0, 1 - Math.max(0, slope - 0.25) * 2.5) * (1 - edge * 0.5);
    }
    const idx = [];
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const cx = -TR + (i + 0.5) * step, cz = -TR + (j + 0.5) * step;
      if (cx * cx + cz * cz > TR * TR) continue;
      const a = j * (N + 1) + i, b = a + N + 1;
      idx.push(a, b, a + 1, b, b + 1, a + 1);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
    const alpha = new Float32Array((N + 1) * (N + 1));
    for (let j = 0; j <= N; j++) for (let i = 0; i <= N; i++) { const rr = Math.hypot(-TR + i * step, -TR + j * step); alpha[j * (N + 1) + i] = 1 - Math.min(1, Math.max(0, (rr - TR * 0.62) / (TR * 0.33))); }
    geo.setAttribute('alpha', new THREE.BufferAttribute(alpha, 1));
    geo.setIndex(idx);
    geo.computeVertexNormals();
    t.W.geo(geo);
    const landMat = withDetail(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.95, metalness: 0, transparent: true }), 1 / 3, 0.3);
    const ob = landMat.onBeforeCompile;
    landMat.onBeforeCompile = sh => {
      ob(sh);
      sh.vertexShader = 'attribute float alpha;\nvarying float vEdgeA;\n' + sh.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n  vEdgeA = alpha;');
      sh.fragmentShader = 'varying float vEdgeA;\n' + sh.fragmentShader.replace('#include <dithering_fragment>', '#include <dithering_fragment>\n  gl_FragColor.a *= vEdgeA;');
    };
    landMat.customProgramCacheKey = () => 'land-edge';
    const land = new THREE.Mesh(geo, landMat);
    land.renderOrder = -1;
    land.userData.terrain = true;
    t.baseCol = col.slice(); t.snowMask = snowMask; t.landGeo = geo; t.snowApplied = 0;
    const water = new THREE.Mesh(new THREE.CircleGeometry(TR * 0.955, 96).rotateX(-Math.PI / 2), new THREE.MeshStandardMaterial({ color: 0x2b6a96, transparent: true, opacity: 0.86, roughness: 0.12, metalness: 0.15 }));
    water.position.y = -0.3;
    t.g.add(land, water);
    // 강: 지형 격자보다 가는 물길도 끊기지 않도록 지형 위에 덮는 띠
    const rv = t.s.site?.river;
    if (rv) {
      const hGrid = (x, z) => {
        const fx = (x + TR) / step, fz = (z + TR) / step, i = Math.max(0, Math.min(N - 1, Math.floor(fx))), j = Math.max(0, Math.min(N - 1, Math.floor(fz)));
        const u = fx - i, v = fz - j, k = j * (N + 1) + i;
        return (H[k] * (1 - u) + H[k + 1] * u) * (1 - v) + (H[k + N + 1] * (1 - u) + H[k + N + 2] * u) * v;
      };
      const rc = Math.cos(rv.a), rs = Math.sin(rv.a);
      const center = u => rv.off + rv.m * Math.sin(u / 950 + rv.p) + rv.m * 0.35 * Math.sin(u / 330 + rv.p2);
      const rp = [], ri = [];
      let prevOk = false;
      for (let u = -TR; u <= TR; u += 16) {
        const v = center(u), dv = (center(u + 1) - center(u - 1)) / 2;
        const x = u * rc - v * rs, z = u * rs + v * rc;
        const ok = x * x + z * z < (TR * 0.95) ** 2;
        const tx = rc - dv * rs, tz = rs + dv * rc, tl = Math.hypot(tx, tz);
        const nx = -tz / tl, nz = tx / tl, hw = rv.w * 0.85;
        const base = rp.length / 3;
        const top = (px, pz) => { const i = Math.floor((px + TR) / step), j = Math.floor((pz + TR) / step); let m = -1e9; for (let dj = -1; dj <= 2; dj++) for (let di = -1; di <= 2; di++) { const ii = Math.max(0, Math.min(N, i + di)), jj = Math.max(0, Math.min(N, j + dj)); m = Math.max(m, H[jj * (N + 1) + ii]); } return m; };
        const ry = Math.min(top(x, z), Math.max(hGrid(x, z), 0.15) + 3) + 0.35;
        for (const sgn of [-1, 1]) { const px = x + nx * hw * sgn, pz = z + nz * hw * sgn; rp.push(px, Math.max(ry, hGrid(px, pz) + 0.35), pz); }
        if (ok && prevOk) ri.push(base - 2, base - 1, base, base - 1, base + 1, base);
        prevOk = ok;
      }
      const rg = new THREE.BufferGeometry();
      rg.setAttribute('position', new THREE.Float32BufferAttribute(rp, 3)); rg.setIndex(ri); rg.computeVertexNormals(); t.W.geo(rg);
      const river = new THREE.Mesh(rg, new THREE.MeshStandardMaterial({ color: 0x2f74a6, roughness: 0.15, metalness: 0.1, transparent: true, opacity: 0.92, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -3, depthWrite: false }));
      river.renderOrder = 2;
      t.g.add(river);
      t.riverMesh = river;
    }
    // 나무 후보 (숲은 촘촘히, 들판엔 드문드문)
    const trees = [];
    const SP = 30;
    for (let x = -TR * 0.9; x < TR * 0.9; x += SP) for (let z = -TR * 0.9; z < TR * 0.9; z += SP) {
      const hh = (Math.sin(x * 12.9898 + z * 78.233) * 43758.5453) % 1, r1 = Math.abs(hh), r2 = Math.abs((hh * 7.31) % 1);
      const px = x + (r1 - 0.5) * SP, pz = z + (r2 - 0.5) * SP;
      if (px * px + pz * pz > (TR * 0.88) ** 2) continue;
      const p = T.sample(px, pz);
      if (p.water || p.h < 1.2) continue;
      const f = T.forest(px, pz, p.h);
      if (r1 > f * 0.95 + 0.03) continue;
      const kind = f > 0.5 && p.h > 120 ? 1 : 0, r3 = Math.abs((hh * 13.37 + r2 * 3.1) % 1);
      trees.push([px, p.h, pz, 0.7 + r2 * 0.7, kind, pickSpecies(t.s.site?.biome, kind, r3, t.s.lat)]);
      if (trees.length > (PHONE ? 6000 : 14000)) break;
    }
    t.treeList = trees;
    t.trees = new TreeSet(t.g, trees.length);   // 나무 종류별 (flora.js)
    t.nature = { land, water };
    this.refreshTrees(t);
  }

  /** 건물과 도로가 들어선 자리의 나무는 베어진다 */
  refreshTrees(t, blds = null) {
    if (!t.treeList) return;
    const sea = this.seasonOf(t);
    blds = blds || t.lastBlds || [];
    const cleared = [];
    for (const b of blds) cleared.push([b.x, b.z, Math.max(b.w, b.d) / 2 + 9]);
    let devR = 0;
    for (const b of blds) if (b.type !== 'farm') devR = Math.max(devR, Math.hypot(b.x, b.z));
    const core = devR > 0 ? devR + 40 : 45;
    const keep = [];
    for (const tr of t.treeList) {
      const [x, , z] = tr;
      if (x * x + z * z < core * core) continue;
      let hit = false;
      for (const [cx, cz, r] of cleared) if ((x - cx) ** 2 + (z - cz) ** 2 < r * r) { hit = true; break; }
      if (!hit) keep.push(tr);
    }
    t.treeShade = t.trees.fill(keep, t.W.P, sea, t.s.site?.biome);
  }

  /** 이 정착지의 지금 계절·달·쌓인 눈 */
  seasonOf(t) {
    const d = dateOf(this.now || 0);
    return { season: t.s.weather?.season || seasonOfMonth(d.month, t.s.lat), month: t.s.lat < 0 ? ((d.month + 5) % 12) + 1 : d.month, snow: t.s.snow || 0, temp: t.s.weather?.temp ?? 12 };
  }
  /** 지형에 눈을 덮거나 걷어낸다 */
  applySnow(t) {
    if (!t.landGeo) return;
    const snow = t.s.snow || 0;
    if (Math.abs(snow - t.snowApplied) < 0.04) return;
    t.snowApplied = snow;
    const col = t.landGeo.attributes.color.array, base = t.baseCol, mask = t.snowMask;
    for (let k = 0; k < mask.length; k++) {
      const a = Math.min(0.92, snow * 1.1) * mask[k];
      col[k * 3] = base[k * 3] * (1 - a) + 0.95 * a; col[k * 3 + 1] = base[k * 3 + 1] * (1 - a) + 0.965 * a; col[k * 3 + 2] = base[k * 3 + 2] * (1 - a) + 0.98 * a;
    }
    t.landGeo.attributes.color.needsUpdate = true;
  }

  /** 정착지 하나의 건물/지면 다시 만들기 */
  rebuild(state, sid) {
    const t = this.towns.get(sid);
    if (!t) return;
    const s = t.s;
    // 길을 새로 닦아 반듯해진 동네가 생기면 마을을 새로 휜다 (땅·숲·길·집 모두)
    const sf = straightField(s.roads);
    if (sf.key !== t.warpKey) this.rewarp(t, sf);
    const era = state.countries.get(s.country)?.era ?? 0;
    const blds = [...state.buildings.values()].filter(b => b.sid === sid);
    // 지면
    let maxR = 60;
    for (const b of blds) maxR = Math.max(maxR, Math.hypot(b.x, b.z) + Math.max(b.w, b.d));
    const rg = Math.ceil((maxR + 90) / 100) * 100;
    if (!t.ground || t.groundR !== rg) {
      if (t.ground) { t.g.remove(t.ground); t.ground.geometry.dispose(); t.ground.material.map.dispose(); }
      const canvas = document.createElement('canvas'); canvas.width = canvas.height = rg > 300 && !PHONE ? 2048 : 1024;
      const tex = new THREE.CanvasTexture(canvas); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
      // 도로·광장·밭을 지형 위에 덮는 얇은 막 (지형의 높낮이를 따른다)
      const M = 96, geo = new THREE.PlaneGeometry(2 * rg, 2 * rg, M, M).rotateX(-Math.PI / 2);
      const pa = geo.attributes.position;
      for (let i = 0; i < pa.count; i++) pa.setY(i, t.hAt(pa.getX(i), pa.getZ(i)) + 0.45);
      geo.computeVertexNormals();
      t.W.geo(geo);   // 칠한 길·마당·밭이 함께 휜다
      const ground = new THREE.Mesh(geo, withDetail(new THREE.MeshStandardMaterial({ map: tex, roughness: 1, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2 })));
      ground.renderOrder = 1;
      t.g.add(ground);
      t.ground = ground; t.groundR = rg; t.canvas = canvas; t.groundTex = tex;
    }
    const works = blds.filter(b => b.infra && !b.done);
    const real = blds.filter(b => !b.infra);
    t.lastBlds = real;
    this.refreshTrees(t, real);
    this.paintGround(t, real, era, works);
    // 도로 소품 (가로등·가로수·신호등·공사 고깔)
    const roadKey = JSON.stringify(s.roads || {}) + works.map(w => w.id + ':' + Math.round((w.p || 0) * 20) + ':' + (w.stage ?? '')).join(',') + '|' + (t.trafficKey || '');
    if (roadKey !== t.roadKey) {
      t.roadKey = roadKey;
      if (t.roadProps) { t.g.remove(t.roadProps.grp); t.roadProps.grp.traverse(o => o.dispose?.()); }
      t.roadProps = buildRoadProps(this.roadsOf(s, real), works, t.hAt, { signals: s.signals, stops: s.bus?.stops, era });
      t.W.tree(t.roadProps.grp);
      t.g.add(t.roadProps.grp);
      // 입체 노면·보도 (가까이서도 또렷하게)
      if (t.roadMesh) { t.g.remove(t.roadMesh.grp); t.roadMesh.grp.traverse(o => { if (o.isMesh) { o.geometry.dispose(); o.material.dispose(); } }); }
      t.roadMesh = buildRoadMeshes(this.roadsOf(s, real), works, t.hAt, { signals: s.signals });
      t.roadMesh.snow.value = s.snow || 0;
      t.W.tree(t.roadMesh.grp);
      t.g.add(t.roadMesh.grp);
      this.colorRoadTrees(t);
    }
    // 건물
    const sea = this.seasonOf(t);
    const snowB = Math.round(Math.min(1, sea.snow) * 4) / 4, cold = sea.season === '겨울' || sea.temp < 6;
    const keep = new Set();
    for (const b of real) {
      keep.add(b.id);
      const key = `${b.type}|${b.done}|${Math.round((b.p || 0) * 40)}|${b.h}|${b.fire ? 1 : 0}${b.burnt ? 1 : 0}${b.stalled ? 1 : 0}${(b.crew || 0) > 0 ? 1 : 0}|${snowB}|${cold ? 1 : 0}|${era}|${b.demo != null ? Math.round(b.demo * 20) : ''}`;
      const old = t.bmap.get(b.id);
      if (old && old.userData.key === key) continue;
      if (old) { t.buildings.remove(old); disposeGroup(old); }
      const def = this.meta.buildings[b.type] || { roof: 'flat', color: '#999', kind: 'work' };
      const m = makeBuilding(this.bctx, b, def, { era, snow: snowB, hAt: t.hAt, cold });
      m.userData.key = key;
      t.W.obj(m);   // 휜 길을 따라 돌아앉는다
      t.buildings.add(m);
      t.bmap.set(b.id, m);
    }
    t.snowB = snowB; t.cold = cold;
    for (const [id, m] of t.bmap) if (!keep.has(id)) { t.buildings.remove(m); disposeGroup(m); t.bmap.delete(id); }
    this.plantShrubs(t, real, era);
    t.bver++;
  }

  /** 휘는 모양이 바뀌었다: 휜 채로 만들어 둔 것을 모두 걷어 내고 새 물결로 다시 짓는다 */
  rewarp(t, sf) {
    t.W = makeWarp(t.s.id, sf.S); t.warpKey = sf.key;
    const drop = o => { if (!o) return; t.g.remove(o); if (o.geometry && !SHARED.has(o.geometry)) o.geometry.dispose(); };
    if (t.nature) { drop(t.nature.land); drop(t.nature.water); t.nature = null; }
    drop(t.riverMesh); t.riverMesh = null;
    t.trees?.dispose(); t.trees = null; t.treeList = null;
    t.fauna?.dispose(); t.fauna = null;
    if (t.ground) { drop(t.ground); t.ground.material.map?.dispose(); t.ground = null; t.groundR = 0; }
    if (t.shadow) { drop(t.shadow.mesh); t.shadow.tex.dispose(); t.shadow = null; }
    if (t.roadProps) { t.g.remove(t.roadProps.grp); t.roadProps.grp.traverse(o => o.dispose?.()); t.roadProps = null; }
    if (t.roadMesh) { t.g.remove(t.roadMesh.grp); t.roadMesh.grp.traverse(o => { if (o.isMesh) { o.geometry.dispose(); o.material.dispose(); } }); t.roadMesh = null; }
    t.roadKey = '';
    if (t.shrubs) { drop(t.shrubs); t.shrubs = null; }
    for (const m of t.bmap.values()) { t.buildings.remove(m); disposeGroup(m); }
    t.bmap.clear();
    t.seasonKey = null;
  }

  /** 집 앞 관목과 꽃 (산업 시대부터: 화단·생울타리), 옛 마을은 마당가 덤불 */
  plantShrubs(t, blds, era) {
    if (t.shrubs) { t.g.remove(t.shrubs); t.shrubs.dispose(); t.shrubs = null; }
    const roads = this.roadsOf(t.s, blds), list = [];
    const onRoad = (x, z) => {
      const lx = Math.round((x - 10) / 100), lz = Math.round((z - 10) / 100);
      const gv = roads[`v,${lx},${Math.floor((z - 10) / 100)}`], gh = roads[`h,${Math.floor((x - 10) / 100)},${lz}`];
      if (gv != null && Math.abs(x - (lx * 100 + 10)) < ROAD_STYLE[gv].w / 2 + (ROAD_STYLE[gv].side || 0) + 0.7) return true;
      if (gh != null && Math.abs(z - (lz * 100 + 10)) < ROAD_STYLE[gh].w / 2 + (ROAD_STYLE[gh].side || 0) + 0.7) return true;
      return false;
    };
    const sea = this.seasonOf(t);
    const bloom = sea.season === '봄' || sea.season === '여름';
    const FLOW = ['#e0457b', '#f2c94c', '#ff7f50', '#c77dff', '#ffffff', '#ff4d4d'];
    for (const b of blds) {
      if (!b.done || b.type === 'farm' || b.type === 'campfire' || b.type === 'hut' || b.infra) continue;
      const def = this.meta.buildings[b.type] || {};
      if ((def.era ?? 0) < 3 && era < 3) continue;
      if (def.roof === 'saw' || ['carplant', 'chemplant', 'powerplant', 'mine', 'dock'].includes(b.type)) continue;
      const shp = shapeOf(b, def), rot = bRot(b), c = Math.cos(rot), sn = Math.sin(rot);
      const hb = n => { let h = ((b.id * 2654435761) ^ (n * 40503)) >>> 0; h ^= h >>> 15; h = Math.imul(h, 2246822519) >>> 0; return ((h ^ (h >>> 13)) >>> 0) % 1000 / 1000; };
      const put = (lx, lz, k) => {
        const x = b.x + lx * c + lz * sn, z = b.z - lx * sn + lz * c;
        if (onRoad(x, z)) return;
        const flower = bloom && hb(k + 50) < 0.32;
        list.push([x, z, flower ? 0.45 + hb(k) * 0.2 : 0.7 + hb(k) * 0.5, flower ? FLOW[Math.floor(hb(k + 9) * FLOW.length)] : null, hb(k + 3)]);
      };
      const W = b.w, D = b.d;
      // 앞쪽 화단 (현관 자리는 비운다)
      if (shp === 'box' || shp === 'twin' || shp === 'round') {
        const doorX = (hb(1) - 0.5) * W * 0.3;
        let k = 0;
        for (let x = -W / 2 + 0.9; x <= W / 2 - 0.9; x += 1.5) { if (Math.abs(x - doorX) < 2.3) continue; put(x, D / 2 + 1.0, k++); }
      }
      // 옆·뒤 생울타리 (집마다 다르게)
      if (hb(2) < 0.55) for (let z = -D / 2 + 1; z <= D / 2 - 1; z += 1.8) put((hb(4) < 0.5 ? -1 : 1) * (W / 2 + 1.0), z, 100 + Math.round(z * 10));
      if (hb(5) < 0.35) for (let x = -W / 2 + 1; x <= W / 2 - 1; x += 1.8) put(x, -D / 2 - 1.0, 300 + Math.round(x * 10));
      if (list.length > (PHONE ? 1800 : 4000)) break;
    }
    if (!list.length) return;
    if (!this.shrubGeo) {
      const g = new THREE.IcosahedronGeometry(0.62, 1);
      const p = g.attributes.position, col = new Float32Array(p.count * 3);
      for (let i = 0; i < p.count; i++) { const v = 0.7 + 0.35 * Math.min(1, Math.max(0, (p.getY(i) + 0.6) / 1.2)); col[i * 3] = col[i * 3 + 1] = col[i * 3 + 2] = v; }
      g.setAttribute('color', new THREE.BufferAttribute(col, 3));
      g.translate(0, 0.45, 0);
      this.shrubGeo = g;
      this.shrubMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.9, flatShading: true });
    }
    const im = new THREE.InstancedMesh(this.shrubGeo, this.shrubMat, list.length);
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), sc = new THREE.Vector3(), p = new THREE.Vector3(), col = new THREE.Color(), yA = new THREE.Vector3(0, 1, 0);
    const autumn = sea.season === '가을', winter = sea.season === '겨울';
    list.forEach(([x, z, s, flower, r], i) => {
      q.setFromAxisAngle(yA, r * 6.28);
      sc.set(s * (0.9 + r * 0.4), s * (flower ? 0.6 : 0.75 + r * 0.3), s * (0.9 + (1 - r) * 0.4));
      m.compose(p.set(x, t.hAt(x, z) + 0.45, z), q, sc);
      im.setMatrixAt(i, m);
      if (flower) col.set(flower);
      else { col.setHSL(0.25 + r * 0.08, 0.45, 0.22 + r * 0.1); if (autumn && r > 0.6) col.setHSL(0.08 + r * 0.04, 0.6, 0.35); if (winter) col.lerp(new THREE.Color('#5a6a50'), 0.4); }
      if (sea.snow > 0.2) col.lerp(new THREE.Color('#f4f7fa'), Math.min(0.7, sea.snow * 0.6));
      im.setColorAt(i, col);
    });
    im.frustumCulled = false;
    t.W.inst(im);
    t.g.add(im);
    t.shrubs = im;
  }

  /** 해가 드리우는 그림자: 건물·가로수·숲 나무를 해 반대쪽으로 늘여 땅 위 한 장에 칠한다 */
  ensureShadow(t) {
    if (t.shadow && t.shadow.rg === t.groundR) return t.shadow;
    if (t.shadow) { t.g.remove(t.shadow.mesh); t.shadow.mesh.geometry.dispose(); t.shadow.mesh.material.dispose(); t.shadow.tex.dispose(); }
    const rg = t.groundR, S = PHONE ? 1024 : 2048;
    const canvas = document.createElement('canvas'); canvas.width = canvas.height = S;
    const tex = new THREE.CanvasTexture(canvas); tex.anisotropy = 4;
    const M = 96, geo = new THREE.PlaneGeometry(2 * rg, 2 * rg, M, M).rotateX(-Math.PI / 2);
    const pa = geo.attributes.position;
    for (let i = 0; i < pa.count; i++) pa.setY(i, t.hAt(pa.getX(i), pa.getZ(i)) + 0.68);
    t.W.geo(geo);
    const mesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: 0x141c2a, alphaMap: tex, transparent: true, opacity: 0, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4 }));
    mesh.renderOrder = 5;
    t.g.add(mesh);
    t.shadow = { canvas, tex, mesh, rg, key: '', at: 0 };
    return t.shadow;
  }
  paintShadows(t, sx, sy, sz) {
    const sh = this.ensureShadow(t), c = sh.canvas, g = c.getContext('2d'), S = c.width, rg = sh.rg;
    const px = v => (v + rg) / (2 * rg) * S;
    g.fillStyle = '#000'; g.fillRect(0, 0, S, S);
    sh.tex.needsUpdate = true;
    const noSun = sy < 0.03;
    // 해가 낮을수록 길게 (아침·저녁), 너무 길어지지 않게
    const k = noSun ? 0 : 1 / Math.max(sy, 0.13);
    let ox = -sx * k, oz = -sz * k;
    const L = Math.hypot(ox, oz); if (L > 6) { ox *= 6 / L; oz *= 6 / L; }
    g.globalCompositeOperation = 'lighten';
    const poly = pts => {
      // 볼록 껍질 (모노톤 체인)
      pts.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
      const cr = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
      const lo = [], up = [];
      for (const p of pts) { while (lo.length >= 2 && cr(lo[lo.length - 2], lo[lo.length - 1], p) <= 0) lo.pop(); lo.push(p); }
      for (let i = pts.length - 1; i >= 0; i--) { const p = pts[i]; while (up.length >= 2 && cr(up[up.length - 2], up[up.length - 1], p) <= 0) up.pop(); up.push(p); }
      const h = lo.slice(0, -1).concat(up.slice(0, -1));
      g.beginPath(); h.forEach(([x, z], i) => (i ? g.lineTo(px(x), px(z)) : g.moveTo(px(x), px(z)))); g.closePath(); g.fill();
    };
    // 건물 둘레 접지 그늘 (부드럽게 번지도록 크기를 달리해 몇 겹)
    for (const [grow, col] of [[2.6, '#2a2a2a'], [1.6, '#474747'], [0.8, '#6a6a6a']]) {
      g.fillStyle = col;
      for (const b of t.lastBlds || []) {
        if (b.type === 'farm' || b.type === 'campfire' || b.infra || !b.done) continue;
        const rot = bRot(b), cs = Math.cos(rot), sn = Math.sin(rot);
        g.beginPath();
        [[-1, -1], [1, -1], [1, 1], [-1, 1]].forEach(([lx, lz], i) => { const ax = lx * (b.w / 2 + grow), az = lz * (b.d / 2 + grow); const x = b.x + ax * cs + az * sn, z = b.z - ax * sn + az * cs; i ? g.lineTo(px(x), px(z)) : g.moveTo(px(x), px(z)); });
        g.closePath(); g.fill();
      }
    }
    g.fillStyle = '#fff';
    for (const b of t.lastBlds || []) {
      if (b.type === 'farm' || b.type === 'campfire' || b.infra) continue;
      const def = this.meta.buildings[b.type] || {};
      let hE = b.done ? b.h : b.h * Math.max(0.08, b.p || 0);
      if (b.done) { const r = def.roof; hE += r === 'gable' || r === 'pyramid' || r === 'cone' ? Math.min(b.w, b.d) * 0.3 : r === 'dome' ? Math.min(b.w, b.d) * 0.25 : r === 'flat' ? 0.9 : 0; }
      if (hE < 0.5) continue;
      const rot = bRot(b), cs = Math.cos(rot), sn = Math.sin(rot);
      const shp = b.done ? shapeOf(b, def) : 'box';
      const foot = [];
      if (shp === 'round') { const r = Math.min(b.w, b.d) / 2; for (let i = 0; i < 10; i++) { const a = i / 10 * Math.PI * 2; foot.push([Math.cos(a) * r, Math.sin(a) * r]); } }
      else for (const [lx, lz] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) foot.push([lx * b.w / 2, lz * b.d / 2]);
      const pts = [];
      for (const [lx, lz] of foot) { const x = b.x + lx * cs + lz * sn, z = b.z - lx * sn + lz * cs; pts.push([x, z], [x + ox * hE, z + oz * hE]); }
      poly(pts);
    }
    // 가로수: 줄기 + 둥근 수관
    const blob = (x, z, r) => { g.beginPath(); g.arc(px(x), px(z), r * S / (2 * rg), 0, Math.PI * 2); g.fill(); };
    for (const [x, z] of t.roadProps?.treePos || []) {
      g.beginPath(); g.moveTo(px(x - 0.15), px(z)); g.lineTo(px(x + ox * 2.6 - 0.15), px(z + oz * 2.6)); g.lineTo(px(x + ox * 2.6 + 0.15), px(z + oz * 2.6)); g.lineTo(px(x + 0.15), px(z)); g.fill();
      blob(x + ox * 3.7, z + oz * 3.7, 1.9);
    }
    // 마을 둘레 숲 나무 (지면 그림 범위 안만)
    for (const [x, z, sx, sy] of t.treeShade || []) {
      if (Math.abs(x) > rg || Math.abs(z) > rg) continue;
      blob(x + ox * 6 * sy, z + oz * 6 * sy, 2.6 * sx);
    }
    g.globalCompositeOperation = 'source-over';
    sh.tex.needsUpdate = true;
  }

  /** 도로 등급표 (서버가 아직 안 보냈으면 개발된 블록 둘레를 흙길로) */
  roadsOf(s, blds) {
    if (s.roads) return s.roads; // 서버가 보낸 도로 (원시 시대엔 비어 있다)
    const roads = {};
    const blocks = new Set(['0,0', '-1,-1', '-1,0', '0,-1']);
    for (const b of blds) if (b.type !== 'farm') blocks.add(Math.floor(Math.floor(b.x / CELL) / BLOCK) + ',' + Math.floor(Math.floor(b.z / CELL) / BLOCK));
    for (const k of blocks) { const [bi, bj] = k.split(',').map(Number); for (const e of [`h,${bi},${bj}`, `h,${bi},${bj + 1}`, `v,${bi},${bj}`, `v,${bi + 1},${bj}`]) roads[e] = 0; }
    return roads;
  }

  paintGround(t, blds, era, works = []) {
    const c = t.canvas, g = c.getContext('2d'), S = c.width, rg = t.groundR;
    const px = v => (v + rg) / (2 * rg) * S, sc = S / (2 * rg);
    g.clearRect(0, 0, S, S);
    const off = CELL / 2;
    const snow = t.s.snow || 0, sea = this.seasonOf(t);
    // 광장: 농경 시대부터. 원시 시대엔 모닥불 둘레만 밟혀 흙이 드러난다
    if (era >= 1) {
      g.fillStyle = era >= 3 ? '#b9b2a4' : '#b09a74';
      g.beginPath(); g.arc(px(off), px(off), 18 * sc, 0, 6.28); g.fill();
    } else {
      for (const b of blds) if (b.type === 'campfire' && b.done) {
        const gr = g.createRadialGradient(px(b.x), px(b.z), 0, px(b.x), px(b.z), 11 * sc);
        gr.addColorStop(0, 'rgba(120,96,64,0.75)'); gr.addColorStop(1, 'rgba(120,96,64,0)');
        g.fillStyle = gr; g.beginPath(); g.arc(px(b.x), px(b.z), 11 * sc, 0, 6.28); g.fill();
      }
    }
    // 건물 바닥과 밭 (밭은 계절 따라: 봄 갈아엎은 흙, 여름 초록, 가을 누런 벼, 겨울 빈 밭)
    const fieldCol = { 봄: ['#8a7350', '#7fa83a'], 여름: ['#5f9a35', '#79a83a'], 가을: ['#d2b24a', '#c9a23f'], 겨울: ['#8b7a5e', '#7d6c52'] }[sea.season] || ['#c9b24f', '#7fa83a'];
    // 논: 벼농사 고장 (동아시아·동남아·남아시아) — 봄엔 물을 대고, 여름엔 푸르고, 가을엔 누렇다
    const rice = t.s.lon > 60 && t.s.lon < 150 && Math.abs(t.s.lat) < 42;
    const paddyCol = { 봄: '#7f9eaa', 여름: '#4f9a3c', 가을: '#d6b445', 겨울: '#8d7d60' }[sea.season] || '#4f9a3c';
    // 건물 좌표 기준 점 (x, z) → 화면, 건물이 틀어 앉은 만큼 돌려서
    const toPx = (b, rot) => ([x, z]) => { const c = Math.cos(rot), sn = Math.sin(rot); return [px(b.x + x * c + z * sn), px(b.z - x * sn + z * c)]; };
    const path = pts => { g.beginPath(); pts.forEach(([x, z], k) => (k ? g.lineTo(x, z) : g.moveTo(x, z))); g.closePath(); };
    for (const b of blds) {
      if (b.type === 'farm') {
        // 밭 모양: 네모 칸 안에서 모서리와 변이 들쭉날쭉한 다각형 (땅 생긴 대로)
        const hw = b.w / 2, hd = b.d / 2, P = [];
        const jit = (k, a) => (hash(b.id * 31 + k) - 0.5) * a;
        const corners = [[-hw, -hd], [0, -hd], [hw, -hd], [hw, 0], [hw, hd], [0, hd], [-hw, hd], [-hw, 0]];
        // 모서리는 조금 깎이고(0.86~0.97), 변 가운데는 살짝 부풀어(0.98~1.04) 둥그스름한 볼록 다각형
        corners.forEach(([x, z], k) => { const mid = k % 2 === 1; const f = mid ? 0.98 + hash(b.id * 7 + k) * 0.06 : 0.86 + hash(b.id * 7 + k) * 0.11; P.push([x * f + jit(k, 1.5), z * f + jit(k + 9, 1.5)]); });
        const pts = P.map(toPx(b, (hash(b.id * 3) - 0.5) * 0.25));
        g.save(); path(pts); g.clip();
        const x0 = px(b.x - hw - 4), z0 = px(b.z - hd - 4), ww = (b.w + 8) * sc, dd = (b.d + 8) * sc;
        if (rice && b.done) {
          // 논배미: 세 칸 남짓으로 나뉘고 논두렁이 둘러싼다
          g.fillStyle = paddyCol; g.fillRect(x0, z0, ww, dd);
          if (sea.season === '봄') { g.fillStyle = 'rgba(160,200,120,0.55)'; for (let k = 0; k < 140; k++) g.fillRect(x0 + hash(b.id + k * 13) * ww, z0 + hash(b.id * 3 + k * 7) * dd, 1.2, 1.2); }
          g.strokeStyle = '#6f6a45'; g.lineWidth = Math.max(1.2, 1.1 * sc);
          const n = 2 + Math.floor(hash(b.id * 9) * 3);
          for (let k = 1; k < n; k++) { const zz = z0 + dd * (k / n) + jit(k + 20, 6) * sc; g.beginPath(); g.moveTo(x0, zz); g.bezierCurveTo(x0 + ww * 0.33, zz + jit(k + 30, 8) * sc, x0 + ww * 0.66, zz + jit(k + 40, 8) * sc, x0 + ww, zz); g.stroke(); }
        } else {
          g.fillStyle = b.done ? fieldCol[hash(b.id) < 0.5 ? 0 : 1] : '#8a7350';
          g.fillRect(x0, z0, ww, dd);
          // 이랑: 밭마다 방향이 다르다
          g.strokeStyle = 'rgba(70,50,20,0.35)'; g.lineWidth = Math.max(1, 0.8 * sc);
          const ang = (hash(b.id * 17) - 0.5) * 1.2, cx0 = px(b.x), cz0 = px(b.z), L = Math.max(ww, dd);
          for (let k = -L; k < L; k += 2.5 * sc) { g.beginPath(); g.moveTo(cx0 + Math.cos(ang) * -L - Math.sin(ang) * k, cz0 + Math.sin(ang) * -L + Math.cos(ang) * k); g.lineTo(cx0 + Math.cos(ang) * L - Math.sin(ang) * k, cz0 + Math.sin(ang) * L + Math.cos(ang) * k); g.stroke(); }
        }
        if (snow > 0.05) { g.fillStyle = `rgba(244,247,250,${Math.min(0.85, snow)})`; g.fillRect(x0, z0, ww, dd); }
        g.restore();
        g.strokeStyle = rice && b.done ? '#6f6a45' : 'rgba(90,70,40,0.6)'; g.lineWidth = Math.max(1.2, 1.2 * sc); path(pts); g.stroke();
      } else if (yardKind(b)) {
        // 옛 집 마당: 들쭉날쭉한 마당 + 한쪽에 텃밭 (담장은 3D로 세운다)
        const rot = bRot(b);
        const pts = yardPoly(b).map(toPx(b, rot));
        g.fillStyle = snow > 0.3 ? '#e9edf0' : era >= 4 ? '#b9b0a0' : '#b8a27c'; path(pts); g.fill();
        if (hash(b.id * 23) < 0.6 && snow < 0.3) {
          const side = hash(b.id * 29) < 0.5 ? -1 : 1;
          const gx = side * (b.w / 2 + 2.6), patch = [[gx - 1.8, -3], [gx + 1.8, -3], [gx + 1.8, 3], [gx - 1.8, 3]].map(toPx(b, rot));
          g.fillStyle = sea.season === '겨울' ? '#7d6c52' : '#5b8a34'; path(patch); g.fill();
          g.strokeStyle = 'rgba(60,40,20,0.4)'; g.lineWidth = 1; path(patch); g.stroke();
        }
      } else {
        // 근대 이후: 모서리가 둥근 바닥 + 집·공공건물은 둘레에 풀밭(조경)
        const m = 3, x = px(b.x - b.w / 2 - m), z = px(b.z - b.d / 2 - m), w = (b.w + 2 * m) * sc, d = (b.d + 2 * m) * sc, r = Math.min(w, d) * 0.18;
        const big = (b.w + b.d) > 40;
        const kind = this.meta.buildings[b.type]?.kind;
        if ((kind === 'home' || kind === 'civic') && era >= 4 && snow < 0.3) {
          g.fillStyle = '#6f9a4a'; g.beginPath(); g.roundRect(x - 2.5 * sc, z - 2.5 * sc, w + 5 * sc, d + 5 * sc, r + 2.5 * sc); g.fill();
        }
        g.fillStyle = era >= 4 ? 'rgba(150,150,150,0.85)' : 'rgba(120,100,70,0.55)';
        g.beginPath(); g.roundRect(x, z, w, d, big ? r * 0.4 : r); g.fill();
      }
    }
    // 횡단보도: 켜진 신호등, 그리고 도색 단계까지 온 신호등 공사
    const cross = [...Object.keys(t.s.signals || {}), ...works.filter(w => w.type === 'signal' && w.stage >= 6).map(w => w.node)];
    paintRoads(g, px, sc, this.roadsOf(t.s, blds), works, snow, cross);
    const fade = g.createRadialGradient(S / 2, S / 2, S * 0.3, S / 2, S / 2, S / 2);
    fade.addColorStop(0, 'rgba(0,0,0,1)'); fade.addColorStop(0.75, 'rgba(0,0,0,0.75)'); fade.addColorStop(1, 'rgba(0,0,0,0)');
    g.globalCompositeOperation = 'destination-in'; g.fillStyle = fade; g.fillRect(0, 0, S, S);
    g.globalCompositeOperation = 'source-over';
    t.groundTex.needsUpdate = true;
  }

  /** 가로수 색도 계절을 따른다 */
  colorRoadTrees(t) {
    const cr = t.roadProps?.crowns;
    if (!cr) return;
    const sea = this.seasonOf(t), col = new THREE.Color();
    for (let i = 0; i < cr.count; i++) treeColor(col, sea.season, sea.month, sea.snow, 0, ((i * 0.618) % 0.6), t.s.site?.biome), cr.setColorAt(i, col);
    if (cr.instanceColor) cr.instanceColor.needsUpdate = true;
  }

  ensureAnnMeshes(t, n) {
    if (t.anns && t.cap >= n) return;
    const cap = Math.max(32, 2 ** Math.ceil(Math.log2(n + 1)));
    // 사람 모형 (팔다리·옷·머리 모양) — people.js
    t.anns = t.anns || new People(t.g);
    t.anns.ensure(cap);
    t.cap = cap;
    if (t.dots) { t.g.remove(t.dots); t.dots.geometry.dispose(); }
    const dg = new THREE.BufferGeometry();
    dg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(cap * 3), 3));
    dg.setAttribute('color', new THREE.BufferAttribute(new Float32Array(cap * 3), 3));
    t.dots = new THREE.Points(dg, new THREE.PointsMaterial({ size: 5, sizeAttenuation: false, vertexColors: true, transparent: true, opacity: 0.95, depthWrite: false }));
    t.dots.frustumCulled = false;
    t.g.add(t.dots);
  }

  /** 매 프레임: 거리별 표시, 앤 위치 갱신. 라벨 요청 목록을 돌려준다 */
  update(state, camera, rig, time) {
    const labels = [];
    const camPos = camera.position;
    const alt = rig.alt;
    this.now = state.now();
    // 떨어져 나간(다시 지어진) 건물의 효과는 정리
    if (!this.pruneT || time - this.pruneT > 2) {
      this.pruneT = time;
      const live = o => { while (o) { if (o === this.root) return true; o = o.parent; } return false; };
      for (const k of ['flameMats', 'cranes']) { const keep = this[k].filter(live); this[k].length = 0; this[k].push(...keep); }
      this.smoke = this.smoke.filter(sm => live(sm.spr));
    }
    for (const fm of this.flameMats) { const b = fm.userData.base || (fm.userData.base = fm.scale.y); fm.scale.y = b * (0.85 + Math.sin(time * 9 + fm.id) * 0.2); }
    for (const sm of this.smoke) {
      const k = (time * sm.sp + sm.ph) % 1;
      sm.spr.position.set(sm.x + Math.sin(k * 3 + sm.ph * 9) * sm.k * 1.5 + k * sm.k * 4, sm.y + k * sm.k * 14, sm.z);
      const sz = sm.k * (2 + k * 6);
      sm.spr.scale.set(sz, sz, 1);
      sm.spr.material.opacity = Math.sin(k * Math.PI) * (sm.k > 2 ? 0.75 : 0.45);
    }
    for (const j of this.cranes) j.rotation.y = j.userData.r0 + Math.sin(time * 0.12 + j.userData.ph) * 1.1;
    for (const m of this.winMats) m.emissiveIntensity = this.night * 1.4;
    for (const m of roadLampMats) m.emissiveIntensity = this.night * 2.2;
    this.nearest = null;
    const tmpM = new THREE.Matrix4(), q = new THREE.Quaternion(), sc = new THREE.Vector3(), p = new THREE.Vector3(), col = new THREE.Color(), up = new THREE.Vector3(0, 1, 0);
    this.selMarker.visible = false;
    this.builtThisFrame = false;
    this.shadowedThisFrame = false;
    // 최근 대화 (말풍선)
    const nowMin = state.now();
    const talkLine = new Map();
    for (let i = state.chat.length - 1; i >= 0 && i > state.chat.length - 80; i--) {
      const c = state.chat[i];
      if (nowMin - c.t > 90) break;
      if (!talkLine.has(c.a) && !talkLine.has(c.b)) talkLine.set(Math.min(c.a, c.b), c.line);
    }
    let bubbles = 0;
    const near = [];
    for (const t of this.towns.values()) {
      const dist = camPos.distanceTo(t.center);
      if (dist < 40) near.push([dist, t.s.id]);
      const facing = t.up.dot(p.copy(camPos).sub(t.center)) > -50;
      t.g.visible = dist < 900 && facing;
      // 멀어지면 마을 둘레 지형 조각은 지구 표면 속으로 녹아든다 (둥근 경계가 보이지 않게)
      if (t.nature) {
        const fade = Math.min(1, Math.max(0, (21 - dist) / 11));
        const L = t.nature.land, Wt = t.nature.water;
        L.material.opacity = fade; L.visible = fade > 0.01;
        Wt.material.opacity = 0.86 * fade; Wt.visible = fade > 0.01;
        if (t.riverMesh) { t.riverMesh.material.opacity = 0.92 * fade; t.riverMesh.visible = fade > 0.01; }
        if (t.trees) t.trees.visible = fade > 0.25;
      }
      if (t.g.visible && !t.nature && dist < 600 && !this.builtThisFrame) { this.buildNature(t); this.builtThisFrame = true; }
      if (t.g.visible && (!this.nearest || dist < this.nearest.dist)) this.nearest = { t, dist };
      // 계절·눈이 바뀌면 나무 색과 눈 덮인 땅·지붕을 다시
      if (t.g.visible && t.nature) {
        const sea = this.seasonOf(t);
        const sk = `${sea.season}|${sea.month}|${Math.round(sea.snow * 10)}`;
        if (sk !== t.seasonKey) {
          t.seasonKey = sk;
          this.refreshTrees(t); this.colorRoadTrees(t); this.applySnow(t);
          if (t.roadMesh) t.roadMesh.snow.value = sea.snow || 0;
          const snowB = Math.round(Math.min(1, sea.snow) * 4) / 4, cold = sea.season === '겨울' || sea.temp < 6;
          if (t.snowB !== undefined && (snowB !== t.snowB || cold !== t.cold)) state.dirty.buildings.add(t.s.id);
        }
      }
      if (t.g.visible && dist < 30 && t.groundR) {
        const sd = this.sunDir;
        const sx = sd ? sd.dot(t.east) : 0, sy = sd ? sd.dot(t.up) : 1, sz = sd ? sd.dot(t.south) : 0;
        const key = `${Math.round(sx * 300)},${Math.round(sy * 300)},${Math.round(sz * 300)},${t.bver},${t.groundR}`;
        const sh = t.shadow;
        if ((!sh || sh.key !== key) && performance.now() - (sh?.at || 0) > 400 && !this.shadowedThisFrame) {
          this.paintShadows(t, sx, sy, sz); t.shadow.key = key; t.shadow.at = performance.now(); this.shadowedThisFrame = true;
        }
        if (t.shadow) t.shadow.mesh.material.opacity = 0.66 * Math.min(1, Math.max(0.35, (sy - 0.03) / 0.15)) * (0.45 + 0.55 * (this.sunK ?? 1)) * Math.min(1, Math.max(0, (24 - dist) / 10));
      }
      t.marker.visible = alt > 40 && facing;
      if (facing && alt < 9000 && dist < 9000) labels.push({ key: 'town' + t.s.id, pos: t.center.clone().addScaledVector(t.up, alt < 30 ? 0.12 : 0), cls: 'town lv' + t.s.level, sid: t.s.id, html: `<b>${t.s.name}</b><small>${t.s.levelName} · ${t.s.pop}명</small>`, pri: 1 + t.s.level * 0.01 + Math.min(0.009, t.s.pop / 1e5) });
      if (!t.g.visible) continue;
      // 앤들
      const list = [];
      for (const [id, ps] of state.pos) if (ps.sid === t.s.id && !ps.travel && ps.act !== 'dead') list.push([id, ps]);
      this.ensureAnnMeshes(t, list.length);
      const showFig = dist < 5;
      const showDots = dist < 200 && dist > 0.6;
      let n = 0;
      t.anns.begin();
      const townEra = state.countries.get(t.s.country)?.era ?? 0, townSea = this.seasonOf(t).season, townRain = (WX[t.s.weather?.k]?.rain || 0) > 0;
      const driving = [], parked = [], parkSlot = new Map();
      const dpos = t.dots.geometry.attributes.position.array, dcol = t.dots.geometry.attributes.color.array;
      let dn = 0;
      t.ids.length = 0;
      for (const [id, ps] of list) {
        const a = state.anns.get(id);
        if (!a) continue;
        const ip = state.interp(ps);
        const [wx, wz] = t.W.P(ip.x, ip.z);
        // 차를 모는 앤은 차로, 버스 안의 앤(승객·기사)은 버스로 보인다
        if (ps.mode === 1) driving.push({ id, x: ip.x, z: ip.z, h: ip.h ?? ps.heading ?? 0 });
        else if (a.cr && a.h && dist < 6) {
          const hb = state.buildings.get(a.h);
          if (hb) {
            const k = parkSlot.get(a.h) || 0; parkSlot.set(a.h, k + 1);
            // 집 옆에 나란히 (아파트처럼 많으면 지하 주차장 — 몇 대만 밖에)
            if (k < Math.max(1, Math.floor(hb.d / 5))) parked.push({ id, x: hb.x + hb.w / 2 + 2.4, z: hb.z - hb.d / 2 + 2.6 + k * 5, h: 0 });
          }
        }
        const hidden = ps.act === 'sleep' || ps.mode >= 1;
        const selected = this.selected === id;
        if (showDots && (!hidden || ps.mode === 1)) {
          col.set(state.playerColor(a.o));
          if (selected) col.set('#ffffff');
          dpos[dn * 3] = wx; dpos[dn * 3 + 1] = t.hAt(ip.x, ip.z) + 3.5; dpos[dn * 3 + 2] = wz;
          dcol[dn * 3] = col.r; dcol[dn * 3 + 1] = col.g; dcol[dn * 3 + 2] = col.b;
          dn++;
        }
        if (selected) {
          this.selMarker.visible = true;
          if (this.selMarker.parent !== t.g) t.g.add(this.selMarker);
          this.selMarker.position.set(wx, t.hAt(ip.x, ip.z) + 0.7, wz);
          const s = Math.max(1, Math.min(40, dist * 30));
          this.selMarker.children[0].scale.setScalar(Math.max(1, s * 0.15));
        }
        if (!showFig || hidden) continue;
        const age = state.ageOf(a);
        const ageS = age < 3 ? 0.42 : age < 13 ? 0.55 + age * 0.03 : age < 18 ? 0.92 : 1;
        const hs = (a.lk?.height || 168) / 170 * ageS;
        const walking = ps.moving;
        const duty = ps.act === 'work' || ps.act === 'build', school = !!a.sc && age >= 7 && age < 19 && (ps.act === 'study' || walking);
        const spec = t.anns.spec(id, `${townEra}|${townSea}|${duty ? 1 : 0}${school ? 1 : 0}${townRain ? 1 : 0}|${age < 17 ? Math.floor(age) : 'a' + Math.floor(age / 4)}|${a.jk || ''}`, () => dress(id, a, age, townEra, townSea, duty, school, townRain));
        const play = ps.act === 'play' && !walking && age < 13;
        const lift = walking ? Math.abs(Math.sin(time * 8.5 + id * 1.7)) * 0.025 : play ? Math.abs(Math.sin(time * 6 + id)) * 0.22 : 0;
        q.setFromAxisAngle(up, (ps.heading || 0) + t.W.rot(ip.x, ip.z));
        sc.set(hs, hs, hs);
        p.set(wx, t.hAt(ip.x, ip.z) + 0.55 + lift, wz);
        tmpM.compose(p, q, sc);
        t.anns.add(tmpM, spec, { walk: walking, run: walking && ps.act === 'exercise', t: time, id, age, talk: !walking && (ps.act === 'talk' || ps.act === 'date' || ps.act === 'family'), work: !walking && ps.act === 'build', play });
        t.ids[n] = id;
        n++;
        // 이름표
        if (dist < 1.6) {
          const wp = p.clone().setY(3.3).applyMatrix4(t.g.matrix);
          const emoji = this.meta.acts[ps.act]?.emoji || '';
          const named = selected || dist < 0.45;
          labels.push({ key: 'ann' + id, pos: wp, cls: 'ann' + (selected ? ' sel' : '') + (named ? '' : ' mini'), html: named ? `<span class="e">${emoji}</span>${a.n}` : `<span class="e">${emoji}</span>`, pri: selected ? 3 : 2, annId: id, d: camPos.distanceTo(wp) });
          const line = (ps.act === 'talk' || ps.act === 'date' || ps.act === 'family' || ps.act === 'play') && talkLine.get(Math.min(id, ps.target || id));
          if (line && dist < 0.9 && bubbles < (PHONE ? 4 : 6) && id < (ps.target || Infinity)) {
            bubbles++;
            const bp = p.clone().setY(4.6).applyMatrix4(t.g.matrix);
            const short = line.length > 70 ? line.slice(0, 68) + '…' : line;
            labels.push({ key: 'bub' + id, pos: bp, cls: 'bubble', html: short.replace(/[<>&]/g, ''), pri: 4, d: camPos.distanceTo(bp) });
          }
        }
      }
      t.anns.end();
      // 차와 버스
      t.veh = t.veh || new TownVehicles(t.g);
      const buses = [];
      for (const [bid, b] of state.buses) if (b.sid === t.s.id && b.on) { const bp = state.interp(b); buses.push({ id: bid, x: bp.x, z: bp.z, h: bp.h ?? b.h, co: t.s.bus?.co }); if (dist < 1.2 && b.no) { const [bx2, bz2] = t.W.P(bp.x, bp.z); const wp = new THREE.Vector3(bx2, t.hAt(bp.x, bp.z) + 4.5, bz2).applyMatrix4(t.g.matrix); labels.push({ key: 'bus' + bid, pos: wp, cls: 'ann mini', html: `🚌 ${b.no}호 · ${b.riders}명`, pri: 2, d: camPos.distanceTo(wp) }); } }
      t.veh.update(driving, parked, buses, t.hAt, dist < 6, t.W);
      // 동물·새·곤충 (fauna.js): 가까울 때만
      if (t.nature && dist < 6) {
        t.fauna = t.fauna || new Fauna(t.g, t);
        let devR = 0;
        for (const b of t.lastBlds || []) if (b.type !== 'farm') devR = Math.max(devR, Math.hypot(b.x, b.z));
        t.fauna.spawn({ blds: t.lastBlds || [], era: townEra, biome: t.s.site?.biome, lat: t.s.lat, lon: t.s.lon, T: t.terrain, devR, season: townSea, coast: !!t.s.site?.coast, kind: ty => this.meta.buildings[ty]?.kind, wildR: t.s.nature?.wildR, herd: t.s.nature?.herd });
        t.fauna.update(time, { night: this.night || 0, rain: WX[t.s.weather?.k]?.rain || 0, P: t.W.P, rot: t.W.rot, hAt: t.hAt, near: dist < 4, close: dist < 0.7 });
      } else if (t.fauna) t.fauna.update(time, { near: false });
      // 신호등 불빛 (빨강 → 초록 → 노랑, 공사 마지막 시험 운영은 노란불 깜빡)
      if (t.roadProps?.lamps?.length && dist < 6) {
        const blinkOn = Math.floor(time * 2) % 2 === 0;
        for (const L of t.roadProps.lamps) {
          const ph = L.done ? signalPhase(L.off, L.axis, nowMin) : L.blink && blinkOn ? 'y' : null;
          for (const c of ['r', 'y', 'g']) L.mats[c].emissiveIntensity = ph === c ? 2.4 : 0.04;
        }
      }
      t.dots.geometry.setDrawRange(0, dn);
      t.dots.geometry.attributes.position.needsUpdate = true;
      t.dots.geometry.attributes.color.needsUpdate = true;
      t.dots.visible = showDots;
    }
    this.viewSids = near.sort((a, b) => a[0] - b[0]).slice(0, 10).map(x => x[1]);
    return labels;
  }

  /** 앤의 지구 좌표 (카메라 추적용) */
  /** 버스의 지구 좌표 (카메라로 따라가기) */
  busLL(state, id) {
    const b = state.buses.get(id);
    const s = b && state.settlements.get(b.sid);
    if (!s) return null;
    const ip = state.interp(b), t = this.towns.get(b.sid), wp = t ? t.W.P(ip.x, ip.z) : [ip.x, ip.z], ll = localToLL(s, wp[0], wp[1]);
    return { lat: ll.lat, lon: ll.lon, h: (t ? t.base - R + t.hAt(ip.x, ip.z) / 1000 : 0) + 0.0015 };
  }

  annLL(state, id) {
    const ps = state.pos.get(id);
    if (!ps) return null;
    const s = state.settlements.get(ps.sid);
    if (!s) return null;
    const ip = state.interp(ps);
    const t = this.towns.get(ps.sid);
    const wp = t ? t.W.P(ip.x, ip.z) : [ip.x, ip.z];
    const ll = localToLL(s, wp[0], wp[1]);
    return { lat: ll.lat, lon: ll.lon, h: (t ? t.base - R + t.hAt(ip.x, ip.z) / 1000 : 0) + 0.0012 };
  }

  pick(raycaster) {
    // 앤 우선, 그 다음 건물
    let best = null;
    for (const t of this.towns.values()) {
      if (!t.g.visible || !t.anns) continue;
      if (!t.anns.m?.pick?.count) continue;
      const hits = raycaster.intersectObject(t.anns.m.pick, false);
      if (hits.length && hits[0].instanceId != null) {
        const h = hits[0];
        if (!best || h.distance < best.distance) best = { distance: h.distance, annId: t.ids[h.instanceId] };
      }
    }
    if (best) return best;
    for (const t of this.towns.values()) {
      if (!t.g.visible) continue;
      const hits = raycaster.intersectObject(t.buildings, true);
      if (hits.length) {
        const h = hits[0];
        let o = h.object; while (o && o.userData.bid == null) o = o.parent;
        if (o && (!best || h.distance < best.distance)) best = { distance: h.distance, bid: o.userData.bid };
      }
    }
    return best;
  }

  /** 자연 누르기: 짐승(화면에서 가까운 것) · 나무 · 물. { kind, sp, sid } */
  pickAnimal(camera, x, y, w, h, maxPx = 22) {
    let best = null, bd = maxPx;
    const v = new THREE.Vector3();
    for (const t of this.towns.values()) {
      if (!t.g.visible || !t.fauna?.shown?.length) continue;
      for (const a of t.fauna.shown) {
        v.set(a.x, a.y, a.z).applyMatrix4(t.g.matrix).project(camera);
        if (v.z > 1) continue;
        const d = Math.hypot((v.x + 1) / 2 * w - x, (1 - v.y) / 2 * h - y);
        if (d < bd) { bd = d; best = { kind: 'animal', sp: a.sp, wild: a.wild, sid: t.s.id }; }
      }
    }
    return best;
  }
  pickNature(raycaster) {
    let best = null;
    for (const t of this.towns.values()) {
      if (!t.g.visible) continue;
      const objs = [];
      if (t.trees) for (const k in t.trees.crowns) if (t.trees.crowns[k].count && t.trees.crowns[k].visible) objs.push(t.trees.crowns[k]);
      if (t.riverMesh?.visible) objs.push(t.riverMesh);
      if (t.nature?.water?.visible) objs.push(t.nature.water);
      if (!objs.length) continue;
      const hits = raycaster.intersectObjects(objs, false);
      if (!hits.length) continue;
      const hit = hits[0], o = hit.object;
      if (best && hit.distance >= best.distance) continue;
      if (o.userData.tree) best = { distance: hit.distance, kind: 'tree', sp: o.userData.tree, sid: t.s.id };
      else best = { distance: hit.distance, kind: 'water', river: o === t.riverMesh, sid: t.s.id };
    }
    return best;
  }

  /** 화면의 한 점에서 가장 가까운 앤 (점으로 보일 때 클릭용) */
  nearestAnnOnScreen(state, camera, x, y, w, h, maxPx = 14) {
    let best = null, bd = maxPx;
    const v = new THREE.Vector3();
    for (const t of this.towns.values()) {
      if (!t.g.visible || !t.dots?.visible && !(t.anns?.m?.pick?.count)) continue;
      for (const [id, ps] of state.pos) {
        if (ps.sid !== t.s.id || ps.travel || ps.act === 'sleep') continue;
        const ip = state.interp(ps);
        const [wx, wz] = t.W.P(ip.x, ip.z);
        v.set(wx, t.hAt(ip.x, ip.z) + 1, wz).applyMatrix4(t.g.matrix).project(camera);
        if (v.z > 1) continue;
        const sx = (v.x + 1) / 2 * w, sy = (1 - v.y) / 2 * h;
        const d = Math.hypot(sx - x, sy - y);
        if (d < bd) { bd = d; best = id; }
      }
    }
    return best;
  }
}

const SHARED = new Set([...Object.values(G), ...Object.values(BGEO)]);
function disposeGroup(g) {
  g.traverse(o => {
    if (o.geometry && (o.userData.ownGeo || !SHARED.has(o.geometry))) o.geometry.dispose();
    if (o.isSprite) o.material.dispose();
    else if (o.material && o.material.transparent && o.material.color && !o.material.map && o.material.opacity === 0.85) o.material.dispose(); // 불꽃
  });
}
