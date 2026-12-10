"""ランナーのループ（M2）：依存の順、同時に 2 つまで、失敗の扱い、利用枠の待ち、再開、トレースとメトリクス。

作り物の役を、コンテナを使わずに動かす（tests/helpers.py の InlineExecutor）。
"""

import subprocess
import time
from pathlib import Path

import pytest

from application_creator.adapters.containers import DiskReading
from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.runner.loop import Runner
from tests.helpers import InlineExecutor, make_repo

ROLE = RoleSpec(name="実装役", writable=["src/*"])


def node(name: str, *actions: FakeAction) -> NodeSpec:
    return NodeSpec(name=name, role=ROLE, fake_script=list(actions))


def write(path: str, content: str = "x") -> FakeAction:
    return FakeAction(kind="write", path=path, content=content)


def sleep(seconds: float, until_attempt: int | None = None) -> FakeAction:
    return FakeAction(kind="sleep", seconds=seconds, until_attempt=until_attempt)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "home"


def runner(home: Path, repo: Path, **kw: object) -> Runner:
    return Runner(store=StateStore(home / "state.db"), repo=repo, home=home, executor=InlineExecutor(), **kw)  # type: ignore[arg-type]


def test_runs_every_node_in_dependency_order(tmp_path: Path, home: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    plan = Plan(
        plan_id="F001",
        tasks=[
            TaskSpec(task_id="T1", nodes=[node("design", write("src/a.py")), node("impl", write("src/b.py"))]),
            TaskSpec(task_id="T2", deps=["T1"], nodes=[node("impl", write("src/c.py"))]),
        ],
    )
    r = runner(home, repo)
    r.store.load_plan(plan)
    r.run()
    assert {t.task_id: t.status for t in r.store.tasks()} == {"T1": "done", "T2": "done"}
    runs = r.store.runs()
    assert [x.run_id for x in runs] == ["T1-design", "T1-impl", "T2-impl"]
    t1_end = next(x.ended_at for x in runs if x.run_id == "T1-impl")
    t2_start = next(x.started_at for x in runs if x.run_id == "T2-impl")
    assert t1_end is not None
    assert t2_start >= t1_end
    # 合格したノードは、タスクのブランチにコミットされる
    log = subprocess.run(
        ["git", "log", "--oneline", "feature/T1"], cwd=repo, capture_output=True, text=True, check=True
    )
    assert len(log.stdout.splitlines()) == 3


def test_at_most_two_run_at_once(tmp_path: Path, home: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    tasks = [TaskSpec(task_id=f"T{i}", nodes=[node("impl", sleep(0.4), write(f"src/{i}.py"))]) for i in range(5)]
    r = runner(home, repo)
    r.store.load_plan(Plan(plan_id="F001", tasks=tasks))
    r.run()
    spans = [(x.started_at, x.ended_at) for x in r.store.runs()]
    overlap = max(sum(1 for s, e in spans if s <= t < (e or 0)) for t, _ in spans)
    assert overlap == 2


def test_a_task_that_cannot_be_fixed_stops_dependents_but_not_others(tmp_path: Path, home: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    plan = Plan(
        plan_id="F001",
        tasks=[
            TaskSpec(task_id="T1", nodes=[node("impl", write("README.md", "範囲の外"))]),
            TaskSpec(task_id="T2", deps=["T1"], nodes=[node("impl", write("src/b.py"))]),
            TaskSpec(task_id="T3", nodes=[node("impl", write("src/c.py"))]),
        ],
    )
    r = runner(home, repo)
    r.store.load_plan(plan)
    r.run()
    # 範囲の外は同じ役をやり直す。同じ失敗が 2 回続いたので、人の確認待ちで止まる
    assert {t.task_id: t.status for t in r.store.tasks()} == {"T1": "waiting_human", "T2": "pending", "T3": "done"}
    assert [x.verdict for x in r.store.runs("T1")] == ["out_of_scope", "out_of_scope"]


def test_rate_limit_pauses_everything_until_reset_then_retries(tmp_path: Path, home: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    limited = node("impl", FakeAction(kind="rate_limit", resets_in_s=1.5, until_attempt=1), write("src/a.py"))
    plan = Plan(
        plan_id="F001",
        tasks=[
            TaskSpec(task_id="T1", nodes=[limited]),
            TaskSpec(task_id="T2", deps=["T1"], nodes=[node("impl", write("src/b.py"))]),
        ],
    )
    r = runner(home, repo)
    r.store.load_plan(plan)
    r.run()
    first, second = r.store.runs("T1")
    assert first.verdict == "rate_limited"
    assert first.resets_at is not None
    assert second.started_at >= first.resets_at
    assert second.verdict == "passed"
    assert {t.status for t in r.store.tasks()} == {"done"}
    assert r.store.blocked_until() is None


def test_rate_limit_without_reset_time_backs_off(tmp_path: Path, home: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    limited = node("impl", FakeAction(kind="rate_limit", resets_in_s=None, until_attempt=2), write("src/a.py"))
    waits: list[int] = []

    def backoff(n: int) -> float:
        waits.append(n)
        return 0.2

    r = runner(home, repo, backoff=backoff)
    r.store.load_plan(Plan(plan_id="F001", tasks=[TaskSpec(task_id="T1", nodes=[limited])]))
    r.run()
    assert waits == [0, 1]
    assert [x.verdict for x in r.store.runs("T1")] == ["rate_limited", "rate_limited", "passed"]


def test_resume_reruns_the_interrupted_node_from_a_clean_tree(tmp_path: Path, home: Path) -> None:
    """ランナーが落ちた状態（実行中のまま残った記録）から、新しいランナーが続きを動かす。"""
    repo = make_repo(tmp_path / "repo")
    plan = Plan(
        plan_id="F001",
        tasks=[TaskSpec(task_id="T1", nodes=[node("a", write("src/a.py")), node("b", write("src/b.py"))])],
    )
    r = runner(home, repo)
    r.store.load_plan(plan)
    r.run()  # まず最後まで動かしてから、b の途中で落ちた形を作る
    store = StateStore(home / "state.db")
    store._db.execute("UPDATE tasks SET status='running', next_node=1")
    store._db.execute("UPDATE runs SET status='running', ended_at=NULL, verdict=NULL WHERE run_id='T1-b'")
    wt = home / "work" / "T1"
    subprocess.run(["git", "reset", "-q", "--hard", "HEAD~1"], cwd=wt, check=True)
    (wt / "src" / "half.py").write_text("途中まで書いた")

    again = runner(home, repo)
    again.run()
    assert [(x.run_id, x.status) for x in again.store.runs("T1")] == [
        ("T1-a", "finished"),
        ("T1-b", "interrupted"),
        ("T1-b-2", "finished"),
    ]
    assert not (wt / "src" / "half.py").exists()
    assert (wt / "src" / "b.py").exists()
    assert again.store.tasks()[0].status == "done"


def test_traces_and_metrics_are_recorded(tmp_path: Path, home: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    plan = Plan(
        plan_id="F001",
        tasks=[TaskSpec(task_id="T1", nodes=[node("a", write("src/a.py")), node("b", write("src/b.py"))])],
    )
    r = runner(home, repo)
    r.store.load_plan(plan)
    r.run()
    spans = r.store.spans()
    by_name = {s.name: s for s in spans}
    assert set(by_name) == {"plan F001", "task T1", "run T1-a", "run T1-b"}
    # トレースは仕事の単位（タスクの 1 試行）で切り、機能のトレースとはリンクで両方向につなぐ（#136）
    plan_span, task_span = by_name["plan F001"], by_name["task T1"]
    assert task_span.trace_id != plan_span.trace_id
    assert task_span.parent_span_id is None
    assert [(link.trace_id, link.span_id) for link in task_span.links] == [(plan_span.trace_id, plan_span.span_id)]
    assert [(link.trace_id, link.span_id) for link in plan_span.links] == [(task_span.trace_id, task_span.span_id)]
    assert by_name["run T1-a"].trace_id == task_span.trace_id
    assert by_name["run T1-a"].parent_span_id == task_span.span_id
    assert by_name["run T1-a"].attributes["verdict"] == "passed"
    assert all(s.end_ns is not None and s.end_ns >= s.start_ns for s in spans)
    assert r.store.metrics_by_role()["実装役"]["runs"] == 2


class CleaningExecutor(InlineExecutor):
    def __init__(self) -> None:
        self.cleaned: list[list[str]] = []

    def cleanup(self, run_ids: list[str]) -> None:
        self.cleaned.append(run_ids)


def test_recovery_cleans_up_what_the_interrupted_runs_left(tmp_path: Path, home: Path) -> None:
    """落ちたランナーが残したコンテナを、作業ツリーを戻す前に片付ける（残ったまま書き続けるのを防ぐ）。"""
    repo = make_repo(tmp_path / "repo")
    plan = Plan(plan_id="F001", tasks=[TaskSpec(task_id="T1", nodes=[node("a", write("src/a.py"))])])
    store = StateStore(home / "state.db")
    store.load_plan(plan)
    store.start_run("T1", 0, "a")  # 実行中のまま落ちた
    executor = CleaningExecutor()
    Runner(store=StateStore(home / "state.db"), repo=repo, home=home, executor=executor).run()
    assert executor.cleaned == [["T1-a"]]
    assert [r.run_id for r in store.runs("T1")] == ["T1-a", "T1-a-2"]


def test_low_memory_holds_new_containers_back(tmp_path: Path, home: Path) -> None:
    """VM の空きメモリが足りないうちは、上限に届いていなくても次のコンテナを起こさない（基本設計書 8.2 節、#15）。"""
    repo = make_repo(tmp_path / "repo")
    readings = iter([500.0, 600.0, 4000.0, 4000.0, 4000.0])
    probes: list[float] = []

    def probe() -> float:
        value = next(readings, 4000.0)
        probes.append(value)
        return value

    waits: list[float] = []

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        time.sleep(seconds)

    r = runner(home, repo, memory_probe=probe, min_free_mb=2048, memory_wait_s=0.05, sleep=sleep)
    r.store.load_plan(Plan(plan_id="F001", tasks=[TaskSpec(task_id="T1", nodes=[node("a", write("src/a.py"))])]))
    r.run()
    assert probes[:3] == [500.0, 600.0, 4000.0]
    assert len(waits) >= 2
    assert r.store.tasks()[0].status == "done"


def test_low_disk_holds_new_containers_back(tmp_path: Path, home: Path) -> None:
    """ディスクの空きが足りないうちは、次のコンテナを起こさずに待つ（基本設計書 11.5 節）。"""
    repo = make_repo(tmp_path / "repo")
    low, ok = DiskReading(host_free_mb=900.0, vm_free_mb=None), DiskReading(host_free_mb=9000.0, vm_free_mb=None)
    readings = iter([low, low, ok])
    probes: list[str | None] = []

    def probe() -> DiskReading:
        value = next(readings, ok)
        probes.append(value.problem())
        return value

    r = runner(home, repo, disk_probe=probe, disk_check_s=0.0, disk_wait_s=0.05)
    r.store.load_plan(Plan(plan_id="F001", tasks=[TaskSpec(task_id="T1", nodes=[node("a", write("src/a.py"))])]))
    r.run()
    assert probes[:3] == [probes[0], probes[1], None]
    assert probes[0] is not None
    assert r.store.tasks()[0].status == "done"


def test_the_disk_is_measured_at_most_once_per_interval(tmp_path: Path, home: Path) -> None:
    repo = make_repo(tmp_path / "repo")
    calls: list[int] = []

    def probe() -> DiskReading:
        calls.append(1)
        return DiskReading(host_free_mb=9000.0, vm_free_mb=None)

    r = runner(home, repo, disk_probe=probe, disk_check_s=3600.0)
    tasks = [TaskSpec(task_id=f"T{i}", nodes=[node("a", write(f"src/{i}.py"))]) for i in range(3)]
    r.store.load_plan(Plan(plan_id="F001", tasks=tasks))
    r.run()
    assert len(calls) == 1
