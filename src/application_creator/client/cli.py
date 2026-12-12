"""CLI：application-creator <コマンド>（ADR 0102）。OpenAPI の操作 1 つがコマンド 1 つ。

  application-creator list-products --all
  application-creator create-product --name my-app --title "わたしのアプリ"
  application-creator update-product-settings my-app --daily-limit 3 --dependabot false
  application-creator create-interview my-app --body @要求.json

つなぎ先は APPLICATION_CREATOR_URL（既定 http://127.0.0.1:8765）。鍵は APPLICATION_CREATOR_KEY か、
macOS のキーチェーン（サービス application-creator、アカウント cli）。答えは JSON（標準出力）。
終わりのコード：0 うまくいった、1 使い方の誤り、2 API が断った（4xx）、3 サーバーの失敗・つながらない。
"""

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, TextIO

from application_creator.client.api import ApiError, Client
from application_creator.client.spec import Operation, Param, Schema, operations

# ブラウザのクッキーのための操作は、CLI には出さない（鍵は Bearer で送る）
EXCLUDED = frozenset({"create_session", "delete_session"})
EXIT_USAGE, EXIT_REFUSED, EXIT_SERVER = 1, 2, 3


def command_name(operation_id: str) -> str:
    return operation_id.replace("_", "-")


def commands(ops: dict[str, Operation]) -> dict[str, Operation]:
    """コマンドの名前 → 操作。"""
    return {command_name(op_id): op for op_id, op in ops.items() if op_id not in EXCLUDED}


def _kind(schema: Schema) -> str | None:
    """引数にできる形（string・integer・number・boolean）。null との組み合わせも、その形とみなす。"""
    options = schema.get("anyOf", [schema])
    kinds = {o.get("type") for o in options if o.get("type") != "null"}
    if len(kinds) == 1:
        kind = kinds.pop()
        if kind in ("string", "integer", "number", "boolean"):
            return str(kind)
    return None


def _boolean(text: str) -> bool:
    if text.lower() in ("true", "yes", "on", "1"):
        return True
    if text.lower() in ("false", "no", "off", "0"):
        return False
    raise argparse.ArgumentTypeError("true か false")


PARSERS: dict[str, Callable[[str], Any]] = {"string": str, "integer": int, "number": float, "boolean": _boolean}


def _flag(name: str) -> str:
    return "--" + name.replace("_", "-")


def _help(text: str, schema: Schema) -> str:
    extra = []
    for o in schema.get("anyOf", [schema]):
        if "enum" in o:
            extra.append("、".join(map(str, o["enum"])) + " のどれか")
        if "minimum" in o or "maximum" in o:
            extra.append(f"{o.get('minimum', '')}〜{o.get('maximum', '')}")
    return "。".join(x for x in [text, *extra] if x) or " "


def body_fields(op: Operation) -> dict[str, Schema]:
    """送る中身のうち、--名前 で渡せる項目（文字・数・真偽）。ほかは --body で渡す。"""
    if op.body is None:
        return {}
    props: dict[str, Schema] = op.body.get("properties", {})
    taken = {p.name for p in op.params}
    return {k: v for k, v in props.items() if _kind(v) is not None and k not in taken and k != "body"}


def build_parser(ops: dict[str, Operation]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="application-creator",
        description="Application Creator の API（/api/v1）を呼ぶ。コマンドは API の操作と 1 つずつ対応する。",
    )
    parser.add_argument("--url", help="つなぎ先（既定は APPLICATION_CREATOR_URL か http://127.0.0.1:8765）")
    sub = parser.add_subparsers(dest="command", required=True, metavar="<コマンド>")
    for name, op in commands(ops).items():
        p = sub.add_parser(name, help=op.description or op.summary, description=op.description or op.summary)
        for param in op.path_params:
            p.add_argument(param.name, metavar=param.name.upper(), help=_help(param.description, param.schema))
        for param in op.query_params:
            _add_option(p, param)
        for field, schema in body_fields(op).items():
            kind = _kind(schema)
            assert kind is not None
            required = field in (op.body or {}).get("required", [])
            p.add_argument(
                _flag(field),
                dest=f"body.{field}",
                type=PARSERS[kind],
                help=_help(str(schema.get("description", "")), schema) + ("（要る）" if required else ""),
            )
        if op.body is not None:
            p.add_argument("--body", help="送る中身をまるごと JSON で（@ファイル でファイルから）。--名前 で上書きする")
        if op.paged:
            p.add_argument("--all", action="store_true", help="最後のページまで読み、items を並べて出す")
    return parser


def _add_option(p: argparse.ArgumentParser, param: Param) -> None:
    kind = _kind(param.schema) or "string"
    p.add_argument(
        _flag(param.name), dest=f"query.{param.name}", type=PARSERS[kind], help=_help(param.description, param.schema)
    )


def _body(op: Operation, values: dict[str, Any]) -> Any:
    if op.body is None:
        return None
    raw = values.get("body")
    body: dict[str, Any] = {}
    if raw:
        text = Path(raw[1:]).read_text(encoding="utf-8") if raw.startswith("@") else raw
        loaded = json.loads(text)
        if not isinstance(loaded, dict):
            raise ValueError("--body は JSON のオブジェクト")
        body = loaded
    for key, value in values.items():
        if key.startswith("body.") and value is not None:
            body[key.removeprefix("body.")] = value
    return body


def run(argv: Sequence[str], client: Client | None = None, out: TextIO = sys.stdout, err: TextIO = sys.stderr) -> int:
    ops = client.operations if client is not None else operations()
    parser = build_parser(ops)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0) and EXIT_USAGE
    op = commands(ops)[args.command]
    values = vars(args)
    if client is None:
        client = Client.from_env("cli")
        if args.url:
            client.http.base_url = args.url
    path_args = {p.name: values[p.name] for p in op.path_params}
    query = {k.removeprefix("query."): v for k, v in values.items() if k.startswith("query.") and v is not None}
    try:
        body = _body(op, values)
    except (OSError, ValueError) as exc:
        print(f"送る中身が読めない：{exc}", file=err)
        return EXIT_USAGE
    try:
        if op.streaming:
            for line in client.stream(op.operation_id, path_args):
                print(line, file=out, flush=True)
            return 0
        if op.paged and values.get("all"):
            result: Any = client.call_all(op.operation_id, path_args | query)
        else:
            result = client.call(op.operation_id, path_args | query, body)
    except ApiError as exc:
        print(json.dumps(exc.problem, ensure_ascii=False, indent=2), file=err)
        return EXIT_REFUSED if exc.status < 500 and exc.status != 503 else EXIT_SERVER
    except KeyboardInterrupt:
        return 0
    print(json.dumps(result, ensure_ascii=False, indent=2), file=out)
    return 0


def main() -> None:
    sys.exit(run(sys.argv[1:]))


if __name__ == "__main__":
    main()
