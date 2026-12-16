# -*- coding: utf-8 -*-
"""小鲸的睡和醒：她自己在话里说去睡就睡，有人说话就醒，睡够了自然醒。

状态只写 ping/sleep.json；
睡/醒事件追加到 ping/sleep-log.jsonl，给饱食度算“睡了多久”用。
"""
import datetime
import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "ping", "sleep.json")
LOG = os.path.join(HERE, "ping", "sleep-log.jsonl")

NIGHT_SECONDS = 8 * 3600
NAP_SECONDS = 2 * 3600
NAP_LIMIT = 16 * 3600
# 只用于第一次迁移旧的定时睡眠（22:30–07:00）
_OLD_START = 22 * 60 + 30
_OLD_WAKE = 7 * 60


def _load():
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            return d
    except Exception:
        pass
    return None


def _save(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(st, f, ensure_ascii=False)
    os.replace(tmp, STATE)


def _log_event(event, at, source="", reason=""):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        rec = {"event": event, "at": at, "source": source, "reason": reason}
        with open(LOG, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _ensure():
    st = _load()
    if st is not None:
        return st
    now = time.time()
    lt = time.localtime(now)
    mins = lt.tm_hour * 60 + lt.tm_min
    if mins >= _OLD_START or mins < _OLD_WAKE:
        base = datetime.date.fromtimestamp(now)
        if mins < _OLD_WAKE:
            base -= datetime.timedelta(days=1)
        at = datetime.datetime.combine(
            base, datetime.time(_OLD_START // 60, _OLD_START % 60)).timestamp()
        st = {"asleep": True, "at": at, "wake_at": at,
              "duration": NIGHT_SECONDS, "debt": 0.0,
              "source": "migrate", "reason": ""}
        _log_event("sleep", at, "migrate", "旧定时睡眠迁移")
    else:
        wake = datetime.datetime.combine(
            datetime.date.fromtimestamp(now), datetime.time(_OLD_WAKE // 60, 0)).timestamp()
        st = {"asleep": False, "at": wake, "wake_at": wake,
              "duration": 0, "debt": 0.0, "source": "migrate", "reason": ""}
        _log_event("wake", wake, "migrate", "旧定时睡眠迁移")
    _save(st)
    return st


def get(now=None):
    return _ensure()


def is_asleep(now=None):
    return bool(_ensure().get("asleep"))


def tick(now=None):
    """自然醒：睡够预定时间就醒来。"""
    now = now if now is not None else time.time()
    st = _ensure()
    if st.get("asleep"):
        slept = now - float(st.get("at") or now)
        if slept >= float(st.get("duration") or NIGHT_SECONDS):
            return wake(now, "rested", "睡够了")
    return st


def sleep(now=None, source="model", reason=""):
    now = now if now is not None else time.time()
    st = _ensure()
    if st.get("asleep"):
        return st
    h = time.localtime(now).tm_hour
    duration = NIGHT_SECONDS if (h >= 19 or h < 5) else NAP_SECONDS
    st = {"asleep": True, "at": now, "wake_at": st.get("wake_at"),
          "duration": duration, "debt": 0.0,
          "source": source, "reason": (reason or "")[:40]}
    _save(st)
    _log_event("sleep", now, source, st["reason"])
    return st


def wake(now=None, source="", reason=""):
    now = now if now is not None else time.time()
    st = _ensure()
    if not st.get("asleep"):
        return st
    at = float(st.get("at") or now)
    duration = float(st.get("duration") or NIGHT_SECONDS)
    slept = max(0.0, now - at)
    debt = 0.0 if slept >= duration * 0.95 else max(0.0, min(1.0, 1.0 - slept / duration))
    st = {"asleep": False, "at": now, "wake_at": now,
          "duration": 0, "debt": round(debt, 2),
          "source": source, "reason": (reason or "")[:40]}
    _save(st)
    _log_event("wake", now, source, st["reason"])
    return st


def _overlap(a, b, lo, hi):
    return max(0.0, min(b, hi) - max(a, lo))


def slept_seconds(a, b):
    """[a, b] 里真正睡着的时间，给饱食度按睡眠慢速衰减用。"""
    if b <= a:
        return 0.0
    events = []
    try:
        with open(LOG, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                    events.append((float(ev.get("at") or 0), ev.get("event")))
                except ValueError:
                    pass
    except FileNotFoundError:
        return 0.0
    events.sort()
    total = 0.0
    start = None
    for at, kind in events:
        if at > b:
            break
        if kind == "sleep":
            if start is None:
                start = at
        elif kind == "wake" and start is not None:
            total += _overlap(start, at, a, b)
            start = None
    if start is not None:
        total += _overlap(start, b, a, b)
    return total
