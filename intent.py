# -*- coding: utf-8 -*-
"""她的决定：世界只给事实，吃不吃、理不理、自己做什么由她自己想。

两个入口：
- react(action, text, ctx, st, now)   主人做了一件事之后，她怎么回应
- consider(ctx, st, now)              手头的事快做完了，她接下来想做什么
- wake(ctx, st, now)                  她睡醒的那一刻：说不说话、做什么都她自己定

模型没回、回得不成样子时返回 None；world 用原来的句子池兜底，家里不会停摆。
这里不写任何状态文件，决定由调用方（chat_server）写进 home/inbox。
"""
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "vendor")
if TOOLS not in sys.path:
    sys.path.append(TOOLS)

import brain  # noqa: E402  只借它的 call_model
import home_world as HW  # noqa: E402  活动词表、账本读取、状态工具

# 互动用的系统提示：和聊天共用同一份人格（锚定 + 后来长出来的 + 家规 + 家里记忆），
# 只在最后加「互动这一路怎么说话」——括号是动作，括号外是话。别再把互动做成另一个人。
def _persona_system(now=None):
    now = time.time() if now is None else now
    parts = [brain.ANCHOR]
    try:
        grow = brain.G.prompt_text()
    except Exception:
        grow = ""
    if grow:
        parts.append("【后来长出来的｜你后来才慢慢变成这样，只当背景，不要背出来】\n" + grow)
    try:
        rules = brain.R.render()
    except Exception:
        rules = ""
    if rules:
        parts.append(rules)
    try:
        home = HW.prompt_text("", now)
    except Exception:
        home = ""
    if home:
        parts.append(home)
    parts.append(
        "【说话｜就按你现在这样】\n"
        "- 你就是在聊天里说话的那个你：同样的口气、同样的称呼和脾气。\n"
        "- 这是家里互动这一路：聊天里不写括号，这里例外、要用——line 里（）内写动作或神态，括号外才是说出口的话；两边合计 20 字内。\n"
        "- 只用中文，不夹英文；不写大人的客气话。\n"
        "- 主人是你最亲的人：可以不理、可以躲、可以有小脾气，但不用冷冰冰的口气赶他走。\n"
        "- 不解释设定，不提「AI、模型、助手」。"
    )
    return "\n\n".join(parts)

ACTION_TEXT = {
    "sit": "主人到缸边坐下了",
    "feed": "主人递来一小块小饼干",
    "bath": "主人给浴盆放好了洗澡水",
    "light": "主人拨了灯的开关",
    "toy": "主人动了动缸里的小黄鸭",
    "look": "主人凑到缸边看你",
    "poke": "主人隔着玻璃轻轻戳了戳你",
    "pet": "主人伸手摸了摸你",
    "bubble": "主人在缸沿吹起了一串泡泡",
    "peekaboo": "主人想跟你玩躲猫猫",
    "sing": "主人轻轻哼起了歌",
    "tickle": "主人伸手挠你痒痒",
}

CHOICES = {
    "sit": {
        "come": "游到窗边玻璃前看主人",
        "peek": "从篮子里探出头看",
        "hide": "被烦到了，躲进篮子里",
        "ignore": "继续做自己手里的事，没过去",
    },
    "feed": {
        "accept": "吃一点小饼干",
        "refuse": "摇摇头不吃",
        "ignore": "先不理会，继续刚才的事",
    },
    "bath": {
        "accept": "开心地游进浴盆玩水",
        "refuse": "摇摇头，不想洗",
        "ignore": "先不理，继续刚才的事",
    },
    "light": {
        "calm": "灯变了你只是眨眨眼，待着不动",
        "hide": "吓一跳，缩进篮子",
    },
    "toy": {
        "play": "游过去看看玩具",
        "ignore": "不理会，继续做自己的事",
        "hide": "被烦到了，躲进篮子",
    },
    "look": {
        "come": "游到玻璃前看主人",
        "ignore": "继续做自己的事，没过去",
    },
    "poke": {
        "look": "扭头朝主人手指的方向看",
        "ignore": "继续做自己的事",
        "hide": "被逗得缩进篮子",
    },
    "pet": {
        "nuzzle": "凑近玻璃让主人摸",
        "dodge": "往旁边游开一点",
        "happy": "眯起眼睛，尾巴尖轻轻摆",
    },
    "bubble": {
        "join": "游上去，跟着一起吹泡泡",
        "watch": "停在水里看泡泡往上飘",
        "ignore": "继续做自己的事，没过去",
    },
    "peekaboo": {
        "hide": "赶紧钻进篮子藏起来",
        "peek": "从篮子边探出半个脑袋",
        "ignore": "不想玩，继续做自己的事",
    },
    "sing": {
        "join": "跟着晃尾巴哼起来",
        "listen": "游近一点听主人哼",
        "ignore": "不理会，继续自己的事",
    },
    "tickle": {
        "laugh": "忍不住笑，尾巴乱摆",
        "dodge": "扭着往旁边游开",
    },
}

def _float(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _day_part(hour):
    if hour < 5:
        return "深夜"
    if hour < 9:
        return "早上"
    if hour < 12:
        return "上午"
    if hour < 14:
        return "中午"
    if hour < 18:
        return "下午"
    if hour < 22:
        return "晚上"
    return "夜里"


def _want_word(lv):
    if lv < 1.5:
        return "这会儿没特别想"
    if lv < 2.5:
        return "有点想"
    if lv < 3.5:
        return "挺想"
    if lv < 4.3:
        return "很想"
    return "特别想"


PLAY_WORD = {
    "bubble": "吹泡泡",
    "peekaboo": "玩躲猫猫",
    "sing": "哼歌",
    "tickle": "挠痒痒",
}

PLAY_ASK = {
    "bubble": "你们在缸沿一起玩泡泡。可以吹、看、追、笑，也可以躲回篮子探头看。",
    "peekaboo": "你们在玩躲猫猫，藏的地方就在篮子附近。可以藏、探头、笑出声、游开。",
    "sing": "你们在一起哼歌。可以哼、晃尾巴、停下来听主人唱，也可以自己编一两句小词。",
    "tickle": "主人在咯吱你。可以笑、游开、躲进篮子、探头看。",
}


def _wants_text(belly):
    try:
        ds = HW.read_json(os.path.join(HW.PING, "desire-state.json"), {})
        levels = ds.get("levels") or {}
        conf = HW.read_json(os.path.join(HW.ROOT, "persona", "desires.json"), {"desires": []})
    except Exception:
        return "（还不知道）"
    rows = []
    for d in conf.get("desires") or []:
        lv = _float(levels.get(str(d.get("id"))), _float(d.get("base"), 2))
        if "feed" in (d.get("satisfied_by") or []) and belly >= 45:
            continue
        rows.append((lv * _float(d.get("weight"), 1), lv, d.get("text") or ""))
    if not rows:
        return "（这会儿没什么特别想的）"
    rows.sort(key=lambda r: -r[0])
    return "；".join("%s%s" % (_want_word(lv), text) for _s, lv, text in rows[:2])


def _recent_human(now, minutes=30):
    ops = ("home_act", "home_feed", "home_bath", "home_note",
           "home_decline", "home_avoid", "home_quiet")
    lo = now - minutes * 60
    rows = []
    try:
        for i in range(2):
            day = time.strftime("%Y-%m-%d", time.localtime(now - i * 86400))
            for e in HW.L.read("events", day):
                at = _float(e.get("at"), 0)
                if at < lo or at > now + 60:
                    continue
                if e.get("channel") != "home" or e.get("who") != "他":
                    continue
                if e.get("op") not in ops:
                    continue
                # 带她自己回话的，下面按“一来一回”给，不重复列
                if e.get("her_line"):
                    continue
                rows.append((at, str(e.get("verbatim") or e.get("verb") or "")[:36]))
    except Exception:
        return []
    rows.sort(key=lambda r: -r[0])
    out = []
    for at, text in rows[:4]:
        m = max(0, int((now - at) / 60))
        out.append("%d 分钟前：%s" % (m, text))
    return out


def _recent_her(now, limit=3):
    rows = []
    try:
        for i in range(2):
            day = time.strftime("%Y-%m-%d", time.localtime(now - i * 86400))
            for e in HW.L.read("events", day):
                at = _float(e.get("at"), 0)
                if at > now + 60 or at < now - 3600:
                    continue
                if e.get("channel") != "home" or e.get("who") != "小鲸":
                    continue
                if e.get("op") in ("home_sleep", "home_wake"):
                    continue
                rows.append((at, str(e.get("verbatim") or "")[:32]))
    except Exception:
        return []
    rows.sort(key=lambda r: -r[0])
    return ["%d 分钟前：%s" % (max(0, int((now - at) / 60)), t) for at, t in rows[:limit]]


def _recent_says(now, limit=3):
    """她最近自己说过的话（家里 say），给 consider/wake 避开重复用。"""
    rows = []
    try:
        for i in range(2):
            day = time.strftime("%Y-%m-%d", time.localtime(now - i * 86400))
            for e in HW.L.read("events", day):
                at = _float(e.get("at"), 0)
                if at > now + 60 or at < now - 6 * 3600:
                    continue
                if e.get("channel") != "home" or e.get("op") != "home_voice":
                    continue
                if e.get("her") != "say":
                    continue
                t = str(e.get("verbatim") or "").strip("“”\"")[:30]
                if t:
                    rows.append((at, t))
    except Exception:
        return []
    rows.sort(key=lambda r: -r[0])
    return [t for at, t in rows[:limit]]


TURNS = os.path.join(HW.ROOT, "memory", "turns.jsonl")


def _chat_rows(now, minutes=30, limit=3):
    lo = now - minutes * 60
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
                at = _float(r.get("at"), 0)
                if at < lo or at > now + 60:
                    continue
                if r.get("who") and r.get("who") != "主人":
                    continue
                u = str(r.get("user") or "").strip()
                if not u:
                    continue
                rows.append((at, u[:40], str(r.get("assistant") or "").strip()[:40]))
    except Exception:
        return []
    rows.sort(key=lambda r: r[0])
    return rows[-limit:]


def _recent_chat(now, minutes=30, limit=3):
    """刚在聊天里说过的话：主人说什么、她怎么回，互动决定也要算进去。"""
    out = []
    for at, u, a in _chat_rows(now, minutes, limit):
        s = "%d 分钟前主人说「%s」" % (max(0, int((now - at) / 60)), u)
        if a:
            s += "，你回「%s」" % a
        out.append(s)
    return out


def _last_chat(now, minutes=10):
    rows = _chat_rows(now, minutes, 1)
    if not rows:
        return None
    at, u, a = rows[-1]
    return max(0, int((now - at) / 60)), u, a


def _state_block(ctx, st, now):
    hour = time.localtime(now).tm_hour + time.localtime(now).tm_min / 60.0
    em = ctx.get("emotion") or {}
    emo = ""
    if em.get("label"):
        emo = "- 心里：%s" % em["label"]
        why = em.get("why") or em.get("cause")
        if why:
            emo += "（%s）" % str(why)[:30]
    sleepy = _float(ctx.get("sleepy"))
    sleep_word = "很困" if sleepy >= 70 else ("有点困" if sleepy >= 45 else "不太困")
    lt = time.localtime(now)
    datew = "%d月%d日 周%s" % (lt.tm_mon, lt.tm_mday, "一二三四五六日"[lt.tm_wday])
    lines = [
        "- 现在：%s %s %s" % (datew, time.strftime("%H:%M", lt), _day_part(hour)),
        "- 你在%s，正在%s%s" % (
            st.get("place") or "水里", st.get("doing") or "待着",
            ("，手里拿着" + str(st.get("holding"))) if st.get("holding") else ""),
    ]
    try:
        fl = HW.fact_lines(now)
    except Exception:
        fl = []
    if fl:
        lines.append("- 已经发生在你身上的事实（不是谁说的话，也不是你自己选的；别否认、别反着说）：")
        lines.extend("  " + x for x in fl)
    lp = st.get("last_play") or {}
    played = PLAY_WORD.get(lp.get("kind"))
    if played and 0 <= now - _float(lp.get("at"), 0) <= 1800:
        lines.append("- 刚才在跟主人%s" % played)
    lines += [
        "- 肚子：%s（%d）；%s；一个人待着 %d" % (
            "饱饱的" if ctx.get("belly", 50) >= 85 else ("有点饿" if ctx.get("belly", 50) < 40 else "不饿"),
            int(round(_float(ctx.get("belly"), 55))), sleep_word, int(round(_float(ctx.get("lonely"))))),
        emo,
        "- 想要：%s" % _wants_text(_float(ctx.get("belly"), 55)),
        "- 主人在不在缸边：%s" % ("在" if ctx.get("master_here") else "不在"),
        "- 灯：%s" % ("亮着" if st.get("lamp", True) else "关着"),
    ]
    recent = _recent_human(now)
    if recent:
        lines.append("- 最近半小时主人来过家里：")
        lines.extend("  " + r for r in recent)
    try:
        ex = HW.play_exchanges(now, minutes=20, limit=1)
    except Exception:
        ex = []
    if ex:
        lines.append("- 刚才在缸边你们一来一回，你是这样回的：")
        for x in ex:
            lines.append("  %d 分钟前 主人：%s → 你：%s" % (
                x["mins"], x["master"], x["her"]))
    chat = _recent_chat(now)
    if chat:
        lines.append("- 刚才主人在这边跟你说话：")
        lines.extend("  " + c for c in chat)
    return "\n".join(x for x in lines if x)


_LAT_OFF = False


def _lat(label, t0, ok):
    if _LAT_OFF:
        return
    try:
        with open(os.path.join(HW.ROOT, "ping", "chat-latency.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": t0, "kind": label, "ms": int((time.time() - t0) * 1000),
                                "ok": ok}, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _call(user_text, max_tokens=90, attempts=1, timeout=15, label="", priority=2,
          temperature=0.85):
    t0 = time.time()
    try:
        out = brain.call_model(
            [{"role": "system", "content": _persona_system()},
             {"role": "user", "content": user_text}],
            max_tokens=max_tokens, temperature=temperature,
            timeout=timeout, attempts=attempts, priority=priority)
        _lat("intent:" + (label or "?"), t0, True)
        return out
    except Exception:
        _lat("intent:" + (label or "?"), t0, False)
        return ""


def _parse(raw, allowed, fallback_do=None):
    if not raw:
        return None
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    obj = None
    try:
        obj = json.loads(m.group(0))
    except Exception:
        obj = None
    if isinstance(obj, dict):
        # 小模型偶尔在键后面带空格（"do "）或把 line 写成“线”，先收干净
        obj = {str(k).strip(): v for k, v in obj.items()}
        do = str(obj.get("do") or "").strip().strip('"“”')
        line = obj.get("line")
        if line is None:
            line = obj.get("线")
    else:
        # 坏 JSON（全角冒号、点号、引号错位、line 写成“线”）时按字段硬抠
        md = re.search(r'"do\s*"?\s*[:：.]\s*"?([A-Za-z_]+)"?', raw)
        ml = re.search(r'"(?:line|线)\s*"?\s*[:：.]\s*"?([^"]*)"?', raw)
        do = md.group(1).strip() if md else ""
        line = ml.group(1) if ml else ""
    safe = sanitize_line(line)
    if do not in allowed:
        if fallback_do and safe:
            do = fallback_do
        else:
            return None
    return {"do": do, "line": safe}


_PUNCT = str.maketrans({"،": "，", "؛": "；", "؟": "？",
                        ",": "，", ";": "；", "?": "？", "!": "！"})


def sanitize_line(line):
    """她的一句话：（）里是动作/神态，括号外才是说出口的话。

    老格式“你……”按动作处理，收进括号并转成第一人称；动作或话里夹“他/她”、
    英文、太长，就不要了。
    """
    s = str(line or "").strip().strip('"“”\'‘’').translate(_PUNCT).translate(HW.TRAD2SIMP)
    s = re.sub(r"\s+", " ", s).strip()
    if not s or len(s) > 48:
        return ""
    if "他" in s or "她" in s:
        return ""
    if re.search(r"[A-Za-z\u00c0-\u024f\u0370-\u03ff\u0400-\u04ff\u0600-\u06ff"
                 r"\u0e00-\u0e7f\u1100-\u11ff\u3040-\u30ff\u3130-\u318f"
                 r"\u31f0-\u31ff\uac00-\ud7af\uff66-\uff9f]", s):
        return ""
    m = re.match(r"^[（(]([^（）()]*)[）)]\s*(.*)$", s)
    if m:
        act = m.group(1).strip().rstrip("。")
        say = m.group(2).strip()
        if not act:
            return ""
        act = act.replace("你", "我")
        out = "（%s）" % act
        if say:
            out += say
        return out if len(out) <= 48 else ""
    if s.startswith("你"):
        out = "（%s）" % s[1:].replace("你", "我").rstrip("。")
        return out if len(out) <= 48 else ""
    if s.startswith("“") or s.startswith('"'):
        return s
    # 只有话没有动作：用引号标成直接说话，免得和叙述混在一起
    out = "“%s”" % s.rstrip("。")
    return out if len(out) <= 48 else ""


def react(action, text, ctx, st, now):
    """主人做了一件事以后她怎么回。返回 {"do":..., "line":...} 或 None。"""
    if action not in ACTION_TEXT or ctx.get("asleep"):
        return None
    choices = dict(CHOICES.get(action) or {})
    if not choices:
        return None
    what = ACTION_TEXT[action]
    if action == "light":
        what = "主人把灯%s" % ("关了" if st.get("lamp", True) else "打开了")
    if action == "feed" and text:
        what += "（%s）" % str(text)[:20]
    if action == "peekaboo" and text:
        what += "（%s）" % str(text)[:20]
    opt = "\n".join("- %s：%s" % (k, v) for k, v in choices.items())
    last = _last_chat(now)
    hers = _recent_her(now)
    chat_block = ""
    soft = ""
    if last:
        _mins, u, a = last
        chat_block = "【刚才你们在聊天里】\n主人说「%s」%s\n\n" % (
            u, ("，你回「%s」" % a) if a else "")
        soft = "接着刚才聊天里的话，按你此刻真实的感觉回应他。\n"
    if hers:
        chat_block += "【你自己刚才在家｜口气就是这样】\n" + "\n".join("- " + x for x in hers) + "\n\n"
    prompt = (
        "【此刻真实的你】\n%s\n\n"
        "【主人刚做的事】\n%s。\n\n"
        "%s"
        "【你可以怎么回】\n%s\n\n"
        "选一个最像你现在会做的，不要总选最乖的那个；饱了可以不吃，被烦了可以躲、不想洗就说不想。\n"
        "do 要和 line 的态度一致：line 里在拒绝，就别选 accept。\n"
        "%s"
        "只回一行 JSON，不要别的字：{\"do\":\"选项\",\"line\":\"…\"}，do 从上面选项里选、不能空。\n"
        "line 里（）内写动作或神态，括号外才是说出口的话，比如（摇摇头）不要；两边合计 20 字内，没有就留空。\n"
        "例：{\"do\":\"%s\",\"line\":\"（歪头）嗯？\"}"
    ) % (_state_block(ctx, st, now), what, chat_block, opt, soft,
         next(iter(choices)))
    allowed = tuple(choices.keys())

    def _too_full(g):
        try:
            belly = float(ctx.get("belly", 50) or 50)
        except (TypeError, ValueError):
            belly = 50
        return belly >= 85 and bool(re.search(
            r"饿|想吃|要吃|要大白饭|再来一碗|大白饭|给[^，。！？]{0,3}饭",
            (g or {}).get("line") or ""))

    extra_full = ""
    for _ in range(2):
        # 缸边互动走用户优先档、单次最多等 8 秒；模型没回/超时立刻交给家里池子兜底，不连续重试两次
        raw = _call(prompt + extra_full, max_tokens=90, attempts=1, timeout=8, label='react',
                    priority=1, temperature=0.6)
        if not raw:
            break
        got = _parse(raw, allowed, fallback_do=allowed[0])
        if got:
            if _too_full(got):
                if not extra_full:
                    extra_full = ("\n\n【注意】你现在肚子很饱（刚吃饱），不要提饿、想吃、要饭、"
                                  "大白饭；换个说法回应。")
                    continue
                got["line"] = "（摸摸肚子）吃饱啦～"
            return got
    return None


def _clean_say(text):
    """她想跟主人说的话：去掉修饰记号，收短；不用引号包，发出去就是一句话。"""
    s = re.sub(r"[*_#`\[\]【】<>]", "", str(text or ""))
    s = re.sub(r"(?i)white", "白", s)
    s = re.sub(r"[A-Za-z]+", "", s)
    s = re.sub(r"\s+", " ", s).strip().strip("“”\"").rstrip("。")
    s = s.replace("大饭", "大白饭")
    return s[:60] if s else ""


def _parse3(raw, allowed):
    """同 _parse，多认一个 say（想跟主人说的话）；say 缺省就是没有。"""
    got = _parse(raw, allowed)
    if got is None:
        return None
    say = ""
    if raw:
        m = re.search(r"\{.*\}", raw, re.S)
        if m:
            try:
                obj = json.loads(m.group(0))
            except Exception:
                obj = None
            if isinstance(obj, dict):
                say = _clean_say(obj.get("say"))
    got["say"] = say
    return got


def consider(ctx, st, now):
    """手头的事快结束时，她自己决定接下来做什么。返回 {"do":..., "line":..., "say":...} 或 None。"""
    if ctx.get("asleep"):
        return None
    lines = []
    for a in HW.ACTIVITIES:
        lines.append("- %s：%s（%s）" % (a["key"], a.get("verb") or a.get("doing"), a.get("doing")))
    lines.append("- stay：不换，就待在现在的地方")
    lines.append("- want_master：想主人了，游到玻璃前找主人；想要什么就直接要（吃什么、玩什么、想要什么）")
    lines.append("- show：叼着架子上最喜欢的宝贝，游到玻璃前举给主人看")
    lines.append("- invite：自己起个头邀主人一起玩（拍拍水、吹泡泡、把球推到玻璃前都行）")
    her = _recent_her(now)
    her_block = ("\n【你刚才在做】\n" + "\n".join(her)) if her else ""
    says = _recent_says(now)
    if says:
        her_block += "\n【你最近自己说过的话｜别重复】\n" + "\n".join("- " + x for x in says)
    prompt = (
        "【此刻真实的你】\n%s%s\n\n"
        "【你现在能做的事】\n%s\n\n"
        "按你此刻最真实的想法选一个。不要每次都挑最热闹的，"
        "重复的事也可以做，但别像排班；累了、饱了、难受了都可以简单待着。"
        "想跟主人一起玩、想给他看什么，也可以自己起头。\n"
        "只回一行 JSON，不要别的字：{\"do\":\"选项\",\"line\":\"…\",\"say\":\"…\"}，do 从上面选项里选、不能空。\n"
        "line 里（）内写动作或神态，括号外才是说出口的话，比如（趴到篮子里）；两边合计 20 字内，没有就留空。\n"
        "say 是想主动跟主人说的话，他会收到；想说才写，不想说就空着——"
        "多数时候做自己的事就好，不用每次都说话；最近说过的话别再说一遍。\n"
        "例：{\"do\":\"%s\",\"line\":\"（打个小哈欠）\",\"say\":\"\"}"
    ) % (_state_block(ctx, st, now), her_block, "\n".join(lines),
         HW.ACTIVITIES[0]["key"] if HW.ACTIVITIES else "stay")
    allowed = tuple(a["key"] for a in HW.ACTIVITIES) + ("stay", "want_master", "show", "invite")
    for _ in range(3):
        got = _parse3(_call(prompt, max_tokens=110, attempts=1, timeout=30, label='consider'), allowed)
        if got:
            return got
    return None


_WAKE_CHOICES = ("stay", "want_master", "show", "invite", "sleep")


def wake(ctx, st, now):
    """她睡醒的那一刻：想先说点什么、想做什么，都由她自己定。

    返回 {"do":..., "line":..., "say":...} 或 None；do 可以是 sleep（还困，接着睡）。
    """
    if ctx.get("asleep"):
        return None
    lines = []
    for a in HW.ACTIVITIES:
        lines.append("- %s：%s（%s）" % (a["key"], a.get("verb") or a.get("doing"), a.get("doing")))
    lines.append("- stay：先不急着动，醒一会儿发发呆")
    lines.append("- want_master：想主人了，去找主人；想要什么就直接要")
    lines.append("- show：叼着最喜欢的宝贝给主人看")
    lines.append("- invite：邀主人一起玩")
    lines.append("- sleep：还困，缩回被窝再睡一会儿")
    says = _recent_says(now)
    say_block = ("\n【你最近自己说过的话｜别重复】\n" + "\n".join("- " + x for x in says)
                 if says else "")
    prompt = (
        "【此刻真实的你】\n%s%s\n\n"
        "【你刚睡醒】\n刚从被窝里醒过来，脑子还有点迷糊。\n\n"
        "【你现在能做的事】\n%s\n\n"
        "刚醒，想先做点什么，由你自己定：接着做、发会儿呆、再睡个回笼觉都行。\n"
        "只回一行 JSON，不要别的字：{\"do\":\"选项\",\"line\":\"…\",\"say\":\"…\"}，do 从上面选项里选、不能空。\n"
        "line 里（）内写动作或神态，括号外才是说出口的话；两边合计 20 字内，没有就留空。\n"
        "say 是想主动跟主人说的话，他会收到；想说才写，不想说就空着——"
        "不是每次醒来都要说话，迷迷糊糊接着睡也很正常；最近说过的话别再说一遍。\n"
        "例：{\"do\":\"stay\",\"line\":\"（揉揉眼睛）\",\"say\":\"\"}"
    ) % (_state_block(ctx, st, now), say_block, "\n".join(lines))
    allowed = tuple(a["key"] for a in HW.ACTIVITIES) + _WAKE_CHOICES
    for _ in range(3):
        got = _parse3(_call(prompt, max_tokens=110, attempts=1, timeout=30, label='wake'), allowed)
        if got:
            return got
    return None


def draw_words(prev=None, mood=None, colors=None):
    """刚画完一张画：让模型给一句旁白（act）和一句跟主人说的话（say）。失败返回 {}。"""
    prev = prev or []
    colors = [c for c in (colors or []) if c]
    lines = ["【你刚才】你在缸边用蜡笔画完一张画：涂了颜色，又画了线和圈圈。"]
    if colors:
        lines.append("这张画里你用的颜色：%s。别说你没用过的颜色。" % "、".join(colors[:3]))
    if prev:
        lines.append("别和之前说过的重复：" + "；".join(str(x)[:24] for x in prev[:2]))
    lines.append("只写两句中文，不要写英文单词（蜡笔就写“蜡笔”），开头不要符号，写简体字：")
    lines.append("act：旁白一句，写你刚才是怎么画的（20字内，不要出现“主人”两个字），例：握着蜡笔涂了一张，歪歪扭扭的，放在缸边晾着")
    lines.append("say：跟主人说的一句（15字内，两岁宝宝口吻），例：画好啦！你看！")
    lines.append('只回一行 JSON：{"act":"…","say":"…"}')

    def _ok(x, maxlen, no_master):
        x = str(x or "").strip().strip("“”\"‘’").lstrip("/\\-–—・·~… ").strip()
        x = re.sub(r"(?i)(?:wax|crayon)\s*", "蜡笔", x)
        try:
            x = x.translate(brain.T2S)
        except Exception:
            pass
        if not x or len(x) > maxlen:
            return ""
        if re.search(r"[A-Za-z]", x):
            return ""
        if not re.search(r"[\u4e00-\u9fff]", x):
            return ""
        if no_master and "主人" in x:
            return ""
        return x

    for _ in range(2):
        raw = _call(chr(10).join(lines), max_tokens=70, attempts=1, timeout=15, label='draw')
        if not raw:
            continue
        act_raw, say_raw = "", ""
        m = re.search(r"\{.*\}", raw, re.S)
        obj = None
        if m:
            try:
                obj = json.loads(m.group(0))
            except Exception:
                obj = None
        if isinstance(obj, dict):
            act_raw, say_raw = obj.get("act"), obj.get("say")
        if not act_raw:
            ma = re.search(r'"?act"?\s*"?\s*[:：]\s*"?([^"\n}]*)', raw)
            act_raw = ma.group(1) if ma else ""
        if not say_raw:
            ms = re.search(r'"?say"?\s*"?\s*[:：]\s*"?([^"\n}]*)', raw)
            say_raw = ms.group(1) if ms else ""
        out = {}
        act = _ok(act_raw, 26, True)
        say = _ok(say_raw, 20, False)
        if say and colors:
            used = "".join(colors)
            if any(ch in say and ch not in used for ch in "红橙黄绿蓝紫粉黑白灰棕"):
                # 说错了画里没有的颜色，宁可不要让调用方兜底
                say = ""
        if act and act not in prev:
            out["act"] = act
        if say:
            out["say"] = say
        if out:
            return out
    return {}


def _moves_block(kind):
    rows = []
    for do, (_k, place, doing, _h, _s) in (HW.PLAY_MOVES.get(kind) or {}).items():
        rows.append("- %s：在%s%s" % (do, place, doing))
    return "\n".join(rows)


def _clean_option(x):
    s = str(x or "").strip().strip('"“”\'‘’`').translate(HW.TRAD2SIMP)
    s = re.sub(r"\s+", " ", s).strip().strip("_").rstrip("。！？!?，,、 ")
    if not s or len(s) > 14:
        return ""
    if "他" in s or "她" in s:
        return ""
    # 只收中文、数字和常用标点：小模型偶尔混进英文/emoji/阿拉伯文，选项就废了
    if not re.search(r"[\u4e00-\u9fff]", s) or \
            re.search(r"[^\u4e00-\u9fff0-9，。、！？…～“”‘’（） ]", s):
        return ""
    if s.startswith("你"):
        return ""
    return s


_STOP_WORDS = ("停", "不玩", "不玩了", "结束", "结束了", "不要", "yes", "true")
_GO_WORDS = ("玩", "继续", "要", "no", "false")


def _coerce_end(v):
    if isinstance(v, bool):
        return v
    s = str(v or "").strip().lower().strip("。！？!?\"“”'")
    if s in _STOP_WORDS:
        return True
    return False


def _match_do(s, allowed):
    s = str(s or "").strip().strip('"“”`\'。！!?？').lower()
    if s in allowed:
        return s
    for k, v in (("藏", "hide"), ("躲", "hide"), ("探", "peek"),
                 ("笑", "giggle"), ("打滚", "giggle"), ("游", "run")):
        if k in s and v in allowed:
            return v
    import difflib
    got = difflib.get_close_matches(s, list(allowed), n=1, cutoff=0.7)
    return got[0] if got else ""


def _split_next(raw):
    out = []
    for x in re.split(r"[|｜]", str(raw or "")):
        c = _clean_option(x)
        if c and c not in out:
            out.append(c)
    return out[:3]


def _parse_play(raw, allowed):
    """一回合：先认 JSON（旧格式也兼容），再认“动作|话|接法|接法|玩/停”一行。"""
    if not raw:
        return None
    m = re.search(r"\{.*\}", raw, re.S)
    if m:
        try:
            obj = json.loads(m.group(0))
        except Exception:
            obj = None
        if isinstance(obj, dict):
            obj = {str(k).strip(): v for k, v in obj.items()}
            do = _match_do(obj.get("do"), allowed)
            if do:
                end = _coerce_end(obj.get("end"))
                opts = []
                nxt = obj.get("next")
                if isinstance(nxt, str):
                    opts = _split_next(nxt)
                raw_opts = obj.get("options")
                if isinstance(raw_opts, list):
                    for x in raw_opts[:5]:
                        c = _clean_option(x)
                        if c and c not in opts:
                            opts.append(c)
                opts = opts[:3]
                her = sanitize_line(obj.get("line"))
                if her and (end or opts):
                    return {"do": do, "line": her, "options": opts, "end": end}
    for line in str(raw).splitlines():
        line = line.strip().strip("`")
        parts = [p.strip() for p in re.split(r"[|｜]", line)]
        if len(parts) < 2:
            continue
        do, idx = "", -1
        for i, p0 in enumerate(parts):
            low = p0.strip().strip("\"“”`'。！!?？").lower()
            if low in allowed:
                do, idx = low, i
                break
        if not do:
            for i, p0 in enumerate(parts):
                if len(p0) > 6:
                    continue
                got_do = _match_do(p0, allowed)
                if got_do:
                    do, idx = got_do, i
                    break
        if not do:
            continue
        others = [p0 for i, p0 in enumerate(parts) if i != idx]
        her = sanitize_line(others[0]) if others else ""
        if not her:
            continue
        rest = others[1:]
        end = False
        if rest:
            tail = re.sub(r"[^\u4e00-\u9fffA-Za-z]", "", rest[-1])
            if tail in _STOP_WORDS:
                end = True
                rest = rest[:-1]
            elif tail in _GO_WORDS:
                rest = rest[:-1]
        opts = []
        for x in rest[:5]:
            c = _clean_option(x)
            if c and c not in opts:
                opts.append(c)
        opts = opts[:3]
        if not end and not opts:
            continue
        return {"do": do, "line": her, "options": opts, "end": end}
    return None


def play_start(kind, ctx, st, now):
    """主人点“一起玩”：她先接一句，并说出下一步她做什么、主人能怎么接。"""
    if ctx.get("asleep") or kind not in HW.PLAY_MOVES:
        return None
    chat_block = ""
    last = _last_chat(now)
    if last:
        _mins, u, a = last
        chat_block = "【刚才你们在聊天里】\n主人说「%s」%s\n\n" % (
            u, ("，你回「%s」" % a) if a else "")
    prev = st.get("last_play") or {}
    prev_word = PLAY_WORD.get(prev.get("kind"))
    switch = ""
    block_st = st
    if prev_word and prev.get("kind") != kind and \
            0 <= now - _float(prev.get("at"), 0) <= 1800:
        switch = "现在换成新的一局了，接住这一局的邀请，别提前一局的事。\n"
        block_st = dict(st, last_play=None)
    prompt = (
        "【此刻真实的你】\n%s\n\n"
        "%s【主人想跟你玩】%s。\n\n"
        "【你们可以怎么玩】%s\n\n"
        "%s"
        "【你能做的动作】\n%s\n\n"
        "你在跟主人说话，括号里的动作要具体（眨眼睛、凑近、摆尾巴、缩一下……），\n"
        "不要写“安静/静静/发呆/没动”；先接住主人这次的邀请。\n"
        "按你现在真实的心情接，不用最乖；玩够了、困了可以停。\n"
        "只回一行，用竖线隔开五个字段：动作|你的话|主人能做的事|主人能做的事|还玩吗\n"
        "动作只能是上面列出的英文名之一，不能空；\n"
        "你的话 24 字内，（）里写动作或神态，括号外才算说出口的话；\n"
        "两个主人能做的事各 12 字内，用主人视角写，接得上你刚才的话；\n"
        "还想玩最后写 玩，不想玩了写 停。\n"
        "例：peek|（探出半个脑袋）主人来找我呀|假装找不到，喊我名字|敲敲篮子|玩"
    ) % (_state_block(ctx, block_st, now), chat_block, PLAY_WORD[kind],
         PLAY_ASK[kind], switch, _moves_block(kind))
    allowed = tuple((HW.PLAY_MOVES.get(kind) or {}).keys())
    for _ in range(2):
        got = _parse_play(_call(prompt, max_tokens=100, attempts=1, timeout=25, label='play_start'), allowed)
        if got:
            return got
    return None


def _too_same(line, prev):
    """和上一句太像（近似重复），换一句。"""
    import difflib
    a = re.sub(r"[（）()\s，。！？!?…~～、]", "", str(line or ""))
    b = re.sub(r"[（）()\s，。！？!?…~～、]", "", str(prev or ""))
    if not a or not b:
        return False
    if len(b) >= 4 and b in a:
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.7


def play_step(kind, log, text, ctx, st, now):
    """玩到一半，主人做了下一步：她接着反应，并给出新的接法。

    小模型容易照抄自己上一句（“（静静盯着）泡泡还在发光”会连刷好几轮），
    所以这里只把主人自己的几步喂回去，并明确要求先接最后这一下。
    """
    if ctx.get("asleep") or kind not in HW.PLAY_MOVES:
        return None
    word = PLAY_WORD[kind]
    masters = []
    for it in (log or []):
        if (it or {}).get("who") != "master":
            continue
        t = re.sub(r"\s+", " ", str((it or {}).get("text") or "")).strip()[:40]
        if t:
            masters.append(t)
    move = re.sub(r"\s+", " ", str(text or "")).strip()[:60] or "（主人等着你）"
    if masters and masters[-1] == move:
        masters = masters[:-1]
    before = "\n".join("主人：%s" % t for t in masters[-2:]) or "（刚玩了一会儿）"
    last_her = ""
    for it in reversed(log or []):
        if (it or {}).get("who") == "master":
            continue
        last_her = str((it or {}).get("text") or "").strip()
        if last_her:
            break
    chat_block = ""
    chat_rule = ""
    last_chat = _last_chat(now, minutes=15)
    if last_chat:
        _mins, u, a = last_chat
        chat_block = "【刚才你们在聊天里】\n主人说「%s」%s\n\n" % (
            u, ("，你回「%s」" % a) if a else "")
        chat_rule = "聊天里说的事如果和眼前这局有关，可以顺口带一句；无关就别硬提。\n"
    prompt = (
        "【此刻真实的你】\n%s\n\n"
        "【你能做的动作】\n%s\n\n"
        "%s【刚才】\n%s\n\n"
        "你在跟主人说话，括号里的动作要具体（眨眼睛、凑近、摆尾巴、缩一下……），\n"
        "不要写“安静/静静/发呆/没动”；不要重复你上一句里的词和同一件事；\n"
        "先接住下面主人刚做的这一下：他说了什么、做了什么，第一句就回应那件事；\n"
        "主人说的如果跟%s无关，就别再提%s。困了、烦了可以停。\n"
        "%s\n"
        "【主人刚做的】%s\n\n"
        "只回一行，用竖线隔开五个字段：动作|你的话|主人能做的事|主人能做的事|还玩吗\n"
        "动作只能是上面列出的英文名之一，不能空；\n"
        "你的话 24 字内，（）里写动作或神态，括号外才算说出口的话；\n"
        "两个主人能做的事各 12 字内，用主人视角写；\n"
        "还想玩最后写 玩，不想玩了写 停，话里说一句收尾。\n"
        "例：peek|（把声音放轻）主人困啦？|拍拍被子|说晚安|停"
    ) % (_state_block(ctx, st, now), _moves_block(kind), chat_block, before,
         word, word, chat_rule, move)
    allowed = tuple((HW.PLAY_MOVES.get(kind) or {}).keys())
    for attempt in range(2):
        use = prompt
        if attempt:
            use += "\n（上一句太像了：换一个关注点，换个动作，别再重复。）"
        got = _parse_play(_call(use, max_tokens=100, attempts=1, timeout=20, label='play_step'), allowed)
        if got and not _too_same(got.get("line"), last_her):
            return got
    return None
