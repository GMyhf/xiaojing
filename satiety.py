# -*- coding: utf-8 -*-
"""小鱼的肚子：醒着按真实时间下降，睡着掉得慢；吃饭上升；临近饭点会被“饭点压力”压到有点饿。

状态只写 ping/satiety.json：{value, at, last_feed_at}
- peek() 只算不写（给状态展示/生活节拍用）
- tick() 算完写回；feed() 写回并更新 last_feed_at
"""
import json
import os
import time

import sleep as SL

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "ping", "satiety.json")
RATE_PER_HOUR = 7.0
SLEEP_RATE_PER_HOUR = 1.5
MEAL_GAIN = 60.0
DEFAULT = 70.0

# 饭点窗口：(名称, 开始小时, 开始分钟, 结束小时, 结束分钟, 窗口内饱食度上限从→到)
MEAL_WINDOWS = [
    ("早饭", 6, 30, 8, 30, 44, 30),
    ("午饭", 11, 30, 13, 0, 44, 32),
    ("晚饭", 17, 30, 19, 0, 44, 32),
]
RECENT_FEED_HOURS = 2.5   # 刚喂过就不受饭点压力


def _clamp(v):
    return max(0.0, min(100.0, v))


def _read():
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        return (float(d.get("value", DEFAULT)), float(d.get("at") or time.time()),
                d.get("last_feed_at"))
    except Exception:
        return DEFAULT, time.time(), None


def _write(value, at=None, last_feed_at=None):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"value": round(value, 1), "at": at or time.time(),
                   "last_feed_at": last_feed_at}, f, ensure_ascii=False)
    os.replace(tmp, STATE)


def _meal_ceiling(now, last_feed_at):
    lt = time.localtime(now)
    mins = lt.tm_hour * 60 + lt.tm_min
    for _name, h1, m1, h2, m2, c_start, c_end in MEAL_WINDOWS:
        a, b = h1 * 60 + m1, h2 * 60 + m2
        if a <= mins < b:
            if last_feed_at and now - float(last_feed_at) < RECENT_FEED_HOURS * 3600:
                return None
            p = (mins - a) / float(b - a)
            return c_start + (c_end - c_start) * p
    return None


def _asleep_seconds(a, b):
    """[a, b] 里真正睡着的时间，跟着她实际的睡/醒走。"""
    return SL.slept_seconds(a, b)


def _value_at(now):
    value, at, last_feed_at = _read()
    span = max(0.0, now - at)
    asleep = _asleep_seconds(at, now)
    awake = max(0.0, span - asleep)
    drop = RATE_PER_HOUR * awake + SLEEP_RATE_PER_HOUR * asleep
    value = _clamp(value - drop / 3600.0)
    ceil = _meal_ceiling(now, last_feed_at)
    if ceil is not None:
        value = min(value, ceil)
    return value, last_feed_at


def peek(now=None):
    return _value_at(now if now is not None else time.time())[0]


def tick(now=None):
    now = now if now is not None else time.time()
    value, last_feed_at = _value_at(now)
    _write(value, now, last_feed_at)
    return value


def feed(gain=MEAL_GAIN, now=None):
    now = now if now is not None else time.time()
    value, _ = _value_at(now)
    value = _clamp(value + gain)
    _write(value, now, now)
    return value


def word(value):
    if value < 20:
        return "很饿"
    if value < 45:
        return "有点饿"
    if value < 80:
        return "不饿"
    return "刚吃饱"


def meal_name(now=None):
    lt = time.localtime(now if now is not None else time.time())
    mins = lt.tm_hour * 60 + lt.tm_min
    for name, h1, m1, h2, m2, _c1, _c2 in MEAL_WINDOWS:
        if h1 * 60 + m1 <= mins < h2 * 60 + m2:
            return name
    return ""


def prompt_text(value):
    if value < 20:
        return ("【肚子】你现在很饿，肚子咕咕叫。就算主人在抱你、摸你，"
                "也要顺口说一句饿、想吃大白饭，别只顾着说暖和。")
    if value < 45:
        return "【肚子】你现在有点饿（可以顺带提一句饭，别每句都提）。"
    if value < 80:
        return "【肚子】你现在不饿（别主动提饭；被问就照实说不饿）。"
    return "【肚子】你现在饱饱的，刚吃过（别提饿，也别主动要饭）。"
