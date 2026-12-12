"""MCP の入口（ADR 0102）：道具は admin 以外の操作。MCP の客から本当に呼ぶ。"""

import asyncio
import json
from pathlib import Path
from typing import Any

from mcp import Client as McpClient

from application_creator.adapters import products
from application_creator.client import operations
from application_creator.client.mcp import build_server, exposed
from tests.client.conftest import connect


def test_every_operation_but_admin_streams_and_sessions_is_a_tool() -> None:
    ops = operations()
    shown = {op_id for op_id, op in ops.items() if exposed(op)}
    admin = {op_id for op_id, op in ops.items() if op.scope == "admin"}
    assert admin >= {"adopt_proposal", "reject_proposal", "rollback_production_config", "create_key", "revoke_key"}
    assert not shown & admin
    assert "stream_events" not in shown
    assert not shown & {"create_session", "delete_session"}
    rest = set(ops) - admin - {"stream_events", "create_session", "delete_session"}
    assert shown == rest


async def _session(root: Path, work: Any) -> Any:
    server = build_server(connect(root, entry="mcp"))
    async with McpClient(server) as client:
        return await work(client)


def run(root: Path, work: Any) -> Any:
    return asyncio.run(_session(root, work))


def test_tools_are_listed_with_hints_and_schemas(root: Path) -> None:
    async def work(client: Any) -> Any:
        return (await client.list_tools()).tools

    tools = {t.name: t for t in run(root, work)}
    assert "adopt_proposal" not in tools
    assert "list_keys" not in tools
    assert tools["list_products"].annotations.read_only_hint is True
    assert tools["pause_product"].annotations.destructive_hint is True
    settings = tools["update_product_settings"]
    assert settings.annotations.read_only_hint is False
    assert settings.input_schema["required"] == ["product", "body"]
    assert "daily_limit" in settings.input_schema["properties"]["body"]["properties"]


def test_an_agent_reads_and_operates_through_the_api(root: Path) -> None:
    async def work(client: Any) -> Any:
        listed = await client.call_tool("list_products", {})
        changed = await client.call_tool("update_product_settings", {"product": "demo", "body": {"daily_limit": 2}})
        missing = await client.call_tool("get_product", {"product": "nobody"})
        admin = await client.call_tool("adopt_proposal", {"proposal_id": "x", "body": {}})
        return listed, changed, missing, admin

    listed, changed, missing, admin = run(root, work)
    assert [p["name"] for p in json.loads(listed.content[0].text)["items"]] == ["demo"]
    assert json.loads(changed.content[0].text)["daily_limit"] == 2
    assert products.find(root, "demo").daily_limit == 2  # type: ignore[union-attr]
    assert missing.is_error
    assert json.loads(missing.content[0].text)["code"] == "not_found"
    assert admin.is_error  # admin の道具は無い
    rows = [json.loads(x) for x in (root / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows[0]["entry"] == "mcp"
