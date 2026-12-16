# -*- coding: utf-8 -*-
"""小鲸的当前场景：只记“这一小段在说什么”，给下一轮当背景。

只写 ping/scene.json；唯一写者是 brain.do_turn 结束前的一次 note()。
它不是长期记忆，也不替模型编摘要：只存最近的原话、上一句问过什么、隔了多久。
"""
import json
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "ping", "scene.json")

SCENE_TTL = 12 * 3600       # 超过半天，旧话题不再当“当前”
RECENT_GAP = 20 * 60        # 20 分钟内叫“刚才”
OPEN_TTL = 30 * 60          # 上一句问过的话，半小时内可轻轻再问
KEEP_TOPIC = 3              # 最多留三个说话人的小场景

BACKCHANNEL = {
    "嗯", "嗯嗯", "哦", "噢", "好", "好的", "好呀", "对", "对的", "是", "是的",
    "行", "可以", "知道了", "知道", "没事", "没有", "不要", "要", "在", "在呢",
    "哈哈", "哈哈哈", "嘿", "谢谢", "抱", "抱抱", "亲亲", "摸摸", "来", "去吧",
}
META = ("刚才", "上次", "之前", "那个", "说什么", "说到哪", "继续", "刚才说")
QUESTION_RE = re.compile(
    r"[?？]|吗|什么|怎么|为什么|哪(?:里|儿|个)?|谁|多少|几点|多久|是不是|好不好|要不要|"
    r"饿不饿|开心吗|在不在|有没有|能不能|可不可以"
)


def _read():
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _write(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def _clean(s):
    s = re.sub(r"^\s*(?:【手机】\s*)?[\[【]\s*(主人|陌生人)\s*[\]】]\s*", "", s or "")
    s = re.sub(r"^\[照片\]\s*", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _clip(s, n=40):
    return _clean(s)[:n].strip()


def _short(s):
    return _clean(s).strip("。！？!?～~…，,、 ") in BACKCHANNEL


def _meta(s):
    t = _clean(s)
    return any(k in t for k in META)


def _question(s):
    return bool(QUESTION_RE.search(s or ""))


def _entry(st, speaker):
    scenes = st.setdefault("scenes", {})
    e = scenes.get(speaker)
    if not isinstance(e, dict):
        e = {}
        scenes[speaker] = e
    return e


def note(speaker, user, reply, now=None, op="", sight=False):
    """一轮说完后调用。只记当前场景，不做长期记忆。"""
    now = now or time.time()
    st = _read()
    e = _entry(st, speaker)
    old_at = float(e.get("last_at") or 0)
    gap = now - old_at if old_at else 0.0
    u = _clean(user)

    # 上一句问过的话：主人（或对方）如果只是“嗯/好”，先留着；换了话题或放太久就清掉。
    open_at = float(e.get("open_q_at") or 0)
    if e.get("open_q") and (not _short(u) or gap > OPEN_TTL or not u
                            or (open_at and now - open_at > OPEN_TTL)):
        e["open_q"] = ""
        e["open_q_at"] = 0.0

    # 当前话题：短附和/追问“刚才”时保留旧话题；照片单独记；其他更新。
    if sight and not u:
        e["topic"] = "主人发来一张照片"
        e["topic_at"] = now
    elif u and not _short(u) and not _meta(u):
        e["topic"] = _clip(u, 40)
        e["topic_at"] = now
    elif u and not e.get("topic"):
        e["topic"] = _clip(u, 40)
        e["topic_at"] = now

    e["last_user"] = _clip(u, 60)
    e["last_reply"] = _clip(reply, 60)
    e["last_at"] = now
    e["last_speaker"] = speaker
    e["last_op"] = op
    e["turns"] = int(e.get("turns") or 0) + 1
    e["sight"] = bool(sight)
    if reply and _question(reply):
        e["open_q"] = _clip(reply, 50)
        e["open_q_at"] = now
    elif not _short(u):
        # 对方认真接话了，旧问题就算过去了；只是“嗯/好”则留着，下一轮还能轻轻再问。
        e["open_q"] = ""
        e["open_q_at"] = 0.0

    # 只保留最近的几个说话人，避免文件无限长。
    scenes = st.get("scenes") or {}
    if len(scenes) > KEEP_TOPIC:
        ranked = sorted(scenes.items(), key=lambda kv: float((kv[1] or {}).get("last_at") or 0),
                        reverse=True)
        st["scenes"] = dict(ranked[:KEEP_TOPIC])
    st["updated"] = now
    _write(st)
    return st["scenes"].get(speaker, {})


def prompt_text(speaker, now=None, current_user=""):
    """给下一轮 system prompt 的一小段背景。没把握返回空串。"""
    now = now or time.time()
    e = (_read().get("scenes") or {}).get(speaker) or {}
    if not e or not e.get("last_at"):
        return ""
    gap = now - float(e.get("last_at") or 0)
    if gap > SCENE_TTL:
        return ""
    who = "陌生人" if speaker == "陌生人" else "主人"
    lines = []
    topic = e.get("topic") or ""
    topic_at = float(e.get("topic_at") or 0)
    if topic and now - topic_at <= SCENE_TTL:
        when = "刚才" if gap <= RECENT_GAP else ("前面" if gap <= 2 * 3600 else "上次")
        lines.append("- %s你们在说：%s。" % (when, _clip(topic, 36)))
        lines.append("- 接着这个说，别突然换；%s已经换话题就跟着换，不要硬拉回来。" % who)
    open_q = e.get("open_q") or ""
    open_q_at = float(e.get("open_q_at") or 0)
    if open_q and open_q_at and now - open_q_at <= OPEN_TTL and _short(current_user):
        lines.append("- 你上一句问过：“%s”，还没答；可以轻轻再问一次，别追着问。" % _clip(open_q, 36))
    if not lines:
        return ""
    return "\n".join(lines)


def history_limit(speaker, now=None, default=3):
    """刚聊完的窗口稍宽，隔了很久只留最近一两轮，避免旧话压过眼前。"""
    now = now or time.time()
    e = (_read().get("scenes") or {}).get(speaker) or {}
    if not e.get("last_at"):
        return default
    gap = now - float(e.get("last_at") or 0)
    if gap <= 10 * 60:
        return 4
    if gap <= 60 * 60:
        return 3
    return 2


def show(now=None):
    now = now or time.time()
    st = _read()
    rows = []
    for name, e in (st.get("scenes") or {}).items():
        rows.append({
            "speaker": name,
            "gap_min": round((now - float(e.get("last_at") or 0)) / 60.0, 1),
            "topic": e.get("topic") or "",
            "open_q": e.get("open_q") or "",
            "turns": e.get("turns") or 0,
        })
    return rows


if __name__ == "__main__":
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    if "--reset" in sys.argv:
        _write({"updated": time.time(), "scenes": {}})
        print("scene reset")
    else:
        print(json.dumps(show(), ensure_ascii=False, indent=1))
