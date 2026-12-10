"""外からの採点の決まった手順（docs/evaluation.md、#117）：設定の差分と設定のバージョン、テストの数の読み方、点。"""

import pytest
from pydantic import ValidationError

from application_creator.core.evaluation import (
    ConfigDiff,
    EvalConfig,
    Limits,
    Problem,
    TestCounts,
    apply_diff,
    count_tests,
    hidden_counts,
    junit_counts,
    score,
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
