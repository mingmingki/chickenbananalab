// 많이 몰려도 버티게: 모두에게 똑같은 것은 한 번만 만들고 한 번만 압축해서 나눠 준다.
//  · 화면 파일(js·css·json·svg·html)과 큰 자료(/api/geo·/api/meta)는 처음 한 번 압축해 두고 그대로 준다
//  · 실시간 소식의 압축은 index.js (initOf, 매초 틱)
import { statSync, readFileSync } from 'node:fs';
import { join, normalize, extname, sep } from 'node:path';
import { gzipSync, brotliCompressSync, constants } from 'node:zlib';
import { createHash } from 'node:crypto';

const TYPES = { '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.svg': 'image/svg+xml', '.html': 'text/html; charset=utf-8', '.webmanifest': 'application/manifest+json' };

/** 받는 쪽이 풀 수 있는 것 가운데 가장 작은 것 */
const pick = req => { const a = String(req.get('accept-encoding') || ''); return /\bbr\b/.test(a) ? 'br' : /\bgzip\b/.test(a) ? 'gzip' : ''; };
function pack(raw, enc) {
  if (enc === 'br') return brotliCompressSync(raw, { params: { [constants.BROTLI_PARAM_QUALITY]: 6, [constants.BROTLI_PARAM_SIZE_HINT]: raw.length } });
  if (enc === 'gzip') return gzipSync(raw, { level: 7 });
  return raw;
}
function reply(req, res, it, type, cache) {
  res.set({ 'Content-Type': type, ETag: it.etag, Vary: 'Accept-Encoding', 'Cache-Control': cache });
  if (req.fresh) return res.status(304).end();
  const enc = pick(req), body = it.out[enc] ||= pack(it.raw, enc);
  if (enc) res.set('Content-Encoding', enc);
  res.set('Content-Length', String(body.length));
  res.end(req.method === 'HEAD' ? undefined : body);
}
const etagOf = raw => `W/"${createHash('sha1').update(raw).digest('base64url').slice(0, 20)}"`;

/** 폴더 하나를 나눠 준다. 압축할 파일이 아니거나 없으면 다음(express.static)으로 넘긴다 */
export function packedStatic(root, { cache = 'public, max-age=0' } = {}) {
  const kept = new Map();
  return (req, res, next) => {
    if (req.method !== 'GET' && req.method !== 'HEAD') return next();
    let p;
    try { p = decodeURIComponent(req.path); } catch { return next(); }
    if (p.endsWith('/')) p += 'index.html';
    const type = TYPES[extname(p)];
    if (!type || p.includes('\0') || /(^|\/)\./.test(p)) return next();
    const file = normalize(join(root, p));
    if (!file.startsWith(root + sep)) return next();
    let st;
    try { st = statSync(file); } catch { return next(); }
    if (!st.isFile()) return next();
    let it = kept.get(file);
    if (!it || it.mtime !== st.mtimeMs || it.size !== st.size) {
      const raw = readFileSync(file);
      it = { mtime: st.mtimeMs, size: st.size, raw, etag: etagOf(raw), out: {} };
      kept.set(file, it);
    }
    reply(req, res, it, type, p.endsWith('sw.js') ? 'no-cache' : cache);
  };
}

/** 바뀌지 않는 글(JSON) 하나를 나눠 준다. make 는 처음 한 번만 부른다 */
export function packedText(make, type, cache) {
  let it = null;
  return (req, res) => {
    if (!it) { const raw = Buffer.from(make()); it = { raw, etag: etagOf(raw), out: {} }; }
    reply(req, res, it, type, cache);
  };
}
