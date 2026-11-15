"""作り物の役：Claude を呼ばずに、決まった書き込みとコマンドを順に行う。ランナーと守りを確かめるのに使う。"""

import subprocess
from pathlib import Path

from baton.core.models import ActionOutcome, FakeAction

LIMIT = 10_000
TIMEOUT_S = 120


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


def run_fake(script: list[FakeAction], workdir: Path) -> list[ActionOutcome]:
    """操作を順に行う。失敗しても止めずに次へ進み、結果をすべて返す。"""
    return [_write(a, workdir) if a.kind == "write" else _bash(a, workdir) for a in script]
