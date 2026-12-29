"""CUT 웹판 "글을 목소리로"가 쓰는 파일을 만든다.

Supertonic 3(글을 목소리로 바꾸는 모델, Supertone)의 원본은 398 MB라 브라우저에서 받기에는 크다.
무게(weight)를 32비트에서 8비트로 줄여 117 MB로 만들고, 목소리 열 가지와 글자 표를 한 파일로 묶는다.
만든 폴더는 저장소에 넣지 않고 서버의 media/cut-voice/<이름>/ 에 둔다(이름은 js/voice-worker.js의 PACK).

    pip install onnx numpy
    python tools/cut_voice_pack.py 원본폴더 만들폴더

원본폴더: huggingface.co/Supertone/supertonic-3 (3cadd1ee6394adea1bd021217a0e650ede09a323)의
onnx/ 와 voice_styles/, LICENSE. 끝나면 js/voice-worker.js의 FILES에 넣을 크기와 SHA-256을 적어 준다.
"""

import collections
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

BLOCK = 32      # 무게 32개마다 크기(scale)와 영점(zero point) 하나
SMALL = 4096    # 이보다 작은 표는 그대로 둔다
VOICES = ["F1", "F2", "F3", "F4", "F5", "M1", "M2", "M3", "M4", "M5"]
CHANGED = ("Changed by ABCHICKEND: the weights were reduced from 32-bit to 8-bit numbers (MatMulNBits, block size 32). "
           "Original: Supertonic 3 by Supertone, https://huggingface.co/Supertone/supertonic-3, BigScience Open RAIL-M License.")


def blocks(w):
    """[N, K] 무게 → 8비트 값, 크기, 영점 (ONNX Runtime의 MatMulNBits가 읽는 모양)."""
    n, k = w.shape
    x = np.pad(w, ((0, 0), (0, -k % BLOCK))).reshape(n, -1, BLOCK)
    low, high = np.minimum(x.min(2, keepdims=True), 0), np.maximum(x.max(2, keepdims=True), 0)
    scale = (high - low) / 255
    scale[scale == 0] = 1
    zero = np.clip(np.round(-low / scale), 0, 255)
    return (np.clip(np.round(x / scale) + zero, 0, 255).astype(np.uint8),
            scale[:, :, 0].astype(np.float32), zero[:, :, 0].astype(np.uint8))


def rows(w):
    """첫째 축마다 크기 하나인 int8."""
    flat = np.abs(w).reshape(len(w), -1).max(1).reshape((-1,) + (1,) * (w.ndim - 1)) / 127
    flat[flat == 0] = 1
    return np.round(w / flat).astype(np.int8), flat.astype(np.float32)


def shrink(model):
    g, weights = model.graph, {t.name: t for t in model.graph.initializer}
    nodes, added = [], []

    def number(name):
        t = weights.get(name)
        return numpy_helper.to_array(t) if t is not None and t.data_type == TensorProto.FLOAT else None

    def low_bits(key, a, w, out, bias=None):
        b, scale, zero = blocks(w)
        added.extend(numpy_helper.from_array(v, key + e) for v, e in ((b, "_B"), (scale, "_s"), (zero, "_z")))
        return helper.make_node("MatMulNBits", [a, key + "_B", key + "_s", key + "_z"] + (["", bias] if bias else []), [out],
                                name=key + "_q", domain="com.microsoft", K=w.shape[1], N=w.shape[0], bits=8, block_size=BLOCK)

    for n in g.node:
        at = {a.name: helper.get_attribute_value(a) for a in n.attribute}
        w = number(n.input[1]) if len(n.input) > 1 else None
        out = n.output[0] if n.output else ""
        if n.op_type == "Conv" and w is not None and w.ndim == 3 and w.shape[2] == 1 and at.get("group", 1) == 1 and w.size >= SMALL:
            # 길이가 1인 Conv는 곱셈(MatMul)과 같다.
            nodes += [helper.make_node("Transpose", [n.input[0]], [out + "_ti"], name=out + "_ti", perm=[0, 2, 1]),
                      low_bits(out, out + "_ti", w[:, :, 0], out + "_to", n.input[2] if len(n.input) > 2 else None),
                      helper.make_node("Transpose", [out + "_to"], [out], name=out + "_t", perm=[0, 2, 1])]
        elif n.op_type == "Conv" and w is not None and w.size >= 200_000:
            q, scale = rows(w)      # 모델을 열 때 한 번 실수로 되돌린다.
            added += [numpy_helper.from_array(q, out + "_B"), numpy_helper.from_array(scale, out + "_s")]
            nodes += [helper.make_node("Cast", [out + "_B"], [out + "_c"], name=out + "_c", to=TensorProto.FLOAT),
                      helper.make_node("Mul", [out + "_c", out + "_s"], [out + "_w"], name=out + "_w")]
            n.input[1] = out + "_w"
            nodes.append(n)
        elif n.op_type == "MatMul" and w is not None and w.ndim == 2 and w.size >= SMALL:
            nodes.append(low_bits(out, n.input[0], w.T, out))
        elif n.op_type == "Gather" and number(n.input[0]) is not None and number(n.input[0]).ndim == 2 and at.get("axis", 0) == 0:
            q, scale = rows(number(n.input[0]))
            added += [numpy_helper.from_array(q, out + "_B"), numpy_helper.from_array(scale, out + "_s")]
            nodes += [helper.make_node("Gather", [out + "_B", n.input[1]], [out + "_g"], name=out + "_g", axis=0),
                      helper.make_node("Cast", [out + "_g"], [out + "_c"], name=out + "_c", to=TensorProto.FLOAT),
                      helper.make_node("Gather", [out + "_s", n.input[1]], [out + "_h"], name=out + "_h", axis=0),
                      helper.make_node("Mul", [out + "_c", out + "_h"], [out], name=out + "_m")]
        else:
            nodes.append(n)
    used = {name for n in nodes for name in n.input}
    kept = [t for t in g.initializer if t.name in used]
    del g.node[:]
    g.node.extend(nodes)
    del g.initializer[:]
    g.initializer.extend(kept + added)
    if not any(o.domain == "com.microsoft" for o in model.opset_import):
        model.opset_import.append(helper.make_opsetid("com.microsoft", 1))
    model.doc_string = CHANGED
    return model


def front(src):
    """글자 표(int16 65,536개)와 목소리 열 가지(실수 12,800 + 128개씩)."""
    table = np.array(json.loads((src / "onnx" / "unicode_indexer.json").read_text()), dtype=np.int16)
    assert table.shape == (65536,)
    parts = [table.astype("<i2").tobytes()]
    for v in VOICES:
        d = json.loads((src / "voice_styles" / f"{v}.json").read_text())
        for key, dims in (("style_ttl", [1, 50, 256]), ("style_dp", [1, 8, 16])):
            assert d[key]["dims"] == dims
            parts.append(np.array(d[key]["data"], dtype="<f4").tobytes())
    return b"".join(parts)


def main(src, out):
    src, out = Path(src), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    cfg = json.loads((src / "onnx" / "tts.json").read_text())
    assert (cfg["ae"]["sample_rate"], cfg["ae"]["base_chunk_size"], cfg["ttl"]["chunk_compress_factor"], cfg["ttl"]["latent_dim"]) == (44100, 512, 6, 24)
    (out / "front.bin").write_bytes(front(src))
    for name in ("duration_predictor", "text_encoder", "vector_estimator", "vocoder"):
        onnx.save(shrink(onnx.load(src / "onnx" / f"{name}.onnx")), out / f"{name}.onnx")
    (out / "LICENSE.txt").write_bytes((src / "LICENSE").read_bytes())
    (out / "NOTICE.txt").write_text(CHANGED + "\nfront.bin holds the letter table (unicode_indexer.json) and the ten preset voices (voice_styles/*.json) of the original.\n"
                                    "Use of these files is subject to paragraph 5 and Attachment A of the licence (LICENSE.txt).\n")
    whole = hashlib.sha256()
    for name in ("front.bin", "duration_predictor.onnx", "text_encoder.onnx", "vector_estimator.onnx", "vocoder.onnx"):
        b = (out / name).read_bytes()
        whole.update(b)
        print(f'  ["{name}", {len(b)}, "{hashlib.sha256(b).hexdigest()}"],')
    print("PACK", "s3-" + whole.hexdigest()[:10])


if __name__ == "__main__":
    main(*sys.argv[1:3])
