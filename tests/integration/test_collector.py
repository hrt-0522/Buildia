"""本物の Collector に、作り物の役で 1 タスクを流した記録が届く（M11 #113 の完了の条件）。Docker が要る。"""

import json
import logging
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from application_creator.adapters import analysis, collector
from application_creator.adapters.state import StateStore
from application_creator.adapters.telemetry import OtelTelemetry, from_env
from application_creator.core import telemetry as t
from application_creator.core.models import FakeAction, RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.runner.loop import Runner
from tests.helpers import InlineExecutor, make_repo
from tests.integration.conftest import docker_available


@pytest.fixture
def running(tmp_path: Path):  # type: ignore[no-untyped-def]
    if not docker_available():
        if os.environ.get("APPLICATION_CREATOR_REQUIRE_DOCKER") == "1":
            pytest.fail("Docker が使えない（APPLICATION_CREATOR_REQUIRE_DOCKER=1）")
        pytest.skip("Docker が使えない")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    name = f"{collector.NAME}-test-{port}"
    endpoint = collector.ensure(tmp_path, port=port, name=name)
    collector.wait_ready(endpoint)
    yield endpoint
    collector.stop(name=name)


def read(path: Path) -> list[dict]:  # type: ignore[type-arg]
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_a_fake_task_reaches_the_collector_files(tmp_path: Path, running: str) -> None:
    sink = from_env({"OTEL_EXPORTER_OTLP_ENDPOINT": running}, service_name="application-creator-runner")
    home = tmp_path / "home"
    role = RoleSpec(name="実装役", writable=["src/*"])
    plan = Plan(
        plan_id="F001",
        tasks=[
            TaskSpec(
                task_id="T1",
                nodes=[
                    NodeSpec(name="a", role=role, fake_script=[FakeAction(kind="write", path="src/a.py", content="x")])
                ],
            )
        ],
    )
    runner = Runner(
        store=StateStore(home / "state.db"),
        repo=make_repo(tmp_path / "repo"),
        home=home,
        executor=InlineExecutor(),
        telemetry=sink,
        config_version="abc123def456",
        product="todo",
    )
    assert isinstance(sink, OtelTelemetry)
    handler = sink.log_handler()
    logger = logging.getLogger("application_creator")
    level = logger.level
    logger.setLevel(logging.INFO)  # 入口の basicConfig と同じ。タスクの中のログは INFO で出る
    logger.addHandler(handler)
    try:
        runner.store.load_plan(plan)
        runner.run()
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)
    sink.event(t.FLEET_HEARTBEAT, {})  # SLO の出来事（docs/slo.md）。DuckDB で読み戻す
    sink.shutdown()

    folder = tmp_path / "telemetry"
    deadline = time.time() + 30
    while time.time() < deadline and not all(read(folder / f"{s}.jsonl") for s in ("traces", "metrics", "logs")):
        time.sleep(0.5)
    spans = [
        span
        for line in read(folder / "traces.jsonl")
        for rs in line["resourceSpans"]
        for ss in rs["scopeSpans"]
        for span in ss["spans"]
    ]
    names = {s["name"] for s in spans}
    assert {"plan F001", "task T1", "run T1-a"} <= names
    run = next(s for s in spans if s["name"] == "run T1-a")
    attrs = {a["key"]: next(iter(a["value"].values())) for a in run["attributes"]}
    assert attrs["app_creator.product"] == "todo"
    assert attrs["app_creator.config.version"] == "abc123def456"
    assert any(e["name"] == "gen_ai.evaluation.result" for e in run.get("events", []))
    metrics = {
        m["name"]
        for line in read(folder / "metrics.jsonl")
        for rm in line["resourceMetrics"]
        for sm in rm["scopeMetrics"]
        for m in sm["metrics"]
    }
    assert "app_creator.gate.verdicts" in metrics
    logs = [
        record
        for line in read(folder / "logs.jsonl")
        for rl in line["resourceLogs"]
        for sl in rl["scopeLogs"]
        for record in sl["logRecords"]
    ]
    assert any(record.get("traceId") for record in logs)  # ログからトレースへ飛べる
    deadline = time.time() + 30
    while time.time() < deadline and not analysis.events(folder):
        time.sleep(0.5)
    assert [e.name for e in analysis.events(folder)] == [t.FLEET_HEARTBEAT]


def test_a_product_scaffold_reaches_the_collector(tmp_path: Path, running: str) -> None:
    """M14（#116）：作り物の土台役が置くひな形（tests/fixtures/product_sample）が、土台の Collector の設定
    （.baton/collector.yaml と同じもの）で動く Collector に、OTLP で記録を届ける。"""
    sample = Path(__file__).resolve().parent.parent / "fixtures" / "product_sample"
    env = {k: v for k, v in os.environ.items() if not k.startswith("OTEL_")}
    env |= {"PYTHONPATH": str(sample / "src"), "PYTHONDONTWRITEBYTECODE": "1", "OTEL_EXPORTER_OTLP_ENDPOINT": running}
    subprocess.run([sys.executable, "-m", "sample_product", "a", "b", "c"], env=env, check=True)

    path = tmp_path / "telemetry" / "traces.jsonl"
    deadline = time.time() + 30
    while time.time() < deadline and not read(path):
        time.sleep(0.5)
    (resource_spans,) = [rs for line in read(path) for rs in line["resourceSpans"]]
    resource = {a["key"]: next(iter(a["value"].values())) for a in resource_spans["resource"]["attributes"]}
    assert resource["service.name"] == "sample-product"
    (span,) = [span for ss in resource_spans["scopeSpans"] for span in ss["spans"]]
    assert span["name"] == "job count_words"
    assert [e["name"] for e in span["events"]] == ["gen_ai.evaluation.result"]
