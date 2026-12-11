"""設定の直しの案の画面（M17、#119）。本物のブラウザ（Chromium）で確かめる。

案の根拠（問題ごとの点の差）が見え、採用と見送りは確かめを経てだけ決まり、本番の設定がそのとおり変わる。
"""

import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Page

from application_creator.adapters import products
from application_creator.adapters import proposals as store
from application_creator.core.config_diff import ConfigDiff
from application_creator.core.products import ProductInfo
from application_creator.server.app import create_root_app
from tests.server.conftest import log_in
from tests.server.test_config_api import proposal
from tests.server.test_screens import free_port, no_horizontal_scroll


@pytest.fixture(scope="module")
def proposals_root(home: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("proposals")
    products.register(root, ProductInfo(name="demo", title="試しのアプリ", repo_url=None, created_at=1))
    products.home_of(root, "demo").parent.mkdir(parents=True, exist_ok=True)
    products.home_of(root, "demo").symlink_to(home, target_is_directory=True)
    store.save_new(root, proposal("e1-careful"))
    store.save_new(root, proposal("e1-fewer", diff=ConfigDiff.model_validate({"limits": {"max_attempts": 1}})))
    store.save_new(root, proposal("e1-fake", diff=ConfigDiff(models={"default": "m-2"}), fake=True))
    return root


@pytest.fixture(scope="module")
def base_url(proposals_root: Path) -> Iterator[str]:
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(create_root_app(proposals_root), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/p/demo"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(scope="module", autouse=True)
def logged_in(page: Page, base_url: str, proposals_root: Path) -> None:
    log_in(page, base_url, proposals_root)  # 画面の鍵は read・operate・admin（採用に admin が要る）


def open_page(page: Page, base_url: str) -> None:
    page.goto(base_url + "/proposals")
    page.get_by_role("heading", name="設定の直しの案").wait_for()


def test_the_evidence_shows_per_problem_deltas(page: Page, base_url: str, proposals_root: Path) -> None:
    open_page(page, base_url)
    assert page.get_by_test_id("nav-評価").get_by_role("link", name="設定の直しの案").is_visible()
    card = page.get_by_test_id("proposal-e1-careful")
    assert "決めていない" in card.inner_text()
    assert "実装役の指示に足す：端の場合を確かめる" in card.inner_text()
    row = page.get_by_test_id("evidence-e1-careful").get_by_test_id("problem-a").inner_text()
    assert "+50%" in row  # 受け入れテストの点の差
    assert "コードの設定のまま" in page.get_by_test_id("production").inner_text()
    assert "作り物の役の実験" in page.get_by_test_id("proposal-e1-fake").inner_text()
    assert no_horizontal_scroll(page)


def test_a_fake_proposal_needs_the_checkbox_and_rejecting_changes_nothing(
    page: Page, base_url: str, proposals_root: Path
) -> None:
    open_page(page, base_url)
    card = page.get_by_test_id("proposal-e1-fake")
    card.get_by_role("button", name="採用する").click()
    assert card.get_by_role("button", name="採用を決める").is_disabled()
    card.get_by_role("button", name="やめる").click()
    card.get_by_role("button", name="見送る").click()
    card.get_by_role("button", name="見送りを決める").click()
    page.get_by_test_id("proposal-e1-fake").get_by_text("見送った").wait_for()
    assert store.active(proposals_root) is None


def test_adopting_asks_first_and_then_changes_production(page: Page, base_url: str, proposals_root: Path) -> None:
    open_page(page, base_url)
    card = page.get_by_test_id("proposal-e1-careful")
    card.get_by_role("button", name="採用する").click()
    card.get_by_test_id("confirm").wait_for()
    card.get_by_role("button", name="やめる").click()
    assert store.active(proposals_root) is None  # 確かめをやめたら、何も変わらない

    card.get_by_role("button", name="採用する").click()
    card.get_by_role("textbox").fill("受け入れテストが上がった")
    card.get_by_role("button", name="採用を決める").click()
    page.get_by_test_id("production").get_by_text("careful（案 e1-careful").wait_for()
    active = store.active(proposals_root)
    assert active is not None
    assert active.proposal_id == "e1-careful"
    assert "採用した" in page.get_by_test_id("proposal-e1-careful").inner_text()
    # 基準がコードの設定のままの、ほかの案は古くなった
    assert "古くなった" in page.get_by_test_id("proposal-e1-fewer").inner_text()


def test_rolling_back_asks_first(page: Page, base_url: str, proposals_root: Path) -> None:
    open_page(page, base_url)
    production = page.get_by_test_id("production")
    production.get_by_role("button", name="1 つ前に戻す").click()
    production.get_by_role("button", name="戻すと決める").click()
    production.get_by_text("差分なし（コードの設定のまま）").wait_for()
    assert store.active(proposals_root) is None
    assert "巻き戻した" in page.get_by_test_id("proposal-e1-careful").inner_text()
