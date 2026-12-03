"""CPU reranking of candidate saved items. All inputs stay on the laptop."""
from functools import lru_cache
import os
from pathlib import Path
from desktop_paths import data_root

@lru_cache(maxsize=1)
def engine():
    import onnxruntime as ort
    from tokenizers import Tokenizer
    root = data_root() / "PipInference" / "search-ranker"
    for file in ("tokenizer.json", "model_quint8_avx2.onnx"):
        if not (root / file).is_file():
            raise FileNotFoundError(file)
    tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=160)
    tokenizer.enable_padding()
    options = ort.SessionOptions()
    options.intra_op_num_threads = min(4, os.cpu_count() or 1)
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session = ort.InferenceSession(str(root / "model_quint8_avx2.onnx"), options, providers=["CPUExecutionProvider"])
    return tokenizer, session

def rerank(query, ids, rows):
    from retrieval import document
    import numpy as np
    tokenizer, session = engine()
    pairs = []
    for ident in ids:
        row = rows[ident]
        passage = (row["source"] + "\n" + row["note"]).strip() if row["kind"] == "Note" else document(row)
        pairs.append((query[:1600], passage[:4800]))
    encodings = tokenizer.encode_batch(pairs)
    attributes = {"input_ids": "ids", "attention_mask": "attention_mask", "token_type_ids": "type_ids"}
    inputs = {item.name: np.asarray([getattr(e, attributes[item.name]) for e in encodings], dtype=np.int64)
              for item in session.get_inputs()}
    logits = session.run(None, inputs)[0].reshape(-1)
    return [ids[i] for i in np.argsort(-logits, kind="stable")]
