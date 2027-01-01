/* ABCHICKEND DRAWING 웹판 - 참고 그림 창: 사진 여러 장을 곁에 두고 보면서 그린다.
   누르면 그 자리의 색을 가져오고, 끌면 움직이고, 두 손가락이나 휠로 키운다. '내 그림 전체'는 지금 그리는 그림을 작게 보여 준다.
   사진은 이 브라우저에만 둔다. 웹툰은 한 화의 모든 그림이 같은 창을 쓴다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, M = AB.M, h = AB.h, T = AB.T, MOST = 24, LONG = 1800, OWN = 'whole';
  function look() { return {x: 0.5, y: 0.5, z: 1, turn: 0, flip: false, grey: false, grid: false}; }
  function canvas(w, h) { var c = document.createElement('canvas'); c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h)); return c; }
  function shrink(img, long, paper) { var k = Math.min(1, long / Math.max(img.width, img.height)), c = canvas(img.width * k, img.height * k), g = c.getContext('2d', {willReadFrequently: true}); if (paper) { g.fillStyle = paper; g.fillRect(0, 0, c.width, c.height); } g.imageSmoothingQuality = 'high'; g.drawImage(img, 0, 0, c.width, c.height); return c; }
  function greyed(c) { var o = canvas(c.width, c.height), g = o.getContext('2d'), d, a, i, v; g.drawImage(c, 0, 0); d = g.getImageData(0, 0, o.width, o.height); a = d.data; for (i = 0; i < a.length; i += 4) { v = a[i] * 0.299 + a[i + 1] * 0.587 + a[i + 2] * 0.114; a[i] = a[i + 1] = a[i + 2] = v; } g.putImageData(d, 0, 0); return o; }

  // 사진에서 많이 쓰인 색 여덟 가지
  AB.mainColors = function (img, n) {
    var c = shrink(img, 72, '#fff'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data, by = {}, l = [], pick = [], i, k, s; n = n || 8;
    for (i = 0; i < d.length; i += 4) { k = (d[i] >> 3) << 10 | (d[i + 1] >> 3) << 5 | d[i + 2] >> 3; s = by[k] || (by[k] = [0, 0, 0, 0]); s[0] += d[i]; s[1] += d[i + 1]; s[2] += d[i + 2]; s[3]++; } for (k in by) { s = by[k]; l.push([s[0] / s[3], s[1] / s[3], s[2] / s[3], s[3]]); }
    function far(a, b) { var r = a[0] - b[0], g = a[1] - b[1], u = a[2] - b[2]; return Math.sqrt(r * r * 0.9 + g * g * 1.4 + u * u * 0.7); }
    // 많이 쓰였고, 이미 고른 색과 다른 색부터
    while (pick.length < n && l.length) { var best = null, most = 0; l.forEach(function (a) { var m = pick.reduce(function (m, b) { return Math.min(m, far(a, b)); }, 200); if (m < 34) return; var v = Math.sqrt(a[3]) * m; if (v > most) { most = v; best = a; } }); if (!best) break; pick.push(best.slice()); }
    for (var t = 0; t < 4; t++) { var sum = pick.map(function () { return [0, 0, 0, 0]; }); l.forEach(function (a) { var j = 0, m = 1e9; pick.forEach(function (b, i) { var q = far(a, b); if (q < m) { m = q; j = i; } }); if (m > 60) return; sum[j][0] += a[0] * a[3]; sum[j][1] += a[1] * a[3]; sum[j][2] += a[2] * a[3]; sum[j][3] += a[3]; }); pick = pick.map(function (b, i) { var q = sum[i]; return q[3] ? [q[0] / q[3], q[1] / q[3], q[2] / q[3], q[3]] : b; }); }
    pick.sort(function (a, b) { return b[3] - a[3]; }); pick = pick.filter(function (a, i) { return pick.slice(0, i).every(function (b) { return far(a, b) > 30; }); });
    return pick.map(function (b) { return Math.round(b[0]) << 16 | Math.round(b[1]) << 8 | Math.round(b[2]); }).sort(function (a, b) { return light(b) - light(a); });
  };
  function light(c) { return (c >> 16) * 0.299 + (c >> 8 & 255) * 0.587 + (c & 255) * 0.114; }

  function Refer(d, key) { this.d = d; this.key = key; this.list = []; this.now = OWN; this.own = look(); this.box = null; this.small = false; this.el = null; this.gone = false; this.pics = {}; this.stale = true; }
  Refer.prototype = {
    // ---- 저장: 사진은 한 장씩 따로, 나머지는 한 덩어리로
    load: function () { var self = this; return AB.store.get(this.key).then(function (o) { if (!o || !Array.isArray(o.list)) return false; self.list = o.list.map(function (x) { return {id: x.id, name: x.name, w: x.w, h: x.h, see: Object.assign(look(), x.see)}; }); self.now = o.now || OWN; self.own = Object.assign(look(), o.own); self.box = o.box || null; self.small = !!o.small; self.open = !!o.open; if (self.now !== OWN && !self.item()) self.now = OWN; return self.open; }); },
    keep: function () { var self = this; clearTimeout(this.timer); this.timer = setTimeout(function () { self.write(); }, 400); },
    write: function () { clearTimeout(this.timer); this.timer = 0; return AB.store.set(this.key, {v: 1, list: this.list, now: this.now, own: this.own, box: this.box, small: this.small, open: !!this.el}).catch(function (e) { console.error(e); AB.toast(T('브라우저에 저장할 공간이 없습니다.')); }); },
    item: function () { var n = this.now; return this.list.find(function (x) { return x.id === n; }) || null; },
    get see() { var x = this.item(); return x ? x.see : this.own; },
    // 사진 한 장을 펼친다
    pic: function (x) { var self = this, p = this.pics[x.id]; if (p) return p.canvas ? Promise.resolve(p) : p.wait; p = this.pics[x.id] = {}; p.wait = AB.store.get(this.key + '/' + x.id).then(function (o) { if (!o) throw new Error(T('참고 그림을 불러오지 못했습니다.')); return AB.readImage(new Blob([o.data], {type: o.type})); }).then(function (c) { p.canvas = shrink(c, LONG); return p; }).catch(function (e) { delete self.pics[x.id]; throw e; }); return p.wait; },
    add: function (files) {
      var self = this, l = Array.prototype.filter.call(files || [], function (f) { return /^image\//.test(f.type) && !/photoshop/.test(f.type); }), room = MOST - this.list.length; if (!l.length) return Promise.resolve(); if (l.length > room) { AB.toast(T('참고 그림은 24장까지 둘 수 있습니다.')); l = l.slice(0, Math.max(0, room)); }
      return l.reduce(function (p, f) { return p.then(function () { return AB.readImage(f); }).then(function (c) { c = shrink(c, LONG, '#fff'); return new Promise(function (yes) { c.toBlob(yes, 'image/jpeg', 0.9); }).then(function (b) { return b.arrayBuffer(); }).then(function (a) { var x = {id: AB.uid(), name: String(f.name || '').replace(/\.[^.]+$/, '').slice(0, 40), w: c.width, h: c.height, see: look()}; return AB.store.set(self.key + '/' + x.id, {data: a, type: 'image/jpeg'}).then(function () { self.pics[x.id] = {canvas: c}; self.list.push(x); self.now = x.id; }); }); }); }, Promise.resolve()).then(function () { return self.write(); }, function (e) { console.error(e); AB.toast(e.message || T('열 수 없는 사진입니다.')); }).then(function () { if (self.el) { self.unfold(); self.tray(); self.show(); } });
    },
    drop: function (id) { var i = this.list.findIndex(function (x) { return x.id === id; }); if (i < 0) return; this.list.splice(i, 1); delete this.pics[id]; AB.store.drop(this.key + '/' + id); this.now = this.list.length ? this.list[Math.min(i, this.list.length - 1)].id : OWN; this.write(); this.tray(); this.show(); },
    choose: function () { var self = this; return AB.chooseFile('image/*', true).then(function (l) { return self.add(l); }); },

    // ---- 창
    openUp: function () {
      if (this.el) return; var self = this, d = this.d, st = d.stage, e, W = st.clientWidth, H = st.clientHeight, b = this.box;
      this.canvas = h('canvas', {'aria-label': T('참고 그림')}); this.name = h('span.rname'); this.spot = h('i.rspot', {hidden: true}); this.refit = AB.button('fit', T('한눈에 보기'), function () { var s = self.see; s.x = s.y = 0.5; s.z = 1; self.paint(); self.keep(); }, {size: 17, kind: 'rfit'}); this.hold = h('div.rview', [this.canvas, this.spot, this.refit]); this.row = h('div.rtray', {role: 'tablist', 'aria-label': T('참고 그림')}); this.tints = h('div.rtints', {'aria-label': T('이 사진의 색')});
      this.head = h('div.rhead', [this.name, AB.button('more', T('참고 그림 더보기'), function (x) { self.menu(x.currentTarget); }, {size: 18}), this.folder = AB.button('minus', T('접기'), function () { self.small = !self.small; self.fold(); self.keep(); }, {size: 18}), AB.button('close', T('닫기'), function () { self.close(); }, {size: 18})]); this.corner = h('i.corner', {title: T('끌어서 크기 바꾸기')}); e = this.el = h('section.refer', {'aria-label': T('참고 그림 창')}, [this.head, this.hold, this.tints, this.row, this.corner]);
      if (!b) { b = this.box = {x: 60, y: d.phone() ? 10 : 58, w: Math.round(Math.min(300, W * 0.56)), h: Math.round(Math.min(d.phone() ? 260 : 380, H * 0.62))}; if (d.phone()) b.x = W - b.w - 8; } st.appendChild(e); this.fit(); this.fold(); this.tray(); this.hands(); this.seen = new ResizeObserver(function () { self.fit(); self.paint(); }); this.seen.observe(st); this.beat = setInterval(function () { self.follow(); }, 180);
      e.addEventListener('dragover', function (x) { x.preventDefault(); e.classList.add('over'); }); e.addEventListener('dragleave', function () { e.classList.remove('over'); }); e.addEventListener('drop', function (x) { x.preventDefault(); x.stopPropagation(); e.classList.remove('over'); self.add(x.dataTransfer.files); }); e.onpointerenter = function () { self.over = true; }; e.onpointerleave = function () { self.over = false; }; this.show(); this.keep();
    },
    close: function () { if (!this.el) return; clearInterval(this.beat); this.seen.disconnect(); this.el.remove(); this.el = null; this.over = false; this.write(); }, end: function () { this.gone = true; clearInterval(this.beat); if (this.seen) this.seen.disconnect(); if (this.timer) this.write(); },
    // 화면 크기가 바뀌어도 창이 밖으로 나가지 않게
    fit: function () { if (!this.el) return; var b = this.box, W = this.d.stage.clientWidth, H = this.d.stage.clientHeight; if (!W || !H) return; b.w = Math.max(150, Math.min(b.w, W - 8)); b.h = Math.max(150, Math.min(b.h, H - 8)); b.x = Math.max(4, Math.min(b.x, W - b.w - 4)); b.y = Math.max(4, Math.min(b.y, H - (this.small ? 40 : b.h) - 4)); var s = this.el.style; s.left = b.x + 'px'; s.top = b.y + 'px'; s.width = b.w + 'px'; s.height = this.small ? 'auto' : b.h + 'px'; this.el.classList.toggle('low', b.h < 230); },
    fold: function () { this.el.classList.toggle('tiny', this.small); var t = T(this.small ? '펴기' : '접기'); this.folder.title = t; this.folder.setAttribute('aria-label', t); this.folder.replaceChildren(AB.icon(this.small ? 'plus' : 'minus', 18)); this.fit(); this.paint(); }, unfold: function () { if (this.small) { this.small = false; this.fold(); } },
    menu: function (at) {
      var self = this, d = this.d, x = this.item(), s = this.see, l = [['photo', T('사진 더 넣기'), function () { self.choose(); }]]; function turn(f) { return function () { f(s); self.greyPic = null; self.paint(); self.keep(); }; }
      if (x || this.now === OWN) l.push(null, ['fliph', T('좌우 뒤집어 보기'), turn(function (s) { s.flip = !s.flip; })], ['tune', T(s.grey ? '색으로 보기' : '흑백으로 보기'), turn(function (s) { s.grey = !s.grey; })], ['guide', T(s.grid ? '격자 지우기' : '격자 놓고 보기'), turn(function (s) { s.grid = !s.grid; })]); if (x) l.push(['turn', T('90° 돌리기'), turn(function (s) { s.turn = (s.turn + 1) % 4; s.x = s.y = 0.5; s.z = 1; })], ['layers', T('종이에 놓기'), function () { self.pic(x).then(function (p) { d.easel.bring(p.canvas, x.name || T('사진')); }); }], null, ['trash', T('이 사진 빼기'), function () { self.drop(x.id); }]); d.menu(at, l);
    },
    tray: function () {
      if (!this.el) return; var self = this, r = this.row; r.textContent = ''; function tab(id, label, inside) { var b = h('button.rthumb' + (self.now === id ? '.on' : ''), {type: 'button', role: 'tab', 'aria-selected': self.now === id ? 'true' : 'false', title: label, 'aria-label': label, onclick: function () { self.now = id; self.tray(); self.show(); self.keep(); }}, [inside]); r.appendChild(b); return b; }
      tab(OWN, T('내 그림 전체'), AB.icon('screen', 19)); this.list.forEach(function (x, i) { var c = canvas(72, 72), b = tab(x.id, x.name || T('참고 그림') + ' ' + (i + 1), c); self.pic(x).then(function (p) { var k = Math.max(72 / p.canvas.width, 72 / p.canvas.height), w = p.canvas.width * k, z = p.canvas.height * k; c.getContext('2d').drawImage(p.canvas, (72 - w) / 2, (72 - z) / 2, w, z); }, function () { b.classList.add('lost'); }); }); if (this.list.length < MOST) r.appendChild(AB.button('plus', T('사진 넣기'), function () { self.choose(); }, {size: 18, kind: 'rthumb.add'})); var on = r.querySelector('.on'); if (on && on.scrollIntoView) r.scrollLeft = Math.max(0, on.offsetLeft - r.clientWidth / 2);
    },
    // 고른 사진을 보여 준다
    show: function () {
      if (!this.el) return; var self = this, x = this.item(), id = this.now; this.src = null; this.greyPic = null; this.name.textContent = x ? x.name || T('참고 그림') : T('내 그림 전체'); this.tints.textContent = ''; if (!x) { this.stale = true; this.follow(); this.paint(); return; }
      this.pic(x).then(function (p) { if (self.now !== id || !self.el) return; self.src = p.canvas; if (!p.colors) p.colors = AB.mainColors(p.canvas); p.colors.forEach(function (c) { self.tints.appendChild(h('button', {type: 'button', style: 'background:' + AB.hex(c), title: AB.hex(c), 'aria-label': AB.hex(c), onclick: function () { self.d.easel.setColor(c, true); }})); }); self.paint(); }, function (e) { console.error(e); AB.toast(e.message); }); this.paint();
    },
    // 내 그림 전체: 그리는 동안은 기다렸다가 따라간다
    follow: function () { var k = this.d.easel, v = this.d.view, on = this.now === OWN && this.el && !this.small, w; if (!on || k.closed || !v || this.d.wait.isConnected) return; w = v.place.join(); if (this.stale && !k.live && !k.trip && !k.part && !k.show) { this.stale = false; k.compose(); this.src = k.engine.small(k.engine.whole, 900); this.greyPic = null; this.paint(); } else if (w !== this.where) this.paint(); this.where = w; },

    // ---- 사진의 점(0~1) ↔ 창의 점
    matrix: function () { var c = this.src, s = this.see, W = this.W, H = this.H; if (!c || !W) return null; var side = s.turn % 2, k = Math.min(W / (side ? c.height : c.width), H / (side ? c.width : c.height)) * s.z; return M.mul(M.mul(M.mul(M.move(-s.x * c.width, -s.y * c.height), [s.flip ? -k : k, 0, 0, k, 0, 0]), M.turn(s.turn * Math.PI / 2)), M.move(W / 2, H / 2)); },
    paint: function () {
      if (!this.el || this.small) return; var c = this.canvas, d = Math.min(3, window.devicePixelRatio || 1), W = this.W = this.hold.clientWidth, H = this.H = this.hold.clientHeight, g, m, s = this.see, p = this.src, i; if (!W || !H) return; if (c.width !== Math.round(W * d) || c.height !== Math.round(H * d)) { c.width = Math.round(W * d); c.height = Math.round(H * d); } g = c.getContext('2d'); g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, c.width, c.height); this.refit.hidden = s.z === 1 && s.x === 0.5 && s.y === 0.5; m = this.matrix(); if (!m) return;
      if (s.grey) { if (!this.greyPic) this.greyPic = greyed(p); p = this.greyPic; } g.setTransform(d, 0, 0, d, 0, 0); g.transform(m[0], m[1], m[2], m[3], m[4], m[5]); g.imageSmoothingQuality = 'high'; if (this.now === OWN) { g.fillStyle = '#fff'; g.fillRect(0, 0, p.width, p.height); } g.imageSmoothingEnabled = M.zoom(m) < 4; g.drawImage(p, 0, 0); g.setTransform(d, 0, 0, d, 0, 0);
      if (s.grid) { [['rgba(255,255,255,.75)', 2.6], ['rgba(15,118,110,.95)', 1]].forEach(function (q) { g.beginPath(); for (i = 1; i < 4; i++) { [[[i / 4 * p.width, 0], [i / 4 * p.width, p.height]], [[0, i / 4 * p.height], [p.width, i / 4 * p.height]]].forEach(function (l) { var a = M.at(m, l[0][0], l[0][1]), b = M.at(m, l[1][0], l[1][1]); g.moveTo(a.x, a.y); g.lineTo(b.x, b.y); }); } g.strokeStyle = q[0]; g.lineWidth = q[1]; g.stroke(); }); }
      // 지금 보고 있는 자리
      if (this.now === OWN) { var v = this.d.view, a = this.d.easel.art, l = [[0, 0], [v.w, 0], [v.w, v.h], [0, v.h]].map(function (q) { var r = v.paper(q[0], q[1]); return M.at(m, r.x / a.width * p.width, r.y / a.height * p.height); }); [['rgba(255,255,255,.95)', 4], ['#0b8f86', 2]].forEach(function (q) { g.beginPath(); l.forEach(function (r, i) { if (i) g.lineTo(r.x, r.y); else g.moveTo(r.x, r.y); }); g.closePath(); g.strokeStyle = q[0]; g.lineWidth = q[1]; g.stroke(); }); }
    },
    at: function (x, y) { var m = this.matrix(), c = this.src; if (!m) return null; var q = M.at(M.inv(m), x, y); return q.x < 0 || q.y < 0 || q.x >= c.width || q.y >= c.height ? null : q; },
    color: function (q) { var d = this.src.getContext('2d').getImageData(Math.floor(q.x), Math.floor(q.y), 1, 1).data; return d[3] < 128 ? 0xFFFFFF : d[0] << 16 | d[1] << 8 | d[2]; },
    pan: function (x, y) { var m = this.matrix(), s = this.see, c = this.src; if (!m) return; var i = M.inv([m[0], m[1], m[2], m[3], 0, 0]), q = M.at(i, x, y); s.x = Math.min(1, Math.max(0, s.x - q.x / c.width)); s.y = Math.min(1, Math.max(0, s.y - q.y / c.height)); this.paint(); this.keep(); },
    zoom: function (f, x, y) { var s = this.see, m = this.matrix(), c = this.src; if (!m) return; var a = M.at(M.inv(m), x, y), b; s.z = Math.min(24, Math.max(0.5, s.z * f)); b = M.at(M.inv(this.matrix()), x, y); s.x = Math.min(1, Math.max(0, s.x + (a.x - b.x) / c.width)); s.y = Math.min(1, Math.max(0, s.y + (a.y - b.y) / c.height)); this.paint(); this.keep(); },
    // 색 방울
    drip: function (x, y, c, stay) { var e = this.spot, self = this; clearTimeout(this.dripping); if (c === null) { e.hidden = true; return; } e.hidden = false; e.style.background = AB.hex(c); e.style.left = Math.max(22, Math.min(this.W - 22, x)) + 'px'; e.style.top = (y < 58 ? y + 34 : y - 34) + 'px'; if (!stay) this.dripping = setTimeout(function () { self.spot.hidden = true; }, 800); },
    tap: function (x, y) { var q = this.at(x, y), v = this.d.view, a = this.d.easel.art, p, c; if (!q) return; if (this.now === OWN) { p = v.screen(q.x / this.src.width * a.width, q.y / this.src.height * a.height); c = v.clear(); v.pan(c.x + c.w / 2 - p.x, c.y + c.h / 2 - p.y); return; } c = this.color(q); this.d.easel.setColor(c, true); this.drip(x, y, c); },
    hands: function () {
      var self = this, b = this.box, st = this.d.stage, el = this.hold, f = new Map(), far = 0, start = null; function pull(e, f) { e.onpointerdown = function (p) { if (p.target.closest('button')) return; p.preventDefault(); e.setPointerCapture(p.pointerId); var a = p.clientX, c = p.clientY; e.onpointermove = function (m) { f(m.clientX - a, m.clientY - c); a = m.clientX; c = m.clientY; self.fit(); self.paint(); }; }; e.onpointerup = e.onpointercancel = function () { if (e.onpointermove) self.keep(); e.onpointermove = null; }; }
      pull(this.head, function (x, y) { b.x += x; b.y += y; }); pull(this.corner, function (x, y) { b.w = Math.min(b.w + x, st.clientWidth - b.x - 4); b.h = Math.min(b.h + y, st.clientHeight - b.y - 4); }); this.head.ondblclick = function (e) { if (!e.target.closest('button')) self.folder.click(); };
      function spot(e) { var r = el.getBoundingClientRect(); return {x: e.clientX - r.left, y: e.clientY - r.top}; }
      el.addEventListener('pointerdown', function (e) { if (e.target.closest('button')) return; e.preventDefault(); var s = spot(e); try { el.setPointerCapture(e.pointerId); } catch (x) { /* 이미 끝난 손끝 */ } if (!f.size) { far = 0; start = s; } else far = 99; f.set(e.pointerId, s); self.drip(0, 0, null); });
      el.addEventListener('pointermove', function (e) {
        var s = spot(e), p = f.get(e.pointerId), q, o; if (!p) { if (e.pointerType === 'mouse') { q = self.now === OWN || e.target.closest('button') ? null : self.at(s.x, s.y); self.drip(s.x, s.y, q ? self.color(q) : null, true); } return; }
        if (f.size > 1) { o = Array.from(f.entries()).find(function (x) { return x[0] !== e.pointerId; })[1]; var d0 = Math.hypot(p.x - o.x, p.y - o.y), d1 = Math.hypot(s.x - o.x, s.y - o.y); self.pan((s.x - p.x) / 2, (s.y - p.y) / 2); if (d0 > 12 && d1 > 12) self.zoom(d1 / d0, (s.x + o.x) / 2, (s.y + o.y) / 2); } else { far = Math.max(far, Math.hypot(s.x - start.x, s.y - start.y)); if (far >= 5) self.pan(s.x - p.x, s.y - p.y); } f.set(e.pointerId, s);
      });
      function off(e) { if (!f.delete(e.pointerId)) return; if (!f.size && far < 5 && e.type === 'pointerup') { var s = spot(e); self.tap(s.x, s.y); } } el.addEventListener('pointerup', off); el.addEventListener('pointercancel', off); el.addEventListener('pointerleave', function () { if (!f.size) self.drip(0, 0, null); });
      el.addEventListener('wheel', function (e) { e.preventDefault(); e.stopPropagation(); var s = spot(e), y = e.deltaY * (e.deltaMode === 1 ? 32 : 1); self.zoom(Math.exp(-y * (e.ctrlKey ? 0.01 : 0.002)), s.x, s.y); }, {passive: false}); ['touchstart', 'touchmove'].forEach(function (n) { el.addEventListener(n, function (e) { if (!e.target.closest('button')) e.preventDefault(); }, {passive: false}); });
    }
  };

  // 그림마다 창 하나. 웹툰의 그림이면 그 웹툰의 창.
  AB.refer = function (d) {
    if (d.referring) return d.referring; var k = d.easel; d.referring = (d.toonHome || Promise.resolve(null)).then(function (t) { var r = new Refer(d, 'refer/' + (t ? t.id : k.art.id)); d.ref = r; ['small', 'undo', 'layers', 'paper'].forEach(function (n) { k.when(n, function () { r.stale = true; }); }); return r.load().then(function (open) { if (open && !d.leaving && !k.closed) r.openUp(); return r; }); }).catch(function (e) { console.error(e); d.referring = null; return null; }); return d.referring;
  };
})();
