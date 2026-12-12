"""プロダクトの設定を API で読む・変える（#174、基本設計書 11.3・11.5 節）。

画面でできることは API でもできる。Dependabot の PR を扱うか（dependabot）と 1 日の上限（daily_limit）は、
これまで変える道が無かった。
"""

import json
from pathlib import Path

import pytest

from application_creator.adapters import products
from application_creator.core.products import ProductInfo
from application_creator.server.app import create_app, create_root_app
from tests.server.signin import signed_in

URL = "/api/v1/products/demo/settings"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    products.register(
        tmp_path, ProductInfo(name="demo", title="試し", repo_url=None, created_at=1, adopted=True, dependabot=False)
    )
    return tmp_path


def test_settings_are_read_from_the_product(root: Path) -> None:
    client = signed_in(create_root_app(root), scopes=("read",))
    assert client.get(URL).json() == {"title": "試し", "dependabot": False, "daily_limit": 5}


def test_settings_are_changed_and_recorded(root: Path) -> None:
    client = signed_in(create_root_app(root))
    res = client.patch(URL, json={"dependabot": True, "daily_limit": 3})
    assert res.status_code == 200, res.text
    assert res.json() == {"title": "試し", "dependabot": True, "daily_limit": 3}
    saved = products.find(root, "demo")
    assert saved is not None
    assert (saved.dependabot, saved.daily_limit, saved.adopted) == (True, 3, True)  # 送らなかった項目は残す
    assert client.patch(URL, json={"title": "新しい題"}).json()["title"] == "新しい題"
    rows = [json.loads(line) for line in (root / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(r["operation_id"], r["status"], r["product"]) for r in rows] == [
        ("update_product_settings", 200, "demo"),
        ("update_product_settings", 200, "demo"),
    ]


def test_a_read_key_cannot_change_settings(root: Path) -> None:
    res = signed_in(create_root_app(root), scopes=("read",)).patch(URL, json={"daily_limit": 1})
    assert res.status_code == 403
    assert products.find(root, "demo").daily_limit == 5  # type: ignore[union-attr]


@pytest.mark.parametrize(
    "body", [{"daily_limit": -1}, {"daily_limit": 1000}, {"title": ""}, {"adopted": False}, {"repo_url": "x"}]
)
def test_bad_or_unknown_settings_are_refused(root: Path, body: dict[str, object]) -> None:
    res = signed_in(create_root_app(root)).patch(URL, json=body)
    assert res.status_code == 422
    assert res.json()["code"] == "validation_failed"


def test_settings_of_a_missing_product_are_not_found(root: Path) -> None:
    client = signed_in(create_root_app(root))
    assert client.get("/api/v1/products/nobody/settings").status_code == 404
    assert client.patch("/api/v1/products/nobody/settings", json={}).status_code == 404


def test_one_home_has_no_settings_to_change(tmp_path: Path) -> None:
    """1 つだけ見る形（serve --home）には product.json が無い。読めるが、変えられない。"""
    client = signed_in(create_app(tmp_path))
    assert client.get("/api/v1/products/local/settings").status_code == 200
    res = client.patch("/api/v1/products/local/settings", json={"daily_limit": 1})
    assert res.status_code == 409
    assert res.json()["code"] == "conflict"
