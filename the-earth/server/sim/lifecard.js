// 인생 결산 — 앤이 세상을 떠나면 그 삶을 한 장으로 돌아본다: 칭호, 인생 점수, 가장 빛난 순간, 곁에 있던 사람.
// 그리고 다음 앤에게 하나를 물려준다 (솜씨 · 마음 · 재산). 살아 있을 때도 '지금까지의 인생'으로 미리 볼 수 있다.
import { ageOf, clamp, fixJosa, wa } from './util.js';
import { SKILLS } from './data.js';
import { remember } from './ann.js';
import { refMonth } from './budget.js';
import { titleOf } from './tribes.js';
import { giveWhisper } from './whisper.js';
import { grant } from './joy.js';
import { award } from './achieve.js';

const CHIEF = /족장|촌장|왕|총리|대통령|지도자/;
function facts(world, a) {
  const R = { friend: 0, best: 0 };
  let dear = null;
  for (const id in a.rels) {
    const r = a.rels[id];
    if (R[r.k] != null) R[r.k]++;
    if (!dear || r.a + (r.k === 'spouse' ? 40 : 0) > dear.v) { const b = world.anns.get(+id); if (b) dear = { id: b.id, name: b.name, v: r.a + (r.k === 'spouse' ? 40 : 0) }; }
  }
  const kids = (a.kids || []).length;
  let grand = 0;
  for (const k of a.kids || []) grand += world.anns.get(k)?.kids?.length || 0;
  const works = (a.made || []).map(id => world.creations?.get(id)).filter(Boolean).sort((x, y) => y.n - x.n);
  const sk = Object.entries(a.sk || {}).filter(([k]) => SKILLS[k]).sort((x, y) => y[1] - x[1])[0] || ['athletics', 0];
  let v = 0, w = 0;
  for (const m of a.mem || []) { v += (m.v || 0) * m.imp; w += Math.abs(m.v || 0) * m.imp; }
  const bright = (a.mem || []).filter(m => m.v > 0).sort((x, y) => y.imp * y.v - x.imp * x.v)[0];
  return {
    age: Math.floor(ageOf(a, a.alive ? world.clock : a.died)), friends: R.friend + R.best, best: R.best, dear, kids, grand, works, topWork: works[0] || null, skill: sk,
    wed: a.wedAt ? ageOf({ born: a.wedAt }, a.alive ? world.clock : a.died) : 0,
    chief: !!titleOf(world, a) || (a.life || []).some(l => l.icon === '👑' && CHIEF.test(l.text)),
    disc: (a.discoveries || []).length, fame: a.fame || 0, rep: a.rep || 0, joy: w > 0 ? v / w : 0, bright: bright?.text || null,
    rich: a.money > refMonth(world.countries[a.country]?.era ?? 0) * 36, finds: a.finds || 0,
  };
}
// 칭호: [이름, 한 줄, 얼마나 들어맞나]
const TITLES = [
  ['백 년을 산 사람', '한 세기를 통째로 지켜보았다', f => (f.age >= 100 ? 96 : 0)],
  ['나라를 이끈 사람', '사람들이 그 이름을 따랐다', f => (f.chief ? 82 : 0)],
  ['처음 알아낸 사람', '세상에 없던 것을 알아냈다', f => (f.disc ? 74 + f.disc * 4 : 0)],
  ['노래로 남은 사람', '지은 것이 사람들 입에서 입으로 퍼졌다', f => (f.topWork?.n >= 15 ? 60 + Math.min(30, f.topWork.n / 3) : 0)],
  ['큰 나무', '그늘 아래 온 집안이 모였다', f => (f.kids + f.grand >= 7 ? 58 + f.kids + f.grand : 0)],
  ['평생의 짝', '한 사람을 오래오래 사랑했다', f => (f.wed >= 35 ? 50 + f.wed / 2 : 0)],
  ['만인의 벗', '어디를 가도 반겨 주는 사람이 있었다', f => (f.friends >= 8 ? 46 + f.friends * 1.6 : 0)],
  ['곳간이 가득한 사람', '부지런히 모았고, 넉넉하게 떠났다', f => (f.rich ? 60 : 0)],
  ['오래 산 어른', '마을의 옛일을 다 기억했다', f => (f.age >= 80 ? 55 : 0)],
  ['월척 낚시꾼', '물가에 가면 늘 이야기가 생겼다', (f, p) => (p?.joy?.fish?.best?.cm >= 80 && p.joy.fish.total >= 5 ? 57 : 0)],
  ['떠돌이 탐험가', '마을 밖이 늘 궁금했다', f => (f.finds >= 6 ? 50 + f.finds : 0)],
  ['솜씨의 달인', '손끝에서 못 하는 일이 없었다', f => (f.skill[1] >= 90 ? 44 : 0)],
  ['이름난 사람', '모르는 사람도 그 이름은 알았다', f => (f.fame >= 40 ? 45 + f.fame / 4 : 0)],
  ['짧지만 반짝인 별', '짧았지만 누구보다 환했다', f => (f.gone && f.age < 25 ? 30 : 0)],
  ['이제 막 피어나는 사람', '이야기는 이제부터다', f => (!f.gone && f.age < 13 ? 40 : 0)],
  ['홀로 걸은 사람', '고요한 길을 자기 걸음으로 걸었다', f => (f.age >= 30 && !f.friends && !f.kids ? 34 : 0)],
  ['다정한 이웃', '늘 먼저 손을 내밀었다', (f, p, a) => a.tr.A / 5],
  ['꿈꾸는 사람', '늘 먼 곳을 바라보았다', (f, p, a) => a.tr.O / 5],
  ['한결같은 사람', '맡은 일을 끝까지 해냈다', (f, p, a) => a.tr.C / 5],
  ['떠들썩한 사람', '있는 곳마다 웃음소리가 났다', (f, p, a) => a.tr.E / 5],
];
const RANK = [[800, '전설이 된 삶'], [650, '눈부신 삶'], [500, '빛나는 삶'], [350, '알찬 삶'], [200, '따뜻한 삶'], [0, '조용한 삶']];

export function lifeCard(world, p, a, cause = null) {
  const f = { ...facts(world, a), gone: !!cause }, c200 = v => Math.round(clamp(v, 0, 200));
  const parts = [
    ['세월', c200(f.age * 2)],
    ['사람', c200(f.friends * 7 + f.best * 12 + (f.wed || a.spouse ? 45 : 0) + f.kids * 18 + f.grand * 8)],
    ['남긴 것', c200(f.works.length * 12 + Math.min(80, (f.topWork?.n || 0) * 1.6) + f.disc * 50 + Math.max(0, f.skill[1] - 40) * 0.9)],
    ['이름', c200(f.fame * 1.1 + Math.max(0, f.rep) * 0.45 + (f.chief ? 80 : 0))],
    ['마음', c200(60 + f.joy * 110 + (a.mood || 0) * 0.3)],
  ];
  const score = parts.reduce((t, x) => t + x[1], 0);
  const ts = TITLES.map(([n, d, fn]) => ({ n, d, s: fn(f, p, a) })).filter(x => x.s > 0).sort((x, y) => y.s - x.s);
  const lines = [];
  if (f.topWork) lines.push(`'${f.topWork.name}'을(를) 지어 ${f.topWork.n}명이 알게 했다`);
  if (f.kids) lines.push(`아이 ${f.kids}명${f.grand ? `, 손주 ${f.grand}명` : ''}을 두었다`);
  if (f.friends) lines.push(`친구 ${f.friends}명과 어울려 살았다`);
  if (f.skill[1] >= 40) lines.push(`가장 잘한 일은 ${SKILLS[f.skill[0]]} (솜씨 ${Math.round(f.skill[1])})`);
  return {
    id: a.id, name: a.name, g: a.gender, lk: a.look, age: f.age, cause, country: a.country, score, parts, rank: RANK.find(([m]) => score >= m)[1],
    title: { n: ts[0].n, d: ts[0].d }, also: ts.slice(1, 3).filter(x => x.s >= 30).map(x => x.n),
    bright: f.bright, dear: f.dear ? { id: f.dear.id, name: f.dear.name } : null, lines: lines.map(fixJosa), skill: f.skill[0],
  };
}

/** 내 앤이 떠날 때 (world.die): 결산을 남기고 물려줄 것을 고르게 한다 */
export function closeLife(world, a, card) {
  const p = a.owner && world.players[a.owner];
  if (!p || !card) return;
  card.at = Math.round(world.clock);
  card.got = grant(world, p, { st: Math.max(1, Math.round(card.score / 120)) });
  p.lives = [...(p.lives || []), card].slice(-12);
  p.lifeBest = Math.max(p.lifeBest || 0, card.score);
  p.legacy = { from: a.id, name: a.name, sk: card.skill, k: null };
  if (card.score >= 650) award(world, p, 'life650');
  world.pushNote(p, { t: Math.round(world.clock), ann: a.id, name: a.name, text: `인생 결산 — '${card.title.n}', ${card.score}점 (${card.rank}). 다음 앤에게 물려줄 것을 골라 주세요`, icon: '📜', lvl: 3, life: true });
}
const LEGACY = {
  skill: { icon: '🛠️', n: '솜씨', d: L => `${SKILLS[L.sk] || '손'} 솜씨를 타고나요 (+15)` },
  heart: { icon: '💬', n: '마음', d: () => '내 목소리를 더 잘 믿고, 속삭임을 가득 채워 시작해요' },
  wealth: { icon: '💰', n: '재산', d: () => '여섯 달 치 벌이를 갖고 시작해요' },
};
export const legacyOut = p => (p.legacy ? { from: p.legacy.name, k: p.legacy.k, opts: Object.entries(LEGACY).map(([k, x]) => ({ k, icon: x.icon, n: x.n, d: x.d(p.legacy) })) } : null);
export function pickLegacy(p, k) {
  if (!p.legacy) return { error: '물려줄 것이 없어요' };
  if (!LEGACY[k]) return { error: '없는 선택이에요' };
  p.legacy.k = k;
  return { ok: true };
}
/** 새 앤(다시 태어나기·대 잇기)에게 물려준다. 고르지 않았으면 솜씨 */
export function applyLegacy(world, p, a) {
  const L = p.legacy;
  if (!L || L.from === a.id) return;
  p.legacy = null;
  const k = L.k || 'skill';
  if (k === 'skill') a.sk[L.sk] = Math.min(100, (a.sk[L.sk] || 0) + 15);
  if (k === 'heart') { a.heed = clamp((a.heed ?? 60) + 15, 15, 95); giveWhisper(p, 3); }
  if (k === 'wealth') a.money += Math.round(refMonth(world.countries[a.country]?.era ?? 0) * 6);
  remember(world, a, fixJosa(`${L.name}의 이야기를 들으며 자랐다 — ${LEGACY[k].n}을(를) 물려받았다`), 9, 0.7, [], 'family');
}
export const livesOut = (world, p) => {
  const a = world.mainAnn(p);
  return { now: a ? lifeCard(world, p, a) : null, past: (p.lives || []).slice().reverse(), best: p.lifeBest || 0, legacy: legacyOut(p) };
};
