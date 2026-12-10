"""テストだけで使う道具。"""

import hashlib
import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

from application_creator.adapters.local_forge import LocalForge
from application_creator.core.feature import PROJECT_FILE
from application_creator.core.product_evals import (
    EVAL_BASELINE,
    EVAL_SUITE,
    EVALS_COMPARE,
    EVALS_WORKFLOW,
    evals_compare_script,
    evals_template,
)
from application_creator.core.telemetry import EvaluationResult, VersionStamp
from application_creator.core.trace import Span
from application_creator.evaluation.fakes import FILL, foundation_files
from application_creator.evaluation.inline import InlineChecker, InlineExecutor, run_inline
from application_creator.runner.forge import CiState

__all__ = [
    "FakeForge",
    "InlineChecker",
    "InlineExecutor",
    "RecordingTelemetry",
    "evals_files",
    "foundation_files",
    "make_origin",
    "make_repo",
    "run_command",
    "write_ai_foundation",
    "write_foundation",
]


def make_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    (path / "README.md").write_text("# 試し\n")
    ident = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    for args in (["init", "-q", "-b", "main"], [*ident, "add", "-A"], [*ident, "commit", "-q", "-m", "init"]):
        subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)
    return path


def run_command(command: str, cwd: Path, env: dict[str, str] | None = None) -> tuple[int, str]:
    return run_inline(command, cwd, env=env)


def make_origin(path: Path, files: dict[str, str]) -> tuple[Path, Path]:
    """GitHub の代わりの裸のリポジトリ（origin）と、その clone（ランナーが使う手元のリポジトリ）。"""
    seed = path / "seed"
    seed.mkdir(parents=True)
    for rel, text in files.items():
        (seed / rel).parent.mkdir(parents=True, exist_ok=True)
        (seed / rel).write_text(text)
    ident = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    for args in (["init", "-q", "-b", "main"], [*ident, "add", "-A"], [*ident, "commit", "-q", "-m", "init"]):
        subprocess.run(["git", *args], cwd=seed, check=True, capture_output=True)
    origin = path / "origin.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(origin)], check=True)
    repo = path / "repo"
    subprocess.run(["git", "clone", "-q", str(origin), str(repo)], check=True)
    return origin, repo


class FakeForge(LocalForge):
    """GitHub の代わり（adapters.local_forge.LocalForge）。CI は push されたコミットで ci_command を本当に動かす。

    テストのために、CI が「動いている途中」「ワークフローがまだ無い」と答える回数を決められる。
    """

    def __init__(self, origin: Path, ci_command: str) -> None:
        super().__init__(
            origin, lambda sha, checkout: run_command(ci_command, checkout, {"PR_BODY": self.body_of(sha)})
        )
        self.ci_command = ci_command
        self.pending_polls = 1  # CI は最初の 1 回は「動いている途中」と答える
        self.missing_polls = 0  # push のあと、この回数だけ「ワークフローがまだ無い」と答える
        self.missing_seen = 0

    def body_of(self, sha: str) -> str:
        """そのコミットを先端に持つ、開いている PR の本文（CI の PR_BODY。GitHub の pull_request の出来事と同じ）。"""
        for pr in self.prs.values():
            if pr["merged"] or pr.get("closed"):
                continue
            head = subprocess.run(
                ["git", "rev-parse", f"refs/heads/{pr['branch']}"],
                cwd=self.origin,
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
            if head == sha:
                return str(pr["body"])
        return ""

    def ci_status(self, sha: str) -> tuple[CiState, str]:
        if self.missing_polls > 0:
            self.missing_polls -= 1
            self.missing_seen += 1
            return "missing", ""
        if self.pending_polls > 0:
            self.pending_polls -= 1
            return "pending", ""
        if sha not in self._ci:
            self.run_ci(sha)
            self.pending_polls = 1
        return super().ci_status(sha)


def write_foundation(root: Path, test_command: str = "true") -> None:
    for rel, text in foundation_files(test_command).items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


EVAL_SUITE_SAMPLE = {
    "name": "sample",
    "version": 1,
    "cases": [{"id": "c1", "input": "こんにちは", "expected": "挨拶"}],
}


def evals_files() -> dict[str, str]:
    """AI を使うプロダクトの評価の土台（M16）の、検査に通る形。問題のセットと基準は小さな作り物。"""
    suite = json.dumps(EVAL_SUITE_SAMPLE, ensure_ascii=False)
    baseline = {
        "suite_version": 1,
        "suite_sha256": hashlib.sha256(suite.encode("utf-8")).hexdigest(),
        "tolerance": 0.05,
        "models": {"stub": {"exact_match": 1.0}},
    }
    return {
        EVAL_SUITE: suite,
        EVAL_BASELINE: json.dumps(baseline),
        EVALS_COMPARE: evals_compare_script(),
        EVALS_WORKFLOW: evals_template().replace(FILL, "# 道具を入れた"),
    }


def write_ai_foundation(root: Path, test_command: str = "true", eval_command: str = "true") -> None:
    write_foundation(root, test_command)
    project = json.loads((root / PROJECT_FILE).read_text(encoding="utf-8"))
    project |= {"uses_ai": True, "eval_command": eval_command}
    files = {**evals_files(), PROJECT_FILE: json.dumps(project)}
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


class RecordingTelemetry:
    """観測に送るはずのものを覚えておく（core.telemetry.TelemetrySink の作り物）。"""

    def __init__(self) -> None:
        self.spans: list[tuple[Span, VersionStamp, list[EvaluationResult]]] = []
        self.waits: list[tuple[str, float, VersionStamp]] = []
        self.merged: list[tuple[int, VersionStamp]] = []
        self.events: list[tuple[str, dict[str, str | int | float | bool]]] = []
        self.ci: list[tuple[float, str, VersionStamp]] = []
        self.human: list[tuple[str, VersionStamp]] = []
        self.lead_times: list[tuple[float, str]] = []
        self.memory: list[tuple[str, float]] = []
        self.disk: list[tuple[str, float]] = []

    def span(self, span: Span, stamp: VersionStamp, evaluations: Sequence[EvaluationResult] = ()) -> None:
        self.spans.append((span, stamp, list(evaluations)))

    def wait(self, kind: str, seconds: float, stamp: VersionStamp) -> None:
        self.waits.append((kind, seconds, stamp))

    def merged_after(self, attempts: int, stamp: VersionStamp) -> None:
        self.merged.append((attempts, stamp))

    def event(
        self, name: str, attributes: dict[str, str | int | float | bool], stamp: VersionStamp | None = None
    ) -> None:
        self.events.append((name, dict(attributes)))

    def ci_waited(self, seconds: float, result: str, stamp: VersionStamp) -> None:
        self.ci.append((seconds, result, stamp))

    def stopped_for_human(self, kind: str, stamp: VersionStamp) -> None:
        self.human.append((kind, stamp))

    def issue_lead_time(self, seconds: float, kind: str, stamp: VersionStamp) -> None:
        self.lead_times.append((seconds, kind))

    def container_memory(self, peak_mb: float, role: str, stamp: VersionStamp) -> None:
        self.memory.append((role, peak_mb))

    def disk_free(self, location: str, free_mb: float, stamp: VersionStamp) -> None:
        self.disk.append((location, free_mb))
