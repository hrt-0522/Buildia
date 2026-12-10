"""機能とメトリクスの画面の API（M6）。"""

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from application_creator.adapters.state import StateStore
from application_creator.core.models import RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.server.app import create_app
from tests.server.signin import signed_in

ROLE = RoleSpec(name="要件定義役", writable=["docs/baton/*"])


def git(cwd: Path, *args: str) -> None:
    ident = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", *ident, *args], cwd=cwd, capture_output=True, check=True)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    feature = TaskSpec(
        task_id="F001",
        title="数える CLI",
        branch_type="docs",
        nodes=[
            NodeSpec(name="requirements", role=ROLE),
            NodeSpec(name="design", role=ROLE),
            NodeSpec(name="pr", kind="pull_request"),
            NodeSpec(name="plan", kind="plan", role=ROLE, path="docs/baton/F001/tasks.json"),
        ],
    )
    store.load_plan(Plan(plan_id="F001", tasks=[feature]))
    store.go_to("F001", 2)  # 設計まで終わり、PR の途中
    task = TaskSpec(task_id="F001-T1", nodes=[NodeSpec(name="implement", role=ROLE)])
    store.add_tasks("F001", [task])
    # 機能の作業ツリーに、設計物の HTML がある（まだ main に入っていない）
    site = home / "work" / "F001" / "docs" / "baton" / "site" / "F001"
    site.mkdir(parents=True)
    (site / "requirements.html").write_text("<h1>要件定義書</h1>", encoding="utf-8")
    # プロダクトのリポジトリの main には、前の機能の HTML がある
    repo = tmp_path / "repo"
    old = repo / "docs" / "baton" / "site" / "F000"
    old.mkdir(parents=True)
    (old / "basic-design.html").write_text("<h1>前の基本設計書</h1>", encoding="utf-8")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")
    (home / "runner.json").write_text(f'{{"argv": ["daemon", "--repo", "{repo}"], "cwd": "/"}}', encoding="utf-8")
    return home


@pytest.fixture
def client(home: Path) -> TestClient:
    return signed_in(create_app(home))


def test_features_show_their_phases_and_tasks(client: TestClient) -> None:
    features = client.get("/api/v1/products/local/features").json()["items"]
    assert [f["feature_id"] for f in features] == ["F001"]
    f = features[0]
    assert f["title"] == "数える CLI"
    assert [(p["name"], p["state"]) for p in f["phases"]] == [
        ("requirements", "done"),
        ("design", "done"),
        ("pr", "current"),
        ("plan", "todo"),
    ]
    assert f["tasks"] == {"total": 1, "done": 0}
    pages = {p["name"]: p["available"] for p in f["pages"]}
    assert pages["requirements"] is True
    assert pages["basic-design"] is False


def test_design_pages_are_served_from_the_feature_worktree_then_main(client: TestClient) -> None:
    page = client.get("/p/local/site/F001/requirements.html")
    assert page.status_code == 200
    assert "要件定義書" in page.text
    assert page.headers["content-type"].startswith("text/html")
    assert "前の基本設計書" in client.get("/p/local/site/F000/basic-design.html").text
    assert client.get("/p/local/site/F001/basic-design.html").status_code == 404


@pytest.mark.parametrize("path", ["/site/F001/..%2F..%2Fstate.db", "/site/F001/x.py", "/site/F001/a/b.html"])
def test_only_design_pages_are_served(client: TestClient, path: str) -> None:
    response = client.get("/p/local" + path)
    assert response.status_code == 404
    assert b"SQLite format 3" not in response.content
