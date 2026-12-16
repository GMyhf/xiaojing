# -*- coding: utf-8 -*-
"""语义角色层（离线原型 2026-12-11）。

把一句话拆成若干命题：谁、对谁、做什么、肯定/否定、什么语气。
只覆盖日常核心谓词（要/不要、吃/喂、抱/摸、走），判不准就少给命题，
由旧规则兜底。视角：
- speaker="主人"：“我”=主人，“你”=小鲸；
- speaker="小鲸"：“我”=小鲸，“你”=主人。
"""
import re

PAREN_RE = re.compile(r"[（(][^）)]*[）)]")
CLAUSE_RE = re.compile(r"[^，,。！？!?；;\n]+")
NP_RE = re.compile(r"陌生人|主人|鲸鲸|小鲸|小鱼|宝宝|我|你|他|她")
BODY_RE = re.compile(r"头|尾巴|手|脸|背|肚子")

# 长词在前，避免“不要”只吃到“要”
WANT_RE = re.compile(r"不想要|不想|不要|想要|要|喜欢|(?<!可)爱|讨厌")
LEAVE_RE = re.compile(r"离开|出门|上班|上课|走了|走啦|走")
FEED_RE = re.compile(r"喂饭|喂|大白饭|白饭|米饭|饭饭|吃饭|吃|给饭|端饭|盛饭|拿饭")
TOUCH_RE = re.compile(r"抱抱|抱|摸摸|摸|亲亲|亲|贴贴|贴|拍拍|拍|戳戳|戳|蹭蹭|蹭|揉揉|揉")

PREDS = (("want", WANT_RE), ("leave", LEAVE_RE),
         ("feed", FEED_RE), ("touch", TOUCH_RE))
INHERENT = {"不想要": -1, "不想": -1, "不要": -1, "讨厌": -1,
            "要": 1, "想要": 1, "喜欢": 1, "爱": 1}
NEG_RE = re.compile(r"不是|不会|不想|不|没|别|未")
Q_RE = re.compile(r"要不要|想不想|好不好|是不是|可不可以|能不能|吗|嘛|呢|"
                  r"(?<!这)(?<!那)(?<!什)么|[？?]")
COND_RE = re.compile(r"的话[^。！？]{0,12}就|再[^。！？]{0,12}就|如果|要是")
COMMENT_RE = re.compile(r"(?:也|还|这么|那么|就|都)[^。！？]{0,6}(?:高兴|开心|笑|快乐)")
IMPERATIVE_RE = re.compile(r"^(?:来|给|喂|吃|抱|摸|亲|贴|拍|戳|蹭|揉|别|不要|不)")

VERB_AFTER = "吃抱摸走笑说给喂拿亲贴拍戳蹭揉叫认喊"

# 单字谓词后面跟这些字时是别的词（走运、抱歉、拍照、蹭饭、吃亏），不算动作
SKIP_NEXT = {
    "touch": {"抱": "抱歉怨负团", "亲": "爱人",
              "摸": "鱼底清黑透", "拍": "照卖板档片摄",
              "贴": "纸吧图文", "戳": "穿破中", "蹭": "饭网车热",
              "揉": "面"},
    "leave": {"走": "运神势红漏私光样访廊道狗嘴调向近"},
    "feed": {"吃": "亏力惊醋香苦透紧瓜"},
}
# “吃”后面直接跟的是活物/人（吃掉小鲸、吃你一口）是逗着玩，不是喂饭
EAT_PLAY_RE = re.compile(r"吃(?:掉|了|过)?(?:小鲸|鲸鲸|小鱼|宝宝|你|我|他|她|主人|陌生人)")
FOOD_RE = re.compile(r"饭|粥|面|肉|菜|汤|糖|果|奶|蛋|饼|零食|点心|吃的")


def role_of(tok, speaker):
    if tok == "我":
        return speaker
    if tok == "你":
        return "主人" if speaker == "小鲸" else "小鲸"
    if tok in ("鲸鲸", "小鲸", "小鱼", "宝宝"):
        return "小鲸"
    if tok == "主人":
        return "主人"
    if tok == "陌生人":
        return "陌生人"
    return None


def _other(speaker):
    return "主人" if speaker == "小鲸" else "小鲸"


def _preds(clause):
    found = []
    for pred, rx in PREDS:
        for m in rx.finditer(clause):
            tok = m.group()
            if pred == "want" and tok.startswith("不"):
                nxt = clause[m.end():m.end() + 1]
                if nxt and nxt in VERB_AFTER:
                    # “不要吃/不想走”里的“不要”是状语，不是“想要”这个谓词
                    continue
            if pred == "want" and tok == "要":
                prev = clause[m.start() - 1:m.start()]
                nxt = clause[m.end():m.end() + 1]
                if prev == "不" or nxt == "不":
                    # “要不要”里的“要”是问句的一部分
                    continue
            if pred == "want" and any(a.start() <= m.start() < a.end() for a in
                                     re.finditer(r"喜不喜欢|喜不喜|爱不爱|要不要|想不想", clause)):
                continue
            if pred == "leave" and re.search(r"走之前|走前|临走|走的时候", clause):
                continue
            nxt = clause[m.end():m.end() + 1]
            prev = clause[m.start() - 1:m.start()]
            skip = SKIP_NEXT.get(pred, {}).get(tok)
            if skip and nxt and nxt in skip:
                continue
            if pred == "leave" and tok == "走" and (nxt == "饭" or prev in "抢拿端收没带"):
                continue
            if pred == "feed" and tok == "喂":
                if not (nxt and re.match(r"我|你|他|她|鲸|小|宝|饭|口", nxt)):
                    # “喂，你好”是招呼，不是喂饭
                    continue
            if pred == "feed" and tok == "吃" and not FOOD_RE.search(clause):
                rest = re.sub(r"^(?:掉|了|过)", "", clause[m.end():])
                if NP_RE.match(rest):
                    # “吃掉小鲸/吃你”是把人当食物逗着玩，不是喂饭
                    continue
            found.append((m.start(), m.end(), pred, tok))
    found.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    out = []
    for row in found:
        if out and row[0] < out[-1][1]:
            continue
        out.append(row)
    return out


def parse(text, speaker="主人"):
    """返回命题列表；看不清就不硬猜。"""
    text = PAREN_RE.sub("", text or "")
    q_punct = bool(re.search(r"[？?]", text))
    props = []
    for clause in CLAUSE_RE.findall(text):
        clause = clause.strip()
        if not clause:
            continue
        aside = "除了" in clause
        preds = _preds(clause)
        for idx, (start, end, pred, tok) in enumerate(preds):
            nxt = preds[idx + 1][0] if idx + 1 < len(preds) else len(clause)
            before = clause[:start]
            after = clause[end:nxt]
            pre_clean = re.sub(r"要不要|想不想|喜不喜欢", "", before)
            # 否定只辖到最近的动词为止：“不需要只喜欢”的“不”不否定“喜欢”
            pre_clean = re.split(r"需要|用|说|问|让|觉得|以为|就", pre_clean)[-1]
            pre_neg = NEG_RE.findall(pre_clean)
            pol = INHERENT.get(tok, 1)
            if len(pre_neg) % 2:
                pol = -pol
            correction = ("不是" in before and len(pre_neg) >= 2)
            double_neg = (len(pre_neg) >= 2
                          or (len(pre_neg) >= 1 and INHERENT.get(tok, 1) < 0))

            m = NP_RE.search(after)
            patient = role_of(m.group(), speaker) if m else None
            recv = re.search(r"(?:给|喂)(我|你|他|她|鲸鲸|小鲸|主人)$", before)
            passive = re.search(r"被(我|你|他|她|鲸鲸|小鲸|主人)$", before)
            if recv:
                patient = role_of(recv.group(1), speaker)
            if patient is None:
                if pred == "touch":
                    patient = "小鲸"
                elif pred == "feed":
                    patient = _other(speaker)
                elif pred == "leave":
                    patient = None

            nps = list(NP_RE.finditer(before))
            if passive:
                agent = role_of(passive.group(1), speaker)
            elif recv:
                agent = speaker
            elif nps:
                first = nps[0].group()
                vocative = (len(nps) == 1 and first in ("宝宝", "小鲸", "鲸鲸", "小鱼")
                            and pred == "touch" and not NP_RE.search(after))
                agent = speaker if vocative else role_of(first, speaker)
            elif pred == "want" and pol < 0 and patient == speaker:
                agent = _other(speaker)
            elif pred == "want" and pol < 0 and patient == _other(speaker):
                agent = speaker
            elif IMPERATIVE_RE.match(clause):
                agent = speaker
            else:
                agent = speaker if pred in ("feed", "leave", "touch") else None
            if (pred == "feed" and not recv and not passive and m is None
                    and nps and role_of(nps[0].group(), speaker) == speaker):
                # “我…吃饭”是主人自己吃，不是喂鲸鲸
                patient = speaker

            mod = "statement"
            if COND_RE.search(clause):
                mod = "conditional"
            elif Q_RE.search(clause) or q_punct or "还是" in clause:
                mod = "question"
            elif clause.endswith("吧") or "好不好" in clause:
                mod = "suggestion"
            comment = bool(COMMENT_RE.search(after) or COMMENT_RE.search(clause))

            props.append({"clause": clause, "pred": pred, "token": tok,
                          "agent": agent, "patient": patient, "pol": pol,
                          "modality": mod, "comment": comment, "aside": aside,
                          "correction": correction, "double_neg": double_neg,
                          "raw": clause})
    return props


def render(props):
    return ["%s %s(%s→%s) %s%s%s" % (
        p["clause"], p["pred"], p["agent"], p["patient"],
        "+" if p["pol"] > 0 else "-",
        "" if p["modality"] == "statement" else "[" + p["modality"] + "]",
        "[comment]" if p["comment"] else "") for p in props]
