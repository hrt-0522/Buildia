"""Application Creator サーバー

python -m application_creator.server serve --root <置き場所> [--port 8765]  # 複数のプロダクト。fleet を見張る
python -m application_creator.server serve [--home <状態の置き場所>] [--port 8765]  # プロダクト 1 つ
python -m application_creator.server install-launchd [--root ... | --home ...] [--port 8765]  # launchd で常駐させる
python -m application_creator.server uninstall-launchd
python -m application_creator.server keys create --root <場所> --name 画面 --entry screen \
    --scope read --scope operate --scope admin
python -m application_creator.server keys list --root <置き場所>
python -m application_creator.server keys revoke --root <置き場所> <鍵の番号>
"""

import argparse
import atexit
import logging
import os
import sys
import threading
from pathlib import Path

import uvicorn

from application_creator.adapters import analysis
from application_creator.adapters.state import StateStore
from application_creator.adapters.telemetry import OtelTelemetry, from_env
from application_creator.core.telemetry import TelemetrySink
from application_creator.server import launchd
from application_creator.server.app import create_app, create_root_app
from application_creator.server.keys import SCOPES, KeyStore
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
    keys_cmd = sub.add_parser("keys", help="入口ごとの鍵（docs/api.md#keys）")
    keys_sub = keys_cmd.add_subparsers(dest="keys_command", required=True)
    for name in ("create", "list", "revoke"):
        k = keys_sub.add_parser(name)
        k.add_argument("--root", type=Path, required=True, help="サーバーの置き場所（--root か --home に渡したもの）")
        if name == "create":
            k.add_argument("--name", required=True)
            k.add_argument("--entry", choices=["screen", "cli", "mcp"], required=True)
            k.add_argument("--scope", choices=list(SCOPES), action="append", required=True)
            k.add_argument("--port", type=int, default=8765, help="ログインの URL に使うポート")
        if name == "revoke":
            k.add_argument("key_id")
    args = parser.parse_args(argv)

    if args.command == "keys":
        return keys_main(args)

    if args.command == "serve" and args.root is not None:
        root = args.root.resolve()
        root.mkdir(parents=True, exist_ok=True)
        supervisor = Supervisor.for_fleet(root)
        threading.Thread(target=supervisor.run, name="supervisor", daemon=True).start()
        # 観測の記録を先に読んでおく（最初に「品質と費用」を開いたときに待たせない。#186）
        threading.Thread(target=analysis.LATEST, args=(root / "telemetry",), name="warm", daemon=True).start()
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


def keys_main(args: argparse.Namespace) -> int:
    """鍵を作る・並べる・取り消す。鍵そのものは作ったときに一度だけ出す。"""
    store = KeyStore(args.root.resolve())
    if args.keys_command == "create":
        secret, key = store.create(args.name, args.entry, args.scope)
        print(f"鍵を作った（番号 {key.key_id}、範囲 {', '.join(key.scopes)}）。鍵はここでしか見られない：")
        print(secret)
        if key.entry == "screen":
            print(f"画面のログインの URL：http://127.0.0.1:{args.port}/login#{secret}")
        return 0
    if args.keys_command == "list":
        for k in store.listed():
            state = "取り消し済み" if k.revoked_at else "有効"
            print(f"{k.key_id}  {k.name}  {k.entry}  {','.join(k.scopes)}  {state}")
        return 0
    if store.revoke(args.key_id):
        print(f"{args.key_id} を取り消した")
        return 0
    print(f"{args.key_id} という有効な鍵は無い")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
