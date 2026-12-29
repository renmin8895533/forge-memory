"""CPU-only BGE-M3 dense encoder. Weights are mounted separately."""

import os
import time
from functools import lru_cache
from pathlib import Path
from threading import Lock, Thread

lock = Lock()
_last_used = 0.0


@lru_cache(maxsize=1)
def model():
    # Finish NumPy's Python import before ONNX enters its native bindings.
    # A vector-cache loader may be importing the same module on another thread.
    from importlib import import_module
    import_module("numpy")
    import onnxruntime as ort
    from tokenizers import Tokenizer

    root = Path(os.environ["BGE_DIR"])
    tok = Tokenizer.from_file(str(root / "tokenizer.json"))
    tok.enable_padding(pad_id=1, pad_token="<pad>")
    tok.enable_truncation(max_length=1024)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = int(os.getenv("BGE_THREADS", "2"))
    opts.inter_op_num_threads = 1
    return tok, ort.InferenceSession(
        str(root / "model_int8.onnx"), opts, providers=["CPUExecutionProvider"]
    )


def loaded():
    return bool(model.cache_info().currsize)


_preparing = Lock()


def prepare():
    """Warm only the mounted encoder. Concurrent searches share the same session."""
    if not os.getenv("BGE_DIR") or loaded() or not _preparing.acquire(blocking=False):
        return False

    def warm():
        global _last_used
        try:
            with lock:
                if not loaded():
                    model()
                    _last_used = time.monotonic()
        except Exception:
            # A real search reports its own fallback; prefetch must not break it.
            return
        finally:
            _preparing.release()

    try:
        Thread(target=warm, daemon=True, name="forge-search").start()
    except RuntimeError:
        _preparing.release()
        return False
    return True


def release_if_idle(seconds):
    import ctypes
    import gc

    with lock:
        if not loaded() or not seconds or time.monotonic() - _last_used < seconds:
            return False
        model.cache_clear()
        gc.collect()
        try:
            ctypes.CDLL(None).malloc_trim(0)
        except (AttributeError, OSError):
            pass
        return True


def bucket(rows):
    """Keep paragraph ids paired with text. Use unpadded, truncated token lengths."""
    global _last_used
    with lock:
        tok, _ = model()
        try:
            return sorted(rows, key=lambda row: len(tok.encode(row[1]).ids))
        finally:
            _last_used = time.monotonic()


def encode(texts):
    return encode_array(texts).tolist()


def encode_array(texts):
    global _last_used
    with lock:
        try:
            return _infer(texts)
        finally:
            _last_used = time.monotonic()


def _infer(texts):
    import numpy as np

    tok, session = model()
    rows = tok.encode_batch(texts)
    fields = {
        "input_ids": "ids",
        "attention_mask": "attention_mask",
        "token_type_ids": "type_ids",
    }
    feed = {
        x.name: np.array([getattr(r, fields[x.name]) for r in rows], dtype=np.int64)
        for x in session.get_inputs()
    }
    vec = session.run(None, feed)[0][:, 0, :]
    lengths = np.linalg.norm(vec, axis=1, keepdims=True)
    if vec.shape != (len(texts), 1024) or not np.all(np.isfinite(lengths) & (lengths > 0)):
        raise ValueError("invalid BGE output")
    return vec / lengths
