"""本物の役：Agent SDK で Claude を動かす。

書いてよい場所の守りは 3 重（基本設計書 6 節）。ここは 2 つ目の「道具の側」：
使える道具を role.tools に絞り、Write・Edit などはフックでも範囲を確かめる。
1 つ目（読み取り専用のマウント）と 3 つ目（差分の検査）はランナーが行う。
"""

import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
from claude_agent_sdk import ClaudeAgentOptions, HookContext, HookMatcher, ResultMessage, query
from claude_agent_sdk.types import HookInput, SyncHookJSONOutput

from baton.core.models import AgentResult, RunSpec
from baton.core.scope import out_of_scope

WRITE_TOOLS = "Write|Edit|MultiEdit|NotebookEdit"


def _relative(path: str, workdir: Path) -> str | None:
    """作業ツリーからの相対パス。作業ツリーの外なら None。"""
    resolved = (workdir / path).resolve()
    try:
        return resolved.relative_to(workdir.resolve()).as_posix()
    except ValueError:
        return None


def scope_hook(spec: RunSpec, workdir: Path) -> Callable[..., Any]:
    async def deny_outside(input_data: HookInput, tool_use_id: str | None, context: HookContext) -> SyncHookJSONOutput:
        raw: dict[str, Any] = dict(input_data)
        tool_input = raw.get("tool_input")
        if not isinstance(tool_input, dict):
            return {}
        path = tool_input.get("file_path") or tool_input.get("notebook_path")
        if not isinstance(path, str):
            return {}
        rel = _relative(path, workdir)
        if rel is not None and not out_of_scope([rel], spec.role.writable, spec.role.protected):
            return {}
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": f"baton: {path} は、この役が書いてよい場所の外です",
            }
        }

    return deny_outside


def _as_record(message: object) -> dict[str, Any]:
    data = dataclasses.asdict(message) if dataclasses.is_dataclass(message) and not isinstance(message, type) else {}
    return {"type": type(message).__name__, **data}


def run_claude(spec: RunSpec, workdir: Path, record: Callable[[dict[str, Any]], None]) -> AgentResult:
    options = ClaudeAgentOptions(
        model=spec.role.model,
        cwd=str(workdir),
        tools=spec.role.tools,
        allowed_tools=spec.role.tools,
        max_turns=spec.role.max_turns,
        hooks={"PreToolUse": [HookMatcher(matcher=WRITE_TOOLS, hooks=[scope_hook(spec, workdir)])]},
        setting_sources=[],
    )

    async def go() -> AgentResult:
        final: ResultMessage | None = None
        async for message in query(prompt=spec.prompt, options=options):
            record(_as_record(message))
            if isinstance(message, ResultMessage):
                final = message
        if final is None:
            return AgentResult(run_id=spec.run_id, status="error", summary="ResultMessage が届かなかった")
        if final.is_error:
            return AgentResult(run_id=spec.run_id, status="error", summary=final.result or "")
        return AgentResult(run_id=spec.run_id, status="completed", summary=final.result or "")

    return anyio.run(go)
