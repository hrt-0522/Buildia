"""クラウドのセッションに渡す指示書と、受け取る結果の型（M19 #194、基本設計書 9.5）。"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from application_creator.core.cloud_task import (
    RESULT_FILE,
    TASK_FILE,
    CloudResult,
    CloudTask,
    result_branch,
    task_branch,
)
from application_creator.core.models import FakeAction, RoleSpec, RunSpec

ROOT = Path(__file__).resolve().parents[2]


def spec(**extra: object) -> RunSpec:
    role = RoleSpec(name="implementer", writable=["src/*", "tests/*"], protected=["tests"], model="claude-opus-5-5")
    return RunSpec(run_id="F001-T003-impl-1", task_id="F001-T003", role=role, prompt="足し算を作る", **extra)  # type: ignore[arg-type]


def test_branch_names_follow_the_run_id() -> None:
    assert task_branch("F001-T003-impl-1") == "ac/task-F001-T003-impl-1"
    assert result_branch("F001-T003-impl-1") == "claude/F001-T003-impl-1"


@pytest.mark.parametrize("bad", ["", "a b", "a..b", "../x", "a/b", "-x", "x.lock", "a~b"])
def test_run_ids_that_are_not_safe_branch_names_are_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="枝の名前"):
        task_branch(bad)


def test_task_is_built_from_a_run_spec() -> None:
    task = CloudTask.from_run_spec(spec(traceparent="00-" + "a" * 32 + "-" + "b" * 16 + "-01"), base_commit="c" * 40)
    assert task.run_id == "F001-T003-impl-1"
    assert task.result_branch == "claude/F001-T003-impl-1"
    assert task.writable == ["src/*", "tests/*"]
    assert task.protected == ["tests"]
    assert task.model == "claude-opus-5-5"
    assert task.traceparent is not None
    assert task.time_limit_min == 60
    assert task.result_file == RESULT_FILE == ".ac-task/result.json"
    assert TASK_FILE == ".ac-task/task.json"
    assert task.result_schema == CloudResult.model_json_schema()


def test_fake_scripts_never_go_to_the_cloud() -> None:
    with pytest.raises(ValueError, match="作り物"):
        CloudTask.from_run_spec(spec(fake_script=[FakeAction(kind="sleep")]), base_commit="c" * 40)


def test_task_refuses_unknown_fields_and_bad_commits() -> None:
    task = CloudTask.from_run_spec(spec(), base_commit="c" * 40)
    data = task.model_dump()
    with pytest.raises(ValidationError):
        CloudTask.model_validate({**data, "push_to": "main"})
    with pytest.raises(ValidationError):
        CloudTask.model_validate({**data, "base_commit": "main"})
    with pytest.raises(ValidationError):
        CloudTask.model_validate({**data, "time_limit_min": 0})


def test_result_reads_what_the_session_writes() -> None:
    raw = {
        "run_id": "F001-T003-impl-1",
        "status": "completed",
        "summary": "足し算を作った",
        "structured": {"status": "implemented"},
        "model": "claude-opus-5-5",
        "started_at": "2026-12-12T15:49:34Z",
        "finished_at": "2026-12-12T15:49:59Z",
    }
    result = CloudResult.model_validate_json(json.dumps(raw))
    agent = result.to_agent_result()
    assert agent.status == "completed"
    assert agent.structured == {"status": "implemented"}
    assert agent.summary == "足し算を作った"


def test_rate_limited_result_keeps_when_the_quota_returns() -> None:
    result = CloudResult(run_id="r", status="rate_limited", resets_at=1797090000.0)
    assert result.to_agent_result().resets_at == 1797090000.0


def test_result_refuses_unknown_status() -> None:
    with pytest.raises(ValidationError):
        CloudResult.model_validate({"run_id": "r", "status": "merged"})


def test_schemas_are_published() -> None:
    for name in ("cloud-task.schema.json", "cloud-result.schema.json"):
        assert (ROOT / "schemas" / name).exists()
