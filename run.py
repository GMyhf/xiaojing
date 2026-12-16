# -*- coding: utf-8 -*-
"""小鲸启动器：起本地模型（可选）、家的世界、生活节拍、网页服务，并打开「小鲸的家」。

用法：
    python run.py               启动全部并打开浏览器
    python run.py --reset       把记忆/日记/家清回初始状态（先归档到 _archive_reset_<时间>/）
    python run.py --no-browser  不自动打开浏览器
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import settings  # noqa: E402

RUNTIME_DIRS = ("memory", "ping", "ledger", "home", "session")


def say(msg):
    print("[小鲸] " + msg, flush=True)


def model_up():
    try:
        with urllib.request.urlopen(settings.MODEL_HEALTH_URL, timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def page_up():
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/model" % settings.PORT, timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def reset_fresh():
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dst = os.path.join(HERE, "_archive_reset_%s" % stamp)
    moved = []
    for d in RUNTIME_DIRS:
        src = os.path.join(HERE, d)
        if os.path.isdir(src) and os.listdir(src):
            os.makedirs(dst, exist_ok=True)
            shutil.move(src, os.path.join(dst, d))
            moved.append(d)
        elif os.path.isdir(src):
            shutil.rmtree(src, ignore_errors=True)
    say("已清空记忆/日记/家，回到初始状态" + ("（旧数据归档到 %s）" % dst if moved else ""))


def _has_mod(name):
    import importlib.util
    return importlib.util.find_spec(name) is not None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="清空记忆/日记/家，回到初始状态")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if a.reset:
        reset_fresh()
        return 0

    procs = []

    def spawn(args, name):
        try:
            p = subprocess.Popen(args, cwd=HERE)
        except Exception as e:
            say("启动 %s 失败：%s" % (name, e))
            return None
        procs.append((name, p))
        return p

    # 1) 本地模型服务（config.json 里 model_autostart=true 且本机端点没起来时）
    model_proc = None
    if settings.MODEL_AUTOSTART and not model_up():
        say("启动本地模型服务（首次运行会自动下载 Qwen3-4B-Instruct-2507，约 7.6GB，请耐心等待）…")
        model_proc = spawn([sys.executable, os.path.join(HERE, "model_server.py")], "模型服务")

    # 2) 等模型就绪
    if settings.MODEL_AUTOSTART:
        if not model_up():
            say("等待模型就绪…")
        waited = 0
        while not model_up():
            if model_proc is not None and model_proc.poll() is not None:
                say("模型服务退出了（看上面的报错；也可改用 Ollama，见 docs/使用说明.md）。"
                    "先继续启动家的网页，聊天要等模型就绪。")
                break
            time.sleep(2)
            waited += 2
            if waited % 30 == 0:
                say("模型还没就绪，已等 %d 秒…" % waited)
            if waited > 3600:
                say("等模型超过 1 小时，先继续启动网页。")
                break
    elif not model_up():
        say("连不上模型端点 %s（model_autostart=false）。如果用的是 Ollama，请先运行 ollama serve；"
            "网页照常启动。" % settings.MODEL_BASE)

    # 3) 语义向量服务（可选：需要 torch + transformers）
    if _has_mod("torch") and _has_mod("transformers"):
        spawn([sys.executable, os.path.join(HERE, "embed_server.py")], "向量服务")
    else:
        say("没装 torch/transformers，跳过可选的语义向量服务（不影响对话）。")

    # 4) 家的世界、生活节拍、网页服务
    spawn([sys.executable, os.path.join(HERE, "home_world.py")], "家的世界")
    spawn([sys.executable, os.path.join(HERE, "life_tick.py")], "生活节拍")
    spawn([sys.executable, os.path.join(HERE, "chat_server.py")], "网页服务")
    for _ in range(30):
        if page_up():
            break
        time.sleep(0.5)
    url = "http://127.0.0.1:%d/" % settings.PORT
    say("小鲸的家已在这台电脑上打开：%s" % url)
    if not a.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    say("按 Ctrl+C 退出（会关掉本启动器拉起的服务）。")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        say("正在关闭…")
    finally:
        for name, p in procs:
            try:
                if p.poll() is None:
                    p.terminate()
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(main())
