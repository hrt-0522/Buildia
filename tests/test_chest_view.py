"""同梱ファイルだけを開き、ネイティブ側の呼び出しを模擬する。"""

import os
import socket
import time
from collections.abc import Iterator
from pathlib import Path
from threading import Thread

import httpx
import pytest
import uvicorn
from playwright.sync_api import Browser, Page, Route, sync_playwright

from buildia.pirate_puzzle import generate, start
from buildia.portal_api import create_app

ENTRY = Path(__file__).parents[1] / "mobile/chest/index.html"
PUZZLE = {
    "version": 1,
    "attempt": "a7",
    "component": "chestChoice",
    "clue": "海賊の宝は星の印の箱にある。どちらかな？",
    "choices": [{"id": "left", "icon": "moon"}, {"id": "right", "icon": "star"}],
}


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as p:
        try:
            instance = p.chromium.launch(executable_path=os.getenv("BUILDIA_CHROMIUM") or None)
        except Exception as exc:
            if os.getenv("BUILDIA_REQUIRE_BROWSER") == "1":
                raise
            pytest.skip(f"Chromium が使えない：{exc}")
        yield instance
        instance.close()


@pytest.fixture
def page(browser: Browser) -> Iterator[Page]:
    view = browser.new_page(reduced_motion="reduce", has_touch=True)
    requests: list[str] = []
    errors: list[str] = []
    view.on("request", lambda request: requests.append(request.url))
    view.on("pageerror", lambda error: errors.append(str(error)))
    view.context.set_offline(True)
    view.add_init_script("""window.events = [];
        addEventListener('chest', e => events.push(e.detail));
        addEventListener('securitypolicyviolation', e => events.push(e.blockedURI));""")
    # WebView の同梱リソース解決を模擬。実サーバーも外部接続も使わない。
    origin = "https://bundle.invalid/"

    def bundle(route: Route) -> None:
        name = route.request.url.removeprefix(origin)
        if name in {"index.html", "chest.css", "chest.js", "island.svg"}:
            route.fulfill(path=ENTRY.parent / name)
        else:
            route.abort()

    view.route("**/*", bundle)
    view.goto(origin + ENTRY.name)

    yield view
    assert view.evaluate("!localStorage.length && !sessionStorage.length")
    view.close()
    assert not errors
    assert {url.removeprefix(origin) for url in requests} <= {"index.html", "chest.css", "chest.js", "island.svg"}


def test_corresponding_verdict_only(page: Page) -> None:
    assert page.evaluate("p => Chest.open(p,'pair')", PUZZLE)
    assert not page.evaluate("p => Chest.open(p,'flip')", PUZZLE)
    assert not page.evaluate("Chest.result({})")
    page.get_by_role("button", name="星の箱").tap()
    assert page.get_by_role("button", name="月の箱").is_disabled()
    page.evaluate("""document.querySelectorAll('main button').forEach(b =>
        b.dispatchEvent(new MouseEvent('click')))""")
    (event,) = page.evaluate("events")
    assert event == dict(type="choose", attempt="a7", operation=event["operation"], choice="right")
    assert event["operation"]
    reply = {k: v for k, v in event.items() if k != "type"} | {"correct": False}
    mismatches: list[dict[str, object]] = [
        dict(attempt="old"),
        dict(operation="old"),
        dict(choice="left"),
        dict(correct=1),
        dict(url="https://example.org"),
    ]
    for bad in mismatches:
        assert not page.evaluate("r => Chest.result(r)", reply | bad)
    assert page.evaluate("r => Chest.result(r)", reply)
    assert "不正解" in page.get_by_role("status").inner_text()
    assert not page.evaluate("r => Chest.result(r)", reply | {"correct": True})
    page.get_by_role("button", name="閉じる").click()
    assert page.evaluate("events") == [event, {"type": "close", "attempt": "a7"}]
    assert not page.evaluate("p => Chest.open(p,'pair')", PUZZLE)


def test_reject_untrusted_data(page: Page) -> None:
    bad = page.evaluate(
        """p => {
      const invalid = [null, [], {...p, answer:'right'}, ...[2,true,'1',1.1].map(version=>({...p,version})),
        ...['', 'x/y', 'a\\n', 1, 'a'.repeat(65)].map(attempt=>({...p,attempt})),
        {...p, component:'html'}, {...p, clue:'<script>alert(1)</script>'},
        {...p, choices:[...p.choices].reverse()}, {...p,choices:[...p.choices,{}]},
        ...[{id:'right'}, {icon:'star'}, {icon:'https://example.org'}, {icon:'sun'}, {code:'x'}]
          .map(x=>({...p,choices:[{...p.choices[0],...x},p.choices[1]]}))];
      return invalid.filter(x=>Chest.open(x,'pair')).length + Number(Chest.open(p,'html'))
    }""",
        PUZZLE,
    )
    assert bad == 0
    assert not page.get_by_role("button", name="月の箱").count()
    assert page.evaluate("events") == []


@pytest.mark.parametrize(("width", "height"), [(320, 480), (390, 844), (568, 320), (844, 390)])
@pytest.mark.parametrize("mode", ["pair", "flip"])
def test_play(page: Page, width: int, height: int, mode: str) -> None:
    page.set_viewport_size({"width": width, "height": height})
    puzzle = PUZZLE | {
        "clue": "海賊の宝は月の印の箱にある。どちらかな？",
        "choices": [{"id": "left", "icon": "star"}, {"id": "right", "icon": "moon"}],
    }
    assert page.evaluate("([p,m])=>Chest.open(p,m)", [puzzle, mode])
    assert page.get_by_text(str(puzzle["clue"])).is_visible()
    assert page.locator("main .mark").evaluate_all("marks => marks.map(mark=>mark.getAttribute('href'))") == [
        "#star",
        "#moon",
    ]
    assert page.locator("main svg:visible").count() == (1 if mode == "flip" else 2)
    check_layout(page)
    if mode == "flip":
        assert not page.get_by_text("月の箱").is_visible()
        page.get_by_role("button", name="次の箱").tap()
        page.get_by_role("button", name="前の箱").tap()
        page.mouse.move(width * 0.6, height * 0.6)
        page.mouse.down()
        page.mouse.move(width * 0.3, height * 0.6)
        page.mouse.up()
        assert page.get_by_text("月の箱").is_visible()
        assert page.evaluate("events") == []
        page.get_by_role("button", name="決定").press("Enter")
    else:
        page.get_by_role("button", name="月の箱").tap()
    (event,) = page.evaluate("events")
    assert event.pop("type") == "choose"
    assert event["choice"] == "right"
    assert page.locator("main .mark:visible").last.evaluate("m=>m.getBBox().width > 0")
    assert page.evaluate("r=>Chest.result(r)", event | {"correct": True})
    assert page.get_by_role("status").inner_text().startswith("正解")
    check_layout(page)


def check_layout(page: Page) -> None:
    assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
      document.documentElement.scrollHeight <= innerHeight && !document.getAnimations().length &&
      [...document.querySelectorAll('button,main svg,h1,p')].every(el=>{
        const r = el.getBoundingClientRect();
        return !r.width || (r.left>=0 && r.top>=0 && r.right<=innerWidth && r.bottom<=innerHeight &&
          (!el.matches('button') || (r.width>=44 && r.height>=44)));
      })""")


@pytest.mark.parametrize("mode", ["pair", "flip"])
def test_close_during_selection(page: Page, mode: str) -> None:
    # 装飾の欠落は操作を妨げない。閉じた画面に判定が届いても再開しない。
    page.route("**/island.svg", lambda route: route.abort())
    page.reload()
    assert page.evaluate("([p,m])=>Chest.open(p,m)", [PUZZLE, mode])
    page.get_by_role("button", name="決定" if mode == "flip" else "月の箱").tap()
    page.get_by_role("button", name="閉じる").tap()
    page.evaluate("document.querySelector('header button').click()")
    choice, close = page.evaluate("events")
    assert choice.pop("type") == "choose"
    assert choice["choice"] == "left"
    assert close == {"type": "close", "attempt": "a7"}
    assert not page.evaluate("r=>Chest.result(r)", choice | {"correct": True})
    assert not page.get_by_role("main").count()


def test_close_before_play(page: Page) -> None:
    assert not page.get_by_role("main").count()
    page.get_by_role("button", name="閉じる").press("Enter")
    assert not page.evaluate("p => Chest.open(p,'pair')", PUZZLE)
    assert page.evaluate("events") == [{"type": "close", "attempt": None}]


def test_generated_puzzle_round_trip(page: Page) -> None:
    """同梱の印で開始を検査し、画面の通知をそのまま採点して結果を返す。"""
    puzzle = generate(attempt="trip-275", players=1, theme="pirate", questions=1, left="star", target="moon")
    icons = page.locator("svg defs #moon, svg defs #star").evaluate_all("marks => marks.map(m => m.id)")
    state = start(puzzle, icons=set(icons))

    assert page.evaluate("json => Chest.open(JSON.parse(json), 'pair')", puzzle.model_dump_json())
    assert page.get_by_text(puzzle.clue).is_visible()
    page.get_by_role("button", name="月の箱").tap()
    (event,) = page.evaluate("events")
    assert event.pop("type") == "choose"
    state = state.select(turn=state.turn, **event)
    assert state.finished
    assert state.correct is True
    assert state.score == 1

    assert page.evaluate("reply => Chest.result(reply)", event | {"correct": state.correct})
    assert page.get_by_role("status").inner_text().startswith("正解")
    page.get_by_role("button", name="閉じる").tap()
    assert page.evaluate("events[1]") == {"type": "close", "attempt": puzzle.attempt}


@pytest.fixture(scope="module")
def portal() -> Iterator[httpx.Client]:
    """ホストだけが接続する実 HTTP サーバー。ポートは OS が割り当てる。"""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(), access_log=False, log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    pytest.fail("パズル API を起動できませんでした")
                time.sleep(0.01)
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
                yield client
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


@pytest.mark.parametrize(("instruction", "mode"), [("並べてタップ", "pair"), ("1枚ずつめくって決定", "flip")])
@pytest.mark.parametrize("correct", [True, False])
def test_portal_round_trip(page: Page, portal: httpx.Client, instruction: str, mode: str, correct: bool) -> None:
    """オフラインの画面と実 API の間をネイティブ役の Python が取り持つ。"""
    base = "/api/v1/portal/puzzles"
    prompt = f"1人で海賊の宝探しパズルを1問。{instruction}"
    issued = portal.post(base, json={"prompt": prompt}).raise_for_status().json()
    auth = {"Authorization": "Bearer " + issued.pop("token")}
    assert set(issued) == {"problem", "mode"}
    assert issued["mode"] == mode
    problem = issued["problem"]
    attempt = problem["attempt"]
    path = f"{base}/{attempt}"
    assert page.evaluate("([p,m]) => Chest.open(p,m)", [problem, issued["mode"]])
    assert page.get_by_text(problem["clue"]).is_visible()

    # 手掛かりと印だけで選ぶ。めくった時点では回答が発生しない。
    moon = ("月" in problem["clue"]) == correct
    icon = "moon" if moon else "star"
    selected = next(box["id"] for box in problem["choices"] if box["icon"] == icon)
    label = "月の箱" if moon else "星の箱"
    if mode == "flip":
        page.get_by_role("button", name="次の箱").tap()
        if selected == "left":
            page.get_by_role("button", name="前の箱").tap()
        assert page.get_by_text(label).is_visible()
        assert page.evaluate("events") == []
        page.get_by_role("button", name="決定").tap()
    else:
        page.get_by_role("button", name=label).tap()

    (event,) = page.evaluate("events")
    assert event.pop("type") == "choose"
    assert event.pop("attempt") == attempt
    assert set(event) == {"operation", "choice"}
    assert event["choice"] == selected
    reply = portal.post(path + "/answer", headers=auth, json=event).raise_for_status().json()
    assert reply == {"attempt": attempt, **event, "correct": correct}
    assert page.evaluate("r => Chest.result(r)", reply)
    assert page.get_by_role("status").inner_text().startswith("正解" if correct else "不正解")

    page.get_by_role("button", name="閉じる").tap()
    assert page.evaluate("events.slice(1)") == [{"type": "close", "attempt": attempt}]
    assert not page.get_by_role("main").count()
    assert portal.delete(path, headers=auth).status_code == 204
    assert portal.post(path + "/answer", headers=auth, json=event).status_code == 401
