"""후보마다: 글과 맞는 정도, 사람 목소리가 섞였는지, 음질, 빠르기, 끝맺음, 박자·마디.
    python -I judge.py songs.json DIR judge.json"""
import json, os, sys, time, warnings
from pathlib import Path
import numpy as np, soundfile as sf, torch, soxr
warnings.filterwarnings('ignore')
from transformers import ClapModel, ClapProcessor
from beat_this.inference import Audio2Beats

LAB = Path(os.environ.get('CUT_MUSIC_LAB', '.')).resolve()
C = str(LAB / 'clap')
songs, d, to = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2]), Path(sys.argv[3])
done = json.loads(to.read_text()) if to.exists() else {}
dev = 'mps'
clap = ClapModel.from_pretrained(C, dtype=torch.float32).eval().to(dev); proc = ClapProcessor.from_pretrained(C)
beat = Audio2Beats(checkpoint_path=str(LAB / 'beat.ckpt') if (LAB / 'beat.ckpt').exists() else 'final0', device='cpu', dbn=False)


def words(l):
    with torch.inference_mode():
        x = proc(text=l, return_tensors='pt', padding=True).to(dev)
        return torch.nn.functional.normalize(clap.get_text_features(**x), dim=-1).cpu().numpy()


PAIR = words(['instrumental music without any singing', 'a song with a singer, human vocals and lyrics', 'choir singing',
              'high quality professional studio music production', 'distorted noisy low quality recording with glitches'])
OWN = {s['id']: words([s['say'].split(', clean professional')[0]])[0] for s in songs}
ALL = np.stack([OWN[s['id']] for s in songs])


def ears(y):
    n = 480000; l = [y[i:i + n] for i in range(0, len(y) - n // 2, n)]
    out = []
    for i in range(0, len(l), 6):
        with torch.inference_mode():
            x = proc(audios=[np.pad(v, (0, n - len(v))) for v in l[i:i + 6]], sampling_rate=48000, return_tensors='pt').to(dev)
            out.append(torch.nn.functional.normalize(clap.get_audio_features(**x), dim=-1).cpu().numpy())
    return np.concatenate(out)


soft = lambda a, k: np.exp(a * 30 - (a * 30).max(-1, keepdims=True)) / np.exp(a * 30 - (a * 30).max(-1, keepdims=True)).sum(-1, keepdims=True)
for i, s in enumerate(songs):
    for seed in s['seeds']:
        k, f = f"{s['id']}-{seed}", d / f"{s['id']}-{seed}.wav"
        if k in done or not f.exists(): continue
        t = time.time(); y, sr = sf.read(f, dtype='float32'); m = y.mean(1); m = m / (np.abs(m).max() + 1e-9)
        e = ears(m); a = e.mean(0); a /= np.linalg.norm(a); sim = ALL @ a
        v = soft(e @ PAIR[:3].T, 3); q = soft(e @ PAIR[3:].T, 2)
        with torch.inference_mode(): b, down = beat(m, sr)
        w = sr // 10; r = 20 * np.log10(np.sqrt((y[:len(y) // w * w].mean(1).reshape(-1, w) ** 2).mean(1)) + 1e-7); mid = np.median(r)
        gap = np.diff(b); per = float(np.median(gap)) if len(gap) else 0
        done[k] = dict(fit=round(float(sim[i]), 3), rank=int((sim > sim[i]).sum()) + 1, voice=round(float(v[:, 1:].sum(1).max()), 2), voice_mean=round(float(v[:, 1:].sum(1).mean()), 2),
                       fine=round(float(q[:, 0].mean()), 2), bpm=round(60 / per, 1) if per else 0, want=s['bpm'], steady=round(float((np.abs(gap - per) < 0.03).mean()), 2) if per else 0,
                       bars=len(down), tail=round(float(r[-8:].mean() - mid), 1), head=round(float((r > mid - 20).argmax() / 10), 1), stop=round(float(np.where(r > mid - 12)[0][-1] / 10), 1),
                       over=round(float((np.abs(y) > 1).mean() * 100), 3), beats=[round(float(x), 3) for x in b], down=[round(float(x), 3) for x in down])
        to.write_text(json.dumps(done))
        z = done[k]; print(k, s.get('name',''), {x: z[x] for x in z if x not in ('beats', 'down')}, f'{time.time() - t:.0f}초', flush=True)
