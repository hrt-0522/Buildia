"""アプリの一覧・新しいアプリ・アプリごとの画面（M8、基本設計書 12.2 節）。本物のブラウザで確かめる。"""

import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Page, expect

from application_creator.adapters import products
from application_creator.server.app import create_root_app
from tests.server.conftest import log_in
from tests.server.test_screens import free_port, no_horizontal_scroll


@pytest.fixture(scope="module")
def base_url(root: Path) -> Iterator[str]:
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(create_root_app(root), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(scope="module", autouse=True)
def logged_in(page: Page, base_url: str, root: Path) -> None:
    log_in(page, base_url, root)


def test_the_top_lists_the_apps(page: Page, base_url: str) -> None:
    page.goto(base_url + "/")
    page.get_by_role("heading", name="アプリ", exact=True).wait_for()
    demo = page.get_by_test_id("product-demo")
    assert "試しのアプリ" in demo.inner_text()
    assert "空のアプリ" in page.get_by_test_id("product-empty-app").inner_text()
    assert "リポジトリを作っています" in page.get_by_test_id("creating-coming-app").inner_text()
    assert no_horizontal_scroll(page)


def test_a_new_app_can_be_requested(page: Page, base_url: str, root: Path) -> None:
    page.goto(base_url + "/")
    page.get_by_label("名前（英小文字・数字・ハイフン）").fill("ui-made-app")
    page.get_by_label("題").fill("画面から作ったアプリ")
    page.get_by_role("button", name="新しいアプリを作る").click()
    page.get_by_test_id("creating-ui-made-app").wait_for()
    assert any(r.name == "ui-made-app" for _, r in products.pending(root))


def test_choosing_an_app_shows_its_own_screens(page: Page, base_url: str) -> None:
    page.goto(base_url + "/")
    page.get_by_test_id("product-demo").get_by_role("link", name="試しのアプリ").click()
    page.get_by_role("heading", name="いま動いているもの").wait_for()
    assert page.url.endswith("/p/demo/")
    expect(page.get_by_test_id("current-product")).to_contain_text("試しのアプリ")
    page.get_by_role("link", name="タスクの図").click()
    page.get_by_role("heading", name="タスクの図").wait_for()
    assert page.url.endswith("/p/demo/tasks")
    page.get_by_role("link", name="アプリの一覧").click()
    page.get_by_role("heading", name="アプリ", exact=True).wait_for()


def test_an_interview_starts_inside_the_chosen_app(page: Page, base_url: str) -> None:
    page.goto(base_url + "/p/empty-app/interviews")
    page.get_by_role("heading", name="要求定義").wait_for()
    expect(page.get_by_test_id("current-product")).to_contain_text("空のアプリ")


def test_an_existing_repository_can_be_adopted_from_the_screen(page: Page, base_url: str, root: Path) -> None:
    """既存のリポジトリを取り込む（M9、基本設計書 11.3 節）。"""
    page.goto(base_url + "/")
    page.get_by_label("取り込むリポジトリ（owner/名前）").fill("Owner/Old_Tool")
    page.get_by_role("button", name="取り込む").click()
    page.get_by_test_id("creating-old-tool").wait_for()
    assert "取り込んでいます" in page.get_by_test_id("creating-old-tool").inner_text()
    assert any(r.adopt == "Owner/Old_Tool" for _, r in products.pending(root))


def test_an_app_can_be_paused_and_resumed_from_the_screen(page: Page, base_url: str, root: Path) -> None:
    """止めるスイッチ（M9、基本設計書 11.5 節）。"""
    page.goto(base_url + "/")
    card = page.get_by_test_id("product-empty-app")
    card.get_by_role("button", name="自動の仕事を止める").click()
    # 元に戻しにくい操作なので、確かめの対話を通る（docs/screens.md）。やめれば送らない
    dialog = page.get_by_test_id("confirm-dialog")
    dialog.get_by_role("button", name="やめる").click()
    assert products.paused(root, "empty-app") is None
    card.get_by_role("button", name="自動の仕事を止める").click()
    dialog.get_by_role("button", name="止める").click()
    card.get_by_text("止めている").wait_for()
    assert products.paused(root, "empty-app") is not None
    card.get_by_role("button", name="自動の仕事を動かす").click()
    card.get_by_role("button", name="自動の仕事を止める").wait_for()
    assert products.paused(root, "empty-app") is None
