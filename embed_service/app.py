# -*- coding: utf-8 -*-
"""本地嵌入服务：OpenAI 兼容 /v1/embeddings（ONNX 推理 bge-small-zh-v1.5）"""
import os
import time

import numpy as np
import onnxruntime as ort
from flask import Flask, jsonify, request
from tokenizers import Tokenizer

MODEL_ID = os.getenv("EMBED_MODEL", "BAAI/bge-small-zh-v1.5")
MODEL_DIR = os.getenv("EMBED_DIR", "/models")
MAX_LEN = 512

app = Flask(__name__)

_tokenizer = Tokenizer.from_file(os.path.join(MODEL_DIR, "tokenizer.json"))
_tokenizer.enable_truncation(max_length=MAX_LEN)
_tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

_session = ort.InferenceSession(
    os.path.join(MODEL_DIR, "model.onnx"), providers=["CPUExecutionProvider"]
)
_input_names = {i.name for i in _session.get_inputs()}
DIM = 0


def encode(texts):
    """CLS 池化 + L2 归一化，输出句向量"""
    encs = _tokenizer.encode_batch(texts)
    feeds = {
        "input_ids": np.array([e.ids for e in encs], dtype=np.int64),
        "attention_mask": np.array([e.attention_mask for e in encs], dtype=np.int64),
    }
    if "token_type_ids" in _input_names:
        feeds["token_type_ids"] = np.array([e.type_ids for e in encs], dtype=np.int64)
    hidden = _session.run(None, feeds)[0]
    vecs = hidden[:, 0, :]
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (vecs / norms).astype(np.float32)


DIM = encode(["维度探测"]).shape[1]


@app.route("/health")
def health():
    return jsonify({"status": "ok", "model": MODEL_ID, "dim": DIM})


@app.route("/v1/models")
def models():
    return jsonify({
        "object": "list",
        "data": [{"id": MODEL_ID, "object": "model", "created": int(time.time()), "owned_by": "local"}],
    })


@app.route("/v1/embeddings", methods=["POST"])
def embeddings():
    data = request.get_json(force=True, silent=True) or {}
    texts = data.get("input", "")
    if isinstance(texts, str):
        texts = [texts]
    texts = [t if isinstance(t, str) else str(t) for t in texts]
    if not texts:
        return jsonify({"error": {"message": "input is empty"}}), 400
    vecs = encode(texts)
    tokens = sum(len(t) for t in texts)
    return jsonify({
        "object": "list",
        "data": [
            {"object": "embedding", "index": i, "embedding": [float(x) for x in v]}
            for i, v in enumerate(vecs)
        ],
        "model": data.get("model", MODEL_ID),
        "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
    })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, threaded=True)
