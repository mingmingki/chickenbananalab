// 발밑의 풀포기·들꽃·돌멩이: 아주 가까이 내려갔을 때만 보고 있는 자리 둘레에 심는다.
// 자리는 땅에 못박힌 격자에서 정해지므로, 움직여도 풀이 따라오지 않고 새 풀이 앞에서 돋아난다.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { PHONE } from '../device.js';

const N = PHONE ? 3000 : 6500, CELL = 1.55, R = Math.sqrt(N / Math.PI) * CELL * 1.05;
const h01 = (a, b, k) => { let h = Math.imul(a, 374761393) ^ Math.imul(b, 668265263) ^ Math.imul(k, 1442695041); h = Math.imul(h ^ (h >>> 13), 1274126177); return ((h ^ (h >>> 16)) >>> 0) / 4294967296; };

function tuft() {
  // 가느다란 잎 아홉 장이 밑동에서 벌어진다
  const pos = [], col = [], nor = [], idx = [];
  for (let k = 0; k < 9; k++) {
    const a = k / 9 * Math.PI * 2 + (k % 3) * 0.5, l = 0.40 + (k * 37 % 10) / 28, lean = 0.20 + (k * 53 % 10) / 20, c = Math.cos(a), s = Math.sin(a), w = 0.04, b = pos.length / 3;
    const p = [[-s * w, 0, c * w], [s * w, 0, -c * w], [c * lean * 0.45 - s * w * 0.7, l * 0.6, s * lean * 0.45 + c * w * 0.7], [c * lean * 0.45 + s * w * 0.7, l * 0.6, s * lean * 0.45 - c * w * 0.7], [c * lean, l, s * lean]];
    for (const [x, y, z] of p) { pos.push(x + c * 0.05, y, z + s * 0.05); const v = 0.62 + 0.75 * y; col.push(v, v, v * 0.9); nor.push(0, 1, 0); }
    idx.push(b, b + 1, b + 2, b + 1, b + 3, b + 2, b + 2, b + 3, b + 4);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3)); g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3)); g.setIndex(idx);
  return g;
}
function flower() {
  const a = tuft(), n = a.attributes.position.count, w = new Float32Array(n);     // w = 1 인 꼭짓점만 꽃 색
  a.setAttribute('petal', new THREE.BufferAttribute(w, 1));
  const heads = [[0.12, 0.56, 0.05], [-0.1, 0.48, 0.12], [0.02, 0.64, -0.12]].map(([x, y, z]) => { const g = new THREE.OctahedronGeometry(0.075, 0).scale(1.2, 0.6, 1.2).translate(x, y, z); g.deleteAttribute('uv'); const m = g.attributes.position.count; g.setAttribute('color', new THREE.BufferAttribute(new Float32Array(m * 3).fill(1), 3)); g.setAttribute('petal', new THREE.BufferAttribute(new Float32Array(m).fill(1), 1)); g.setIndex([...Array(m).keys()]); return g; });
  return mergeGeometries([a, ...heads]);
}

export class GroundCover {
  constructor(parent) {
    this.parent = parent;
    const gm = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.95, side: THREE.DoubleSide });
    this.time = { value: 0 };
    const sway = (m, petal) => {
      m.onBeforeCompile = sh => {
        sh.uniforms.uT = this.time;
        sh.vertexShader = `uniform float uT;\n${petal ? 'attribute float petal; attribute vec3 bloom; varying vec3 vBl; varying float vPt;\n' : ''}` + sh.vertexShader.replace('#include <begin_vertex>', `#include <begin_vertex>
          { vec2 ip = instanceMatrix[3].xz; float w = sin(uT * 1.7 + ip.x * 0.35 + ip.y * 0.27) * 0.6 + sin(uT * 3.1 + ip.x * 0.9) * 0.25; transformed.xz += vec2(w, w * 0.6) * position.y * position.y * 0.16; }${petal ? ' vBl = bloom; vPt = petal;' : ''}`);
        // 잎의 뒷면도 볕을 받은 것처럼 (뒤집힌 쪽이 까매지지 않게)
        sh.fragmentShader = sh.fragmentShader.replace('#include <normal_fragment_begin>', '#include <normal_fragment_begin>\n  normal = normalize(vNormal);');
        if (petal) sh.fragmentShader = 'varying vec3 vBl; varying float vPt;\n' + sh.fragmentShader.replace('#include <color_fragment>', '#include <color_fragment>\n  if (vPt > 0.5) diffuseColor.rgb = vBl;');
      };
      m.customProgramCacheKey = () => 'grass' + (petal ? 'f' : '');
      return m;
    };
    this.grass = new THREE.InstancedMesh(tuft(), sway(gm, false), N);
    this.flow = new THREE.InstancedMesh(flower(), sway(gm.clone(), true), Math.floor(N / 5));
    this.bloom = new THREE.InstancedBufferAttribute(new Float32Array(Math.floor(N / 5) * 3), 3); this.flow.geometry.setAttribute('bloom', this.bloom);
    this.rock = new THREE.InstancedMesh(new THREE.DodecahedronGeometry(0.42, 0).scale(1.2, 0.62, 1).translate(0, 0.1, 0), new THREE.MeshStandardMaterial({ roughness: 1, flatShading: true }), Math.floor(N / 8));
    for (const m of [this.grass, this.flow, this.rock]) { m.frustumCulled = false; m.count = 0; m.visible = false; parent.add(m); }
    this.key = '';
  }
  /** x, z: 보는 자리 (휜 뒤, m) · alt: 높이(m) · env: { hAt, unwarp, clear(x, z) → 풀이 자랄 수 있나, forest(x, z), look: { grass: 색, density, bloom, snow } } */
  update(x, z, alt, time, env) {
    const on = alt < 330 && env.look.density > 0.02;
    for (const m of [this.grass, this.flow, this.rock]) m.visible = on;
    if (!on) { this.key = ''; return; }
    this.time.value = time;
    const ci = Math.round(x / CELL), cj = Math.round(z / CELL), k = `${Math.round(ci / 7)},${Math.round(cj / 7)},${env.key}`;
    if (k === this.key) return;
    this.key = k;
    const L = env.look, m = new THREE.Matrix4(), q = new THREE.Quaternion(), p = new THREE.Vector3(), s = new THREE.Vector3(), up = new THREE.Vector3(0, 1, 0), c = new THREE.Color(), w = new THREE.Color(0xf2f5f8);
    const pale = new THREE.Color().copy(L.grass).lerp(new THREE.Color(0.31, 0.27, 0.11), 0.6), FL = [[0.85, 0.83, 0.78], [0.85, 0.60, 0.06], [0.62, 0.20, 0.42], [0.34, 0.26, 0.66], [0.80, 0.22, 0.12]];
    let ng = 0, nf = 0, nr = 0; const K = Math.ceil(R / CELL);
    const mi = Math.round(ci / 7) * 7, mj = Math.round(cj / 7) * 7;
    for (let j = -K; j <= K; j++) for (let i = -K; i <= K; i++) {
      const d2 = (i * i + j * j) * CELL * CELL;
      if (d2 > R * R) continue;
      const a = mi + i, b = mj + j, r1 = h01(a, b, 1), r2 = h01(a, b, 2), r3 = h01(a, b, 3);
      const wx = (a + r1 - 0.5) * CELL, wz = (b + r2 - 0.5) * CELL;
      // 풀은 무리 지어 난다
      const clump = h01(Math.floor(a / 4), Math.floor(b / 4), 5) * 0.6 + h01(Math.floor(a / 11), Math.floor(b / 11), 6) * 0.6;
      if (r3 > L.density * (0.35 + clump)) continue;
      const g = env.clear(wx, wz);
      if (!g) continue;
      const fade = 1 - Math.max(0, Math.sqrt(d2) / R - 0.7) / 0.3, sz = (0.55 + r1 * 0.75) * (0.4 + 0.6 * fade) * (0.8 + clump * 0.35);
      q.setFromAxisAngle(up, r2 * 6.28); p.set(wx, g.h + 0.02, wz); s.set(sz * 1.15, sz * (0.75 + r3 * 0.6), sz * 1.15);
      if (r2 < 0.035 && nr < this.rock.instanceMatrix.count) { s.setScalar(0.35 + r1 * 1.1); m.compose(p, q, s); this.rock.setMatrixAt(nr, m); this.rock.setColorAt(nr++, c.setRGB(0.20 + r3 * 0.09, 0.19 + r3 * 0.08, 0.17 + r3 * 0.07).lerp(w, L.snow * 0.7)); continue; }
      m.compose(p, q, s);
      c.copy(L.grass).lerp(pale, clump * 0.55 * r1 + (1 - clump) * 0.25).multiplyScalar(0.8 + r3 * 0.6).lerp(w, L.snow * 0.75);
      if (L.bloom > 0 && nf < this.bloom.count && h01(Math.floor(a / 6), Math.floor(b / 6), 8) < L.bloom && r1 < 0.5) { const f = FL[Math.floor(h01(Math.floor(a / 6), Math.floor(b / 6), 9) * FL.length)]; this.bloom.setXYZ(nf, ...f); this.flow.setMatrixAt(nf, m); this.flow.setColorAt(nf++, c); }
      else if (ng < N) { this.grass.setMatrixAt(ng, m); this.grass.setColorAt(ng++, c); }
    }
    this.grass.count = ng; this.flow.count = nf; this.rock.count = nr; this.bloom.needsUpdate = true;
    for (const o of [this.grass, this.flow, this.rock]) { o.instanceMatrix.needsUpdate = true; if (o.instanceColor) o.instanceColor.needsUpdate = true; }
  }
  dispose() { for (const m of [this.grass, this.flow, this.rock]) { this.parent.remove(m); m.geometry.dispose(); m.material.dispose(); m.dispose(); } }
}
