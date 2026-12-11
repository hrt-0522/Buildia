"""アプリの一覧と新しいアプリ（M8、基本設計書 12.2 節）。アプリごとの API は /api/v1/products/<名前>/ の下。"""

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from application_creator.adapters import products
from application_creator.server import launchd
from application_creator.server.app import create_root_app
from tests.server.signin import signed_in, with_cookie


@pytest.fixture
def client(root: Path) -> TestClient:
    return signed_in(create_root_app(root))


def test_products_are_listed_with_their_work(client: TestClient) -> None:
    rows = {p["name"]: p for p in client.get("/api/v1/products").json()["items"]}
    assert rows["demo"]["title"] == "試しのアプリ"
    assert rows["demo"]["repo_url"] == "https://github.com/o/demo"
    assert rows["demo"]["tasks"] >= 1
    assert rows["empty-app"]["tasks"] == 0
    fleet = client.get("/api/v1/fleet").json()
    assert "coming-app" in [p["name"] for p in fleet["creating"]]
    assert fleet["alive"] is False


def test_a_new_product_is_requested_not_created_by_the_server(tmp_path: Path) -> None:
    client = signed_in(create_root_app(tmp_path))
    res = client.post("/api/v1/products", json={"name": "my-app", "title": "わたしのアプリ"})
    assert res.status_code == 202
    [(_, request)] = products.pending(tmp_path)
    assert (request.name, request.title) == ("my-app", "わたしのアプリ")
    assert not (tmp_path / "products").exists()  # リポジトリを作るのはランナー（サーバーは GitHub に書かない）
    assert client.post("/api/v1/products", json={"name": "my-app", "title": "x"}).status_code == 409
    assert client.post("/api/v1/products", json={"name": "My App", "title": "x"}).status_code == 422


def test_a_new_product_cannot_be_requested_from_another_site(tmp_path: Path) -> None:
    client = with_cookie(create_root_app(tmp_path))
    res = client.post(
        "/api/v1/products", json={"name": "my-app", "title": "t"}, headers={"origin": "https://evil.example"}
    )
    assert res.status_code == 403


def test_each_product_has_its_own_api(client: TestClient) -> None:
    tasks = client.get("/api/v1/products/demo/tasks").json()["items"]
    assert "T1" in [t["task_id"] for t in tasks]
    assert client.get("/api/v1/products/empty-app/tasks").json()["items"] == []
    missing = client.get("/api/v1/products/nobody/tasks")
    assert missing.status_code == 404
    assert missing.json()["code"] == "not_found"
    assert client.get("/api/v1/products/demo").json()["repo_url"] == "https://github.com/o/demo"


def test_product_screens_are_the_same_page(client: TestClient) -> None:
    res = client.get("/p/demo/interviews")
    assert res.status_code in (200, 503)  # 画面が作ってあれば index.html


def test_health_marks_the_root_without_its_path(client: TestClient, root: Path) -> None:
    body = client.get("/api/v1/health").json()
    assert body == {"ok": True, "instance": launchd.instance_of(root)}
    assert str(root) not in client.get("/api/v1/health").text


def test_the_fleet_is_alive_when_its_heartbeat_is_fresh(tmp_path: Path) -> None:
    products.set_fleet_heartbeat(tmp_path, time.time(), 1)
    assert signed_in(create_root_app(tmp_path)).get("/api/v1/fleet").json()["alive"] is True
    assert json.loads((tmp_path / "fleet.json").read_text())["pid"] == 1


def test_a_product_can_be_paused_and_resumed_from_the_screen(client: TestClient, root: Path) -> None:
    """止めるスイッチ（M9、基本設計書 11.5 節）。"""
    assert client.post("/api/v1/products/demo/pause", json={}).status_code == 200
    assert products.paused(root, "demo") is not None
    rows = {p["name"]: p for p in client.get("/api/v1/products").json()["items"]}
    assert rows["demo"]["paused"]["reason"]
    assert rows["empty-app"]["paused"] is None
    assert client.post("/api/v1/products/demo/resume", json={}).status_code == 200
    assert products.paused(root, "demo") is None
    assert client.post("/api/v1/products/nope/pause", json={}).status_code == 404
    browser = with_cookie(create_root_app(root))
    res = browser.post("/api/v1/products/demo/pause", json={}, headers={"origin": "https://evil.example"})
    assert res.status_code == 403


def test_an_existing_repository_is_adopted_by_the_runner_not_the_server(tmp_path: Path) -> None:
    """既存のリポジトリを取り込む（M9、基本設計書 11.3 節）。"""
    client = signed_in(create_root_app(tmp_path))
    res = client.post("/api/v1/adoptions", json={"repo": "Owner/My_App"})
    assert res.status_code == 202
    assert res.json()["name"] == "my-app"
    [(_, request)] = products.pending(tmp_path)
    assert (request.name, request.adopt, request.title) == ("my-app", "Owner/My_App", "My_App")
    assert client.post("/api/v1/adoptions", json={"repo": "Owner/My_App"}).status_code == 409
    assert client.post("/api/v1/adoptions", json={"repo": "not a repo"}).status_code == 422
    browser = with_cookie(create_root_app(tmp_path))
    other = browser.post("/api/v1/adoptions", json={"repo": "o/x-y"}, headers={"origin": "https://evil.example"})
    assert other.status_code == 403
