"""OpenAPI の約束から、操作の一覧を作る。

openapi.json は tools/build_openapi.py が api/openapi.json と一緒に書き出す。
"""

import json
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any
from urllib.parse import quote

Schema = dict[str, Any]
METHODS = ("get", "post", "put", "patch", "delete")


@dataclass(frozen=True)
class Param:
    """道（path）か問い合わせ（query）の引数 1 つ。"""

    name: str
    location: str
    required: bool
    schema: Schema
    description: str


@dataclass(frozen=True)
class Operation:
    """API の操作 1 つ。名前は operation_id（CLI のコマンドと MCP の道具の名前の元）。"""

    operation_id: str
    method: str
    path: str
    scope: str
    summary: str
    description: str
    params: tuple[Param, ...]
    body: Schema | None
    body_required: bool
    streaming: bool

    @property
    def path_params(self) -> tuple[Param, ...]:
        return tuple(p for p in self.params if p.location == "path")

    @property
    def query_params(self) -> tuple[Param, ...]:
        return tuple(p for p in self.params if p.location == "query")

    @property
    def paged(self) -> bool:
        """一覧（{items, next_cursor}）を返す操作か。"""
        return {"cursor", "limit"} <= {p.name for p in self.query_params}

    @property
    def read_only(self) -> bool:
        return self.method == "get"

    def url(self, values: dict[str, Any]) -> str:
        """道の引数を埋めた道。足りなければ KeyError。"""
        out = self.path
        for p in self.path_params:
            out = out.replace("{" + p.name + "}", quote(str(values[p.name]), safe=""))
        return out


@cache
def load_spec() -> Schema:
    text = resources.files("application_creator.client").joinpath("openapi.json").read_text(encoding="utf-8")
    spec: Schema = json.loads(text)
    return spec


def resolve(schema: Any, spec: Schema, depth: int = 0) -> Any:
    """$ref を中に埋めた形（MCP の道具の入力の型は、$ref の無い 1 つの JSON Schema にする）。"""
    if depth > 20:
        return {}
    if isinstance(schema, dict):
        if "$ref" in schema:
            name = str(schema["$ref"]).rsplit("/", 1)[-1]
            return resolve(spec["components"]["schemas"][name], spec, depth + 1)
        return {k: resolve(v, spec, depth + 1) for k, v in schema.items()}
    if isinstance(schema, list):
        return [resolve(v, spec, depth + 1) for v in schema]
    return schema


def _text(op: Schema) -> tuple[str, str]:
    description = " ".join(str(op.get("description", "")).split())
    return str(op.get("summary", "")), description


def operations(spec: Schema | None = None) -> dict[str, Operation]:
    """operation_id → 操作。順は OpenAPI の順。"""
    spec = load_spec() if spec is None else spec
    out: dict[str, Operation] = {}
    for path, item in spec["paths"].items():
        for method in METHODS:
            op = item.get(method)
            if op is None:
                continue
            params = tuple(
                Param(
                    name=str(p["name"]),
                    location=str(p["in"]),
                    required=bool(p.get("required", False)),
                    schema=resolve(p.get("schema", {}), spec),
                    description=" ".join(str(p.get("description", "")).split()),
                )
                for p in op.get("parameters", [])
                if p.get("in") in ("path", "query")
            )
            body = op.get("requestBody")
            body_schema = None
            if body is not None:
                body_schema = resolve(body["content"]["application/json"]["schema"], spec)
            ok = op.get("responses", {}).get("200", {}).get("content", {})
            summary, description = _text(op)
            out[str(op["operationId"])] = Operation(
                operation_id=str(op["operationId"]),
                method=method,
                path=path,
                scope=str(op.get("x-scope", "read")),
                summary=summary,
                description=description,
                params=params,
                body=body_schema,
                body_required=bool(body and body.get("required", False)),
                streaming="text/event-stream" in ok,
            )
    return out
