// 클라이언트 쪽 세계 상태. 서버의 init/tick 을 받아 갱신하고, 앤 위치는 부드럽게 보간한다.

export const MIN_DAY = 1440, MIN_YEAR = 525600;
// 한 살 = 게임 48일 (현실 이틀) — 서버 util.js LIFE 와 같다
export const MIN_LIFE = 48 * 1440;
const MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
export function dateOf(min) {
  const dayN = Math.floor(min / MIN_DAY);
  const year = Math.floor(dayN / 365) + 1;
  let doy = dayN % 365, m = 0;
  while (doy >= MONTH_DAYS[m]) { doy -= MONTH_DAYS[m]; m++; }
  const mod = ((min % MIN_DAY) + MIN_DAY) % MIN_DAY;
  return { year, month: m + 1, day: doy + 1, hour: Math.floor(mod / 60), minute: Math.floor(mod % 60), doy: dayN % 365 };
}
// 세계가 열리기 전 (열일곱 살로 시작한 앤의 어린 시절): 'N년 전'으로
export const fmtDate = min => { if (min < 0) return `세계가 열리기 ${Math.max(1, Math.round(-min / 525600))}년 전`; const d = dateOf(min); return `${d.year}년 ${d.month}월 ${d.day}일`; };
export const fmtTime = min => { const d = dateOf(min); return `${String(d.hour).padStart(2, '0')}:${String(d.minute).padStart(2, '0')}`; };
export const fmtDateTime = min => `${fmtDate(min)} ${fmtTime(min)}`;
export const localHour = (min, lon) => ((((min / 60) + lon / 15) % 24) + 24) % 24;

/** 앞 위치 → 지나간 모퉁이들 → 지금 위치 (모퉁이가 없으면 null: 곧은 보간) */
function pathOf(x0, z0, via, x1, z1) {
  if (!via || !via.length) return null;
  const pts = [[x0, z0]];
  for (let i = 0; i + 1 < via.length; i += 2) pts.push([via[i], via[i + 1]]);
  pts.push([x1, z1]);
  const cum = [0];
  for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  return { pts, cum, len: cum[cum.length - 1] };
}
function alongPath(P, k) {
  const target = P.len * k;
  for (let i = 1; i < P.pts.length; i++) {
    if (P.cum[i] >= target) {
      const seg = P.cum[i] - P.cum[i - 1] || 1, f = (target - P.cum[i - 1]) / seg;
      const a = P.pts[i - 1], b = P.pts[i];
      return { x: a[0] + (b[0] - a[0]) * f, z: a[1] + (b[1] - a[1]) * f, h: Math.atan2(b[0] - a[0], b[1] - a[1]) };
    }
  }
  const e = P.pts[P.pts.length - 1];
  return { x: e[0], z: e[1] };
}

export class GameState {
  constructor() {
    this.reset();
  }
  reset() {
    this.world = null;
    this.clock = 0;
    this.clockAt = performance.now();
    this.scale = 24;
    this.countries = new Map();
    this.settlements = new Map();
    this.buildings = new Map();
    this.companies = new Map();
    this.players = new Map();
    this.anns = new Map(); // 메타
    this.pos = new Map();  // id -> {sid, x, z, px, pz, t0, act, target, moving, mode, path}
    this.buses = new Map(); // id -> {sid, x, z, px, pz, t0, path, h, riders, on, no}
    this.events = [];
    this.chat = [];
    this.listeners = {};
    this.dirty = { buildings: new Set(), settlements: true, countries: true, anns: true };
  }
  on(ev, fn) { (this.listeners[ev] ||= []).push(fn); }
  emit(ev, data) { for (const fn of this.listeners[ev] || []) fn(data); }

  /** 현재 게임 시각 (틱 사이도 보간) */
  now() {
    return this.clock + (performance.now() - this.clockAt) / 1000 * this.scale / 60;
  }

  applyInit(m) {
    this.world = m.world;
    this.clock = m.world.clock;
    this.clockAt = performance.now();
    this.scale = m.world.paused ? 0 : m.world.timeScale || 24;
    this.countries.clear(); this.settlements.clear(); this.buildings.clear(); this.companies.clear(); this.players.clear(); this.anns.clear(); this.pos.clear(); this.buses.clear();
    for (const c of m.countries) this.countries.set(c.code, c);
    for (const s of m.settlements) this.settlements.set(s.id, s);
    for (const b of m.buildings) this.buildings.set(b.id, b);
    for (const c of m.companies) this.companies.set(c.id, c);
    for (const p of m.players) this.players.set(p.id, p);
    for (const a of m.anns) this.anns.set(a.id, a);
    this.applyPos(m.pos, true);
    this.events = m.events || [];
    this.chat = m.chat || [];
    this.dirty.all = true;
    this.emit('init');
  }

  applyPos(list, snap = false, full = false) {
    const t = performance.now();
    const seen = new Set();
    for (const [id, sid, x, z, act, target, travel, moving, mode = 0, via = 0] of list) {
      seen.add(id);
      let p = this.pos.get(id);
      if (!p || snap || p.sid !== sid) {
        p = { sid, x, z, px: x, pz: z, t0: t, act, target, travel, moving, heading: 0 };
        this.pos.set(id, p);
      } else {
        const cur = this.interp(p, t);
        p.px = cur.x; p.pz = cur.z;
        if (Math.hypot(x - p.x, z - p.z) > 0.05) p.heading = Math.atan2(x - cur.x, z - cur.z);
        p.x = x; p.z = z; p.t0 = t;
        p.path = pathOf(cur.x, cur.z, via, x, z);
      }
      p.mode = mode;
      if (p.act !== act) { p.act = act; p.actAt = t; }
      p.target = target; p.travel = travel; p.moving = moving; p.sid = sid;
    }
    // 바뀐 앤만 오므로, 빠진 앤 정리는 전체가 올 때만
    if (full) for (const id of this.pos.keys()) if (!seen.has(id)) { const a = this.anns.get(id); if (!a || !a.al) this.pos.delete(id); }
    for (const [id, , , , act] of list) if (act === 'dead' && !this.anns.get(id)?.al) setTimeout(() => { if (!this.anns.get(id)?.al) this.pos.delete(id); }, 1500);
  }

  /** 1초 간격 위치 사이를 보간. 차·버스는 지나간 모퉁이를 따라 (길을 가로지르지 않게) */
  interp(p, t = performance.now()) {
    const k = Math.min(1, (t - p.t0) / 1000);
    if (p.path) return alongPath(p.path, k);
    return { x: p.px + (p.x - p.px) * k, z: p.pz + (p.z - p.pz) * k };
  }

  applyBuses(list) {
    const t = performance.now(), seen = new Set();
    for (const [id, sid, x, z, h, riders, on, via, no] of list) {
      seen.add(id);
      let b = this.buses.get(id);
      if (!b || b.sid !== sid) { b = { sid, x, z, px: x, pz: z, t0: t }; this.buses.set(id, b); }
      else { const cur = this.interp(b, t); b.px = cur.x; b.pz = cur.z; b.x = x; b.z = z; b.t0 = t; b.path = pathOf(cur.x, cur.z, via, x, z); }
      Object.assign(b, { h, riders, on, no });
    }
    for (const [id, b] of this.buses) if (!seen.has(id) && !b.on) this.buses.delete(id);
  }

  applyTick(m) {
    this.clock = m.clock;
    this.clockAt = performance.now();
    if (m.scale != null) this.scale = m.scale; // 0 = 운영자가 일시정지한 서버
    if (m.anns) { for (const a of m.anns) this.anns.set(a.id, a); this.dirty.anns = true; }
    if (m.pos) this.applyPos(m.pos, false, !!m.full);   // 없으면 바로 뒤에 'pos' 로 따로 온다 (보고 있는 마을 것만)
    if (m.buses) this.applyBuses(m.buses);
    if (m.buildings) for (const b of m.buildings) { this.buildings.set(b.id, b); this.dirty.buildings.add(b.sid); }
    if (m.removed) for (const id of m.removed) { const b = this.buildings.get(id); if (b) { this.dirty.buildings.add(b.sid); this.buildings.delete(id); } }
    if (m.settlements) { for (const s of m.settlements) this.settlements.set(s.id, s); this.dirty.settlements = true; }
    if (m.countries) { for (const c of m.countries) this.countries.set(c.code, c); this.dirty.countries = true; }
    if (m.companies) for (const c of m.companies) { if (c.dead) this.companies.delete(c.id); else this.companies.set(c.id, c); }
    if (m.events) { this.events.push(...m.events); if (this.events.length > 400) this.events.splice(0, this.events.length - 400); }
    if (m.chat) { this.chat.push(...m.chat); if (this.chat.length > 200) this.chat.splice(0, this.chat.length - 200); }
    this.emit('tick', m);
  }

  annName(id) { return this.anns.get(id)?.n || '?'; }
  ageOf(a) { return Math.floor(((a.al ? this.now() : a.d) - a.b) / MIN_LIFE); }
  playerColor(id) { return this.players.get(id)?.color || '#9aa6bf'; }
}

export const state = new GameState();
