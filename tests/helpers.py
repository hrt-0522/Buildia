"""テストだけで使う道具。"""

import json
import os
import subprocess
import time
from collections.abc import Sequence
from pathlib import Path

from application_creator.adapters.containers import ContainerOutcome
from application_creator.agent.__main__ import run as agent_run
from application_creator.core import layout
from application_creator.core.errors import MergeRefusedError
from application_creator.core.feature import (
    COLLECTOR_FILE,
    CONTRACTS_WORKFLOW,
    DEPENDABOT_FILE,
    PROJECT_FILE,
    SIGNALS_WORKFLOW,
    SLO_WORKFLOW,
    collector_template,
    contracts_template,
    signals_template,
    slo_workflow,
)
from application_creator.core.models import RunRecord, RunSpec
from application_creator.core.telemetry import EvaluationResult, VersionStamp
from application_creator.core.trace import Span
from application_creator.runner.forge import CiState
from application_creator.runner.single_run import finalize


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


def run_command(command: str, cwd: Path) -> tuple[int, str]:
    # 本物のゲートは作業ツリーを読み取り専用で動かすので、ここでも何も書き残さない（__pycache__ など）
    env = os.environ | {"PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run(["bash", "-c", command], cwd=cwd, capture_output=True, text=True, check=False, env=env)
    return done.returncode, done.stdout + done.stderr


class InlineChecker(InlineExecutor):
    """テストのゲート（tests_must_fail）も、このプロセスの中で動かす。"""

    def check(
        self, run_id: str, command: str, worktree: Path, run_dir: Path, aws: bool = False, writable: bool = False
    ) -> tuple[int, str]:
        run_dir.mkdir(parents=True, exist_ok=True)
        code, log = run_command(command, worktree)
        (run_dir / "check.log").write_text(log, encoding="utf-8")
        return code, log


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


class FakeForge:
    """GitHub の代わり。push は裸のリポジトリへ、CI は push されたコミットで ci_command を本当に動かす。"""

    def __init__(self, origin: Path, ci_command: str) -> None:
        self.origin = origin
        self.ci_command = ci_command
        self.issues: dict[int, dict[str, object]] = {}
        self.prs: dict[int, dict[str, object]] = {}
        self.ci_runs: list[str] = []
        self._ci: dict[str, tuple[bool, str]] = {}
        self.pending_polls = 1  # CI は最初の 1 回は「動いている途中」と答える
        self.missing_polls = 0  # push のあと、この回数だけ「ワークフローがまだ無い」と答える
        self.missing_seen = 0
        self.merged_at: dict[int, float] = {}

    def push(self, worktree: Path, branch: str) -> str:
        subprocess.run(
            ["git", "push", "-q", "--force", str(self.origin), f"HEAD:refs/heads/{branch}"], cwd=worktree, check=True
        )
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=worktree, capture_output=True, text=True, check=True
        ).stdout.strip()

    def fetch(self, repo: Path) -> None:
        subprocess.run(["git", "fetch", "-q", "origin"], cwd=repo, check=True)

    def ensure_issue(self, title: str, body: str) -> int:
        for n, issue in self.issues.items():
            if issue["title"] == title:
                return n
        n = len(self.issues) + len(self.prs) + 1
        self.issues[n] = {"title": title, "body": body, "comments": [], "open": True}
        return n

    def comment(self, issue: int, body: str) -> None:
        comments = self.issues[issue]["comments"]
        assert isinstance(comments, list)
        comments.append(body)

    def ensure_pr(self, branch: str, title: str, body: str, base: str = "main") -> int:
        for n, pr in self.prs.items():
            if pr["branch"] == branch and not pr["merged"]:
                return n
        n = len(self.issues) + len(self.prs) + 1
        self.prs[n] = {"branch": branch, "title": title, "body": body, "merged": False, "base": base}
        return n

    def set_pr_base(self, pr: int, base: str) -> None:
        self.prs[pr]["base"] = base

    def ci_status(self, sha: str) -> tuple[CiState, str]:
        if self.missing_polls > 0:
            self.missing_polls -= 1
            self.missing_seen += 1
            return "missing", ""
        if self.pending_polls > 0:
            self.pending_polls -= 1
            return "pending", ""
        if sha not in self._ci:
            self.ci_runs.append(sha)
            checkout = self.origin.parent / f"ci-{sha[:8]}-{len(self.ci_runs)}"
            subprocess.run(["git", "clone", "-q", str(self.origin), str(checkout)], check=True)
            subprocess.run(["git", "checkout", "-q", sha], cwd=checkout, check=True)
            code, log = run_command(self.ci_command, checkout)
            self._ci[sha] = (code == 0, log)
            self.pending_polls = 1
        ok, log = self._ci[sha]
        return ("success" if ok else "failure"), log

    def merge(self, pr: int, sha: str) -> None:
        """CI の合格を確かめてから、そのコミットを指定して squash マージする（基本設計書 10.2 節）。"""
        info = self.prs[pr]
        if info["base"] != "main":
            raise MergeRefusedError(f"PR のベースが main ではない（{info['base']}）")
        branch = str(info["branch"])
        head = subprocess.run(
            ["git", "rev-parse", branch], cwd=self.origin, capture_output=True, text=True, check=True
        ).stdout.strip()
        if head != sha:
            raise MergeRefusedError("PR の先端が、確かめたコミットと違う")
        if not self._ci.get(sha, (False, ""))[0]:
            raise MergeRefusedError("CI が合格していない")
        work = self.origin.parent / f"merge-{pr}"
        subprocess.run(["git", "clone", "-q", str(self.origin), str(work)], check=True)
        ident = ["-c", "user.name=application-creator", "-c", "user.email=application-creator@localhost"]
        # main が進んでいると 3 方向のマージになり、名前の無い機械（CI）では git が名前を求める
        subprocess.run(["git", *ident, "merge", "-q", "--squash", sha], cwd=work, check=True, capture_output=True)
        subprocess.run(["git", *ident, "commit", "-q", "-m", str(info["title"])], cwd=work, check=True)
        subprocess.run(["git", "push", "-q", "origin", "main"], cwd=work, check=True)
        info["merged"] = True
        self.merged_at[pr] = time.time()

    def close_issue(self, issue: int, body: str) -> None:
        self.comment(issue, body)
        self.issues[issue]["open"] = False

    def signals(self) -> list[dict[str, object]]:
        return []

    def run_log(self, run_id: int) -> str:
        return ""

    def add_label(self, issue: int, label: str) -> None:
        pass

    def dependabot_prs(self) -> list[dict[str, object]]:
        return []

    def close_pr(self, pr: int, body: str) -> None:
        pass


def foundation_files(test_command: str = "true", contract_command: str = "true") -> dict[str, str]:
    """土台役が作るもの（project.json、定期のシグナルと約束の検査のワークフロー、Collector の設定、
    Dependabot の設定）の、検査に通る形。"""
    project = {
        "test_command": test_command,
        "e2e_command": test_command,
        "bench_command": "true",
        "contract_command": contract_command,
    }
    return {
        PROJECT_FILE: json.dumps(project),
        SIGNALS_WORKFLOW: signals_template().replace("# BATON_FILL", "# 道具を入れた"),
        CONTRACTS_WORKFLOW: contracts_template().replace("# BATON_FILL", "# 道具を入れた"),
        COLLECTOR_FILE: collector_template(),
        SLO_WORKFLOW: slo_workflow(),
        DEPENDABOT_FILE: "version: 2\nupdates:\n  - package-ecosystem: pip\n    directory: /\n"
        "    schedule:\n      interval: weekly\n",
    }


def write_foundation(root: Path, test_command: str = "true") -> None:
    for rel, text in foundation_files(test_command).items():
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
