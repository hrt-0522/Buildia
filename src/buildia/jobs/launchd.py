"""Mac の受け口の見張りを launchd で常駐させる（ログインしている間、落ちても起こし直す）。"""

import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

LABEL = "dev.buildia.jobs"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
# 名前を変える前（Application Creator・Baton のころ）の登録
OLD_PLISTS = {
    label: Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
    for label in ("dev.application-creator.jobs", "dev.baton.jobs")
}


def plist_bytes(python: str, root: Path, uv: str, path: str) -> bytes:
    """launchd の PATH は短いので、入れたときの PATH を渡す（docker・colima・git を見つけられるように）。"""
    log = str(root / "runs" / "jobs" / "watcher.log")
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": [python, "-m", "buildia.jobs", "watch", "--root", str(root), "--uv", uv],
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
    remove_old()
    return PLIST


def remove_old() -> None:
    """古い名前の見張りを外す。古い見張りがこれを動かしているときは、ここで止まる。だから新しい見張りを起こしたあとに呼ぶ。"""
    for label, plist in OLD_PLISTS.items():
        if plist.exists():
            plist.unlink()
            subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{label}"], capture_output=True, check=False)


def uninstall() -> None:
    if PLIST.exists():
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(PLIST)], capture_output=True, check=False)
        PLIST.unlink()
