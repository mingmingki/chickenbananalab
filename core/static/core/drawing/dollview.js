/* ABCHICKEND DRAWING 웹판 - 자세 인형과 3D 사물을 고르는 칸: 자세, 사물, 보는 쪽, 배경 안에 세우기, 몸, 그리는 방식. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, h = AB.h, T = AB.T, N = AB.dollNames, name = AB.dollName;
  var SKINS = [0xF0DFCF, 0xE9B98E, 0xFFFFFF, 0xC9CED6, 0xF2A7A0, 0x9CC4EA, 0xA9D6A5, 0xF6D77A], PAINTS = [0xD6483C, 0xE8A23C, 0xF2D35C, 0x6FA86A, 0x3F8E8C, 0x3E7FD0, 0x8A6CC4, 0xF08FA6, 0xFDFDFB, 0x3A3F47, 0xA9744A];
  var SIDES = [['비스듬히', 28, -8], ['앞', 0, -4], ['옆', 90, -4], ['뒤', 180, -4], ['위에서', 28, -52], ['아래에서', 28, 32]], BONES = {0: '허리', 1: '가슴', 2: '머리', 4: '오른쪽 팔꿈치', 5: '오른손', 7: '왼쪽 팔꿈치', 8: '왼손', 10: '오른쪽 무릎', 11: '오른발', 13: '왼쪽 무릎', 14: '왼발'};
  // 여러 그림이 한 장에 담겨 있다. 몇 번째 칸인지로 보여 준다.
  function cell(file, n, cols, rows) { var x = n % cols, y = Math.floor(n / cols); return h('i.cell', {style: 'background-image:url("' + AB.dollFiles.pictures.replace('*', file) + '");background-size:' + cols * 100 + '% ' + rows * 100 + '%;background-position:' + (cols > 1 ? x / (cols - 1) * 100 : 0) + '% ' + (rows > 1 ? y / (rows - 1) * 100 : 0) + '%'}); }
  function tile(kind, pic, label, on, f, id) { return h('button.place.' + kind + (on ? '.on' : ''), {type: 'button', 'data-id': id, 'aria-pressed': on ? 'true' : 'false', title: label, onclick: f}, [pic, h('span', {text: label})]); }
  AB.thingCells = 6; function shelfOf(n) { return N.things.filter(function (t) { return t[3] === n; }); }
  function thingTile(t, f) { var l = shelfOf(t[3]); return tile('thing', cell('things-' + N.shelves[t[3]][0], l.indexOf(t), AB.thingCells, Math.ceil(l.length / AB.thingCells)), name(t), false, f, t[0]); }

  // 모든 사물을 한눈에, 찾기와 함께. 고른 것의 번호로 답한다.
  AB.thingBook = function () {
    var box = h('div.book'), find = h('input', {type: 'text', 'data-first': AB.room.touch ? null : true, placeholder: T('사물 찾기'), 'aria-label': T('사물 찾기'), oninput: function () { draw(); }}), rows = h('div.shelfrow.jump', N.shelves.map(function (s, n) { return AB.chip(name(s), false, function () { var e = box.querySelector('[data-shelf="' + n + '"]'); if (e) e.scrollIntoView({block: 'start', behavior: 'smooth'}); }); }));
    function draw() { box.textContent = ''; var w = find.value.trim().toLowerCase(), any = false; rows.hidden = !!w; N.shelves.forEach(function (s, n) { var l = shelfOf(n).filter(function (t) { return !w || (t[1] + ' ' + t[2] + ' ' + s[1] + ' ' + s[2]).toLowerCase().indexOf(w) >= 0; }); if (!l.length) return; any = true; box.appendChild(h('h4', {'data-shelf': String(n), text: name(s)})); box.appendChild(h('div.places', l.map(function (t) { return thingTile(t, function () { AB.dialog.close(N.things.indexOf(t)); }); }))); }); if (!any) box.appendChild(h('p.note', {text: T('찾는 사물이 없습니다.')})); }
    draw(); var a = AB.dialog(T('3D 사물') + ' ' + N.things.length, [find, rows, box], []), d = document.querySelector('.dialog'); if (d) d.classList.add('broad'); return a;
  };

  // 칸 하나. trip은 AB.Poser
  AB.dollPanel = function (d, trip) {
    var self = h('div.form.trip-form.dollform'), parts = {}, seen = {}, shelf = 'one', open = AB.keep.get('dollMore', false), had = trip.old; ['notes', 'who', 'poses', 'things', 'view', 'stand', 'body', 'look', 'more', 'end'].forEach(function (n) { parts[n] = h('div', {'data-part': n}); self.appendChild(parts[n]); });
    function head(t) { return h('h4', {text: t}); }
    // 달라진 칸만 새로 그린다(밀어 둔 자리와 누르던 단추가 그대로 있게)
    function fill(n, sign, make) { sign = JSON.stringify(sign); if (seen[n] === sign) return; seen[n] = sign; var p = parts[n], rows = p.querySelector('.placerow'), at = rows ? [rows.scrollLeft, rows.scrollTop] : null; p.textContent = ''; make().forEach(function (x) { if (x) p.appendChild(x); }); rows = p.querySelector('.placerow'); if (rows && at) { rows.scrollLeft = at[0]; rows.scrollTop = at[1]; } }
    function dots(list, now, f, label) { return h('div.mcolours', list.map(function (c, i) { return h('button' + (c === now ? '.on' : ''), {type: 'button', style: 'background:' + AB.hex(c), 'aria-label': label + ' ' + (i + 1), 'aria-pressed': c === now ? 'true' : 'false', onclick: function () { f(c); }}); }).concat([h('label.anycolour', {title: T('다른 색')}, [h('input', {type: 'color', value: AB.hex(now < 0 ? 0xFFFFFF : now).toLowerCase(), 'aria-label': T('다른 색'), onchange: function (e) { f(AB.fromHex(e.target.value)); }})])])); }
    function pc(v) { return Math.round(v * 100) + '%'; } function dial(label, o, live) { return AB.dial(label, o, live, function () { trip.done(); }); } function own() { var l = AB.keep.get('myPoses', []); return Array.isArray(l) ? l : []; }
    function addThing() { AB.thingBook().then(function (n) { if (typeof n !== 'number' || trip.gone) return; if (trip.things() >= AB.thingMost) { AB.toast(T('사물은 열두 개까지 넣을 수 있습니다.')); return; } trip.add(n); }); }

    function notes() { fill('notes', [trip.failed, trip.painted], function () { return [trip.failed ? h('div.tip.bad', [h('span', {text: T('인형을 불러오지 못했습니다. 인터넷 연결을 확인해 주세요.')}), AB.chip(T('다시'), false, function () { trip.build(); })]) : null, trip.painted ? h('div.tip', [h('span', {text: T('이 레이어에 덧그린 것이 있습니다. 바꾸면 덧그린 것은 사라집니다.')})]) : null]; }); }
    function who() { fill('who', [trip.dolls(), trip.who, trip.thing >= 0, trip.things() > 0], function () { var l = [], n = trip.dolls(); function pick(i) { l.push(AB.chip(String(i + 1), trip.thing < 0 && trip.who === i, function () { trip.choose({t: 'whole', i: i}); }, 'stand')); } for (var i = 0; i < n; i++) pick(i); if (n < AB.dollMost) l.push(AB.chip(n ? T('인형 하나 더') : T('인형도 넣기'), false, function () { trip.more(); }, 'plus')); if (n > 1 || n && trip.things()) l.push(AB.chip(T('이 인형 빼기'), false, function () { trip.less(); }, 'trash')); return [h('div.chips.people', l)]; }); }
    function poses() {
      var on = trip.dolls() > 0, mine = own(), kind = on ? trip.doll(0) : 0; fill('poses', [on, shelf, kind, on ? trip.doll(8) : 0, mine.map(function (p) { return p.id; })], function () {
        if (!on) return []; var k = N.kinds[kind][0], l; if (shelf === 'two') l = N.duos.map(function (p, n) { return tile('posture', cell('pairs', n, N.duos.length, 1), name(p), false, function () { trip.duo(n); }, p[0]); });
        else if (shelf === 'mine') l = mine.map(function (p) { return h('div.owned', [tile('posture', h('img', {src: p.pic, alt: '', draggable: 'false'}), T('내 자세'), false, function () { trip.wear(p.doll); }, p.id), h('div.ownacts', [AB.button('trash', T('지우기'), function () { AB.keep.set('myPoses', own().filter(function (x) { return x.id !== p.id; })); poses(); }, {size: 16})])]); });
        else l = N.poses.map(function (p, n) { return tile('posture', cell('pose-' + k, n, 7, 4), name(p), trip.doll(8) === n, function () { trip.pose(n); }, p[0]); });
        return [AB.seg([['one', T('자세') + ' ' + N.poses.length], ['two', T('둘이 함께')], ['mine', T('내 자세') + (mine.length ? ' ' + mine.length : '')]], shelf, function (v) { shelf = v; poses(); }), l.length ? h('div.placerow.postures', l) : h('p.note', {text: T('마음에 드는 자세를 보관해 두면 다른 그림에서도 쓸 수 있습니다.')}), h('div.chips', [AB.chip(T('이 자세 보관하기'), false, keepPose, 'plus'), AB.chip(T('좌우 반전'), false, function () { trip.mirror(); }, 'fliph'), AB.chip(T('바닥에 내리기'), false, function () { trip.land(); }, 'ground')])];
      });
    }
    function keepPose() { var l = own(); if (l.length >= 24) { AB.toast(T('내 자세는 스물네 개까지 보관합니다. 안 쓰는 것을 지워 주세요.')); return; } l = [{id: AB.uid(), doll: trip.copyOf(), pic: trip.portrait().toDataURL('image/webp', 0.8)}].concat(l); AB.keep.set('myPoses', l); shelf = 'mine'; poses(); AB.toast(T('내 자세에 보관했습니다.')); }
    function things() {
      var n = trip.things(), t = trip.item(), l = []; for (var i = 0; i < n; i++) l.push([trip.itemKind(i)[0], trip.itemHeld(i)]);
      fill('things', [l, t, trip.who, trip.dolls()], function () {
        var chips = l.map(function (x, i) { return AB.chip(name(trip.itemKind(i)), trip.thing === i, function () { trip.choose(trip.thing === i ? null : {t: 'thing', i: i}); }, x[1] ? 'hand' : 'cube'); }); if (n < AB.thingMost) { var plus = AB.chip(T('사물 넣기'), false, addThing, 'plus'); plus.classList.add('main'); plus.dataset.add = 'thing'; chips.push(plus); } return [head(T('3D 사물')), h('div.chips', chips), t ? chosen(t) : null];
      });
    }
    function chosen(t) {
      var k = t.name, box = h('div.itembox'), acts = [], base = k[4] === null ? -1 : k[4]; if (trip.dolls() && k[3] === 0) box.appendChild(h('div.chips', [AB.chip(T('오른손'), t.by === trip.who && !t.left, function () { trip.give(trip.who, false); }), AB.chip(T('왼손'), t.by === trip.who && !!t.left, function () { trip.give(trip.who, true); }), AB.chip(T('바닥에 놓기'), t.by < 0, function () { trip.give(-1, false); })]));
      if (trip.dolls() && t.by < 0 && k[5]) acts.push(AB.chip(['bike', 'scooter', 'horse'].indexOf(k[0]) >= 0 ? T('인형 태우기') : T('인형 앉히기'), false, function () { trip.seat(); }, 'seat')); if (trip.things() < AB.thingMost) acts.push(AB.chip(T('하나 더'), false, function () { trip.twin(); }, 'twin')); acts.push(AB.chip(T('이 사물 빼기'), false, function () { trip.drop(); }, 'trash')); box.appendChild(h('div.chips', acts));
      var turn = ((t.turn + 180) % 360 + 360) % 360 - 180; box.appendChild(dial(t.by < 0 ? T('돌리기') : T('기울이기'), {min: -180, max: 180, value: turn, show: function (v) { return Math.round(v) + '°'; }}, function (v) { trip.stir(); trip.setThing(4, v, true); })); box.appendChild(dial(T('크기'), {min: 0.3, max: 3, value: t.size, curve: 1.9, show: pc}, function (v) { trip.stir(); trip.setThing(5, v, true); }));
      if (base >= 0) box.appendChild(dots([base].concat(PAINTS.filter(function (c) { return c !== base; })), t.color < 0 ? base : t.color, function (c) { trip.setThing(6, c); }, T('사물 색'))); return box;
    }
    function view() { var v = trip.v; fill('view', [trip.fixed(), v && !trip.fixed() ? SIDES.map(function (s) { return Math.abs(v[12] - s[1]) < 1 && Math.abs(v[13] - s[2]) < 1; }) : 0], function () { if (!v || trip.fixed()) return []; return [head(T('보는 쪽')), h('div.chips.sides', SIDES.map(function (s) { return AB.chip(T(s[0]), Math.abs(v[12] - s[1]) < 1 && Math.abs(v[13] - s[2]) < 1, function () { trip.face(s[1], s[2]); }); }))]; }); }
    function stand() {
      var l = trip.v ? trip.grounds() : [], on = trip.fixed(); fill('stand', [l.map(function (p) { return p.pair; }), on, trip.ground, on ? trip.v[3] : 0, !!trip.v], function () {
        if (!trip.v) return []; if (!l.length && !on) return [h('p.note', {text: T('입체 배경을 먼저 넣어 두면 인형과 사물을 그 안에 세울 수 있습니다.')})]; var chips = [AB.chip(T('세우지 않기'), !on, function () { trip.leave(); })].concat(l.map(function (p) { var q = AB.places.find(function (x) { return x.id === p.place; }); return AB.chip(q ? AB.placeName(q) : T('입체 배경'), on && trip.ground === p.pair, function () { trip.enter(p); }, 'scene'); }));
        return [head(T('배경 안에 세우기')), h('div.chips.grounds', chips), on ? h('p.note', {text: T('배경과 같은 눈높이와 빛으로 그립니다. 발밑의 둥근 단추를 끌면 바닥 위를 걷고, 휠이나 두 손가락으로 앞뒤로 옮깁니다.')}) : null, on ? dial(T('바닥 높이'), {min: -2, max: 4, value: trip.v[3], show: function (v) { return v.toFixed(1) + ' m'; }}, function (v) { trip.stir(); trip.floor(Math.round(v * 20) / 20); }) : null];
      });
    }
    function body() {
      var on = trip.dolls() > 0; fill('body', [on, on ? [0, 1, 5, 6, 7].map(function (n) { return trip.doll(n); }) : 0], function () {
        if (!on) return []; function hand(label, at) { return h('div.handrow', [h('span', {text: label}), AB.seg(N.hands.map(function (x, n) { return [n, name(x)]; }), trip.doll(at), function (n) { trip.setDoll(at, n); })]); }
        return [head(T('몸')), AB.seg(N.kinds.map(function (k, n) { return [n, name(k)]; }), trip.doll(0), function (n) { trip.kind(n); }), dial(T('마른 몸 · 큰 몸'), {min: 0, max: 1, value: trip.doll(1), show: pc}, function (v) { trip.stir(); trip.setDoll(1, v, true); }), dots(SKINS, trip.doll(7), function (c) { trip.setDoll(7, c); }, T('인형 색')), hand(T('오른손'), 6), hand(T('왼손'), 5)];
      });
    }
    function look() { fill('look', [trip.shot.style, trip.shows()], function () { return [head(T('그리는 방식')), AB.seg(AB.placeStyles.map(function (x) { return [x[0], T(x[1])]; }), trip.shot.style, function (v) { trip.setLook('style', v); }), head(T('자세를 잡는 동안 내 그림')), AB.seg([['full', T('그대로')], ['pale', T('흐리게')], ['none', T('숨기기')]], trip.shows(), function (v) { trip.mine = v; trip.look(); })]; }); }
    function more() {
      var s = trip.shot; fill('more', [open, trip.fixed(), s.line, s.hand, s.ink, trip.v ? [trip.v[4], trip.v[14]] : 0], function () {
        var box = h('div.morebox'), b = h('button.wide.fold' + (open ? '.on' : ''), {type: 'button', 'aria-expanded': open ? 'true' : 'false', onclick: function () { open = !open; AB.keep.set('dollMore', open); more(); }}, [h('span', {text: T('선 · 화각 · 그림자')}), AB.icon('chevron', 18)]); if (!open || !trip.v) return [b];
        if (!trip.fixed()) box.appendChild(dial(T('화각'), {min: 12, max: 110, value: trip.v[14], show: function (v) { return Math.round(v) + '°'; }}, function (v) { trip.stir(); trip.widen(v); })); box.appendChild(AB.dial(T('선 굵기'), {min: 1, max: 10, value: s.line, show: function (v) { return v.toFixed(1); }}, function (v) { trip.stir(); trip.shot.line = v; trip.look(); }, function (v) { trip.setLook('line', v); })); box.appendChild(AB.dial(T('손으로 그린 느낌'), {min: 0, max: 1, value: s.hand, show: pc}, function (v) { trip.stir(); trip.shot.hand = v; trip.look(); }, function (v) { trip.setLook('hand', v); }));
        box.appendChild(AB.pickColor(T('선 색'), s.ink, function (c) { trip.stir(); trip.shot.ink = c; trip.look(); })); box.appendChild(AB.toggle(T('바닥 그림자'), !!trip.v[4], function (v) { trip.shadow(v); })); return [b, box];
      });
    }
    function end() { var on = trip.dolls() > 0; fill('end', [had, on], function () { if (had) return []; return [AB.toggle(T('흐리게 넣고 위에 새 레이어'), on ? trip.trace.doll : trip.trace.thing, function (v) { trip.trace[on ? 'doll' : 'thing'] = v; }, T('인형을 따라 그리기 좋습니다. 끄면 보이는 색 그대로 들어갑니다.'))]; }); }

    // ---- 종이 위에 떠 있는 단추들: 고른 관절을 돌리고 굽히기
    var label = h('b'), pad = h('div.turnpad'), keys = h('div.posekeys', {hidden: true}, [label, pad]), side = h('div.posetools'), hint = h('div.posehint'); d.tripTools = [keys, side, hint]; d.tripTools.forEach(function (e) { d.stage.appendChild(e); });
    function key(icon, text, way) { var b = AB.button(icon, text, null, {size: 20}); b.onpointerdown = function (e) { e.preventDefault(); try { b.setPointerCapture(e.pointerId); } catch (x) { /* 없으면 그대로 */ } trip.press(icon, way); }; b.onpointerup = b.onpointercancel = b.onlostpointercapture = function () { trip.press(icon, null); }; b.oncontextmenu = function (e) { e.preventDefault(); }; b.onclick = function (e) { if (e.detail === 0) { trip.nudge(way[0] * 12, way[1] * 12); trip.done(); } }; return b; }
    function floating() {
      var t = trip.item(), on = trip.ready && !trip.busy && !!(t || trip.whole || trip.joint >= 0), now = JSON.stringify([t && [t.kind, t.by], trip.whole, trip.joint]); keys.hidden = !on; if (on && keys.dataset.now !== now) { keys.dataset.now = now; label.textContent = t ? name(t.name) : trip.whole ? T('인형 전체') : T(BONES[trip.joint]); pad.textContent = ''; [key('turnleft', T('왼쪽으로 돌리기'), [-1, 0]), key('turnright', T('오른쪽으로 돌리기'), [1, 0])].concat(t ? t.by < 0 ? [key('up', T('위로'), [0, 1]), key('down', T('아래로'), [0, -1])] : [] : trip.whole ? [] : [key('bendin', T('앞으로 굽히기'), [0, 1]), key('bendout', T('뒤로 젖히기'), [0, -1])]).forEach(function (b) { pad.appendChild(b); }); }
      var tools = [trip.dolls() > 0, trip.fixed(), trip.ready].join(); if (side.dataset.now !== tools) { side.dataset.now = tools; side.textContent = ''; if (trip.ready) { if (trip.dolls()) side.appendChild(AB.button('fliph', T('좌우 반전'), function () { trip.mirror(); }, {size: 20})); if (!trip.fixed()) side.appendChild(AB.button('fit', T('모두 보이게'), function () { trip.fit(); }, {size: 20})); } }
      hint.hidden = !trip.ready || trip.busy || trip.past.length > 0 || !!had || !trip.dolls(); hint.textContent = AB.room.touch ? T('점을 끌어 자세를 잡으세요. 옆을 끌면 돌려 보고, 두 손가락으로 옮기고 키웁니다.') : T('점을 끌어 자세를 잡으세요. 옆을 끌면 돌려 보고, 휠로 가까이 갑니다.');
    }
    function all() { notes(); who(); poses(); things(); view(); stand(); body(); look(); more(); end(); floating(); d.tripTitle(); d.tripState(); }
    trip.when('change', all).when('moved', floating).when('state', all).when('frame', function () { if (!d.view.moved) d.view.fit(); }).when('open', function () { if (trip.only && !had) addThing(); }); all(); return self;
  };
})();
