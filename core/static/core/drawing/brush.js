/* ABCHICKEND DRAWING 웹판 - 붓 42개, 선을 점으로 바꾸는 계산, 도형 알아보기, 안내선, 색.
   크기는 모두 짧은 변이 2048점인 종이를 기준으로 한다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {};

  // 붓 끝: 0 둥근, 1 부드러운, 2 납작, 3 털, 4 거친, 5 튀긴, 6 잎, 7 별, 8 거품, 9 빗금, 10 망점, 11 네모, 12 내 그림
  var PLAIN = {tip: 0, size: 20, opacity: 1, hardness: 0.95, spacing: 0.06, flow: 1, build: false, sizeBy: 0, flowBy: 0, tilt: 0, grain: 0, grainScale: 4, scatter: 0, squash: 1, angle: 0, follow: false, turn: 0, vary: 0, smooth: 0.25, hue: 0, shade: 0, drift: 0, speck: 0, light: 0, stamp: null};
  AB.brushes = [
    ['Pencil', '연필', 'sketch', {tip: 4, size: 12, hardness: 0.6, spacing: 0.14, flow: 0.55, build: true, sizeBy: 0.35, flowBy: 0.8, tilt: 1, grain: 0.75, grainScale: 3, smooth: 0.15}],
    ['Soft pencil', '부드러운 연필', 'sketch', {tip: 4, size: 26, hardness: 0.4, spacing: 0.1, flow: 0.4, build: true, sizeBy: 0.4, flowBy: 0.9, tilt: 1, grain: 0.85, grainScale: 4, smooth: 0.15}],
    ['Mechanical pencil', '샤프', 'sketch', {size: 5, hardness: 0.7, spacing: 0.1, flow: 0.8, sizeBy: 0.15, flowBy: 0.7, grain: 0.4, grainScale: 2, smooth: 0.15}],
    ['Charcoal', '목탄', 'sketch', {tip: 4, size: 70, spacing: 0.09, flow: 0.35, build: true, sizeBy: 0.3, flowBy: 0.9, tilt: 0.8, grain: 1, grainScale: 6, turn: 1, smooth: 0.1}],
    ['Chalk', '분필', 'sketch', {tip: 4, size: 48, spacing: 0.1, flow: 0.7, build: true, sizeBy: 0.2, flowBy: 0.5, grain: 0.9, grainScale: 5, turn: 1, smooth: 0.1}],
    ['Crayon', '크레용', 'sketch', {size: 34, hardness: 0.75, spacing: 0.08, flow: 0.8, sizeBy: 0.15, flowBy: 0.5, grain: 1, grainScale: 7, smooth: 0.15}],
    ['Pastel', '파스텔', 'sketch', {tip: 4, size: 80, spacing: 0.07, flow: 0.45, build: true, sizeBy: 0.2, flowBy: 0.6, tilt: 0.6, grain: 0.7, grainScale: 5, turn: 1, smooth: 0.1, shade: 0.12}],
    ['Hatching', '빗금', 'sketch', {tip: 9, size: 120, spacing: 0.05, flow: 0.9, sizeBy: 0.4, grainScale: 3, smooth: 0.2}],
    ['Fine liner', '가는 펜', 'ink', {size: 8, smooth: 0.4}],
    ['Ink pen', '잉크 펜', 'ink', {size: 18, sizeBy: 0.85, smooth: 0.45}],
    ['Brush pen', '붓펜', 'ink', {size: 44, sizeBy: 1, squash: 0.75, angle: 35, smooth: 0.5}],
    ['Calligraphy', '캘리그래피', 'ink', {tip: 2, size: 36, spacing: 0.03, sizeBy: 0.2, squash: 0.18, angle: 40, smooth: 0.5}],
    ['Marker', '마커', 'ink', {tip: 2, size: 60, opacity: 0.55, spacing: 0.03, squash: 0.45, angle: 60, smooth: 0.3}],
    ['Dry ink', '마른 잉크', 'ink', {size: 24, hardness: 0.9, sizeBy: 0.8, grain: 0.9, grainScale: 9, smooth: 0.4}],
    ['Comic pen', '만화 펜', 'ink', {size: 28, hardness: 0.98, spacing: 0.04, sizeBy: 0.95, smooth: 0.7}],
    ['Pixel pen', '픽셀 펜', 'ink', {tip: 11, size: 16, spacing: 0.25, smooth: 0}],
    ['Dotted line', '점선', 'ink', {size: 18, spacing: 2, smooth: 0.4}],
    ['Halftone', '망점', 'ink', {tip: 10, size: 170, spacing: 0.05, flow: 0.95, sizeBy: 0.3, grainScale: 3.5, smooth: 0.2}],
    ['Flat brush', '납작붓', 'paint', {tip: 3, size: 90, spacing: 0.03, flow: 0.8, sizeBy: 0.25, flowBy: 0.4, squash: 1, follow: true, smooth: 0.3}],
    ['Round brush', '둥근붓', 'paint', {size: 56, hardness: 0.55, spacing: 0.05, flow: 0.9, sizeBy: 0.8, flowBy: 0.3, smooth: 0.3}],
    ['Dry brush', '마른 붓', 'paint', {tip: 3, size: 110, spacing: 0.03, flow: 0.6, sizeBy: 0.2, flowBy: 0.7, grain: 0.9, grainScale: 8, follow: true, smooth: 0.25}],
    ['Gouache', '과슈', 'paint', {size: 80, hardness: 0.85, spacing: 0.05, flow: 0.95, sizeBy: 0.35, grain: 0.35, grainScale: 10, smooth: 0.3}],
    ['Watercolour', '수채', 'paint', {size: 130, opacity: 0.45, hardness: 0.7, spacing: 0.06, flow: 0.5, sizeBy: 0.5, flowBy: 0.6, grain: 0.45, grainScale: 16, vary: 0.15, smooth: 0.3}],
    ['Palette knife', '나이프', 'paint', {tip: 2, size: 120, spacing: 0.02, flow: 0.95, flowBy: 0.2, grain: 0.3, grainScale: 12, squash: 0.12, angle: 90, follow: true, smooth: 0.4}],
    ['Oil paint', '유화', 'paint', {tip: 3, size: 100, spacing: 0.02, flow: 0.95, sizeBy: 0.3, flowBy: 0.2, grain: 0.15, grainScale: 14, follow: true, smooth: 0.35, hue: 0.05, shade: 0.22}],
    ['Sponge', '스펀지', 'paint', {tip: 5, size: 200, spacing: 0.22, flow: 0.55, build: true, flowBy: 0.5, grain: 0.6, grainScale: 9, turn: 1, vary: 0.3, smooth: 0.1}],
    ['Airbrush', '에어브러시', 'spray', {tip: 1, size: 220, spacing: 0.08, flow: 0.12, build: true, flowBy: 0.9, smooth: 0.2}],
    ['Soft glow', '은은한 빛', 'spray', {tip: 1, size: 320, opacity: 0.6, spacing: 0.1, flow: 0.2, sizeBy: 0.4, flowBy: 0.5, smooth: 0.2}],
    ['Spray can', '스프레이', 'spray', {tip: 5, size: 170, spacing: 0.12, flow: 0.5, build: true, flowBy: 0.6, turn: 1, smooth: 0.1}],
    ['Splatter', '물감 튀기기', 'spray', {tip: 5, size: 240, spacing: 0.45, sizeBy: 0.5, scatter: 0.6, turn: 1, vary: 0.8, smooth: 0}],
    ['Foliage', '나뭇잎', 'spray', {tip: 6, size: 60, spacing: 0.35, flow: 0.95, sizeBy: 0.4, scatter: 1.3, turn: 1, vary: 0.6, smooth: 0.1}],
    ['Grass', '풀', 'spray', {tip: 6, size: 110, spacing: 0.1, flow: 0.95, sizeBy: 0.4, scatter: 0.25, squash: 0.16, angle: 90, turn: 0.1, vary: 0.6, smooth: 0.1, shade: 0.3}],
    ['Stars', '별', 'spray', {tip: 7, size: 60, spacing: 1.1, sizeBy: 0.3, scatter: 1.4, turn: 1, vary: 0.75, smooth: 0.1}],
    ['Bubbles', '거품', 'spray', {tip: 8, size: 110, spacing: 0.9, sizeBy: 0.3, scatter: 1.1, vary: 0.75, smooth: 0.1}],
    ['Smoke', '연기', 'spray', {tip: 1, size: 340, spacing: 0.12, flow: 0.1, build: true, sizeBy: 0.2, flowBy: 0.8, grain: 0.75, grainScale: 70, scatter: 0.2, turn: 1, vary: 0.4, smooth: 0.2}],
    ['Confetti', '색종이', 'spray', {size: 34, spacing: 0.9, scatter: 2.6, vary: 0.8, smooth: 0}],
    ['Rainbow', '무지개', 'ink', {size: 40, spacing: 0.04, sizeBy: 0.3, smooth: 0.45, drift: 0.45}],
    ['Rainbow ribbon', '무지개 리본', 'paint', {tip: 2, size: 90, spacing: 0.02, squash: 0.14, angle: 35, smooth: 0.45, drift: 0.25}],
    ['Autumn leaves', '단풍잎', 'spray', {tip: 6, size: 90, spacing: 0.4, sizeBy: 0.3, scatter: 1.4, turn: 1, vary: 0.55, smooth: 0.1, speck: 0.22, light: 0.4}],
    ['Party confetti', '파티 색종이', 'spray', {tip: 11, size: 36, spacing: 0.9, scatter: 2.6, squash: 0.6, turn: 1, vary: 0.6, smooth: 0, speck: 1}],
    ['Fairy lights', '전구 불빛', 'spray', {tip: 1, size: 130, spacing: 0.75, sizeBy: 0.2, scatter: 0.7, vary: 0.7, smooth: 0.1, speck: 0.5, light: 0.3}],
    ['Mixed paint', '섞인 물감', 'paint', {tip: 3, size: 110, spacing: 0.02, flow: 0.9, sizeBy: 0.25, flowBy: 0.2, grain: 0.2, grainScale: 12, follow: true, smooth: 0.3, speck: 0.08, light: 0.35}]
  ].map(function (x) { var b = {id: x[0], ko: x[1], group: x[2]}; for (var k in PLAIN) b[k] = x[3][k] === undefined ? PLAIN[k] : x[3][k]; return b; });
  AB.brushGroups = [['sketch', '스케치'], ['ink', '잉크'], ['paint', '물감'], ['spray', '스프레이 · 무늬'], ['own', '내 브러시']];
  AB.brush = function (id) { return AB.brushes.find(function (b) { return b.id === id; }); };
  AB.copyBrush = function (b) { var o = {id: b.id, ko: b.ko, group: b.group}; for (var k in PLAIN) o[k] = b[k] === undefined ? PLAIN[k] : b[k]; return o; };
  AB.manyInks = function (b) { return b.drift > 0 || b.speck > 0 || b.light > 0; };

  // ---------------------------------------------------------------- 색
  AB.toHSB = function (c) { var r = ((c >> 16) & 255) / 255, g = ((c >> 8) & 255) / 255, b = (c & 255) / 255, x = Math.max(r, g, b), n = Math.min(r, g, b), d = x - n, h = 0; if (d) { if (x === r) h = ((g - b) / d + 6) % 6; else if (x === g) h = (b - r) / d + 2; else h = (r - g) / d + 4; h /= 6; } return {h: h, s: x ? d / x : 0, b: x}; };
  AB.fromHSB = function (h, s, b) { h = (h - Math.floor(h)) * 6; var i = Math.floor(h), f = h - i, p = b * (1 - s), q = b * (1 - s * f), t = b * (1 - s * (1 - f)), c = [[b, t, p], [q, b, p], [p, b, t], [p, q, b], [t, p, b], [b, p, q]][i % 6]; return Math.round(c[0] * 255) << 16 | Math.round(c[1] * 255) << 8 | Math.round(c[2] * 255); };
  AB.hex = function (c) { return '#' + ('000000' + c.toString(16)).slice(-6).toUpperCase(); };
  AB.fromHex = function (t) { t = String(t).replace(/[^0-9a-f]/gi, ''); if (t.length === 3) t = t[0] + t[0] + t[1] + t[1] + t[2] + t[2]; return t.length === 6 ? parseInt(t, 16) : null; };
  // 획마다 조금씩 다른 색
  AB.tint = function (b, c, x, y) { if (!b.hue && !b.shade) return c; var h = AB.toHSB(c); h.h = (h.h + x * b.hue * 0.5 + 1) % 1; h.b = Math.min(1, Math.max(0, h.b + y * b.shade * 0.5)); if (y > 0 && h.b === 1) h.s = Math.max(0, h.s - y * b.shade * 0.4); return AB.fromHSB(h.h, h.s, h.b); };
  AB.palettes = [
    ['기본', [0x000000, 0x4B5563, 0x9CA3AF, 0xFFFFFF, 0xE11D48, 0xF97316, 0xFACC15, 0x22C55E, 0x14B8A6, 0x3B82F6, 0x8B5CF6, 0xEC4899]],
    ['피부', [0xFFE3D0, 0xF7CBAA, 0xE8AE87, 0xD1906A, 0xB37350, 0x8F563A, 0x6B3E2A, 0x482A1E, 0x2E1B14, 0xC96A5B, 0xE79A8B, 0xF4B6A6]],
    ['가을', [0x3B1F14, 0x6B2F1A, 0xA33B20, 0xC8552B, 0xE07B39, 0xEFA94A, 0xF6CF7A, 0x8A7A32, 0x596130, 0x36462B, 0xF5E8CF, 0xD9C3A0]],
    ['바다', [0x0B2239, 0x123C5A, 0x1A5C80, 0x2A83A2, 0x4FAEBF, 0x8ED2D3, 0xC9ECE6, 0xF2F7EE, 0xF3DDB3, 0xE3B778, 0xEF7D63, 0xFFFFFF]],
    ['숲', [0x10201A, 0x1D3A2B, 0x2F5A3C, 0x4B7A47, 0x76995A, 0xA9BC79, 0xDCDFB0, 0x7A5A3A, 0x4E3725, 0xB98C58, 0xD9E6EA, 0x9FC3CF]],
    ['저녁', [0x1B1B3A, 0x3A2A5C, 0x693A78, 0x9C4A82, 0xCF5F7C, 0xEF8272, 0xF8AE79, 0xFCD79B, 0xFFF0CE, 0x5E7FB1, 0x2A4A7B, 0x0F1430]],
    ['파스텔', [0xFFD6DC, 0xFFE3C7, 0xFFF4C4, 0xDDF2CF, 0xCBEBE5, 0xCDE2F8, 0xDCD5F5, 0xF4D3EC, 0xE9DDD0, 0xB9B6C6, 0x7D7A8C, 0xFFFFFF]],
    ['네온', [0x0A0A14, 0x1C1236, 0xFF2E88, 0xFF6B3D, 0xFFE93B, 0x7CFF4F, 0x23F0C7, 0x24B6FF, 0x7A4DFF, 0xD94BFF, 0xF4F4FF, 0x5B5B7A]],
    ['회색', [0x000000, 0x1A1A1C, 0x333337, 0x4D4D52, 0x66666C, 0x808087, 0x9A9AA1, 0xB4B4BA, 0xCECED3, 0xE7E7EA, 0xF4F4F6, 0xFFFFFF]]
  ];
  AB.harmony = function (k, c) {
    var h = AB.toHSB(c); function turn(d, s, b) { return AB.fromHSB(h.h + d / 360 + 1, Math.min(1, h.s * (s === undefined ? 1 : s)), Math.min(1, h.b * (b === undefined ? 1 : b))); } function light(s, b) { return AB.fromHSB(h.h, h.s * s, h.b + (1 - h.b) * b); }
    if (k === 'shades') return [turn(0, 1.05, 0.3), turn(0, 1.05, 0.5), turn(0, 1.05, 0.72), c, light(0.7, 0.35), light(0.45, 0.6), light(0.2, 0.85)];
    if (k === 'neighbours') return [turn(-45), turn(-30), turn(-15), c, turn(15), turn(30), turn(45)];
    if (k === 'opposite') return [turn(0, 1, 0.6), c, turn(0, 0.5, 1.15), turn(180, 0.5, 1.15), turn(180), turn(180, 1, 0.6), turn(150)];
    return [c, turn(0, 0.5, 1.15), turn(120), turn(120, 0.5, 1.15), turn(240), turn(240, 0.5, 1.15), turn(240, 1, 0.6)];
  };
  AB.harmonies = [['shades', '명암'], ['neighbours', '이웃 색'], ['opposite', '반대 색'], ['three', '세 가지']];

  // ---------------------------------------------------------------- 겹치기와 효과 이름
  AB.blends = [[0, '표준'], [1, '곱하기'], [4, '어둡게'], [7, '색 번'], [2, '스크린'], [5, '밝게'], [6, '색 닷지'], [11, '더하기(발광)'], [3, '오버레이'], [8, '소프트 라이트'], [9, '하드 라이트'], [10, '차이'], [12, '색조'], [13, '채도'], [14, '색'], [15, '명도']];
  AB.blendKeys = ['norm', 'mul ', 'scrn', 'over', 'dark', 'lite', 'div ', 'idiv', 'sLit', 'hLit', 'diff', 'lddg', 'hue ', 'sat ', 'colr', 'lum '];
  AB.effects = {
    glow: {ko: '빛 번짐', at: [0.35, 0.6]}, shadow: {ko: '그림자', at: [0.3, 0.45], angle: true, colour: true}, outline: {ko: '테두리', at: [0.25, 1], colour: true}, motion: {ko: '속도감', at: [0.3, 1], n: 9, force: false, angle: true}, zoom: {ko: '줌 흐림', at: [0.3, 1], n: 10, force: false},
    painted: {ko: '물감처럼', at: [0.45, 1], n: 6}, printed: {ko: '만화 인쇄', at: [0.3, 1], n: 1}, lines: {ko: '사진을 선으로', at: [0.4, 0.5], n: 7, colour: true}, scan: {ko: '종이 지우기', at: [0.5, 0.5], n: 8, size: false}, pixels: {ko: '픽셀', at: [0.3, 1], n: 0},
    duo: {ko: '두 가지 색', at: [0.5, 1], n: 4, size: false, colour: true, second: true}, poster: {ko: '색 줄이기', at: [0.3, 1], n: 3}, grain: {ko: '필름 입자', at: [0.2, 0.4], n: 2}, split: {ko: '색 어긋남', at: [0.3, 1], n: 5, angle: true}
  };
  AB.newEffect = function (k, c) { var e = AB.effects[k]; return {kind: k, size: e.at[0], force: e.at[1], angle: 45, color: k === 'outline' ? 0xFFFFFF : k === 'shadow' ? 0x000000 : c, second: 0xFDE68A}; };
  AB.effectPixels = function (e, short) {
    var s = e.size; function of(a, b) { return Math.max(0.5, (a + (b - a) * s * s) * short); }
    switch (e.kind) { case 'glow': return of(0.003, 0.09); case 'shadow': return of(0.002, 0.11); case 'outline': return Math.max(1, of(0.001, 0.03)); case 'motion': return of(0.002, 0.2); case 'zoom': return Math.max(1, s * s * 90); case 'painted': return of(0.0015, 0.018); case 'printed': return of(0.004, 0.045); case 'lines': return of(0.0015, 0.02); case 'scan': return 0.035 * short; case 'pixels': return Math.max(2, Math.round(of(0.003, 0.1))); case 'poster': return Math.round(1 + (1 - s) * 9); case 'grain': return of(0.0005, 0.008); case 'split': return of(0.001, 0.04); default: return 1; }
  };

  // ---------------------------------------------------------------- 손이 지나간 길 → 같은 간격의 점
  // kept에는 지나간 길이 여섯 수(자리 둘, 힘, 기울기, 돌림, 굵기)씩 쌓인다. 그 길을 push로 다시 밟으면 똑같은 점이 나온다.
  function Walker(b, size, seed, color) {
    this.born = seed; this.kept = []; this.at = -1; this.brush = b; this.size = size; this.n = (seed >>> 0) || 1; this.seed = (seed % 1000) / 1000; this.color = color || 0; this.track = []; this.calm = null; this.last4 = []; this.rest = 0; this.count = 0; this.gone = 0; this.base = null;
    if (AB.manyInks(b)) { var h = AB.toHSB(this.color); if (b.drift > 0 || b.speck > 0.3) { h.s = Math.max(h.s, 0.72); h.b = Math.max(h.b, 0.88); } this.base = h; }
  }
  Walker.prototype = {
    random: function () { var n = this.n; n ^= n << 13; n ^= n >>> 17; n ^= n << 5; this.n = n >>> 0; return this.n / 4294967296; },
    ink: function () { var c = this.base, k = this.brush; if (!c) return this.color; var h = c.h, s = c.s, b = c.b; if (k.drift > 0) h += this.gone / (this.size * (80 - 68 * k.drift)); if (k.speck > 0) h += (this.random() - 0.5) * k.speck; if (k.light > 0) { var v = (this.random() - 0.5) * k.light; if (v > 0) { s = Math.max(0, s - v * 0.8); b = Math.min(1, b + v * 0.6); } else b = Math.max(0, b + v); } return AB.fromHSB(h, s, b); },
    add: function (c) { this.track.push(c); var k = 1 - this.brush.smooth * 0.88, o = this.calm, s = {x: c.x, y: c.y, force: c.force, lean: c.lean || 0, roll: c.roll || 0}; if (o) { s.x = o.x + (c.x - o.x) * k; s.y = o.y + (c.y - o.y) * k; s.force = o.force + (c.force - o.force) * 0.4; s.lean = o.lean + (s.lean - o.lean) * 0.4; } this.calm = s; return this.push(s); },
    // 부드럽게 한 선이 손끝을 따라잡는다. tail이 있으면 끝을 가늘게 뺀다(마우스 · 손가락).
    end: function (tail) {
      var l = this.track[this.track.length - 1], c = this.calm, o = [], i, u, m; if (!l || !c) return [];
      if (Math.hypot(l.x - c.x, l.y - c.y) > 0.5) for (i = 1; i <= 4; i++) { u = i / 4; m = {x: c.x + (l.x - c.x) * u, y: c.y + (l.y - c.y) * u, force: c.force * (tail ? 1 - u * 0.45 : 1), lean: c.lean, roll: c.roll}; o = o.concat(this.push(m)); }
      if (tail && this.track.length > 3) { var f = c.force * 0.55, x = l.x, y = l.y, dx = tail.x, dy = tail.y; for (i = 1; i <= 5; i++) { x += dx; y += dy; dx *= 0.7; dy *= 0.7; o = o.concat(this.push({x: x, y: y, force: f * (1 - i / 5), lean: c.lean, roll: c.roll})); } }
      if (this.last4.length) o = o.concat(this.push(this.last4[this.last4.length - 1])); if (!this.count) o.push(this.dot()); return o;
    },
    // 길이 없이 콕 찍은 점
    dot: function () { var d = this.dab(this.last4[this.last4.length - 1], 0); d.t = 0; this.count++; return d; },
    push: function (c) {
      c = {x: Math.round(c.x * 64) / 64, y: Math.round(c.y * 64) / 64, force: Math.round(c.force * 1024) / 1024, lean: Math.round(c.lean * 256) / 256, roll: Math.round(c.roll * 256) / 256, w: c.w === undefined ? 1 : c.w}; this.at++; this.kept.push(c.x, c.y, c.force, c.lean, c.roll, c.w);
      var q = this.last4; q.push(c); if (q.length === 1) q.push(c); if (q.length < 4) return []; var p = q.slice(-4); this.last4 = q.slice(-3); var a = p[0], b = p[1], e = p[2], d = p[3], long = Math.hypot(e.x - b.x, e.y - b.y); if (long <= 0.01) return [];
      function curve(u, a, b, c, d) { return 0.5 * (2 * b + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u * u + (3 * b - a - 3 * c + d) * u * u * u); }
      var steps = Math.max(1, Math.ceil(long * 2)), o = [], x = b.x, y = b.y, i, k = this.brush;
      for (i = 1; i <= steps; i++) { var u = i / steps, nx = curve(u, a.x, b.x, e.x, d.x), ny = curve(u, a.y, b.y, e.y, d.y), w = Math.hypot(nx - x, ny - y); this.rest -= w; this.gone += w; if (this.rest <= 0) { var z = this.dab({x: nx, y: ny, force: b.force + (e.force - b.force) * u, lean: b.lean + (e.lean - b.lean) * u, roll: e.roll, w: b.w + (e.w - b.w) * u}, Math.atan2(ny - y, nx - x)); z.t = this.at - 2 + u; o.push(z); this.count++; this.rest += Math.max(0.6, z.size * k.spacing * (k.squash < 0.5 ? 0.6 : 1)); if (this.rest < 0) this.rest = 0; } x = nx; y = ny; }
      return o;
    },
    dab: function (c, way) {
      var k = this.brush, f = Math.min(1, Math.max(0, c.force)), s = this.size * (1 - k.sizeBy + k.sizeBy * (0.08 + 0.92 * f)), a = k.flow * (1 - k.flowBy + k.flowBy * f); if (k.tilt > 0 && c.lean > 0.35) { var t = (c.lean - 0.35) / 0.65 * k.tilt; s *= 1 + t * 5; a *= 1 - t * 0.45; } if (k.vary > 0) s *= 1 - k.vary * this.random(); if (c.w !== undefined) s *= c.w;
      var g = k.angle * Math.PI / 180; g += k.follow ? way : (c.roll || 0); if (k.turn > 0) g += (this.random() - 0.5) * 2 * Math.PI * k.turn; var x = c.x, y = c.y; if (k.scatter > 0) { var r = this.random() * k.scatter * this.size, w = this.random() * 2 * Math.PI; x += Math.cos(w) * r; y += Math.sin(w) * r; }
      return {x: x, y: y, size: Math.max(0.7, s), angle: g, alpha: Math.min(1, a), squash: k.squash, seed: this.random(), tint: this.ink(), dx: 0, dy: 0};
    }
  };
  AB.Walker = Walker;
  // 깨끗한 도형을 따라가며 찍는다
  AB.along = function (p, b, size, seed, force, color) { var c = AB.copyBrush(b); c.smooth = 0; var w = new Walker(c, size, seed, color), o = []; p.forEach(function (q) { o = o.concat(w.add({x: q.x, y: q.y, force: force, lean: 0, roll: 0})); }); return {walker: w, dabs: o.concat(w.end())}; };
  AB.moveDab = function (d, t) { var o = Object.assign({}, d); o.x = t[0] * d.x + t[2] * d.y + t[4]; o.y = t[1] * d.x + t[3] * d.y + t[5]; var c = Math.cos(d.angle), s = Math.sin(d.angle); o.angle = Math.atan2(t[1] * c + t[3] * s, t[0] * c + t[2] * s); return o; };
  // 이어지는 무늬: 종이 밖으로 나간 것은 반대쪽에도 찍는다
  AB.wrapDabs = function (l, w, h) { var o = []; l.forEach(function (d) { var x = Math.floor(d.x / w) * w, y = Math.floor(d.y / h) * h, r = d.size * 0.72 + 2, px = d.x - x, py = d.y - y, xs = [0], ys = [0]; if (px < r) xs.push(w); if (px > w - r) xs.push(-w); if (py < r) ys.push(h); if (py > h - r) ys.push(-h); xs.forEach(function (i) { ys.forEach(function (j) { var e = Object.assign({}, d); e.x = px + i; e.y = py + j; e.dx = x - i; e.dy = y - j; o.push(e); }); }); }); return o; };

  // ---------------------------------------------------------------- 선 끝에서 멈추면 깨끗한 도형으로
  AB.figure = function (l) {
    if (l.length < 3) return null; var a = l[0], b = l[l.length - 1], long = 0, i; for (i = 1; i < l.length; i++) long += Math.hypot(l[i].x - l[i - 1].x, l[i].y - l[i - 1].y); var way = Math.hypot(b.x - a.x, b.y - a.y); if (long <= 24) return null;
    function off(p, a, b) { var d = Math.hypot(b.x - a.x, b.y - a.y); return d < 1e-6 ? Math.hypot(p.x - a.x, p.y - a.y) : Math.abs((b.x - a.x) * (a.y - p.y) - (a.x - p.x) * (b.y - a.y)) / d; }
    function between(a, b) { var n = Math.max(2, Math.floor(Math.hypot(b.x - a.x, b.y - a.y) / 6)), o = []; for (var i = 0; i <= n; i++) o.push({x: a.x + (b.x - a.x) * i / n, y: a.y + (b.y - a.y) * i / n}); return o; }
    function corners(c, closed) { var o = [], n = closed ? c.length : c.length - 1; for (var i = 0; i < n; i++) o = o.concat(between(c[i], c[(i + 1) % c.length])); return o; }
    var most = 0; l.forEach(function (p) { most = Math.max(most, off(p, a, b)); }); if (way > long * 0.9 && most < way * 0.07) return {kind: 'line', points: between(a, b)};
    function thin(p, e) { if (p.length < 3) return p; var m = 0, n = 0; for (var i = 1; i < p.length - 1; i++) { var d = off(p[i], p[0], p[p.length - 1]); if (d > m) { m = d; n = i; } } return m > e ? thin(p.slice(0, n + 1), e).slice(0, -1).concat(thin(p.slice(n), e)) : [p[0], p[p.length - 1]]; }
    if (way >= long * 0.16) { var t = thin(l, long * 0.035); return t.length <= 6 ? {kind: 'corners', points: corners(t, false)} : null; }
    var far = 0, fd = -1; l.forEach(function (p, i) { var d = Math.hypot(p.x - a.x, p.y - a.y); if (d > fd) { fd = d; far = i; } }); var c = thin(l.slice(0, far + 1), long * 0.032).slice(0, -1).concat(thin(l.slice(far), long * 0.032)); if (c.length > 2 && Math.hypot(c[0].x - c[c.length - 1].x, c[0].y - c[c.length - 1].y) < long * 0.16) c.pop();
    var n = l.length, mx = 0, my = 0, best = null; l.forEach(function (p) { mx += p.x / n; my += p.y / n; });
    for (i = 0; i < 36; i++) { var w = i * Math.PI / 72, k = Math.cos(-w), s = Math.sin(-w), x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9, q = l.map(function (p) { var x = (p.x - mx) * k - (p.y - my) * s, y = (p.x - mx) * s + (p.y - my) * k; x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); return [x, y]; }), rx = (x1 - x0) / 2, ry = (y1 - y0) / 2; if (rx <= 3 || ry <= 3) continue; var cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, e = 0; q.forEach(function (p) { e += Math.abs(Math.hypot((p[0] - cx) / rx, (p[1] - cy) / ry) - 1) / n; }); if (!best || e < best.e) best = {e: e, x: mx + cx * Math.cos(w) - cy * Math.sin(w), y: my + cx * Math.sin(w) + cy * Math.cos(w), rx: rx, ry: ry, w: w}; }
    if (best && (best.e < 0.055 || (best.e < 0.12 && c.length > 5))) { var g = best, d = g.w * 180 / Math.PI; if (Math.abs(g.rx - g.ry) < Math.max(g.rx, g.ry) * 0.12) { g.rx = g.ry = (g.rx + g.ry) / 2; g.w = 0; } else if (d < 6) g.w = 0; else if (d > 84) g.w = Math.PI / 2; var m = Math.max(40, Math.floor((g.rx + g.ry) / 3)), o = []; for (i = 0; i <= m; i++) { var z = i / m * 2 * Math.PI, x = Math.cos(z) * g.rx, y = Math.sin(z) * g.ry; o.push({x: g.x + x * Math.cos(g.w) - y * Math.sin(g.w), y: g.y + x * Math.sin(g.w) + y * Math.cos(g.w)}); } return {kind: 'oval', points: o}; }
    return c.length >= 3 && c.length <= 6 ? {kind: 'corners', points: corners(square(c), true)} : null;
    function square(c) {
      if (c.length !== 4) return c; var i; for (i = 0; i < 4; i++) { var a = c[(i + 3) % 4], b = c[i], d = c[(i + 1) % 4], ux = a.x - b.x, uy = a.y - b.y, vx = d.x - b.x, vy = d.y - b.y; if (Math.abs((ux * vx + uy * vy) / Math.max(1e-6, Math.hypot(ux, uy) * Math.hypot(vx, vy))) > 0.26) return c; }
      function len(a, b) { return Math.hypot(b.x - a.x, b.y - a.y); } var cx = (c[0].x + c[1].x + c[2].x + c[3].x) / 4, cy = (c[0].y + c[1].y + c[2].y + c[3].y) / 4, w = Math.atan2(c[1].y - c[0].y, c[1].x - c[0].x), q = Math.round(w / (Math.PI / 2)) * Math.PI / 2; if (Math.abs(w - q) < 0.14) w = q; var A = (len(c[0], c[1]) + len(c[2], c[3])) / 4, B = (len(c[1], c[2]) + len(c[3], c[0])) / 4, s = (c[1].x - c[0].x) * (c[2].y - c[1].y) - (c[1].y - c[0].y) * (c[2].x - c[1].x) > 0 ? 1 : -1;
      return [[-A, -B], [A, -B], [A, B], [-A, B]].map(function (p) { return {x: cx + p[0] * Math.cos(w) - p[1] * s * Math.sin(w), y: cy + p[0] * Math.sin(w) + p[1] * s * Math.cos(w)}; });
    }
  };

  // ---------------------------------------------------------------- 안내선과 대칭
  AB.newGuide = function () { return {mirror: 'none', parts: 6, grid: 'none', step: 128, x: 0.5, y: 0.5, stick: false, tile: false}; };
  AB.mirrors = [['none', '없음'], ['vertical', '좌우'], ['horizontal', '위아래'], ['cross', '네 방향'], ['wheel', '둥글게']];
  AB.grids = [['none', '없음'], ['squares', '모눈'], ['isometric', '입체 모눈'], ['thirds', '3분할'], ['perspective', '원근']];
  AB.guideWays = function (g, p, w, h) { if (g.grid === 'none') return []; if (g.grid === 'squares' || g.grid === 'thirds') return [0, Math.PI / 2]; if (g.grid === 'isometric') return [Math.PI / 2, Math.PI / 6, -Math.PI / 6]; var x = w * g.x - p.x, y = h * g.y - p.y, o = [0, Math.PI / 2]; if (Math.hypot(x, y) > 4) o.push(Math.atan2(y, x)); return o; };
  AB.mirrorCopies = function (g, w, h) {
    var M = AB.M, x = w * g.x, y = h * g.y, one = M.one(); function about(t) { return M.about(x, y, t); } var v = [-1, 0, 0, 1, 0, 0], u = [1, 0, 0, -1, 0, 0];
    if (g.mirror === 'vertical') return [one, about(v)]; if (g.mirror === 'horizontal') return [one, about(u)]; if (g.mirror === 'cross') return [one, about(v), about(u), about([-1, 0, 0, -1, 0, 0])];
    if (g.mirror === 'wheel') { var n = Math.max(2, g.parts), o = []; for (var i = 0; i < n; i++) o.push(i ? about(M.turn(i * 2 * Math.PI / n)) : one); return o; } return [one];
  };
  // 안내선을 [x0,y0,x1,y1] 목록으로
  AB.guideLines = function (g, w, h) {
    var o = [], cx = w * g.x, cy = h * g.y, i, d, x, y, r = w + h; function line(a, b, c, e) { o.push([a, b, c, e]); }
    if (g.grid === 'squares') { d = Math.max(16, g.step); for (x = d; x < w; x += d) line(x, 0, x, h); for (y = d; y < h; y += d) line(0, y, w, y); }
    else if (g.grid === 'thirds') { for (i = 1; i < 3; i++) { line(w * i / 3, 0, w * i / 3, h); line(0, h * i / 3, w, h * i / 3); } }
    else if (g.grid === 'isometric') { d = Math.max(16, g.step); var k = Math.tan(Math.PI / 6), q = w * k; for (x = d; x < w; x += d) line(x, 0, x, h); for (y = -q; y < h + q; y += d * k * 2) { line(0, y, w, y + q); line(0, y + q, w, y); } }
    else if (g.grid === 'perspective') { for (i = 0; i < 36; i++) line(cx, cy, cx + Math.cos(i * Math.PI / 18) * r, cy + Math.sin(i * Math.PI / 18) * r); line(0, cy, w, cy); }
    if (g.mirror === 'vertical' || g.mirror === 'cross') line(cx, 0, cx, h); if (g.mirror === 'horizontal' || g.mirror === 'cross') line(0, cy, w, cy);
    if (g.mirror === 'wheel') for (i = 0; i < Math.max(2, g.parts); i++) { var a = i * 2 * Math.PI / Math.max(2, g.parts) - Math.PI / 2; line(cx, cy, cx + Math.cos(a) * r, cy + Math.sin(a) * r); }
    return o;
  };

  AB.reelFormats = [['가로 영상', 1280, 720], ['세로 영상', 720, 1280], ['움직이는 스티커', 720, 720]];
  AB.formats = [['정사각형', 2048, 2048], ['세로 3:4', 2048, 2732], ['가로 4:3', 2732, 2048], ['세로 9:16', 1440, 2560], ['가로 16:9', 2560, 1440], ['A4 (300dpi)', 2480, 3508], ['엽서', 1748, 1240], ['웹툰 한 컷', 1600, 3200], ['프로필 · 아이콘', 1024, 1024]];
})();
