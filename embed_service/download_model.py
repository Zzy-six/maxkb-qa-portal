# -*- coding: utf-8 -*-
"""构建期下载 ONNX 模型文件（需带 UA，hf-mirror 会拒绝默认 UA）"""
import os
import urllib.request

BASE = "https://hf-mirror.com/Xenova/bge-small-zh-v1.5/resolve/main/"
FILES = {
    "config.json": "config.json",
    "tokenizer.json": "tokenizer.json",
    "tokenizer_config.json": "tokenizer_config.json",
    "special_tokens_map.json": "special_tokens_map.json",
    "onnx/model.onnx": "model.onnx",
}
UA = "Mozilla/5.0 (X11; Linux x86_64) curl/8.5.0"

os.makedirs("/models", exist_ok=True)
for src, dst in FILES.items():
    path = os.path.join("/models", dst)
    req = urllib.request.Request(BASE + src, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as r, open(path, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    print(dst, os.path.getsize(path), flush=True)
