"""Buildia サーバーを launchd で常駐させる（Mac にログインしている間、落ちても起こし直す）。"""

import hashlib
import os
import plistlib
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

LABEL = "dev.buildia.server"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
# 名前を変える前（Application Creator・Baton のころ）
OLD_PLISTS = tuple(
    Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
    for label in ("dev.application-creator.server", "dev.baton.server")
)


def plist_bytes(
    python: str, home: Path, workdir: Path, port: int, flag: str = "--home", path: str = "/usr/bin:/bin"
) -> bytes:
    """launchd の PATH は短いので、入れたときの PATH を渡す（ランナーが docker・git を見つけるため）。"""
    log = str(home / "server.log")
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": [
                python,
                "-m",
                "buildia.server",
                "serve",
                flag,
                str(home),
                "--port",
                str(port),
            ],
            "WorkingDirectory": str(workdir),
            "EnvironmentVariables": {"PATH": path},
            "RunAtLoad": True,
            "KeepAlive": True,
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }
    )


class PortInUseError(RuntimeError):
    pass


def port_in_use(port: int) -> bool:
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def instance_of(home: Path) -> str:
    """置き場所の印（/api/v1/health の instance）。置き場所のパスそのものは、鍵の要らない答えに出さない。"""
    return hashlib.sha256(str(home.resolve()).encode()).hexdigest()[:16]


def is_buildia_health(body: Any, home: Path) -> bool:
    """/api/v1/health の返事が、この置き場所のものか（同じポートにほかのアプリがいても、取り違えない）。"""
    if not isinstance(body, dict) or body.get("ok") is not True:
        return False
    # 前の版（/api/health）は置き場所のパスそのものを返していた。置き直すときに、前の版も自分と分かるように
    return body.get("instance") == instance_of(home) or body.get("home") == str(home)


def install(home: Path, port: int, flag: str = "--home") -> Path:
    """plist を置き、launchd に読ませる（置き直すときは、先に外す）。

    ポートをほかのものが使っていたら断る。そのまま置くと、起動に失敗し続け、launchd が起こし直し続けるため。
    """
    if sys.platform != "darwin":
        raise RuntimeError("launchd は Mac だけ")
    uninstall()  # 前の Buildia が動いていたら止める（そのポートが空くまで少し待つ）
    for _ in range(10):
        if not port_in_use(port):
            break
        time.sleep(0.5)
    else:
        raise PortInUseError(f"ポート {port} はほかのものが使っている。--port で別のポートにする")
    home.mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    domain = f"gui/{os.getuid()}"
    path = os.environ.get("PATH", "/usr/bin:/bin")
    PLIST.write_bytes(plist_bytes(sys.executable, home, Path.cwd(), port, flag, path))
    subprocess.run(["launchctl", "bootstrap", domain, str(PLIST)], check=True)
    return PLIST


def uninstall() -> None:
    """古い名前で置いたものも外す（同じポートを取り合わないように）。"""
    for plist in (*OLD_PLISTS, PLIST):
        if plist.exists():
            subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(plist)], capture_output=True, check=False)
            plist.unlink()
