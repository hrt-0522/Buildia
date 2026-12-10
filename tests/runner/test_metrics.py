"""残りのメトリクス（#143）：CI を待った時間・人の確認待ち・入口の Issue からマージまで・メモリ・ディスクの空き。

ランナーが送るところだけを、観測の作り物（RecordingTelemetry）で確かめる。OTel の形は tests/adapters/test_telemetry.py。
"""

from pathlib import Path

from application_creator.adapters.containers import DiskReading
from application_creator.adapters.state import StateStore
from application_creator.core.models import RunRecord, RunSpec
from application_creator.core.plan import Plan, TaskSpec
from application_creator.runner.loop import Runner
from tests.helpers import FakeForge, InlineChecker, InlineExecutor, RecordingTelemetry, make_origin, make_repo
from tests.runner.test_feature_issues import FEATURE_ITEM, fake_feature
from tests.runner.test_improvement import E2E_LOG, make_improvement
from tests.runner.test_improvement import setup as improvement_setup
from tests.runner.test_slo_events import DatedForge
from tests.runner.test_task_flow import BAD, CI, FILES, GOOD, task, w


class PeakChecker(InlineChecker):
    """役の実行に、コンテナのメモリの最大（エージェントが cgroup から読むもの）を付ける。"""

    def __call__(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord:
        return super().__call__(spec, worktree, run_dir).model_copy(update={"memory_peak_mb": 300.0})


def flow(tmp_path: Path, spec: TaskSpec, executor: InlineChecker | None = None) -> tuple[Runner, RecordingTelemetry]:
    origin, repo = make_origin(tmp_path, FILES)
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    store.load_plan(Plan(plan_id="F001", tasks=[spec]))
    sink = RecordingTelemetry()
    runner = Runner(
        store=store,
        repo=repo,
        home=home,
        executor=executor or InlineChecker(),
        forge=FakeForge(origin, CI),
        poll_s=0.05,
        telemetry=sink,
        product="calc",
    )
    runner.run()
    return runner, sink


def test_the_ci_wait_runs_from_the_first_poll_to_the_result(tmp_path: Path) -> None:
    """FakeForge は最初の 1 回「動いている途中」と答えるので、少なくとも poll_s は待つ。"""
    r, sink = flow(tmp_path, task(w("src/calc.py", GOOD)))
    assert r.store.tasks()[0].status == "done"
    [(seconds, result, stamp)] = sink.ci
    assert result == "success"
    assert 0.05 <= seconds < 30
    assert stamp.product == "calc"
    assert r.store.progress("T1").ci_since is None  # 次の CI は、新しく数える


def test_a_stop_for_a_person_is_counted_with_the_fingerprint_kind(tmp_path: Path) -> None:
    r, sink = flow(tmp_path, task(w("src/calc.py", BAD)))
    assert r.store.tasks()[0].status == "waiting_human"
    assert [kind for kind, _ in sink.human] == ["test"]
    assert [result for _, result, _ in sink.ci] == ["failure", "failure"]


def test_the_peak_memory_of_each_container_run_is_sent_with_its_role(tmp_path: Path) -> None:
    _, sink = flow(tmp_path, task(w("src/calc.py", GOOD)), executor=PeakChecker())
    assert {role for role, _ in sink.memory} == {"詳細設計役", "テスト作成役", "実装役"}
    assert {peak for _, peak in sink.memory} == {300.0}


def test_the_lead_time_of_a_fix_runs_from_the_issue_to_the_merge(tmp_path: Path) -> None:
    r, forge = improvement_setup(tmp_path)
    dated = DatedForge(forge.origin, "python -m pytest -q")
    dated.pending_polls = 0
    r.forge = dated
    sink = RecordingTelemetry()
    r.telemetry = sink
    dated.open_signal("E2E が main で落ちた", E2E_LOG)
    r.take_signals()
    r.run()
    [(seconds, kind)] = sink.lead_times
    assert kind == "fix"
    assert 119 <= seconds < 180  # Issue は 120 秒前に作った


def test_the_lead_time_of_a_feature_runs_until_all_its_tasks_are_merged(tmp_path: Path) -> None:
    r, forge = improvement_setup(tmp_path, FEATURE_ITEM)
    r.make_improvement = make_improvement(FEATURE_ITEM)
    r.start_feature = fake_feature
    dated = DatedForge(forge.origin, "python -m pytest -q")
    dated.pending_polls = 0
    r.forge = dated
    sink = RecordingTelemetry()
    r.telemetry = sink
    dated.open_signal("ダークモードがほしい", body="暗い色の画面がほしい")
    r.take_signals(force=True)
    r.run()
    assert r.store.task_state("F001").status == "done"
    [(seconds, kind)] = sink.lead_times
    assert kind == "feature"
    assert 119 <= seconds < 180


def test_a_task_without_an_intake_issue_has_no_lead_time(tmp_path: Path) -> None:
    _, sink = flow(tmp_path, task(w("src/calc.py", GOOD)))
    assert sink.lead_times == []


def test_the_free_disk_is_sent_when_it_is_measured(tmp_path: Path) -> None:
    home = tmp_path / "home"
    sink = RecordingTelemetry()
    r = Runner(
        store=StateStore(home / "state.db"),
        repo=make_repo(tmp_path / "repo"),
        home=home,
        executor=InlineExecutor(),
        disk_probe=lambda: DiskReading(host_free_mb=9000.0, vm_free_mb=5000.0),
        telemetry=sink,
    )
    r.store.load_plan(Plan(plan_id="F001", tasks=[TaskSpec(task_id="T1", nodes=[task(w("a", "x")).nodes[0]])]))
    r.run()
    assert sink.disk[:2] == [("host", 9000.0), ("vm", 5000.0)]


def test_the_vm_disk_is_left_out_when_it_cannot_be_measured() -> None:
    reading = DiskReading(host_free_mb=900.0, vm_free_mb=None)
    assert reading.free_mb() == {"host": 900.0}
    assert reading.problem() is not None
    assert DiskReading(host_free_mb=9000.0, vm_free_mb=None).problem() is None
