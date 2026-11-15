"""Mac をスリープさせない（基本設計書 8.3 節）。蓋を閉じたら止まるのは受け入れる。"""

import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def keep_awake() -> Iterator[None]:
    """この中にいる間、caffeinate を持ち続ける（-i：アイドルでのスリープを止める、-w：このプロセスが消えたら止む）。"""
    if sys.platform != "darwin":
        yield
        return
    proc = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
    try:
        yield
    finally:
        proc.terminate()
        proc.wait(timeout=5)
