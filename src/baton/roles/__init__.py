"""役（エージェント）の定義と、標準のタスクのグラフ（基本設計書 5・6 節）。

役ごとに、書いてよい場所・守る場所・使える道具・モデル・指示（同じフォルダの .md）を持つ。
モデルは版を固定した名前で書く。利用枠が足りないときも、下のモデルに落とさない（要件 6 節）。
"""

from importlib.resources import files
from string import Template

from baton.core.models import RoleSpec
from baton.core.plan import NodeSpec, TaskSpec

MODEL = "claude-opus-5-5"
TOOLS_READ = ["Read", "Glob", "Grep"]


def instructions(role: str, **values: str) -> str:
    text = (files("baton.roles") / f"{role}.md").read_text(encoding="utf-8")
    return Template(text).substitute(values)


def detail_designer(task_id: str) -> RoleSpec:
    return RoleSpec(
        name="詳細設計役",
        writable=[f"docs/baton/tasks/{task_id}/*"],
        protected=[".github"],
        tools=[*TOOLS_READ, "Write", "Edit"],
        model=MODEL,
    )


def test_writer() -> RoleSpec:
    return RoleSpec(
        name="テスト作成役",
        writable=["tests/*"],
        protected=[".github", "docs/baton", "src"],
        tools=[*TOOLS_READ, "Write", "Edit", "Bash"],
        model=MODEL,
    )


def implementer() -> RoleSpec:
    return RoleSpec(
        name="実装役",
        writable=["*"],
        protected=["tests", ".github", "docs/baton"],
        tools=[*TOOLS_READ, "Write", "Edit", "Bash"],
        model=MODEL,
        max_turns=60,
    )


def conflict_resolver() -> RoleSpec:
    """書いてよい場所は、ランナーが動かすときにコンフリクトしたファイルにする。"""
    return RoleSpec(
        name="コンフリクト解消役",
        writable=[],
        protected=[".github"],
        tools=[*TOOLS_READ, "Write", "Edit", "Bash"],
        model=MODEL,
    )


def standard_task(
    task_id: str,
    title: str,
    requirement: str,
    test_command: str,
    deps: list[str] | None = None,
    stack_on: str | None = None,
    aws: bool = False,
) -> TaskSpec:
    """詳細設計 → テスト作成 → テストが先に落ちる → 実装 → PR → CI → main の取り込み → マージ。"""
    values = {"task_id": task_id, "title": title, "requirement": requirement, "test_command": test_command}
    return TaskSpec(
        task_id=task_id,
        title=title,
        deps=deps or [],
        stack_on=stack_on,
        aws=aws,
        nodes=[
            NodeSpec(name="design", role=detail_designer(task_id), prompt=instructions("detail_designer", **values)),
            NodeSpec(name="tests", role=test_writer(), prompt=instructions("test_writer", **values)),
            NodeSpec(name="tests-fail", kind="tests_must_fail", command=test_command, back_to="tests"),
            NodeSpec(name="implement", role=implementer(), prompt=instructions("implementer", **values)),
            NodeSpec(name="pr", kind="pull_request"),
            NodeSpec(name="ci", kind="ci", back_to="implement"),
            NodeSpec(
                name="sync",
                kind="sync",
                role=conflict_resolver(),
                prompt=instructions("conflict_resolver", **values),
                back_to="ci",
            ),
            NodeSpec(name="merge", kind="merge", back_to="ci"),
        ],
    )
