"""サーバーがランナーを見張り、落ちていたら起こし直す（#21、基本設計書 2 節）。

- 見るのは、ランナーが状態に書く生きている印。STALE_S より古ければ、落ちたとみなす
- 起こし方は、ランナーが home/runner.json に残したもの。無ければ（一度も動かしていなければ）起こさない
- ランナーは別のセッションで起こす。サーバーを止めても（launchd の再起動でも）ランナーは止まらない
- 2 つ起こしてしまっても、ランナーの側のロックで、後のものはすぐに終わる
"""

import json
import logging
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from baton.adapters.state import StateStore
from baton.core.liveness import STALE_S, alive

log = logging.getLogger("baton.server")

Spawn = Callable[[list[str], str], None]


def spawn_runner(home: Path) -> Spawn:
    def spawn(argv: list[str], cwd: str) -> None:
        with (home / "runner-stdout.log").open("ab") as out:
            subprocess.Popen(
                [sys.executable, "-m", "baton.runner", *argv],
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=out,
                start_new_session=True,
            )

    return spawn


class Supervisor:
    def __init__(
        self,
        home: Path,
        store: StateStore,
        stale_s: float = STALE_S,
        check_s: float = 10.0,
        spawn: Spawn | None = None,
    ) -> None:
        self.home = home
        self.store = store
        self.stale_s = stale_s
        self.check_s = check_s
        self.spawn = spawn or spawn_runner(home)
        self.stop = threading.Event()
        self._last_spawn: float | None = None

    def check_once(self, now: float) -> None:
        config = self.home / "runner.json"
        if not config.exists():
            return
        beat = self.store.heartbeat()
        if alive(beat[0] if beat else None, now, self.stale_s):
            return
        if self._last_spawn is not None and now - self._last_spawn < self.stale_s:
            return  # 起こしたばかり。印が書かれるのを待つ
        data = json.loads(config.read_text(encoding="utf-8"))
        log.warning("ランナーの生きている印が古い（%s）。起こし直す", beat)
        self.spawn(list(data["argv"]), str(data["cwd"]))
        self._last_spawn = now

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                self.check_once(time.time())
            except Exception:
                log.exception("ランナーを見張るところで失敗した。続ける")
            self.stop.wait(self.check_s)
