"""CUT 배경 음악 만들기: 글 → 조건 → 음악 → 소리.

한 번에 다 올리지 않고 세 단계로 나눈다 (16GB Mac).
    python -I make.py songs.json OUT cond|music|sound|all [name …]
"""
import gc, json, os, sys, time
from pathlib import Path

LAB = Path(os.environ.get('CUT_MUSIC_LAB', '.')).resolve()
CKPT = LAB / 'checkpoints'
sys.path.insert(0, str(LAB / 'repo'))
os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', TOKENIZERS_PARALLELISM='false')

import numpy as np



def spare():
    """Mac이 버거우면 쉰다: 빈 메모리 비율과 가상 메모리, 빈 디스크를 보고 기다린다."""
    import re, shutil, subprocess
    while True:
        free = int(re.search(r'(\d+)%', subprocess.run(['memory_pressure', '-Q'], capture_output=True, text=True).stdout.splitlines()[-1]).group(1))
        swap = float(re.search(r'used = ([\d.]+)M', subprocess.run(['sysctl', 'vm.swapusage'], capture_output=True, text=True).stdout).group(1))
        disk = shutil.disk_usage('/').free / 1e9
        if free >= 12 and swap < 7000 and disk > 12: return
        say(f'쉬는 중: 빈 메모리 {free}% 가상 메모리 {swap:.0f}MB 빈 디스크 {disk:.0f}GB'); time.sleep(60)


FPS = 25                    # 소리 틀은 1초에 25칸
RATE = 48000


def say(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def config():
    from acestep.models.turbo.configuration_acestep_v15 import AceStepConfig
    c = AceStepConfig(**json.loads((CKPT / 'acestep-v15-turbo/config.json').read_text()))
    c._attn_implementation = 'sdpa'
    return c


def silence():
    import torch
    s = torch.load(CKPT / 'acestep-v15-turbo/silence_latent.pt', weights_only=True, map_location='cpu')
    return s.transpose(1, 2).float()          # [1, T, 64]


def cond(songs, out):
    import torch
    from safetensors import safe_open
    from transformers import AutoModel, AutoTokenizer
    from acestep.constants import DEFAULT_DIT_INSTRUCTION, SFT_GEN_PROMPT
    from acestep.models.turbo.modeling_acestep_v15_turbo import AceStepConditionEncoder
    torch.set_num_threads(4)
    songs = [s for s in songs if not (out / f"{s['id']}.cond.npy").exists()]
    if not songs: return
    tok = AutoTokenizer.from_pretrained(CKPT / 'Qwen3-Embedding-0.6B')
    enc = AutoModel.from_pretrained(CKPT / 'Qwen3-Embedding-0.6B', dtype=torch.float32).eval()
    lyric = '# Languages\nunknown\n\n# Lyric\n[Instrumental]<|endoftext|>'
    hold = {}
    with torch.inference_mode():
        for s in songs:
            meta = (f"- bpm: {s['bpm']}\n- timesignature: {s.get('beat', 4)}\n"
                    f"- keyscale: {s['key']}\n- duration: {int(s['len'])} seconds\n")
            text = SFT_GEN_PROMPT.format(DEFAULT_DIT_INSTRUCTION, s['say'], meta)
            t = tok(text, truncation=True, max_length=256, return_tensors='pt')
            l = tok(lyric, truncation=True, max_length=2048, return_tensors='pt')
            hold[s['id']] = (enc(input_ids=t.input_ids).last_hidden_state, enc.embed_tokens(l.input_ids),
                             t.input_ids.shape[1], l.input_ids.shape[1])
    del enc; gc.collect()
    say('글 읽기 끝')
    c = config()
    model = AceStepConditionEncoder(c).float().eval()
    with safe_open(CKPT / 'acestep-v15-turbo/model.safetensors', 'pt') as f:
        state = {k[len('encoder.'):]: f.get_tensor(k).float() for k in f.keys() if k.startswith('encoder.')}
    miss, extra = model.load_state_dict(state, strict=False)
    miss = [m for m in miss if 'rotary' not in m]
    assert not miss and not extra, (miss, extra)
    del state
    quiet = silence()
    with torch.inference_mode():
        for s in songs:
            th, lh, tn, ln = hold[s['id']]
            h, mask = model(
                text_hidden_states=th, text_attention_mask=torch.ones(1, tn, dtype=torch.bool),
                lyric_hidden_states=lh, lyric_attention_mask=torch.ones(1, ln, dtype=torch.bool),
                refer_audio_acoustic_hidden_states_packed=quiet[:, :750, :],
                refer_audio_order_mask=torch.zeros(1, dtype=torch.long))
            np.save(out / f"{s['id']}.cond.npy", h.numpy())
            say('조건', s['id'], h.shape, 'mask', int(mask.sum()))


def music(songs, out):
    import mlx.core as mx
    mx.set_memory_limit(int(6e9)); mx.set_cache_limit(int(5e8))
    from acestep.models.mlx.dit_model import MLXDiTDecoder
    from acestep.models.mlx.dit_generate import mlx_generate_diffusion
    c = config()
    net = MLXDiTDecoder.from_config(c)
    raw = mx.load(str(CKPT / 'acestep-v15-turbo/model.safetensors'))
    w = []
    for k, v in raw.items():
        if not k.startswith('decoder.') or 'rotary_emb' in k:
            continue
        k = k[len('decoder.'):]
        if k.startswith('proj_in.1.'):
            k = k.replace('proj_in.1.', 'proj_in.')
            if k.endswith('.weight'): v = v.swapaxes(1, 2)
        elif k.startswith('proj_out.1.'):
            k = k.replace('proj_out.1.', 'proj_out.')
            if k.endswith('.weight'): v = v.transpose(1, 2, 0)
        w.append((k, v.astype(mx.float16)))
    net.load_weights(w)
    del raw, w
    mx.eval(net.parameters())
    net.materialize_static_buffers()
    say('음악 모델', round(mx.get_active_memory() / 1e9, 2), 'GB')
    quiet = silence().numpy()
    for s in songs:
        for seed in s['seeds']:
            to = out / f"{s['id']}-{seed}.lat.npy"
            if to.exists():
                continue
            spare(); n = int(s['len'] * FPS)
            q = np.tile(quiet, (1, n // quiet.shape[1] + 1, 1))[:, :n, :]
            ctx = np.concatenate([q, np.ones_like(q)], axis=-1).astype(np.float16)
            enc = np.load(out / f"{s['id']}.cond.npy").astype(np.float16)
            t = time.time()
            r = mlx_generate_diffusion(net, enc, ctx, (1, n, 64), seed=seed, shift=3.0,
                                       infer_steps=s.get('steps', 8), disable_tqdm=True)
            x = r['target_latents'].astype(np.float32)
            assert np.isfinite(x).all(), s['id']
            np.save(to, x)
            mx.clear_cache()
            say('음악', to.name, f'{time.time() - t:.0f}초', 'peak', round(mx.get_peak_memory() / 1e9, 1), 'GB')


def sound(songs, out):
    import mlx.core as mx, soundfile as sf
    mx.set_memory_limit(int(4e9)); mx.set_cache_limit(int(3e8))
    from diffusers import AutoencoderOobleck
    from acestep.models.mlx.vae_model import MLXAutoEncoderOobleck
    from acestep.models.mlx.vae_convert import convert_and_load
    pt = AutoencoderOobleck.from_pretrained(CKPT / 'vae').eval()
    net = MLXAutoEncoderOobleck.from_pytorch_config(pt)
    convert_and_load(pt, net)
    del pt; gc.collect()
    for s in songs:
        for seed in s['seeds']:
            src, to = out / f"{s['id']}-{seed}.lat.npy", out / f"{s['id']}-{seed}.wav"
            if to.exists() or not src.exists():
                continue
            spare(); z, t = mx.array(np.load(src)), time.time()
            n, step, lap, parts = z.shape[1], 192, 32, []
            for a in range(0, n, step):
                b, l, r = min(a + step, n), max(0, a - lap), min(n, a + step + lap)
                y = net.decode(z[:, l:r, :]); mx.eval(y)
                k = y.shape[1] / (r - l)
                parts.append(np.array(y[0, int(round((a - l) * k)):int(round((b - l) * k)), :].astype(mx.float32)))
                mx.clear_cache()
            y = np.concatenate(parts)
            sf.write(to, y, RATE, subtype='FLOAT')
            say('소리', to.name, y.shape, f'peak {np.abs(y).max():.2f}', f'{time.time() - t:.0f}초')


if __name__ == '__main__':
    songs, out, what, only = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2]), sys.argv[3], sys.argv[4:]
    out.mkdir(parents=True, exist_ok=True)
    songs = [s for s in songs if not only or s['id'] in only]
    for name in (['cond', 'music', 'sound'] if what == 'all' else [what]):
        # 단계마다 새 프로그램으로 돌려 메모리를 비운다
        if what == 'all':
            import subprocess
            subprocess.run([sys.executable, '-I', __file__, sys.argv[1], sys.argv[2], name, *only], check=True)
        else:
            globals()[name](songs, out)
