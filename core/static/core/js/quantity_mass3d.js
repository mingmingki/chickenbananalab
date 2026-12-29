/* AI 수량산출 3D: buildings stacked from the structural plans (walls, columns, slabs, beams),
   then rebar lines and formwork panels laid on them. Needs window.THREE (r128).
   window.cblQuantityMass3D.mount(container, model) → controller. */
(function () {
  "use strict";

  // concrete in muted tones, told apart by shade (beams warmer, parking cooler); fixes stay bright
  var COLOR = {
    wall: 0xcfc7b8, col: 0xb3a792, slab: 0xe2ddd3, beam: 0xc39468, rebar: 0xef4444, glass: 0x7fb8ea, edge: 0x2f343b,
    parkingWall: 0xb4bfcd, parkingCol: 0x96a5b8, facilityWall: 0xb3d6ce, facilityCol: 0x8cc2b6, user: 0x22d3ee, opening: 0xc084fc,
    alWall: 0x38bdf8, gang: 0xa78bfa, euro: 0x2dd4bf, alSlab: 0x7dd3fc, beamForm: 0xfbbf24, beamBottom: 0xf97316
  };
  var WALL_T = [0.08, 0.7];    // two face lines this far apart are one wall
  var BEAM_W = [0.15, 1.3];    // ... one beam
  var LOOSE_T = 0.12;          // a face line with no partner (an end cap, a wall drawn as one line)
  var PARAPET = { h: 1.2, t: 0.15 };  // the roof's parapet where no wall stands on the roof edge
  var HEAD_MIN = 2.1;          // an outer opening's head at least this high above the floor
  // colour by storey: each floor told apart at a glance (basement, ground, typical floors in two
  // alternating blues, roof); slabs keep their own colour
  var STOREY = { basement: 0x9a7b54, ground: 0x10b981, typicalA: 0x60a5fa, typicalB: 0x2563eb, roof: 0x9ca3af, focus: 0xf43f5e };
  function storeyColor(key, index) {
    if (key.charAt(0) === "B") return STOREY.basement;
    if (key === "1") return STOREY.ground;
    if (key === "R" || key === "PH" || key === "PHR") return STOREY.roof;
    return index % 2 ? STOREY.typicalB : STOREY.typicalA;
  }
  var SPACING = 0.3;     // rebar drawing spacing (m), a sketch of the bars, not their count
  var BEAM_DEPTH = 0.45; // beams hang this far below the slab in the sketch

  function slabThickness(level) { return level.key.charAt(0) === "B" ? 0.25 : 0.21; }

  // beam depths from the takeoff ({building: {storey key: {marks: {TG1: [b, h]}, sizes: [[b, h, m]],
  // default, t}}}): the mark written beside the beam, else the size most of that width has, else
  // the takeoff's default. The drop below the slab = depth − slab
  function beamSizesOf(takeoff) {
    var out = {};
    ((takeoff && takeoff.buildings) || []).forEach(function (b) {
      (b.rows || []).forEach(function (r) {
        if (r.beam_draw) (out[b.name] = out[b.name] || {})[r.key] = r.beam_draw;
      });
    });
    return out;
  }
  function markDepth(info, plan, bm) {
    var marks = (plan && plan.marks) || [], sizes = info.marks || {}, best = null;
    var reach = Math.max(1.2, 3 * bm.t);
    for (var i = 0; i < marks.length; i++) {
      var m = marks[i], size = sizes[String(m[2]).toUpperCase()];
      if (!size || Math.abs(size[0] - bm.t) > 0.25) continue;  // not a beam of this floor, or a neighbour's of another width
      var rx = m[0] - bm.a[0], ry = m[1] - bm.a[1], s = rx * bm.u[0] + ry * bm.u[1];
      if (s < -0.3 || s > bm.len + 0.3) continue;
      var d = Math.abs(rx * bm.n[0] + ry * bm.n[1] - bm.t / 2);
      if (d <= reach && (!best || d < best.d)) best = { d: d, h: size[1] };
    }
    if (!best) return null;
    return best.h == null ? (info["default"] || null) : best.h;  // a mark whose schedule has no depth: the default
  }
  function widthDepth(info, w) {
    var best = null;
    (info.sizes || []).forEach(function (s) {
      var off = Math.abs(s[0] - w);
      if (off > 0.15) return;
      // the same width first, then a depth the schedule gave, then the most metres
      var score = (off <= 0.06 ? 2e6 : 0) + (s[3] ? 1e6 : 0) + s[2];
      if (!best || score > best.score) best = { score: score, h: s[1] };
    });
    return best ? best.h : null;
  }
  // what is written beside some beams of a plan (a mark, a depth; null: nothing): a girder keeps it
  // through the columns, so a span without one takes the nearest span's on the same line and width
  function alongLines(beams, said) {
    var centre = beams.map(function (bm) { return [bm.a[0] + bm.n[0] * bm.t / 2, bm.a[1] + bm.n[1] * bm.t / 2]; });
    return beams.map(function (bm, i) {
      if (said[i] != null) return said[i];
      var best = null;
      for (var j = 0; j < beams.length; j++) {
        var o = beams[j];
        if (said[j] == null || Math.abs(o.t - bm.t) > 0.05 || Math.abs(o.u[0] * bm.u[1] - o.u[1] * bm.u[0]) > 0.035) continue;
        var dx = centre[j][0] - centre[i][0], dy = centre[j][1] - centre[i][1];
        if (Math.abs(-dx * bm.u[1] + dy * bm.u[0]) > 0.1) continue;  // not on the same line
        var s0 = dx * bm.u[0] + dy * bm.u[1], s1 = s0 + o.len * (o.u[0] * bm.u[0] + o.u[1] * bm.u[1]);
        var gap = Math.max(0, Math.min(s0, s1) - bm.len, -Math.max(s0, s1));
        if (gap <= 15 && (!best || gap < best.gap)) best = { gap: gap, said: said[j] };
      }
      return best ? best.said : null;
    });
  }
  // the depth of every beam of a plan for one storey's sizes: the mark beside it, or on its line; else by width
  function planDepths(info, plan) {
    var beams = solidsOf(plan).beams;
    return alongLines(beams, beams.map(function (bm) { return markDepth(info, plan, bm); })).map(function (h, i) { return h != null ? h : widthDepth(info, beams[i].t); });
  }
  function beamDrop(sizes, name, key, plan, bm, t) {
    var info = ((sizes || {})[name] || {})[key];
    if (!info) return BEAM_DEPTH;
    var cache = plan._depths = plan._depths || {}, id = name + "|" + key;
    if (!cache[id] || cache[id].info !== info) cache[id] = { info: info, h: planDepths(info, plan) };  // new sizes: again
    var h = bm.id != null ? cache[id].h[bm.id] : markDepth(info, plan, bm);
    if (h == null) h = info["default"] || (BEAM_DEPTH + t);
    return Math.max(0.1, h - (info.t || t));
  }

  function addQuad(out, ax, az, bx, bz, y0, y1) {
    out.push(ax, y0, az, bx, y0, bz, bx, y1, bz, ax, y0, az, bx, y1, bz, ax, y1, az);
  }
  function addFlat(out, x0, z0, x1, z1, y) {
    out.push(x0, y, z0, x1, y, z0, x1, y, z1, x0, y, z0, x1, y, z1, x0, y, z1);
  }
  function mesh(THREE, positions, color, opacity) {
    var geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
    geometry.computeVertexNormals();
    var material = new THREE.MeshStandardMaterial({
      color: color, roughness: 0.88, metalness: 0.0, side: THREE.DoubleSide,
      transparent: opacity < 1, opacity: opacity, depthWrite: opacity >= 0.6,
      polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1
    });
    var m = new THREE.Mesh(geometry, material);
    m.userData.baseOpacity = opacity;
    m.userData.baseColor = color;
    m.castShadow = m.receiveShadow = opacity >= 0.6;
    return m;
  }
  function lines(THREE, positions, color, opacity) {
    var geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
    return new THREE.LineSegments(geometry, new THREE.LineBasicMaterial({
      color: color, transparent: true, opacity: opacity == null ? 0.9 : opacity
    }));
  }

  // spans of a horizontal (axis 'x') or vertical ('y') line through slab rectangles
  function spans(rects, axis, at) {
    var out = [];
    rects.forEach(function (r) {
      if (axis === "x" ? (r[1] <= at && at < r[3]) : (r[0] <= at && at < r[2])) {
        out.push(axis === "x" ? [r[0], r[2]] : [r[1], r[3]]);
      }
    });
    out.sort(function (a, b) { return a[0] - b[0]; });
    var merged = [];
    out.forEach(function (s) {
      var last = merged[merged.length - 1];
      if (last && s[0] <= last[1] + 0.01) last[1] = Math.max(last[1], s[1]);
      else merged.push([s[0], s[1]]);
    });
    return merged;
  }

  // The plan of floor N draws the walls standing on N and the slab and beams of floor N, so the
  // top of storey N comes from the plan of N+1 ("N층 = N층 수직재 + N+1층 바닥 수평재"). When that
  // plan's outline is open (a roof sheet) or set back, the storey's own outline covers it.
  function topPlans(b, index) {
    var own = b.plans[b.levels[index].plan];
    var next = index + 1 < b.levels.length ? b.plans[b.levels[index + 1].plan] : null;
    if (!next) return null;
    var ownArea = own && !own.slab_approximate ? (own.slab_area || 0) : 0;
    var nextOk = !next.slab_approximate && (next.slab || []).length;
    if (ownArea && (!nextOk || next.slab_area < 0.9 * ownArea)) return { slab: own, beams: next };
    return { slab: next, beams: next };
  }

  // People's fixes (quantity_plan_edit) on a copy of the model: drawn on the sheet, moved like the
  // plan was moved onto the site (plan.moved), added members kept apart so they show in their colour.
  function applyEdits(model, edits) {
    if (!edits || !edits.length) return model;
    model = JSON.parse(JSON.stringify(model));
    var byPlan = {};
    edits.forEach(function (e) { (byPlan[e.plan] = byPlan[e.plan] || []).push(e); });
    (model.buildings || []).forEach(function (b) {
      (b.plans || []).forEach(function (plan) {
        var list = plan && plan.id ? byPlan[plan.id] : null;
        if (!list) return;
        var move = plan.moved || { turn: 0, dx: 0, dy: 0 };
        function place(p) {
          var x = p[0], y = p[1];
          for (var k = 0; k < (move.turn || 0) % 4; k++) { var t = x; x = -y; y = t; }
          return [x + (move.dx || 0), y + (move.dy || 0)];
        }
        plan.user = plan.user || { walls: [], beams: [], cols: [], opens: [] };
        list.forEach(function (e) {
          if (e.kind === "column") {
            var c = place(e.c), w = e.w / 2, h = e.h / 2;
            var corners = [[-w, -h], [w, -h], [w, h], [-w, h]].map(function (d) {
              var q = place([e.c[0] + d[0], e.c[1] + d[1]]);
              return [q[0], q[1]];
            });
            if (e.op === "add") plan.user.cols.push(corners);
            else plan.cols = (plan.cols || []).filter(function (poly) {
              var cx = 0, cy = 0;
              poly.forEach(function (q) { cx += q[0]; cy += q[1]; });
              cx /= poly.length; cy /= poly.length;
              return Math.abs(cx - c[0]) > w + 0.1 || Math.abs(cy - c[1]) > h + 0.1;
            });
            return;
          }
          var a = place(e.a), z = place(e.b);
          if (e.kind === "opening") { plan.user.opens.push([a[0], a[1], z[0], z[1], e.t || 0.2, e.h || 2.1]); return; }
          var dx = z[0] - a[0], dy = z[1] - a[1], len = Math.hypot(dx, dy) || 1;
          var ux = dx / len, uy = dy / len, half = (e.kind === "beam" ? e.w : e.t) / 2;
          if (e.op === "add") {
            var nx = -uy * half, ny = ux * half;
            var faces = [[a[0] + nx, a[1] + ny, z[0] + nx, z[1] + ny], [a[0] - nx, a[1] - ny, z[0] - nx, z[1] - ny]];
            if (e.kind === "beam") plan.user.beams.push([a[0], a[1], z[0], z[1], e.w]);
            else faces.forEach(function (f) { plan.user.walls.push(f); });
            return;
          }
          // taken out: the drawn lines lying inside the member's strip
          function inside(x, y) {
            var t = (x - a[0]) * ux + (y - a[1]) * uy, off = Math.abs((x - a[0]) * uy - (y - a[1]) * ux);
            return t >= -0.15 && t <= len + 0.15 && off <= half + 0.12;
          }
          var key = e.kind === "beam" ? "beams" : "walls";
          plan[key] = (plan[key] || []).filter(function (l) { return !(inside(l[0], l[1]) && inside(l[2], l[3])); });
        });
      });
    });
    return model;
  }

  function slabBounds(plan) {
    var xs = [], ys = [];
    (plan.slab || []).forEach(function (r) { xs.push(r[0], r[2]); ys.push(r[1], r[3]); });
    (plan.slab_polygon || []).forEach(function (p) { xs.push(p[0]); ys.push(p[1]); });
    (plan.walls || []).forEach(function (w) { xs.push(w[0], w[2]); ys.push(w[1], w[3]); });
    if (!xs.length) return null;
    return [Math.min.apply(null, xs), Math.min.apply(null, ys), Math.max.apply(null, xs), Math.max.apply(null, ys)];
  }

  // ── solids from the plan's lines ──
  // Walls and beams are drawn as two face lines: facing lines a wall's (or beam's) width apart are
  // paired and the box between them is the member; what no line faces is a thin box on the line.
  function faceInfo(l, i) {
    var dx = l[2] - l[0], dy = l[3] - l[1], len = Math.hypot(dx, dy);
    if (!(len >= 0.05)) return null;
    var ux = dx / len, uy = dy / len;
    if (ux < -1e-9 || (ux <= 1e-9 && uy < 0)) { ux = -ux; uy = -uy; }
    var s0 = l[0] * ux + l[1] * uy, s1 = l[2] * ux + l[3] * uy;
    return { i: i, ux: ux, uy: uy, nx: -uy, ny: ux, len: len, ax: l[0], ay: l[1], bx: l[2], by: l[3],
             c: ((l[0] + l[2]) * -uy + (l[1] + l[3]) * ux) / 2, mx: (l[0] + l[2]) / 2, my: (l[1] + l[3]) / 2,
             s0: Math.min(s0, s1), s1: Math.max(s0, s1), deg: (Math.atan2(uy, ux) * 180 / Math.PI + 180) % 180, cover: [] };
  }
  // plan corners of the box s0..s1 along the line f, c0..c1 across it
  function quadOf(f, s0, s1, c0, c1) {
    return [[s0 * f.ux + c0 * f.nx, s0 * f.uy + c0 * f.ny], [s1 * f.ux + c0 * f.nx, s1 * f.uy + c0 * f.ny],
            [s1 * f.ux + c1 * f.nx, s1 * f.uy + c1 * f.ny], [s0 * f.ux + c1 * f.nx, s0 * f.uy + c1 * f.ny]];
  }
  function pairFaces(list, minT, maxT, looseT) {
    var faces = [], buckets = {}, reach = 0;
    (list || []).forEach(function (l, i) {
      var f = faceInfo(l, i);
      if (!f) return;
      faces.push(f);
      reach = Math.max(reach, Math.abs(f.mx), Math.abs(f.my));
      var k = Math.round(f.deg) % 180;
      (buckets[k] = buckets[k] || []).push(f);
    });
    // lines a degree or two apart measure their offsets on slightly different normals
    var slack = maxT + 0.04 * reach + 0.05;
    Object.keys(buckets).forEach(function (k) { buckets[k].sort(function (a, b) { return a.c - b.c; }); });
    function lower(sorted, value) {
      var lo = 0, hi = sorted.length;
      while (lo < hi) { var mid = (lo + hi) >> 1; if (sorted[mid].c < value) lo = mid + 1; else hi = mid; }
      return lo;
    }
    var seen = {}, boxes = [];
    faces.forEach(function (f) {
      var k = Math.round(f.deg) % 180, best = null;
      [k - 1, k, k + 1].forEach(function (b) {
        var sorted = buckets[(b + 180) % 180];
        if (!sorted) return;
        for (var j = lower(sorted, f.c - slack); j < sorted.length && sorted[j].c <= f.c + slack; j++) {
          var g = sorted[j];
          if (g === f) continue;
          var da = Math.abs(f.deg - g.deg);
          if (Math.min(da, 180 - da) > 2) continue;
          var d = g.mx * f.nx + g.my * f.ny - f.c, ad = Math.abs(d);
          if (ad < minT || ad > maxT) continue;
          var p0 = g.ax * f.ux + g.ay * f.uy, p1 = g.bx * f.ux + g.by * f.uy;
          var o0 = Math.max(f.s0, Math.min(p0, p1)), o1 = Math.min(f.s1, Math.max(p0, p1));
          if (o1 - o0 < Math.min(0.1, 0.5 * Math.min(f.len, g.len))) continue;
          if (!best || ad < best.ad - 0.005 || (Math.abs(ad - best.ad) <= 0.005 && o1 - o0 > best.o1 - best.o0)) {
            best = { g: g, d: d, ad: ad, o0: o0, o1: o1 };
          }
        }
      });
      if (!best) return;
      var g = best.g, key = Math.min(f.i, g.i) + "_" + Math.max(f.i, g.i);
      if (seen[key]) return;
      seen[key] = 1;
      boxes.push({ quad: quadOf(f, best.o0, best.o1, f.c, f.c + best.d), t: best.ad, len: best.o1 - best.o0,
                   u: [f.ux, f.uy], n: [f.nx * Math.sign(best.d), f.ny * Math.sign(best.d)], a: [best.o0 * f.ux + f.c * f.nx, best.o0 * f.uy + f.c * f.ny] });
      f.cover.push([best.o0, best.o1]);
      var q0 = (best.o0 * f.ux + f.c * f.nx) * g.ux + (best.o0 * f.uy + f.c * f.ny) * g.uy;
      var q1 = (best.o1 * f.ux + f.c * f.nx) * g.ux + (best.o1 * f.uy + f.c * f.ny) * g.uy;
      g.cover.push([Math.min(q0, q1), Math.max(q0, q1)]);
    });
    var loose = [];
    faces.forEach(function (f) {
      f.cover.sort(function (a, b) { return a[0] - b[0]; });
      var at = f.s0;
      f.cover.concat([[f.s1, f.s1]]).forEach(function (r) {
        if (r[0] - at >= 0.12) {
          loose.push({ quad: quadOf(f, at, r[0], f.c - looseT / 2, f.c + looseT / 2), t: looseT, len: r[0] - at, loose: true,
                       u: [f.ux, f.uy], n: [f.nx, f.ny], a: [at * f.ux + (f.c - looseT / 2) * f.nx, at * f.uy + (f.c - looseT / 2) * f.ny] });
        }
        at = Math.max(at, r[1]);
      });
    });
    return { boxes: boxes, loose: loose };
  }
  // the parts of the slab rectangles' edges no other rectangle shares: the slab's outline, each
  // piece with its outward normal [x0, y0, x1, y1, nx, ny]
  function rectOutline(rects) {
    var out = [], eps = 0.02;
    function cut(range, cuts) {
      var parts = [range];
      cuts.forEach(function (c) {
        var next = [];
        parts.forEach(function (p) {
          if (c[1] <= p[0] + eps || c[0] >= p[1] - eps) { next.push(p); return; }
          if (c[0] > p[0] + eps) next.push([p[0], c[0]]);
          if (c[1] < p[1] - eps) next.push([c[1], p[1]]);
        });
        parts = next;
      });
      return parts.filter(function (p) { return p[1] - p[0] > eps; });
    }
    (rects || []).forEach(function (r, i) {
      var sides = [
        { at: r[1], range: [r[0], r[2]], axis: "y", n: [0, -1], other: 3 }, { at: r[3], range: [r[0], r[2]], axis: "y", n: [0, 1], other: 1 },
        { at: r[0], range: [r[1], r[3]], axis: "x", n: [-1, 0], other: 2 }, { at: r[2], range: [r[1], r[3]], axis: "x", n: [1, 0], other: 0 }];
      sides.forEach(function (side) {
        var cuts = [];
        rects.forEach(function (q, j) {
          if (j === i || Math.abs(q[side.other] - side.at) > eps) return;
          cuts.push(side.axis === "y" ? [q[0], q[2]] : [q[1], q[3]]);
        });
        cut(side.range, cuts).forEach(function (p) {
          if (side.axis === "y") out.push([p[0], side.at, p[1], side.at, side.n[0], side.n[1]]);
          else out.push([side.at, p[0], side.at, p[1], side.n[0], side.n[1]]);
        });
      });
    });
    return out;
  }
  // a polygon whose edges cross (a slab outline read badly) is drawn as its convex hull
  function simplePolygon(points) {
    var n = points.length;
    function cross(o, a, b) { return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]); }
    function hits(a, b, c, d) {
      return cross(a, b, c) * cross(a, b, d) < 0 && cross(c, d, a) * cross(c, d, b) < 0;
    }
    var bad = false;
    for (var i = 0; i < n && !bad; i++) {
      for (var j = i + 2; j < n; j++) {
        if (i === 0 && j === n - 1) continue;
        if (hits(points[i], points[(i + 1) % n], points[j], points[(j + 1) % n])) { bad = true; break; }
      }
    }
    if (!bad) return points;
    var sorted = points.slice().sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; }), lowerHull = [], upperHull = [];
    sorted.forEach(function (p) {
      while (lowerHull.length >= 2 && cross(lowerHull[lowerHull.length - 2], lowerHull[lowerHull.length - 1], p) <= 0) lowerHull.pop();
      lowerHull.push(p);
    });
    sorted.slice().reverse().forEach(function (p) {
      while (upperHull.length >= 2 && cross(upperHull[upperHull.length - 2], upperHull[upperHull.length - 1], p) <= 0) upperHull.pop();
      upperHull.push(p);
    });
    return lowerHull.slice(0, -1).concat(upperHull.slice(0, -1));
  }
  // a prism over plan corners (plan y → -z): caps and sides, and its edges as lines
  function addPrism(out, corners, y0, y1, opts) {
    opts = opts || {};
    var p = corners.map(function (q) { return [q[0], -q[1]]; }), n = p.length, i;
    if (opts.caps !== false) {
      var tris = n === 4 ? [[0, 1, 2], [0, 2, 3]] : (window.THREE ? window.THREE.ShapeUtils.triangulateShape(
        p.map(function (q) { return new window.THREE.Vector2(q[0], q[1]); }), []) : []);
      [y0, y1].forEach(function (y, k) {
        if ((k === 0 && opts.bottom === false) || (k === 1 && opts.top === false)) return;
        tris.forEach(function (t) { out.push(p[t[0]][0], y, p[t[0]][1], p[t[1]][0], y, p[t[1]][1], p[t[2]][0], y, p[t[2]][1]); });
      });
    }
    if (opts.sides !== false) {
      for (i = 0; i < n; i++) addQuad(out, p[i][0], p[i][1], p[(i + 1) % n][0], p[(i + 1) % n][1], y0, y1);
    }
    if (opts.edges) {
      var e = opts.edges;
      for (i = 0; i < n; i++) {
        var a = p[i], b = p[(i + 1) % n];
        if (opts.edgeVertical !== false) e.push(a[0], y0, a[1], a[0], y1, a[1]);
        if (opts.edgeTop !== false) e.push(a[0], y1, a[1], b[0], y1, b[1]);
        if (opts.edgeBottom) e.push(a[0], y0, a[1], b[0], y0, b[1]);
      }
    }
  }
  function segDistance(px, py, l) {
    var dx = l[2] - l[0], dy = l[3] - l[1], len2 = dx * dx + dy * dy;
    var t = len2 ? Math.max(0, Math.min(1, ((px - l[0]) * dx + (py - l[1]) * dy) / len2)) : 0;
    return Math.hypot(px - (l[0] + dx * t), py - (l[1] + dy * t));
  }
  // ── the slab as outline loops ──
  // The slab is read as raster strips 0.15 m tall, so a slanted edge comes as a staircase of tiny
  // steps (jagged slab sides, a comb of parapet pieces). The strips' outline is chained into loops
  // (solid on the left: outer loops counter-clockwise, holes clockwise) and simplified back to
  // straight lines; the loops give the slab's top and bottom, its sides and the roof edge.
  var SLAB_EPS = 0.2;  // a step smaller than this (about one strip) is the raster, not the drawing
  function chainLoops(edges) {
    function key(x, y) { return Math.round(x * 200) + "," + Math.round(y * 200); }
    var starts = {}, list = [];
    edges.forEach(function (e) {
      var ax = e[0], ay = e[1], bx = e[2], by = e[3];
      if ((by - ay) * e[4] - (bx - ax) * e[5] < 0) { var tx = ax, ty = ay; ax = bx; ay = by; bx = tx; by = ty; }
      var d = { a: [ax, ay], b: [bx, by], used: false };
      list.push(d);
      (starts[key(ax, ay)] = starts[key(ax, ay)] || []).push(d);
    });
    var loops = [];
    list.forEach(function (first) {
      if (first.used) return;
      var pts = [], cur = first, guard = 0;
      while (cur && !cur.used && guard++ < 200000) {
        cur.used = true;
        pts.push(cur.a);
        var next = (starts[key(cur.b[0], cur.b[1])] || []).filter(function (d) { return !d.used; });
        if (next.length > 1) {  // two pieces of slab touching at a corner: the sharpest right turn keeps each loop simple
          var dx = cur.b[0] - cur.a[0], dy = cur.b[1] - cur.a[1];
          next.sort(function (p, q) {
            function turn(d) { var ex = d.b[0] - d.a[0], ey = d.b[1] - d.a[1]; return Math.atan2(dx * ey - dy * ex, dx * ex + dy * ey); }
            return turn(p) - turn(q);
          });
        }
        cur = next[0];
      }
      if (pts.length >= 3) loops.push(pts);
    });
    return loops;
  }
  function loopArea(pts) {
    var a = 0;
    for (var i = 0; i < pts.length; i++) { var p = pts[i], q = pts[(i + 1) % pts.length]; a += p[0] * q[1] - q[0] * p[1]; }
    return a / 2;
  }
  // Douglas–Peucker on an open run (iterative: a parking outline has thousands of points)
  function simplifyRun(pts, eps) {
    if (pts.length < 3) return pts.slice();
    var keep = new Array(pts.length), stack = [[0, pts.length - 1]];
    keep[0] = keep[pts.length - 1] = true;
    while (stack.length) {
      var r = stack.pop(), a = pts[r[0]], b = pts[r[1]], best = -1, at = -1;
      var dx = b[0] - a[0], dy = b[1] - a[1], len = Math.hypot(dx, dy);
      for (var i = r[0] + 1; i < r[1]; i++) {
        var p = pts[i];
        var d = len > 1e-9 ? Math.abs((p[0] - a[0]) * dy - (p[1] - a[1]) * dx) / len : Math.hypot(p[0] - a[0], p[1] - a[1]);
        if (d > best) { best = d; at = i; }
      }
      if (best > eps) { keep[at] = true; stack.push([r[0], at], [at, r[1]]); }
    }
    return pts.filter(function (p, i) { return keep[i]; });
  }
  function simplifyLoop(pts, eps) {
    if (pts.length < 4) return pts;
    var far = 0, best = -1;
    pts.forEach(function (p, i) { var d = Math.hypot(p[0] - pts[0][0], p[1] - pts[0][1]); if (d > best) { best = d; far = i; } });
    var a = simplifyRun(pts.slice(0, far + 1), eps), b = simplifyRun(pts.slice(far).concat([pts[0]]), eps);
    var out = a.slice(0, -1).concat(b.slice(0, -1));
    return out.length >= 3 ? out : pts;
  }
  function inLoop(pts, x, y) {
    var inside = false;
    for (var i = 0, j = pts.length - 1; i < pts.length; j = i++) {
      var a = pts[i], b = pts[j];
      if ((a[1] > y) !== (b[1] > y) && x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]) inside = !inside;
    }
    return inside;
  }
  // the slab's shapes: outer loops with their holes, simplified
  function slabShapes(plan) {
    if (plan._shapes) return plan._shapes;
    var loops = chainLoops(rectOutline(plan.slab || [])).map(function (l) { return simplifyLoop(l, SLAB_EPS); })
      .filter(function (l) { return l.length >= 3 && Math.abs(loopArea(l)) > 0.05; });
    var shapes = [];
    loops.filter(function (l) { return loopArea(l) > 0; }).forEach(function (l) { shapes.push({ outer: l, holes: [], area: loopArea(l) }); });
    shapes.sort(function (a, b) { return a.area - b.area; });  // a hole goes to the smallest outer round it
    loops.filter(function (l) { return loopArea(l) < 0; }).forEach(function (h) {
      var host = shapes.filter(function (s) { return inLoop(s.outer, h[0][0], h[0][1]); })[0];
      if (host) host.holes.push(h);
    });
    plan._shapes = shapes;
    return shapes;
  }
  function insideRects(rects, x, y, pad) {
    pad = pad || 1e-6;
    for (var i = 0; i < rects.length; i++) {
      var r = rects[i];
      if (r[0] - pad <= x && x <= r[2] + pad && r[1] - pad <= y && y <= r[3] + pad) return true;
    }
    return false;
  }
  // the slab top and bottom (triangulated with holes), its sides and its edge lines
  function addSlab(out, edges, plan, y0, y1) {
    var THREE = window.THREE, shapes = slabShapes(plan), done = false;
    try {
      shapes.forEach(function (s) {
        var contour = s.outer.map(function (p) { return new THREE.Vector2(p[0], p[1]); });
        var holes = s.holes.map(function (h) { return h.map(function (p) { return new THREE.Vector2(p[0], p[1]); }); });
        var all = s.outer.concat.apply(s.outer, s.holes);
        var tris = THREE.ShapeUtils.triangulateShape(contour, holes);
        if (!tris.length) throw new Error("no triangles");
        [y0, y1].forEach(function (y) {
          tris.forEach(function (t) {
            out.push(all[t[0]][0], y, -all[t[0]][1], all[t[1]][0], y, -all[t[1]][1], all[t[2]][0], y, -all[t[2]][1]);
          });
        });
        [s.outer].concat(s.holes).forEach(function (l) {
          for (var i = 0; i < l.length; i++) {
            var a = l[i], b = l[(i + 1) % l.length];
            addQuad(out, a[0], -a[1], b[0], -b[1], y0, y1);
            edges.push(a[0], y1, -a[1], b[0], y1, -b[1], a[0], y0, -a[1], b[0], y0, -b[1]);
          }
        });
      });
      done = shapes.length > 0;
    } catch (err) { done = false; }
    if (done) return;
    // a loop the triangulation cannot take: the strips themselves
    (plan.slab || []).forEach(function (r) { addPrism(out, [[r[0], r[1]], [r[2], r[1]], [r[2], r[3]], [r[0], r[3]]], y0, y1, { sides: false }); });
    rectOutline(plan.slab || []).forEach(function (e) {
      addQuad(out, e[0], -e[1], e[2], -e[3], y0, y1);
      edges.push(e[0], y1, -e[1], e[2], y1, -e[3], e[0], y0, -e[1], e[2], y0, -e[3]);
    });
  }
  // a parking deck's roof slab stops at the towers standing in it (their basement storey goes on up
  // to their ground floor): what the towers' ground-floor slabs cover is cut out, as the takeoff
  // leaves the towers' parts out of the parking's roof slab. towers: [{rects, c, s}], each tower's
  // ground-floor slab in its own frame and its spin (a deck point p is at spin⁻¹(p) in the tower)
  function deckSlab(plan, towers) {
    if (!towers.length || !(plan.slab || []).length) return plan;
    if (plan._deck) return plan._deck;
    var parts = cutRows(plan.slab, towers);
    plan._deck = !parts.taken.length ? plan : { slab: parts.rest, measure: plan.measure, id: plan.id, slab_area: plan.slab_area };
    return plan._deck;
  }
  // the x span of the line y = yc inside a convex outline, or null
  function across(poly, yc) {
    var lo = Infinity, hi = -Infinity;
    poly.forEach(function (a, i) {
      var b = poly[(i + 1) % poly.length];
      if ((a[1] > yc) === (b[1] > yc)) return;
      var x = a[0] + (b[0] - a[0]) * (yc - a[1]) / (b[1] - a[1]);
      lo = Math.min(lo, x); hi = Math.max(hi, x);
    });
    return hi > lo ? [lo, hi] : null;
  }
  // the rows of a slab [x0, y0, x1, y1] parted at the towers ({rects, c, s} as above, or {poly}, a
  // convex outline on the site): {rest: outside them, taken: inside them}
  function cutRows(rows, towers) {
    // the x span of the line y = yc inside a tower rect (in the tower's frame px = x·c + y·s,
    // py = -x·s + y·c), or null
    function span(t, r, yc) {
      var lo = -Infinity, hi = Infinity;
      [[t.c, yc * t.s, r[0], r[2]], [-t.s, yc * t.c, r[1], r[3]]].forEach(function (k) {
        var a = k[0], b = k[1], min = k[2] - 0.05, max = k[3] + 0.05;  // a·x + b within [min, max]
        if (Math.abs(a) < 1e-9) { if (b < min || b > max) { lo = 1; hi = 0; } return; }
        var u = (min - b) / a, v = (max - b) / a;
        lo = Math.max(lo, Math.min(u, v)); hi = Math.min(hi, Math.max(u, v));
      });
      return hi > lo ? [lo, hi] : null;
    }
    var rects = [], taken = [], zero = rows.length ? rows[0][0] : 0, step = rows.length ? (rows[0][3] - rows[0][1]) / 3 : 0;
    if (!(step > 0.02 && step < 0.2)) step = 0.05;
    // the cuts keep to the slab's own grid: a slanting tower would leave steps too small for the outline to follow
    function snap(x) { return zero + Math.round((x - zero) / step) * step; }
    rows.forEach(function (r) {
      var yc = (r[1] + r[3]) / 2, holes = [];
      towers.forEach(function (t) {
        (t.poly ? [t.poly] : t.rects).forEach(function (tr) { var sp = t.poly ? across(tr, yc) : span(t, tr, yc); if (sp && sp[1] > r[0] && sp[0] < r[2]) holes.push([snap(sp[0]), snap(sp[1])]); });
      });
      if (!holes.length) { rects.push(r); return; }
      holes.sort(function (a, b) { return a[0] - b[0]; });
      var x = r[0], last = null;
      holes.forEach(function (h) {
        var from = Math.max(x, h[0]), to = Math.min(h[1], r[2]);
        if (h[0] - x > 0.05) rects.push([x, r[1], Math.min(h[0], r[2]), r[3]]);
        if (to > from) {
          if (last && from - last[2] <= 0.05) last[2] = to;
          else taken.push(last = [from, r[1], to, r[3]]);
        }
        x = Math.max(x, h[1]);
      });
      if (r[2] - x > 0.05) rects.push([x, r[1], r[2], r[3]]);
    });
    return { rest: rects, taken: taken };
  }
  // is a plan point under the slab drawn from this plan (its strips, else its approximate outline)?
  // null when the plan has neither
  function underSlab(slabPlan) {
    var rects = (slabPlan && slabPlan.slab) || [];
    if (rects.length) return function (x, y) { return insideRects(rects, x, y, 0.08); };
    var poly = slabPlan && slabPlan.slab_polygon && slabPlan.slab_polygon.length >= 3 ? simplePolygon(slabPlan.slab_polygon) : null;
    if (poly) return function (x, y) { return inLoop(poly, x, y); };
    return null;
  }
  // a beam is drawn where a slab is drawn over it: a tower's ground-floor sheet also draws the
  // parking deck's beams round the tower, and those belong to the deck (drawn with the parking).
  // A beam kept runs only as far as the slab over it: one end out in the open air (a deck girder
  // the sheet draws on past the tower's edge) is cut back to the slab edge
  function beamsUnder(beams, slabPlan) {
    var under = underSlab(slabPlan);
    if (!under) return beams;  // nothing to tell by: every beam, as before
    var out = [];
    beams.forEach(function (b) {
      var off = b.t / 2 + 0.3;
      function covered(s) {
        var cx = b.a[0] + b.u[0] * s + b.n[0] * b.t / 2, cy = b.a[1] + b.u[1] * s + b.n[1] * b.t / 2;
        return under(cx, cy) || under(cx + b.n[0] * off, cy + b.n[1] * off) || under(cx - b.n[0] * off, cy - b.n[1] * off);
      }
      var hits = 0;
      for (var k = 0; k < 5; k++) if (covered(b.len * (k + 0.5) / 5)) hits += 1;
      if (hits < 3) return;
      // the ends: the first and the last stretch of about 0.25 m under the slab
      var n = Math.max(5, Math.ceil(b.len / 0.25)), first = -1, last = -1;
      for (var j = 0; j < n; j++) if (covered(b.len * (j + 0.5) / n)) { if (first < 0) first = j; last = j; }
      var s0 = first * b.len / n, s1 = (last + 1) * b.len / n;
      if (s0 < 0.3) s0 = 0;  // a short miss at a support stays: the beam reaches its column
      if (b.len - s1 < 0.3) s1 = b.len;
      if (s0 === 0 && s1 === b.len) { out.push(b); return; }
      var a = [b.a[0] + b.u[0] * s0, b.a[1] + b.u[1] * s0], len = s1 - s0;
      var e = [a[0] + b.u[0] * len, a[1] + b.u[1] * len], nt = [b.n[0] * b.t, b.n[1] * b.t];
      out.push(Object.assign({}, b, { a: a, len: len, cut: true,
        quad: [a, e, [e[0] + nt[0], e[1] + nt[1]], [a[0] + nt[0], a[1] + nt[1]]] }));
    });
    return out;
  }
  function inQuad(q, x, y) {
    var sign = 0;
    for (var i = 0; i < q.length; i++) {
      var a = q[i], b = q[(i + 1) % q.length], c = (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]);
      if (Math.abs(c) < 1e-9) continue;
      if (!sign) sign = c > 0 ? 1 : -1;
      else if ((c > 0 ? 1 : -1) !== sign) return false;
    }
    return true;
  }
  // The outer openings for the lintel, sill and glass: the server's (plan.gaps), else — a model saved
  // before it sent them — the breaks between outer face lines on one line that a wall does not cross.
  var GAP = [0.5, 4.0];
  function gapsOf(plan) {
    if (plan.gaps) return plan.gaps;
    if (plan._gaps) return plan._gaps;
    var out = [], rects = plan.slab || [];
    plan._gaps = out;
    if (!rects.length) return out;
    var boxes = solidsOf(plan).walls, groups = {};
    (plan.walls || []).forEach(function (w, i) {
      if (!w[4]) return;
      var f = faceInfo(w, i);
      if (!f) return;
      var k = (Math.round(f.deg) % 180) + "|" + Math.round(f.c / 0.05);
      (groups[k] = groups[k] || []).push(f);
    });
    function wallAt(x, y) { for (var i = 0; i < boxes.length; i++) if (inQuad(boxes[i].quad, x, y)) return boxes[i]; return null; }
    Object.keys(groups).forEach(function (k) {
      var list = groups[k].sort(function (a, b) { return a.s0 - b.s0; }), end = list[0].s1, f = list[0];
      for (var i = 1; i < list.length; i++) {
        var g = list[i], gap = g.s0 - end;
        if (gap >= GAP[0] && gap <= GAP[1]) {
          var c = (f.c + g.c) / 2, sm = (end + g.s0) / 2;
          var mx = sm * f.ux + c * f.nx, my = sm * f.uy + c * f.ny;
          var plus = insideRects(rects, mx + f.nx * 0.4, my + f.ny * 0.4), minus = insideRects(rects, mx - f.nx * 0.4, my - f.ny * 0.4);
          if (plus !== minus) {
            var nx = plus ? f.nx : -f.nx, ny = plus ? f.ny : -f.ny;
            if (!wallAt(mx + nx * 0.1, my + ny * 0.1)) {  // a wall across the break: not an opening
              var side = wallAt((end - 0.1) * f.ux + c * f.nx + nx * 0.05, (end - 0.1) * f.uy + c * f.ny + ny * 0.05) ||
                         wallAt((g.s0 + 0.1) * f.ux + c * f.nx + nx * 0.05, (g.s0 + 0.1) * f.uy + c * f.ny + ny * 0.05);
              out.push([end * f.ux + c * f.nx, end * f.uy + c * f.ny, g.s0 * f.ux + c * f.nx, g.s0 * f.uy + c * f.ny,
                        side && !side.loose ? side.t : 0.2, nx, ny]);
            }
          }
        }
        if (g.s1 > end) { end = g.s1; f = g; }
      }
    });
    return out;
  }

  // what one plan gives every storey drawn from it, worked out once
  function solidsOf(plan) {
    if (plan._solids) return plan._solids;
    var walls = pairFaces(plan.walls, WALL_T[0], WALL_T[1], LOOSE_T);
    var beams = pairFaces(plan.beams, BEAM_W[0], BEAM_W[1], 0.3);
    beams = beams.boxes.concat(beams.loose);
    beams.forEach(function (bm, i) { bm.id = i; });  // the depth of each beam is kept by its place in this list
    plan._solids = { walls: walls.boxes.concat(walls.loose), beams: beams,
                     outline: (plan.slab || []).length ? rectOutline(plan.slab) : [] };
    return plan._solids;
  }
  // the roof edge where nothing stands on it: the parapet runs there
  function parapetEdges(slabPlan, abovePlan) {
    var rects = slabPlan.slab || [], walls = (abovePlan && abovePlan.walls) || [], out = [];
    function inside(x, y) { return insideRects(rects, x, y); }
    // the simplified loops' edges (straight along a slanted wing), each with its outward normal
    var loopEdges = [];
    slabShapes(slabPlan).forEach(function (s) {
      [s.outer].concat(s.holes).forEach(function (l) {
        for (var i = 0; i < l.length; i++) {
          var a = l[i], b = l[(i + 1) % l.length], len = Math.hypot(b[0] - a[0], b[1] - a[1]);
          if (len < 0.05) continue;
          loopEdges.push([a[0], a[1], b[0], b[1], (b[1] - a[1]) / len, -(b[0] - a[0]) / len]);
        }
      });
    });
    // only the edges facing the open air (a light well or a recess faces the slab again within 25 m)
    var edges = loopEdges.filter(function (e) {
      var mx = (e[0] + e[2]) / 2, my = (e[1] + e[3]) / 2;
      for (var d = 0.3; d < 25; d += 0.5) if (inside(mx + e[4] * d, my + e[5] * d)) return false;
      return true;
    });
    edges.forEach(function (e) {
      var len = Math.hypot(e[2] - e[0], e[3] - e[1]), n = Math.max(1, Math.round(len / 0.25)), run = null;
      for (var k = 0; k <= n; k++) {
        var t = k / n, x = e[0] + (e[2] - e[0]) * t, y = e[1] + (e[3] - e[1]) * t;
        var free = !walls.some(function (w) { return segDistance(x, y, w) < 0.5; });
        if (free && !run) run = [x, y];
        if ((!free || k === n) && run) {
          var ex = free ? x : x - (e[2] - e[0]) / n, ey = free ? y : y - (e[3] - e[1]) / n;
          if (Math.hypot(ex - run[0], ey - run[1]) >= 0.3) out.push([run[0], run[1], ex, ey, e[4], e[5]]);
          run = null;
        }
      }
    });
    return out;
  }

  // the controller stays the same object when the model is drawn again with new fixes
  function mount(container, model, options) {
    options = options || {};
    var inner = mountOnce(container, model, options);
    var outer = {};
    Object.keys(inner).forEach(function (name) {
      outer[name] = function () { return inner[name].apply(null, arguments); };
    });
    outer.setBeamSizes = function (takeoff) {
      var sizes = takeoff && takeoff.buildings ? beamSizesOf(takeoff) : (takeoff || {});
      var keep = inner.getState();
      inner.dispose();
      options = Object.assign({}, options, { beamSizes: sizes });
      inner = mountOnce(container, model, options);
      inner.restore(keep);
    };
    outer.setEdits = function (edits) {
      var keep = inner.getState();
      inner.dispose();
      options = Object.assign({}, options, { edits: edits });
      inner = mountOnce(container, model, options);
      inner.restore(keep);
    };
    // the drawings were read again (lines erased or brought back): the new model, same view
    outer.setModel = function (next) {
      if (!next || !next.buildings || !next.buildings.length) return;
      var keep = inner.getState();
      inner.dispose();
      model = next;
      inner = mountOnce(container, model, options);
      inner.restore(keep);
    };
    return outer;
  }

  function mountOnce(container, model, options) {
    var THREE = window.THREE;
    model = applyEdits(model, options.edits);
    var width = container.clientWidth || 800, height = container.clientHeight || 480;
    var renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
    // sharp on a phone's 3x screen, within a pixel budget a phone's GPU keeps up with
    function pixelRatio(w, h) {
      var pr = Math.min(window.devicePixelRatio || 1, 3);
      while (pr > 1 && w * h * pr * pr > 6.5e6) pr -= 0.25;
      return pr;
    }
    renderer.setPixelRatio(pixelRatio(width, height));
    renderer.setSize(width, height);
    renderer.outputEncoding = THREE.sRGBEncoding;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    container.appendChild(renderer.domElement);
    renderer.localClippingEnabled = true;
    var scene = new THREE.Scene();
    var perspective = new THREE.PerspectiveCamera(38, width / height, 0.5, 5000);
    var orthographic = new THREE.OrthographicCamera(-50, 50, 50, -50, -5000, 5000);
    var camera = perspective;
    var clipPlanes = [];  // section planes, shared by every material
    // a soft sky, a warm sun that casts the shadows and a cool fill from the other side
    scene.add(new THREE.HemisphereLight(0xeef2f7, 0x4b443c, 0.5));
    var sun = new THREE.DirectionalLight(0xfff1da, 0.9);
    sun.position.set(60, 120, 40);
    sun.castShadow = true;
    var bigShadow = (renderer.capabilities.maxTextureSize || 0) >= 4096 && (window.devicePixelRatio || 1) <= 2 && width >= 900;
    sun.shadow.mapSize.set(bigShadow ? 4096 : 2048, bigShadow ? 4096 : 2048);
    sun.shadow.bias = -0.0002;
    sun.shadow.normalBias = 0.05;  // set to the shadow map's cell by aimSun: no speckled shadow acne on the slabs
    scene.add(sun);
    scene.add(sun.target);
    var fill = new THREE.DirectionalLight(0xc7d7f0, 0.28);
    fill.position.set(-80, 50, -70);
    scene.add(fill);

    var buildings = [];
    function boundsOf(b) {
      var bounds = null;
      b.levels.forEach(function (l) {
        var bb = slabBounds(b.plans[l.plan]);
        if (!bb) return;
        bounds = bounds ? [Math.min(bounds[0], bb[0]), Math.min(bounds[1], bb[1]), Math.max(bounds[2], bb[2]), Math.max(bounds[3], bb[3])] : bb;
      });
      return bounds;
    }
    function placed(b) { return !!(b.site && b.site.placed); }
    // the towers standing on each parking deck: their ground-floor slab and spin, to cut out of the deck
    function towersOn(host) {
      return (model.buildings || []).filter(function (t) {
        return t !== host && placed(t) && t.site.on === host.name && t.kind !== "parking";
      }).map(function (t) {
        var ground = t.levels.filter(function (l) { return l.key === "1"; })[0] ||
                     t.levels.filter(function (l) { return /^\d+$/.test(l.key || ""); })[0];
        var gp = ground ? t.plans[ground.plan] : null, deg = spinOf(t) * Math.PI / 180;
        return { rects: (gp && gp.slab) || [], c: Math.cos(deg), s: Math.sin(deg) };
      }).filter(function (t) { return t.rects.length; });
    }
    // a placed tower may stand turned a few degrees on the parking (site.spin, about the plan origin)
    function spinOf(b) { return placed(b) ? Number((b.site && b.site.spin) || 0) : 0; }
    function spunBox(bb, deg) {
      if (!bb || !deg) return bb;
      var c = Math.cos(deg * Math.PI / 180), s = Math.sin(deg * Math.PI / 180), xs = [], ys = [];
      [[bb[0], bb[1]], [bb[2], bb[1]], [bb[2], bb[3]], [bb[0], bb[3]]].forEach(function (p) {
        xs.push(p[0] * c - p[1] * s); ys.push(p[0] * s + p[1] * c);
      });
      return [Math.min.apply(null, xs), Math.min.apply(null, ys), Math.max.apply(null, xs), Math.max.apply(null, ys)];
    }
    var siteBounds = null;
    (model.buildings || []).forEach(function (b) {
      var bb = placed(b) ? spunBox(boundsOf(b), spinOf(b)) : null;
      if (bb) siteBounds = siteBounds ? [Math.min(siteBounds[0], bb[0]), Math.min(siteBounds[1], bb[1]),
                                          Math.max(siteBounds[2], bb[2]), Math.max(siteBounds[3], bb[3])] : bb;
    });
    var offset = siteBounds ? siteBounds[2] - siteBounds[0] + 24 : 0;
    var parapetH = Number(options.parapetHeight) || PARAPET.h;
    function rectCorners(r) { return [[r[0], r[1]], [r[2], r[1]], [r[2], r[3]], [r[0], r[3]]]; }
    (model.buildings || []).forEach(function (b) {
      var bounds = boundsOf(b);
      if (!bounds) return;
      var outer = new THREE.Group(), group = new THREE.Group();
      var lift = (b.site && b.site.lift) || 0, spin = spinOf(b);
      if (placed(b) && siteBounds) {
        outer.position.set(-siteBounds[0], lift, siteBounds[3]); // the parking's plan; plan y → -z
        group.rotation.y = spin * Math.PI / 180;
      } else {
        outer.position.set(offset - bounds[0], lift, bounds[3]); // beside the site, the plan's top edge at z = 0
        offset += (bounds[2] - bounds[0]) + 18;
      }
      outer.add(group);
      scene.add(outer);
      var entry = { name: b.name, data: b, group: group, outer: outer, spin: spin, levels: [], bounds: bounds, lift: lift,
                    kind: b.kind || "", placed: placed(b) };
      var wallColor = b.kind === "parking" ? COLOR.parkingWall : (b.kind === "facility" ? COLOR.facilityWall : COLOR.wall);
      var colColor = b.kind === "parking" ? COLOR.parkingCol : (b.kind === "facility" ? COLOR.facilityCol : COLOR.col);
      b.levels.forEach(function (level, index) {
        var plan = b.plans[level.plan];
        var above = topPlans(b, index);
        var slabPlan = above ? above.slab : null;
        var nextPlan = index + 1 < b.levels.length ? b.plans[b.levels[index + 1].plan] : null;
        var t = slabThickness(level);
        var top = level.elev + level.height, under = top - t;
        var basement = level.key.charAt(0) === "B";
        var walls = [], cols = [], slab = [], beams = [], glass = [], edges = [], beamEdges = [];
        // walls: the box between each wall's two faces
        solidsOf(plan).walls.forEach(function (w) { addPrism(walls, w.quad, level.elev, under, { edges: edges, edgeTop: false }); });
        // the outer openings: the wall over the head (and under the sill) is concrete, like the takeoff
        // counts it; the glass between
        if (!basement) {
          var openingH = Number(level.opening_height || options.openingHeight) || 1.8;
          var head = Math.min(under - level.elev, Math.max(openingH, HEAD_MIN)), sill = Math.max(0, head - openingH);
          gapsOf(plan).forEach(function (g) {
            var nx = g[5] || 0, ny = g[6] || 0, d = g[4] || 0.2;
            var quad = [[g[0], g[1]], [g[2], g[3]], [g[2] + nx * d, g[3] + ny * d], [g[0] + nx * d, g[1] + ny * d]];
            if (under - (level.elev + head) > 0.02) addPrism(walls, quad, level.elev + head, under, { edges: edges, edgeTop: false, edgeBottom: true });
            if (sill > 0.05) addPrism(walls, quad, level.elev, level.elev + sill, { edges: edges });
            addQuad(glass, g[0] + nx * d / 2, -(g[1] + ny * d / 2), g[2] + nx * d / 2, -(g[3] + ny * d / 2), level.elev + sill, level.elev + head);
          });
        }
        (plan.cols || []).forEach(function (c) { if (c.length >= 3) addPrism(cols, c, level.elev, under, { edges: edges, edgeTop: false }); });
        // a tower storey taller than the parking's (its ground floor above the deck roof): the walls it
        // left to the parking go on from the parking's roof up to its ground floor (quantity_site._once)
        if (plan.rise && level.elev + (plan.rise.from || 0) < under - 0.05) {
          var riseFrom = level.elev + (plan.rise.from || 0);
          solidsOf(plan.rise).walls.forEach(function (w) { addPrism(walls, w.quad, riseFrom, under, { edges: edges, edgeTop: false }); });
          (plan.rise.cols || []).forEach(function (c) { if (c.length >= 3) addPrism(cols, c, riseFrom, under, { edges: edges, edgeTop: false }); });
        }
        if (slabPlan && b.kind === "parking" && nextPlan && slabPlan === plan && !/^B/.test(b.levels[index + 1].key || "")) {
          slabPlan = deckSlab(plan, towersOn(b));
        }
        // the slab on top: its outline loops (straight along slanted wings), top, bottom and sides
        function slabOf(source, y0, y1) { if ((source.slab || []).length) addSlab(slab, edges, source, y0, y1); }
        if (slabPlan) slabOf(slabPlan, under, top);
        if (index === 0 && (plan.slab || []).length) slabOf(plan, level.elev - t, level.elev);
        // the top storey (a penthouse) under its own roof when the plan is a small part of the storey
        // below; not a parking's roof sheet: that is the deck itself, drawn on the storey below
        var ownRoof = false;
        if (!nextPlan && index > 0 && (plan.slab || []).length && b.kind !== "parking") {
          var below = b.plans[b.levels[index - 1].plan];
          if ((plan.slab_area || 0) < 0.6 * ((below && below.slab_area) || 0)) { slabOf(plan, under, top); ownRoof = true; }
        }
        if (above) {
          beamsUnder(solidsOf(above.beams).beams, slabPlan).forEach(function (bm) {
            var drop = beamDrop(options.beamSizes, b.name, level.key, above.beams, bm, t);
            addPrism(beams, bm.quad, under - drop, under, { edges: beamEdges, edgeVertical: false, edgeTop: false, edgeBottom: true });
          });
        }
        // parapets on a roof: the storey above set back (its own slab is the roof) or the top roof
        var parapets = [];
        function addParapets(list, y) {
          list.forEach(function (e) {
            var q = [[e[0], e[1]], [e[2], e[3]], [e[2] - e[4] * PARAPET.t, e[3] - e[5] * PARAPET.t], [e[0] - e[4] * PARAPET.t, e[1] - e[5] * PARAPET.t]];
            addPrism(parapets, q, y, y + parapetH, { edges: edges, edgeVertical: false, edgeBottom: false });
          });
        }
        // like the takeoff: the main roof under the roof storey (R·PH), its edge facing the open air
        var nextKey = index + 1 < b.levels.length ? b.levels[index + 1].key : "";
        if (!basement && b.kind !== "parking" && slabPlan && slabPlan === plan && /^(R|PH|PHR)$/.test(nextKey)) {
          addParapets(parapetEdges(plan, nextPlan), top);
        }
        var user = plan.user || { walls: [], cols: [] }, userWalls = [];
        var userPairs = pairFaces(user.walls, WALL_T[0], WALL_T[1], LOOSE_T);
        userPairs.boxes.concat(userPairs.loose).forEach(function (w) { addPrism(userWalls, w.quad, level.elev, under); });
        (user.cols || []).forEach(function (c) { addPrism(userWalls, c, level.elev, under); });
        var userBeams = [];
        (((above && above.beams.user) || {}).beams || []).forEach(function (s) {
          var dx = s[2] - s[0], dy = s[3] - s[1], len = Math.hypot(dx, dy) || 1, h = (s[4] || 0.4) / 2;
          var nx = -dy / len * h, ny = dx / len * h;
          addPrism(userBeams, [[s[0] + nx, s[1] + ny], [s[2] + nx, s[3] + ny], [s[2] - nx, s[3] - ny], [s[0] - nx, s[1] - ny]], under - BEAM_DEPTH, under);
        });
        // openings people cut into a wall: a box a little thicker than the wall, so it shows through
        var userOpens = [];
        (user.opens || []).forEach(function (o) {
          var dx = o[2] - o[0], dy = o[3] - o[1], len = Math.hypot(dx, dy) || 1, h = (o[4] || 0.2) / 2 + 0.03;
          var nx = -dy / len * h, ny = dx / len * h, y1 = Math.min(level.elev + (o[5] || 2.1), under);
          addPrism(userOpens, [[o[0] + nx, o[1] + ny], [o[2] + nx, o[3] + ny], [o[2] - nx, o[3] - ny], [o[0] - nx, o[1] - ny]], level.elev, y1);
        });
        var levelGroup = new THREE.Group();
        var massMeshes = [];
        function kind(m, k) { m.userData.kind = k; return m; }
        function edgeLines(positions, of) {
          var l = lines(THREE, positions, COLOR.edge, 0.5);
          l.userData.kind = of; l.userData.edge = true; l.userData.baseOpacity = 0.5;
          return l;
        }
        if (userOpens.length) massMeshes.push(kind(mesh(THREE, userOpens, COLOR.opening, 0.55), "wall"));
        if (userWalls.length) massMeshes.push(kind(mesh(THREE, userWalls, COLOR.user, 0.95), "wall"));
        if (userBeams.length) massMeshes.push(kind(mesh(THREE, userBeams, COLOR.user, 0.95), "beam"));
        if (walls.length) massMeshes.push(kind(mesh(THREE, walls, wallColor, 1), "wall"));
        if (parapets.length) massMeshes.push(kind(mesh(THREE, parapets, wallColor, 1), "wall"));
        if (cols.length) massMeshes.push(kind(mesh(THREE, cols, colColor, 1), "col"));
        if (slab.length) massMeshes.push(kind(mesh(THREE, slab, COLOR.slab, 1), "slab"));
        if (glass.length) {
          var pane = kind(mesh(THREE, glass, COLOR.glass, 0.38), "glass");
          pane.castShadow = false;
          massMeshes.push(pane);
        }
        if (edges.length) massMeshes.push(edgeLines(edges, "edge"));
        if (beamEdges.length) massMeshes.push(edgeLines(beamEdges, "beam"));
        // an open outline (approximate slab): its outline polygon, faint, so it is not taken for a real slab
        var polygonPlan = slabPlan && slabPlan.slab_polygon && slabPlan.slab_polygon.length >= 3 ? slabPlan
          : (index === 0 && plan.slab_polygon && plan.slab_polygon.length >= 3 ? plan : null);
        if (polygonPlan) {
          var outline = simplePolygon(polygonPlan.slab_polygon);
          var shape = new THREE.Shape(outline.map(function (p) { return new THREE.Vector2(p[0], p[1]); }));
          var geometry = new THREE.ShapeGeometry(shape);
          geometry.rotateX(-Math.PI / 2); // shape y → -z
          var flat = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color: COLOR.slab, transparent: true, opacity: 0.14, side: THREE.DoubleSide, depthWrite: false }));
          flat.position.y = polygonPlan === plan && !slabPlan ? level.elev : top;
          flat.userData.baseOpacity = 0.14;
          flat.userData.kind = "slab";
          massMeshes.push(flat);
        }
        if (beams.length) massMeshes.push(kind(mesh(THREE, beams, COLOR.beam, 1), "beam"));
        massMeshes.forEach(function (m) { levelGroup.add(m); });
        group.add(levelGroup);
        var lvEntry = { index: index, data: level, plan: plan, top: above && slabPlan !== above.slab ? { slab: slabPlan, beams: above.beams } : above, group: levelGroup, mass: massMeshes, rebar: null, form: null };
        levelGroup.userData.fixRef = { entry: entry, lv: lvEntry };
        entry.levels.push(lvEntry);
      });
      buildings.push(entry);
    });

    // ── formwork & rebar, built on demand ──
    function formFor(entry, lv) {
      if (lv.form) return lv.form;
      var level = lv.data, plan = lv.plan, t = slabThickness(level), top = level.elev + level.height, under = top - t;
      var basement = level.key.charAt(0) === "B";
      var inner = [], outer = [], soffit = [], beamSide = [], beamBottom = [];
      var area = { wall: 0, gang: 0, slab: 0, beam: 0, beamBottom: 0 };
      plan.walls.forEach(function (w) {
        var len = Math.hypot(w[2] - w[0], w[3] - w[1]);
        var face = len * (level.height - t);
        if (w[4] && !basement) { addQuad(outer, w[0], -w[1], w[2], -w[3], level.elev, under); area.gang += face; }
        else { addQuad(inner, w[0], -w[1], w[2], -w[3], level.elev, under); area.wall += face; }
      });
      (plan.cols || []).forEach(function (c) {
        if (c.length < 3) return;
        addPrism(inner, c, level.elev, under, { caps: false });
        for (var i = 0; i < c.length; i++) area.wall += Math.hypot(c[(i + 1) % c.length][0] - c[i][0], c[(i + 1) % c.length][1] - c[i][1]) * (level.height - t);
      });
      var slabPlan = lv.top ? lv.top.slab : null, beamPlan = lv.top ? lv.top.beams : null;
      ((slabPlan && slabPlan.slab) || []).forEach(function (r) {
        addFlat(soffit, r[0], -r[1], r[2], -r[3], under - 0.01);
        area.slab += (r[2] - r[0]) * (r[3] - r[1]);
      });
      if (slabPlan && !(slabPlan.slab || []).length && slabPlan.slab_area) area.slab = slabPlan.slab_area;
      if (beamPlan) {
        beamsUnder(solidsOf(beamPlan).beams, slabPlan).forEach(function (bm) {
          var drop = beamDrop(options.beamSizes, entry.name, level.key, beamPlan, bm, t);
          var q = bm.quad, y0 = under - drop;
          // the two long sides and the bottom (보 옆면·밑면)
          addQuad(beamSide, q[0][0], -q[0][1], q[1][0], -q[1][1], y0, under);
          addQuad(beamSide, q[2][0], -q[2][1], q[3][0], -q[3][1], y0, under);
          addPrism(beamBottom, q, y0 - 0.012, y0 - 0.012, { sides: false, top: false });
          area.beam += 2 * bm.len * drop;
          area.beamBottom += bm.len * bm.t;
        });
      }
      var group = new THREE.Group();
      if (inner.length) group.add(mesh(THREE, inner, basement ? COLOR.euro : COLOR.alWall, 0.55));
      if (outer.length) group.add(mesh(THREE, outer, COLOR.gang, 0.7));
      if (soffit.length) group.add(mesh(THREE, soffit, basement ? COLOR.euro : COLOR.alSlab, 0.5));
      if (beamSide.length) group.add(mesh(THREE, beamSide, COLOR.beamForm, 0.75));
      if (beamBottom.length) group.add(mesh(THREE, beamBottom, COLOR.beamBottom, 0.9));
      group.traverse(function (o) { o.castShadow = false; o.receiveShadow = false; });
      useClip(group);
      lv.group.add(group);
      lv.form = { group: group, area: area, basement: basement };
      return lv.form;
    }

    // rebar of one storey as thin lines, one colour per steel grade; spacing from the schedules
    // (state.rebar: the server's floor rebar, its "draw" per storey) or a 300 mm sketch
    var GRADE = { SD400: 0x4ade80, SD500: 0xf59e0b, SD600: 0xf43f5e };
    function gradeColor(grade) { return GRADE[grade] || GRADE.SD400; }
    // main bars in their grade's colour; hoops, ties and stirrups sky blue; the laps (two bars side
    // by side, as long as the takeoff counts them) violet, apart from every grade's colour
    var HOOP_COLOR = 0x7dd3fc, LAP_COLOR = 0xc084fc;
    // a beam longer than a stock bar is lapped (ceil(length / stock) - 1 laps, like the takeoff):
    // top bars at mid-span, bottom bars nearer the supports. [[from, to] along the beam]
    function beamLaps(len, lap, top, stock) {
      var n = lap ? Math.max(0, Math.ceil(len / (stock || 10)) - 1) : 0, out = [];
      for (var k = 1; k <= n; k++) {
        var c = len * k / (n + 1) - (top ? 0 : len / (2 * n + 2));
        c = Math.min(Math.max(c, lap / 2 + 0.05), len - lap / 2 - 0.05);
        out.push([c - lap / 2, c + lap / 2]);
      }
      return out;
    }
    function rebarFor(entry, lv) {
      if (lv.rebar) return lv.rebar;
      var level = lv.data, plan = lv.plan, t = slabThickness(level), top = level.elev + level.height, under = top - t;
      var spec = (state.rebarSpec && state.rebarSpec[entry.name + "|" + level.key]) || {};
      var byColor = {}, bars = 0, mats = {}, soft = {};
      function push(color, a, b, into) {
        var bucket = into || byColor;
        var list = bucket[color] = bucket[color] || [];
        list.push(a[0], a[1], a[2], b[0], b[1], b[2]);
        bars += 1;
      }
      function ring(color, pts, y) {  // a closed loop of plan points at height y (hoops, stirrups)
        for (var i = 0; i < pts.length; i++) {
          var a = pts[i], z = pts[(i + 1) % pts.length];
          var list = byColor[color] = byColor[color] || [];
          list.push(a[0], y, -a[1], z[0], y, -z[1]);
        }
        bars += 1;
      }
      var bottom = level.elev + 0.05, ceiling = under - 0.05;
      // walls: vertical and horizontal bars in each face layer, inside the concrete
      var wv = spec.wall_vertical || { s: SPACING, grade: "SD400" }, wh = spec.wall_horizontal || { s: SPACING, grade: "SD400" };
      var cv = gradeColor(wv.grade), ch = gradeColor(wh.grade), layers = spec.wall_layers || 2;
      var userPairs = pairFaces((plan.user || {}).walls, WALL_T[0], WALL_T[1], LOOSE_T);
      var wallLap = Math.min(wv.lap || 0, ceiling - bottom);
      var riseFrom = plan.rise ? level.elev + (plan.rise.from || 0) : null;
      function wallBars(w, from) {
        if (w.len < 0.15) return;
        var offs = w.t >= 0.15 && layers >= 2 && !w.loose ? [0.05, w.t - 0.05] : [w.t / 2];
        var low = Math.max(bottom, from || bottom);
        offs.forEach(function (o) {
          var x0 = w.a[0] + w.n[0] * o, y0 = w.a[1] + w.n[1] * o;
          for (var s = Math.min(0.06, w.len / 2); s < w.len; s += Math.max(wv.s, 0.08)) {
            var x = x0 + w.u[0] * s, y = y0 + w.u[1] * s;
            push(cv, [x, low, -y], [x, ceiling, -y]);
            // the bar from the storey below beside it, over the lap
            if (wallLap > 0.05 && !from) push(LAP_COLOR, [x + w.u[0] * 0.025, bottom, -(y + w.u[1] * 0.025)], [x + w.u[0] * 0.025, bottom + wallLap, -(y + w.u[1] * 0.025)]);
          }
          for (var h = low + 0.05; h < ceiling; h += Math.max(wh.s, 0.08)) {
            push(ch, [x0, h, -y0], [x0 + w.u[0] * w.len, h, -(y0 + w.u[1] * w.len)], soft);
          }
        });
      }
      solidsOf(plan).walls.concat(userPairs.boxes, userPairs.loose).forEach(function (w) { wallBars(w); });
      if (plan.rise) solidsOf(plan.rise).walls.forEach(function (w) { wallBars(w, riseFrom); });
      // columns: main bars round the section, hoops closer at both ends than in the middle
      var cs = spec.column || { n: 8, grade: "SD400" };
      var hoop = cs.hoop || { s_mid: 0.2, s_end: 0.2, grade: cs.grade };
      (plan.cols || []).concat((plan.user || {}).cols || []).forEach(function (c) {
        if (c.length < 3) return;
        var cx = 0, cy = 0;
        c.forEach(function (p) { cx += p[0]; cy += p[1]; });
        cx /= c.length; cy /= c.length;
        var inset = c.map(function (p) {
          var dx = p[0] - cx, dy = p[1] - cy, r = Math.hypot(dx, dy) || 1, k = Math.max(0.2, 1 - 0.06 / r);
          return [cx + dx * k, cy + dy * k];
        });
        var per = 0, sides = [];
        for (var i = 0; i < inset.length; i++) {
          var a = inset[i], z = inset[(i + 1) % inset.length], l = Math.hypot(z[0] - a[0], z[1] - a[1]);
          sides.push([a, z, l]); per += l;
        }
        var n = Math.max(4, cs.n || 8), color = gradeColor(cs.grade), colLap = Math.min(cs.lap || 0, under - level.elev);
        for (var k = 0; k < n; k++) {
          var at = per * k / n;
          for (var j = 0; j < sides.length; j++) {
            if (at <= sides[j][2] || j === sides.length - 1) {
              var f = sides[j][2] ? Math.min(1, at / sides[j][2]) : 0;
              var x = sides[j][0][0] + (sides[j][1][0] - sides[j][0][0]) * f, y = sides[j][0][1] + (sides[j][1][1] - sides[j][0][1]) * f;
              push(color, [x, level.elev + 0.02, -y], [x, under + t - 0.05, -y]);
              if (colLap > 0.05) {  // the bar from below, just inside it, over the lap
                var ix = x + (cx - x) * 0.12, iy = y + (cy - y) * 0.12;
                push(LAP_COLOR, [ix, level.elev + 0.02, -iy], [ix, level.elev + colLap, -iy]);
              }
              break;
            }
            at -= sides[j][2];
          }
        }
        var span = ceiling - bottom, xs = c.map(function (p) { return p[0]; }), ys = c.map(function (p) { return p[1]; });
        var side = Math.max(Math.max.apply(null, xs) - Math.min.apply(null, xs), Math.max.apply(null, ys) - Math.min.apply(null, ys));
        var zone = Math.min(Math.max(span / 6, side, 0.45), span / 2), hc = HOOP_COLOR;
        var sEnd = Math.max(hoop.s_end || hoop.s_mid || 0.2, 0.05), sMid = Math.max(hoop.s_mid || sEnd, 0.05);
        for (var y = bottom; y <= bottom + zone + 1e-6; y += sEnd) ring(hc, inset, y);
        for (y = bottom + zone + sMid; y < ceiling - zone - 1e-6; y += sMid) ring(hc, inset, y);
        for (y = ceiling - zone; y <= ceiling + 1e-6; y += sEnd) ring(hc, inset, y);
      });
      // the slab: top and bottom mats both ways
      var slabPlan = lv.top ? lv.top.slab : null;
      var rects = (slabPlan && slabPlan.slab) || [];
      if (rects.length) {
        var bb = slabBounds(slabPlan), sl = spec.slab || { s: SPACING, grade: "SD400" }, csl = gradeColor(sl.grade);
        var step = Math.max(sl.s, 0.08);
        [top - 0.04, under + 0.04].forEach(function (y) {
          for (var at = bb[1] + step / 2; at < bb[3]; at += step) {
            spans(rects, "x", at).forEach(function (sp) { push(csl, [sp[0], y, -at], [sp[1], y, -at], mats); });
          }
          for (var ax = bb[0] + step / 2; ax < bb[2]; ax += step) {
            spans(rects, "y", ax).forEach(function (sp) { push(csl, [ax, y, -sp[0]], [ax, y, -sp[1]], mats); });
          }
        });
      }
      // beams: top and bottom bars, stirrups round the section
      var bm = spec.beam || { s: 0.2, grade: "SD400" };
      var topBars = bm.top || { n: 3, grade: bm.grade }, bottomBars = bm.bottom || { n: 3, grade: bm.grade };
      var beamBoxes = lv.top ? beamsUnder(solidsOf(lv.top.beams).beams, lv.top.slab) : [];
      beamBoxes.forEach(function (b) {
        if (b.len < 0.2) return;
        var yTop = top - 0.05, yBottom = under - beamDrop(options.beamSizes, entry.name, lv.data.key, lv.top.beams, b, t) + 0.05;
        var cover = Math.min(0.04, b.t / 4);
        function at(s, o) { return [b.a[0] + b.u[0] * s + b.n[0] * o, b.a[1] + b.u[1] * s + b.n[1] * o]; }
        [[topBars, yTop, -0.025, true], [bottomBars, yBottom, 0.025, false]].forEach(function (pair) {
          var count = Math.max(2, Math.min(pair[0].n || 3, 12)), color = gradeColor(pair[0].grade || bm.grade);
          var laps = beamLaps(b.len, pair[0].lap, pair[3], spec.stock);
          for (var k = 0; k < count; k++) {
            var o = cover + (b.t - 2 * cover) * (count === 1 ? 0.5 : k / (count - 1));
            var p0 = at(0.03, o), p1 = at(b.len - 0.03, o);
            push(color, [p0[0], pair[1], -p0[1]], [p1[0], pair[1], -p1[1]]);
            laps.forEach(function (lp) {
              var q0 = at(lp[0], o), q1 = at(lp[1], o), y = pair[1] + pair[2];
              push(LAP_COLOR, [q0[0], y, -q0[1]], [q1[0], y, -q1[1]]);
            });
          }
        });
        var sc = HOOP_COLOR, sStep = Math.max(bm.s || 0.2, 0.05);
        for (var s = 0.05; s < b.len - 0.02; s += sStep) {
          var p = at(s, cover), q = at(s, b.t - cover);
          var list = byColor[sc] = byColor[sc] || [];
          list.push(p[0], yBottom, -p[1], q[0], yBottom, -q[1], q[0], yBottom, -q[1], q[0], yTop, -q[1],
                    q[0], yTop, -q[1], p[0], yTop, -p[1], p[0], yTop, -p[1], p[0], yBottom, -p[1]);
          bars += 1;
        }
      });
      var segment = new THREE.Group();
      Object.keys(byColor).forEach(function (color) {
        segment.add(lines(THREE, byColor[color], Number(color), 0.95));
      });
      Object.keys(soft).forEach(function (color) {
        segment.add(lines(THREE, soft[color], Number(color), 0.5));
      });
      Object.keys(mats).forEach(function (color) {
        segment.add(lines(THREE, mats[color], Number(color), 0.32));
      });
      useClip(segment);
      lv.group.add(segment);
      lv.rebar = { object: segment, bars: bars };
      return lv.rebar;
    }
    function clearRebar() {
      if (typeof clearDetail === "function") clearDetail(true);
      buildings.forEach(function (b) {
        b.levels.forEach(function (lv) {
          if (!lv.rebar) return;
          lv.group.remove(lv.rebar.object);
          lv.rebar.object.children.forEach(function (c) { c.geometry.dispose(); c.material.dispose(); });
          lv.rebar = null;
        });
      });
    }

    // ── view state ──
    var state = { mode: "mass", building: null, level: null, kinds: {}, rebarSpec: null, // level: index in the chosen building, null = all
                  colorBy: options.colorBy || "member", only: false, explode: 0 };
    function visibleEntries() {
      return buildings.filter(function (b) { return !state.building || b.name === state.building; });
    }
    function apply() {
      buildings.forEach(function (b) {
        var shown = !state.building || b.name === state.building;
        b.group.visible = shown;
        b.levels.forEach(function (lv, i) {
          var focus = state.level == null || (shown && state.building === b.name && i === state.level);
          var above = state.building === b.name && state.level != null && i > state.level;
          var other = state.only && state.level != null && state.building === b.name && i !== state.level;
          lv.group.visible = !above && !other;
          lv.group.position.y = state.explode * i;  // floors pulled apart to see each one
          var faint = state.mode !== "mass" || (state.level != null && !focus);
          lv.mass.forEach(function (m) {
            if (m.userData.edge) {  // outlines: only on the plain mass
              m.visible = !faint && state.kinds[m.userData.kind] !== false;
              return;
            }
            m.visible = state.kinds[m.userData.kind] !== false;
            if (m.userData.baseColor != null && m.material.color && m.userData.kind !== "slab" && m.userData.kind !== "glass") {
              m.material.color.setHex(state.colorBy === "storey" ? storeyColor(lv.data.key || "", i) : m.userData.baseColor);
            }
            m.material.opacity = faint ? Math.min(0.14, m.userData.baseOpacity) : m.userData.baseOpacity;
            m.material.transparent = m.material.opacity < 1;
            m.material.depthWrite = !faint && m.userData.baseOpacity >= 0.6;
            m.castShadow = !faint && m.userData.baseOpacity >= 0.6 && m.userData.kind !== "glass";
          });
          var wantRebar = state.mode === "rebar" && shown && (state.level == null ? i === 0 && false : i === state.level);
          if (wantRebar) rebarFor(b, lv);
          if (lv.rebar) lv.rebar.object.visible = wantRebar;
          var wantForm = state.mode === "form" && shown && (state.level == null || i === state.level);
          if (wantForm) formFor(b, lv);
          if (lv.form) lv.form.group.visible = wantForm;
        });
      });
      render();
    }

    // ── camera: drag to orbit, right/shift-drag to pan, wheel or pinch to zoom ──
    var orbit = { theta: -0.75, phi: 1.05, radius: 120, target: new THREE.Vector3() };
    function place() {
      var r = orbit.radius;
      camera.up.set(0, 1, 0);
      if (orbit.phi < 0.01) camera.up.set(-Math.cos(orbit.theta), 0, -Math.sin(orbit.theta)); // looking straight down
      camera.position.set(orbit.target.x + r * Math.sin(orbit.phi) * Math.cos(orbit.theta),
                          orbit.target.y + r * Math.cos(orbit.phi),
                          orbit.target.z + r * Math.sin(orbit.phi) * Math.sin(orbit.theta));
      if (camera === orthographic) {
        var aspect = (container.clientWidth || 800) / (container.clientHeight || 480);
        var half = orbit.radius * Math.tan(perspective.fov * Math.PI / 360);
        orthographic.left = -half * aspect; orthographic.right = half * aspect;
        orthographic.top = half; orthographic.bottom = -half;
        orthographic.updateProjectionMatrix();
      }
      camera.lookAt(orbit.target);
    }
    function fit() {
      scene.updateMatrixWorld(true); // boxes are read from world matrices; a new group has none yet
      var box = new THREE.Box3();
      visibleEntries().forEach(function (b) {
        b.levels.forEach(function (lv, i) {
          if (!lv.group.visible) return;
          if (state.level != null && state.mode !== "mass" && state.building === b.name && i !== state.level) return;
          box.expandByObject(lv.group);
        });
      });
      if (box.isEmpty()) return;
      if (typeof aimSun === "function") aimSun(box);
      var size = box.getSize(new THREE.Vector3()), center = box.getCenter(new THREE.Vector3());
      orbit.target.copy(center);
      var vfov = perspective.fov * Math.PI / 180;
      var hfov = 2 * Math.atan(Math.tan(vfov / 2) * perspective.aspect);
      orbit.radius = (size.length() / 2) / Math.sin(Math.min(vfov, hfov) / 2) * 0.8;
      place();
      render();
    }
    var frame = 0;
    function render() {
      if (frame) return;
      frame = window.requestAnimationFrame(function () { frame = 0; renderer.render(scene, camera); });
      if (document.hidden) { window.cancelAnimationFrame(frame); frame = 0; renderer.render(scene, camera); }
    }
    var el = renderer.domElement, drag = null, pinch = null;
    el.style.touchAction = "none";
    el.addEventListener("contextmenu", function (e) { e.preventDefault(); });
    el.addEventListener("pointerdown", function (e) {
      el.setPointerCapture(e.pointerId);
      drag = { x: e.clientX, y: e.clientY, pan: e.button === 2 || e.shiftKey, id: e.pointerId };
    });
    el.addEventListener("pointermove", function (e) {
      if (!drag || drag.id !== e.pointerId) return;
      var dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      drag.x = e.clientX; drag.y = e.clientY;
      if (drag.pan) {
        var scale = orbit.radius / 600;
        var right = new THREE.Vector3().subVectors(camera.position, orbit.target).cross(camera.up).normalize();
        orbit.target.addScaledVector(right, dx * scale);
        orbit.target.addScaledVector(camera.up, dy * scale);
      } else {
        orbit.theta += dx * 0.008;
        orbit.phi = Math.min(Math.PI / 2, Math.max(0.001, orbit.phi - dy * 0.008));
        markView(null);
      }
      place(); render();
    });
    el.addEventListener("pointerup", function () { drag = null; });
    el.addEventListener("wheel", function (e) {
      e.preventDefault();
      orbit.radius = Math.min(3000, Math.max(5, orbit.radius * (e.deltaY > 0 ? 1.12 : 1 / 1.12)));
      place(); render();
    }, { passive: false });
    el.addEventListener("touchstart", function (e) {
      if (e.touches.length === 2) {
        drag = null;
        pinch = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
      }
    }, { passive: true });
    el.addEventListener("touchmove", function (e) {
      if (e.touches.length === 2 && pinch) {
        var d = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
        orbit.radius = Math.min(3000, Math.max(5, orbit.radius * pinch / d));
        pinch = d; place(); render();
      }
    }, { passive: true });

    function resize() {
      var w = container.clientWidth, h = container.clientHeight;
      if (!w || !h) return;
      renderer.setPixelRatio(pixelRatio(w, h));
      renderer.setSize(w, h);
      perspective.aspect = w / h;
      perspective.updateProjectionMatrix();
      place();
      render();
    }
    var observer = window.ResizeObserver ? new ResizeObserver(resize) : null;
    if (observer) observer.observe(container);

    // ── tools: views, sections, section sheet, member filter, measure ──
    function useClip(object) {
      object.traverse(function (o) {
        if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach(function (mat) { mat.clippingPlanes = clipPlanes; });
      });
    }
    useClip(scene);

    // the sun's shadow box round what is shown: the smaller the box, the finer the shadow; the
    // offset along the normal is about one shadow-map cell, so a lit face never shades itself
    function aimSun(box) {
      var size = box.getSize(new THREE.Vector3()), center = box.getCenter(new THREE.Vector3());
      var reach = Math.max(size.x, size.z, size.y) * 0.62 + 4;
      sun.position.set(center.x + reach * 0.55, center.y + reach * 1.1, center.z + reach * 0.4);
      sun.target.position.copy(center);
      sun.target.updateMatrixWorld();
      var cam = sun.shadow.camera;
      cam.left = -reach; cam.right = reach; cam.top = reach; cam.bottom = -reach;
      cam.near = 0.5; cam.far = reach * 4;
      cam.updateProjectionMatrix();
      sun.shadow.normalBias = Math.max(0.02, 1.6 * (2 * reach) / sun.shadow.mapSize.x);
      sun.shadow.needsUpdate = true;
    }
    var worldBox = new THREE.Box3();
    scene.updateMatrixWorld(true);
    buildings.forEach(function (b) { worldBox.expandByObject(b.group); });
    if (worldBox.isEmpty()) worldBox.set(new THREE.Vector3(-10, 0, -10), new THREE.Vector3(10, 10, 10));
    (function () {  // the sun's shadow covers the whole site; a ground that only takes the shadows
      var size = worldBox.getSize(new THREE.Vector3()), center = worldBox.getCenter(new THREE.Vector3());
      var reach = Math.max(size.x, size.z, size.y) * 0.75 + 10;
      aimSun(worldBox);
      var ground = new THREE.Mesh(new THREE.PlaneGeometry(reach * 4, reach * 4), new THREE.ShadowMaterial({ opacity: 0.28 }));
      ground.rotation.x = -Math.PI / 2;
      ground.position.set(center.x, worldBox.min.y - 0.03, center.z);
      ground.receiveShadow = true;
      ground.userData.ground = true;
      scene.add(ground);
      var grid = new THREE.GridHelper(reach * 3, Math.round(reach * 3 / 5), 0x64748b, 0x334155);
      grid.material.transparent = true;
      grid.material.opacity = 0.18;
      grid.position.set(center.x, worldBox.min.y - 0.04, center.z);
      grid.userData.ground = true;
      scene.add(grid);
    })();
    var AXES = { x: "좌우(X)", y: "높이(Y)", z: "앞뒤(Z)" };
    var section = { x: { on: false, value: 0, flip: false }, y: { on: false, value: 0, flip: false }, z: { on: false, value: 0, flip: false } };
    var sbox = { on: false, x: [worldBox.min.x, worldBox.max.x], y: [worldBox.min.y, worldBox.max.y], z: [worldBox.min.z, worldBox.max.z] };
    ["x", "y", "z"].forEach(function (a) { section[a].value = (worldBox.min[a] + worldBox.max[a]) / 2; });
    (function () { var middle = wallCenter(); if (middle) { section.x.value = middle.x; section.z.value = middle.z; } })();
    function visibleBox() {
      scene.updateMatrixWorld(true);
      var box = new THREE.Box3();
      visibleEntries().forEach(function (b) { box.expandByObject(b.group); });
      return box.isEmpty() ? worldBox : box;
    }
    // where the walls are (the median of their midpoints), so a stray far line does not pull a new cut off the building
    function wallCenter() {
      var xs = [], zs = [];
      visibleEntries().forEach(function (b) {
        if (b.spin) return;  // a turned tower: its plan axes are not the world's
        var gx = b.outer.position.x, gz = b.outer.position.z;
        b.levels.forEach(function (lv) {
          lv.plan.walls.forEach(function (w) { xs.push(gx + (w[0] + w[2]) / 2); zs.push(gz - (w[1] + w[3]) / 2); });
        });
      });
      if (!xs.length) return null;
      function median(v) { v.sort(function (m, n) { return m - n; }); return v[v.length >> 1]; }
      return { x: median(xs), z: median(zs) };
    }
    function resetRanges() {
      var box = visibleBox(), middle = wallCenter();
      ["x", "y", "z"].forEach(function (a) {
        var lo = box.min[a], hi = box.max[a];
        section[a].value = middle && a !== "y" ? middle[a] : (lo + hi) / 2;
        if (!sbox.on) sbox[a] = [lo, hi];
        if (!ui) return;
        ui.querySelectorAll('[data-cut="' + a + '"], [data-boxlo="' + a + '"], [data-boxhi="' + a + '"]').forEach(function (input) {
          input.min = lo.toFixed(2); input.max = hi.toFixed(2);
        });
        ui.querySelector('[data-cut="' + a + '"]').value = section[a].value.toFixed(2);
        ui.querySelector('[data-boxlo="' + a + '"]').value = sbox[a][0].toFixed(2);
        ui.querySelector('[data-boxhi="' + a + '"]').value = sbox[a][1].toFixed(2);
      });
      updateClip();
    }
    var capGroup = new THREE.Group();
    scene.add(capGroup);
    var CAP = { wall: 0xd97706, col: 0xb45309, slab: 0xcbd5e1, beam: 0xea580c };

    // a section turned on keeps the far side, so its cut face looks at the camera
    function sectionOn(axis, on) {
      if (on && !section[axis].on) section[axis].flip = camera.position[axis] < section[axis].value;
      section[axis].on = on;
    }
    function updateClip() {
      var before = clipPlanes.length;
      clipPlanes.length = 0;
      ["x", "y", "z"].forEach(function (a) {
        var s = section[a];
        if (!s.on) return;
        var n = new THREE.Vector3(a === "x" ? 1 : 0, a === "y" ? 1 : 0, a === "z" ? 1 : 0);
        if (!s.flip) n.negate();  // keep the near side (x, y or z below the cut)
        clipPlanes.push(new THREE.Plane(n, s.flip ? -s.value : s.value));
      });
      if (sbox.on) {
        ["x", "y", "z"].forEach(function (a) {
          var lo = new THREE.Vector3(a === "x" ? 1 : 0, a === "y" ? 1 : 0, a === "z" ? 1 : 0);
          clipPlanes.push(new THREE.Plane(lo, -sbox[a][0]));
          clipPlanes.push(new THREE.Plane(lo.clone().negate(), sbox[a][1]));
        });
      }
      if (clipPlanes.length !== before) {
        scene.traverse(function (o) {
          if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach(function (mat) { mat.needsUpdate = true; });
        });
      }
      buildCaps();
      render();
    }

    // where a plan line (x0, y0, x1, y1) crosses plan x = p (axis "x") or plan y = p (axis "y")
    function crossing(line, axis, p) {
      var a0 = axis === "x" ? line[0] : line[1], a1 = axis === "x" ? line[2] : line[3];
      var b0 = axis === "x" ? line[1] : line[0], b1 = axis === "x" ? line[3] : line[2];
      if (a0 === a1 || (a0 - p) * (a1 - p) > 0) return null;
      return b0 + (b1 - b0) * (p - a0) / (a1 - a0);
    }
    function pairs(values, min, max) {
      values.sort(function (a, b) { return a - b; });
      var out = [];
      for (var i = 0; i + 1 < values.length;) {
        var gap = values[i + 1] - values[i];
        if (gap >= min && gap <= max) { out.push([values[i], values[i + 1]]); i += 2; } else { i += 1; }
      }
      return out;
    }

    // members cut by a vertical plane: world x = value (axis "x") or world z = value (axis "z").
    // u is the horizontal world coordinate along the cut (z for an x cut, x for a z cut).
    function cutRects(axis, value) {
      var out = [];
      visibleEntries().forEach(function (b) {
        if (b.spin) return;  // the cut through a turned tower is not drawn (its plan axes are not the world's)
        var gx = b.outer.position.x, gz = b.outer.position.z, lift = b.lift || 0;
        var planAxis = axis === "x" ? "x" : "y";
        var p = axis === "x" ? value - gx : gz - value;
        function toU(range) {
          return axis === "x" ? [gz - range[1], gz - range[0]] : [gx + range[0], gx + range[1]];
        }
        b.levels.forEach(function (lv) {
          if (!lv.group.visible) return;
          var level = lv.data, t = slabThickness(level), top = level.elev + level.height;
          function add(range, y0, y1, kind, approx) {
            if (state.kinds[kind] === false) return;
            var u = toU(range);
            out.push({ u0: u[0], u1: u[1], y0: y0 + lift, y1: y1 + lift, kind: kind, building: b.name, approx: !!approx });
          }
          // a slab read as rectangles, else as its outline polygon (an approximate slab)
          function slabSpans(slabPlan, y0, y1) {
            if (!slabPlan) return;
            if ((slabPlan.slab || []).length) {
              spans(slabPlan.slab, planAxis === "x" ? "y" : "x", p).forEach(function (r) { add(r, y0, y1, "slab"); });
              return;
            }
            var poly = slabPlan.slab_polygon || [], hs = [];
            for (var i = 0; i < poly.length; i++) {
              var a = poly[i], z = poly[(i + 1) % poly.length];
              var c = crossing([a[0], a[1], z[0], z[1]], planAxis, p);
              if (c != null) hs.push(c);
            }
            hs.sort(function (m, n) { return m - n; });
            for (var k = 0; k + 1 < hs.length; k += 2) add([hs[k], hs[k + 1]], y0, y1, "slab", true);
          }
          var hits = [];
          lv.plan.walls.concat((lv.plan.user || {}).walls || []).forEach(function (w) { var c = crossing(w, planAxis, p); if (c != null) hits.push(c); });
          pairs(hits, 0.08, 1.0).forEach(function (r) { add(r, level.elev, top - t, "wall"); });
          (lv.plan.cols || []).concat((lv.plan.user || {}).cols || []).forEach(function (poly) {
            var hs = [];
            for (var i = 0; i < poly.length; i++) {
              var a = poly[i], z = poly[(i + 1) % poly.length];
              var c = crossing([a[0], a[1], z[0], z[1]], planAxis, p);
              if (c != null) hs.push(c);
            }
            if (hs.length >= 2) add([Math.min.apply(null, hs), Math.max.apply(null, hs)], level.elev, top - t, "col");
          });
          slabSpans(lv.top ? lv.top.slab : null, top - t, top);
          if (lv.index === 0) slabSpans(lv.plan, level.elev - t, level.elev);
          var beamPlan = lv.top ? lv.top.beams : null;
          if (beamPlan && beamPlan.beams) {
            var bh = [];
            beamPlan.beams.forEach(function (s) { var c = crossing(s, planAxis, p); if (c != null) bh.push(c); });
            pairs(bh, 0.15, 1.3).forEach(function (r) { add(r, top - t - BEAM_DEPTH, top - t, "beam"); });
          }
          (((lv.top && lv.top.beams.user) || {}).beams || []).forEach(function (s) {
            var c = crossing(s, planAxis, p);
            if (c != null) add([c - (s[4] || 0.4) / 2, c + (s[4] || 0.4) / 2], top - t - BEAM_DEPTH, top - t, "beam");
          });
        });
      });
      return out;
    }

    function activeCut() {
      var on = ["x", "z", "y"].filter(function (a) { return section[a].on; });
      return on.length === 1 && !sbox.on ? on[0] : null;
    }

    function buildCaps() {
      while (capGroup.children.length) {
        var c = capGroup.children.pop();
        c.geometry.dispose(); c.material.dispose();
      }
      var box = visibleBox();
      ["x", "y", "z"].forEach(function (a) {
        if (!section[a].on) return;
        var v = section[a].value, lo = box.min, hi = box.max, pos;
        if (a === "x") pos = [v, lo.y, lo.z, v, lo.y, hi.z, v, lo.y, hi.z, v, hi.y, hi.z, v, hi.y, hi.z, v, hi.y, lo.z, v, hi.y, lo.z, v, lo.y, lo.z];
        else if (a === "z") pos = [lo.x, lo.y, v, hi.x, lo.y, v, hi.x, lo.y, v, hi.x, hi.y, v, hi.x, hi.y, v, lo.x, hi.y, v, lo.x, hi.y, v, lo.x, lo.y, v];
        else pos = [lo.x, v, lo.z, hi.x, v, lo.z, hi.x, v, lo.z, hi.x, v, hi.z, hi.x, v, hi.z, lo.x, v, hi.z, lo.x, v, hi.z, lo.x, v, lo.z];
        capGroup.add(lines(THREE, pos, 0x22d3ee, 0.9));
      });
      if (sbox.on) {
        var x = sbox.x, y = sbox.y, z = sbox.z, edges = [];
        [y[0], y[1]].forEach(function (h) {
          edges.push(x[0], h, z[0], x[1], h, z[0], x[1], h, z[0], x[1], h, z[1], x[1], h, z[1], x[0], h, z[1], x[0], h, z[1], x[0], h, z[0]);
        });
        [[x[0], z[0]], [x[1], z[0]], [x[1], z[1]], [x[0], z[1]]].forEach(function (c) { edges.push(c[0], y[0], c[1], c[0], y[1], c[1]); });
        capGroup.add(lines(THREE, edges, 0x22d3ee, 0.9));
      }
      var axis = activeCut();
      if (!axis || axis === "y") return;
      var value = section[axis].value, eps = section[axis].flip ? 0.003 : -0.003;
      var byKind = {};
      cutRects(axis, value).forEach(function (r) {
        var pos = byKind[r.kind] = byKind[r.kind] || [];
        var v = value + eps;
        if (axis === "x") {
          pos.push(v, r.y0, r.u0, v, r.y0, r.u1, v, r.y1, r.u1, v, r.y0, r.u0, v, r.y1, r.u1, v, r.y1, r.u0);
        } else {
          pos.push(r.u0, r.y0, v, r.u1, r.y0, v, r.u1, r.y1, v, r.u0, r.y0, v, r.u1, r.y1, v, r.u0, r.y1, v);
        }
      });
      Object.keys(byKind).forEach(function (k) {
        var m = mesh(THREE, byKind[k], CAP[k] || 0x475569, 1);
        m.material.polygonOffset = false;
        capGroup.add(m);
      });
    }

    function levelLines() {
      var seen = {}, out = [];
      visibleEntries().forEach(function (b) {
        b.levels.forEach(function (lv) {
          var y = lv.data.elev + (b.lift || 0), key = y.toFixed(2);
          if (seen[key]) return;
          seen[key] = 1;
          out.push({ y: y, label: lv.data.label, elev: lv.data.elev });
        });
      });
      return out.sort(function (a, b) { return a.y - b.y; });
    }

    // the drawing is seen from the kept side's opposite, like the 3D cut: an x cut from the right
    // (or left when flipped), a z cut from the front (or back)
    function sectionMirror(axis) { return axis === "x" ? !section[axis].flip : section[axis].flip; }
    function sectionSide(axis) {
      return axis === "x" ? (section.x.flip ? "좌측에서 봄" : "우측에서 봄") : (section.z.flip ? "배면에서 봄" : "정면에서 봄");
    }
    function sectionSvg(axis) {
      var rects = cutRects(axis, section[axis].value);
      if (sectionMirror(axis)) rects = rects.map(function (r) { return Object.assign({}, r, { u0: -r.u1, u1: -r.u0 }); });
      if (!rects.length) return '<p class="q3d-empty">이 위치를 지나는 부재가 없어요. 슬라이더를 움직여 보세요.</p>';
      var u0 = Math.min.apply(null, rects.map(function (r) { return r.u0; })) - 2;
      var u1 = Math.max.apply(null, rects.map(function (r) { return r.u1; })) + 2;
      var levels = levelLines();
      var y0 = Math.min(Math.min.apply(null, rects.map(function (r) { return r.y0; })), levels.length ? levels[0].y : 0) - 1;
      var y1 = Math.max.apply(null, rects.map(function (r) { return r.y1; })) + 1;
      var W = u1 - u0, H = y1 - y0, font = Math.max(W, H) / 60, left = font * 11, pad = font * 2;
      var fill = { wall: "#f59e0b", col: "#d97706", slab: "#e2e8f0", beam: "#fb923c" };
      var parts = levels.map(function (l) {
        var y = (y1 - l.y).toFixed(2);
        return '<line x1="' + (u0 - font * 0.5).toFixed(2) + '" y1="' + y + '" x2="' + u1.toFixed(2) + '" y2="' + y + '" class="lv"/>' +
          '<text x="' + (u0 - font).toFixed(2) + '" y="' + y + '" class="lt">' + escapeXml(l.label) + ' EL ' + l.elev.toFixed(2) + '</text>';
      });
      rects.forEach(function (r) {
        parts.push('<rect x="' + r.u0.toFixed(3) + '" y="' + (y1 - r.y1).toFixed(3) + '" width="' + Math.max(0.02, r.u1 - r.u0).toFixed(3) +
          '" height="' + Math.max(0.02, r.y1 - r.y0).toFixed(3) + '" fill="' + fill[r.kind] + '"' + (r.approx ? ' fill-opacity=".45"' : '') + '/>');
      });
      return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="' + (u0 - left).toFixed(2) + ' ' + (-pad).toFixed(2) + ' ' + (W + left + pad).toFixed(2) + ' ' +
        (H + pad * 2).toFixed(2) + '" preserveAspectRatio="xMidYMid meet"><style>.lv{stroke:#475569;stroke-width:' + (font / 8).toFixed(3) +
        ';stroke-dasharray:' + font.toFixed(2) + ' ' + (font / 2).toFixed(2) + '}.lt{fill:#cbd5e1;font-size:' + font.toFixed(2) +
        'px;text-anchor:end;dominant-baseline:middle;font-family:sans-serif}</style>' + parts.join("") + '</svg>';
    }

    function escapeXml(text) {
      return String(text == null ? "" : text).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; });
    }

    function planAt(height) {
      var b = visibleEntries()[0];
      if (!b) return null;
      var hit = null;
      b.levels.forEach(function (lv) { if (lv.data.elev + (b.lift || 0) <= height + 1e-6) hit = lv; });
      return hit ? { building: b.name, level: hit.data } : null;
    }

    // measuring: two picked points on the model, the clipped-away part ignored
    var raycaster = new THREE.Raycaster();
    var measure = { on: false, points: [], marks: new THREE.Group() };
    scene.add(measure.marks);
    function pick(clientX, clientY) {
      var rect = el.getBoundingClientRect();
      var ndc = new THREE.Vector2(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
      raycaster.setFromCamera(ndc, camera);
      var targets = [];
      scene.traverse(function (o) { if (o.isMesh && shown(o) && o.parent !== measure.marks) targets.push(o); });
      var hits = raycaster.intersectObjects(targets, false);
      for (var i = 0; i < hits.length; i++) {
        var p = hits[i].point;
        if (clipPlanes.every(function (pl) { return pl.distanceToPoint(p) >= -0.01; })) return p;
      }
      return null;
    }
    function shown(o) {
      for (; o; o = o.parent) if (!o.visible) return false;
      return true;
    }
    function clearMeasure() {
      measure.points = [];
      while (measure.marks.children.length) measure.marks.remove(measure.marks.children[0]);
    }
    function addMeasurePoint(p) {
      if (measure.points.length >= 2) clearMeasure();
      measure.points.push(p.clone());
      var dot = new THREE.Mesh(new THREE.SphereGeometry(Math.max(0.08, orbit.radius / 250), 12, 8), new THREE.MeshBasicMaterial({ color: 0x22d3ee }));
      dot.position.copy(p);
      measure.marks.add(dot);
      if (measure.points.length === 2) {
        var a = measure.points[0], b2 = measure.points[1];
        measure.marks.add(lines(THREE, [a.x, a.y, a.z, b2.x, b2.y, b2.z], 0x22d3ee, 1));
        var d = a.distanceTo(b2), dy = Math.abs(a.y - b2.y), dh = Math.hypot(a.x - b2.x, a.z - b2.z);
        status("거리 " + d.toFixed(3) + "m · 수평 " + dh.toFixed(3) + "m · 높이 " + dy.toFixed(3) + "m");
      } else {
        status("두 번째 점을 누르세요");
      }
      render();
    }

    // views: 3D, plan and the four elevations (elevations and the plan are drawn without perspective)
    var VIEWS = {
      iso: { theta: -0.75, phi: 1.05, ortho: false }, top: { theta: Math.PI / 2, phi: 0.0005, ortho: true },
      front: { theta: Math.PI / 2, phi: Math.PI / 2, ortho: true }, back: { theta: -Math.PI / 2, phi: Math.PI / 2, ortho: true },
      left: { theta: Math.PI, phi: Math.PI / 2, ortho: true }, right: { theta: 0, phi: Math.PI / 2, ortho: true }
    };
    function setProjection(ortho) {
      camera = ortho ? orthographic : perspective;
      var button = ui && ui.querySelector("[data-proj]");
      if (button) button.textContent = ortho ? "평행" : "원근";
      place(); render();
    }
    function setView(name) {
      var v = VIEWS[name];
      if (!v) return;
      orbit.theta = v.theta; orbit.phi = v.phi;
      setProjection(v.ortho);
      markView(name);
      fit();
    }
    function markView(name) {
      if (!ui) return;
      ui.querySelectorAll("[data-view]").forEach(function (b) { b.classList.toggle("is-on", b.getAttribute("data-view") === name); });
    }

    var ui = null, statusEl = null, sheetEl = null;
    function status(text) { if (statusEl) statusEl.textContent = text || ""; }
    function rangeRow(axis, key, value, min, max) {
      return '<input type="range" data-' + key + '="' + axis + '" min="' + min.toFixed(2) + '" max="' + max.toFixed(2) + '" step="0.05" value="' + value.toFixed(2) + '">';
    }
    function buildUi() {
      if (options.tools === false) return;
      ui = document.createElement("div");
      ui.className = "q3d-ui";
      var lo = worldBox.min, hi = worldBox.max;
      ui.innerHTML =
        '<div class="q3d-bar q3d-views">' +
          '<button type="button" data-view="iso" class="is-on">3D</button><button type="button" data-view="top">평면</button>' +
          '<button type="button" data-view="front">정면</button><button type="button" data-view="back">배면</button>' +
          '<button type="button" data-view="left">좌측</button><button type="button" data-view="right">우측</button>' +
          '<button type="button" data-proj>원근</button>' +
          '<button type="button" data-color title="부재별 색 / 층별 색">색: 부재</button>' +
          '<button type="button" data-explode title="층 사이를 띄워 각 층을 따로 보기">층 띄우기</button>' +
          '<button type="button" data-only title="고른 층만 보기">이 층만</button>' +
        '</div>' +
        '<div class="q3d-bar q3d-tools">' +
          '<button type="button" data-tool="section">단면</button><button type="button" data-tool="box">단면 상자</button>' +
          '<button type="button" data-tool="kinds">부재</button><button type="button" data-tool="measure">측정</button>' +
          (options.onEdit ? '<button type="button" data-tool="fix">고치기</button>' : '') +
          '<button type="button" data-tool="fit">맞춤</button><button type="button" data-tool="shot">저장</button>' +
        '</div>' +
        '<div class="q3d-panel" data-panel="section" hidden>' + ["x", "z", "y"].map(function (a) {
          return '<div class="q3d-row"><label><input type="checkbox" data-axis="' + a + '"> ' + AXES[a] + '</label>' +
            rangeRow(a, "cut", section[a].value, lo[a], hi[a]) + '<button type="button" data-flip="' + a + '" title="반대쪽 보기">⇄</button></div>';
        }).join("") + '<button type="button" class="q3d-wide" data-sheet>단면도 보기</button></div>' +
        '<div class="q3d-panel" data-panel="box" hidden><label><input type="checkbox" data-boxon> 단면 상자 켜기</label>' + ["x", "z", "y"].map(function (a) {
          return '<div class="q3d-row"><span>' + AXES[a] + '</span>' + rangeRow(a, "boxlo", sbox[a][0], lo[a], hi[a]) + rangeRow(a, "boxhi", sbox[a][1], lo[a], hi[a]) + '</div>';
        }).join("") + '</div>' +
        '<div class="q3d-panel" data-panel="kinds" hidden>' + [["wall", "벽"], ["col", "기둥"], ["beam", "보"], ["slab", "슬래브"], ["glass", "창 유리"]].map(function (k) {
          return '<label><input type="checkbox" data-kind="' + k[0] + '" checked> ' + k[1] + '</label>';
        }).join("") + '</div>' +
        (options.onEdit ? '<div class="q3d-panel q3d-fix" data-panel="fix" hidden><div class="q3d-row">' +
          [["pick", "부재 고르기"], ["wall", "벽 그리기"], ["beam", "보 그리기"], ["opening", "개구부"], ["mark", "표시·AI"]].map(function (m) {
            return '<button type="button" data-fix-mode="' + m[0] + '"' + (m[0] === "pick" ? ' class="is-on"' : '') + '>' + m[1] + '</button>';
          }).join("") + '</div><div class="q3d-row q3d-sizes">' +
          '<label>벽<input type="number" data-fix-size="wall" value="200" step="10">mm</label>' +
          '<label>보<input type="number" data-fix-size="beamW" value="400" step="10">×<input type="number" data-fix-size="beamD" value="600" step="10">mm</label>' +
          '<label>개구부 높이<input type="number" data-fix-size="openH" value="2100" step="50">mm</label></div>' +
          '<div class="q3d-picked" data-fix-picked hidden></div>' +
          '<p class="q3d-note">고친 것은 2D에서 고친 것과 같이 그 층 수량·철근에 들어가요. 그리기는 위에서 동·층을 고른 뒤에 해요.</p></div>' : '') +
        '<div class="q3d-rebar-info" data-rebar-info hidden></div>' +
        '<div class="q3d-status"></div>' +
        '<div class="q3d-sheet" hidden><header><b></b><button type="button" data-close>닫기</button></header><div class="q3d-sheet-body"></div></div>';
      container.appendChild(ui);
      statusEl = ui.querySelector(".q3d-status");
      sheetEl = ui.querySelector(".q3d-sheet");
      sheetEvents();
      ui.addEventListener("pointerdown", function (e) { e.stopPropagation(); });
      ui.addEventListener("wheel", function (e) { e.stopPropagation(); }, { passive: true });
      ui.addEventListener("click", function (e) {
        var t = e.target.closest("button");
        if (!t) return;
        if (t.hasAttribute("data-view")) { setView(t.getAttribute("data-view")); return; }
        if (t.hasAttribute("data-proj")) { setProjection(camera !== orthographic); return; }
        if (t.hasAttribute("data-color")) { setColorBy(state.colorBy === "storey" ? "member" : "storey"); return; }
        if (t.hasAttribute("data-explode")) { setExplode(state.explode ? 0 : 1.6); return; }
        if (t.hasAttribute("data-only")) { setOnly(!state.only); return; }
        if (t.hasAttribute("data-close")) { sheetEl.hidden = true; return; }
        if (t.hasAttribute("data-rebar-close")) { clearDetail(); render(); return; }
        if (t.hasAttribute("data-flip")) {
          var a = t.getAttribute("data-flip");
          section[a].flip = !section[a].flip;
          updateClip();
          if (!sheetEl.hidden) showSheet();
          return;
        }
        if (t.hasAttribute("data-sheet")) { showSheet(); return; }
        var tool = t.getAttribute("data-tool");
        if (tool === "fit") { fit(); return; }
        if (tool === "shot") {
          var link = document.createElement("a");
          link.href = renderer.domElement.toDataURL("image/png");
          link.download = "3D_검토.png";
          link.click();
          return;
        }
        if (tool === "fix") {
          fix.on = !fix.on;
          t.classList.toggle("is-on", fix.on);
          var panelFix = ui.querySelector('[data-panel="fix"]');
          if (panelFix) panelFix.hidden = !fix.on;
          if (fix.on) {
            measure.on = false;
            clearMeasure();
            var mb = ui.querySelector('[data-tool="measure"]');
            if (mb) mb.classList.remove("is-on");
            setFixMode(fix.mode);
          } else { clearFix(); status(""); }
          render();
          return;
        }
        if (t.hasAttribute("data-fix-mode")) { clearFix(); setFixMode(t.getAttribute("data-fix-mode")); render(); return; }
        if (t.hasAttribute("data-fix-act")) { pickedAction(t.getAttribute("data-fix-act")); render(); return; }
        if (tool === "measure") {
          if (fix.on) { fix.on = false; clearFix(); var fb = ui.querySelector('[data-tool="fix"]'); if (fb) fb.classList.remove("is-on"); var fp = ui.querySelector('[data-panel="fix"]'); if (fp) fp.hidden = true; }
          measure.on = !measure.on;
          t.classList.toggle("is-on", measure.on);
          if (!measure.on) { clearMeasure(); status(""); render(); } else { status("첫 번째 점을 누르세요"); }
          return;
        }
        if (tool) {
          if (fix.on) { fix.on = false; clearFix(); status(""); render(); }
          ui.querySelectorAll("[data-panel]").forEach(function (p) {
            var open = p.getAttribute("data-panel") === tool && p.hidden;
            p.hidden = !open;
          });
          ui.querySelectorAll("[data-tool]").forEach(function (b) {
            var panel = ui.querySelector('[data-panel="' + b.getAttribute("data-tool") + '"]');
            if (panel) b.classList.toggle("is-on", !panel.hidden);
          });
        }
      });
      var pending = 0;
      function later() { if (!pending) pending = setTimeout(function () { pending = 0; updateClip(); if (!sheetEl.hidden) showSheet(); }, 60); }
      ui.addEventListener("input", function (e) {
        var t = e.target;
        if (t.hasAttribute("data-cut")) { var a = t.getAttribute("data-cut"); section[a].value = Number(t.value); if (section[a].on) later(); }
        else if (t.hasAttribute("data-boxlo")) { sbox[t.getAttribute("data-boxlo")][0] = Number(t.value); if (sbox.on) later(); }
        else if (t.hasAttribute("data-boxhi")) { sbox[t.getAttribute("data-boxhi")][1] = Number(t.value); if (sbox.on) later(); }
        else if (t.hasAttribute("data-fix-size")) {
          var mm = Number(t.value), key = t.getAttribute("data-fix-size");
          if (mm >= (key === "openH" ? 300 : 50) && mm <= (key === "openH" ? 6000 : 3000)) fix.sizes[key] = mm / 1000;
        }
      });
      ui.addEventListener("change", function (e) {
        var t = e.target;
        if (t.hasAttribute("data-axis")) { sectionOn(t.getAttribute("data-axis"), t.checked); updateClip(); }
        else if (t.hasAttribute("data-boxon")) { sbox.on = t.checked; updateClip(); }
        else if (t.hasAttribute("data-kind")) {
          state.kinds[t.getAttribute("data-kind")] = t.checked;
          apply(); buildCaps(); render();
          if (!sheetEl.hidden) showSheet();
        }
      });
    }

    function showSheet() {
      var axis = activeCut();
      var title = sheetEl.querySelector("b"), body = sheetEl.querySelector(".q3d-sheet-body");
      if (sheetEl.hidden) {
        sheetView = { s: 1, x: 0, y: 0 };
        ui.querySelectorAll("[data-panel]").forEach(function (p) { p.hidden = true; });
        ui.querySelectorAll("[data-tool]").forEach(function (b) { if (b.getAttribute("data-tool") !== "measure") b.classList.remove("is-on"); });
      }
      sheetEl.hidden = false;
      if (!axis) {
        title.textContent = "단면도";
        body.innerHTML = '<p class="q3d-empty">단면 하나만 켜고(단면 상자는 끄고) 다시 눌러 주세요.</p>';
        return;
      }
      var value = section[axis].value;
      if (axis === "y") {
        var at = planAt(value);
        title.textContent = "수평 단면 · 높이 " + value.toFixed(2) + "m" + (at ? " · " + at.building + " " + at.level.label : "");
        var svg = at && options.planSvg ? options.planSvg(at.building, at.level) : null;
        body.innerHTML = svg ? '<div class="qd-floor-canvas">' + svg + '</div>' : '<p class="q3d-empty">이 층의 평면 그림이 없어요.</p>';
        sheetTransform();
        return;
      }
      title.textContent = (axis === "x" ? "횡단면 · X " : "종단면 · Z ") + value.toFixed(2) + "m · " + sectionSide(axis);
      body.innerHTML = sectionSvg(axis);
      sheetTransform();
    }
    var sheetView = { s: 1, x: 0, y: 0 }, sheetDrag = null;
    function sheetTransform() {
      var svg = sheetEl && sheetEl.querySelector(".q3d-sheet-body svg");
      if (!svg) return;
      // through the viewBox when the plan editor is loaded: lines redrawn sharp at every zoom
      var api = window.cblQuantityPlanEdit;
      if (api && api.zoomSvg) { api.zoomSvg(svg, sheetView); return; }
      svg.style.transformOrigin = "0 0";
      svg.style.transform = "translate(" + sheetView.x + "px," + sheetView.y + "px) scale(" + sheetView.s + ")";
    }
    function sheetEvents() {
      var body = sheetEl.querySelector(".q3d-sheet-body");
      body.addEventListener("wheel", function (e) {
        e.preventDefault();
        var r = body.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top;
        var k = e.deltaY > 0 ? 1 / 1.15 : 1.15, s = Math.min(40, Math.max(0.5, sheetView.s * k));
        k = s / sheetView.s;
        sheetView.x = px - (px - sheetView.x) * k; sheetView.y = py - (py - sheetView.y) * k; sheetView.s = s;
        sheetTransform();
      }, { passive: false });
      body.addEventListener("pointerdown", function (e) { body.setPointerCapture(e.pointerId); sheetDrag = { x: e.clientX, y: e.clientY }; });
      body.addEventListener("pointermove", function (e) {
        if (!sheetDrag) return;
        sheetView.x += e.clientX - sheetDrag.x; sheetView.y += e.clientY - sheetDrag.y;
        sheetDrag = { x: e.clientX, y: e.clientY };
        sheetTransform();
      });
      body.addEventListener("pointerup", function () { sheetDrag = null; });
      body.addEventListener("dblclick", function () { sheetView = { s: 1, x: 0, y: 0 }; sheetTransform(); });
    }

    // ── fixing in 3D: pick a member (take it out, cut an opening, fix it in 2D) or draw a wall or a
    // beam on the chosen storey. Kept as the same fixes as the 2D editor, in the sheet's own metres:
    // a point in 3D goes back through the building's placing and the plan's move onto the site. ──
    var fix = { on: false, mode: "pick", picked: null, first: null, marks: new THREE.Group(),
                sizes: { wall: 0.2, beamW: 0.4, beamD: 0.6, openH: 2.1 } };
    scene.add(fix.marks);
    function hitAt(clientX, clientY, skipSlab) {
      var rect = el.getBoundingClientRect();
      var ndc = new THREE.Vector2(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
      raycaster.setFromCamera(ndc, camera);
      var targets = [];
      scene.traverse(function (o) {
        if (o.isMesh && shown(o) && !o.userData.ground && o.userData.kind !== "glass" && o.parent !== measure.marks && o.parent !== fix.marks &&
            !(skipSlab && o.userData.kind === "slab")) targets.push(o);
      });
      var hits = raycaster.intersectObjects(targets, false);
      for (var i = 0; i < hits.length; i++) {
        if (clipPlanes.every(function (pl) { return pl.distanceToPoint(hits[i].point) >= -0.01; })) return hits[i];
      }
      return null;
    }
    function refOf(object) {
      for (var o = object; o; o = o.parent) if (o.userData && o.userData.fixRef) return o.userData.fixRef;
      return null;
    }
    function toPlaced(entry, world) { var p = entry.group.worldToLocal(world.clone()); return [p.x, -p.z, p.y]; }
    function toWorld(entry, q, y) { return entry.group.localToWorld(new THREE.Vector3(q[0], y, -q[1])); }
    function toSheet(plan, q) {
      var m = (plan && plan.moved) || { turn: 0, dx: 0, dy: 0 }, x = q[0] - (m.dx || 0), y = q[1] - (m.dy || 0);
      for (var k = 0; k < (m.turn || 0) % 4; k++) { var t = x; x = y; y = -t; }
      return [Math.round(x * 1000) / 1000, Math.round(y * 1000) / 1000];
    }
    function sheetSize(plan, w, h) { return ((plan && plan.moved && plan.moved.turn) || 0) % 2 ? [h, w] : [w, h]; }
    function segDist(s, q) {
      var dx = s[2] - s[0], dy = s[3] - s[1], len2 = dx * dx + dy * dy || 1e-9;
      var t = Math.max(0, Math.min(1, ((q[0] - s[0]) * dx + (q[1] - s[1]) * dy) / len2));
      return Math.hypot(q[0] - s[0] - dx * t, q[1] - s[1] - dy * t);
    }
    // the member strip along a face line: the parallel face 5 cm to 1.3 m away gives the width
    function strip(lines, q, maxGap) {
      var best = null;
      lines.forEach(function (s) { var d = segDist(s, q); if (d < 1.0 && (!best || d < best.d)) best = { s: s, d: d }; });
      if (!best) return null;
      var s = best.s, dx = s[2] - s[0], dy = s[3] - s[1], len = Math.hypot(dx, dy);
      if (len < 0.05) return null;
      var ux = dx / len, uy = dy / len, pair = null;
      lines.forEach(function (o) {
        if (o === s) return;
        var ox = o[2] - o[0], oy = o[3] - o[1], ol = Math.hypot(ox, oy);
        if (ol < 0.05 || Math.abs(ux * oy / ol - uy * ox / ol) > 0.03) return;
        var side = (o[0] - s[0]) * uy - (o[1] - s[1]) * ux, gap = Math.abs(side);
        if (gap < 0.05 || gap > (maxGap || 1.3)) return;
        var t0 = (o[0] - s[0]) * ux + (o[1] - s[1]) * uy, t1 = (o[2] - s[0]) * ux + (o[3] - s[1]) * uy;
        var lo = Math.max(0, Math.min(t0, t1)), hi = Math.min(len, Math.max(t0, t1));
        if (hi - lo < 0.05) return;
        var dq = Math.abs((q[0] - s[0]) * uy - (q[1] - s[1]) * ux - side / 2);  // the strip under the point first
        if (!pair || dq < pair.dq || (Math.abs(dq - pair.dq) < 0.01 && gap < pair.gap)) pair = { side: side, gap: gap, lo: lo, hi: hi, dq: dq };
      });
      var lo = pair ? pair.lo : 0, hi = pair ? pair.hi : len, half = pair ? pair.side / 2 : 0, nx = uy, ny = -ux;
      return { a: [s[0] + ux * lo + nx * half, s[1] + uy * lo + ny * half], b: [s[0] + ux * hi + nx * half, s[1] + uy * hi + ny * half],
               width: pair ? Math.round(pair.gap * 1000) / 1000 : null };
    }
    function onLine(st, q) {
      var dx = st.b[0] - st.a[0], dy = st.b[1] - st.a[1], len2 = dx * dx + dy * dy || 1e-9;
      var t = ((q[0] - st.a[0]) * dx + (q[1] - st.a[1]) * dy) / len2;
      return [st.a[0] + dx * t, st.a[1] + dy * t];
    }
    function markStrip(entry, a, b, width, y0, y1, color) {
      var dx = b[0] - a[0], dy = b[1] - a[1], len = Math.hypot(dx, dy) || 1, h = (width || 0.2) / 2 + 0.03;
      var nx = -dy / len * h, ny = dx / len * h, c = [[a[0] + nx, a[1] + ny], [b[0] + nx, b[1] + ny], [b[0] - nx, b[1] - ny], [a[0] - nx, a[1] - ny]];
      var pts = [];
      [y0, y1].forEach(function (y) { for (var i = 0; i < 4; i++) { var p0 = toWorld(entry, c[i], y), p1 = toWorld(entry, c[(i + 1) % 4], y); pts.push(p0.x, p0.y, p0.z, p1.x, p1.y, p1.z); } });
      for (var i = 0; i < 4; i++) { var u = toWorld(entry, c[i], y0), v = toWorld(entry, c[i], y1); pts.push(u.x, u.y, u.z, v.x, v.y, v.z); }
      fix.marks.add(lines(THREE, pts, color || 0xffffff, 1));
    }
    function clearFix() {
      fix.picked = null;
      fix.first = null;
      while (fix.marks.children.length) fix.marks.remove(fix.marks.children[0]);
      showPicked();
    }
    function chosenLevel() {
      var b = buildings.filter(function (x) { return x.name === state.building; })[0];
      return b && state.level != null ? { entry: b, lv: b.levels[state.level] } : null;
    }
    function storeyFloor(ref, clientX, clientY, y) {
      var rect = el.getBoundingClientRect();
      var ndc = new THREE.Vector2(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
      raycaster.setFromCamera(ndc, camera);
      var plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), -(ref.entry.outer.position.y + y));
      var out = new THREE.Vector3();
      return raycaster.ray.intersectPlane(plane, out) ? out : null;
    }
    function snapPlaced(plan, q) {
      var best = null;
      ((plan && plan.walls) || []).forEach(function (w) {
        [[w[0], w[1]], [w[2], w[3]]].forEach(function (p) { var d = Math.hypot(p[0] - q[0], p[1] - q[1]); if (d < 0.25 && (!best || d < best.d)) best = { p: p, d: d }; });
      });
      return best ? [best.p[0], best.p[1], q[2]] : q;
    }
    function send(edit, text) {
      // a typical-floor plan is used by many storeys: the fix goes into every one of them
      var used = [];
      buildings.forEach(function (b) {
        b.levels.forEach(function (lv) {
          var plan = edit.kind === "beam" ? lv.top && lv.top.beams : lv.plan;
          if (plan && plan.id === edit.plan) used.push(b.name + " " + lv.data.label);
        });
      });
      status(text + (used.length > 1 ? " 이 평면을 쓰는 " + used[0] + "~" + used[used.length - 1].split(" ").pop() + " (" + used.length + "개 층) 모두에 들어가요." : ""));
      if (options.onEdit) options.onEdit(edit);
    }
    // which member lies nearest a point of a storey (walls and columns of its plan, beams of the plan above)
    function nearestKind(lv, q, wallsOnly) {
      var best = null;
      function consider(kind, d) { if (d < 0.8 && (!best || d < best.d)) best = { kind: kind, d: d }; }
      ((lv.plan.walls || []).concat((lv.plan.user || {}).walls || [])).forEach(function (s) { consider("wall", segDist(s, q)); });
      if (wallsOnly) return best && best.kind;
      (lv.plan.cols || []).forEach(function (c) {
        var xs = c.map(function (p) { return p[0]; }), ys = c.map(function (p) { return p[1]; });
        var inside = q[0] >= Math.min.apply(null, xs) && q[0] <= Math.max.apply(null, xs) && q[1] >= Math.min.apply(null, ys) && q[1] <= Math.max.apply(null, ys);
        if (inside) consider("col", 0);
      });
      ((lv.top && lv.top.beams && lv.top.beams.beams) || []).forEach(function (s) { consider("beam", segDist(s, q) + 0.05); });
      return best && best.kind;
    }
    function onFixClick(e) {
      var mode = fix.mode;
      if (mode === "wall" || mode === "beam") {
        var ref = chosenLevel();
        if (!ref) { status("위에서 동과 층을 먼저 고르세요. 그 층 바닥에 그려요."); return; }
        var level = ref.lv.data, plan = mode === "beam" ? ref.lv.top && ref.lv.top.beams : ref.lv.plan;
        if (!plan || !plan.id) { status(mode === "beam" ? "이 층 위에 슬래브 평면이 없어 보를 넣을 수 없어요." : "이 층 평면을 찾지 못했어요."); return; }
        var y = mode === "beam" ? level.elev + level.height - 0.3 : level.elev;
        var w = storeyFloor(ref, e.clientX, e.clientY, y);
        if (!w) { status("층 바닥 위를 눌러 주세요."); return; }
        var q = snapPlaced(ref.lv.plan, toPlaced(ref.entry, w));
        if (!fix.first) {
          fix.first = { q: q, ref: ref };
          markStrip(ref.entry, [q[0] - 0.05, q[1]], [q[0] + 0.05, q[1]], 0.1, y, y + 0.3, 0x22d3ee);
          render();
          status((mode === "wall" ? "벽" : "보") + " 끝점을 누르세요.");
          return;
        }
        var a = fix.first.q;
        clearFix();
        if (Math.hypot(q[0] - a[0], q[1] - a[1]) < 0.05) { status("두 점이 너무 가까워요."); return; }
        var edit = { plan: plan.id, op: "add", kind: mode, a: toSheet(plan, a), b: toSheet(plan, q) };
        if (mode === "wall") edit.t = fix.sizes.wall; else { edit.w = fix.sizes.beamW; edit.d = fix.sizes.beamD; }
        send(edit, (mode === "wall" ? "벽" : "보") + " " + Math.hypot(q[0] - a[0], q[1] - a[1]).toFixed(2) + "m를 넣었어요.");
        return;
      }
      // a chosen storey: the point at mid-height under the pointer (works from straight above, where
      // a ray runs along the wall faces); else the member the ray meets, through the slabs
      var ref2 = chosenLevel(), kind = null, placed = null;
      if (ref2) {
        var mid = storeyFloor(ref2, e.clientX, e.clientY, ref2.lv.data.elev + ref2.lv.data.height / 2);
        if (mid) placed = toPlaced(ref2.entry, mid);
      } else {
        var hit = hitAt(e.clientX, e.clientY, true);
        ref2 = hit && refOf(hit.object);
        if (hit && ref2) { kind = hit.object.userData.kind; placed = toPlaced(ref2.entry, hit.point); }
      }
      if (!ref2 || !placed) { status("모델 위를 눌러 주세요."); return; }
      var lv = ref2.lv, lvData = lv.data;
      if (mode === "mark") {  // mark it on the plan, where the AI can be asked about it
        if (options.onFix2d) options.onFix2d({ building: ref2.entry.name, level: lv.index, point: toSheet(lv.plan, placed), tool: "mark" });
        return;
      }
      if (!kind || mode === "opening") kind = nearestKind(lv, placed, mode === "opening");
      if (!kind) { status("가까운 벽·보·기둥이 없어요. 부재 위를 눌러 주세요."); return; }
      if (mode === "opening") {
        if (kind !== "wall") { status("개구부는 벽 위를 눌러요."); return; }
        if (!fix.first) {
          var wall = strip(((lv.plan.walls || []).concat((lv.plan.user || {}).walls || [])), placed);
          if (!wall) { status("벽을 찾지 못했어요. 벽 면 위를 눌러 주세요."); return; }
          fix.first = { wall: wall, q: onLine(wall, placed), ref: ref2 };
          markStrip(ref2.entry, wall.a, wall.b, wall.width, lvData.elev, lvData.elev + lvData.height, 0xc084fc);
          render();
          status("개구부 끝점을 같은 벽 위에서 누르세요 (벽 두께 " + Math.round((wall.width || fix.sizes.wall) * 1000) + "mm).");
          return;
        }
        var first = fix.first;
        clearFix();
        if (first.ref.lv !== lv) { status("같은 층의 같은 벽 위를 눌러 주세요."); return; }
        var b2 = onLine(first.wall, placed);
        if (Math.hypot(b2[0] - first.q[0], b2[1] - first.q[1]) < 0.1) { status("개구부가 너무 좁아요."); return; }
        send({ plan: lv.plan.id, op: "add", kind: "opening", a: toSheet(lv.plan, first.q), b: toSheet(lv.plan, b2),
               t: first.wall.width || fix.sizes.wall, h: fix.sizes.openH },
             "개구부 " + Math.hypot(b2[0] - first.q[0], b2[1] - first.q[1]).toFixed(2) + "m × " + fix.sizes.openH.toFixed(2) + "m를 냈어요.");
        return;
      }
      // pick: what is under the pointer
      clearFix();
      var picked = null;
      if (kind === "wall") {
        var st = strip(lv.plan.walls || [], placed);
        if (st) picked = { kind: "wall", plan: lv.plan, a: st.a, b: st.b, t: st.width || fix.sizes.wall };
      } else if (kind === "beam") {
        var bp = lv.top && lv.top.beams, sb = bp && strip(bp.beams || [], placed);
        if (sb) picked = { kind: "beam", plan: bp, a: sb.a, b: sb.b, w: sb.width || fix.sizes.beamW };
      } else if (kind === "col") {
        var bestCol = null;
        (lv.plan.cols || []).forEach(function (c) {
          var xs = c.map(function (p) { return p[0]; }), ys = c.map(function (p) { return p[1]; });
          var cx = (Math.min.apply(null, xs) + Math.max.apply(null, xs)) / 2, cy = (Math.min.apply(null, ys) + Math.max.apply(null, ys)) / 2;
          var d = Math.hypot(cx - placed[0], cy - placed[1]);
          if (d < 1.5 && (!bestCol || d < bestCol.d)) bestCol = { d: d, c: [cx, cy], w: Math.max.apply(null, xs) - Math.min.apply(null, xs), h: Math.max.apply(null, ys) - Math.min.apply(null, ys) };
        });
        if (bestCol) picked = { kind: "column", plan: lv.plan, c: bestCol.c, w: bestCol.w, h: bestCol.h };
      }
      if (!picked) { status(kind === "slab" ? "슬래브는 2D에서 고쳐요. 벽·보·기둥을 눌러 주세요." : "부재를 찾지 못했어요."); return; }
      picked.ref = ref2;
      picked.point = toSheet(lv.plan, placed);
      fix.picked = picked;
      var y0 = picked.kind === "beam" ? lvData.elev + lvData.height - 0.75 : lvData.elev, y1 = lvData.elev + lvData.height;
      if (picked.kind === "column") markStrip(ref2.entry, [picked.c[0] - picked.w / 2, picked.c[1]], [picked.c[0] + picked.w / 2, picked.c[1]], picked.h, y0, y1);
      else markStrip(ref2.entry, picked.a, picked.b, picked.t || picked.w, y0, y1);
      render();
      showPicked();
    }
    function showPicked() {
      var box = ui && ui.querySelector("[data-fix-picked]");
      if (!box) return;
      var p = fix.picked;
      if (!p) { box.hidden = true; return; }
      var name = { wall: "벽", beam: "보", column: "기둥" }[p.kind];
      var size = p.kind === "column" ? Math.round(p.w * 1000) + "×" + Math.round(p.h * 1000) + "mm" :
        Math.hypot(p.b[0] - p.a[0], p.b[1] - p.a[1]).toFixed(2) + "m · " + (p.kind === "wall" ? "두께 " + Math.round(p.t * 1000) : "폭 " + Math.round(p.w * 1000)) + "mm";
      box.hidden = false;
      box.innerHTML = '<b>' + escapeXml(p.ref.entry.name + " " + p.ref.lv.data.label) + ' · ' + name + '</b> <span>' + size + '</span>' +
        '<div class="q3d-row"><button type="button" data-fix-act="remove">이 ' + name + ' 빼기</button>' +
        (p.kind === "wall" ? '<button type="button" data-fix-act="opening">이 벽에 개구부</button>' : '') +
        '<button type="button" data-fix-act="2d">2D에서 이 자리</button></div>';
    }
    function pickedAction(act) {
      var p = fix.picked;
      if (!p) return;
      if (act === "2d") { if (options.onFix2d) options.onFix2d({ building: p.ref.entry.name, level: p.ref.lv.index, point: p.point }); return; }
      if (act === "opening") { setFixMode("opening"); status("개구부 시작점을 이 벽 위에서 누르세요."); return; }
      var edit = { plan: p.plan.id, op: "remove", kind: p.kind };
      if (p.kind === "column") {
        var size = sheetSize(p.plan, p.w, p.h);
        Object.assign(edit, { c: toSheet(p.plan, p.c), w: Math.max(size[0], 0.05), h: Math.max(size[1], 0.05) });
      } else {
        Object.assign(edit, { a: toSheet(p.plan, p.a), b: toSheet(p.plan, p.b) });
        if (p.kind === "wall") edit.t = p.t; else { edit.w = p.w; edit.d = fix.sizes.beamD; }
      }
      clearFix();
      send(edit, { wall: "벽", beam: "보", column: "기둥" }[edit.kind] + "을(를) 뺐어요 (수량에서 빠져요).");
    }
    function setFixMode(mode) {
      fix.mode = mode;
      fix.first = null;
      ui.querySelectorAll("[data-fix-mode]").forEach(function (b) { b.classList.toggle("is-on", b.getAttribute("data-fix-mode") === mode); });
      status({ pick: "고칠 벽·보·기둥을 누르세요.", wall: "벽 그리기: 위에서 고른 층 바닥에 시작점과 끝점을 누르세요.",
               beam: "보 그리기: 위에서 고른 층 위 슬래브 밑에 시작점과 끝점을 누르세요.", opening: "개구부: 벽 위에서 시작점과 끝점을 누르세요.",
               mark: "표시·AI: 이상한 곳을 누르면 그 자리 평면이 열려요. 동그라미로 감싸고 적으면 AI가 고칠 안을 내요." }[mode]);
    }


    // ── one member's bars up close (rebar mode with a storey chosen): tap a column, beam or wall and
    // its bars are drawn at their size (main bars, hoops and stirrups, the laps beside them), the
    // camera comes close and a card reads them out ──
    var detail = { group: null, lv: null, prev: null, faded: [] };
    var unitCyl = new THREE.CylinderGeometry(1, 1, 1, 10, 1);
    function hex(color) { return "#" + ("000000" + Number(color).toString(16)).slice(-6); }
    function clearDetail(keepCamera) {
      if (detail.group && detail.group.parent) detail.group.parent.remove(detail.group);
      if (detail.group) detail.group.children.forEach(function (c) { c.material.dispose(); if (c.dispose) c.dispose(); });
      if (detail.lv && detail.lv.rebar) detail.lv.rebar.object.children.forEach(function (c) {
        if (c.userData.op != null) { c.material.opacity = c.userData.op; c.userData.op = null; }
      });
      detail.faded.forEach(function (f) { f[0].opacity = f[1]; });
      detail.faded = [];
      if (!keepCamera && detail.prev) {
        orbit.target.copy(detail.prev.target); orbit.radius = detail.prev.radius; orbit.theta = detail.prev.theta; orbit.phi = detail.prev.phi;
        place();
      }
      detail.group = null; detail.lv = null; detail.prev = null;
      var box = ui && ui.querySelector("[data-rebar-info]");
      if (box) box.hidden = true;
    }
    function barSet() {
      var byColor = {};
      function bar(color, a, b, r) { (byColor[color] = byColor[color] || []).push([a, b, r]); }
      function ring(color, pts, y, r) {
        for (var i = 0; i < pts.length; i++) { var a = pts[i], z = pts[(i + 1) % pts.length]; bar(color, [a[0], y, -a[1]], [z[0], y, -z[1]], r); }
      }
      function build() {
        var g = new THREE.Group(), up = new THREE.Vector3(0, 1, 0), m = new THREE.Matrix4(), q = new THREE.Quaternion();
        var sc = new THREE.Vector3(), pos = new THREE.Vector3(), dir = new THREE.Vector3(), a = new THREE.Vector3(), b = new THREE.Vector3();
        Object.keys(byColor).forEach(function (color) {
          var list = byColor[color], c = Number(color);
          var mesh = new THREE.InstancedMesh(unitCyl, new THREE.MeshStandardMaterial({ color: c, roughness: 0.4, metalness: 0.3, emissive: c, emissiveIntensity: 0.3 }), list.length);
          list.forEach(function (it, i) {
            a.fromArray(it[0]); b.fromArray(it[1]);
            dir.subVectors(b, a);
            var len = dir.length() || 1e-3;
            q.setFromUnitVectors(up, dir.multiplyScalar(1 / len));
            pos.addVectors(a, b).multiplyScalar(0.5);
            sc.set(it[2], len, it[2]);
            m.compose(pos, q, sc);
            mesh.setMatrixAt(i, m);
          });
          mesh.instanceMatrix.needsUpdate = true;
          g.add(mesh);
        });
        return g;
      }
      return { bar: bar, ring: ring, build: build };
    }
    function radius(d) { return Math.max((Number(d) || 10) / 2000, 0.005); }
    function sp(s) { return "@" + Math.round((s || 0) * 1000); }
    function swatch(color) { return '<i style="background:' + hex(color) + '"></i>'; }
    function inset(poly, by) {
      var cx = 0, cy = 0;
      poly.forEach(function (p) { cx += p[0]; cy += p[1]; });
      cx /= poly.length; cy /= poly.length;
      return { c: [cx, cy], pts: poly.map(function (p) {
        var dx = p[0] - cx, dy = p[1] - cy, r = Math.hypot(dx, dy) || 1, k = Math.max(0.2, 1 - by * Math.SQRT2 / r);
        return [cx + dx * k, cy + dy * k];
      }) };
    }
    function perimeterPoints(pts, n) {
      var sides = [], per = 0, out = [];
      for (var i = 0; i < pts.length; i++) { var a = pts[i], z = pts[(i + 1) % pts.length], l = Math.hypot(z[0] - a[0], z[1] - a[1]); sides.push([a, z, l]); per += l; }
      for (var k = 0; k < n; k++) {
        var at = per * k / n;
        for (var j = 0; j < sides.length; j++) {
          if (at <= sides[j][2] || j === sides.length - 1) {
            var f = sides[j][2] ? Math.min(1, at / sides[j][2]) : 0;
            out.push([sides[j][0][0] + (sides[j][1][0] - sides[j][0][0]) * f, sides[j][0][1] + (sides[j][1][1] - sides[j][0][1]) * f]);
            break;
          }
          at -= sides[j][2];
        }
      }
      return out;
    }
    function rebarHint() {
      if (state.mode === "rebar" && state.level != null) status("벽·기둥·보를 누르면 그 부재 철근을 크게 보여 드려요");
      else if (statusEl && /크게 보여 드려요/.test(statusEl.textContent)) status("");
    }
    function rebarTap(e) {
      var ref = chosenLevel();
      if (!ref) return;
      camera.updateMatrixWorld();  // the camera as last placed, even before the next frame is drawn
      var lv = ref.lv, data = lv.data, plan = lv.plan, t = slabThickness(data), top = data.elev + data.height, under = top - t;
      var spec = (state.rebarSpec && state.rebarSpec[ref.entry.name + "|" + data.key]) || {}, known = !!state.rebarSpec;
      var pw = storeyFloor(ref, e.clientX, e.clientY, data.elev + (under - data.elev) / 2);
      var pb = storeyFloor(ref, e.clientX, e.clientY, under - BEAM_DEPTH / 2);
      var qw = pw && toPlaced(ref.entry, pw), qb = pb && toPlaced(ref.entry, pb), best = null;
      function consider(d, item) { if (!best || d < best.d) best = Object.assign({ d: d }, item); }
      function centreDist(w, q) {
        var h = w.t / 2, a = [w.a[0] + w.n[0] * h, w.a[1] + w.n[1] * h];
        return segDist([a[0], a[1], a[0] + w.u[0] * w.len, a[1] + w.u[1] * w.len], q) - h;
      }
      if (qw) {
        (plan.cols || []).concat((plan.user || {}).cols || []).forEach(function (c) {
          if (c.length < 3) return;
          var xs = c.map(function (p) { return p[0]; }), ys = c.map(function (p) { return p[1]; });
          if (qw[0] >= Math.min.apply(null, xs) - 0.1 && qw[0] <= Math.max.apply(null, xs) + 0.1 &&
              qw[1] >= Math.min.apply(null, ys) - 0.1 && qw[1] <= Math.max.apply(null, ys) + 0.1) consider(0, { kind: "column", poly: c });
        });
        var walls = solidsOf(plan).walls.map(function (w) { return { w: w, from: data.elev }; });
        if (plan.rise) walls = walls.concat(solidsOf(plan.rise).walls.map(function (w) { return { w: w, from: data.elev + (plan.rise.from || 0) }; }));
        walls.forEach(function (it) { var d = centreDist(it.w, qw); if (d < 0.25 && it.w.len >= 0.15) consider(d + 0.01, { kind: "wall", w: it.w, from: it.from, q: qw }); });
      }
      if (qb && lv.top) {
        beamsUnder(solidsOf(lv.top.beams).beams, lv.top.slab).forEach(function (bm) {
          var d = centreDist(bm, qb);
          if (d < 0.3 && bm.len >= 0.2) consider(d + 0.02, { kind: "beam", b: bm });
        });
      }
      if (!best) { status("벽·기둥·보 위를 눌러 주세요. 그 부재의 철근을 크게 보여 드려요."); return; }
      var prev = detail.prev;
      clearDetail(true);
      detail.prev = prev || { target: orbit.target.clone(), radius: orbit.radius, theta: orbit.theta, phi: orbit.phi };
      var set = barSet(), rows = [], title = "", centre, size, face = null;
      var lapNote = "이음 길이를 일반사항 표에서 못 읽어 이음은 그리지 않았어요";
      if (best.kind === "column") {
        var cs = spec.column || { n: 8, d: 22, grade: "SD400" }, hoop = cs.hoop || { d: 10, s_mid: 0.2, s_end: 0.2, grade: "SD400" };
        var xs = best.poly.map(function (p) { return p[0]; }), ys = best.poly.map(function (p) { return p[1]; });
        var cw = Math.max.apply(null, xs) - Math.min.apply(null, xs), chh = Math.max.apply(null, ys) - Math.min.apply(null, ys);
        var hoopIn = inset(best.poly, 0.04 + radius(hoop.d)), mainIn = inset(best.poly, 0.04 + 2 * radius(hoop.d) + radius(cs.d));
        var bottom = data.elev + 0.02, colTop = top - 0.05, lap = Math.min(cs.lap || 0, under - data.elev), mc = gradeColor(cs.grade);
        perimeterPoints(mainIn.pts, Math.max(4, cs.n || 8)).forEach(function (pt) {
          set.bar(mc, [pt[0], bottom, -pt[1]], [pt[0], colTop, -pt[1]], radius(cs.d) * 1.1);
          if (lap > 0.05) {
            var k = 2.2 * radius(cs.d) / (Math.hypot(pt[0] - mainIn.c[0], pt[1] - mainIn.c[1]) || 1);
            var lx = pt[0] + (mainIn.c[0] - pt[0]) * k, ly = pt[1] + (mainIn.c[1] - pt[1]) * k;
            set.bar(LAP_COLOR, [lx, bottom, -ly], [lx, data.elev + lap, -ly], radius(cs.d));
          }
        });
        var span = under - 0.05 - (data.elev + 0.05), zone = Math.min(Math.max(span / 6, Math.max(cw, chh), 0.45), span / 2);
        var sEnd = Math.max(hoop.s_end || hoop.s_mid || 0.2, 0.05), sMid = Math.max(hoop.s_mid || sEnd, 0.05), hr = radius(hoop.d), y0 = data.elev + 0.05, y1 = under - 0.05, y;
        for (y = y0; y <= y0 + zone + 1e-6; y += sEnd) set.ring(HOOP_COLOR, hoopIn.pts, y, hr);
        for (y = y0 + zone + sMid; y < y1 - zone - 1e-6; y += sMid) set.ring(HOOP_COLOR, hoopIn.pts, y, hr);
        for (y = y1 - zone; y <= y1 + 1e-6; y += sEnd) set.ring(HOOP_COLOR, hoopIn.pts, y, hr);
        title = "기둥 " + Math.round(cw * 1000) + "×" + Math.round(chh * 1000);
        rows.push(swatch(mc) + "주근 " + (cs.n || 8) + "-D" + (cs.d || 22) + " " + (cs.grade || "SD400") + (spec.column ? "" : " (일람표 없음 · 가정)"));
        rows.push(swatch(HOOP_COLOR) + "띠철근 D" + (hoop.d || 10) + " " + (hoop.grade || "SD400") + " · 위·아래 끝 " + zone.toFixed(2) + "m " + sp(sEnd) + " · 가운데 " + sp(sMid));
        rows.push(swatch(LAP_COLOR) + (lap > 0.05 ? "이음 " + lap.toFixed(2) + "m · 층 바닥 위에서 아래층 주근과 겹쳐요" : lapNote));
        centre = [mainIn.c[0], (data.elev + top) / 2, -mainIn.c[1]];
        size = [Math.max(cw, chh) * 1.6, data.height];
      } else if (best.kind === "beam") {
        var bm = best.b, bs = spec.beam || { d: 10, s: 0.2, grade: "SD400" }, cover = Math.min(0.04, bm.t / 4);
        var tb = bs.top || { n: 3, d: 22, grade: bs.grade }, bb = bs.bottom || { n: 3, d: 22, grade: bs.grade };
        var drop = beamDrop(options.beamSizes, ref.entry.name, data.key, lv.top.beams, bm, t);
        var yTop = top - 0.05, yBottom = under - drop + 0.05;
        var at = function (s2, o) { return [bm.a[0] + bm.u[0] * s2 + bm.n[0] * o, bm.a[1] + bm.u[1] * s2 + bm.n[1] * o]; };
        var lapsSaid = [];
        [[tb, yTop - radius(bs.d) * 2 - radius(tb.d), -1, true, "상부근"], [bb, yBottom + radius(bs.d) * 2 + radius(bb.d), 1, false, "하부근"]].forEach(function (row) {
          var bars = row[0], count = Math.max(2, Math.min(bars.n || 3, 12)), color = gradeColor(bars.grade || bs.grade);
          var laps = beamLaps(bm.len, bars.lap, row[3], spec.stock);
          for (var k = 0; k < count; k++) {
            var o = cover + 0.012 + (bm.t - 2 * cover - 0.024) * (count === 1 ? 0.5 : k / (count - 1));
            var p0 = at(0.03, o), p1 = at(bm.len - 0.03, o);
            set.bar(color, [p0[0], row[1], -p0[1]], [p1[0], row[1], -p1[1]], radius(bars.d) * 1.1);
            laps.forEach(function (lp) {
              var q0 = at(lp[0], o), q1 = at(lp[1], o), yy = row[1] + row[2] * 2.2 * radius(bars.d);
              set.bar(LAP_COLOR, [q0[0], yy, -q0[1]], [q1[0], yy, -q1[1]], radius(bars.d));
            });
          }
          rows.push(swatch(color) + row[4] + " " + (bars.n || 3) + "-D" + (bars.d || 22) + " " + (bars.grade || bs.grade || "SD400"));
          if (laps.length) lapsSaid.push(row[4] + " " + laps.length + "곳 " + (bars.lap || 0).toFixed(2) + "m");
        });
        var sStep = Math.max(bs.s || 0.2, 0.05), sr = radius(bs.d);
        for (var s2 = 0.05; s2 < bm.len - 0.02; s2 += sStep) {
          var p = at(s2, cover), q = at(s2, bm.t - cover);
          set.bar(HOOP_COLOR, [p[0], yBottom, -p[1]], [q[0], yBottom, -q[1]], sr);
          set.bar(HOOP_COLOR, [p[0], yTop, -p[1]], [q[0], yTop, -q[1]], sr);
          set.bar(HOOP_COLOR, [p[0], yBottom, -p[1]], [p[0], yTop, -p[1]], sr);
          set.bar(HOOP_COLOR, [q[0], yBottom, -q[1]], [q[0], yTop, -q[1]], sr);
        }
        title = "보 " + Math.round(bm.t * 1000) + "×" + Math.round((drop + t) * 1000) + " · 길이 " + bm.len.toFixed(2) + "m";
        rows.push(swatch(HOOP_COLOR) + "늑근 D" + (bs.d || 10) + " " + (bs.grade || "SD400") + " " + sp(sStep) + (spec.beam ? "" : " (일람표 없음 · 가정)"));
        rows.push(swatch(LAP_COLOR) + (lapsSaid.length ? "이음 " + lapsSaid.join(" · ") + " (정척 " + (spec.stock || 10) + "m보다 길어요)" :
          ((tb.lap || bb.lap) ? "정척 " + (spec.stock || 10) + "m 안이라 이음 없이 한 가닥이에요" : lapNote)));
        var mid = at(bm.len / 2, bm.t / 2);
        centre = [mid[0], (yTop + yBottom) / 2, -mid[1]];
        size = [Math.min(bm.len, 3 + bm.len * 0.4), drop + 0.6];  // a long beam: its middle, the ends run on
        face = { n: bm.n, phi: 1.3 };
      } else {
        var w = best.w, wv = spec.wall_vertical || { d: 13, s: 0.2, grade: "SD400" }, wh = spec.wall_horizontal || { d: 10, s: 0.2, grade: "SD400" };
        var along = (best.q[0] - w.a[0]) * w.u[0] + (best.q[1] - w.a[1]) * w.u[1];
        var from = w.len > 6 ? Math.min(Math.max(along - 3, 0), w.len - 6) : 0, to = Math.min(w.len, from + 6);
        var layers = w.t >= 0.15 && (spec.wall_layers || 2) >= 2 ? [0.05, w.t - 0.05] : [w.t / 2];
        var low = Math.max(data.elev + 0.02, best.from + 0.02), high = under - 0.05, wl = Math.min(wv.lap || 0, high - low), vc = gradeColor(wv.grade), hc = gradeColor(wh.grade);
        layers.forEach(function (o) {
          var x0 = w.a[0] + w.n[0] * o, y0 = w.a[1] + w.n[1] * o, oh = (o < w.t / 2 ? 1 : -1) * (radius(wv.d) + radius(wh.d));
          for (var s3 = from + 0.06; s3 < to; s3 += Math.max(wv.s, 0.08)) {
            var x = x0 + w.u[0] * s3, yv = y0 + w.u[1] * s3;
            set.bar(vc, [x, low, -yv], [x, high, -yv], radius(wv.d) * 1.1);
            if (wl > 0.05 && best.from <= data.elev + 0.01) {
              var lx = x + w.u[0] * 2.2 * radius(wv.d), ly = yv + w.u[1] * 2.2 * radius(wv.d);
              set.bar(LAP_COLOR, [lx, low, -ly], [lx, low + wl, -ly], radius(wv.d));
            }
          }
          var hx0 = x0 + w.n[0] * oh, hy0 = y0 + w.n[1] * oh;
          for (var h = low + 0.05; h < high; h += Math.max(wh.s, 0.08)) {
            set.bar(hc, [hx0 + w.u[0] * from, h, -(hy0 + w.u[1] * from)], [hx0 + w.u[0] * to, h, -(hy0 + w.u[1] * to)], radius(wh.d));
          }
        });
        title = "벽 두께 " + Math.round(w.t * 1000) + " · 길이 " + w.len.toFixed(2) + "m" + (w.len > 6 ? " (6m만 크게)" : "");
        rows.push(swatch(vc) + "수직근 D" + (wv.d || 13) + " " + sp(wv.s) + " " + (wv.grade || "SD400") + " · " + layers.length + "겹" + (spec.wall_vertical ? "" : " (일람표 없음 · 가정)"));
        rows.push(swatch(hc) + "수평근 D" + (wh.d || 10) + " " + sp(wh.s) + " " + (wh.grade || "SD400"));
        rows.push(swatch(LAP_COLOR) + (wl > 0.05 && best.from <= data.elev + 0.01 ? "이음 " + wl.toFixed(2) + "m · 층 바닥 위에서 아래층 수직근과 겹쳐요" :
          (best.from > data.elev + 0.01 ? "주차장 지붕 위로 이어지는 벽이에요" : lapNote)));
        var mw = [w.a[0] + w.u[0] * (from + to) / 2 + w.n[0] * w.t / 2, w.a[1] + w.u[1] * (from + to) / 2 + w.n[1] * w.t / 2];
        centre = [mw[0], (low + high) / 2, -mw[1]];
        size = [to - from, high - low];
        face = { n: w.n, phi: 1.22 };
      }
      detail.group = set.build();
      useClip(detail.group);
      lv.group.add(detail.group);
      detail.lv = lv;
      if (lv.rebar) lv.rebar.object.children.forEach(function (c) { c.userData.op = c.material.opacity; c.material.opacity = c.userData.op * 0.12; });
      // the concrete round it all but gone, so the bars read
      buildings.forEach(function (b) {
        b.levels.forEach(function (l) {
          (l.mass || []).forEach(function (m) {
            if (!m.material || m.material.opacity == null) return;
            detail.faded.push([m.material, m.material.opacity]);
            m.material.opacity = Math.min(m.material.opacity, 0.05);
          });
        });
      });
      orbit.target.copy(lv.group.localToWorld(new THREE.Vector3(centre[0], centre[1], centre[2])));
      // near enough that the member fills the screen across and up (a phone held upright is narrow),
      // the card at the bottom left out
      var vfov = perspective.fov * Math.PI / 180, hfov = 2 * Math.atan(Math.tan(vfov / 2) * perspective.aspect);
      orbit.radius = Math.min(Math.max(1.15 * Math.max(size[0] / 2 / Math.tan(hfov / 2), size[1] / 2 / Math.tan(vfov / 2) / 0.6), 2.6), 24);
      orbit.target.y -= orbit.radius * Math.tan(vfov / 2) * 0.08;  // between the toolbar at the top and the card at the bottom
      lv.group.updateMatrixWorld(true);
      if (face) {
        // looking at the wall's or beam's face, a little from the side, from the side the camera was on
        var nw = new THREE.Vector3(face.n[0], 0, -face.n[1]).transformDirection(lv.group.matrixWorld);
        var was = new THREE.Vector3(Math.cos(orbit.theta), 0, Math.sin(orbit.theta));
        if (nw.dot(was) < 0) nw.negate();
        orbit.theta = Math.atan2(nw.z, nw.x) + 0.4;
        orbit.phi = face.phi;
      } else {
        orbit.phi = 1.15;
      }
      place();
      var box = ui && ui.querySelector("[data-rebar-info]");
      if (box) {
        box.hidden = false;
        box.innerHTML = '<header><b>' + escapeXml(ref.entry.name + " " + (data.label || data.key)) + ' · ' + escapeXml(title) + '</b>' +
          '<button type="button" data-rebar-close>닫기</button></header>' +
          rows.map(function (r) { return '<p>' + r + '</p>'; }).join("") +
          (known ? "" : '<p class="q3d-note">철근 산출 전이라 기본 배근으로 그렸어요.</p>');
      }
      status("");
      render();
    }

    var down = null;
    el.addEventListener("pointerdown", function (e) { down = { x: e.clientX, y: e.clientY }; });
    el.addEventListener("pointerup", function (e) {
      if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4) return;
      if (fix.on) { onFixClick(e); return; }
      if (!measure.on && state.mode === "rebar" && state.level != null) { rebarTap(e); return; }
      if (!measure.on) return;
      var p = pick(e.clientX, e.clientY);
      if (p) addMeasurePoint(p); else status("모델 위를 눌러 주세요");
    });
    buildUi();


    place();
    apply();
    fit();

    function setColorBy(mode) {
      state.colorBy = mode === "storey" ? "storey" : "member";
      var b = ui && ui.querySelector("[data-color]");
      if (b) { b.textContent = state.colorBy === "storey" ? "색: 층" : "색: 부재"; b.classList.toggle("is-on", state.colorBy === "storey"); }
      apply();
    }
    function setExplode(gap) {
      state.explode = Math.max(0, Number(gap) || 0);
      var b = ui && ui.querySelector("[data-explode]");
      if (b) b.classList.toggle("is-on", state.explode > 0);
      apply();
      fit();
    }
    function setOnly(on) {
      state.only = !!on;
      var b = ui && ui.querySelector("[data-only]");
      if (b) b.classList.toggle("is-on", state.only);
      apply();
    }
    return {
      setColorBy: setColorBy,
      setExplode: setExplode,
      setOnly: setOnly,
      buildings: function () { return buildings.map(function (b) { return b.name; }); },
      levels: function (name) {
        var b = buildings.filter(function (x) { return x.name === name; })[0];
        return b ? b.levels.map(function (lv) { return lv.data; }) : [];
      },
      setMode: function (mode) { clearDetail(true); state.mode = mode; apply(); rebarHint(); },
      setBuilding: function (name) { clearDetail(true); state.building = name || null; state.level = null; apply(); fit(); resetRanges(); },
      setLevel: function (index) {
        clearDetail(true);
        state.level = index == null ? null : index;
        apply(); fit();
        // one storey's bars: closer, so each bar, hoop and stirrup can be told apart
        if (state.mode === "rebar" && state.level != null) { orbit.radius *= 0.55; place(); render(); }
        rebarHint();
      },
      // tap a member in rebar mode: its bars up close (also for tests: {building, level, kind, x, y})
      rebarDetail: function (clientX, clientY) { rebarTap({ clientX: clientX, clientY: clientY }); return !!detail.group; },
      closeRebarDetail: function () { clearDetail(); render(); },
      fit: fit,
      resize: resize,
      // formwork area (m²) by level for one building, built on demand
      formwork: function (name) {
        var b = buildings.filter(function (x) { return x.name === name; })[0];
        if (!b) return [];
        return b.levels.map(function (lv) {
          var f = formFor(b, lv);
          f.group.visible = state.mode === "form" && (state.level == null || state.level === lv.index) &&
            (!state.building || state.building === b.name);
          return { label: lv.data.label, basement: f.basement, wall: f.area.wall, gang: f.area.gang, slab: f.area.slab,
                   beam: f.area.beam, beam_bottom: f.area.beamBottom, approximate: f.basement || !lv.top || !!lv.top.slab.slab_approximate };
        });
      },
      rebarBars: function (name, index) {
        var b = buildings.filter(function (x) { return x.name === name; })[0];
        return b && b.levels[index] ? rebarFor(b, b.levels[index]).bars : 0;
      },
      summary: function () {
        var storeys = 0, basements = 0, slab = 0;
        buildings.forEach(function (b) {
          b.levels.forEach(function (lv) {
            if (lv.data.key.charAt(0) === "B") basements = Math.max(basements, Number(lv.data.key.slice(1)) || 0);
            else if (/^\d+$/.test(lv.data.key)) storeys = Math.max(storeys, Number(lv.data.key));
            slab += lv.plan.slab_area || 0;
          });
        });
        var site = model.site || {};
        return { buildings: buildings.length, storeys: storeys, basements: basements, slab: slab,
                 host: site.host || null, placed: site.placed || [], beside: site.host ? (site.beside || []) : [],
                 kinds: buildings.map(function (b) { return b.kind; }) };
      },
      snapshot: function () { renderer.render(scene, camera); return renderer.domElement.toDataURL("image/png"); },
      setView: setView,
      setSection: function (axis, value, on) {
        if (!section[axis]) return;
        if (value != null) section[axis].value = value;
        sectionOn(axis, on !== false);
        var box = ui && ui.querySelector('[data-axis="' + axis + '"]');
        if (box) box.checked = section[axis].on;
        updateClip();
      },
      cut: function (axis, value) { return cutRects(axis, value); },
      sectionSvg: function (axis) { return sectionSvg(axis); },
      clipCount: function () { return clipPlanes.length; },
      resetRanges: resetRanges,
      // the server's floor rebar: each storey's bar spacing and grade for the drawing
      setRebar: function (rebar) {
        var spec = {};
        ((rebar && rebar.buildings) || []).forEach(function (b) {
          (b.rows || []).forEach(function (r) { spec[b.name + "|" + r.key] = r.draw || {}; });
        });
        state.rebarSpec = spec;
        clearRebar();
        apply();
      },
      getState: function () {
        return { mode: state.mode, building: state.building, level: state.level, kinds: Object.assign({}, state.kinds), rebarSpec: state.rebarSpec,
                 colorBy: state.colorBy, only: state.only, explode: state.explode,
                 orbit: { theta: orbit.theta, phi: orbit.phi, radius: orbit.radius, target: orbit.target.toArray() },
                 ortho: camera === orthographic,
                 fix: { on: fix.on, mode: fix.mode, sizes: Object.assign({}, fix.sizes), said: statusEl ? statusEl.textContent : "" } };
      },
      restore: function (keep) {
        if (!keep) return;
        state.mode = keep.mode; state.building = keep.building; state.level = keep.level;
        state.kinds = keep.kinds || {};
        state.rebarSpec = keep.rebarSpec || null;
        state.colorBy = keep.colorBy || state.colorBy; state.only = !!keep.only; state.explode = keep.explode || 0;
        if (ui) {
          var cb = ui.querySelector("[data-color]");
          if (cb) { cb.textContent = state.colorBy === "storey" ? "색: 층" : "색: 부재"; cb.classList.toggle("is-on", state.colorBy === "storey"); }
          var eb = ui.querySelector("[data-explode]"); if (eb) eb.classList.toggle("is-on", state.explode > 0);
          var ob = ui.querySelector("[data-only]"); if (ob) ob.classList.toggle("is-on", state.only);
        }
        orbit.theta = keep.orbit.theta; orbit.phi = keep.orbit.phi; orbit.radius = keep.orbit.radius;
        orbit.target.fromArray(keep.orbit.target);
        camera = keep.ortho ? orthographic : perspective;
        if (ui) ui.querySelectorAll("[data-kind]").forEach(function (box) { box.checked = state.kinds[box.getAttribute("data-kind")] !== false; });
        // fixing goes on where it was (the model is drawn again after every fix)
        if (keep.fix && keep.fix.on && ui && ui.querySelector('[data-tool="fix"]')) {
          fix.sizes = Object.assign(fix.sizes, keep.fix.sizes || {});
          ui.querySelectorAll("[data-fix-size]").forEach(function (input) { input.value = Math.round(fix.sizes[input.getAttribute("data-fix-size")] * 1000); });
          fix.on = true;
          ui.querySelector('[data-tool="fix"]').classList.add("is-on");
          ui.querySelector('[data-panel="fix"]').hidden = false;
          setFixMode(keep.fix.mode || "pick");
          if (keep.fix.said) status(keep.fix.said);
        }
        apply(); place(); render();
      },
      dispose: function () {
        if (observer) observer.disconnect();
        if (ui && ui.parentNode) ui.parentNode.removeChild(ui);
        renderer.dispose();
        if (renderer.domElement.parentNode) renderer.domElement.parentNode.removeChild(renderer.domElement);
      }
    };
  }

  // ── the same building as a list of members ──
  // Every wall, column, beam, slab … of the model as one upright body, for the CAD's 3D: what
  // mountOnce draws, by the same rules, but each member by itself with its name and size.
  // options: {edits, storeys: {building: {storey key: {t: slab, opening: window height, parapet,
  // beams: as beamSizesOf}}}, foundations: {building: m}}.
  // → [{name, kind, storeys: [{key, label, elev, height, members}]}], a member being
  // {part, mark, w, h, y0, y1, loops: [outer, holes…], note, of: the deck on whose plan a tower's
  // member is drawn} in metres, plan x right and y up
  // on the site, heights on the drawings' own zero.
  var MEETS = 1;  // a member this near a tower's outline holds the tower up (as the takeoff's REGION_REACH)
  function markOf(marks, bm, sizes) {
    var best = null, reach = Math.max(1.2, 3 * bm.t);
    marks.forEach(function (m) {
      var size = sizes ? sizes[String(m[2]).toUpperCase()] : null;
      if (sizes && (!size || Math.abs(size[0] - bm.t) > 0.25)) return;
      var rx = m[0] - bm.a[0], ry = m[1] - bm.a[1], s = rx * bm.u[0] + ry * bm.u[1];
      if (s < -0.3 || s > bm.len + 0.3) return;
      var d = Math.abs(rx * bm.n[0] + ry * bm.n[1] - bm.t / 2);
      if (d <= reach && (!best || d < best.d)) best = { d: d, name: String(m[2]) };
    });
    return best ? best.name : "";
  }
  function quadCentre(q) { return [(q[0][0] + q[2][0]) / 2, (q[0][1] + q[2][1]) / 2]; }
  function nearQuad(q, x, y, pad) {
    if (inQuad(q, x, y)) return true;
    for (var i = 0; i < q.length; i++) { var b = q[(i + 1) % q.length]; if (segDistance(x, y, [q[i][0], q[i][1], b[0], b[1]]) <= pad) return true; }
    return false;
  }
  // face lines without a partner that say nothing new: the end of a wall, what a crossing wall left
  // over of a face. What stays is a member drawn as one line.
  function alone(loose, boxes) {
    return loose.filter(function (l) {
      if (l.len < 0.3) return false;
      var c = quadCentre(l.quad), e = [l.a[0] + l.n[0] * l.t / 2, l.a[1] + l.n[1] * l.t / 2];
      var ends = [0.1, 0.5, 0.9].filter(function (k) {
        var x = e[0] + l.u[0] * l.len * k, y = e[1] + l.u[1] * l.len * k;
        return boxes.some(function (b) { return Math.abs(b.quad[0][0] - x) < 60 && Math.abs(b.quad[0][1] - y) < 60 && nearQuad(b.quad, x, y, 0.05); });
      });
      return ends.length < 2 && c;
    });
  }
  // a wall (or a beam) that other ones cross is drawn in pieces: those that go on in one line, as
  // thick and with nothing but the crossing one between them, are one member
  function joined(boxes, others) {
    var rows = {}, out = [];
    boxes.forEach(function (b) {
      var a = b.a, q = b.u, flip = q[0] < -1e-6 || (Math.abs(q[0]) <= 1e-6 && q[1] < 0) ? -1 : 1, u = [q[0] * flip, q[1] * flip], n = [-u[1], u[0]];
      var c0 = a[0] * n[0] + a[1] * n[1], c1 = c0 + (b.n[0] * n[0] + b.n[1] * n[1]) * b.t, s0 = a[0] * u[0] + a[1] * u[1], s1 = s0 + b.len * flip;
      var row = { b: b, u: u, n: n, lo: Math.min(c0, c1), hi: Math.max(c0, c1), s0: Math.min(s0, s1), s1: Math.max(s0, s1) };
      var key = Math.round(Math.atan2(u[1], u[0]) * 180 / Math.PI) + "|" + Math.round(row.lo / 0.02) + "|" + Math.round(b.t / 0.02);
      (rows[key] = rows[key] || []).push(row);
    });
    function filled(row, from, to) {  // whether other members stand where the line is broken
      for (var k = 0; k < 3; k++) {
        var s = from + (to - from) * (k + 0.5) / 3, m = (row.lo + row.hi) / 2, x = row.u[0] * s + row.n[0] * m, y = row.u[1] * s + row.n[1] * m;
        if (!others.some(function (o) { return o.quad ? Math.abs(o.quad[0][0] - x) < 60 && Math.abs(o.quad[0][1] - y) < 60 && inQuad(o.quad, x, y) : inLoop(o, x, y); })) return false;
      }
      return true;
    }
    Object.keys(rows).forEach(function (key) {
      var list = rows[key].sort(function (a, b) { return a.s0 - b.s0; }), now = null;
      function close() {
        if (!now) return;
        if (now.n1 === 1) { out.push(now.b); return; }
        var u = now.u, n = now.n, p = function (s, c) { return [u[0] * s + n[0] * c, u[1] * s + n[1] * c]; };
        out.push(Object.assign({}, now.b, { quad: [p(now.s0, now.lo), p(now.s1, now.lo), p(now.s1, now.hi), p(now.s0, now.hi)], a: p(now.s0, now.lo), u: u, n: n, len: now.s1 - now.s0, t: now.hi - now.lo }));
      }
      list.forEach(function (r) {
        var gap = now ? r.s0 - now.s1 : 0;
        if (now && Math.abs(r.u[0] * now.u[1] - r.u[1] * now.u[0]) < 0.002 && Math.abs(r.lo - now.lo) < 0.011 && Math.abs(r.hi - now.hi) < 0.011 &&
            (gap < 0.03 || (gap <= WALL_T[1] + 0.05 && filled(now, now.s1, r.s0)))) {
          now.s1 = Math.max(now.s1, r.s1); now.n1 += 1;
        } else { close(); now = Object.assign({ n1: 1 }, r); }
      });
      close();
    });
    return out;
  }
  // four faces round a pier make a wall one way and a wall the other: a wall that others (or a
  // column) fill already is left out
  function once(boxes, cols) {
    var list = boxes.map(function (b) {
      var xs = b.quad.map(function (q) { return q[0]; }), ys = b.quad.map(function (q) { return q[1]; });
      return { b: b, x0: Math.min.apply(null, xs), x1: Math.max.apply(null, xs), y0: Math.min.apply(null, ys), y1: Math.max.apply(null, ys), on: true };
    });
    var posts = cols.filter(function (p) { return p.length >= 3; });
    list.slice().sort(function (p, q) { return p.b.len * p.b.t - q.b.len * q.b.t; }).forEach(function (r) {
      var near = list.filter(function (q) { return q !== r && q.on && q.x0 < r.x1 && q.x1 > r.x0 && q.y0 < r.y1 && q.y1 > r.y0; }), q = r.b.quad;
      var steps = Math.min(40, Math.max(6, Math.ceil(r.b.len / 0.1))), free = 0;
      for (var i = 0; i < steps; i++) for (var j = 0; j < 5; j++) {
        var u = (i + 0.5) / steps, v = (j + 0.5) / 5;
        var x = q[0][0] + (q[1][0] - q[0][0]) * u + (q[3][0] - q[0][0]) * v, y = q[0][1] + (q[1][1] - q[0][1]) * u + (q[3][1] - q[0][1]) * v;
        if (!near.some(function (o) { return inQuad(o.b.quad, x, y); }) && !posts.some(function (p) { return Math.abs(p[0][0] - x) < 5 && Math.abs(p[0][1] - y) < 5 && inLoop(p, x, y); })) free += 1;
      }
      if (free < 0.12 * steps * 5) r.on = false;
    });
    return list.filter(function (r) { return r.on; }).map(function (r) { return r.b; });
  }
  // the pieces of a slab without the specks the reading leaves beside them
  function slabPieces(plan) {
    var list = slabShapes(plan), most = Math.max.apply(null, list.map(function (q) { return q.area; }).concat(0));
    return list.filter(function (q) { return q.area >= Math.min(0.5, most); });
  }
  function members(model, options) {
    options = options || {};
    model = applyEdits(model, options.edits);
    var all = model.buildings || [], aside = null, out = [], moved = [];
    function middle(l) {
      var x = 0, y = 0;
      l.forEach(function (q) { x += q[0] / l.length; y += q[1] / l.length; });
      return [x, y];
    }
    // the tower a point stands under, else the nearest within `reach`, else -1. The deck between the
    // wings of a tower lies in its outline and not under it.
    function towerAt(regions, p, reach) {
      var best = -1, least = Infinity;
      regions.forEach(function (r, i) {
        if (!r) return;
        var gap = inQuad(r.poly, p[0], p[1]) ? 0 : Infinity;
        for (var k = 0; k < r.poly.length && gap; k++) { var z = r.poly[(k + 1) % r.poly.length]; gap = Math.min(gap, segDistance(p[0], p[1], [r.poly[k][0], r.poly[k][1], z[0], z[1]])); }
        if (gap <= reach && gap < least && (reach === Infinity || underIt(r.tower, p, reach))) { best = i; least = gap; }
      });
      return best;
    }
    // under the tower's ground floor or within `reach` of it; what has that floor or its walls close by
    // all round (a stair, a lift, a room whose slab was not read) is under it as well
    function underIt(o, p, reach) {
      var foot = o._foot = o._foot || footOf(o), x = p[0] * foot.c + p[1] * foot.s, y = p[1] * foot.c - p[0] * foot.s, round = [0, 0, 0, 0];
      if (!foot.rects.length) return true;
      function side(way, far, most) { if (far > 0 && far < most) round[way] = 1; }
      return foot.rects.some(function (q) {
        var left = x - q[2], right = q[0] - x, down = y - q[3], up = q[1] - y;
        if (Math.hypot(Math.max(left, right, 0), Math.max(down, up, 0)) <= reach) return true;
        if (down <= 0 && up <= 0) { side(0, left, 5); side(1, right, 5); }
        if (left <= 0 && right <= 0) { side(2, down, 5); side(3, up, 5); }
        return false;
      }) || (foot.walls.forEach(function (w) {
        var at;
        if (w[1] !== w[3] && (w[1] - y) * (w[3] - y) <= 0) { at = w[0] + (w[2] - w[0]) * (y - w[1]) / (w[3] - w[1]); side(0, x - at, 8); side(1, at - x, 8); }
        if (w[0] !== w[2] && (w[0] - x) * (w[2] - x) <= 0) { at = w[1] + (w[3] - w[1]) * (x - w[0]) / (w[2] - w[0]); side(2, y - at, 8); side(3, at - y, 8); }
      }), round[0] + round[1] + round[2] + round[3] === 4);
    }
    function marksOf(name, key) { return ((((options.storeys || {})[name] || {})[key] || {}).beams || {}).marks || {}; }
    // whose each beam of a plan is where towers meet the deck, as the takeoff parts them: a mark of a
    // tower's beams is the tower's and one of the deck's the deck's, wherever they are drawn; a beam
    // without a mark (or with one both have) goes with the tower it holds up.
    // → [{to: index into `towers` or -1: the deck, mark}]
    function beamOwners(plan, deck, towers, at) {
      var beams = solidsOf(plan).beams, sizes = Object.assign({}, deck);
      towers.forEach(function (q) { Object.assign(sizes, q.marks); });
      return alongLines(beams, beams.map(function (bm) { return markOf(plan.marks || [], bm, sizes).toUpperCase() || null; })).map(function (mark, i) {
        var have = towers.map(function (q) { return !!(mark && q.marks[mark]); }), some = have.some(Boolean), p = at(quadCentre(beams[i].quad));
        if (mark && deck[mark] && !some) return { to: -1, mark: mark };
        if (some && !deck[mark]) return { to: towerAt(towers.map(function (q, k) { return have[k] ? q.region : null; }), p, Infinity), mark: mark };
        return { to: towerAt(towers.map(function (q) { return q.region; }), p, MEETS), mark: mark };
      });
    }
    function placed(b) { return !!(b.site && b.site.placed); }
    function spinOf(b) { return placed(b) ? Number(b.site.spin || 0) * Math.PI / 180 : 0; }
    function towersOn(b) { return all.filter(function (o) { return o !== b && placed(o) && o.site.on === b.name && o.kind !== "parking"; }); }
    function footOf(o) {  // where a tower stands: its ground-floor slab, in its own frame
      var ground = o.levels.filter(function (l) { return l.key === "1"; })[0] || o.levels.filter(function (l) { return /^\d+$/.test(l.key || ""); })[0];
      return { rects: (ground && o.plans[ground.plan].slab) || [], walls: (ground && o.plans[ground.plan].walls) || [], c: Math.cos(spinOf(o)), s: Math.sin(spinOf(o)) };
    }
    // the tower's part of the deck's basements, as the takeoff parts them (site_regions): the outline
    // round the walls of its ground floor
    function regionOf(o) {
      if (o._region !== undefined) return o._region;
      var ground = o.levels.filter(function (l) { return l.key === "1"; })[0] || o.levels.filter(function (l) { return /^\d+$/.test(l.key || ""); })[0], pts = [];
      var c = Math.cos(spinOf(o)), s = Math.sin(spinOf(o)), plan = ground && o.plans[ground.plan];
      if (plan) (plan.walls || []).forEach(function (w) { pts.push([w[0], w[1]], [w[2], w[3]]); });
      if (plan && !pts.length) (plan.slab || []).forEach(function (q) { pts.push([q[0], q[1]], [q[2], q[1]], [q[2], q[3]], [q[0], q[3]]); });
      pts = pts.map(function (p) { return [p[0] * c - p[1] * s, p[0] * s + p[1] * c]; }).sort(function (p, q) { return p[0] - q[0] || p[1] - q[1]; });
      function half(list) {
        var out = [];
        list.forEach(function (p) {
          while (out.length > 1) {
            var a = out[out.length - 2], b = out[out.length - 1];
            if ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) > 0) break;
            out.pop();
          }
          out.push(p);
        });
        return out.slice(0, -1);
      }
      var poly = half(pts).concat(half(pts.slice().reverse()));
      return (o._region = poly.length >= 3 ? { poly: poly, tower: o } : null);
    }
    // what a tower has of its own on the deck's storey: {walls, over (its slab over the storey), base}
    function ownOn(o, host, level) {
      var gap = (Number(o.site.lift) || 0) - (Number(host.site.lift) || 0), foot = footOf(o), at = -1;
      o.levels.forEach(function (l, i) { if (l.key === level.key && Math.abs(l.elev + gap - level.elev) < 0.3) at = i; });
      if (at < 0) return null;
      var mine = o.plans[o.levels[at].plan], over = (topPlans(o, at) || {}).slab;
      function area(plan) { return plan && (plan.slab || []).length ? { rects: plan.slab, c: foot.c, s: foot.s } : null; }
      return { tower: o, index: at, walls: !!(mine.walls || []).length, base: area(mine), over: area(over),
               level: Math.abs(o.levels[at].elev + o.levels[at].height + gap - level.elev - level.height) < 0.3 };
    }
    // the parking deck a tower's basement storey stands in
    function deckAt(b, level) {
      return all.filter(function (o) {
        return o.name === b.site.on && o.kind === "parking" && placed(o) && !spinOf(o) && o.levels.some(function (l) { return l.key === level.key && Math.abs(l.elev + (Number(o.site.lift) || 0) - level.elev - (Number(b.site.lift) || 0)) < 0.3; });
      })[0] || null;
    }
    // the parking deck on whose lowest plan a tower's mat is drawn, or null: the tower has none of its own
    function matHost(b) {
      var low = b.levels[0], host = placed(b) && b.kind !== "parking" ? all.filter(function (o) { return o.name === b.site.on && placed(o) && !spinOf(o); })[0] : null;
      if (!host || !low || (b.plans[low.plan].slab || []).length || !Number((options.foundations || {})[b.name]) || !regionOf(b)) return null;
      var base = host.levels[0], lift = Number(b.site.lift) || 0, theirs = Number(host.site.lift) || 0;
      return base && (host.plans[base.plan].slab || []).length && Math.abs(base.elev + theirs - low.elev - lift) < 0.3 ? host : null;
    }
    function boundsOf(b) {
      var r = null;
      b.levels.forEach(function (l) {
        var bb = slabBounds(b.plans[l.plan]);
        if (bb) r = r ? [Math.min(r[0], bb[0]), Math.min(r[1], bb[1]), Math.max(r[2], bb[2]), Math.max(r[3], bb[3])] : bb;
      });
      return r;
    }
    all.forEach(function (b) {
      var bb = placed(b) ? boundsOf(b) : null;
      if (bb) aside = Math.max(aside == null ? -Infinity : aside, bb[2] + 24, bb[3] + 24);
    });
    all.forEach(function (b) {
      var bounds = boundsOf(b);
      if (!bounds) return;
      var lift = (b.site && b.site.lift) || 0, spin = spinOf(b), c = Math.cos(spin), s = Math.sin(spin), dx = 0;
      if (!placed(b)) { dx = (aside || 0) - bounds[0]; aside = (aside || 0) + bounds[2] - bounds[0] + 18; }
      function at(p) { return [p[0] * c - p[1] * s + dx, p[0] * s + p[1] * c]; }
      var onRoof = [];  // the parapets round the slab of the storey below: they stand on this storey's floor
      var storeys = b.levels.map(function (level, index) {
        var plan = b.plans[level.plan], above = topPlans(b, index), slabPlan = above ? above.slab : null, list = onRoof;
        onRoof = [];
        var nextPlan = index + 1 < b.levels.length ? b.plans[b.levels[index + 1].plan] : null;
        var said = ((options.storeys || {})[b.name] || {})[level.key] || {}, info = said.beams || null, sizes = {}, t = Number(said.t) || slabThickness(level);
        (sizes[b.name] = {})[level.key] = info;
        var elev = level.elev, top = elev + level.height, under = top - t, basement = level.key.charAt(0) === "B";
        function add(part, loops, y0, y1, more, there) {
          if (!(y1 - y0 > 0.02)) return;
          list.push(Object.assign({ part: part, loops: there ? loops : loops.map(function (l) { return l.map(at); }), y0: y0 + lift, y1: y1 + lift }, more || {}));
        }
        function walls(source, y0, y1) {
          var pairs = source._pairs = source._pairs || pairFaces(source.walls, WALL_T[0], WALL_T[1], LOOSE_T);
          source._alone = source._alone || alone(pairs.loose, pairs.boxes);
          source._joined = source._joined || once(joined(pairs.boxes, pairs.boxes.concat(source.cols || [])), source.cols || []);
          source._joined.forEach(function (w) { add("wall", [w.quad], y0, y1, { w: w.t }); });
          source._alone.forEach(function (w) { add("wall", [w.quad], y0, y1, { w: w.t, note: "one-line" }); });
        }
        function cols(source, y0, y1) {
          (source.cols || []).forEach(function (p) { if (p.length >= 3) add("column", [p], y0, y1); });
        }
        walls(plan, elev, under);
        if (!basement) {
          var openingH = Number(level.opening_height || said.opening) || 1.8;
          var head = Math.min(under - elev, Math.max(openingH, HEAD_MIN)), sill = Math.max(0, head - openingH);
          gapsOf(plan).forEach(function (g) {
            var nx = g[5] || 0, ny = g[6] || 0, d = g[4] || 0.2, a = Math.max(0, d / 2 - 0.03), z = Math.min(d, d / 2 + 0.03);
            function strip(from, to) { return [[g[0] + nx * from, g[1] + ny * from], [g[2] + nx * from, g[3] + ny * from], [g[2] + nx * to, g[3] + ny * to], [g[0] + nx * to, g[1] + ny * to]]; }
            add("wall", [strip(0, d)], elev + head, under, { w: d, note: "over" });
            if (sill > 0.05) add("wall", [strip(0, d)], elev, elev + sill, { w: d, note: "sill" });
            add("window", [strip(a, z)], elev + sill, elev + head, { w: Math.hypot(g[2] - g[0], g[3] - g[1]), h: head - sill });
          });
        }
        cols(plan, elev, under);
        if (plan.rise && elev + (plan.rise.from || 0) < under - 0.05) {
          walls(plan.rise, elev + (plan.rise.from || 0), under);
          cols(plan.rise, elev + (plan.rise.from || 0), under);
        }
        if (slabPlan && b.kind === "parking" && nextPlan && slabPlan === plan && !/^B/.test(b.levels[index + 1].key || "")) {
          slabPlan = deckSlab(plan, towersOn(b).map(footOf).filter(function (o) { return o.rects.length; }));
        }
        function slab(part, source, y0, y1, there) {
          slabPieces(source).forEach(function (q) { add(part, [q.outer].concat(q.holes), y0, y1, { h: y1 - y0 }, there); });
        }
        // the slab over a basement of the towers is the towers', drawn on their plans or on the deck's
        var towers = b.kind === "parking" && placed(b) && !spin ? towersOn(b).map(function (o) { return ownOn(o, b, level); }).filter(Boolean) : [];
        var covered = slabPlan;  // with the towers' part of it: their beams hang there
        var parted = towers.map(function (q) { return !q.level ? null : q.over || (footOf(q.tower).rects.length ? footOf(q.tower) : null); });
        if (slabPlan && (slabPlan.slab || []).length && parted.some(Boolean)) {
          var whole = slabPlan.slab;
          towers.forEach(function (q, i) { if (parted[i] && !q.over) q.slab = cutRows(whole, [parted[i]]).taken; });
          slabPlan = { slab: cutRows(whole, parted.filter(Boolean)).rest, id: slabPlan.id, slab_area: slabPlan.slab_area, measure: slabPlan.measure };
        }
        if (slabPlan) slab("slab", slabPlan, under, top);
        if (index === 0) {
          var deep = Number((options.foundations || {})[b.name]) || 0, host = matHost(b);
          if (host) slab("foundation", { slab: cutRows(host.plans[host.levels[0].plan].slab, [regionOf(b)]).taken, id: "mat-" + b.name }, elev - deep, elev, true);  // in the deck's own frame, which is the site's
          else if ((plan.slab || []).length) {
            var mats = towers.map(function (q) { return matHost(q.tower) ? regionOf(q.tower) : q.base; }).filter(Boolean);  // the towers' own mats are as deep as theirs
            slab(deep ? "foundation" : "slab", mats.length ? { slab: cutRows(plan.slab, mats).rest, id: plan.id, slab_area: plan.slab_area, measure: plan.measure } : plan, elev - (deep || t), elev);
          }
        }
        if (!nextPlan && index > 0 && (plan.slab || []).length && b.kind !== "parking") {
          var below = b.plans[b.levels[index - 1].plan];
          if ((plan.slab_area || 0) < 0.6 * ((below && below.slab_area) || 0)) slab("slab", plan, under, top);
        }
        if (above) {
          var marks = above.beams.marks || [], pairs = solidsOf(above.beams).beams, kept = beamsUnder(pairs, covered);
          var bare = alone(pairs.filter(function (q) { return q.loose; }), pairs.filter(function (q) { return !q.loose; })).map(function (q) { return q.id; });
          var held = towers.map(function (q) { return { marks: marksOf(q.tower.name, level.key), region: regionOf(q.tower) }; }), deckMarks = marksOf(b.name, level.key), whose = [];
          var deck = !towers.length && basement && placed(b) && b.kind !== "parking" ? deckAt(b, level) : null;
          if (deck) { held = [{ marks: deckMarks, region: regionOf(b) }]; deckMarks = marksOf(deck.name, level.key); }
          if (held.length) whose = beamOwners(above.beams, deckMarks, held, at);
          // a tower's basement plan that draws the deck's beams beside its own
          if (deck && !kept.some(function (bm) { return whose[bm.id].to < 0 && whose[bm.id].mark; })) whose = [];
          kept.forEach(function (bm) {
            if (bm.loose && bare.indexOf(bm.id) < 0) return;
            var q = whose[bm.id], to = towers.length && q && q.to >= 0 ? towers[q.to] : null;
            if (deck && q && q.to < 0) return;  // the deck's, drawn on its own plan
            if (to) {
              var its = q.mark && (((options.storeys || {})[to.tower.name] || {})[level.key] || {}).beams, from = its ? to.tower.name : b.name;
              if (its) (sizes[from] = {})[level.key] = its; else its = info;  // without a mark: as deep as the deck's of its width
              var hang = beamDrop(sizes, from, level.key, above.beams, bm, t);
              moved.push({ to: to, unless: true, m: { part: "beam", loops: [bm.quad.map(at)], y0: under - hang + lift, y1: under + lift, w: bm.t, h: hang + t, mark: markOf(marks, bm, its && its.marks), note: bm.loose ? "one-line" : "", of: b.name } });
              return;
            }
            var drop = beamDrop(sizes, b.name, level.key, above.beams, bm, t);
            add("beam", [bm.quad], under - drop, under, { w: bm.t, h: drop + t, mark: markOf(marks, bm, info && info.marks), note: bm.loose ? "one-line" : "" });
          });
          ((above.beams.user || {}).beams || []).forEach(function (u) {
            var ux = u[2] - u[0], uy = u[3] - u[1], len = Math.hypot(ux, uy) || 1, h = (u[4] || 0.4) / 2, mx = -uy / len * h, my = ux / len * h;
            add("beam", [[[u[0] + mx, u[1] + my], [u[2] + mx, u[3] + my], [u[2] - mx, u[3] - my], [u[0] - mx, u[1] - my]]], under - BEAM_DEPTH, under, { w: 2 * h, h: BEAM_DEPTH + t, note: "added" });
          });
        }
        var nextKey = index + 1 < b.levels.length ? b.levels[index + 1].key : "";
        if (!basement && b.kind !== "parking" && slabPlan && slabPlan === plan && /^(R|PH|PHR)$/.test(nextKey)) {
          // counted with the roof, as in the takeoff
          var here = list, roof = ((options.storeys || {})[b.name] || {})[nextKey] || {};
          list = onRoof;
          parapetEdges(plan, nextPlan).forEach(function (e) {
            add("parapet", [[[e[0], e[1]], [e[2], e[3]], [e[2] - e[4] * PARAPET.t, e[3] - e[5] * PARAPET.t], [e[0] - e[4] * PARAPET.t, e[1] - e[5] * PARAPET.t]]], top, top + (Number(roof.parapet) || PARAPET.h), { w: PARAPET.t });
          });
          list = here;
        }
        var user = plan.user || {}, given = pairFaces(user.walls, WALL_T[0], WALL_T[1], LOOSE_T);
        given.boxes.concat(given.loose).forEach(function (w) { add("wall", [w.quad], elev, under, { w: w.t, note: "added" }); });
        (user.cols || []).forEach(function (p) { add("column", [p], elev, under, { note: "added" }); });
        var done = { key: level.key, label: level.label || level.key, elev: elev + lift, height: level.height, members: list };
        towers.forEach(function (q) {
          (q.slab ? slabPieces({ slab: q.slab }) : []).forEach(function (p) {
            moved.push({ to: q, m: { part: "slab", loops: [p.outer].concat(p.holes), y0: under + lift, y1: top + lift, h: t, of: b.name } });
          });
        });
        // the deck's plans show the towers' walls and columns too: a tower that has its own plan of this
        // storey keeps those, one that has none takes what stands in its part of the deck. A column
        // standing at the outline holds the tower up and is the tower's, unless the tower has a plan
        // of its own: then it stays with the deck, where it is drawn.
        var regions = towers.map(function (q) { return regionOf(q.tower); });
        if (regions.some(Boolean)) done.members = done.members.filter(function (m) {
          if (m.part === "slab" || m.part === "foundation" || m.part === "beam") return true;
          var i = towerAt(regions, middle(m.loops[0]), m.part === "column" ? MEETS : 0.3);
          if (i < 0 || (towers[i].walls && towerAt(regions, middle(m.loops[0]), 0.3) !== i)) return true;
          if (!towers[i].walls || m.part === "column") moved.push({ to: towers[i], unless: towers[i].walls, m: Object.assign(m, { of: b.name }) });
          return false;
        });
        return done;
      });
      out.push({ name: b.name, kind: b.kind || "", storeys: storeys });
    });
    moved.forEach(function (q) {
      var there = out.filter(function (b) { return b.name === q.to.tower.name; })[0], list = there && there.storeys[q.to.index].members;
      if (!list) return;
      var p = middle(q.m.loops[0]);  // drawn on the tower's own plan as well: that one stays
      if (q.unless && list.some(function (m) { return !m.of && (m.part === q.m.part || (q.m.part === "column" && m.part === "wall")) && nearQuad(m.loops[0], p[0], p[1], 0.1); })) return;
      list.push(q.m);
    });
    return out;
  }

  window.cblQuantityMass3D = { mount: mount, members: members };
})();
