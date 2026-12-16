# -*- coding: utf-8 -*-
"""小鲸的家规：只有主人亲口交代、按原话存下来的规矩。

- 主人说“小鲸，记住：每天都要好好吃饭” → 存原话，下一轮起注入提示。
- 主人说“小鲸，忘掉关于好好吃饭的家规” → 从生效列表拿掉（历史保留）。
- 陌生人、模型自己的输出都不能写这个文件。
"""
import json
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "memory", "house_rules.json")
MAX_ACTIVE = 20
MAX_KEEP = 200
MAX_TEXT = 160
INJECT = 6

_SET = re.compile(
    r"^\s*(?:小鲸[，,、:：\s]*)?(?:记住|记着|记好)(?:了|啦|啊|哦|呀)?\s*[:：,，、\s]\s*(.+)$", re.S)
_RULES = re.compile(r"^\s*(?:小鲸[，,、:：\s]*)?(?:家规|规矩)\s*[:：]\s*(.+)$", re.S)
_DEL = re.compile(
    r"^\s*(?:小鲸[，,、:：\s]*)?(?:忘掉|忘记|取消|撤掉|不算了)\s*[:：,，、\s]*(.*)$", re.S)
_STOP_WORDS = ("关于", "这个", "那个", "刚才那条", "刚才", "刚刚", "那条", "这条",
               "家规", "规矩", "规定", "记住的", "说的", "一下", "给我")


def _norm(s):
    return re.sub(r"[^\u4e00-\u9fffa-zA-Z0-9]", "", s or "").lower()


def _topics(s):
    t = s or ""
    for w in _STOP_WORDS:
        t = t.replace(w, "")
    t = re.sub(r"[的了啊吧呀呢嘛哦]", "", t)
    return _norm(t)


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("rules"), list):
            return d
    except Exception:
        pass
    return {"rules": []}


def _save(d):
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, FILE)


def parse_command(text):
    """主人的话 → ("set", 原话) / ("revoke", 查询词) / None。"""
    t = (text or "").strip()
    m = _SET.match(t) or _RULES.match(t)
    if m:
        return ("set", re.sub(r"\s+", " ", m.group(1)).strip())
    m = _DEL.match(t)
    if m:
        q = re.sub(r"\s+", " ", m.group(1)).strip()
        if not q or re.search(r"家规|规矩|规定|那条|这条|记住的", q):
            return ("revoke", q)
    return None


def active():
    return [r for r in _load()["rules"] if r.get("active")]


def add(text):
    """返回 (状态, 规则)：ok / dup / short / long / full。"""
    text = (text or "").strip()
    if len(text) < 2:
        return "short", None
    if len(text) > MAX_TEXT:
        return "long", None
    d = _load()
    n = _norm(text)
    for r in d["rules"]:
        if r.get("active") and _norm(r.get("text")) == n:
            r["at"] = round(time.time(), 3)
            _save(d)
            return "dup", r
    act = [r for r in d["rules"] if r.get("active")]
    if len(act) >= MAX_ACTIVE:
        act[0]["active"] = False
        act[0]["off_reason"] = "太多，被新家规挤掉"
    r = {"id": "r%d" % int(time.time() * 1000), "text": text,
         "at": round(time.time(), 3), "by": "主人", "active": True}
    d["rules"].append(r)
    lost = [x for x in d["rules"] if not x.get("active")]
    if len(lost) > MAX_KEEP:
        drop = {id(x) for x in lost[:len(lost) - MAX_KEEP]}
        d["rules"] = [x for x in d["rules"] if id(x) not in drop]
    _save(d)
    return "ok", r


def revoke(query):
    """返回 被撤掉的规则 / 数量（撤全部）/ None（没找到或没有）。"""
    d = _load()
    act = [r for r in d["rules"] if r.get("active")]
    if not act:
        return None
    qn = _topics(query)
    if not qn:
        target = act[-1]
    elif qn in ("所有", "全部", "都"):
        for r in act:
            r["active"] = False
            r["off_reason"] = "主人一次撤掉"
            r["off_at"] = round(time.time(), 3)
        _save(d)
        return len(act)
    else:
        qs = set(qn)
        best, best_score, best_shared = None, 0.0, 0
        for r in act:
            shared = qs & set(_norm(r.get("text")))
            score = len(shared) / max(1, len(qs))
            if (score > best_score
                    or (score == best_score and best is not None
                        and (r.get("at") or 0) > (best.get("at") or 0))):
                best, best_score, best_shared = r, score, len(shared)
        if best is None or best_score < 0.5 or best_shared < 2:
            return None
        target = best
    target["active"] = False
    target["off_reason"] = "主人让忘掉"
    target["off_at"] = round(time.time(), 3)
    _save(d)
    return target


def render(limit=INJECT):
    act = active()
    if not act:
        return ""
    lines = ["【主人定下的家规｜主人亲口说的，照做】"]
    for r in act[-limit:]:
        lines.append("- " + r["text"])
    lines.append("（这些是主人说的；平常习惯和它不一样时，听家规的。）")
    return "\n".join(lines) + "\n\n"


def show():
    d = _load()
    act = [r for r in d["rules"] if r.get("active")]
    print("生效 %d 条：" % len(act))
    for r in act:
        print("  %s  %s  %s" % (r.get("id"), time.strftime("%m-%d %H:%M", time.localtime(r.get("at") or 0)),
                                r.get("text")))
    off = [r for r in d["rules"] if not r.get("active")]
    if off:
        print("已撤 %d 条（保留历史）：" % len(off))
        for r in off[-5:]:
            print("  %s  %s" % (r.get("id"), r.get("text")))
