"""入口の客のテスト：作り物の置き場所でサーバーを動かし、CLI と MCP から本当に呼ぶ（#171）。"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from application_creator.adapters import products
from application_creator.client import Client
from application_creator.core.products import ProductInfo
from application_creator.server.app import create_root_app
from application_creator.server.keys import KeyStore, Scope


@pytest.fixture
def root(tmp_path: Path) -> Path:
    products.register(tmp_path, ProductInfo(name="demo", title="試し", repo_url=None, created_at=1))
    return tmp_path


def connect(root: Path, entry: str = "cli", scopes: tuple[Scope, ...] = ("read", "operate")) -> Client:
    """サーバー（ASGI）に TestClient でつないだ客。鍵はサーバーの置き場所に作る。"""
    app = create_root_app(root)
    secret, _ = KeyStore(root).create("テスト", entry, list(scopes))  # type: ignore[arg-type]
    return Client(key=secret, http=TestClient(app))
