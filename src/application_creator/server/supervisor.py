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

from application_creator.adapters import products
from application_creator.adapters.state import StateStore
from application_creator.core.liveness import STALE_S, alive

log = logging.getLogger("application_creator.server")

Spawn = Callable[[list[str], str], None]


def spawn_runner(home: Path) -> Spawn:
    def spawn(argv: list[str], cwd: str) -> None:
        with (home / "runner-stdout.log").open("ab") as out:
            subprocess.Popen(
                [sys.executable, "-m", "application_creator.runner", *argv],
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
        store: StateStore | None = None,
        stale_s: float = STALE_S,
        check_s: float = 10.0,
        spawn: Spawn | None = None,
        beat: Callable[[], float | None] | None = None,
        how: Callable[[], tuple[list[str], str] | None] | None = None,
    ) -> None:
        self.home = home
        self.store = store
        self.stale_s = stale_s
        self.check_s = check_s
        self.spawn = spawn or spawn_runner(home)
        self.beat = beat or self._store_beat
        self.how = how or self._runner_json
        self.stop = threading.Event()
        self._last_spawn: float | None = None

    @classmethod
    def for_fleet(cls, root: Path, stale_s: float = STALE_S, spawn: Spawn | None = None) -> "Supervisor":
        """常駐（M8）：決まった形で fleet を見張る。一度も動いていなくても起こす。"""
        argv = ["fleet", "--root", str(root), "--github", "--telemetry"]  # 観測と SLO（docs/slo.md）
        return cls(
            root,
            stale_s=stale_s,
            spawn=spawn,
            beat=lambda: products.fleet_heartbeat(root),
            how=lambda: (argv, str(root)),
        )

    def _store_beat(self) -> float | None:
        assert self.store is not None
        beat = self.store.heartbeat()
        return beat[0] if beat else None

    def _runner_json(self) -> tuple[list[str], str] | None:
        config = self.home / "runner.json"
        if not config.exists():
            return None
        data = json.loads(config.read_text(encoding="utf-8"))
        return list(data["argv"]), str(data["cwd"])

    def check_once(self, now: float) -> None:
        how = self.how()
        if how is None:
            return
        beat = self.beat()
        if alive(beat, now, self.stale_s):
            return
        if self._last_spawn is not None and now - self._last_spawn < self.stale_s:
            return  # 起こしたばかり。印が書かれるのを待つ
        log.warning("ランナーの生きている印が古い（%s）。起こし直す", beat)
        self.spawn(*how)
        self._last_spawn = now

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                self.check_once(time.time())
            except Exception:
                log.exception("ランナーを見張るところで失敗した。続ける")
            self.stop.wait(self.check_s)
