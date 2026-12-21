"""開発用推論先の境界。CI では重みも外部通信も使わない。"""

import asyncio
import hashlib
import json
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from typing import Literal
from unittest.mock import Mock, patch

import puzzle_inference as inference
import pytest

from buildia.pirate_puzzle import Icon
from buildia.puzzle_composer import ICONS, Conditions, LocalComposer, Mode, Plan, _request, compose

PAIRS: tuple[tuple[Literal["pair", "single"], Literal["tap", "flip"]], ...] = (("pair", "tap"), ("single", "flip"))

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


def test_generation_uses_condition_grammar_and_model_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    weight = tmp_path / "tiny.gguf"
    weight.write_bytes(b"mock weight")
    monkeypatch.setattr(inference, "DIGEST", hashlib.sha256(weight.read_bytes()).hexdigest())
    backend = Mock()
    monkeypatch.setattr(inference, "import_module", lambda name: backend)
    predict = inference.load(weight)
    grammar = backend.LlamaGrammar.from_string
    model = backend.Llama.return_value
    model.return_value = {"choices": [{"finish_reason": "stop", "text": "unmodified"}]}
    assert predict(CASE) == "unmodified"
    grammar.assert_called_once_with(inference.grammar(CASE), verbose=False)
    assert model.call_args.kwargs["grammar"] is grammar.return_value
    seed = model.call_args.kwargs["seed"]
    prompt = model.call_args.args[0]
    assert CASE.target in prompt
    assert CASE.mode in prompt
    model.return_value = {"choices": [{"finish_reason": "length", "text": "incomplete"}]}
    with pytest.raises(ValueError, match="incomplete"):
        predict(Conditions("star", "pair", False, False))
    assert model.call_args.args[0] != prompt
    assert model.call_args.kwargs["seed"] != seed
    assert grammar.call_args.args[0] == inference.grammar(Conditions("star", "pair", False, False))


@pytest.mark.parametrize("target", [None, "star", "moon"])
@pytest.mark.parametrize("mode", [None, "pair", "flip"])
@pytest.mark.parametrize("quick", [False, True])
@pytest.mark.parametrize("five", [False, True])
def test_exact_language(target: Icon | None, mode: Mode | None, quick: bool, five: bool) -> None:
    case = Conditions(target, mode, quick, five)
    # root の選択肢は JSON 文字列リテラルのみ。全展開して独立に列挙した正解集合と比べる。
    rule = inference.grammar(case)
    assert rule.startswith("root ::= ")
    choices = rule.removeprefix("root ::= ").split(" | ")
    actual = {Plan.model_validate_json(json.loads(item)) for item in choices}
    expected = {
        Plan(version=1, component="chestChoice", target=icon, left=left, layout=layout, action=action)
        for icon in ICONS
        for left in ICONS
        for layout, action in PAIRS
        if target in (None, icon) and mode in (None, "pair" if layout == "pair" else "flip")
    }
    assert actual == expected
    assert len(choices) == len(expected)


@pytest.mark.parametrize("output", ["{", "x" * 16385, "inconsistent"], ids=["invalid", "oversize", "inconsistent"])
def test_bad_generation_falls_back(output: str) -> None:
    if output == "inconsistent":
        output = Plan(
            version=1, component="chestChoice", target="moon", left="star", layout="single", action="tap"
        ).model_dump_json()
    with inference.server(lambda _: output, 0) as http:
        thread = Thread(target=http.handle_request, daemon=True)
        thread.start()
        client = LocalComposer(http.server_port, inference.MODEL)
        with patch("buildia.puzzle_composer.secrets.choice", return_value="moon") as choose:
            assert asyncio.run(compose(CASE, client)).matches(CASE)
            choose.assert_called_once()
        thread.join(timeout=3)
        assert not thread.is_alive()
