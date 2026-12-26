// 실제 지형: 보고 있는 곳 둘레의 실제 고도 자료(위성 측량 SRTM·해저 지형 ETOPO 등을 모은 공개 타일)를 받아
// 한 장의 그림으로 이어 붙인다. 지구 셰이더(earth.js)는 이 그림으로 진짜 산줄기·골짜기·섬 많은 해안·바다 밑 지형을 그린다.
//   · 세 겹: 가운데는 촘촘한 그림(fine), 그 둘레는 성긴 그림(mid), 지평선까지는 더 성긴 그림(far). 그 밖은 지구 전체 그림(2K)
//   · 타일 한 장 = 256칸, 칸마다 R·G 에 높이(0.3m 단위 16비트), B 에 땅인지(번지게), A 에 자료가 있는지
//   · 이 그림으로 relief.js 가 산을 실제로 솟게 하고 비탈·그늘을 미리 셈한다
//   · 높이는 R·G 에 나눠 담겨 있지만 섞는 셈이 일차식이라, 그래픽 카드가 이웃 칸을 섞어도(선형 보간) 값이 맞다
import * as THREE from 'three';
import { serverUrl } from '../net.js';
import { PHONE } from '../device.js';

const TS = 256;
const D2R = Math.PI / 180;
const clamp = THREE.MathUtils.clamp;
export const mercY = lat => { const r = clamp(lat, -85.05, 85.05) * D2R; return 0.5 - Math.log(Math.tan(Math.PI / 4 + r / 2)) / (2 * Math.PI); };

// 높이 묶음: (높이 + 11,000m) × 3.2 를 16비트로 (0.3m 단위) — R 에 윗자리, G 에 아랫자리
const PK = 3.2, OFF = 11000;
const FLAT_R0 = 4600, FLAT_R1 = 10500;   // 마을 둘레(m): 안쪽은 고르게, 바깥으로 갈수록 실제 지형

class Level {
  constructor(N) {
    this.N = N; this.W = N * TS;
    this.tex = new THREE.DataTexture(new Uint8Array(this.W * this.W * 4), this.W, this.W, THREE.RGBAFormat, THREE.UnsignedByteType);
    const t = this.tex;
    t.minFilter = t.magFilter = THREE.LinearFilter; t.generateMipmaps = false;
    t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping; t.colorSpace = THREE.NoColorSpace; t.flipY = false; t.unpackAlignment = 4;
    t.needsUpdate = true;
    this.box = new THREE.Vector4(0, 0, 0, 0);   // (x0, y0, 너비, 높이) — 메르카토르 0~1
    this.shown = '';                            // 지금 보여 주는 칸 (z/x0/y0)
    this.want = null;
    this.amt = 0;                               // 새로 받은 산이 땅에서 스르르 솟아오르게 (0 → 1)
    this.ver = 0;                               // 그림이 바뀔 때마다 하나씩 (relief.js 가 보고 다시 셈한다)
  }
  /** 이 겹의 실제 높이(m)와 쓸 비율 (가장자리로 갈수록 0) */
  at(mx, my, out) {
    const b = this.box;
    out.w = 0; out.h = 0;
    if (!(b.z > 0) || !this.shown) return out;
    let u = mx - b.x; u -= Math.floor(u); u /= b.z;
    const v = (my - b.y) / b.w;
    if (u <= 0 || v <= 0 || u >= 1 || v >= 1) return out;
    const e = clamp(Math.min(u, 1 - u, v, 1 - v) / 0.06, 0, 1);
    out.w = e * e * (3 - 2 * e) * this.amt;
    const W = this.W, d = this.tex.image.data;
    const fx = clamp(u * W - 0.5, 0, W - 1.001), fy = clamp(v * W - 0.5, 0, W - 1.001), i = fx | 0, j = fy | 0, a = fx - i, c = fy - j;
    const g = o => d[o] * 256 + d[o + 1], o = (j * W + i) * 4;
    out.h = ((g(o) * (1 - a) + g(o + 4) * a) * (1 - c) + (g(o + W * 4) * (1 - a) + g(o + W * 4 + 4) * a) * c) / PK - OFF;
    return out;
  }
}

export class TerrainDetail {
  constructor() {
    const N = PHONE ? 4 : 5;
    this.fine = new Level(N);        // 화면 한 점에 한 칸쯤
    this.mid = new Level(N);         // 두 배 넓게
    this.far = new Level(N);         // 지평선까지 (비스듬히 볼 때 먼 산)
    this.levels = [this.fine, this.mid, this.far];
    this.cache = new Map();          // 'z/x/y' → Uint16Array(256×256, 묶은 높이) | 'fail'
    this.loading = new Map();        // 'z/x/y' → Promise
    this.queue = [];
    this.active = 0;
    this.maxCache = PHONE ? 120 : 260;
    this.off = false;                // 서버가 타일을 안 준다 (꺼 둠)
    this.failStreak = 0; this.pauseUntil = 0;
    this.stable = { key: '', since: 0 };
    this.towns = []; this.townKey = '';   // [{ mx, my, cl, elev, z }] 마을 자리는 땅을 고른다
    this.cv = document.createElement('canvas'); this.cv.width = this.cv.height = TS;
    this.cg = this.cv.getContext('2d', { willReadFrequently: true });
  }

  /** 마을 자리들 [{ id, lat, lon }] — 새 마을이 생기면 그 둘레 땅을 다시 고른다 */
  setTowns(list) {
    const key = list.map(s => s.id).join();
    if (key === this.townKey) return;
    const old = new Map(this.towns.map(t => [t.id, t]));
    this.townKey = key;
    this.towns = list.map(s => old.get(s.id) || { id: s.id, mx: (s.lon + 180) / 360, my: mercY(s.lat), cl: Math.cos(s.lat * D2R), elev: 0, z: -1 });
    for (const lv of this.levels) if (lv.shown && lv.want) this.compose(lv, lv.want);
  }

  /** 매 장면: 카메라가 보는 곳(위경도·고도·기울기·방위)에 맞춰 필요한 칸을 정하고 받는다 */
  update(cur, dt) {
    const alt = cur.alt;
    const lon = ((cur.lon + 540) % 360) - 180, lat = cur.lat;
    const on = !this.off && alt < 7000 && Math.abs(lat) < 84;
    this.idle = !on;
    for (const lv of this.levels) lv.amt = clamp(lv.amt + (on && lv.shown ? dt * 1.6 : -dt * 2.2), 0, 1);
    if (!on) return;
    // 칸의 가운데: 많이 눕혀 볼 때는 발밑(가까운 땅)이 화면을 크게 차지하므로 뒤로 조금 물린다
    const tilt = clamp(cur.tilt, 15, 90) * D2R;
    const fwd = alt * clamp(0.42 - Math.cos(tilt) * 0.62, -0.2, 0) + Math.min(alt / Math.tan(tilt) * 0.1, alt * 0.2);
    const hd = cur.heading || 0;
    const cLat = clamp(lat + Math.cos(hd) * fwd / 111.2, -84, 84);
    const cLon = lon + Math.sin(hd) * fwd / (111.2 * Math.max(0.1, Math.cos(lat * D2R)));
    // 그림 한 칸이 화면 한 점쯤 되는 배율
    const cl = Math.cos(cLat * D2R);
    const per = alt / (PHONE ? 720 : 860);
    const zf = Math.log2(40075 * cl / (TS * per));
    let z = this.fine.want?.z ?? -1;
    if (z < 0 || Math.abs(zf - z) > 0.75) z = Math.round(zf);
    z = clamp(z, 4, 12);
    const mx = (cLon + 180) / 360, my = mercY(cLat);
    const zm = z - 1, zg = z - 3;
    const W = [[this.mid, zm >= 3 ? this.pick(this.mid, zm, mx, my) : null], [this.fine, this.pick(this.fine, z, mx, my)], [this.far, zg >= 3 ? this.pick(this.far, zg, mx, my) : null]];
    for (const [lv, w] of W) if (!w && lv.shown) { lv.shown = ''; lv.want = null; lv.amt = 0; lv.box.set(0, 0, 0, 0); lv.ver++; }
    // 잠깐 멈춰 있을 때만 받는다 (빠르게 확대·이동하는 중에는 중간 배율 타일을 받지 않는다)
    this.idle = W.every(([lv, w]) => !w || lv.shown === w.key) && this.levels.every(lv => !lv.shown || lv.amt >= 1);   // 필요한 그림이 다 들어와 있다
    const key = W.map(([, w]) => w?.key || '').join('|');
    const now = performance.now();
    if (key !== this.stable.key) { this.stable = { key, since: now }; return; }
    if (now - this.stable.since < 220 || now < this.pauseUntil) return;
    for (const [lv, w] of W) {
      if (!w || lv.shown === w.key || lv.want?.key === w.key && lv.want.asked) continue;
      lv.want = w; w.asked = true;
      this.request(lv, w);
    }
  }

  /** 이 배율에서 (mx, my)를 가운데에 두는 N×N 칸. 지금 칸의 가운데 영역 안이면 그대로 둔다 */
  pick(lv, z, mx, my) {
    const n = 2 ** z, N = lv.N;   // (z ≥ 3 이라 언제나 n ≥ N)
    const fx = mx * n - N / 2, fy = my * n - N / 2, cur = lv.want;   // 보는 곳을 한가운데 두는 자리
    if (cur && cur.z === z) {
      let dx = fx - cur.x0; dx -= Math.round(dx / n) * n;
      if (Math.abs(dx) < 0.8 && Math.abs(clamp(fy, 0, n - N) - cur.y0) < 0.8) return cur;
    }
    const x0 = (Math.round(fx) % n + n) % n, y0 = clamp(Math.round(fy), 0, n - N);
    return { z, x0, y0, N, key: `${z}/${x0}/${y0}` };
  }

  request(lv, w) {
    const n = 2 ** w.z, keys = [];
    const mid = (w.N - 1) / 2;
    for (let j = 0; j < w.N; j++) for (let i = 0; i < w.N; i++) keys.push([Math.hypot(i - mid, j - mid), `${w.z}/${(w.x0 + i) % n}/${w.y0 + j}`]);
    keys.sort((a, b) => a[0] - b[0]);   // 가운데 칸부터
    Promise.all(keys.map(([, k]) => this.tile(k, lv === this.mid))).then(() => {
      if (lv.want !== w) return;          // 그 사이 다른 곳으로 옮겼다
      this.compose(lv, w);
    });
  }

  tile(k, urgent) {
    if (this.cache.has(k)) { const v = this.cache.get(k); this.cache.delete(k); this.cache.set(k, v); return Promise.resolve(v); }
    if (this.loading.has(k)) return this.loading.get(k);
    const p = new Promise(res => { (urgent ? this.queue.unshift.bind(this.queue) : this.queue.push.bind(this.queue))({ k, res }); this.pump(); });
    this.loading.set(k, p);
    p.then(() => this.loading.delete(k));
    return p;
  }

  pump() {
    while (this.active < (PHONE ? 4 : 6) && this.queue.length) {
      const { k, res } = this.queue.shift();
      this.active++;
      this.fetchTile(k).then(v => {
        if (v !== 'fail') this.cache.set(k, v);   // 못 받은 칸은 다음에 다시 받아 본다
        while (this.cache.size > this.maxCache) this.cache.delete(this.cache.keys().next().value);
        res(v);
      }).finally(() => { this.active--; this.pump(); });
    }
  }

  async fetchTile(k) {
    try {
      const r = await fetch(serverUrl(`/tiles/terrain/${k}.png`));
      if (r.status === 404) { this.off = true; return 'fail'; }
      if (!r.ok) throw new Error('tile ' + r.status);
      const blob = await r.blob();
      let img;
      try { img = await createImageBitmap(blob, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' }); }
      catch { img = await new Promise((ok, no) => { const im = new Image(); im.onload = () => ok(im); im.onerror = no; im.src = URL.createObjectURL(blob); }); }
      this.cg.clearRect(0, 0, TS, TS);
      this.cg.drawImage(img, 0, 0);
      img.close?.();
      const d = this.cg.getImageData(0, 0, TS, TS).data;
      // terrarium: R×256 + G + B/256 − 32768 (m) → 0.3m 단위 16비트
      const out = new Uint16Array(TS * TS);
      for (let i = 0, o = 0; i < d.length; i += 4, o++) out[o] = clamp(((d[i] * 256 + d[i + 1] + d[i + 2] / 256 - 32768) + OFF) * PK + 0.5, 0, 65535);
      this.failStreak = 0;
      return out;
    } catch {
      // 계속 실패하면 잠깐 쉬었다가 (서버가 바깥 자료를 못 받는 중)
      if (++this.failStreak > 8) { this.pauseUntil = performance.now() + 30_000; this.failStreak = 0; }
      return 'fail';
    }
  }

  /** 받은 타일들을 한 장으로 잇고, 마을 둘레를 고르고, 땅인 곳(높이 > 0)을 번지게 칠한다 */
  compose(lv, w) {
    const W = lv.W, n = 2 ** w.z, N = w.N;
    const H = this.H?.length === W * W ? this.H.fill(OFF * PK) : (this.H = new Uint16Array(W * W).fill(OFF * PK));
    const sea0 = OFF * PK;
    let any = false, sea = false;
    const has = new Uint8Array(N * N);
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const t = this.cache.get(`${w.z}/${(w.x0 + i) % n}/${w.y0 + j}`);
      if (!t || t === 'fail') continue;
      any = true; has[j * N + i] = 1;
      for (let y = 0; y < TS; y++) H.set(t.subarray(y * TS, y * TS + TS), (j * TS + y) * W + i * TS);
      if (!sea) for (let k = 0; k < t.length; k += 3) if (t[k] <= sea0) { sea = true; break; }
    }
    if (!any) return;
    this.flatten(H, W, w, has);
    const px = new Uint8Array(W * W * 4);
    for (let k = 0, o = 0; k < H.length; k++, o += 4) { const v = H[k]; px[o] = v >> 8; px[o + 1] = v & 255; px[o + 2] = 255; }
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) if (has[j * N + i]) for (let y = 0; y < TS; y++) { let o = ((j * TS + y) * W + i * TS) * 4 + 3; for (let x = 0; x < TS; x++, o += 4) px[o] = 255; }
    if (sea) {
      // 땅 표시를 번지게 (바다=0m 와 낮은 땅이 점점이 섞인 해안이 매끈한 선이 되게).
      // 아주 가까운 배율(z10~)은 해안의 점무늬가 심해 5×5 로 — 외딴 점 하나는 반도 안 되어 바다가 된다
      const r = w.z >= 10 ? 2 : 1, D = 2 * r + 1, k = 255 / (D * D);
      const tmp = new Uint8Array(W * W);
      for (let y = 0; y < W; y++) {
        const row = y * W;
        let sum = 0;
        for (let d = -r; d <= r; d++) sum += H[row + clamp(d, 0, W - 1)] > sea0 ? 1 : 0;
        for (let x = 0; x < W; x++) {
          tmp[row + x] = sum;
          sum += (H[row + Math.min(W - 1, x + r + 1)] > sea0 ? 1 : 0) - (H[row + Math.max(0, x - r)] > sea0 ? 1 : 0);
        }
      }
      const col = new Uint16Array(W);
      for (let d = -r; d <= r; d++) { const b = clamp(d, 0, W - 1) * W; for (let x = 0; x < W; x++) col[x] += tmp[b + x]; }
      for (let y = 0; y < W; y++) {
        const add = Math.min(W - 1, y + r + 1) * W, sub = Math.max(0, y - r) * W;
        for (let x = 0, o = y * W * 4 + 2; x < W; x++, o += 4) { px[o] = col[x] * k + 0.5 | 0; col[x] += tmp[add + x] - tmp[sub + x]; }
      }
    }
    // 전혀 다른 곳으로 날아왔으면 산이 다시 솟아오른다
    const b = lv.box, nx = w.x0 / n, ny = w.y0 / n, nw = N / n;
    let dx = Math.abs(nx + nw / 2 - b.x - b.z / 2); dx = Math.min(dx, 1 - dx);
    if (!lv.shown || dx > (nw + b.z) / 2 * 0.8 || Math.abs(ny + nw / 2 - b.y - b.w / 2) > (nw + b.w) / 2 * 0.8) lv.amt = 0;
    lv.tex.image.data = px;
    lv.tex.needsUpdate = true;
    b.set(nx, ny, nw, nw);
    lv.shown = w.key; lv.z = w.z; lv.ver++;
  }

  /** 마을 둘레는 고른 땅으로: 마을은 저마다의 땅(townland.js)을 깔고 앉으므로, 실제 산비탈이 뚫고 나오지 않게 한다 */
  flatten(H, W, w, has) {
    const n = 2 ** w.z, sea0 = OFF * PK;
    for (const t of this.towns) {
      let x = t.mx - w.x0 / n; x -= Math.floor(x);
      const cx = x * n * TS, cy = (t.my - w.y0 / n) * n * TS, m = 40075016 * t.cl / (n * TS);
      const R1 = FLAT_R1 / m, R0 = FLAT_R0 / m;
      if (R1 < 1.2 || cx < -R1 || cy < -R1 || cx > W + R1 || cy > W + R1) continue;
      // 이 마을의 땅 높이: 둘레 2.5km 땅의 평균 (자세한 그림에서 한 번 정하면 그대로 쓴다)
      if (t.z < 9 && w.z > t.z) {
        const r = Math.max(1, 2500 / m); let s = 0, c = 0;
        for (let j = Math.max(0, cy - r | 0); j <= Math.min(W - 1, cy + r); j++) for (let i = Math.max(0, cx - r | 0); i <= Math.min(W - 1, cx + r); i++) { const v = H[j * W + i]; if (v > sea0) { s += v; c++; } }
        if (c) {
          t.elev = s / c; t.z = w.z;
          // 뭍 깊숙한 마을: 둘레에 0m 인 점(강바닥·저지대)이 조금뿐이면 그것도 같이 메운다 — 남겨 두면 고른 들판에 깊은 구덩이가 파인다
          let wet = 0, all = 0; const q = Math.max(1, R1 / 60 | 0);
          for (let j = Math.max(0, cy - R1 | 0); j <= Math.min(W - 1, cy + R1); j += q) for (let i = Math.max(0, cx - R1 | 0); i <= Math.min(W - 1, cx + R1); i += q) if (Math.hypot(i - cx, j - cy) < R1 && has[(j / TS | 0) * w.N + (i / TS | 0)]) { all++; if (H[j * W + i] <= sea0) wet++; }
          t.fill = wet < all * 0.1;
        }
      }
      if (t.z < 0) continue;
      const el = Math.max(t.elev, sea0 + 4 * PK);
      for (let j = Math.max(0, cy - R1 | 0); j <= Math.min(W - 1, cy + R1); j++) for (let i = Math.max(0, cx - R1 | 0); i <= Math.min(W - 1, cx + R1); i++) {
        const d = Math.hypot(i - cx, j - cy), k = j * W + i;
        if (d > R1 || H[k] <= sea0 && !t.fill) continue;
        const a = clamp((R1 - d) / (R1 - R0), 0, 1), f = a * a * (3 - 2 * a);
        if (H[k] <= sea0 && f < 0.03) continue;
        const h0 = Math.max(H[k], sea0); H[k] = h0 + (el - h0) * f + 0.5;
      }
    }
  }
}
