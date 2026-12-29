"""후보마다 사람이 들었을 때의 점수를 짐작한다: 즐거움 CE, 쓸모 CU, 소리의 질 PQ, 복잡함 PC (1~10).
Meta Audiobox Aesthetics(CC-BY 4.0). 고르는 데만 쓰고, 듣는 일을 대신하지는 못한다.
    python -I taste.py DIR taste.json [이름 …]"""
import json, os, sys, time, warnings
from pathlib import Path
import numpy as np, soundfile as sf, torch, soxr
warnings.filterwarnings('ignore')
LAB = Path(os.environ.get('CUT_MUSIC_LAB', Path(__file__).resolve().parents[1]))
sys.path.append(str(LAB / 'taste-code'))
from audiobox_aesthetics.model.aes import AesMultiOutput

d, to, only = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
torch.set_num_threads(4)
net = AesMultiOutput.from_pretrained(str(LAB / 'taste')).float().eval(); T = net.target_transform
done = json.loads(to.read_text()) if to.exists() else {}
for f in sorted(d.glob('m*-*.wav')):
    k = f.stem
    if k in done or (only and k not in only and k.split('-')[0] not in only): continue
    t = time.time(); y, sr = sf.read(f, dtype='float32'); y = soxr.resample(y.mean(1), sr, 16000); n = 160000; out = {a: [] for a in T}
    for a in range(0, len(y) - n // 2, n * 2):          # 스무 초마다 열 초씩
        x = torch.from_numpy(np.pad(y[a:a + n], (0, max(0, n - len(y[a:a + n])))))[None, None]
        with torch.inference_mode(): p = net({'wav': x, 'mask': torch.ones_like(x, dtype=torch.bool)})
        for q in T: out[q].append(float(p[q].flatten()[0]) * T[q]['std'] + T[q]['mean'])
    done[k] = {q: round(float(np.mean(v)), 2) for q, v in out.items()} | {'low': round(float(min(out['CE'])), 2)}; to.write_text(json.dumps(done))
    print(k, done[k], f'{time.time() - t:.0f}초', flush=True)
