"""今の状態（SQLite）。ノードの切れ目ごとに書き、ランナーが止まっても続きから動けるようにする。"""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from application_creator.adapters.state import StateStore, add_links
from application_creator.core.improvement import KnownItem
from application_creator.core.models import RoleSpec, RunRecord, Usage
from application_creator.core.plan import NodeSpec, Plan, TaskSpec

ROLE = RoleSpec(name="実装役", writable=["*"])


def plan() -> Plan:
    nodes = [NodeSpec(name="n1", role=ROLE, fake_script=[]), NodeSpec(name="n2", role=ROLE, fake_script=[])]
    return Plan(
        plan_id="F001", tasks=[TaskSpec(task_id="T1", nodes=nodes), TaskSpec(task_id="T2", deps=["T1"], nodes=nodes)]
    )


def record(run_id: str, verdict: str = "passed", **kw: object) -> RunRecord:
    base: dict[str, object] = {
        "run_id": run_id,
        "task_id": "T1",
        "role": "実装役",
        "verdict": verdict,
        "exit_code": 0,
        "changed_files": [],
        "out_of_scope": [],
        "outcomes": [],
        "duration_s": 1.5,
    }
    return RunRecord.model_validate(base | kw)


def test_uses_wal(tmp_path: Path) -> None:
    StateStore(tmp_path / "state.db")
    mode = sqlite3.connect(tmp_path / "state.db").execute("PRAGMA journal_mode").fetchone()[0]
    assert mode == "wal"


def test_loading_the_same_plan_twice_keeps_progress(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    assert store.load_plan(plan()) is True
    run_id = store.start_run("T1", node_index=0, node_name="n1")
    store.finish_run(run_id, record(run_id))
    store.advance("T1")
    again = StateStore(tmp_path / "state.db")
    assert again.load_plan(plan()) is False
    assert {t.task_id: t.next_node for t in again.tasks()} == {"T1": 1, "T2": 0}


def test_run_ids_count_up_per_node_and_old_runs_are_kept(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    store.load_plan(plan())
    first = store.start_run("T1", 0, "n1")
    store.finish_run(first, record(first, "rate_limited"))
    second = store.start_run("T1", 0, "n1")
    assert (first, second) == ("T1-n1", "T1-n1-2")
    assert [r.run_id for r in store.runs("T1")] == ["T1-n1", "T1-n1-2"]
    assert store.attempt_of(second) == 2


def test_recover_marks_unfinished_runs_interrupted(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    store.load_plan(plan())
    run_id = store.start_run("T1", 0, "n1")
    assert store.tasks()[0].status == "running"
    # ランナーが落ちたあと、新しいランナーが開く
    again = StateStore(tmp_path / "state.db")
    assert again.recover() == ["T1"]
    assert again.tasks()[0].status == "pending"
    assert again.runs("T1")[0].status == "interrupted"
    assert again.runs("T1")[0].run_id == run_id


def test_blocked_until_is_persisted(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    store.set_blocked_until(1234.5, "five_hour")
    assert StateStore(tmp_path / "state.db").blocked_until() == 1234.5
    store.set_blocked_until(None, None)
    assert store.blocked_until() is None


def test_metrics_by_role(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    store.load_plan(plan())
    for verdict in ("out_of_scope", "passed"):
        run_id = store.start_run("T1", 0, "n1")
        usage = Usage(input_tokens=10, output_tokens=5, cache_creation_input_tokens=100, cost_usd=0.01)
        store.finish_run(run_id, record(run_id, verdict, usage=usage.model_dump()))
    m = store.metrics_by_role()["実装役"]
    assert m["runs"] == 2
    assert m["passed"] == 1
    assert m["output_tokens"] == 10
    assert m["cache_creation_input_tokens"] == 200
    assert abs(m["cost_usd"] - 0.02) < 1e-9
    assert m["duration_s"] == 3.0


def test_improvements_are_recorded_and_known_items_follow_their_task(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    task = TaskSpec(task_id="K001", nodes=[NodeSpec(name="pr", kind="pull_request")])
    store.load_plan(Plan(plan_id="K001", tasks=[task]))
    store.add_improvement(3, "E2E が落ちた", "new", "test", "fp1", task_id="K001")
    store.add_improvement(4, "E2E が落ちた", "duplicate", "test", "fp1", related=3)
    assert store.improvement(3) is not None
    assert store.improvement(9) is None
    rows = store.improvements()
    assert [(r.issue, r.verdict, r.task_id, r.related) for r in rows] == [
        (3, "new", "K001", None),
        (4, "duplicate", None, 3),
    ]
    assert store.known_items() == [KnownItem(issue=3, fingerprint="fp1", done=False)]
    store.go_to("K001", 0, "done")
    assert store.known_items() == [KnownItem(issue=3, fingerprint="fp1", done=True)]


def test_two_connections_can_both_bring_an_old_state_up_to_date(tmp_path: Path) -> None:
    """リンク（#136）より前の状態を、2 つの接続が同時に開いても落ちない（サーバーの一覧と画面が同時に読んだとき）。"""
    db = tmp_path / "state.db"
    store = StateStore(db)
    raw = sqlite3.connect(db)
    add_links(raw, columns=set())  # 列を読んだ後に、ほかの接続が先に足した
    raw.close()
    assert store.spans() == []


def test_one_store_can_be_read_from_many_threads_at_once(tmp_path: Path) -> None:
    """サーバーは 1 つの StateStore を、いくつものスレッドで同時に読む（画面は一度に何本も API を呼ぶ）。

    1 つの接続のカーソルが混ざると、行の形が崩れる（IndexError など）。どのスレッドでも正しい答えが返る。
    """
    store = StateStore(tmp_path / "state.db")
    store.load_plan(plan())
    for i in range(30):
        run_id = store.start_run("T1", node_index=0, node_name="n1")
        store.finish_run(run_id, record(run_id, verdict="agent_error" if i % 2 else "passed"))

    def read(i: int) -> tuple[int, int]:
        if i % 20 == 0:  # 書き込みも混ぜる
            store.set_blocked_until(None, None)
        return len(store.tasks()), len(store.runs("T1"))

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(read, range(400)))
    assert set(results) == {(2, 30)}
