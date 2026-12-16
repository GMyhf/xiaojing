# -*- coding: utf-8 -*-
"""她的决定层：只测解析、清洗和兜底；不连模型，不写线上文件。"""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import intent as IT

IT._LAT_OFF = True


class ParseTest(unittest.TestCase):
    def test_valid(self):
        got = IT._parse('好的：{"do":"refuse","line":"你摇摇头，把头别过去"}',
                        ("accept", "refuse", "ignore"))
        self.assertEqual(got["do"], "refuse")
        self.assertEqual(got["line"], "（摇摇头，把头别过去）")

    def test_bad_do(self):
        self.assertIsNone(IT._parse('{"do":"fly"}', ("accept", "refuse")))

    def test_lenient_json(self):
        self.assertEqual(
            IT._parse('{"do ":"ignore","line ":"（继续盯窗外）"}', ("look", "ignore")),
            {"do": "ignore", "line": "（继续盯窗外）"})
        self.assertEqual(
            IT._parse('{"do："look","line ":"窗外的云啊"}', ("look", "ignore")),
            {"do": "look", "line": "“窗外的云啊”"})

    def test_no_json(self):
        self.assertIsNone(IT._parse("我觉得不想吃", ("refuse",)))
        self.assertIsNone(IT._parse("", ("refuse",)))

    def test_sanitize_line(self):
        self.assertEqual(IT.sanitize_line("“你缩进篮子”"), "（缩进篮子）")
        self.assertEqual(IT.sanitize_line("（摇摇头）不要"), "（摇摇头）不要")
        self.assertEqual(IT.sanitize_line("(摇摇头)"), "（摇摇头）")
        self.assertEqual(IT.sanitize_line("（摇头）你不要走"), "（摇头）你不要走")
        self.assertEqual(IT.sanitize_line("我游过去"), "“我游过去”")
        self.assertEqual(IT.sanitize_line("“嗯？主人？”"), "“嗯？主人？”")
        self.assertEqual(IT.sanitize_line("（尾巴甩甩）唔،别碰我"), "（尾巴甩甩）唔，别碰我")
        self.assertEqual(IT.sanitize_line("（甩甩）唔,别碰我"), "（甩甩）唔，别碰我")
        self.assertEqual(IT.sanitize_line("你看着他"), "")
        self.assertEqual(IT.sanitize_line("你游到 glass 前"), "")
        self.assertEqual(IT.sanitize_line("你" + "啊" * 60), "")
        self.assertEqual(IT.sanitize_line(""), "")


class TradTest(unittest.TestCase):
    def test_traditional_characters_convert(self):
        self.assertEqual(IT.sanitize_line("（搖搖尾巴）小黃鴨"), "（摇摇尾巴）小黄鸭")
        self.assertEqual(IT.brain.polish("摇搖尾巴，小黃鴨"), "摇摇尾巴，小黄鸭")

    def test_foreign_script_and_leading_tilde_cleaned(self):
        self.assertEqual(IT.brain.polish("（抱着）～主人晚안"), "主人晚安")
        self.assertEqual(IT.brain.polish("呜……主人晚안～鲸睡了呢"), "呜……主人晚安～鲸睡了呢")
        self.assertEqual(IT.brain.polish("おやすみ晚安"), "晚安")
        self.assertEqual(IT.brain.polish("游到门囗，听见主人都在。"), "游到门口，听见主人都在。")
        self.assertEqual(IT.sanitize_line("（歪头）안녕"), "")
        self.assertEqual(IT.sanitize_line("（抱着）～主人晚안"), "（抱着）～主人晚安")


class DecideTest(unittest.TestCase):
    def test_interaction_uses_chat_persona(self):
        captured = {}

        def fake(messages, **kw):
            captured["system"] = messages[0]["content"]
            return '{"do":"refuse","line":"你摇摇头"}'

        with mock.patch.object(IT, "_state_block", return_value="x"), \
             mock.patch.object(IT.brain, "call_model", side_effect=fake):
            IT.react("feed", "", {"belly": 50}, {}, time.time())
        sys_text = captured.get("system") or ""
        self.assertIn("你叫主人“主人”", sys_text)
        self.assertIn("家里互动这一路", sys_text)
        self.assertIn("主人是你最亲的人", sys_text)

    def test_react_uses_model_choice(self):
        ctx = {"belly": 95, "sleepy": 20}
        st = {"place": "水里", "doing": "吹泡泡", "lamp": True}
        with mock.patch.object(IT, "_state_block", return_value="x"), \
             mock.patch.object(IT.brain, "call_model",
                               return_value='{"do":"refuse","line":"你摇摇头，转开了"}'):
            got = IT.react("feed", "", ctx, st, 0)
        self.assertEqual(got, {"do": "refuse", "line": "（摇摇头，转开了）"})

    def test_react_garbage_returns_none(self):
        ctx = {"belly": 50}
        with mock.patch.object(IT, "_state_block", return_value="x"), \
             mock.patch.object(IT.brain, "call_model", return_value="嗯……"):
            self.assertIsNone(IT.react("feed", "", ctx, {}, 0))

    def test_react_asleep_skips_model(self):
        with mock.patch.object(IT.brain, "call_model") as m:
            self.assertIsNone(IT.react("feed", "", {"asleep": True}, {}, 0))
        m.assert_not_called()

    def test_react_unknown_action(self):
        with mock.patch.object(IT.brain, "call_model") as m:
            self.assertIsNone(IT.react("dance", "", {}, {}, 0))
        m.assert_not_called()

    def test_consider_accepts_activity_key(self):
        with mock.patch.object(IT, "_state_block", return_value="x"), \
             mock.patch.object(IT, "_recent_her", return_value=[]), \
             mock.patch.object(IT.brain, "call_model",
                               return_value='{"do":"ball","line":""}'):
            got = IT.consider({}, {}, 0)
        self.assertEqual(got["do"], "ball")

    def test_consider_can_start_show_or_invite(self):
        for do in ("show", "invite"):
            with mock.patch.object(IT, "_state_block", return_value="x"), \
                 mock.patch.object(IT, "_recent_her", return_value=[]), \
                 mock.patch.object(IT.brain, "call_model",
                                   return_value='{"do":"%s","line":"（拍拍水）"}' % do):
                got = IT.consider({}, {}, 0)
            self.assertEqual(got["do"], do)
            self.assertTrue(got["line"])

    def test_consider_asleep_returns_none(self):
        self.assertIsNone(IT.consider({"asleep": True}, {}, 0))

    def test_consider_prompt_lists_recent_says_to_avoid(self):
        captured = {}

        def fake(messages, **kw):
            captured["user"] = messages[-1]["content"]
            return '{"do":"stay","line":"","say":""}'

        with mock.patch.object(IT, "_state_block", return_value="x"), \
             mock.patch.object(IT, "_recent_her", return_value=[]), \
             mock.patch.object(IT, "_recent_says", return_value=["想主人"]), \
             mock.patch.object(IT.brain, "call_model", side_effect=fake):
            IT.consider({}, {}, 0)
        self.assertIn("你最近自己说过的话", captured.get("user") or "")
        self.assertIn("想主人", captured.get("user") or "")

    def test_recent_chat_reads_played_turns(self):
        now = time.time()
        recs = [
            {"at": now - 60, "user": "我摸你不要躲开哟",
             "assistant": "呜～主人摸就好！", "who": "主人"},
            {"at": now - 7200, "user": "很久以前的话", "assistant": "", "who": "主人"},
        ]
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False,
                                         encoding="utf-8", newline="\n") as f:
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
            path = f.name
        try:
            with mock.patch.object(IT, "TURNS", path):
                got = IT._recent_chat(now)
        finally:
            os.unlink(path)
        self.assertEqual(len(got), 1)
        self.assertIn("我摸你不要躲开哟", got[0])
        self.assertIn("呜～主人摸就好！", got[0])

    def test_state_block_includes_recent_chat(self):
        now = time.time()
        with mock.patch.object(IT, "_recent_human", return_value=[]), \
             mock.patch.object(IT, "_recent_chat",
                               return_value=["1 分钟前主人说「我摸你不要躲开哟」"]), \
             mock.patch.object(IT, "_wants_text", return_value="（没什么）"):
            text = IT._state_block({"belly": 60}, {"place": "水里", "doing": "待着"}, now)
        self.assertIn("我摸你不要躲开哟", text)

    def test_react_prompt_points_at_chat(self):
        captured = []

        def fake_call(messages, **kw):
            captured.append(messages[-1]["content"])
            return '{"do":"nuzzle","line":""}'

        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT, "_last_chat",
                               return_value=(2, "我摸你不要躲开哟", "呜～主人摸就好！")), \
             mock.patch.object(IT.brain, "call_model", side_effect=fake_call):
            got = IT.react("pet", "", {"belly": 60}, {}, time.time())
        self.assertEqual(got["do"], "nuzzle")
        self.assertIn("刚才你们在聊天里", captured[0])
        self.assertIn("我摸你不要躲开哟", captured[0])
        self.assertIn("接着刚才聊天里的话", captured[0])

    def test_react_without_recent_chat_has_no_chat_block(self):
        captured = []

        def fake_call(messages, **kw):
            captured.append(messages[-1]["content"])
            return '{"do":"dodge","line":""}'

        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT, "_last_chat", return_value=None), \
             mock.patch.object(IT.brain, "call_model", side_effect=fake_call):
            IT.react("pet", "", {"belly": 60}, {}, time.time())
        self.assertNotIn("刚才你们在聊天里", captured[0])

    def test_low_want_is_not_phrased_as_refusal(self):
        self.assertEqual(IT._want_word(0.014), "这会儿没特别想")
        self.assertEqual(IT._want_word(2.0), "有点想")

    def test_all_actions_have_text_and_choices(self):
        for action, text in IT.ACTION_TEXT.items():
            self.assertTrue(text)
            self.assertIn(action, IT.CHOICES)
            self.assertGreaterEqual(len(IT.CHOICES[action]), 2)

    def test_peekaboo_found_text_reaches_prompt(self):
        captured = []

        def fake_call(messages, **kw):
            captured.append(messages[-1]["content"])
            return '{"do":"peek","line":""}'

        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT, "_last_chat", return_value=None), \
             mock.patch.object(IT.brain, "call_model", side_effect=fake_call):
            got = IT.react("peekaboo", "主人找到你啦", {"belly": 60}, {}, time.time())
        self.assertEqual(got["do"], "peek")
        self.assertIn("主人找到你啦", captured[0])

    def test_state_block_mentions_recent_play(self):
        now = time.time()
        with mock.patch.object(IT, "_recent_human", return_value=[]), \
             mock.patch.object(IT, "_recent_chat", return_value=[]), \
             mock.patch.object(IT, "_wants_text", return_value="（没什么）"):
            text = IT._state_block(
                {"belly": 60},
                {"place": "篮子", "doing": "藏猫猫",
                 "last_play": {"kind": "peekaboo", "at": now - 60}}, now)
            stale = IT._state_block(
                {"belly": 60},
                {"place": "水里", "doing": "待着",
                 "last_play": {"kind": "bubble", "at": now - 7200}}, now)
        self.assertIn("躲猫猫", text)
        self.assertNotIn("吹泡泡", stale)


class WakeSayTest(unittest.TestCase):
    def test_wake_parses_do_line_say(self):
        with mock.patch.object(IT, "_state_block", return_value="x"), \
             mock.patch.object(IT.brain, "call_model",
                               return_value='{"do":"ball","line":"（顶顶球）","say":"主人早上好"}'):
            got = IT.wake({}, {}, time.time())
        self.assertEqual(got["do"], "ball")
        self.assertEqual(got["line"], "（顶顶球）")
        self.assertEqual(got["say"], "主人早上好")

    def test_wake_allows_back_to_sleep(self):
        with mock.patch.object(IT, "_state_block", return_value="x"), \
             mock.patch.object(IT.brain, "call_model",
                               return_value='{"do":"sleep","line":"（打了个哈欠）","say":""}'):
            got = IT.wake({}, {}, time.time())
        self.assertEqual(got["do"], "sleep")

    def test_wake_garbage_returns_none(self):
        with mock.patch.object(IT, "_state_block", return_value="x"), \
             mock.patch.object(IT.brain, "call_model", return_value="唔……"):
            self.assertIsNone(IT.wake({}, {}, time.time()))

    def test_wake_asleep_skips_model(self):
        with mock.patch.object(IT.brain, "call_model") as m:
            self.assertIsNone(IT.wake({"asleep": True}, {}, time.time()))
        m.assert_not_called()

    def test_say_is_cleaned_not_quoted(self):
        with mock.patch.object(IT, "_state_block", return_value="x"), \
             mock.patch.object(IT.brain, "call_model",
                               return_value='{"do":"swim","line":"","say":"  主人\\n早安呀。  "}'):
            got = IT.wake({}, {}, time.time())
        self.assertEqual(got["say"], "主人 早安呀")

    def test_wake_prompt_says_speaking_is_optional(self):
        captured = []

        def fake_call(messages, **kw):
            captured.append(messages[-1]["content"])
            return '{"do":"stay","line":"","say":""}'

        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT.brain, "call_model", side_effect=fake_call):
            IT.wake({}, {}, time.time())
        self.assertIn("不是每次醒来都要说话", captured[0])
        self.assertIn("再睡个回笼觉", captured[0])

    def test_consider_carries_say(self):
        with mock.patch.object(IT, "_state_block", return_value="x"), \
             mock.patch.object(IT, "_recent_her", return_value=[]), \
             mock.patch.object(IT.brain, "call_model",
                               return_value='{"do":"peek","line":"（探头）","say":"主人来找我玩呀"}'):
            got = IT.consider({}, {}, time.time())
        self.assertEqual(got["do"], "peek")
        self.assertEqual(got["say"], "主人来找我玩呀")



    def test_start_parses_and_cleans_options(self):
        raw = ("peek|（探出半个脑袋）主人来找我呀|假装找不到，喊我名字|"
               "你躲好了吗|敲敲篮子|去翻翻水草|玩")
        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT, "_last_chat", return_value=None), \
             mock.patch.object(IT.brain, "call_model", return_value=raw):
            got = IT.play_start("peekaboo", {"belly": 60}, {}, time.time())
        self.assertEqual(got["do"], "peek")
        self.assertIn("主人来找我呀", got["line"])
        self.assertEqual(got["options"],
                         ["假装找不到，喊我名字", "敲敲篮子", "去翻翻水草"])
        self.assertFalse(got["end"])

    def test_misspelled_do_is_matched(self):
        raw = "giggie|（打滚笑）主人快看|敲敲篮子|等一等|玩"
        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT, "_last_chat", return_value=None), \
             mock.patch.object(IT.brain, "call_model", return_value=raw):
            got = IT.play_start("peekaboo", {}, {}, time.time())
        self.assertEqual(got["do"], "giggle")

    def test_json_reply_still_works(self):
        raw = ('{"do":"peek","line":"（探出半个脑袋）主人来找我呀",'
               '"next":"假装找不到，喊我名字|敲敲篮子","end":"no"}')
        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT, "_last_chat", return_value=None), \
             mock.patch.object(IT.brain, "call_model", return_value=raw):
            got = IT.play_start("peekaboo", {}, {}, time.time())
        self.assertEqual(got["options"], ["假装找不到，喊我名字", "敲敲篮子"])
        self.assertFalse(got["end"])

    def test_end_may_have_no_options(self):
        raw = "run|（打了个哈欠）不玩啦|||停"
        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT, "_last_chat", return_value=None), \
             mock.patch.object(IT.brain, "call_model", return_value=raw):
            got = IT.play_start("peekaboo", {}, {}, time.time())
        self.assertTrue(got["end"])
        self.assertEqual(got["options"], [])

    def test_continuing_without_options_is_garbage(self):
        raw = "peek|嗯|||玩"
        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT, "_last_chat", return_value=None), \
             mock.patch.object(IT.brain, "call_model", return_value=raw) as m:
            self.assertIsNone(IT.play_start("bubble", {}, {}, time.time()))
        self.assertEqual(m.call_count, 2)

    def test_bad_do_is_rejected(self):
        raw = "fly|（飞走）|再来|再来一次|玩"
        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT, "_last_chat", return_value=None), \
             mock.patch.object(IT.brain, "call_model", return_value=raw):
            self.assertIsNone(IT.play_start("bubble", {}, {}, time.time()))

    def test_asleep_skips_model(self):
        with mock.patch.object(IT.brain, "call_model") as m:
            self.assertIsNone(IT.play_start("bubble", {"asleep": True}, {}, time.time()))
            self.assertIsNone(IT.play_step("bubble", [], "x", {"asleep": True}, {}, time.time()))
        m.assert_not_called()

    def test_step_prompt_carries_master_moves(self):
        captured = []

        def fake_call(messages, **kw):
            captured.append(messages[-1]["content"])
            return "peek|（探头）主人来呀|敲敲篮子|喊我名字|玩"

        log = [{"who": "her", "text": "（钻进篮子）主人来找我呀"},
               {"who": "master", "text": "假装找不到，喊我名字"}]
        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT.brain, "call_model", side_effect=fake_call):
            got = IT.play_step("peekaboo", log, "敲敲篮子", {}, {}, time.time())
        self.assertEqual(got["do"], "peek")
        self.assertIn("假装找不到，喊我名字", captured[0])
        self.assertIn("敲敲篮子", captured[0])
        self.assertIn("玩躲猫猫", captured[0])
        # 她自己的上一句不再喂回去，免得小模型照抄“（静静…）”句式
        self.assertNotIn("主人来找我呀", captured[0])

    def test_step_accepts_reordered_fields(self):
        raw = "（缩了一下身子）不睡呢主人~|watch|轻轻摸摸头|坐旁边|玩"
        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT.brain, "call_model", return_value=raw):
            got = IT.play_step("bubble", [], "轻轻说 小鲸睡了吧", {}, {}, time.time())
        self.assertEqual(got["do"], "watch")
        self.assertIn("不睡呢主人", got["line"])

    def test_state_block_includes_her_own_reply(self):
        now = time.time()
        with mock.patch.object(IT, "_recent_human", return_value=[]), \
             mock.patch.object(IT, "_recent_chat", return_value=[]), \
             mock.patch.object(IT, "_wants_text", return_value="（没什么）"), \
             mock.patch.object(IT.HW, "play_exchanges",
                               return_value=[{"mins": 1,
                                              "master": "主人：再吹一个",
                                              "her": "（安静盯着水）泡泡还在发光呢~"}]):
            text = IT._state_block(
                {"belly": 60}, {"place": "水里", "doing": "吹泡泡"}, now)
        self.assertIn("再吹一个", text)
        self.assertIn("泡泡还在发光呢", text)

    def test_step_prompt_carries_recent_chat(self):
        captured = []

        def fake_call(messages, **kw):
            captured.append(messages[-1]["content"])
            return "peek|（眨眨眼）主人刚说的我听见啦|敲敲篮子|喊我名字|玩"

        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT, "_last_chat",
                               return_value=(1, "我在缸边，别装没看见", "看到啦")), \
             mock.patch.object(IT.brain, "call_model", side_effect=fake_call):
            got = IT.play_step("peekaboo", [], "敲敲篮子", {"belly": 60}, {},
                               time.time())
        self.assertEqual(got["do"], "peek")
        self.assertIn("刚才你们在聊天里", captured[0])
        self.assertIn("别装没看见", captured[0])

    def test_json_reply_without_line_is_rejected(self):
        raw = '{"do":"peek","line":"","next":"敲敲篮子|喊我名字","end":"no"}'
        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT, "_last_chat", return_value=None), \
             mock.patch.object(IT.brain, "call_model", return_value=raw) as m:
            self.assertIsNone(IT.play_step("peekaboo", [], "敲敲篮子", {}, {},
                                           time.time()))
        self.assertEqual(m.call_count, 2)

    def test_step_rejects_same_line_twice(self):
        calls = []

        def fake_call(messages, **kw):
            calls.append(1)
            return "watch|（静静盯着）泡泡还在发光~|再吹一个|靠近|玩"

        log = [{"who": "her", "text": "（安静望着水）泡…泡还在发光~"},
               {"who": "master", "text": "再吹一个"}]
        with mock.patch.object(IT, "_state_block", return_value="S"), \
             mock.patch.object(IT.brain, "call_model", side_effect=fake_call):
            got = IT.play_step("bubble", log, "再吹一个", {}, {}, time.time())
        self.assertIsNone(got)
        self.assertEqual(len(calls), 2)

    def test_unknown_kind_returns_none(self):
        with mock.patch.object(IT.brain, "call_model") as m:
            self.assertIsNone(IT.play_start("dance", {}, {}, time.time()))
        m.assert_not_called()


class ReactRobustTest(unittest.TestCase):
    def test_react_timeout_does_not_retry_and_uses_pet_priority(self):
        calls = []

        def boom(*a, **kw):
            calls.append(kw)
            raise TimeoutError("slow")

        with mock.patch.object(IT, "_state_block", return_value="x"), \
             mock.patch.object(IT.brain, "call_model", side_effect=boom):
            got = IT.react("pet", "", {"belly": 60}, {"place": "水里"}, time.time())
        self.assertIsNone(got)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].get("timeout"), 8)
        self.assertEqual(calls[0].get("priority"), 1)

    def test_parse_repairs_dot_and_chinese_key_and_empty_do(self):
        got = IT._parse('{"do"."come","线":"（蹭蹭玻璃）主人！"}', ("come", "peek"))
        self.assertEqual(got, {"do": "come", "line": "（蹭蹭玻璃）主人！"})
        got2 = IT._parse('{"do":"","line":"主人！"}', ("look", "ignore"),
                         fallback_do="look")
        self.assertEqual(got2["do"], "look")
        self.assertIsNone(IT._parse('{"do":"","line":"主人！"}', ("look", "ignore")))

    def test_react_full_retries_and_does_not_ask_for_food(self):
        calls = []

        def fake(messages, **kw):
            calls.append(messages[-1]["content"])
            if len(calls) == 1:
                return '{"do":"nuzzle","line":"（蹭蹭）再给大白饭～"}'
            return '{"do":"nuzzle","line":"（蹭蹭）吃饱啦～"}'

        with mock.patch.object(IT, "_state_block", return_value="x"), \
             mock.patch.object(IT.brain, "call_model", side_effect=fake):
            got = IT.react("pet", "", {"belly": 90}, {"place": "水里"}, time.time())
        self.assertEqual(got["line"], "（蹭蹭）吃饱啦～")
        self.assertEqual(len(calls), 2)
        self.assertIn("肚子很饱", calls[1])

    def test_clean_say_removes_english_slips(self):
        self.assertEqual(IT._clean_say("主人！要大white饭～"), "主人！要大白饭～")


if __name__ == "__main__":
    unittest.main()
