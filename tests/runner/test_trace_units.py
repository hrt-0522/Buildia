"""トレースを仕事の単位で切る（#136、観測の設計「トレースの単位」）。

タスクの 1 試行・入口の Issue の仕分け 1 回が、それぞれ 1 つのトレース。機能（計画）のトレースは短い親にし、
スパンのリンクで両方向につなぐ。
"""

from pathlib import Path

from application_creator.adapters.state import StateStore
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.core.trace import Span, SpanLink
from application_creator.runner.loop import Runner
from tests.helpers import InlineExecutor, make_repo
from tests.runner.test_improvement import E2E_LOG, setup

ROLE = RoleSpec(name="実装役", writable=["src/*"])


def _runner(tmp_path: Path) -> Runner:
    home = tmp_path / "home"
    return Runner(
        store=StateStore(home / "state.db"),
        repo=make_repo(tmp_path / "repo"),
        home=home,
        executor=InlineExecutor(),
        backoff=lambda _: 0.01,
    )


def test_a_new_attempt_starts_a_new_trace(tmp_path: Path) -> None:
    write = FakeAction(kind="write", path="src/a.py", content="x")
    task = TaskSpec(
        task_id="T1",
        nodes=[NodeSpec(name="a", role=ROLE, fake_script=[write]), NodeSpec(name="ci", kind="ci", back_to="a")],
        max_attempts=2,
        max_rounds=1,
    )
    r = _runner(tmp_path)
    r.store.load_plan(Plan(plan_id="F001", tasks=[task]))
    first = r._attempt_trace("T1")
    r.store.go_to("T1", 1)
    decision = r._failed(task, 1, "ci", "FAILED tests/test_a.py")
    assert decision.action == "new_attempt"
    second = r._attempt_trace("T1")
    assert second[0] != first[0]
    spans = {s.span_id: s for s in r.store.spans()}
    assert spans[first[1]].end_ns is not None
    assert spans[first[1]].status == "error"
    assert spans[first[1]].attributes["app_creator.attempt"] == 1
    assert spans[second[1]].attributes["app_creator.attempt"] == 2


def test_waiting_for_a_human_ends_the_trace(tmp_path: Path) -> None:
    bad = FakeAction(kind="write", path="tests/outside.py", content="x")  # 範囲の外：人の確認待ちまで落ちる
    plan = Plan(
        plan_id="F001",
        tasks=[TaskSpec(task_id="T1", nodes=[NodeSpec(name="a", role=ROLE, fake_script=[bad])], max_attempts=1)],
    )
    r = _runner(tmp_path)
    r.store.load_plan(plan)
    r.run()
    r.store.go_to("T1", 0)  # 人が見て、もう一度動かす
    r.run()
    spans = r.store.spans()
    roots = [s for s in spans if s.name == "task T1"]
    assert len(roots) == 2
    assert len({s.trace_id for s in roots}) == 2
    assert all(s.end_ns is not None for s in roots)
    plan_span = next(s for s in spans if s.name == "plan F001")
    assert {(link.trace_id, link.span_id) for link in plan_span.links} == {(s.trace_id, s.span_id) for s in roots}
    for root in roots:
        runs = [s for s in spans if s.trace_id == root.trace_id and s.name.startswith("run ")]
        assert runs
        assert all(s.parent_span_id == root.span_id for s in runs)


def test_triage_is_its_own_trace(tmp_path: Path) -> None:
    r, forge = setup(tmp_path)
    n = forge.open_signal("E2E が main で落ちた", E2E_LOG)
    r.take_signals()
    triage = [s for s in r.store.spans() if s.name == f"intake #{n}"]
    assert len(triage) == 1
    assert triage[0].parent_span_id is None
    assert triage[0].end_ns is not None
    assert triage[0].attributes["verdict"] == "new"


def test_links_survive_the_store(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    span = Span(
        trace_id="a" * 32,
        span_id="b" * 16,
        parent_span_id=None,
        name="x",
        start_ns=1,
        links=[SpanLink(trace_id="c" * 32, span_id="d" * 16)],
    )
    store.put_span(span)
    assert store.span("b" * 16) == span
