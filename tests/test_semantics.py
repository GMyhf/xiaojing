# -*- coding: utf-8 -*-
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import semantics as S  # noqa: E402


class SemanticsTest(unittest.TestCase):
    def p(self, text, speaker="主人"):
        return S.parse(text, speaker)

    def pick(self, props, pred, agent=None, patient=None, pol=None):
        out = []
        for p in props:
            if p["pred"] != pred:
                continue
            if agent is not None and p["agent"] != agent:
                continue
            if patient is not None and p["patient"] != patient:
                continue
            if pol is not None and p["pol"] != pol:
                continue
            out.append(p)
        return out

    def test_claim_and_leave_are_separate(self):
        props = self.p("鲸鲸不要我啦，我走了")
        self.assertTrue(self.pick(props, "want", "小鲸", "主人", -1))
        self.assertTrue(self.pick(props, "leave", "主人", None, 1))

    def test_double_negation_is_positive(self):
        props = self.p("主人不会不要你的")
        self.assertTrue(self.pick(props, "want", "主人", "小鲸", 1))

    def test_negation_stops_at_jiu(self):
        props = self.p("再不走我就走了")
        self.assertTrue(any(p["pred"] == "leave" and p["pol"] > 0
                            and p["modality"] == "conditional" for p in props))

    def test_give_recipient_and_passive(self):
        p = self.pick(self.p("给你大白饭"), "feed")[0]
        self.assertEqual((p["agent"], p["patient"], p["pol"]), ("主人", "小鲸", 1))
        p = self.pick(self.p("被你吃完"), "feed")[0]
        self.assertEqual((p["agent"], p["patient"], p["pol"]), ("小鲸", "小鲸", 1))

    def test_self_eating_is_not_feeding_whale(self):
        p = self.pick(self.p("我走之前要吃饭"), "feed")[0]
        self.assertEqual(p["patient"], "主人")

    def test_lookalike_words_are_not_actions(self):
        for text in ("走运", "抱歉", "拍照", "蹭饭", "吃亏", "喂，你好", "亲爱的"):
            got = [p for p in self.p(text) if p["pred"] in ("touch", "feed", "leave")]
            self.assertFalse(got, text)

    def test_aside_and_choice_are_not_actions(self):
        for p in self.p("除了吃白饭，你还想做什么呀"):
            self.assertTrue(p["aside"] or p["modality"] == "question")
        for p in self.p("先吃大白饭还是先抱一个啊"):
            self.assertEqual(p["modality"], "question")

    def test_cute_is_not_love(self):
        props = self.p("不笑小鲸，小鲸最可爱")
        self.assertFalse(self.pick(props, "want"))

    def test_concessive_is_not_rice_out(self):
        props = self.p("不给饭也这么高兴呀")
        got = self.pick(props, "feed", "主人", "小鲸", -1)
        self.assertTrue(got)
        self.assertTrue(got[0]["comment"])
        self.assertEqual(got[0]["modality"], "statement")

    def test_suggestion_is_not_feed(self):
        props = self.p("现在不吃吧")
        got = self.pick(props, "feed", "主人", "小鲸", -1)
        self.assertTrue(got)
        self.assertEqual(got[0]["modality"], "suggestion")

    def test_question_is_not_pet(self):
        props = self.p("要不要抱一个")
        self.assertFalse(self.pick(props, "want"))
        got = self.pick(props, "touch", "主人", "小鲸")
        self.assertTrue(got)
        self.assertEqual(got[0]["modality"], "question")

    def test_conditional_touch_is_conditional(self):
        props = self.p("再让我抱我就走了")
        self.assertTrue(all(p["modality"] == "conditional"
                            for p in props if p["pred"] in ("touch", "leave")))

    def test_two_touch_roles(self):
        props = self.p("我抱陌生人不抱小鲸")
        self.assertTrue(self.pick(props, "touch", "主人", "陌生人", 1))
        self.assertTrue(self.pick(props, "touch", "主人", "小鲸", -1))

    def test_perspective_flips_in_reply(self):
        props = self.p("主人抱我，我不要走", "小鲸")
        self.assertTrue(self.pick(props, "touch", "主人", "小鲸", 1))
        self.assertTrue(self.pick(props, "leave", "小鲸", None, -1))

    def test_inverted_reply_is_visible(self):
        props = self.p("主人不要我了，我走。", "小鲸")
        self.assertTrue(self.pick(props, "want", "主人", "小鲸", -1))
        self.assertTrue(self.pick(props, "leave", "小鲸", None, 1))

    def test_correct_reply_is_not_inverted(self):
        props = self.p("不是！鲸鲸要主人，主人不要走。", "小鲸")
        self.assertTrue(self.pick(props, "want", "小鲸", "主人", 1))
        self.assertTrue(self.pick(props, "leave", "主人", None, -1))

    def test_ellipsis_infers_who(self):
        props = self.p("不要我啦")
        self.assertTrue(self.pick(props, "want", "小鲸", "主人", -1))

    def test_correction_not_flattened(self):
        props = self.p("不是不给饭，是现在不给")
        got = self.pick(props, "feed", "主人", "小鲸", 1)
        self.assertTrue(got)
        self.assertTrue(got[0]["correction"])

    def test_eating_a_creature_is_not_feeding(self):
        for text in ("吃掉小鲸😊！", "我要吃掉你", "吃小鲸", "吃亏了"):
            self.assertFalse(self.pick(self.p(text), "feed"), text)

    def test_stranger_touch_direction_is_kept(self):
        props = self.p("你先摸我的吧", "陌生人")
        got = self.pick(props, "touch")
        self.assertTrue(got)
        self.assertEqual((got[0]["agent"], got[0]["patient"]), ("小鲸", "陌生人"))
        got2 = self.pick(self.p("我抱你", "陌生人"), "touch")
        self.assertTrue(got2)
        self.assertEqual((got2[0]["agent"], got2[0]["patient"]), ("陌生人", "小鲸"))


if __name__ == "__main__":
    unittest.main()
