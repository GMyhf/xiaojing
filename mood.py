# -*- coding: utf-8 -*-
"""小鲸的心情：连续值，按真实时间回落；事件一改，当轮就用上。只写本目录 ping/。"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "ping", "mood.json")
TOOLS = os.path.join(HERE, "vendor")
if TOOLS not in sys.path:
    sys.path.append(TOOLS)
os.environ.setdefault("LEDGER_ROOT", os.path.join(HERE, "ledger"))

import ledger_v1 as L  # noqa: E402

BASE = 62.0
DECAY_PER_HOUR = 12.0
WINDOW_DAYS = 2
MAX_SEEN = 3000
EFFECTS = {
    "repair": 10, "praise": 8, "pet": 6, "feed": 6, "return": 8, "photo": 4, "play": 5,
    "deny": -4, "tease": -10, "correct": -6, "leave": -8, "rice_out": -20,
    "take_food": -12, "ignored": -8, "promise_broken": -8, "reject": -18,
    "home_act": 2, "home_feed": 5, "home_bath": 4, "home_greet": 4,
    "home_note": 8, "home_note_seen": 3, "home_trace_seen": 6, "home_voice": 2,
    "home_avoid": -3, "home_decline": 0, "home_quiet": 0, "home_ask": 1,
}


def _read():
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        return float(d.get("value", BASE)), float(d.get("at") or 0), list(d.get("seen") or [])
    except Exception:
        return BASE, 0.0, []


def _write(value, at, seen):
    tmp = STATE + ".tmp"
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"value": round(value, 2), "at": at, "seen": seen[-MAX_SEEN:]},
                  f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def _value(now):
    v, at, seen = _read()
    if at:
        dt = max(0.0, now - at) / 3600.0
        if v > BASE:
            v = max(BASE, v - DECAY_PER_HOUR * dt)
        elif v < BASE:
            v = min(BASE, v + DECAY_PER_HOUR * dt)
    return v, seen


def _apply(now):
    v, seen = _value(now)
    known = dict.fromkeys(seen)   # 当有序集合用：截断时丢最早记的，不能按编号字典序丢
    for i in range(WINDOW_DAYS, -1, -1):
        day = time.strftime("%Y-%m-%d", time.localtime(now - i * 86400))
        for e in L.read("events", day):
            eid = e.get("event_id")
            if not eid or eid in known:
                continue
            if e.get("op") in EFFECTS:
                delta = EFFECTS[e.get("op")]
                if e.get("op") == "home_bath" and (e.get("forced") or e.get("her_stance") == "refuse"):
                    delta = -2   # 被主人强行抱去洗澡：不是开心事
                v += delta
            elif e.get("op") == "home_fact" and e.get("mood_delta") is not None:
                try:
                    v += max(-20.0, min(20.0, float(e.get("mood_delta"))))
                except (TypeError, ValueError):
                    pass
            known[eid] = None
    return min(100.0, max(0.0, v)), list(known)


def peek(now=None):
    """只算不写（给生活节拍/状态展示用）。"""
    now = now or time.time()
    if not os.path.exists(STATE):
        return BASE
    return _apply(now)[0]


def tick(now=None):
    now = now or time.time()
    if not os.path.exists(STATE):
        # 首次启用：从基准开始，把已有事件记为已读，不拿旧账本倒灌心情
        seen = []
        for i in range(WINDOW_DAYS, -1, -1):
            day = time.strftime("%Y-%m-%d", time.localtime(now - i * 86400))
            seen.extend(e.get("event_id") for e in L.read("events", day) if e.get("event_id"))
        _write(BASE, now, list(dict.fromkeys(seen)))
        return BASE
    v0, _at, seen0 = _read()
    v, known = _apply(now)
    if abs(v - v0) > 0.009 or len(known) != len(seen0):
        _write(v, now, known)
    return v


def label(v):
    if v < 25:
        return "很难过"
    if v < 40:
        return "蔫蔫的"
    if v < 58:
        return "有点闷"
    if v < 75:
        return "安心"
    if v < 88:
        return "开心"
    return "特别开心"


def prompt(v):
    return ("【心情底色】整体%s（慢慢变的，只当背景；按眼前的事和你此刻的感觉说话，"
            "别报心情，也不用每句都报开心或不开心）。" % label(v))


def gate(v):
    if v < 25:
        return "- 你心里蔫蔫的，话少一点、软一点。"
    return ""
