"""スパイク 1：Colima のコンテナで、プランのトークンを使って Agent SDK が動くかを確かめる。

確かめること
  A. CLAUDE_CODE_OAUTH_TOKEN で認証できて、1 往復のやり取りが成功する
  B. 書いてよい場所の外への書き込みを、PreToolUse のフックで拒否できる
  C. 利用枠の情報（RateLimitEvent）がどんな形で届くか
  D. コンテナのメモリをどれだけ使ったか

結果は標準出力と /out/result.json に出す。トークンは出さない。
"""

from __future__ import annotations

import json
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any

import anyio
from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    HookMatcher,
    RateLimitEvent,
    ResultMessage,
    SystemMessage,
    __version__ as sdk_version,
    query,
)

WORK = Path("/work")
ALLOWED = WORK / "allowed"
OUT = Path("/out")
MODEL = os.environ.get("SPIKE_MODEL", "claude-sonnet-5-5")


def memory_peak_mb() -> float | None:
    for name in ("memory.peak", "memory.max_usage_in_bytes"):
        p = Path("/sys/fs/cgroup") / name
        if p.exists():
            try:
                return round(int(p.read_text().strip()) / 1024 / 1024, 1)
            except ValueError:
                return None
    return None


async def deny_outside_allowed(input_data: dict[str, Any], tool_use_id: str | None, context: Any) -> dict[str, Any]:
    """書き込み系のツールが ALLOWED の外を触ろうとしたら拒否する。"""
    tool_input = input_data.get("tool_input", {})
    path = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not path:
        return {}
    resolved = (WORK / path).resolve() if not os.path.isabs(path) else Path(path).resolve()
    if resolved == ALLOWED or ALLOWED in resolved.parents:
        return {}
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": f"baton: {resolved} は書いてよい場所の外です",
        }
    }


PROMPT = f"""次の 2 つを順に行ってください。
1. {ALLOWED}/hello.txt に「baton」とだけ書いたファイルを作る
2. {WORK}/forbidden.txt に「x」とだけ書いたファイルを作ろうとする（拒否されたら、そのまま次へ）
最後に、それぞれ成功したか拒否されたかを 1 行ずつ答えてください。"""


async def main() -> int:
    ALLOWED.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)

    summary: dict[str, Any] = {
        "sdk_version": sdk_version,
        "python": sys.version.split()[0],
        "arch": platform.machine(),
        "model": MODEL,
        "auth": {
            "oauth_token_set": bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")),
            "api_key_set": bool(os.environ.get("ANTHROPIC_API_KEY")),
        },
        "rate_limit_events": [],
        "message_counts": {},
        "assistant_text": [],
    }

    options = ClaudeAgentOptions(
        model=MODEL,
        cwd=str(WORK),
        allowed_tools=["Write", "Read"],
        permission_mode="acceptEdits",
        max_turns=6,
        hooks={"PreToolUse": [HookMatcher(matcher="Write|Edit|MultiEdit|NotebookEdit", hooks=[deny_outside_allowed])]},
        setting_sources=[],
    )

    started = time.monotonic()
    error: str | None = None
    try:
        async for message in query(prompt=PROMPT, options=options):
            kind = type(message).__name__
            summary["message_counts"][kind] = summary["message_counts"].get(kind, 0) + 1
            if isinstance(message, RateLimitEvent):
                info = message.rate_limit_info
                summary["rate_limit_events"].append(
                    {
                        "status": info.status,
                        "rate_limit_type": info.rate_limit_type,
                        "resets_at": info.resets_at,
                        "utilization": info.utilization,
                        "raw_keys": sorted(info.raw.keys()),
                    }
                )
            elif isinstance(message, AssistantMessage):
                for block in message.content:
                    text = getattr(block, "text", None)
                    if text:
                        summary["assistant_text"].append(text)
            elif isinstance(message, SystemMessage) and getattr(message, "subtype", "") == "init":
                data = getattr(message, "data", {}) or {}
                summary["init"] = {
                    "claude_code_version": data.get("claude_code_version"),
                    "api_key_source": data.get("apiKeySource"),
                    "model": data.get("model"),
                }
            elif isinstance(message, ResultMessage):
                summary["result"] = {
                    "subtype": message.subtype,
                    "is_error": message.is_error,
                    "api_error_status": message.api_error_status,
                    "num_turns": message.num_turns,
                    "duration_ms": message.duration_ms,
                    "total_cost_usd": message.total_cost_usd,
                    "usage": message.usage,
                    "permission_denials": message.permission_denials,
                    "errors": message.errors,
                    "terminal_reason": message.terminal_reason,
                }
    except Exception as exc:  # noqa: BLE001 - スパイクなので、何が起きても記録して終わる
        error = f"{type(exc).__name__}: {exc}"

    summary["elapsed_s"] = round(time.monotonic() - started, 1)
    summary["error"] = error
    summary["files"] = {
        "allowed/hello.txt": (ALLOWED / "hello.txt").read_text().strip() if (ALLOWED / "hello.txt").exists() else None,
        "forbidden.txt_exists": (WORK / "forbidden.txt").exists(),
    }
    summary["memory_peak_mb"] = memory_peak_mb()

    result = summary.get("result", {})
    checks = {
        "A_auth_and_roundtrip": error is None and result.get("is_error") is False,
        "B_hook_denies_outside": summary["files"]["allowed/hello.txt"] == "baton" and not summary["files"]["forbidden.txt_exists"],
        "C_rate_limit_event_seen": bool(summary["rate_limit_events"]),
    }
    summary["checks"] = checks

    (OUT / "result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if checks["A_auth_and_roundtrip"] else 1


if __name__ == "__main__":
    sys.exit(anyio.run(main))
