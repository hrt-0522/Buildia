"""観測の SDK の組み立て（adapters/telemetry.py、#113）。送り先の代わりに、メモリに書く道具で確かめる。"""

import logging

from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from application_creator.adapters import telemetry as adapter
from application_creator.core import telemetry as t
from application_creator.core.trace import Span, SpanLink, new_span_id, new_trace_id

STAMP = t.VersionStamp(product="todo", feature_id="F001", task_id="F001-T001", attempt=1, config_version="abc")


def make() -> tuple[adapter.OtelTelemetry, InMemorySpanExporter, InMemoryMetricReader, InMemoryLogRecordExporter]:
    spans, metrics, logs = InMemorySpanExporter(), InMemoryMetricReader(), InMemoryLogRecordExporter()
    sink = adapter.OtelTelemetry.build(
        service_name="application-creator-runner",
        service_version="deadbeef",
        span_exporter=spans,
        metric_reader=metrics,
        log_exporter=logs,
        batch=False,
    )
    return sink, spans, metrics, logs


def a_span(parent: str | None = None) -> Span:
    return Span(
        trace_id=new_trace_id(),
        span_id=new_span_id(),
        parent_span_id=parent,
        name="run F001-T001-impl",
        start_ns=1_000,
        end_ns=2_000,
        status="error",
        attributes={"verdict": "out_of_scope"},
    )


def test_a_span_keeps_its_ids_times_and_parent() -> None:
    sink, spans, _, _ = make()
    parent = new_span_id()
    span = a_span(parent)
    sink.span(span, STAMP)
    (out,) = spans.get_finished_spans()
    assert format(out.context.trace_id, "032x") == span.trace_id
    assert format(out.context.span_id, "016x") == span.span_id
    assert out.parent is not None
    assert format(out.parent.span_id, "016x") == parent
    assert (out.start_time, out.end_time) == (1_000, 2_000)
    assert out.status.status_code.name == "ERROR"


def test_links_go_out_with_the_span() -> None:
    """仕事の単位のトレースと機能のトレースを、リンクで両方向につなぐ（#136）。"""
    sink, spans, _, _ = make()
    target = (new_trace_id(), new_span_id())
    span = a_span().model_copy(update={"links": [SpanLink(trace_id=target[0], span_id=target[1])]})
    sink.span(span, STAMP)
    (out,) = spans.get_finished_spans()
    assert [(format(x.context.trace_id, "032x"), format(x.context.span_id, "016x")) for x in out.links] == [target]


def test_a_span_carries_the_stamp_and_its_own_attributes() -> None:
    sink, spans, _, _ = make()
    sink.span(a_span(), STAMP)
    (out,) = spans.get_finished_spans()
    assert out.attributes is not None
    assert out.attributes["app_creator.product"] == "todo"
    assert out.attributes["app_creator.task.id"] == "F001-T001"
    assert out.attributes["verdict"] == "out_of_scope"


def test_the_resource_has_service_version_and_the_schema_url() -> None:
    sink, spans, _, _ = make()
    sink.span(a_span(), STAMP)
    (out,) = spans.get_finished_spans()
    assert out.resource.attributes["service.version"] == "deadbeef"
    assert out.resource.attributes["service.name"] == "application-creator-runner"
    assert out.resource.schema_url == t.SCHEMA_URL


def test_an_evaluation_is_an_event_on_the_span_and_a_counted_verdict() -> None:
    sink, spans, metrics, _ = make()
    result = t.EvaluationResult(
        name="ci", label="fail", explanation="tests failed", evaluator_kind="gate", evaluator_version="1", stamp=STAMP
    )
    sink.span(a_span(), STAMP, [result])
    (out,) = spans.get_finished_spans()
    (event,) = out.events
    assert event.name == t.EVALUATION_EVENT
    assert event.attributes is not None
    assert event.attributes["gen_ai.evaluation.score.label"] == "fail"
    assert event.attributes["app_creator.evaluator.kind"] == "gate"
    points = _points(metrics, t.GATE_VERDICTS)
    assert [
        (p.attributes["gen_ai.evaluation.name"], p.attributes["gen_ai.evaluation.score.label"], p.value) for p in points
    ] == [("ci", "fail", 1)]
    assert "app_creator.task.id" not in points[0].attributes  # 値の種類が多いものはメトリクスに付けない


def test_waits_and_attempts_become_metrics() -> None:
    sink, _, metrics, _ = make()
    sink.wait("rate_limit", 12.5, STAMP)
    sink.merged_after(2, STAMP)
    (wait,) = _points(metrics, t.WAIT_DURATION)
    assert wait.attributes["app_creator.wait.kind"] == "rate_limit"
    assert wait.sum == 12.5
    (attempts,) = _points(metrics, t.ATTEMPTS_TO_MERGE)
    assert attempts.sum == 2
    assert attempts.attributes["app_creator.product"] == "todo"


def test_the_metrics_of_m15_carry_only_low_cardinality_attributes() -> None:
    """#143：CI を待った時間・人の確認待ち・リードタイム・コンテナのメモリ・ディスクの空き。"""
    sink, _, metrics, _ = make()
    sink.ci_waited(90.0, "success", STAMP)
    sink.stopped_for_human("test", STAMP)
    sink.issue_lead_time(3600.0, "fix", STAMP)
    sink.container_memory(300.0, "実装役", STAMP)
    sink.disk_free("host", 9000.0, STAMP)
    (ci,) = _points(metrics, t.CI_DURATION)
    assert (ci.sum, ci.attributes[t.CI_RESULT]) == (90.0, "success")
    (human,) = _points(metrics, t.STOPPED_FOR_HUMAN)
    assert (human.value, human.attributes[t.FINGERPRINT_KIND]) == (1, "test")
    (lead,) = _points(metrics, t.ISSUE_LEAD_TIME)
    assert (lead.sum, lead.attributes[t.ISSUE_KIND]) == (3600.0, "fix")
    (memory,) = _points(metrics, t.CONTAINER_MEMORY_MAX)
    assert (memory.max, memory.attributes[t.AGENT_NAME]) == (300.0 * 1024 * 1024, "実装役")
    (disk,) = _points(metrics, t.DISK_FREE)
    assert (disk.value, disk.attributes[t.DISK_LOCATION]) == (9000.0 * 1024 * 1024, "host")
    for p in (ci, human, lead, memory, disk):
        assert p.attributes[t.PRODUCT] == "todo"
        assert t.TASK_ID not in p.attributes  # 値の種類が多いものはメトリクスに付けない
        assert t.FEATURE_ID not in p.attributes


def test_logs_carry_the_current_trace() -> None:
    sink, _, _, logs = make()
    span = a_span()
    logger = logging.getLogger("test.telemetry")
    logger.setLevel(logging.INFO)
    handler = sink.log_handler()
    logger.addHandler(handler)
    try:
        with adapter.inside(span.trace_id, span.span_id):
            logger.info("CI が落ちた")
    finally:
        logger.removeHandler(handler)
    (record,) = logs.get_finished_logs()
    assert record.log_record.body == "CI が落ちた"
    assert format(record.log_record.trace_id or 0, "032x") == span.trace_id


def test_without_an_endpoint_the_sink_does_nothing() -> None:
    assert adapter.from_env({}, service_name="x") is t.NULL_TELEMETRY


def test_with_an_endpoint_the_sink_is_built() -> None:
    sink = adapter.from_env({"OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:4318"}, service_name="x")
    assert isinstance(sink, adapter.OtelTelemetry)
    sink.shutdown()


def _points(reader: InMemoryMetricReader, name: str) -> list:  # type: ignore[type-arg]
    data = reader.get_metrics_data()
    assert data is not None
    return [
        p
        for rm in data.resource_metrics
        for sm in rm.scope_metrics
        for m in sm.metrics
        if m.name == name
        for p in m.data.data_points
    ]
