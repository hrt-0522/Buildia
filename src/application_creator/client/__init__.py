"""入口が共有する薄い客（ADR 0100）：OpenAPI（同じパッケージの openapi.json）を読み、operation_id で API を呼ぶ。

CLI（cli.py）と MCP（mcp.py）は、これだけを使う。客は判断を持たない。合否・状態・範囲はサーバーが決める。
サーバーのコード（server・runner・adapters）は import しない（pyproject.toml の import-linter）。
"""

from application_creator.client.api import ApiError, Client, key_from_keychain
from application_creator.client.spec import Operation, Param, load_spec, operations

__all__ = ["ApiError", "Client", "Operation", "Param", "key_from_keychain", "load_spec", "operations"]
