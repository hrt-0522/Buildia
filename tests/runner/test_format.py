"""役のあとに、ランナーがプロダクトの書式を整える（M5 の Mac の確かめで見つかった穴）。

書式や lint の自動の直しは決まった手順なので、役の注意に任せず、プログラムがかける。
土台役が docs/baton/project.json の format_command に書いたコマンドを、役が変えたファイルにだけ効かせる。
直せない lint のエラーが残れば、その役に知らせてやり直させる。
"""

import json
import subprocess
from pathlib import Path

from buildia.adapters.state import StateStore
from buildia.core.models import FakeAction, RoleSpec
from buildia.core.plan import NodeSpec, Plan, TaskSpec
from buildia.runner.loop import Runner
from tests.helpers import InlineChecker, make_repo

ROLE = RoleSpec(name="実装役", writable=["src/*"])
TESTS = RoleSpec(name="テスト作成役", writable=["tests/*"])
# 行末の空白を消す「書式」。BAD という語があれば直せない lint のエラーにする
FORMAT = "for f in $(git ls-files -mo --exclude-standard); do sed -i 's/ *$//' \"$f\"; done; ! grep -rn BAD src"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def run(
    tmp_path: Path,
    actions: list[FakeAction],
    project: dict[str, str] | None,
    before: list[FakeAction] | None = None,
    role: RoleSpec = ROLE,
) -> Runner:
    repo = make_repo(tmp_path / "repo")
    # main にあって、このタスクが触らないファイル（書式が崩れていても、直さない）
    (repo / "src").mkdir()
    (repo / "src" / "other.py").write_text("other = 1   \n", encoding="utf-8")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "other")
    seed = {"docs/baton/project.json": json.dumps(project)} if project is not None else {}
    home = tmp_path / "home"
    nodes = [NodeSpec(name="implement", role=role, fake_script=actions)]
    if before is not None:
        nodes.insert(0, NodeSpec(name="tests", role=TESTS, fake_script=before))
    task = TaskSpec(task_id="T1", seed=seed, nodes=nodes)
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[task]))
    runner = Runner(store=store, repo=repo, home=home, executor=InlineChecker())
    runner.run()
    return runner


def w(content: str, until: int | None = None, since: int | None = None) -> FakeAction:
    return FakeAction(kind="write", path="src/a.py", content=content, until_attempt=until, from_attempt=since)


def test_the_role_output_is_formatted_before_the_commit(tmp_path: Path) -> None:
    r = run(tmp_path, [w("a = 1   \n")], {"test_command": "true", "format_command": FORMAT})
    worktree = r.home / "work" / "T1"
    assert r.store.tasks()[0].status == "done"
    assert git(worktree, "show", "HEAD:src/a.py") == "a = 1\n"
    assert git(worktree, "status", "--porcelain") == ""


def test_files_the_role_did_not_change_are_left_alone(tmp_path: Path) -> None:
    r = run(
        tmp_path,
        [w("a = 1   \n")],
        {"test_command": "true", "format_command": FORMAT + "; sed -i 's/ *$//' src/other.py"},
    )
    worktree = r.home / "work" / "T1"
    assert git(worktree, "show", "HEAD:src/other.py") == "other = 1   \n"
    assert git(worktree, "status", "--porcelain") == ""


def test_errors_the_formatter_cannot_fix_go_back_to_the_role(tmp_path: Path) -> None:
    r = run(
        tmp_path,
        [w("BAD = 1\n", until=1), w("good = 1\n", since=2)],
        {"test_command": "true", "format_command": FORMAT},
    )
    assert r.store.tasks()[0].status == "done"
    assert [x.run_id for x in r.store.runs()] == ["T1-implement", "T1-implement-2"]
    second = json.loads((r.home / "runs" / "T1-implement-2" / "run.json").read_text(encoding="utf-8"))
    assert "src/a.py:1:BAD = 1" in second["prompt"]
    assert git(r.home / "work" / "T1", "show", "HEAD:src/a.py") == "good = 1\n"


def test_without_a_format_command_nothing_changes(tmp_path: Path) -> None:
    for project in (None, {"test_command": "true"}):
        r = run(tmp_path / str(project is None), [w("a = 1   \n")], project)
        assert git(r.home / "work" / "T1", "show", "HEAD:src/a.py") == "a = 1   \n"


def test_files_of_earlier_roles_in_the_task_are_formatted_again(tmp_path: Path) -> None:
    """M5 の Mac の確かめで起きたこと：import の並べ方（isort）は、import する先のモジュールがあるかで変わる。
    テスト作成役のあと（モジュールがまだ無い）では正しかったテストのファイルが、実装役がモジュールを作ると、
    CI で落ちる。そこで、このタスクで変えたファイルには、毎回かけ直す。
    """
    fmt = "if [ -f src/a.py ]; then sed -i 's/third-party/first-party/' tests/t.py; fi"
    tests = [FakeAction(kind="write", path="tests/t.py", content="third-party\n")]
    r = run(tmp_path, [w("a = 1\n")], {"test_command": "true", "format_command": fmt}, before=tests)
    worktree = r.home / "work" / "T1"
    assert r.store.tasks()[0].status == "done"
    assert git(worktree, "show", "HEAD:tests/t.py") == "first-party\n"
    assert git(worktree, "status", "--porcelain") == ""


SETUP = "mkdir -p .tools && touch .tools/ready"
NEEDS_SETUP = "test -f .tools/ready"  # 依存を入れていないと動かない検査（tsc が無い、の代わり）


def test_the_setup_command_runs_before_the_format_command(tmp_path: Path) -> None:
    """lightcycle（TypeScript）で見つかった穴：新しい作業ツリーには node_modules が無く、書式の検査が
    「tsc: not found」で落ち続けた。土台役が書いた setup_command（依存を入れる）を、先に動かす。
    """
    project = {"test_command": "true", "format_command": NEEDS_SETUP, "setup_command": SETUP}
    ignore = FakeAction(kind="write", path=".gitignore", content=".tools/\n")
    r = run(tmp_path, [w("a = 1\n"), ignore], project, role=RoleSpec(name="土台役", writable=["*"]))
    assert r.store.tasks()[0].status == "done"


def test_a_change_only_to_buildia_documents_is_not_formatted(tmp_path: Path) -> None:
    """詳細設計役は docs/baton/ だけを書く。プロダクトの書式の検査は、まだかけない。"""
    design = FakeAction(kind="write", path="docs/baton/tasks/T1/design.md", content="# 設計\n")
    designer = RoleSpec(name="詳細設計役", writable=["docs/baton/tasks/T1/*"])
    r = run(tmp_path, [design], {"test_command": "true", "format_command": "false"}, role=designer)
    assert r.store.tasks()[0].status == "done"


def test_the_setup_command_runs_before_the_tests_must_fail_gate(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    project = {"test_command": "true", "setup_command": SETUP}
    task = TaskSpec(
        task_id="T1",
        seed={"docs/baton/project.json": json.dumps(project), ".gitignore": ".tools/\n"},
        nodes=[
            NodeSpec(name="tests", role=TESTS, fake_script=[FakeAction(kind="write", path="tests/t.sh", content="")]),
            # 依存が入っていれば「テストが落ちる」、入っていなければ通ってしまう（ゲートで止まる）
            NodeSpec(name="tests-fail", kind="tests_must_fail", command="! test -f .tools/ready", back_to="tests"),
        ],
    )
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[task]))
    Runner(store=store, repo=repo, home=home, executor=InlineChecker()).run()
    assert store.tasks()[0].status == "done"


def test_the_formatter_runs_without_the_ruff_cache(tmp_path: Path) -> None:
    """作業ツリーの .ruff_cache に古い「問題なし」が残ると、前の役のファイルを見直さない（#248）。"""
    r = run(tmp_path, [w("a = 1\n")], {"test_command": "true", "format_command": '[ "$RUFF_NO_CACHE" = true ]'})
    assert r.store.tasks()[0].status == "done"
