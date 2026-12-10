"""観測の SDK の組み立て（docs/observability.md、#113）。OTLP で Collector に送る。

ランナーとサーバーは core.telemetry.TelemetrySink だけを知り、ここで組み立てたものを入口で受け取る。
送り先（OTEL_EXPORTER_OTLP_ENDPOINT）が無ければ何も送らない（NULL_TELEMETRY）。

スパンは SQLite に書くものと同じ ID・同じ親・同じ時刻で送る（移るあいだ両方に書くため）。
OpenTelemetry の API は新しいスパンに自分で ID を振るので、SDK の IdGenerator を差し替えて、決めた ID を使わせる。
"""

import contextlib
import contextvars
import logging
import subprocess
import time
from collections.abc import Iterator, Mapping, Sequence
from importlib import metadata
from pathlib import Path

from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.logs import LogRecord, SeverityNumber
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor, LogRecordExporter, SimpleLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import MetricReader, PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter
from opentelemetry.sdk.trace.id_generator import IdGenerator, RandomIdGenerator
from opentelemetry.trace import NonRecordingSpan, SpanContext, Status, StatusCode, TraceFlags

from application_creator.core import telemetry as t
from application_creator.core.trace import Span

SCOPE = "application_creator"
MB = 1024 * 1024  # メモリとディスクは OpenTelemetry の決まりどおりバイト（By）で送る
_FORCED: contextvars.ContextVar[tuple[int, int] | None] = contextvars.ContextVar("forced_ids", default=None)


class _ForcedIds(IdGenerator):
    """決めた ID があればそれを、無ければふつうに振る。"""

    def __init__(self) -> None:
        self._random = RandomIdGenerator()

    def generate_span_id(self) -> int:
        forced = _FORCED.get()
        return forced[1] if forced else self._random.generate_span_id()

    def generate_trace_id(self) -> int:
        forced = _FORCED.get()
        return forced[0] if forced else self._random.generate_trace_id()


def _context_of(trace_id: str, span_id: str) -> SpanContext:
    return SpanContext(int(trace_id, 16), int(span_id, 16), is_remote=False, trace_flags=TraceFlags(TraceFlags.SAMPLED))


def _context(trace_id: str, span_id: str) -> otel_context.Context:
    return trace.set_span_in_context(NonRecordingSpan(_context_of(trace_id, span_id)))


@contextlib.contextmanager
def inside(trace_id: str, span_id: str) -> Iterator[None]:
    """そのスパンの中にいることにする（ログにトレースの ID が付く）。OTel の API だけを使う。"""
    token = otel_context.attach(_context(trace_id, span_id))
    try:
        yield
    finally:
        otel_context.detach(token)


def _metric_attributes(stamp: t.VersionStamp) -> t.Attributes:
    """メトリクスには、値の種類が少ない印だけを付ける（タスクの ID などはトレースで見る）。"""
    keep = {t.PRODUCT, t.CONFIG_VERSION}
    return {k: v for k, v in stamp.attributes().items() if k in keep}


_LEVELS = {
    logging.DEBUG: SeverityNumber.DEBUG,
    logging.INFO: SeverityNumber.INFO,
    logging.WARNING: SeverityNumber.WARN,
    logging.ERROR: SeverityNumber.ERROR,
    logging.CRITICAL: SeverityNumber.FATAL,
}


class _LogHandler(logging.Handler):
    """Python のログを OTLP のログにする。今いるスパン（inside）の ID が付く。"""

    def __init__(self, provider: LoggerProvider) -> None:
        super().__init__()
        self._logger = provider.get_logger(SCOPE, schema_url=t.SCHEMA_URL)

    def emit(self, record: logging.LogRecord) -> None:
        self._logger.emit(
            LogRecord(
                timestamp=int(record.created * 1e9),
                context=otel_context.get_current(),
                severity_number=_LEVELS.get(record.levelno, SeverityNumber.INFO),
                severity_text=record.levelname,
                body=record.getMessage(),
                attributes={"code.function.name": record.funcName, "logger.name": record.name},
            )
        )


class OtelTelemetry:
    """TelemetrySink を OpenTelemetry の SDK で。"""

    def __init__(self, tracers: TracerProvider, meters: MeterProvider, logs: LoggerProvider) -> None:
        self._tracers, self._meters, self._logs = tracers, meters, logs
        self._tracer = tracers.get_tracer(SCOPE, schema_url=t.SCHEMA_URL)
        self._events = logs.get_logger(SCOPE, schema_url=t.SCHEMA_URL)
        meter = meters.get_meter(SCOPE, schema_url=t.SCHEMA_URL)
        self._verdicts = meter.create_counter(t.GATE_VERDICTS, unit="{verdict}", description="関門の判定の数")
        self._waits = meter.create_histogram(t.WAIT_DURATION, unit="s", description="待った時間")
        self._attempts = meter.create_histogram(
            t.ATTEMPTS_TO_MERGE, unit="{attempt}", description="マージまでに使った試行の数"
        )
        self._ci = meter.create_histogram(t.CI_DURATION, unit="s", description="CI を待った時間")
        self._human = meter.create_counter(
            t.STOPPED_FOR_HUMAN, unit="{task}", description="人の確認待ちで止まったタスクの数"
        )
        self._lead = meter.create_histogram(
            t.ISSUE_LEAD_TIME, unit="s", description="入口の Issue からマージまでの時間"
        )
        self._memory = meter.create_histogram(
            t.CONTAINER_MEMORY_MAX, unit="By", description="役のコンテナ 1 回のメモリの最大"
        )
        self._disk = meter.create_gauge(t.DISK_FREE, unit="By", description="ディスクの空き")

    @classmethod
    def build(
        cls,
        *,
        service_name: str,
        service_version: str,
        span_exporter: SpanExporter,
        metric_reader: MetricReader,
        log_exporter: LogRecordExporter,
        batch: bool = True,
    ) -> "OtelTelemetry":
        resource = Resource.create(
            {t.SERVICE_NAME: service_name, t.SERVICE_VERSION: service_version}, schema_url=t.SCHEMA_URL
        )
        tracers = TracerProvider(resource=resource, id_generator=_ForcedIds(), shutdown_on_exit=False)
        tracers.add_span_processor(BatchSpanProcessor(span_exporter) if batch else SimpleSpanProcessor(span_exporter))
        meters = MeterProvider(resource=resource, metric_readers=[metric_reader], shutdown_on_exit=False)
        logs = LoggerProvider(resource=resource, shutdown_on_exit=False)
        logs.add_log_record_processor(
            BatchLogRecordProcessor(log_exporter) if batch else SimpleLogRecordProcessor(log_exporter)
        )
        return cls(tracers, meters, logs)

    def span(self, span: Span, stamp: t.VersionStamp, evaluations: Sequence[t.EvaluationResult] = ()) -> None:
        parent = _context(span.trace_id, span.parent_span_id) if span.parent_span_id else otel_context.Context()
        token = _FORCED.set((int(span.trace_id, 16), int(span.span_id, 16)))
        try:
            out = self._tracer.start_span(
                span.name,
                context=parent,
                start_time=span.start_ns,
                attributes={**span.attributes, **stamp.attributes()},
                links=[trace.Link(_context_of(link.trace_id, link.span_id)) for link in span.links],
            )
        finally:
            _FORCED.reset(token)
        end = span.end_ns or span.start_ns
        for result in evaluations:
            out.add_event(t.EVALUATION_EVENT, attributes=result.attributes(), timestamp=end)
            self._verdicts.add(
                1,
                {
                    t.EVALUATION_NAME: result.name,
                    t.EVALUATION_LABEL: result.label or "",
                    t.EVALUATOR_KIND: result.evaluator_kind,
                    **_metric_attributes(result.stamp),
                },
            )
        if span.status != "unset":
            out.set_status(Status(StatusCode.OK if span.status == "ok" else StatusCode.ERROR))
        out.end(end_time=end)

    def wait(self, kind: str, seconds: float, stamp: t.VersionStamp) -> None:
        self._waits.record(seconds, {t.WAIT_KIND: kind, **_metric_attributes(stamp)})

    def merged_after(self, attempts: int, stamp: t.VersionStamp) -> None:
        self._attempts.record(attempts, _metric_attributes(stamp))

    def ci_waited(self, seconds: float, result: str, stamp: t.VersionStamp) -> None:
        self._ci.record(seconds, {t.CI_RESULT: result, **_metric_attributes(stamp)})

    def stopped_for_human(self, kind: str, stamp: t.VersionStamp) -> None:
        self._human.add(1, {t.FINGERPRINT_KIND: kind, **_metric_attributes(stamp)})

    def issue_lead_time(self, seconds: float, kind: str, stamp: t.VersionStamp) -> None:
        self._lead.record(seconds, {t.ISSUE_KIND: kind, **_metric_attributes(stamp)})

    def container_memory(self, peak_mb: float, role: str, stamp: t.VersionStamp) -> None:
        self._memory.record(peak_mb * MB, {t.AGENT_NAME: role, **_metric_attributes(stamp)})

    def disk_free(self, location: str, free_mb: float, stamp: t.VersionStamp) -> None:
        self._disk.set(free_mb * MB, {t.DISK_LOCATION: location, **_metric_attributes(stamp)})

    def event(self, name: str, attributes: t.Attributes, stamp: t.VersionStamp | None = None) -> None:
        self._events.emit(
            LogRecord(
                timestamp=time.time_ns(),
                context=otel_context.get_current(),
                severity_number=SeverityNumber.INFO,
                severity_text="INFO",
                body=name,
                event_name=name,
                attributes={**attributes, **(stamp.attributes() if stamp else {})},
            )
        )

    def log_handler(self) -> logging.Handler:
        return _LogHandler(self._logs)

    def shutdown(self) -> None:
        """残りを送ってから閉じる。プロセスを終える前に呼ぶ。"""
        self._tracers.shutdown()
        self._meters.shutdown()
        self._logs.shutdown()


def service_version() -> str:
    """Application Creator 自身のコミット（頭 12 桁）。git でなければ配布の版。"""
    here = Path(__file__).resolve().parent
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"], cwd=here, capture_output=True, text=True, check=True, timeout=5
        )
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return metadata.version("application-creator")


def service_commit_time() -> float | None:
    """動いている Application Creator のコミットの時刻（SLO「新しいコードで動く」）。git でなければ None。"""
    here = Path(__file__).resolve().parent
    try:
        out = subprocess.run(
            ["git", "log", "-1", "--format=%ct", "HEAD"],
            cwd=here,
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        return float(out.stdout.strip())
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def from_env(env: Mapping[str, str], *, service_name: str) -> t.TelemetrySink:
    """環境変数から組み立てる。OTEL_EXPORTER_OTLP_ENDPOINT が無ければ何も送らない。"""
    base = env.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").rstrip("/")
    if not base:
        return t.NULL_TELEMETRY
    return OtelTelemetry.build(
        service_name=service_name,
        service_version=env.get("APPLICATION_CREATOR_VERSION") or service_version(),
        span_exporter=OTLPSpanExporter(endpoint=f"{base}/v1/traces"),
        metric_reader=PeriodicExportingMetricReader(OTLPMetricExporter(endpoint=f"{base}/v1/metrics")),
        log_exporter=OTLPLogExporter(endpoint=f"{base}/v1/logs"),
    )


def save_config(root: Path, version: str, text: str) -> Path:
    """設定のバージョンの元の JSON を、版ごとに一度だけ残す（約束 1）。"""
    path = root / "telemetry" / "configs" / f"{version}.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return path
