"""ランナーのループを、本物のコンテナ（作り物の役）で動かす。

同時に 2 つまでと、守りの 3 重がつながっていることを見る。
"""

import subprocess
from pathlib import Path

from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction, RoleSpec, RunRecord, RunSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.runner.executors import DockerExecutor
from application_creator.runner.loop import Runner
from tests.helpers import make_repo

ROLE = RoleSpec(name="実装役", writable=["src/*"], protected=["tests"])


class WritableDockerExecutor(DockerExecutor):
    """Linux でテストを動かす人の uid はコンテナ（uid 1000）と違うので、作業ツリーを書けるようにしてから動かす。"""

    def __call__(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord:
        subprocess.run(["chmod", "-R", "a+rwX", str(worktree)], check=True)
        return super().__call__(spec, worktree, run_dir)


def node(name: str, *actions: FakeAction) -> NodeSpec:
    return NodeSpec(name=name, role=ROLE, fake_script=list(actions))


def test_plan_runs_in_containers(agent_image: str, tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    home = tmp_path / "home"
    sleepy = FakeAction(kind="bash", command="sleep 1")
    plan = Plan(
        plan_id="F001",
        tasks=[
            TaskSpec(
                task_id="T1", nodes=[node("impl", sleepy, FakeAction(kind="write", path="src/a.py", content="a"))]
            ),
            TaskSpec(
                task_id="T2", nodes=[node("impl", sleepy, FakeAction(kind="write", path="tests/x.py", content="x"))]
            ),
            TaskSpec(
                task_id="T3", deps=["T1"], nodes=[node("impl", FakeAction(kind="write", path="src/c.py", content="c"))]
            ),
        ],
    )
    store = StateStore(home / "state.db")
    store.load_plan(plan)
    Runner(store=store, repo=repo, home=home, executor=WritableDockerExecutor(agent_image)).run()

    assert {t.task_id: t.status for t in store.tasks()} == {"T1": "done", "T2": "done", "T3": "done"}
    # T2 の tests への書き込みは OS の側で止まり、何も変わらずに合格になる
    t2 = (home / "runs" / "T2-impl" / "record.json").read_text(encoding="utf-8")
    assert "Read-only file system" in t2
    runs = {r.run_id: r for r in store.runs()}
    assert runs["T1-impl"].started_at < runs["T2-impl"].ended_at  # type: ignore[operator]
    assert runs["T2-impl"].started_at < runs["T1-impl"].ended_at  # type: ignore[operator]
