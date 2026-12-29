/* ABCHICKEND DRAWING 웹판 - 입체 배경을 고르는 칸: 장소, 보는 자리, 때와 날씨, 그리는 방식. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, h = AB.h, T = AB.T;
  function thumb(p) { return h('img', {src: AB.placeFiles.thumbs.replace('*', p.id), alt: '', loading: 'lazy', draggable: 'false', width: '168', height: '114'}); }
  function tile(p, on, f) { return h('button.place' + (on ? '.on' : ''), {type: 'button', 'data-place': p.id, 'aria-pressed': on ? 'true' : 'false', title: AB.placeName(p), onclick: f}, [thumb(p), h('span', {text: AB.placeName(p)})]); }

  // 모든 장소를 한눈에, 찾기와 함께
  AB.placeBook = function (now) {
    var box = h('div.book'), find = h('input', {type: 'text', 'data-first': AB.room.touch ? null : true, placeholder: T('장소 찾기'), 'aria-label': T('장소 찾기'), oninput: function () { draw(); }});
    function draw() { box.textContent = ''; var w = find.value.trim().toLowerCase(), any = false; AB.placeGroups.forEach(function (g, n) { var l = AB.places.filter(function (p) { return p.group === n && (!w || (p.ko + ' ' + p.en + ' ' + g + ' ' + T(g)).toLowerCase().indexOf(w) >= 0); }); if (!l.length) return; any = true; box.appendChild(h('h4', {text: T(g)})); box.appendChild(h('div.places', l.map(function (p) { return tile(p, p.id === now, function () { AB.dialog.close(p.id); }); }))); }); if (!any) box.appendChild(h('p.note', {text: T('찾는 장소가 없습니다.')})); }
    draw(); var a = AB.dialog(T('모든 배경') + ' ' + AB.places.length, [find, box], []); var d = document.querySelector('.dialog'); if (d) d.classList.add('broad'); return a;
  };

  // 칸 하나. trip은 AB.Scout
  AB.placePanel = function (d, trip) {
    var self = h('div.form.trip-form'), shelf = trip.shot.spot.group, parts = {}; ['shelves', 'places', 'notes', 'eyes', 'when', 'look', 'more'].forEach(function (n) { parts[n] = h('div', {'data-part': n}); self.appendChild(parts[n]); }); function head(t) { return h('h4', {text: t}); } function fill(n, l) { var p = parts[n]; p.textContent = ''; l.forEach(function (x) { if (x) p.appendChild(x); }); }
    function seg(list, now, f) { return AB.seg(list.map(function (x) { return [x[0], T(x[1]), x[2]]; }), now, f); }
    function pickPlace(id) { if (!id || id === trip.shot.place) return; shelf = AB.places.find(function (p) { return p.id === id; }).group; trip.go(id); all(); }
    function centre(row) { requestAnimationFrame(function () { var on = row.querySelector('.on'); if (on) { row.scrollLeft = on.offsetLeft - (row.clientWidth - on.offsetWidth) / 2; row.scrollTop = on.offsetTop + on.offsetHeight <= row.clientHeight ? 0 : on.offsetTop - (row.clientHeight - on.offsetHeight) / 2; } }); }
    function shelves() { var row = h('div.shelfrow', [AB.chip(T('모두') + ' ' + AB.places.length, false, function () { AB.placeBook(trip.shot.place).then(pickPlace); }, 'search')].concat(AB.placeGroups.map(function (g, n) { return AB.chip(T(g), n === shelf, function () { shelf = n; shelves(); places(); }); }))); fill('shelves', [row]); centre(row); }
    function places() { var row = h('div.placerow', AB.places.filter(function (p) { return p.group === shelf; }).map(function (p) { return tile(p, p.id === trip.shot.place, function () { pickPlace(p.id); }); })); fill('places', [row]); centre(row); }
    function notes() { fill('notes', [trip.failed ? h('div.tip.bad', [h('span', {text: T('배경을 불러오지 못했습니다. 인터넷 연결을 확인해 주세요.')}), AB.chip(T('다시'), false, function () { trip.build(); })]) : null, trip.painted ? h('div.tip', [h('span', {text: T('이 배경 레이어에 덧그린 것이 있습니다. 배경을 바꾸면 덧그린 것은 사라집니다.')})]) : null, trip.shot.box ? h('p.note', {text: T('고른 칸 안에만 배경이 들어갑니다.')}) : null, trip.covered ? h('div.tip', [h('span', {text: T('그림이 이 자리를 다 덮고 있어, 뒤에 놓으면 배경이 보이지 않습니다.')}), AB.toggle(T('그림 위에 놓기'), trip.above, function (v) { trip.above = v; trip.look(); d.tripTitle(); look(); })]) : null]); }
    function key(icon, label, way) { var b = AB.button(icon, label, null, {size: 20}); b.onpointerdown = function (e) { e.preventDefault(); try { b.setPointerCapture(e.pointerId); } catch (x) { /* 없으면 그대로 */ } trip.press(icon, way); }; b.onpointerup = b.onpointercancel = b.onlostpointercapture = function () { trip.press(icon, null); }; b.oncontextmenu = function (e) { e.preventDefault(); }; b.onclick = function (e) { if (e.detail === 0) trip.walk(way[0] * 0.7, way[1] * 0.4, way[2] * 0.7); }; b.classList.add('k-' + icon); return b; }
    function eyes() {
      var n = trip.shot.eye(), row = h('div.nums', trip.shot.spot.eyes.map(function (e, i) { return h('button.chip' + (i === n ? '.on' : ''), {type: 'button', 'aria-pressed': i === n ? 'true' : 'false', 'aria-label': T('보는 자리') + ' ' + (i + 1), text: String(i + 1), onclick: function () { trip.change(function (s) { s.stand(e); }); }}); }));
      if (!parts.eyes.firstChild) fill('eyes', [head(T('보는 자리')), h('div.eyes', [h('div.numbox', [row, h('p.note', {text: AB.room.touch ? T('그림을 끌면 둘러보고, 두 손가락으로 걷습니다.') : T('그림을 끌면 둘러보고, 휠이나 화살표 키로 걷습니다.')})]), h('div.pad', [key('up', T('앞으로'), [0, 0, 1]), key('left', T('왼쪽으로'), [-1, 0, 0]), key('down', T('뒤로'), [0, 0, -1]), key('right', T('오른쪽으로'), [1, 0, 0]), key('rise', T('위로'), [0, 1, 0]), key('sink', T('아래로'), [0, -1, 0])])])]); else parts.eyes.querySelector('.nums').replaceWith(row);
    }
    function when() {
      var s = trip.shot, l = [head(T('시간')), seg(AB.hours, s.hour, function (v) { trip.choose('hour', v); more(); })]; if (s.spot.weathers) { l.push(head(T('계절')), seg(AB.seasons, s.season, function (v) { trip.choose('season', v); }), head(T('날씨')), seg(AB.weathers.filter(function (w) { return w[0] !== 4 || s.season === 0 || s.season === 2; }).map(function (w) { return w[0] === 4 && s.season === 2 ? [4, '낙엽', 'leaf'] : w; }), s.weather, function (v) { trip.choose('weather', v); })); }
      if (s.orbMay()) { l.push(AB.toggle(s.hour === 2 ? T('하늘에 달') : T('하늘에 낮은 해'), s.orbSeen(), function (v) { trip.change(function (s) { s.orb = v; }); })); if (s.orbSeen()) l.push(h('button.wide', {type: 'button', text: T('지금 보는 쪽 하늘로 옮기기'), onclick: function () { trip.change(function (s) { s.orbAt = s.turn; }); }})); } fill('when', l);
    }
    function look() { var s = trip.shot; fill('look', [head(T('그리는 방식')), seg(AB.placeStyles, s.style, function (v) { trip.change(function (s) { s.style = v; }); }), trip.above ? null : AB.toggle(T('내 그림을 앞에 보이기'), trip.front, function (v) { trip.front = v; trip.look(); })]); }
    var open = AB.keep.get('placeMore', false);
    function more() {
      var s = trip.shot, box = h('div.morebox'), b = h('button.wide.fold' + (open ? '.on' : ''), {type: 'button', 'aria-expanded': open ? 'true' : 'false', onclick: function () { open = !open; AB.keep.set('placeMore', open); more(); }}, [h('span', {text: T('선 · 시야 · 간판 더 고치기')}), AB.icon('chevron', 18)]); fill('more', [b, open ? box : null]); if (!open) return;
      function pc(v) { return Math.round(v * 100) + '%'; } function dial(n, k, a, z, show) { box.appendChild(AB.dial(T(n), {min: a, max: z, value: s[k], show: show || pc}, function (v) { trip.stir(); trip.change(function (s) { s[k] = v; }); })); } function toggle(n, k) { box.appendChild(AB.toggle(T(n), s[k], function (v) { trip.change(function (s) { s[k] = v; }); })); }
      dial('시야', 'lens', 18, 100, function (v) { return Math.round(v) + '°'; }); dial('선 굵기', 'line', 1, 10, function (v) { return v.toFixed(1); }); dial('손으로 그린 느낌', 'hand', 0, 1); box.appendChild(AB.pickColor(T('선 색'), s.ink, function (c) { trip.stir(); trip.change(function (s) { s.ink = c; }); })); toggle('세로선은 곧게', 'straight'); if (!s.spot.inside) dial('구름', 'clouds', 0, 1); if (s.hour) toggle('불 켜기', 'lamps'); toggle('하늘 칠하기', 'sky');
      box.appendChild(head(T('간판 글자'))); box.appendChild(AB.seg([['ko', '한국어'], ['en', 'English'], ['ja', '日本語'], ['zh', '中文'], ['', T('없음')]], s.words, function (v) { AB.keep.set('placeWords', v); trip.change(function (s) { s.words = v; }); }));
      box.appendChild(head(T('넣을 때'))); box.appendChild(AB.toggle(T('선을 따로 레이어로'), trip.split, function (v) { trip.split = v; AB.keep.set('placeSplit', v); trip.look(); }, T('색만 바꾸거나 선만 지우기 쉽습니다.'))); box.appendChild(AB.toggle(T('원근 안내선 맞추기'), trip.follow, function (v) { trip.follow = v; }, T('이 장소의 원근에 맞춰 사람과 물건을 그릴 수 있습니다.')));
    }
    function all() { shelves(); places(); notes(); eyes(); when(); look(); more(); } var was = trip.shot.place;
    trip.when('change', function () { if (trip.shot.place !== was) { was = trip.shot.place; more(); } eyes(); when(); }).when('moved', eyes).when('state', function () { notes(); d.tripState(); }); all(); return self;
  };
})();
