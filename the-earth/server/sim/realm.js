// 나랏일 — 지켜보던 사람이 자기 나라의 길을 고른다.
//  · 자원과 요충지: 온 세계에 자원 나는 땅 쉰여섯 곳. 차지하면 나라에 진짜로 보탬이 된다 (먹을거리·돈·기술·힘·행복).
//  · 원정: 군대가 실제 거리만큼 지구 위를 걸어간다(현실 2~40분). 빈 땅이면 차지하고, 남의 땅이면 싸운다.
//  · 싸움: 작전 카드 석 장. 돌격 > 방패 > 활 > 돌격. 상대 지도자의 성격을 읽으면 작은 나라도 이긴다.
//  · 정책: 현실 하루 한 번 석 장 가운데 하나 (같은 나라 플레이어가 여럿이면 많이 고른 것).
//  · 나라의 갈림길: 하루 한 번, 나라에 생긴 일을 어떻게 할지 정한다.
//  · 외교: 사신·교역·선전포고·화친. 이웃 나라들도 저마다 지도자의 성격대로 움직인다.
//  · 문명 지수: 기술·사람·살림·문화·힘·자원·행복 일곱 갈래를 더해 1,000점 만점. 순위와 오르내림이 남는다.
// 깃발(명령)은 현실 세 시간에 하나씩, 셋까지 모인다. 내 앤이 그 나라의 지도자면 두 시간에 하나, 다섯까지.
import { clamp, rand, pick, chance, gauss, weighted, ageOf, fixJosa, DAY, ga, wa } from './util.js';
import { ERAS } from './data.js';
import { feel, remember, lifeEvent, think } from './ann.js';
import { addFood } from './food.js';
import { award } from './achieve.js';
import { realDay } from './joy.js';
import { titleOf, leaderTitle, declareWar, endWar, hurt } from './tribes.js';
import { RES, SITES, CARD_KEYS, POLICY, AXES, AXIS_W, LEVELS, homeKind, levelOf, versus } from '../../public/js/shared/realm.js';

const SITE = Object.assign(Object.create(null), Object.fromEntries(SITES.map(s => [s.id, s])));
const RDAY = 24 * DAY;            // 현실 하루 = 게임 24일
const FLAG = { n: 3, every: 3 * DAY }, RULER = { n: 5, every: 2 * DAY };
const REACH = [0, 0, 3000, 5000, 8000, 12000, 20100, 20100];
const FORT_MAX = 3;
const HIST_EVERY = 4;             // 문명 지수를 적어 두는 간격 (게임 날 = 현실 시간)

// ── 상태 ──
export const realmOf = w => { const r = w.realm || (w.realm = {}); r.own ||= {}; r.marches ||= []; r.reports ||= []; r.nid ||= 1; return r; };
const rmOf = c => { const m = c.rm || (c.rm = {}); m.buffs ||= []; m.trade ||= {}; m.hist ||= []; return m; };
const SC = w => w.runScale || w.timeScale;   // 현실 1분에 흐르는 게임 분
const nations = w => Object.values(w.countries).filter(c => c.nation && c.pop >= 1);
const capOf = (w, c) => w.settlements.get(c.capital) || [...w.settlements.values()].find(s => s.country === c.code && !s.abandoned);
const leaderOf = (w, c) => { const L = c.leader != null && w.anns.get(c.leader); return L && L.alive ? L : null; };
const nameOf = c => c.nation?.name || c.name;
const sitesOf = (w, code) => { const o = realmOf(w).own; return Object.keys(o).filter(id => o[id].c === code && SITE[id]); };
const relOf = (a, b) => Math.round(a.drel?.[b.code] ?? 0);
function setRel(w, a, b, v) { a.drel ||= {}; b.drel ||= {}; a.drel[b.code] = b.drel[a.code] = clamp((a.drel[b.code] ?? 0) + v, -100, 100); w.dirtyCountries.add(a.code); w.dirtyCountries.add(b.code); }
const playersOf = (w, code) => Object.values(w.players).filter(p => w.mainAnn(p)?.country === code);
const note = (w, p, text, icon, lvl = 2, x = {}) => w.pushNote(p, { t: Math.round(w.clock), ann: null, name: null, text: fixJosa(text), icon, lvl, realm: true, ...x });
const kstHour = () => new Date(Date.now() + 9 * 3600_000).getUTCHours();
export function kmTo(aLat, aLon, bLat, bLon) {
  const k = Math.PI / 180, s = Math.sin((bLat - aLat) * k / 2) ** 2 + Math.cos(aLat * k) * Math.cos(bLat * k) * Math.sin((bLon - aLon) * k / 2) ** 2;
  return 12742 * Math.asin(Math.min(1, Math.sqrt(s)));
}

// ── 자원과 나라의 보탬 ──
/** 이 나라가 쓰는 자원 { 자원: 양 }. 본거지 1 + 요충지마다 1 + 교역 0.5. 아직 쓸 줄 모르는 자원은 뺀다 */
export function resOf(w, c, withTrade = true) {
  const out = { [homeKind(c.code)]: 1 };
  for (const id of sitesOf(w, c.code)) out[SITE[id].k] = (out[SITE[id].k] || 0) + 1;
  if (withTrade) for (const [code, until] of Object.entries(rmOf(c).trade)) {
    const o = until > w.clock && w.countries[code];
    if (o) for (const k of Object.keys(resOf(w, o, false))) out[k] = (out[k] || 0) + 0.5;
  }
  for (const k of Object.keys(out)) if ((RES[k].era || 0) > c.era) delete out[k];
  return out;
}
const val = n => (n ? 2 * (1 - 0.5 ** n) : 0);   // 1곳 1, 2곳 1.5, 3곳 1.75… (한 가지만 모으는 것보다 여러 가지가 낫다)
const cache = new WeakMap();
const stale = c => cache.delete(c);
/** 나라에 붙는 보탬 (1 = 그대로) */
export function modsOf(w, c) {
  const hit = cache.get(c);
  if (hit && w.clock - hit.t < 60 && w.clock >= hit.t) return hit.m;
  const m = { tech: 1, power: 1, def: 1, speed: 1, build: 1 };
  if (c.nation) {
    const r = resOf(w, c), rm = rmOf(c), pol = rm.pol && rm.pol.until > w.clock ? rm.pol.k : null;
    m.tech += 0.12 * val(r.coal) + 0.12 * val(r.oil) + (pol === 'school' ? 0.2 : pol === 'farm' ? -0.06 : 0);
    m.power += 0.15 * val(r.iron) + 0.1 * val(r.oil) + ({ drill: 0.2, market: -0.06, envoy: -0.06 }[pol] || 0);
    m.def += pol === 'wall' ? 0.25 : 0;
    m.speed += 0.5 * val(r.horse) + (pol === 'road' ? 0.4 : 0);
    m.build += 0.12 * val(r.wood);
    for (const b of rm.buffs) if (b.until > w.clock && m[b.k] != null) m[b.k] += b.v;
  }
  cache.set(c, { t: w.clock, m });
  return m;
}
const buff = (w, c, k, v, days, n) => { rmOf(c).buffs.push({ k, v, until: Math.round(w.clock + days * DAY), n }); stale(c); };

/** 나라별 어른들 (게임 한 시간 동안 같은 명단을 쓴다: 나라마다 온 세계 사람을 다시 훑지 않게) */
const folk = new WeakMap();
function folkOf(w, code) {
  let f = folk.get(w);
  if (!f || w.clock - f.t > 60 || w.clock < f.t) {
    f = { t: w.clock, by: {} };
    for (const a of w.anns.values()) if (a.alive && w.clock - a.born > 0) { const g = ageOf(a, w.clock); if (g >= 17 && g <= 51) (f.by[a.country] ||= []).push(a); }
    folk.set(w, f);
  }
  return f.by[code] || [];
}
/** 싸울 사람들(힘센 순)과 그 힘. must: 꼭 데려갈 앤 */
export function forceOf(w, c, share = 0.1, min = 4, must = null) {
  const pref = a => (a.warPref && a.warPref.until > w.clock ? a.warPref.v : null);
  const all = folkOf(w, c.code).filter(a => a.alive && a.country === c.code && !a.travel && !a.preg && (a.sick || 0) < 0.5 && ageOf(a, w.clock) >= 18 && ageOf(a, w.clock) <= 50 && (a.id === must || pref(a) !== 'stay'));
  // 플레이어의 앤은 나가겠다고 했을 때만
  const pool = all.filter(a => !a.owner || a.id === must || pref(a) === 'go');
  const score = a => (a.id === must ? 1e4 : 0) + (a.job?.id === 'soldier' ? 100 : 0) + a.ab.ath;
  pool.sort((x, y) => score(y) - score(x));
  const army = pool.slice(0, Math.max(min, Math.ceil(pool.length * share)));
  return { army, p: strength(w, c, army) };
}
export function strength(w, c, army) {
  const L = leaderOf(w, c);
  const s = army.reduce((t, a) => t + 0.6 + a.ab.ath / 120 + (a.job?.id === 'soldier' ? 0.8 : 0), 0);
  // 사람 수의 차이는 누그러뜨린다 (작은 나라도 해볼 만하게)
  return (Math.max(0.5, s) ** 0.7) * Math.sqrt(ERAS[c.era].prod) * (1 + (L?.sk.leadership || 0) / 300) * modsOf(w, c).power;
}
/** 전력만 (게임 10분 동안은 다시 세지 않는다: 지도 한 장에 스무 나라가 나온다) */
const pwc = new WeakMap();
function pwOf(w, c, share) {
  const k = pwc.get(c) || {}, x = k[share];
  if (x && w.clock - x.t < 10 && w.clock >= x.t) return x.p;
  const p = forceOf(w, c, share, 4).p;
  k[share] = { t: w.clock, p }; pwc.set(c, k);
  return p;
}
/** 화면에 보일 전력 (정수) */
const shown = p => Math.max(1, Math.round(p * 10));

// ── 작전 카드 ──
/** 지도자의 성격에서 나오는 버릇: 사나우면 돌격, 조심스러우면 방패, 영리하면 활 */
export function styleOf(w, c) {
  const L = leaderOf(w, c);
  const x = L ? { charge: 20 + L.amb * 0.9 + (50 - L.tr.A) * 0.5, shield: 20 + L.tr.N * 0.6 + L.tr.C * 0.4, bow: 20 + L.ab.int * 0.55 + L.tr.O * 0.35 } : { charge: 40, shield: 40, bow: 40 };
  const top = CARD_KEYS.reduce((a, b) => (x[b] > x[a] ? b : a));
  return { w: x, top };
}
/** 같은 카드는 두 장까지 */
export const cardsOk = cs => Array.isArray(cs) && cs.length === 3 && cs.every(k => CARD_KEYS.includes(k)) && new Set(cs).size >= 2;
function npcCards(w, c) {
  const { w: x } = styleOf(w, c);
  for (let i = 0; i < 9; i++) { const cs = [0, 1, 2].map(() => weighted(CARD_KEYS, k => Math.max(5, x[k]) ** 2)); if (cardsOk(cs)) return cs; }
  return ['charge', 'bow', 'shield'];
}
export const defenseCards = (w, c) => (cardsOk(rmOf(c).def) ? rmOf(c).def : npcCards(w, c));
/** 세 판 싸움. 먼저 두 판을 이기는 쪽 */
export function fight(pa, pd, ca, cd) {
  const rounds = [];
  let a = 0, d = 0;
  for (let i = 0; i < 3 && a < 2 && d < 2; i++) {
    const v = versus(ca[i], cd[i]), k = v > 0 ? 2.2 : v < 0 ? 0.45 : 1;
    const win = chance(clamp(pa * k / (pa * k + pd) + gauss() * 0.05, 0.07, 0.93));
    rounds.push({ a: ca[i], d: cd[i], v, w: win ? 1 : 0 });
    win ? a++ : d++;
  }
  return { win: a > d, rounds };
}
function report(w, r) {
  const R = realmOf(w);
  r.id = R.nid++; r.t = Math.round(w.clock);
  R.reports.push(r);
  if (R.reports.length > 60) R.reports.splice(0, R.reports.length - 60);
  return r;
}
/** 나라 사이 전쟁의 싸움도 같은 규칙으로 (tribes.js battle). 두 나라가 정해 둔 작전으로 맞붙는다 */
export function warBattle(w, att, def, pa, pd, war) {
  const r = fight(pa, pd, defenseCards(w, att), defenseCards(w, def));
  const rep = report(w, { k: 'war', a: att.code, d: def.code, name: war.name, win: r.win ? 1 : 0, rounds: r.rounds, pa: shown(pa), pd: shown(pd) });
  for (const [c, won] of [[att, r.win], [def, !r.win]]) for (const p of playersOf(w, c.code)) note(w, p, `${war.name} — ${won ? '우리가 이겼어요' : '이번 싸움은 졌어요'}`, '⚔️', 2, { rep: rep.id });
  return r.win;
}
/** 화친한 지 얼마 안 된 사이인가 */
export const truce = (w, a, b) => (a.rm?.peace?.[b.code] || 0) > w.clock;

// ── 깃발 ──
function flags(w, p) {
  const a = w.mainAnn(p), c = a && w.countries[a.country], ruler = !!(c?.nation && c.leader === a?.id), R = ruler ? RULER : FLAG;
  const f = p.rl || (p.rl = { fl: FLAG.n, at: Math.round(w.clock), n: 0, win: 0, keep: 0 });
  if (f.fl >= R.n) f.at = Math.round(w.clock);
  else { const got = Math.floor((w.clock - f.at) / R.every); if (got > 0) { f.fl = Math.min(R.n, f.fl + got); f.at = f.fl >= R.n ? Math.round(w.clock) : f.at + got * R.every; } }
  return { f, max: R.n, every: R.every, ruler, next: f.fl >= R.n ? null : Math.max(0, f.at + R.every - w.clock) };
}
function spend(w, p, n) { const x = flags(w, p); if (x.f.fl < n) return false; if (x.f.fl >= x.max) x.f.at = Math.round(w.clock); x.f.fl -= n; return true; }
const giveStars = (p, n) => { const ch = p.ch || (p.ch = { list: [], stars: 0, done: 0, hist: [], rr: -1 }); ch.stars = (ch.stars || 0) + n; return n; };
/** 나랏일로 받는 별은 하루 열 개까지 (같은 땅을 주고받으며 별을 모으지 않게) */
function realmStars(w, p, n) {
  const f = flags(w, p).f, d = realDay();
  if (f.sd !== d) { f.sd = d; f.sn = 0; }
  const k = Math.min(n, 10 - f.sn);
  if (k <= 0) return 0;
  f.sn += k;
  return giveStars(p, k);
}
/** 명령을 내릴 수 있는가 → { a, c } 또는 { error } */
function command(w, p) {
  const a = w.mainAnn(p);
  if (!a) return { error: '내 앤이 있어야 나랏일을 할 수 있어요' };
  const c = w.countries[a.country];
  if (!c?.nation) return { error: '아직 부족 시대예요. 나라가 서면 나랏일이 열려요' };
  flags(w, p).f.last = Math.round(w.clock);
  return { a, c };
}

// ── 원정 ──
export function travelMin(w, c, site) {
  const s = capOf(w, c);
  if (!s) return null;
  const km = kmTo(s.lat, s.lon, site.lat, site.lon);
  return { km: Math.round(km), min: Math.max(2, Math.min(40, Math.round((3 + km / 150) / modsOf(w, c).speed))), ok: km <= REACH[c.era] };
}
function launch(w, c, site, cards, { p = null, ann = null, quick = false } = {}) {
  const R = realmOf(w), s = capOf(w, c), tr = travelMin(w, c, site), own = R.own[site.id];
  const { army, p: pw } = forceOf(w, c, 0.09, 4, ann?.id);
  if (army.length < 3) return { error: '싸울 수 있는 사람이 모자라요. 다들 돌아올 때까지 기다려 주세요' };
  const mins = quick ? 1 : tr.min, t0 = Math.round(w.clock), t1 = Math.round(w.clock + mins * SC(w));
  const m = { id: R.nid++, c: c.code, s: site.id, to: own?.c || null, from: [Math.round(s.lat * 100) / 100, Math.round(s.lon * 100) / 100], t0, t1, cards, by: p?.id || null, army: army.map(a => a.id), pw, ann: ann?.id ?? null };
  R.marches.push(m);
  for (const a of army) { a.act = null; a.travel = { until: Math.round(t1 + (t1 - t0) * 0.5 + 30), from: a.sid, to: a.sid, kind: 'war', where: site.n }; w.dirtyAnnMeta.add(a.id); }
  const foe = own && w.countries[own.c];
  if (foe) {
    w.news('war', `🚩 ${nameOf(c)} 군대가 ${nameOf(foe)}의 ${site.n}(으)로 떠났다`, { country: c.code }, 2);
    for (const q of playersOf(w, foe.code)) note(w, q, `${nameOf(c)} 군대가 우리 ${site.n}(으)로 오고 있어요. 막을 작전을 골라 두세요`, '🚩', 3, { site: site.id });
  } else w.news('war', `🚩 ${nameOf(c)} 사람들이 ${site.n}을(를) 차지하러 떠났다`, { country: c.code }, 1);
  return m;
}
const overreach = n => 1 / (1 + 0.05 * Math.max(0, n - 3));   // 땅이 많을수록 한 곳을 지키기 어렵다
const guardOf = (w, def, own) => 1.1 * modsOf(w, def).def * (1 + 0.12 * (own.fort || 0)) * overreach(sitesOf(w, def.code).length);

function arrive(w, m) {
  const R = realmOf(w), c = w.countries[m.c], site = SITE[m.s], own = R.own[m.s];
  const p = m.by && w.players[m.by], army = m.army.map(id => w.anns.get(id)).filter(a => a?.alive);
  if (!c || !site) return;
  const joined = m.ann != null && army.find(a => a.id === m.ann);
  if (own?.c === m.c) { if (p) note(w, p, `군대가 ${site.n}에 닿았어요. 이미 우리 땅이라 지키는 사람들과 인사만 하고 돌아와요`, '🚩', 1); return; }
  const def = own && w.countries[own.c];
  if (!def) {   // 빈 땅
    R.own[m.s] = { c: m.c, at: Math.round(w.clock), fort: 0 };
    stale(c); w.dirtyCountries.add(m.c);
    c.history.push({ t: Math.round(w.clock), text: fixJosa(`${site.n}을(를) 차지했다`), icon: '🚩' });
    w.news('war', `🚩 ${ga(nameOf(c))} ${site.n}을(를) 차지했다`, { country: m.c }, 2);
    const rep = report(w, { k: 'claim', a: m.c, d: null, s: m.s, by: m.by, win: 1, rounds: [] });
    if (joined) { lifeEvent(w, joined, `${site.n}을(를) 찾아낸 원정대에 있었다`, '🚩'); joined.fame = clamp((joined.fame || 0) + 2); remember(w, joined, `먼 길을 걸어 ${site.n}에 깃발을 꽂았다`, 7, 0.6, [], 'war'); }
    if (p) { rep.star = realmStars(w, p, 1); note(w, p, `${site.n}에 우리 깃발을 꽂았어요 — 이제 ${RES[site.k].n}이(가) 나라로 들어와요`, '🚩', 3, { rep: rep.id, site: m.s }); won(w, p, c, null); }
    return;
  }
  const g = forceOf(w, def, 0.08, 4), foes = Object.values(w.countries).filter(x => x.nation && x.code !== def.code && x.code !== m.c && relOf(def, x) >= 40).length;
  const pa = m.pw * (army.length / Math.max(1, m.army.length)), pd = g.p * guardOf(w, def, own) * (1 + Math.min(0.2, foes * 0.1));
  const cd = defenseCards(w, def), r = fight(pa, pd, m.cards, cd);
  const win = r.win, [LO, WO] = win ? [g.army, army] : [army, g.army];
  let hurtN = 0, dead = 0;
  for (const [list, k] of [[LO, 1 + Math.floor(rand() * 3)], [WO, chance(0.5) ? 1 : 0]]) for (const x of list.slice().sort(() => rand() - 0.5).slice(0, k)) (hurt(w, x, chance(0.04), `${site.n} 싸움`) === 'dead' ? dead++ : hurtN++);
  for (const x of army) if (x.alive) remember(w, x, `${site.n}에서 ${nameOf(def)} 사람들과 싸워 ${win ? '이겼다' : '졌다'}`, 7, win ? 0.4 : -0.5, [], 'war');
  for (const x of g.army) if (x.alive) remember(w, x, `${site.n}을(를) 치러 온 ${nameOf(c)} 군대${win ? '를 막지 못했다' : '를 막아 냈다'}`, 7, win ? -0.5 : 0.5, [], 'war');
  if (joined?.alive) { lifeEvent(w, joined, `${site.n} 싸움에 나가 ${win ? '이겼다' : '졌지만 살아 돌아왔다'}`, '⚔️'); joined.fame = clamp((joined.fame || 0) + (win ? 5 : 1)); if (win) feel(joined, 18, '뿌듯함', '싸움에서 이겨서'); }
  const war = c.wars?.[def.code];
  if (war) { war.score += (war.att === c.code) === win ? 1 : -1; war.battles++; } else setRel(w, c, def, win ? -14 : -8);
  const rep = report(w, { k: 'site', a: m.c, d: def.code, s: m.s, by: m.by, win: win ? 1 : 0, rounds: r.rounds, pa: shown(pa), pd: shown(pd), hurt: hurtN, dead });
  w.news('war', win ? `⚔️ ${ga(nameOf(c))} ${nameOf(def)}의 ${site.n}을(를) 빼앗았다` : `🛡️ ${ga(nameOf(def))} ${nameOf(c)} 군대를 ${site.n}에서 막아 냈다`, { country: win ? m.c : def.code }, 3);
  if (win) {
    R.own[m.s] = { c: m.c, at: Math.round(w.clock), fort: Math.max(0, (own.fort || 0) - 1) };
    for (const n of [c, def]) { stale(n); w.dirtyCountries.add(n.code); n.history.push({ t: Math.round(w.clock), text: fixJosa(n === c ? `${nameOf(def)}에게서 ${site.n}을(를) 빼앗았다` : `${nameOf(c)}에게 ${site.n}을(를) 빼앗겼다`), icon: '⚔️' }); }
  }
  if (p) {
    if (win) { rep.star = realmStars(w, p, 3); note(w, p, `이겼어요! ${site.n}은(는) 이제 우리 땅이에요`, '⚔️', 3, { rep: rep.id, site: m.s }); won(w, p, c, r); }
    else note(w, p, `${site.n} 싸움에서 졌어요. 싸움을 다시 보고 작전을 바꿔 보세요`, '⚔️', 3, { rep: rep.id, site: m.s });
  }
  for (const q of playersOf(w, def.code)) {
    if (win) note(w, q, `${site.n}을(를) ${nameOf(c)}에 빼앗겼어요. 되찾으러 갈까요?`, '⚔️', 3, { rep: rep.id, site: m.s });
    else { const f = flags(w, q).f; f.keep = (f.keep || 0) + 1; award(w, q, 'realm_keep'); note(w, q, `${nameOf(c)} 군대를 막아 냈어요. ${site.n}을(를) 지켰어요`, '🛡️', 3, { rep: rep.id, site: m.s, star: realmStars(w, q, 2) }); }
  }
}
function won(w, p, c, r) {
  const f = flags(w, p).f;
  if (r) { f.win = (f.win || 0) + 1; award(w, p, 'realm_win'); if (f.win >= 10) award(w, p, 'realm_win10'); if (r.rounds.length === 2 && r.rounds.every(x => x.v > 0)) award(w, p, 'realm_read'); }
  award(w, p, 'realm_first');
  if (sitesOf(w, c.code).length >= 5) award(w, p, 'realm_five');
  if (Object.keys(resOf(w, c, false)).length >= 5) award(w, p, 'realm_kinds');
}
/** 게임 5분마다: 닿은 군대를 맞는다 */
export function realmTick(w) {
  const R = w.realm;
  if (!R?.marches?.length) return;
  const due = R.marches.filter(m => m.t1 <= w.clock);
  if (!due.length) return;
  R.marches = R.marches.filter(m => m.t1 > w.clock);
  for (const m of due) arrive(w, m);
}

// ── 문명 지수 ──
const log10 = v => Math.log10(Math.max(1, v));
/** 모든 나라의 문명 지수를 한 번에 (사람들을 한 번만 훑는다) */
export function civAll(w) {
  const by = {};
  for (const c of nations(w)) by[c.code] = { n: 0, mood: 0, hp: 0, money: 0, co: 0, cre: 0, towns: 0 };
  for (const a of w.anns.values()) { const x = a.alive && by[a.country]; if (x) { x.n++; x.mood += a.mood; x.hp += a.health; x.money += Math.max(0, a.money || 0); } }
  for (const co of w.companies.values()) if (!co.dead && by[co.country]) by[co.country].co++;
  for (const x of w.creations?.values() || []) if (by[x.country]) by[x.country].cre++;
  for (const s of w.settlements.values()) if (!s.abandoned && by[s.country]) by[s.country].towns++;
  const out = {};
  for (const [code, x] of Object.entries(by)) {
    const c = w.countries[code], n = Math.max(1, x.n), nx = ERAS[c.era + 1]?.tech, cur = ERAS[c.era].tech;
    const frac = nx ? clamp((c.tech - cur) / (nx - cur), 0, 1) : clamp(c.tech / cur - 1, 0, 1);
    const res = resOf(w, c), kinds = Object.keys(res).length, own = sitesOf(w, code).length;
    const parts = {
      tech: (c.era + frac) / 8 * 100,
      people: 100 * (1 - Math.exp(-(x.n + x.towns * 12) / 170)),
      wealth: clamp((log10((x.money + Math.max(0, c.treasury)) / n) - 2.5) / 2.8 * 85 + Math.min(15, x.co / n * 60)),
      culture: clamp((log10((c.culturePts || 0) + 10) - 2) / 4 * 70 + Math.min(30, x.cre * 0.15)),
      power: 100 * (1 - Math.exp(-forceOf(w, c, 0.1, 4).p / 14)),
      land: clamp(kinds * 9 + own * 4),
      joy: clamp((x.mood / n + 10) * 1.2 + (x.hp / n - 60) * 0.8),
    };
    for (const k in parts) parts[k] = Math.round(parts[k]);
    out[code] = { v: Math.round(AXES.reduce((s, [k]) => s + parts[k] * AXIS_W[k], 0) * 10), parts };
  }
  return out;
}
/** 나라 탭에 보일 문명 지수 */
export const civOut = c => (c.nation && c.rm?.civ ? { v: c.rm.civ, rank: c.rm.rank, lv: levelOf(c.rm.civ) } : null);
const weekNo = () => Math.floor((realDay() + 3) / 7);
function civDaily(w) {
  const R = realmOf(w), all = civAll(w), codes = Object.keys(all).sort((a, b) => all[b].v - all[a].v), dayN = Math.floor(w.clock / DAY);
  codes.forEach((code, i) => {
    const c = w.countries[code], m = rmOf(c), x = all[code], first = !m.civ;
    m.civ = x.v; m.parts = x.parts; m.rank = i + 1; w.dirtyCountries.add(code);
    if (first || dayN % HIST_EVERY === 0) { m.hist.push([dayN, x.v]); if (m.hist.length > 120) m.hist.shift(); }
    const lv = levelOf(x.v);
    if (first) m.top = lv;
    else if (lv > (m.top ?? 0)) {
      m.top = lv;
      c.history.push({ t: Math.round(w.clock), text: `문명 ${lv + 1}단계 '${LEVELS[lv]}'에 올랐다`, icon: '🏛️' });
      w.news('era', `🏛️ ${ga(nameOf(c))} 문명 ${lv + 1}단계 '${LEVELS[lv]}'에 올랐다`, { country: code }, 3);
      for (const p of playersOf(w, code)) { note(w, p, `우리 나라가 문명 ${lv + 1}단계 '${LEVELS[lv]}'에 올랐어요! 문명 지수 ${x.v}점, 세계 ${i + 1}위`, '🏛️', 3); if (x.v >= 500) award(w, p, 'realm_civ'); }
    }
  });
  // 주간 성장 겨루기 (월요일마다)
  const no = weekNo();
  if (R.week?.no !== no) {
    if (R.week) {
      const grow = codes.filter(k => R.week.base[k] != null).map(k => ({ k, g: all[k].v - R.week.base[k] })).sort((a, b) => b.g - a.g);
      R.lastWeek = grow.slice(0, 5);
      if (grow[0]?.g > 0) w.news('era', `🏆 지난 한 주 가장 빨리 자란 나라는 ${nameOf(w.countries[grow[0].k])} (문명 지수 +${grow[0].g})`, { country: grow[0].k }, 3);
      grow.forEach((x, i) => { if (x.g > 0) for (const p of playersOf(w, x.k)) { const st = giveStars(p, [5, 3, 2][i] || 1); note(w, p, `지난주 우리 나라 문명 지수 +${x.g}, 성장 ${i + 1}위! 별 ${st}개를 받았어요`, '🏆', 3); } });
    }
    R.week = { no, base: Object.fromEntries(codes.map(k => [k, all[k].v])) };
  }
}

// ── 정책 ──
function seeded(s) { let h = 2166136261; for (const ch of String(s)) h = Math.imul(h ^ ch.charCodeAt(0), 16777619); return () => { h = Math.imul(h ^ (h >>> 15), 2246822507) ^ Math.imul(h ^ (h >>> 13), 3266489909); return ((h ^= h >>> 16) >>> 0) / 4294967296; }; }
/** 오늘 이 나라에 온 정책 석 장 */
export function policyHand(c, d = realDay()) {
  const r = seeded(`${c.code}:${d}`), ks = Object.keys(POLICY);
  for (let i = ks.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [ks[i], ks[j]] = [ks[j], ks[i]]; }
  return ks.slice(0, 3);
}
function setPolicy(w, c, k, by, rd) {
  const m = rmOf(c), same = m.pol?.k === k && m.pol.until > w.clock && m.pol.rd === rd;
  if (same) return;
  m.pol = { k, by, rd, at: Math.round(w.clock), until: Math.round(w.clock + RDAY), votes: m.pol?.rd === rd && rd != null ? m.pol.votes : {} };
  stale(c); w.dirtyCountries.add(c.code);
  if (k === 'invent') addTechShare(w, c, 0.006);
}
const addTechShare = (w, c, f) => { const nx = ERAS[c.era + 1]?.tech; if (nx) w.addTech(c, (nx - ERAS[c.era].tech) * f, 'realm'); };
export function choosePolicy(w, p, k) {
  const x = command(w, p);
  if (x.error) return x;
  const d = realDay(), hand = policyHand(x.c, d), m = rmOf(x.c);
  if (!hand.includes(k)) return { error: '오늘 고를 수 있는 정책이 아니에요' };
  const votes = m.pol?.rd === d ? { ...m.pol.votes } : {};
  // 하루에 한 번 (바꿔 가며 한 번뿐인 보탬을 거듭 받지 못하게)
  if (votes[p.id]) return { error: '오늘 정책은 이미 골랐어요. 내일 새 카드가 와요' };
  votes[p.id] = k;
  const cnt = {}; for (const v of Object.values(votes)) cnt[v] = (cnt[v] || 0) + 1;
  const win = Object.keys(cnt).sort((a, b) => cnt[b] - cnt[a] || (b === k ? 1 : 0) - (a === k ? 1 : 0))[0];
  setPolicy(w, x.c, win, p.name, d);
  m.pol.votes = votes;
  w.news('gov', `📜 ${nameOf(x.c)}, 오늘의 정책은 '${POLICY[win].n}'`, { country: x.c.code }, 1);
  return { ok: true, k: win, star: realmStars(w, p, 1) };
}

// ── 나라의 갈림길 ──
const wage = c => ERAS[c.era].wage;
const money = (c, days) => Math.round(wage(c) * Math.max(10, c.pop) * 0.2 * days);   // 나라 하루 벌이의 days 배쯤
const gold = (w, c, v) => { c.treasury += v; w.dirtyCountries.add(c.code); };
const mood = (w, c, v, why, share = 0.6) => { for (const a of w.anns.values()) if (a.alive && a.country === c.code && chance(share)) feel(a, v, v > 0 ? '기쁨' : '불만', why); };
const food = (w, c, perHead) => { const s = capOf(w, c); if (!s) return; if (perHead > 0) addFood(s, s.pop * perHead, { grain: 0.7, veg: 0.3 }); else s.food = Math.max(0, s.food + s.pop * perHead); };
const wits = (w, c) => { const L = leaderOf(w, c); return L ? L.ab.int : 45; };
/** 이웃: 사신이 오갈 만한 거리의 나라 */
const neighbors = (w, c) => Object.keys(c.drel || {}).map(k => w.countries[k]).filter(o => o?.nation && o.code !== c.code);
export const EVENTS = {
  refugee: { icon: '👣', near: true, t: '국경에 온 사람들', q: (c, o) => `가뭄을 피해 ${nameOf(o)}에서 온 사람들이 국경에서 도와 달라고 한다.`, o: {
    in: ['받아 준다', '먹을거리가 들지만 문화가 섞인다', (w, c, o) => { food(w, c, -2); c.culturePts = (c.culturePts || 0) * 1.03; setRel(w, c, o, 10); mood(w, c, 5, '이웃을 도와서'); return `그들의 노래와 음식이 우리 마을에 퍼졌다. ${wa(nameOf(o))} 가까워졌다`; }],
    feed: ['먹여서 돌려보낸다', '조금 들고, 고마워한다', (w, c, o) => { food(w, c, -1); setRel(w, c, o, 6); return '따뜻한 밥을 먹고 돌아갔다'; }],
    no: ['돌려보낸다', '곳간은 그대로, 사이는 나빠진다', (w, c, o) => { setRel(w, c, o, -10); return `${ga(nameOf(o))} 서운해한다`; }] } },
  drought: { icon: '🌾', near: true, t: '이웃의 흉년', q: (c, o) => `${nameOf(o)}에 흉년이 들었다. 곡식을 달라는 편지가 왔다.`, o: {
    give: ['넉넉히 보낸다', '먹을거리가 들고 아주 고마워한다', (w, c, o) => { food(w, c, -3); setRel(w, c, o, 22); food(w, o, 3); return `${ga(nameOf(o))} 평생 잊지 않겠다고 한다`; }],
    sell: ['비싸게 판다', '돈을 벌지만 미움을 산다', (w, c, o) => { food(w, c, -2); gold(w, c, money(c, 4)); setRel(w, c, o, -8); return '곳간에 돈이 쌓였다. 뒷말도 쌓였다'; }],
    no: ['모른 척한다', '아무 일도 없다', () => '편지에 답하지 않았다'] } },
  spy: { icon: '👤', near: true, t: '붙잡힌 첩자', q: (c, o) => `${nameOf(o)}의 첩자를 잡았다. 우리 군대를 엿보고 있었다.`, o: {
    trick: ['거짓 정보를 흘린다', '꾀가 통하면 싸울 힘이 오른다', (w, c, o) => { if (chance(clamp(0.35 + wits(w, c) / 200, 0.3, 0.85))) { buff(w, c, 'power', 0.15, 24, '속아 넘어간 적'); return `${ga(nameOf(o))} 감쪽같이 속았다. 하루 동안 우리 힘이 오른다`; } setRel(w, c, o, -6); return '첩자가 눈치챘다. 웃음거리가 됐다'; }],
    free: ['타일러 돌려보낸다', '사이가 조금 풀린다', (w, c, o) => { setRel(w, c, o, 8); return `${ga(nameOf(o))} 미안하다며 선물을 보냈다`; }],
    jail: ['가둔다', '지키는 힘이 오르고 사이는 나빠진다', (w, c, o) => { setRel(w, c, o, -10); buff(w, c, 'def', 0.15, 24, '단단한 경계'); return '성문마다 지키는 사람을 늘렸다'; }] } },
  vein: { icon: '💎', t: '새 광맥', q: c => `${RES[homeKind(c.code)].n}이(가) 나는 본거지에서 큰 줄기가 새로 나왔다.`, o: {
    store: ['나라 곳간에 넣는다', '곳간이 두둑해진다', (w, c) => { gold(w, c, money(c, 6)); return '곳간이 가득 찼다'; }],
    share: ['모두에게 나눈다', '온 나라가 기뻐한다', (w, c) => { mood(w, c, 12, '나라에서 나눠 준 몫', 0.9); return '집집마다 웃음소리가 났다'; }],
    arms: ['무기를 만든다', '하루 동안 힘이 오른다', (w, c) => { buff(w, c, 'power', 0.15, 24, '새 무기'); return '대장간 불이 밤새 꺼지지 않았다'; }] } },
  inventor: { icon: '💡', t: '떠돌이 발명가', q: () => '이상한 기계를 짊어진 발명가가 나타나 돈을 대 달라고 한다.', o: {
    fund: ['큰돈을 댄다', '곳간이 비지만 기술이 뛴다', (w, c) => { gold(w, c, -money(c, 5)); addTechShare(w, c, 0.012); return '기계가 정말로 움직였다! 기술이 앞으로 나아갔다'; }],
    lodge: ['잠자리만 준다', '작은 보탬', (w, c) => { addTechShare(w, c, 0.004); return '떠나며 설계도 한 장을 남겼다'; }],
    out: ['내보낸다', '아무 일도 없다', () => '발명가는 다른 나라로 떠났다'] } },
  match: { icon: '💍', near: true, t: '혼인 이야기', q: (c, o) => `${nameOf(o)}에서 두 나라 젊은이를 맺어 주자고 한다.`, o: {
    yes: ['좋다고 한다', '아주 가까워진다', (w, c, o) => { setRel(w, c, o, 28); mood(w, c, 5, '나라의 경사'); return `두 나라 사람들이 어울려 잔치를 했다. ${wa(nameOf(o))} 아주 가까워졌다`; }],
    price: ['조건을 건다', '잘되면 돈까지, 안되면 서운해한다', (w, c, o) => { if (chance(0.5)) { setRel(w, c, o, 18); gold(w, c, money(c, 4)); return '비단과 금을 싣고 왔다'; } setRel(w, c, o, -10); return '욕심이 지나치다며 돌아갔다'; }],
    no: ['정중히 거절한다', '조금 서먹해진다', (w, c, o) => { setRel(w, c, o, -4); return '차 한 잔을 나누고 헤어졌다'; }] } },
  protest: { icon: '😤', t: '세금이 무겁다', q: c => `사람들이 ${leaderTitle(c)}의 집 앞에 모였다. 세금이 무겁다고 한다.`, o: {
    cut: ['깎아 준다', '곳간이 줄고 모두 기뻐한다', (w, c) => { gold(w, c, -money(c, 4)); mood(w, c, 10, '세금이 줄어서', 0.8); return '사람들이 노래를 부르며 돌아갔다'; }],
    talk: ['나가서 이야기한다', '지도자의 말솜씨에 달렸다', (w, c) => { const L = leaderOf(w, c); if (chance(0.35 + (L?.ab.cha || 40) / 180)) { mood(w, c, 5, '지도자의 말'); return '마음을 연 이야기에 모두 고개를 끄덕였다'; } mood(w, c, -6, '답답한 대답'); return '말이 꼬였다. 더 화가 났다'; }],
    stop: ['막는다', '힘은 서지만 마음이 떠난다', (w, c) => { mood(w, c, -10, '나라가 무서워서'); buff(w, c, 'power', 0.08, 24, '엄한 나라'); return '조용해졌지만 아무도 웃지 않는다'; }] } },
  plague: { icon: '🤒', near: true, t: '국경의 돌림병', q: (c, o) => `${nameOf(o)}에 돌림병이 돈다. 장사꾼들이 우리 쪽으로 오고 있다.`, o: {
    close: ['길을 막는다', '돈이 덜 돌지만 안전하다', (w, c, o) => { gold(w, c, -money(c, 2)); setRel(w, c, o, -4); return '병은 고개를 넘지 못했다'; }],
    doctor: ['의원을 보낸다', '돈이 들고 고마워한다', (w, c, o) => { gold(w, c, -money(c, 3)); setRel(w, c, o, 16); return `의원들이 ${nameOf(o)} 사람들을 살렸다`; }],
    open: ['그냥 둔다', '돈은 벌지만 아플 수 있다', (w, c) => { gold(w, c, money(c, 2)); if (chance(0.55)) { for (const a of w.anns.values()) if (a.alive && a.country === c.code && !a.owner && chance(0.08)) a.sick = Math.max(a.sick || 0, 0.7); return '장사는 잘됐지만 앓아눕는 사람이 생겼다'; } return '다행히 아무 일도 없었다'; }] } },
  contest: { icon: '🏅', near: true, t: '두 나라 겨루기', q: (c, o) => `${nameOf(o)}에서 겨루기를 하자고 한다. 누구를 보낼까?`, o: {
    wrestle: ['씨름꾼', '힘이 센 쪽이 이긴다', (w, c, o) => contest(w, c, o, forceOf(w, c, 0.05, 3).p / (forceOf(w, c, 0.05, 3).p + forceOf(w, o, 0.05, 3).p), '씨름판')],
    sing: ['노래꾼', '문화가 앞선 쪽이 이긴다', (w, c, o) => contest(w, c, o, (c.culturePts || 1) / ((c.culturePts || 1) + (o.culturePts || 1)), '노래 자랑')],
    no: ['사양한다', '아무 일도 없다', () => '다음에 하자고 답했다'] } },
  bandit: { icon: '🦹', t: '길목의 도적', q: () => '도적 떼가 장삿길을 막고 물건을 빼앗는다.', o: {
    fight: ['군사를 보낸다', '이기면 빼앗긴 물건을 되찾는다', (w, c) => { const { army } = forceOf(w, c, 0.06, 3); if (chance(0.7)) { gold(w, c, money(c, 5)); return '도적을 쫓아내고 물건을 되찾았다'; } if (army[0]) hurt(w, army[0], false, '도적과의 싸움'); return '도적은 달아났고 한 사람이 다쳤다'; }],
    hire: ['병사로 받아 준다', '힘이 오르고 사람들은 불안해한다', (w, c) => { buff(w, c, 'power', 0.12, 24, '거친 병사들'); mood(w, c, -4, '무서운 사람들이 와서', 0.4); return '거친 사람들이 우리 편이 됐다'; }],
    pay: ['길값을 준다', '돈이 조금 든다', (w, c) => { gold(w, c, -money(c, 2)); return '당분간 길은 조용하다'; }] } },
  oldmap: { icon: '🗺️', t: '낡은 지도', q: () => '무너진 탑에서 낡은 지도가 나왔다. 먼 땅의 길이 그려져 있다.', o: {
    go: ['원정에 쓴다', '깃발 하나를 얻는다', (w, c, o, p) => { const f = flags(w, p); f.f.fl = Math.min(f.max + 1, f.f.fl + 1); return '새 길을 알게 됐다. 깃발 하나를 얻었다'; }],
    study: ['학자에게 준다', '기술에 보탬이 된다', (w, c) => { addTechShare(w, c, 0.006); return '옛사람들은 별을 보고 길을 찾았다고 한다'; }],
    sell: ['판다', '돈을 번다', (w, c) => { gold(w, c, money(c, 4)); return '바다 건너 상인이 비싸게 사 갔다'; }] } },
  comet: { icon: '🌠', t: '꼬리별', q: () => '밤하늘에 긴 꼬리를 단 별이 나타났다. 사람들이 웅성거린다.', o: {
    feast: ['좋은 징조라며 잔치를 연다', '모두 즐거워한다', (w, c) => { food(w, c, -1); mood(w, c, 10, '별 아래 잔치', 0.8); c.culturePts = (c.culturePts || 0) * 1.02; return '밤새 노래하고 춤췄다'; }],
    watch: ['학자들에게 살피게 한다', '기술에 보탬이 된다', (w, c) => { addTechShare(w, c, 0.007); return '별의 길을 그린 그림이 남았다'; }],
    war: ['싸움의 징조라고 한다', '힘이 오르고 마음은 무거워진다', (w, c) => { buff(w, c, 'power', 0.12, 24, '비장한 마음'); mood(w, c, -4, '불길한 별', 0.5); return '모두 창을 갈았다'; }] } },
};
function contest(w, c, o, p, what) {
  setRel(w, c, o, 6);
  if (chance(clamp(p, 0.15, 0.85))) { c.culturePts = (c.culturePts || 0) * 1.03; mood(w, c, 9, `${what}에서 이겨서`, 0.8); return `${what}에서 우리가 이겼다! 온 나라가 떠들썩하다`; }
  mood(w, c, 2, `${what} 구경`, 0.5);
  return `${what}에서 졌지만 두 나라가 함께 웃었다`;
}
/** 플레이어가 사는 나라에 현실 하루 한 번 */
function eventDaily(w, c) {
  const m = rmOf(c), d = realDay();
  if (m.ev && !m.ev.done && w.clock > m.ev.until) resolveEvent(w, c, null, null);
  if (m.evDay === d || (m.ev && !m.ev.done)) return;
  const ps = playersOf(w, c.code);
  if (!ps.length || kstHour() < 8) return;   // 자는 동안에는 새 일이 생기지 않는다
  const nb = neighbors(w, c), last = m.evLast || [];
  const k = pick(Object.keys(EVENTS).filter(x => (!EVENTS[x].near || nb.length) && !last.includes(x)));
  if (!k) return;
  m.evDay = d; m.evLast = [...last, k].slice(-6);
  m.ev = { k, o: EVENTS[k].near ? pick(nb).code : null, at: Math.round(w.clock), until: Math.round(w.clock + RDAY) };
  for (const p of ps) note(w, p, `나라에 일이 생겼어요 — ${EVENTS[k].t}. 어떻게 할까요?`, EVENTS[k].icon, 2, { ev: true });
}
function resolveEvent(w, c, k, p) {
  const e = rmOf(c).ev, def = e && EVENTS[e.k];
  if (!def || e.done) return null;
  const o = e.o && w.countries[e.o];
  if (def.near && !o?.nation) { e.done = true; return null; }
  const keys = Object.keys(def.o).filter(x => !(p == null && e.k === 'oldmap' && x === 'go')), kk = k || pick(keys);
  const text = fixJosa(def.o[kk][2](w, c, o, p));
  Object.assign(e, { done: true, pick: kk, res: text, by: p?.name || null });
  w.news('gov', `${def.icon} ${nameOf(c)}, ${def.t} — ${text}`, { country: c.code }, 1);
  return text;
}
export function chooseEvent(w, p, k) {
  const x = command(w, p);
  if (x.error) return x;
  const e = rmOf(x.c).ev;
  if (!e || e.done) return { error: '이미 정해진 일이에요' };
  if (!Object.hasOwn(EVENTS[e.k].o, k)) return { error: '없는 선택이에요' };
  const text = resolveEvent(w, x.c, k, p);
  if (!text) return { error: '그 나라가 사라져 없던 일이 됐어요' };
  return { ok: true, text, star: realmStars(w, p, 1) };
}

// ── 플레이어의 명령 ──
export function march(w, p, id, cards, withAnn) {
  const x = command(w, p);
  if (x.error) return x;
  const site = SITE[id], R = realmOf(w), own = R.own[id];
  if (!site) return { error: '없는 곳이에요' };
  if (own?.c === x.c.code) return { error: '이미 우리 땅이에요' };
  if ((RES[site.k].era || 0) > x.c.era) return { error: `${RES[site.k].n}은(는) 아직 쓸 줄 몰라요. ${ERAS[RES[site.k].era].name}가 되면 갈 수 있어요` };
  const tr = travelMin(w, x.c, site);
  if (!tr) return { error: '떠날 마을이 없어요' };
  if (!tr.ok) return { error: '너무 멀어요. 시대가 나아가면 갈 수 있어요' };
  if (own && !cardsOk(cards)) return { error: '작전 카드 석 장을 골라 주세요 (같은 카드는 두 장까지)' };
  if (R.marches.some(m => m.c === x.c.code && m.s === id)) return { error: '우리 군대가 이미 그곳으로 가고 있어요' };
  if (R.marches.filter(m => m.c === x.c.code).length >= 2) return { error: '군대 둘이 이미 나가 있어요. 돌아오면 다시 보낼 수 있어요' };
  const foe = own && w.countries[own.c];
  if (foe && relOf(x.c, foe) >= 40) return { error: `${wa(nameOf(foe))} 사이가 아주 좋아요. 친구의 땅은 칠 수 없어요` };
  const age = ageOf(x.a, w.clock);
  const ann = withAnn && age >= 18 && age <= 50 && !x.a.travel && !x.a.preg && (x.a.sick || 0) < 0.5 ? x.a : null;
  if (flags(w, p).f.fl < 1) return { error: '깃발이 없어요. 조금 기다리면 다시 생겨요' };
  const f = flags(w, p).f, m = launch(w, x.c, site, own ? cards : null, { p, ann, quick: !f.n && !own });
  if (m.error) return m;
  spend(w, p, 1); f.n = (f.n || 0) + 1;
  return { ok: true, min: Math.max(1, Math.round((m.t1 - m.t0) / SC(w))), ann: !!ann, n: m.army.length };
}
export function fortify(w, p, id) {
  const x = command(w, p);
  if (x.error) return x;
  const own = realmOf(w).own[id];
  if (own?.c !== x.c.code) return { error: '우리 땅이 아니에요' };
  if ((own.fort || 0) >= FORT_MAX) return { error: '더 쌓을 수 없을 만큼 튼튼해요' };
  if (!spend(w, p, 1)) return { error: '깃발이 없어요. 조금 기다리면 다시 생겨요' };
  own.fort = (own.fort || 0) + 1;
  return { ok: true, fort: own.fort };
}
export function setDefense(w, p, cards) {
  const x = command(w, p);
  if (x.error) return x;
  if (!cardsOk(cards)) return { error: '석 장을 골라 주세요 (같은 카드는 두 장까지)' };
  const m = rmOf(x.c);
  m.def = cards.slice(); m.defBy = p.name;
  return { ok: true };
}
export function diplomacy(w, p, what, code) {
  const x = command(w, p);
  if (x.error) return x;
  const c = x.c, o = w.countries[code], m = rmOf(c);
  if (!o?.nation || o === c) return { error: '없는 나라예요' };
  const war = c.wars?.[code], r = relOf(c, o), need = what === 'war' ? 2 : 1;
  if (!['envoy', 'trade', 'war', 'peace'].includes(what)) return { error: '없는 명령이에요' };
  if (war && (what === 'envoy' || what === 'trade')) return { error: '전쟁 중이에요. 먼저 화친을 청해 보세요' };
  if (what === 'trade' && (m.trade[code] || 0) > w.clock) return { error: '이미 물건이 오가고 있어요' };
  if (what === 'trade' && Object.values(m.trade).filter(t => t > w.clock).length >= 3) return { error: '교역은 세 나라까지 할 수 있어요' };
  if (what === 'trade' && r < 0) return { error: '사이가 좋지 않아요. 먼저 사신을 보내 보세요' };
  if (what === 'war' && war) return { error: '이미 전쟁 중이에요' };
  if (what === 'war' && r >= 20) return { error: '사이좋은 나라예요. 까닭 없이 칠 수는 없어요' };
  if (what === 'war' && (m.peace?.[code] || 0) > w.clock) return { error: '화친한 지 얼마 안 됐어요. 약속은 지켜야 해요' };
  if (what === 'war' && Object.keys(c.wars || {}).length >= 2) return { error: '두 나라와 이미 싸우고 있어요' };
  if (what === 'war' && !near(w, c, o)) return { error: '너무 멀어서 싸울 수 없어요' };
  if (what === 'peace' && !war) return { error: '전쟁 중이 아니에요' };
  if (!spend(w, p, need)) return { error: `깃발이 ${need}개 있어야 해요` };
  const L = leaderOf(w, o), kind = (L?.tr.A ?? 50) / 100;
  if (what === 'envoy') {
    const v = Math.round(10 + kind * 12); setRel(w, c, o, v);
    w.news('gov', `🕊️ ${ga(nameOf(c))} ${nameOf(o)}에 사신을 보냈다`, { country: c.code }, 1);
    return { ok: true, good: true, text: `${nameOf(o)} 사람들이 반겨 주었어요. 사이 ${v > 0 ? '+' : ''}${v}` };
  }
  if (what === 'trade') {
    if (!chance(clamp(0.45 + r / 100 + kind * 0.2, 0.3, 0.95))) { setRel(w, c, o, 3); return { ok: true, good: false, text: `${nameOf(o)}이(가) 조금 더 생각해 보겠다고 해요. 사이는 조금 좋아졌어요` }; }
    const until = Math.round(w.clock + 2 * RDAY); m.trade[code] = until; rmOf(o).trade[c.code] = until; setRel(w, c, o, 6); stale(c); stale(o);
    w.news('gov', `🐪 ${wa(nameOf(c))} ${nameOf(o)} 사이에 장삿길이 열렸다`, { country: c.code }, 2);
    return { ok: true, good: true, text: `장삿길이 열렸어요! 이틀 동안 서로의 자원을 절반씩 나눠 써요` };
  }
  if (what === 'war') {
    setRel(w, c, o, -40);
    if (!declareWar(w, c, o)) return { error: '전쟁을 시작할 수 없어요' };
    for (const q of playersOf(w, code)) note(w, q, `${nameOf(c)}이(가) 우리에게 전쟁을 선포했어요. 작전을 정해 두세요`, '⚔️', 3);
    return { ok: true, good: true, text: `${nameOf(o)}에 전쟁을 선포했어요. 두 나라 군대가 며칠에 한 번씩 맞붙어요` };
  }
  const sc = war.att === c.code ? war.score : -war.score, days = (w.clock - war.since) / DAY;
  if (!chance(clamp(0.3 + sc * 0.15 + kind * 0.25 + days / 200, 0.1, 0.95))) return { ok: true, good: false, text: `${nameOf(o)}이(가) 거절했어요. 싸움에서 앞서거나 시간이 지나면 받아들일 거예요` };
  endWar(w, c, o, war, '화친');
  for (const q of playersOf(w, code)) note(w, q, `${nameOf(c)}와(과) 화친했어요. 전쟁이 끝났어요`, '🕊️', 3);
  return { ok: true, good: true, text: '두 나라가 화친했어요. 전쟁이 끝났어요' };
}
const near = (w, a, b) => { const p = capOf(w, a), q = capOf(w, b); return !!(p && q) && kmTo(p.lat, p.lon, q.lat, q.lon) <= REACH[a.era]; };
/** 전쟁이 끝났을 때 (tribes.js endWar): 한동안 서로 치지 않고, 진 나라의 요충지 하나가 이긴 나라로 */
export function warSpoils(w, winner, loser, A, B) {
  const now = Math.round(w.clock);
  for (const [a, b] of [[A, B], [B, A]]) { const m = rmOf(a); m.peace ||= {}; for (const k in m.peace) if (m.peace[k] <= now) delete m.peace[k]; m.peace[b.code] = now + 10 * DAY; }
  if (!winner || !loser) return null;
  const mine = sitesOf(w, loser.code).filter(id => (RES[SITE[id].k].era || 0) <= winner.era);
  if (!mine.length) return null;
  const has = resOf(w, winner, false), id = mine.find(x => !has[SITE[x].k]) || pick(mine);
  realmOf(w).own[id] = { c: winner.code, at: now, fort: 0 };
  stale(winner); stale(loser);
  return SITE[id].n;
}

// ── 이웃 나라들의 움직임 ──
/** 처음 여는 날: 플레이어가 없는 나라 몇은 이미 가까운 요충지를 하나 갖고 있다 (겨룰 상대가 있게) */
function seedRealm(w) {
  const R = realmOf(w);
  if (R.seeded || !nations(w).length) return;
  R.seeded = Math.round(w.clock);
  for (const c of nations(w)) {
    if (playersOf(w, c.code).length || c.pop < 12 || !chance(0.65)) continue;
    const near = SITES.filter(s => !R.own[s.id] && (RES[s.k].era || 0) <= c.era).map(s => ({ s, t: travelMin(w, c, s) })).filter(x => x.t?.ok).sort((a, b) => a.t.km - b.t.km)[0];
    if (near && near.t.km < 3500) R.own[near.s.id] = { c: c.code, at: Math.round(w.clock), fort: 0 };
  }
}
function rivalsDaily(w) {
  const R = realmOf(w), hr = kstHour();
  for (const c of nations(w)) {
    if (c.pop < 12 || c.era < 2 || R.marches.some(m => m.c === c.code)) continue;
    const L = leaderOf(w, c);
    if (!L) continue;
    const mine = sitesOf(w, c.code), hawk = L.amb - L.tr.A;
    // 플레이어가 이끄는 나라는 플레이어에게 맡긴다 (요 사흘 안에 명령을 내렸다면)
    if (playersOf(w, c.code).some(p => p.rl?.last && w.clock - p.rl.last < 3 * RDAY)) continue;
    if (!chance(mine.length ? 0.018 + clamp(hawk, 0, 60) * 0.0005 : 0.06)) continue;
    const has = resOf(w, c, false), power = pwOf(w, c, 0.09);
    const list = [];
    for (const s of SITES) {
      const own = R.own[s.id];
      if (own?.c === c.code || (RES[s.k].era || 0) > c.era) continue;
      const tr = travelMin(w, c, s);
      if (!tr?.ok) continue;
      let v = (has[s.k] ? 1 : 3) / (1 + tr.km / 1200);
      if (own) {
        const o = w.countries[own.c];
        if (!o?.nation) { delete R.own[s.id]; continue; }
        const r = relOf(c, o), war = !!c.wars?.[own.c];
        if (r > 15 || (!war && r > -10 && hawk < 15)) continue;
        const ps = playersOf(w, own.c);
        // 플레이어의 나라: 밤(한국 시각 0~8시)에는 치지 않고, 현실 여덟 시간에 한 번까지
        if (ps.length && (hr < 8 || w.clock - (rmOf(o).hit || -1e12) < 8 * DAY)) continue;
        const ratio = power / Math.max(0.1, pwOf(w, o, 0.08) * guardOf(w, o, own));
        if (ratio < 0.75) continue;
        v *= clamp(ratio, 0.5, 1.6) * (war ? 1.6 : 0.5) * (1 - r / 120);
      }
      list.push({ s, v, own });
    }
    if (!list.length) continue;
    list.sort((a, b) => b.v - a.v);
    const t = weighted(list.slice(0, 4), x => x.v * x.v);
    if (!t) continue;
    const m = launch(w, c, t.s, npcCards(w, c));
    if (!m.error && t.own) rmOf(w.countries[t.own.c]).hit = Math.round(w.clock);
  }
}
/** 날마다: 자원과 정책의 보탬, 이웃의 움직임, 문명 지수 */
export function realmDaily(w) {
  const R = realmOf(w);
  seedRealm(w);
  for (const id of Object.keys(R.own)) if (!SITE[id] || !w.countries[R.own[id].c]?.nation) delete R.own[id];
  const eff = {};
  for (const c of nations(w)) {
    const m = rmOf(c), r = resOf(w, c), n = Math.max(1, c.pop), W = wage(c), s = capOf(w, c);
    m.buffs = m.buffs.filter(b => b.until > w.clock);
    for (const k of Object.keys(m.trade)) if (m.trade[k] <= w.clock) delete m.trade[k];
    stale(c);
    // 정책의 기한이 지나면 지도자가 알아서 정한다 (플레이어는 그날 다시 고를 수 있다)
    if (!m.pol || m.pol.until <= w.clock) setPolicy(w, c, leaderPolicy(w, c), null, null);
    const pol = m.pol.k, tax = Math.max(0, c.taxAvg || 0);
    if (r.gold) c.treasury += W * n * 0.05 * val(r.gold);
    if (s && (r.grain || pol === 'farm') && s.food < s.pop * 40) addFood(s, s.pop * (0.15 * val(r.grain) + (pol === 'farm' ? 0.2 : 0)), { grain: 0.8, veg: 0.2 });
    if (r.spice) c.culturePts = (c.culturePts || 0) + n * 0.3 * val(r.spice);
    if (pol === 'hightax') c.treasury += tax * 0.3;
    if (pol === 'lowtax') c.treasury -= Math.min(Math.max(0, c.treasury), tax * 0.2);
    if (['school', 'wall', 'road', 'doctor', 'invent'].includes(pol)) c.treasury -= Math.min(Math.max(0, c.treasury), Math.max(tax * 0.12, W * n * 0.01));
    if (pol === 'market') c.treasury += W * n * 0.02;
    if (pol === 'feast') { c.culturePts = (c.culturePts || 0) + n * 0.5; if (s) s.food = Math.max(0, s.food - s.pop * 0.08); }
    if (pol === 'envoy' || pol === 'market') for (const o of neighbors(w, c)) if (!c.wars?.[o.code]) setRel(w, c, o, pol === 'envoy' ? 0.7 : 0.35);
    eff[c.code] = { cheer: 0.04 * val(r.spice) + ({ feast: 0.12, lowtax: 0.06 }[pol] || 0), tired: { drill: 0.05, hightax: 0.06 }[pol] || 0, heal: 0.12 * val(r.salt) + (pol === 'doctor' ? 0.3 : 0), why: pol === 'feast' ? '온 나라 잔치' : pol === 'lowtax' ? '세금이 줄어서' : '향긋한 음식', bad: pol === 'drill' ? '고된 훈련' : '무거운 세금' };
  }
  for (const a of w.anns.values()) {
    const e = a.alive && eff[a.country];
    if (!e) continue;
    if (e.cheer && rand() < e.cheer) feel(a, 5, '즐거움', e.why);
    if (e.tired && rand() < e.tired) feel(a, -4, '고단함', e.bad);
    if (e.heal && a.sick > 0 && rand() < e.heal) a.sick *= 0.8;
  }
  rivalsDaily(w);
  for (const c of nations(w)) eventDaily(w, c);
  civDaily(w);
}
function leaderPolicy(w, c) {
  const L = leaderOf(w, c), hand = policyHand(c, Math.floor(w.clock / RDAY));
  const like = { farm: 40, school: 20 + (L?.tr.O ?? 50) * 0.6, lowtax: (L?.tr.A ?? 50) * 0.7, hightax: (L?.amb ?? 50) * 0.6, drill: (L?.amb ?? 50) * 0.8, wall: 20 + (L?.tr.N ?? 50) * 0.6, road: 35, feast: (L?.tr.E ?? 50) * 0.7, market: 40, doctor: 15 + (L?.tr.A ?? 50) * 0.6, invent: (L?.ab.int ?? 50) * 0.7, envoy: (L?.tr.A ?? 50) * 0.6 };
  return hand.sort((a, b) => like[b] - like[a])[0];
}

// ── 화면으로 ──
export function realmOut(w, p) {
  const R = realmOf(w), a = p && w.mainAnn(p), c = a && w.countries[a.country], mine = c?.nation ? c : null, wk = R.week?.base || {};
  seedRealm(w);
  if (nations(w).some(x => !x.rm?.civ)) civDaily(w);
  const ns = nations(w).sort((x, y) => (x.rm?.rank || 99) - (y.rm?.rank || 99));
  const out = {
    now: Math.round(w.clock), scale: SC(w),
    sites: SITES.map(s => { const o = R.own[s.id]; return { id: s.id, c: o?.c || null, f: o?.fort || 0, at: o?.at || null }; }),
    marches: R.marches.map(m => ({ id: m.id, c: m.c, s: m.s, to: m.to, from: m.from, t0: m.t0, t1: m.t1, n: m.army.length, me: !!(p && m.by === p.id) })),
    nations: ns.map(x => {
      const m = rmOf(x), s = capOf(w, x), L = leaderOf(w, x), h = m.hist, d1 = h.filter(q => q[0] <= Math.floor(w.clock / DAY) - 24).at(-1);
      return { c: x.code, name: nameOf(x), pop: x.pop, era: x.era, eraName: ERAS[x.era].name, civ: m.civ || 0, rank: m.rank || 0, parts: m.parts || {}, lv: levelOf(m.civ || 0), up: d1 ? (m.civ || 0) - d1[1] : null, week: wk[x.code] != null ? (m.civ || 0) - wk[x.code] : 0,
        n: sitesOf(w, x.code).length, home: homeKind(x.code), res: resOf(w, x), pw: shown(pwOf(w, x, 0.09)), cap: s ? [s.lat, s.lon] : null, leader: L ? { id: L.id, name: L.name, t: leaderTitle(x) } : null, style: styleOf(w, x).top, wars: Object.keys(x.wars || {}), pol: m.pol?.until > w.clock ? m.pol.k : null, players: playersOf(w, x.code).length };
    }),
    reports: R.reports.filter(r => !mine || r.a === mine.code || r.d === mine.code).slice(-14).reverse(),
    world: R.reports.slice(-8).reverse(),
    lastWeek: R.lastWeek || null, weekEnds: Math.round(((weekNo() + 1) * 7 - 3 - realDay()) * 24 - kstHour()),
  };
  if (!mine) { out.me = null; out.why = a ? '아직 부족 시대예요. 나라가 서면 나랏일이 열려요' : p ? '내 앤이 있으면 나랏일에 나설 수 있어요' : null; return out; }
  eventDaily(w, mine);   // 오늘 일이 아직 안 왔으면 지금 (날이 바뀔 때까지 기다리지 않게)
  const f = flags(w, p), m = rmOf(mine), d = realDay(), age = ageOf(a, w.clock), ev = m.ev;
  const evOut = ev && EVENTS[ev.k] && (!ev.done || w.clock - ev.at < RDAY) && (!ev.o || w.countries[ev.o]?.nation) ? { k: ev.k, icon: EVENTS[ev.k].icon, t: EVENTS[ev.k].t, q: fixJosa(EVENTS[ev.k].q(mine, ev.o && w.countries[ev.o])), opts: Object.entries(EVENTS[ev.k].o).map(([k, x]) => ({ k, t: x[0], d: x[1] })), done: !!ev.done, pick: ev.pick || null, res: ev.res || null, by: ev.by || null, left: Math.max(0, Math.round((ev.until - w.clock) / SC(w))) } : null;
  const mods = modsOf(w, mine);
  out.me = {
    c: mine.code, title: titleOf(w, a), ruler: f.ruler, fl: f.f.fl, max: f.max, next: f.next == null ? null : Math.ceil(f.next / SC(w)), win: f.f.win || 0, keep: f.f.keep || 0, orders: f.f.n || 0,
    ann: { id: a.id, name: a.name, ok: age >= 18 && age <= 50 && !a.travel && !a.preg && (a.sick || 0) < 0.5, why: age < 18 ? '아직 어려요' : age > 50 ? '나이가 많아 남아요' : a.travel ? '지금 멀리 나가 있어요' : a.preg ? '아기를 기다리고 있어요' : (a.sick || 0) >= 0.5 ? '몸이 아파요' : null },
    reach: Object.fromEntries(SITES.map(s => { const t = travelMin(w, mine, s); return [s.id, t ? [t.km, t.ok ? (!f.f.n && !R.own[s.id] ? 1 : t.min) : 0] : [0, 0]]; })),
    odds: Object.fromEntries(SITES.filter(s => R.own[s.id] && R.own[s.id].c !== mine.code).map(s => { const o = w.countries[R.own[s.id].c]; return [s.id, o?.nation ? shown(pwOf(w, o, 0.08) * guardOf(w, o, R.own[s.id])) : 0]; })),
    def: cardsOk(m.def) ? m.def : null, defBy: m.defBy || null,
    pol: { hand: policyHand(mine, d), k: m.pol?.until > w.clock ? m.pol.k : null, by: m.pol?.by || null, mine: m.pol?.rd === d ? m.pol.votes?.[p.id] || null : null, votes: m.pol?.rd === d ? Object.values(m.pol.votes || {}).length : 0 },
    ev: evOut, rel: Object.fromEntries(Object.entries(mine.drel || {}).filter(([k]) => w.countries[k]?.nation).map(([k, v]) => [k, Math.round(v)])), wars: Object.entries(mine.wars || {}).map(([k, x]) => ({ c: k, name: x.name, score: x.att === mine.code ? x.score : -x.score, battles: x.battles, since: x.since })),
    trade: Object.fromEntries(Object.entries(m.trade).filter(([, t]) => t > w.clock).map(([k, t]) => [k, Math.round((t - w.clock) / SC(w) / 60)])), near: ns.filter(o => o !== mine && near(w, mine, o)).map(o => o.code),
    hist: m.hist.slice(-84), mods: Object.fromEntries(Object.entries(mods).map(([k, v]) => [k, Math.round((v - 1) * 100)])), buffs: m.buffs.filter(b => b.until > w.clock).map(b => ({ n: b.n, k: b.k, v: Math.round(b.v * 100), h: Math.round((b.until - w.clock) / SC(w) / 60) })), stars: 10 - (f.f.sd === d ? f.f.sn : 0),
  };
  return out;
}
/** '내 앤' 탭과 단추에 보일 한 줄 */
export function realmBrief(w, p) {
  const a = w.mainAnn(p), c = a && w.countries[a.country];
  if (!c?.nation) return null;
  const f = flags(w, p), m = rmOf(c), d = realDay();
  return { c: c.code, fl: f.f.fl, max: f.max, civ: m.civ || 0, rank: m.rank || 0, of: nations(w).length, pol: !(m.pol?.rd === d && m.pol.votes?.[p.id]), ev: !!(m.ev && !m.ev.done), out: realmOf(w).marches.filter(x => x.c === c.code).length, inc: realmOf(w).marches.filter(x => x.to === c.code).length, n: sitesOf(w, c.code).length };
}
