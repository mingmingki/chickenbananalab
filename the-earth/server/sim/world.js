// 세계: 시계(1년 1월 1일 0시에서 시작), 나라, 정착지, 건물, 회사, 앤, 플레이어
import { onLifeEvent, dailyAchievements, award } from './achieve.js';
import { challengeHourly } from './challenge.js';
import { startFirstDay, firstDayTick } from './firstday.js';
import { seasonDaily, funeral, natureOut } from './seasons.js';
import { betsDaily } from './bets.js';
import { seasonOf } from './thoughts.js';
import { randomUUID } from 'node:crypto';
import { clamp, rand, pick, chance, gauss, ageOf, dateOf, fmtDate, localHour, YEAR, DAY, LIFE, LIFE_DAYS, LIFE_K, ga, neun, reul, wa, ida, fixJosa } from './util.js';
import { ERAS, DISCOVERIES, BUILDINGS, PUBLIC, JOBS, GOALS, HOME_BY_ERA, SETTLEMENT_LEVELS, INDUSTRIES, SCHOOLS, EDU_NAMES, SHIFTS } from './data.js';
import { makeAnn, makeBaby, remember, think, feel, lifeEvent, ageStage, STAGE_NAMES, TRAIT_NAMES, ABILITY_NAMES, deriveValues, deriveGoals, styleOf } from './ann.js';
import { makeSettlement, placeBuilding, removeBuilding, updateSettlementLevel, plazaPoint, CELL, siteFeatures, ensureSite, buildRule, doorPoint } from './settlement.js';
import { updateAnn, nightlyReview, ACTS, isAvailable, shiftOf } from './mind.js';
import { rel, decayRelations, breakUp, opinionText, updateKind, confessYes, confessNo, proposeNo } from './social.js';
import { consult, askTick, askDaily, loansDaily, asksOut } from './dilemma.js';
import { engage, wedding, honeymoon, cohabit, romanceDaily } from './romance.js';
import { setKidPlan, startLeave, leaveDaily, onLeave, retire, enlist, draftDaily, armyDaily, discharge } from './life.js';
import { dietDaily, pantryDaily, kitchenDaily, foodOut, diet, healthTarget } from './food.js';
import { catchDaily, chronicDaily, spreadDaily, illName, illOut, recovered } from './illness.js';
import { mediaDaily, mediaOut, starOut } from './media.js';
import { faithDaily, religionDaily, faithOut, religionOut } from './religion.js';
import { seedVillage, villageDaily, migrateStart } from './village.js';
import { seedLand, seedWorld, tribesDaily, nationsDaily, migrateTribes, migrateEarlyEconomy, tribesOut, tribeOfA, tribeOfS, tribeLabel, leaderTitle, titleOf, learn, knows, EARLY_TECH, landName, liveTribes } from './tribes.js';
import { companyDaily, considerPromotion, jobTitle, leaveJob, foundPublic, dailyCost, wageBase, setJob, assignContractor, siteName, hasConstruction, fullDayPay, annualOf } from './economy.js';
import { childName, givenOf, familyName } from './names.js';
import { runEvents, rollWeather } from './events.js';
import { syncRoads, hallDepts, planRoadWorks, roadProgress, ROAD_GRADES } from './infra.js';
import { startDemolition, finishDemolition } from './demolition.js';
import { trafficDaily, busTick, projectDone, vehicleMode, isWaiting } from './traffic.js';
import { safetyDaily, safetyTick, fireOut } from './safety.js';
import { livingDaily, pensionDaily, book, ledgerOut, monthNet } from './budget.js';
import { getCountry, randomLandPoint, seaNear } from '../geo.js';
import { RELATION_NAMES, SKILLS } from './data.js';
import { popTarget } from './capacity.js';
import { joyHourly } from './joy.js';
import { realmTick, realmDaily, modsOf, civOut } from './realm.js';
import { lifeCard, closeLife, applyLegacy } from './lifecard.js';
import { createDaily, cultureMood, pruneCreations, creationsOf, townCulture } from './culture.js';

const PLAYER_COLORS = ['#ff6b6b', '#4dabf7', '#ffd43b', '#69db7c', '#da77f2', '#ff922b', '#3bc9db', '#f783ac', '#a9e34b', '#9775fa', '#ffa8a8', '#74c0fc'];
// 한 계정(플레이어)에 앤은 한 명. 그 앤이 세상을 떠나면 아이·손주 중 한 명으로 대를 잇거나 새로 태어난다
export const MAX_ANNS_PER_PLAYER = 1;

export class World {
  constructor(meta = {}) {
    this.id = meta.id || 's1';
    this.name = meta.name || '제1서버';
    this.created = meta.created || Date.now();
    this.timeScale = meta.timeScale || 24;
    this.clock = meta.clock || 0;
    this.nextIdV = meta.nextIdV || 1;
    this.worldSeeded = meta.worldSeeded || 0;
    this.seededFor = meta.seededFor || 0;
    this.popTarget = popTarget();   // 이 서버의 메모리로 감당할 세계 인구 (capacity.js)
    this.alivePop = 0;
    this.countries = {};
    this.settlements = new Map();
    this.buildings = new Map();
    this.companies = new Map();
    this.anns = new Map();
    this.players = {};
    this.events = [];
    this.chat = [];
    this.creations = new Map();   // 앤들이 지은 노래·이야기·놀이… (culture.js)
    this.bets = [];               // 예측 대결 (bets.js)
    this.lifeV = 2;               // 압축된 인생 (util.js LIFE)
    this.nextEventId = 1;
    this.lastDay = Math.floor(this.clock / DAY);
    this.resetDirty();
    this.dfCache = new Map();
    this._bySid = new Map();
    this.residentsStamp = -1;
  }

  resetDirty() {
    this.dirtySettlements = new Set();
    this.dirtyBuildings = new Set();
    this.removedBuildings = new Set();
    this.dirtyCompanies = new Set();
    this.dirtyAnnMeta = new Set();
    this.dirtyAct = new Set();
    this.dirtyDetail = new Set();
    this.dirtyCountries = new Set();
    this.newEvents = [];
    this.newChat = [];
    this.newNotes = [];
  }

  newId() { return this.nextIdV++; }

  // ── 기록 ──
  news(kind, text, refs = {}, imp = 1) {
    const e = { id: this.nextEventId++, t: Math.round(this.clock), kind, text: fixJosa(text), anns: refs.anns || [], country: refs.country || null, sid: refs.sid || null, imp };
    this.events.push(e);
    if (this.events.length > 500) this.events.splice(0, this.events.length - 500);
    this.newEvents.push(e);
    return e;
  }
  /** 나이 먹는 속도가 바뀌기 전의 저장본: 모두의 나이가 그대로이도록 태어난 때·연대기 등을 지금 쪽으로 당긴다 (한 번만) */
  migrateLife() {
    if ((this.lifeV || 1) >= 2) return;
    const now = this.clock, k = LIFE_K;
    const mv = t => (t == null ? t : Math.round(now - (now - t) * k));
    const ahead = t => (t == null || t <= now ? t : Math.round(now + (t - now) * k));
    for (const a of this.anns.values()) {
      const span = (a.alive ? now : (a.died ?? now)) - a.born;
      if (!a.alive && a.died != null) a.died = mv(a.died);
      a.born = Math.round((a.alive ? now : (a.died ?? now)) - span * k);
      for (const f of ['wedAt', 'lastBirth']) if (a[f] != null) a[f] = mv(a[f]);
      for (const l of a.life || []) l.t = mv(l.t);
      for (const ch of a.chronic || []) if (ch.since != null) ch.since = mv(ch.since);
      if (a.pet?.since != null) a.pet.since = mv(a.pet.since);
      if (a.preg) a.preg.due = ahead(a.preg.due);
      if (a.leave) { a.leave.until = ahead(a.leave.until); a.leave.from = Math.min(ahead(a.leave.from), a.leave.until); }
      if (a.army) { a.army.until = ahead(a.army.until); if (a.travel?.kind === 'army') a.travel.until = a.army.until; }
      for (const f of ['lastFound', 'noMigrateUntil', 'retireAfter', 'gapYear', 'armyAsk', 'indepWait']) if (a[f] > now) a[f] = ahead(a[f]);
      if (a.kidPlan) a.kidPlan.until = ahead(a.kidPlan.until);
    }
    for (const c of Object.values(this.countries)) if (c.nextElection > now) c.nextElection = ahead(c.nextElection);
    this.lifeV = 2;
  }
  /** 일주일에 한 번: 오래전에 세상을 떠난 이름 없는 사람은 세계에서 지운다 (메모리·첫 화면 크기)
   *  남기는 사람: 플레이어 앤의 집안(조상·후손), 살아 있는 사람의 부모·배우자·자녀, 집·회사 주인, 지도자·족장, 이름난 사람, 최근에 떠난 사람 */
  pruneDead() {
    const now = this.clock;
    const keep = new Set();
    for (const p of Object.values(this.players)) {
      const q = [...(p.anns || [])], seen = new Set();
      while (q.length && seen.size < 4000) {
        const id = q.shift(); if (seen.has(id)) continue; seen.add(id); keep.add(id);
        const a = this.anns.get(id); if (!a) continue;
        for (const k of a.kids || []) q.push(k);
        for (const pa of a.parents || []) { keep.add(pa); const g = this.anns.get(pa); for (const gg of g?.parents || []) keep.add(gg); }
      }
    }
    for (const a of this.anns.values()) if (a.alive) { for (const id of a.parents) keep.add(id); if (a.spouse) keep.add(a.spouse); for (const id of a.kids) keep.add(id); }
    for (const b of this.buildings.values()) if (b.owner != null) keep.add(b.owner);
    for (const co of this.companies.values()) { if (co.ceo != null) keep.add(co.ceo); if (co.founder != null) keep.add(co.founder); }
    for (const c of Object.values(this.countries)) { if (c.leader != null) keep.add(c.leader); if (c.nation?.founder != null) keep.add(c.nation.founder); for (const t of Object.values(c.tribes || {})) if (t?.chief != null) keep.add(t.chief); }
    const gone = [];
    for (const a of this.anns.values()) {
      if (a.alive || keep.has(a.id) || a.owner || now - (a.died ?? now) < LIFE * 6) continue;
      if ((a.fame || 0) >= 40 || (a.discoveries || []).length) continue;
      gone.push(a.id);
    }
    if (!gone.length) return 0;
    const g = new Set(gone);
    for (const id of gone) this.anns.delete(id);
    for (const a of this.anns.values()) if (a.rels) for (const id in a.rels) if (g.has(+id)) delete a.rels[id];
    return gone.length;
  }
  /** 하루에 한 번: 오늘 세상에서 가장 웃기거나 극적인 장면 하나를 골라 모두에게 */
  bestScene() {
    const since = this.clock - DAY;
    const W = { funny: 6, drama: 7, war: 4, tech: 4, town: 2, art: 3, death: 2, family: 1, social: 2, disaster: 3 };
    let best = null, bs = -1;
    for (let i = this.events.length - 1; i >= 0; i--) {
      const e = this.events[i];
      if (e.t < since) break;
      if (e.kind === 'best' || W[e.kind] == null || this.bestSeen?.includes(e.id)) continue;
      const own = e.anns?.some(id => this.anns.get(id)?.owner) ? 3 : 0;
      const sc = W[e.kind] + e.imp * 1.5 + own + rand() * 3;
      if (sc > bs) { bs = sc; best = e; }
    }
    if (!best || bs < 6) return;
    this.bestSeen = [...(this.bestSeen || []), best.id].slice(-20);
    const text = best.text.replace(/^\S+\s/, '');
    this.news('best', `🎬 오늘의 명장면 — ${text}`, { anns: best.anns, country: best.country, sid: best.sid }, 3);
    for (const p of Object.values(this.players)) if (p.anns?.length) this.pushNote(p, { t: Math.round(this.clock), ann: best.anns?.[0] ?? null, name: null, text: `오늘의 명장면 — ${text}`, icon: '🎬', lvl: 1, best: true });
  }
  /** 플레이어 알림함 (다시 들어왔을 때 요약, 실시간 알림, 푸시) */
  pushNote(p, n) {
    (p.inbox = p.inbox || []).push(n);
    if (p.inbox.length > 150) p.inbox.splice(0, p.inbox.length - 150);
    this.newNotes.push({ pid: p.id, ...n });
  }
  onLifeEvent(a, text, icon) { onLifeEvent(this, a, text, icon); }
  // ── 갈림길 (dilemma.js) · 연애와 결혼 (romance.js) · 인생의 제도 (life.js) ──
  consult(a, id, d) { return consult(this, a, id, d); }
  asksOut(p) { return asksOut(this, p); }
  acceptConfession(a, b) { confessYes(this, a, b); }
  rejectConfession(a, b) { confessNo(this, a, b); }
  engage(a, b) { engage(this, a, b); }
  acceptProposal(a, b) { engage(this, a, b); }
  rejectProposal(a, b) { proposeNo(this, a, b, true); }
  breakUp(a, b, divorce) { breakUp(this, a, b, divorce); }
  cohabit(a, b) { return cohabit(this, a, b); }
  honeymoon(a, where, days) { honeymoon(this, a, where, days); }
  setKidPlan(a, want, years) { setKidPlan(this, a, want, years); }
  startLeave(a, why, days, delay) { startLeave(this, a, why, days, delay); }
  retire(a) { retire(this, a); }
  enlist(a) { enlist(this, a); }
  chatter(a, b, line) {
    const c = { t: Math.round(this.clock), a: a.id, b: b.id, sid: a.sid, line: fixJosa(line) };
    this.chat.push(c);
    if (this.chat.length > 120) this.chat.shift();
    this.newChat.push(c);
  }

  // ── 조회 도우미 ──
  residents(sid) {
    if (this.residentsStamp !== this.clock) this.rebuildResidents();
    return this._bySid.get(sid) || [];
  }
  rebuildResidents() {
    this._bySid.clear();
    for (const a of this.anns.values()) {
      if (!a.alive || a.travel) continue;
      let arr = this._bySid.get(a.sid);
      if (!arr) this._bySid.set(a.sid, (arr = []));
      arr.push(a);
    }
    this.residentsStamp = this.clock;
  }
  prod(a) { return ERAS[this.countries[a.country].era].prod; }
  findCivic(s, type) {
    for (const id of s.buildings) { const b = this.buildings.get(id); if (b && b.type === type && b.done) return b; }
    return null;
  }
  findWork(s, type) { return this.findCivic(s, type); }
  /** 주인 없는(공동체·공공) 미완성 건물 */
  communitySite(s) {
    let best = null;
    for (const id of [...s.buildings, ...(s.works || [])]) {
      const b = this.buildings.get(id);
      if (!b || b.done || b.owner != null || (b.infra && b.contractor)) continue;
      if (!best || b.type === 'campfire' || b.started < best.started) best = b;
    }
    return best;
  }
  companyCount(sid) { let n = 0; for (const co of this.companies.values()) if (co.sid === sid && !co.dead && !co.pub) n++; return n; }
  campfireOf(s) {
    for (const id of s.buildings) { const b = this.buildings.get(id); if (b && (b.type === 'campfire' || b.type === 'hall')) return b; }
    return null;
  }
  constructionSite(s, a) {
    let best = null, bs = -Infinity;
    for (const id of [...s.buildings, ...(s.works || [])]) {
      const b = this.buildings.get(id);
      if (!b || b.done || isWaiting(this, b)) continue;
      const def = BUILDINGS[b.type] || { kind: 'civic' };
      let sc = (def.kind === 'civic' ? 30 : def.kind === 'work' ? 20 : 10) + (b.budget > 0 ? 15 : 0) + (this.clock - b.started) / DAY;
      if (a && b.owner === a.id) sc += 50;
      sc -= Math.hypot(b.x - (a?.x || 0), b.z - (a?.z || 0)) / 100;
      if (sc > bs) { bs = sc; best = b; }
    }
    return best;
  }

  // ── 집 ──
  moveHome(a, b) {
    if (a.home === b.id) return;
    this.leaveHome(a);
    b.res.push(a.id);
    a.home = b.id;
    this.dirtyAnnMeta.add(a.id);
  }
  leaveHome(a) {
    const old = a.home && this.buildings.get(a.home);
    if (old) old.res = old.res.filter(id => id !== a.id);
    a.home = null;
    this.dirtyAnnMeta.add(a.id);
  }

  onRoadProgress(b) { roadProgress(this, b); }
  onBuilt(b, builder = null) {
    const def = BUILDINGS[b.type];
    const s = this.settlements.get(b.sid);
    this.dirtyBuildings.add(b.id);
    if (b.type === 'demolish') { finishDemolition(this, b); return; }
    if (b.burnt) { b.burnt = false; b.fire = null; }
    if (b.infra) roadProgress(this, b);
    // 현장 사람들: 준공을 함께 맞는다
    if (b.contractor) {
      const co = this.companies.get(b.contractor);
      const months = Math.max(1, Math.round((this.clock - (b.started || this.clock)) / (DAY * 30)));
      if (co) {
        co.sites = (co.sites || []).filter(id => id !== b.id);
        for (const id of co.emp) {
          const e = this.anns.get(id);
          if (!e || e.job?.site !== b.id) continue;
          e.job.site = null;
          if (b.project) lifeEvent(this, e, `${b.name} 완료 — 실제 ${Math.round(b.mh || 0)}인시`, b.type === 'signal' ? '🚦' : '🚏');
          else if (b.work >= 800) {
            lifeEvent(this, e, `'${siteName(this, b)}' 준공 — ${months}개월 만에`, '🏗️');
            remember(this, e, `우리가 지은 ${b.name}이(가) 드디어 완공되었다`, 6, 0.8, [], 'work');
            feel(e, 14, '뿌듯함', b.name);
            if (chance(0.5)) think(this, e, pick([`${b.name}… 내 손으로 올린 건물이다.`, '저 건물을 볼 때마다 생각나겠지.', '다음 현장은 어디려나.']));
          }
          this.dirtyAnnMeta.add(e.id);
        }
        if (b.work >= (def.kind === 'home' ? 20000 : 3000)) this.news('build', `🏁 ${co.name}이(가) '${siteName(this, b)}'을(를) ${months}개월 만에 준공했다`, { sid: b.sid, country: s.country }, 1);
      }
    }
    const cty = this.countries[s.country];
    if (b.project) { projectDone(this, b); return; }
    if (b.infra) {
      const months = Math.max(1, Math.round((this.clock - (b.started || this.clock)) / (DAY * 30)));
      this.news('build', `🛣️ ${s.name} '${b.name}' 공사가 ${months}개월 만에 끝났다 — 이제 ${ROAD_GRADES[b.grade].name}`, { sid: b.sid, country: s.country }, 1);
      this.first(cty, 'road:' + b.grade, `첫 ${ROAD_GRADES[b.grade].name} — ${s.name} ${b.name.split(' ')[0]}`, '🛣️');
      for (const a of this.residents(s.id)) if (chance(0.15)) remember(this, a, `${b.name.split(' ')[0]}이(가) ${ROAD_GRADES[b.grade].name}(으)로 새로 단장됐다`, 2, 0.4, [], 'town');
      return;
    }
    if (b.type === 'campfire') this.first(cty, 'fire', `${s.name}에 첫 불을 피웠다`, '🔥');
    if (def.kind === 'home') this.first(cty, 'home:' + b.type, `첫 ${def.name}이(가) ${s.name}에 세워졌다`, '🏠');
    if (PUBLIC[b.type] || ['seodang', 'school', 'middle', 'high', 'university', 'kinder', 'clinic', 'market', 'hall'].includes(b.type)) this.first(cty, 'bld:' + b.type, `첫 ${def.name} — ${s.name}`, '🏛️');
    if (def.kind === 'home') {
      const owner = b.owner && this.anns.get(b.owner);
      if (owner && owner.alive) {
        const family = [owner, owner.spouse && this.anns.get(owner.spouse), ...owner.kids.map(id => this.anns.get(id)).filter(k => k && ageOf(k, this.clock) < 19)];
        for (const m of family) if (m && m.alive && m.sid === b.sid) this.moveHome(m, b);
        const how = { hut: '나뭇가지와 흙으로 손수 움집을 지었다', cottage: '흙벽돌을 찍어 쌓고 짚을 얹어 초가집을 지었다', house: '구운 벽돌을 쌓고 기와를 올려 기와집을 지었다', brickhouse: '붉은 벽돌로 2층 벽돌집을 지었다' }[b.type] || `${reul(def.name)} 완성했다`;
        const helpers = (b.helpers || []).map(id => this.anns.get(id)).filter(x => x && x.alive && x.id !== owner.id && x.id !== owner.spouse);
        remember(this, owner, `${how}${helpers.length ? ` — ${helpers.slice(0, 3).map(x => x.name).join(', ')}이(가) 품앗이로 도와주었다` : ''}`, 7, 0.9, helpers.map(x => x.id), 'home');
        lifeEvent(this, owner, `${def.name} 완공${helpers.length ? ` (이웃 ${helpers.length}명의 품앗이)` : ''}`, '🏠');
        for (const h of helpers) { const r = rel(owner, h), rh = rel(h, owner); r.a = clamp(r.a + 6, -100, 100); rh.a = clamp(rh.a + 3, -100, 100); remember(this, h, `${owner.name}네 ${def.name} 짓는 일을 도왔다`, 3, 0.5, [owner.id], 'home'); }
        feel(owner, 20, '뿌듯함', def.name);
        think(this, owner, pick(['드디어 내 집이다!', '비바람 걱정 없이 잘 수 있겠다.', '이 집에서 행복하게 살자.']));
      }
    } else if (def.kind === 'civic' || def.kind === 'work') {
      if (b.type !== 'campfire') this.news('build', `🏗️ ${s.name}에 ${b.name}${b.name.endsWith(def.name) ? '' : `(${def.name})`}이(가) 완공되었다`, { sid: s.id, country: s.country }, def.kind === 'civic' ? 1 : 0);
      else this.news('build', `🔥 ${s.name}에 첫 모닥불이 피어올랐다`, { sid: s.id, country: s.country }, 1);
      if (builder) remember(this, builder, `${b.name} 건설을 마무리했다`, 4, 0.5, [], 'work');
    }
    updateSettlementLevel(this, s);
  }

  /** 나라의 '처음' — 문명이 어떻게 시작되었는지가 나라의 연대기에 남는다 */
  first(c, key, text, icon = '✨') {
    if (!c) return false;
    c.firsts = c.firsts || {};
    if (c.firsts[key]) return false;
    c.firsts[key] = Math.round(this.clock);
    text = fixJosa(text);
    c.history.push({ t: Math.round(this.clock), text, icon });
    if (c.history.length > 80) c.history.splice(0, c.history.length - 80);
    this.news('first', `${icon} ${c.name} 최초: ${text}`, { country: c.code }, 2);
    this.dirtyCountries.add(c.code);
    return true;
  }

  achieveGoal(a, g) {
    if (g.done) return;
    g.done = true; g.at = Math.round(this.clock);
    remember(this, a, `꿈을 이루었다: ${g.text}`, 10, 1, [], 'goal');
    lifeEvent(this, a, `꿈을 이룸 — ${g.text}`, GOALS[g.k]?.icon || '🌟');
    feel(a, 40, '환희', g.text);
    think(this, a, `'${g.text}'… 정말로 이뤄냈다. 다음 꿈은 뭘까?`);
    a.conf = clamp(a.conf + 15);
    this.news('goal', `🌟 ${ga(a.name)} 평생의 꿈 '${g.text}'을(를) 이루었다`, { anns: [a.id], country: a.country }, 2);
  }

  // ── 기술 ──
  addTech(c, pts, src = 'etc') {
    if (c.nation && src !== 'realm') pts *= modsOf(this, c).tech;   // 자원과 정책의 보탬 (realm.js)
    c.tech += pts;
    if (this.techSrc) this.techSrc[src] = (this.techSrc[src] || 0) + pts;
    // 기술 수치는 거의 매 순간 조금씩 오른다: 화면에는 15초마다 한 번만 (나라가 많으면 매 틱 보내기엔 크다)
    (this._techDirty || (this._techDirty = new Set())).add(c.code);
  }
  /** 발견 시도: 시대 안에서 기술이 쌓일수록 발견 확률이 올라간다 (발견이 시대 전체에 고르게 퍼지도록) */
  tryDiscovery(a, forced = null, opts = {}) {
    const c = this.countries[a.country];
    const tribe = c.nation ? null : (opts.tribe || tribeOfA(this, a));
    let d;
    if (forced) {
      if (tribe ? (tribe.known || []).includes(forced) : c.discoveries.includes(forced)) return;
      d = forced;
    } else if (c.era <= 1 && c.tribes) {
      // 원시·농경: 아는 것을 바탕으로만 (나무를 다룰 줄 알아야 흙벽을 쌓는다)
      const known = tribe ? tribe.known || [] : c.discoveries;
      const left = Object.keys(EARLY_TECH).filter(x => !known.includes(x) && EARLY_TECH[x].req.every(r => known.includes(r)));
      if (!left.length) return;
      d = pick(left);
    } else {
      const list = DISCOVERIES[c.era] || [];
      const left = list.filter(d => !c.discoveries.includes(d));
      if (!left.length) return;
      const cur = ERAS[c.era].tech, nxt = ERAS[c.era + 1]?.tech ?? cur * 2 + 1000;
      const progress = (c.tech - cur) / (nxt - cur);
      const made = list.length - left.length;
      if (progress < made / list.length * 0.9 && !chance(0.15)) return;
      // 원시 시대의 첫 발견은 언제나 불
      d = left.includes('불의 사용') ? '불의 사용' : pick(left);
    }
    const firstInLand = !c.discoveries.includes(d);
    if (c.tribes) learn(this, c, tribe, d); else c.discoveries.push(d);
    const next = ERAS[c.era + 1];
    const bonus = next ? (next.tech - ERAS[c.era].tech) * 0.015 : 800;
    this.addTech(c, firstInLand ? bonus : bonus * 0.3, 'discovery');
    const early = EARLY_TECH[d];
    const who = tribe ? `${tribeLabel(tribe)}의 ` : `${c.name}의 `;
    const credit = opts.chief ? ` (족장 ${opts.chief.name}이(가) 북돋운 덕분)` : '';
    a.fame = clamp(a.fame + 25, 0, 100);
    a.rep = clamp(a.rep + 10, -100, 100);
    a.discoveries = [...(a.discoveries || []), d];
    remember(this, a, `'${d}'을(를) 발견했다!`, 10, 1, [], 'discovery');
    lifeEvent(this, a, `'${d}' 발견`, '💡');
    feel(a, 35, '환희', d);
    think(this, a, pick([`유레카! ${d}… 이걸로 세상이 달라질 거야.`, `됐다! 드디어 ${reul(d)} 알아냈어!`]));
    const g = a.goals.find(g => g.k === 'knowledge' && !g.done);
    if (g) this.achieveGoal(a, g);
    const [howMain, howTail] = (early?.how || '').split(' — ');
    if (early) this.news('tech', `${early.icon} ${who}${ga(a.name)} ${howMain}을(를) 알아냈다${howTail ? ' — ' + howTail : ''}${credit}`, { anns: [a.id], country: c.code, sid: a.sid }, firstInLand ? 3 : 2);
    else this.news('tech', `💡 ${who}${ga(a.name)} '${d}'을(를) 발견했다`, { anns: [a.id], country: c.code }, 3);
    c.history.push({ t: Math.round(this.clock), text: `'${d}' ${firstInLand ? '발견' : '터득'} — ${tribe ? tribeLabel(tribe) + ' ' : ''}${a.name}`, icon: early?.icon || '💡' });
    if (opts.chief) { remember(this, opts.chief, `우리 부족의 ${ga(a.name)} '${d}'을(를) 알아냈다. 족장으로서 뿌듯하다`, 6, 0.7, [a.id], 'discovery'); opts.chief.rep = clamp(opts.chief.rep + 4, -100, 100); }
    for (const other of this.residents(a.sid)) if (other.id !== a.id && chance(0.5)) remember(this, other, `${ga(a.name)} '${d}'을(를) 발견했다고 한다`, 4, 0.3, [a.id], 'news');
    // 농사를 알게 되면 농경 시대가 열린다
    if (d === '농업' && c.era === 0) { c.tech = Math.max(c.tech, ERAS[1].tech); this.checkEra(c); }
  }

  checkEra(c) {
    const next = ERAS[c.era + 1];
    if (!next || c.tech < next.tech) return;
    // 농경 시대는 농사를 알아야, 고대 문명은 나라가 서야 열린다
    if (next.id === 1 && c.tribes && !c.discoveries.includes('농업')) return;
    if (next.id === 2 && c.tribes && !c.nation) { c.waitNation = true; return; }
    c.era++;
    c.eraAt = Math.round(this.clock);
    c.history.push({ t: Math.round(this.clock), text: `${next.name} 개막`, icon: '🌅' });
    this.news('era', `🌅 ${c.name}이(가) ${next.name}에 들어섰다!`, { country: c.code }, 4);
    for (const a of this.anns.values()) if (a.alive && a.country === c.code && ageOf(a, this.clock) > 10) {
      remember(this, a, `세상이 ${next.name}${ro_(next.name)} 바뀌었다`, 7, 0.6, [], 'era');
      if (chance(0.4)) think(this, a, pick(['세상이 이렇게 빨리 변하다니.', '새로운 시대다. 나도 뒤처지지 말아야지.', '옛날이 그립기도 하다.']));
    }
    if (c.era >= 2 && c.tax < 0.05) c.tax = 0.1;
    this.dirtyCountries.add(c.code);
  }

  // ── 나라 ──
  ensureCountry(code) {
    if (this.countries[code]) return this.countries[code];
    const g = getCountry(code);
    if (!g) throw new Error('unknown country');
    const c = this.countries[code] = {
      code, name: landName(code), land: landName(code), modern: g.name, tribes: {}, nation: null, culture: g.culture, era: 0, eraAt: Math.round(this.clock), tech: 0, discoveries: [], leader: null, leaderSince: null,
      treasury: 0, tax: 0.0, founded: Math.round(this.clock), capital: null, culturePts: 0, nextElection: null, history: [], pop: 0,
    };
    this.dirtyCountries.add(code);
    return c;
  }

  influence(a) {
    let liked = 0, n = 0;
    for (const b of this.residents(a.sid)) { const r = b.rels[a.id]; if (r) { liked += r.a; n++; } }
    return a.ab.cha * 0.3 + a.amb * 0.25 + a.sk.leadership * 0.35 + a.rep * 0.3 + (n ? liked / n : 0) * 0.4 + a.fame * 0.2 + (ageOf(a, this.clock) > 30 ? 5 : 0);
  }

  setLeader(c, a, how) {
    const prev = c.leader && this.anns.get(c.leader);
    c.leader = a.id; c.leaderSince = Math.round(this.clock);
    const title = leaderTitle(c);
    remember(this, a, `${c.name}의 ${title}${ga_(title)} 되었다`, 10, 1, [], 'power');
    lifeEvent(this, a, `${c.name}의 ${title} (${how})`, '👑');
    feel(a, 30, '감격', title);
    think(this, a, a.tr.A > 60 ? '모두가 행복한 나라를 만들고 싶다.' : a.amb > 70 ? '이 나라를 내 뜻대로 크게 키워 보겠다.' : '무거운 자리다. 잘 해낼 수 있을까.');
    const g = a.goals.find(g => g.k === 'power' && !g.done);
    if (g) this.achieveGoal(a, g);
    c.tax = clamp(0.08 + (100 - a.tr.A) * 0.0012 + a.amb * 0.0005, 0.04, 0.3);
    if (c.era < 2) c.tax = 0;
    c.capital = a.sid;
    if (!this.first(c, 'leader', `첫 ${title} ${a.name}`, '👑')) c.history.push({ t: Math.round(this.clock), text: `${a.name} ${title} 취임 (${how})`, icon: '👑' });
    this.news('power', `👑 ${ga(a.name)} ${c.name}의 ${title}${ga_(title)} 되었다 (${how})`, { anns: [a.id], country: c.code }, 3);
    this.dirtyCountries.add(c.code);
    this.dirtyAnnMeta.add(a.id);
    if (prev) this.dirtyAnnMeta.add(prev.id);
  }

  electLeader(c) {
    const people = [...this.anns.values()].filter(a => a.alive && a.country === c.code && ageOf(a, this.clock) >= 19);
    if (!people.length) return;
    // 출마: 야망 있는 사람 중 영향력 순. 마음속 목소리와 출마를 정한 앤은 그 뜻대로
    const ran = a => a.runFor && a.runFor.e === c.nextElection;
    const cands = people.filter(a => ageOf(a, this.clock) >= 25 && (ran(a) ? a.runFor.yes : a.amb > 50)).sort((x, y) => (ran(y) && y.runFor.yes ? 1e6 : 0) + this.influence(y) - (ran(x) && x.runFor.yes ? 1e6 : 0) - this.influence(x)).slice(0, 4);
    if (cands.length < 2) {
      const top = people.sort((x, y) => this.influence(y) - this.influence(x))[0];
      if (top) this.setLeader(c, top, '추대');
      return;
    }
    const votes = new Map(cands.map(x => [x.id, 0]));
    for (const v of people) {
      let best = null, bs = -Infinity;
      if (v.vote && v.vote.e === c.nextElection) {
        if (v.vote.for == null) continue;
        const cd = cands.find(x => x.id === v.vote.for);
        if (cd) { votes.set(cd.id, votes.get(cd.id) + 1); continue; }
      }
      for (const cd of cands) {
        const r = v.rels[cd.id];
        const sc = (cd.id === v.id ? 200 : 0) + (r ? r.a * 0.6 + r.t * 0.2 : 0) + cd.ab.cha * 0.3 + cd.rep * 0.3 + cd.fame * 0.3 + (cd.sid === v.sid ? 8 : 0) + gauss() * 12;
        if (sc > bs) { bs = sc; best = cd; }
      }
      votes.set(best.id, votes.get(best.id) + 1);
    }
    const ranking = [...votes.entries()].sort((a, b) => b[1] - a[1]);
    const winner = this.anns.get(ranking[0][0]);
    const total = people.length;
    this.news('power', `🗳️ ${c.name} 선거: ${cands.map(x => `${x.name} ${votes.get(x.id)}표`).join(', ')}`, { country: c.code, anns: cands.map(x => x.id) }, 2);
    for (const cd of cands) if (cd.id !== winner.id) {
      remember(this, cd, `선거에서 ${winner.name}에게 졌다 (${votes.get(cd.id)}/${total}표)`, 7, -0.6, [winner.id], 'power');
      feel(cd, -18, '좌절', '선거');
      rel(cd, winner).a -= 8;
      updateKind(this, cd, winner);
    }
    this.setLeader(c, winner, `선거 ${Math.round(ranking[0][1] / total * 100)}% 득표`);
    c.nextElection = Math.round(this.clock + LIFE * 4);
  }

  countryDaily(c) {
    const people = [...this.anns.values()].filter(a => a.alive && a.country === c.code);
    c.pop = people.length;
    villageDaily(this, c);
    tribesDaily(this, c);
    // 방송과 연예 (산업 시대부터): 편성·시청률·데뷔·음원 차트·영화·시상식·스캔들 — media.js
    mediaDaily(this, c);
    religionDaily(this, c);
    if (c.era >= 4) this.dirtyCountries.add(c.code);
    // 나라 살림: 하루 세수·공무원 인건비의 이동 평균
    c.taxAvg = (c.taxAvg ?? (c.taxIn || 0)) * 0.95 + (c.taxIn || 0) * 0.05;
    c.pubAvg = (c.pubAvg ?? (c.pubOut || 0)) * 0.95 + (c.pubOut || 0) * 0.05;
    c.taxIn = 0; c.pubOut = 0;
    if (!people.length) return;
    c.topEdu = people.reduce((m, a) => ageOf(a, this.clock) >= 19 ? Math.max(m, a.eduLv || 0) : m, 0);
    const leader = c.leader && this.anns.get(c.leader);
    // 나라가 서기 전엔 부족마다 족장이 있다 (tribes.js)
    if (c.tribes && !c.nation) {
      this.addTech(c, people.length * 0.12 * Math.sqrt(ERAS[c.era].prod) * this.wits(c), 'passive');
      // 나라가 없으면 앎이 쌓여도 고대 문명의 문턱에서 멈춘다
      c.tech = Math.min(c.tech, ERAS[2].tech * 1.05);
      this.checkEra(c);
      return;
    }
    // 지도자 공백 → 선출/계승/추대
    if (!leader || !leader.alive || leader.country !== c.code) {
      if (c.leader && leader && !leader.alive) c.history.push({ t: Math.round(this.clock), text: `${leader.name} 서거` });
      c.leader = null;
      const adults = people.filter(a => ageOf(a, this.clock) >= 19);
      if (adults.length >= 2 && this.clock - c.founded > DAY * 5) {
        if (c.era >= 4) this.electLeader(c);
        else if (c.era >= 2 && leader) {
          const heir = leader.kids.map(id => this.anns.get(id)).filter(k => k && k.alive && ageOf(k, this.clock) >= 18).sort((x, y) => x.born - y.born)[0];
          if (heir) this.setLeader(c, heir, '왕위 계승');
          else this.setLeader(c, adults.sort((x, y) => this.influence(y) - this.influence(x))[0], '추대');
        } else this.setLeader(c, adults.sort((x, y) => this.influence(y) - this.influence(x))[0], '추대');
      }
    } else {
      // 원시·농경: 더 영향력 있는 자가 나타나면 족장이 바뀔 수 있다
      if (c.era < 2 && this.clock - c.leaderSince > DAY * 60 && chance(0.05)) {
        const top = people.filter(a => ageOf(a, this.clock) >= 19).sort((x, y) => this.influence(y) - this.influence(x))[0];
        if (top && top.id !== leader.id && this.influence(top) > this.influence(leader) + 12) {
          remember(this, leader, `${ga(top.name)} 새 ${leaderTitle(c)}${ga_(leaderTitle(c))} 되었다`, 7, -0.6, [top.id], 'power');
          this.setLeader(c, top, '세력 교체');
        }
      }
      if (c.era >= 4 && c.nextElection && this.clock >= c.nextElection) this.electLeader(c);
      this.govern(c, this.anns.get(c.leader));
    }
    // 우주 시대: 우주 센터에서 로켓이 발사된다
    if (c.era >= 7 && chance(0.06)) {
      const pad = [...this.buildings.values()].find(b => b.type === 'spacecenter' && b.done && this.settlements.get(b.sid)?.country === c.code);
      if (pad) {
        const crew = people.filter(a => a.job && (a.job.id === 'astronaut' || a.job.id === 'rocketeer'));
        const astro = crew.find(a => a.job.id === 'astronaut');
        const names = ['새벽', '누리', '하늘', '미르', '별빛', '아리랑', 'Aurora', 'Pioneer', 'Odyssey'];
        const ship = `${pick(names)}-${Math.floor(rand() * 9) + 1}호`;
        if (astro) {
          remember(this, astro, `${ship}를 타고 우주로 날아올랐다`, 10, 1, crew.map(x => x.id), 'space');
          lifeEvent(this, astro, `${ship} 탑승, 우주 비행`, '🚀');
          feel(astro, 40, '경이', '우주');
          think(this, astro, '지구가… 이렇게 작고 아름다웠구나.');
        }
        for (const a of crew) if (a !== astro) remember(this, a, `우리가 만든 ${ship}가 하늘로 솟아올랐다`, 8, 0.9, [], 'space');
        this.addTech(c, (ERAS[c.era].tech) * 0.004, 'space');
        this.news('space', `🚀 ${c.name} ${pad ? this.settlements.get(pad.sid).name : ''}에서 ${ship} 발사${astro ? ` — 우주비행사 ${astro.name}` : ''}`, { country: c.code, sid: pad.sid, anns: astro ? [astro.id] : [] }, 3);
      }
    }
    // 생활 속 기술 축적: 지도자가 똑똑하고 호기심이 많을수록 빨리
    this.addTech(c, people.length * 0.12 * Math.sqrt(ERAS[c.era].prod) * this.wits(c), 'passive');
    this.checkEra(c);
  }
  /** 지도자(나라가 서기 전엔 족장들)의 슬기: 기술이 쌓이는 빠르기 0.7~1.4 */
  wits(c) {
    const ls = c.nation || !c.tribes ? [c.leader] : liveTribes(c).map(t => t.chief);
    const v = ls.map(id => id != null && this.anns.get(id)).filter(L => L && L.alive).map(L => L.ab.int * 0.6 + L.tr.O * 0.4);
    const m = v.length ? v.reduce((s, x) => s + x, 0) / v.length : 40;
    return 0.7 + m / 140;
  }

  /** 지도자의 국정: 성격에 따라 무엇을 먼저 짓는지가 달라진다 */
  govern(c, L) {
    if (!L || c.era < 2) return;
    const lead = 1 + L.sk.leadership / 200;
    const edu = 22 + L.tr.A * 0.25 + L.val.family * 0.25 + L.tr.O * 0.1;
    const prefs = [
      ['hall', 30 + L.tr.C * 0.3 + L.amb * 0.2],
      ['academy', 20 + L.tr.O * 0.4 + L.ab.int * 0.2],
      ['temple', 10 + L.tr.A * 0.3 + L.tr.N * 0.1],
      ['seodang', edu + 6], ['kinder', edu - 8], ['school', edu + 8], ['middle', edu + 2], ['high', edu], ['univ', edu - 4 + L.ab.int * 0.2],
      ['lab', 20 + L.tr.O * 0.4 + L.ab.int * 0.3],
      ['hospital', 22 + L.tr.A * 0.3], ['police', 16 + L.tr.C * 0.25], ['fire', 15 + L.tr.A * 0.2], ['post', 10 + L.tr.C * 0.1],
      ['station', 12 + L.amb * 0.15], ['power', 14 + L.tr.O * 0.15], ['transit', 12 + L.tr.A * 0.15 + L.tr.C * 0.1],
    ].sort((a, b) => b[1] - a[1]);
    // 관청과 학교가 먼저다: 그게 모자란 동안에는 다른 기관은 미루고 돈을 모은다
    let pending = false;
    const sids = [...new Set([c.capital, ...[...this.settlements.values()].filter(s => s.country === c.code).map(s => s.id)])];
    for (const pass of [0, 1]) {
      if (pass === 1 && pending) break;
      for (const sid of sids) {
        const s = this.settlements.get(sid);
        if (!s) continue;
        for (const [key] of prefs) {
          const def = PUBLIC[key];
          const essential = key === 'hall' || (!!def.school && key !== 'univ');
          if ((pass === 0) !== essential) continue;
          if (def.era > c.era || (def.maxEra != null && c.era > def.maxEra)) continue;
          if (key === 'hall' && sid !== c.capital && s.pop < 30) continue;
          if (key === 'univ' && (sid !== c.capital || c.pop < 35)) continue;
          if (key === 'transit' && [...this.companies.values()].some(co => !co.pub && co.ind === 'bus' && co.sid === sid && !co.dead)) continue;
          const have = [...this.companies.values()].filter(co => co.pub && co.ind === key && co.sid === sid && !co.dead).length;
          let want;
          if (def.school) {
            // 학교는 그 나이의 아이들이 있어야 세운다
            const range = { seodang: [7, 16], kinder: [4, 7], school: [7, 13], middle: [13, 16], high: [16, 19], univ: [17, 23] }[key];
            const kids = this.residents(sid).filter(x => { const g = ageOf(x, this.clock); return g >= range[0] && g < range[1]; }).length;
            want = kids >= 3 ? 1 + Math.floor(kids / 45) : 0;
          } else if (def.pop) want = s.pop >= def.pop ? 1 + Math.floor(s.pop / (def.per * 4)) : 0;
          else want = key === 'hall' ? 1 : s.pop >= def.per * 2 ? 1 + Math.floor(s.pop / 300) : 0;
          if (have >= want) continue;
          const cost = wageBase(c.era) * 10 + BUILDINGS[def.building].work * 0.5;
          if (c.treasury <= cost * 1.5 / lead) {
            if (!essential) continue;
            // 꼭 필요한 관청·학교를 지을 돈이 없으면 결국 세금을 올린다
            pending = true;
            c.unfunded = (c.unfunded || 0) + 1;
            if (c.unfunded > 45 && c.tax < 0.3) {
              c.unfunded = 0;
              c.tax = Math.min(0.3, c.tax + 0.02);
              this.news('gov', `💰 ${L.name} ${ERAS[c.era].leader}: "${s.name}에 ${reul(def.name)} 세우려면 돈이 필요합니다" — 세금을 ${Math.round(c.tax * 100)}%로 올렸다`, { country: c.code, anns: [L.id] }, 1);
            }
            continue;
          }
          if (essential) c.unfunded = 0;
          const org = foundPublic(this, c, s, key, L);
          if (org) {
            remember(this, L, `${s.name}에 ${reul(def.name)} 세우도록 명했다`, 5, 0.5, [], 'power');
            think(this, L, key === 'academy' || key === 'lab' ? '배움이 나라를 키운다.' : def.school ? '아이들이 미래다.' : key === 'temple' ? '사람들의 마음을 보살펴야 한다.' : '나라에는 질서가 필요하다.');
            return;
          }
        }
      }
    }
    c.pending = pending;
    const wage = wageBase(c.era);
    // 곳간이 넘치면 세금을 내린다
    if (!pending && c.treasury > wage * 600 && c.tax > 0.05) {
      c.richDays = (c.richDays || 0) + 1;
      if (c.richDays > 60) {
        c.richDays = 0;
        c.tax = Math.max(0.04, c.tax - 0.02);
        this.news('gov', `💸 ${L.name} ${ERAS[c.era].leader}: 나라 곳간이 넉넉하다 — 세금을 ${Math.round(c.tax * 100)}%로 내렸다`, { country: c.code, anns: [L.id] }, 1);
      }
    } else c.richDays = 0;
    // 복지: 마음이 따뜻한 지도자일수록 가난한 이웃을 돕는다
    if (c.treasury > wage * 40 && chance(0.2 + L.tr.A / 250)) {
      const cost = dailyCost(c.era);
      const poor = [...this.anns.values()].filter(a => a.alive && a.country === c.code && ageOf(a, this.clock) >= 19 && a.money < cost * 3);
      for (const p of poor.slice(0, 30)) {
        const aid = wage * 2;
        if (c.treasury < aid) break;
        c.treasury -= aid; p.money += aid; book(this, p, 'inc', '생활 지원금', aid);
        remember(this, p, `나라에서 생활 지원금을 받았다`, 3, 0.4, [L.id], 'money');
        const r = rel(p, L); r.a = clamp(r.a + 2, -100, 100);
      }
    }
    // 연구 지원 (호기심 많은 지도자)
    if (!pending && c.treasury > wage * 30 && L.tr.O > 55) {
      const grant = Math.min(c.treasury * 0.03, wage * 8);
      c.treasury -= grant;
      this.addTech(c, grant / wage * 1.2, 'grant');
    }
  }

  // ── 플레이어 ──
  joinPlayer(name, countryCode) {
    const c = this.ensureCountry(countryCode);
    const id = 'p' + this.newId();
    const used = new Set(Object.values(this.players).map(p => p.color));
    const color = PLAYER_COLORS.find(x => !used.has(x)) || pick(PLAYER_COLORS);
    const p = { id, token: randomUUID(), name: String(name || '플레이어').slice(0, 20), country: c.code, color, joined: Math.round(this.clock), joinedReal: Date.now(), anns: [], eraAtJoin: c.era, ach: {}, inbox: [], asks: [], askLog: [], askMode: 'all' };
    this.players[id] = p;
    this.news('player', `🌍 새로운 플레이어 ${ga(p.name)} ${c.name}에서 문명을 시작한다`, { country: c.code }, 2);
    return p;
  }
  playerByToken(token) { return Object.values(this.players).find(p => p.token === token) || null; }

  homeSettlement(code) {
    const list = [...this.settlements.values()].filter(s => s.country === code);
    if (list.length) return list.sort((a, b) => b.pop - a.pop)[0];
    const g = getCountry(code);
    const c = this.ensureCountry(code);
    // 땅에 부족 서너 개가 흩어져 산다 (나라는 아직 없다)
    if (c.tribes) return seedLand(this, c, seedVillage);
    // 사람들은 물가에 모여 산다: 해안이나 강을 고른다
    let pick_ = null;
    for (let i = 0; i < 6; i++) {
      const p = randomLandPoint(code, g.centroid, 0, 1.4);
      const sea = seaNear(p[0], p[1]);
      const sc = (sea ? 2 + (sea.km < 15 ? 1 : 0) : 0) + rand() * 2;
      if (!pick_ || sc > pick_.sc) pick_ = { p, sc };
    }
    const [lon, lat] = pick_.p;
    const s = makeSettlement(this, c, lon, lat, null);
    c.capital = s.id;
    this.news('city', `⛺ ${c.name}의 첫 정착지 ${s.name}이(가) 생겼다`, { country: code, sid: s.id }, 2);
    // 첫 마을엔 관리자(마을)의 앤 수십 명이 초가집에 모여 산다
    seedVillage(this, c, s);
    return s;
  }

  /** 지구 곳곳의 땅에 부족들을 흩어 놓는다 (세계가 처음 열릴 때 한 번) */
  seedWorld() { const n = seedWorld(this, seedVillage); if (n) this.rebuildResidents(); return n; }

  /** 지금 이 플레이어의 앤 (살아 있는 한 명) */
  mainAnn(player) {
    const a = player.main != null ? this.anns.get(player.main) : null;
    if (a?.alive && a.owner === player.id) return a;
    for (const id of player.anns) { const b = this.anns.get(id); if (b?.alive && b.owner === player.id) { player.main = b.id; return b; } }
    return null;
  }
  /** 앤이 떠난 뒤 대를 이을 수 있는 사람: 내 앤들의 살아 있는 아이·손주 (다른 플레이어의 앤이 아닌) */
  heirsOf(player) {
    const mine = new Set(player.anns);
    const out = [];
    for (const a of this.anns.values()) {
      if (!a.alive || a.owner) continue;
      const kid = a.parents.some(id => mine.has(id));
      const grand = !kid && a.parents.some(id => this.anns.get(id)?.parents?.some(g => mine.has(g)));
      if (kid || grand) out.push(a);
    }
    return out.sort((x, y) => x.born - y.born).slice(0, 12);
  }
  /** 대를 잇기: 떠난 앤의 아이·손주 한 명이 이제 내 앤이 된다 */
  takeHeir(player, annId) {
    if (this.mainAnn(player)) throw new Error('내 앤이 아직 살아 있어요');
    const a = this.heirsOf(player).find(x => x.id === annId);
    if (!a) throw new Error('대를 이을 수 있는 앤이 아닙니다');
    a.owner = player.id; player.main = a.id;
    if (!player.anns.includes(a.id)) player.anns.push(a.id);
    lifeEvent(this, a, '집안의 대를 이었다', '🕯️');
    applyLegacy(this, player, a);
    this.news('player', `🕯️ ${player.name}의 이야기가 ${a.name}에게 이어진다`, { country: a.country, anns: [a.id] }, 1);
    this.dirtyAnnMeta.add(a.id);
    return a;
  }

  deployAnns(player, specs) {
    // 한 계정에 앤은 한 명: 살아 있는 내 앤이 있으면 더 투입할 수 없다
    if (this.mainAnn(player)) throw new Error('한 계정에 앤은 한 명이에요. 내 앤이 살아 있는 동안은 더 투입할 수 없습니다');
    const room = 1;
    const c = this.ensureCountry(player.country);
    // 아직 아무도 살지 않는 나라면 첫 마을(관리자 앤들의 원시 마을)부터 생긴다
    this.homeSettlement(c.code);
    // 앤은 가정에 아기로 태어난다: 내 앤들이 꾸린 가정이 있으면 그 집에, 없으면 마을의 다른 가정에
    if (this.pickFamily(c.code, [], player.id)) {
      const born = [];
      for (const raw of specs.slice(0, room)) {
        // 가정이 모자라면 이미 고른 가정에 형제·쌍둥이로
        const spec = sanitizeSpec(raw);
        // 열일곱 살로 시작하면 부모가 서른넷은 넘은 집에서 자란 것으로
        const youth = spec.start === 'youth';
        const fam = (youth && (this.pickFamily(c.code, [], player.id, 34) || this.pickFamily(c.code, [], player.id, 31))) || this.pickFamily(c.code, born.map(b => b.fam), player.id) || this.pickFamily(c.code, [], player.id);
        if (!fam) break;
        const older = Math.min(ageOf(fam.a, this.clock), ageOf(fam.b, this.clock));
        const baby = this.bornIntoFamily(player, spec, fam, youth && older >= 31 ? Math.min(17, older - 15) : 0);
        player.main = baby.id;
        applyLegacy(this, player, baby);
        born.push({ baby, fam });
      }
      if (born.length) {
        award(this, player, 'first_deploy');
        const grown = ageOf(born[0].baby, this.clock) >= 10;
        if (!grown) this.news('player', `👶 ${player.name}의 앤 ${born.length}명이 ${c.name}의 가정에서 태어났다`, { country: c.code, anns: born.map(b => b.baby.id) }, 2);
        this.rebuildResidents();
        return born.map(b => b.baby);
      }
    }
    const s = this.homeSettlement(player.country);
    const out = [];
    for (const raw of specs.slice(0, room)) {
      const spec = sanitizeSpec(raw);
      const [x, z] = plazaPoint(s, 25);
      const a = makeAnn(this, { ...spec, culture: c.culture, owner: player.id, country: c.code, sid: s.id, x, z, money: wageBase(c.era) * 5 });
      Object.assign(a.look, spec.sty);
      this.anns.set(a.id, a);
      player.anns.push(a.id);
      player.main = a.id;
      applyLegacy(this, player, a);
      a.pdeploy = true;
      remember(this, a, `${s.name}에 첫발을 내디뎠다`, 9, 0.6, [], 'life');
      lifeEvent(this, a, `개척자로 ${c.name} ${s.name}에 도착했다 — 아직 아무것도 없는 자연`, '🌱');
      think(this, a, pick(['여기는 어디지? …새로운 삶이 시작되는구나.', '낯선 땅이다. 그래도 왠지 설렌다.', '살아남아야 한다. 그리고 행복해져야지.']));
      out.push(a);
      this.dirtyAnnMeta.add(a.id);
    }
    // 같이 투입된 앤들은 서로 조금 안다
    for (const a of out) for (const b of out) if (a !== b) { const r = rel(a, b); r.f = Math.max(r.f, 5); r.k = 'acquaintance'; }
    award(this, player, 'first_deploy');
    this.news('player', `👥 ${player.name}의 앤 ${out.length}명이 ${c.name} ${s.name}에 도착했다`, { country: c.code, sid: s.id, anns: out.map(a => a.id) }, 2);
    this.rebuildResidents();
    s.pop = this.residents(s.id).length; c.pop = [...this.anns.values()].filter(a => a.alive && a.country === c.code).length;
    this.dirtySettlements.add(s.id); this.dirtyCountries.add(c.code);
    return out;
  }

  /** 아기를 맞을 수 있는 가정 (부부·연인, 같은 마을) */
  pickFamily(code, exclude = [], prefer = null, minParentAge = 0) {
    const now = this.clock;
    const fams = [];
    // 다른 플레이어의 앤이 사는 마을을 더 자주 고른다 (플레이어끼리 만나도록)
    const social = new Set();
    for (const q of Object.values(this.players)) if (q.id !== prefer) { const m = this.mainAnn(q); if (m && m.country === code) social.add(m.sid); }
    for (const a of this.anns.values()) {
      if (!a.alive || a.country !== code || a.travel) continue;
      const pid = a.spouse || a.partner;
      if (!pid || a.id > pid) continue;
      const b = this.anns.get(pid);
      if (!b || !b.alive || b.sid !== a.sid || b.travel) continue;
      const ages = [ageOf(a, now), ageOf(b, now)];
      if (Math.min(...ages) < Math.max(18, minParentAge) || Math.max(...ages) > (minParentAge ? 64 : 58)) continue;
      if (exclude.some(f => f.a === a)) continue;
      // 열일곱으로 들어올 때 다른 플레이어의 앤과 쌍둥이가 되지 않게
      if (minParentAge && [...a.kids, ...b.kids].some(id => { const k = this.anns.get(id); return k?.alive && k.owner && k.owner !== prefer && ageOf(k, now) > 13; })) continue;
      const mother = a.gender === 'F' ? a : b.gender === 'F' ? b : null;
      const father = a.gender === 'M' ? a : b.gender === 'M' ? b : null;
      const bio = !!(mother && father && ageOf(mother, now) <= 46 && !mother.preg);
      const recent = mother && now - (mother.lastBirth || -1e9) < LIFE * 0.8;
      // 내 앤이 꾸린 가정이면 훨씬 자주 고른다 (처음엔 마을 가정, 나중엔 내 앤들의 아이로)
      const mine = prefer && (a.owner === prefer || b.owner === prefer) ? 25 : 1;
      const w = mine * (social.has(a.sid) ? 6 : 1) * (a.spouse ? 2 : 1) * (1 + (a.val.family + b.val.family) / 100) / (1 + a.kids.length * 0.5) * (recent ? 0.15 : 1);
      fams.push({ a, b, mother, father, bio, w });
    }
    if (!fams.length) return null;
    let tot = fams.reduce((t, f) => t + f.w, 0), r = rand() * tot;
    for (const f of fams) { r -= f.w; if (r <= 0) return f; }
    return fams[fams.length - 1];
  }

  bornIntoFamily(player, spec, fam, startAge = 0) {
    const { a, b, mother, father } = fam;
    const bio = fam.bio || startAge > 0;
    const m = mother || a, f = father || b;
    const gender = spec.gender;
    const name = familyName(m.culture, gender, (father || a).name, givenOf(spec.name, m.culture));
    const baby = makeBaby(this, m, f, name, gender);
    // 플레이어가 정한 성격·능력·야망은 이 아이의 타고난 기질이 된다
    baby.tr = { ...spec.traits }; baby.ab = { ...spec.abilities }; baby.amb = spec.ambition;
    if (spec.orient) baby.orient = spec.orient;
    Object.assign(baby.look, spec.sty);
    baby.val = deriveValues(baby); baby.goals = deriveGoals(baby);
    baby.health = clamp(70 + baby.ab.hea * 0.3);
    baby.owner = player.id; baby.pdeploy = true;
    baby.parents = [a.id, b.id];
    this.anns.set(baby.id, baby);
    player.anns.push(baby.id);
    a.kids.push(baby.id); b.kids.push(baby.id);
    if (bio && !startAge) { mother.lastBirth = Math.round(this.clock); }
    if (startAge) return this.grownUp(player, baby, fam, startAge);
    const home = a.home && this.buildings.get(a.home) || b.home && this.buildings.get(b.home);
    if (home) this.moveHome(baby, home);
    const s = this.settlements.get(a.sid);
    const c = this.countries[a.country];
    const where = home ? `${home.name === BUILDINGS[home.type].name ? '' : home.name + ' '}${BUILDINGS[home.type].name}` : '모닥불 곁 천막';
    const parentsTxt = `${wa(a.name)} ${b.name}`;
    for (const p of [a, b]) {
      const r = rel(p, baby); r.a = 85; r.f = 50; r.t = 90; r.k = 'child';
      const rb = rel(baby, p); rb.a = 70; rb.f = 50; rb.t = 90; rb.k = 'parent';
      remember(this, p, bio ? `${gender === 'M' ? '아들' : '딸'} ${ga(name)} 태어났다` : `${gender === 'M' ? '아들' : '딸'} ${reul(name)} 입양했다`, 10, 1, [baby.id], 'family');
      lifeEvent(this, p, `${gender === 'M' ? '아들' : '딸'} ${name} ${bio ? '탄생' : '입양'}`, '👶');
      feel(p, 35, '감격', name);
      think(this, p, bio ? pick([`${name}… 세상에 온 걸 환영해.`, '이렇게 작은 손이라니.', '이 아이를 위해서라면 뭐든 할 수 있을 것 같다.']) : `${name}, 오늘부터 우리 가족이야.`);
    }
    for (const sibId of [...new Set([...a.kids, ...b.kids])]) {
      if (sibId === baby.id) continue;
      const sib = this.anns.get(sibId);
      if (sib && sib.alive) { const r = rel(sib, baby); r.a = 50; r.f = 20; r.k = 'sibling'; const rb = rel(baby, sib); rb.a = 50; rb.f = 20; rb.k = 'sibling'; remember(this, sib, `동생 ${ga(name)} 생겼다`, 6, 0.7, [baby.id], 'family'); }
    }
    lifeEvent(this, baby, `${c.name} ${s.name}, ${parentsTxt}의 ${where}에서 ${bio ? '태어났다' : '새 가족을 만났다'}`, '👶');
    remember(this, baby, '세상에 태어났다', 10, 1, [a.id, b.id], 'life');
    this.first(c, 'baby', `첫 아기 ${name} — ${parentsTxt}의 아이`, '👶');
    this.news('family', `👶 ${parentsTxt}의 가정에 ${gender === 'M' ? '아들' : '딸'} ${ga(name)} ${bio ? '태어났다' : '찾아왔다'} (${this.players[player.id]?.name}의 앤)`, { anns: [baby.id, a.id, b.id], country: c.code }, 2);
    this.dirtyAnnMeta.add(baby.id); this.dirtyAnnMeta.add(a.id); this.dirtyAnnMeta.add(b.id);
    return baby;
  }

  /**
   * 열일곱 살로 시작: 이 집에서 자란 지난 세월을 채운다 — 어린 시절 기록, 동네 친구, 배운 노래·놀이, 몸에 밴 솜씨.
   * 그리고 바로 첫 갈림길을 묻는다: 어떤 사람으로 살까.
   */
  grownUp(player, me, fam, age) {
    const { a, b } = fam;
    const now = this.clock;
    const s = this.settlements.get(a.sid), c = this.countries[a.country];
    me.born = Math.round(now - age * LIFE - rand() * LIFE * 0.6);
    const home = a.home && this.buildings.get(a.home) || b.home && this.buildings.get(b.home);
    if (home) this.moveHome(me, home);
    me.x = a.x + 1; me.z = a.z + 1;
    // 몸에 밴 솜씨: 그 시대 아이들이 자라며 배우는 것
    const up = (k, v) => { if (me.sk[k] != null) me.sk[k] = clamp(me.sk[k] + v); };
    up('farming', 10 + rand() * 18); up('athletics', 8 + me.ab.ath * 0.2); up('crafting', 5 + me.ab.cre * 0.12); up('cooking', 4 + rand() * 10);
    up('art', me.ab.cre * 0.15); up('leadership', me.ab.cha * 0.08);
    me.edu = c.era >= 2 ? 25 + rand() * 25 : 5 + rand() * 10;
    me.money = wageBase(c.era) * (2 + rand() * 3);
    me.health = clamp(75 + me.ab.hea * 0.25);
    const parentsTxt = `${wa(a.name)} ${b.name}`, child = me.gender === 'M' ? '아들' : '딸';
    for (const p of [a, b]) {
      const r = rel(p, me); r.a = 75 + rand() * 15; r.f = 85; r.t = 80; r.k = 'child'; r.n = 400;
      const rb = rel(me, p); rb.a = 55 + rand() * 30; rb.f = 85; rb.t = 75; rb.k = 'parent'; rb.n = 400;
    }
    for (const sibId of [...new Set([...a.kids, ...b.kids])]) {
      const sib = sibId !== me.id && this.anns.get(sibId);
      if (sib && sib.alive) { const r = rel(sib, me); r.a = 45 + rand() * 30; r.f = 70; r.k = 'sibling'; const rb = rel(me, sib); rb.a = 45 + rand() * 30; rb.f = 70; rb.k = 'sibling'; }
    }
    // 동네 친구 두셋
    const peers = this.residents(a.sid).filter(x => x.id !== me.id && !x.owner && !a.kids.includes(x.id) && Math.abs(ageOf(x, now) - age) <= 4).sort(() => rand() - 0.5).slice(0, 2 + Math.floor(rand() * 2));
    for (const f of peers) {
      for (const [x, y] of [[me, f], [f, me]]) { const r = rel(x, y); r.f = 55 + rand() * 25; r.a = 40 + rand() * 30; r.t = 50 + rand() * 20; r.n = 120; }
      updateKind(this, me, f); updateKind(this, f, me);
    }
    // 어릴 때 배운 마을의 노래·이야기·놀이
    const known = new Map();
    for (const x of this.residents(a.sid)) for (const id of x.cre || []) known.set(id, (known.get(id) || 0) + 1);
    me.cre = [...known.entries()].sort((p, q) => q[1] - p[1]).slice(0, 3).map(([id]) => id);
    for (const id of me.cre) { const cr = this.creations.get(id); if (cr) cr.n++; }
    // 어린 시절 연대기 (지난날로)
    const at = y => Math.round(me.born + y * LIFE);
    const L = (y, text, icon) => me.life.push({ t: at(y), text: fixJosa(text), icon });
    me.life = [];
    L(0, `${c.name} ${s.name}, ${parentsTxt}의 ${home ? BUILDINGS[home.type].name : '천막'}에서 태어났다`, '👶');
    L(1.1, `첫 말 — "${pick(['엄마', '아빠', '맘마', '불', '멍멍'])}"`, '🗣️');
    if (peers[0]) L(5 + rand() * 2, `${peers[0].name}와(과) 동무가 되었다`, '🤝');
    const cr0 = me.cre[0] && this.creations.get(me.cre[0]);
    if (cr0) L(8 + rand() * 3, `${cr0.byName}에게서 ${cr0.kind === 'game' ? '놀이' : cr0.kind === 'story' ? '이야기' : '노래'} '${cr0.name}'을(를) 배웠다`, '🎵');
    L(11 + rand() * 2, pick([c.era >= 1 ? '처음으로 논밭 일을 거들었다' : '처음으로 어른들을 따라 사냥에 나섰다', '처음으로 혼자 물고기를 잡았다', '처음으로 집 짓는 일을 거들었다']), '💪');
    if (c.history?.length) { const h = pick(c.history.slice(-6)); if (h) L(age - 0.5, `마을에 큰일이 있었다 — ${h.text}`, h.icon || '📜'); }
    me.life.sort((p, q) => p.t - q.t);
    lifeEvent(this, me, `열일곱 — 이제 스스로 살 길을 찾는다`, '🌱');
    remember(this, me, `${s.name}에서 ${parentsTxt}의 ${child}로 자랐다`, 9, 0.7, [a.id, b.id], 'life');
    if (peers[0]) remember(this, me, `어릴 적부터 ${peers[0].name}와(과) 늘 붙어 다녔다`, 6, 0.6, [peers[0].id], 'friend');
    if (cr0) remember(this, me, `어릴 때 '${cr0.name}'을(를) 수없이 ${cr0.kind === 'song' ? '불렀다' : cr0.kind === 'game' ? '하고 놀았다' : '들었다'}`, 5, 0.6, [], 'art');
    think(this, me, pick(['열일곱. 이제 나도 어른이다. 뭘 하며 살까?', '아버지 어머니처럼 살 수도, 전혀 다르게 살 수도 있다.', '세상은 넓다. 이 마을 밖엔 뭐가 있을까.']));
    for (const p of [a, b]) remember(this, p, `${child} ${ga(me.name)} 어느새 열일곱이 되었다`, 5, 0.6, [me.id], 'family');
    this.news('family', `🌱 ${parentsTxt}의 ${child} ${me.name}(${Math.floor(age)}세) — ${this.players[player.id]?.name}의 앤이 자기 삶을 시작한다`, { anns: [me.id, a.id, b.id], country: c.code, sid: s.id }, 2);
    this.dirtyAnnMeta.add(me.id); this.dirtyAnnMeta.add(a.id); this.dirtyAnnMeta.add(b.id);
    // 첫날: 처음 하루에 일이 몰려온다 (firstday.js)
    startFirstDay(this, player, me);
    // 첫 갈림길: 어떤 사람으로 살까
    consult(this, me, 'first_path', {});
    return me;
  }

  // ── 학교: 나이에 맞는 학교가 마을에 있어야 다닌다 ──
  schoolDaily(a, age, s, c) {
    const stage = SCHOOLS.find(x => age >= x.ages[0] && age < x.ages[1]);
    const cur = a.school;
    if (cur && (!stage || stage.key !== cur.key)) {
      const def = SCHOOLS.find(x => x.key === cur.key);
      const years = def.ages[1] - def.ages[0];
      const needDays = years * 140 * LIFE_K;   // 인생 기준 학년
      const org = this.companies.get(cur.org);
      if (cur.days >= needDays * 0.55) {
        a.eduLv = Math.max(a.eduLv || 0, def.level);
        const rank = cur.grade > 85 ? ' — 수석 졸업!' : cur.grade > 70 ? ' (우수한 성적)' : '';
        lifeEvent(this, a, `${cur.name} 졸업${rank}`, '🎓');
        remember(this, a, `${cur.name}을(를) 졸업했다${rank}`, def.level >= 3 ? 8 : 6, 0.7, [], 'school');
        think(this, a, def.key === 'univ' ? '드디어 졸업! 이제 진짜 어른의 세계다.' : pick(['졸업이라니, 시간 참 빠르다.', '친구들이랑 헤어지는 게 아쉽다.', '다음엔 어떤 일이 기다리고 있을까?']));
        for (const pid of a.parents) { const p = this.anns.get(pid); if (p?.alive) remember(this, p, `${ga(a.name)} ${cur.name}을(를) 졸업했다`, 6, 0.8, [a.id], 'family'); }
        if (def.key === 'univ') this.first(c, 'graduate', `첫 대학 졸업생 ${a.name}`, '🎓');
        else if (def.level >= 1) this.first(c, 'grad' + def.key, `첫 ${def.name} 졸업생 ${a.name}`, '🎓');
      } else if (def.level > 0) {
        lifeEvent(this, a, `${cur.name}을(를) 끝까지 다니지 못했다`, '📕');
        remember(this, a, `${cur.name}을(를) 마치지 못했다`, 5, -0.4, [], 'school');
      }
      a.school = null;
      this.dirtyAnnMeta.add(a.id);
    }
    if (!stage || a.school) return;
    a.noSchool = a.noSchool || {};
    if (stage.optional) {
      if (a.noSchool[stage.key]) return;
      a.noSchool[stage.key] = 1;
      const want = a.ab.int * 0.35 + a.tr.O * 0.2 + a.amb * 0.25 + a.tr.C * 0.15 + (a.eduLv >= 3 ? 10 : -30) + gauss() * 10;
      const org = this.findSchool(s, stage);
      if (org && a.owner && !(a.gapYear > this.clock) && consult(this, a, 'college', { org: org.id, want: Math.round(want) })) return;
      if (a.gapYear > this.clock) { a.noSchool[stage.key] = 0; return; }
      if (org && want > 52) this.enroll(a, stage, org, s, c);
      else if (org) { lifeEvent(this, a, '대학 대신 일을 시작하기로 했다', '🧰'); think(this, a, '공부는 이만하면 됐다. 이제 돈을 벌어야지.'); }
      return;
    }
    const org = this.findSchool(s, stage);
    if (org) { this.enroll(a, stage, org, s, c); return; }
    s.need = s.need || {};
    s.need.school = (s.need.school || 0) + 1;
    if (!a.noSchool[stage.key] && stage.level >= 1 && c.era >= 2) {
      a.noSchool[stage.key] = 1;
      lifeEvent(this, a, `${s.name}에는 ${stage.name}이(가) 없어 학교에 가지 못했다`, '🏚️');
      think(this, a, '다른 동네 아이들은 학교에 간다던데…');
      for (const pid of a.parents) { const p = this.anns.get(pid); if (p?.alive && chance(0.5)) think(this, p, `우리 마을에도 학교가 있으면 ${a.name}도 배울 수 있을 텐데.`); }
    }
  }
  findSchool(s, stage) {
    let best = null;
    for (const co of this.companies.values()) {
      if (co.dead || co.sid !== s.id || !co.pub || !stage.orgs.includes(co.ind)) continue;
      const b = this.buildings.get(co.b);
      if (!b?.done) continue;
      if (!best || stage.orgs.indexOf(co.ind) < stage.orgs.indexOf(best.ind)) best = co;
    }
    return best;
  }
  enroll(a, stage, org, s, c) {
    const name = `${s.name} ${PUBLIC[org.ind].name}`;
    a.school = { key: stage.key, org: org.id, name, since: Math.round(this.clock), days: 0, grade: 50 + (a.ab.int - 50) * 0.4 + (a.tr.C - 50) * 0.2 };
    lifeEvent(this, a, `${name} 입학`, stage.key === 'univ' ? '🏫' : '🎒');
    remember(this, a, `${name}에 입학했다`, 6, 0.6, [], 'school');
    think(this, a, stage.key === 'elem' ? pick(['학교는 어떤 곳일까? 두근두근.', '친구를 많이 사귀고 싶다!', '선생님이 무서우면 어떡하지…']) : stage.key === 'univ' ? '대학생이 됐다. 하고 싶은 공부를 마음껏 해 보자.' : pick(['새 학교, 새 친구들.', '공부가 점점 어려워지겠지.']));
    for (const pid of a.parents) { const p = this.anns.get(pid); if (p?.alive) { remember(this, p, `${ga(a.name)} ${name}에 들어갔다`, 5, 0.6, [a.id], 'family'); if (chance(0.5)) think(this, p, `${a.name}, 학교 잘 다녀오렴.`); } }
    this.first(c, 'student:' + stage.key, `첫 ${stage.name} 학생 ${a.name}`, '🎒');
    this.dirtyAnnMeta.add(a.id);
  }

  // ── 이주 · 개척 ──
  foundSettlementBy(a) {
    const from = this.settlements.get(a.sid);
    const c = this.countries[a.country];
    const [lon, lat] = randomLandPoint(c.code, [from.lon, from.lat], 0.35, 2.2);
    const s = makeSettlement(this, c, lon, lat, a);
    const tribe = tribeOfS(this, from);
    if (tribe) { s.tribe = tribe.id; tribe.sids.push(s.id); this.dirtyCountries.add(c.code); }
    const travelers = [a];
    if (a.spouse) { const sp = this.anns.get(a.spouse); if (sp && sp.alive && sp.sid === a.sid) travelers.push(sp); }
    for (const id of a.kids) { const k = this.anns.get(id); if (k && k.alive && k.sid === a.sid && ageOf(k, this.clock) < 19) travelers.push(k); }
    for (const id in a.rels) {
      const r = a.rels[id];
      const f = this.anns.get(+id);
      if (f && f.alive && f.sid === a.sid && !travelers.includes(f) && (r.k === 'best' || r.k === 'friend') && f.val.adventure > 50 && chance(0.4) && ageOf(f, this.clock) >= 19 && !titleOf(this, f)) travelers.push(f);
    }
    const km = Math.hypot((lon - from.lon) * 111 * Math.cos(lat * Math.PI / 180), (lat - from.lat) * 111);
    const until = this.clock + Math.min(DAY * 3, (km / 25) * 60 + 120);
    for (const t of travelers) {
      if (t.job) leaveJob(this, t, t === a ? '개척을 떠나며' : '가족을 따라 이주');
      this.leaveHome(t);
      t.act = null;
      t.travel = { until, from: from.id, to: s.id };
      t.sid = s.id;
      t.x = 0; t.z = 0;
      t.wantsMigrate = null;
      this.dirtyAnnMeta.add(t.id);
    }
    remember(this, a, `정든 ${reul(from.name)} 떠나 새 땅 ${s.name}${ro_(s.name)} 향했다`, 9, 0.5, travelers.filter(t => t !== a).map(t => t.id), 'life');
    lifeEvent(this, a, `${s.name} 개척`, '🧭');
    think(this, a, '저 너머에 우리만의 마을을 세우자.');
    const g = a.goals.find(g => g.k === 'adventure' && !g.done);
    if (g) this.achieveGoal(a, g);
    this.news('city', `🧭 ${ga(a.name)} ${travelers.length}명과 함께 ${from.name}을(를) 떠나 새 정착지 ${s.name}을(를) 개척한다`, { anns: travelers.map(t => t.id), country: c.code, sid: s.id }, 2);
  }

  arrive(a) {
    const kind = a.travel?.kind;
    a.travel = null;
    const s = this.settlements.get(a.sid);
    const [x, z] = plazaPoint(s, 20);
    a.x = x; a.z = z;
    if (kind === 'army') discharge(this, a);
    else if (kind === 'raid' || kind === 'war') { if (chance(0.4)) think(this, a, pick(['살아 돌아왔다…', '다시는 싸우고 싶지 않다.', '집이 이렇게 좋은 곳이었구나.'])); }
    else if (kind === 'honeymoon') { remember(this, a, '신혼여행에서 돌아왔다', 4, 0.5, [], 'love'); think(this, a, pick(['이제 진짜 우리 둘의 생활이 시작이다.', '꿈같은 며칠이었다.'])); }
    else remember(this, a, `${s.name}에 도착했다`, 4, 0.3, [], 'life');
    this.dirtyAnnMeta.add(a.id);
    this.rebuildResidents();
  }

  // ── 하루 단위 ──
  annDaily(a) {
    const now = this.clock;
    const age = ageOf(a, now);
    if (age >= 1) dietDaily(this, a);   // 먹은 것이 몸에 쌓인다 (건강·체중) — food.js
    createDaily(this, a);               // 노래·이야기·놀이·음식·도구·속담·춤을 지어낸다 — culture.js
    cultureMood(this, a);
    faithDaily(this, a);                // 믿음: 물려받고, 깊어지고, 옅어지고, 옮겨 간다 — religion.js
    const c = this.countries[a.country];
    const s = this.settlements.get(a.sid);
    // 생일: 나이가 한 살 늘었을 때 (한 살 = 게임 48일 — 달력의 같은 날이 아니다)
    const yNow = Math.floor(age);
    if (a.ageY == null) a.ageY = yNow;
    if (yNow > a.ageY && age >= 1) {
      a.ageY = yNow;
      const y = yNow;
      if (a.owner && this.players[a.owner] && y < 100) this.pushNote(this.players[a.owner], { t: Math.round(now), ann: a.id, name: a.name, text: `${y}살 생일! ${pick(y < 13 ? ['키가 한 뼘 자랐다', '친구들이 축하해 주었다', '미역국을 먹었다'] : y < 20 ? ['어른이 되어 가는 기분이다', '부모님이 몰래 선물을 준비하셨다'] : y < 60 ? ['한 해가 또 갔다', '식구들이 모여 축하했다', '나이를 먹을수록 하루가 짧다'] : ['자식·손주들이 모였다', '건강한 게 제일이다'])}`, icon: '🎂', lvl: 1 });
      const before = ageStage(y - 1), after = ageStage(y);
      if (before !== after) {
        lifeEvent(this, a, `${STAGE_NAMES[after]}가 되었다`, '🎂');
        if (after === 'adult') {
          remember(this, a, '어른이 되었다', 8, 0.5, [], 'life');
          think(this, a, '이제 어른이다. 내 힘으로 살아가야 해.');
        }
        this.dirtyAnnMeta.add(a.id);
      } else if (y % 10 === 0) {
        lifeEvent(this, a, `${y}번째 생일`, '🎂');
        think(this, a, y >= 60 ? `벌써 ${y}살이라니. 세월 참 빠르다.` : `${y}살. 나는 잘 살아가고 있는 걸까?`);
      }
      this.dirtyAnnMeta.add(a.id);
    }
    // 사망
    let mu = 0.00006 * Math.exp(0.085 * age) * ERAS[c.era].mort * (1.6 - a.health / 100) * (a.ab.hea > 70 ? 0.8 : a.ab.hea < 30 ? 1.3 : 1);
    if (age < 1) mu += 0.025 * ERAS[c.era].mort;
    if (a.sick > 60) mu += 0.6;
    if (a.nd.food < 3) mu += 0.8;
    const sickName = () => (a.chronic || []).some(k => k.k === 'cancer') && a.sick >= 50 ? '암' : illName(a) || '병';
    if (chance(mu / LIFE_DAYS)) { this.die(a, a.sick > 60 ? sickName() : a.nd.food < 3 ? '굶주림' : age > 60 ? '노환' : '사고'); return; }
    // 병 (illness.js): 계절·나이·생활 습관에 따라 감기·독감·장염… 오래 가는 병, 갑자기 쓰러지는 병
    catchDaily(this, a, age);
    chronicDaily(this, a, age);
    if (a.pendingDeath) { const why = a.pendingDeath; a.pendingDeath = null; this.die(a, why); return; }
    if (a.sick > 0) {
      spreadDaily(this, a);
      a.health = clamp(a.health - a.sick * 0.015);
      const worsen = chance(0.25 * ERAS[c.era].mort / 1.5) ? 5 : -(2 + a.health / 40 + (s.heal > 0.5 ? 3 : 0));
      const n = illName(a);
      a.sick = clamp(a.sick + worsen);
      if (a.sick <= 0) {
        if (n !== '감기' || chance(0.3)) remember(this, a, `${n}이(가) 나았다`, n === '감기' ? 2 : 4, 0.6, [], 'health');
        think(this, a, '드디어 몸이 가볍다!');
        recovered(this, a);
        a.ill = null;
      }
    }
    // 아프지 않으면 건강은 '목표치'(체질·나이·식단·체중·운동·술·스트레스·의료)로 조금씩 다가간다 — food.js
    else if (age >= 1) a.health = clamp(a.health + (healthTarget(this, a, age) - a.health) * 0.03);
    // 출산
    if (a.preg && now >= a.preg.due) this.birth(a);
    // 군 복무 중: 부대에서의 하루만 보낸다
    if (a.army) { armyDaily(this, a, c); return; }
    if (a.travel) { decayRelations(this, a); return; }
    leaveDaily(this, a, c);
    loansDaily(this, a);
    // 생활비: 식비·주거비·공과금·통신비·교통비·의류·보험·자녀 교육비 (가계부에 남는다)
    if (age >= 19) {
      pensionDaily(this, a, c);
      const short = livingDaily(this, a, c);
      if (short > 0) {
        a.stress = clamp(a.stress + 6);
        if (chance(0.3)) { remember(this, a, '돈이 없어 생활이 힘들다', 4, -0.5, [], 'money'); think(this, a, '이번 달은 어떻게 버티지…'); }
      }
    }
    // 은퇴
    if (a.job && !(a.retireAfter > now) && ((age >= 63 && !a.job.ceo && chance(0.01 + (age - 63) * 0.01 + (a.money > dailyCost(c.era) * 200 ? 0.03 : 0))) || (a.job.ceo && age >= 68 && chance(0.02)))) {
      if (a.owner && consult(this, a, 'retire', {})) a.retireAfter = Math.round(now + 20 * DAY);
      else retire(this, a);
    }
    if (age >= 3.5 && age < 24) this.schoolDaily(a, age, s, c);
    if (!a.home && age >= 19) { s.need = s.need || {}; s.need.homes = (s.need.homes || 0) + 1; }
    if (a.sick > 30 && !this.findCivic(s, 'clinic')) { s.need = s.need || {}; s.need.clinic = (s.need.clinic || 0) + 1; }
    runEvents(this, a, { age, s, c });
    considerPromotion(this, a);
    if (a.job && !a.job.co) {
      const j = JOBS[a.job.id];
      if (j?.maxEra != null && c.era > j.maxEra) {
        const title = j.name;
        leaveJob(this, a, '시대가 바뀌어');
        think(this, a, `${title} 일은 이제 아무도 찾지 않는다. 새로운 일을 배워야 해.`);
      }
    }
    // 연애 관계 점검
    if (a.partner) {
      const p = this.anns.get(a.partner);
      if (!p || !p.alive) a.partner = null;
      else if (a.id < p.id) {
        const r = rel(a, p), rp = rel(p, a);
        const hold = a.relHold > now || p.relHold > now;
        const asker = [a, p].find(x => x.owner && !x.ask);
        const other = asker === a ? p : a;
        if (!hold && (r.a < -10 || rp.a < -10) && chance(0.15)) {
          const divorce = !!a.spouse && (r.a < -25 || rp.a < -25) && chance(0.4);
          if (!(asker && (a.spouse ? divorce : true) && consult(this, asker, a.spouse ? 'divorce' : 'breakup', { b: other.id }))) {
            if (!a.spouse || divorce) breakUp(this, a, p, divorce);
          } else asker.relHold = Math.round(now + 3 * DAY);
        } else if (!hold && !a.spouse && r.r < 15 && rp.r < 15 && chance(0.08)) {
          if (asker && consult(this, asker, 'breakup', { b: other.id, cold: 1 })) asker.relHold = Math.round(now + 3 * DAY);
          else breakUp(this, a, p, false);
        }
      }
    }
    romanceDaily(this, a);
    draftDaily(this, a, age);
    if (a.army) return;
    askDaily(this, a, age);
    // 집 없는 앤: 빈 집을 찾는다 / 갓난아이는 엄마 집
    if (!a.home) {
      const mom = a.parents.map(id => this.anns.get(id)).find(p => p && p.alive && p.home && p.sid === a.sid);
      if (age < 19 && mom) this.moveHome(a, this.buildings.get(mom.home));
      else for (const bid of s.buildings) {
        const b = this.buildings.get(bid);
        if (!b || !b.done || b.demo || BUILDINGS[b.type].kind !== 'home') continue;   // 허무는 중인 집에는 들어가지 않는다
        if (b.dev && b.res.length < BUILDINGS[b.type].cap) {
          this.moveHome(a, b);
          if (a.spouse) { const sp = this.anns.get(a.spouse); if (sp?.alive && !sp.home) this.moveHome(sp, b); }
          lifeEvent(this, a, `${b.name}에 세 들어 살게 되었다`, '🏢');
          remember(this, a, `${b.name}에 입주했다`, 6, 0.6, [], 'home');
          break;
        }
        if (!b.dev && b.res.length === 0) {
          this.moveHome(a, b);
          if (!b.owner || !this.anns.get(b.owner)?.alive) b.owner = a.id;
          remember(this, a, `빈 ${reul(BUILDINGS[b.type].name)} 얻어 들어가 살게 되었다`, 5, 0.5, [], 'home');
          break;
        }
      }
    }
    // 개척 욕구
    if (!a.wantsMigrate && age >= 22 && age < 55 && c.leader !== a.id) {
      const sCount = [...this.settlements.values()].filter(x => x.country === a.country).length;
      // 원시 시대엔 다 같이 한 마을에 산다 (흩어지는 건 농경 시대부터)
      const crowd = c.era < 1 ? 0 : s.pop / (40 * (1 + c.era * 0.7));
      // 사람은 대개 모여 산다: 정착지는 인구 40~50명에 하나 정도만 새로 생긴다 (마을이 커져야 도시가 된다)
      let why = null;
      if (a.noMigrateUntil > now) why = null;
      else if (c.era >= 1 && a.goals.some(g => g.k === 'adventure' && !g.done) && s.pop >= 20 && sCount < 1 + c.pop / 45 && chance(0.004 * (1 + crowd))) why = '모험심';
      else if (crowd > 1 && sCount < 1 + c.pop / 40 && chance(0.0015 * crowd * a.val.adventure / 50)) why = '이곳은 너무 붐빈다';
      if (why) {
        if (a.owner && consult(this, a, 'migrate', { why })) a.noMigrateUntil = Math.round(now + 3 * DAY);
        else a.wantsMigrate = why;
      }
    }
    // 목표 진척
    for (const g of a.goals) {
      if (g.done || age < 16) continue;
      if (g.k === 'wealth' && a.money > wageBase(c.era) * 250) this.achieveGoal(a, g);
      if (g.k === 'family' && a.spouse && a.kids.length >= 2) this.achieveGoal(a, g);
      if (g.k === 'community' && Object.values(a.rels).filter(r => r.k === 'friend' || r.k === 'best').length >= 6) this.achieveGoal(a, g);
      if (g.k === 'sport' && a.sk.athletics >= 85) this.achieveGoal(a, g);
      if (g.k === 'mastery' && a.job && a.sk[JOBS[a.job.id]?.skill] >= 85) this.achieveGoal(a, g);
    }
    // 새로운 꿈이 생기기도 한다
    if (a.goals.every(g => g.done) && age > 18 && chance(0.02)) {
      const pool = Object.keys(GOALS).filter(k => !a.goals.some(g => g.k === k));
      const k = pool.sort((x, y) => (a.val[y] ?? a.amb) - (a.val[x] ?? a.amb))[0];
      if (k) { a.goals.push({ k, text: GOALS[k].text, done: false }); think(this, a, `새로운 꿈이 생겼다. ${GOALS[k].text}.`); }
    }
    decayRelations(this, a);
    nightlyReview(this, a);
    a.conf = clamp(a.conf + (a.mood > 20 ? 0.3 : a.mood < -20 ? -0.3 : 0));
  }

  birth(mother) {
    const father = this.anns.get(mother.preg.father);
    const gender = chance(0.51) ? 'M' : 'F';
    const name = childName(mother.culture, gender, father?.name, mother.name);
    const baby = makeBaby(this, mother, father || mother, name, gender);
    this.anns.set(baby.id, baby);
    mother.kids.push(baby.id);
    if (father) father.kids.push(baby.id);
    mother.preg = null;
    mother.lastBirth = Math.round(this.clock);
    if (mother.home) this.moveHome(baby, this.buildings.get(mother.home));
    for (const p of [mother, father]) if (p) {
      const r = rel(p, baby); r.a = 85; r.f = 50; r.t = 90; r.k = 'child';
      const rb = rel(baby, p); rb.a = 70; rb.f = 50; rb.t = 90; rb.k = 'parent';
      remember(this, p, `${gender === 'M' ? '아들' : '딸'} ${ga(name)} 태어났다`, 10, 1, [baby.id], 'family');
      lifeEvent(this, p, `${gender === 'M' ? '아들' : '딸'} ${name} 탄생`, '👶');
      feel(p, 35, '감격', name);
    }
    // 형제
    for (const sibId of mother.kids) {
      if (sibId === baby.id) continue;
      const sib = this.anns.get(sibId);
      if (sib && sib.alive) { const r = rel(sib, baby); r.a = 50; r.f = 20; r.k = 'sibling'; const rb = rel(baby, sib); rb.a = 50; rb.f = 20; rb.k = 'sibling'; remember(this, sib, `동생 ${ga(name)} 태어났다`, 6, 0.7, [baby.id], 'family'); }
    }
    think(this, mother, `${name}… 세상에 온 걸 환영해.`);
    if (father) think(this, father, `내가 아빠라니. ${reul(name)} 꼭 지켜 줄 거야.`);
    {
      const hb = mother.home && this.buildings.get(mother.home);
      const where = hb ? BUILDINGS[hb.type].name : '모닥불 곁 천막';
      const cc = this.countries[mother.country];
      lifeEvent(this, baby, `${cc.name} ${this.settlements.get(baby.sid).name}, ${father ? `${wa(father.name)} ${mother.name}` : mother.name}의 ${where}에서 태어났다`, '👶');
      this.first(cc, 'baby', `첫 아기 ${name} — ${mother.name}의 아이`, '👶');
    }
    remember(this, baby, '세상에 태어났다', 10, 1, [mother.id], 'life');
    // 육아휴직: 플레이어의 앤이면 누가 쓸지 묻고, 아니면 시대의 관행대로
    if (this.countries[mother.country].era >= 5) {
      const era = this.countries[mother.country].era;
      const asker = [mother, father].find(p => p && p.alive && p.owner && p.job && !p.ask);
      if (!(asker && consult(this, asker, 'parental_leave', { baby: baby.id }))) {
        if (mother.job && chance(era >= 6 ? 0.6 : 0.3)) startLeave(this, mother, '육아휴직', era >= 6 ? 365 : 180);
        if (father?.alive && father.job && chance(era >= 6 ? 0.22 : 0.04)) startLeave(this, father, '육아휴직', era >= 6 ? 180 : 60, mother.leave ? 180 : 0);
      }
    }
    const fam = mother.kids.length;
    if (mother.goals.some(g => g.k === 'family' && !g.done) && mother.spouse && fam >= 2) this.achieveGoal(mother, mother.goals.find(g => g.k === 'family'));
    this.news('family', `👶 ${father ? `${wa(mother.name)} ${father.name} 사이에서` : `${ga(mother.name)}`} ${gender === 'M' ? '아들' : '딸'} ${ga(name)} 태어났다`, { anns: [baby.id, mother.id, father?.id].filter(Boolean), country: mother.country }, 2);
    this.dirtyAnnMeta.add(baby.id); this.dirtyAnnMeta.add(mother.id); if (father) this.dirtyAnnMeta.add(father.id);
  }

  die(a, cause) {
    // 인생 결산 (lifecard.js): 직업·재산·인연이 흩어지기 전에 적어 둔다
    const card = a.owner && this.players[a.owner] ? lifeCard(this, this.players[a.owner], a, cause) : null;
    a.alive = false;
    a.died = Math.round(this.clock);
    a.cause = cause;
    this.birthCredit = Math.min(60, (this.birthCredit || 0) + 0.8);   // 떠난 자리에 새 아기 (mind.js maybeConceive)
    const age = Math.floor(ageOf(a, a.died));
    if (a.job) leaveJob(this, a, null, true);
    this.leaveHome(a);
    a.act = null;
    lifeEvent(this, a, `${fmtDate(this.clock)} ${age}세로 세상을 떠남 (${cause})`, '🕯️');
    const heirs = [a.spouse, ...a.kids].map(id => this.anns.get(id)).filter(x => x && x.alive);
    if (heirs.length && a.money > 0) { const share = a.money / heirs.length; for (const h of heirs) { h.money += share; book(this, h, 'inc', '상속', share); } a.money = 0; }
    for (const id in a.rels) {
      const b = this.anns.get(+id);
      if (!b || !b.alive) continue;
      const r = b.rels[a.id];
      if (!r) continue;
      const close = r.k === 'spouse' || r.k === 'partner' || r.k === 'child' || r.k === 'parent' || r.k === 'sibling' || r.k === 'best';
      if (close || r.a > 40) {
        remember(this, b, `${ga(a.name)} 세상을 떠났다`, close ? 10 : 6, -0.9, [a.id], 'death');
        feel(b, close ? -35 : -15, '슬픔', a.name);
        b.stress = clamp(b.stress + (close ? 30 : 10));
        think(this, b, close ? pick([`${a.name}… 아직 해 주고 싶은 말이 많았는데.`, `${a.name} 없는 내일을 어떻게 살아가지.`, `${a.name}, 고마웠어. 잘 가.`]) : `${a.name}의 명복을 빈다.`);
        if (r.k === 'spouse') { b.spouse = null; b.partner = null; lifeEvent(this, b, `배우자 ${a.name}와(과) 사별`, '🕯️'); }
        if (r.k === 'partner') b.partner = null;
      } else if (r.a < -40) {
        remember(this, b, `${ga(a.name)} 죽었다고 한다`, 4, 0, [a.id], 'death');
        if (chance(0.5)) think(this, b, '미워했지만… 마음이 이상하다.');
      }
    }
    funeral(this, a);   // 온 마을이 모여 떠나보낸다 (seasons.js)
    closeLife(this, a, card);
    const c = this.countries[a.country];
    const title = titleOf(this, a);
    this.news('death', `🕯️ ${title ? title + ' ' : ''}${ga(a.name)} ${age}세로 세상을 떠났다 (${cause})`, { anns: [a.id], country: a.country }, title ? 3 : a.owner ? 2 : 1);
    this.dirtyAnnMeta.add(a.id);
    this.dirtyAct.add(a.id);
  }

  settlementDaily(s) {
    const pop = this.residents(s.id).length;
    s.needPrev = s.need || {};
    s.need = {};
    s.weather = rollWeather(this, s);
    s.pop = pop;
    s.food = Math.max(0, s.food * (seasonOf(this, s) === '겨울' ? 0.992 : 0.985)); // 썩는다 (겨울엔 덜)
    pantryDaily(s);                         // 곡물·채소·고기·생선… 구성도 오래된 것부터
    const granary = this.findCivic(s, 'granary');
    const cap = 40 + pop * 6 + (granary ? 300 : 0);
    if (s.food > cap) s.food = cap;
    s.heal = (s.heal || 0) * 0.5; s.teach = (s.teach || 0) * 0.5;
    updateSettlementLevel(this, s);
    // 도로: 사람이 다니면 흙길, 관청 부서가 계획하면 공사를 거쳐 좋아진다
    syncRoads(this, s);
    s.works = (s.works || []).filter(id => {
      const b = this.buildings.get(id);
      if (!b) return false;
      if (b.done) { removeBuilding(this, b); return false; }
      if (b.type === 'demolish' && !this.buildings.get(b.target)) { removeBuilding(this, b); return false; }
      if (!b.contractor) assignContractor(this, b);
      return true;
    });
    const hallCo = [...this.companies.values()].find(co => co.pub && co.ind === 'hall' && co.sid === s.id && !co.dead);
    const hallOk = hallCo && this.buildings.get(hallCo.b)?.done;
    if (hallOk) {
      hallDepts(this, s, hallCo);
      if (chance(0.12)) planRoadWorks(this, s, hallCo, wageBase(this.countries[s.country].era));
    }
    // 교통: 교차로 통행량, 버스 노선·정류장, 신호등 계획
    trafficDaily(this, s, hallOk ? hallCo : null);
    this.dirtySettlements.add(s.id);
    // 눈: 춥고 눈이 오면 쌓이고, 따뜻하면 녹는다
    const wk = s.weather?.k, temp = s.weather?.temp ?? 10;
    s.snow = Math.max(0, Math.min(1, (s.snow || 0) + (wk === '폭설' ? 0.6 : wk === '눈' ? 0.3 : 0) * (temp <= 2 ? 1 : 0.3) - (temp > 2 ? 0.08 * (temp - 1) : 0.02) - (wk === '비' || wk === '소나기' || wk === '폭우' ? 0.3 : 0)));
    safetyDaily(this, s);
    // 농경 시대: 곡물 창고가 필요해진다
    const c = this.countries[s.country];
    if (c.era >= 1 && !granary && pop >= 6 && (c.era >= 2 || knows(this, s, '토기')) && ![...s.buildings].some(id => this.buildings.get(id)?.type === 'granary')) placeBuilding(this, s, 'granary', { era: c.era, budget: 0 });
    // 시공사를 못 구한 공사는 건설회사가 생기면 맡긴다
    for (const bid of s.buildings) {
      const b = this.buildings.get(bid);
      if (!b || b.done || b.contractor) continue;
      if (!buildRule(b).self || (b.owner && (this.anns.get(b.owner)?.money || 0) > (BUILDINGS[b.type].cost || 0) * 3)) assignContractor(this, b);
      if (!b.contractor && !buildRule(b).self) { s.need = s.need || {}; s.need.builder = (s.need.builder || 0) + 1; }
    }
    // 산업 시대 이후: 집이 모자라면 건설회사나 정부가 연립·아파트를 짓는다 (분양·임대)
    if (c.era >= 4 && (s.needPrev?.homes || 0) >= 3 && chance(0.15) && !s.buildings.some(id => { const b = this.buildings.get(id); return b && !b.done && b.dev; })) {
      const type = HOME_BY_ERA[Math.min(c.era, 7)];
      const cost = BUILDINGS[type].cost || 0;
      const dev = [...this.companies.values()].filter(co => !co.dead && co.ind === 'construction' && co.sid === s.id && co.money > cost * 0.4).sort((x, y) => y.money - x.money)[0];
      const pubOk = !dev && c.treasury > cost * 0.6 && hasConstruction(this, s.id);
      if (dev || pubOk) {
        const b = placeBuilding(this, s, type, { era: c.era, budget: cost * 0.5, name: `${s.name} ${dev ? dev.name.replace(/(건설|건축|종합건설)$/, '') : '시민'} ${BUILDINGS[type].name}` });
        if (b) {
          b.dev = dev ? dev.id : 'gov';
          if (dev) dev.money -= cost * 0.4; else c.treasury -= cost * 0.6;
          assignContractor(this, b, dev?.id);
          this.news('build', `🏢 ${dev ? dev.name : c.name + ' 정부'}이(가) ${s.name}에 ${reul(BUILDINGS[type].name)} 짓기 시작했다 (${BUILDINGS[type].cap}세대)`, { sid: s.id, country: s.country }, 1);
        }
      }
    }
    // 아무도 살지 않는 낡은 집은 허문다 (도시의 세대교체) — 철거 현장이 열리고 철거업체가 해체한다
    // 원시·농경 시대의 움집은 이웃이 그냥 걷어 낸다
    for (const bid of [...s.buildings]) {
      const b = this.buildings.get(bid);
      if (!b || !b.done || b.demo || BUILDINGS[b.type].kind !== 'home' || b.res.length) continue;
      if (BUILDINGS[b.type].era < c.era - 1 && chance(0.03)) { if (c.era <= 1) removeBuilding(this, b); else startDemolition(this, s, b); }
      else if (c.era <= 1 && b.type === 'hut' && knows(this, s, '흙벽 쌓기') && chance(0.04)) removeBuilding(this, b); // 빈 움집은 이웃이 걷어 낸다
    }
    // 불타 무너진 건물도 허물어야 다시 짓는다 (불탄 지 오래고 아무도 다시 짓지 않으면)
    for (const bid of [...s.buildings]) {
      const b = this.buildings.get(bid);
      if (b && b.burnt && b.done && !b.demo && !b.res.length && c.era >= 2 && chance(0.02)) startDemolition(this, s, b, '불탄 건물');
    }
    // 사람이 모두 떠난 정착지
    if (pop === 0 && this.clock - s.founded > DAY * 10 && ![...this.anns.values()].some(a => a.alive && a.travel?.to === s.id)) {
      if (!s.abandoned) { s.abandoned = true; this.news('city', `🏚️ ${s.name}은(는) 이제 아무도 살지 않는다`, { sid: s.id, country: s.country }, 1); }
    } else s.abandoned = false;
    this.dirtySettlements.add(s.id);
  }

  daily() {
    this.dfCache.clear();
    this.sinkCache = new Map();
    this.rebuildResidents();
    for (const s of this.settlements.values()) this.settlementDaily(s);
    for (const s of this.settlements.values()) seasonDaily(this, s);   // 농사 주기·사냥감·가축·의례 (seasons.js)
    for (const a of [...this.anns.values()]) if (a.alive) this.annDaily(a);
    for (const co of this.companies.values()) { companyDaily(this, co); if (!co.dead) kitchenDaily(this, co); }
    for (const c of Object.values(this.countries)) this.countryDaily(c);
    nationsDaily(this);
    realmDaily(this);   // 자원·정책·이웃의 움직임·문명 지수
    for (const s of this.settlements.values()) s.pop = this.residents(s.id).length;
    this.rebuildResidents();
    let n = 0; for (const a of this.anns.values()) if (a.alive) n++;
    this.alivePop = n;
    dailyAchievements(this);
    betsDaily(this);
    this.bestScene();
    if (Math.floor(this.clock / DAY) % 7 === 0) { pruneCreations(this); this.pruneDead(); }
  }

  // ── 시계 ──
  step(dt) {
    this.clock += dt;
    this.rebuildResidents();
    for (const a of this.anns.values()) if (a.alive) updateAnn(this, a, dt);
    for (const s of this.settlements.values()) if (s.bus?.open) busTick(this, s, dt);
    for (const s of this.settlements.values()) if (s.fireAt || s.fireOff) safetyTick(this, s);
    askTick(this);
    const m5 = Math.floor(this.clock / 5);
    if (m5 !== this.last5) { this.last5 = m5; firstDayTick(this); realmTick(this); }
    const hr = Math.floor(this.clock / 60);
    if (hr !== this.lastHour) { this.lastHour = hr; challengeHourly(this); joyHourly(this); }
    const day = Math.floor(this.clock / DAY);
    if (day !== this.lastDay) { this.lastDay = day; this.daily(); }
  }
  update(realDtSec) {
    if (this.paused) return;
    let minutes = realDtSec * (this.runScale || this.timeScale) / 60;
    while (minutes > 1e-9) {
      const dt = Math.min(1, minutes);
      this.step(dt);
      minutes -= dt;
    }
  }

  // ── 저장 ──
  toJSON() {
    return {
      v: 1, id: this.id, name: this.name, created: this.created, timeScale: this.timeScale, clock: this.clock, nextIdV: this.nextIdV, paused: !!this.paused, worldSeeded: this.worldSeeded, seededFor: this.seededFor,
      nextEventId: this.nextEventId, countries: this.countries, settlements: [...this.settlements.values()], buildings: [...this.buildings.values()],
      companies: [...this.companies.values()], anns: [...this.anns.values()].map(annSave), creations: [...(this.creations || new Map()).values()], bets: this.bets || [], hunt: this.hunt || null, realm: this.realm || null, birthCredit: this.birthCredit || 0, lifeV: this.lifeV || 2, players: this.players, events: this.events.slice(-300), chat: this.chat.slice(-60),
    };
  }
  static fromJSON(o) {
    const w = new World(o);
    w.nextEventId = o.nextEventId || 1;
    w.countries = o.countries || {};
    for (const s of o.settlements || []) { ensureSite(s); w.settlements.set(s.id, s); }
    for (const b of o.buildings || []) w.buildings.set(b.id, b);
    for (const c of o.companies || []) w.companies.set(c.id, c);
    for (const a of o.anns || []) w.anns.set(a.id, a);
    w.players = o.players || {};
    w.creations = new Map((o.creations || []).map(c => [c.id, c]));
    w.bets = o.bets || [];
    w.hunt = o.hunt || null;
    w.realm = o.realm || null;
    w.birthCredit = o.birthCredit || 0;
    w.events = o.events || [];
    w.chat = o.chat || [];
    w.lastDay = Math.floor(w.clock / DAY);
    w.paused = !!o.paused;
    for (const p of Object.values(w.players)) { p.ach = p.ach || {}; p.inbox = p.inbox || []; p.asks = p.asks || []; p.askLog = p.askLog || []; if (p.eraAtJoin == null) p.eraAtJoin = 0; }
    // 한 계정 = 앤 한 명: 예전에 여러 명을 투입했거나 아이가 '내 앤'으로 따라붙은 경우, 처음 투입한 한 명만 남긴다
    for (const p of Object.values(w.players)) {
      const alive = p.anns.map(id => w.anns.get(id)).filter(a => a?.alive && a.owner === p.id);
      const keep = alive.find(a => a.id === p.main) || alive.find(a => a.pdeploy) || alive[0] || null;
      p.main = keep ? keep.id : (p.main ?? null);
      for (const a of w.anns.values()) if (a.alive && a.owner === p.id && a !== keep) { a.owner = null; a.ask = null; }
      p.anns = p.anns.filter(id => { const a = w.anns.get(id); return !a || !a.alive || a === keep; });
      p.asks = (p.asks || []).filter(q => !keep || q.ann == null || q.ann === keep.id);
    }
    w.lifeV = o.lifeV || 1;
    w.migrateLife();   // 압축된 인생 (한 살 = 게임 48일) 이전 저장본
    migrateStart(w);
    w.rebuildResidents();
    migrateTribes(w, seedVillage);
    migrateEarlyEconomy(w);
    w.seedWorld();
    return w;
  }

  // ── 클라이언트용 ──
  summary() {
    const alive = [...this.anns.values()].filter(a => a.alive).length;
    const d = dateOf(this.clock);
    return {
      id: this.id, name: this.name, created: this.created, timeScale: this.timeScale, clock: this.clock,
      date: `${d.year}년 ${d.month}월 ${d.day}일`, players: Object.values(this.players).filter(p => p.anns.length).length, population: alive,   // 앤을 보낸 사람만 센다 (시작하다 만 손님은 빼고)
      countries: Object.keys(this.countries).length, paused: !!this.paused,
    };
  }
  /** 가계도: 조부모 · 부모 · 나(배우자·형제자매) · 자녀 · 손주 · 증손주, 그리고 대를 이어 온 내 앤들 */
  familyTree(id) {
    const a = this.anns.get(+id);
    if (!a) return null;
    const now = this.clock;
    const node = x => {
      if (!x) return null;
      const sp = x.spouse != null ? this.anns.get(x.spouse) : null;
      const age = Math.floor(((x.alive ? now : x.died ?? now) - x.born) / LIFE);
      return {
        id: x.id, n: x.name, g: x.gender, lk: x.look, age, al: x.alive, gen: x.gen || 1,
        o: x.owner || null, on: x.owner ? this.players[x.owner]?.name || null : null, j: x.alive ? jobTitle(this, x) : null,
        sp: sp ? { id: sp.id, n: sp.name, al: sp.alive, o: sp.owner || null } : null, kids: x.kids.length,
      };
    };
    const get = ids => ids.map(i => this.anns.get(i)).filter(Boolean);
    const parents = get(a.parents);
    const grand = parents.flatMap(p => get(p.parents));
    const sibs = get([...new Set(parents.flatMap(p => p.kids))].filter(i => i !== a.id));
    const kids = get(a.kids).sort((p, q) => p.born - q.born);
    const grandkids = kids.flatMap(k => get(k.kids)).sort((p, q) => p.born - q.born);
    const great = grandkids.flatMap(k => get(k.kids)).sort((p, q) => p.born - q.born);
    // 대를 이어 온 앤들 (이 앤을 가진 플레이어의 앤들, 들어온 차례대로)
    const owner = a.owner ? this.players[a.owner] : Object.values(this.players).find(p => p.anns.includes(a.id));
    const line = owner ? get(owner.anns).map(x => ({ id: x.id, n: x.name, al: x.alive, gen: x.gen || 1, age: Math.floor(((x.alive ? now : x.died ?? now) - x.born) / LIFE) })) : [];
    let alive = 0;
    for (const x of [a, ...kids, ...grandkids, ...great]) if (x.alive) alive++;
    return {
      me: node(a), grand: grand.map(node), parents: parents.map(node), sibs: sibs.slice(0, 12).map(node),
      kids: kids.slice(0, 30).map(node), grandkids: grandkids.slice(0, 40).map(node), great: great.slice(0, 40).map(node),
      line, owner: owner ? { id: owner.id, name: owner.name, color: owner.color } : null,
      counts: { kids: kids.length, grandkids: grandkids.length, great: great.length, alive },
    };
  }

  annMeta(a) {
    const c = this.countries[a.country];
    return {
      id: a.id, n: a.name, g: a.gender, o: a.owner, c: a.country, s: a.sid, b: a.born, al: a.alive, d: a.died, j: jobTitle(this, a),
      h: a.home, sp: a.spouse, p: a.partner, lk: a.look, ld: titleOf(this, a), gen: a.gen, tr: a.travel ? 1 : 0,
      jk: a.job?.id || null, ceo: !!a.job?.ceo, sc: a.school?.name || null, cr: a.car ? 1 : 0,
    };
  }
  annPos(a) {
    const row = [a.id, a.sid, Math.round(a.x * 10) / 10, Math.round(a.z * 10) / 10, a.alive ? (a.act ? a.act.type : 'idle') : 'dead', a.act?.target || 0, a.travel ? 1 : 0, a.act?.ph === 'move' ? 1 : 0];
    // 탈것: 1 자동차, 2 버스 승객, 3 버스 기사 + 이번 틱에 지난 모퉁이들
    const m = a.alive ? vehicleMode(a) : 0;
    if (m) row.push(m, a._via?.length ? a._via : 0);
    return row;
  }
  buildingOut(b) {
    let crew = 0;
    if (!b.done && b.contractor) { const co = this.companies.get(b.contractor); if (co) for (const id of co.emp) if (this.anns.get(id)?.job?.site === b.id) crew++; }
    return { id: b.id, sid: b.sid, type: b.type, name: b.name, x: b.x, z: b.z, w: b.w, d: b.d, h: b.h, done: b.done, p: Math.round(b.progress / b.work * 100) / 100, era: b.era, co: b.co, owner: b.owner, res: b.res.length,
      ct: b.contractor || null, crew, work: b.work, started: b.started, built: b.built, stalled: !!b.stalled, dev: b.dev || null,
      ...(b.infra ? { infra: true, segs: b.segs, segDone: b.segDone || 0, grade: b.grade, perSeg: b.perSeg } : {}), ...fireOut(this, b),
      mh: Math.round(b.mh || 0), ...(b.demo ? { demo: b.demoP || 0 } : {}), ...(b.target ? { target: b.target } : {}),
      ...(b.project ? { project: true, node: b.node, stage: b.stage || 0, stages: b.stages.map(x => [x.name, x.mh, x.trade, x.cure || 0]), wait: b.waitUntil && b.waitUntil > this.clock ? Math.round(b.waitUntil) : 0, waitName: b.waitName || null, maxCrew: b.maxCrew } : {}) };
  }
  settlementOut(s) {
    const inst = [];
    for (const co of this.companies.values()) if (co.sid === s.id && !co.dead) inst.push(co.pub ? co.ind : 'co:' + co.ind);
    return {
      id: s.id, name: s.name, country: s.country, tribe: s.tribe || null, lon: s.lon, lat: s.lat, level: s.level, levelName: SETTLEMENT_LEVELS[s.level].name, pop: s.pop, food: Math.round(s.food), founded: s.founded, abandoned: !!s.abandoned, radius: Math.round(s.radius),
      site: s.site, feat: siteFeatures(s), weather: s.weather || null, need: s.needPrev || {}, inst, roads: s.roads || {}, snow: Math.round((s.snow || 0) * 100) / 100,
      signals: s.signals || {}, culture: townCulture(this, s.id), nature: natureOut(this, s),
      bus: s.bus ? { open: !!s.bus.open, co: s.bus.co, len: Math.round(s.bus.len), buses: s.bus.buses.length, stops: s.bus.stops.map(st => ({ name: st.name, pos: st.pos, built: !!st.built })) } : null,
      flowTop: Object.entries(s.flowAvg || {}).sort((a, b) => b[1] - a[1]).slice(0, 3),
    };
  }
  countryOut(c) {
    const L = c.leader && this.anns.get(c.leader);
    return {
      code: c.code, name: c.name, land: c.land || c.name, modern: c.modern || getCountry(c.code)?.name || c.name, era: c.era, eraName: ERAS[c.era].name, tech: Math.round(c.tech), nextTech: ERAS[c.era + 1]?.tech ?? null, curTech: ERAS[c.era].tech,
      nation: c.nation ? { name: c.nation.name, founded: c.nation.founded, founder: c.nation.founder, founderName: c.nation.founderName, tribe: c.nation.tribe } : null,
      tribes: tribesOut(this, c), waitNation: !!c.waitNation && !c.nation,
      wars: Object.entries(c.wars || {}).map(([k, w]) => ({ with: k, name: w.name, since: w.since, score: w.att === c.code ? w.score : -w.score, battles: w.battles })),
      drel: Object.fromEntries(Object.entries(c.drel || {}).map(([k, v]) => [k, Math.round(v)])),
      leader: L ? { id: L.id, name: L.name, title: leaderTitle(c) } : null, pop: c.pop, treasury: Math.round(c.treasury), tax: Math.round(c.tax * 100),
      discoveries: c.discoveries, capital: c.capital, history: c.history.slice(-40), founded: c.founded, topEdu: c.topEdu || 0,
      civ: civOut(c),
      media: mediaOut(this, c),
      faiths: religionOut(c),
    };
  }
  companyOut(co) {
    let cap = 0;
    for (const bid of [co.b, ...(co.bx || [])]) { const b = this.buildings.get(bid); if (b) cap += BUILDINGS[b.type]?.jobs || 6; }
    // 직원 평균 연봉(만원)과 직무 구성
    let paySum = 0, n = 0;
    const roles = {};
    for (const id of co.emp) { const e = this.anns.get(id); if (!e?.job) continue; paySum += annualOf(fullDayPay(this, e, e.job.id, co), e.job.id); n++; roles[e.job.id] = (roles[e.job.id] || 0) + 1; }
    return { id: co.id, name: co.name, ind: co.ind, pub: co.pub, indName: co.pub ? PUBLIC[co.ind].name : INDUSTRIES[co.ind].name, sid: co.sid, country: co.country, ceo: co.ceo, founder: co.founder, emp: co.emp.length, slots: co.slots, cap, sites: (co.sites || []).length, money: Math.round(co.money), founded: co.founded, dead: co.dead, b: co.b, depts: co.depts || null, pay: n ? Math.round(paySum / n) : 0, roles };
  }
  playerOut(p) { return { id: p.id, name: p.name, country: p.country, color: p.color, anns: p.anns.length, alive: p.anns.filter(id => this.anns.get(id)?.alive).length, joined: p.joined }; }

  initPayload() {
    return {
      world: this.summary(),
      countries: Object.values(this.countries).map(c => this.countryOut(c)),
      settlements: [...this.settlements.values()].map(s => this.settlementOut(s)),
      buildings: [...this.buildings.values()].map(b => this.buildingOut(b)),
      companies: [...this.companies.values()].filter(c => !c.dead).map(c => this.companyOut(c)),
      players: Object.values(this.players).map(p => this.playerOut(p)),
      anns: [...this.anns.values()].map(a => this.annMeta(a)),
      pos: [...this.anns.values()].filter(a => a.alive).map(a => this.annPos(a)),
      events: this.events.slice(-120),
      chat: this.chat.slice(-40),
    };
  }

  tickPayload() {
    // 위치는 바뀐 앤만 보낸다 (휴대폰 데이터 절약). 15초마다 한 번은 전부 보내서 놓친 것을 맞춘다
    this.tickN = (this.tickN || 0) + 1;
    const full = this.tickN % 15 === 0;
    const last = this._lastPos || (this._lastPos = new Map());
    const pos = [];
    for (const a of this.anns.values()) {
      if (!a.alive && !this.dirtyAct.has(a.id)) { last.delete(a.id); continue; }
      const row = this.annPos(a), key = row.join(',');
      if (a._via) a._via = null;
      if (full || last.get(a.id) !== key) { pos.push(row); last.set(a.id, key); }
    }
    const p = { clock: this.clock, pos };
    if (full) p.full = 1;
    // 버스: 달리는 버스는 매 틱
    const buses = [];
    for (const s of this.settlements.values()) for (const b of s.bus?.buses || []) {
      if (!b.on && !full && !b._was) continue;
      buses.push([b.id, s.id, Math.round((b.x || 0) * 10) / 10, Math.round((b.z || 0) * 10) / 10, Math.round((b.h || 0) * 100) / 100, b.riders.length, b.on ? 1 : 0, b._via?.length ? b._via : 0, b.no]);
      b._was = b.on; b._via = null;
    }
    if (buses.length) p.buses = buses;
    if (this.dirtyAnnMeta.size) p.anns = [...this.dirtyAnnMeta].map(id => this.anns.get(id)).filter(Boolean).map(a => this.annMeta(a));
    if (this.dirtyBuildings.size) p.buildings = [...this.dirtyBuildings].map(id => this.buildings.get(id)).filter(Boolean).map(b => this.buildingOut(b));
    if (this.removedBuildings.size) p.removed = [...this.removedBuildings];
    if (this.dirtySettlements.size) p.settlements = [...this.dirtySettlements].map(id => this.settlements.get(id)).filter(Boolean).map(s => this.settlementOut(s));
    if (full && this._techDirty?.size) { for (const k of this._techDirty) this.dirtyCountries.add(k); this._techDirty.clear(); }
    if (this.dirtyCountries.size) p.countries = [...this.dirtyCountries].map(c => this.countries[c]).filter(Boolean).map(c => this.countryOut(c));
    if (this.dirtyCompanies.size) p.companies = [...this.dirtyCompanies].map(id => this.companies.get(id)).filter(Boolean).map(c => this.companyOut(c));
    if (this.newEvents.length) p.events = this.newEvents;
    if (this.newChat.length) p.chat = this.newChat;
    return p;
  }

  /** 집(건물)을 눌렀을 때: 누가 살고 지금 무엇을 하는지, 어떻게 지어진 집인지, 오늘 이 집에서 있었던 일 */
  buildingDetail(bid) {
    const b = this.buildings.get(bid);
    if (!b) return null;
    const def = BUILDINGS[b.type] || {};
    const s = this.settlements.get(b.sid);
    const owner = b.owner != null ? this.anns.get(b.owner) : null;
    const [dx, dz] = doorPoint(b);
    const nm = id => this.anns.get(id)?.name || null;
    const roleOf = a => {
      if (!owner) return '사는 사람';
      if (a.id === owner.id) return '집주인';
      if (owner.spouse === a.id) return a.gender === 'F' ? '아내' : '남편';
      if (owner.kids.includes(a.id)) return a.gender === 'F' ? '딸' : '아들';
      if (owner.parents.includes(a.id)) return a.gender === 'F' ? '어머니' : '아버지';
      if (a.parents.some(p => owner.kids.includes(p))) return a.gender === 'F' ? '손녀' : '손자';
      if (a.parents.some(p => owner.parents.includes(p))) return '형제자매';
      if (owner.spouse && (this.anns.get(owner.spouse)?.parents || []).includes(a.id)) return a.gender === 'F' ? '장모·시어머니' : '장인·시아버지';
      return '함께 사는 사람';
    };
    const row = (a, role) => {
      const act = a.act, A = ACTS[act?.type] || null;
      const here = !a.travel && a.sid === b.sid && Math.hypot(a.x - dx, a.z - dz) < 18;
      const tgt = act?.target != null ? this.anns.get(act.target) : null;
      const th = a.th?.[a.th.length - 1];
      return {
        id: a.id, n: a.name, g: a.gender, age: Math.floor(ageOf(a, this.clock)), role, alive: a.alive, owner: a.owner || null,
        job: jobTitle(this, a), school: a.school?.name || null, title: titleOf(this, a),
        act: a.travel ? 'travel' : act?.type || 'idle', label: a.travel ? (a.travel.where ? `${a.travel.where}에 감` : '먼 길을 떠남') : A?.label || '쉬는 중', emoji: a.travel ? '🧭' : A?.emoji || '🙂',
        moving: act?.ph === 'move', with: tgt ? tgt.name : null, topic: act?.topic || null, here,
        mood: Math.round(a.mood), emo: a.emo?.k || null, stress: Math.round(a.stress || 0), sick: (a.sick || 0) > 0.2,
        thought: th && this.clock - th.t < DAY * 2 ? th.text : null, money: Math.round(a.money),
      };
    };
    const residents = b.res.map(id => this.anns.get(id)).filter(a => a && a.alive)
      .sort((x, y) => (x.id === owner?.id ? -1 : y.id === owner?.id ? 1 : 0) || x.born - y.born).map(a => row(a, roleOf(a)));
    // 일터: 그곳에서 일하는 사람들
    const co = b.co != null ? this.companies.get(b.co) : null;
    const workers = co && !co.dead ? co.emp.map(id => this.anns.get(id)).filter(a => a && a.alive).slice(0, 40).map(a => row(a, a.job?.ceo ? '대표' : jobTitle(this, a))) : [];
    // 오늘 이 집 사람들의 하루 (최근 것부터)
    const today = [];
    for (const r of residents) { const a = this.anns.get(r.id); for (const e of (a.today || []).slice(-5)) today.push({ h: e.h, e: e.e, x: e.x, who: a.name }); }
    today.sort((p, q) => q.h - p.h);
    const helpers = (b.helpers || []).map(nm).filter(Boolean);
    const builder = b.contractor ? this.companies.get(b.contractor)?.name || null : null;
    const memories = owner ? (owner.mem || []).filter(m => m.k === 'home').slice(-4).map(m => ({ t: m.t, text: m.text })) : [];
    return {
      id: b.id, type: b.type, typeName: def.name || b.type, kind: def.kind || null, name: b.name, sid: b.sid, town: s?.name || '', era: b.era,
      done: b.done, p: Math.round(b.progress / b.work * 100), started: b.started, built: b.built || null, mh: Math.round(b.mh || 0),
      owner: owner ? { id: owner.id, n: owner.name, alive: owner.alive } : null, cap: def.cap || null,
      helpers, builder, burnt: !!b.burnt, fire: !!b.fire, demo: b.demo != null,
      residents, workers, company: co ? { id: co.id, name: co.name, ind: co.pub ? (PUBLIC[co.ind]?.name || co.ind) : (INDUSTRIES[co.ind]?.name || co.ind), emp: co.emp.length, founded: co.founded } : null,
      today: today.slice(0, 10), memories,
      money: residents.reduce((t, r) => t + (r.money || 0), 0),
    };
  }

  annDetail(id) {
    const a = this.anns.get(id);
    if (!a) return null;
    const now = a.alive ? this.clock : a.died;
    const age = ageOf(a, now);
    const nm = x => { const b = x && this.anns.get(x); return b ? { id: b.id, name: b.name, alive: b.alive } : null; };
    const rels = Object.entries(a.rels).map(([id, r]) => {
      const b = this.anns.get(+id);
      return b ? { id: +id, name: b.name, alive: b.alive, k: r.k, kind: RELATION_NAMES[r.k] || r.k, f: Math.round(r.f), a: Math.round(r.a), t: Math.round(r.t), r: Math.round(r.r), op: opinionText(r) } : null;
    }).filter(Boolean).sort((x, y) => (y.f + Math.abs(y.a) + y.r) - (x.f + Math.abs(x.a) + x.r)).slice(0, 24);
    const act = a.act;
    const s = this.settlements.get(a.sid);
    const c = this.countries[a.country];
    const home = a.home && this.buildings.get(a.home);
    const co = a.job?.co && this.companies.get(a.job.co);
    const siblings = new Set();
    for (const pid of a.parents) { const p = this.anns.get(pid); if (p) for (const k of p.kids) if (k !== a.id) siblings.add(k); }
    return {
      ...this.annMeta(a), age: Math.floor(age), ageExact: age, stage: STAGE_NAMES[ageStage(age)], culture: a.culture, orient: a.orient, art: creationsOf(this, a),
      tr: a.tr, ab: a.ab, amb: a.amb, val: a.val, goals: a.goals, sk: a.sk, skillNames: SKILLS, traitNames: TRAIT_NAMES, abilityNames: ABILITY_NAMES,
      nd: a.nd, mood: Math.round(a.mood), stress: Math.round(a.stress), health: Math.round(a.health), conf: Math.round(a.conf), emo: a.emo,
      money: Math.round(a.money), edu: Math.round(a.edu), rep: Math.round(a.rep), fame: Math.round(a.fame), sick: Math.round(a.sick), cause: a.cause,
      job: a.job ? { title: jobTitle(this, a), id: a.job.id, name: JOBS[a.job.id]?.name, since: a.job.since, rank: a.job.rank, sat: Math.round(a.job.sat), co: co ? { id: co.id, name: co.name } : null, ceo: a.job.ceo } : null,
      career: a.career.slice(-10), retired: a.retired,
      family: { spouse: nm(a.spouse), partner: nm(a.partner), parents: a.parents.map(nm).filter(Boolean), kids: a.kids.map(nm).filter(Boolean), siblings: [...siblings].map(nm).filter(Boolean) },
      preg: a.preg ? { due: a.preg.due } : null,
      rels,
      act: act ? { type: act.type, label: ACTS[act.type]?.label, emoji: ACTS[act.type]?.emoji, ph: act.ph, target: nm(act.target), topic: act.topic, line: act.line, until: act.until,
        trip: act.ph === 'move' && act.trip ? (act.trip.mode === 'car' ? { k: 'car', stop: !!act.trip.stop } : { k: 'bus', leg: act.trip.leg, board: this.settlements.get(a.sid)?.bus?.stops[act.trip.board]?.name, alight: this.settlements.get(a.sid)?.bus?.stops[act.trip.alight]?.name }) : null,
        drive: a.drive && act.type === 'work' ? true : false } : null,
      mem: a.mem.slice(-30).reverse(), th: a.th.slice(-25).reverse(), why: a.why, life: a.life,
      home: home ? { id: home.id, name: home.name, done: home.done } : null,
      settlement: s ? { id: s.id, name: s.name } : null, country: c ? { code: c.code, name: c.name } : null,
      owner: a.owner && this.players[a.owner] ? { id: a.owner, name: this.players[a.owner].name, color: this.players[a.owner].color } : null,
      techMade: Math.round(a.techMade || 0), discoveries: a.discoveries || [], wantsMigrate: a.wantsMigrate || null,
      school: a.school ? { name: a.school.name, key: a.school.key, grade: Math.round(a.school.grade), since: a.school.since } : null,
      eduLv: a.eduLv || 0, eduName: EDU_NAMES[a.eduLv || 0], born: a.born, pdeploy: !!a.pdeploy,
      today: a.today || [], yesterday: a.yesterday || [], shift: a.job && JOBS[a.job.id]?.shift ? shiftOf(this, a).label : null,
      site: a.job?.site && this.buildings.get(a.job.site) ? { id: a.job.site, name: siteName(this, this.buildings.get(a.job.site)), p: Math.round(this.buildings.get(a.job.site).progress / this.buildings.get(a.job.site).work * 100) } : null,
      fin: this.finOut(a, co, home),
      voice: a.owner ? { heed: Math.round(a.heed ?? 60), ask: !!a.ask } : null,
      army: a.army ? { branch: a.army.branch, since: a.army.since, until: a.army.until } : null,
      leave: a.leave && a.leave.until > this.clock ? { why: a.leave.why, from: a.leave.from, until: a.leave.until } : null,
      engaged: a.engaged ? { to: nm(a.engaged.to), date: a.engaged.date } : null,
      travel: a.travel ? { kind: a.travel.kind || 'move', where: a.travel.where || null, until: a.travel.until } : null,
      wedAt: a.wedAt ?? null, cohab: !!a.cohab,
      food: a.alive ? (diet(this, a), foodOut(this, a)) : null,
      ill: a.alive ? illOut(this, a) : null,
      rel: faithOut(a),
      ...starOut(this, a),
    };
  }
  /** 돈: 연봉, 이번 달·지난달 가계부, 재산, 집, 차 (모두 원) */
  finOut(a, co, home) {
    const c = this.countries[a.country];
    const salary = a.job ? annualOf(fullDayPay(this, a, a.job.id, co || null), a.job.id) : 0;
    const spouseHome = a.spouse && this.anns.get(a.spouse)?.home === a.home;
    const housing = !home ? '집 없음' : home.dev ? '월세' : home.owner === a.id || (spouseHome && home.owner === a.spouse) ? '자가' : home.owner != null ? '가족 집에 함께' : '공동 거처';
    return { cash: Math.round(a.money * 100) / 100, salary: Math.round(salary * 100) / 100, era: c?.era ?? 0, led: ledgerOut(a.led), prev: ledgerOut(a.ledPrev), housing, car: !!a.car };
  }
}

// 저장용 앤: 사람이 수천 명이면 저장본이 커지므로, 소수점을 줄이고 잠깐 쓰는 값은 빼고 저장한다 (살아 있는 값은 그대로)
const r2 = v => Math.round(v * 100) / 100;
function roundNums(o) { if (!o || typeof o !== 'object') return o; const c = {}; for (const k in o) { const v = o[k]; c[k] = typeof v === 'number' ? r2(v) : v; } return c; }
function annSave(a) {
  const o = {};
  for (const k in a) if (k[0] !== '_') o[k] = a[k];
  const rels = {};
  for (const id in a.rels) {
    const r = a.rels[id], c = {};
    for (const k in r) { const v = r[k]; if (k === 'fl' && (!v || !Object.keys(v).length)) continue; c[k] = typeof v === 'number' ? (k === 'last' || k === 'since' ? Math.round(v) : r2(v)) : v; }
    rels[id] = c;
  }
  o.rels = rels;
  for (const k of ['tr', 'ab', 'sk', 'nd', 'val']) if (a[k]) o[k] = roundNums(a[k]);
  if (typeof a.x === 'number') { o.x = Math.round(a.x * 10) / 10; o.z = Math.round(a.z * 10) / 10; }
  if (!a.owner && a.th?.length > 15) o.th = a.th.slice(-15);
  return o;
}

function sanitizeSpec(raw = {}) {
  const num = (v, d, lo = 1, hi = 100) => clamp(Math.round(v != null && v !== '' && Number.isFinite(+v) ? +v : d), lo, hi);
  const rnd = (sd = 18) => clamp(Math.round(50 + gauss() * sd), 5, 95);
  const traits = {}, abilities = {};
  // 정하지 않은 값은 무작위 (모두가 똑같은 사람이 되지 않도록)
  for (const k of ['O', 'C', 'E', 'A', 'N']) traits[k] = num(raw.traits?.[k], rnd());
  for (const k of ['int', 'ath', 'cre', 'cha', 'hea']) abilities[k] = num(raw.abilities?.[k], rnd(15));
  // 능력치 총합 제한 (슈퍼맨 방지)
  const sum = Object.values(abilities).reduce((s, v) => s + v, 0);
  if (sum > 300) for (const k in abilities) abilities[k] = Math.max(1, Math.round(abilities[k] * 300 / sum));
  const name = String(raw.name || '').trim().slice(0, 20) || '이름없음';
  return {
    name, gender: raw.gender === 'F' ? 'F' : 'M', age: num(raw.age, 22, 16, 45), traits, abilities, ambition: num(raw.ambition, rnd(22)),
    sty: styleOf(raw.sty),
    start: raw.start === 'baby' ? 'baby' : 'youth',   // 열일곱 살로 시작(기본) · 아기로 태어나기
    orient: ['straight', 'gay', 'bi'].includes(raw.orient) ? raw.orient : undefined,
  };
}

// 받침에 따른 조사 (지역 도우미)
function ro_(w) { const c = w.charCodeAt(w.length - 1); const b = c >= 0xac00 && c <= 0xd7a3 ? (c - 0xac00) % 28 : 0; return b && b !== 8 ? '으로' : '로'; }
function ga_(w) { const c = w.charCodeAt(w.length - 1); const b = c >= 0xac00 && c <= 0xd7a3 ? (c - 0xac00) % 28 : 0; return b ? '이' : '가'; }
