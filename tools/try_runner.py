"""M2 の確かめ：Mac（Colima）で、ランナーをコンテナの作り物の役で動かし、途中で止めて起こし直す。利用枠は使わない。

  uv run python tools/try_runner.py > runs/M2-try.log 2>&1

結果はすべて runs/M2-try/ に残す。
  checks.json   合否と、確かめたこと
  error.txt     途中で止まったときの、止まった場所（traceback）
  home/         ランナーの状態（state.db、runs/、runner.log）
"""

import json
import os
import platform
import signal
import sqlite3
import subprocess
import sys
import time
import traceback
from pathlib import Path

from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "runs" / "M2-try"
ROLE = RoleSpec(name="実装役（作り物）", writable=["src/*"], protected=["tests"])


def write(path: str) -> FakeAction:
    return FakeAction(kind="write", path=path, content=f"# {path}\n")


PLAN = Plan(
    plan_id="M2-try",
    tasks=[
        TaskSpec(
            task_id="T1",
            nodes=[
                NodeSpec(name="a", role=ROLE, fake_script=[write("src/a.py")]),
                NodeSpec(
                    name="b",
                    role=ROLE,
                    fake_script=[
                        write("src/half.py"),
                        FakeAction(kind="sleep", seconds=120, until_attempt=1),
                        write("src/b.py"),
                    ],
                ),
            ],
        ),
        TaskSpec(
            task_id="T2",
            nodes=[
                NodeSpec(
                    name="a",
                    role=ROLE,
                    fake_script=[FakeAction(kind="rate_limit", resets_in_s=5, until_attempt=1), write("src/c.py")],
                )
            ],
        ),
        TaskSpec(task_id="T3", deps=["T1"], nodes=[NodeSpec(name="a", role=ROLE, fake_script=[write("src/d.py")])]),
    ],
)


def make_repo(path: Path) -> None:
    path.mkdir(parents=True)
    (path / "README.md").write_text("# M2 の確かめ\n")
    (path / "tests").mkdir()
    (path / "tests" / "test_x.py").write_text("def test_x():\n    assert True\n")
    ident = ["-c", "user.name=application-creator", "-c", "user.email=Application Creator@example.com"]
    for args in (["init", "-q", "-b", "main"], [*ident, "add", "-A"], [*ident, "commit", "-q", "-m", "init"]):
        subprocess.run(["git", *args], cwd=path, check=True)


def start_runner(home: Path, repo: Path, plan_file: Path, log_name: str) -> subprocess.Popen[bytes]:
    log = (OUT / log_name).open("wb")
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
    return subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)


def run_status(home: Path, run_id: str) -> str | None:
    try:
        row = sqlite3.connect(home / "state.db").execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
    except sqlite3.Error:
        return None
    return row[0] if row else None


def caffeinate_for(pid: int) -> bool:
    out = subprocess.run(["pgrep", "-f", f"caffeinate -i -w {pid}"], capture_output=True, text=True, check=False)
    return bool(out.stdout.strip())


def containers_of(run_id: str) -> list[str]:
    out = subprocess.run(
        ["docker", "ps", "-a", "-q", "--filter", f"label=application_creator.run_id={run_id}"],
        capture_output=True,
        text=True,
        check=False,
    )
    return out.stdout.split()


def try_once() -> dict[str, object]:
    repo, home = OUT / "repo", OUT / "home"
    make_repo(repo)
    plan_file = OUT / "plan.json"
    plan_file.write_text(PLAN.model_dump_json(indent=2), encoding="utf-8")

    first = start_runner(home, repo, plan_file, "runner-1.log")
    deadline = time.monotonic() + 900  # 初回はイメージを作るので長めに待つ
    while run_status(home, "T1-b") != "running":
        if first.poll() is not None:
            raise RuntimeError(f"ランナーが T1-b の前に終わった（終了コード {first.returncode}）。runner-1.log を見る")
        if time.monotonic() > deadline:
            raise TimeoutError("T1-b が始まらない")
        time.sleep(0.5)
    time.sleep(3)
    caffeinate_while_running = caffeinate_for(first.pid)
    first.send_signal(signal.SIGKILL)
    first.wait()
    time.sleep(1)
    caffeinate_gone_after_kill = not caffeinate_for(first.pid)
    left_by_kill = containers_of("T1-b")

    second = start_runner(home, repo, plan_file, "runner-2.log")
    second_exit = second.wait(timeout=900)

    db = sqlite3.connect(home / "state.db")
    runs = db.execute(
        "SELECT run_id, status, verdict, started_at, ended_at, resets_at FROM runs ORDER BY rowid"
    ).fetchall()
    by_id = {r[0]: r for r in runs}
    tasks = dict(db.execute("SELECT task_id, status FROM tasks").fetchall())
    t2_first, t2_second = by_id.get("T2-a"), by_id.get("T2-a-2")
    files = subprocess.run(
        ["git", "ls-files", "src"], cwd=home / "work" / "T1", capture_output=True, text=True, check=True
    ).stdout.split()
    return {
        "checks": {
            "2 回目のランナーが最後まで動いた": second_exit == 0,
            "すべてのタスクが終わった": tasks == {"T1": "done", "T2": "done", "T3": "done"},
            "止める前に終わったノードは動かし直さない": [r[0] for r in runs if r[0].startswith("T1-a")] == ["T1-a"],
            "止めたノードは中断になり、最初からやり直した": (by_id.get("T1-b") or (None, None))[1] == "interrupted"
            and (by_id.get("T1-b-2") or (None, None, None))[2] == "passed",
            "やり直したノードは最後まで書いた": sorted(files) == ["src/a.py", "src/b.py", "src/half.py"],
            "利用枠の上限で、戻る時刻まで待った": bool(
                t2_first and t2_second and t2_first[5] and t2_second[3] >= t2_first[5]
            ),
            "動いている間 caffeinate を持っていた": caffeinate_while_running,
            "ランナーが消えたら caffeinate も消えた": caffeinate_gone_after_kill,
            "落ちたランナーが残したコンテナを、起こし直したランナーが片付けた": bool(left_by_kill)
            and not containers_of("T1-b"),
        },
        "runs": [{"run_id": r[0], "status": r[1], "verdict": r[2]} for r in runs],
    }


def main() -> int:
    subprocess.run(["rm", "-rf", str(OUT)], check=True)
    OUT.mkdir(parents=True)
    (OUT / "env.json").write_text(
        json.dumps(
            {"platform": platform.platform(), "python": sys.version, "pid": os.getpid()}, ensure_ascii=False, indent=2
        ),
        encoding="utf-8",
    )
    try:
        result = try_once()
    except Exception:
        (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        (OUT / "checks.json").write_text(
            json.dumps({"passed": False, "stopped": "error.txt を見る"}, ensure_ascii=False), encoding="utf-8"
        )
        return 1
    checks = result["checks"]
    assert isinstance(checks, dict)
    result = {"passed": all(checks.values()), **result}
    (OUT / "checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
