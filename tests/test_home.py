# -*- coding: utf-8 -*-
"""家的世界时钟：沙盒测试；只写临时目录，不碰线上状态和账本。"""
import json
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import home_world as HW
import home_lines as HL
import ledger_v1 as L
import satiety as S


class HomeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="xiaoyu-home-")
        os.makedirs(os.path.join(self.tmp, "ping"), exist_ok=True)
        self.saved = {
            "ROOT": HW.ROOT, "PING": HW.PING, "LEDGER": HW.LEDGER,
            "HOME_DIR": HW.HOME_DIR, "STATE": HW.STATE, "DAY_DIR": HW.DAY_DIR,
            "TRACES": HW.TRACES, "INBOX": HW.INBOX, "DONE_DIR": HW.DONE_DIR,
            "SAY_PENDING": HW.SAY_PENDING,
            "ENABLED": HW.ENABLED, "HEARTBEAT": HW.HEARTBEAT,
            "LROOT": L.ROOT, "LLOCK": L.LOCK,
            "SATIETY": S.STATE,
        }
        HW.ROOT = self.tmp
        HW.PING = os.path.join(self.tmp, "ping")
        HW.LEDGER = os.path.join(self.tmp, "ledger")
        HW.HOME_DIR = os.path.join(self.tmp, "home")
        HW.STATE = os.path.join(HW.HOME_DIR, "state.json")
        HW.DAY_DIR = os.path.join(HW.HOME_DIR, "day")
        HW.TRACES = os.path.join(HW.HOME_DIR, "traces")
        HW.INBOX = os.path.join(HW.HOME_DIR, "inbox")
        HW.DONE_DIR = os.path.join(HW.INBOX, "done")
        HW.SAY_PENDING = os.path.join(HW.HOME_DIR, "say_pending.json")
        HW.ENABLED = os.path.join(HW.HOME_DIR, "enabled")
        HW.HEARTBEAT = os.path.join(HW.HOME_DIR, "heartbeat.json")
        L.ROOT = HW.LEDGER
        L.LOCK = os.path.join(L.ROOT, ".ledger.lock")
        L._ID_INDEX.clear()
        S.STATE = os.path.join(self.tmp, "ping", "satiety.json")
        os.makedirs(HW.LEDGER, exist_ok=True)
        self._write("sleep.json", {"asleep": False})
        self._write("life.json", {"sleepy": 30, "lonely": 5})
        self._write("satiety.json", {"value": 65})
        self._write("last-human.json", {"at": time.time() - 3600})

    def tearDown(self):
        HW.ROOT = self.saved["ROOT"]; HW.PING = self.saved["PING"]; HW.LEDGER = self.saved["LEDGER"]
        HW.HOME_DIR = self.saved["HOME_DIR"]; HW.STATE = self.saved["STATE"]
        HW.DAY_DIR = self.saved["DAY_DIR"]; HW.TRACES = self.saved["TRACES"]
        HW.INBOX = self.saved["INBOX"]; HW.DONE_DIR = self.saved["DONE_DIR"]
        HW.SAY_PENDING = self.saved["SAY_PENDING"]
        HW.ENABLED = self.saved["ENABLED"]; HW.HEARTBEAT = self.saved["HEARTBEAT"]
        L.ROOT = self.saved["LROOT"]; L.LOCK = self.saved["LLOCK"]
        S.STATE = self.saved["SATIETY"]
        L._ID_INDEX.clear()

    def _write(self, name, obj):
        with open(os.path.join(HW.PING, name), "w", encoding="utf-8", newline="\n") as f:
            json.dump(obj, f, ensure_ascii=False)

    def _events(self, now):
        return [r for r in L.read("events", HW.day_key(now)) if r.get("channel") == "home"]


    def test_idle_plan_is_slightly_slower(self):
        import random
        vals = [HW._plan_minutes({"key": "bubble"}, {}, {"master_here": False},
                                 random.Random(i)) for i in range(40)]
        self.assertGreaterEqual(min(vals), 8 * 60)
        self.assertLessEqual(max(vals), 12 * 60)

    def test_tick_writes_state_and_is_idempotent(self):
        now = time.time()
        out = HW.tick_once(now=now)
        self.assertEqual(out["status"], "ok")
        self.assertTrue(os.path.exists(HW.STATE))
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertIn(st["place"], HW.PLACES)
        rows = self._events(now)
        self.assertGreaterEqual(len(rows), 1)
        self.assertEqual(rows[-1]["channel"], "home")
        self.assertEqual(rows[-1]["after"]["place"], st["place"])
        n = len(rows)
        HW.tick_once(now=now + 1)
        self.assertEqual(len(self._events(now)), n)

    def test_tick_records_recent_texts(self):
        now = time.time()
        HW.tick_once(now=now)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertTrue(st.get("recent_texts"))
        self.assertIn(st["last_text"], st["recent_texts"])

    def test_sleep_transition(self):
        now = time.time()
        HW.tick_once(now=now)
        self._write("sleep.json", {"asleep": True})
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "被窝")
        self.assertEqual(st["doing"], "睡觉")
        self.assertTrue(any(r.get("op") == "home_sleep" for r in self._events(now)))

    def test_sleep_turns_lamp_off_then_wake_turns_it_on(self):
        now = time.mktime((2026, 12, 14, 10, 0, 0, 0, 0, -1))
        HW.tick_once(now=now)
        self._write("sleep.json", {"asleep": True})
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertFalse(st["lamp"])
        row = [r for r in self._events(now) if r.get("op") == "home_sleep"][-1]
        self.assertFalse(row["after"]["lamp"])
        self.assertIn("灯", row["verbatim"])
        self._write("sleep.json", {"asleep": False})
        HW.tick_once(now=now + 4)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertTrue(st["lamp"])
        row = [r for r in self._events(now) if r.get("op") == "home_wake"][-1]
        self.assertIn("灯", row["verbatim"])

    def test_wake_at_night_keeps_lamp_off(self):
        now = time.mktime((2026, 12, 14, 3, 30, 0, 0, 0, -1))
        HW.tick_once(now=now)
        self._write("sleep.json", {"asleep": True})
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertFalse(st["lamp"])
        self._write("sleep.json", {"asleep": False})
        HW.tick_once(now=now + 4)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertFalse(st["lamp"])
        row = [r for r in self._events(now) if r.get("op") == "home_wake"][-1]
        self.assertNotIn("灯", row["verbatim"])

    def test_sleep_scared_keeps_lamp(self):
        now = time.time()
        HW.tick_once(now=now)
        with open(HW.STATE, encoding="utf-8") as f:
            st0 = json.load(f)
        st0["worry"] = {"text": "外面有动静", "at": now}
        with open(HW.STATE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(st0, f, ensure_ascii=False)
        self._write("sleep.json", {"asleep": True})
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertTrue(st["lamp"])
        row = [r for r in self._events(now) if r.get("op") == "home_sleep"][-1]
        self.assertIn("灯", row["verbatim"])

    def test_act_light_asleep_toggles_lamp(self):
        now = time.time()
        self._write("sleep.json", {"asleep": True})
        HW.tick_once(now=now)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertFalse(st["lamp"])
        st["lamp"] = True
        with open(HW.STATE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(st, f, ensure_ascii=False)
        self._drop("light", "lampS")
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertFalse(st["lamp"])
        row = [r for r in self._events(now) if r.get("event_id") == "act-lampS"][0]
        self.assertEqual(row["op"], "home_quiet")
        self.assertIn(row["verbatim"], HL.POOLS["act_light_off_sleep"][0][1])

    def test_note_inbox_is_consumed(self):
        now = time.time()
        HW.tick_once(now=now)
        os.makedirs(HW.INBOX, exist_ok=True)
        uid = "abc123"
        with open(os.path.join(HW.INBOX, uid + ".json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"action": "note", "text": "给你带了小饼干", "id": uid}, f, ensure_ascii=False)
        HW.tick_once(now=now + 3)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        note = st["door"]["note_for_her"]
        self.assertEqual(note["text"], "给你带了小饼干")
        self.assertIn(note["status"], ("pending", "seen"))
        self.assertTrue(any(r.get("event_id") == "act-" + uid for r in self._events(now)))
        self.assertFalse(os.path.exists(os.path.join(HW.INBOX, uid + ".json")))
        self.assertTrue(os.path.exists(os.path.join(HW.DONE_DIR, uid + ".json")))

    def _drop(self, action, uid, text=""):
        os.makedirs(HW.INBOX, exist_ok=True)
        with open(os.path.join(HW.INBOX, uid + ".json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"action": action, "text": text, "id": uid}, f, ensure_ascii=False)

    def _sat(self):
        with open(S.STATE, encoding="utf-8") as f:
            return json.load(f)

    def test_act_feed_raises_satiety(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop("feed", "feed1")
        HW.tick_once(now=now + 3)
        self.assertGreaterEqual(self._sat()["value"], 85)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-feed1"]
        self.assertEqual(rows[0]["op"], "home_feed")

    def test_act_feed_refuses_when_full(self):
        now = time.time()
        self._write("satiety.json", {"value": 95, "at": now})
        HW.tick_once(now=now)
        self._drop("feed", "feed2")
        HW.tick_once(now=now + 3)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-feed2"]
        self.assertEqual(rows[0]["op"], "home_decline")
        self.assertGreaterEqual(self._sat()["value"], 90)

    def test_act_feed_asleep_then_wake_eats(self):
        now = time.time()
        # 饭点窗口会先按饭点压力压低饱食度，起点固定为刚喂过，避免结果随钟点变化
        self._write("satiety.json", {"value": 65, "last_feed_at": now})
        self._write("sleep.json", {"asleep": True})
        HW.tick_once(now=now)
        self._drop("feed", "feed3")
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["food_for_her"]["status"], "pending")
        before = self._sat()["value"]
        rows = [r for r in self._events(now) if r.get("event_id") == "act-feed3"]
        self.assertEqual(rows[0]["op"], "home_quiet")
        self._write("sleep.json", {"asleep": False})
        HW.tick_once(now=now + 4)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["food_for_her"]["status"], "eaten")
        self.assertGreater(self._sat()["value"], before + 15)
        self.assertTrue(any(r.get("op") == "home_feed" and r.get("event_id", "").startswith("tick-")
                            for r in self._events(now)))

    def test_act_pester_sit_hides(self):
        now = time.time()
        HW.tick_once(now=now)
        for i, uid in enumerate(("sit1", "sit2", "sit3")):
            self._drop("sit", uid)
            HW.tick_once(now=now + i + 1)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-sit3"]
        self.assertEqual(rows[0]["op"], "home_avoid")
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "篮子")
        self.assertEqual(st["doing"], "躲着")

    def test_act_sit_line_matches_pose(self):
        now = time.time()
        HW.tick_once(now=now)
        for i, uid in enumerate(("sitA", "sitB")):
            self._drop("sit", uid)
            HW.tick_once(now=now + i + 1)
            st = json.load(open(HW.STATE, encoding="utf-8"))
            row = [r for r in self._events(now) if r.get("event_id") == "act-" + uid][0]
            text = row["verbatim"]
            if "篮子" in text:
                self.assertEqual(st["place"], "篮子")
                self.assertEqual(st["activity_key"], "basket")
            else:
                self.assertEqual(st["place"], "窗边")
                self.assertEqual(st["activity_key"], "glass")
                self.assertEqual(st["doing"], "看主人")

    def test_act_feed_lands_on_swim_pose(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop("feed", "feedP")
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "水里")
        self.assertEqual(st["activity_key"], "swim")
        self.assertEqual(st["doing"], "吃饼干")

    def test_act_poke_turns_to_glass(self):
        now = time.time()
        HW.tick_once(now=now)
        with open(HW.STATE, encoding="utf-8") as f:
            st0 = json.load(f)
        st0.update({"place": "水里", "doing": "游泳", "activity_key": "swim"})
        with open(HW.STATE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(st0, f, ensure_ascii=False)
        self._drop("poke", "pokeA")
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "窗边")
        self.assertEqual(st["activity_key"], "glass")
        self.assertEqual(st["doing"], "看主人")
        rows = [r for r in self._events(now) if r.get("event_id") == "act-pokeA"]
        self.assertEqual(rows[0]["op"], "home_act")

    def test_act_poke_asleep_stays_quiet(self):
        now = time.time()
        self._write("sleep.json", {"asleep": True})
        HW.tick_once(now=now)
        self._drop("poke", "pokeS")
        HW.tick_once(now=now + 2)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-pokeS"]
        self.assertEqual(rows[0]["op"], "home_quiet")

    def test_act_bubble_join_sets_play(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_dec("bubble", "bub1", "join")
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "水里")
        self.assertEqual(st["activity_key"], "bubble")
        self.assertEqual(st["last_play"]["kind"], "bubble")
        rows = [r for r in self._events(now) if r.get("event_id") == "act-bub1"]
        self.assertEqual(rows[0]["op"], "home_act")
        self.assertIn("泡泡", rows[0]["verbatim"])

    def test_act_bubble_without_decision_falls_back(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop("bubble", "bubX")
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["activity_key"], "bubble")
        self.assertEqual(st["last_play"]["kind"], "bubble")
        rows = [r for r in self._events(now) if r.get("event_id") == "act-bubX"]
        self.assertEqual(rows[0]["op"], "home_act")

    def test_act_peekaboo_hide_then_peek(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_dec("peekaboo", "pkb1", "hide")
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "篮子")
        self.assertEqual(st["doing"], "藏猫猫")
        self.assertEqual(st["last_play"]["kind"], "peekaboo")
        self._drop_dec("peekaboo", "pkb2", "peek")
        HW.tick_once(now=now + 4)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "篮子")
        self.assertEqual(st["doing"], "探出头")
        self.assertEqual(st["activity_key"], "peek")
        rows = [r for r in self._events(now) if r.get("event_id") == "act-pkb2"]
        self.assertEqual(rows[0]["op"], "home_act")

    def test_act_tickle_laugh_spins(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_dec("tickle", "tkl1", "laugh")
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "水里")
        self.assertEqual(st["activity_key"], "spin")
        self.assertEqual(st["doing"], "笑得打滚")
        rows = [r for r in self._events(now) if r.get("event_id") == "act-tkl1"]
        self.assertEqual(rows[0]["op"], "home_act")

    def test_act_sing_ignore_leaves_no_play(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_dec("sing", "singI", "ignore")
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertNotIn("last_play", st)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-singI"]
        self.assertEqual(rows[0]["op"], "home_quiet")

    def test_act_tickle_asleep_is_quiet(self):
        now = time.time()
        self._write("sleep.json", {"asleep": True})
        HW.tick_once(now=now)
        self._drop("tickle", "tklS")
        HW.tick_once(now=now + 2)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-tklS"]
        self.assertEqual(rows[0]["op"], "home_quiet")
        self.assertTrue(any(w in rows[0]["verbatim"] for w in ("睡", "醒")))

    def test_play_first_round_hides_and_saves_her_line(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_play("peekaboo", "plA", "hide", 1,
                        line="（钻进篮子）主人来找我呀")
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "篮子")
        self.assertEqual(st["activity_key"], "hide")
        self.assertEqual(st["last_play"]["kind"], "peekaboo")
        rows = [r for r in self._events(now) if r.get("event_id") == "act-plA"]
        self.assertEqual(rows[0]["op"], "home_act")
        self.assertIn("主人来找我呀", rows[0].get("her_line") or "")

    def test_play_later_round_uses_master_words(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_play("peekaboo", "plB", "peek", 2, text="敲敲篮子")
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["activity_key"], "peek")
        rows = [r for r in self._events(now) if r.get("event_id") == "act-plB"]
        self.assertEqual(rows[0]["op"], "home_quiet")
        self.assertIn("主人", rows[0]["verbatim"])
        self.assertIn("敲敲篮子", rows[0]["verbatim"])

    def test_play_without_model_reply_ends_quietly(self):
        now = time.time()
        HW.tick_once(now=now)
        st0 = json.load(open(HW.STATE, encoding="utf-8"))
        self._drop_play("bubble", "plC", None, 3)
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["activity_key"], st0["activity_key"])
        rows = [r for r in self._events(now) if r.get("event_id") == "act-plC"]
        self.assertEqual(rows[0]["op"], "home_quiet")
        self.assertIn("玩累", rows[0]["verbatim"])

    def test_play_while_asleep_stays_quiet(self):
        now = time.time()
        self._write("sleep.json", {"asleep": True})
        HW.tick_once(now=now)
        self._drop_play("bubble", "plD", "blow", 2, text="把泡泡吹大")
        HW.tick_once(now=now + 2)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-plD"]
        self.assertEqual(rows[0]["op"], "home_quiet")
        self.assertTrue(any(w in rows[0]["verbatim"] for w in ("睡", "醒")))

    def test_play_moves_all_map_to_existing_scenes(self):
        known = {"bubble", "swim", "spin", "hide", "peek", "sing"}
        self.assertEqual(set(HW.PLAY_MOVES), {"bubble", "peekaboo", "sing", "tickle"})
        for kind, moves in HW.PLAY_MOVES.items():
            self.assertIn(kind, HW.ACTIONS)
            for do, (key, place, doing, _hold, secs) in moves.items():
                self.assertIn(key, known, "%s/%s" % (kind, do))
                self.assertIn(place, HW.PLACES, "%s/%s" % (kind, do))
                self.assertTrue(doing, "%s/%s" % (kind, do))
                self.assertGreater(secs, 0)

    def test_light_off_when_scared_hides_in_basket(self):
        now = time.time()
        self._write("life.json", {"sleepy": 30, "lonely": 85})
        HW.tick_once(now=now)
        self._drop("light", "lightP")
        HW.tick_once(now=now + 2)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertFalse(st["lamp"])
        self.assertEqual(st["place"], "篮子")
        self.assertEqual(st["doing"], "躲着")
        row = [r for r in self._events(now) if r.get("event_id") == "act-lightP"][0]
        self.assertIn("篮子", row["verbatim"])

    def test_act_light_toggles(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop("light", "light1")
        HW.tick_once(now=now + 2)
        self.assertFalse(json.load(open(HW.STATE, encoding="utf-8"))["lamp"])
        self._drop("light", "light2")
        HW.tick_once(now=now + 4)
        self.assertTrue(json.load(open(HW.STATE, encoding="utf-8"))["lamp"])

    def test_act_bath_while_asleep_is_quiet(self):
        now = time.time()
        self._write("sleep.json", {"asleep": True})
        HW.tick_once(now=now)
        self._drop("bath", "bath1")
        HW.tick_once(now=now + 2)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-bath1"]
        self.assertEqual(rows[0]["op"], "home_quiet")
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "被窝")

    def test_note_seen_text_reaches_chat(self):
        now = time.time()
        HW.tick_once(now=now)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        st["door"]["note_for_her"] = {"text": "今晚早点睡", "status": "seen",
                                      "seen_at": now}
        with open(HW.STATE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(st, f, ensure_ascii=False)
        text = HW.prompt_text("", now=now + 60)
        self.assertIn("今晚早点睡", text)
        later = HW.prompt_text("", now=now + 4 * 3600)
        self.assertNotIn("今晚早点睡", later)

    def test_pending_note_text_not_leaked(self):
        now = time.time()
        HW.tick_once(now=now)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        st["door"]["note_for_her"] = {"text": "偷偷藏起来", "status": "pending",
                                      "at": now}
        with open(HW.STATE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(st, f, ensure_ascii=False)
        text = HW.prompt_text("", now=now + 60)
        self.assertIn("还没看", text)
        self.assertNotIn("偷偷藏起来", text)

    def test_see_note_verb_quotes_text(self):
        now = time.time()
        st = {"place": "门口", "doing": "等主人", "holding": "小黄鸭",
              "activity_key": "door", "toys": {}, "shelf": [], "worry": None,
              "door": {"note_for_her": {"text": "明天吃大白饭", "status": "pending"}}}
        verb = HW._see_note(st, {"asleep": False}, now, HW._rng("note"))
        self.assertIn("明天吃大白饭", verb)
        self.assertEqual(st["door"]["note_for_her"]["status"], "seen")

    def test_play_exchanges_feed_chat(self):
        now = time.time()
        HW.tick_once(now=now)
        L.append("events", {
            "at": now + 1, "day": HW.day_key(now), "channel": "home",
            "event_id": "act-play-1", "op": "home_quiet", "who": "他",
            "verbatim": "主人：再吹一个", "her_line": "（安静盯着水）泡泡还在发光呢~",
            "place": "水里", "doing": "吹泡泡",
        }, day=HW.day_key(now))
        L.append("events", {
            "at": now + 1, "day": HW.day_key(now), "channel": "home",
            "event_id": "tick-play-2", "op": "home_play", "who": "小鲸",
            "verbatim": "把积木一块块叠起来", "her_line": "（搭高高）主人你看！",
            "place": "水里", "doing": "叠积木",
        }, day=HW.day_key(now))
        ex = HW.play_exchanges(now + 2, minutes=30, limit=3)
        self.assertEqual(len(ex), 1)
        self.assertEqual(ex[0]["her"], "（安静盯着水）泡泡还在发光呢~")
        self.assertEqual(ex[0]["master"], "再吹一个")
        text = HW.prompt_text("", now=now + 2)
        self.assertIn("再吹一个", text)
        self.assertIn("泡泡还在发光呢", text)
        self.assertIn("别否认", text)

    def test_prompt_text_carries_recent_avoid(self):
        now = time.time()
        HW.tick_once(now=now)
        L.append("events", {
            "at": now - 60, "day": HW.day_key(now), "channel": "home",
            "event_id": "avoid-1", "op": "home_avoid", "who": "他",
            "verbatim": "你窝在篮子里，不太想动",
            "place": "篮子", "doing": "藏猫猫",
        }, day=HW.day_key(now))
        text = HW.prompt_text("小鲸不想动吗", now=now + 1)
        self.assertIn("刚才在缸边：你窝在篮子里，不太想动", text)
        self.assertIn("别反着说", text)

    def test_prompt_text_mentions_dark_lamp(self):
        now = time.time()
        HW.tick_once(now=now)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        st["lamp"] = False
        with open(HW.STATE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(st, f, ensure_ascii=False)
        text = HW.prompt_text("", now=now + 60)
        self.assertIn("灯关着", text)

    def test_prompt_text_is_compact(self):
        now = time.time()
        HW.tick_once(now=now)
        text = HW.prompt_text("你在干嘛", now=now)
        self.assertIn("此刻在家", text)
        self.assertIn("你在", text)
        self.assertLess(len(text), 500)

    def test_highlights_and_recent_prompt(self):
        now = time.time()
        HW.tick_once(now=now)
        L.append("events", {
            "at": now, "day": HW.day_key(now), "channel": "home",
            "event_id": "tick-test-highlight", "op": "home_collect",
            "who": "小鲸", "verbatim": "在缸底捡到一块蓝石头",
            "place": "水里", "doing": "捡石头",
        }, day=HW.day_key(now))
        hs = HW.highlights(now, limit=5)
        self.assertTrue(any(h["text"] == "在缸底捡到一块蓝石头" for h in hs))
        text = HW.prompt_text("", now, with_recent=True)
        self.assertIn("在缸底捡到一块蓝石头", text)
        always = HW.prompt_text("主人你好", now)
        self.assertIn("今天在家发生过", always)
        self.assertIn("在缸底捡到一块蓝石头", always)

    def test_draw_svg(self):
        svg = HW._draw_svg(time.time(), HW._rng("x"))
        self.assertTrue(svg.startswith("<svg"))
        self.assertIn("</svg>", svg)
        self.assertLess(len(svg), 20000)

    def test_day_data(self):
        now = time.time()
        HW.tick_once(now=now)
        d = HW.build_day(HW.day_key(now))
        self.assertGreaterEqual(d["count"], 1)
        self.assertTrue(d["cards"]["different"])

    def test_day_items_carry_event_and_her_speech(self):
        now = time.time()
        L.append("events", {
            "at": now, "day": HW.day_key(now), "channel": "home",
            "event_id": "speech-test-1", "op": "home_avoid", "who": "小鲸",
            "verbatim": "你把小黄鸭抱紧，缩进篮子",
            "her_line": "（缩得紧）唔……",
        }, day=HW.day_key(now))
        d = HW.build_day(HW.day_key(now))
        last = [x for x in d["items"] if x["text"] == "我把小黄鸭抱紧，缩进篮子"][-1]
        self.assertEqual(last["line"], "（缩得紧）唔……")

    def test_expire_door(self):
        now = time.time()
        st = {"door": {"master_sat_at": now - 7 * 3600,
                       "trace_for_master": {"at": now - 80 * 3600, "seen_at": 0}}}
        HW._expire_door(st, now)
        self.assertNotIn("master_sat_at", st["door"])
        self.assertNotIn("trace_for_master", st["door"])
        st2 = {"door": {"master_sat_at": now - 3600,
                        "trace_for_master": {"at": now - 3600, "seen_at": now - 1800}}}
        HW._expire_door(st2, now)
        self.assertIn("master_sat_at", st2["door"])
        self.assertIn("trace_for_master", st2["door"])

    def test_day_cards_do_not_repeat_event(self):
        now = time.time()
        HW.tick_once(now=now)
        L.append("events", {
            "at": now, "day": HW.day_key(now), "channel": "home",
            "event_id": "voice-test-1", "op": "home_voice", "who": "小鲸",
            "verbatim": "喊你来门口看", "trace_url": "/home/traces/voice-x.mp3",
        }, day=HW.day_key(now))
        d = HW.build_day(HW.day_key(now))
        you = d["cards"]["for_you"]
        diff = d["cards"]["different"]
        self.assertIsNotNone(you)
        if diff:
            same = diff["at"] == you["at"] and diff["op"] == you["op"]
            self.assertFalse(same and diff.get("notable"))

    def test_disabled_switch(self):
        now = time.time()
        os.makedirs(HW.HOME_DIR, exist_ok=True)
        with open(HW.ENABLED, "w", encoding="utf-8", newline="\n") as f:
            f.write("0")
        out = HW.tick_once(now=now)
        self.assertEqual(out["status"], "disabled")
        self.assertFalse(os.path.exists(HW.STATE))

    def _apply(self, key, st, ctx, now):
        return HW._apply_plan(st, dict(HW.BY_KEY[key]), ctx, now, HW._rng("t-" + key))

    def test_ball_moves_the_toy(self):
        now = time.time()
        ctx = HW.read_context(now)
        st = HW.default_state(now, ctx)
        verb, trace = self._apply("ball", st, ctx, now)
        self.assertTrue(verb)
        self.assertIn(st["toys"]["blue_ball"]["state"],
                      ("篮子边", "石头旁边", "水草旁", "老地方"))
        self.assertIsNone(trace)

    def test_duck_hide_and_seek_moves_the_duck(self):
        now = time.time()
        ctx = HW.read_context(now)
        st = HW.default_state(now, ctx)
        verb, _ = self._apply("peek", st, ctx, now)
        self.assertTrue(verb)
        self.assertIn(st["toys"]["duck"]["place"], ("篮子边", "水草旁", "石头旁边", "浴盆边"))

    def test_knock_collapses_the_tower(self):
        now = time.time()
        ctx = HW.read_context(now)
        st = HW.default_state(now, ctx)
        st["toys"]["blocks"] = {"stack": 5, "stable": True}
        verb, _ = self._apply("knock", st, ctx, now)
        self.assertTrue(verb)
        self.assertEqual(st["toys"]["blocks"]["stack"], 0)
        self.assertFalse(st["toys"]["blocks"]["stable"])

    def test_count_and_listen_write_sentences(self):
        now = time.time()
        ctx = HW.read_context(now)
        st = HW.default_state(now, ctx)
        for key in ("count", "listen", "sing", "spin", "float", "weeds", "comfort"):
            verb, _ = self._apply(key, st, ctx, now)
            self.assertTrue(verb, key)
            self.assertNotIn("{", verb, key)

    def test_knock_only_when_tower_is_up(self):
        now = time.time()
        ctx = HW.read_context(now)
        st = HW.default_state(now, ctx)
        st["toys"]["blocks"] = {"stack": 1, "stable": True}
        picks = {HW.choose_plan(st, ctx, "s%d" % i)["key"] for i in range(300)}
        self.assertNotIn("knock", picks)
        st["toys"]["blocks"] = {"stack": 5, "stable": True}
        picks = [HW.choose_plan(st, ctx, "s%d" % i)["key"] for i in range(300)]
        self.assertIn("knock", picks)
        self.assertGreaterEqual(len(set(picks)), 8)

    def test_home_action_resets_loneliness_clock(self):
        now = time.time()
        self._write("last-human.json", {"at": now - 3 * 3600})
        HW.tick_once(now=now)
        self._drop("sit", "sit-here")
        HW.tick_once(now=now + 5)
        with open(os.path.join(HW.PING, "last-human.json"), encoding="utf-8") as f:
            at = json.load(f)["at"]
        self.assertGreaterEqual(at, now)

    def test_context_prefers_fresh_life_belly(self):
        now = time.time()
        self._write("satiety.json", {"value": 20})
        self._write("life.json", {"sleepy": 30, "lonely": 5, "belly": 90,
                                  "updated_at": now - 60})
        self.assertEqual(round(HW.read_context(now)["belly"]), 90)
        # 聊天喂饭会立刻写更新的 satiety.json；比旧的 life.json 新，要听 satiety 的
        self._write("satiety.json", {"value": 94, "at": now - 10})
        self._write("life.json", {"sleepy": 30, "lonely": 5, "belly": 34,
                                  "updated_at": now - 60})
        self.assertEqual(round(HW.read_context(now)["belly"]), 94)
        self._write("life.json", {"sleepy": 30, "lonely": 5, "belly": 90,
                                  "updated_at": now - 3600})
        self.assertEqual(round(HW.read_context(now)["belly"]), 94)

    def _desires(self):
        os.makedirs(os.path.join(HW.ROOT, "persona"), exist_ok=True)
        with open(os.path.join(HW.ROOT, "persona", "desires.json"), "w",
                  encoding="utf-8", newline="\n") as f:
            json.dump({"desires": [
                {"id": 1, "text": "大白饭", "weight": 5, "base": 3,
                 "satisfied_by": ["feed"]},
                {"id": 2, "text": "被主人抱着贴着", "weight": 4, "base": 2,
                 "satisfied_by": ["pet"]}]}, f, ensure_ascii=False)

    def _intent(self, do, uid, line=""):
        os.makedirs(HW.INBOX, exist_ok=True)
        with open(os.path.join(HW.INBOX, uid + ".json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"kind": "intent", "do": do, "line": line, "id": uid,
                       "at": time.time()}, f, ensure_ascii=False)

    def _drop_dec(self, action, uid, do, line=""):
        os.makedirs(HW.INBOX, exist_ok=True)
        with open(os.path.join(HW.INBOX, uid + ".json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"action": action, "text": "", "id": uid,
                       "decision": {"do": do, "line": line}}, f, ensure_ascii=False)

    def _drop_play(self, kind, uid, do=None, round_no=1, text="", line=""):
        os.makedirs(HW.INBOX, exist_ok=True)
        rec = {"action": kind, "text": text, "id": uid,
               "play": {"kind": kind, "round": round_no}}
        if do:
            rec["decision"] = {"do": do, "line": line,
                               "options": ["敲敲篮子"], "end": False}
        with open(os.path.join(HW.INBOX, uid + ".json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(rec, f, ensure_ascii=False)

    def _expire(self, now):
        with open(HW.STATE, encoding="utf-8") as f:
            st = json.load(f)
        st["do_until"] = now - 1
        with open(HW.STATE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(st, f, ensure_ascii=False)

    def test_her_want_master_with_master_here_goes_to_glass(self):
        now = time.time()
        self._desires()
        self._write("desire-state.json", {"levels": {"1": 1.0, "2": 4.2}})
        self._write("last-human.json", {"at": now - 60})
        HW.tick_once(now=now)
        self._expire(now)
        self._intent("want_master", "wm1")
        HW.tick_once(now=now + 5)
        with open(HW.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st["activity_key"], "ask")
        self.assertEqual(st["place"], "窗边")
        rows = [r for r in self._events(now) if r.get("op") == "home_ask"]
        self.assertTrue(rows)
        self.assertEqual(rows[-1].get("her"), "want_master")

    def test_her_want_master_while_alone_waits_at_door(self):
        now = time.time()
        self._write("last-human.json", {"at": now - 3 * 3600})
        HW.tick_once(now=now)
        self._expire(now)
        self._intent("want_master", "wm2")
        HW.tick_once(now=now + 5)
        with open(HW.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st["activity_key"], "door")
        self.assertEqual(st["place"], "门口")
        rows = [r for r in self._events(now) if r.get("op") == "home_wait"]
        self.assertTrue(rows)
        self.assertEqual(rows[-1].get("her"), "want_master")

    def test_her_show_intent_brings_treasure_to_glass(self):
        now = time.time()
        self._write("last-human.json", {"at": now - 60})
        HW.tick_once(now=now)
        self._expire(now)
        self._intent("show", "show1", "（举着蓝石头）看！")
        HW.tick_once(now=now + 5)
        with open(HW.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st["activity_key"], "show")
        self.assertEqual(st["place"], "窗边")
        self.assertIn(st.get("holding"), HW.SHELF_NAMES)
        rows = [r for r in self._events(now) if r.get("op") == "home_act"]
        self.assertTrue(rows)
        self.assertEqual(rows[-1].get("her"), "show")
        self.assertEqual(rows[-1].get("her_line"), "（举着蓝石头）看！")

    def test_her_invite_intent_starts_play_invite(self):
        now = time.time()
        self._write("last-human.json", {"at": now - 60})
        HW.tick_once(now=now)
        self._expire(now)
        self._intent("invite", "inv1")
        HW.tick_once(now=now + 5)
        with open(HW.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st["activity_key"], "invite")
        self.assertEqual(st["doing"], "邀主人玩")
        rows = [r for r in self._events(now) if r.get("op") == "home_act"]
        self.assertTrue(rows)
        self.assertEqual(rows[-1].get("her"), "invite")

    def test_her_chosen_activity_is_used(self):
        now = time.time()
        HW.tick_once(now=now)
        self._expire(now)
        self._intent("ball", "ball1")
        HW.tick_once(now=now + 5)
        with open(HW.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st["activity_key"], "ball")
        rows = [r for r in self._events(now) if r.get("op") == "home_play"]
        self.assertTrue(rows)
        self.assertEqual(rows[-1].get("her"), "ball")

    def test_stale_intent_is_ignored(self):
        now = time.time()
        ctx = HW.read_context(now)
        st = HW.default_state(now, ctx)
        st["intent"] = {"do": "ball", "at": now - 11 * 60}
        plan = HW._next_plan(st, ctx, now, "x")
        self.assertNotIn("her_do", plan)

    def test_her_feed_refusal_respected_even_when_hungry(self):
        now = time.time()
        self._write("satiety.json", {"value": 20, "at": now})
        HW.tick_once(now=now)
        self._drop_dec("feed", "fd-refuse", "refuse")
        HW.tick_once(now=now + 3)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-fd-refuse"]
        self.assertEqual(rows[0]["op"], "home_decline")
        self.assertEqual(rows[0].get("her"), "refuse")
        self.assertLess(self._sat()["value"], 40)

    def test_her_feed_accept_even_when_full(self):
        now = time.time()
        self._write("satiety.json", {"value": 95, "at": now})
        HW.tick_once(now=now)
        self._drop_dec("feed", "fd-accept", "accept")
        HW.tick_once(now=now + 3)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-fd-accept"]
        self.assertEqual(rows[0]["op"], "home_feed")
        self.assertEqual(rows[0].get("her"), "accept")

    def test_her_bad_line_falls_back_to_pool(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_dec("toy", "toy-line", "play", line="你游过去找鸭子，他在旁边看着")
        HW.tick_once(now=now + 3)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-toy-line"]
        self.assertTrue(rows)
        self.assertIn("主人", rows[0]["verbatim"])
        self.assertNotIn("他在旁边", rows[0]["verbatim"])

    def test_her_line_kept_out_of_home_narration(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_dec("look", "look-line", "come", line="你游到玻璃前，想看清楚主人")
        HW.tick_once(now=now + 3)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-look-line"]
        self.assertEqual(rows[0].get("her_line"), "（游到玻璃前，想看清楚主人）")
        self.assertNotEqual(rows[0]["verbatim"], "（游到玻璃前，想看清楚主人）")
        self.assertIn("主人", rows[0]["verbatim"])

    def test_act_event_carries_her_speech_for_desktop(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_dec("poke", "poke-speech", "look", line="（歪头）嗯？")
        HW.tick_once(now=now + 2)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-poke-speech"]
        self.assertEqual(rows[0].get("her_line"), "（歪头）嗯？")
        with open(HW.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st.get("last_event_id"), "act-poke-speech")
        self.assertEqual(st.get("last_her_line"), "（歪头）嗯？")
        self.assertEqual(HW.state_payload()["last_her_line"], "（歪头）嗯？")

    def test_her_chosen_activity_speech_not_in_home_narration(self):
        now = time.time()
        HW.tick_once(now=now)
        self._expire(now)
        self._intent("ball", "ball-say", line="（拍球）看！")
        HW.tick_once(now=now + 5)
        rows = [r for r in self._events(now) if r.get("op") == "home_play"]
        self.assertTrue(rows)
        self.assertNotEqual(rows[-1]["verbatim"], "（拍球）看！")
        self.assertEqual(rows[-1].get("her_line"), "（拍球）看！")
        with open(HW.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st.get("last_her_line"), "（拍球）看！")

    def test_silent_decision_has_no_her_line(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_dec("poke", "poke-silent", "look")
        HW.tick_once(now=now + 2)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-poke-silent"]
        self.assertNotIn("her_line", rows[0])
        with open(HW.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st.get("last_her_line"), "")

    def test_her_poke_ignore_keeps_activity(self):
        now = time.time()
        HW.tick_once(now=now)
        with open(HW.STATE, encoding="utf-8") as f:
            before = json.load(f)["activity_key"]
        self._drop_dec("poke", "poke-ig", "ignore", line="你装作没感觉到")
        HW.tick_once(now=now + 2)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-poke-ig"]
        self.assertEqual(rows[0]["op"], "home_quiet")
        self.assertEqual(rows[0].get("her"), "ignore")
        self.assertEqual(rows[0].get("her_line"), "（装作没感觉到）")
        self.assertNotEqual(rows[0]["verbatim"], "（装作没感觉到）")
        with open(HW.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st["activity_key"], before)

    def test_her_pet_dodge_is_quiet(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_dec("pet", "pet-dg", "dodge")
        HW.tick_once(now=now + 2)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-pet-dg"]
        self.assertEqual(rows[0]["op"], "home_quiet")
        self.assertEqual(rows[0].get("her"), "dodge")

    def test_her_pet_nuzzle_goes_glass(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_dec("pet", "pet-nz", "nuzzle", line="你凑过去让主人摸")
        HW.tick_once(now=now + 2)
        rows = [r for r in self._events(now) if r.get("event_id") == "act-pet-nz"]
        self.assertEqual(rows[0]["op"], "home_act")
        self.assertEqual(rows[0].get("her_line"), "（凑过去让主人摸）")
        self.assertNotEqual(rows[0]["verbatim"], "（凑过去让主人摸）")
        with open(HW.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st["activity_key"], "glass")

    def test_asleep_beats_her_decision(self):
        now = time.time()
        self._write("satiety.json", {"value": 40, "at": now})
        self._write("sleep.json", {"asleep": True})
        HW.tick_once(now=now)
        self._drop_dec("feed", "fd-sleep", "accept")
        HW.tick_once(now=now + 2)
        with open(HW.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st["food_for_her"]["status"], "pending")
        rows = [r for r in self._events(now) if r.get("event_id") == "act-fd-sleep"]
        self.assertEqual(rows[0]["op"], "home_quiet")

    def test_sanitize_her_line_rules(self):
        self.assertEqual(HW.sanitize_her_line("你游到玻璃前"), "（游到玻璃前）")
        self.assertEqual(HW.sanitize_her_line("“你缩进篮子里”"), "（缩进篮子里）")
        self.assertEqual(HW.sanitize_her_line("（摇摇头）不要"), "（摇摇头）不要")
        self.assertEqual(HW.sanitize_her_line("(摇摇头)"), "（摇摇头）")
        self.assertEqual(HW.sanitize_her_line("（摇头）你不要走"), "（摇头）你不要走")
        self.assertEqual(HW.sanitize_her_line("我游过去"), "“我游过去”")
        self.assertEqual(HW.sanitize_her_line("（尾巴甩甩）唔،别碰我"),
                         "（尾巴甩甩）唔，别碰我")
        self.assertFalse(HW.sanitize_her_line("你" + "啊" * 60))
        self.assertFalse(HW.sanitize_her_line("你看着他"))
        self.assertFalse(HW.sanitize_her_line("你游到 glass 前"))
        self.assertFalse(HW.sanitize_her_line(""))

    def test_page_text_parenthesizes_description(self):
        self.assertEqual(HW.page_text("你继续看着窗外", "home_quiet"),
                         "我继续看着窗外")
        self.assertEqual(HW.page_text("（摇头）不要", "home_quiet"), "（摇头）不要")
        self.assertEqual(HW.page_text("（你摇头）不要", "home_quiet"), "（我摇头）不要")
        self.assertEqual(HW.page_text("“嗯？你又来啦”", "home_quiet"),
                         "“嗯？你又来啦”")
        self.assertEqual(HW.page_text("（甩甩）唔،别碰我", "home_quiet"),
                         "（甩甩）唔，别碰我")
        self.assertEqual(HW.page_text("来看看我呀", "home_voice"), "来看看我呀")

    def test_negative_emotion_keeps_her_from_welcoming(self):
        now = time.time()
        self._write("emotion.json", {
            "since": 0, "seen": [], "promises": [],
            "episodes": [{"type": "anger", "target": "主人", "cause": "被笑了",
                          "op": "tease", "at": now - 30, "i0": 0.8, "reps": 1,
                          "resolved": False, "born": now - 30}],
            "updated": now - 30})
        HW.tick_once(now=now)
        self._drop("sit", "sit-neg")
        HW.tick_once(now=now + 5)
        with open(HW.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st["place"], "篮子")
        self.assertEqual(st["doing"], "探出头")


    def test_prompt_text_only_mentions_fresh_unseen_door_trace(self):
        now = time.time()
        st = HW.default_state(now)
        st["door"]["trace_for_master"] = {"text": "把蓝石头推到门口",
                                          "at": now - 20 * 3600,
                                          "seen_at": now - 19 * 3600}
        HW.write_json(HW.STATE, st)
        self.assertNotIn("蓝石头推到门口", HW.prompt_text("", now))
        st["door"]["trace_for_master"] = {"text": "把蓝石头推到门口",
                                          "at": now - 600, "seen_at": 0}
        HW.write_json(HW.STATE, st)
        self.assertIn("蓝石头推到门口", HW.prompt_text("", now))

    def test_chat_sleep_updates_home_scene_immediately(self):
        now = time.mktime((2026, 12, 15, 23, 50, 0, 0, 0, -1))
        HW.tick_once(now=now)
        self._write("sleep.json", {"asleep": True})
        self.assertTrue(HW.sync_chat_sleep(now + 1))
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "被窝")
        self.assertEqual(st["doing"], "睡觉")
        self.assertFalse(st["lamp"])
        sleeps = [r for r in self._events(now + 1) if r.get("op") == "home_sleep"]
        self.assertEqual(len(sleeps), 1)
        HW.tick_once(now=now + 60)
        sleeps = [r for r in self._events(now + 60) if r.get("op") == "home_sleep"]
        self.assertEqual(len(sleeps), 1)

    def test_chat_wake_updates_home_scene_immediately(self):
        now = time.mktime((2026, 12, 15, 10, 0, 0, 0, 0, -1))
        HW.tick_once(now=now)
        self._write("sleep.json", {"asleep": True})
        HW.tick_once(now=now + 2)
        self._write("sleep.json", {"asleep": False})
        self.assertTrue(HW.sync_chat_wake(now + 4))
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "水里")
        self.assertEqual(st["doing"], "刚睡醒发呆")
        self.assertTrue(st["lamp"])
        wakes = [r for r in self._events(now + 4) if r.get("op") == "home_wake"]
        self.assertEqual(len(wakes), 1)
        HW.tick_once(now=now + 30)
        wakes = [r for r in self._events(now + 30) if r.get("op") == "home_wake"]
        self.assertEqual(len(wakes), 1)

    def test_chat_feed_changes_scene_to_eating(self):
        now = time.mktime((2026, 12, 15, 12, 0, 0, 0, 0, -1))
        HW.tick_once(now=now)
        self.assertTrue(HW.sync_chat_feed(now + 1))
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "水里")
        self.assertEqual(st["doing"], "吃大白饭")
        self.assertEqual(st["activity_key"], "swim")
        self.assertIn("大白饭", st["last_text"])

    def test_chat_draw_changes_scene_to_drawing(self):
        now = time.mktime((2026, 12, 15, 12, 0, 0, 0, 0, -1))
        HW.tick_once(now=now)
        self.assertTrue(HW.chat_draw_state(now + 1, verb="你画了个大圈"))
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "水里")
        self.assertEqual(st["doing"], "画画")
        self.assertEqual(st["holding"], "蜡笔")
        self.assertEqual(st["activity_key"], "draw")
        self.assertEqual(st["last_text"], "你画了个大圈")


    def test_bath_accept_but_refusing_line_is_forced_fact(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_dec("bath", "bathFORCE", "accept",
                       "（缩在被肚里）主人听，我想听风，不洗澡")
        HW.tick_once(now=now + 2)
        row = [r for r in self._events(now) if r.get("event_id") == "act-bathFORCE"][0]
        self.assertEqual(row["op"], "home_bath")
        self.assertTrue(row["forced"])
        self.assertEqual(row["her_stance"], "refuse")
        self.assertEqual(row["fact"], "bath")
        self.assertIn("抱进浴盆", row["verbatim"])
        self.assertIn("洗了澡", row["verbatim"])
        self.assertNotIn("开心", row["verbatim"])
        self.assertIn("不洗澡", row["her_line"])
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "浴盆")
        self.assertEqual(st["doing"], "洗澡")
        # 一天的卡片：事实（被抱去洗了澡）+ 她的话（不洗澡）并列，不再自相矛盾
        day = HW.build_day(HW.day_key(now))
        diff = day["cards"]["different"]
        self.assertIn("抱进浴盆", diff["text"])
        self.assertIn("洗了澡", diff["text"])
        self.assertNotIn("开心", diff["text"])
        self.assertIn("不洗澡", diff["line"])
        # 事实注入：聊天/缸边互动的上下文里都有这条事实
        pt = HW.prompt_text("", now=now + 30)
        self.assertIn("已经发生在你身上的事实", pt)
        self.assertIn("洗了澡", pt)
        self.assertIn("你当时不想洗", pt)
        self.assertIn("不洗澡", pt)
        fl = HW.fact_lines(now + 30)
        self.assertEqual(len(fl), 1)
        self.assertIn("抱进浴盆", fl[0])
        # 事实有时效：过了时效不再注入
        self.assertEqual(HW.fact_lines(now + HW.FACT_PROMPT_TTL + 10), [])

    def test_bath_willing_accept_is_fact_not_forced(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_dec("bath", "bathWILL", "accept", "（拍水）好呀")
        HW.tick_once(now=now + 2)
        row = [r for r in self._events(now) if r.get("event_id") == "act-bathWILL"][0]
        self.assertEqual(row["op"], "home_bath")
        self.assertFalse(row["forced"])
        self.assertEqual(row["her_stance"], "accept")
        self.assertEqual(row["fact"], "bath")
        self.assertNotIn("抱进浴盆", row["verbatim"])
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "浴盆")
        self.assertEqual(st["doing"], "拍水")
        fl = HW.fact_lines(now + 30)
        self.assertEqual(len(fl), 1)
        self.assertIn("自己进去洗了澡", fl[0])
        self.assertNotIn("不想洗", fl[0])

    def test_bath_refuse_stays_out_no_fact(self):
        now = time.time()
        HW.tick_once(now=now)
        self._drop_dec("bath", "bathREF", "refuse", "（摇头）不洗")
        HW.tick_once(now=now + 2)
        row = [r for r in self._events(now) if r.get("event_id") == "act-bathREF"][0]
        self.assertEqual(row["op"], "home_decline")
        self.assertNotIn("fact", row)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertNotEqual(st["place"], "浴盆")
        self.assertEqual(HW.fact_lines(now + 30), [])

    def test_bath_line_refuses_detector(self):
        self.assertTrue(HW.bath_line_refuses("（缩在被肚里）主人听，我想听风，不洗澡"))
        self.assertTrue(HW.bath_line_refuses("不去！我要在被窝里听风声"))
        self.assertTrue(HW.bath_line_refuses("（摇头）才不要"))
        self.assertTrue(HW.bath_line_refuses("不要洗！"))
        self.assertFalse(HW.bath_line_refuses("（拍水）好呀"))
        self.assertFalse(HW.bath_line_refuses("（开心地游进去）洗香香"))

    def test_add_fact_manual_writes_ledger_state_and_injects(self):
        now = time.time()
        HW.tick_once(now=now)
        rec = HW.add_fact("主人把你强行抱去洗澡了", place="浴盆", doing="洗澡",
                          now=now + 10)
        self.assertEqual(rec["op"], "home_fact")
        self.assertEqual(rec["fact"], "manual")
        self.assertEqual(rec["verbatim"], "主人把你强行抱去洗澡了")
        self.assertEqual(rec["fact_ttl"], HW.MANUAL_FACT_TTL)
        rows = [r for r in self._events(now) if r.get("op") == "home_fact"]
        self.assertEqual(len(rows), 1)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["place"], "浴盆")
        self.assertEqual(st["doing"], "洗澡")
        self.assertEqual(st["last_op"], "home_fact")
        fl = HW.fact_lines(now + 60)
        self.assertTrue(any("主人写下的事实" in x and "强行抱去洗澡" in x for x in fl), fl)
        pt = HW.prompt_text("", now=now + 60)
        self.assertIn("已经发生在你身上的事实", pt)
        self.assertIn("强行抱去洗澡", pt)
        # 页面口吻：账本第二人称 → 页面第一人称
        day = HW.build_day(HW.day_key(now))
        hit = [x for x in day["items"] if x["op"] == "home_fact"]
        self.assertEqual(hit[-1]["text"], "主人把我强行抱去洗澡了")
        # 默认 3 小时后不再注入
        self.assertEqual(HW.fact_lines(now + HW.MANUAL_FACT_TTL + 100), [])
        # 可选字段原样进事实事件（由四合一按它同步）
        rec2 = HW.add_fact("今天捡到一颗小石头", ttl_min=30, mood_delta=5,
                           emotion="joy", emotion_i=0.5, desire_id=4, desire_delta=-1,
                           now=now + 20)
        self.assertEqual(rec2["fact_ttl"], 1800)
        self.assertEqual(rec2["mood_delta"], 5)
        self.assertEqual(rec2["emotion"], "joy")
        self.assertEqual(rec2["desire_id"], "4")
        self.assertEqual(rec2["desire_delta"], -1)
        late = HW.fact_lines(now + 31 * 60 + 20)
        self.assertFalse(any("小石头" in x for x in late), late)      # ttl_min=30 的已过期
        self.assertTrue(any("洗澡" in x for x in late), late)          # 默认 3 小时的还在
        self.assertEqual(HW.fact_lines(now + HW.MANUAL_FACT_TTL + 100), [])

    def test_add_fact_rejects_empty(self):
        with self.assertRaises(ValueError):
            HW.add_fact("   ")
        with self.assertRaises(ValueError):
            HW.add_fact(None)


class HomeLinesTest(unittest.TestCase):
    def _ctx(self, **kw):
        c = {"hour": 12.0, "belly": 60.0, "sleepy": 40.0, "lonely": 45.0,
             "master_here": False, "master_recent": False}
        c.update(kw)
        return c

    def _st(self, **kw):
        st = {"place": "水里", "doing": "吹泡泡", "holding": "小黄鸭",
              "activity_key": "bubble", "toys": {"blocks": {"stack": 2}},
              "shelf": ["蓝石头", "白贝壳"], "worry": None}
        st.update(kw)
        return st

    def test_pick_avoids_recent_texts(self):
        import random
        ctx = self._ctx()
        st = self._st()
        for i in range(30):
            first = HL.pick("bubble", ctx, st, random.Random(i))
            st["recent_texts"] = [first]
            second = HL.pick("bubble", ctx, st, random.Random(i))
            self.assertNotEqual(first, second)

    def test_sanitize_rejects_foreign_scripts(self):
        self.assertEqual(HW.sanitize_her_line("（抱着）～主人晚안"), "（抱着）～主人晚安")
        self.assertEqual(HW.sanitize_her_line("（点头）おやすみ"), "")
        self.assertEqual(HW.sanitize_her_line("（点头）привет"), "")

    def test_pool_size_and_keys(self):
        total = sum(len(lines) for groups in HL.POOLS.values() for _cond, lines in groups)
        self.assertGreaterEqual(total, 200)
        for key in ("bubble", "hide", "chase", "dig", "find", "basket", "swim",
                    "sleep", "wake", "greet", "note_seen",
                    "ball", "sing", "spin", "float", "weeds", "peek",
                    "count", "knock", "listen", "comfort"):
            self.assertTrue(HL.matching(key, self._ctx(), self._st()), key)
        for key in ("effect_blocks_ok", "effect_blocks_fall", "effect_draw_fresh",
                    "effect_draw_repeat", "effect_collect_new", "effect_collect_old",
                    "effect_window_night", "effect_window_hungry", "effect_window_calm",
                    "effect_wait_master", "effect_wait_trace", "effect_wait_lonely",
                    "effect_wait_plain", "effect_bath", "trace_left",
                    "effect_ball", "effect_duck", "effect_shelf_count",
                    "effect_blocks_knock", "effect_listen", "effect_listen_master",
                    "effect_listen_night"):
            self.assertIn(key, HL.POOLS)
        for key in ("act_sit", "act_sit_peek", "act_sit_duck", "act_sit_sleep",
                    "act_avoid", "act_feed_ok",
                    "act_feed_refuse", "act_feed_sleep", "act_light_off",
                    "act_light_off_scared", "act_light_on", "act_light_sleep",
                    "act_bath", "act_bath_sleep", "act_toy", "act_look",
                    "act_sit_ignore", "act_feed_ignore", "act_bath_refuse",
                    "act_bath_ignore", "act_toy_ignore", "act_look_ignore",
                    "act_poke", "act_poke_peek", "act_poke_ignore",
                    "act_pet", "act_pet_dodge",
                    "act_bubble", "act_bubble_watch", "act_bubble_ignore",
                    "act_bubble_sleep", "act_peekaboo_hide", "act_peekaboo_peek",
                    "act_peekaboo_ignore", "act_peekaboo_sleep",
                    "act_sing_join", "act_sing_listen", "act_sing_ignore",
                    "act_sing_sleep", "act_tickle", "act_tickle_dodge",
                    "act_tickle_sleep",
                    "act_food_found"):
            self.assertTrue(HL.matching(key, self._ctx(), self._st()), key)

    def test_every_pool_line_matches_its_scene(self):
        place = {a["key"]: a["place"] for a in HW.ACTIVITIES}
        place.update({
            "sleep": "被窝", "wake": "被窝",
            "sleep_lamp_off": "被窝", "sleep_lamp_kept": "被窝",
            "wake_lamp_on": "被窝",
            "greet": "门口", "note_seen": "门口", "trace_left": "门口",
            "act_sit": "窗边", "act_sit_duck": "窗边", "act_sit_peek": "篮子",
            "act_avoid": "篮子", "act_sit_sleep": "被窝",
            "act_feed_ok": "水里", "act_feed_refuse": "水里", "act_feed_sleep": "被窝",
            "act_light_off_scared": "篮子", "act_light_sleep": "被窝",
            "act_light_off_sleep": "被窝",
            "act_bath": "浴盆", "act_bath_sleep": "被窝",
            "act_toy": "水里", "act_look": "窗边", "act_food_found": "门口",
            "act_sit_ignore": "水里", "act_feed_ignore": "水里",
            "act_bath_refuse": "水里", "act_bath_ignore": "水里",
            "act_toy_ignore": "水里", "act_look_ignore": "水里",
            "act_poke": "窗边", "act_poke_peek": "篮子",
            "act_poke_ignore": "水里",
            "act_pet": "窗边", "act_pet_dodge": "水里",
            "act_bubble": "水里", "act_bubble_watch": "水里",
            "act_bubble_ignore": "水里", "act_bubble_sleep": "被窝",
            "act_peekaboo_hide": "篮子", "act_peekaboo_peek": "篮子",
            "act_peekaboo_ignore": "水里", "act_peekaboo_sleep": "被窝",
            "act_sing_join": "水里", "act_sing_listen": "水里",
            "act_sing_ignore": "水里", "act_sing_sleep": "被窝",
            "act_tickle": "水里", "act_tickle_dodge": "水里",
            "act_tickle_sleep": "被窝",
            "effect_blocks_ok": "水里", "effect_blocks_fall": "水里",
            "effect_draw_fresh": "水里", "effect_draw_repeat": "水里",
            "effect_collect_new": "水里", "effect_collect_old": "水里",
            "effect_window_night": "窗边", "effect_window_hungry": "窗边",
            "effect_window_calm": "窗边",
            "effect_wait_master": "门口", "effect_wait_trace": "门口",
            "effect_wait_lonely": "门口", "effect_wait_plain": "门口",
            "effect_bath": "浴盆",
            "effect_ball": "水里", "effect_duck": "篮子",
            "effect_shelf_count": "水里", "effect_blocks_knock": "水里",
            "effect_listen": "门口", "effect_listen_master": "门口",
            "effect_listen_night": "门口",
        })
        forbidden = {
            "水里": ("门口", "门边", "门外", "门缝", "窗边", "窗台", "窗外", "被窝", "被子", "玻璃"),
            "篮子": ("门口", "门边", "门外", "门缝", "窗边", "窗台", "窗外", "浴盆", "被窝", "被子"),
            "门口": ("窗边", "窗台", "窗外", "浴盆", "被窝", "被子"),
            "窗边": ("门口", "门边", "门外", "门缝", "浴盆", "被窝", "被子",
                   "星星", "天上", "人来人往", "外面的树", "灯光", "一闪一闪"),
            "浴盆": ("门口", "门边", "门外", "门缝", "窗边", "窗台", "窗外", "被窝", "被子"),
            "被窝": ("门口", "门边", "门外", "门缝", "窗边", "窗台", "窗外", "浴盆"),
        }
        skip = {"act_light_off", "act_light_on"}
        for key in HL.POOLS:
            if key not in skip:
                self.assertIn(key, place, key)
        for key, want in place.items():
            if key not in HL.POOLS:
                continue
            for _cond, lines in HL.POOLS[key]:
                for line in lines:
                    for bad in forbidden.get(want, ()):
                        self.assertNotIn(bad, line, "%s/%s: %s" % (key, want, line))
                    # 页面把“你”换成“我”，句中再出现“他”会变成“我…他”的混合口吻
                    self.assertNotIn("他", line, "%s/%s: %s" % (key, want, line))

    def test_tags(self):
        self.assertIn("night", HL.tags(self._ctx(hour=23), self._st()))
        self.assertIn("morning", HL.tags(self._ctx(hour=7.5), self._st()))
        t = HL.tags(self._ctx(belly=30, lonely=80, master_here=True),
                    self._st(worry="肚子空空的", shelf=["a", "b", "c"]))
        for tag in ("hungry", "lonely", "master_here", "worry", "shelf_rich"):
            self.assertIn(tag, t)
        self.assertNotIn("easy", t)

    def test_conditions_filtered(self):
        day = HL.matching("swim", self._ctx(hour=12), self._st())
        night = HL.matching("swim", self._ctx(hour=23), self._st())
        self.assertTrue(all(not cond for cond, _ in day))
        self.assertTrue(any(cond == ("night",) for cond, _ in night))

    def test_pick_formats_placeholders(self):
        rng = HW._rng("fmt")
        st = self._st(toys={"blocks": {"stack": 5}})
        for _ in range(60):
            line = HL.pick("effect_blocks_ok", self._ctx(), st, rng, fallback="")
            self.assertIn("5块", line)
            self.assertNotIn("{", line)
        for _ in range(60):
            line = HL.pick("effect_collect_new", self._ctx(), st, rng, fallback="",
                           values={"shelf": "白贝壳"})
            self.assertIn("白贝壳", line)
            self.assertNotIn("{", line)

    def test_pick_variety(self):
        seen = set()
        for i in range(80):
            seen.add(HL.pick("swim", self._ctx(), self._st(), HW._rng("v%d" % i), fallback="x"))
        self.assertGreaterEqual(len(seen), 6)

    def test_new_effect_placeholders(self):
        rng = HW._rng("fmt2")
        st = self._st()
        for _ in range(40):
            line = HL.pick("effect_ball", self._ctx(), st, rng, fallback="",
                           values={"ball": "缸角"})
            self.assertIn("缸角", line)
            self.assertNotIn("{", line)
            line = HL.pick("effect_duck", self._ctx(), st, rng, fallback="",
                           values={"duck": "窗台"})
            self.assertIn("窗台", line)
            self.assertNotIn("{", line)
            line = HL.pick("effect_shelf_count", self._ctx(), st, rng, fallback="",
                           values={"n": 3, "shelf": "蓝石头"})
            self.assertIn("3", line)
            self.assertNotIn("{", line)

    def test_no_first_person(self):
        for key, groups in HL.POOLS.items():
            for _cond, lines in groups:
                for line in lines:
                    self.assertNotIn("我", line, key)
                    self.assertNotIn("她", line, key)


class SayWakeTest(HomeTest):
    """她自己想说的话和刚醒那一拍：话落成事件、排队发出去；醒来先留给她自己。"""

    def _inbox(self, data, name=None):
        os.makedirs(HW.INBOX, exist_ok=True)
        name = name or (data.get("id") or "t") + ".json"
        with open(os.path.join(HW.INBOX, name), "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False)

    def test_say_event_queues_message_when_master_away(self):
        now = time.time()
        self._write("last-human.json", {"at": now - 2 * 3600})
        st = HW.load_state(now)
        ctx = HW.read_context(now)
        ev = HW._say_event(st, ctx, now, "主人，今天水草好亮呀")
        self.assertIsNotNone(ev)
        self.assertEqual(ev["op"], "home_voice")
        self.assertIn("水草", ev["verbatim"])
        pending = json.load(open(HW.SAY_PENDING, encoding="utf-8"))
        self.assertEqual(pending["text"], "主人，今天水草好亮呀")

    def test_say_event_skips_queue_when_master_here(self):
        now = time.time()
        self._write("last-human.json", {"at": now})
        st = HW.load_state(now)
        ctx = HW.read_context(now)
        self.assertTrue(ctx.get("master_here") or ctx.get("master_recent"))
        HW._say_event(st, ctx, now, "主人你来啦")
        self.assertFalse(os.path.exists(HW.SAY_PENDING))

    def test_say_event_skips_similar_recent_say(self):
        now = time.time()
        self._write("last-human.json", {"at": now - 2 * 3600})
        st = HW.load_state(now)
        ctx = HW.read_context(now)
        first = HW._say_event(st, ctx, now, "想主人")
        self.assertIsNotNone(first)
        HW._append_events([first], dry=False)
        if os.path.exists(HW.SAY_PENDING):
            os.remove(HW.SAY_PENDING)
        again = HW._say_event(st, ctx, now + 540, "想主人")
        self.assertIsNone(again)
        self.assertFalse(os.path.exists(HW.SAY_PENDING))
        other = HW._say_event(st, ctx, now + 600, "水草好亮呀")
        self.assertIsNotNone(other)

    def test_consume_say_inbox(self):
        now = time.time()
        self._write("last-human.json", {"at": now - 2 * 3600})
        self._inbox({"kind": "say", "line": "（趴在玻璃上）主人早——",
                     "id": "say1", "at": now})
        st = HW.load_state(now)
        ctx = HW.read_context(now)
        events = HW._consume_inbox(st, ctx, now)
        self.assertTrue(any(e.get("op") == "home_voice" for e in events))
        self.assertFalse(any(n.endswith(".json") for n in os.listdir(HW.INBOX)))
        pending = json.load(open(HW.SAY_PENDING, encoding="utf-8"))
        self.assertIn("主人早", pending["text"])

    def test_consume_intent_with_say(self):
        now = time.time()
        self._write("last-human.json", {"at": now - 2 * 3600})
        self._inbox({"kind": "intent", "do": "ball", "line": "（顶球）",
                     "say": "主人陪我玩球", "id": "i1", "at": now})
        st = HW.load_state(now)
        ctx = HW.read_context(now)
        HW._consume_inbox(st, ctx, now)
        self.assertEqual(st["intent"]["do"], "ball")
        pending = json.load(open(HW.SAY_PENDING, encoding="utf-8"))
        self.assertIn("玩球", pending["text"])

    def test_wake_pads_then_obeys_her_choice(self):
        now = time.mktime((2026, 12, 14, 10, 0, 0, 0, 0, -1))
        HW.tick_once(now=now)
        self._write("sleep.json", {"asleep": True})
        HW.tick_once(now=now + 2)
        self._write("sleep.json", {"asleep": False})
        HW.tick_once(now=now + 4)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertEqual(st["doing"], "刚睡醒发呆")
        self._inbox({"kind": "intent", "do": "sing", "line": "（哼歌）",
                     "id": "wake1", "at": now + 4})
        HW.tick_once(now=now + 300)
        st = json.load(open(HW.STATE, encoding="utf-8"))
        self.assertIn(st["doing"], ("唱歌", "哼歌"))


if __name__ == "__main__":
    unittest.main()
