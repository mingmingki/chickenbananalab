// 도감 그림: 지구에서 보는 짐승·새·나무 모형을 그대로 작은 사진으로 찍는다 (그림 파일을 따로 받지 않는다).
// 물고기·보물은 간단한 선 그림. 못 찾은 칸은 화면 쪽에서 까만 그림자로 보여 준다 (CSS).
import * as THREE from 'three';
import { SPECIES } from '../scene/fauna.js';
import { speciesGeo, TRUNK_COL } from '../scene/flora.js';
import { glyph } from './decorate.js';

const SIZE = 144;
const shots = new Map();   // 종류 → 사진 주소
const CROWN = { pine: 0x3f7a4a, broad: 0x5f9a45, birch: 0x9cbf5a, poplar: 0x7fae4e, palm: 0x4f9a52, bush: 0x6f9a4a };

function animal(k) {
  const sp = SPECIES[k], { geo } = sp.make();
  // 털빛은 그림틀(셰이더)에서 입히던 것을 여기선 미리 칠한다
  const c = geo.attributes.color, t = geo.attributes.tint, col = new THREE.Color(sp.c[0]);
  for (let i = 0; i < c.count; i++) { const w = t.getX(i); c.setXYZ(i, c.getX(i) * (1 - w + col.r * w), c.getY(i) * (1 - w + col.g * w), c.getZ(i) * (1 - w + col.b * w)); }
  const g = new THREE.Group();
  g.add(new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.85, flatShading: true })));
  if (sp.bug || sp.fly) g.rotation.x = sp.bug ? 0.7 : 0.25;
  return g;
}
function tree(k) {
  const [crown, trunk] = speciesGeo()[k], g = new THREE.Group();
  g.add(new THREE.Mesh(crown, new THREE.MeshStandardMaterial({ color: CROWN[k], roughness: 0.9, flatShading: true })));
  if (trunk) g.add(new THREE.Mesh(trunk, new THREE.MeshStandardMaterial({ color: TRUNK_COL[k], roughness: 1 })));
  return g;
}
/** 여러 종류를 한꺼번에 찍는다 (그리는 장치는 다 쓰면 돌려준다) */
export function shoot(keys) {
  const todo = keys.filter(k => !shots.has(k) && (SPECIES[k] || CROWN[k]));
  if (!todo.length) return;
  let r;
  try { r = new THREE.WebGLRenderer({ alpha: true, antialias: true, preserveDrawingBuffer: true }); } catch { return; }
  r.setSize(SIZE, SIZE, false);
  const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(28, 1, 0.001, 200);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x9a8a70, 1.9));
  const sun = new THREE.DirectionalLight(0xfff2d8, 2.6); sun.position.set(2, 4, 3); scene.add(sun);
  const box = new THREE.Box3(), ball = new THREE.Sphere();
  for (const k of todo) {
    try {
      const g = SPECIES[k] ? animal(k) : tree(k);
      scene.add(g); g.updateMatrixWorld(true);
      box.setFromObject(g).getBoundingSphere(ball);
      const d = ball.radius / Math.sin(14 * Math.PI / 180) * 0.92;
      cam.position.copy(ball.center).add(new THREE.Vector3(0.82, CROWN[k] ? 0.18 : 0.42, 0.72).normalize().multiplyScalar(d));
      cam.near = d / 50; cam.far = d * 4; cam.updateProjectionMatrix(); cam.lookAt(ball.center);
      r.render(scene, cam);
      shots.set(k, r.domElement.toDataURL('image/png'));
      scene.remove(g); g.traverse(o => { o.geometry?.dispose(); o.material?.dispose(); });
    } catch { /* 한 장을 못 찍어도 나머지는 찍는다 */ }
  }
  r.dispose(); r.forceContextLoss?.();
}

// ── 물고기 그림 ──
const COL = { minnow: '#b9d3da', crucian: '#b59a4c', loach: '#a5814d', carp: '#8a7a45', catfish: '#5d6a6e', trout: '#c98a72', eel: '#4d5a45', mackerel: '#4f86b5', bream: '#ea7d7d', flounder: '#b0915f', tuna: '#33527f', gold: '#ffc32e' };
const K = 'stroke="#1b1b1f" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"';
const eye = (x, y, r = 4) => `<circle cx="${x}" cy="${y}" r="${r}" fill="#1b1b1f"/><circle cx="${x - 1.2}" cy="${y - 1.2}" r="${r * 0.35}" fill="#fff"/>`;
export function fishArt(k) {
  let b;
  if (k === 'crab' || k === 'crayfish') {
    const c = k === 'crab' ? '#ff7a55' : '#c9553a';
    b = `<g ${K} fill="none"><path d="M34 52 20 64M40 58 30 70M86 52l14 12M80 58l10 12"/></g><path d="M32 30C18 30 12 20 16 10c8 0 12 4 12 10M88 30c14 0 20-10 16-20-8 0-12 4-12 10" fill="${c}" ${K}/><ellipse cx="60" cy="42" rx="32" ry="20" fill="${c}" ${K}/>${eye(50, 30, 5)}${eye(70, 30, 5)}<path d="M52 48q8 6 16 0" fill="none" ${K}/>`;
  } else if (k === 'squid' || k === 'octopus') {
    const c = k === 'squid' ? '#f3b6c4' : '#d9634f', legs = [36, 48, 60, 72, 84].map((x, i) => `<path d="M${x} 46q${i % 2 ? 8 : -8} 10 0 24" fill="none" stroke="${c}" stroke-width="8" stroke-linecap="round"/>`).join('');
    b = legs + (k === 'squid' ? `<path d="M60 2 40 26v22h40V26Z" fill="${c}" ${K}/>` : `<path d="M60 4c-22 0-28 16-26 28 1 8 4 12 8 16h36c4-4 7-8 8-16C88 20 82 4 60 4Z" fill="${c}" ${K}/>`) + eye(52, 38, 4.5) + eye(68, 38, 4.5);
  } else if (k === 'turtle') {
    b = `<g fill="#9bbf6a" ${K}><ellipse cx="98" cy="42" rx="12" ry="9"/><ellipse cx="36" cy="58" rx="9" ry="7"/><ellipse cx="78" cy="58" rx="9" ry="7"/></g><path d="M22 52C22 28 40 16 58 16s36 12 36 36Z" fill="#6f8a45" ${K}/><path d="M42 26 50 50M58 16v34M74 26l-8 24" fill="none" ${K}/>${eye(101, 39, 2.6)}`;
  } else if (k === 'boot') {
    b = `<path d="M38 6h28v30c18 2 32 8 32 20v8H38Z" fill="#9a6a3e" ${K}/><path d="M38 60h60M46 18h12M46 28h12" fill="none" ${K}/>`;
  } else if (k === 'eel' || k === 'loach') {
    const c = COL[k];
    b = `<path d="M100 26c-14-14-26 14-42 14S30 22 12 40" fill="none" stroke="#1b1b1f" stroke-width="${k === 'eel' ? 22 : 18}" stroke-linecap="round"/><path d="M100 26c-14-14-26 14-42 14S30 22 12 40" fill="none" stroke="${c}" stroke-width="${k === 'eel' ? 15 : 11}" stroke-linecap="round"/>${eye(101, 24, 3)}`;
  } else {
    const c = COL[k] || '#7fb0c9', ry = k === 'minnow' ? 11 : k === 'tuna' || k === 'mackerel' ? 16 : k === 'flounder' ? 25 : 21;
    b = `<path d="M26 36 6 18v36Z" fill="${c}" ${K}/><path d="M54 ${36 - ry + 3}q12-14 26-2" fill="${c}" ${K}/><ellipse cx="66" cy="36" rx="44" ry="${ry}" fill="${c}" ${K}/><path d="M30 ${36 + ry * 0.35}Q66 ${36 + ry * 1.05} 104 ${36 + ry * 0.2}" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="6" stroke-linecap="round"/><path d="M84 ${36 - ry * 0.55}q-8 ${ry * 0.55} 0 ${ry * 1.1}" fill="none" ${K}/>${eye(95, 32)}`;
    if (k === 'catfish') b += `<path d="M106 42q8 4 10 14M104 46q2 8-2 16" fill="none" ${K}/>`;
    if (k === 'gold') b += `<path d="M50 8l3 6 6 1-5 4 2 6-6-3-6 3 2-6-5-4 6-1Z" fill="#fff6c9" ${K.replace('4', '2.5')}/>`;
  }
  return `<svg class="fishart" viewBox="0 0 120 74" aria-hidden="true">${b}</svg>`;
}

const RELIC = { axe: ['hammer', 'slate'], shell: ['sparkles', 'pink'], amber: ['egg', 'amber'], star: ['sparkles', 'violet'], flute: ['music', 'amber'], mirror: ['circle', 'green'], map: ['map', 'amber'], footprint: ['footprints', 'slate'], pearl: ['circle', 'violet'], doll: ['smile', 'amber'], ruby: ['gem', 'red'], seed: ['amphora', 'green'], ring: ['circle', 'amber'], flower: ['flower-2', 'blue'], coin: ['coins', 'amber'], letter: ['scroll', 'blue'] };
const WATER = { river: ['droplets', 'blue'], sea: ['waves', 'blue'], lake: ['waves', 'green'] };
/** 도감 한 칸의 그림 (HTML) */
export function dexArt(k, cat) {
  if (cat === 'fish') return fishArt(k);
  const g = RELIC[k] || WATER[k];
  if (g) return `<span class="dexgl">${glyph(g[0], g[1])}</span>`;
  const src = shots.get(k);
  return src ? `<img src="${src}" alt="">` : `<span class="dexgl">${glyph(cat === 'plant' ? 'tree-deciduous' : cat === 'bird' ? 'bird' : 'paw-print', 'amber')}</span>`;
}
