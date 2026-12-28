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
  // what one plan gives every storey drawn from it, worked out once
  function solidsOf(plan) {
    if (plan._solids) return plan._solids;
    var walls = pairFaces(plan.walls, WALL_T[0], WALL_T[1], LOOSE_T);
    var beams = pairFaces(plan.beams, BEAM_W[0], BEAM_W[1], 0.3);
    plan._solids = { walls: walls.boxes.concat(walls.loose), beams: beams.boxes.concat(beams.loose),
                     outline: (plan.slab || []).length ? rectOutline(plan.slab) : [] };
    return plan._solids;
  }
  // the roof edge where nothing stands on it: the parapet runs there
  function parapetEdges(slabPlan, abovePlan) {
    var rects = slabPlan.slab || [], walls = (abovePlan && abovePlan.walls) || [], out = [];
    function inside(x, y) { return rects.some(function (r) { return r[0] - 1e-6 <= x && x <= r[2] + 1e-6 && r[1] - 1e-6 <= y && y <= r[3] + 1e-6; }); }
    // only the edges facing the open air (a light well or a recess faces the slab again within 25 m)
    var edges = solidsOf(slabPlan).outline.filter(function (e) {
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
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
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
    sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.bias = -0.0005;
    sun.shadow.normalBias = 0.05;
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
          (plan.gaps || []).forEach(function (g) {
            var nx = g[5] || 0, ny = g[6] || 0, d = g[4] || 0.2;
            var quad = [[g[0], g[1]], [g[2], g[3]], [g[2] + nx * d, g[3] + ny * d], [g[0] + nx * d, g[1] + ny * d]];
            if (under - (level.elev + head) > 0.02) addPrism(walls, quad, level.elev + head, under, { edges: edges, edgeTop: false, edgeBottom: true });
            if (sill > 0.05) addPrism(walls, quad, level.elev, level.elev + sill, { edges: edges });
            addQuad(glass, g[0] + nx * d / 2, -(g[1] + ny * d / 2), g[2] + nx * d / 2, -(g[3] + ny * d / 2), level.elev + sill, level.elev + head);
          });
        }
        (plan.cols || []).forEach(function (c) { if (c.length >= 3) addPrism(cols, c, level.elev, under, { edges: edges, edgeTop: false }); });
        // the slab on top: its rectangles with sides along the outline only
        function slabOf(source, y0, y1) {
          (source.slab || []).forEach(function (r) { addPrism(slab, rectCorners(r), y0, y1, { sides: false }); });
          solidsOf(source).outline.forEach(function (e) {
            addQuad(slab, e[0], -e[1], e[2], -e[3], y0, y1);
            edges.push(e[0], y1, -e[1], e[2], y1, -e[3], e[0], y0, -e[1], e[2], y0, -e[3]);
          });
        }
        if (slabPlan) slabOf(slabPlan, under, top);
        if (index === 0 && (plan.slab || []).length) slabOf(plan, level.elev - t, level.elev);
        // the top storey (a penthouse) under its own roof when the plan is a small part of the storey below
        var ownRoof = false;
        if (!nextPlan && index > 0 && (plan.slab || []).length) {
          var below = b.plans[b.levels[index - 1].plan];
          if ((plan.slab_area || 0) < 0.6 * ((below && below.slab_area) || 0)) { slabOf(plan, under, top); ownRoof = true; }
        }
        if (above) {
          solidsOf(above.beams).beams.forEach(function (bm) {
            addPrism(beams, bm.quad, under - BEAM_DEPTH, under, { edges: beamEdges, edgeVertical: false, edgeTop: false, edgeBottom: true });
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
        var lvEntry = { index: index, data: level, plan: plan, top: above, group: levelGroup, mass: massMeshes, rebar: null, form: null };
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
        solidsOf(beamPlan).beams.forEach(function (bm) {
          var q = bm.quad, y0 = under - BEAM_DEPTH;
          // the two long sides and the bottom (보 옆면·밑면)
          addQuad(beamSide, q[0][0], -q[0][1], q[1][0], -q[1][1], y0, under);
          addQuad(beamSide, q[2][0], -q[2][1], q[3][0], -q[3][1], y0, under);
          addPrism(beamBottom, q, y0 - 0.012, y0 - 0.012, { sides: false, top: false });
          area.beam += 2 * bm.len * BEAM_DEPTH;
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
    function rebarFor(entry, lv) {
      if (lv.rebar) return lv.rebar;
      var level = lv.data, plan = lv.plan, t = slabThickness(level), top = level.elev + level.height, under = top - t;
      var spec = (state.rebarSpec && state.rebarSpec[entry.name + "|" + level.key]) || {};
      var byColor = {}, bars = 0, mats = {};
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
      solidsOf(plan).walls.concat(userPairs.boxes, userPairs.loose).forEach(function (w) {
        if (w.len < 0.15) return;
        var offs = w.t >= 0.15 && layers >= 2 && !w.loose ? [0.05, w.t - 0.05] : [w.t / 2];
        offs.forEach(function (o) {
          var x0 = w.a[0] + w.n[0] * o, y0 = w.a[1] + w.n[1] * o;
          for (var s = Math.min(0.06, w.len / 2); s < w.len; s += Math.max(wv.s, 0.08)) {
            var x = x0 + w.u[0] * s, y = y0 + w.u[1] * s;
            push(cv, [x, bottom, -y], [x, ceiling, -y]);
          }
          for (var h = bottom + 0.05; h < ceiling; h += Math.max(wh.s, 0.08)) {
            push(ch, [x0, h, -y0], [x0 + w.u[0] * w.len, h, -(y0 + w.u[1] * w.len)]);
          }
        });
      });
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
        var n = Math.max(4, cs.n || 8), color = gradeColor(cs.grade);
        for (var k = 0; k < n; k++) {
          var at = per * k / n;
          for (var j = 0; j < sides.length; j++) {
            if (at <= sides[j][2] || j === sides.length - 1) {
              var f = sides[j][2] ? Math.min(1, at / sides[j][2]) : 0;
              var x = sides[j][0][0] + (sides[j][1][0] - sides[j][0][0]) * f, y = sides[j][0][1] + (sides[j][1][1] - sides[j][0][1]) * f;
              push(color, [x, level.elev + 0.02, -y], [x, under + t - 0.05, -y]);
              break;
            }
            at -= sides[j][2];
          }
        }
        var span = ceiling - bottom, xs = c.map(function (p) { return p[0]; }), ys = c.map(function (p) { return p[1]; });
        var side = Math.max(Math.max.apply(null, xs) - Math.min.apply(null, xs), Math.max.apply(null, ys) - Math.min.apply(null, ys));
        var zone = Math.min(Math.max(span / 6, side, 0.45), span / 2), hc = gradeColor(hoop.grade);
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
      var beamBoxes = lv.top ? solidsOf(lv.top.beams).beams : [];
      beamBoxes.forEach(function (b) {
        if (b.len < 0.2) return;
        var yTop = top - 0.05, yBottom = under - BEAM_DEPTH + 0.05, cover = Math.min(0.04, b.t / 4);
        function at(s, o) { return [b.a[0] + b.u[0] * s + b.n[0] * o, b.a[1] + b.u[1] * s + b.n[1] * o]; }
        [[topBars, yTop], [bottomBars, yBottom]].forEach(function (pair) {
          var count = Math.max(2, Math.min(pair[0].n || 3, 12)), color = gradeColor(pair[0].grade || bm.grade);
          for (var k = 0; k < count; k++) {
            var o = cover + (b.t - 2 * cover) * (count === 1 ? 0.5 : k / (count - 1));
            var p0 = at(0.03, o), p1 = at(b.len - 0.03, o);
            push(color, [p0[0], pair[1], -p0[1]], [p1[0], pair[1], -p1[1]]);
          }
        });
        var sc = gradeColor(bm.grade), sStep = Math.max(bm.s || 0.2, 0.05);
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
      Object.keys(mats).forEach(function (color) {
        segment.add(lines(THREE, mats[color], Number(color), 0.32));
      });
      useClip(segment);
      lv.group.add(segment);
      lv.rebar = { object: segment, bars: bars };
      return lv.rebar;
    }
    function clearRebar() {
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

    var worldBox = new THREE.Box3();
    scene.updateMatrixWorld(true);
    buildings.forEach(function (b) { worldBox.expandByObject(b.group); });
    if (worldBox.isEmpty()) worldBox.set(new THREE.Vector3(-10, 0, -10), new THREE.Vector3(10, 10, 10));
    (function () {  // the sun's shadow covers the whole site; a ground that only takes the shadows
      var size = worldBox.getSize(new THREE.Vector3()), center = worldBox.getCenter(new THREE.Vector3());
      var reach = Math.max(size.x, size.z, size.y) * 0.75 + 10;
      sun.position.set(center.x + reach * 0.55, center.y + reach * 1.1, center.z + reach * 0.4);
      sun.target.position.copy(center);
      var cam = sun.shadow.camera;
      cam.left = -reach; cam.right = reach; cam.top = reach; cam.bottom = -reach;
      cam.near = 1; cam.far = reach * 4;
      cam.updateProjectionMatrix();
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

    var down = null;
    el.addEventListener("pointerdown", function (e) { down = { x: e.clientX, y: e.clientY }; });
    el.addEventListener("pointerup", function (e) {
      if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4) return;
      if (fix.on) { onFixClick(e); return; }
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
      setMode: function (mode) { state.mode = mode; apply(); },
      setBuilding: function (name) { state.building = name || null; state.level = null; apply(); fit(); resetRanges(); },
      setLevel: function (index) {
        state.level = index == null ? null : index;
        apply(); fit();
        // one storey's bars: closer, so each bar, hoop and stirrup can be told apart
        if (state.mode === "rebar" && state.level != null) { orbit.radius *= 0.55; place(); render(); }
      },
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

  window.cblQuantityMass3D = { mount: mount };
})();
