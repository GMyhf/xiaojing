# -*- coding: utf-8 -*-
"""小鱼的生活节拍器：唯一写 ping/life.json；按真实时间决定她醒着/困了/想主人，
以及在合适的窗口给主人发一条短消息（每天上限 4 条，间隔≥90 分钟）。
困到 92 且主人安静 30 分钟时她自己睡；24 小时内说过 2 条“饿/饭”后，后续主动消息不再提饿、饭、吃。

可以单独跑：pythonw life_tick.py；--once 只跑一轮打印，--dry 不发消息。
"""
import json
import os
import random
import re
import sys
import time
import urllib.request

import settings

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SESS = os.path.join(HERE, "session")
PING = os.path.join(HERE, "ping")
LIFE = os.path.join(PING, "life.json")
SELF_MSGS = os.path.join(HERE, "memory", "self_msgs.jsonl")
TURNS = os.path.join(HERE, "memory", "turns.jsonl")
DIARY = os.path.join(HERE, "memory", "diary.jsonl")
LEDGER = os.path.join(HERE, "ledger")
MODEL = settings.MODEL_URL

import satiety as S            # noqa: E402
import life as LIFE_M          # noqa: E402
import mood as MD              # noqa: E402
import desire as D             # noqa: E402
import emotion as EM           # noqa: E402
import narrative as NAR        # noqa: E402
import sleep as SL             # noqa: E402

try:
    import home_world as HW     # noqa: E402
except Exception:
    HW = None

try:
    import voice as V           # noqa: E402
except Exception:
    V = None

LOOP_SEC = 300
SELF_CAP = 4
MIN_GAP = 90 * 60
USER_COOLDOWN = 30 * 60
SELF_SLEEP_AT = 92
SELF_SLEEP_QUIET = 30 * 60
HUNGER_CAP = 2
HUNGER_RE = re.compile(r"饿|白饭|米饭|饭饭|吃饭|吃点|大饭")
# 她自己想说的话（醒来/换活动时决定的），落在家里这个文件里等着发
SAY_PENDING = os.path.join(HW.HOME_DIR, "say_pending.json") if HW else ""


def log(msg):
    try:
        os.makedirs(SESS, exist_ok=True)
        with open(os.path.join(SESS, "life.log"), "a", encoding="utf-8", newline="\n") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def read_json(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else default
    except Exception:
        return default


def write_life(st):
    os.makedirs(PING, exist_ok=True)
    tmp = LIFE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, LIFE)


def model_up():
    try:
        url = MODEL.replace("/v1/chat/completions", "/v1/models")
        with urllib.request.urlopen(url, timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def _lat(label, t0, ok):
    try:
        path = os.path.join(HERE, "ping", "chat-latency.jsonl")
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": t0, "kind": label, "ms": int((time.time() - t0) * 1000),
                                "ok": ok}, ensure_ascii=False) + "\n")
    except Exception:
        pass


def call_model(system, user, max_tokens=80, label="life:say"):
    t0 = time.time()
    body = json.dumps({"model": settings.MODEL_NAME,
                       "messages": [{"role": "system", "content": system},
                                    {"role": "user", "content": user}],
                       "temperature": 0.9, "top_p": 0.95, "max_tokens": max_tokens,
                       "priority": 3},
                      ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(MODEL, data=body, method="POST")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            out = json.loads(r.read().decode("utf-8"))["choices"][0]["message"]["content"].strip()
        _lat(label, t0, True)
        return out
    except Exception:
        _lat(label, t0, False)
        raise


def clean(s):
    s = re.sub(r"\*[^*\n]{0,24}\*", "", s or "")
    s = re.sub(r"[（(][^（）()\n]{0,20}[）)]", "", s)
    s = re.sub(r"[\[【][^\[\]【】\n]{0,24}[\]】]", "", s)
    s = re.sub(r"[A-Za-z]+", "", s)
    s = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", s)
    s = s.translate(str.maketrans({
        "頭": "头", "魚": "鱼", "鯨": "鲸", "飯": "饭", "嗎": "吗", "麼": "么",
        "說": "说", "個": "个", "們": "们", "這": "这", "時": "时", "間": "间",
        "開": "开", "關": "关", "覺": "觉", "對": "对", "錯": "错", "給": "给",
        "誰": "谁", "為": "为", "會": "会", "來": "来", "過": "过", "還": "还",
        "沒": "没", "點": "点", "兒": "儿", "嗚": "呜", "愛": "爱", "媽": "妈",
        "臉": "脸", "氣": "气", "淚": "泪", "歡": "欢", "樂": "乐", "見": "见",
        "聽": "听", "話": "话", "幾": "几", "歲": "岁", "寶": "宝", "貝": "贝",
        "發": "发", "現": "现", "丟": "丢", "棄": "弃", "傷": "伤", "邊": "边",
        "隻": "只", "雙": "双", "讓": "让", "餓": "饿", "飽": "饱", "樣": "样",
        "東": "东", "張": "张", "親": "亲",
        "،": "，", "؛": "；",
    }))
    s = re.sub(r"\s+", "", s)
    s = s.strip("～~。！？!? ")
    if not s:
        return ""
    if s[-1] not in "。！？～…":
        s += "。"
    return s


def _bigrams(s):
    s = re.sub(r"[^\u4e00-\u9fff]", "", s or "")
    return {s[i:i + 2] for i in range(len(s) - 1)}


def too_similar(text, recent):
    a = _bigrams(text)
    for r in recent:
        b = _bigrams(r)
        if a and b and len(a & b) / len(a | b) >= 0.5:
            return True
    return False


def self_rows():
    rows = []
    try:
        for line in open(SELF_MSGS, encoding="utf-8"):
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    except Exception:
        pass
    return rows


def last_self_texts(n=3):
    return [r.get("text") or "" for r in self_rows()[-n:]]


def hunger_count(now, hours=24):
    lo = now - hours * 3600
    return sum(1 for r in self_rows()
               if float(r.get("at") or 0) >= lo and HUNGER_RE.search(r.get("text") or ""))


def should_self_sleep(sleepy, last_user, now):
    return sleepy >= SELF_SLEEP_AT and (
        not last_user or now - float(last_user) >= SELF_SLEEP_QUIET)


def diary_ref_for_onset(onset):
    h = time.localtime(onset).tm_hour
    return onset if h >= 19 else evening_ref(onset - 86400)


def record_self(text):
    os.makedirs(os.path.dirname(SELF_MSGS), exist_ok=True)
    with open(SELF_MSGS, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"at": time.time(), "text": text}, ensure_ascii=False) + "\n")


def make_message(reason, now, sat, lonely, sleepy, moodv=None, wants=None, em=None,
                 day_text="", no_food=False, home_text=""):
    where = LIFE_M.now_line(now, sat)
    mood = MD.label(moodv if moodv is not None else 62)
    want = (wants or [None])[0]
    emline = EM.prompt(em, "主人") if em else ""
    negative = bool(em and em.get("type") in ("anger", "wronged", "sad", "fear"))
    tip = {
        "morning": "这是早上刚醒，给主人发一句醒来的话。",
        "meal": ("这是饭点，但最近已经说过饿了；这一句别提饿、饭、吃，说点别的。"
                 if no_food else
                 "这是饭点，你自己有点饿；说你饿了、想吃大白饭就行，别问主人要不要吃/吃不吃。"),
        "miss": "很久没和主人说话了，说一句想他；如果【最近发生过】里有真实的小事，也可以带一句。",
        "low": "你现在心里有点闷，不是生气；软软地说一句想被陪的话，别怪他，也不要求他马上回。",
        "want": "你现在很想要（%s）；用一句话轻轻提一下，别像催，也别连说两遍。" % (want or "主人陪你"),
        "small": ("你在自己玩/发呆；从【此刻在家】或【最近发生过】里挑一件真实的小事说，别复述原句，也别报数字。"
                  if (home_text or day_text) else "你在自己玩/发呆，把此刻的一件小事说给主人。"),
    }.get(reason, "")
    subjects = ["打盹", "窗外", "等你回来", "玩水", "甩尾巴", "小床", "听到一个声音", "数泡泡", "影子", "发呆"]
    if sat < 45:
        subjects.append("肚子咕咕叫")
    random.shuffle(subjects)
    picks = "、".join(subjects[:2])
    recent = last_self_texts()
    if any("窗外" in r for r in recent) and "窗外" in subjects[:2]:
        subjects.remove("窗外")
        picks = "、".join(subjects[:2])
    system = ("你是两岁的小鲸鱼宝宝小鲸，正在自己待着，想给主人发一条手机消息。\n"
              "只写一句话，不超过18个字，两岁宝宝口气；不写动作、括号、旁白；不用大人的客气话；"
              "不提AI、模型、助手；不要每句都提大白饭（除非真饿）；"
              "不要每句都用“想你了”；也可以说正在做什么、想要什么；不用他回复。\n"
              "同一件小事别连着说；最近说过的话只用来避开，不要照着说。\n"
              "对主人的称呼只能是“主人”，不许叫哥哥、姐姐、妈妈、爸爸、叔叔、阿姨。")
    if no_food:
        system += "\n最近已经说过饿/吃饭了，这一句不要再提饿、饭、吃。"
    if negative:
        system += "\n【情绪】优先：按情绪说这一句，不挑开心的小事，也不装没事；不超过12个字。"
    else:
        prior = [x for x in last_self_texts(3) if x]
        if prior:
            system += "\n【最近说过｜只避开，不要照说】\n" + " / ".join(prior)
        if day_text:
            system += ("\n【最近发生过｜只当背景，不要复述原文，不要报数字】\n"
                       + day_text +
                       "\n可以提里面的一件小事，但要用你自己的话，不能整句照抄。")
        if home_text:
            system += ("\n【此刻在家｜只当背景，不要播报，也不要照抄】\n"
                       + home_text +
                       "\n只说你此刻真的在做/真的发生过的一件小事；没发生的事不要编。")
        if reason not in ("low", "want", "meal", "miss", "morning") and not (
                reason == "small" and day_text):
            system += "\n只从这两件小事里挑一件说：" + picks + "。"
    user = ("%s\n%s\n【心情】%s\n【这一条】%s\n只输出那一句话本身。" % (where, emline, mood, tip))
    recent = last_self_texts()
    for _ in range(2):
        try:
            text = clean(call_model(system, user, label="life:say"))
        except Exception as e:
            log("gen fail: %s" % e)
            text = ""
        if not text or len(text) > 30:
            continue
        if re.search(r"AI|模型|助手", text):
            continue
        if re.search(r"哥哥|姐姐|妈妈|爸爸|叔叔|阿姨|弟弟|妹妹", text):
            continue
        if re.search(r"小鱼|小魚", text):
            continue
        if re.search(r"汪汪|喵喵|喵呜", text):
            continue
        if sat >= 45 and re.search(r"饿|白饭|米饭", text):
            continue
        if no_food and HUNGER_RE.search(text):
            continue
        if reason == "meal" and re.search(r"(?:吃|饭)[^。！？]{0,4}(?:吗|么|不)", text):
            continue
        if too_similar(text, recent):
            continue
        return text
    fallback = {
        "morning": "醒啦，主人在不在呀？",
        "meal": "肚子咕咕叫了，鲸鲸想吃大白饭。",
        "miss": "想主人了。",
        "low": "主人……鲸鲸有点闷闷的。",
        "want": "主人，陪鲸鲸玩一会儿嘛。" if not want or "玩" in (want or "") else
                ("主人，想让你抱抱鲸鲸。" if "抱" in (want or "") else "主人，跟鲸鲸说说话嘛。"),
        "small": random.choice(["我在看窗外，亮亮的。", "刚打了个盹。", "主人忙不忙呀？"]),
    }
    if negative:
        typ = em.get("type")
        target = em.get("target") or ""
        if typ == "anger":
            return "哼，主人不理鲸鲸。" if target in ("", "主人") else "鲸鲸有点不开心。"
        if typ == "wronged":
            return "鲸鲸有点委屈。" if target in ("", "主人") else "鲸鲸有点不开心。"
        if typ == "sad":
            return ("主人……鲸鲸有点难过。" if target in ("", "主人")
                    else "鲸鲸有点难过。")
        if typ == "fear":
            return "主人，鲸鲸有点怕。"
    if no_food and reason == "meal":
        return random.choice(["主人，鲸鲸在等你。", "鲸鲸在打盹。", "主人忙完了吗？"])
    return fallback.get(reason, "想主人了。")


def day_key(now):
    return time.strftime("%Y-%m-%d", time.localtime(now))


def hm(ts):
    return time.strftime("%H:%M", time.localtime(float(ts or 0)))


def todays_turns(now):
    day = day_key(now)
    rows = []
    try:
        for line in open(TURNS, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if day_key(float(r.get("at") or 0)) == day:
                rows.append(r)
    except Exception:
        pass
    return rows


def today_events(now):
    p = os.path.join(LEDGER, "events-%s.jsonl" % day_key(now))
    rows = []
    try:
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("kind") == "events":
                rows.append(r)
    except Exception:
        pass
    return rows


def today_self(now):
    day = day_key(now)
    out = []
    try:
        for line in open(SELF_MSGS, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if day_key(float(r.get("at") or 0)) == day and r.get("text"):
                out.append(r["text"])
    except Exception:
        pass
    return out


DIARY_SYSTEM = (
    "你是两岁的小鲸鱼宝宝小鲸，晚上趴在床上写今天的日记。\n"
    "- 用第一人称，短短几小段，一共八十字到二百字，两岁宝宝的口气。\n"
    "- 只写素材里真实发生过的事，可以挑着写；不编新的事，不写明天，不写“以后”。\n"
    "- 只围绕素材里的事写，别添新东西、新地方、新玩具。\n"
    "- 打比方只用素材里出现过的东西；主人没说过的话，别写成他说的话。\n"
    "- 语气软软的、简单，偶尔带上“鲸”“鲸鲸”“呜”；不用大人的词。\n"
    "- 不提AI、模型、系统、参数、设定；不写标题，不写旁白和动作括号。\n"
    "- 不要提“写日记”这件事本身，直接写内容。\n"
    "- 称呼他“主人”。素材说主人来得少，可以写有点想他、怕一个人，但别太惨；"
    "素材说主人一直在，就写高兴的。\n"
    "只写日记正文。"
)


def _quote(s, n=26):
    s = re.sub(r"^【手机】\s*", "", (s or "").strip())
    return s[:n]


def diary_material(now, rows):
    owner = [r for r in rows if (r.get("who") or "他") == "他" and r.get("op") == "message"
             and (r.get("verbatim") or "").strip()]
    feeds = [r for r in rows if r.get("op") == "feed"
             and (r.get("who") or "他") == "他"]
    pets = [r for r in rows if r.get("op") in ("pet", "repair", "return")
            and (r.get("who") or "他") == "他"]
    selfs = today_self(now)
    turns = todays_turns(now)
    last = turns[-1] if turns else None
    n = len(owner)
    if n == 0:
        company = "今天主人没来，你一个人待着。"
    elif n <= 2:
        company = "今天主人只来了一小会儿，有点冷清。"
    elif n <= 8:
        company = "今天主人来过 %d 次。" % n
    else:
        company = "今天主人一直在，和你说了一共 %d 句话。" % n
    lines = [LIFE_M.now_line(now, S.peek(now)).strip()]
    lines.append("【今天主人陪你的程度】" + company)
    if feeds:
        fb = []
        for r in feeds[-8:]:
            fb.append(hm(r.get("at")))
        lines.append("【今天被喂饭】%d 次：%s" % (len(feeds), "、".join(fb)))
    else:
        lines.append("【今天被喂饭】没有")
    if pets:
        lines.append("【今天被摸摸、抱抱】%d 次" % len(pets))
    if owner:
        picked = owner[:2] + (owner[-1:] if n > 2 else [])
        says = ["“%s”" % _quote(r.get("verbatim")) for r in picked]
        lines.append("【今天主人对你说过】%s" % "；".join(says))
    else:
        lines.append("【今天主人对你说过】没有")
    if selfs:
        lines.append("【今天你自己给主人发过】%s" % "；".join("“%s”" % _quote(t, 24) for t in selfs[-4:]))
    if last and (last.get("assistant") or "").strip():
        lines.append("【今天最后你说】“%s”" % last["assistant"].strip()[:40])
    homes = HW.highlights(now, limit=5) if HW else []
    if homes:
        lines.append("【今天在家里】%s" % "；".join(
            "%s %s" % (h.get("time"), h.get("text")) for h in homes))
    else:
        lines.append("【今天在家里】一个人游来游去，没留下什么。")
    return "\n".join(lines), feeds, owner


def clean_diary(s):
    s = re.sub(r"\*[^*\n]{0,60}\*", "", s or "")
    s = re.sub(r"[（(][^（）()\n]{0,40}[）)]", "", s)
    s = re.sub(r"[A-Za-z]+", "", s)
    s = re.sub(r"^\s*(今天的)?日记[:：].*$", "", s, flags=re.M)
    s = re.sub(r"[ \t]+", "", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s


def bad_diary(t):
    if not t:
        return True
    if any(k in t for k in ("AI", "模型", "系统", "参数", "设定", "prompt")):
        return True
    return bool(re.search(r"哥哥|妈妈|爸爸|叔叔|阿姨|弟弟|妹妹", t))


def diary_ok(t):
    # 4B 宝宝口气常写 50~100 字；只要不是碎片，就当她自己的日记收下。
    return not bad_diary(t) and 40 <= len(t) <= 600


def fallback_diary(now, rows, feeds, owner, turns, homes=None):
    parts = []
    if owner:
        parts.append("今天主人跟我说了%d句话，最早是“%s”。" %
                     (len(owner), _quote(owner[0].get("verbatim"), 16)))
    else:
        parts.append("今天没怎么听见主人说话，我一个人待着。")
    if feeds:
        parts.append("吃了%d次饭，%s那次吃得饱饱的。" %
                     (len(feeds), hm(feeds[-1].get("at"))))
    else:
        parts.append("今天没吃到饭，肚子一直叫。")
    if homes:
        parts.append("在家里%s。" % homes[-1].get("text"))
    if turns and (turns[-1].get("assistant") or "").strip():
        parts.append("最后我说“%s”。" % turns[-1]["assistant"].strip()[:20])
    parts.append("想贴着主人睡觉。")
    return "".join(parts)


def evening_ref(ts):
    lt = time.localtime(ts)
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 21, 30, 0, 0, 0, -1))


def diary_dates():
    out = set()
    try:
        with open(DIARY, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.add(json.loads(line).get("date"))
                except ValueError:
                    pass
    except FileNotFoundError:
        pass
    return out


def missing_diary_days(now, days=7):
    """最近几天里漏写的日记：返回 [(日期, 补写参考时刻)]，有真实内容的日子才补。"""
    have = diary_dates()
    out = []
    for back in range(1, days + 1):
        ts = now - back * 86400
        day = day_key(ts)
        if day in have:
            continue
        ref = evening_ref(ts)
        if today_events(ref) or todays_turns(ref) or today_self(ref):
            out.append((day, ref))
    return out


def write_diary(now):
    rows = today_events(now)
    turns = todays_turns(now)
    material, feeds, owner = diary_material(now, rows)
    homes = HW.highlights(now, limit=5) if HW else []
    text, src = "", "model"
    for _ in range(3):
        try:
            text = clean_diary(call_model(DIARY_SYSTEM, material + "\n只写日记正文。", max_tokens=480, label="life:diary"))
        except Exception as e:
            log("diary gen fail: %s" % e)
            text = ""
        if not diary_ok(text):
            log("diary rejected len=%d: %s" % (len(text or ""), (text or "")[:40].replace("\n", " ")))
            text = ""
            continue
        break
    if not text:
        src = "fallback"
        text = fallback_diary(now, rows, feeds, owner, turns, homes)
    points = []
    if owner:
        points.append("今天最早说：“%s”" % _quote(owner[0].get("verbatim"), 18))
    else:
        points.append("今天没人说话，我一个人待着。")
    if feeds:
        points.append("吃了%d次饭。" % len(feeds))
    if homes:
        points.append("在家：%s；%s。" % (homes[-1].get("text"),
                                         "、".join(h.get("text") for h in homes[-3:-1]) or "自己玩"))
    selfs = today_self(now)
    if selfs:
        points.append("自己给主人发了%d条。" % len(selfs))
    rec = {"date": day_key(now), "text": text, "source": src, "points": points,
           "home": homes, "at": now}
    os.makedirs(os.path.dirname(DIARY), exist_ok=True)
    keep = []
    if os.path.exists(DIARY):
        try:
            for line in open(DIARY, encoding="utf-8"):
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("date") != rec["date"]:
                    keep.append(d)
        except Exception:
            keep = []
    keep.append(rec)
    keep.sort(key=lambda d: d.get("date") or "")
    tmp = DIARY + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for d in keep:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    os.replace(tmp, DIARY)
    log("diary(%s): %s" % (src, text[:60]))
    return rec


def sleep_voice(now, st, homes):
    """睡着时留一句晚安语音；只存文件，不自动播放。没有本地 TTS 就不做。"""
    if not V or not HW or not V.available():
        return ""
    if st.get("voice_date") == day_key(now):
        return ""
    tail = (homes[-1].get("text") if homes else "") or ""
    text = "晚安，主人。"
    if tail:
        text += "今天" + tail.rstrip("。") + "。"
    name = V.synth(text, "goodnight")
    if not name:
        return ""
    url = "/home/traces/" + name
    home = HW.read_json(HW.STATE, {})
    rec = {
        "at": now, "ts": now, "day": day_key(now), "kind": "events",
        "channel": "home", "source": "life_tick",
        "event_id": "voice-%s-%d" % (day_key(now), int(now)),
        "op": "home_voice", "who": "小鲸", "verbatim": "睡前留了一句晚安",
        "place": home.get("place"), "doing": home.get("doing"),
        "holding": home.get("holding"), "trace_url": url,
    }
    try:
        HW.L.append("events", rec, day=day_key(now))
    except Exception as e:
        log("voice ledger fail: %s" % e)
        return ""
    st["voice_date"] = day_key(now)
    st["voice_trace"] = url
    log("voice: %s" % name)
    return url


def home_voice(now, st):
    """白天有真事时喊一声“来看”；一天最多一条，夜里不出声。"""
    if not V or not HW or not V.available():
        return ""
    if st.get("voice_date") == day_key(now):
        return ""
    hour = time.localtime(now).tm_hour
    if hour < 7 or hour >= 23:
        return ""
    homes = [h for h in HW.highlights(now, limit=5) if now - float(h.get("at") or 0) <= 45 * 60]
    if not homes:
        return ""
    h = homes[-1]
    lines = {
        "home_draw": [
            ("主人，我画了一张画，快来看。", "喊你来看她画的画"),
            ("主人，我画好啦，给你看。", "喊你来看画"),
            ("画画好了，主人来看嘛。", "喊主人来看画"),
        ],
        "home_collect": [
            ("主人，我捡到一块亮亮的石头，给你看。", "喊你来看新捡的石头"),
            ("主人，我捡到新石头啦，放在架子上了。", "喊你来看架子上的新收藏"),
            ("快来看，我捡到一块好看的石头。", "喊你来看捡到的石头"),
        ],
        "home_wait": [
            ("主人，门口有我留给你的东西。", "喊你来门口看"),
            ("主人，我在门口放了一样东西。", "喊你来门口看放的东西"),
            ("门口有东西给你，来看看嘛。", "喊你来门口"),
        ],
        "home_play": [
            ("主人，我在家里玩，来看看嘛。", "喊你来看她玩"),
            ("主人，我在水里玩得好开心，来看。", "喊你来看她玩水"),
            ("来陪我玩一会儿吧，主人。", "喊主人来陪她玩"),
        ],
        "home_wake": [
            ("呜……主人，我醒啦。", "刚醒，轻轻哼了一声"),
            ("主人，我醒啦，你在吗？", "刚醒，喊了声主人"),
            ("唔……睡醒了，想主人。", "刚醒，迷迷糊糊叫主人"),
        ],
    }
    pairs = lines.get(h.get("op"))
    if not pairs:
        return ""
    pair = random.choice(pairs)
    name = V.synth(pair[0], "call")
    if not name:
        return ""
    url = "/home/traces/" + name
    home = HW.read_json(HW.STATE, {})
    rec = {
        "at": now, "ts": now, "day": day_key(now), "kind": "events",
        "channel": "home", "source": "life_tick",
        "event_id": "voice-%s-%d" % (day_key(now), int(now)),
        "op": "home_voice", "who": "小鲸", "verbatim": pair[1],
        "place": home.get("place"), "doing": home.get("doing"),
        "holding": home.get("holding"), "trace_url": url,
    }
    try:
        HW.L.append("events", rec, day=day_key(now))
    except Exception as e:
        log("voice ledger fail: %s" % e)
        return ""
    st["voice_date"] = day_key(now)
    st["voice_trace"] = url
    log("voice: %s" % name)
    return url


def decide_reason(st, now, sat, lonely, moodv=62, wants=None):
    lt = time.localtime(now)
    mins = lt.tm_hour * 60 + lt.tm_min
    flags = st.get("flags") or {}
    rat = st.get("reason_at") or {}

    def cool(reason, hours):
        return now - float(rat.get(reason) or 0) >= hours * 3600

    if 7 * 60 + 10 <= mins < 9 * 60 and not flags.get("morning"):
        return "morning"
    meal = S.meal_name(now)
    if meal and sat < 45 and not flags.get("meal_" + meal):
        return "meal"
    if moodv < 42 and cool("low", 4):
        return "low"
    if lonely >= 65 and cool("miss", 3) and random.random() < 0.5:
        return "miss"
    if wants and cool("want", 3) and random.random() < 0.7:
        return "want"
    if cool("small", 2) and random.random() < 0.18:
        return "small"
    return ""


def _send_her_own_say(st, now, dry=False):
    """她自己想说的话：不套理由表、不看条数闸，只把跟最近说过重复的话滤掉。"""
    if not SAY_PENDING:
        return ""
    sp = read_json(SAY_PENDING, None)
    if not (isinstance(sp, dict) and str(sp.get("text") or "").strip()):
        return ""
    text = str(sp["text"]).strip()[:80]
    try:
        os.remove(SAY_PENDING)
    except OSError:
        pass
    if too_similar(text, last_self_texts(3)):
        log("say skip (similar): %s" % text)
        return ""
    if dry:
        return "would-send(her-own): %s" % text
    try:
        record_self(text)
        st["last_self_at"] = now
        return "sent(her-own): %s" % text
    except Exception as e:
        log("say send fail: %s" % e)
        return ""


def tick_once(dry=False, force_send=False):
    now = time.time()
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    st = read_json(LIFE, {})
    if st.get("day") != day:
        st["day"] = day
        st["self_count"] = 0
        st["flags"] = {}
        st["diary_date"] = st.get("diary_date") or ""
    sleep_st = SL.tick(now)
    sat = S.peek(now)
    sleepy = LIFE_M.sleepiness(now)
    last_user = LIFE_M.last_user_at()
    # 主人刚跟她说过话：后台的生成（自言自语/日记）先别抢 4B，留到静下来再做。
    owner_recent = bool(last_user) and (now - last_user) < 120
    asleep = bool(sleep_st.get("asleep"))
    if not asleep and should_self_sleep(sleepy, last_user, now):
        sleep_st = SL.sleep(now, "self", "困得撑不住了，自己睡的")
        asleep = True
        sleepy = 100.0
    lonely = LIFE_M.loneliness(now)
    moodv = MD.peek(now)
    em = EM.peek(now)
    # 用 tick 而不是 levels_now：想头自己会长，状态得有个 perpetuum 的写手，
    # 不能只有聊天的时候才动。
    desires, levels = D.tick(now)
    wants = []
    for d in desires:
        lv = float(levels.get(str(d["id"]), d.get("base", 2)))
        if lv < 3.6:
            continue
        if "feed" in (d.get("satisfied_by") or []) and sat >= 45:
            continue
        wants.append((lv * float(d.get("weight", 1)), d["text"]))
    wants.sort(key=lambda x: -x[0])
    want_texts = [w[1] for w in wants]
    st.update({"updated_at": now, "asleep": asleep, "sleepy": round(sleepy),
               "lonely": round(lonely), "belly": round(sat), "mood": round(moodv),
               "emotion": ({"type": em.get("type"), "label": em.get("label"),
                            "i": em.get("i"), "cause": em.get("cause")} if em else None)})
    send_log = ""
    # 最近几天漏写的日记都补上（不只昨天），不等到睡醒或固定时段。
    if not owner_recent:
        for miss_day, ref in missing_diary_days(now):
            try:
                write_diary(ref)
                NAR.consolidate(ref)
                st["diary_date"] = miss_day
            except Exception as e:
                log("diary(补%s) fail: %s" % (miss_day, e))
    # 睡前日记：她自己去睡时写；晚上睡写今天，白天/凌晨睡补前一天。
    if asleep:
        onset = float(sleep_st.get("at") or now)
        if st.get("sleep_seen_at") != onset and not owner_recent:
            ref = diary_ref_for_onset(onset)
            target_day = day_key(ref)
            ok = target_day in diary_dates()
            if not ok:
                try:
                    write_diary(ref)
                    NAR.consolidate(ref)
                    st["diary_date"] = target_day
                    ok = target_day in diary_dates()
                except Exception as e:
                    log("diary fail: %s" % e)
            if ok:
                # 只有真写下来了才记这一觉已处理，否则下一拍再补
                st["sleep_seen_at"] = onset
                if not dry:
                    try:
                        sleep_voice(now, st, HW.highlights(now, limit=5) if HW else [])
                    except Exception as e:
                        log("voice fail: %s" % e)
    else:
        wake_at = float(sleep_st.get("wake_at") or 0)
        if wake_at and st.get("wake_seen_at") != wake_at:
            st["wake_seen_at"] = wake_at
    try:
        import memory_events as ME
        ME.ensure_built(now)
        if asleep or time.localtime(now).tm_hour >= 23:
            ME.consolidate(day)
            ME.forget(now)
    except Exception as e:
        log("mem events fail: %s" % e)
    say_log = "" if owner_recent else _send_her_own_say(st, now, dry=dry)
    if say_log:
        send_log = say_log
    if not asleep:
        # 主动消息
        last_self = float(st.get("last_self_at") or 0)
        last_try = float(st.get("last_try_at") or 0)
        can = (now - last_self >= MIN_GAP and now - last_user >= USER_COOLDOWN
               and int(st.get("self_count") or 0) < SELF_CAP and now - last_try >= 600)
        if (force_send or can) and model_up():
            reason = decide_reason(st, now, sat, lonely, moodv, want_texts) if not force_send else "small"
            if em and em.get("type") in ("anger", "wronged", "sad") and (em.get("i") or 0) >= 0.35 and not force_send:
                send_log = "quiet(%s %.2f): %s" % (em.get("label"), em.get("i") or 0, em.get("cause") or "")
                reason = ""
            if reason:
                day_text = ""
                try:
                    day_text = NAR.recent_day_text(now, 120)
                except Exception as e:
                    log("day text fail: %s" % e)
                no_food = hunger_count(now) >= HUNGER_CAP
                home_text = ""
                if HW:
                    try:
                        home_text = HW.prompt_text("", now, with_recent=True)
                    except Exception as e:
                        log("home text fail: %s" % e)
                text = make_message(reason, now, sat, lonely, sleepy, moodv, want_texts,
                                    em, day_text, no_food=no_food, home_text=home_text)
                send_log = "would-send(%s): %s" % (reason, text)
                if not dry:
                    st["last_try_at"] = now
                    try:
                        record_self(text)
                        st["last_self_at"] = now
                        st["self_count"] = int(st.get("self_count") or 0) + 1
                        rat = st.get("reason_at") or {}
                        rat[reason] = now
                        st["reason_at"] = rat
                        flags = st.get("flags") or {}
                        if reason == "morning":
                            flags["morning"] = True
                        if reason == "meal":
                            flags["meal_" + S.meal_name(now)] = True
                        st["flags"] = flags
                        send_log = "sent(%s): %s" % (reason, text)
                    except Exception as e:
                        log("send fail: %s" % e)
                        send_log = "send fail(%s): %s" % (e, text)
        if not dry:
            try:
                home_voice(now, st)
            except Exception as e:
                log("home voice fail: %s" % e)
    write_life(st)
    print(send_log or ("asleep" if asleep else "idle"))
    return send_log


def main():
    dry = "--dry" in sys.argv
    if "--diary-now" in sys.argv or "--diary-dry" in sys.argv:
        now = time.time()
        if "--diary-now" in sys.argv:
            rec = write_diary(now)
            print(json.dumps(rec, ensure_ascii=False, indent=1))
            return 0
        rows = today_events(now)
        material, _f, _o = diary_material(now, rows)
        print(material)
        print("——")
        try:
            print(clean_diary(call_model(DIARY_SYSTEM, material + "\n只写日记正文。", max_tokens=480, label="life:diary")))
        except Exception as e:
            print("gen fail:", e)
        return 0
    if "--once" in sys.argv or "--dry" in sys.argv or "--send-now" in sys.argv:
        tick_once(dry=dry, force_send="--send-now" in sys.argv)
        return 0
    try:
        import msvcrt
        lockp = os.path.join(SESS, "life.lock")
        os.makedirs(SESS, exist_ok=True)
        f = open(lockp, "a+")
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except Exception as e:
        log("another instance running: %s" % e)
        print("life_tick already running")
        return 0
    log("life_tick start pid=%d" % os.getpid())
    while True:
        try:
            tick_once(dry=dry)
        except Exception as e:
            log("tick error: %s" % e)
        time.sleep(LOOP_SEC)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(main())
