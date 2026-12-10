"""ランナーが、SQLite のスパンと同じものを観測にも送る（観測の設計の移り方 2、#113）。"""

import json
from pathlib import Path

import pytest

from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.core.telemetry import NULL_TELEMETRY, config_version
from application_creator.runner.__main__ import start_telemetry
from application_creator.runner.loop import Runner
from tests.helpers import InlineExecutor, RecordingTelemetry, make_repo

ROLE = RoleSpec(name="実装役", writable=["src/*"])


def node(name: str, *actions: FakeAction) -> NodeSpec:
    return NodeSpec(name=name, role=ROLE, fake_script=list(actions))


def write(path: str) -> FakeAction:
    return FakeAction(kind="write", path=path, content="x")


def make(tmp_path: Path, plan: Plan, sink: RecordingTelemetry) -> Runner:
    home = tmp_path / "home"
    r = Runner(
        store=StateStore(home / "state.db"),
        repo=make_repo(tmp_path / "repo"),
        home=home,
        executor=InlineExecutor(),
        name="todo",
        telemetry=sink,
        config_version="abc123def456",
        backoff=lambda _: 0.01,
    )
    r.store.load_plan(plan)
    return r


def test_ended_spans_are_sent_with_the_version_stamp(tmp_path: Path) -> None:
    sink = RecordingTelemetry()
    plan = Plan(plan_id="F001", tasks=[TaskSpec(task_id="T1", nodes=[node("a", write("src/a.py"))])])
    r = make(tmp_path, plan, sink)
    r.run()
    sent = {span.name: (span, stamp) for span, stamp, _ in sink.spans}
    assert set(sent) == {"plan F001", "task T1", "run T1-a"}
    stored = {s.span_id for s in r.store.spans()}
    assert {span.span_id for span, _ in sent.values()} == stored  # 同じ ID で両方に書く
    for span, stamp in sent.values():
        assert span.end_ns is not None
        assert stamp.product == "todo"
        assert stamp.feature_id == "F001"
        assert stamp.config_version == "abc123def456"
    _, run_stamp = sent["run T1-a"]
    assert run_stamp.task_id == "T1"
    assert run_stamp.attempt == 1


def test_a_run_verdict_is_a_gate_evaluation(tmp_path: Path) -> None:
    sink = RecordingTelemetry()
    plan = Plan(
        plan_id="F001",
        tasks=[TaskSpec(task_id="T1", nodes=[node("a", write("tests/outside.py"))], max_attempts=1, max_rounds=1)],
    )
    make(tmp_path, plan, sink).run()
    evaluations = [e for span, _, evs in sink.spans if span.name.startswith("run ") for e in evs]
    assert evaluations
    first = evaluations[0]
    assert first.evaluator_kind == "gate"
    assert first.name == "run"
    assert first.label == "fail"
    assert first.explanation == "out_of_scope"
    assert first.stamp.task_id == "T1"


def test_a_rate_limit_wait_is_recorded(tmp_path: Path) -> None:
    sink = RecordingTelemetry()
    limited = node("impl", FakeAction(kind="rate_limit", resets_in_s=0.2, until_attempt=1), write("src/a.py"))
    plan = Plan(plan_id="F001", tasks=[TaskSpec(task_id="T1", nodes=[limited])])
    make(tmp_path, plan, sink).run()
    assert [kind for kind, _, _ in sink.waits] == ["rate_limit"]
    assert sink.waits[0][1] > 0
    assert sink.waits[0][2].product == "todo"


def test_without_a_sink_nothing_breaks(tmp_path: Path) -> None:
    home = tmp_path / "home"
    r = Runner(
        store=StateStore(home / "state.db"),
        repo=make_repo(tmp_path / "repo"),
        home=home,
        executor=InlineExecutor(),
    )
    r.store.load_plan(Plan(plan_id="F001", tasks=[TaskSpec(task_id="T1", nodes=[node("a", write("src/a.py"))])]))
    r.run()
    assert r.store.tasks()[0].status == "done"


def test_start_telemetry_saves_the_config_once_and_sends_nothing_without_an_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    sink, version = start_telemetry(tmp_path)
    assert sink is NULL_TELEMETRY
    saved = tmp_path / "telemetry" / "configs" / f"{version}.json"
    assert config_version(json.loads(saved.read_text(encoding="utf-8")))[0] == version
