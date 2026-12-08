"""Mac の受け口：つないだフォルダ（runs/jobs/）に置いた依頼を、Mac に常駐する見張りが動かす。

人に Mac でコマンドを打ってもらう代わりに、決まった種類の依頼だけを動かす（何でも動かせる形にはしない）。
- try：tools/try_*.py を動かす（Colima・キーチェーン・本物の役を使う確かめ）
- update：Application Creator を main の最新にする（git pull --ff-only と uv sync）。そのあと見張りは自分を起こし直す
結果は runs/<依頼の ID>.log と runs/jobs/done/<依頼の ID>.json に残す。
"""

import json
import plistlib
import subprocess
import time
from pathlib import Path

import pytest

from application_creator.jobs.launchd import LABEL, plist_bytes
from application_creator.jobs.watcher import Watcher, parse_job


def git(cwd: Path, *args: str) -> str:
    ident = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    return subprocess.run(["git", *ident, *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """Application Creator の写し（tools/ と runs/ がある）。

    uv の代わりに、引数の「run」を飛ばして動かす小さなスクリプトを置く。
    """
    root = tmp_path / "application_creator"
    (root / "tools").mkdir(parents=True)
    (root / "tools" / "try_echo.py").write_text(
        "import sys\nprint('動いた', *sys.argv[1:])\nsys.exit(3 if 'fail' in sys.argv else 0)\n", encoding="utf-8"
    )
    fake_uv = tmp_path / "uv"
    fake_uv.write_text('#!/bin/sh\necho "uv $*" >> "$UV_CALLS"\nif [ "$1" = run ]; then shift; exec "$@"; fi\n')
    fake_uv.chmod(0o755)
    return root


def watcher(root: Path, restarted: list[bool] | None = None) -> Watcher:
    calls: list[bool] = []
    return Watcher(
        root,
        uv=str(root.parent / "uv"),
        restart=lambda: (restarted if restarted is not None else calls).append(True),
        env={"UV_CALLS": str(root.parent / "uv-calls.log")},
    )


def put(root: Path, job_id: str, job: dict[str, object]) -> None:
    jobs = root / "runs" / "jobs"
    jobs.mkdir(parents=True, exist_ok=True)
    (jobs / f"{job_id}.json").write_text(json.dumps(job), encoding="utf-8")


def done(root: Path, job_id: str) -> dict[str, object]:
    result: dict[str, object] = json.loads((root / "runs" / "jobs" / "done" / f"{job_id}.json").read_text("utf-8"))
    return result


def test_a_try_job_runs_the_tool_and_leaves_the_output_in_runs(root: Path) -> None:
    put(root, "M5-try-2", {"kind": "try", "script": "try_echo.py", "args": ["a", "b"]})
    assert watcher(root).run_once() == "M5-try-2"
    assert (root / "runs" / "M5-try-2.log").read_text(encoding="utf-8").strip() == "動いた a b"
    result = done(root, "M5-try-2")
    assert (result["status"], result["exit_code"]) == ("finished", 0)
    assert not (root / "runs" / "jobs" / "M5-try-2.json").exists()
    assert watcher(root).run_once() is None  # 1 回だけ動かす


def test_a_failing_tool_is_reported_with_its_exit_code(root: Path) -> None:
    put(root, "t", {"kind": "try", "script": "try_echo.py", "args": ["fail"]})
    watcher(root).run_once()
    assert (done(root, "t")["status"], done(root, "t")["exit_code"]) == ("finished", 3)


@pytest.mark.parametrize(
    "job",
    [
        {"kind": "try", "script": "../evil.py"},
        {"kind": "try", "script": "rm.py"},
        {"kind": "try", "script": "try_missing.py"},
        {"kind": "shell", "command": "rm -rf ~"},
        {"kind": "try", "script": "try_echo.py", "args": ["$(id)"], "extra": 1},
    ],
)
def test_only_known_kinds_of_jobs_are_run(root: Path, job: dict[str, object]) -> None:
    put(root, "bad", job)
    watcher(root).run_once()
    result = done(root, "bad")
    assert result["status"] == "rejected"
    assert result["reason"]
    assert not (root / "runs" / "bad.log").exists() or "動いた" not in (root / "runs" / "bad.log").read_text()


def test_arguments_are_not_given_to_a_shell(root: Path) -> None:
    put(root, "args", {"kind": "try", "script": "try_echo.py", "args": ["$(echo x)", ";", "ls"]})
    watcher(root).run_once()
    assert (root / "runs" / "args.log").read_text(encoding="utf-8").strip() == "動いた $(echo x) ; ls"


def test_update_pulls_main_syncs_and_restarts(tmp_path: Path, root: Path) -> None:
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    git(root, "init", "-q", "-b", "main")
    (root / ".gitignore").write_text("runs/\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    git(root, "remote", "add", "origin", str(origin))
    git(root, "push", "-q", "-u", "origin", "main")
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(origin), str(other)], check=True)
    (other / "new.txt").write_text("新しい\n", encoding="utf-8")
    git(other, "add", "-A")
    git(other, "commit", "-q", "-m", "new")
    git(other, "push", "-q")

    restarted: list[bool] = []
    put(root, "up", {"kind": "update"})
    watcher(root, restarted).run_once()
    assert (root / "new.txt").read_text(encoding="utf-8") == "新しい\n"
    assert "uv sync" in (tmp_path / "uv-calls.log").read_text(encoding="utf-8")
    assert done(root, "up")["status"] == "finished"
    assert restarted == [True]


def test_status_says_the_watcher_is_alive(root: Path) -> None:
    watcher(root).run_once()
    status = json.loads((root / "runs" / "jobs" / "status.json").read_text(encoding="utf-8"))
    assert status["running"] is None
    assert status["at"] > 0


def test_parse_job_names_the_problem() -> None:
    with pytest.raises(ValueError, match="kind"):
        parse_job({"kind": "nope"})


def test_the_launch_agent_keeps_the_watcher_alive_with_the_users_path(tmp_path: Path) -> None:
    data = plistlib.loads(plist_bytes("/x/.venv/bin/python", tmp_path, "/opt/bin/uv", "/opt/bin:/usr/bin"))
    assert data["Label"] == LABEL
    assert data["ProgramArguments"] == [
        "/x/.venv/bin/python",
        "-m",
        "application_creator.jobs",
        "watch",
        "--root",
        str(tmp_path),
        "--uv",
        "/opt/bin/uv",
    ]
    assert (data["RunAtLoad"], data["KeepAlive"]) == (True, True)
    assert data["EnvironmentVariables"]["PATH"] == "/opt/bin:/usr/bin"  # docker・colima・git を見つけられるように
    assert data["StandardOutPath"] == str(tmp_path / "runs" / "jobs" / "watcher.log")


def test_status_is_refreshed_while_a_long_job_runs(root: Path) -> None:
    """長い依頼（M5 の確かめは 15 分ほど）の間も、生きている印を書き続ける。

    止まっているのか、動いているのかを分けるため。
    """
    (root / "tools" / "try_wait.py").write_text(
        "import json, time\n"
        "start = time.time()\n"
        "time.sleep(0.8)\n"
        "status = json.load(open('runs/jobs/status.json'))\n"
        "print(status['running'], status['at'] - start > 0.4)\n",
        encoding="utf-8",
    )
    put(root, "long", {"kind": "try", "script": "try_wait.py"})
    w = watcher(root)
    w.heartbeat_s = 0.1
    w.run_once()
    assert (root / "runs" / "long.log").read_text(encoding="utf-8").strip() == "long True"


def test_a_running_job_can_be_stopped_with_a_stop_file(root: Path) -> None:
    """M7 の確かめで、試しが同じところを回り続けて利用枠を使い続けた。止める口を用意する。

    runs/jobs/stop/<依頼の ID> を置くと、見張りがその依頼のプロセスを止め、終わり方を stopped にする。
    """
    (root / "tools" / "try_forever.py").write_text(
        "import pathlib, time\n"
        "pathlib.Path('runs/jobs/stop').mkdir(parents=True, exist_ok=True)\n"
        "pathlib.Path('runs/jobs/stop/forever').write_text('')\n"  # 人の代わりに、止める印を置く
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    put(root, "forever", {"kind": "try", "script": "try_forever.py"})
    w = watcher(root)
    w.heartbeat_s = 0.1
    started = time.monotonic()
    w.run_once()
    assert time.monotonic() - started < 20
    result = done(root, "forever")
    assert result["status"] == "stopped"
    assert not (root / "runs" / "jobs" / "stop" / "forever").exists()
