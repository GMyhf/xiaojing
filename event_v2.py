# -*- coding: utf-8 -*-
"""S8.1 事件理解 v2（离线原型，不接线上）。

输出：spoken / acts / main / act_ops / events / source
- spoken：去掉括号动作后的话
- main：这句话本身的主意图
- acts：括号里她实际做到的动作
- events：main（非 message）+ act_ops 的并集
规则优先；判不准时 source 标 fallback，留给 4B 兜底（当前未接）。
"""
import re

import semantics as SEM

PET_VERB = (r"(?:摸摸|抱抱|抱一抱|抱一个|抱一下|亲亲|亲一口|贴贴|举高高|拍拍|拍一拍|"
            r"戳戳|挠挠|抓抓|捏捏|蹭蹭|揉揉|握握手|摸|抱|亲|拍|戳|挠|抓|捏|蹭|揉|举)")
PET_TARGET = r"(?:头|尾巴|尾巴尖|手|脸|背|肚子|宝宝|小鲸|鲸鲸|你|我)"
PET_RE = re.compile(PET_VERB + r"(?:一下|一个|一抱|[^。！？]{0,4}?" + PET_TARGET + r")")
PET_IMPERATIVE_RE = re.compile(r"(?:来[，,]?\s*(?:宝宝|小鲸|鲸鲸)?)?" + PET_VERB +
                               r"(?:一个|一下|一抱|吧)[呀啊哦～~！!。]*$")
PET_END_RE = re.compile(PET_VERB + r"[呀啊哦～~]?$")
PET_DESIRE_RE = re.compile(r"(?:想|想要|要|喜欢|愿意|除了)[^。！？]{0,4}" + PET_VERB)
OTHER_TARGET_RE = re.compile(r"(?:别人|别的鱼|其他鱼)[^。！？]{0,4}"
                             r"(?:尾巴|头|手|脸|背|肚子)")
REFUSE_TOUCH_RE = re.compile(r"不同意[^。！？]{0,6}(?:摸|抱|亲)|不让[^。！？]{0,4}(?:摸|抱)")

QUESTION_TAIL = re.compile(r"(?:吗|么|嘛|呢)[呀啊哦～~]*$")
ANOT_RE = re.compile(r"(?:要不要|想不想|吃不吃|饿不饿|好不好|行不行|可不可以|能不能|"
                     r"是不是|喜不喜欢|会不会|爱不爱|有没有|对不对|行不行|同不同意)")
WH_RE = re.compile(r"(?:什么|谁|哪里|哪儿|怎么|为什么|干嘛|怎么办)")
CHOICE_RE = re.compile(r"还是")
Q_PUNCT = re.compile(r"[？?]")

REPAIR_RE = re.compile(
    r"(?:没|不是)(?:有)?(?:在)?说你(?:傻|笨)?|不是(?:在)?笑(?:你|小鲸|鲸鲸)|"
    r"不笑(?:你|小鲸|鲸鲸)|不(?:傻|笨)|别生气|不生气|没生气|没事了|不怪你|没嫌你|"
    r"原谅你?|不委屈|别委屈|别哭|不哭|对不起|抱歉|我错了|是我不好|别哭了")
DENY_RE = re.compile(
    r"不(?:摸|抱)(?:你|小鲸|鲸鲸)?(?:了|啦|呀|哦|哟)?(?:\s*[，,。！!？?；;]|$)"
    r"|^(?:不给|不让|别|不要|不想)(?:再)?(?:摸|抱)(?:摸|抱)?(?:你|我|小鲸|鲸鲸)?"
    r"(?:了|啦|呀|哦|哟)?(?:\s*[，,。！!？?；;]|$)")
CORRECT_RE = re.compile(r"不对(?![不对])|错了|不是这样|(?:不要|别|不许|不能)这么|"
                        r"下次不要|别这样|不能这样|不许(?:这样)?")
TEASE_RE = re.compile(r"笨|傻|坏小鲸|坏蛋|小坏蛋|像只|像条|真坏|好坏|笑你|土豆")
PRAISE_RE = re.compile(r"真乖|好乖|乖乖(?![睡觉])|可爱|喜欢你|喜欢小鲸|喜欢鲸鲸|"
                       r"真棒|棒棒|厉害|好看|漂亮|乖")
SLEEP_CTX_RE = re.compile(r"睡觉|睡吧|晚安|困了|睡一下|睡一觉")
EXPLICIT_FEED_RE = re.compile(
    r"喂你|喂饭|喂白饭|喂大白饭|开饭|吃饭啦|吃饭了(?!吗|没|么)|吃口饭|来吃|吃吧|"
    r"来[，,]?\s*(?:宝宝|小鲸|鲸鲸)?\s*吃|"
    r"给你[^。！？]{0,8}(?:吃|饭)|给(?:你|小鲸|鲸鲸)[^。！？]{0,4}(?:白饭|大白饭|米饭|饭饭)|"
    r"(?:给|帮|为)你[^。！？]{0,6}(?:盛|添|舀|端)[^。！？]{0,6}(?:碗|勺)(?!水)|"
    r"(?:再|多)[^。！？]{0,4}(?:给|为)?你[^。！？]{0,4}(?:盛|添)[^。！？]{0,4}(?:半碗|一碗|碗|勺)(?!水)|"
    r"(?:再|多)吃点|再吃一点|赶紧吃")
FEED_RE = re.compile(
    r"^(?:那|好)?[，,]?\s*(?:来[，,]?\s*)?(?:宝宝|小鲸|鲸鲸)?[，,]?\s*吃(?!亏|力|惊|醋|香|苦|透|紧|瓜)|"
    r"(?:给|喂|盛|端|拿)[^。！？]{0,6}(?:白饭|大白饭|米饭|饭饭)|"
    r"(?:白饭|大白饭|米饭|饭饭)(?:啦|了|吧|！|!)")
TAKE_FOOD_RE = re.compile(r"拿走|抢走|抢了|端走|收走|没收|吃(?:掉)?了?你的|把你的饭|"
                          r"把饭拿|饭被拿走|不给你吃|不许你吃|把饭吃掉")
RICE_OUT_RE = re.compile(r"没有白饭|没白饭|白饭没|没有饭|没饭|饭没了|不给饭|没有大白饭|"
                         r"不能吃白饭|不能吃大白饭|不许吃白饭|被你吃完")
# “现在不吃吧”“不给饭也这么高兴”：否定/陈述不是喂饭，也不是断饭
NO_EAT_RE = re.compile(r"(?:不|别|先不|不用|不想|不要)[^。！？]{0,4}(?:吃|饭)")
RICE_OUT_NOT_RE = re.compile(
    r"(?:不是|没说|没有说)[^。！？]{0,6}(?:不给|没)[^。！？]{0,2}(?:饭|白饭)|"
    r"不给饭(?:也|还|这么|那么|就|都)")
NO_FEED_RE = re.compile(r"不(?:用|要|想|能|会|给)[^。！？]{0,6}(?:喂|给)|不喂|别喂|不用喂")
REJECT_RE = re.compile(r"不要你了|不想要你|不爱你了|不喜欢你了|把你送走|扔了你|丢掉你|"
                       r"不养你|讨厌你|你走吧|别烦我|烦人|滚开|滚蛋|闭嘴|去死")
RETURN_RE = re.compile(r"我回来了|我回来啦|我回来|回来啦|我到家|我回家啦")
LEAVE_RE = re.compile(r"我出去|我走了|走了|走啦|出门|离开|我去忙|一会儿回来|等下回来|"
                      r"要上课|去上课|要上班|去上班")
PLAY_RE = re.compile(r"陪我玩|一起玩|玩一会儿|玩会儿|玩游戏|做游戏|藏猫猫|捉迷藏")
PERMISSION_RE = re.compile(
    r"她[^。！？]{0,12}(?:可以|能|会|也是|是)[^。！？]{0,6}(?:喂|给)|"
    r"(?:可以|以后|能|会)[^。！？]{0,4}(?:喂|给)")
PREF_Q_RE = re.compile(r"喜不喜欢|好不好吃|好吃吗|香不香|够不够")
# 未来、叙述、假设、数量：都不是“现在就喂/现在就抱”
FUTURE_RE = re.compile(r"明天|以后|下次|待会|等会|回头|改天|将来|奖励|等[^。！？]{0,8}(?:来|到|回)")
META_RE = re.compile(r"已经|刚才|昨天|之前|上次|管够|管饱|有的是|就知道")
HYP_RE = re.compile(r"会(?:撑|吃坏|难受|不消化)")


def _has_cjk(s):
    return bool(re.search(r"[\u4e00-\u9fff]", s or ""))


def is_question(t):
    t = (t or "").strip()
    if not t:
        return False
    if Q_PUNCT.search(t):
        return True
    if ANOT_RE.search(t):
        return True
    if QUESTION_TAIL.search(t):
        return True
    if CHOICE_RE.search(t) and (WH_RE.search(t) or re.search(r"[呀呢啊]$", t)):
        return True
    if WH_RE.search(t) and re.search(r"[呀呢啊]$", t):
        return True
    if re.search(r"怎么办$", t):
        return True
    return False


def pet_in(t):
    """这句话里有没有“实际做到”的摸抱动作（提议/愿望/否定不算）。"""
    if not t or PET_DESIRE_RE.search(t):
        return False
    if OTHER_TARGET_RE.search(t) or REFUSE_TOUCH_RE.search(t):
        return False
    if PET_IMPERATIVE_RE.search(t):
        return True
    if PET_END_RE.search(t) and not re.search(r"(?:主人|我|他|她)$", t):
        return True
    m = PET_RE.search(t)
    if not m:
        return False
    before = t[max(0, m.start() - 1):m.start()]
    if before in ("不", "别"):
        return False
    return True


def act_op(a, speaker="主人"):
    a = (a or "").strip()
    if not a:
        return "message"
    op, _src = classify_spoken(a, speaker)
    if op in ("pet", "feed", "take_food"):
        return op
    if (PET_RE.search(a) or PET_END_RE.search(a)) and not re.search(r"掏|伸|递|拿|指", a):
        return "pet"
    return "message"


def sem_op(t, family=None, speaker="主人"):
    """命题层判“走/喂/抱”三族；判不准返回 None，留给旧规则兜底。"""
    try:
        props = SEM.parse(t, speaker)
    except Exception:
        return None
    props = [p for p in props if not p["aside"]]
    lv = [p for p in props if p["pred"] == "leave"]
    if lv:
        if any(p["pol"] > 0 and p["modality"] == "statement" for p in lv):
            return "leave"
        if any(p["pol"] > 0 and p["modality"] == "conditional" for p in lv):
            if "的话" in t:
                # “不要主人的话主人就走了”是逗着假设，不是真走
                return "message"
            return "message" if any(q["pred"] == "touch" for q in props) else "leave"
        return "message"
    if family == "leave":
        return None
    fd = [p for p in props if p["pred"] == "feed"]
    if fd:
        if PERMISSION_RE.search(t) or any(p["correction"] for p in fd):
            return "message"
        if any(p["comment"] for p in fd):
            return "message"
        if any(p["modality"] in ("question", "conditional") for p in fd):
            return "message"
        if FUTURE_RE.search(t) or META_RE.search(t) or HYP_RE.search(t):
            return "message"
        if re.search(r"有了[^。！？]{0,8}(?:就|才)", t):
            # “有了大白饭就不要主人啦”是玩笑/条件，不是现在喂饭
            return "message"
        if re.search(r"(?:才|只)(?:有|在)|(?:白饭|大白饭|米饭|饭饭)[^。！？]{0,3}(?:在|放|剩)|会吃|能吃|喜欢|讨厌|爱吃", t):
            # “大白饭在家里才有”“真会吃”“喜欢大白饭”都不是现在喂
            return "message"
        if any(p["pol"] > 0 and p["patient"] == "小鲸" for p in fd):
            if re.search(r"(?:吃|喂)(?:了|过)", t):
                return "message"
            return "feed"
        if any(p["pol"] < 0 and p["patient"] == "小鲸" for p in fd):
            if RICE_OUT_RE.search(t) and not RICE_OUT_NOT_RE.search(t):
                return "rice_out"
            return "message"
        return None
    tc = [p for p in props if p["pred"] == "touch"]
    if tc:
        if PET_DESIRE_RE.search(t) or REFUSE_TOUCH_RE.search(t):
            return "message"
        if FUTURE_RE.search(t) or META_RE.search(t):
            return "message"
        if any(p["modality"] in ("question", "conditional") for p in tc):
            return "message"
        if any(p["pol"] > 0 and p.get("patient") == "小鲸"
               and p.get("agent") not in (None, "小鲸") for p in tc):
            return "pet"
        return "message"
    return None


def classify_spoken(t, speaker="主人"):
    if not t or not _has_cjk(t):
        return "message", "rule"
    if DENY_RE.search(t):
        return "deny", "rule"
    if RETURN_RE.search(t):
        return "return", "rule"
    if REJECT_RE.search(t):
        return "reject", "rule"
    op = sem_op(t, "leave", speaker)
    if op:
        return op, "sem"
    if LEAVE_RE.search(t):
        return "leave", "rule"
    if TAKE_FOOD_RE.search(t):
        return "take_food", "rule"
    if NO_FEED_RE.search(t):
        return "message", "rule"
    if SEM.EAT_PLAY_RE.search(t) and not SEM.FOOD_RE.search(t):
        # “吃掉小鲸/吃你一口”是逗着玩，不是喂饭
        return "message", "rule"
    if EXPLICIT_FEED_RE.search(t):
        if PERMISSION_RE.search(t):
            return "message", "rule"
        if is_question(t) and not PREF_Q_RE.search(t):
            return "message", "rule"
        if NO_EAT_RE.search(t):
            return "message", "rule"
        return "feed", "rule"
    if REPAIR_RE.search(t):
        return "repair", "rule"
    if is_question(t):
        return "message", "rule"
    if RICE_OUT_RE.search(t):
        if RICE_OUT_NOT_RE.search(t):
            return "message", "rule"
        return "rice_out", "rule"
    if CORRECT_RE.search(t):
        return "correct", "rule"
    if SLEEP_CTX_RE.search(t):
        return "message", "rule"
    if TEASE_RE.search(t):
        return "tease", "rule"
    if PRAISE_RE.search(t):
        return "praise", "rule"
    if PLAY_RE.search(t):
        return "play", "rule"
    op = sem_op(t, None, speaker)
    if op:
        return op, "sem"
    if pet_in(t):
        return "pet", "rule"
    if FEED_RE.search(t):
        if NO_EAT_RE.search(t):
            return "message", "rule"
        return "feed", "rule"
    return "message", "rule"


def classify(text, want_model=False, speaker="主人"):
    spoken, acts = split_actions(text)
    act_ops = [act_op(a, speaker) for a in acts]
    main, source = classify_spoken(spoken, speaker)
    if main == "message" and not _has_cjk(spoken) and act_ops:
        main = act_ops[0]
    events = []
    if main != "message":
        events.append(main)
    for o in act_ops:
        if o != "message" and o not in events:
            events.append(o)
    return {"spoken": spoken, "acts": acts, "main": main, "act_ops": act_ops,
            "events": events, "source": source}


def split_actions(text):
    # 只依赖 brain 的括号抽取；分类本身不调 brain 的 infer_op
    import sys, os
    _here = os.path.dirname(os.path.abspath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    import brain
    return brain.extract_actions(text)
