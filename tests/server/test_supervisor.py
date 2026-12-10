"""サーバーがランナーを見張り、落ちていたら起こし直す（#21、基本設計書 2 節）。"""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from application_creator.adapters import products
from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.server.supervisor import Supervisor
from tests.helpers import make_repo

ROOT = Path(__file__).resolve().parents[2]


def test_a_stale_heartbeat_starts_the_runner(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    started: list[list[str]] = []
    sup = Supervisor(tmp_path, store, stale_s=5, spawn=lambda argv, cwd: started.append(argv))
    sup.check_once(now=100.0)
    assert started == []  # runner.json が無い（ランナーを一度も動かしていない）なら、起こさない
    (tmp_path / "runner.json").write_text(json.dumps({"argv": ["daemon", "--repo", "r"], "cwd": "/"}), "utf-8")
    sup.check_once(now=100.0)
    assert started == [["daemon", "--repo", "r"]]
    store.set_heartbeat(98.0, 1234)
    sup.check_once(now=100.0)  # 新しい印があれば起こさない
    assert len(started) == 1
    sup.check_once(now=110.0)
    assert len(started) == 2


def test_a_killed_runner_is_started_again_and_continues(tmp_path: Path) -> None:
    """ランナーを SIGKILL すると、サーバーが起こし直し、続きから動く（#21 の完了の条件）。"""
    repo = make_repo(tmp_path / "repo")
    home = tmp_path / "home"
    role = RoleSpec(name="実装役", writable=["src/*"])
    slow = [FakeAction(kind="sleep", seconds=2), FakeAction(kind="write", path="src/a.py", content="a")]
    plan = Plan(
        plan_id="F001",
        tasks=[
            TaskSpec(
                task_id="T1",
                nodes=[
                    NodeSpec(name="first", role=role, fake_script=slow),
                    NodeSpec(name="second", role=role, fake_script=slow),
                ],
            )
        ],
    )
    (home / "inbox").mkdir(parents=True)
    (home / "inbox" / "F001.json").write_text(plan.model_dump_json(), encoding="utf-8")
    argv = [
        "daemon",
        "--repo",
        str(repo),
        "--home",
        str(home),
        "--executor",
        "tests.helpers:InlineExecutor",
        "--heartbeat-s",
        "0.2",
    ]
    (home / "runner.json").write_text(json.dumps({"argv": argv, "cwd": str(ROOT)}), encoding="utf-8")
    store = StateStore(home / "state.db")
    procs: list[subprocess.Popen[bytes]] = []

    def spawn(args: list[str], cwd: str) -> None:
        log = (home / "supervised.log").open("ab")
        procs.append(
            subprocess.Popen(
                [sys.executable, "-m", "application_creator.runner", *args], cwd=cwd, stdout=log, stderr=log
            )
        )

    sup = Supervisor(home, store, stale_s=1.5, check_s=0.2, spawn=spawn)
    thread = threading.Thread(target=sup.run, daemon=True)
    thread.start()
    try:
        deadline = time.time() + 30
        while not any(r.status == "running" for r in store.runs()) and time.time() < deadline:
            time.sleep(0.05)
        hb = store.heartbeat()
        assert hb is not None
        os.kill(hb[1], signal.SIGKILL)  # 最初のノードの途中で落とす
        while store.tasks()[0].status != "done" and time.time() < deadline:
            time.sleep(0.1)
        assert store.tasks()[0].status == "done", (home / "supervised.log").read_text(errors="replace")
        assert len(procs) >= 2
        ids = [r.run_id for r in store.runs()]
        assert ids[0] == "T1-first"
        assert "T1-first-2" in ids  # 中断した実行は、最初からやり直した
        assert ids[-1] == "T1-second"
    finally:
        sup.stop.set()
        thread.join(timeout=5)
        for p in procs:
            if p.poll() is None:
                p.kill()
                p.wait()


def test_the_fleet_is_started_even_before_it_ever_ran(tmp_path: Path) -> None:
    """常駐（M8）では、決まった形で fleet を起こす。一度も動いていなくても起こす。"""
    started: list[list[str]] = []
    sup = Supervisor.for_fleet(tmp_path, stale_s=5, spawn=lambda argv, cwd: started.append(argv))
    sup.check_once(now=100.0)
    assert started == [["fleet", "--root", str(tmp_path), "--github", "--telemetry"]]
    sup.check_once(now=101.0)  # 起こしたばかり。印を待つ
    assert len(started) == 1
    products.set_fleet_heartbeat(tmp_path, 109.0, 1)
    sup.check_once(now=110.0)
    assert len(started) == 1
    sup.check_once(now=120.0)
    assert len(started) == 2
