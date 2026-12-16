# -*- coding: utf-8 -*-
"""小鲸的语义向量服务：bge-base-zh-v1.5，CPU，127.0.0.1:8793。

只做一件事：POST /embed {"texts": ["...", ...]} -> {"vectors": [[...], ...]}（已归一化）。
供 memory.py 语义回忆用；挂了不影响正常对话（那边有兜底）。
"""
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.environ.get("XIAOJING_EMBED_MODEL") or "BAAI/bge-base-zh-v1.5"
PORT = int(os.environ.get("XIAOJING_EMBED_PORT") or 8793)
MAX_TEXTS = 64
MAX_CHARS = 200

_lock = threading.Lock()
_tok = None
_mdl = None


def _load():
    global _tok, _mdl
    if _mdl is not None:
        return
    import torch
    from transformers import AutoModel, AutoTokenizer
    _tok = AutoTokenizer.from_pretrained(MODEL)
    _mdl = AutoModel.from_pretrained(MODEL).eval()
    torch.set_num_threads(max(1, min(4, torch.get_num_threads())))
    log("model loaded dim=%d" % _mdl.config.hidden_size)


def _embed(texts):
    import torch
    _load()
    b = _tok(texts, padding=True, truncation=True, max_length=128, return_tensors="pt")
    with torch.no_grad():
        out = _mdl(**b).last_hidden_state[:, 0]
    out = torch.nn.functional.normalize(out, dim=-1)
    return [[round(float(x), 4) for x in row] for row in out.tolist()]


def log(msg):
    try:
        os.makedirs(os.path.join(HERE, "session"), exist_ok=True)
        with open(os.path.join(HERE, "session", "embed_server.log"), "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/health"):
            self._send(200, {"ok": True, "loaded": _mdl is not None})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self.path.startswith("/embed"):
            self._send(404, {"error": "not found"})
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(n).decode("utf-8"))
            texts = [str(t)[:MAX_CHARS] for t in (req.get("texts") or [])][:MAX_TEXTS]
            texts = [t for t in texts if t.strip()]
            if not texts:
                self._send(400, {"error": "empty texts"})
                return
            t0 = time.time()
            with _lock:
                vecs = _embed(texts)
            log("embed %d in %.0fms" % (len(texts), (time.time() - t0) * 1000))
            self._send(200, {"vectors": vecs})
        except Exception as e:
            log("embed failed: %s" % e)
            self._send(500, {"error": str(e)})


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    log("listening on %d" % PORT)
    srv.serve_forever()


if __name__ == "__main__":
    main()
