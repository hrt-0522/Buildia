"""画面の枠と部品（#173、docs/screens.md）。本物のブラウザで確かめる。

- 左のペインの幅を区切りで変えられ、読み直しても残る。キーボードでも変えられる。たためる
- 狭い画面（390px）では、ナビが引き出し式になる
- API が失敗したら、理由とやり直すボタンが出る
- 元に戻しにくい操作（止める・鍵の取り消し）は、確かめの対話を通らないと送らない
- 設定と鍵は画面から操作できる（中身は API だけ。#174）
- 主な画面に、重い a11y の違反（axe-core の serious・critical）が無い
"""

import json
import re
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Page, Route, expect

from buildia.adapters import products
from buildia.server.app import create_root_app
from buildia.server.keys import KeyStore
from tests.server.conftest import log_in
from tests.server.test_screens import free_port, no_horizontal_scroll

AXE = Path(__file__).resolve().parents[2] / "ui" / "node_modules" / "axe-core" / "axe.min.js"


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


@pytest.fixture(autouse=True)
def wide(page: Page) -> Iterator[None]:
    page.set_viewport_size({"width": 1280, "height": 900})
    yield
    page.set_viewport_size({"width": 1280, "height": 900})


def sidebar_width(page: Page) -> float:
    box = page.get_by_test_id("sidebar").bounding_box()
    assert box is not None
    return box["width"]


def test_dragging_the_splitter_changes_the_width_and_it_stays_after_reload(page: Page, base_url: str) -> None:
    page.goto(base_url + "/p/demo/")
    page.get_by_role("heading", name="概要", exact=True).wait_for()
    before = sidebar_width(page)
    splitter = page.get_by_test_id("splitter")
    box = splitter.bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + 200
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 60, y, steps=5)
    page.mouse.up()
    after = sidebar_width(page)
    assert after == pytest.approx(before + 60, abs=4)
    page.reload()
    page.get_by_role("heading", name="概要", exact=True).wait_for()
    assert sidebar_width(page) == pytest.approx(after, abs=1)
    # 上限より広げられない（本文を潰さない）
    box = splitter.bounding_box()
    assert box is not None
    page.mouse.move(box["x"] + 1, y)
    page.mouse.down()
    page.mouse.move(box["x"] + 900, y, steps=5)
    page.mouse.up()
    assert sidebar_width(page) == pytest.approx(400, abs=1)
    splitter.dblclick()  # ダブルクリックで既定の幅
    expect(splitter).to_have_attribute("aria-valuenow", "240")


def test_the_splitter_can_be_moved_with_the_keyboard(page: Page, base_url: str) -> None:
    page.goto(base_url + "/p/demo/")
    splitter = page.get_by_role("separator", name="左のペインの幅")
    splitter.focus()
    splitter.press("Home")
    expect(splitter).to_have_attribute("aria-valuenow", "200")
    splitter.press("ArrowRight")
    expect(splitter).to_have_attribute("aria-valuenow", "216")
    splitter.press("End")
    expect(splitter).to_have_attribute("aria-valuenow", "400")
    splitter.press("Enter")  # Enter でたたむ
    expect(page.get_by_test_id("sidebar")).to_have_attribute("data-collapsed", "true")
    splitter.press("Enter")
    expect(page.get_by_test_id("sidebar")).to_have_attribute("data-collapsed", "false")


def test_the_left_pane_can_be_collapsed_and_restored(page: Page, base_url: str) -> None:
    page.goto(base_url + "/p/demo/")
    page.get_by_role("button", name="左のペインをたたむ").click()
    sidebar = page.get_by_test_id("sidebar")
    expect(sidebar).to_have_attribute("data-collapsed", "true")
    assert sidebar_width(page) == pytest.approx(56, abs=1)
    # たたんでも、アイコンで行き先が選べる（名前は読み上げに残る）
    page.get_by_role("link", name="確認待ち").click()
    page.get_by_role("heading", name="確認待ち").wait_for()
    page.reload()
    expect(sidebar).to_have_attribute("data-collapsed", "true")
    page.get_by_role("button", name="左のペインを開く").first.click()
    expect(sidebar).to_have_attribute("data-collapsed", "false")
    # [ でも切り替えられる
    page.keyboard.press("[")
    expect(sidebar).to_have_attribute("data-collapsed", "true")
    page.keyboard.press("[")
    expect(sidebar).to_have_attribute("data-collapsed", "false")


def test_a_narrow_screen_puts_the_navigation_in_a_drawer(page: Page, base_url: str) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(base_url + "/p/demo/")
    page.get_by_role("heading", name="概要", exact=True).wait_for()
    assert not page.get_by_test_id("sidebar").is_visible()
    assert no_horizontal_scroll(page)
    page.get_by_role("button", name="メニューを開く").click()
    drawer = page.get_by_test_id("drawer")
    expect(drawer).to_be_visible()
    drawer.get_by_role("link", name="失敗").click()
    page.get_by_role("heading", name="失敗").wait_for()
    expect(drawer).to_be_hidden()  # 行き先を選んだら閉じる
    page.get_by_role("button", name="メニューを開く").click()
    page.keyboard.press("Escape")
    expect(drawer).to_be_hidden()


def test_a_failed_answer_shows_the_reason_and_a_retry_button(page: Page, base_url: str) -> None:
    calls = {"n": 0}

    def fail_once(route: Route) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            problem = {
                "type": "about:blank",
                "title": "x",
                "status": 503,
                "detail": "状態を読めませんでした",
                "code": "busy",
            }
            route.fulfill(status=503, content_type="application/problem+json", body=json.dumps(problem))
        else:
            route.continue_()

    page.route("**/api/v1/products/demo/overview*", fail_once)
    try:
        page.goto(base_url + "/p/demo/")
        error = page.get_by_test_id("error-state")
        expect(error).to_contain_text("状態を読めませんでした")
        error.get_by_role("button", name="やり直す").click()
        page.get_by_test_id("slot").first.wait_for()
        expect(error).to_be_hidden()
    finally:
        page.unroute("**/api/v1/products/demo/overview*")


def test_pausing_from_settings_asks_first(page: Page, base_url: str, root: Path) -> None:
    page.goto(base_url + "/p/empty-app/settings")
    page.get_by_role("heading", name="アプリの設定").wait_for()
    card = page.get_by_test_id("pause-card")
    card.get_by_role("button", name="自動の仕事を止める").click()
    dialog = page.get_by_test_id("confirm-dialog")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_role("button", name="やめる")).to_be_focused()  # 危ない操作は「やめる」が既定
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    assert products.paused(root, "empty-app") is None
    card.get_by_role("button", name="自動の仕事を止める").click()
    dialog.get_by_role("button", name="止める").click()
    card.get_by_role("button", name="自動の仕事を動かす").wait_for()
    assert products.paused(root, "empty-app") is not None
    # 上の帯も同じ状態を出す（設定で止めたら、帯は「動かす」になる）
    expect(page.get_by_test_id("product-status")).to_contain_text("自動の仕事を止めています")
    card.get_by_role("button", name="自動の仕事を動かす").click()
    dialog.get_by_role("button", name="動かす").click()
    card.get_by_role("button", name="自動の仕事を止める").wait_for()
    assert products.paused(root, "empty-app") is None


def test_settings_are_saved_from_the_screen(page: Page, base_url: str, root: Path) -> None:
    page.goto(base_url + "/p/empty-app/settings")
    save = page.get_by_role("button", name="保存する")
    expect(save).to_be_disabled()  # 変えていなければ押せない
    before = products.find(root, "empty-app")
    assert before is not None
    page.get_by_label("1 日の上限").fill("7")
    page.get_by_role("switch", name="Dependabot の PR を扱う").click()
    save.click()
    expect(page.get_by_test_id("toast")).to_contain_text("保存")
    info = products.find(root, "empty-app")
    assert info is not None
    assert info.daily_limit == 7
    assert info.dependabot is not before.dependabot


def test_keys_are_made_and_revoked_from_the_screen(page: Page, base_url: str, root: Path) -> None:
    page.goto(base_url + "/keys")
    page.get_by_role("heading", name="鍵").first.wait_for()
    form = page.get_by_role("form", name="鍵を作る")
    form.get_by_label("名前").fill("手元の-cli")
    form.get_by_label("CLI").check()
    form.get_by_role("button", name="鍵を作る").click()
    made = page.get_by_test_id("made-key")
    secret = made.get_by_test_id("secret").inner_text()
    assert secret.startswith("ac_")
    assert "BUILDIA_KEY" in made.inner_text()
    made.get_by_role("button", name="閉じる").click()
    expect(page.get_by_test_id("secret")).to_have_count(0)  # 秘密は一度だけ見せる
    key = next(k for k in KeyStore(root).listed() if k.name == "手元の-cli")
    assert key.entry == "cli"
    assert list(key.scopes) == ["read", "operate"]

    row = page.get_by_test_id(f"key-{key.key_id}")
    row.get_by_role("button", name="取り消す").click()
    dialog = page.get_by_test_id("confirm-dialog")
    dialog.get_by_role("button", name="やめる").click()
    assert KeyStore(root).verify(secret).revoked_at is None  # type: ignore[union-attr]
    row.get_by_role("button", name="取り消す").click()
    dialog.get_by_role("button", name="取り消す").click()
    expect(row).to_contain_text("取り消し済み")
    assert KeyStore(root).verify(secret).revoked_at is not None  # type: ignore[union-attr]


def test_the_command_palette_jumps_to_a_screen(page: Page, base_url: str) -> None:
    page.goto(base_url + "/p/demo/")
    page.get_by_role("heading", name="概要", exact=True).wait_for()
    page.keyboard.press("Control+k")
    palette = page.get_by_test_id("palette")
    expect(palette).to_be_visible()
    page.keyboard.type("実行の一覧")
    page.keyboard.press("Enter")
    page.get_by_role("heading", name="実行の一覧").wait_for()
    assert page.url.endswith("/p/demo/runs")


def test_the_theme_can_be_switched_to_dark(page: Page, base_url: str) -> None:
    page.goto(base_url + "/")
    html = page.locator("html")
    toggle = page.get_by_role("button", name=re.compile("^色："))
    for _ in range(3):
        if html.get_attribute("data-theme") == "dark":
            break
        toggle.click()
    expect(html).to_have_attribute("data-theme", "dark")
    page.reload()
    expect(html).to_have_attribute("data-theme", "dark")  # 選んだ色は残る
    page.evaluate("localStorage.removeItem('ac.theme')")


SCREENS = ["/", "/keys", "/p/demo/", "/p/demo/waiting", "/p/demo/failures", "/p/demo/runs", "/p/demo/settings"]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_main_screens_have_no_serious_accessibility_violations(page: Page, base_url: str, theme: str) -> None:
    if not AXE.exists():
        pytest.fail("ui/node_modules/axe-core が無い。ui/ で npm ci する")
    page.goto(base_url + "/")
    page.evaluate(f"localStorage.setItem('ac.theme', '{theme}')")
    try:
        problems: dict[str, list[str]] = {}
        for path in SCREENS:
            page.goto(base_url + path)
            page.get_by_role("heading", level=1).first.wait_for()
            page.wait_for_load_state("networkidle")
            page.add_script_tag(path=str(AXE))
            result = page.evaluate(
                "async () => (await axe.run(document))"  # WCAG の規則と、よい作法（best-practice）のすべて
                ".violations.filter(v => ['serious', 'critical'].includes(v.impact))"
                ".map(v => v.id + ': ' + v.nodes.slice(0, 3).map(n => n.target.join(' ')).join(', '))"
            )
            if result:
                problems[path] = result
        assert problems == {}
    finally:
        page.evaluate("localStorage.removeItem('ac.theme')")
