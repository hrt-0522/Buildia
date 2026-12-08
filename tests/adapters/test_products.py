"""プロダクトの登録（M8、基本設計書 4.2・8.3 節）：<root>/products/<名前>/product.json と、新しいプロダクトの依頼。"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from application_creator.adapters import products
from application_creator.core.products import ProductInfo, ProductRequest


def test_registered_products_are_listed_by_name(tmp_path: Path) -> None:
    products.register(tmp_path, ProductInfo(name="zeta", title="Z", repo_url="https://x/zeta", created_at=2))
    products.register(tmp_path, ProductInfo(name="alpha", title="A", repo_url=None, created_at=1))
    assert [p.name for p in products.listed(tmp_path)] == ["alpha", "zeta"]
    assert products.home_of(tmp_path, "alpha") == tmp_path / "products" / "alpha" / "home"
    assert products.repo_of(tmp_path, "alpha") == tmp_path / "products" / "alpha" / "repo"


def test_a_folder_without_product_json_is_not_a_product(tmp_path: Path) -> None:
    (tmp_path / "products" / "half").mkdir(parents=True)
    assert products.listed(tmp_path) == []


@pytest.mark.parametrize("name", ["Upper", "a", "-x", "x-", "a b", "../x", "a_b", "x" * 41])
def test_product_names_are_checked(name: str) -> None:
    with pytest.raises(ValidationError):
        ProductRequest(name=name, title="t")


def test_requests_are_posted_and_taken_in_order(tmp_path: Path) -> None:
    first = products.post(tmp_path, ProductRequest(name="first-app", title="1"))
    products.post(tmp_path, ProductRequest(name="second-app", title="2"))
    assert first.parent == tmp_path / "inbox" / "products"
    taken = products.pending(tmp_path)
    assert [r.name for _, r in taken] == ["first-app", "second-app"]


def test_a_request_for_an_existing_name_is_refused(tmp_path: Path) -> None:
    products.register(tmp_path, ProductInfo(name="taken-app", title="t", repo_url=None, created_at=0))
    with pytest.raises(products.ProductExists):
        products.post(tmp_path, ProductRequest(name="taken-app", title="t"))


def test_a_product_can_be_paused_and_resumed(tmp_path: Path) -> None:
    """止めるスイッチ（M9、基本設計書 11.5 節）：<root>/products/<名前>/paused.json。"""
    products.register(tmp_path, ProductInfo(name="app", title="A", repo_url=None, created_at=0))
    assert products.paused(tmp_path, "app") is None
    products.pause(tmp_path, "app", "人が止めた", at=5.0)
    state = products.paused(tmp_path, "app")
    assert state is not None
    assert (state.reason, state.at) == ("人が止めた", 5.0)
    products.resume(tmp_path, "app")
    assert products.paused(tmp_path, "app") is None
    products.resume(tmp_path, "app")  # 止めていなくても困らない


def test_product_settings_have_safe_defaults() -> None:
    info = ProductInfo(name="app", title="A", repo_url=None, created_at=0)
    assert (info.adopted, info.dependabot, info.daily_limit) == (False, True, 5)
