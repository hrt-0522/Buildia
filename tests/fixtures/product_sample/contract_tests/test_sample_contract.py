"""観測の約束のテスト（contract_command）。メモリに書き出して、リソースとスパンと出来事の形を確かめる。"""

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sample_product import jobs, telemetry


def run(env: dict[str, str]) -> InMemorySpanExporter:
    exporter = InMemorySpanExporter()
    tracer_provider = telemetry.provider(env, exporter)
    jobs.count_words(tracer_provider.get_tracer("contract"), "a b c")
    tracer_provider.shutdown()
    return exporter


def test_the_resource_names_the_service() -> None:
    (span,) = run({}).get_finished_spans()
    attributes = span.resource.attributes
    assert attributes["service.name"] == "sample-product"
    assert attributes["service.version"]
    assert attributes["deployment.environment.name"] == "development"


def test_standard_env_vars_win(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("OTEL_SERVICE_NAME", "other")
    monkeypatch.setenv("OTEL_RESOURCE_ATTRIBUTES", "deployment.environment.name=ci")
    (span,) = run({}).get_finished_spans()
    assert span.resource.attributes["service.name"] == "other"
    assert span.resource.attributes["deployment.environment.name"] == "ci"


def test_one_root_span_per_job_with_an_evaluation_event() -> None:
    (span,) = run({}).get_finished_spans()
    assert span.parent is None
    assert span.name == "job count_words"
    (event,) = [e for e in span.events if e.name == "gen_ai.evaluation.result"]
    assert event.attributes is not None
    assert event.attributes["gen_ai.evaluation.name"] == "not_empty"
    assert event.attributes["gen_ai.evaluation.score.label"] == "pass"


def test_nothing_is_exported_without_an_endpoint() -> None:
    tracer_provider = telemetry.provider({})
    processors = tracer_provider._active_span_processor._span_processors
    assert processors == ()
