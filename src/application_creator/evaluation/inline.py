"""作り物の役と検査を、コンテナを使わずにこのプロセスの中で動かす（評価の作り物の回と、テストで使う）。

守りの 1 つ目（読み取り専用のマウント）とネットワークの切り離しが無いので、本物の役は受け付けない。
"""

import os
import subprocess
import time
from pathlib import Path

from application_creator.adapters.containers import ContainerOutcome
from application_creator.agent.__main__ import run as agent_run
from application_creator.core import layout
from application_creator.core.models import RunRecord, RunSpec
from application_creator.runner.single_run import finalize

INLINE_TIMEOUT_S = 600.0


def run_inline(
    command: str, cwd: Path, timeout_s: float = INLINE_TIMEOUT_S, env: dict[str, str] | None = None
) -> tuple[int, str]:
    """コマンドを bash で動かし、終了コードと出力を返す。時間切れは -1。

    本物のゲートは作業ツリーを読み取り専用で動かすので、ここでも何も書き残さない（__pycache__ など）。
    env は足す環境変数（作り物の CI に PR の本文を渡すなど）。
    """
    full = os.environ | {"PYTHONDONTWRITEBYTECODE": "1"} | (env or {})
    try:
        done = subprocess.run(
            ["bash", "-c", command], cwd=cwd, capture_output=True, text=True, check=False, env=full, timeout=timeout_s
        )
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        return -1, f"{out}\n{timeout_s} 秒で終わらなかった"
    return done.returncode, done.stdout + done.stderr


class InlineExecutor:
    """作り物の役を、このプロセスの中で動かす。"""

    def __call__(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord:
        if spec.fake_script is None:
            raise ValueError("InlineExecutor は作り物の役だけを動かす")
        started = time.monotonic()
        run_dir.mkdir(parents=True, exist_ok=True)
        result = agent_run(spec, worktree, run_dir)
        (run_dir / layout.RESULT_FILE).write_text(result.model_dump_json(), encoding="utf-8")
        return finalize(spec, worktree, run_dir, ContainerOutcome(exit_code=0, logs="", timed_out=False), started)


class InlineChecker(InlineExecutor):
    """テストのゲート（tests_must_fail）も、このプロセスの中で動かす。"""

    def check(
        self, run_id: str, command: str, worktree: Path, run_dir: Path, aws: bool = False, writable: bool = False
    ) -> tuple[int, str]:
        run_dir.mkdir(parents=True, exist_ok=True)
        code, log = run_inline(command, worktree)
        (run_dir / "check.log").write_text(log, encoding="utf-8")
        return code, log
