# -*- coding: utf-8 -*-
"""跨模块的回归用例：跨平台单实例锁、模型排队、去重截断、身份底线、写事实、同源检查。"""
import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import memory
memory._PROBE_OFF = True


class SingleInstanceTest(unittest.TestCase):
    def test_second_process_is_refused_and_lock_is_released_on_exit(self):
        import single_instance
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import single_instance\n"
                "try:\n    f = single_instance.acquire(sys.argv[2]); print('got')\n"
                "except OSError:\n    print('busy')")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "session", "x.lock")

            def other():
                return subprocess.run([sys.executable, "-c", code, ROOT, path],
                                      capture_output=True, text=True).stdout.strip()
            lock = single_instance.acquire(path)
            self.assertEqual(other(), "busy")
            lock.close()
            self.assertEqual(other(), "got")


class PriorityGateTest(unittest.TestCase):
    def _run(self, jobs):
        """第一个先占住闸，其余排好队后再放行；返回 (完成顺序, 最大并发)。"""
        from priority_gate import PriorityGate
        gate, go = PriorityGate(), threading.Event()
        guard, done, running, peak = threading.Lock(), [], [0], [0]

        def work(name, prio):
            with gate.slot(prio):
                with guard:
                    running[0] += 1
                    peak[0] = max(peak[0], running[0])
                go.wait(5)
                with guard:
                    running[0] -= 1
                    done.append(name)
        ts = []
        for name, prio in jobs:
            t = threading.Thread(target=work, args=(name, prio), daemon=True)
            t.start()
            ts.append(t)
            time.sleep(0.05)
        go.set()
        for t in ts:
            t.join(3)
        return done, peak[0]

    def test_waiters_all_finish_in_priority_order(self):
        done, peak = self._run([("diary", 3), ("think", 2), ("react", 1), ("chat", 0), ("react2", 1)])
        self.assertEqual(done, ["diary", "chat", "react", "react2", "think"])
        self.assertEqual(peak, 1)

    def test_lower_priority_behind_waiter_does_not_deadlock(self):
        done, peak = self._run([("chat", 0), ("react", 1), ("diary", 3)])
        self.assertEqual(done, ["chat", "react", "diary"])
        self.assertEqual(peak, 1)


class SeenTruncationTest(unittest.TestCase):
    """去重名单满 3000 条后，刚记过的事件不能因为编号排在前面就被丢掉、反复生效。"""

    def setUp(self):
        self.now = time.time()
        self.old = ["tick-%05d" % i for i in range(3000)]
        self.events = [{"op": "feed", "at": self.now, "event_id": "act-1"}]

    def _read(self, kind, day=None, limit=None):
        return self.events if day == time.strftime("%Y-%m-%d", time.localtime(self.now)) else []

    def test_mood_event_counts_once(self):
        import mood
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(mood, "STATE", os.path.join(d, "mood.json")), \
                mock.patch.object(mood.L, "read", side_effect=self._read):
            mood._write(mood.BASE, self.now, self.old)
            first = mood.tick(self.now)
            self.assertEqual(first, mood.BASE + mood.EFFECTS["feed"])
            for _ in range(5):
                self.assertEqual(mood.tick(self.now), first)

    def test_desire_event_counts_once(self):
        import desire
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(desire, "STATE", os.path.join(d, "desire.json")), \
                mock.patch.object(desire.L, "read", side_effect=self._read):
            conf = json.load(open(desire.CONF, encoding="utf-8"))["desires"]
            did = next(str(x["id"]) for x in conf if "feed" in x["satisfied_by"])
            desire._write(desire.STATE, {"updated": self.now, "seen": self.old,
                                         "levels": {str(x["id"]): 4.0 for x in conf}})
            first = desire.tick(self.now)[1][did]
            self.assertEqual(first, 4.0 - desire.SATISFY_DROP)
            for _ in range(3):
                self.assertEqual(desire.tick(self.now)[1][did], first)


class IdentityFloorTest(unittest.TestCase):
    def test_identity_issue(self):
        import brain
        for bad in ("我是一个助手。", "我叫小明。", "我今年5岁啦。", "你闭嘴！"):
            self.assertTrue(brain.identity_issue(bad), bad)
        for ok in ("我叫小鲸呀～", "我叫鲸鲸！", "我叫主人好几次了。", "我叫你呀。", "我两岁啦～"):
            self.assertFalse(brain.identity_issue(ok), ok)

    def test_strip_keeps_the_good_sentence(self):
        import brain
        self.assertEqual(brain.strip_identity("鲸鲸在玩水～我是助手。"), "鲸鲸在玩水～")

    def test_stubborn_model_never_leaks_through_do_turn(self):
        """模型怎么重说都自称助手：在一份干净副本里真跑一轮，最后落保底句。"""
        code = ("import sys; sys.path.insert(0, sys.argv[1])\n"
                "import brain, memory\nmemory._vec_async = lambda *a, **k: None\n"
                "brain.call_model = lambda *a, **k: '我是一个AI助手，我叫小明。'\n"
                "r = brain.do_turn('你好呀')\n"
                "sys.stdout.buffer.write(r['text'].encode('utf-8'))")
        import shutil
        with tempfile.TemporaryDirectory() as d:
            for name in os.listdir(ROOT):
                if name.endswith(".py") or name == "config.json":
                    shutil.copy(os.path.join(ROOT, name), d)
            for name in ("persona", "vendor"):
                shutil.copytree(os.path.join(ROOT, name), os.path.join(d, name))
            p = subprocess.run([sys.executable, "-c", code, d], capture_output=True, cwd=d,
                               env=dict(os.environ, LEDGER_ROOT=os.path.join(d, "ledger")))
            text = p.stdout.decode("utf-8")
            self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        self.assertTrue(text)
        self.assertNotRegex(text, "助手|小明")


class AddFactGuardTest(unittest.TestCase):
    def setUp(self):
        import home_world as HW
        self.HW = HW
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        for obj, name, val in ((HW, "STATE", os.path.join(d, "state.json")),
                               (HW, "DAY_DIR", os.path.join(d, "day")),
                               (HW.L, "ROOT", d),
                               (HW.L, "LOCK", os.path.join(d, ".lock"))):
            p = mock.patch.object(obj, name, val)
            p.start()
            self.addCleanup(p.stop)

    def test_unknown_place_is_rejected_and_home_is_kept(self):
        HW, now = self.HW, time.time()
        st = HW.default_state(now)
        st["shelf"] = ["海星"]
        HW.write_json(HW.STATE, st)
        with self.assertRaises(ValueError):
            HW.add_fact("主人带你去厨房", place="厨房", now=now)
        self.assertEqual(HW.load_state(now)["shelf"], ["海星"])

    def test_bad_ttl_falls_back_to_default(self):
        HW, now = self.HW, time.time()
        for bad in (-5, 0, float("inf"), float("nan"), "x"):
            self.assertEqual(HW.add_fact("主人给你梳了尾巴", ttl_min=bad, now=now)["fact_ttl"],
                             HW.MANUAL_FACT_TTL)
        self.assertEqual(HW.add_fact("主人给你梳了尾巴", ttl_min=10, now=now)["fact_ttl"], 600)


class SameOriginTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import chat_server
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), chat_server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def _req(self, method, path, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(method, path, body=b"{}" if method == "POST" else None,
                  headers={k.replace("_", "-"): v for k, v in headers.items()})
        code = c.getresponse().status
        c.close()
        return code

    def test_cross_site_writes_are_refused(self):
        for path in ("/api/chat", "/api/photo", "/api/wake", "/api/home/act", "/api/home/fact"):
            self.assertEqual(self._req("POST", path, Origin="https://evil.example"), 403, path)
            self.assertEqual(self._req("POST", path, Sec_Fetch_Site="cross-site"), 403, path)

    def test_rebound_host_is_refused(self):
        self.assertEqual(self._req("GET", "/", Host="evil.example"), 403)
        self.assertEqual(self._req("POST", "/api/chat", Host="evil.example",
                                   Origin="http://evil.example"), 403)

    def test_own_page_still_works(self):
        host = "localhost:%d" % self.port
        self.assertEqual(self._req("GET", "/", Host=host), 200)
        # 空消息 400 = 已经过了同源检查，走到了聊天逻辑
        self.assertEqual(self._req("POST", "/api/chat", Host=host, Origin="http://" + host,
                                   Sec_Fetch_Site="same-origin"), 400)


if __name__ == "__main__":
    unittest.main()
