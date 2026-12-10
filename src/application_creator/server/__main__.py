"""Application Creator サーバー

python -m application_creator.server serve --root <置き場所> [--port 8765]  # 複数のプロダクト。fleet を見張る
python -m application_creator.server serve [--home <状態の置き場所>] [--port 8765]  # プロダクト 1 つ
python -m application_creator.server install-launchd [--root ... | --home ...] [--port 8765]  # launchd で常駐させる
python -m application_creator.server uninstall-launchd
"""

import argparse
import atexit
import logging
import os
import sys
import threading
from pathlib import Path

import uvicorn

from application_creator.adapters.state import StateStore
from application_creator.adapters.telemetry import OtelTelemetry, from_env
from application_creator.core.telemetry import TelemetrySink
from application_creator.server import launchd
from application_creator.server.app import create_app, create_root_app
from application_creator.server.supervisor import Supervisor

DEFAULT_HOME = Path.home() / "Library" / "Application Support" / "baton"


def start_telemetry() -> TelemetrySink:
    """観測の口（docs/observability.md）。送り先は OTEL_EXPORTER_OTLP_ENDPOINT。無ければ何も送らない。"""
    sink = from_env(os.environ, service_name="application-creator-server")
    if isinstance(sink, OtelTelemetry):
        logging.getLogger("application_creator").addHandler(sink.log_handler())
        atexit.register(sink.shutdown)
    return sink


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m application_creator.server")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("serve", "install-launchd"):
        p = sub.add_parser(name)
        where = p.add_mutually_exclusive_group()
        where.add_argument("--home", type=Path, help="プロダクト 1 つの状態の置き場所（1 つだけ見る形）")
        where.add_argument("--root", type=Path, help="Application Creator の置き場所（複数のプロダクト。常駐の形。M8）")
        p.add_argument("--port", type=int, default=8765)
    sub.add_parser("uninstall-launchd")
    args = parser.parse_args(argv)

    if args.command == "serve" and args.root is not None:
        root = args.root.resolve()
        root.mkdir(parents=True, exist_ok=True)
        supervisor = Supervisor.for_fleet(root)
        threading.Thread(target=supervisor.run, name="supervisor", daemon=True).start()
        telemetry = start_telemetry()
        uvicorn.run(create_root_app(root, telemetry), host="127.0.0.1", port=args.port, log_level="info")
        supervisor.stop.set()
    elif args.command == "serve":
        home = args.home or DEFAULT_HOME
        home.mkdir(parents=True, exist_ok=True)
        supervisor = Supervisor(home, StateStore(home / "state.db"))
        threading.Thread(target=supervisor.run, name="supervisor", daemon=True).start()
        uvicorn.run(create_app(home, start_telemetry()), host="127.0.0.1", port=args.port, log_level="info")
        supervisor.stop.set()
    elif args.command == "install-launchd":
        target, flag = (args.root, "--root") if args.root is not None else (args.home or DEFAULT_HOME, "--home")
        print(f"置いた：{launchd.install(target.resolve(), args.port, flag)}")
    else:
        launchd.uninstall()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
