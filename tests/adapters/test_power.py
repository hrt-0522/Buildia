"""Mac の蓋が開いている間、ランナーが caffeinate を持ち続ける（基本設計書 8.3 節）。"""

import os
import subprocess
import sys

import pytest

from application_creator.adapters import power


class FakeProcess:
    def __init__(self, args: list[str]) -> None:
        self.args = args
        self.terminated = False

    def terminate(self) -> None:
        self.terminated = True

    def wait(self, timeout: float | None = None) -> int:
        return 0


def test_caffeinate_on_mac_follows_this_process(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[FakeProcess] = []

    def fake_popen(args: list[str], **_: object) -> FakeProcess:
        started.append(FakeProcess(args))
        return started[-1]

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    with power.keep_awake():
        assert started[0].args == ["caffeinate", "-i", "-w", str(os.getpid())]
    assert started[0].terminated


def test_nothing_happens_elsewhere(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("caffeinate を起こした"))
    with power.keep_awake():
        pass
