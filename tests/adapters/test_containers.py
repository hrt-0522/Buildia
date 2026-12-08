"""Docker への接続先。Python の docker ライブラリは docker の context を読まないので、自分で解く（Colima のため）。"""

import subprocess

import pytest

from application_creator.adapters import containers


def test_docker_host_env_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOCKER_HOST", "unix:///x/docker.sock")
    assert containers.docker_host() == "unix:///x/docker.sock"


def test_falls_back_to_current_docker_context(monkeypatch: pytest.MonkeyPatch) -> None:
    """Colima は context（例：unix:///Users/me/.colima/default/docker.sock）で接続先を持つ。"""
    monkeypatch.delenv("DOCKER_HOST", raising=False)

    def fake_run(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        assert args[:3] == ["docker", "context", "inspect"]
        return subprocess.CompletedProcess(args, 0, stdout="unix:///Users/me/.colima/default/docker.sock\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert containers.docker_host() == "unix:///Users/me/.colima/default/docker.sock"


def test_no_context_means_library_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DOCKER_HOST", raising=False)

    def fake_run(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 1, stdout="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert containers.docker_host() is None
