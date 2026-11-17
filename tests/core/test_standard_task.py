"""標準のタスクのグラフ（基本設計書 5 節）：詳細設計 → テスト作成 → テストが先に落ちる → 実装 → PR → CI → マージ。"""

from baton.core.plan import TaskSpec
from baton.core.scope import out_of_scope
from baton.roles import standard_task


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
