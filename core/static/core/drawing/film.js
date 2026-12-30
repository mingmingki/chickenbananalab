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
    // o: {kind: 'gif'|'mp4', long, rounds, clear, gone(), step(0…1)} → 파일
    make: function (k, o) {
      var art = k.art, length = art.loop || 3, long = o.long; k.still(); if (k.cast) k.cast.hide();
      return k.stageShow(long, o.gone, o.clear && o.kind === 'gif').then(function (s) {
        if (!s) return null; var e = s.engine, w = e.w, z = e.h, all = e.box(), job; function shot(u) { return s.frame(u).then(function () { if (s.gear.gl.isContextLost()) throw new Error(T('그래픽이 멈춰 저장하지 못했습니다.')); return s.gear.read(e.whole, all); }); }
        job = o.kind === 'gif' ? gif(s, shot, w, z, length, o) : mp4(s, shot, w, z, length, o); return job.then(function (b) { s.close(); return b; }, function (x) { s.close(); throw x; });
      });
    }
  };
  // 전체를 훑어 색을 고른 다음 장면마다 적는다
  function gif(s, shot, w, z, length, o) {
    var fps = 20, n = Math.max(2, Math.round(length * fps)), look = Math.min(12, n), W = new Worker(AB.figureFiles.gif), no = 0, waits = {}; W.onmessage = function (e) { var f = waits[e.data.n]; delete waits[e.data.n]; if (e.data.error) f[1](new Error(e.data.error)); else f[0](e.data.r); }; W.onerror = function (e) { Object.keys(waits).forEach(function (k) { waits[k][1](new Error(e.message || 'gif')); }); waits = {}; }; function ask(op, q, lend) { return new Promise(function (y, f) { waits[++no] = [y, f]; W.postMessage(Object.assign({n: no, op: op}, q || {}), lend || []); }); }
    function each(count, f, from, to) { var i = 0; return (function next() { if (o.gone()) return Promise.reject(new Error('gone')); if (i >= count) return Promise.resolve(); return shot(i / count).then(f).then(function () { i++; o.step(from + (to - from) * i / count); return next(); }); })(); }
    return ask('open', {clear: o.clear}).then(function () { return each(look, function (d) { return ask('seen', {d: d}, [d.buffer]); }, 0, 0.15); }).then(function () { return ask('begin', {w: w, h: z, fps: fps}); }).then(function () { return each(n, function (d) { return ask('add', {d: d}, [d.buffer]); }, 0.15, 1); }).then(function () { return ask('done'); }).then(function (b) { W.terminate(); return b; }, function (e) { W.terminate(); if (e.message === 'gone') return null; throw e; });
  }
  // 사파리는 색의 범위를 거꾸로 적는다(CUT에서 확인한 것과 같다)
  function range(_, m) { var c = m && m.decoderConfig, s = c && c.colorSpace; if (s && s.fullRange && /Apple/.test(navigator.vendor)) c.colorSpace = {primaries: s.primaries, transfer: s.transfer, matrix: s.matrix, fullRange: false}; }
  function mp4(s, shot, w, z, length, o) {
    var fps = 30, n = Math.max(2, Math.round(length * fps)), rounds = o.rounds || 1, all = n * rounds, c = document.createElement('canvas'), g; c.width = w; c.height = z; g = c.getContext('2d', {alpha: false});
    return kit().then(function (m) {
      var target = new m.BufferTarget(), out = new m.Output({format: new m.Mp4OutputFormat({fastStart: 'in-memory'}), target: target}), v = new m.CanvasSource(c, {codec: 'avc', bitrate: rate(w, z, fps), keyFrameInterval: 2, latencyMode: 'quality', onEncodedPacket: range}), i = 0; out.addVideoTrack(v, {frameRate: fps});
      function next() { if (o.gone()) return out.cancel().then(function () { return null; }); if (i >= all) return out.finalize().then(function () { return new Blob([target.buffer], {type: 'video/mp4'}); }); return shot(i % n / n).then(function (d) { g.drawImage(AB.toCanvas(d, w, z, '#fff'), 0, 0); return v.add(i / fps, 1 / fps); }).then(function () { i++; o.step(i / all); return next(); }); } return out.start().then(next).catch(function (e) { return Promise.resolve(out.cancel()).catch(function () { /* 이미 멈췄다 */ }).then(function () { throw e; }); });
    });
  }

  // ---------------------------------------------------------------- 저장 창
  AB.filmDialog = function (d) {
    var k = d.easel, a = k.art, big = Math.max(a.width, a.height), kind = AB.keep.get('filmAs', 'gif'), clear = false, rounds = 0, body = h('div.saver'), can = null, length = a.loop || 3, longs = {}, was = !!k.show; if (!k.lively()) { AB.toast(T('먼저 움직이게 해 주세요.')); return Promise.resolve(); } if (!a.paperShown) clear = true;
    function sizes(kind) { var l = (kind === 'gif' ? [360, 540, 800] : [720, 1080, 1920]).filter(function (x) { return x <= big; }); return l.length ? l : [big]; } longs.gif = sizes('gif').slice(0, 2).pop(); longs.mp4 = sizes('mp4').slice(0, 2).pop(); var turns = [1, 2, 3, 4, 6, 8, 10].filter(function (r, i) { return !i || r * length <= 60; }).slice(0, 5); rounds = turns.find(function (r) { return r * length >= 6; }) || 1; k.still();
    function draw() {
      body.textContent = ''; [['gif', 'GIF', '끝없이 되풀이되는 움직이는 그림. 채팅방, 블로그'], ['mp4', T('영상 (MP4)'), '더 또렷하고 부드럽게. 쇼츠, 릴스, 유튜브']].forEach(function (x) { var off = x[0] === 'mp4' && can === false; body.appendChild(h('button.kind' + (kind === x[0] ? '.on' : ''), {type: 'button', 'data-kind': x[0], disabled: off, onclick: function () { kind = x[0]; AB.keep.set('filmAs', kind); draw(); }}, [h('b', {text: x[1]}), h('span', {text: T(off ? '이 브라우저에서는 영상을 만들 수 없습니다.' : x[2])})])); });
      body.appendChild(h('h4', {text: T('크기')})); body.appendChild(AB.seg(sizes(kind).map(function (l) { return [l, size(a, l).join('×')]; }), longs[kind], function (v) { longs[kind] = v; })); if (kind === 'mp4') { body.appendChild(h('h4', {text: T('길이')})); body.appendChild(AB.seg(turns.map(function (r) { return [r, Math.round(r * length * 10) / 10 + T('초')]; }), rounds, function (v) { rounds = v; })); } else body.appendChild(AB.toggle(T('종이 없이 투명하게'), clear, function (v) { clear = v; }, T('메신저에 붙이기 좋습니다.')));
    }
    if (typeof VideoEncoder === 'undefined') { can = false; kind = 'gif'; } else AB.film.may(a, longs.mp4).then(function (y) { can = y; if (!y) { kind = 'gif'; if (body.isConnected) draw(); } });
    draw(); return AB.dialog(T('움직이는 그림 저장'), [body], [{text: T('취소'), value: function () { return null; }}, {text: T('만들기'), main: true, value: function () { return true; }}]).then(function (y) { if (y) return work(); if (was && k.lively()) k.perform(); });
    function work() {
      var bar = h('i'), pct = h('span', {text: '0%'}), gone = false, box = h('div.making-film', [h('div.meter', [bar]), h('p', [h('span', {text: T('이 창을 닫지 말고 잠깐 기다려 주세요.')}), pct])]), p = AB.dialog(T('만드는 중'), [box], [{text: T('그만두기'), value: function () { return null; }}]), close = AB.dialog.close; p.then(function () { gone = true; });
      return AB.film.make(k, {kind: kind, long: longs[kind], rounds: rounds, clear: clear, gone: function () { return gone || k.closed; }, step: function (v) { bar.style.width = v * 100 + '%'; pct.textContent = Math.round(v * 100) + '%'; }}).then(function (b) { if (gone || !b) return; close(null); return ready(b); }, function (e) { console.error(e); if (!gone) close(null); AB.toast(T('파일을 만들지 못했습니다.') + ' ' + T('더 작은 크기로 다시 해 보세요.')); });
    }
    // 다 된 것을 보여 주고, 저장은 이 창의 단추를 눌러서 한다(휴대폰은 누른 바로 그때만 나눌 수 있다)
    function ready(b) {
      var u = URL.createObjectURL(b), n = d.file(kind), see = kind === 'gif' ? h('img', {src: u, alt: ''}) : h('video', {src: u, autoplay: true, loop: true, muted: true, playsinline: true, controls: true}), f = new File([b], n, {type: b.type}), share = !!(AB.room.touch && navigator.canShare && navigator.canShare({files: [f]})), mb = b.size / 1048576, foot = [{text: T('닫기'), value: function () { return null; }}]; if (kind === 'mp4') see.muted = true;
      if (share) foot.push({text: T('다른 앱으로'), value: function () { navigator.share({files: [f]}).catch(function () { /* 그만둠 */ }); return null; }}); foot.push({text: T('저장하기'), main: true, value: function () { AB.save(b, n); AB.toast(T('저장했습니다.') + ' ' + n); return null; }}); AB.film.last = b;
      return AB.dialog(T('다 됐습니다'), [h('div.result' + (clear && kind === 'gif' ? '.check' : ''), [see]), h('p', {text: n + ' · ' + (mb < 0.1 ? Math.round(b.size / 1024) + 'KB' : mb.toFixed(1) + 'MB')})], foot).then(function () { setTimeout(function () { URL.revokeObjectURL(u); }, 60000); });
    }
  };
})();
