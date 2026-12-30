/* ABCHICKEND DRAWING 웹판 - 나중에 고칠 수 있는 도형과 글자. 숫자로 적어 두었다가 그때그때 새로 그린다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {};
  AB.forms = {
    box: {ko: '네모', size: [700, 700]}, soft: {ko: '둥근 네모', size: [860, 560], depth: 0.35}, oval: {ko: '원', size: [700, 700]}, triangle: {ko: '세모', size: [700, 640]}, corners: {ko: '다각형', size: [700, 700], parts: [6, 5, 12]}, star: {ko: '별', size: [700, 700], parts: [5, 4, 40], depth: 0.55},
    heart: {ko: '하트', size: [700, 660]}, drop: {ko: '물방울', size: [480, 680]}, moon: {ko: '달', size: [640, 700], depth: 0.5}, cloud: {ko: '구름', size: [860, 560], parts: [9, 6, 16]}, arrow: {ko: '화살표', size: [760, 380], depth: 0.5}, arrows: {ko: '양쪽 화살표', size: [860, 380], depth: 0.5}, ribbon: {ko: '리본', size: [1100, 260]},
    talk: {ko: '말풍선', size: [900, 560], tail: true}, talkBox: {ko: '네모 말풍선', size: [900, 480], tail: true, depth: 0.45}, think: {ko: '생각 풍선', size: [900, 560], tail: true, parts: [10, 6, 16]}, shout: {ko: '외침 풍선', size: [900, 600], tail: true, parts: [14, 8, 30], depth: 0.35},
    frames: {ko: '만화 칸', size: [1920, 2600], parts: [3, 1, 8]}, focus: {ko: '집중선', size: [2048, 1700], parts: [120, 30, 300], depth: 0.5, lines: true}, speed: {ko: '속도선', size: [2048, 1700], parts: [50, 10, 160], depth: 0.5, lines: true}
  };
  AB.newForm = function (k) { var f = AB.forms[k]; return {kind: k, width: f.size[0], height: f.size[1], fill: 0xFFFFFF, line: 0x111827, edge: f.lines ? 14 : 12, dashed: false, parts: f.parts ? f.parts[0] : 5, across: 2, gap: 36, depth: f.depth === undefined ? 0.5 : f.depth, tail: 115, reach: 0.45, place: [1, 0, 0, 1, 0, 0]}; };
  function chance(i, k) { var v = Math.sin(i * 12.9898 + k * 78.233) * 43758.5453; return v - Math.floor(v); }

  // 모양 하나가 여러 조각이면(말풍선 + 꼬리) 조각마다 길 하나
  function paths(f, w, h, unit) {
    var x0 = -w / 2, y0 = -h / 2, x1 = w / 2, y1 = h / 2, short = Math.min(w, h), k = f.kind, p = new Path2D(), i, a;
    function poly(p, l) { l.forEach(function (q, i) { if (i) p.lineTo(q[0], q[1]); else p.moveTo(q[0], q[1]); }); p.closePath(); return p; }
    function spot(a, s) { s = s === undefined ? 1 : s; return [Math.cos(a) * w / 2 * s, Math.sin(a) * h / 2 * s]; }
    function ring(n, inner) { var m = inner === null ? n : n * 2, l = []; for (var i = 0; i < m; i++) l.push(spot(i / m * 2 * Math.PI - Math.PI / 2, inner === null || i % 2 === 0 ? 1 : inner)); return poly(p, l); }
    function round(c) { c = Math.min(Math.max(0.01, c), w / 2, h / 2); p.moveTo(x0 + c, y0); p.arcTo(x1, y0, x1, y1, c); p.arcTo(x1, y1, x0, y1, c); p.arcTo(x0, y1, x0, y0, c); p.arcTo(x0, y0, x1, y0, c); p.closePath(); return p; }
    function oval(cx, cy, rx, ry) { var q = new Path2D(); q.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2); q.closePath(); return q; }
    function cloud() { var n = Math.max(5, f.parts), o = [oval(0, 0, w * 0.4, h * 0.4)]; for (var i = 0; i < n; i++) { var a = i / n * 2 * Math.PI + 0.35, d = Math.min(short * 0.24, Math.PI * (w + h) * 0.42 / n * 0.62) * (i % 2 ? 0.84 : 1); o.push(oval(Math.cos(a) * (w / 2 - d), Math.sin(a) * (h / 2 - d), d, d)); } return o; }
    function pointer(w, h) { var a = f.tail * Math.PI / 180, x = Math.cos(a), y = Math.sin(a), short = Math.min(w, h), rim = 1 / Math.max(1e-6, Math.hypot(x / (w / 2), y / (h / 2))), far = rim + short * (0.12 + f.reach), b = short * 0.13, root = rim * 0.55, q = new Path2D(); q.moveTo(x * root - y * b, y * root + x * b); q.quadraticCurveTo(x * rim * 1.02 - y * b * 0.5, y * rim * 1.02 + x * b * 0.5, x * far, y * far); q.quadraticCurveTo(x * rim * 1.02 + y * b * 1.1, y * rim * 1.02 - x * b * 1.1, x * root + y * b, y * root - x * b); q.closePath(); return q; }
    switch (k) {
      case 'box': p.rect(x0, y0, w, h); return [p]; case 'soft': return [round(short / 2 * f.depth)]; case 'oval': return [oval(0, 0, w / 2, h / 2)]; case 'triangle': return [poly(p, [[0, y0], [x1, y1], [x0, y1]])]; case 'corners': return [ring(Math.max(3, f.parts), null)]; case 'star': return [ring(Math.max(3, f.parts), 1 - f.depth * 0.92)];
      case 'heart': p.moveTo(0, 0.5 * h); p.bezierCurveTo(-0.14 * w, 0.32 * h, -0.5 * w, 0.12 * h, -0.5 * w, -0.2 * h); p.bezierCurveTo(-0.5 * w, -0.6 * h, -0.1 * w, -0.6 * h, 0, -0.29 * h); p.bezierCurveTo(0.1 * w, -0.6 * h, 0.5 * w, -0.6 * h, 0.5 * w, -0.2 * h); p.bezierCurveTo(0.5 * w, 0.12 * h, 0.14 * w, 0.32 * h, 0, 0.5 * h); p.closePath(); return [p];
      case 'drop': p.moveTo(0, -0.5 * h); p.bezierCurveTo(0.1 * w, -0.28 * h, 0.5 * w, -0.1 * h, 0.5 * w, 0.16 * h); p.bezierCurveTo(0.5 * w, 0.36 * h, 0.28 * w, 0.5 * h, 0, 0.5 * h); p.bezierCurveTo(-0.28 * w, 0.5 * h, -0.5 * w, 0.36 * h, -0.5 * w, 0.16 * h); p.bezierCurveTo(-0.5 * w, -0.1 * h, -0.1 * w, -0.28 * h, 0, -0.5 * h); p.closePath(); return [p];
      case 'moon': var out = 0.15 + 0.45 * (1 - f.depth), l1 = [], l2 = []; for (i = 0; i <= 180; i++) { a = i / 180 * 2 * Math.PI; var q = spot(a), u = (q[0] - w * out) / (w / 2), v = (q[1] + h * 0.06) / (h / 2); if (u * u + v * v >= 1) l1.push([a, q]); var z = [q[0] + w * out, q[1] - h * 0.06]; if (Math.pow(z[0] / (w / 2), 2) + Math.pow(z[1] / (h / 2), 2) <= 1) l2.push([a, z]); }
        var cut = 0; for (i = 1; i < l1.length; i++) if (l1[i][0] - l1[i - 1][0] > 0.2) cut = i; l1 = l1.slice(cut).concat(l1.slice(0, cut)); cut = 0; for (i = 1; i < l2.length; i++) if (l2[i][0] - l2[i - 1][0] > 0.2) cut = i; l2 = l2.slice(cut).concat(l2.slice(0, cut)); return [poly(p, l1.concat(l2.reverse()).map(function (e) { return e[1]; }))];
      case 'cloud': return cloud();
      case 'arrow': case 'arrows': var both = k === 'arrows', head = Math.min(w * (both ? 0.42 : 0.7), h * 0.75), t = h * (0.12 + 0.76 * f.depth) / 2, A = x1 - head, B = x0 + head; return [poly(p, both ? [[x0, 0], [B, y0], [B, -t], [A, -t], [A, y0], [x1, 0], [A, y1], [A, t], [B, t], [B, y1]] : [[x0, -t], [A, -t], [A, y0], [x1, 0], [A, y1], [A, t], [x0, t]])];
      case 'ribbon': var e = w * 0.16, d = h * 0.24, n = w * 0.07, o = [-1, 1].map(function (s) { return poly(new Path2D(), [[s * (w / 2 - e), y0 + d], [s * w / 2, y0 + d], [s * (w / 2 - n), d / 2], [s * w / 2, y1], [s * (w / 2 - e * 1.5), y1], [s * (w / 2 - e * 1.5), y1 - d], [s * (w / 2 - e), y1 - d]]); }); p.rect(x0 + e, y0, w - e * 2, h - d); o.push(p); o.apart = true; return o;
      case 'talk': return [oval(0, 0, w / 2, h / 2), pointer(w, h)]; case 'talkBox': return [round(short / 2 * f.depth), pointer(w, h)];
      case 'think': var ang = f.tail * Math.PI / 180, r = cloud(); r.loose = [[0.3, 0.12], [0.68, 0.075], [1, 0.045]].map(function (u) { var far = f.reach * short * u[0] + short * 0.09, c = spot(ang); return oval(c[0] + Math.cos(ang) * far, c[1] + Math.sin(ang) * far, short * u[1], short * u[1]); }); return r;
      case 'shout': var m = Math.max(6, f.parts), l = []; for (i = 0; i < m * 2; i++) { var odd = i % 2 === 1, wild = 1 + 0.14 * Math.sin(i * 2.7); l.push(spot(i / m * Math.PI - Math.PI / 2, odd ? (1 - f.depth * 0.7) * (1 + 0.05 * Math.cos(i * 1.9)) : Math.min(1, wild))); } return [poly(p, l), pointer(w * 0.8, h * 0.8)];
      case 'frames': AB.framesOf(f, w, h, unit).forEach(function (r) { p.rect(r[0], r[1], r[2], r[3]); }); return [p];
      case 'focus': var N = Math.max(8, f.parts), hole = 0.12 + 0.76 * f.depth; for (i = 0; i < N; i++) { a = (i + 0.8 * chance(i, 1)) / N * 2 * Math.PI; var O = rim(a), D = Math.min(0.2, f.edge * unit * (0.5 + 1.4 * chance(i, 2)) / Math.max(1, Math.hypot(O[0], O[1]))); poly(p, [rim(a - D), spot(a, Math.min(0.97, hole * (0.86 + 0.4 * chance(i, 3)))), rim(a + D)]); } return [p];
      default: var K = Math.max(4, f.parts); for (i = 0; i < K; i++) { var Y = y0 + (i + chance(i, 4)) / K * h, T = f.edge * unit * (0.3 + 1.3 * chance(i, 5)) / 2, X = x0 + w * (1 - (1 - f.depth) * chance(i, 6)); poly(p, [[x0, Math.max(y0, Y - T)], [X, Y], [x0, Math.min(y1, Y + T)]]); } return [p];
    }
    function rim(a) { var x = Math.cos(a), y = Math.sin(a), k = 1 / Math.max(Math.abs(x) / (w / 2), Math.abs(y) / (h / 2)); return [x * k, y * k]; }
  }
  // 만화 칸. 한 줄 걸러 나누는 자리를 조금 바꿔 쪽이 살아 보이게 한다.
  AB.framesOf = function (f, w, h, unit) { var g = f.gap * unit, rows = Math.max(1, f.parts), n = Math.max(1, f.across), high = (h - g * (rows + 1)) / rows, wide = w - g * (n + 1), o = []; if (high <= 4 || wide <= 4) return [[-w / 2, -h / 2, w, h]]; for (var y = 0; y < rows; y++) { var x = -w / 2 + g; for (var i = 0; i < n; i++) { var part = n === 1 ? 1 : (1 + ((i + y) % 2 ? -0.24 : 0.24) * (n % 2 === 1 && i === n - 1 ? 0 : 1)) / n; o.push([x, -h / 2 + g + y * (high + g), wide * part, high]); x += wide * part + g; } } return o; };
  function css(c) { return '#' + ('000000' + c.toString(16)).slice(-6); }

  // 모양만 담은 캔버스. 모양의 가운데가 캔버스 가운데다.
  AB.drawForm = function (f, unit) {
    if (f.kind === 'cuts') return AB.drawCuts(f, Math.max(2, f.width * unit), Math.max(2, f.height * unit), unit); var w = Math.max(2, f.width * unit), h = Math.max(2, f.height * unit), lines = !!AB.forms[f.kind].lines, tail = AB.forms[f.kind].tail, l = paths(f, w, h, unit), all = l.concat(l.loose || []), t = f.line === null || lines ? 0 : f.edge * unit, far = tail ? Math.min(w, h) * (0.35 + f.reach) : 0, X = Math.ceil(w / 2 + far + t * 1.1 + 3), Y = Math.ceil(h / 2 + far + t * 1.1 + 3); if (f.kind === 'frames' || lines) { X = Math.ceil(w / 2); Y = Math.ceil(h / 2); }
    function sheet() { var c = document.createElement('canvas'); c.width = X * 2; c.height = Y * 2; var g = c.getContext('2d'); g.translate(X, Y); return g; }
    var o = sheet(); if (lines) { o.fillStyle = css(f.line !== null ? f.line : f.fill || 0); o.fill(l[0]); return o.canvas; }
    if (f.kind === 'frames') { if (f.fill !== null) { var q = new Path2D(); q.rect(-w / 2, -h / 2, w, h); q.addPath(l[0]); o.fillStyle = css(f.fill); o.fill(q, 'evenodd'); } if (t) { o.strokeStyle = css(f.line); o.lineWidth = Math.max(0.5, t); o.stroke(l[0]); } return o.canvas; }
    if (l.length === 1 && !l.loose || l.apart) { all.forEach(function (p) { if (f.fill !== null) { o.fillStyle = css(f.fill); o.fill(p); } if (t) { o.strokeStyle = css(f.line); o.lineWidth = Math.max(0.5, t); o.lineJoin = f.kind === 'box' ? 'miter' : 'round'; o.lineCap = 'round'; if (f.dashed) o.setLineDash([Math.max(1, t * 1.2), Math.max(2, t * 2.4)]); o.stroke(p); } }); return o.canvas; }
    // 여러 조각을 하나로: 바깥은 조각마다 넓힌 것의 합, 안쪽은 조각마다 좁힌 것의 합
    function union(grow, color) { var u = sheet(); all.forEach(function (p) { var s = sheet(); s.fillStyle = s.strokeStyle = color; s.lineJoin = 'round'; s.fill(p); s.lineWidth = Math.max(0.5, t); if (grow) s.stroke(p); else if (t) { s.globalCompositeOperation = 'destination-out'; s.stroke(p); } u.setTransform(1, 0, 0, 1, 0, 0); u.drawImage(s.canvas, 0, 0); }); return u.canvas; }
    o.setTransform(1, 0, 0, 1, 0, 0); if (t) o.drawImage(union(true, css(f.line)), 0, 0); var inner = union(false, css(f.fill === null ? 0 : f.fill)); if (t) { o.globalCompositeOperation = 'destination-out'; o.drawImage(union(false, '#000'), 0, 0); o.globalCompositeOperation = 'source-over'; } if (f.fill !== null) o.drawImage(inner, 0, 0); return o.canvas;
  };

  // ---------------------------------------------------------------- 글자
  // 기기에 있는 글꼴과, 이 사이트에 담은 공개 글꼴(OFL)만 쓴다. 담은 글꼴은 고를 때 내려받는다.
  AB.fonts = [['sans', '기본 고딕', "'Apple SD Gothic Neo','Malgun Gothic','Noto Sans KR',sans-serif"], ['serif', '기본 명조', "'AppleMyungjo','Batang','Noto Serif KR',serif"], ['jua', '주아', 'ABDJua', 'jua'], ['dohyeon', '도현', 'ABDDoHyeon', 'dohyeon'], ['blackhan', '검은고딕', 'ABDBlackHan', 'blackhan'], ['gaegu', '개구쟁이 손글씨', 'ABDGaegu', 'gaegu'], ['pen', '펜 손글씨', 'ABDNanumPen', 'pen'], ['brush', '붓글씨', 'ABDNanumBrush', 'brush'], ['mono', '고정폭', 'ui-monospace,Menlo,Consolas,monospace']];
  AB.newWords = function (color) { return {text: '', font: 'sans', size: 140, bold: true, align: 'center', color: color, line: null, edge: 14, space: 0, lead: 1.25, place: [1, 0, 0, 1, 0, 0]}; };
  var loaded = {};
  AB.loadFont = function (id) { var f = AB.fonts.find(function (x) { return x[0] === id; }); if (!f || !f[3] || loaded[id]) return loaded[id] || Promise.resolve(); var u = (AB.fontFiles || {})[f[3]]; if (!u) return Promise.resolve(); var x = new FontFace(f[2], 'url(' + u + ')'); return (loaded[id] = x.load().then(function (y) { document.fonts.add(y); }, function () { delete loaded[id]; })); };
  AB.drawWords = function (t, unit) {
    var f = AB.fonts.find(function (x) { return x[0] === t.font; }) || AB.fonts[0], s = Math.max(4, t.size * unit), css1 = (t.bold && !f[3] ? '700 ' : '400 ') + s + 'px ' + f[2], c = document.createElement('canvas'), g = c.getContext('2d'), rows = String(t.text || '').split('\n'), lead = s * t.lead, e = t.line === null ? 0 : t.edge * unit * s / 140 / unit; g.font = css1; if ('letterSpacing' in g) g.letterSpacing = (t.space * s / 100) + 'px';
    var wide = 2; rows.forEach(function (r) { wide = Math.max(wide, g.measureText(r).width); }); var pad = Math.ceil(s * 0.4 + e * 2); c.width = Math.min(8192, Math.ceil(wide) + pad * 2); c.height = Math.min(8192, Math.ceil(lead * rows.length) + pad * 2); g = c.getContext('2d'); g.font = css1; if ('letterSpacing' in g) g.letterSpacing = (t.space * s / 100) + 'px'; g.textAlign = t.align; g.textBaseline = 'middle'; g.lineJoin = 'round'; var x = t.align === 'left' ? pad : t.align === 'right' ? c.width - pad : c.width / 2;
    [0, 1].forEach(function (k) { rows.forEach(function (r, i) { var y = pad + lead * (i + 0.5); if (!k && e) { g.strokeStyle = css(t.line); g.lineWidth = e * 2; g.strokeText(r, x, y); } if (k) { g.fillStyle = css(t.color); g.fillText(r, x, y); } }); }); return c;
  };
})();
