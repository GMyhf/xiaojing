# -*- coding: utf-8 -*-
"""跨平台单实例锁：Windows 用 msvcrt，Linux / macOS 用 fcntl。

锁跟着文件句柄走，进程退出（包括崩溃）由系统自动释放，不会留下死锁。
"""
import os

try:
    import msvcrt
except ImportError:
    msvcrt = None
    import fcntl


def acquire(path):
    """拿到锁返回文件句柄（调用方要一直留着它）；已有实例在跑时抛 OSError。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    f = open(path, "a+")
    try:
        if msvcrt:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise
    return f
