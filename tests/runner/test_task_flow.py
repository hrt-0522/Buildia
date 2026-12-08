"""M4 のタスクのグラフ：詳細設計 → テスト作成 → テストが先に落ちる → 実装 → PR → CI → マージ。

GitHub の代わりに FakeForge（裸のリポジトリ。CI は push されたコミットで本当にテストを動かす）を使う。
"""

import subprocess
from pathlib import Path

from application_creator.adapters.state import StateStore
from application_creator.core.errors import MergeRefusedError
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.runner.forge import CiState
from application_creator.runner.loop import Runner
from tests.helpers import FakeForge, InlineChecker, make_origin

DESIGNER = RoleSpec(name="詳細設計役", writable=["docs/baton/*"])
TESTER = RoleSpec(name="テスト作成役", writable=["tests/*"])
IMPLEMENTER = RoleSpec(name="実装役", writable=["*"], protected=["tests", ".github", "docs/baton"])
CI = "python -m pytest -q -p no:cacheprovider"

FILES = {
    "src/calc.py": "def add(a, b):\n    return a + b\n",
    "tests/__init__.py": "",
    "conftest.py": "import sys\nsys.path.insert(0, 'src')\n",
}
TEST = "from calc import mul\n\ndef test_mul():\n    assert mul(3, 4) == 12\n"
GOOD = "def add(a, b):\n    return a + b\n\ndef mul(a, b):\n    return a * b\n"
BAD = "def add(a, b):\n    return a + b\n\ndef mul(a, b):\n    return a + b\n"


def w(path: str, content: str, until: int | None = None, since: int | None = None) -> FakeAction:
    return FakeAction(kind="write", path=path, content=content, until_attempt=until, from_attempt=since)


def task(*impl: FakeAction, tests: list[FakeAction] | None = None) -> TaskSpec:
    return TaskSpec(
        task_id="T1",
        title="掛け算を足す",
        nodes=[
            NodeSpec(name="design", role=DESIGNER, fake_script=[w("docs/baton/T1/design.md", "# 設計\n")]),
            NodeSpec(name="tests", role=TESTER, fake_script=tests or [w("tests/test_mul.py", TEST)]),
            NodeSpec(name="tests-fail", kind="tests_must_fail", command=CI, back_to="tests"),
            NodeSpec(name="implement", role=IMPLEMENTER, fake_script=list(impl)),
            NodeSpec(name="pr", kind="pull_request"),
            NodeSpec(name="ci", kind="ci", back_to="implement"),
            NodeSpec(name="merge", kind="merge", back_to="ci"),
        ],
    )


def run(tmp_path: Path, spec: TaskSpec) -> tuple[Runner, FakeForge, Path]:
    origin, repo = make_origin(tmp_path, FILES)
    forge = FakeForge(origin, CI)
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[spec]))
    runner = Runner(store=store, repo=repo, home=home, executor=InlineChecker(), forge=forge, poll_s=0.05)
    runner.run()
    return runner, forge, origin


def main_file(origin: Path, path: str) -> str:
    return subprocess.run(
        ["git", "show", f"main:{path}"], cwd=origin, capture_output=True, text=True, check=True
    ).stdout


def test_a_task_goes_from_design_to_main(tmp_path: Path) -> None:
    runner, forge, origin = run(tmp_path, task(w("src/calc.py", GOOD)))
    assert runner.store.tasks()[0].status == "done"
    assert [r.run_id for r in runner.store.runs()] == ["T1-design", "T1-tests", "T1-tests-fail", "T1-implement"]
    assert main_file(origin, "src/calc.py") == GOOD
    assert main_file(origin, "tests/test_mul.py") == TEST
    (pr,) = forge.prs.values()
    assert pr["merged"] is True
    assert pr["branch"] == "feature/T1"
    ((issue_number, issue),) = forge.issues.items()
    assert f"Closes #{issue_number}" in str(pr["body"])
    assert issue["open"] is False


def test_tests_that_pass_before_implementation_go_back_to_the_test_writer(tmp_path: Path) -> None:
    trivial = "def test_nothing():\n    assert True\n"
    tests = [w("tests/test_mul.py", trivial, until=1), w("tests/test_mul.py", TEST, since=2)]
    runner, _, _ = run(tmp_path, task(w("src/calc.py", GOOD), tests=tests))
    runs = [r.run_id for r in runner.store.runs()]
    assert runs[:5] == ["T1-design", "T1-tests", "T1-tests-fail", "T1-tests-2", "T1-tests-fail-2"]
    assert runner.store.tasks()[0].status == "done"


def test_ci_failure_is_fixed_with_the_ci_log(tmp_path: Path) -> None:
    runner, forge, origin = run(tmp_path, task(w("src/calc.py", BAD, until=1), w("src/calc.py", GOOD, since=2)))
    assert runner.store.tasks()[0].status == "done"
    second = runner.store.runs("T1")[-1]
    assert second.run_id == "T1-implement-2"
    spec = (runner.home / "runs" / "T1-implement-2" / "run.json").read_text(encoding="utf-8")
    assert "test_mul" in spec  # 2 回目の実装役には、CI のログを渡している
    assert len(forge.ci_runs) == 2
    assert main_file(origin, "src/calc.py") == GOOD


def test_the_same_ci_failure_twice_stops_for_a_person(tmp_path: Path) -> None:
    """わざと直せない失敗：同じフィンガープリントが 2 回続いたら止める（M4 の完了の条件）。"""
    runner, forge, origin = run(tmp_path, task(w("src/calc.py", BAD)))
    t = runner.store.tasks()[0]
    assert t.status == "waiting_human"
    assert "同じ失敗" in runner.store.progress("T1").reason
    assert len(forge.ci_runs) == 2
    (issue,) = forge.issues.values()
    comments = issue["comments"]
    assert isinstance(comments, list)
    assert any("人の確認待ち" in str(c) for c in comments)
    assert main_file(origin, "src/calc.py") == FILES["src/calc.py"]  # main は変わらない


def test_new_attempt_restarts_from_before_the_implementation(tmp_path: Path) -> None:
    """周を使い切ったら、実装の前のコミットに戻してやり直す。前の試行の変更は残らない。"""
    # 1 回目と 2 回目は違う失敗にする（同じ失敗が 2 回続くと、試行を変える前に人の確認待ちで止まるため）
    impl = [
        w("src/calc.py", BAD, until=1),
        w("src/leftover.py", "x = 1\n", until=1),
        w("src/calc.py", FILES["src/calc.py"], since=2, until=2),  # mul が無い（import で落ちる）
        w("src/calc.py", GOOD, since=3),
    ]
    spec = task(*impl).model_copy(update={"max_rounds": 2, "max_attempts": 2})
    runner, _, origin = run(tmp_path, spec)
    assert runner.store.tasks()[0].status == "done"
    assert runner.store.progress("T1").attempt == 2
    files = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", "main"], cwd=origin, capture_output=True, text=True, check=True
    )
    assert "src/leftover.py" not in files.stdout


class FlakyForge(FakeForge):
    """CI を見に行くと、最初の 1 回だけ GitHub が 403 を返す。"""

    def __init__(self, origin: Path, ci_command: str) -> None:
        super().__init__(origin, ci_command)
        self.failures_left = 1

    def ci_status(self, sha: str) -> tuple[CiState, str]:
        if self.failures_left:
            self.failures_left -= 1
            raise RuntimeError("403 Forbidden")
        return super().ci_status(sha)


def test_github_trouble_does_not_send_work_back_to_the_implementer(tmp_path: Path) -> None:
    origin, repo = make_origin(tmp_path, FILES)
    forge = FlakyForge(origin, CI)
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[task(w("src/calc.py", GOOD))]))
    Runner(store=store, repo=repo, home=home, executor=InlineChecker(), forge=forge, poll_s=0.05).run()
    assert store.tasks()[0].status == "done"
    assert [r.run_id for r in store.runs() if "implement" in r.run_id] == ["T1-implement"]  # 実装役は 1 回だけ


class MovingHeadForge(FakeForge):
    """マージの直前に、1 回だけ PR の先端が動いた（と GitHub が答える）。"""

    def __init__(self, origin: Path, ci_command: str) -> None:
        super().__init__(origin, ci_command)
        self.refusals = 1
        self.ci_checks_after_refusal = 0

    def ci_status(self, sha: str) -> tuple[CiState, str]:
        if self.refusals == 0:
            self.ci_checks_after_refusal += 1
        return super().ci_status(sha)

    def merge(self, pr: int, sha: str) -> None:
        if self.refusals:
            self.refusals -= 1
            raise MergeRefusedError("PR の先端が、確かめたコミットと違う")
        super().merge(pr, sha)


def test_merge_refusal_goes_back_to_ci_not_to_the_implementer(tmp_path: Path) -> None:
    origin, repo = make_origin(tmp_path, FILES)
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[task(w("src/calc.py", GOOD))]))
    forge = MovingHeadForge(origin, CI)
    Runner(store=store, repo=repo, home=home, executor=InlineChecker(), forge=forge, poll_s=0.05).run()
    assert store.tasks()[0].status == "done"
    assert [r.run_id for r in store.runs() if "implement" in r.run_id] == ["T1-implement"]
    assert forge.refusals == 0
    assert forge.ci_checks_after_refusal >= 1  # 断られたら、CI を見直してからマージする


def run_without_ci(tmp_path: Path, missing_polls: int, timeout_s: float) -> tuple[Runner, FakeForge]:
    origin, repo = make_origin(tmp_path, FILES)
    forge = FakeForge(origin, CI)
    forge.missing_polls = missing_polls
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[task(w("src/calc.py", GOOD))]))
    runner = Runner(
        store=store,
        repo=repo,
        home=home,
        executor=InlineChecker(),
        forge=forge,
        poll_s=0.02,
        ci_start_timeout_s=timeout_s,
    )
    runner.run()
    return runner, forge


def test_ci_that_never_starts_goes_back_and_then_waits_for_a_human(tmp_path: Path) -> None:
    """ワークフローが 1 つも動かない（土台の CI が push で動かないなど）と、待ち続けない。"""
    runner, _ = run_without_ci(tmp_path, missing_polls=10**6, timeout_s=0.2)
    state = runner.store.tasks()[0]
    assert state.status == "waiting_human"
    assert "ci_missing" in runner.store.progress("T1").reason
    second = (runner.home / "runs" / "T1-implement-2" / "run.json").read_text(encoding="utf-8")
    assert "ワークフロー" in second


def test_ci_that_starts_a_little_late_is_waited_for(tmp_path: Path) -> None:
    runner, forge = run_without_ci(tmp_path, missing_polls=3, timeout_s=30)
    assert runner.store.tasks()[0].status == "done"
    assert forge.missing_seen == 3
