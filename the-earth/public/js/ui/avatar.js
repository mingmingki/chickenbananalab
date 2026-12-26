// 앤 얼굴 그리기 (작은 초상화): 마을에 서 있는 그 사람의 얼굴을 그대로 찍는다. 입체 그림을 쓸 수 없으면 간단히 그린다
import { headshot } from './portrait.js';
const cache = new Map();
let eraOf = () => 0;
/** 앤이 사는 나라의 시대를 알려 주는 함수 (옷깃과 머리 꾸밈이 시대를 따른다) */
export const setAvatarEra = f => { eraOf = f; };

const keyOf = (a, color, size) => { const k = a.lk || a.look || {}, age = a.age ?? 30; return [a.id, a.g, k.skin, k.hair, k.style, k.hs, k.c, color, size, eraOf(a) || 0, age < 18 ? Math.floor(age) : 'a' + Math.floor(age / 4)].join('|'); };
// 목록처럼 얼굴이 여럿일 때: 빈 동그라미를 먼저 보여 주고, 틈날 때 하나씩 찍어 채운다 (한꺼번에 찍으면 휴대폰이 멈칫한다)
const wait = new Map(); let nWait = 0, busy = 0;
const BLANK = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';
const onScreen = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth; };
const work = () => {
  const els = {}; let did = false;
  for (const el of document.querySelectorAll('img[data-face]')) (els[el.dataset.face] ||= []).push(el);
  for (const [k, w] of wait) {
    const list = els[w.n];
    if (!list) { wait.delete(k); continue; }   // 그새 사라진 줄
    if (did || !list.some(onScreen)) continue;    // 접힌 창이나 아래로 밀린 줄은 보일 때
    const url = avatarURL(w.a, w.color, w.size); for (const el of list) { el.src = url; el.removeAttribute('data-face'); }
    wait.delete(k); did = true;
  }
  busy = wait.size ? setTimeout(work, did ? 60 : 400) : 0;
};
/** 얼굴 <img>. 이미 찍어 둔 얼굴이면 바로, 아니면 곧 채워진다 */
export function faceImg(a, color, size = 128) {
  const key = keyOf(a, color, size);
  if (cache.has(key)) return `<img src="${cache.get(key)}" alt="">`;
  if (!wait.has(key)) wait.set(key, { a, color, size, n: ++nWait });
  busy ||= setTimeout(work, 60);
  return `<img src="${BLANK}" data-face="${wait.get(key).n}" alt="" style="background:${color}">`;
}
export function avatarURL(a, color = '#58b4ff', size = 64) {
  const look = a.lk || a.look || {}, age = a.age ?? 30, era = eraOf(a) || 0, key = keyOf(a, color, size);
  if (cache.has(key)) return cache.get(key);
  if (cache.size > 400) cache.clear();
  const c = document.createElement('canvas'); c.width = c.height = size;
  const g = c.getContext('2d');
  const s = size / 64;
  g.fillStyle = color; g.fillRect(0, 0, size, size);
  const grd = g.createLinearGradient(0, 0, 0, size); grd.addColorStop(0, 'rgba(255,255,255,0.25)'); grd.addColorStop(1, 'rgba(0,0,0,0.25)');
  g.fillStyle = grd; g.fillRect(0, 0, size, size);
  if (headshot(g, a, look, age, era, size)) { const url = c.toDataURL(); cache.set(key, url); return url; }
  const skin = look.skin || '#e8c39e', hair = a.age > 64 ? '#cfcfcf' : (look.hair || '#2b1d14');
  // 어깨
  g.fillStyle = 'rgba(0,0,0,0.25)'; g.beginPath(); g.ellipse(32 * s, 66 * s, 24 * s, 16 * s, 0, 0, 6.28); g.fill();
  // 뒷머리 (긴 머리)
  const long = a.g === 'F' ? (look.style ?? 1) % 3 !== 2 : (look.style ?? 0) === 3;
  g.fillStyle = hair;
  if (long) { g.beginPath(); g.ellipse(32 * s, 36 * s, 17 * s, 21 * s, 0, 0, 6.28); g.fill(); }
  // 얼굴
  g.fillStyle = skin; g.beginPath(); g.ellipse(32 * s, 33 * s, 13.5 * s, 15.5 * s, 0, 0, 6.28); g.fill();
  // 앞머리
  g.fillStyle = hair; g.beginPath();
  g.ellipse(32 * s, 23 * s, 14.5 * s, 9 * s, 0, Math.PI, 0); g.fill();
  if ((look.style ?? 0) % 2) { g.beginPath(); g.ellipse(25 * s, 23 * s, 8 * s, 6 * s, 0.5, 0, 6.28); g.fill(); }
  // 눈, 입
  g.fillStyle = '#222';
  g.beginPath(); g.arc(27 * s, 34 * s, 1.6 * s, 0, 6.28); g.arc(37 * s, 34 * s, 1.6 * s, 0, 6.28); g.fill();
  g.strokeStyle = 'rgba(120,50,40,0.8)'; g.lineWidth = 1.4 * s; g.beginPath(); g.arc(32 * s, 39 * s, 4 * s, 0.2, Math.PI - 0.2); g.stroke();
  g.fillStyle = 'rgba(255,120,120,0.25)'; g.beginPath(); g.arc(24 * s, 39 * s, 3 * s, 0, 6.28); g.arc(40 * s, 39 * s, 3 * s, 0, 6.28); g.fill();
  const url = c.toDataURL();
  cache.set(key, url);
  return url;
}

export function avatarHTML(a, color, cls = '') {
  return `<div class="avatar ${cls}" style="--c:${color}">${faceImg(a, color)}</div>`;
}
