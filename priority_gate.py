# -*- coding: utf-8 -*-
"""单卡串行的优先级闸：同一时刻只放行一个，空出来时优先级数字最小、来得最早的先走。"""
import heapq
import threading
from contextlib import contextmanager


class PriorityGate:
    def __init__(self):
        self._cond = threading.Condition()
        self._wait = []      # 只放还在排队的；正在跑的不在堆里
        self._seq = 0
        self._busy = False

    @contextmanager
    def slot(self, prio):
        with self._cond:
            self._seq += 1
            # 各自记住自己的号：_seq 会被后来的人改掉，不能拿它认自己
            ticket = (int(prio), self._seq)
            heapq.heappush(self._wait, ticket)
            while self._busy or self._wait[0] != ticket:
                self._cond.wait()
            heapq.heappop(self._wait)
            self._busy = True
        try:
            yield
        finally:
            with self._cond:
                self._busy = False
                self._cond.notify_all()
