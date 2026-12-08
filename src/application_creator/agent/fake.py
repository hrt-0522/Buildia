"""作り物の役：Claude を呼ばずに、決まった操作を順に行う。ランナーと守りを確かめるのに使う。"""

import json
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from application_creator.core.models import ActionOutcome, FakeAction

LIMIT = 10_000
TIMEOUT_S = 120


@dataclass(frozen=True)
class FakeRun:
    outcomes: list[ActionOutcome]
    rate_limited: bool = False
    resets_in_s: float | None = None
    structured: Any = None


def _write(action: FakeAction, workdir: Path) -> ActionOutcome:
    if not action.path:
        return ActionOutcome(ok=False, error="path がない")
    target = workdir / action.path
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(action.content, encoding="utf-8")
    except OSError as exc:
        return ActionOutcome(ok=False, error=str(exc))
    return ActionOutcome(ok=True)


def _bash(action: FakeAction, workdir: Path) -> ActionOutcome:
    if not action.command:
        return ActionOutcome(ok=False, error="command がない")
    try:
        done = subprocess.run(
            ["bash", "-c", action.command],
            cwd=workdir,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return ActionOutcome(ok=False, error=f"{TIMEOUT_S} 秒で終わらなかった")
    output = done.stdout[-LIMIT:]
    if done.returncode != 0:
        return ActionOutcome(ok=False, output=output, error=f"終了コード {done.returncode}: {done.stderr[-LIMIT:]}")
    return ActionOutcome(ok=True, output=output)


def run_fake(script: list[FakeAction], workdir: Path, attempt: int = 1) -> FakeRun:
    """操作を順に行う。失敗しても止めずに次へ進む。利用枠の上限（rate_limit）だけは、そこで止める。"""
    outcomes: list[ActionOutcome] = []
    structured: Any = None
    for action in script:
        active = (action.until_attempt is None or attempt <= action.until_attempt) and (
            action.from_attempt is None or attempt >= action.from_attempt
        )
        if action.kind in ("write", "bash", "output") and not active:
            outcomes.append(ActionOutcome(ok=True, output="飛ばした"))
            continue
        if action.kind == "rate_limit":
            if active:
                return FakeRun(outcomes, rate_limited=True, resets_in_s=action.resets_in_s)
            outcomes.append(ActionOutcome(ok=True, output="飛ばした"))
        elif action.kind == "sleep":
            if active:
                time.sleep(action.seconds)
            outcomes.append(ActionOutcome(ok=True, output="" if active else "飛ばした"))
        elif action.kind == "output":
            structured = json.loads(action.content)
            outcomes.append(ActionOutcome(ok=True))
        elif action.kind == "write":
            outcomes.append(_write(action, workdir))
        else:
            outcomes.append(_bash(action, workdir))
    return FakeRun(outcomes, structured=structured)
