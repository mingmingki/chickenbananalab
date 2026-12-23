// 나랏일의 그림: 자원 아홉 가지와 작전 카드 셋. 화면의 다른 아이콘(glyphs.js)과 같은 굵기의 선 그림이다.
// 말·소금·쇠·금·향료·석탄·석유는 직접 그렸고, 활은 Lucide(ISC License) 그림이다.
import { GLYPHS } from './glyphs.js';
import { RES, CARDS } from '../shared/realm.js';

const ART = {
  grain: GLYPHS.wheat,
  wood: GLYPHS['tree-pine'],
  salt: '<path d="m12 3 7 4v7l-7 4-7-4V7z"/><path d="m5 7 7 4 7-4M12 11v7"/><path d="M3 21h.01M8 21h.01M13 21h.01M18 21h.01"/>',
  horse: '<path d="M7 21h11v-2.2l-1.600-1.600c1.700-3.200 1.800-6.600.500-9.200C15.600 5.400 13.200 4 10.400 3.600L9 2 8 4.500C6.200 5.600 5.300 7.500 4.600 10l-1 2.300a1.500 1.500 0 0 0 .8 1.900l1 .4c1.700.3 2.700-1.200 4.900-1.200-.2 2-2.300 3.200-3 5.600z"/><path d="M9.300 8.200h.01"/>',
  iron: '<path d="M7 6h14v2.500c0 2.200-2.600 3.500-5 3.500h-1.500c0 2.200.8 3.300 2.500 4.300V19H7v-2.700c1.700-1 2.500-2.100 2.500-4.300C6 12 3 10 3 7.500h4z"/>',
  gold: '<path d="M8.700 5h6.600l1.900 5.500H6.800z"/><path d="M4.200 13.500h5.400l1.900 5.500H2.300z"/><path d="M14.400 13.500h5.400l1.900 5.500h-9.200z"/>',
  spice: '<path d="M16 7.500c2 0 3.500 1.200 3.500 3.500C19.500 16.300 13 21 4 20.500c5-1 7.500-3.500 8.300-6.800.6-2.700.9-6.200 3.700-6.200z"/><path d="M16.500 7.500c0-2.200.8-3.600 2.800-4.200"/>',
  coal: '<path d="m3.500 14.500 3-7L12.500 4l6 3.500 2 6.500-4 5.500h-9z"/><path d="m6.500 7.500 5.500 4 6.500-4M12 11.500l-1.500 8M12 11.500l8.500 2.500"/>',
  oil: '<path d="M12 2.800s6.500 6.600 6.500 11.700a6.500 6.500 0 0 1-13 0C5.500 9.400 12 2.800 12 2.800z"/><path d="M8.800 14.700a3.200 3.200 0 0 0 3.200 3.200"/>',
};
const CARD_ART = {
  charge: GLYPHS.swords,
  bow: '<path d="M17 3h4v4"/><path d="M18.575 11.082a13 13 0 0 1 1.048 9.027 1.17 1.17 0 0 1-1.914.597L14 17"/><path d="M7 10 3.29 6.29a1.17 1.17 0 0 1 .6-1.91 13 13 0 0 1 9.03 1.05"/><path d="M7 14a1.700 1.700 0 0 0-1.207.500l-2.646 2.646A.5.5 0 0 0 3.500 18H5a1 1 0 0 1 1 1v1.500a.5.5 0 0 0 .854.354L9.500 18.207A1.700 1.700 0 0 0 10 17v-2a1 1 0 0 0-1-1z"/><path d="M9.707 14.293 21 3"/>',
  shield: GLYPHS.shield,
};
const svg = b => `<svg class="gl" viewBox="0 0 24 24" aria-hidden="true">${b}</svg>`;
export const resIcon = k => svg(ART[k] || GLYPHS.gem);
/** 자원의 색 동그라미 + 그림 */
export const resBadge = (k, cls = '') => `<span class="rl-res ${cls}" style="--rc:${RES[k].color}" title="${RES[k].n}">${resIcon(k)}</span>`;
export const cardIcon = k => svg(CARD_ART[k]);
/** 작전 카드 한 장 (k 가 없으면 빈 자리) */
export const cardFace = (k, cls = '') => (k ? `<span class="rl-card ${cls}" style="--cc:${CARDS[k].color}">${cardIcon(k)}<b>${CARDS[k].n}</b></span>` : `<span class="rl-card empty ${cls}"><b>?</b></span>`);
