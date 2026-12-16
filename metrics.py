# -*- coding: utf-8 -*-
"""小鲸的运行计数：每轮一行，按天汇总。只写本目录 ping/metrics.jsonl。"""
import json
import os
import sys
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROWS = os.path.join(HERE, "ping", "metrics.jsonl")


def log(row):
    row = dict(row)
    row.setdefault("at", time.time())
    try:
        os.makedirs(os.path.dirname(ROWS), exist_ok=True)
        with open(ROWS, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _rows(day=None):
    day = day or time.strftime("%Y-%m-%d")
    out = []
    if not os.path.exists(ROWS):
        return out
    with open(ROWS, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if time.strftime("%Y-%m-%d", time.localtime(r.get("at", 0))) == day:
                out.append(r)
    return out


def summary(day=None):
    rows = _rows(day)
    ops = Counter(r.get("op") or "-" for r in rows)
    emos = Counter(r.get("emo") or "-" for r in rows)
    mood = [r["mood"] for r in rows if isinstance(r.get("mood"), (int, float))]
    return {
        "day": day or time.strftime("%Y-%m-%d"),
        "turns": len(rows),
        "ops": dict(ops.most_common()),
        "emos": dict(emos.most_common()),
        "mood_min": min(mood) if mood else None,
        "mood_max": max(mood) if mood else None,
        "mood_avg": round(sum(mood) / len(mood), 1) if mood else None,
        "want": sum(1 for r in rows if r.get("want")),
        "gate": sum(1 for r in rows if r.get("gate")),
        "scene": sum(1 for r in rows if r.get("scene")),
        "focus": sum(1 for r in rows if r.get("focus")),
        "act": sum(1 for r in rows if r.get("act")),
        "photo": sum(1 for r in rows if r.get("photo")),
    }


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    day = None
    if "--day" in sys.argv:
        i = sys.argv.index("--day")
        if i + 1 < len(sys.argv):
            day = sys.argv[i + 1]
    print(json.dumps(summary(day), ensure_ascii=False, indent=1))
