"""既存のリポジトリを取り込む（M9、基本設計書 11.3 節）。

- 依頼（adopt）を受けた fleet は、リポジトリを作らず clone して登録する。Dependabot は既定で扱わない
- 登録したら、取り込みのタスク（A001）を積む。取り込み役が docs/baton/project.json と、無ければ最小の CI を書く
- 取り込みがマージされるまで（main に project.json が無いうちは）、入口の Issue に手を付けない
"""

import json
import threading
from pathlib import Path

from application_creator.adapters import products
from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction
from application_creator.core.plan import Plan
from application_creator.core.products import ProductInfo, ProductRequest, name_from_repo
from application_creator.core.validators import validate
from application_creator.roles import ADOPTION_ID, adoption_task
from application_creator.runner.fleet import Fleet
from application_creator.runner.loop import Runner
from tests.helpers import InlineChecker, make_origin, make_repo
from tests.runner.test_fleet import FakeRunner
from tests.runner.test_improvement import SignalForge

PROJECT = json.dumps({"setup_command": "", "test_command": "python -m pytest -q", "format_command": "true"})
APP = {
    "src/calc.py": "def add(a, b):\n    return a + b\n",
    "tests/test_calc.py": "import sys\nsys.path.insert(0, 'src')\nfrom calc import add\n\n"
    "def test_add():\n    assert add(1, 2) == 3\n",
}


def test_a_repository_name_becomes_a_product_name() -> None:
    assert name_from_repo("Owner/My_Cool.App") == "my-cool-app"
    assert name_from_repo("o/x") == "x-app"  # 短すぎる名前は伸ばす（2 文字以上）
    assert len(name_from_repo("o/" + "a" * 80)) <= 40


def test_an_adopt_request_names_an_existing_repository() -> None:
    request = ProductRequest(name="my-app", title="わたしのアプリ", adopt="Owner/My_App")
    assert request.adopt == "Owner/My_App"
    for bad in ("no-slash", "a/b/c", "o/../x", "o/ space"):
        try:
            ProductRequest(name="my-app", title="t", adopt=bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad} を通してしまった")


def test_the_fleet_clones_and_registers_an_adopted_repository(tmp_path: Path) -> None:
    adopted: list[str] = []

    def adopt_repo(request: ProductRequest, repo: Path) -> tuple[str, str]:
        assert request.adopt is not None
        adopted.append(request.adopt)
        make_repo(repo)
        return f"https://github.com/{request.adopt}", "master"

    def create_repo(request: ProductRequest, repo: Path) -> str:
        raise AssertionError("取り込みでは、リポジトリを作らない")

    runners: dict[str, FakeRunner] = {}

    def make_runner(info: ProductInfo, slots: threading.BoundedSemaphore) -> FakeRunner:
        runners[info.name] = FakeRunner(info.name)
        return runners[info.name]

    fleet = Fleet(tmp_path, make_runner=make_runner, create_repo=create_repo, adopt_repo=adopt_repo, now=lambda: 1.0)
    products.post(tmp_path, ProductRequest(name="my-app", title="わたしのアプリ", adopt="Owner/My_App"))
    fleet.step()
    assert adopted == ["Owner/My_App"]
    info = products.find(tmp_path, "my-app")
    assert info is not None
    assert (info.adopted, info.dependabot, info.base, info.repo_url) == (
        True,
        False,
        "master",
        "https://github.com/Owner/My_App",
    )
    [plan_file] = (products.home_of(tmp_path, "my-app") / "inbox").glob("*.json")
    plan = Plan.model_validate_json(plan_file.read_text(encoding="utf-8"))
    assert [t.task_id for t in plan.tasks] == [ADOPTION_ID]
    assert runners["my-app"].started.wait(5)
    fleet.shutdown()


def test_an_adoption_that_cannot_be_cloned_is_set_aside(tmp_path: Path) -> None:
    def adopt_repo(request: ProductRequest, repo: Path) -> tuple[str, str]:
        raise RuntimeError("404 Not Found")

    fleet = Fleet(
        tmp_path, make_runner=lambda i, s: FakeRunner(i.name), create_repo=lambda r, p: "", adopt_repo=adopt_repo
    )
    products.post(tmp_path, ProductRequest(name="my-app", title="t", adopt="o/my-app"))
    fleet.step()
    assert products.find(tmp_path, "my-app") is None
    assert not products.product_dir(tmp_path, "my-app").exists()
    bad = tmp_path / "inbox" / "products" / "bad"
    assert "404" in "".join(p.read_text(encoding="utf-8") for p in bad.glob("*.txt"))
    fleet.shutdown()


def test_the_adoption_task_writes_only_the_project_file_ci_and_image() -> None:
    task = adoption_task("わたしのアプリ")
    assert task.task_id == ADOPTION_ID
    assert [n.name for n in task.nodes] == ["adopt", "adopt-check", "pr", "ci", "sync", "merge"]
    role = task.nodes[0].role
    assert role is not None
    assert sorted(role.writable) == [".baton/*", ".github/*", "docs/baton/project.json"]
    assert task.branch_type == "chore"


def test_the_adoption_check_needs_the_project_file_an_image_and_ci(tmp_path: Path) -> None:
    assert validate("adopted_project", tmp_path, "docs/baton/project.json") == ["docs/baton/project.json が無い"]
    (tmp_path / "docs" / "baton").mkdir(parents=True)
    (tmp_path / "docs" / "baton" / "project.json").write_text(PROJECT)
    problems = validate("adopted_project", tmp_path, "docs/baton/project.json")
    assert any(".baton/Dockerfile" in p for p in problems)
    assert any(".github/workflows" in p for p in problems)
    (tmp_path / ".baton").mkdir()
    (tmp_path / ".baton" / "Dockerfile").write_text("ARG BASE\nFROM ${BASE}\n")
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text("on: push\n")
    assert validate("adopted_project", tmp_path, "docs/baton/project.json") == []


def adopter_writes(files: dict[str, str]) -> list[FakeAction]:
    return [FakeAction(kind="write", path=rel, content=text) for rel, text in files.items()]


def test_an_adoption_is_merged_and_then_issues_are_taken(tmp_path: Path) -> None:
    origin, repo = make_origin(tmp_path, APP)
    forge = SignalForge(origin, "python -m pytest -q")
    forge.pending_polls = 0
    home = tmp_path / "home"
    r = Runner(
        store=StateStore(home / "state.db"), repo=repo, home=home, executor=InlineChecker(), forge=forge, poll_s=0.01
    )
    issue = forge.open_signal("ボタンを直す", body="押しても動かない")
    r.take_signals(force=True)
    assert r.store.improvement(issue) is None  # main に project.json がまだ無い。手を付けない（error にしない）
    assert forge.issues[issue]["comments"] == []

    task = adoption_task("わたしのアプリ")
    written = {
        "docs/baton/project.json": PROJECT,
        ".baton/Dockerfile": "ARG BASE\nFROM ${BASE}\n",
        ".github/workflows/ci.yml": "on: push\n",
    }
    nodes = [
        n.model_copy(update={"fake_script": adopter_writes(written)}) if n.name == "adopt" else n for n in task.nodes
    ]
    r.store.load_plan(Plan(plan_id=ADOPTION_ID, tasks=[task.model_copy(update={"nodes": nodes})]))
    r.run()
    assert r.store.task_state(ADOPTION_ID).status == "done"
    assert any(p["merged"] for p in forge.prs.values())
    r.take_signals(force=True)
    row = r.store.improvement(issue)
    assert row is not None
    assert row.verdict == "new"
