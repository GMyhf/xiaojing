# -*- coding: utf-8 -*-
"""小鱼的时间/生活公共件：只读为主，谁都可以 import；life.json 只由 life_tick.py 写。"""
import datetime
import json
import os
import re
import time

import sleep as SL

HERE = os.path.dirname(os.path.abspath(__file__))
PING = os.path.join(HERE, "ping")
LIFE = os.path.join(PING, "life.json")
LAST_HUMAN = os.path.join(PING, "last-human.json")
TURNS = os.path.join(HERE, "memory", "turns.jsonl")

LONELY_FULL_HOURS = 4.0


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else default
    except Exception:
        return default


def read_life():
    return _read_json(LIFE, {})


def last_user_at():
    return float(_read_json(LAST_HUMAN, {}).get("at") or 0)


def _mins(now):
    lt = time.localtime(now)
    return lt.tm_hour * 60 + lt.tm_min


def is_asleep(now=None):
    return SL.is_asleep(now)


def period(now=None):
    now = now if now is not None else time.time()
    h = time.localtime(now).tm_hour
    if h < 5:
        return "深夜"
    if h < 8:
        return "早上"
    if h < 11:
        return "上午"
    if h < 13:
        return "中午"
    if h < 17:
        return "下午"
    if h < 19:
        return "傍晚"
    if h < 23:
        return "晚上"
    return "深夜"


WEEK = "一二三四五六日"


def stamp(now=None):
    now = now if now is not None else time.time()
    lt = time.localtime(now)
    return "%d月%d日 周%s %02d:%02d（%s）" % (
        lt.tm_mon, lt.tm_mday, WEEK[lt.tm_wday], lt.tm_hour, lt.tm_min, period(now))


def gap_text(seconds):
    if seconds < 60:
        return "刚刚"
    if seconds < 3600:
        return "%d 分钟前" % int(seconds // 60)
    if seconds < 86400:
        return "%.1f 小时前" % (seconds / 3600.0)
    return "%d 天前" % int(seconds // 86400)


def format_gap(seconds):
    """间隔：不到 1 分钟 / 5 分钟 / 3 小时 12 分 / 2 天 4 小时。"""
    if seconds is None or seconds < 60:
        return "不到 1 分钟"
    mins = int(seconds // 60)
    if mins < 60:
        return "%d 分钟" % mins
    h, m = mins // 60, mins % 60
    if h < 24:
        return ("%d 小时 %d 分" % (h, m)) if m else ("%d 小时" % h)
    d, hh = h // 24, h % 24
    return ("%d 天 %d 小时" % (d, hh)) if hh else ("%d 天" % d)


def tz_label(now):
    try:
        off = datetime.datetime.fromtimestamp(now).astimezone().utcoffset()
        if off is None:
            return ""
        mins = int(off.total_seconds() // 60)
        sign = "+" if mins >= 0 else "-"
        mins = abs(mins)
        return ("UTC%s%d" % (sign, mins // 60)) if mins % 60 == 0 else (
            "UTC%s%d:%02d" % (sign, mins // 60, mins % 60))
    except Exception:
        return ""


def abs_time(now, t):
    """今天 13:04 / 昨天 21:35 / 12-13 09:00 / 2025-12-01 19:35（按日历天，23:59→00:01 算昨天）。"""
    try:
        t = float(t)
        if not t > 0:
            return ""
        lt, ln = time.localtime(t), time.localtime(now)
        d0 = datetime.date(ln.tm_year, ln.tm_mon, ln.tm_mday)
        d1 = datetime.date(lt.tm_year, lt.tm_mon, lt.tm_mday)
        diff = (d0 - d1).days
        hm = "%02d:%02d" % (lt.tm_hour, lt.tm_min)
        if diff <= 0:
            return "今天 " + hm
        if diff == 1:
            return "昨天 " + hm
        if lt.tm_year == ln.tm_year:
            return "%02d-%02d %s" % (lt.tm_mon, lt.tm_mday, hm)
        return "%d-%02d-%02d %s" % (lt.tm_year, lt.tm_mon, lt.tm_mday, hm)
    except Exception:
        return ""


_SPEAKER_PREFIX = re.compile(
    r"^\s*(?:【手机】\s*)?[\[【]\s*(主人|陌生人)\s*[\]】]")


def _turn_speaker(r):
    who = str(r.get("who") or "")
    if who in ("主人", "陌生人"):
        return who
    m = _SPEAKER_PREFIX.match(str(r.get("user") or ""))
    return m.group(1) if m else "主人"


def _read_turns(now):
    rows = []
    try:
        with open(TURNS, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                at = float(r.get("at") or 0)
                if at and at <= now + 120:
                    rows.append((at, r))
    except Exception:
        return []
    rows.sort(key=lambda x: x[0])
    return rows


def chat_timeline(now=None, limit=8):
    """最近几条真实对话的时间表（只给时间+谁，不给内容）。"""
    now = now if now is not None else time.time()
    entries = []
    for at, r in _read_turns(now):
        if str(r.get("user") or "").strip():
            entries.append((at, _turn_speaker(r)))
        if str(r.get("assistant") or "").strip():
            entries.append((at, "你"))
    return ["%s %s" % (abs_time(now, at), label) for at, label in entries[-limit:]]


def last_reply_at(now=None):
    now = now if now is not None else time.time()
    for at, r in reversed(_read_turns(now)):
        if str(r.get("assistant") or "").strip():
            return at
    return 0.0


def last_sleep_before(wake_at):
    """上一觉是几点睡着的（读 sleep-log，醒来前最近一次 sleep）。"""
    if not wake_at:
        return 0.0
    prev = 0.0
    try:
        with open(SL.LOG, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                at = float(ev.get("at") or 0)
                if ev.get("event") == "sleep" and 0 < at < wake_at - 60:
                    prev = at
    except OSError:
        return 0.0
    return prev


def today_chat_count(now=None):
    now = now if now is not None else time.time()
    same = time.strftime("%Y-%m-%d", time.localtime(now))
    n, first = 0, 0.0
    for at, r in _read_turns(now):
        if str(r.get("user") or "").strip() and time.strftime("%Y-%m-%d", time.localtime(at)) == same:
            n += 1
            if not first:
                first = at
    return n, first


def loneliness(now=None):
    """醒着一个人待着才涨；睡着的那段时间不算——睡觉时不孤独，醒来接着算。"""
    now = now if now is not None else time.time()
    la = last_user_at()
    if not la:
        return 0
    elapsed = max(0.0, now - la)
    try:
        slept = SL.slept_seconds(la, now)
    except Exception:
        slept = 0.0
    awake = max(0.0, elapsed - min(elapsed, slept))
    return max(0.0, min(100.0, awake / (LONELY_FULL_HOURS * 3600.0) * 100.0))


def sleepiness(now=None):
    """醒得越久越困；被提前叫醒会带一点没睡够的困。"""
    now = now if now is not None else time.time()
    st = SL.get(now)
    if st.get("asleep"):
        return 100.0
    debt = float(st.get("debt") or 0)
    wake = float(st.get("wake_at") or now)
    hours = max(0.0, now - wake) / 3600.0
    return min(100.0, 20.0 + hours * 5.5 + debt * 40.0)


def now_line(now=None, sat=None, timeline=False):
    now = now if now is not None else time.time()
    tz = tz_label(now)
    parts = ["现在：" + stamp(now) + (("，" + tz) if tz else "") + "。"]
    la = last_user_at()
    if la:
        parts.append("距上一条主人消息：%s（%s）。" % (format_gap(now - la), abs_time(now, la)))
    else:
        parts.append("你还没怎么和主人说过话。")
    if timeline:
        la_self = last_reply_at(now)
        if la_self:
            parts.append("距你上一条回复：%s（%s）。" % (
                format_gap(now - la_self), abs_time(now, la_self)))
        n, first = today_chat_count(now)
        if n:
            parts.append("今天主人已经跟你说了%d轮（最早一次在 %s）。" % (
                n, time.strftime("%H:%M", time.localtime(first))))
        rows = chat_timeline(now, 8)
        if rows:
            parts.append("最近对话：\n" + "\n".join("- " + x for x in rows) + "\n")
    if sat is not None:
        from satiety import word
        parts.append("肚子：%s。" % word(sat))
    st = SL.get(now)
    if st.get("asleep"):
        parts.append("你现在睡着了，是被叫醒的，还迷迷糊糊。回答要一两个词。")
    else:
        debt = float(st.get("debt") or 0)
        wake_at = float(st.get("wake_at") or 0)
        if wake_at > 0:
            if time.strftime("%Y-%m-%d", time.localtime(wake_at)) == time.strftime(
                    "%Y-%m-%d", time.localtime(now)):
                parts.append("今天醒来：%s（已经醒了 %s，不是现在才起）。" % (
                    time.strftime("%H:%M", time.localtime(wake_at)),
                    format_gap(now - wake_at)))
            else:
                parts.append("上次醒来：%s（已经醒了 %s）。" % (
                    abs_time(now, wake_at), format_gap(now - wake_at)))
            sleep_at = last_sleep_before(wake_at)
            if sleep_at:
                parts.append("上一觉：%s 睡着的（睡了 %s）。" % (
                    abs_time(now, sleep_at), format_gap(wake_at - sleep_at)))
        if debt >= 0.4 and now - wake_at < 1800:
            parts.append("你刚被叫醒，还没睡够，蒙蒙的。")
        else:
            sl = sleepiness(now)
            if sl >= 85:
                parts.append("你困得眼皮打架了。")
            elif sl >= 60:
                parts.append("你有点困了。")
    return "【现在】" + "".join(parts)
