/* ABCHICKEND DRAWING 웹판 - 사이 그림. 두 장에 그린 획을 서로 짝지어 그 사이를 이어 그린다.
   1) 지워지지 않고 보이는 구간을 선 조각으로 모은다  2) 모양 · 길이 · 자리로 짝을 짓는다  3) 같이 움직이는 것끼리 무리를 짓고,
   관절에서는 그 점을 중심으로 돌린다  4) 선은 휘어진 정도를 이어 주고 끝을 서로 붙인다  5) 칠한 곳은 둘레의 선을 따라 모양을 바꾼다
   만든 그림도 획으로 적어 두므로, 나온 뒤에 선 고치기로 다듬을 수 있다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, M = AB.M, E = AB.Easel.prototype, T = AB.T, L = AB.lines, N = L.N, F = 24, LIMIT = 1.7;
  function wrap(a) { while (a > Math.PI) a -= 2 * Math.PI; while (a < -Math.PI) a += 2 * Math.PI; return a; }
  function mix(a, b, t) { return a + (b - a) * t; }

  // ---------------------------------------------------------------- 닮은꼴 옮기기 [a, b, x, y]: 점 z를 (a + bi)z + (x + yi)로
  var SAME = [1, 0, 0, 0];
  function go(s, x, y) { return [s[0] * x - s[1] * y + s[2], s[1] * x + s[0] * y + s[3]]; }
  function back(s) { var d = s[0] * s[0] + s[1] * s[1], a = s[0] / d, b = -s[1] / d; return [a, b, -(a * s[2] - b * s[3]), -(b * s[2] + a * s[3])]; }
  // p를 하고 나서 q
  function then(p, q) { var c = go(q, p[2], p[3]); return [q[0] * p[0] - q[1] * p[1], q[1] * p[0] + q[0] * p[1], c[0], c[1]]; }
  function angle(s) { return Math.atan2(s[1], s[0]); }
  // l: [{A: [x, y …], B, w}]에 가장 잘 맞는 닮은꼴
  function fit(l, slide) {
    var W = 0, ax = 0, ay = 0, bx = 0, by = 0, re = 0, im = 0, d = 0, k, s; l.forEach(function (p) { for (var i = 0, w = p.w / p.A.length; i < p.A.length; i += 2) { W += w; ax += w * p.A[i]; ay += w * p.A[i + 1]; bx += w * p.B[i]; by += w * p.B[i + 1]; } }); ax /= W; ay /= W; bx /= W; by /= W;
    l.forEach(function (p) { for (var i = 0, w = p.w / p.A.length; i < p.A.length; i += 2) { var x = p.A[i] - ax, y = p.A[i + 1] - ay, u = p.B[i] - bx, v = p.B[i + 1] - by; re += w * (x * u + y * v); im += w * (x * v - y * u); d += w * (x * x + y * y); } });
    if (slide || d / W < 9) s = [1, 0]; else { s = [re / d, im / d]; k = Math.hypot(s[0], s[1]); if (k < 0.2 || k > 5) s = [1, 0]; } return [s[0], s[1], bx - (s[0] * ax - s[1] * ay), by - (s[1] * ax + s[0] * ay)];
  }
  function miss(s, p) { var d = 0, i, q; for (i = 0; i < p.A.length; i += 2) { q = go(s, p.A[i], p.A[i + 1]); d += Math.pow(q[0] - p.B[i], 2) + Math.pow(q[1] - p.B[i + 1], 2); } return Math.sqrt(d * 2 / p.A.length); }
  // 점 c를 곧게 나르면서 그 둘레로 돌리고 키운다
  function part(s, t, c) { var k = Math.pow(Math.hypot(s[0], s[1]), t), a = angle(s) * t, u = k * Math.cos(a), v = k * Math.sin(a), q = go(s, c[0], c[1]), x = mix(c[0], q[0], t), y = mix(c[1], q[1], t); return [u, v, x - (u * c[0] - v * c[1]), y - (v * c[0] + u * c[1])]; }

  // ---------------------------------------------------------------- 선 조각
  function pieces(o) { var s = L.scene(o), l = []; s.all.forEach(function (a) { L.runs(s, a).forEach(function (r, i) { l.push(piece(a, r, i)); }); }); l.forEach(function (p, i) { p.ord = l.length > 1 ? i / (l.length - 1) : 0; }); return l; }
  function piece(a, r, no) {
    var t = a.t, it = a.it, n = r[1] - r[0] + 1, p = it.p, last = p.length / N - 1, v = new Float32Array(n * 4), thick = 0, i, c, j, k; for (i = 0; i < n; i++) { thick = Math.max(thick, t.r[r[0] + i]); j = Math.min(last, Math.floor(t.t[r[0] + i])); k = Math.min(1, t.t[r[0] + i] - j); for (c = 0; c < 4; c++) v[i * 4 + c] = mix(p[j * N + 2 + c], p[Math.min(last, j + 1) * N + 2 + c], k); }
    return build(it, a.c, no, t.x.subarray(r[0], r[1] + 1), t.y.subarray(r[0], r[1] + 1), v, thick, it.size * L.scale(it.ms[a.c]) * (it.after ? L.scale(it.after) : 1));
  }
  // v: 자리마다 붓의 힘과 기울기
  function build(it, c, no, x, y, v, r, size) { var n = x.length, s = new Float64Array(n), i, q; for (i = 1; i < n; i++) s[i] = s[i - 1] + Math.hypot(x[i] - x[i - 1], y[i] - y[i - 1]); q = {it: it, c: c, no: no, x: x, y: y, v: v, s: s, n: n, len: s[n - 1], r: r, size: size, mate: null}; q.ring = q.len > 20 && Math.hypot(x[0] - x[n - 1], y[0] - y[n - 1]) < Math.max(q.len * 0.1, r * 2); q.open = look(q, false); q.loop = q.ring ? look(q, true) : null; return q; }
  // 길이로 고르게 나눈 자리. u: 0…1
  function spot(q, u, o) { var d = u * q.len, a = 0, b = q.n - 1, m, k; o = o || {}; if (b < 1) { o.x = q.x[0]; o.y = q.y[0]; o.a = o.b = o.k = 0; return o; } while (b - a > 1) { m = a + b >> 1; if (q.s[m] <= d) a = m; else b = m; } k = q.s[b] > q.s[a] ? Math.min(1, Math.max(0, (d - q.s[a]) / (q.s[b] - q.s[a]))) : 0; o.x = mix(q.x[a], q.x[b], k); o.y = mix(q.y[a], q.y[b], k); o.a = a; o.b = b; o.k = k; return o; }
  // 짝을 지을 때 보는 모양: 고르게 나눈 24곳을 가운데에서 본 것
  function look(q, ring) { var P = new Float64Array(F * 2), cx = 0, cy = 0, e = 0, i, o = {}; for (i = 0; i < F; i++) { spot(q, ring ? i / F : i / (F - 1), o); P[i * 2] = o.x; P[i * 2 + 1] = o.y; cx += o.x / F; cy += o.y / F; } for (i = 0; i < F * 2; i += 2) { P[i] -= cx; P[i + 1] -= cy; e += P[i] * P[i] + P[i + 1] * P[i + 1]; } return {P: P, x: cx, y: cy, e: e}; }
  // 두 조각이 얼마나 닮았나. ways: 이렇게 움직였을 것이라는 짐작들
  function cost(a, b, ways, S) {
    var same = a.it.seed === b.it.seed && a.it.seed !== undefined, far = Math.abs(Math.log((a.len + 3) / (b.len + 3))), ca, cb, base, best = null, rings = a.loop && b.loop, p = rings ? a.loop : a.open, q = rings ? b.loop : b.open, mean = (a.len + b.len) / 2 + 3, v, s, i, re, im, j, mag, res, turn, all, near = 1e9; if (far > 1.5 && !same) return null;
    ca = AB.rgb(a.it.color); cb = AB.rgb(b.it.color); base = far + 0.5 * Math.hypot(ca[0] - cb[0], ca[1] - cb[1], ca[2] - cb[2]) + 0.15 * Math.abs(Math.log(a.size / b.size)) + (a.it.b === b.it.b ? 0 : 0.2) + 0.25 * Math.abs(a.ord - b.ord); var spots = ways.map(function (w) { var g = go(w, p.x, p.y), d = Math.hypot(g[0] - q.x, g[1] - q.y) / S * 3; near = Math.min(near, d); return [d, angle(w)]; }); if (base + near > LIMIT + 0.2 && !same) return null;
    for (v = 0; v < 2; v++) for (s = 0; s < (rings ? F : 1); s++) {
      re = im = 0; for (i = 0; i < F; i++) { j = (v ? (rings ? F - i : F - 1 - i) : i) + s; j = (j % F) * 2; var x = p.P[i * 2], y = p.P[i * 2 + 1], X = q.P[j], Y = q.P[j + 1]; re += x * X + y * Y; im += x * Y - y * X; } mag = Math.hypot(re, im); res = p.e > 1 ? Math.sqrt(Math.max(0, q.e - mag * mag / p.e) / F) : 0; turn = mean < 10 ? 0 : Math.atan2(im, re);
      all = 1e9; spots.forEach(function (o) { all = Math.min(all, o[0] + Math.abs(wrap(turn - (mean < 10 ? 0 : o[1]))) * 0.32); }); all += base + 3.5 * res / mean + (v ? 0.18 : 0); if (!rings && mean > 10) all += 0.3 * ((a.held[0] !== b.held[v ? 1 : 0]) + (a.held[1] !== b.held[v ? 0 : 1])); if (!best || all < best.v) best = {v: all, back: !!v, shift: rings ? s / F : 0};
    }
    if (same) best.v *= a.no === b.no && a.c === b.c ? 0.1 : 0.3; return best.v > LIMIT ? null : best;
  }
  // 모두 합쳐 가장 싸게 짝짓기(헝가리안). 너무 많으면 싼 것부터.
  function assign(C, n, m) {
    var i, j, out = []; if (n > m) { var D = []; for (j = 0; j < m; j++) { D[j] = []; for (i = 0; i < n; i++) D[j][i] = C[i][j]; } return assign(D, m, n).map(function (p) { return [p[1], p[0]]; }); } if (!n) return out;
    if (m > 320) { var l = [], A = {}, B = {}; for (i = 0; i < n; i++) for (j = 0; j < m; j++) if (C[i][j] < LIMIT) l.push([C[i][j], i, j]); l.sort(function (x, y) { return x[0] - y[0]; }); l.forEach(function (x) { if (A[x[1]] || B[x[2]]) return; A[x[1]] = B[x[2]] = true; out.push([x[1], x[2]]); }); return out; }
    var u = new Float64Array(n + 1), v = new Float64Array(m + 1), p = new Int32Array(m + 1), way = new Int32Array(m + 1); for (i = 1; i <= n; i++) { p[0] = i; var j0 = 0, low = new Float64Array(m + 1).fill(Infinity), used = new Uint8Array(m + 1); do { used[j0] = 1; var i0 = p[j0], d = Infinity, j1 = 0; for (j = 1; j <= m; j++) if (!used[j]) { var c = C[i0 - 1][j - 1] - u[i0] - v[j]; if (c < low[j]) { low[j] = c; way[j] = j0; } if (low[j] < d) { d = low[j]; j1 = j; } } for (j = 0; j <= m; j++) if (used[j]) { u[p[j]] += d; v[j] -= d; } else low[j] -= d; j0 = j1; } while (p[j0]); do { var j2 = way[j0]; p[j0] = p[j2]; j0 = j2; } while (j0); } for (j = 1; j <= m; j++) if (p[j]) out.push([p[j] - 1, j - 1]); return out;
  }
  function bounds(l) { var b = null; l.forEach(function (p) { for (var i = 0; i < p.n; i++) { if (!b) b = [p.x[i], p.y[i], p.x[i], p.y[i]]; else { if (p.x[i] < b[0]) b[0] = p.x[i]; if (p.y[i] < b[1]) b[1] = p.y[i]; if (p.x[i] > b[2]) b[2] = p.x[i]; if (p.y[i] > b[3]) b[3] = p.y[i]; } } }); return b; }
  function wide(b) { return b ? Math.hypot(b[2] - b[0], b[3] - b[1]) : 0; }
  // 한 장에서는 한 번에, 다른 장에서는 나누어 그은 선: 이어 붙인 것이 더 닮았으면 하나로 본다
  function sew(layers, pairs, ways, S) {
    var any = false, ENDS = [[1, 0], [1, 1], [0, 0], [0, 1]]; function alone(y, side) { return y[side].filter(function (u) { return !u.gone && u.len > 12 && !pairs.some(function (p) { return (p[side].first || p[side]) === u; }); }).sort(function (p, q) { return q.len - p.len; }).slice(0, 60); }
    function touch(q, u, e) { var a = e[0] ? q.n - 1 : 0, b = e[1] ? u.n - 1 : 0; return Math.hypot(q.x[a] - u.x[b], q.y[a] - u.y[b]) < Math.max(8, 0.015 * S, 2 * Math.max(u.r, q.r)); } function test(side, j, w) { return side === 'a' ? cost(j, w, ways, S) : cost(w, j, ways, S); }
    // 둘 다 짝이 없던 것끼리 이어서 짝이 되는지
    layers.forEach(function (y) { [['a', 'b'], ['b', 'a']].forEach(function (x) { for (var n = 0; n < 12; n++) { var l = alone(y, x[0]), o = alone(y, x[1]), best = null; if (l.length < 2 || !o.length) return; l.forEach(function (q, i) { l.slice(i + 1).forEach(function (u) { ENDS.forEach(function (e) { var j; if (!touch(q, u, e)) return; j = join(q, !e[0], u, !!e[1]); o.forEach(function (w) { var c = test(x[0], j, w); if (c && (!best || c.v < best.c.v)) best = {c: c, j: j, w: w, q: q, u: u}; }); }); }); }); if (!best) return; best.j.first = best.q; best.u.gone = true; pairs.push(x[0] === 'a' ? pair(best.j, best.w, best.c) : pair(best.w, best.j, best.c)); any = true; } }); });
    layers.forEach(function (y) { ['a', 'b'].forEach(function (side) { for (var again = 0, n = 0; n < 4; n += again ? 1 : 9) { again = 0; alone(y, side).forEach(function (u) {
      var best = null; pairs.forEach(function (p, i) { var q = p[side]; if (y[side].indexOf(q.first || q) < 0 || u.len < q.len * 0.08) return; ENDS.forEach(function (e) { var j, c; if (!touch(q, u, e)) return; j = join(q, !e[0], u, !!e[1]); c = test(side, j, p[side === 'a' ? 'b' : 'a']); if (c && c.v < p.v - 0.08 && (!best || p.v - c.v > best.gain)) best = {gain: p.v - c.v, i: i, j: j, c: c}; }); });
      if (!best) return; var p = pairs[best.i]; best.j.first = p[side].first || p[side]; u.gone = true; pairs[best.i] = side === 'a' ? pair(best.j, p.b, best.c) : pair(p.a, best.j, best.c); any = true; again = 1; }); } }); }); return any;
  }
  function join(q, qr, u, ur) { var n = q.n + u.n, x = new Float32Array(n), y = new Float32Array(n), v = new Float32Array(n * 4), at = 0, o; [[q, qr], [u, ur]].forEach(function (e) { for (var i = 0, l = e[0]; i < l.n; i++, at++) { var j = e[1] ? l.n - 1 - i : i; x[at] = l.x[j]; y[at] = l.y[j]; for (var c = 0; c < 4; c++) v[at * 4 + c] = l.v[j * 4 + c]; } }); o = build(q.it, q.c, q.no, x, y, v, Math.max(q.r, u.r), q.size); o.ord = q.ord; o.held = [q.held[qr ? 1 : 0], u.held[ur ? 0 : 1]]; return o; }
  // 조각마다 양 끝이 다른 선에 붙어 있는지. 팔의 어깨 쪽과 손 쪽을 가려 준다.
  function holds(l, S) { l.forEach(function (p) { p.box = bounds([p]); }); l.forEach(function (p) { p.held = [0, p.n - 1].map(function (e) { var x = p.x[e], y = p.y[e]; return !p.ring && l.some(function (q) { var t = Math.max(5, 0.006 * S, 1.3 * Math.max(p.r, q.r)), i; if (q === p || x < q.box[0] - t || y < q.box[1] - t || x > q.box[2] + t || y > q.box[3] + t) return false; for (i = 0; i < q.n; i++) if (Math.abs(q.x[i] - x) < t && Math.hypot(q.x[i] - x, q.y[i] - y) < t) return true; return false; }); }); }); }
  // 레이어마다 짝을 짓고, 모두 모아 무리를 짓는 일을 몇 번 되풀이한다
  function marry(layers) {
    var A = [], B = [], S, ways = [SAME], pairs = [], groups = [], n, k, a, b; layers.forEach(function (y) { A = A.concat(y.a); B = B.concat(y.b); }); a = bounds(A); b = bounds(B); S = Math.max(wide(a), wide(b), 60); if (!a || !b) return {pairs: [], groups: [], S: S}; holds(A, S); holds(B, S);
    k = wide(b) / (wide(a) || 1); if (k > 0.5 && k < 2) { if (Math.abs(k - 1) < 0.12) k = 1; ways.push([k, 0, (b[0] + b[2]) / 2 - k * (a[0] + a[2]) / 2, (b[1] + b[3]) / 2 - k * (a[1] + a[3]) / 2]); }
    var base = ways, all = A.reduce(function (n, p) { return n + p.len; }, 0); for (n = 0; n < 3; n++) {
      pairs = []; layers.forEach(function (y) {
        // 아주 많으면 긴 것만 짝을 찾는다
        function most(l) { return l.length > 400 ? l.slice().sort(function (p, q) { return q.len - p.len; }).slice(0, 400) : l; } var p = most(y.a), q = most(y.b), how = [], C = p.map(function (x, i) { how[i] = []; return q.map(function (z, j) { var c = cost(x, z, ways, S); how[i][j] = c; return c ? c.v : LIMIT; }); }), I, J, lo = [], hi = [];
        // 서로가 서로에게 가장 닮았고 거의 그대로인 것은 먼저 묶는다. 안 그러면 짝 없는 선 하나 때문에 모두가 한 칸씩 밀린다.
        C.forEach(function (r, i) { r.forEach(function (v, j) { if (lo[i] === undefined || v < r[lo[i]]) lo[i] = j; if (hi[j] === undefined || v < C[hi[j]][j]) hi[j] = i; }); });
        function take(i, j) { pairs.push(pair(p[i], q[j], how[i][j])); } I = p.map(function (_, i) { return i; }).filter(function (i) { var j = lo[i]; if (j === undefined || hi[j] !== i || C[i][j] > 0.2) return true; take(i, j); hi[j] = -1; return false; }); J = q.map(function (_, j) { return j; }).filter(function (j) { return hi[j] !== -1; });
        assign(I.map(function (i) { return J.map(function (j) { return C[i][j]; }); }), I.length, J.length).forEach(function (r) { if (how[I[r[0]]][J[r[1]]]) take(I[r[0]], J[r[1]]); });
      }); groups = herd(pairs, S); if (n === 2) { if (!sew(layers, pairs, ways, S)) break; groups = herd(pairs, S); }
      // 여럿이 함께 움직인 것만 짐작으로 쓴다. 하나뿐인 것을 쓰면 잘못된 짝이 저를 옳다고 한다.
      ways = base.concat(groups.filter(function (g) { return g.l.length > 2 || (g.l.length > 1 && g.w > 0.25 * all); }).slice(0, 7).map(function (g) { return g.s; }));
    }
    return {pairs: pairs, groups: groups, S: S};
  }
  function pair(a, b, h) {
    var K = Math.min(700, Math.max(2, Math.ceil(Math.max(a.len, b.len) / 4) + 1)), p = {a: a, b: b, v: h.v, back: h.back, shift: h.shift, K: K, ring: a.ring && b.ring, w: Math.max(6, (a.len + b.len) / 2)}; p.pa = walk(a, K, false, 0); p.pb = walk(b, K, p.back, p.shift); p.A = new Float64Array(F * 2); p.B = new Float64Array(F * 2); for (var i = 0; i < F; i++) { var j = Math.round(i * (K - 1) / (F - 1)); p.A[i * 2] = p.pa.x[j]; p.A[i * 2 + 1] = p.pa.y[j]; p.B[i * 2] = p.pb.x[j]; p.B[i * 2 + 1] = p.pb.y[j]; } return p;
  }
  // 조각을 K곳으로. 붓의 힘과 기울기도 그 자리에서
  function walk(q, K, rev, shift) { var o = {x: new Float64Array(K), y: new Float64Array(K), v: new Float32Array(K * 4)}, i, c, s = {}, u; for (i = 0; i < K; i++) { u = K > 1 ? i / (K - 1) : 0; if (rev) u = 1 - u; if (shift) { u += shift; if (u > 1) u -= 1; } spot(q, u, s); o.x[i] = s.x; o.y[i] = s.y; for (c = 0; c < 4; c++) o.v[i * 4 + c] = mix(q.v[s.a * 4 + c], q.v[s.b * 4 + c], s.k); } return o; }

  // ---------------------------------------------------------------- 같이 움직이는 것끼리
  function herd(pairs, S) {
    var rest = pairs.slice(), out = [], n; function near(s, p) { return miss(s, p) < Math.max(0.012 * S, Math.min(0.05 * S, 0.07 * p.w)); }
    while (rest.length && out.length < 24) {
      var best = null; [SAME].concat(rest.slice().sort(function (a, b) { return b.w - a.w; }).slice(0, 50).map(function (p) { return fit([p], p.w < 0.04 * S); })).forEach(function (s, i) { var l = rest.filter(function (p) { return near(s, p); }), v = l.reduce(function (n, p) { return n + p.w; }, 0) * (i ? 1 : 1.15) + l.length; if (!best || v > best.v) best = {v: v, l: l, s: s}; });
      if (!best.l.length) best.l = [rest.slice().sort(function (a, b) { return b.w - a.w; })[0]]; if (best.s !== SAME) { for (n = 0; n < 2; n++) { var s = fit(best.l, best.l.length === 1 && best.l[0].w < 0.04 * S), l = rest.filter(function (p) { return near(s, p); }); if (l.length < best.l.length) break; best.s = s; best.l = l; } }
      out.push(group(best.l, best.s)); rest = rest.filter(function (p) { return best.l.indexOf(p) < 0; });
    }
    rest.forEach(function (p) { out.push(group([p], fit([p], p.w < 0.04 * S))); }); return out;
  }
  function group(l, s) { var x = 0, y = 0, n = 0, far = 1, g = {l: l, s: s, w: 0, up: null, rel: s}; l.forEach(function (p) { p.g = g; g.w += p.w; for (var i = 0; i < p.A.length; i += 2) { x += p.A[i]; y += p.A[i + 1]; n++; } }); g.c = [x / n, y / n]; l.forEach(function (p) { for (var i = 0; i < p.A.length; i += 2) far = Math.max(far, Math.hypot(p.A[i] - g.c[0], p.A[i + 1] - g.c[1])); }); g.far = far; return g; }
  // 선의 끝이 다른 선에 붙어 있는 곳: 두 장에서 모두 붙어 있어야 한다
  function joints(pairs, S) {
    var l = []; function close(P, x, y) { var best = 1e9, at = 0, i, d; for (i = 0; i < P.x.length; i++) { d = Math.hypot(P.x[i] - x, P.y[i] - y); if (d < best) { best = d; at = i; } } return [best, at]; } pairs.forEach(function (u) { if (u.ring || u.w < 8) return; [0, u.K - 1].forEach(function (e, side) { pairs.forEach(function (v) {
      if (v === u) return; var t = Math.max(5, 0.006 * S, 1.3 * Math.max(u.a.r, v.a.r)), x = u.pa.x[e], y = u.pa.y[e], q; if (x < v.box[0] - t || y < v.box[1] - t || x > v.box[2] + t || y > v.box[3] + t) return; q = close(v.pa, x, y); if (q[0] > t) return; var X = u.pb.x[e], Y = u.pb.y[e], r = close(v.pb, X, Y); if (r[0] > t * 2) return;
      l.push({u: u, side: side, v: v, i: q[1] / (v.K - 1), j: r[1] / (v.K - 1), da: [x - v.pa.x[q[1]], y - v.pa.y[q[1]]], db: [X - v.pb.x[r[1]], Y - v.pb.y[r[1]]], at: [x, y]}); }); }); }); return l;
  }
  // 무리들을 붙은 데로 이어 나무를 만든다. 팔은 몸에 붙은 점을 중심으로 돈다.
  function tree(o) {
    var big = o.groups.slice().sort(function (a, b) { return b.w - a.w; }), seen = [], order = [], line; o.pairs.forEach(function (p) { p.box = [1e9, 1e9, -1e9, -1e9]; for (var i = 0; i < p.K; i++) { p.box[0] = Math.min(p.box[0], p.pa.x[i]); p.box[1] = Math.min(p.box[1], p.pa.y[i]); p.box[2] = Math.max(p.box[2], p.pa.x[i]); p.box[3] = Math.max(p.box[3], p.pa.y[i]); } }); o.ties = joints(o.pairs, o.S);
    big.forEach(function (root) { if (seen.indexOf(root) >= 0) return; seen.push(root); line = [root]; while (line.length) { var g = line.shift(); order.push(g); o.ties.forEach(function (t) { [[t.u.g, t.v.g], [t.v.g, t.u.g]].forEach(function (x) { if (x[0] !== g || seen.indexOf(x[1]) >= 0) return; seen.push(x[1]); x[1].up = g; x[1].pin = t.at; line.push(x[1]); }); }); } });
    order.forEach(function (g) {
      var a, k, f, d; g.rel = g.up ? then(g.s, back(g.up.s)) : g.s; a = angle(g.rel); k = Math.hypot(1 - g.rel[0], g.rel[1]); g.pivot = g.c; if (Math.abs(a) < 2.3 && k > 0.01) { d = (1 - g.rel[0]) * (1 - g.rel[0]) + g.rel[1] * g.rel[1]; f = [((1 - g.rel[0]) * g.rel[2] - g.rel[1] * g.rel[3]) / d, (g.rel[1] * g.rel[2] + (1 - g.rel[0]) * g.rel[3]) / d]; if (Math.hypot(f[0] - g.c[0], f[1] - g.c[1]) < g.far * 1.6) g.pivot = f; }
      if (g.pin) { f = go(g.rel, g.pin[0], g.pin[1]); if (Math.hypot(f[0] - g.pin[0], f[1] - g.pin[1]) < g.far * 0.3) g.pivot = g.pin; }
    }); o.order = order; o.pairs.forEach(function (p) { p.rank = order.indexOf(p.g); }); o.sorted = o.pairs.slice().sort(function (p, q) { return p.rank - q.rank || q.w - p.w; }); return o;
  }

  // ---------------------------------------------------------------- 사이의 모습. t: 0…1
  // 휘어진 정도(각도)와 길이를 이어 준다. 점끼리 곧게 이으면 굽힌 팔이 짧아진다.
  function bend(ax, ay, bx, by, t, ring) {
    var n = ax.length, X = new Float64Array(n), Y = new Float64Array(n), i, was = 0, big = 0, cx = 0, cy = 0, dx = 0, dy = 0, a, b, d, la, lb, r, mass = 0; for (i = 0; i < n; i++) { cx += mix(ax[i], bx[i], t) / n; cy += mix(ay[i], by[i], t) / n; }
    for (i = 1; i < n; i++) { la = Math.hypot(ax[i] - ax[i - 1], ay[i] - ay[i - 1]); lb = Math.hypot(bx[i] - bx[i - 1], by[i] - by[i - 1]); a = Math.atan2(ay[i] - ay[i - 1], ax[i] - ax[i - 1]); b = Math.atan2(by[i] - by[i - 1], bx[i] - bx[i - 1]); if (la < 1e-4) a = b; if (lb < 1e-4) b = a; d = wrap(b - a); if (i > 1) { while (d - was > Math.PI) d -= 2 * Math.PI; while (d - was < -Math.PI) d += 2 * Math.PI; } was = d; if (Math.abs(d) > big) big = Math.abs(d); r = mix(la, lb, t); X[i] = X[i - 1] + Math.cos(a + d * t) * r; Y[i] = Y[i - 1] + Math.sin(a + d * t) * r; }
    if (big > 2.7 || n < 3) { for (i = 0; i < n; i++) { X[i] = mix(ax[i], bx[i], t); Y[i] = mix(ay[i], by[i], t); } return {x: X, y: Y}; }
    if (ring) { dx = X[n - 1] - X[0] - mix(ax[n - 1] - ax[0], bx[n - 1] - bx[0], t); dy = Y[n - 1] - Y[0] - mix(ay[n - 1] - ay[0], by[n - 1] - by[0], t); for (i = 0; i < n; i++) { X[i] -= dx * i / (n - 1); Y[i] -= dy * i / (n - 1); } } dx = dy = 0; for (i = 0; i < n; i++) { dx += X[i]; dy += Y[i]; mass++; } dx = cx - dx / mass; dy = cy - dy / mass; for (i = 0; i < n; i++) { X[i] += dx; Y[i] += dy; }
    // 휜 쪽이 뒤집힐 때는 가운데에서 곧게 펴져 양 끝이 벌어진다. 두 장에서 본 너비를 넘지 않게 한다.
    if (!ring) { la = Math.hypot(ax[n - 1] - ax[0], ay[n - 1] - ay[0]); lb = Math.hypot(bx[n - 1] - bx[0], by[n - 1] - by[0]); d = Math.hypot(X[n - 1] - X[0], Y[n - 1] - Y[0]); r = d > 1 ? Math.min(Math.max(la, lb) * 1.01, d) / d : 1; if (r < 0.995) for (i = 0; i < n; i++) { X[i] = cx + (X[i] - cx) * r; Y[i] = cy + (Y[i] - cy) * r; } } return {x: X, y: Y};
  }
  function pose(o, t) {
    o.order.forEach(function (g) { var s = part(g.rel, t, g.pivot); g.now = g.up ? then(s, g.up.now) : s; });
    o.pairs.forEach(function (p) { var q = back(p.g.s), n = p.K, bx = new Float64Array(n), by = new Float64Array(n), i, c, v; for (i = 0; i < n; i++) { v = go(q, p.pb.x[i], p.pb.y[i]); bx[i] = v[0]; by[i] = v[1]; } c = bend(p.pa.x, p.pa.y, bx, by, t, p.ring); for (i = 0; i < n; i++) { v = go(p.g.now, c.x[i], c.y[i]); c.x[i] = v[0]; c.y[i] = v[1]; } p.now = c; });
    // 끝을 붙인다: 먼저 놓인 선은 그대로 두고 나중 것을 맞춘다
    var place = new Map(); o.sorted.forEach(function (p, i) { place.set(p, i); }); o.sorted.forEach(function (p, no) {
      var want = [null, null]; o.ties.forEach(function (k) { if (k.u !== p || place.get(k.v) >= no) return; var s = mix(k.i, k.j, t) * (k.v.K - 1), a = Math.floor(s), b = Math.min(k.v.K - 1, a + 1), e = k.side ? p.K - 1 : 0, x = mix(k.v.now.x[a], k.v.now.x[b], s - a) + mix(k.da[0], k.db[0], t) - p.now.x[e], y = mix(k.v.now.y[a], k.v.now.y[b], s - a) + mix(k.da[1], k.db[1], t) - p.now.y[e], w = want[k.side]; if (!w) want[k.side] = [x, y, 1]; else { w[0] += x; w[1] += y; w[2]++; } });
      var A = want[0], B = want[1], i, u; if (!A && !B) return; if (A) { A[0] /= A[2]; A[1] /= A[2]; } if (B) { B[0] /= B[2]; B[1] /= B[2]; } for (i = 0; i < p.K; i++) { u = i / (p.K - 1); p.now.x[i] += A && B ? mix(A[0], B[0], u) : (A || B)[0]; p.now.y[i] += A && B ? mix(A[1], B[1], u) : (A || B)[1]; }
    });
  }
  // 짝지은 선 하나를 적는 모양으로
  function ink(p, t) {
    var a = p.a.it, b = p.b.it, near = t < 0.5 ? a : b, n = p.K, q = new Float32Array(n * N), i, c, ca = AB.rgb(a.color), cb = AB.rgb(b.color), col = 0, u, v; for (i = 0; i < n; i++) { q[i * N] = p.now.x[i]; q[i * N + 1] = p.now.y[i]; for (c = 0; c < 4; c++) { u = p.pa.v[i * 4 + c]; v = p.pb.v[i * 4 + c]; q[i * N + 2 + c] = (c === 1 || c === 2) && Math.abs(u - v) > 1.5 ? (t < 0.5 ? u : v) : mix(u, v, t); } }
    for (i = 0; i < 3; i++) col = col << 8 | Math.round(mix(ca[i], cb[i], t) * 255); return stroke(near, q, Math.exp(mix(Math.log(p.a.size), Math.log(p.b.size), t)), col, mix(a.opacity, b.opacity, t), a.seed);
  }
  function stroke(it, p, size, color, opacity, seed) { return {t: 'line', b: it.b, size: size, color: color, opacity: opacity, seed: seed, unit: it.unit, erase: false, lock: false, wrap: null, after: null, ms: [M.one()], p: p, cut: null, x: null}; }

  // ---------------------------------------------------------------- 선을 따라 둘레가 움직이는 정도
  // 가까운 선일수록 크게 따른다(가장 잘 맞는 닮은꼴을 자리마다 구한다)
  function field(h) {
    var n = h.length / 4; if (!n) return null; return function (x, y) { var W = 0, px = 0, py = 0, qx = 0, qy = 0, re = 0, im = 0, d = 0, i, w, a, b, u, v, k; for (i = 0; i < h.length; i += 4) { a = h[i] - x; b = h[i + 1] - y; w = a * a + b * b + 4; w = 1 / (w * w); W += w; px += w * h[i]; py += w * h[i + 1]; qx += w * h[i + 2]; qy += w * h[i + 3]; } px /= W; py /= W; qx /= W; qy /= W;
      for (i = 0; i < h.length; i += 4) { a = h[i] - x; b = h[i + 1] - y; w = a * a + b * b + 4; w = 1 / (w * w) / W; a = h[i] - px; b = h[i + 1] - py; u = h[i + 2] - qx; v = h[i + 3] - qy; re += w * (a * u + b * v); im += w * (a * v - b * u); d += w * (a * a + b * b); } if (d < 1e-3) { re = 1; im = 0; } else { re /= d; im /= d; k = Math.hypot(re, im); if (k > 3 || k < 0.33) { u = k > 3 ? 3 / k : 0.33 / Math.max(k, 1e-6); re *= u; im *= u; } }
      a = x - px; b = y - py; return [qx + re * a - im * b, qy + im * a + re * b]; };
  }
  // side: 앞 장의 자리(0)에서, 뒤 장의 자리(1)에서. test: 이 점을 쓸지
  function grips(o, side, test, most) { var h = [], all = 0, step, n = 0; o.pairs.forEach(function (p) { all += p.K; }); step = Math.max(1, Math.round(all / (most * (test ? 3 : 1)))); o.pairs.forEach(function (p) { var P = side ? p.pb : p.pa, i; for (i = 0; i < p.K; i += step) { if (test && !test(P.x[i], P.y[i], (side ? p.b : p.a).r)) continue; h.push(P.x[i], P.y[i], p.now.x[i], p.now.y[i]); n++; } }); while (h.length > most * 4) h = h.filter(function (_, i) { return (i >> 2) % 2 === 0; }); return h; }
  // 그물을 씌워 점들을 옮긴다. c: 점 하나의 값 개수(가린 모양은 1, 그림은 4)
  function warp(d, w, h, c, r, f) {
    var S = Math.max(14, Math.ceil(Math.max(r.x1 - r.x0, r.y1 - r.y0) / 44)), nx = Math.ceil((r.x1 - r.x0) / S), ny = Math.ceil((r.y1 - r.y0) / S), P = new Float64Array((nx + 1) * (ny + 1) * 2), i, j, q, out = new Uint8Array(w * h * c); for (j = 0; j <= ny; j++) for (i = 0; i <= nx; i++) { q = f(r.x0 + i * S, r.y0 + j * S); P[(j * (nx + 1) + i) * 2] = q[0]; P[(j * (nx + 1) + i) * 2 + 1] = q[1]; }
    function tri(a, b, e, ax, ay, bx, by, ex, ey) { var x1 = P[a], y1 = P[a + 1], x2 = P[b], y2 = P[b + 1], x3 = P[e], y3 = P[e + 1], D = (x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1), X0 = Math.max(0, Math.floor(Math.min(x1, x2, x3))), X1 = Math.min(w - 1, Math.ceil(Math.max(x1, x2, x3))), Y0 = Math.max(0, Math.floor(Math.min(y1, y2, y3))), Y1 = Math.min(h - 1, Math.ceil(Math.max(y1, y2, y3))), x, y, u, v; if (Math.abs(D) < 1e-6) return; for (y = Y0; y <= Y1; y++) for (x = X0; x <= X1; x++) { var px = x + 0.5 - x1, py = y + 0.5 - y1; u = (px * (y3 - y1) - (x3 - x1) * py) / D; v = ((x2 - x1) * py - px * (y2 - y1)) / D; if (u < -1e-6 || v < -1e-6 || u + v > 1.000001) continue; put(x, y, ax + (bx - ax) * u + (ex - ax) * v - 0.5, ay + (by - ay) * u + (ey - ay) * v - 0.5); } }
    function put(x, y, sx, sy) { var x0 = Math.floor(sx), y0 = Math.floor(sy), fx = sx - x0, fy = sy - y0, o = (y * w + x) * c, k, a, b, e, g; if (x0 < -1 || y0 < -1 || x0 >= w || y0 >= h) return; function at(x, y, k) { return x < 0 || y < 0 || x >= w || y >= h ? 0 : d[(y * w + x) * c + k]; } for (k = 0; k < c; k++) { a = at(x0, y0, k); b = at(x0 + 1, y0, k); e = at(x0, y0 + 1, k); g = at(x0 + 1, y0 + 1, k); out[o + k] = a === b && a === e && a === g ? a : Math.round((a + (b - a) * fx) * (1 - fy) + (e + (g - e) * fx) * fy); } }
    for (j = 0; j < ny; j++) for (i = 0; i < nx; i++) { var a = (j * (nx + 1) + i) * 2, b = a + 2, e = a + (nx + 1) * 2, g = e + 2, x = r.x0 + i * S, y = r.y0 + j * S; if (c === 1 && bare(d, w, h, x, y, S)) continue; tri(a, b, e, x, y, x + S, y, x, y + S); tri(b, g, e, x + S, y, x + S, y + S, x, y + S); } return out;
  }
  function bare(d, w, h, x, y, S) { var i, j, x1 = Math.min(w, x + S + 1), y1 = Math.min(h, y + S + 1); for (j = Math.max(0, y - 1); j < y1; j++) for (i = Math.max(0, x - 1); i < x1; i++) if (d[j * w + i]) return false; return true; }
  function edge(d, w, h, c) { var x0 = w, y0 = h, x1 = -1, y1 = -1, x, y; for (y = 0; y < h; y++) for (x = 0; x < w; x++) if (d[(y * w + x) * c + c - 1]) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; y1 = y; } return x1 < 0 ? null : {x0: x0, y0: y0, x1: x1 + 1, y1: y1 + 1}; }

  // ---------------------------------------------------------------- 칠을 선 안에 맞춘다
  // 선이 막은 칸들: of 칸 번호(선은 0), size 넓이
  function rooms(ink, w, h) {
    var n = w * h, of = new Int32Array(n), line = new Int32Array(n), size = [0], i, j, a, b, x; for (i = 0; i < n; i++) { if (ink[i] || of[i]) continue; var id = size.length, k = 0; line[0] = i; b = 1; of[i] = id; while (k < b) { j = line[k++]; x = j % w; if (x > 0 && !ink[j - 1] && !of[j - 1]) { of[j - 1] = id; line[b++] = j - 1; } if (x < w - 1 && !ink[j + 1] && !of[j + 1]) { of[j + 1] = id; line[b++] = j + 1; } a = j - w; if (a >= 0 && !ink[a] && !of[a]) { of[a] = id; line[b++] = a; } a = j + w; if (a < n && !ink[a] && !of[a]) { of[a] = id; line[b++] = a; } } size.push(b); } return {of: of, size: size};
  }
  // 선에서 얼마나 먼지(점 하나가 3)
  function away(ink, w, h) { var f = new Uint16Array(w * h), x, y, i, b; for (y = 0; y < h; y++) for (x = 0; x < w; x++) { i = y * w + x; if (ink[i]) continue; b = 60000; if (x > 0) b = Math.min(b, f[i - 1] + 3); if (y > 0) { b = Math.min(b, f[i - w] + 3); if (x > 0) b = Math.min(b, f[i - w - 1] + 4); if (x < w - 1) b = Math.min(b, f[i - w + 1] + 4); } f[i] = b; } for (y = h - 1; y >= 0; y--) for (x = w - 1; x >= 0; x--) { i = y * w + x; b = f[i]; if (!b) continue; if (x < w - 1) b = Math.min(b, f[i + 1] + 3); if (y < h - 1) { b = Math.min(b, f[i + w] + 3); if (x < w - 1) b = Math.min(b, f[i + w + 1] + 4); if (x > 0) b = Math.min(b, f[i + w - 1] + 4); } f[i] = b; } return f; }
  // 점마다 맨 위에 보이는 칠(1부터)
  function tops(l, n) { var who = new Uint8Array(n), i, j, d; for (j = 0; j < l.length; j++) { d = l[j]; for (i = 0; i < n; i++) if (d[i] > 127) who[i] = j + 1; } return who; }
  // 거의 다 칠해진 칸
  function covered(r, who) { var got = new Float64Array(r.size.length), i; for (i = 0; i < who.length; i++) if (who[i]) got[r.of[i]]++; return got.map(function (v, i) { return i ? v / r.size[i] : 0; }); }
  // 칠이 선과 어긋나 생긴 틈을 메우고, 선 밖으로 얇게 삐져나온 것을 지운다. l: 칠들의 가린 모양, kept: 일부러 비워 둔 곳
  function snug(l, r, ink, far, w, h, thin, under, kept) {
    var n = w * h, who = tops(l, n), had = covered(r, who), line = new Int32Array(n), b = 0, k, i, j, x, y, v, d, a, next, q, deep, m; if (l.length > 250) return;
    // 얇게 삐져나온 것
    var seen = new Uint8Array(n); for (i = 0; i < n; i++) {
      if (!who[i] || seen[i] || !r.of[i] || had[r.of[i]] > 0.3) continue; v = r.of[i]; line[0] = i; seen[i] = 1; b = 1; deep = 0; for (k = 0; k < b; k++) { j = line[k]; x = j % w; if (far[j] > deep) deep = far[j]; next = [x > 0 ? j - 1 : -1, x < w - 1 ? j + 1 : -1, j - w, j + w]; for (q = 0; q < 4; q++) { a = next[q]; if (a >= 0 && a < n && !seen[a] && who[a] && r.of[a] === v) { seen[a] = 1; line[b++] = a; } } }
      if (deep > thin * 3) continue; for (k = 0; k < b; k++) who[line[k]] = 0; m = b; for (k = 0; k < m; k++) { j = line[k]; for (y = -2; y < 3; y++) for (x = -2; x < 3; x++) { a = j + y * w + x; if (a < 0 || a >= n || who[a] || r.of[a] !== v || (j % w) + x < 0 || (j % w) + x >= w) continue; for (d = 0; d < l.length; d++) l[d][a] = 0; } }
    }
    // 틈: 칠한 데서 물이 번지듯 메운다. 선 아래로는 조금만
    b = 0; for (i = 0; i < n; i++) { if (!who[i]) continue; x = i % w; if ((x > 0 && !who[i - 1]) || (x < w - 1 && !who[i + 1]) || (i >= w && !who[i - w]) || (i + w < n && !who[i + w])) line[b++] = i; }
    var deepIn = new Uint8Array(n); for (k = 0; k < b; k++) { j = line[k]; x = j % w; next = [x > 0 ? j - 1 : -1, x < w - 1 ? j + 1 : -1, j - w, j + w]; for (q = 0; q < 4; q++) { a = next[q]; if (a < 0 || a >= n || who[a] || (kept && kept[a] > 90)) continue; if (ink[a]) { if (deepIn[j] >= under) continue; deepIn[a] = deepIn[j] + 1; } else if (ink[j] || r.of[a] === 0 || had[r.of[a]] < 0.6) continue; who[a] = who[j]; l[who[a] - 1][a] = l[who[a] - 1][j] = 255; line[b++] = a; } }
    // 칠과 칠이 맞닿은 데의 흐린 가장자리를 진하게 한다
    for (i = 0; i < n; i++) { v = who[i]; if (!v || l[v - 1][i] === 255) continue; x = i % w; d = 0; if (x > 0) { a = who[i - 1]; if (!a) continue; if (a !== v) d = 1; } if (x < w - 1) { a = who[i + 1]; if (!a) continue; if (a !== v) d = 1; } if (i >= w) { a = who[i - w]; if (!a) continue; if (a !== v) d = 1; } if (i + w < n) { a = who[i + w]; if (!a) continue; if (a !== v) d = 1; } if (d) l[v - 1][i] = 255; }
  }

  // ---------------------------------------------------------------- 레이어 하나를 어떻게 이을지
  function hazy(o) { return o.l.some(function (i) { return i.lock || (i.erase && L.weak(i)); }); }
  function plain(s) { return !s.words && !s.form; }
  function same(a, b) { var n = a.length, i; if (b.length !== n) return false; var p = new Uint32Array(a.buffer), q = new Uint32Array(b.buffer), bad = 0, most = p.length / 2000; for (i = 0; i < p.length; i++) if (p[i] !== q[i] && ++bad > most) return false; return true; }
  // 획과 칠을 놓인 차례대로
  function queue(o, l, gear) { var q = [], s = new Map(); l.forEach(function (p) { if (!s.has(p.it)) s.set(p.it, []); s.get(p.it).push(p); }); o.l.forEach(function (it, i) { if (it.erase) return; if (it.t === 'area') q.push({area: L.loose(it, o.l.slice(i + 1), gear).it}); else (s.get(it) || []).forEach(function (p) { q.push({line: p}); }); }); return q; }
  AB.tween = {pieces: pieces, marry: marry, tree: tree, pose: pose, ink: ink, field: field, warp: warp, ease: function (v, how) { return how === 'in' ? Math.pow(v, 2) : how === 'out' ? 1 - Math.pow(1 - v, 2) : how === 'both' ? v * v * (3 - 2 * v) : v; }};

  // 어느 두 장의 사이인지. 마지막 장에서는 앞 장과의 사이(loop이면 처음 장과의 사이)
  E.tweenPair = function (loop) { var l = this.frames(), i = this.nowFrame(), n = l.length; if (n < 2 || i < 0) return null; if (loop) return {a: l[n - 1], b: l[0], i: n - 1, j: 0}; if (i === n - 1) i--; return {a: l[i], b: l[i + 1], i: i, j: i + 1}; };
  // n장을 그려 넣는다 → {n, say}
  E.tween = function (n, ease, loop) {
    var self = this, e = this.engine, g = this.gear, w = this.tweenPair(loop), la, lb, ties = [], used = new Set(), ink_ = [], o, full = e.box(), W = e.w, H = e.h, no = 0, moved = false, rough = false, old = new Map(), made = [], wallsOf = [], ages; if (!w) return Promise.resolve({n: 0, say: T('장이 둘 이상 있어야 합니다. 먼저 다음 장을 그려 주세요.')}); this.still(); this.settle(true); la = this.inFolder(w.a.id); lb = this.inFolder(w.b.id);
    n = Math.max(1, Math.min(24, Math.round(n))); if (!this.room(Math.max(this.partsIn(w.a).length, this.partsIn(w.b).length) * n)) return Promise.resolve({n: 0}); ages = la.concat(lb).map(function (s) { return e.age.get(s.id) || 0; }).join();
    la.forEach(function (s, i) { var nth = la.filter(function (x, j) { return j < i && x.name === s.name; }).length, t = lb.filter(function (x) { return x.name === s.name; })[nth], a, b, y; if (!t && la.length === lb.length && !lb.some(function (x) { return x.name === s.name; })) t = lb[i]; if (!t || used.has(t)) return; used.add(t); y = {a: s, b: t, how: 'keep'}; ties.push(y);
      if (!plain(s) || !plain(t)) { y.how = (s.words && t.words) || (s.form && t.form && s.form.kind === t.form.kind) ? 'thing' : 'keep'; return; } a = self.linesOf(s.id); b = self.linesOf(t.id); y.A = a; y.B = b; if (a && b && a.l.length === b.l.length && a.l.every(function (x, i) { return x === b.l[i]; })) return; if (a && b && !hazy(a) && !hazy(b) && !s.doll && !t.doll) { y.how = 'ink'; y.pa = pieces(a); y.pb = pieces(b); ink_.push(y); } else y.how = 'paint'; });
    return Promise.all(ink_.map(function (y) { return Promise.all([self.stampsReady(y.A), self.stampsReady(y.B)]); })).then(function () {
      // 그대로 있는 그림(베낀 장의 배경)은 건드리지 않는다
      ties.forEach(function (y) { if (y.how !== 'paint') return; y.da = g.read(e.sheets.get(y.a.id), full); y.db = g.read(e.sheets.get(y.b.id), full); if (same(y.da, y.db)) { y.how = 'keep'; y.da = y.db = null; } });
      // 그대로인 선들도 함께 넣는다: 움직이지 않는 것이 무엇인지 알려 준다
      o = tree(marry(ink_.map(function (y) { return {a: y.pa, b: y.pb}; }))); ink_.forEach(function (y) { y.qa = queue(y.A, y.pa, e); y.qb = queue(y.B, y.pb, e); }); o.pairs.forEach(function (p) { (p.a.first || p.a).mate = (p.b.first || p.b).mate = p; if (miss(SAME, p) > 0.4 || p.a.it.color !== p.b.it.color || Math.abs(p.a.size - p.b.size) > 0.1) moved = true; });
      var free = ink_.reduce(function (s, y) { return s + y.pa.concat(y.pb).filter(function (p) { return !p.mate && !p.gone; }).length; }, 0); if (free || ties.some(function (y) { return y.how === 'paint' || y.how === 'thing' || (y.how === 'ink' && y.qa.concat(y.qb).some(function (q) { return q.area; }) && y.A !== y.B); })) moved = true; if (!moved) return {n: 0, say: T('두 장의 그림이 같아서 넣을 사이 그림이 없습니다.')};
      if (!o.pairs.length && !ties.some(function (y) { return y.how === 'paint' || y.how === 'thing'; })) return {n: 0, say: T('이어 그릴 선을 찾지 못했습니다. 두 장에 비슷한 선이 있어야 합니다.')}; rough = ties.some(function (y) { return y.how === 'paint'; });
      return (function next() { if (no >= n) return put(); var t = AB.tween.ease(++no / (n + 1), ease); made.push(draw(t)); return new Promise(function (y) { setTimeout(y, 0); }).then(next); })();
    });
    // 칠한 모양을 점으로(지우개가 지나간 것까지). 한 번만 만든다
    function mask(it) { var k = old.get(it), x, d, m, i; if (k) return k; x = g.picture(W, H); e.replay(x, full, self.formsOf([L.change(it, {opacity: 1, color: 0, lock: false})])); d = g.read(x, full); g.drop(x); m = new Uint8Array(W * H); for (i = 0; i < m.length; i++) m[i] = d[i * 4 + 3]; k = {m: m, r: edge(m, W, H, 1)}; old.set(it, k); return k; }
    function draw(t) {
      var side = t < 0.5 ? 0 : 1, all = [null, null], res = {t: t, side: side, layers: []}; pose(o, t); function wholeField(s) { if (all[s] === null) all[s] = o.pairs.length ? field(grips(o, s, null, 420)) : false; return all[s]; }
      // 짝 없는 선이 옮겨 간 자리: 칠이 그 선도 따라가게 한다
      var odd = [null, null]; function strays(s) { if (odd[s]) return odd[s]; var l = odd[s] = [], f = wholeField(s), v = {}, i, K, q; if (f) ink_.forEach(function (y) { (s ? y.pb : y.pa).forEach(function (p) { if (p.mate || p.gone || l.length > 1600) return; K = Math.min(60, Math.max(2, Math.ceil(p.len / 12) + 1)); for (i = 0; i < K; i++) { spot(p, i / (K - 1), v); q = f(v.x, v.y); l.push([v.x, v.y, q[0], q[1], p.r]); } }); }); return l; }
      ties.forEach(function (y) {
        var r = {y: y}; res.layers.push(r); if (y.how === 'ink') { r.items = inkLayer(y, t, side, wholeField, r, strays); return; } if (y.how !== 'paint') return; var d = side ? y.db : y.da, b = edge(d, W, H, 4), f = wholeField(side); r.d = d; if (!b) return; if (!f) f = drift(y, t, side); if (f) { b = {x0: Math.max(0, b.x0 - 3), y0: Math.max(0, b.y0 - 3), x1: Math.min(W, b.x1 + 3), y1: Math.min(H, b.y1 + 3)}; r.d = warp(d, W, H, 4, b, f); }
      }); settle(res, wholeField);
      res.layers.forEach(function (r) { if (r.items) r.items = r.items.map(function (x) { var a; if (!x.flat) return x; if (!edge(x.flat, W, H, 1)) return null; a = L.area(x.flat, W, H, true); a.color = x.color; a.opacity = x.opacity; return a; }).filter(Boolean); }); return res;
    }
    // 이 선들이 지나간 자리
    function walls(l) { var x, d, m, i; l = l.filter(function (i) { return i.t === 'line' && !i.erase; }); if (!l.length) return null; x = g.picture(W, H); e.replay(x, full, self.formsOf(l.map(function (i) { return L.change(i, {opacity: 1, lock: false}); }))); d = g.read(x, full); g.drop(x); m = new Uint8Array(W * H); for (i = 0; i < m.length; i++) m[i] = d[i * 4 + 3] > 90 ? 1 : 0; return m; }
    // 일부러 비워 둔 곳(칠한 칸 안의 빈 데): 앞뒤 장에서 보고 함께 옮긴다
    function empties(y, sd) { var key = sd ? 'eb' : 'ea', l, w, r, who, had, m, far, i, n = 0; if (y[key] !== undefined) return y[key]; y[key] = null; l = (sd ? y.qb : y.qa).filter(function (q) { return q.area && (q.area.bits || q.area.x); }).map(function (q) { return mask(q.area).m; }); w = wallsOf[sd] || (wallsOf[sd] = walls([].concat.apply([], ties.map(function (y) { var o = sd ? y.B : y.A; return o ? o.l : []; })))); if (!w || !l.length || l.length > 250) return null; r = rooms(w, W, H); who = tops(l, W * H); had = covered(r, who); far = away(w, W, H); m = new Uint8Array(W * H); for (i = 0; i < m.length; i++) if (!w[i] && !who[i] && had[r.of[i]] >= 0.6 && far[i] > 6) { m[i] = 255; n++; } if (n > 12) y[key] = m; return y[key]; }
    function settle(res, whole) {
      var l, w, r, far; if (W * H > 2e7 || !res.layers.some(function (r) { return r.items && r.items.some(function (i) { return i.flat; }); })) return; l = [].concat.apply([], res.layers.map(function (r) { return r.items || (r.y.how === 'keep' && r.y.A ? r.y.A.l : []); })); w = walls(l); if (!w) return; r = rooms(w, W, H); far = away(w, W, H);
      res.layers.forEach(function (q) { var l = (q.items || []).filter(function (i) { return i.flat; }), sd = q.side, k, f, b; if (!l.length) return; k = empties(q.y, sd); if (k) { f = whole(sd); b = edge(k, W, H, 1); if (f && b) k = warp(k, W, H, 1, {x0: Math.max(0, b.x0 - 3), y0: Math.max(0, b.y0 - 3), x1: Math.min(W, b.x1 + 3), y1: Math.min(H, b.y1 + 3)}, f); } snug(l.map(function (i) { return i.flat; }), r, w, far, W, H, Math.max(4, 0.012 * Math.max(W, H)), Math.max(2, Math.round(3 * self.unit)), k); });
    }
    // 선을 모르는 그림끼리는 무게 중심과 넓이로 옮긴다
    function drift(y, t, side) { function heart(d) { var n = 0, x = 0, yy = 0, i, j, a; for (j = 0; j < H; j += 2) for (i = 0; i < W; i += 2) { a = d[(j * W + i) * 4 + 3]; if (!a) continue; n += a; x += a * i; yy += a * j; } return n ? [x / n, yy / n, Math.sqrt(n)] : null; } var a = y.ha || (y.ha = heart(y.da)), b = y.hb || (y.hb = heart(y.db)), k, c, u, v; if (!a || !b) return null; k = Math.min(3, Math.max(0.33, b[2] / a[2])); u = mix(a[0], b[0], t); v = mix(a[1], b[1], t); c = side ? b : a; k = side ? Math.pow(k, t - 1) : Math.pow(k, t); return function (x, y) { return [u + (x - c[0]) * k, v + (y - c[1]) * k]; }; }
    function inkLayer(y, t, side, whole, r, strays) {
      var out = [], qa = y.qa, qb = y.qb, fa = qa.some(function (q) { return q.area; }), fb = qb.some(function (q) { return q.area; }), s = fa === fb ? side : fa ? 0 : 1, free = [y.pa, y.pb].map(function (l) { return l.filter(function (p) { return !p.mate && !p.gone; }); }), grow = free[0].length + free[1].length <= 2 + 0.3 * (y.pa.length + y.pb.length); r.side = s;
      // 그 자리에 다른 선이 들어서는 것은 자라거나 줄이지 않고 가운데에서 바꾼다(뜬 눈과 감은 눈)
      function swaps(p, l) { if (p.swap === undefined) { var b = bounds([p]); p.swap = l.some(function (q) { var c = bounds([q]), m = p.r + q.r + 8; return b[0] < c[2] + m && c[0] < b[2] + m && b[1] < c[3] + m && c[1] < b[3] + m; }); } return p.swap; }
      // 짝이 없는 선: 가까운 선을 따라가면서, 앞 장에만 있으면 줄어들고 뒤 장에만 있으면 자란다
      function lone(p, sd) { var f = whole(sd), K = Math.max(2, Math.min(500, Math.ceil(p.len / 4) + 1)), v = walk(p, K, false, 0), q, i, c, u0 = 0, u1 = 1, k, m; if (grow && p.len > p.r * 3 && !p.ring && !swaps(p, free[1 - sd])) { k = sd ? t : 1 - t; if (p.root === undefined) p.root = rooted(p, sd); if (p.root > 0) u0 = 1 - k; else if (p.root < 0) { u0 = 0.5 - k / 2; u1 = 0.5 + k / 2; } else u1 = k; } else if (sd !== side) return; i = Math.round(u0 * (K - 1)); m = Math.round(u1 * (K - 1)); if (m <= i) m = Math.min(K - 1, i + 1); q = new Float32Array((m - i + 1) * N); for (c = i; c <= m; c++) { var z = f ? f(v.x[c], v.y[c]) : [v.x[c], v.y[c]], h = (c - i) * N; q[h] = z[0]; q[h + 1] = z[1]; for (k = 0; k < 4; k++) q[h + 2 + k] = v.v[c * 4 + k]; } out.push(stroke(p.it, q, p.size, p.it.color, p.it.opacity, p.it.seed)); }
      function paint(it, sd) { var m = it.bits || it.x ? mask(it) : null, r, h, f, d, a; if (!m) { out.push(it); return; } if (!m.r) return; r = {x0: Math.max(0, m.r.x0 - 3), y0: Math.max(0, m.r.y0 - 3), x1: Math.min(W, m.r.x1 + 3), y1: Math.min(H, m.r.y1 + 3)}; function on(x, y) { x = Math.floor(x); y = Math.floor(y); return x >= 0 && y >= 0 && x < W && y < H && m.m[y * W + x] > 90; }
        function by(x, y, rad) { var i, a, d; if (x < r.x0 - rad - 8 || y < r.y0 - rad - 8 || x > r.x1 + rad + 8 || y > r.y1 + rad + 8) return false; if (on(x, y)) return true; for (d = 0; d < 2; d++) for (i = 0; i < 8; i++) { a = i * Math.PI / 4; if (on(x + Math.cos(a) * (rad + 2 + d * 5), y + Math.sin(a) * (rad + 2 + d * 5))) return true; } return false; } h = grips(o, sd, by, 380); strays(sd).forEach(function (q) { if (by(q[0], q[1], q[4])) h.push(q[0], q[1], q[2], q[3]); }); f = h.length >= 16 ? field(h) : whole(sd); if (!f) { d = m.m; } else d = warp(m.m, W, H, 1, r, f); if (!edge(d, W, H, 1)) return; out.push({flat: d, color: it.color, opacity: it.opacity}); }
      (s ? qb : qa).forEach(function (q) { if (q.area) paint(q.area, s); else if (q.line.mate) out.push(ink(q.line.mate, t)); else if (!q.line.gone) lone(q.line, s); }); free[1 - s].forEach(function (p) { lone(p, 1 - s); }); return out;
    }
    // 어느 끝이 다른 선에 붙어 있는지: 0 처음, 1 끝, -1 아무 데도
    function rooted(p, sd) { var best = [1e9, 1e9]; ink_.forEach(function (y) { (sd ? y.pb : y.pa).forEach(function (q) { if (q === p) return; for (var i = 0; i < q.n; i += 2) { best[0] = Math.min(best[0], Math.hypot(q.x[i] - p.x[0], q.y[i] - p.y[0])); best[1] = Math.min(best[1], Math.hypot(q.x[i] - p.x[p.n - 1], q.y[i] - p.y[p.n - 1])); } }); }); var t = Math.max(8, p.r * 3); return Math.min(best[0], best[1]) > t ? -1 : best[0] <= best[1] ? 0 : 1; }
    // 다 된 그림들을 한 번에 넣는다
    function put() {
      if (self.closed || la.concat(lb).map(function (s) { return e.age.get(s.id) || 0; }).join() !== ages || !self.reel || self.frames().indexOf(w.a) < 0) return {n: 0, say: T('그림이 바뀌어 그만두었습니다. 다시 눌러 주세요.')};
      self.restack(function (a) {
        var groups = made.map(function (q) {
          var near = q.side ? w.b : w.a, names = self.twinFolder(a, near), f = AB.folderOf(a, names[near.id]), mine = self.inFolder(f.id); f.shown = false; delete f.hold; f.name = ''; q.layers.forEach(function (r) {
            var y = r.y, id = names[(q.side ? y.b : y.a).id], s = mine.find(function (x) { return x.id === id; }); if (!s) return; s.opacity = mix(y.a.opacity, y.b.opacity, q.t); if (y.how === 'ink') { self.setLines(id, r.items, false); self.redrawLines(id); } else if (y.how === 'paint') { delete s.doll; delete s.flats; if (r.d !== y.da && r.d !== y.db) { e.write(id, full, r.d); self.paths.delete(id); } } else if (y.how === 'thing') { blend(s, y, q.t); self.redraw(s); e.mark(id, full); }
          }); return mine;
        }), last; groups.forEach(function (l) { a.sheets = a.sheets.filter(function (s) { return l.indexOf(s) < 0; }); }); la = self.inFolder(w.a.id); last = a.sheets.indexOf(la[la.length - 1]); a.sheets.splice.apply(a.sheets, [last + 1, 0].concat([].concat.apply([], groups)));
      }); self.tell('small'); self.tell('reel'); return {n: n, say: rough ? T('선을 알 수 없는 레이어는 그림을 늘이고 옮겨서 이었습니다.') : ''};
    }
    // 글자와 말풍선은 자리 · 크기 · 기울기를 잇는다
    function blend(s, y, t) { var p = (y.a.words || y.a.form), q = (y.b.words || y.b.form), o = s.words || s.form, a, b, c; if (!Array.isArray(p.place) || !Array.isArray(q.place)) return; function open(m) { var x = Math.hypot(m[0], m[1]) || 1e-6; return {r: Math.atan2(m[1], m[0]), x: x, y: (m[0] * m[3] - m[1] * m[2]) / x, k: (m[0] * m[2] + m[1] * m[3]) / x}; } a = open(p.place); b = open(q.place); c = {r: a.r + wrap(b.r - a.r) * t, x: mix(a.x, b.x, t), y: mix(a.y, b.y, t), k: mix(a.k, b.k, t)}; var cs = Math.cos(c.r), sn = Math.sin(c.r); o.place = [cs * c.x, sn * c.x, cs * c.k - sn * c.y, sn * c.k + cs * c.y, mix(p.place[4], q.place[4], t), mix(p.place[5], q.place[5], t)]; ['width', 'height', 'size'].forEach(function (k) { if (typeof p[k] === 'number' && typeof q[k] === 'number') o[k] = mix(p[k], q[k], t); }); }
  };
})();
