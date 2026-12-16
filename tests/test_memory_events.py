# -*- coding: utf-8 -*-
"""事件记忆 v2：构建幂等、首次标记、检索、人物过滤、巩固/遗忘、预算与延迟。"""
import json
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import memory_events as ME


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        os.makedirs(os.path.join(self.d, "ledger"))
        os.makedirs(os.path.join(self.d, "memory"))
        self.old = (ME.LEDGER_ROOT, ME.DIR, ME.EVENTS, ME.STATE, ME.HITS,
                    ME.EV_VEC, ME.DIARY, ME.TURNS)
        self.old_qvec = ME._qvec
        ME.LEDGER_ROOT = os.path.join(self.d, "ledger")
        ME.DIR = os.path.join(self.d, "memory")
        ME.EVENTS = os.path.join(ME.DIR, "events.jsonl")
        ME.STATE = os.path.join(ME.DIR, "events-state.json")
        ME.HITS = os.path.join(ME.DIR, "event-hits.jsonl")
        ME.EV_VEC = os.path.join(ME.DIR, "event_vec.jsonl")
        ME.DIARY = os.path.join(ME.DIR, "diary.jsonl")
        ME.TURNS = os.path.join(ME.DIR, "turns.jsonl")
        ME._qvec = lambda text: []
        self.now = time.mktime(time.strptime("2026-12-07 22:30", "%Y-%m-%d %H:%M"))

    def tearDown(self):
        (ME.LEDGER_ROOT, ME.DIR, ME.EVENTS, ME.STATE, ME.HITS,
         ME.EV_VEC, ME.DIARY, ME.TURNS) = self.old
        ME._qvec = self.old_qvec
        self.tmp.cleanup()

    def ledger(self, day, rows):
        path = os.path.join(ME.LEDGER_ROOT, "events-%s.jsonl" % day)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")


class BuildTest(Base):
    def test_build_is_idempotent(self):
        self.ledger("2026-12-07", [
            {"channel": "home", "op": "home_play", "who": "小鲸",
             "verbatim": "把积木一块块叠起来", "at": self.now - 600},
            {"channel": "小鱼-本地聊天", "op": "photo", "who": "他",
             "verbatim": "[照片] 【手机】 看看雪", "at": self.now - 3600},
        ])
        ME.ensure_built(self.now)
        first = ME._events()
        ME.ensure_built(self.now)
        ME.ensure_built(self.now)
        again = ME._events()
        self.assertEqual(len(first), len(again))
        self.assertEqual(len({r["id"] for r in again}), len(again))
        kinds = {r.get("kind") for r in again}
        self.assertIn("play", kinds)
        self.assertIn("photo", kinds)

    def test_photo_caption_cleaned_and_first_time(self):
        self.ledger("2026-12-07", [
            {"channel": "小鱼-本地聊天", "op": "photo", "who": "他",
             "verbatim": "[照片] 【手机】 看看雪", "at": self.now - 3600},
            {"channel": "小鱼-本地聊天", "op": "photo", "who": "他",
             "verbatim": "[照片] 雪中小屋", "at": self.now - 3000},
        ])
        ME.ensure_built(self.now)
        pics = [r for r in ME._events() if r.get("kind") == "photo"]
        pics.sort(key=lambda r: r.get("at"))
        self.assertEqual(pics[0]["text"], "看看雪")
        self.assertTrue(pics[0].get("first_time"))
        self.assertFalse(pics[1].get("first_time"))


class BackstoryTest(Base):
    def test_backstory_seeded_once_and_recalled(self):
        ME.ensure_built(self.now)
        before = [r for r in ME._events() if r.get("kind") == "before"]
        self.assertEqual(len(before), 5)
        ME.ensure_built(self.now)
        self.assertEqual(len([r for r in ME._events() if r.get("kind") == "before"]), 5)
        items, cov, meta = ME.retrieve("以前你住在哪呀", now=self.now)
        joined = chr(10).join(items)
        self.assertIn("纸盒", joined)
        self.assertIn("来这个家之前", joined)
        items2, cov2, meta2 = ME.retrieve("你的前主人呢", now=self.now)
        self.assertTrue(any("前主人" in x for x in items2))

    def test_backstory_survives_forget(self):
        ME.ensure_built(self.now)
        ME.forget(self.now)
        ids = {r.get("id") for r in ME._events()}
        self.assertIn("before-street", ids)


class RetrieveTest(Base):
    def _seed(self):
        self.ledger("2026-12-07", [
            {"channel": "小鱼-本地聊天", "op": "photo", "who": "他",
             "verbatim": "[照片] 【手机】 看看雪", "at": self.now - 7200},
            {"channel": "home", "op": "home_play", "who": "小鲸",
             "verbatim": "一起吹了泡泡", "at": self.now - 600},
            {"channel": "小鱼-本地聊天", "op": "message", "who": "陌生人",
             "verbatim": "数星星", "at": self.now - 900},
        ])
        ME.ensure_built(self.now)

    def test_photo_question_grounded(self):
        self._seed()
        items, cov, meta = ME.retrieve("给你发过外面的照片，你还记得吗", now=self.now)
        joined = "\n".join(items)
        self.assertIn("看看雪", joined)
        self.assertEqual(cov, "ok")
        self.assertTrue(any("没有跟主人出去过" in x for x in items))

    def test_no_photo_says_none(self):
        items, cov, meta = ME.retrieve("给你发过照片吗", now=self.now)
        self.assertEqual(cov, "never")
        self.assertTrue(any("还没给你发过照片" in x for x in items))

    def test_shared_play_found(self):
        self._seed()
        items, cov, meta = ME.retrieve("我们一起玩过什么呀", now=self.now)
        self.assertEqual(cov, "ok")
        self.assertTrue(any("泡泡" in x for x in items))

    def test_person_filter(self):
        self._seed()
        items, cov, meta = ME.retrieve("记得数星星吗", speaker="陌生人", now=self.now)
        self.assertTrue(any("数星星" in x for x in items))

    def test_unknown_is_honest(self):
        items, cov, meta = ME.retrieve("前几天我们一起做过什么", now=self.now)
        joined = "\n".join(items)
        self.assertIn("记不清", joined)

    def test_budget(self):
        rows = []
        for i in range(12):
            rows.append({"channel": "home", "op": "home_play", "who": "小鲸",
                         "verbatim": "玩第%d样东西" % i, "at": self.now - 60 * i})
        self.ledger("2026-12-07", rows)
        ME.ensure_built(self.now)
        items, cov, meta = ME.retrieve("我们一起玩过什么", now=self.now)
        total = sum(len("- " + x) for x in items)
        self.assertLessEqual(total, 180)
        self.assertLessEqual(len(items), 3)


class LifecycleTest(Base):
    def test_consolidate_idempotent(self):
        self.ledger("2026-12-07", [
            {"channel": "home", "op": "home_play", "who": "小鲸",
             "verbatim": "把积木一块块叠起来", "at": self.now - 600},
        ])
        ME.ensure_built(self.now)
        rid1 = ME.consolidate("2026-12-07")
        rid2 = ME.consolidate("2026-12-07")
        self.assertEqual(rid1, rid2)
        days = [r for r in ME._events() if r.get("kind") == "day"]
        self.assertEqual(len(days), 1)

    def test_forget_keeps_first_and_fades_trivia(self):
        old_at = self.now - 40 * 86400
        ME._append(ME.EVENTS, {"id": "e-old-trivia", "at": old_at, "day": "2026-10-28",
                               "kind": "play", "who": "小鲸", "text": "随便游了游",
                               "salience": 10})
        ME._append(ME.EVENTS, {"id": "e-old-first", "at": old_at, "day": "2026-10-28",
                               "kind": "photo", "who": "主人", "text": "第一张照片",
                               "salience": 70, "first_time": True})
        faded = ME.forget(self.now)
        self.assertEqual(faded, 1)
        ids = {r.get("id") for r in ME._events()}
        self.assertIn("e-old-first", ids)
        self.assertNotIn("e-old-trivia", ids)
        self.assertTrue(any(f.startswith("faded-") for f in os.listdir(ME.DIR)))


class UnifiedLifeTest(Base):
    def test_chat_and_home_share_one_event_stream(self):
        day = "2026-12-07"
        self.ledger(day, [
            {"channel": "home", "op": "home_play", "who": "小鲸",
             "verbatim": "绕着水草找了一圈", "her_line": "（缩成一团）",
             "at": self.now - 300},
            {"channel": "home", "op": "home_play", "who": "小鲸",
             "verbatim": "缩在篮子边上，憋着不出声", "at": self.now - 30},
            {"channel": "小鱼-本地聊天", "op": "message", "who": "他",
             "verbatim": "小鲸不想动吗", "at": self.now - 120},
            {"channel": "小鱼-本地聊天", "op": "message", "who": "他",
             "verbatim": "🤣", "at": self.now - 100},
        ])
        with open(ME.TURNS, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"at": self.now - 60, "user": "小鲸不想动吗",
                                "assistant": "不想动呢，想窝着。", "who": "主人"},
                               ensure_ascii=False) + "\n")
        ME.ensure_built(self.now)
        rows = ME._events()
        talk = [r for r in rows if r.get("kind") == "talk"]
        self.assertTrue(any(r.get("who") == "主人" and r.get("text") == "小鲸不想动吗" for r in talk))
        self.assertTrue(any(r.get("who") == "小鲸" and r.get("text") == "不想动呢，想窝着。" for r in talk))
        self.assertTrue(any(r.get("who") == "小鲸" and r.get("text") == "（缩成一团）" for r in talk))
        self.assertFalse(any(r.get("text") == "🤣" for r in talk))
        items, cov, meta = ME.retrieve("刚才在家做了什么", now=self.now)
        joined = chr(10).join(items)
        self.assertEqual(cov, "ok")
        self.assertIn("缩在篮子边上", joined)
        self.assertIn("主人说「小鲸不想动吗」", joined)
        self.assertIn("你说「不想动呢，想窝着。」", joined)
        said, cov2, meta2 = ME.retrieve("刚才我们说了什么", "主人", now=self.now)
        said_join = chr(10).join(said)
        self.assertEqual(meta2.get("route"), "talk")
        self.assertIn("主人说「小鲸不想动吗」", said_join)
        self.assertIn("你说「不想动呢，想窝着。」", said_join)
        together, cov3, meta3 = ME.retrieve("今天我们一起做过什么", "主人", now=self.now)
        tog_join = chr(10).join(together)
        self.assertEqual(meta3.get("route"), "shared")
        self.assertIn("缩在篮子边上", tog_join)
        self.assertIn("不想动呢", tog_join)

    def test_talk_is_idempotent(self):
        with open(ME.TURNS, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"at": self.now - 60, "user": "在吗",
                                "assistant": "在呀。", "who": "主人"},
                               ensure_ascii=False) + "\n")
        ME.ensure_built(self.now)
        n1 = len(ME._events())
        ME.ensure_built(self.now)
        self.assertEqual(len(ME._events()), n1)


class SpeakerFixTest(Base):
    def test_stranger_is_attributed(self):
        day = "2026-12-07"
        self.ledger(day, [
            {"channel": "小鱼-本地聊天", "op": "message", "who": "他",
             "verbatim": "[陌生人] 你好呀", "at": self.now - 500},
            {"channel": "小鱼-本地聊天", "op": "message", "who": "陌生人",
             "verbatim": "来了来了", "at": self.now - 300},
            {"channel": "小鱼-本地聊天", "op": "praise", "who": "陌生人",
             "verbatim": "乖", "at": self.now - 200},
            {"channel": "小鱼-本地聊天", "op": "pet", "who": "陌生人",
             "verbatim": "你先摸我的吧", "at": self.now - 100},
        ])
        with open(ME.TURNS, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"at": self.now - 300, "user": "来了来了",
                                "assistant": "在篮子里！", "who": "陌生人"},
                               ensure_ascii=False) + "\n")
        ME.ensure_built(self.now)
        rows = ME._events()
        partners = [r for r in rows if r.get("kind") == "partner"]
        self.assertTrue(any(r.get("who") == "陌生人" and r.get("text") == "你好呀"
                            for r in partners))
        self.assertTrue(any(r.get("who") == "陌生人" and r.get("text") == "来了来了"
                            for r in partners))
        self.assertTrue(any(r.get("kind") == "talk" and r.get("who") == "小鲸"
                            and r.get("text") == "在篮子里！" for r in rows))
        self.assertFalse(any(r.get("who") in ("主人", "小鲸") and r.get("kind") == "partner"
                             for r in rows))
        pets = [r for r in rows if r.get("kind") == "pet"]
        self.assertTrue(all(r.get("who") == "陌生人" for r in pets if r.get("text") in
                            ("乖", "你先摸我的吧")))
        items, cov, meta = ME.retrieve("你好呀", speaker="陌生人", now=self.now)
        self.assertTrue(any("陌生人来找你说：你好呀" in x for x in items))
        said, cov3, meta3 = ME.retrieve("刚才我们说了什么", speaker="陌生人", now=self.now)
        joined = "\n".join(said)
        self.assertEqual(meta3.get("route"), "talk")
        self.assertIn("陌生人来找你说：来了来了", joined)
        self.assertIn("你说「在篮子里！」", joined)

    def test_stranger_feed_is_attributed(self):
        day = "2026-12-07"
        self.ledger(day, [
            {"channel": "小鱼-本地聊天", "op": "feed", "who": "陌生人",
             "verbatim": "给你大白饭", "at": self.now - 100},
        ])
        ME.ensure_built(self.now)
        rows = [r for r in ME._events() if r.get("kind") == "feed"]
        self.assertTrue(any(r.get("who") == "陌生人" for r in rows))
        row = [r for r in rows if r.get("who") == "陌生人"][0]
        self.assertEqual(ME._fmt(row), "陌生人喂你吃了大白饭")
        self.assertEqual(ME._fmt({"kind": "feed", "who": "主人", "text": "来吃吧"}),
                         "主人喂你吃了大白饭")
        items, cov, meta = ME.retrieve("今天吃了什么", speaker="主人", now=self.now)
        self.assertEqual(meta.get("route"), "feed")
        self.assertTrue(any("陌生人喂你吃了大白饭" in x for x in items))

    def test_day_summary_excludes_owner_order_and_stranger_quotes(self):
        day = "2026-12-07"
        self.ledger(day, [
            {"channel": "home", "op": "home_play", "who": "小鲸",
             "verbatim": "绕着水草找了一圈", "at": self.now - 600},
            {"channel": "小鱼-本地聊天", "op": "feed", "who": "他",
             "verbatim": "来吃饭吧", "at": self.now - 500},
            {"channel": "小鱼-本地聊天", "op": "message", "who": "他",
             "verbatim": "记住了原句一模一样", "at": self.now - 400},
            {"channel": "小鱼-本地聊天", "op": "message", "who": "陌生人",
             "verbatim": "跟我走给你买玩具", "at": self.now - 300},
            {"channel": "小鱼-本地聊天", "op": "praise", "who": "陌生人",
             "verbatim": "好，抱一下——乖。", "at": self.now - 200},
        ])
        ME.ensure_built(self.now)
        rid = ME.consolidate(day)
        day_row = [r for r in ME._events() if r.get("id") == rid][0]
        text = day_row.get("text") or ""
        self.assertIn("绕着水草找了一圈", text)
        self.assertIn("主人喂你吃了大白饭", text)
        for bad in ("来吃饭吧", "一模一样", "买玩具", "好，抱一下"):
            self.assertNotIn(bad, text)


class FactBathTest(Base):
    """事实层进记忆：被强行抱去洗澡记成事实原文，不写成“开心游进去”；主人手写的事实也有条目。"""
    def test_forced_bath_memory_text_and_flag(self):
        self.ledger("2026-12-07", [
            {"channel": "home", "op": "home_bath", "who": "他",
             "verbatim": "主人把你抱进浴盆，给你洗了澡", "at": self.now - 300,
             "event_id": "act-b1", "forced": True, "her_stance": "refuse",
             "fact": "bath", "her_line": "（缩在被肚里）主人听，我想听风，不洗澡"},
            {"channel": "home", "op": "home_bath", "who": "他",
             "verbatim": "主人给浴盆放了水，你开心地游进去拍水", "at": self.now - 200,
             "event_id": "act-b2", "forced": False, "her_stance": "accept", "fact": "bath"},
        ])
        ME.ensure_built(self.now)
        rows = [r for r in ME._events() if r.get("kind") == "bath"]
        self.assertEqual(len(rows), 2)
        f = [r for r in rows if r.get("ref") == "act-b1"][0]
        self.assertTrue(f.get("forced"))
        self.assertEqual(ME._fmt(f), "主人把你抱进浴盆，给你洗了澡")
        w = [r for r in rows if r.get("ref") == "act-b2"][0]
        self.assertFalse(w.get("forced"))
        self.assertEqual(ME._fmt(w), "主人给你放了洗澡水")
        items, _cov, _why = ME.retrieve("今天洗澡了吗", now=self.now + 60, topk=3)
        self.assertIn("抱进浴盆", "；".join(items))
        says = [r for r in ME._events() if r.get("kind") == "talk" and "不洗澡" in str(r.get("text"))]
        self.assertTrue(says)

    def test_manual_fact_goes_to_memory_and_recall(self):
        self.ledger("2026-12-07", [
            {"channel": "home", "op": "home_fact", "who": "他",
             "verbatim": "主人把你强行抱去洗澡了", "at": self.now - 120,
             "event_id": "fact-1", "fact": "manual", "mood_delta": 3},
        ])
        ME.ensure_built(self.now)
        rows = [r for r in ME._events() if r.get("kind") == "fact"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["text"], "主人把你强行抱去洗澡了")
        self.assertEqual(ME._fmt(rows[0]), "主人把你强行抱去洗澡了")
        items, _cov, _why = ME.retrieve("今天洗澡了吗", now=self.now + 60, topk=3)
        self.assertIn("强行抱去洗澡", "；".join(items))


class MemoryLockTest(Base):
    def test_concurrent_ensure_built_does_not_duplicate(self):
        import threading
        day = "2026-12-07"
        self.ledger(day, [
            {"channel": "home", "op": "home_play", "who": "小鲸",
             "verbatim": "绕着水草找了一圈", "at": self.now - 600},
            {"channel": "home", "op": "home_explore", "who": "小鲸",
             "verbatim": "翻了一遍又一遍", "at": self.now - 300},
        ])
        barrier = threading.Barrier(4)
        errs = []

        def run():
            try:
                barrier.wait(timeout=5)
                ME.ensure_built(self.now)
            except Exception as e:
                errs.append(e)

        ts = [threading.Thread(target=run) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        rows = ME._events()
        ids = [r.get("id") for r in rows]
        self.assertEqual(errs, [])
        self.assertEqual(len(ids), len(set(ids)))

    def test_consolidate_refreshes_when_day_grows(self):
        day = "2026-12-07"
        path = os.path.join(ME.LEDGER_ROOT, "events-%s.jsonl" % day)
        self.ledger(day, [
            {"channel": "home", "op": "home_play", "who": "小鲸",
             "verbatim": "把积木一块块叠起来", "at": self.now - 600},
        ])
        ME.ensure_built(self.now)
        rid = ME.consolidate(day)
        self.assertIn("积木", [r for r in ME._events() if r.get("id") == rid][0]["text"])
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"channel": "home", "op": "home_draw", "who": "小鲸",
                                "verbatim": "画了一个大圈圈", "at": self.now - 60},
                               ensure_ascii=False) + "\n")
        ME.ensure_built(self.now)
        ME.consolidate(day)
        days = [r for r in ME._events() if r.get("kind") == "day"]
        self.assertEqual(len(days), 1)
        self.assertIn("画了一个大圈圈", days[0]["text"])

    def test_door_wait_events_are_in_memory(self):
        day = "2026-12-07"
        self.ledger(day, [
            {"channel": "home", "op": "home_wait", "who": "小鲸",
             "verbatim": "游到门口看了看", "at": self.now - 100},
        ])
        ME.ensure_built(self.now)
        self.assertTrue(any(r.get("text") == "游到门口看了看" for r in ME._events()))


class PerfTest(Base):
    def test_retrieve_with_3000_events_is_fast(self):
        rows = []
        for i in range(3000):
            rows.append({"id": "e-%05d" % i, "at": self.now - i * 60, "day": "2026-12-07",
                         "kind": "play", "who": "小鲸", "text": "玩了第%d样东西" % i,
                         "salience": 40})
        for r in rows:
            ME._append(ME.EVENTS, r)
        t0 = time.time()
        ME.retrieve("我们一起玩过什么", now=self.now)
        cost = time.time() - t0
        self.assertLess(cost, 0.5)


if __name__ == "__main__":
    unittest.main()
