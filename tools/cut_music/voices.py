"""후보마다 사람 목소리(노래, 말, 합창)가 들리는지와 무슨 악기로 들리는지. AudioSet으로 배운 AST(BSD-3)로 본다.
    python -I voices.py DIR voices.json [이름 …]"""
import json, os, sys, time, warnings
from pathlib import Path
import numpy as np, soundfile as sf, torch, soxr
warnings.filterwarnings('ignore')
from transformers import ASTForAudioClassification, AutoFeatureExtractor

LAB = Path(os.environ.get('CUT_MUSIC_LAB', Path(__file__).resolve().parents[1]))
d, to, only = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
torch.set_num_threads(4)
net = ASTForAudioClassification.from_pretrained(LAB / 'tagger').eval()
ear = AutoFeatureExtractor.from_pretrained(LAB / 'tagger')
name = net.config.id2label
HUMAN = {'Speech', 'Male speech, man speaking', 'Female speech, woman speaking', 'Child speech, kid speaking', 'Conversation', 'Narration, monologue', 'Singing', 'Choir', 'Yodeling', 'Chant', 'Mantra', 'Male singing', 'Female singing',
         'Child singing', 'Synthetic singing', 'Rapping', 'Humming', 'Vocal music', 'A capella', 'Whispering', 'Shout', 'Yell', 'Screaming', 'Laughter', 'Crowd', 'Beatboxing', 'Children shouting'}
human = [i for i in name if name[i] in HUMAN]
assert len(human) > 20, len(human)
done = json.loads(to.read_text()) if to.exists() else {}
for f in sorted(d.glob('m*-*.wav')):
    k = f.stem
    if k in done or (only and k not in only and k.split('-')[0] not in only): continue
    t = time.time(); y, sr = sf.read(f, dtype='float32'); y = soxr.resample(y.mean(1), sr, 16000); y /= np.abs(y).max() + 1e-9
    n = 160000; P = []
    for a in range(0, len(y) - n // 2, n):
        x = ear(np.pad(y[a:a + n], (0, max(0, n - len(y[a:a + n])))), sampling_rate=16000, return_tensors='pt')
        with torch.inference_mode(): P.append(torch.sigmoid(net(**x).logits)[0].numpy())
    P = np.stack(P); h = P[:, human].max(1); top = P.mean(0).argsort()[::-1]
    who = human[int(P[:, human].max(0).argmax())]
    done[k] = dict(human=round(float(h.max()), 3), mean=round(float(h.mean()), 3), at=int(h.argmax()) * 10, who=name[who], tags=[(name[i], round(float(P[:, i].mean()), 2)) for i in top if name[i] not in ('Music', 'Musical instrument')][:7])
    to.write_text(json.dumps(done, ensure_ascii=False))
    z = done[k]; print(k, f"사람 {z['human']:.2f} 평균 {z['mean']:.3f} {z['at']}초 {z['who']}", '|', ', '.join(f'{a} {b}' for a, b in z['tags']), f'{time.time() - t:.0f}초', flush=True)
