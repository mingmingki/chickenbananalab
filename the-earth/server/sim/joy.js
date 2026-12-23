// 오늘의 놀이 — 지켜보기만 하는 게임에 '내 손으로 하는 재미'와 '내일 또 올 까닭'을 더한다.
//  · 오늘의 선물: 현실 하루에 한 번. 이레를 이으면 큰 선물. 하루쯤 빠져도 이어진다 (벌주지 않는다).
//  · 오늘의 보물찾기: 모두에게 똑같은 보물 하나가 지구 어딘가에 숨는다. 지구를 누르면 거리와 방향을 알려 준다. 적게 누를수록 별이 많다.
//  · 낚시: 앤과 함께. 찌가 초록 칸에 올 때 당긴다. 하루 세 번. 잡은 것은 마을 먹을거리가 되고 앤의 기억에 남는다.
//  · 도감: 짐승·새·나무·물·물고기·보물을 모은다. 가짓수가 늘 때마다 선물.
//  · 별 가게: 모은 별로 앤과 마을에 좋은 일을 해 준다 (명예의 전당의 '도전의 별'은 쓴 것까지 센다).
// 하루는 게임이 아니라 현실의 하루(한국 시각 자정)로 센다.
import { clamp, rand, pick, weighted, fixJosa, ga, reul, DAY, ageOf } from './util.js';
import { feel, remember, think } from './ann.js';
import { addFood } from './food.js';
import { siteFeatures } from './settlement.js';
import { giveWhisper, whState, WH_BONUS_MAX } from './whisper.js';
import { award } from './achieve.js';
import { SKILLS } from './data.js';
import { loadGeo, randomLandPoint } from '../geo.js';
import { DEX, DEX_CAT, DEX_STEPS, DEX_TOTAL, dexItem } from '../../public/js/shared/dex.js';

const KST = 9 * 3600_000, REAL_DAY = 86400_000;
/** 오늘이 며칠째인가 (한국 시각) */
export const realDay = (t = Date.now()) => Math.floor((t + KST) / REAL_DAY);
const realHour = (t = Date.now()) => Math.floor(((t + KST) % REAL_DAY) / 3600_000);
const untilMidnight = (t = Date.now()) => Math.ceil((REAL_DAY - ((t + KST) % REAL_DAY)) / 60_000);

const joyOf = p => { const j = p.joy || (p.joy = {}); j.dex ||= {}; return j; };
const stars = p => (p.ch || (p.ch = { list: [], stars: 0, done: 0, hist: [], rr: -1 }));
export const starWallet = p => Math.max(0, (p.ch?.stars || 0) - (p.joy?.spent || 0));

/** 별과 덤 속삭임을 준다. 속삭임이 가득이면 남는 몫은 별로 바꿔 준다 */
export function grant(world, p, { st = 0, wh = 0 }) {
  whState(world, p);
  const room = Math.max(0, WH_BONUS_MAX - (p.wh.bonus || 0)), w = Math.min(wh, room);
  if (w) giveWhisper(p, w);
  const conv = wh - w;
  stars(p).stars = (p.ch.stars || 0) + st + conv;
  return { st: st + conv, wh: w, conv };
}

// ── 오늘의 선물 ──
const GIFTS = [{ wh: 1 }, { st: 1 }, { wh: 1, st: 1 }, { st: 2 }, { wh: 2 }, { st: 3 }, { wh: 3, st: 5 }];
function visitState(p) {
  const j = joyOf(p), v = j.vis || { day: 0, streak: 0, best: 0, total: 0 }, today = realDay();
  const gap = today - v.day, can = gap > 0;
  const streak = !can ? v.streak : gap <= 2 && v.day ? v.streak + 1 : 1;
  return { v, today, can, streak, rested: can && gap === 2 && v.day > 0 };
}
export function visitOut(p) {
  const { v, can, streak, rested } = visitState(p);
  return { can, streak, slot: (streak - 1) % 7, rested, total: v.total, best: Math.max(v.best, can ? 0 : streak), gifts: GIFTS.map(g => ({ st: g.st || 0, wh: g.wh || 0 })) };
}
export function openGift(world, p) {
  const s = visitState(p);
  if (!s.can) return { error: '오늘 선물은 이미 열었어요. 내일 또 만나요' };
  const j = joyOf(p);
  j.vis = { day: s.today, streak: s.streak, best: Math.max(s.v.best, s.streak), total: s.v.total + 1 };
  const got = grant(world, p, GIFTS[(s.streak - 1) % 7]);
  const a = world.mainAnn(p);
  if (a) { feel(a, 5, '반가움', '마음속 목소리'); think(world, a, pick(['오늘따라 마음이 든든하다.', '누군가 나를 지켜봐 주는 것 같다.', '왠지 좋은 일이 있을 것 같은 날이다.'])); }
  if (s.streak >= 7) award(world, p, 'visit7');
  if (s.streak >= 30) award(world, p, 'visit30');
  return { ok: true, got, streak: s.streak };
}

// ── 도감 ──
function dexAdd(world, p, k) {
  const j = joyOf(p);
  if (!DEX_CAT[k] || j.dex[k]) return null;
  j.dex[k] = Math.round(world.clock) || 1;
  const n = Object.keys(j.dex).length;
  const out = { k, n, total: DEX_TOTAL, name: dexItem(k).n };
  const step = DEX_STEPS.find(([c]) => c === n);
  if (step) out.step = grant(world, p, { st: step[1], wh: step[2] });
  if (n >= 10) award(world, p, 'dex10');
  if (n >= 30) award(world, p, 'dex30');
  if (n >= 60) award(world, p, 'dex60');
  return out;
}
/** 지구에서 무언가를 눌렀다 — 처음 보는 것이면 도감에 적는다 */
export function dexSee(world, p, k, sid) {
  const cat = DEX_CAT[k];
  if (cat !== 'beast' && cat !== 'bird' && cat !== 'plant') return { error: '도감에 없는 것이에요' };
  const s = world.settlements.get(+sid);
  if (!s) return { error: '없는 마을이에요' };
  if (k === 'river' || k === 'sea' || k === 'lake') { if (!siteFeatures(s)[k]) return { error: '여기에는 없어요' }; }
  return { ok: true, add: dexAdd(world, p, k) };
}
export const dexOut = p => ({ got: p.joy?.dex || {}, n: Object.keys(p.joy?.dex || {}).length, total: DEX_TOTAL });

// ── 오늘의 보물찾기 ──
const HUNT_NEAR = 300, HUNT_MAX = 40;   // 이 거리(km) 안이면 찾은 것, 하루에 누를 수 있는 횟수
const RELICS = Object.keys(DEX.find(c => c.k === 'relic').items);
const D2R = Math.PI / 180;
export function distKm(la1, lo1, la2, lo2) {
  const a = Math.sin((la2 - la1) * D2R / 2) ** 2 + Math.cos(la1 * D2R) * Math.cos(la2 * D2R) * Math.sin((lo2 - lo1) * D2R / 2) ** 2;
  return 12742 * Math.asin(Math.min(1, Math.sqrt(a)));
}
/** 여기서 저기로 가는 방향 (0=북, 시계 방향 8방위) */
function dir8(la1, lo1, la2, lo2) {
  const y = Math.sin((lo2 - lo1) * D2R) * Math.cos(la2 * D2R);
  const x = Math.cos(la1 * D2R) * Math.sin(la2 * D2R) - Math.sin(la1 * D2R) * Math.cos(la2 * D2R) * Math.cos((lo2 - lo1) * D2R);
  return ((Math.round(Math.atan2(y, x) / D2R / 45) % 8) + 8) % 8;
}
const heatOf = km => (km <= HUNT_NEAR ? 6 : km <= 800 ? 5 : km <= 1800 ? 4 : km <= 3500 ? 3 : km <= 7000 ? 2 : km <= 12000 ? 1 : 0);
const CHO = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ';
const chosung = t => [...t].map(c => { const v = c.charCodeAt(0) - 0xac00; return v >= 0 && v < 11172 ? CHO[Math.floor(v / 588)] : c; }).join('');

export function huntOf(world) {
  const today = realDay();
  if (world.hunt?.day === today) return world.hunt;
  // 너무 작은 섬나라와 남극은 뺀다 (눌러 찾기 어렵다). 어제와 같은 나라도 뺀다
  const lands = loadGeo().list.filter(c => c.area > 0.0015 && c.code !== 'AQ' && !c.code.startsWith('X') && c.code !== world.hunt?.code);
  const c = pick(lands), [lon, lat] = randomLandPoint(c.code);
  world.hunt = { day: today, code: c.code, land: c.name, lat, lon, relic: RELICS[(today * 7 + 3) % RELICS.length], found: [] };
  return world.hunt;
}
function huntHints(h, misses) {
  const la = Math.abs(h.lat);
  const out = [`${h.lat >= 0 ? '북반구' : '남반구'}의 ${la < 23.5 ? '더운' : la < 40 ? '따뜻한' : la < 58 ? '서늘한' : '추운'} 땅`];
  if (misses >= 4) out.push(`나라 이름 첫소리는 ${chosung(h.land)}`);
  if (misses >= 7) out.push(fixJosa(`바로 ${h.land}(이)다!`));
  return out;
}
const myHunt = (p, h) => { const j = joyOf(p); return j.hunt?.day === h.day ? j.hunt : (j.hunt = { day: h.day, tries: [], found: false }); };
export function huntOut(world, p) {
  const h = huntOf(world), m = myHunt(p, h);
  return {
    day: h.day, tries: m.tries, found: m.found, left: HUNT_MAX - m.tries.length, resetIn: untilMidnight(),
    hints: huntHints(h, m.tries.filter(t => t[4] < 6).length),
    total: p.joy?.hunts || 0, best: p.joy?.huntBest || null,
    finders: h.found.slice(0, 5).map(f => ({ name: f.name, n: f.n, me: f.pid === p.id })), finderN: h.found.length,
    ...(m.found ? { relic: h.relic, land: h.land, lat: h.lat, lon: h.lon } : {}),
  };
}
export function huntDig(world, p, lat, lon) {
  if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) return { error: '지구 위를 눌러 주세요' };
  const h = huntOf(world), m = myHunt(p, h);
  if (m.found) return { error: '오늘의 보물은 이미 찾았어요. 내일 새 보물이 숨어요' };
  if (m.tries.length >= HUNT_MAX) return { error: '오늘은 너무 많이 팠어요. 내일 다시 찾아봐요' };
  const km = Math.round(distKm(lat, lon, h.lat, h.lon)), heat = heatOf(km);
  m.tries.push([Math.round(lat * 100) / 100, Math.round(lon * 100) / 100, km, dir8(lat, lon, h.lat, h.lon), heat]);
  if (heat < 6) return { ok: true, km, dir: m.tries.at(-1)[3], heat };
  // 찾았다
  m.found = true;
  const j = joyOf(p), n = m.tries.length, first = !h.found.length;
  j.hunts = (j.hunts || 0) + 1;
  j.huntBest = Math.min(j.huntBest || 99, n);
  h.found.push({ pid: p.id, name: p.name, n });
  h.found.sort((x, y) => x.n - y.n);
  const base = n <= 3 ? { st: 5, wh: 2 } : n <= 5 ? { st: 3, wh: 1 } : n <= 8 ? { st: 2, wh: 1 } : { st: 1, wh: 1 };
  if (first) base.st += 2;
  const got = grant(world, p, base), it = dexItem(h.relic);
  award(world, p, 'hunt1');
  if (j.hunts >= 7) award(world, p, 'hunt7');
  if (n <= 3) award(world, p, 'huntfast');
  world.news('player', `💎 ${ga(p.name)} 오늘의 보물 '${it.n}'을(를) ${n}번 만에 찾았다${first ? ' — 오늘의 첫 발견!' : ''}`, {}, 2);
  const a = world.mainAnn(p);
  if (a && ageOf(a, world.clock) >= 3) { feel(a, 10, '설렘', it.n); remember(world, a, `꿈에서 '${it.n}'을(를) 찾는 긴 여행을 했다`, 5, 0.7, [], 'dream'); }
  return { ok: true, km, dir: 0, heat, found: true, n, first, got, relic: h.relic, land: h.land, dex: dexAdd(world, p, h.relic) };
}

// ── 낚시 ──
export const FISH_PER_DAY = 3;
// w: 어디서 (r 강 · l 호수 · s 바다), z: 크기(cm) 범위, p: 잘 잡히는 정도, d: 힘 (0 쉬움 ~ 3 전설)
const FISH = {
  minnow: { w: 'rl', z: [3, 7], p: 10, d: 0 }, crucian: { w: 'rl', z: [8, 38], p: 12, d: 0 }, loach: { w: 'rl', z: [7, 20], p: 8, d: 0 }, crayfish: { w: 'r', z: [5, 14], p: 7, d: 0 },
  carp: { w: 'rl', z: [22, 95], p: 8, d: 1 }, trout: { w: 'r', z: [18, 70], p: 7, d: 1 }, catfish: { w: 'rl', z: [25, 120], p: 4, d: 2 }, eel: { w: 'r', z: [30, 110], p: 3.5, d: 2 }, turtle: { w: 'rl', z: [12, 32], p: 1.6, d: 2 },
  mackerel: { w: 's', z: [18, 48], p: 12, d: 0 }, bream: { w: 's', z: [18, 90], p: 8, d: 1 }, flounder: { w: 's', z: [22, 95], p: 7, d: 1 }, crab: { w: 's', z: [8, 26], p: 9, d: 0 }, squid: { w: 's', z: [14, 60], p: 9, d: 0 }, octopus: { w: 's', z: [30, 150], p: 3.5, d: 2 }, tuna: { w: 's', z: [90, 290], p: 1.2, d: 3 },
  boot: { w: 'rls', z: [22, 30], p: 3, d: 0 }, gold: { w: 'rl', z: [60, 120], p: 0.35, d: 3 },
};
// 힘이 셀수록 초록 칸이 좁고 찌가 빠르다
const PULL = [{ zone: 0.30, speed: 0.75 }, { zone: 0.24, speed: 0.95 }, { zone: 0.18, speed: 1.15 }, { zone: 0.13, speed: 1.35 }];
const fishDay = p => { const j = joyOf(p), d = realDay(); const f = j.fish || (j.fish = { day: d, n: 0, total: 0, best: null }); if (f.day !== d) { f.day = d; f.n = 0; } return f; };
export function fishOut(p) { const f = fishDay(p); return { left: Math.max(0, FISH_PER_DAY - f.n) + (f.cur ? 1 : 0), per: FISH_PER_DAY, total: f.total, best: f.best ? { ...f.best, name: dexItem(f.best.k)?.n } : null }; }
export function fishStart(world, p) {
  const a = world.mainAnn(p);
  if (!a) return { error: '함께 갈 앤이 없어요' };
  if (a.travel) return { error: `${a.name}이(가) 지금 먼 길을 가는 중이에요` };
  const f = fishDay(p), s = world.settlements.get(a.sid);
  if (!s) return { error: '물가를 찾지 못했어요' };
  // 던져 놓고 나갔다 왔으면 그 낚싯대를 이어서
  if (!f.cur) {
    if (f.n >= FISH_PER_DAY) return { error: '오늘은 충분히 낚았어요. 물고기도 쉬어야죠. 내일 또 가요' };
    const ft = siteFeatures(s);
    const where = pick([ft.sea && 's', ft.river && 'r', ft.lake && 'l'].filter(Boolean)) || 'l';
    const k = weighted(Object.keys(FISH).filter(x => FISH[x].w.includes(where)), x => FISH[x].p);
    f.n++;
    f.cur = { id: `${f.day}-${f.n}`, k, where, place: where === 's' ? '바닷가' : where === 'r' ? '강가' : ft.lake ? '호숫가' : '마을 웅덩이' };
  }
  const d = PULL[FISH[f.cur.k].d], age = ageOf(a, world.clock);
  return { ok: true, id: f.cur.id, place: f.cur.place, zone: d.zone, speed: d.speed, tough: FISH[f.cur.k].d, ann: a.name, who: age < 6 ? '가족 품에 안겨' : age < 13 ? '어른을 따라' : null };
}
export function fishEnd(world, p, id, hits) {
  const f = fishDay(p), c = f.cur;
  if (!c || c.id !== id) return { error: '이미 거둔 낚싯대예요' };
  f.cur = null;
  hits = clamp(Math.floor(+hits || 0), 0, 3);
  const a = world.mainAnn(p), F = FISH[c.k], it = dexItem(c.k);
  // 센 놈은 세 번 다 맞혀야 끌려 온다
  const need = F.d >= 3 ? 3 : F.d === 2 ? 2 : 1;
  if (hits < need) {
    if (a) { feel(a, 3, '아쉬움', '낚시'); a.nd.fun = clamp(a.nd.fun + 6); }
    return { ok: true, caught: false, line: pick(F.d >= 2 ? ['엄청나게 큰 놈이었는데… 줄이 끊어졌다!', '물살을 가르며 사라졌다. 이건 평생 이야깃거리다.'] : ['미끼만 먹고 달아났다.', '잡힐 듯하다가 풍덩!', '물고기가 웃은 것 같은데?']) };
  }
  const cm = Math.round((F.z[0] + (F.z[1] - F.z[0]) * clamp(rand() ** 1.7 * 0.75 + (hits / 3) ** 2 * 0.25, 0, 1)) * 10) / 10;
  const rec = c.k !== 'boot' && (!f.best || cm > f.best.cm);
  f.total++;
  if (rec) f.best = { k: c.k, cm };
  const got = grant(world, p, { st: c.k === 'gold' ? 10 : F.d >= 3 ? 5 : F.d === 2 ? 2 : c.k === 'boot' ? 0 : 1, wh: c.k === 'gold' ? 3 : 0 });
  const dex = dexAdd(world, p, c.k);
  if (cm >= 100 && c.k !== 'boot') award(world, p, 'fish100');
  if (c.k === 'gold') award(world, p, 'goldfish');
  let line = '';
  if (a) {
    const s = world.settlements.get(a.sid);
    a.nd.fun = clamp(a.nd.fun + 18);
    a.stress = clamp(a.stress - 5);
    if (c.k === 'boot') { feel(a, 6, '웃음', '낚시'); remember(world, a, `${c.place}에서 월척인 줄 알았더니 헌 신발을 낚았다`, 5, 0.4, [], 'fun'); line = pick(['“한 짝만 더 있으면 신고 다닐 텐데.”', '“이건… 못 먹겠지?”']); }
    else if (c.k === 'gold') { feel(a, 30, '경이로움', '황금 잉어'); remember(world, a, '황금 잉어를 낚았다가 놓아주었다. 잉어가 고개를 끄덕인 것 같았다', 10, 1, [], 'fun'); line = '“소원은… 우리 모두 건강한 거요.”'; }
    else {
      feel(a, 8 + Math.min(14, cm / 10), '신남', '낚시');
      remember(world, a, `${c.place}에서 ${cm}cm ${it.n}을(를) 낚았다`, cm >= 80 ? 8 : 4, 0.7, [], 'fun');
      if (s) addFood(s, clamp(cm / 14, 0.5, 14), 'fish');
      line = pick(cm >= 80 ? ['“봤어? 봤어?! 이거 내가 잡은 거야!”', '“온 마을이 먹고도 남겠다!”'] : ['“오늘 저녁은 생선이다!”', '“손맛이 이런 거구나.”', '“조금만 더 컸으면… 아니, 딱 좋아.”']);
    }
    if (c.k === 'gold' || (rec && cm >= 90)) world.news('funny', `🐟 ${ga(a.name)} ${c.place}에서 ${cm}cm짜리 ${reul(it.n)} 낚아 올렸다!`, { anns: [a.id], country: a.country }, 2);
    world.dirtyDetail?.add(a.id);
  }
  return { ok: true, caught: true, k: c.k, name: it.n, cm, rec, got, dex, line, food: c.k !== 'boot' && c.k !== 'gold' };
}

// ── 별 가게 ── (물건마다 하루 한 번)
const SHOP = {
  whisper: { icon: '💬', n: '덤 속삭임 하나', d: '지금 바로 한 번 더 속삭일 수 있어요', c: 3, ok: (w, p) => (whState(w, p).bonus >= WH_BONUS_MAX ? '덤 속삭임이 가득 찼어요' : null), f: (w, p) => { giveWhisper(p, 1); return '속삭임이 하나 생겼어요'; } },
  dream: { icon: '🌙', n: '좋은 꿈', d: '기분이 좋아지고, 내 목소리를 더 믿게 돼요', c: 5, f: (w, p, a) => { feel(a, 18, '평온', '좋은 꿈'); a.stress = clamp(a.stress - 15); a.heed = clamp((a.heed ?? 60) + 4, 15, 95); remember(w, a, '아주 좋은 꿈을 꾸었다', 6, 0.8, [], 'dream'); return `${a.name}이(가) 좋은 꿈을 꾸고 활짝 웃어요`; } },
  food: { icon: '🧺', n: '먹을거리 한 수레', d: '온 마을이 이틀은 배불러요', c: 6, f: (w, p, a, s) => { addFood(s, Math.max(12, (s.pop || 10) * 2), { grain: 0.4, veg: 0.2, fruit: 0.2, meat: 0.2 }); w.news('town', `🧺 누군가 ${s.name}에 먹을거리 한 수레를 두고 갔다`, { country: s.country, sid: s.id, anns: [a.id] }, 1); return `${s.name}의 곳간이 넉넉해졌어요`; } },
  tonic: { icon: '🍵', n: '보약 한 그릇', d: '아픈 곳이 낫고 몸이 튼튼해져요', c: 8, f: (w, p, a) => { a.health = clamp(a.health + 18); a.sick = (a.sick || 0) * 0.3; a.nd.energy = clamp(a.nd.energy + 30); feel(a, 8, '개운함', '보약'); return `${a.name}의 얼굴에 생기가 돌아요`; } },
  teacher: { icon: '📖', n: '좋은 스승', d: '가장 자신 있는 솜씨가 부쩍 늘어요', c: 10, ok: (w, p, a) => (ageOf(a, w.clock) < 5 ? '다섯 살은 되어야 배울 수 있어요' : bestSkill(a) ? null : '더 배울 게 없어요'), f: (w, p, a) => { const k = bestSkill(a), b = Math.round(a.sk[k] || 0); a.sk[k] = Math.min(100, (a.sk[k] || 0) + 7); remember(w, a, `떠돌이 스승에게 ${SKILLS[k]} 솜씨를 배웠다`, 7, 0.7, [], 'study'); return `${SKILLS[k]} 솜씨 ${b} → ${Math.round(a.sk[k])}`; } },
  feast: { icon: '🎉', n: '마을 잔치', d: '온 마을이 춤추고 노래해요. 내 앤을 좋아하는 사람이 늘어요', c: 15, f: (w, p, a, s) => {
    let n = 0;
    for (const x of w.residents(s.id)) {
      feel(x, 12, '흥겨움', '마을 잔치'); x.nd.fun = clamp(x.nd.fun + 25); x.nd.social = clamp(x.nd.social + 15); x.nd.food = clamp(x.nd.food + 20);
      if (x.id !== a.id && x.rels?.[a.id] && n < 15) { x.rels[a.id].a = clamp(x.rels[a.id].a + 5, -100, 100); if (a.rels[x.id]) a.rels[x.id].a = clamp(a.rels[x.id].a + 5, -100, 100); n++; }
      remember(w, x, `${ga(a.name)} 연 잔치에서 밤늦도록 춤을 췄다`, 6, 0.8, x.id === a.id ? [] : [a.id], 'fun');
    }
    a.fame = clamp((a.fame || 0) + 3);
    w.news('town', `🎉 ${s.name}에 큰 잔치가 열렸다 — ${ga(a.name)} 냈다고 한다!`, { country: s.country, sid: s.id, anns: [a.id] }, 2);
    return `${s.name} 사람 모두가 ${a.name}의 이름을 불러요`;
  } },
};
function bestSkill(a) { const e = Object.entries(a.sk || {}).filter(([k, v]) => SKILLS[k] && v < 100).sort((x, y) => y[1] - x[1]); return e[0]?.[0] || null; }
const bought = p => { const j = joyOf(p), d = realDay(); return j.shop?.day === d ? j.shop : (j.shop = { day: d, got: [] }); };
export function shopOut(world, p) {
  const a = world.mainAnn(p), b = bought(p), have = starWallet(p);
  return { have, items: Object.entries(SHOP).map(([k, x]) => ({ k, icon: x.icon, n: x.n, d: x.d, c: x.c, why: !a ? '내 앤이 없어요' : b.got.includes(k) ? '오늘은 이미 썼어요' : x.ok?.(world, p, a) || (have < x.c ? `별 ${x.c - have}개가 모자라요` : null) })) };
}
export function shopBuy(world, p, k) {
  const it = shopOut(world, p).items.find(x => x.k === k), a = world.mainAnn(p), s = a && world.settlements.get(a.sid);
  if (!it) return { error: '없는 물건이에요' };
  if (it.why) return { error: it.why };
  if (!s) return { error: `${a.name}이(가) 마을에 돌아오면 할 수 있어요` };
  const j = joyOf(p);
  j.spent = (j.spent || 0) + SHOP[k].c;
  bought(p).got.push(k);
  const text = fixJosa(SHOP[k].f(world, p, a, s));
  world.dirtyDetail?.add(a.id);
  return { ok: true, icon: it.icon, n: it.n, text };
}

/** '오늘의 놀이' 카드에 보낼 것 */
export function joyOut(world, p) {
  const h = huntOut(world, p);
  return { visit: visitOut(p), hunt: h, fish: fishOut(p), dex: { n: Object.keys(p.joy?.dex || {}).length, total: DEX_TOTAL }, stars: starWallet(p), lives: (p.lives || []).length };
}

/** 게임 한 시간마다(현실 2분 반): 아침 아홉 시가 지나면 새 보물을 한 번 알린다 — 요 며칠 들어온 사람에게만 */
export function joyHourly(world) {
  const h = huntOf(world), hr = realHour();
  if (hr < 9 || hr >= 21) return;
  for (const p of Object.values(world.players)) {
    const j = p.joy;
    if (!j?.vis || j.told === h.day || h.day - j.vis.day > 3 || j.vis.day === h.day) continue;
    j.told = h.day;
    world.pushNote(p, { t: Math.round(world.clock), ann: null, name: null, text: '오늘의 선물이 도착했고, 새 보물이 지구 어딘가에 숨었어요', icon: '🎁', lvl: 2, joy: true });
  }
}
