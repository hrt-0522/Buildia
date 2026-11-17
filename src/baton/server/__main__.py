"""baton サーバー

python -m baton.server serve [--home <状態の置き場所>] [--port 8765]   # 画面と API を出す。ランナーを見張る
python -m baton.server install-launchd [--home ...] [--port 8765]       # launchd で常駐させる（Mac）
python -m baton.server uninstall-launchd
"""

import argparse
import sys
import threading
from pathlib import Path

import uvicorn

from baton.adapters.state import StateStore
from baton.server import launchd
from baton.server.app import create_app
from baton.server.supervisor import Supervisor

DEFAULT_HOME = Path.home() / "Library" / "Application Support" / "baton"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m baton.server")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("serve", "install-launchd"):
        p = sub.add_parser(name)
        p.add_argument("--home", type=Path, default=DEFAULT_HOME)
        p.add_argument("--port", type=int, default=8765)
    sub.add_parser("uninstall-launchd")
    args = parser.parse_args(argv)

    if args.command == "serve":
        args.home.mkdir(parents=True, exist_ok=True)
        supervisor = Supervisor(args.home, StateStore(args.home / "state.db"))
        threading.Thread(target=supervisor.run, name="supervisor", daemon=True).start()
        uvicorn.run(create_app(args.home), host="127.0.0.1", port=args.port, log_level="info")
        supervisor.stop.set()
    elif args.command == "install-launchd":
        print(f"置いた：{launchd.install(args.home.resolve(), args.port)}")
    else:
        launchd.uninstall()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
