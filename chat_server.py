# -*- coding: utf-8 -*-
"""小鲸 · 本地服务（127.0.0.1:8791）：「小鲸的家」网页 + 说话接口 + 一起玩接口。

用法：直接 python chat_server.py；或运行根目录的 run.py 一并启动全部服务。
"""
import json
import glob
import os
import random
import re
import subprocess
import sys
import threading
import time
import urllib.request
import urllib.parse
import uuid
import webbrowser
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import settings

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PORT = settings.PORT
BASE = "http://127.0.0.1:%d" % PORT
MODEL = settings.MODEL_BASE
EYE = os.path.join(HERE, "vision_eye.py")
PHOTOS = os.path.join(HERE, "ping", "photos")
PHOTO_MAX = 30 * 1024 * 1024
PHOTO_EXT = ("jpg", "jpeg", "png", "webp", "heic", "heif", "gif")
HOME = os.path.join(HERE, "home")
HOME_STATE = os.path.join(HOME, "state.json")
HOME_TRACES = os.path.join(HOME, "traces")
HOME_INBOX = os.path.join(HOME, "inbox")
MODEL_OFF = os.path.join(HERE, "session", "model-off")
CHAT_LAT = os.path.join(HERE, "ping", "chat-latency.jsonl")


def _lat_append(row):
    try:
        os.makedirs(os.path.dirname(CHAT_LAT), exist_ok=True)
        with open(CHAT_LAT, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass

import brain   # noqa: E402
import memory as M  # noqa: E402
import life as LIFE  # noqa: E402
import home_world as HW  # noqa: E402
import emotion as EM  # noqa: E402
import intent as IT  # noqa: E402

_turn_lock = threading.Lock()
_eye_lock = threading.Lock()
_status_cache = {"at": 0.0, "snap": None}
_think_next = 0.0
_was_asleep = None


def see_photo(path):
    if not settings.VISION_ENABLED or not os.path.exists(EYE):
        return ""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    t0 = time.time()
    try:
        p = subprocess.run([sys.executable, EYE, path], cwd=HERE, env=env,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300)
    except Exception as e:
        log_line("eye FAILED: %s" % e)
        return ""
    desc = (p.stdout or "").strip()
    log_line("eye %.1fs rc=%s len=%d" % (time.time() - t0, p.returncode, len(desc)))
    return desc[:400]


def cached_snapshot(max_age=8.0):
    now = time.time()
    if _status_cache["snap"] is not None and now - _status_cache["at"] < max_age:
        return _status_cache["snap"]
    with _turn_lock:
        snap = brain.snapshot()
    _status_cache["snap"] = snap
    _status_cache["at"] = now
    return snap


def status_payload():
    snap = cached_snapshot()
    life = LIFE.read_life()
    la = LIFE.last_user_at()
    gap = LIFE.gap_text(time.time() - la) if la else ""
    return {
        "now": LIFE.stamp(),
        "period": LIFE.period(),
        "asleep": LIFE.is_asleep(),
        "gap": gap,
        "lonely": round(LIFE.loneliness()),
        "sleepy": round(LIFE.sleepiness()),
        "self_today": int(life.get("self_count") or 0),
        "state": snap,
    }


def diary_rows(n=14):
    p = os.path.join(HERE, "memory", "diary.jsonl")
    if not os.path.exists(p):
        return []
    rows = []
    try:
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("date") and (d.get("text") or d.get("points")):
                    rows.append({"date": d["date"], "text": d.get("text") or "",
                                 "source": d.get("source") or "old",
                                 "points": d.get("points") or [],
                                 "home": d.get("home") or [], "at": d.get("at")})
    except Exception:
        return []
    return rows[-n:]


def _who(u):
    s = (u or "").strip()
    for pre in ("[照片]", "【手机】"):
        if s.startswith(pre):
            s = s[len(pre):].strip()
    for name in ("陌生人",):
        if s.startswith("[%s]" % name) or s.startswith("【%s】" % name):
            return name
    return "主人" if s else ""


def _clean_u(u):
    s = (u or "").strip()
    for pre in ("[照片]", "【手机】"):
        if s.startswith(pre):
            s = s[len(pre):].strip()
    return s


_ledger_cache = {"key": None, "rows": []}


def _ledger_speakers():
    files = sorted(glob.glob(os.path.join(HERE, "ledger", "events-*.jsonl")))
    key = tuple((f, os.path.getmtime(f)) for f in files)
    if _ledger_cache["key"] == key:
        return _ledger_cache["rows"]
    rows = []
    for f in files:
        try:
            for line in open(f, encoding="utf-8"):
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                w = d.get("who")
                if w in ("陌生人",) and d.get("verbatim"):
                    rows.append((_clean_u(d["verbatim"]), float(d.get("at") or 0), w))
        except OSError:
            pass
    _ledger_cache["key"] = key
    _ledger_cache["rows"] = rows
    return rows


def _who_legacy(t, speakers):
    txt = _clean_u(t.get("user"))
    at = float(t.get("at") or 0)
    best = None
    for v, a, w in speakers:
        if v != txt:
            continue
        gap = abs(a - at)
        if gap <= 120 and (best is None or gap < best[0]):
            best = (gap, w)
    return best[1] if best else ""


def history_rows(n=24):
    speakers = _ledger_speakers()
    rows = []
    for t in M._turns(n):
        who = t.get("who") or _who(t.get("user")) or ""
        if not t.get("who"):
            who = _who_legacy(t, speakers) or who
        rows.append({"u": _clean_u(t.get("user")), "a": t.get("assistant") or "",
                     "at": t.get("at"), "who": who, "trace": t.get("trace") or ""})
    p = os.path.join(HERE, "memory", "self_msgs.jsonl")
    if os.path.exists(p):
        try:
            extra = []
            for line in open(p, encoding="utf-8"):
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("text"):
                    extra.append({"u": "", "a": d["text"], "at": d.get("at"), "self": True})
            rows += extra[-n:]
            rows.sort(key=lambda r: r.get("at") or 0)
        except Exception:
            pass
    return rows[-n:]


def model_up(timeout=2):
    try:
        with urllib.request.urlopen(settings.MODEL_HEALTH_URL, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def model_off():
    return os.path.exists(MODEL_OFF)


def set_model_off(on):
    try:
        os.makedirs(os.path.dirname(MODEL_OFF), exist_ok=True)
        if on:
            with open(MODEL_OFF, "w", encoding="utf-8", newline="\n") as f:
                f.write("%d\n" % int(time.time()))
        elif os.path.exists(MODEL_OFF):
            os.remove(MODEL_OFF)
    except Exception as e:
        log_line("model flag fail: %s" % e)


def log_line(msg):
    try:
        os.makedirs(os.path.join(HERE, "session"), exist_ok=True)
        p = os.path.join(HERE, "session", "server.log")
        with open(p, "a", encoding="utf-8", newline="\n") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


_spawn_at = [0.0]
_model_proc = [None]


def _spawn_model():
    if not settings.MODEL_AUTOSTART:
        return False
    cur = _model_proc[0]
    if cur is not None and cur.poll() is None:
        return True
    env = dict(os.environ)
    try:
        os.makedirs(os.path.join(HERE, "session"), exist_ok=True)
        out = open(os.path.join(HERE, "session", "model.log"), "ab")
        p = subprocess.Popen(settings.MODEL_SERVER_CMD, env=env, cwd=HERE,
                             stdout=out, stderr=out,
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        _model_proc[0] = p
        _spawn_at[0] = time.time()
        log_line("spawn model pid=%s" % p.pid)
        return True
    except Exception as e:
        log_line("spawn model FAILED: %s" % e)
        return False


def wake_model(checked=False):
    """她该说话了：把 4B 叫起来。不阻塞，调用方看 model_up() 等就绪。"""
    if not checked and model_up():
        set_model_off(False)
        return True
    set_model_off(False)
    if time.time() - _spawn_at[0] > 120:
        _spawn_model()
    return False


def _model_port():
    try:
        return urllib.parse.urlsplit(settings.MODEL_BASE).port or 18080
    except Exception:
        return 18080


def _port_open(port, timeout=0.8):
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        s.close()
        return True
    except OSError:
        return False


def _listening_pids(port):
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True,
                             text=True, encoding="utf-8", errors="replace").stdout
    except Exception:
        return []
    pids = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP":
            continue
        if parts[3].upper() == "LISTENING" and parts[1].rsplit(":", 1)[-1] == str(port):
            if parts[4].isdigit() and parts[4] not in pids:
                pids.append(parts[4])
    return pids


def _kill_port(port):
    killed = []
    for pid in _listening_pids(port):
        try:
            out = subprocess.run(["tasklist", "/FI", "PID eq %s" % pid, "/FO", "CSV", "/NH"],
                                 capture_output=True, text=True, encoding="utf-8",
                                 errors="replace").stdout.strip()
            name = out.split(",")[0].strip('"').lower() if out.startswith('"') else ""
            if not name.startswith("python"):
                continue
            subprocess.run(["taskkill", "/PID", pid, "/F", "/T"], capture_output=True)
            killed.append(pid)
        except Exception:
            pass
    return killed


def _watchdog_decide(now, up, port_busy, off, fail_since, last_spawn, last_kill):
    """模型看门狗：正常/关着不动；端口被占却不回话时先确认再杀僵死进程，期间不叠加新进程。"""
    if up:
        return "ok", 0.0
    if off:
        return "off", 0.0
    if not fail_since:
        fail_since = now
    if port_busy:
        if now - fail_since >= 45 and now - last_kill >= 120:
            return "kill_spawn", fail_since
        return "wait", fail_since
    if now - last_spawn >= 90:
        return "spawn", fail_since
    return "wait", fail_since


def ensure_model(wait=180):
    if model_up():
        return True
    if model_off():
        log_line("model off, skip ensure")
        return False
    if _port_open(_model_port()):
        # 端口被僵死服务占着：别叠加新模型，交给看门狗确认后杀掉重拉
        for _ in range(wait):
            time.sleep(1)
            if model_up():
                log_line("model up")
                return True
        log_line("model not up after %ss (port busy)" % wait)
        return False
    _spawn_model()
    for _ in range(wait):
        time.sleep(1)
        if model_up():
            log_line("model up")
            return True
    log_line("model not up after %ss" % wait)
    return False


def model_watchdog():
    fail_since = 0.0
    last_kill = 0.0
    while True:
        time.sleep(20)
        try:
            up = model_up(timeout=2)
            off = model_off()
            port_busy = False if (up or off) else _port_open(_model_port())
            act, fail_since = _watchdog_decide(
                time.time(), up, port_busy, off, fail_since, _spawn_at[0], last_kill)
            if act == "kill_spawn":
                killed = _kill_port(_model_port())
                log_line("model hung, killed=%s" % (killed or "none"))
                last_kill = time.time()
                time.sleep(1.0)
                _spawn_model()
            elif act == "spawn":
                log_line("model down, respawn")
                _spawn_model()
        except Exception as e:
            log_line("watchdog error: %s" % e)


def _write_inbox(rec):
    os.makedirs(HOME_INBOX, exist_ok=True)
    tmp = os.path.join(HOME_INBOX, rec["id"] + ".tmp")
    path = os.path.join(HOME_INBOX, rec["id"] + ".json")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rec, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


# 一起玩：一局几步、每步她说什么由模型现想，这里只存这一局的对话。
PLAY_KINDS = ("bubble", "peekaboo", "sing", "tickle")
PLAY_IDLE = 600
_play_lock = threading.Lock()
_play = {"s": None}


def _play_fresh(sess, now):
    return bool(sess) and not sess.get("over") and \
        now - float(sess.get("at") or 0) <= PLAY_IDLE


def _play_view(now=None):
    now = time.time() if now is None else now
    with _play_lock:
        sess = _play["s"]
        if not _play_fresh(sess, now):
            if sess:
                _play["s"] = None
            return None
        master = None
        for it in reversed(sess.get("log") or []):
            if (it or {}).get("who") == "master":
                master = str((it or {}).get("text") or "").strip() or None
                break
        return {"id": sess["id"], "kind": sess["kind"], "round": sess["round"],
                "her": sess.get("her") or None, "master": master,
                "options": list(sess.get("options") or []),
                "over": False, "at": sess["at"]}


def _maybe_think():
    """她手头的事快做完时，让她自己想想接下来做什么，写进家里的收件箱。"""
    global _think_next, _was_asleep
    now = time.time()
    if now < _think_next:
        return
    if not HW.enabled():
        _think_next = now + 300
        return
    if model_off():
        _think_next = now + 300
        return
    # 主人正在跟她说话时，后台的决定不许抢模型：4B 单卡串行，抢了聊天就卡。
    if _turn_lock.locked():
        _think_next = now + 60
        return
    try:
        lh = brain.read_json(brain.LAST_HUMAN, {})
        if now - float(lh.get("at") or 0) < 90:
            _think_next = now + 60
            return
    except Exception:
        pass
    try:
        ctx = HW.read_context(now)
        if ctx.get("asleep"):
            _was_asleep = True
            _think_next = now + 300
            return
        st = HW.load_state(now)
        if _was_asleep:
            # 她刚醒：说不说话、做什么，先问她自己。
            _was_asleep = False
            _think_next = now + random.uniform(4 * 60, 7 * 60)
            decision = IT.wake(ctx, st, now)
            if decision:
                if decision.get("say"):
                    _write_inbox({"kind": "say", "line": decision["say"],
                                  "id": uuid.uuid4().hex, "at": now})
                if decision["do"] != "stay":
                    _write_inbox({"kind": "intent", "do": decision["do"],
                                  "line": decision.get("line") or "",
                                  "id": uuid.uuid4().hex, "at": now})
            return
        pending = st.get("intent")
        if isinstance(pending, dict) and now - float(pending.get("at") or 0) <= 10 * 60:
            _think_next = now + 120
            return
        if os.path.isdir(HOME_INBOX) and any(
                n.endswith(".json") for n in os.listdir(HOME_INBOX)):
            _think_next = now + 60
            return
        due = float(st.get("do_until") or 0)
        if due - now > 150:
            _think_next = now + 60
            return
        decision = IT.consider(ctx, st, now)
        _think_next = now + random.uniform(6 * 60, 10 * 60)
        if not decision:
            return
        _write_inbox({"kind": "intent", "do": decision["do"],
                      "line": decision.get("line") or "",
                      "say": decision.get("say") or "",
                      "id": uuid.uuid4().hex, "at": now})
    except Exception as e:
        log_line("her think fail: %s" % e)
        _think_next = now + 120


def emotion_loop():
    """没人聊天时，家里的喂饭/陪坐/没做到的承诺也要算进情绪；顺手让她想下一步。"""
    while True:
        time.sleep(60)
        try:
            with _turn_lock:
                EM.sync_home(time.time())
        except Exception as e:
            log_line("emotion sync fail: %s" % e)
        try:
            _maybe_think()
        except Exception as e:
            log_line("think loop fail: %s" % e)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _file(self, path, ctype, headers=None):
        try:
            with open(path, "rb") as f:
                self._send(200, f.read(), ctype, headers=headers)
        except OSError:
            self._send(404, "not found", "text/plain; charset=utf-8")

    def _head_file(self, path, ctype):
        try:
            size = os.path.getsize(path)
        except OSError:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

    def _home_page(self):
        try:
            with open(os.path.join(HERE, "static", "home.html"), encoding="utf-8") as f:
                html = f.read()
        except OSError:
            self._send(404, "not found", "text/plain; charset=utf-8")
            return
        ver = HW.art_version()
        html = re.sub(r"(/home/art/[A-Za-z0-9._-]+\.(?:png|webp))(?:\?v=\d+)?",
                      r"\g<1>?v=%d" % ver, html)
        self._send(200, html, "text/html; charset=utf-8",
                   headers={"Cache-Control": "no-cache"})

    def _host_ok(self):
        """只认本机名的 Host：防止恶意网页用 DNS 重绑定冒充同源来读写。"""
        try:
            name = urllib.parse.urlsplit("//" + (self.headers.get("Host") or "")).hostname
        except ValueError:
            name = None
        if name in ("127.0.0.1", "localhost", "::1"):
            return True
        self._send(403, json.dumps({"error": "bad host"}, ensure_ascii=False))
        return False

    def do_GET(self):
        if not self._host_ok():
            return
        p = self.path.split("?")[0]
        if p == "/":
            self._home_page()
        elif p in ("/index.html", "/chat"):
            self._send(302, b"", "text/plain", headers={"Location": "/"})
        elif p == "/avatar.png":
            self._file(os.path.join(HERE, "assets", "xiaoyu.png"), "image/png")
        elif p == "/api/ready":
            up = model_up()
            if not up:
                wake_model(checked=True)
            self._send(200, json.dumps({"model": up, "waking": not up}))
        elif p == "/api/model":
            self._send(200, json.dumps({"chat": True, "loaded": model_up(),
                                        "off": model_off()}))
        elif p == "/api/history":
            self._send(200, json.dumps({"turns": history_rows(24)}, ensure_ascii=False))
        elif p == "/api/status":
            try:
                self._send(200, json.dumps(status_payload(), ensure_ascii=False))
            except Exception as e:
                self._send(502, json.dumps({"error": "%s" % e}, ensure_ascii=False))
        elif p == "/api/snapshot":
            try:
                snap = dict(cached_snapshot())
                snap["diary"] = diary_rows(7)
                self._send(200, json.dumps(snap, ensure_ascii=False))
            except Exception as e:
                self._send(502, json.dumps({"error": "%s" % e}, ensure_ascii=False))
        elif p == "/api/diary":
            self._send(200, json.dumps({"entries": diary_rows(30)}, ensure_ascii=False),
                       headers={"Cache-Control": "no-store, max-age=0"})
        elif p == "/api/life":
            self._send(200, json.dumps({"life": LIFE.read_life(), "now": LIFE.stamp(),
                                        "asleep": LIFE.is_asleep(),
                                        "lonely": round(LIFE.loneliness()),
                                        "sleepy": round(LIFE.sleepiness())},
                                       ensure_ascii=False))
        elif p in ("/home", "/home/"):
            self._home_page()
        elif p == "/api/home/state":
            payload = HW.state_payload()
            try:
                payload["play"] = _play_view()
            except Exception:
                payload["play"] = None
            self._send(200, json.dumps(payload, ensure_ascii=False),
                       headers={"Cache-Control": "no-store"})
        elif p == "/api/home/day":
            qs = self.path.split("?", 1)[1] if "?" in self.path else ""
            day = ""
            for part in qs.split("&"):
                if part.startswith("day="):
                    day = part[4:]
            try:
                self._send(200, json.dumps(HW.build_day(day or None), ensure_ascii=False),
                           headers={"Cache-Control": "no-store"})
            except ValueError:
                self._send(400, json.dumps({"error": "bad day"}, ensure_ascii=False))
        elif p.startswith("/home/traces/"):
            self._serve_trace(p[len("/home/traces/"):])
        elif p.startswith("/home/art/"):
            self._serve_art(p[len("/home/art/"):])
        elif p == "/favicon.ico":
            self._send(204, b"", "image/x-icon")
        else:
            self._send(404, "not found", "text/plain")

    def _receive_photo(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > PHOTO_MAX:
            self._send(413, json.dumps({"error": "图片太大或为空"}, ensure_ascii=False))
            return
        qs = self.path.split("?", 1)[1] if "?" in self.path else ""
        ext = "jpg"
        for part in qs.split("&"):
            if part.startswith("ext="):
                ext = part[4:].lower()
        if ext not in PHOTO_EXT:
            ext = "jpg"
        body = self.rfile.read(n)
        os.makedirs(PHOTOS, exist_ok=True)
        name = "pc-%d-%s.%s" % (int(time.time() * 1000), os.urandom(4).hex(), ext)
        path = os.path.join(PHOTOS, name)
        try:
            with open(path, "wb") as f:
                f.write(body)
        except OSError as e:
            self._send(500, json.dumps({"error": "%s" % e}, ensure_ascii=False))
            return
        log_line("photo saved %s (%d bytes)" % (name, len(body)))
        self._send(200, json.dumps({"path": path}, ensure_ascii=False))

    def do_HEAD(self):
        p = self.path.split("?")[0]
        if p == "/":
            self._head_file(os.path.join(HERE, "static", "home.html"), "text/html; charset=utf-8")
        elif p in ("/index.html", "/chat"):
            self.send_response(302)
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif p in ("/home", "/home/"):
            self._head_file(os.path.join(HERE, "static", "home.html"), "text/html; charset=utf-8")
        elif p.startswith("/home/traces/"):
            name = p[len("/home/traces/"):]
            if not re.match(r"^(draw|voice|postcard)-[A-Za-z0-9._-]+\.(svg|mp3|png)$", name or ""):
                self._send(404, "not found", "text/plain")
                return
            ctype = {"svg": "image/svg+xml; charset=utf-8",
                     "mp3": "audio/mpeg", "png": "image/png"}.get(name.rsplit(".", 1)[-1],
                                                                  "application/octet-stream")
            self._head_file(os.path.join(HOME_TRACES, name), ctype)
        else:
            self._send(404, "not found", "text/plain")

    def _play_guard(self):
        if self.client_address[0] not in ("127.0.0.1", "::1"):
            self._send(403, json.dumps({"error": "local only"}, ensure_ascii=False))
            return False
        origin = self.headers.get("Origin")
        if origin:
            host = self.headers.get("Host") or ""
            if not host or origin.split("://", 1)[-1] != host:
                self._send(403, json.dumps({"error": "bad origin"}, ensure_ascii=False))
                return False
        site = self.headers.get("Sec-Fetch-Site")
        if site and site not in ("same-origin", "none"):
            self._send(403, json.dumps({"error": "cross-site"}, ensure_ascii=False))
            return False
        return True

    def _read_json(self, limit=4096):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > limit:
            return None
        try:
            return json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception:
            return None

    def _play_start_data(self, data):
        kind = str(data.get("kind") or "")
        if kind not in PLAY_KINDS:
            return 400, {"error": "unknown play"}
        HW.mark_master()
        now = time.time()
        try:
            ctx = HW.read_context(now)
            st = HW.load_state(now)
        except Exception as e:
            return 502, {"error": str(e)}
        if ctx.get("asleep"):
            uid = uuid.uuid4().hex
            try:
                _write_inbox({"action": kind, "text": "", "id": uid, "at": now})
            except Exception as e:
                return 500, {"error": str(e)}
            return 200, {"ok": True, "asleep": True}
        if not model_up():
            wake_model(checked=True)
            return 200, {"ok": True, "waking": True}
        dec = None
        try:
            dec = IT.play_start(kind, ctx, st, now)
        except Exception as e:
            log_line("play start fail: %s" % e)
        uid = uuid.uuid4().hex
        rec = {"action": kind, "text": "", "id": uid, "at": now,
               "play": {"kind": kind, "round": 1}}
        if dec:
            rec["decision"] = dec
        try:
            _write_inbox(rec)
        except Exception as e:
            return 500, {"error": str(e)}
        if not dec:
            # 模型没接上：这一下按原来的单次兜底落，不硬开一局
            return 200, {"ok": True, "play": {"over": True}}
        sess = {"id": uid, "kind": kind, "round": 1, "her": dec,
                "options": list(dec.get("options") or []),
                "log": [{"who": "her", "text": dec.get("line") or ""}],
                "over": bool(dec.get("end")), "at": now}
        with _play_lock:
            _play["s"] = None if sess["over"] else sess
        return 200, {"ok": True, "play": _play_view(now)}

    def _play_step_data(self, data):
        sid = str(data.get("id") or "")
        text = re.sub(r"\s+", " ", str(data.get("text") or "")).strip()[:60]
        now = time.time()
        with _play_lock:
            sess = _play["s"]
            if not _play_fresh(sess, now) or sess.get("id") != sid:
                sess = None
        if not sess:
            return 409, {"error": "no play"}
        try:
            ctx = HW.read_context(now)
            st = HW.load_state(now)
        except Exception as e:
            return 502, {"error": str(e)}
        if ctx.get("asleep"):
            with _play_lock:
                _play["s"] = None
            return 200, {"ok": True, "asleep": True}
        if not model_up():
            wake_model(checked=True)
            return 200, {"ok": True, "waking": True}
        HW.mark_master()
        log = list(sess.get("log") or []) + [{"who": "master", "text": text}]
        dec = None
        try:
            dec = IT.play_step(sess["kind"], log, text, ctx, st, now)
        except Exception as e:
            log_line("play step fail: %s" % e)
        round_no = int(sess.get("round") or 1) + 1
        uid = uuid.uuid4().hex
        rec = {"action": sess["kind"], "text": text, "id": uid, "at": now,
               "play": {"kind": sess["kind"], "round": round_no}}
        if dec:
            rec["decision"] = dec
        try:
            _write_inbox(rec)
        except Exception as e:
            return 500, {"error": str(e)}
        if not dec:
            with _play_lock:
                _play["s"] = None
            return 200, {"ok": True,
                         "play": {"over": True,
                                  "her": {"line": "（打了个小哈欠）不玩啦～"}}}
        end = bool(dec.get("end")) or round_no >= 8
        her = {"do": dec["do"], "line": dec["line"]}
        out = {"id": sess["id"], "kind": sess["kind"], "round": round_no,
               "her": her, "options": list(dec.get("options") or []),
               "over": end, "at": now}
        with _play_lock:
            if end:
                _play["s"] = None
            else:
                sess.update({"round": round_no, "her": her,
                             "options": out["options"], "at": now,
                             "log": log + [{"who": "her",
                                            "text": dec.get("line") or ""}]})
        return 200, {"ok": True, "play": out}

    def _play_stop_data(self, data):
        sid = str(data.get("id") or "")
        with _play_lock:
            sess = _play["s"]
            if sess and (not sid or sess.get("id") == sid):
                _play["s"] = None
        return 200, {"ok": True}

    def _play_route(self, fn, data=None):
        if data is None:
            if not self._play_guard():
                return
            data = self._read_json()
            if not isinstance(data, dict):
                self._send(400, json.dumps({"error": "bad json"}, ensure_ascii=False))
                return
        code, obj = fn(data)
        self._send(code, json.dumps(obj, ensure_ascii=False),
                   headers={"Cache-Control": "no-store"})

    def _play_start(self):
        self._play_route(self._play_start_data)

    def _play_step(self):
        self._play_route(self._play_step_data)

    def _play_stop(self):
        self._play_route(self._play_stop_data)

    def do_POST(self):
        # 所有写接口统一把关：只收本机、同源的请求（聊天和传照片以前漏了）
        if not self._host_ok() or not self._play_guard():
            return
        p = self.path.split("?")[0]
        if p == "/api/photo":
            self._receive_photo()
            return
        if p == "/api/home/act":
            self._home_act()
            return
        if p == "/api/home/fact":
            self._home_fact()
            return
        if p == "/api/wake":
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                self._send(403, json.dumps({"error": "local only"}, ensure_ascii=False))
                return
            wake_model()
            self._send(200, json.dumps({"ok": True}, ensure_ascii=False),
                       headers={"Cache-Control": "no-store"})
            return
        if p == "/api/home/play":
            self._play_start()
            return
        if p == "/api/home/play/step":
            self._play_step()
            return
        if p == "/api/home/play/stop":
            self._play_stop()
            return
        if p != "/api/chat":
            self._send(404, "not found", "text/plain")
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            text = (data.get("text") or "").strip()
            photo = (data.get("photo") or "").strip()
            channel = (data.get("channel") or "").strip()
        except Exception:
            text, photo, channel = "", "", ""
        if photo:
            try:
                base = os.path.realpath(PHOTOS)
                rp = os.path.realpath(photo)
                if os.path.commonpath([base, rp]) != base or not os.path.isfile(rp):
                    photo = ""
            except Exception:
                photo = ""
        if not text and not photo:
            self._send(400, json.dumps({"error": "空消息"}, ensure_ascii=False))
            return
        sight = ""
        if photo:
            with _eye_lock:
                sight = see_photo(photo)
            if not sight:
                sight = "（照片有点模糊，没看清楚）"
        if not model_up():
            wake_model(checked=True)
            for _ in range(120):
                if model_up():
                    break
                time.sleep(1)
        if not model_up():
            _lat_append({"at": time.time(), "channel": channel, "ok": False, "err": "waking-timeout"})
            self._send(503, json.dumps({"error": "还在醒过来，等一下"}, ensure_ascii=False))
            return
        t0 = time.time()
        try:
            with _turn_lock:
                r = brain.do_turn(text, sight=sight, channel=channel,
                                  play=_play_view())
            _lat_append({"at": t0, "channel": channel,
                         "ms": int((time.time() - t0) * 1000),
                         "calls": r.get("calls"), "len": len(r.get("text") or ""),
                         "prompt_chars": r.get("prompt_chars"), "ok": True})
            _status_cache["at"] = 0.0
            reply = r.get("text") or ""
            self._send(200, json.dumps({"reply": reply,
                                        "trace": r.get("trace_url") or ""}, ensure_ascii=False))
        except Exception as e:
            _lat_append({"at": t0, "channel": channel,
                         "ms": int((time.time() - t0) * 1000),
                         "ok": False, "err": str(e)[:120]})
            self._send(502, json.dumps({"error": "%s" % e}, ensure_ascii=False))

    def _serve_art(self, name):
        if not re.match(r"^[A-Za-z0-9._-]+\.(png|webp)$", name or ""):
            self._send(404, "not found", "text/plain")
            return
        base = os.path.realpath(os.path.join(HERE, "static", "art"))
        path = os.path.realpath(os.path.join(base, name))
        if not path.startswith(base + os.sep):
            self._send(404, "not found", "text/plain")
            return
        ctype = "image/png" if name.endswith(".png") else "image/webp"
        self._file(path, ctype, headers={"Cache-Control": "no-cache"})

    def _serve_trace(self, name):
        if not re.match(r"^(draw|voice|postcard)-[A-Za-z0-9._-]+\.(svg|mp3|png)$", name or ""):
            self._send(404, "not found", "text/plain")
            return
        try:
            base = os.path.realpath(HOME_TRACES)
            path = os.path.realpath(os.path.join(base, name))
            if os.path.commonpath([base, path]) != base or not os.path.isfile(path):
                raise OSError("bad trace")
        except Exception:
            self._send(404, "not found", "text/plain")
            return
        ctype = {"svg": "image/svg+xml; charset=utf-8",
                 "mp3": "audio/mpeg", "png": "image/png"}.get(name.rsplit(".", 1)[-1], "application/octet-stream")
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            self._send(404, "not found", "text/plain")
            return
        self._send(200, body, ctype, headers={"X-Content-Type-Options": "nosniff",
                                              "Cache-Control": "no-store"})

    def _home_fact(self):
        """主人亲手写一条事实：写进账本事实事件（注入聊天/互动、进记忆；可选同步场景/情绪/心情/欲望）。"""
        if self.client_address[0] not in ("127.0.0.1", "::1"):
            self._send(403, json.dumps({"error": "local only"}, ensure_ascii=False))
            return
        origin = self.headers.get("Origin")
        if origin:
            host = self.headers.get("Host") or ""
            if not host or origin.split("://", 1)[-1] != host:
                self._send(403, json.dumps({"error": "bad origin"}, ensure_ascii=False))
                return
        site = self.headers.get("Sec-Fetch-Site")
        if site and site not in ("same-origin", "none"):
            self._send(403, json.dumps({"error": "cross-site"}, ensure_ascii=False))
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > 8192:
            self._send(413, json.dumps({"error": "bad body"}, ensure_ascii=False))
            return
        try:
            data = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception:
            self._send(400, json.dumps({"error": "bad json"}, ensure_ascii=False))
            return
        if not isinstance(data, dict):
            self._send(400, json.dumps({"error": "bad json"}, ensure_ascii=False))
            return
        try:
            rec = HW.add_fact(
                data.get("text"),
                place=data.get("place"), doing=data.get("doing"),
                emotion=data.get("emotion"), emotion_i=data.get("emotion_i"),
                mood_delta=data.get("mood_delta"),
                desire_id=data.get("desire_id"), desire_delta=data.get("desire_delta"),
                ttl_min=data.get("ttl_min"))
        except ValueError as e:
            msg = "empty fact" if "empty" in str(e) else str(e)
            self._send(400, json.dumps({"error": msg}, ensure_ascii=False))
            return
        except Exception as e:
            log_line("add_fact fail: %s" % e)
            self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return
        self._send(200, json.dumps({"ok": True, "event": rec}, ensure_ascii=False),
                   headers={"Cache-Control": "no-store"})

    def _home_act(self):
        if self.client_address[0] not in ("127.0.0.1", "::1"):
            self._send(403, json.dumps({"error": "local only"}, ensure_ascii=False))
            return
        origin = self.headers.get("Origin")
        if origin:
            host = self.headers.get("Host") or ""
            if not host or origin.split("://", 1)[-1] != host:
                self._send(403, json.dumps({"error": "bad origin"}, ensure_ascii=False))
                return
        site = self.headers.get("Sec-Fetch-Site")
        if site and site not in ("same-origin", "none"):
            self._send(403, json.dumps({"error": "cross-site"}, ensure_ascii=False))
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > 4096:
            self._send(413, json.dumps({"error": "bad body"}, ensure_ascii=False))
            return
        try:
            data = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception:
            self._send(400, json.dumps({"error": "bad json"}, ensure_ascii=False))
            return
        action = str((data or {}).get("action") or "")
        # 家里页面的一起玩也走这里（play.op = start/step/stop）
        if isinstance((data or {}).get("play"), dict):
            play = data["play"]
            op = str(play.get("op") or "")
            fn = {"start": self._play_start_data, "step": self._play_step_data,
                  "stop": self._play_stop_data}.get(op)
            if not fn:
                self._send(400, json.dumps({"error": "unknown play op"},
                                           ensure_ascii=False))
                return
            payload = dict(play)
            if op == "start" and not payload.get("kind"):
                payload["kind"] = action
            code, obj = fn(payload)
            self._send(code, json.dumps(obj, ensure_ascii=False),
                       headers={"Cache-Control": "no-store"})
            return
        if action not in HW.ACTIONS:
            self._send(400, json.dumps({"error": "unknown action"}, ensure_ascii=False))
            return
        text = str((data or {}).get("text") or "").strip()[:200]
        if action == "note" and not text:
            self._send(400, json.dumps({"error": "empty note"}, ensure_ascii=False))
            return
        # 人来过就算数：孤独从这里重新计。
        HW.mark_master()
        now = time.time()
        decision = None
        if action != "note":
            try:
                ctx = HW.read_context(now)
                if (not ctx.get("asleep") and not model_off()
                        and model_up(timeout=1)):
                    decision = IT.react(action, text, ctx, HW.load_state(now), now)
            except Exception as e:
                log_line("her react fail: %s" % e)
        uid = uuid.uuid4().hex
        rec = {"action": action, "text": text, "id": uid, "at": now}
        if decision:
            rec["decision"] = decision
        try:
            os.makedirs(HOME_INBOX, exist_ok=True)
            tmp = os.path.join(HOME_INBOX, uid + ".tmp")
            path = os.path.join(HOME_INBOX, uid + ".json")
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                json.dump(rec, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except Exception as e:
            self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))
            return
        self._send(200, json.dumps({"ok": True, "id": uid, "her": decision},
                                   ensure_ascii=False),
                   headers={"Cache-Control": "no-store"})

    def log_message(self, *a):
        pass


def open_page():
    webbrowser.open(BASE + "/")


def _mem_build_async():
    try:
        import memory_events as ME
        ME.ensure_built()
    except Exception as e:
        log_line("mem events build fail: %s" % e)


def main():
    threading.Thread(target=_mem_build_async, daemon=True).start()
    open_flag = "--open" in sys.argv
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        if open_flag:
            open_page()
        return 0
    log_line("start pid=%d port=%d" % (os.getpid(), PORT))
    # 默认启动就唤醒模型；--no-model = 只开她的家，等聊天/一起玩时再叫醒
    set_model_off("--no-model" in sys.argv)
    threading.Thread(target=ensure_model, daemon=True).start()
    threading.Thread(target=model_watchdog, daemon=True).start()
    threading.Thread(target=emotion_loop, daemon=True).start()
    if open_flag:
        threading.Timer(1.0, open_page).start()
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    try:
        sys.exit(main())
    except Exception:
        import traceback
        log_line("crash: " + traceback.format_exc().replace("\n", " | "))
        raise
