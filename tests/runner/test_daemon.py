"""常駐するランナー（#21）：home の inbox に置かれた計画を拾って動かす。生きている印を書く。2 つ同時に動かない。"""

import json
import os
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.runner.__main__ import _parser
from application_creator.runner.daemon import Heartbeat, acquire_lock, take_inbox
from application_creator.runner.loop import Runner
from tests.helpers import InlineExecutor, make_repo


def plan(plan_id: str) -> Plan:
    write = FakeAction(kind="write", path=f"src/{plan_id}.py", content="x")
    role = RoleSpec(name="実装役", writable=["src/*"])
    return Plan(
        plan_id=plan_id,
        tasks=[TaskSpec(task_id=f"{plan_id}-T1", nodes=[NodeSpec(name="impl", role=role, fake_script=[write])])],
    )


def wait_for(cond: object, timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cond():  # type: ignore[operator]
            return
        time.sleep(0.05)
    raise AssertionError("時間内に起きなかった")


@pytest.fixture
def daemon(tmp_path: Path) -> Iterator[Runner]:
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    runner = Runner(store=store, repo=make_repo(tmp_path / "repo"), home=home, executor=InlineExecutor(), idle_s=0.05)
    thread = threading.Thread(target=runner.run, kwargs={"forever": True}, daemon=True)
    thread.start()
    yield runner
    runner.stop.set()
    thread.join(timeout=10)
    assert not thread.is_alive()


def test_a_plan_put_in_the_inbox_is_run(daemon: Runner) -> None:
    inbox = daemon.home / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / "F001.json").write_text(plan("F001").model_dump_json(), encoding="utf-8")
    # ランナーのスレッドと同じつなぎを別のスレッドから読むと、行が壊れて見えることがある。読む側は自分のつなぎを使う
    watcher = StateStore(daemon.home / "state.db")
    wait_for(lambda: [t.status for t in watcher.tasks()] == ["done"])
    assert (inbox / "done" / "F001.json").exists()
    # 終わっても止まらず、次の計画を待つ
    (inbox / "F002.json").write_text(plan("F002").model_dump_json(), encoding="utf-8")
    wait_for(lambda: [t.status for t in watcher.tasks()] == ["done", "done"])


def test_a_broken_plan_is_set_aside_with_the_reason(tmp_path: Path) -> None:
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    (home / "inbox").mkdir()
    (home / "inbox" / "bad.json").write_text(json.dumps({"plan_id": "X"}), encoding="utf-8")
    (home / "inbox" / "F001.json").write_text(plan("F001").model_dump_json(), encoding="utf-8")
    assert take_inbox(home, store) == ["F001"]
    assert (home / "inbox" / "bad" / "bad.json").exists()
    assert "tasks" in (home / "inbox" / "bad" / "bad.json.error.txt").read_text(encoding="utf-8")
    assert take_inbox(home, store) == []


def test_the_heartbeat_says_when_and_who(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    assert store.heartbeat() is None
    with Heartbeat(store, interval_s=0.05):
        wait_for(lambda: store.heartbeat() is not None)
        first = store.heartbeat()
        assert first is not None
        assert first[1] == os.getpid()
        wait_for(lambda: (hb := store.heartbeat()) is not None and hb[0] > first[0])


def test_only_one_runner_holds_the_home(tmp_path: Path) -> None:
    first = acquire_lock(tmp_path)
    assert first is not None
    assert acquire_lock(tmp_path) is None
    first.close()
    again = acquire_lock(tmp_path)
    assert again is not None
    again.close()


def test_the_daemon_can_look_at_signals_more_often() -> None:
    """運用のシグナル（入口の Issue と Dependabot の PR）を見る間隔。既定は 5 分。試しでは短くする。"""
    args = _parser().parse_args(["daemon", "--repo", "r", "--signal-poll-s", "60"])
    assert args.signal_poll_s == 60.0
    assert _parser().parse_args(["daemon", "--repo", "r"]).signal_poll_s == 300.0
