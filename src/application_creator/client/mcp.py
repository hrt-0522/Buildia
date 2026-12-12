"""MCP の入口（ADR 0102）：手元の stdio の MCP サーバー。道具は API の操作 1 つに 1 つ。

  claude mcp add application-creator -e APPLICATION_CREATOR_KEY=<鍵> -- \\
      uv run --directory <Application Creator の置き場所> python -m application_creator.client.mcp

出すのは範囲が read と operate の操作だけ。admin（本番の設定・鍵）、知らせの流れ（終わらない）、
ブラウザのための session の操作は出さない。鍵は入口 mcp のもの（画面の「鍵」で作れる）。
"""

import asyncio
import json
from typing import Any

import anyio
import mcp_types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from application_creator.client.api import ApiError, Client
from application_creator.client.spec import Operation

EXCLUDED = frozenset({"create_session", "delete_session"})
MAX_TEXT = 100_000  # 道具の答えの文字の上限。大きい答えはエージェントの文脈を埋める
# 自動の仕事が止まる操作（元に戻せるが、影響が大きい）
DESTRUCTIVE = frozenset({"pause_product"})
INSTRUCTIONS = (
    "Application Creator（要求定義から main へのマージまでを AI エージェントのループで回す）を操作する。"
    "道具は API（/api/v1）の操作と 1 つずつ対応する。まず list_products でアプリを選び、"
    "get_overview・list_waiting・list_failures で様子を見る。本番の設定を変える操作と鍵の操作は、人が画面で行う。"
)


def exposed(op: Operation) -> bool:
    """MCP の道具にするか。admin・知らせの流れ・session は出さない。"""
    return op.scope in ("read", "operate", "public") and not op.streaming and op.operation_id not in EXCLUDED


def input_schema(op: Operation) -> dict[str, Any]:
    """道具の入力の型：道と問い合わせの引数は上の段に、送る中身は body に。"""
    props: dict[str, Any] = {}
    required: list[str] = []
    for p in op.params:
        schema = dict(p.schema)
        if p.description:
            schema["description"] = p.description
        props[p.name] = schema
        if p.required:
            required.append(p.name)
    if op.body is not None:
        props["body"] = op.body
        if op.body_required:
            required.append("body")
    out: dict[str, Any] = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        out["required"] = required
    return out


def tool(op: Operation) -> types.Tool:
    description = op.description or op.summary
    if op.paged:
        description += " 一覧は next_cursor を cursor に渡して続きを読む。"
    return types.Tool(
        name=op.operation_id,
        title=op.summary,
        description=description,
        input_schema=input_schema(op),
        annotations=types.ToolAnnotations(
            title=op.summary,
            read_only_hint=op.read_only,
            destructive_hint=None if op.read_only else op.operation_id in DESTRUCTIVE,
            idempotent_hint=op.read_only or op.method in ("put", "patch", "delete") or None,
            open_world_hint=False,
        ),
    )


def tools(client: Client) -> list[types.Tool]:
    return [tool(op) for op in client.operations.values() if exposed(op)]


def _text(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False)
    if len(text) > MAX_TEXT:
        return text[:MAX_TEXT] + f"\n…（{len(text) - MAX_TEXT} 文字を省いた。limit を小さくして読み直す）"
    return text


def call(client: Client, name: str, arguments: dict[str, Any]) -> types.CallToolResult:
    """道具 1 回 = API の操作 1 回。失敗は isError にし、Problem Details（code・detail）を中身に入れる。"""
    op = client.operations.get(name)
    if op is None or not exposed(op):
        problem = {"code": "not_found", "detail": f"{name} という道具は無い"}
        return types.CallToolResult(content=[types.TextContent(text=_text(problem))], is_error=True)
    args = {k: v for k, v in arguments.items() if k != "body"}
    try:
        result = client.call(name, args, arguments.get("body"))
    except ApiError as exc:
        return types.CallToolResult(content=[types.TextContent(text=_text(exc.problem))], is_error=True)
    return types.CallToolResult(content=[types.TextContent(text=_text(result))])


def build_server(client: Client) -> Server[Any]:
    async def list_tools(_ctx: Any, _params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        return types.ListToolsResult(tools=tools(client))

    async def call_tool(_ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return await anyio.to_thread.run_sync(call, client, params.name, dict(params.arguments or {}))

    return Server(
        "application-creator",
        version="1.0.0",
        title="Application Creator",
        instructions=INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


async def serve(client: Client) -> None:
    server = build_server(client)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main() -> None:
    asyncio.run(serve(Client.from_env("mcp")))


if __name__ == "__main__":
    main()
