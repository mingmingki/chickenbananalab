/* ABCHICKEND DRAWING 웹판 - 그림을 이 브라우저 안(IndexedDB)에 저장한다. 서버로는 아무것도 보내지 않는다.
   레이어를 512점 네모 조각으로 나눠, 바뀐 조각만 다시 쓴다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, SIDE = AB.tileSide = 512, base = null;
  function open() { return base || (base = new Promise(function (yes, no) { var q = indexedDB.open('abchickend-drawing', 1); q.onupgradeneeded = function () { var d = q.result; d.createObjectStore('arts', {keyPath: 'id'}); d.createObjectStore('tiles'); d.createObjectStore('things'); }; q.onsuccess = function () { q.result.onversionchange = function () { q.result.close(); base = null; }; yes(q.result); }; q.onerror = function () { base = null; no(q.error); }; })); }
  function work(names, mode, f) { return open().then(function (d) { return new Promise(function (yes, no) { var t = d.transaction(names, mode), r; t.oncomplete = function () { yes(r && r.result !== undefined ? r.result : r && r.value); }; t.onerror = t.onabort = function () { no(t.error || new Error('저장 공간')); }; r = f(t); }); }); }
  function key(art, sheet, x, y) { return art + '/' + sheet + '/' + x + '_' + y; }
  AB.store = {
    list: function () { return work(['arts'], 'readonly', function (t) { return t.objectStore('arts').getAll(); }).then(function (l) { return (l || []).sort(function (a, b) { return b.changed - a.changed; }); }); },
    art: function (id) { return work(['arts'], 'readonly', function (t) { return t.objectStore('arts').get(id); }); },
    // tiles: [{sheet, x, y, d(눌러 담은 것 또는 null)}], gone: 지워진 레이어
    save: function (art, tiles, gone) { return work(['arts', 'tiles'], 'readwrite', function (t) { var s = t.objectStore('tiles'); (gone || []).forEach(function (g) { s.delete(IDBKeyRange.bound(art.id + '/' + g + '/', art.id + '/' + g + '/￿')); }); tiles.forEach(function (x) { var k = key(art.id, x.sheet, x.x, x.y); if (x.d) s.put(x.d, k); else s.delete(k); }); t.objectStore('arts').put(art); return {value: true}; }); },
    tiles: function (art, sheet) { var r = IDBKeyRange.bound(art + '/' + sheet + '/', art + '/' + sheet + '/￿'), o = {}; return work(['tiles'], 'readonly', function (t) { var s = t.objectStore('tiles'); s.getAllKeys(r).onsuccess = function (e) { o.k = e.target.result; }; s.getAll(r).onsuccess = function (e) { o.v = e.target.result; }; return {value: o}; }).then(function () { return o.k.map(function (k, i) { var p = k.split('/')[2].split('_'); return {x: +p[0], y: +p[1], d: o.v[i]}; }); }); },
    remove: function (id) { return work(['arts', 'tiles', 'things'], 'readwrite', function (t) { t.objectStore('arts').delete(id); t.objectStore('things').delete('look/' + id); t.objectStore('tiles').delete(IDBKeyRange.bound(id + '/', id + '/￿')); return {value: true}; }); },
    copy: function (id, to) { return AB.store.art(id).then(function (a) { a = JSON.parse(JSON.stringify(Object.assign({}, a, {thumb: null}))); return work(['arts', 'tiles'], 'readwrite', function (t) { var s = t.objectStore('tiles'), A = t.objectStore('arts'); A.get(id).onsuccess = function (e) { var n = Object.assign({}, e.target.result, {id: to, name: (e.target.result.name || '') + ' ' + AB.T('사본'), changed: Date.now(), created: Date.now()}); A.put(n); }; s.openCursor(IDBKeyRange.bound(id + '/', id + '/￿')).onsuccess = function (e) { var c = e.target.result; if (!c) return; s.put(c.value, to + c.key.slice(id.length)); c.continue(); }; return {value: a}; }); }); },
    get: function (k) { return work(['things'], 'readonly', function (t) { return t.objectStore('things').get(k); }); }, set: function (k, v) { return work(['things'], 'readwrite', function (t) { t.objectStore('things').put(v, k); return {value: true}; }); }, drop: function (k) { return work(['things'], 'readwrite', function (t) { t.objectStore('things').delete(k); return {value: true}; }); }, all: function (k) { return work(['things'], 'readonly', function (t) { return t.objectStore('things').getAll(IDBKeyRange.bound(k + '/', k + '/\uffff')); }).then(function (l) { return l || []; }); },
    ask: function () { try { if (navigator.storage && navigator.storage.persist) navigator.storage.persist(); } catch (e) { /* 물어볼 수 없으면 그대로 */ } }
  };

  // ---------------------------------------------------------------- 작업 파일(.abdraw): 다른 컴퓨터로 옮기거나 보관할 때
  // 'ABDRAW1\n' + 설명 길이(4) + 설명(JSON) + 조각들
  AB.packFile = function (art) { return Promise.all(art.sheets.map(function (s) { return AB.store.tiles(art.id, s.id); })).then(function (all) { var parts = [], list = []; all.forEach(function (l, i) { l.forEach(function (t) { list.push([i, t.x, t.y, t.d.byteLength]); parts.push(t.d); }); }); var a = Object.assign({}, art); delete a.thumb; var j = new TextEncoder().encode(JSON.stringify({art: a, tiles: list})), n = new Uint8Array(4); new DataView(n.buffer).setUint32(0, j.length); return new Blob(['ABDRAW1\n', n, j].concat(parts), {type: 'application/octet-stream'}); }); };
  AB.unpackFile = function (buffer) {
    var b = new Uint8Array(buffer), head = ''; for (var i = 0; i < 8; i++) head += String.fromCharCode(b[i]); if (head !== 'ABDRAW1\n') return Promise.reject(new Error('DRAWING 작업 파일이 아닙니다.')); var n = new DataView(buffer).getUint32(8), j = JSON.parse(new TextDecoder().decode(b.subarray(12, 12 + n))), at = 12 + n, art = j.art, names = {}, tiles = [];
    if (!art || !Array.isArray(art.sheets) || !(art.width >= 16 && art.width <= 8192 && art.height >= 16 && art.height <= 8192)) return Promise.reject(new Error('작업 파일이 온전하지 않습니다.'));
    art = AB.tidyArt(art); art.id = AB.uid(); art.sheets.forEach(function (s) { var o = s.id; s.id = AB.uid(); names[o] = s.id; }); (j.tiles || []).forEach(function (t) { var s = art.sheets[t[0]], z = buffer.slice(at, at + t[3]); at += t[3]; if (s) tiles.push({sheet: s.id, x: t[1] | 0, y: t[2] | 0, d: z}); }); art.changed = Date.now(); return AB.store.save(art, tiles).then(function () { return art; });
  };
  AB.uid = function () { return Date.now().toString(36) + Math.random().toString(36).slice(2, 10); };
})();
