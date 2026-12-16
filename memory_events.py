# -*- coding: utf-8 -*-
"""事件记忆（v2）：把她真经历过的事变成可回忆的条目。

- 独立文件 memory/events.jsonl。
- 输入只读：ledger/events-*.jsonl、turns/日记/日记忆；单向派生。
- 每条事件幂等（id 去重）；首次出现标记 first_time、永不淡出。
- 巩固：每天提炼一条 day 事件；遗忘：低重要度 30 天未命中移到 faded 归档（可回退）。
- 检索：关键词特征 + 时间 + 重要度（有向量时再加语义），按人物过滤，带三态诚实。
"""
import datetime
import errno
import glob
import hashlib
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE
TOOLS = os.path.join(HERE, "vendor")
LEDGER_ROOT = os.path.join(ROOT, "ledger")
os.environ.setdefault("LEDGER_ROOT", LEDGER_ROOT)
if TOOLS not in sys.path:
    sys.path.append(TOOLS)
import ledger_v1 as L  # noqa: E402
import settings  # noqa: E402

DIR = os.path.join(ROOT, "memory")
EVENTS = os.path.join(DIR, "events.jsonl")
STATE = os.path.join(DIR, "events-state.json")
HITS = os.path.join(DIR, "event-hits.jsonl")
EV_VEC = os.path.join(DIR, "event_vec.jsonl")
EMBED_URL = settings.EMBED_URL
DIARY = os.path.join(DIR, "diary.jsonl")
NARR = os.path.join(DIR, "narrative.jsonl")
TURNS = os.path.join(DIR, "turns.jsonl")

MAX_TEXT = 60
KEEP_DAYS = 30
FADE_MIN = 25
PARTNERS = ("陌生人",)
_SPEAK_RE = re.compile(r"^\s*(?:【手机】\s*)?[\[【]\s*(主人|陌生人)\s*[\]】]\s*")

PHOTO_Q = ("照片", "图片", "给我看", "发过", "看过")
OUT_Q = ("出去", "带我", "外面")
SHARED_Q = ("一起", "做过", "干过", "玩过", "记得", "陪过我")
TEMP_Q = ("今天", "昨天", "前天", "昨晚", "上次", "之前", "最近", "前几天", "那天")

BASE_SAL = {
    "photo": 70, "rule": 85, "note": 55, "feed": 45, "bath": 45, "play": 40,
    "partner": 35, "pet": 30, "act": 25, "diary": 45, "day": 60, "voice": 8, "draw": 55,
    "talk": 32, "fact": 52,
}
DAY_KINDS = ("play", "draw", "feed", "bath")


def _f(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _day_key(now):
    return time.strftime("%Y-%m-%d", time.localtime(_f(now, time.time())))


def _read_jsonl(path):
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        return []
    return rows


def _write_jsonl(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(tmp, path)


def _append(path, row):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def _norm_who(who):
    w = str(who or "").strip()
    if w in ("他", "主人", "master"):
        return "主人"
    if w in PARTNERS:
        return w
    if w in ("小鲸", "她", "小魚", "小鱼"):
        return "小鲸"
    return ""


def _clean(s, n=MAX_TEXT):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s[:n]


def _id(who, op, at, text):
    raw = "%s|%s|%d|%s" % (who, op, int(_f(at)), text)
    return "e-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _events():
    return _read_jsonl(EVENTS)


def _state():
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(d):
    os.makedirs(DIR, exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def _add(rows_by_id, rec, first_seen):
    """构建期去重：同 id 只留一条；同 kind 第一次出现加 first_time 与加成。"""
    rid = rec.get("id")
    if rid in rows_by_id:
        return
    kind = rec.get("kind")
    if kind and kind not in first_seen:
        first_seen.add(kind)
        if kind in ("photo", "rule", "note", "bath", "partner"):
            rec["first_time"] = True
    sal = BASE_SAL.get(kind, 10)
    if rec.get("first_time"):
        sal += 20
    rec["salience"] = min(100, sal)
    rows_by_id[rid] = rec


def _ledger_rows(day):
    path = os.path.join(LEDGER_ROOT, "events-%s.jsonl" % day)
    return _read_jsonl(path)


def _chat_kind(op, who):
    if op == "photo":
        return "photo"
    if op == "rule":
        return "rule"
    table = {
        "feed": "feed", "pet": "pet", "praise": "pet", "repair": "pet",
        "tease": "pet", "return": "act", "leave": "act", "deny": "act",
        "reject": "act", "take_food": "feed", "rice_out": "feed",
        "message": "talk", "backchannel": "talk",
    }
    if who in PARTNERS and op in ("message", "backchannel"):
        return "partner"
    return table.get(op)


def build_day(day):
    """把一天的账本/对话事件整理成事件记忆。返回本日新事件列表（不落盘）。"""
    rows_by_id = {}
    first_seen = set()
    # 已有历史里出现过的 kind 也算“不是第一次”
    for old in _events():
        first_seen.add(old.get("kind"))
    for r in _ledger_rows(day):
        op = str(r.get("op") or "")
        raw = str(r.get("verbatim") or "")
        m = _SPEAK_RE.match(raw)
        if m:
            who = _norm_who(m.group(1)) or _norm_who(r.get("who"))
            raw = raw[m.end():]
        else:
            who = _norm_who(r.get("who"))
        verb = _clean(raw)
        at = _f(r.get("at"))
        if not at:
            continue
        channel = str(r.get("channel") or "")
        if channel == "home":
            if op in ("home_wake", "home_sleep", "home_voice"):
                rec_kind = "voice" if op == "home_voice" else None
            elif op == "home_draw" or (r.get("trace_url") and "draw-" in str(r.get("trace_url"))):
                rec_kind = "draw"
            elif op == "home_play":
                rec_kind = "play"
            elif op == "home_feed":
                rec_kind = "feed"
                who = who or "主人"
            elif op == "home_bath":
                rec_kind = "bath"
                who = who or "主人"
            elif op == "home_fact":
                rec_kind = "fact"
                who = who or "主人"
            elif op == "home_note":
                rec_kind = "note"
                who = who or "主人"
                verb = _clean(re.split(r"便签[：:]", verb)[-1] if "便签" in verb else verb)
            elif op in ("home_act", "home_avoid", "home_quiet"):
                rec_kind = "act" if who == "主人" else "play"
            elif op in ("home_wait", "home_greet", "home_rest", "home_ask"):
                rec_kind = "play"
            elif op in ("home_observe", "home_explore", "home_collect", "home_draw"):
                rec_kind = "play"
            else:
                rec_kind = None
            if rec_kind == "voice" and not verb:
                rec_kind = None
        else:
            rec_kind = _chat_kind(op, who)
            if rec_kind == "photo":
                verb = _clean(re.sub(r"^(?:(?:\[照片\]|【手机】)\s*)+", "", verb))
            if rec_kind == "partner":
                who = who or "陌生人"
        if not rec_kind or not verb:
            continue
        if rec_kind == "talk" and (len(verb) < 2
                                   or not re.search(r"[\u4e00-\u9fffA-Za-z]", verb)):
            continue
        rec = {
            "id": _id(who or "小鲸", op, at, verb),
            "at": at, "day": _day_key(at), "kind": rec_kind,
            "who": who or "小鲸", "op": op, "text": verb,
            "quote": _clean(r.get("verbatim"), 40),
            "src": "home" if channel == "home" else "chat",
            "ref": r.get("event_id") or "",
        }
        if r.get("forced"):
            rec["forced"] = True
            if r.get("her_stance"):
                rec["stance"] = str(r.get("her_stance"))
        _add(rows_by_id, rec, first_seen)
        hl = _clean(r.get("her_line"), MAX_TEXT) if channel == "home" else ""
        if hl and len(hl) >= 2 and rec_kind != "talk":
            trec = {
                "id": _id("小鲸", "say", at + 0.001, hl),
                "at": at + 0.001, "day": _day_key(at), "kind": "talk",
                "who": "小鲸", "op": "say", "text": hl, "quote": hl[:40],
                "src": "home", "ref": r.get("event_id") or "",
            }
            _add(rows_by_id, trec, first_seen)
    for r in _read_jsonl(TURNS):
        at = _f(r.get("at"))
        if not at or _day_key(at) != day:
            continue
        reply = _clean(r.get("assistant"), MAX_TEXT)
        if len(reply) < 2 or not re.search(r"[\u4e00-\u9fffA-Za-z]", reply):
            continue
        rec = {
            "id": _id("小鲸", "say", at, reply),
            "at": at, "day": day, "kind": "talk", "who": "小鲸",
            "op": "say", "text": reply, "quote": reply[:40],
            "src": "chat", "ref": "",
        }
        _add(rows_by_id, rec, first_seen)
    return list(rows_by_id.values())


def build_diary(day):
    out = []
    seen = set()
    rows_by_id = {}
    for old in _events():
        seen.add(old.get("kind"))
    for r in _read_jsonl(DIARY):
        if str(r.get("date") or "") != day:
            continue
        text = _clean(r.get("text"), 90)
        if not text:
            continue
        rec = {"id": "d-" + hashlib.sha1((day + text[:20]).encode("utf-8")).hexdigest()[:12],
               "at": _f(r.get("at")), "day": day, "kind": "diary",
               "who": "小鲸", "op": "diary", "text": text, "quote": text[:40],
               "src": "diary", "ref": ""}
        _add(rows_by_id, rec, seen)
    return list(rows_by_id.values())


BACKSTORY = [
    ("before-street", "住在街上的纸盒里，没人要，饿得哭。"),
    ("before-ex", "前主人的事你记不清了，只觉得自己没啥用，被丢下了。"),
    ("before-now", "现在主人给你洗了澡、喂饱饭；你有一张暖和小床。"),
    ("before-habit", "你有时会偷偷跑到主人睡觉的地方。"),
    ("before-rice", "你的底线是大白饭：没有大白饭不行。"),
]
HISTORY_Q = ("以前", "之前", "前主人", "纸盒", "街上", "丢掉", "丢下", "丢弃",
             "不要我", "来我家之前", "小时候")


def seed_backstory():
    """来这个家之前的身世：一次性写进记忆，pinned、没有日期、永不淡出。"""
    have = {r.get("id") for r in _events()}
    added = 0
    for rid, text in BACKSTORY:
        if rid in have:
            continue
        rec = {"id": rid, "at": 0, "day": "", "kind": "before", "who": "小鲸",
               "op": "backstory", "text": text, "quote": text, "src": "backstory",
               "ref": "", "pinned": True, "first_time": True, "salience": 95}
        _append(EVENTS, rec)
        have.add(rid)
        added += 1
    return added


def build_turn_photos():
    """补账本里没有的老照片：直接看对话记录里她真收到过的 [照片]。"""
    have = {(r.get("day"), r.get("text")) for r in _events() if r.get("kind") == "photo"}
    out = []
    seen = set()
    rows_by_id = {}
    for r in _read_jsonl(TURNS):
        u = str(r.get("user") or "")
        if not u.startswith("[照片]"):
            continue
        at = _f(r.get("at"))
        cap = _clean(re.sub(r"^(?:(?:\[照片\]|【手机】)\s*)+", "", u))
        if not at or not cap:
            continue
        day = _day_key(at)
        if (day, cap) in have or (day, cap) in seen:
            continue
        seen.add((day, cap))
        rec = {"id": _id("主人", "photo", at, cap), "at": at, "day": day,
               "kind": "photo", "who": "主人", "op": "photo", "text": cap,
               "quote": cap, "src": "turns", "ref": ""}
        first = not any(e.get("kind") == "photo" for e in _events())
        if first:
            rec["first_time"] = True
        rec["salience"] = min(100, BASE_SAL["photo"] + (20 if first else 0))
        rows_by_id[rec["id"]] = rec
    out = list(rows_by_id.values())
    return out


def _lock_path():
    return os.path.join(DIR, "events.lock")


def _locked(timeout=10.0):
    lock = _lock_path()
    os.makedirs(DIR, exist_ok=True)
    start = time.time()
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return True
        except OSError as e:
            if e.errno != errno.EEXIST:
                return False
            try:
                if time.time() - os.path.getmtime(lock) > 10:
                    os.remove(lock)
                    continue
            except OSError:
                pass
            if time.time() - start > timeout:
                return False
            time.sleep(0.05)


def _unlock():
    try:
        os.remove(_lock_path())
    except OSError:
        pass


def ensure_built(now=None):
    """增量构建：补齐还没进事件记忆的账本日和日记。启动/节拍里调用，幂等。"""
    # 多个服务可能同时进来：跨进程加锁，拿不到就这轮跳过、下一拍再建
    if not _locked():
        return 0
    try:
        return _ensure_built_locked(now)
    finally:
        _unlock()


def _ensure_built_locked(now=None):
    now = time.time() if now is None else now
    st = _state()
    days = set(st.get("days") or [])
    have = {r.get("id") for r in _events()}
    added = 0
    files = sorted(glob.glob(os.path.join(LEDGER_ROOT, "events-*.jsonl")))
    backfill_talk = not st.get("talk_built")
    turn_days = {_day_key(r.get("at")) for r in _read_jsonl(TURNS) if r.get("at")}
    ledger_days = {os.path.basename(p)[len("events-"):-len(".jsonl")] for p in files}
    for day in sorted(ledger_days | turn_days):
        if day in days and day != _day_key(now) and not backfill_talk:
            continue
        fresh = [r for r in build_day(day) if r.get("id") not in have]
        if fresh:
            for r in fresh:
                _append(EVENTS, r)
                have.add(r.get("id"))
            added += len(fresh)
        days.add(day)
    if backfill_talk:
        st["talk_built"] = True
    diary_days = {r.get("date") for r in _read_jsonl(DIARY) if r.get("date")}
    done_d = set(st.get("diaries") or [])
    for day in sorted(diary_days):
        if day in done_d:
            continue
        fresh = [r for r in build_diary(day) if r.get("id") not in have]
        for r in fresh:
            _append(EVENTS, r)
            have.add(r.get("id"))
        added += len(fresh)
        done_d.add(day)
    if not st.get("backstory"):
        added += seed_backstory()
        st["backstory"] = True
    if not st.get("turn_photos"):
        for rec in build_turn_photos():
            _append(EVENTS, rec)
            added += 1
        st["turn_photos"] = True
    st["days"] = sorted(days)
    st["diaries"] = sorted(done_d)
    _save_state(st)
    return added


def day_summary(day, rows=None):
    """日结只取她自己过日子的实事（做事/被喂/洗澡/画画）和自己的话，不取主人/陌生人原话、便签。"""
    if rows is None:
        rows = _events()
    base = [r for r in rows if r.get("day") == day and r.get("kind") not in ("day", "before")]
    primary = [r for r in base if r.get("kind") in DAY_KINDS and r.get("who") in ("小鲸", "主人")]
    own = [r for r in base if r.get("kind") == "talk" and r.get("who") == "小鲸"
           and r.get("op") == "say"
           and not re.search(r"[\uac00-\ud7af\u3040-\u30ffA-Za-z]", str(r.get("text") or ""))]
    key = lambda r: (-_f(r.get("salience")), -_f(r.get("at")))
    picks, seen = [], set()
    for r in sorted(primary, key=key) + sorted(own, key=key):
        t = _fmt(r)
        if not t or t in seen:
            continue
        seen.add(t)
        picks.append(t)
        if len(picks) >= 3:
            break
    return _clean("；".join(picks), 120)


def consolidate(day):
    """把一天里最值得记的几件整理成一条 day 事件；同一天再巩固会刷新正文，晚些发生的事不漏。"""
    text = day_summary(day)
    if not text:
        return None
    rid = "day-" + day
    if not _locked():
        return rid if any(r.get("id") == rid for r in _events()) else None
    try:
        rows = _events()
        for r in rows:
            if r.get("id") == rid:
                if r.get("text") != text:
                    r["text"] = text
                    _write_jsonl(EVENTS, rows)
                return rid
        rec = {"id": rid, "at": time.mktime(time.strptime(day + " 21:00", "%Y-%m-%d %H:%M")),
               "day": day, "kind": "day", "who": "小鲸", "op": "day",
               "text": text, "quote": "", "src": "consolidate", "ref": ""}
        rec["salience"] = BASE_SAL["day"]
        _append(EVENTS, rec)
        return rid
    finally:
        _unlock()


def _hits(now=None):
    now = time.time() if now is None else now
    last = {}
    for r in _read_jsonl(HITS):
        rid = r.get("id")
        at = _f(r.get("at"))
        if rid and at and (rid not in last or at > last[rid]):
            last[rid] = at
    return last


def note_hit(rid, now=None):
    try:
        _append(HITS, {"id": rid, "at": time.time() if now is None else now})
    except OSError:
        pass


def forget(now=None):
    """低重要度、30 天没被想起的事件淡出到归档（可回退）。首次/重要/近 30 天命中留。"""
    now = time.time() if now is None else now
    rows = _events()
    hits = _hits(now)
    keep, fade = [], []
    for r in rows:
        rid = r.get("id")
        sal = _f(r.get("salience"))
        at = _f(r.get("at"))
        hit = hits.get(rid, 0)
        old = (now - at) > KEEP_DAYS * 86400
        touched = (now - hit) < KEEP_DAYS * 86400
        if r.get("pinned") or r.get("first_time") or sal >= 60 or not old or touched or r.get("kind") == "day":
            keep.append(r)
        elif sal >= FADE_MIN:
            keep.append(r)
        else:
            fade.append(r)
    if fade:
        by_month = {}
        for r in fade:
            m = time.strftime("%Y-%m", time.localtime(_f(r.get("at"))))
            by_month.setdefault(m, []).append(r)
        for m, rs in by_month.items():
            path = os.path.join(DIR, "faded-%s.jsonl" % m)
            for r in rs:
                _append(path, {"faded": True, "from": "events", **r})
        _write_jsonl(EVENTS, keep)
    return len(fade)


def _qvec(text):
    import urllib.request
    body = json.dumps({"texts": [text]}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(EMBED_URL, data=body, method="POST")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    try:
        with urllib.request.urlopen(req, timeout=1.5) as r:
            vs = json.loads(r.read().decode("utf-8")).get("vectors") or []
        return vs[0] if vs else []
    except Exception:
        return []


def _bigrams(s):
    s = re.sub(r"\s+", "", s or "")
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _pick_day(u, now):
    if "前天" in u:
        return _day_key(now - 2 * 86400), "前天"
    if "昨天" in u or "昨晚" in u:
        return _day_key(now - 86400), "昨天"
    return _day_key(now), "今天"


def _fmt(r):
    kind = r.get("kind")
    text = str(r.get("text") or "")
    if kind == "partner":
        text = re.sub(r"^\s*[\[【]\s*陌生人\s*[\]】]\s*", "", text)
    text = text[:40]
    who = r.get("who") or ""
    if kind == "talk":
        if who == "小鲸":
            return "你说「%s」" % text
        return "%s说「%s」" % (who or "主人", text)
    if kind == "photo":
        return "主人发来照片「%s」" % text
    if kind == "feed":
        actor = who if who and who != "小鲸" else "主人"
        return "%s喂你吃了%s" % (actor, "小饼干" if "饼干" in text else "大白饭")
    if kind == "bath":
        if r.get("forced"):
            return text if text.startswith(("主人", "你")) else "主人把你抱进浴盆洗了澡"
        return "主人给你放了洗澡水"
    if kind == "fact":
        return text
    if kind == "note":
        return "主人在门口留了便签「%s」" % text
    if kind == "partner":
        return "%s来找你说：%s" % (who or "陌生人", text)
    if kind in ("play", "draw"):
        return text if text.startswith(("你", "主人", "我")) else ("你" + text)
    if kind == "act":
        return text if text.startswith("主人") else ("主人" + text)
    if kind == "rule":
        return "主人定了一条规矩：%s" % text
    return text


def retrieve(q, speaker=None, now=None, topk=3, budget=180):
    """返回 (items, coverage, reason)。coverage: ok / never / not_now / unknown。"""
    now = time.time() if now is None else now
    u = str(q or "")
    rows = [r for r in _events() if r.get("kind") not in ("day", "diary")]
    days = [r for r in _events() if r.get("kind") == "day"]
    want_photo = any(k in u for k in PHOTO_Q)
    want_out = any(k in u for k in OUT_Q)
    want_shared = any(k in u for k in SHARED_Q) or any(k in u for k in TEMP_Q)
    temporal = any(k in u for k in TEMP_Q)
    if speaker == "陌生人":
        rows = [r for r in rows if r.get("who") in ("陌生人", "小鲸")]
    lines = []
    if want_out:
        lines.append("你记得：你一直住在家里，没有跟主人出去过；外面的事都是主人拍成照片给你看的。")
    DRAW_Q = ("画过", "画的", "你画", "画了什么", "画了啥", "画画", "涂鸦")
    if any(k in u for k in DRAW_Q) and not any(k in u for k in PHOTO_Q):
        dr = [r for r in rows if r.get("kind") == "draw"]
        dr.sort(key=lambda r: -_f(r.get("at")))
        if dr:
            out = []
            for r in dr[:2]:
                line = "%s %s" % (time.strftime("%m-%d", time.localtime(_f(r.get("at")))), _fmt(r))
                out.append(line)
                note_hit(r.get("id"), now)
            return out, "ok", {"route": "draw", "n": len(out)}
        return ["你记得：你还没在家里画过画呢。"], "never", {"route": "draw", "n": 0}
    if any(k in u for k in HISTORY_Q) and not any(k in u for k in PHOTO_Q):
        book = [r for r in rows if r.get("kind") == "before"]
        qb = _bigrams(u)
        book.sort(key=lambda r: -len(qb & _bigrams(str(r.get("text") or ""))))
        if book:
            out = []
            for r in book:
                t = str(r.get("text") or "")
                if t.startswith("现在"):
                    out.append("你记得：%s" % t)
                else:
                    out.append("你记得（很久以前，来这个家之前）：%s" % t)
                note_hit(r.get("id"), now)
            return out[:3], "ok", {"route": "backstory", "n": len(out)}
        return ["你记得：以前的事想不起来了，可以说记不清，不要编。"], "unknown", {"route": "backstory", "n": 0}
    VISIT_Q = ("来过", "来了", "来缸", "缸边", "来家里", "坐下", "喂我", "留了", "便签", "陪我")
    ACT_Q = ("干嘛", "干什么", "干了什么", "做什么", "做了什么", "忙什么", "玩什么", "玩了什么")
    if "主人" in u and any(k in u for k in VISIT_Q):
        day, label = _pick_day(u, now)
        vis = [r for r in rows if r.get("day") == day and r.get("who") == "主人"
               and r.get("src") == "home"]
        if vis:
            vis.sort(key=lambda r: -_f(r.get("at")))
            picks = vis[:2]
            parts = []
            for r in picks:
                hm = time.strftime("%H:%M", time.localtime(_f(r.get("at"))))
                parts.append("%s %s" % (hm, _fmt(r)))
            lines.append("你记得（%s）：主人来过，%s。" % (label, "；".join(parts)))
            for r in picks:
                note_hit(r.get("id"), now)
            if want_out:
                return lines, "ok", {"route": "visit", "n": len(picks)}
            return lines, "ok", {"route": "visit", "n": len(picks)}
        lines.append("你记得（%s）：主人还没到缸边来过。" % label)
        return lines, "never", {"route": "visit", "n": 0}
    if any(k in u for k in ACT_Q) and any(k in u for k in ("在家", "家里", "缸", "刚才", "刚刚", "今天", "昨天", "前天", "做什么")):
        day, label = _pick_day(u, now)
        mine = [r for r in rows if r.get("day") == day
                and r.get("kind") in ("play", "act", "talk", "pet", "feed", "bath", "draw", "note", "fact")
                and r.get("who") in ("小鲸", "主人")]
        if mine:
            mine.sort(key=lambda r: -_f(r.get("at")))
            recent = ("刚才" in u or "刚刚" in u) and (now - _f(mine[0].get("at")) <= 3 * 3600)
            lab = "刚才" if recent else label
            picks = mine[:3]
            parts = []
            for r in picks:
                hm = time.strftime("%H:%M", time.localtime(_f(r.get("at"))))
                parts.append("%s %s" % (hm, _fmt(r)))
            lines.append("你记得（%s）：%s。" % (lab, "；".join(parts)))
            for r in picks:
                note_hit(r.get("id"), now)
            return lines, "ok", {"route": "home", "n": len(picks)}
        if any(k in u for k in ("做什么", "干嘛", "干了什么")):
            lines.append("你记得（%s）：没想起特别的事，只说没有就好。" % label)
            return lines, "unknown", {"route": "home", "n": 0}
    TALK_Q = ("说了什么", "说什么", "说了啥", "说过什么", "说过啥", "聊了什么",
              "聊什么", "聊了啥", "讲了什么")
    FEED_Q = ("吃了什么", "吃什么了", "谁喂", "喂你", "喂的什么", "喂了什么",
              "吃上饭", "吃过饭", "吃饭了吗", "吃到饭")
    if any(k in u for k in FEED_Q) and not want_photo:
        day, label = _pick_day(u, now)
        feeds = [r for r in rows if r.get("day") == day and r.get("kind") == "feed"]
        feeds.sort(key=lambda r: -_f(r.get("at")))
        if feeds:
            picks = feeds[:2]
            parts = []
            for r in picks:
                hm = time.strftime("%H:%M", time.localtime(_f(r.get("at"))))
                parts.append("%s %s" % (hm, _fmt(r)))
            lines.append("你记得（%s）：%s。" % (label, "；".join(parts)))
            for r in picks:
                note_hit(r.get("id"), now)
            return lines, "ok", {"route": "feed", "n": len(picks)}
        lines.append("你记得（%s）：还没吃到饭呢。" % label)
        return lines, "never", {"route": "feed", "n": 0}
    if any(k in u for k in TALK_Q) and not want_photo:
        day, label = _pick_day(u, now)
        talk = [r for r in rows if r.get("day") == day and r.get("kind") == "talk"
                and r.get("who") in ("小鲸", "主人")]
        if speaker == "陌生人":
            talk += [r for r in rows if r.get("day") == day and r.get("kind") == "partner"
                     and r.get("who") == "陌生人"]
        if talk:
            talk.sort(key=lambda r: _f(r.get("at")))
            picks = talk[-4:]
            parts = []
            for r in picks:
                hm = time.strftime("%H:%M", time.localtime(_f(r.get("at"))))
                parts.append("%s %s" % (hm, _fmt(r)))
            lines.append("你记得（%s）：%s。" % (label, "；".join(parts)))
            for r in picks:
                note_hit(r.get("id"), now)
            return lines, "ok", {"route": "talk", "n": len(picks)}
        lines.append("你记得（%s）：没想起说过什么特别的话，记不清就说记不清。" % label)
        return lines, "unknown", {"route": "talk", "n": 0}
    q = _bigrams(u)
    qv = _qvec(u) if rows else []
    vecs = {}
    if qv:
        for r in _read_jsonl(EV_VEC):
            if r.get("id") and r.get("v"):
                vecs[r["id"]] = r["v"]
    if want_out and not want_photo:
        pics = [r for r in rows if r.get("kind") == "photo"]
        pics.sort(key=lambda r: -_f(r.get("at")))
        for r in pics[:2]:
            text = _fmt(r)
            if text and not text.startswith("主人发来照片「（"):
                lines.append("%s %s" % (time.strftime("%m-%d", time.localtime(_f(r.get("at")))), text))
                note_hit(r.get("id"), now)
        return lines, "ok", {"route": "outing", "n": len(lines) - 1}
    if any(k in u for k in ("一起", "玩过", "做过", "干过")):
        allowed = ("play", "feed", "bath", "note", "talk")
        rows = [r for r in rows if r.get("kind") in allowed]
        if temporal:
            day_q, lab = _pick_day(u, now)
            same_day = [r for r in rows if r.get("day") == day_q
                        and r.get("who") in ("小鲸", "主人")]
            if same_day:
                same_day.sort(key=lambda r: -_f(r.get("at")))
                picks = same_day[:3]
                parts = []
                for r in picks:
                    hm = time.strftime("%H:%M", time.localtime(_f(r.get("at"))))
                    parts.append("%s %s" % (hm, _fmt(r)))
                lines.append("你记得（%s）：%s。" % (lab, "；".join(parts)))
                for r in picks:
                    note_hit(r.get("id"), now)
                return lines, "ok", {"route": "shared", "n": len(picks)}
            lines.append("你记得（%s）：没想起一起做过什么特别的事，记不清就说记不清。" % lab)
            return lines, "unknown", {"route": "shared", "n": 0}
    hint = None
    if want_photo:
        hint = "photo"
    scored = []
    for r in rows:
        kind = r.get("kind")
        if hint and kind != hint:
            continue
        days_ago = max(0.0, (now - _f(r.get("at"))) / 86400.0)
        lex = len(q & _bigrams(str(r.get("text") or ""))) / max(4.0, len(q) or 1)
        cos = 0.0
        v = vecs.get(r.get("id"))
        if qv and v and len(v) == len(qv):
            cos = sum(a * b for a, b in zip(qv, v))
        rec = 0.0 if days_ago > 120 else (0.15 * (2.718 ** (-days_ago / 30.0)))
        sal = _f(r.get("salience")) / 100.0
        score = 0.45 * max(0.0, cos) + 0.25 * lex + rec + 0.15 * sal
        scored.append((score, r))
    scored.sort(key=lambda x: -x[0])
    picked = []
    seen_text = set()
    for score, r in scored:
        if hint is None and score < 0.18 and not temporal and not want_shared:
            continue
        if hint is None and score < 0.12:
            continue
        text = _fmt(r)
        if not text or text in seen_text:
            continue
        if hint == "photo" and any(b in text for b in ("照片有点模糊", "这张照片里")):
            continue
        seen_text.add(text)
        picked.append(r)
        if len(picked) >= topk:
            break
    if picked:
        for r in picked:
            line = "%s %s" % (time.strftime("%m-%d", time.localtime(_f(r.get("at")))), _fmt(r))
            if len("- " + line) + sum(len(x) for x in lines) > budget:
                break
            lines.append(line)
            note_hit(r.get("id"), now)
        return lines, "ok", {"route": "events", "n": len(picked)}
    if want_photo:
        lines.append("你记得：主人还没给你发过照片。")
        return lines, "never", {"route": "events", "n": 0}
    if temporal and days:
        d = sorted(days, key=lambda r: -_f(r.get("at")))[0]
        line = "%s %s" % (d.get("day"), str(d.get("text"))[:40])
        lines.append(line)
        return lines, "not_now", {"route": "events-day", "n": 1}
    if want_shared or temporal:
        lines.append("你记得：这件事想不起来了，可以说记不清，不要编。")
        return lines, "unknown", {"route": "events", "n": 0}
    return [], "unknown", {"route": "events", "n": 0}


def why(q, speaker=None, now=None):
    items, cov, meta = retrieve(q, speaker, now=now)
    print("query:", q)
    print("coverage:", cov, "meta:", meta)
    for x in items:
        print(" -", x)
    rows = [r for r in _events() if r.get("kind") not in ("day", "diary")]
    dist = {}
    for r in rows:
        dist[r.get("kind")] = dist.get(r.get("kind"), 0) + 1
    print("events:", len(rows), dist)


def _embed_all(limit=400):
    import urllib.request
    rows = _events()
    have = {r.get("id") for r in _read_jsonl(EV_VEC)}
    todo = [r for r in rows if r.get("id") not in have][-limit:]
    added = 0
    for i in range(0, len(todo), 16):
        batch = todo[i:i + 16]
        texts = ["%s %s %s %s" % (_fmt(r), r.get("text") or "", r.get("quote") or "",
                                  time.strftime("%m-%d", time.localtime(_f(r.get("at")))))
                 for r in batch]
        body = json.dumps({"texts": texts}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(EMBED_URL, data=body, method="POST")
        req.add_header("Content-Type", "application/json; charset=utf-8")
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                vs = json.loads(resp.read().decode("utf-8")).get("vectors") or []
        except Exception as e:
            print("embed fail:", e)
            break
        for r, v in zip(batch, vs):
            _append(EV_VEC, {"id": r.get("id"), "v": v})
            added += 1
    print("embedded", added)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if "--build" in args:
        print("added", ensure_built())
    if "--consolidate" in args:
        day = args[args.index("--consolidate") + 1] if args.index("--consolidate") + 1 < len(args) else _day_key(time.time())
        print("day", consolidate(day))
    if "--forget" in args:
        print("faded", forget())
    if "--embed" in args:
        _embed_all()
    if "--why" in args:
        i = args.index("--why")
        why(args[i + 1] if i + 1 < len(args) else "")
