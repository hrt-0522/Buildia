"""文脈の引き継ぎ（観測の設計の「文脈の引き継ぎ」、#113）。

サーバーの操作 → ランナーの仕事 → 役のコンテナを、W3C Trace Context の traceparent で 1 本のトレースにつなぐ。
"""

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from application_creator.adapters import interviews, products
from application_creator.adapters.state import StateStore
from application_creator.agent.__main__ import run as agent_run
from application_creator.core.interview import InboxItem
from application_creator.core.models import RoleSpec, RunRecord, RunSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.core.products import ProductInfo, ProductRequest
from application_creator.core.telemetry import format_traceparent, parse_traceparent
from application_creator.core.trace import new_span_id, new_trace_id
from application_creator.runner.fleet import Fleet
from application_creator.runner.loop import Runner
from application_creator.server.app import create_root_app
from tests.helpers import InlineExecutor, RecordingTelemetry, make_repo

ROLE = RoleSpec(name="実装役", writable=["src/*"])
TRACE, SPAN = new_trace_id(), new_span_id()
PARENT = format_traceparent(TRACE, SPAN)


class SpyExecutor(InlineExecutor):
    def __init__(self) -> None:
        self.specs: list[RunSpec] = []

    def __call__(self, spec: RunSpec, worktree: Path, run_dir: Path) -> RunRecord:
        self.specs.append(spec)
        return super().__call__(spec, worktree, run_dir)


def test_a_plan_with_a_traceparent_continues_that_trace(tmp_path: Path) -> None:
    home = tmp_path / "home"
    plan = Plan(
        plan_id="F001",
        traceparent=PARENT,
        tasks=[TaskSpec(task_id="T1", nodes=[NodeSpec(name="a", role=ROLE, fake_script=[])])],
    )
    r = Runner(
        store=StateStore(home / "state.db"), repo=make_repo(tmp_path / "repo"), home=home, executor=InlineExecutor()
    )
    r.store.load_plan(plan)
    r.run()
    root = next(s for s in r.store.spans() if s.name == "plan F001")
    assert root.trace_id == TRACE
    assert root.parent_span_id == SPAN


def test_a_broken_traceparent_starts_a_new_trace(tmp_path: Path) -> None:
    store = StateStore(tmp_path / "state.db")
    task = TaskSpec(task_id="T1", nodes=[NodeSpec(name="a", role=ROLE, fake_script=[])])
    store.load_plan(Plan(plan_id="F001", traceparent="nonsense", tasks=[task]))
    assert store.plan_trace("T1")[0] != TRACE
    assert store.plan_parent("F001") is None


def test_the_role_container_gets_the_run_span_as_its_parent(tmp_path: Path) -> None:
    home = tmp_path / "home"
    spy = SpyExecutor()
    plan = Plan(plan_id="F001", tasks=[TaskSpec(task_id="T1", nodes=[NodeSpec(name="a", role=ROLE, fake_script=[])])])
    r = Runner(store=StateStore(home / "state.db"), repo=make_repo(tmp_path / "repo"), home=home, executor=spy)
    r.store.load_plan(plan)
    r.run()
    (spec,) = spy.specs
    assert spec.traceparent is not None
    parsed = parse_traceparent(spec.traceparent)
    assert parsed is not None
    run_span = next(s for s in r.store.spans() if s.name == "run T1-a")
    assert parsed == (run_span.trace_id, run_span.span_id)


def test_the_agent_hands_the_traceparent_to_claude_code(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRACEPARENT", raising=False)
    spec = RunSpec(run_id="r1", task_id="T1", role=ROLE, prompt="", fake_script=[], traceparent=PARENT)
    out = tmp_path / "out"
    out.mkdir()
    agent_run(spec, tmp_path, out)
    assert os.environ["TRACEPARENT"] == PARENT


def test_an_interview_message_starts_the_interview_in_the_servers_trace(tmp_path: Path) -> None:
    home = tmp_path / "home"
    interviews.post(home, InboxItem(interview_id="I001", kind="message", text="作りたい", traceparent=PARENT))
    r = Runner(
        store=StateStore(home / "state.db"), repo=make_repo(tmp_path / "repo"), home=home, executor=InlineExecutor()
    )
    r._take_interviews()
    assert r.store.plan_trace("I001")[0] == TRACE
    assert r.store.plan_parent("I001") == SPAN


def test_the_server_records_the_operation_and_hands_its_context_to_the_runner(tmp_path: Path) -> None:
    sink = RecordingTelemetry()
    client = TestClient(create_root_app(tmp_path, telemetry=sink))
    assert client.post("/api/v1/products", json={"name": "todo", "title": "やること"}).status_code == 202
    ((span, stamp, _),) = sink.spans
    assert span.name == "product create"
    assert stamp.product == "todo"
    ((_, request),) = products.pending(tmp_path)
    assert request.traceparent == format_traceparent(span.trace_id, span.span_id)


def test_the_server_hands_its_context_with_an_interview_message(tmp_path: Path) -> None:
    sink = RecordingTelemetry()
    products.register(
        tmp_path,
        ProductInfo(name="todo", title="t", repo_url="https://github.com/o/todo", created_at=1.0),
    )
    client = TestClient(create_root_app(tmp_path, telemetry=sink))
    response = client.post("/api/v1/products/todo/interviews", json={"text": "作りたい", "title": "t"})
    assert response.status_code == 201
    ((span, stamp, _),) = sink.spans
    assert span.name == "interview message"
    assert stamp.product == "todo"
    (item,) = interviews.pending(products.home_of(tmp_path, "todo"))
    assert item.traceparent == format_traceparent(span.trace_id, span.span_id)


def test_the_fleet_continues_the_trace_of_an_adoption_request(tmp_path: Path) -> None:
    sink = RecordingTelemetry()
    products.post(tmp_path, ProductRequest(name="todo", title="t", adopt="o/todo", traceparent=PARENT))

    def adopt(request: ProductRequest, repo: Path) -> tuple[str, str]:
        make_repo(repo)
        return "https://github.com/o/todo", "main"

    fleet = Fleet(
        tmp_path,
        make_runner=lambda info, slots: None,  # type: ignore[arg-type,return-value]
        create_repo=lambda request, repo: "",
        adopt_repo=adopt,
        now=lambda: 1.0,
        telemetry=sink,
    )
    fleet._take_requests()
    ((span, stamp, _),) = sink.spans
    assert (span.trace_id, span.parent_span_id) == (TRACE, SPAN)
    assert span.name == "product adopt"
    assert stamp.product == "todo"
    queued = json.loads(next((products.home_of(tmp_path, "todo") / "inbox").glob("*.json")).read_text())
    assert queued["traceparent"] == format_traceparent(span.trace_id, span.span_id)
