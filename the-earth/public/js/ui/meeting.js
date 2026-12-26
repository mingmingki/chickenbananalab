// 첫 만남: 앤을 보낸 뒤, 구름 위에서 그 마을로 내려가 앤과 눈을 맞추고 첫마디를 나눈다. 이어서 앤의 첫 질문을 받는다.
// 그동안 다른 창은 모두 숨기고, 볕 좋은 아침 빛으로 보여 준다 (끝나면 지금 시각의 빛으로 천천히 돌아간다).
import { MIN_LIFE, fmtDate, localHour } from '../state.js';
import { josa } from './josa.js';

const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const HELLO = {
  warm: '어… 방금 누가 저를 불렀어요? 따뜻한 목소리였는데.', bold: '누구시죠? 제 머릿속에서 말을 거는 분은.', curious: '신기해라! 귀가 아니라 마음으로 들리는 소리가 있네요?',
  artist: '방금 그 소리… 꼭 노래 같았어요. 누구세요?', brave: '거기 누구 있어요? 숨지 말고 나와 봐요!', steady: '어, 헛것을 들었나… 누구 계세요?',
};
const SAY = [
  ['안녕, 난 네 편이야', '내 편… 이상하게 마음이 놓여요. 앞으로도 말 걸어 줄 거죠?'],
  ['드디어 만났네!', '저를 기다렸다고요? 저도 왠지 그랬던 것 같아요.'],
  ['쉿, 우리 둘만의 비밀이야', '비밀 친구! 좋아요. 아무한테도 말 안 할게요.'],
];
const BABY = [['세상에 온 걸 환영해', '방긋, 웃었어요.'], ['까꿍!', '눈이 동그래졌다가 까르르 웃었어요.'], ['건강하게 자라렴', '작은 손으로 허공을 꼭 쥐었어요.']];

/** @returns {{ end(): void }} */
export function meeting({ hud, w3d, state, id, kind, home, sound, onDone }) {
  const el = document.createElement('div'), rig = w3d.rig, cities = w3d.cities, sleep = ms => new Promise(r => setTimeout(r, ms));
  el.id = 'meet';
  el.innerHTML = '<button class="btn small" data-mt="skip">건너뛰기</button><div class="mt-place" aria-live="polite"></div><div class="mt-card hidden" role="dialog" aria-live="polite"></div>';
  document.body.append(el); document.body.classList.add('meeting');
  const card = el.querySelector('.mt-card'), place = el.querySelector('.mt-place');
  let live = true, tap = null, back = 0;
  rig.enabled = false; rig.ease = 3;
  const until = async (f, ms) => { const t0 = performance.now(); while (live && performance.now() - t0 < ms) { const v = f(); if (v) return v; await sleep(80); } return null; };
  const mood = m => { if (cities.star) cities.star.mood = m; };
  /** 카드를 보여 주고, 누른 단추의 값을 기다린다 */
  const ask = html => { card.innerHTML = html; card.classList.remove('hidden', 'in'); void card.offsetWidth; card.classList.add('in'); return new Promise(r => { tap = r; }); };
  el.onclick = e => {
    const k = e.target.closest('[data-mt]')?.dataset.mt;
    if (!k) return;
    if (k === 'skip') return end();
    sound?.sfx('click'); const t = tap; tap = null; t?.(k);
  };

  function end() {
    if (!live) return;
    live = false; tap = null; el.remove(); document.body.classList.remove('meeting', 'asking');
    if (hud.asks) hud.asks.onHide = hud.asks.onAnswer = null;
    rig.ease = null; rig.enabled = true; cities.star = null;
    if (cities.towns.get(state.pos.get(id)?.sid)?.vis) rig.flyTo({ alt: 0.026 });
    // 아침 빛에서 지금 시각의 빛으로 (가까운 쪽으로 돌려서)
    const from = w3d.sunShift || 0, to = from > 720 ? 1440 : 0, t0 = performance.now();
    clearInterval(back); back = setInterval(() => { const k = Math.min(1, (performance.now() - t0) / 3500), s = k * k * (3 - 2 * k); w3d.sunShift = k >= 1 ? 0 : from + (to - from) * s; if (k >= 1) clearInterval(back); }, 33);
    hud.layout(); onDone?.();
  }

  (async () => {
    const a = await until(() => state.pos.get(id) && state.anns.get(id), 9000);
    if (!a) return end();
    const s = state.settlements.get(state.pos.get(id).sid), c = state.countries.get(a.c), tribe = (c?.tribes || []).find(t => t.id === s.tribe), age = Math.floor((state.now() - a.b) / MIN_LIFE), baby = age < 1.3;
    w3d.sunShift = ((9.2 - localHour(state.now(), s.lon) + 24) % 24) * 60;
    rig.follow = null; rig.flyTo({ lat: s.lat, lon: s.lon, alt: 1.1, tilt: 34 });
    place.innerHTML = `<b>${esc(fmtDate(state.now()))}</b><span>${esc(c?.nation?.name || c?.land || '')} · ${esc(tribe && !c?.nation ? `${tribe.name} 부족의 마을` : s.name)}</span>`;
    place.classList.add('in');
    await until(() => cities.towns.get(s.id)?.vis && rig.alt < 1.6, 12000); await sleep(700);
    if (!live) return;
    const view = cities.setStar(state, id, baby ? 4 : 6.5);
    cities.selected = null;
    w3d.setLift(innerWidth <= 860 && innerHeight > innerWidth ? 0.17 : 0.08);
    rig.follow = () => cities.annLL(state, id);
    rig.flyTo({ alt: baby ? 0.0052 : 0.0064, tilt: baby ? 16 : 11, heading: view?.heading ?? 0 });
    // 앤 앞에 거의 다 와서야 말을 꺼낸다 (마을이 넓으면 옆으로 가는 데 시간이 더 걸린다)
    await until(() => { const p = cities.annLL(state, id); return rig.alt < 0.009 && p && Math.hypot(p.lat - rig.cur.lat, (p.lon - rig.cur.lon + 540) % 360 - 180) < 6e-6; }, 9000); await sleep(150);
    if (!live) return;
    place.classList.remove('in'); mood(baby ? 'joy' : 'wave'); sound?.sfx('deploy');
    const nm = josa(a.n, '이에요/예요'), who = `<div class="mt-who"><b>${esc(a.n)}</b><small>${baby ? '갓 태어난 아기' : `${age}살`} · ${esc(s.name)}</small></div>`;
    await ask(`${who}<p class="mt-line">${baby ? `${home ? `${esc(home)}의 집에서` : '방금 이 마을 한 집에서'} 태어났어요. 내 앤이에요.` : `${home ? `${esc(home)}의 ${a.g === 'M' ? '아들' : '딸'}` : '이 마을에 사는 내 앤'}, <b>${esc(nm)}</b>.`}</p><div class="mt-acts"><button class="btn primary" data-mt="go">말 걸어 보기</button></div>`);
    if (!live) return;
    mood(baby ? 'joy' : 'talk'); const L = baby ? BABY : SAY;
    const k = await ask(`${who}<p class="mt-say">${baby ? '“응애…”' : `“${HELLO[kind] || HELLO.warm}”`}</p><div class="mt-acts col">${L.map((x, i) => `<button class="btn" data-mt="${i}">${x[0]}</button>`).join('')}</div>`);
    if (!live) return;
    mood('joy'); sound?.sfx('note');
    if (baby) {
      await ask(`${who}<p class="mt-line">${L[+k][1]}</p><p class="sub">며칠 뒤면 걷고 말도 해요. 그동안 마을을 둘러보고 놀이도 해 보세요.</p><div class="mt-acts"><button class="btn primary" data-mt="go">지켜보기</button></div>`);
      return end();
    }
    const asks = hud.asks; await asks?.load(false);
    const q = asks?.asks.length;
    await ask(`${who}<p class="mt-say">“${L[+k][1]}${q ? ' 그럼… 하나만 물어봐도 돼요?' : ''}”</p><div class="mt-acts"><button class="btn primary" data-mt="go">${q ? '응, 물어봐' : '지켜보기'}</button></div>`);
    if (!live) return;
    if (!q) return end();
    mood('talk'); card.classList.add('hidden'); document.body.classList.add('asking');
    asks.onHide = () => setTimeout(end, 250); asks.onAnswer = () => mood('joy');
    asks.view = 'ask'; asks.idx = 0; asks.show(true);
  })().catch(e => { console.warn(e); end(); });
  return { end };
}
