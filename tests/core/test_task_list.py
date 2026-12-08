"""タスク一覧（要件定義役が出す。基本設計書 7 節の「設計物の形」の品質ゲートで検査する）。"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from application_creator.core.feature import TaskList
from application_creator.core.validators import validate

SCHEMA = Path(__file__).resolve().parents[2] / "schemas" / "tasks.schema.json"


def item(task_id: str, *deps: str, kind: str = "task") -> dict[str, object]:
    return {"id": task_id, "title": f"{task_id} の名前", "acceptance": ["こうなる"], "deps": list(deps), "kind": kind}


def tasks(*items: dict[str, object]) -> dict[str, object]:
    return {"feature_id": "F001", "tasks": list(items)}


def test_a_valid_task_list() -> None:
    t = TaskList.model_validate(tasks(item("T1"), item("T2", "T1"), item("T9", "T1", "T2", kind="integration")))
    assert [x.id for x in t.tasks] == ["T1", "T2", "T9"]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (tasks(), "tasks"),
        (tasks(item("T1"), item("T1")), "重複"),
        (tasks(item("T1", "T7")), "T7"),
        (tasks(item("T1", "T2"), item("T2", "T1")), "輪"),
        (tasks({**item("T1"), "acceptance": []}), "acceptance"),
        (tasks(item("T1"), item("T2"), item("T9", "T1", kind="integration")), "結合タスク"),
        (tasks(item("T9", kind="integration"), item("T1"), item("T2", kind="integration")), "結合タスク"),
    ],
)
def test_invalid_task_lists_are_rejected(data: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        TaskList.model_validate(data)


def test_validator_reads_the_file_and_explains_problems(tmp_path: Path) -> None:
    path = tmp_path / "docs/baton/F001/tasks.json"
    path.parent.mkdir(parents=True)
    assert validate("task_list", tmp_path, "docs/baton/F001/tasks.json") == ["docs/baton/F001/tasks.json が無い"]
    path.write_text("{ 壊れた", encoding="utf-8")
    assert "JSON として読めない" in validate("task_list", tmp_path, "docs/baton/F001/tasks.json")[0]
    path.write_text(json.dumps(tasks(item("T1", "T7"))), encoding="utf-8")
    assert "T7" in validate("task_list", tmp_path, "docs/baton/F001/tasks.json")[0]
    path.write_text(json.dumps(tasks(item("T1"))), encoding="utf-8")
    assert validate("task_list", tmp_path, "docs/baton/F001/tasks.json") == []


def test_committed_json_schema_matches_the_model() -> None:
    assert json.loads(SCHEMA.read_text(encoding="utf-8")) == TaskList.model_json_schema()
