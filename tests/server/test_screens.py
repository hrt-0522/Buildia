"""M3 の完了の条件：M2 の作り物の実行が、画面で時間軸とログとして見える。本物のブラウザ（Chromium）で確かめる。

Playwright の Chromium が無ければ飛ばす（CI では BATON_REQUIRE_BROWSER=1 で飛ばさない）。
"""

import os
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Page, sync_playwright

from baton.server.app import create_app


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def base_url(home: Path) -> Iterator[str]:
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(home), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(scope="module")
def page(base_url: str) -> Iterator[Page]:
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            if os.environ.get("BATON_REQUIRE_BROWSER") == "1":
                raise
            pytest.skip(f"Chromium が使えない：{exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        yield page
        browser.close()


def no_horizontal_scroll(page: Page) -> bool:
    return bool(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))


def test_now_shows_tasks_and_two_slots(page: Page, base_url: str) -> None:
    page.goto(base_url + "/")
    page.get_by_role("heading", name="いま動いているもの").wait_for()
    assert page.get_by_test_id("slot").count() == 2
    row = page.get_by_test_id("task-T3")
    assert "人の確認待ち" in row.inner_text()
    assert "止まっている" in page.get_by_test_id("task-T4").inner_text()
    assert "ランナーは止まっている" in page.get_by_test_id("runner").inner_text()
    assert no_horizontal_scroll(page)


def test_runs_list_and_detail(page: Page, base_url: str) -> None:
    page.goto(base_url + "/runs")
    page.get_by_role("heading", name="実行の一覧").wait_for()
    assert page.get_by_test_id("run-row").count() == 6
    assert "利用枠の上限" in page.get_by_test_id("verdict-T2-impl").inner_text()
    page.get_by_role("link", name="T1-impl").click()
    page.get_by_role("heading", name="T1-impl").wait_for()
    assert "実装した" in page.get_by_test_id("messages").inner_text()
    assert no_horizontal_scroll(page)


def test_trace_is_a_timeline(page: Page, base_url: str) -> None:
    page.goto(base_url + "/traces")
    page.get_by_role("heading", name="トレース").wait_for()
    bars = page.get_by_test_id("span-bar")
    assert bars.count() >= 7  # 計画 1・タスク 4・実行 5 のうち、始まったもの
    run_bar = page.locator('[data-testid="span-bar"][data-name="run T1-impl"]')
    task_bar = page.locator('[data-testid="span-bar"][data-name="task T1"]')
    rb, tb = run_bar.bounding_box(), task_bar.bounding_box()
    assert rb is not None
    assert tb is not None
    assert rb["x"] >= tb["x"] - 1  # 実行はタスクの中に収まる
    assert rb["x"] + rb["width"] <= tb["x"] + tb["width"] + 1
    # 利用枠の上限は失敗ではない。待ちの色で描く
    limited = page.locator('[data-testid="span-bar"][data-name="run T2-impl"]')
    assert limited.get_attribute("data-tone") == "wait"
    assert no_horizontal_scroll(page)


def test_log_streams_new_lines(page: Page, base_url: str, home: Path) -> None:
    page.goto(base_url + "/log")
    page.get_by_role("heading", name="ランナーのログ").wait_for()
    page.get_by_text("T1-design を起こす").wait_for()
    with (home / "runner.log").open("a", encoding="utf-8") as f:
        f.write("2026-11-16 02:00:02,000 INFO 画面のテストで足した行\n")
    page.get_by_text("画面のテストで足した行").wait_for(timeout=10_000)
