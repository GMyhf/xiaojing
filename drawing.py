# -*- coding: utf-8 -*-
"""小鲸的基础画画：不画具体东西，只让她动笔——蜡笔圈圈、线线、点点。

- scribble_svg(rng/seed, mood)：生成一张 320x240 的涂鸦 SVG（纸张底 + 几笔蜡笔痕）。
- wants_to_draw(text)：主人说“画个/画一张/画吧”时认出来。
- draw_now(HW, now, mood)：写一张画到家里 traces，并记一条家里事件（缸边晾着）。
"""
import math
import os
import random
import re
import time

W, H = 320, 240
PAPER = "#fbf5e8"
PAPER_LINE = "#eadfc9"
WARM = ["#e8896b", "#e7b44a", "#d9738a", "#f0a35e"]
COOL = ["#6f9fd8", "#8ec8dd", "#7cbf8e", "#b58ac9"]
DARK = "#33475b"


def _ink(rng, mood=None):
    m = 50 if mood is None else float(mood)
    if m >= 74:
        pool = WARM + WARM + ["#7cbf8e"]
    elif m <= 42:
        pool = COOL + COOL + [DARK]
    else:
        pool = WARM + COOL
    return rng.choice(pool)


def _wave(rng, ink):
    x0 = rng.randint(10, int(W * 0.45))
    y0 = rng.randint(30, H - 40)
    x1 = min(W - 12, x0 + rng.randint(70, 180))
    amp = rng.randint(8, 26)
    steps = rng.randint(2, 4)
    seg = (x1 - x0) / steps
    d = "M %.1f %.1f" % (x0, y0)
    cy = y0
    for i in range(steps):
        cy = y0 + (amp if i % 2 == 0 else -amp) + rng.randint(-4, 4)
        d += " Q %.1f %.1f %.1f %.1f" % (x0 + seg * (i + 0.5), cy, x0 + seg * (i + 1), y0 + rng.randint(-6, 6))
    return '<path d="%s" fill="none" stroke="%s" stroke-width="%.1f"/>' % (
        d, ink, rng.uniform(3.2, 6.5))


def _loop(rng, ink):
    cx = rng.randint(40, W - 40)
    cy = rng.randint(40, H - 40)
    rx = rng.randint(14, 46)
    ry = rng.randint(12, 38)
    rot = rng.randint(-40, 40)
    op = rng.uniform(0.7, 0.95)
    return ('<ellipse cx="%d" cy="%d" rx="%d" ry="%d" fill="none" stroke="%s" '
            'stroke-width="%.1f" opacity="%.2f" transform="rotate(%d %d %d)"/>'
            % (cx, cy, rx, ry, ink, rng.uniform(3.2, 6.0), op, rot, cx, cy))


def _spiral(rng, ink):
    cx = rng.randint(50, W - 50)
    cy = rng.randint(50, H - 50)
    turns = rng.randint(2, 3)
    pts = []
    for i in range(turns * 24 + 1):
        a = i / 24.0 * 2 * math.pi
        r = 6 + i * rng.uniform(0.9, 1.35)
        pts.append("%.1f %.1f" % (cx + r * math.cos(a), cy + r * 0.72 * math.sin(a)))
    return '<path d="M %s" fill="none" stroke="%s" stroke-width="%.1f" opacity="0.9"/>' % (
        " L ".join(pts), ink, rng.uniform(2.8, 5.0))


def _zigzag(rng, ink):
    x0 = rng.randint(14, W - 110)
    y0 = rng.randint(30, H - 50)
    n = rng.randint(4, 7)
    step = rng.randint(12, 26)
    d = "M %d %d" % (x0, y0)
    for i in range(n):
        d += " L %d %d" % (x0 + step * (i + 1), y0 + (rng.randint(-18, 18)))
    return '<path d="%s" fill="none" stroke="%s" stroke-width="%.1f" opacity="0.88"/>' % (
        d, ink, rng.uniform(3.0, 5.5))


def _dots(rng, ink):
    out = []
    cx = rng.randint(40, W - 40)
    cy = rng.randint(40, H - 40)
    for i in range(rng.randint(4, 9)):
        x = cx + rng.randint(-38, 38)
        y = cy + rng.randint(-28, 28)
        out.append('<circle cx="%d" cy="%d" r="%.1f" fill="%s" opacity="%.2f"/>' % (
            x, y, rng.uniform(2.0, 5.5), ink, rng.uniform(0.45, 0.85)))
    return "".join(out)


def _squiggle_cluster(rng, ink):
    out = []
    for i in range(rng.randint(2, 4)):
        out.append(_wave(rng, ink))
    return "".join(out)


_GESTURES = (_wave, _loop, _spiral, _zigzag, _dots, _squiggle_cluster)


def _band_fill(rng, ink):
    """横着抹一条色带：蜡笔侧着涂出来的那种。"""
    y = rng.randint(34, H - 60)
    h = rng.randint(16, 34)
    x0 = rng.randint(0, 50)
    x1 = rng.randint(W - 60, W)
    w = rng.randint(5, 9)
    return ('<path d="M %d %d Q %d %d %d %d T %d %d" fill="none" stroke="%s" '
            'stroke-width="%d" opacity="%.2f"/>'
            % (x0, y, (x0 + x1) // 2, y - rng.randint(2, 8), x1, y + h // 3,
               x0 + (x1 - x0) // 2, y + h, ink, w, rng.uniform(0.4, 0.62)))


def _blob_fill(rng, ink):
    """涂满的一坨颜色：歪歪扭扭的圆。"""
    cx = rng.randint(60, W - 60)
    cy = rng.randint(54, H - 54)
    n = rng.randint(7, 11)
    r0 = rng.randint(22, 46)
    pts = []
    for i in range(n):
        a = i * 2 * math.pi / n
        r = r0 * rng.uniform(0.65, 1.15)
        pts.append("%.1f %.1f" % (cx + r * math.cos(a), cy + r * 0.8 * math.sin(a)))
    d = "M %s Z" % " L ".join(pts)
    out = '<path d="%s" fill="%s" stroke="%s" stroke-width="3" opacity="%.2f"/>' % (
        d, ink, ink, rng.uniform(0.42, 0.6))
    return out


def _hatch_fill(rng, ink):
    """来回涂：一个框里斜着排好多笔。"""
    x0 = rng.randint(24, W - 120)
    y0 = rng.randint(34, H - 100)
    w = rng.randint(50, 110)
    h = rng.randint(36, 72)
    gap = rng.randint(8, 12)
    out = []
    x = x0
    flip = rng.random() < 0.5
    while x < x0 + w:
        ya, yb = (y0, y0 + h) if not flip else (y0 + h, y0)
        xa = min(x0 + w, x + gap * 0.6)
        out.append('<path d="M %.1f %.1f L %.1f %.1f" stroke="%s" stroke-width="%.1f" opacity="%.2f"/>'
                   % (x, ya, xa, yb, ink, rng.uniform(4.2, 6.2), rng.uniform(0.45, 0.68)))
        x += gap
        flip = not flip
    return "".join(out)


_FILLS = (_band_fill, _blob_fill, _hatch_fill)


def scribble_svg(rng=None, seed=None, mood=None, now=None):
    """一张蜡笔涂鸦：先涂几块颜色，再画几笔线和点。"""
    if rng is None:
        rng = random.Random(seed if seed is not None else (now or time.time()))
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" data-kind="scribble">'
           % (W, H, W, H)]
    out.append('<rect width="%d" height="%d" fill="%s"/>' % (W, H, PAPER))
    for i in range(4):
        y = 24 + i * 56 + rng.randint(-4, 4)
        out.append('<path d="M 14 %d Q 90 %d 160 %d T 306 %d" fill="none" stroke="%s" stroke-width="1" opacity="0.55"/>'
                   % (y, y + rng.randint(-3, 3), y, y + rng.randint(-3, 3), PAPER_LINE))
    inks = [_ink(rng, mood) for _ in range(4)]
    out.append('<g fill="none" stroke-linecap="round" stroke-linejoin="round" data-role="fill">')
    for fn in rng.sample(_FILLS, 2):
        out.append(fn(rng, rng.choice(inks)))
    for _ in range(rng.randint(0, 1)):
        out.append(rng.choice(_FILLS)(rng, rng.choice(inks)))
    out.append("</g>")
    out.append('<g fill="none" stroke-linecap="round" stroke-linejoin="round" data-role="stroke">')
    # 每张至少有一笔线、一个圈，剩下随手挑
    for fn in (_wave, _loop):
        out.append(fn(rng, rng.choice(inks)))
    for _ in range(rng.randint(2, 5)):
        fn = rng.choice(_GESTURES)
        out.append(fn(rng, rng.choice(inks)))
    out.append("</g>")
    out.append("</svg>")
    return "".join(out)


ACT_POOL = [
    "拿起蜡笔涂了一张画，圈圈线线画了一纸，放在缸边晾着",
    "趴在纸上涂涂画画，画了好几个圈，放在缸边晾着",
    "握着蜡笔刷刷画了一张，歪歪扭扭的，放在缸边晾着",
    "蘸了点颜色画了一大片，边上又描了几个圈，放缸边晾着",
    "画了一张画，涂了色又点了好多点，放在缸边晾着",
]


def last_draw_verbs(HW, now, limit=3):
    try:
        rows = HW.L.read("events", HW.day_key(now))
        out = [r.get("verbatim") for r in rows if r.get("op") == "home_draw" and r.get("verbatim")]
        return out[-limit:]
    except Exception:
        return []


def pick_act(rng, prev=None):
    prev = set(prev or [])
    pool = [x for x in ACT_POOL if x not in prev] or list(ACT_POOL)
    return (rng or random).choice(pool)


DRAW_RE = re.compile(r"(?:画|涂)(?:一?[张幅个回下])|画画吧|画吧|画一张|画个|涂个|你画")


def wants_to_draw(text):
    t = str(text or "").strip()
    if not t or len(t) > 24:
        return False
    return bool(DRAW_RE.search(t))


COLOR_NAMES = {
    "#e8896b": "橙", "#e7b44a": "黄", "#d9738a": "粉", "#f0a35e": "橙",
    "#6f9fd8": "蓝", "#8ec8dd": "浅蓝", "#7cbf8e": "绿", "#b58ac9": "紫",
    "#33475b": "深蓝",
}
COLOR_CHARS = "红橙黄绿蓝紫粉黑白灰棕"


def svg_colors(svg):
    """按画里实际出现的蜡笔色返回颜色名（去重、按出现顺序）。"""
    out = []
    for h in re.findall(r"#[0-9a-fA-F]{6}", svg or ""):
        name = COLOR_NAMES.get(h.lower())
        if name and name not in out:
            out.append(name)
    return out


def reply_line(rng=None, colors=None, avoid=None):
    lines = [
        "画好啦！圈圈和线线，你看！",
        "（刷刷刷）画好了！我画了好多圈圈。",
        "（蜡笔沙沙响）喏，给你看！",
        "画好了！你猜我画的什么呀？",
    ]
    if colors:
        lines.append("画完啦！我涂了%s，放在缸边晾着。" % "、".join(colors[:2]))
    else:
        lines.append("画完啦！我放在缸边晾着。")
    pool = [x for x in lines if x not in set(avoid or [])] or lines
    return (rng or random).choice(pool)


def draw_now(HW, now=None, mood=None, rng=None, why="chat", verb="", svg=""):
    """写一张涂鸦到家里 traces，记一条 home_draw 事件，返回 (文件名, url)。"""
    now = time.time() if now is None else now
    rng = rng or random.Random()
    name = "draw-%s-%03d.svg" % (time.strftime("%Y%m%d-%H%M%S", time.localtime(now)),
                                 rng.randint(0, 999))
    if not svg:
        svg = scribble_svg(rng=rng, mood=mood)
    os.makedirs(HW.TRACES, exist_ok=True)
    path = os.path.join(HW.TRACES, name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(svg)
    os.replace(tmp, path)
    url = "/home/traces/" + name
    try:
        st = HW.load_state(now)
        prev = last_draw_verbs(HW, now)
        verb = str(verb or "").strip()
        if not verb or verb in prev:
            verb = pick_act(rng, prev)
        sync = getattr(HW, "chat_draw_state", None)
        if callable(sync):
            sync(now, verb=verb, trace_url=url)
            st = HW.load_state(now)
        rec = {"at": now, "ts": now, "day": HW.day_key(now), "kind": "events",
               "channel": "home", "source": "drawing:" + str(why), "op": "home_draw",
               "who": "小鲸", "verbatim": verb, "place": st.get("place"),
               "doing": "画画", "holding": "蜡笔", "trace_url": url}
        HW.L.append("events", rec, day=HW.day_key(now))
        try:
            HW._write_day_cache(now)
        except Exception:
            pass
    except Exception:
        pass
    return name, url
