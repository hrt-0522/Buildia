"""次に動かすタスクの選び方（決まった手順なのでプログラムで行う）。"""

from baton.core.schedule import TaskState, backoff_s, blocked, ready


def t(task_id: str, status: str = "pending", *deps: str) -> TaskState:
    return TaskState(task_id=task_id, deps=tuple(deps), status=status, next_node=0)  # type: ignore[arg-type]


def test_ready_respects_dependencies_and_capacity() -> None:
    tasks = [t("T1", "done"), t("T2", "pending", "T1"), t("T3", "pending", "T4"), t("T4"), t("T5")]
    assert ready(tasks, capacity=2) == ["T2", "T4"]
    assert ready(tasks, capacity=0) == []


def test_running_tasks_are_not_ready_again() -> None:
    assert ready([t("T1", "running"), t("T2")], capacity=2) == ["T2"]


def test_tasks_behind_a_stopped_task_are_blocked_transitively() -> None:
    tasks = [t("T1", "waiting_human"), t("T2", "pending", "T1"), t("T3", "pending", "T2"), t("T4")]
    assert blocked(tasks) == ["T2", "T3"]
    assert ready(tasks, capacity=2) == ["T4"]


def test_backoff_grows_and_has_a_ceiling() -> None:
    assert [backoff_s(n) for n in range(4)] == [60, 120, 240, 480]
    assert backoff_s(20) == 1800
