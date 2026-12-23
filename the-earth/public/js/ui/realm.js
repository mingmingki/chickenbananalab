// 나랏일 (화면 쪽): 세계 지도의 요충지와 원정 · 문명 지수 · 오늘의 결정 · 외교와 전쟁 · 싸움 다시 보기.
//  · 지구 위 오른쪽 아래의 '나랏일' 단추(🚩)로 연다. 구경꾼은 '나라' 탭에서 지도와 문명 순위만 볼 수 있다.
//  · 규칙은 모두 서버(server/sim/realm.js)가 정한다. 표(자원·요충지·카드·정책)는 shared/realm.js 를 같이 쓴다.
import { RES, SITES, CARDS, CARD_KEYS, POLICY, AXES, LEVELS, levelOf } from '../shared/realm.js';
import { llToVec, arcAt, R } from '../scene/geo.js';
import { resIcon, resBadge, cardIcon, cardFace } from './realmart.js';
import { josa } from './josa.js';

const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const SITE = Object.fromEntries(SITES.map(s => [s.id, s]));
const dur = m => (m < 1 ? '곧' : m < 60 ? `${Math.round(m)}분` : `${Math.floor(m / 60)}시간${Math.round(m % 60) ? ` ${Math.round(m % 60)}분` : ''}`);
const km = v => String(Math.round(v)).replace(/\B(?=(\d{3})+(?!\d))/g, ',') + 'km';
const buzz = p => { try { navigator.vibrate?.(p); } catch { /* */ } };
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const relName = v => (v >= 50 ? ['🤝', '형제 같은 사이'] : v >= 20 ? ['🙂', '사이좋음'] : v > -20 ? ['😐', '그저 그럼'] : v > -50 ? ['😠', '사이 나쁨'] : ['⚔️', '원수']);
const STYLE = { charge: '사나운 성격이라 돌격을 즐겨요', shield: '조심스러운 성격이라 방패를 즐겨요', bow: '영리한 성격이라 활을 즐겨요' };
const MOD = { tech: '기술', power: '싸울 힘', def: '지키는 힘', speed: '군대 걸음', build: '공사' };
/** 갈래마다 어떻게 하면 오르는지 */
const TIP = {
  tech: '배움터·발명 대회 정책이나 석탄·석유 땅이 도움이 돼요', people: '사람이 늘고 새 마을이 서면 올라요. 곡식 땅과 의원이 도와요', wealth: '금 나는 땅과 큰 장 정책이 살림을 키워요',
  culture: '향료 땅과 잔치 정책, 앤이 지은 노래와 이야기가 키워요', power: '군사 훈련 정책과 철광이 힘을 키워요', land: '여러 가지 자원 땅을 차지할수록 크게 올라요', joy: '잔치와 세금 깎기, 소금과 의원이 모두를 웃게 해요',
};
const TABS = [['map', '지도'], ['civ', '문명'], ['today', '결정'], ['diplo', '외교'], ['log', '소식']];
/** 조사만 (굵은 글씨 뒤에 붙일 때) */
const jo = (w, pair) => josa(w, pair).slice(String(w).length);

/** '나랏일' 단추에 붙는 숫자: 지금 할 수 있는 결정이 몇 가지인가 */
export const realmLeft = r => (r ? (r.pol ? 1 : 0) + (r.ev ? 1 : 0) + (r.fl >= r.max ? 1 : 0) : 0);

export class Realm {
  /** api: { get, post(path, body) } · canAct: 내 앤이 있는 플레이어인가 */
  constructor({ hud, w3d, state, sheet, sound, api }) {
    Object.assign(this, { hud, w3d, state, sheet, sound, api });
    this.tab = 'map'; this.sel = null; this.nat = null; this.d = null; this.busy = false; this.pending = [];
  }
  destroy() { this.close(true); }
  err(e) { this.hud.toast(e.message); }
  left(t1) { return Math.max(0, (t1 - this.state.now()) / (this.state.scale || 24)); }   // 현실 분

  // ── 열고 닫기 ──
  async open(tab = 'map') {
    if (this.on) { this.tab = tab; return this.draw(); }
    if (this.opening) return;
    this.opening = true;
    try { this.d = await this.api.get(); } catch (e) { this.err(e); return; } finally { this.opening = false; }
    this.sound.sfx('open');
    this.on = true; this.tab = tab; this.sel = null;
    this.hud.joy?.stopHunt(true, true);
    document.body.classList.add('realming');
    const left = document.getElementById('left');
    this.leftOpen = left && !left.classList.contains('closed');
    left?.classList.add('closed');
    if (this.hud.selected) this.hud.select(null);
    const rig = this.w3d.rig;
    rig.follow = null;
    const cap = this.mine?.cap;
    rig.flyTo({ ...(cap ? { lat: cap[0], lon: cap[1] } : {}), alt: innerWidth < innerHeight ? 15000 : 11000, tilt: 90, heading: 0 });
    this.w3d.onHuntPick = (ll, e) => this.pickAt(e);
    let el = document.getElementById('realm');
    if (!el) { el = document.createElement('section'); el.id = 'realm'; el.className = 'realm'; el.setAttribute('aria-label', '나랏일'); document.body.appendChild(el); }
    el.onclick = e => this.click(e);
    this.el = el; this.draw();
    this.tick = setInterval(() => this.second(), 1000);
    this.poll = setInterval(() => this.reload(), 12000);
    // 자리를 비운 사이 끝난 원정이 있으면 먼저 보여 준다
    const rep = this.pending.map(id => this.d.reports.find(r => r.id === id)).filter(Boolean).at(-1);
    this.pending = [];
    if (rep) setTimeout(() => { if (this.on) this.replay(rep); }, 700);
  }
  close(quiet = false) {
    if (!this.on) return;
    this.on = false;
    clearInterval(this.tick); clearInterval(this.poll);
    document.body.classList.remove('realming');
    this.el?.remove(); this.el = null;
    this.w3d.onHuntPick = null; this.w3d.extraLabels = null; this.w3d.setPaths(null); this.w3d.setLift(0);
    if (this.leftOpen) document.getElementById('left')?.classList.remove('closed');
    this.leftOpen = false;
    if (!quiet) { this.hud.joy ? this.hud.joy.goHome() : this.hud.goHome(); this.hud.pollPlay?.(true); }
  }
  async reload() {
    if (!this.on || this.busy) return;
    try { const d = await this.api.get(); if (this.on && !this.busy) { this.d = d; this.draw(true); } } catch { /* 다음에 다시 */ }
  }
  /** 서버에 명령을 내린다. 성공하면 새 지도를 받아 그린다 */
  async act(path, body, after) {
    if (this.busy) return null;
    this.busy = true;
    try {
      const { result, realm } = await this.api.post(path, body);
      this.d = realm; this.busy = false;
      after?.(result);
      this.draw(); this.hud.pollPlay?.(true);
      return result;
    } catch (e) { this.busy = false; this.sound.sfx('click'); this.err(e); return null; }
  }
  /** 나랏일 알림이 왔다 (hud.onNotes) */
  onNote(n) {
    if (n.rep) this.pending.push(n.rep);
    if (!this.on) return;
    this.reload().then(() => {
      if (!n.rep || !document.getElementById('modal')?.classList.contains('hidden')) return;
      const r = this.d.reports.find(x => x.id === n.rep);
      this.pending = this.pending.filter(x => x !== n.rep);
      if (r) this.replay(r);
    });
  }

  get me() { return this.d?.me || null; }
  get mine() { return this.me && this.d.nations.find(n => n.c === this.me.c); }
  nation(c) { return this.d.nations.find(n => n.c === c); }
  name(c) { return this.nation(c)?.name || c; }
  own(id) { return this.d.sites.find(s => s.id === id) || { c: null, f: 0 }; }
  eraOk(k) { const e = RES[k].era || 0; return !this.mine || this.mine.era >= e; }

  // ── 지구 위의 핀과 길 ──
  pinState(s) {
    const o = this.own(s.id), me = this.me;
    if (!o.c) return this.eraOk(s.k) ? 'free' : 'later';
    if (me && o.c === me.c) return 'mine';
    if (me && (me.wars.some(w => w.c === o.c) || (me.rel[o.c] ?? 0) <= -20)) return 'foe';
    return 'other';
  }
  pins() {
    const L = [], tgt = new Set(this.d.marches.map(m => m.s)), rec = this.recommend()?.id, near = this.w3d.rig.alt < 5200;
    this.near = near;
    for (const s of SITES) {
      const st = this.pinState(s), sel = this.sel === s.id, r = this.me?.reach[s.id];
      const far = r && !r[1] && st !== 'mine';
      L.push({ key: `rl:${s.id}`, cls: `realmpin ${st}${sel ? ' sel' : ''}${tgt.has(s.id) ? ' tgt' : ''}${far ? ' far' : ''}${rec === s.id && !sel ? ' rec' : ''}`, pos: llToVec(s.lat, s.lon, R + 15), pri: sel ? 200 : st === 'mine' ? 90 : 60, html: `<span style="--rc:${RES[s.k].color}">${resIcon(s.k)}</span>${sel || near || rec === s.id ? `<em>${s.n}</em>` : ''}` });
    }
    for (const n of this.d.nations) if (n.cap && (near || n.c === this.me?.c || n.c === this.nat)) L.push({ key: `rlc:${n.c}`, cls: `realmcap${n.c === this.me?.c ? ' mine' : ''}`, pos: llToVec(n.cap[0], n.cap[1], R + 12), pri: 80, html: `<b>${esc(n.name)}</b>` });
    this.base = L;
    this.w3d.setPaths(this.d.marches.map(m => { const s = SITE[m.s]; return { a: m.from, b: [s.lat, s.lon], color: this.me && m.c === this.me.c ? '#ffd23f' : this.me && m.to === this.me.c ? '#ff5a4a' : '#d9d4c7' }; }));
    this.second();
  }
  /** 1초마다: 움직이는 군대와 남은 시간 */
  second() {
    if (!this.on || !this.base) return;
    if (this.near !== this.w3d.rig.alt < 5200) return this.pins();
    const now = this.state.now();
    const army = this.d.marches.map(m => {
      const s = SITE[m.s], t = Math.max(0, Math.min(1, (now - m.t0) / (m.t1 - m.t0))), mine = this.me?.c === m.c, inc = this.me && m.to === this.me.c;
      return { key: `rlm:${m.id}`, cls: `realmarmy${mine ? ' mine' : inc ? ' inc' : ''}`, pos: arcAt(m.from, [s.lat, s.lon], t), pri: 150, html: `<span>${cardIcon('charge')}${dur(this.left(m.t1))}</span>` };
    });
    this.w3d.extraLabels = [...this.base, ...army];
    this.el?.querySelectorAll('[data-t1]').forEach(e => { const v = dur(this.left(+e.dataset.t1)); if (e.textContent !== v) e.textContent = v; });
    if (this.d.marches.some(m => m.t1 <= now) && !this.landed) { this.landed = true; setTimeout(() => { this.landed = false; this.reload(); }, 2500); }
  }
  pickAt(e) {
    const id = this.w3d.labels.hitKey('rl:', e.clientX, e.clientY, 9);
    if (id) return this.select(id);
    if (this.sel) { this.sel = null; this.draw(); }
  }
  select(id, fly = true) {
    const s = SITE[id];
    if (!s) return;
    this.sel = id; this.tab = 'map'; this.sound.sfx('click');
    if (fly) this.w3d.rig.flyTo({ lat: s.lat, lon: s.lon, alt: Math.min(this.w3d.rig.alt, 9000) });
    this.draw();
  }
  /** 지금 갈 만한 빈 땅: 아직 없는 자원, 가까운 순 */
  recommend() {
    const me = this.me;
    if (!me) return null;
    const has = this.mine?.res || {};
    return SITES.filter(s => this.pinState(s) === 'free' && me.reach[s.id]?.[1] && !this.d.marches.some(m => m.s === s.id && m.c === me.c)).sort((a, b) => me.reach[a.id][0] * (has[a.k] ? 2.2 : 1) - me.reach[b.id][0] * (has[b.k] ? 2.2 : 1))[0] || null;
  }

  // ── 창 ──
  draw(soft = false) {
    if (!this.on || !this.el) return;
    const me = this.me, m = this.mine, body = this.el.querySelector('.rl-body'), y = soft && body ? body.scrollTop : 0;
    const tabs = TABS.filter(([k]) => me || k === 'map' || k === 'civ' || k === 'log');
    if (!tabs.some(([k]) => k === this.tab)) this.tab = 'map';
    const dot = { today: me && ((!me.pol.mine) || (me.ev && !me.ev.done)), map: me && this.d.marches.some(x => x.to === me.c) };
    const fl = me ? `<div class="rl-fl" title="명령을 내릴 때 쓰는 깃발">${Array.from({ length: me.max }, (_, i) => `<i class="${i < me.fl ? 'on' : ''}">🚩</i>`).join('')}${me.fl > me.max ? `<b>+${me.fl - me.max}</b>` : ''}<small>${me.fl >= me.max ? '깃발이 가득 찼어요' : `${dur(me.next)} 뒤 하나 더`}</small></div>` : '';
    const html = `<div class="rl-head"><div class="rl-nm"><b>${me ? esc(m?.name) : '세계 문명 지도'}</b><small>${me && m ? `문명 지수 ${m.civ} · 세계 ${m.rank}위` : esc(this.d.why || '핀을 눌러 둘러보세요')}</small></div>${fl}<button class="btn small ghost rl-x" data-r="close" aria-label="닫기">✕</button></div>
      <div class="inner-tabs rl-tabs">${tabs.map(([k, n]) => `<button data-r="tab:${k}" class="${k === this.tab ? 'on' : ''}">${n}${dot[k] ? '<i></i>' : ''}</button>`).join('')}</div>
      <div class="rl-body t-${this.tab}">${({ map: () => this.mapHTML(), civ: () => this.civHTML(), today: () => this.todayHTML(), diplo: () => this.diploHTML(), log: () => this.logHTML() })[this.tab]()}</div>`;
    if (html !== this.last || !soft) { this.last = html; this.el.innerHTML = html; const b = this.el.querySelector('.rl-body'); if (b) b.scrollTop = y; if (this.tab === 'civ') this.wireSpark(); }
    const phone = innerWidth <= 860;
    this.w3d.setLift(phone ? (this.tab === 'map' ? 0.13 : 0.2) : 0);
    this.pins();
  }
  click(e) {
    const el = e.target.closest('[data-r]');
    if (!el || el.disabled) return;
    const [a, v, w] = el.dataset.r.split(':');
    if (a === 'close') return this.close();
    if (a === 'tab') { this.tab = v; this.sound.sfx('click'); return this.draw(); }
    if (a === 'site') return this.select(v);
    if (a === 'unsel') { this.sel = null; return this.draw(); }
    if (a === 'zin' || a === 'zout') return this.w3d.rig.flyTo({ alt: Math.max(700, Math.min(26000, this.w3d.rig.alt * (a === 'zin' ? 0.5 : 2))) });
    if (a === 'ann') { this.withAnn = !this.withAnn; return this.draw(true); }
    if (a === 'go') return this.claim(v);
    if (a === 'plan') return this.plan(v);
    if (a === 'fort') return this.act('fort', { site: v }, r => { this.sound.sfx('note'); buzz(20); this.hud.toast(`${SITE[v].n}에 요새를 쌓았어요 (${r.fort}/3)`); });
    if (a === 'defend') return this.defend();
    if (a === 'pol') return this.act('policy', { k: v }, r => { this.sound.sfx('ach'); buzz(25); this.hud.toast(`오늘의 정책은 '${POLICY[r.k].n}'${r.star ? ' · 별 +1' : ''}`); });
    if (a === 'ev') return this.act('event', { k: v }, r => { this.sound.sfx('ach'); buzz(25); this.hud.toast(`${r.text}${r.star ? ' · 별 +1' : ''}`); });
    if (a === 'nat') { this.nat = this.nat === v ? null : v; this.sound.sfx('click'); if (this.nat) { const n = this.nation(v); if (n?.cap) this.w3d.rig.flyTo({ lat: n.cap[0], lon: n.cap[1], alt: Math.min(this.w3d.rig.alt, 9000) }); } return this.draw(true); }
    if (a === 'tonat') { this.tab = 'diplo'; this.nat = v; this.draw(); this.el.querySelector('.rl-nat.open')?.scrollIntoView({ block: 'nearest' }); return; }
    if (a === 'dip') return this.diplo(v, w);
    if (a === 'rep') { const r = [...this.d.reports, ...this.d.world].find(x => x.id === +v); if (r) this.replay(r); return; }
    if (a === 'share') return this.share();
  }

  // ── 지도 ──
  mapHTML() {
    if (this.sel) return this.siteHTML(SITE[this.sel]);
    const me = this.me, d = this.d;
    const zoom = '<div class="rl-zoom"><button class="btn small ghost" data-r="zout" aria-label="멀리 보기">−</button><button class="btn small ghost" data-r="zin" aria-label="가까이 보기">＋</button></div>';
    const legend = `<div class="rl-legend">${me ? '<span class="k mine">우리 땅</span>' : ''}<span class="k free">빈 땅</span><span class="k other">남의 땅</span>${me ? '<span class="k foe">사이 나쁜 나라</span>' : ''}${zoom}</div>`;
    if (!me) return `${legend}<p class="sub small">온 세계의 요충지 ${SITES.length}곳을 나라들이 겨뤄요. 지금 ${d.sites.filter(s => s.c).length}곳에 주인이 있어요.</p>`;
    const rec = this.recommend(), ours = d.sites.filter(s => s.c === me.c), mv = d.marches.filter(m => m.c === me.c || m.to === me.c);
    return `${mv.map(m => `<button class="rl-march ${m.c === me.c ? '' : 'inc'}" data-r="site:${m.s}">${cardIcon('charge')}<span>${m.c === me.c ? `<b>${esc(SITE[m.s].n)}</b>${jo(SITE[m.s].n, '으로/로')} 가는 중 · ${m.n}명` : `<b>${esc(this.name(m.c))}</b> 군대가 <b>${esc(SITE[m.s].n)}</b>${jo(SITE[m.s].n, '으로/로')} 와요!`}</span><i data-t1="${m.t1}">${dur(this.left(m.t1))}</i></button>`).join('')}
      ${rec && me.fl > 0 ? `<button class="rl-rec" data-r="site:${rec.id}">${resBadge(rec.k)}<span><small>${me.orders ? '가 볼 만한 빈 땅' : '첫 원정은 1분이면 닿아요'}</small><b>${esc(rec.n)}</b> <em>${RES[rec.k].n} · ${dur(me.reach[rec.id][1])}</em></span><i>보기 ›</i></button>` : ''}
      ${ours.length ? `<div class="rl-ours">${ours.map(s => `<button data-r="site:${s.id}">${resBadge(SITE[s.id].k, 'xs')}${esc(SITE[s.id].n)}</button>`).join('')}</div>` : `<p class="sub small">세계 곳곳에 <b>자원 나는 땅</b>이 있어요. 핀을 눌러 깃발을 꽂으면 그 자원이 우리 나라로 들어와요.</p>`}
      ${legend}`;
  }
  siteHTML(s) {
    const o = this.own(s.id), me = this.me, st = this.pinState(s), res = RES[s.k], r = me?.reach[s.id], n = o.c && this.nation(o.c), going = me && this.d.marches.find(m => m.s === s.id && m.c === me.c);
    const who = st === 'mine' ? '<span class="chip on">우리 땅</span>' : n ? `<button class="chip rl-link" data-r="${me ? `tonat:${n.c}` : `nat:${n.c}`}">${esc(n.name)} 땅</button>` : '<span class="chip">빈 땅</span>';
    let act = '', info = '';
    if (me) {
      const pw = this.mine.pw, od = me.odds[s.id];
      if (st === 'mine') info = `요새 ${o.f}/3 · 지킬 때 힘이 ${o.f * 12}% 더 세져요`;
      else if (!this.eraOk(s.k)) info = `${josa(res.n, '은/는')} 아직 쓸 줄 몰라요. 시대가 더 나아가면 갈 수 있어요.`;
      else if (!r[1]) info = `${km(r[0])} — 아직은 너무 멀어요. 시대가 나아가면 갈 수 있어요.`;
      else info = `${km(r[0])} · 군대가 닿는 데 ${dur(r[1])}`;
      if (od && st !== 'mine' && r[1]) info += `<div class="rl-pw"><span>우리 ${pw}</span><div><i style="width:${Math.round(pw / (pw + od) * 100)}%"></i></div><span>상대 ${od}</span></div>`;
      const friend = o.c && (me.rel[o.c] ?? 0) >= 40;
      const can = r[1] && this.eraOk(s.k) && !going;
      const annBox = can && st !== 'mine' && !friend ? `<label class="rl-ann ${me.ann.ok ? '' : 'off'}"><input type="checkbox" ${this.withAnn && me.ann.ok ? 'checked' : ''} ${me.ann.ok ? 'data-r="ann"' : 'disabled'}> 내 앤 ${esc(me.ann.name)}도 함께 보내기 <small>${me.ann.ok ? '이름을 떨쳐요. 다칠 수는 있지만 죽지 않아요' : me.ann.why}</small></label>` : '';
      const btn = going ? `<button class="btn" disabled>가는 중 · <span data-t1="${going.t1}">${dur(this.left(going.t1))}</span></button>`
        : st === 'mine' ? `<button class="btn" data-r="defend">지킬 작전</button><button class="btn primary" data-r="fort:${s.id}" ${o.f >= 3 || me.fl < 1 ? 'disabled' : ''}>${o.f >= 3 ? '요새 완성' : '🚩1 요새 쌓기'}</button>`
          : friend ? '<button class="btn" disabled>친한 나라의 땅이에요</button>'
            : `<button class="btn primary" data-r="${o.c ? 'plan' : 'go'}:${s.id}" ${can && me.fl > 0 ? '' : 'disabled'}>${me.fl < 1 && can ? `깃발이 없어요 · ${dur(me.next)} 뒤` : o.c ? '🚩1 작전 짜기' : '🚩1 차지하러 가기'}</button>`;
      act = `${annBox}<div class="rl-acts"><button class="btn ghost" data-r="unsel">‹ 지도</button>${btn}</div>`;
    } else act = '<div class="rl-acts"><button class="btn ghost" data-r="unsel">‹ 지도</button></div>';
    return `<div class="rl-site">${resBadge(s.k, 'big')}<div><h3>${esc(s.n)}</h3><div class="tags" style="margin:3px 0 0"><span class="chip">${res.n}</span>${who}</div></div></div>
      <p class="rl-eff">${res.eff}</p>${info ? `<div class="sub small" style="margin:0 0 8px">${info}</div>` : ''}${act}`;
  }
  async claim(id) {
    const r = await this.act('march', { site: id, ann: !!this.withAnn }, () => { this.sel = null; });
    if (!r) return;
    this.sound.sfx('note'); buzz([20, 30, 20]); this.withAnn = false;
    this.hud.toast(`${r.n}명이 ${josa(SITE[id].n, '으로/로')} 떠났어요 · ${dur(r.min)} 뒤에 닿아요`);
  }

  // ── 작전 짜기 ──
  picker({ title, top, cards, go, ok }) {
    let cs = [...cards];
    const html = () => `${title}${top}
      <div class="rl-slots">${[0, 1, 2].map(i => `<button data-m="x:${i}" aria-label="${i + 1}판 카드">${cardFace(cs[i])}<small>${i + 1}판</small></button>`).join('<span>›</span>')}</div>
      <div class="rl-deck">${CARD_KEYS.map(k => `<button data-m="c:${k}" ${cs.length >= 3 || cs.filter(x => x === k).length >= 2 ? 'disabled' : ''}>${cardFace(k)}<small>${CARDS[CARDS[k].beats].n}${jo(CARDS[CARDS[k].beats].n, '을/를')} 이겨요</small></button>`).join('')}</div>
      <p class="sub small" style="text-align:center">세 판 가운데 두 판을 먼저 이기면 승리. 같은 카드는 두 장까지예요.</p>
      <div class="acts"><button class="btn ghost" data-m="close">그만두기</button><button class="btn primary" data-m="go" ${cs.length === 3 ? '' : 'disabled'}>${go}</button></div>`;
    this.sheet(`<div class="rl-plan">${html()}</div>`, async (a, ctx) => {
      if (a[0] === 'c' && a[1] === ':') { const k = a.slice(2); if (cs.length < 3 && cs.filter(x => x === k).length < 2) { cs.push(k); this.sound.sfx('click'); buzz(10); } } else if (a.startsWith('x:')) { cs.splice(+a.slice(2), 1); this.sound.sfx('click'); } else if (a === 'go') { if (await ok(cs)) ctx.close(); return; }
      ctx.box.innerHTML = `<div class="rl-plan">${html()}</div>`;
    });
  }
  plan(id) {
    const s = SITE[id], o = this.own(id), n = this.nation(o.c), me = this.me;
    if (!n) return this.draw();
    const pw = this.mine.pw, od = me.odds[id] || 1, k = pw / od;
    this.picker({
      title: `<h3>⚔️ ${esc(s.n)} 작전</h3>`,
      top: `<div class="rl-foe"><div class="rl-pw"><span>우리 ${pw}</span><div><i style="width:${Math.round(pw / (pw + od) * 100)}%"></i></div><span>${esc(n.name)} ${od}</span></div>
        <p class="sub small">${k > 1.35 ? '우리 힘이 앞서요.' : k > 0.8 ? '힘이 비슷해요. 작전이 승부를 갈라요.' : '상대가 더 세요. 작전으로 뒤집어야 해요.'} ${n.leader ? `${esc(n.leader.t)} <b>${esc(josa(n.leader.name, '은/는'))}</b> ${STYLE[n.style]}.` : ''}${n.players ? ' <b>플레이어가 있는 나라</b>라 다르게 나올 수도 있어요.' : ''}</p></div>`,
      cards: [], go: '🚩1 군대 보내기',
      ok: async cs => {
        const r = await this.act('march', { site: id, cards: cs, ann: !!this.withAnn }, () => { this.sel = null; });
        if (r) { this.sound.sfx('ask'); buzz([30, 40, 30]); this.withAnn = false; this.hud.toast(`${r.n}명이 떠났어요 · ${dur(r.min)} 뒤에 맞붙어요`); }
        return !!r;
      },
    });
  }
  defend() {
    this.picker({
      title: '<h3>🛡️ 지킬 작전</h3>', top: '<p class="sub small">누가 우리 요충지에 쳐들어오거나 전쟁이 나면 이 순서로 싸워요. 상대가 읽지 못하게 가끔 바꿔 주세요. 깃발은 들지 않아요.</p>',
      cards: this.me.def || [], go: '이렇게 지키기', ok: async cs => { const r = await this.act('defend', { cards: cs }); if (r) { this.sound.sfx('note'); this.hud.toast('지킬 작전을 정했어요'); } return !!r; },
    });
  }

  // ── 문명 지수 ──
  civHTML() {
    const d = this.d, n = this.mine || this.nation(this.nat) || d.nations[0], me = this.me, avg = {};
    for (const [k] of AXES) avg[k] = Math.round(d.nations.reduce((s, x) => s + (x.parts[k] || 0), 0) / d.nations.length);
    const lv = levelOf(n.civ), nx = LEVELS[lv + 1], at = (lv + 1) * 50, weak = AXES.map(([k, t]) => ({ k, t, v: n.parts[k] - avg[k] * 0.35 })).sort((a, b) => a.v - b.v)[0];
    const grow = [...d.nations].sort((a, b) => b.week - a.week), gi = grow.indexOf(n) + 1, sg = v => (v > 0 ? `+${v}` : String(v));
    return `<div class="rl-hero"><div><small>${esc(n.name)}의 문명 지수</small><strong>${n.civ}</strong><span>/ 1,000</span></div><div class="lv"><b>${lv + 1}단계 ${LEVELS[lv]}</b><small>세계 ${n.rank}위 / ${d.nations.length}나라</small></div></div>
      ${nx ? `<div class="rl-next"><div class="bar"><i style="width:${Math.max(3, (n.civ - lv * 50) * 2)}%"></i></div><small>${at - n.civ}점 더 오르면 <b>${lv + 2}단계 ${nx}</b></small></div>` : ''}
      ${me ? this.sparkHTML(me.hist) : ''}
      <div class="sec">일곱 갈래 <small class="rl-key"><i></i>세계 평균</small></div>
      <div class="rl-axes">${AXES.map(([k, t]) => `<div title="${t} ${n.parts[k]}점 · 세계 평균 ${avg[k]}점"><span>${t}</span><div class="tr"><i style="width:${n.parts[k]}%"></i><u style="left:${avg[k]}%"></u></div><b>${n.parts[k]}</b></div>`).join('')}</div>
      ${me ? `<p class="rl-tip">💡 <b>${weak.t}</b>${jo(weak.t, '이/가')} 가장 아쉬워요. ${TIP[weak.k]}.</p>` : ''}
      <div class="sec">이번 주 성장 겨루기</div>
      <p class="sub small" style="margin-top:0">월요일마다 가장 많이 자란 나라의 플레이어가 별을 받아요 (1위 5개 · 2위 3개 · 3위 2개).${me && n.week ? ` 우리는 지금 <b>${sg(n.week)}점, ${gi}위</b>예요.` : ''}${grow[0].week > 0 ? '' : ' 이번 주는 이제 막 시작했어요.'}</p>
      <div class="rl-grow">${(grow[0].week > 0 ? grow : []).slice(0, 3).map((x, i) => `<div class="${x === n && me ? 'me' : ''}"><small>${i + 1}위</small><b>${esc(x.name)}</b><span>${sg(x.week)}</span></div>`).join('')}</div>
      <div class="sec">세계 순위</div>
      <div class="rl-rank">${d.nations.map(x => `<button data-r="${me && x.c !== me.c ? `tonat:${x.c}` : `nat:${x.c}`}" class="${me && x.c === me.c ? 'me' : ''}"><span class="rk">${x.rank}</span><span class="nm"><b>${esc(x.name)}</b><small>${x.lv + 1}단계 ${LEVELS[x.lv]} · ${x.eraName}${x.players ? ` · 플레이어 ${x.players}` : ''}</small></span><b class="v">${x.civ}</b></button>`).join('')}</div>
      ${me ? '<div class="rl-acts"><button class="btn" data-r="share">친구에게 자랑하기</button></div>' : ''}`;
  }
  /** 문명 지수가 걸어온 길 (한 줄 그래프). 손가락을 올리면 그날의 값을 보여 준다 */
  sparkHTML(h) {
    if (!h || h.length < 2) return '<p class="sub small">문명 지수는 날마다 적혀요. 며칠 뒤부터 오르내림이 그래프로 보여요.</p>';
    const W = 320, H = 74, P = 8, vs = h.map(x => x[1]), t0 = h[0][0], t1 = h.at(-1)[0], lo = Math.min(...vs), hi = Math.max(...vs), span = Math.max(12, hi - lo), base = (lo + hi) / 2 - span / 2;
    const X = t => P + (t - t0) / Math.max(1, t1 - t0) * (W - 2 * P), Y = v => H - P - (v - base) / span * (H - 2 * P);
    const pts = h.map(([t, v]) => [X(t), Y(v)]), days = Math.max(1, Math.round((t1 - t0) / 24));
    return `<div class="rl-spark" data-pts='${JSON.stringify(h.map(([t, v], i) => [Math.round(pts[i][0]), Math.round(pts[i][1]), t1 - t, v]))}'>
      <div class="sp-top"><small>지난 ${t1 - t0 < 24 ? `${t1 - t0}시간` : `${days}일`} (${lo}~${hi}점)</small><small class="sp-say"></small></div>
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="문명 지수 ${vs[0]}점에서 ${vs.at(-1)}점"><line class="ax" x1="${P}" x2="${W - P}" y1="${H - 2}" y2="${H - 2}"/><path d="M${pts.map(p => p.map(v => v.toFixed(1)).join(' ')).join('L')}"/><line class="cur" y1="0" y2="${H}" x1="-9" x2="-9"/><circle cx="${pts.at(-1)[0].toFixed(1)}" cy="${pts.at(-1)[1].toFixed(1)}" r="4.5"/></svg></div>`;
  }
  wireSpark() {
    const el = this.el.querySelector('.rl-spark');
    if (!el) return;
    const pts = JSON.parse(el.dataset.pts), svg = el.querySelector('svg'), cur = el.querySelector('.cur'), dot = el.querySelector('circle'), say = el.querySelector('.sp-say'), end = pts.at(-1);
    const show = e => { const r = svg.getBoundingClientRect(), x = (e.clientX - r.left) / r.width * 320, p = pts.reduce((a, b) => (Math.abs(b[0] - x) < Math.abs(a[0] - x) ? b : a)); cur.setAttribute('x1', p[0]); cur.setAttribute('x2', p[0]); dot.setAttribute('cx', p[0]); dot.setAttribute('cy', p[1]); say.textContent = `${p[2] ? `${p[2] < 24 ? `${p[2]}시간` : `${Math.round(p[2] / 24)}일`} 전` : '지금'} ${p[3]}점`; };
    const off = () => { cur.setAttribute('x1', -9); cur.setAttribute('x2', -9); dot.setAttribute('cx', end[0]); dot.setAttribute('cy', end[1]); say.textContent = ''; };
    svg.onpointermove = show; svg.onpointerdown = show; svg.onpointerleave = e => { if (e.pointerType === 'mouse') off(); };   // 손가락은 떼어도 값을 남겨 둔다
  }
  async share() {
    const n = this.mine, text = `THE EARTH — ${n.name}\n문명 지수 ${n.civ}점 (${n.lv + 1}단계 ${LEVELS[n.lv]}) · 세계 ${n.rank}위\n요충지 ${n.n}곳 · 너희 나라는?`;
    try { if (navigator.share) { await navigator.share({ text, url: location.origin }); return; } } catch (e) { if (e?.name === 'AbortError') return; }
    try { await navigator.clipboard.writeText(`${text}\n${location.origin}`); this.hud.toast('자랑할 글을 복사했어요. 붙여 넣기만 하세요'); } catch { this.hud.toast(`문명 지수 ${n.civ}점!`); }
  }

  // ── 오늘의 결정 ──
  todayHTML() {
    const me = this.me, ev = me.ev, P = me.pol, chosen = P.mine;
    const mods = Object.entries(me.mods).filter(([, v]) => v);
    return `${ev ? `<div class="rl-ev ${ev.done ? 'done' : ''}"><div class="hd"><span class="em">${ev.icon}</span><div><small>나라의 갈림길</small><b>${esc(ev.t)}</b></div>${ev.done ? '' : `<i>${dur(ev.left)} 남음</i>`}</div>
        <p>${esc(ev.q)}</p>${ev.done ? `<div class="rs"><small>${esc(ev.opts.find(o => o.k === ev.pick)?.t || '')}${ev.by ? ` — ${esc(ev.by)}의 결정` : ' — 지도자의 결정'}</small>${esc(ev.res || '')}</div>` : `<div class="rl-opts">${ev.opts.map(o => `<button class="btn" data-r="ev:${o.k}"><b>${esc(o.t)}</b><small>${esc(o.d)}</small></button>`).join('')}</div>`}</div>`
      : '<p class="sub small">나라의 갈림길은 하루에 한 번, 아침 8시가 지나면 찾아와요.</p>'}
      <div class="sec">📜 오늘의 정책</div>
      <p class="sub small" style="margin-top:0">${chosen ? `오늘은 <b>'${POLICY[P.k]?.n}'</b>${P.votes > 1 ? ` (${P.votes}명이 골랐어요)` : ''}. 내일 자정에 새 카드 석 장이 와요.` : `하루에 하나, 하루 동안 이어져요.${P.k ? ` 지금은 ${P.by ? '' : '지도자가 정한 '}<b>'${POLICY[P.k].n}'</b>.` : ''}`}</p>
      <div class="rl-pols">${P.hand.map(k => { const x = POLICY[k]; return `<button data-r="pol:${k}" class="${chosen && P.k === k ? 'on' : ''}" ${chosen ? 'disabled' : ''}><span class="em">${x.icon}</span><b>${x.n}</b><small>${x.good}</small><small class="bad">${x.bad}</small></button>`; }).join('')}</div>
      <div class="sec">🛡️ 지킬 작전</div>
      <div class="rl-def">${me.def ? me.def.map(k => cardFace(k, 'sm')).join('') : '<span class="sub small" style="margin:0">지도자가 알아서 싸워요</span>'}<button class="btn small" data-r="defend">${me.def ? '바꾸기' : '정하기'}</button></div>
      ${mods.length || me.buffs.length ? `<div class="sec">지금 나라에 붙은 보탬</div><div class="tags">${mods.map(([k, v]) => `<span>${MOD[k]} <b>${v > 0 ? '+' : ''}${v}%</b></span>`).join('')}${me.buffs.map(b => `<span>${esc(b.n)} · ${b.h}시간</span>`).join('')}</div>` : ''}
      <p class="sub small">나랏일로 받는 별은 하루 열 개까지 · 오늘 ${me.stars}개 더 받을 수 있어요</p>`;
  }

  // ── 외교와 전쟁 ──
  diploHTML() {
    const me = this.me, wars = Object.fromEntries(me.wars.map(w => [w.c, w]));
    const list = this.d.nations.filter(n => n.c !== me.c).sort((a, b) => (wars[b.c] ? 1 : 0) - (wars[a.c] ? 1 : 0) || (me.near.includes(b.c) ? 1 : 0) - (me.near.includes(a.c) ? 1 : 0) || a.rank - b.rank);
    return `<p class="sub small" style="margin-top:0">나라를 누르면 사신·교역·전쟁을 정할 수 있어요. 우리 힘 <b>${this.mine.pw}</b></p><div class="rl-nats">${list.map(n => {
      const v = me.rel[n.c] ?? 0, [e, rn] = relName(v), w = wars[n.c], tr = me.trade[n.c], open = this.nat === n.c, can = me.near.includes(n.c);
      const b = (what, cost, t, off, why) => `<button class="btn small ${what === 'war' ? 'danger' : ''}" data-r="dip:${what}:${n.c}" ${off || me.fl < cost ? 'disabled' : ''}><b>🚩${cost} ${t}</b><small>${off ? why : me.fl < cost ? '깃발이 모자라요' : why}</small></button>`;
      return `<div class="rl-nat ${open ? 'open' : ''} ${w ? 'war' : ''}"><button class="hd" data-r="nat:${n.c}" aria-expanded="${open}"><span class="nm"><b>${esc(n.name)}</b><small>${w ? '⚔️ 전쟁 중' : `${e} ${rn} ${v > 0 ? '+' : ''}${v}`}${tr ? ' · 교역 중' : ''} · 힘 ${n.pw} · ${n.rank}위</small></span><span class="rs">${Object.keys(n.res).slice(0, 5).map(k => resBadge(k, 'xs')).join('')}</span></button>
        ${open ? `<div class="bd"><p class="sub small" style="margin:0 0 8px">${n.leader ? `${esc(n.leader.t)} ${esc(josa(n.leader.name, '은/는'))} ${STYLE[n.style]}. ` : ''}요충지 ${n.n}곳${n.players ? ` · 플레이어 ${n.players}명` : ''}${w ? `<br><b>${esc(w.name)}</b> — ${w.battles}번 싸움, ${w.score > 0 ? '우리가 앞서요' : w.score < 0 ? '우리가 밀려요' : '팽팽해요'}. 네 번 앞서면 이겨요.` : ''}${tr ? `<br>교역이 ${tr}시간 남았어요.` : ''}</p>
          <div class="rl-dips">${w ? b('peace', 1, '화친 청하기', false, '받아들이면 전쟁이 끝나요') : `${b('envoy', 1, '사신', false, '사이가 좋아져요')}${b('trade', 1, '교역', !!tr || v < 0, tr ? '이미 오가고 있어요' : v < 0 ? '사이가 나빠요' : '서로 자원을 나눠 써요')}${b('war', 2, '선전포고', !can || v >= 20, !can ? '너무 멀어요' : v >= 20 ? '사이좋은 나라예요' : '요충지를 걸고 싸워요')}`}</div></div>` : ''}</div>`;
    }).join('')}</div>`;
  }
  diplo(what, c) {
    const go = async () => { const r = await this.act('diplo', { what, c }); if (r) { this.sound.sfx(r.good ? 'note' : 'click'); buzz(20); this.hud.toast(r.text); } return r; };
    if (what !== 'war') return go();
    this.sheet(`<h3>⚔️ ${esc(this.name(c))}에 전쟁을 선포할까요?</h3><p>두 나라 군대가 며칠에 한 번씩 맞붙어요. 우리가 정해 둔 <b>지킬 작전</b>으로 싸워요.</p><p class="sub small">이기면 요충지 하나와 공물을 받고, 지면 하나를 내줘요. 싸우다 다치거나 죽는 사람도 생겨요. 내 앤은 다칠 수는 있어도 죽지 않아요.</p>
      <div class="acts"><button class="btn ghost" data-m="close">그만두기</button><button class="btn danger" data-m="go">🚩2 선포하기</button></div>`, async (a, ctx) => { if (a === 'go') { ctx.close(); await go(); } });
  }

  // ── 소식과 싸움 다시 보기 ──
  title(r) {
    const A = esc(this.name(r.a)), D = r.d && esc(this.name(r.d)), s = SITE[r.s]?.n;
    if (r.k === 'claim') return [`${A}`, `${s}에 깃발을 꽂았다`];
    if (r.k === 'war') return [esc(r.name), `${r.win ? A : D} 승리`];
    return [`${A} → ${s}`, r.win ? `${josa(D, '을/를')} 이기고 빼앗았다` : `${josa(D, '이/가')} 막아 냈다`];
  }
  logHTML() {
    const me = this.me, ago = t => { const m = (this.state.now() - t) / (this.state.scale || 24); return m < 2 ? '방금' : m < 1440 ? `${dur(m)} 전` : `${Math.floor(m / 1440)}일 전`; };
    const row = r => {
      const [a, b] = this.title(r), won = me && r.k !== 'claim' ? (r.a === me.c ? r.win : r.d === me.c ? !r.win : null) : null;
      return `<button class="rl-log" data-r="rep:${r.id}">${r.k === 'claim' ? resBadge(SITE[r.s].k, 'xs') : `<span class="ic">${cardIcon(won === false ? 'shield' : 'charge')}</span>`}<span class="nm"><b>${a}</b><small>${b} · ${ago(r.t)}</small></span>${won == null ? '' : `<i class="${won ? 'w' : 'l'}">${won ? '승' : '패'}</i>`}</button>`;
    };
    const w = this.d.world.filter(r => !me || (r.a !== me.c && r.d !== me.c));
    return `${me ? `<div class="rl-score"><div><b>${me.win}</b><small>뺏은 싸움</small></div><div><b>${me.keep}</b><small>막은 싸움</small></div><div><b>${this.mine.n}</b><small>우리 요충지</small></div></div><div class="sec">우리 나라</div>${this.d.reports.map(row).join('') || '<p class="empty">아직 원정을 보낸 적이 없어요.</p>'}` : ''}
      <div class="sec">다른 나라들</div>${w.map(row).join('') || '<p class="empty">아직 조용해요.</p>'}`;
  }
  replay(r) {
    const s = SITE[r.s], me = this.me?.c, flip = me === r.d && me !== r.a;
    if (r.k === 'claim') {
      this.sound.sfx('ach'); buzz([20, 40, 60]);
      this.sheet(`<div class="rl-rep"><span class="flagup">${resBadge(s.k, 'huge')}</span><h3>${esc(s.n)}에 깃발을 꽂았어요!</h3><p>${me === r.a ? `이제 <b>${RES[s.k].n}</b>${jo(RES[s.k].n, '이/가')} 우리 나라로 들어와요. ${RES[s.k].eff}.` : `${esc(josa(this.name(r.a), '이/가'))} 차지했어요.`}</p>${r.star ? `<div class="joy-got"><span class="chip star">⭐ 별 +${r.star}</span></div>` : ''}</div>
        <div class="acts"><button class="btn primary" data-m="close">좋아요</button></div>`);
      return;
    }
    const [L, Rn] = flip ? [r.d, r.a] : [r.a, r.d], [lp, rp] = flip ? [r.pd, r.pa] : [r.pa, r.pd], win = flip ? !r.win : !!r.win, mineIn = me === r.a || me === r.d;
    const still = calm(), step = still ? 0 : 1150;
    this.sheet(`<div class="rl-rep ${still ? 'still' : ''}"><h3>⚔️ ${esc(s ? s.n : r.name)}</h3>
      <div class="vs"><div><b>${esc(this.name(L))}</b><small>힘 ${lp}</small></div><i>:</i><div><b>${esc(this.name(Rn))}</b><small>힘 ${rp}</small></div></div>
      ${r.rounds.map((x, i) => { const [l, rr] = flip ? [x.d, x.a] : [x.a, x.d], v = flip ? -x.v : x.v, w = flip ? !x.w : !!x.w; return `<div class="rd ${w ? 'lw' : 'rw'}" style="--d:${(0.35 + i * step / 1000).toFixed(2)}s"><span class="l">${cardFace(l)}</span><em>${v > 0 ? '작전이 통했다!' : v < 0 ? '작전을 읽혔다' : '맞붙었다'}<b>${w ? '‹ 이김' : '짐 ›'}</b></em><span class="r">${cardFace(rr)}</span></div>`; }).join('')}
      <div class="end ${mineIn ? (win ? 'win' : 'lose') : ''}" style="--d:${(0.45 + r.rounds.length * step / 1000).toFixed(2)}s"><b>${mineIn ? (win ? '승리!' : '패배…') : `${esc(this.name(win ? L : Rn))} 승리`}</b><small>${s ? `${esc(s.n)}의 주인: ${esc(this.name(r.win ? r.a : r.d))}` : ''}${r.hurt ? ` · 다친 사람 ${r.hurt}명` : ''}${r.dead ? ` · 떠난 사람 ${r.dead}명` : ''}</small>${r.star && me === r.a ? `<div class="joy-got"><span class="chip star">⭐ 별 +${r.star}</span></div>` : ''}</div></div>
      <div class="acts">${mineIn && !win && s && this.own(s.id).c !== me ? `<button class="btn" data-m="again">다시 작전 짜기</button>` : ''}<button class="btn primary" data-m="close">닫기</button></div>`, (a, ctx) => { if (a === 'again') { ctx.close(); this.select(s.id); if (this.me.fl > 0 && this.me.reach[s.id][1]) this.plan(s.id); } });
    r.rounds.forEach((x, i) => setTimeout(() => { if (document.querySelector('.rl-rep .rd')) { this.sound.sfx((flip ? !x.w : x.w) ? 'note' : 'click'); buzz(18); } }, 350 + i * step));
    setTimeout(() => { if (mineIn && win && document.querySelector('.rl-rep .end')) { this.sound.sfx('ach'); buzz([30, 50, 30, 50, 90]); } }, 450 + r.rounds.length * step);
  }
}
