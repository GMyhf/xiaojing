# -*- coding: utf-8 -*-
"""基础画画：自由涂鸦 SVG、动笔命令、家里事件、记忆可问起。"""
import os
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import drawing as DR


class ScribbleTest(unittest.TestCase):
    def test_svg_valid_and_small(self):
        svg = DR.scribble_svg(seed=1, mood=80)
        root = ET.fromstring(svg)
        self.assertTrue(root.tag.endswith("svg"))
        self.assertEqual(root.attrib.get("data-kind"), "scribble")
        self.assertIn('data-role="fill"', svg)
        self.assertIn('data-role="stroke"', svg)
        self.assertIn('fill="#', svg)
        self.assertLess(len(svg), 20000)

    def test_deterministic_by_seed_and_varies(self):
        a = DR.scribble_svg(seed=7)
        b = DR.scribble_svg(seed=7)
        c = DR.scribble_svg(seed=8)
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_mood_ink(self):
        import random
        hi = DR.scribble_svg(rng=random.Random(3), mood=90)
        lo = DR.scribble_svg(rng=random.Random(3), mood=10)
        self.assertNotEqual(hi, lo)

    def test_wants_to_draw(self):
        for t in ("画个画", "画一张", "画画吧", "你画个圈圈", "涂个鸦吧"):
            self.assertTrue(DR.wants_to_draw(t), t)
        for t in ("今天天气好", "你在干嘛", "吃饱了", ""):
            self.assertFalse(DR.wants_to_draw(t), t)

    def test_reply_colors_follow_svg(self):
        svg = DR.scribble_svg(rng=__import__("random").Random(3), mood=90)
        cols = DR.svg_colors(svg)
        self.assertTrue(cols)
        self.assertTrue(all(c in DR.COLOR_NAMES.values() for c in cols))
        base = [
            "画好啦！圈圈和线线，你看！",
            "（刷刷刷）画好了！我画了好多圈圈。",
            "（蜡笔沙沙响）喏，给你看！",
            "画好了！你猜我画的什么呀？",
            "画完啦！我放在缸边晾着。",
        ]
        line = DR.reply_line(colors=["橙", "黄"], avoid=base)
        self.assertIn("橙", line)
        self.assertNotIn("蓝", line)
        got = DR.reply_line(colors=["橙"], avoid=base + [line])
        self.assertNotEqual(got, line)


class _FakeL:
    def __init__(self):
        self.rows = []

    def append(self, kind, rec, day=None):
        self.rows.append(rec)

    def read(self, kind, day=None):
        return list(self.rows)


class _FakeHW:
    def __init__(self, root):
        self.TRACES = os.path.join(root, "traces")
        self.L = _FakeL()
        self.day_key = lambda now: time.strftime("%Y-%m-%d", time.localtime(now))
        self.load_state = lambda now: {"place": "水里", "doing": "玩"}
        self._write_day_cache = lambda now: None


class DrawNowTest(unittest.TestCase):
    def test_draw_now_writes_file_and_event(self):
        with tempfile.TemporaryDirectory() as d:
            hw = _FakeHW(d)
            name, url = DR.draw_now(hw, now=1797240000, mood=70)
            self.assertTrue(name.startswith("draw-") and name.endswith(".svg"))
            self.assertEqual(url, "/home/traces/" + name)
            path = os.path.join(hw.TRACES, name)
            self.assertTrue(os.path.isfile(path))
            with open(path, encoding="utf-8") as f:
                svg = f.read()
            self.assertIn("scribble", svg)
            self.assertEqual(len(hw.L.rows), 1)
            ev = hw.L.rows[0]
            self.assertEqual(ev["op"], "home_draw")
            self.assertEqual(ev["channel"], "home")
            self.assertEqual(ev["trace_url"], url)
            self.assertIn("画", ev["verbatim"])
            name2, url2 = DR.draw_now(hw, now=1797240060, mood=70)
            self.assertNotEqual(hw.L.rows[1]["verbatim"], hw.L.rows[0]["verbatim"])
            DR.draw_now(hw, now=1797240120, mood=70, verb="我自己想的一句旁白")
            self.assertEqual(hw.L.rows[2]["verbatim"], "我自己想的一句旁白")


class DrawWordsTest(unittest.TestCase):
    def test_pick_act_avoids_prev(self):
        import random
        prev = DR.ACT_POOL[:3]
        for i in range(20):
            got = DR.pick_act(random.Random(i), prev)
            self.assertNotIn(got, prev)

    def test_draw_words_parses_model(self):
        import intent as IT
        from unittest import mock
        raw = '{"act":"涂了一大片蓝色，又画了两个圈","say":"画好啦！你看！"}'
        with mock.patch.object(IT, "_call", return_value=raw):
            got = IT.draw_words(prev=["旧句子"])
        self.assertEqual(got.get("say"), "画好啦！你看！")
        self.assertIn("蓝色", got.get("act") or "")

    def test_draw_words_rejects_bad(self):
        import intent as IT
        from unittest import mock
        with mock.patch.object(IT, "_call", return_value="不是json"):
            self.assertEqual(IT.draw_words(), {})
        with mock.patch.object(IT, "_call", return_value='{"act":"主人画了一张","say":""}'):
            self.assertEqual(IT.draw_words(), {})

    def test_draw_words_rejects_wrong_color(self):
        import intent as IT
        from unittest import mock
        raw = '{"act":"涂了一大片，又画了两个圈","say":"画完啦！这张是蓝的"}'
        with mock.patch.object(IT, "_call", return_value=raw):
            got = IT.draw_words(colors=["橙", "黄"])
        self.assertNotIn("say", got)
        raw2 = '{"act":"涂了一大片，又画了两个圈","say":"画完啦！你看橙色！"}'
        with mock.patch.object(IT, "_call", return_value=raw2):
            got2 = IT.draw_words(colors=["橙", "黄"])
        self.assertEqual(got2.get("say"), "画完啦！你看橙色！")


class DrawMemoryTest(unittest.TestCase):
    def test_draw_event_maps_to_memory_and_can_be_recalled(self):
        import memory_events as ME
        old = (ME.LEDGER_ROOT, ME.DIR, ME.EVENTS, ME.STATE, ME.HITS, ME.EV_VEC, ME.DIARY, ME.TURNS)
        old_q = ME._qvec
        with tempfile.TemporaryDirectory() as d:
            try:
                os.makedirs(os.path.join(d, "ledger"))
                os.makedirs(os.path.join(d, "memory"))
                ME.LEDGER_ROOT = os.path.join(d, "ledger")
                ME.DIR = os.path.join(d, "memory")
                ME.EVENTS = os.path.join(ME.DIR, "events.jsonl")
                ME.STATE = os.path.join(ME.DIR, "events-state.json")
                ME.HITS = os.path.join(ME.DIR, "event-hits.jsonl")
                ME.EV_VEC = os.path.join(ME.DIR, "event_vec.jsonl")
                ME.DIARY = os.path.join(ME.DIR, "diary.jsonl")
                ME.TURNS = os.path.join(ME.DIR, "turns.jsonl")
                ME._qvec = lambda t: []
                now = time.mktime(time.strptime("2026-12-14 20:00", "%Y-%m-%d %H:%M"))
                rec = {"at": now, "day": "2026-12-14", "kind": "events", "channel": "home",
                       "op": "home_draw", "who": "小鲸",
                       "verbatim": "拿起蜡笔涂了一张画，圈圈线线画了一纸，放在缸边晾着",
                       "trace_url": "/home/traces/draw-x.svg"}
                with open(os.path.join(ME.LEDGER_ROOT, "events-2026-12-14.jsonl"), "w",
                          encoding="utf-8", newline="\n") as f:
                    import json
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                ME.ensure_built(now)
                kinds = [r.get("kind") for r in ME._events()]
                self.assertIn("draw", kinds)
                items, cov, meta = ME.retrieve("你画过什么呀", now=now)
                self.assertEqual(cov, "ok")
                self.assertTrue(any("画" in x for x in items))
            finally:
                (ME.LEDGER_ROOT, ME.DIR, ME.EVENTS, ME.STATE, ME.HITS,
                 ME.EV_VEC, ME.DIARY, ME.TURNS) = old
                ME._qvec = old_q


if __name__ == "__main__":
    unittest.main()
