"""M3 の完了の条件：M2 の作り物の実行が、画面で時間軸とログとして見える。本物のブラウザ（Chromium）で確かめる。

Playwright の Chromium が無ければ飛ばす（CI では BUILDIA_REQUIRE_BROWSER=1 で飛ばさない）。
"""

import json
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Page

from buildia.adapters import products
from buildia.core import telemetry as t
from buildia.core.products import ProductInfo
from buildia.server.app import create_root_app
from tests.adapters.test_analysis import external, gate, metric_line, run_scores, trace_line, write
from tests.adapters.test_experiments import judged, result, save
from tests.server.conftest import log_in


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def observe(home: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """アプリ demo（上の home）を置いた置き場所。観測の記録の作り物（品質と費用・評価の画面）も置く。

    SLO は fleet が書く runs/slo.json の形。返すのは置き場所（root）。
    """
    root = tmp_path_factory.mktemp("observe")
    products.register(root, ProductInfo(name="demo", title="試しのアプリ", repo_url=None, created_at=1))
    products.home_of(root, "demo").parent.mkdir(parents=True, exist_ok=True)
    products.home_of(root, "demo").symlink_to(home, target_is_directory=True)
    folder = root / "telemetry"
    verdicts = [
        gate("ci", "pass", 3, 10, product="demo"),
        gate("ci", "fail", 1, 10, product="demo"),
        gate("merge", "pass", 2, 10, product="demo", config="c2"),
    ]
    stamp = {t.PRODUCT: "demo", t.CONFIG_VERSION: "c1"}
    mb = 1024 * 1024
    write(
        folder,
        "metrics.jsonl",
        [
            metric_line(t.GATE_VERDICTS, verdicts),
            metric_line(
                t.CI_DURATION,
                [{"at": 5, "count": 2, "sum": 240.0, "attrs": stamp | {t.CI_RESULT: "success"}}],
                kind="histogram",
            ),
            metric_line(t.STOPPED_FOR_HUMAN, [{"at": 5, "value": 1, "attrs": stamp | {t.FINGERPRINT_KIND: "test"}}]),
            metric_line(
                t.ISSUE_LEAD_TIME,
                [{"at": 5, "count": 1, "sum": 5400.0, "attrs": stamp | {t.ISSUE_KIND: "fix"}}],
                kind="histogram",
            ),
            metric_line(
                t.CONTAINER_MEMORY_MAX,
                [
                    {
                        "at": 5,
                        "count": 2,
                        "sum": 700.0 * mb,
                        "max": 512.0 * mb,
                        "attrs": stamp | {t.AGENT_NAME: "実装役"},
                    }
                ],
                kind="histogram",
            ),
            metric_line(
                t.DISK_FREE, [{"at": 5, "value": 6144.0 * mb, "attrs": stamp | {t.DISK_LOCATION: "vm"}}], kind="gauge"
            ),
        ],
    )
    judge = [
        external("judge.requirements_fit", 4.0, "c2"),
        external("judge.readability", 3.0, "c2"),
        external("judge.design_consistency", 5.0, "c2"),
    ]
    write(folder, "traces.jsonl", [trace_line([run_scores("c2", 1.0) + judge, run_scores("c2", 0.5, leak=1)])])
    # 評価の実験の記録（問題の一覧と、人が点を付ける場所）
    save(root, "e1", [result("p1", "good", judged(4, 3, 5)), result("p2", "good", None)])
    slo_rows = [
        {
            "key": "fleet_up",
            "title": "fleet が止まらない",
            "target": 0.99,
            "good": 50,
            "total": 60,
            "ratio": 50 / 60,
            "met": False,
            "budget_left": -15.6,
            "alerts": [{"key": "fleet_up", "window_s": 3600, "consumed": 1.2, "threshold": 0.02}],
        },
        {
            "key": "intake",
            "title": "入口の Issue を 15 分以内に仕分ける",
            "target": 0.99,
            "good": 0,
            "total": 0,
            "ratio": None,
            "met": None,
            "budget_left": None,
            "alerts": [],
        },
    ]
    (root / "runs").mkdir()
    (root / "runs" / "slo.json").write_text(json.dumps({"at": 1, "objectives": slo_rows}), encoding="utf-8")
    return root


@pytest.fixture(scope="module")
def base_url(observe: Path) -> Iterator[str]:
    """アプリ demo の画面（/p/demo）。"""
    port = free_port()
    app = create_root_app(observe)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/p/demo"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(scope="module", autouse=True)
def logged_in(page: Page, base_url: str, observe: Path) -> None:
    log_in(page, base_url, observe)


def no_horizontal_scroll(page: Page) -> bool:
    return bool(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))


def test_overview_is_the_hub_with_the_loop_and_your_turn(page: Page, base_url: str) -> None:
    """概要は、ループの図・あなたの番・枠・タスクを 1 枚に並べる（ADR 0108。Evertome の本の概要にならう）。"""
    page.goto(base_url + "/")
    page.get_by_role("heading", name="概要", exact=True).wait_for()
    stages = page.get_by_test_id("stage")
    assert stages.count() == 5
    assert [stages.nth(i).get_attribute("data-key") for i in range(5)] == [
        "interview",
        "design",
        "build",
        "merge",
        "improve",
    ]
    # T3 が人の確認待ちなので、実装の段は「待ち」になり、あなたの番に T3 が出る
    assert page.locator('[data-testid="stage"][data-key="build"]').get_attribute("data-state") == "wait"
    turn = page.get_by_test_id("your-turn")
    assert "T3" in turn.inner_text()
    assert page.get_by_test_id("slot").count() == 2
    row = page.get_by_test_id("task-T3")
    assert "人の確認待ち" in row.inner_text()
    assert "止まっている" in page.get_by_test_id("task-T4").inner_text()
    assert no_horizontal_scroll(page)


def test_every_product_page_shows_the_status_bar(page: Page, base_url: str) -> None:
    """アプリの中のどの画面でも、上の帯にランナーの状態と止める操作が出る（Evertome の上の帯にならう）。"""
    for path in ("/", "/runs", "/quality"):
        page.goto(base_url + path)
        bar = page.get_by_test_id("product-status")
        bar.wait_for()
        assert "ランナーは止まっている" in bar.inner_text()
        assert bar.get_by_role("button", name="自動の仕事を止める").is_visible()


def test_runs_list_and_detail(page: Page, base_url: str) -> None:
    page.goto(base_url + "/runs")
    page.get_by_role("heading", name="実行の一覧").wait_for()
    assert page.get_by_test_id("run-row").count() == 6
    assert "利用枠の上限" in page.get_by_test_id("verdict-T2-impl").inner_text()
    page.get_by_role("link", name="T1-impl").click()
    page.get_by_role("heading", name="T1-impl").wait_for()
    # 詳細は、要約の欄の下にタブ（まとめ・やり取り・コンテナのログ）
    assert "合格" in page.get_by_test_id("run-summary").inner_text()
    page.get_by_role("tab", name="エージェントのやり取り").click()
    assert "実装した" in page.get_by_test_id("messages").inner_text()
    page.get_by_role("tab", name="コンテナのログ").click()
    page.get_by_test_id("container-log").wait_for()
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
    # タスクの試行のトレースから、機能のトレースへ飛べる（#136）
    task_trace = page.locator('[data-testid="trace"][data-name="task T1"]').first
    task_trace.get_by_role("link").first.click()
    assert page.evaluate("location.hash").startswith("#trace-")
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
    page.get_by_role("heading", name="役ごとの数").wait_for()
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


def test_the_screens_are_grouped_by_question(page: Page, base_url: str) -> None:
    page.goto(base_url + "/")
    for group in ("top", "つくる", "確かめる", "良くする", "設定"):
        assert page.get_by_test_id(f"nav-{group}").is_visible()
    assert "このタスクはなぜ落ちたか" in page.get_by_test_id("nav-確かめる").inner_text()


def test_quality_page_shows_slo_gates_and_cost(page: Page, base_url: str) -> None:
    page.goto(base_url + "/quality")
    page.get_by_role("heading", name="品質と費用").wait_for()
    fleet = page.get_by_test_id("slo-fleet_up")
    assert "83.3%" in fleet.inner_text()
    assert "1 時間で予算の 120.0%" in fleet.inner_text()
    assert "数えるものがまだない" in page.get_by_test_id("slo-intake").inner_text()
    ci = page.get_by_test_id("gate-ci").inner_text()
    assert "3" in ci
    assert "1" in ci
    assert no_horizontal_scroll(page)


def test_quality_page_shows_ci_human_stops_lead_times_memory_and_disk(page: Page, base_url: str) -> None:
    """#143 の残りのメトリクス。"""
    page.goto(base_url + "/quality")
    page.get_by_role("heading", name="品質と費用").wait_for()
    assert "2 回・平均 2 分 0 秒" in page.get_by_test_id("ci-success").inner_text()
    assert "テスト：1 回" in page.get_by_test_id("human-test").inner_text()
    assert "1 件・平均 1 時間 30 分" in page.get_by_test_id("lead-fix").inner_text()
    assert "512 MB" in page.get_by_test_id("memory-実装役").inner_text()
    assert "6,144 MB" in page.get_by_test_id("disk-vm").inner_text()
    assert no_horizontal_scroll(page)


def test_evaluation_page_lists_config_versions(page: Page, base_url: str) -> None:
    page.goto(base_url + "/evaluation")
    page.get_by_role("heading", name="評価").wait_for()
    assert "75.0%" in page.get_by_test_id("config-c1").inner_text()
    assert "実験なし" in page.get_by_test_id("config-c1").inner_text()
    c2 = page.get_by_test_id("config-c2").inner_text()
    assert "75.0%" in c2  # 受け入れテストの合格の割合（2 回の平均）
    assert "50.0%" in c2  # 関門の甘さ
    assert "$0.50" in c2
    assert "60 秒" in c2
    # LLM の点（参考）：人の点と合うか確かめていないので、その旨を出す
    assert "要求 4.0" in c2
    assert "設計書 5.0" in c2
    assert "確かめていない" in c2
    assert no_horizontal_scroll(page)


def test_evaluation_page_shows_the_judge_agreement(page: Page, base_url: str) -> None:
    page.goto(base_url + "/evaluation")
    agreement = page.get_by_test_id("judge-agreement")
    agreement.wait_for()
    text = agreement.inner_text()
    assert "確かめていない" in text
    assert "/ 5" in text


def test_a_human_rates_an_experiment_run_from_the_screen(page: Page, base_url: str, observe: Path) -> None:
    page.goto(base_url + "/evaluation")
    row = page.get_by_test_id("run-e1-p1-good-1")
    row.wait_for()
    assert "要求 4" in row.inner_text()  # LLM の点と理由
    assert page.get_by_test_id("run-e1-p2-good-1").get_by_role("button").count() == 0  # マージまで行かなかった回
    row.get_by_label("要求との合い方").select_option("2")
    row.get_by_label("読みやすさ").select_option("3")
    row.get_by_label("設計書との食い違い").select_option("4")
    row.get_by_role("button", name="人の点を残す").click()
    page.get_by_test_id("human-e1-p1-good-1").get_by_text("2・3・4").wait_for()
    saved = json.loads((observe / "experiments" / "e1" / "ratings.json").read_text(encoding="utf-8"))
    assert saved["ratings"][0]["scores"] == {"requirements_fit": 2, "readability": 3, "design_consistency": 4}
    assert no_horizontal_scroll(page)


def test_without_logging_in_the_screen_says_how_to(page: Page, base_url: str) -> None:
    browser = page.context.browser
    assert browser is not None
    other = browser.new_page()  # クッキーの無い、別のブラウザの窓
    try:
        other.goto(base_url + "/")
        other.get_by_text("ログインが要ります").first.wait_for()
        other.goto(base_url.split("/p/", maxsplit=1)[0] + "/login#ac_wrong")
        other.get_by_test_id("login-note").get_by_text("ログインできませんでした").wait_for()
        assert "ac_wrong" not in other.url
    finally:
        other.close()
