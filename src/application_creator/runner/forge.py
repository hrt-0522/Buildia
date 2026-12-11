"""GitHub の操作の形（Forge）。ランナーだけが使う。エージェントのコンテナには渡さない。"""

from pathlib import Path
from typing import Any, Literal, Protocol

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

    def set_pr_body(self, pr: int, body: str) -> None:
        """PR の本文を直す。push の前に呼ぶ（CI の pull_request の出来事が、新しい本文を持つように）。"""
        ...

    def ci_status(self, sha: str) -> tuple[CiState, str]:
        """そのコミットの CI の状態と、落ちたときのログ。"""
        ...

    def merge(self, pr: int, sha: str) -> None:
        """CI がそのコミットで合格していることを確かめてから、そのコミットを指定して squash マージする。"""
        ...

    def signals(self) -> list[dict[str, Any]]:
        """運用のシグナル：開いている、ラベル baton の Issue（number・title・body）。"""
        ...

    def run_log(self, run_id: int) -> str:
        """ワークフローの実行 1 つの、落ちたジョブのログ。"""
        ...

    def add_label(self, issue: int, label: str) -> None: ...

    def dependabot_prs(self) -> list[dict[str, Any]]:
        """Dependabot が作った、開いている PR（number・title・branch・sha）。"""
        ...

    def close_pr(self, pr: int, body: str) -> None:
        """コメントを書いて PR を閉じる（マージしない）。"""
        ...
