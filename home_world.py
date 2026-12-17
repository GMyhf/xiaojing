# -*- coding: utf-8 -*-
"""小鲸的家：一个独立于聊天窗口的真实世界时钟。

唯一写者：home/state.json。所有家事件写现有账本，channel="home"。
这里不调模型；画和声音留给后面的能力和夜间任务。
可以单独跑：pythonw home_world.py；--once / --dry / --status 供验收。
"""
import datetime
import hashlib
import json
import math
import os
import random
import re
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("XIAOYU_ROOT") or HERE
PING = os.path.join(ROOT, "ping")
LEDGER = os.path.join(ROOT, "ledger")
HOME_DIR = os.environ.get("XIAOYU_HOME_DIR") or os.path.join(ROOT, "home")
STATE = os.path.join(HOME_DIR, "state.json")
DAY_DIR = os.path.join(HOME_DIR, "day")
TRACES = os.path.join(HOME_DIR, "traces")
INBOX = os.path.join(HOME_DIR, "inbox")
DONE_DIR = os.path.join(INBOX, "done")
SAY_PENDING = os.path.join(HOME_DIR, "say_pending.json")
ENABLED = os.path.join(HOME_DIR, "enabled")
HEARTBEAT = os.path.join(HOME_DIR, "heartbeat.json")
ART_DIR = os.path.join(HERE, "static", "art")
TOOLS = os.path.join(HERE, "vendor")

os.environ.setdefault("LEDGER_ROOT", LEDGER)
if TOOLS not in sys.path:
    sys.path.append(TOOLS)
import ledger_v1 as L  # noqa: E402
import home_lines as HL  # noqa: E402
import single_instance  # noqa: E402

TICK_SECONDS = 60
PLACES = ("水里", "篮子", "门口", "窗边", "被窝", "浴盆")
ACTIONS = ("sit", "note", "feed", "light", "bath", "toy", "look", "poke", "pet",
           "bubble", "peekaboo", "sing", "tickle")

# 一起玩的回合动作：模型选 do，这里只负责落到已有的画面和姿态上。
PLAY_MOVES = {
    "bubble": {
        "blow": ("bubble", "水里", "吹泡泡", "小黄鸭", 240),
        "watch": ("bubble", "水里", "看泡泡", "小黄鸭", 120),
        "chase": ("swim", "水里", "追泡泡", None, 90),
        "roll": ("spin", "水里", "笑得打滚", None, 120),
        "peek": ("peek", "篮子", "探出头", "小黄鸭", 90),
    },
    "peekaboo": {
        "hide": ("hide", "篮子", "藏猫猫", None, 150),
        "peek": ("peek", "篮子", "探出头", "小黄鸭", 90),
        "giggle": ("spin", "水里", "笑得打滚", None, 90),
        "run": ("swim", "水里", "游开", None, 90),
    },
    "sing": {
        "sing": ("sing", "水里", "哼歌", None, 180),
        "sway": ("sing", "水里", "晃尾巴", None, 120),
        "listen": ("sing", "水里", "听歌", None, 90),
        "spin": ("spin", "水里", "转圈", None, 120),
        "swim": ("swim", "水里", "游着", None, 90),
    },
    "tickle": {
        "laugh": ("spin", "水里", "笑得打滚", None, 120),
        "dodge": ("swim", "水里", "游开", None, 90),
        "hide": ("hide", "篮子", "躲起来", None, 120),
        "peek": ("peek", "篮子", "探出头", "小黄鸭", 90),
    },
}

PLAY_BEGIN = {
    "bubble": "主人吹起一串泡泡，招呼你一起玩",
    "peekaboo": "主人喊你玩躲猫猫",
    "sing": "主人哼起歌，想跟你一起唱",
    "tickle": "主人伸手来咯吱你",
}

ACTIVITIES = [
    dict(key="bubble", place="水里", doing="吹泡泡", holding="小黄鸭", mins=(5, 9),
         op="home_play", verb="在水里吹泡泡，小黄鸭漂在旁边", weight=3),
    dict(key="blocks", place="水里", doing="叠积木", holding=None, mins=(6, 12),
         op="home_play", verb="把积木一块块叠起来", weight=2, effect="blocks"),
    dict(key="hide", place="篮子", doing="藏猫猫", holding=None, mins=(4, 7),
         op="home_play", verb="缩进篮子，只露出半个脑袋", weight=2),
    dict(key="draw", place="水里", doing="画画", holding="蜡笔", mins=(7, 12),
         op="home_draw", verb="趴在纸上画画", weight=2, effect="draw"),
    dict(key="chase", place="水里", doing="追光斑", holding=None, mins=(4, 7),
         op="home_play", verb="追着水面上晃来晃去的光斑", weight=2),
    dict(key="dig", place="水里", doing="翻缸底", holding=None, mins=(5, 9),
         op="home_explore", verb="在缸底翻来翻去，想找点吃的", weight=1),
    dict(key="find", place="水里", doing="找东西", holding=None, mins=(5, 8),
         op="home_explore", verb="沿着缸边找东西", weight=1),
    dict(key="collect", place="水里", doing="捡石头", holding="小石头", mins=(5, 9),
         op="home_collect", verb="在缸底捡到一块亮亮的小石头", weight=1, effect="collect"),
    dict(key="window", place="窗边", doing="看窗外", holding=None, mins=(6, 11),
         op="home_observe", verb="贴着窗边看外面", weight=2, effect="window"),
    dict(key="door", place="门口", doing="等主人", holding="小黄鸭", mins=(8, 14),
         op="home_wait", verb="游到门口等着", weight=1, effect="wait"),
    dict(key="basket", place="篮子", doing="打盹", holding="小黄鸭", mins=(10, 20),
         op="home_rest", verb="缩在篮子里打盹", weight=1),
    dict(key="swim", place="水里", doing="游来游去", holding=None, mins=(4, 8),
         op="home_play", verb="在水里慢慢游来游去", weight=2),
    dict(key="bath", place="浴盆", doing="拍水", holding="小黄鸭", mins=(5, 9),
         op="home_play", verb="在浴盆里拍水", weight=0.3),
    dict(key="ball", place="水里", doing="顶小球", holding=None, mins=(4, 8),
         op="home_play", verb="用头顶着蓝球在水面上滚", weight=2, effect="ball"),
    dict(key="sing", place="水里", doing="哼歌", holding=None, mins=(3, 6),
         op="home_play", verb="一边晃尾巴一边哼歌", weight=1.3),
    dict(key="spin", place="水里", doing="追尾巴", holding=None, mins=(3, 5),
         op="home_play", verb="追着自己的尾巴转圈", weight=1.1),
    dict(key="float", place="水里", doing="仰躺看灯", holding="小黄鸭", mins=(5, 10),
         op="home_rest", verb="仰躺在水里，看头顶的灯光", weight=1.2),
    dict(key="weeds", place="水里", doing="蹭水草", holding=None, mins=(3, 6),
         op="home_play", verb="拿背蹭水草，水草跟着晃", weight=1.0),
    dict(key="peek", place="篮子", doing="跟鸭子躲猫猫", holding="小黄鸭", mins=(4, 7),
         op="home_play", verb="躲在篮子里，把小黄鸭藏起来再找", weight=1.0, effect="duck"),
    dict(key="count", place="水里", doing="数收藏", holding=None, mins=(4, 7),
         op="home_observe", verb="游到架子旁边，一块一块数收藏", weight=0.9,
         effect="shelf_count"),
    dict(key="knock", place="水里", doing="推积木塔", holding=None, mins=(3, 5),
         op="home_play", verb="伸头把积木塔顶倒了", weight=0.6, effect="blocks_knock"),
    dict(key="listen", place="门口", doing="听门外", holding="小黄鸭", mins=(3, 6),
         op="home_observe", verb="贴在门口听外面的声音", weight=0.7, effect="listen"),
    dict(key="comfort", place="篮子", doing="抱着鸭子", holding="小黄鸭", mins=(6, 12),
         op="home_rest", verb="把鸭子抱紧一点，缩在篮子里", weight=0.4),
]
BY_KEY = {a["key"]: a for a in ACTIVITIES}
SHELF_NAMES = ("蓝石头", "白贝壳", "滑滑的小石头", "半片叶子", "小圆石")


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else default
    except Exception:
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def log(msg):
    try:
        os.makedirs(os.path.join(ROOT, "session"), exist_ok=True)
        p = os.path.join(ROOT, "session", "home.log")
        with open(p, "a", encoding="utf-8", newline="\n") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def enabled():
    if not os.path.exists(ENABLED):
        return True
    try:
        with open(ENABLED, encoding="utf-8") as f:
            return f.read().strip().lower() not in ("0", "false", "off", "no", "disable", "disabled")
    except Exception:
        return True


def day_key(ts=None):
    return time.strftime("%Y-%m-%d", time.localtime(ts or time.time()))


def bucket_key(ts):
    return time.strftime("%Y%m%dT%H%M", time.localtime(ts))


def _rng(seed):
    n = int(hashlib.sha1(str(seed).encode("utf-8")).hexdigest()[:12], 16)
    return random.Random(n)


def _float(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def read_context(now=None):
    now = time.time() if now is None else now
    sleep = read_json(os.path.join(PING, "sleep.json"), {})
    life = read_json(os.path.join(PING, "life.json"), {})
    sat = read_json(os.path.join(PING, "satiety.json"), {})
    human = read_json(os.path.join(PING, "last-human.json"), {})
    last_human = _float(human.get("at"), 0.0)
    gap = now - last_human if last_human > 0 else 10 ** 9
    # life.json 每拍写一次，但聊天喂饭会直接写更新的 satiety.json；谁的时间新听谁的
    sat_at = _float(sat.get("at"), 0.0)
    life_at = _float(life.get("updated_at"), 0.0)
    belly = _float(sat.get("value"), 55.0)
    if (life.get("belly") is not None and life_at >= sat_at
            and now - life_at <= 15 * 60):
        belly = _float(life.get("belly"), belly)
    try:
        import emotion as EM
        emv = EM.recap(read_json(os.path.join(PING, "emotion.json"), None), now)
    except Exception:
        emv = {}
    return {
        "now": now,
        "asleep": bool(sleep.get("asleep")),
        "sleepy": _float(life.get("sleepy"), 55.0),
        "lonely": _float(life.get("lonely"), 0.0),
        "belly": belly,
        "last_human": last_human,
        "human_gap": gap,
        "master_here": gap <= 15 * 60,
        "master_recent": gap <= 60 * 60,
        "hour": time.localtime(now).tm_hour + time.localtime(now).tm_min / 60.0,
        "want": _top_want(belly),
        "emotion": emv,
    }


def _top_want(belly, floor=3.8):
    """此刻最想要的那个（只读；没有就 None）。"""
    ds = read_json(os.path.join(PING, "desire-state.json"), {})
    levels = ds.get("levels") or {}
    conf = read_json(os.path.join(ROOT, "persona", "desires.json"), {})
    rows = []
    for d in conf.get("desires") or []:
        did = str(d.get("id"))
        lv = _float(levels.get(did), _float(d.get("base"), 2))
        if lv < floor:
            continue
        if "feed" in (d.get("satisfied_by") or []) and belly >= 45:
            continue
        rows.append((lv * _float(d.get("weight"), 1), lv, d))
    if not rows:
        return None
    rows.sort(key=lambda r: -r[0])
    _, lv, d = rows[0]
    return {"id": int(d.get("id") or 0), "text": d.get("text") or "",
            "level": round(lv, 2)}


def mark_master(now=None):
    """主人来了（家里点了动作或刚说过话）：孤独的计时从这里重新开始。"""
    now = time.time() if now is None else now
    try:
        p = os.path.join(PING, "last-human.json")
        if _float(read_json(p, {}).get("at"), 0) <= now:
            write_json(p, {"at": now})
    except Exception as e:
        log("mark_master fail: %s" % e)


def default_state(now, ctx=None):
    ctx = ctx or read_context(now)
    return {
        "version": 1,
        "place": "水里",
        "doing": "吹泡泡",
        "holding": "小黄鸭",
        "activity_key": "bubble",
        "do_until": now + 5 * 60,
        "toys": {
            "blue_ball": {"place": "水里", "state": "浮着"},
            "duck": {"place": "浴盆", "state": "翻倒"},
            "blocks": {"stack": 2, "stable": True},
        },
        "shelf": ["蓝石头", "白贝壳"],
        "worry": None,
        "lamp": True,
        "door": {"note_for_her": None, "trace_for_master": None, "master_sat_at": 0},
        "last_event_id": "",
        "last_text": "",
        "last_changed": now,
        "last_draw_at": 0,
        "last_trace_at": 0,
        "master_seen_at": ctx["last_human"] if ctx["master_here"] else 0,
        "started_at": now,
        "updated_at": now,
        "last_tick": now,
    }


def _valid_state(st):
    if not isinstance(st, dict):
        return False
    if st.get("place") not in PLACES:
        return False
    if not isinstance(st.get("doing"), str) or not st.get("doing"):
        return False
    if not isinstance(st.get("toys"), dict):
        return False
    if not isinstance(st.get("shelf"), list):
        return False
    return True


def _last_from_ledger(now):
    """state 坏了从账本重建：优先今天，再昨天。只认 home 事件里的 after。"""
    for day in (day_key(now), day_key(now - 86400)):
        try:
            rows = [r for r in L.read("events", day) if r.get("channel") == "home"]
        except Exception:
            rows = []
        for rec in reversed(rows):
            after = rec.get("after")
            if isinstance(after, dict) and _valid_state(after):
                st = dict(after)
                st.setdefault("last_event_id", rec.get("event_id") or "")
                st.setdefault("last_changed", _float(rec.get("at"), now))
                st.setdefault("started_at", st["last_changed"])
                return st
    return None


def load_state(now=None):
    now = time.time() if now is None else now
    raw = read_json(STATE, None)
    if _valid_state(raw):
        st = dict(raw)
        st.setdefault("activity_key", "bubble")
        st.setdefault("do_until", now)
        st.setdefault("last_text", "")
        st.setdefault("last_draw_at", 0)
        st.setdefault("last_trace_at", 0)
        st.setdefault("master_seen_at", 0)
        st.setdefault("started_at", now)
        st.setdefault("lamp", True)
        st.setdefault("door", {"note_for_her": None, "trace_for_master": None, "master_sat_at": 0})
        return st
    rebuilt = _last_from_ledger(now)
    if rebuilt:
        rebuilt["updated_at"] = now
        rebuilt["last_tick"] = now
        log("state rebuilt from ledger: %s" % rebuilt.get("last_event_id"))
        return rebuilt
    st = default_state(now)
    log("state initialised")
    return st


def _compact(st):
    return {
        "place": st.get("place"),
        "doing": st.get("doing"),
        "holding": st.get("holding"),
        "activity_key": st.get("activity_key"),
        "toys": st.get("toys"),
        "shelf": st.get("shelf"),
        "worry": st.get("worry"),
        "door": st.get("door"),
        "lamp": st.get("lamp"),
        "last_draw_at": st.get("last_draw_at"),
        "last_trace_at": st.get("last_trace_at"),
        "master_seen_at": st.get("master_seen_at"),
    }


def choose_plan(st, ctx, seed):
    rng = _rng(seed)
    weights = []
    hour = ctx["hour"]
    want = ctx.get("want") or {}
    wid = int(want.get("id") or 0)
    wl = _float(want.get("level"), 0)
    neg = _float((ctx.get("emotion") or {}).get("neg"), 0)
    for a in ACTIVITIES:
        w = float(a.get("weight", 1))
        k = a["key"]
        if k in ("dig", "find"):
            w += 4.0 if ctx["belly"] < 45 else -0.6
        if k == "collect":
            w += 1.0 if ctx["belly"] >= 45 else 0.2
        if k == "draw":
            w += 0.8 if 8 <= hour < 20 else -0.4
            if ctx["belly"] < 40:
                w = 0
        if k == "basket":
            w += 4.0 if ctx["sleepy"] >= 70 else 0
        if k in ("door", "window"):
            w += 3.0 if (ctx["master_here"] or ctx["lonely"] >= 65) else 0
        if k == "bath":
            w = 0.1
        if k == "ball":
            w += 0.8 if 7 <= hour < 21 else -0.4
            w += 0.4 if ctx["belly"] >= 55 else 0
        if k == "sing":
            w += 0.6 if ctx["lonely"] <= 20 else 0
            w -= 0.6 if ctx["belly"] < 40 else 0
        if k == "spin":
            w += 0.6 if ctx["belly"] >= 45 else 0
            w *= 0.4 if ctx["sleepy"] >= 70 else 1
        if k == "float":
            w += 0.8 if ctx["sleepy"] >= 45 else 0
            w *= 0.6 if ctx["belly"] < 40 else 1
        if k == "weeds":
            w += 0.5 if 7 <= hour < 20 else 0
        if k == "peek":
            w += 0.8 if (ctx["belly"] >= 55 and ctx["lonely"] <= 40) else 0
        if k == "count":
            w += 0.7 if len(st.get("shelf") or []) >= 3 else 0.1
            w *= 0.5 if ctx["belly"] < 40 else 1
        if k == "knock":
            stack = ((st.get("toys") or {}).get("blocks") or {}).get("stack") or 0
            w = w if _float(stack) >= 2 else 0
        if k == "listen":
            w = w + 2.5 if (ctx["master_here"] or ctx["master_recent"]) else w * 0.5
        if k == "comfort":
            w = w + 3.0 if (ctx["lonely"] >= 65 or st.get("worry")) else w * 0.4
        # 想头落到动作上：想被抱就贴着/缩着，想被好好说话就听门口，
        # 想一起玩就自己先把玩具玩起来。
        if wl >= 3.8:
            if wid == 2 and k in ("comfort", "basket", "peek", "window"):
                w += 0.9
            elif wid == 3 and k in ("listen", "door"):
                w += 0.8
            elif wid == 3 and k == "sing":
                w += 0.5
            elif wid == 4 and k in ("ball", "bubble", "chase", "spin", "weeds", "knock"):
                w += 0.7
        # 正不高兴/委屈：更想缩起来，玩闹的兴致低
        if neg >= 0.28:
            if k in ("basket", "comfort"):
                w *= 1.7
            elif k in ("ball", "bubble", "chase", "spin", "weeds", "knock",
                       "draw", "sing", "hide", "peek"):
                w *= 0.5
        if hour < 7 or hour >= 22:
            if k == "basket":
                w += 3
            else:
                w *= 0.35
        if k == st.get("activity_key"):
            w *= 0.3
        if w > 0:
            weights.append((w, a))
    if not weights:
        return dict(BY_KEY["swim"])
    total = sum(w for w, _ in weights)
    x = rng.random() * total
    for w, a in weights:
        x -= w
        if x <= 0:
            return dict(a)
    return dict(weights[-1][1])


def _sleep_plan(ctx):
    return dict(key="sleep", place="被窝", doing="睡觉", holding="小黄鸭",
                mins=(20, 40), op="home_sleep", verb="困了，缩进被窝睡着了", weight=1)


ASK_LINES = {
    1: ("ask_food", "游到玻璃前，仰着头看主人，像在要吃的"),
    2: ("ask_hold", "游到玻璃前，贴着玻璃轻轻蹭，想要主人抱"),
    3: ("ask_talk", "游到玻璃前，看着主人，想听主人跟自己说话"),
    4: ("ask_play", "把蓝球推到玻璃前，抬头看着主人，想一起玩"),
}


def _want_ask_plan(ctx):
    """她自己说要去找主人：主人在就去玻璃前，不在就去门口等。"""
    want = _top_want(ctx.get("belly", 55), floor=0) or {}
    key, verb = ASK_LINES.get(int(want.get("id") or 0), ("ask", ""))
    if not verb:
        verb = "游到玻璃前，看着主人，像在想说什么"
    return dict(key="ask", place="窗边", doing="求主人", holding=None,
                mins=(3, 6), op="home_ask", verb=verb)


SHOW_VERBS = ("叼着{it}游到玻璃前，举起来给主人看",
              "把{it}顶在鼻尖上，游到玻璃前给主人看")
INVITE_VERBS = ("把蓝球推到玻璃前，尾巴拍起小水花，想邀主人一起玩",
                "贴着玻璃吹了一串泡泡，回头看主人会不会来",
                "在玻璃前转了个圈，拍拍水，想叫主人一起来玩")


def _show_plan():
    it = random.choice(SHELF_NAMES)
    return dict(key="show", place="窗边", doing="给主人看宝贝", holding=it,
                mins=(3, 6), op="home_act",
                verb=random.choice(SHOW_VERBS).format(it=it))


def _invite_plan():
    return dict(key="invite", place="窗边", doing="邀主人玩", holding=None,
                mins=(3, 6), op="home_act", verb=random.choice(INVITE_VERBS))


def _next_plan(st, ctx, now, bucket):
    """先看她自己有没有想好下一步；没有才用旧权重掷骰子。"""
    it = st.pop("intent", None)
    if isinstance(it, dict) and now - _float(it.get("at"), 0) <= 10 * 60:
        do = str(it.get("do") or "")
        line = sanitize_her_line(it.get("line"))
        if do == "stay":
            return None
        if do == "want_master":
            plan = _want_ask_plan(ctx) if ctx.get("master_here") else dict(BY_KEY["door"])
            plan["her_do"] = do
            if line:
                plan["her_line"] = line
            return plan
        if do == "show":
            plan = _show_plan()
        elif do == "invite":
            plan = _invite_plan()
        elif do == "sleep":
            plan = _sleep_plan(ctx)
        elif do in BY_KEY:
            plan = dict(BY_KEY[do])
        else:
            return choose_plan(st, ctx, bucket)
        plan["her_do"] = do
        if line:
            plan["her_line"] = line
        return plan
    return choose_plan(st, ctx, bucket)


def _plan_minutes(plan, st, ctx, rng):
    lo, hi = plan.get("mins", (8, 12))
    m = rng.uniform(lo, hi)
    if plan["key"] == "sleep":
        m = rng.uniform(30, 60)
    elif ctx["master_here"] and plan.get("place") == "门口":
        m = max(4, m * 0.8)
    return int(max(90, m * 60))


def _pick_shelf(ctx, rng):
    if ctx["hour"] < 9:
        return "白贝壳"
    if ctx["belly"] < 45:
        return "小圆石"
    return rng.choice(SHELF_NAMES)


def _draw_svg(now, rng, mood_hint=""):
    """蜡笔涂鸦：不画具体东西，只让她动笔（颜色随心情）。"""
    import drawing
    try:
        mood = float(mood_hint) if mood_hint not in (None, "") else None
    except (TypeError, ValueError):
        mood = None
    return drawing.scribble_svg(rng=rng, mood=mood)


def _write_trace(name, data):
    os.makedirs(TRACES, exist_ok=True)
    path = os.path.join(TRACES, name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return name


def _trace_url(name):
    return "/home/traces/" + name


def _apply_plan(st, plan, ctx, now, rng, dry=False):
    """把选中的活动落到 state；返回事件文字和可选 trace。"""
    st["place"] = plan["place"]
    st["doing"] = plan["doing"]
    st["holding"] = plan.get("holding")
    st["activity_key"] = plan["key"]
    st["do_until"] = now + _plan_minutes(plan, st, ctx, rng)
    verb = HL.pick(plan["key"], ctx, st, rng,
                   fallback=plan.get("verb") or ("%s，%s" % (plan["place"], plan["doing"])))
    trace = None

    if plan.get("effect") == "blocks":
        toy = st["toys"].get("blocks") or {"stack": 0, "stable": True}
        stack = int(toy.get("stack") or 0) + rng.randint(1, 2)
        if stack >= 4 and rng.random() < 0.32:
            stack = 0
            toy["stable"] = True
        else:
            stack = min(stack, 6)
            toy["stable"] = True
        toy["stack"] = stack
        st["toys"]["blocks"] = toy
        key = "effect_blocks_fall" if stack == 0 else "effect_blocks_ok"
        verb = HL.pick(key, ctx, st, rng, fallback="把积木叠到了%d块" % stack)
    elif plan.get("effect") == "draw":
        if not dry:
            name = "draw-%s-%03d.svg" % (time.strftime("%Y%m%d-%H%M%S", time.localtime(now)),
                                         rng.randint(0, 999))
            svg = _draw_svg(now, rng, mood_hint=(ctx or {}).get("mood"))
            trace = _write_trace(name, svg)
            st["last_draw_at"] = now
            prev = []
            try:
                rows = L.read("events", day_key(now))
                prev = [r.get("verbatim") for r in rows
                        if r.get("op") == "home_draw" and r.get("verbatim")][-3:]
            except Exception:
                prev = []
            verb = ""
            try:
                import intent as IT
                verb = (IT.draw_words(prev=prev, mood=(ctx or {}).get("mood")) or {}).get("act") or ""
            except Exception:
                verb = ""
            if not verb or verb in prev:
                import drawing
                verb = drawing.pick_act(rng, prev)
        else:
            verb = "（dry）会画一张画"
    elif plan.get("effect") == "collect":
        name = _pick_shelf(ctx, rng)
        if name not in st["shelf"] and len(st["shelf"]) < 4:
            st["shelf"].append(name)
            verb = HL.pick("effect_collect_new", ctx, st, rng,
                           fallback="在缸底捡到一块%s，放到了架子上" % name,
                           values={"shelf": name})
        else:
            verb = HL.pick("effect_collect_old", ctx, st, rng,
                           fallback="在缸底翻出一点亮亮的东西，看了看又放回去")
    elif plan.get("effect") == "window":
        if ctx["hour"] >= 19 or ctx["hour"] < 6:
            verb = HL.pick("effect_window_night", ctx, st, rng,
                           fallback="贴着窗边看外面的夜色")
        elif ctx["belly"] < 40:
            verb = HL.pick("effect_window_hungry", ctx, st, rng,
                           fallback="贴着窗边看外面，肚子有点空")
        else:
            verb = HL.pick("effect_window_calm", ctx, st, rng,
                           fallback="贴着窗边看外面，尾巴慢慢摆着")
    elif plan.get("effect") == "wait":
        if ctx["master_here"]:
            verb = HL.pick("effect_wait_master", ctx, st, rng,
                           fallback="游到门口，听见主人就在外面")
        elif ctx["human_gap"] > 6 * 3600 and now - _float(st.get("last_trace_at"), 0) > 24 * 3600:
            st["door"]["trace_for_master"] = {
                "text": HL.pick("trace_left", ctx, st, rng, fallback="把蓝石头推到门口"),
                "at": now,
                "trace": None,
            }
            st["last_trace_at"] = now
            verb = HL.pick("effect_wait_trace", ctx, st, rng,
                           fallback="把蓝石头慢慢推到门口，自己守在旁边")
        elif ctx["lonely"] >= 65:
            verb = HL.pick("effect_wait_lonely", ctx, st, rng,
                           fallback="在门口等了一会儿，又游回去")
        else:
            verb = HL.pick("effect_wait_plain", ctx, st, rng,
                           fallback="游到门口看了看")
    elif plan.get("key") == "bath":
        duck = st["toys"].get("duck") or {}
        duck["place"] = "浴盆"
        duck["state"] = "浮着"
        st["toys"]["duck"] = duck
        verb = HL.pick("effect_bath", ctx, st, rng,
                       fallback="在浴盆里拍水，小黄鸭终于浮起来了")
    elif plan.get("effect") == "ball":
        toy = st["toys"].get("blue_ball") or {"place": "水里", "state": "浮着"}
        toy["place"] = "水里"
        toy["state"] = rng.choice(("篮子边", "石头旁边", "水草旁", "老地方"))
        st["toys"]["blue_ball"] = toy
        verb = HL.pick("effect_ball", ctx, st, rng,
                       fallback="把蓝球顶到%s，又追着它游过去" % toy["state"],
                       values={"ball": toy["state"]})
    elif plan.get("effect") == "duck":
        duck = st["toys"].get("duck") or {}
        duck["place"] = rng.choice(("篮子边", "水草旁", "石头旁边", "浴盆边"))
        duck["state"] = "浮着"
        st["toys"]["duck"] = duck
        verb = HL.pick("effect_duck", ctx, st, rng,
                       fallback="把小黄鸭藏到%s，自己缩在篮子里偷看" % duck["place"],
                       values={"duck": duck["place"]})
    elif plan.get("effect") == "shelf_count":
        shelf = [x for x in (st.get("shelf") or []) if isinstance(x, str)]
        verb = HL.pick("effect_shelf_count", ctx, st, rng,
                       fallback="游到架子旁边，把%d样收藏数了一遍" % len(shelf),
                       values={"n": len(shelf), "shelf": (shelf[-1] if shelf else "小石头")})
    elif plan.get("effect") == "blocks_knock":
        toy = st["toys"].get("blocks") or {"stack": 0, "stable": True}
        toy["stack"] = 0
        toy["stable"] = False
        st["toys"]["blocks"] = toy
        verb = HL.pick("effect_blocks_knock", ctx, st, rng,
                       fallback="一头把积木塔顶倒，自己吓了一跳")
    elif plan.get("effect") == "listen":
        if ctx["master_here"]:
            verb = HL.pick("effect_listen_master", ctx, st, rng,
                           fallback="贴在门口，听见主人就在外面走动")
        elif ctx["hour"] >= 21 or ctx["hour"] < 6:
            verb = HL.pick("effect_listen_night", ctx, st, rng,
                           fallback="贴着门口听了一会儿，外面很安静")
        else:
            verb = HL.pick("effect_listen", ctx, st, rng,
                           fallback="贴着门口听外面的声音，尾巴轻轻摆")

    if st.get("worry") and plan["key"] not in ("dig", "find", "basket", "sleep"):
        st["worry"] = None
    return verb, trace


def _greet_if_needed(st, ctx, now, rng):
    """主人很久没来又刚出现：她可以到门口，但不必甜。"""
    last = _float(st.get("master_seen_at"), 0)
    if ctx["master_here"] and ctx["last_human"] > 0 and last > 0 and ctx["last_human"] - last > 6 * 3600:
        st["master_seen_at"] = ctx["last_human"]
        st["place"] = "门口"
        st["doing"] = "等主人"
        st["holding"] = "小黄鸭"
        st["activity_key"] = "door"
        st["do_until"] = now + 4 * 60
        return HL.pick("greet", ctx, st, rng,
                       fallback="听到门口有动静，一下子游到门口")
    if ctx["master_here"] and ctx["last_human"] > 0:
        st["master_seen_at"] = ctx["last_human"]
    return ""


def _see_note(st, ctx, now, rng):
    if ctx.get("asleep"):
        return ""
    note = (st.get("door") or {}).get("note_for_her")
    if not isinstance(note, dict) or note.get("status") != "pending":
        return ""
    if st.get("place") == "门口" or rng.random() < 0.35:
        note["status"] = "seen"
        note["seen_at"] = now
        st.setdefault("door", {})["note_for_her"] = note
        _reaction(st, now, "door", "门口", "看便签", None, 120)
        verb = HL.pick("note_seen", ctx, st, rng,
                       fallback="看见门口的便签，拿起来看了看")
        text = str(note.get("text") or "").strip()
        if text:
            verb += "——便签上写着『%s』" % text[:80]
        return verb
    return ""


def _expire_door(st, now):
    door = st.get("door")
    if not isinstance(door, dict):
        return False
    changed = False
    sat = _float(door.get("master_sat_at"), 0)
    if sat and now - sat > 6 * 3600:
        door.pop("master_sat_at", None)
        changed = True
    tr = door.get("trace_for_master")
    if isinstance(tr, dict):
        seen = _float(tr.get("seen_at"), 0)
        at = _float(tr.get("at"), 0)
        if (seen and now - seen > 24 * 3600) or (at and now - at > 72 * 3600):
            door.pop("trace_for_master", None)
            changed = True
    return changed


_PAGE_KEEP = {"home_voice", "home_note"}


def page_text(verb, op=""):
    """账本句子是写给她自己看的（第二人称）；她家页面按她的口吻展示。

    她自己写的新格式里（）是动作/说明、引号或括号外是直接说话；动作里的“你”
    换成“我”，说话原样。老旁白没有括号，仍整句把“你”换“我”。
    home_voice 是她对主人说的话，home_note 里是主人的便签原文，都不能动。
    """
    s = str(verb or "").strip()
    if not s or op in _PAGE_KEEP:
        return s
    s = s.translate(_PUNCT)
    m = re.match(r"^[（(]([^（）()]*)[）)]\s*(.*)$", s)
    if m:
        act = m.group(1).replace("你", "我").rstrip("。")
        say = m.group(2).strip()
        return ("（%s）" % act) + say
    if s.startswith("“") or s.startswith('"'):
        return s
    return s.replace("你", "我")


def _event(st, now, bucket, op, verb, who="小鲸", event_id=None, extra=None, salt=""):
    rec = {
        "at": now,
        "ts": now,
        "day": day_key(now),
        "kind": "events",
        "channel": "home",
        "source": "home_world",
        "event_id": event_id or ("tick-%s-%s" % (
            bucket, hashlib.sha1((op + "|" + verb + "|" + who + ("|" + salt if salt else ""))
                                 .encode("utf-8")).hexdigest()[:8])),
        "op": op,
        "who": who,
        "verbatim": verb,
        "place": st.get("place"),
        "doing": st.get("doing"),
        "holding": st.get("holding"),
        "after": _compact(st),
    }
    if extra:
        rec.update(extra)
    return rec


def _append_events(events, dry=False):
    if dry:
        return
    for rec in events:
        try:
            L.append("events", rec, day=rec.get("day") or day_key(rec.get("at")))
        except Exception as e:
            log("append fail: %s" % e)
            raise


def _pester_bump(st, now):
    """五分钟内第三次被打扰，她就躲。"""
    p = st.get("pester") or {}
    at = _float(p.get("at"), 0)
    n = int(_float(p.get("count"), 0)) + 1 if (at and now - at <= 5 * 60) else 1
    st["pester"] = {"count": n, "at": now}
    return n >= 3


def _apply_avoid(st, now, rng, ctx):
    st["place"] = "篮子"
    st["doing"] = "躲着"
    st["holding"] = "小黄鸭"
    st["activity_key"] = "basket"
    st["do_until"] = now + 3 * 60
    return HL.pick("act_avoid", ctx, st, rng, fallback="你缩进篮子，不太想过来")


def _feed_satiety(now, gain=None):
    try:
        import satiety as S
        return S.feed(now=now) if gain is None else S.feed(gain=gain, now=now)
    except Exception as e:
        log("satiety feed fail: %s" % e)
        return None


def _reaction(st, now, key, place, doing, holding, secs):
    """主人来了以后的临时反应：说的话、落的状态和画面必须是同一件事。"""
    st["place"] = place
    st["doing"] = doing
    st["holding"] = holding
    st["activity_key"] = key
    st["do_until"] = now + secs


def _played(st, action, now):
    st["last_play"] = {"kind": action, "at": now}


def _act_play(st, ctx, now, data):
    """一起玩的一步：她这一步做什么由模型选，这里落画面和事件。

    返回 (op, verb)；op 只有第一拍算 home_act，后面都是 home_quiet，
    免得陪玩一次把“主人陪我玩”这条愿望连刷好几遍。
    """
    info = data.get("play") if isinstance(data.get("play"), dict) else {}
    kind = str(info.get("kind") or data.get("kind") or data.get("action") or "")
    moves = PLAY_MOVES.get(kind)
    if not moves:
        return None
    if ctx.get("asleep"):
        return "home_quiet", "你睡得沉，没醒"
    dec = data.get("decision")
    move = None
    if isinstance(dec, dict):
        move = moves.get(str(dec.get("do") or ""))
    if not move:
        _played(st, kind, now)
        return "home_quiet", "你玩累了，摆摆尾巴停下来"
    key, place, doing, holding, secs = move
    _played(st, kind, now)
    _reaction(st, now, key, place, doing, holding, secs)
    round_no = int(_float(info.get("round"), 1))
    text = re.sub(r"\s+", " ", str(data.get("text") or "")).strip()[:60]
    if text:
        verb = text if text.startswith(("主人", "你", "我")) else "主人：" + text
    else:
        verb = PLAY_BEGIN.get(kind, "主人想跟你一起玩")
    return ("home_act" if round_no <= 1 else "home_quiet"), verb


_PUNCT = str.maketrans({"،": "，", "؛": "；", "؟": "？",
                        ",": "，", ";": "；", "?": "？", "!": "！"})

# 小模型偶尔冒出繁体字，转回来，保持她说话一致
TRAD2SIMP = str.maketrans(
    "裡滾轉嚕嚐說媽開關門邊頭來過這麼嗎誰對給讓們覺還時間氣東見現愛寶貝"
    "車點電魚鳥龍貓灣聽聲歡樂為著麵飯飽餓腳臉淚傷軟輕飄飛帶搖撓響親塊個兩條隻雙嘍囉喲裏內彎蠟畫貼顏張"
    "黃鴨鴛鴦搖遊撲攏鏡殼顆蓋鐘鮮湯餅糖籃筆紙畫燈線針紅藍綠壞興問講從進遠後乾熱濕濺噴靜鬧悶煩惱牽掛鈴安囗",
    "里滚转噜尝说妈开关门边头来过这么吗谁对给让们觉还时间气东见现爱宝贝"
    "车点电鱼鸟龙猫湾听声欢乐为着面饭饱饿脚脸泪伤软轻飘飞带摇挠响亲块个两条只双喽啰哟里内弯蜡画贴颜张"
    "黄鸭鸳鸯摇游扑拢镜壳颗盖钟鲜汤饼糖篮笔纸画灯线针红蓝绿坏兴问讲从进远后干热湿溅喷静闹闷烦恼牵挂铃安口")
TRAD2SIMP[0xc548] = "安"  # 韩文“안”被模型当成“安”写出来


def sanitize_her_line(line):
    """她的一句话：（）里是动作/神态，括号外才是说出口的话。

    老格式“你……”按动作收进括号；夹“他/她”、英文、太长就不要。
    """
    s = str(line or "").strip().strip('"“”\'‘’').translate(_PUNCT).translate(TRAD2SIMP)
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
    out = "“%s”" % s.rstrip("。")
    return out if len(out) <= 48 else ""


BATH_REFUSE_RE = re.compile(
    r"不(?:想|要|太|爱)?(?:去|洗)|不洗|不想去|不要|不去|才不|别(?:洗|放|碰|弄|抱)|讨厌洗|没门")
FACT_PROMPT_TTL = 90 * 60   # 事实注入时效：最近 90 分钟真实发生在她身上的事
MANUAL_FACT_TTL = 3 * 3600  # 主人亲手写的事实：默认注入 3 小时（可用 ttl_min 改）


def add_fact(text, place=None, doing=None, emotion=None, emotion_i=None,
             mood_delta=None, desire_id=None, desire_delta=None,
             ttl_min=None, now=None):
    """主人直接写下的一条事实 → 账本事实事件（op=home_fact, fact=manual）。

    可选同步：place/doing 改她此刻的场景；emotion(+emotion_i)/mood_delta/desire_id(+desire_delta)
    由四合一按这条事实事件同步（情绪/心情/欲望）。返回写进账本的事件 dict。
    """
    now = time.time() if now is None else now
    text = re.sub(r"\s+", " ", str(text or "")).strip()[:300]
    if not text:
        raise ValueError("empty fact")
    ttl_min = _float(ttl_min, 0)
    ttl = int(ttl_min * 60) if 0 < ttl_min < float("inf") else 0
    ttl = ttl or MANUAL_FACT_TTL
    place = str(place or "").strip()
    if place and place not in PLACES:
        # 写进不认识的地点会让整份状态被判坏、退回默认布置
        raise ValueError("unknown place: %s（可选：%s）" % (place[:12], "、".join(PLACES)))
    uid = "fact-%d-%s" % (int(now * 1000),
                          hashlib.sha1((text + "|" + str(now)).encode("utf-8")).hexdigest()[:6])
    st = load_state(now)
    if place:
        st["place"] = place
    if doing and str(doing).strip():
        st["doing"] = str(doing).strip()[:12]
    if place or (doing and str(doing).strip()):
        st["activity_key"] = "fact"
        st["do_until"] = now + min(ttl, 30 * 60)
    extra = {"fact": "manual", "fact_ttl": ttl}
    if emotion and str(emotion) in ("anger", "wronged", "sad", "fear", "joy", "calm"):
        extra["emotion"] = str(emotion)
        extra["emotion_i"] = max(0.05, min(1.0, _float(emotion_i, 0.3)))
    if mood_delta is not None:
        extra["mood_delta"] = max(-20.0, min(20.0, _float(mood_delta, 0.0)))
    if desire_id is not None and desire_delta is not None:
        extra["desire_id"] = str(desire_id)
        extra["desire_delta"] = max(-2.0, min(2.0, _float(desire_delta, 0.0)))
    rec = _event(st, now, "fact-%d" % int(now * 1000), "home_fact", text,
                 who="他", event_id=uid, extra=extra)
    _append_events([rec])
    st["last_event_id"] = uid
    st["last_op"] = "home_fact"
    st["last_changed"] = now
    st["last_text"] = text
    st["last_her_line"] = ""
    recent = list(st.get("recent_texts") or [])
    if text not in recent:
        recent.append(text)
    st["recent_texts"] = recent[-8:]
    st["updated_at"] = now
    write_json(STATE, st)
    try:
        _write_day_cache(now)
    except Exception as e:
        log("day cache fail: %s" % e)
    return rec


def bath_line_refuses(line):
    """她嘴上是不是在拒绝洗澡：do 和 line 打架时，以她真正说出口的 line 为准。"""
    return bool(BATH_REFUSE_RE.search(str(line or "")))


def fact_lines(now=None, max_age=None):
    """最近真实发生在她身上的事实（主人对她做的身体/环境事实，账本里带 fact 字段的家事件）。

    给聊天/缸边互动当“已知事实”：不是谁说的话，也不是她自己选的；发生过就认，不管她当时愿不愿意。
    只读账本，不写任何文件。
    """
    if not enabled():
        return []
    now = time.time() if now is None else now
    ttl = FACT_PROMPT_TTL if max_age is None else max_age
    rows = []
    try:
        for i in (1, 0):
            rows.extend(L.read("events", day_key(now - i * 86400)))
    except Exception:
        return []
    hits = []
    for r in rows:
        if r.get("channel") != "home" or not r.get("fact"):
            continue
        at = _float(r.get("at"), 0)
        row_ttl = _float(r.get("fact_ttl"), 0) or ttl
        if at <= 0 or at > now + 60 or now - at > row_ttl:
            continue
        hits.append((at, r))
    hits.sort(key=lambda x: x[0])
    lines = []
    for at, r in hits[-4:]:
        hm = time.strftime("%H:%M", time.localtime(at))
        verb = str(r.get("verbatim") or "").strip("。")
        forced = bool(r.get("forced")) or str(r.get("her_stance") or "") == "refuse"
        her = str(r.get("her_line") or "").strip()
        if r.get("fact") == "manual":
            lines.append("%s 主人写下的事实：%s" % (hm, verb))
            continue
        if r.get("fact") == "bath" and forced:
            s = "%s %s——你当时不想洗，但还是被主人放进浴盆洗了。" % (hm, verb)
        elif r.get("fact") == "bath":
            s = "%s 主人给浴盆放了洗澡水，你自己进去洗了澡。" % hm
        else:
            s = "%s %s。" % (hm, verb)
        if her and forced:
            s += "你当时说「%s」。" % her
        lines.append(s)
    return lines


def _act_apply(st, ctx, now, data, meta=None):
    """把一个动作落到状态上；返回 (op, verb) 或 None 表示不处理。

    她醒着时优先按她自己的决定（data["decision"]）落；没带决定（模型没回/桥断了）
    才走原先的固定反应兜底。睡着这类身体事实永远优先。
    meta：可选 dict，落“事实层”字段（fact/forced/her_stance），只由调用方合并进账本事件。
    """
    action = str(data.get("action") or "")
    if action not in ACTIONS:
        return None
    text = str(data.get("text") or "").strip()[:200]
    uid = str(data.get("id") or "")
    rng = _rng("act-" + uid)
    if action == "note":
        if not text:
            return None
        st.setdefault("door", {})["note_for_her"] = {
            "text": text, "status": "pending", "at": now}
        return "home_note", "主人在门口留了一张便签：%s" % text
    if ctx.get("asleep"):
        return _act_asleep(st, ctx, now, action, rng)
    if isinstance(data.get("play"), dict) and action in PLAY_MOVES:
        out = _act_play(st, ctx, now, data)
        if out:
            return out
    dec = data.get("decision")
    if isinstance(dec, dict) and dec.get("do"):
        out = _act_by_her(st, ctx, now, action, dec, rng, meta=meta)
        if out:
            return out
    # 下面是没有她自己的决定时的兜底（句子池 + 旧规则）。
    if action == "sit":
        st.setdefault("door", {})["master_sat_at"] = now
        if _pester_bump(st, now):
            return "home_avoid", "主人又到缸边坐下，" + _apply_avoid(st, now, rng, ctx)
        roll = rng.random()
        if (st.get("worry") or _float((ctx.get("emotion") or {}).get("neg"), 0) >= 0.28
                or roll < 0.18):
            _reaction(st, now, "basket", "篮子", "探出头", "小黄鸭", 150)
            return "home_act", HL.pick(
                "act_sit_peek", ctx, st, rng,
                fallback="主人到缸边坐下，你从篮子里探出头")
        if roll < 0.5:
            _reaction(st, now, "glass", "窗边", "看主人", "小黄鸭", 150)
            return "home_act", HL.pick(
                "act_sit_duck", ctx, st, rng,
                fallback="主人在缸边坐下，你带着小黄鸭游到玻璃前")
        _reaction(st, now, "glass", "窗边", "看主人", None, 180)
        return "home_act", HL.pick(
            "act_sit", ctx, st, rng,
            fallback="主人到缸边坐下了，你游到玻璃前看了看")
    if action == "feed":
        if ctx["belly"] >= 85:
            _reaction(st, now, "swim", "水里", "不吃", None, 90)
            return "home_decline", HL.pick(
                "act_feed_refuse", ctx, st, rng,
                fallback="主人又递小饼干，你摇摇头，把头别过去")
        _feed_satiety(now)
        _reaction(st, now, "swim", "水里", "吃饼干", None, 90)
        return "home_feed", HL.pick(
            "act_feed_ok", ctx, st, rng,
            fallback="主人喂了小饼干，你一口就吃掉了")
    if action == "light":
        turn_on = not st.get("lamp", True)
        st["lamp"] = turn_on
        if turn_on:
            return "home_act", HL.pick(
                "act_light_on", ctx, st, rng,
                fallback="灯亮了，缸里一下子清楚起来")
        scared = bool(st.get("worry")) or ctx["lonely"] >= 65
        if scared and st.get("place") != "浴盆":
            _reaction(st, now, "basket", "篮子", "躲着", "小黄鸭", 180)
            return "home_act", HL.pick(
                "act_light_off_scared", ctx, st, rng,
                fallback="灯一关，你缩进篮子里，只露出一点尾巴")
        return "home_act", HL.pick(
            "act_light_off", ctx, st, rng,
            fallback="灯一关，屋里暗下来，你安静地待在原处")
    if action == "bath":
        st["place"] = "浴盆"
        st["doing"] = "拍水"
        st["activity_key"] = "bath"
        st["do_until"] = now + 6 * 60
        if meta is not None:
            meta.update({"fact": "bath", "forced": False, "her_stance": "accept"})
        return "home_bath", HL.pick(
            "act_bath", ctx, st, rng,
            fallback="主人给浴盆放了水，你开心地游进去拍水")
    if action == "toy":
        duck = st["toys"].get("duck") or {}
        duck["place"] = "篮子边"
        st["toys"]["duck"] = duck
        if _pester_bump(st, now):
            return "home_avoid", "主人又动了动玩具，" + _apply_avoid(st, now, rng, ctx)
        _reaction(st, now, "swim", "水里", "找玩具", None, 150)
        return "home_act", HL.pick(
            "act_toy", ctx, st, rng,
            fallback="主人动了动缸里的玩具，你游过去看")
    if action == "poke":
        if st.get("place") == "篮子":
            _reaction(st, now, "basket", "篮子", "探出头", "小黄鸭", 90)
            return "home_act", HL.pick(
                "act_poke_peek", ctx, st, rng,
                fallback="主人戳了戳，你从篮子里探出半个脑袋")
        _reaction(st, now, "glass", "窗边", "看主人", None, 90)
        return "home_act", HL.pick(
            "act_poke", ctx, st, rng,
            fallback="主人隔着玻璃戳了戳，你扭过头看那只手指")
    if action == "pet":
        _reaction(st, now, "glass", "窗边", "看主人", None, 120)
        return "home_act", HL.pick(
            "act_pet", ctx, st, rng,
            fallback="主人伸手摸了摸你，你凑近玻璃贴着")
    if action == "bubble":
        _played(st, action, now)
        _reaction(st, now, "bubble", "水里", "吹泡泡", "小黄鸭", 300)
        return "home_act", HL.pick(
            "act_bubble", ctx, st, rng,
            fallback="主人吹起一串泡泡，你游上去跟着吹")
    if action == "peekaboo":
        _played(st, action, now)
        _reaction(st, now, "hide", "篮子", "藏猫猫", None, 120)
        return "home_act", HL.pick(
            "act_peekaboo_hide", ctx, st, rng,
            fallback="主人想玩躲猫猫，你赶紧钻进篮子藏起来")
    if action == "sing":
        _played(st, action, now)
        _reaction(st, now, "sing", "水里", "哼歌", None, 180)
        return "home_act", HL.pick(
            "act_sing_join", ctx, st, rng,
            fallback="主人哼起歌，你晃着尾巴跟上")
    if action == "tickle":
        _played(st, action, now)
        _reaction(st, now, "spin", "水里", "笑得打滚", None, 120)
        return "home_act", HL.pick(
            "act_tickle", ctx, st, rng,
            fallback="主人伸手挠痒痒，你忍不住笑，在水里打滚")
    _reaction(st, now, "glass", "窗边", "看主人", None, 120)
    return "home_act", HL.pick(
        "act_look", ctx, st, rng,
        fallback="主人到缸边看了看，你游到玻璃前抬起头")


def _act_asleep(st, ctx, now, action, rng):
    """睡着时身体优先：叫不醒就是叫不醒，但门口的饼干会留着。"""
    if action == "sit":
        return "home_quiet", HL.pick(
            "act_sit_sleep", ctx, st, rng, fallback="主人到缸边坐下了，你睡得沉，没醒")
    if action == "feed":
        st["food_for_her"] = {"at": now, "status": "pending"}
        return "home_quiet", HL.pick(
            "act_feed_sleep", ctx, st, rng, fallback="主人放下小饼干，你睡得很沉，没醒")
    if action == "light":
        turn_on = not st.get("lamp", True)
        st["lamp"] = turn_on
        if turn_on:
            return "home_quiet", HL.pick(
                "act_light_sleep", ctx, st, rng, fallback="灯亮了一下，你睡得沉，没醒")
        return "home_quiet", HL.pick(
            "act_light_off_sleep", ctx, st, rng, fallback="灯关了，屋里暗下来，你睡得更沉")
    if action == "bath":
        return "home_quiet", HL.pick(
            "act_bath_sleep", ctx, st, rng, fallback="主人放了洗澡水，你睡得很沉，没醒")
    if action == "toy":
        return "home_quiet", "主人动了动玩具，你睡得沉，没醒"
    if action == "poke":
        return "home_quiet", "主人戳了戳你，你睡得沉，没醒"
    if action == "pet":
        return "home_quiet", "主人摸了摸你，你睡得沉，没醒"
    if action == "bubble":
        return "home_quiet", HL.pick(
            "act_bubble_sleep", ctx, st, rng, fallback="主人吹起泡泡，你睡得沉，没醒")
    if action == "peekaboo":
        return "home_quiet", HL.pick(
            "act_peekaboo_sleep", ctx, st, rng, fallback="主人叫你玩躲猫猫，你睡得沉，没醒")
    if action == "sing":
        return "home_quiet", HL.pick(
            "act_sing_sleep", ctx, st, rng, fallback="主人哼起歌，你睡得很香")
    if action == "tickle":
        return "home_quiet", HL.pick(
            "act_tickle_sleep", ctx, st, rng, fallback="主人的手伸过来，你缩了缩，没醒")
    return "home_quiet", "主人到缸边看了看，你睡得正香"


def _act_by_her(st, ctx, now, action, dec, rng, meta=None):
    """按她自己的选择落状态：她的 do 决定效果，旁白始终用事情本身的句子。"""
    do = str(dec.get("do") or "")
    line = str(dec.get("line") or "")

    def say(pool, fallback):
        return HL.pick(pool, ctx, st, rng, fallback=fallback)

    if action == "sit":
        st.setdefault("door", {})["master_sat_at"] = now
        if do == "come":
            _reaction(st, now, "glass", "窗边", "看主人", None, 150)
            return "home_act", say("act_sit", "主人在缸边坐下，你游到玻璃前看着他")
        if do == "peek":
            _reaction(st, now, "basket", "篮子", "探出头", "小黄鸭", 150)
            return "home_act", say("act_sit_peek", "主人到缸边坐下，你从篮子里探出头")
        if do == "hide":
            return "home_avoid", _apply_avoid(st, now, rng, ctx)
        if do == "ignore":
            return "home_quiet", say("act_sit_ignore", "主人坐下了，你继续忙自己的")
        return None
    if action == "feed":
        if do == "accept":
            _feed_satiety(now)
            _reaction(st, now, "swim", "水里", "吃饼干", None, 90)
            return "home_feed", say("act_feed_ok", "主人喂了小饼干，你一口就吃掉了")
        if do == "refuse":
            _reaction(st, now, "swim", "水里", "不吃", None, 90)
            return "home_decline", say(
                "act_feed_refuse", "主人递来小饼干，你摇摇头，把头别过去")
        if do == "ignore":
            return "home_quiet", say("act_feed_ignore", "主人把小饼干放下，你先没理会")
        return None
    if action == "bath":
        if do == "accept":
            if bath_line_refuses(line):
                # 嘴上在拒绝、却被主人抱进了浴盆：落成“被主人洗了澡”的事实（不是她开心游进去的）
                st["place"] = "浴盆"
                st["doing"] = "洗澡"
                st["activity_key"] = "bath"
                st["do_until"] = now + 6 * 60
                if meta is not None:
                    meta.update({"fact": "bath", "forced": True, "her_stance": "refuse"})
                return "home_bath", "主人把你抱进浴盆，给你洗了澡"
            st["place"] = "浴盆"
            st["doing"] = "拍水"
            st["activity_key"] = "bath"
            st["do_until"] = now + 6 * 60
            if meta is not None:
                meta.update({"fact": "bath", "forced": False, "her_stance": "accept"})
            return "home_bath", say("act_bath", "主人给浴盆放了水，你开心地游进去拍水")
        if do == "refuse":
            return "home_decline", say(
                "act_bath_refuse", "主人放好了洗澡水，你摇摇头，往后退了退")
        if do == "ignore":
            return "home_quiet", say("act_bath_ignore", "洗澡水放好了，你先没过去")
        return None
    if action == "light":
        turn_on = not st.get("lamp", True)
        st["lamp"] = turn_on
        if do == "hide":
            return "home_avoid", _apply_avoid(st, now, rng, ctx)
        if do == "calm":
            key = "act_light_on" if turn_on else "act_light_off"
            return "home_act", say(key, "灯变了，你眨了眨眼，待着没动")
        return None
    if action == "toy":
        duck = st["toys"].get("duck") or {}
        duck["place"] = "篮子边"
        st["toys"]["duck"] = duck
        if do == "play":
            _reaction(st, now, "swim", "水里", "找玩具", None, 150)
            return "home_act", say("act_toy", "主人动了动玩具，你游过去看")
        if do == "hide":
            return "home_avoid", _apply_avoid(st, now, rng, ctx)
        if do == "ignore":
            return "home_quiet", say("act_toy_ignore", "主人动了动玩具，你只是看了看")
        return None
    if action == "look":
        if do == "come":
            _reaction(st, now, "glass", "窗边", "看主人", None, 120)
            return "home_act", say("act_look", "主人到缸边看了看，你游到玻璃前抬起头")
        if do == "ignore":
            return "home_quiet", say("act_look_ignore", "主人凑过来看你，你还在忙自己的")
        return None
    if action == "poke":
        if do == "look":
            _reaction(st, now, "glass", "窗边", "看主人", None, 90)
            return "home_act", say(
                "act_poke", "主人戳了戳，你扭过头看那只手指")
        if do == "ignore":
            return "home_quiet", say(
                "act_poke_ignore", "主人戳了戳，你还在忙自己的")
        if do == "hide":
            return "home_avoid", _apply_avoid(st, now, rng, ctx)
        return None
    if action == "pet":
        if do in ("nuzzle", "happy"):
            _reaction(st, now, "glass", "窗边", "看主人", None, 120)
            return "home_act", say(
                "act_pet", "主人伸手摸了摸你，你凑近玻璃贴着")
        if do == "dodge":
            return "home_quiet", say(
                "act_pet_dodge", "主人的手刚过来，你往旁边游开了一点")
        return None
    if action == "bubble":
        if do == "join":
            _played(st, action, now)
            _reaction(st, now, "bubble", "水里", "吹泡泡", "小黄鸭", 300)
            return "home_act", say(
                "act_bubble", "主人吹起一串泡泡，你游上去跟着吹")
        if do == "watch":
            _played(st, action, now)
            _reaction(st, now, "bubble", "水里", "看泡泡", "小黄鸭", 120)
            return "home_act", say(
                "act_bubble_watch", "主人吹起泡泡，你停在水里看它们往上飘")
        if do == "ignore":
            return "home_quiet", say(
                "act_bubble_ignore", "主人吹起泡泡，你还在忙自己的")
        return None
    if action == "peekaboo":
        if do == "hide":
            _played(st, action, now)
            _reaction(st, now, "hide", "篮子", "藏猫猫", None, 120)
            return "home_act", say(
                "act_peekaboo_hide", "主人喊你玩躲猫猫，你赶紧钻进篮子藏起来")
        if do == "peek":
            _played(st, action, now)
            _reaction(st, now, "peek", "篮子", "探出头", "小黄鸭", 90)
            return "home_act", say(
                "act_peekaboo_peek", "你从篮子边探出半个脑袋，往主人那边看")
        if do == "ignore":
            return "home_quiet", say(
                "act_peekaboo_ignore", "主人想玩躲猫猫，你还想忙自己的")
        return None
    if action == "sing":
        if do == "join":
            _played(st, action, now)
            _reaction(st, now, "sing", "水里", "哼歌", None, 180)
            return "home_act", say(
                "act_sing_join", "主人哼起歌，你晃着尾巴跟着哼")
        if do == "listen":
            _played(st, action, now)
            _reaction(st, now, "sing", "水里", "听歌", None, 90)
            return "home_act", say(
                "act_sing_listen", "主人哼起歌，你游近一点听着")
        if do == "ignore":
            return "home_quiet", say(
                "act_sing_ignore", "主人哼起歌，你还在忙自己的")
        return None
    if action == "tickle":
        if do == "laugh":
            _played(st, action, now)
            _reaction(st, now, "spin", "水里", "笑得打滚", None, 120)
            return "home_act", say(
                "act_tickle", "主人伸手挠痒痒，你忍不住笑，在水里打滚")
        if do == "dodge":
            _played(st, action, now)
            _reaction(st, now, "swim", "水里", "游开", None, 90)
            return "home_quiet", say(
                "act_tickle_dodge", "主人伸手挠痒痒，你扭着往旁边游开")
        return None
    return None


def _similar_say(a, b):
    def bg(s):
        s = re.sub(r"[\s，。！？、；：…～~“”\"'（）()!?,]+", "", s or "")
        return {s[i:i + 2] for i in range(len(s) - 1)}
    x, y = bg(a), bg(b)
    return bool(x and y) and len(x & y) / len(x | y) >= 0.5


def _say_event(st, ctx, now, said, dry=False):
    """她自己想跟主人说的话：先落成家里的事件，主人不在缸边就排队等发出去。"""
    said = sanitize_her_line(said)
    if not said:
        return None
    text = said.strip("“”\"")
    try:
        rows = L.read("events", day_key(now - 86400)) + L.read("events", day_key(now))
        saids = [str(r.get("verbatim") or "").strip("“”\"") for r in rows
                 if r.get("channel") == "home" and r.get("op") == "home_voice"
                 and r.get("her") == "say"]
    except Exception:
        saids = []
    if any(_similar_say(text, x) for x in saids[-3:]):
        log("say skip (similar): %s" % text)
        return None
    if not dry and not (ctx.get("master_here") or ctx.get("master_recent")):
        try:
            write_json(SAY_PENDING, {"text": text, "at": now})
        except Exception as e:
            log("say pending fail: %s" % e)
    return _event(st, now, bucket_key(now), "home_voice", said, who="小鲸",
                  event_id="say-%d" % int(now * 1000), extra={"her": "say"})


def _consume_inbox(st, ctx, now, dry=False):
    events = []
    if not os.path.isdir(INBOX):
        return events
    names = sorted(n for n in os.listdir(INBOX) if n.endswith(".json"))
    has_master = False
    for name in names:
        path = os.path.join(INBOX, name)
        data = read_json(path, None)
        if isinstance(data, dict):
            data.setdefault("id", name[:-5])
        if isinstance(data, dict) and data.get("kind") == "say":
            ev = _say_event(st, ctx, now, data.get("line"), dry=dry)
            if ev:
                events.append(ev)
            _done(path, name, dry)
            continue
        if isinstance(data, dict) and data.get("kind") == "intent":
            # 她自己想好的下一步：先存着，等她手头的事做完再落。
            do = str(data.get("do") or "")
            if do:
                st["intent"] = {"do": do, "line": str(data.get("line") or "")[:80],
                                "at": now}
            said = data.get("say")
            if isinstance(said, str) and said.strip():
                ev = _say_event(st, ctx, now, said, dry=dry)
                if ev:
                    events.append(ev)
            _done(path, name, dry)
            continue
        has_master = True
        meta = {}
        try:
            out = _act_apply(st, ctx, now, data, meta=meta) if isinstance(data, dict) else None
        except Exception as e:
            log("act %s fail: %s" % (name, e))
            out = None
        if out:
            op, verb = out
            uid = str(data.get("id") or name[:-5])
            extra = None
            dec = data.get("decision")
            if isinstance(dec, dict) and dec.get("do"):
                extra = {"her": str(dec.get("do"))}
                said = sanitize_her_line(dec.get("line"))
                if said:
                    extra["her_line"] = said
            act_name = str(data.get("action") or "")
            if act_name:
                extra = extra or {}
                extra["act"] = act_name
            if meta:
                extra = extra or {}
                extra.update(meta)
            events.append(_event(st, now, "act-" + uid, op, verb, who="他",
                                 event_id="act-" + uid, extra=extra))
        _done(path, name, dry)
    if has_master and not dry:
        mark_master(now)
    if events:
        # 喂饭/洗澡刚改了肚子和状态：后面的选活动要用新数
        ctx.update(read_context(now))
    return events


def _done(path, name, dry=False):
    if dry:
        return
    try:
        os.makedirs(DONE_DIR, exist_ok=True)
        os.replace(path, os.path.join(DONE_DIR, name))
    except Exception:
        try:
            os.remove(path)
        except Exception:
            pass


def _has_inbox():
    try:
        with os.scandir(INBOX) as it:
            return any(e.name.endswith(".json") for e in it)
    except OSError:
        return False


def _write_day_cache(now, dry=False):
    if dry:
        return
    day = day_key(now)
    data = build_day(day, write=False)
    write_json(os.path.join(DAY_DIR, day + ".json"), data)


def _sleep_transition(st, ctx, now, bucket, dry=False):
    scared = bool(st.get("worry")) or ctx["lonely"] >= 65
    plan = _sleep_plan(ctx)
    verb, _trace = _apply_plan(st, plan, ctx, now, _rng(bucket), dry=dry)
    if st.get("lamp", True):
        lamp_rng = _rng(bucket + "-lamp")
        if scared:
            verb = HL.pick("sleep_lamp_kept", ctx, st, lamp_rng,
                           fallback="困了，灯留着，缩进被窝")
        else:
            st["lamp"] = False
            verb = HL.pick("sleep_lamp_off", ctx, st, lamp_rng,
                           fallback="困了，顺手把灯按暗，缩进被窝")
    st["worry"] = None
    return [_event(st, now, bucket, "home_sleep", verb)]


def _wake_transition(st, ctx, now, bucket, dry=False):
    wake_verb = HL.pick("wake", ctx, st, _rng(bucket + "-wake"),
                        fallback="醒了，从被窝里探出头")
    if not st.get("lamp", True) and 6 <= ctx["hour"] < 19:
        st["lamp"] = True
        wake_verb = HL.pick("wake_lamp_on", ctx, st, _rng(bucket + "-wake-lamp"),
                            fallback="醒了，顺手把灯按亮，从被窝里探出头")
    events = [_event(st, now, bucket, "home_wake", wake_verb)]
    food = st.get("food_for_her")
    if isinstance(food, dict) and food.get("status") == "pending":
        food["status"] = "eaten"
        food["eaten_at"] = now
        st["food_for_her"] = food
        _feed_satiety(now, gain=25)
        _reaction(st, now, "door", "门口", "吃饼干", None, 120)
        events.append(_event(st, now, bucket, "home_feed",
                             HL.pick("act_food_found", ctx, st,
                                     _rng(bucket + "-food"),
                                     fallback="醒了，先去门口把小饼干吃掉了")))
    else:
        # 醒来先给她自己留两三分钟：她刚醒想干嘛由 chat_server 问她，
        # 决定没赶上/模型没回就落这里发发呆，下一拍再落库里的选项。
        plan = None
        it = st.get("intent")
        if isinstance(it, dict) and now - _float(it.get("at"), 0) <= 10 * 60:
            plan = _next_plan(st, ctx, now, bucket)
        if plan is None:
            plan = dict(key="wake", place="水里", doing="刚睡醒发呆", holding=None,
                        mins=(2, 3), op="home_act",
                        verb="揉揉眼睛醒透了，浮在水里发会儿呆")
        verb, trace = _apply_plan(st, plan, ctx, now, _rng(bucket), dry=dry)
        extra = {"trace": trace} if trace else None
        if trace:
            extra["trace_url"] = _trace_url(trace)
        if plan.get("her_do"):
            extra = dict(extra or {})
            extra["her"] = plan["her_do"]
            said = sanitize_her_line(plan.get("her_line"))
            if said:
                extra["her_line"] = said
        events.append(_event(st, now, bucket, plan["op"], verb, extra=extra,
                             salt=plan.get("her_do") or ""))
    return events


def _chat_commit(st, now, events=None):
    """对话改了她的状态：和正常一拍一样收尾，页面下一次轮询就能换图。"""
    events = events or []
    if events:
        st["last_event_id"] = events[-1].get("event_id") or st.get("last_event_id")
        st["last_op"] = events[-1].get("op") or st.get("last_op")
        st["last_changed"] = now
        st["last_text"] = events[-1].get("verbatim") or st.get("last_text")
        st["last_her_line"] = str(events[-1].get("her_line") or "")
        seen_texts = [str(e.get("verbatim") or "") for e in events if e.get("verbatim")]
        if seen_texts:
            recent = list(st.get("recent_texts") or [])
            for t in seen_texts:
                if t not in recent:
                    recent.append(t)
            st["recent_texts"] = recent[-8:]
        _append_events(events)
    _expire_door(st, now)
    st["updated_at"] = now
    st["last_tick"] = now
    write_json(STATE, st)
    write_json(HEARTBEAT, {"pid": os.getpid(), "at": now, "last_tick": now,
                           "last_event_id": st.get("last_event_id"),
                           "place": st.get("place"), "doing": st.get("doing")})
    try:
        _write_day_cache(now)
    except Exception as e:
        log("day cache fail: %s" % e)


def sync_chat_sleep(now=None):
    """对话里她睡着了：马上落到被窝/关灯，不等到下一拍。"""
    now = time.time() if now is None else now
    if not enabled():
        return False
    try:
        ctx = read_context(now)
        st = load_state(now)
        if st.get("place") == "被窝" and st.get("doing") == "睡觉":
            return False
        events = _sleep_transition(st, ctx, now, bucket_key(now))
        _chat_commit(st, now, events)
        return True
    except Exception as e:
        log("chat sleep sync fail: %s" % e)
        return False


def sync_chat_wake(now=None):
    """对话把她叫醒：马上从被窝出来，图片跟着变。"""
    now = time.time() if now is None else now
    if not enabled():
        return False
    try:
        ctx = read_context(now)
        st = load_state(now)
        if not (st.get("place") == "被窝" and st.get("doing") == "睡觉"):
            return False
        events = _wake_transition(st, ctx, now, bucket_key(now))
        _chat_commit(st, now, events)
        return True
    except Exception as e:
        log("chat wake sync fail: %s" % e)
        return False


def sync_chat_feed(now=None, verb=""):
    """对话里主人喂了她：马上落成在吃东西的样子，图片跟着换。"""
    now = time.time() if now is None else now
    if not enabled():
        return False
    try:
        ctx = read_context(now)
        if ctx.get("asleep"):
            return False
        st = load_state(now)
        line = str(verb or "").strip() or "主人喂你吃大白饭，你开心地吃起来"
        _reaction(st, now, "swim", "水里", "吃大白饭", None, 90)
        st["last_op"] = "home_feed"
        st["last_changed"] = now
        st["last_text"] = line
        st["last_her_line"] = ""
        recent = list(st.get("recent_texts") or [])
        if line not in recent:
            recent.append(line)
        st["recent_texts"] = recent[-8:]
        _chat_commit(st, now, [])
        return True
    except Exception as e:
        log("chat feed sync fail: %s" % e)
        return False


def chat_draw_state(now=None, verb="", trace_url=""):
    """对话里她动笔画画：把此刻换成画画的样子（账本事件由 drawing.draw_now 记）。"""
    now = time.time() if now is None else now
    if not enabled():
        return False
    try:
        if read_context(now).get("asleep"):
            return False
        st = load_state(now)
        line = str(verb or "").strip() or "你趴在纸上涂涂画画"
        _reaction(st, now, "draw", "水里", "画画", "蜡笔", 150)
        st["last_draw_at"] = now
        st["last_op"] = "home_draw"
        st["last_changed"] = now
        st["last_text"] = line
        st["last_her_line"] = ""
        recent = list(st.get("recent_texts") or [])
        if line not in recent:
            recent.append(line)
        st["recent_texts"] = recent[-8:]
        _chat_commit(st, now, [])
        return True
    except Exception as e:
        log("chat draw sync fail: %s" % e)
        return False


def tick_once(dry=False, now=None):
    now = time.time() if now is None else now
    if not enabled():
        print("home disabled")
        return {"status": "disabled"}
    ctx = read_context(now)
    st = load_state(now)
    bucket = bucket_key(now)
    events = []
    changed = False
    verb = ""

    inbox_events = _consume_inbox(st, ctx, now, dry=dry)
    if inbox_events:
        events.extend(inbox_events)
        changed = True
        verb = inbox_events[-1].get("verbatim") or ""

    greet = _greet_if_needed(st, ctx, now, _rng(bucket + "-greet"))
    if greet:
        events.append(_event(st, now, bucket, "home_greet", greet))
        if not verb:
            verb = greet
        changed = True

    if ctx["asleep"]:
        if st.get("place") != "被窝" or st.get("doing") != "睡觉":
            events.extend(_sleep_transition(st, ctx, now, bucket, dry=dry))
            changed = True
        elif now >= _float(st.get("do_until"), 0) + 30 * 60:
            st["do_until"] = now + 30 * 60
    elif st.get("place") == "被窝" and st.get("doing") == "睡觉":
        changed = True
        events.extend(_wake_transition(st, ctx, now, bucket, dry=dry))
    elif now >= _float(st.get("do_until"), 0) or not st.get("last_text"):
        plan = _next_plan(st, ctx, now, bucket)
        if plan is not None:
            rng = _rng(bucket)
            verb, trace = _apply_plan(st, plan, ctx, now, rng, dry=dry)
            if ctx["belly"] < 38 and plan["key"] in ("dig", "find"):
                st["worry"] = "肚子空空的"
            elif ctx["belly"] >= 55 and st.get("worry") == "肚子空空的":
                st["worry"] = None
            extra = {"trace": trace} if trace else None
            if trace:
                extra["trace_url"] = _trace_url(trace)
            if plan.get("her_do"):
                extra = dict(extra or {})
                extra["her"] = plan["her_do"]
                said = sanitize_her_line(plan.get("her_line"))
                if said:
                    extra["her_line"] = said
            events.append(_event(st, now, bucket, plan["op"], verb, extra=extra,
                                 salt=plan.get("her_do") or ""))
            changed = True

    seen = _see_note(st, ctx, now, _rng(bucket + "-note"))
    if seen:
        events.append(_event(st, now, bucket, "home_note_seen", seen, who="小鲸"))
        changed = True
        verb = seen

    if st.get("door", {}).get("trace_for_master") and ctx["master_here"]:
        tr = st["door"]["trace_for_master"]
        if isinstance(tr, dict) and not tr.get("seen_at"):
            tr["seen_at"] = now
            st["door"]["trace_for_master"] = tr
            events.append(_event(st, now, bucket, "home_trace_seen", "主人看见了你推到门口的蓝石头", who="他"))
            changed = True

    if changed or events:
        if events:
            st["last_event_id"] = events[-1].get("event_id") or st.get("last_event_id")
            st["last_op"] = events[-1].get("op") or st.get("last_op")
            st["last_changed"] = now
            st["last_text"] = events[-1].get("verbatim") or st.get("last_text")
            st["last_her_line"] = str(events[-1].get("her_line") or "")
            seen_texts = [str(e.get("verbatim") or "") for e in events if e.get("verbatim")]
            if seen_texts:
                recent = list(st.get("recent_texts") or [])
                for t in seen_texts:
                    if t not in recent:
                        recent.append(t)
                st["recent_texts"] = recent[-8:]
        _append_events(events, dry=dry)

    _expire_door(st, now)
    pester = st.get("pester")
    if isinstance(pester, dict) and now - _float(pester.get("at"), 0) > 10 * 60:
        st.pop("pester", None)
    intent = st.get("intent")
    if isinstance(intent, dict) and now - _float(intent.get("at"), 0) > 10 * 60:
        st.pop("intent", None)
    st["updated_at"] = now
    st["last_tick"] = now
    if not dry:
        write_json(STATE, st)
        write_json(HEARTBEAT, {"pid": os.getpid(), "at": now, "last_tick": now,
                               "last_event_id": st.get("last_event_id"),
                               "place": st.get("place"), "doing": st.get("doing")})
        try:
            _write_day_cache(now)
        except Exception as e:
            log("day cache fail: %s" % e)
    out = {"status": "dry" if dry else "ok", "changed": changed,
           "event": events[-1].get("verbatim") if events else "",
           "place": st.get("place"), "doing": st.get("doing"),
           "state": st}
    print(json.dumps(out, ensure_ascii=False))
    return out


HIGHLIGHT_OPS = ("home_play", "home_draw", "home_collect", "home_observe",
                 "home_explore", "home_wait", "home_note", "home_note_seen",
                 "home_feed", "home_bath", "home_greet", "home_trace_seen",
                 "home_voice", "home_wake", "home_ask", "home_fact")


def highlights(now=None, limit=5):
    """今天真实发生、值得带进日记/主动消息的家事。"""
    now = time.time() if now is None else now
    try:
        rows = [r for r in L.read("events", day_key(now)) if r.get("channel") == "home"]
    except Exception:
        return []
    rows = [r for r in rows if r.get("op") in HIGHLIGHT_OPS and (r.get("verbatim") or "").strip()]
    rows.sort(key=lambda r: _float(r.get("at"), 0))
    out = []
    for r in rows[-limit:]:
        trace = r.get("trace_url") or ""
        out.append({
            "at": _float(r.get("at"), 0),
            "time": time.strftime("%H:%M", time.localtime(_float(r.get("at"), 0))),
            "op": r.get("op") or "",
            "text": r.get("verbatim") or "",
            "trace": trace,
        })
    return out


def build_day(day=None, write=False):
    day = day or day_key()
    try:
        datetime.datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        raise ValueError("bad day")
    rows = [r for r in L.read("events", day) if r.get("channel") == "home"]
    rows.sort(key=lambda r: _float(r.get("at"), 0))
    items = []
    for r in rows:
        trace = r.get("trace_url") or ""
        items.append({
            "at": _float(r.get("at"), 0),
            "time": time.strftime("%H:%M", time.localtime(_float(r.get("at"), 0))),
            "op": r.get("op") or "",
            "who": r.get("who") or "",
            "text": page_text(r.get("verbatim"), r.get("op")),
            "line": sanitize_her_line(r.get("her_line")),
            "place": r.get("place") or "",
            "doing": r.get("doing") or "",
            "trace": trace,
            "trace_kind": trace.rsplit(".", 1)[-1] if trace else "",
        })
    notable_ops = ("home_draw", "home_collect", "home_observe", "home_play",
                   "home_explore", "home_note", "home_greet", "home_bath",
                   "home_voice", "home_ask", "home_fact")
    for_you = None
    for x in reversed(items):
        if x["trace"] or x["op"] in ("home_note", "home_note_seen", "home_trace_seen"):
            for_you = x
            break
    notable = [x for x in items if x["op"] in notable_ops and x["text"]
               and not (for_you and x["at"] == for_you["at"] and x["op"] == for_you["op"])]
    different = None
    if notable:
        different = dict(notable[-1], notable=True)
    elif items:
        different = dict(items[-1], notable=False)
    data = {
        "day": day,
        "generated_at": time.time(),
        "count": len(items),
        "cards": {
            "different": different,
            "for_you": for_you,
        },
        "items": items[-80:],
    }
    if write:
        write_json(os.path.join(DAY_DIR, day + ".json"), data)
    return data


def day_data(day=None, write=False):
    day = day or day_key()
    path = os.path.join(DAY_DIR, day + ".json")
    if not write and os.path.exists(path):
        try:
            d = read_json(path, None)
            if isinstance(d, dict) and d.get("day") == day:
                return d
        except Exception:
            pass
    return build_day(day, write=write)


def art_version():
    """美术文件最新改动时间（秒），页面据此自动刷新，避免长开页面看到旧图。"""
    try:
        return int(max(os.path.getmtime(os.path.join(ART_DIR, n))
                       for n in os.listdir(ART_DIR)))
    except (OSError, ValueError):
        return 0


def state_payload(now=None):
    now = time.time() if now is None else now
    st = read_json(STATE, None)
    if not _valid_state(st):
        st = default_state(now)
        st["ready"] = False
    else:
        st = dict(st)
        st["ready"] = True
        _expire_door(st, now)
    st["server_now"] = now
    st["day"] = day_key(now)
    st["hour"] = time.localtime(now).tm_hour
    st["last_text_page"] = page_text(st.get("last_text"), st.get("last_op"))
    st.setdefault("last_her_line", "")
    st["art_version"] = art_version()
    return st


def play_exchanges(now=None, minutes=60, limit=3):
    """最近缸边一来一回：主人做了什么、她当时怎么回的。

    陪玩和单次互动的 her_line 都记在 home_act/home_quiet 事件上，
    但这些不是日记亮点；聊天和后续互动都要知道她自己回过什么，
    免得这边刚安静着，那边聊天里却说“我一直爱说话”。
    """
    now = time.time() if now is None else now
    lo = now - minutes * 60
    rows = []
    try:
        for i in range(2):
            day = time.strftime("%Y-%m-%d", time.localtime(now - i * 86400))
            for e in L.read("events", day):
                at = _float(e.get("at"), 0)
                if at < lo or at > now + 60:
                    continue
                if e.get("channel") != "home" or e.get("who") != "他":
                    continue
                her = sanitize_her_line(e.get("her_line"))
                verb = re.sub(r"^主人[：:]\s*", "",
                              str(e.get("verbatim") or "").strip())
                if not her or not verb:
                    continue
                rows.append((at, verb[:40], her[:40]))
    except Exception:
        return []
    rows.sort(key=lambda r: r[0])
    # 同一句回复往往被不同动作连着触发几次，留最后一次就够，别把重复句喂回去
    by_her = {}
    for at, verb, her in rows:
        by_her[her] = (at, verb, her)
    out = []
    for at, verb, her in sorted(by_her.values()):
        out.append({"at": at, "master": verb, "her": her,
                    "mins": max(0, int((now - at) / 60))})
    return out[-limit:]


def prompt_text(query="", now=None, with_recent=False):
    """给聊天的紧凑“此刻”。没发生的事不编；最近事件只在被问时给。

    另外固定带 1–2 件今天在家真发生过的事，当她的记忆用；
    不是行程播报，也不许照抄。
    """
    if not enabled():
        return ""
    now = time.time() if now is None else now
    st = read_json(STATE, None)
    if not _valid_state(st):
        return ""
    place = st.get("place") or "水里"
    doing = st.get("doing") or "发呆"
    holding = st.get("holding")
    lines = ["【此刻在家｜只当背景，不要当行程播报】",
             "- 你在%s，%s。" % (place, doing)]
    if holding:
        lines.append("- 你手里拿着%s。" % holding)
    shelf = [x for x in (st.get("shelf") or []) if isinstance(x, str)]
    if shelf:
        lines.append("- 架子上摆着：%s。" % "、".join(shelf[:4]))
    note = (st.get("door") or {}).get("note_for_her")
    if isinstance(note, dict) and note.get("status") == "pending":
        lines.append("- 门口有一张主人的便签，你还没看。")
    elif isinstance(note, dict) and note.get("status") == "seen":
        text = str(note.get("text") or "").strip()
        seen_at = _float(note.get("seen_at"), 0)
        if text and seen_at and now - seen_at <= 3 * 3600:
            lines.append("- 门口的便签你读过了，上面写着：『%s』。可以自然应一句，"
                         "别照原句背，也别每句都提。" % text[:80])
        else:
            lines.append("- 门口那张便签你看过了。")
    tr = (st.get("door") or {}).get("trace_for_master")
    if isinstance(tr, dict):
        seen = _float(tr.get("seen_at"), 0)
        at = _float(tr.get("at"), 0)
        if not seen and at and now - at <= 12 * 3600:
            lines.append("- 你%s，放在门口。" % (tr.get("text") or "留了东西"))
    if not st.get("lamp", True):
        lines.append("- 灯关着，屋里暗暗的。")
    try:
        mood_rows = [r for r in L.read("events", day_key(now))
                     if r.get("channel") == "home"
                     and r.get("op") in ("home_avoid", "home_decline")
                     and now - _float(r.get("at"), 0) <= 45 * 60
                     and (r.get("verbatim") or "").strip()]
        mood_rows.sort(key=lambda r: _float(r.get("at"), 0))
    except Exception:
        mood_rows = []
    if mood_rows:
        how = str(mood_rows[-1].get("verbatim") or "").strip("。")
        tail = ""
        lt = str(st.get("last_text") or "").strip("。")
        lh = str(st.get("last_her_line") or "").strip()
        if lt and now - _float(st.get("last_changed"), 0) <= 45 * 60:
            tail = "现在%s%s" % (lt, ("，" + lh) if lh else "")
        lines.append("- 刚才在缸边：%s。%s你此刻就是这样，主人问起就照实说"
                     "（不想动就说不想动，想被抱就说想被抱），别反着说、别否认刚才的自己。"
                     % (how, (tail + "。") if tail else ""))
    ex = play_exchanges(now, minutes=60, limit=2)
    if ex:
        lines.append("- 刚才在缸边你们一来一回，这些是你自己回的：聊天里别否认、"
                     "别说反，也别照原句重复：")
        for x in ex:
            lines.append("  %d 分钟前 主人：%s → 你：%s" % (
                x["mins"], x["master"], x["her"]))
    fl = fact_lines(now)
    if fl:
        lines.append("- 已经发生在你身上的事实（实际发生的事实，不是谁说的话，也不是你自己选的；"
                     "主人问起或正好相关时照实认，别否认、也别反着说）：")
        lines.extend("  " + x for x in fl)
    homes = [h for h in highlights(now, limit=8) if h.get("op") != "home_voice"][-2:]
    if homes and not with_recent:
        lines.append("- 今天在家发生过：%s。这些是你自己的记忆，主人问起或正好相关时说一件，"
                     "不要主动播报，也不要照原句念。" % "；".join(h.get("text") for h in homes))
    q = query or ""
    if re.search(r"(在干嘛|在做什么|做什么呢|忙什么|干什么|刚才|刚刚|家里|在家|画了|捡到|门口|不想动|为什么|怎么了|躲|藏|篮子)", q):
        last = st.get("last_text")
        if last and now - _float(st.get("last_changed"), 0) <= 3 * 3600:
            lines.append("- 刚才：%s。" % last)
    if with_recent:
        for h in highlights(now, limit=4):
            lines.append("- 今天%s：%s。" % (h.get("time"), h.get("text")))
    return "\n".join(lines)


def _align_sleep(now, seconds=TICK_SECONDS):
    return max(1.0, seconds - (now % seconds))


def main():
    if "--status" in sys.argv:
        st = load_state()
        print(json.dumps(st, ensure_ascii=False, indent=1))
        return 0
    if "--build-day" in sys.argv:
        print(json.dumps(build_day(write=True), ensure_ascii=False, indent=1))
        return 0
    dry = "--dry" in sys.argv
    once = "--once" in sys.argv or dry
    if once:
        tick_once(dry=dry)
        return 0
    lock = None
    try:
        lock = single_instance.acquire(os.path.join(ROOT, "session", "home.lock"))
    except OSError as e:
        log("another instance running: %s" % e)
        print("home_world already running")
        return 0
    log("home_world start pid=%d" % os.getpid())
    while True:
        if not enabled():
            log("home disabled; exit")
            break
        try:
            tick_once(dry=dry)
        except Exception as e:
            log("tick error: %s" % e)
        target = time.time() + _align_sleep(time.time())
        while enabled():
            left = target - time.time()
            if left <= 0:
                break
            time.sleep(min(1.5, max(0.2, left)))
            if not enabled() or time.time() >= target:
                break
            try:
                # 主人刚点了动作：不等到下一分钟，马上动一拍
                if _has_inbox():
                    tick_once(dry=dry)
            except Exception as e:
                log("act tick error: %s" % e)
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    try:
        sys.exit(main())
    except Exception:
        import traceback
        log("crash: " + traceback.format_exc().replace("\n", " | "))
        raise
