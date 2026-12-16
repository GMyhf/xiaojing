# -*- coding: utf-8 -*-
"""小鲸这一轮先抓什么：一条不输出的优先级提示，不替她写台词。"""
import re

import emotion as EM

QUESTION_RE = re.compile(
    r"[?？]|吗|什么|怎么|为什么|哪(?:里|儿|个)?|谁|多少|几点|多久|是不是|好不好|要不要|"
    r"饿不饿|开心吗|在不在|有没有|能不能|可不可以|"
    r"(?:看到|看见|碰见|找到|听见|听到)[^，。！？?？]{0,8}(?:没|没有)"
)
BACKCHANNEL = {
    "嗯", "嗯嗯", "哦", "噢", "好", "好的", "好呀", "对", "对的", "是", "是的",
    "行", "可以", "知道了", "知道", "没事", "没有", "不要", "要", "在", "在呢",
    "哈哈", "哈哈哈", "嘿", "谢谢", "抱", "抱抱", "亲亲", "摸摸", "来", "去吧",
}


def _clean(s):
    s = re.sub(r"^\s*(?:【手机】\s*)?[\[【]\s*(主人|陌生人)\s*[\]】]\s*", "", s or "")
    s = re.sub(r"^\[照片\]\s*", "", s)
    return s.strip()


def _short(s):
    return _clean(s).strip("。！？!?～~…，,、 ") in BACKCHANNEL


def _recent_avoid(home_text):
    for line in str(home_text or "").splitlines():
        if line.startswith("- 刚才在缸边："):
            body = line.split("：", 1)[-1].split("。", 1)[0].strip()
            if body:
                return body
    return ""


def build(user, speaker="主人", op="", em=None, scene_text="", sight=False, belly=None,
          home_text=""):
    """只返回一句“这一轮先做什么”，没有明确优先级就返回空串。"""
    hint = _build(user, speaker, op, em, scene_text, sight, home_text)
    try:
        hungry = belly is not None and float(belly) < 20
    except (TypeError, ValueError):
        hungry = False
    if hungry and speaker == "主人" and not sight and op not in ("feed", "take_food", "rice_out"):
        h = "你肚子很饿：回应完主人这一下，顺口说一句肚子饿、想吃饭，别只回抱抱或摸头。"
        return (hint + "；" + h) if hint else h
    return hint


def _build(user, speaker="主人", op="", em=None, scene_text="", sight=False, home_text=""):
    u = _clean(user)
    if sight:
        return "先说你看见照片里的一样东西，一句话；别翻旧话。"
    if speaker == "陌生人":
        return "先往后躲一点，话短；不要叫他主人，不要跟他走。"
    if speaker == "主人" and re.search(r"不要老是问|别再问|都答应你|明天再|明天带|明天去|今天先|今天不|很晚", u):
        return "主人已经说好明天再去了/现在要先做别的：别再反复追问同一件事；可以撒娇说等不及、提一个小条件，或换个玩法，短一句就好。"
    if speaker == "主人" and re.search(r"(?:有了|吃饱).{0,8}不要主人|不要主人(?:啦|了)|不认主人(?:啦|了)", u):
        return "主人在逗你玩（不是真问你要不要认别人）：别搬家规、别答“只有一个主人”，撒娇、回嘴、说饭要主人也要都行。"
    if speaker == "主人" and (EM.AFFECTION_NAME_RE.search(u)
                              or (em and em.get("op") == "tease")):
        return "主人在亲昵地叫你小名/逗你玩，不是真骂你；这是闹着玩：可以笑、学他、淘气地回嘴、假凶一下又凑回去，或者玩着没理，别板着脸像大人一样讲道理。"
    if em and em.get("type") in ("anger", "wronged", "sad", "fear") and float(em.get("i") or 0) >= 0.45:
        target = em.get("target") or ""
        wrong_person = (target and target != "事" and target != speaker
                        and not (target == "陌生人" and em.get("type") == "fear"))
        if not wrong_person:
            return "先说让你难受的这件事；短一点，别讨好，也别说没事。"
    if speaker == "主人" and re.search(r"(?:看到|看见|碰见|找到)[^，。！？]{0,8}(?:没|没有)", u):
        return "先照【此刻在家】和你刚才真实看到的回答主人：看到/没看到就照实说一句，别反问主人在不在、也别答成想贴贴。"
    if (re.search(r"(?:吃|咬|尝|舔|啃)(?:一|两|一?小)?口", u)
            or re.search(r"吃(?:掉|了)?(?:小鲸|鲸鲸|小鱼|宝宝|你)", u)) and not re.search(
            r"(?:饭|饼干|鱼饲料|大白饭|果|糖|零食|汤|面)", u):
        return "主人在逗你玩（说要吃你），不是要喂你；按被逗了的感觉回一句，别答成饿不饿。"
    if re.search(r"要不要", u) or re.search(r"(?:不想|不要)(?:主人|我|鲸鲸|小鲸|他|她)?(?:了)?(?:吗|么|嘛)", u):
        return "先照这句话回答：想一想你到底要不要；别顺着上一轮的“不要”往下答。"
    if speaker == "主人" and re.search(r"不想动|不想玩|怎么了|怎么回事|为什么躲|为什么藏|为什么在篮|不开心吗|生气了吗|累了吗", u):
        avoid = _recent_avoid(home_text)
        if avoid:
            return ("你此刻真实的样子是“%s”。照这个回答，别反着说：主人问起不想动吗/怎么了，"
                    "不想动就照实说不想动、想窝着，或者要主人过来抱，别说得像马上要跑去找主人；"
                    "就算刚才同一句你答反了，也以现在真实的为准，别照抄刚才那句。" % avoid)
        return "先照【此刻在家】和你刚才真实的样子回答（你在哪、在做什么、想不想动），别反着说，也别否认刚才的自己。"
    if re.search(r"(?:几点|什么时候|啥时候|多会儿)(?:起|醒)|(?:起|醒)(?:了|的)?(?:呀|吗|呢|啊)", u):
        return "看【现在】里的“今天醒来”，照它说几点起的/醒的；别拿现在的时间，也别顺着刚才说错的。"
    if re.search(r"(?:几点|什么时候|啥时候|多会儿)(?:睡|着的)|(?:昨晚|昨天|今晚|夜里).{0,6}睡|睡(?:了|的)?(?:呀|吗|呢|啊)", u):
        return "看【现在】里的“上一觉”，照它说昨晚几点睡的、睡了多久；没写就说记不清，别编。"
    if _short(u):
        if "你上一句问过" in (scene_text or ""):
            return "接着上一句问的，别换话题。"
        if "你们在说" in (scene_text or ""):
            topic = (scene_text or "").split("你们在说：", 1)[-1].split("。", 1)[0].strip()
            if topic:
                return "接着刚才的「%s」说，别自己换话题；一句话。" % topic
            return "接着刚才你们说的，别自己换话题；一句话。"
        return ""
    if re.search(r"(还记得|发过什么|带我去过|一起.{0,3}(做过|干过|玩过))", u):
        return "先照【你记得】里的一条说，带上日期或物件；没有就说记不清，别编。"
    if re.search(r"(以前|之前|前主人|纸盒|街上|丢下|丢掉|不要我|来我家之前)", u):
        return "先说一件【你记得】里以前的事（纸盒、被丢下这些），一句就好；想不起就说记不清。"
    if re.search(r"(出去|外面|带我)", u):
        return "先照【你记得】：你一直住在家里、没出去过；外面的事只说看过照片，不许说去了哪。"
    if QUESTION_RE.search(u):
        if speaker == "陌生人":
            return "先回答这个人问的这件事，话短，别叫他主人。"
        return "先回答主人问的这件事，再说明的。"
    if op in ("take_food", "rice_out"):
        return "先说饭的事，别的放后面。"
    return ""
