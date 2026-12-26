// The Earth 게임 서버: 여러 개의 월드(서버)를 동시에 돌리고, 웹소켓으로 관찰자에게 실시간 전송한다.
// 저장은 SQLite(server/db.js), 계정·로그인, 관리자 API, 신고, 푸시 알림, 보안 헤더와 접속 제한까지.
import http from 'node:http';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { timingSafeEqual } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { gzipSync } from 'node:zlib';
import express from 'express';
import compression from 'compression';
import { WebSocketServer } from 'ws';
import { loadGeo, getCountry } from './geo.js';
import { World, MAX_ANNS_PER_PLAYER } from './sim/world.js';
import { loadWorlds, saveWorld, deleteWorld } from './store.js';
import * as db from './db.js';
import { terrainTiles } from './tiles.js';
import { badName } from './lib/names-filter.js';
import { packedStatic, packedText } from './lib/packed.js';
import { securityHeaders, inlineScriptHashes, limiter, clientIp } from './lib/security.js';
import { initPush, pushPublicKey, queuePush, flushPush, sendPush } from './push.js';
import * as google from './lib/google.js';
import { verifyIdToken, nativeEnabled } from './lib/idtoken.js';
import { recap, ACHIEVEMENTS } from './sim/achieve.js';
import { whisper, whisperOut } from './sim/whisper.js';
import { challengesOut, rerollChallenge, fameBoard, upcomingOut } from './sim/challenge.js';
import { firstDayOut } from './sim/firstday.js';
import { betsOut, pickBet } from './sim/bets.js';
import { realmOut, realmBrief, march, fortify, setDefense, diplomacy, choosePolicy, chooseEvent } from './sim/realm.js';
import { joyOut, openGift, huntOut, huntDig, fishStart, fishEnd, fishOut, dexSee, dexOut, shopOut, shopBuy } from './sim/joy.js';
import { livesOut, pickLegacy } from './sim/lifecard.js';
import { resolveAsk, ASK_MODES, DILEMMA_COUNT } from './sim/dilemma.js';
import { ERA_MONEY, perUnit, INS_RATE, WON, eraF } from './sim/budget.js';
import { listedSalary } from './sim/economy.js';
import { ACTS } from './sim/mind.js';
import { ERAS, BUILDINGS, INDUSTRIES, PUBLIC, JOBS, SETTLEMENT_LEVELS, EDU_NAMES, DEPTS, ROAD_GRADES } from './sim/data.js';
import { TRAIT_NAMES, ABILITY_NAMES, usualLook, styleOf } from './sim/ann.js';
import { randomName, givenOf } from './sim/names.js';
import { fixJosa } from './sim/util.js';

const ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const PUBLIC_DIR = join(ROOT, 'public');
const PORT = +process.env.PORT || 3000;
const DEFAULT_SCALE = 24; // 현실 1시간 = 게임 하루 (현실 하루 = 게임 24일, 현실 15일 = 게임 1년)
const RUN_SCALE = process.env.TIME_SCALE ? +process.env.TIME_SCALE : null; // 개발용 가속
const ADMIN_KEY = process.env.ADMIN_KEY || '';
const OPEN_SERVERS = process.env.OPEN_SERVERS === '1'; // 개발용: 누구나 서버를 열 수 있게
const SAVE_EVERY_MS = 60_000;
const STARTED = Date.now();
const VERSION = readVersion();

// 지금 돌고 있는 게임 버전 — 자동 업데이트(deploy/gcp-setup.sh 의 earth-update)가 version.json 을 남긴다.
// 개발할 때는 git 의 HEAD 를 읽는다. 버전이 바뀌면 열려 있던 화면이 새로고침을 권한다.
function readVersion() {
  try { const v = JSON.parse(readFileSync(join(ROOT, 'version.json'), 'utf8')); if (v.commit) return v; } catch { /* */ }
  for (const g of [join(ROOT, '.git'), join(dirname(ROOT), '.git')]) {
    try {
      const head = readFileSync(join(g, 'HEAD'), 'utf8').trim();
      if (!head.startsWith('ref: ')) return { commit: head.slice(0, 7) };
      const ref = head.slice(5);
      let hash = '';
      try { hash = readFileSync(join(g, ref), 'utf8').trim(); } catch { hash = readFileSync(join(g, 'packed-refs'), 'utf8').split('\n').find(l => l.endsWith(' ' + ref))?.split(' ')[0] || ''; }
      if (hash) return { commit: hash.slice(0, 7) };
    } catch { /* */ }
  }
  return { commit: 'dev' };
}

const geo = loadGeo();
const worlds = loadWorlds();
if (!worlds.size) {
  const w = new World({ id: 's1', name: '제1서버 · 여명', timeScale: DEFAULT_SCALE, clock: 0 });
  w.seedWorld();
  worlds.set(w.id, w);
  saveWorld(w);
  console.log('새 월드를 만들었습니다:', w.name);
}
for (const w of worlds.values()) {
  if (w.timeScale === 10) w.timeScale = DEFAULT_SCALE; // 예전 기본값(10배)으로 만든 서버도 새 기준으로
  if (RUN_SCALE) w.runScale = RUN_SCALE;
}
initPush();
db.cleanupSessions();

const app = express();
// 호스팅(Fly·Render 등) 앞단 프록시가 붙여 주는 X-Forwarded-For 를 믿을지
const TRUST = process.env.TRUST_PROXY ?? (process.env.FLY_APP_NAME || process.env.RENDER || process.env.RAILWAY_ENVIRONMENT ? '1' : '0');
app.set('trust proxy', /^\d+$/.test(TRUST) ? +TRUST : TRUST);
app.disable('x-powered-by');
app.use(securityHeaders({ scriptHashes: inlineScriptHashes([join(PUBLIC_DIR, 'index.html'), join(PUBLIC_DIR, 'admin.html')]) }));
app.use(compression());
app.use(express.json({ limit: '64kb' }));
// 휴대폰 앱(Capacitor)의 화면은 capacitor://localhost 같은 다른 출처에서 서버를 부른다
const CORS = String(process.env.CORS_ORIGINS || 'capacitor://localhost,https://localhost,http://localhost,ionic://localhost').split(',').map(o => o.trim()).filter(Boolean);
app.use('/api/', (req, res, next) => {
  const o = req.get('origin');
  if (o && CORS.includes(o)) {
    res.set({ 'Access-Control-Allow-Origin': o, Vary: 'Origin', 'Access-Control-Allow-Headers': 'Content-Type, Authorization, X-Admin-Key', 'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS', 'Access-Control-Max-Age': '600' });
    if (req.method === 'OPTIONS') return res.sendStatus(204);
  }
  next();
});
app.use('/api/', limiter(600, 60_000)); // IP당 분당 600회
// 약관·개인정보 처리방침: 운영자 정보는 환경 변수로 채운다
const OP = { name: process.env.OPERATOR_NAME, email: process.env.OPERATOR_EMAIL, date: process.env.LEGAL_DATE, host: process.env.HOST_NAME, region: process.env.HOST_REGION };
const legalCache = {};
for (const page of ['privacy', 'terms']) {
  app.get(['/' + page, `/${page}.html`], (req, res) => {
    legalCache[page] = legalCache[page] || readFileSync(join(PUBLIC_DIR, page + '.html'), 'utf8').replace(/<span data-op="(\w+)">([^<]*)<\/span>/g, (m, k, def) => (OP[k] ? escHtml(OP[k]) : m));
    res.type('html').send(legalCache[page]);
  });
}
app.use(packedStatic(PUBLIC_DIR));   // js·css·json 은 한 번 압축해 두고 준다. 그림·글꼴은 아래에서
app.use(express.static(PUBLIC_DIR, { extensions: ['html'], setHeaders: (res, p) => { if (p.endsWith('sw.js')) res.set('Cache-Control', 'no-cache'); } }));
app.use('/vendor/three', packedStatic(join(ROOT, 'node_modules', 'three'), { cache: 'public, max-age=604800' }));
app.use('/vendor/three', express.static(join(ROOT, 'node_modules', 'three'), { maxAge: '7d' }));
// 실제 지형 높이 타일 (받아서 보관해 두고 나눠 준다)
terrainTiles(app, db.DATA_DIR);

function escHtml(v) { return String(v).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }
const getWorld = (req, res) => {
  const w = worlds.get(req.params.id);
  if (!w) res.status(404).json({ error: '서버를 찾을 수 없습니다' });
  return w;
};

// ── 로그인 ──
const tokenOf = req => { const h = req.get('authorization') || ''; return h.startsWith('Bearer ') ? h.slice(7).trim() : ''; };
const authOf = req => db.sessionAccount(tokenOf(req));
const keyOk = k => { if (!ADMIN_KEY || !k) return false; const a = Buffer.from(String(k)), b = Buffer.from(ADMIN_KEY); return a.length === b.length && timingSafeEqual(a, b); };
function needAuth(req, res, next) {
  const a = authOf(req);
  if (!a) return res.status(401).json({ error: '로그인이 필요합니다' });
  if (a.banned) return res.status(403).json({ error: '이용이 정지된 계정입니다' });
  req.acc = a; next();
}
function needAdmin(req, res, next) {
  const a = authOf(req);
  if (!(a?.admin && !a.banned) && !keyOk(req.get('x-admin-key'))) return res.status(403).json({ error: '관리자만 쓸 수 있습니다' });
  req.acc = a; next();
}
const accOut = a => a && { id: a.id, username: a.username, admin: !!a.admin, created: a.created, prefs: JSON.parse(a.prefs || '{}'), google: !!a.google_sub, apple: !!a.apple_sub, hasPassword: !!a.pass };
const USERNAME = /^[가-힣a-zA-Z0-9_]{2,16}$/;
/** 아이디 검사: 문제가 있으면 이유 */
function usernameProblem(u) {
  if (!USERNAME.test(u)) return '아이디는 한글·영문·숫자·_ 2~16자로 정해 주세요';
  const bad = badName(u); if (bad) return `아이디: ${bad}`;
  if (db.accountByName(u)) return '이미 있는 아이디입니다';
  return null;
}
function loginOk(acc) {
  if (!acc.admin && db.isAdminName(acc.username)) { db.setAdmin(acc.id, true); acc.admin = 1; }
  return { token: db.newSession(acc.id), account: accOut(acc) };
}

// 휴대폰 통신사는 여러 사람이 IP 하나를 함께 쓰므로 IP 제한은 넉넉하게, 비밀번호 대입은 아이디별로 막는다
const signupLimit = limiter(30, 3600_000), loginLimit = limiter(60, 600_000);
const loginFails = new Map(); // 아이디 → { n, until }
const failKey = u => String(u || '').trim().toLowerCase();
function loginLocked(u) { const f = loginFails.get(failKey(u)); return f && f.n >= 10 && f.until > Date.now(); }
function loginFailed(u) { const k = failKey(u), f = loginFails.get(k); const now = Date.now(); if (!f || f.until < now) loginFails.set(k, { n: 1, until: now + 15 * 60_000 }); else f.n++; }
setInterval(() => { const now = Date.now(); for (const [k, f] of loginFails) if (f.until < now) loginFails.delete(k); }, 600_000).unref();
app.post('/api/auth/signup', signupLimit, (req, res) => {
  const { username, password, agree } = req.body || {};
  const u = String(username || '').trim();
  const prob = usernameProblem(u); if (prob) return res.status(prob.startsWith('이미') ? 409 : 400).json({ error: prob });
  if (typeof password !== 'string' || password.length < 8 || password.length > 72) return res.status(400).json({ error: '비밀번호는 8~72자로 정해 주세요' });
  if (!agree) return res.status(400).json({ error: '이용약관과 개인정보 처리방침에 동의해 주세요 (만 14세 이상)' });
  const acc = db.createAccount(u, password);
  res.json({ token: db.newSession(acc.id), account: accOut(acc) });
});
app.post('/api/auth/login', loginLimit, (req, res) => {
  const { username, password } = req.body || {};
  if (loginLocked(username)) return res.status(429).json({ error: '비밀번호를 여러 번 틀려 15분 동안 이 아이디로 로그인할 수 없습니다' });
  const acc = db.accountByName(String(username || '').trim());
  if (!acc || typeof password !== 'string' || !db.verifyPassword(acc, password)) { loginFailed(username); return res.status(401).json({ error: '아이디 또는 비밀번호가 맞지 않습니다' }); }
  loginFails.delete(failKey(username));
  if (acc.banned) return res.status(403).json({ error: '이용이 정지된 계정입니다' });
  res.json(loginOk(acc));
});
app.post('/api/auth/logout', (req, res) => { const t = tokenOf(req); if (t) db.endSession(t); res.json({ ok: true }); });
app.post('/api/auth/password', needAuth, loginLimit, (req, res) => {
  const { old, password } = req.body || {};
  // 구글로만 가입한 계정은 비밀번호를 처음 만드는 것이라 지금 비밀번호가 없다
  if (req.acc.pass && !db.verifyPassword(req.acc, String(old || ''))) return res.status(401).json({ error: '지금 비밀번호가 맞지 않습니다' });
  if (typeof password !== 'string' || password.length < 8 || password.length > 72) return res.status(400).json({ error: '비밀번호는 8~72자로 정해 주세요' });
  db.changePassword(req.acc.id, password);
  res.json({ ok: true });
});
/** 회원 탈퇴: 계정·세션·푸시 구독을 지우고, 게임 속 플레이어 이름은 '탈퇴한 플레이어'로 바꾼다 (앤들은 계속 살아간다) */
app.post('/api/auth/delete', needAuth, loginLimit, (req, res) => {
  if (req.acc.pass ? !db.verifyPassword(req.acc, String(req.body?.password || '')) : req.body?.confirm !== req.acc.username) {
    return res.status(401).json({ error: req.acc.pass ? '비밀번호가 맞지 않습니다' : '확인용으로 아이디를 정확히 입력해 주세요' });
  }
  for (const g of db.gamesOf(req.acc.id)) {
    const w = worlds.get(g.server), p = w?.players[g.player];
    if (p) { p.name = '탈퇴한 플레이어'; p.token = 'deleted-' + p.token; }
  }
  db.deleteAccount(req.acc.id);
  res.json({ ok: true });
});
// ── 구글 로그인 (lib/google.js) ──
const PUBLIC_URL = (process.env.PUBLIC_URL || '').replace(/\/$/, '');
const redirectUri = req => `${PUBLIC_URL || `${req.protocol}://${req.get('host')}`}/api/auth/google/callback`;
const cookieOf = (req, name) => { for (const c of String(req.headers.cookie || '').split(';')) { const i = c.indexOf('='); if (c.slice(0, i).trim() === name) return decodeURIComponent(c.slice(i + 1).trim()); } return null; };
const googleLimit = limiter(60, 600_000), googlePollLimit = limiter(600, 600_000); // 기다리는 동안 2.5초마다 확인한다
const userErr = m => Object.assign(new Error(m), { user: true }); // 사용자에게 그대로 보여 줘도 되는 오류
/** 시작: 앱이 요청 번호를 받는다. 이 브라우저에 확인용 쿠키를 심는다 */
app.post('/api/auth/google/begin', googleLimit, (req, res) => {
  if (!google.googleEnabled()) return res.status(503).json({ error: '구글 로그인이 아직 설정되지 않았습니다 (운영자: GOOGLE_CLIENT_ID·GOOGLE_CLIENT_SECRET)' });
  let link = null;
  if (req.body?.link) {
    const acc = authOf(req);
    if (!acc) return res.status(401).json({ error: '로그인이 필요합니다' });
    if (acc.google_sub) return res.status(400).json({ error: '이미 구글 계정이 연결되어 있습니다' });
    link = acc.id;
  }
  try {
    const b = google.begin({ link });
    res.cookie('g_bind', b.bind, { httpOnly: true, sameSite: 'lax', secure: req.secure, maxAge: 15 * 60_000, path: '/api/auth/google' });
    res.json({ id: b.id, url: `/api/auth/google/start?s=${encodeURIComponent(b.state)}` });
  } catch (e) { res.status(503).json({ error: e.message }); }
});
app.get('/api/auth/google/start', googleLimit, (req, res) => {
  if (!google.googleEnabled() || !google.byStateLookup(req.query.s)) return res.redirect('/google-done.html?err=' + encodeURIComponent('로그인 요청이 만료되었습니다. 다시 시도해 주세요.'));
  res.redirect(google.authUrl(String(req.query.s), redirectUri(req)));
});
app.get('/api/auth/google/callback', googleLimit, async (req, res) => {
  const hit = google.byStateLookup(req.query.state);
  if (!hit) return res.redirect('/google-done.html?err=' + encodeURIComponent('로그인 요청이 만료되었거나 잘못되었습니다. 다시 시도해 주세요.'));
  if (req.query.error || !req.query.code) { google.fail(hit.id, '구글 로그인을 취소했습니다'); return res.redirect('/google-done.html?err=' + encodeURIComponent('구글 로그인을 취소했습니다.')); }
  try {
    const sub = await google.exchange(String(req.query.code), redirectUri(req));
    let result;
    if (hit.p.link) {
      const other = db.accountByGoogle(sub);
      if (other && other.id !== hit.p.link) throw userErr('이 구글 계정은 이미 다른 계정에 연결되어 있습니다');
      db.setGoogle(hit.p.link, sub);
      result = { linked: true };
    } else {
      const acc = db.accountByGoogle(sub);
      if (acc?.banned) throw userErr('이용이 정지된 계정입니다');
      result = acc ? { accountId: acc.id } : { signup: google.signupTicket(sub) };
    }
    const bound = google.bindMatches(hit.p, cookieOf(req, 'g_bind'));
    const p = google.settle(hit.id, bound, result);
    res.clearCookie('g_bind', { path: '/api/auth/google' });
    res.redirect(bound ? '/google-done.html?ok=1' : `/google-done.html?code=${p.code}`);
  } catch (e) {
    google.fail(hit.id, e.message);
    if (!e.user) db.logError('google', e);
    res.redirect('/google-done.html?err=' + encodeURIComponent(e.user ? e.message : '구글 로그인에 실패했습니다. 다시 시도해 주세요.'));
  }
});
/** 앱이 결과를 가져간다: 같은 브라우저면 바로, 아니면 확인 코드와 함께 */
app.post('/api/auth/google/poll', googlePollLimit, (req, res) => {
  const r = google.poll(req.body?.id, req.body?.code ? String(req.body.code).replace(/\D/g, '') : null);
  if (r.status !== 'done') return res.json(r);
  if (r.result.linked) return res.json({ status: 'done', linked: true });
  if (r.result.signup) return res.json({ status: 'done', signup: r.result.signup });
  const acc = db.accountById(r.result.accountId);
  if (!acc || acc.banned) return res.json({ status: 'error', error: '계정을 쓸 수 없습니다' });
  res.json({ status: 'done', ...loginOk(acc) });
});
/** 처음 구글로 온 사람: 아이디를 정하고 약관에 동의하면 가입 */
app.post(['/api/auth/google/signup', '/api/auth/social/signup'], signupLimit, (req, res) => {
  const u = String(req.body?.username || '').trim();
  const t = google.takeTicket(req.body?.ticket, true);
  if (!t) return res.status(400).json({ error: '가입 시간이 지났습니다. 로그인을 다시 해 주세요.' });
  const prob = usernameProblem(u); if (prob) return res.status(400).json({ error: prob });
  if (!req.body?.agree) return res.status(400).json({ error: '이용약관과 개인정보 처리방침에 동의해 주세요 (만 14세 이상)' });
  if (db.accountBySocial(t.kind, t.sub)) return res.status(409).json({ error: '이미 가입된 계정입니다. 다시 로그인해 주세요.' });
  google.takeTicket(req.body.ticket);
  res.json(loginOk(db.createAccount(u, null, t)));
});
/** 휴대폰 앱: 휴대폰 자체의 구글·애플 로그인으로 받은 ID 토큰. 로그인한 상태면 그 계정에 연결(link) */
app.post('/api/auth/:kind(google|apple)/native', googleLimit, async (req, res) => {
  const kind = req.params.kind;
  if (!nativeEnabled(kind)) return res.status(503).json({ error: kind === 'apple' ? '애플 로그인이 아직 설정되지 않았습니다 (운영자: APPLE_CLIENT_IDS)' : '구글 로그인이 아직 설정되지 않았습니다' });
  let payload;
  try { payload = await verifyIdToken(kind, req.body?.idToken, req.body?.nonce ?? null); }
  catch (e) { return res.status(401).json({ error: '로그인 확인 실패: ' + e.message }); }
  const sub = String(payload.sub);
  const owner = db.accountBySocial(kind, sub);
  if (req.body?.link) {
    const acc = authOf(req);
    if (!acc) return res.status(401).json({ error: '로그인이 필요합니다' });
    if (owner && owner.id !== acc.id) return res.status(409).json({ error: '이 계정은 이미 다른 계정에 연결되어 있습니다' });
    db.setSocial(kind, acc.id, sub);
    return res.json({ status: 'done', linked: true });
  }
  if (owner?.banned) return res.status(403).json({ error: '이용이 정지된 계정입니다' });
  if (owner) return res.json({ status: 'done', ...loginOk(owner) });
  res.json({ status: 'done', signup: google.signupTicket(sub, kind) });
});
/** 구글 연결 끊기 (비밀번호가 있어야 — 아니면 로그인할 방법이 사라진다) */
app.post('/api/auth/google/unlink', needAuth, (req, res) => {
  if (!req.acc.pass) return res.status(400).json({ error: '먼저 비밀번호를 만들어야 구글 연결을 끊을 수 있습니다' });
  db.setGoogle(req.acc.id, null);
  res.json({ ok: true });
});

function gameOut(g) {
  const w = worlds.get(g.server), p = w?.players[g.player];
  if (!p) return null;
  return { serverId: g.server, serverName: w.name, token: g.ptoken, playerName: p.name, country: p.country, countryName: getCountry(p.country)?.name || p.country, anns: p.anns.length, alive: p.anns.filter(id => w.anns.get(id)?.alive).length, seen: g.seen_clock || 0 };
}
app.get('/api/auth/me', needAuth, (req, res) => {
  res.json({ account: accOut(req.acc), games: db.gamesOf(req.acc.id).map(gameOut).filter(Boolean) });
});
app.put('/api/auth/prefs', needAuth, (req, res) => {
  const p = req.body?.prefs;
  if (!p || typeof p !== 'object') return res.status(400).json({ error: '설정 형식이 맞지 않습니다' });
  db.setPrefs(req.acc.id, p);
  res.json({ ok: true });
});
/** 로그인 전에 이 기기에서 하던 게임을 계정에 붙인다 */
app.post('/api/auth/claim', needAuth, (req, res) => {
  const list = Array.isArray(req.body?.games) ? req.body.games.slice(0, 20) : [];
  let n = 0;
  for (const g of list) {
    const w = worlds.get(String(g.serverId)), p = w?.playerByToken(String(g.token || ''));
    if (!p) continue;
    const owner = db.ownerOfPlayer(w.id, p.id);
    if (owner && owner !== req.acc.id) continue;
    if (!owner) { db.addGame(req.acc.id, w.id, p.id, p.token); n++; }
  }
  res.json({ claimed: n, games: db.gamesOf(req.acc.id).map(gameOut).filter(Boolean) });
});

// ── 게임 정보 ──
app.get('/api/geo', packedText(() => geo.publicJson, 'application/json; charset=utf-8', 'public, max-age=86400'));

app.get('/api/meta', packedText(() => JSON.stringify({
    acts: ACTS, eras: ERAS, buildings: BUILDINGS, industries: INDUSTRIES, publicOrgs: PUBLIC, levels: SETTLEMENT_LEVELS, eduNames: EDU_NAMES, depts: DEPTS, roadGrades: ROAD_GRADES,
    // 시대의 돈: 단위 → 그 시대 돈(perUnit), 오늘날(2026) 가치 만원(to2026), 4대보험 요율, 직업별 연봉표(단위/년)
    money: ERA_MONEY.map((m, e) => ({ ...m, perUnit: perUnit(e), to2026: WON / eraF(e) / 1e4, ins: INS_RATE[e] })),
    payTable: ERA_MONEY.map((_, e) => Object.fromEntries(Object.keys(JOBS).map(k => [k, Math.round(listedSalary(k, e))]))),
    jobs: Object.fromEntries(Object.entries(JOBS).map(([k, j]) => [k, { name: j.name, era: j.era, maxEra: j.maxEra ?? null, pay: j.pay, cat: j.cat, edu: j.edu || 0, self: !!j.self, shift: j.shift }])),
    traitNames: TRAIT_NAMES, abilityNames: ABILITY_NAMES, maxAnns: MAX_ANNS_PER_PLAYER, openServers: OPEN_SERVERS, home: PUBLIC_URL || null, achievements: ACHIEVEMENTS, googleLogin: google.googleEnabled(), nativeLogin: { google: nativeEnabled('google'), apple: nativeEnabled('apple') },
  }), 'application/json; charset=utf-8', 'no-cache'));

app.get('/api/random-name', (req, res) => {
  const culture = String(req.query.culture || 'en').slice(0, 4);
  const name = randomName(culture, req.query.gender === 'F' ? 'F' : 'M');
  res.json({ name, given: givenOf(name, culture) });
});

app.get('/api/servers', (req, res) => {
  res.json([...worlds.values()].map(w => ({ ...w.summary(), timeScale: w.runScale || w.timeScale })).sort((a, b) => a.created - b.created));
});

function createServer(name) {
  const n = worlds.size + 1;
  let id = 's' + n;
  while (worlds.has(id)) id = 's' + (+id.slice(1) + 1);
  const w = new World({ id, name: String(name || '').trim().slice(0, 30) || `제${n}서버`, timeScale: DEFAULT_SCALE, clock: 0 });
  w.seedWorld();
  if (RUN_SCALE) w.runScale = RUN_SCALE;
  worlds.set(id, w);
  saveWorld(w, { backup: true });
  return w;
}
// 새 서버: 언제 열든 1년 1월 1일 0시부터 시작한다 (운영자만, 개발 모드에선 누구나)
app.post('/api/servers', (req, res, next) => (OPEN_SERVERS ? next() : needAdmin(req, res, next)), (req, res) => {
  const name = String(req.body?.name || '').trim();
  const bad = name && badName(name, { reserved: false }); if (bad) return res.status(400).json({ error: `서버 이름: ${bad}` });
  res.json(createServer(name).summary());
});

// 저장은 세계를 통째로 적느라 서버가 잠깐 멈춘다 → 새로 들어온 사람마다 하지 않고 모아서 한 번에.
// 저장이 오래 걸리는 큰 세계일수록 더 뜸하게 (10초~1분). 서버를 끌 때는 언제나 저장한다
const saveTimers = new Map();
function saveSoon(w) {
  if (saveTimers.has(w.id)) return;
  saveTimers.set(w.id, setTimeout(() => {
    saveTimers.delete(w.id);
    if (worlds.get(w.id) !== w) return;
    w._savedAt = Date.now();
    try { saveWorld(w); } catch (e) { console.error('저장 실패', w.id, e); db.logError('save ' + w.id, e); }
  }, Math.min(60_000, Math.max(10_000, (w._saveMs || 0) * 20))));
}

const joinLimit = limiter(40, 3600_000);
app.post('/api/servers/:id/join', joinLimit, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const acc = authOf(req);
  if (acc?.banned) return res.status(403).json({ error: '이용이 정지된 계정입니다' });
  const { country } = req.body || {};
  // 플레이어 이름은 따로 묻지 않는다: 로그인했으면 계정 아이디, 아니면 '손님 1234'
  const name = (acc?.username || String(req.body?.name || '').trim() || `손님 ${Math.floor(1000 + Math.random() * 9000)}`).slice(0, 20);
  const bad = badName(name, { reserved: !acc }); if (bad) return res.status(400).json({ error: `플레이어 이름: ${bad}` });
  if (!getCountry(country)) return res.status(400).json({ error: '나라를 선택하세요' });
  if (acc && db.gameOn(acc.id, w.id).length >= 3) return res.status(409).json({ error: '한 계정은 한 서버에서 게임을 3개까지 만들 수 있습니다. 이어하기를 눌러 주세요.' });
  const p = w.joinPlayer(name, country);
  if (acc) db.addGame(acc.id, w.id, p.id, p.token);
  saveSoon(w);
  res.json({ token: p.token, player: w.playerOut(p) });
});

const playerOf = (w, req) => w.playerByToken(String(req.query.token || req.body?.token || ''));
app.get('/api/servers/:id/me', (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어를 찾을 수 없습니다' });
  const main = w.mainAnn(p);
  res.json({ player: w.playerOut(p), ach: p.ach || {}, anns: p.anns.map(id => w.anns.get(id)).filter(Boolean).map(a => w.annMeta(a)), main: main?.id ?? null, room: main ? 0 : 1, heirs: main ? [] : w.heirsOf(p).map(a => w.annMeta(a)) });
});
// 다시 들어왔을 때: 그동안 있었던 일
app.get('/api/servers/:id/recap', (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어를 찾을 수 없습니다' });
  res.json(recap(w, p, +req.query.since || 0));
});
app.get('/api/servers/:id/inbox', (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어를 찾을 수 없습니다' });
  res.json({ notes: (p.inbox || []).slice(-80), ach: p.ach || {} });
});
// 앤이 묻는다: 지금 기다리는 질문과 지난 답들
app.get('/api/servers/:id/asks', (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어를 찾을 수 없습니다' });
  res.json(w.asksOut(p));
});
const askLimit = limiter(240, 600_000);
app.post('/api/servers/:id/asks/:qid', askLimit, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어를 찾을 수 없습니다' });
  const q = (p.asks || []).find(x => x.id === String(req.params.qid));
  if (!q) return res.status(404).json({ error: '이미 지난 질문입니다', ...w.asksOut(p) });
  const k = String(req.body?.k || '');
  if (!q.opts.some(o => o.k === k)) return res.status(400).json({ error: '없는 선택지입니다' });
  const log = resolveAsk(w, p, q, k);
  res.json({ result: log, ...w.asksOut(p) });
});
app.post('/api/servers/:id/asks-mode', askLimit, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어를 찾을 수 없습니다' });
  const mode = String(req.body?.mode || '');
  if (!ASK_MODES.includes(mode)) return res.status(400).json({ error: '잘못된 설정입니다' });
  p.askMode = mode;
  // '묻지 않기'로 바꾸면 기다리던 질문은 앤이 스스로 정한다
  if (mode === 'off') for (const q of [...(p.asks || [])]) resolveAsk(w, p, q, null, 'own');
  if (mode === 'big') for (const q of [...(p.asks || [])]) if (!q.big) resolveAsk(w, p, q, null, 'own');
  res.json(w.asksOut(p));
});
// 속삭임과 도전: 질문을 기다리지 않고 내가 먼저 건네는 한마디, 이번 생의 목표
const playOut = (w, p) => ({ wh: whisperOut(w, p), ch: challengesOut(w, p), fd: firstDayOut(w, w.mainAnn(p)), up: upcomingOut(w, p), joy: joyOut(w, p), realm: realmBrief(w, p) });
app.get('/api/servers/:id/play', (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어를 찾을 수 없습니다' });
  res.json(playOut(w, p));
});
const whisperLimit = limiter(120, 600_000);
app.post('/api/servers/:id/whisper', whisperLimit, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어를 찾을 수 없습니다' });
  const a = w.mainAnn(p);
  const b = req.body?.b == null || req.body.b === '' ? null : +req.body.b;
  const r = whisper(w, p, a, String(req.body?.k || ''), Number.isFinite(b) ? b : null);
  if (!r.ok) return res.status(400).json({ error: r.error, ...playOut(w, p) });
  res.json({ result: r, ...playOut(w, p) });
});
app.post('/api/servers/:id/challenge/reroll', whisperLimit, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어를 찾을 수 없습니다' });
  const r = rerollChallenge(w, p, +req.body?.i || 0);
  if (r.error) return res.status(400).json({ error: r.error, ...playOut(w, p) });
  res.json(playOut(w, p));
});
// 오늘의 놀이: 선물 · 보물찾기 · 낚시 · 도감 · 별 가게 · 인생 결산 (sim/joy.js, sim/lifecard.js)
const joyLimit = limiter(300, 600_000);
const joyRoute = (method, path, fn) => app[method](`/api/servers/:id/joy/${path}`, joyLimit, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어를 찾을 수 없습니다' });
  const r = fn(w, p, req.body || {});
  if (r?.error) return res.status(400).json({ error: r.error });
  res.json(r);
});
joyRoute('post', 'gift', (w, p) => { const r = openGift(w, p); return r.error ? r : { result: r, ...playOut(w, p) }; });
joyRoute('get', 'hunt', (w, p) => huntOut(w, p));
joyRoute('post', 'hunt', (w, p, b) => { const r = huntDig(w, p, Number(b.lat), Number(b.lon)); return r.error ? r : { result: r, hunt: huntOut(w, p) }; });
joyRoute('post', 'fish/start', (w, p) => fishStart(w, p));
joyRoute('post', 'fish/end', (w, p, b) => { const r = fishEnd(w, p, String(b.fid || ''), b.hits); return r.error ? r : { result: r, fish: fishOut(p) }; });
joyRoute('get', 'dex', (w, p) => dexOut(p));
joyRoute('post', 'dex', (w, p, b) => dexSee(w, p, String(b.k || ''), b.sid));
joyRoute('get', 'shop', (w, p) => shopOut(w, p));
joyRoute('post', 'shop', (w, p, b) => { const r = shopBuy(w, p, String(b.k || '')); return r.error ? r : { result: r, shop: shopOut(w, p) }; });
joyRoute('get', 'lives', (w, p) => livesOut(w, p));
joyRoute('post', 'legacy', (w, p, b) => { const r = pickLegacy(p, String(b.k || '')); return r.error ? r : livesOut(w, p); });
// 나랏일: 자원·원정·정책·외교·문명 지수 (sim/realm.js). 지도는 구경꾼도 본다
const realmLimit = limiter(400, 600_000);
app.get('/api/servers/:id/realm', realmLimit, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  res.json(realmOut(w, playerOf(w, req)));
});
const realmPost = (path, fn) => app.post(`/api/servers/:id/realm/${path}`, realmLimit, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어를 찾을 수 없습니다' });
  const r = fn(w, p, req.body || {});
  if (r?.error) return res.status(400).json({ error: fixJosa(r.error) });
  if (r.text) r.text = fixJosa(r.text);
  res.json({ result: r, realm: realmOut(w, p) });
});
const cardsOf = v => (Array.isArray(v) ? v.slice(0, 3).map(String) : null);
realmPost('march', (w, p, b) => march(w, p, String(b.site || ''), cardsOf(b.cards), !!b.ann));
realmPost('fort', (w, p, b) => fortify(w, p, String(b.site || '')));
realmPost('defend', (w, p, b) => setDefense(w, p, cardsOf(b.cards)));
realmPost('policy', (w, p, b) => choosePolicy(w, p, String(b.k || '')));
realmPost('event', (w, p, b) => chooseEvent(w, p, String(b.k || '')));
realmPost('diplo', (w, p, b) => diplomacy(w, p, String(b.what || ''), String(b.c || '')));
// 예측 대결: 열린 판 (구경꾼도 볼 수 있고, 고르는 건 플레이어만)
app.get('/api/servers/:id/bets', (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  res.json(betsOut(w, playerOf(w, req)));
});
app.post('/api/servers/:id/bets/:bid', whisperLimit, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어만 맞힐 수 있어요' });
  const r = pickBet(w, p, String(req.params.bid), String(req.body?.k || ''));
  if (r.error) return res.status(400).json({ error: r.error, ...betsOut(w, p) });
  res.json(betsOut(w, p));
});
// 가계도 (구경꾼도)
app.get('/api/servers/:id/tree/:annId', (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const t = w.familyTree(+req.params.annId);
  if (!t) return res.status(404).json({ error: '없는 앤입니다' });
  res.json(t);
});
// 명예의 전당 (구경꾼도 볼 수 있다)
app.get('/api/servers/:id/fame', limiter(60, 60_000), (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  res.json(fameBoard(w, playerOf(w, req)));
});
app.post('/api/servers/:id/seen', (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req), acc = authOf(req);
  if (p && acc) db.setSeenClock(acc.id, w.id, p.id, Math.min(w.clock, +req.body?.clock || w.clock));
  res.json({ ok: !!p });
});

// 집(건물)을 눌렀을 때의 자세한 정보: 사는 사람·일하는 사람과 지금 하는 일
app.get('/api/servers/:id/building/:bid', (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const d = w.buildingDetail(+req.params.bid);
  if (!d) return res.status(404).json({ error: '없는 건물입니다' });
  res.json(d);
});

// 이 나라에 투입하면 어떻게 되는가: 가정에 아기로 태어나는지, 개척자로 도착하는지
app.get('/api/servers/:id/country/:code', (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const code = req.params.code;
  let families = 0, mine = 0;
  const me = playerOf(w, req);
  for (const a of w.anns.values()) {
    const pid = a.spouse || a.partner;
    const b = pid && w.anns.get(pid);
    if (a.alive && a.country === code && b?.alive && a.id < pid) { families++; if (me && (a.owner === me.id || b.owner === me.id)) mine++; }
  }
  const c = w.countries[code];
  const settled = [...w.settlements.values()].filter(s => s.country === code).length;
  // 아직 아무도 살지 않는 나라: 첫 투입 때 관리자 앤들의 원시 마을이 생기고, 앤은 그 마을 가정의 아기로 태어난다
  res.json({ families, mine, village: !settled, mode: families || !settled ? 'baby' : 'pioneer', pop: c?.pop || 0, era: c?.era ?? 0, eraName: ERAS[c?.era ?? 0].name, settlements: settled, look: usualLook(getCountry(code)?.culture || 'en') });
});

const deployLimit = limiter(60, 600_000);
app.post('/api/servers/:id/deploy', deployLimit, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  if (authOf(req)?.banned) return res.status(403).json({ error: '이용이 정지된 계정입니다' });
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어를 찾을 수 없습니다' });
  const specs = Array.isArray(req.body?.anns) ? req.body.anns.slice(0, 1) : [];
  if (!specs.length) return res.status(400).json({ error: '앤을 한 명 이상 만들어 주세요' });
  for (const s of specs) {
    const bad = badName(String(s?.name || '').slice(0, 20));
    if (bad) return res.status(400).json({ error: `앤 이름 '${String(s.name).slice(0, 20)}': ${bad}` });
  }
  try {
    const out = w.deployAnns(p, specs);
    saveSoon(w);
    res.json({ anns: out.map(a => w.annMeta(a)), home: (out[0]?.parents || []).map(id => w.anns.get(id)?.name).filter(Boolean).join('·') || null });
  } catch (e) {
    res.status(400).json({ error: e.message });
  }
});

// 꾸미기: 내 앤의 머리 모양과 좋아하는 색을 바꾼다 (언제든, 공짜)
app.post('/api/servers/:id/style', deployLimit, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req), a = p && w.mainAnn(p);
  if (!a) return res.status(404).json({ error: '내 앤을 찾을 수 없습니다' });
  Object.assign(a.look, styleOf(req.body)); w.dirtyAnnMeta.add(a.id); saveSoon(w);
  res.json({ ann: w.annMeta(a) });
});

// 대를 잇기: 내 앤이 세상을 떠났을 때 그 아이·손주 한 명을 이어받는다
app.post('/api/servers/:id/heir', deployLimit, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = playerOf(w, req);
  if (!p) return res.status(404).json({ error: '플레이어를 찾을 수 없습니다' });
  try { const a = w.takeHeir(p, +req.body?.ann); saveSoon(w); res.json({ ann: w.annMeta(a) }); }
  catch (e) { res.status(400).json({ error: e.message }); }
});

app.get('/api/servers/:id/ann/:annId', (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const d = w.annDetail(+req.params.annId);
  if (!d) return res.status(404).json({ error: '앤을 찾을 수 없습니다' });
  res.json(d);
});

// ── 신고 ──
const reportLimit = limiter(30, 3600_000);
app.post('/api/report', reportLimit, (req, res) => {
  const { server, kind, id, reason } = req.body || {};
  const w = worlds.get(String(server));
  if (!w) return res.status(404).json({ error: '서버를 찾을 수 없습니다' });
  let name = null;
  if (kind === 'ann') name = w.anns.get(+id)?.name;
  else if (kind === 'player') name = w.players[String(id)]?.name;
  else if (kind === 'company') name = w.companies.get(+id)?.name;
  if (!name) return res.status(404).json({ error: '신고할 대상을 찾을 수 없습니다' });
  const why = String(reason || '').trim();
  if (!why) return res.status(400).json({ error: '신고 사유를 골라 주세요' });
  db.addReport(authOf(req)?.id ?? null, w.id, kind, id, name, why + ` (IP ${clientIp(req)})`);
  res.json({ ok: true });
});

// ── 푸시 알림 ──
app.get('/api/push/key', (req, res) => res.json({ key: pushPublicKey() }));
app.post('/api/push/subscribe', needAuth, (req, res) => {
  const sub = req.body?.sub;
  if (!sub || typeof sub.endpoint !== 'string' || !/^https:\/\//.test(sub.endpoint) || !sub.keys?.p256dh || !sub.keys?.auth) return res.status(400).json({ error: '구독 정보가 올바르지 않습니다' });
  db.addPushSub(req.acc.id, { endpoint: sub.endpoint, keys: { p256dh: String(sub.keys.p256dh), auth: String(sub.keys.auth) } });
  res.json({ ok: true });
});
app.post('/api/push/unsubscribe', (req, res) => { if (req.body?.endpoint) db.removePushSub(String(req.body.endpoint)); res.json({ ok: true }); });
app.post('/api/push/test', needAuth, limiter(5, 600_000), async (req, res) => {
  const n = await sendPush(req.acc.id, { title: '🌍 The Earth', body: '알림이 잘 도착합니다. 앤들의 큰 소식을 알려 드릴게요.', tag: 'test', url: '/' });
  res.json({ sent: n });
});

// ── 운영 ──
const stats = { tickMs: 0, tickMax: 0, ticks: 0, slowTicks: 0, wsPeak: 0 };
app.get('/healthz', (req, res) => {
  const lag = Date.now() - lastTickAt;
  res.status(lag < 10_000 ? 200 : 503).json({ ok: lag < 10_000, version: VERSION.commit, uptime: Math.round((Date.now() - STARTED) / 1000), worlds: worlds.size, clients: clients.size, tickMs: Math.round(stats.tickMs) });
});

app.get('/api/admin/overview', needAdmin, (req, res) => {
  const mem = process.memoryUsage();
  res.json({
    uptime: Math.round((Date.now() - STARTED) / 1000), version: VERSION, node: process.version, mem: { rss: mem.rss, heap: mem.heapUsed },
    tick: { avgMs: Math.round(stats.tickMs * 10) / 10, maxMs: Math.round(stats.tickMax), slow: stats.slowTicks, count: stats.ticks },
    clients: clients.size, wsPeak: stats.wsPeak, accounts: db.accountCount(), openReports: db.openReports(), dbPath: db.dbPath,
    worlds: [...worlds.values()].map(w => ({ ...w.summary(), timeScale: w.runScale || w.timeScale, anns: w.anns.size, buildings: w.buildings.size, companies: [...w.companies.values()].filter(c => !c.dead).length, settlements: w.settlements.size, saveMs: Math.round(w._saveMs || 0), saveKB: Math.round((w._saveBytes || 0) / 1024), watchers: [...clients].filter(c => c.world === w).length })),
  });
});
app.post('/api/admin/servers', needAdmin, (req, res) => {
  const name = String(req.body?.name || '').trim();
  res.json(createServer(name).summary());
});
app.post('/api/admin/servers/:id/pause', needAdmin, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  w.paused = !!req.body?.paused;
  saveWorld(w);
  res.json(w.summary());
});
app.post('/api/admin/servers/:id/rename', needAdmin, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const name = String(req.body?.name || '').trim().slice(0, 30);
  if (!name) return res.status(400).json({ error: '이름을 입력하세요' });
  w.name = name; saveWorld(w);
  res.json(w.summary());
});
app.post('/api/admin/servers/:id/save', needAdmin, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  res.json({ ms: saveWorld(w, { backup: true }) });
});
app.delete('/api/admin/servers/:id', needAdmin, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  if (req.body?.confirm !== w.id) return res.status(400).json({ error: '확인용으로 서버 ID를 정확히 입력하세요' });
  saveWorld(w, { backup: true }); // 지우기 전 마지막 백업은 남겨 둔다
  worlds.delete(w.id);
  deleteWorld(w.id);
  db.deleteGamesOfServer(w.id);
  for (const c of clients) if (c.world === w) c.ws.close(4004, 'server deleted');
  res.json({ ok: true });
});
app.get('/api/admin/servers/:id/players', needAdmin, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  res.json(Object.values(w.players).map(p => {
    const acc = db.ownerOfPlayer(w.id, p.id);
    return { ...w.playerOut(p), joinedReal: p.joinedReal, account: acc ? db.accountById(acc)?.username || null : null, ach: Object.keys(p.ach || {}).length };
  }).sort((a, b) => b.joinedReal - a.joinedReal));
});
app.post('/api/admin/servers/:id/players/:pid/rename', needAdmin, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = w.players[req.params.pid];
  if (!p) return res.status(404).json({ error: '플레이어가 없습니다' });
  p.name = String(req.body?.name || '').trim().slice(0, 20) || '이름 바뀐 플레이어';
  saveWorld(w);
  res.json(w.playerOut(p));
});
/** 플레이어 내보내기: 계정 연결과 접속 토큰을 끊는다. 앤들은 주인 없이 계속 살아간다 */
app.post('/api/admin/servers/:id/players/:pid/remove', needAdmin, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const p = w.players[req.params.pid];
  if (!p) return res.status(404).json({ error: '플레이어가 없습니다' });
  for (const id of p.anns) { const a = w.anns.get(id); if (a) { a.owner = null; w.dirtyAnnMeta.add(a.id); } }
  delete w.players[p.id];
  db.deleteGamesOfPlayer(w.id, p.id);
  saveWorld(w);
  res.json({ ok: true });
});
app.post('/api/admin/servers/:id/anns/:aid/rename', needAdmin, (req, res) => {
  const w = getWorld(req, res); if (!w) return;
  const a = w.anns.get(+req.params.aid);
  if (!a) return res.status(404).json({ error: '앤이 없습니다' });
  a.name = String(req.body?.name || '').trim().slice(0, 20) || '이름없음';
  w.dirtyAnnMeta.add(a.id);
  saveWorld(w);
  res.json(w.annMeta(a));
});
app.get('/api/admin/accounts', needAdmin, (req, res) => res.json(db.listAccounts()));
app.post('/api/admin/accounts/:id/ban', needAdmin, (req, res) => {
  const id = +req.params.id;
  if (req.acc && req.acc.id === id) return res.status(400).json({ error: '자기 계정은 정지할 수 없습니다' });
  db.setBanned(id, !!req.body?.banned);
  if (req.body?.banned) db.endSessionsOf(id);
  res.json({ ok: true });
});
app.post('/api/admin/accounts/:id/admin', needAdmin, (req, res) => {
  const id = +req.params.id;
  if (req.acc && req.acc.id === id && !req.body?.admin) return res.status(400).json({ error: '자기 관리자 권한은 뺄 수 없습니다' });
  db.setAdmin(id, !!req.body?.admin);
  res.json({ ok: true });
});
app.get('/api/admin/reports', needAdmin, (req, res) => res.json(db.listReports()));
app.post('/api/admin/reports/:id', needAdmin, (req, res) => {
  const st = ['open', 'done', 'dismissed'].includes(req.body?.status) ? req.body.status : 'done';
  db.setReportStatus(+req.params.id, st);
  res.json({ ok: true });
});
app.get('/api/admin/backups', needAdmin, (req, res) => res.json(db.listBackups()));
/** 백업으로 되돌리기: 지금 상태도 백업해 두고 바꾼다 */
app.post('/api/admin/backups/restore', needAdmin, (req, res) => {
  const { id, saved } = req.body || {};
  const json = db.getBackup(String(id), +saved);
  if (!json) return res.status(404).json({ error: '백업을 찾을 수 없습니다' });
  const cur = worlds.get(String(id));
  if (cur) saveWorld(cur, { backup: true });
  const w = World.fromJSON(JSON.parse(json));
  if (RUN_SCALE) w.runScale = RUN_SCALE;
  worlds.set(w.id, w);
  saveWorld(w);
  for (const c of clients) if (c.world === cur) c.ws.close(4001, 'restored');
  res.json(w.summary());
});
app.get('/api/admin/errors', needAdmin, (req, res) => res.json(db.recentErrors()));

app.use('/api/', (req, res) => res.status(404).json({ error: '없는 주소입니다' }));
app.use((err, req, res, next) => {
  if (err.type === 'entity.too.large') return res.status(413).json({ error: '요청이 너무 큽니다' });
  if (err.type === 'entity.parse.failed') return res.status(400).json({ error: '요청 형식이 올바르지 않습니다' });
  db.logError('http ' + req.path, err);
  res.status(500).json({ error: '서버 오류가 났습니다' });
});

// ── 실시간 ──
const server = http.createServer(app);
// 압축 사전은 이어 쓰지 않는다 (접속마다 0.3MB 씩 쥐고 있지 않게)
const wss = new WebSocketServer({ server, path: '/ws', maxPayload: 4096, perMessageDeflate: { threshold: 1024, serverNoContextTakeover: true, clientNoContextTakeover: true, zlibDeflateOptions: { level: 4 }, concurrencyLimit: 4 } });
const clients = new Set();
const wsPerIp = new Map();
const WS_PER_IP = +process.env.WS_PER_IP || 60;   // 통신사는 여러 사람이 IP 하나를 함께 쓴다

// ── 처음 들어온 화면에 보내는 세계 전체 (1MB 넘음) ──
// 사람마다 새로 만들면 몰릴 때 서버가 멈춘다 → 한 번 만들어 압축해 두고, 다음 틱까지 온 사람에게 같은 것을 준다.
// 새로 만드는 건 2초에 한 번까지. 그 사이에 온 사람은 다음 것을 기다린다 (기다리는 동안 틱은 보내지 않는다)
const INIT_EVERY = 2000;
const inits = new Map();   // 세계 id → { seq, at, text, gz }
const tickSeq = new Map(); // 세계 id → 지금까지 보낸 틱 수
const packed = o => gzipSync(typeof o === 'string' ? o : JSON.stringify(o), { level: 4 });
function initOf(w) {
  const it = inits.get(w.id), seq = tickSeq.get(w.id) || 0, now = Date.now();
  if (it && it.w === w && it.seq === seq) return it;
  if (it && it.w === w && now - it.at < INIT_EVERY) return null;
  const text = JSON.stringify({ t: 'init', v: VERSION.commit, ...w.initPayload() });
  const made = { w, seq, at: now, text, gz: packed(text) };
  inits.set(w.id, made);
  return made;
}
const sendInit = (c, it) => { c.wait = false; if (c.z) c.ws.send(it.gz, { compress: false }); else c.ws.send(it.text); };
// 아무도 안 들어오면 붙들고 있던 것을 놓는다
setInterval(() => { for (const [id, it] of inits) if (Date.now() - it.at > 30_000) inits.delete(id); }, 30_000).unref();

wss.on('connection', (ws, req) => {
  // 프록시가 덧붙인 마지막 값이 진짜 접속 IP (맨 앞 값은 접속자가 마음대로 넣을 수 있다)
  const ip = (app.get('trust proxy') && req.headers['x-forwarded-for']?.split(',').map(v => v.trim()).filter(Boolean).at(-1)) || req.socket.remoteAddress;
  if ((wsPerIp.get(ip) || 0) >= WS_PER_IP) { ws.close(4029, 'too many connections'); return; }
  wsPerIp.set(ip, (wsPerIp.get(ip) || 0) + 1);
  const url = new URL(req.url, 'http://x');
  const w = worlds.get(url.searchParams.get('server'));
  if (!w) { ws.close(4004, 'no server'); wsPerIp.set(ip, wsPerIp.get(ip) - 1); return; }
  // z=1: 압축을 스스로 풀 줄 아는 화면 (net.js). 모두에게 같은 것은 한 번만 압축해서 보낸다
  const client = { ws, world: w, z: url.searchParams.get('z') === '1', wait: false, watch: null, view: null, fresh: null, lastDetail: 0, pid: null, visible: true, seenAt: Date.now(), msgs: 0, msgReset: Date.now() + 10_000 };
  clients.add(client);
  stats.wsPeak = Math.max(stats.wsPeak, clients.size);
  const first = initOf(w);
  if (first) sendInit(client, first); else client.wait = true;
  ws.on('message', raw => {
    if (Date.now() > client.msgReset) { client.msgs = 0; client.msgReset = Date.now() + 10_000; }
    if (++client.msgs > 60) return; // 10초에 60개 넘게 보내면 무시
    let m;
    try { m = JSON.parse(raw); } catch { return; }
    if (m.t === 'watch') {
      client.watch = m.id ? +m.id : null;
      if (client.watch && !client.wait) ws.send(JSON.stringify({ t: 'ann', ann: w.annDetail(client.watch) }));
    } else if (m.t === 'hello') {
      const p = w.playerByToken(String(m.token || ''));
      client.pid = p?.id || null;
    } else if (m.t === 'view') {
      // 화면이 들여다보는 마을들: 새로 본 마을은 다음 틱에 사람 위치를 모두 보낸다
      const sids = (Array.isArray(m.sids) ? m.sids : []).slice(0, 16).map(Number).filter(Number.isFinite);
      const prev = client.view || new Set();
      client.fresh = new Set([...(client.fresh || []), ...sids.filter(x => !prev.has(x))]);
      client.view = new Set(sids);
    } else if (m.t === 'vis') {
      client.visible = !!m.v; client.seenAt = Date.now();
    }
  });
  const bye = () => { if (clients.delete(client)) wsPerIp.set(ip, Math.max(0, (wsPerIp.get(ip) || 1) - 1)); };
  ws.on('close', bye);
  ws.on('error', bye);
});

// 지금 앱을 보고 있는 계정인가 (그러면 푸시 대신 화면 안 알림)
function isWatching(accountId) {
  for (const c of clients) {
    if (!c.pid || !c.visible || c.ws.readyState !== 1) continue;
    if (db.ownerOfPlayer(c.world.id, c.pid) === accountId) return true;
  }
  return false;
}

let last = performance.now(), lastTickAt = Date.now();
const errSeen = new Map();
setInterval(() => {
  const now = performance.now();
  const dt = Math.min(5, (now - last) / 1000);
  last = now;
  lastTickAt = Date.now();
  for (const w of worlds.values()) {
    try { w.update(dt); } catch (e) {
      const k = w.id + String(e.message);
      if (!errSeen.has(k) || Date.now() - errSeen.get(k) > 60_000) { errSeen.set(k, Date.now()); console.error('시뮬레이션 오류', w.id, e); db.logError('sim ' + w.id, e); }
    }
    const { pos: allPos, ...rest } = w.tickPayload();
    const scale = w.paused ? 0 : (w.runScale || w.timeScale);
    let payload = null, payloadZ = null, baseZ = null;   // payload = 위치를 모두 담은 것 (화면이 어느 마을을 보는지 아직 모르는 접속)
    const base = JSON.stringify({ t: 'tick', ...rest, scale });
    // 위치는 그 화면이 들여다보는 마을 것만 (사람이 수천 명이어도 휴대폰 데이터가 적게)
    const bySid = new Map(), byId = new Map();
    for (const r of allPos) { let l = bySid.get(r[1]); if (!l) bySid.set(r[1], (l = [])); l.push(r); byId.set(r[0], r); }
    const posFor = c => {
      const rows = [], seen = new Set();
      for (const sid of c.view) {
        if (c.fresh?.has(sid)) { for (const a of w.residents(sid)) { rows.push(w.annPos(a)); seen.add(a.id); } }
        else for (const r of bySid.get(sid) || []) { rows.push(r); seen.add(r[0]); }
      }
      const mine = c.pid && w.players[c.pid] ? w.players[c.pid].anns : [];
      for (const id of [c.watch, ...mine]) { const r = id != null && !seen.has(id) && byId.get(id); if (r) { rows.push(r); seen.add(id); } }
      c.fresh = null;
      return rows;
    };
    const notesBy = new Map();
    for (const n of w.newNotes) { if (!notesBy.has(n.pid)) notesBy.set(n.pid, []); notesBy.get(n.pid).push(n); }
    for (const c of clients) {
      if (c.world !== w || c.ws.readyState !== 1 || c.wait) continue;
      if (c.ws.bufferedAmount > 4e6) continue; // 느린 연결은 건너뛴다 (메모리 보호)
      const all = () => (payload ||= base.slice(0, -1) + ',"pos":' + JSON.stringify(allPos) + '}');
      if (!c.z) c.ws.send(c.view ? base.slice(0, -1) + ',"pos":' + JSON.stringify(posFor(c)) + '}' : all());
      else if (!c.view) c.ws.send(payloadZ ||= packed(all()), { compress: false });
      else {
        // 모두에게 같은 소식 + 그 화면만의 위치
        c.ws.send(baseZ ||= packed(base), { compress: false });
        const pos = posFor(c);
        if (pos.length || rest.full) c.ws.send(JSON.stringify({ t: 'pos', pos, full: rest.full }));
      }
      if (c.pid && notesBy.has(c.pid)) c.ws.send(JSON.stringify({ t: 'notes', notes: notesBy.get(c.pid) }));
      if (c.watch && (w.dirtyDetail.has(c.watch) || w.dirtyAct.has(c.watch) || now - c.lastDetail > 2500)) {
        c.lastDetail = now;
        c.ws.send(JSON.stringify({ t: 'ann', ann: w.annDetail(c.watch) }));
      }
    }
    // 푸시: 중요한 소식만 계정별로 모아서
    for (const [pid, list] of notesBy) {
      const acc = db.ownerOfPlayer(w.id, pid);
      if (acc) for (const n of list) if (n.lvl >= 2) queuePush(acc, n, w.name);
    }
    w.resetDirty();
    tickSeq.set(w.id, (tickSeq.get(w.id) || 0) + 1);
    // 기다리던 사람들에게 방금 상태를 한꺼번에
    let waiting = false; for (const c of clients) if (c.wait && c.world === w) { waiting = true; break; }
    const it = waiting && initOf(w);
    if (it) for (const c of clients) if (c.wait && c.world === w && c.ws.readyState === 1) sendInit(c, it);
  }
  const took = performance.now() - now;
  stats.ticks++;
  stats.tickMs = stats.tickMs * 0.95 + took * 0.05;
  stats.tickMax = Math.max(stats.tickMax * 0.999, took);
  if (took > 800) stats.slowTicks++;
}, 1000);
setInterval(() => flushPush(isWatching), 30_000);

// 저장본이 크면(사람이 수천 명) 저장하는 동안 잠깐 멈추므로 덜 자주: 8MB 넘으면 3분, 20MB 넘으면 5분마다
setInterval(() => {
  const now = Date.now();
  for (const w of worlds.values()) {
    const every = (w._saveBytes || 0) > 20e6 ? 300_000 : (w._saveBytes || 0) > 8e6 ? 180_000 : SAVE_EVERY_MS;
    if (now - (w._savedAt || 0) < every - 1000) continue;
    w._savedAt = now;
    try { saveWorld(w); } catch (e) { console.error('저장 실패', w.id, e); db.logError('save ' + w.id, e); }
  }
}, SAVE_EVERY_MS);
setInterval(() => db.cleanupSessions(), 6 * 3600_000).unref();

let shuttingDown = false;
const shutdown = code => {
  if (shuttingDown) return; shuttingDown = true;
  for (const w of worlds.values()) { try { saveWorld(w); } catch (e) { console.error(e); } }
  process.exit(code);
};
process.on('SIGINT', () => shutdown(0));
process.on('SIGTERM', () => shutdown(0));
process.on('uncaughtException', e => { console.error('처리하지 못한 오류', e); db.logError('uncaught', e); shutdown(1); });
process.on('unhandledRejection', e => { console.error('처리하지 못한 약속', e); db.logError('rejection', e); });

server.listen(PORT, () => {
  console.log(`The Earth 서버 실행 중: http://localhost:${PORT}`);
  for (const w of worlds.values()) console.log(` - ${w.name} (${w.id}) ${w.summary().date}, 시간 배속 x${w.runScale || w.timeScale}${w.paused ? ' (일시정지)' : ''}`);
  if (!db.accountCount()) console.log(' * 처음 가입하는 계정이 관리자가 됩니다. (ADMIN_USERS 환경 변수로도 지정 가능)');
});
