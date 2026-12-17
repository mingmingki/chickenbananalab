// 예측 대결: 부족 습격 · 나라 전쟁 · 내 마을 가을걷이(풍년·평년·흉년)의 결과를 플레이어들이 맞힌다.
//  · 습격 채비가 시작되면(planRaid) "누가 이길까?" 판이 열리고, 습격 30분(게임) 전에 닫힌다. 결과가 나오면 맞힌 사람에게 '예언' 점수.
//  · 전쟁이 선포되면 하루(게임) 동안 "어느 나라가 이길까? / 승자 없이 강화" 판이 열린다.
//  · 한 번에 열린 판은 6개까지 — 플레이어가 사는 땅의 판이 먼저. 그 땅 플레이어에게는 판이 열렸다고 알린다.
import { award } from './achieve.js';
import { fixJosa } from './util.js';

const MAX_OPEN = 6;
const KEEP = 40;

function landHasPlayer(world, code) {
  for (const p of Object.values(world.players)) { const a = world.mainAnn(p); if (a && a.country === code) return true; }
  return false;
}

/** 판을 연다. o: { key, kind, country, title, icon, opts:[{k,t}], closes } */
export function openBet(world, o) {
  world.bets = world.bets || [];
  if (world.bets.some(b => b.key === o.key)) return null;
  const now = world.clock;
  const open = world.bets.filter(b => !b.result && !b.void && b.closes > now);
  const mine = landHasPlayer(world, o.country);
  if (open.length >= MAX_OPEN && !mine) return null;
  if (open.length >= MAX_OPEN) {   // 플레이어 없는 땅의 판 하나를 일찍 닫는다
    const drop = open.find(b => !landHasPlayer(world, b.country));
    if (drop) drop.closes = now; else return null;
  }
  const b = { id: 'b' + world.newId(), key: o.key, kind: o.kind, country: o.country, title: fixJosa(o.title), icon: o.icon || '⚔️', opts: o.opts.map(x => ({ k: x.k, t: fixJosa(x.t) })), at: Math.round(now), closes: Math.round(o.closes), picks: {}, result: null };
  world.bets.push(b);
  if (world.bets.length > KEEP) world.bets.splice(0, world.bets.length - KEEP);
  // 그 땅에 사는 플레이어에게 알린다
  for (const p of Object.values(world.players)) {
    const a = world.mainAnn(p);
    if (a && a.country === o.country) world.pushNote(p, { t: Math.round(now), ann: null, name: null, text: `판이 열렸다 — ${b.title} (소식 탭에서 맞혀 보세요)`, icon: '🎯', lvl: 1, bet: b.id });
  }
  return b;
}

/** 플레이어가 고른다 */
export function pickBet(world, p, id, k) {
  const b = (world.bets || []).find(x => x.id === id);
  if (!b) return { error: '없는 판이에요' };
  if (b.result || b.void || world.clock >= b.closes) return { error: '이미 닫힌 판이에요' };
  if (!b.opts.some(o => o.k === k)) return { error: '없는 선택이에요' };
  b.picks[p.id] = k;
  return { ok: true };
}

/** 결과가 나왔다 */
export function resolveBet(world, key, k) {
  const b = (world.bets || []).find(x => x.key === key && !x.result && !x.void);
  if (!b) return;
  b.result = k; b.done = Math.round(world.clock);
  const label = b.opts.find(o => o.k === k)?.t || k;
  for (const [pid, pk] of Object.entries(b.picks)) {
    const p = world.players[pid];
    if (!p) continue;
    const o = p.oracle || (p.oracle = { ok: 0, n: 0, streak: 0, best: 0 });
    o.n++;
    if (pk === k) {
      o.ok++; o.streak++; o.best = Math.max(o.best, o.streak);
      world.pushNote(p, { t: b.done, ann: null, name: null, text: `예측 적중! ${b.title} → ${label}${o.streak >= 2 ? ` (${o.streak}연속)` : ''}`, icon: '🎯', lvl: 2, bet: b.id });
      if (o.ok >= 5) award(world, p, 'oracle5');
      if (o.streak >= 3) award(world, p, 'oracle3');
    } else {
      o.streak = 0;
      world.pushNote(p, { t: b.done, ann: null, name: null, text: `예측이 빗나갔다 — ${b.title} → ${label}`, icon: '🎲', lvl: 1, bet: b.id });
    }
  }
}
/** 판이 깨졌다 (습격이 없던 일이 됨 등) */
export function voidBet(world, key) {
  const b = (world.bets || []).find(x => x.key === key && !x.result && !x.void);
  if (b) { b.void = true; b.done = Math.round(world.clock); }
}
/** 오래 결과가 안 난 판은 정리 */
export function betsDaily(world) {
  for (const b of world.bets || []) if (!b.result && !b.void && world.clock - b.closes > 1440 * 6) { b.void = true; b.done = Math.round(world.clock); }
}

export function betsOut(world, p) {
  const now = world.clock;
  const out = b => {
    const n = Object.keys(b.picks).length;
    const share = Object.fromEntries(b.opts.map(o => [o.k, n ? Math.round(Object.values(b.picks).filter(x => x === o.k).length / n * 100) : 0]));
    return { id: b.id, kind: b.kind, icon: b.icon, title: b.title, country: b.country, opts: b.opts, at: b.at, closes: b.closes, open: !b.result && !b.void && b.closes > now, result: b.result, void: !!b.void, done: b.done || null, n, share, mine: p ? b.picks[p.id] || null : null };
  };
  const list = (world.bets || []).slice().reverse();
  return {
    open: list.filter(b => !b.result && !b.void && b.closes > now).map(out),
    waiting: list.filter(b => !b.result && !b.void && b.closes <= now).slice(0, 4).map(out),
    done: list.filter(b => b.result).slice(0, 6).map(out),
    me: p?.oracle || { ok: 0, n: 0, streak: 0, best: 0 },
  };
}
