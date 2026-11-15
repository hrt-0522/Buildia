"""baton サーバーを launchd で常駐させる（基本設計書 2 節）。plist の中身を確かめる。"""

import plistlib
from pathlib import Path

from baton.server.launchd import LABEL, plist_bytes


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
