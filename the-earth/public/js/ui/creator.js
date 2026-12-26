// 앤 만들기: 어떤 사람인지 고르고(성격 여섯 가지), 머리 모양과 좋아하는 색을 정한다.
// 더 만지고 싶은 사람은 '자세히'에서 성격(Big Five)·능력(총 300점)·야망을 하나씩 정한다. 시작한 뒤에는 조종할 수 없다 (갈림길에서 조언만).
import { api } from '../net.js';
import { josa } from './josa.js';
import { Portrait } from './portrait.js';
import { FAV } from '../scene/people.js';

const TRAITS = [
  ['O', '개방성', '호기심·상상력', '익숙한 것이 좋음', '새로운 것에 끌림'],
  ['C', '성실성', '책임감·계획성', '즉흥적', '꼼꼼하고 부지런함'],
  ['E', '외향성', '사교성·활력', '혼자가 편함', '사람들 속에서 빛남'],
  ['A', '친화성', '공감·배려', '경쟁적·냉정', '다정하고 너그러움'],
  ['N', '신경성', '불안·예민함', '태연하고 침착', '감정의 기복이 큼'],
];
const ABILS = [['int', '지능'], ['ath', '운동신경'], ['cre', '창의성'], ['cha', '매력'], ['hea', '건강']];
export const BUDGET = 300;
// 어떤 사람인가: [열쇠, 그림, 이름, 한마디, 성격 O C E A N, 능력 int ath cre cha hea, 야망]
const KINDS = [
  ['warm', '🌷', '다정한 사람', '고민을 잘 들어주고 친구가 많아요', [50, 55, 66, 86, 42], [52, 45, 55, 86, 62], 38],
  ['bold', '🔥', '야심가', '족장, 부자, 나라까지 — 꿈이 커요', [56, 68, 72, 34, 42], [66, 52, 40, 84, 58], 92],
  ['curious', '🔎', '호기심쟁이', '불도 바퀴도 이 사람이 알아낼지 몰라요', [91, 52, 42, 56, 44], [92, 40, 74, 40, 54], 62],
  ['artist', '🎨', '예술가', '노래와 이야기를 짓고 마음이 섬세해요', [86, 36, 44, 62, 72], [54, 38, 93, 62, 53], 52],
  ['brave', '🏹', '모험가', '튼튼하고 겁이 없어요. 새 땅을 찾아다녀요', [74, 42, 64, 48, 18], [42, 92, 38, 48, 80], 60],
  ['steady', '🔨', '성실한 일꾼', '맡은 일은 끝까지, 손끝이 야무져요', [36, 92, 40, 64, 30], [58, 60, 62, 48, 72], 48],
];
const HAIR_F = [['bangs', '앞머리'], ['long', '긴 머리'], ['bob', '단발'], ['pony', '묶은 머리'], ['braid', '땋은 머리'], ['bun', '올림머리'], ['curly', '곱슬'], ['wild', '부스스']];
const HAIR_M = [['short', '짧은 머리'], ['side', '넘긴 머리'], ['crop', '아주 짧게'], ['curly', '곱슬'], ['wild', '부스스'], ['long', '긴 머리'], ['braid', '땋은 머리'], ['sangtu', '상투']];
const FAV_N = ['산호', '노랑', '박하', '하늘', '보라', '분홍', '하양', '먹'];
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const any = a => a[Math.floor(Math.random() * a.length)], near = (v, sd = 7) => Math.max(5, Math.min(95, Math.round(v + (Math.random() - 0.5) * 2 * sd)));

/** 머리 모양과 색을 고르는 칸 (앤 만들기와 꾸미기가 함께 쓴다) */
export const styleHTML = (g, hs, c) => `<div class="pk-row" role="group" aria-label="머리 모양">${(g === 'F' ? HAIR_F : HAIR_M).map(([k, n]) => `<button data-hs="${k}" class="${k === hs ? 'on' : ''}">${n}</button>`).join('')}</div>
  <div class="pk-cols" role="group" aria-label="좋아하는 색">${FAV.map((x, i) => `<button data-col="${i}" class="${i === c ? 'on' : ''}" style="--pc:${x}" aria-label="${FAV_N[i]}"></button>`).join('')}</div>`;
export const randomStyle = g => ({ hs: any((g === 'F' ? HAIR_F : HAIR_M).slice(0, 6))[0], c: Math.floor(Math.random() * 6) });

export class Creator {
  constructor(root, opts) {
    this.root = root;
    this.opts = opts; // { culture, countryName, room, mode, families, village, mine, look, era }
    this.anns = [];
  }
  get a() { return this.anns[0]; }

  async randomAnn(gender) {
    const g = gender || (Math.random() < 0.5 ? 'M' : 'F');
    const a = { name: await this.randomName(g), gender: g, age: 18 + Math.floor(Math.random() * 10), start: this.a?.start || 'youth', sty: randomStyle(g) };
    this.setKind(a, any(KINDS)[0]);
    return a;
  }
  async randomName(g) {
    try { const r = await api(`/api/random-name?culture=${this.opts.culture}&gender=${g}`); return this.opts.mode === 'baby' && r.given || r.name; } catch { return g === 'M' ? '앤' : '안나'; }
  }
  /** 고른 성격대로 (사람마다 조금씩 다르게) */
  setKind(a, k) {
    const K = KINDS.find(x => x[0] === k);
    a.kind = k; a.ambition = near(K[6]);
    a.traits = Object.fromEntries(TRAITS.map((t, i) => [t[0], near(K[4][i])]));
    const ab = K[5].map(v => near(v, 5)), sum = ab.reduce((s, v) => s + v, 0);
    a.abilities = Object.fromEntries(ABILS.map(([x], i) => [x, Math.max(10, Math.min(95, Math.floor(ab[i] * BUDGET / sum)))]));
  }

  async open() {
    if (!this.anns.length) this.anns.push(await this.randomAnn());
    this.render();
  }
  close() { this.pt?.close(); this.pt = null; }
  async shuffle() { this.anns[0] = await this.randomAnn(this.a?.gender); this.render(); this.pt?.wave(); }

  show() {
    const a = this.a, baby = this.opts.mode === 'baby' && a.start === 'baby';
    this.pt?.set({ g: a.gender, ...a.sty, ...(this.opts.look || { skin: '#e9c5a2', hair: '#2b2018' }), age: baby ? 0.8 : this.opts.mode === 'baby' ? 17 : a.age, era: this.opts.era || 0 });
  }
  render() {
    const ed = this.root.querySelector('#editor'), a = this.a, o = this.opts, fam = o.mode === 'baby';
    this.root.querySelector('#creator-country').textContent = o.countryName;
    // 초상은 다시 그리지 않고 그대로 옮겨 단다 (그림판을 새로 만들면 깜빡인다)
    const old = this.cv; if (!old) { this.cv = document.createElement('canvas'); this.cv.className = 'cr-cv'; this.cv.setAttribute('aria-label', '내 앤의 모습. 누르면 손을 흔듭니다'); }
    const wide = ed.querySelector('details')?.open, top = ed.scrollTop;
    ed.innerHTML = `<div class="cr-stage"><div class="cr-id">
        <label class="cr-name"><input data-f="name" maxlength="20" value="${esc(a.name)}" aria-label="${fam ? '이름 (성은 태어난 집을 따라요)' : '이름'}"><button data-act="rand-name" class="btn small icon-only" title="다른 이름" aria-label="다른 이름">🎲</button></label>
        ${fam ? '<p class="cr-sur">성은 태어난 집을 따라요</p>' : ''}
        <div class="seg"><button data-g="F" class="${a.gender === 'F' ? 'on' : ''}">여자</button><button data-g="M" class="${a.gender === 'M' ? 'on' : ''}">남자</button></div>
        ${fam ? `<div class="seg"><button data-start="youth" class="${a.start !== 'baby' ? 'on' : ''}">열일곱 살</button><button data-start="baby" class="${a.start === 'baby' ? 'on' : ''}">아기부터</button></div>` : `<p class="sub small">${a.age}세 개척자로 도착해요</p>`}
      </div></div>
      <div class="cr-sec"><h4>어떤 사람인가요?</h4><div class="cr-kinds">${KINDS.map(([k, ic, n, d]) => `<button data-kind="${k}" class="${k === a.kind ? 'on' : ''}"><i>${ic}</i><b>${n}</b><small>${d}</small></button>`).join('')}</div>
        <div class="cr-say">${this.describe(a)}</div></div>
      <div class="cr-sec"><h4>머리와 좋아하는 색</h4>${styleHTML(a.gender, a.sty.hs, a.sty.c)}</div>
      <p class="cr-note">${this.note()}</p>
      <details class="cr-more" ${wide ? 'open' : ''}><summary>성격과 능력을 하나씩 정하기</summary>
        ${fam ? '' : `<div class="slider"><span class="lab">나이</span><input type="range" min="16" max="45" value="${a.age}" data-f="age"><b>${a.age}</b></div>`}
        <div class="slider"><span class="lab">야망<small>꿈의 크기</small></span><input type="range" min="1" max="100" value="${a.ambition}" data-f="ambition"><b>${a.ambition}</b></div>
        <h4>능력 <em></em></h4>
        ${ABILS.map(([k, n]) => `<div class="slider"><span class="lab">${n}</span><input type="range" min="1" max="100" value="${a.abilities[k]}" data-ab="${k}"><b>${a.abilities[k]}</b></div>`).join('')}
        <h4>성격</h4>
        ${TRAITS.map(([k, n, d, lo, hi]) => `<div class="slider"><span class="lab">${n}<small>${a.traits[k] < 35 ? lo : a.traits[k] > 65 ? hi : d}</small></span><input type="range" min="1" max="100" value="${a.traits[k]}" data-tr="${k}"><b>${a.traits[k]}</b></div>`).join('')}
      </details>`;
    ed.querySelector('.cr-stage').prepend(this.cv);
    ed.scrollTop = top;
    if (!this.pt) { try { this.pt = new Portrait(this.cv); } catch (e) { console.warn(e); this.cv.remove(); } }
    this.show();
    const sum = () => { const n = ABILS.reduce((s, [k]) => s + a.abilities[k], 0), em = ed.querySelector('h4 em'); em.textContent = `${n} / ${BUDGET}점`; em.classList.toggle('over', n > BUDGET); };
    sum();
    ed.oninput = e => {
      const t = e.target;
      if (t.dataset.f === 'name') { a.name = t.value; a.named = true; return this.say(); }
      if (t.dataset.f) a[t.dataset.f] = +t.value;
      if (t.dataset.tr) a.traits[t.dataset.tr] = +t.value;
      if (t.dataset.ab) {
        const others = ABILS.reduce((s, [k]) => s + (k === t.dataset.ab ? 0 : a.abilities[k]), 0);
        a.abilities[t.dataset.ab] = Math.max(1, Math.min(+t.value, BUDGET - others)); t.value = a.abilities[t.dataset.ab];
      }
      // 끌던 손잡이가 끊기지 않도록 필요한 곳만 고친다
      t.nextElementSibling.textContent = t.value;
      if (t.dataset.tr) { const T = TRAITS.find(x => x[0] === t.dataset.tr), v = a.traits[T[0]]; t.previousElementSibling.querySelector('small').textContent = v < 35 ? T[3] : v > 65 ? T[4] : T[2]; }
      if (!t.dataset.f) { a.kind = null; ed.querySelector('.cr-kinds .on')?.classList.remove('on'); }
      sum(); this.say();
    };
    ed.onclick = async e => {
      const q = s => e.target.closest(s), pick = (el, sel) => { ed.querySelectorAll(sel).forEach(x => x.classList.toggle('on', x === el)); };
      const g = q('[data-g]'), st = q('[data-start]'), kd = q('[data-kind]'), hs = q('[data-hs]'), c = q('[data-col]');
      if (g && a.gender !== g.dataset.g) { a.gender = g.dataset.g; a.sty = { ...randomStyle(a.gender), c: a.sty.c }; if (!a.named) a.name = await this.randomName(a.gender); this.render(); this.pt?.wave(); }
      else if (st) { a.start = st.dataset.start; this.render(); }
      else if (kd) { this.setKind(a, kd.dataset.kind); this.render(); this.pt?.wave(); }
      else if (hs) { a.sty.hs = hs.dataset.hs; pick(hs, '[data-hs]'); this.show(); this.pt?.wave(); }
      else if (c) { a.sty.c = +c.dataset.col; pick(c, '[data-col]'); this.show(); this.pt?.wave(); }
      else if (q('[data-act=rand-name]')) { a.name = await this.randomName(a.gender); a.named = false; ed.querySelector('[data-f=name]').value = a.name; this.say(); }
    };
  }
  say() { this.root.querySelector('.cr-say').innerHTML = this.describe(this.a); }
  /** 이 땅에서는 어떻게 시작하는지 한두 줄로 */
  note() {
    const o = this.opts, a = this.a, how = a.start === 'baby' ? '갓난아기로 태어나요. 스스로 무언가를 하기까지 현실로 며칠 걸려요.' : '열일곱 살, 이제 막 자기 인생을 고를 나이예요.';
    if (o.mode !== 'baby') return `${esc(o.countryName)}에는 아직 가정이 없어요. 산과 강과 숲뿐인 땅에서 먹을 것과 쉴 곳을 찾는 것부터 시작해요.`;
    const where = o.village ? '아직 불도 돌도끼도 모르는 원시 부족의 한 가정에서 자랐어요.' : o.mine ? `예전 내 앤이 꾸린 집(${o.mine}곳)의 아이로 이어질 때가 많아요.` : `${esc(o.countryName)}에 사는 가정 ${o.families}곳 중 한 집의 아이예요.`;
    return `${where} ${how} 얼굴빛도 집안을 닮아요.`;
  }

  /** 서버의 가치관 공식과 같은 방식으로 꿈을 미리 짐작 */
  describe(a) {
    const { O, C, E, A, N } = a.traits, { int, ath, cre, cha } = a.abilities, amb = a.ambition;
    const v = {
      '행복한 가정': 25 + A * 0.35 + (100 - O) * 0.1 + (100 - amb) * 0.1, '부자': amb * 0.45 + (100 - A) * 0.15 + C * 0.1 + 6,
      '위대한 발견': O * 0.35 + int * 0.4, '나라의 지도자': amb * 0.5 + cha * 0.2 + (100 - A) * 0.15, '걸작 남기기': cre * 0.5 + O * 0.25,
      '새 땅 개척': O * 0.35 + ath * 0.15 + (100 - N) * 0.2, '최고의 운동선수': ath * 0.6 + E * 0.1, '사랑받는 사람': A * 0.35 + E * 0.35, '최고의 장인': C * 0.45 + amb * 0.2,
    };
    const top = Object.entries(v).sort((x, y) => y[1] - x[1]).slice(0, 2).map(x => x[0]), lines = [];
    if (E > 65) lines.push('사람을 만나야 힘이 나고'); else if (E < 35) lines.push('혼자만의 시간이 소중하고');
    if (C > 65) lines.push('맡은 일은 끝까지 해내고'); else if (C < 35) lines.push('그날 기분 따라 움직이고');
    if (N > 65) lines.push('작은 일에도 마음이 흔들리고'); else if (N < 35) lines.push('웬만한 일엔 흔들리지 않고');
    if (A > 65) lines.push('남의 고민을 잘 들어주고'); else if (A < 35) lines.push('싸움을 피하지 않고');
    if (O > 65) lines.push('늘 새로운 걸 궁금해하고');
    const nm = josa(a.name || '이 앤', '은/는'), dream = josa(top.join(' · '), '을/를');
    return `<b>${esc(nm.slice(0, -1))}</b>${nm.slice(-1)} ${lines.length ? lines.slice(0, 2).join(', ') + ', ' : ''}아마 <b>${esc(dream.slice(0, -1))}</b>${dream.slice(-1)} 꿈꿀 거예요.`;
  }
}
