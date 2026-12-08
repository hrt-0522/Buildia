"""スタックド PR（#17、要件定義書 7 節）と、main を取り込むときのコンフリクトの解消。

- 積むタスクは、積む先のタスクがブランチを push したら、そのブランチから始める（マージを待たない）
- PR のベースは積む先のブランチ。積む先が main にマージされたら、main を取り込み、ベースを main にして CI からやり直す
- main を取り込んでコンフリクトしたら、コンフリクト解消役が、コンフリクトしたファイルだけを直す
"""

import json
import subprocess
from pathlib import Path

from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.runner.loop import Runner
from tests.helpers import FakeForge, InlineExecutor, make_origin

IMPL = RoleSpec(name="実装役", writable=["*"], protected=[".github"])
RESOLVER = RoleSpec(name="コンフリクト解消役", writable=[])
CI = "test -f src/calc.py && ! grep -rq '^<<<<<<<' src"
FILES = {"src/calc.py": "x = 1\n", "README.md": "# 試し\n"}


def w(path: str, content: str, until: int | None = None, since: int | None = None) -> FakeAction:
    return FakeAction(kind="write", path=path, content=content, until_attempt=until, from_attempt=since)


def task(
    task_id: str,
    impl: list[FakeAction],
    deps: list[str] | None = None,
    stack_on: str | None = None,
    resolve: list[FakeAction] | None = None,
) -> TaskSpec:
    return TaskSpec(
        task_id=task_id,
        title=task_id,
        deps=deps or [],
        stack_on=stack_on,
        nodes=[
            NodeSpec(name="implement", role=IMPL, fake_script=impl),
            NodeSpec(name="pr", kind="pull_request"),
            NodeSpec(name="ci", kind="ci", back_to="implement"),
            NodeSpec(name="sync", kind="sync", role=RESOLVER, fake_script=resolve or [], back_to="ci"),
            NodeSpec(name="merge", kind="merge", back_to="ci"),
        ],
    )


def run(tmp_path: Path, *tasks: TaskSpec) -> tuple[Runner, FakeForge, Path]:
    origin, repo = make_origin(tmp_path, FILES)
    forge = FakeForge(origin, CI)
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=list(tasks)))
    runner = Runner(store=store, repo=repo, home=home, executor=InlineExecutor(), forge=forge, poll_s=0.05)
    runner.run()
    return runner, forge, origin


def main_file(origin: Path, path: str) -> str:
    return subprocess.run(
        ["git", "show", f"main:{path}"], cwd=origin, capture_output=True, text=True, check=True
    ).stdout


def test_a_stacked_task_starts_from_its_base_before_the_base_is_merged(tmp_path: Path) -> None:
    runner, forge, origin = run(
        tmp_path,
        task("T1", [w("src/a.py", "a = 1\n")]),
        task(
            "T2",
            [FakeAction(kind="bash", command="test -f src/a.py"), w("src/b.py", "b = 1\n")],
            deps=["T1"],
            stack_on="T1",
        ),
    )
    assert {t.task_id: t.status for t in runner.store.tasks()} == {"T1": "done", "T2": "done"}
    t2 = next(r for r in runner.store.runs() if r.run_id == "T2-implement")
    t1_pr, t2_pr = (n for n, p in forge.prs.items() if p["branch"] in ("feature/T1", "feature/T2"))
    assert t2.started_at < forge.merged_at[t1_pr]  # T1 のマージを待たずに始めた
    record = json.loads((runner.home / "runs" / "T2-implement" / "record.json").read_text(encoding="utf-8"))
    assert record["outcomes"][0]["ok"] is True  # 最初の操作（test -f src/a.py）が通った＝T1 のファイルがあった
    assert forge.prs[t2_pr]["base"] == "main"  # 最後はベースを main にしてマージした
    assert main_file(origin, "src/a.py") == "a = 1\n"
    assert main_file(origin, "src/b.py") == "b = 1\n"


def test_conflict_with_main_is_resolved_by_the_resolver(tmp_path: Path) -> None:
    # T1 と T2 は並んで動くので、どちらが先にマージされるかは決まらない。後になったほうが解消する
    resolve = [w("src/calc.py", "x = 23\n")]
    runner, _, origin = run(
        tmp_path,
        task("T1", [w("src/calc.py", "x = 2\n")], resolve=resolve),
        task("T2", [w("src/calc.py", "x = 3\n")], resolve=resolve),
    )
    statuses = {t.task_id: t.status for t in runner.store.tasks()}
    assert statuses == {"T1": "done", "T2": "done"}
    resolver_runs = [r for r in runner.store.runs() if r.node_name == "sync"]
    assert len(resolver_runs) == 1
    assert resolver_runs[0].role == "コンフリクト解消役"
    assert main_file(origin, "src/calc.py") == "x = 23\n"


def test_the_resolver_may_only_touch_conflicted_files(tmp_path: Path) -> None:
    resolve = [w("src/calc.py", "x = 23\n"), w("README.md", "書き換えた\n")]
    runner, _, _ = run(
        tmp_path,
        task("T1", [w("src/calc.py", "x = 2\n")], resolve=resolve),
        task("T2", [w("src/calc.py", "x = 3\n")], resolve=resolve),
    )
    sync = [r for r in runner.store.runs() if r.node_name == "sync"]
    assert sync[0].verdict == "out_of_scope"


def test_leftover_conflict_markers_are_not_accepted(tmp_path: Path) -> None:
    left = "<<<<<<< HEAD\nx = 3\n=======\nx = 2\n>>>>>>> origin/main\n"
    resolve = [w("src/calc.py", left, until=1), w("src/calc.py", "x = 23\n", since=2)]
    runner, _, origin = run(
        tmp_path,
        task("T1", [w("src/calc.py", "x = 2\n")], resolve=resolve),
        task("T2", [w("src/calc.py", "x = 3\n")], resolve=resolve),
    )
    sync = [r for r in runner.store.runs() if r.node_name == "sync"]
    assert len(sync) == 2
    assert main_file(origin, "src/calc.py") == "x = 23\n"
