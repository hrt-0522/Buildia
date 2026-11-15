"""ノード 1 つを動かす道具。ランナーは、この形（Executor）のものを差し替えて使う。"""

from pathlib import Path
from typing import Protocol, runtime_checkable

from baton.adapters.containers import DockerContainers
from baton.core.models import RunRecord, RunSpec
from baton.runner.single_run import run_check, run_once


class Executor(Protocol):
    def __call__(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord: ...


@runtime_checkable
class Checker(Protocol):
    def check(self, run_id: str, command: str, worktree: Path, run_dir: Path, aws: bool = False) -> tuple[int, str]:
        """作業ツリーでコマンドを動かし（書き込みなし）、終了コードと出力を返す（テストのゲート）。"""
        ...


@runtime_checkable
class Cleanable(Protocol):
    def cleanup(self, run_ids: list[str]) -> None:
        """中断した実行が残したもの（コンテナなど）を片付ける。"""


class DockerExecutor:
    """1 つの役の 1 つのタスクを、1 つのコンテナで動かす（M1 の run_once）。"""

    def __init__(self, image: str, claude_token: str | None = None) -> None:
        self.image = image
        self.claude_token = claude_token

    def __call__(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord:
        return run_once(spec, worktree, run_dir, image=self.image, claude_token=self.claude_token)

    def check(self, run_id: str, command: str, worktree: Path, run_dir: Path, aws: bool = False) -> tuple[int, str]:
        return run_check(run_id, command, worktree, run_dir, image=self.image, aws=aws)

    def cleanup(self, run_ids: list[str]) -> None:
        DockerContainers().remove_labeled("baton.run_id", run_ids)
