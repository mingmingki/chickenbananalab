// 정착지 렌더링: 지면(도로·광장·밭), 건물(시대별 양식, 공사 중 비계, 밤의 창문 불빛), 앤들(사람 모형·점)
import * as THREE from 'three';
import { R, frameAt, llToVec, localToLL } from './geo.js';
import { glowTexture } from './space.js';
import { Terrain, TERRAIN_R } from '../shared/terrain.js';
import { makeBuilding, BGEO, yardPoly, yardKind, bRot, shapeOf } from './buildings.js';
import { paintRoads, snowCover, buildRoadProps, roadLampMats, signalPhase, workState } from './roads.js';
import { TownVehicles } from './vehicles.js';
import { buildRoadMeshes } from './roadmesh.js';
import { People, dress } from './people.js';
import { makeWarp } from './warp.js';
import { planTown, barePlan } from './townplan.js';
import { TreeSet, pickSpecies } from './flora.js';
import { bakeLand, landGrid, landH, landMaterial, waterMaterial, riverDist, landShared } from './townland.js';
import { GroundCover } from './grass.js';
import { Fauna } from './fauna.js';
import { treeColor, seasonOfMonth, WX } from './weather.js';
import { dateOf } from '../state.js';
import { PHONE } from '../device.js';

const CELL = 20, BLOCK = 5;
const GRID = 6;   // 마을 바닥의 높이를 재 두는 눈 (m)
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

const TOWN_NEAR = 27, TOWN_FAR = 48, MAX_LAND = PHONE ? 3 : 5;   // 이 거리(km) 안에 들면 땅을 만들고, 멀어지면 치운다 (한꺼번에 몇 마을까지)

/** 둥그스름한 둘레: 점과 점의 가운데를 지나는 곡선 */
function roundPath(g, pts) {
  const n = pts.length, mid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], m0 = mid(pts[n - 1], pts[0]);
  g.beginPath(); g.moveTo(...m0);
  pts.forEach((p, k) => g.quadraticCurveTo(p[0], p[1], ...mid(p, pts[(k + 1) % n])));
  g.closePath();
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
    this.detail?.setTowns([...state.settlements.values()].map(s => ({ id: s.id, lat: s.lat, lon: s.lon })));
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
    // 솟은 땅(relief.js) 위에 앉힌다 — 높이는 매 장면 맞춘다 (settle). 그물을 못 쓰는 기기에선 지구 다각형 면
    // (실제 구보다 최대 ~200m 낮다)을 재서 앉힌다
    let sea = R + 0.0008;
    if (!this.relief?.ok) { this.ray.set(up.clone().multiplyScalar(R + 5), up.clone().negate()); const hit = this.ray.intersectObject(this.earthMesh, false)[0]; if (hit) sea = hit.point.length() + 0.0008; }
    const base = sea + (this.relief?.liftAt(s.lat, s.lon, 0) || 0);
    const m = new THREE.Matrix4().makeBasis(east, up, south);
    m.multiply(new THREE.Matrix4().makeScale(0.001, 0.001, 0.001));
    m.setPosition(up.clone().multiplyScalar(base));
    g.matrix.copy(m);
    g.matrixWorldNeedsUpdate = true;
    this.root.add(g);
    const marker = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.markerTex, transparent: true, depthWrite: false, depthTest: true, blending: THREE.AdditiveBlending, sizeAttenuation: false }));
    marker.position.copy(up).multiplyScalar(R + 2);
    this.root.add(marker);
    const t = { s, g, marker, sea, base, center: up.clone().multiplyScalar(base), up, east, south, bver: 0, buildings: new THREE.Group(), bmap: new Map(), ground: null, anns: null, dots: null, ids: [], groundKey: '' };
    t.terrain = new Terrain(s.site);
    // 마을의 생김새(warp.js)와 그 위에 앉힌 길·집의 짜임(townplan.js). 짜임은 건물 소식이 오면 정한다 (rebuild)
    t.W = makeWarp(s.id); t.plan = barePlan(t.W);
    // 그린 자리의 땅 높이: 6m 눈마다 재어 두고 그 사이는 땅바닥 그림(ground)과 똑같은 세모로 잇는다 — 길·집·사람이 바닥에 잠기거나 뜨지 않게
    const lc = new Map(), hc = new Map();
    t.hL = (i, j) => {
      const k = i * 100003 + j;
      let h = hc.get(k);
      if (h === undefined) { const [x, z] = t.W.inv(i * GRID, j * GRID); h = Math.max(0, t.terrain.height(x, z), landH(t.terrain, lc, x, z)); if (hc.size > 90000) hc.clear(); hc.set(k, h); }
      return h;
    };
    t.hF = (x, z) => {
      const fi = x / GRID, fj = z / GRID, i = Math.floor(fi), j = Math.floor(fj), u = fi - i, v = fj - j, a = t.hL(i + 1, j), b = t.hL(i, j + 1);
      if (u + v <= 1) { const o = t.hL(i, j); return o + (a - o) * u + (b - o) * v; }
      const c = t.hL(i + 1, j + 1); return c + (b - c) * (1 - u) + (a - c) * (1 - v);
    };
    t.wet = (x, z) => { const [a, b] = t.W.inv(x, z), p = t.terrain.sample(a, b); return !!p.water || p.h < 0.6 || riverDist(s.site, a, b) < 5; };
    g.add(t.buildings);
    return t;
  }

  /** 땅이 솟거나 가라앉으면(과장 배율·새 지형 그림) 마을도 같이 오르내린다 */
  settle(t, dist) {
    const lift = this.relief ? this.relief.liftAt(t.s.lat, t.s.lon, dist) : 0, base = t.sea + lift;
    if (Math.abs(base - t.base) < 2e-6) return;
    t.base = base;
    t.center.copy(t.up).multiplyScalar(base);
    t.g.matrix.setPosition(t.center); t.g.matrixWorldNeedsUpdate = true;
    t.marker.position.copy(t.up).multiplyScalar(base + 2);
  }

  /** 자연: 산과 언덕(지형), 물(바다·강·호수), 숲. 가까워졌을 때 만든다. 화면이 멈칫하지 않게 여러 장면에 나눠서 (yield) */
  *natureJob(t) {
    const T = t.terrain, TR = TERRAIN_R, site = t.s.site;
    t.snowU ||= { value: t.s.snow || 0 }; t.detailTex = detailTex();
    const map = bakeLand(this.renderer, site);
    t.landMap = map;
    yield;
    const geo = yield* landGrid(T, t.W);
    const land = new THREE.Mesh(geo, landMaterial(this.groundTex, this.earthU, map, t));
    land.renderOrder = -1; land.userData.terrain = true;
    let water = null;
    if (site?.coast || site?.lake) {
      water = new THREE.Mesh(new THREE.CircleGeometry(TR * 0.955, 96).rotateX(-Math.PI / 2), waterMaterial(this.groundTex, this.earthU, map, t));
      water.position.y = -0.3;
      t.g.add(water);
    }
    t.g.add(land);
    t.nature = { land, water };
    yield;
    // 나무: 마을에서 가까운 숲은 촘촘히, 먼 숲은 조금 성기게 큰 나무로 (숲 바닥 무늬가 빈틈을 메운다), 들판엔 드문드문
    const trees = [], max = PHONE ? 9000 : 20000, B = site?.biome;
    const rings = PHONE ? [[0, 900, 17, 1], [900, 2000, 27, 1.15], [2000, 3650, 45, 1.5]] : [[0, 1100, 14, 1], [1100, 2300, 21, 1.1], [2300, 3650, 33, 1.4]];
    for (const [r0, r1, SP, big] of rings) {
      for (let x = -r1; x < r1; x += SP) {
        for (let z = -r1; z < r1; z += SP) {
          const hh = (Math.sin(x * 12.9898 + z * 78.233) * 43758.5453) % 1, a1 = Math.abs(hh), a2 = Math.abs((hh * 7.31) % 1);
          const px = x + (a1 - 0.5) * SP * 1.1, pz = z + (a2 - 0.5) * SP * 1.1, rr = px * px + pz * pz;
          if (rr > r1 * r1 || rr < r0 * r0) continue;
          const p = T.sample(px, pz);
          if (p.water || p.h < 1.2) continue;
          const f = T.forest(px, pz, p.h), a3 = Math.abs((hh * 13.37 + a2 * 3.1) % 1);
          // 숲 가장자리는 성기게 흩어지고, 들판의 나무는 몇 그루씩 모여 선다
          const grove = Math.sin(px * 0.021 + pz * 0.013) + Math.sin(pz * 0.027 - px * 0.009) > 1.25 ? 0.16 : 0.012;
          if (a3 > Math.min(0.96, Math.max(0, f - 0.12) * 1.75) + grove * (B === 'desert' ? 0.3 : 1)) continue;
          if (riverDist(site, px, pz) < 7) continue;
          const kind = f > 0.5 && p.h > 120 ? 1 : 0;
          const [wx, wz] = t.W.P(px, pz);
          trees.push([wx, p.h, wz, (0.62 + a2 * 0.62) * big, kind, pickSpecies(B, kind, Math.abs((hh * 29.7 + a1 * 1.7) % 1), t.s.lat)]);
        }
        if (trees.length > max) break;
        yield;
      }
    }
    t.treeList = trees;
    t.trees = new TreeSet(t.g, trees.length + 700);   // 나무 종류별 (flora.js)
    this.refreshTrees(t);
  }
  /** 멀어진 마을의 땅·숲을 치운다 (그림 두 장이 커서 몇 마을만 들고 있는다) */
  dropNature(t) {
    t.job = null;
    const drop = o => { if (!o) return; t.g.remove(o); o.geometry.dispose(); o.material.dispose(); };
    if (t.nature) { drop(t.nature.land); drop(t.nature.water); t.nature = null; }
    t.landMap?.dispose(); t.landMap = null;
    t.trees?.dispose(); t.trees = null; t.treeList = null; t.treeShade = null;
    t.cover?.dispose(); t.cover = null;
    t.fauna?.dispose(); t.fauna = null;
    t.seasonKey = null;
  }
  /** 이 마을의 땅을 만들거나(가까움) 치운다(멀어짐). 한 장면에 몇 ms 만 쓴다 */
  tendNature(near) {
    near.sort((a, b) => a[0] - b[0]);
    near.forEach(([d, t], i) => {
      const has = t.nature || t.job;
      if (!has && d < TOWN_NEAR && i < MAX_LAND) t.job = this.natureJob(t);
      else if (has && (d > TOWN_FAR || i >= MAX_LAND + 1)) this.dropNature(t);
    });
    const t0 = performance.now(), budget = PHONE ? 6 : 8;
    for (const [, t] of near) if (t.job) { while (performance.now() - t0 < budget) if (t.job.next().done) { t.job = null; break; } if (performance.now() - t0 >= budget) break; }
  }
  /** 발밑의 풀·들꽃·돌 */
  tendCover(t, rig, dist, time) {
    if (!t.nature || dist > 6) { if (t.cover) t.cover.update(0, 0, 1e9, time, { look: { density: 0 } }); return; }
    const p = this._cv ||= new THREE.Vector3(), inv = this._ci ||= new THREE.Matrix4();
    p.copy(rig.focus || t.center).applyMatrix4(inv.copy(t.g.matrix).invert());
    t.trees?.look(p.x, p.z, rig.alt * 1000);
    // 보는 자리까지의 거리로 정한다 (마을 한복판에서 멀리 떨어진 들판에 내려가도 풀이 난다)
    const eye = rig.cam.position.distanceTo(rig.focus || t.center) * 1000;
    if (eye > 330 || Math.hypot(p.x, p.z) > 3600) { if (t.cover) t.cover.update(0, 0, 1e9, time, { look: { density: 0 } }); return; }
    t.cover ||= new GroundCover(t.g);
    const sea = this.seasonOf(t), B = t.s.site?.biome, cold = sea.season === '겨울';
    const G = B === 'desert' ? [0.36, 0.30, 0.13] : B === 'tropical' ? [0.10, 0.20, 0.035] : { 봄: [0.15, 0.235, 0.05], 여름: [0.12, 0.20, 0.042], 가을: [0.27, 0.225, 0.085], 겨울: [0.27, 0.225, 0.12] }[sea.season];
    const look = { grass: (this._gc ||= new THREE.Color()).setRGB(...G), density: (B === 'desert' ? 0.16 : cold ? 0.42 : 0.82) * (1 - Math.min(0.9, sea.snow)), bloom: B === 'desert' ? 0 : sea.season === '봄' ? 0.30 : sea.season === '여름' ? 0.18 : 0, snow: Math.min(1, sea.snow) };
    t.cover.update(p.x, p.z, eye, time, {
      key: `${sea.season}|${Math.round(sea.snow * 8)}|${t.bver}`, look,
      clear: (wx, wz) => {
        if (t.mask && Math.abs(wx) < t.groundR && Math.abs(wz) < t.groundR) { const S = t.maskS, i = (wx + t.groundR) / (2 * t.groundR) * S | 0, j = (wz + t.groundR) / (2 * t.groundR) * S | 0; if (t.mask[(j * S + i) * 4 + 3] > 60) return null; }
        const [x, z] = t.W.inv(wx, wz);
        if (riverDist(t.s.site, x, z) < 9) return null;
        const h = t.terrain.height(x, z);
        return h < (t.s.site?.coast || t.s.site?.lake ? 0.9 : 0.3) ? null : { h: t.hF(wx, wz) };
      },
    });
  }

  /** 건물과 길이 들어선 자리의 나무는 베어지고, 마을 안엔 몇 그루만 남는다. 빈터·뒤꼍·광장의 나무는 마을 짜임이 정한다 */
  refreshTrees(t) {
    if (!t.treeList) return;
    const sea = this.seasonOf(t), pl = t.plan, B = t.s.site?.biome, core = t.lastBlds?.length ? pl.reachR + 18 : 45, keep = [];
    for (const tr of t.treeList) {
      const [x, , z] = tr, r = Math.hypot(x, z);
      if (r < core && hash(Math.round(x * 7 + z * 13) & 0xffff) < 0.6 * (1 - r / core * 0.7)) continue;
      if (r < core + 900 && (pl.onWay(x, z, 2.4) || pl.onLot(x, z, 3))) continue;
      keep.push(tr);
    }
    for (const [x, z, k, r] of pl.trees) keep.push([x, t.hF(x, z), z, k, 0, pickSpecies(B, 0, r, t.s.lat)]);
    if (pl.plaza?.tree && B !== 'desert') { const [x, z] = pl.plaza.tree; keep.push([x, t.hF(x, z) + 0.2, z, 1.75, 0, B === 'tropical' ? pickSpecies(B, 0, 0.5, t.s.lat) : 'broad']); }   // 정자나무
    t.treeShade = t.trees.fill(keep, sea, B);
  }

  /** 이 정착지의 지금 계절·달·쌓인 눈 */
  seasonOf(t) {
    const d = dateOf(this.now || 0);
    return { season: t.s.weather?.season || seasonOfMonth(d.month, t.s.lat), month: t.s.lat < 0 ? ((d.month + 5) % 12) + 1 : d.month, snow: t.s.snow || 0, temp: t.s.weather?.temp ?? 12 };
  }
  /** 지형에 눈을 덮거나 걷어낸다 (땅 재질이 이 값으로 그린다) */
  applySnow(t) { if (t.snowU) t.snowU.value = t.s.snow || 0; }

  /** 정착지 하나의 건물/지면 다시 만들기 */
  rebuild(state, sid) {
    const t = this.towns.get(sid);
    if (!t) return;
    const s = t.s;
    const era = state.countries.get(s.country)?.era ?? 0;
    const blds = [...state.buildings.values()].filter(b => b.sid === sid);
    const works = blds.filter(b => b.infra && !b.done), real = blds.filter(b => !b.infra), roads = this.roadsOf(s, real);
    // 마을 짜임: 길과 집이 바뀌면 다시 앉힌다
    const pk = era + JSON.stringify(roads) + works.map(w => (w.segs || []).join(' ')).join() + '|' + real.map(b => `${b.id},${b.type},${b.x},${b.z},${b.w},${b.d}`).join(';');
    if (pk !== t.planKey) { t.planKey = pk; t.plan = planTown({ id: s.id, W: t.W, roads, blds: real, works, era, water: t.wet, high: t.hF }); t.treesKey = null; }
    const plan = t.plan;
    plan.works = works.map(w => ({ w, ws: workState(w) })).filter(o => o.ws);
    t.lastBlds = real;
    t.vis = real.map(b => { const p = plan.place.get(b.id); return { ...b, x: p.x, z: p.z, w: p.w, d: p.d, rot: p.rot }; });
    // 지면: 도로·광장·밭을 지형 위에 덮는 얇은 막 (지형의 높낮이를 따른다)
    const rg = Math.ceil((plan.reachR + 50) / 60) * 60;
    if (!t.ground || t.groundR !== rg) {
      if (t.ground) { t.g.remove(t.ground); t.ground.geometry.dispose(); t.ground.material.map.dispose(); }
      const canvas = document.createElement('canvas'); canvas.width = canvas.height = rg > 300 && !PHONE ? 2048 : 1024;
      const tex = new THREE.CanvasTexture(canvas); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
      const ground = new THREE.Mesh(this.sheet(t, rg, 0.45), withDetail(new THREE.MeshStandardMaterial({ map: tex, roughness: 1, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2 })));
      ground.renderOrder = 1;
      t.g.add(ground);
      t.ground = ground; t.groundR = rg; t.canvas = canvas; t.groundTex = tex;
    }
    // 마을에서 멀리 떨어진 밭: 작은 그림 한 장씩
    const lone = plan.farms.filter(f => f.lone);
    for (const f of t.fields || []) { t.g.remove(f); f.geometry.dispose(); f.material.map.dispose(); f.material.dispose(); }
    t.fields = lone.map(f => {
      const r = Math.ceil((Math.max(f.w, f.d) * 0.75 + 8) / GRID) * GRID, ci = Math.round(f.x / GRID), cj = Math.round(f.z / GRID), S = PHONE ? 128 : 256, cv = document.createElement('canvas'); cv.width = cv.height = S;
      this.paintFarm(cv.getContext('2d'), t, f, S / (2 * r), v => (v - ci * GRID + r) / (2 * r) * S, v => (v - cj * GRID + r) / (2 * r) * S);
      const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
      const m = new THREE.Mesh(this.sheet(t, r, 0.45, ci, cj), withDetail(new THREE.MeshStandardMaterial({ map: tex, roughness: 1, transparent: true, depthWrite: false })));
      m.renderOrder = 1; t.g.add(m); return m;
    });
    if (t.treesKey !== pk) { t.treesKey = pk; this.refreshTrees(t); }
    this.paintGround(t, t.vis, era);
    // 도로 소품 (가로등·가로수·신호등·공사 고깔)
    const roadKey = pk + works.map(w => w.id + ':' + Math.round((w.p || 0) * 20) + ':' + (w.stage ?? '')).join(',') + '|' + (t.trafficKey || '');
    if (roadKey !== t.roadKey) {
      t.roadKey = roadKey;
      if (t.roadProps) { t.g.remove(t.roadProps.grp); t.roadProps.grp.traverse(o => o.dispose?.()); }
      t.roadProps = buildRoadProps(plan, works, t.hF, { signals: s.signals, stops: s.bus?.stops, era });
      t.g.add(t.roadProps.grp);
      // 입체 노면·보도 (가까이서도 또렷하게)
      if (t.roadMesh) { t.g.remove(t.roadMesh.grp); t.roadMesh.grp.traverse(o => { if (o.isMesh) { o.geometry.dispose(); o.material.dispose(); } }); }
      t.roadMesh = buildRoadMeshes(plan, t.hF, { signals: s.signals, era });
      t.roadMesh.snow.value = snowCover(s.snow || 0);
      t.g.add(t.roadMesh.grp);
      this.colorRoadTrees(t);
    }
    // 건물
    const sea = this.seasonOf(t);
    const snowB = Math.round(Math.min(1, sea.snow) * 4) / 4, cold = sea.season === '겨울' || sea.temp < 6;
    const keep = new Set();
    for (const b of t.vis) {
      keep.add(b.id);
      const key = `${b.type}|${b.done}|${Math.round((b.p || 0) * 40)}|${b.h}|${b.fire ? 1 : 0}${b.burnt ? 1 : 0}${b.stalled ? 1 : 0}${(b.crew || 0) > 0 ? 1 : 0}|${snowB}|${cold ? 1 : 0}|${era}|${b.demo != null ? Math.round(b.demo * 20) : ''}|${b.x.toFixed(1)},${b.z.toFixed(1)},${b.rot.toFixed(2)}`;
      const old = t.bmap.get(b.id);
      if (old && old.userData.key === key) continue;
      if (old) { t.buildings.remove(old); disposeGroup(old); }
      const def = this.meta.buildings[b.type] || { roof: 'flat', color: '#999', kind: 'work' };
      const m = makeBuilding(this.bctx, b, def, { era, snow: snowB, hAt: t.hF, cold });
      m.userData.key = key;
      t.buildings.add(m);
      t.bmap.set(b.id, m);
    }
    t.snowB = snowB; t.cold = cold;
    for (const [id, m] of t.bmap) if (!keep.has(id)) { t.buildings.remove(m); disposeGroup(m); t.bmap.delete(id); }
    this.plantShrubs(t, t.vis, era);
    t.bver++;
  }

  /** 마을 바닥에 덮는 얇은 막 (높이를 재 둔 눈에 꼭 맞춘다). 큰 도시는 눈을 건너뛰며 성기게. ci, cj: 한가운데의 눈 */
  sheet(t, rg, lift, ci = 0, cj = 0) {
    const n = Math.round(rg / GRID), step = Math.max(1, Math.ceil(n / 80)), m = Math.ceil(n / step), r = m * step * GRID;
    const geo = new THREE.PlaneGeometry(2 * r, 2 * r, 2 * m, 2 * m).rotateX(-Math.PI / 2), pa = geo.attributes.position, uv = geo.attributes.uv;
    for (let j = 0, k = 0; j <= 2 * m; j++) for (let i = 0; i <= 2 * m; i++, k++) {
      const x = (i - m) * step, z = (j - m) * step;
      pa.setXYZ(k, (x + ci) * GRID, t.hL(x + ci, z + cj) + lift, (z + cj) * GRID); uv.setXY(k, 0.5 + x * GRID / (2 * rg), 0.5 - z * GRID / (2 * rg));
    }
    geo.computeVertexNormals();
    return geo;
  }

  /** 집 앞 관목과 꽃 (산업 시대부터: 화단·생울타리), 옛 마을은 마당가 덤불 */
  plantShrubs(t, blds, era) {
    if (t.shrubs) { t.g.remove(t.shrubs); t.shrubs.dispose(); t.shrubs = null; }
    const list = [], onRoad = (x, z) => t.plan.onWay(x, z, 0.6);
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
      m.compose(p.set(x, t.hF(x, z) + 0.45, z), q, sc);
      im.setMatrixAt(i, m);
      if (flower) col.set(flower);
      else { col.setHSL(0.25 + r * 0.08, 0.45, 0.22 + r * 0.1); if (autumn && r > 0.6) col.setHSL(0.08 + r * 0.04, 0.6, 0.35); if (winter) col.lerp(new THREE.Color('#5a6a50'), 0.4); }
      if (sea.snow > 0.2) col.lerp(new THREE.Color('#f4f7fa'), Math.min(0.7, sea.snow * 0.6));
      im.setColorAt(i, col);
    });
    im.frustumCulled = false;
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
    const mesh = new THREE.Mesh(this.sheet(t, rg, 0.68), new THREE.MeshBasicMaterial({ color: 0x141c2a, alphaMap: tex, transparent: true, opacity: 0, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4 }));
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
      for (const b of t.vis || []) {
        if (b.type === 'farm' || b.type === 'campfire' || !b.done) continue;
        const rot = bRot(b), cs = Math.cos(rot), sn = Math.sin(rot);
        g.beginPath();
        [[-1, -1], [1, -1], [1, 1], [-1, 1]].forEach(([lx, lz], i) => { const ax = lx * (b.w / 2 + grow), az = lz * (b.d / 2 + grow); const x = b.x + ax * cs + az * sn, z = b.z - ax * sn + az * cs; i ? g.lineTo(px(x), px(z)) : g.moveTo(px(x), px(z)); });
        g.closePath(); g.fill();
      }
    }
    g.fillStyle = '#fff';
    for (const b of t.vis || []) {
      if (b.type === 'farm' || b.type === 'campfire') continue;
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

  /** 땅바닥 그림: 광장·마당·밭·길섶. blds: 그린 자리의 건물들 */
  paintGround(t, blds, era) {
    const c = t.canvas, g = c.getContext('2d'), S = c.width, rg = t.groundR, plan = t.plan;
    const px = v => (v + rg) / (2 * rg) * S, sc = S / (2 * rg);
    g.clearRect(0, 0, S, S);
    const snow = t.s.snow || 0, sea = this.seasonOf(t);
    const path = pts => { g.beginPath(); pts.forEach(([x, z], k) => (k ? g.lineTo(x, z) : g.moveTo(x, z))); g.closePath(); };
    const round = pts => roundPath(g, pts.map(p => [px(p[0]), px(p[1])]));
    // 광장: 농경 시대부터. 원시 시대엔 모닥불 둘레만 밟혀 흙이 드러난다
    const pz = plan.plaza;
    if (pz?.r) {
      g.fillStyle = '#937f5d';
      for (const [r, a] of [[4.5, 0.22], [2.2, 0.4], [0, 1]]) { g.globalAlpha = a; round(pz.pts.map(([an, q]) => [pz.x + Math.cos(an) * (q + r), pz.z + Math.sin(an) * (q + r)])); g.fill(); }
      g.globalAlpha = 1;
    }
    for (const b of blds) if (b.type === 'campfire' && b.done && !pz?.r) {
      const gr = g.createRadialGradient(px(b.x), px(b.z), 0, px(b.x), px(b.z), 11 * sc);
      gr.addColorStop(0, 'rgba(120,96,64,0.75)'); gr.addColorStop(1, 'rgba(120,96,64,0)');
      g.fillStyle = gr; g.beginPath(); g.arc(px(b.x), px(b.z), 11 * sc, 0, 6.28); g.fill();
    }
    for (const f of plan.farms) if (!f.lone) this.paintFarm(g, t, f, sc, px, px);
    // 건물 좌표 기준 점 (x, z) → 화면, 건물이 틀어 앉은 만큼 돌려서
    const toPx = (b, rot) => ([x, z]) => { const c = Math.cos(rot), sn = Math.sin(rot); return [px(b.x + x * c + z * sn), px(b.z - x * sn + z * c)]; };
    for (const b of blds) {
      if (b.type === 'farm' || b.type === 'campfire') continue;
      const at = toPx(b, b.rot);
      if (yardKind(b)) {
        // 옛 집 마당: 들쭉날쭉한 마당 + 한쪽에 텃밭 (담장은 3D로 세운다)
        const pts = yardPoly(b).map(at);
        g.fillStyle = snow > 0.3 ? '#cfd4db' : era >= 4 ? '#b9b0a0' : '#b8a27c'; path(pts); g.fill();
        if (hash(b.id * 23) < 0.6 && snow < 0.3) {
          const side = hash(b.id * 29) < 0.5 ? -1 : 1;
          const gx = side * (b.w / 2 + 2.6), patch = [[gx - 1.8, -3], [gx + 1.8, -3], [gx + 1.8, 3], [gx - 1.8, 3]].map(at);
          g.fillStyle = sea.season === '겨울' ? '#7d6c52' : '#506b2e'; path(patch); g.fill();
          g.strokeStyle = 'rgba(60,40,20,0.4)'; g.lineWidth = 1; path(patch); g.stroke();
        }
      } else {
        // 모서리가 둥근 바닥 + 근대의 집·공공건물은 둘레에 풀밭(조경)
        const m = 2.4, w = b.w + 2 * m, d = b.d + 2 * m, r = Math.min(w, d) * ((b.w + b.d) > 40 ? 0.08 : 0.24), kind = this.meta.buildings[b.type]?.kind;
        g.save(); g.translate(px(b.x), px(b.z)); g.rotate(-b.rot); g.scale(sc, sc);
        if ((kind === 'home' || kind === 'civic') && era >= 4 && snow < 0.3) { g.fillStyle = '#66793f'; g.beginPath(); g.roundRect(-w / 2 - 2.5, -d / 2 - 2.5, w + 5, d + 5, r + 2.5); g.fill(); }
        g.fillStyle = era >= 4 ? 'rgba(150,150,150,0.85)' : 'rgba(120,100,70,0.55)';
        g.beginPath(); g.roundRect(-w / 2, -d / 2, w, d, r); g.fill();
        g.restore();
      }
    }
    paintRoads(g, px, sc, plan, snow);
    const fade = g.createRadialGradient(S / 2, S / 2, S * 0.3, S / 2, S / 2, S / 2);
    fade.addColorStop(0, 'rgba(0,0,0,1)'); fade.addColorStop(0.75, 'rgba(0,0,0,0.75)'); fade.addColorStop(1, 'rgba(0,0,0,0)');
    g.globalCompositeOperation = 'destination-in'; g.fillStyle = fade; g.fillRect(0, 0, S, S);
    g.globalCompositeOperation = 'source-over';
    t.groundTex.needsUpdate = true;
    // 풀이 나면 안 되는 곳 (길·마당·밭): 작게 줄인 그림의 투명도로 안다
    const M = t.maskS = 256, mc = this.maskCv ||= Object.assign(document.createElement('canvas'), { width: M, height: M }), mg = mc.getContext('2d', { willReadFrequently: true });
    mg.clearRect(0, 0, M, M); mg.drawImage(c, 0, 0, M, M);
    t.mask = mg.getImageData(0, 0, M, M).data;
  }

  /** 밭 한 뙈기. px·pz: 그린 자리(m) → 그림 점 */
  paintFarm(g, t, { b, pts, x, z, w, d, rot }, sc, px, pz) {
    const cover = snowCover(t.s.snow || 0), sea = this.seasonOf(t), round = q => roundPath(g, q.map(p => [px(p[0]), pz(p[1])]));
    // 건물 바닥과 밭 (밭은 계절 따라: 봄 갈아엎은 흙, 여름 초록, 가을 누런 벼, 겨울 빈 밭)
    const fieldCol = { 봄: ['#7d6a4a', '#6f8040'], 여름: ['#54702f', '#6b7d3a'], 가을: ['#b39a50', '#a58c44'], 겨울: ['#83735a', '#766750'] }[sea.season] || ['#ab9a55', '#6f8040'];
    // 논: 벼농사 고장 (동아시아·동남아·남아시아) — 봄엔 물을 대고, 여름엔 푸르고, 가을엔 누렇다
    const rice = t.s.lon > 60 && t.s.lon < 150 && Math.abs(t.s.lat) < 42;
    const paddyCol = { 봄: '#6d858a', 여름: '#55752f', 가을: '#b7994a', 겨울: '#85765b' }[sea.season] || '#55752f';
    // 밭: 땅 생긴 대로 둥그스름한 둘레 안에, 밭이 놓인 방향으로 이랑과 논두렁을 긋는다
    const jit = (k, a) => (hash(b.id * 31 + k) - 0.5) * a, ww = w * 1.3, dd = d * 1.3, x0 = -ww / 2, z0 = -dd / 2;
    g.save(); round(pts); g.clip();
    g.translate(px(x), pz(z)); g.rotate(-rot); g.scale(sc, sc);
    if (rice && b.done) {
      g.fillStyle = paddyCol; g.fillRect(x0, z0, ww, dd);
      if (sea.season === '봄') { g.fillStyle = 'rgba(160,200,120,0.55)'; for (let k = 0; k < 140; k++) g.fillRect(x0 + hash(b.id + k * 13) * ww, z0 + hash(b.id * 3 + k * 7) * dd, 0.7, 0.7); }
      g.strokeStyle = '#6f6a45'; g.lineWidth = Math.max(1.1, 1.2 / sc);
      // 논배미: 세 칸 남짓으로 나뉘고, 논두렁은 땅을 따라 휜다
      const n = 2 + Math.floor(hash(b.id * 9) * 3);
      for (let k = 1; k < n; k++) { const zz = z0 + dd * (k / n) + jit(k + 20, 6); g.beginPath(); g.moveTo(x0, zz + jit(k + 50, 8)); g.bezierCurveTo(x0 + ww * 0.33, zz + jit(k + 30, 12), x0 + ww * 0.66, zz + jit(k + 40, 12), x0 + ww, zz + jit(k + 60, 8)); g.stroke(); }
      if (hash(b.id * 41) < 0.6) { const xx = jit(70, ww * 0.4), k = 1 + Math.floor(hash(b.id * 43) * (n - 1)); g.beginPath(); g.moveTo(xx, z0 + dd * (k - 1) / n); g.quadraticCurveTo(xx + jit(71, 6), z0 + dd * (k - 0.5) / n, xx + jit(72, 5), z0 + dd * k / n); g.stroke(); }
    } else {
      g.fillStyle = b.done ? fieldCol[hash(b.id) < 0.5 ? 0 : 1] : '#8a7350'; g.fillRect(x0, z0, ww, dd);
      // 이랑: 밭마다 방향이 다르고, 살짝 휜다
      g.strokeStyle = 'rgba(70,50,20,0.35)'; g.lineWidth = Math.max(0.8, 1 / sc);
      const L = Math.max(ww, dd) * 0.75, bend = jit(80, 14); g.rotate(jit(17, 1.2));
      for (let k = -L; k < L; k += 2.5) { g.beginPath(); g.moveTo(-L, k); g.quadraticCurveTo(0, k + bend, L, k); g.stroke(); }
    }
    g.restore();
    if (cover > 0.02) { g.fillStyle = `rgba(206,211,219,${cover})`; round(pts); g.fill(); }
    // 밭둑: 풀밭으로 번지는 흙 가장자리
    for (const [w2, a] of [[5, 0.10], [3.2, 0.18], [1.4, 0.5]]) { g.strokeStyle = `rgba(104,88,54,${a})`; g.lineWidth = Math.max(1.2, w2 * sc); round(pts); g.stroke(); }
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
    const near = [], around = [];
    landShared.day.value = 1 - this.night; landShared.time.value = time;
    for (const t of this.towns.values()) {
      const dist = camPos.distanceTo(t.center);
      if (dist < 2500) this.settle(t, dist);
      if (dist < 40) near.push([dist, t.s.id]);
      const facing = t.up.dot(p.copy(camPos).sub(t.center)) > -50;
      t.g.visible = dist < 900 && facing;
      // 멀어지면 마을 둘레 지형 조각은 지구 표면 속으로 녹아든다 (둥근 경계가 보이지 않게)
      if (t.nature) {
        const fade = Math.min(1, Math.max(0, (24 - dist) / 9));
        t.born = Math.min(1, (t.born || 0) + 0.05);            // 막 만든 땅은 스르르 나타난다
        for (const m of [t.nature.land, t.nature.water]) if (m) { m.material.opacity = fade * t.born; m.visible = fade > 0.01; }
        if (t.trees) t.trees.visible = fade > 0.3;
      } else t.born = 0;
      if (t.g.visible && dist < 80 || t.nature || t.job) around.push([dist, t]);
      if (t.g.visible && (!this.nearest || dist < this.nearest.dist)) this.nearest = { t, dist };
      // 계절·눈이 바뀌면 나무 색과 눈 덮인 땅·지붕을 다시
      if (t.g.visible && t.nature) {
        const sea = this.seasonOf(t);
        const sk = `${sea.season}|${sea.month}|${Math.round(sea.snow * 10)}`;
        if (sk !== t.seasonKey) {
          t.seasonKey = sk;
          this.refreshTrees(t); this.colorRoadTrees(t); this.applySnow(t);
          if (t.roadMesh) t.roadMesh.snow.value = snowCover(sea.snow || 0);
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
        const [wx, wz] = t.plan.P(ip.x, ip.z), wy = t.hF(wx, wz);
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
          dpos[dn * 3] = wx; dpos[dn * 3 + 1] = wy + 3.5; dpos[dn * 3 + 2] = wz;
          dcol[dn * 3] = col.r; dcol[dn * 3 + 1] = col.g; dcol[dn * 3 + 2] = col.b;
          dn++;
        }
        if (selected) {
          this.selMarker.visible = true;
          if (this.selMarker.parent !== t.g) t.g.add(this.selMarker);
          this.selMarker.position.set(wx, wy + 0.7, wz);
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
        q.setFromAxisAngle(up, t.plan.dir(ip.x, ip.z, ps.heading || 0));
        sc.set(hs, hs, hs);
        p.set(wx, wy + 0.55 + lift, wz);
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
      for (const [bid, b] of state.buses) if (b.sid === t.s.id && b.on) { const bp = state.interp(b); buses.push({ id: bid, x: bp.x, z: bp.z, h: bp.h ?? b.h, co: t.s.bus?.co }); if (dist < 1.2 && b.no) { const [bx2, bz2] = t.plan.P(bp.x, bp.z); const wp = new THREE.Vector3(bx2, t.hF(bx2, bz2) + 4.5, bz2).applyMatrix4(t.g.matrix); labels.push({ key: 'bus' + bid, pos: wp, cls: 'ann mini', html: `🚌 ${b.no}호 · ${b.riders}명`, pri: 2, d: camPos.distanceTo(wp) }); } }
      t.veh.update(driving, parked, buses, t.hF, dist < 6, t.plan);
      // 동물·새·곤충 (fauna.js): 가까울 때만
      if (t.nature && dist < 6) {
        t.fauna = t.fauna || new Fauna(t.g, t);
        let devR = 0;
        for (const b of t.lastBlds || []) if (b.type !== 'farm') devR = Math.max(devR, Math.hypot(b.x, b.z));
        t.fauna.spawn({ blds: t.lastBlds || [], era: townEra, biome: t.s.site?.biome, lat: t.s.lat, lon: t.s.lon, T: t.terrain, devR, season: townSea, coast: !!t.s.site?.coast, kind: ty => this.meta.buildings[ty]?.kind, wildR: t.s.nature?.wildR, herd: t.s.nature?.herd });
        t.fauna.update(time, { night: this.night || 0, rain: WX[t.s.weather?.k]?.rain || 0, P: t.plan.P, hF: t.hF, near: dist < 4, close: dist < 0.7 });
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
    this.tendNature(around);
    if (this.nearest) this.tendCover(this.nearest.t, rig, this.nearest.dist, time);
    this.viewSids = near.sort((a, b) => a[0] - b[0]).slice(0, 10).map(x => x[1]);
    return labels;
  }

  /** 앤의 지구 좌표 (카메라 추적용) */
  /** 버스의 지구 좌표 (카메라로 따라가기) */
  busLL(state, id) {
    const b = state.buses.get(id);
    const s = b && state.settlements.get(b.sid);
    if (!s) return null;
    const ip = state.interp(b), t = this.towns.get(b.sid), wp = t ? t.plan.P(ip.x, ip.z) : [ip.x, ip.z], ll = localToLL(s, wp[0], wp[1]);
    return { lat: ll.lat, lon: ll.lon, h: (t ? t.base - R + t.hF(wp[0], wp[1]) / 1000 : 0) + 0.0015 };
  }

  annLL(state, id) {
    const ps = state.pos.get(id);
    if (!ps) return null;
    const s = state.settlements.get(ps.sid);
    if (!s) return null;
    const ip = state.interp(ps);
    const t = this.towns.get(ps.sid);
    const wp = t ? t.plan.P(ip.x, ip.z) : [ip.x, ip.z];
    const ll = localToLL(s, wp[0], wp[1]);
    return { lat: ll.lat, lon: ll.lon, h: (t ? t.base - R + t.hF(wp[0], wp[1]) / 1000 : 0) + 0.0012 };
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
      if (t.trees) for (const o of t.trees.all) if (o.userData.tree && o.count && o.visible) objs.push(o);
      const L = t.nature?.land, Wt = t.nature?.water;
      if (Wt?.visible) objs.push(Wt);
      if (L?.visible) objs.push(L);
      if (!objs.length) continue;
      const hits = raycaster.intersectObjects(objs, false);
      if (!hits.length) continue;
      const hit = hits[0], o = hit.object;
      if (best && hit.distance >= best.distance) continue;
      if (o.userData.tree) best = { distance: hit.distance, kind: 'tree', sp: o.userData.tree, sid: t.s.id };
      else if (o === Wt) best = { distance: hit.distance, kind: 'water', river: false, sid: t.s.id };
      else if (hit.uv && riverDist(t.s.site, hit.uv.x, hit.uv.y) < 6) best = { distance: hit.distance, kind: 'water', river: true, sid: t.s.id };   // 땅의 uv = 휘기 전 자리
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
        const [wx, wz] = t.plan.P(ip.x, ip.z);
        v.set(wx, t.hF(wx, wz) + 1, wz).applyMatrix4(t.g.matrix).project(camera);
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
