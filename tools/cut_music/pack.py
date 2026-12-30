"""고른 후보 → 서버에 둘 파일(m4a)과 편집기에 넣을 자료(songs.js).
    python pack.py songs.json DIR judge.json picks.json OUTDIR songs.js [--old 이미 내보낸 폴더]
--old: 이미 서버에 있는 묶음. 지금의 songs.js에 있는 곡은 다시 만들지 않고 파일과 자료를 그대로 옮긴다(이미 만든 영상이 그대로 들리게)."""
import json, re, shutil, subprocess, sys
from pathlib import Path
import numpy as np, soundfile as sf
sys.path.insert(0, str(Path(__file__).parent))
import plan as P
from say import SAY

songs = json.loads(Path(sys.argv[1]).read_text()); src = Path(sys.argv[2]); J = json.loads(Path(sys.argv[3]).read_text())
picks = json.loads(Path(sys.argv[4]).read_text()); out = Path(sys.argv[5]); js = Path(sys.argv[6]); out.mkdir(parents=True, exist_ok=True)
SR = 48000; D = '0123456789abcdefghijklmnopqrstuvwxyz'
b36 = lambda n, w: ''.join(D[(int(n) // 36 ** k) % 36] for k in range(w - 1, -1, -1))


def loud(f):
    t = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', str(f), '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr
    t = t[t.rfind('Summary'):]; g = lambda k: float(re.search(k + r':\s+(-?[\d.]+)', t).group(1)); return g('I'), g('Peak')


def limit(y, top):
    """앞을 5ms 내다보는 한계 장치: 튀는 곳만 부드럽게 누른다."""
    from scipy.ndimage import maximum_filter1d, uniform_filter1d
    from scipy.signal import resample_poly
    up = np.abs(resample_poly(y, 4, 1, axis=0)).max(1); n = len(y); pk = up[:n * 4].reshape(n, 4).max(1); w = int(0.005 * SR) | 1
    g = np.minimum(1, top / np.maximum(maximum_filter1d(pk, w * 2 + 1), 1e-9))
    r = np.empty(n); k = np.exp(-1 / (0.12 * SR)); c = 1.0
    for i in range(n): c = min(g[i], 1 - (1 - c) * k); r[i] = c
    return y * uniform_filter1d(r, w)[:, None], float((g < 0.99).mean())


old = Path(sys.argv[sys.argv.index('--old') + 1]) if '--old' in sys.argv else None
was = {m[1]: m[0] for m in re.finditer(r'^\{id:"(m\d+)",.*\}(?=,?$)', js.read_text(), re.M)} if old else {}
rows = []
for s in songs:
    if s['id'] in was: shutil.copy2(old / f"{s['id']}.m4a", out); rows.append(dict(id=s['id'], line=was[s['id']])); continue
    if s['id'] not in picks: continue
    k = f"{s['id']}-{picks[s['id']]}"; y, _ = sf.read(src / f'{k}.wav', dtype='float32'); y = y.astype(np.float64); y -= y.mean(0)
    m = np.abs(y).max(1); q = np.where(m > 0.004)[0]; a, z = max(0, q[0] - int(.02 * SR)), min(len(y), q[-1] + int(.15 * SR)); y = y[a:z]
    n = int(.4 * SR); y[-n:] *= np.cos(np.linspace(0, np.pi / 2, n))[:, None]; f = int(.004 * SR); y[:f] *= np.linspace(0, 1, f)[:, None]
    tmp = out / f"{s['id']}.wav"; sf.write(tmp, y, SR, subtype='FLOAT'); I, _ = loud(tmp); y *= 10 ** ((-15 - I) / 20); y, hit = limit(y, 10 ** (-1.8 / 20)); sf.write(tmp, y, SR, subtype='PCM_24'); I2, pk = loud(tmp)
    r = P.plan(y.astype(np.float32), [t - a / SR for t in J[k]['beats'] if t > a / SR], [t - a / SR for t in J[k]['down'] if t > a / SR]); b, end = r['b'], r['end']; b[0] = max(0, b[0]); long = len(y) / SR
    E, _ = P.edge(y.mean(1))
    # 이음 자리: 좋은 것부터, 한 자리에서 많아야 셋, 멀리 가는 것과 가까이 가는 것을 고루
    J2, per = [], {}; seen = {}
    for c, i, j, _ in r['J']:
        if c > 0.85 or len(J2) >= 110: break
        far = (j - i) // (r['beat'] * 4)
        if per.get(i, 0) >= 4 or seen.get(far, 0) >= 9: continue
        d, fit = P.match(E, b[i], b[j])
        if fit < 0.35 or abs(d) > 16: continue
        per[i] = per.get(i, 0) + 1; seen[far] = seen.get(far, 0) + 1; J2.append((c, i, j, d))
    # 시작 자리: 마디 첫 박이면서 앞보다 커지거나 네 마디마다
    F = r['db']; at = lambda t0, t1: F[int(t0 * 50):max(int(t0 * 50) + 1, int(t1 * 50))].mean(); S = [0]; bar = r['beat']
    for i in range(r['first'], end - 16, bar):
        if i < 8: continue
        rise = at(b[i], b[min(i + bar, len(b) - 1)]) - at(b[i - bar], b[i]); body = at(b[i], b[i + 8]) > r['mid'] - 5
        if body and (rise > 1.0 or (i - r['first']) % (bar * 4) == 0): S.append(i)
    w = np.array([np.sqrt((x ** 2).mean()) for x in np.array_split(y.mean(1), 72)]); w = np.clip(np.round(35 * (w / np.percentile(w, 97)) ** .8), 1, 35).astype(int)
    m4a = out / f"{s['id']}.m4a"; subprocess.run(['afconvert', '-f', 'm4af', '-d', 'aac', '-b', '160000', '-s', '2', '-q', '127', str(tmp), str(m4a)], check=True)
    rows.append(dict(id=s['id'], name=s['name'], group=s['group'], say=s.get('ko') or SAY[s['name']], length=round(long, 3), bpm=round(60 / r['per']), first=int(round(b[0] * 1000)),
        beats=''.join(b36(v, 2) for v in np.diff(np.round(b * 1000).astype(int))), end=end, bar=r['beat'], one=r['first'], jumps=''.join(b36(i, 2) + b36(j, 2) + b36(min(35, round(c * 20)), 1) + b36(d + 18, 1) for c, i, j, d in sorted(J2, key=lambda v: (v[1], v[2]))),
        starts=''.join(b36(i, 2) for i in S), wave=''.join(D[v] for v in w)))
    print(k, s['name'], f"{long:.1f}초 {I:.1f}→{I2:.1f} LUFS, 누른 곳 {hit*100:.1f}%, 최고 {pk:.1f}dB, 박자 {len(b)} 끝 {end}({b[end]:.1f}초) 이음 {len(J2)} 시작 {len(S)} {m4a.stat().st_size/1e6:.1f}MB", flush=True)
    tmp.unlink() if '--keep' not in sys.argv else None
import hashlib
pack = 'v1-' + hashlib.sha256(b''.join((out / (r['id'] + '.m4a')).read_bytes() for r in rows)).hexdigest()[:10]
body = ',\n'.join(r['line'] if 'line' in r else '{' + ','.join(f'{k}:{json.dumps(v, ensure_ascii=False)}' for k, v in r.items()) + '}' for r in rows)
js.write_text("// AI로 만든 배경 음악 목록. tools/cut_music/ 의 도구가 만든다. 손으로 고치지 않는다.\n// first: 첫 박자(1/1000초), beats: 박자 사이(36진수 두 글자), end: 곡이 끝나는 박자, jumps: 이어 붙일 수 있는 자리(부터 2, 까지 2, 나쁜 정도 1, 어긋남 1), starts: 시작할 수 있는 박자, wave: 파형.\nexport const PACK=" + json.dumps(pack) + ";\nexport const SONGS=[\n" + body + "\n];\n")
print(len(rows), '곡', js.stat().st_size, 'B')
