"""API のテストで使う、鍵を持った呼び手（docs/api.md#keys）。"""

from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from application_creator.server.keys import Scope


def key_for(app: FastAPI, scopes: Sequence[Scope] = ("read", "operate"), entry: str = "cli") -> str:
    secret: str = app.state.keys.create("テスト", entry, list(scopes))[0]
    return secret


def signed_in(app: FastAPI, scopes: Sequence[Scope] = ("read", "operate"), **kwargs: Any) -> TestClient:
    """Bearer の鍵を付けた TestClient。"""
    client = TestClient(app, **kwargs)
    client.headers["Authorization"] = f"Bearer {key_for(app, scopes)}"
    return client


def with_cookie(app: FastAPI, scopes: Sequence[Scope] = ("read", "operate")) -> TestClient:
    """画面と同じく、ログインでクッキーをもらった TestClient。"""
    client = TestClient(app)
    res = client.post("/api/v1/session", json={"key": key_for(app, scopes, entry="screen")})
    assert res.status_code == 200, res.text
    return client
