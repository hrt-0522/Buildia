"""結合タスクの「テストが先に落ちる」ゲート（M5 の 3 回目の Mac の確かめで見つかった穴）。

結合タスクは、ほかのすべてのタスクの後に動くので、E2E テストを書いた時点で、機能はもう main にある。
そのため、今の main ではテストが通ってしまい、ゲートで止まった。
結合タスクのテストは、**この機能の実装が無い状態**（機能の設計物と土台が main に入ったときのコミット）に重ねて動かし、
そこで落ちることを確かめる。何も検査しないテストは、そこでも通るので止まる。
"""

import json
import subprocess
import time
from dataclasses import replace
from pathlib import Path

from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.runner.loop import Runner
from tests.helpers import InlineChecker, make_repo

ID = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
TESTS = RoleSpec(name="テスト作成役", writable=["tests/*", "docs/baton/tasks/T9/*"])
IMPL = RoleSpec(name="実装役", writable=["src/*"])


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *ID, *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def run(tmp_path: Path, test: str, fail_base: bool) -> tuple[Runner, str]:
    repo = make_repo(tmp_path / "repo")
    before = git(repo, "rev-parse", "HEAD")  # 機能の実装が無い状態
    (repo / "src").mkdir()
    (repo / "src" / "feature.txt").write_text("できた\n", encoding="utf-8")  # ほかのタスクがもう入れた実装
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "feature")
    writes = [
        FakeAction(kind="write", path="docs/baton/tasks/T9/design.md", content="# 詳細設計\n"),
        FakeAction(kind="write", path="tests/t.sh", content=test),
    ]
    task = TaskSpec(
        task_id="T9",
        fail_base=before if fail_base else None,
        nodes=[
            NodeSpec(name="tests", role=TESTS, fake_script=writes),
            NodeSpec(name="tests-fail", kind="tests_must_fail", command="sh tests/t.sh", back_to="tests"),
            NodeSpec(name="implement", role=IMPL, fake_script=[]),
        ],
    )
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[task]))
    runner = Runner(store=store, repo=repo, home=home, executor=InlineChecker())
    runner.run()
    return runner, before


def test_integration_tests_must_fail_where_the_feature_is_missing(tmp_path: Path) -> None:
    r, _ = run(tmp_path, "test -f src/feature.txt\n", fail_base=True)
    assert [(t.task_id, t.status) for t in r.store.tasks()] == [("T9", "done")]
    # 確かめに使った一時の作業ツリーは片付けてある
    assert sorted(p.name for p in (r.home / "work").iterdir()) == ["T9"]


def test_without_the_base_the_same_tests_are_stopped(tmp_path: Path) -> None:
    """今までの形（今の main で確かめる）では、結合タスクのテストは通ってしまい、止まる（Mac で起きたこと）。"""
    r, _ = run(tmp_path, "test -f src/feature.txt\n", fail_base=False)
    assert r.store.tasks()[0].status == "waiting_human"


def test_tests_that_check_nothing_are_still_stopped(tmp_path: Path) -> None:
    r, before = run(tmp_path, "true\n", fail_base=True)
    assert r.store.tasks()[0].status == "waiting_human"
    second = json.loads((r.home / "runs" / "T9-tests-2" / "run.json").read_text(encoding="utf-8"))
    assert "この機能の実装が無い状態" in second["prompt"]
    assert before[:12] in second["prompt"]


def test_a_stacked_integration_task_does_not_carry_its_parents_implementation(tmp_path: Path) -> None:
    """M7 の Mac の確かめで見つかった穴：結合タスクが、まだマージされていない依存先（T2）のブランチに積んであると、
    T2 の実装まで「このタスクで変えたファイル」として重ねていた。テストが通ってしまい、ゲートで回り続けた。
    重ねるのは、このタスクの役（テスト作成役・詳細設計役）が書いたものだけにする。
    """
    repo = make_repo(tmp_path / "repo")
    before = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "feature/T2")
    (repo / "src").mkdir()
    (repo / "src" / "feature.txt").write_text("できた\n", encoding="utf-8")  # T2 の実装（まだ main に無い）
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "T2")
    git(repo, "checkout", "-q", "main")
    writes = [FakeAction(kind="write", path="tests/t.sh", content="test -f src/feature.txt\n")]
    parent = TaskSpec(
        task_id="T2",
        nodes=[
            NodeSpec(name="implement", role=IMPL, fake_script=[]),
            NodeSpec(name="ci", kind="ci", back_to="implement"),
        ],
    )
    task = TaskSpec(
        task_id="T9",
        deps=["T2"],
        stack_on="T2",
        fail_base=before,
        nodes=[
            NodeSpec(name="tests", role=TESTS, fake_script=writes),
            NodeSpec(name="tests-fail", kind="tests_must_fail", command="sh tests/t.sh", back_to="tests"),
            NodeSpec(name="implement", role=IMPL, fake_script=[]),
        ],
    )
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[parent, task]))
    store.set_progress("T2", replace(store.progress("T2"), head_sha="x", poll_at=time.time() + 3600))
    store.go_to("T2", 1)
    runner = Runner(store=store, repo=repo, home=home, executor=InlineChecker())
    runner.sleep = lambda _s: runner.stop.set()  # T2 の CI を待つところで止める
    runner.run()
    assert store.task_state("T9").status == "done"
