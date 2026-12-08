"""M2 の完了の条件：ランナーのプロセスを途中で止め（SIGKILL）、起こし直すと続きから動く。"""

import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from tests.helpers import make_repo

ROLE = RoleSpec(name="実装役", writable=["src/*"])
ROOT = Path(__file__).resolve().parents[2]


def start(plan_file: Path, repo: Path, home: Path) -> subprocess.Popen[bytes]:
    cmd = [
        sys.executable,
        "-m",
        "application_creator.runner",
        "run",
        "--plan",
        str(plan_file),
        "--repo",
        str(repo),
        "--home",
        str(home),
    ]
    cmd += ["--executor", "tests.helpers:InlineExecutor"]
    env = os.environ | {"PYTHONPATH": str(ROOT)}
    return subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_status(home: Path, run_id: str) -> str | None:
    db = home / "state.db"
    if not db.exists():
        return None
    try:
        row = sqlite3.connect(db).execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
    except sqlite3.OperationalError:
        return None
    return row[0] if row else None


def test_killed_runner_resumes_where_it_stopped(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    home = tmp_path / "home"
    plan = Plan(
        plan_id="F001",
        tasks=[
            TaskSpec(
                task_id="T1",
                nodes=[
                    NodeSpec(name="a", role=ROLE, fake_script=[FakeAction(kind="write", path="src/a.py", content="a")]),
                    NodeSpec(
                        name="b",
                        role=ROLE,
                        fake_script=[
                            FakeAction(kind="write", path="src/half.py", content="途中"),
                            FakeAction(kind="sleep", seconds=60, until_attempt=1),
                            FakeAction(kind="write", path="src/b.py", content="b"),
                        ],
                    ),
                ],
            )
        ],
    )
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(plan.model_dump_json(), encoding="utf-8")

    first = start(plan_file, repo, home)
    deadline = time.monotonic() + 60
    while run_status(home, "T1-b") != "running":
        assert first.poll() is None, "ランナーが b の前に終わった"
        assert time.monotonic() < deadline, "b が始まらない"
        time.sleep(0.1)
    time.sleep(0.5)  # b が src/half.py を書くまで待つ
    first.send_signal(signal.SIGKILL)
    first.wait()

    second = start(plan_file, repo, home)
    assert second.wait(timeout=60) == 0

    db = sqlite3.connect(home / "state.db")
    runs = db.execute("SELECT run_id, status, verdict FROM runs ORDER BY rowid").fetchall()
    assert runs == [("T1-a", "finished", "passed"), ("T1-b", "interrupted", None), ("T1-b-2", "finished", "passed")]
    assert db.execute("SELECT status FROM tasks").fetchone()[0] == "done"
    wt = home / "work" / "T1"
    files = subprocess.run(
        ["git", "ls-files", "src"], cwd=wt, capture_output=True, text=True, check=True
    ).stdout.split()
    assert sorted(files) == ["src/a.py", "src/b.py", "src/half.py"]  # 2 回目は最初からやり直して、すべて書いた
    record = json.loads((home / "runs" / "T1-b-2" / "record.json").read_text(encoding="utf-8"))
    assert record["verdict"] == "passed"
