// 오늘의 놀이 (화면 쪽): 선물 · 보물찾기 · 낚시 · 도감 · 별 가게 · 인생 결산.
//  · 지구 위 오른쪽 아래의 동그란 단추(🎁)나 '내 앤' 탭의 카드에서 연다. 할 것이 남아 있으면 숫자가 붙는다.
//  · 규칙과 상은 모두 서버(server/sim/joy.js, lifecard.js)가 정한다 — 보물이 어디 있는지는 찾기 전까지 화면이 모른다.
import { DEX, DEX_CAT, DEX_STEPS, dexItem } from '../shared/dex.js';
import { llToVec, R } from '../scene/geo.js';
import { avatarURL } from './avatar.js';
import { dexArt, fishArt, shoot } from './dexart.js';
import { josa } from './josa.js';

const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const DIRS = ['북', '북동', '동', '남동', '남', '남서', '서', '북서'];
const HEAT = [['꽁꽁 얼었어요', '#8fb7ff'], ['차가워요', '#7fd3f7'], ['서늘해요', '#7fe3c4'], ['미지근해요', '#ffe27a'], ['따뜻해요', '#ffb357'], ['아주 뜨거워요!', '#ff7a55'], ['찾았다!', '#ffd23f']];
const SQUARE = ['🟦', '🟦', '🟩', '🟨', '🟧', '🟥', '💎'];
const km = v => (v >= 1000 ? `${Math.round(v / 10) * 10}`.replace(/\B(?=(\d{3})+(?!\d))/g, ',') : v) + 'km';
const gotText = g => [g?.st ? `별 +${g.st}` : '', g?.wh ? `속삭임 +${g.wh}` : ''].filter(Boolean).join(' · ') || '';
const gotChips = g => `<div class="joy-got">${g?.st ? `<span class="chip star">⭐ 별 +${g.st}</span>` : ''}${g?.wh ? `<span class="chip wh">💬 속삭임 +${g.wh}</span>` : ''}</div>${g?.conv ? '<p class="sub small" style="margin:4px 0 0">덤 속삭임이 가득 차서 남은 몫은 별로 받았어요</p>' : ''}`;
const buzz = p => { try { navigator.vibrate?.(p); } catch { /* */ } };

/** 지금 할 수 있는 놀이가 몇 가지인가 */
export const joyLeft = (j, hasAnn = true) => (j ? (j.visit.can ? 1 : 0) + (j.hunt.found ? 0 : 1) + (hasAnn && j.fish.left ? 1 : 0) : 0);

/** 여섯 칸 (내 앤 탭의 카드와 놀이 창이 같이 쓴다) */
export function joyTilesHTML(j, hasAnn = true) {
  const t = (k, icon, n, s, on) => `<button class="joy-tile ${on ? 'on' : ''}" data-joy="${k}"><span class="ji">${icon}</span><b>${n}</b><small>${s}</small></button>`;
  return `<div class="joy-tiles">
    ${t('gift', '🎁', '오늘의 선물', j.visit.can ? '열어 보세요' : `${j.visit.streak}일째 만남`, j.visit.can)}
    ${t('hunt', '🗺️', '보물찾기', j.hunt.found ? '오늘은 찾았어요' : j.hunt.tries.length ? `${j.hunt.tries.length}번 파 봤어요` : '새 보물이 숨었어요', !j.hunt.found)}
    ${t('fish', '🐟', '낚시', !hasAnn ? '앤이 있어야 해요' : j.fish.left ? `${j.fish.left}번 남았어요` : '내일 또 가요', hasAnn && j.fish.left > 0)}
    ${t('dex', '📖', '도감', `${j.dex.n} / ${j.dex.total}`, false)}
    ${t('shop', '⭐', '별 가게', `별 ${j.stars}개`, false)}
    ${t('life', '📜', '인생 결산', hasAnn ? '지금까지의 삶' : '지난 삶', false)}</div>`;
}
export const joyCardHTML = (j, hasAnn = true) => (j ? `<div class="joy-card"><div class="wh-top"><b>🎁 오늘의 놀이</b>${joyLeft(j, hasAnn) ? `<span class="chip joy-n">${joyLeft(j, hasAnn)}가지 남음</span>` : '<span class="sub small" style="margin:0 0 0 auto">오늘은 다 했어요</span>'}</div>${joyTilesHTML(j, hasAnn)}</div>` : '');

function confetti() {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const el = document.createElement('div');
  el.className = 'confetti';
  const C = ['#ffd23f', '#3ddc97', '#ff6b5b', '#4cc9f0', '#b892ff', '#ff9f43'];
  for (let i = 0; i < 46; i++) {
    const s = document.createElement('i');
    s.style.cssText = `left:${Math.random() * 100}%;background:${C[i % C.length]};--x:${(Math.random() - 0.5) * 160}px;--r:${Math.random() * 900 - 450}deg;animation-delay:${Math.random() * 0.35}s;animation-duration:${1.5 + Math.random() * 1.1}s`;
    el.appendChild(s);
  }
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 3200);
}

export class Joy {
  /** api: { gift, huntGet, hunt, fishStart, fishEnd, dexGet, dex, shop, buy, lives, legacy } · hooks: { onDeploy, share } */
  constructor({ hud, w3d, state, sheet, sound, api, onDeploy, shareLife }) {
    Object.assign(this, { hud, w3d, state, sheet, sound, api, onDeploy, shareLife });
    this.dexGot = null;
    this.busy = false;
    api.dexGet().then(d => { this.dexGot = new Set(Object.keys(d.got)); }).catch(() => {});
  }
  destroy() { this.stopHunt(true); this.stopFish?.(); }
  get hasAnn() { return !!this.hud.play?.wh?.ann; }
  refresh() { this.hud.pollPlay(true); }
  err(e) { this.hud.toast(e.message); }
  open(k) {
    this.sound.sfx('open');
    ({ hub: () => this.hub(), gift: () => this.gift(), hunt: () => this.hunt(), fish: () => this.fish(), dex: () => this.dex(), shop: () => this.shop(), life: () => this.life() })[k]?.();
  }
  onTile(a, ctx) { if (!a) return; ctx.close(); this.open(a); }

  hub() {
    const j = this.hud.play?.joy;
    if (!j) return this.hud.toast('잠시만요, 불러오는 중이에요');
    const c = this.sheet(`<h3>🎁 오늘의 놀이</h3><p class="sub small">선물과 보물, 낚시는 <b>자정마다</b> 새로 채워져요. 모은 별은 앤과 마을에 쓸 수 있어요.</p>
      ${joyTilesHTML(j, this.hasAnn)}<div class="acts"><button class="btn ghost" data-m="close">닫기</button></div>`);
    c.box.querySelectorAll('[data-joy]').forEach(b => { b.onclick = () => this.onTile(b.dataset.joy, c); });
  }

  // ── 오늘의 선물 ──
  gift() {
    const v = this.hud.play?.joy?.visit;
    if (!v) return;
    const days = v.gifts.map((g, i) => `<div class="gd ${i < v.slot || (i === v.slot && !v.can) ? 'done' : ''} ${i === v.slot && v.can ? 'today' : ''} ${i === 6 ? 'big' : ''}"><small>${i + 1}일</small><span>${i < v.slot || (i === v.slot && !v.can) ? '✓' : i === 6 ? '🎁' : g.wh ? '💬' : '⭐'}</span><small>${g.wh ? `속삭임 ${g.wh}` : ''}${g.wh && g.st ? '<br>' : ''}${g.st ? `별 ${g.st}` : ''}</small></div>`).join('');
    const c = this.sheet(`<div class="gift-sheet"><h3>🎁 오늘의 선물</h3>
      <p class="sub small">${v.can ? (v.streak > 1 ? `<b>${v.streak}일째</b> 만나러 와 주셨네요!${v.rested ? ' 하루 쉬었지만 이어 드릴게요.' : ''}` : '반가워요! 오늘부터 하루에 하나씩 드려요.') : `오늘 선물은 받았어요. 내일은 <b>${v.streak + 1}일째</b> 선물이 기다려요.`} 하루쯤 빠져도 끊기지 않아요.</p>
      <div class="gift-days">${days}</div>
      ${v.can ? '<button class="gift-box" data-m="open" aria-label="선물 열기"><span class="lid"></span><span class="bx"></span></button><p class="sub small tap-hint">상자를 톡 누르세요</p>' : ''}
      <div class="acts"><button class="btn ghost" data-m="close">${v.can ? '나중에' : '닫기'}</button></div></div>`, async (a, ctx, el) => {
      if (a !== 'open' || this.busy) return;
      this.busy = true;
      try {
        const r = await this.api.gift();
        el.classList.add('opened'); this.sound.sfx('ach'); buzz([20, 40, 60]); confetti();
        this.hud.setPlay(r);
        setTimeout(() => { const h = ctx.box.querySelector('.tap-hint'); if (h) h.outerHTML = `<div class="gift-got"><b>${r.result.streak}일째 선물!</b>${gotChips(r.result.got)}</div>`; const b = ctx.box.querySelector('.acts'); if (b) b.innerHTML = '<button class="btn" data-m="hunt">🗺️ 보물 찾으러 가기</button><button class="btn primary" data-m="close">고마워요</button>'; }, 450);
      } catch (e) { this.err(e); ctx.close(); } finally { this.busy = false; }
    });
    const base = c.onClose;
    c.box.querySelector('.acts')?.addEventListener('click', e => { if (e.target.closest('[data-m=hunt]')) { c.close(); this.open('hunt'); } });
    c.onClose = () => base?.();
    return c;
  }

  // ── 오늘의 보물찾기 ──
  async hunt() {
    let h;
    try { h = await this.api.huntGet(); } catch (e) { return this.err(e); }
    this.h = h;
    if (h.found) return this.huntDone(h);
    if (!h.tries.length && !this.huntSeen) {
      this.huntSeen = true;
      const c = this.sheet(`<h3>🗺️ 오늘의 보물찾기</h3>
        <p>보물 하나가 <b>지구 어딘가</b>에 숨었어요. 오늘 이 세계의 모두가 <b>같은 보물</b>을 찾아요.</p>
        <ol class="how"><li>지구를 돌려 짐작 가는 곳을 <b>톡</b> 누르고</li><li><b>여기 파기</b>를 누르면</li><li>보물까지의 <b>거리와 방향</b>을 알려 줘요</li></ol>
        <p class="sub small">적게 파고 찾을수록 별이 많아요 — 세 번 안에 찾으면 별 5개! ${h.finderN ? `오늘 벌써 ${h.finderN}명이 찾았어요.` : '아직 아무도 못 찾았어요. 첫 발견은 별 2개 더!'}</p>
        <div class="acts"><button class="btn ghost" data-m="close">나중에</button><button class="btn primary" data-m="go">찾으러 가기</button></div>`, (a, ctx) => { if (a === 'go') { ctx.close(); this.startHunt(); } });
      return c;
    }
    this.startHunt();
  }
  startHunt() {
    this.hunting = true;
    this.pin = null;
    document.body.classList.add('hunting');
    const left = document.getElementById('left');
    this.leftOpen = left && !left.classList.contains('closed');
    left?.classList.add('closed');
    if (this.hud.selected) this.hud.select(null);
    this.w3d.rig.follow = null;
    this.w3d.setLift(innerHeight > innerWidth ? 0.06 : 0);
    this.w3d.rig.flyTo({ alt: innerWidth < innerHeight ? 19000 : 13000, tilt: 90, heading: 0 });
    this.w3d.onHuntPick = ll => { this.pin = ll; this.sound.sfx('click'); this.drawPins(); this.huntBar(); };
    let bar = document.getElementById('hunt-bar');
    if (!bar) { bar = document.createElement('div'); bar.id = 'hunt-bar'; document.body.appendChild(bar); }
    bar.onclick = e => {
      const a = e.target.closest('[data-h]')?.dataset.h;
      if (a === 'quit') this.stopHunt();
      if (a === 'dig') this.dig();
      if (a === 'zin' || a === 'zout') this.w3d.rig.flyTo({ alt: Math.max(400, Math.min(26000, this.w3d.rig.alt * (a === 'zin' ? 0.5 : 2))) });
    };
    this.drawPins(); this.huntBar();
  }
  huntBar() {
    const bar = document.getElementById('hunt-bar'), h = this.h;
    if (!bar || !h) return;
    const last = h.tries.at(-1);
    bar.innerHTML = `<div class="hb-top"><div class="hb-sq">${h.tries.map(t => `<i style="background:${HEAT[t[4]][1]}"></i>`).join('') || '<span class="sub small" style="margin:0">아직 파 보지 않았어요</span>'}</div>
        <button class="btn small ghost" data-h="zout" aria-label="멀리 보기">−</button><button class="btn small ghost" data-h="zin" aria-label="가까이 보기">＋</button></div>
      ${last ? `<div class="hb-last" style="--hc:${HEAT[last[4]][1]}"><b>${HEAT[last[4]][0]}</b><span>보물은 여기서 <b>${DIRS[last[3]]}쪽</b>으로 <b>${km(last[2])}</b></span></div>` : ''}
      <div class="hb-hint">💡 ${h.hints.map(esc).join(' · ')}</div>
      <div class="hb-acts"><button class="btn ghost" data-h="quit">그만하기</button><button class="btn primary" data-h="dig" ${this.pin && !this.busy ? '' : 'disabled'}>${this.busy ? '파는 중…' : this.pin ? '여기 파기' : '지구를 톡 눌러 고르세요'}</button></div>`;
  }
  drawPins(found = null) {
    const at = (lat, lon) => llToVec(lat, lon, R + 20);
    const head = this.w3d.rig.cur.heading || 0;
    const L = (this.h?.tries || []).filter(t => t[4] < 6).map((t, i, all) => ({ key: `hunt${i}`, cls: `huntpin${i === all.length - 1 ? ' last' : ''}`, pos: at(t[0], t[1]), pri: 50 + i, html: `<span style="--hc:${HEAT[t[4]][1]}"><i style="transform:rotate(${t[3] * 45 - head * 180 / Math.PI}deg)">↑</i>${km(t[2])}</span>` }));
    if (this.pin) L.push({ key: 'huntnow', cls: 'huntpin cand', pos: at(this.pin.lat, this.pin.lon), pri: 99, html: '<span>여기?</span>' });
    if (found) L.push({ key: 'huntgem', cls: 'huntpin gem', pos: at(found.lat, found.lon), pri: 120, html: '<span>💎</span>' });
    this.w3d.extraLabels = L;
  }
  async dig() {
    if (!this.pin || this.busy) return;
    this.busy = true; this.huntBar();
    try {
      const { result: r, hunt } = await this.api.hunt(this.pin.lat, this.pin.lon);
      this.h = hunt; this.pin = null; this.busy = false;
      if (r.found) {
        this.drawPins(hunt);
        this.w3d.onHuntPick = () => {};   // 찾은 뒤엔 더 고르지 않는다 (밝은 지구는 그대로)
        document.getElementById('hunt-bar')?.classList.add('off');
        this.w3d.rig.flyTo({ lat: hunt.lat, lon: hunt.lon, alt: 2600 });
        this.sound.sfx('ach'); buzz([30, 50, 30, 50, 90]); confetti();
        if (r.dex) this.dexGot?.add(r.relic);
        setTimeout(() => { this.stopHunt(true, true); this.huntDone(hunt, r); }, 1900);
        this.refresh();
      } else {
        this.sound.sfx(r.heat >= 4 ? 'note' : 'click'); buzz(r.heat >= 4 ? [15, 30, 15] : 12);
        this.drawPins(); this.huntBar();
      }
    } catch (e) { this.busy = false; this.err(e); this.huntBar(); }
  }
  stopHunt(quiet = false, stay = false) {
    if (!this.hunting) return;
    this.hunting = false;
    document.body.classList.remove('hunting');
    document.getElementById('hunt-bar')?.remove();
    if (this.leftOpen) document.getElementById('left')?.classList.remove('closed');
    this.leftOpen = false;
    this.w3d.onHuntPick = null; this.w3d.extraLabels = null; this.w3d.setLift(0);
    if (!stay && !quiet) this.goHome();
    if (!quiet) this.refresh();
  }
  /** 내 앤이 사는 마을로 */
  goHome() { const sid = this.state.anns.get(this.hud.mainId)?.s; if (sid != null) this.hud.flyTown(sid, false); else this.hud.goHome(); }
  huntDone(h, r = null) {
    const it = dexItem(h.relic), n = h.tries.length;
    const c = this.sheet(`<div class="hunt-done"><div class="relic">${dexArt(h.relic, 'relic')}</div>
      <h3>${r ? `${esc(it.n)}!` : `오늘의 보물 — ${esc(it.n)}`}</h3><p class="sub">${esc(it.d)}</p>
      <p><b>${esc(h.land)}</b> 땅에서 <b>${n}번</b> 만에 찾았어요${r?.first ? ' — <b>오늘의 첫 발견!</b>' : ''}</p>
      <div class="hb-sq big">${h.tries.map(t => `<i style="background:${HEAT[t[4]][1]}">${t[4] === 6 ? '💎' : ''}</i>`).join('')}</div>
      ${r ? gotChips(r.got) : ''}
      ${h.finders.length ? `<div class="sec">오늘 찾은 사람 ${h.finderN}명</div>${h.finders.map((f, i) => `<div class="fame-row ${f.me ? 'me' : ''}"><span class="rk ${i < 3 ? 'top' : ''}">${i + 1}</span><span class="nm"><b>${esc(f.name)}</b></span><b class="v">${f.n}번</b></div>`).join('')}` : ''}
      <p class="sub small">지금까지 찾은 보물 ${h.total}개${h.best ? ` · 가장 빨리 ${h.best}번` : ''} · 새 보물은 ${Math.floor(h.resetIn / 60)}시간 ${h.resetIn % 60}분 뒤에 숨어요</p></div>
      <div class="acts"><button class="btn ghost" data-m="close">닫기</button><button class="btn primary" data-m="share">친구에게 자랑하기</button></div>`, async a => {
      if (a !== 'share') return;
      const d = new Date(Date.now() + 9 * 3600e3), text = `THE EARTH 오늘의 보물 (${d.getUTCMonth() + 1}월 ${d.getUTCDate()}일)\n${n}번 만에 찾았다! ${h.tries.map(t => SQUARE[t[4]]).join('')}\n너는 몇 번?`;
      try { if (navigator.share) { await navigator.share({ text, url: location.origin }); return; } } catch (e) { if (e?.name === 'AbortError') return; }
      try { await navigator.clipboard.writeText(`${text}\n${location.origin}`); this.hud.toast('자랑할 글을 복사했어요. 붙여 넣기만 하세요'); } catch { this.hud.toast(`${n}번 만에 찾았어요!`); }
    });
    if (r) c.onClose = () => this.goHome();
  }

  // ── 낚시 ──
  async fish() {
    if (!this.hasAnn) return this.hud.toast('함께 갈 앤이 있어야 해요');
    if (this.busy) return;
    this.busy = true;
    let s;
    try { s = await this.api.fishStart(); } catch (e) { this.busy = false; return this.err(e); }
    this.busy = false;
    const G = { phase: 'wait', hits: 0, round: 0, x: 0, dir: 1, zone: 0.4, t: 0 };
    let raf = 0, timer = 0, dead = false;
    const c = this.sheet(`<div class="fish-sheet"><h3>🐟 ${esc(s.place)} 낚시</h3>
      <p class="sub small">${esc(s.ann)}${s.who ? ` · ${esc(s.who)} 따라왔어요` : ' 함께'} — 입질이 오면 찌가 <b>초록 칸</b>에 들어올 때 당기세요. 세 번!</p>
      <div class="fish-scene"><div class="sky"></div><div class="bob"><i></i></div><div class="wave w1"></div><div class="wave w2"></div><div class="fs-msg">낚싯줄을 던졌어요…</div></div>
      <div class="fish-bar"><i class="zone"></i><b class="mark"></b></div>
      <div class="fish-dots">${'<i></i>'.repeat(3)}</div>
      <button class="btn primary fish-pull" type="button" disabled>기다리세요…</button></div>
      <div class="acts"><button class="btn ghost" data-m="close">그만하기</button></div>`, () => {}, { sticky: true });
    const $ = q => c.box.querySelector(q), msg = t => { const m = $('.fs-msg'); if (m) m.textContent = t; };
    const bar = $('.fish-bar'), zone = $('.zone'), mark = $('.mark'), btn = $('.fish-pull'), scene = $('.fish-scene');
    const stop = () => { dead = true; cancelAnimationFrame(raf); clearTimeout(timer); this.stopFish = null; };
    this.stopFish = stop;
    c.onClose = stop;
    const nextRound = () => {
      if (dead) return;
      G.phase = 'pull'; G.zone = 0.12 + Math.random() * (0.76 - s.zone); G.x = Math.random() < 0.5 ? 0 : 1; G.dir = G.x ? -1 : 1; G.t = performance.now(); G.start = G.t;
      zone.style.left = G.zone * 100 + '%'; zone.style.width = s.zone * 100 + '%'; bar.classList.add('on'); btn.disabled = false; btn.textContent = '당기기!';
    };
    const loop = now => {
      if (dead) return;
      if (G.phase === 'pull') {
        const dt = Math.min(0.05, (now - G.t) / 1000); G.t = now;
        G.x += G.dir * dt * s.speed;
        if (G.x > 1) { G.x = 2 - G.x; G.dir = -1; } else if (G.x < 0) { G.x = -G.x; G.dir = 1; }
        mark.style.left = G.x * 100 + '%';
        if (now - G.start > 7000) pull();   // 망설이면 놓친다
      }
      raf = requestAnimationFrame(loop);
    };
    const pull = () => {
      if (G.phase !== 'pull') return;
      const hit = G.x >= G.zone - 0.015 && G.x <= G.zone + s.zone + 0.015;
      G.phase = 'hold'; btn.disabled = true;
      c.box.querySelectorAll('.fish-dots i')[G.round]?.classList.add(hit ? 'ok' : 'no');
      if (hit) { G.hits++; this.sound.sfx('note'); buzz(25); } else { this.sound.sfx('click'); buzz([10, 30, 10]); }
      scene.classList.remove('tug'); void scene.offsetWidth; scene.classList.add('tug');
      msg(hit ? ['좋아요!', '그렇지!', '끌려와요!'][G.round] : ['앗, 헐거워요', '미끄러졌어요', '버티네요!'][G.round]);
      G.round++;
      if (G.round < 3) timer = setTimeout(nextRound, 650);
      else timer = setTimeout(async () => { if (dead) return; msg('건져 올리는 중…'); try { const r = await this.api.fishEnd(s.id, G.hits); stop(); this.fishResult(c, r.result, r.fish); } catch (e) { c.close(); this.err(e); } }, 700);
    };
    btn.addEventListener('pointerdown', e => { e.preventDefault(); pull(); });
    btn.addEventListener('keydown', e => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); pull(); } });
    timer = setTimeout(() => {
      if (dead) return;
      scene.classList.add('bite'); msg(s.tough >= 3 ? '엄청난 놈이다!!' : s.tough === 2 ? '묵직해요!' : '입질이다!'); this.sound.sfx('ask'); buzz([40, 40, 40]);
      timer = setTimeout(nextRound, 750);
    }, 1300 + Math.random() * 2200);
    raf = requestAnimationFrame(loop);
  }
  fishResult(c, r, f) {
    this.refresh();
    if (r.caught && r.dex) this.dexGot?.add(r.k);
    const big = r.caught && ((r.rec && f.total > 1) || r.k === 'gold' || r.cm >= 80);
    if (big) { this.sound.sfx('ach'); confetti(); buzz([30, 50, 30, 50, 90]); } else this.sound.sfx(r.caught ? 'note' : 'click');
    const d = this.sheet(r.caught ? `<div class="fish-done"><div class="catch ${r.k === 'gold' ? 'gold' : ''}">${fishArt(r.k)}</div>
        <h3>${esc(r.name)} <span class="cm">${r.cm}cm</span></h3>
        <div class="tags" style="justify-content:center">${r.rec ? '<span class="chip on">🏆 내 최고 기록!</span>' : ''}${r.dex ? `<span class="chip on">📖 도감 ${r.dex.n}번째</span>` : ''}</div>
        <p>${esc(r.line)}</p>${gotChips(r.got)}
        ${r.food ? '<p class="sub small">잡은 것은 마을 먹을거리가 됐어요.</p>' : ''}</div>`
      : `<div class="fish-done"><div class="catch gone">${fishArt('crucian')}</div><h3>놓쳤다!</h3><p>${esc(r.line)}</p></div>`
      + '', (a, ctx) => { if (a === 'again') { ctx.close(); this.fish(); } });
    d.box.insertAdjacentHTML('beforeend', `<p class="sub small" style="text-align:center">${f.best ? `내 최고 기록 ${esc(f.best.name)} ${f.best.cm}cm · ` : ''}지금까지 ${f.total}마리</p>
      <div class="acts"><button class="btn ghost" data-m="close">집으로</button>${f.left ? `<button class="btn primary" data-m="again">한 번 더 (${f.left}번 남음)</button>` : ''}</div>`);
  }

  // ── 도감 ──
  async dex(tab = 0) {
    let d;
    try { d = await this.api.dexGet(); } catch (e) { return this.err(e); }
    this.dexGot = new Set(Object.keys(d.got));
    const cat = i => DEX[i], has = k => d.got[k] != null;
    const nxt = DEX_STEPS.find(([n]) => n > d.n);
    const html = () => {
      const c = cat(tab), keys = Object.keys(c.items), n = keys.filter(has).length;
      return `<h3>📖 도감 <span class="chip">${d.n} / ${d.total}</span></h3>
        ${nxt ? `<div class="dex-next"><div class="bar"><i style="width:${Math.round(d.n / nxt[0] * 100)}%"></i></div><small class="sub">${nxt[0] - d.n}가지 더 모으면 별 ${nxt[1]} · 속삭임 ${nxt[2]}</small></div>` : '<p class="sub small">대단해요! 도감 선물을 모두 받았어요.</p>'}
        <div class="inner-tabs">${DEX.map((x, i) => `<button data-m="tab:${i}" class="${i === tab ? 'on' : ''}">${x.name}</button>`).join('')}</div>
        <p class="sub small" style="margin:6px 0 8px">${c.icon} ${n} / ${keys.length} · ${esc(c.how)}</p>
        <div class="dex-grid">${keys.map(k => `<button class="dex-c ${has(k) ? 'got' : ''}" data-m="c:${k}"><span class="pic">${dexArt(k, c.k)}</span><b>${has(k) ? esc(c.items[k].n) : '???'}</b></button>`).join('')}</div>
        <p class="dex-say sub small">칸을 누르면 어디서 만날 수 있는지 알려 줘요</p>
        <div class="acts"><button class="btn ghost" data-m="close">닫기</button></div>`;
    };
    // 그림은 창을 먼저 띄운 다음 찍는다
    const c = this.sheet(html(), (a, ctx) => {
      if (a.startsWith('tab:')) { tab = +a.slice(4); shootTab(); ctx.box.innerHTML = html(); return; }
      if (a.startsWith('c:')) {
        const k = a.slice(2), it = cat(tab).items[k], say = ctx.box.querySelector('.dex-say');
        ctx.box.querySelectorAll('.dex-c').forEach(x => x.classList.toggle('sel', x.dataset.m === a));
        if (say) say.innerHTML = has(k) ? `<b>${esc(it.n)}</b> — ${esc(it.d || it.h)}` : `<b>???</b> — ${esc(it.h ? it.h + '에서 만날 수 있어요' : '오늘의 보물찾기에서 나와요')}`;
      }
    });
    const shootTab = () => shoot(Object.keys(cat(tab).items));
    setTimeout(() => { if (c.box.querySelector('.dex-grid')) { shootTab(); c.box.innerHTML = html(); } }, 30);
  }
  /** 지구에서 짐승·나무·물을 눌렀다 → 처음이면 도감에 */
  async saw(n) {
    const s = this.state.settlements.get(n.sid), f = s?.feat || {};
    const k = n.kind === 'water' ? (n.river ? 'river' : f.sea ? 'sea' : f.lake ? 'lake' : null) : n.sp;
    if (!k || !DEX_CAT[k] || !this.dexGot || this.dexGot.has(k)) return;
    this.dexGot.add(k);
    try {
      const { add } = await this.api.dex(k, n.sid);
      if (!add) return;
      this.sound.sfx(add.step ? 'ach' : 'note'); buzz(20);
      this.hud.toast(`📖 도감에 새로 적었어요 — ${add.name} (${add.n}/${add.total})${add.step ? ` · 선물 ${gotText(add.step)}` : ''}`);
      this.refresh();
    } catch { this.dexGot.delete(k); }
  }

  // ── 별 가게 ──
  async shop() {
    let d;
    try { d = await this.api.shop(); } catch (e) { return this.err(e); }
    const html = (say = '') => `<h3>⭐ 별 가게 <span class="chip star">별 ${d.have}개</span></h3>
      <p class="sub small">모은 별로 앤과 마을에 좋은 일을 해 주세요. 물건마다 하루 한 번. 별을 써도 명예의 전당 순위는 줄지 않아요.</p>
      ${say ? `<div class="shop-say">${say}</div>` : ''}
      <div class="shop-list">${d.items.map(x => `<div class="shop-row ${x.why ? 'no' : ''}"><span class="ic">${x.icon}</span><span class="tx"><b>${esc(x.n)}</b><small>${esc(x.why || x.d)}</small></span><button class="btn small ${x.why ? 'ghost' : 'primary'}" data-m="b:${x.k}" ${x.why ? 'disabled' : ''}>⭐ ${x.c}</button></div>`).join('')}</div>
      <div class="acts"><button class="btn ghost" data-m="close">닫기</button></div>`;
    this.sheet(html(), async (a, ctx) => {
      if (!a.startsWith('b:') || this.busy) return;
      this.busy = true;
      try { const r = await this.api.buy(a.slice(2)); d = r.shop; this.sound.sfx('ach'); buzz(25); ctx.box.innerHTML = html(`${r.result.icon} ${esc(r.result.text)}`); ctx.box.scrollTop = 0; this.refresh(); } catch (e) { this.err(e); } finally { this.busy = false; }
    });
  }

  // ── 인생 결산 ──
  async life(which = null) {
    let d;
    try { d = await this.api.lives(); } catch (e) { return this.err(e); }
    let i = which ?? (d.now ? -1 : 0);   // -1 = 지금의 앤
    const card = x => {
      const col = '#ffd23f';
      return `<div class="life-card"><div class="lc-top"><img src="${avatarURL({ id: x.id, g: x.g, lk: x.lk, age: x.age }, col, 128)}" alt=""><div><small>${esc(x.name)} · ${x.age}세${x.cause ? ` · ${esc(x.cause)}` : ''}</small><h2>${esc(x.title.n)}</h2><p>${esc(x.title.d)}</p></div></div>
        <div class="lc-score"><b>${x.score}</b><span>점 · ${esc(x.rank)}</span></div>
        <div class="lc-parts">${x.parts.map(([n, v]) => `<div><span>${n}</span><div class="bar"><i style="width:${v / 2}%"></i></div><b>${v}</b></div>`).join('')}</div>
        ${x.also.length ? `<div class="tags">${x.also.map(t => `<span class="chip">${esc(t)}</span>`).join('')}</div>` : ''}
        ${x.bright ? `<div class="lc-q"><small>가장 빛난 순간</small>${esc(x.bright)}</div>` : ''}
        ${x.dear ? `<div class="lc-q"><small>가장 소중했던 사람</small>${esc(x.dear.name)}</div>` : ''}
        ${x.lines.length ? `<ul>${x.lines.map(l => `<li>${esc(l)}</li>`).join('')}</ul>` : ''}</div>`;
    };
    const html = () => {
      const x = i < 0 ? d.now : d.past[i];
      const tabs = (d.now ? 1 : 0) + d.past.length;
      return `<h3>📜 인생 결산</h3>
        ${tabs > 1 ? `<div class="inner-tabs">${d.now ? `<button data-m="t:-1" class="${i < 0 ? 'on' : ''}">지금 · ${esc(d.now.name)}</button>` : ''}${d.past.map((p, k) => `<button data-m="t:${k}" class="${i === k ? 'on' : ''}">🕯️ ${esc(p.name)}</button>`).join('')}</div>` : ''}
        ${x ? `${i < 0 ? `<p class="sub small">지금까지의 삶이에요. 앤이 떠날 때 이 점수로 별을 받고, 다음 앤에게 하나를 물려줘요.${d.best ? ` 최고 기록 <b>${d.best}점</b>` : ''}</p>` : ''}${card(x)}` : '<p class="empty">아직 돌아볼 삶이 없어요. 앤의 한 생이 끝나면 여기에 남아요.</p>'}
        ${d.legacy && i <= 0 && !d.now ? `<div class="sec">🎁 다음 앤에게 물려줄 것</div><p class="sub small">${esc(josa(d.legacy.from, '이/가'))} 남긴 것 중 하나를 골라 주세요. 고르지 않으면 솜씨가 이어져요.</p>
          <div class="legacy">${d.legacy.opts.map(o => `<button class="wh-opt ${d.legacy.k === o.k ? 'sel' : ''}" data-m="l:${o.k}"><span class="ic">${o.icon}</span><span class="tx"><b>${esc(o.n)}</b><small>${esc(o.d)}</small></span>${d.legacy.k === o.k ? '<span class="feel yes">골랐어요</span>' : ''}</button>`).join('')}</div>` : ''}
        <div class="acts"><button class="btn ghost" data-m="close">닫기</button>${x ? '<button class="btn" data-m="share">카드로 자랑하기</button>' : ''}${!d.now ? '<button class="btn primary" data-m="next">이야기 이어 가기</button>' : ''}</div>`;
    };
    this.sheet(html(), async (a, ctx) => {
      if (a.startsWith('t:')) { i = +a.slice(2); ctx.box.innerHTML = html(); ctx.box.scrollTop = 0; }
      if (a.startsWith('l:')) { try { d = await this.api.legacy(a.slice(2)); this.sound.sfx('note'); const y = ctx.box.scrollTop; ctx.box.innerHTML = html(); ctx.box.scrollTop = y; } catch (e) { this.err(e); } }
      if (a === 'next') { ctx.close(); this.onDeploy?.(); }
      if (a === 'share') { ctx.close(); this.shareLife?.(i < 0 ? d.now : d.past[i]); }
    });
  }
}
