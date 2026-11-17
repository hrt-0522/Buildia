"""設計物の形の検査（品質ゲート）。名前で呼ぶ。問題の一覧を返す（無ければ空）。"""

import json
from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from baton.core.feature import TaskList


def _task_list(data: object) -> list[str]:
    try:
        TaskList.model_validate(data)
    except ValidationError as exc:
        return [f"{'.'.join(str(p) for p in e['loc']) or '全体'}：{e['msg']}" for e in exc.errors()]
    return []


CHECKS: dict[str, Callable[[object], list[str]]] = {"task_list": _task_list}


def validate(check: str, worktree: Path, path: str) -> list[str]:
    target = worktree / path
    if not target.exists():
        return [f"{path} が無い"]
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"{path} が JSON として読めない：{exc}"]
    return [f"{path}：{p}" for p in CHECKS[check](data)]
