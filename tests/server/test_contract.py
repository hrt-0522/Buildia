"""約束のテスト（docs/api.md#tests）：Schemathesis が OpenAPI から入力を作り、答えが約束どおりかを確かめる。

作り物の置き場所（conftest の home を写したもの）に向けて動かす。書き換える操作は inbox に依頼を置くだけなので、
写しの中で閉じる。知らせの流れ（stream_events）は終わらない答えなので外す。
"""

import shutil
from pathlib import Path
from typing import Any

import pytest
import schemathesis
from hypothesis import HealthCheck, settings
from schemathesis.schemas import BaseSchema

from application_creator.adapters import products
from application_creator.core.products import ProductInfo
from application_creator.server.app import create_root_app
from tests.server.signin import key_for


@pytest.fixture(scope="module")
def api_schema(home: Path, tmp_path_factory: pytest.TempPathFactory) -> BaseSchema:
    root = tmp_path_factory.mktemp("contract")
    products.register(root, ProductInfo(name="demo", title="試し", repo_url=None, created_at=1))
    shutil.copytree(home, products.home_of(root, "demo"))
    app = create_root_app(root)
    HEADERS["Authorization"] = f"Bearer {key_for(app)}"
    return schemathesis.openapi.from_asgi("/api/v1/openapi.json", app)


HEADERS: dict[str, str] = {}  # 鍵（fixture が作る）。鍵の確かめは test_keys.py が見る
schema = schemathesis.pytest.from_fixture("api_schema")


@schema.exclude(operation_id="stream_events").parametrize()
@settings(max_examples=25, deadline=None, suppress_health_check=list(HealthCheck))
def test_the_api_keeps_its_contract(case: schemathesis.Case[Any]) -> None:
    case.call_and_validate(headers=HEADERS)
