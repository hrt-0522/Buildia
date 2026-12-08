"""実行の計画（オーケストレーターの出力）の検査。依存関係と矛盾しないかをプログラムで確かめる（基本設計書 8.1 節）。"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from application_creator.adapters.state import StateStore
from application_creator.core.feature import ExecPlan, ProjectInfo, TaskList, check_exec_plan
from application_creator.core.plan import Plan
from application_creator.core.validators import validate
from application_creator.roles import feature_tasks
from tests.helpers import write_foundation


def tasks() -> TaskList:
    return TaskList.model_validate(
        {
            "feature_id": "F001",
            "tasks": [
                {"id": "T1", "title": "a", "acceptance": ["x"]},
                {"id": "T2", "title": "b", "acceptance": ["x"], "deps": ["T1"]},
                {"id": "T3", "title": "c", "acceptance": ["x"]},
                {"id": "T9", "title": "e2e", "acceptance": ["x"], "deps": ["T1", "T2", "T3"], "kind": "integration"},
            ],
        }
    )


def plan(order: list[str], stacks: list[tuple[str, str]] | None = None) -> ExecPlan:
    return ExecPlan.model_validate(
        {"order": order, "stacks": [{"task": t, "on": o} for t, o in stacks or []], "reason": "r"}
    )


def test_a_plan_that_follows_the_deps_has_no_problems() -> None:
    assert check_exec_plan(tasks(), plan(["T1", "T3", "T2", "T9"], [("T2", "T1")])) == []


@pytest.mark.parametrize(
    ("order", "stacks", "expected"),
    [
        (["T1", "T2", "T9"], [], "順番に無いタスク：T3"),
        (["T1", "T2", "T3", "T9", "T7"], [], "タスク一覧に無いタスク：T7"),
        (["T1", "T2", "T2", "T3", "T9"], [], "順番に 2 回出てくる：T2"),
        (["T2", "T1", "T3", "T9"], [], "T2 は依存先 T1 より後にする"),
        (["T1", "T2", "T3", "T9"], [("T3", "T1")], "T3 を T1 に積めない（依存先ではない）"),
        (["T1", "T2", "T3", "T9"], [("T2", "T1"), ("T2", "T1")], "T2 を 2 回積んでいる"),
        (["T1", "T2", "T3", "T9"], [("T5", "T1")], "積むタスクが一覧に無い：T5"),
    ],
)
def test_a_plan_that_breaks_the_deps_is_reported(
    order: list[str], stacks: list[tuple[str, str]], expected: str
) -> None:
    assert expected in check_exec_plan(tasks(), plan(order, stacks))


def test_the_plan_must_have_a_reason() -> None:
    with pytest.raises(ValidationError):
        ExecPlan.model_validate({"order": ["T1"], "stacks": [], "reason": ""})


def test_project_info_needs_a_test_command(tmp_path: Path) -> None:
    path = "docs/baton/project.json"
    write_foundation(tmp_path)
    (tmp_path / path).write_text(
        json.dumps({"test_command": "", "e2e_command": "true", "bench_command": "true"}), encoding="utf-8"
    )
    assert validate("project", tmp_path, path) != []
    write_foundation(tmp_path, test_command="pytest -q")
    assert validate("project", tmp_path, path) == []


def test_exclusive_pairs_must_name_known_tasks() -> None:
    good = ExecPlan.model_validate({"order": ["T1", "T2", "T3", "T9"], "exclusive": [["T2", "T3"]], "reason": "r"})
    assert check_exec_plan(tasks(), good) == []
    bad = ExecPlan.model_validate({"order": ["T1", "T2", "T3", "T9"], "exclusive": [["T2", "T8"]], "reason": "r"})
    assert any("T8" in p for p in check_exec_plan(tasks(), bad))
    same = ExecPlan.model_validate({"order": ["T1", "T2", "T3", "T9"], "exclusive": [["T2", "T2"]], "reason": "r"})
    assert check_exec_plan(tasks(), same) != []


def test_exclusive_groups_reach_the_tasks_and_the_scheduler(tmp_path: Path) -> None:
    plan = ExecPlan.model_validate({"order": ["T1", "T2", "T3", "T9"], "exclusive": [["T2", "T3"]], "reason": "r"})
    specs = feature_tasks("F001", tasks(), plan, ProjectInfo(test_command="true"))
    by_id = {s.task_id: s for s in specs}
    assert by_id["F001-T2"].exclusive == ["F001-T3"]
    assert by_id["F001-T3"].exclusive == ["F001-T2"]
    assert by_id["F001-T1"].exclusive == []
    store = StateStore(tmp_path / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=specs))
    states = {t.task_id: t for t in store.tasks()}
    assert states["F001-T3"].exclusive == ("F001-T2",)
