"""고른 곡 → 편집기에 넣을 자료: 박자, 이어 붙일 수 있는 자리, 시작할 수 있는 자리, 끝나는 박자, 파형."""
import numpy as np, soundfile as sf
from scipy.signal import stft
from scipy.fft import dct

SR = 48000
AHEAD = 0.03          # 박자보다 조금 앞에서 자른다(때리는 소리가 잘리지 않게)


def features(m, b):
    """박자마다: 음 높이(12), 소리 모양(13), 크기(1), 낮은 소리(1)."""
    f, t, Z = stft(m, SR, nperseg=8192, noverlap=8192 - 2048, padded=True)
    P = np.abs(Z) ** 2
    note = 69 + 12 * np.log2(np.maximum(f, 1e-3) / 440); ok = (f > 60) & (f < 5000)
    C = np.zeros((12, P.shape[1]))
    for k in range(12):
        w = np.exp(-0.5 * ((((note - 60 - k) + 6) % 12 - 6) / 0.35) ** 2) * ok
        C[k] = (np.sqrt(P) * w[:, None]).sum(0)
    mel = np.linspace(0, 2595 * np.log10(1 + 16000 / 700), 42); hz = 700 * (10 ** (mel / 2595) - 1)
    B = np.stack([np.interp(f, [hz[i], hz[i + 1], hz[i + 2]], [0, 1, 0]) for i in range(40)]) @ P
    M = dct(np.log(B + 1e-8), axis=0, norm='ortho')[:14]
    L = 10 * np.log10(P.sum(0) + 1e-8); W = 10 * np.log10(P[f < 160].sum(0) + 1e-8)
    out = []
    for i in range(len(b)):
        a, z = b[i], b[i + 1] if i + 1 < len(b) else b[i] + np.median(np.diff(b))
        s = (t >= a) & (t < z)
        if not s.any(): s = np.zeros_like(t, bool); s[np.abs(t - a).argmin()] = True
        c = C[:, s].mean(1); c = c / (np.linalg.norm(c) + 1e-9)
        out.append(np.concatenate([c * 3, M[1:, s].mean(1) * 0.35, [L[s].mean() * 0.25], [W[s].mean() * 0.12]]))
    return np.array(out)


def smooth(b, w=8):
    """찾은 박자는 20ms 단위라 거칠다. 앞뒤 여덟 박을 지나는 직선으로 고른다."""
    k = np.arange(len(b)); out = b.copy()
    for i in k:
        a, z = max(0, i - w), min(len(b), i + w + 1); c = np.polyfit(k[a:z] - i, b[a:z], 1); out[i] = c[1]
    return out


def edge(m):
    """1ms마다 새로 울리는 소리의 세기(세 높이로 나누어)."""
    f, t, Z = stft(m, SR, nperseg=512, noverlap=512 - 48, padded=True); A = np.log1p(200 * np.abs(Z))
    E = np.stack([A[(f >= lo) & (f < hi)].mean(0) for lo, hi in ((0, 250), (250, 2500), (2500, 16000))])
    return np.maximum(0, E[:, 4:] - E[:, :-4]), 4 / 2      # 두 값 사이의 가운데


def match(E, ta, tb, wide=1100, most=17):
    """ta 둘레와 tb 둘레가 가장 잘 겹치는 어긋남(ms)."""
    a, z = int(ta * 1000), int(tb * 1000); lo = min(wide, a - most - 1, z - most - 1); hi = min(wide, E.shape[1] - a - most - 1, E.shape[1] - z - most - 1)
    if lo < 200 or hi < 200: return 0, 0.0
    A = E[:, a - lo:a + hi]; A = A - A.mean(1, keepdims=True); best = (0, -1.0)
    for d in range(-most, most + 1):
        B = E[:, z - lo + d:z + hi + d]; B = B - B.mean(1, keepdims=True); c = float((A * B).sum() / (np.sqrt((A * A).sum() * (B * B).sum()) + 1e-9))
        if c > best[1]: best = (d, c)
    return best


def plan(y, beats, down):
    m = y.mean(1); long = len(m) / SR
    b = np.array([x for x in beats if x < long - 0.05]); per = np.median(np.diff(b))
    # 빠진 박자를 채우고 앞뒤로 이어 준다
    l = [b[0]]
    for x in b[1:]:
        n = max(1, int(round((x - l[-1]) / per)))
        if (x - l[-1]) < per * 0.55: continue
        l += [l[-1] + (x - l[-1]) * k / n for k in range(1, n + 1)]
    while l[0] - per > 0.02: l.insert(0, l[0] - per)
    w = SR // 50; r = np.sqrt((m[:len(m) // w * w].reshape(-1, w) ** 2).mean(1)); db = 20 * np.log10(r + 1e-7); mid = np.percentile(db, 60)
    while l[-1] + per < long - 0.3: l.append(l[-1] + per)
    b = smooth(np.array(l)); per = float(np.median(np.diff(b))); d = np.array(down)
    beat = 4 if len(d) < 3 else int(np.clip(round(np.median(np.diff(d)) / per), 2, 6))
    # 마디 첫 박: 찾은 첫 박들이 가장 많이 놓인 자리
    near = np.array([np.abs(b - x).argmin() for x in d]) if len(d) else np.array([0])
    first = int(np.bincount(near % beat, minlength=beat).argmax())
    # 마지막으로 크게 울리는 박자 = 곡이 끝나는 자리
    flux = np.maximum(0, np.diff(r, prepend=0)); hits = np.where((flux > np.percentile(flux, 96)) & (db > mid - 14))[0]
    end = int(np.abs(b - hits[-1] / 50).argmin()) if len(hits) else len(b) - 1
    F = features(m, b); n = end + 1
    sd = F.std(0) + 1e-6
    G = F / np.sqrt(len(sd))
    D = np.sqrt(((G[:, None] - G[None]) ** 2).sum(-1))
    usual = np.median(D[np.triu_indices(n, 4)])
    # i 앞까지 듣다가 j부터 이어 듣는다: 앞 네 박과 뒤 네 박이 모두 닮아야 한다
    J = []
    for i in range(4, n):
        for j in range(4, n - 4):
            if i == j or (i - j) % beat or abs(i - j) < beat * 2: continue
            back = np.mean([D[i - k, j - k] * w for k, w in ((1, 1.6), (2, 1.0), (3, .7), (4, .5))])
            front = np.mean([D[min(i + k, len(b) - 1), min(j + k, len(b) - 1)] * w for k, w in ((0, 1.6), (1, 1.0), (2, .7), (3, .5))])
            J.append(((back + front) / 2 / usual + (0 if (i - first) % beat == 0 else 0.12), i, j))
    J.sort(); J = [(c, i, j, 0) for c, i, j in J]; return dict(b=b, beat=beat, first=first, end=end, J=J, per=per, mid=mid, db=db, usual=usual)
