/* ABCHICKEND DRAWING 웹판 - 준비된 인물과 움직임. 계산은 일꾼(figure-worker.js)이 하고, 여기서는 부탁하고 캔버스에 그린다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, M = AB.M;

  // ---------------------------------------------------------------- 일꾼에게 부탁하기
  var worker = null, asked = 0, waiting = {}, infos = {}, drawn = {};
  function ask(op, q, lend) {
    return new Promise(function (yes, no) {
      if (!worker) { worker = new Worker(AB.figureFiles.worker); worker.onmessage = function (e) { var w = waiting[e.data.n]; delete waiting[e.data.n]; if (!w) return; if (e.data.error) w[1](new Error(e.data.error)); else w[0](e.data.r); }; worker.onerror = function (e) { var l = waiting; waiting = {}; worker = null; Object.keys(l).forEach(function (k) { l[k][1](new Error(e.message || 'worker')); }); }; }
      var n = ++asked; waiting[n] = [yes, no]; worker.postMessage(Object.assign({n: n, op: op, file: AB.figureFiles.figures}, q || {}), lend || []);
    });
  }
  // 그리는 순서 하나를 캔버스에 그린다. 인물의 단위는 1000 × 1580
  function paint(g, c) {
    var i = 0, n = c.length; g.lineJoin = 'round'; g.lineCap = 'round'; function ink(k) { return 'rgba(' + Math.round(c[k] * 255) + ',' + Math.round(c[k + 1] * 255) + ',' + Math.round(c[k + 2] * 255) + ',' + c[k + 3] + ')'; }
    while (i < n) switch (c[i++]) {
      case 0: g.save(); break; case 1: g.restore(); break; case 2: g.translate(c[i], c[i + 1]); i += 2; break; case 3: g.scale(c[i], c[i + 1]); i += 2; break;
      case 4: g.clip(); break; case 5: g.fillStyle = ink(i); i += 4; g.fill(); break; case 6: g.fillStyle = ink(i); i += 4; g.fill('evenodd'); break; case 7: g.strokeStyle = ink(i); g.lineWidth = c[i + 4]; i += 5; g.stroke(); break;
      case 8: g.beginPath(); break; case 10: g.moveTo(c[i], c[i + 1]); i += 2; break; case 11: g.lineTo(c[i], c[i + 1]); i += 2; break; case 12: g.quadraticCurveTo(c[i], c[i + 1], c[i + 2], c[i + 3]); i += 4; break; case 13: g.bezierCurveTo(c[i], c[i + 1], c[i + 2], c[i + 3], c[i + 4], c[i + 5]); i += 6; break; case 14: g.closePath(); break;
      default: return;
    }
  }
  var WIDE = 1000, HIGH = 1580;
  AB.figures = {
    ask: ask, paint: paint, wide: WIDE, high: HIGH,
    may: function () { return typeof DecompressionStream !== 'undefined' && typeof WebAssembly !== 'undefined' && typeof Worker !== 'undefined'; },
    choices: function () { return this.all || (this.all = ask('choices').catch(function (e) { AB.figures.all = null; throw e; })); },
    info: function (doll) { return infos[doll] || (infos[doll] = ask('info', {doll: doll}).catch(function (e) { delete infos[doll]; throw e; })); },
    random: function () { return ask('random', {seed: Math.floor(Math.random() * 9e15)}); },
    // list: [{doll, shut, mouth, talks}] → 그리는 순서들. 자주 쓰는 것은 기억한다.
    draw: function (list) {
      var miss = [], keys = list.map(function (l) { return l.doll + '|' + (l.shut ? 1 : 0) + (l.mouth || 0) + (l.talks ? 1 : 0); }); keys.forEach(function (k, i) { if (!drawn[k] && !miss.some(function (m) { return m[0] === k; })) miss.push([k, list[i]]); });
      return (miss.length ? ask('draw', {list: miss.map(function (m) { return m[1]; })}) : Promise.resolve([])).then(function (r) { var got = {}; miss.forEach(function (m, i) { got[m[0]] = r[i]; }); var o = keys.map(function (k) { return drawn[k] || got[k]; }); if (Object.keys(drawn).length > 400) drawn = {}; miss.forEach(function (m) { drawn[m[0]] = got[m[0]]; }); return o; });
    },
    // 캔버스에 인물 한 명. part: 보여 줄 칸 [x, y, 너비, 높이]
    onto: function (canvas, commands, part) { var p = part || [0, 0, WIDE, HIGH], g = canvas.getContext('2d'), k = Math.min(canvas.width / p[2], canvas.height / p[3]); g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, canvas.width, canvas.height); g.save(); g.setTransform(k, 0, 0, k, (canvas.width - p[2] * k) / 2 - p[0] * k, (canvas.height - p[3] * k) / 2 - p[1] * k); paint(g, commands); g.restore(); },
    picture: function (doll, high, life) { return this.draw([Object.assign({doll: doll}, life || {})]).then(function (l) { var c = document.createElement('canvas'); c.width = Math.max(1, Math.round(WIDE * high / HIGH)); c.height = Math.max(1, Math.round(high)); AB.figures.onto(c, l[0]); return c; }); }
  };
  // "hair=1;style=long" ↔ {hair: 1, style: 'long'}
  AB.readLook = function (s) { var o = {}; String(s).split(';').forEach(function (l) { var i = l.indexOf('='), k = l.slice(0, i), v = l.slice(i + 1); if (i < 1) return; o[k] = k === 'extras' ? v.split(',').filter(Boolean) : /^(build|style|mood|top|low|socks|shoe)$/.test(k) ? v : Number(v); }); return o; };
  AB.writeLook = function (o) { return Object.keys(o).map(function (k) { return k + '=' + (Array.isArray(o[k]) ? o[k].join(',') : o[k]); }).join(';'); };

  // ---------------------------------------------------------------- 이름들
  AB.folk = [['pupil', '여학생'], ['classmate', '남학생'], ['hoodie', '후드티 소년'], ['runner', '축구 선수'], ['office', '회사원'], ['boss', '사장님'], ['kid', '어린이'], ['granny', '할머니'], ['idol', '아이돌'], ['chef', '요리사'], ['witch', '마녀'], ['knight', '기사'], ['cat', '고양이'], ['dog', '강아지'], ['rabbit', '토끼'], ['bear', '곰'], ['robot', '로봇'], ['ghost', '유령']];
  // 이름, 아이콘, 한 바퀴에 몇 번
  AB.routines = [['idle', '서 있기', 'stand', 1], ['wave', '손 흔들기', 'hand', 2], ['walk', '걷기', 'walk', 2], ['run', '달리기', 'run', 4], ['jump', '뛰어오르기', 'rise', 2], ['dance', '춤추기', 'dance', 2], ['cheer', '환호하기', 'cheer', 4], ['nod', '고개 끄덕이기', 'face', 2]];
  var ORDER = ['idle', 'wave', 'walk', 'run', 'jump', 'dance', 'cheer', 'nod'];
  AB.moves = [['bounce', '통통 튀기', 'bounce', 4], ['sway', '좌우로 흔들기', 'sway', 2], ['breathe', '숨쉬기', 'fit', 1], ['float', '둥둥 떠 있기', 'cloud', 2], ['pulse', '두근두근', 'heart', 2], ['shake', '부르르 떨기', 'shake', 4], ['spin', '빙글빙글 돌기', 'turn', 1], ['cross', '화면 지나가기', 'right', 1], ['drift', '끝없이 흐르기', 'swap', 1], ['wind', '바람에 날리기', 'warp', 2], ['fade', '나타났다 사라지기', 'eye', 1], ['blink', '깜빡이기', 'sun', 1]];
  AB.newMove = function (k) { var m = {kind: k, times: AB.moves.find(function (x) { return x[0] === k; })[3], force: 0.5, way: 0, start: 0}; if (k === 'blink') m.force = 0.12; if (k === 'cross') m.force = 1; if (k === 'wind') m.way = 90; return m; };
  AB.falls = [['snow', '눈', 'flake'], ['rain', '비', 'rain'], ['petals', '꽃잎', 'flower'], ['leaves', '낙엽', 'leaf'], ['hearts', '하트', 'heart'], ['stars', '반짝이는 별', 'effect'], ['bubbles', '비눗방울', 'oval'], ['glow', '반딧불이', 'sun'], ['confetti', '색종이', 'cheer']];
  AB.newFall = function (k) { var f = {kind: k, amount: 0.4, size: 0.4, speed: 0.4, wind: 0}; if (k === 'rain') { f.speed = 0.6; f.wind = -0.15; } if (k === 'petals' || k === 'leaves') f.wind = 0.25; return f; };
  AB.lenses = [['closer', '다가가기', 'plus'], ['away', '멀어지기', 'minus'], ['right', '오른쪽으로', 'right'], ['left', '왼쪽으로', 'left'], ['up', '위로', 'up'], ['down', '아래로', 'down'], ['shake', '흔들기', 'shake'], ['beat', '두근두근', 'heart']];

  // ---------------------------------------------------------------- 움직이는 것 하나: 레이어들, 관절, 하는 일
  AB.newAct = function (sheets, name) { return {id: AB.uid(), name: name || '', sheets: sheets, joints: [], poses: [], routine: null, times: 2, force: 0.5, moves: [], skirt: null, doll: null, at: null, blinks: false, talks: false}; };
  function num(v, a, b, d) { v = Number(v); return isFinite(v) ? Math.min(b, Math.max(a, v)) : d; }
  function spot(p) { return p && isFinite(p.x) && isFinite(p.y) ? {x: num(p.x, -1e5, 1e5, 0), y: num(p.y, -1e5, 1e5, 0)} : null; }
  // 다른 곳에서 온 설명을 믿을 수 있는 값으로 다듬는다
  AB.tidyMotion = function (a, o) {
    var ids = o.sheets.map(function (s) { return s.id; }), kinds = function (l) { return l.map(function (x) { return x[0]; }); }; o.loop = num(a.loop, 1, 12, 3);
    if (a.fall && kinds(AB.falls).indexOf(a.fall.kind) >= 0) o.fall = {kind: a.fall.kind, amount: num(a.fall.amount, 0, 1, 0.4), size: num(a.fall.size, 0, 1, 0.4), speed: num(a.fall.speed, 0, 1, 0.4), wind: num(a.fall.wind, -1, 1, 0)};
    if (a.lens && kinds(AB.lenses).indexOf(a.lens.kind) >= 0) o.lens = {kind: a.lens.kind, force: num(a.lens.force, 0, 1, 0.4), back: a.lens.back !== false, x: num(a.lens.x, 0, 1, 0.5), y: num(a.lens.y, 0, 1, 0.5)};
    o.acts = (Array.isArray(a.acts) ? a.acts : []).slice(0, 60).map(function (x) {
      var n = AB.newAct((x.sheets || []).map(String).filter(function (i) { return ids.indexOf(i) >= 0; }), String(x.name || '').slice(0, 60)); if (!n.sheets.length) return null; n.id = String(x.id || n.id).replace(/[^\w-]/g, '');
      var j = (Array.isArray(x.joints) ? x.joints : []).slice(0, 60).map(function (j) { var p = spot(j); return p ? {part: num(j.part, 0, 15, 15) | 0, x: p.x, y: p.y, depth: num(j.depth, -1, 1, 0) | 0} : null; }); if (j.every(Boolean)) n.joints = j;
      n.poses = (Array.isArray(x.poses) ? x.poses : []).slice(0, 40).map(function (l) { return Array.isArray(l) && l.length === n.joints.length ? l.map(spot) : null; }).filter(function (l) { return l && l.every(Boolean); }); n.routine = ORDER.indexOf(x.routine) >= 0 ? x.routine : null; n.times = num(x.times, 1, 12, 2) | 0; n.force = num(x.force, 0, 1, 0.5);
      n.moves = (Array.isArray(x.moves) ? x.moves : []).filter(function (m) { return m && kinds(AB.moves).indexOf(m.kind) >= 0; }).slice(0, 12).map(function (m) { return {kind: m.kind, times: num(m.times, 1, 12, 2) | 0, force: num(m.force, 0, 1, 0.5), way: num(m.way, 0, 360, 0), start: num(m.start, 0, 1, 0)}; });
      n.skirt = typeof x.skirt === 'boolean' ? x.skirt : null; if (typeof x.doll === 'string' && /^[\w=;.,-]{1,600}$/.test(x.doll)) n.doll = x.doll; var at = Array.isArray(x.at) && x.at.length === 3 ? x.at.map(spot) : null; if (at && at.every(Boolean)) n.at = at; n.blinks = !!x.blinks; n.talks = !!x.talks; return n;
    }).filter(Boolean); return o;
  };
  AB.act = {
    hasFace: function (a) { return !!(a.doll && a.at); }, bends: function (a) { return a.joints.length > 0 && (!!a.routine || a.poses.length > 1); },
    person: function (a) { var n = {}; a.joints.forEach(function (j) { if (j.part < 15) n[j.part] = 1; }); return Object.keys(n).length === 15; },
    still: function (a) { return !a.moves.length && !a.routine && a.poses.length < 2 && !(AB.act.hasFace(a) && (a.blinks || a.talks)); },
    // 종이나 그림이 옮겨지면 관절도 함께 간다
    carry: function (a, m) { function go(p) { var q = M.at(m, p.x, p.y); p.x = q.x; p.y = q.y; } a.joints.forEach(go); a.poses.forEach(function (l) { l.forEach(go); }); if (a.at) a.at.forEach(go); },
    // 인물의 단위에서 종이로
    frame: function (a) { var p = a.at; return p ? [(p[1].x - p[0].x) / WIDE, (p[1].y - p[0].y) / WIDE, (p[2].x - p[0].x) / HIGH, (p[2].y - p[0].y) / HIGH, p[0].x, p[0].y] : null; },
    lie: function (a, m) { a.at = [[0, 0], [WIDE, 0], [0, HIGH]].map(function (p) { return M.at(m, p[0], p[1]); }); },
    // 일꾼이 읽는 숫자들
    numbers: function (a) { var o = [a.times, a.force, a.routine ? ORDER.indexOf(a.routine) : -1, a.joints.length]; a.joints.forEach(function (j) { o.push(j.part, j.x, j.y, j.depth); }); o.push(a.poses.length); a.poses.forEach(function (l) { l.forEach(function (p) { o.push(p.x, p.y); }); }); return o; },
    // 얼굴이 이 순간에 하는 일. 한 바퀴의 끝은 처음으로 이어진다.
    life: function (a, u, length) {
      var seed = 0, l = {shut: false, mouth: 0, talks: false}; for (var i = 0; i < a.id.length; i++) seed = (seed * 31 + a.id.charCodeAt(i)) % 65521;
      if (a.blinks) { var n = Math.max(1, Math.round(length / 2.8)), p = (u * n + 0.25 + (seed % 50) / 100) % 1; l.shut = p * length / n < 0.15; }
      if (a.talks) { var m = Math.max(4, Math.round(length * 6.5)), k = Math.floor(u * m + 1e-6) % m, q = ((k + seed) * 7919) % 101; l.talks = true; l.mouth = k % 9 > 6 ? 0 : [1, 2, 1, 2, 0][q % 5]; } return l;
    },
    // 통째로 움직이는 것 하나가 u(한 바퀴의 0…1)에 어디 있나. box: 그것이 차지하는 칸
    way: function (m, u, box, W, H) {
      var w = {t: M.one(), seen: 1, wave: null, x: 0, y: 0}, p = (u * m.times + m.start) % 1, T = Math.PI * 2, s = Math.sin(p * T), c = Math.cos(p * T), f = m.force, wide = box.x1 - box.x0, high = Math.max(1, box.y1 - box.y0), mx = (box.x0 + box.x1) / 2, my = (box.y0 + box.y1) / 2, k, a, dx, dy;
      function foot(t) { return M.about(mx, box.y1, t); } function mid(t) { return M.about(mx, my, t); }
      switch (m.kind) {
        case 'bounce': var rest = 0.24, q = Math.max(0, (p - rest) / (1 - rest)), up = 4 * q * (1 - q), flat = p < rest ? Math.sin(p / rest * Math.PI) : 0; k = 1 - flat * 0.16 * (0.3 + f) + up * 0.03; w.t = M.mul(foot(M.size(1 / Math.sqrt(k), k)), M.move(0, -up * high * 0.42 * f)); break;
        case 'sway': w.t = foot(M.turn(s * f * 0.32)); break; case 'breathe': k = 1 + (0.5 - c / 2) * 0.07 * f; w.t = foot(M.size(1 - (k - 1) * 0.35, k)); break;
        case 'float': w.t = M.mul(mid(M.turn(c * f * 0.05)), M.move(0, s * high * 0.14 * f)); break; case 'pulse': w.t = mid(M.size(1 + s * 0.24 * f)); break;
        case 'shake': a = Math.min(high, W) * 0.05 * f; w.t = M.mul(mid(M.turn(Math.sin(p * 3 * T) * 0.03 * f)), M.move(s * a, Math.sin(p * 2 * T + 1) * a * 0.4)); break; case 'spin': w.t = mid(M.turn((f < 0.5 ? -1 : 1) * p * T)); break;
        case 'cross': a = m.way * Math.PI / 180; dx = Math.cos(a); dy = Math.sin(a); k = (p - 0.5) * (Math.abs(dx) * (W + wide) + Math.abs(dy) * (H + high)) * (0.2 + 0.8 * f); w.t = M.move((Math.abs(dx) > 0.5 ? W / 2 - mx : 0) + dx * k, (Math.abs(dy) > 0.5 ? H / 2 - my : 0) + dy * k); break;
        case 'drift': a = m.way * Math.PI / 180; w.x = Math.round(Math.cos(a)) * p * W; w.y = Math.round(Math.sin(a)) * p * H; break; case 'wind': w.wave = [p * T, high * 0.075 * f, m.way * Math.PI / 180, 1]; break;
        case 'fade': w.seen = 1 - (0.5 - c / 2) * Math.min(1, 0.2 + f); break; case 'blink': w.seen = p < Math.max(0.03, f) ? 1 : 0; break;
      } return w;
    }
  };

  // ---------------------------------------------------------------- 그림 전체에 날리는 것과 카메라
  function dice(i, k) { var x = Math.imul(i + 1, 73856093) ^ Math.imul(k + 7, 19349663); x = Math.imul(x ^ (x >>> 16), 0x45d9f3b); x = Math.imul(x ^ (x >>> 15), 0x2c1b3c6d); x ^= x >>> 14; return (x >>> 0) / 4294967296; }
  // 하나에 숫자 여덟: 자리 둘, 크기 둘, 기울기, 보이는 만큼, 종류, 색. 모두 한 바퀴에 정수 번 돌아 끝이 처음과 맞는다.
  AB.flakes = function (f, u, length, w, h) {
    var unit = Math.min(w, h), area = Math.min(2.4, w * h / (unit * unit)), kind = AB.falls.findIndex(function (x) { return x[0] === f.kind; }), rain = kind === 1, turns = kind === 2 || kind === 3 || kind === 8, stays = kind === 5 || kind === 7, rises = kind === 4 || kind === 6, n = Math.floor((12 + f.amount * f.amount * 260) * area * (rain ? 1.3 : stays ? 0.6 : 0.8)), o = new Float32Array(n * 8), T = Math.PI * 2;
    for (var i = 0; i < n; i++) {
      var near = 0.45 + 0.55 * dice(i, 1), s = unit * (0.008 + 0.05 * f.size) * near * (rain ? 0.9 : kind === 2 || kind === 3 || kind === 4 ? 1.25 : 1) * (0.75 + 0.5 * dice(i, 2)), a = dice(i, 3), b = dice(i, 4), c = dice(i, 5), way = f.wind * h * 0.7, k, p, v;
      if (stays) { k = Math.max(1, Math.round(length * (0.25 + f.speed * 0.9) * (0.7 + 0.6 * a))); p = (u * k + b) % 1; var q = T * (u + c), r = kind === 7 ? unit * 0.05 : 0, z0 = s * (kind === 7 ? 1.8 : 0.7 + 0.5 * Math.sin(p * Math.PI)); v = [a * w + Math.cos(q) * r, dice(i, 6) * h + Math.sin(q * 2) * r * 0.6, z0, z0, kind === 5 ? c * 0.5 : 0, Math.pow(Math.sin(p * Math.PI), 1.5), kind, c]; }
      else {
        k = Math.max(1, Math.round(length * near * (rain ? 0.7 + f.speed * 2.4 : 0.06 + f.speed * 0.55))); p = (b + u * k) % 1; var m = s * (rain ? 5 : 1.5), y = (rises ? 1 - p : p) * (h + 2 * m) - m, swing = rain || kind === 8 ? 0 : unit * (kind === 0 ? 0.018 : 0.04) * (0.4 + a), z = Math.max(1, Math.round(length * 0.4 * (0.6 + c)));
        var x = a * (w + Math.abs(way) + 2 * m) - Math.max(0, way) - m + way * p + swing * Math.sin(T * (u * z + c)), spin = [-2, -1, 1, 2][Math.floor(dice(i, 7) * 4)], flat = turns ? 0.35 + 0.65 * Math.abs(Math.cos(T * (u * z + a))) : 1;
        v = [x, y, rain ? Math.max(unit * 0.0014, s * 0.09) : s * flat, rain ? s * 4 : s, rain ? Math.atan2(-way, h) : turns ? T * (c + u * spin) : kind === 4 ? 0.3 * Math.sin(T * (u * z + c)) : 0, rain ? 0.35 + 0.4 * near : 1, kind, dice(i, 8)];
      } o.set(v, i * 8);
    } return o;
  };
  // 카메라가 보는 자리. 종이의 가장자리는 보이지 않는다.
  AB.lensWay = function (l, u, length, w, h) {
    var T = Math.PI * 2, e = l.back ? 0.5 - Math.cos(u * T) / 2 : u * u * (3 - 2 * u), ox = l.x * w, oy = l.y * h, f = l.force; function zoom(z) { return [z, 0, 0, z, ox * (1 - z), oy * (1 - z)]; } function slide(x, y) { var z = 1.06 + f * 0.6, a = (z - 1) * w / 2, b = (z - 1) * h / 2; return [z, 0, 0, z, -a + a * x, -b + b * y]; } function bump(p, a, s) { return Math.exp(-Math.pow((p - a) / s, 2)); }
    switch (l.kind) {
      case 'closer': return zoom(1 + (0.1 + f * 1.3) * e); case 'away': return zoom(1 + (0.1 + f * 1.3) * (1 - e)); case 'right': return slide(1 - 2 * e, 0); case 'left': return slide(2 * e - 1, 0); case 'down': return slide(0, 1 - 2 * e); case 'up': return slide(0, 2 * e - 1);
      case 'shake': var z = 1.02 + f * 0.08, r = (z - 1) / 2, n = Math.max(1, Math.round(length * 5)), m = Math.max(1, Math.round(length * 7)), p = u * T; return [z, 0, 0, z, -r * w * (1 + (Math.sin(p * n) + Math.sin(p * m + 1)) / 2 * 0.98), -r * h * (1 + (Math.sin(p * m + 2) + Math.sin(p * n + 4)) / 2 * 0.98)];
      default: var q = (u * Math.max(1, Math.round(length * 1.1))) % 1; return zoom(1 + f * 0.3 * (bump(q, 0.12, 0.07) + 0.6 * bump(q, 0.34, 0.08)));
    }
  };
})();
