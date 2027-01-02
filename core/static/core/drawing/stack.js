/* ABCHICKEND DRAWING 웹판 - 레이어 폴더와 마스크. 책상(Easel)에 붙는 일들이고 화면(DOM)은 모른다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, M = AB.M, E = AB.Easel.prototype;
  function copy(o) { return JSON.parse(JSON.stringify(o)); }

  Object.defineProperties(E, {
    // 지금 고른 폴더. 레이어를 골랐으면 null
    folder: {get: function () { return this.group ? AB.folderOf(this.art, this.group) : null; }},
    // 지금 고른 것(레이어나 폴더)과 그 마스크, 그리고 붓이 닿는 그림
    picked: {get: function () { return this.folder || this.sheet; }},
    veil: {get: function () { return this.picked.veil || null; }},
    target: {get: function () { return this.onVeil && this.veil || this.layer; }}
  });

  Object.assign(E, {
    // ---------------------------------------------------------------- 폴더
    inFolder: function (id) { var by = {}; (this.art.folders || []).forEach(function (f) { by[f.id] = f; }); return this.art.sheets.filter(function (s) { for (var f = by[s.folder], n = 0; f && n++ < 12; f = by[f.folder]) if (f.id === id) return true; return false; }); },
    // 폴더 안의 것만 그대로 쌓은 그림. 폴더 자신의 불투명도와 마스크는 들어가지 않는다.
    insideOf: function (f) { var a = this.art; function free(s) { s = Object.assign({}, s); if (s.folder === f.id) delete s.folder; return s; } return this.merged(this.inFolder(f.id).map(free), (a.folders || []).filter(function (o) { return AB.within(a, o, f.id); }).map(free)); },
    pickFolder: function (id, veil) { var f = AB.folderOf(this.art, id), l = this.inFolder(id); if (!f || !l.length || (this.group === id && this.onVeil === !!veil)) return; this.settle(true); if (this.cast) this.closeAct(); this.layer = l[l.length - 1].id; this.group = id; this.onVeil = !!veil && !!f.veil; this.tell('layers'); },
    changeFolder: function (id, f, first) { if (first !== false) this.push(this.step()); f(AB.folderOf(this.art, id)); this.engine.touch(this.engine.box()); this.later(); this.tell('layers'); this.see(); },
    // 접고 펴는 것은 되돌리기에 넣지 않는다
    foldUp: function (id) { var f = AB.folderOf(this.art, id); if (!f) return; f.open = !f.open; if (!f.open && !this.group && AB.within(this.art, this.sheet, id)) this.pickFolder(id); this.later(); this.tell('layers'); },
    folderName: function () { var n = 1, l = this.art.folders || [], w = AB.T('폴더') + ' '; while (l.some(function (f) { return f.name === w + n; })) n++; return w + n; },
    // 고른 것을 새 폴더로 묶는다. 아래에 맞춘 레이어들은 맞춘 레이어와 떨어지지 않게 함께 묶는다.
    makeFolder: function () {
      var o = this.picked, up = o.folder || null; if (AB.foldersAround(this.art, up).length >= 5) { this.say(AB.T('폴더는 다섯 겹까지 넣을 수 있습니다.')); return; } var f = AB.newFolder(this.folderName()), l = [o];
      (function find(list) { var i = list.findIndex(function (n) { return (n.sheet || n.folder).id === o.id; }), a = i, z = i + 1; if (i < 0) { list.forEach(function (n) { if (n.kids) find(n.kids); }); return; } while (a > 0 && (list[a].sheet || list[a].folder).clip) a--; while (z < list.length && (list[z].sheet || list[z].folder).clip) z++; l = list.slice(a, z).map(function (n) { return (n.sheet || n.folder).id; }); })(AB.layerTree(this.art.sheets, this.art.folders));
      if (up) f.folder = up; this.restack(function (a) { a.sheets.concat(a.folders || []).forEach(function (s) { if (l.indexOf(s.id) >= 0) s.folder = f.id; }); a.folders = (a.folders || []).concat([f]); }); this.pickFolder(f.id); return this.folder;
    },
    // 레이어나 폴더를 다른 자리로. under: 바로 아래에 올 것의 이름(없으면 맨 아래), into: 들어갈 폴더
    carryTo: function (id, into, under) {
      var a = this.art, shots = this.reel ? this.frames() : [], shot = function (id) { return shots.some(function (f) { return f.id === id; }); }; if (shots.length) { if (shot(id)) id = this.reel.id; if (into === this.reel.id) into = shots[Math.max(0, this.nowFrame())].id; if (under && shot(under)) under = this.reel.id; if (id === this.reel.id) into = null; } var folder = AB.folderOf(a, id), mine = folder ? this.inFolder(id) : [a.sheets[this.index(id)]], o = folder || mine[0], was = a.sheets.map(function (s) { return s.id; }).join(), from = o && o.folder || null; into = into || null; if (!o || (folder && into && (into === id || AB.within(a, {folder: into}, id)))) return false;
      var deep = folder ? (a.folders || []).reduce(function (n, f) { return AB.within(a, f, id) ? Math.max(n, AB.foldersAround(a, f.id).length - AB.foldersAround(a, id).length) : n; }, 0) + 1 : 0; if (into && AB.foldersAround(a, into).length + deep > 5) { this.say(AB.T('폴더는 다섯 겹까지 넣을 수 있습니다.')); return false; }
      var rest = a.sheets.filter(function (s) { return mine.indexOf(s) < 0; }), at = 0; if (under) rest.forEach(function (s, i) { if (s.id === under || AB.within(a, s, under)) at = i + 1; }); rest.splice.apply(rest, [at, 0].concat(mine)); if (from === into && rest.map(function (s) { return s.id; }).join() === was) return false;
      this.restack(function (a) { a.sheets = rest; if (into) o.folder = into; else delete o.folder; }); return true;
    },
    // 이 폴더의 맨 위로, 또는 폴더 밖 바로 위로
    putInto: function (what, id) { var l = this.inFolder(id), t = l[l.length - 1]; if (t && t.id !== what) this.carryTo(what, id, t.folder === id ? t.id : AB.foldersAround(this.art, t.folder).find(function (f) { return f.folder === id; }).id); }, putIn: function (id) { this.putInto(this.picked.id, id); },
    putOut: function () { var self = this, o = this.picked, f = AB.folderOf(this.art, o.folder); if (!f) return; if (this.reel && f.folder === this.reel.id) { this.leaveReel(); return; } var l = this.inFolder(f.id), alone = l.every(function (s) { return s === o || AB.within(self.art, s, o.id); }); if (alone) { this.pickFolder(f.id); this.unfold(); return; } this.carryTo(o.id, f.folder, f.id); },
    // 폴더만 없앤다. 보이는 모습이 되도록 그대로 남게 불투명도와 마스크는 안의 레이어로 간다.
    unfold: function () {
      var f = this.folder, self = this, e = this.engine, old = []; if (!f) return; var v = f.veil && !f.veilOff && e.sheets.get(f.veil), l = this.inFolder(f.id); this.settle(true); if (v) l.forEach(function (s) { old.push(e.keep(s.id)); });
      this.restack(function (a) { if (v) l.forEach(function (s) { self.gear.paste(v, e.sheets.get(s.id), M.one(), 4); e.mark(s.id, e.box()); delete s.words; delete s.form; }); if (f.opacity < 1) l.forEach(function (s) { s.opacity *= f.opacity; }); if (!f.shown) l.forEach(function (s) { s.shown = false; }); a.sheets.concat(a.folders).forEach(function (s) { if (s.folder !== f.id) return; if (f.folder) s.folder = f.folder; else delete s.folder; }); }, old); if (v) this.tell('small');
    },
    mergeFolder: function () {
      var f = this.folder, self = this, e = this.engine; if (!f) return; this.settle(true); var x = this.insideOf(f), l = this.inFolder(f.id), n = AB.newSheet(f.name), v = f.veil && !f.veilOff && e.sheets.get(f.veil); if (v) this.gear.paste(v, x, M.one(), 4); n.opacity = f.opacity; n.blend = Math.max(0, f.blend); n.clip = f.clip; n.shown = f.shown; if (f.folder) n.folder = f.folder;
      this.restack(function (a) { e.make(n.id); self.gear.copy(x, e.sheets.get(n.id)); self.gear.drop(x); e.mark(n.id, e.box()); a.sheets.splice(a.sheets.indexOf(l[0]), l.length, n); self.layer = n.id; }); this.tell('small', n.id);
    },
    duplicateFolder: function () { var self = this, f = this.folder, names; if (!f || !this.room(this.partsIn(f).length + (f.veil ? 1 : 0))) return; this.restack(function (a) { names = self.twinFolder(a, f); AB.folderOf(a, names[f.id]).name = f.name + ' ' + AB.T('사본'); }); this.pickFolder(names[f.id]); this.tell('small'); },
    // 폴더 하나를 베껴 바로 위에 놓는다(레이어 줄을 바꾸는 중에 부른다). names[옛 이름]은 새 이름
    twinFolder: function (a, f) {
      var self = this, e = this.engine, l = this.inFolder(f.id), o = copy({sheets: l, folders: [f].concat((a.folders || []).filter(function (x) { return AB.within(a, x, f.id); }))}), old = AB.partsOf(o), names = AB.renameParts(o);
      old.forEach(function (id) { e.duplicate(id, names[id]); self.copyLines(id, names[id]); }); o.sheets.forEach(function (s) { delete s.place; if (s.form && s.form.list) s.form.list.forEach(function (x) { x.id = AB.uid(); }); }); if (f.folder) o.folders[0].folder = f.folder; a.sheets.splice.apply(a.sheets, [a.sheets.indexOf(l[l.length - 1]) + 1, 0].concat(o.sheets)); a.folders = a.folders.concat(o.folders);
      (a.acts || []).slice().forEach(function (q) { if (!q.sheets.every(function (i) { return names[i]; })) return; q = copy(q); q.id = AB.uid(); q.sheets = q.sheets.map(function (i) { return names[i]; }); a.acts.push(q); }); return names;
    },
    // 장 안의 것을 애니메이션 밖(모든 장의 뒤)으로 꺼낸다
    leaveReel: function () { var o = this.picked, r = this.reel, own = this.frameOf(), l = this.art.sheets, at; if (!r || !own) return; if (this.inFolder(own.id).every(function (s) { return s === o || AB.within(this.art, s, o.id); }, this)) { this.say(AB.T('이 장에 하나뿐인 그림입니다. 새 레이어를 만든 뒤에 꺼내 주세요.')); return; } at = l.findIndex(function (s) { return AB.within(this.art, s, r.id); }, this); this.carryTo(o.id, r.folder || null, at > 0 ? l[at - 1].id : null); this.say(AB.T('모든 장의 뒤에 보이는 배경이 되었습니다.')); },
    // 폴더에 든 그림을 모두 같은 행렬로 옮긴다. 옛 점들을 돌려준다.
    carryAll: function (id, m) {
      var e = this.engine, g = this.gear, old = [], a = this.art; function lay(id, p) { if (!p) return; old.push(e.keep(id)); e.lay(p, e.sheets.get(id), m); g.drop(p.pic); if (p.rest) g.drop(p.rest); e.mark(id, e.box()); }
      var l = this.inFolder(id); l.forEach(function (s) { lay(s.id, e.lift(s.id)); }); if (!e.mask) l.concat((a.folders || []).filter(function (f) { return f.id === id || AB.within(a, f, id); })).forEach(function (s) { if (s.veil) lay(s.veil, e.veilPart(s.veil)); }); return old;
    },

    // ---------------------------------------------------------------- 마스크: 지우개는 가리고 붓은 되살린다. 그림은 그대로 남는다.
    makeVeil: function () {
      var o, e = this.engine, id = AB.uid(), part = !!e.mask; if (this.veil) { this.pickVeil(true); return; } if (!this.room()) return; this.settle(true); o = this.picked; var s = this.step(); e.make(id); if (part) { this.gear.run('unveil', e.sheets.get(id), null, {t: e.mask, flags: 1}); e.setMask(null); } e.mark(id, e.box()); o.veil = id; delete o.veilOff; this.onVeil = true; this.push(s);
      if (part) this.tell('mask'); else if (this.tool === 'brush' || this.tool === 'move') this.use('eraser'); this.tell('layers'); this.tell('small', id); this.tell('tool'); this.see(); this.say(AB.T(part ? '고른 곳만 남겼습니다. 지우개로 더 가리고 붓으로 되살립니다.' : '지우개로 문지르면 가려지고, 붓으로 칠하면 다시 보입니다.'));
    },
    pickVeil: function (on) { on = !!on && !!this.veil; if (on === this.onVeil) return; this.settle(true); this.onVeil = on; this.tell('layers'); },
    turnVeil: function () { var o = this.picked; if (!o.veil) return; this.push(this.step()); if (o.veilOff) delete o.veilOff; else o.veilOff = true; this.engine.touch(this.engine.box()); this.later(); this.tell('layers'); this.see(); },
    flipVeil: function () { var e = this.engine, id = this.veil; if (!id) return; this.settle(true); var p = e.keep(id), t = e.scratch(); this.gear.copy(e.sheets.get(id), t); this.gear.run('unveil', e.sheets.get(id), null, {t: t, flags: 0}); e.mark(id, e.box()); this.push(this.step([p])); this.tell('small', id); this.see(); },
    dropVeil: function () { var o = this.picked; if (!o.veil) return; this.restack(function () { delete o.veil; delete o.veilOff; }); },
    // 가린 곳을 그림에서 정말로 지우고 마스크를 없앤다
    pressVeil: function () { var o = this.picked, e = this.engine, g = this.gear, v = e.sheets.get(o.veil), l; if (!v) return; this.settle(true); if (o.veilOff) { this.dropVeil(); return; } l = this.folder ? this.inFolder(o.id) : [o]; this.restack(function () { l.forEach(function (s) { g.paste(v, e.sheets.get(s.id), M.one(), 4); e.mark(s.id, e.box()); delete s.words; delete s.form; if (s.place || s.doll) s.over = true; }); delete o.veil; delete o.veilOff; }, l.map(function (s) { return e.keep(s.id); })); this.tell('small'); },
    // 마스크가 남긴 곳만 고르기
    selectVeil: function () { var e = this.engine, x = e.sheets.get(this.veil); if (!x) return; var d = e.gear.read(x, e.box()), m = new Uint8Array(e.w * e.h); for (var i = 0, k = 3; i < m.length; i++, k += 4) m[i] = 255 - d[k]; e.setMask(m); this.tell('mask'); this.see(); },
    // 되돌리기 없이 그 자리에서 녹인다(부르는 쪽이 옛 점들을 이미 담았다)
    sink: function (s) { var e = this.engine, v = e.sheets.get(s.veil); if (v && !s.veilOff) this.gear.paste(v, e.sheets.get(s.id), M.one(), 4); e.remove(s.veil); e.changed.delete(s.veil); this.gone.push(s.veil); delete s.veil; delete s.veilOff; if (this.onVeil && !this.veil) this.onVeil = false; }
  });
})();
