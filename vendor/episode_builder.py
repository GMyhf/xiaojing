# -*- coding: utf-8 -*-
r"""episode_builder.py —— 关切—事件—集（episode/2）的只读影子生成器（P1）。

只做三件事：
  1) 读现有 `events-*.jsonl` 和 `concerns.json` / `concerns-map.json`；
  2) 按她 2026-11-29 的映射，把有证据的挫败事件整理成 open 集；
  3) 写 `episode-v2.json`（路径可用环境变量覆盖），不写账本、不驱动任何行为。

判据（与设计 DSH-情绪替换增量-关切事件集-20261129.md 对齐）：
  · 只认 `concerns-map.json` 里有 hurt 的 op；help/touch 不建 open 集；
  · `blame`、`sorry_only`、`expectation` 等没有 hurt 映射 → 跳过；
  · `repair` 只在同一关切、原话连续重合 ≥3 字时关掉旧集；换话题不关；
  · 没有时间衰减：今天不关，7 天后也不关；
  · 同类再现按同一对象/原话，`recurrence_depth` +1，不从 0 重新爬；
  · 早于 EPOCH 的事件标 `historical=true`，只作历史，不参与行动；
  · 不写 `intensity/polarity`，不生成情绪词；状态行仍只来自她自己。

用法：
    python episode_builder.py --days 14            # 干跑，写影子文件
    python episode_builder.py --days 14 --show     # 只看，不写
    python episode_builder.py --days 1 --show      # 只看最近一天
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ledger_v1 as L  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE_PING = os.path.join(os.path.dirname(HERE), "ping")
CONCERNS = os.environ.get("CONCERNS_FILE") or os.path.join(HERE_PING, "concerns.json")
CONCERNS_MAP = os.environ.get("CONCERNS_MAP") or os.path.join(HERE_PING, "concerns-map.json")
OUT = os.environ.get("EPISODE_V2_OUT") or os.path.join(HERE_PING, "episode-v2.json")
HUMAN = os.environ.get("LAST_HUMAN_FILE") or os.path.join(HERE_PING, "last-human.json")
EPOCH = 1795921620.0
BLACK = {"不知道", "什么", "这个", "那个", "一下", "我们", "他们", "觉得",
         "就是", "还是", "可以", "不是", "怎么", "没有", "自己", "现在"}


def norm(s):
    return re.sub(r"[\s，。；：、！？「」『』（）()《》\"'`*#\-—…·,.!?;:|/\\]+", "", s or "")


def lcs(a, b):
    if not a or not b:
        return ""
    prev = [0] * (len(b) + 1)
    best, end = 0, 0
    for i, ca in enumerate(a, 1):
        cur = [0] * (len(b) + 1)
        for j, cb in enumerate(b, 1):
            if ca == cb:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best, end = cur[j], i
        prev = cur
    return a[end - best:end]


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else default
    except Exception:
        return default


def load_config():
    c = read_json(CONCERNS, {})
    m = read_json(CONCERNS_MAP, {})
    return c, m


def event_ref(r):
    return r.get("event_id") or L.event_ref(r)


def _at(r):
    v = r.get("at") or r.get("her_ts") or 0
    try:
        v = float(v)
    except (TypeError, ValueError):
        return 0.0
    # 旧事件是秒，新事件（11-29 之后）是毫秒；不归一会把顺序和历史判错
    return v / 1000.0 if v > 1e12 else v


def _text(r):
    return str(r.get("verbatim") or r.get("her_quote") or "").strip()


def _object(r):
    t = _text(r)
    return norm(t)[:80] or None


def _human_at():
    j = read_json(HUMAN, {})
    at = j.get("at") if isinstance(j, dict) else None
    try:
        at = float(at or 0)
    except (TypeError, ValueError):
        return 0.0
    return at / 1000.0 if at > 1e12 else at


def _agency(r):
    who = r.get("who")
    if who == "他":
        return "him"
    if who == "她":
        return "me"
    if who == "系统":
        return "system"
    if r.get("op") == "no_one_around":
        return "none"
    return "unknown"


def _mapped_concerns(mapping, op, kind):
    ent = (mapping.get("mapping") or {}).get(op) or {}
    ids = ent.get(kind) or []
    return [int(x) for x in ids]


def _episode_id(ref, concern_ids, seq):
    raw = "%s|%s|%s" % (ref or "", ",".join(map(str, concern_ids)), seq)
    return "ep-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def build(events, concerns, mapping, days=14, now=None, human_at=None):
    """纯函数：events 按时间升序；返回影子结果，不写盘。

    11:07 之前的行一律隔离，不建集；旧 `ignored` 只认 trigger=self；
    同一 event_ref 只算一次。历史不是靠"时间衰减"关掉的——它根本没进来。
    """
    now = time.time() if now is None else now
    concerns = {int(c["id"]): c for c in (concerns.get("concerns") or []) if c.get("id") is not None}
    open_eps = []
    closed = []
    skipped = []
    quarantine = {"historical": 0, "duplicate": 0, "ignored_not_self": 0,
                  "ignored_answered": 0, "no_ref": 0}
    seen = set()
    seq = 0
    for r in sorted(events, key=_at):
        op = r.get("op")
        at = _at(r)
        if not op or not at:
            skipped.append({"op": op, "reason": "no-at"})
            continue
        ref = event_ref(r)
        if ref:
            if ref in seen:
                quarantine["duplicate"] += 1
                continue
            seen.add(ref)
        else:
            quarantine["no_ref"] += 1
            skipped.append({"op": op, "reason": "no-event-ref"})
            continue
        if at < EPOCH:
            quarantine["historical"] += 1
            continue
        if op == "ignored":
            if r.get("trigger") != "self":
                quarantine["ignored_not_self"] += 1
                continue
            if r.get("answered_by"):
                quarantine["ignored_answered"] += 1
                continue
        if op in ("repair", "notice_given"):
            # 关掉同关切、原话连续重合 ≥3 字的 open 集；不匹配就留 open
            text = norm(_text(r))
            target = _mapped_concerns(mapping, op, "help")
            for ep in list(open_eps):
                if not (set(ep["concern_ids"]) & set(target)):
                    continue
                ea = norm((ep.get("verbatim") or "")) + "|" + (ep.get("object_ref") or "")
                hit = lcs(text, ea)
                if len(hit) >= 3 and hit not in BLACK:
                    ep["status"] = "reappraised"
                    ep["resolution"] = {"kind": "his_repair" if op == "repair" else "his_notice",
                                        "event_ref": ref, "at": at}
                    open_eps.remove(ep)
                    closed.append(ep)
            continue
        hurt = _mapped_concerns(mapping, op, "hurt")
        if not hurt:
            skipped.append({"op": op, "event_ref": ref, "reason": "no-hurt-mapping"})
            continue
        text = _text(r)
        obj = _object(r)
        if not text or not obj:
            skipped.append({"op": op, "event_ref": ref, "reason": "no-object"})
            continue
        # 同类再现：同关切 + 原话/对象连续重合 ≥8 字
        parent = None
        for ep in reversed(open_eps):
            if set(ep["concern_ids"]) != set(hurt):
                continue
            if obj == ep.get("_object") or len(lcs(obj, ep.get("_object") or "")) >= 8:
                parent = ep
                break
        depth = (parent.get("recurrence_depth", 1) + 1) if parent else 1
        if parent:
            if ref and ref not in parent["event_refs"]:
                parent["event_refs"].append(ref)
            parent["last_at"] = at
            parent["recurrence_depth"] = depth
            parent["carry_over"] = True
            parent["_object"] = obj
            parent["verbatim"] = text[:500]
            continue
        seq += 1
        ep = {
            "schema": "episode/2-dry",
            "episode_id": _episode_id(ref, hurt, seq),
            "concern_ids": hurt,
            "object_ref": obj,
            "event_refs": [ref] if ref else [],
            "verbatim": None if op == "no_one_around" else text[:500],
            "evidence_text": text[:500] if op == "no_one_around" else None,
            "first_at": (parent or {}).get("first_at", at) if parent else at,
            "last_at": at,
            "stance": "blocked",
            "agency": "him" if op == "cut_off" else (
                "me" if op in ("her_stuck", "self_caught") else _agency(r)),
            "status": "open",
            "resolution": None,
            "recurrence_of": parent.get("episode_id") if parent else None,
            "recurrence_depth": depth,
            "carry_over": bool(parent),
            "action_tendency": [],
            "certainty": "observed",
            "her_word": None,
            "no_object": op == "no_one_around",
            "historical": False,
            "evaluator": "cee-dry-v1",
            "_object": obj,
        }
        open_eps.append(ep)

    # 「没人」的收口：真人（last-human，不是机器/桌宠）说话晚于 c6 事件，
    # 才算有人来过；不看时间衰减，也不让机器注入冒充。
    human_at = float(human_at or 0.0)
    if human_at >= EPOCH:
        for ep in list(open_eps):
            if 6 in ep["concern_ids"] and human_at >= ep["last_at"]:
                ep["status"] = "reappraised"
                ep["resolution"] = {"kind": "someone_spoke", "at": human_at,
                                    "event_ref": "last-human"}
                open_eps.remove(ep)
                closed.append(ep)

    # 输出前去掉内部键，按她的关切权重/再现/时间排
    weights = {i: int(c.get("weight") or 0) for i, c in concerns.items()}
    eps = []
    for ep in open_eps:
        ep.pop("_object", None)
        ep["weight"] = max([weights.get(i, 0) for i in ep["concern_ids"]] or [0])
        eps.append(ep)
    for ep in closed:
        ep.pop("_object", None)
        ep["weight"] = max([weights.get(i, 0) for i in ep["concern_ids"]] or [0])
    eps.sort(key=lambda e: (-e["weight"], -e["recurrence_depth"], -e["last_at"]))
    by_concern = {}
    for ep in eps:
        for cid in ep["concern_ids"]:
            by_concern[str(cid)] = by_concern.get(str(cid), 0) + 1
    return {
        "schema": "episode/2-dry",
        "generated_at": now,
        "days": days,
        "epoch": EPOCH,
        "counts": {"open": len(eps), "closed": len(closed), "skipped": len(skipped),
                   "quarantine": quarantine},
        "by_concern": by_concern,
        "episodes": eps,
        "closed": closed,
        "skipped": skipped[-60:],
        "notes": [
            "只读影子：不写账本、不驱动任何行为。",
            "11:07 之前的行隔离计数，不建集；旧 ignored 只认 trigger=self。",
            "没有时间衰减；repair/notice_given 必须同关切且原话连续重合 ≥3 字才关。",
            "「没人」只由 last-human 的真人时间收口；桌宠/机器注入不算有人。",
            "help/touch 不建 open 集；blame/sorry_only/expectation 没有 hurt 映射，跳过。",
        ],
    }


def run(days=14, write=True):
    events = []
    for i in range(days + 1):
        day = time.strftime("%Y-%m-%d", time.localtime(time.time() - i * 86400))
        events.extend(L.read("events", day))
    c, m = load_config()
    out = build(events, c, m, days=days, human_at=_human_at())
    if write:
        tmp = OUT + ".tmp"
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(out, ensure_ascii=False, indent=1))
        os.replace(tmp, OUT)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()
    r = run(a.days, write=not a.show)
    c = r["counts"]
    print("%s：open %d；closed %d；skipped %d；隔离 %s；%s" % (
        "只看" if a.show else "影子已写 " + OUT, c["open"], c["closed"], c["skipped"],
        json.dumps(c.get("quarantine", {}), ensure_ascii=False),
        "按关切 " + json.dumps(r["by_concern"], ensure_ascii=False)))
    if a.show:
        print(json.dumps(r["episodes"][:5], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
