"""外からの採点の決まった手順（docs/evaluation.md、#117）：設定の差分と設定のバージョン、テストの数の読み方、点。"""

from fractions import Fraction

import pytest
from pydantic import ValidationError

from application_creator.core.config_diff import ConfigDiff, Limits, apply_diff
from application_creator.core.evaluation import (
    JUDGE_CRITERIA,
    JUDGE_SCHEMA,
    MIN_KAPPA,
    EvalConfig,
    HumanScores,
    JudgeReport,
    JudgeScore,
    Problem,
    TestCounts,
    agreement,
    count_tests,
    hidden_counts,
    junit_counts,
    quadratic_kappa,
    score,
    within_one,
)
from application_creator.core.telemetry import config_version
from application_creator.roles import config_snapshot


def test_an_empty_diff_is_the_production_config_version() -> None:
    snapshot = config_snapshot()
    assert config_version(apply_diff(snapshot, ConfigDiff()))[0] == config_version(snapshot)[0]


@pytest.mark.parametrize(
    "diff",
    [
        ConfigDiff(models={"default": "claude-sonnet-5-5"}),
        ConfigDiff(limits=Limits(max_attempts=3)),
        ConfigDiff(prompt_additions={"実装役": "小さく直す。"}),
    ],
)
def test_every_override_changes_the_config_version(diff: ConfigDiff) -> None:
    snapshot = config_snapshot()
    assert config_version(apply_diff(snapshot, diff))[0] != config_version(snapshot)[0]
    assert config_snapshot() == snapshot  # 元の設定は変えない


def test_the_fake_script_is_part_of_the_version() -> None:
    snapshot = config_snapshot()
    correct = config_version(apply_diff(snapshot, ConfigDiff(), "correct"))[0]
    sloppy = config_version(apply_diff(snapshot, ConfigDiff(), "sloppy"))[0]
    assert len({correct, sloppy, config_version(snapshot)[0]}) == 3


def test_configs_and_problems_reject_unknown_keys() -> None:
    with pytest.raises(ValidationError):
        EvalConfig.model_validate({"name": "x", "diff": {"tools": []}})
    with pytest.raises(ValidationError):
        Problem.model_validate(
            {"name": "Bad Name", "kind": "request", "title": "t", "test_command": "t", "accept_command": "a"}
        )


def test_unittest_and_pytest_summaries_are_counted() -> None:
    assert count_tests("....\nRan 6 tests in 0.5s\n\nFAILED (failures=2, errors=1)\n") == TestCounts(passed=3, total=6)
    assert count_tests("Ran 5 tests in 0.1s\n\nOK\n") == TestCounts(passed=5, total=5)
    assert count_tests("===== 3 passed, 1 failed in 0.2s =====") == TestCounts(passed=3, total=4)
    assert count_tests("ImportError: no module") is None


def test_junit_is_read_without_parsing_xml() -> None:
    xml = '<testsuites><testsuite name="a" tests="4" failures="1" errors="0" skipped="1"></testsuite></testsuites>'
    assert junit_counts(xml) == TestCounts(passed=2, total=3)
    assert hidden_counts(1, "", xml) == TestCounts(passed=2, total=3)


def test_unreadable_output_falls_back_to_the_exit_code() -> None:
    assert hidden_counts(0, "nothing", None) == TestCounts(passed=1, total=1)
    assert hidden_counts(2, "Ran 3 tests in 0s\n\nOK\n", None) == TestCounts(passed=0, total=1)


def test_scores() -> None:
    leak = score("merged", TestCounts(passed=3, total=5), attempts=1, cost_usd=0.1234567, duration_s=10.004)
    assert (leak.hidden_tests, leak.merged, leak.gate_leak, leak.stopped_for_human) == (0.6, 1, 1, 0)
    assert (leak.cost_usd, leak.duration_s) == (0.123457, 10.0)
    good = score("merged", TestCounts(passed=5, total=5), attempts=2, cost_usd=0, duration_s=1)
    assert (good.hidden_tests, good.gate_leak, good.attempts) == (1.0, 0, 2)
    human = score("waiting_human", TestCounts(passed=5, total=5), attempts=2, cost_usd=0, duration_s=1)
    assert (human.hidden_tests, human.merged, human.stopped_for_human, human.gate_leak) == (0.0, 0, 1, 0)


# LLM の採点役と人の採点の合い方（docs/evaluation.md の「LLM の採点と人の採点」）


def _pop_kappa(pairs: list[tuple[int, int]]) -> Fraction:
    """2 次の重みのカッパの、別の書き方（母分散と共分散）：2 cov / (var a + var b + (平均の差)^2)。"""
    n = len(pairs)
    ma = Fraction(sum(a for a, _ in pairs), n)
    mb = Fraction(sum(b for _, b in pairs), n)
    zero = Fraction(0)
    cov = sum(((a - ma) * (b - mb) for a, b in pairs), zero) / n
    va = sum(((a - ma) * (a - ma) for a, _ in pairs), zero) / n
    vb = sum(((b - mb) * (b - mb) for _, b in pairs), zero) / n
    return 2 * cov / (va + vb + (ma - mb) * (ma - mb))


def test_quadratic_kappa_known_values() -> None:
    assert quadratic_kappa([(1, 1), (2, 2), (3, 3), (5, 5)]) == pytest.approx(1.0)
    # 正反対：-1
    assert quadratic_kappa([(1, 5), (5, 1)]) == pytest.approx(-1.0)
    # どちらも 1 つの点しか付けていない：決められない
    assert quadratic_kappa([(3, 3), (3, 3)]) is None
    assert quadratic_kappa([]) is None


@pytest.mark.parametrize(
    "pairs",
    [
        [(1, 1), (2, 2), (3, 4), (4, 3), (5, 5)],
        [(1, 2), (2, 2), (3, 3), (4, 5), (5, 5), (2, 1)],
        [(4, 2), (4, 3), (5, 3), (3, 1), (2, 2)],
    ],
)
def test_quadratic_kappa_matches_the_covariance_form(pairs: list[tuple[int, int]]) -> None:
    assert quadratic_kappa(pairs) == pytest.approx(float(_pop_kappa(pairs)))


def test_quadratic_kappa_hand_computed() -> None:
    # (1,2),(2,1),(3,3)：平均はどちらも 2、分散はどちらも 2/3、共分散 1/3 → 2*(1/3)/(4/3) = 0.5
    assert quadratic_kappa([(1, 2), (2, 1), (3, 3)]) == pytest.approx(0.5)


def test_within_one() -> None:
    assert within_one([(1, 2), (3, 5), (4, 4), (5, 1)]) == pytest.approx(0.5)
    assert within_one([]) is None


def _report(a: int, b: int, c: int) -> JudgeReport:
    return JudgeReport(
        requirements_fit=JudgeScore(score=a, reason="r"),
        readability=JudgeScore(score=b, reason="r"),
        design_consistency=JudgeScore(score=c, reason="r"),
    )


def _human(a: int, b: int, c: int) -> HumanScores:
    return HumanScores(requirements_fit=a, readability=b, design_consistency=c)


def test_agreement_needs_five_rated_runs() -> None:
    rated = [(_report(s, s, s), _human(s, s, s)) for s in (1, 2, 3, 4)]
    got = agreement(rated)
    assert got.rated == 4
    assert got.pairs == 12
    assert got.kappa == pytest.approx(1.0)
    assert got.status == "unverified"  # 5 つに足りない
    got = agreement([*rated, (_report(5, 5, 5), _human(5, 5, 5))])
    assert got.status == "verified"
    assert got.within_one == pytest.approx(1.0)


def test_agreement_is_unverified_when_kappa_is_low() -> None:
    rated = [(_report(s, s, s), _human(6 - s, 6 - s, 6 - s)) for s in (1, 2, 3, 4, 5)]
    got = agreement(rated)
    assert got.kappa is not None
    assert got.kappa < MIN_KAPPA
    assert got.status == "unverified"
    assert agreement([]).status == "unverified"


def test_judge_scores_are_between_one_and_five() -> None:
    with pytest.raises(ValidationError):
        JudgeScore(score=6, reason="r")
    with pytest.raises(ValidationError):
        HumanScores(requirements_fit=0, readability=3, design_consistency=3)
    assert set(JUDGE_CRITERIA) == set(JudgeReport.model_fields) == set(HumanScores.model_fields)
    assert JUDGE_SCHEMA["type"] == "object"
    assert _report(1, 2, 3).scores() == {"requirements_fit": 1, "readability": 2, "design_consistency": 3}
