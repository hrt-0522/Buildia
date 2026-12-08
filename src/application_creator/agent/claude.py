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
from claude_agent_sdk import ClaudeAgentOptions, HookContext, HookMatcher, RateLimitEvent, ResultMessage, query
from claude_agent_sdk.types import HookInput, SyncHookJSONOutput

from application_creator.core.models import AgentResult, RunSpec, Usage
from application_creator.core.scope import out_of_scope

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
                "permissionDecisionReason": f"Application Creator: {path} は、この役が書いてよい場所の外です",
            }
        }

    return deny_outside


def _as_record(message: object) -> dict[str, Any]:
    data = dataclasses.asdict(message) if dataclasses.is_dataclass(message) and not isinstance(message, type) else {}
    return {"type": type(message).__name__, **data}


def epoch_seconds(value: object) -> float | None:
    """戻る時刻を UNIX 秒にする（ミリ秒で来ても受ける）。"""
    if not isinstance(value, int | float) or value <= 0:
        return None
    return float(value) / 1000 if value > 10**11 else float(value)


def usage_of(message: ResultMessage) -> Usage:
    raw = message.usage or {}

    def n(key: str) -> int:
        value = raw.get(key)
        return int(value) if isinstance(value, int | float) else 0

    return Usage(
        input_tokens=n("input_tokens"),
        output_tokens=n("output_tokens"),
        cache_creation_input_tokens=n("cache_creation_input_tokens"),
        cache_read_input_tokens=n("cache_read_input_tokens"),
        cost_usd=float(message.total_cost_usd or 0),
    )


def run_claude(spec: RunSpec, workdir: Path, record: Callable[[dict[str, Any]], None]) -> AgentResult:
    options = ClaudeAgentOptions(
        model=spec.role.model,
        cwd=str(workdir),
        tools=spec.role.tools,
        allowed_tools=spec.role.tools,
        max_turns=spec.role.max_turns,
        hooks={"PreToolUse": [HookMatcher(matcher=WRITE_TOOLS, hooks=[scope_hook(spec, workdir)])]},
        setting_sources=[],
        output_format={"type": "json_schema", "schema": spec.role.output_schema} if spec.role.output_schema else None,
    )

    async def go() -> AgentResult:
        final: ResultMessage | None = None
        rejected_until: list[float | None] = []  # 利用枠の上限の返事（rejected）を受けたら、戻る時刻を入れる
        try:
            async for message in query(prompt=spec.prompt, options=options):
                record(_as_record(message))
                if isinstance(message, RateLimitEvent) and message.rate_limit_info.status == "rejected":
                    rejected_until.append(epoch_seconds(message.rate_limit_info.resets_at))
                if isinstance(message, ResultMessage):
                    final = message
        except Exception:
            if not rejected_until:
                raise
        if rejected_until:
            return AgentResult(
                run_id=spec.run_id, status="rate_limited", summary="利用枠の上限", resets_at=rejected_until[-1]
            )
        if final is None:
            return AgentResult(run_id=spec.run_id, status="error", summary="ResultMessage が届かなかった")
        usage = usage_of(final)
        if final.is_error:
            return AgentResult(run_id=spec.run_id, status="error", summary=final.result or "", usage=usage)
        return AgentResult(
            run_id=spec.run_id,
            status="completed",
            summary=final.result or "",
            usage=usage,
            structured=final.structured_output,
        )

    return anyio.run(go)
