/* ABCHICKEND DRAWING 웹판 - 사용법: 진짜 단추를 하나씩 짚어 주고, 직접 해 보면 다음으로 넘어간다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, h = AB.h, T = AB.T, run = null, BEAT = 140;

  // ================================================================ 화면에서 찾기
  function shown(e) { var r = e && e.getBoundingClientRect(); return r && r.width > 2 && r.height > 2 ? e : null; }
  function q(s, text) { var l = document.querySelectorAll(s), t = text && T(text), i; for (i = 0; i < l.length; i++) if (shown(l[i]) && (!t || l[i].textContent.trim() === t)) return l[i]; return null; }
  function named(s, t) { return q(s + '[aria-label="' + T(t) + '"]'); }
  function inMenu(t) { return q('.menu button', t); }
  // 차림표가 열려 있으면 그 줄을, 아니면 여는 단추를 짚는다
  function tool(id, t) { return q('.rail [data-tool="' + id + '"]') || inMenu(t) || named('.rail button', '다른 도구'); }
  function top(t, item) { return inMenu(item || t) || named('.bar button', t) || named('.bar button', '더보기'); }
  // 종이 가운데 보이는 곳
  function paper(c) { var v = c.d.view, b = v.top.getBoundingClientRect(), r = v.clear(), a = c.k.art, p = v.screen(0, 0), z = v.screen(a.width, a.height), x0 = Math.max(r.x, Math.min(p.x, z.x)), y0 = Math.max(r.y, Math.min(p.y, z.y)), x1 = Math.min(r.x + r.w, Math.max(p.x, z.x)), y1 = Math.min(r.y + r.h, Math.max(p.y, z.y)); if (x1 - x0 < 40 || y1 - y0 < 40) return null; return {x: b.left + x0, y: b.top + y0, w: x1 - x0, h: y1 - y0, soft: true}; }
  function knob(c, kind) { var v = c.d.view, b = v.top.getBoundingClientRect(), l = c.u.frame(function (x, y) { return v.screen(x, y); }), i, k = null; if (!l) return null; for (i = 0; i < l.length; i++) if (l[i].t === kind && (!k || l[i].x + l[i].y > k.x + k.y)) k = l[i]; return k ? {x: b.left + k.x - 17, y: b.top + k.y - 17, w: 34, h: 34, round: true} : null; }
  function say(c) { var x = c.u && c.u.item(); return x && x.form && x.form.say ? x.form : null; }
  function comics(c) { var l = []; c.k.art.sheets.forEach(function (s) { if (s.form && s.form.kind === 'comic') l = l.concat(s.form.list); }); return l; }
  function cells(c) { var s = c.k.art.sheets.find(function (s) { return s.form && s.form.kind === 'cuts'; }); return s ? AB.cutBoxes(c.k.art, s.form).length : 0; }
  function trip(c, body) { var t = c.k && c.k.trip; return t && !!t.marks === !!body ? t : null; }

  // ================================================================ 배울 것
  // 한 걸음: {text(또는 [마우스, 손가락]), at: 짚을 곳, start: 시작할 때 기억할 것, done: 했는가, hold: 이만큼 그대로여야 한다, auto: 건너뛸 때 대신 해 주기, tell: 읽고 넘어가는 걸음}
  function lines(c) { return c.k.live ? -1 : c.k.past.length; }
  function newArt(w, z) { return function () { AB.nav.open(AB.newArt(w, z, T('연습') + ': ' + T(this.ko)), true); }; }
  // 연습용 선 그림(1200점 기준): 자동 밑색을 해 볼 묶은 머리 아이
  var CHILD = ['462 789 398 690 368 540 380 360 470 250 600 215 735 250 822 360 836 540 808 690 745 789', '452 470 452 560 490 650 560 705 602 715 650 705 715 650 752 560 752 470', '452 480 470 420 520 360 560 330', '560 330 560 400 530 455 500 470', '500 470 580 445 640 390 655 330', '655 330 680 400 720 450 752 480', '395 330 300 330 235 420 250 560 215 660', '215 660 300 640 350 560 372 500', '808 330 905 330 968 420 950 560 985 660', '985 660 900 640 850 560 832 500', '520 560 535 535 560 535 572 562 560 592 535 592 520 560', '634 560 648 535 672 535 686 562 672 592 648 592 634 560', '572 640 602 655 632 640 602 675 572 640', '560 704 556 760', '646 704 650 760', '556 756 574 788 603 812 632 788 650 756', '556 756 500 775 560 850 603 812', '650 756 706 775 646 850 603 812', '500 775 400 815 340 940 320 1120', '706 775 806 815 866 940 886 1120', '320 1120 600 1140 886 1120', '440 940 430 1040 432 1128', '766 940 776 1040 774 1128', '603 812 560 880 548 960 588 930 603 850', '603 850 618 930 658 960 646 880 603 812'];
  function bend(p) { var o = [], i, t, j; for (i = 0; i < p.length - 1; i++) { var a = p[Math.max(0, i - 1)], b = p[i], c = p[i + 1], d = p[Math.min(p.length - 1, i + 2)]; for (j = 0; j < 20; j++) { t = j / 20; o.push([0, 1].map(function (n) { return 0.5 * (2 * b[n] + (c[n] - a[n]) * t + (2 * a[n] - 5 * b[n] + 4 * c[n] - d[n]) * t * t + (3 * b[n] - a[n] - 3 * c[n] + d[n]) * t * t * t); })); } } o.push(p[p.length - 1]); return o; }
  function drawChild(c) { var k = c.k, e = k.engine, z = k.art.width / 1200, b = AB.copyBrush(AB.brush('Ink pen')); b.sizeBy = 0.25; CHILD.forEach(function (s, i) { var n = s.split(' ').map(Number), p = [], l; for (var q = 0; q < n.length; q += 2) p.push([n[q] * z, n[q + 1] * z]); l = AB.along(bend(p).map(function (a) { return {x: a[0], y: a[1]}; }), b, 9 * z, i + 1, 0.85, 0x26303A).dabs; e.stamp(l, b, i + 1, k.unit, null); var old = e.finish({sheet: k.layer, color: 0x26303A, opacity: 1}); if (old) old.free(k.gear); }); k.sheet.name = T('선'); k.later(); k.tell('layers'); k.tell('small'); k.see(); return null; }
  // 종이의 네모(1200점 기준)가 화면에서 있는 자리
  function area(c, x0, y0, x1, y1, round) { var v = c.d.view, b = v.top.getBoundingClientRect(), z = c.k.art.width / 1200, p = v.screen(x0 * z, y0 * z), q = v.screen(x1 * z, y1 * z); return {x: b.left + Math.min(p.x, q.x), y: b.top + Math.min(p.y, q.y), w: Math.abs(q.x - p.x), h: Math.abs(q.y - p.y), soft: !round, round: !!round}; }
  function splitDone(c) { var f = c.k.tool === 'flats' && c.k.flatting(); return !!f && !!f.a && !f.busy; }
  function dabAt(c, l) { var f = c.k.flatting(), z = c.k.art.width / 1200; f.mode = 'paint'; l = l.map(function (p) { return {x: p[0] * z, y: p[1] * z}; }); if (!f.down(l[0])) return; l.slice(1).forEach(function (p) { f.drag(p); }); f.up(l.length < 2); }
  function layerList(c) { return c.d.phone() && c.d.name !== 'layers' ? named('.rail button', '레이어 목록') : null; }
  function rubAt(c, x, y) { var k = c.k, z = k.art.width / 1600; if (!k.begin({x: x * z, y: y * z, force: 0.9, lean: 0, roll: 0}, false)) return; k.extend([{x: (x + 60) * z, y: (y + 20) * z, force: 0.9, lean: 0, roll: 0}, {x: (x + 130) * z, y: (y + 10) * z, force: 0.9, lean: 0, roll: 0}]); k.end(); }
  var NEXT = {base: 'tint', tint: 'mask', mask: 'balloon', balloon: 'scene', scene: 'moving', moving: 'body', body: 'toon', toon: ''};
  AB.lessons = [
    {id: 'base', icon: 'brush', ko: '처음 그리기', note: '선 긋기, 굵기, 색, 되돌리기, 레이어', open: newArt(1600, 1200), steps: [
      {text: ['종이에 선을 하나 그어 보세요. 마우스를 누른 채 움직이면 됩니다.', '종이에 손가락이나 펜으로 선을 하나 그어 보세요.'], at: paper, start: function (c) { if (c.k.tool !== 'brush') c.k.use('brush'); return lines(c); }, done: function (c) { return lines(c) > c.s; }},
      {text: '이 밀대를 위로 끌면 선이 굵어집니다. 아래 밀대는 진하기입니다.', at: function () { return q('.dials .vbar'); }, start: function (c) { return c.k.tip.size + '/' + c.k.tip.opacity; }, done: function (c) { return !c.d.dialBusy && c.k.tip.size + '/' + c.k.tip.opacity !== c.s; }, hold: 300},
      {text: '마음에 드는 색을 골라 보세요.', at: function (c) { return c.d.phone() ? c.d.name === 'color' ? q('.pop') : q('.rail .dot') : q('.dock .hold'); }, start: function (c) { return c.k.color; }, done: function (c) { return c.k.color !== c.s; }, hold: 900, end: function (c) { if (c.d.phone() && c.d.name === 'color') c.d.shut(); }, auto: function (c) { c.k.setColor(0x2F7FD0); }},
      {text: '고른 색으로 하나 더 그려 보세요.', at: paper, start: lines, done: function (c) { return lines(c) > c.s; }},
      {text: ['잘못 그었을 때는 이 단추로 되돌립니다. Ctrl Z를 눌러도 됩니다.', '잘못 그었을 때는 이 단추로 되돌립니다. 두 손가락으로 종이를 톡 눌러도 됩니다.'], at: function () { return named('.bar button', '되돌리기'); }, done: function (c) { return c.k.future.length > 0; }, auto: function (c) { c.k.undo(); }},
      {text: '레이어를 하나 더합니다. 밑그림과 색을 다른 레이어에 두면 따로 고칠 수 있습니다.', at: function (c) { return named('button', '새 레이어') || (c.d.phone() ? named('.rail button', '레이어 목록') : null); }, start: function (c) { return c.k.art.sheets.length; }, done: function (c) { return c.k.art.sheets.length > c.s; }, end: function (c) { if (c.d.phone() && c.d.name === 'layers') c.d.shut(); }, auto: function (c) { c.k.add(); }},
      {text: '그림은 그리는 대로 이 브라우저에 저장됩니다. PNG나 PSD 파일로 내려받을 때는 이 단추를 누르세요.', at: function () { return q('.bar .save'); }, tell: true}
    ]},
    {id: 'tint', icon: 'flats', ko: '선 그림에 색 깔기', note: '자동 밑색, 칸 누르기, 끌어서 칠하기', open: newArt(1200, 1200), ready: drawChild, steps: [
      {text: '채우기 도구를 고릅니다.', at: function () { return tool('fill', '채우기'); }, done: function (c) { return c.k.tool === 'fill' || c.k.tool === 'flats'; }, auto: function (c) { c.k.use('fill'); }},
      {text: '자동 밑색을 누르면 선으로 막힌 칸마다 색이 깔립니다.', at: function (c) { return named('.options button', '자동 밑색') || (c.k.tool === 'flats' ? paper(c) : tool('fill', '채우기')); }, done: splitDone, hold: 500, auto: function (c) { c.d.flats(); }},
      {text: '얼굴에 칠할 색을 골라 보세요.', at: function (c) { return c.d.phone() ? c.d.name === 'color' ? q('.pop') : q('.rail .dot') : q('.dock .hold'); }, start: function (c) { return c.k.color; }, done: function (c) { return c.k.color !== c.s; }, hold: 900, end: function (c) { if (c.d.phone() && c.d.name === 'color') c.d.shut(); }, auto: function (c) { c.k.setColor(0xFFE0C8); }},
      {text: '얼굴을 눌러 보세요. 그 칸만 색이 바뀝니다.', at: function (c) { return area(c, 575, 575, 630, 630, true); }, start: lines, done: function (c) { return lines(c) > c.s; }, auto: function (c) { if (c.k.tool !== 'flats') c.d.flats(); else dabAt(c, [[602, 602]]); }},
      {text: '머리색을 골라 두었습니다. 머리에서 묶은 머리까지 끌어 보세요. 지나간 칸이 한 번에 칠해집니다.', at: function (c) { return area(c, 205, 205, 995, 670); }, start: function (c) { c.k.setColor(0x8A5A44); return lines(c); }, done: function (c) { return lines(c) > c.s && !c.d.view.active; }, hold: 300, auto: function (c) { if (c.k.tool === 'flats') dabAt(c, [[600, 270], [420, 400], [290, 420]]); }},
      {text: '다 칠하면 완료를 누릅니다. 선을 그리던 레이어로 돌아갑니다.', at: function (c) { return named('.options button', '완료') || paper(c); }, done: function (c) { return c.k.tool !== 'flats'; }, auto: function (c) { c.k.use('brush'); }},
      {text: '색은 선 아래의 밑색 레이어에 있습니다. 나중에 자동 밑색을 다시 누르면 이어서 고칠 수 있습니다.', at: function (c) { return q('.llist') || named('.rail button', '레이어 목록') || paper(c); }, tell: true}
    ]},
    {id: 'mask', icon: 'veil', ko: '마스크와 폴더', note: '지우지 않고 가리기, 되살리기, 묶어 두기', open: newArt(1600, 1200), ready: function (c) { return !AB.figures.may() ? drawChild(c) : c.k.addDoll('cat', T('고양이'), {x: 800, foot: 1130, high: 900}, true).then(function () { c.k.art.acts = []; c.k.past.length = 0; c.k.tell('undo'); c.k.tell('layers'); }); }, steps: [
      {text: '레이어 목록에서 마스크를 누르세요.', at: function (c) { return layerList(c) || q('.lmore button', '마스크') || paper(c); }, done: function (c) { return !!c.k.veil && c.k.onVeil; }, end: function (c) { if (c.d.phone() && c.d.name === 'layers') c.d.shut(); }, auto: function (c) { c.k.makeVeil(); }},
      {text: '지우개로 고양이를 문질러 보세요. 지워지는 것이 아니라 가려집니다.', at: function (c) { return c.k.tool === 'eraser' ? paper(c) : tool('eraser', '지우개'); }, start: function (c) { if (c.k.veil) c.k.pickVeil(true); if (c.k.tool !== 'eraser') c.k.use('eraser'); return lines(c); }, done: function (c) { return c.k.onVeil && c.k.tool === 'eraser' && lines(c) > c.s; }, hold: 300, auto: function (c) { c.k.pickVeil(true); c.k.use('eraser'); rubAt(c, 760, 620); }},
      {text: '붓으로 같은 곳을 칠하면 다시 나타납니다.', at: function (c) { return c.k.tool === 'brush' ? paper(c) : tool('brush', '브러시'); }, start: lines, done: function (c) { return c.k.onVeil && c.k.tool === 'brush' && lines(c) > c.s; }, hold: 300, auto: function (c) { c.k.pickVeil(true); c.k.use('brush'); rubAt(c, 760, 620); }},
      {text: '이 단추로 마스크에서 나갑니다.', at: function (c) { return named('.options button', '그림으로 돌아가기') || paper(c); }, done: function (c) { return !c.k.onVeil; }, auto: function (c) { c.k.pickVeil(false); }},
      {text: '폴더로 묶기를 누르면 레이어를 모아 함께 옮기고 함께 가릴 수 있습니다.', at: function (c) { return layerList(c) || named('.lbar button', '폴더로 묶기') || paper(c); }, start: function (c) { return (c.k.art.folders || []).length; }, done: function (c) { return (c.k.art.folders || []).length > c.s; }, hold: 500, auto: function (c) { c.k.makeFolder(); }},
      {text: '레이어를 폴더 안으로 끌어 넣을 수 있고, 폴더를 끌면 안의 레이어가 모두 따라옵니다.', at: function (c) { return q('.llist') || named('.rail button', '레이어 목록') || paper(c); }, end: function (c) { if (c.d.phone() && c.d.name === 'layers') c.d.shut(); }, tell: true}
    ]},
    {id: 'balloon', icon: 'comic', ko: '말풍선과 효과음', note: '대사 쓰기, 꼬리 맞추기, 효과음 넣기', open: newArt(1600, 1200), ready: function (c) { return !AB.figures.may() ? null : c.k.addDoll('cat', T('고양이'), {x: 620, foot: 1130, high: 760}, true).then(function () { c.k.art.acts = []; c.k.past.length = 0; c.k.tell('undo'); }); }, steps: [
      {text: '말풍선 도구를 고릅니다.', at: function () { return tool('comic', '말풍선 · 효과음'); }, done: function (c) { return c.k.tool === 'comic'; }, auto: function (c) { c.k.use('comic'); }},
      {text: '마음에 드는 말풍선을 눌러 종이에 넣어 보세요.', at: function (c) { return q('.comicgrid.talks') || q('.comicform .seg button') || tool('comic', '말풍선 · 효과음') || paper(c); }, done: function (c) { return comics(c).some(function (x) { return x.form && x.form.say; }); }, auto: function (c) { c.k.use('comic'); c.u.add({id: AB.uid(), form: AB.newBalloon('talk', c.k.unit, T('대사를 써 주세요'))}); c.d.open('comic'); }},
      {text: '고양이가 할 말을 써 보세요. 풍선이 글에 맞춰 커집니다.', at: function (c) { return q('.comicform textarea') || paper(c); }, start: function (c) { var f = say(c); return f ? f.say.text : ''; }, done: function (c) { var f = say(c); return !!f && !!f.say.text.trim() && f.say.text !== c.s; }, hold: 1500, auto: function (c) { if (say(c)) { c.u.edit(function (f) { f.say.text = T('안녕!'); }, true); if (c.d.panel && c.d.panel.refresh) c.d.panel.refresh(true); } }},
      {text: '주황색 점을 고양이 쪽으로 끌어 보세요. 꼬리가 따라갑니다.', at: function (c) { return knob(c, 'tail') || paper(c); }, start: function (c) { var f = say(c); if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); c.d.reveal(); return f ? f.tail + '/' + f.reach : ''; }, done: function (c) { var f = say(c); return !!f && !c.u.grab && f.tail + '/' + f.reach !== c.s; }, hold: 200},
      {text: '이번에는 효과음입니다. 목록으로 돌아가 효과음을 누르고, 하나를 골라 넣어 보세요.', at: function (c) { var tab = q('.comicform .seg button:nth-child(2)'); return q('.comicgrid.sounds') || (say(c) || c.u.item() ? q('.comicacts .chip') : tab) || tab || tool('comic', '말풍선 · 효과음'); }, start: function (c) { return comics(c).length; }, done: function (c) { return comics(c).length > c.s && comics(c).some(function (x) { return x.words; }); }, auto: function (c) { c.u.add({id: AB.uid(), words: AB.newSound(AB.lang === 'en' ? 'MEOW' : '야옹', 'cute')}); }},
      {text: '모서리의 네모를 끌면 커지고, 위의 동그라미를 끌면 돌아갑니다.', at: function (c) { return knob(c, 'size') || paper(c); }, start: function (c) { var x = c.u.item(); return x ? JSON.stringify((x.words || x.form).place) : ''; }, done: function (c) { var x = c.u.item(); return !!x && !c.u.grab && JSON.stringify((x.words || x.form).place) !== c.s; }, hold: 200},
      {text: '넣은 뒤에도 글자로 남아 있습니다. 두 번 누르면 대사를 다시 고칠 수 있습니다.', at: paper, tell: true}
    ]},
    {id: 'scene', icon: 'scene', ko: '배경 넣기', note: '장소 고르기, 둘러보기, 시간 바꾸기', open: newArt(1600, 1200), steps: [
      {text: '배경 단추를 누릅니다.', at: function () { return top('입체 배경'); }, done: function (c) { return !!trip(c); }, auto: function (c) { c.d.closeMenu(); c.d.travel(); }},
      {text: '장소를 하나 골라 보세요. 위의 이름을 누르면 다른 묶음이 나옵니다.', at: function () { return q('[data-part="places"]') || top('입체 배경'); }, start: function (c) { var t = trip(c); return t ? t.shot.place : ''; }, done: function (c) { var t = trip(c); return !!t && t.shot.place !== c.s && t.ready && !t.loading; }, hold: 500, auto: function (c) { var t = trip(c); if (t) t.go(t.shot.place === 'park' ? 'cafe' : 'park'); }},
      {text: ['그림을 끌어 둘러보세요. 휠을 굴리면 앞뒤로 걷습니다.', '그림을 끌어 둘러보세요. 두 손가락으로는 걷습니다.'], at: paper, start: function (c) { var t = trip(c); return t ? [t.shot.turn, t.shot.tilt, t.shot.x, t.shot.z].join() : ''; }, done: function (c) { var t = trip(c); return !!t && !c.d.view.active && [t.shot.turn, t.shot.tilt, t.shot.x, t.shot.z].join() !== c.s; }, hold: 700, auto: function (c) { var t = trip(c); if (t) t.change(function (s) { s.look(14, 0); }); }},
      {text: '시간을 바꿔 보세요. 하늘과 빛이 달라집니다.', at: function () { return q('[data-part="when"] .seg') || top('입체 배경'); }, start: function (c) { var t = trip(c); return t ? t.shot.hour : 0; }, done: function (c) { var t = trip(c); return !!t && t.shot.hour !== c.s; }, hold: 500, scroll: true, auto: function (c) { var t = trip(c); if (t) t.choose('hour', t.shot.hour ? 0 : 1); }},
      {text: '마음에 들면 그림에 넣습니다.', at: function () { return q('.tripbar .save') || top('입체 배경'); }, done: function (c) { return !c.k.trip && c.k.art.sheets.some(function (s) { return s.place; }); }, auto: function (c) { var t = trip(c); if (t && !t.busy) t.put(); }},
      {text: '색과 선이 두 레이어로 들어갔습니다. 배경 레이어를 고르고 한 번 더 누르면 장소와 시간을 다시 바꿀 수 있습니다.', at: function (c) { return q('.llist') || named('.rail button', '레이어 목록') || paper(c); }, tell: true}
    ]},
    {id: 'moving', icon: 'motion', ko: '움직이는 캐릭터', note: '캐릭터 넣기, 동작 고르기, 영상으로 저장', open: newArt(1200, 1200), steps: [
      {text: '움직임 단추를 누르고 캐릭터 넣기를 고릅니다.', at: function () { return inMenu('캐릭터 넣기') || q('.bar .motions'); }, done: function () { return !!q('.folkbook'); }, auto: function (c) { c.d.closeMenu(); AB.folkBook(c.d); }},
      {text: '캐릭터를 하나 골라 보세요.', at: function () { return q('.folkbook .folk[data-doll="pupil"]') || q('.folkbook') || inMenu('캐릭터 넣기') || q('.bar .motions'); }, done: function (c) { return !!c.k.cast && !q('.dialog'); }, hold: 300, auto: function (c) { if (AB.dialog.close && q('.folkbook')) AB.dialog.close(null); c.k.addDoll('pupil', T('여학생')); }},
      {text: '동작을 눌러 보세요. 바로 바뀝니다.', at: function () { var b = q('[data-routine="dance"]'); return b ? b.parentNode : q('.bar .motions'); }, start: function (c) { return c.k.cast ? c.k.cast.act.routine : ''; }, done: function (c) { return !!c.k.cast && c.k.cast.act.routine !== c.s; }, hold: 1600, scroll: true, auto: function (c) { if (c.k.cast) { c.k.changeAct(function (a) { a.routine = 'dance'; a.times = 2; }); c.k.perform(); } }},
      {text: '같은 차림표에서 눈과 꽃잎을 날리고, GIF나 영상으로 저장합니다.', at: function () { return q('.bar .motions'); }, tell: true}
    ]},
    {id: 'body', icon: 'doll', ko: '자세 인형 보고 그리기', note: '자세 고르기, 관절 끌기, 따라 그리기', open: newArt(1600, 1200), steps: [
      {text: '인형 단추를 누르고 자세 인형을 고릅니다.', at: function () { return inMenu('자세 인형 넣기') || inMenu('자세 인형') || named('.bar button', '자세 인형과 3D 사물') || named('.bar button', '더보기'); }, done: function (c) { var t = trip(c, true); return !!t && t.ready; }, auto: function (c) { c.d.closeMenu(); if (!c.k.trip) c.d.pose(); }},
      {text: '자세를 하나 골라 보세요.', at: function () { return q('[data-part="poses"] .placerow') || q('.trip'); }, start: function (c) { var t = trip(c, true); return t && t.dolls() ? t.doll(8) : -1; }, done: function (c) { var t = trip(c, true); return !!t && t.dolls() > 0 && t.doll(8) !== c.s; }, hold: 700, scroll: true, auto: function (c) { var t = trip(c, true); if (t && t.ready) t.pose(5); }},
      {text: '손이나 발의 점을 끌어 보세요. 팔과 다리가 따라옵니다. 빈 곳을 끌면 옆에서도 볼 수 있습니다.', at: paper, start: function (c) { var t = trip(c, true); return t ? t.past.length : 0; }, done: function (c) { var t = trip(c, true); return !!t && !c.d.view.active && t.past.length > c.s; }, hold: 500, auto: function (c) { var t = trip(c, true); if (t) t.mirror(); }},
      {text: '자세가 좋으면 그림에 넣습니다.', at: function () { return q('.tripbar .save') || named('.bar button', '더보기'); }, done: function (c) { return !c.k.trip && c.k.art.sheets.some(function (s) { return s.doll; }); }, auto: function (c) { var t = trip(c, true); if (t && !t.busy) t.put(); }},
      {text: '흐린 인형 위에 새 레이어가 생겼습니다. 인형을 따라 그린 뒤, 인형 레이어의 눈 단추를 눌러 숨기세요.', at: paper, tell: true}
    ]},
    {id: 'toon', icon: 'toon', ko: '웹툰 한 화 만들기', note: '칸 나누기, 이어 붙이기, 올릴 파일', page: true, open: function () { return AB.toons.make(T('연습 웹툰'), 1, 1600).then(function (t) { return AB.toons.fresh(t.id, AB.toonLengths(1600)[0][1]); }).then(function (x) { return AB.toonPage(x.toon.id); }); }, steps: [
      {text: '한 화는 그림 여러 장으로 이어집니다. 첫 그림을 눌러 열어 보세요.', at: function () { return q('.trow .tpic'); }, done: function (c) { return !!c.d; }, auto: function (c) { if (c.p) c.p.edit(c.p.toon.pieces[0].id); }},
      {text: '칸 나누기 도구를 고릅니다.', at: function () { return tool('cut', '칸 나누기'); }, done: function (c) { return !!c.k && c.k.tool === 'cut'; }, auto: function (c) { if (c.k) c.k.use('cut'); }},
      {text: '칸 모양을 하나 고르세요.', at: function () { return q('.cutgrid') || tool('cut', '칸 나누기'); }, done: function (c) { return !!c.k && cells(c) > 1; }, scroll: true, auto: function (c) { if (c.k) { c.k.use('cut'); c.k.cutting().style(1); } }},
      {text: '칸 위로 선을 죽 그어 보세요. 그은 대로 칸이 나뉩니다.', at: function (c) { return c.k ? paper(c) : null; }, start: function (c) { if (c.k) { if (c.k.tool !== 'cut') c.k.use('cut'); c.k.cutting().use('slice'); c.k.cutting().choose(-1); if (c.d.phone()) c.d.shut(); } return c.k ? cells(c) : 0; }, done: function (c) { return !!c.k && cells(c) > c.s; }, hold: 200},
      {text: '이제 한 화의 목록으로 돌아갑니다. 그린 것은 저장됩니다.', at: function () { return q('.desk .bar .ib'); }, done: function (c) { return !!c.p && !c.d; }, hold: 300, auto: function (c) { if (c.d) c.d.leave(); }},
      {text: '아래에 그림을 하나 더 잇습니다. 길이를 고르면 바로 열립니다.', at: function () { return q('.tnew'); }, scroll: true, start: function (c) { return c.p ? c.p.toon.pieces.length : 1; }, done: function (c) { return !!c.d && !!c.d.toon && c.d.toon.pieces.length > c.s; }, hold: 300, auto: function (c) { if (c.p) c.p.fresh(AB.toonLengths(1600)[0][1]); }},
      {text: '위 그림의 끝이 함께 보여서 이어 그리기 쉽습니다. 다시 목록으로 가 보세요.', at: function () { return q('.desk .bar .ib'); }, done: function (c) { return !!c.p && !c.d; }, hold: 300, auto: function (c) { if (c.d) c.d.leave(); }},
      {text: '여백을 눌러 두 그림 사이를 벌리거나 좁혀 보세요.', at: function () { return q('.tgapbox') || q('.tgapsize'); }, scroll: true, start: function (c) { return c.p && c.p.toon.pieces[0] ? c.p.toon.pieces[0].gap : 0; }, done: function (c) { return !!c.p && !!c.p.toon.pieces[0] && c.p.toon.pieces[0].gap !== c.s; }, hold: 900},
      {text: '다 그리면 여기에서 올리는 곳에 맞는 크기로 잘라 파일로 저장합니다.', at: function () { return q('.toonpage header .main'); }, tell: true}
    ]}
  ];

  // ================================================================ 짚어 주는 손
  function Coach(lesson) {
    var c = this; this.lesson = lesson; this.i = -1; this.s = null; this.held = 0; this.lost = 0; this.wait = true; this.where = '';
    this.halo = h('div.halo', {hidden: true}); this.count = h('span'); this.text = h('p', {role: 'status'}); this.hint = h('p.coachhint', {hidden: true, text: T('이 단추 안에 있습니다.')}); this.bar = h('div.coachbar', lesson.steps.map(function () { return h('i'); })); this.foot = h('div.coachfoot');
    this.card = h('div.coach', {role: 'dialog', 'aria-label': T('사용법')}, [h('div.coachtop', [AB.icon(lesson.icon, 18), h('b', {text: T(lesson.ko)}), this.count, h('span.gap'), AB.button('close', T('그만 배우기'), function () { c.stop(); }, {size: 18})]), this.text, this.hint, this.bar, this.foot]); this.card.hidden = true;
    ['pointerdown', 'keydown', 'wheel'].forEach(function (n) { c.card.addEventListener(n, function (e) { e.stopPropagation(); }); }); document.body.appendChild(this.halo); document.body.appendChild(this.card); this.timer = setInterval(function () { c.beat(); }, BEAT);
  }
  Coach.prototype = {
    look: function () { this.d = AB.now() && !AB.now().leaving && !AB.now().el.querySelector('.wait') ? AB.now() : null; this.k = this.d ? this.d.easel : null; this.p = AB.toonNow(); if (this.p && this.p.gone) this.p = null; this.u = this.k ? this.k.talking() : null; return this.lesson.page && this.i < 1 ? !!this.p : !!this.k || !!(this.lesson.page && this.p); },
    begin: function () { var c = this, l = this.lesson; if (this.wait !== true) return; this.wait = 'busy'; Promise.resolve(l.ready ? l.ready(this) : null).catch(function (e) { console.error(e); }).then(function () { if (c.gone) return; c.wait = false; c.next(); }); },
    next: function () {
      var c = this, l = this.lesson, o; this.i++; this.held = 0; this.passed = false; this.scrolled = false; this.hint.hidden = true; o = this.step = l.steps[this.i]; if (!o) { this.finish(); return; } this.look(); this.s = o.start && (this.k || this.p) ? o.start(this) : null; this.say(Array.isArray(o.text) ? T(o.text[AB.room.touch ? 1 : 0]) : T(o.text)); this.count.textContent = (this.i + 1) + ' / ' + l.steps.length; Array.prototype.forEach.call(this.bar.children, function (e, n) { e.className = n < c.i ? 'did' : n === c.i ? 'now' : ''; });
      var last = this.i === l.steps.length - 1; this.foot.textContent = ''; if (o.tell) this.foot.appendChild(h('button.chip.main', {type: 'button', text: last ? T('다 봤습니다') : T('다음'), onclick: function () { c.next(); }})); else this.foot.appendChild(h('button.link', {type: 'button', text: T('건너뛰기'), onclick: function () { c.skip(); }})); this.card.classList.remove('good'); this.card.hidden = false; this.where = ''; this.halo.classList.remove('calm'); clearTimeout(this.dim); this.dim = setTimeout(function () { c.halo.classList.add('calm'); }, 1500); this.beat();
    },
    say: function (t) { this.text.textContent = t; },
    // 못 하겠으면 대신 해 주고 넘어간다
    skip: function () { var o = this.step; if (this.passed || !this.look()) return; if (o.auto && !(o.done && o.done(this))) { try { o.auto(this); } catch (e) { console.error(e); } this.skipped = Date.now(); return; } this.end(o); this.next(); },
    end: function (o) { if (o.end && this.k) try { o.end(this); } catch (e) { console.error(e); } },
    pass: function () { var c = this; this.passed = true; this.skipped = 0; this.card.classList.add('good'); this.halo.hidden = true; setTimeout(function () { if (c.gone) return; c.look(); c.end(c.step); c.next(); }, 620); },
    beat: function () {
      if (this.gone) return; var on = this.look(), o = this.step, l = this.lesson, e, r; if (this.wait) { if (on) this.begin(); else if ((this.lost += BEAT) > 20000) this.stop(); return; }
      // 그림판도 웹툰 화면도 아닌 곳으로 나가면 조용히 그만둔다
      if (!this.d && !this.p) { this.halo.hidden = true; if (q('.shelf .lead') && (this.lost += BEAT) > 700 || (this.lost += BEAT) > 30000) this.stop(); return; } this.lost = 0; if (!o || this.passed) return; if (!l.page && !this.k) return;
      try { if (!o.tell && o.done(this)) { this.held += BEAT; if (this.held > (o.hold || 0)) { this.pass(); return; } } else this.held = 0; e = o.at(this); } catch (x) { console.error(x); e = null; }
      if (this.skipped && Date.now() - this.skipped > 9000) { this.skipped = 0; this.end(o); this.next(); return; }
      if (e && e.getBoundingClientRect) { if (o.scroll && !this.scrolled) { this.scrolled = true; r = e.getBoundingClientRect(); if (r.top < 60 || r.bottom > innerHeight - 20) e.scrollIntoView({block: 'center'}); } this.hint.hidden = !!o.tell || !inside(e); r = e.getBoundingClientRect(); r = clip({x: r.left, y: r.top, w: r.width, h: r.height}, e.parentNode.closest('.pop, .trip, .dialog, .dock')); } else { r = e; this.hint.hidden = true; } this.point(r);
    },
    // 짚는 테두리와 설명 칸의 자리
    point: function (r) {
      var W = innerWidth, H = innerHeight, g = this.halo, c = this.card, x0, y0, x1, y1, key; if (r) { var pad = r.round ? 0 : r.soft ? -5 : 5; x0 = Math.max(3, r.x - pad); y0 = Math.max(3, r.y - pad); x1 = Math.min(W - 3, r.x + r.w + pad); y1 = Math.min(H - 3, r.y + r.h + pad); if (x1 - x0 < 12 || y1 - y0 < 12) r = null; } g.hidden = !r; if (r) { g.style.left = x0 + 'px'; g.style.top = y0 + 'px'; g.style.width = x1 - x0 + 'px'; g.style.height = y1 - y0 + 'px'; g.classList.toggle('round', !!r.round); }
      var w = c.offsetWidth, z = c.offsetHeight, pop = shown(document.querySelector('.pop')), keep = []; key = [r ? [x0, y0, x1, y1].map(function (v) { return Math.round(v / 6); }).join() : '-', w, z, W, H, pop ? pop.offsetHeight : 0].join('/'); if (key === this.where) return; this.where = key;
      if (pop) keep.push([pop.getBoundingClientRect(), 3000 / (w * z)]); if (typing()) keep.push([document.activeElement.getBoundingClientRect(), 1.5]); if (r && r.round && this.k) { var on = paper(this); if (on) keep.push([{left: on.x, top: on.y, right: on.x + on.w, bottom: on.y + on.h}, 2400 / (w * z)]); } var spots = [[W / 2 - w / 2, 58], [W / 2 - w / 2, H - z - 78], [70, 58], [W - w - 12, 58], [70, H - z - 16], [W - w - 12, H - z - 78], [W / 2 - w / 2, H / 2 - z / 2]], best = null, low = 1e12; if (r) { var mx = (x0 + x1) / 2 - w / 2, my = (y0 + y1) / 2 - z / 2; spots = [[mx, y1 + 12], [mx, y0 - z - 12], [x1 + 12, my], [x0 - w - 12, my], [x1 + 12, y0], [x0 - w - 12, y0]].concat(spots); }
      function over(x, y, a, b, c, d) { return Math.max(0, Math.min(x + w, c) - Math.max(x, a)) * Math.max(0, Math.min(y + z, d) - Math.max(y, b)); }
      spots.forEach(function (s, i) { var x = Math.min(W - w - 8, Math.max(8, s[0])), y = Math.min(H - z - 8, Math.max(8, s[1])), v = i * 30 + (r ? over(x, y, x0, y0, x1, y1) * (r.soft ? 0.6 : 8) + Math.hypot(x + w / 2 - (x0 + x1) / 2, y + z / 2 - (y0 + y1) / 2) * 0.6 : 0); keep.forEach(function (k) { v += over(x, y, k[0].left, k[0].top, k[0].right, k[0].bottom) * k[1]; }); if (v < low) { low = v; best = [x, y]; } }); c.style.left = Math.round(best[0]) + 'px'; c.style.top = Math.round(best[1]) + 'px';
    },
    finish: function () {
      var c = this, l = this.lesson, n = AB.lessons.find(function (x) { return x.id === NEXT[l.id]; }), done = Object.assign({}, AB.keep.get('lessons', {})); done[l.id] = true; AB.keep.set('lessons', done); this.step = null; this.halo.hidden = true; this.count.textContent = ''; Array.prototype.forEach.call(this.bar.children, function (e) { e.className = 'did'; }); this.say(T('다 해 보셨습니다. 이 그림에 이어서 그려도 됩니다.')); this.foot.textContent = ''; this.foot.appendChild(h('button.link', {type: 'button', text: T('닫기'), onclick: function () { c.stop(); }})); if (n) this.foot.appendChild(h('button.chip.main', {type: 'button', text: T('다음') + ': ' + T(n.ko), onclick: function () { AB.startLesson(n); }})); this.where = ''; this.point(null);
    },
    stop: function () { if (this.gone) return; this.gone = true; clearInterval(this.timer); clearTimeout(this.dim); this.halo.remove(); this.card.remove(); if (run === this) run = null; }
  };
  // 여는 단추(더보기, 다른 도구, 레이어 목록)를 짚고 있는가
  function inside(e) { var t = e.getAttribute('aria-label'); return !!t && ['더보기', '다른 도구', '레이어 목록'].some(function (x) { return T(x) === t; }); }
  // 창 밖으로 넘친 만큼은 짚지 않는다
  function clip(r, box) { if (!box) return r; var b = box.getBoundingClientRect(), x = Math.max(r.x, b.left + 5), y = Math.max(r.y, b.top + 5), z = Math.min(r.x + r.w, b.right - 5), v = Math.min(r.y + r.h, b.bottom - 5); return z - x < 12 || v - y < 12 ? r : {x: x, y: y, w: z - x, h: v - y}; }
  function typing() { var e = document.activeElement; return e && /TEXTAREA|INPUT/.test(e.tagName) && shown(e); }
  // 그리던 그림은 저장하고 나온 뒤에 연습 그림을 연다
  AB.startLesson = function (l) {
    if (run) run.stop(); var d = AB.now(), p = AB.toonNow(); function go() { AB.store.ask(); run = new Coach(l); Promise.resolve(l.open()).catch(function (e) { console.error(e); if (run) run.stop(); AB.toast(T('저장하지 못했습니다')); }); }
    if (d) { if (d.easel.trip) d.easel.trip.close(); d.leave(go); } else { if (p) p.leave(); go(); }
  };
  AB.lessonNow = function () { return run; };
  AB.lessonBook = function () {
    var done = AB.keep.get('lessons', {}) || {}; if (run) run.stop();
    return AB.dialog(T('사용법'), [h('p', {text: T('하나를 고르면 연습 그림이 열리고, 눌러야 할 곳을 차례로 짚어 줍니다. 하나에 1~2분이면 됩니다.')}), h('div.lessonlist', AB.lessons.map(function (l) { return h('button', {type: 'button', 'data-lesson': l.id, onclick: function () { AB.dialog.close(l); }}, [h('span.lessonicon', [AB.icon(l.icon, 24)]), h('span', [h('b', {text: T(l.ko)}), h('small', {text: T(l.note)})]), done[l.id] ? h('span.did', {title: T('해 봤습니다')}, [AB.icon('check', 18)]) : AB.icon('chevron', 18)]); }))], []).then(function (l) { if (l) AB.startLesson(l); });
  };
})();
