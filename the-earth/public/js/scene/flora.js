// 나무 종류: 바늘잎나무(소나무·전나무), 넓은잎나무(참나무·느티나무), 자작나무, 미루나무, 야자수, 덤불.
// 기후(온대·열대·사막·눈)와 높이에 따라 섞어 심는다. 넓은잎나무는 계절 따라 연두·초록·단풍·앙상한 가지, 바늘잎은 사철 푸르다.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { treeColor } from './weather.js';
import { PHONE } from '../device.js';

const clean = g => { g.deleteAttribute('uv'); return g.index ? g.toNonIndexed() : g; };
const merge = gs => { const g = mergeGeometries(gs.map(clean)); g.computeVertexNormals(); return g; };
// 잎 덩어리: 공을 울퉁불퉁하게 (같은 자리의 꼭짓점은 같은 만큼 밀어서 틈이 없다)
const ico = (r, x, y, z, sx = 1, sy = 1, sz = 1, d = 1) => {
  const g = new THREE.IcosahedronGeometry(r, d), p = g.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const a = p.getX(i) / r, b = p.getY(i) / r, c = p.getZ(i) / r, h = Math.sin(Math.round(a * 50) * 12.9898 + Math.round(b * 50) * 78.233 + Math.round(c * 50) * 37.719 + x * 7 + y * 3) * 43758.5453;
    const k = 0.90 + 0.24 * (h - Math.floor(h));
    p.setXYZ(i, a * r * k, b * r * k, c * r * k);
  }
  return g.scale(sx, sy, sz).translate(x, y, z);
};

/** 종마다 [수관, 줄기] 기하 (밑동이 0) */
export function speciesGeo() {
  return {
    pine: [merge([new THREE.ConeGeometry(3.4, 4.2, 8).translate(0, 4.6, 0), new THREE.ConeGeometry(2.7, 3.6, 8).translate(0, 6.9, 0), new THREE.ConeGeometry(1.9, 3.2, 8).translate(0, 9, 0)]),
      new THREE.CylinderGeometry(0.32, 0.5, 4, 6).translate(0, 2, 0)],
    broad: [merge([ico(3.1, 0, 7.2, 0), ico(2.4, 1.7, 6.1, 0.8), ico(2.3, -1.5, 6.4, -0.9), ico(2.0, 0.3, 5.6, -1.6)]),
      new THREE.CylinderGeometry(0.38, 0.62, 5.6, 6).translate(0, 2.8, 0)],
    birch: [merge([ico(1.7, 0, 8.4, 0, 1, 2.1, 1), ico(1.2, 0.6, 6.6, 0.3, 1, 1.4, 1)]),
      new THREE.CylinderGeometry(0.2, 0.28, 8, 6).translate(0, 4, 0)],
    poplar: [ico(1.5, 0, 7.6, 0, 1, 3.2, 1),
      new THREE.CylinderGeometry(0.22, 0.34, 4, 6).translate(0, 2, 0)],
    palm: [merge(Array.from({ length: 7 }, (_, k) => {
      const a = k / 7 * Math.PI * 2;
      return new THREE.BoxGeometry(0.9, 0.12, 4.2).translate(0, 0, 2.1).rotateX(0.55).rotateY(a).translate(0, 9.2, 0);
    }).concat([ico(0.6, 0, 9.1, 0)])),
      new THREE.CylinderGeometry(0.26, 0.38, 9.3, 6).translate(0, 4.65, 0)],
    bush: [merge([ico(1.6, 0, 1.1, 0, 1.2, 0.8, 1.1), ico(1.1, 0.9, 0.9, 0.4)]), null],
  };
}
/** 멀리 있는 나무: 같은 실루엣을 아주 적은 면으로 (숲을 서너 배 빽빽하게 심을 수 있게) */
export function liteGeo() {
  const cone = (r, h, y) => new THREE.ConeGeometry(r, h, 5, 1, true).translate(0, y, 0);
  return {
    pine: merge([cone(3.4, 5.6, 4.9), cone(2.3, 5.0, 8.4)]),
    broad: merge([ico(3.7, 0, 6.8, 0, 1.05, 0.92, 1.05, 0), ico(2.5, 1.4, 5.5, 0.9, 1.1, 0.8, 1.1, 0)]),
    birch: ico(1.9, 0, 7.6, 0, 1, 2.0, 1, 0),
    poplar: ico(1.6, 0, 7.6, 0, 1, 3.1, 1, 0),
    palm: merge(Array.from({ length: 6 }, (_, k) => new THREE.PlaneGeometry(1.1, 4.2).rotateX(-Math.PI / 2).translate(0, 0, 2.1).rotateX(0.5).rotateY(k / 6 * Math.PI * 2).translate(0, 9.2, 0)).concat([new THREE.CylinderGeometry(0.2, 0.4, 9.2, 3, 1, true).translate(0, 4.6, 0)])),
    bush: ico(1.7, 0, 1.0, 0, 1.25, 0.8, 1.1, 0),
  };
}
export const TRUNK_COL = { pine: 0x5b4330, broad: 0x4f3b2a, birch: 0xe6e1d6, poplar: 0x6a5a48, palm: 0x8a7350 };
const EVERGREEN = new Set(['pine', 'palm']);

/** 이 자리에 설 나무 종류 */
export function pickSpecies(biome, kind, r, lat) {
  if (biome === 'tropical') return r < 0.38 ? 'palm' : r < 0.9 ? 'broad' : 'bush';
  if (biome === 'desert') return r < 0.25 ? 'palm' : r < 0.8 ? 'bush' : 'broad';
  if (biome === 'snow') return r < 0.75 ? 'pine' : 'birch';
  if (kind === 1) return r < 0.85 ? 'pine' : 'birch';      // 높은 산
  const north = Math.abs(lat) > 48;
  if (r < (north ? 0.42 : 0.3)) return 'pine';
  if (r < 0.74) return 'broad';
  if (r < (north ? 0.9 : 0.83)) return 'birch';
  if (r < 0.93) return 'poplar';
  return 'bush';
}

// 수관에 음영: 아래·안쪽은 어둡고 꼭대기는 밝게 (잎 사이로 볕이 드는 느낌)
function shadeCrown(g) {
  g.computeBoundingBox();
  const p = g.attributes.position, y0 = g.boundingBox.min.y, y1 = g.boundingBox.max.y, c = new Float32Array(p.count * 3);
  for (let i = 0; i < p.count; i++) { const v = 0.58 + 0.52 * Math.pow((p.getY(i) - y0) / Math.max(0.01, y1 - y0), 0.8); c[i * 3] = c[i * 3 + 1] = v; c[i * 3 + 2] = v * 0.94; }
  g.setAttribute('color', new THREE.BufferAttribute(c, 3));
  return g;
}
const NEAR = PHONE ? 380 : 620;       // 이 안쪽의 나무만 자세한 모양으로 (m)

/** 앤을 따라볼 때 카메라(uE)와 앤(uF) 사이에 선 나무는 밑동으로 움츠러들어 길을 터 준다 (마을 좌표, m) */
function giveWay(mat, sight) {
  mat.onBeforeCompile = sh => {
    Object.assign(sh.uniforms, sight);
    sh.vertexShader = 'uniform vec3 uE; uniform vec3 uF; uniform float uSee;\n' + sh.vertexShader.replace('#include <begin_vertex>', `#include <begin_vertex>
      #ifdef USE_INSTANCING
      if (uSee > 0.0) {
        vec3 tb = instanceMatrix[3].xyz, sd = uF - uE; float ts = length(instanceMatrix[1].xyz);
        float sk = clamp(dot(tb.xz - uE.xz, sd.xz) / max(dot(sd.xz, sd.xz), 0.01), 0.0, 1.0);
        vec3 on = uE + sd * sk; float rr = 3.6 * ts, low = 1.0 - smoothstep(10.5 * ts, 10.5 * ts + 3.0, on.y - tb.y);
        transformed *= 1.0 - uSee * low * (1.0 - smoothstep(rr + 0.3, rr + 2.2, distance(tb.xz, on.xz)));
      }
      #endif`);
  };
  mat.customProgramCacheKey = () => 'giveway';
  return mat;
}

export class TreeSet {
  constructor(g, n) {
    this.g = g; this.cap = n;
    this.geo = speciesGeo(); this.lite = liteGeo();
    this.sight = { uE: { value: new THREE.Vector3() }, uF: { value: new THREE.Vector3() }, uSee: { value: 0 } };
    this.crowns = {}; this.trunks = {}; this.far = {};
    const cm = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.9, flatShading: true, vertexColors: true });
    giveWay(cm, this.sight);
    const fm = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.95, flatShading: true, vertexColors: true, side: THREE.DoubleSide });
    const add = (geo, mat, cap, k) => { const m = new THREE.InstancedMesh(geo, mat, cap); if (k) m.userData.tree = k; m.frustumCulled = false; m.count = 0; g.add(m); return m; };
    const nc = Math.min(n, PHONE ? 1100 : 3000);
    for (const [k, [c, tr]] of Object.entries(this.geo)) {
      this.crowns[k] = add(shadeCrown(c), cm, nc, k);   // 누르기용 (나무 종류)
      this.far[k] = add(shadeCrown(this.lite[k]), fm, n, k);
      if (tr) this.trunks[k] = add(tr, giveWay(new THREE.MeshStandardMaterial({ color: TRUNK_COL[k], roughness: 1 }), this.sight), nc);
    }
    this.nc = nc; this.fx = this.fz = 0; this.items = [];
  }
  /** list: [[x, y, z, 크기, kind, 종]] (그린 자리) · sea: 계절 */
  fill(list, sea, biome) {
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), sc = new THREE.Vector3(), p = new THREE.Vector3(), col = new THREE.Color(), up = new THREE.Vector3(0, 1, 0);
    const shade = [], n = Math.min(list.length, this.cap);
    this.mats = new Float32Array(n * 16); this.cols = new Float32Array(n * 3); this.items = new Array(n);
    for (let i = 0; i < n; i++) {
      const [x, h, z, s, kind, sp] = list[i];
      const r = ((s * 7919.37) % 1 + 1) % 1;
      const ever = EVERGREEN.has(sp) || (sp === 'bush' && r > 0.5);
      const bare = sea.season === '겨울' && !ever && biome !== 'tropical';
      const k = ever ? 1 : 0, rr = ever ? r : r * 0.59;
      const hs = sp === 'bush' ? s * 0.9 : s * (kind ? 1.18 : 1);
      sc.set(s * (bare && sp !== 'bush' ? 0.72 : 1), hs, s * (bare && sp !== 'bush' ? 0.72 : 1));
      p.set(x, h - 0.3, z);
      q.setFromAxisAngle(up, r * 6.28);
      m.compose(p, q, sc); m.toArray(this.mats, i * 16);
      treeColor(col, sea.season, sea.month, sea.snow, k, rr, biome).toArray(this.cols, i * 3);
      this.items[i] = sp;
      if (x * x + z * z < 1.2e6) shade.push([x, z, sc.x * (sp === 'bush' ? 0.5 : sp === 'birch' || sp === 'poplar' ? 0.6 : 1), hs * (sp === 'bush' ? 0.25 : 1)]);
    }
    this.split(this.fx, this.fz, this.detail ?? true);
    return shade;
  }
  /** 보고 있는 자리 (fx, fz) 둘레의 나무는 자세하게, 나머지는 간단하게 나눠 담는다 */
  split(fx, fz, detail = true) {
    this.fx = fx; this.fz = fz; this.detail = detail;
    const cn = {}, cf = {}, M = this.mats, C = this.cols, R2 = NEAR * NEAR;
    for (const k in this.crowns) cn[k] = cf[k] = 0;
    if (!M) return;
    const put = (im, i, o) => { im.instanceMatrix.array.set(M.subarray(o * 16, o * 16 + 16), i * 16); im.instanceColor.array.set(C.subarray(o * 3, o * 3 + 3), i * 3); };
    for (const k in this.crowns) for (const im of [this.crowns[k], this.far[k]]) im.instanceColor ||= new THREE.InstancedBufferAttribute(new Float32Array(im.instanceMatrix.count * 3), 3);
    for (let o = 0; o < this.items.length; o++) {
      const k = this.items[o], dx = M[o * 16 + 12] - fx, dz = M[o * 16 + 14] - fz;
      if (detail && dx * dx + dz * dz < R2 && cn[k] < this.nc) { const i = cn[k]++; put(this.crowns[k], i, o); if (this.trunks[k]) this.trunks[k].instanceMatrix.array.set(M.subarray(o * 16, o * 16 + 16), i * 16); }
      else put(this.far[k], cf[k]++, o);
    }
    for (const k in this.crowns) for (const [im, n] of [[this.crowns[k], cn[k]], [this.far[k], cf[k]], [this.trunks[k], cn[k]]]) {
      if (!im) continue;
      im.count = n; im.instanceMatrix.needsUpdate = true; if (im.instanceColor) im.instanceColor.needsUpdate = true; im.boundingSphere = null;
    }
  }
  /** 보는 자리가 꽤 옮겨졌으면 다시 나눈다. 높이 올라가면 모두 간단한 모양으로 */
  look(x, z, distM) {
    const d = distM < 1500;
    if (d === this.detail && (!d || Math.hypot(x - this.fx, z - this.fz) < NEAR * 0.3)) return;
    this.split(x, z, d);
  }
  get all() { return [...Object.values(this.crowns), ...Object.values(this.far), ...Object.values(this.trunks)]; }
  set visible(v) { for (const o of this.all) o.visible = v; }
  dispose() { for (const o of this.all) { this.g.remove(o); o.geometry.dispose(); o.material.dispose(); o.dispose(); } }
}
