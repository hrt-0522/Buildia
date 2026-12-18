"""比較中も通常の出題、提案の検査、採点を通す。"""

import json
import secrets
import socket
from unittest.mock import patch

import httpx2
import puzzle_benchmark as bench
import pytest

from buildia import pirate_puzzle
from buildia.puzzle_composer import LocalComposer, Plan


def test_offline(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("BUILDIA_PUZZLE_PORT", "12345")
    monkeypatch.setenv("BUILDIA_PUZZLE_MODEL", "private-model")
    monkeypatch.setattr(secrets, "choice", lambda _: "star")
    with patch.object(socket.socket, "connect", side_effect=AssertionError):
        bench.main(["--repeat", "2"])
    output = capsys.readouterr().out
    for secret in ("private-model", "星の箱", "海賊の宝", "choices", "left", "right", "attempt", "token", "Bearer"):
        assert secret not in output
    result = json.loads(output)
    assert "未測定" in result["local"]
    rows = result["runs"]
    assert set(rows) == {"rule", "mock_ok", "mock_mismatch", "mock_invalid", "mock_unavailable", "mock_timeout"}
    for name, row in rows.items():
        assert row["trials"] == row["issued"] == row["grading_ok"] == 8
        assert row["failed"] == row["violations"] == 0
        assert row["server_ms"] > 0
        assert row["valid"] == row["accepted"] == (8 if name == "mock_ok" else 0)
        assert sum(row["rejected"].values()) == (0 if name in ("rule", "mock_ok") else 8)
        if name not in ("rule", "mock_ok"):
            assert row["rejected"][name.removeprefix("mock_")] == 8


def test_no_configuration(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delenv("BUILDIA_PUZZLE_PORT", raising=False)
    with patch.object(LocalComposer, "propose", side_effect=AssertionError):
        bench.main(["--local", "--repeat", "1"])
    report = json.loads(capsys.readouterr().out)
    assert "未測定" in report["local"]
    assert set(report["runs"]) == {"rule"}


def test_detect_violation_and_issue_failure() -> None:
    with (
        patch.object(Plan, "matches", return_value=True),
        patch.object(pirate_puzzle, "generate", side_effect=ValueError("private")),
    ):
        row = bench.measure("mock_mismatch", 1)
    assert row.violations == row.accepted == row.failed == 4
    assert row.valid == row.issued == row.grading_ok == 0


def test_bad_grading() -> None:
    with patch.object(pirate_puzzle.State, "select", side_effect=ValueError):
        row = bench.measure("rule", 1)
    assert row.issued == 4
    assert row.failed == row.grading_ok == 0


def test_equal_fallback_is_not_adoption(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(secrets, "choice", lambda _: "star")
    # 最初の検査だけ不合格にし、同じ値のルール案を通す。
    with patch.object(Plan, "matches", side_effect=[False, True] * 4):
        row = bench.measure("mock_ok", 1)
    assert row.proposed == row.valid == row.issued == 4
    assert row.accepted == 0
    assert row.rejected == {"other": 4}


def test_local_with_fake_transport(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("BUILDIA_PUZZLE_PORT", "12345")
    monkeypatch.setenv("BUILDIA_PUZZLE_MODEL", "private-model")
    urls: list[str] = []

    async def send(_transport: httpx2.AsyncHTTPTransport, request: httpx2.Request) -> httpx2.Response:
        urls.append(str(request.url))
        return bench._reply("mock_ok", request)

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", send)
    bench.main(["--local", "--repeat", "1"])
    output = capsys.readouterr().out
    assert "private-model" not in output
    rows = json.loads(output)["runs"]
    assert set(rows) == {"rule", "local"}
    assert rows["local"]["accepted"] == 4
    assert urls == ["http://127.0.0.1:12345/v1/chat/completions"] * 4


@pytest.mark.parametrize("args", [["--loc"], ["--repeat", "0"], ["--repeat", "65"], ["--repeat", "private-value"]])
def test_bad_args(args: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with patch.object(bench, "measure", side_effect=AssertionError), pytest.raises(SystemExit) as error:
        bench.main(args)
    assert error.value.code == 2
    assert "private-value" not in capsys.readouterr().err
