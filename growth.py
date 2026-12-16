# -*- coding: utf-8 -*-
"""小鲸的成长档：底线不动，后来长出来的单存一份，按轮少量注入。"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(ROOT, "persona", "growth.json")
LOG = os.path.join(ROOT, "ping", "growth-log.jsonl")
KINDS = ("habit", "like", "skill", "relationship", "other")
MAX_ACTIVE = 8
MAX_TEXT = 40


def _load():
    try:
        data = json.load(open(FILE, encoding="utf-8"))
        items = data.get("items") or []
    except Exception:
        items = []
    return {"items": [it for it in items if isinstance(it, dict)]}


def _save(data):
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, FILE)


def _log(rec):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        rec = dict(rec)
        rec["at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def active():
    return [it for it in _load()["items"] if it.get("status", "active") == "active"]


def prompt_text(limit=2):
    lines = []
    for it in active()[-limit:]:
        text = " ".join(str(it.get("text") or "").split())
        if text:
            lines.append("· " + text)
    return "\n".join(lines)


def add(kind, text, evidence="", source="", since=None):
    kind = kind if kind in KINDS else "other"
    text = " ".join(str(text or "").split())
    if not text:
        raise ValueError("空内容")
    if len(text) > MAX_TEXT:
        raise ValueError("太长（最多 %d 字）" % MAX_TEXT)
    data = _load()
    for it in data["items"]:
        if it.get("status", "active") == "active" and " ".join(str(it.get("text") or "").split()) == text:
            raise ValueError("已经有了")
    if len(active()) >= MAX_ACTIVE:
        raise ValueError("长出来的已经 %d 条，先 retire 一条" % MAX_ACTIVE)
    rec = {
        "id": "g%d" % int(time.time() * 1000),
        "kind": kind,
        "text": text,
        "since": since or time.strftime("%Y-%m-%d"),
        "evidence": evidence,
        "source": source or "curated",
        "status": "active",
    }
    data["items"].append(rec)
    _save(data)
    _log({"op": "add", **rec})
    return rec


def retire(gid, reason=""):
    data = _load()
    for it in data["items"]:
        if it.get("id") == gid:
            if it.get("status", "active") != "active":
                return False
            it["status"] = "retired"
            it["retired_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            it["retire_reason"] = reason
            _save(data)
            _log({"op": "retire", "id": gid, "reason": reason})
            return True
    return False


def main(argv):
    args = list(argv[1:])
    if not args or args[0] in ("-l", "--list"):
        for it in _load()["items"]:
            state = it.get("status", "active")
            print("%s [%s] %s  %s  (%s)" % (it.get("id"), it.get("kind"), state,
                                            it.get("text"), it.get("since")))
        return 0
    if args[0] == "--add":
        raw = " ".join(args[1:])
        parts = [p.strip() for p in raw.split("|")]
        kind = parts[0] if parts else "other"
        text = parts[1] if len(parts) > 1 else ""
        evidence = parts[2] if len(parts) > 2 else ""
        rec = add(kind, text, evidence)
        print("加了：%s %s" % (rec["id"], rec["text"]))
        return 0
    if args[0] == "--retire":
        if len(args) < 2:
            print("用法：--retire <id> [原因]")
            return 2
        ok = retire(args[1], " ".join(args[2:]))
        print("退了" if ok else "没找到这条，或已经退过")
        return 0 if ok else 1
    print("用法：--list | --add 类别|一句话|依据 | --retire id [原因]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
