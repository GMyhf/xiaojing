# -*- coding: utf-8 -*-
"""小鲸新加的短时场景 / 长期经历 / 先抓重点，沙盒测试；不写线上状态。"""
import json
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import memory
memory._PROBE_OFF = True  # 测试不往线上 session/memory-probe.jsonl 写
import focus
import narrative
import scene


class ActionTest(unittest.TestCase):
    def test_parentheses_are_split_from_speech(self):
        import brain
        spoken, acts = brain.extract_actions("（摸摸头）小鱼真乖")
        self.assertEqual(spoken, "小鱼真乖")
        self.assertEqual(acts, ["摸摸头"])

    def test_action_only_is_kept(self):
        import brain
        spoken, acts = brain.extract_actions("（抱抱）")
        self.assertEqual(spoken, "")
        self.assertEqual(brain.action_line(acts), "抱抱")

    def test_play_echo_is_caught_unless_master_asks_recall(self):
        import brain
        prev = ["（静静盯着）泡泡还在发光~"]
        self.assertTrue(brain.play_echo_issue(
            "（静静盯）泡泡一直在发光~", prev, "你刚才怎么都不理我"))
        self.assertEqual(brain.play_echo_issue(
            "（静静盯）泡泡一直在发光~", prev, "你刚才说啥了"), [])
        self.assertEqual(brain.play_echo_issue(
            "我刚才看泡泡看入神啦", prev, "你刚才怎么都不理我"), [])

    def test_play_now_text_keeps_state_and_her_reply(self):
        import brain
        text = brain.play_now_text({
            "kind": "peekaboo", "round": 3,
            "master": "假装找不到，喊我名字",
            "her": {"line": "（探头）主人来找我呀"}})
        self.assertIn("躲猫猫", text)
        self.assertIn("第3步", text)
        self.assertIn("假装找不到，喊我名字", text)
        self.assertIn("主人来找我呀", text)
        self.assertIn("别否认", text)

    def test_action_block_is_in_prompt(self):
        import brain
        p = brain.system_prompt("现在没有压着的事。", "没有额外限制，正常说话。",
                                action_text="主人对你：摸摸头")
        self.assertIn("刚才的动作", p)
        self.assertIn("不是台词", p)
        self.assertIn("主人对你：摸摸头", p)
        self.assertIn("不是你对对方做的", p)

    def test_action_ops_are_recognized(self):
        import brain
        self.assertEqual(brain.action_ops(["摸摸头"]), ["pet"])
        self.assertEqual(brain.action_ops(["抢走饭"]), ["take_food"])
        self.assertEqual(brain.action_ops(["喂饭"]), ["feed"])

    def test_everyday_feed_phrases_are_recognized(self):
        import brain
        for text in ("给你饭饭", "吃大白饭！", "给你大白饭",
                     "给你白饭吃", "吃饭饭", "（喂饭）", "来，赶紧吃饭"):
            self.assertEqual(brain.infer_op(text), "feed", text)
        self.assertEqual(brain.infer_op("吃饭了吗"), "message")
        self.assertEqual(brain.infer_op("小鲸喜欢大白饭"), "message")

    def test_feed_questions_are_not_feed(self):
        import brain
        for text in ("小鲸想不想吃白饭呀", "要不要再吃点", "再吃点？",
                     "小鲸吃白饭吗", "你要不要吃饭"):
            self.assertEqual(brain.infer_op(text), "message", text)
        for text in ("喂你好多好多大白饭", "给你大白饭", "吃饭啦", "开饭", "给你吃"):
            self.assertEqual(brain.infer_op(text), "feed", text)

    def test_semantic_event_layer(self):
        import brain
        # 否定、疑问、条件不再误判成离开
        for text in ("我不走了", "我走了吗", "再让我抱我就走了"):
            self.assertEqual(brain.infer_op(text), "message", text)
        # 真正的离开仍然识别，旧短语兜底
        for text in ("我走了", "再不走我就走了", "我出去一下", "我去忙了"):
            self.assertEqual(brain.infer_op(text), "leave", text)
        # 怀抱动作：贴贴、括号里的动作、描述中的真实触碰
        for text in ("贴贴", "（抱了一个）", "（摸摸小鱼的）", "小肥鱼抱着好舒服"):
            self.assertEqual(brain.infer_op(text), "pet", text)
        # 未来、叙述、偏好、地点、除开都不算现在喂
        for text in ("明天再抱抱你", "小鱼吃了好多白饭", "小鲸喜欢大白饭",
                     "大白饭在家里才有啦", "小鲸真会吃",
                     "除了吃白饭，你还想做什么呀"):
            self.assertEqual(brain.infer_op(text), "message", text)
        # 喂饭/断饭原有边界保持
        for text in ("给你大白饭", "来吃吧", "吃饭啦"):
            self.assertEqual(brain.infer_op(text), "feed", text)
        for text in ("没有白饭", "不给饭", "不能吃白饭", "被你吃完"):
            self.assertEqual(brain.infer_op(text), "rice_out", text)
        for text in ("现在不吃吧", "不给饭也这么高兴呀", "不是不给饭",
                     "我走之前要吃饭"):
            self.assertEqual(brain.infer_op(text), "message", text)
        self.assertEqual(brain.action_ops(["抢走饭"]), ["take_food"])

    def test_event_layer_touch_and_offer_split(self):
        import brain
        for text in ("（抱一个）", "（亲一口）", "（抓抓小鲸的尾巴）", "来抱一个",
                     "抓抓小肥鱼的手", "宝宝抱抱"):
            self.assertEqual(brain.infer_op(text), "pet", text)
        for text in ("先抱抱还是先吃饭呀", "要不要抱一个呀", "揉揉小鲸的脸好不好"):
            self.assertEqual(brain.infer_op(text), "message", text)
        self.assertEqual(brain.infer_op("（抱抱）要不要再摸摸头呀"), "message")
        self.assertEqual(brain.action_ops(["抓抓小鲸的尾巴"]), ["pet"])

    def test_event_layer_feed_and_reassure_split(self):
        import brain
        self.assertEqual(brain.infer_op("给你吃大白饭，喜不喜欢啊"), "feed")
        self.assertEqual(brain.infer_op("给你大白饭"), "feed")
        self.assertEqual(brain.infer_op("来吃吧"), "feed")
        self.assertEqual(brain.infer_op("陌生人也可以喂你白饭"), "message")
        self.assertEqual(brain.infer_op("她给你的白饭就是我给你的"), "message")
        for text in ("现在不吃吧", "先不吃吧", "你不想吃大白饭吗"):
            self.assertEqual(brain.infer_op(text), "message", text)
        self.assertEqual(brain.infer_op("不给饭也这么高兴呀"), "message")
        self.assertEqual(brain.infer_op("不是不给饭，是现在不给"), "message")
        self.assertEqual(brain.infer_op("没有白饭"), "rice_out")
        self.assertEqual(brain.infer_op("不给饭"), "rice_out")
        self.assertEqual(brain.infer_op("小鲸下次说话不要这么傻乎乎的了哟"), "correct")
        self.assertEqual(brain.infer_op("摸摸头，不委屈了好不好"), "repair")
        self.assertEqual(brain.infer_op("小鲸乖乖睡觉"), "message")

    def test_owner_leaving_phrase_is_recognized(self):
        import brain
        self.assertEqual(brain.infer_op("小鲸自己玩哦，主人要上课"), "leave")
        self.assertEqual(brain.infer_op("主人去上班啦"), "leave")
        self.assertEqual(brain.infer_op("再不走我就走了"), "leave")
        for text in ("再让我抱我就走了", "再抱我就走了", "再摸摸头我就走了"):
            self.assertEqual(brain.infer_op(text), "message", text)
        self.assertEqual(brain.infer_op("你走吧"), "reject")

    def test_touch_offer_is_not_pet(self):
        import brain
        self.assertEqual(brain.infer_op("要不要主人摸摸小鲸的头呀"), "message")
        self.assertEqual(brain.infer_op("摸摸头吗"), "message")
        self.assertEqual(brain.infer_op("那想要我摸摸哪里啊"), "message")
        self.assertEqual(brain.infer_op("我摸摸头"), "pet")
        self.assertEqual(brain.infer_op("戳戳肚子"), "pet")
        self.assertEqual(brain.action_ops(["戳戳肚子"]), ["pet"])

    def test_touch_refusal_is_deny(self):
        import brain
        for text in ("不摸", "那就不摸了", "不摸啦", "不给摸", "别摸",
                     "现在不抱，小鲸太重了", "不抱你，谢谢", "别抱我"):
            self.assertEqual(brain.infer_op(text), "deny", text)
        self.assertEqual(brain.infer_op("不要抱抱吗"), "message")

    def test_reassurance_is_not_tease(self):
        import brain
        for text in ("没说你傻，不笑你，下次注意就行了",
                     "不笑小鲸，小鲸最可爱",
                     "傻傻的很可爱呀，不是笑小鲸",
                     "不笨不笨"):
            self.assertEqual(brain.infer_op(text), "repair", text)
        self.assertEqual(brain.infer_op("小傻鱼😅"), "tease")

    def test_refusal_makes_her_a_little_wronged(self):
        import emotion as EM
        old = (EM.STATE, EM.SELF_MSGS, EM.TURNS)
        with tempfile.TemporaryDirectory() as d:
            EM.STATE = os.path.join(d, "emotion.json")
            EM.SELF_MSGS = os.path.join(d, "self_msgs.jsonl")
            EM.TURNS = os.path.join(d, "turns.jsonl")
            try:
                v = EM.turn("deny", "不摸", "不摸", "主人", now=1000)
                self.assertEqual(v.get("type"), "wronged")
                self.assertGreaterEqual(v.get("i"), 0.28)
            finally:
                EM.STATE, EM.SELF_MSGS, EM.TURNS = old

    def test_refusal_has_small_mood_penalty(self):
        import mood
        self.assertLess(mood.EFFECTS.get("deny", 0), 0)
        self.assertGreater(mood.EFFECTS.get("deny", 0), -10)

    def test_extra_action_op_changes_emotion(self):
        import emotion as EM
        old = (EM.STATE, EM.SELF_MSGS, EM.TURNS)
        with tempfile.TemporaryDirectory() as d:
            EM.STATE = os.path.join(d, "emotion.json")
            EM.SELF_MSGS = os.path.join(d, "self_msgs.jsonl")
            EM.TURNS = os.path.join(d, "turns.jsonl")
            try:
                v = EM.turn("message", "真乖", "真乖", "主人", now=1000,
                            extra_ops=["pet"])
                self.assertEqual(v.get("type"), "calm")
            finally:
                EM.STATE, EM.SELF_MSGS, EM.TURNS = old

    def test_mixed_pet_and_tease_keeps_mild_wronged(self):
        import emotion as EM
        old = (EM.STATE, EM.SELF_MSGS, EM.TURNS)
        with tempfile.TemporaryDirectory() as d:
            EM.STATE = os.path.join(d, "emotion.json")
            EM.SELF_MSGS = os.path.join(d, "self_msgs.jsonl")
            EM.TURNS = os.path.join(d, "turns.jsonl")
            try:
                v = EM.turn("tease", "小傻鱼", "小傻鱼", "主人", now=1000,
                            extra_ops=["pet"])
                self.assertEqual(v.get("type"), "wronged")
                self.assertGreaterEqual(v.get("i"), 0.28)
            finally:
                EM.STATE, EM.SELF_MSGS, EM.TURNS = old

    def test_calm_cannot_bury_a_fresh_tease(self):
        import emotion as EM
        old = (EM.STATE, EM.SELF_MSGS, EM.TURNS)
        with tempfile.TemporaryDirectory() as d:
            EM.STATE = os.path.join(d, "emotion.json")
            EM.SELF_MSGS = os.path.join(d, "self_msgs.jsonl")
            EM.TURNS = os.path.join(d, "turns.jsonl")
            try:
                for _ in range(8):
                    EM.turn("pet", "摸摸头", "摸摸头", "主人", now=1000)
                v = EM.turn("tease", "小傻鱼", "小傻鱼", "主人", now=1010)
                self.assertEqual(v.get("type"), "wronged")
            finally:
                EM.STATE, EM.SELF_MSGS, EM.TURNS = old

    def test_repair_right_after_tease_keeps_her_huffing(self):
        import emotion as EM
        old = (EM.STATE, EM.SELF_MSGS, EM.TURNS)
        with tempfile.TemporaryDirectory() as d:
            EM.STATE = os.path.join(d, "emotion.json")
            EM.SELF_MSGS = os.path.join(d, "self_msgs.jsonl")
            EM.TURNS = os.path.join(d, "turns.jsonl")
            try:
                EM.turn("tease", "小傻鱼", "小傻鱼", "主人", now=1000)
                v = EM.turn("repair", "对不起，不笑你", "对不起，不笑你", "主人", now=1030)
                self.assertNotIn(v.get("type"), ("anger", "wronged"))
                v = EM.turn("repair", "真的不笑你了", "真的不笑你了", "主人", now=1200)
                self.assertNotIn(v.get("type"), ("anger", "wronged", "sad", "fear"))
            finally:
                EM.STATE, EM.SELF_MSGS, EM.TURNS = old

    def test_person_swap_is_caught(self):
        import brain
        bad = "唔……主人不要我了，我走。"
        self.assertTrue(brain.check_reply(bad, "鲸鲸不要我啦，我走了"))
        self.assertTrue(brain.check_reply("唔……主人不要我了。", "鲸鲸不要我啦"))
        self.assertFalse(brain.check_reply("没有！鲸鲸要主人，别走。", "鲸鲸不要我啦，我走了"))
        self.assertFalse(brain.check_reply("哼，不要。", "不要我啦"))
        self.assertTrue(brain.check_reply("我走。", "那我走了"))
        self.assertFalse(brain.check_reply("呜……别走。我只有主人。", "那我走了"))
        # 13:02 原句没有对调，只是没反驳；不再强制改写成反驳
        self.assertFalse(brain.check_reply("主人抱我，我不要走。呜……",
                                           "我要鲸鲸，鲸鲸不要我"))
        self.assertFalse(brain.check_reply("不是！鲸鲸要主人，主人不要走。",
                                           "我要鲸鲸，鲸鲸不要我"))
        self.assertFalse(brain.check_reply("鲸鲸要主人，主人别走。",
                                           "我要鲸鲸，鲸鲸不要我"))
        # 肯定说成否定：主人说“不会不要你”，回成“永远不要我”
        self.assertTrue(brain.check_reply("主人永远不要我了。", "主人不会不要你的"))
        self.assertFalse(brain.check_reply("主人不会不要鲸鲸的。", "主人不会不要你的"))
        # 抱回去不算主客对调
        self.assertFalse(brain.check_reply("小鲸抱抱主人。", "抱一个吧"))

    def test_short_question_object_is_not_master(self):
        import brain
        self.assertTrue(brain.check_reply("最喜欢主人啦！鲸～", "小鲸喜欢吗"))
        self.assertTrue(brain.check_reply("喜欢主人。", "你喜欢吗"))
        self.assertFalse(brain.check_reply("喜欢！蓝石头好看。", "小鲸喜欢吗"))
        self.assertFalse(brain.check_reply("喜欢主人。", "小鲸喜欢主人吗"))
        self.assertFalse(brain.check_reply("主人好看。", "我好看吗"))
        self.assertFalse(brain.check_reply("好玩！", "好玩吗"))

    def test_degenerate_reply_falls_back_to_chinese(self):
        import brain
        self.assertFalse(brain.CJK_RE.search("! !"))
        self.assertEqual(brain.fallback_reply("praise"), "谢谢。")
        self.assertEqual(brain.fallback_reply("message", action=True), "嗯，鲸鲸知道。")


class HistoryTest(unittest.TestCase):
    def test_history_labels_speakers(self):
        import brain
        import memory
        old = memory._turns
        memory._turns = lambda limit=60: [
            {"who": "陌生人", "user": "数星星", "assistant": "一起数"},
            {"who": "主人", "user": "[主人] 小鲸在吗", "assistant": "在"},
        ]
        self.addCleanup(setattr, memory, "_turns", old)
        got = [m["content"] for m in brain.recent_history(2)]
        self.assertEqual(got, ["[陌生人] 数星星", "一起数", "[主人] 小鲸在吗", "在"])

    def test_old_turn_uses_existing_speaker_prefix(self):
        import brain
        import memory
        old = memory._turns
        memory._turns = lambda limit=60: [
            {"user": "[陌生人] 你乖吗", "assistant": "乖"},
        ]
        self.addCleanup(setattr, memory, "_turns", old)
        got = [m["content"] for m in brain.recent_history(1)]
        self.assertEqual(got, ["[陌生人] 你乖吗", "乖"])


class HomeMemoryTest(unittest.TestCase):
    def setUp(self):
        import memory
        import memory_events as ME
        self.m = memory
        self.ME = ME
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        os.makedirs(os.path.join(self.d, "ledger"))
        os.makedirs(os.path.join(self.d, "memory"))
        self.old = (narrative.LEDGER, narrative.NARR, narrative.TURNS,
                    memory.DIR, memory.TURNS, memory.FACTS, memory.VEC)
        self.old_me = (ME.LEDGER_ROOT, ME.DIR, ME.EVENTS, ME.STATE, ME.HITS,
                       ME.EV_VEC, ME.DIARY, ME.TURNS)
        narrative.LEDGER = os.path.join(self.d, "ledger")
        narrative.NARR = os.path.join(self.d, "memory", "narrative.jsonl")
        narrative.TURNS = os.path.join(self.d, "memory", "turns.jsonl")
        memory.DIR = os.path.join(self.d, "memory")
        memory.TURNS = os.path.join(memory.DIR, "turns.jsonl")
        memory.FACTS = os.path.join(memory.DIR, "facts.json")
        memory.VEC = os.path.join(memory.DIR, "vec.jsonl")
        ME.LEDGER_ROOT = narrative.LEDGER
        ME.DIR = memory.DIR
        ME.EVENTS = os.path.join(ME.DIR, "events.jsonl")
        ME.STATE = os.path.join(ME.DIR, "events-state.json")
        ME.HITS = os.path.join(ME.DIR, "event-hits.jsonl")
        ME.EV_VEC = os.path.join(ME.DIR, "event_vec.jsonl")
        ME.DIARY = os.path.join(ME.DIR, "diary.jsonl")
        ME.TURNS = os.path.join(ME.DIR, "turns.jsonl")
        memory._vec_cache.update(mtime=None, rows=[])
        self.now = time.mktime(time.strptime("2026-12-07 22:30", "%Y-%m-%d %H:%M"))

    def tearDown(self):
        (narrative.LEDGER, narrative.NARR, narrative.TURNS,
         self.m.DIR, self.m.TURNS, self.m.FACTS, self.m.VEC) = self.old
        (self.ME.LEDGER_ROOT, self.ME.DIR, self.ME.EVENTS, self.ME.STATE,
         self.ME.HITS, self.ME.EV_VEC, self.ME.DIARY, self.ME.TURNS) = self.old_me
        self.m._vec_cache.update(mtime=None, rows=[])
        self.tmp.cleanup()

    def _write(self, day, rows):
        path = os.path.join(narrative.LEDGER, "events-%s.jsonl" % day)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        self.ME.ensure_built(self.now)

    def test_recent_home_activity_comes_from_ledger(self):
        self._write("2026-12-07", [
            {"kind": "events", "channel": "home", "op": "home_play", "who": "小鲸",
             "verbatim": "把积木一块块叠起来", "place": "水里", "doing": "叠积木",
             "at": self.now - 600}])
        got = self.m.recall("你刚才在家干嘛", now=self.now)
        self.assertIn("积木", got)
        self.assertIn("刚才", got)

    def test_master_visit_question_reads_home_events(self):
        self._write("2026-12-07", [
            {"kind": "events", "channel": "home", "op": "home_feed", "who": "他",
             "verbatim": "主人放了一点小饼干", "at": self.now - 1200}])
        got = self.m.recall("今天主人来过吗", now=self.now)
        self.assertIn("小饼干", got)
        self.assertIn("主人来过", got)

    def test_note_text_is_quoted_when_asked(self):
        self._write("2026-12-07", [
            {"kind": "events", "channel": "home", "op": "home_note", "who": "他",
             "verbatim": "主人在门口留了一张便签：今晚早点睡", "at": self.now - 300}])
        got = self.m.recall("主人今天留便签了吗", now=self.now)
        self.assertIn("今晚早点睡", got)

    def test_master_has_not_visited_says_so(self):
        got = self.m.recall("今天主人来过吗", now=self.now)
        self.assertIn("还没到缸边来过", got)

    def test_yesterday_home_activity_is_labelled(self):
        self._write("2026-12-06", [
            {"kind": "events", "channel": "home", "op": "home_observe", "who": "小鲸",
             "verbatim": "贴着窗边看外面", "place": "窗边", "doing": "看窗外",
             "at": self.now - 86400}])
        got = self.m.recall("昨天你在家做了什么", now=self.now)
        self.assertIn("昨天", got)
        self.assertIn("窗边", got)


class HomeFourInOneTest(unittest.TestCase):
    def test_home_ops_move_mood(self):
        import mood
        for op in ("home_act", "home_feed", "home_note", "home_trace_seen", "home_voice"):
            self.assertIn(op, mood.EFFECTS)

    def test_home_ops_satisfy_desires(self):
        import desire
        conf = desire._read(desire.CONF, {})
        by_id = {str(d["id"]): d for d in conf.get("desires") or []}
        self.assertIn("home_feed", by_id["1"]["satisfied_by"])
        self.assertIn("home_act", by_id["4"]["satisfied_by"])


class DesireTest(unittest.TestCase):
    def test_full_belly_hides_food_want(self):
        import desire
        desires = [{"id": 1, "text": "大白饭", "weight": 5,
                    "satisfied_by": ["feed"]}]
        levels = {"1": 4.0}
        self.assertEqual(desire.line(desires, levels, sat=80), ("", ""))
        line, _ = desire.line(desires, levels, sat=20)
        self.assertIn("大白饭", line)


class DesireRiseTest(unittest.TestCase):
    def setUp(self):
        import desire
        import ledger_v1
        self.D = desire
        self.L = ledger_v1
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.old = (desire.CONF, desire.STATE, ledger_v1.ROOT, ledger_v1.LOCK)
        desire.CONF = os.path.join(d, "desires.json")
        desire.STATE = os.path.join(d, "desire-state.json")
        ledger_v1.ROOT = os.path.join(d, "ledger")
        ledger_v1.LOCK = os.path.join(ledger_v1.ROOT, ".ledger.lock")
        os.makedirs(ledger_v1.ROOT)
        with open(desire.CONF, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"desires": [
                {"id": 1, "text": "大白饭", "weight": 5, "base": 3,
                 "rise_per_hour": 0.5,
                 "satisfied_by": ["feed", "home_feed"]}]}, f,
                ensure_ascii=False)
        self.now = time.mktime(time.strptime("2026-12-13 10:00", "%Y-%m-%d %H:%M"))

    def tearDown(self):
        self.D.CONF, self.D.STATE, self.L.ROOT, self.L.LOCK = self.old
        self.tmp.cleanup()

    def test_want_grows_by_itself(self):
        with open(self.D.STATE, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"updated": self.now - 2 * 3600, "seen": [],
                       "levels": {"1": 2.0}}, f)
        _d, levels = self.D.tick(self.now)
        self.assertAlmostEqual(levels["1"], 3.0, places=2)

    def test_being_satisfied_drops_more_than_one_step(self):
        self.D.tick(self.now)
        self.L.append("events", {"channel": "home", "op": "home_feed",
                                 "event_id": "ev-rise-feed",
                                 "verbatim": "主人喂了小饼干",
                                 "at": self.now + 1},
                      day="2026-12-13")
        _d, levels = self.D.tick(self.now + 2)
        self.assertLess(levels["1"], 2.2)


class EmotionHomeTest(unittest.TestCase):
    def setUp(self):
        import emotion
        self.EM = emotion
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.old = (emotion.STATE, emotion.SELF_MSGS, emotion.TURNS,
                    emotion.LEDGER_ROOT)
        emotion.STATE = os.path.join(d, "emotion.json")
        emotion.SELF_MSGS = os.path.join(d, "self.jsonl")
        emotion.TURNS = os.path.join(d, "turns.jsonl")
        emotion.LEDGER_ROOT = os.path.join(d, "ledger")
        os.makedirs(emotion.LEDGER_ROOT)
        self.now = time.mktime(time.strptime("2026-12-13 10:00", "%Y-%m-%d %H:%M"))

    def tearDown(self):
        (self.EM.STATE, self.EM.SELF_MSGS, self.EM.TURNS,
         self.EM.LEDGER_ROOT) = self.old
        self.tmp.cleanup()

    def _home(self, op, at, verb="主人喂了小饼干", eid="ev-home-1", **extra):
        p = os.path.join(self.EM.LEDGER_ROOT, "events-%s.jsonl"
                         % time.strftime("%Y-%m-%d", time.localtime(at)))
        row = {"channel": "home", "op": op, "event_id": eid,
               "verbatim": verb, "at": at}
        row.update(extra)
        with open(p, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def _state(self, **over):
        st = {"since": 0, "seen": [], "episodes": [], "promises": [],
              "home_sig": [], "updated": self.now - 86400}
        st.update(over)
        with open(self.EM.STATE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(st, f, ensure_ascii=False)

    def test_home_feed_moves_emotion_once(self):
        self._state()
        self._home("home_feed", self.now - 60)
        v = self.EM.sync_home(self.now)
        self.assertIn(v.get("type"), ("joy", "calm"))
        with open(self.EM.STATE, encoding="utf-8") as f:
            first = json.load(f)
        self.EM.sync_home(self.now + 5)
        with open(self.EM.STATE, encoding="utf-8") as f:
            second = json.load(f)
        self.assertEqual(first["episodes"], second["episodes"])

    def test_forced_bath_brings_wronged_not_joy(self):
        self._state()
        self._home("home_bath", self.now - 60, verb="主人把你抱进浴盆，给你洗了澡",
                   eid="ev-bathF", forced=True, her_stance="refuse", fact="bath")
        v = self.EM.sync_home(self.now)
        self.assertIn(v.get("type"), ("wronged", "anger"))
        with open(self.EM.STATE, encoding="utf-8") as f:
            raw = json.load(f)
        rc = self.EM.recap(raw, self.now)
        self.assertGreater(rc.get("neg", 0), 0.1)
        self.assertIn("洗澡", v.get("cause") or v.get("why") or "")
        types = {ep.get("type") for ep in raw["episodes"]}
        self.assertNotIn("joy", types)
        self.assertIn("wronged", types)

    def test_willing_bath_still_joy(self):
        self._state()
        self._home("home_bath", self.now - 60, verb="主人给浴盆放了水，你开心地游进去拍水",
                   eid="ev-bathW", forced=False, her_stance="accept", fact="bath")
        v = self.EM.sync_home(self.now)
        self.assertIn(v.get("type"), ("joy", "calm"))

    def test_manual_fact_emotion_only_when_explicit(self):
        self._state()
        self._home("home_fact", self.now - 60, verb="主人把你抱去洗澡了", eid="ev-fact-e1",
                   fact="manual", emotion="wronged", emotion_i=0.4)
        v = self.EM.sync_home(self.now)
        self.assertEqual(v.get("type"), "wronged")
        self.assertAlmostEqual(v.get("i"), 0.4, delta=0.06)

    def test_manual_fact_without_emotion_leaves_emotion(self):
        self._state()
        self._home("home_fact", self.now - 60, verb="窗外刮风了", eid="ev-fact-e2", fact="manual")
        v = self.EM.sync_home(self.now)
        self.assertFalse(v)

    def test_first_sync_does_not_backfill_old_home_events(self):
        with open(self.EM.STATE, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"since": 0, "seen": [], "episodes": [], "promises": [],
                       "updated": self.now - 86400}, f, ensure_ascii=False)
        self._home("home_feed", self.now - 60)
        v = self.EM.sync_home(self.now)
        self.assertFalse(v)
        with open(self.EM.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertIn("home_sig", st)
        self.assertTrue(any(s.startswith("home:") for s in st["seen"]))

    def test_home_feed_keeps_open_feed_promise(self):
        self._home("home_feed", self.now - 60)
        self._state(promises=[{"id": "p1", "at": self.now - 600,
                               "due": self.now + 300, "kind": "feed",
                               "text": "马上喂你", "status": "open"}])
        self.EM.sync_home(self.now)
        with open(self.EM.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st["promises"][0]["status"], "kept")

    def test_late_promise_breaks_while_alone(self):
        self._state(promises=[{"id": "p1", "at": self.now - 3600,
                               "due": self.now - 1800, "kind": "feed",
                               "text": "马上喂你", "status": "open"}])
        self.EM.sync_home(self.now)
        with open(self.EM.STATE, encoding="utf-8") as f:
            st = json.load(f)
        self.assertEqual(st["promises"][0]["status"], "broken")
        self.assertTrue(any(e.get("op") == "promise_broken"
                            for e in st["episodes"]))

    def test_recap_is_read_only(self):
        state = {"episodes": [{"type": "anger", "target": "主人",
                               "cause": "被笑了", "op": "tease",
                               "at": self.now - 30, "i0": 0.8, "reps": 1,
                               "resolved": False, "born": self.now - 30}],
                 "promises": []}
        v = self.EM.recap(state, self.now)
        self.assertEqual(v["type"], "anger")
        self.assertGreater(v["neg"], 0.5)
        self.assertFalse(os.path.exists(self.EM.STATE))


class FactLayerSyncTest(unittest.TestCase):
    """事实层：被强行抱去洗澡（forced）在 心情/欲望 里按“不情愿的事实”同步，不算开心、不算陪玩。"""
    def setUp(self):
        import mood
        import desire
        import ledger_v1
        self.M = mood
        self.D = desire
        self.L = ledger_v1
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.old = (mood.STATE, desire.CONF, desire.STATE, ledger_v1.ROOT, ledger_v1.LOCK)
        ledger_v1.ROOT = os.path.join(d, "ledger")
        ledger_v1.LOCK = os.path.join(ledger_v1.ROOT, ".ledger.lock")
        os.makedirs(ledger_v1.ROOT)
        mood.STATE = os.path.join(d, "mood.json")
        desire.CONF = os.path.join(d, "desires.json")
        desire.STATE = os.path.join(d, "desire-state.json")
        with open(desire.CONF, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"desires": [
                {"id": 4, "text": "主人陪我玩", "weight": 3, "base": 2,
                 "rise_per_hour": 0, "decay_per_hour": 0,
                 "satisfied_by": ["home_act", "home_bath"]}]}, f, ensure_ascii=False)
        self.now = time.mktime(time.strptime("2026-12-16 22:50", "%Y-%m-%d %H:%M"))
        with open(desire.STATE, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"updated": self.now, "seen": [], "levels": {"4": 4.0}}, f)

    def tearDown(self):
        self.M.STATE, self.D.CONF, self.D.STATE, self.L.ROOT, self.L.LOCK = self.old
        self.tmp.cleanup()

    def _home(self, **row):
        base = {"channel": "home", "who": "他", "at": self.now, "op": "home_bath",
                "verbatim": "主人给浴盆放了水"}
        base.update(row)
        self.L.append("events", base, day="2026-12-16")

    def test_forced_bath_lowers_mood(self):
        base = self.M.tick(self.now - 1)
        self.assertAlmostEqual(base, 62.0, places=1)
        self._home(event_id="ev-mood-f", fact="bath", forced=True, her_stance="refuse",
                   verbatim="主人把你抱进浴盆，给你洗了澡")
        v = self.M.tick(self.now + 1)
        self.assertAlmostEqual(v, base - 2, places=2)

    def test_willing_bath_still_raises_mood(self):
        base = self.M.tick(self.now - 1)
        self._home(event_id="ev-mood-w", fact="bath", forced=False, her_stance="accept",
                   verbatim="主人给浴盆放了水，你开心地游进去拍水")
        v = self.M.tick(self.now + 1)
        self.assertAlmostEqual(v, base + 4, places=2)

    def test_forced_bath_does_not_satisfy_play_desire(self):
        self._home(event_id="ev-des-f", fact="bath", forced=True, her_stance="refuse",
                   verbatim="主人把你抱进浴盆，给你洗了澡")
        _d, levels = self.D.tick(self.now + 1)
        self.assertAlmostEqual(levels["4"], 4.0, places=2)

    def test_willing_bath_still_satisfies_play_desire(self):
        self._home(event_id="ev-des-w", fact="bath", forced=False, her_stance="accept",
                   verbatim="主人给浴盆放了水，你开心地游进去拍水")
        _d, levels = self.D.tick(self.now + 1)
        self.assertAlmostEqual(levels["4"], 2.5, places=2)

    def test_manual_fact_mood_delta(self):
        base = self.M.tick(self.now - 1)
        self._home(op="home_fact", event_id="ev-mf-1", fact="manual",
                   verbatim="主人把你抱去洗澡了", mood_delta=6)
        v = self.M.tick(self.now + 1)
        self.assertAlmostEqual(v, base + 6, places=2)

    def test_manual_fact_desire_delta(self):
        self._home(op="home_fact", event_id="ev-mf-2", fact="manual",
                   verbatim="主人给你买了新玩具", desire_id="4", desire_delta=-1)
        _d, levels = self.D.tick(self.now + 1)
        self.assertAlmostEqual(levels["4"], 3.0, places=2)

    def test_manual_fact_without_fields_leaves_mood_and_desire(self):
        base = self.M.tick(self.now - 1)
        self._home(op="home_fact", event_id="ev-mf-3", fact="manual",
                   verbatim="窗外刮风了")
        self.assertAlmostEqual(self.M.tick(self.now + 1), base, places=2)
        _d, levels = self.D.tick(self.now + 2)
        self.assertAlmostEqual(levels["4"], 4.0, places=2)


class EmotionDesignTest(unittest.TestCase):
    """情绪设计：评估随语气、安抚留一点余味但不记仇、怎么应她自己定。"""
    def setUp(self):
        import emotion
        self.EM = emotion
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.old = (emotion.STATE, emotion.SELF_MSGS, emotion.TURNS)
        emotion.STATE = os.path.join(d, "emotion.json")
        emotion.SELF_MSGS = os.path.join(d, "self.jsonl")
        emotion.TURNS = os.path.join(d, "turns.jsonl")
        self.now = time.mktime(time.strptime("2026-12-14 20:14", "%Y-%m-%d %H:%M"))

    def tearDown(self):
        (self.EM.STATE, self.EM.SELF_MSGS, self.EM.TURNS) = self.old
        self.tmp.cleanup()

    def test_playful_tease_is_fun_not_mockery(self):
        t = "小傻鱼又在说傻话了😊"
        v = self.EM.turn("tease", t, t, "主人", now=self.now)
        self.assertNotIn(v.get("type"), ("anger", "wronged", "sad", "fear"))
        p = self.EM.prompt(v, "主人")
        self.assertIn("逗你玩", p)
        self.assertNotIn("笑你", p)
        self.assertNotIn("小傻鱼又在说傻话", p)
        self.assertIn("由你自己定", p)
        self.assertNotIn("先哭", p)
        self.assertNotIn("想被抱", p)

    def test_playful_nickname_is_fun_and_flat_tease_stays_mild(self):
        import focus
        v = self.EM.turn("tease", "嘿嘿，傻鲸鲸", "嘿嘿，傻鲸鲸", "主人", now=self.now)
        self.assertEqual(v.get("type"), "joy")
        p = self.EM.prompt(v, "主人")
        self.assertIn("逗你玩", p)
        self.assertNotIn("笑你", p)
        self.assertIn("亲昵", focus.build("嘿嘿，傻鲸鲸", "主人"))
        em = {"type": "anger", "i": 0.5, "op": "tease", "target": "主人"}
        hint = focus.build("小傻鱼", "主人", "tease", em, "")
        self.assertIn("闹着玩", hint)
        self.assertNotIn("先说让你难受", hint)
        v2 = self.EM.turn("tease", "小傻鱼", "小傻鱼", "主人", now=self.now + 1)
        self.assertEqual(v2.get("type"), "wronged")
        self.assertLess(v2.get("i"), 0.45)

    def test_warm_nickname_eases_without_forcing_old_grief(self):
        t = "小傻鱼又在说傻话了😊"
        self.EM.turn("tease", t, t, "主人", now=self.now)
        v = self.EM.turn("message", "小憨憨", "小憨憨", "主人", now=self.now + 179)
        self.assertNotIn(v.get("type"), ("anger", "wronged", "sad", "fear"))
        p = self.EM.prompt(v, "主人")
        self.assertIn("由你自己定", p)
        self.assertNotIn("先哭", p)
        with open(self.EM.STATE, encoding="utf-8") as f:
            st = json.load(f)
        r = self.EM.recap(st, self.now + 179)
        self.assertIn("亲昵", r.get("why") or "")
        # 不再把旧委屈/生气挂在旁边
        self.assertFalse(any(a.get("type") in ("wronged", "anger")
                             for a in (v.get("also") or [])))

    def test_soothing_leaves_residue_but_does_not_keep_grudge(self):
        v0 = self.EM.turn("tease", "小傻鱼", "小傻鱼", "主人", now=self.now)
        self.assertEqual(v0.get("type"), "wronged")
        self.assertLess(v0.get("i"), 0.45)
        v = self.EM.turn("repair", "对不起，不笑你", "对不起，不笑你", "主人",
                         now=self.now + 30)
        self.assertNotIn(v.get("type"), ("anger", "wronged"))
        v2 = self.EM.turn("pet", "（抱抱）", "（抱抱）", "主人", now=self.now + 240)
        self.assertNotIn(v2.get("type"), ("anger", "wronged", "sad", "fear"))

    def test_ignored_while_alone_but_not_punished_on_return(self):
        with open(self.EM.STATE, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"since": 0, "seen": [], "episodes": [], "promises": []}, f)
        with open(self.EM.SELF_MSGS, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"at": self.now - 3600, "text": "主人你在不在"}) + "\n")
        with open(self.EM.TURNS, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"at": self.now - 7200, "who": "主人"}) + "\n")
        peek = self.EM.peek(self.now)
        self.assertEqual(peek.get("type"), "sad")
        v = self.EM.turn("message", "在呢", "在呢", "主人", now=self.now)
        self.assertNotIn(v.get("type"), ("anger", "wronged", "sad", "fear"))

    def test_concern_gate_soft_for_tease_and_help_is_specific(self):
        import brain
        import focus
        g2 = brain.gate_text([{"cid": 2, "weight": 3, "text": "别笑我", "quote": "q", "depth": 1}])
        self.assertNotIn("照做", g2)
        self.assertNotIn("先哭", g2)
        self.assertIn("看你想怎样", g2)
        g3 = brain.gate_text([{"cid": 3, "weight": 5, "text": "不能没有大白饭", "quote": "q", "depth": 1}])
        self.assertIn("哭着要饭", g3)
        self.assertIn("亲昵", focus.build("小憨憨", "主人"))
        self.assertEqual(focus.build("小傻鱼", "主人"), "")
        em = {"type": "anger", "i": 0.7, "cause": "被笑了", "target": "主人"}
        self.assertEqual(brain.emotion_issue("好啦抱抱，不气了", "小傻鱼", em, "主人"), [])
        self.assertTrue(brain.emotion_issue("好呀我跟你走", "给你糖",
                                            {"type": "fear", "i": 0.6}, "陌生人"))

    def test_hug_only_closes_concerns_it_helps(self):
        import brain
        old = brain.CLOSED
        brain.CLOSED = os.path.join(self.tmp.name, "closed.json")
        try:
            out = {"episodes": [{"episode_id": "e1", "concern_ids": [1]},
                                {"episode_id": "e2", "concern_ids": [2]},
                                {"episode_id": "e3", "concern_ids": [3]}],
                   "closed": []}
            brain.close_helped(out, ["pet"])
            left = [e["episode_id"] for e in out["episodes"]]
            self.assertNotIn("e1", left)
            self.assertNotIn("e2", left)
            self.assertIn("e3", left)
            out2 = {"episodes": [{"episode_id": "e3", "concern_ids": [3]}], "closed": []}
            brain.close_helped(out2, ["repair"])
            self.assertEqual([e["episode_id"] for e in out2["episodes"]], ["e3"])
            brain.close_helped(out2, ["feed"])
            self.assertEqual(out2["episodes"], [])
        finally:
            brain.CLOSED = old

    def test_repetition_catches_repeated_sentence_tail(self):
        import brain
        prev = ["咕噜～主人的怀抱暖暖的。", "（蹭蹭）主人的手暖暖的。"]
        self.assertTrue(brain.repetition_issue("（贴贴）主人的脸暖暖的。", prev))


class SceneTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = scene.STATE
        scene.STATE = os.path.join(self.tmp.name, "scene.json")

    def tearDown(self):
        scene.STATE = self.old
        self.tmp.cleanup()

    def test_topic_and_open_question(self):
        scene.note("主人", "今天去看雪", "你想去看吗？", now=1000, op="message")
        p = scene.prompt_text("主人", now=1010, current_user="嗯")
        self.assertIn("今天去看雪", p)
        self.assertIn("上一句问过", p)

    def test_new_topic_clears_open_question(self):
        scene.note("主人", "今天去看雪", "你想去看吗？", now=1000)
        p = scene.prompt_text("主人", now=1010, current_user="不去")
        self.assertIn("今天去看雪", p)
        self.assertNotIn("上一句问过", p)

    def test_short_reply_keeps_topic(self):
        scene.note("主人", "今天去看雪", "好呀。", now=1000)
        scene.note("主人", "嗯", "那我们去。", now=1010)
        p = scene.prompt_text("主人", now=1020, current_user="")
        self.assertIn("今天去看雪", p)

    def test_short_reply_keeps_open_question(self):
        scene.note("主人", "今天去看雪", "你想去看吗？", now=1000)
        scene.note("主人", "嗯", "嗯", now=1005)
        p = scene.prompt_text("主人", now=1010, current_user="嗯")
        self.assertIn("上一句问过", p)

    def test_statement_with_ne_does_not_become_open_question(self):
        scene.note("主人", "嗯", "不饿主人～刚吃完大白饭呢", now=1000)
        p = scene.prompt_text("主人", now=1010, current_user="嗯")
        self.assertNotIn("上一句问过", p)

    def test_stale_scene_disappears(self):
        scene.note("主人", "今天去看雪", "好呀。", now=1000)
        self.assertEqual(scene.prompt_text("主人", now=1000 + scene.SCENE_TTL + 1), "")

    def test_speakers_are_separate(self):
        scene.note("主人", "主人带你看雪", "好。", now=1000)
        self.assertEqual(scene.prompt_text("陌生人", now=1010), "")


class NarrativeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        os.makedirs(os.path.join(self.d, "memory"))
        os.makedirs(os.path.join(self.d, "ledger"))
        self.old = (narrative.MEM, narrative.TURNS, narrative.DIARY, narrative.SELF_MSGS,
                    narrative.NARR, narrative.LEDGER)
        narrative.MEM = os.path.join(self.d, "memory")
        narrative.TURNS = os.path.join(narrative.MEM, "turns.jsonl")
        narrative.DIARY = os.path.join(narrative.MEM, "diary.jsonl")
        narrative.SELF_MSGS = os.path.join(narrative.MEM, "self_msgs.jsonl")
        narrative.NARR = os.path.join(narrative.MEM, "narrative.jsonl")
        narrative.LEDGER = os.path.join(self.d, "ledger")
        self.now = time.mktime(time.strptime("2026-12-07 22:30", "%Y-%m-%d %H:%M"))

    def tearDown(self):
        (narrative.MEM, narrative.TURNS, narrative.DIARY, narrative.SELF_MSGS,
         narrative.NARR, narrative.LEDGER) = self.old
        self.tmp.cleanup()

    def _write(self, path, rows):
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    def test_consolidate_day_and_dedupe(self):
        t0 = self.now - 3600
        turns = [
            {"at": t0, "user": "小鲸在吗", "assistant": "在。", "who": "主人"},
            {"at": t0 + 60, "user": "给你大白饭", "assistant": "谢谢主人。", "who": "主人"},
            {"at": t0 + 120, "user": "主人今天好累", "assistant": "抱抱。", "who": "主人"},
            {"at": t0 + 180, "user": "我不要你了", "assistant": "呜……", "who": "主人"},
        ]
        events = [
            {"kind": "events", "op": "feed", "who": "他", "verbatim": "给你大白饭", "at": t0 + 60},
            {"kind": "events", "op": "pet", "who": "他", "verbatim": "抱抱宝宝", "at": t0 + 90},
            {"kind": "events", "op": "reject", "who": "他", "verbatim": "我不要你了", "at": t0 + 180},
        ]
        self._write(narrative.TURNS, turns)
        self._write(os.path.join(narrative.LEDGER, "events-2026-12-07.jsonl"), events)
        self._write(narrative.DIARY, [{"date": "2026-12-07", "text": "今天主人喂我吃饭。", "at": self.now}])
        first = narrative.consolidate(self.now)
        second = narrative.consolidate(self.now)
        self.assertTrue(first)
        self.assertEqual(second, [])
        rows = narrative._rows(narrative.NARR)
        day = [r for r in rows if r["kind"] == "day"][0]
        self.assertIn("喂了我1次饭", day["text"])
        self.assertIn("抱/哄过我1次", day["text"])
        self.assertNotIn("不要你", day["text"])
        self.assertEqual(len([r for r in rows if r["kind"] == "diary"]), 1)

    def test_recent_day_text_prefers_latest_and_relabels_yesterday(self):
        self._write(narrative.NARR, [
            {"kind": "day", "date": "2026-12-06", "text": "今天主人抱我。", "at": self.now - 86400},
            {"kind": "day", "date": "2026-12-07", "text": "今天主人喂我。", "at": self.now},
        ])
        self.assertIn("今天", narrative.recent_day_text(self.now))
        self.assertIn("昨天", narrative.recent_day_text(self.now + 86400))

    def test_recall_today_food_uses_day_facts(self):
        self._write(narrative.TURNS, [
            {"at": self.now - 60, "user": "吃饭啦", "assistant": "好。", "who": "主人"}])
        self._write(os.path.join(narrative.LEDGER, "events-2026-12-07.jsonl"), [
            {"kind": "events", "op": "feed", "who": "他", "verbatim": "吃饭啦", "at": self.now - 60}])
        narrative.consolidate(self.now)
        bits = narrative.recall("今天喂了几次", self.now)
        self.assertTrue(bits)
        self.assertIn("今天", bits[0])
        self.assertIn("1次饭", bits[0])

    def test_day_summary_includes_home_life(self):
        t0 = self.now - 3600
        events = [
            {"kind": "events", "channel": "home", "op": "home_play", "who": "小鲸",
             "verbatim": "把积木一块块叠起来", "place": "水里", "doing": "叠积木", "at": t0},
            {"kind": "events", "channel": "home", "op": "home_note", "who": "他",
             "verbatim": "主人在门口留了一张便签：早点睡", "at": t0 + 600},
        ]
        self._write(os.path.join(narrative.LEDGER, "events-2026-12-07.jsonl"), events)
        narrative.consolidate(self.now)
        day = [r for r in narrative._rows(narrative.NARR) if r["kind"] == "day"][0]
        self.assertIn("积木", day["text"])
        self.assertIn("缸边", day["text"])
        self.assertIn("便签", day["text"])
        self.assertNotIn("主人没来", day["text"])

    def test_home_visits_count_sessions_not_messages(self):
        t0 = self.now - 3600
        events = [
            {"kind": "events", "channel": "home", "op": "home_act", "who": "他",
             "verbatim": "主人吹起一串泡泡", "at": t0},
            {"kind": "events", "channel": "home", "op": "home_quiet", "who": "他",
             "verbatim": "主人：再吹一个", "at": t0 + 60},
            {"kind": "events", "channel": "home", "op": "home_avoid", "who": "他",
             "verbatim": "你缩进篮子", "at": t0 + 90},
            {"kind": "events", "channel": "home", "op": "home_quiet", "who": "他",
             "verbatim": "你玩累了，摆摆尾巴停下来", "at": t0 + 120},
            {"kind": "events", "channel": "home", "op": "home_act", "who": "他",
             "verbatim": "主人坐下来，你游到玻璃前和主人对望", "at": t0 + 2 * 3600},
            {"kind": "events", "channel": "home", "op": "home_quiet", "who": "他",
             "verbatim": "主人摸了摸你", "at": t0 + 2 * 3600 + 30},
        ]
        self._write(os.path.join(narrative.LEDGER, "events-2026-12-07.jsonl"), events)
        narrative.consolidate(self.now)
        day = [r for r in narrative._rows(narrative.NARR) if r["kind"] == "day"][0]
        self.assertIn("到缸边来过2次", day["text"])
        self.assertNotIn("来过6次", day["text"])

    def test_plan_with_today_does_not_pull_diary(self):
        self._write(narrative.DIARY, [{"date": "2026-12-07", "text": "今天主人喂我吃饭。", "at": self.now}])
        narrative.consolidate(self.now)
        self.assertEqual(narrative.recall("今天带你去窗边看雪好不好", self.now), [])

    def test_preference_is_kept_and_latest_wins(self):
        self._write(narrative.TURNS, [
            {"at": self.now - 100, "user": "我喜欢下雨", "assistant": "嗯。", "who": "主人"},
            {"at": self.now - 50, "user": "我不喜欢下雨", "assistant": "好。", "who": "主人"},
        ])
        narrative.consolidate(self.now)
        rows = [r for r in narrative._rows(narrative.NARR) if r["kind"] == "pref"]
        self.assertTrue(rows)
        bits = narrative.recall("主人喜欢什么", self.now)
        self.assertTrue(bits)
        self.assertIn("不喜欢", bits[0])

    def test_preference_question_is_not_stored_as_preference(self):
        self._write(narrative.TURNS, [
            {"at": self.now - 100, "user": "我最喜欢吃什么", "assistant": "大白饭。", "who": "主人"}])
        narrative.consolidate(self.now)
        rows = [r for r in narrative._rows(narrative.NARR) if r["kind"] == "pref"]
        self.assertEqual(rows, [])

    def test_owner_can_ask_own_preference(self):
        self._write(narrative.TURNS, [
            {"at": self.now - 100, "user": "我喜欢吃鱼", "assistant": "嗯。", "who": "主人"}])
        narrative.consolidate(self.now)
        bits = narrative.recall("我喜欢吃什么", self.now)
        self.assertTrue(bits)
        self.assertIn("鱼", bits[0])

    def test_owner_preference_works_before_consolidation(self):
        self._write(narrative.TURNS, [
            {"at": self.now - 100, "user": "我喜欢吃鱼", "assistant": "嗯。", "who": "主人"}])
        bits = narrative.recall("我喜欢吃什么", self.now)
        self.assertTrue(bits)
        self.assertIn("鱼", bits[0])


class FocusTest(unittest.TestCase):
    def test_question_priority(self):
        self.assertIn("先回答", focus.build("你饿不饿"))

    def test_backchannel_followup(self):
        self.assertIn("接着", focus.build("嗯", scene_text="- 你上一句问过：“去不去？”"))

    def test_backchannel_keeps_scene_topic(self):
        self.assertIn("刚才", focus.build("嗯", scene_text="- 刚才你们在说：看雪。"))

    def test_stranger_question_gets_short_hint(self):
        got = focus.build("你知道我最喜欢吃什么吗", speaker="陌生人")
        self.assertIn("不要叫他主人", got)
        self.assertNotIn("大白饭", got)

    def test_photo_priority(self):
        self.assertIn("照片", focus.build("", sight=True))

    def test_wrong_target_does_not_override(self):
        em = {"type": "anger", "i": 0.8, "target": "陌生人"}
        self.assertEqual(focus.build("嗯", speaker="主人", em=em), "")

    def test_statement_with_ne_is_not_a_question(self):
        self.assertEqual(focus.build("不饿主人～刚吃完大白饭呢"), "")

    def test_playful_bite_is_not_feeding(self):
        got = focus.build("可以吃一口吗")
        self.assertIn("逗你玩", got)
        self.assertIn("不是要喂你", got)
        self.assertEqual(focus.build("吃一口大白饭吧"), "")

    def test_joke_about_eating_whale_is_not_feeding(self):
        import brain
        for text in ("吃掉小鲸😊！", "我要吃掉你", "吃小鲸", "吃亏了"):
            self.assertEqual(brain.infer_op(text), "message", text)
        self.assertEqual(brain.infer_op("吃掉你的白饭"), "take_food")
        self.assertEqual(brain.infer_op("吃掉大白饭"), "feed")
        got = focus.build("吃掉小鲸😊！")
        self.assertIn("逗你玩", got)
        self.assertEqual(focus.build("吃掉你的白饭"), "")

    def test_hypothetical_leave_and_tease_hug(self):
        import brain
        for text in ("不要主人的话主人就走了", "不要主人的话我就走了"):
            self.assertEqual(brain.infer_op(text), "message", text)
        self.assertEqual(brain.infer_op("那我走了"), "leave")
        self.assertEqual(brain.infer_op("抱抱小傻鲸！"), "tease")
        self.assertEqual(brain.text_extra_ops("tease", "抱抱小傻鲸！", "主人"), ["pet"])
        self.assertEqual(brain.text_extra_ops("tease", "小傻鱼", "主人"), [])
        self.assertEqual(brain.text_extra_ops("pet", "抱抱", "主人"), [])

    def test_history_question_points_at_backstory(self):
        got = focus.build("以前你住在哪呀")
        self.assertIn("纸盒", got)

    def test_memory_question_points_at_recall(self):
        got = focus.build("给你发过外面的照片，你还记得吗")
        self.assertIn("你记得", got)
        self.assertIn("记不清", focus.build("还发过什么呀"))
        got2 = focus.build("前几天带我出去看了什么呀")
        self.assertIn("没出去过", got2)

    def test_yaobuyao_is_polarity_question(self):
        got = focus.build("要不要主人")
        self.assertIn("你到底要不要", got)
        self.assertIn("别顺着上一轮的“不要”", got)

    def test_question_about_not_moving_uses_home_state(self):
        import brain
        q = "小鲸不想动吗"
        self.assertIn("此刻在家", focus.build(q, "主人"))
        self.assertNotIn("要不要", focus.build(q, "主人"))
        self.assertIn("要不要", focus.build("要不要主人", "主人"))
        self.assertIn("要不要", focus.build("你不想主人吗", "主人"))
        ht = ("- 你在篮子，藏猫猫。\n"
              "- 刚才在缸边：你窝在篮子里，不太想动。现在缩在篮子边上，憋着不出声。"
              "你此刻就是这样，主人问起就照实说，别反着说。")
        hint = focus.build(q, "主人", "message", None, "", home_text=ht)
        self.assertIn("不太想动", hint)
        self.assertIn("别反着说", hint)
        self.assertTrue(brain.state_issue("我想动！我要去找主人！", q, ht))
        self.assertEqual(brain.state_issue("不想动呢，想窝着。", q, ht), [])
        self.assertEqual(brain.state_issue("我想动！", "今天天气好吗", ht), [])

    def test_very_hungry_mentions_food_even_when_cuddled(self):
        import brain, satiety, desire
        got = focus.build("", "主人", "message", None, "", belly=10)
        self.assertIn("肚子很饿", got)
        self.assertIn("抱抱", got)
        self.assertNotIn("肚子很饿", focus.build("", "主人", "message", None, "", belly=50))
        self.assertNotIn("肚子很饿", focus.build("", "陌生人", "message", None, "", belly=10))
        self.assertNotIn("肚子很饿", focus.build("喂饭", "主人", "feed", None, "", belly=10))
        both = focus.build("嗯", "主人", "message", None, "- 你们在说：看雪。", belly=10)
        self.assertIn("接着", both)
        self.assertIn("肚子很饿", both)
        self.assertIn("很饿", satiety.prompt_text(10))
        self.assertIn("抱", satiety.prompt_text(10))
        des, lvs = desire.levels_now(time.time())
        self.assertNotIn("没问到就别主动提", desire.tendency(des, lvs, 10))
        self.assertTrue(brain.hunger_issue("主人抱抱～", "宝宝", 10, "message"))
        self.assertEqual(brain.hunger_issue("肚子饿了，想吃饭", "宝宝", 10, "message"), [])
        self.assertEqual(brain.hunger_issue("主人抱抱～", "宝宝", 35, "message"), [])
        self.assertEqual(brain.hunger_issue("主人抱抱～", "喂饭", 10, "feed"), [])


class MemoryHonestyTest(unittest.TestCase):
    def test_episode_recall_photos_and_outings(self):
        import memory, time
        from unittest import mock
        pics = [(1797082200, "看看雪"), (1797082300, "雪中小屋")]
        with mock.patch.object(memory, "_photo_events", return_value=pics):
            got = memory._episode_recall("给你发过外面的照片，你还记得吗", time.time())
        joined = chr(10).join(got)
        self.assertIn("发过照片", joined)
        self.assertIn("看看雪", joined)
        self.assertIn("没有跟主人出去过", joined)

    def test_episode_recall_uses_real_events(self):
        import memory, time
        from unittest import mock
        fake = [{"at": time.time() - 3600, "op": "home_play",
                 "verbatim": "一起吹了泡泡", "who": "小鲸"}]
        with mock.patch.object(memory.N, "_events_for", return_value=fake):
            got = memory._episode_recall("我们一起玩过什么呀", time.time())
        self.assertTrue(any("一起玩" in x for x in got))

    def test_recall_answers_photo_question(self):
        import memory, time
        from unittest import mock
        with mock.patch.object(memory, "_photo_events", return_value=[(1797082200, "看看雪")]):
            out = memory.recall("给你发过外面的照片，你还记得吗")
        self.assertTrue("主人发来照片" in out or "发过照片" in out)

    def test_no_confab_rule_in_system(self):
        import brain
        txt = brain.system_prompt("s", "g")
        self.assertIn("别顺着他的话编", txt)
        self.assertIn("没有跟主人出去过", txt)

    def test_anchor_allows_doing_what_she_wants(self):
        import brain
        import intent
        self.assertIn("想干什么就干什么", brain.system_prompt("s", "g"))
        self.assertIn("想干什么就干什么", intent._persona_system())

    def test_zhuji_typo(self):
        import brain
        self.assertEqual(brain.polish("哈哈～主机笑！"), "哈哈～主人笑！")


class MemoryPreferenceTest(unittest.TestCase):
    def setUp(self):
        import memory
        self.memory = memory
        self.old = (memory._load_facts, memory._semantic, memory._turns)
        memory._load_facts = lambda: dict(memory.SEED)
        memory._semantic = lambda u, speaker=None: []
        memory._turns = lambda limit=60: []

    def tearDown(self):
        self.memory._load_facts, self.memory._semantic, self.memory._turns = self.old

    def test_other_speaker_preference_does_not_use_my_food(self):
        got = self.memory.recall("你知道我最喜欢吃什么吗", speaker="陌生人")
        self.assertNotIn("大白饭", got)

    def test_owner_hungry_still_uses_my_food(self):
        got = self.memory.recall("你饿不饿", speaker="主人")
        self.assertIn("大白饭", got)


class GrowthTest(unittest.TestCase):
    def setUp(self):
        import growth
        self.growth = growth
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (growth.FILE, growth.LOG)
        growth.FILE = os.path.join(self.tmp.name, "growth.json")
        growth.LOG = os.path.join(self.tmp.name, "growth-log.jsonl")

    def tearDown(self):
        self.growth.FILE, self.growth.LOG = self.old
        self.tmp.cleanup()

    def test_add_and_prompt_text(self):
        self.growth.add("skill", "想姐姐的时候会叫一声。", evidence="x")
        self.assertEqual(self.growth.prompt_text(), "· 想姐姐的时候会叫一声。")
        self.assertTrue(os.path.exists(self.growth.FILE))

    def test_add_rejects_empty_duplicate_and_long(self):
        with self.assertRaises(ValueError):
            self.growth.add("habit", "   ")
        with self.assertRaises(ValueError):
            self.growth.add("habit", "太" * (self.growth.MAX_TEXT + 1))
        self.growth.add("habit", "会用鲸鲸回答")
        with self.assertRaises(ValueError):
            self.growth.add("like", " 会用鲸鲸回答 ")

    def test_unknown_kind_is_other(self):
        rec = self.growth.add("nonsense", "会自己坐好")
        self.assertEqual(rec["kind"], "other")

    def test_max_active_is_enforced(self):
        for i in range(self.growth.MAX_ACTIVE):
            self.growth.add("habit", "习惯%d" % i)
        with self.assertRaises(ValueError):
            self.growth.add("habit", "再来一条")

    def test_retire_hides_from_prompt_and_logs(self):
        rec = self.growth.add("like", "喜欢吃鱼鱼")
        self.assertTrue(self.growth.retire(rec["id"], "测试"))
        self.assertEqual(self.growth.prompt_text(), "")
        self.assertFalse(self.growth.retire(rec["id"]))
        with open(self.growth.LOG, encoding="utf-8") as f:
            log = f.read()
        self.assertIn("retire", log)

    def test_prompt_text_keeps_only_last_two(self):
        for t in ("第一条", "第二条", "第三条"):
            self.growth.add("habit", t)
        got = self.growth.prompt_text(limit=2)
        self.assertNotIn("第一条", got)
        self.assertIn("第二条", got)
        self.assertIn("第三条", got)

    def test_system_prompt_includes_growth_block(self):
        import brain
        self.growth.add("relationship", "她学会了把玩具收好。")
        p = brain.system_prompt("现在没有压着的事。", "没有额外限制，正常说话。")
        self.assertIn("后来长出来的", p)
        self.assertIn("她学会了把玩具收好。", p)
        self.assertIn("不要背出来", p)



class TimeSenseTest(unittest.TestCase):
    """时间感：现在(含UTC) + 分角色间隔 + 最近对话时间表 + 今天几点醒的。"""

    def setUp(self):
        import sleep as SL
        import life as LIFE_M
        self.SL = SL
        self.L = LIFE_M
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (SL.STATE, SL.LOG, LIFE_M.LAST_HUMAN, LIFE_M.TURNS)
        SL.STATE = os.path.join(self.tmp.name, "sleep.json")
        SL.LOG = os.path.join(self.tmp.name, "sleep-log.jsonl")
        LIFE_M.LAST_HUMAN = os.path.join(self.tmp.name, "last-human.json")
        LIFE_M.TURNS = os.path.join(self.tmp.name, "turns.jsonl")
        self.now = time.mktime((2026, 12, 15, 13, 30, 0, 0, 0, -1))
        self.wake = time.mktime((2026, 12, 15, 5, 39, 0, 0, 0, -1))

    def tearDown(self):
        (self.SL.STATE, self.SL.LOG, self.L.LAST_HUMAN, self.L.TURNS) = self.old
        self.tmp.cleanup()

    def _write(self, path, obj):
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            if isinstance(obj, list):
                for r in obj:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
            else:
                json.dump(obj, f, ensure_ascii=False)

    def test_format_gap_and_abs_time(self):
        self.assertEqual(self.L.format_gap(30), "不到 1 分钟")
        self.assertEqual(self.L.format_gap(600), "10 分钟")
        self.assertEqual(self.L.format_gap(3900), "1 小时 5 分")
        self.assertEqual(self.L.format_gap(3600 * 2), "2 小时")
        self.assertEqual(self.L.format_gap(90000), "1 天 1 小时")
        y1 = time.mktime((2026, 12, 14, 23, 59, 0, 0, 0, -1))
        y2 = time.mktime((2026, 12, 15, 0, 1, 0, 0, 0, -1))
        self.assertEqual(self.L.abs_time(y2, y1), "昨天 23:59")
        self.assertEqual(self.L.abs_time(y2, y2), "今天 00:01")
        old = time.mktime((2026, 12, 1, 19, 35, 0, 0, 0, -1))
        self.assertEqual(self.L.abs_time(y2, old), "12-01 19:35")
        older = time.mktime((2025, 12, 1, 19, 35, 0, 0, 0, -1))
        self.assertEqual(self.L.abs_time(y2, older), "2025-12-01 19:35")

    def test_now_line_has_role_gaps_timeline_and_wake_time(self):
        yest = time.mktime((2026, 12, 14, 21, 35, 0, 0, 0, -1))
        today = time.mktime((2026, 12, 15, 13, 2, 0, 0, 0, -1))
        self._write(self.SL.STATE, {"asleep": False, "at": self.wake,
                                    "wake_at": self.wake, "debt": 0.0})
        yest_sleep = time.mktime((2026, 12, 14, 21, 35, 0, 0, 0, -1))
        with open(self.SL.LOG, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"event": "sleep", "at": yest_sleep}) + "\n")
            f.write(json.dumps({"event": "wake", "at": self.wake}) + "\n")
        self._write(self.L.LAST_HUMAN, {"at": today})
        self._write(self.L.TURNS, [
            {"at": yest, "user": "晚安", "assistant": "主人晚安。", "who": "主人"},
            {"at": today, "user": "（抱抱）", "assistant": "肚子饿了。", "who": "主人"},
        ])
        text = self.L.now_line(self.now, 10, timeline=True)
        self.assertIn("UTC", text)
        self.assertIn("距上一条主人消息：28 分钟（今天 13:02）", text)
        self.assertIn("距你上一条回复：28 分钟（今天 13:02）", text)
        self.assertIn("今天主人已经跟你说了1轮（最早一次在 13:02）", text)
        self.assertIn("最近对话：", text)
        self.assertIn("- 昨天 21:35 主人", text)
        self.assertIn("- 今天 13:02 你", text)
        self.assertIn("今天醒来：05:39（已经醒了 7 小时 51 分", text)
        self.assertIn("上一觉：昨天 21:35 睡着的（睡了 8 小时 4 分）", text)
        self.assertIn("肚子：很饿", text)
        plain = self.L.now_line(self.now, 10)
        self.assertNotIn("最近对话", plain)
        self.assertIn("距上一条主人消息：28 分钟（今天 13:02）", plain)

    def test_intent_state_block_has_date(self):
        import intent as IT
        text = IT._state_block({"belly": 60}, {"place": "水里", "doing": "待着"}, self.now)
        self.assertIn("12月15日 周二", text)

    def test_wake_question_focuses_on_wake_time(self):
        self.assertIn("今天醒来", focus.build("今天啥时候起的呀"))
        self.assertIn("今天醒来", focus.build("你几点醒的呀"))
        self.assertIn("上一觉", focus.build("昨晚啥时候睡的还记得吗"))


class SatietySleepTest(unittest.TestCase):
    def setUp(self):
        import satiety
        import sleep as SL
        self.S = satiety
        self.SL = SL
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (satiety.STATE, SL.STATE, SL.LOG)
        satiety.STATE = os.path.join(self.tmp.name, "satiety.json")
        SL.STATE = os.path.join(self.tmp.name, "sleep.json")
        SL.LOG = os.path.join(self.tmp.name, "sleep-log.jsonl")

    def tearDown(self):
        self.S.STATE, self.SL.STATE, self.SL.LOG = self.old
        self.tmp.cleanup()

    def _log(self, *events):
        with open(self.SL.LOG, "w", encoding="utf-8") as f:
            for kind, at in events:
                f.write(json.dumps({"event": kind, "at": at}) + "\n")

    def _at(self, hour, minute=0, day=9):
        return time.mktime((2026, 12, day, hour, minute, 0, 0, 0, -1))

    def _write(self, value, at):
        with open(self.S.STATE, "w", encoding="utf-8") as f:
            json.dump({"value": value, "at": at, "last_feed_at": at}, f)

    def test_overnight_drops_slower(self):
        self._write(80, self._at(23, 0))
        self._log(("sleep", self._at(22, 30)))
        # 23:00→06:00 全在睡，7 小时只掉 10.5（1.5/小时）
        self.assertAlmostEqual(self.S.peek(self._at(6, 0, day=10)), 69.5, delta=0.2)

    def test_only_awake_part_uses_day_rate(self):
        self._write(100, self._at(21, 0))
        self._log(("sleep", self._at(22, 30)))
        # 21:00→23:00：醒 1.5h 掉 10.5，睡 0.5h 掉 0.75
        self.assertAlmostEqual(self.S.peek(self._at(23, 0)), 88.75, delta=0.2)

    def test_awake_decay_still_works(self):
        self._write(60, self._at(9, 0))
        self.assertAlmostEqual(self.S.peek(self._at(10, 0)), 53.0, delta=0.2)

    def test_fed_before_sleep_keeps_value(self):
        self._write(50, self._at(22, 0))
        self._log(("sleep", self._at(22, 30)))
        self.assertEqual(self.S.feed(now=self._at(22, 0)), 100)
        # 醒 0.5h 掉 3.5，睡 7.5h 掉 11.25
        self.assertAlmostEqual(self.S.peek(self._at(6, 0, day=10)), 85.25, delta=0.2)



class FlexibleSleepTest(unittest.TestCase):
    def setUp(self):
        import sleep as SL
        self.SL = SL
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (SL.STATE, SL.LOG)
        SL.STATE = os.path.join(self.tmp.name, "sleep.json")
        SL.LOG = os.path.join(self.tmp.name, "sleep-log.jsonl")
        with open(SL.STATE, "w", encoding="utf-8") as f:
            json.dump({"asleep": False, "at": 0, "wake_at": 0,
                       "duration": 0, "debt": 0.0}, f)

    def tearDown(self):
        self.SL.STATE, self.SL.LOG = self.old
        self.tmp.cleanup()

    def _at(self, hour, minute=0, day=10):
        return time.mktime((2026, 12, day, hour, minute, 0, 0, 0, -1))

    def test_sleep_and_wake_state(self):
        self.SL.sleep(self._at(21, 30), "model", "鲸睡了")
        self.assertTrue(self.SL.is_asleep(self._at(22, 0)))
        self.SL.wake(self._at(23, 0), "message", "主人来了")
        self.assertFalse(self.SL.is_asleep(self._at(23, 5)))

    def test_night_sleep_lasts_eight_hours(self):
        self.SL.sleep(self._at(22, 0), "model")
        self.assertTrue(self.SL.tick(self._at(5, 0, day=11))["asleep"])
        st = self.SL.tick(self._at(6, 30, day=11))
        self.assertFalse(st["asleep"])
        self.assertLessEqual(st.get("debt") or 0, 0.01)

    def test_daytime_is_a_short_nap(self):
        self.SL.sleep(self._at(13, 0), "model")
        self.assertTrue(self.SL.tick(self._at(14, 30))["asleep"])
        self.assertFalse(self.SL.tick(self._at(15, 10))["asleep"])

    def test_early_wake_carries_tiredness(self):
        self.SL.sleep(self._at(22, 0), "model")
        st = self.SL.wake(self._at(23, 0), "message")
        self.assertGreater(st.get("debt") or 0, 0.5)

    def test_slept_seconds_between_events(self):
        self.SL.sleep(self._at(22, 0), "model")
        self.SL.wake(self._at(7, 0, day=11), "rested")
        self.assertAlmostEqual(
            self.SL.slept_seconds(self._at(23, 0), self._at(6, 0, day=11)),
            7 * 3600, delta=1)

    def test_sleep_talk_recognition(self):
        import brain
        self.assertTrue(brain.sleep_talk("鲸鲸睡啦……主人晚安"))
        self.assertTrue(brain.sleep_talk("主人睡觉啦，鲸鲸也睡。"))
        self.assertTrue(brain.sleep_talk("嗯嗯～困了，想睡觉。"))
        self.assertFalse(brain.sleep_talk("我不睡！"))
        self.assertFalse(brain.sleep_talk("别人在睡觉！小只喜欢主人！"))

    def test_owner_directive_counts_as_sleep(self):
        import brain
        self.assertTrue(brain.owner_says_sleep("主人", "小鲸去睡吧"))
        self.assertTrue(brain.owner_says_sleep("主人", "晚安"))
        self.assertFalse(brain.owner_says_sleep("主人", "小鲸还想不想再睡一下呀"))
        self.assertFalse(brain.owner_says_sleep("陌生人", "去睡吧"))



class LonelinessSleepTest(unittest.TestCase):
    def setUp(self):
        import sleep as SL
        import life as LIFE_M
        self.SL = SL
        self.LIFE_M = LIFE_M
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (SL.STATE, SL.LOG, LIFE_M.LAST_HUMAN)
        SL.STATE = os.path.join(self.tmp.name, "sleep.json")
        SL.LOG = os.path.join(self.tmp.name, "sleep-log.jsonl")
        LIFE_M.LAST_HUMAN = os.path.join(self.tmp.name, "last-human.json")

    def tearDown(self):
        self.SL.STATE, self.SL.LOG, self.LIFE_M.LAST_HUMAN = self.old
        self.tmp.cleanup()

    def _at(self, hour, minute=0, day=10):
        return time.mktime((2026, 12, day, hour, minute, 0, 0, 0, -1))

    def _human(self, at):
        with open(self.LIFE_M.LAST_HUMAN, "w", encoding="utf-8") as f:
            json.dump({"at": at}, f)

    def _log(self, *events):
        with open(self.SL.LOG, "w", encoding="utf-8") as f:
            for kind, at in events:
                f.write(json.dumps({"event": kind, "at": at}) + "\n")

    def test_sleep_time_does_not_add_loneliness(self):
        self._human(self._at(23, 0))
        self._log(("sleep", self._at(23, 0)))
        self.assertEqual(self.LIFE_M.loneliness(self._at(3, 0, day=11)), 0)

    def test_awake_part_counts_and_sleep_part_does_not(self):
        self._human(self._at(20, 0))
        self._log(("sleep", self._at(22, 30)), ("wake", self._at(23, 30, day=11)))
        # 20:00→23:30 只醒着 2.5h
        self.assertAlmostEqual(self.LIFE_M.loneliness(self._at(23, 30)), 62.5, delta=0.2)

    def test_without_sleep_log_grows_as_before(self):
        self._human(self._at(23, 0))
        self.assertAlmostEqual(self.LIFE_M.loneliness(self._at(1, 0, day=11)), 50.0, delta=0.2)

    def test_waking_resumes_from_frozen_value(self):
        self._human(self._at(21, 0))
        self._log(("sleep", self._at(22, 0)), ("wake", self._at(7, 0, day=11)))
        self.assertAlmostEqual(self.LIFE_M.loneliness(self._at(7, 0, day=11)), 25.0, delta=0.2)
        self.assertAlmostEqual(self.LIFE_M.loneliness(self._at(8, 0, day=11)), 50.0, delta=0.2)



class LifeTickPolicyTest(unittest.TestCase):
    def test_self_sleep_needs_high_sleepiness_and_quiet(self):
        import life_tick as LT
        now = 1796946000.0
        self.assertFalse(LT.should_self_sleep(91, now - 3600, now))
        self.assertFalse(LT.should_self_sleep(92, now - 600, now))
        self.assertTrue(LT.should_self_sleep(92, now - 1800, now))
        self.assertTrue(LT.should_self_sleep(95, 0, now))

    def test_diary_ref_for_onset(self):
        import life_tick as LT
        evening = time.mktime((2026, 12, 11, 20, 0, 0, 0, 0, -1))
        morning = time.mktime((2026, 12, 11, 7, 0, 0, 0, 0, -1))
        night = time.mktime((2026, 12, 11, 3, 0, 0, 0, 0, -1))
        self.assertEqual(time.strftime("%Y-%m-%d", time.localtime(LT.diary_ref_for_onset(evening))),
                         "2026-12-11")
        self.assertEqual(time.strftime("%Y-%m-%d", time.localtime(LT.diary_ref_for_onset(morning))),
                         "2026-12-10")
        self.assertEqual(time.strftime("%Y-%m-%d", time.localtime(LT.diary_ref_for_onset(night))),
                         "2026-12-10")

    def test_diary_accepts_baby_length_writing(self):
        import life_tick as LT
        text = ("鲸鲸睡觉啦～\n主人陪我去散步，像月亮一样亮。\n"
                "白米饭香香，主人抱我，我笑。\n呜……星星也说“主人爱我”。\n鲸鲸爱主人，永远！")
        self.assertTrue(LT.diary_ok(text))
        self.assertFalse(LT.diary_ok("呜。"))
        self.assertFalse(LT.diary_ok("主人说AI模型在设定参数。" + text))

    def test_diary_allows_others_but_not_parents(self):
        import life_tick as LT
        base = "今天邻居家的姐姐来找我玩，我们一起躲猫猫，躲在篮子后面，玩得好开心呀，后来我喝了很多水，呜～主人晚安。"
        self.assertTrue(LT.diary_ok(base))
        self.assertFalse(LT.diary_ok("今天妈妈来了，我们玩了一会儿，吃了大白饭，好开心，呜～主人晚安。"))

    def test_diary_material_counts_feed(self):
        import life_tick as LT
        from unittest import mock
        now = 1797378974.0
        rows = [{"at": now, "op": "feed", "who": "他", "verbatim": "来，吃大白饭",
                 "channel": "小鱼-本地聊天"}]
        with mock.patch.object(LT, "today_self", return_value=[]), \
                mock.patch.object(LT, "todays_turns", return_value=[]), \
                mock.patch.object(LT.HW, "highlights", return_value=[]):
            material, feeds, owner = LT.diary_material(now, rows)
        self.assertEqual(len(feeds), 1)
        self.assertIn("被喂饭】1 次", material)

    def test_missing_diary_days_backfills_with_data_only(self):
        import life_tick as LT
        old = (LT.DIARY, LT.LEDGER, LT.TURNS, LT.SELF_MSGS)
        try:
            with tempfile.TemporaryDirectory() as d:
                led = os.path.join(d, "ledger")
                os.makedirs(led)
                LT.DIARY = os.path.join(d, "diary.jsonl")
                LT.LEDGER = led
                LT.TURNS = os.path.join(d, "turns.jsonl")
                LT.SELF_MSGS = os.path.join(d, "self.jsonl")
                with open(LT.DIARY, "w", encoding="utf-8") as f:
                    f.write(json.dumps({"date": "2026-12-14", "text": "已有", "at": 1},
                                       ensure_ascii=False) + "\n")
                with open(os.path.join(led, "events-2026-12-13.jsonl"), "w",
                          encoding="utf-8") as f:
                    f.write(json.dumps({"kind": "events", "at": 1,
                                        "channel": "home", "op": "home_play",
                                        "verbatim": "玩了一会儿"}, ensure_ascii=False) + "\n")
                now = time.mktime((2026, 12, 15, 10, 0, 0, 0, 0, -1))
                got = LT.missing_diary_days(now)
                self.assertEqual([g[0] for g in got], ["2026-12-13"])
                self.assertEqual(time.strftime("%Y-%m-%d %H:%M",
                                               time.localtime(got[0][1])),
                                 "2026-12-13 21:30")
        finally:
            (LT.DIARY, LT.LEDGER, LT.TURNS, LT.SELF_MSGS) = old

    def test_hunger_cap_counts_recent_food_talk(self):
        import life_tick as LT
        now = 1796946000.0
        rows = [
            {"at": now - 100, "text": "主人我饿了。"},
            {"at": now - 200, "text": "想吃大白饭。"},
            {"at": now - 300, "text": "主人看星星吗。"},
            {"at": now - 25 * 3600, "text": "主人我饿。"},
        ]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "self.jsonl")
            with open(p, "w", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
            old = LT.SELF_MSGS
            LT.SELF_MSGS = p
            try:
                self.assertEqual(LT.hunger_count(now), 2)
            finally:
                LT.SELF_MSGS = old

    def test_no_food_fallback_has_no_food_words(self):
        import life_tick as LT
        from unittest import mock
        with mock.patch.object(LT, "call_model", side_effect=Exception("off")), \
                mock.patch.object(LT, "log"), \
                mock.patch.object(LT, "last_self_texts", return_value=[]):
            text = LT.make_message("meal", time.time(), 10, 20, 100, 60, [], None, "",
                                   no_food=True)
        self.assertFalse(LT.HUNGER_RE.search(text), text)


class SpeakerFixTest(unittest.TestCase):
    def test_stranger_touch_requests_are_not_being_petted(self):
        import brain
        for text in ("你先摸我的吧——轻一点哦。", "嗯，等主人来了就让他摸。现在先跟我待着。"):
            self.assertEqual(brain.infer_op(text, "陌生人"), "message", text)
        self.assertEqual(brain.infer_op("我抱你。", "陌生人"), "pet")
        self.assertEqual(brain.infer_op("摸摸头"), "pet")
        self.assertEqual(brain.infer_op("我摸摸头"), "pet")
        self.assertEqual(brain.infer_op("给你大白饭"), "feed")

    def test_stranger_is_not_called_master(self):
        import brain
        self.assertTrue(brain.speaker_master_issue("主人摸摸，尾巴翘起来～", "", "陌生人"))
        self.assertEqual(brain.speaker_master_issue("尾巴摇摇，想摸摸主人。", "", "陌生人"), [])
        self.assertEqual(brain.speaker_master_issue("主人摸摸", "", "主人"), [])

    def test_only_master_can_feed(self):
        import brain
        self.assertTrue(brain.feed_allowed("主人"))
        self.assertFalse(brain.feed_allowed("陌生人"))
        self.assertEqual(brain.resolve_ops("主人", "给你大白饭", "给你大白饭", []),
                         ("feed", []))
        self.assertEqual(brain.resolve_ops("主人", "", "给你大白饭", ["喂饭"]),
                         ("feed", ["feed"]))
        self.assertEqual(brain.resolve_ops("陌生人", "给你大白饭", "给你大白饭", [])[0],
                         "message")
        p = brain.system_prompt("现在没有压着的事。", "没有额外限制，正常说话。", speaker="陌生人")
        self.assertIn("陌生人在跟你说话", p)
        self.assertIn("不要叫他主人", p)

    def test_feed_words(self):
        import brain
        for text in ("那行吧，再给你盛半碗，就半碗。", "给你端一碗来"):
            self.assertEqual(brain.infer_op(text, "陌生人"), "feed", text)
        self.assertEqual(brain.infer_op("给你盛一碗水"), "message")
        self.assertEqual(brain.polish("好想大饭"), "好想大白饭")
        self.assertTrue(brain.full_feed_issue("想吃大白饭～", 94, "feed"))
        self.assertTrue(brain.full_feed_issue("哦，要大白饭！", 100, "feed"))
        self.assertEqual(brain.full_feed_issue("吃饱啦。", 94, "feed"), [])
        self.assertEqual(brain.full_feed_issue("不饿了，谢谢。", 100, "feed"), [])
        self.assertEqual(brain.full_feed_issue("想吃大白饭～", 50, "feed"), [])

    def test_lively_tone_guards_do_not_force_flat_periods(self):
        import brain
        p = brain.system_prompt("现在没有压着的事。", "没有额外限制，正常说话。")
        self.assertNotIn("句尾多用句号", p)
        self.assertIn("别像答录机", p)
        self.assertIn("别干巴巴像答录机", brain.ANCHOR)
        prev2 = ["去海边看浪花！", "回来吃饭啦！"]
        self.assertEqual(brain.repetition_issue("我也想去玩！", prev2), [])
        prev3 = prev2 + ["今天真开心！"]
        self.assertTrue(brain.repetition_issue("我也想去玩！", prev3))
        self.assertIn("别再反复追问", focus.build("不要老是问同一个问题啦", "主人"))
        self.assertIn("别再反复追问", focus.build("都答应你明天看了，今天不看", "主人"))

    def test_master_tease_joke_not_mantra(self):
        import brain
        self.assertEqual(brain.infer_op("有了大白饭就不要主人啦"), "message")
        hint = focus.build("有了大白饭就不要主人啦", "主人")
        self.assertIn("逗你玩", hint)
        self.assertTrue(brain.master_tease_issue("不行，我只有一个。",
                                                 "有了大白饭就不要主人啦", "主人"))
        self.assertEqual(brain.master_tease_issue("才不要！大白饭要，主人也要～",
                                                  "有了大白饭就不要主人啦", "主人"), [])
        self.assertEqual(brain.master_tease_issue("主人只有一个。", "今天天气好吗", "主人"), [])

    def test_new_nickname_and_door_question_and_self_context(self):
        import brain, os, tempfile
        self.assertIn("亲昵", focus.build("小胖鲸", "主人"))
        hint = focus.build("在门口看到主人没", "主人")
        self.assertIn("照实", hint)
        now = time.time()
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "self.jsonl")
            with open(p, "w", encoding="utf-8") as f:
                f.write(json.dumps({"at": now - 600, "text": "主人，我偷偷藏了发光的贝壳。"},
                                   ensure_ascii=False) + "\n")
            old = brain.SELF_MSGS
            brain.SELF_MSGS = p
            try:
                line = brain.recent_self_line(now)
                self.assertIn("发光的贝壳", line)
                self.assertIn("别装不知道", line)
                self.assertEqual(brain.recent_self_line(now + 3 * 3600), "")
            finally:
                brain.SELF_MSGS = old


if __name__ == "__main__":
    unittest.main(verbosity=2)
