// The Earth — 화면 흐름: 인트로 → 서버 → 나라 → 앤 만들기 → 관찰
import { state, fmtDate } from './state.js';
import { api, auth, Live, loadSessions, saveSession, forgetSession, moveLink, takeMoved, SERVER, NATIVE } from './net.js';
import { World3D } from './scene/scene.js';
import { hydrateIcons } from './ui/icons.js';
import { restyle } from './ui/restyle.js';
import { autoDecorate } from './ui/decorate.js';
import { Creator } from './ui/creator.js';
import { Hud } from './ui/hud.js';
import { AskPanel } from './ui/asks.js';
import { sound } from './audio.js';
import { account, accountModal, settingsModal, inboxModal, recapModal, reportModal, tutorial, tutorialDone, googleReturn, sheet } from './ui/extras.js';
import { whisperSheet, whisperReply, fameSheet, treeSheet } from './ui/play.js';
import { Joy } from './ui/joy.js';
import { Realm } from './ui/realm.js';
import { shareCard, annLink } from './ui/share.js';
import { meeting } from './ui/meeting.js';
import { josa } from './ui/josa.js';
// 휴대폰 세로 화면: 아래쪽 시트에 가리지 않게 지구를 위로 올린다
const phoneLift = v => (innerWidth <= 860 && innerHeight > innerWidth ? v : 0);

const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const flag = code => /^[A-Z]{2}$/.test(code) ? String.fromCodePoint(...[...code].map(c => 0x1f1e6 + c.charCodeAt(0) - 65)) : '🏳️';

let meta, geo, w3d, live = null, hud = null;
const ctx = { server: null, session: null, country: null };

function show(id) {
  for (const s of ['intro', 'servers', 'country', 'creator']) $('#' + s).classList.toggle('hidden', s !== id);
}

function modal(html, onAct) {
  const m = $('#modal');
  m.querySelector('.modal-box').innerHTML = html;
  m.classList.remove('hidden');
  return new Promise(resolve => {
    m.onclick = e => {
      const a = e.target.closest('[data-m]')?.dataset.m;
      if (!a && e.target !== m) return;
      const val = onAct ? onAct(a || 'cancel', m) : a;
      if (val === false) return;
      m.classList.add('hidden');
      resolve(a || 'cancel');
    };
  });
}

function toast(text) {
  const t = $('#toast');
  t.textContent = text;
  t.classList.remove('hidden');
  $('#hud').classList.remove('hidden');
  clearTimeout(toast.t);
  toast.t = setTimeout(() => { t.classList.add('hidden'); if (!hud) $('#hud').classList.add('hidden'); }, 3000);
}

// 서버가 새 버전으로 바뀌었는지 (자동 업데이트 뒤 다시 이어질 때 알 수 있다)
// 앱(휴대폰 안에 화면 파일이 있는 경우)은 화면 파일이 따로 바뀌지 않으므로 묻지 않는다.
let seenVersion = null;
function checkVersion(v) {
  if (!v || NATIVE) return;
  if (!seenVersion) { seenVersion = v; return; }
  if (v === seenVersion || $('#update-bar')) return;
  // 화면을 안 보고 있으면 바로, 보고 있으면 눌러서 (보던 것을 끊지 않게). 다른 앱으로 넘어가면 그때 새로고침.
  if (document.hidden) return location.reload();
  const bar = document.createElement('button');
  bar.id = 'update-bar';
  bar.className = 'update-bar';
  bar.textContent = '새 버전이 나왔어요 · 새로고침';
  bar.onclick = () => location.reload();
  document.body.append(bar);
  document.addEventListener('visibilitychange', () => { if (document.hidden) location.reload(); });
}

async function boot() {
  hydrateIcons(document);
  autoDecorate(document.body);   // 이모지 → 선 아이콘 (ui/decorate.js)
  $('#loading').classList.remove('hidden');
  // 앱처럼: 서비스 워커(빠른 재방문, 휴대폰 알림)
  if ('serviceWorker' in navigator && !NATIVE) navigator.serviceWorker.register('/sw.js').catch(() => {});
  // 앱 안에서는 약관 같은 페이지 링크를 서버 주소로
  if (SERVER) for (const a of document.querySelectorAll('a[href^="/"]')) a.href = SERVER + a.getAttribute('href');
  [meta, geo] = await Promise.all([api('/api/meta'), api('/api/geo')]);
  w3d = new World3D($('#scene'), meta, geo.countries, geo.borders);
  w3d.setState(state);
  // 지구 사진이 오면 (늦어도 6초) 첫 화면을 연다
  await Promise.race([w3d.ready, new Promise(r => setTimeout(r, 6000))]);
  $('#loading').classList.add('hidden');
  refreshAccount();
  // 구글 로그인에서 돌아왔으면 마무리
  googleReturn({ toast, onChange: onAccount });
  // 소리: 장면이 알려 주는 상태(고도·날씨·밤·시대)를 넘겨준다
  setInterval(() => {
    const se = w3d.sense;
    if (!se) return;
    se.era = se.s ? state.countries.get(se.s.country)?.era ?? 0 : 0;
    sound.feed(se);
  }, 200);
  // 버튼 누르는 소리
  addEventListener('click', e => { if (e.target.closest('.btn, .tabs button, .seg button')) sound.sfx('click'); }, true);
  const moved = takeMoved();
  intro();
  if (moved) setTimeout(() => toast('하던 게임을 새 주소로 옮겨 왔어요. 이어하기를 눌러 주세요'), 1200);
  moveBar();
}
/** 임시 주소로 들어왔고 정해진 새 주소가 있으면, 하던 게임째 옮겨 갈 길을 첫 화면에 보여 준다 */
function moveBar() {
  if (!meta.home || NATIVE || !location.hostname.endsWith('.trycloudflare.com') || new URL(meta.home).host === location.host) return;
  const a = document.createElement('a');
  a.className = 'update-bar move-bar';
  a.href = meta.home; a.textContent = '새 주소로 이사했어요 — 하던 게임 그대로 옮기기';
  a.onclick = () => { a.href = moveLink(meta.home); };
  $('#intro').appendChild(a);
}

// ── 계정 ──
async function refreshAccount() {
  if (auth.get()?.token) {
    try { const r = await api('/api/auth/me'); auth.set({ ...auth.get(), account: r.account }); ctx.games = r.games; if (r.account.prefs?.sound) sound.set(r.account.prefs.sound); }
    catch { ctx.games = []; }
  } else ctx.games = [];
  const acc = account();
  $('#intro-account').textContent = acc ? `👤 ${acc.username}` : '로그인';
  paintIntro();
}
const onAccount = () => { refreshAccount(); };
/** 보여 줄 로그인 버튼: 웹은 구글(서버 설정 시), 앱은 휴대폰 자체 구글·애플 로그인 */
const loginKinds = () => ({ google: NATIVE ? !!meta.nativeLogin?.google : !!meta.googleLogin, apple: NATIVE && !!meta.nativeLogin?.apple });
const openSettings = () => settingsModal({ toast: msg => (hud ? hud.toast(msg) : toast(msg)), onAccount, google: loginKinds().google, onTutorial: hud ? () => tutorial({ hasMine: !!ctx.session }) : null });
/** 이어할 수 있는 게임: 이 기기에 저장된 것 + 계정에 묶인 것 */
function allSessions() {
  const list = loadSessions();
  for (const g of ctx.games || []) if (!list.some(s => s.serverId === g.serverId && s.token === g.token)) list.push({ ...g, seenAcc: g.seen });
  return list;
}
// '그동안 있었던 일'을 위해 마지막으로 본 게임 시각을 기억한다
const annKey = s => `theEarth.ann.${s.serverId}.${s.token}`;   // 첫 화면에서 부를 내 앤의 이름
const seenKey = s => `theEarth.seen.${s.serverId}.${s.token}`;
const getSeen = s => { let v = 0; try { v = +localStorage.getItem(seenKey(s)) || 0; } catch { /* */ } return Math.max(v, s.seenAcc || 0, (ctx.games || []).find(g => g.token === s.token)?.seen || 0); };
function markSeen() {
  const s = ctx.session;
  if (!s || !state.world) return;
  const clock = Math.floor(state.now());
  const nm = state.anns.get(hud?.mainId)?.n;
  try { localStorage.setItem(seenKey(s), String(clock)); if (nm) localStorage.setItem(annKey(s), nm); } catch { /* */ }
  if (account()) api(`/api/servers/${s.serverId}/seen`, { token: s.token, clock }).catch(() => null);
}
setInterval(() => { if (ctx.mode === 'observe') markSeen(); }, 60_000);
document.addEventListener('visibilitychange', () => { if (document.hidden && ctx.mode === 'observe') markSeen(); });

// ── 인트로 ──
/** 하던 게임이 있으면 '이어하기'를 앞에, 누가 기다리는지도 함께 */
function paintIntro() {
  const s = allSessions()[0], go = $('#intro [data-act=continue]'), st = $('#intro [data-act=start]');
  let nm = null; try { nm = s && localStorage.getItem(annKey(s)); } catch { /* */ }
  go.classList.toggle('primary', !!s); st.classList.toggle('primary', !s); (s ? go : st).parentNode.prepend(s ? go : st);
  st.textContent = s ? '새로 시작' : '시작하기';
  $('#intro .tagline').innerHTML = nm ? `<b>${esc(nm)}</b>${josa(nm, '이/가').slice(nm.length)} 기다리고 있어요` : '스스로 생각하고, 사랑하고, 나라를 세우는 사람들 — <b>앤</b>';
}
function intro() {
  show('intro'); paintIntro();
  const title = $('.intro-title');
  title.classList.remove('show');
  $('.skip-hint').style.opacity = '1';
  let done = false;
  const landed = () => {
    if (done) return; done = true;
    title.classList.add('show');
    $('.skip-hint').style.opacity = '0';
    w3d.menuSpin(true);
  };
  w3d.playIntro(landed);
  // 공유 링크로 들어왔으면 (/?w=서버&a=앤) 첫 화면을 건너뛰고 그 앤을 바로 보여 준다
  const qp = new URLSearchParams(location.search), deepW = qp.get('w'), deepA = +qp.get('a') || null;
  if (deepW) { history.replaceState(null, '', location.pathname); w3d.introSkip?.(); openShared(deepW, deepA); return; }
  $('#intro').onclick = e => {
    const act = e.target.closest('[data-act]')?.dataset.act;
    if (act === 'account') { account() ? openSettings() : accountModal({ toast, onChange: onAccount, ...loginKinds() }); return; }
    if (act === 'settings') { openSettings(); return; }
    if (e.target.closest('.intro-foot')) return;
    if (!done) { w3d.introSkip?.(); return; }
    if (act === 'start') startGame();
    if (act === 'continue') continueGame();
  };
}

/** 시작하기: 고를 서버가 하나뿐이고 하던 게임도 없으면 곧바로 땅 고르기로 */
async function startGame() {
  const servers = await api('/api/servers').catch(() => []);
  const only = servers.length === 1 && !meta.openServers && !account()?.admin && !allSessions().some(x => x.serverId === servers[0].id);
  ctx.direct = only;
  if (!only) return showServers();
  ctx.server = servers[0]; pickCountry();
}

async function continueGame() {
  if (account()) await refreshAccount();
  const sessions = allSessions();
  if (!sessions.length) return toast(account() ? '아직 게임이 없습니다. 시작하기를 눌러 주세요.' : '저장된 게임이 없습니다. 시작하기를 누르거나, 다른 기기에서 하던 게임은 로그인해서 이어하세요.');
  let pick = sessions[0];
  if (sessions.length > 1) {
    const servers = await api('/api/servers').catch(() => []);
    const name = id => servers.find(s => s.id === id)?.name || id;
    let chosen = null;
    await modal(`<h3>이어하기</h3><p class="sub">어느 게임을 이어할까요?</p>
      <div style="display:grid;gap:8px;margin-top:12px">${sessions.map((s, i) => `<button class="btn" data-m="s${i}">${esc(s.playerName)} — ${esc(name(s.serverId))} · ${esc(s.countryName || s.country)}</button>`).join('')}</div>
      <div class="acts"><button class="btn ghost" data-m="cancel">취소</button></div>`, a => { if (a.startsWith('s')) chosen = sessions[+a.slice(1)]; });
    if (!chosen) return;
    pick = chosen;
  }
  try {
    const me = await api(`/api/servers/${pick.serverId}/me?token=${encodeURIComponent(pick.token)}`);
    const servers = await api('/api/servers');
    ctx.server = servers.find(s => s.id === pick.serverId);
    ctx.session = { ...pick, player: me.player, room: me.room };
    if (!me.anns.length) return openCreator();
    observe(false, null, getSeen(pick));
  } catch (e) {
    forgetSession(pick.serverId, pick.token);
    toast('저장된 게임을 찾을 수 없습니다: ' + e.message);
  }
}

// ── 서버 ──
async function showServers() {
  show('servers');
  const list = $('#server-list');
  list.innerHTML = '<p class="empty">서버 목록을 불러오는 중…</p>';
  const servers = await api('/api/servers');
  const sessions = allSessions();
  // 새 서버는 관리자만 연다 (서버도 관리자가 아니면 거절한다)
  const canOpen = !!(meta.openServers || account()?.admin);
  $('#btn-new-server').classList.toggle('hidden', !canOpen);
  if (canOpen && account()?.admin) $('#btn-new-server').lastChild.textContent = '새 서버 열기 · 관리자';
  list.innerHTML = servers.map(s => {
    const mine = sessions.find(x => x.serverId === s.id);
    return `<div class="server-card">
      <h3>${esc(s.name)}</h3>
      <div class="meta"><span class="date">📅 ${esc(s.date)}</span><span class="chip">👥 플레이어 ${s.players}</span><span class="chip">🧑 인구 ${s.population}</span><span class="chip">🌍 나라 ${s.countries}</span><span class="chip">⏱ ×${s.timeScale}</span></div>
      <div class="acts">
        ${mine ? `<button class="btn primary" data-continue="${s.id}">이어하기</button>` : ''}
        <button class="btn ${mine ? '' : 'primary'}" data-join="${s.id}">새로 시작</button>
      </div>
      <p class="sub small" style="grid-column:1">${new Date(s.created).toLocaleDateString('ko-KR')} 개설 — 1년 1월 1일부터 시작된 세계${s.paused ? ' · ⏸ 점검 중' : ''}</p>
    </div>`;
  }).join('') || '<p class="empty">서버가 없습니다.</p>';
  $('#servers').onclick = async e => {
    const t = e.target;
    if (t.closest('[data-act=back]')) { show('intro'); return; }
    if (t.closest('[data-act=new-server]')) return newServer();
    const j = t.closest('[data-join]'), c = t.closest('[data-continue]');
    if (j) { ctx.server = servers.find(s => s.id === j.dataset.join); pickCountry(); }
    if (c) {
      const sess = sessions.find(x => x.serverId === c.dataset.continue);
      try {
        const me = await api(`/api/servers/${sess.serverId}/me?token=${encodeURIComponent(sess.token)}`);
        ctx.server = servers.find(s => s.id === sess.serverId);
        ctx.session = { ...sess, player: me.player, room: me.room };
        me.anns.length ? observe(false, null, getSeen(sess)) : openCreator();
      } catch (err) { forgetSession(sess.serverId, sess.token); toast(err.message); showServers(); }
    }
  };
}

/** 공유 링크: 그 서버에 들어가 그 앤을 따라간다 (내 앤이 그 서버에 있으면 내 계정으로, 없으면 구경꾼으로) */
async function openShared(serverId, annId) {
  try {
    const servers = await api('/api/servers');
    ctx.server = servers.find(s => s.id === serverId);
    if (!ctx.server) { toast('없는 서버예요'); showServers(); return; }
    const sess = allSessions().find(x => x.serverId === serverId);
    if (sess) {
      try { const me = await api(`/api/servers/${sess.serverId}/me?token=${encodeURIComponent(sess.token)}`); ctx.session = { ...sess, player: me.player, room: me.room }; } catch { ctx.session = null; }
    } else ctx.session = null;
    observe(false);
    const pick = () => setTimeout(() => {
      if (!hud || !annId) return;
      hud.select(annId, true);
      if (!ctx.session) hud.toast('공유받은 앤을 보고 있어요. 나도 앤을 만들어 함께 살아 보세요 — 오른쪽 위 🌱 시작하기');
    }, 1500);
    if (state.world) pick(); else state.on('init', function once() { pick(); });
  } catch (e) { toast(e.message); showServers(); }
}

async function newServer() {
  let name = '';
  const res = await modal(`<h3>새 서버 열기</h3>
    <p class="sub">새 서버는 지금 이 순간 <b>1년 1월 1일 0시</b>부터 시작합니다. 아무도 없는 지구에서 첫 문명이 시작됩니다.</p>
    <label class="field" style="margin-top:12px"><span>서버 이름</span><input id="srv-name" maxlength="30" placeholder="예: 제2서버 · 새벽"></label>
    <div class="acts"><button class="btn ghost" data-m="cancel">취소</button><button class="btn primary" data-m="ok">서버 열기</button></div>`,
  (a, m) => { if (a === 'ok') name = m.querySelector('#srv-name').value; });
  if (res !== 'ok') return;
  try { await api('/api/servers', { name }); toast('새 서버가 열렸습니다 — 1년 1월 1일'); } catch (e) { toast(e.message); }
  showServers();
}

// ── 나라 선택 ──
function connect(serverId) {
  if (live && live.serverId === serverId) return live;
  live?.close();
  state.reset();
  live = new Live(serverId, {
    notes: m => { hud?.onNotes(m.notes); const top = m.notes.slice().sort((a, b) => b.lvl - a.lvl)[0]; if (top) sound.forIcon(top.icon); },
    init: m => { checkVersion(m.v); state.applyInit(m); },
    tick: m => {
      state.applyTick(m);
      hud?.onTick();
      if (ctx.mode === 'country') refreshCountryInfo();
      for (const e of m.events || []) if (e.kind === 'space' && e.sid) { w3d.launchRocket(e.sid); sound.sfx('rocket'); }
    },
    pos: m => state.applyPos(m.pos, false, !!m.full),
    ann: m => hud?.onAnnDetail(m.ann),
  }, ctx.session?.serverId === serverId ? ctx.session.token : null);
  return live;
}

let selectedIdx = -1;
function pickCountry() {
  show('country');
  ctx.mode = 'country';
  connect(ctx.server.id);
  w3d.menuSpin(false);
  w3d.setLift(phoneLift(0.25));
  w3d.mode = 'pick-country';
  w3d.rig.enabled = true;
  w3d.rig.flyTo({ alt: 15000, tilt: 90 });
  selectedIdx = -1;
  w3d.setSelectedCountry(-1);
  $('#country-card').classList.add('hidden');
  $('#country-confirm').disabled = true;
  const search = $('#country-search'), side = $('#country .country-side');
  search.value = ''; side.classList.remove('searching');
  $('#country .back').lastChild.textContent = ctx.direct ? '처음으로' : '서버 목록';
  const renderList = () => {
    const q = search.value.trim(), pop = c => state.countries.get(c.code)?.pop || 0;
    const items = geo.countries.map((c, i) => ({ c, i })).filter(({ c }) => !q || c.name.includes(q) || c.nameEn.toLowerCase().includes(q.toLowerCase()));
    items.sort((a, b) => pop(b.c) - pop(a.c) || a.c.name.localeCompare(b.c.name, 'ko'));   // 사람이 많이 사는 땅부터
    $('#country-results').innerHTML = items.slice(0, 120).map(({ c, i }) => {
      const st = state.countries.get(c.code);
      return `<button data-ci="${i}" class="${i === selectedIdx ? 'on' : ''}"><span>${flag(c.code)} ${esc(c.name)}</span><small>${st ? `${st.nation ? `🏯 ${esc(st.nation.name)}` : `부족 ${(st.tribes || []).filter(t => !t.gone).length}개`} · ${st.pop}명` : '빈 땅'}</small></button>`;
    }).join('') || '<p class="empty">그런 이름의 땅을 찾지 못했어요.</p>';
  };
  // 어디가 좋을지 모르는 사람을 위한 추천 셋: 가까운 땅 · 가장 북적이는 땅 · 아무도 없는 새 땅
  const picks = landPicks();
  $('#country-picks').innerHTML = picks.map(p => `<button data-ci="${p.i}"><i>${p.icon}</i><b>${esc(geo.countries[p.i].name)}</b><small>${p.why}</small></button>`).join('');
  $('#country-picks').onclick = e => { const b = e.target.closest('[data-ci]'); if (b) { side.classList.remove('searching'); selectCountry(+b.dataset.ci, true); } };
  renderList();
  search.oninput = renderList;
  search.onfocus = () => side.classList.add('searching');
  if (!state.world) state.on('init', function once() { if (ctx.mode === 'country' && selectedIdx < 0) pickCountry(); });
  else if (picks.length) selectCountry(picks[0].i, true);
  $('#country-results').onclick = e => { const b = e.target.closest('[data-ci]'); if (b) { side.classList.remove('searching'); search.blur(); selectCountry(+b.dataset.ci, true); } };
  w3d.onCountryPick = idx => selectCountry(idx, false);
  w3d.onCountryHover = (idx, x, y) => {
    const tip = $('#country-hover');
    if (idx < 0) { tip.classList.add('hidden'); return; }
    const c = geo.countries[idx];
    const st = state.countries.get(c.code);
    tip.innerHTML = `${flag(c.code)} <b>${esc(st?.nation?.name || st?.land || c.name)}</b>${st ? ` · ${st.nation ? '' : `부족 ${(st.tribes || []).filter(t => !t.gone).length}개 · `}${esc(st.eraName)} · ${st.pop}명` : ''}`;
    tip.style.left = x + 'px'; tip.style.top = y + 'px';
    tip.classList.remove('hidden');
  };
  $('#country').onclick = async e => {
    if (e.target.closest('[data-act=back]')) { ctx.mode = null; w3d.mode = 'menu'; w3d.menuSpin(true); $('#country-hover').classList.add('hidden'); ctx.direct ? (show('intro'), w3d.rig.flyTo({ alt: 21000, tilt: 90 })) : showServers(); }
    if (e.target.closest('#country-confirm')) joinCountry();
  };
}

/** 처음 온 사람에게 권하는 땅 */
function landPicks() {
  const at = code => geo.countries.findIndex(c => c.code === code), out = [], add = (code, why, icon) => { const i = at(code); if (i >= 0 && !out.some(o => o.i === i)) out.push({ i, why, icon }); };
  const near = (navigator.languages || [navigator.language || '']).map(l => l.split('-')[1]?.toUpperCase() || { ko: 'KR', ja: 'JP' }[l]).find(c => c && at(c) >= 0);
  if (near) add(near, '가까운 땅', '🏠');
  for (const c of [...state.countries.values()].filter(c => c.pop > 0).sort((a, b) => b.pop - a.pop).slice(0, 3)) if (out.length < 2) add(c.code, '가장 북적이는 땅', '🔥');
  const empty = geo.countries.filter(c => !state.countries.has(c.code) && c.rings.reduce((s, r) => s + r.length, 0) > 120);
  if (empty.length) add(empty[Math.floor(Date.now() / 864e5) % empty.length].code, '아무도 없는 새 땅', '🌱');
  return out;
}

function selectCountry(idx, fly) {
  selectedIdx = idx;
  const c = geo.countries[idx];
  w3d.setSelectedCountry(idx);
  if (fly || true) w3d.flyToCountry(c, Math.max(2500, Math.min(9000, Math.sqrt(c.rings.reduce((s, r) => s + r.length, 0)) * 120)));
  $('#country-confirm').disabled = false;
  refreshCountryInfo();
  document.querySelectorAll('#country-results button, #country-picks button').forEach(b => b.classList.toggle('on', +b.dataset.ci === idx));
}

function refreshCountryInfo() {
  if (selectedIdx < 0) return;
  const c = geo.countries[selectedIdx];
  const st = state.countries.get(c.code);
  const players = [...state.players.values()].filter(p => p.country === c.code && p.anns);
  const card = $('#country-card');
  card.classList.remove('hidden');
  const tribes = (st?.tribes || []).filter(t => !t.gone);
  card.innerHTML = `<h3>${flag(c.code)} ${esc(st?.nation ? st.nation.name : st?.land || c.name)}${(st?.nation?.name || st?.land || c.name) !== c.name ? ` <small>지금의 ${esc(c.name)}</small>` : ''}</h3>
    <p class="sub" style="margin:0">${st
      ? st.nation
        ? `🏯 ${esc(josa(st.nation.founderName || '누군가', '이/가'))} 세운 나라 · ${esc(st.eraName)} · ${st.pop}명이 살아요${st.leader ? `<br>${esc(st.leader.title)} ${esc(st.leader.name)}` : ''}`
        : `아직 나라가 없는 부족 시대 · ${esc(st.eraName)} · ${st.pop}명이 살아요`
      : '아직 아무도 살지 않아요. 부족 서너 개가 움집을 짓기 시작하고, 내 앤은 그중 한 집의 아이가 돼요.'}${players.length ? ` · 다른 플레이어 ${players.length}명` : ''}</p>
    ${!st?.nation && tribes.length ? `<div class="tribe-mini">${tribes.slice(0, 4).map(t => `<span><i class="tdot" style="background:${t.color}"></i>${esc(t.name)} ${t.pop}</span>`).join('')}</div>` : ''}`;
}

async function joinCountry() {
  // 이름은 묻지 않는다: 로그인했으면 계정 아이디, 아니면 서버가 '손님 ####'으로 정한다
  const c = geo.countries[selectedIdx];
  try {
    const r = await api(`/api/servers/${ctx.server.id}/join`, { country: c.code });
    const name = r.player?.name || '손님';
    ctx.session = { serverId: ctx.server.id, token: r.token, playerName: name, country: c.code, countryName: c.name, player: r.player, room: meta.maxAnns };
    live?.hello(r.token);
    saveSession({ serverId: ctx.server.id, token: r.token, playerName: name, country: c.code, countryName: c.name });
    $('#country-hover').classList.add('hidden');
    openCreator();
  } catch (e) { toast(e.message); }
}

// ── 앤 만들기 ──
let creator = null;
async function openCreator() {
  ctx.mode = 'creator';
  show('creator');
  hud?.destroy(); hud = null;
  // 화면이 뜨자마자 버튼이 눌려도 놓치지 않게: 나라 정보와 첫 앤들이 준비될 때까지 기다렸다가 처리한다
  let markReady;
  const ready = new Promise(r => { markReady = r; });
  $('#creator').onclick = async e => {
    const act = e.target.closest('[data-act]')?.dataset.act;
    if (!act) return;
    await ready;
    if (!creator) return;
    if (act === 'back') { creator.close(); creator = null; hud ? null : pickCountry(); }
    if (act === 'random-all') creator.shuffle();
    if (act === 'deploy') deploy();
  };
  const country = geo.countries.find(c => c.code === ctx.session.country);
  w3d.mode = 'pick-country';
  w3d.setSelectedCountry(geo.countries.indexOf(country));
  w3d.flyToCountry(country, 4500);
  const info = await api(`/api/servers/${ctx.session.serverId}/country/${country.code}?token=${encodeURIComponent(ctx.session.token || "")}`).catch(() => ({ mode: 'pioneer', families: 0 }));
  creator?.close();
  creator = new Creator($('#creator'), { culture: country.culture, countryName: country.name, room: ctx.session.room ?? meta.maxAnns, max: meta.maxAnns, mode: info.mode, families: info.families, village: info.village, mine: info.mine, look: info.look, era: info.era });
  try { await creator.open(); } finally { markReady(); }
}

async function deploy() {
  if (!creator?.a || deploy.busy) return;
  deploy.busy = true;
  const a = creator.a, btn = $('#creator [data-act=deploy]'); btn.disabled = true;
  try {
    const spec = { name: a.name, gender: a.gender, age: a.age, traits: a.traits, abilities: a.abilities, ambition: a.ambition, sty: a.sty, start: a.start === 'baby' ? 'baby' : 'youth' };
    const r = await api(`/api/servers/${ctx.session.serverId}/deploy`, { token: ctx.session.token, anns: [spec] });
    sound.sfx('deploy');
    creator.close(); creator = null;
    observe(true, r.anns?.[0]?.id, null, { kind: a.kind, home: r.home, baby: a.start === 'baby' });
  } catch (e) { toast(e.message); } finally { deploy.busy = false; btn.disabled = false; }
}

// ── 관찰 ──
let meet = null;
function observe(justDeployed = false, firstAnn = null, since = null, hello = null) {
  meet?.end(); meet = null;
  ctx.mode = 'observe';
  show(null);
  connect(ctx.server.id);
  if (ctx.session) live.hello(ctx.session.token);
  w3d.menuSpin(false);
  w3d.mode = 'observe';
  w3d.rig.enabled = true;
  w3d.setSelectedCountry(-1);
  hud?.destroy();
  const me = ctx.session ? { id: ctx.session.player?.id, name: ctx.session.playerName, country: ctx.session.country } : null;
  w3d.setMyCountry(me?.country);
  hud = new Hud({
    state, w3d, live, me, meta,
    fetchBuilding: bid => api(`/api/servers/${ctx.server.id}/building/${bid}`),
    modal, serverId: ctx.server.id, serverName: ctx.server.name,
    // 내 앤이 세상을 떠났을 때: 아이·손주로 대를 잇거나, 새로 태어나기
    onDeployMore: async () => {
      if (!ctx.session) { pickCountry(); return; }   // 구경꾼: 이 서버에서 내 앤을 만든다
      const r = await api(`/api/servers/${ctx.session.serverId}/me?token=${encodeURIComponent(ctx.session.token)}`).catch(() => null);
      if (!r) return;
      if (r.main) return hud.toast('한 계정에 앤은 한 명이에요. 내 앤이 살아 있어요');
      const heirs = r.heirs || [];
      const res = await modal(`<h3>🕯️ 이야기를 이어 갈까요?</h3>
        <p class="sub">내 앤은 세상을 떠났어요. ${heirs.length ? '남은 아이·손주 중 한 명으로 <b>대를 이을</b> 수도 있고, ' : ''}새 앤으로 <b>다시 태어날</b> 수도 있어요.</p>
        ${heirs.length ? `<div class="heir-list">${heirs.map(h => `<button class="btn" data-m="heir:${h.id}">${esc(h.n)} <small class="sub" style="margin:0">${h.g === 'M' ? '남' : '여'}${h.j ? ' · ' + esc(h.j) : ''}</small></button>`).join('')}</div>` : ''}
        <div class="acts"><button class="btn ghost" data-m="cancel">나중에</button><button class="btn primary" data-m="ok">새로 태어나기</button></div>`);
      if (res.startsWith('heir:')) {
        try { const h = await api(`/api/servers/${ctx.session.serverId}/heir`, { token: ctx.session.token, ann: +res.slice(5) }); hud.toast(`${h.ann.n}의 이야기가 이어집니다`); hud.select(h.ann.id, true); } catch (e) { hud.toast(e.message); }
        return;
      }
      if (res !== 'ok') return;
      ctx.session.room = 1;
      openCreator();
    },
    onExit: async () => {
      const r = await modal(`<h3>처음 화면으로</h3><p class="sub">앤들은 당신이 없어도 계속 살아갑니다. 이어하기로 언제든 돌아올 수 있어요.</p><div class="acts"><button class="btn ghost" data-m="cancel">계속 보기</button><button class="btn primary" data-m="ok">처음으로</button></div>`);
      if (r !== 'ok') return;
      markSeen(); meet?.end(); meet = null;
      hud.destroy(); hud = null; live?.close(); live = null; state.reset(); w3d.labels.clear(); ctx.session = null;
      w3d.mode = 'menu'; w3d.rig.flyTo({ alt: 16000, tilt: 90 }); w3d.menuSpin(true);
      show('intro'); $('.intro-title').classList.add('show');
    },
  });
  Object.assign(hud, {
    onSettings: openSettings,
    onInbox: async () => {
      const r = await api(`/api/servers/${ctx.session.serverId}/inbox?token=${encodeURIComponent(ctx.session.token)}`).catch(e => { hud.toast(e.message); return null; });
      if (r) inboxModal({ notes: r.notes, ach: r.ach, meta, onAnn: id => hud.select(id, true) });
    },
    onReport: d => reportModal({ server: ctx.server.id, ann: d, toast: msg => hud.toast(msg) }),
  });
  // 앤이 묻는다: 오른쪽 위 질문 카드 (내 앤이 있을 때만)
  if (ctx.session) {
    const base = `/api/servers/${ctx.session.serverId}`, tk = ctx.session.token;
    hud.asks = new AskPanel({
      state, sound, onAnn: id => hud.select(id, true),
      api: {
        list: () => api(`${base}/asks?token=${encodeURIComponent(tk)}`),
        answer: (qid, k) => api(`${base}/asks/${encodeURIComponent(qid)}`, { token: tk, k }),
        mode: mode => api(`${base}/asks-mode`, { token: tk, mode }),
      },
    });
  }
  if (hud.asks) hud.asks.onLayout = () => { if (!document.body.classList.contains('meeting')) hud?.layout(); };
  // 속삭임·도전 (내 앤이 있을 때), 명예의 전당 (구경꾼도)
  if (ctx.session) {
    const base = `/api/servers/${ctx.session.serverId}`, tk = ctx.session.token;
    hud.playApi = {
      get: () => api(`${base}/play?token=${encodeURIComponent(tk)}`),
      whisper: (k, b) => api(`${base}/whisper`, { token: tk, k, b }),
      reroll: i => api(`${base}/challenge/reroll`, { token: tk, i }),
    };
    hud.onRestyle = () => {
      const a = state.anns.get(hud.mainId); if (!a) return;
      restyle({ a, age: state.ageOf(a), era: state.countries.get(a.c)?.era ?? 0, serverId: ctx.server.id, token: ctx.session.token, sound, toast: m => hud?.toast(m), onDone: x => { if (x) { state.anns.set(x.id, x); hud?.renderLeft(true); hud?.renderAnn(); } } });
    };
    hud.onWhisper = async () => {
      const play = await hud.playApi.get().catch(e => { hud.toast(e.message); return null; });
      if (!play) return;
      hud.setPlay(play);
      const wh = play.wh;
      if (wh.why) return hud.toast(wh.why);
      if (wh.active) return hud.toast('앤이 아직 지난 속삭임을 마음에 두고 있어요');
      if (wh.n + wh.bonus <= 0) return hud.toast('속삭임을 다 썼어요. 조금 기다리면 다시 생겨요');
      sound.sfx('open');
      const pickd = await whisperSheet(sheet, play);
      if (!pickd) return;
      try {
        const r = await hud.playApi.whisper(pickd.k, pickd.b);
        hud.setPlay(r);
        sound.sfx(r.result.follow ? 'note' : 'click');
        whisperReply(sheet, r.result, wh.ann?.name);
      } catch (e) { hud.toast(e.message); hud.pollPlay(true); }
    };
    hud.onReroll = async i => {
      try { hud.setPlay(await hud.playApi.reroll(i)); hud.toast('다른 도전으로 바꿨어요'); } catch (e) { hud.toast(e.message); }
    };
    hud.pollPlay(true);
    // 오늘의 놀이: 선물 · 보물찾기 · 낚시 · 도감 · 별 가게 · 인생 결산
    const jget = k => api(`${base}/joy/${k}?token=${encodeURIComponent(tk)}`), jpost = (k, b = {}) => api(`${base}/joy/${k}`, { token: tk, ...b });
    hud.joy = new Joy({
      hud, w3d, state, sheet, sound,
      api: {
        gift: () => jpost('gift'), huntGet: () => jget('hunt'), hunt: (lat, lon) => jpost('hunt', { lat, lon }), fishStart: () => jpost('fish/start'), fishEnd: (fid, hits) => jpost('fish/end', { fid, hits }),
        dexGet: () => jget('dex'), dex: (k, sid) => jpost('dex', { k, sid }), shop: () => jget('shop'), buy: k => jpost('shop', { k }), lives: () => jget('lives'), legacy: k => jpost('legacy', { k }),
      },
      onDeploy: () => hud.onDeployMore?.(),
      shareLife: x => shareCard({
        ann: { id: x.id, n: x.name, g: x.g, lk: x.lk, age: x.age }, color: state.players.get(ctx.session?.player?.id)?.color, icon: '📜',
        title: `${x.title.n} — ${x.score}점`, sub: `${x.age}세 · ${x.rank}`, lines: [x.title.d, ...(x.bright ? [`가장 빛난 순간: ${x.bright}`] : []), ...x.lines], foot: ctx.server?.name || '', url: annLink(ctx.server.id, x.id),
      }, { modal, toast: t => hud.toast(t) }),
    });
  }
  // 나랏일: 요충지·원정·정책·외교·문명 지수 (구경꾼은 지도와 순위만)
  {
    const base = `/api/servers/${ctx.server.id}/realm`, tk = ctx.session?.token;
    hud.realm = new Realm({ hud, w3d, state, sheet, sound, api: { get: () => api(tk ? `${base}?token=${encodeURIComponent(tk)}` : base), post: (k, b = {}) => api(`${base}/${k}`, { token: tk, ...b }) } });
  }
  // 예측 대결 (구경꾼도 볼 수 있다)
  hud.betApi = { get: () => api(`/api/servers/${ctx.server.id}/bets${ctx.session ? `?token=${encodeURIComponent(ctx.session.token)}` : ''}`) };
  hud.onBet = async (id, k) => {
    if (!ctx.session) return hud.toast('내 앤이 있어야 맞힐 수 있어요');
    try { hud.bets = await api(`/api/servers/${ctx.server.id}/bets/${encodeURIComponent(id)}`, { token: ctx.session.token, k }); sound.sfx('click'); hud.toast('골랐어요! 결과가 나오면 알려 드릴게요'); hud.renderLeft(true); } catch (e) { hud.toast(e.message); }
  };
  hud.onTree = async id => {
    if (!id) return;
    const t = await api(`/api/servers/${ctx.server.id}/tree/${id}`).catch(e => { hud.toast(e.message); return null; });
    if (t) { sound.sfx('open'); treeSheet(sheet, t, { myId: ctx.session?.player?.id, onAnn: aid => hud.select(aid, true) }); }
  };
  hud.onFame = async () => {
    const d = await api(`/api/servers/${ctx.server.id}/fame${ctx.session ? `?token=${encodeURIComponent(ctx.session.token)}` : ''}`).catch(e => { hud.toast(e.message); return null; });
    if (d) { sound.sfx('open'); fameSheet(sheet, d, { onAnn: id => hud.select(id, true) }); }
  };
  w3d.onAnnPick = id => hud.select(id, false);
  w3d.onAnnTag = id => hud.select(id, true);
  // 집·일터를 누르면 오른쪽에 자세한 창, 그 밖의 건물은 짧은 말풍선
  w3d.onBuildingPick = (bid, x, y) => {
    const b = state.buildings.get(bid), k = meta.buildings[b?.type]?.kind;
    if (b && (k === 'home' || b.co || k === 'work' || k === 'farm')) hud.showBuilding(bid); else hud.buildingTip(bid, x, y);
  };
  w3d.onNaturePick = (n, x, y) => hud.natureTip(n, x, y);
  w3d.onTownClick = sid => hud.flyTown(sid);
  w3d.onEmptyClick = () => {};
  w3d.rig.onUserMove = () => { if (hud?.detail) hud.renderAnn(); };
  const go = () => {
    if (me) {
      const c = state.countries.get(me.country);
      const s = c && (state.settlements.get(c.capital) || [...state.settlements.values()].find(x => x.country === me.country));
      if (s) w3d.rig.flyTo({ lat: s.lat, lon: s.lon, alt: justDeployed ? 1.1 : 2.2 });
      if (justDeployed) {
        // 첫 만남 → 첫 질문 → 짧은 안내
        const guide = () => { if (ctx.mode === 'observe' && hud) { w3d.cities.selected = firstAnn; if (!tutorialDone()) setTimeout(() => { if (ctx.mode === 'observe') tutorial({ hasMine: true, short: true, baby: hello?.baby }); }, 900); } };
        if (firstAnn) meet = meeting({ hud, w3d, state, id: firstAnn, ...hello, sound, onDone: guide }); else guide();
      } else if (since != null) {
        // 다시 들어왔을 때: 그동안 있었던 일 (게임 속 하루 이상 지났을 때)
        api(`/api/servers/${ctx.session.serverId}/recap?token=${encodeURIComponent(ctx.session.token)}&since=${since}`).then(r => {
          if (ctx.mode !== 'observe') return;
          // 그동안 있었던 일을 닫으면 오늘의 선물 (아직 안 받았으면)
          const gift = () => { if (ctx.mode === 'observe' && hud?.play?.joy?.visit.can && $('#modal').classList.contains('hidden') && !document.getElementById('coach')) hud.joy?.open('gift'); };
          if (r.days >= 1 && since > 0) recapModal(r, { scale: state.scale, onAnn: id => hud.select(id, true), onClose: () => setTimeout(gift, 350) });
          else if (!tutorialDone()) setTimeout(() => tutorial({ hasMine: true, short: true }), 1500);
          else setTimeout(gift, 2200);
        }).catch(() => null);
      }
      if (ctx.session) {
        api(`/api/servers/${ctx.session.serverId}/inbox?token=${encodeURIComponent(ctx.session.token)}`).then(r => {
          const seen = since ?? getSeen(ctx.session);
          hud?.setUnread(r.notes.filter(n => n.t > seen).length);
        }).catch(() => null);
      }
    } else {
      const s = [...state.settlements.values()].sort((a, b) => b.pop - a.pop)[0];
      if (s) w3d.rig.flyTo({ lat: s.lat, lon: s.lon, alt: 3 });
    }
  };
  if (state.world) go(); else state.on('init', function once() { if (ctx.mode === 'observe') go(); });
}

boot().catch(e => { console.error(e); $('#loading').innerHTML = `<p>불러오기 실패: ${esc(e.message)}</p>`; });
window.__earth = { state, get w3d() { return w3d; }, get hud() { return hud; }, ctx };
// 화면이 들여다보는 마을이 바뀌면 서버에 알린다 (그 마을 사람들의 위치만 받는다)
setInterval(() => {
  const v = w3d?.cities?.viewSids;
  if (!v || !live) return;
  const k = v.join(',');
  if (live._viewKey !== k) { live._viewKey = k; live.view(v); }
}, 1000);
