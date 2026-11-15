"""baton サーバーを launchd で常駐させる（Mac にログインしている間、落ちても起こし直す）。"""

import os
import plistlib
import subprocess
import sys
from pathlib import Path

LABEL = "dev.baton.server"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def plist_bytes(python: str, home: Path, workdir: Path, port: int) -> bytes:
    log = str(home / "server.log")
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": [python, "-m", "baton.server", "serve", "--home", str(home), "--port", str(port)],
            "WorkingDirectory": str(workdir),
            "RunAtLoad": True,
            "KeepAlive": True,
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }
    )


def install(home: Path, port: int) -> Path:
    """plist を置き、launchd に読ませる（置き直すときは、先に外す）。"""
    if sys.platform != "darwin":
        raise RuntimeError("launchd は Mac だけ")
    home.mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", domain, str(PLIST)], capture_output=True, check=False)
    PLIST.write_bytes(plist_bytes(sys.executable, home, Path.cwd(), port))
    subprocess.run(["launchctl", "bootstrap", domain, str(PLIST)], check=True)
    return PLIST


def uninstall() -> None:
    if PLIST.exists():
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(PLIST)], capture_output=True, check=False)
        PLIST.unlink()
