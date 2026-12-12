"""役を Claude Code のクラウドのセッションで動かす道具（M19、基本設計書 9.5、ADR 0060）。

流れ：指示書の枝に task.json を push → 予定タスクを起こす → 結果の枝を待つ → 差分を作業ツリーに重ねる →
Docker の道と同じ finalize で、範囲の検査と合否を決める。テストのゲート（check）は、渡された checker に任せる。
"""

import json
import logging
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from buildia.adapters import cloud_sessions as cloud
from buildia.adapters import git
from buildia.adapters.containers import ContainerOutcome
from buildia.core import layout
from buildia.core.cloud_budget import FireBudget
from buildia.core.cloud_task import RESULT_FILE, CloudResult, CloudTask, task_branch
from buildia.core.models import AgentResult, RunRecord, RunSpec
from buildia.runner.executors import Checker
from buildia.runner.single_run import finalize

log = logging.getLogger(__name__)
TASK_DIR = ".ac-task/"


def fire_text(task: CloudTask) -> str:
    """予定タスクに渡す文。セッションには信用しないデータとして包まれて届くので、枝の名前だけを渡す。"""
    return f"task_branch: {task_branch(task.run_id)}\nresult_branch: {task.result_branch}\n"


class CloudSessionExecutor:
    def __init__(  # noqa: PLR0913 - 差し替えられる部品（予定タスク・ゲート・時計・柵）を受け取るため
        self,
        routine: cloud.Routine,
        checker: Checker,
        *,
        remote: str = "origin",
        poll_s: float = 15,
        time_limit_min: int = 60,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        budget: FireBudget | None = None,
        max_sessions: int = 3,
        git_env: Mapping[str, str] | None = None,
    ) -> None:
        self.routine = routine
        self.checker = checker
        self.remote = remote
        self.poll_s = poll_s
        self.time_limit_min = time_limit_min
        self.clock = clock
        self.sleep = sleep
        self.budget = budget or FireBudget()  # 1 時間に 10 回まで
        self.max_sessions = max_sessions
        self.git_env = git_env  # GitHub に届くための認証（PAT を http.extraheader で渡す）。コマンドの引数には出さない
        self.slots = threading.BoundedSemaphore(max_sessions)  # 同時に動くセッションは max_sessions まで

    def __call__(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord:
        with self.slots:
            record = self._run(spec, worktree, run_dir)
        return record

    def _run(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord:
        started = time.monotonic()
        run_dir.mkdir(parents=True, exist_ok=True)
        if dirty := git.changed_files(worktree):
            raise RuntimeError(f"作業ツリーにコミットしていない変更がある（クラウドに渡せない）：{dirty[:5]}")
        task = CloudTask.from_run_spec(spec, base_commit=git.head(worktree), time_limit_min=self.time_limit_min)
        (run_dir / "task.json").write_text(task.model_dump_json(indent=2), encoding="utf-8")
        cloud.delete_remote_branch(
            worktree, task.result_branch, self.remote, self.git_env
        )  # 前の回の結果を取り違えない
        if (next_at := self.budget.take(time.time())) is not None:
            log.info("%s：1 時間に %d 回の柵に当たった。%s まで待つ", spec.run_id, self.budget.per_hour, next_at)
            limited = cloud.FireOutcome(
                "rate_limited", retry_after_s=max(next_at - time.time(), 1), detail="起こすのは 1 時間に決めた回数まで"
            )
            return self._without_session(spec, worktree, run_dir, started, limited)
        task_commit = cloud.push_task(worktree, task, self.remote, self.git_env)
        fired = self.routine.fire(fire_text(task))
        log.info("%s をクラウドで起こした：%s %s", spec.run_id, fired.kind, fired.session_url or "")
        if fired.kind != "started":
            return self._without_session(spec, worktree, run_dir, started, fired)
        logs = [f"session: {fired.session_id} {fired.session_url}", f"task: {task_commit}"]
        deadline = self.clock() + self.time_limit_min * 60
        while cloud.remote_head(worktree, task.result_branch, self.remote, self.git_env) is None:
            if self.clock() >= deadline:
                logs.append(f"{self.time_limit_min} 分たっても結果の枝が来ない")
                return self._done(spec, worktree, run_dir, started, logs, timed_out=True, session_url=fired.session_url)
            self.sleep(self.poll_s)
        result_commit = cloud.fetch_commit(worktree, task.result_branch, self.remote, self.git_env)
        logs.append(f"result: {result_commit}")
        if problem := self._integrity(worktree, task, task_commit, result_commit):
            logs.append(problem)
            return self._done(spec, worktree, run_dir, started, logs, session_url=fired.session_url)
        result = self._read_result(worktree, result_commit, spec.run_id)
        cloud.apply_diff(worktree, task_commit, result_commit, exclude=[TASK_DIR.rstrip("/")])
        # 取り込んだら枝を消す（記録は run_dir に残した。指示書の枝は次の回に上書きされるが、残さない）
        cloud.delete_remote_branch(worktree, task.result_branch, self.remote, self.git_env)
        cloud.delete_remote_branch(worktree, task_branch(task.run_id), self.remote, self.git_env)
        if result is not None:
            (run_dir / layout.RESULT_FILE).write_text(result.to_agent_result().model_dump_json(), encoding="utf-8")
            (run_dir / "cloud-result.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
        else:
            logs.append(f"{RESULT_FILE} が無いか、形が合わない")
        return self._done(spec, worktree, run_dir, started, logs, session_url=fired.session_url)

    def _integrity(self, worktree: Path, task: CloudTask, task_commit: str, result_commit: str) -> str | None:
        """結果が、ランナーの置いた指示書の上に積まれているか。指示書の枝と指示書が書き換えられていないか。"""
        if cloud.remote_head(worktree, task_branch(task.run_id), self.remote, self.git_env) != task_commit:
            return "指示書の枝が書き換えられた"
        if not cloud.is_ancestor(worktree, task_commit, result_commit):
            return "結果が指示書のコミットの上に無い"
        tampered = [
            p
            for p in cloud.changed_between(worktree, task_commit, result_commit)
            if p.startswith(TASK_DIR) and p != RESULT_FILE
        ]
        return f"指示書の場所が書き換えられた：{tampered}" if tampered else None

    @staticmethod
    def _read_result(worktree: Path, commit: str, run_id: str) -> CloudResult | None:
        text = cloud.show(worktree, commit, RESULT_FILE)
        if text is None:
            return None
        try:
            result = CloudResult.model_validate_json(text)
        except ValueError:
            return None
        return result if result.run_id == run_id else None

    def _without_session(
        self, spec: RunSpec, worktree: Path, run_dir: Path, started: float, fired: cloud.FireOutcome
    ) -> RunRecord:
        if fired.kind == "rate_limited":
            resets = time.time() + (fired.retry_after_s or cloud.DEFAULT_RETRY_S)
            result = AgentResult(run_id=spec.run_id, status="rate_limited", resets_at=resets, summary=fired.detail)
        else:
            result = AgentResult(
                run_id=spec.run_id, status="error", summary=f"起こせない（{fired.kind}）：{fired.detail}"
            )
        (run_dir / layout.RESULT_FILE).write_text(result.model_dump_json(), encoding="utf-8")
        return self._done(spec, worktree, run_dir, started, [f"fire: {fired.kind} {fired.detail}"])

    @staticmethod
    def _done(
        spec: RunSpec,
        worktree: Path,
        run_dir: Path,
        started: float,
        logs: list[str],
        timed_out: bool = False,
        session_url: str | None = None,
    ) -> RunRecord:
        outcome = ContainerOutcome(exit_code=None if timed_out else 0, logs="\n".join(logs) + "\n", timed_out=timed_out)
        (run_dir / "cloud.json").write_text(json.dumps({"logs": logs}, ensure_ascii=False, indent=2), encoding="utf-8")
        record = finalize(spec, worktree, run_dir, outcome, started).model_copy(
            update={"executor": "cloud", "session_url": session_url}
        )
        (run_dir / "record.json").write_text(
            json.dumps(record.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return record

    def check(
        self, run_id: str, command: str, worktree: Path, run_dir: Path, aws: bool = False, writable: bool = False
    ) -> tuple[int, str]:
        return self.checker.check(run_id, command, worktree, run_dir, aws=aws, writable=writable)

    def cleanup(self, run_ids: list[str]) -> None:
        if hasattr(self.checker, "cleanup"):
            self.checker.cleanup(run_ids)
