"""API の約束（OpenAPI）を、サーバーのコード（FastAPI と Pydantic）から api/openapi.json に書き出す。手で直さない。

uv run python tools/build_openapi.py          # 作り直す
uv run python tools/build_openapi.py --check  # コードとずれていたら 1 で終わる（CI 用）

同じときに、画面の TypeScript の型（ui/src/lib/schema.ts）も OpenAPI の components.schemas から作る。
入口の客（CLI と MCP）が読む写し（src/application_creator/client/openapi.json）も書く。
画面は API の答えを、この型で読む（約束とずれたら、画面の型の検査で落ちる）。
"""

import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from application_creator.server.app import create_root_app

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "api" / "openapi.json"
TS_OUT = ROOT / "ui" / "src" / "lib" / "schema.ts"
CLIENT_OUT = ROOT / "src" / "application_creator" / "client" / "openapi.json"  # CLI と MCP の客が読む写し
Schema = dict[str, Any]


def spec() -> Schema:
    with tempfile.TemporaryDirectory() as tmp:
        return create_root_app(Path(tmp)).openapi()


def ts_type(schema: Schema) -> str:  # noqa: PLR0911 - JSON Schema の形ごとに返す
    """JSON Schema の 1 つを TypeScript の型にする（API で使う形だけ）。"""
    if "$ref" in schema:
        return str(schema["$ref"]).rsplit("/", 1)[-1]
    for key in ("anyOf", "oneOf"):
        if key in schema:
            return " | ".join(dict.fromkeys(ts_type(x) for x in schema[key]))
    if "const" in schema:
        return json.dumps(schema["const"], ensure_ascii=False)
    if "enum" in schema:
        return " | ".join(json.dumps(x, ensure_ascii=False) for x in schema["enum"])
    kind = schema.get("type")
    if kind == "string":
        return "string"
    if kind in ("integer", "number"):
        return "number"
    if kind == "boolean":
        return "boolean"
    if kind == "null":
        return "null"
    if kind == "array":
        item = ts_type(schema.get("items", {}))
        return f"({item})[]" if " | " in item else f"{item}[]"
    if kind == "object" or "properties" in schema:
        props: Schema = schema.get("properties", {})
        if not props:
            extra = schema.get("additionalProperties", True)
            value = ts_type(extra) if isinstance(extra, dict) and extra else "unknown"
            return f"Record<string, {value}>"
        required = set(schema.get("required", []))
        fields = [f"{name}{'' if name in required else '?'}: {ts_type(sub)};" for name, sub in props.items()]
        return "{ " + " ".join(fields) + " }"
    return "unknown"


PREFIX = "/api/v1"
PRODUCT = "/products/{product}"
PARAM = re.compile(r"\{[a-z_]+\}")


def ts_route(path: str) -> str:
    """道の型：{run_id} などは ${string} にした、テンプレートの文字列の型。"""
    return "`" + PARAM.sub("${string}", path) + "`" if "{" in path else json.dumps(path)


def routes(api: Schema) -> tuple[list[str], list[str]]:
    """画面が呼んでよい道（/api/v1 の後ろ）。アプリの外の道と、アプリの中の道（/products/{product} の後ろ）。"""
    outside, inside = [], []
    for path in api["paths"]:
        rest = path.removeprefix(PREFIX)
        outside.append(rest)
        if rest == PRODUCT or rest.startswith(PRODUCT + "/"):
            inside.append(rest.removeprefix(PRODUCT))
    return outside, inside


def render_ts(api: Schema) -> str:
    outside, inside = routes(api)
    lines = [
        "// API の型（tools/build_openapi.py が api/openapi.json から作る。手で直さない）",
        "",
        "/** API の道（/api/v1 の後ろ）。画面は、この道だけを呼ぶ（api/openapi.json に無い道は型の検査で落ちる）。 */",
        "export type RootRoute = " + " | ".join(ts_route(p) for p in outside) + ";",
        "",
        "/** アプリの中の API の道（/api/v1/products/{product} の後ろ）。 */",
        "export type ProductRoute = " + " | ".join(ts_route(p) for p in inside) + ";",
        "",
    ]
    for name, schema in sorted(api["components"]["schemas"].items()):
        if desc := schema.get("description"):
            lines.append(f"/** {' '.join(str(desc).split())} */")
        lines.append(f"export type {name} = {ts_type(schema)};")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    api = spec()
    text = json.dumps(api, ensure_ascii=False, indent=2) + "\n"
    outputs = {OUT: text, CLIENT_OUT: text, TS_OUT: render_ts(api)}
    stale = [path for path, text in outputs.items() if not path.exists() or path.read_text(encoding="utf-8") != text]
    if "--check" in argv:
        if stale:
            names = ", ".join(str(p.relative_to(ROOT)) for p in stale)
            print(f"{names} がコードと合っていない。uv run python tools/build_openapi.py で作り直す")
            return 1
        return 0
    for path in stale:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(outputs[path], encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
