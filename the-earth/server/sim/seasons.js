// 계절 따라 사는 삶.
//  · 농사: 봄에 씨 뿌리고(파종) 여름에 김매며 곡식이 자라고(밭의 '자라는 곡식'), 가을에 거둬 곳간에 넣고, 겨울엔 곳간에서 꺼내 먹는다.
//    가뭄·큰비·태풍이 든 해엔 곡식이 상한다 → 흉년이면 굶주리고 부족 싸움이 잦아진다. 풍년이면 추수 잔치.
//  · 사냥감과 물고기: 마을 둘레 들짐승(사슴·멧돼지·토끼…, 화면의 짐승과 같은 이름)과 물고기의 수가 있다.
//    사냥꾼·어부가 잡을수록 줄고, 봄에 새끼를 쳐서 다시 는다. 너무 잡으면 "사냥감이 줄었다".
//  · 기르는 짐승: 목축을 알면 가축이 늘어 젖과 고기를 준다.
//  · 의례: 봄맞이(씨 뿌리기 전 제사), 추수 잔치(춤추다 눈이 맞기도), 성인식(열다섯), 장례(온 마을이 모여 떠나보낸다).
import { clamp, pick, rand, chance, ageOf, DAY, ga, neun, reul, wa, fixJosa, dateOf } from './util.js';
import { remember, think, feel, lifeEvent } from './ann.js';
import { rel, updateKind, attraction } from './social.js';
import { addFood } from './food.js';
import { knows, tribeOfS, chiefOfTribe, tribeLabel } from './tribes.js';
import { siteFeatures } from './settlement.js';
import { seasonOf } from './thoughts.js';
import { openBet, resolveBet } from './bets.js';

// ── 들짐승 (fauna.js SPECIES 와 같은 이름) — [종, 처음 수, 한 마리에서 나오는 먹을거리] ──
const MEAT = { deer: 40, boar: 45, rabbit: 2, fox: 3, reindeer: 50, arcticfox: 3, antelope: 30, zebra: 60, monkey: 6, camel: 80, elephant: 400, bear: 80 };   // 한 마리로 몇 사람이 하루를 먹나
export const GAME_NAMES = { deer: '사슴', boar: '멧돼지', rabbit: '토끼', fox: '여우', reindeer: '순록', arcticfox: '북극여우', antelope: '영양', zebra: '얼룩말', monkey: '원숭이', camel: '낙타', elephant: '코끼리', bear: '곰' };
function gameKinds(s) {
  const b = s.site?.biome, lon = s.lon, lat = s.lat;
  const africa = lon > -20 && lon < 52 && lat > -36 && lat < 37, southAsia = lon > 65 && lon < 100 && lat > 5 && lat < 35;
  if (b === 'desert') return [['camel', 30], ['fox', 40], ['antelope', 90]];
  if (b === 'snow') return [['reindeer', 170], ['arcticfox', 50]];
  if (b === 'tropical' && africa) return [['antelope', 150], ['zebra', 60], ['monkey', 120], ['elephant', 8]];
  if (b === 'tropical') return [['monkey', 140], ['boar', 90], ['deer', 90], ...(southAsia ? [['elephant', 6]] : [])];
  if (africa) return [['antelope', 160], ['zebra', 60], ['fox', 40]];
  return [['deer', 120], ['boar', 80], ['rabbit', 300], ['fox', 30], ['bear', 8]];
}
export function ensureWild(world, s) {
  if (s.wild) return;
  s.wild = {}; s.wildK = {};
  for (const [sp, n] of gameKinds(s)) { const v = Math.round(n * (0.85 + rand() * 0.3)); s.wild[sp] = v; s.wildK[sp] = v; }
  const f = siteFeatures(s);
  if (f.sea || f.river || f.lake) s.fish = s.fishK = f.sea ? 420 : f.river ? 260 : 180;
  s.hunted = {}; s.huntY = dateOf(world.clock).year;
}
const meatStock = s => { let t = 0, k = 0; for (const sp in s.wild || {}) { t += s.wild[sp] * (MEAT[sp] || 3); k += (s.wildK[sp] || 0) * (MEAT[sp] || 3); } return [t, k]; };
/** 들짐승이 얼마나 남았나 (0~1.2) */
export function wildRatio(s) { const [t, k] = meatStock(s); return k > 0 ? t / k : 1; }
const fishRatio = s => (s.fishK ? s.fish / s.fishK : 1);

const tropic = s => Math.abs(s.lat) < 20;
const SEASON_K = {
  peasant: { 봄: 0.35, 여름: 0.4, 가을: 0.9, 겨울: 0.12 },
  farmer: { 봄: 0.35, 여름: 0.4, 가을: 0.9, 겨울: 0.12 },
  gatherer: { 봄: 0.85, 여름: 1.2, 가을: 1.3, 겨울: 0.35 },
  hunter: { 봄: 0.8, 여름: 1, 가을: 1.15, 겨울: 0.9 },
  fisher: { 봄: 1, 여름: 1.1, 가을: 1, 겨울: 0.55 },
};
const CROP_K = { 봄: 0.75, 여름: 0.95, 가을: 0.15, 겨울: 0 };

/**
 * 먹을거리를 거둘 때 (economy.produce · 채집): 계절과 남은 짐승·물고기에 따라 실제로 마을에 들어갈 양.
 * 농사는 일부만 바로 먹고 나머지는 밭에서 자라는 곡식(s.crop)이 되어 가을에 거둔다.
 */
export function seasonalFood(world, s, jk, amt) {
  if (!(amt > 0)) return 0;
  const era = world.countries[s.country]?.era ?? 0;
  const se = seasonOf(world, s);
  const flat = tropic(s);
  if ((jk === 'peasant' || jk === 'farmer') && era <= 3) {
    if (flat) return amt;   // 열대: 일 년 내내 거둔다
    // 밭이 품을 수 있는 만큼만 자란다 (공동 논밭 하나에 300쯤)
    const cap = cropCap(world, s);
    s.crop = Math.min(cap, (s.crop || 0) + amt * CROP_K[se] * 0.05);
    return amt * SEASON_K.peasant[se];
  }
  if (jk === 'hunter') {
    ensureWild(world, s);
    const r = wildRatio(s);
    const out = amt * (flat ? 1 : SEASON_K.hunter[se]) * clamp(r, 0.12, 1.15) ** 0.75;
    takeGame(world, s, out);
    return out;
  }
  if (jk === 'fisher' || jk === 'fish') {
    ensureWild(world, s);
    if (!s.fishK) return amt * 0.5;
    const out = amt * (flat ? 1 : SEASON_K.fisher[se]) * clamp(fishRatio(s), 0.12, 1.15) ** 0.75;
    s.fish = Math.max(0, s.fish - out / 1.4);
    s.hunted = s.hunted || {}; s.hunted.fish = (s.hunted.fish || 0) + out / 1.4;
    return out;
  }
  if (jk === 'gatherer' || jk === 'forage') return amt * (flat ? 1 : SEASON_K.gatherer[se]);
  return amt;
}
export function cropCap(world, s) {
  let n = 0;
  for (const id of s.buildings) { const b = world.buildings.get(id); if (b?.type === 'farm' && b.done) n++; }
  return 40 + n * 300;
}
/** 사냥으로 짐승이 준다 (먹을거리 양만큼, 많은 종부터) */
function takeGame(world, s, food) {
  s.killAcc = s.killAcc || {};
  const kinds = Object.keys(s.wild).filter(sp => s.wild[sp] > 0);
  if (!kinds.length) return;
  let tot = 0; for (const sp of kinds) tot += s.wild[sp] * (MEAT[sp] || 3);
  for (const sp of kinds) {
    const share = food * (s.wild[sp] * (MEAT[sp] || 3)) / tot;
    s.killAcc[sp] = (s.killAcc[sp] || 0) + share / (MEAT[sp] || 3);
    if (s.killAcc[sp] >= 1) {
      const n = Math.min(s.wild[sp], Math.floor(s.killAcc[sp]));
      s.killAcc[sp] -= n; s.wild[sp] -= n;
      s.hunted[sp] = (s.hunted[sp] || 0) + n;
    }
  }
}

const everyone = (world, s) => world.residents(s.id).filter(a => a.alive && !a.travel);
function festivalBonds(world, s, people, n = 10) {
  for (let i = 0; i < Math.min(n, people.length); i++) {
    const a = pick(people), b = pick(people);
    if (a === b) continue;
    const r = rel(a, b), rb = rel(b, a);
    r.a = clamp(r.a + 3, -100, 100); rb.a = clamp(rb.a + 3, -100, 100); r.f = clamp(r.f + 3); rb.f = clamp(rb.f + 3);
  }
}
const playerNote = (world, a, text, icon, lvl = 1) => { const p = a.owner && world.players[a.owner]; if (p) world.pushNote(p, { t: Math.round(world.clock), ann: a.id, name: a.name, text: fixJosa(text), icon, lvl }); };

/** 잔치에서 춤추다 눈이 맞는다 */
function dances(world, s, people, label) {
  const young = people.filter(a => { const g = ageOf(a, world.clock); return g >= 16 && g <= 32 && !a.spouse && !a.partner; });
  let made = 0;
  for (let i = 0; i < 12 && made < 3; i++) {
    const a = pick(young), b = pick(young);
    if (!a || !b || a === b || attraction(world, a, b) <= 0) continue;
    const r = rel(a, b), rb = rel(b, a);
    r.r = clamp((r.r || 0) + 12 + rand() * 10); rb.r = clamp((rb.r || 0) + 8 + rand() * 10); r.f = clamp(r.f + 6); rb.f = clamp(rb.f + 6);
    updateKind(world, a, b); updateKind(world, b, a);
    for (const [x, y] of [[a, b], [b, a]]) {
      remember(world, x, `${label}에서 ${wa(y.name)} 함께 춤을 췄다`, 5, 0.7, [y.id], 'love');
      playerNote(world, x, `${label}에서 ${wa(y.name)} 함께 춤을 췄다 — 자꾸 생각난다`, '💃', 2);
    }
    made++;
  }
  return made;
}

/** 가을걷이 */
function harvest(world, s, c) {
  const people = everyone(world, s);
  const pop = Math.max(1, people.length);
  const farmers = people.filter(a => a.job?.id === 'peasant' || a.job?.id === 'farmer').length;
  const hurt = Math.min(0.7, s.cropHurt || 0);
  const luck = 0.85 + rand() * 0.3;
  const amt = s.crop * (1 - hurt) * luck * (knows(world, s, '관개 수로') ? 1.1 : 1);
  const per = amt / pop;
  // 그해 날씨(가뭄·큰비·태풍)와 운으로 풍년·평년·흉년
  const q = (1 - hurt) * luck;
  s.crop = 0; s.cropHurt = 0; s.harvestAt = null;
  if (!farmers && amt < pop) return;
  s.store = (s.store || 0) + amt;
  const grade = q >= 1.04 && hurt < 0.12 ? 'good' : q >= 0.7 ? 'ok' : 'bad';   // 풍년은 셋에 하나쯤, 흉년은 가뭄·큰물 든 해
  const why = hurt >= 0.2 ? (s.cropWhy || '궂은 날씨') : null;
  s.cropYear = { t: Math.round(world.clock), grade, amt: Math.round(amt), per: Math.round(per * 10) / 10, why };
  const t = tribeOfS(world, s), L = t ? chiefOfTribe(world, t) : null;
  if (grade === 'good') {
    for (const a of people) { feel(a, 14, '기쁨', '풍년'); a.nd.fun = clamp(a.nd.fun + 25); a.stress = clamp(a.stress - 8); remember(world, a, `풍년이다! ${s.name}에 추수 잔치가 열렸다`, 5, 0.8, [], 'event'); }
    festivalBonds(world, s, people, 14);
    const d = dances(world, s, people, '추수 잔치');
    if (L) L.rep = clamp(L.rep + 3, -100, 100);
    world.news('town', `🌾 ${s.name} 풍년! 곳간이 가득 찼다 — 밤새 추수 잔치${d ? `, 춤추다 눈이 맞은 젊은이도 ${d}쌍` : ''}`, { sid: s.id, country: s.country }, 2);
  } else if (grade === 'ok') {
    for (const a of people) { feel(a, 6, '안도', '추수'); a.nd.fun = clamp(a.nd.fun + 12); }
    festivalBonds(world, s, people, 8);
    dances(world, s, people, '추수 잔치');
    world.news('town', `🌾 ${s.name} 가을걷이를 마쳤다 — 그럭저럭 겨울을 날 만하다`, { sid: s.id, country: s.country }, 1);
  } else {
    for (const a of people) { feel(a, -14, '걱정', '흉년'); a.stress = clamp(a.stress + 15); remember(world, a, `흉년이 들었다${why ? ` — ${why}` : ''}. 겨울이 걱정이다`, 6, -0.7, [], 'event'); }
    if (L) { L.rep = clamp(L.rep - 5, -100, 100); think(world, L, '흉년이다… 사람들이 굶지 않게 해야 한다. 이웃 부족의 곳간이라도…'); }
    s.famine = Math.round(world.clock + DAY * 120);
    world.news('disaster', `🥀 ${s.name} 흉년 — ${why || '곡식이 제대로 여물지 않았다'}. 겨울이 걱정이다`, { sid: s.id, country: s.country }, 2);
  }
  if (s.harvestBet) { resolveBet(world, s.harvestBet, grade); s.harvestBet = null; }
  if (c.history && grade !== 'ok' && chance(0.5)) c.history.push({ t: Math.round(world.clock), text: `${s.name} ${grade === 'good' ? '풍년' : '흉년'}`, icon: grade === 'good' ? '🌾' : '🥀' });
}

/** 하루에 한 번 (마을마다) */
export function seasonDaily(world, s) {
  if (s.abandoned) return;
  const c = world.countries[s.country];
  if (!c) return;
  ensureWild(world, s);
  const se = seasonOf(world, s), flat = tropic(s);
  const y = dateOf(world.clock).year;
  if (s.huntY !== y) { s.huntY = y; s.hunted = {}; }
  // 들짐승·물고기가 새끼를 친다 (봄에 많이, 겨울엔 거의 없다)
  const g = flat ? 0.026 : { 봄: 0.06, 여름: 0.03, 가을: 0.01, 겨울: 0.003 }[se];
  for (const sp in s.wild) { const K = s.wildK[sp] || 1, n = s.wild[sp]; s.wild[sp] = Math.min(K * 1.1, n + Math.max(n > 0 ? 0.05 : 0, g * n * (1 - n / K)) + (n < 2 && chance(0.02) ? 2 : 0)); }
  if (s.fishK) s.fish = Math.min(s.fishK * 1.1, s.fish + (flat ? 0.012 : { 봄: 0.03, 여름: 0.02, 가을: 0.008, 겨울: 0.002 }[se]) * s.fish * (1 - s.fish / s.fishK) + 0.5);
  // 너무 잡으면
  const wr = wildRatio(s);
  if (wr < 0.35 && !s.scarce) {
    s.scarce = true;
    world.news('town', `🐾 ${s.name} 둘레에 사냥감이 눈에 띄게 줄었다 — 사냥꾼들이 점점 멀리 나간다`, { sid: s.id, country: s.country }, 1);
    for (const a of everyone(world, s)) if (a.job?.id === 'hunter') think(world, a, '요즘은 하루 종일 쫓아다녀도 토끼 한 마리 보기 힘들다.');
  } else if (wr > 0.7 && s.scarce) {
    s.scarce = false;
    world.news('town', `🦌 ${s.name} 둘레 숲에 들짐승이 다시 늘었다`, { sid: s.id, country: s.country }, 1);
  }
  // 곳간: 겨울에도 굶지 않게 조금씩 꺼내 먹는다 (토기가 있으면 덜 썩는다)
  if (s.store > 0) {
    s.store *= knows(world, s, '토기') || c.era >= 2 ? 0.997 : 0.993;
    const pop = Math.max(1, s.pop);
    if (s.food < pop * 4) { const take = Math.min(s.store, pop * 1.4); s.store -= take; addFood(s, take, { grain: 0.75, veg: 0.25 }); }
  }
  // 곡식을 상하게 하는 날씨 (자라는 철에)
  if (!flat && (se === '여름' || se === '봄') && s.crop > 0) {
    const wk = s.weather?.k;
    if (s.droughtUntil && world.clock < s.droughtUntil) { s.cropHurt = (s.cropHurt || 0) + 0.025; s.cropWhy = '가뭄으로 곡식이 말라 버렸다'; }
    if (wk === '폭우' || wk === '태풍') { s.cropHurt = (s.cropHurt || 0) + (wk === '태풍' ? 0.06 : 0.02); s.cropWhy = wk === '태풍' ? '태풍에 벼가 쓰러졌다' : '큰비에 밭이 잠겼다'; }
  }
  // 가을걷이: 가을이 되면 열흘쯤 뒤에
  if (!flat && se === '가을' && s.crop > 3 && !s.harvestAt) {
    s.harvestAt = Math.round(world.clock + DAY * (6 + rand() * 8));
    // 예측 대결: 플레이어가 사는 마을의 가을걷이 (마을 창의 '날씨로 상함'이 실마리)
    if (Object.values(world.players).some(p => world.mainAnn(p)?.sid === s.id)) {
      s.harvestBet = 'harvest:' + s.id + ':' + Math.round(world.clock);
      openBet(world, { key: s.harvestBet, kind: 'harvest', country: s.country, icon: '🌾', title: `${s.name}의 가을걷이 — 풍년일까, 흉년일까?${s.cropHurt >= 0.15 ? ' (올여름 날씨가 궂었다)' : ''}`, opts: [{ k: 'good', t: '풍년' }, { k: 'ok', t: '평년' }, { k: 'bad', t: '흉년' }], closes: s.harvestAt - 120 });
    }
  }
  if (s.harvestAt && world.clock >= s.harvestAt) harvest(world, s, c);
  if (!flat && se === '겨울' && s.crop > 0) { s.store = (s.store || 0) + s.crop * 0.5; s.crop = 0; s.harvestAt = null; }
  // 기르는 짐승
  if (knows(world, s, '목축') || c.era >= 2) {
    const farms = s.buildings.filter(id => world.buildings.get(id)?.type === 'farm').length;
    const cap = 8 + farms * 14;
    if (s.herd == null) { s.herd = 6; if (c.era <= 1) world.news('town', `🐐 ${s.name} 사람들이 들짐승 새끼를 길들여 기르기 시작했다`, { sid: s.id, country: s.country }, 1); }
    if (se === '봄' || se === '여름' || flat) s.herd = Math.min(cap, s.herd * 1.006 + 0.05);
    addFood(s, s.herd * 0.05, { meat: 0.45, dairy: 0.55 });
  }
  // 봄맞이: 씨 뿌리기 전 제사
  if (!flat && se === '봄' && s.lastSeason && s.lastSeason !== '봄' && c.era <= 2 && knows(world, s, '농업')) {
    const people = everyone(world, s);
    const sh = people.find(a => a.job?.id === 'shaman') || (tribeOfS(world, s) && chiefOfTribe(world, tribeOfS(world, s)));
    for (const a of people) { feel(a, 6, '설렘', '봄'); remember(world, a, `봄맞이 — ${sh ? `${sh.name}이(가) 하늘에 비를 빌고` : '모두 모여'} 첫 씨를 뿌렸다`, 3, 0.5, [], 'event'); }
    festivalBonds(world, s, people, 6);
    world.news('town', `🌱 ${s.name} 봄맞이 — ${sh ? `${ga(sh.name)} 하늘에 비를 빌고, ` : ''}온 마을이 첫 씨를 뿌렸다`, { sid: s.id, country: s.country }, 1);
  }
  s.lastSeason = se;
  world.dirtySettlements.add(s.id);   // 화면의 '철따라'·짐승 수를 새로
  // 성인식 (원시·농경·고대): 열다섯이 되면
  if (c.era <= 2) {
    // 처음 한 번은 이미 열다섯이 넘은 사람들을 조용히 어른으로
    if (!s.coaInit) { s.coaInit = 1; for (const a of everyone(world, s)) if (ageOf(a, world.clock) >= 15) a.coa = 1; }
    const fresh = [];
    for (const a of everyone(world, s)) {
      if (a.coa) continue;
      const age = ageOf(a, world.clock);
      if (age >= 16.5) { a.coa = 1; continue; }
      if (age >= 15) { a.coa = 1; fresh.push(a); }
    }
    if (fresh.length) {
      const what = c.era === 0 ? '얼굴에 붉은 흙을 바르고 첫 창을 받는' : c.era === 1 ? '머리를 올리고 마을 어른들께 절하는' : '관례를 치르고 어른 옷을 입는';
      for (const a of fresh) {
        lifeEvent(world, a, '성인식 — 이제 어른이다', '🎉');
        remember(world, a, `${what} 성인식을 치렀다. 이제 나도 어른이다`, 7, 0.8, [], 'life');
        feel(a, 15, '뿌듯함', '성인식');
        a.conf = clamp((a.conf ?? 40) + 5);
        for (const p of a.parents.map(id => world.anns.get(id)).filter(x => x?.alive)) remember(world, p, `${ga(a.name)} 성인식을 치렀다`, 5, 0.7, [a.id], 'family');
        playerNote(world, a, `성인식 — ${what} 성인식을 치렀다. 이제 어른이다`, '🎉', 2);
      }
      world.news('town', `🎉 ${s.name} — ${fresh.map(a => a.name).slice(0, 3).join(', ')}${fresh.length > 3 ? ` 등 ${fresh.length}명` : ''}이(가) ${what} 성인식을 치렀다`, { sid: s.id, country: s.country, anns: fresh.map(a => a.id).slice(0, 4) }, fresh.some(a => a.owner) ? 2 : 1);
    }
  }
}

/** 장례: 온 마을이 모여 떠나보낸다 (world.die) */
export function funeral(world, a) {
  const s = world.settlements.get(a.sid);
  const c = world.countries[a.country];
  if (!s || !c) return;
  const mourners = everyone(world, s).filter(b => b.id !== a.id && ((b.rels[a.id]?.a || 0) > 15 || a.kids.includes(b.id) || a.parents.includes(b.id)));
  if (mourners.length < 2) return;
  const song = (a.made || []).map(id => world.creations?.get(id)).find(cr => cr && (cr.kind === 'song' || cr.kind === 'story'));
  const how = c.era <= 0 ? '돌무지를 쌓고' : c.era <= 2 ? '상여를 메고' : '빈소를 지키며';
  const extra = song ? ` 그가 지은 ${song.kind === 'song' ? '노래' : '이야기'} '${song.name}'을(를) 함께 ${song.kind === 'song' ? '불렀다' : '나누었다'}` : '';
  for (const b of mourners) remember(world, b, `${a.name}의 장례 — ${how} 떠나보냈다.${extra}`, 6, -0.4, [a.id], 'death');
  for (let i = 0; i < Math.min(10, mourners.length); i++) { const x = pick(mourners), y = pick(mourners); if (x !== y) { rel(x, y).a = clamp(rel(x, y).a + 2, -100, 100); rel(x, y).f = clamp(rel(x, y).f + 2); } }
  if (song) song.n++;
  const big = mourners.length >= 12 || (a.fame || 0) > 20 || a.owner;
  if (big) world.news('death', `⚱️ ${s.name} 사람 ${mourners.length}명이 모여 ${a.name}을(를) 떠나보냈다${extra ? ' —' + extra : ''}`, { sid: s.id, country: s.country, anns: [a.id] }, 1);
}

/** 마을 창에 보낼 것: 들짐승·물고기·농사·가축 */
export function natureOut(world, s) {
  if (!s.wild) ensureWild(world, s);
  const wild = Object.entries(s.wild).map(([sp, n]) => ({ sp, name: GAME_NAMES[sp] || sp, n: Math.round(n), k: Math.round(s.wildK[sp] || 0), hunted: Math.round(s.hunted?.[sp] || 0) }));
  return {
    season: seasonOf(world, s), wild, wildR: Math.round(wildRatio(s) * 100) / 100,
    fish: s.fishK ? { n: Math.round(s.fish), k: s.fishK, caught: Math.round(s.hunted?.fish || 0) } : null,
    crop: Math.round(s.crop || 0), store: Math.round(s.store || 0), herd: s.herd != null ? Math.round(s.herd) : null,
    last: s.cropYear || null, harvestAt: s.harvestAt || null, hurt: Math.round((s.cropHurt || 0) * 100),
  };
}
