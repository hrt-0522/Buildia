"""評価の実験の記録（results.json）と、人の採点（ratings.json）の読み書き（docs/evaluation.md、#117）。"""

import json
from pathlib import Path

import pytest

from application_creator.adapters import experiments
from application_creator.core.evaluation import (
    ExperimentResults,
    HumanRating,
    HumanScores,
    JudgeReport,
    JudgeScore,
    ProblemResult,
    Ratings,
    Scores,
    TestCounts,
)


def judged(a: int, b: int, c: int) -> JudgeReport:
    return JudgeReport(
        requirements_fit=JudgeScore(score=a, reason="要求のとおり"),
        readability=JudgeScore(score=b, reason="読みやすい"),
        design_consistency=JudgeScore(score=c, reason="設計書と合う"),
    )


def result(problem: str, config: str, judge: JudgeReport | None, repeat: int = 1) -> ProblemResult:
    merged = judge is not None
    return ProblemResult(
        problem=problem,
        kind="request",
        config=config,
        config_version=f"v-{config}",
        repeat=repeat,
        outcome="merged" if merged else "stuck",
        hidden=TestCounts(passed=1, total=1),
        scores=Scores(
            hidden_tests=1.0 if merged else 0.0,
            merged=int(merged),
            attempts=1,
            stopped_for_human=0,
            gate_leak=0,
            cost_usd=0.0,
            duration_s=1.0,
        ),
        trace_id="0" * 32,
        folder=f"runs/{problem}/{config}/r{repeat}",
        judge=judge,
    )


def save(root: Path, experiment_id: str, results: list[ProblemResult], started: float = 1.0) -> ExperimentResults:
    out = ExperimentResults(
        experiment_id=experiment_id,
        suite="starter@v1",
        fake=True,
        started_at=started,
        ended_at=started + 1,
        configs={r.config: r.config_version for r in results},
        results=results,
    )
    folder = root / "experiments" / experiment_id
    folder.mkdir(parents=True)
    (folder / "results.json").write_text(out.model_dump_json(), encoding="utf-8")
    return out


def rating(problem: str, config: str, a: int, b: int, c: int) -> HumanRating:
    return HumanRating(
        problem=problem,
        config=config,
        repeat=1,
        scores=HumanScores(requirements_fit=a, readability=b, design_consistency=c),
        rated_at=10.0,
    )


def test_experiments_are_listed_newest_first_and_broken_ones_are_skipped(tmp_path: Path) -> None:
    save(tmp_path, "e1", [result("p", "a", judged(3, 3, 3))], started=1.0)
    save(tmp_path, "e2", [result("p", "a", None)], started=2.0)
    (tmp_path / "experiments" / "broken").mkdir()
    (tmp_path / "experiments" / "broken" / "results.json").write_text("{", encoding="utf-8")
    (tmp_path / "experiments" / "running").mkdir()  # まだ results.json が無い
    assert [e.experiment_id for e in experiments.listed(tmp_path)] == ["e2", "e1"]
    assert experiments.listed(tmp_path / "nothing") == []
    assert experiments.load(tmp_path, "e1") is not None
    assert experiments.load(tmp_path, "missing") is None


def test_a_rating_is_saved_atomically_and_replaces_the_same_run(tmp_path: Path) -> None:
    save(tmp_path, "e1", [result("p", "a", judged(3, 3, 3)), result("q", "a", None)])
    experiments.rate(tmp_path, "e1", rating("p", "a", 2, 2, 2))
    experiments.rate(tmp_path, "e1", rating("q", "a", 1, 1, 1))
    experiments.rate(tmp_path, "e1", rating("p", "a", 4, 4, 4))  # 付け直し
    path = tmp_path / "experiments" / "e1" / experiments.RATINGS_FILE
    saved = Ratings.model_validate_json(path.read_text(encoding="utf-8"))
    assert [(r.problem, r.scores.readability) for r in saved.ratings] == [("p", 4), ("q", 1)]
    assert experiments.ratings(tmp_path, "e1") == saved.ratings
    # 書きかけのファイルを残さない（一時ファイルに書いてから置き換える）
    assert {p.name for p in path.parent.iterdir()} == {"results.json", experiments.RATINGS_FILE}


def test_a_rating_for_an_unknown_run_is_refused(tmp_path: Path) -> None:
    save(tmp_path, "e1", [result("p", "a", judged(3, 3, 3))])
    with pytest.raises(experiments.UnknownRun):
        experiments.rate(tmp_path, "e1", rating("other", "a", 3, 3, 3))
    with pytest.raises(experiments.UnknownRun):
        experiments.rate(tmp_path, "missing", rating("p", "a", 3, 3, 3))
    assert experiments.ratings(tmp_path, "e1") == []


def test_a_broken_ratings_file_reads_as_empty(tmp_path: Path) -> None:
    save(tmp_path, "e1", [result("p", "a", judged(3, 3, 3))])
    (tmp_path / "experiments" / "e1" / experiments.RATINGS_FILE).write_text(json.dumps({"x": 1}), encoding="utf-8")
    assert experiments.ratings(tmp_path, "e1") == []


def test_agreement_pairs_judge_and_human_scores_of_the_same_run(tmp_path: Path) -> None:
    runs = [result(f"p{i}", "a", judged(i, i, i)) for i in range(1, 6)]
    save(tmp_path, "e1", [*runs, result("x", "a", None)])
    assert experiments.agreement(tmp_path).rated == 0
    for i in range(1, 5):
        experiments.rate(tmp_path, "e1", rating(f"p{i}", "a", i, i, i))
    experiments.rate(tmp_path, "e1", rating("x", "a", 3, 3, 3))  # LLM の点が無い回は数えない
    got = experiments.agreement(tmp_path)
    assert (got.rated, got.pairs, got.status) == (4, 12, "unverified")
    experiments.rate(tmp_path, "e1", rating("p5", "a", 5, 5, 5))
    got = experiments.agreement(tmp_path)
    assert (got.rated, got.status) == (5, "verified")
    assert got.kappa == pytest.approx(1.0)
