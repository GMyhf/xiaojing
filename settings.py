# -*- coding: utf-8 -*-
"""读取项目根目录的 config.json（环境变量可覆盖）。"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load():
    try:
        with open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


_CFG = _load()

PORT = int(os.environ.get("XIAOJING_PORT") or _CFG.get("port") or 8791)
MODEL_BASE = (os.environ.get("XIAOJING_MODEL_BASE") or _CFG.get("model_base")
              or "http://127.0.0.1:18080/v1").rstrip("/")
MODEL_NAME = os.environ.get("XIAOJING_MODEL_NAME") or _CFG.get("model_name") or "qwen3-4b-local"
MODEL_URL = MODEL_BASE + "/chat/completions"
MODEL_HEALTH_URL = MODEL_BASE + "/models"
EMBED_URL = os.environ.get("XIAOJING_EMBED_URL") or _CFG.get("embed_url") or "http://127.0.0.1:8793/embed"
_auto = os.environ.get("XIAOJING_MODEL_AUTOSTART")
MODEL_AUTOSTART = (_auto not in ("0", "false", "False")) if _auto is not None else bool(_CFG.get("model_autostart", True))
VISION_ENABLED = bool(_CFG.get("vision_eye", False))
_cmd = _CFG.get("model_server_cmd")
if isinstance(_cmd, list) and _cmd:
    MODEL_SERVER_CMD = [sys.executable if str(x) == "python" else str(x) for x in _cmd]
else:
    MODEL_SERVER_CMD = [sys.executable, os.path.join(HERE, "model_server.py")]
