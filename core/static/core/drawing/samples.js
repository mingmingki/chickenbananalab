/* ABCHICKEND DRAWING 웹판 - 예시 그림: 누르면 내 그림에 사본이 생기고, 레이어까지 그대로 고칠 수 있다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, h = AB.h, T = AB.T, busy = null;
  // size: 받는 크기(바이트). say: 영어 화면에서 바꿔 쓰는 말풍선과 효과음
  AB.samples = [
    {id: 'toon', file: 'toon.abtoon', size: 3425284, ko: '웹툰 한 화', note: '칸, 배경, 캐릭터, 말풍선이 따로 나뉘어 있습니다.', name: 'Under the cherry trees', say: {'4월, 학교 가는 길': 'April morning', '살랑살랑': 'SWISH', '벌써 봄이네!': 'It\'s spring!', '반짝': 'SPARKLE', '야옹~': 'MEOW~', '어?\n고양이다!': 'Oh!\nA cat!', '두근두근': 'BA-DUMP', '같이 갈래?': 'Come along?', '냐아!': 'Mew!'}},
    {id: 'four', file: 'four.abdraw', size: 2116219, ko: '네 칸 만화', note: '대사를 바꾸면 내 만화가 됩니다.', name: 'Who ate my bread?', say: {'어? 내 빵!': 'My bread!', '혹시 네가\n먹었어?': 'Did you\neat it?', '뜨끔': 'GULP', '거기 서!': 'Stop!', '후다닥': 'DASH'}},
    {id: 'move', file: 'move.abdraw', size: 931121, ko: '움직이는 그림', note: '인물이 움직이고 꽃잎이 날립니다. 영상으로 저장해 보세요.', name: 'In front of the school', plays: true},
    {id: 'reel', file: 'reel.abdraw', size: 2152447, ko: '한 장씩 그린 애니메이션', note: '열두 장을 넘겨 머리카락이 바람에 날립니다.', name: 'A windy day', plays: true},
    {id: 'stand', file: 'stand.abdraw', size: 961634, ko: '배경 속 자세 인형', note: '인형 레이어를 눌러 자세를 바꿔 보세요.', name: 'Meet me at the cafe'},
    {id: 'paint', file: 'paint.abdraw', size: 580272, ko: '브러시로 그린 풍경', note: '레이어를 하나씩 숨겨 보면 그린 순서가 보입니다.', name: 'Mountains at sunset'}
  ];
  function url(name) { return AB.sampleFiles.files.replace('*', name); }
  // 받으면서 얼마나 받았는지 알린다
  function get(s, step) {
    return fetch(url(s.file)).then(function (r) {
      if (!r.ok) throw new Error('sample ' + r.status); if (!r.body || !r.body.getReader) return r.arrayBuffer(); var hand = r.body.getReader(), parts = [], n = 0;
      function more() { return hand.read().then(function (x) { if (x.done) { var all = new Uint8Array(n), at = 0; parts.forEach(function (p) { all.set(p, at); at += p.length; }); return all.buffer; } parts.push(x.value); n += x.value.length; step(Math.min(1, n / s.size)); return more(); }); } return more();
    });
  }
  // 레이어 이름: 장소 이름은 장소 목록에서, 나머지는 낱말 목록에서
  function word(t) { var line = / 선$/.test(t), b = line ? t.slice(0, -2) : t, p = AB.places.find(function (p) { return p.ko === b; }); b = p ? AB.placeName(p) : T(b); b = b.replace(/^레이어(?= \d+$)/, T('레이어')); return line ? b + ' ' + T('선') : t === '선' && AB.lang === 'en' ? 'Lines' : b; }
  function english(ids, s) {
    return ids.reduce(function (p, id) { return p.then(function () { return AB.openArt(id); }).then(function (e) {
      var a = e.art; if (s.file.slice(-6) !== 'abtoon') a.name = s.name; a.sheets.forEach(function (x) { x.name = word(x.name); if (!x.form || x.form.kind !== 'comic') return; x.form.list.forEach(function (i) { var t = i.words || i.form.say, to = t && s.say && s.say[t.text]; if (!to) return; var w = AB.thingBox(i, e.unit)[0], now; t.text = to; if (i.form) { AB.fitSay(i.form, e.unit); return; } now = AB.thingBox(i, e.unit)[0]; if (now > w * 1.1) t.size *= w * 1.1 / now; }); e.redraw(x); }); (a.acts || []).forEach(function (x) { if (x.name) x.name = word(x.name); }); (a.folders || []).forEach(function (x) { if (x.name) x.name = word(x.name); });
      e.unsaved = true; return e.save().then(function () { e.close(); }, function (x) { e.close(); throw x; });
    }); }, Promise.resolve());
  }
  function had(s) { var id = (AB.keep.get('samples', {}) || {})[s.id]; if (!id) return Promise.resolve(null); return s.id === 'toon' ? AB.toons.get(id) : AB.store.art(id); }
  function show(s, x) { if (s.id === 'toon') return AB.toonPage(x.id); AB.nav.open(x); if (s.plays) AB.playSoon(); }
  // fresh: 처음 모습으로 새로 받는다. 아니면 전에 열었던 사본을 연다.
  AB.openSample = function (s, step, fresh) {
    if (busy) return busy; AB.store.ask(); busy = (fresh ? Promise.resolve(null) : had(s).catch(function () { return null; })).then(function (x) {
      if (x) return x; return get(s, step || function () { /* 보여 줄 곳이 없다 */ }).then(function (b) { return s.id === 'toon' ? AB.unpackToon(b) : AB.unpackFile(b); }).then(function (x) {
        var toon = s.id === 'toon'; return (AB.lang === 'en' ? english(toon ? x.pieces.map(function (p) { return p.id; }) : [x.id], s) : Promise.resolve()).then(function () { return toon && AB.lang === 'en' ? AB.toons.change(x.id, function (t) { t.name = s.name; }) : null; }).then(function () { var l = Object.assign({}, AB.keep.get('samples', {})); l[s.id] = x.id; AB.keep.set('samples', l); return toon ? AB.toons.get(x.id) : AB.store.art(x.id); });
      });
    }).then(function (x) { busy = null; return show(s, x); }, function (e) { busy = null; console.error(e); AB.toast(T('예시를 불러오지 못했습니다. 인터넷 연결을 확인해 주세요.')); throw e; }); return busy;
  };
  // 움직이는 그림은 열자마자 움직인다
  AB.playSoon = function () { var n = 0, t = setInterval(function () { var d = AB.now(); if (++n > 60 || !d) { clearInterval(t); return; } if (d.el.querySelector('.wait')) return; clearInterval(t); if (d.easel.lively()) d.easel.perform(); }, 150); };

  // ---------------------------------------------------------------- 첫 화면의 예시 줄
  AB.sampleShelf = function () {
    var box = h('section.samples'), off = AB.keep.get('samplesOff', false);
    function draw() {
      box.textContent = ''; box.appendChild(h('div.samplehead', [h('h2', {text: T('예시로 시작하기')}), h('button.link', {type: 'button', 'aria-expanded': off ? 'false' : 'true', text: off ? T('보이기') : T('숨기기'), onclick: function () { off = !off; AB.keep.set('samplesOff', off); draw(); }})])); if (off) return;
      box.appendChild(h('div.samplerow', AB.samples.map(function (s) {
        var bar = h('i.meterline'), card = h('button.sample', {type: 'button', 'data-sample': s.id, onclick: function () { if (busy) return; card.classList.add('busy'); AB.openSample(s, function (v) { bar.style.width = v * 100 + '%'; }).catch(function () { card.classList.remove('busy'); bar.style.width = 0; }); }}, [h('span.pic', [h('img', {src: AB.sampleFiles.pictures.replace('*', s.id), alt: '', loading: 'lazy', width: '400', height: '300'}), s.plays ? AB.icon('play', 30) : null, bar]), h('b', {text: T(s.ko)}), h('small', {text: T(s.note)})]); return card;
      })));
    }
    draw(); return box;
  };
})();
