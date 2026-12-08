"""標準のタスクのグラフ（基本設計書 5 節）：詳細設計 → テスト作成 → テストが先に落ちる → 実装 → PR → CI → マージ。"""

from application_creator.core.feature import IMPLEMENTATION_SCHEMA, ExecPlan, ProjectInfo, TaskList
from application_creator.core.plan import TaskSpec
from application_creator.core.scope import out_of_scope
from application_creator.roles import feature_flow, feature_tasks, standard_task


def make() -> TaskSpec:
    return standard_task(
        task_id="F001-T001",
        title="掛け算を足す",
        requirement="calc.mul(a, b) は a と b の積を返す。",
        test_command="python -m pytest -q -p no:cacheprovider",
    )


def test_nodes_follow_the_task_graph() -> None:
    task = make()
    assert [(n.name, n.kind) for n in task.nodes] == [
        ("design", "agent"),
        ("tests", "agent"),
        ("tests-fail", "tests_must_fail"),
        ("implement", "agent"),
        ("pr", "pull_request"),
        ("ci", "ci"),
        ("sync", "sync"),
        ("merge", "merge"),
    ]


def test_each_role_writes_only_its_own_place() -> None:
    task = make()
    design, tests, _, implement = task.nodes[:4]
    assert design.role is not None
    assert tests.role is not None
    assert implement.role is not None
    assert out_of_scope(["docs/baton/tasks/F001-T001/design.md"], design.role.writable, design.role.protected) == []
    assert out_of_scope(["src/calc.py"], design.role.writable, design.role.protected) == ["src/calc.py"]
    assert out_of_scope(["tests/test_calc.py"], tests.role.writable, tests.role.protected) == []
    assert out_of_scope(["src/calc.py"], tests.role.writable, tests.role.protected) == ["src/calc.py"]
    assert out_of_scope(["src/calc.py", "pyproject.toml"], implement.role.writable, implement.role.protected) == []
    bad = ["tests/test_calc.py", ".github/workflows/ci.yml", "docs/baton/tasks/F001-T001/design.md"]
    assert out_of_scope(bad, implement.role.writable, implement.role.protected) == sorted(bad)


def test_prompts_carry_the_task() -> None:
    task = make()
    for node in task.nodes[:4]:
        if node.kind == "agent":
            assert "F001-T001" in node.prompt
            assert "calc.mul(a, b)" in node.prompt
    implement = task.nodes[3]
    assert "python -m pytest" in implement.prompt
    assert "tests" in implement.prompt  # テストは触らない


def test_models_are_pinned_and_test_writer_cannot_edit_source() -> None:
    task = make()
    for node in task.nodes:
        if node.kind == "agent":
            assert node.role is not None
            assert node.role.model is not None
            assert node.role.model.startswith("claude-")
            assert "Write" in node.role.tools
    tests = task.nodes[1]
    assert tests.role is not None
    assert "src" not in tests.role.writable


def test_feature_tasks_follow_the_plan_and_carry_the_project_command() -> None:
    task_list = TaskList.model_validate(
        {
            "feature_id": "F001",
            "tasks": [
                {"id": "T1", "title": "読み込み", "acceptance": ["空のファイルは空の一覧"]},
                {"id": "T2", "title": "集計", "acceptance": ["合計を返す"], "deps": ["T1"], "aws": True},
                {"id": "T9", "title": "通し", "acceptance": ["E2E"], "deps": ["T1", "T2"], "kind": "integration"},
            ],
        }
    )
    plan = ExecPlan(order=["T1", "T2", "T9"], stacks=[{"task": "T2", "on": "T1"}], reason="r")  # type: ignore[list-item]
    specs = feature_tasks("F001", task_list, plan, ProjectInfo(test_command="uv run pytest -q"))
    assert [s.task_id for s in specs] == ["F001-T1", "F001-T2", "F001-T9"]
    t2 = specs[1]
    assert (t2.deps, t2.stack_on, t2.aws) == (["F001-T1"], "F001-T1", True)
    assert t2.nodes[2].command == "uv run pytest -q"
    assert "合計を返す" in t2.nodes[0].prompt
    assert "docs/baton/F001/basic-design.md" in t2.nodes[0].prompt
    assert "結合タスク" in specs[2].nodes[0].prompt


def test_the_feature_flow_follows_the_feature_graph() -> None:
    flow = feature_flow("F001", "CSV を集計する", "CSV を読んで合計を出したい。")
    assert flow.task_id == "F001"
    assert flow.branch() == "docs/F001"
    assert [(n.name, n.kind, n.back_to) for n in flow.nodes] == [
        ("requirements", "agent", None),
        ("requirements-check", "validate", "requirements"),
        ("requirements-review", "review", "requirements"),
        ("design", "agent", None),
        ("design-review", "review", "design"),
        ("foundation", "agent", None),
        ("project-check", "validate", "foundation"),
        ("pr", "pull_request", None),
        ("ci", "ci", "foundation"),
        ("sync", "sync", "ci"),
        ("merge", "merge", "ci"),
        ("plan", "plan", None),
    ]
    assert "CSV を読んで合計を出したい。" in flow.nodes[0].prompt
    roles = {n.name: n.role for n in flow.nodes if n.role}
    # 書いてよい場所（基本設計書 6 節の表）
    for name, path, ok in [
        ("requirements", "docs/baton/F001/tasks.json", True),
        ("requirements", "src/app.py", False),
        ("design", "docs/baton/F001/basic-design.md", True),
        ("design", "docs/baton/F001/tasks.json", False),
        ("foundation", ".github/workflows/ci.yml", True),
        ("foundation", "docs/baton/project.json", True),
        ("foundation", "docs/baton/F001/tasks.json", False),
    ]:
        role = roles[name]
        assert (out_of_scope([path], role.writable, role.protected) == []) is ok, (name, path)
    for name in ("requirements-review", "design-review", "plan"):
        assert roles[name].writable == []
        assert roles[name].output_schema is not None
        assert "Bash" not in roles[name].tools


def test_the_implementer_can_say_the_tests_are_wrong() -> None:
    task = standard_task("F001-T1", "t", "r", "pytest")
    impl = next(n for n in task.nodes if n.name == "implement")
    assert impl.blame_to == "tests"
    assert impl.role is not None
    assert impl.role.output_schema == IMPLEMENTATION_SCHEMA
    assert "tests_wrong" in impl.prompt
