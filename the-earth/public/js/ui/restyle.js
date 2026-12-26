// 꾸미기: 살고 있는 내 앤의 머리 모양과 좋아하는 색을 바꾼다 (언제든, 공짜). 고르는 대로 초상에 바로 보인다.
import { api } from '../net.js';
import { Portrait } from './portrait.js';
import { styleHTML } from './creator.js';

const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

/** a: 상태에 담긴 내 앤, age: 나이, era: 나라의 시대 */
export function restyle({ a, age, era, serverId, token, sound, toast, onDone }) {
  if (document.getElementById('restyle')) return;
  const lk = a.lk || {}, sty = { hs: lk.hs || null, c: lk.c ?? null }, el = document.createElement('div');
  el.id = 'restyle'; el.className = 'modal';
  el.innerHTML = `<div class="modal-box rs-box" role="dialog" aria-label="내 앤 꾸미기"><div class="cr-stage"><canvas class="cr-cv" aria-label="내 앤의 모습"></canvas><h3>${esc(a.n)}</h3></div>
    <div class="cr-sec"><h4>머리와 좋아하는 색</h4><div class="rs-pick">${styleHTML(a.g, sty.hs, sty.c)}</div><p class="sub small">옷과 장신구에 이 색이 들어가요. 일할 때와 겨울에는 그때 입는 옷을 입어요.</p></div>
    <div class="acts"><button class="btn ghost" data-r="no">그만두기</button><button class="btn primary" data-r="ok">이대로 할래요</button></div></div>`;
  document.body.append(el);
  let pt = null; try { pt = new Portrait(el.querySelector('canvas')); } catch (e) { console.warn(e); }
  const show = () => pt?.set({ id: a.id, g: a.g, ...lk, hs: sty.hs, c: sty.c, age, era });
  const close = () => { pt?.close(); el.remove(); removeEventListener('keydown', key); };
  const key = e => { if (e.key === 'Escape') close(); };
  addEventListener('keydown', key); show();
  el.onclick = async e => {
    if (e.target === el) return close();
    const hs = e.target.closest('[data-hs]'), c = e.target.closest('[data-col]'), r = e.target.closest('[data-r]')?.dataset.r;
    if (hs || c) {
      if (hs) sty.hs = hs.dataset.hs; else sty.c = +c.dataset.col;
      el.querySelectorAll(hs ? '[data-hs]' : '[data-col]').forEach(x => x.classList.toggle('on', x === (hs || c)));
      sound?.sfx('click'); show(); pt?.wave();
    }
    if (r === 'no') close();
    if (r === 'ok') {
      const b = e.target.closest('button'); b.disabled = true;
      try { const res = await api(`/api/servers/${serverId}/style`, { token, ...sty }); sound?.sfx('note'); close(); onDone?.(res.ann); toast?.('새 모습이 마음에 든대요!'); }
      catch (err) { b.disabled = false; toast?.(err.message); }
    }
  };
}
