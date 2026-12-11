"""OpenTelemetry の初期化。設定は標準の環境変数（OTEL_*）だけで読む。

- リソース：service.name・service.version・deployment.environment.name。OTEL_SERVICE_NAME と
  OTEL_RESOURCE_ATTRIBUTES があれば、そちらを優先する
- 送り先：OTEL_EXPORTER_OTLP_ENDPOINT があるときだけ OTLP/HTTP で送る。無ければ何も送らない
"""

import os
from collections.abc import Mapping

from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import OTELResourceDetector, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter

from sample_product import SERVICE_NAME, __version__


def resource(env: Mapping[str, str]) -> Resource:
    defaults = Resource(
        {
            "service.name": SERVICE_NAME,
            "service.version": env.get("SERVICE_VERSION", __version__),
            "deployment.environment.name": "development",
        }
    )
    return Resource.create().merge(defaults).merge(OTELResourceDetector().detect())


def provider(env: Mapping[str, str] | None = None, exporter: SpanExporter | None = None) -> TracerProvider:
    """exporter を渡せば、それに同期で書く（テスト）。渡さなければ、送り先があるときだけ OTLP で送る。"""
    values = os.environ if env is None else env
    tracer_provider = TracerProvider(resource=resource(values))
    if exporter is not None:
        tracer_provider.add_span_processor(SimpleSpanProcessor(exporter))
    elif values.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    return tracer_provider
