"""만든 음악 재기: 크기, 빈 곳, 튐, 높은 소리, 빠르기, 끝맺음.   python -I check.py songs.json DIR [name …]"""
import json, subprocess, sys, re
from pathlib import Path
import numpy as np, soundfile as sf
from scipy.signal import stft

songs, d, only = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2]), sys.argv[3:]


def loud(f):
    t = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', str(f), '-af', 'ebur128=peak=true', '-f', 'null', '-'],
                       capture_output=True, text=True).stderr
    t = t[t.rfind('Summary'):]
    g = lambda k: float(re.search(k + r':\s+(-?[\d.]+|-inf)', t).group(1))
    return g('I'), g('LRA'), g('Peak')


def onset(x, sr, hop=512):
    _, _, Z = stft(x, sr, nperseg=2048, noverlap=2048 - hop, boundary=None)
    M = np.log1p(100 * np.abs(Z))
    o = np.maximum(0, np.diff(M, axis=1)).sum(0)
    o = o - np.convolve(o, np.ones(43) / 43, 'same')
    return np.maximum(o, 0), sr / hop


def tempo(o, fps, want):
    """원하는 빠르기 근처(±6%)에서 가장 센 빠르기와, 전체에서 가장 센 빠르기."""
    o = o - o.mean()
    n = 1 << int(np.ceil(np.log2(len(o) * 2)))
    a = np.fft.irfft(np.abs(np.fft.rfft(o, n)) ** 2)[:len(o)]
    a /= a[0] + 1e-9
    def s(b):
        p = 60 / b * fps
        return sum(np.interp(p * k, np.arange(len(a)), a) for k in (1, 2, 4, 8)) / 4
    g = np.arange(55, 190, 0.1); v = np.array([s(b) for b in g])
    near = np.abs(g - want) < want * 0.06
    return g[near][v[near].argmax()], v[near].max(), g[v.argmax()], v.max()


for s in songs:
    if only and s['id'] not in only: continue
    for seed in s['seeds']:
        f = d / f"{s['id']}-{seed}.wav"
        if not f.exists(): continue
        y, sr = sf.read(f, dtype='float32'); m = y.mean(1)
        I, lra, pk = loud(f)
        w = sr // 10; e = 20 * np.log10(np.sqrt((m[:len(m) // w * w].reshape(-1, w) ** 2).mean(1)) + 1e-7)
        on = np.where(e > I - 25)[0]
        hole = 0; run = 0
        for v in e[on[0]:on[-1]]:
            run = run + 1 if v < I - 25 else 0; hole = max(hole, run)
        _, _, Z = stft(m, sr, nperseg=4096); P = (np.abs(Z) ** 2).mean(1); hz = np.linspace(0, sr / 2, len(P))
        c = np.cumsum(P[::-1])[::-1]; top = hz[np.where(P > P.max() * 1e-7)[0][-1]]
        side = np.sqrt(((y[:, 0] - y[:, 1]) ** 2).mean()) / (np.sqrt((m ** 2).mean()) * 2 + 1e-9)
        o, fps = onset(m, sr); b, bs, g, gs = tempo(o, fps, s['bpm'])
        clip = int((np.abs(y) >= 0.999).sum())
        tail = e[-10:].mean() - np.median(e)
        print(f"{f.stem:14} {len(m)/sr:5.0f}s  I {I:6.1f} LRA {lra:4.1f} TP {pk:5.1f} 넘침 {clip:6d} | 시작 {on[0]/10:.1f} 끝 {on[-1]/10:.1f} 빈곳 {hole/10:.1f}s 꼬리 {tail:6.1f}dB | 높은소리 {top/1000:4.1f}k 넓이 {side:.2f} | 원한 {s['bpm']} 근처 {b:.1f}({bs:.2f}) 전체 {g:.1f}({gs:.2f})")
