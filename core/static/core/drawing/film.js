/* ABCHICKEND DRAWING 웹판 - 움직이는 그림을 GIF나 영상(MP4)으로 저장한다. 모두 이 브라우저 안에서 만든다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, h = AB.h, T = AB.T;

  // 영상 라이브러리(mediabunny)는 저장할 때 한 번만 받는다
  var tools = null; function kit() { return tools || (tools = import(AB.figureFiles.film).catch(function (e) { tools = null; throw e; })); }
  function rate(w, h, fps) { return Math.round(Math.min(24e6, Math.max(2e6, w * h * fps * 0.16))); }
  function size(a, long) { var k = Math.min(1, long / Math.max(a.width, a.height)); return [Math.max(8, Math.floor(a.width * k / 2) * 2), Math.max(8, Math.floor(a.height * k / 2) * 2)]; }
  AB.film = {
    size: size,
    may: function (a, long) { if (typeof VideoEncoder === 'undefined') return Promise.resolve(false); var s = size(a, long); return kit().then(function (m) { return m.canEncodeVideo('avc', {width: s[0], height: s[1], bitrate: rate(s[0], s[1], 30)}); }).catch(function (e) { console.error(e); return false; }); },
    // 한 장씩 그린 것만 있으면 장을 그대로 쓴다(사이를 억지로 만들지 않는다)
    pure: function (k) { var p = k.reelPlan(), a = k.art; return p && p.ids.length > 1 && !k.moving().length && !a.fall && !a.lens ? p : null; },
    // 장 n개를 놓을 표. 한 변과 넓이가 기기의 한도를 넘으면 null
    table: function (n, w, z) { var side = AB.room.touch ? 4096 : 8192, area = AB.room.touch ? 16e6 : 64e6, best = null, c, r, v; for (c = 1; c <= n; c++) { r = Math.ceil(n / c); if (c * w > side || r * z > side || c * w * r * z > area) continue; v = Math.max(c * w, r * z) + (c * r - n) * 0.01; if (!best || v < best.v) best = {cols: c, rows: r, v: v}; } return best; },
    // o: {kind: 'gif'|'mp4'|'apng'|'zip'|'sheet', long, rounds, clear, name, gone(), step(0…1)} → 파일
    make: function (k, o) {
      k.still(); if (k.cast) k.cast.hide();
      return k.stageShow(o.long, o.gone, o.clear && o.kind !== 'mp4').then(function (s) {
        if (!s) return null; var e = s.engine, w = e.w, z = e.h, all = e.box(), pure = AB.film.pure(k), f = {w: w, h: z, length: s.length, plan: s.plan, pure: pure, last: -1};
        f.shot = function (u) { return s.frame(u).then(function () { if (s.gear.gl.isContextLost()) throw new Error(T('그래픽이 멈춰 저장하지 못했습니다.')); return s.gear.read(e.whole, all); }); };
        // 몇째 칸의 모습
        f.tick = function (t) { return f.shot((t + 0.5) / s.plan.fps / s.length); };
        return {gif: gif, mp4: mp4, apng: apng, zip: shots, sheet: sheet}[o.kind](f, o).then(function (b) { s.close(); return b; }, function (x) { s.close(); if (x.message === 'gone') return null; throw x; });
      });
    }
  };
  function each(n, o, f, from, to) { var i = 0; return (function next() { if (o.gone()) return Promise.reject(new Error('gone')); if (i >= n) return Promise.resolve(); return Promise.resolve(f(i)).then(function () { i++; o.step(from + (to - from) * i / n); return next(); }); })(); }
  // 이어지는 같은 장은 하나로: [{t: 첫 칸, n: 몇 칸}]
  function runs(p) { var l = []; p.ticks.forEach(function (i, t) { var e = l[l.length - 1]; if (e && e.i === i) e.n++; else l.push({i: i, t: t, n: 1}); }); return l; }
  // 장마다 처음 나오는 칸
  function firsts(p) { return p.ids.map(function (id, i) { return p.ticks.indexOf(i); }); }
  // 전체를 훑어 색을 고른 다음 장면마다 적는다
  function gif(f, o) {
    var p = f.plan, l = f.pure ? runs(p) : null, fps = l ? p.fps : p ? p.fps * Math.max(1, Math.round(20 / p.fps)) : 20, n = l ? l.length : Math.max(2, Math.round(f.length * fps)), look = Math.min(l ? 24 : 12, n), W = new Worker(AB.figureFiles.gif), no = 0, waits = {}; function at(i) { return l ? f.tick(l[i].t) : f.shot((i + (p ? 0.5 : 0)) / n); } function cs(t) { return Math.round(t * 100 / fps); }
    W.onmessage = function (e) { var f = waits[e.data.n]; delete waits[e.data.n]; if (e.data.error) f[1](new Error(e.data.error)); else f[0](e.data.r); }; W.onerror = function (e) { Object.keys(waits).forEach(function (k) { waits[k][1](new Error(e.message || 'gif')); }); waits = {}; }; function ask(op, q, lend) { return new Promise(function (y, f) { waits[++no] = [y, f]; W.postMessage(Object.assign({n: no, op: op}, q || {}), lend || []); }); }
    return ask('open', {clear: o.clear}).then(function () { return each(look, o, function (i) { return at(Math.floor(i * n / look)).then(function (d) { return ask('seen', {d: d}, [d.buffer]); }); }, 0, 0.15); }).then(function () { return ask('begin', {w: f.w, h: f.h, once: !!p && p.way === 'once'}); }).then(function () { return each(n, o, function (i) { return at(i).then(function (d) { var t = l ? l[i].t : i; return ask('add', {d: d, wait: cs(t + (l ? l[i].n : 1)) - cs(t)}, [d.buffer]); }); }, 0.15, 1); }).then(function () { return ask('done'); }).then(function (b) { W.terminate(); return b; }, function (e) { W.terminate(); throw e; });
  }
  // 사파리는 색의 범위를 거꾸로 적는다(CUT에서 확인한 것과 같다)
  function range(_, m) { var c = m && m.decoderConfig, s = c && c.colorSpace; if (s && s.fullRange && /Apple/.test(navigator.vendor)) c.colorSpace = {primaries: s.primaries, transfer: s.transfer, matrix: s.matrix, fullRange: false}; }
  // 한 장씩 그린 것은 그 빠르기의 배수로 적는다(1초에 24장 이상이라야 어디서나 잘 나온다)
  function mp4(f, o) {
    var p = f.plan, w = f.w, z = f.h, fps = p ? p.fps * Math.ceil(24 / p.fps) : 30, n = Math.max(2, Math.round(f.length * fps)), rounds = o.rounds || 1, all = n * rounds, c = document.createElement('canvas'), g, had = -1; c.width = w; c.height = z; g = c.getContext('2d', {alpha: false});
    function put(i) { var t = f.pure ? p.ticks[Math.floor((i + 0.5) / fps * p.fps) % p.ticks.length] : -1; if (t >= 0 && t === had) return Promise.resolve(); had = t; return f.shot((i + (p ? 0.5 : 0)) / n).then(function (d) { g.drawImage(AB.toCanvas(d, w, z, '#fff'), 0, 0); }); }
    return kit().then(function (m) {
      var target = new m.BufferTarget(), out = new m.Output({format: new m.Mp4OutputFormat({fastStart: 'in-memory'}), target: target}), v = new m.CanvasSource(c, {codec: 'avc', bitrate: rate(w, z, fps), keyFrameInterval: 2, latencyMode: 'quality', onEncodedPacket: range}), i = 0; out.addVideoTrack(v, {frameRate: fps});
      function next() { if (o.gone()) return out.cancel().then(function () { return null; }); if (i >= all) return out.finalize().then(function () { return new Blob([target.buffer], {type: 'video/mp4'}); }); return put(i % n).then(function () { return v.add(i / fps, 1 / fps); }).then(function () { i++; o.step(i / all); return next(); }); } return out.start().then(next).catch(function (e) { return Promise.resolve(out.cancel()).catch(function () { /* 이미 멈췄다 */ }).then(function () { throw e; }); });
    });
  }
  function png(c) { return AB.encodePicture(c, 'png', 0, 1).then(function (e) { return e.blob; }); }
  // 장마다 그림 파일 하나씩
  function shots(f, o) { var l = firsts(f.plan), files = [], wide = String(l.length).length, c; return each(l.length, o, function (i) { return f.tick(l[i]).then(function (d) { c = AB.toCanvas(d, f.w, f.h); return png(c); }).then(function (b) { files.push({name: (o.name || 'frame') + ' ' + ('000' + (i + 1)).slice(-Math.max(2, wide)) + '.png', blob: b}); }); }, 0, 0.95).then(function () { return AB.zip(files); }).then(function (z) { AB.film.looks = files.slice(0, 8).map(function (x) { return x.blob; }); o.step(1); return z; }); }
  // 모든 장을 한 장에 줄지어
  function sheet(f, o) { var l = firsts(f.plan), t = AB.film.table(l.length, f.w, f.h), c, g; if (!t) return Promise.reject(new Error(T('이 기기에서 만들기에는 너무 큽니다.'))); c = document.createElement('canvas'); c.width = t.cols * f.w; c.height = t.rows * f.h; g = c.getContext('2d'); return each(l.length, o, function (i) { return f.tick(l[i]).then(function (d) { g.drawImage(AB.toCanvas(d, f.w, f.h), i % t.cols * f.w, Math.floor(i / t.cols) * f.h); }); }, 0, 0.9).then(function () { return png(c); }).then(function (b) { c.width = 1; o.step(1); return b; }); }
  // 움직이는 PNG: 색이 그대로이고 가장자리까지 부드럽게 비친다. 달라진 네모만 적는다.
  function chunks(b) { var v = new DataView(b), at = 8, l = []; while (at + 12 <= b.byteLength) { var n = v.getUint32(at); l.push({kind: String.fromCharCode(v.getUint8(at + 4), v.getUint8(at + 5), v.getUint8(at + 6), v.getUint8(at + 7)), d: new Uint8Array(b, at + 8, n)}); at += n + 12; } return l; }
  function chunk(kind, d) { var b = new Uint8Array(d.length + 12), v = new DataView(b.buffer), i; v.setUint32(0, d.length); for (i = 0; i < 4; i++) b[4 + i] = kind.charCodeAt(i); b.set(d, 8); v.setUint32(d.length + 8, AB.crc(b.subarray(4, d.length + 8))); return b; }
  function changed(a, b, w, h) { var p = new Uint32Array(a.buffer, a.byteOffset, w * h), q = new Uint32Array(b.buffer, b.byteOffset, w * h), x0 = w, y0 = h, x1 = -1, y1 = -1, x, y, i = 0; for (y = 0; y < h; y++) for (x = 0; x < w; x++, i++) if (p[i] !== q[i]) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; y1 = y; } return x1 < 0 ? [0, 0, 1, 1] : [x0, y0, x1 - x0 + 1, y1 - y0 + 1]; }
  function apng(f, o) {
    var l = runs(f.plan), out = [new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10])], no = 0, last = null, kind = ''; function u32(l) { var b = new Uint8Array(l.length * 4), v = new DataView(b.buffer); l.forEach(function (x, i) { v.setUint32(i * 4, x); }); return b; }
    return each(l.length, o, function (i) { return f.tick(l[i].t).then(function (d) {
      var r = last ? changed(last, d, f.w, f.h) : [0, 0, f.w, f.h], c = AB.toCanvas(d, f.w, f.h), q; last = d; if (i) { q = document.createElement('canvas'); q.width = r[2]; q.height = r[3]; q.getContext('2d').drawImage(c, -r[0], -r[1]); c = q; }
      return png(c).then(function (b) { return b.arrayBuffer(); }).then(function (b) {
        var t = chunks(b), head = t[0].d, now = Array.from(head.subarray(8)).join(), fc = new Uint8Array(26); if (!i) { kind = now; out.push(chunk('IHDR', head)); t.forEach(function (x) { if (['sRGB', 'gAMA', 'cHRM', 'iCCP', 'cICP'].indexOf(x.kind) >= 0) out.push(chunk(x.kind, x.d)); }); out.push(chunk('acTL', u32([l.length, f.plan.way === 'once' ? 1 : 0]))); } else if (now !== kind) throw new Error('png');
        fc.set(u32([no++, r[2], r[3], r[0], r[1]])); fc.set([l[i].n >> 8, l[i].n & 255, f.plan.fps >> 8, f.plan.fps & 255, 0, 0], 20); out.push(chunk('fcTL', fc)); t.forEach(function (x) { var e; if (x.kind !== 'IDAT') return; if (!i) { out.push(chunk('IDAT', x.d)); return; } e = new Uint8Array(x.d.length + 4); e.set(u32([no++])); e.set(x.d, 4); out.push(chunk('fdAT', e)); });
      }); }); }, 0, 1).then(function () { out.push(chunk('IEND', new Uint8Array(0))); return new Blob(out, {type: 'image/png'}); });
  }

  // ---------------------------------------------------------------- 저장 창
  // 고를 수 있는 길이: 가까운 바퀴 수로 맞춘다
  function turnsOf(length) { var l = [1]; [3, 6, 10, 15, 30, 60].forEach(function (t) { var r = Math.round(t / length); if (r >= 1 && l.indexOf(r) < 0 && r * length <= 61) l.push(r); }); return l.sort(function (a, b) { return a - b; }); }
  AB.filmDialog = function (d) {
    var k = d.easel, a = k.art, big = Math.max(a.width, a.height), kind = AB.keep.get('filmAs', 'gif'), clear = false, rounds = 0, body = h('div.saver'), can = null, longs = {}, was = !!k.show, pure, length, once; if (!k.lively()) { AB.toast(T('먼저 움직이게 해 주세요.')); return Promise.resolve(); } k.still(); pure = AB.film.pure(k); length = k.span(); once = !!k.reel && k.reel.reel.way === 'once'; if (!a.paperShown) clear = true;
    function sizes(kind) { var l = {gif: pure ? [360, 540, 720, 1080, 1280] : [360, 540, 800], mp4: [720, 1080, 1920], apng: [320, 540, 720, 1080], zip: [540, 1080, 2048, 4096], sheet: [64, 128, 256, 512, 1024]}[kind], top = l[l.length - 1]; l = l.filter(function (x) { return x <= big; }); if (big < top && l.indexOf(big) < 0) l.push(big); if (kind === 'sheet') l = l.filter(function (x) { var s = size(a, x); return AB.film.table(pure.ids.length, s[0], s[1]); }); return l.length ? l : [big]; }
    function mid(l, want) { return l.filter(function (x) { return x <= want; }).pop() || l[0]; } longs.gif = pure ? mid(sizes('gif'), 720) : sizes('gif').slice(0, 2).pop(); longs.mp4 = pure ? sizes('mp4').pop() : sizes('mp4').slice(0, 2).pop(); longs.apng = mid(sizes('apng'), 540); longs.zip = sizes('zip').pop(); if (pure) longs.sheet = mid(sizes('sheet'), 256);
    var turns = once ? [1] : turnsOf(length); rounds = turns.slice().sort(function (p, q) { return Math.abs(p * length - 6) - Math.abs(q * length - 6) || p - q; })[0]; var kinds = [['gif', 'GIF', '끝없이 되풀이되는 움직이는 그림. 채팅방, 블로그'], ['mp4', T('영상 (MP4)'), '더 또렷하고 부드럽게. 쇼츠, 릴스, 유튜브']]; if (pure) kinds.push(['apng', T('움직이는 PNG'), '색이 그대로이고 투명한 가장자리도 깨끗합니다. 스티커'], ['zip', T('장마다 PNG'), '그림 파일 여러 장을 ZIP 하나로. 영상 편집'], ['sheet', T('한 장에 모아서'), '모든 장을 표로 놓은 그림. 게임, 웹'] ); if (!kinds.some(function (x) { return x[0] === kind; })) kind = 'gif';
    function draw() {
      body.textContent = ''; kinds.forEach(function (x) { var off = x[0] === 'mp4' && can === false; body.appendChild(h('button.kind' + (kind === x[0] ? '.on' : ''), {type: 'button', 'data-kind': x[0], disabled: off, onclick: function () { kind = x[0]; AB.keep.set('filmAs', kind); draw(); }}, [h('b', {text: x[1]}), h('span', {text: T(off ? '이 브라우저에서는 영상을 만들 수 없습니다.' : x[2])})])); });
      body.appendChild(h('h4', {text: T(kind === 'sheet' ? '한 칸의 크기' : '크기')})); body.appendChild(AB.seg(sizes(kind).slice(-4).map(function (l) { return [l, size(a, l).join('×')]; }), longs[kind], function (v) { longs[kind] = v; if (kind === 'sheet') draw(); })); if (kind === 'mp4') { body.appendChild(h('h4', {text: T('길이')})); body.appendChild(AB.seg(turns.slice(0, 6).map(function (r) { return [r, Math.round(r * length * 10) / 10 + T('초')]; }), rounds, function (v) { rounds = v; })); } else body.appendChild(AB.toggle(T('종이 없이 투명하게'), clear, function (v) { clear = v; }, T('메신저에 붙이기 좋습니다.')));
      if (kind === 'sheet') { var s = size(a, longs.sheet), t = AB.film.table(pure.ids.length, s[0], s[1]); if (t) body.appendChild(h('p.note', {text: t.cols + ' × ' + t.rows + ' · ' + t.cols * s[0] + '×' + t.rows * s[1]})); }
    }
    if (typeof VideoEncoder === 'undefined') { can = false; if (kind === 'mp4') kind = 'gif'; } else AB.film.may(a, longs.mp4).then(function (y) { can = y; if (!y) { if (kind === 'mp4') kind = 'gif'; if (body.isConnected) draw(); } });
    draw(); return AB.dialog(T('움직이는 그림 저장'), [body], [{text: T('취소'), value: function () { return null; }}, {text: T('만들기'), main: true, value: function () { return true; }}]).then(function (y) { if (y) return work(); if (was && k.lively()) k.perform(); });
    function work() {
      var bar = h('i'), pct = h('span', {text: '0%'}), gone = false, box = h('div.making-film', [h('div.meter', [bar]), h('p', [h('span', {text: T('이 창을 닫지 말고 잠깐 기다려 주세요.')}), pct])]), p = AB.dialog(T('만드는 중'), [box], [{text: T('그만두기'), value: function () { return null; }}]), close = AB.dialog.close; p.then(function () { gone = true; });
      return AB.film.make(k, {kind: kind, long: longs[kind], rounds: rounds, clear: clear, name: d.file('x').slice(0, -2), gone: function () { return gone || k.closed; }, step: function (v) { bar.style.width = v * 100 + '%'; pct.textContent = Math.round(v * 100) + '%'; }}).then(function (b) { if (gone || !b) return; close(null); return ready(b); }, function (e) { console.error(e); if (!gone) close(null); AB.toast(T('파일을 만들지 못했습니다.') + ' ' + T('더 작은 크기로 다시 해 보세요.')); });
    }
    // 다 된 것을 보여 주고, 저장은 이 창의 단추를 눌러서 한다(휴대폰은 누른 바로 그때만 나눌 수 있다)
    function ready(b) {
      var u = URL.createObjectURL(b), n = kind === 'sheet' ? d.file('x').slice(0, -2) + ' sheet.png' : d.file(kind === 'apng' ? 'png' : kind), see = kind === 'zip' ? h('div.filmstrip', AB.film.looks.map(function (x) { var i = h('img', {alt: ''}), v = URL.createObjectURL(x); i.onload = function () { URL.revokeObjectURL(v); }; i.src = v; return i; })) : kind !== 'mp4' ? h('img', {src: u, alt: ''}) : h('video', {src: u, autoplay: true, loop: true, muted: true, playsinline: true, controls: true}), f = new File([b], n, {type: b.type}), share = !!(AB.room.touch && navigator.canShare && navigator.canShare({files: [f]})), mb = b.size / 1048576, foot = [{text: T('닫기'), value: function () { return null; }}]; if (kind === 'mp4') see.muted = true;
      if (share) foot.push({text: T('다른 앱으로'), value: function () { navigator.share({files: [f]}).catch(function () { /* 그만둠 */ }); return null; }}); foot.push({text: T('저장하기'), main: true, value: function () { AB.save(b, n); AB.toast(T('저장했습니다.') + ' ' + n); return null; }}); AB.film.last = b;
      return AB.dialog(T('다 됐습니다'), [h('div.result' + (clear && kind !== 'mp4' ? '.check' : ''), [see]), h('p', {text: n + ' · ' + (mb < 0.1 ? Math.round(b.size / 1024) + 'KB' : mb.toFixed(1) + 'MB')})], foot).then(function () { setTimeout(function () { URL.revokeObjectURL(u); }, 60000); });
    }
  };
})();
