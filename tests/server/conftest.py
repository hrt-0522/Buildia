"""画面のテストの準備：M2 の作り物の実行を 1 回動かした home を作る。"""

from pathlib import Path

import pytest

from baton.adapters.state import StateStore
from baton.core.models import FakeAction, RoleSpec
from baton.core.plan import NodeSpec, Plan, TaskSpec
from baton.runner.loop import Runner
from tests.helpers import InlineExecutor, make_repo

ROLE = RoleSpec(name="実装役", writable=["src/*"])


def node(name: str, *actions: FakeAction) -> NodeSpec:
    return NodeSpec(name=name, role=ROLE, fake_script=list(actions))


PLAN = Plan(
    plan_id="F001",
    tasks=[
        TaskSpec(
            task_id="T1",
            nodes=[
                node("design", FakeAction(kind="write", path="src/a.py", content="a")),
                node(
                    "impl", FakeAction(kind="bash", command="echo 実装した"), FakeAction(kind="write", path="src/b.py")
                ),
            ],
        ),
        TaskSpec(
            task_id="T2",
            nodes=[
                node(
                    "impl",
                    FakeAction(kind="rate_limit", resets_in_s=0.5, until_attempt=1),
                    FakeAction(kind="write", path="src/c.py"),
                )
            ],
        ),
        TaskSpec(task_id="T3", nodes=[node("impl", FakeAction(kind="write", path="README.md", content="範囲の外"))]),
        TaskSpec(task_id="T4", deps=["T3"], nodes=[node("impl", FakeAction(kind="write", path="src/d.py"))]),
    ],
)


@pytest.fixture(scope="session")
def home(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("ui")
    repo = make_repo(root / "repo")
    home = root / "home"
    store = StateStore(home / "state.db")
    store.load_plan(PLAN)
    Runner(store=store, repo=repo, home=home, executor=InlineExecutor()).run()
    # 継続的改善の入口の仕分け（M7）
    store.add_improvement(5, "E2E が main で落ちた", "new", "test", "fp-e2e", task_id="T1")
    store.add_improvement(6, "E2E が main で落ちた（S3）", "emulator_unsupported", "emulator_unsupported", "fp-emu")
    store.add_improvement(7, "ベンチマークが基準より悪くなった", "duplicate", "test", "fp-e2e", related=5)
    (home / "runner.log").write_text("2026-11-16 02:00:00,000 INFO T1-design を起こす（実装役）\n", encoding="utf-8")
    return home
