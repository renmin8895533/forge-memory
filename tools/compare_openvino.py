"""Offline CPU comparison. Run in an isolated container with OpenVINO installed."""

import gc
import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np
from tokenizers import Tokenizer


def measure(run, inputs):
    start = perf_counter()
    out = run(inputs)[:, 0, :].copy().astype("float32")
    first = perf_counter() - start
    durations = []
    for _ in range(3):
        t = perf_counter()
        run(inputs)
        durations.append(perf_counter() - t)
    assert out.shape == (len(next(iter(inputs.values()))), 1024)
    return out / np.linalg.norm(out, axis=1, keepdims=True), dict(
        warm_ms=round(median(durations) * 1000, 1), first_ms=round(first * 1000, 1)
    )


def main():
    import onnxruntime as ort
    import openvino as ov

    root = Path(os.environ["BGE_DIR"])
    path = str(root / "model_int8.onnx")
    threads = int(os.getenv("BGE_THREADS", "2"))
    tok = Tokenizer.from_file(str(root / "tokenizer.json"))
    tok.enable_padding(pad_id=1, pad_token="<pad>")
    lines = [
        "远处的灯塔",
        "雨夜里是谁替他关上了门？",
        "北风撕扯着白帆，船渐渐驶离小岛。",
        "新线索藏在账簿里。",
    ]
    lines += [line * 3 for line in lines]
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(path, opts, providers=["CPUExecutionProvider"])
    fields = {
        "input_ids": "ids",
        "attention_mask": "attention_mask",
        "token_type_ids": "type_ids",
    }
    batches = []
    baseline = []
    for n in (1, 8):
        rows = tok.encode_batch(lines[:n])
        data = {
            x.name: np.array([getattr(r, fields[x.name]) for r in rows], dtype=np.int64)
            for x in session.get_inputs()
        }
        batches.append(data)
        vecs, stats = measure(lambda d, runner=session: runner.run(None, d)[0], data)
        baseline.append(vecs)
        print(json.dumps(dict(runtime=ort.__version__, batch=n, **stats)), flush=True)
    del session
    gc.collect()
    engine = ov.Core().compile_model(
        path,
        "CPU",
        {
            "INFERENCE_NUM_THREADS": threads,
            "NUM_STREAMS": 1,
            "PERFORMANCE_HINT": "LATENCY",
        },
    )
    for expected, data in zip(baseline, batches, strict=True):
        vecs, stats = measure(lambda d: engine(d)[0], data)
        cos = (expected * vecs).sum(axis=1)
        assert np.isfinite(cos).all()
        print(
            json.dumps(
                dict(
                    openvino=ov.__version__,
                    batch=len(expected),
                    min_cosine=float(cos.min()),
                    **stats,
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
