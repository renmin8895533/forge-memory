"""CPU-only BGE-M3 dense encoder. Weights are mounted separately."""
import os
from functools import lru_cache
from pathlib import Path
from threading import Lock

lock = Lock()


@lru_cache(maxsize=1)
def model():
    import onnxruntime as ort
    from tokenizers import Tokenizer
    root = Path(os.environ['BGE_DIR'])
    tok = Tokenizer.from_file(str(root / 'tokenizer.json'))
    tok.enable_padding(pad_id=1, pad_token='<pad>')
    tok.enable_truncation(max_length=1024)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = int(os.getenv('BGE_THREADS','2'))
    opts.inter_op_num_threads = 1
    return tok, ort.InferenceSession(str(root / 'model_int8.onnx'), opts,
                                     providers=['CPUExecutionProvider'])


def encode(texts):
    import numpy as np
    with lock:
        tok, session = model()
        rows = tok.encode_batch(texts)
        fields = {'input_ids':'ids','attention_mask':'attention_mask','token_type_ids':'type_ids'}
        feed = {x.name:np.array([getattr(r, fields[x.name]) for r in rows], dtype=np.int64)
                for x in session.get_inputs()}
        vec = session.run(None,feed)[0][:,0,:]
        lengths = np.linalg.norm(vec,axis=1,keepdims=True)
        if vec.shape != (len(texts),1024) or not np.all(np.isfinite(lengths) & (lengths>0)):
            raise ValueError('invalid BGE output')
        return (vec/lengths).tolist()
