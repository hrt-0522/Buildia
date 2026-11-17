"""GitHub の操作の形（Forge）。ランナーだけが使う。エージェントのコンテナには渡さない。"""

from pathlib import Path
from typing import Literal, Protocol

CiState = Literal["missing", "pending", "success", "failure"]


class Forge(Protocol):
    def push(self, worktree: Path, branch: str) -> str:
        """作業ツリーの HEAD を branch に push し（上書き）、そのコミットを返す。"""
        ...

    def fetch(self, repo: Path) -> None:
        """手元のリポジトリに、origin の最新を取ってくる。"""
        ...

    def ensure_issue(self, title: str, body: str) -> int: ...

    def comment(self, issue: int, body: str) -> None: ...

    def close_issue(self, issue: int, body: str) -> None: ...

    def ensure_pr(self, branch: str, title: str, body: str, base: str = "main") -> int: ...

    def set_pr_base(self, pr: int, base: str) -> None: ...

    def ci_status(self, sha: str) -> tuple[CiState, str]:
        """そのコミットの CI の状態と、落ちたときのログ。"""
        ...

    def merge(self, pr: int, sha: str) -> None:
        """CI がそのコミットで合格していることを確かめてから、そのコミットを指定して squash マージする。"""
        ...
