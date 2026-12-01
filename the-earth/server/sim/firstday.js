// 첫날: 열일곱 살로 막 들어온 내 앤의 처음 하루(현실 25분쯤)를 촘촘하게.
//  세계의 시계는 모두가 함께 쓰므로 한 사람만 빨리 돌릴 수는 없다. 대신 처음 하루에 일이 몰려온다.
//   +15분   동무가 먼저 찾아온다 ("너도 이제 열일곱이지? 내일 같이 사냥 갈래?")
//   +1시간  어르신이 옛이야기·노래를 들려준다 (배운 것 +1)
//   +2.5시간 족장이 부른다 → 질문: 무엇을 맡을까 (사냥 · 아이 돌보기 · 열매 모으기 · 혼자 궁리)
//   +4.5시간 사건 → 질문: 이웃 부족 사냥꾼이 사냥터에 들어왔다 / 마을 근처에 멧돼지가 나타났다
//   +7시간  모닥불 가에서 누군가와 눈이 마주친다 (설렘 — '마음을 전해 봐' 속삭임이 생긴다)
//   +10시간 첫날이 저문다 — 하루 정리
//  첫날엔: 덤 속삭임 둘, 속삭임이 두 배 빨리 차고, 속삭인 일을 일·학교보다 먼저 해 보고, 설레서 잠이 늦게 든다.
import { clamp, pick, rand, chance, ageOf, ga, neun, reul, wa, fixJosa } from './util.js';
import { remember, think, feel, lifeEvent } from './ann.js';
import { rel, updateKind, attraction } from './social.js';
import { consult } from './dilemma.js';
import { makeCreation, KINDS } from './culture.js';
import { tribeOfA, tribeLabel, chiefOfTribe } from './tribes.js';
import { giveWhisper } from './whisper.js';

export const FD_LEN = 600;   // 첫날: 게임 10시간 (현실 25분)

const STEPS = [
  { at: 15, k: 'peer', label: '동무가 찾아온다' },
  { at: 60, k: 'elder', label: '어르신의 옛이야기' },
  { at: 150, k: 'chief', label: '족장의 부름' },
  { at: 270, k: 'trouble', label: '뜻밖의 일' },
  { at: 420, k: 'fire', label: '모닥불 가에서' },
  { at: FD_LEN, k: 'end', label: '첫날이 저문다' },
];

/** 열일곱 살로 막 들어왔을 때 */
export function startFirstDay(world, p, a) {
  a.fday = { at: Math.round(world.clock), step: 0, log: [], p: p.id };   // (a.fd 는 먹는 것 — food.js)
  a.nd.energy = Math.max(a.nd.energy, 92);
  giveWhisper(p, 2);
  p.wh.fastUntil = Math.round(world.clock + FD_LEN);
}
export const inFirstDay = (world, a) => !!(a?.fday && a.fday.step < STEPS.length && world.clock - a.fday.at < FD_LEN + 240);

/** 게임 5분마다 */
export function firstDayTick(world) {
  for (const p of Object.values(world.players)) {
    const a = world.mainAnn(p);
    const fd = a?.fday;
    if (!fd || fd.step >= STEPS.length || !a.alive) continue;
    const st = STEPS[fd.step];
    if (world.clock - fd.at < st.at) continue;
    // 다른 질문을 기다리는 중이면 질문하는 단계는 조금 미룬다 (최대 2시간)
    if ((st.k === 'chief' || st.k === 'trouble') && a.ask && world.clock - fd.at < st.at + 120) continue;
    let r = null;
    try { r = BEAT[st.k](world, p, a); } catch (e) { r = null; }
    fd.log.push({ k: st.k, label: st.label, text: r ? fixJosa(r) : null, t: Math.round(world.clock) });
    fd.step++;
    world.dirtyDetail.add(a.id);
  }
}

const note = (world, p, a, text, icon, lvl = 2) => world.pushNote(p, { t: Math.round(world.clock), ann: a.id, name: a.name, text: fixJosa(text), icon, lvl, fd: true });
const here = (world, a, f) => world.residents(a.sid).filter(b => b.id !== a.id && b.alive && !b.travel && f(b));
function bond(world, a, b, aff, fam) {
  for (const [x, y, k] of [[a, b, 1], [b, a, 0.8]]) { const r = rel(x, y); r.a = clamp(r.a + aff * k, -100, 100); r.f = clamp(r.f + fam); r.last = Math.round(world.clock); }
  updateKind(world, a, b); updateKind(world, b, a);
}

const BEAT = {
  // 동무가 먼저 찾아온다
  peer(world, p, a) {
    const age = ageOf(a, world.clock);
    const known = Object.keys(a.rels).map(Number).map(id => world.anns.get(id)).filter(b => b?.alive && b.sid === a.sid && !b.owner && Math.abs(ageOf(b, world.clock) - age) <= 4 && !a.parents.includes(b.id) && a.rels[b.id]?.k !== 'sibling');
    const b = known.sort((x, y) => (a.rels[y.id].a || 0) - (a.rels[x.id].a || 0))[0] || pick(here(world, a, x => !x.owner && Math.abs(ageOf(x, world.clock) - age) <= 4 && !a.parents.includes(x.id)));
    if (!b) return null;
    const c = world.countries[a.country];
    const plan = c.era <= 1 ? pick(['내일 같이 사냥 갈래?', '강가에 물고기 잡으러 가자.', '저 언덕 너머에 산딸기가 잔뜩 열렸대.']) : pick(['장터 구경 갈래?', '저녁에 같이 놀자.']);
    const line = `${ga(b.name)} 먼저 찾아왔다 — "너도 이제 열일곱이지? ${plan}"`;
    bond(world, a, b, 14, 12);
    world.chatter(b, a, `${b.name}: "${a.name}! 너도 이제 열일곱이지? ${plan}"`);
    remember(world, a, `${ga(b.name)} 찾아와 ${plan.replace(/[?.]$/, '')}자고 했다`, 5, 0.6, [b.id], 'friend');
    think(world, a, pick([`${b.name}… 역시 내 동무다.`, '혼자가 아니라서 다행이다.']));
    feel(a, 8, '반가움', b.name);
    note(world, p, a, `첫날 — ${line}`, '🤝');
    return line;
  },
  // 어르신이 옛이야기·노래를 들려준다
  elder(world, p, a) {
    const elders = here(world, a, b => ageOf(b, world.clock) >= 45 && !b.owner);
    const e = elders.sort((x, y) => (y.made?.length || 0) - (x.made?.length || 0))[0] || pick(here(world, a, b => ageOf(b, world.clock) >= 30 && !b.owner));
    if (!e) return null;
    // 그 어르신이 아는 것 중 내 앤이 모르는 것, 없으면 지어서
    let cr = (e.cre || []).map(id => world.creations?.get(id)).find(c => c && !(a.cre || []).includes(c.id) && (c.kind === 'story' || c.kind === 'song' || c.kind === 'saying'));
    if (!cr) { const m = makeCreation(world, e, pick(['story', 'song'])); cr = m && world.creations.get(m.id); }
    if (!cr) return null;
    a.cre = a.cre || [];
    if (!a.cre.includes(cr.id)) { a.cre.push(cr.id); a.lrn = (a.lrn || 0) + 1; cr.n++; }
    const K = KINDS[cr.kind];
    const who = e.gender === 'F' ? '할머니' : '할아버지';
    const line = `${e.name} ${who}가 ${K.name} '${cr.name}'을(를) 들려주었다`;
    bond(world, a, e, 8, 8);
    remember(world, a, line, 5, 0.6, [e.id], 'art');
    think(world, a, cr.kind === 'song' ? `'${cr.name}'… 자꾸 흥얼거리게 된다.` : `'${cr.name}'. 언젠가 나도 이런 이야기를 지어 보고 싶다.`);
    a.insp = Math.min(4, (a.insp || 0) + 1);
    note(world, p, a, `첫날 — ${line} (영감 +1)`, K.icon);
    return line;
  },
  // 족장이 부른다 → 무엇을 맡을까
  chief(world, p, a) {
    const t = tribeOfA(world, a);
    const L = t ? chiefOfTribe(world, t) : null;
    if (consult(world, a, 'first_task', { chief: L?.id ?? null })) {
      note(world, p, a, `첫날 — ${L ? `족장 ${ga(L.name)}` : '마을 어른들이'} 불렀다. 무엇을 맡을지 물어 오고 있어요`, '👑');
      return `${L ? `족장 ${ga(L.name)}` : '마을 어른들이'} 불렀다`;
    }
    // 묻지 못하면(묻지 않기 설정 등) 앤이 스스로
    if (L) bond(world, a, L, 6, 6);
    a.rep = clamp(a.rep + 3, -100, 100);
    return `${L ? `족장 ${ga(L.name)}` : '마을 어른들이'} 불러 일을 맡겼다`;
  },
  // 뜻밖의 일 → 어떻게 할까
  trouble(world, p, a) {
    const c = world.countries[a.country];
    const t = tribeOfA(world, a);
    const foe = t && !c.nation ? Object.values(c.tribes || {}).filter(x => x && !x.gone && x.id !== t.id).sort((x, y) => (t.rel?.[x.id] ?? 0) - (t.rel?.[y.id] ?? 0))[0] : null;
    const kind = foe && chance(0.6) ? 'tribe' : 'beast';
    const beast = pick(['멧돼지', '늑대 떼', '곰', '성난 들소']);
    if (consult(world, a, 'first_trouble', { kind, foe: foe?.id ?? null, beast })) {
      note(world, p, a, `첫날 — ${kind === 'tribe' ? `${tribeLabel(foe)} 사냥꾼들이 우리 사냥터에 들어왔다!` : `마을 근처에 ${ga(beast)} 나타났다!`} 어떻게 할지 묻고 있어요`, kind === 'tribe' ? '⚔️' : '🐗');
      return kind === 'tribe' ? `${tribeLabel(foe)} 사냥꾼들이 사냥터에 들어왔다` : `마을 근처에 ${ga(beast)} 나타났다`;
    }
    return null;
  },
  // 모닥불 가에서 눈이 마주친다
  fire(world, p, a) {
    const age = ageOf(a, world.clock);
    const pool = here(world, a, b => !b.spouse && !b.partner && Math.abs(ageOf(b, world.clock) - age) <= 5 && attraction(world, a, b) > 0);
    const b = pool.sort((x, y) => attraction(world, a, y) - attraction(world, a, x))[0];
    const fire = world.campfireOf(world.settlements.get(a.sid));
    a.nd.social = clamp(a.nd.social + 20); a.nd.fun = clamp(a.nd.fun + 15);
    if (b && !a.partner && !a.spouse) {
      const r = rel(a, b), rb = rel(b, a);
      r.r = clamp((r.r || 0) + 32); rb.r = clamp((rb.r || 0) + 14); r.f = clamp(r.f + 6); rb.f = clamp(rb.f + 6);
      updateKind(world, a, b); updateKind(world, b, a);
      const line = `${fire ? '모닥불' : '달빛'} 너머로 ${wa(b.name)} 눈이 마주쳤다… 자꾸 생각난다`;
      remember(world, a, line, 6, 0.7, [b.id], 'love');
      think(world, a, pick([`${b.name}… 왜 자꾸 눈이 가지?`, '가슴이 두근거린다. 이게 뭐지?']));
      feel(a, 10, '설렘', b.name);
      note(world, p, a, `첫날 — ${line} (속삭임에 '마음을 전해 봐'가 생겼어요)`, '💕');
      return line;
    }
    const line = `${fire ? '모닥불 가에' : '밤하늘 아래'} 온 마을이 모였다. 사람들이 ${a.name}의 이름을 불러 주었다`;
    a.rep = clamp(a.rep + 3, -100, 100);
    remember(world, a, line, 5, 0.6, [], 'event');
    note(world, p, a, `첫날 — ${line}`, '🔥');
    return line;
  },
  // 첫날 정리
  end(world, p, a) {
    let friends = 0;
    for (const id in a.rels) if (['friend', 'best'].includes(a.rels[id].k)) friends++;
    const stars = p.ch?.stars || 0;
    const line = `첫날이 저물었다 — 친구 ${friends}명 · 배운 것 ${(a.cre || []).length}가지 · 별 ${stars}개. 이제부터 앤은 스스로 살아가요. 속삭임으로 이끌어 보세요`;
    lifeEvent(world, a, '첫날이 저물었다', '🌙');
    note(world, p, a, line, '🌙', 2);
    return line;
  },
};

/** 화면에 보낼 첫날 진행 */
export function firstDayOut(world, a) {
  const fd = a?.fday;
  if (!fd || fd.step >= STEPS.length) return null;
  const nx = STEPS[fd.step];
  return {
    step: fd.step, total: STEPS.length,
    done: fd.log.map(l => ({ label: l.label, text: l.text })),
    next: nx ? { label: nx.label, inMin: Math.max(0, Math.round(fd.at + nx.at - world.clock)) } : null,
  };
}
