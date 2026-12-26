// 관찰 화면: 앤은 조종할 수 없다. 대신 그들의 속마음과 인생을 들여다보고, 갈림길에서 물어 오면 조언할 수 있다.
import { fmtDate, fmtTime, fmtDateTime, localHour, MIN_LIFE } from '../state.js';
import { josa } from './josa.js';
import { avatarHTML, setAvatarEra } from './avatar.js';
import { icon } from './icons.js';
import { homeDesign } from '../scene/homes.js';
import { shareCard, annLink } from './share.js';
import { playCardsHTML, betsHTML, natureTownHTML } from './play.js';
import { FAUNA_NAMES } from '../scene/fauna.js';
import { joyCardHTML, joyLeft } from './joy.js';
import { realmLeft } from './realm.js';
import { LEVELS } from '../shared/realm.js';
// 공유할 만한 순간 (연대기의 아이콘)
const NOTABLE = new Set(['👑', '🏯', '⚔️', '💍', '💒', '👶', '🎵', '📜', '🪀', '💡', '🌟', '🏆', '🕯️', '🌱', '🎨', '🛠️', '💃', '🍲', '🏳️', '🤝', '🧭', '🎓', '🏢', '💞', '🔥', '🌾', '🛖', '🏠']);

const landscapePhone = () => innerWidth <= 960 && innerHeight <= 500 && innerWidth > innerHeight;
const isMobile = () => innerWidth <= 860 && !landscapePhone();
const WEMO = { 맑음: '☀️', 구름: '☁️', 비: '🌧️', 소나기: '🌦️', 폭우: '⛈️', 눈: '🌨️', 폭설: '❄️', 바람: '🌬️', 안개: '🌫️', 무더위: '🥵', 한파: '🥶', 태풍: '🌀' };
const INST = { transit: '🚌 공영버스', hall: '🏛️ 관청', academy: '📚 학당', temple: '⛩️ 신전', seodang: '📜 서당', kinder: '🧸 유치원', school: '🏫 초등학교', middle: '🏫 중학교', high: '🏫 고등학교', univ: '🎓 대학교', lab: '🔬 국립 연구소' };
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const pct = v => Math.max(0, Math.min(100, v));
const bar = (v, color = 'var(--accent)') => `<div class="bar"><i style="width:${pct(v)}%;background:${color}"></i></div>`;
const relCls = k => ['partner', 'spouse', 'crush', 'ex'].includes(k) ? 'love' : ['parent', 'child', 'sibling'].includes(k) ? 'fam' : ['friend', 'best'].includes(k) ? 'friend' : ['rival', 'enemy'].includes(k) ? 'bad' : '';
// 돈: 서버가 보내는 값은 원(가계부·현금) 또는 만원(연봉·회사 자금·국고)
const fmtMan = man => { man = Math.round(man); const eok = Math.floor(Math.abs(man) / 10000), rest = Math.abs(man) % 10000, sign = man < 0 ? '-' : ''; return eok ? `${sign}${eok}억${rest ? ` ${rest.toLocaleString()}만` : ''}원` : `${sign}${rest.toLocaleString()}만원`; };
const fmtWon = won => (Math.abs(won) >= 10000 ? fmtMan(won / 10000) : `${Math.round(won).toLocaleString()}원`);
// 2026년 소득세+지방소득세 실효세율 (서버 budget.js 와 같은 표)
const TAX_PTS = [[0, 0], [1500, 0], [2000, 0.006], [2600, 0.012], [3000, 0.017], [3600, 0.026], [4000, 0.032], [5000, 0.048], [6000, 0.062], [7000, 0.076], [8000, 0.09], [10000, 0.115], [15000, 0.17], [20000, 0.21], [30000, 0.26], [50000, 0.31], [1e9, 0.33]];
const taxRate = a => { for (let i = 1; i < TAX_PTS.length; i++) { const [x1, y1] = TAX_PTS[i - 1], [x2, y2] = TAX_PTS[i]; if (a <= x2) return y1 + (y2 - y1) * (a - x1) / (x2 - x1); } return 0.33; };
// 교차로 이름 (서버 traffic.js 와 같은 규칙)
const STEM = ['새', '큰', '솔', '달', '해', '별', '꽃', '샘'];
const crossName = node => { const [i, j] = String(node).split(',').map(Number); return `${j === 0 ? '중앙로' : `${STEM[Math.abs(j) % 8]}${j > 0 ? '남' : '북'}로`}·${i === 0 ? '관청로' : `${STEM[(Math.abs(i) + 3) % 8]}${i > 0 ? '동' : '서'}길`} 사거리`; };
const mhFmt = v => `${Math.round(v).toLocaleString()}인시`;
const ago = (now, t) => { const m = now - t; if (m < 60) return '방금'; if (m < 1440) return `${Math.floor(m / 60)}시간 전`; if (m < 1440 * 30) return `${Math.floor(m / 1440)}일 전`; return fmtDate(t); };

// 자연 누르기에 쓰는 설명
const DOMESTIC = new Set(['cow', 'buffalo', 'pig', 'sheep', 'goat', 'horse', 'llama', 'dog', 'cat', 'chicken', 'duck']);
const BIRDS = new Set(['chicken', 'duck', 'egret', 'pigeon', 'sparrow', 'magpie', 'crow', 'gull', 'swallow', 'goose', 'hawk', 'parrot']);
const BUGS = new Set(['butterfly', 'bee', 'dragonfly']);
const ANIMAL_INFO = {
  deer: '풀과 나뭇잎을 먹고 무리 지어 다닌다. 겁이 많다. 고기와 가죽을 주고, 뿔은 도구가 된다.', boar: '밤에 돌아다니며 땅을 파헤친다. 성나면 사람도 들이받는다.',
  rabbit: '풀숲에 산다. 새끼를 많이 쳐서 금방 는다.', fox: '꾀가 많다. 밤에 닭장을 노린다.', bear: '힘이 아주 세다. 겨울엔 굴에서 잠을 잔다.',
  wolf: '무리 지어 사냥한다. 밤이면 울음소리가 들린다.', squirrel: '가을이면 도토리를 모아 숨겨 둔다. 숨긴 곳을 잊어 숲이 넓어진다.', reindeer: '추운 땅에 산다. 이끼를 먹는다.',
  arcticfox: '털이 눈처럼 하얗다.', polarbear: '얼음 위에서 물범을 사냥한다.', elephant: '땅에서 가장 큰 짐승. 무리를 할머니가 이끈다.', zebra: '줄무늬는 사람마다 다른 손금 같다.',
  antelope: '아주 빠르다. 넓은 들에 무리 지어 산다.', monkey: '나무를 타며 열매를 먹는다. 사람 흉내를 낸다.', camel: '물 없이 오래 버틴다. 혹에는 기름이 들어 있다.',
  cow: '논밭을 갈고 젖을 준다. 집안의 큰 재산이다.', buffalo: '물을 좋아한다. 무논을 간다.', pig: '아무거나 잘 먹는다. 잔칫날 고기가 된다.', sheep: '털을 깎아 옷을 짓는다.',
  goat: '젖과 고기를 준다. 가파른 곳도 잘 오른다.', horse: '멀리, 빨리 간다. 수레를 끈다.', llama: '높은 산에서 짐을 나른다.', dog: '집을 지키고 사냥에 따라간다. 사람의 오랜 친구.',
  cat: '쥐를 잡는다. 제멋대로다.', chicken: '알을 낳는다. 새벽마다 운다.', duck: '논에서 벌레를 잡아먹는다.', egret: '논과 물가에서 물고기를 노린다.',
  pigeon: '사람 사는 곳 어디에나 있다.', sparrow: '추수 때 곡식을 쪼아 먹어 미움을 받는다.', magpie: '울면 반가운 손님이 온다는 길조.', crow: '영리하다. 먹이를 숨겨 둔다.',
  gull: '바닷가 하늘을 빙빙 돈다.', swallow: '봄에 와서 처마에 집을 짓고, 가을에 남쪽으로 간다.', goose: '가을이면 V자로 날아와 겨울을 난다.', hawk: '높이 떠서 들쥐와 토끼를 노린다.',
  parrot: '알록달록하다. 사람 말을 흉내 낸다.', butterfly: '꽃을 옮겨 다닌다.', bee: '꽃가루를 옮기고 꿀을 모은다. 건드리면 쏜다.', dragonfly: '모기를 잡아먹는다. 가을엔 고추잠자리.',
};
const TREE_INFO = {
  pine: ['소나무', '사철 푸르다. 송진은 불쏘시개, 솔잎은 떡을 찔 때 깐다.'], broad: ['참나무', '단단해서 집 기둥과 땔감으로 쓴다.'],
  birch: ['자작나무', '하얀 껍질은 불이 잘 붙어 불쏘시개가 된다.'], poplar: ['버드나무', '물가를 좋아한다. 가지로 바구니를 엮는다.'],
  palm: ['야자나무', '열매 속 달콤한 물을 마신다. 잎으로 지붕을 인다.'], bush: ['덤불', '작은 새와 토끼가 숨어 산다.'],
};

export class Hud {
  constructor({ state, w3d, live, me, meta, onDeployMore, onExit, onInbox, onSettings, onReport, fetchBuilding, modal, serverId, serverName }) {
    Object.assign(this, { state, w3d, live, me, meta, onDeployMore, onExit, onInbox, onSettings, onReport, fetchBuilding, modal, serverId, serverName });
    this.unread = 0;
    this.el = document.getElementById('hud');
    this.left = document.getElementById('left-body');
    this.right = document.getElementById('right');
    this.tab = me ? 'mine' : 'all';
    this.innerTab = 'chron';
    this.selected = null;
    this.detail = null;
    this.filter = '';
    this.newsFilter = 'all';
    this.lastEventId = state.events.length ? state.events[state.events.length - 1].id : 0;
    this.el.classList.remove('hidden');
    document.querySelectorAll('#left-tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === this.tab));
    // 구경꾼이면 '시작하기', 내 앤이 떠났으면 '다시 시작'
    const dm = document.getElementById('btn-deploy-more');
    dm.classList.toggle('hidden', !!me);
    if (dm.lastChild?.nodeType === 3) dm.lastChild.textContent = me ? '다시 시작' : '시작하기';
    document.getElementById('btn-inbox').classList.toggle('hidden', !me);
    this.setUnread(0);
    this.bind();
    // 휴대폰: 목록은 아래쪽 시트로, 처음엔 접어 두고 세상을 먼저 보여 준다
    const left = document.getElementById('left'); left.classList.toggle('closed', isMobile());
    this.layout();
    // 시트가 열리고 닫힐 때마다 보고 있는 곳을 가려지지 않는 자리로
    this.sheetEye = new MutationObserver(() => this.layout()); this.sheetEye.observe(left, { attributes: true, attributeFilter: ['class'] });
    setAvatarEra(a => this.state.countries.get(a.c || a.country)?.era);
    this.renderTop();
    this.renderLeft(true);
    this.timer = setInterval(() => this.renderTop(), 250);
  }

  destroy() {
    clearInterval(this.timer); this.sheetEye?.disconnect();
    this.asks?.destroy(); this.asks = null;
    this.realm?.destroy(); this.realm = null;
    this.joy?.destroy(); this.joy = null;
    document.getElementById('joy-fab')?.classList.add('hidden');
    document.getElementById('realm-fab')?.classList.add('hidden');
    this.el.classList.add('hidden');
    this.right.classList.add('hidden');
    this.el.onclick = null;
    removeEventListener('click', this.onGhost, true);
  }

  bind() {
    // 마우스는 누르는 순간 바로, 손가락은 '톡' 하고 뗐을 때만 (목록을 밀어 올리다가 잘못 눌리지 않게)
    const tapSafe = (panel, actionAt) => {
      panel.onpointerdown = e => {
        if (e.button !== 0) return;
        const fn = actionAt(e.target);
        if (!fn) return;
        const finger = e.pointerType === 'touch' || e.pointerType === 'pen';
        if (!finger) { e.preventDefault(); fn(); return; }
        this.tap = { fn, x: e.clientX, y: e.clientY, t: performance.now(), panel };
      };
      panel.onpointerup = e => {
        const tp = this.tap;
        this.tap = null;
        if (!tp || tp.panel !== panel) return;
        if (Math.hypot(e.clientX - tp.x, e.clientY - tp.y) < 12 && performance.now() - tp.t < 700) { this.ghost = { x: e.clientX, y: e.clientY, t: performance.now() }; tp.fn(); }
      };
      panel.onpointercancel = () => { this.tap = null; };
    };
    // 손가락을 떼는 순간 창이 닫히면, 뒤따라오는 '클릭'이 그 아래 있던 단추를 누른다 (닫기를 눌렀는데 다른 탭이 열리던 문제) → 그 클릭 하나만 버린다
    this.onGhost = e => {
      const g = this.ghost;
      this.ghost = null;
      if (g && performance.now() - g.t < 600 && Math.hypot(e.clientX - g.x, e.clientY - g.y) < 16) { e.stopPropagation(); e.preventDefault(); }
    };
    addEventListener('click', this.onGhost, true);
    tapSafe(this.left, t => {
      if (t.closest('[data-act=restyle]')) return () => this.onRestyle?.();
      const ann = t.closest('[data-ann]');
      return ann ? () => this.select(+ann.dataset.ann, true) : null;
    });
    // 앤 상세 창은 실시간으로 다시 그려지므로, 누르는 순간 무엇을 눌렀는지 기억해 둔다
    tapSafe(this.right, t => {
      const it = t.closest('[data-itab]');
      if (it) return () => { this.innerTab = it.dataset.itab; this.renderAnn(); };
      const ann = t.closest('[data-ann]');
      if (ann) return () => this.select(+ann.dataset.ann, true);
      const town = t.closest('[data-town]');
      if (town) return () => this.flyTown(+town.dataset.town);
      const act = t.closest('[data-act]')?.dataset.act;
      if (act === 'close-ann') return () => this.select(null);
      if (act === 'follow') return () => this.toggleFollow();
      if (act === 'report') return () => this.detail && this.onReport?.(this.detail);
      if (act === 'share') return () => this.shareAnn();
      if (act === 'restyle') return () => this.onRestyle?.();
      if (act === 'tree') return () => this.detail && this.onTree?.(this.detail.id);
      const sl = t.closest('[data-share-life]');
      if (sl) return () => this.shareAnn(+sl.dataset.shareLife);
      return null;
    });
    this.el.onclick = e => {
      if (e.target.closest('#left-body [data-ann]') || e.target.closest('#right')) return;
      const t = e.target;
      const tab = t.closest('#left-tabs button');
      if (tab) { this.tab = tab.dataset.tab; document.querySelectorAll('#left-tabs button').forEach(b => b.classList.toggle('on', b === tab)); if (isMobile()) { document.getElementById('left').classList.remove('closed'); this.layout(); } this.renderLeft(true); return; }
      const ann = t.closest('[data-ann]');
      if (ann) { this.select(+ann.dataset.ann, true); return; }
      const town = t.closest('[data-town]');
      if (town) { this.flyTown(+town.dataset.town); return; }
      const it = t.closest('[data-itab]');
      if (it) { this.innerTab = it.dataset.itab; this.renderAnn(); return; }
      const ja = t.closest('[data-jall]');
      if (ja) { this.jobAll = ja.dataset.jall === '1'; this.renderLeft(true); return; }
      const nf = t.closest('[data-nf]');
      if (nf) { this.newsFilter = nf.dataset.nf; this.renderLeft(true); return; }
      const act = t.closest('[data-act]')?.dataset.act;
      if (act === 'close-ann') this.select(null);
      if (act === 'follow') this.toggleFollow();
      if (act === 'share') this.shareAnn();
      const sl = e.target.closest('[data-share-life]');
      if (sl) this.shareAnn(+sl.dataset.shareLife);
      if (act === 'deploy-more') this.onDeployMore?.();
      if (act === 'inbox') { this.setUnread(0); this.onInbox?.(); }
      if (act === 'asks') this.asks?.toggle();
      if (act === 'whisper') this.onWhisper?.();
      if (act === 'joy') { this.joy?.open('hub'); return; }
      if (act === 'realm') { this.realm?.open(); return; }
      const jy = t.closest('[data-joy]');
      if (jy) { this.joy?.open(jy.dataset.joy); return; }
      if (act === 'ch-reroll') this.onReroll?.(+t.closest('[data-act]').dataset.i);
      if (act === 'fame') this.onFame?.();
      const bt = t.closest('[data-bet]');
      if (bt && !bt.disabled) { this.onBet?.(bt.dataset.bet, bt.dataset.k); return; }
      if (act === 'tree' && !e.target.closest('#right')) this.onTree?.(+(t.closest('[data-act]').dataset.id || this.mainId));
      if (act === 'settings') this.onSettings?.();
      if (act === 'report' && this.detail) this.onReport?.(this.detail);
      if (act === 'home') this.goHome();
      if (act === 'toggle-left') { document.getElementById('left').classList.toggle('closed'); this.layout(); }
      if (t.closest('.brand')) this.onExit?.();
    };
    this.left.oninput = e => {
      if (e.target.id === 'ann-search') { this.filter = e.target.value.trim(); this.renderLeft(true, true); }
      if (e.target.id === 'job-search') { this.jobFilter = e.target.value; this.renderLeft(true, true); }
    };
  }

  /** 휴대폰: 열린 시트에 가려지지 않게 3D 화면을 위로 올린다 */
  layout() {
    if (this.asks?.open) this.asks.place();
    if (!isMobile()) return this.w3d.setLift(0);
    const right = !this.right.classList.contains('hidden'), left = !document.getElementById('left').classList.contains('closed');
    this.w3d.setLift(right ? 0.27 : this.asks?.open ? 0.23 : left ? 0.22 : 0);
  }

  goHome() {
    const c = this.me && this.state.countries.get(this.me.country);
    const s = c && (this.state.settlements.get(c.capital) || [...this.state.settlements.values()].find(x => x.country === c.code));
    if (s) this.flyTown(s.id);
  }

  flyTown(sid, card = true) {
    const s = this.state.settlements.get(sid);
    if (!s) return;
    this.w3d.rig.follow = null;
    this.w3d.rig.flyTo({ lat: s.lat, lon: s.lon, alt: 1.6 });
    if (card) this.showTown(sid);
  }

  /** 마을 정보: 자연, 날씨, 있는 것과 없는 것, 주민 */
  showTown(sid) {
    const st = this.state, s = st.settlements.get(sid);
    if (!s) return;
    this.selected = null; this.detail = null; this.townId = sid; this.bldId = null;
    this.w3d.cities.selected = null; this.live?.watch(null);
    const c = st.countries.get(s.country);
    const f = s.feat || {};
    const nature = [f.mountain ? '🏔️ 험한 산' : '⛰️ 언덕과 산', f.sea && '🌊 바다', f.river && '🏞️ 강', f.lake && '💧 호수', '🌲 숲', { desert: '🏜️ 사막 기후', snow: '❄️ 추운 땅', tropical: '🌴 더운 땅' }[f.biome]].filter(Boolean);
    const inst = s.inst || [];
    const pubs = inst.filter(x => !x.startsWith('co:')).map(k => INST[k] || k);
    const cos = {};
    for (const x of inst.filter(x => x.startsWith('co:'))) { const k = x.slice(3); cos[k] = (cos[k] || 0) + 1; }
    const coList = Object.entries(cos).map(([k, n]) => `${this.meta.industries[k]?.name || k}${n > 1 ? ' ×' + n : ''}`);
    const n = s.need || {};
    const hasBuilder = !!cos.construction;
    const needs = [];
    if (n.homes) needs.push(`🏠 집이 필요한 사람 ${n.homes}명`);
    if (n.bricks) needs.push(`🧱 벽돌·기와가 모자라 공사가 멈추거나 초가집에 머문다${cos.brickworks ? '' : ' — 벽돌 가마가 없다'}`);
    if (n.builder) needs.push('🔨 큰 건물·연립주택을 지어 줄 건설회사가 없다');
    if (n.school) needs.push(`🎒 학교에 못 가는 아이 ${n.school}명 — 나이에 맞는 학교가 없다`);
    if (n.clinic) needs.push(`🤒 아픈데 병원이 없는 사람 ${n.clinic}명`);
    if (!hasBuilder && (c?.era || 0) >= 2 && !n.builder) needs.push('🔨 건설회사가 없어 시장·관청 같은 큰 건물은 공사가 더디다');
    if (s.food < s.pop * 2) needs.push('🍚 식량이 모자란다');
    if ((c?.era || 0) >= 4 && !inst.includes('fire') && s.pop >= 20) needs.push(`🚒 소방서가 없다 — 불이 나면 이웃들이 물을 길어 날라야 하고, 다 타 버리기 쉽다${n.fire ? ' (최근 화재)' : ''}`);
    if ((c?.era || 0) >= 4 && !inst.includes('police') && s.pop >= 30) needs.push('🚓 경찰서가 없어 도둑이 들어도 잡기 어렵다');
    // 도로와 관청 부서
    const RG = this.meta.roadGrades || [];
    const roadCount = {};
    for (const g of Object.values(s.roads || {})) roadCount[g] = (roadCount[g] || 0) + 1;
    const works = [...st.buildings.values()].filter(b => b.sid === sid && b.infra && !b.done);
    const hall = [...st.companies.values()].find(co => co.sid === sid && co.pub && co.ind === 'hall');
    const deptNames = (hall?.depts || []).map(k => (this.meta.depts || []).find(d => d.key === k)).filter(Boolean);
    const roadHtml = `<div class="sec">도로</div><div class="tags">${Object.keys(roadCount).sort((a, b) => b - a).map(g => `<span>${['🟫', '⚪', '🪨', '⬛', '🛣️'][g] || ''} ${esc(RG[g]?.name || '길')} ${roadCount[g]}구간</span>`).join('') || '<span>아직 길이 없다</span>'}</div>`
      + works.filter(w => !w.project).map(w => `<div class="row" style="display:flex;justify-content:space-between;font-size:13px;padding:3px 2px"><span>🚧 ${esc(w.name)} <span class="sub small">${w.segs?.length || 0}구간 → ${esc(RG[w.grade]?.name || '')} · 투입 ${mhFmt(w.mh || 0)}</span></span><b>${Math.round((w.p || 0) * 100)}%${w.ct ? ` · ${esc(st.companies.get(w.ct)?.name || '')} ${w.crew}명` : ' · 일용직·이웃'}</b></div>`).join('')
      + this.trafficHTML(s, works.filter(w => w.project))
      + (hall ? `<div class="sub small" style="margin:4px 2px">🏛️ ${esc(hall.name)}: ${deptNames.length ? deptNames.map(d => `${esc(d.name)}(${esc(d.does)})`).join(' · ') : '아직 부서가 없다'}${deptNames.some(d => d.key === 'urban') ? '' : ' — 도시환경과가 생겨야 길을 고친다'}</div>` : `<div class="sub small" style="margin:4px 2px">관청이 없어 길은 사람들이 밟아 다진 흙길뿐이다</div>`);
    const people = [...st.anns.values()].filter(a => a.al && a.s === sid).sort((a, b) => a.b - b.b);
    this.right.classList.remove('hidden');
    if (isMobile() && !this.townShown) { document.getElementById('left').classList.add('closed'); this.layout(); }
    this.townShown = true;
    this.right.innerHTML = `<div id="ann-panel"><div class="ap-head" style="grid-template-columns:1fr auto">
      <div><h2>${esc(s.name)} <span class="chip">${esc(s.levelName)}</span></h2><div class="meta">${esc(this.polityName(c, s.id))} · ${esc(c?.eraName || '')} · 인구 ${s.pop}명 · ${fmtDate(s.founded)} 세워짐</div></div>
      <div class="acts"><button class="btn small ghost" data-act="close-ann">${icon('close')}닫기</button></div></div>
      <div class="ap-body">
        ${s.weather ? `<div class="now"><div class="what"><span class="em">${WEMO[s.weather.k] || '🌤️'}</span>${esc(s.weather.season)} · ${esc(s.weather.k)} · ${s.weather.temp}°C</div><div class="line">식량 ${s.food} · 마을 반경 ${s.radius}m</div></div>` : ''}
        <div class="sec">자연</div><div class="tags">${nature.map(x => `<span>${x}</span>`).join('')}</div>
        <div class="sec">있는 것</div>${pubs.length || coList.length ? `<div class="tags">${pubs.map(x => `<span>${esc(x)}</span>`).join('')}${coList.map(x => `<span>🏢 ${esc(x)}</span>`).join('')}</div>` : '<p class="sub">아직 아무것도 없다. 자연뿐.</p>'}
        ${(() => { const cl = [...st.companies.values()].filter(co => co.sid === sid).sort((x, y) => y.emp - x.emp); return cl.length ? `<div class="sec">일터 (${cl.reduce((t, co) => t + co.emp, 0)}명 근무)</div>` + cl.map(co => `<div class="row" style="display:flex;justify-content:space-between;font-size:13px;padding:3px 2px"><span>${co.pub ? '🏛️' : '🏢'} ${esc(co.name)} <span class="sub small">${esc(co.indName)}</span></span><b>${co.emp}${co.cap ? '/' + co.cap : ''}명${co.sites ? ` · 현장 ${co.sites}` : ''}</b></div>`).join('') : ''; })()}
        ${roadHtml}
        <div class="sec">없어서 아쉬운 것</div>${needs.length ? needs.map(x => `<div class="mem neg">${esc(x)}</div>`).join('') : '<p class="sub">지금은 큰 불편이 없다.</p>'}
        ${natureTownHTML(s.nature, { now: st.now(), scale: st.scale })}
        ${(s.culture || []).length ? `<div class="sec">이 마을 사람들이 즐겨 하는 것</div>${s.culture.map(c => `<div class="mem">${c.icon} ${esc(c.kindName)} <b>'${esc(c.name)}'</b> <span class="sub small">— ${esc(c.by)} 지음 · 이 마을 ${c.here}명이 안다</span></div>`).join('')}` : ''}
        <div class="sec">사는 사람들 (${people.length})</div>${people.map(a => this.annRow(a)).join('')}
      </div></div>`;
  }

  select(id, fly = false) {
    this.selected = id;
    this.w3d.cities.selected = id;
    this.live?.watch(id);
    this.townId = null; this.bldId = null;
    if (!id) { this.right.classList.add('hidden'); this.w3d.rig.follow = null; this.detail = null; this.layout(); this.renderLeft(true); return; }
    this.detail = null;
    this.right.classList.remove('hidden');
    if (isMobile() || landscapePhone()) document.getElementById('left').classList.add('closed');
    this.layout();
    this.right.innerHTML = '<div id="ann-panel"><p class="empty">앤의 마음을 읽는 중…</p></div>';
    if (fly) {
      const a = this.state.anns.get(id);
      if (a?.al) {
        this.following = true;
        this.w3d.rig.follow = () => this.w3d.cities.annLL(this.state, id);
        this.w3d.rig.flyTo({ alt: Math.min(this.w3d.rig.tgt.alt, 0.09) });
      }
    }
    this.renderLeft(true);
  }

  toggleFollow() {
    const id = this.selected;
    if (!id) return;
    if (this.w3d.rig.follow) { this.w3d.rig.follow = null; }
    else { this.w3d.rig.follow = () => this.w3d.cities.annLL(this.state, id); if (this.w3d.rig.alt > 2) this.w3d.rig.flyTo({ alt: 0.09 }); }
    this.renderAnn();
  }

  onAnnDetail(d) {
    if (d && this.mainId && d.id === this.mainId) { this.mainDetail = d; this.mainAt = performance.now(); if (this.tab === 'mine') this.renderLeft(false); }
    if (!d || d.id !== this.selected) return;
    this.detail = d;
    this.renderAnn();
  }

  onTick() {
    this.renderLeft(false);
    if (this.bldId && !this.selected && performance.now() - (this.lastBld || 0) > 3000) { this.lastBld = performance.now(); this.showBuilding(this.bldId, true); }
    if (this.townId && !this.selected && performance.now() - (this.lastTown || 0) > 3000) { this.lastTown = performance.now(); const sc = this.right.querySelector('.ap-body')?.scrollTop; this.showTown(this.townId); const b = this.right.querySelector('.ap-body'); if (b && sc) b.scrollTop = sc; }
    // 새 소식: 내 앤 관련은 토스트
    const evs = this.state.events.filter(e => e.id > this.lastEventId);
    if (evs.length) {
      this.lastEventId = evs[evs.length - 1].id;
      const tk = document.getElementById('ticker');
      const top = evs.sort((a, b) => b.imp - a.imp)[0];
      tk.textContent = top.text;
    }
  }

  /** 내 앤의 큰 소식 (서버가 나에게만 보내는 알림) */
  onNotes(notes) {
    // 앤의 질문과 그 결과는 오른쪽 위 질문 카드가 보여 준다
    if (this.asks) this.asks.onNotes(notes);
    // 속삭임 결과·도전 성공·첫날 소식이 오면 '내 앤' 카드를 바로 새로
    if (notes.some(n => n.wh || n.ch || n.fd || n.joy || n.life || n.realm)) this.pollPlay(true);
    for (const n of notes) if (n.realm) this.realm?.onNote(n);
    // 내 앤이 막 떠났다: 잠시 뒤 인생 결산을 보여 준다
    if (notes.some(n => n.life)) setTimeout(() => { if (this.joy && document.getElementById('modal')?.classList.contains('hidden')) this.joy.open('life'); }, 2500);
    if (notes.some(n => n.bet)) this.pollBets(true);
    // 나랏일 지도를 보고 있으면 끝난 싸움은 '다시 보기'가 바로 뜬다 (같은 말을 두 번 하지 않게)
    const rest = (this.asks ? notes.filter(n => !this.asks.handles(n)) : notes).filter(n => !(n.rep && this.realm?.on));
    this.setUnread(this.unread + notes.length);
    const top = rest.slice().sort((a, b) => b.lvl - a.lvl)[0];
    if (top) this.toast(`${top.icon} ${top.name ? top.name + ' — ' : ''}${top.text}`);
  }
  setUnread(n) {
    this.unread = n;
    const b = document.getElementById('inbox-badge');
    if (b) { b.textContent = n > 99 ? '99+' : String(n); b.classList.toggle('hidden', !n); }
  }

  toast(text) {
    const t = document.getElementById('toast');
    t.textContent = text;
    // 위쪽 막대(휴대폰에선 두세 줄)와 열린 질문 카드를 가리지 않게
    const tb = document.querySelector('#hud .topbar')?.getBoundingClientRect().bottom || 56;
    const card = document.getElementById('ask-card');
    const cardOn = card && !card.classList.contains('hidden');
    t.style.top = ((isMobile() || landscapePhone()) && cardOn ? card.getBoundingClientRect().bottom + 8 : tb + 8) + 'px';
    t.classList.remove('hidden');
    clearTimeout(this.toastT);
    this.toastT = setTimeout(() => t.classList.add('hidden'), 4500);
  }

  tripText(t) {
    if (!t) return '🚶 걸어가는 중';
    if (t.k === 'car') return t.stop ? '🚦 빨간불에 서 있다' : '🚗 운전 중';
    return { walk1: `🚶 ${t.board} 정류장으로`, wait: `🚏 ${t.board} 정류장에서 버스 기다리는 중`, ride: `🚌 버스 타고 ${t.alight}까지`, walk2: `🚶 ${t.alight}에서 내려 걸어가는 중` }[t.leg] || '이동 중';
  }

  /** 마을 교통: 신호등, 붐비는 교차로, 버스 노선, 진행 중인 신호등·정류장 공사(단계·인시) */
  trafficHTML(s, projects) {
    const st = this.state, now = st.now();
    const sig = Object.keys(s.signals || {});
    const busCo = s.bus && st.companies.get(s.bus.co);
    const bus = !s.bus ? '<span>버스 없음 — 버스 회사나 공영버스가 생기면 노선을 깐다</span>'
      : s.bus.open ? `<span>🚌 ${esc(busCo?.name || '버스')} · 버스 ${s.bus.buses}대 · 정류장 ${s.bus.stops.length}곳 · 노선 ${(s.bus.len / 1000).toFixed(1)}km</span>`
        : `<span>🚏 버스 정류장 공사 ${s.bus.stops.filter(x => x.built).length}/${s.bus.stops.length} — 다 지어야 개통</span>`;
    const flow = (s.flowTop || []).filter(([, v]) => v >= 1).map(([k, v]) => `<span>${s.signals?.[k] ? '🚦' : '✖️'} ${esc(crossName(k))} 하루 ${Math.round(v)}대</span>`).join('');
    const proj = projects.map(w => {
      const stages = w.stages || [], i = w.stage || 0, cur = stages[i] || [];
      const doneMh = stages.slice(0, i).reduce((t, x) => t + x[1], 0);
      const waitDays = w.wait ? Math.max(0, (w.wait - now) / 1440) : 0;
      return `<div class="proj"><div class="row" style="display:flex;justify-content:space-between;font-size:13px"><span>${w.type === 'signal' ? '🚦' : '🚏'} ${esc(w.name)}</span><b>${Math.round((w.p || 0) * 100)}%</b></div>
        <div class="sub small">${waitDays > 0 ? `⏳ ${esc(w.waitName || '기다리는 중')} — ${waitDays < 1 ? `${Math.ceil(waitDays * 24)}시간` : `${Math.ceil(waitDays)}일`} 남음 (사람이 많아도 줄일 수 없다)` : `${i + 1}/${stages.length}단계 · ${esc(cur[0] || '')} (${esc(cur[2] || '')}) · ${mhFmt(Math.max(0, (w.p || 0) * w.work - doneMh))}/${mhFmt(cur[1] || 0)}`}</div>
        <div class="sub small">투입 실제 ${mhFmt(w.mh || 0)} · 표준 ${mhFmt(w.work)} · ${w.ct ? `${esc(st.companies.get(w.ct)?.name || '')} ${w.crew}명 (최대 ${w.maxCrew}명)` : '시공사를 찾는 중'}</div>
        <div class="stages">${stages.map((x, k) => `<span class="${k < i || (w.p >= 1) ? 'ok' : k === i ? 'now' : ''}" title="${esc(x[0])} ${x[1]}인시${x[3] ? ` + ${x[3]}일 기다림` : ''}">${k < i ? '✓' : k + 1}</span>`).join('')}</div></div>`;
    }).join('');
    return `<div class="sec">교통</div><div class="tags"><span>🚦 신호등 ${sig.length}곳</span>${bus}${flow}</div>${proj}`;
  }

  renderTop() {
    const st = this.state;
    if (!st.world) return;
    const now = st.now();
    document.getElementById('hud-server').textContent = st.world.name;
    document.getElementById('hud-date').textContent = fmtDateTime(now);
    let sub = st.scale ? `세계시 · ×${st.scale}` : "⏸ 점검 중 (시간이 멈춰 있어요)";
    const focus = this.selected && st.anns.get(this.selected);
    const s = focus ? st.settlements.get(focus.s) : (this.me && st.settlements.get(st.countries.get(this.me.country)?.capital));
    if (s) sub = `${s.name} 현지 ${String(Math.floor(localHour(now, s.lon))).padStart(2, '0')}:${String(Math.floor((localHour(now, s.lon) % 1) * 60)).padStart(2, '0')}${s.weather ? ` · ${s.weather.season} ${WEMO[s.weather.k] || ''} ${s.weather.k} ${s.weather.temp}°${s.snow > 0.15 ? ' · 눈 쌓임' : ''}` : ''} · ${sub}`;
    let pop = 0; for (const a of st.anns.values()) if (a.al) pop++;
    document.getElementById('hud-sub').textContent = `${sub} · 세계 인구 ${pop}명`;
    const meEl = document.getElementById('hud-me');
    if (this.me) {
      const p = st.players.get(this.me.id);
      const c = st.countries.get(this.me.country);
      let mine = null; for (const a of st.anns.values()) if (a.o === this.me.id && a.al) { mine = a; break; }
      meEl.innerHTML = `<span class="dot" style="background:${p?.color || '#888'}"></span>${esc(this.me.name)} · ${esc(this.polityName(c, mine?.s))}`;
    } else meEl.innerHTML = '👁️ 관전 중';
    // 한 계정에 앤은 한 명: 내 앤이 살아 있는 동안엔 '다시 시작' 버튼을 숨긴다
    let hasMain = false;
    if (this.me) for (const a of st.anns.values()) if (a.o === this.me.id && a.al) { hasMain = true; break; }
    const dm = document.getElementById('btn-deploy-more');
    dm.classList.toggle('hidden', !!this.me && hasMain);
    if (dm.lastChild?.nodeType === 3) dm.lastChild.textContent = this.me ? '다시 시작' : '시작하기';
  }

  /** 내 앤의 상세 (다른 앤을 보고 있을 때는 몇 초마다 따로 받아 온다) */
  pollMain(id) {
    if (this.selected === id) return;
    const now = performance.now();
    if (this.mainBusy || now - (this.mainAt || 0) < 3000) return;
    this.mainBusy = true;
    fetch(`/api/servers/${encodeURIComponent(this.live?.serverId || '')}/ann/${id}`).then(r => (r.ok ? r.json() : null)).then(d => {
      if (d && d.id === this.mainId) { this.mainDetail = d; if (this.tab === 'mine') this.renderLeft(true); }
    }).catch(() => {}).finally(() => { this.mainBusy = false; this.mainAt = performance.now(); });
  }

  /** 속삭임·도전 상태는 몇 초마다 따로 받아 온다 */
  pollPlay(force = false) {
    if (!this.playApi) return;
    const now = performance.now();
    if (this.playBusy || (!force && now - (this.playAt || 0) < 6000)) return;
    this.playBusy = true;
    this.playApi.get().then(r => this.setPlay(r)).catch(() => {}).finally(() => { this.playBusy = false; this.playAt = performance.now(); });
  }
  /** 예측 대결 판 (소식 탭을 볼 때 몇 초마다) */
  pollBets(force = false) {
    if (!this.betApi) return;
    const now = performance.now();
    if (this.betBusy || (!force && now - (this.betAt || 0) < 8000)) return;
    this.betBusy = true;
    this.betApi.get().then(r => { this.bets = r; if (this.tab === 'news') this.renderLeft(true); }).catch(() => {}).finally(() => { this.betBusy = false; this.betAt = performance.now(); });
  }
  setPlay(r) {
    if (!r?.wh) return;
    this.play = { wh: r.wh, ch: r.ch, fd: r.fd || null, up: r.up || [], joy: r.joy || this.play?.joy || null, realm: r.realm ?? this.play?.realm ?? null };
    this.renderFab();
    if (this.tab === 'mine') this.renderLeft(true);
  }

  /** 지구 위의 '오늘의 놀이' 단추: 할 것이 남아 있으면 숫자가 붙고 살짝 흔들린다 */
  renderFab() {
    const b = document.getElementById('joy-fab'), j = this.play?.joy;
    if (!b) return;
    b.classList.toggle('hidden', !j);
    if (!j) return;
    const n = joyLeft(j, !!this.play.wh?.ann), g = b.querySelector('.badge');
    g.textContent = n; g.classList.toggle('hidden', !n);
    b.classList.toggle('pulse', j.visit.can);
    // 나랏일: 정할 것이 남았거나 깃발이 가득 차면 숫자가 붙는다
    const rb = document.getElementById('realm-fab'), rl = this.play.realm, k = realmLeft(rl), rg = rb?.querySelector('.badge');
    if (!rb) return;
    rb.classList.toggle('hidden', !rl);
    rg.textContent = k; rg.classList.toggle('hidden', !k);
    rb.classList.toggle('alarm', !!rl?.inc);
  }

  /** '내 앤' 탭: 지금 무엇을, 왜, 어디서 / 감정·컨디션·몸 / 욕구 / 오늘 / 속마음 / 가족 / 살림 */
  mineHTML(a, d) {
    const st = this.state, age = st.ageOf(a), color = st.playerColor(a.o);
    const s = st.settlements.get(a.s), c = st.countries.get(a.c);
    const ps = st.pos.get(a.id);
    const act = d?.act, nd = d?.nd || {};
    const em = act?.emoji || this.meta.acts[ps?.act]?.emoji || '🙂';
    const label = act?.label || this.meta.acts[ps?.act]?.label || '쉬는 중';
    const role = d?.school ? `🎒 ${esc(d.school.name)}` : d?.job ? `💼 ${esc(d.job.title)}` : age < 4 ? '🍼 아기' : age < 19 ? '🏠 집에서 지냄' : d?.retired ? '🌿 은퇴' : '일자리를 찾는 중';
    const g = (k, v, col, e) => `<div class="mg"><span><i class="ge">${e}</i>${k}</span>${bar(v ?? 0, col)}<b>${Math.round(v ?? 0)}</b></div>`;
    let h = `<div class="my-ann">
      <div class="ma-head" data-ann="${a.id}"><span class="ma-face">${avatarHTML({ ...a, age }, color)}<button data-act="restyle" title="꾸미기" aria-label="머리와 색 바꾸기">🎨</button></span>
        <div><div class="nm">${esc(a.n)} <small>${a.g === 'M' ? '♂' : '♀'} ${age}세${d?.stage ? ' · ' + esc(d.stage) : ''}</small></div>
        <div class="sub small" style="margin:0">${role}${s ? ` · ${esc(c?.name || '')} ${esc(s.name)}` : ''}${d?.rel?.k ? ` · ${d.rel.icon} ${esc(d.rel.name)}` : ''}</div></div>
        <span class="go">자세히 ›</span></div>
      <div class="ma-now"><span class="em">${em}</span><div><b>${esc(label)}</b>${act?.target ? ` <span class="sub" style="margin:0">— <span class="linklike" data-ann="${act.target.id}">${esc(act.target.name)}</span></span>` : ''}${act?.ph === 'move' ? ` <span class="chip">${this.tripText(act.trip)}</span>` : ''}
        ${d?.why?.[0]?.r?.length ? `<div class="sub small" style="margin:2px 0 0">왜: ${esc(d.why[0].r.slice(0, 3).join(' · '))}</div>` : ''}
        ${act?.line ? `<div class="line">💬 ${esc(act.line)}</div>` : ''}</div></div>`;
    // 속삭임과 도전: 내가 먼저 건네는 한마디, 이번 생의 목표
    this.pollPlay();
    h += joyCardHTML(this.play?.joy);
    h += playCardsHTML(this.play, { now: st.now(), scale: st.scale });
    if (!d) return h + '<p class="sub small">앤의 마음을 읽는 중…</p></div>';
    h += `<div class="ma-chips">
        <span class="chip">감정 <b>${esc(d.emo?.k || '평온')}</b></span>
        <span class="chip">기분 ${d.mood > 0 ? '+' : ''}${d.mood}</span>
        <span class="chip ${d.stress > 60 ? 'neg' : ''}">스트레스 ${d.stress}</span>
        ${d.food && d.age >= 6 ? `<span class="chip ${d.food.cond.k < 85 ? 'neg' : ''}">컨디션 ${d.food.cond.k}%</span>` : ''}
        ${d.ill?.now ? `<span class="chip neg">${d.ill.now.icon} ${esc(d.ill.now.n)}</span>` : ''}
        ${d.preg ? '<span class="chip">🤰 아기를 기다림</span>' : ''}
      </div>
      ${d.emo?.why ? `<p class="sub small" style="margin:2px 2px 6px">${esc(d.emo.k || '')} — ${esc(d.emo.why)}</p>` : ''}
      <div class="ma-gauges">${g('배부름', nd.food, '#ff9f43', '🍙')}${g('기력', nd.energy, '#4cc9f0', '⚡')}${g('교류', nd.social, '#ff6b9a', '💬')}${g('즐거움', nd.fun, '#3ddc97', '🎈')}${g('건강', d.health, '#ff6b5b', '❤️')}</div>`;
    const day = d.today?.length ? d.today : d.yesterday || [];
    if (day.length) {
      const hm = m => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
      h += `<div class="sec">${day === d.today ? '오늘' : '어제'}</div>` + day.slice(-6).reverse().map(t => `<div class="tl"><time>${hm(t.h)}</time><span>${t.e}</span>${esc(t.x)}</div>`).join('');
    }
    if (d.th?.length) h += `<div class="sec">속마음</div>` + d.th.slice(0, 3).map(t => `<div class="thought">${esc(t.text)}<time>${ago(st.now(), t.t)}</time></div>`).join('');
    const fam = d.family || {}, fl = [];
    if (fam.spouse) fl.push(['배우자', fam.spouse]); else if (fam.partner) fl.push(['연인', fam.partner]);
    for (const p of fam.parents || []) fl.push(['부모', p]);
    for (const k of fam.kids || []) fl.push(['자녀', k]);
    for (const x of fam.siblings || []) fl.push(['형제자매', x]);
    if (fl.length) h += `<div class="sec">가족</div><div class="tags">${fl.map(([k, x]) => `<span class="linklike" data-ann="${x.id}">${k} ${esc(x.name)}${x.alive ? '' : ' 🕯️'}</span>`).join('')}</div>`;
    const best = (d.rels || []).filter(r => r.alive && r.k !== 'family').slice(0, 3);
    if (best.length) h += `<div class="sec">가까운 사람</div><div class="tags">${best.map(r => `<span class="linklike" data-ann="${r.id}">${esc(r.kind)} ${esc(r.name)}</span>`).join('')}</div>`;
    h += `<div class="sec">살림</div><div class="card" style="margin:4px 0">
        <div class="row"><span>가진 돈</span><b>${this.fmtMoney(d.fin?.cash || 0, d.fin?.era)}</b></div>
        <div class="row"><span>집</span><b>${d.home ? esc(d.home.name) + (d.home.done ? '' : ' (짓는 중)') : '없음'}</b></div>
        ${d.job ? `<div class="row"><span>일 만족도</span><b>${d.job.sat}</b></div>` : ''}
        ${d.rel ? `<div class="row"><span>믿음</span><b>${d.rel.icon} ${esc(d.rel.name)}${d.rel.dev != null ? ` · 신앙심 ${d.rel.dev}` : ''}</b></div>` : ''}
      </div>
      <div class="ma-acts"><button class="btn primary" data-ann="${a.id}">자세히 보기 · 따라가기</button><button class="btn" data-act="tree" data-id="${a.id}">🌳 가계도</button></div></div>`;
    return h;
  }

  annRow(a) {
    const st = this.state;
    const ps = st.pos.get(a.id);
    const age = st.ageOf(a);
    const emoji = a.al ? (this.meta.acts[ps?.act]?.emoji || (ps?.travel ? '🧭' : '')) : '🕯️';
    const color = st.playerColor(a.o);
    return `<div class="ann-row ${a.id === this.selected ? 'on' : ''} ${a.al ? '' : 'dead'}" data-ann="${a.id}">
      ${avatarHTML({ ...a, age }, color)}
      <div style="min-width:0"><div class="nm">${esc(a.n)} <small>${a.g === 'M' ? '♂' : '♀'} ${age}세</small>${a.ld ? `<span class="badge">${esc(a.ld)}</span>` : ''}</div>
      <div class="job">${a.al ? esc(a.sc ? '🎒 ' + a.sc : a.j || (age < 4 ? '아기' : age < 19 ? '집에서 지냄' : '무직')) : '세상을 떠남'}${a.gen > 1 ? ` · ${a.gen}세대` : ''}</div></div>
      <div class="act" title="${esc(this.meta.acts[ps?.act]?.label || '')}">${emoji}</div>
    </div>`;
  }

  renderLeft(force, keepFocus) {
    const now = performance.now();
    if (!force && now - (this.lastLeft || 0) < 1000) return;
    this.lastLeft = now;
    const st = this.state;
    const L = this.left;
    const sc = L.scrollTop;
    let html = '';
    if (this.tab === 'mine') {
      if (!this.me) html = '<p class="empty">로그인하거나 새로 시작하면 내 앤이 생겨요.</p>';
      else {
        // 한 계정에 앤은 한 명 — 그 앤의 지금 모습을 자세히
        const mine = [...st.anns.values()].filter(a => a.o === this.me.id).sort((a, b) => (b.al - a.al) || (b.b - a.b));
        const main = mine.find(a => a.al);
        if (main) {
          this.mainId = main.id;
          this.pollMain(main.id);
          html = this.mineHTML(main, this.mainDetail?.id === main.id ? this.mainDetail : null);
        } else {
          this.mainId = null;
          this.pollPlay();
          html = mine.length
            ? `<div class="my-gone"><div class="em">🕯️</div><b>내 앤이 세상을 떠났어요</b><p class="sub">아이나 손주가 있으면 대를 이을 수 있고, 새로 태어날 수도 있어요.</p><div class="row-btns">${this.play?.joy?.lives ? '<button class="btn" data-joy="life">📜 인생 결산 보기</button>' : ''}<button class="btn primary" data-act="deploy-more">이야기 이어 가기</button></div></div>${joyCardHTML(this.play?.joy, false)}<div class="sec">지난 앤</div>${mine.map(a => this.annRow(a)).join('')}`
            : '<p class="empty">아직 투입한 앤이 없습니다.</p>';
        }
      }
    } else if (this.tab === 'all') {
      const f = this.filter.toLowerCase();
      const list = [...st.anns.values()].filter(a => a.al && (!f || a.n.toLowerCase().includes(f) || (a.j || '').toLowerCase().includes(f) || (st.players.get(a.o)?.name || '').toLowerCase().includes(f)))
        .sort((a, b) => (b.ld ? 1 : 0) - (a.ld ? 1 : 0) || a.b - b.b).slice(0, 250);
      const listHtml = list.map(a => this.annRow(a)).join('') || '<p class="empty">아무도 없습니다.</p>';
      const box = L.querySelector('#ann-list');
      if (box && (keepFocus || document.activeElement?.id === 'ann-search')) { box.innerHTML = listHtml; return; }
      const ps = [...st.players.values()].filter(p => (p.alive ?? p.anns) > 0).sort((a, b) => (b.id === this.me?.id) - (a.id === this.me?.id)), more = ps.length - 6;   // 많아지면 목록이 밀리니 몇 사람만
      const players = ps.slice(0, 6).map(p => `<span class="chip"><span class="dot" style="background:${p.color}"></span>${esc(p.name)} · ${esc(st.countries.get(p.country)?.nation?.name || st.countries.get(p.country)?.land || st.countries.get(p.country)?.name || '')} · ${p.alive ?? p.anns}명</span>`).join(' ') + (more > 0 ? ` <span class="chip">플레이어 ${more}명 더</span>` : '');
      html = `<input id="ann-search" class="search" placeholder="이름 · 직업 · 플레이어로 찾기" value="${esc(this.filter)}">
        <div class="tags" style="margin:0 0 10px">${players}</div><div id="ann-list">${listHtml}</div>`;
    } else if (this.tab === 'nations') {
      const cs = [...st.countries.values()].sort((a, b) => b.pop - a.pop);
      html = (cs.some(c => c.nation) ? '<button class="realm-open" data-act="realm"><span class="ji">🌍</span><span><b>세계 문명 지도</b><small>요충지와 나라 순위 보기</small></span></button>' : '') + cs.map(c => this.landHTML(c)).join('') || '<p class="empty">아직 사람이 사는 땅이 없습니다.</p>';
    } else if (this.tab === 'biz') {
      const cos = [...st.companies.values()].sort((a, b) => b.emp - a.emp);
      html = cos.map(co => {
        const ceo = co.ceo && st.anns.get(co.ceo);
        const s = st.settlements.get(co.sid);
        return `<div class="card"><h3>${co.pub ? '🏛️' : '🏢'} ${esc(co.name)} <span class="chip">${esc(co.indName)}</span></h3>
          <div class="row"><span>${co.pub ? '공공기관' : '대표'}</span><b>${ceo ? `<span class="linklike" data-ann="${ceo.id}">${esc(ceo.n)}</span>` : co.pub ? (st.countries.get(co.country)?.name || '') : '-'}</b></div>
          <div class="row"><span>직원 · 자금</span><b>${co.emp}명${co.cap ? ` (정원 ${co.cap})` : ''} · ${co.pub ? '국고' : this.fmtMoney(co.money, st.countries.get(co.country)?.era)}</b></div>${co.pay ? `<div class="row"><span>평균 연봉</span><b>${this.fmtMoney(co.pay, st.countries.get(co.country)?.era)}</b></div>` : ''}${co.roles && Object.keys(co.roles).length > 1 ? `<div class="sub small" style="margin:2px 0 4px">${Object.entries(co.roles).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${esc(this.meta.jobs[k]?.name || k)} ${n}`).join(' · ')}</div>` : ''}${co.sites ? `<div class="row"><span>공사 현장</span><b>${co.sites}곳</b></div>` : ''}
          <div class="row"><span>위치 · 설립</span><b>${s ? `<span class="linklike" data-town="${s.id}">${esc(s.name)}</span>` : ''} · ${fmtDate(co.founded)}</b></div></div>`;
      }).join('') || '<p class="empty">아직 회사가 없습니다. 원시·농경 시대엔 마을 사람들이 함께 농사짓고 집을 지어요. 나라가 서고 고대 문명이 열리면 야망 있는 앤들이 회사를 세웁니다.</p>';
    } else if (this.tab === 'jobs') {
      html = this.jobsHTML();
    } else if (this.tab === 'news') {
      const nf = this.newsFilter;
      let items = [];
      const FUN = new Set(['funny', 'drama', 'best']);
      if (nf !== 'chat') for (const e of st.events) {
        const mine = this.me && e.anns?.some(id => st.anns.get(id)?.o === this.me.id);
        if (nf === 'mine' && !mine) continue;
        if (nf === 'fun' && !FUN.has(e.kind)) continue;
        items.push({ t: e.t, html: `<div class="feed-item imp${e.imp} ${mine ? 'mine' : ''} kind-${e.kind || ''}" ${e.anns?.[0] ? `data-ann="${e.anns[0]}"` : ''}><time>${fmtDateTime(e.t)}</time>${esc(e.text)}</div>` });
      }
      if (nf === 'chat' || nf === 'all') for (const c of st.chat) {
        items.push({ t: c.t, html: `<div class="feed-item chat"><time>${fmtDateTime(c.t)} · 💬</time>${esc(c.line)}</div>` });
      }
      items.sort((a, b) => b.t - a.t);
      this.pollBets();
      html = (nf !== 'chat' ? betsHTML(this.bets, { now: st.now(), scale: st.scale, canPick: !!this.me }) : '') +
        `<div class="inner-tabs">${[['all', '전체'], ['fun', '웃음·드라마'], ['mine', '내 앤'], ['chat', '대화']].map(([k, n]) => `<button data-nf="${k}" class="${nf === k ? 'on' : ''}">${n}</button>`).join('')}</div>` +
        (items.slice(0, 150).map(i => i.html).join('') || `<p class="empty">${nf === 'fun' ? '아직 웃긴 일이 없어요. 곧 생길 거예요.' : '아직 소식이 없습니다.'}</p>`);
    }
    if (html === this.lastLeftHtml && !keepFocus) return;
    this.lastLeftHtml = html;
    L.innerHTML = html;
    L.scrollTop = sc;
    if (keepFocus) { const s = L.querySelector('#ann-search, #job-search'); if (s) { s.focus(); s.setSelectionRange(s.value.length, s.value.length); } }
  }

  /** 그 시대의 돈으로: 조개 · 곡식(섬·되) · 전(관) · 냥(전·푼) · 원 */
  fmtMoney(units, era) {
    const M = this.meta.money?.[Math.max(0, Math.min(7, era ?? 6))];
    if (!M) return Math.round(units).toLocaleString();
    const v = units * M.perUnit, sign = v < 0 ? '-' : '', x = Math.abs(v);
    if (M.cur === '조개') return `${sign}조개 ${x < 10 ? Math.round(x * 10) / 10 : Math.round(x).toLocaleString()}개`;
    if (M.cur === '곡식') { const seom = Math.floor(x / 100), doe = Math.round(x % 100); return `${sign}${seom ? `${seom.toLocaleString()}섬 ` : ''}${doe || !seom ? `${doe}되` : ''}`.trim(); }
    if (M.cur === '전') { const gwan = Math.floor(x / 1000), j = Math.round(x % 1000); return `${sign}${gwan ? `${gwan.toLocaleString()}관 ` : ''}${j || !gwan ? `${j}전` : ''}`.trim(); }
    if (M.cur === '냥') { if (x < 0.1) return `${sign}${Math.round(x * 100)}푼`; const n = Math.floor(x), j = Math.round((x - n) * 10); return `${sign}${n ? `${n.toLocaleString()}냥` : ''}${j ? ` ${j}전` : ''}`.trim(); }
    if (x >= 1e4) return sign + fmtMan(x / 1e4).replace(/^-/, '');
    return `${sign}${(Math.round(x / 10) * 10).toLocaleString()}원`;
  }
  /** 오늘날(2026년) 가치로 환산 — 옛 시대 돈이 얼마쯤인지 감 잡기 */
  todayWorth(units, era) { const M = this.meta.money?.[era]; return M && era < 6 ? ` <span class="sub small" style="margin:0">(오늘 돈 약 ${fmtMan(units * M.to2026)})</span>` : ''; }

  /** 공유 카드: 앤의 일생, 또는 연대기의 한 순간 */
  shareAnn(li = null) {
    const d = this.detail;
    if (!d || !this.serverId) return;
    const st = this.state, c = st.countries.get(d.c), meta = st.anns.get(d.id) || {};
    const ev = li != null ? d.life[li] : null;
    const notable = d.life.filter(l => NOTABLE.has(l.icon) && l !== ev).slice(-5).reverse().map(l => `${l.text} (${l.t < 0 ? `${Math.floor((l.t - d.born) / MIN_LIFE)}살 때` : fmtDate(l.t).replace(/ \d+일$/, '')})`);
    const polity = this.polityName(c, d.s);
    const now = d.al ? `지금: ${d.job ? d.job.title : d.school ? d.school.name : d.age < 4 ? '아기' : d.age < 13 ? '아이' : d.age < 19 ? '자기 길을 찾는 청소년' : '일을 찾는 중'}${d.ld ? ` · ${d.ld}` : ''}` : '세상을 떠났다';
    const owner = st.players.get(d.o);
    shareCard({
      ann: { ...meta, age: d.age }, color: owner?.color || '#58b4ff', icon: ev?.icon || '🌍',
      title: ev ? ev.text : `${d.n}의 이야기`, sub: `${d.age}세 · ${polity}${owner ? ` · ${owner.name}의 앤` : ''}`,
      lines: ev ? [`${fmtDate(ev.t)}`, ...notable.slice(0, 3), now] : [...notable.slice(0, 4), now],
      foot: `${this.serverName || ''} · ${fmtDate(st.clock)}`, url: annLink(this.serverId, d.id),
    }, { modal: this.modal, toast: m => this.toast(m) });
  }

  /** 그 정착지가 속한 나라 이름 — 나라가 서기 전엔 부족 이름, 부족도 없으면 땅 이름 */
  polityName(c, sid) {
    if (!c) return '';
    if (c.nation) return c.nation.name;
    const s = sid != null && this.state.settlements.get(sid);
    const t = s && (c.tribes || []).find(t => t.id === s.tribe);
    return t ? `${t.name} 부족` : (c.land || c.name);
  }
  /** 나라 탭: 땅 하나 — 부족 시대면 부족들과 그 사이, 나라가 섰으면 나라 */
  landHTML(c) {
    const st = this.state;
    const prog = c.nextTech ? (c.tech - c.curTech) / (c.nextTech - c.curTech) * 100 : 100;
    const towns = [...st.settlements.values()].filter(s => s.country === c.code).sort((a, b) => b.pop - a.pop);
    const live = (c.tribes || []).filter(t => !t.gone), gone = (c.tribes || []).filter(t => t.gone);
    const byId = Object.fromEntries((c.tribes || []).map(t => [t.id, t]));
    const relName = v => v >= 50 ? ['🤝', '형제 같은 사이'] : v >= 20 ? ['🙂', '사이좋음'] : v > -20 ? ['😐', '그저 그럼'] : v > -50 ? ['😠', '사이 나쁨'] : ['⚔️', '원수'];
    const tribeRow = t => {
      const rels = Object.entries(t.rel || {}).map(([k, v]) => { const o = byId[k]; if (!o) return ''; const [e, n] = relName(v); return `<span title="${esc(n)} (${v})">${e} ${esc(o.name)}</span>`; }).join('');
      return `<div class="tribe-row"><div class="tr-head"><i class="tdot" style="background:${t.color}"></i><b>${esc(t.name)} 부족</b><span class="sub small">${t.pop}명 · 마을 ${t.sids.length}곳${t.wins || t.losses ? ` · 싸움 ${t.wins}승 ${t.losses}패` : ''}</span></div>
        <div class="row"><span>족장</span><b>${t.chief ? `<span class="linklike" data-ann="${t.chief.id}">${esc(t.chief.name)}</span> <span class="sub small">슬기 ${t.chief.wits}</span>` : '없음'}</b></div>
        ${t.known.length ? `<div class="sub small" style="margin:2px 0">아는 것 ${t.known.length}가지: ${t.known.map(esc).join(' · ')}</div>` : '<div class="sub small" style="margin:2px 0">아직 불도 돌도끼도 모른다</div>'}
        ${rels ? `<div class="tags">${rels}</div>` : ''}</div>`;
    };
    const head = c.nation
      ? `<h3>🏯 ${esc(c.nation.name)} <span class="chip">${esc(c.eraName)}</span></h3><div class="sub small" style="margin:-4px 0 6px">${esc(c.land || '')} · 지금의 ${esc(c.modern || '')} 자리 · ${esc(c.nation.founderName || '')}이(가) ${fmtDate(c.nation.founded)}에 세움</div>`
      : `<h3>🏕️ ${esc(c.land || c.name)} <span class="chip">${esc(c.eraName)}</span></h3><div class="sub small" style="margin:-4px 0 6px">지금의 ${esc(c.modern || '')} 자리 · 아직 나라가 없다 — 부족 ${live.length}개가 흩어져 산다</div>`;
    const wars = (c.wars || []).map(w => `<div class="mem neg">⚔️ ${esc(w.name)} — ${w.battles}번 싸움, ${w.score > 0 ? '우세' : w.score < 0 ? '열세' : '팽팽'}</div>`).join('');
    const neighbors = Object.entries(c.drel || {}).map(([k, v]) => { const o = st.countries.get(k); if (!o?.nation) return ''; const [e, n] = relName(v); return `<span title="${esc(n)}">${e} ${esc(o.nation.name)}</span>`; }).join('');
    return `<div class="card">${head}
      ${c.nation ? '' : `<div class="sub small" style="margin:0 0 6px">부족들이 하나로 뭉치면 그 족장이 나라를 세우고 이름을 짓는다.${c.waitNation ? ' <b>앎은 고대 문명의 문턱에 이르렀다 — 나라가 서야 넘어갈 수 있다.</b>' : ''}</div>`}
      ${c.civ ? `<div class="row"><span>문명 지수</span><b>${c.civ.v}점 · ${c.civ.lv + 1}단계 ${LEVELS[c.civ.lv]} · 세계 ${c.civ.rank}위</b></div>` : ''}
      <div class="row"><span>기술 → 다음 시대</span><b>${Math.round(prog)}%</b></div>${bar(prog, 'linear-gradient(90deg,#58b4ff,#7ef0c8)')}
      ${c.nation ? `<div class="row"><span>지도자</span><b>${c.leader ? `<span class="linklike" data-ann="${c.leader.id}">${esc(c.leader.title)} ${esc(c.leader.name)}</span>` : '없음'}</b></div>` : ''}
      <div class="row"><span>인구</span><b>${c.pop}명</b></div>
      ${c.nation && c.era >= 2 ? `<div class="row"><span>국고 · 세율</span><b>${this.fmtMoney(c.treasury, c.era)} · ${c.tax}%</b></div>` : ''}
      <div class="row"><span>정착지</span><b>${towns.map(s => `<span class="linklike" data-town="${s.id}">${esc(s.name)}</span>(${esc(s.levelName)})`).join(', ')}</b></div>
      ${wars ? `<div class="sec">전쟁</div>${wars}` : ''}
      ${neighbors ? `<div class="sec">이웃 나라</div><div class="tags">${neighbors}</div>` : ''}
      ${!c.nation && live.length ? `<div class="sec">부족들</div>${live.map(tribeRow).join('')}` : ''}
      ${gone.length ? `<div class="sub small" style="margin:6px 2px">${gone.map(t => `${esc(t.name)} 부족 — ${t.goneHow === '굴복' ? `${esc(byId[t.goneTo]?.name || '')} 부족에 굴복` : t.goneHow === '연합' ? `${esc(byId[t.goneTo]?.name || '')} 부족과 합침` : '흩어짐'}`).join(' · ')}</div>` : ''}
      ${c.discoveries.length ? `<div class="tags">${c.discoveries.map(d => `<span>💡${esc(d)}</span>`).join('')}</div>` : ''}
      ${this.faithHTML(c)}
      ${this.mediaHTML(c)}
      ${c.history.length ? `<div class="sec">${c.nation ? '나라의 연대기' : '땅의 연대기'}</div>${c.history.slice(-14).reverse().map(h => `<div class="life"><span>${h.icon || '•'}</span><div>${esc(h.text)}<time>${fmtDate(h.t)}</time></div></div>`).join('')}` : ''}
    </div>`;
  }

  /** 이 화면에서 기준으로 삼을 시대: 내 나라, 없으면 가장 앞선 나라 */
  viewEra() {
    const st = this.state;
    const mine = this.me && st.countries.get(this.me.country);
    if (mine) return mine.era;
    let e = 0; for (const c of st.countries.values()) e = Math.max(e, c.era);
    return e;
  }
  eraF(era) { const E = this.meta.eras; return (E[era]?.wage || E[6].wage) / E[6].wage; }

  /** 직업 사전: 지금 시대의 직업과 그 시대 돈으로 본 연봉, 월 실수령, 학력, 일하는 곳 */
  jobsHTML() {
    const st = this.state, M = this.meta, era = this.viewEra(), MON = M.money?.[era];
    const table = M.payTable?.[era] || {};
    const where = {};
    for (const [k, ind] of Object.entries(M.industries)) for (const j of ind.jobs) (where[j] ||= []).push(ind.name);
    for (const [k, p] of Object.entries(M.publicOrgs)) for (const j of p.jobs) (where[j] ||= []).push(p.name);
    const count = {};
    for (const a of st.anns.values()) if (a.al && a.jk) count[a.jk] = (count[a.jk] || 0) + 1;
    const f = (this.jobFilter || '').trim();
    const showAll = !!this.jobAll;
    const cats = {};
    for (const [k, j] of Object.entries(M.jobs)) {
      if (f && !j.name.includes(f) && !(j.cat || '').includes(f)) continue;
      const future = j.era > era, gone = j.maxEra != null && era > j.maxEra;
      if (!showAll && (future || gone) && !f) continue;
      (cats[j.cat || '기타'] ||= []).push([k, j, future, gone]);
    }
    const order = ['의료·보건', '법률·금융·사무', 'IT·연구', '공공·안전', '교육·돌봄', '건설', '제조·생산', '운송', '판매·서비스', '방송·문화·예술', '스포츠', '농림어업', '종교', '기타'];
    const EDU = ['', '기초 교육', '중졸', '고졸', '대졸'];
    const net = annual => {
      const monthly = annual / 12;
      if (era < 5) return monthly * 0.9;
      return monthly * (1 - (MON?.ins || 0) - taxRate(annual * (MON?.to2026 || 0)));
    };
    const sections = order.filter(c => cats[c]).map(c => {
      const rows = cats[c].sort((x, y) => (table[y[0]] || 0) - (table[x[0]] || 0)).map(([k, j, future, gone]) => {
        const annual = table[k] || 0;
        return `<div class="job-row ${future || gone ? 'dim' : ''}"><div><b>${esc(j.name)}</b>${count[k] ? ` <span class="chip">${count[k]}명</span>` : ''}
          <div class="sub small" style="margin:0">${j.self ? '자영업' : esc((where[k] || []).slice(0, 3).join(' · '))}${j.edu ? ` · ${EDU[j.edu]} 이상` : ''}${future ? ` · ${esc(M.eras[j.era].name)}부터` : gone ? ' · 지금은 사라짐' : ''}</div></div>
          <div class="pay"><b>${this.fmtMoney(annual, era)}</b><small>한 달 손에 쥐는 돈 ${this.fmtMoney(net(annual), era)}</small></div></div>`;
      }).join('');
      return `<div class="sec">${esc(c)}</div>${rows}`;
    }).join('');
    return `<input id="job-search" class="search" placeholder="직업·분야로 찾기 (예: 의사, 건설)" value="${esc(f)}">
      <div class="inner-tabs" style="margin:6px 0"><button data-jall="0" class="${showAll ? '' : 'on'}">지금 시대 직업</button><button data-jall="1" class="${showAll ? 'on' : ''}">모든 시대</button></div>
      <p class="sub small" style="margin:6px 4px 8px"><b>${esc(M.eras[era].name)}</b> · ${esc(MON?.note || '')}<br>연봉은 그 시대의 보통 수준(세전, 신입·보통 숙련)이고, 시대마다 대우받는 일이 다르다. ${era >= 5 ? `손에 쥐는 돈은 4대보험(${Math.round((MON?.ins || 0) * 1000) / 10}%)과 소득세를 뺀 값.` : '근대 전에는 나라가 정한 세금만 빠진다.'} 실제 앤의 월급은 숙련·직급·회사 형편에 따라 달라진다.</p>
      ${sections || '<p class="empty">찾는 직업이 없습니다.</p>'}`;
  }

  /** 앤의 돈: 연봉, 재산, 이번 달·지난달 가계부 — 그 시대의 돈으로 */
  moneyHTML(d) {
    const fin = d.fin;
    if (!fin) return '<p class="sub">돈 정보가 없습니다.</p>';
    const era = fin.era, MON = this.meta.money?.[era];
    const money = (u, e = era) => this.fmtMoney(u, e);
    let h = '';
    if (d.job) {
      const listed = this.meta.payTable?.[era]?.[d.job.id] || 0;
      const monthly = fin.salary / 12;
      const net = era >= 5 ? monthly * (1 - (MON?.ins || 0) - taxRate(fin.salary * (MON?.to2026 || 0))) : monthly * 0.9;
      h += `<div class="sec">일과 연봉</div><div class="card">
        <div class="row"><span>직업</span><b>${esc(d.job.title)}</b></div>
        <div class="row"><span>지금 연봉 (세전)</span><b>${money(fin.salary)}</b></div>
        <div class="row"><span>한 달 (세전 → 손에 쥐는 돈)</span><b>${money(monthly)} → 약 ${money(net)}</b></div>
        ${listed ? `<div class="row"><span>이 시대 이 직업 보통 연봉</span><b>${money(listed)}</b></div>` : ''}
        ${era < 6 ? `<p class="sub small" style="margin:4px 0 0">오늘 돈으로 치면 연봉 약 ${fmtMan(fin.salary * (MON?.to2026 || 0))}.</p>` : ''}
        <p class="sub small" style="margin:4px 0 0">${era >= 5 ? `4대보험(${Math.round((MON?.ins || 0) * 1000) / 10}%)과 소득세가 빠집니다.` : '나라가 정한 세금이 빠집니다.'} 숙련·직급이 오르면 월급도 오릅니다.</p></div>`;
    }
    h += `<div class="sec">재산</div><div class="card">
      <div class="row"><span>${era <= 1 ? '모아 둔 것' : '현금·예금'}</span><b>${money(fin.cash)}</b></div>
      <div class="row"><span>집</span><b>${esc(fin.housing)}${d.home ? ` · ${esc(d.home.name)}` : ''}</b></div>
      ${fin.car ? '<div class="row"><span>자동차</span><b>🚗 있음</b></div>' : ''}</div>`;
    const ledger = (l, title, open) => {
      if (!l) return '';
      const e = l.era ?? era;
      const rows = (o, sign, cls) => Object.entries(o).map(([k, v]) => `<div class="ledger-row ${cls}"><span>${esc(k)}</span><b>${sign}${money(v, e)}</b></div>`).join('');
      const tin = Object.values(l.inc).reduce((t, v) => t + v, 0), tded = Object.values(l.ded).reduce((t, v) => t + v, 0), texp = Object.values(l.exp).reduce((t, v) => t + v, 0);
      return `<details class="ledger" ${open ? 'open' : ''}><summary>${title} — ${l.y}년 ${l.m}월 <b class="${l.net >= 0 ? 'pos' : 'neg'}">${l.net >= 0 ? '남은 돈 +' : '모자람 '}${money(Math.abs(l.net), e)}</b></summary>
        <div class="ledger-group">수입 <b>${money(tin, e)}</b></div>${rows(l.inc, '+', 'pos') || '<div class="sub small">수입 없음</div>'}
        ${tded ? `<div class="ledger-group">공제 <b>${money(tded, e)}</b></div>${rows(l.ded, '−', 'neg')}` : ''}
        <div class="ledger-group">지출 <b>${money(texp, e)}</b></div>${rows(l.exp, '−', 'neg') || '<div class="sub small">지출 없음</div>'}</details>`;
    };
    const books = ledger(fin.led, '이번 달', true) + ledger(fin.prev, '지난달', !fin.led);
    h += `<div class="sec">가계부</div>` + (books || '<p class="sub">아직 기록이 없습니다.</p>');
    h += `<p class="sub small">${esc(MON?.note || '')}${d.age < 19 ? ' 아이의 먹을거리·학비는 부모가 냅니다.' : ''}</p>`;
    return h;
  }

  /** 나라의 방송·연예: 인기 프로그램과 시청률, 음원 차트, 상영 중인 영화, 스타, 시상식·종영 기록 */
  /** 나라의 종교 분포 (띠 그래프 + 이름) */
  faithHTML(c) {
    const f = c.faiths;
    if (!f?.length) return '';
    const COL = ['#7ab8ff', '#ffc078', '#b197fc', '#8ce99a', '#ff8fab', '#a0aec0'];
    return `<div class="sec">종교</div><div class="faith-bar">${f.map((x, i) => `<i style="width:${x.pct}%;background:${x.n === '무교' ? '#5c6672' : COL[i % COL.length]}" title="${esc(x.n)} ${x.pct}%"></i>`).join('')}</div>
      <div class="tags" style="margin-top:6px">${f.map(x => `<span>${x.icon} ${esc(x.n)} ${x.pct}%</span>`).join('')}</div>`;
  }

  mediaHTML(c) {
    const m = c.media;
    if (!m) return '';
    let h = `<div class="sec">방송·연예</div>`;
    if (m.progs.length) h += m.progs.map(p => `<div class="row"><span>〈${esc(p.t)}〉 <small class="sub" style="margin:0">${esc(p.k)} · ${esc(p.co)}${p.cast.length ? ' · ' + esc(p.cast.join(', ')) : ''}</small></span><b>${p.r}%</b></div>`).join('');
    else h += `<p class="sub small">아직 방송국이 없다. 도시가 커지면 ${c.era >= 5 ? 'TV' : '라디오'} 방송국이 생긴다.</p>`;
    if (m.chart.length) h += `<div class="sub small" style="margin:8px 0 2px">🎵 음원 차트</div>` + m.chart.map((x, i) => `<div class="row"><span>${i + 1}. '${esc(x.t)}'</span><b>${esc(x.by)}</b></div>`).join('');
    if (m.films.length) h += `<div class="sub small" style="margin:8px 0 2px">🎞️ 상영 중</div>` + m.films.map(f => `<div class="row"><span>〈${esc(f.t)}〉 <small class="sub" style="margin:0">${f.fo ? '외국 영화' : esc(f.cast.join(', '))}</small></span><b>관객 ${f.aud}</b></div>`).join('');
    if (m.stars.length) h += `<div class="sub small" style="margin:8px 0 2px">⭐ 스타</div><div class="tags">${m.stars.map(x => `<span class="linklike" data-ann="${x.id}">${esc(x.n)} · ${esc(x.k)} · 팬 ${x.fans}</span>`).join('')}</div>`;
    if (m.hist.length) h += m.hist.slice(0, 5).map(x => `<div class="life"><span>${x.k === 'award' ? '🏆' : x.k === 'film' ? '🎞️' : '🎬'}</span><div>${x.k === 'award' ? `${esc(x.n)} — ${esc(x.who)}${x.why ? ` <small class="sub" style="margin:0">${esc(x.why)}</small>` : ''}` : x.k === 'film' ? `〈${esc(x.t)}〉 관객 ${x.aud}명` : `〈${esc(x.t)}〉 종영 · 최고 ${x.peak}%`}<time>${x.y}년</time></div></div>`).join('');
    return h;
  }

  /** 식생활: 입맛·좋아하는 음식·그리운 맛·식단·체형·커피·술 */
  foodHTML(d) {
    const f = d.food;
    if (!f || d.age < 2) return '';
    const chips = (xs, cls = '') => xs.length ? xs.map(x => `<span class="chip ${cls}">${esc(x)}</span>`).join(' ') : '<span class="sub small" style="margin:0">아직 없음</span>';
    let h = `<div class="sec">식생활</div>`;
    h += `<div class="card" style="margin:6px 0"><div class="row"><span>입맛</span><b>${esc(f.cuisine)}${f.hateFl ? ` · ${esc(f.hateFl)}은 질색` : ''}</b></div><div class="row"><span>요리 솜씨</span><b>${f.cooking}</b></div></div>`;
    h += `<div class="stat"><span>매운맛</span>${bar(f.spicy, '#ff6b6b')}<b>${f.spicy}</b></div>`;
    h += `<div class="stat"><span>단맛</span>${bar(f.sweet, '#f783ac')}<b>${f.sweet}</b></div>`;
    h += `<div class="stat"><span>새 음식</span>${bar(f.adv, '#ffd43b')}<b>${f.adv}</b></div>`;
    h += `<div class="food-row"><span class="sub small" style="margin:0">좋아하는 음식</span><div>${chips(f.fav)}</div></div>`;
    if (f.hate.length) h += `<div class="food-row"><span class="sub small" style="margin:0">싫어하는 음식</span><div>${chips(f.hate, 'neg')}</div></div>`;
    if (f.comfort) h += `<div class="food-row"><span class="sub small" style="margin:0">그리운 맛</span><div>🏠 ${f.comfort.by ? esc(f.comfort.by) + '가 해 주던 ' : '어릴 때 먹던 '}<b>${esc(f.comfort.n)}</b></div></div>`;
    if (f.recent.length) h += `<div class="food-row"><span class="sub small" style="margin:0">요즘 먹은 것</span><div class="sub small" style="margin:0">${esc(f.recent.join(' · '))}</div></div>`;
    if (f.tried.length) h += `<div class="food-row"><span class="sub small" style="margin:0">먹어 본 나라 음식</span><div class="sub small" style="margin:0">${esc(f.tried.join(' · '))}</div></div>`;
    h += `<div class="stat"><span>식단 균형</span>${bar(f.bal, '#69db7c')}<b>${f.bal}</b></div>`;
    h += `<div class="stat"><span>군것질·가공</span>${bar(f.junk, '#ffa94d')}<b>${f.junk}</b></div>`;
    if (d.age >= 16) {
      h += `<div class="card" style="margin:8px 0"><div class="row"><span>체형</span><b>${esc(f.body)} <span class="sub small" style="margin:0">(BMI ${f.bmi})</span></b></div>`;
      h += `<div class="row"><span>커피·차</span><b>${f.coffee >= 65 ? '없으면 못 산다' : f.coffee >= 35 ? '하루 한두 잔' : '거의 안 마신다'}${f.caf ? ' ☕' : ''}</b></div>`;
      if (d.age >= 19) h += `<div class="row"><span>술</span><b>${f.drink >= 65 ? '애주가' : f.drink >= 35 ? '가끔 한잔' : '거의 안 마신다'}${f.hang ? ' · 🥴 숙취' : ''}</b></div>`;
      h += `</div>`;
    }
    h += `<p class="sub small">든든히 먹으면 일이 잘 되고, 굶거나 졸리면 능률이 떨어진다. 골고루 먹으면 건강해지고, 군것질만 하면 몸이 축난다.</p>`;
    return h;
  }

  renderAnn() {
    const d = this.detail;
    if (!d) return;
    const st = this.state;
    const panelBody = this.right.querySelector('.ap-body');
    const scroll = panelBody ? panelBody.scrollTop : 0;
    const color = d.owner?.color || st.playerColor(d.o);
    const now = st.now();
    const act = d.act;
    const nd = d.nd || {};
    const follow = !!this.w3d.rig.follow;
    const tab = this.innerTab;
    let body = '';
    if (tab === 'mind') {
      if (d.voice) body += `<div class="voice"><div class="row"><span>🗣️ 마음속 목소리를 믿는 정도</span><b>${d.voice.heed}%</b></div>${bar(d.voice.heed, '#b197fc')}<div class="sub small" style="margin:4px 0 0">${d.voice.ask ? '💭 지금 당신에게 물어보고 있다 — 오른쪽 위 질문 카드를 보세요.' : d.voice.heed >= 70 ? '당신의 조언을 잘 따르는 편이다.' : d.voice.heed >= 45 ? '조언을 듣지만 결국 자기 마음대로 할 때도 있다.' : '고집이 세다. 조언보다 자기 마음을 믿는다.'}</div></div>`;
      body += `<div class="sec">속마음</div>` + (d.th.length ? d.th.slice(0, 12).map(t => `<div class="thought">${esc(t.text)}<time>${ago(now, t.t)}</time></div>`).join('') : '<p class="sub">아직 아무 생각도 들려오지 않는다.</p>');
      if (d.why?.length && d.al) {
        body += `<div class="sec">마지막 고민 — 왜 이 행동을 골랐을까</div>` + d.why.map((w, i) => `<div class="why ${i === 0 ? 'top' : ''}"><span>${this.meta.acts[w.a]?.emoji || '•'}</span><div><b>${esc(this.meta.acts[w.a]?.label || w.a)}${w.k && w.k !== 'chat' ? ` (${{ date: '데이트', confess: '고백', propose: '청혼', comfort: '위로', family: '가족' }[w.k] || w.k})` : ''}</b><div class="rs">${esc(w.r.join(' · ') || '그냥')}</div></div><span class="sc">${w.s}</span></div>`).join('') + `<p class="sub small">점수가 높을수록 끌렸던 선택. 성격에 따라 매번 조금씩 흔들린다 — 1위가 늘 이기지는 않는다.</p>`;
      }
    } else if (tab === 'self') {
      body += `<div class="sec">성격</div>` + Object.entries(d.tr).map(([k, v]) => `<div class="stat"><span>${d.traitNames[k]}</span>${bar(v, '#9775fa')}<b>${v}</b></div>`).join('');
      body += `<div class="sec">능력</div>` + Object.entries(d.ab).map(([k, v]) => `<div class="stat"><span>${d.abilityNames[k]}</span>${bar(v, '#ff922b')}<b>${v}</b></div>`).join('');
      body += `<div class="stat"><span>야망</span>${bar(d.amb, '#ffd43b')}<b>${d.amb}</b></div>`;
      body += `<div class="sec">기술 (경험으로 자란다)</div>` + Object.entries(d.sk).sort((a, b) => b[1] - a[1]).map(([k, v]) => `<div class="stat"><span>${d.skillNames[k]}</span>${bar(v, '#69db7c')}<b>${Math.round(v)}</b></div>`).join('');
      if (d.star) body += `<div class="sec">연예 활동</div><div class="card" style="margin:6px 0"><div class="row"><span>⭐ ${esc(d.star.k)}</span><b>팬 ${d.star.fans}명 · 명성 ${d.fame}</b></div>
        ${d.star.works.map(w => `<div class="row"><span>${{ drama: '🎬', variety: '😂', music: '🎤', radio: '📻', news: '📺', docu: '🌍', song: '🎵', film: '🎞️' }[w.k] || '•'} ${w.k === 'song' ? `'${esc(w.t)}'` : `〈${esc(w.t)}〉`}</span><b class="sub small" style="margin:0">${fmtDate(w.at).replace(/ \d+월 \d+일$/, '')}</b></div>`).join('')}
        ${d.star.awards.map(x => `<div class="row"><span>🏆 ${esc(x.n)}${x.w ? ` <small class="sub" style="margin:0">${esc(x.w)}</small>` : ''}</span><b>${x.y}년</b></div>`).join('')}</div>`;
      if (d.fan) body += `<div class="row" style="margin:6px 0"><span>좋아하는 스타</span><b><span class="linklike" data-ann="${d.fan.id}">${esc(d.fan.n)}</span>${d.fan.alive ? '' : ' (故)'}</b></div>`;
      body += this.foodHTML(d);
      body += `<div class="sec">상태</div>
        <div class="stat"><span>건강</span>${bar(d.health, '#69db7c')}<b>${d.health}</b></div>
        ${d.ill?.chronic?.length ? `<div class="food-row"><span class="sub small" style="margin:0">앓는 병</span><div>${d.ill.chronic.map(c => `<span class="chip ${c.ctl ? '' : 'neg'}">${c.icon} ${esc(c.n)}${c.ctl ? ' · 약 먹는 중' : ''}</span>`).join(' ')}</div></div>` : ''}
        <div class="stat"><span>자신감</span>${bar(d.conf, '#58b4ff')}<b>${d.conf}</b></div>
        <div class="stat"><span>교육</span>${bar(d.edu, '#74c0fc')}<b>${d.edu}</b></div>
        <div class="stat"><span>평판</span>${bar(50 + d.rep / 2, '#ffa8a8')}<b>${d.rep}</b></div>
        <div class="stat"><span>명성</span>${bar(d.fame, '#ffd43b')}<b>${d.fame}</b></div>
        <div class="card" style="margin-top:10px"><div class="row"><span>재산(현금)</span><b>${this.fmtMoney(d.fin?.cash || 0, d.fin?.era)}</b></div>
        <div class="row"><span>집</span><b>${d.home ? esc(d.home.name) + (d.home.done ? '' : ' (짓는 중)') : '없음'}</b></div>
        ${d.rel ? `<div class="row"><span>믿음</span><b>${d.rel.icon} ${esc(d.rel.name)}${d.rel.dev != null ? ` · 신앙심 ${d.rel.dev}` : ''}</b></div>` : ''}
        ${d.job ? `<div class="row"><span>일</span><b>${esc(d.job.title)}</b></div><div class="row"><span>만족도</span><b>${d.job.sat}</b></div>` : ''}
        ${d.techMade ? `<div class="row"><span>기술 기여</span><b>${d.techMade.toLocaleString()}</b></div>` : ''}
        ${d.discoveries.length ? `<div class="tags">${d.discoveries.map(x => `<span>💡${esc(x)}</span>`).join('')}</div>` : ''}</div>
        ${d.career.length ? `<div class="sec">경력</div>${d.career.slice().reverse().map(c => `<div class="life"><span>💼</span><div>${esc(c.text)}<time>${fmtDate(c.t)}</time></div></div>`).join('')}` : ''}`;
    } else if (tab === 'rels') {
      const fam = d.family;
      const fl = [];
      if (fam.spouse) fl.push(['배우자', fam.spouse]);
      else if (fam.partner) fl.push(['연인', fam.partner]);
      for (const p of fam.parents) fl.push(['부모', p]);
      for (const k of fam.kids) fl.push(['자녀', k]);
      for (const s of fam.siblings) fl.push(['형제자매', s]);
      if (fl.length) body += `<div class="sec">가족</div><div class="tags">${fl.map(([k, x]) => `<span class="linklike" data-ann="${x.id}" style="cursor:pointer">${k} ${esc(x.name)}${x.alive ? '' : ' 🕯️'}</span>`).join('')}</div>`;
      if (d.preg) body += `<p class="sub">🤰 ${fmtDate(d.preg.due)}쯤 아기가 태어날 예정</p>`;
      body += `<div class="sec">마음속 사람들</div>` + (d.rels.map(r => `<div class="rel" data-ann="${r.id}">
        <div><b>${esc(r.name)}</b>${r.alive ? '' : ' 🕯️'} <span class="k ${relCls(r.k)}">${esc(r.kind)}</span></div><div class="sub small" style="margin:0">${esc(r.op)}</div>
        <div class="bars"><div>호감 ${r.a}${bar(50 + r.a / 2, r.a >= 0 ? '#69db7c' : '#ff6b6b')}</div><div>친밀 ${r.f}${bar(r.f, '#58b4ff')}</div><div>${r.r > 0 ? `설렘 ${r.r}${bar(r.r, '#ff7aa8')}` : `신뢰 ${r.t}${bar(r.t, '#ffd43b')}`}</div></div>
      </div>`).join('') || '<p class="sub">아직 아는 사람이 없다.</p>');
    } else if (tab === 'mem') {
      body += `<div class="sec">기억 (중요한 것일수록 오래 남는다)</div>` + d.mem.map(m => `<div class="mem ${m.v > 0.2 ? 'pos' : m.v < -0.2 ? 'neg' : ''} ${m.imp >= 7 ? 'big' : ''}">${m.imp >= 8 ? '⭐ ' : ''}${esc(m.text)}<time>${fmtDateTime(m.t)}</time></div>`).join('');
    } else if (tab === 'chron') {
      // 연대기: 어느 집에서 태어나, 무엇을 하며, 어떻게 살아왔는가 (나이별)
      const ageAt = t => Math.max(0, Math.floor((t - d.born) / MIN_LIFE));
      const now2 = d.al ? '지금' : '마지막';
      const doing = d.al ? `${act?.emoji || '🙂'} ${esc(act?.label || '쉬는 중')}${act?.target ? ` — ${esc(act.target.name)}` : ''}` : '🕯️ 세상을 떠남';
      const role = d.school ? `🎒 ${esc(d.school.name)} ${d.age}살 학생 (성적 ${d.school.grade})` : d.job ? `💼 ${esc(d.job.title)}` : d.age < 4 ? '🍼 아기' : d.age < 19 ? '🏠 집에서 지냄' : d.retired ? '🌿 은퇴' : '일자리를 찾는 중';
      const statusL = [
        d.travel?.kind === 'army' && d.army ? `🎖️ ${esc(d.army.branch)} 복무 중 — 전역까지 ${Math.max(0, Math.ceil((d.army.until - now) / 1440))}일` : null,
        d.travel?.kind === 'honeymoon' ? `✈️ ${esc(d.travel.where || '')} 신혼여행 중` : null,
        d.travel && !d.travel.kind?.match(/army|honeymoon/) ? '🧭 먼 길을 떠나는 중' : null,
        d.leave ? `🍼 ${esc(d.leave.why)} ${d.leave.from > now ? `예정 (${fmtDate(d.leave.from)}부터)` : `중 — ${fmtDate(d.leave.until)}까지`}` : null,
        d.engaged ? `💍 ${esc(josa(d.engaged.to?.name || '', '와/과'))} 약혼 — 결혼식 ${fmtDate(d.engaged.date)}` : null,
        d.cohab ? '🗝️ 연인과 함께 사는 중' : null,
        d.wedAt != null && d.family?.spouse ? `💒 결혼 ${Math.floor((now - d.wedAt) / MIN_LIFE) + 1}년째` : null,
      ].filter(Boolean);
      body += `<div class="chron-now"><b>${now2}</b> ${doing}${statusL.length ? `<div class="status-l">${statusL.map(x => `<div>${x}</div>`).join('')}</div>` : ''}<br><span class="sub small">${role} · 학력: ${esc(d.eduName || '')}${d.home ? ` · 집: ${esc(d.home.name)}` : ' · 집 없음'}${d.shift ? ` · 근무: ${esc(d.shift)}` : ''}</span>${d.site ? `<div class="sub small" style="margin-top:4px">🦺 ${esc(d.site.name)} 현장 — 공정 ${d.site.p}%</div>` : ''}</div>`;
      const day = d.today?.length > 2 ? d.today : d.yesterday?.length ? d.yesterday : d.today;
      if (day?.length) {
        const hm = m => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
        body += `<details class="today" open><summary>${day === d.today ? '오늘 하루' : '어제 하루'} (현지 시각)</summary>${day.map(t => `<div class="tl"><time>${hm(t.h)}</time><span>${t.e}</span>${esc(t.x)}</div>`).join('')}</details>`;
      }
      const groups = new Map();
      for (const l of d.life) { const g = ageAt(l.t); if (!groups.has(g)) groups.set(g, []); groups.get(g).push(l); }
      const ages = [...groups.keys()].sort((x, y) => y - x);
      body += ages.map(g => `<div class="chron-age"><span>${g}살</span><i>${fmtDate(groups.get(g)[0].t).replace(/ \d+월 \d+일$/, '')}</i></div>` +
        groups.get(g).slice().reverse().map(l => `<div class="life"><span>${l.icon}</span><div>${esc(l.text)}<time>${fmtDate(l.t)}</time></div>${NOTABLE.has(l.icon) ? `<button class="share-mini" data-share-life="${d.life.indexOf(l)}" title="이 순간 공유하기" aria-label="공유">📤</button>` : ''}</div>`).join('')).join('');
    } else if (tab === 'money') {
      body += this.moneyHTML(d);
    } else if (tab === 'dream') {
      body += `<div class="sec">꿈</div>` + d.goals.map(g => `<div class="goal ${g.done ? 'done' : ''}"><span>${g.done ? (g.given ? '🍂' : '✅') : '✨'}</span><div>${esc(g.text)}${g.done ? `<div class="sub small" style="margin:0">${g.given ? '내려놓음' : `이룸 · ${g.at ? fmtDate(g.at) : ''}`}</div>` : ''}</div></div>`).join('');
      const vals = Object.entries(d.val).sort((a, b) => b[1] - a[1]);
      const VN = { family: '가족', wealth: '부', knowledge: '지식', power: '권력', art: '예술', adventure: '모험', sport: '운동', community: '공동체', mastery: '장인정신' };
      body += `<div class="sec">가치관</div>` + vals.map(([k, v]) => `<div class="stat"><span>${VN[k] || k}</span>${bar(v, '#7ef0c8')}<b>${Math.round(v)}</b></div>`).join('');
      if (d.wantsMigrate) body += `<p class="sub">🧭 새로운 땅으로 떠날 생각을 하고 있다 — ${esc(d.wantsMigrate)}</p>`;
      const art = d.art || { made: [], knows: [] };
      const cr = c => `<div class="mem"><span>${c.icon}</span> ${esc(c.kindName)} <b>'${esc(c.name)}'</b>${c.byId !== d.id ? ` <span class="sub small">— ${esc(c.by)} 지음</span>` : ''} <span class="sub small">· ${c.n}명이 안다</span></div>`;
      body += `<div class="sec">지은 것</div>` + (art.made.length ? art.made.map(cr).join('') : '<p class="sub">아직 지어낸 노래나 이야기가 없다.</p>');
      if (art.knows.length) body += `<div class="sec">아는 노래 · 이야기 · 놀이</div>` + art.knows.slice().reverse().map(cr).join('');
    }
    const nowBox = d.al ? `<div class="now">
        <div class="what"><span class="em">${act?.emoji || '🙂'}</span>${esc(act?.label || '쉬는 중')}${act?.target ? ` <span class="sub" style="margin:0">— <span class="linklike" data-ann="${act.target.id}">${esc(act.target.name)}</span></span>` : ''}${act?.ph === 'move' ? ` <span class="chip">${this.tripText(act.trip)}</span>` : ''}${act?.drive ? ' <span class="chip">🚌 버스 운전 중</span>' : ''}</div>
        ${act?.line ? `<div class="line">💬 ${esc(act.line)}</div>` : ''}
        <div class="emo">감정: <b>${esc(d.emo?.k || '평온')}</b>${d.emo?.why ? ` <span class="sub" style="margin:0">(${esc(d.emo.why)})</span>` : ''} · 기분 ${d.mood > 0 ? '+' : ''}${d.mood} · 스트레스 ${d.stress}${d.ill?.now ? ` · ${d.ill.now.icon} ${esc(d.ill.now.n)}${d.ill.now.days ? ` (${d.ill.now.days}일째)` : ''}` : d.sick > 0 ? ' · 🤒 아픔' : ''}</div>
        ${d.food && d.age >= 6 ? `<div class="emo" title="일·공부가 얼마나 잘 되는지 — 밥·잠·기분·스트레스·건강·카페인·숙취·식단">컨디션 <b style="color:${d.food.cond.k >= 100 ? 'var(--good, #69db7c)' : d.food.cond.k >= 85 ? 'inherit' : '#ff8787'}">${d.food.cond.k}%</b>${d.food.cond.why.length ? ` <span class="sub" style="margin:0">(${esc(d.food.cond.why.join(' · '))})</span>` : ''}</div>` : ''}
        <div class="gauges">
          <div class="gauge"><i class="ge">🍙</i>배부름${bar(nd.food, '#ff9f43')}</div><div class="gauge"><i class="ge">⚡</i>기력${bar(nd.energy, '#4cc9f0')}</div>
          <div class="gauge"><i class="ge">💬</i>교류${bar(nd.social, '#ff6b9a')}</div><div class="gauge"><i class="ge">🎈</i>즐거움${bar(nd.fun, '#3ddc97')}</div>
        </div></div>` : `<div class="now"><div class="what"><span class="em">🕯️</span>${fmtDate(d.d)}, ${d.age}세로 세상을 떠났다 (${esc(d.cause || '')})</div></div>`;
    this.right.innerHTML = `<div id="ann-panel">
      <div class="ap-head">
        ${avatarHTML({ ...d, age: d.age }, color)}
        <div><h2>${esc(d.n)} <small style="font-size:13px;font-weight:600;opacity:.75">${d.g === 'M' ? '♂' : '♀'} ${d.age}세 · ${esc(d.stage)}</small>${d.ld ? `<span class="badge">${esc(d.ld)}</span>` : ''}</h2>
          <div class="meta">${d.school ? '🎒 ' + esc(d.school.name) : d.job ? esc(d.job.title) : d.retired ? '은퇴' : d.age < 4 ? '아기' : d.age < 19 ? '' : '무직'}${d.settlement ? ` · ${esc(d.country?.name)} <span class="linklike" data-town="${d.settlement.id}">${esc(d.settlement.name)}</span>` : ''}<br>
          ${d.owner ? `<span class="dot" style="background:${d.owner.color}"></span> ${esc(d.owner.name)}의 앤` : '🏡 마을 사람 (관리자의 앤)'}${d.gen > 1 ? ` · ${d.gen}세대` : ''}</div></div>
        <div class="acts">${d.al ? `<button class="btn small ${follow ? 'primary' : ''}" data-act="follow">${icon('follow')}${follow ? '따라가는 중' : '따라가기'}</button>` : ''}${d.al && d.id === this.mainId ? '<button class="btn small" data-act="restyle">🎨 꾸미기</button>' : ''}<button class="btn small ghost icon-only" data-act="share" title="공유하기" aria-label="공유하기">📤</button><button class="btn small ghost icon-only" data-act="tree" title="가계도" aria-label="가계도">🌳</button>${this.me && d.owner?.id !== this.me.id ? `<button class="btn small ghost icon-only" data-act="report" title="신고" aria-label="신고">${icon('report')}</button>` : ''}<button class="btn small ghost" data-act="close-ann">${icon('close')}닫기</button></div>
      </div>
      <div class="ap-body">${nowBox}
        <div class="inner-tabs">${[['chron', '연대기'], ['money', '돈'], ['mind', '생각'], ['self', '성격·능력'], ['rels', '관계'], ['mem', '기억'], ['dream', '꿈·작품']].map(([k, n]) => `<button data-itab="${k}" class="${tab === k ? 'on' : ''}">${icon(k)}${n}</button>`).join('')}</div>
        ${body}
      </div></div>`;
    const nb = this.right.querySelector('.ap-body');
    if (nb) nb.scrollTop = scroll;
  }

  /** 집을 누르면: 누가 살고 지금 무엇을 하는지, 어떤 집인지, 오늘 이 집에서 있었던 일 */
  async showBuilding(bid, refresh = false) {
    if (!this.fetchBuilding) return;
    if (!refresh) {
      this.selected = null; this.detail = null; this.townId = null; this.bldId = bid; this.lastBld = performance.now();
      this.w3d.cities.selected = null; this.live?.watch(null);
      this.right.classList.remove('hidden');
      if (isMobile() || landscapePhone()) document.getElementById('left').classList.add('closed');
      this.layout();
      if (!this.right.querySelector('.bld-panel')) this.right.innerHTML = '<div id="ann-panel" class="bld-panel"><p class="empty">집 안을 들여다보는 중…</p></div>';
    }
    let d;
    try { d = await this.fetchBuilding(bid); } catch { d = null; }
    if (this.bldId !== bid || this.selected) return;
    if (!d) { this.right.innerHTML = '<div id="ann-panel" class="bld-panel"><p class="empty">이 건물은 이제 없어요.</p></div>'; return; }
    const sc = this.right.querySelector('.ap-body')?.scrollTop;
    this.right.innerHTML = this.buildingHTML(d);
    const body = this.right.querySelector('.ap-body');
    if (body && sc) body.scrollTop = sc;
  }
  /** 집의 생김새를 말로 (homes.js 의 설계도) */
  houseLooks(d) {
    if (!['hut', 'cottage', 'house', 'brickhouse', 'townhouse'].includes(d.type)) return '';
    const ds = homeDesign({ id: d.id, type: d.type });
    const PLAN = { I: '일자집', L: 'ㄱ자집', U: 'ㄷ자집', T: 'T자집', annex: '곁채가 딸린 집', two: '안채·바깥채 두 채', offset: '어긋나게 붙은 두 동', step: '계단식 건물' };
    const ROOF = { thatchHip: '초가 우진각지붕', thatchGable: '초가 맞배지붕', thatchHalf: '초가 팔작지붕', hanokGable: '기와 맞배지붕', hanokHip: '기와 우진각지붕', hanokHalf: '기와 팔작지붕',
      gable: '맞배지붕', hip: '우진각지붕', cross: '십자 지붕', gambrel: '꺾인 지붕', saltbox: '한쪽이 긴 지붕', halfhip: '반우진각지붕', pyramid: '모임지붕', shedPair: '외쪽 지붕 두 짝', flat: '평지붕', mansard: '망사르드 지붕' };
    const out = [];
    if (ds.kind === 'hut') out.push(ds.round ? '둥근 움집' : '네모난 움막', '이엉을 덮은 지붕', '흙바닥');
    else {
      if (ds.storeys) out.push(ds.storeys === 1.5 ? '다락이 있는 1층' : `${ds.storeys}층`);
      if (ds.plan) out.push(PLAN[ds.plan] || ds.plan);
      if (ds.roof) out.push(ROOF[ds.roof] || ds.roof);
      out.push({ mud: '흙벽', timber: '나무 기둥에 흙벽', hanok: '한지 바른 창호와 회벽', brick: '붉은 벽돌', concrete: '회벽' }[ds.style] || '');
      if (ds.maru) out.push('마루'); if (ds.jars) out.push('장독대'); if (ds.wood) out.push('장작더미');
      if (ds.porch && ds.porch !== 'none') out.push('현관 포치'); if (ds.bay) out.push('내닫이 창'); if (ds.dormers) out.push('지붕창');
      if (ds.balcony && ds.balcony !== 'none') out.push('발코니'); if (ds.fence) out.push('울타리');
    }
    return out.filter(Boolean).join(' · ');
  }
  buildingHTML(d) {
    const home = d.kind === 'home';
    const title = home ? (d.owner ? `${esc(d.owner.n)}네 ${esc(d.typeName)}` : esc(d.name || d.typeName)) : esc(d.name || d.typeName);
    const icon_ = { hut: '🛖', cottage: '🏡', house: '🏯', brickhouse: '🏠', townhouse: '🏢', apartment: '🏢', skytower: '🏙️' }[d.type] || (d.kind === 'farm' ? '🌾' : d.kind === 'civic' ? '🏛️' : '🏭');
    const fmtH = m => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
    const moodBar = v => `<span class="mood-dot" style="background:${v > 30 ? '#2ecc71' : v > 0 ? '#a3d977' : v > -30 ? '#f1c40f' : '#e74c3c'}" title="기분 ${v}"></span>`;
    const person = r => `<div class="bp-row">
        <div class="bp-who"><span class="linklike" data-ann="${r.id}">${esc(r.n)}</span> <span class="chip small">${esc(r.role)}</span> <span class="sub small">${r.age}세${r.title ? ` · 👑 ${esc(r.title)}` : ''}${r.job ? ` · ${esc(r.job)}` : r.school ? ` · ${esc(r.school)}` : ''}${r.owner ? ' · 🎮 플레이어의 앤' : ''}</span></div>
        <div class="bp-now">${moodBar(r.mood)}<span class="em">${r.emoji}</span>${esc(r.label)}${r.with ? ` <span class="sub small">— ${esc(josa(r.with, '와/과'))} 함께${r.topic ? ` · ${esc(r.topic)}` : ''}</span>` : ''}${r.moving ? ' <span class="sub small">(가는 중)</span>' : ''} <span class="chip small ${r.here ? 'on' : ''}">${r.here ? '집에 있음' : '밖에'}</span>${r.sick ? ' 🤒' : ''}${r.emo ? ` <span class="sub small">${esc(r.emo)}</span>` : ''}</div>
        ${r.thought ? `<div class="bp-th">“${esc(r.thought)}”</div>` : ''}
      </div>`;
    const looks = this.houseLooks(d);
    const story = [];
    if (d.done && d.built) story.push(`${fmtDate(d.built)}에 다 지었다${d.started ? ` (짓기 시작한 지 ${Math.max(1, Math.round((d.built - d.started) / 1440))}일)` : ''}`);
    else if (!d.done) story.push(`짓는 중 — ${d.p}%`);
    if (d.builder) story.push(`시공: ${esc(d.builder)}`);
    else if (home && d.done) story.push(d.helpers.length ? `이웃 ${d.helpers.length}명이 품앗이로 거들었다 — ${d.helpers.slice(0, 6).map(esc).join(', ')}` : '주인이 손수 지었다');
    if (d.mh) story.push(`들어간 일 ${mhFmt(d.mh)}`);
    if (d.burnt) story.push('🔥 불에 탄 적이 있다');
    if (d.demo) story.push('🚧 허무는 중');
    return `<div id="ann-panel" class="bld-panel"><div class="ap-head" style="grid-template-columns:1fr auto">
      <div><h2>${icon_} ${title} <span class="chip">${esc(d.typeName)}</span></h2><div class="meta">${esc(d.town)}${home ? ` · 사는 사람 ${d.residents.length}명${d.cap ? ` / ${d.cap}명` : ''}` : d.company ? ` · ${esc(d.company.ind)}` : ''}</div></div>
      <div class="acts"><button class="btn small ghost" data-act="close-ann">${icon('close')}닫기</button></div></div>
      <div class="ap-body">
        ${looks ? `<div class="now"><div class="what"><span class="em">${icon_}</span>${esc(looks)}</div></div>` : ''}
        ${home ? `<div class="sec">지금 이 집 사람들</div>${d.residents.map(person).join('') || '<p class="sub">지금은 아무도 살지 않는다.</p>'}` : ''}
        ${d.company ? `<div class="sec">${esc(d.company.name)} — 일하는 사람 ${d.company.emp}명</div>${d.workers.map(person).join('') || '<p class="sub">아직 일하는 사람이 없다.</p>'}` : ''}
        ${home && d.residents.length ? `<div class="row"><span>살림 (모두 가진 돈)</span><b>${this.fmtMoney(d.money, this.viewEra())}</b></div>` : ''}
        <div class="sec">${home ? '이 집 이야기' : '이 건물'}</div>${story.map(t => `<div class="mem">${t}</div>`).join('')}
        ${d.memories.length ? d.memories.map(m => `<div class="mem">🏠 ${esc(m.text)} <span class="sub small">${fmtDate(m.t)}</span></div>`).join('') : ''}
        ${d.today.length ? `<div class="sec">오늘 이 집 사람들</div>${d.today.map(e => `<div class="life"><span>${e.e || '•'}</span><div><b>${esc(e.who)}</b> ${esc(e.x)}<time>${fmtH(e.h)}</time></div></div>`).join('')}` : ''}
      </div></div>`;
  }

  /** 자연을 누르면: 짐승 · 나무 · 물 (마을의 들짐승·물고기 수는 서버가 센 것) */
  natureTip(n, x, y) {
    this.joy?.saw(n);   // 처음 보는 것이면 도감에
    const s = this.state.settlements.get(n.sid), N = s?.nature;
    const season = N?.season || s?.weather?.season || '';
    let h = '';
    if (n.kind === 'animal') {
      const name = FAUNA_NAMES[n.sp] || '짐승';
      const tame = DOMESTIC.has(n.sp);
      h = `<b>${esc(name)}</b> <span class="sub small">${tame ? '기르는 짐승' : BIRDS.has(n.sp) ? '새' : BUGS.has(n.sp) ? '벌레' : '들짐승'}</span><br>${esc(ANIMAL_INFO[n.sp] || '')}`;
      const w = N?.wild?.find(v => v.sp === n.sp);
      if (w && !tame) {
        const pct = w.k ? Math.round(w.n / w.k * 100) : 100;
        h += `<br>🐾 ${esc(s.name)} 둘레에 약 <b>${w.n}</b>마리 ${pct < 40 ? '— <b>많이 줄었다</b>' : pct < 75 ? '— 조금 줄었다' : '— 넉넉하다'}${w.hunted ? ` · 올해 ${w.hunted}마리 잡음` : ''}`;
      } else if (tame && N?.herd != null && !['dog', 'cat', 'chicken', 'duck'].includes(n.sp)) h += `<br>🐐 ${esc(s.name)}에서 기르는 짐승 <b>${N.herd}</b>마리`;
    } else if (n.kind === 'tree') {
      const [nm, info] = TREE_INFO[n.sp] || ['나무', ''];
      const extra = n.sp === 'broad' && season === '가을' ? ' 지금은 도토리가 떨어진다 — 묵을 쑤어 먹는다.' : n.sp === 'bush' && (season === '여름' || season === '가을') ? ' 지금은 산딸기·머루가 열렸다.' : season === '겨울' && n.sp !== 'pine' && n.sp !== 'palm' ? ' 겨울이라 잎이 졌다.' : season === '봄' ? ' 새순이 돋는다.' : '';
      h = `<b>${esc(nm)}</b> <span class="sub small">${esc(season)}</span><br>${esc(info + extra)}`;
    } else {
      const f = s?.feat || {};
      const nm = n.river ? '강' : f.sea ? '바다' : f.lake ? '호수' : '물';
      h = `<b>${nm}</b><br>${n.river ? '마실 물과 물고기를 준다. 큰비가 오면 넘친다.' : '물고기와 조개를 준다.'}${season === '겨울' ? ' 겨울엔 물이 차서 고기잡이가 어렵다.' : ''}`;
      if (N?.fish) { const pct = Math.round(N.fish.n / N.fish.k * 100); h += `<br>🐟 물고기 약 <b>${N.fish.n}</b>마리 ${pct < 40 ? '— 많이 줄었다' : pct < 75 ? '— 조금 줄었다' : '— 넉넉하다'}${N.fish.caught ? ` · 올해 ${N.fish.caught}마리 잡음` : ''}`; }
    }
    const tip = document.getElementById('bld-tip');
    tip.innerHTML = h;
    tip.classList.remove('hidden');
    const tw = tip.offsetWidth || 260, th = tip.offsetHeight || 120;
    tip.style.left = Math.max(8, Math.min(x + 14, innerWidth - tw - 8)) + 'px';
    tip.style.top = Math.max(8, Math.min(y + 14, innerHeight - th - 8)) + 'px';
    tip.style.transform = 'none';
    clearTimeout(this.tipT);
    this.tipT = setTimeout(() => tip.classList.add('hidden'), 5000);
  }

  buildingTip(bid, x, y) {
    const b = this.state.buildings.get(bid);
    const tip = document.getElementById('bld-tip');
    if (!b) return tip.classList.add('hidden');
    const def = this.meta.buildings[b.type];
    const owner = b.owner && this.state.anns.get(b.owner);
    const co = b.co && this.state.companies.get(b.co);
    tip.innerHTML = `<b>${esc(b.name)}</b> <span class="sub small">${esc(def?.name || b.type)}</span><br>
      ${b.done ? (b.mh ? `🏗️ 지을 때 들어간 일 ${mhFmt(b.mh)}<br>` : '') : `🏗️ 공사 중 ${Math.round(b.p * 100)}% · 투입 ${mhFmt(b.mh || 0)} / 표준 ${mhFmt(b.work || 0)}${b.stalled ? ' — 벽돌이 모자라 멈춤' : ''}<br>`}${!b.done && b.ct ? `🦺 시공: ${esc(this.state.companies.get(b.ct)?.name || '')} · 현장 인원 ${b.crew}명<br>` : !b.done ? '손수 짓는 중<br>' : ''}${co ? `🏢 ${esc(co.name)}<br>` : ''}${owner ? `주인: ${esc(owner.n)}<br>` : ''}${b.res ? `사는 사람 ${b.res}명` : ''}${b.fire ? '<br>🔥 <b>불이 났다!</b>' : ''}${b.burnt && !b.done ? '<br>🔥 화재로 타 버려 다시 짓는 중' : ''}`;
    tip.classList.remove('hidden');
    // 화면 밖으로 나가지 않게
    const tw = tip.offsetWidth || 260, th = tip.offsetHeight || 120;
    tip.style.left = Math.max(8, Math.min(x + 14, innerWidth - tw - 8)) + 'px';
    tip.style.top = Math.max(8, Math.min(y + 14, innerHeight - th - 8)) + 'px';
    tip.style.transform = 'none';
    clearTimeout(this.tipT);
    this.tipT = setTimeout(() => tip.classList.add('hidden'), 3500);
  }
}
