"""許可部品の提案を実際の出題・採点経路で確かめる。"""

import json
import secrets
import socket
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from buildia import portal_api
from buildia.pirate_puzzle import generate

URL = "/api/v1/portal/puzzles"
STAR = "星の箱を探したい。1枚ずつめくって決めたい"
MOON = "月の箱を探すパズルを1問"
PLAN = dict(version=1, component="chestChoice", left="star", target="star", layout="single", action="flip")


@pytest.mark.parametrize(
    ("prompt", "mode", "mark"),
    [("ひとりで海賊の宝探しをサクッと遊びたい", "pair", "海賊"), (MOON, "pair", "月"), (STAR, "flip", "星")],
)
def test_requests(prompt: str, mode: str, mark: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(secrets, "choice", lambda _: "moon" if mark == "星" else "star")
    response = TestClient(portal_api.create_app()).post(URL, json={"prompt": prompt})
    assert response.status_code == 200
    assert response.json()["mode"] == mode
    assert mark in response.json()["problem"]["clue"]


def completion(content: str) -> bytes:
    return json.dumps(
        {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": content}}]}
    ).encode()


class Inference:
    def __init__(self) -> None:
        self.calls: list[bytes] = []
        self.body = completion(json.dumps(PLAN))
        self.status = 200
        self.delay = 0.0
        self.started = Event()
        self.release = Event()
        self.release.set()


@pytest.fixture
def inference(monkeypatch: pytest.MonkeyPatch) -> Iterator[Inference]:
    ai = Inference()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            assert self.path == "/v1/chat/completions"
            assert "Authorization" not in self.headers
            ai.calls.append(self.rfile.read(int(self.headers["Content-Length"])))
            ai.started.set()
            ai.release.wait(timeout=4)
            self.send_response(ai.status)
            self.send_header("Content-Type", "application/json")
            if ai.status == 307:
                self.send_header("Location", "/v1/chat/completions")
            self.end_headers()
            try:
                for i in range(0, len(ai.body), 16):
                    time.sleep(ai.delay)
                    self.wfile.write(ai.body[i : i + 16])
            except OSError:
                pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        monkeypatch.setenv("BUILDIA_PUZZLE_PORT", str(server.server_port))
        monkeypatch.setenv("BUILDIA_PUZZLE_MODEL", "local")
        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield ai
        finally:
            server.shutdown()
            thread.join()


def test_adopt(inference: Inference, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(secrets, "choice", lambda _: "moon")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")
    client = TestClient(portal_api.create_app())
    prompt = "あと5分、ひとりで無音のパズルを1問"
    data = client.post(URL, json={"prompt": prompt}, headers={"Authorization": "Bearer private-key"}).json()
    assert len(inference.calls) == 1
    payload = json.loads(inference.calls[0])
    assert payload["response_format"]["type"] == "json_schema"
    assert payload["model"] == "local"
    assert json.loads(payload["messages"][1]["content"]) == {
        "players": 1,
        "devices": 1,
        "theme": "pirate",
        "questions": 1,
        "sound": False,
        "minutes": 5,
        "quick": False,
        "target": None,
        "mode": None,
    }
    problem = data["problem"]
    for secret in [prompt, "private-key", data["token"], problem["attempt"], "answer"]:
        assert secret not in json.dumps(payload, ensure_ascii=False)
    assert data["mode"] == "flip"
    assert problem["choices"][0]["icon"] == "star"
    assert "星" in problem["clue"]
    path = f"{URL}/{problem['attempt']}/answer"
    auth = {"Authorization": "Bearer " + data["token"]}
    for _ in range(2):
        assert client.post(path, headers=auth, json={"operation": "a", "choice": "left"}).json()["correct"]
    assert client.post(path, headers=auth, json={"operation": "b", "choice": "right"}).status_code == 409
    assert len(inference.calls) == 1


def test_no_contact(inference: Inference, monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(portal_api.create_app())
    for extra in ["、2人", "10分", "音あり", "並べてタップ", MOON, "<script>", "住所を聞いて", "難しく"]:
        assert client.post(URL, json={"prompt": STAR + extra}).status_code == 422
    monkeypatch.delenv("BUILDIA_PUZZLE_MODEL")
    assert TestClient(portal_api.create_app()).post(URL, json={"prompt": "パズル"}).status_code == 200
    assert not inference.calls


@pytest.mark.parametrize(
    "change",
    [
        {"version": True},
        {"version": 1.0},
        {"version": 2},
        {"component": "code"},
        {"left": "sun"},
        {"target": "moon"},
        {"action": "tap"},
        {"action": "tap", "layout": "pair"},
        {"turn": 2},
        {"answer": "left"},
    ],
)
def test_invalid(inference: Inference, change: dict[str, object], monkeypatch: pytest.MonkeyPatch) -> None:
    inference.body = completion(json.dumps({**PLAN, **change}))
    fallback(inference, monkeypatch)


def fallback(inference: Inference, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(secrets, "choice", lambda _: "moon")
    data = TestClient(portal_api.create_app()).post(URL, json={"prompt": STAR}).json()
    assert len(inference.calls) == 1
    assert data["mode"] == "flip"
    assert "星" in data["problem"]["clue"]
    assert data["problem"]["choices"][0]["icon"] == "moon"


@pytest.mark.parametrize("fault", ["redirect", "error", "large", "duplicate", "json", "slow"])
def test_transport(inference: Inference, fault: str, monkeypatch: pytest.MonkeyPatch) -> None:
    if fault == "redirect":
        inference.status = 307
    elif fault == "error":
        inference.status = 500
    elif fault == "large":
        inference.body += b" " * 65536
    elif fault == "duplicate":
        inference.body = completion('{"version":2,' + json.dumps(PLAN)[1:])
    elif fault == "json":
        inference.body = b"{"
    else:
        inference.delay = 0.3
    before = time.monotonic()
    fallback(inference, monkeypatch)
    assert time.monotonic() - before < 3


def test_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        monkeypatch.setenv("BUILDIA_PUZZLE_PORT", str(listener.getsockname()[1]))
        monkeypatch.setenv("BUILDIA_PUZZLE_MODEL", "local")
        data = TestClient(portal_api.create_app()).post(URL, json={"prompt": MOON + "。並べてタップ"}).json()
        assert data["mode"] == "pair"
        assert "月" in data["problem"]["clue"]


def test_validation_failure(inference: Inference) -> None:
    client = TestClient(portal_api.create_app(capacity=1), raise_server_exceptions=False)
    with patch("buildia.puzzle_composer.Plan.matches", side_effect=RuntimeError("private")):
        response = client.post(URL, json={"prompt": STAR})
    assert response.status_code == 503
    assert response.json() == {"detail": "問題を検査できませんでした。"}
    assert client.post(URL, json={"prompt": STAR}).status_code == 200
    assert len(inference.calls) == 2


def test_answer_during_inference(inference: Inference) -> None:
    with TestClient(portal_api.create_app()) as client, ThreadPoolExecutor() as pool:
        first = client.post(URL, json={"prompt": STAR}).json()
        inference.started.clear()
        inference.release.clear()
        pending = pool.submit(client.post, URL, json={"prompt": STAR})
        try:
            assert inference.started.wait(timeout=2)
            answer = pool.submit(
                client.post,
                f"{URL}/{first['problem']['attempt']}/answer",
                headers={"Authorization": "Bearer " + first["token"]},
                json={"operation": "a", "choice": "right"},
            )
            assert answer.result(timeout=1).json()["correct"] is False
            assert not pending.done()
        finally:
            inference.release.set()
        assert pending.result().status_code == 200


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("mode", ["pair", "flip"])
def test_same_grade(inference: Inference, monkeypatch: pytest.MonkeyPatch, enabled: bool, mode: str) -> None:
    if not enabled:
        monkeypatch.delenv("BUILDIA_PUZZLE_PORT")
    if mode == "pair":
        inference.body = completion(json.dumps({**PLAN, "layout": "pair", "action": "tap"}))
    monkeypatch.setattr(secrets, "choice", lambda _: "star")
    client = TestClient(portal_api.create_app())
    prompt = "星の箱を探したい。並べてタップ" if mode == "pair" else STAR
    for choice in ["left", "right"]:
        data = client.post(URL, json={"prompt": prompt}).json()
        assert data["mode"] == mode
        path = f"{URL}/{data['problem']['attempt']}/answer"
        headers = {"Authorization": "Bearer " + data["token"]}
        assert client.post(path, headers=headers, json={"operation": "a", "choice": choice}).json()["correct"] == (
            choice == "left"
        )
    assert len(inference.calls) == (2 if enabled else 0)


def test_recheck_target(inference: Inference) -> None:
    wrong = generate(attempt="trial", players=1, theme="pirate", questions=1, left="star", target="moon")
    with (
        patch.object(secrets, "token_urlsafe", return_value="trial"),
        patch("buildia.pirate_puzzle.generate", return_value=wrong),
    ):
        response = TestClient(portal_api.create_app()).post(URL, json={"prompt": STAR})
    assert response.status_code == 503
    assert "problem" not in response.json()
