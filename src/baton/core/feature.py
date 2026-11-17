"""機能のグラフで受け渡す設計物の形（プログラムが検査するので JSON。形は JSON Schema）。

- タスク一覧（要件定義役が出す）：docs/baton/<機能>/tasks.json
- レビューの指摘（レビュー役が構造化した出力で返す）
"""

from typing import Any, Literal

from pydantic import Field, model_validator

from baton.core.models import Model


class TaskItem(Model):
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]*$")
    title: str = Field(min_length=1)
    acceptance: list[str] = Field(min_length=1, description="受け入れ条件。テストで確かめられる形で書く")
    deps: list[str] = Field(default_factory=list)
    aws: bool = False
    kind: Literal["task", "integration"] = Field(
        default="task", description="integration は、機能全体の E2E テストを書く結合タスク（最後に 1 つ）"
    )


class TaskList(Model):
    feature_id: str
    tasks: list[TaskItem] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> "TaskList":
        ids = [t.id for t in self.tasks]
        if dup := sorted({i for i in ids if ids.count(i) > 1}):
            raise ValueError(f"タスクの ID が重複している：{dup}")
        for t in self.tasks:
            if missing := [d for d in t.deps if d not in ids]:
                raise ValueError(f"{t.id} の依存先が無い：{missing}")
        deps = {t.id: t.deps for t in self.tasks}
        seen: dict[str, int] = {}

        def visit(task_id: str, path: list[str]) -> None:
            if seen.get(task_id) == 1:
                return
            if seen.get(task_id) == 0:
                raise ValueError(f"依存関係に輪がある：{' → '.join([*path, task_id])}")
            seen[task_id] = 0
            for d in deps[task_id]:
                visit(d, [*path, task_id])
            seen[task_id] = 1

        for task_id in ids:
            visit(task_id, [])
        integrations = [t for t in self.tasks if t.kind == "integration"]
        if len(integrations) > 1:
            raise ValueError("結合タスクは 1 つだけにする")
        if integrations:
            others = {t.id for t in self.tasks if t.kind != "integration"}
            if lacking := sorted(others - set(integrations[0].deps)):
                raise ValueError(f"結合タスクは、ほかのすべてのタスクに依存する（足りない：{lacking}）")
        return self


class Finding(Model):
    level: Literal["must", "should"] = Field(description="must は直さないと先へ進めない指摘")
    where: str
    what: str


class Findings(Model):
    findings: list[Finding]


FINDINGS_SCHEMA: dict[str, Any] = Findings.model_json_schema()
