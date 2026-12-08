"""継続的改善の入口（M7、基本設計書 11 節）：プロダクトの Issue（ラベル baton）→ 仕分け → 改善項目 → 修正 → マージ。

仕分けはプログラムが決める。新しい失敗だけを改善項目（K001 …）にして、起票役 → 標準のタスクの流れで直す。
"""

import json
from pathlib import Path

from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, TaskSpec
from application_creator.roles import improvement_task
from application_creator.runner.loop import Runner
from tests.helpers import FakeForge, InlineChecker, make_origin

E2E_LOG = "FAILED tests/test_calc.py::test_add - AssertionError\n"
EMU_LOG = "operation PutBucketLifecycle is scaffolded but not implemented in this emulator\n"
PROJECT = json.dumps({"test_command": "python -m pytest -q", "format_command": "true"})


def out(data: object) -> FakeAction:
    return FakeAction(kind="output", content=json.dumps(data, ensure_ascii=False))


ITEM = {
    "actionable": True,
    "title": "足し算を直す",
    "reproduce": "test_add が落ちる",
    "expected": "add(1, 2) は 3",
    "scope": "src/calc.py",
}


class SignalForge(FakeForge):
    """入口の Issue と、ワークフローの実行のログも持つ。"""

    def __init__(self, origin: Path, ci_command: str) -> None:
        super().__init__(origin, ci_command)
        self.logs: dict[int, str] = {}
        self.labels: dict[int, list[str]] = {}
        self.signal_calls = 0

    def open_signal(self, title: str, log: str | None = None, body: str = "") -> int:
        n = len(self.issues) + len(self.prs) + 1
        if log is not None:
            self.logs[1000 + n] = log
            body = f"{body}\n<!-- baton-run: {1000 + n} -->"
        self.issues[n] = {"title": title, "body": body, "comments": [], "open": True, "signal": True}
        return n

    def signals(self) -> list[dict[str, object]]:
        self.signal_calls += 1
        return [
            {"number": n, "title": i["title"], "body": i["body"]}
            for n, i in self.issues.items()
            if i.get("signal") and i["open"]
        ]

    def run_log(self, run_id: int) -> str:
        return self.logs[run_id]

    def add_label(self, issue: int, label: str) -> None:
        self.labels.setdefault(issue, []).append(label)


def make_improvement(item: dict[str, object]):  # type: ignore[no-untyped-def]
    """起票役は作り物。直す役は src/calc.py を直す 1 つの役（PR・CI・マージは本物の流れ）。"""

    def build(item_id: str, title: str, signal: str, test_command: str) -> TaskSpec:
        task = improvement_task(item_id, title, signal, test_command)
        fix = FakeAction(kind="write", path="src/calc.py", content="def add(a, b):\n    return a + b\n")
        nodes = [
            task.nodes[0].model_copy(update={"fake_script": [out(item)]}),
            NodeSpec(name="implement", role=RoleSpec(name="実装役", writable=["src/*"]), fake_script=[fix]),
            *(n for n in task.nodes if n.kind in ("pull_request", "ci", "merge")),
        ]
        return task.model_copy(update={"nodes": nodes})

    return build


def setup(tmp_path: Path, item: dict[str, object] = ITEM) -> tuple[Runner, SignalForge]:
    files = {
        "src/calc.py": "def add(a, b):\n    return a - b\n",
        "tests/test_calc.py": "import sys\nsys.path.insert(0, 'src')\nfrom calc import add\n\n"
        "def test_add():\n    assert add(1, 2) == 3\n",
        "docs/baton/project.json": PROJECT,
    }
    origin, repo = make_origin(tmp_path, files)
    forge = SignalForge(origin, "python -m pytest -q")
    forge.pending_polls = 0
    home = tmp_path / "home"
    runner = Runner(
        store=StateStore(home / "state.db"),
        repo=repo,
        home=home,
        executor=InlineChecker(),
        forge=forge,
        poll_s=0.01,
        make_improvement=make_improvement(item),
    )
    return runner, forge


def test_a_new_failure_is_filed_fixed_and_merged_closing_the_signal(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    n = forge.open_signal("E2E が main で落ちた", E2E_LOG)
    r.take_signals()
    r.run()
    row = r.store.improvement(n)
    assert row is not None
    assert (row.verdict, row.task_id, row.kind) == ("new", "K001", "test")
    assert r.store.task_state("K001").status == "done"
    pr = next(p for p in forge.prs.values())
    assert pr["merged"] is True
    assert f"Closes #{n}" in str(pr["body"])
    assert forge.issues[n]["open"] is False
    # 入口の中身（Issue とログ）と、起票役の改善項目は、リポジトリに残る
    folder = r.home / "work" / "K001" / "docs" / "baton" / "improvements" / "K001"
    assert "test_add" in (folder / "signal.md").read_text(encoding="utf-8")
    assert "足し算を直す" in (folder / "item.md").read_text(encoding="utf-8")


def test_the_filer_reads_the_signal_and_returns_an_item(tmp_path: Path) -> None:
    task = improvement_task("K001", "E2E が落ちた", "# 入口\n", "pytest")
    assert task.nodes[0].kind == "file"
    assert task.nodes[0].role is not None
    assert task.nodes[0].role.writable == []
    assert task.branch_type == "fix"
    assert "docs/baton/improvements/K001/signal.md" in task.seed
    assert [n.name for n in task.nodes][1:] == [
        "design",
        "tests",
        "tests-fail",
        "implement",
        "pr",
        "ci",
        "sync",
        "merge",
    ]


def test_emulator_unsupported_is_labelled_and_not_fixed(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    n = forge.open_signal("E2E が main で落ちた", EMU_LOG)
    r.take_signals()
    row = r.store.improvement(n)
    assert row is not None
    assert (row.verdict, row.task_id) == ("emulator_unsupported", None)
    assert forge.labels[n] == ["emulator-unsupported"]
    assert "エミュレーター" in str(forge.issues[n]["comments"])
    assert r.store.tasks() == []


def test_the_same_failure_while_it_is_being_fixed_is_linked_and_closed(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    first = forge.open_signal("E2E が main で落ちた", E2E_LOG)
    r.take_signals()
    second = forge.open_signal("ベンチマークが悪くなった", E2E_LOG)
    r.take_signals(force=True)
    row = r.store.improvement(second)
    assert row is not None
    assert (row.verdict, row.related, row.task_id) == ("duplicate", first, None)
    assert forge.issues[second]["open"] is False
    assert f"#{first}" in str(forge.issues[second]["comments"])
    assert [t.task_id for t in r.store.tasks()] == ["K001"]


def test_a_failure_that_comes_back_after_its_fix_waits_for_a_person(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    first = forge.open_signal("E2E が main で落ちた", E2E_LOG)
    r.take_signals()
    r.run()
    again = forge.open_signal("E2E が main で落ちた", E2E_LOG)
    r.take_signals(force=True)
    row = r.store.improvement(again)
    assert row is not None
    assert (row.verdict, row.related) == ("repeat", first)
    assert forge.issues[again]["open"] is True  # 人が見る
    assert "繰り返し" in str(forge.issues[again]["comments"])
    assert [t.task_id for t in r.store.tasks()] == ["K001"]


def test_a_person_written_issue_is_fingerprinted_from_its_text(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    n = forge.open_signal("本番で 500 が出る", body="GET /items で 500。ログ：KeyError: 'id'")
    r.take_signals()
    row = r.store.improvement(n)
    assert row is not None
    assert row.verdict == "new"
    signal = r.store.task_spec("K001").seed["docs/baton/improvements/K001/signal.md"]
    assert "KeyError" in signal


def test_signals_are_read_at_most_once_per_interval(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    r.take_signals()
    r.take_signals()
    assert forge.signal_calls == 1
    r.take_signals(force=True)
    assert forge.signal_calls == 2


def test_an_item_the_filer_cannot_act_on_waits_for_a_person(tmp_path: Path) -> None:
    item = {**ITEM, "actionable": False, "reason": "外のサービスが落ちていた"}
    r, forge = setup(tmp_path, item)
    n = forge.open_signal("E2E が main で落ちた", E2E_LOG)
    r.take_signals()
    r.run()
    assert r.store.task_state("K001").status == "waiting_human"
    assert "外のサービスが落ちていた" in r.store.progress("K001").reason
    assert "外のサービスが落ちていた" in str(forge.issues[n]["comments"])
    assert forge.issues[n]["open"] is True
