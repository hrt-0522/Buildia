"""Mac の受け口の見張りを launchd で常駐させる（ログインしている間、落ちても起こし直す）。"""

import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

LABEL = "dev.baton.jobs"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def plist_bytes(python: str, root: Path, uv: str, path: str) -> bytes:
    """launchd の PATH は短いので、入れたときの PATH を渡す（docker・colima・git を見つけられるように）。"""
    log = str(root / "runs" / "jobs" / "watcher.log")
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": [python, "-m", "baton.jobs", "watch", "--root", str(root), "--uv", uv],
            "WorkingDirectory": str(root),
            "EnvironmentVariables": {"PATH": path},
            "RunAtLoad": True,
            "KeepAlive": True,
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }
    )


def install(root: Path) -> Path:
    if sys.platform != "darwin":
        raise RuntimeError("launchd は Mac だけ")
    uv = shutil.which("uv")
    if uv is None:
        raise RuntimeError("uv が見つからない")
    uninstall()
    (root / "runs" / "jobs").mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plist_bytes(sys.executable, root, uv, os.environ.get("PATH", "/usr/bin:/bin")))
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(PLIST)], check=True)
    return PLIST


def uninstall() -> None:
    if PLIST.exists():
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(PLIST)], capture_output=True, check=False)
        PLIST.unlink()
