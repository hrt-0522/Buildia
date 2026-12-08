"""機能のグラフの最後：オーケストレーターが計画を出し、ランナーが検査してタスクに展開する（基本設計書 8.1 節）。"""

import json
import subprocess
from collections.abc import Mapping
from pathlib import Path

from application_creator.adapters.state import StateStore
from application_creator.core.feature import EXEC_PLAN_SCHEMA, ExecPlan, ProjectInfo, TaskList
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.runner.loop import Runner
from tests.helpers import InlineExecutor, make_repo

AUTHOR = RoleSpec(name="要件定義役", writable=["docs/baton/*"])
ORCHESTRATOR = RoleSpec(name="オーケストレーター", writable=[], output_schema=EXEC_PLAN_SCHEMA)
TASKS = "docs/baton/F001/tasks.json"
TASK_LIST = {
    "feature_id": "F001",
    "tasks": [
        {"id": "T1", "title": "a", "acceptance": ["x"]},
        {"id": "T2", "title": "b", "acceptance": ["x"], "deps": ["T1"]},
        {"id": "T3", "title": "c", "acceptance": ["x"]},
    ],
}
GOOD = {"order": ["T3", "T1", "T2"], "stacks": [{"task": "T2", "on": "T1"}], "reason": "T3 は独立なので先に"}
BAD = {"order": ["T2", "T1", "T3"], "stacks": [], "reason": "まちがい"}


def build(feature_id: str, task_list: TaskList, plan: ExecPlan, project: ProjectInfo) -> list[TaskSpec]:
    """展開のテスト用：タスク 1 つにつき、ファイルを 1 つ書くだけのノード。"""
    stacks = {s.task: s.on for s in plan.stacks}
    items = {t.id: t for t in task_list.tasks}
    out = []
    for tid in plan.order:
        full = f"{feature_id}-{tid}"
        write = FakeAction(kind="write", path=f"src/{tid}.txt", content=project.test_command)
        out.append(
            TaskSpec(
                task_id=full,
                deps=[f"{feature_id}-{d}" for d in items[tid].deps],
                stack_on=f"{feature_id}-{stacks[tid]}" if tid in stacks else None,
                nodes=[NodeSpec(name="work", role=RoleSpec(name="作業", writable=["src/*"]), fake_script=[write])],
            )
        )
    return out


def run(tmp_path: Path, outputs: list[FakeAction]) -> Runner:
    repo = make_repo(tmp_path / "repo")
    home = tmp_path / "home"
    files = [
        FakeAction(kind="write", path=TASKS, content=json.dumps(TASK_LIST)),
        FakeAction(kind="write", path="docs/baton/project.json", content=json.dumps({"test_command": "pytest -q"})),
    ]
    feature = TaskSpec(
        task_id="F001",
        nodes=[
            NodeSpec(name="requirements", role=AUTHOR, fake_script=files),
            NodeSpec(name="plan", kind="plan", role=ORCHESTRATOR, fake_script=outputs, path=TASKS),
        ],
    )
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[feature]))
    runner = Runner(store=store, repo=repo, home=home, executor=InlineExecutor(), build_tasks=build)
    runner.run()
    return runner


def out(plan: Mapping[str, object], until: int | None = None, since: int | None = None) -> FakeAction:
    return FakeAction(kind="output", content=json.dumps(plan), until_attempt=until, from_attempt=since)


def test_the_plan_expands_into_tasks_in_the_planned_order(tmp_path: Path) -> None:
    r = run(tmp_path, [out(GOOD)])
    states = r.store.tasks()
    assert [t.task_id for t in states] == ["F001", "F001-T3", "F001-T1", "F001-T2"]
    assert all(t.status == "done" for t in states)
    assert r.store.task_spec("F001-T2").stack_on == "F001-T1"
    assert r.store.task_spec("F001-T2").deps == ["F001-T1"]
    # 展開したタスクには、土台役が決めたテストのコマンドが渡っている
    assert (r.home / "work" / "F001-T3" / "src" / "T3.txt").read_text(encoding="utf-8") == "pytest -q"


def test_a_plan_that_breaks_the_deps_goes_back_to_the_orchestrator(tmp_path: Path) -> None:
    r = run(tmp_path, [out(BAD, until=1), out(GOOD, since=2)])
    assert [t.task_id for t in r.store.tasks()] == ["F001", "F001-T3", "F001-T1", "F001-T2"]
    second = json.loads((r.home / "runs" / "F001-plan-2" / "run.json").read_text(encoding="utf-8"))
    assert "T2 は依存先 T1 より後にする" in second["prompt"]


def test_a_plan_that_keeps_breaking_the_deps_waits_for_a_human(tmp_path: Path) -> None:
    r = run(tmp_path, [out(BAD)])
    assert [(t.task_id, t.status) for t in r.store.tasks()] == [("F001", "waiting_human")]


def test_an_output_of_the_wrong_shape_goes_back_to_the_orchestrator(tmp_path: Path) -> None:
    r = run(tmp_path, [out({"order": "T1"}, until=1), out(GOOD, since=2)])
    assert r.store.task_state("F001").status == "done"
    second = json.loads((r.home / "runs" / "F001-plan-2" / "run.json").read_text(encoding="utf-8"))
    assert "形に合わない" in second["prompt"]


def test_adding_tasks_twice_does_not_duplicate_them(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    one = TaskSpec(task_id="A", nodes=[NodeSpec(name="n", role=RoleSpec(name="r", writable=[]))])
    store.load_plan(Plan(plan_id="P", tasks=[one]))
    two = one.model_copy(update={"task_id": "B", "deps": ["A"]})
    assert store.add_tasks("P", [two]) is True
    assert store.add_tasks("P", [two]) is False
    assert [t.task_id for t in store.tasks()] == ["A", "B"]
    assert store.plan_of("B") == "P"


def test_the_integration_task_remembers_where_the_feature_had_no_implementation(tmp_path: Path) -> None:
    """結合タスクのテストは、計画を立てたとき（設計物と土台だけが main にある）のコミットで落ちることを確かめる。"""
    with_integration = {
        "feature_id": "F001",
        "tasks": [
            *TASK_LIST["tasks"],
            {"id": "T9", "title": "通し", "acceptance": ["x"], "deps": ["T1", "T2", "T3"], "kind": "integration"},
        ],
    }
    plan = {"order": ["T3", "T1", "T2", "T9"], "stacks": [], "reason": "r"}
    repo = make_repo(tmp_path / "repo")
    home = tmp_path / "home"
    files = [
        FakeAction(kind="write", path=TASKS, content=json.dumps(with_integration)),
        FakeAction(kind="write", path="docs/baton/project.json", content=json.dumps({"test_command": "true"})),
    ]
    feature = TaskSpec(
        task_id="F001",
        nodes=[
            NodeSpec(name="requirements", role=AUTHOR, fake_script=files),
            NodeSpec(name="plan", kind="plan", role=ORCHESTRATOR, fake_script=[out(plan)], path=TASKS),
        ],
    )
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[feature]))
    Runner(store=store, repo=repo, home=home, executor=InlineExecutor(), build_tasks=build).run()
    main = subprocess.run(["git", "rev-parse", "main"], cwd=repo, capture_output=True, text=True, check=True)
    assert store.task_spec("F001-T9").fail_base == main.stdout.strip()
    assert store.task_spec("F001-T1").fail_base is None
