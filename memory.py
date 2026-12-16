# -*- coding: utf-8 -*-
"""小鲸的记忆：最近对话 + 少量事实。只写本目录 memory/。"""
import hashlib
import json
import os
import re
import threading
import time
import urllib.request

import narrative as N
import settings

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "memory")
TURNS = os.path.join(DIR, "turns.jsonl")
FACTS = os.path.join(DIR, "facts.json")
VEC = os.path.join(DIR, "vec.jsonl")
_PROBE_OFF = False
EMBED_URL = settings.EMBED_URL
_vec_lock = threading.Lock()
_vec_cache = {"mtime": None, "rows": []}
SEED = {
    "名字": "小鲸",
    "怕": "一个人",
    "喜欢": "大白饭",
    "以前": "住在街上的纸盒里，没人要，饿得哭",
    "过去": "前主人记不清了，只觉得自己没啥用，被丢下了",
    "小床": "暖和小床；你有时喜欢偷偷跑到主人睡觉的地方",
}


def _load_facts():
    try:
        with open(FACTS, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else dict(SEED)
    except Exception:
        return dict(SEED)


def _save_facts(facts):
    os.makedirs(DIR, exist_ok=True)
    tmp = FACTS + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(facts, f, ensure_ascii=False, indent=1)
    os.replace(tmp, FACTS)


def _turns(limit=60):
    if not os.path.exists(TURNS):
        return []
    rows = []
    with open(TURNS, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    return rows[-limit:]


def _clean(s):
    return re.sub(r"[（(][^）)]*[）)]", "", s or "").strip()


SPEAKER_RE = re.compile(r"^\s*(?:【手机】\s*)?[\[【]\s*(主人|陌生人)\s*[\]】]\s*")


def _row_speaker(r):
    who = r.get("w") or r.get("who")
    if who in ("主人", "陌生人"):
        return who
    m = SPEAKER_RE.match(r.get("u") or r.get("user") or "")
    if m:
        return m.group(1)
    return "主人"


def _embed(texts, timeout=3.0):
    body = json.dumps({"texts": texts}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(EMBED_URL, data=body, method="POST")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8")).get("vectors") or []


def _turn_hash(user, assistant):
    return hashlib.sha1(((user or "") + "\x00" + (assistant or "")).encode("utf-8")).hexdigest()[:16]


def _vec_rows():
    try:
        m = os.path.getmtime(VEC)
    except OSError:
        return []
    if _vec_cache["mtime"] != m:
        rows = []
        try:
            with open(VEC, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            rows.append(json.loads(line))
                        except ValueError:
                            pass
        except OSError:
            return []
        _vec_cache.update(mtime=m, rows=rows)
    return _vec_cache["rows"]


def _vec_append(row):
    with _vec_lock:
        os.makedirs(DIR, exist_ok=True)
        with open(VEC, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    _vec_cache["mtime"] = None
    _vec_prune()


def _vec_prune(keep=1000, trigger=1200):
    with _vec_lock:
        rows = _vec_rows()
        if len(rows) <= trigger:
            return
        tmp = VEC + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                for r in rows[-keep:]:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
            os.replace(tmp, VEC)
            _vec_cache["mtime"] = None
        except OSError:
            pass


def _clear_prefix(s):
    s = re.sub(r"^\[照片\]\s*", "", s or "")
    return re.sub(r"^【手机】\s*", "", s).strip()


def _poll(texts):
    try:
        return _embed(texts, timeout=30)
    except Exception:
        return []


def _vec_add(user, assistant, who="主人"):
    a = (assistant or "").strip()
    if not a:
        return
    h = _turn_hash(user, assistant)
    if any(r.get("h") == h for r in _vec_rows()):
        return
    vecs = _poll(["主人：" + (user or "")[:80] + "。小鲸：" + a[:80],
                  "主人：" + _clear_prefix(user)[:80]])
    if len(vecs) < 2:
        return
    _vec_append({"h": h, "u": (user or "")[:80], "a": a[:80], "w": who,
                 "v": vecs[0], "uv": vecs[1], "at": time.time()})
    _vec_cache["mtime"] = None


def _vec_async(user, assistant, who="主人"):
    threading.Thread(target=_vec_add, args=(user, assistant, who), daemon=True).start()


def _semantic(user, speaker=None):
    rows = _vec_rows()
    u = _clear_prefix(user)
    if not rows or not u:
        return []
    try:
        qv = _embed([u], timeout=2.5)[0]
    except Exception:
        return []
    scored = []
    for r in rows[-400:]:
        if speaker and _row_speaker(r) != speaker:
            continue
        v, uv = r.get("v") or [], r.get("uv") or []
        if len(v) != len(qv) or len(uv) != len(qv):
            continue
        sv = sum(x * y for x, y in zip(qv, v))
        su = sum(x * y for x, y in zip(qv, uv))
        scored.append((sv, su, r))
    scored.sort(key=lambda x: -(x[0] + x[1]))
    for sv, su, r in scored[:2]:
        if sv < 0.5 or su < 0.42:
            continue
        a = _clean(r.get("a"))
        if a:
            pu = _clean(_clear_prefix(r.get("u")))[:30]
            w = _row_speaker(r)
            lead = "上次主人说" if w == "主人" else "上次有人对你说"
            return ["%s“%s”，你说“%s”。" % (lead, pu, a[:30])]
    return []


HOME_Q = ("家", "在家", "缸", "缸边", "门口", "窗边", "被窝", "篮子", "浴盆", "水里",
          "泡泡", "积木", "画画", "画了", "石头", "贝壳", "便签", "小饼干", "玩具", "架子")
HOME_ACT_Q = ("干嘛", "干什么", "干了什么", "做什么", "做了什么", "干了啥", "做啥",
              "做了啥", "忙什么", "玩什么", "玩了什么", "有什么", "怎么样")
HOME_VISIT_Q = ("来过", "来了", "来看", "来缸", "缸边", "来家里", "坐下", "喂我",
                "留了", "便签", "陪我")
HOME_SHOW_OPS = ("home_play", "home_draw", "home_collect", "home_observe",
                 "home_explore", "home_wait", "home_voice", "home_wake")


def _f(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


PHOTO_Q = ("照片", "图片", "给我看", "发过", "看过")
EPISODE_Q = ("一起", "做过", "干过", "玩过", "记得", "出去", "带我", "前几天", "上次", "之前")


def _photo_events():
    """她真收到过的照片：从对话记录里取（标题 + 时间），只当记忆。"""
    pics = []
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
                u = str(r.get("user") or "")
                if u.startswith("[照片]"):
                    cap = _clear_prefix(u[len("[照片]"):].strip())
                    pics.append((_f(r.get("at")), cap))
    except OSError:
        return []
    return pics


def _episode_recall(u, now):
    """她真经历过的事：照片、一起玩、喂饭、便签。没有就不给，别让模型现编。"""
    out = []
    if any(k in u for k in PHOTO_Q):
        pics = _photo_events()
        if pics:
            picks, seen = [], set()
            for at, cap in sorted(pics, reverse=True):
                key = cap or "-"
                if key in seen:
                    continue
                seen.add(key)
                picks.append("%s%s" % (time.strftime("%m-%d", time.localtime(at)),
                                       ("「%s」" % cap) if cap else "一张照片"))
                if len(picks) >= 4:
                    break
            out.append("你记得：主人给你发过照片：%s。" % "、".join(reversed(picks)))
        else:
            out.append("你记得：主人还没给你发过照片。")
    if "出去" in u or "带我" in u or "外面" in u:
        out.append("你记得：你一直住在家里，没有跟主人出去过；外面的事都是主人拍成照片给你看的。")
    if any(k in u for k in ("一起", "做过", "干过", "玩过", "记得", "前几天", "上次")):
        ev = []
        for i in range(4):
            day = N._day_key(now - i * 86400)
            try:
                rows = N._events_for(day)
            except Exception:
                continue
            for r in rows:
                op = r.get("op") or ""
                v = (r.get("verbatim") or "").strip()
                at = _f(r.get("at"))
                if op == "home_play" and v:
                    ev.append((at, "你们一起玩：%s" % v[:24]))
                elif op == "home_feed":
                    ev.append((at, "主人喂你吃了小饼干"))
                elif op == "home_bath":
                    if r.get("forced") or r.get("her_stance") == "refuse":
                        ev.append((at, "主人把你抱进浴盆洗了澡"))
                    else:
                        ev.append((at, "主人给你放了洗澡水"))
                elif op == "home_note" and v:
                    ev.append((at, "主人在门口给你留了张便签"))
        if ev:
            ev.sort()
            picked, seen = [], set()
            for at, t in reversed(ev):
                if t in seen:
                    continue
                seen.add(t)
                picked.append("%s %s" % (time.strftime("%m-%d", time.localtime(at)), t))
                if len(picked) >= 3:
                    break
            out.append("你记得最近：%s。" % "；".join(picked[::-1]))
    return out


def _hhmm(at):
    return time.strftime("%H:%M", time.localtime(_f(at)))


def _home_recall(u, now):
    """家里真发生过的事：问“刚才/今天在家干嘛”“主人来过吗”时从账本里取。"""
    visit = ("主人" in u) and any(k in u for k in HOME_VISIT_Q)
    act = any(k in u for k in HOME_ACT_Q) and (
        any(k in u for k in HOME_Q) or any(k in u for k in ("刚才", "刚刚")))
    if not (visit or act):
        return []
    if "前天" in u:
        day = N._day_key(now - 2 * 86400)
    elif "昨天" in u or "昨晚" in u:
        day = N._day_key(now - 86400)
    else:
        day = N._day_key(now)
    if day == N._day_key(now):
        label = "今天"
    elif day == N._day_key(now - 86400):
        label = "昨天"
    else:
        label = "前天"
    recent = "刚才" in u or "刚刚" in u
    try:
        rows = [r for r in N._events_for(day) if r.get("channel") == "home"]
    except Exception:
        return []
    out = []
    if visit:
        visits = sorted((r for r in rows if r.get("who") in ("他", "主人")
                         and (r.get("verbatim") or "").strip()),
                        key=lambda r: _f(r.get("at")))
        if "便签" in u:
            notes = [r for r in visits if r.get("op") == "home_note"]
            if notes:
                visits = notes
        if visits:
            parts = []
            for r in visits[-2:]:
                v = r["verbatim"].strip()
                if r.get("op") == "home_note":
                    t = v.split("便签：", 1)[-1].strip()
                    parts.append("%s 留了一张便签“%s”" % (_hhmm(r.get("at")), t[:40]))
                    continue
                if v.startswith("主人"):
                    v = v[2:]
                parts.append("%s %s" % (_hhmm(r.get("at")), v[:30]))
            out.append("你记得（%s）：主人来过，%s。" % (label, "；".join(parts)))
        else:
            out.append("你记得（%s）：主人还没到缸边来过。" % label)
    if act:
        acts = sorted((r for r in rows if r.get("who") not in ("他", "主人")
                       and r.get("op") in HOME_SHOW_OPS
                       and (r.get("verbatim") or "").strip()),
                      key=lambda r: _f(r.get("at")))
        if recent:
            acts = [r for r in acts if now - _f(r.get("at")) <= 3 * 3600]
        picked, seen = [], set()
        for r in reversed(acts):
            v = r["verbatim"].strip()
            if v in seen:
                continue
            seen.add(v)
            picked.append(r)
            if len(picked) >= 2:
                break
        if picked:
            parts = []
            for r in picked:
                v = r["verbatim"].strip()
                if r.get("op") == "home_voice":
                    v = "你在%s喊：“%s”" % (r.get("place") or "门口", v[:24])
                else:
                    if not v.startswith("你"):
                        v = "你" + v
                    v = v[:34]
                parts.append("%s %s" % (_hhmm(r.get("at")), v))
            out.append("你记得（%s）：%s。" % ("刚才" if recent else label,
                                             "；".join(parts)))
    return out


def remember(user, assistant, who="主人", trace=""):
    if not (user or assistant):
        return
    os.makedirs(DIR, exist_ok=True)
    row = {"at": time.time(), "user": user, "assistant": assistant, "who": who}
    if trace:
        row["trace"] = trace
    with open(TURNS, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    facts = _load_facts()
    # 名字固定来自人格设定；只从“整句就是我叫X”里学主人名字，避免“我叫别人过来啦”被误记
    if user:
        m = re.match(r"^\s*我(?:的名字)?叫([\u4e00-\u9fff]{2,4})\s*[。！？!?]?\s*$", user)
        if m and not m.group(1).startswith(("什么", "啥", "你", "主人")):
            facts["主人名字"] = m.group(1)
    _save_facts(facts)
    _vec_async(user, assistant, who)


def _bigrams(s):
    s = re.sub(r"\s+", "", s or "")
    return {s[i:i + 2] for i in range(len(s) - 1)}


ROUTE = os.path.join(DIR, "route.json")


def _engine():
    try:
        with open(ROUTE, encoding="utf-8") as f:
            return (json.load(f) or {}).get("engine") or "v2"
    except (OSError, ValueError):
        return "v2"


def _facts_bits(u, include_history=True):
    facts = _load_facts()
    bits = []
    # “我喜欢吃什么”问的是说话人自己，不能拿小鲸自己的口味去顶。
    self_pref = bool(re.search(r"我(?:最|很|挺)?(?:喜欢|爱吃|不喜欢|不吃|讨厌|吃)", u))
    if any(k in u for k in ("介绍", "你是谁", "叫什么", "名字")):
        if facts.get("名字"):
            bits.append("你叫%s。" % facts["名字"])
        if facts.get("怕"):
            bits.append("你怕%s。" % facts["怕"])
        if facts.get("喜欢"):
            bits.append("你喜欢%s。" % facts["喜欢"])
    if "主人" in u and ("名字" in u or "叫什么" in u):
        if facts.get("主人名字"):
            bits.append("主人叫%s。" % facts["主人名字"])
    if include_history and any(k in u for k in ("以前", "之前", "前主人", "纸盒", "街上", "丢掉", "丢下", "不要我")):
        if facts.get("以前"):
            bits.append("%s。" % facts["以前"])
        if facts.get("过去"):
            bits.append("%s。" % facts["过去"])
    if include_history and any(k in u for k in ("床", "睡觉", "睡哪")) and facts.get("小床"):
        bits.append("你的小床%s。" % facts["小床"])
    if (any(k in u for k in ("饭", "吃", "饿")) and facts.get("喜欢")
            and not self_pref
            and not ("主人" in u and any(k in u for k in ("喜欢", "爱吃", "吃什么")))):
        bits.append("你最喜欢%s。" % facts["喜欢"])
    if any(k in u for k in ("怕", "一个人")) and facts.get("怕"):
        bits.append("你最怕%s。" % facts["怕"])
    return bits


def _recall_v2(u, speaker, now):
    """事件记忆 v2：事实 + 经历（记忆条目），三态诚实由 memory_events 给。"""
    bits = _facts_bits(u, include_history=False)
    own_pref = bool(re.search(
        r"我(?:最|很|挺)?(?:喜欢|爱吃|不喜欢|不吃|讨厌).{0,4}(?:什么|啥|哪|口味)", u))
    # 别人问“我喜欢吃什么”：别拿小鲸自己的吃饭经历去顶
    if not (own_pref and speaker not in (None, "主人")):
        try:
            import memory_events as ME
            items, cov, meta = ME.retrieve(u, speaker, now=now)
            bits.extend(items)
            try:
                if not _PROBE_OFF:
                    probe = {"at": now, "q": u[:60], "who": speaker or "", "cov": cov,
                             "items": len(items), "route": (meta or {}).get("route")}
                    path = os.path.join(os.path.dirname(DIR), "session", "memory-probe.jsonl")
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with open(path, "a", encoding="utf-8") as f:
                        f.write(json.dumps(probe, ensure_ascii=False) + chr(10))
            except OSError:
                pass
        except Exception:
            pass
    out = []
    for b in bits:
        if b and b not in out:
            out.append(b)
    return chr(10).join("- " + b for b in out[:4])


def recall(user, speaker=None, now=None):
    u = user or ""
    now = now or time.time()
    if _engine() == "v2":
        return _recall_v2(u, speaker, now)
    bits = _facts_bits(u)
    try:
        bits.extend(_home_recall(u, now))
    except Exception:
        pass
    temporal = any(k in u for k in (
        "今天", "昨天", "前天", "昨晚", "上次", "之前", "那天", "最近", "前几天"))
    if temporal or any(k in u for k in EPISODE_Q) or any(k in u for k in PHOTO_Q):
        try:
            bits.extend(_episode_recall(u, now))
        except Exception:
            pass
    own_pref_q = bool(re.search(
        r"我(?:最|很|挺)?(?:喜欢|爱吃|不喜欢|不吃|讨厌).{0,4}(?:什么|啥|哪|口味)", u))
    owner_pref = (("主人" in u and any(k in u for k in (
        "喜欢", "不喜欢", "讨厌", "爱吃", "不吃", "口味", "吃什么")))
        or (speaker in (None, "主人") and own_pref_q))
    if temporal or owner_pref:
        try:
            bits.extend(N.recall(u))
        except Exception:
            pass
    if not bits and (temporal or owner_pref):
        # 没有可核对的经历/偏好时，不拿旧对话硬猜“昨天/主人喜欢”。
        return ""
    if not bits:
        bits.extend(_semantic(u, speaker))
    if not bits:
        q = _bigrams(u)
        scored = []
        for t in _turns():
            if speaker and _row_speaker(t) != speaker:
                continue
            score = len(q & _bigrams(t.get("assistant") or ""))
            if score >= 2:
                scored.append((score, t))
        scored.sort(key=lambda x: -x[0])
        for _, t in scored[:2]:
            a = re.sub(r"[（(][^）)]*[）)]", "", t.get("assistant") or "").strip()
            if a:
                bits.append("上次你说过：%s" % a[:50])
    out = []
    for b in bits:
        if b not in out:
            out.append(b)
    return "\n".join("- " + b for b in out[:3])


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    if "--backfill" in sys.argv:
        i = sys.argv.index("--backfill")
        n = int(sys.argv[i + 1]) if i + 1 < len(sys.argv) and sys.argv[i + 1].isdigit() else 200
        rows = _turns(limit=max(n, 1))
        known = {r.get("h") for r in _vec_rows()}
        todo = [t for t in rows if _turn_hash(t.get("user"), t.get("assistant")) not in known
                and (t.get("assistant") or "").strip()]
        added = 0
        for k in range(0, len(todo), 16):
            batch = todo[k:k + 16]
            texts = []
            for t in batch:
                texts.append("主人：" + (t.get("user") or "")[:80] + "。小鲸：" + (t.get("assistant") or "")[:80])
                texts.append("主人：" + _clear_prefix(t.get("user"))[:80])
            try:
                vecs = _embed(texts, timeout=60)
            except Exception as e:
                print("embed failed:", e)
                break
            for j, t in enumerate(batch):
                if 2 * j + 1 >= len(vecs):
                    break
                _vec_append({"h": _turn_hash(t.get("user"), t.get("assistant")),
                             "u": (t.get("user") or "")[:80],
                             "a": (t.get("assistant") or "")[:80],
                             "v": vecs[2 * j], "uv": vecs[2 * j + 1],
                             "at": t.get("at") or 0})
                added += 1
        print("backfill: candidates=%d added=%d" % (len(todo), added))
