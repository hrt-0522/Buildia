"""手元の git だけで動く Forge（評価の実験用。docs/evaluation.md、M15）。GitHub には触れない。

- origin は手元の裸のリポジトリ。push はそこへ、PR はブランチ、マージは squash して main へ push
- CI は、push されたコミットを新しく clone し、渡された ci(sha, checkout) で動かす。作り物の役ならこのプロセスで、
  本物の役ならネットワークを切ったコンテナで動かす（どちらで動かすかは呼ぶ側が決める）
- Issue と PR はこのプロセスのメモリに持つ（実験は 1 回のプロセスで終わる）

形はランナーの Forge（runner/forge.py）に合わせる。adapters は runner を import しないので、型は書き写す。
"""

import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from application_creator.core.errors import MergeRefusedError

LocalCiState = Literal["missing", "pending", "success", "failure"]
CiRunner = Callable[[str, Path], tuple[int, str]]
BOT = ["-c", "user.name=application-creator", "-c", "user.email=application-creator@localhost"]


def _git(args: list[str], cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def init_origin(origin: Path, files: Path | dict[str, str], message: str = "init") -> None:
    """裸のリポジトリ origin を作り、main に最初のコミット（files の中身）を置く。

    files はフォルダ（中身を写す）か、相対パス → 中身。
    """
    seed = origin.parent / f".{origin.name}-seed"
    if seed.exists():
        shutil.rmtree(seed)
    if isinstance(files, Path):
        shutil.copytree(files, seed)
    else:
        seed.mkdir(parents=True)
        for rel, text in files.items():
            (seed / rel).parent.mkdir(parents=True, exist_ok=True)
            (seed / rel).write_text(text, encoding="utf-8")
    _git(["init", "-q", "-b", "main"], seed)
    _git([*BOT, "add", "-A"], seed)
    _git([*BOT, "commit", "-q", "--allow-empty", "-m", message], seed)
    subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(origin)], check=True)
    shutil.rmtree(seed)


def clone(origin: Path, dest: Path, ref: str = "main") -> Path:
    subprocess.run(["git", "clone", "-q", str(origin), str(dest)], check=True)
    _git(["checkout", "-q", ref], dest)
    return dest


class LocalForge:
    """GitHub の代わりに、手元の裸のリポジトリで PR・CI・マージを行う。"""

    def __init__(self, origin: Path, ci: CiRunner, workdir: Path | None = None) -> None:
        self.origin = origin
        self.ci = ci
        self.workdir = workdir or origin.parent
        self.issues: dict[int, dict[str, Any]] = {}
        self.prs: dict[int, dict[str, Any]] = {}
        self.ci_runs: list[str] = []
        self.merged_at: dict[int, float] = {}
        self.issue_labels: dict[int, list[str]] = {}
        self._ci: dict[str, tuple[bool, str]] = {}

    def _next(self) -> int:
        return len(self.issues) + len(self.prs) + 1

    def push(self, worktree: Path, branch: str) -> str:
        _git(["push", "-q", "--force", str(self.origin), f"HEAD:refs/heads/{branch}"], worktree)
        return _git(["rev-parse", "HEAD"], worktree)

    def fetch(self, repo: Path) -> None:
        _git(["fetch", "-q", "origin"], repo)

    def ensure_issue(self, title: str, body: str) -> int:
        for n, issue in self.issues.items():
            if issue["title"] == title:
                return n
        n = self._next()
        self.issues[n] = {"title": title, "body": body, "comments": [], "open": True}
        return n

    def comment(self, issue: int, body: str) -> None:
        target = self.issues.get(issue) or self.prs.get(issue)
        if target is not None:
            target.setdefault("comments", []).append(body)

    def close_issue(self, issue: int, body: str) -> None:
        self.comment(issue, body)
        self.issues[issue]["open"] = False

    def ensure_pr(self, branch: str, title: str, body: str, base: str = "main") -> int:
        for n, pr in self.prs.items():
            if pr["branch"] == branch and not pr["merged"] and not pr.get("closed"):
                return n
        n = self._next()
        self.prs[n] = {"branch": branch, "title": title, "body": body, "merged": False, "base": base}
        return n

    def set_pr_base(self, pr: int, base: str) -> None:
        self.prs[pr]["base"] = base

    def set_pr_body(self, pr: int, body: str) -> None:
        self.prs[pr]["body"] = body

    def run_ci(self, sha: str) -> tuple[bool, str]:
        """そのコミットの CI を（まだなら）動かす。新しい clone で動かし、終わったら消す。"""
        if sha not in self._ci:
            self.ci_runs.append(sha)
            checkout = self.workdir / f"ci-{sha[:8]}-{len(self.ci_runs)}"
            clone(self.origin, checkout, sha)
            try:
                code, log = self.ci(sha, checkout)
            finally:
                shutil.rmtree(checkout, ignore_errors=True)
            self._ci[sha] = (code == 0, log)
        return self._ci[sha]

    def ci_status(self, sha: str) -> tuple[LocalCiState, str]:
        ok, log = self.run_ci(sha)
        return ("success" if ok else "failure"), log

    def merge(self, pr: int, sha: str) -> None:
        """CI の合格を確かめてから、そのコミットを指定して squash マージする（基本設計書 10.2 節）。"""
        info = self.prs[pr]
        if info["base"] != "main":
            raise MergeRefusedError(f"PR のベースが main ではない（{info['base']}）")
        head = _git(["rev-parse", str(info["branch"])], self.origin)
        if head != sha:
            raise MergeRefusedError("PR の先端が、確かめたコミットと違う")
        if not self._ci.get(sha, (False, ""))[0]:
            raise MergeRefusedError("CI が合格していない")
        work = self.workdir / f"merge-{pr}-{sha[:8]}"
        clone(self.origin, work)
        try:
            # main が進んでいると 3 方向のマージになり、名前の無い機械では git が名前を求める
            _git([*BOT, "merge", "-q", "--squash", sha], work)
            _git([*BOT, "commit", "-q", "-m", str(info["title"])], work)
            _git(["push", "-q", "origin", "main"], work)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        info["merged"] = True
        self.merged_at[pr] = time.time()

    def signals(self) -> list[dict[str, Any]]:
        return []

    def run_log(self, run_id: int) -> str:
        return ""

    def add_label(self, issue: int, label: str) -> None:
        self.issue_labels.setdefault(issue, []).append(label)

    def dependabot_prs(self) -> list[dict[str, Any]]:
        return []

    def close_pr(self, pr: int, body: str) -> None:
        self.comment(pr, body)
        self.prs[pr]["closed"] = True
