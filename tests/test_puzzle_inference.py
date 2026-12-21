"""開発用推論先の境界。CI では重みも外部通信も使わない。"""

import asyncio
import hashlib
import json
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from unittest.mock import Mock

import puzzle_inference as inference
import pytest

from buildia.puzzle_composer import Conditions, LocalComposer, Plan, _request, compose

CASE = Conditions("moon", "flip", False, True)


def test_digest_before_load(tmp_path: Path) -> None:
    path = tmp_path / "bad.gguf"
    path.write_bytes(b"GGUF")
    with pytest.raises(ValueError, match="SHA-256"):
        inference.load(path)


def test_loopback_and_fallback(capsys: pytest.CaptureFixture[str]) -> None:
    calls = []
    candidate = Plan(version=1, component="chestChoice", target="star", left="moon", layout="pair", action="tap")

    def predict(conditions: Conditions) -> str:
        calls.append(conditions)
        return candidate.model_dump_json()

    with inference.server(predict, 0) as http:
        assert http.server_address[0] == "127.0.0.1"
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            port = http.server_port
            client = LocalComposer(port, inference.MODEL)
            assert asyncio.run(client.propose(CASE)) == candidate
            assert asyncio.run(compose(CASE, client)).matches(CASE)
            assert asyncio.run(LocalComposer(port, "other").propose(CASE)) is None
            payload = _request(inference.MODEL, CASE)
            payload["messages"] = [{"role": "user", "content": "private-input"}]
            for body in (json.dumps(payload), "x" * 16385, "{"):
                conn = HTTPConnection("127.0.0.1", port, timeout=2)
                conn.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
                assert conn.getresponse().status >= 400
                conn.close()
        finally:
            http.shutdown()
            thread.join()
    assert calls == [CASE, CASE]
    assert capsys.readouterr() == ("", "")


def test_generation_uses_local_schema_and_model_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:

    weight = tmp_path / "tiny.gguf"
    weight.write_bytes(b"mock weight")
    monkeypatch.setattr(inference, "DIGEST", hashlib.sha256(weight.read_bytes()).hexdigest())
    backend = Mock()
    monkeypatch.setattr(inference, "import_module", lambda name: backend)
    predict = inference.load(weight)
    grammar = backend.LlamaGrammar.from_json_schema
    assert json.loads(grammar.call_args.args[0]) == Plan.model_json_schema()
    model = backend.Llama.return_value
    model.return_value = {"choices": [{"finish_reason": "stop", "text": "unmodified"}]}
    assert predict(CASE) == "unmodified"
    assert model.call_args.kwargs["grammar"] is grammar.return_value
    prompt = model.call_args.args[0]
    assert CASE.target in prompt
    assert CASE.mode in prompt
    model.return_value = {"choices": [{"finish_reason": "length", "text": "incomplete"}]}
    with pytest.raises(ValueError, match="incomplete"):
        predict(Conditions("star", "pair", False, False))
    assert model.call_args.args[0] != prompt
