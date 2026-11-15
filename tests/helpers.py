"""テストだけで使う道具。"""

import subprocess
import time
from pathlib import Path

from baton.adapters.containers import ContainerOutcome
from baton.agent.__main__ import run as agent_run
from baton.core import layout
from baton.core.models import RunRecord, RunSpec
from baton.runner.single_run import finalize


class InlineExecutor:
    """作り物の役を、コンテナを使わずにこのプロセスの中で動かす（スケジューラと再開のテストを速くするため）。

    守りの 1 つ目（読み取り専用のマウント）は無いので、本物の役は受け付けない。
    """

    def __call__(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord:
        if spec.fake_script is None:
            raise ValueError("InlineExecutor は作り物の役だけを動かす")
        started = time.monotonic()
        run_dir.mkdir(parents=True, exist_ok=True)
        result = agent_run(spec, worktree, run_dir)
        (run_dir / layout.RESULT_FILE).write_text(result.model_dump_json(), encoding="utf-8")
        return finalize(spec, worktree, run_dir, ContainerOutcome(exit_code=0, logs="", timed_out=False), started)


def make_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    (path / "README.md").write_text("# 試し\n")
    ident = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    for args in (["init", "-q", "-b", "main"], [*ident, "add", "-A"], [*ident, "commit", "-q", "-m", "init"]):
        subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)
    return path
