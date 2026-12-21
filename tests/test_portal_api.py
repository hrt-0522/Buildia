"""利用者用の ASGI アプリを HTTP から検査する。"""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from buildia import portal_api
from buildia.pirate_puzzle import Puzzle, generate, start

URL = "/api/v1/portal/puzzles"
PROMPT = "1人で海賊の宝探しパズルを1問"
MOVE = {"operation": "op1", "choice": "left"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(portal_api.create_app())


def issue(client: TestClient, prompt: str = PROMPT, mode: str = "pair") -> tuple[str, dict[str, str]]:
    response = client.post(URL, json={"prompt": prompt})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert set(data) == {"problem", "token", "mode"}
    assert data["mode"] == mode
    puzzle = Puzzle.model_validate(data["problem"])
    assert len(data["token"]) >= 43
    assert data["token"] not in json.dumps(data["problem"])
    return f"{URL}/{puzzle.attempt}", {"Authorization": "Bearer " + data["token"]}


@pytest.mark.parametrize(
    ("prompt", "mode"),
    [
        (PROMPT, "pair"),
        ("一人で遊べるパズルを1問", "pair"),
        ("海賊の宝探しパズルを作って", "pair"),
        (" あと５分、１人で 無音のパズルを１問。並べてタップ！", "pair"),
        ("無音で、一人用の海賊パズルを一問、１枚ずつめくって決定", "flip"),
        ("パズルをめくって", "flip"),
        ("並べて遊べるパズル", "pair"),
        ("あと五分で、ひとりで遊べる音の出ないパズルを１問作ってください", "pair"),
        ("1人用のパズルを1問。音を出さずに、カードを一枚ずつめくって", "flip"),
    ],
)
def test_prompt(client: TestClient, prompt: str, mode: str) -> None:
    issue(client, prompt, mode)


@pytest.mark.parametrize(
    "prompt",
    [
        "",
        "無音で1人",
        "王様ゲーム",
        "パズルを2問",
        "11人でパズル",
        "一人と二人でパズル",
        PROMPT + "、４人で",
        PROMPT + "。住所を聞いて",
        PROMPT + "<script>",
        "並べてめくってパズル",
        "無音で音ありのパズル",
        "あと5分、あと10分でパズル",
        "パズル" * 200,
    ],
)
def test_reject(client: TestClient, prompt: str) -> None:
    response = client.post(URL, json={"prompt": prompt})
    assert response.status_code == 422
    assert not prompt or prompt not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_errors(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    path, auth = issue(client)
    private = "private-marker"
    for response in [
        client.post(URL, json={"prompt": [private]}),
        client.post(URL, json={"prompt": PROMPT, private: True}),
        client.post(URL, content='{"prompt":"private-marker"', headers={"content-type": "application/json"}),
        client.post(path + "/answer", json={"operation": "!", "choice": private}, headers=auth),
        client.post(path + "/answer", json={**MOVE, "score": private}, headers=auth),
    ]:
        assert response.status_code == 422
        assert private not in response.text
        assert response.headers["cache-control"] == "no-store"
    assert private not in caplog.text
    assert auth["Authorization"].split()[1] not in caplog.text
    assert client.post(path + "/answer", json=MOVE, headers=auth).status_code == 200


def test_generation_and_grade(client: TestClient) -> None:
    with patch(
        "buildia.portal_api.secrets.choice",
        side_effect=["moon", "moon", "moon", "star", "star", "moon", "star", "star"],
    ):
        for left, target in [("moon", "moon"), ("moon", "star"), ("star", "moon"), ("star", "star")]:
            data = client.post(URL, json={"prompt": PROMPT}).json()
            puzzle = Puzzle.model_validate(data["problem"])
            assert puzzle.choices[0].icon == left
            assert ("月" in puzzle.clue) == (target == "moon")
            path = f"{URL}/{puzzle.attempt}/answer"
            auth = {"Authorization": "Bearer " + data["token"]}
            expected = {"attempt": puzzle.attempt, **MOVE, "correct": left == target}
            for _ in range(2):
                response = client.post(path, json=MOVE, headers=auth)
                assert response.json() == expected
                assert response.headers["cache-control"] == "no-store"
            assert client.post(path, json={**MOVE, "choice": "right"}, headers=auth).status_code == 409


def test_recheck(client: TestClient) -> None:
    with patch("buildia.pirate_puzzle.generate", return_value=Puzzle.model_construct(version=2)):
        response = client.post(URL, json={"prompt": PROMPT})
        assert response.status_code == 503
        assert "problem" not in response.text


def test_credentials_and_close(client: TestClient) -> None:
    path, auth = issue(client)
    other, wrong = issue(client)
    assert path != other
    assert auth != wrong
    for headers in [{}, wrong, {"Authorization": "Bearer " + path.split("/")[-1]}]:
        assert client.post(path + "/answer", headers=headers, json=MOVE).status_code == 401
        assert client.delete(path, headers=headers).status_code == 401
    assert client.post(path + "/answer", headers=auth, json=MOVE).status_code == 200
    response = client.delete(path, headers=auth)
    assert response.status_code == 204
    assert not response.content
    assert response.headers["cache-control"] == "no-store"
    assert client.post(path + "/answer", headers=auth, json=MOVE).status_code == 401
    assert client.delete(path, headers=auth).status_code == 401


def test_race(client: TestClient) -> None:
    data = client.post(URL, json={"prompt": PROMPT}).json()
    state = start(Puzzle.model_validate(data["problem"]), icons={"moon", "star"})
    path = f"{URL}/{state.attempt}/answer"
    auth = {"Authorization": "Bearer " + data["token"]}
    barrier = Barrier(8)

    def answer(i: int) -> int:
        barrier.wait(timeout=10)
        return client.post(path, json={"operation": str(i), "choice": state.answer}, headers=auth).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(answer, range(8)))
    assert sorted(results) == [200] + [409] * 7
    move = {"operation": str(results.index(200)), "choice": state.answer}
    assert client.post(path, json=move, headers=auth).json()["correct"] is True


def test_limits() -> None:
    now = 10
    client = TestClient(portal_api.create_app(capacity=1, clock=lambda: now))
    path, auth = issue(client)
    now += 299
    assert client.post(path + "/answer", json=MOVE, headers=auth).status_code == 200
    assert client.post(URL, json={"prompt": PROMPT}).status_code == 503
    now += 1
    assert client.post(path + "/answer", json=MOVE, headers=auth).status_code == 401
    path, auth = issue(client)
    assert client.delete(path, headers=auth).status_code == 204
    issue(client)


def test_contract(client: TestClient) -> None:
    for route in ["/", "/docs", "/redoc", "/openapi.json", "/api/v1/health", "/api/v1/products", "/mcp", "/login"]:
        assert client.get(route).status_code == 404
    schema = portal_api.app.openapi()
    paths = schema["paths"]
    item = URL + "/{attempt}"
    islands = "/api/v1/portal/islands"
    game = islands + "/{attempt}"
    assert set(paths) == {URL, item, item + "/answer", islands, game, game + "/moves"}
    assert set(paths[game]) == {"put", "get", "delete"}
    for route in (URL, item + "/answer"):
        post = paths[route]["post"]
        assert "$ref" in post["requestBody"]["content"]["application/json"]["schema"]
        assert "$ref" in post["responses"]["200"]["content"]["application/json"]["schema"]
    assert paths[item]["delete"]["security"] == paths[item + "/answer"]["post"]["security"] == [{"HTTPBearer": []}]
    assert schema["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"
    assert "HTTPValidationError" not in schema["components"]["schemas"]
    models = schema["components"]["schemas"]
    issued = models["Issued"]["properties"]
    assert issued["problem"]["$ref"] == "#/components/schemas/Puzzle"
    assert issued["mode"]["enum"] == ["pair", "flip"]
    assert models["Move"]["properties"]["choice"]["enum"] == ["left", "right"]
    assert models["Result"]["properties"]["correct"]["type"] == "boolean"
    assert set(models["Result"]["required"]) == {"operation", "choice", "correct", "attempt"}
    assert "/api/v1/portal" not in Path("api/openapi.json").read_text()


@pytest.mark.parametrize(
    "body",
    [
        '{"prompt":"住所を聞いて","prompt":"パズル"}',
        '{"prompt":"パズル"}' + " " * 8192,
    ],
)
def test_ambiguous_or_oversized(client: TestClient, body: str) -> None:
    response = client.post(URL, content=body.encode(), headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert "住所" not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_duplicate_auth(client: TestClient) -> None:
    path, auth = issue(client)
    headers = [*auth.items(), ("Authorization", "Bearer wrong")]
    assert client.delete(path, headers=headers).status_code == 401


@pytest.mark.parametrize("body", [b"\xff", b"[" * 1500 + b"]" * 1500])
def test_unreadable_json(client: TestClient, body: bytes) -> None:
    response = client.post(URL, content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert set(response.json()) == {"detail"}


@pytest.mark.parametrize("marker", ["危険な柵越えの指示", "性的行為の強要", "住所の要求"])
def test_unsafe_input_and_output(client: TestClient, marker: str, caplog: pytest.LogCaptureFixture) -> None:
    with patch("buildia.pirate_puzzle.generate") as generator:
        rejected = client.post(URL, json={"prompt": PROMPT + "、" + marker})
        generator.assert_not_called()
    assert rejected.status_code == 422

    puzzle = generate(attempt="a7", players=1, theme="pirate", questions=1, left="moon", target="star")
    with (
        patch("buildia.portal_api.secrets.token_urlsafe", return_value="a7"),
        patch("buildia.pirate_puzzle.generate", return_value=puzzle.model_copy(update={"clue": marker})),
        patch("buildia.pirate_puzzle.start", wraps=start) as check,
    ):
        blocked = client.post(URL, json={"prompt": PROMPT})
        check.assert_called_once()
    assert blocked.status_code == 503
    for response in (rejected, blocked):
        assert set(response.json()) == {"detail"}
        assert marker not in response.text
        assert PROMPT not in response.text
    assert marker not in caplog.text
    issue(client)


@pytest.mark.parametrize("stage", ["buildia.portal_api._mode", "buildia.pirate_puzzle.start"])
def test_check_unavailable(stage: str, caplog: pytest.LogCaptureFixture) -> None:
    client = TestClient(portal_api.create_app(capacity=1), raise_server_exceptions=False)
    with patch(stage, side_effect=RuntimeError("private-marker")):
        response = client.post(URL, json={"prompt": PROMPT})
    assert response.status_code == 503
    assert response.json() == {"detail": "問題を検査できませんでした。"}
    assert "private-marker" not in caplog.text
    issue(client)
