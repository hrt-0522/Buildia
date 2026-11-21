"""baton サーバーを launchd で常駐させる（基本設計書 2 節）。plist の中身を確かめる。"""

import plistlib
import socket
import sys
from pathlib import Path

import pytest

from baton.server.launchd import LABEL, PortInUseError, install, is_baton_health, plist_bytes


def test_plist_runs_the_server_and_keeps_it_alive(tmp_path: Path) -> None:
    data = plistlib.loads(
        plist_bytes(python="/x/.venv/bin/python", home=tmp_path / "home", workdir=Path("/x"), port=8765)
    )
    assert data["Label"] == LABEL
    assert data["ProgramArguments"] == [
        "/x/.venv/bin/python",
        "-m",
        "baton.server",
        "serve",
        "--home",
        str(tmp_path / "home"),
        "--port",
        "8765",
    ]
    assert data["RunAtLoad"] is True
    assert data["KeepAlive"] is True
    assert data["WorkingDirectory"] == "/x"
    # 出力はファイルに残す（画面に出しても誰も見ない）
    assert data["StandardOutPath"] == str(tmp_path / "home" / "server.log")
    assert data["StandardErrorPath"] == str(tmp_path / "home" / "server.log")


def test_install_refuses_a_port_someone_else_uses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """ほかのものが使っているポートで常駐させると、起動に失敗し続けて launchd が起こし直し続ける。先に断る。"""
    monkeypatch.setattr(sys, "platform", "darwin")
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        with pytest.raises(PortInUseError, match=str(port)):
            install(tmp_path / "home", port)


def test_health_proves_it_is_this_baton(tmp_path: Path) -> None:
    assert is_baton_health({"ok": True, "home": str(tmp_path)}, tmp_path)
    assert not is_baton_health({"ok": True, "home": "/somewhere/else"}, tmp_path)
    assert not is_baton_health("<html>ほかのアプリ</html>", tmp_path)


def test_the_service_runs_the_server_for_a_root() -> None:
    data = plistlib.loads(plist_bytes("/py", Path("/r"), Path("/w"), 8765, flag="--root"))
    assert data["ProgramArguments"] == ["/py", "-m", "baton.server", "serve", "--root", "/r", "--port", "8765"]


def test_the_service_gets_the_path_to_find_docker() -> None:
    """M8-try-2：launchd の PATH は短く、サーバーが起こした fleet が docker を見つけられずに落ち続けた。"""
    data = plistlib.loads(
        plist_bytes("/py", Path("/r"), Path("/w"), 8765, flag="--root", path="/opt/homebrew/bin:/usr/bin")
    )
    assert data["EnvironmentVariables"] == {"PATH": "/opt/homebrew/bin:/usr/bin"}
