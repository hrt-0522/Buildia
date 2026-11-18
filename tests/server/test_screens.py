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


def test_task_graph_draws_dependencies(page: Page, base_url: str) -> None:
    page.goto(base_url + "/tasks")
    page.get_by_role("heading", name="タスクの図").wait_for()
    assert page.get_by_test_id("graph-task").count() == 4
    t3 = page.locator('[data-testid="graph-task"][data-task="T3"]')
    t4 = page.locator('[data-testid="graph-task"][data-task="T4"]')
    assert "人の確認待ち" in t3.inner_text()
    b3, b4 = t3.bounding_box(), t4.bounding_box()
    assert b3 is not None
    assert b4 is not None
    assert b4["x"] > b3["x"] + b3["width"] - 1  # 依存先の右に並ぶ
    assert page.locator('[data-testid="graph-edge"][data-from="T3"][data-to="T4"]').count() == 1
    assert no_horizontal_scroll(page)


def test_waiting_page_lists_what_needs_a_human(page: Page, base_url: str) -> None:
    page.goto(base_url + "/waiting")
    page.get_by_role("heading", name="確認待ち").wait_for()
    item = page.get_by_test_id("waiting-T3")
    assert "2 回" in item.inner_text()
    assert "README.md" in item.inner_text()
    assert no_horizontal_scroll(page)


def test_failures_page_lists_fingerprints(page: Page, base_url: str) -> None:
    page.goto(base_url + "/failures")
    page.get_by_role("heading", name="失敗").wait_for()
    row = page.get_by_test_id("failure").filter(has_text="T3")
    assert row.count() == 1
    assert "2 回" in row.inner_text()
    assert no_horizontal_scroll(page)


def test_metrics_page_shows_roles_and_tasks(page: Page, base_url: str) -> None:
    page.goto(base_url + "/metrics")
    page.get_by_role("heading", name="メトリクス").wait_for()
    row = page.get_by_test_id("metric-role-実装役")
    assert "6" in row.inner_text()
    assert page.get_by_test_id("metric-task").count() == 3  # T4 はまだ動いていない
    assert no_horizontal_scroll(page)


def test_features_page_says_when_there_are_none(page: Page, base_url: str) -> None:
    page.goto(base_url + "/features")
    page.get_by_role("heading", name="機能").wait_for()
    page.get_by_text("機能はまだありません").wait_for()


def test_an_interview_can_be_started_from_the_screen(page: Page, base_url: str) -> None:
    page.goto(base_url + "/interviews")
    page.get_by_role("heading", name="要求定義").wait_for()
    page.get_by_label("名前").fill("数える CLI")
    page.get_by_label("最初の発言").fill("テキストの行数を数えたい")
    page.get_by_role("button", name="対話を始める").click()
    page.get_by_role("heading", name="数える CLI").wait_for()
    page.get_by_text("テキストの行数を数えたい").wait_for()
    assert "聞き手が読んでいる" in page.get_by_test_id("interview-status").inner_text()
    assert no_horizontal_scroll(page)


def test_improvements_page_lists_the_signals(page: Page, base_url: str) -> None:
    page.goto(base_url + "/improvements")
    page.get_by_role("heading", name="改善項目").wait_for()
    assert page.get_by_test_id("improvement").count() == 3
    new = page.get_by_test_id("improvement").filter(has_text="E2E が main で落ちた改善項目")
    assert "改善項目にした" in new.inner_text()
    assert "T1" in new.inner_text()
    assert "エミュレーター未対応" in page.get_by_test_id("improvement").filter(has_text="（S3）").inner_text()
    assert no_horizontal_scroll(page)
