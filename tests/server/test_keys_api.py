"""鍵を API で作る・並べる・取り消す（#174、docs/api.md#keys）。範囲は admin だけ。

画面から CLI と MCP の鍵を出せるようにする。鍵そのものは作ったときの答えに一度だけ入り、一覧には出ない。
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from application_creator.server.app import create_root_app
from application_creator.server.keys import KeyStore, Scope
from tests.server.signin import signed_in

ADMIN: tuple[Scope, ...] = ("read", "operate", "admin")


def test_an_admin_creates_lists_and_revokes_a_key(tmp_path: Path) -> None:
    app = create_root_app(tmp_path)
    admin = signed_in(app, scopes=ADMIN)
    res = admin.post("/api/v1/keys", json={"name": "Claude Code", "entry": "mcp", "scopes": ["operate", "read"]})
    assert res.status_code == 201, res.text
    created = res.json()
    secret = created["secret"]
    assert secret.startswith("ac_")
    assert created["key"]["scopes"] == ["read", "operate"]
    assert created["key"]["entry"] == "mcp"
    listed = admin.get("/api/v1/keys").json()["items"]
    assert created["key"]["key_id"] in [k["key_id"] for k in listed]
    assert secret not in json.dumps(listed)
    assert all("sha256" not in k for k in listed)
    # 作った鍵で読める
    mcp = TestClient(app, headers={"Authorization": f"Bearer {secret}"})
    assert mcp.get("/api/v1/products").status_code == 200
    gone = admin.delete(f"/api/v1/keys/{created['key']['key_id']}")
    assert gone.status_code == 200
    assert gone.json()["revoked_at"] is not None
    assert mcp.get("/api/v1/products").status_code == 401
    assert admin.delete(f"/api/v1/keys/{created['key']['key_id']}").status_code == 404  # もう取り消した


def test_keys_need_the_admin_scope(tmp_path: Path) -> None:
    client = signed_in(create_root_app(tmp_path), scopes=("read", "operate"))
    assert client.get("/api/v1/keys").status_code == 403
    assert client.post("/api/v1/keys", json={"name": "x", "entry": "cli", "scopes": ["read"]}).status_code == 403
    assert client.delete("/api/v1/keys/abcd1234").status_code == 403
    assert len(KeyStore(tmp_path).listed()) == 1  # テストの鍵だけ


def test_the_key_in_use_cannot_revoke_itself(tmp_path: Path) -> None:
    """取り消すと、画面から入れなくなる。受け口の CLI でなら取り消せる。"""
    admin = signed_in(create_root_app(tmp_path), scopes=ADMIN)
    (mine,) = KeyStore(tmp_path).listed()
    res = admin.delete(f"/api/v1/keys/{mine.key_id}")
    assert res.status_code == 409
    assert res.json()["code"] == "conflict"


@pytest.mark.parametrize(
    "body",
    [
        {"name": "", "entry": "cli", "scopes": ["read"]},
        {"name": "x", "entry": "robot", "scopes": ["read"]},
        {"name": "x", "entry": "cli", "scopes": []},
        {"name": "x", "entry": "cli", "scopes": ["root"]},
        {"name": "x", "entry": "cli", "scopes": ["read"], "sha256": "x"},
    ],
)
def test_bad_keys_are_refused(tmp_path: Path, body: dict[str, object]) -> None:
    res = signed_in(create_root_app(tmp_path), scopes=ADMIN).post("/api/v1/keys", json=body)
    assert res.status_code == 422


def test_creating_a_key_is_recorded_without_the_secret(tmp_path: Path) -> None:
    admin = signed_in(create_root_app(tmp_path), scopes=ADMIN)
    secret = admin.post("/api/v1/keys", json={"name": "CLI", "entry": "cli", "scopes": ["read"]}).json()["secret"]
    text = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert json.loads(text.splitlines()[0])["operation_id"] == "create_key"
    assert secret not in text
