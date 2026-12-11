"""次に動かすタスクの選び方（決まった手順なのでプログラムで行う）。"""

from application_creator.core.schedule import TaskState, backoff_s, blocked, ready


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


def x(task_id: str, status: str = "pending", next_node: int = 0, *partners: str) -> TaskState:
    return TaskState(task_id=task_id, deps=(), status=status, next_node=next_node, exclusive=partners)  # type: ignore[arg-type]


def test_exclusive_tasks_do_not_start_together() -> None:
    """同じファイルを触りそうなタスク（計画の exclusive）は並べない。

    先のものが main に入るまで、後のものは始めない（#36）。
    """
    assert ready([x("T2", "pending", 0, "T3"), x("T3", "pending", 0, "T2"), x("T4")], capacity=5) == ["T2", "T4"]
    assert ready([x("T2", "running", 0, "T3"), x("T3", "pending", 0, "T2")], capacity=5) == []
    # 途中（PR や CI を待っている）でも、まだ終わっていなければ待つ
    assert ready([x("T2", "pending", 4, "T3"), x("T3", "pending", 0, "T2")], capacity=5) == ["T2"]
    assert ready([x("T2", "done", 7, "T3"), x("T3", "pending", 0, "T2")], capacity=5) == ["T3"]


def test_a_stopped_partner_does_not_hold_the_other_back() -> None:
    assert ready([x("T2", "waiting_human", 2, "T3"), x("T3", "pending", 0, "T2")], capacity=5) == ["T3"]


def test_a_task_already_under_way_keeps_going() -> None:
    """再開のときなどに両方が始まっていても、止めない（始めるときだけ見る）。"""
    assert ready([x("T2", "pending", 3, "T3"), x("T3", "pending", 2, "T2")], capacity=5) == ["T2", "T3"]


def test_a_dependency_that_is_not_listed_yet_does_not_crash() -> None:
    """2026-12-11 の CI：タスクを書き足している途中（T4 はあるが T3 がまだ無い）に画面がタスクの図を読み、
    KeyError で 500 になった。知らない依存先は「止まっていない・終わっていない」として扱う。"""
    tasks = [t("T4", "pending", "T3"), t("T5")]
    assert blocked(tasks) == []
    assert ready(tasks, capacity=2) == ["T5"]  # 依存先が分かるまで T4 は始めない
