"""次に動かすタスクの選び方。決まった手順なのでプログラムで行う（並べ方の判断はオーケストレーターが計画で出す）。"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

TaskStatus = Literal[
    "pending", "running", "done", "waiting_human", "waiting_input"
]  # waiting_input：人の返事を待つ対話

# 依存先がこの状態なら、そのタスクは進めない（人が見るまで止まっている）
STOPPED = ("waiting_human",)


@dataclass(frozen=True)
class TaskState:
    task_id: str
    deps: tuple[str, ...]
    status: TaskStatus
    next_node: int
    stack_on: str | None = None
    pushed: bool = False


def blocked(tasks: Sequence[TaskState]) -> list[str]:
    """人の確認待ちのタスクに（間接にでも）依存していて、今は進めないタスク。"""
    by_id = {t.task_id: t for t in tasks}
    memo: dict[str, bool] = {}

    def stuck(task_id: str) -> bool:
        if task_id not in memo:
            memo[task_id] = False
            memo[task_id] = any(by_id[d].status in STOPPED or stuck(d) for d in by_id[task_id].deps)
        return memo[task_id]

    return [t.task_id for t in tasks if t.status == "pending" and stuck(t.task_id)]


def ready(tasks: Sequence[TaskState], capacity: int) -> list[str]:
    """今すぐ動かせるタスク（計画の順に、capacity 個まで）。依存先がすべて終わった pending のもの。

    積む先（stack_on）だけは、終わっていなくても、ブランチを push していればよい（スタックド PR）。
    """
    if capacity <= 0:
        return []
    by_id = {t.task_id: t for t in tasks}

    def satisfied(task: TaskState, dep: str) -> bool:
        d = by_id[dep]
        if d.status == "done":
            return True
        return dep == task.stack_on and d.pushed and d.status not in STOPPED

    out = [t.task_id for t in tasks if t.status == "pending" and all(satisfied(t, d) for d in t.deps)]
    return out[:capacity]


def backoff_s(attempts: int) -> float:
    """利用枠の戻る時刻が分からないときの待ち時間。1 分から倍々にのばし、30 分で止める。"""
    return float(min(60 * 2**attempts, 1800))
