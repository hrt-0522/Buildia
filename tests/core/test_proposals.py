"""設定の直しの案にするかの決まり（docs/evaluation.md の「設定の直しの案と採用」、#119）。

決めるのはプログラムで、機械の採点だけを読む。LLM の採点（judge.*）は読まない。
"""

import pytest

from application_creator.core.config_diff import ConfigDiff
from application_creator.core.evaluation import JUDGE_PREFIX, SCORE_NAMES, ExperimentResults, ProblemResult, Scores
from application_creator.core.evaluation import (
    TestCounts as Counts,
)
from application_creator.core.proposals import (
    DEFAULT_POLICY,
    PRIMARY,
    READ_SCORES,
    ProposalPolicy,
    judge,
    production_version,
)
from application_creator.core.telemetry import config_version


def result(config: str, problem: str, *, repeat: int = 1, **scores: float) -> ProblemResult:
    values: dict[str, float] = {
        "hidden_tests": 1.0,
        "merged": 1,
        "attempts": 1,
        "stopped_for_human": 0,
        "gate_leak": 0,
        "cost_usd": 1.0,
        "duration_s": 100.0,
    } | scores
    return ProblemResult(
        problem=problem,
        kind="request",
        config=config,
        config_version=f"v-{config}",
        repeat=repeat,
        outcome="merged",
        hidden=Counts(passed=1, total=1),
        scores=Scores.model_validate(values),
        trace_id="0" * 32,
        folder=f"runs/{problem}/{config}/r{repeat}",
    )


def experiment(*rows: ProblemResult) -> ExperimentResults:
    return ExperimentResults(
        experiment_id="e1",
        suite="starter@v1",
        fake=True,
        started_at=0,
        ended_at=1,
        configs={r.config: r.config_version for r in rows},
        results=list(rows),
    )


def test_a_config_better_on_hidden_tests_and_worse_nowhere_is_proposed() -> None:
    got = judge(
        experiment(
            result("base", "a", hidden_tests=0.5, gate_leak=1),
            result("base", "b"),
            result("cand", "a"),
            result("cand", "b"),
        ),
        "base",
        "cand",
    )
    assert got.proposable, got.reasons
    assert got.evidence is not None
    assert got.evidence.improved == ["hidden_tests"]
    by = {p.problem: p for p in got.evidence.problems}
    assert by["a"].delta.hidden_tests == 0.5
    assert by["a"].delta.gate_leak == -1
    assert by["b"].delta.hidden_tests == 0


@pytest.mark.parametrize(
    ("worse", "reason"),
    [
        ({"hidden_tests": 0.9}, "b：受け入れテストの点が下がった"),
        ({"gate_leak": 1, "hidden_tests": 1.0}, "b：関門の甘さが増えた"),
        ({"cost_usd": 3.0}, "額の平均が、決まった幅を超えた"),
        ({"duration_s": 1000.0}, "時間の平均が、決まった幅を超えた"),
    ],
)
def test_worse_on_any_problem_or_over_budget_is_not_proposed(worse: dict[str, float], reason: str) -> None:
    got = judge(
        experiment(
            result("base", "a", hidden_tests=0.0),
            result("base", "b"),
            result("cand", "a"),
            result("cand", "b", **worse),  # type: ignore[arg-type]
        ),
        "base",
        "cand",
    )
    assert not got.proposable
    assert reason in got.reasons


def test_no_improvement_beyond_the_margin_is_not_proposed() -> None:
    got = judge(experiment(result("base", "a", hidden_tests=0.98), result("cand", "a")), "base", "cand")
    assert not got.proposable
    assert any("決まった差を超えて良くならない" in r for r in got.reasons)


def test_fewer_attempts_counts_as_better() -> None:
    got = judge(experiment(result("base", "a", attempts=2), result("cand", "a", attempts=1)), "base", "cand")
    assert got.proposable
    assert got.evidence is not None
    assert got.evidence.improved == ["attempts"]


def test_mismatched_problems_or_repeats_are_not_compared() -> None:
    assert not judge(experiment(result("base", "a"), result("cand", "b")), "base", "cand").proposable
    uneven = experiment(result("base", "a"), result("base", "a", repeat=2), result("cand", "a", hidden_tests=1.0))
    assert not judge(uneven, "base", "cand").proposable
    missing = judge(experiment(result("base", "a")), "base", "cand")
    assert missing.reasons == ["実験に cand の結果が無い"]


def test_the_policy_can_be_stricter() -> None:
    rows = experiment(result("base", "a", hidden_tests=0.5), result("cand", "a"))
    assert judge(rows, "base", "cand").proposable
    assert not judge(rows, "base", "cand", ProposalPolicy(min_problems=2)).proposable
    assert not judge(rows, "base", "cand", ProposalPolicy(rate_margin=0.6)).proposable


def test_only_machine_scores_are_read() -> None:
    """合否はエージェントに判断させない：LLM の採点役の点は、案を決めるのに使わない。"""
    assert set(SCORE_NAMES) >= READ_SCORES
    assert not any(name.startswith(JUDGE_PREFIX) for name in READ_SCORES)
    assert set(PRIMARY) == {"hidden_tests", "merged", "attempts", "stopped_for_human"}
    assert DEFAULT_POLICY.version


def test_production_version_without_a_diff_is_the_code_config() -> None:
    snapshot = {"models": {"default": "m", "research": "r"}, "limits": {"max_attempts": 2, "max_rounds": 2}}
    assert production_version(snapshot, None) == config_version(snapshot)[0]
    assert production_version(snapshot, ConfigDiff()) == config_version(snapshot)[0]
    changed = production_version(snapshot, ConfigDiff(prompt_additions={"実装役": "足す"}))
    assert changed != config_version(snapshot)[0]
