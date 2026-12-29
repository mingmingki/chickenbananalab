/* ABCHICKEND BIM PRO — 작업공간 (three.js r128, 빌드 없이 동작)
 * 서버가 IFC를 해석해 준 결과(result.json)와 형상 바이너리(float32 정점 + uint32 인덱스)를 받아
 * 3D 뷰어·트리·속성·수량표·검증·수동조정·비교·실행예산을 그린다.
 * 철근은 IFC 철근 객체에서 읽은 값만 "실측"으로 보여 주고, 추정 범위는 항상 따로 "참고"로 표시한다. */
(function () {
  "use strict";

  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var body = document.body;
  var AUTH = body.getAttribute("data-auth") === "1";
  var CSRF = ($('meta[name="csrf-token"]') || {}).content || "";
  var MAX_MB = parseInt(body.getAttribute("data-max-mb") || "200", 10);

  var CATS = ["기초", "기둥", "벽", "보", "슬래브", "계단", "기타"];
  var CAT_COLOR = { "기초": "#6e8fb0", "기둥": "#22b8aa", "벽": "#7fa9cf", "보": "#e3a55a", "슬래브": "#a7bccf", "계단": "#b48ce0", "기타": "#5d6d80" };
  var MAT_COLOR = { cip: "#19c2b3", precast: "#7aa7ff", non_concrete: "#3f4c5c", unknown: "#f1b54a", mixed: "#e58f4f" };
  var MAT_LABEL = { cip: "현장타설 콘크리트", precast: "프리캐스트/패널", non_concrete: "콘크리트 아님", unknown: "재질 미확인", mixed: "혼합(비율 미상)" };
  var STOREY_COLORS = ["#19c2b3", "#e3a55a", "#7aa7ff", "#b48ce0", "#6fd08c", "#ef6d6d", "#f1d24a", "#4fc3f7", "#ff8a65", "#9ccc65"];
  var SEL_COLOR = "#ffd54a";
  var REBAR_COLOR = "#e8743b";
  var FIELD_LABEL = { include: "콘크리트 포함/제외", concrete_m3: "콘크리트(㎥)", formwork_m2: "거푸집(㎡)", rebar_kg: "철근(kg)" };

  var S = {
    projects: [], project: null, version: null, result: null, takeoff: null, compare: null, compareBase: null,
    items: [], byK: new Map(), barItems: [], selected: new Set(), hidden: new Set(),
    colorMode: "cat", rebarOn: false, rebarLoaded: false, pollTimer: null, rowsByK: new Map(),
    elPage: 0, storeyName: {}
  };

  // ─────────────── 공통 ───────────────
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function fmt(n, d) {
    if (n == null || isNaN(n)) return "–";
    d = d == null ? 3 : d;
    return Number(n).toLocaleString("ko-KR", { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  function won(n) { return n == null ? "–" : Math.round(n).toLocaleString("ko-KR"); }
  function toast(msg, isErr) {
    var t = $("#bpToast");
    t.textContent = msg;
    t.classList.toggle("is-err", !!isErr);
    t.hidden = false;
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { t.hidden = true; }, isErr ? 6000 : 3000);
  }
  function api(url, opts) {
    opts = opts || {};
    var o = { credentials: "same-origin", headers: {}, method: opts.method || "GET" };
    if (o.method === "POST") { o.headers["X-CSRFToken"] = CSRF; o.body = opts.body; }
    return fetch(url, o).then(function (r) {
      var ct = r.headers.get("content-type") || "";
      if (opts.binary && r.ok) return r.arrayBuffer();
      if (ct.indexOf("json") < 0) {
        if (!r.ok) throw new Error("서버 오류 (HTTP " + r.status + ")");
        return r;
      }
      return r.json().then(function (d) {
        if (!r.ok || d.ok === false) throw new Error(d.error || ("HTTP " + r.status));
        return d;
      });
    });
  }
  function post(url, fields) {
    var fd = new FormData();
    Object.keys(fields || {}).forEach(function (k) { if (fields[k] != null) fd.append(k, fields[k]); });
    return api(url, { method: "POST", body: fd });
  }
  function hexToRgb(h) {
    var n = parseInt(h.slice(1), 16);
    return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
  }
  function storeyLabel(k) { return k ? (S.storeyName[k] || "층 미지정") : "층 미지정"; }

  // ─────────────── three.js 로드 ───────────────
  function loadThree() {
    if (window.THREE) return Promise.resolve();
    var srcs = [body.getAttribute("data-three"), "https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"];
    return new Promise(function (resolve, reject) {
      (function attempt(i) {
        if (window.THREE) return resolve();
        if (i >= srcs.length) return reject(new Error("3D 엔진(three.js)을 불러오지 못했습니다."));
        var s = document.createElement("script");
        s.src = srcs[i];
        s.onload = function () { resolve(); };
        s.onerror = function () { s.remove(); attempt(i + 1); };
        document.head.appendChild(s);
      })(0);
    });
  }

  // ─────────────── 3D 뷰어 ───────────────
  var V = {
    ready: false, renderer: null, scene: null, camera: null, batches: [], planes: [], dirty: true,
    target: null, radius: 30, theta: -Math.PI / 4, phi: Math.PI / 3.2, outline: null, bbox: null,

    init: function () {
      var canvas = $("#bpCanvas");
      var T = window.THREE;
      this.renderer = new T.WebGLRenderer({ canvas: canvas, antialias: true, logarithmicDepthBuffer: true, preserveDrawingBuffer: false });
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      this.renderer.localClippingEnabled = true;
      this.renderer.setClearColor(0x060e18, 1);
      this.scene = new T.Scene();
      this.camera = new T.PerspectiveCamera(45, 1, 0.05, 5000);
      this.camera.up.set(0, 0, 1);
      this.target = new T.Vector3();
      this.scene.add(new T.HemisphereLight(0xdfeeff, 0x1a2838, 0.85));
      var d1 = new T.DirectionalLight(0xffffff, 0.55); d1.position.set(0.6, -0.8, 1.2); this.scene.add(d1);
      var d2 = new T.DirectionalLight(0x9fd8ff, 0.25); d2.position.set(-1, 0.7, 0.4); this.scene.add(d2);
      this.grid = new T.GridHelper(100, 50, 0x1e3a55, 0x12263b);
      this.grid.rotation.x = Math.PI / 2;
      this.scene.add(this.grid);
      this.matMain = new T.MeshPhongMaterial({ vertexColors: true, flatShading: true, shininess: 12, side: T.DoubleSide, clippingPlanes: this.planes });
      this.matRebar = new T.MeshPhongMaterial({ vertexColors: true, flatShading: true, shininess: 30, side: T.DoubleSide, clippingPlanes: this.planes });
      this.matEdge = new T.LineBasicMaterial({ color: 0x0a1420, transparent: true, opacity: 0.55, clippingPlanes: this.planes });
      this.matOutline = new T.LineBasicMaterial({ color: 0xfff1a8, depthTest: false, transparent: true, opacity: 0.95, clippingPlanes: this.planes });
      this.raycaster = new T.Raycaster();
      this.bindControls(canvas);
      var self = this;
      new ResizeObserver(function () { self.resize(); }).observe($("#bpViewport"));
      this.resize();
      this.ready = true;
      (function loop() {
        requestAnimationFrame(loop);
        if (self.dirty) { self.dirty = false; self.render(); }
      })();
    },
    resize: function () {
      var vp = $("#bpViewport");
      var w = vp.clientWidth || 1, h = vp.clientHeight || 1;
      this.renderer.setSize(w, h, false);
      this.camera.aspect = w / h;
      this.camera.updateProjectionMatrix();
      this.dirty = true;
    },
    render: function () {
      var r = this.radius, th = this.theta, ph = this.phi;
      this.camera.position.set(
        this.target.x + r * Math.sin(ph) * Math.cos(th),
        this.target.y + r * Math.sin(ph) * Math.sin(th),
        this.target.z + r * Math.cos(ph));
      this.camera.lookAt(this.target);
      this.renderer.render(this.scene, this.camera);
    },
    clear: function () {
      var self = this;
      this.batches.forEach(function (b) {
        self.scene.remove(b.mesh); b.mesh.geometry.dispose();
        if (b.edges) { self.scene.remove(b.edges); b.edges.geometry.dispose(); }
      });
      this.batches = [];
      this.setOutline([]);
      this.dirty = true;
    },
    // items: geo=[정점 시작, 정점 수, 인덱스 시작, 인덱스 수] 가 있는 객체들. kind: main | rebar
    addBatches: function (buf, meta, items, kind) {
      var T = window.THREE;
      var pos = new Float32Array(buf, 0, meta.vertices * 3);
      var idx = new Uint32Array(buf, meta.index_offset_bytes, meta.indices);
      var groups = {};
      items.forEach(function (it) {
        if (!it.geo) return;
        var key = kind === "rebar" ? "철근" : it.cat;
        (groups[key] = groups[key] || []).push(it);
      });
      var self = this;
      Object.keys(groups).forEach(function (key) {
        var list = groups[key];
        var vTot = 0, iTot = 0;
        list.forEach(function (it) { vTot += it.geo[1]; iTot += it.geo[3]; });
        var P = new Float32Array(vTot * 3), C = new Float32Array(vTot * 3), F = new Uint32Array(iTot);
        var vOff = 0, iOff = 0;
        var batch = { key: key, kind: kind, items: list, full: F, visStarts: null, visItems: null };
        list.forEach(function (it) {
          var g = it.geo;
          P.set(pos.subarray(g[0] * 3, (g[0] + g[1]) * 3), vOff * 3);
          var src = idx.subarray(g[2], g[2] + g[3]);
          for (var j = 0; j < src.length; j++) F[iOff + j] = src[j] + vOff;
          it._b = { batch: batch, v: vOff, vc: g[1], i: iOff, ic: g[3] };
          vOff += g[1]; iOff += g[3];
        });
        var geo = new T.BufferGeometry();
        geo.setAttribute("position", new T.BufferAttribute(P, 3));
        geo.setAttribute("color", new T.BufferAttribute(C, 3));
        batch.mesh = new T.Mesh(geo, kind === "rebar" ? self.matRebar : self.matMain);
        batch.mesh.userData.batch = batch;
        self.scene.add(batch.mesh);
        self.batches.push(batch);
        self.rebuildIndex(batch);
      });
      this.dirty = true;
    },
    removeKind: function (kind) {
      var self = this;
      this.batches = this.batches.filter(function (b) {
        if (b.kind !== kind) return true;
        self.scene.remove(b.mesh); b.mesh.geometry.dispose();
        return false;
      });
      this.dirty = true;
    },
    rebuildIndex: function (batch) {
      var n = 0, cnt = 0;
      batch.items.forEach(function (it) { if (!S.hidden.has(it.k)) { n += it._b.ic; cnt++; } });
      var arr = new Uint32Array(n), starts = new Uint32Array(cnt), vis = [];
      var o = 0, c = 0;
      batch.items.forEach(function (it) {
        if (S.hidden.has(it.k)) return;
        arr.set(batch.full.subarray(it._b.i, it._b.i + it._b.ic), o);
        starts[c++] = o; vis.push(it); o += it._b.ic;
      });
      var geo = batch.mesh.geometry;
      geo.setIndex(new window.THREE.BufferAttribute(arr, 1));
      geo.computeBoundingSphere();
      geo.computeBoundingBox();
      batch.visStarts = starts; batch.visItems = vis;
      batch.mesh.visible = n > 0;
      if (batch.edges) this.rebuildEdges(batch);
      this.dirty = true;
    },
    rebuildAll: function () {
      var self = this;
      this.batches.forEach(function (b) { self.rebuildIndex(b); });
      this.updateOutline();
    },
    // 윤곽선: 객체마다 한 번 만들어 두고 보이는 것만 이어 붙인다 (큰 모델은 생략)
    buildEdges: function () {
      var T = window.THREE, self = this;
      var tri = 0;
      this.batches.forEach(function (b) { if (b.kind === "main") tri += b.full.length / 3; });
      if (tri > 400000) return;
      this.batches.forEach(function (b) {
        if (b.kind !== "main") return;
        var P = b.mesh.geometry.attributes.position.array;
        b.items.forEach(function (it) {
          var r = it._b;
          var g = new T.BufferGeometry();
          g.setAttribute("position", new T.BufferAttribute(P.slice(r.v * 3, (r.v + r.vc) * 3), 3));
          var loc = new Uint32Array(r.ic);
          for (var j = 0; j < r.ic; j++) loc[j] = b.full[r.i + j] - r.v;
          g.setIndex(new T.BufferAttribute(loc, 1));
          var e = new T.EdgesGeometry(g, 28);
          it._edge = e.attributes.position.array;
          g.dispose(); e.dispose();
        });
        b.edges = new T.LineSegments(new T.BufferGeometry(), self.matEdge);
        self.scene.add(b.edges);
        self.rebuildEdges(b);
      });
      this.dirty = true;
    },
    rebuildEdges: function (b) {
      var n = 0;
      b.items.forEach(function (it) { if (it._edge && !S.hidden.has(it.k)) n += it._edge.length; });
      var arr = new Float32Array(n), o = 0;
      b.items.forEach(function (it) { if (it._edge && !S.hidden.has(it.k)) { arr.set(it._edge, o); o += it._edge.length; } });
      b.edges.geometry.dispose();
      var g = new window.THREE.BufferGeometry();
      g.setAttribute("position", new window.THREE.BufferAttribute(arr, 3));
      b.edges.geometry = g;
      b.edges.visible = n > 0;
    },
    paint: function () {
      var self = this;
      this.batches.forEach(function (b) {
        var C = b.mesh.geometry.attributes.color.array;
        b.items.forEach(function (it) {
          var rgb = hexToRgb(S.selected.has(it.k) ? SEL_COLOR : colorOf(it));
          var s = it._b.v * 3, e = (it._b.v + it._b.vc) * 3;
          for (var j = s; j < e; j += 3) { C[j] = rgb[0]; C[j + 1] = rgb[1]; C[j + 2] = rgb[2]; }
        });
        b.mesh.geometry.attributes.color.needsUpdate = true;
      });
      this.updateOutline();
      this.dirty = true;
    },
    updateOutline: function () {
      var list = [];
      S.selected.forEach(function (k) { var it = S.byK.get(k); if (it && it._b && !S.hidden.has(k)) list.push(it); });
      this.setOutline(list.slice(0, 200));
    },
    setOutline: function (list) {
      var T = window.THREE;
      if (this.outline) { this.scene.remove(this.outline); this.outline.geometry.dispose(); this.outline = null; }
      if (!list.length || !T) return;
      var parts = [], n = 0;
      list.forEach(function (it) {
        var arr = it._edge;
        if (!arr) {
          var b = it._b.batch, r = it._b;
          var P = b.mesh.geometry.attributes.position.array;
          var g = new T.BufferGeometry();
          g.setAttribute("position", new T.BufferAttribute(P.slice(r.v * 3, (r.v + r.vc) * 3), 3));
          var loc = new Uint32Array(r.ic);
          for (var j = 0; j < r.ic; j++) loc[j] = b.full[r.i + j] - r.v;
          g.setIndex(new T.BufferAttribute(loc, 1));
          var e = new T.EdgesGeometry(g, 28);
          arr = e.attributes.position.array;
          g.dispose(); e.dispose();
        }
        parts.push(arr); n += arr.length;
      });
      var all = new Float32Array(n), o = 0;
      parts.forEach(function (a) { all.set(a, o); o += a.length; });
      var geo = new T.BufferGeometry();
      geo.setAttribute("position", new T.BufferAttribute(all, 3));
      this.outline = new T.LineSegments(geo, this.matOutline);
      this.outline.renderOrder = 10;
      this.scene.add(this.outline);
      this.dirty = true;
    },
    pick: function (cx, cy, mainOnly) {
      var canvas = this.renderer.domElement, rect = canvas.getBoundingClientRect();
      var T = window.THREE;
      var m = new T.Vector2(((cx - rect.left) / rect.width) * 2 - 1, -((cy - rect.top) / rect.height) * 2 + 1);
      this.raycaster.setFromCamera(m, this.camera);
      var meshes = this.batches.filter(function (b) { return b.mesh.visible && (!mainOnly || b.kind === "main"); }).map(function (b) { return b.mesh; });
      var hits = this.raycaster.intersectObjects(meshes, false);
      var planes = this.planes;
      for (var h = 0; h < hits.length; h++) {
        var hit = hits[h], ok = true;
        for (var p = 0; p < planes.length; p++) if (planes[p].distanceToPoint(hit.point) < 0) { ok = false; break; }
        if (!ok) continue;
        var b = hit.object.userData.batch, pos = hit.faceIndex * 3;
        var lo = 0, hi = b.visStarts.length - 1;
        while (lo < hi) { var mid = (lo + hi + 1) >> 1; if (b.visStarts[mid] <= pos) lo = mid; else hi = mid - 1; }
        return b.visItems[lo];
      }
      return null;
    },
    // 보이는 객체(또는 주어진 객체) 범위로 카메라 맞춤
    fit: function (list) {
      var T = window.THREE;
      var box = new T.Box3(), any = false;
      (list || S.items.concat(S.rebarOn ? S.barItems : [])).forEach(function (it) {
        if (!it.bb || S.hidden.has(it.k)) return;
        box.expandByPoint(new T.Vector3(it.bb[0], it.bb[1], it.bb[2]));
        box.expandByPoint(new T.Vector3(it.bb[3], it.bb[4], it.bb[5]));
        any = true;
      });
      if (!any) return;
      var c = box.getCenter(new T.Vector3()), size = box.getSize(new T.Vector3()).length() || 1;
      this.target.copy(c);
      this.radius = size / (2 * Math.tan((this.camera.fov * Math.PI) / 360)) * 0.82;
      this.camera.near = Math.max(0.01, size / 2000);
      this.camera.far = size * 50 + 100;
      this.camera.updateProjectionMatrix();
      this.dirty = true;
    },
    view: function (name) {
      var v = { iso: [-Math.PI / 4, Math.PI / 3.2], top: [-Math.PI / 2, 0.0001], front: [-Math.PI / 2, Math.PI / 2], right: [0, Math.PI / 2] }[name];
      if (!v) return;
      this.theta = v[0]; this.phi = v[1];
      this.fit();
    },
    bindControls: function (canvas) {
      var self = this, pointers = new Map(), mode = null, moved = 0, last = null, pinch = null;
      canvas.addEventListener("contextmenu", function (e) { e.preventDefault(); });
      canvas.addEventListener("pointerleave", function () { clearTimeout(self._ht); $("#bpHover").hidden = true; });
      canvas.addEventListener("pointerdown", function (e) {
        canvas.setPointerCapture(e.pointerId);
        pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
        moved = 0; last = { x: e.clientX, y: e.clientY };
        if (pointers.size === 2) {
          var p = Array.from(pointers.values());
          pinch = { d: Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y), cx: (p[0].x + p[1].x) / 2, cy: (p[0].y + p[1].y) / 2 };
          mode = "pinch";
        } else {
          mode = (e.button === 2 || e.button === 1 || e.shiftKey) ? "pan" : "rotate";
        }
        $("#bpHover").hidden = true;
      });
      canvas.addEventListener("pointermove", function (e) {
        if (!pointers.has(e.pointerId)) { self.hover(e); return; }
        pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
        if (mode === "pinch" && pointers.size === 2) {
          var p = Array.from(pointers.values());
          var d = Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y), cx = (p[0].x + p[1].x) / 2, cy = (p[0].y + p[1].y) / 2;
          if (pinch.d > 0) self.radius *= pinch.d / Math.max(d, 1);
          self.panBy(cx - pinch.cx, cy - pinch.cy);
          pinch = { d: d, cx: cx, cy: cy };
          moved += 10; self.dirty = true;
          return;
        }
        var dx = e.clientX - last.x, dy = e.clientY - last.y;
        last = { x: e.clientX, y: e.clientY };
        moved += Math.abs(dx) + Math.abs(dy);
        if (mode === "rotate") {
          self.theta -= dx * 0.008;
          self.phi = Math.min(Math.PI - 0.001, Math.max(0.0001, self.phi - dy * 0.008));
        } else if (mode === "pan") {
          self.panBy(dx, dy);
        }
        self.dirty = true;
      });
      function up(e) {
        var wasClick = pointers.size === 1 && moved < 5 && mode !== "pinch";
        pointers.delete(e.pointerId);
        if (pointers.size === 0) {
          if (wasClick && e.button === 0) onCanvasClick(e);
          mode = null;
        } else if (pointers.size === 1) {
          mode = "rotate"; var p = Array.from(pointers.values())[0]; last = { x: p.x, y: p.y };
        }
      }
      canvas.addEventListener("pointerup", up);
      canvas.addEventListener("pointercancel", function (e) { pointers.delete(e.pointerId); mode = null; });
      canvas.addEventListener("wheel", function (e) {
        e.preventDefault();
        var f = Math.exp(Math.sign(e.deltaY) * Math.min(Math.abs(e.deltaY), 120) * 0.0012);
        // 커서 쪽으로 다가가기
        var T = window.THREE, rect = canvas.getBoundingClientRect();
        var m = new T.Vector2(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1);
        self.raycaster.setFromCamera(m, self.camera);
        var n = new T.Vector3().subVectors(self.camera.position, self.target).normalize();
        var plane = new T.Plane().setFromNormalAndCoplanarPoint(n, self.target);
        var p = new T.Vector3();
        if (self.raycaster.ray.intersectPlane(plane, p)) self.target.lerp(p, 1 - f);
        self.radius *= f;
        self.dirty = true;
      }, { passive: false });
      canvas.addEventListener("dblclick", function () { if (S.selected.size) self.fit(selItems()); });
    },
    panBy: function (dx, dy) {
      var T = window.THREE;
      var h = this.renderer.domElement.clientHeight || 1;
      var scale = (2 * this.radius * Math.tan((this.camera.fov * Math.PI) / 360)) / h;
      var right = new T.Vector3().setFromMatrixColumn(this.camera.matrix, 0);
      var upv = new T.Vector3().setFromMatrixColumn(this.camera.matrix, 1);
      this.target.addScaledVector(right, -dx * scale).addScaledVector(upv, dy * scale);
    },
    hover: function (e) {
      if (window.matchMedia("(hover: none)").matches) return;
      var self = this;
      clearTimeout(this._ht);
      this._ht = setTimeout(function () {
        var it = self.pick(e.clientX, e.clientY, true), tip = $("#bpHover");
        if (!it) { tip.hidden = true; return; }
        var rect = $("#bpViewport").getBoundingClientRect();
        tip.style.left = (e.clientX - rect.left) + "px";
        tip.style.top = (e.clientY - rect.top) + "px";
        tip.textContent = it.cat + " · " + (it.name || it.cls) + " · " + storeyLabel(it.storey);
        tip.hidden = false;
      }, 70);
    },
    // 단면: axis x|y|z 위치 t(0~1), box는 선택 범위
    setSection: function (mode, t, flip) {
      var T = window.THREE;
      this.planes.length = 0;
      if (mode) {
        var box = modelBox();
        if (mode === "box") {
          var sb = new T.Box3();
          selItems().forEach(function (it) { if (it.bb) { sb.expandByPoint(new T.Vector3(it.bb[0], it.bb[1], it.bb[2])); sb.expandByPoint(new T.Vector3(it.bb[3], it.bb[4], it.bb[5])); } });
          if (sb.isEmpty()) sb = box;
          var pad = 0.3;
          this.planes.push(new T.Plane(new T.Vector3(1, 0, 0), -(sb.min.x - pad)), new T.Plane(new T.Vector3(-1, 0, 0), sb.max.x + pad),
            new T.Plane(new T.Vector3(0, 1, 0), -(sb.min.y - pad)), new T.Plane(new T.Vector3(0, -1, 0), sb.max.y + pad),
            new T.Plane(new T.Vector3(0, 0, 1), -(sb.min.z - pad)), new T.Plane(new T.Vector3(0, 0, -1), sb.max.z + pad));
          $("#bpSecVal").textContent = "선택 범위 ±0.3m";
        } else {
          var ax = { x: 0, y: 1, z: 2 }[mode];
          var lo = box.min.getComponent(ax), hi = box.max.getComponent(ax);
          var v = lo + (hi - lo) * t;
          var n = new T.Vector3(); n.setComponent(ax, flip ? 1 : -1);
          this.planes.push(new T.Plane(n, flip ? -v : v));
          var origin = (S.result && S.result.meta.origin) || [0, 0, 0];
          $("#bpSecVal").textContent = mode.toUpperCase() + " = " + fmt(v + origin[ax], 2) + " m";
        }
      }
      this.dirty = true;
    }
  };

  function modelBox() {
    var T = window.THREE, box = new T.Box3();
    S.items.forEach(function (it) {
      if (!it.bb) return;
      box.expandByPoint(new T.Vector3(it.bb[0], it.bb[1], it.bb[2]));
      box.expandByPoint(new T.Vector3(it.bb[3], it.bb[4], it.bb[5]));
    });
    if (box.isEmpty()) box.set(new T.Vector3(-1, -1, -1), new T.Vector3(1, 1, 1));
    return box;
  }

  function colorOf(it) {
    if (it.kind === "bar") return REBAR_COLOR;
    var m = S.colorMode;
    if (m === "mat") return MAT_COLOR[it.mat.class] || "#5d6d80";
    if (m === "storey") {
      var i = S.result.storeys.findIndex(function (s) { return s.k === it.storey; });
      return i < 0 ? "#4a5868" : STOREY_COLORS[i % STOREY_COLORS.length];
    }
    if (m === "issue") {
      var lv = (it.flags || []).reduce(function (a, f) { return f.lv === "warn" ? "warn" : (a || f.lv); }, null);
      return lv === "warn" ? "#ef8a4a" : lv === "info" ? "#5aa9e6" : "#3a4757";
    }
    if (m === "diff") {
      if (!S.compare) return "#3a4757";
      var st = S.compare.status[it.guid];
      return st === "added" ? "#4cc38a" : st === "modified" ? "#f1b54a" : "#3a4757";
    }
    if (it.mat.class === "non_concrete") return "#46566a";
    return CAT_COLOR[it.cat] || CAT_COLOR["기타"];
  }

  // ─────────────── 선택 ───────────────
  function selItems() {
    var out = [];
    S.selected.forEach(function (k) { var it = S.byK.get(k); if (it) out.push(it); });
    return out;
  }
  function select(keys, additive) {
    if (!additive) S.selected.clear();
    keys.forEach(function (k) {
      if (additive && S.selected.has(k) && keys.length === 1) S.selected.delete(k);
      else S.selected.add(k);
    });
    V.paint();
    renderSelection();
    markTree();
    markTables();
  }
  function onCanvasClick(e) {
    var it = V.pick(e.clientX, e.clientY, false);
    if (!it) { if (!(e.shiftKey || e.ctrlKey || e.metaKey)) select([], false); return; }
    select([it.k], e.shiftKey || e.ctrlKey || e.metaKey);
  }
  function hideKeys(keys) { keys.forEach(function (k) { S.hidden.add(k); }); V.rebuildAll(); renderTree(); }
  function isolateKeys(keys) {
    if (!keys.length) return;
    var keep = new Set(keys);
    // 격리한 부재 안의 IFC 철근도 함께 남긴다
    S.barItems.forEach(function (b) { if (b.host && keep.has(b.host)) keep.add(b.k); });
    S.items.concat(S.barItems).forEach(function (it) { if (!keep.has(it.k)) S.hidden.add(it.k); else S.hidden.delete(it.k); });
    V.rebuildAll(); renderTree(); V.fit(keys.map(function (k) { return S.byK.get(k); }).filter(Boolean));
  }
  function showAll() { S.hidden.clear(); V.rebuildAll(); renderTree(); }

  // ─────────────── 데이터 적재 ───────────────
  function loadProjects(selectVersionId) {
    if (!AUTH) return Promise.resolve();
    return api("/api/bim/projects/").then(function (d) {
      S.projects = d.projects;
      $("#bpTopMid").hidden = false;
      $("#bpUploadBtn").hidden = false;
      $("#bpExcelBtn").hidden = false;
      var ps = $("#bpProject");
      ps.innerHTML = S.projects.length ? S.projects.map(function (p) {
        return '<option value="' + p.id + '">' + esc(p.name) + "</option>";
      }).join("") : '<option value="">프로젝트 없음</option>';
      if (!S.project || !S.projects.some(function (p) { return p.id === S.project.id; })) S.project = S.projects[0] || null;
      if (selectVersionId) {
        S.projects.forEach(function (p) { p.versions.forEach(function (v) { if (v.id === selectVersionId) S.project = p; }); });
      }
      if (S.project) {
        S.project = S.projects.find(function (p) { return p.id === S.project.id; });
        ps.value = String(S.project.id);
      }
      renderVersions(selectVersionId);
    }).catch(function (e) { toast(e.message, true); });
  }
  function renderVersions(selectId) {
    var vs = $("#bpVersion");
    var list = S.project ? S.project.versions : [];
    var stLabel = { ready: "", processing: " · 처리 중", queued: " · 대기", error: " · 오류" };
    vs.innerHTML = list.length ? list.map(function (v) {
      return '<option value="' + v.id + '">' + esc((v.label ? v.label + " — " : "") + v.name) + (stLabel[v.status] || "") + "</option>";
    }).join("") : '<option value="">모델 없음 — IFC를 불러오세요</option>';
    var pick = null;
    if (selectId) pick = list.find(function (v) { return v.id === selectId; });
    if (!pick && S.version) pick = list.find(function (v) { return v.id === S.version.id; });
    if (!pick) pick = list.find(function (v) { return v.status === "ready"; }) || list[0];
    if (pick) { vs.value = String(pick.id); openVersion(pick); }
    else { S.version = null; resetModel(); }
  }
  function openVersion(v) {
    var same = S.version && S.version.id === v.id && S.result;
    S.version = v;
    updateStatus(v);
    if (v.status === "ready") {
      if (!same) loadModel(v);
    } else {
      if (!same) resetModel();
      if (v.status === "processing" || v.status === "queued") poll(v.id);
    }
  }
  function updateStatus(v) {
    var st = $("#bpStatus");
    st.hidden = !v;
    if (!v) return;
    st.className = "bp-status" + (v.status === "error" ? " is-err" : v.status === "ready" ? "" : " is-busy");
    st.textContent = v.status === "ready" ? (v.schema + " · 부재 " + v.elements + "개 · " + (v.message || ""))
      : v.status === "error" ? ("오류: " + (v.error || "")) : (v.message || "처리 중") + " " + v.progress + "%";
    st.title = st.textContent;
    var pr = $("#bpProgress");
    pr.hidden = !(v.status === "processing" || v.status === "queued");
    if (!pr.hidden) {
      $("#bpProgressBar").style.width = v.progress + "%";
      $("#bpProgressText").textContent = (v.message || "처리 대기") + " · " + v.progress + "%";
    }
    if (v.status === "error") showOverlayMessage("IFC를 해석하지 못했습니다", v.error, true);
  }
  function poll(id) {
    clearTimeout(S.pollTimer);
    S.pollTimer = setTimeout(function () {
      api("/api/bim/versions/" + id + "/status/").then(function (d) {
        var v = d.version;
        if (!S.version || S.version.id !== id) return;
        S.version = v;
        updateStatus(v);
        if (v.status === "ready") { toast("해석이 끝났습니다."); loadProjects(id); }
        else if (v.status === "error") { loadProjects(id); }
        else poll(id);
      }).catch(function () { poll(id); });
    }, 1500);
  }
  function showOverlayMessage(title, msg, isErr) {
    var ov = $("#bpOverlay");
    ov.hidden = false;
    ov.innerHTML = '<div class="bp-empty"><h1>' + esc(title) + '</h1><p class="' + (isErr ? "bp-error" : "bp-muted") + '">' + esc(msg || "") +
      '</p><div class="bp-row">' + (isErr && S.version ? '<button class="bp-btn" id="bpReprocess">다시 처리</button>' : "") +
      '<button class="bp-btn bp-btn-accent" id="bpEmptyUpload2">IFC 불러오기</button></div></div>';
    var rp = $("#bpReprocess");
    if (rp) rp.onclick = function () {
      post("/api/bim/versions/" + S.version.id + "/action/", { action: "reprocess" }).then(function () {
        toast("다시 처리합니다."); loadProjects(S.version.id);
      }).catch(function (e) { toast(e.message, true); });
    };
    $("#bpEmptyUpload2").onclick = openUpload;
  }
  function resetModel() {
    S.result = null; S.takeoff = null; S.items = []; S.barItems = []; S.byK = new Map(); S.selected.clear(); S.hidden.clear();
    S.compare = null; S.rebarLoaded = false; S.rebarOn = false;
    if (V.ready) V.clear();
    $("#bpExcelBtn").disabled = true;
    $("#bpRebarBtn").disabled = true;
    $("#bpTree").innerHTML = '<p class="bp-muted">모델을 불러오면 층·부재 트리가 나타납니다.</p>';
    $("#bpIssues").innerHTML = "";
    $("#bpIssueCount").textContent = "";
    $$("[data-bpane]").forEach(function (p) { p.innerHTML = '<p class="bp-muted">모델을 불러오면 표가 나타납니다.</p>'; });
    renderSelection();
    if (!S.version) {
      $("#bpOverlay").hidden = false;
    }
  }
  function loadModel(v) {
    resetModel();
    $("#bpOverlay").hidden = true;
    var pr = $("#bpProgress");
    pr.hidden = false;
    $("#bpProgressBar").style.width = "30%";
    $("#bpProgressText").textContent = "모델 데이터 내려받는 중";
    var base = "/api/bim/versions/" + v.id + "/";
    Promise.all([loadThree(), api(base + "result/"), api(base + "geometry/main/", { binary: true }), api(base + "takeoff/")])
      .then(function (r) {
        if (!S.version || S.version.id !== v.id) return;
        $("#bpProgressBar").style.width = "80%";
        $("#bpProgressText").textContent = "3D 장면 만드는 중";
        if (!V.ready) V.init();
        S.result = r[1];
        S.takeoff = r[3];
        S.storeyName = {};
        S.result.storeys.forEach(function (s) { S.storeyName[s.k] = s.name; });
        S.items = S.result.elements.map(function (el) { el.kind = "el"; return el; });
        S.barItems = (S.result.bars || []).map(function (b) {
          b.kind = "bar"; b.cat = "철근"; b.mat = { class: "rebar" }; b.flags = (b.flags || []).map(function (m) { return { lv: "info", msg: m }; });
          return b;
        });
        S.items.forEach(function (it) { S.byK.set(it.k, it); });
        S.barItems.forEach(function (it) { S.byK.set(it.k, it); });
        indexRows();
        V.addBatches(r[2], S.result.geometry, S.items, "main");
        V.paint();
        V.view("iso");
        setTimeout(function () { V.buildEdges(); }, 30);
        var g = V.grid, box = modelBox();
        g.position.set((box.min.x + box.max.x) / 2, (box.min.y + box.max.y) / 2, box.min.z);
        g.scale.setScalar(Math.max(1, Math.ceil(Math.max(box.max.x - box.min.x, box.max.y - box.min.y) * 1.6 / 100)));
        $("#bpRebarBtn").disabled = !S.barItems.length;
        $("#bpRebarBtn").title = S.barItems.length ? "IFC 철근 " + S.barItems.length + "개 표시" : "이 IFC에는 철근 객체가 없습니다";
        $("#bpExcelBtn").disabled = false;
        pr.hidden = true;
        renderTree(); renderIssues(); renderBottom(); renderSelection();
      })
      .catch(function (e) {
        pr.hidden = true;
        showOverlayMessage("모델을 불러오지 못했습니다", e.message, true);
      });
  }
  function indexRows() {
    S.rowsByK = new Map();
    if (S.takeoff) S.takeoff.summary.rows.forEach(function (r) { S.rowsByK.set(r.k, r); });
  }
  function refreshTakeoff() {
    if (!S.version) return Promise.resolve();
    return api("/api/bim/versions/" + S.version.id + "/takeoff/").then(function (d) {
      S.takeoff = d; indexRows(); renderBottom(); renderSelection();
    });
  }
  function toggleRebar() {
    if (!S.barItems.length) return;
    S.rebarOn = !S.rebarOn;
    $("#bpRebarBtn").classList.toggle("is-on", S.rebarOn);
    if (!S.rebarOn) { V.removeKind("rebar"); return; }
    if (!S.barItems.some(function (b) { return b.geo; })) { toast("철근 객체가 많아 형상을 만들지 않았습니다 — 수량은 속성값으로 산출됨", true); return; }
    toast("철근 형상 내려받는 중…");
    api("/api/bim/versions/" + S.version.id + "/geometry/rebar/", { binary: true }).then(function (buf) {
      if (!S.rebarOn) return;
      V.addBatches(buf, S.result.rebar_geometry, S.barItems, "rebar");
      V.paint();
      toast("IFC 철근 " + S.barItems.length + "개 표시");
    }).catch(function (e) { toast(e.message, true); S.rebarOn = false; $("#bpRebarBtn").classList.remove("is-on"); });
  }

  // ─────────────── 트리 ───────────────
  function treeGroups() {
    var groups = [];
    var order = S.result.storeys.map(function (s) { return s.k; }).concat([null]);
    order.forEach(function (sk) {
      var cats = {};
      S.items.forEach(function (it) { if (it.storey === sk) (cats[it.cat] = cats[it.cat] || []).push(it); });
      var catList = CATS.filter(function (c) { return cats[c]; }).map(function (c) { return { cat: c, items: cats[c] }; });
      if (catList.length) groups.push({ storey: sk, cats: catList });
    });
    return groups;
  }
  function renderTree() {
    if (!S.result) return;
    var q = ($("#bpTreeSearch").value || "").trim().toLowerCase();
    var tree = $("#bpTree");
    if (q) {
      var hits = S.items.concat(S.barItems).filter(function (it) {
        return ((it.name || "") + " " + (it.type || "") + " " + (it.guid || it.k) + " " + it.cls).toLowerCase().indexOf(q) >= 0;
      }).slice(0, 300);
      tree.innerHTML = hits.length ? hits.map(elNode).join("") : '<p class="bp-muted">검색 결과 없음</p>';
      markTree();
      return;
    }
    var m = S.result.meta, html = [];
    html.push('<div class="bp-tn" data-node="all"><span class="tw">▾</span><span class="nm"><b>' + esc(m.project || "프로젝트") + "</b>" +
      (m.building ? " · " + esc(m.building) : "") + '</span><span class="cnt">' + S.items.length + '</span></div><div class="bp-tchild">');
    treeGroups().forEach(function (g, gi) {
      var all = [];
      g.cats.forEach(function (c) { all = all.concat(c.items); });
      var hiddenAll = all.every(function (it) { return S.hidden.has(it.k); });
      html.push('<div class="bp-tn' + (hiddenAll ? " is-hidden" : "") + '" data-node="s" data-s="' + gi + '"><span class="tw">' + (gi === 0 ? "▾" : "▸") + '</span><span class="nm">' +
        esc(storeyLabel(g.storey)) + '</span><span class="cnt">' + all.length + '</span><button class="eye" title="숨김/표시" data-eye="s" data-s="' + gi + '">👁</button></div>');
      html.push('<div class="bp-tchild" data-child="s' + gi + '"' + (gi === 0 ? "" : " hidden") + ">");
      g.cats.forEach(function (c, ci) {
        var hid = c.items.every(function (it) { return S.hidden.has(it.k); });
        html.push('<div class="bp-tn' + (hid ? " is-hidden" : "") + '" data-node="c" data-s="' + gi + '" data-c="' + ci + '"><span class="tw">▸</span><span class="bp-swatch" style="background:' +
          CAT_COLOR[c.cat] + '"></span><span class="nm">' + esc(c.cat) + '</span><span class="cnt">' + c.items.length +
          '</span><button class="eye" title="숨김/표시" data-eye="c" data-s="' + gi + '" data-c="' + ci + '">👁</button></div><div class="bp-tchild" data-child="c' + gi + "_" + ci + '" hidden></div>');
      });
      html.push("</div>");
    });
    if (S.barItems.length) {
      var hb = S.barItems.every(function (it) { return S.hidden.has(it.k); });
      html.push('<div class="bp-tn' + (hb ? " is-hidden" : "") + '" data-node="bars"><span class="tw">•</span><span class="bp-swatch" style="background:' + REBAR_COLOR +
        '"></span><span class="nm">IFC 철근 객체</span><span class="cnt">' + S.barItems.length + "</span></div>");
    }
    html.push("</div>");
    tree.innerHTML = html.join("");
    markTree();
  }
  function elNode(it) {
    var hid = S.hidden.has(it.k);
    var tag = it.kind === "bar" ? '<span class="bp-tag">철근</span>' : '<span class="bp-tag ' + esc(it.mat.class) + '">' + esc(MAT_LABEL[it.mat.class] || "") + "</span>";
    return '<div class="bp-tn' + (hid ? " is-hidden" : "") + '" data-node="e" data-k="' + esc(it.k) + '"><span class="tw"></span><span class="nm" title="' + esc(it.name) + '">' +
      esc(it.name || it.cls) + "</span> " + tag + (it.geo ? "" : ' <span class="bp-tag">형상 없음</span>') + "</div>";
  }
  function markTree() {
    $$("#bpTree .bp-tn[data-k]").forEach(function (n) { n.classList.toggle("is-sel", S.selected.has(n.getAttribute("data-k"))); });
  }
  function treeItems(node) {
    var g = treeGroups(), s = node.getAttribute("data-s"), c = node.getAttribute("data-c");
    var type = node.getAttribute("data-node") || node.getAttribute("data-eye");
    if (type === "s") { var out = []; g[+s].cats.forEach(function (x) { out = out.concat(x.items); }); return out; }
    if (type === "c") return g[+s].cats[+c].items;
    if (type === "bars") return S.barItems;
    if (type === "all") return S.items.slice();
    return [];
  }
  $("#bpTree").addEventListener("click", function (e) {
    var eye = e.target.closest(".eye");
    if (eye) {
      e.stopPropagation();
      var items = treeItems(eye);
      var allHidden = items.every(function (it) { return S.hidden.has(it.k); });
      items.forEach(function (it) { if (allHidden) S.hidden.delete(it.k); else S.hidden.add(it.k); });
      V.rebuildAll(); renderTree();
      return;
    }
    var node = e.target.closest(".bp-tn");
    if (!node) return;
    var type = node.getAttribute("data-node");
    if (type === "e") { select([node.getAttribute("data-k")], e.shiftKey || e.ctrlKey || e.metaKey); return; }
    if (type === "bars") {
      if (!S.rebarOn) toggleRebar();
      select(S.barItems.map(function (b) { return b.k; }), false);
      return;
    }
    var tw = e.target.closest(".tw");
    if (type === "s" || type === "c") {
      if (tw) {
        // 펼치기/접기만
        var key = type === "s" ? "s" + node.getAttribute("data-s") : "c" + node.getAttribute("data-s") + "_" + node.getAttribute("data-c");
        var child = $('[data-child="' + key + '"]');
        child.hidden = !child.hidden;
        tw.textContent = child.hidden ? "▸" : "▾";
        if (type === "c" && !child.hidden && !child.innerHTML) {
          var its = treeItems(node);
          child.innerHTML = its.slice(0, 600).map(elNode).join("") + (its.length > 600 ? '<p class="bp-muted">… ' + (its.length - 600) + "개 더 (검색으로 찾기)</p>" : "");
          markTree();
        }
        return;
      }
      select(treeItems(node).map(function (it) { return it.k; }), e.shiftKey || e.ctrlKey || e.metaKey);
    } else if (type === "all") {
      if (tw) return;
      select(treeItems(node).map(function (it) { return it.k; }), false);
    }
  });
  $("#bpTree").addEventListener("dblclick", function (e) {
    var node = e.target.closest(".bp-tn");
    if (!node) return;
    var items = node.getAttribute("data-k") ? [S.byK.get(node.getAttribute("data-k"))] : treeItems(node);
    V.fit(items.filter(Boolean));
  });
  $("#bpTreeSearch").addEventListener("input", function () { clearTimeout(renderTree._t); renderTree._t = setTimeout(renderTree, 180); });

  // ─────────────── 속성 패널 ───────────────
  function qtyBox(label, val, unit, opts) {
    opts = opts || {};
    return '<div><label>' + label + (opts.adj ? ' <span class="bp-adj-mark">조정</span>' : "") + "</label>" +
      (val == null ? '<span class="bp-muted">' + (opts.none || "–") + "</span>" : '<span class="bp-qty">' + fmt(val, unit === "kg" ? 2 : 3) + "<small>" + unit + "</small></span>") + "</div>";
  }
  function flagsHtml(flags) {
    return (flags || []).map(function (f) { return '<div class="bp-flag ' + esc(f.lv) + '">' + esc(f.msg) + "</div>"; }).join("");
  }
  function renderSelection() {
    var box = $("#bpObj"), props = $("#bpProps");
    var items = selItems();
    if (!items.length) {
      box.innerHTML = '<p class="bp-muted">3D나 트리에서 부재를 선택하세요.<br>Shift/Ctrl+클릭으로 여러 개 선택, 두 번 클릭하면 확대.</p>';
      props.innerHTML = '<p class="bp-muted">선택한 객체의 IFC 속성이 여기에 나옵니다.</p>';
      return;
    }
    var actions = '<div class="bp-row" style="margin:8px 0">' +
      '<button class="bp-btn bp-btn-sm" data-sel="hide">숨김</button><button class="bp-btn bp-btn-sm" data-sel="isolate">격리</button>' +
      '<button class="bp-btn bp-btn-sm" data-sel="zoom">확대</button>' +
      (items.some(function (i) { return i.kind === "el"; }) ? '<button class="bp-btn bp-btn-sm" data-sel="adjust">수동 조정</button>' : "") + "</div>";
    if (items.length > 1) {
      var c = 0, f = 0, rb = 0, rbn = 0, inc = 0, lo = 0, hi = 0;
      items.forEach(function (it) {
        var r = S.rowsByK.get(it.k);
        if (r && r.included) { inc++; c += r.conc || 0; f += r.form || 0; if (r.rebar != null) { rb += r.rebar; rbn++; } }
        if (it.kind === "bar" && it.kg) { rb += it.kg; rbn++; }
      });
      box.innerHTML = '<div class="bp-card"><h3>' + items.length + "개 선택</h3>" +
        '<p class="bp-muted">합계 포함 부재 ' + inc + "개 기준</p>" + '<div class="bp-q-grid">' +
        qtyBox("콘크리트", c, "㎥") + qtyBox("거푸집", f, "㎡") + qtyBox("철근(실측)", rbn ? rb : null, "kg", { none: "IFC 철근 없음" }) + "</div>" + actions + "</div>";
      props.innerHTML = '<p class="bp-muted">여러 객체가 선택되어 있습니다. 하나만 고르면 IFC 속성을 보여 줍니다.</p>';
      bindSelActions(box);
      return;
    }
    var it = items[0];
    if (it.kind === "bar") {
      var host = it.host ? S.byK.get(it.host) : null;
      box.innerHTML = '<div class="bp-card"><span class="bp-tag">IfcReinforcingBar</span> <span class="bp-tag meas">IFC 실측</span>' +
        '<div class="bp-obj-title">' + esc(it.name || it.k) + "</div>" +
        '<table class="bp-kv"><tr><th>KS 호칭</th><td>' + esc(it.ks || "해당 없음") + "</td></tr><tr><th>지름</th><td>" + (it.d_mm ? fmt(it.d_mm, 1) + " mm" : "–") +
        "</td></tr><tr><th>길이</th><td>" + (it.L_m ? fmt(it.L_m, 3) + " m" : "–") + "</td></tr><tr><th>본수</th><td>" + it.n + "</td></tr><tr><th>중량</th><td><b>" +
        (it.kg != null ? fmt(it.kg, 3) + " kg" : "계산 불가") + "</b></td></tr><tr><th>배정 부재</th><td>" + (host ? esc(host.cat + " " + (host.name || host.k)) : "미배정") +
        "</td></tr><tr><th>층</th><td>" + esc(storeyLabel(it.storey)) + "</td></tr></table>" +
        '<h4>계산 근거</h4><div class="bp-formula">' + esc(it.basis) + "</div>" + flagsHtml(it.flags) + actions + "</div>";
      bindSelActions(box);
      loadProps(it);
      return;
    }
    var row = S.rowsByK.get(it.k) || {};
    var adj = row.adjusted || [];
    var q = it.q || {};
    var html = '<div class="bp-card"><div class="bp-row"><span class="bp-tag">' + esc(it.cls) + '</span><span class="bp-tag">' + esc(it.cat) +
      '</span><span class="bp-tag">' + esc(storeyLabel(it.storey)) + '</span><span class="bp-tag ' + esc(it.mat.class) + '">' + esc(MAT_LABEL[it.mat.class] || "") + "</span></div>" +
      '<div class="bp-obj-title">' + esc(it.name || it.k) + "</div>" + (it.type ? '<div class="bp-muted">' + esc(it.type) + "</div>" : "") +
      '<p class="bp-muted" style="margin:6px 0">' + (row.included ? "콘크리트 합계에 <b style=\"color:var(--teal)\">포함</b>" : "콘크리트 합계에서 <b>제외</b>") +
      (adj.indexOf("include") >= 0 ? " (수동)" : "") + "</p>" +
      '<div class="bp-q-grid">' +
      qtyBox("콘크리트", row.included ? row.conc : (it.conc ? it.conc.m3 : null), "㎥", { adj: adj.indexOf("concrete_m3") >= 0, none: "대상 아님" }) +
      qtyBox("거푸집", row.included ? row.form : (it.form ? it.form.m2 : null), "㎡", { adj: adj.indexOf("formwork_m2") >= 0, none: "대상 아님" }) +
      qtyBox("철근(실측)", row.rebar != null ? row.rebar : null, "kg", { adj: adj.indexOf("rebar_kg") >= 0, none: S.barItems.length ? "이 부재 안 철근 없음" : "IFC 철근 없음" }) +
      "</div>" + actions + "</div>";
    html += '<div class="bp-card"><h3>산출 근거</h3>';
    html += "<h4>재질 판정</h4><div class=\"bp-formula\">" + esc(it.mat.basis) + (it.mat.fck ? " · 강도 " + it.mat.fck + "MPa" : "") + "</div>";
    if (it.conc) html += "<h4>콘크리트</h4><div class=\"bp-formula\">" + esc(it.conc.formula) + "</div>";
    if (it.form) html += "<h4>거푸집 — " + esc(it.form.rule) + "</h4><div class=\"bp-formula\">" + esc(it.form.formula) + "</div>";
    if (it.rebar) html += "<h4>철근 (IFC 실측)</h4><div class=\"bp-formula\">" + esc(it.rebar.formula) + "</div>";
    else if (row.included && row.conc) {
      var rng = estRange(it.cat, row.conc);
      html += '<h4>철근</h4><div class="bp-formula">이 부재에는 IFC 철근 객체가 없어 실측값이 없습니다.' +
        (rng ? '</div><div class="bp-flag info">참고 추정 범위(실측 아님): ' + fmt(rng[0], 0) + " ~ " + fmt(rng[1], 0) + " kg — 통상 철근콘크리트비 " + rng[2] + " kg/㎥ × 콘크리트" : "") + "</div>";
    }
    if (q.vol_net != null) {
      html += '<h4>형상 값</h4><table class="bp-kv"><tr><th>순체적</th><td>' + fmt(q.vol_net, 4) + " ㎥" + (q.closed ? "" : " (형상 열림)") + "</td></tr>" +
        (q.vol_gross != null ? "<tr><th>총체적 / 개구부</th><td>" + fmt(q.vol_gross, 4) + " / " + fmt(q.vol_open, 4) + " ㎥</td></tr>" : "") +
        "<tr><th>면적 상/하/측</th><td>" + fmt(q.a_top, 2) + " / " + fmt(q.a_bot, 2) + " / " + fmt(q.a_side, 2) + " ㎡</td></tr>" +
        (q.qto && q.qto.NetVolume != null ? "<tr><th>IFC Qto NetVolume</th><td>" + fmt(q.qto.NetVolume, 4) + " ㎥</td></tr>" : "") +
        (q.qto && q.qto.GrossVolume != null ? "<tr><th>IFC Qto GrossVolume</th><td>" + fmt(q.qto.GrossVolume, 4) + " ㎥</td></tr>" : "") + "</table>";
    }
    html += "</div>";
    if (it.flags && it.flags.length) html += '<div class="bp-card"><h3>검증</h3>' + flagsHtml(it.flags) + "</div>";
    box.innerHTML = html;
    bindSelActions(box);
    loadProps(it);
  }
  var RATIO = { "기초": [30, 150], "기둥": [150, 280], "보": [140, 270], "슬래브": [45, 130], "벽": [60, 160], "계단": [70, 180] };
  function estRange(cat, conc) {
    var r = RATIO[cat];
    return r ? [r[0] * conc, r[1] * conc, r[0] + "~" + r[1]] : null;
  }
  function bindSelActions(box) {
    $$("[data-sel]", box).forEach(function (b) {
      b.onclick = function () {
        var a = b.getAttribute("data-sel"), keys = Array.from(S.selected);
        if (a === "hide") hideKeys(keys);
        else if (a === "isolate") isolateKeys(keys);
        else if (a === "zoom") V.fit(selItems());
        else if (a === "adjust") openAdjust();
      };
    });
  }
  function loadProps(it) {
    var box = $("#bpProps");
    box.innerHTML = '<p class="bp-muted">속성 불러오는 중…</p>';
    api("/api/bim/versions/" + S.version.id + "/props/" + encodeURIComponent(it.k) + "/").then(function (d) {
      if (!S.selected.has(it.k) || S.selected.size !== 1) return;
      var p = d.props, html = '<div class="bp-card"><h3>기본 속성</h3><table class="bp-kv">';
      Object.keys(p.attributes).forEach(function (k) {
        if (p.attributes[k] != null && p.attributes[k] !== "") html += "<tr><th>" + esc(k) + "</th><td>" + esc(p.attributes[k]) + "</td></tr>";
      });
      html += "</table></div>";
      if (p.materials && p.materials.layers && p.materials.layers.length) {
        html += '<div class="bp-card"><h3>재질 (' + esc(p.materials.kind || "") + ')</h3><table class="bp-kv">';
        p.materials.layers.forEach(function (l) {
          html += "<tr><th>" + esc(l.name || "(이름 없음)") + "</th><td>" + (l.thickness_mm != null ? fmt(l.thickness_mm, 1) + " mm" : "") + (l.fraction != null ? " · 비율 " + l.fraction : "") + "</td></tr>";
        });
        html += "</table></div>";
      }
      var ps = p.psets || {};
      Object.keys(ps).sort().forEach(function (name, i) {
        html += '<details class="bp-pset"' + (i < 2 ? " open" : "") + "><summary>" + esc(name) + '</summary><table class="bp-kv">';
        Object.keys(ps[name]).forEach(function (k) {
          var v = ps[name][k];
          html += "<tr><th>" + esc(k) + "</th><td>" + esc(Array.isArray(v) ? v.join(", ") : v) + "</td></tr>";
        });
        html += "</table></details>";
      });
      if (!Object.keys(ps).length) html += '<p class="bp-muted">속성집합(Pset) 없음</p>';
      box.innerHTML = html;
    }).catch(function (e) { box.innerHTML = '<p class="bp-error">' + esc(e.message) + "</p>"; });
  }

  // ─────────────── 검증(좌측) ───────────────
  function renderIssues() {
    var r = S.result, html = [], n = 0;
    r.flags.forEach(function (f) { n++; html.push('<div class="bp-flag ' + esc(f.lv) + '">' + esc(f.msg) + "</div>"); });
    var byCode = {};
    S.items.forEach(function (it) { (it.flags || []).forEach(function (f) { (byCode[f.code] = byCode[f.code] || { lv: f.lv, items: [], msg: f.msg }).items.push(it.k); }); });
    var NAMES = { G1: "형상 열림", G2: "형상 생성 실패", G3: "표시용 간이 형상", Q1: "IFC 수량과 형상 차이", D1: "중복 객체 의심", V1: "부재 겹침(공제됨)", M1: "재질 미확인", M2: "다층 재료", M3: "프리캐스트/패널", O4: "개구부 없는 창호", R4: "철근 있는 재질 미확인 부재" };
    Object.keys(byCode).forEach(function (code) {
      var g = byCode[code];
      n += g.items.length;
      html.push('<div class="bp-flag ' + esc(g.lv) + '" style="cursor:pointer" data-issue="' + esc(code) + '"><b>' + esc(NAMES[code] || code) + "</b> · " + g.items.length + "개 <span class=\"bp-muted\">(눌러서 선택)</span></div>");
    });
    if (!html.length) html.push('<p class="bp-muted">검증에서 걸린 항목이 없습니다.</p>');
    $("#bpIssues").innerHTML = html.join("");
    $("#bpIssueCount").textContent = n ? n : "";
    $$("[data-issue]", $("#bpIssues")).forEach(function (d) {
      d.onclick = function () { select(byCode[d.getAttribute("data-issue")].items, false); V.fit(selItems()); };
    });
  }

  // ─────────────── 하단 패널 ───────────────
  function renderBottom() {
    renderSummary(); renderElements(); renderRebar(); renderChecks(); renderAdjust(); renderCompare(); renderBudget();
  }
  function kpi(label, val, cls) { return '<div class="bp-kpi ' + (cls || "") + '"><label>' + label + "</label><b>" + val + "</b></div>"; }
  function renderSummary() {
    var s = S.takeoff.summary, t = s.totals, measured = s.rebar_source === "measured";
    var html = '<div class="bp-kpis">' + kpi("현장타설 콘크리트", fmt(t.conc, 3) + " ㎥") + kpi("거푸집", fmt(t.form, 3) + " ㎡") +
      (measured ? kpi("철근 · IFC 실측", fmt(t.rebar_kg / 1000, 3) + " ton") : kpi("철근 · IFC 실측", "IFC 철근 객체 없음", "none")) +
      kpi("철근 추정 범위 · 참고(실측 아님)", fmt(t.est_lo / 1000, 2) + " ~ " + fmt(t.est_hi / 1000, 2) + " ton", "est") + "</div>";
    if (measured && (s.rebar_unhosted_kg || s.rebar_excluded_kg)) {
      html += '<p class="bp-note">철근 합계에는 부재 미배정 철근 ' + fmt(s.rebar_unhosted_kg, 1) + " kg이 포함되어 있습니다. 합계 제외 부재(프리캐스트·재질 미확인) 안 철근 " +
        fmt(s.rebar_excluded_kg, 1) + " kg은 합계에 넣지 않았습니다.</p>";
    }
    if (s.excluded_count) html += '<p class="bp-note warn">재질 미확인·프리캐스트 등으로 합계에서 빠진 부재 ' + s.excluded_count + '개 — 「검증」·「객체별」에서 확인하고 필요하면 수동으로 포함하세요.</p>';
    html += '<table class="bp-table"><thead><tr><th>층</th><th>부재</th><th class="n">개수</th><th class="n">콘크리트(㎥)</th><th class="n">거푸집(㎡)</th><th class="n">철근 실측(kg)</th><th class="n est">철근 추정 범위(kg) · 참고</th><th class="n">조정</th></tr></thead><tbody>';
    s.lines.forEach(function (l, i) {
      html += '<tr class="click" data-line="' + i + '"><td>' + esc(l.storey_name) + "</td><td>" + esc(l.cat) + '</td><td class="n">' + l.n + '</td><td class="n">' + fmt(l.conc) +
        '</td><td class="n">' + fmt(l.form) + '</td><td class="n">' + (l.rebar_n_el ? fmt(l.rebar_kg, 1) : '<span class="bp-muted">없음</span>') +
        '</td><td class="n est">' + (l.est_n_el ? fmt(l.est_lo, 0) + " ~ " + fmt(l.est_hi, 0) : "–") + '</td><td class="n">' + (l.adjusted || "") + "</td></tr>";
    });
    html += '<tr class="is-total"><td>합계</td><td></td><td class="n">' + t.n + '</td><td class="n">' + fmt(t.conc) + '</td><td class="n">' + fmt(t.form) + '</td><td class="n">' +
      (measured ? fmt(t.rebar_kg, 1) : "없음") + '</td><td class="n est">' + fmt(t.est_lo, 0) + " ~ " + fmt(t.est_hi, 0) + "</td><td></td></tr></tbody></table>";
    if (s.by_fck.length > 1 || (s.by_fck[0] && s.by_fck[0].fck)) {
      html += '<h4 style="margin:12px 0 4px">강도별 콘크리트</h4><table class="bp-table" style="width:auto"><thead><tr><th>강도</th><th class="n">콘크리트(㎥)</th></tr></thead><tbody>' +
        s.by_fck.map(function (f) { return "<tr><td>" + (f.fck ? f.fck + " MPa" : "강도 미확인") + '</td><td class="n">' + fmt(f.conc) + "</td></tr>"; }).join("") + "</tbody></table>";
    }
    html += '<p class="bp-note">철근 추정 범위는 철근 객체가 없는 포함 부재에 국내 RC 통상 철근콘크리트비(kg/㎥)를 곱한 참고값이며, 실측 합계·예산 합계에 들어가지 않습니다.</p>';
    var pane = $('[data-bpane="summary"]');
    pane.innerHTML = html;
    $$("tr[data-line]", pane).forEach(function (tr) {
      tr.onclick = function () {
        var l = s.lines[+tr.getAttribute("data-line")];
        var keys = s.rows.filter(function (r) { return r.included && r.storey === l.storey && r.cat === l.cat; }).map(function (r) { return r.k; });
        select(keys, false); V.fit(selItems());
      };
    });
  }
  function renderElements() {
    var pane = $('[data-bpane="elements"]');
    var st = S.result.storeys;
    pane.innerHTML = '<div class="bp-filters"><input class="bp-search" type="search" id="bpElQ" placeholder="이름·타입·GlobalId">' +
      '<select class="bp-inp" id="bpElCat"><option value="">전체 부재</option>' + CATS.map(function (c) { return "<option>" + c + "</option>"; }).join("") + "</select>" +
      '<select class="bp-inp" id="bpElSt"><option value="*">전체 층</option>' + st.map(function (s) { return '<option value="' + esc(s.k) + '">' + esc(s.name) + "</option>"; }).join("") + '<option value="">층 미지정</option></select>' +
      '<select class="bp-inp" id="bpElF"><option value="">전체</option><option value="inc">합계 포함</option><option value="exc">합계 제외(콘크리트 후보)</option><option value="adj">수동 조정됨</option><option value="warn">경고 있음</option><option value="unknown">재질 미확인</option></select>' +
      '<button class="bp-btn bp-btn-sm" id="bpElSelAll">결과 모두 선택</button><span class="bp-muted" id="bpElCount"></span></div><div id="bpElTable"></div>';
    var keep = S.elFilter || {};
    ["bpElQ", "bpElCat", "bpElSt", "bpElF"].forEach(function (id) {
      if (keep[id] != null) $("#" + id).value = keep[id];
      $("#" + id).addEventListener("input", function () {
        S.elFilter = S.elFilter || {};
        S.elFilter[id] = this.value;
        S.elPage = 0; drawElTable();
      });
    });
    $("#bpElSelAll").onclick = function () { select(filteredEls().map(function (r) { return r.k; }), false); V.fit(selItems()); };
    drawElTable();
  }
  function filteredEls() {
    var q = ($("#bpElQ").value || "").toLowerCase(), cat = $("#bpElCat").value, stv = $("#bpElSt").value, f = $("#bpElF").value;
    return S.takeoff.summary.rows.filter(function (r) {
      var it = S.byK.get(r.k);
      if (!it) return false;
      if (cat && r.cat !== cat) return false;
      if (stv !== "*" && (r.storey || "") !== stv) return false;
      if (f === "inc" && !r.included) return false;
      if (f === "exc" && (r.included || r.conc0 == null)) return false;
      if (f === "adj" && !r.adjusted.length) return false;
      if (f === "warn" && !(it.flags || []).some(function (x) { return x.lv === "warn"; })) return false;
      if (f === "unknown" && ["unknown", "mixed"].indexOf(it.mat.class) < 0) return false;
      if (q && ((it.name || "") + " " + (it.type || "") + " " + it.guid + " " + it.cls).toLowerCase().indexOf(q) < 0) return false;
      return true;
    });
  }
  function drawElTable() {
    var rows = filteredEls(), per = 200, pages = Math.max(1, Math.ceil(rows.length / per));
    S.elPage = Math.min(S.elPage, pages - 1);
    var part = rows.slice(S.elPage * per, S.elPage * per + per);
    $("#bpElCount").textContent = rows.length + "개" + (pages > 1 ? " · " + (S.elPage + 1) + "/" + pages + "쪽" : "");
    var html = '<table class="bp-table"><thead><tr><th>층</th><th>부재</th><th>이름</th><th>재질 판정</th><th>합계</th><th class="n">콘크리트(㎥)</th><th class="n">거푸집(㎡)</th><th class="n">철근 실측(kg)</th><th>조정</th><th>검증</th></tr></thead><tbody>';
    part.forEach(function (r) {
      var it = S.byK.get(r.k), w = (it.flags || []).filter(function (x) { return x.lv === "warn"; }).length;
      html += '<tr class="click' + (r.adjusted.length ? " is-adj" : "") + (r.included ? "" : " ex") + (S.selected.has(r.k) ? " is-sel" : "") + '" data-k="' + esc(r.k) + '"><td>' + esc(storeyLabel(r.storey)) + "</td><td>" + esc(r.cat) +
        "</td><td>" + esc(it.name || it.cls) + '</td><td><span class="bp-tag ' + esc(it.mat.class) + '">' + esc(MAT_LABEL[it.mat.class] || "") + "</span></td><td>" + (r.included ? "포함" : "제외") +
        '</td><td class="n">' + fmt(r.included ? r.conc : r.conc0) + '</td><td class="n">' + fmt(r.included ? r.form : r.form0) + '</td><td class="n">' + (r.rebar != null ? fmt(r.rebar, 2) : '<span class="bp-muted">없음</span>') +
        "</td><td>" + esc(r.adjusted.map(function (a) { return FIELD_LABEL[a] || a; }).join(", ")) + "</td><td>" + (w ? '<span class="bp-tag unknown">경고 ' + w + "</span>" : "") + "</td></tr>";
    });
    html += "</tbody></table>";
    if (pages > 1) {
      html += '<div class="bp-row" style="margin-top:8px"><button class="bp-btn bp-btn-sm" id="bpElPrev"' + (S.elPage ? "" : " disabled") + '>이전</button><button class="bp-btn bp-btn-sm" id="bpElNext"' +
        (S.elPage < pages - 1 ? "" : " disabled") + ">다음</button></div>";
    }
    var t = $("#bpElTable");
    t.innerHTML = html;
    $$("tr[data-k]", t).forEach(function (tr) {
      tr.onclick = function (e) { select([tr.getAttribute("data-k")], e.shiftKey || e.ctrlKey || e.metaKey); };
      tr.ondblclick = function () { V.fit(selItems()); };
    });
    if ($("#bpElPrev")) $("#bpElPrev").onclick = function () { S.elPage--; drawElTable(); };
    if ($("#bpElNext")) $("#bpElNext").onclick = function () { S.elPage++; drawElTable(); };
  }
  function markTables() {
    $$('.bp-table tr[data-k]').forEach(function (tr) { tr.classList.toggle("is-sel", S.selected.has(tr.getAttribute("data-k"))); });
  }
  function renderRebar() {
    var pane = $('[data-bpane="rebar"]'), bars = S.barItems, s = S.takeoff.summary;
    if (!bars.length) {
      pane.innerHTML = '<div class="bp-kpis">' + kpi("철근 · IFC 실측", "IFC 철근 객체 없음", "none") +
        kpi("철근 추정 범위 · 참고(실측 아님)", fmt(s.totals.est_lo / 1000, 2) + " ~ " + fmt(s.totals.est_hi / 1000, 2) + " ton", "est") + "</div>" +
        '<p class="bp-note warn">이 IFC에는 철근 객체(IfcReinforcingBar 등)가 없습니다. 실측 철근 수량은 만들지 않으며, 추정 범위는 참고로만 표시합니다.</p>' +
        '<p class="bp-note">배근 상세가 담긴 구조 IFC(Revit·Tekla 등에서 철근 포함 내보내기)를 올리면 철근을 객체별로 산출합니다. 철근 정보가 없는 모델의 배근도 기반 산출은 「AI수량산출 자동화」를 이용하세요.</p>';
      return;
    }
    var groups = {};
    bars.forEach(function (b) {
      var key = b.ks || (b.d_mm ? "Ø" + fmt(b.d_mm, 1) : "지름 미상");
      var g = groups[key] = groups[key] || { n: 0, L: 0, kg: 0, cnt: 0 };
      g.cnt++; g.n += b.n || 1; g.L += (b.L_m || 0) * (b.n || 1); g.kg += b.kg || 0;
    });
    var hosted = bars.filter(function (b) { return b.host; }).length;
    var html = '<div class="bp-kpis">' + kpi("철근 · IFC 실측 합계", fmt(s.totals.rebar_kg / 1000, 3) + " ton") + kpi("철근 객체", bars.length + "개") +
      kpi("부재에 배정", hosted + "개") + kpi("미배정", (bars.length - hosted) + "개") + "</div>" +
      '<div class="bp-grid2"><div><table class="bp-table"><thead><tr><th>규격</th><th class="n">객체</th><th class="n">본수</th><th class="n">총길이(m)</th><th class="n">중량(kg)</th></tr></thead><tbody>' +
      Object.keys(groups).sort().map(function (k) {
        var g = groups[k];
        return "<tr><td>" + esc(k) + '</td><td class="n">' + g.cnt + '</td><td class="n">' + g.n + '</td><td class="n">' + fmt(g.L, 2) + '</td><td class="n">' + fmt(g.kg, 2) + "</td></tr>";
      }).join("") + '</tbody></table><p class="bp-note">KS 호칭과 맞는 철근은 KS 단위중량, 나머지는 공칭지름 이론중량(π/4·d²·7,850)으로 계산합니다. 합계 제외 부재 안 철근 ' + fmt(s.rebar_excluded_kg, 1) +
      ' kg은 실측 합계에 넣지 않았습니다.</p></div><div><table class="bp-table"><thead><tr><th>이름</th><th>규격</th><th class="n">길이(m)</th><th class="n">kg</th><th>배정</th></tr></thead><tbody>' +
      bars.slice(0, 300).map(function (b) {
        var h = b.host ? S.byK.get(b.host) : null;
        return '<tr class="click" data-k="' + esc(b.k) + '"><td>' + esc(b.name) + "</td><td>" + esc(b.ks || (b.d_mm ? "Ø" + b.d_mm : "")) + '</td><td class="n">' + fmt(b.L_m, 3) + '</td><td class="n">' + fmt(b.kg, 3) +
          "</td><td>" + (h ? esc(h.cat + " " + (h.name || "")) : '<span class="bp-muted">미배정</span>') + "</td></tr>";
      }).join("") + "</tbody></table>" + (bars.length > 300 ? '<p class="bp-note">처음 300개만 표시 — 전체는 Excel에 있습니다.</p>' : "") + "</div></div>";
    pane.innerHTML = html;
    $$("tr[data-k]", pane).forEach(function (tr) {
      tr.onclick = function () { if (!S.rebarOn) toggleRebar(); select([tr.getAttribute("data-k")], false); };
    });
  }
  function renderChecks() {
    var r = S.result, pane = $('[data-bpane="checks"]');
    var html = "<h4 style=\"margin:0 0 6px\">모델 전체</h4>" + (r.flags.length ? flagsHtml(r.flags) : '<p class="bp-muted">전체 경고 없음</p>');
    html += '<div class="bp-grid2"><div><h4>개구부 ' + r.openings.length + '개</h4><table class="bp-table"><thead><tr><th>개구부</th><th>호스트</th><th class="n">면적(㎡)</th><th>채움</th><th>검증</th></tr></thead><tbody>' +
      r.openings.map(function (o) {
        var h = S.byK.get(o.host);
        return '<tr class="click" data-k="' + esc(o.host) + '"><td>' + esc(o.name) + "</td><td>" + esc(h ? h.cat + " " + (h.name || "") : o.host) + '</td><td class="n" title="' + esc(o.basis) + '">' + fmt(o.area, 3) +
          "</td><td>" + esc(o.fill.join(", ") || "없음") + '</td><td class="wrap">' + (o.checks.length ? o.checks.map(function (c) { return '<span class="' + (c.lv === "warn" ? "bp-error" : "bp-muted") + '">' + esc(c.msg) + "</span>"; }).join("<br>") : '<span class="bp-muted">이상 없음</span>') + "</td></tr>";
      }).join("") + "</tbody></table>" + (r.openings.length ? "" : '<p class="bp-muted">IFC에 개구부(IfcOpeningElement)가 없습니다.</p>') + "</div>";
    html += '<div><h4>부재 겹침(중복 체적) ' + r.overlaps.length + '건</h4><table class="bp-table"><thead><tr><th>우선</th><th>공제 대상</th><th class="n">겹침(㎥)</th><th class="n">공제(㎥)</th><th>방식</th></tr></thead><tbody>' +
      r.overlaps.map(function (o) {
        return '<tr class="click" data-pair="' + esc(o.a) + "," + esc(o.b) + '"><td>' + esc(o.a_cat + " " + (o.a_name || "")) + "</td><td>" + esc(o.b_cat + " " + (o.b_name || "")) + (o.same_cat ? ' <span class="bp-tag unknown">같은 종류</span>' : "") +
          '</td><td class="n">' + fmt(o.vol, 4) + '</td><td class="n">' + fmt(o.deducted, 4) + "</td><td>" + esc(o.how || "") + "</td></tr>";
      }).join("") + "</tbody></table>" + (r.overlaps.length ? '<p class="bp-note">우선순위: 기초 > 기둥 > 벽 > 보 > 슬래브 > 계단 > 기타 — 낮은 쪽에서 공제합니다.</p>' : '<p class="bp-muted">콘크리트 부재끼리 1L 이상 겹친 곳이 없습니다.</p>');
    html += "<h4>중복 객체 " + r.duplicates.length + "건</h4>" + (r.duplicates.length ? r.duplicates.map(function (d, i) {
      return '<div class="bp-flag warn" style="cursor:pointer" data-dup="' + i + '">' + esc(d.cls) + " 같은 위치·형상 " + d.keys.length + "개 (체적 " + fmt(d.vol, 3) + "㎥)</div>";
    }).join("") : '<p class="bp-muted">없음</p>') + "</div></div>";
    pane.innerHTML = html;
    $$("tr[data-k]", pane).forEach(function (tr) { tr.onclick = function () { select([tr.getAttribute("data-k")], false); V.fit(selItems()); }; });
    $$("tr[data-pair]", pane).forEach(function (tr) { tr.onclick = function () { select(tr.getAttribute("data-pair").split(","), false); V.fit(selItems()); }; });
    $$("[data-dup]", pane).forEach(function (d) { d.onclick = function () { select(r.duplicates[+d.getAttribute("data-dup")].keys, false); V.fit(selItems()); }; });
  }
  function renderAdjust() {
    var pane = $('[data-bpane="adjust"]'), list = S.takeoff.adjustments;
    var html = '<div class="bp-row" style="margin-bottom:8px"><button class="bp-btn bp-btn-accent bp-btn-sm" id="bpAdjOpen">선택한 부재 조정</button>' +
      '<span class="bp-muted">조정은 지우지 않고 이력으로 남습니다. 취소하면 자동 산출값으로 돌아갑니다.</span></div>';
    html += '<table class="bp-table"><thead><tr><th>일시</th><th>상태</th><th>부재</th><th>항목</th><th class="n">원래값</th><th class="n">조정값</th><th>사유</th><th>작성자</th><th></th></tr></thead><tbody>' +
      list.slice().reverse().map(function (a) {
        var it = S.byK.get(a.element_key);
        var val = a.field === "include" ? (a.value ? "포함" : "제외") : fmt(a.value);
        var orig = a.field === "include" ? (a.original_value ? "포함" : "제외") : fmt(a.original_value);
        return '<tr class="click' + (a.active ? "" : " ex") + '" data-k="' + esc(a.element_key) + '"><td>' + esc(a.created_at) + "</td><td>" + (a.active ? "유효" : "취소됨") + "</td><td>" +
          esc(it ? it.cat + " " + (it.name || it.k) : a.element_key) + "</td><td>" + esc(FIELD_LABEL[a.field]) + '</td><td class="n">' + orig + '</td><td class="n">' + val + '</td><td class="wrap">' + esc(a.reason) +
          "</td><td>" + esc(a.created_by) + "</td><td>" + (a.active ? '<button class="bp-btn bp-btn-sm" data-cancel="' + a.id + '">취소</button>' : "") + "</td></tr>";
      }).join("") + "</tbody></table>" + (list.length ? "" : '<p class="bp-muted">아직 수동 조정이 없습니다.</p>');
    pane.innerHTML = html;
    $("#bpAdjOpen").onclick = openAdjust;
    $$("tr[data-k]", pane).forEach(function (tr) { tr.onclick = function (e) { if (e.target.closest("[data-cancel]")) return; select([tr.getAttribute("data-k")], false); }; });
    $$("[data-cancel]", pane).forEach(function (b) {
      b.onclick = function () {
        post("/api/bim/versions/" + S.version.id + "/adjust/", { action: "cancel", id: b.getAttribute("data-cancel") })
          .then(function () { toast("조정을 취소했습니다."); return refreshTakeoff(); }).catch(function (e) { toast(e.message, true); });
      };
    });
  }
  function renderCompare() {
    var pane = $('[data-bpane="compare"]');
    var others = (S.project ? S.project.versions : []).filter(function (v) { return v.status === "ready" && v.id !== S.version.id; });
    if (!others.length) {
      pane.innerHTML = '<p class="bp-muted">같은 프로젝트에 해석이 끝난 다른 모델이 있어야 비교할 수 있습니다. 설계변경 전/후 IFC를 같은 프로젝트에 올려 주세요.</p>';
      return;
    }
    var html = '<div class="bp-filters"><span>기준(변경 전)</span><select class="bp-inp" id="bpCmpBase">' + others.map(function (v) {
      return '<option value="' + v.id + '"' + (S.compareBase === v.id ? " selected" : "") + ">" + esc((v.label ? v.label + " — " : "") + v.name) + "</option>";
    }).join("") + '</select><span>→ 현재 모델(변경 후)</span><button class="bp-btn bp-btn-accent bp-btn-sm" id="bpCmpGo">비교</button>' +
      (S.compare ? '<a class="bp-btn bp-btn-sm" href="/api/bim/versions/' + S.version.id + "/excel/?base=" + S.compare.baseId + '">비교 포함 Excel</a>' : "") + "</div>";
    if (S.compare) {
      var c = S.compare.data;
      html += '<div class="bp-kpis">' + kpi("추가", c.counts.added + "개") + kpi("삭제", c.counts.removed + "개") + kpi("변경", c.counts.modified + "개") +
        kpi("콘크리트 증감", sign(c.totals_new.conc - c.totals_old.conc, 3) + " ㎥") + kpi("거푸집 증감", sign(c.totals_new.form - c.totals_old.form, 3) + " ㎡") +
        (c.rebar_source_old === "measured" || c.rebar_source_new === "measured" ? kpi("철근(실측) 증감", sign(c.totals_new.rebar_kg - c.totals_old.rebar_kg, 1) + " kg") : kpi("철근", "IFC 철근 없음", "none")) + "</div>";
      html += '<div class="bp-grid2"><div><table class="bp-table"><thead><tr><th>부재</th><th class="n">콘크리트 전</th><th class="n">후</th><th class="n">증감</th><th class="n">거푸집 증감</th><th class="n">철근 증감(kg)</th></tr></thead><tbody>' +
        c.by_cat.map(function (x) {
          return "<tr><td>" + esc(x.cat) + '</td><td class="n">' + fmt(x.conc_old) + '</td><td class="n">' + fmt(x.conc_new) + '</td><td class="n">' + sign(x.conc_new - x.conc_old, 3) +
            '</td><td class="n">' + sign(x.form_new - x.form_old, 3) + '</td><td class="n">' + sign(x.rebar_new - x.rebar_old, 1) + "</td></tr>";
        }).join("") + '</tbody></table><p class="bp-note">3D 색을 「색: 설계변경」으로 바꾸면 추가(초록)·변경(노랑)이 표시됩니다. 삭제된 부재는 현재 모델에 없어 표에만 나옵니다.</p></div>' +
        '<div><table class="bp-table"><thead><tr><th>상태</th><th>부재</th><th>이름</th><th>변경 내용</th><th class="n">콘크리트</th></tr></thead><tbody>' +
        c.changes.slice(0, 400).map(function (ch) {
          var k = ch.k_new || "";
          return '<tr class="click" data-k="' + esc(k) + '"><td><span class="bp-st-chip ' + ch.status + '">' + { added: "추가", removed: "삭제", modified: "변경" }[ch.status] + "</span></td><td>" + esc(ch.cat) + "</td><td>" + esc(ch.name) +
            '</td><td class="wrap">' + esc(ch.reasons.join(", ")) + '</td><td class="n">' + sign(ch.d_conc, 3) + "</td></tr>";
        }).join("") + "</tbody></table></div></div>";
    }
    pane.innerHTML = html;
    $("#bpCmpGo").onclick = function () {
      var base = +$("#bpCmpBase").value;
      api("/api/bim/versions/" + S.version.id + "/compare/?base=" + base).then(function (d) {
        var status = {};
        d.compare.changes.forEach(function (ch) { status[ch.guid] = ch.status; });
        S.compare = { data: d.compare, status: status, baseId: base };
        S.compareBase = base;
        S.colorMode = "diff"; $("#bpColorMode").value = "diff"; V.paint();
        renderCompare();
      }).catch(function (e) { toast(e.message, true); });
    };
    $$("tr[data-k]", pane).forEach(function (tr) {
      tr.onclick = function () { var k = tr.getAttribute("data-k"); if (k && S.byK.has(k)) { select([k], false); V.fit(selItems()); } else toast("삭제된 부재 — 현재 모델에 없습니다."); };
    });
  }
  function sign(v, d) { if (v == null || isNaN(v)) return "–"; var s = fmt(Math.abs(v), d); return v > 1e-9 ? '<span class="bp-pos">+' + s + "</span>" : v < -1e-9 ? '<span class="bp-neg">−' + s + "</span>" : "0"; }
  function renderBudget() {
    var pane = $('[data-bpane="budget"]'), t = S.takeoff, b = t.budget, prices = t.unit_prices || {}, loss = b.loss;
    var keys = t.budget_items.map(function (x) { return x; });
    (t.summary.by_fck || []).forEach(function (f) {
      if (f.fck) keys.splice(1, 0, { key: "concrete_material@" + f.fck, name: "레미콘", spec: "fck " + f.fck + "MPa (강도별, 선택)", unit: "㎥" });
    });
    var html = '<div class="bp-grid2"><div><h4 style="margin:0 0 6px">단가표 (프로젝트별 · 원/단위)</h4><table class="bp-table bp-price-table"><thead><tr><th>항목</th><th>단위</th><th class="n">재료비</th><th class="n">노무비</th><th class="n">경비</th><th>출처</th></tr></thead><tbody>' +
      keys.map(function (x) {
        var p = prices[x.key] || {};
        return '<tr data-pk="' + esc(x.key) + '"><td>' + esc(x.name) + (x.spec ? ' <span class="bp-muted">' + esc(x.spec) + "</span>" : "") + "</td><td>" + esc(x.unit) + "</td>" +
          ["material", "labor", "expense"].map(function (f) { return '<td><input inputmode="decimal" data-f="' + f + '" value="' + (p[f] != null ? p[f] : "") + '"></td>'; }).join("") +
          '<td><input class="src" data-f="source" value="' + esc(p.source || "") + '" placeholder="예: 2026 하반기 견적"></td></tr>';
      }).join("") + "</tbody></table>" +
      '<div class="bp-filters" style="margin-top:8px"><span>할증(%)</span>콘크리트 <input class="bp-inp" style="width:70px" id="bpLossC" value="' + loss.concrete + '">거푸집 <input class="bp-inp" style="width:70px" id="bpLossF" value="' + loss.formwork +
      '">철근 <input class="bp-inp" style="width:70px" id="bpLossR" value="' + loss.rebar + '"></div>' +
      '<div class="bp-row"><button class="bp-btn bp-btn-accent bp-btn-sm" id="bpPriceSave">단가 저장·재계산</button><label class="bp-btn bp-btn-sm">단가표 불러오기(xlsx/csv)<input type="file" id="bpPriceFile" accept=".xlsx,.csv" hidden></label>' +
      '<a class="bp-btn bp-btn-sm" href="/api/bim/prices/template/">양식 내려받기</a></div>' +
      '<p class="bp-note">단가는 비어 있는 상태로 시작합니다. BIM PRO는 시세 단가를 만들지 않으며, 입력하거나 불러온 회사·견적 단가만 씁니다. 외부 단가 DB 자동 연동은 아직 없습니다.</p></div>';
    html += '<div><h4 style="margin:0 0 6px">실행예산 (직접공사비 — 골조 3개 공종)</h4><table class="bp-table"><thead><tr><th>품명</th><th>단위</th><th class="n">수량</th><th class="n">합계 단가</th><th class="n">금액(원)</th><th>상태</th></tr></thead><tbody>' +
      b.lines.map(function (l) {
        return '<tr title="' + esc(l.qty_basis) + '"><td>' + esc(l.name) + (l.spec ? ' <span class="bp-muted">' + esc(l.spec) + "</span>" : "") + "</td><td>" + esc(l.unit) + '</td><td class="n">' + (l.qty != null ? fmt(l.qty, 3) : '<span class="bp-muted">없음</span>') +
          '</td><td class="n">' + (l.unit_price ? won(l.unit_price.total) : "–") + '</td><td class="n">' + (l.amount ? won(l.amount.total) : "–") + "</td><td>" + (l.status === "산출" ? "산출" : '<span class="bp-error">' + esc(l.status) + "</span>") +
          (l.note ? ' <span class="bp-muted">' + esc(l.note) + "</span>" : "") + "</td></tr>";
      }).join("") + '<tr class="is-total"><td>합계</td><td></td><td></td><td></td><td class="n">' + won(b.total.total) + "</td><td>" + (b.complete ? "" : '<span class="bp-error">미완성</span>') + "</td></tr></tbody></table>" +
      '<p class="bp-note">재료비 ' + won(b.total.material) + " · 노무비 " + won(b.total.labor) + " · 경비 " + won(b.total.expense) + " 원. 행에 마우스를 올리면 수량 근거가 보입니다.</p>" +
      (b.missing.length ? '<p class="bp-note warn">단가·수량이 없는 항목: ' + esc(b.missing.join(", ")) + " — 합계에서 빠져 있습니다.</p>" : "") +
      (b.reference ? '<p class="bp-note warn">' + esc(b.reference.label) + ": 철근 " + b.reference.lo_t + "~" + b.reference.hi_t + " ton → " + won(b.reference.lo) + " ~ " + won(b.reference.hi) + " 원</p>" : "") +
      '<p class="bp-note">가설·동바리·비계·운반·간접비·일반관리비 등은 포함하지 않습니다.</p></div></div>';
    pane.innerHTML = html;
    $("#bpPriceSave").onclick = savePrices;
    $("#bpPriceFile").onchange = function () {
      var f = this.files[0];
      if (!f) return;
      var fd = new FormData(); fd.append("file", f);
      api("/api/bim/projects/" + S.project.id + "/prices/import/", { method: "POST", body: fd })
        .then(function (d) { toast("단가 " + d.imported + "개를 불러왔습니다."); return refreshTakeoff(); })
        .catch(function (e) { toast(e.message, true); });
    };
  }
  function savePrices() {
    var prices = {};
    $$("tr[data-pk]").forEach(function (tr) {
      var row = {};
      $$("input", tr).forEach(function (inp) { var v = inp.value.trim(); if (v !== "") row[inp.getAttribute("data-f")] = v; });
      if (Object.keys(row).length) prices[tr.getAttribute("data-pk")] = row;
    });
    var data = { prices: prices, loss: { concrete: $("#bpLossC").value, formwork: $("#bpLossF").value, rebar: $("#bpLossR").value } };
    post("/api/bim/projects/" + S.project.id + "/prices/", { data: JSON.stringify(data) })
      .then(function () { toast("단가를 저장했습니다."); return refreshTakeoff(); })
      .catch(function (e) { toast(e.message, true); });
  }

  // ─────────────── 수동 조정 대화상자 ───────────────
  function openAdjust() {
    var items = selItems().filter(function (i) { return i.kind === "el"; });
    if (!items.length) { toast("먼저 3D·트리·표에서 부재를 선택하세요.", true); return; }
    var dlg = $("#bpAdjDlg");
    $("#bpAdjTarget").textContent = items.length === 1 ? (items[0].cat + " · " + (items[0].name || items[0].k)) : (items.length + "개 부재 (값 조정은 각 부재에 같은 값이 들어갑니다)");
    $("#bpAdjErr").hidden = true;
    $("#bpAdjReason").value = "";
    $("#bpAdjVal").value = "";
    syncAdjField();
    dlg.showModal();
  }
  function syncAdjField() {
    var f = $("#bpAdjField").value;
    $("#bpAdjIncWrap").hidden = f !== "include";
    $("#bpAdjValWrap").hidden = f === "include";
    if (f !== "include" && S.selected.size === 1) {
      var it = selItems()[0], r = S.rowsByK.get(it.k) || {};
      $("#bpAdjVal").value = { concrete_m3: r.conc, formwork_m2: r.form, rebar_kg: r.rebar }[f] != null ? { concrete_m3: r.conc, formwork_m2: r.form, rebar_kg: r.rebar }[f] : "";
    }
  }
  $("#bpAdjField").addEventListener("change", syncAdjField);
  $("#bpAdjForm").addEventListener("submit", function (e) {
    e.preventDefault();
    var f = $("#bpAdjField").value;
    var keys = selItems().filter(function (i) { return i.kind === "el"; }).map(function (i) { return i.k; });
    post("/api/bim/versions/" + S.version.id + "/adjust/", {
      keys: keys.join(","), field: f, value: f === "include" ? $("#bpAdjInc").value : $("#bpAdjVal").value, reason: $("#bpAdjReason").value
    }).then(function (d) {
      $("#bpAdjDlg").close();
      toast(d.created + "개 부재를 조정했습니다.");
      return refreshTakeoff();
    }).catch(function (err) { var p = $("#bpAdjErr"); p.textContent = err.message; p.hidden = false; });
  });

  // ─────────────── 업로드 ───────────────
  function openUpload() {
    if (!AUTH) { location.href = "/accounts/login/?next=/bim-pro/"; return; }
    var start = S.project ? Promise.resolve() : createProject("내 프로젝트");
    start.then(function () {
      $("#bpUploadErr").hidden = true;
      $("#bpFile").value = "";
      $("#bpLabel").value = "";
      $("#bpUploadDlg").showModal();
    });
  }
  function createProject(name) {
    return post("/api/bim/projects/", { name: name }).then(function (d) {
      S.project = { id: d.project.id };
      return loadProjects();
    }).catch(function (e) { toast(e.message, true); });
  }
  $("#bpUploadForm").addEventListener("submit", function (e) {
    e.preventDefault();
    var f = $("#bpFile").files[0], err = $("#bpUploadErr");
    if (!f) return;
    if (f.size > MAX_MB * 1024 * 1024) { err.textContent = "파일이 너무 큽니다 (최대 " + MAX_MB + "MB)."; err.hidden = false; return; }
    var fd = new FormData();
    fd.append("file", f);
    fd.append("label", $("#bpLabel").value);
    var go = $("#bpUploadGo");
    go.disabled = true; go.textContent = "올리는 중…";
    api("/api/bim/projects/" + S.project.id + "/upload/", { method: "POST", body: fd }).then(function (d) {
      $("#bpUploadDlg").close();
      toast("업로드 완료 — 해석을 시작했습니다.");
      return loadProjects(d.version.id);
    }).catch(function (ex) { err.textContent = ex.message; err.hidden = false; })
      .then(function () { go.disabled = false; go.textContent = "올리고 해석하기"; });
  });

  // ─────────────── 구현 현황 ───────────────
  var SCOPE = [
    ["IFC 불러오기 (IFC2X3·IFC4·IFC4X3)", "ok", "ifcopenshell로 서버에서 해석. .ifc만 지원(.ifczip·RVT·DWG 불가)."],
    ["3D 뷰어 · 선택·숨김·격리", "ok", "회전·이동·확대(마우스·터치), 여러 개 선택, 트리 연동."],
    ["단면", "part", "X·Y·Z 평면과 선택 상자. 절단면 채움(캡)·여러 평면 동시 지정은 아직 없음."],
    ["층·부재 트리 / 객체 속성", "ok", "IfcBuildingStorey 기준. 층이 없는 IFC는 '층 미지정'."],
    ["콘크리트 산출 · 근거·계산식", "ok", "형상 체적, 다층 재료 비율, 겹침 공제(우선순위), 개구부 공제."],
    ["거푸집 산출", "part", "면 방향 규칙 + 맞닿은 면 공제(정확/표본). 거푸집 종류별 세분·동바리는 없음."],
    ["철근 산출 (IFC 철근 객체)", "ok", "KS 단위중량 또는 공칭지름 이론중량. 부재 자동 배정."],
    ["철근 (철근 객체 없는 모델)", "part", "실측값 없음으로 표시. 통상 철근비 참고 범위만 따로 보여 줌 — 배근도 기반 산출은 미구현."],
    ["개구부·중복·겹침 검증", "ok", "빈 개구부, 소규모 개구부, 공제 안 된 개구부, 개구부 없는 창호, 중복 객체, 부재 겹침."],
    ["수동 조정", "ok", "포함/제외, 콘크리트·거푸집·철근 값. 사유 필수, 이력 보존."],
    ["Excel 내보내기", "ok", "요약·층별·객체별 계산식·철근·검증·조정·실행예산·비교·산출기준."],
    ["설계변경 전후 비교", "ok", "GlobalId 기준 추가·삭제·변경과 물량 증감. 삭제 부재의 3D 표시는 없음."],
    ["단가 연동 · 실행예산", "part", "프로젝트 단가표 입력·xlsx/csv 불러오기, 골조 3개 공종 직접비. 조달청·물가정보 등 외부 DB 자동 연동은 미구현."],
    ["BCF 이슈·협업·클래시 검토", "no", "아직 없음."],
    ["대형 모델 성능", "part", "철근 2만 개 초과 시 철근 형상 생략, 삼각형 40만 개 초과 시 윤곽선 생략. 매우 큰 모델은 해석에 수 분 걸릴 수 있음."]
  ];
  function openScope() {
    $("#bpScopeBody").innerHTML = SCOPE.map(function (r) {
      var st = { ok: ['st-ok', "구현"], part: ["st-part", "일부"], no: ["st-no", "미구현"] }[r[1]];
      return "<tr><td>" + esc(r[0]) + '</td><td class="' + st[0] + '">' + st[1] + "</td><td>" + esc(r[2]) + "</td></tr>";
    }).join("");
    $("#bpScopeDlg").showModal();
  }

  // ─────────────── 이벤트 연결 ───────────────
  $$("[data-close]").forEach(function (b) { b.addEventListener("click", function () { b.closest("dialog").close(); }); });
  $("#bpScopeBtn").onclick = openScope;
  $("#bpUploadBtn").onclick = openUpload;
  var eu = $("#bpEmptyUpload"); if (eu) eu.onclick = openUpload;
  $("#bpNewProject").onclick = function () {
    var name = prompt("새 프로젝트 이름", "새 프로젝트");
    if (name) createProject(name);
  };
  $("#bpManage").onclick = function () {
    if (!S.project) { toast("먼저 프로젝트를 만드세요.", true); return; }
    $("#bpManageInfo").textContent = "프로젝트: " + (S.projects.find(function (p) { return p.id === S.project.id; }) || {}).name +
      (S.version ? " · 모델: " + (S.version.label ? S.version.label + " — " : "") + S.version.name : " · 모델 없음");
    $$("[data-manage]").forEach(function (b) { b.disabled = !S.version && b.getAttribute("data-manage").indexOf("project") < 0; });
    $("#bpManageDlg").showModal();
  };
  $("#bpManageDlg").addEventListener("click", function (e) {
    var b = e.target.closest("[data-manage]");
    if (!b) return;
    var act = b.getAttribute("data-manage"), dlg = $("#bpManageDlg");
    var proj = S.projects.find(function (p) { return p.id === S.project.id; }) || {};
    var done = function (msg, keepVersion) {
      return function () { dlg.close(); toast(msg); if (!keepVersion) { S.version = null; resetModel(); } return loadProjects(keepVersion ? S.version.id : null); };
    };
    var fail = function (err) { toast(err.message, true); };
    if (act === "label") {
      var label = prompt("모델 이름", S.version.label || "");
      if (label == null) return;
      post("/api/bim/versions/" + S.version.id + "/action/", { action: "label", label: label }).then(done("이름을 바꿨습니다.", true)).catch(fail);
    } else if (act === "reprocess") {
      if (!confirm("이 모델을 다시 해석할까요? 수동 조정 이력은 유지됩니다.")) return;
      post("/api/bim/versions/" + S.version.id + "/action/", { action: "reprocess" }).then(function () {
        dlg.close(); toast("다시 해석을 시작했습니다."); S.result = null; return loadProjects(S.version.id);
      }).catch(fail);
    } else if (act === "delete-version") {
      if (!confirm("모델 '" + (S.version.label || S.version.name) + "'을(를) 삭제할까요? 되돌릴 수 없습니다.")) return;
      post("/api/bim/versions/" + S.version.id + "/action/", { action: "delete" }).then(done("모델을 삭제했습니다.")).catch(fail);
    } else if (act === "rename-project") {
      var name = prompt("프로젝트 이름", proj.name || "");
      if (!name) return;
      post("/api/bim/projects/" + S.project.id + "/action/", { action: "rename", name: name }).then(done("이름을 바꿨습니다.", !!S.version)).catch(fail);
    } else if (act === "delete-project") {
      var typed = prompt("프로젝트와 안의 모든 모델이 삭제됩니다. 확인을 위해 프로젝트 이름을 그대로 입력하세요:\n" + proj.name);
      if (typed == null) return;
      post("/api/bim/projects/" + S.project.id + "/action/", { action: "delete", confirm: typed }).then(function () {
        dlg.close(); toast("프로젝트를 삭제했습니다."); S.project = null; S.version = null; resetModel(); return loadProjects();
      }).catch(fail);
    }
  });
  $("#bpProject").onchange = function () {
    S.project = S.projects.find(function (p) { return String(p.id) === this.value; }, this) || null;
    S.version = null; S.compare = null;
    renderVersions();
  };
  $("#bpVersion").onchange = function () {
    var v = (S.project ? S.project.versions : []).find(function (x) { return String(x.id) === this.value; }, this);
    if (v) { S.compare = null; openVersion(v); }
  };
  $("#bpExcelBtn").onclick = function () {
    if (!S.version) return;
    location.href = "/api/bim/versions/" + S.version.id + "/excel/" + (S.compare ? "?base=" + S.compare.baseId : "");
  };
  $("#bpColorMode").onchange = function () {
    S.colorMode = this.value;
    if (S.colorMode === "diff" && !S.compare) toast("「설계변경 비교」 탭에서 기준 모델을 골라 비교하면 색이 칠해집니다.");
    if (V.ready) V.paint();
  };
  $("#bpToolbar").addEventListener("click", function (e) {
    var b = e.target.closest("button");
    if (!b) return;
    var view = b.getAttribute("data-view"), act = b.getAttribute("data-act");
    if (view && V.ready) return V.view(view);
    if (act === "toggle-left") { openDrawer("#bpLeft"); return; }
    if (act === "toggle-right") { openDrawer("#bpRight"); return; }
    if (!V.ready || !S.result) return;
    var keys = Array.from(S.selected);
    if (act === "fit") V.fit();
    else if (act === "hide") hideKeys(keys);
    else if (act === "isolate") isolateKeys(keys);
    else if (act === "showall") showAll();
    else if (act === "clear") select([], false);
    else if (act === "rebar") toggleRebar();
    else if (act === "section") {
      var bar = $("#bpSectionBar");
      bar.hidden = !bar.hidden;
      b.classList.toggle("is-on", !bar.hidden);
      applySection();
    }
  });
  function openDrawer(sel) {
    var d = $(sel), open = !d.classList.contains("is-open");
    closeDrawers();
    if (open) { d.classList.add("is-open"); $("#bpScrim").hidden = false; }
  }
  function closeDrawers() {
    $("#bpLeft").classList.remove("is-open");
    $("#bpRight").classList.remove("is-open");
    $("#bpScrim").hidden = true;
  }
  $("#bpScrim").addEventListener("click", closeDrawers);
  $$("[data-drawer-close]").forEach(function (b) { b.addEventListener("click", closeDrawers); });
  var sec = { axis: "z", flip: false };
  function applySection() {
    if (!V.ready) return;
    if ($("#bpSectionBar").hidden) { V.setSection(null); return; }
    V.setSection(sec.axis, +$("#bpSecRange").value / 1000, sec.flip);
  }
  $("#bpSecAxis").addEventListener("click", function (e) {
    var b = e.target.closest("button"); if (!b) return;
    sec.axis = b.getAttribute("data-axis");
    $$("#bpSecAxis button").forEach(function (x) { x.classList.toggle("is-on", x === b); });
    $("#bpSecRange").disabled = sec.axis === "box";
    applySection();
  });
  $("#bpSecRange").addEventListener("input", applySection);
  $("#bpSecFlip").onclick = function () { sec.flip = !sec.flip; applySection(); };
  $("#bpSecOff").onclick = function () { $("#bpSectionBar").hidden = true; $('[data-act="section"]').classList.remove("is-on"); applySection(); };

  function tabs(attr, paneAttr) {
    document.addEventListener("click", function (e) {
      var b = e.target.closest("[" + attr + "]");
      if (!b) return;
      var name = b.getAttribute(attr);
      $$("[" + attr + "]").forEach(function (x) { x.classList.toggle("is-on", x === b); });
      $$("[" + paneAttr + "]").forEach(function (p) { p.hidden = p.getAttribute(paneAttr) !== name; });
      if (attr === "data-btab") $("#bpBottom").classList.remove("is-collapsed");
    });
  }
  tabs("data-ltab", "data-lpane");
  tabs("data-rtab", "data-rpane");
  tabs("data-btab", "data-bpane");
  $("#bpBottomToggle").onclick = function () {
    var b = $("#bpBottom");
    b.classList.toggle("is-collapsed");
    this.textContent = b.classList.contains("is-collapsed") ? "▴" : "▾";
  };
  (function grip() {
    var g = $("#bpGrip"), startY = 0, startH = 0;
    g.addEventListener("pointerdown", function (e) {
      g.setPointerCapture(e.pointerId); startY = e.clientY; startH = $("#bpBottom").getBoundingClientRect().height;
      $("#bpBottom").classList.remove("is-collapsed");
    });
    g.addEventListener("pointermove", function (e) {
      if (!g.hasPointerCapture(e.pointerId)) return;
      var h = Math.max(120, Math.min(window.innerHeight * 0.75, startH - (e.clientY - startY)));
      document.documentElement.style.setProperty("--bottom-h", h + "px");
    });
  })();
  document.addEventListener("keydown", function (e) {
    if (e.target.closest("input, select, textarea, dialog") || !S.result) return;
    var k = e.key.toLowerCase(), keys = Array.from(S.selected);
    if (k === "h") hideKeys(keys);
    else if (k === "i") isolateKeys(keys);
    else if (k === "a") showAll();
    else if (k === "f") V.fit(keys.length ? selItems() : null);
    else if (e.key === "Escape") select([], false);
  });

  if (AUTH) loadProjects();
})();
