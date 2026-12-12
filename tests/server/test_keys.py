"""入口ごとの鍵と操作の記録（docs/api.md#keys・#audit）。"""

import json
import stat
from pathlib import Path

import build_openapi
import pytest
from fastapi.testclient import TestClient

from application_creator.adapters import products
from application_creator.core import telemetry as t
from application_creator.core.products import ProductInfo
from application_creator.server.__main__ import main as server_main
from application_creator.server.app import create_root_app
from application_creator.server.keys import KeyStore
from tests.helpers import RecordingTelemetry
from tests.server.signin import key_for, signed_in, with_cookie

PUBLIC = {"health", "create_session", "delete_session"}
VALUES = {
    "product": "demo",
    "run_id": "T1-impl",
    "interview_id": "I001",
    "experiment_id": "e1",
    "proposal_id": "e1-careful",
    "key_id": "abcd1234",
}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    products.register(tmp_path, ProductInfo(name="demo", title="試し", repo_url=None, created_at=1))
    return tmp_path


def test_every_operation_but_health_and_session_needs_a_key(root: Path) -> None:
    client = TestClient(create_root_app(root))
    spec = build_openapi.spec()
    checked = 0
    for path, item in spec["paths"].items():
        for method, op in item.items():
            if op["operationId"] in PUBLIC:
                assert op["security"] == []
                continue
            url = path.format(**VALUES)
            res = client.request(method.upper(), url, json={})
            assert res.status_code == 401, (method, url, res.text)
            assert res.json()["code"] == "unauthorized"
            assert res.headers["www-authenticate"] == "Bearer"
            checked += 1
    assert checked >= 25
    assert client.get("/api/v1/health").status_code == 200


def test_a_read_key_cannot_operate(root: Path) -> None:
    reader = signed_in(create_root_app(root), scopes=("read",))
    assert reader.get("/api/v1/products").status_code == 200
    res = reader.post("/api/v1/products", json={"name": "my-app", "title": "t"})
    assert res.status_code == 403
    assert res.json()["code"] == "forbidden"
    assert products.pending(root) == []


def test_a_revoked_or_wrong_key_is_refused(root: Path) -> None:
    app = create_root_app(root)
    secret = key_for(app)
    client = TestClient(app, headers={"Authorization": f"Bearer {secret}"})
    assert client.get("/api/v1/products").status_code == 200
    (key,) = KeyStore(root).listed()
    assert KeyStore(root).revoke(key.key_id)
    assert client.get("/api/v1/products").status_code == 401
    wrong = TestClient(app, headers={"Authorization": "Bearer ac_nope"})
    assert wrong.get("/api/v1/products").status_code == 401


def test_only_the_hash_is_kept_in_a_private_file(root: Path) -> None:
    secret, key = KeyStore(root).create("画面", "screen", ["operate", "read"])
    text = (root / "keys.json").read_text(encoding="utf-8")
    assert secret not in text
    assert key.sha256 in text
    assert key.scopes == ["read", "operate"]
    assert stat.S_IMODE((root / "keys.json").stat().st_mode) == 0o600


def test_the_screen_logs_in_with_a_cookie_and_writes_only_from_itself(root: Path) -> None:
    app = create_root_app(root)
    client = TestClient(app)
    secret = key_for(app, entry="screen")
    login = client.post("/api/v1/session", json={"key": secret})
    assert login.status_code == 200
    assert login.json() == {"name": "テスト", "entry": "screen", "scopes": ["read", "operate"]}
    cookie = login.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert secret not in login.text
    assert client.get("/api/v1/session").json()["entry"] == "screen"
    body = {"name": "my-app", "title": "t"}
    assert client.post("/api/v1/products", json=body).status_code == 403  # Origin の無い書き込み
    own = client.post("/api/v1/products", json=body, headers={"Origin": "http://testserver"})
    assert own.status_code == 202
    assert client.delete("/api/v1/session").status_code == 200
    assert client.get("/api/v1/products").status_code == 401


def test_a_wrong_key_cannot_log_in(root: Path) -> None:
    res = TestClient(create_root_app(root)).post("/api/v1/session", json={"key": "ac_nope"})
    assert res.status_code == 401
    assert "set-cookie" not in res.headers


def test_writes_are_recorded_with_the_key_name_but_not_the_key(root: Path) -> None:
    sink = RecordingTelemetry()
    app = create_root_app(root, telemetry=sink)
    client = signed_in(app)
    secret = client.headers["Authorization"].removeprefix("Bearer ")
    client.post("/api/v1/products/demo/pause", json={})
    client.get("/api/v1/products")  # 読むだけは記録しない
    TestClient(app).post("/api/v1/products/demo/resume", json={})  # 鍵なしで断ったものも記録する
    rows = [json.loads(line) for line in (root / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(r["operation_id"], r["status"], r["key_name"], r["product"]) for r in rows] == [
        ("pause_product", 200, "テスト", "demo"),
        ("resume_product", 401, None, "demo"),
    ]
    assert rows[1]["code"] == "unauthorized"
    assert secret not in (root / "audit.jsonl").read_text(encoding="utf-8")
    events = [(name, attrs) for name, attrs in sink.events if name == t.API_AUDIT]
    assert events[0][1][t.API_OPERATION] == "pause_product"
    assert events[0][1][t.API_KEY_NAME] == "テスト"
    assert events[1][1][t.API_ERROR_CODE] == "unauthorized"


def test_design_pages_need_a_key(root: Path) -> None:
    app = create_root_app(root)
    assert TestClient(app).get("/p/demo/site/F001/request.html").status_code == 401
    assert with_cookie(app).get("/p/demo/site/F001/request.html").status_code == 404


def test_the_cli_creates_lists_and_revokes_keys(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = ["keys", "create", "--root", str(root), "--name", "画面", "--entry", "screen", "--scope", "read"]
    assert server_main(argv) == 0
    out = capsys.readouterr().out
    secret = next(line for line in out.splitlines() if line.startswith("ac_"))
    assert f"http://127.0.0.1:8765/login#{secret}" in out
    (key,) = KeyStore(root).listed()
    assert server_main(["keys", "list", "--root", str(root)]) == 0
    assert key.key_id in capsys.readouterr().out
    assert server_main(["keys", "revoke", "--root", str(root), key.key_id]) == 0
    assert KeyStore(root).verify(secret).revoked_at is not None  # type: ignore[union-attr]
