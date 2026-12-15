# -*- coding: utf-8 -*-
"""轻量 OpenAI 兼容推理服务（CPU / GGUF / llama.cpp）

为 MaxKB 提供本地大模型接口，无需任何云端 API Key：
  GET  /v1/models            模型列表
  POST /v1/chat/completions  对话补全，支持 stream=true 的 SSE 流式输出
  GET  /health               健康检查

运行：python3 -m uvicorn app:app --host 0.0.0.0 --port 8100
"""
import json
import os
import time
import uuid
from typing import Any, Dict, List, Optional

from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse
from llama_cpp import Llama
from pydantic import BaseModel

MODEL_PATH = os.environ.get("MODEL_PATH", "/models/qwen1.5b-q4km.gguf")
MODEL_ALIAS = os.environ.get("MODEL_ALIAS", "qwen2.5-1.5b-instruct")
N_CTX = int(os.environ.get("N_CTX", "4096"))
N_THREADS = int(os.environ.get("N_THREADS", "4"))
CHAT_FORMAT = os.environ.get("CHAT_FORMAT", "qwen")

app = FastAPI(title="Local OpenAI-Compatible LLM")
_llm: Optional[Llama] = None


def get_llm() -> Llama:
    global _llm
    if _llm is None:
        _llm = Llama(
            model_path=MODEL_PATH,
            n_ctx=N_CTX,
            n_threads=N_THREADS,
            n_batch=512,
            chat_format=CHAT_FORMAT,
            verbose=False,
        )
    return _llm


class ChatRequest(BaseModel):
    model: str = MODEL_ALIAS
    messages: List[Dict[str, Any]]
    stream: bool = False
    temperature: float = 0.7
    top_p: float = 0.9
    max_tokens: Optional[int] = 1024


def _chunk(cid: str, model: str, content: str, finish: Optional[str] = None) -> str:
    payload = {
        "id": cid,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "delta": ({"content": content} if content else {}), "finish_reason": finish}],
    }
    return "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"


@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL_ALIAS, "n_ctx": N_CTX, "loaded": _llm is not None}


@app.get("/v1/models")
def models():
    return {
        "object": "list",
        "data": [{"id": MODEL_ALIAS, "object": "model", "created": int(time.time()), "owned_by": "local"}],
    }


def _normalize_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """兼容 OpenAI 多模态写法：把 content 为数组的消息拍平成纯文本。

    MaxKB 等平台下发时 content 可能是 [{"type":"text","text":"..."}]，
    而 llama.cpp 的聊天模板只接受字符串，不转换会导致模型收到乱码并输出无关内容。
    """
    normalized: List[Dict[str, str]] = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict) and item.get("type") in (None, "text"):
                    parts.append(str(item.get("text") or ""))
            content = "".join(parts)
        elif content is None:
            content = ""
        role = msg.get("role") or "user"
        if role == "system" and not str(content).strip():
            continue  # 空 system 会被部分模板渲染成异常前缀，直接丢弃
        normalized.append({"role": role, "content": str(content)})
    return normalized


@app.post("/v1/chat/completions")
def chat_completions(req: ChatRequest):
    llm = get_llm()
    cid = "chatcmpl-" + uuid.uuid4().hex[:24]
    try:  # 调试：记录最后一次请求，便于排查上游（MaxKB）实际下发的提示词
        with open(os.environ.get("DEBUG_REQ_FILE", "/tmp/llm_last_req.json"), "w", encoding="utf-8") as f:
            json.dump({"messages": req.messages, "stream": req.stream,
                       "max_tokens": req.max_tokens, "temperature": req.temperature}, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    kwargs = dict(
        messages=_normalize_messages(req.messages),
        temperature=req.temperature,
        top_p=req.top_p,
        max_tokens=req.max_tokens or 1024,
    )

    if req.stream:
        def gen():
            yield _chunk(cid, req.model, "")
            try:
                for part in llm.create_chat_completion(stream=True, **kwargs):
                    delta = part["choices"][0].get("delta") or {}
                    text = delta.get("content") or ""
                    if text:
                        yield _chunk(cid, req.model, text)
            except Exception as exc:  # 推理异常时以文本方式回传，避免连接中断
                yield _chunk(cid, req.model, "\n[推理异常] %s" % exc)
            yield _chunk(cid, req.model, "", "stop")
            yield "data: [DONE]\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    out = llm.create_chat_completion(**kwargs)
    return JSONResponse({
        "id": cid,
        "object": "chat.completion",
        "created": int(time.time()),
        "model": req.model,
        "choices": out.get("choices", []),
        "usage": out.get("usage", {}),
    })


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8100")))
