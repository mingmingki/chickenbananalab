/* ABCHICKEND DRAWING 웹판 - 움직임 화면: 캐릭터 모음과 만들기, 관절 · 자세 · 움직임, 날리는 것과 카메라. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, h = AB.h, T = AB.T, P = AB.panels, A = AB.act;
  function pc(v) { return Math.round(v * 100) + '%'; } function head(t) { return h('h4', {text: T(t)}); } function note(t) { return h('p.note', {text: T(t)}); } function chips(l) { return h('div.chips', l); } function round(v) { return v; }
  function low(e) { return h('div.tip.bad', [h('span', {text: T('캐릭터를 불러오지 못했습니다. 인터넷 연결을 확인해 주세요.')}), AB.chip(T('다시'), false, e)]); }

  // ================================================================ 내 캐릭터: 이 브라우저에 보관한다
  AB.ownFolk = {
    list: function () { return AB.keep.get('folk', []) || []; },
    keep: function (o) { AB.keep.set('folk', [o].concat(this.list().filter(function (x) { return x.id !== o.id && !(x.look === o.look && (x.name === o.name || !x.name)); })).slice(0, 60)); },
    remove: function (id) { AB.keep.set('folk', this.list().filter(function (x) { return x.id !== id; })); }
  };
  // 그림 여러 장을 한꺼번에 그려 넣는다. list: [{canvas, doll, part, life}]
  function fill(list) { return AB.figures.draw(list.map(function (l) { return Object.assign({doll: l.doll}, l.life || {}); })).then(function (r) { list.forEach(function (l, i) { AB.figures.onto(l.canvas, r[i], l.part); }); }); }
  function small(w, z) { return h('canvas', {width: w, height: z}); }

  // ---------------------------------------------------------------- 캐릭터 모음
  AB.folkBook = function (d) {
    if (!AB.figures.may()) { AB.toast(T('이 브라우저에서는 움직임을 쓸 수 없습니다. 새 버전으로 올려 주세요.')); return Promise.resolve(); }
    var box = h('div.book.folkbook'), wait = h('div.busyrow', [h('i')]);
    function put(doll, name) { AB.dialog.close({doll: doll, name: name}); }
    function draw() {
      box.textContent = ''; var jobs = [], own = AB.ownFolk.list(), mine = h('div.folks', [h('button.folk.make', {type: 'button', 'data-make': true, onclick: function () { AB.dialog.close({make: true}); }}, [h('span.face', [AB.icon('plus', 34)]), h('b', {text: T('나만의 캐릭터 만들기')})])]), all = h('div.folks');
      function tile(doll, name, more) { var c = small(200, 300), b = h('button.folk', {type: 'button', 'data-doll': doll, onclick: function () { put(doll, name); }}, [h('span.face', [c]), h('b', {text: name})]); jobs.push({canvas: c, doll: doll}); return more ? h('div.owned', [b, more]) : b; }
      own.forEach(function (o) { var n = o.name || T('내 캐릭터'); mine.appendChild(tile(o.look, n, h('div.ownacts', [AB.button('edit', T('고치기') + ' ' + n, function () { AB.dialog.close({make: true, own: o}); }, {size: 17}), AB.button('trash', T('지우기') + ' ' + n, function () { AB.ownFolk.remove(o.id); draw(); }, {size: 17})]))); });
      AB.folk.forEach(function (f) { all.appendChild(tile(f[0], T(f[1]))); }); [wait, head('내 캐릭터 모음'), mine, head('준비된 캐릭터'), all].forEach(function (x) { box.appendChild(x); });
      wait.hidden = false; fill(jobs).then(function () { wait.hidden = true; }, function (e) { console.error(e); box.textContent = ''; box.appendChild(low(draw)); });
    }
    draw(); var a = AB.dialog(T('캐릭터 넣기'), [note('누르면 그림에 들어와 바로 움직입니다. 걷기, 춤추기 같은 동작은 넣은 뒤에 고릅니다.'), box], []), e = document.querySelector('.dialog'); if (e) e.classList.add('broad');
    return a.then(function (r) { if (!r) return null; if (r.make) return (r.own ? Promise.resolve(r.own) : AB.figures.info('pupil').then(function (i) { return {id: AB.uid(), name: '', look: i.look}; })).then(function (o) { return AB.maker(o, {}); }).then(function (o) { if (!o) return AB.folkBook(d); AB.ownFolk.keep(o); return add(o.look, o.name || T('내 캐릭터')); }); return add(r.doll, r.name); }).catch(function (e) { console.error(e); AB.toast(T('캐릭터를 불러오지 못했습니다. 인터넷 연결을 확인해 주세요.')); });
    function add(doll, name) { return d.easel.addDoll(doll, name); }
  };

  // ---------------------------------------------------------------- 캐릭터 만들기: 머리, 얼굴, 몸, 옷, 신발, 소품
  var HEAD = [195, 70, 610, 610], FACE = [310, 240, 380, 380], CHEST = [170, 590, 660, 660], LEGS = [200, 890, 600, 600], FEET = [280, 1090, 440, 440], EXTRA = [195, 106, 610, 610], WHOLE = [0, 0, 1000, 1580], ONE = ['square', 'round', 'sun'];
  // own: {id, name, look}. 고친 것을 돌려주고, 그만두면 null이다. o.dresses: 그림 안의 인물을 바꾸는 중
  AB.maker = function (own, o) {
    var look = AB.readLook(own.look), name = own.name || '', first = AB.writeLook(look), past = [], page = AB.keep.get('makerPage', 'hair'), marks = [], turn = 0, blink = 0, gone = false, view = small(760, 1200), stage = h('div.mstage', [view]), tabs = h('div.shelfrow.mtabs'), body = h('div.mbody'), all = null;
    var PAGES = [['hair', '헤어스타일'], ['face', '얼굴'], ['body', '몸'], ['clothes', '옷'], ['legs', '다리와 신발'], ['extras', '소품']]; if (!PAGES.some(function (p) { return p[0] === page; })) page = 'hair';
    function set(f, soft) { var was = AB.writeLook(look); f(look); if (AB.writeLook(look) === was) return; if (!soft) { past.push(was); if (past.length > 80) past.shift(); } refresh(); }
    function round(icon, label, f) { return AB.button(icon, label, f, {kind: 'mround', size: 21}); }
    var back = round('undo', T('되돌리기'), function () { var l = past.pop(); if (l) { look = AB.readLook(l); draw(); refresh(); } }); stage.appendChild(h('div.mtools', [back, round('heart', T('내 캐릭터에 보관하기'), function () { AB.ownFolk.keep({id: own.id, name: name, look: AB.writeLook(look)}); AB.toast(T('내 캐릭터에 보관했습니다.')); }), round('dice', T('아무거나 뽑기'), function () { AB.figures.random().then(function (r) { if (gone) return; past.push(AB.writeLook(look)); look = AB.readLook(r); draw(); refresh(); }); })]));
    // 고를 것마다 지금 캐릭터에 입혀 본 모습이 보인다
    function grid(key, part, title, list, tall) {
      var g = h('div.mgrid' + (tall ? '.tall' : ''), {role: 'group', 'aria-label': title}); (list || all[key]).forEach(function (v, n) {
        var c = small(tall ? 120 : 132, tall ? 190 : 132), b = h('button', {type: 'button', 'data-v': key + '.' + v, 'aria-label': title + ' ' + (n + 1), onclick: function () { set(function (l) { put(l, key, v, true); }); }}, [c]); g.appendChild(b);
        marks.push({canvas: c, part: part, on: function () { var on = key === 'extras' ? look.extras.indexOf(v) >= 0 : look[key] === v; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false'); }, doll: function () { var l = Object.assign({}, look, {extras: look.extras.slice()}); if (!tall) { l.build = 'small'; l.wide = 0.5; } put(l, key, v, false); return AB.writeLook(l); }}); }); return g;
    }
    function put(l, key, v, tap) { if (key !== 'extras') { l[key] = v; if (key === 'top' && v === 'hanbok' && l.low !== 'trousers') l.low = 'long'; return; } var has = l.extras.indexOf(v) >= 0; if (has) { if (tap) l.extras = l.extras.filter(function (x) { return x !== v; }); return; } if (ONE.indexOf(v) >= 0) l.extras = l.extras.filter(function (x) { return ONE.indexOf(x) < 0; }); l.extras = l.extras.concat([v]); }
    function colours(title, key, list) {
      var row = h('div.mcolours', {role: 'group', 'aria-label': T(title)}); list.forEach(function (c, n) { var b = h('button', {type: 'button', 'data-c': key + '.' + n, style: 'background:' + AB.hex(c), 'aria-label': T(title) + ' ' + (n + 1), onclick: function () { set(function (l) { l[key] = c; }); }}); row.appendChild(b); marks.push({on: function () { b.classList.toggle('on', look[key] === c); }}); });
      var i = h('input', {type: 'color', value: AB.hex(look[key]).toLowerCase(), 'aria-label': T(title), oninput: function () { set(function (l) { l[key] = AB.fromHex(i.value); }, true); }}); marks.push({on: function () { if (document.activeElement !== i) i.value = AB.hex(look[key]).toLowerCase(); }}); row.appendChild(i); return h('div.mpart', [head(title), row]);
    }
    function toggle(t, key) { return AB.toggle(T(t), look[key], function (v) { set(function (l) { l[key] = v ? 1 : 0; }); }); }
    function draw() {
      if (!all) return; tabs.textContent = ''; body.textContent = ''; marks = []; PAGES.forEach(function (p) { var c = AB.chip(T(p[1]), p[0] === page, function () { page = p[0]; AB.keep.set('makerPage', page); draw(); refresh(); body.scrollTop = 0; }); c.dataset.page = p[0]; tabs.appendChild(c); }); function add() { Array.prototype.forEach.call(arguments, function (x) { body.appendChild(x); }); }
      if (page === 'hair') add(grid('style', HEAD, T('헤어스타일')), colours('머리 색', 'hair', all.hairs));
      if (page === 'face') add(grid('mood', FACE, T('얼굴')), colours('눈 색', 'eyes', all.irises), toggle('긴 속눈썹', 'lashes'), toggle('나이 든 얼굴', 'old'));
      if (page === 'body') { var i = h('input', {type: 'text', maxlength: '20', value: name, placeholder: T('내 캐릭터'), 'aria-label': T('이름'), oninput: function () { name = i.value.trim(); }}); add(grid('build', WHOLE, T('몸'), null, true), AB.dial(T('마르게 · 넓게'), {min: 0, max: 1, value: look.wide, show: pc}, function (v, f) { set(function (l) { l.wide = Math.round(v * 1000) / 1000; }, !f); }), colours('피부색', 'skin', all.skins)); if (!o.dresses) add(h('label.line', [h('span', {text: T('이름')}), i])); }
      if (page === 'clothes') add(grid('top', CHEST, T('옷')), colours('바탕색', 'main', all.cloths), colours('둘째 색', 'second', all.cloths));
      if (page === 'legs') { var s = h('div.mpart', [head('양말'), grid('socks', FEET, T('양말'))]); marks.push({on: function () { s.hidden = look.low === 'trousers'; }}); add(grid('low', LEGS, T('바지와 치마')), colours('바지와 치마 색', 'legs', all.cloths), s, h('div.mpart', [head('신발'), grid('shoe', FEET, T('신발'))]), colours('신발 색', 'shoes', all.cloths)); }
      if (page === 'extras') add(grid('extras', EXTRA, T('소품')), colours('소품 색', 'accent', all.cloths)); if (o.dresses) add(note('자세는 그대로 두고 캐릭터를 새로 그립니다. 위에 직접 덧그린 것은 사라지며, 되돌리기로 살릴 수 있습니다.'));
      var on = tabs.querySelector('.on'); if (on) tabs.scrollLeft = on.offsetLeft - (tabs.clientWidth - on.offsetWidth) / 2;
    }
    function refresh() { var me = ++turn, l = marks.filter(function (m) { return m.canvas; }), now = AB.writeLook(look); back.disabled = !past.length; marks.forEach(function (m) { m.on(); }); fill([{canvas: view, doll: now}].concat(l.map(function (m) { return {canvas: m.canvas, doll: m.doll(), part: m.part, get stop() { return me !== turn; }}; }))).catch(function (e) { console.error(e); }); }
    function wink() { blink = setTimeout(function () { var l = AB.writeLook(look); fill([{canvas: view, doll: l, life: {shut: true}}]).then(function () { return new Promise(function (y) { setTimeout(y, 140); }); }).then(function () { if (gone) return; return fill([{canvas: view, doll: AB.writeLook(look)}]); }).then(function () { if (!gone) wink(); }, function () { /* 다음에 */ }); }, 2800); }
    var box = h('div.maker', [stage, h('div.mside', [tabs, body])]), a = AB.dialog(T(o.dresses ? '머리 · 옷 · 얼굴' : '나만의 캐릭터 만들기'), [box], [{text: T('취소'), value: function () { return null; }}, {text: T(o.dresses ? '이 모습으로 바꾸기' : '그림에 넣기'), main: true, value: function () { return {id: own.id, name: name, look: AB.writeLook(look), same: AB.writeLook(look) === first}; }}]), e = document.querySelector('.dialog'); if (e) { e.classList.add('broad'); e.classList.add('making'); }
    AB.figures.choices().then(function (c) { if (gone) return; all = c; draw(); refresh(); wink(); }, function (e) { console.error(e); body.textContent = ''; body.appendChild(low(function () { AB.dialog.close(null); })); }); return a.then(function (r) { gone = true; clearTimeout(blink); return r; });
  };

  // ================================================================ 움직임을 고치는 칸에서 함께 쓰는 것
  // 밀대를 끄는 동안에는 칸을 새로 그리지 않는다(잡고 있던 밀대가 사라진다)
  function Panel(name, draw) {
    var self = h('div.form.' + name), held = false, stale = false; self.draw = function () { if (held) { stale = true; return; } stale = false; var at = self.scrollTop; self.textContent = ''; draw(self); self.scrollTop = at; }; self.add = function () { Array.prototype.forEach.call(arguments, function (x) { if (x) self.appendChild(x); }); };
    self.dial = function (t, o, f) { return AB.dial(T(t), o, function (v, first) { held = true; f(v, first); }, function () { held = false; if (stale) self.draw(); }); }; return self;
  }
  AB.Panel = Panel;
  function playRow(d, self) {
    var k = d.easel, on = !!(k.show || k.starting), b = h('button.wide.play' + (on ? '' : '.main'), {type: 'button', disabled: !on && !k.lively(), onclick: function () { if (k.show || k.starting) k.still(); else k.perform(); }}, [k.starting ? h('i.turning') : AB.icon(on ? 'stop' : 'play', 18), h('span', {text: T(on ? '멈추기' : '움직임 보기')})]);
    return h('div.playrow', [b, self.dial('한 바퀴 시간', {min: 1, max: 12, step: 0.5, value: k.art.loop || 3, show: function (v) { return (Math.round(v * 2) / 2) + T('초'); }}, function (v, first) { k.changeMotion(function (a) { a.loop = v; }, !!first); })]);
  }
  function saveRow(d) { return d.easel.lively() ? h('button.wide', {type: 'button', 'data-film': true, onclick: function () { AB.filmDialog(d); }}, [AB.icon('film', 19), h('span', {text: T('GIF · 영상으로 저장')})]) : null; }

  // ---------------------------------------------------------------- 관절 · 자세 · 움직임
  P.act = function (d) {
    var k = d.easel, more = false, self = new Panel('actform', draw); self.gone = function () { k.closeAct(); };
    function go(p) { var c = k.cast; if (!c) return; k.still(); if (p === 'joints' || (p === 'pose' && c.pose >= 0) || (p === 'motion' && c.pose < 0)) k.showPose(-1); c.page = p; c.chosen = -1; k.see(); self.draw(); self.scrollTop = 0; }
    function start(f) { k.startAct(f); }
    function draw() {
      var c = k.cast, a = c && c.act; if (!a) return; if (!a.joints.length && c.page !== 'motion') begin(); else { self.add(AB.seg([['joints', T('관절')], ['pose', T('자세')], ['motion', T('움직임')]], c.page, go)); if (c.page === 'joints') joints(c, a); else if (c.page === 'pose') pose(c, a); else motion(c, a); }
      if (k.art.sheets.length > 1) { self.add(h('button.wide.fold' + (more ? '.on' : ''), {type: 'button', 'aria-expanded': more ? 'true' : 'false', onclick: function () { more = !more; self.draw(); }}, [h('span', {text: T('함께 움직이는 레이어') + ' ' + a.sheets.length}), AB.icon('chevron', 18)])); if (more) self.add(chips(k.art.sheets.slice().reverse().map(function (s) { var on = a.sheets.indexOf(s.id) >= 0; return AB.chip(s.name || T('레이어'), on, function () { k.togglePart(s.id); }, on ? 'check' : null); }))); }
    }
    // 무엇인가요?
    function choice(icon, t, n, kind) { return h('button.choice', {type: 'button', 'data-kind': kind, onclick: function () { k.setJoints(kind); }}, [AB.icon(icon, 26), h('span', [h('b', {text: T(t)}), h('small', {text: T(n)})]), AB.icon('right', 18)]); }
    function busy(c) { return c.busy ? h('div.busyrow', [h('i'), h('span', {text: T('관절을 준비하는 중')})]) : null; }
    function begin() { self.add(note('이 레이어에 그린 것은 무엇인가요?'), busy(k.cast), choice('stand', '사람', '머리, 팔, 다리를 알아서 찾습니다', 'person'), choice('paw', '동물이나 물건', '원하는 곳을 잡아당겨 움직입니다', 'thing'), choice('bounce', '관절 없이', '통째로 움직입니다: 튀기, 흔들기, 흐르기', 'none')); }
    function chosen(c, a) {
      var j = a.joints[c.chosen]; if (!j) return; var p = j.part, arm = [4, 5, 7, 8].indexOf(p) >= 0, leg = [10, 11, 13, 14].indexOf(p) >= 0, loose = p === 15; if (!arm && !leg && !loose) return;
      self.add(h('div.card', [head(leg ? '이 다리' : arm ? '이 팔' : '이 점'), chips([[1, '앞에'], [0, '그린 그대로'], [-1, '뒤에']].map(function (x) { return AB.chip(T(x[1]), j.depth === x[0], function () { k.setDepth(x[0]); }); }).concat(loose ? [AB.chip(T('이 점 빼기'), false, function () { k.removeJoint(); }, 'trash')] : []))]));
    }
    function joints(c, a) {
      self.add(note(c.person ? '점을 실제 관절 위치로 옮기세요. 머리카락이나 꼬리에는 그림을 눌러 점을 더할 수 있습니다.' : '잡고 싶은 곳을 누르세요. 점을 끌면 움직입니다.'), busy(c)); chosen(c, a); var next = h('button.wide.main', {type: 'button', 'data-next': true, disabled: c.busy, text: T('관절 위치 맞음'), onclick: function () { go('pose'); }}); self.add(next);
      if (c.person) { var s = AB.toggle(T('치마, 원피스, 긴 옷'), c.skirt, function (v) { k.setSkirt(v); }, T('두 다리가 한 장의 옷 뒤에 있습니다')); s.querySelector('input').disabled = c.busy; self.add(s); }
      self.add(head('다시 찾기'), chips([AB.chip(T('사람'), false, function () { k.setJoints('person'); }, 'stand'), AB.chip(T('동물이나 물건'), false, function () { k.setJoints('thing'); }, 'paw'), AB.chip(T('관절 없이'), false, function () { k.setJoints('none'); }, 'close')]));
    }
    function pose(c, a) {
      self.add(note(c.person ? '손, 발, 머리, 허리를 끌어 보세요. 팔다리는 저절로 따라옵니다.' : '점을 끌어 보세요. 나머지는 따라옵니다.'), busy(c)); chosen(c, a);
      if (c.pose >= 0) { self.add(h('div.linerow', [h('b', {text: T('자세') + ' ' + (c.pose + 1)}), h('button.chip.main', {type: 'button', 'data-back': true, text: T('다 됐습니다'), onclick: function () { k.showPose(-1); c.page = 'motion'; if (k.lively()) k.perform(); self.draw(); }})]), h('div.pair', [h('button.wide', {type: 'button', disabled: !c.bent, text: T('원래대로'), onclick: function () { k.straighten(); }}), h('button.wide', {type: 'button', disabled: a.poses.length < 2, text: T('이 자세 지우기'), onclick: function () { k.removePose(c.pose); c.page = 'motion'; self.draw(); }})])); return; }
      self.add(h('button.wide.main', {type: 'button', 'data-keep': true, disabled: !c.bent || c.busy, text: T('이 자세를 그림에 적용'), onclick: function () { k.keepPose(); }}), h('div.pair', [h('button.wide', {type: 'button', 'data-straight': true, disabled: !c.bent, text: T('원래대로'), onclick: function () { k.straighten(); }}), h('button.wide', {type: 'button', 'data-use': true, disabled: !c.bent || c.busy, text: T('움직임에 사용'), onclick: function () { k.addPose(); k.showPose(-1); c.page = 'motion'; k.perform(); self.draw(); }})]));
    }
    function speed(v, f) { return self.dial('한 바퀴에 몇 번', {min: 1, max: 12, step: 1, value: v}, f); }
    function motion(c, a) {
      self.add(playRow(d, self)); if (A.hasFace(a)) { var dress = AB.chip(T('머리 · 옷 · 얼굴'), false, function () { AB.figures.info(a.doll).then(function (i) { k.still(); return AB.maker({id: AB.uid(), name: a.name, look: i.look}, {dresses: true}); }).then(function (r) { if (r && !r.same) return k.dress(r.look).then(function (ok) { if (ok) AB.ownFolk.keep({id: r.id, name: a.name, look: r.look}); if (k.cast && k.lively()) k.perform(); }); if (k.lively()) k.perform(); }); }, 'shirt'); dress.hidden = true; AB.figures.info(a.doll).then(function (i) { dress.hidden = !i.look; }, function () { /* 없는 채로 */ }); self.add(chips([AB.chip(T('눈 깜빡이기'), a.blinks, function () { start(function (a) { a.blinks = !a.blinks; }); }, 'eye'), AB.chip(T('말하기'), a.talks, function () { start(function (a) { a.talks = !a.talks; }); }, 'mouth'), dress])); }
      if (c.person) self.add(head('캐릭터 동작'), chips(AB.routines.map(function (r) { var b = AB.chip(T(r[1]), a.routine === r[0], function () { c.move = null; start(function (a) { if (a.routine === r[0]) a.routine = null; else { a.routine = r[0]; a.times = r[3]; } }); }, r[2]); b.dataset.routine = r[0]; return b; })));
      var acts = a.routine || a.poses.length > 1; if (acts && !(c.move && a.moves.some(function (m) { return m.kind === c.move; }))) { self.add(speed(a.times, function (v, first) { k.changeAct(function (a) { a.times = v; }, !!first); })); if (a.routine) self.add(self.dial('세기', {min: 0, max: 1, value: a.force, show: pc}, function (v, first) { k.changeAct(function (a) { a.force = v; }, !!first); })); }
      if (a.joints.length) { self.add(head('내가 만든 자세'), chips(a.poses.map(function (p, n) { return AB.chip(String(n + 1), false, function () { k.showPose(n); c.page = 'pose'; self.draw(); }, 'stand'); }).concat([AB.chip(T('새 자세'), false, function () { k.still(); k.showPose(-1); k.addPose(); c.page = 'pose'; self.draw(); }, 'plus')]))); if (a.poses.length > 1 && a.routine) self.add(h('button.wide', {type: 'button', text: T('내 자세로 움직이기'), onclick: function () { start(function (a) { a.routine = null; }); }})); }
      self.add(head(a.joints.length ? '전체 움직임' : '움직임'), chips(AB.moves.map(function (m) { var on = a.moves.some(function (x) { return x.kind === m[0]; }), b = AB.chip(T(m[1]), on, function () { if (on && c.move === m[0]) { c.move = null; start(function (a) { a.moves = a.moves.filter(function (x) { return x.kind !== m[0]; }); }); } else if (on) { c.move = m[0]; self.draw(); } else { c.move = m[0]; start(function (a) { a.moves.push(AB.newMove(m[0])); }); } }, m[2]); b.classList.toggle('open', on && c.move === m[0]); b.dataset.move = m[0]; return b; })));
      if (a.moves.length + (acts ? 1 : 0) > 1) self.add(note('여러 움직임이 함께 나옵니다. 누르면 고치고, 한 번 더 누르면 뺍니다.')); var i = a.moves.findIndex(function (m) { return m.kind === c.move; }); if (i >= 0) settings(a.moves[i], i); self.add(saveRow(d)); if (!k.reel && (acts || a.moves.length)) self.add(h('button.wide', {type: 'button', 'data-bake': true, onclick: function () { AB.bakeActs(d); }}, [AB.icon('reel', 19), h('span', {text: T('장으로 바꿔 한 장씩 고치기')})]));
    }
    function settings(m, i) {
      var box = h('div.card'), way = m.kind === 'wind' ? ['왼쪽을 잡고', '위를 잡고', '오른쪽을 잡고', '아래를 잡고'] : ['오른쪽으로', '아래로', '왼쪽으로', '위로']; function set(f, first) { k.changeAct(function (a) { if (a.moves[i]) f(a.moves[i]); }, first); } function add(x) { box.appendChild(x); }
      add(head(AB.moves.find(function (x) { return x[0] === m.kind; })[1])); add(speed(m.times, function (v, first) { set(function (m) { m.times = v; }, !!first); }));
      if (m.kind === 'spin') add(chips([AB.chip(T('오른쪽으로'), m.force >= 0.5, function () { set(function (m) { m.force = 1; }); }, 'redo'), AB.chip(T('왼쪽으로'), m.force < 0.5, function () { set(function (m) { m.force = 0; }); }, 'undo')])); else if (m.kind !== 'drift') add(self.dial(m.kind === 'blink' ? '보이는 시간' : '세기', {min: 0, max: 1, value: m.force, show: pc}, function (v, first) { set(function (m) { m.force = v; }, !!first); }));
      if (['cross', 'drift', 'wind'].indexOf(m.kind) >= 0) add(chips([0, 90, 180, 270].map(function (w, n) { return AB.chip(T(way[n]), m.way === w, function () { set(function (m) { m.way = w; }); }, ['right', 'down', 'left', 'up'][n]); }))); add(self.dial('늦게 시작', {min: 0, max: 1, value: m.start, show: pc}, function (v, first) { set(function (m) { m.start = v; }, !!first); })); self.add(box);
    }
    self.draw(); return self;
  };

  // ---------------------------------------------------------------- 그림 전체: 날리는 것과 카메라
  P.life = function (d) {
    var k = d.easel, self = new Panel('lifeform', draw), shot = null; self.gone = function () { k.still(); };
    function set(f, first) { k.changeMotion(f, first); }
    function draw() {
      var f = k.art.fall, z = k.art.lens; self.add(playRow(d, self), head('날리는 것'), chips([AB.chip(T('없음'), !f, function () { set(function (a) { delete a.fall; }); })].concat(AB.falls.map(function (x) { var b = AB.chip(T(x[1]), !!f && f.kind === x[0], function () { if (!f || f.kind !== x[0]) set(function (a) { a.fall = AB.newFall(x[0]); }); }, x[2]); b.dataset.fall = x[0]; return b; }))));
      if (f) { [['개수', 'amount'], ['크기', 'size'], ['속도', 'speed']].forEach(function (x) { self.add(self.dial(x[0], {min: 0, max: 1, value: f[x[1]], show: pc}, function (v, first) { set(function (a) { a.fall = Object.assign({}, a.fall); a.fall[x[1]] = v; }, !!first); })); }); if (f.kind !== 'stars' && f.kind !== 'glow') self.add(self.dial('바람', {min: -1, max: 1, value: f.wind, show: function (v) { return Math.abs(v) < 0.04 ? T('없음') : (v < 0 ? '← ' : '→ ') + pc(Math.abs(v)); }}, function (v, first) { set(function (a) { a.fall = Object.assign({}, a.fall, {wind: Math.abs(v) < 0.04 ? 0 : v}); }, !!first); })); }
      self.add(head('카메라'), chips([AB.chip(T('없음'), !z, function () { set(function (a) { delete a.lens; }); })].concat(AB.lenses.map(function (x) { var b = AB.chip(T(x[1]), !!z && z.kind === x[0], function () { if (!z || z.kind !== x[0]) set(function (a) { a.lens = Object.assign({force: 0.4, back: true, x: 0.5, y: 0.5}, a.lens || {}, {kind: x[0]}); }); }, x[2]); b.dataset.lens = x[0]; return b; }))));
      if (z) { self.add(self.dial('세기', {min: 0, max: 1, value: z.force, show: pc}, function (v, first) { set(function (a) { a.lens = Object.assign({}, a.lens, {force: v}); }, !!first); })); if (z.kind !== 'shake' && z.kind !== 'beat') self.add(AB.toggle(T('갔다가 돌아오기'), z.back, function (v) { set(function (a) { a.lens = Object.assign({}, a.lens, {back: v}); }); })); if (['closer', 'away', 'beat'].indexOf(z.kind) >= 0) self.add(head('바라보는 곳'), aim(z)); } self.add(saveRow(d));
    }
    // 작은 그림 위의 점이 카메라가 가는 곳이다
    function aim(z) {
      if (!shot) { k.engine.touch(k.engine.box()); k.compose(); shot = k.engine.small(k.engine.whole, 520); } var a = k.art, s = Math.min(260 / a.width, 150 / a.height), dot = h('i'), c = h('div.aim', {role: 'slider', tabindex: '0', 'aria-label': T('바라보는 곳'), style: 'width:' + Math.max(40, a.width * s) + 'px;height:' + Math.max(40, a.height * s) + 'px'}, [shot, dot]), first = true, at = {x: z.x, y: z.y};
      function look() { dot.style.left = at.x * 100 + '%'; dot.style.top = at.y * 100 + '%'; c.setAttribute('aria-valuetext', pc(at.x) + ', ' + pc(at.y)); } function put(x, y) { at = {x: Math.min(1, Math.max(0, x)), y: Math.min(1, Math.max(0, y))}; look(); set(function (a) { a.lens = Object.assign({}, a.lens, at); }, first ? undefined : false); first = false; } function go(e) { var b = c.getBoundingClientRect(); put((e.clientX - b.left) / b.width, (e.clientY - b.top) / b.height); }
      c.onpointerdown = function (e) { e.preventDefault(); c.setPointerCapture(e.pointerId); first = false; k.acting = true; k.push(k.step()); k.acting = false; go(e); c.onpointermove = go; }; c.onpointerup = c.onpointercancel = function () { c.onpointermove = null; first = true; }; c.onkeydown = function (e) { var m = {ArrowLeft: [-0.05, 0], ArrowRight: [0.05, 0], ArrowUp: [0, -0.05], ArrowDown: [0, 0.05]}[e.key]; if (!m) return; e.preventDefault(); e.stopPropagation(); first = false; put(at.x + m[0], at.y + m[1]); first = true; }; look(); return c;
    }
    self.draw(); return self;
  }; void round;
})();
