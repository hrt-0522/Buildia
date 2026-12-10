"""機能を始めるところ：要求書を残す、プロダクトのリポジトリを作る、作業ツリーごとのイメージ（M5）。"""

import subprocess
from pathlib import Path

import pytest

from application_creator.adapters.state import StateStore
from application_creator.core.feature import DEPENDABOT_FILE
from application_creator.core.models import FakeAction, RoleSpec, RunSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.core.products import ProductInfo
from application_creator.core.scope import out_of_scope
from application_creator.roles import feature_flow
from application_creator.runner import executors
from application_creator.runner.__main__ import feature_plan, feature_starter, main
from application_creator.runner.loop import Runner
from application_creator.runner.product import init_product_repo
from tests.helpers import InlineExecutor, make_repo

REQUEST = "CSV を読んで、列ごとの合計を出したい。\n"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def test_seed_files_are_committed_before_the_first_role_runs(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    home = tmp_path / "home"
    look = FakeAction(kind="bash", command="grep -q 合計 docs/baton/F001/request.md")
    task = TaskSpec(
        task_id="F001",
        seed={"docs/baton/F001/request.md": REQUEST},
        nodes=[NodeSpec(name="read", role=RoleSpec(name="読む", writable=[]), fake_script=[look])],
    )
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[task]))
    Runner(store=store, repo=repo, home=home, executor=InlineExecutor()).run()
    assert store.tasks()[0].status == "done"
    worktree = home / "work" / "F001"
    assert git(worktree, "show", "HEAD~1:docs/baton/F001/request.md") == REQUEST
    assert git(worktree, "status", "--porcelain") == ""


def test_the_feature_flow_keeps_the_request_and_no_role_may_change_it() -> None:
    flow = feature_flow("F001", "合計", REQUEST)
    assert flow.seed == {"docs/baton/F001/request.md": REQUEST}
    for node in flow.nodes:
        if node.role and node.kind != "sync":
            assert out_of_scope(["docs/baton/F001/request.md"], node.role.writable, node.role.protected), node.name


def test_feature_plan_reads_the_request_file(tmp_path: Path) -> None:
    request = tmp_path / "request.md"
    request.write_text(REQUEST, encoding="utf-8")
    plan = feature_plan(request, "F002", "合計")
    assert plan.plan_id == "F002"
    assert [t.task_id for t in plan.tasks] == ["F002"]
    assert plan.tasks[0].seed["docs/baton/F002/request.md"] == REQUEST


class FakeHub:
    def __init__(self, origin: Path) -> None:
        self.origin = origin
        self.created: list[str] = []
        self.url = str(origin)

    def create_repo(self, name: str, description: str) -> None:
        self.created.append(name)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)

    def push(self, worktree: Path, branch: str) -> str:
        git(worktree, "push", "-q", str(self.origin), f"HEAD:refs/heads/{branch}")
        return git(worktree, "rev-parse", "HEAD").strip()


def test_a_new_product_repo_is_created_with_a_first_commit_on_main(tmp_path: Path) -> None:
    hub = FakeHub(tmp_path / "origin.git")
    repo = tmp_path / "products" / "weather-cli"
    init_product_repo(hub, repo, "天気を出す CLI")
    assert hub.created == ["weather-cli"]
    assert git(repo, "remote", "get-url", "origin").strip() == hub.url
    assert "weather-cli" in git(repo, "show", "origin/main:README.md")


def test_an_existing_folder_is_not_overwritten(tmp_path: Path) -> None:
    repo = tmp_path / "weather-cli"
    (repo / "x").mkdir(parents=True)
    hub = FakeHub(tmp_path / "origin.git")
    with pytest.raises(FileExistsError):
        init_product_repo(hub, repo, "d")
    assert hub.created == []


def test_the_image_follows_each_worktree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """土台役が .baton/Dockerfile を足したら、そのあとのタスクはその道具の入ったイメージで動く。"""
    used: list[str] = []
    monkeypatch.setattr(executors, "run_once", lambda spec, wt, rd, image, claude_token, **_: used.append(image))

    def check(*args: object, image: str, aws: bool, writable: bool) -> tuple[int, str]:
        used.append(image)
        return 0, ""

    monkeypatch.setattr(executors, "run_check", check)
    ex = executors.DockerExecutor("base", image_for=lambda worktree, base: f"{base}+{worktree.name}")
    spec = RunSpec(run_id="r", task_id="t", role=RoleSpec(name="x", writable=[]), prompt="p")
    ex(spec, tmp_path / "F001-T1", tmp_path / "run")
    ex.check("r", "true", tmp_path / "F001-T2", tmp_path / "run")
    assert used == ["base+F001-T1", "base+F001-T2"]


def test_feature_needs_github(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["feature", "--request", "r.md", "--id", "F001", "--title", "t", "--repo", "x"])
    assert "--github" in capsys.readouterr().err


def test_design_pages_are_committed_with_the_documents(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    home = tmp_path / "home"
    tasks = '{"feature_id": "F001", "tasks": [{"id": "T1", "title": "a", "acceptance": ["x"]}]}'
    writes = [
        FakeAction(kind="write", path="docs/baton/F001/tasks.json", content=tasks),
        FakeAction(kind="write", path="docs/baton/F001/requirements.md", content="# 要件定義書\n"),
    ]
    role = RoleSpec(name="要件定義役", writable=["docs/baton/F001/*"])
    task = TaskSpec(
        task_id="F001",
        seed={"docs/baton/F001/request.md": REQUEST},
        nodes=[NodeSpec(name="requirements", role=role, fake_script=writes)],
    )
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[task]))
    Runner(store=store, repo=repo, home=home, executor=InlineExecutor()).run()
    worktree = home / "work" / "F001"
    assert git(worktree, "status", "--porcelain") == ""
    files = git(worktree, "show", "--name-only", "--format=", "HEAD").split()
    assert "docs/baton/site/F001/requirements.html" in files
    assert "docs/baton/site/F001/tasks.html" in files
    seeded = git(worktree, "show", "--name-only", "--format=", "HEAD~1").split()
    assert "docs/baton/site/F001/request.html" in seeded


def test_the_repository_name_can_differ_from_the_folder(tmp_path: Path) -> None:
    """fleet は <root>/products/<名前>/repo に置く。リポジトリの名前はフォルダの名前ではなく、プロダクトの名前。"""
    hub = FakeHub(tmp_path / "origin.git")
    repo = tmp_path / "products" / "weather-cli" / "repo"
    init_product_repo(hub, repo, "天気を出す CLI", name="weather-cli")
    assert hub.created == ["weather-cli"]
    assert "# weather-cli" in git(repo, "show", "origin/main:README.md")


def _foundation_node(flow: TaskSpec) -> NodeSpec:
    return next(n for n in flow.nodes if n.name == "foundation")


def test_in_an_adopted_product_the_foundation_may_not_touch_dependabot() -> None:
    """取り込んだリポジトリの依存の更新は持ち主が決める（11.3 節、#131）。"""
    flow = feature_flow("F001", "合計", REQUEST, adopted=True)
    node = _foundation_node(flow)
    assert node.role is not None
    assert out_of_scope([DEPENDABOT_FILE], node.role.writable, node.role.protected)
    assert DEPENDABOT_FILE in node.prompt
    assert "足さない" in node.prompt
    check = next(n for n in flow.nodes if n.name == "project-check")
    assert check.check == "project_adopted"


def test_in_a_new_product_the_foundation_writes_dependabot() -> None:
    flow = feature_flow("F001", "合計", REQUEST)
    node = _foundation_node(flow)
    assert node.role is not None
    assert not out_of_scope([DEPENDABOT_FILE], node.role.writable, node.role.protected)
    assert f"{DEPENDABOT_FILE}` を作る" in node.prompt
    assert next(n for n in flow.nodes if n.name == "project-check").check == "project"


def test_the_runner_of_an_adopted_product_starts_adopted_features() -> None:
    info = ProductInfo(name="calc", title="calc", repo_url="https://github.com/o/calc", created_at=0, adopted=True)
    flow = feature_starter(info)("F001", "合計", REQUEST)
    assert next(n for n in flow.nodes if n.name == "project-check").check == "project_adopted"
    plain = info.model_copy(update={"adopted": False})
    assert next(
        n for n in feature_starter(plain)("F001", "合計", REQUEST).nodes if n.name == "project-check"
    ).check == ("project")
