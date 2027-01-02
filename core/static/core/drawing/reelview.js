/* ABCHICKEND DRAWING 웹판 - 한 장씩 그리는 애니메이션의 화면: 아래에 놓이는 장들의 줄, 설정 칸, 시작과 불러오기. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, h = AB.h, T = AB.T;
  Object.assign(AB.icons, {
    reel: '<rect x="3.500" y="5" width="17" height="14" rx="2"/><path d="M8 5v14M16 5v14M3.500 9.700H8M3.500 14.300H8M16 9.700h4.500M16 14.300h4.500"/>',
    loop: '<path d="M17.500 6.500H8A4.500 4.500 0 0 0 3.500 11v.5M6.500 17.500H16a4.500 4.500 0 0 0 4.500-4.500v-.5M15 3.800l2.700 2.700L15 9.200M9 14.800l-2.700 2.700L9 20.200"/>',
    swing: '<path d="M4 12h16M7.500 8.500 4 12l3.500 3.500M16.500 8.500 20 12l-3.500 3.500"/>', once: '<path d="M4 12h12M12.500 8l4 4-4 4M20 6v12"/>',
    onion: '<circle cx="14.500" cy="12" r="6"/><path d="M9.800 6.400a6 6 0 0 0 0 11.200M5.800 7.800a6 6 0 0 0 0 8.400"/>',
    between: '<rect x="3" y="6" width="5" height="12" rx="1.200"/><rect x="16" y="6" width="5" height="12" rx="1.200"/><path d="M12 6v2.200M12 10.900v2.200M12 15.800V18"/>',
    newshot: '<rect x="3.500" y="5" width="13" height="14" rx="2"/><path d="M10 9v6M7 12h6M20.500 7.500v9"/>', longer: '<circle cx="12" cy="13" r="7.500"/><path d="M12 9v4l2.600 1.600M9.500 3h5"/>'
  });
  function pc(v) { return Math.round(v * 100) + '%'; } function head(t) { return h('h4', {text: T(t)}); } function note(t) { return h('p.note', {text: T(t)}); } function chips(l) { return h('div.chips', l); }
  function count(n) { return AB.lang === 'en' ? n + (n === 1 ? ' frame' : ' frames') : n + '장'; }
  function seconds(v) { return (v < 9.95 ? v.toFixed(1) : Math.round(v)) + T('초'); }

  // ---------------------------------------------------------------- 시작하기
  AB.newReelArt = function (w, z) { var a = AB.newArt(w, z, ''), r = AB.newFolder(T('애니메이션')), f = AB.newFolder(''); r.reel = AB.tidyReel({}); f.folder = r.id; a.sheets[0].name = T('그림'); a.sheets[0].folder = f.id; a.folders = [r, f]; return a; };
  function welcome(d) { var k = d.easel; if (['brush', 'eraser', 'fill'].indexOf(k.tool) < 0) k.use('brush'); d.shut(); AB.toast(T('첫 장을 그리고 +를 누르면 다음 장이 나옵니다.')); }
  AB.startReel = function (d) {
    var k = d.easel, one = k.art.sheets.length === 1; d.closeMenu(); if (k.trip) return Promise.resolve(); if (k.reel) { d.open('reel'); return Promise.resolve(); } k.still(); if (k.cast) k.closeAct(); k.settle(true); if (one) { k.makeReel('this'); welcome(d); return Promise.resolve(); }
    function way(v, icon, t, n) { return h('button.choice', {type: 'button', 'data-way': v, onclick: function () { AB.dialog.close(v); }}, [AB.icon(icon, 26), h('span', [h('b', {text: T(t)}), h('small', {text: T(n)})]), AB.icon('right', 18)]); }
    return AB.dialog(T('한 장씩 그리기'), [h('div.ways', [way('blank', 'photo', '지금 그림은 배경으로', '그림 위에 빈 장을 놓고 새로 그립니다.'), way('this', 'brush', '고른 레이어가 첫 장', '다른 레이어는 모든 장에 그대로 보입니다.'), way('each', 'layers', '레이어마다 한 장씩', '맨 아래 레이어가 첫 장이 됩니다.')])], []).then(function (v) { if (!v) return; if (k.makeReel(v)) welcome(d); });
  };
  // 사진 여러 장을 차례대로
  AB.photoShots = function (d) {
    var k = d.easel; return AB.chooseFile('image/*', true).then(function (l) {
      var ids, i = 0; if (!l.length) return; l.sort(function (a, b) { return a.name.localeCompare(b.name, undefined, {numeric: true}); }); ids = k.emptyShots(l.length, {name: T('사진')}); if (ids.length && ids.length < l.length) AB.toast(T('이 기기에서 만들 수 있는 만큼만 넣었습니다.') + ' (' + ids.length + ')');
      return (function next() { if (i >= ids.length || k.closed) return; return AB.readImage(l[i]).then(function (c) { k.fillShot(ids[i], c); }, function (e) { AB.toast(e.message); }).then(function () { i++; return next(); }); })();
    });
  };
  // 영상에서 그림을 한 장씩 꺼낸다. 영상은 이 브라우저 안에서만 읽는다.
  function seek(v, t) { return new Promise(function (yes, no) { var timer = setTimeout(done, 4000); function done() { clearTimeout(timer); v.removeEventListener('seeked', done); v.removeEventListener('error', bad); requestAnimationFrame(function () { yes(); }); } function bad() { clearTimeout(timer); no(new Error('video')); } v.addEventListener('seeked', done); v.addEventListener('error', bad); if (Math.abs(v.currentTime - t) < 1e-4 && v.readyState >= 2) { done(); return; } v.currentTime = t; }); }
  AB.bakeActs = function (d) {
    var k = d.easel, a = k.cast && k.cast.act, size = a && k.bakeSize(a), bar, gone = false, close, p; if (!a || k.reel) return Promise.resolve(); if (!size) { AB.toast(T('이 기기에서는 장을 더 만들 수 없습니다. 종이를 작게 하면 더 만들 수 있습니다.')); return Promise.resolve(); }
    return AB.sure(T('장으로 바꿀까요?'), T('관절로 움직이던 것이 한 장씩 그린 그림이 됩니다. 장마다 손으로 고칠 수 있고, 되돌리기로 살릴 수 있습니다.') + ' (' + count(size.n) + ')', T('바꾸기')).then(function (y) {
      if (!y) return; bar = h('i'); p = AB.dialog(T('장으로 만드는 중'), [h('div.making-film', [h('div.meter', [bar]), h('p', {text: T('이 창을 닫지 말고 잠깐 기다려 주세요.')})])], [{text: T('그만두기'), value: function () { return null; }}]); close = AB.dialog.close; p.then(function () { gone = true; });
      return k.bakeAct(a, function (v) { bar.style.width = v * 100 + '%'; }, function () { return gone; }).then(function (ok) { if (!gone) close(null); if (ok) { k.use('brush'); d.shut(); } return ok; }, function (e) { console.error(e); if (!gone) close(null); AB.toast(T('장으로 바꾸지 못했습니다.')); });
    });
  };
  AB.openVideo = function (f) { return new Promise(function (yes, no) { var v = h('video', {muted: true, playsinline: true, preload: 'auto', controls: true}), u = URL.createObjectURL(f), timer = setTimeout(bad, 15000); v.muted = true; function ok() { seek(v, 0.001).then(function () { clearTimeout(timer); v.onerror = null; yes(v); }, bad); } function bad() { clearTimeout(timer); URL.revokeObjectURL(u); no(new Error(T('이 브라우저에서 열 수 없는 영상입니다.'))); } v.onerror = bad; v.onloadedmetadata = function () { v.onloadedmetadata = null; if (isFinite(v.duration)) { ok(); return; } v.currentTime = 1e7; v.ontimeupdate = function () { v.ontimeupdate = null; ok(); }; }; v.again = function () { return AB.openVideo(f); }; v.free = function () { v.pause(); v.removeAttribute('src'); v.load(); URL.revokeObjectURL(u); }; v.src = u; }); };
  AB.videoShots = function (d, file) {
    var k = d.easel; return (file ? Promise.resolve([file]) : AB.chooseFile('video/*')).then(function (l) { return l[0] && AB.openVideo(l[0]); }).then(function (v) {
      if (!v) return; var fps = k.reel ? k.reel.reel.fps : 12, from = 0, trace = true, each = function () { return trace ? 2 : 1; }, free = function () { return Math.max(1, Math.floor(((k.reel ? k.limit() : Math.floor(AB.room.layers / (k.art.width * k.art.height * 4)) - 10) - AB.partsOf(k.art).length) / each())); }, long = Math.min(3, v.duration), out = h('p.note'), a, b;
      function n() { return Math.max(1, Math.min(free(), Math.round(Math.min(long, v.duration - from) * fps))); } function say() { var want = Math.round(Math.min(long, v.duration - from) * fps); out.textContent = count(n()) + ' · ' + fps + T('장/초') + (want > n() ? ' · ' + T('이 기기에서 만들 수 있는 만큼입니다.') : ''); }
      a = AB.dial(T('시작하는 곳'), {min: 0, max: Math.max(0.1, v.duration - 0.1), value: 0, show: seconds}, function (x) { from = x; v.pause(); v.currentTime = x; say(); }); b = AB.dial(T('길이'), {min: 0.2, max: Math.max(0.3, Math.min(20, v.duration)), value: long, show: seconds}, function (x) { long = x; say(); }); say();
      return AB.dialog(T('영상을 장으로'), [h('div.videobox', [v]), a, b, AB.toggle(T('위에 덧그리기'), trace, function (x) { trace = x; say(); }, T('영상은 흐리게 두고, 그 위에 그릴 빈 레이어를 함께 만듭니다.')), out], [{text: T('취소'), value: function () { return null; }}, {text: T('장으로 만들기'), main: true, value: function () { return n(); }}]).then(function (m) {
        if (!m) { v.free(); return; } v.pause(); var bar = h('i'), gone = false, i = 0, W = v.videoWidth, H = v.videoHeight, z = Math.min(1, Math.max(k.art.width / W, k.art.height / H)), c = h('canvas', {width: Math.max(1, Math.round(W * z)), height: Math.max(1, Math.round(H * z))}), g = c.getContext('2d'), ids = k.emptyShots(m, {name: T('영상'), trace: trace}), p = AB.dialog(T('장으로 만드는 중'), [h('div.making-film', [h('div.meter', [bar]), h('p', {text: T('이 창을 닫지 말고 잠깐 기다려 주세요.')})])], [{text: T('그만두기'), value: function () { return null; }}]), close = AB.dialog.close; v.free(); p.then(function () { gone = true; });
        // 화면에 붙였다가 떼어 낸 영상은 사파리에서 다른 때로 넘어가지 않는다. 읽을 영상은 새로 열고, 화면에 붙이지 않는다.
        return v.again().then(function (w) { v = w; return (function next() { if (gone || k.closed || i >= ids.length) return Promise.resolve(); return seek(v, Math.min(v.duration - 0.02, from + (i + 0.5) / fps)).then(function () { g.drawImage(v, 0, 0, c.width, c.height); k.fillShot(ids[i], c); i++; bar.style.width = i / ids.length * 100 + '%'; return next(); }); })(); }).then(function () { v.free(); if (!gone) close(null); if (k.closed) return 0; if (i < ids.length) k.dropShots(ids.slice(i), !i); if (i) { k.turnTo(k.frames().indexOf(k.frameOf(ids[0]))); k.tell('reel'); } return i; }, function (e) { console.error(e); v.free(); if (!gone) close(null); if (!k.closed && i < ids.length) k.dropShots(ids.slice(i), !i); AB.toast(T('이 브라우저에서 열 수 없는 영상입니다.')); });
      });
    }).catch(function (e) { console.error(e); AB.toast(e.message); });
  };

  // ---------------------------------------------------------------- 아래에 놓이는 장들의 줄
  AB.strip = function (d) {
    var k = d.easel, el = null, row, top, play, tally, peek, speed, cells = [], list = [], looks = {}, stale = {}, timer = 0, playing = -1, dragged = false, dragging = false, self;
    function slim() { return d.phone(); }
    function build() {
      play = AB.button('play', T('움직임 보기'), function () { if (k.show || k.starting) k.still(); else if (k.lively()) k.perform(); else AB.toast(T('장이 둘 이상 있어야 움직입니다.')); }, {key: 'P', kind: 'ib.reelplay', size: 22}); tally = h('button.reelcount', {type: 'button', title: T('애니메이션 설정'), onclick: function () { d.flip('reel'); }}); peek = h('button.chip', {type: 'button', title: T('앞뒤 장 비춰 보기') + ' (O)', 'aria-label': T('앞뒤 장 비춰 보기'), onclick: function () { self.peek(); }}, [AB.icon('onion', 18), h('span.wideonly', {text: T('비춰 보기')})]); speed = h('button.chip', {type: 'button', title: T('빠르기'), onclick: function () { d.flip('reel'); }});
      top = h('div.reeltop', [play, tally, h('span.gap'), peek, h('button.chip', {type: 'button', 'data-between': true, title: T('사이 그림 넣기'), 'aria-label': T('사이 그림 넣기'), onclick: function (e) { AB.betweenMenu(d, e.currentTarget); }}, [AB.icon('between', 18), h('span.wideonly', {text: T('사이 그림')})]), speed, AB.button('tune', T('애니메이션 설정'), function () { d.flip('reel'); }, {size: 20})]);
      row = h('div.reelrow', {role: 'group', 'aria-label': T('장')}); row.addEventListener('scroll', soon, {passive: true}); row.addEventListener('wheel', function (e) { if (row.scrollWidth <= row.clientWidth || e.ctrlKey) return; e.preventDefault(); row.scrollLeft += (e.deltaX || e.deltaY) * (e.deltaMode === 1 ? 32 : 1); }); row.addEventListener('touchmove', function (e) { if (dragging && e.cancelable) e.preventDefault(); }, {passive: false});
      el = h('div.reelbar', {role: 'region', 'aria-label': T('애니메이션')}, [top, h('div.reelline', [row, h('div.reeladd', [h('button.addshot', {type: 'button', title: T('새 장') + ' (N)', onclick: function () { k.freshFrame(); }}, [AB.icon('plus', 20), h('span', {text: T('새 장')})]), h('button.copyshot', {type: 'button', title: T('이 장 복사') + ' (Shift N)', onclick: function () { k.copyFrame(); }}, [AB.icon('copy', 18), h('span', {text: T('복사')})])])])]); d.stage.appendChild(el); cells = [];
    }
    function cell(f) { var b = h('button.rshot', {type: 'button'}, [h('span.rpic'), h('b'), h('i')]); b.id_ = f.id; if (looks[f.id]) b.firstChild.appendChild(looks[f.id].pic); else stale[f.id] = true; b.onclick = function () { if (dragged) { dragged = false; return; } var i = cells.indexOf(b); if (list[i] && list[i].shown) AB.shotMenu(d, b); else k.turnTo(i); }; b.onpointerdown = function (e) { grab(e, b); }; b.oncontextmenu = function (e) { e.preventDefault(); if (!AB.room.touch) { k.turnTo(cells.indexOf(b)); AB.shotMenu(d, b); } }; return b; }
    function draw() {
      var a = k.art, o = AB.onion(), now, wide, old = {}, i, p = k.reelPlan(), on = !!(k.show || k.starting); if (!el) return; list = k.frames(); now = list.findIndex(function (f) { return f.shown; }); cells.forEach(function (c) { old[c.id_] = c; });
      if (cells.length !== list.length || cells.some(function (c, i) { return c.id_ !== list[i].id; })) { cells = list.map(function (f) { return old[f.id] || cell(f); }); cells.forEach(function (c, i) { if (row.children[i] !== c) row.insertBefore(c, row.children[i] || null); }); while (row.children.length > cells.length) row.lastChild.remove(); Object.keys(looks).forEach(function (id) { if (!list.some(function (f) { return f.id === id; })) delete looks[id]; }); }
      wide = Math.round(Math.min(104, Math.max(34, (slim() ? 40 : 48) * a.width / a.height))); row.style.setProperty('--wide', wide + 'px'); row.style.setProperty('--paper', a.paperShown ? AB.hex(a.paper) : 'transparent'); row.toggleAttribute('data-clear', !a.paperShown);
      cells.forEach(function (c, i) { var f = list[i], hold = f.hold || 1, far = i - now, n = list.length; if (o.loop && Math.abs(far) > n / 2) far += far > 0 ? -n : n; c.classList.toggle('on', i === now); c.classList.toggle('was', o.on && !on && far < 0 && -far <= o.before); c.classList.toggle('next', o.on && !on && far > 0 && far <= o.after); c.classList.toggle('going', on && i === playing); c.children[1].textContent = i + 1; c.lastChild.textContent = hold > 1 ? '×' + hold : ''; c.setAttribute('aria-pressed', i === now ? 'true' : 'false'); c.setAttribute('aria-label', (AB.lang === 'en' ? 'Frame ' + (i + 1) : (i + 1) + '번째 장') + (hold > 1 ? ' ×' + hold : '')); });
      tally.textContent = (now + 1) + ' / ' + count(list.length) + ' · ' + seconds(p ? p.seconds : list.length / a.folders.find(function (f) { return f.reel; }).reel.fps); peek.classList.toggle('on', o.on); peek.setAttribute('aria-pressed', o.on ? 'true' : 'false'); speed.textContent = k.reel.reel.fps + T('장/초'); played(); i = cells[now]; if (i && self.at !== list[now].id) { self.at = list[now].id; reveal(i); } soon();
    }
    function played() { var on = !!(k.show || k.starting); if (!el) return; if (play.on !== on) { play.on = on; play.textContent = ''; play.appendChild(AB.icon(on ? 'stop' : 'play', 22)); play.title = T(on ? '멈추기' : '움직임 보기') + ' (P)'; play.setAttribute('aria-label', T(on ? '멈추기' : '움직임 보기')); play.classList.toggle('on', on); } }
    function reveal(c) { var a = c.offsetLeft - 46, z = c.offsetLeft + c.offsetWidth + 46; if (a < row.scrollLeft) row.scrollLeft = a; else if (z > row.scrollLeft + row.clientWidth) row.scrollLeft = z - row.clientWidth; }
    // ---- 작은 그림은 보이는 것부터 하나씩
    function soon() { if (!timer && el) timer = setTimeout(work, 70); }
    function work() {
      timer = 0; if (!el || k.closed) return; if (k.live || k.starting || k.part || k.trip) { timer = setTimeout(work, 350); return; } var x0 = row.scrollLeft - 120, x1 = x0 + row.clientWidth + 240, i = cells.findIndex(function (c) { return stale[c.id_] && c.offsetLeft + c.offsetWidth > x0 && c.offsetLeft < x1; }), f = list[i], key, pic, c; if (i < 0 || !f) return;
      c = cells[i]; delete stale[f.id]; key = k.frameKey(f); if (!looks[f.id] || looks[f.id].key !== key) { pic = k.frameLook(f, Math.round(Math.max(k.art.width, k.art.height) / k.art.height * 104)); c.firstChild.textContent = ''; if (pic) c.firstChild.appendChild(pic); looks[f.id] = {key: key, pic: pic || h('span')}; } timer = setTimeout(work, k.show ? 90 : 14);
    }
    function old(id) { if (!id) list.forEach(function (f) { stale[f.id] = true; }); else { var f = k.frameOf(id); if (f) stale[f.id] = true; } soon(); }
    // ---- 끌어서 차례 바꾸기. 손가락은 잠깐 누르고 있다가 끈다.
    function grab(e, b) {
      var x0 = e.clientX, y0 = e.clientY, touch = e.pointerType === 'touch', from = cells.indexOf(b), to = from, s0 = row.scrollLeft, on = false, wait = 0, drift = 0, last = x0; if (e.button) return; dragged = false;
      function start() { if (k.show) k.still(); on = dragging = true; b.classList.add('drag'); try { b.setPointerCapture(e.pointerId); } catch (x) { /* 이미 끝난 손끝 */ } if (touch && navigator.vibrate) navigator.vibrate(10); } if (touch) wait = setTimeout(start, 330);
      function place() { var dx = last - x0 + row.scrollLeft - s0, mid = b.offsetLeft + b.offsetWidth / 2 + dx; b.style.transform = 'translateX(' + dx + 'px) scale(1.06)'; to = 0; cells.forEach(function (c) { if (c !== b && c.offsetLeft + c.offsetWidth / 2 < mid) to++; }); cells.forEach(function (c, i) { if (c === b) return; var n = i > from ? i - 1 : i, by = n >= to && i < from ? 1 : n < to && i > from ? -1 : 0; c.style.transform = by ? 'translateX(' + by * (b.offsetWidth + 5) + 'px)' : ''; }); }
      function roll() { if (!on) return; var r = row.getBoundingClientRect(), v = last < r.left + 36 ? -7 : last > r.right - 36 ? 7 : 0; if (v) { row.scrollLeft += v; place(); } drift = requestAnimationFrame(roll); }
      b.onpointermove = function (m) { last = m.clientX; if (!on) { if (Math.hypot(m.clientX - x0, m.clientY - y0) < (touch ? 9 : 6)) return; if (touch) { clearTimeout(wait); return; } start(); } if (!drift) drift = requestAnimationFrame(roll); place(); };
      b.onpointerup = b.onpointercancel = function (u) { clearTimeout(wait); cancelAnimationFrame(drift); b.onpointermove = b.onpointerup = b.onpointercancel = null; cells.forEach(function (c) { c.style.transform = ''; }); b.classList.remove('drag'); dragging = false; if (!on) return; on = false; dragged = true; setTimeout(function () { dragged = false; }, 60); if (u.type === 'pointerup' && to !== from) k.moveFrame(from, to); };
    }
    self = {
      high: function () { return el && el.offsetParent !== null ? el.offsetHeight : 0; }, cells: function () { return cells; },
      // 전화기에서는 도구의 줄 위에 얹힌다
      seat: function () { if (el) el.style.bottom = slim() && !d.options.hidden ? d.options.offsetHeight + 'px' : ''; },
      sync: function () { var on = !!k.reel, was = !!el; if (on && !el) build(); if (!on && el) { clearTimeout(timer); timer = 0; el.remove(); el = null; cells = []; looks = {}; stale = {}; self.at = null; if (d.name === 'reel') d.shut(); } if (on !== was) { d.el.classList.toggle('reeling', on); self.seat(); if (d.view && !d.view.moved) d.view.fit(); } if (on) draw(); },
      peek: function () { AB.onion(function (o) { o.on = !o.on; }); draw(); if (d.name === 'reel') d.panel.draw(); k.see(); }, redraw: draw, stale: old,
      // 단축키. 쓴 것이면 true
      key: function (x, e) { if (x === 'KeyP' && k.lively()) { if (k.show || k.starting) k.still(); else k.perform(); return true; } if (!k.reel) return false; if (e.repeat && x === 'KeyN') return true; switch (x) { case 'Comma': k.stepFrame(-1); return true; case 'Period': k.stepFrame(1); return true; case 'KeyN': if (e.shiftKey) k.copyFrame(); else k.freshFrame(); return true; case 'KeyO': self.peek(); return true; } return false; }
    };
    k.when('layers', function () { var f = k.reel && k.frames()[k.nowFrame()]; if (f) stale[f.id] = true; self.sync(); }).when('reel', function () { old(); self.sync(); if (d.name === 'reel') d.panel.draw(); }).when('small', old).when('undo', function () { old(); if (el && k.reel) draw(); }).when('paper', function () { looks = {}; old(); if (el) draw(); }).when('act', function () { if (el && k.reel) { if (!k.show && !k.starting) playing = -1; draw(); } }).when('frame', function (i) { if (!el) return; if (cells[playing]) cells[playing].classList.remove('going'); playing = i; if (cells[i]) { cells[i].classList.add('going'); reveal(cells[i]); } else self.at = null; });
    return self;
  };
  // 지금 장을 한 번 더 누르면 나오는 차림표
  AB.shotMenu = function (d, at) {
    var k = d.easel, l = k.frames(), i = k.nowFrame(), n = l[i].hold || 1; d.menu(at, [['copy', T('이 장 복사'), function () { k.copyFrame(); }, 'Shift N'], ['newshot', T('다음에 빈 장'), function () { k.freshFrame(); }, 'N'], ['between', T('사이 그림 넣기'), function () { AB.betweenMenu(d, at); }], null, ['longer', T('더 오래 보이기') + ' (×' + (n + 1) + ')', function () { k.holdFrame(n + 1); }], n > 1 ? ['longer', T('짧게 보이기') + ' (×' + (n - 1) + ')', function () { k.holdFrame(n - 1); }] : 0, i ? ['left', T('앞으로 옮기기'), function () { k.moveFrame(i, i - 1); }] : 0, i < l.length - 1 ? ['right', T('뒤로 옮기기'), function () { k.moveFrame(i, i + 1); }] : 0, null, ['trash', T('이 장 지우기'), function () { k.dropFrame(); }]].filter(function (x) { return x !== 0; }));
  };
  AB.eases = [['even', '고르게'], ['in', '천천히 시작'], ['out', '천천히 멈춤'], ['both', '천천히 시작하고 멈춤']];
  // 사이 그림: 몇 장 넣을지
  AB.betweenMenu = function (d, at) {
    var k = d.easel, p = k.tweenPair(), last = k.nowFrame() === k.frames().length - 1, l; if (!p) { AB.toast(T('장이 둘 이상 있어야 합니다. 먼저 다음 장을 그려 주세요.')); return; }
    l = [1, 2, 3, 5].map(function (m) { return ['between', AB.pairName(p) + ' · ' + count(m), function () { AB.addBetween(d, m); }]; }); if (last && p.i > 0 && k.reel.reel.way === 'round') l.push(null, ['loop', AB.pairName(k.tweenPair(true)) + ' · ' + count(1), function () { AB.addBetween(d, 1, true); }], ['loop', AB.pairName(k.tweenPair(true)) + ' · ' + count(2), function () { AB.addBetween(d, 2, true); }]); d.menu(at, l.concat([null, ['tune', T('사이 그림 설정'), function () { d.open('reel'); }]]));
  };
  AB.pairName = function (p) { return AB.lang === 'en' ? 'Between ' + (p.i + 1) + ' and ' + (p.j + 1) : (p.i + 1) + '과 ' + (p.j + 1) + ' 사이'; };
  AB.addBetween = function (d, n, loop) {
    var k = d.easel, r, mill; if (d.millTween) return Promise.resolve(0); mill = d.millTween = h('div.veil.glass', [h('div.mill.low', [h('i'), h('span', {text: T('사이 그림을 그리는 중')})])]); d.el.appendChild(mill);
    return new Promise(function (y) { requestAnimationFrame(function () { setTimeout(y, 20); }); }).then(function () { return k.tween(n, AB.keep.get('ease', 'even'), loop); }).then(function (x) { r = x; }, function (e) { console.error(e); r = {n: 0, say: T('사이 그림을 만들지 못했습니다.')}; }).then(function () { mill.remove(); d.millTween = null; if (r.say) AB.toast(r.say); return r.n; });
  };

  // ---------------------------------------------------------------- 설정 칸
  AB.panels.reel = function (d) {
    var k = d.easel, self = new AB.Panel('reelform', draw), open = {}; function onion(f) { AB.onion(f); d.strip.redraw(); k.see(); }
    function fold(name, title) { var on = !!open[name]; self.add(h('button.wide.fold' + (on ? '.on' : ''), {type: 'button', 'aria-expanded': on ? 'true' : 'false', 'data-fold': name, onclick: function () { open[name] = !on; self.draw(); }}, [h('span', {text: T(title)}), AB.icon('chevron', 18)])); return on; }
    function wide(icon, t, f, more) { return h('button.wide', Object.assign({type: 'button', onclick: f}, more || {}), [AB.icon(icon, 19), h('span', {text: T(t)})]); }
    function draw() {
      var r = k.reel, o = AB.onion(), l = k.frames(), f = l[k.nowFrame()], on = !!(k.show || k.starting), tw, own, n; if (!r || !f) return;
      self.add(h('button.wide.play' + (on ? '' : '.main'), {type: 'button', disabled: !on && !k.lively(), onclick: function () { if (k.show || k.starting) k.still(); else k.perform(); }}, [AB.icon(on ? 'stop' : 'play', 18), h('span', {text: T(on ? '멈추기' : '움직임 보기')})]));
      self.add(self.dial('빠르기', {min: 1, max: 30, step: 1, value: r.reel.fps, show: function (v) { return Math.round(v) + T('장/초'); }}, function (v, first) { k.setReel(function (x) { x.fps = Math.round(v); }, !!first); }), chips([6, 8, 12, 15, 24].map(function (v) { var b = AB.chip(String(v), r.reel.fps === v, function () { k.setReel(function (x) { x.fps = v; }); }); b.dataset.fps = v; return b; })));
      self.add(head('되풀이'), chips(AB.reelWays.map(function (w) { var b = AB.chip(T(w[1]), r.reel.way === w[0], function () { k.setReel(function (x) { x.way = w[0]; }); }, w[2]); b.dataset.turn = w[0]; return b; })));
      self.add(self.dial('이 장의 길이', {min: 1, max: 12, step: 1, value: f.hold || 1, show: function (v) { return '×' + Math.round(v); }}, function (v, first) { k.holdFrame(v, !!first); }));
      self.add(AB.toggle(T('앞뒤 장 비춰 보기'), o.on, function (v) { onion(function (o) { o.on = v; }); self.draw(); }, T('앞 장은 빨강, 뒤 장은 파랑으로 비칩니다.')));
      if (o.on) self.add(h('div.card', [self.dial('앞 장', {min: 0, max: 3, step: 1, value: o.before, show: count}, function (v) { onion(function (o) { o.before = Math.round(v); }); }), self.dial('뒤 장', {min: 0, max: 3, step: 1, value: o.after, show: count}, function (v) { onion(function (o) { o.after = Math.round(v); }); }), self.dial('진하기', {min: 0.1, max: 1, value: o.force, show: pc}, function (v) { onion(function (o) { o.force = v; }); }), AB.toggle(T('처음과 끝도 이어서'), o.loop, function (v) { onion(function (o) { o.loop = v; }); })]));
      n = AB.keep.get('betweenCount', 2); self.add(head('사이 그림'), l.length > 1 ? h('p.note.pairname', {text: AB.pairName(k.tweenPair())}) : null, note('두 장 사이를 프로그램이 이어 그립니다. 브러시로 그린 선끼리 이어지고, 나온 그림은 선 고치기로 다듬을 수 있습니다.'), chips([1, 2, 3, 5, 7].map(function (v) { var b = AB.chip(count(v), n === v, function () { AB.keep.set('betweenCount', v); self.draw(); }); b.dataset.n = v; return b; })), chips(AB.eases.map(function (e) { var b = AB.chip(T(e[1]), AB.keep.get('ease', 'even') === e[0], function () { AB.keep.set('ease', e[0]); self.draw(); }); b.dataset.ease = e[0]; return b; })), wide('between', '사이 그림 넣기', function () { AB.addBetween(d, n); }, {disabled: l.length < 2, 'data-tween': true}));
      if (fold('all', '모든 장에 한꺼번에')) {
        own = k.frameOf(); tw = own ? k.twins() : []; self.add(h('div.morebox', [note('새 레이어를 모든 장에 하나씩 놓습니다.'), h('div.pair', [wide('plus', '맨 위에', function () { k.addTwins(AB.lang === 'en' ? 'Lines' : '선'); }, {'data-over': true}), wide('plus', '맨 아래에', function () { k.addTwins(T('색'), true); }, {'data-under': true})]), own && tw.length > 1 ? h('p.note', {text: (AB.lang === 'en' ? 'Layers named “' + k.sheet.name + '”: ' + tw.length : '이름이 ‘' + k.sheet.name + '’인 레이어 ' + tw.length + '개')}) : null, own && tw.length > 1 ? chips([AB.chip(T(k.sheet.shown ? '모두 숨기기' : '모두 보이기'), false, function () { k.showTwins(!k.sheet.shown); }, k.sheet.shown ? 'eyeoff' : 'eye'), AB.chip(T('모두 지우기'), false, function () { AB.sure(T('모든 장에서 지울까요?'), T('이름이 같은 레이어를 모든 장에서 지웁니다. 되돌리기로 살릴 수 있습니다.'), T('지우기')).then(function (y) { if (y) k.dropTwins(); }); }, 'trash')]) : null, own && tw.length > 1 ? self.dial('불투명도', {min: 0, max: 1, value: k.sheet.opacity, show: pc}, function (v, first) { k.paleTwins(v, !!first); }) : null, h('div.pair', [wide('longer', '모두 한 칸씩', function () { k.holdAll(1); }), wide('longer', '모두 두 칸씩', function () { k.holdAll(2); })]), wide('swap', '차례 거꾸로', function () { k.flipFrames(); }, {disabled: l.length < 2})]));
      }
      if (fold('bring', '사진과 영상으로 만들기')) self.add(h('div.morebox', [wide('photo', '사진 여러 장을 차례대로', function () { AB.photoShots(d); }), wide('film', '영상을 장으로', function () { AB.videoShots(d); }), note('영상 위에 덧그리면 움직임을 자연스럽게 따라 그릴 수 있습니다.')]));
      self.add(wide('share', 'GIF · 영상으로 저장', function () { AB.filmDialog(d); }, {disabled: l.length < 2, 'data-film': true}), wide('folderopen', '애니메이션 풀기', function () { k.endReel(); AB.toast(T('장마다 폴더로 남겼습니다.')); }));
    }
    k.when('layers', function () { if (d.panel === self) self.draw(); }).when('act', function () { if (d.panel === self) self.draw(); }); draw(); return self;
  };
})();
