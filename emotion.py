# -*- coding: utf-8 -*-
"""小鲸的情绪 episode：事件评估 → 离散情绪 → 按真实时间衰减/被安抚。

只写本目录 ping/。设计依据：
- 两岁：目标被挡住且还能反抗 → 生气；失去/没办法 → 难过；陌生人/分离 → 害怕；
  一次发脾气的常见时长是几分钟，靠安抚/转移很快下来，不做跨天记仇。
- 同类事件取“衰减后的较大值 + 少量叠加”，不线性相加。
- 同时只取一个主导情绪（两岁不能同时体验矛盾情绪），其余只留在状态里。
"""
import copy
import json
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "ping", "emotion.json")
SELF_MSGS = os.path.join(HERE, "memory", "self_msgs.jsonl")
TURNS = os.path.join(HERE, "memory", "turns.jsonl")
LEDGER_ROOT = os.environ.get("LEDGER_ROOT") or os.path.join(HERE, "ledger")

TYPES = {
    "anger":   {"label": "生气", "half": 4.0,  "max": 30.0,  "floor": 0.16, "w": 1.00},
    "wronged": {"label": "委屈", "half": 9.0,  "max": 60.0,  "floor": 0.12, "w": 0.95},
    "sad":     {"label": "难过", "half": 22.0, "max": 120.0, "floor": 0.08, "w": 0.90},
    "fear":    {"label": "害怕", "half": 9.0,  "max": 45.0,  "floor": 0.10, "w": 1.00},
    "joy":     {"label": "开心", "half": 10.0, "max": 60.0,  "floor": 0.0,  "w": 0.80},
    "calm":    {"label": "安心", "half": 30.0, "max": 120.0, "floor": 0.0,  "w": 0.70},
}
NEG = ("anger", "wronged", "sad", "fear")
NEG_OPS = ("tease", "deny", "correct", "leave", "rice_out", "reject",
           "take_food", "promise_broken")
SHOW = 0.28
IGNORE_MIN = 30.0
PROMISE_GRACE = 10.0
PROMISE_MAX_LATE = 6 * 3600
MAX_SEEN = 3000
MAX_EPISODES = 6
SOFT_EMOJI_RE = re.compile(r"[😊🙂😄😁😆🥰❤️💕🤗☺]")
AFFECTION_NAME_RE = re.compile(
    r"(?:小|傻|笨|坏|乖)([\u4e00-\u9fff])\1|小胖鲸|胖鲸|小胖|小懒鲸|鲸鲸|宝宝")
RESIDUE_WINDOW = 240.0

PROMISE_RE = re.compile(
    r"(?:我\s*)?(马上|这就|等会儿|等一会儿|等一会|等一下|一会儿|待会儿|待会|晚点)"
    r"[^。！？!?，,]{0,12}(回来陪你|回来|陪你|来陪你|喂你|喂饭|给你带饭|给你带|带饭|带你玩|来找你|来看你|找你)")


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else default
    except Exception:
        return default


def _write_json(path, obj):
    tmp = path + ".tmp"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _rows(path):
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
                    pass
    except OSError:
        pass
    return rows


def _clip(s, n=26):
    s = re.sub(r"\s+", "", s or "")
    return s[:n]


def _self_ids():
    ids = []
    for r in _rows(SELF_MSGS):
        at = float(r.get("at") or 0)
        if at:
            ids.append("self:%d" % int(at * 1000))
    return ids


def _blank(now):
    return {"since": now, "seen": _self_ids(), "episodes": [], "promises": [],
            "updated": now}


def _load(now, create=False):
    st = _read_json(STATE, None)
    if not st:
        st = _blank(now)
        if create:
            _write_json(STATE, st)
        return st
    st.setdefault("since", 0.0)
    st.setdefault("seen", [])
    st.setdefault("episodes", [])
    st.setdefault("promises", [])
    return st


def _save(st, now):
    st["updated"] = now
    st["seen"] = st["seen"][-MAX_SEEN:]
    _write_json(STATE, st)


def _current(ep, now):
    try:
        age = max(0.0, (now - float(ep.get("at") or 0)) / 60.0)
        cfg = TYPES.get(ep.get("type"))
        if not cfg or age > cfg["max"]:
            return 0.0
        half = float(ep.get("half") or cfg["half"])
        i = float(ep.get("i0") or 0) * (0.5 ** (age / half))
        if cfg["floor"] and not ep.get("resolved"):
            i = max(i, cfg["floor"] * max(0.0, 1.0 - age / cfg["max"]))
        return min(1.0, i)
    except Exception:
        return 0.0


def _tone_soft(t):
    """逗你时语气是笑的/带着亲昵小名，就不是真凶。返回 0~1。"""
    s = 0.0
    if SOFT_EMOJI_RE.search(t or ""):
        s = max(s, 0.6)
    if AFFECTION_NAME_RE.search(t or ""):
        s = max(s, 0.8)
    return min(1.0, s)


def _warm_address(t):
    t = t or ""
    if AFFECTION_NAME_RE.search(t):
        return True
    return bool(SOFT_EMOJI_RE.search(t)) and len(t.strip()) <= 8


def _add(st, typ, i, target, cause, op, at, reps=1, half=None):
    if typ not in TYPES or i <= 0:
        return
    best = None
    for ep in st["episodes"]:
        if ep.get("type") != typ or ep.get("target") != target:
            continue
        cur = _current(ep, at)
        if cur <= 0.02:
            continue
        if best is None or cur > _current(best, at):
            best = ep
    if best is not None:
        cur = _current(best, at)
        bump = 0.08 if best.get("resolved") else 0.0
        best["i0"] = min(1.0, max(cur, i) + 0.15 * min(cur, i) + bump)
        best["at"] = at
        best["cause"] = cause or best.get("cause") or ""
        best["op"] = op or best.get("op") or ""
        best["reps"] = int(best.get("reps") or 1) + 1
        best.setdefault("born", best.get("at") or at)
        if half:
            best["half"] = max(float(best.get("half") or 0), float(half))
        best["resolved"] = False
        return
    row = {"type": typ, "target": target, "cause": cause or "",
           "op": op or "", "at": at, "i0": min(1.0, float(i)),
           "reps": reps, "resolved": False, "born": at}
    if half:
        row["half"] = float(half)
    st["episodes"].append(row)


def _soften(st, types, k, now, match=None):
    keep = []
    for ep in st["episodes"]:
        if ep.get("type") in types and not ep.get("resolved") and (match is None or match(ep)):
            cur = _current(ep, now)
            new = cur * (1.0 - k)
            # 刚被惹到 90 秒内，抱一抱也还哼着：生气先压到 0.40，不立刻算哄好
            if (ep.get("type") == "anger" and cur >= 0.40 and new < 0.40
                    and now - float(ep.get("born") or ep.get("at") or 0) < 90):
                ep["i0"] = 0.40
                ep["at"] = now
                keep.append(ep)
                continue
            if new < 0.06:
                born = float(ep.get("born") or ep.get("at") or 0)
                if ep.get("type") in NEG and now - born < RESIDUE_WINDOW:
                    # 刚被哄好还留一点小别扭（很淡，只当余味，不当没解决的事）
                    new = 0.14
                else:
                    continue
            ep["i0"] = new
            ep["at"] = now
            ep["resolved"] = True
        keep.append(ep)
    st["episodes"] = keep


def _food_ep(ep):
    if ep.get("op") in ("take_food", "rice_out"):
        return True
    return bool(re.search(r"饭|吃|饿|食", ep.get("cause") or ""))


def _specific_repair(text):
    t = text or ""
    if not re.search(r"对不起|抱歉|我错了|是我不好|不该|不应该", t):
        return False
    return bool(re.search(r"饭|抢|拿|吃|笑|凶|说|答应|回来|陪|骗|吼|不要你|丢|送走|讨厌|烦|不爱", t))


def _apply(st, op, text, speaker, now, soften_only=False):
    t = text or ""
    cause = _clip(t)
    if speaker == "陌生人":
        _add(st, "fear", 0.50, "陌生人", "有陌生人来", op, now)
        if op == "take_food":
            _add(st, "anger", 0.35, "陌生人", cause or "陌生人抢饭", op, now)
        return
    if op == "feed":
        _add(st, "joy", 0.50, speaker, cause or "给你饭", op, now)
        _add(st, "calm", 0.40, speaker, cause or "给你饭", op, now)
        _soften(st, ("sad", "fear", "anger"), 0.65, now, match=_food_ep)
    elif op == "reject":
        _add(st, "sad", 0.65, speaker, cause or "主人说不要我了", op, now)
        _add(st, "fear", 0.50, speaker, cause or "主人说不要我了", op, now)
        _add(st, "wronged", 0.35, speaker, cause or "主人说不要我了", op, now)
        _add(st, "anger", 0.20, speaker, cause or "主人说不要我了", op, now)
    elif op == "take_food":
        _add(st, "anger", 0.75, speaker, cause or "大白饭被拿走了", op, now)
        _add(st, "sad", 0.30, speaker, cause or "大白饭被拿走了", op, now)
    elif op == "pet":
        if soften_only:
            # 同一轮里刚被逗/被拒：抱只是安抚，不能把“安心”顶到生气前面
            _soften(st, ("anger",), 0.30, now)
            _soften(st, ("wronged",), 0.20, now)
            return
        _add(st, "calm", 0.55, speaker, cause or "被抱抱", op, now)
        _add(st, "joy", 0.35, speaker, cause or "被抱抱", op, now)
        _soften(st, ("anger", "wronged", "sad", "fear"), 0.55, now)
    elif op == "deny":
        _add(st, "wronged", 0.32, speaker, cause or "想被摸，没被摸", op, now)
        _add(st, "sad", 0.12, speaker, cause or "想被摸，没被摸", op, now)
    elif op == "praise":
        _add(st, "joy", 0.55, speaker, cause or "被夸了", op, now)
        _add(st, "calm", 0.20, speaker, cause or "被夸了", op, now)
        _soften(st, ("wronged",), 0.25, now)
    elif op == "play":
        _add(st, "joy", 0.60, speaker, cause or "一起玩", op, now)
        _soften(st, ("anger", "wronged", "sad"), 0.30, now)
    elif op == "return":
        hot = any(_current(ep, now) >= 0.30 for ep in st["episodes"]
                  if ep.get("type") in ("anger", "wronged", "sad", "fear"))
        _add(st, "joy", 0.35 if hot else 0.55, speaker,
             cause or "主人回来了", op, now)
        _add(st, "calm", 0.25 if hot else 0.50, speaker,
             cause or "主人回来了", op, now)
        _soften(st, ("fear", "sad"), 0.60, now)
    elif op == "repair":
        _add(st, "calm", 0.35, speaker, cause or "被哄了", op, now)
        _add(st, "joy", 0.20, speaker, cause or "被哄了", op, now)
        k = 0.70 if _specific_repair(t) else 0.45
        _soften(st, ("anger", "wronged"), k, now)
        _soften(st, ("sad", "fear"), k * 0.5, now)
    elif op == "leave":
        hour = time.localtime(now).tm_hour
        night = hour >= 21 or hour < 6
        _add(st, "sad", 0.45, speaker, cause or "主人出去了", op, now)
        _add(st, "fear", 0.50 if night else 0.35, speaker, cause or "主人出去了", op, now)
    elif op == "tease":
        if _warm_address(t) or _tone_soft(t) >= 0.5:
            # 主人笑着逗你、叫小名（傻鲸鲸/小憨憨）：是跟你玩，不是笑话你
            _add(st, "joy", 0.35, speaker, "主人逗你玩、跟你闹", op, now)
            _add(st, "calm", 0.25, speaker, "主人逗你玩、跟你闹", op, now)
        else:
            # 语气平平地笑话你：有点小不乐意，但很轻、一会儿就过去
            _add(st, "wronged", 0.38, speaker, cause or "被逗了", op, now)
            _add(st, "anger", 0.15, speaker, cause or "被逗了", op, now)
    elif op == "message" and speaker == "主人" and _warm_address(t):
        _add(st, "calm", 0.30, speaker, "主人叫了亲昵的小名", op, now)
        _soften(st, ("anger", "wronged"), 0.35, now)
    elif op == "correct":
        _add(st, "wronged", 0.45, speaker, cause or "被凶了", op, now)
        _add(st, "anger", 0.20, speaker, cause or "被凶了", op, now)
    elif op == "rice_out":
        _add(st, "sad", 0.55, "事", cause or "大白饭没了", op, now)
        _add(st, "fear", 0.35, "事", cause or "大白饭没了", op, now)
        if re.search(r"抢|拿走|我吃|偷吃|不给你|不许你", t):
            _add(st, "anger", 0.35, speaker, cause or "大白饭没了", op, now)
    elif op == "photo":
        _add(st, "joy", 0.40, speaker, cause or "看到照片", op, now)
        _add(st, "calm", 0.15, speaker, cause or "看到照片", op, now)


def _promise_kind(verb):
    if any(k in verb for k in ("喂", "饭", "吃")):
        return "feed"
    if any(k in verb for k in ("陪你", "带你玩", "找你", "来看你")):
        return "play"
    return "return"


def _capture_promise(st, text, speaker, now):
    if speaker != "主人" or not text or "我" not in text:
        return
    m = PROMISE_RE.search(text)
    if not m:
        return
    seg = text[m.start():m.end()]
    if re.search(r"不|别|没法|不能|改天|再说", seg):
        return
    kind = _promise_kind(m.group(2))
    minutes = 15 if m.group(1) in ("马上", "这就") else 30
    pid = "p:%d" % int(now * 1000)
    st["promises"] = [p for p in st["promises"] if p.get("kind") != kind or p.get("status") != "open"]
    st["promises"].append({"id": pid, "at": now, "due": now + minutes * 60,
                           "kind": kind, "text": _clip(text, 30), "status": "open"})
    st["promises"] = st["promises"][-4:]


def _broken(st, p, now, fresh=False):
    at = now if fresh else min(now, float(p.get("due") or now) + PROMISE_GRACE * 60)
    cause = "说好“%s”，没做到" % (p.get("text") or "")
    _add(st, "anger", 0.70, "主人", cause, "promise_broken", at, half=12.0)
    _add(st, "wronged", 0.40, "主人", cause, "promise_broken", at, half=12.0)
    _add(st, "sad", 0.25, "主人", cause, "promise_broken", at)


def _check_promises(st, now, op, speaker, fresh=False):
    for p in st.get("promises") or []:
        if p.get("status") != "open":
            continue
        due = float(p.get("due") or 0)
        late = now > due + PROMISE_GRACE * 60
        if late and now - due > PROMISE_MAX_LATE:
            p["status"] = "expired"
            continue
        fulfilled = False
        if speaker == "主人":
            if p.get("kind") == "return" and op not in ("take_food", "leave"):
                fulfilled = True
            elif p.get("kind") == "feed" and op == "feed":
                fulfilled = True
            elif p.get("kind") == "play" and op == "play":
                fulfilled = True
        if fulfilled:
            if late:
                _broken(st, p, now, fresh=fresh)
            p["status"] = "kept"
            continue
        if late:
            _broken(st, p, now, fresh=fresh)
            p["status"] = "broken"


def _check_ignored(st, now):
    hour = time.localtime(now).tm_hour
    if hour >= 23 or hour < 7:
        return False
    selfs = [r for r in _rows(SELF_MSGS) if float(r.get("at") or 0) >= float(st.get("since") or 0)]
    if not selfs:
        return False
    turns = _rows(TURNS)
    last_owner = 0.0
    for r in turns:
        who = r.get("who")
        if who not in (None, "", "主人"):
            continue
        last_owner = max(last_owner, float(r.get("at") or 0))
    fresh = [r for r in selfs
             if float(r.get("at") or 0) > last_owner
             and IGNORE_MIN * 60 <= now - float(r.get("at") or 0) <= 3 * 3600]
    if not fresh:
        return False
    ids = ["self:%d" % int(float(r["at"]) * 1000) for r in fresh]
    if all(i in st["seen"] for i in ids):
        return False
    reps = min(3, len(fresh))
    at = now
    if reps >= 2:
        _add(st, "sad", 0.38, "主人", "叫了主人好几次，没人应", "ignored", at, reps=reps)
        _add(st, "fear", 0.18, "主人", "叫了主人好几次，没人应", "ignored", at, reps=reps)
    else:
        _add(st, "sad", 0.32, "主人", "叫了主人，还没人应", "ignored", at)
        _add(st, "fear", 0.12, "主人", "叫了主人，还没人应", "ignored", at)
    st["seen"].extend(ids)
    return True


def _cleanup(st, now):
    eps = []
    for ep in st["episodes"]:
        i = _current(ep, now)
        if i >= 0.03:
            eps.append(ep)
    eps.sort(key=lambda e: -_current(e, now))
    st["episodes"] = eps[:MAX_EPISODES]
    st["promises"] = [p for p in st.get("promises") or []
                      if now - float(p.get("at") or 0) < 86400][-4:]
    st["seen"] = st["seen"][-MAX_SEEN:]


def _view(st, now):
    rows = []
    for ep in st.get("episodes") or []:
        i = _current(ep, now)
        if i < 0.02:
            continue
        w = TYPES[ep["type"]]["w"] * (1.12 if ep["type"] in NEG else 1.0)
        rows.append((i * w, i, ep))
    if not rows:
        return {}
    rows.sort(key=lambda x: -x[0])
    neg = [r for r in rows if r[2]["type"] in NEG]
    if neg and max(r[1] for r in neg) >= SHOW:
        pool = neg
    else:
        pool = [r for r in rows if r[2]["type"] not in NEG]
    if not pool:
        return {}
    _, i, ep = max(pool, key=lambda r: r[0])
    if i < SHOW:
        return {}
    also = []
    for _w, ii, e in rows:
        if e is ep or ii < 0.12:
            continue
        also.append({"type": e["type"], "label": TYPES[e["type"]]["label"],
                     "i": round(ii, 2), "target": e.get("target") or "",
                     "op": e.get("op") or ""})
        if len(also) >= 2:
            break
    return {"type": ep["type"], "label": TYPES[ep["type"]]["label"],
            "i": round(i, 2), "cause": ep.get("cause") or "",
            "target": ep.get("target") or "", "op": ep.get("op") or "",
            "also": also,
            "all": [{"type": e["type"], "i": round(v, 2)} for _, v, e in rows[:3]]}


def display(v):
    if not v:
        return ""
    i = v.get("i") or 0
    lv = "特别" if i >= 0.80 else ("很" if i >= 0.55 else "")
    return lv + v["label"]


def misdirected(typ, target, speaker):
    if not speaker or not target or target == "事":
        return False
    if target == speaker:
        return False
    if target == "陌生人" and typ == "fear":
        return False
    return True


def _why_of(v):
    op = (v or {}).get("op") or ""
    tgt = (v or {}).get("target") or ""
    who = "主人" if tgt in ("", "主人") else tgt
    fixed = {
        "tease": "%s刚才逗你玩、跟你闹" % who,
        "correct": "%s刚才说你不对" % who,
        "deny": "你想被摸，%s没摸" % who,
        "praise": "%s夸了你" % who,
        "pet": "%s抱了抱你、摸了摸你" % who,
        "repair": "%s在哄你" % who,
        "feed": "%s给了你大白饭" % who,
        "play": "%s陪你玩" % who,
        "return": "%s回来了" % who,
        "photo": "看到%s发来的照片" % who,
        "leave": "%s出去了" % who,
        "reject": "%s说不要你了" % who,
        "rice_out": "大白饭没了",
        "take_food": "大白饭被拿走了",
        "promise_broken": "说好的事没做到",
        "ignored": "叫了%s，好久没人应" % who,
        "message": "%s叫了亲昵的小名" % who,
        "home_feed": "%s给了你吃的" % who,
        "home_bath": "%s给你放了洗澡水" % who,
        "home_greet": "%s来了" % who,
    }.get(op)
    return fixed or _clip((v or {}).get("cause") or "", 24)


def prompt(v, speaker=None):
    if not v:
        return ""
    typ, i = v["type"], v.get("i") or 0
    why = _why_of(v)
    lvl = "有点" if i < 0.50 else ("很" if i < 0.80 else "特别")
    tail = ("\n（这是你心里的感觉，不用都化成台词，也不用照着某个样子演；"
            "怎么说话、怎么应，由你自己定。）")
    labels = []
    for a in (v.get("also") or [])[:2]:
        if not a or a.get("type") not in NEG or float(a.get("i") or 0) < 0.12:
            continue
        lb = TYPES.get(a["type"], {}).get("label", "")
        if lb and lb not in labels:
            labels.append(lb)
    extra = ("\n另外心里还留着一点%s。" % "、".join(labels)) if labels else ""
    if typ == "calm":
        return "【情绪】你现在心里挺踏实的，松快。" + extra + tail
    if typ == "joy":
        return ("【情绪】你现在%s开心（因为%s）。" % (lvl, why) + extra +
                "\n（可以笑、话多一点，也可以照常玩自己的，别每句都报开心。）" + tail)
    if misdirected(typ, v.get("target"), speaker):
        txt = ("【情绪】你心里还%s%s（因为%s）。\n"
               "（这是冲%s的，别撒到%s身上，也不用一直端着。）"
               % (lvl, v["label"], why, v.get("target"), v.get("target")))
        return txt + extra + tail
    opts = {
        "anger": "不高兴可以哼一声、说不要、不想理、自己玩开，或者过会儿好了；也可以要主人好好哄你，别骂人。",
        "wronged": "可以哭一下、躲一下、把不高兴说出来、要人哄，也可以慢慢自己缓过来；不用硬装没事，也不用一直端着。",
        "sad": "蔫一点、想靠着、想被陪着，或者慢慢自己玩开都可以；话少一点也行。",
        "fear": "想找主人、想缩起来；可以靠近一点、要抱，或者先看一看再说。",
    }.get(typ, "")
    head = "【情绪】你现在%s%s（因为%s）。" % (lvl, v["label"], why)
    return head + extra + ("\n（" + opts + "）" if opts else "") + tail


def turn(op, text, content, speaker, now=None, extra_ops=()):
    now = now or time.time()
    st = _load(now, create=True)
    owner = speaker == "主人"
    if owner:
        _check_promises(st, now, op, speaker, fresh=True)
    if op != "rule":
        ops = [op] + [x for x in extra_ops if x and x != op and x != "message"]
        neg_in_turn = any(o in NEG_OPS for o in ops)
        # 同轮既有抱又有逗/拒时，抱放最后只做安抚
        ordered = [o for o in ops if o != "pet"] + [o for o in ops if o == "pet"]
        for o in ordered:
            _apply(st, o, text, speaker, now,
                   soften_only=(o == "pet" and neg_in_turn))
    _capture_promise(st, content, speaker, now)
    _cleanup(st, now)
    _save(st, now)
    return _view(st, now)


def peek(now=None):
    now = now or time.time()
    st = copy.deepcopy(_load(now, create=False))
    _check_ignored(st, now)
    _check_promises(st, now, "", "")
    return _view(st, now)


def recap(state, now=None):
    """只读：把一份情绪状态换成一两眼（给家看，不写盘，也不动文件）。"""
    now = now or time.time()
    if not isinstance(state, dict):
        return {"type": "", "label": "", "i": 0.0, "cause": "", "neg": 0.0}
    st = copy.deepcopy(state)
    st.setdefault("episodes", [])
    st.setdefault("promises", [])
    neg = 0.0
    for ep in st["episodes"]:
        if ep.get("type") not in NEG:
            continue
        neg = max(neg, _current(ep, now))
    v = _view(st, now)
    out = {"type": "", "label": "", "i": 0.0, "cause": "", "neg": round(neg, 2)}
    if v:
        out.update({"type": v.get("type") or "", "label": v.get("label") or "",
                    "i": v.get("i") or 0.0, "cause": v.get("cause") or "",
                    "op": v.get("op") or "", "why": _why_of(v)})
    return out


def _home_rows(now, sig):
    """今天/昨天的家事件；账本文件没动就不重扫。返回 (rows|None, sig)。"""
    paths = [os.path.join(LEDGER_ROOT, "events-%s.jsonl" % d)
             for d in (time.strftime("%Y-%m-%d", time.localtime(now - 86400)),
                       time.strftime("%Y-%m-%d", time.localtime(now)))]
    cur = []
    for p in paths:
        try:
            s = os.stat(p)
            cur.append([p, s.st_size, int(s.st_mtime)])
        except OSError:
            cur.append([p, 0, 0])
    if cur == sig:
        return None, cur
    rows = []
    for p, _sz, _mt in cur:
        try:
            with open(p, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if r.get("channel") == "home":
                        rows.append(r)
        except OSError:
            pass
    return rows, cur


def _home_feel(st, op, verb, at, row=None):
    """家里发生的事 → 和聊天里同等效力的情绪。"""
    cause = _clip(verb, 30)
    if op == "home_feed":
        _add(st, "joy", 0.50, "主人", cause or "主人给了小饼干", op, at)
        _add(st, "calm", 0.40, "主人", cause or "主人给了小饼干", op, at)
        _soften(st, ("sad", "fear", "anger"), 0.65, at, match=_food_ep)
    elif op == "home_greet":
        hot = any(_current(ep, at) >= 0.30 for ep in st["episodes"]
                  if ep.get("type") in NEG)
        _add(st, "joy", 0.35 if hot else 0.55, "主人", cause or "主人来了", op, at)
        _add(st, "calm", 0.25 if hot else 0.50, "主人", cause or "主人来了", op, at)
        _soften(st, ("fear", "sad"), 0.60, at)
    elif op == "home_bath":
        row = row or {}
        if row.get("forced") or str(row.get("her_stance") or "") == "refuse":
            # 不想洗还是被主人抱进浴盆洗了：这是委屈/有点气，不是开心
            _add(st, "wronged", 0.32, "主人", "不想洗澡，还是被主人抱进浴盆洗了", op, at)
            _add(st, "anger", 0.14, "主人", "不想洗澡，还是被主人抱进浴盆洗了", op, at)
        else:
            _add(st, "joy", 0.45, "主人", cause or "主人给放了洗澡水", op, at)
            _add(st, "calm", 0.30, "主人", cause or "主人给放了洗澡水", op, at)
            _soften(st, ("anger", "wronged"), 0.20, at)
    elif op == "home_fact":
        # 主人亲手写的事实：显式给了情绪才动情绪（不靠词表猜）
        row = row or {}
        typ = str(row.get("emotion") or "")
        if typ in TYPES:
            try:
                k = max(0.05, min(1.0, float(row.get("emotion_i"))))
            except (TypeError, ValueError):
                k = 0.3
            _add(st, typ, k, "主人", cause or "主人告诉你的事", op, at)
    elif op in ("home_act", "home_note_seen", "home_trace_seen"):
        # 主人到缸边坐过/留过便签：人就在旁边，怕和难过先下去一点
        _add(st, "calm", 0.30, "主人", cause or "主人在旁边", op, at)
        _add(st, "joy", 0.20, "主人", cause or "主人在旁边", op, at)
        _soften(st, ("fear",), 0.35, at)


def sync_home(now=None):
    """把账本里的家事件算进情绪（唯一写者仍是本进程）。"""
    now = now or time.time()
    st = _load(now, create=True)
    rows, sig = _home_rows(now, st.get("home_sig") or [])
    changed = False
    if rows is not None:
        st.setdefault("seen", [])
        seen = set(st["seen"])
        # 第一次接上家的账本：只认账，不倒灌旧情绪（和心情模块首次启用同一口径）
        first = "home_sig" not in st
        rows.sort(key=lambda r: float(r.get("at") or 0))
        for r in rows:
            eid = r.get("event_id")
            if not eid:
                continue
            key = "home:" + str(eid)
            if key in seen:
                continue
            seen.add(key)
            st["seen"].append(key)
            changed = True
            if first:
                continue
            at = float(r.get("at") or now)
            op = r.get("op") or ""
            _home_feel(st, op, str(r.get("verbatim") or ""), at, r)
            fop = {"home_feed": "feed", "home_bath": "play",
                   "home_greet": "return"}.get(op)
            if fop:
                _check_promises(st, at, fop, "主人")
        st["home_sig"] = sig
    before = [(p.get("id"), p.get("status")) for p in st.get("promises") or []]
    _check_promises(st, now, "", "")
    after = [(p.get("id"), p.get("status")) for p in st.get("promises") or []]
    if after != before:
        changed = True
    if changed:
        _cleanup(st, now)
        _save(st, now)
    return _view(st, now)


def main():
    import sys
    now = time.time()
    v = peek(now)
    print(json.dumps({"emotion": v, "now": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    try:
        import sys
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(main())
