"""計画（機能 1 つ分のタスクと、その依存関係）。プログラムが検査するので JSON と JSON Schema で持つ。"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from application_creator.core.models import RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec

ROLE = RoleSpec(name="r", writable=["*"])
SCHEMA = Path(__file__).resolve().parents[2] / "schemas" / "plan.schema.json"


def task(task_id: str, *deps: str) -> TaskSpec:
    return TaskSpec(task_id=task_id, deps=list(deps), nodes=[NodeSpec(name="n", role=ROLE, fake_script=[])])


def test_valid_plan() -> None:
    plan = Plan(plan_id="F001", tasks=[task("T1"), task("T2", "T1")])
    assert [t.task_id for t in plan.tasks] == ["T1", "T2"]


def test_duplicate_task_ids_are_rejected() -> None:
    with pytest.raises(ValidationError, match="重複"):
        Plan(plan_id="F", tasks=[task("T1"), task("T1")])


def test_unknown_dependency_is_rejected() -> None:
    with pytest.raises(ValidationError, match="T9"):
        Plan(plan_id="F", tasks=[task("T1", "T9")])


def test_cycle_is_rejected() -> None:
    with pytest.raises(ValidationError, match="輪"):
        Plan(plan_id="F", tasks=[task("T1", "T3"), task("T2", "T1"), task("T3", "T2")])


def test_task_needs_at_least_one_node() -> None:
    with pytest.raises(ValidationError):
        TaskSpec(task_id="T1", nodes=[])


def test_committed_json_schema_matches_the_model() -> None:
    """schemas/plan.schema.json はモデルから作る。手で直さない（tools/build_schemas.py）。"""
    assert json.loads(SCHEMA.read_text(encoding="utf-8")) == Plan.model_json_schema()
