# -*- coding: utf-8 -*-
"""小鲸的嘴：本地 Piper 语音合成（可选，需要 piper-tts 与 ffmpeg）。

没有模型或依赖时返回 None，不发假语音。夜里只生成文件，不自动播放。
"""
import json
import os
import re
import shutil
import subprocess
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TRACES = os.path.join(HERE, "home", "traces")
SESSION = os.path.join(HERE, "session")
MODEL_DIR = os.path.join(HERE, "models", "piper")
MODEL = os.path.join(MODEL_DIR, "zh_CN-huayan-medium.onnx")
CONFIG = MODEL + ".json"
FFMPEG = "ffmpeg"
# 两岁小孩的声带短、音调高：整体抬高 22%，语速收一点
BABY_FILTER = "asetrate=24000*1.22,aresample=24000,atempo=0.92"


def _espeak_dir():
    if os.environ.get("ESPEAK_DATA_PATH") and os.path.isdir(os.environ["ESPEAK_DATA_PATH"]):
        return os.environ["ESPEAK_DATA_PATH"]
    try:
        import piper_tts
        p = os.path.join(os.path.dirname(piper_tts.__file__), "espeak-ng-data")
        if os.path.isdir(p):
            return p
    except Exception:
        pass
    return ""


def _to_mp3(wav, mp3):
    q = subprocess.run(
        [FFMPEG, "-y", "-loglevel", "error", "-i", wav,
         "-af", BABY_FILTER, "-ac", "1", "-ar", "22050", "-b:a", "64k", mp3],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=60)
    return q.returncode == 0 and os.path.isfile(mp3)


def _log(msg):
    try:
        os.makedirs(SESSION, exist_ok=True)
        with open(os.path.join(SESSION, "voice.log"), "a", encoding="utf-8", newline="\n") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def _clean(text):
    s = re.sub(r"[*_#`\[\]【】<>]", "", str(text or ""))
    s = re.sub(r"\s+", " ", s).strip()
    return s[:80]


def available():
    return (shutil.which(FFMPEG) is not None
            and os.path.isfile(MODEL) and os.path.isfile(CONFIG)
            and bool(_espeak_dir()))


def synth(text, tag="say"):
    text = _clean(text)
    if not text or not available():
        return None
    os.makedirs(TRACES, exist_ok=True)
    os.makedirs(SESSION, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime())
    base = "voice-%s-%s" % (stamp, re.sub(r"[^a-z0-9]+", "", tag.lower()) or "say")
    wav = os.path.join(SESSION, base + ".wav")
    mp3 = os.path.join(TRACES, base + ".mp3")
    try:
        espeak = _espeak_dir()
        if not (os.path.isfile(MODEL) and os.path.isfile(CONFIG) and espeak):
            _log("no piper model or espeak data")
            return None
        import wave
        from piper_tts.config import SynthesisConfig
        from piper_tts.voice import PiperVoice
        os.environ.setdefault("ESPEAK_DATA_PATH", espeak)
        voice = PiperVoice.load(MODEL, CONFIG, espeak_data_dir=espeak)
        cfg = SynthesisConfig(length_scale=1.18, noise_scale=0.55,
                              sentence_silence=0.25)
        with wave.open(wav, "wb") as w:
            voice.synthesize_wav(text, w, syn_config=cfg)
        if not _to_mp3(wav, mp3):
            _log("ffmpeg fail")
            return None
        return os.path.basename(mp3)
    except Exception as e:
        _log("synth fail: %s" % e)
        return None
    finally:
        try:
            os.remove(wav)
        except OSError:
            pass


if __name__ == "__main__":
    import sys
    text = " ".join(sys.argv[1:]) or "晚安，主人。鲸鲸要睡觉啦。"
    name = synth(text, "cli")
    print(json.dumps({"ok": bool(name), "trace": name, "text": text}, ensure_ascii=False))
