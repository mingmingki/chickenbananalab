// 앤의 입체 초상: 작은 캔버스에 앤 한 사람만 크게 그린다 (앤 만들기, 꾸미기). 다 쓰면 close() 로 그림판을 돌려준다.
import * as THREE from 'three';
import { People, dress } from '../scene/people.js';

export class Portrait {
  constructor(canvas) {
    this.cv = canvas; this.t = 0; this.waveAt = 0.5; this.turn = 0; this.on = true;
    this.r = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
    this.r.setPixelRatio(Math.min(2, devicePixelRatio)); this.r.toneMapping = THREE.ACESFilmicToneMapping;
    this.scene = new THREE.Scene(); this.cam = new THREE.PerspectiveCamera(24, 1, 0.1, 30);
    this.scene.add(new THREE.HemisphereLight(0xe4eeff, 0x9a8a70, 1.7));
    const sun = new THREE.DirectionalLight(0xfff2de, 3.1); sun.position.set(2, 3.2, 4); this.scene.add(sun);
    this.p = new People(this.scene); this.p.ensure(4);
    this.m = new THREE.Matrix4(); this.q = new THREE.Quaternion(); this.v = new THREE.Vector3(); this.k = new THREE.Vector3();
    canvas.style.touchAction = 'pan-y';
    canvas.onpointerdown = e => { this.px = e.clientX; this.t0 = this.turn; canvas.setPointerCapture(e.pointerId); };
    canvas.onpointermove = e => { if (this.px != null) this.turn = this.t0 + (e.clientX - this.px) * 0.015; };
    canvas.onpointerup = e => { if (Math.abs(e.clientX - this.px) < 6) this.wave(); this.px = null; };
    canvas.onpointercancel = () => { this.px = null; };
    this.last = performance.now();
    const loop = () => { if (!this.on) return; requestAnimationFrame(loop); this.draw(); };
    requestAnimationFrame(loop);
  }
  /** a: { g, hs, c, skin, hair, age, era } */
  set(a) { this.a = a; this.s = dress(a.id || 77, { g: a.g, lk: { skin: a.skin, hair: a.hair, hs: a.hs, c: a.c } }, a.age, a.era || 0, '봄', false, false, false); }
  wave() { this.waveAt = this.t; }
  draw() {
    const now = performance.now(), dt = Math.min(0.1, (now - this.last) / 1000), w = this.cv.clientWidth, h = this.cv.clientHeight;
    if (!this.s || !w || now - this.last < 15) return;
    this.last = now; this.t += dt;
    if (this.w !== w || this.h !== h) { this.w = w; this.h = h; this.r.setSize(w, h, false); this.cam.aspect = w / h; this.cam.updateProjectionMatrix(); }
    if (this.px == null) this.turn *= 1 - Math.min(1, dt * 1.5);
    const baby = this.a.age < 1.3, k = this.t - this.waveAt, wave = baby ? 0 : Math.min(1, Math.max(0, k / 0.3)) * Math.min(1, Math.max(0, (2 - k) / 0.4));
    // 어른은 허리 위를 크게, 아기는 앉은 모습 전체를
    const y = baby ? 0.46 : 1.17, d = baby ? 3.2 : 3.05;
    this.cam.position.set(0, y + 0.1, d); this.cam.lookAt(0, y, 0);
    this.m.compose(this.v.set(0, 0, 0), this.q.setFromAxisAngle(this.cam.up, -0.12 + this.turn), this.k.setScalar(1));
    this.p.begin(); this.p.add(this.m, this.s, { t: this.t, id: 0.4, age: this.a.age, wave, joy: k < 2 && k > 0, look: baby ? null : -this.turn * 0.5 }); this.p.end();
    this.r.render(this.scene, this.cam);
  }
  close() { this.on = false; this.p.dispose(); this.r.dispose(); this.r.forceContextLoss?.(); }
}

// ── 얼굴 사진: 작은 그림판 하나를 모두가 돌려 쓴다 ──
let shot = null;
/** 2D 그림판 g 위에 앤의 얼굴을 찍어 넣는다. 못 하면 false */
export function headshot(g, a, look, age, era, size) {
  if (shot === false) return false;
  try {
    if (!shot) {
      const cv = document.createElement('canvas'), r = new THREE.WebGLRenderer({ canvas: cv, antialias: true, alpha: true, preserveDrawingBuffer: true }), scene = new THREE.Scene();
      r.setPixelRatio(1); r.toneMapping = THREE.ACESFilmicToneMapping;
      scene.add(new THREE.HemisphereLight(0xe8f0ff, 0xb09a80, 2.2)); const sun = new THREE.DirectionalLight(0xfff2de, 2.9); sun.position.set(1.6, 2.4, 4); scene.add(sun);
      shot = { cv, r, scene, cam: new THREE.PerspectiveCamera(20, 1, 0.1, 20), p: new People(scene), m: new THREE.Matrix4().makeRotationY(-0.16) };
      shot.p.ensure(4);
      cv.addEventListener('webglcontextlost', () => { shot = false; });
    }
    const S = shot, px = Math.max(128, size), s = dress(a.id || 1, { g: a.g, lk: look, jk: a.jk }, age, era, '봄', false, false, false), baby = age < 1.3;
    if (S.px !== px) { S.px = px; S.r.setSize(px, px, false); }
    // 아이는 키가 작고 머리가 크다
    const y = baby ? 0.62 : 1.475 - 0.82 * (1 - (s.legK || 1)) + (age < 13 ? 0.05 : 0), d = baby ? 1.75 : age < 13 ? 1.72 : 1.5;
    S.cam.position.set(0, y + 0.04, d); S.cam.lookAt(0, y, 0);
    S.p.begin(); S.p.add(S.m, s, { t: 1.1, id: 0, age, look: 0.08 }); S.p.end();
    S.r.render(S.scene, S.cam);
    g.drawImage(S.cv, 0, 0, size, size);
    return true;
  } catch (e) { console.warn(e); shot = false; return false; }
}
