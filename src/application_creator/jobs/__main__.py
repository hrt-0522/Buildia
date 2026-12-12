"""Mac の受け口

python -m application_creator.jobs install     # 見張りを launchd で常駐させる（Application Creator の写しの根で動かす）
python -m application_creator.jobs uninstall
python -m application_creator.jobs watch --root <Application Creator の写し> [--uv <uv のパス>]   # launchd が動かすもの
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from application_creator.jobs import launchd
from application_creator.jobs.housekeeping import HOME, Housekeeper
from application_creator.jobs.watcher import Watcher


def restart() -> None:
    """最新にしたあと：サーバーを起こし直し（常駐していれば）、見張りも終わって launchd に起こし直させる。"""
    subprocess.run(
        ["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/dev.application-creator.server"],
        capture_output=True,
        check=False,
    )
    os._exit(0)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m application_creator.jobs")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("install")
    sub.add_parser("uninstall")
    watch = sub.add_parser("watch")
    watch.add_argument("--root", type=Path, required=True)
    watch.add_argument("--uv", default="uv")
    args = parser.parse_args(argv)
    if args.command == "install":
        print(f"置いた：{launchd.install(Path.cwd().resolve())}")
    elif args.command == "uninstall":
        launchd.uninstall()
    else:
        root = args.root.resolve()
        # 手が空いたときに、作り直せるキャッシュと、残す期間を過ぎた記録を片付ける
        housekeeper = Housekeeper(root, uv=args.uv, home=HOME if HOME.is_dir() else None)
        Watcher(root, uv=args.uv, restart=restart, env={"PYTHONUNBUFFERED": "1"}, housekeeper=housekeeper).watch()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
