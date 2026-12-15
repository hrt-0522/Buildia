"""配達の API（M23 #254）：入口のページの URL と鍵、配達したアプリの URL と鍵、MCP の 1 行。

台帳（<root>/delivery/deployments.json）を読むだけ。鍵を返すので、操作の鍵（operate）が要る。
"""

from pathlib import Path

from fastapi.testclient import TestClient

from buildia.adapters.delivery import save_ledger
from buildia.core.delivery import Deployment, Ledger, Portal
from buildia.server.app import create_root_app
from tests.server.signin import signed_in

HASH = "$2a$14$abcdefghijklmnopqrstuuJ0123456789abcdefghijklmnopqrstu"


def test_nothing_delivered_yet(tmp_path: Path) -> None:
    client = signed_in(create_root_app(tmp_path))
    body = client.get("/api/v1/delivery").json()
    assert body["apps"] == []
    assert body["portal_url"] is None


def test_delivered_apps_with_their_urls_and_keys(tmp_path: Path) -> None:
    ledger = Ledger(
        deployments=[
            Deployment(name="notes", product="notes", image="i", port=8000, token="t1", basic_hash=HASH),
            Deployment(
                name="tools", product="tools", image="i", port=8000, token="t2", basic_hash=HASH, mcp_path="/mcp"
            ),
        ],
        portal=Portal(token="m", basic_hash=HASH),
    )
    save_ledger(tmp_path, ledger)
    client = signed_in(create_root_app(tmp_path))
    body = client.get("/api/v1/delivery").json()
    assert body["portal_url"] == "http://apps.localhost:8780"
    assert (body["user"], body["token"]) == ("buildia", "m")
    notes, tools = body["apps"]
    assert (notes["name"], notes["url"], notes["token"], notes["mcp_command"]) == (
        "notes",
        "http://notes.apps.localhost:8780",
        "t1",
        None,
    )
    assert tools["mcp_command"].startswith("claude mcp add --transport http tools http://tools.apps.localhost:8780/mcp")


def test_the_delivery_api_needs_a_key() -> None:
    client = TestClient(create_root_app(Path("/nonexistent-root")))
    assert client.get("/api/v1/delivery").status_code == 401
