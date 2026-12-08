"""失敗したあとの進み方（基本設計書 7 節の品質ゲートと 11.2 節の止める規則）。決まった手順なのでプログラムで決める。"""

import pytest
from pydantic import ValidationError

from application_creator.core.fingerprint import Fingerprint, fingerprint
from application_creator.core.flow import MAX_NODE_FAILURES, Progress, on_failure, on_review, on_success
from application_creator.core.models import RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec

ROLE = RoleSpec(name="r", writable=["*"])
TASK = TaskSpec(
    task_id="T1",
    title="足し算",
    nodes=[
        NodeSpec(name="design", role=ROLE),
        NodeSpec(name="tests", role=ROLE),
        NodeSpec(name="tests-fail", kind="tests_must_fail", command="pytest -q", back_to="tests"),
        NodeSpec(name="implement", role=ROLE),
        NodeSpec(name="pr", kind="pull_request"),
        NodeSpec(name="ci", kind="ci", back_to="implement"),
        NodeSpec(name="merge", kind="merge", back_to="ci"),
    ],
)


def fp(n: int, kind: str = "test") -> Fingerprint:
    return Fingerprint(kind=kind, signature=[str(n)], id=f"fp{n}")


def test_agent_failure_retries_the_same_node_with_feedback() -> None:
    d = on_failure(TASK, 3, Progress(), fp(1, "out_of_scope"), "README.md は範囲の外")
    assert (d.action, d.node_index) == ("retry", 3)
    assert d.progress.feedback == "README.md は範囲の外"
    assert d.progress.last_fingerprint == "fp1"


def test_same_failure_twice_in_a_row_stops_for_a_person() -> None:
    first = on_failure(TASK, 3, Progress(), fp(1), "x")
    second = on_failure(TASK, 3, first.progress, fp(1), "x")
    assert second.action == "human"
    assert "同じ失敗" in second.reason


def test_the_failed_node_passing_resets_the_streak() -> None:
    first = on_failure(TASK, 5, Progress(), fp(1), "x")
    assert on_failure(TASK, 5, on_success(first.progress, "ci"), fp(1), "x").action != "human"


def test_another_node_passing_in_between_does_not_reset_the_streak() -> None:
    """CI が落ちる → 実装役が直す（合格）→ CI が同じ失敗 → 直せていないので止める。"""
    first = on_failure(TASK, 5, Progress(), fp(1), "x")
    after_fix = on_success(first.progress, "implement")
    assert after_fix.feedback == ""  # 知らせは実装役が受け取った
    assert on_failure(TASK, 5, after_fix, fp(1), "x").action == "human"


def test_tests_that_do_not_fail_send_us_back_to_the_test_writer() -> None:
    d = on_failure(TASK, 2, Progress(), fp(1, "tests_passed"), "テストが通ってしまった")
    assert (d.action, d.node_index) == ("back", 1)


def test_ci_failure_rounds_then_attempts_then_a_person() -> None:
    """1 試行 2 周 × 2 試行：CI が落ちたら実装役に CI のログを渡して直させる。"""
    p = Progress()
    actions = []
    for n in range(4):
        d = on_failure(TASK, 5, p, fp(n), f"CI のログ {n}")
        actions.append((d.action, d.node_index, d.progress.attempt, d.progress.rounds))
        p = d.progress
    assert actions == [
        ("back", 3, 1, 1),  # 1 試行目の 1 周目が落ちた → 直す
        ("new_attempt", 3, 2, 0),  # 2 周目も落ちた → 2 試行目（実装の前からやり直す）
        ("back", 3, 2, 1),
        ("human", 5, 2, 2),  # 2 試行目も 2 周落ちた → 人の確認待ち
    ]


def test_emulator_unsupported_is_not_fixed_by_code() -> None:
    d = on_failure(TASK, 5, Progress(), fp(1, "emulator_unsupported"), "501")
    assert d.action == "human"
    assert "エミュレーター" in d.reason


def test_merge_failure_goes_back_to_ci() -> None:
    d = on_failure(TASK, 6, Progress(), fp(1, "merge"), "先端が変わった")
    assert (d.action, d.node_index) == ("back", 5)


def test_back_to_must_name_an_earlier_node() -> None:
    with pytest.raises(ValidationError, match="back_to"):
        TaskSpec(
            task_id="T1", nodes=[NodeSpec(name="ci", kind="ci", back_to="later"), NodeSpec(name="later", role=ROLE)]
        )


def test_agent_nodes_need_a_role_and_test_gates_need_a_command() -> None:
    with pytest.raises(ValidationError, match="role"):
        NodeSpec(name="x")
    with pytest.raises(ValidationError, match="command"):
        NodeSpec(name="x", kind="tests_must_fail", back_to="y")


def test_plan_still_validates() -> None:
    assert Plan(plan_id="F", tasks=[TASK]).tasks[0].branch() == "feature/T1"


def test_a_trouble_talking_to_github_is_not_a_ci_failure() -> None:
    """GitHub との通信の失敗（403 など）は CI の失敗として数えない。同じノードを、あとでやり直す。"""
    d = on_failure(TASK, 5, Progress(), fp(1, "github"), "403", infra=True)
    assert (d.action, d.node_index) == ("retry", 5)
    assert d.progress.rounds == 0
    assert d.progress.attempt == 1
    assert d.progress.feedback == ""  # 実装役への知らせにはしない


def test_the_same_trouble_twice_still_stops_for_a_person() -> None:
    first = on_failure(TASK, 5, Progress(), fp(1, "github"), "403", infra=True)
    assert on_failure(TASK, 5, first.progress, fp(1, "github"), "403", infra=True).action == "human"


REVIEWED = TaskSpec(
    task_id="F001",
    nodes=[
        NodeSpec(name="requirements", role=ROLE),
        NodeSpec(name="requirements-review", kind="review", role=ROLE, back_to="requirements"),
        NodeSpec(name="basic-design", role=ROLE),
    ],
)


def test_review_without_must_findings_passes() -> None:
    d = on_review(REVIEWED, 1, Progress(), musts=[])
    assert (d.action, d.node_index) == ("pass", 1)


def test_review_with_must_findings_goes_back_to_the_author_with_them() -> None:
    d = on_review(REVIEWED, 1, Progress(), musts=["受け入れ条件が測れない"])
    assert (d.action, d.node_index) == ("back", 0)
    assert "受け入れ条件が測れない" in d.progress.feedback


def test_review_stops_sending_back_after_two_rounds_and_keeps_the_findings() -> None:
    """2 周で直らなければ、残った指摘を記録して先へ進む（止めない）。"""
    p = Progress()
    for _ in range(2):
        d = on_review(REVIEWED, 1, p, musts=["まだ直っていない"])
        assert d.action == "back"
        p = d.progress
    d = on_review(REVIEWED, 1, p, musts=["まだ直っていない"])
    assert d.action == "pass"
    assert d.progress.notes == ["requirements-review：直らなかった指摘「まだ直っていない」"]


def test_a_node_that_keeps_failing_stops_even_if_the_failures_differ() -> None:
    """フィンガープリントがぶれても回り続けない：同じノードが MAX_NODE_FAILURES 回落ちたら人の確認待ち（M7 の Mac）。"""
    task = TaskSpec(
        task_id="T1",
        nodes=[
            NodeSpec(name="tests", role=RoleSpec(name="テスト作成役", writable=["tests/*"])),
            NodeSpec(name="tests-fail", kind="tests_must_fail", command="pytest", back_to="tests"),
        ],
    )
    progress = Progress()
    actions = []
    for n in range(MAX_NODE_FAILURES + 1):
        d = on_failure(task, 1, progress, fingerprint("tests_passed", f"違う失敗 {'x' * n}"), "知らせ")
        actions.append(d.action)
        progress = d.progress
        if d.action == "human":
            break
    assert actions == ["back"] * (MAX_NODE_FAILURES - 1) + ["human"]
    assert "回" in progress.reason


def test_the_count_is_cleared_when_the_node_passes() -> None:
    progress = Progress(node_failures={"tests-fail": 2}, failed_node="tests-fail")
    assert on_success(progress, "tests-fail").node_failures == {}
