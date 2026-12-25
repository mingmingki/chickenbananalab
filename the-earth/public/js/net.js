// 서버와의 통신: REST + 웹소켓 (자동 재연결), 로그인 토큰

// 앱(Capacitor)으로 감싸면 화면 파일은 휴대폰 안에 있고 서버는 따로 있다.
// <meta name="earth-server" content="https://..."> (scripts/build-app.mjs 가 넣어 줌) 로 서버 주소를 알려 준다. 웹에서는 비워 둔다.
export const SERVER = (document.querySelector('meta[name=earth-server]')?.content || '').replace(/\/$/, '');
export const serverUrl = path => SERVER + path;
/** 휴대폰 앱 안에서 실행 중인가 (Capacitor) */
export const NATIVE = !!window.Capacitor?.isNativePlatform?.();

const AUTH = 'theEarth.auth.v1';
export const auth = {
  get() { try { return JSON.parse(localStorage.getItem(AUTH) || 'null'); } catch { return null; } },
  set(v) { try { v ? localStorage.setItem(AUTH, JSON.stringify(v)) : localStorage.removeItem(AUTH); } catch { /* */ } },
};

export async function api(path, body, method) {
  const headers = {};
  const a = auth.get();
  if (a?.token) headers.Authorization = 'Bearer ' + a.token;
  if (body) headers['Content-Type'] = 'application/json';
  const res = await fetch(SERVER + path, { method: method || (body ? 'POST' : 'GET'), headers, body: body ? JSON.stringify(body) : undefined });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && a?.token && !path.startsWith('/api/auth/login')) auth.set(null); // 만료된 로그인
  if (!res.ok) throw new Error(data.error || `요청 실패 (${res.status})`);
  return data;
}

// 서버는 모두에게 같은 소식을 한 번만 압축해 보낸다 (gzip). 옛 브라우저(아이폰 16.3 이하 등)는 웹소켓이 스스로 푸는 방식으로 받는다
const CAN_UNZIP = typeof DecompressionStream === 'function';
const unzip = async buf => new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'))).text();

export class Live {
  constructor(serverId, handlers, playerToken = null) {
    this.serverId = serverId;
    this.playerToken = playerToken;
    this.h = handlers;
    this.closed = false;
    this.watchId = null;
    this.retry = 0;
    this.lastMsg = Date.now();
    this.connect();
    // 휴대폰이 잠들었다 깨면 연결이 죽어 있기 쉽다 → 바로 다시 잇는다
    this.onVis = () => {
      if (this.ws?.readyState === 1) this.ws.send(JSON.stringify({ t: 'vis', v: !document.hidden }));
      if (document.hidden || this.closed) return;
      if (this.ws.readyState !== 1 || Date.now() - this.lastMsg > 4000) { this.retry = 0; try { this.ws.close(); } catch { /* */ } }
    };
    document.addEventListener('visibilitychange', this.onVis);
  }
  connect() {
    const base = SERVER ? SERVER.replace(/^http/, 'ws') : `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}`;
    const z = CAN_UNZIP && !this.noZip;
    const ws = this.ws = new WebSocket(`${base}/ws?server=${encodeURIComponent(this.serverId)}${z ? '&z=1' : ''}`);
    ws.binaryType = 'arraybuffer';
    let line = Promise.resolve();   // 압축을 푸는 동안 뒤에 온 것이 앞지르지 않게 줄을 세운다
    ws.onopen = () => {
      this.retry = 0;
      if (this.playerToken) ws.send(JSON.stringify({ t: 'hello', token: this.playerToken }));
      ws.send(JSON.stringify({ t: 'vis', v: !document.hidden }));
      if (this.watchId) this.watch(this.watchId);
      if (this.viewSids) this.view(this.viewSids);
      this.h.open?.();
    };
    ws.onmessage = ev => {
      this.lastMsg = Date.now();
      const text = typeof ev.data === 'string' ? ev.data : unzip(ev.data).catch(e => {
        // 못 풀면 다음부터 웹소켓이 스스로 푸는 방식으로 받는다
        console.error('압축을 풀지 못했습니다', e); this.noZip = true; try { ws.close(); } catch { /* */ }
      });
      line = line.then(async () => {
        const t = await text;
        if (!t || this.ws !== ws || this.closed) return;
        const m = JSON.parse(t);
        this.h[m.t]?.(m);
      }).catch(e => console.error(e));
    };
    ws.onclose = () => {
      if (this.closed) return;
      this.h.down?.();
      setTimeout(() => this.connect(), Math.min(8000, 800 * 2 ** this.retry++));
    };
  }
  hello(token) { this.playerToken = token; if (this.ws.readyState === 1) this.ws.send(JSON.stringify({ t: 'hello', token })); }
  watch(id) {
    this.watchId = id;
    if (this.ws.readyState === 1) this.ws.send(JSON.stringify({ t: 'watch', id }));
  }
  /** 화면이 들여다보는 마을들 — 서버는 그 마을 사람들의 위치만 보낸다 */
  view(sids) {
    this.viewSids = sids;
    if (this.ws.readyState === 1) this.ws.send(JSON.stringify({ t: 'view', sids }));
  }
  close() { this.closed = true; document.removeEventListener('visibilitychange', this.onVis); this.ws.close(); }
}

// 저장된 게임 (이어하기)
const KEY = 'theEarth.sessions.v1';
export function loadSessions() {
  try { return JSON.parse(localStorage.getItem(KEY) || '[]'); } catch { return []; }
}
export function saveSession(s) {
  try {
    const list = loadSessions().filter(x => !(x.serverId === s.serverId && x.token === s.token));
    list.unshift({ ...s, at: Date.now() });
    localStorage.setItem(KEY, JSON.stringify(list.slice(0, 12)));
  } catch { /* 저장 불가 환경 */ }
}
export function forgetSession(serverId, token) {
  try { localStorage.setItem(KEY, JSON.stringify(loadSessions().filter(x => !(x.serverId === serverId && x.token === token)))); } catch { /* */ }
}

// 주소 옮기기: 손님으로 하던 게임은 그 주소의 브라우저에만 저장되므로, 새 주소로 갈 때 링크에 실어 보낸다.
// '#' 뒤는 서버로 전송되지 않는다. 받은 쪽은 정해진 칸만 읽고, 이미 있는 게임은 건드리지 않는다.
const FIELDS = ['serverId', 'token', 'playerName', 'country', 'countryName'];
export function moveLink(home) {
  const list = loadSessions().map(s => Object.fromEntries(FIELDS.filter(k => s[k] != null).map(k => [k, s[k]])));
  if (!list.length) return home + '/';
  const b = btoa(String.fromCharCode(...new TextEncoder().encode(JSON.stringify(list)))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  return `${home}/#move=${b}`;
}
/** 옛 주소에서 넘어왔으면 게임을 받아 둔다 → 받은 개수 */
export function takeMoved() {
  const m = location.hash.match(/^#move=([\w-]{1,20000})$/);
  if (!m) return 0;
  history.replaceState(null, '', location.pathname + location.search);
  try {
    const list = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(m[1].replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0))));
    const have = new Set(loadSessions().map(s => s.token));
    let n = 0;
    for (const x of (Array.isArray(list) ? list.slice(0, 12) : []).reverse()) {
      if (typeof x?.serverId !== 'string' || typeof x.token !== 'string' || have.has(x.token)) continue;
      saveSession(Object.fromEntries(FIELDS.filter(k => typeof x[k] === 'string' && x[k].length <= 200).map(k => [k, x[k]])));
      n++;
    }
    return n;
  } catch { return 0; }
}
