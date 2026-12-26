// 3D 세계: 렌더러, 우주, 지구, 도시, 카메라, 선택, 인트로 연출
import * as THREE from 'three';
import { EarthVectors, decodeLine } from './vectors.js';
import { R, D2R, vecToLL, llToVec, arcAt } from './geo.js';
import { buildEarthTextures, makeEarth, paintLights, countryIndexAt, loadEarthData } from './earth.js';
import { geoLabels } from './geolabels.js';
import { dateOf } from '../state.js';
import { makeSpace, glowTexture } from './space.js';
import { CameraRig } from './camera.js';
import { Cities } from './cities.js';
import { landShared } from './townland.js';
import { Labels } from './labels.js';
import { Weather } from './weather.js';
import { TerrainDetail } from './terrain.js';
import { Relief } from './relief.js';
import { makeGroundTextures } from './groundtex.js';
import { WildWood } from './wildwood.js';
import { makeSurfaceTextures } from './surface.js';
import { PHONE, TOUCH } from '../device.js';

// 마을의 빛: 해(sun)와 하늘에서 오는 채움빛(day·night). 그늘진 쪽도 색이 보이고, 밤에도 달빛에 마을이 보이게
export const LIT = { sun: 3.5, day: 1.25, night: 2.9 };
const NOON = new THREE.Color(0xffffff), DUSK = new THREE.Color(0xffa765);
const ROSY = new THREE.Color(0xffb9a6), SKY_DAY = new THREE.Color(0xd6e6ff), SKY_NIGHT = new THREE.Color(0x6f8fe0), GND_DAY = new THREE.Color(0x8a7a62), GND_NIGHT = new THREE.Color(0x2a3350);

export class World3D {
  constructor(container, meta, countries, borders = null) {
    this.meta = meta;
    this.countries = countries;
    const renderer = this.renderer = new THREE.WebGLRenderer({ antialias: true, logarithmicDepthBuffer: true, powerPreference: 'high-performance' });
    // 그림의 촘촘함: 2배로 시작해, 넉넉한 기기에선 더 또렷하게 · 버거운 기기에선 성기게 (tuneQuality)
    renderer.setPixelRatio(Math.min(2, devicePixelRatio));
    renderer.setSize(container.clientWidth, container.clientHeight);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    container.appendChild(renderer.domElement);
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x03060d);
    this.camera = new THREE.PerspectiveCamera(45, container.clientWidth / container.clientHeight, 0.001, 3e10);

    // 우주(별·행성·태양·달)는 보여 주지 않는다. 낮과 밤을 만드는 햇빛만 쓴다
    this.space = makeSpace();
    this.scene.add(this.space.equatorial, this.space.ambient);
    for (const o of [this.space.sunMesh, this.space.sunGlow, this.space.sunFar, this.space.moon, this.space.planets.earthOrbit]) if (o) o.visible = false;
    for (const p of this.space.planets) { p.mesh.visible = false; if (p.orbit) p.orbit.visible = false; }
    this.earthRoot = new THREE.Group();
    this.scene.add(this.earthRoot);
    this.tex = buildEarthTextures(countries);
    this.earth = makeEarth(this.tex);
    // 땅과 바다는 셰이더가 직접 그린다. 어디가 숲·사막·얼음인지, 바다가 얼마나 깊은지 담은 자료만 받는다
    this.ready = loadEarthData().then(d => { if (d) { this.earth.setData(d); this.relief.setAux(d.aux.image); this.wild.setVeg?.(d.terrain.image); } });
    this.earthRoot.add(this.earth.group);
    // 땅의 결 (바위 주름·숲 지붕·얼룩): 마을 땅도 같이 쓴다
    const gt = this.groundTex = makeGroundTextures(renderer);
    const st = makeSurfaceTextures(renderer, gt.nse); gt.grass = st.grass; gt.soil = st.soil;
    { const U = this.earth.uniforms; U.mtnT.value = gt.mtn; U.cnpT.value = gt.cnp; U.nseT.value = gt.nse; U.grsT.value = gt.grass; }
    // 실제 지형: 보고 있는 곳 둘레의 실제 고도 타일을 받아 산줄기·골짜기·섬·바다 밑까지 그린다
    this.detail = new TerrainDetail();
    // 가까이선 매끈한 공 대신, 실제 높이만큼 솟은 그물을 깐다
    this.relief = new Relief(renderer, this.detail, this.earth.uniforms);
    if (this.relief.ok) {
      this.landMats = [this.earth.patchMaterial()];            // [높은 곳용, 코앞용(푸른 고장), 코앞용(메마른 고장)]
      this.land = new THREE.Mesh(this.relief.geo, this.landMats[0]);
      this.land.frustumCulled = false; this.land.visible = false; this.land.name = 'land';
      this.earth.group.add(this.land);
    }
    this.wild = new WildWood(renderer, this.relief, this.earth, this.earth.group);     // 마을 밖 산과 들의 진짜 나무
    // 국경선·나라 테두리는 선으로 (확대해도 또렷하게)
    this.vec = new EarthVectors(this.earth.group, countries, borders, renderer, this.earth.uniforms);
    // 강과 호수 (Natural Earth): 강은 선으로, 호수는 땅 모양 그림에 칠한다
    fetch('/geo/hydro.json').then(r => r.ok ? r.json() : null).then(h => {
      if (!h) return;
      this.tex.setLakes(h.lakes.map(l => ({ name: l[1], rings: l.slice(2).map(ring => decodeLine(ring, 0, h.q)) })));
      this.tex.paintOverlay(this.selectedCountry ?? -1, this.myCountry ?? -1);
      this.vec.setRivers(h);
      this.tex.setRiverBanks(h.rivers.map(r => ({ rank: r[0], pts: decodeLine(r, 1, h.q) })));
    }).catch(() => {});
    this.cities = new Cities(this.earthRoot, meta, this.earth.mesh);
    this.cities.relief = this.relief; this.cities.detail = this.detail; this.cities.groundTex = gt; this.cities.surfTex = st; this.cities.earthU = this.earth.uniforms; this.cities.renderer = renderer;
    this.weather = new Weather(this.scene);
    this.rig = new CameraRig(this.camera, renderer.domElement);
    this.rig.pickLL = (x, y) => this.earthHit({ clientX: x, clientY: y });
    this.labels = new Labels(document.getElementById('labels'), sid => this.onTownClick?.(sid));
    this.ray = new THREE.Raycaster();
    this.mode = 'idle';
    this.state = null;
    this.clockOverride = null;
    this.hoverCountry = -1;
    this.lastLightsKey = '';
    this.clock = new THREE.Clock();
    this.time = 0;

    addEventListener('resize', () => {
      this.camera.aspect = container.clientWidth / container.clientHeight;
      this.camera.updateProjectionMatrix();
      renderer.setSize(container.clientWidth, container.clientHeight);
      this.vec.resize();
    });
    const el = renderer.domElement;
    el.addEventListener('pointermove', e => this.onMove(e));
    el.addEventListener('pointerup', e => { if (!this.rig.dragged && e.button === 0) this.onClick(e); });
    el.addEventListener('dblclick', e => this.onDblClick(e));
    this.rig.onDoubleTap = e => this.onDblClick(e);
    this.loop = this.loop.bind(this);
    requestAnimationFrame(this.loop);
  }

  setState(state) { this.state = state; }

  earthHit(e) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const ndc = new THREE.Vector2((e.clientX - rect.left) / rect.width * 2 - 1, -(e.clientY - rect.top) / rect.height * 2 + 1);
    this.ray.setFromCamera(ndc, this.camera);
    // 지구는 공이므로 삼각형 13만 개를 뒤지지 않고 공과 직선의 만남을 바로 계산한다 (휴대폰에서 끌 때 가볍게)
    const o = this.ray.ray.origin.clone().sub(this.earthRoot.position), d = this.ray.ray.direction;
    // 산이 솟아 있으면 그 높이의 공과 다시 만나 보기를 몇 번 되풀이한다 (손가락 밑의 땅을 정확히)
    const b = o.dot(d), oo = o.lengthSq(), p = new THREE.Vector3();
    let r = R + (this.relief?.K > 0 ? this.landH || 0 : 0), ll = null;
    for (let i = 0; i < (this.relief?.K > 0 ? 7 : 1); i++) {
      const disc = b * b - oo + r * r;
      if (disc < 0) { if (ll) return ll; if (r > R) { r = R; continue; } return null; }
      const t = -b - Math.sqrt(disc);
      if (t < 0) return ll;
      ll = vecToLL(p.copy(o).addScaledVector(d, t));
      if (!(this.relief?.K > 0)) return ll;
      const nr = R + this.relief.liftAt(ll.lat, ll.lon, t);
      if (Math.abs(nr - r) < 1e-4) return ll;
      r += (nr - r) * 0.7;
    }
    return ll;
  }

  /** 카메라가 보는 점을 솟은 땅 위에 두고, 카메라가 산속에 파묻히지 않게 들어 올린다 */
  keepAboveLand(dt) {
    const rl = this.relief, c = this.rig.cur, lon = ((c.lon + 540) % 360) - 180;
    if (!(rl.K > 0)) { this.landH = 0; if (this.rig.tgt.h && !this.rig.follow && c.alt > 8) this.rig.tgt.h = 0; return; }
    this.landH = rl.softLift(c.lat, lon, c.alt * 0.12, c.alt);
    if (this.mode !== 'observe' && !this.rig.follow) this.rig.tgt.h = this.landH;
    const ll = vecToLL(this.camera.position), need = rl.liftAt(ll.lat, ll.lon, 100) + Math.min(1.2, c.alt * 0.12), have = this.camera.position.length() - R;
    if (have < need && (c.alt > 3 || !this.inTown)) { this.camera.position.setLength(R + need); this.camera.lookAt(this.rig.focus); }
  }

  /** 새 소식이 온 마을을 다시 짓는다: 보러 가는 곳과 가까운 곳부터, 한 장면에 조금씩.
      먼 마을은 다가갈 때 짓는다 (처음에 온 세계 마을을 다 지으면 휴대폰이 오래 멈춘다) */
  buildTowns(st) {
    const wait = st.dirty.buildings, C = this.cities, q = [];
    this.building = false;
    if (!wait.size) return;
    const to = this.rig.tgt.alt < 60 ? llToVec(this.rig.tgt.lat, this.rig.tgt.lon, R) : null;
    for (const sid of wait) {
      const t = C.towns.get(sid);
      if (!t) { wait.delete(sid); continue; }
      const d = Math.min(t.center.distanceTo(this.camera.position), to ? t.center.distanceTo(to) * 6 : Infinity);
      if (d < 260) q.push([d, sid]);
    }
    this.building = q.length > 0;
    q.sort((a, b) => a[0] - b[0]);
    const t0 = performance.now();
    for (const [, sid] of q) { C.rebuild(st, sid); wait.delete(sid); if (performance.now() - t0 > 10) break; }
  }

  onMove(e) {
    if (this.mode === 'observe' && e.pointerType === 'mouse' && !e.buttons) {
      const c = this.labels.hitAnn(e.clientX, e.clientY, 2) ? 'pointer' : '';
      if (this.renderer.domElement.style.cursor !== c) this.renderer.domElement.style.cursor = c;
    }
    if (this.mode !== 'pick-country') return;
    const ll = this.earthHit(e);
    const idx = ll ? countryIndexAt(this.tex, ll.lat, ll.lon) : -1;
    this.hoverCountry = idx;
    this.earth.uniforms.hoverId.value = idx >= 0 && idx !== this.selectedCountry ? idx + 1 : -1;
    this.onCountryHover?.(idx, e.clientX, e.clientY);
  }

  onClick(e) {
    if (this.mode === 'pick-country') {
      const ll = this.earthHit(e);
      const idx = ll ? countryIndexAt(this.tex, ll.lat, ll.lon) : -1;
      if (idx >= 0) this.onCountryPick?.(idx);
      return;
    }
    if (this.mode !== 'observe') return;
    // 보물찾기·나랏일 지도에서는 지구 위의 자리를 고른다 (ui/joy.js, ui/realm.js)
    if (this.onHuntPick) { const ll = this.earthHit(e); if (ll) this.onHuntPick(ll, e); return; }
    // 이름표를 누르면 멀리서도 그 앤에게 날아가 따라간다
    const tag = this.labels.hitAnn(e.clientX, e.clientY, e.pointerType === 'mouse' ? 2 : 8);
    if (tag) return (this.onAnnTag || this.onAnnPick)?.(tag);
    const rect = this.renderer.domElement.getBoundingClientRect();
    const x = e.clientX - rect.left, y = e.clientY - rect.top;
    const ndc = new THREE.Vector2(x / rect.width * 2 - 1, -y / rect.height * 2 + 1);
    this.ray.setFromCamera(ndc, this.camera);
    const hit = this.cities.pick(this.ray);
    if (hit?.annId) return this.onAnnPick?.(hit.annId);
    const near = this.cities.nearestAnnOnScreen(this.state, this.camera, x, y, rect.width, rect.height);
    if (near) return this.onAnnPick?.(near);
    // 짐승을 누르면 (화면에서 가까운 것) — 건물보다 먼저
    const an = this.cities.pickAnimal(this.camera, x, y, rect.width, rect.height, e.pointerType === 'mouse' ? 14 : 24);
    if (an) return this.onNaturePick?.(an, e.clientX, e.clientY);
    if (hit?.bid) return this.onBuildingPick?.(hit.bid, e.clientX, e.clientY);
    // 나무 · 강 · 바다
    const nat = this.cities.pickNature(this.ray);
    if (nat) return this.onNaturePick?.(nat, e.clientX, e.clientY);
    this.onEmptyClick?.();
  }

  onDblClick(e) {
    if (this.mode !== 'observe' && this.mode !== 'pick-country') return;
    const ll = this.earthHit(e);
    if (ll) this.rig.flyTo({ lat: ll.lat, lon: ll.lon, alt: this.rig.alt * 0.35 });
  }

  /** 나라 강조: 내 나라(파랑), 선택(노랑) */
  setMyCountry(code) {
    this.myCountry = this.countries.findIndex(c => c.code === code);
    this.tex.paintOverlay(this.selectedCountry ?? -1, this.myCountry);
    this.vec.setMine(this.myCountry);
  }
  setSelectedCountry(idx) {
    if (idx === this.selectedCountry) return;
    this.selectedCountry = idx;
    this.earth.uniforms.hoverId.value = -1;
    this.tex.paintOverlay(idx ?? -1, this.myCountry ?? -1);
    this.vec.setSelected(idx ?? -1);
  }

  flyToCountry(c, alt = 3200) {
    this.rig.flyTo({ lat: c.centroid[1], lon: c.centroid[0], alt, heading: 0 });
  }

  // ── 인트로: 어둠 속에서 지구가 천천히 떠오른다 (우주 장면은 없다) ──
  playIntro(onLanded) {
    this.mode = 'intro';
    this.rig.enabled = false;
    this.clockOverride = 172 * 1440 + 395; // 북반구 여름 아침 무렵의 빛
    this.rig.jump({ lat: 22, lon: 118, alt: 30000, tilt: 90, heading: 0 });
    this.rig.flyTo({ lat: 22, lon: 128, alt: 21000, tilt: 90, heading: 0 });
    this.lift = this.liftTarget = 0.13;
    const el = this.renderer.domElement;
    el.style.transition = 'none'; el.style.opacity = '0';
    requestAnimationFrame(() => { el.style.transition = 'opacity 1.4s ease'; el.style.opacity = '1'; });
    const t0 = performance.now();
    this.introSkip = () => { this.introT = 99; };
    this.introStep = () => {
      const t = this.introT ?? (performance.now() - t0) / 1000;
      if (t < 1.2) return;
      el.style.opacity = '1';
      this.introStep = null;
      this.mode = 'menu';
      onLanded?.();
    };
  }

  /** 로켓 발사 연출: 정착지에서 하늘로 솟아 우주로 */
  launchRocket(sid) {
    const t = this.cities.towns.get(sid);
    if (!t) return;
    const g = new THREE.Group();
    const body = new THREE.Mesh(new THREE.CylinderGeometry(0.5, 0.5, 4, 12).translate(0, 2, 0), new THREE.MeshStandardMaterial({ color: 0xf2f4f7 }));
    const nose = new THREE.Mesh(new THREE.ConeGeometry(0.5, 1.4, 12).translate(0, 4.7, 0), new THREE.MeshStandardMaterial({ color: 0xd33b3b }));
    const fire = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture('rgba(255,250,220,1)', 'rgba(255,140,40,0.6)'), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
    fire.position.y = -1; fire.scale.set(3, 6, 1);
    const far = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture('rgba(255,240,200,1)', 'rgba(255,150,60,0.5)', 64), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, sizeAttenuation: false }));
    far.scale.set(0.02, 0.02, 1);
    g.add(body, nose, fire, far);
    g.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), t.up);
    this.earthRoot.add(g);
    const start = performance.now();
    (this.rockets ||= []).push({ g, t, start, fire });
  }
  updateRockets() {
    if (!this.rockets?.length) return;
    const now = performance.now();
    this.rockets = this.rockets.filter(r => {
      const s = (now - r.start) / 1000;
      const h = 0.02 * s * s * s + 0.01 * s; // km, 점점 빨라진다
      const scale = Math.max(0.03, Math.min(40, h * 0.004 + 0.012));
      r.g.position.copy(r.t.up).multiplyScalar(r.t.base + h);
      r.g.scale.setScalar(scale);
      r.fire.scale.set(3 + Math.random(), 6 + Math.random() * 3, 1);
      if (s > 40) { this.earthRoot.remove(r.g); return false; }
      return true;
    });
  }

  /** 메뉴 배경: 천천히 도는 지구 (제목 위로 살짝 띄운다) */
  menuSpin(on) { this.spin = on; this.setLift(on ? 0.13 : 0); }

  /** 화면 속 지구를 위로 띄우기 (0~1, 화면 높이 비율) */
  setLift(v) { this.liftTarget = v; }
  applyLift(dt) {
    this.lift = (this.lift ?? 0) + ((this.liftTarget ?? 0) - (this.lift ?? 0)) * Math.min(1, dt * 3);
    const el = this.renderer.domElement, w = el.clientWidth, h = el.clientHeight;
    if (Math.abs(this.lift) < 0.001) { if (this.camera.view) this.camera.clearViewOffset(); return; }
    this.camera.setViewOffset(w, h, 0, this.lift * h, w, h);
  }

  /** 지구 위에 활 모양의 길을 그린다 [{ a: [위도, 경도], b, color }] (나랏일의 원정 길). null 이면 지운다 */
  setPaths(list) { this.paths = list?.length ? list : null; this._pathAlt = 0; if (!this.paths) this.clearPaths(); }
  clearPaths() { if (!this.pathG) return; for (const m of this.pathG.children) { m.geometry.dispose(); m.material.dispose(); } this.scene.remove(this.pathG); this.pathG = null; }
  drawPaths() {
    const alt = Math.max(300, this.rig.alt);
    // 멀어지거나 가까워지면 굵기를 다시 맞춘다 (화면에서 늘 비슷한 굵기로 보이게)
    if (this._pathAlt && alt / this._pathAlt < 1.35 && this._pathAlt / alt < 1.35) return;
    this._pathAlt = alt; this.clearPaths();
    this.pathG = new THREE.Group();
    for (const p of this.paths) {
      const curve = new THREE.CatmullRomCurve3(Array.from({ length: 33 }, (_, i) => arcAt(p.a, p.b, i / 32)));
      this.pathG.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 48, alt / 520, 5), new THREE.MeshBasicMaterial({ color: p.color, transparent: true, opacity: 0.85 })));
    }
    this.scene.add(this.pathG);
  }

  /** 움직이는 동안의 장면 간격을 보고 그림의 촘촘함을 한 단계씩 고른다 (휴대폰 3배 화면에선 2.5배까지) */
  tuneQuality(ms) {
    const q = this.q ||= { n: 0, sum: 0, bad: 0, good: 0, until: 0 }, pr = this.renderer.getPixelRatio(), now = performance.now();
    const steps = (PHONE ? [1, 1.25, 1.5, 2, 2.5] : [1, 1.25, 1.5, 2]).filter(x => x <= devicePixelRatio), i = steps.findLastIndex(x => x <= pr + 0.01);
    const reset = () => { q.n = q.sum = 0; };
    // 다른 창에 갔다 왔거나 마을을 짓고 지형을 받는 중에 버벅이는 건 화면 탓이 아니다
    // (버리지 않고 건너뛰기만 한다: 지형을 조금씩 이어 받는 동안에도 잰 것이 쌓이게)
    const still = PHONE && !this.rig.busy(), rest = q.rest; q.rest = still;
    if (ms > 250 || document.hidden || !this.detail.idle || this.building || now < 5000 || still || rest) return;
    q.n++; q.sum += ms;
    if (q.sum < 1200 || q.n < 12) return;
    const avg = q.sum / q.n; reset();
    const set = x => { this.renderer.setPixelRatio(x); this.vec.resize(); q.bad = q.good = 0; };
    // 낮췄는데도 그대로면 기기가 장면 수를 묶어 둔 것이다 (절전 모드의 초당 30장) → 되돌리고 그만 낮춘다
    if (q.from) { const { pr: p, avg: a } = q.from; q.from = null; if (avg > a * 0.9) { q.flat = true; return set(p); } }
    // 올렸더니 덜 부드러워졌으면 도로 내리고, 한동안 다시 올리지 않는다
    if (q.up) { const p = q.up; q.up = 0; if (avg > 20) { q.until = now + 600000; return set(p); } }
    q.bad = avg > 25 && !q.flat ? q.bad + 1 : 0; q.good = avg < 18.2 ? q.good + 1 : 0;
    if (q.bad >= 2 && i > 0) { q.until = now + 120000; q.from = { pr, avg }; set(steps[avg > 45 ? Math.max(0, i - 2) : i - 1]); }
    else if (q.good >= 3 && i < steps.length - 1 && now > q.until) { q.up = pr; set(steps[i + 1]); }
  }

  loop(ts = 0) {
    requestAnimationFrame(this.loop);
    // 휴대폰: 만지거나 움직이는 동안은 초당 60장으로 부드럽게, 가만히 있을 땐 30장 (배터리·발열)
    if (PHONE && !this.rig.busy() && ts - (this.lastTs || 0) < 30) return;
    this.tuneQuality(ts - (this.lastTs || ts));
    this.lastTs = ts;
    const dt = Math.min(0.1, this.clock.getDelta());
    this.time += dt;
    const st = this.state;
    if (this.clockOverride != null && this.mode !== 'observe') this.clockOverride += dt * (this.spin ? 3 : 0.5);
    const minutes = (this.mode === 'observe' && st?.world ? st.now() : (this.clockOverride ?? 0)) + (this.sunShift || 0);
    this.applyLift(dt);
    if (this.introStep) this.introStep();
    else {
      if (this.spin && !this.rig.pointers.size) this.rig.tgt.lon += dt * 4;
      this.rig.update(dt);
    }
    this.space.update(minutes, this.camera, this.time);
    this.detail.update(this.rig.cur, dt);
    const alt = this.rig.alt;
    this.keepAboveLand(dt);
    // 보물찾기 중엔 보고 있는 쪽을 늘 낮으로 (밤에는 땅이 안 보여 찾기 어렵다)
    // 보물찾기와 땅 고르기에선 보고 있는 쪽이 늘 낮이다
    if (this.onHuntPick || this.mode === 'pick-country') this.earth.uniforms.sunDir.value.copy(this.camera.position).normalize();
    else this.earth.uniforms.sunDir.value.copy(this.space.sunDir);
    // 솟은 땅 그물 (해 방향이 정해진 뒤에 — 산 그림자를 그린다)
    this.camera.updateMatrixWorld();
    const rl = this.relief.update(this.rig.cur, this.camera, this.earth.uniforms.sunDir.value, dt);
    if (this.land) {
      this.land.visible = rl.on;
      // 낮게 내려오면 코앞의 땅까지 그리는 셰이더로 바꾼다 (뒤에서 미리 준비해 두고, 준비가 끝난 뒤에 — 화면이 멈칫하지 않게)
      const c = this.rig.cur, low = rl.on && alt < 600 ? (this.wild.dry(c.lat, ((c.lon + 540) % 360) - 180) ? 2 : 1) : 0, M = this.landMats;
      if (low && !M[low]) {
        const m = M[low] = this.earth.patchMaterial(true, low === 2), tmp = new THREE.Scene(), q = new THREE.Mesh(this.relief.geo, m), ok = () => { m.userData.ready = true; };
        q.frustumCulled = false; tmp.add(q); this.renderer.compileAsync(tmp, this.camera, this.scene).then(ok, ok);
      }
      this.land.material = low && M[low].userData.ready && alt < (this.land.material === M[0] ? 10 : 11.5) ? M[low] : M[0];
    }
    this.earth.mesh.visible = rl.globe;
    this.earth.mesh.scale.setScalar(rl.on ? 0.9985 : 1);
    // 도시 불빛 텍스처는 우주에서 볼 때만 (가까이서는 실제 건물 창문 불빛)
    this.earth.uniforms.lightsFade.value = this.onHuntPick ? 0 : THREE.MathUtils.clamp((alt - 40) / 400, 0, 1);
    this.earth.cloudU.time.value = this.time + minutes * 0.02;
    this.earth.cloudU.opacity.value = THREE.MathUtils.clamp((alt - 250) / 2500, 0, 0.85);
    const U = this.earth.uniforms;
    if (this.earth.imageryOn && U.imagery.value < 1) U.imagery.value = Math.min(1, U.imagery.value + dt * 1.2);
    // 계절: 1월 = 북반구 한겨울(1), 7월 = 한여름(0). 게임 속 날짜(관찰 중) 또는 오늘 날짜(메뉴)
    const doy = this.mode === 'observe' && st?.world ? dateOf(minutes).doy : Math.floor((Date.now() - Date.UTC(new Date().getUTCFullYear(), 0, 1)) / 864e5);
    U.season.value = 0.5 + 0.5 * Math.cos((doy - 15) / 365 * Math.PI * 2);
    U.doyF.value = doy / 365; landShared.doyF.value = U.doyF.value; landShared.season.value = U.season.value;
    U.time.value = this.time;
    U.camAlt.value = alt;
    U.camUp.value.copy(this.camera.position).sub(this.earthRoot.position).normalize();
    // 구름은 게임 속 20일에 지구를 한 바퀴 (그림자도 같이)
    U.cloudShift.value = ((minutes / (1440 * 20)) + this.time * 0.0004) % 1;
    U.cloudAmt.value = this.earth.cloudU.opacity.value;
    // 국경선: 나라를 고를 때는 또렷하게, 마을 가까이 내려가면 사라진다
    // (국경 그림은 4K라 1,500km 아래로 내려가면 계단처럼 보인다 → 그 전에 사라지게)
    // (예전엔 국경을 그림으로 그려 가까이서 계단처럼 깨졌다 → 이제 선으로 그린다: vectors.js)
    U.borderAlpha.value = 0;
    this.vec.update(alt, this.mode, this.camera);
    let labels = [];
    if (st?.world && (this.mode === 'observe' || this.mode === 'pick-country')) {
      if (st.dirty.settlements || st.dirty.all) {
        this.cities.syncTowns(st);
        const key = [...st.settlements.values()].map(s => `${s.id}:${s.level}:${s.pop}`).join(',');
        if (key !== this.lastLightsKey) { paintLights(this.earth, [...st.settlements.values()]); this.lastLightsKey = key; }
        st.dirty.settlements = false;
      }
      if (st.dirty.all) { for (const sid of st.settlements.keys()) st.dirty.buildings.add(sid); st.dirty.all = false; }
      this.buildTowns(st);
      // 초점 지점의 밤 정도 (창문 불빛)
      const fp = this.rig.focus || this.camera.position;
      const nd = fp.clone().normalize().dot(this.space.sunDir);
      this.space.ambient.position.copy(fp).normalize(); // 채움빛의 '하늘' = 보고 있는 곳의 위쪽
      this.cities.night = THREE.MathUtils.clamp((0.05 - nd) / 0.25, 0, 1);
      // 밤에는 달빛 정도의 푸른 빛
      this.space.ambient.intensity = THREE.MathUtils.lerp(LIT.day, LIT.night, this.cities.night);
      this.space.ambient.color.copy(SKY_DAY).lerp(SKY_NIGHT, this.cities.night);
      this.space.ambient.groundColor.copy(GND_DAY).lerp(GND_NIGHT, this.cities.night);
      labels = this.cities.update(st, this.camera, this.rig, this.time);
      const br = this.cities.stream; this.earth.setTown(br?.t, br ? THREE.MathUtils.clamp((55 - br.dist) / 20, 0, 1) : 0);
      // 마을 가까이에서는 카메라 초점을 실제 땅 높이에 맞춘다 (지구 구면은 마을 땅보다 높을 수 있다)
      const nt = this.cities.nearest?.t;
      if (!this.rig.follow) {
        let h = this.landH; this.inTown = false;             // 마을 밖 들과 산에선 솟은 땅의 높이
        if (nt && alt < 4 && this.rig.focus) {
          this._inv = (this._inv || new THREE.Matrix4()).copy(nt.g.matrixWorld).invert();
          const lp = this.rig.focus.clone().setLength(R).applyMatrix4(this._inv);
          if (Math.hypot(lp.x, lp.z) < 4000) { h = nt.base - R + Math.max(0, nt.hF(lp.x, lp.z)) / 1000; this.inTown = true; }
        }
        this.rig.tgt.h = h;
      }
      // 언덕배기에 카메라가 파묻히지 않게 (땅속에서 보면 화면이 하얗게 빈다)
      if (nt && alt < 1 && this.rig.focus) {
        const cp = (this._cp ||= new THREE.Vector3()).copy(this.camera.position).applyMatrix4((this._inv ||= new THREE.Matrix4()).copy(nt.g.matrixWorld).invert()), low = Math.hypot(cp.x, cp.z) < 4000 ? nt.hF(cp.x, cp.z) + 1.5 - cp.y : 0;
        if (low > 0) { this.camera.position.addScaledVector(nt.up, low / 1000); this.camera.lookAt(this.rig.focus); this.camera.updateMatrixWorld(); }
      }
      // 날씨: 가장 가까운 마을의 하늘
      const wx = this.weather.update(dt, this.camera, this.cities.nearest?.t || null, alt, this.cities.night);
      // 해가 지평선 아래로 지면 햇빛도 꺼진다 (안 그러면 아래를 향한 면 — 나무 아랫면·벽 — 이 밤에도 밝다)
      this.space.light.intensity = LIT.sun * (1 - wx.dim) * (1 - this.cities.night) + wx.flash * 6;
      // 해가 낮게 걸리면 햇빛이 노을빛으로 물든다 (멀리서 지구를 볼 땐 흰빛 그대로)
      const low = 1 - THREE.MathUtils.smoothstep(nd, 0.02, 0.42);
      this.space.light.color.copy(NOON).lerp(DUSK, alt < 60 ? low * (1 - wx.dim) : 0);
      // 흐린 날엔 채움빛이 대신 밝아진다 (그림자도 옅어진다)
      this.space.ambient.intensity *= 1 + wx.dim * 0.45;
      // 해 질 녘엔 그늘에도 하늘의 분홍빛이 스민다
      const rosy = alt < 60 ? Math.exp(-(((nd - 0.02) / 0.15) ** 2)) * (1 - wx.dim) : 0;
      this.space.ambient.color.lerp(ROSY, rosy * 0.5); this.space.ambient.intensity *= 1 + rosy * 0.12;
      this.cities.sunDir = this.space.sunDir; this.cities.sunK = 1 - wx.dim * 0.85;
      this.space.ambient.intensity *= 1 - wx.dim * 0.5;
      this.space.ambient.intensity += wx.flash * 1.5;
      this.sense = { alt, night: this.cities.night, s: this.cities.nearest?.t?.s || null, flash: wx.flash, mode: this.mode };
    } else {
      this.weather.update(dt, this.camera, null, alt, 0);
      this.space.light.intensity = 3.2; this.space.light.color.copy(NOON);
      this.sense = { alt, night: 0, s: null, flash: 0, mode: this.mode };
    }
    // 카메라가 자리를 잡은 뒤에 (화면에 드는 나무만 그린다)
    if (alt < 6 && rl.on) { this.camera.updateMatrixWorld(); this.wild.update(this.camera, alt, this.cities.nearest?.dist < 14 ? this.cities.nearest.t : null, dt); } else this.wild.hide();
    this.updateRockets();
    if (this.mode === 'observe' || this.mode === 'pick-country') labels.push(...geoLabels(alt));
    if (this.paths) this.drawPaths();
    if (this.extraLabels) labels.push(...this.extraLabels);
    this.labels.update(labels, this.camera, this.renderer.domElement.clientWidth, this.renderer.domElement.clientHeight);
    this.renderer.render(this.scene, this.camera);
  }
}
