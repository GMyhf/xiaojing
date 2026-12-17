# -*- coding: utf-8 -*-
"""小鲸的欲望 v1：手写配置 + 事件升降 + 按时间回落。只读写本目录。"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CONF = os.path.join(HERE, "persona", "desires.json")
STATE = os.path.join(HERE, "ping", "desire-state.json")
DEFAULT_DECAY = 0.3
DEFAULT_RISE = 0.25
SATISFY_DROP = 1.5
WINDOW_DAYS = 2
TOOLS = os.path.join(HERE, "vendor")
if TOOLS not in sys.path:
    sys.path.append(TOOLS)
os.environ.setdefault("LEDGER_ROOT", os.path.join(HERE, "ledger"))

import ledger_v1 as L  # noqa: E402


def _read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write(path, obj):
    tmp = path + ".tmp"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _events(days=WINDOW_DAYS, now=None):
    rows = []
    now = now or time.time()
    for i in range(days, -1, -1):
        day = time.strftime("%Y-%m-%d", time.localtime(now - i * 86400))
        rows.extend(L.read("events", day))
    return rows


def _compute(now):
    conf = _read(CONF, {"desires": []})
    desires = conf.get("desires") or []
    st = _read(STATE, {})
    levels = {str(d["id"]): float(st.get("levels", {}).get(str(d["id"]), d.get("base", 2)))
              for d in desires}
    changed = not os.path.exists(STATE)
    updated = float(st.get("updated") or 0)
    if updated:
        hours = max(0.0, now - updated) / 3600.0
        for d in desires:
            did = str(d["id"])
            base = float(d.get("base", 2))
            lv = levels[did]
            rise = float(d.get("rise_per_hour", DEFAULT_RISE))
            if rise > 0:
                # 想头会自己长：越久没被满足，越想要；不是只靠事件。
                lv = min(5.0, lv + rise * hours)
            else:
                step = float(d.get("decay_per_hour", DEFAULT_DECAY)) * hours
                if lv > base:
                    lv = max(base, lv - step)
                elif lv < base:
                    lv = min(base, lv + step)
            if abs(lv - levels[did]) > 1e-6:
                levels[did] = lv
                changed = True
    seen = dict.fromkeys(st.get("seen") or [])   # 当有序集合用：截断时丢最早记的，不能按编号字典序丢
    for e in _events(now=now):
        eid = e.get("event_id")
        if not eid or eid in seen:
            continue
        op = e.get("op")
        forced_bath = op == "home_bath" and (bool(e.get("forced")) or e.get("her_stance") == "refuse")
        for d in desires:
            did = str(d["id"])
            if forced_bath:
                continue  # 被强行抱去洗澡不算“主人陪我玩”
            if op in (d.get("satisfied_by") or []):
                levels[did] = max(0.0, levels[did] - SATISFY_DROP)
            if op in (d.get("unmet_by") or []):
                levels[did] = min(5.0, levels[did] + 1)
            continue
        # 主人亲手写的事实可显式带欲望增减（desire_id + desire_delta）
        did_m = e.get("desire_id")
        if did_m is not None and e.get("desire_delta") is not None and any(
                str(d.get("id")) == str(did_m) for d in desires):
            try:
                dd = float(e.get("desire_delta") or 0)
            except (TypeError, ValueError):
                dd = 0.0
            levels[str(did_m)] = max(0.0, min(5.0, levels.get(str(did_m), 2.0) + dd))
            changed = True
        seen[eid] = None
        changed = True
    return desires, levels, seen, changed


def tick(now=None):
    now = now or time.time()
    desires, levels, seen, changed = _compute(now)
    if changed:
        _write(STATE, {"updated": now, "seen": list(seen)[-3000:],
                       "levels": {k: round(v, 3) for k, v in levels.items()}})
    return desires, levels


def levels_now(now=None):
    """只算不写（给生活节拍器用）。"""
    desires, levels, _seen, _changed = _compute(now or time.time())
    return desires, levels


def line(desires, levels, sat=None):
    if not desires:
        return "", ""
    rows = []
    for d in desires:
        lv = float(levels.get(str(d["id"]), d.get("base", 2)))
        if "feed" in (d.get("satisfied_by") or []) and sat is not None and sat >= 45:
            continue
        rows.append((lv * float(d.get("weight", 1)), lv, d))
    if not rows:
        return "", ""
    rows.sort(key=lambda x: -x[0])
    _, lv, top = rows[0]
    if lv >= 4:
        return "现在很想要：%s。" % top["text"], "想要得厉害；找合适的机会提一句，别每句都提。"
    return "", ""


_WORDS = ((4.3, "特别想"), (3.5, "很想"), (2.5, "挺想"), (1.5, "有点想"))


def tendency(desires, levels, sat=None):
    """每轮都告诉她心里想要什么，只当倾向；要不要说、什么时候说，她自己定。"""
    rows = []
    for d in desires:
        lv = float(levels.get(str(d["id"]), d.get("base", 2)))
        if "feed" in (d.get("satisfied_by") or []) and sat is not None and sat >= 45:
            continue
        if lv < 1.5:
            continue
        word = "有点想"
        for th, w in _WORDS:
            if lv >= th:
                word = w
                break
        rows.append((lv * float(d.get("weight", 1)), lv, word, d.get("text") or ""))
    if not rows:
        return ""
    rows.sort(key=lambda r: -r[0])
    parts = ["%s%s" % (w, t) for _s, _lv, w, t in rows[:2]]
    return "心里" + "，".join(parts) + "。只当倾向，要不要说、什么时候说你自己定。"
