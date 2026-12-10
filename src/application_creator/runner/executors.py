"""ノード 1 つを動かす道具。ランナーは、この形（Executor）のものを差し替えて使う。"""

from collections.abc import Callable
from pathlib import Path
from typing import Protocol, runtime_checkable

from application_creator.adapters.containers import DockerContainers
from application_creator.core.models import RunRecord, RunSpec
from application_creator.runner.single_run import run_check, run_once


class Executor(Protocol):
    def __call__(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord: ...


@runtime_checkable
class Checker(Protocol):
    def check(
        self, run_id: str, command: str, worktree: Path, run_dir: Path, aws: bool = False, writable: bool = False
    ) -> tuple[int, str]:
        """作業ツリーでコマンドを動かし、終了コードと出力を返す。

        ふつうは書き込みなし（テストのゲート）。writable なら作業ツリーを書ける（書式を整えるコマンド）。
        """
        ...


@runtime_checkable
class Cleanable(Protocol):
    def cleanup(self, run_ids: list[str]) -> None:
        """中断した実行が残したもの（コンテナなど）を片付ける。"""


class DockerExecutor:
    """1 つの役の 1 つのタスクを、1 つのコンテナで動かす（M1 の run_once）。

    image_for があれば、実行ごとに作業ツリーからイメージを決める（プロダクトの .baton/Dockerfile。土台役が
    途中で足すので、機能を始めたときには無い）。無ければ、いつも image を使う。
    """

    def __init__(
        self,
        image: str,
        claude_token: str | None = None,
        image_for: Callable[[Path, str], str] | None = None,
        telemetry_env: dict[str, str] | None = None,
        egress_network: str | None = None,
    ) -> None:
        self.image = image
        self.claude_token = claude_token
        self.image_for = image_for
        self.telemetry_env = telemetry_env  # 役の Claude Code の観測の設定（core.telemetry.agent_env）
        self.egress_network = egress_network  # 本物の役が入る、通信を絞るネットワーク（adapters/egress.py）

    def _image(self, worktree: Path) -> str:
        return self.image_for(worktree, self.image) if self.image_for else self.image

    def __call__(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord:
        return run_once(
            spec,
            worktree,
            run_dir,
            image=self._image(worktree),
            claude_token=self.claude_token,
            telemetry_env=self.telemetry_env,
            egress_network=self.egress_network,
        )

    def check(
        self, run_id: str, command: str, worktree: Path, run_dir: Path, aws: bool = False, writable: bool = False
    ) -> tuple[int, str]:
        return run_check(run_id, command, worktree, run_dir, image=self._image(worktree), aws=aws, writable=writable)

    def cleanup(self, run_ids: list[str]) -> None:
        DockerContainers().remove_labeled("application_creator.run_id", run_ids)
