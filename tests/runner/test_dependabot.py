"""Dependabot の PR（M7、基本設計書 11.1 節）：CI が通ればランナーがマージし、落ちたら改善項目（実装から）にする。"""

import json
import subprocess
from pathlib import Path

from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction
from application_creator.roles import dependency_task
from application_creator.runner.loop import Runner
from tests.helpers import FakeForge, InlineChecker, make_origin

PROJECT = json.dumps({"test_command": "python -m pytest -q", "format_command": "true"})
FILES = {
    "vendor/lib.py": "def plus(a, b):\n    return a + b\n",
    "src/calc.py": "import sys\nsys.path.insert(0, 'vendor')\nfrom lib import plus\n\n"
    "def add(a, b):\n    return plus(a, b)\n",
    "tests/test_calc.py": "import sys\nsys.path.insert(0, 'src')\nfrom calc import add\n\n"
    "def test_add():\n    assert add(1, 2) == 3\n",
    "docs/baton/project.json": PROJECT,
}


class BotForge(FakeForge):
    def __init__(self, origin: Path, ci_command: str) -> None:
        super().__init__(origin, ci_command)
        self.closed: dict[int, str] = {}

    def open_dependabot(self, branch: str, files: dict[str, str]) -> int:
        work = self.origin.parent / f"bot-{branch.replace('/', '-')}"
        subprocess.run(["git", "clone", "-q", str(self.origin), str(work)], check=True)
        for rel, text in files.items():
            (work / rel).write_text(text)
        ident = ["-c", "user.name=bot", "-c", "user.email=bot@example.com"]
        subprocess.run(["git", *ident, "commit", "-qam", "Bump lib"], cwd=work, check=True)
        subprocess.run(["git", "push", "-q", "origin", f"HEAD:refs/heads/{branch}"], cwd=work, check=True)
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=work, capture_output=True, text=True, check=True)
        n = len(self.issues) + len(self.prs) + 1
        self.prs[n] = {
            "branch": branch,
            "title": "Bump lib from 1 to 2",
            "body": "",
            "merged": False,
            "base": "main",
            "bot": True,
            "sha": sha.stdout.strip(),
            "open": True,
        }
        self.issues[n] = {"title": "PR", "body": "", "comments": [], "open": True}  # PR にもコメントが書ける
        return n

    def dependabot_prs(self) -> list[dict[str, object]]:
        return [
            {"number": n, "title": p["title"], "branch": p["branch"], "sha": p["sha"]}
            for n, p in self.prs.items()
            if p.get("bot") and p["open"] and not p["merged"]
        ]

    def close_pr(self, pr: int, body: str) -> None:
        self.closed[pr] = body
        self.prs[pr]["open"] = False


FIX = FakeAction(
    kind="write",
    path="src/calc.py",
    content="import sys\nsys.path.insert(0, 'vendor')\nfrom lib import add_numbers\n\n"
    "def add(a, b):\n    return add_numbers(a, b)\n",
)


def make_dependency(item_id: str, title: str, signal: str, test_command: str, branch: str, pr: int):  # type: ignore[no-untyped-def]
    task = dependency_task(item_id, title, signal, test_command, branch, pr)
    nodes = [n.model_copy(update={"fake_script": [FIX]}) if n.name == "implement" else n for n in task.nodes]
    return task.model_copy(update={"nodes": nodes})


def setup(tmp_path: Path) -> tuple[Runner, BotForge]:
    origin, repo = make_origin(tmp_path, FILES)
    forge = BotForge(origin, "python -m pytest -q")
    forge.pending_polls = 0
    home = tmp_path / "home"
    runner = Runner(
        store=StateStore(home / "state.db"),
        repo=repo,
        home=home,
        executor=InlineChecker(),
        forge=forge,
        poll_s=0.01,
        make_dependency=make_dependency,
    )
    return runner, forge


def test_a_passing_dependabot_pr_is_merged_by_the_runner(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    pr = forge.open_dependabot("dependabot/pip/lib-2", {"vendor/lib.py": "def plus(a, b):\n    return b + a\n"})
    r.take_signals()
    assert forge.prs[pr]["merged"] is True
    row = r.store.improvement(pr)
    assert row is not None
    assert (row.verdict, row.task_id) == ("dependency_merged", None)
    assert r.store.tasks() == []


def test_a_failing_dependabot_pr_becomes_an_improvement_that_starts_at_implement(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    renamed = {"vendor/lib.py": "def add_numbers(a, b):\n    return a + b\n"}
    pr = forge.open_dependabot("dependabot/pip/lib-2", renamed)
    r.take_signals()
    assert forge.prs[pr]["merged"] is False
    row = r.store.improvement(pr)
    assert row is not None
    assert (row.verdict, row.task_id) == ("dependency_failed", "K001")
    issue = row.related
    assert issue is not None
    assert "Bump lib" in str(forge.issues[issue]["body"])
    spec = r.store.task_spec("K001")
    assert spec.nodes[0].name == "implement"
    assert spec.branch_type == "chore"
    r.run()
    assert r.store.task_state("K001").status == "done"
    fix = next(p for n, p in forge.prs.items() if n != pr)
    assert fix["merged"] is True
    assert f"Closes #{issue}" in str(fix["body"])
    # 直した PR は Dependabot の変更の上に積んである。Dependabot の PR は閉じる（マージしない）
    main_lib = subprocess.run(
        ["git", "show", "main:vendor/lib.py"], cwd=forge.origin, capture_output=True, text=True, check=True
    ).stdout
    assert "add_numbers" in main_lib
    assert pr in forge.closed
    assert forge.issues[issue]["open"] is False


def test_a_dependabot_pr_whose_ci_is_still_running_is_looked_at_again_later(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    pr = forge.open_dependabot("dependabot/pip/lib-2", {"vendor/lib.py": "def plus(a, b):\n    return b + a\n"})
    forge.pending_polls = 1
    r.take_signals()
    assert r.store.improvement(pr) is None
    r.take_signals(force=True)
    assert forge.prs[pr]["merged"] is True
