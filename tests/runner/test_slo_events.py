"""ランナーと fleet が SLO の出来事を送る（docs/slo.md、#114）。計算は tests/core/test_slo.py。"""

import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from application_creator.adapters.state import StateStore
from application_creator.core import telemetry as t
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.runner.__main__ import main
from application_creator.runner.fleet import Fleet
from application_creator.runner.loop import Runner
from tests.adapters.test_analysis import Record, log_line
from tests.helpers import InlineExecutor, RecordingTelemetry, make_repo
from tests.runner.test_improvement import E2E_LOG, SignalForge, setup


class DatedForge(SignalForge):
    """入口の Issue に、作った時刻（GitHub の created_at）を付ける。"""

    def signals(self) -> list[dict[str, object]]:
        created = datetime.fromtimestamp(time.time() - 120, UTC).isoformat().replace("+00:00", "Z")
        return [s | {"created_at": created} for s in super().signals()]


def test_intake_and_merge_are_sent(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    dated = DatedForge(forge.origin, "python -m pytest -q")
    dated.pending_polls = 0
    r.forge = dated
    sink = RecordingTelemetry()
    r.telemetry = sink
    n = dated.open_signal("E2E が main で落ちた", E2E_LOG)
    r.take_signals()
    r.run()
    intake = [a for name, a in sink.events if name == t.INTAKE_TRIAGED]
    assert len(intake) == 1
    assert intake[0][t.ISSUE_NUMBER] == n
    assert 119 <= float(intake[0][t.INTAKE_DURATION]) < 180
    merged = [a for name, a in sink.events if name == t.TASK_MERGED]
    assert merged == [{t.MERGE_CI_GREEN: True}]


def test_a_merge_without_green_ci_is_reported(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    sink = RecordingTelemetry()
    r.telemetry = sink
    forge.open_signal("E2E が main で落ちた", E2E_LOG)
    r.take_signals()
    task_id = r.store.tasks()[0].task_id
    original = r._ci

    def ci_then_forget(task: TaskSpec, node_index: int, started: int) -> None:
        original(task, node_index, started)
        progress = r.store.progress(task_id)
        r.store.set_progress(task_id, progress.__class__(**{**progress.__dict__, "ci_green_sha": None}))

    r._ci = ci_then_forget  # type: ignore[method-assign]
    r.run()
    assert [a for name, a in sink.events if name == t.TASK_MERGED] == [{t.MERGE_CI_GREEN: False}]


def test_resuming_interrupted_work_reports_how_long_it_was_down(tmp_path: Path) -> None:
    home = tmp_path / "home"
    store = StateStore(home / "state.db")
    write = FakeAction(kind="write", path="src/a.py", content="x")
    plan = Plan(
        plan_id="F001",
        tasks=[
            TaskSpec(
                task_id="T1",
                nodes=[NodeSpec(name="a", role=RoleSpec(name="x", writable=["src/*"]), fake_script=[write])],
            )
        ],
    )
    store.load_plan(plan)
    store.set_task_status("T1", "running")
    sink = RecordingTelemetry()
    r = Runner(store=store, repo=make_repo(tmp_path / "repo"), home=home, executor=InlineExecutor(), telemetry=sink)
    r.last_seen = time.time() - 30
    r.run()
    recovered = [a for name, a in sink.events if name == t.RUNNER_RECOVERED]
    assert len(recovered) == 1
    assert 29 <= float(recovered[0][t.RECOVERY_DURATION]) < 60


def test_a_clean_start_is_not_a_recovery(tmp_path: Path) -> None:
    home = tmp_path / "home"
    sink = RecordingTelemetry()
    r = Runner(
        store=StateStore(home / "state.db"),
        repo=make_repo(tmp_path / "repo"),
        home=home,
        executor=InlineExecutor(),
        telemetry=sink,
    )
    r.last_seen = time.time() - 30
    r.run()
    assert sink.events == []


def test_the_fleet_beats_starts_and_stops(tmp_path: Path) -> None:
    sink = RecordingTelemetry()
    clock = [1000.0]
    checks: list[float] = []
    fleet = Fleet(
        tmp_path,
        make_runner=lambda info, slots: None,  # type: ignore[arg-type,return-value]
        create_repo=lambda request, repo: "",
        now=lambda: clock[0],
        telemetry=sink,
        commit_time=900.0,
        slo_check=lambda: checks.append(clock[0]),
        idle_s=0.0,
    )
    for at in (1000.0, 1010.0, 1031.0, 1100.0, 1200.0, 1301.0):
        clock[0] = at
        fleet.step()
    fleet.stop.set()
    fleet.run()
    names = [name for name, _ in sink.events]
    assert names[:3] == [t.FLEET_HEARTBEAT] * 3  # 30 秒に 1 回まで
    assert names.count(t.FLEET_HEARTBEAT) == 5
    assert (t.SERVICE_STARTED, {t.SERVICE_COMMIT_TIME: 900.0}) in sink.events
    assert names[-1] == t.FLEET_STOPPED
    assert checks == [1000.0, 1301.0]  # SLO の計算は 5 分に 1 回


def test_the_slo_command_writes_the_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    now = time.time()
    beats: list[Record] = [(now - 86400 + 30 * i, t.FLEET_HEARTBEAT, {}) for i in range(2880 - 120)]
    folder = tmp_path / "telemetry"
    folder.mkdir()
    (folder / "logs.jsonl").write_text(log_line(*beats) + "\n", encoding="utf-8")
    assert main(["slo", "--root", str(tmp_path)]) == 0
    printed = capsys.readouterr().out
    assert '"key": "fleet_up"' in printed
    assert '"state": "firing"' in printed  # 1 時間止まっていた
    assert (tmp_path / "runs" / "alerts.jsonl").exists()


def test_a_jump_in_time_is_reported_as_sleep(tmp_path: Path) -> None:
    sink = RecordingTelemetry()
    clock = [1000.0]
    fleet = Fleet(
        tmp_path,
        make_runner=lambda info, slots: None,  # type: ignore[arg-type,return-value]
        create_repo=lambda request, repo: "",
        now=lambda: clock[0],
        telemetry=sink,
        idle_s=5.0,
    )
    for at in (1000.0, 1005.0, 4000.0):
        clock[0] = at
        fleet.step()
    assert (t.FLEET_SLEPT, {t.SLEPT_FROM: 1005.0}) in sink.events
