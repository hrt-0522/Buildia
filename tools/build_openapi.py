"""API の約束（OpenAPI）を、サーバーのコード（FastAPI と Pydantic）から api/openapi.json に書き出す。手で直さない。

uv run python tools/build_openapi.py          # 作り直す
uv run python tools/build_openapi.py --check  # コードとずれていたら 1 で終わる（CI 用）

同じときに、画面の TypeScript の型（ui/src/lib/schema.ts）も OpenAPI の components.schemas から作る。
画面は API の答えを、この型で読む（約束とずれたら、画面の型の検査で落ちる）。
"""

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from application_creator.server.app import create_root_app

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "api" / "openapi.json"
TS_OUT = ROOT / "ui" / "src" / "lib" / "schema.ts"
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


def render_ts(api: Schema) -> str:
    lines = [
        "// API の型（tools/build_openapi.py が api/openapi.json から作る。手で直さない）",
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
    outputs = {OUT: json.dumps(api, ensure_ascii=False, indent=2) + "\n", TS_OUT: render_ts(api)}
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
