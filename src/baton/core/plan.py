"""計画：機能 1 つ分のタスクと、その依存関係。タスクはノード（役の実行）を順に通る。

プログラムが検査するので JSON で持ち、形は JSON Schema（schemas/plan.schema.json）で決める。
"""

from pydantic import Field, model_validator

from baton.core.models import FakeAction, Model, RoleSpec


class NodeSpec(Model):
    """タスクのグラフのノード 1 つ。1 つの役が 1 回動く。"""

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    role: RoleSpec
    prompt: str = ""
    fake_script: list[FakeAction] | None = None


class TaskSpec(Model):
    task_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]*$")
    deps: list[str] = Field(default_factory=list)
    nodes: list[NodeSpec] = Field(min_length=1)


class Plan(Model):
    plan_id: str
    tasks: list[TaskSpec]

    @model_validator(mode="after")
    def _check_graph(self) -> "Plan":
        ids = [t.task_id for t in self.tasks]
        if dup := sorted({i for i in ids if ids.count(i) > 1}):
            raise ValueError(f"タスクの ID が重複している：{dup}")
        known = set(ids)
        for t in self.tasks:
            if missing := [d for d in t.deps if d not in known]:
                raise ValueError(f"{t.task_id} の依存先が無い：{missing}")
        deps = {t.task_id: t.deps for t in self.tasks}
        state: dict[str, int] = {}  # 0 = 見ている途中、1 = 見終わった

        def visit(task_id: str, path: list[str]) -> None:
            if state.get(task_id) == 1:
                return
            if state.get(task_id) == 0:
                raise ValueError(f"依存関係に輪がある：{' → '.join([*path, task_id])}")
            state[task_id] = 0
            for d in deps[task_id]:
                visit(d, [*path, task_id])
            state[task_id] = 1

        for task_id in ids:
            visit(task_id, [])
        return self
