"""常駐するランナー（#21、基本設計書 2 節）。

- home/inbox/*.json に置かれた計画を拾って状態に入れる。入れたら inbox/done/ に、読めなければ inbox/bad/ に理由と移す
- 生きている印（時刻とプロセスの番号）を、別のスレッドで決まった間隔で状態に書く。サーバーはこれを見て起こし直す
- home ごとに 1 つだけ動く（ファイルのロック）。2 つ目はすぐに終わる
"""

import fcntl
import logging
import os
import threading
import time
from pathlib import Path
from types import TracebackType
from typing import IO

from pydantic import ValidationError

from application_creator.adapters.state import StateStore
from application_creator.core.liveness import HEARTBEAT_S
from application_creator.core.plan import Plan

log = logging.getLogger("application_creator.runner")


def take_inbox(home: Path, store: StateStore) -> list[str]:
    """inbox の計画を状態に入れる。入れた計画の ID を返す（もう入っていたものも、拾ったものとして移す）。"""
    inbox = home / "inbox"
    if not inbox.is_dir():
        return []
    taken = []
    for path in sorted(inbox.glob("*.json")):
        try:
            plan = Plan.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValidationError, ValueError, OSError) as exc:
            bad = inbox / "bad"
            bad.mkdir(exist_ok=True)
            path.replace(bad / path.name)
            (bad / f"{path.name}.error.txt").write_text(str(exc), encoding="utf-8")
            log.error("inbox の %s は計画として読めない。inbox/bad/ に移した", path.name)
            continue
        if store.load_plan(plan):
            taken.append(plan.plan_id)
            log.info("inbox から計画 %s を拾った", plan.plan_id)
        done = inbox / "done"
        done.mkdir(exist_ok=True)
        path.replace(done / path.name)
    return taken


class Heartbeat:
    """生きている印を、別のスレッドで書き続ける。with の間だけ。"""

    def __init__(self, store: StateStore, interval_s: float = HEARTBEAT_S) -> None:
        self.store = store
        self.interval_s = interval_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._beat, name="heartbeat", daemon=True)

    def _beat(self) -> None:
        while not self._stop.is_set():
            self.store.set_heartbeat(time.time(), os.getpid())
            self._stop.wait(self.interval_s)

    def __enter__(self) -> "Heartbeat":
        self._thread.start()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self._stop.set()
        self._thread.join(timeout=self.interval_s + 1)


def acquire_lock(home: Path) -> IO[str] | None:
    """home のロックを取る。取れたら開いたファイル（閉じると放す。プロセスが落ちても OS が放す）、取れなければ None。"""
    home.mkdir(parents=True, exist_ok=True)
    handle = (home / "runner.lock").open("w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    handle.write(str(os.getpid()))
    handle.flush()
    return handle
