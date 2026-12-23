// 내 앤에게 속삭이기 · 이번 생의 도전 · 명예의 전당 (화면 쪽).
//  · '내 앤' 탭에 속삭임 카드(남은 횟수, 마음에 둔 말, 지난 결과)와 도전 카드(진행 막대, 별)를 그린다.
//  · 속삭이기를 누르면 지금 건넬 수 있는 말 목록 — 앤이 얼마나 내켜 하는지(내켜 함 · 그럭저럭 · 내키지 않음)가 함께 보인다.
//  · 명예의 전당: 플레이어끼리의 순위와 세계에서 가장 널리 퍼진 노래·이야기, 이름난 사람.
import { avatarURL } from './avatar.js';

const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const FEEL = { yes: ['내켜 함', 'yes'], meh: ['그럭저럭', 'meh'], no: ['내키지 않음', 'no'] };
const KIND = { song: '노래', story: '이야기', game: '놀이', dish: '음식', tool: '도구', saying: '속담', dance: '춤' };

/** 남은 시간 (게임 분 → 현실 분) */
export function realLeft(gameMin, scale) {
  const sec = Math.max(0, gameMin) * 60 / Math.max(1, scale || 24);
  if (sec < 60) return '곧';
  const m = Math.round(sec / 60);
  return m < 60 ? `${m}분 뒤` : `${Math.floor(m / 60)}시간 ${m % 60 ? (m % 60) + '분 ' : ''}뒤`;
}

function dots(wh) {
  let h = '';
  for (let i = 0; i < wh.max; i++) h += `<i class="whd ${i < wh.n ? 'on' : ''}"></i>`;
  for (let i = 0; i < wh.bonus; i++) h += '<i class="whd on bonus" title="도전으로 받은 덤"></i>';
  return h;
}

/** '내 앤' 탭의 속삭임 + 도전 카드 */
export function playCardsHTML(play, { now, scale }) {
  if (!play) return '';
  const { wh, ch, fd } = play;
  let h = '';
  // 첫날: 무엇이 지나갔고 다음엔 무엇이 오는지
  if (fd) {
    h += `<div class="fd-card"><div class="wh-top"><b>🌱 첫날</b><span class="fd-bar">${Array.from({ length: fd.total }, (_, i) => `<i class="${i < fd.step ? 'on' : ''}"></i>`).join('')}</span></div>
      ${fd.done.slice(-2).map(d => `<div class="fd-s done"><b>✓ ${esc(d.label)}</b>${d.text ? ` <span class="sub">${esc(d.text)}</span>` : ''}</div>`).join('')}
      ${fd.next ? `<div class="fd-s next"><b>⏳ 다음: ${esc(fd.next.label)}</b> <span class="sub">${realLeft(fd.next.inMin, scale)}</span></div>` : ''}</div>`;
  }
  if (wh) {
    const can = wh.n + wh.bonus > 0;
    const act = wh.active;
    h += `<div class="wh-card">
      <div class="wh-top"><b>💬 속삭임</b><span class="whdots" aria-label="남은 속삭임 ${wh.n + wh.bonus}개">${dots(wh)}</span>
        ${wh.next != null && wh.n < wh.max ? `<span class="sub small wh-next">${wh.fast ? '첫날 ×2 · ' : ''}다음 ${realLeft(wh.next - now, scale)}</span>` : ''}</div>
      ${act ? `<div class="wh-active">${act.icon} <span><b>마음에 둔 말</b> · ${esc(act.t)}<br><small class="sub">${act.ph === 'doing' ? '지금 하고 있어요' : '틈이 나면 해 볼 거예요'}</small></span></div>`
        : wh.last ? `<div class="wh-last v${wh.last.v > 0 ? 'p' : wh.last.v < 0 ? 'n' : '0'}"><small class="sub">지난 속삭임 · ${esc(wh.last.t2)}</small><br>${esc(wh.last.text)}</div>`
          : `<p class="sub small" style="margin:2px 0 0">앤에게 먼저 한마디 건네 보세요. 듣고 따를지는 앤의 마음이에요.</p>`}
      <button class="btn ${can && !act && !wh.why ? 'primary' : 'ghost'} wh-btn" data-act="whisper" ${act ? 'disabled' : ''}>${act ? '앤이 마음에 두고 있어요' : wh.why ? esc(wh.why) : can ? '속삭이기' : `속삭임을 다 썼어요 · ${wh.next != null ? realLeft(wh.next - now, scale) + ' 하나 더' : ''}`}</button>
    </div>`;
  }
  // 다가오는 일 (현실 시간으로)
  if (play.up?.length) h += `<div class="up-card"><div class="wh-top"><b>⏳ 다가오는 일</b></div>${play.up.map(u => `<div class="up-row"><span class="ic">${u.icon}</span><span class="tx">${esc(u.t)}</span><b>${realLeft(u.at - now, scale)}</b></div>`).join('')}</div>`;
  if (ch && ch.list?.length) {
    h += `<div class="ch-card"><div class="wh-top"><b>🎯 이번 생의 도전</b><span class="chip star">⭐ ${ch.stars}</span></div>
      ${ch.list.map((c, i) => {
        const pct = Math.round(Math.min(1, c.cur / Math.max(1, c.goal)) * 100);
        return `<div class="ch-row"><span class="ch-ic">${c.icon}</span><div class="ch-body"><div class="ch-l">${esc(c.label)} <small class="sub">별 ${c.stars}</small></div>
          <div class="bar"><i style="width:${pct}%"></i></div><small class="sub">${c.big ? `${pct}%` : `${c.cur} / ${c.goal}`} · ${esc(c.hint)}</small></div>
          ${ch.canReroll ? `<button class="btn small ghost ch-rr" data-act="ch-reroll" data-i="${i}" title="다른 도전으로 (하루 한 번)" aria-label="다른 도전으로">↻</button>` : ''}</div>`;
      }).join('')}
      <p class="sub small" style="margin:6px 0 0">이루면 별과 덤 속삭임을 받아요${ch.done ? ` · 지금까지 ${ch.done}번 이룸` : ''}</p></div>`;
  }
  return h;
}

/** 속삭이기 창 → 고른 말 { k, b } 또는 null */
export function whisperSheet(sheet, play) {
  const wh = play?.wh;
  if (!wh) return Promise.resolve(null);
  const opts = wh.opts || [];
  const people = opts.filter(o => o.b != null), solo = opts.filter(o => o.b == null);
  const row = (o, i) => `<button class="wh-opt f-${o.f}" data-m="o:${i}"><span class="ic">${o.icon}</span><span class="tx"><b>${esc(o.t)}</b><small>${esc(o.d || '')}</small></span><span class="feel ${FEEL[o.f][1]}">${FEEL[o.f][0]}</span></button>`;
  const idx = o => opts.indexOf(o);
  return new Promise(resolve => {
    let done = false;
    const c = sheet(`<h3>💬 ${esc(wh.ann?.name || '앤')}에게 속삭이기</h3>
      <p class="sub small">남은 속삭임 <b>${wh.n + wh.bonus}</b>개 · 앤이 마음속 목소리를 믿는 정도 <b>${wh.ann?.heed ?? '-'}</b>. 따르면 틈날 때 해 보고, 어떻게 됐는지 알려 줘요.</p>
      ${people.length ? `<div class="sec">사람</div><div class="wh-list">${people.map(o => row(o, idx(o))).join('')}</div>` : ''}
      ${solo.length ? `<div class="sec">하는 일</div><div class="wh-list">${solo.map(o => row(o, idx(o))).join('')}</div>` : ''}
      <div class="acts"><button class="btn ghost" data-m="close">닫기</button></div>`, (a, ctx) => {
      if (!a.startsWith('o:')) return;
      const o = opts[+a.slice(2)];
      done = true; ctx.close(); resolve(o ? { k: o.k, b: o.b } : null);
    }, { wide: false });
    c.onClose = () => { if (!done) resolve(null); };
  });
}

/** 속삭인 뒤: 앤의 대답 */
export function whisperReply(sheet, r, name) {
  const follow = r.follow;
  sheet(`<div class="wh-reply ${follow ? 'ok' : 'no'}"><div class="big">${follow ? '🙂' : '🙅'}</div>
    <p class="sub small" style="margin:0">"${esc(r.text)}"</p>
    <h3 style="margin:8px 0">${esc(name || '앤')}: “${esc(r.line)}”</h3>
    <p class="sub small">${follow ? '틈이 나면 해 보고, 어떻게 됐는지 알림으로 알려 줄게요.' : '이번엔 자기 뜻대로 하기로 했어요. 내켜 하는 말일수록 잘 따라요.'}</p></div>
    <div class="acts"><button class="btn primary" data-m="close">알겠어요</button></div>`);
}

/** 명예의 전당 */
export function fameSheet(sheet, d, { onAnn } = {}) {
  let tab = 0;
  const render = () => {
    const b = d.boards[tab];
    const rows = b.rows.length ? b.rows.map(r => `<div class="fame-row ${r.me ? 'me' : ''}"><span class="rk ${r.rank <= 3 ? 'top' : ''}">${r.rank}</span><span class="dot" style="background:${esc(r.color)}"></span>
        <span class="nm"><b>${esc(r.name)}</b>${r.ann ? ` <span class="linklike" data-m="ann:${r.ann.id}">${esc(r.ann.name)}</span>` : ''}${b.k === 'clan' && r.gen > 1 ? ` <small class="sub">${r.gen}대</small>` : ''}</span><b class="v">${r.v}${b.unit && b.unit.length <= 2 ? b.unit : ''}</b></div>`).join('')
      : '<p class="empty">아직 아무도 없어요.</p>';
    return `<h3>🏆 명예의 전당</h3>
      <div class="inner-tabs">${d.boards.map((x, i) => `<button data-m="tab:${i}" class="${i === tab ? 'on' : ''}">${esc(x.name.replace(/ \(.*\)/, ''))}</button>`).join('')}</div>
      <p class="sub small" style="margin:4px 0 8px">${esc(b.name)}${b.k === 'spread' ? ' — 내 앤과 후손이 지은 것을 아는 사람 수' : ''} · 플레이어 ${d.players}명</p>
      <div class="fame-list">${rows}</div>
      ${d.works?.length ? `<div class="sec">🎵 세상에서 가장 널리 퍼진 것</div>${d.works.map((w, i) => `<div class="fame-row ${w.mine ? 'me' : ''}"><span class="rk">${i + 1}</span><span class="nm"><b>'${esc(w.name)}'</b> <small class="sub">${KIND[w.kind] || ''} · <span class="linklike" data-m="ann:${w.by}">${esc(w.byName)}</span>${w.alive ? '' : ' 🕯️'}</small></span><b class="v">${w.n}명</b></div>`).join('')}` : ''}
      ${d.people?.length ? `<div class="sec">⭐ 지금 이름난 사람</div>${d.people.map((p, i) => `<div class="fame-row ${p.mine ? 'me' : ''}"><span class="rk">${i + 1}</span><span class="nm"><span class="linklike" data-m="ann:${p.id}"><b>${esc(p.name)}</b></span>${p.title ? ` <small class="chip">${esc(p.title)}</small>` : ''}${p.why ? ` <small class="sub">${esc(p.why)}</small>` : ''}</span><b class="v">${p.fame}</b></div>`).join('')}` : ''}
      <div class="acts"><button class="btn ghost" data-m="close">닫기</button></div>`;
  };
  const c = sheet(render(), (a, ctx) => {
    if (a.startsWith('tab:')) { tab = +a.slice(4); ctx.box.innerHTML = render(); return; }
    if (a.startsWith('ann:')) { ctx.close(); onAnn?.(+a.slice(4)); }
  });
  return c;
}


/** 가계도 */
export function treeSheet(sheet, t, { myId, onAnn } = {}) {
  const person = (x, big = false) => {
    if (!x) return '';
    const mine = myId && x.o === myId;
    const col = x.o ? (mine ? '#ffd23f' : '#b892ff') : (x.g === 'F' ? '#ffc9de' : '#bfe3ff');   // 캔버스라 CSS 변수는 못 쓴다
    return `<button class="tp ${big ? 'big' : ''} ${x.al ? '' : 'gone'} ${mine ? 'mine' : ''}" data-m="ann:${x.id}">
      <img src="${avatarURL({ id: x.id, g: x.g, lk: x.lk, age: x.age }, col, 64)}" alt="">
      <span class="tn"><b>${esc(x.n)}</b><small>${x.al ? `${x.age}세` : `🕯️ ${x.age}세`}${x.on ? ` · ${esc(x.on)}` : ''}</small>${x.sp ? `<small class="sp">💍 ${esc(x.sp.n)}${x.sp.al ? '' : ' 🕯️'}</small>` : ''}</span></button>`;
  };
  const row = (label, list, more = 0) => (list?.length ? `<div class="tg"><div class="tl">${label}${more > list.length ? ` <small class="sub">${list.length}/${more}</small>` : ''}</div><div class="tr">${list.map(x => person(x)).join('')}</div></div>` : '');
  const c = t.counts || {};
  const html = `<h3>🌳 ${esc(t.me.n)}의 가계도</h3>
    <p class="sub small" style="margin:0 0 6px">나와 살아 있는 후손 ${c.alive || 1}명 · 자녀 ${c.kids || 0} · 손주 ${c.grandkids || 0}${c.great ? ` · 증손주 ${c.great}` : ''}</p>
    <div class="tree">
      ${row('조부모', t.grand)}
      ${row('부모', t.parents)}
      <div class="tg me"><div class="tl">나</div><div class="tr">${person(t.me, true)}</div></div>
      ${row('형제자매', t.sibs)}
      ${row('자녀', t.kids, c.kids)}
      ${row('손주', t.grandkids, c.grandkids)}
      ${row('증손주', t.great, c.great)}
    </div>
    ${t.line?.length > 1 ? `<div class="sec">대를 이어 온 ${esc(t.owner?.name || '')}의 앤</div><div class="tline">${t.line.map((x, i) => `${i ? '<span class="arr">→</span>' : ''}<span class="linklike" data-m="ann:${x.id}">${i + 1}대 ${esc(x.n)}${x.al ? '' : ' 🕯️'}</span>`).join('')}</div>` : ''}
    <p class="sub small" style="margin-top:10px">노란 테두리는 내 앤, 보라는 다른 플레이어의 앤이에요. 누르면 그 사람에게 날아가요.</p>
    <div class="acts"><button class="btn ghost" data-m="close">닫기</button></div>`;
  return sheet(html, (a, ctx) => { if (a.startsWith('ann:')) { ctx.close(); onAnn?.(+a.slice(4)); } }, { wide: true });
}

/** 예측 대결: 소식 탭 맨 위 */
export function betsHTML(b, { now, scale, canPick }) {
  if (!b || (!b.open.length && !b.waiting.length && !b.done.length)) return '';
  const card = (x, mode) => {
    const res = x.result ? x.opts.find(o => o.k === x.result)?.t : null;
    const hit = x.result && x.mine ? x.mine === x.result : null;
    return `<div class="bet-card ${mode}"><div class="bt">${x.icon} ${esc(x.title)}</div>
      <div class="bopts">${x.opts.map(o => `<button class="bopt ${x.mine === o.k ? 'on' : ''} ${x.result === o.k ? 'win' : ''}" data-bet="${x.id}" data-k="${o.k}" ${mode !== 'open' || !canPick ? 'disabled' : ''}><span>${esc(o.t)}</span><small>${x.n ? x.share[o.k] + '%' : ''}</small></button>`).join('')}</div>
      <div class="sub small bmeta">${mode === 'open' ? `마감 ${realLeft(x.closes - now, scale)} · ${x.n}명이 골랐어요${x.mine ? ' · 내 선택 ✓' : canPick ? '' : ' · 내 앤이 있으면 맞힐 수 있어요'}` : mode === 'wait' ? '마감 — 결과를 기다리는 중' : `결과: ${esc(res || '')}${hit === true ? ' · 🎯 맞혔다!' : hit === false ? ' · 빗나감' : ''}`}</div></div>`;
  };
  return `<div class="sec">🎯 맞혀 보세요 ${b.me?.n ? `<span class="chip">맞힌 판 ${b.me.ok}/${b.me.n}${b.me.streak >= 2 ? ` · ${b.me.streak}연속` : ''}</span>` : ''}</div>
    ${b.open.map(x => card(x, 'open')).join('')}${b.waiting.map(x => card(x, 'wait')).join('')}
    ${b.done.length ? `<details class="bet-done"><summary class="sub small">지난 판 ${b.done.length}개</summary>${b.done.map(x => card(x, 'done')).join('')}</details>` : ''}
    ${!b.open.length ? '<p class="sub small" style="margin:2px 2px 8px">지금 열린 판이 없어요. 부족이 습격 채비를 하거나 전쟁이 나면 열려요.</p>' : ''}`;
}

/** 마을 창: 철따라 (농사·곳간·들짐승·물고기·가축) */
export function natureTownHTML(n, { now, scale }) {
  if (!n) return '';
  const G = { good: ['🌾', '풍년'], ok: ['🌾', '평년'], bad: ['🥀', '흉년'] };
  const pct = (a, b) => (b ? Math.max(0, Math.min(100, Math.round(a / b * 100))) : 0);
  const wild = n.wild.filter(w => w.k > 0).sort((a, b) => b.k - a.k);
  let h = `<div class="sec">철따라 · ${esc(n.season)}</div>`;
  const farm = [];
  if (n.crop) farm.push(`🌱 밭에서 자라는 곡식 <b>${n.crop}</b>${n.hurt ? ` <span class="sub">(날씨로 ${n.hurt}% 상함)</span>` : ''}`);
  if (n.harvestAt && n.harvestAt > now) farm.push(`🧺 가을걷이 ${realLeft(n.harvestAt - now, scale)}`);
  if (n.store) farm.push(`🏺 곳간 <b>${n.store}</b>`);
  if (n.last) farm.push(`${G[n.last.grade][0]} 지난 가을걷이: <b>${G[n.last.grade][1]}</b> (한 사람에 ${n.last.per})${n.last.why ? ` — ${esc(n.last.why)}` : ''}`);
  if (n.herd != null) farm.push(`🐐 기르는 짐승 <b>${n.herd}</b>마리`);
  if (farm.length) h += farm.map(x => `<div class="mem">${x}</div>`).join('');
  if (wild.length) h += `<div class="nature-wild">${wild.map(w => `<div class="nw"><span>${esc(w.name)}</span><div class="bar"><i style="width:${pct(w.n, w.k)}%"></i></div><b>${w.n}</b><small class="sub">${w.hunted ? `올해 ${w.hunted} 잡음` : ''}</small></div>`).join('')}
    ${n.fish ? `<div class="nw"><span>물고기</span><div class="bar"><i style="width:${pct(n.fish.n, n.fish.k)}%"></i></div><b>${n.fish.n}</b><small class="sub">${n.fish.caught ? `올해 ${n.fish.caught} 잡음` : ''}</small></div>` : ''}</div>
    <p class="sub small" style="margin:2px 2px 6px">사냥·고기잡이를 많이 하면 줄고, 봄에 새끼를 쳐서 다시 는다.</p>`;
  return h;
}
