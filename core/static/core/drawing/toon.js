/* ABCHICKEND DRAWING 웹판 - 웹툰 한 화: 그림 여러 장을 위아래로 잇고, 올리는 곳의 크기로 잘라 파일로 만든다.
   모든 일을 이 브라우저 안에서 하고 서버로는 아무것도 보내지 않는다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, M = AB.M, T = AB.T;
  function num(v, a, b, d) { v = Number(v); return isFinite(v) ? Math.min(b, Math.max(a, v)) : d; }
  function css(c) { return '#' + ('000000' + (c >>> 0).toString(16)).slice(-6); }
  function canvas(w, h) { var c = document.createElement('canvas'); c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h)); return c; }
  function blobOf(c, type, q) { return new Promise(function (yes, no) { c.toBlob(function (b) { if (b) yes(b); else no(new Error(T('파일을 만들지 못했습니다.'))); }, type, q); }); }
  // 화면이 멈추지 않게 숨을 돌린다
  function breathe() { return new Promise(function (yes) { setTimeout(yes, 0); }); }
  // 하나씩 차례로
  function each(l, f) { return l.reduce(function (p, x, i) { return p.then(function () { return f(x, i); }); }, Promise.resolve()); }

  // ---------------------------------------------------------------- 올리는 곳
  // 캔버스와 타파스는 공식 안내의 숫자. 네이버는 공개된 공식 문서가 없어 화면에 확인하라고 적는다.
  AB.toonSites = [
    {id: 'naver', name: '네이버 웹툰', width: 690, height: 1280, mb: 5, total: 50, files: 0, page: 'https://comic.naver.com/challenge', unsure: true},
    {id: 'canvas', name: 'WEBTOON CANVAS', width: 800, height: 1280, mb: 2, total: 20, files: 100, page: 'https://www.webtoons.com/en/creators/series'},
    {id: 'tapas', name: 'Tapas', width: 940, height: 2000, mb: 10, total: 0, files: 0, page: 'https://www.creators.tapas.io/creating-a-comic-episode'},
    {id: 'own', name: '직접 정하기', width: 800, height: 1280, mb: 0, total: 0, files: 0}
  ];
  AB.toonSetup = function (id) { var s = AB.toonSites.find(function (x) { return x.id === id; }) || AB.toonSites[0]; return {place: s.id, width: s.width, height: s.height, mb: s.mb, total: s.total, files: s.files, kind: 'jpg'}; };

  // ---------------------------------------------------------------- 한 화의 설명
  AB.tidyToon = function (t) {
    var o = {id: String(t.id || AB.uid()).replace(/[^\w-]/g, ''), name: String(t.name || '').slice(0, 80), episode: num(t.episode, 1, 9999, 1) | 0, width: num(t.width, 64, 4096, 1600) | 0, paper: num(t.paper, 0, 0xFFFFFF, 0xFFFFFF) | 0, created: num(t.created, 0, 1e15, Date.now()), changed: num(t.changed, 0, 1e15, Date.now()), pieces: [], setup: AB.toonSetup(t.setup && t.setup.place)}, s = t.setup;
    (Array.isArray(t.pieces) ? t.pieces : []).slice(0, 400).forEach(function (p) { if (!p || !p.id) return; o.pieces.push({id: String(p.id).replace(/[^\w-]/g, ''), gap: num(p.gap, 0, 6000, 0) | 0, color: p.color === null || p.color === undefined ? null : num(p.color, 0, 0xFFFFFF, 0xFFFFFF) | 0, fade: !!p.fade, note: String(p.note || '').slice(0, 400)}); });
    if (s) { o.setup.kind = s.kind === 'png' ? 'png' : 'jpg'; if (o.setup.place === 'own') { o.setup.width = num(s.width, 200, 3200, 800) | 0; o.setup.height = num(s.height, 300, 8000, 1280) | 0; o.setup.mb = num(s.mb, 0, 100, 0); o.setup.total = num(s.total, 0, 2000, 0); } } return o;
  };
  AB.toonName = function (t) { return (t.name || T('이름 없는 웹툰')) + ' ' + (AB.lang === 'en' ? 'Ep. ' + t.episode : t.episode + '화'); };
  function put(t) { t.changed = Date.now(); return AB.store.set('toon/' + t.id, t).then(function () { return t; }); }
  AB.toons = {
    list: function () { return AB.store.all('toon').then(function (l) { return l.map(AB.tidyToon).sort(function (a, b) { return b.changed - a.changed; }); }); },
    get: function (id) { return AB.store.get('toon/' + id).then(function (t) { return t ? AB.tidyToon(t) : null; }); }, put: put,
    // 읽고 고쳐 다시 쓰는 일은 한 줄로 세운다
    change: function (id, f) { var p = AB.toons.job.then(function () { return AB.toons.get(id); }).then(function (t) { if (!t) throw new Error(T('이 웹툰을 찾을 수 없습니다.')); var r = f(t); return r === false ? t : put(t); }); AB.toons.job = p.catch(function () { /* 다음 일은 그대로 한다 */ }); return p; }, job: Promise.resolve(),
    make: function (name, episode, width) { return put(AB.tidyToon({id: AB.uid(), name: name, episode: episode, width: width})); },
    of: function (art) { return AB.toons.list().then(function (l) { return l.find(function (t) { return t.pieces.some(function (p) { return p.id === art; }); }) || null; }); },
    gap: function (t) { return Math.round(t.width / 8); },
    // 그림을 at번째 자리에 끼운다
    insert: function (id, arts, at) { return AB.toons.change(id, function (t) { if (at === undefined || at > t.pieces.length) at = t.pieces.length; if (at && at === t.pieces.length && !t.pieces[at - 1].gap) t.pieces[at - 1].gap = AB.toons.gap(t); t.pieces.splice.apply(t.pieces, [at, 0].concat(arts.map(function (a, i) { return {id: a.id || a, gap: a.gap !== undefined ? a.gap : at + i < t.pieces.length + arts.length - 1 ? AB.toons.gap(t) : 0, color: null, fade: false, note: ''}; }))); }); },
    fresh: function (id, h, at) { return AB.toons.get(id).then(function (t) { var a = AB.newArt(t.width, h, ''); return AB.store.save(a, []).then(function () { return AB.toons.insert(id, [a.id], at); }).then(function (t) { return {toon: t, art: a}; }); }); },
    remove: function (t, all) { return (all ? each(t.pieces, function (p) { return AB.store.remove(p.id); }) : Promise.resolve()).then(function () { return AB.store.remove(t.id); }).then(function () { return AB.store.drop('toon/' + t.id); }); }
  };
  // 이 기기가 그 폭에서 다룰 수 있는 가장 긴 종이
  AB.longest = function (w) { var h = Math.min(8192, Math.floor(AB.room.layers / (w * 4 * 9))); if (AB.room.touch) h = Math.min(h, Math.floor(16.7e6 / w)); return Math.max(64, Math.floor(h / 10) * 10); };
  AB.toonLengths = function (w) { var most = AB.longest(w), l = []; [['짧게', 1], ['보통', 2], ['길게', 4]].forEach(function (x) { var h = Math.min(most, Math.round(w * x[1])); if (!l.some(function (y) { return y[1] === h; })) l.push([x[0], h]); }); return l; };

  // ---------------------------------------------------------------- 저장된 그림을 다 그린 한 장으로
  var line = Promise.resolve();
  function queue(f) { var p = line.then(f); line = p.catch(function () { /* 다음 그림은 그대로 그린다 */ }); return p; }
  function openArt(id) { return AB.store.art(id).then(function (a) { if (!a) throw new Error(T('그림 하나를 찾을 수 없습니다.')); var e = new AB.Easel(AB.gear(), AB.tidyArt(a)); return e.load().then(function () { return e.fonts; }).then(function () { return e; }, function (x) { e.close(); throw x; }); }); }
  AB.picture = function (id, colour) { return queue(function () { return openArt(id).then(function (e) { try { return flat(e, colour); } finally { e.close(); } }); }); };
  function flat(e, colour) { var a = e.art, c = e.canvas(!a.paperShown, 1); if (!a.paperShown) { var g = c.getContext('2d'); g.globalCompositeOperation = 'destination-over'; g.fillStyle = css(colour); g.fillRect(0, 0, c.width, c.height); g.globalCompositeOperation = 'source-over'; } return c; }
  AB.flatArt = flat; AB.openArt = openArt;
  function scaled(c, w, h, own) { if (!own && c.width === w && c.height === h) return c; var s = c; while (s.width > w * 2.2) { var n = canvas(s.width / 2, s.height / 2), q = n.getContext('2d'); q.imageSmoothingQuality = 'high'; q.drawImage(s, 0, 0, n.width, n.height); s = n; } var o = canvas(w, h), g = o.getContext('2d', {willReadFrequently: true}); g.imageSmoothingQuality = 'high'; g.drawImage(s, 0, 0, o.width, o.height); return o; }
  AB.scaled = scaled;
  function rowColor(g, y, w) { var d = g.getImageData(0, y, w, 1).data, s = [0, 0, 0], n = w; for (var i = 0; i < d.length; i += 4) { s[0] += d[i]; s[1] += d[i + 1]; s[2] += d[i + 2]; } return Math.round(s[0] / n) << 16 | Math.round(s[1] / n) << 8 | Math.round(s[2] / n); }
  // 이어 볼 때 쓰는 그림: 폭 960점까지 줄여 두었다가 그림이 바뀌면 새로 만든다
  AB.look = function (id, colour, ready) {
    return AB.store.art(id).then(function (a) { if (!a) return null; return AB.store.get('look/' + id).then(function (l) { if (l && l.changed === a.changed && l.colour === colour || ready) return l || null; return AB.picture(id, colour).then(function (c) { var w = Math.min(960, c.width), s = scaled(c, w, Math.max(1, Math.round(c.height * w / c.width)), true), g = s.getContext('2d'), o = {changed: a.changed, colour: colour, w: a.width, h: a.height, first: rowColor(g, 0, s.width), last: rowColor(g, s.height - 1, s.width)}; return blobOf(s, 'image/jpeg', 0.9).then(function (b) { return b.arrayBuffer(); }).then(function (d) { o.d = d; return AB.store.set('look/' + id, o).catch(function () { /* 자리가 없으면 이번에만 쓴다 */ }).then(function () { return o; }); }); }); }); });
  };
  // 여백의 색: 정한 색, 위아래 그림을 잇는 색, 또는 웹툰의 바탕색
  AB.gapColors = function (t, i, looks) { var p = t.pieces[i], c = p.color === null ? t.paper : p.color; if (!p.fade) return [c, c]; var a = looks[p.id], n = t.pieces[i + 1], b = n && looks[n.id]; return [a ? a.last : c, b ? b.first : c]; };

  // ---------------------------------------------------------------- 자를 자리 찾기
  // rows: 줄마다 색이 얼마나 다른지(0이면 한 색). 아무것도 없는 줄에서 자른다.
  var CALM = 8;
  AB.nextCut = function (rows, y, most) {
    var left = rows.length - y, at = y + most, low = y + Math.floor(most * 0.4), k; if (left <= most) return rows.length; if (left < most * 1.3) at = Math.max(low + 2, Math.floor(rows.length - most * 0.3)); for (k = at; k > low; k--) if (rows[k] <= CALM && rows[k - 1] <= CALM) { var up = 0; while (up < 48 && k - 1 - up > low && rows[k - 1 - up] <= CALM) up++; return k - (up >> 1); }
    var best = at, v = 999; for (k = at; k > y + most * 0.75; k--) if (rows[k] < v) { v = rows[k]; best = k; } return best;
  };
  AB.cutRows = function (rows, most, from, had) { var o = (had || []).slice(), y = from || 0; while (y < rows.length) { y = AB.nextCut(rows, y, most); o.push(y); } return o; };
  AB.calmAt = function (rows, y) { return y <= 0 || y >= rows.length || (rows[y] <= CALM && rows[y - 1] <= CALM); };
  function measure(c, rows, at) { var g = c.getContext('2d'), w = c.width, step = Math.max(1, Math.floor(2e6 / w)); for (var y = 0; y < c.height; y += step) { var h = Math.min(step, c.height - y), d = g.getImageData(0, y, w, h).data, k = 0; for (var j = 0; j < h; j++) { var a = 255, b = 0, p = 255, q = 0, r = 255, s = 0; for (var i = 0; i < w; i++, k += 4) { var u = d[k], v = d[k + 1], z = d[k + 2]; if (u < a) a = u; if (u > b) b = u; if (v < p) p = v; if (v > q) q = v; if (z < r) r = z; if (z > s) s = z; } rows[at + y + j] = Math.max(b - a, q - p, s - r); } } }

  AB.rowsOf = function (c) { var r = new Uint8Array(c.height); measure(scaled(c, c.width, c.height, true), r, 0); return r; };

  // ---------------------------------------------------------------- 이어 붙인 긴 그림. 필요한 장만 들고 있는다.
  function Strip(toon, width, source) { this.toon = toon; this.width = width; this.source = source || null; this.parts = []; this.hold = new Map(); this.height = 0; this.most = (AB.room.phone ? 14 : AB.room.touch ? 30 : 90) * 1e6; }
  Strip.prototype = {
    open: function (step, gone) {
      var self = this, t = this.toon, W = this.width, looks = {}, sizes = [], narrow = 0; return each(t.pieces, function (p, i) { if (gone && gone()) return null; return (self.source ? Promise.resolve({width: self.source.width, height: self.source.height}) : AB.store.art(p.id)).then(function (a) { if (!a) throw new Error(T('그림 하나를 찾을 수 없습니다.')); sizes[i] = a; if (a.width < W) narrow++; }); }).then(function () {
        var y = 0; t.pieces.forEach(function (p, i) { var h = Math.max(1, Math.round(sizes[i].height * W / sizes[i].width)); self.parts.push({i: i, id: p.id, y0: y, y1: y + h}); y += h; var g = i < t.pieces.length - 1 ? Math.round(p.gap * W / t.width) : 0; if (g) { self.parts.push({gap: true, i: i, y0: y, y1: y + g}); y += g; } }); self.height = y; self.narrow = narrow; self.rows = new Uint8Array(y); var n = 0, all = self.parts.filter(function (p) { return !p.gap; });
        return each(all, function (p) { if (gone && gone()) return null; return self.canvas(p).then(function (c) { measure(c, self.rows, p.y0); var g = c.getContext('2d'); looks[p.id] = {first: rowColor(g, 0, c.width), last: rowColor(g, c.height - 1, c.width)}; return blobOf(scaled(c, 360, Math.max(1, Math.round(c.height * 360 / c.width))), 'image/jpeg', 0.8); }).then(function (b) { p.small = b; if (step) step(++n / all.length); return breathe(); }); });
      }).then(function () { self.parts.forEach(function (p) { if (p.gap) p.colors = AB.gapColors(t, p.i, looks); }); return self; });
    },
    canvas: function (p) { var self = this, had = this.hold.get(p); if (had) { this.hold.delete(p); this.hold.set(p, had); return Promise.resolve(had); } return (this.source ? Promise.resolve(this.source) : AB.picture(p.id, this.toon.paper)).then(function (c) { var o = scaled(c, self.width, p.y1 - p.y0, true); self.hold.set(p, o); var sum = 0; self.hold.forEach(function (c) { sum += c.width * c.height; }); Array.from(self.hold.keys()).some(function (k) { if (sum <= self.most || k === p) return sum <= self.most; sum -= self.hold.get(k).width * self.hold.get(k).height; self.hold.get(k).width = 1; self.hold.delete(k); return false; }); return o; }); },
    piece: function (y0, y1) { var self = this, o = canvas(this.width, y1 - y0), g = o.getContext('2d'); g.fillStyle = css(this.toon.paper); g.fillRect(0, 0, o.width, o.height); return each(this.parts.filter(function (p) { return p.y1 > y0 && p.y0 < y1; }), function (p) { var a = Math.max(y0, p.y0), b = Math.min(y1, p.y1); if (p.gap) { if (p.colors[0] === p.colors[1]) g.fillStyle = css(p.colors[0]); else { var l = g.createLinearGradient(0, p.y0 - y0, 0, p.y1 - y0); l.addColorStop(0, css(p.colors[0])); l.addColorStop(1, css(p.colors[1])); g.fillStyle = l; } g.fillRect(0, a - y0, o.width, b - a); return null; } return self.canvas(p).then(function (c) { g.drawImage(c, 0, a - p.y0, o.width, b - a, 0, a - y0, o.width, b - a); }); }).then(function () { return o; }); },
    close: function () { this.hold.forEach(function (c) { c.width = 1; }); this.hold.clear(); }
  };
  AB.Strip = Strip;

  // 크기 제한에 들어갈 때까지 JPG의 품질을 낮춘다
  function encode(c, kind, limit, good) {
    function jpg(q) { return blobOf(c, 'image/jpeg', q).then(function (b) { if (limit && b.size > limit && q > 0.3) return jpg(Math.max(0.3, q - 0.08)); return {blob: b, q: q, ext: 'jpg', over: !!limit && b.size > limit}; }); } if (kind === 'png') return blobOf(c, 'image/png').then(function (b) { return !limit || b.size <= limit ? {blob: b, q: 1, ext: 'png', over: false} : jpg(good); }); return jpg(good);
  }
  AB.encodePicture = encode;
  // cuts: 자르는 자리(끝 포함). 돌려주는 것: {files: [{name, blob, h}], notes: […]}
  AB.toonFiles = function (strip, cuts, setup, step, gone) {
    var limit = setup.mb * 1e6, total = setup.total * 1e6, good = 0.94, round = 0; function run() { var files = [], y = 0; return each(cuts, function (end, n) { if (gone && gone()) return null; var from = y; y = end; return strip.piece(from, end).then(function (c) { return encode(c, setup.kind, limit, good); }).then(function (e) { files.push({name: ('00' + (n + 1)).slice(-3) + '.' + e.ext, blob: e.blob, h: end - from, over: e.over}); if (step) step((n + 1) / cuts.length); return breathe(); }); }).then(function () { if (gone && gone()) return null; var sum = files.reduce(function (s, f) { return s + f.blob.size; }, 0); if (total && sum > total && good > 0.35 && round < 6) { round++; good = Math.max(0.35, good * Math.max(0.7, total / sum) - 0.02); return run(); } return {files: files, size: sum}; }); }
    return run().then(function (r) { if (!r) return null; var n = r.notes = [], big = r.files.filter(function (f) { return f.over; }).length; if (big) n.push(T('한 파일의 크기 제한을 넘은 그림이 있습니다. 자르는 길이를 줄여 보세요.')); if (total && r.size > total) n.push(T('모두 합친 크기가 제한을 넘습니다. 화를 둘로 나누어 올리세요.')); if (setup.files && r.files.length > setup.files) n.push(T('파일이 너무 많습니다. 화를 둘로 나누어 올리세요.')); if (setup.kind === 'png' && r.files.some(function (f) { return /jpg$/.test(f.name); })) n.push(T('PNG로는 제한을 넘는 그림을 JPG로 만들었습니다.')); return r; });
  };

  // ---------------------------------------------------------------- 파일을 그림으로. 아주 긴 그림은 빈 줄에서 여러 장으로 나눈다.
  // 돌려주는 것: [{id, gap}] (같은 파일에서 온 장들은 사이 없이 붙는다)
  AB.artsFromFile = function (f, width) {
    var name = f.name.replace(/\.[^.]+$/, '').slice(0, 60); return f.arrayBuffer().then(function (b) {
      var head = String.fromCharCode.apply(null, new Uint8Array(b, 0, Math.min(8, b.byteLength))); if (head.slice(0, 6) === 'ABDRAW') return AB.unpackFile(b).then(function (a) { return [{id: a.id}]; }); if (head.slice(0, 4) === '8BPS') return queue(function () { return AB.artFromPSD(AB.gear(), AB.readPSD(b), name).then(function (a) { return [{id: a.id}]; }); });
      return new Promise(function (yes, no) { var u = URL.createObjectURL(f), i = new Image(); i.onload = function () { yes(i); }; i.onerror = function () { no(new Error(T('열 수 없는 사진입니다.') + ' ' + f.name)); }; i.src = u; i.done = function () { URL.revokeObjectURL(u); }; }).then(function (i) {
        var w = Math.max(64, Math.min(width, i.naturalWidth)), k = w / i.naturalWidth, all = Math.max(64, Math.round(i.naturalHeight * k)), most = AB.longest(w), made = [], y = 0, n = 0; function next() { if (y >= all) return made; var h = Math.min(most, all - y), c = canvas(w, h), g = c.getContext('2d', {willReadFrequently: true}); g.imageSmoothingQuality = 'high'; g.drawImage(i, 0, y / k, i.naturalWidth, h / k, 0, 0, w, h); if (y + h < all) { var r = new Uint8Array(h + most); measure(c, r, 0); h = Math.min(AB.nextCut(r, 0, h), Math.max(64, all - y - 64)); } var a = AB.newArt(w, h, all > most ? name + ' ' + (++n) : name); y += h; return queue(function () { var e = new AB.Easel(AB.gear(), a); e.engine.make(a.sheets[0].id); e.engine.place(c, a.sheets[0].id); e.unsaved = true; return e.save().then(function () { var bad = e.failed; e.close(); if (bad) throw new Error(T('저장하지 못했습니다')); }); }).then(function () { made.push({id: a.id, gap: y < all ? 0 : undefined}); return next(); }); }
        return Promise.resolve(next()).then(function (l) { i.done(); return l; }, function (e) { i.done(); return each(made, function (m) { return AB.store.remove(m.id); }).then(function () { throw e; }); });
      });
    });
  };

  // ---------------------------------------------------------------- 여러 파일을 하나로(ZIP). 그림은 이미 눌러 담긴 것이라 그대로 넣는다.
  var table = null;
  function crc(d) { if (!table) { table = new Uint32Array(256); for (var n = 0; n < 256; n++) { var c = n; for (var k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; table[n] = c >>> 0; } } var x = 0xFFFFFFFF; for (var i = 0; i < d.length; i++) x = table[(x ^ d[i]) & 255] ^ (x >>> 8); return (x ^ 0xFFFFFFFF) >>> 0; }
  AB.crc = crc;
  AB.zip = function (files) {
    var now = new Date(), time = now.getHours() << 11 | now.getMinutes() << 5 | now.getSeconds() >> 1, day = (now.getFullYear() - 1980) << 9 | (now.getMonth() + 1) << 5 | now.getDate(), parts = [], list = [], at = 0;
    return each(files, function (f) { return f.blob.arrayBuffer().then(function (b) { var name = new TextEncoder().encode(f.name), size = b.byteLength, sum = crc(new Uint8Array(b)); function head(sign, more) { var h = new DataView(new ArrayBuffer(more ? 46 : 30)), o = more ? 2 : 0; h.setUint32(0, sign, true); if (more) h.setUint16(4, 20, true); h.setUint16(4 + o, 20, true); h.setUint16(6 + o, 0x0800, true); h.setUint16(10 + o, time, true); h.setUint16(12 + o, day, true); h.setUint32(14 + o, sum, true); h.setUint32(18 + o, size, true); h.setUint32(22 + o, size, true); h.setUint16(26 + o, name.length, true); if (more) h.setUint32(42, at, true); return h.buffer; } parts.push(head(0x04034b50), name, f.blob); list.push(head(0x02014b50, true), name); at += 30 + name.length + size; }); }).then(function () { var size = list.reduce(function (s, x) { return s + x.byteLength; }, 0), e = new DataView(new ArrayBuffer(22)); e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true); e.setUint32(12, size, true); e.setUint32(16, at, true); return new Blob(parts.concat(list, [e.buffer]), {type: 'application/zip'}); });
  };

  // ---------------------------------------------------------------- 보관 파일(.abtoon): 설명과 그림 작업 파일을 모두 담는다
  AB.packToon = function (t) { var l = []; return each(t.pieces, function (p, i) { return AB.store.art(p.id).then(function (a) { if (!a) throw new Error(T('그림 하나를 찾을 수 없습니다.')); return AB.packFile(a); }).then(function (b) { l[i] = b; }); }).then(function () { var j = new TextEncoder().encode(JSON.stringify({toon: t, sizes: l.map(function (b) { return b.size; })})), n = new Uint8Array(4); new DataView(n.buffer).setUint32(0, j.length); return new Blob(['ABTOON1\n', n, j].concat(l), {type: 'application/octet-stream'}); }); };
  AB.unpackToon = function (buffer) { var n = new DataView(buffer).getUint32(8), j, at = 12 + n, made = []; try { j = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 12, n))); } catch (e) { return Promise.reject(new Error(T('작업 파일이 온전하지 않습니다.'))); } var t = AB.tidyToon(j.toon || {}), sizes = Array.isArray(j.sizes) ? j.sizes : []; if (sizes.length !== t.pieces.length) return Promise.reject(new Error(T('작업 파일이 온전하지 않습니다.'))); return each(t.pieces, function (p, i) { var b = buffer.slice(at, at + sizes[i]); at += sizes[i]; return AB.unpackFile(b).then(function (a) { made.push(a.id); p.id = a.id; }); }).then(function () { t.id = AB.uid(); t.created = Date.now(); return put(t); }, function (e) { return each(made, function (id) { return AB.store.remove(id); }).then(function () { throw e; }); }); };

  // ---------------------------------------------------------------- 그림 나누기와 잇기. 새 그림을 만들고, 옛 그림은 되돌릴 수 있게 잠깐 남겨 둔다.
  function part(id, y, h) { var n = AB.uid(); return AB.store.copy(id, n).then(function () { return openArt(n); }).then(function (e) { e.art.name = e.art.name.replace(new RegExp(' ' + T('사본') + '$'), ''); e.crop(0, y, e.art.width, h); return e.save().then(function () { var bad = e.failed; e.close(); if (bad) throw new Error(T('저장하지 못했습니다')); return n; }, function (x) { e.close(); throw x; }); }).catch(function (x) { return AB.store.remove(n).then(function () { throw x; }); }); }
  AB.toons.split = function (id, art, ys) {
    var made = []; return queue(function () { return AB.store.art(art).then(function (a) { var l = [0].concat(ys, [a.height]); return each(l.slice(1), function (y, i) { return part(art, l[i], y - l[i]).then(function (n) { made.push(n); }); }); }); }).then(function () { return AB.toons.change(id, function (t) { var i = t.pieces.findIndex(function (p) { return p.id === art; }), old; if (i < 0) return false; old = t.pieces[i]; t.pieces.splice.apply(t.pieces, [i, 1].concat(made.map(function (n, k) { return {id: n, gap: k === made.length - 1 ? old.gap : 0, color: k === made.length - 1 ? old.color : null, fade: k === made.length - 1 && old.fade, note: k ? '' : old.note}; }))); }); }).then(function (t) { return {toon: t, made: made, gone: [art]}; }, function (x) { return each(made, function (n) { return AB.store.remove(n); }).then(function () { throw x; }); });
  };
  // 한 색으로 칠한 띠를 맨 아래에 깐다(종이 색이 서로 다를 때)
  // 이은 그림에서는 말풍선이 아래 그림에 가리지 않게 맨 위로 모은다. n: 위쪽 그림의 레이어 수
  function talkOnTop(e, n) {
    var l = e.art.sheets, busy = {}; (e.art.acts || []).forEach(function (q) { q.sheets.forEach(function (s) { busy[s] = true; }); });
    function top(from, to) { var r = []; for (var i = to - 1; i >= from; i--) { var s = l[i]; if (!s.form || s.form.kind !== 'comic' || !s.shown || s.clip || s.blend || s.opacity < 1 || busy[s.id] || s.folder || s.veil || (l[i + 1] && l[i + 1].clip)) break; r.unshift(s); } return r; }
    function same(p, q) { var x = JSON.parse(JSON.stringify(p)), y = JSON.parse(JSON.stringify(q)), a = x.words || x.form, b = y.words || y.form; if (!a || !b || x.id !== y.id) return false; var near = a.place.every(function (v, i) { return Math.abs(v - b.place[i]) < (i > 3 ? 2 : 0.01); }); a.place = b.place = 0; return near && JSON.stringify(x) === JSON.stringify(y); }
    var a = top(0, n), b = top(n, l.length), sum = a.concat(b).reduce(function (s, x) { return s + x.form.list.length; }, 0); if (!a.length) return; e.art.sheets = l = l.filter(function (s) { return a.indexOf(s) < 0; }).concat(a); if (!b.length || sum > 200) return;
    var into = a[a.length - 1], ids = {}; into.form.list.forEach(function (x) { ids[x.id] = x; });
    b.forEach(function (s) { s.form.list.forEach(function (x) { if (ids[x.id]) { if (same(ids[x.id], x)) return; x.id = AB.uid(); } ids[x.id] = x; into.form.list.push(x); }); l.splice(l.indexOf(s), 1); e.engine.remove(s.id); e.engine.changed.delete(s.id); }); e.redraw(into);
  }
  function plate(e, a, b, y0, y1, name) { var n = AB.newSheet(name), tall = a === b ? 4 : Math.min(2048, y1 - y0), c = canvas(4, tall), g = c.getContext('2d'), l = g.createLinearGradient(0, 0, 0, tall); l.addColorStop(0, css(a)); l.addColorStop(1, css(b)); g.fillStyle = l; g.fillRect(0, 0, 4, tall); e.engine.make(n.id); e.engine.place(c, n.id, [e.art.width / 4, 0, 0, (y1 - y0) / tall, 0, y0]); e.art.sheets.unshift(n); }
  AB.toons.join = function (id, art, colours) {
    var made = AB.uid(), t0, gone; return queue(function () { return AB.toons.get(id).then(function (t) {
      t0 = t; var i = t.pieces.findIndex(function (p) { return p.id === art; }), x = t.pieces[i], y = t.pieces[i + 1]; if (i < 0 || !y) throw new Error(T('아래에 이을 그림이 없습니다.')); gone = [x.id, y.id]; return Promise.all([AB.store.art(x.id), AB.store.art(y.id)]).then(function (l) {
        var a = AB.tidyArt(l[0]), b = AB.tidyArt(l[1]), k = a.width / b.width, gap = Math.round(x.gap * a.width / t.width), top = a.height + gap, h = top + Math.round(b.height * k), back = colours || [x.color === null ? t.paper : x.color, x.color === null ? t.paper : x.color], base = a.paperShown ? a.paper : t.paper, low = b.paperShown ? b.paper : t.paper, band = gap && (back[0] !== base || back[1] !== base), more = (band ? 1 : 0) + (low !== base ? 1 : 0); if (h > AB.longest(a.width) || AB.partsOf(a).length + AB.partsOf(b).length + more > AB.layerLimit(a.width, h)) throw new Error(T('이으면 이 기기에서 다루기에 너무 큽니다.'));
        return AB.store.copy(x.id, made).then(function () { return openArt(made); }).then(function (e) { return openArt(y.id).then(function (o) {
          try {
            e.art.name = a.name; e.crop(0, 0, a.width, h); e.art.paperShown = true; e.art.paper = base; var u = o.unit / e.unit, m = M.mul(M.size(k), M.move(0, top)), names = {}; more = JSON.parse(JSON.stringify({sheets: o.art.sheets, folders: o.art.folders || []})); names = AB.renameParts(more); AB.partsOf(o.art).forEach(function (n) { e.engine.make(names[n]); e.gear.paste(o.engine.sheets.get(n), e.engine.sheets.get(names[n]), m, 0); e.engine.mark(names[n], e.engine.box()); }); if (more.folders.length) e.art.folders = (e.art.folders || []).concat(more.folders); more.sheets.forEach(function (c, n) { if (!n) c.clip = false; e.art.sheets.push(c); var w = c.words || c.form; if (w) { w.place = M.mul(M.mul(M.size(u), w.place), m); e.redraw(c); } if (c.place) AB.carryPlace(c.place, m); if (c.doll) c.doll.moved = M.mul(c.doll.moved, m); });
            // 그린 선의 기억도 함께
            o.art.sheets.forEach(function (s) { var q = o.linesOf(s.id), n = names[s.id]; if (!q) return; e.paths.set(n, q); e.trustLines(n); e.carryLines([n], m); });
            (o.art.acts || []).forEach(function (q) { q = JSON.parse(JSON.stringify(q)); q.id = AB.uid(); q.sheets = q.sheets.map(function (s) { return names[s]; }).filter(Boolean); AB.act.carry(q, m); e.art.acts = (e.art.acts || []).concat([q]); }); talkOnTop(e, a.sheets.length); if (low !== base) plate(e, low, low, top, h, T('종이')); if (band) plate(e, back[0], back[1], a.height, top, T('여백')); e.unsaved = true;
          } finally { o.close(); } return e.save().then(function () { if (e.failed) throw new Error(T('저장하지 못했습니다')); });
        }).then(function () { e.close(); }, function (z) { e.close(); throw z; }); });
      });
    }); }).then(function () { return AB.toons.change(id, function (t) { var i = t.pieces.findIndex(function (p) { return p.id === gone[0]; }); if (i < 0 || !t.pieces[i + 1] || t.pieces[i + 1].id !== gone[1]) throw new Error(T('그 사이에 순서가 바뀌었습니다. 다시 해 주세요.')); var a = t.pieces[i], b = t.pieces[i + 1]; t.pieces.splice(i, 2, {id: made, gap: b.gap, color: b.color, fade: b.fade, note: [a.note, b.note].filter(Boolean).join('\n')}); }); }).then(function (t) { return {toon: t, made: [made], gone: gone, before: t0}; }, function (x) { return AB.store.remove(made).then(function () { throw x; }); });
  };
})();
