"""約束のテスト（contract_command）：API の約束（OpenAPI・Problem Details）と観測の約束。"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app import telemetry
from app.api import create_app

OPENAPI = Path(__file__).resolve().parents[2] / "api" / "openapi.json"


def client(exporter: InMemorySpanExporter | None = None) -> TestClient:
    return TestClient(create_app(telemetry.provider({}, exporter) if exporter else TracerProvider()))


def test_the_contract_matches_the_code() -> None:
    assert json.loads(OPENAPI.read_text(encoding="utf-8")) == create_app(TracerProvider()).openapi()


def test_failures_are_problem_details() -> None:
    response = client().get("/no-such-path")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert {"type", "title", "status", "detail", "code"} <= body.keys()
    assert body["status"] == 404


def test_each_request_has_one_root_span() -> None:
    exporter = InMemorySpanExporter()
    client(exporter).get("/health")
    (span,) = exporter.get_finished_spans()
    assert span.parent is None
    assert span.name == "GET /health"
    attributes = span.resource.attributes
    assert attributes["service.name"] == "app"
    assert attributes["service.version"]
    assert attributes["deployment.environment.name"] == "development"


def test_nothing_is_exported_without_an_endpoint() -> None:
    assert telemetry.provider({})._active_span_processor._span_processors == ()


@pytest.mark.parametrize("path", sorted(json.loads(OPENAPI.read_text(encoding="utf-8"))["paths"]))
def test_every_get_path_answers(path: str) -> None:
    if "{" in path:
        pytest.skip("引数のある道は、道ごとのテストで確かめる")
    assert client().get(path).status_code < 500
