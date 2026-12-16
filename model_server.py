# -*- coding: utf-8 -*-
"""本地 OpenAI 兼容模型端点：Qwen3-4B-Instruct-2507（4-bit，NVIDIA 显卡）。

首次运行会自动下载模型权重（约 7.6GB）到 models/Qwen3-4B-Instruct-2507/；
可用环境变量 XIAOJING_MODEL_ID / XIAOJING_MODEL_DIR 指定模型或目录。
只提供 /v1/models 与 /v1/chat/completions（含流式）；单卡串行，按优先级排队。
"""
import glob
import heapq
import json
import os
import threading
import time
import uuid
from contextlib import contextmanager

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_ID = os.environ.get("XIAOJING_MODEL_ID") or "Qwen/Qwen3-4B-Instruct-2507"
LOCAL_DIR = os.environ.get("XIAOJING_MODEL_DIR") or os.path.join(HERE, "models", "Qwen3-4B-Instruct-2507")
SERVED_NAME = os.environ.get("XIAOJING_MODEL_NAME") or "qwen3-4b-local"
PORT = int(os.environ.get("LOCAL_LLM_PORT") or 18080)


def ensure_model():
    if os.path.isdir(LOCAL_DIR) and glob.glob(os.path.join(LOCAL_DIR, "*.safetensors")):
        return LOCAL_DIR
    print("model not found locally, downloading %s -> %s" % (MODEL_ID, LOCAL_DIR), flush=True)
    os.makedirs(os.path.dirname(LOCAL_DIR), exist_ok=True)
    try:
        from modelscope import snapshot_download as ms_download
        ms_download(MODEL_ID, local_dir=LOCAL_DIR)
        if glob.glob(os.path.join(LOCAL_DIR, "*.safetensors")):
            return LOCAL_DIR
    except Exception as e:
        print("modelscope download failed (%s), trying Hugging Face..." % e, flush=True)
    from huggingface_hub import snapshot_download
    snapshot_download(MODEL_ID, local_dir=LOCAL_DIR)
    return LOCAL_DIR


def main():
    try:
        import torch
        import uvicorn
        from fastapi import FastAPI, HTTPException
        from fastapi.responses import JSONResponse, StreamingResponse
        from pydantic import BaseModel
        from transformers import (AutoModelForCausalLM, AutoTokenizer,
                                  BitsAndBytesConfig, TextIteratorStreamer)
    except Exception as e:
        raise SystemExit("缺少模型服务依赖（%s）。请先：pip install -r requirements-model.txt" % e)

    if not torch.cuda.is_available():
        raise SystemExit(
            "未检测到可用的 NVIDIA 显卡（CUDA）。本脚本需要约 8GB 显存；"
            "没有显卡时可改用 Ollama 等 OpenAI 兼容服务，并在 config.json 里配置 model_base / model_autostart=false。")

    path = ensure_model()
    print("loading", path, flush=True)
    _t0 = time.time()
    tok = AutoTokenizer.from_pretrained(path)
    qc = BitsAndBytesConfig(
        load_in_4bit=True, bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.float16,
    )
    model = AutoModelForCausalLM.from_pretrained(path, quantization_config=qc, device_map="cuda")
    model.eval()
    print("loaded in %.1fs vram=%.2fGB" % (time.time() - _t0, torch.cuda.memory_allocated() / 1e9), flush=True)

    # 单卡串行，但不按先来后到：优先级小的先跑（聊天 0 > 默认 1 > 后台思考/自言自语 2、3）
    _cond = threading.Condition()
    _wait = []
    _seq = [0]

    @contextmanager
    def _slot(prio):
        with _cond:
            _seq[0] += 1
            heapq.heappush(_wait, (int(prio), _seq[0]))
            while _wait[0][1] != _seq[0]:
                _cond.wait()
        try:
            yield
        finally:
            with _cond:
                heapq.heappop(_wait)
                _cond.notify_all()

    app = FastAPI()

    class ChatRequest(BaseModel):
        model: str = SERVED_NAME
        messages: list
        stream: bool = False
        temperature: float = 0.8
        top_p: float = 0.9
        max_tokens: int = 512
        priority: int = 1

    def build_prompt(messages):
        return tok.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True, enable_thinking=False
        )

    def generate(messages, temperature, top_p, max_tokens, priority=1):
        prompt = build_prompt(messages)
        inp = tok(prompt, return_tensors="pt").to("cuda")
        with _slot(priority):
            try:
                out = model.generate(
                    **inp,
                    max_new_tokens=max_tokens,
                    do_sample=temperature > 0,
                    temperature=max(temperature, 0.01),
                    top_p=top_p,
                    repetition_penalty=1.1,
                    no_repeat_ngram_size=3,
                )
            finally:
                if torch.cuda.memory_reserved() > 3200 * 1024 * 1024:
                    torch.cuda.empty_cache()
        text = tok.decode(out[0][inp["input_ids"].shape[1]:], skip_special_tokens=True)
        return text.strip(), len(inp["input_ids"][0]), len(out[0]) - len(inp["input_ids"][0])

    @app.get("/v1/models")
    def models():
        return {"object": "list", "data": [{"id": SERVED_NAME, "object": "model", "owned_by": "local"}]}

    @app.post("/v1/chat/completions")
    def chat(req: ChatRequest):
        if not req.messages:
            raise HTTPException(status_code=400, detail="messages is required")
        if not req.stream:
            text, pt, ct = generate(req.messages, req.temperature, req.top_p, req.max_tokens, req.priority)
            return JSONResponse({
                "id": "chatcmpl-" + uuid.uuid4().hex[:12],
                "object": "chat.completion",
                "created": int(time.time()),
                "model": SERVED_NAME,
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": text},
                    "finish_reason": "stop",
                }],
                "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct},
            })

        prompt = build_prompt(req.messages)
        inp = tok(prompt, return_tensors="pt").to("cuda")
        streamer = TextIteratorStreamer(tok, skip_prompt=True, skip_special_tokens=True)
        kwargs = dict(
            **inp, max_new_tokens=req.max_tokens, do_sample=req.temperature > 0,
            temperature=max(req.temperature, 0.01), top_p=req.top_p,
            repetition_penalty=1.1, no_repeat_ngram_size=3, streamer=streamer,
        )
        tid = "chatcmpl-" + uuid.uuid4().hex[:12]
        created = int(time.time())

        def worker():
            with _slot(req.priority):
                try:
                    model.generate(**kwargs)
                finally:
                    if torch.cuda.memory_reserved() > 3200 * 1024 * 1024:
                        torch.cuda.empty_cache()

        def sse():
            threading.Thread(target=worker, daemon=True).start()
            for piece in streamer:
                chunk = {
                    "id": tid, "object": "chat.completion.chunk", "created": created,
                    "model": SERVED_NAME,
                    "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}],
                }
                yield "data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n"
            end = {
                "id": tid, "object": "chat.completion.chunk", "created": created,
                "model": SERVED_NAME,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            }
            yield "data: " + json.dumps(end, ensure_ascii=False) + "\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(sse(), media_type="text/event-stream")

    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
