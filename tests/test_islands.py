import secrets
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from threading import Event
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from buildia import islands
from buildia.portal_api import create_app

BASE = "/api/v1/portal/islands"
P02 = "4人で5分、無音の謎解き。スマホは1台"
P09 = "4人で5分、声を出さずに遊べる謎解き"
ORDER = dict(version=1, revision=0, prompt=P02)
FIRST = dict(version=1, revision=1, operation="m1", turn=1, choice="animal")


def reserve(client: TestClient, budget: int = 300000) -> str:
    response = client.post(BASE, json={"version": 1, "remainingMs": budget, "retry": secrets.token_hex(32)})
    assert response.status_code == 200
    info = response.json()
    client.headers["Authorization"] = "Bearer " + info["token"]
    return f"{BASE}/{info['attempt']}"


@pytest.mark.parametrize("prompt", [P02, P09, "４人で遊べる謎解きを作ってください", "四人で謎解きがしたい"])
def test_order(prompt: str) -> None:
    client = TestClient(create_app())
    url = reserve(client)
    response = client.put(url, json=dict(ORDER, prompt=prompt))
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    view = response.json()["view"]
    assert set(view) == {"version", "islands", "turn", "choices", "clues"}
    assert view["choices"] == ["animal", "plant"]
    assert view["turn"] == 1
    assert not view["clues"]
    for kind in ("animal", "plant", "id"):
        assert len({i[kind] for i in view["islands"]}) == 5
    assert all(set(i) == {"id", "animal", "plant"} for i in view["islands"])


@pytest.mark.parametrize("route", list(product(("animal", "plant"), repeat=4)))
@pytest.mark.parametrize("win", [True, False])
def test_paths(route: tuple[str, ...], win: bool) -> None:
    client = TestClient(create_app())
    url = reserve(client)
    moves = url + "/moves"
    view = client.put(url, json=ORDER).json()["view"]
    board = view["islands"]
    candidates = {i["id"] for i in board}
    for turn, kind in enumerate(route, 1):
        event = dict(FIRST, turn=turn, revision=turn, operation=f"m{turn}", choice=kind)
        prev = view["clues"]
        view = client.post(moves, json=event).json()["view"]
        assert view["turn"] == turn + 1
        assert "correct" not in view
        assert view["clues"][:-1] == prev
        assert len(view["clues"]) == turn
        clue = view["clues"][-1]
        assert set(clue) == {"kind", "mark"}
        assert clue["kind"] == kind
        candidates.remove(next(i["id"] for i in board if i[kind] == clue["mark"]))
        assert len(candidates) == 5 - turn
        assert client.post(moves, json=event).json()["view"] == view
    assert view["choices"] == [i["id"] for i in board]
    answer = candidates.pop()
    choice = answer if win else next(i["id"] for i in board if i["id"] != answer)
    final = dict(FIRST, turn=5, revision=5, operation="all", choice=choice)
    result = client.post(moves, json=final).json()
    assert result["view"]["correct"] is win
    assert result["view"]["choices"] == []
    assert client.post(moves, json=final).json()["view"] == result["view"]
    assert client.post(moves, json=dict(final, operation="again", revision=6)).status_code == 409
    assert client.get(url).json()["view"] == result["view"]


def test_budget_and_edit() -> None:
    now = 0.0
    client = TestClient(create_app(clock=lambda: now, capacity=1))
    url = reserve(client, 280000)
    now = 40
    first = client.put(url, json=ORDER).json()
    assert first["remainingMs"] == 240000
    assert client.put(url, json=ORDER).json() == first
    assert client.put(url, json=dict(ORDER, prompt=P09)).status_code == 409
    edit = dict(ORDER, prompt=P09, revision=1)
    now = 60
    second = client.put(url, json=edit).json()
    assert second["remainingMs"] == 220000
    assert second["revision"] == 2
    assert client.get(url).json() == second
    assert client.post(url + "/moves", json=FIRST).status_code == 409
    now = 280
    assert client.get(url).status_code == 401
    assert client.put(url, json=edit).status_code == 401
    reserve(client)


@pytest.mark.parametrize(
    "prompt",
    [
        "4人で謎解き、スマホは2台",
        "4人で謎解き、複数台",
        "4人で謎解き、住所を入力",
        "謎解き",
        "4人4人謎解き",
        "4人で10分の謎解き",
        "4人で謎解き、無音じゃない",
    ],
)
def test_reject(prompt: str) -> None:
    client = TestClient(create_app())
    url = reserve(client)
    response = client.put(url, json=dict(ORDER, prompt=prompt))
    assert response.status_code == 422
    assert prompt not in response.text
    assert client.get(url).json()["view"] is None
    assert client.put(url, json=ORDER).status_code == 200


def test_conflict_close() -> None:
    client = TestClient(create_app())
    url = reserve(client)
    client.put(url, json=ORDER).raise_for_status()
    moves = url + "/moves"
    for bad in (dict(FIRST, version=True), dict(FIRST, turn=1.0), dict(FIRST, extra=1)):
        assert client.post(moves, json=bad).status_code == 422
    for bad in (dict(FIRST, turn=2), dict(FIRST, choice="A")):
        assert client.post(moves, json=bad).status_code == 409
    with ThreadPoolExecutor(2) as pool:
        statuses = list(
            pool.map(lambda c: client.post(moves, json=dict(FIRST, choice=c)).status_code, ["animal", "plant"])
        )
    assert sorted(statuses) == [200, 409]
    assert client.post(moves, json=dict(FIRST, turn=2, revision=2)).status_code == 409
    assert client.put(url, json=dict(ORDER, revision=2)).status_code == 409
    assert client.delete(url, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.delete(url).status_code == 204
    assert client.delete(url).status_code == 401
    assert client.post(moves, json=FIRST).status_code == 401
    assert client.get(url).status_code == 401


def test_unchecked() -> None:
    client = TestClient(create_app())
    url = reserve(client)
    with patch("buildia.islands.generate", return_value=None):
        assert client.put(url, json=ORDER).status_code == 503
    assert client.get(url).json()["view"] is None
    assert client.put(url, json=ORDER).status_code == 200


def test_checked_and_deterministic() -> None:
    plan = islands.generate()
    assert islands.check(plan) is True
    cases: list[dict[str, object]] = [
        dict(version=True),
        dict(order=plan.order[::-1] + plan.order),
        dict(order=plan.order[:1] * 4),
        dict(treasure=plan.order[0]),
        dict(islands=plan.islands[:1] * 5),
    ]
    for bad in cases:
        with pytest.raises(ValueError, match=r"島と印|整数|validation"):
            islands.check(plan.model_copy(update=bad))

    def play() -> islands.Game:
        game = islands.Game(plan)
        for turn, choice in enumerate(("animal", "plant", "plant", "animal", plan.treasure), 1):
            game = game.play(turn, choice)
        return game

    assert play() == play()
    assert play().correct is True


def test_reservation_replay() -> None:
    now = 0.0
    client = TestClient(create_app(clock=lambda: now, capacity=1))
    body = dict(version=1, remainingMs=300000, retry=secrets.token_hex(32))
    for value in (True, 0, -1, 300001, 1.5):
        assert client.post(BASE, json=dict(body, remainingMs=value)).status_code == 422
    ticket = client.post(BASE, json=body).json()
    now = 60
    replay = client.post(BASE, json=body).json()
    assert replay == dict(ticket, remainingMs=240000)
    assert client.post(BASE, json=dict(body, remainingMs=5000)).status_code == 409
    assert client.post(BASE, json=dict(body, retry=secrets.token_hex(32))).status_code == 503


def test_expiry_during_check() -> None:
    now = 0.0
    client = TestClient(create_app(clock=lambda: now))
    url = reserve(client)

    def slow(plan: islands.MapPlan) -> bool:
        nonlocal now
        now = 300
        return True

    with patch("buildia.islands.check", side_effect=slow):
        assert client.put(url, json=ORDER).status_code == 401
    assert client.get(url).status_code == 401


def test_failure_and_recovery() -> None:
    client = TestClient(create_app())
    url = reserve(client)
    assert client.put(url, json=ORDER, headers={"Authorization": "Bearer other"}).status_code == 401
    duplicate = '{"version":1,"version":1,"revision":0,"prompt":"4人で謎解き"}'
    assert client.put(url, content=duplicate, headers={"content-type": "application/json"}).status_code == 422
    first = client.put(url, json=ORDER).json()
    for failure in (None, False, RuntimeError("private")):
        with patch("buildia.islands.check", side_effect=[failure]):
            response = client.put(url, json=dict(ORDER, revision=1, prompt=P09))
        assert response.status_code == 503
        assert "private" not in response.text
        assert client.get(url).json()["view"] == first["view"]
    client.post(url + "/moves", json=FIRST).raise_for_status()
    latest = client.post(url + "/moves", json=dict(FIRST, turn=2, revision=2, operation="m2")).json()
    assert client.post(url + "/moves", json=FIRST).json()["view"] == latest["view"]
    assert client.put(url, json=ORDER).json()["revision"] == 3


@pytest.mark.parametrize("close", [True, False])
def test_retired_reservation(close: bool) -> None:
    now = 0.0
    client = TestClient(create_app(clock=lambda: now))
    body = dict(version=1, retry=secrets.token_hex(32), remainingMs=300000)
    ticket = client.post(BASE, json=body).json()
    if close:
        assert (
            client.delete(
                f"{BASE}/{ticket['attempt']}", headers={"Authorization": "Bearer " + ticket["token"]}
            ).status_code
            == 204
        )
    else:
        now = 300
    assert client.post(BASE, json=body).status_code == 409


@pytest.mark.parametrize(
    "prompt",
    ["4人で5分でできる無音のなぞ解き", "スマホを1台回して4人で遊べる謎解き", "4人で音を出さない謎解きをやりたい"],
)
def test_variants(prompt: str) -> None:
    client = TestClient(create_app())
    assert client.put(reserve(client), json=dict(ORDER, prompt=prompt)).status_code == 200


def test_close_while_checking() -> None:
    client = TestClient(create_app())
    url = reserve(client)
    started = Event()
    release = Event()

    def paused(plan: islands.MapPlan) -> bool:
        started.set()
        return release.wait(timeout=3)

    with patch("buildia.islands.check", side_effect=paused), ThreadPoolExecutor() as pool:
        pending = pool.submit(client.put, url, json=ORDER)
        assert started.wait(timeout=3)
        assert client.delete(url).status_code == 204
        release.set()
        assert pending.result().status_code == 401
    assert client.get(url).status_code == 401


def test_cross_attempt_and_expired_replay() -> None:
    now = 0.0
    app = create_app(clock=lambda: now)
    a, b = TestClient(app), TestClient(app)
    url = reserve(a)
    reserve(b)
    a.put(url, json=ORDER).raise_for_status()
    for client in (b, TestClient(app)):
        assert client.get(url).status_code == 401
        assert client.post(url + "/moves", json=FIRST).status_code == 401
        assert client.delete(url).status_code == 401
    a.post(url + "/moves", json=FIRST).raise_for_status()
    now = 300
    assert a.post(url + "/moves", json=FIRST).status_code == 401
    assert a.delete(url).status_code == 401


def test_invalid_generated_marks() -> None:
    client = TestClient(create_app())
    url = reserve(client)
    plan = islands.generate()
    first, *others = plan.islands
    for invalid in ("<script>", others[0].animal):
        bad = plan.model_copy(update={"islands": (first.model_copy(update={"animal": invalid}), *others)})
        with patch("buildia.islands.generate", return_value=bad):
            response = client.put(url, json=ORDER)
        assert response.status_code == 503
        assert invalid not in response.text
    assert client.get(url).json()["view"] is None


def test_draws_determine_map_order_and_treasure() -> None:
    animals = ["fox", "cat", "bear", "rabbit", "dog"]
    plants = ["pine", "rose", "palm", "cactus", "sunflower"]
    draws = [animals, plants, list("CDEBA"), animals[::-1], plants[::-1], list("ADBEC")]
    with patch("buildia.islands.SystemRandom") as rng:
        rng.return_value.sample.side_effect = draws
        first, second = islands.generate(), islands.generate()
    assert islands.check(first)
    assert islands.check(second)
    assert [i.animal for i in first.islands] == animals
    assert [i.plant for i in second.islands] == plants[::-1]
    assert first.order == tuple("CDEB")
    assert second.order == tuple("ADBE")
    assert (first.treasure, second.treasure) == ("A", "C")


def test_duplicate_headers_unknown_version_and_bad_body() -> None:
    client = TestClient(create_app())
    url = reserve(client)
    duplicate = [("Authorization", client.headers["Authorization"])] * 2
    assert client.put(url, json=ORDER, headers=duplicate).status_code == 401
    for version in (False, 1.0, "1", 2):
        assert client.put(url, json=dict(ORDER, version=version)).status_code == 422
    for body in ("{", " " * 8193):
        assert client.put(url, content=body, headers={"Content-Type": "application/json"}).status_code == 422
    assert client.get(url).json()["revision"] == 0
