# -*- coding: utf-8 -*-
"""小鲸的经历归档：把每天真实发生过的事压成一小段“她记得的昨天”。

只写 memory/narrative.jsonl；夜间由 life_tick 在写完日记后调用一次。
不把生气/被晾这类事件写成长期记仇，只保留可核对的日常。
"""
import hashlib
import json
import os
import re
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MEM = os.path.join(HERE, "memory")
TURNS = os.path.join(MEM, "turns.jsonl")
DIARY = os.path.join(MEM, "diary.jsonl")
SELF_MSGS = os.path.join(MEM, "self_msgs.jsonl")
NARR = os.path.join(MEM, "narrative.jsonl")
LEDGER = os.path.join(HERE, "ledger")

MAX_TEXT = 900
_LOCK = threading.Lock()
TEMP_WORDS = ("今天", "昨天", "前天", "昨晚", "早上", "上午", "中午", "下午",
              "傍晚", "晚上", "上次", "之前", "那天", "最近", "前几天")
FOOD_WORDS = ("饭", "吃", "喂", "饿", "饱")
HOME_LIFE_OPS = ("home_play", "home_draw", "home_collect", "home_observe",
                 "home_explore", "home_wait", "home_voice")
PAST_Q = ("做了什么", "干什么", "发生", "说了什么", "说过什么", "记得", "抱", "摸",
          "喂", "玩", "照片", "几次", "多少", "来过", "陪我", "吃", "饿", "开心",
          "难过", "想不想", "有没有", "是不是", "说过", "聊")
NEG_RE = re.compile(r"不要你|不想要你|不喜欢你|送走|滚开|滚蛋|别烦我|讨厌你|去死|闭嘴|不养你")
SPEAKER_RE = re.compile(
    r"^\s*(?:【手机】\s*)?[\[【]\s*(主人|陌生人)\s*[\]】]\s*")


def _rows(path):
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    rows.append(r)
    except OSError:
        pass
    return rows


def _day_key(now):
    return time.strftime("%Y-%m-%d", time.localtime(now))


def _clip(s, n=90):
    s = re.sub(r"\s+", " ", (s or "").strip())
    return s[:n]


def _day_at(day, hh=23, mm=59):
    try:
        return time.mktime(time.strptime("%s %02d:%02d" % (day, hh, mm), "%Y-%m-%d %H:%M"))
    except Exception:
        return time.time()


def _on_day(at, day):
    try:
        return _day_key(float(at or 0)) == day
    except Exception:
        return False


def _turns_for(day):
    return [r for r in _rows(TURNS) if _on_day(r.get("at"), day)]


def _events_for(day):
    return [r for r in _rows(os.path.join(LEDGER, "events-%s.jsonl" % day))
            if r.get("kind") == "events"]


def _self_for(day):
    return [r for r in _rows(SELF_MSGS) if _on_day(r.get("at"), day) and r.get("text")]


def _diary_for(day):
    for r in reversed(_rows(DIARY)):
        if r.get("date") == day and (r.get("text") or "").strip():
            return r
    return {}


def _turn_speaker(r):
    who = r.get("who")
    if who in ("主人", "陌生人"):
        return who
    m = SPEAKER_RE.match(r.get("user") or "")
    if m:
        return m.group(1)
    return "主人" if who in (None, "") else who


def _owner_turns(rows):
    return [r for r in rows
            if _turn_speaker(r) == "主人" and (r.get("user") or "").strip()]


def _ev(events, op):
    return [e for e in events
            if e.get("op") == op and (e.get("who") in (None, "", "他", "主人"))
            and (e.get("verbatim") or "").strip()]


def _visits(rows, gap=15 * 60):
    """主人到缸边来一次：同一段 15 分钟里的点击/互动/说话都算同一次。"""
    ats = sorted(float(r.get("at") or 0) for r in rows if r.get("at"))
    n, last = 0, None
    for at in ats:
        if last is None or at - last > gap:
            n += 1
        last = at
    return n


def _summary(day, turns, events, diary):
    owner = _owner_turns(turns)
    home = [e for e in events if e.get("channel") == "home"]
    home_master = [e for e in home if e.get("who") in ("他", "主人")
                   and (e.get("verbatim") or "").strip()
                   and not str(e.get("verbatim") or "").startswith("你")]
    visits = _visits(home_master)
    home_mine = [e for e in home if e.get("who") not in ("他", "主人")
                 and e.get("op") in HOME_LIFE_OPS and (e.get("verbatim") or "").strip()]
    feeds = _ev(events, "feed")
    pets = [e for e in events
            if e.get("op") in ("pet", "repair") and e.get("who") in (None, "", "他", "主人")]
    plays = _ev(events, "play")
    photos = _ev(events, "photo")
    returns = _ev(events, "return")
    selfs = _self_for(day)
    if owner:
        n = len(owner)
        text = "今天主人跟我说了%d句话" % n
        if feeds:
            text += "，喂了我%d次饭" % len(feeds)
        if pets:
            text += "，抱/哄过我%d次" % len(pets)
        if plays:
            text += "，一起玩过"
        if returns:
            text += "，回来陪过我"
        if photos:
            text += "，还发照片给我看"
        text += "。"
        last = None
        for t in reversed(owner):
            if not NEG_RE.search(t.get("verbatim") or t.get("user") or ""):
                last = t
                break
        last_text = (last.get("verbatim") or last.get("user") or "") if last else ""
        if last_text:
            text += "最后主人说“%s”" % _clip(last_text, 26)
            if (last.get("assistant") or "").strip():
                text += "，我说“%s”" % _clip(last.get("assistant"), 26)
            text += "。"
    else:
        if home_master:
            text = "今天主人没跟我说话，但到缸边来过%d次" % visits
            if any(e.get("op") == "home_note" for e in home_master):
                text += "，留了一张便签"
            text += "。"
        else:
            text = "今天主人没来，我一个人待着。"
    if owner and home_master:
        text += "主人还到缸边来过%d次" % visits
        if any(e.get("op") == "home_note" for e in home_master):
            text += "，留了一张便签"
        text += "。"
    acts = []
    for e in home_mine:
        if e.get("op") == "home_voice":
            v = "在%s喊：“%s”" % (e.get("place") or "门口", _clip(e.get("verbatim"), 20))
        else:
            v = _clip(e.get("verbatim"), 24)
        if v and v not in acts:
            acts.append(v)
    if acts:
        text += "在家里，你%s。" % "；".join(acts[-2:])
    if selfs:
        text += "我自己给主人发了%d条消息。" % len(selfs)
    return text


def _prefs(day, turns):
    out = []
    seen = set()
    for t in _owner_turns(turns):
        u = t.get("user") or ""
        candidates = []
        m = re.search(r"我(?:最|很|挺)?喜欢([^，。！？!?；;\n]{1,20})", u)
        if m:
            candidates.append(("喜欢", m.group(1)))
        m = re.search(r"我(?:最|很|挺)?爱吃([^，。！？!?；;\n]{1,20})", u)
        if m:
            candidates.append(("喜欢吃", m.group(1)))
        m = re.search(r"我不喜欢([^，。！？!?；;\n]{1,20})", u)
        if m:
            candidates.append(("不喜欢", m.group(1)))
        m = re.search(r"我讨厌([^，。！？!?；;\n]{1,20})", u)
        if m:
            candidates.append(("讨厌", m.group(1)))
        m = re.search(r"我不吃([^，。！？!?；;\n]{1,20})", u)
        if m:
            candidates.append(("不吃", m.group(1)))
        for verb, x in candidates:
            x = x.strip(" 的了啦呀哦啊")
            if not x or len(x) > 14:
                continue
            if any(k in x for k in ("你", "小鲸", "主人", "他", "她")):
                continue
            if any(k in x for k in ("什么", "啥", "哪", "谁", "怎么", "多少")):
                continue
            text = "主人%s%s" % (verb, x)
            key = re.sub(r"\s+", "", text)
            if key in seen:
                continue
            seen.add(key)
            out.append({
                "id": "%s-pref-%s" % (day, hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]),
                "date": day, "kind": "pref", "text": text,
                "at": float(t.get("at") or 0),
            })
    return out[:4]


def _existing_ids():
    return {r.get("id") for r in _rows(NARR) if r.get("id")}


def _existing_pref_texts():
    return {(r.get("text") or "") for r in _rows(NARR) if r.get("kind") == "pref"}


def _append(rows):
    if not rows:
        return 0
    with _LOCK:
        os.makedirs(MEM, exist_ok=True)
        with open(NARR, "a", encoding="utf-8", newline="\n") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(rows)


def _records_for_day(day, turns, events, diary):
    ids = _existing_ids()
    pref_texts = _existing_pref_texts()
    out = []
    if diary:
        text = _clip(diary.get("text") or "", MAX_TEXT)
        if text and ("%s-diary" % day) not in ids:
            out.append({"id": "%s-diary" % day, "date": day, "kind": "diary",
                        "text": text, "at": float(diary.get("at") or _day_at(day)),
                        "source": diary.get("source") or ""})
    text = _summary(day, turns, events, diary)
    if text and ("%s-day" % day) not in ids:
        out.append({"id": "%s-day" % day, "date": day, "kind": "day",
                    "text": text, "at": _day_at(day)})
    for r in _prefs(day, turns):
        if r["id"] not in ids and r["text"] not in pref_texts:
            out.append(r)
    return out


def consolidate(now=None, dry=False):
    """当天归档；已有当天记录就跳过。返回新写入的条数/记录。"""
    now = now or time.time()
    day = _day_key(now)
    turns = _turns_for(day)
    events = _events_for(day)
    diary = _diary_for(day)
    rows = _records_for_day(day, turns, events, diary)
    if not rows:
        return []
    if dry:
        return rows
    _append(rows)
    return rows


def recent_day_text(now=None, max_chars=120):
    """给主动消息当背景：最近可核对的一天，不要复述、不要报数字。"""
    now = now or time.time()
    today = _day_key(now)
    yday = _day_key(now - 86400)
    rows = [r for r in _rows(NARR)
            if r.get("kind") == "day" and r.get("text") and r.get("date") in (today, yday)]
    if not rows:
        return ""
    rows.sort(key=lambda r: float(r.get("at") or 0))
    row = rows[-1]
    text = _clip(row.get("text") or "", max_chars)
    if text and row.get("date") != today:
        text = re.sub(r"^今天", "昨天", text)
    return text


def backfill(days=30, dry=False):
    """按日记/对话把过去几天补成经历；只补缺的，不覆盖。"""
    now = time.time()
    total = []
    for i in range(max(1, days)):
        day = _day_key(now - i * 86400)
        turns = _turns_for(day)
        events = _events_for(day)
        diary = _diary_for(day)
        if not turns and not events and not diary:
            continue
        rows = _records_for_day(day, turns, events, diary)
        if rows and not dry:
            _append(rows)
        total.extend(rows)
    return total


def _date_for_query(u, now):
    if "前天" in u:
        return _day_key(now - 2 * 86400)
    if "昨天" in u or "昨晚" in u:
        return _day_key(now - 86400)
    if "今天" in u:
        return _day_key(now)
    return ""


def _label(day, now):
    if day == _day_key(now):
        return "今天"
    if day == _day_key(now - 86400):
        return "昨天"
    if day == _day_key(now - 2 * 86400):
        return "前天"
    try:
        d = time.strptime(day, "%Y-%m-%d")
        return "%d月%d日" % (d.tm_mon, d.tm_mday)
    except Exception:
        return day


def _snippet(text, n=90):
    t = re.sub(r"\s+", " ", text or "").strip()
    parts = re.split(r"(?<=[。！？!?])", t)
    out = "".join(parts[:2]).strip()
    return _clip(out or t, n)


def _dated_text(text, day, now):
    label = _label(day, now)
    if label == "今天":
        return text
    t = (text or "").replace("今天", label, 1)
    if label == "昨天":
        t = t.replace("今晚", "昨晚", 1)
    return t


def _pref_recall(u, now):
    if not (("主人" in u and any(k in u for k in ("喜欢", "不喜欢", "讨厌", "爱吃", "不吃", "口味", "吃啥", "吃什么")))
            or re.search(r"我(?:最|很|挺)?(?:喜欢|爱吃|不喜欢|不吃|讨厌).{0,4}(?:什么|啥|哪|口味)", u)):
        return []
    rows = [r for r in _rows(NARR) if r.get("kind") == "pref" and r.get("text")]
    # 还没到 22:00 归档时，今天的偏好也要能当场查到。
    for day in (_day_key(now), _day_key(now - 86400)):
        rows.extend(_prefs(day, _turns_for(day)))
    rows.sort(key=lambda r: float(r.get("at") or 0), reverse=True)
    out, seen = [], set()
    for r in rows:
        text = r.get("text") or ""
        # 同一件事只留最新一条，避免旧偏好和新偏好顶牛。
        key = re.sub(r"^主人(?:喜欢|不喜欢|讨厌|爱吃|不吃)", "", text)
        if key in seen:
            continue
        seen.add(key)
        out.append("你记得：%s。" % text)
        if len(out) >= 2:
            break
    return out


def recall(user, now=None):
    now = now or time.time()
    u = user or ""
    bits = _pref_recall(u, now)
    if bits:
        return bits
    if not any(k in u for k in TEMP_WORDS):
        return []
    if not any(k in u for k in PAST_Q):
        return []
    day = _date_for_query(u, now)
    records = _rows(NARR)
    if not records:
        return []
    if day:
        todays = [r for r in records if r.get("date") == day]
        if not todays:
            return []
        wants_fact = any(k in u for k in FOOD_WORDS + (
            "抱", "摸", "玩", "照片", "几次", "多少", "来过", "陪我", "喂过"))
        day_rows = [r for r in todays if r.get("kind") == "day"]
        diary_rows = [r for r in todays if r.get("kind") == "diary"]
        picked = day_rows if wants_fact else (diary_rows or day_rows)
        if not picked:
            return []
        r = picked[-1]
        text = r.get("text") if r.get("kind") == "day" else _snippet(r.get("text"))
        text = _dated_text(text, day, now)
        return ["你记得（%s）：%s" % (_label(day, now), _clip(text, 100))]
    # “上次/之前/那天”：只按词面重合找，不凭时间硬猜。
    q = set(re.findall(r"[\u4e00-\u9fff]{2}", u))
    scored = []
    for r in records:
        if r.get("kind") not in ("day", "diary"):
            continue
        text = r.get("text") or ""
        score = sum(1 for k in q if k in text)
        if score >= 2:
            scored.append((score, float(r.get("at") or 0), r))
    if not scored:
        if any(k in u for k in ("上次", "之前", "最近", "那天")):
            cand = [r for r in records if r.get("kind") in ("day", "diary")]
            cand.sort(key=lambda r: float(r.get("at") or 0))
            if cand:
                r = cand[-1]
                text = r.get("text") if r.get("kind") == "day" else _snippet(r.get("text"))
                text = _dated_text(text, r.get("date") or "", now)
                return ["你记得（%s）：%s" % (_label(r.get("date") or "", now), _clip(text, 100))]
        return []
    scored.sort(key=lambda x: (-x[0], -x[1]))
    r = scored[0][2]
    text = r.get("text") if r.get("kind") == "day" else _snippet(r.get("text"))
    text = _dated_text(text, r.get("date") or "", now)
    return ["你记得（%s）：%s" % (_label(r.get("date") or "", now), _clip(text, 100))]


def show(limit=10):
    rows = _rows(NARR)
    return rows[-limit:]


if __name__ == "__main__":
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    if "--today" in sys.argv:
        print(json.dumps(consolidate(), ensure_ascii=False, indent=1))
    elif "--backfill" in sys.argv:
        i = sys.argv.index("--backfill")
        n = int(sys.argv[i + 1]) if i + 1 < len(sys.argv) and sys.argv[i + 1].isdigit() else 30
        print(json.dumps(backfill(n), ensure_ascii=False, indent=1))
    elif "--dry" in sys.argv:
        print(json.dumps(consolidate(dry=True), ensure_ascii=False, indent=1))
    elif "--reset" in sys.argv:
        if os.path.exists(NARR):
            dst = NARR + ".bak-%s" % time.strftime("%Y%m%d-%H%M%S")
            os.replace(NARR, dst)
            print("archived to %s" % dst)
        else:
            print("nothing to reset")
    else:
        print(json.dumps(show(), ensure_ascii=False, indent=1))
