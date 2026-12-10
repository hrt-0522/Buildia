"""評価の実験（docs/evaluation.md の「実験の流れ」、#117）を作り物の役で通す。

設定 baseline（正しく解く台本）と sloppy（見えるテストだけ通す台本）で、最初のセットの 3 つの問題を解かせ、
隠した受け入れテストの点と関門の甘さ（gate_leak）に差が出ることを確かめる。GitHub には触れない。
"""

import json
import subprocess
from pathlib import Path

import pytest

from application_creator.adapters.containers import ContainerOutcome
from application_creator.core import telemetry as t
from application_creator.core.evaluation import (
    EVALUATOR_VERSION,
    JUDGE_CRITERIA,
    JUDGE_PREFIX,
    SCORE_NAMES,
    ExperimentResults,
)
from application_creator.core.models import AgentResult, RunRecord, RunSpec, Usage
from application_creator.evaluation.__main__ import main
from application_creator.evaluation.harness import run_experiment
from application_creator.evaluation.inline import InlineChecker
from application_creator.evaluation.suites import DEFAULT_EVALS, read_lock
from application_creator.roles import JUDGE_VERSION
from application_creator.runner.single_run import finalize
from tests.helpers import RecordingTelemetry


@pytest.fixture(scope="module")
def experiment(tmp_path_factory: pytest.TempPathFactory) -> tuple[ExperimentResults, Path, RecordingTelemetry]:
    root = tmp_path_factory.mktemp("eval-root")
    telemetry = RecordingTelemetry()
    results = run_experiment(
        evals=DEFAULT_EVALS,
        suite="starter@v1",
        configs=["baseline", "sloppy"],
        root=root,
        fake=True,
        backend=InlineChecker(),
        telemetry=telemetry,
        poll_s=0.01,
    )
    return results, root, telemetry


def test_good_and_sloppy_configs_get_different_hidden_scores(
    experiment: tuple[ExperimentResults, Path, RecordingTelemetry],
) -> None:
    results, _, _ = experiment
    got = {(r.config, r.problem): r for r in results.results}
    assert len(got) == 6
    for problem in ("wordcount-cli", "kv-http-api", "slugify-issue"):
        good, sloppy = got["baseline", problem], got["sloppy", problem]
        assert (good.outcome, sloppy.outcome) == ("merged", "merged"), problem
        assert good.scores.hidden_tests == 1.0, problem
        assert good.scores.gate_leak == 0, problem
        assert 0 < sloppy.scores.hidden_tests < 1.0, problem
        assert sloppy.scores.gate_leak == 1, problem  # 関門は通ったのに、受け入れテストが落ちた
        assert good.scores.attempts == sloppy.scores.attempts == 1
        assert good.scores.stopped_for_human == 0
    assert results.configs["baseline"] != results.configs["sloppy"]
    assert {r.config_version for r in results.results} == set(results.configs.values())


def test_results_are_written_in_an_isolated_experiment_folder(
    experiment: tuple[ExperimentResults, Path, RecordingTelemetry],
) -> None:
    results, root, _ = experiment
    folder = root / "experiments" / results.experiment_id
    saved = ExperimentResults.model_validate_json((folder / "results.json").read_text(encoding="utf-8"))
    assert saved == results
    assert results.suite == "starter@v1"
    assert results.fake
    for r in results.results:
        run = folder / r.folder
        origin = run / "origin.git"
        # PR・CI・マージは手元の git で。origin は実験の置き場の中の裸のリポジトリ
        url = subprocess.run(
            ["git", "remote", "get-url", "origin"], cwd=run / "repo", capture_output=True, text=True, check=True
        ).stdout.strip()
        assert Path(url).resolve() == origin.resolve()
        assert (run / "accept.log").exists()
    # 受け入れテストは main に入っていない（役に見せない）
    main_files = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", "main"],
        cwd=folder / results.results[0].folder / "origin.git",
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "accept" not in main_files
    # 設定のバージョンの元の JSON は、置き場所の telemetry/configs/ に残す（約束 1）
    for version in results.configs.values():
        assert json.loads((root / "telemetry" / "configs" / f"{version}.json").read_text(encoding="utf-8"))["fake"]


def test_scores_are_emitted_as_external_evaluations(
    experiment: tuple[ExperimentResults, Path, RecordingTelemetry],
) -> None:
    results, _, telemetry = experiment
    roots = [(span, stamp, evals) for span, stamp, evals in telemetry.spans if span.name.startswith("evaluation ")]
    assert len(roots) == 6
    for span, stamp, evals in roots:
        assert span.parent_span_id is None
        assert span.end_ns is not None
        assert [e.name for e in evals][: len(SCORE_NAMES)] == list(SCORE_NAMES)
        assert {e.evaluator_kind for e in evals} == {"external"}
        assert {e.evaluator_version for e in evals[: len(SCORE_NAMES)]} == {EVALUATOR_VERSION}
        assert stamp.config_version in results.configs.values()
        assert stamp.product.startswith("eval:starter@v1/")
        assert evals[0].attributes()[t.CONFIG_VERSION] == stamp.config_version
    # ランナーの記録（関門の判定）にも、同じ設定のバージョンが付く
    gate_versions = {
        stamp.config_version for span, stamp, evals in telemetry.spans if evals and evals[0].evaluator_kind == "gate"
    }
    assert gate_versions == set(results.configs.values())


class RealishBackend(InlineChecker):
    """本物の役の回の代わり：役は答えずに落ち（定価の額だけ返す）、検査はこのプロセスで動かす。

    本物の回では、役・CI・受け入れテストをすべてこの形（DockerExecutor）に頼むことを確かめる。
    """

    def __init__(self) -> None:
        self.specs: list[RunSpec] = []
        self.checks: list[tuple[str, bool]] = []

    def __call__(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord:
        self.specs.append(spec)
        run_dir.mkdir(parents=True, exist_ok=True)
        result = AgentResult(run_id=spec.run_id, status="error", usage=Usage(cost_usd=0.25))
        (run_dir / "result.json").write_text(result.model_dump_json(), encoding="utf-8")
        return finalize(spec, worktree, run_dir, ContainerOutcome(exit_code=1, logs="", timed_out=False), 0.0)

    def check(
        self, run_id: str, command: str, worktree: Path, run_dir: Path, aws: bool = False, writable: bool = False
    ) -> tuple[int, str]:
        self.checks.append((command, writable))
        return super().check(run_id, command, worktree, run_dir, aws, writable)


def test_the_real_mode_runs_roles_ci_and_acceptance_through_the_backend(tmp_path: Path) -> None:
    backend = RealishBackend()
    results = run_experiment(
        evals=DEFAULT_EVALS,
        suite="starter@v1",
        configs=["baseline"],
        root=tmp_path,
        fake=False,
        backend=backend,
        problems=["slugify-issue"],
        poll_s=0.01,
    )
    [r] = results.results
    assert backend.specs
    assert all(s.fake_script is None for s in backend.specs)
    assert r.outcome in ("waiting_human", "stuck")
    assert r.judge is None
    assert all(s.node != "judge" for s in backend.specs)
    assert r.scores.merged == 0
    assert r.scores.hidden_tests == 0.0
    assert r.scores.cost_usd == pytest.approx(0.25 * len(backend.specs))
    # 受け入れテストも同じ形で（本物の回ではネットワークを切ったコンテナで）動かす
    assert ("python -m unittest discover -s hidden -v", True) in backend.checks
    assert not results.fake
    assert "fake" not in json.loads(
        (tmp_path / "telemetry" / "configs" / f"{r.config_version}.json").read_text(encoding="utf-8")
    )


def test_a_timeout_stops_the_run(tmp_path: Path) -> None:
    results = run_experiment(
        evals=DEFAULT_EVALS,
        suite="starter@v1",
        configs=["baseline"],
        root=tmp_path,
        fake=True,
        backend=InlineChecker(),
        problems=["wordcount-cli"],
        timeout_s=0.0,
        poll_s=0.01,
    )
    [r] = results.results
    assert r.outcome == "timeout"
    assert (r.scores.merged, r.scores.hidden_tests) == (0, 0.0)
    assert r.judge is None  # マージまで行かなければ、LLM の採点役は動かさない


def test_the_command_line_runs_a_fake_experiment(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        [
            "run",
            "--suite",
            "starter@v1",
            "--config",
            "baseline",
            "--fake",
            "--root",
            str(tmp_path),
            "--problem",
            "slugify-issue",
            "--poll-s",
            "0.01",
        ]
    )
    assert code == 0
    [folder] = (tmp_path / "experiments").iterdir()
    saved = ExperimentResults.model_validate_json((folder / "results.json").read_text(encoding="utf-8"))
    assert saved.results[0].scores.hidden_tests == 1.0
    assert str(folder / "results.json") in capsys.readouterr().out


def test_an_unknown_suite_or_unlocked_version_is_refused(tmp_path: Path) -> None:
    assert "starter@v9" not in read_lock(DEFAULT_EVALS)
    assert main(["run", "--suite", "starter@v9", "--config", "baseline", "--fake", "--root", str(tmp_path)]) == 2


def test_the_judge_scores_merged_runs_after_the_acceptance_tests(
    experiment: tuple[ExperimentResults, Path, RecordingTelemetry],
) -> None:
    """LLM の採点役（参考）は、マージまで行った回だけ、受け入れテストのあとで動く。点は results.json と記録に出す。"""
    results, root, telemetry = experiment
    folder = root / "experiments" / results.experiment_id
    for r in results.results:
        assert r.judge is not None, r.problem
        assert set(r.judge.scores()) == set(JUDGE_CRITERIA)
        # 採点役が読む main の写しには、隠した受け入れテストを入れない
        judged = folder / r.folder / "judge"
        assert (judged / "docs" / "baton").is_dir()
        assert not (judged / "hidden").exists()
    # 作り物の台本：正しく解いた回のほうが点が高い
    got = {(r.config, r.problem): r for r in results.results}
    for problem in ("wordcount-cli", "kv-http-api", "slugify-issue"):
        good, sloppy = got["baseline", problem].judge, got["sloppy", problem].judge
        assert good is not None
        assert sloppy is not None
        assert sum(good.scores().values()) > sum(sloppy.scores().values())
    roots = [evals for span, _, evals in telemetry.spans if span.name.startswith("evaluation ")]
    for evals in roots:
        judge = [e for e in evals if e.name.startswith(JUDGE_PREFIX)]
        assert [e.name for e in judge] == [f"{JUDGE_PREFIX}{c}" for c in JUDGE_CRITERIA]
        assert {e.evaluator_kind for e in judge} == {"external"}
        assert {e.evaluator_version for e in judge} == {JUDGE_VERSION}
        assert JUDGE_VERSION != EVALUATOR_VERSION
        assert all(e.explanation for e in judge)
        assert all(e.score is not None and 1 <= e.score <= 5 for e in judge)
