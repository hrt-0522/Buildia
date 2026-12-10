"""品質と費用・評価の画面の API（#114）。Collector のファイルを DuckDB で読む。"""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from application_creator.adapters import products
from application_creator.core import telemetry as t
from application_creator.core.products import ProductInfo
from application_creator.server.app import create_app, create_root_app
from tests.adapters.test_analysis import gate, metric_line, run_scores, trace_line, write


def test_quality_and_evaluation(tmp_path: Path) -> None:
    observe = tmp_path / "telemetry"
    stamp = {t.PRODUCT: "todo", t.CONFIG_VERSION: "c1"}
    write(
        observe,
        "metrics.jsonl",
        [
            metric_line(t.GATE_VERDICTS, [gate("ci", "pass", 2, 10), gate("ci", "fail", 1, 10)]),
            metric_line(t.STOPPED_FOR_HUMAN, [{"at": 5, "value": 1, "attrs": stamp | {t.FINGERPRINT_KIND: "ci"}}]),
            metric_line(
                t.DISK_FREE,
                [{"at": 5, "value": 2048.0 * 1024 * 1024, "attrs": stamp | {t.DISK_LOCATION: "vm"}}],
                kind="gauge",
            ),
        ],
    )
    write(observe, "traces.jsonl", [trace_line([run_scores("c1", 0.5, leak=1)])])
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "slo.json").write_text(json.dumps({"at": 1, "objectives": []}), encoding="utf-8")
    products.register(tmp_path, ProductInfo(name="todo", title="やること", repo_url=None, created_at=1))
    client = TestClient(create_root_app(tmp_path))
    q = client.get("/api/v1/products/todo/quality").json()
    assert q["slo"] == {"at": 1, "objectives": []}
    assert {"gate": "ci", "label": "pass", "count": 2} in q["gates"]
    assert q["human_stops"] == [{"kind": "ci", "count": 1}]
    assert q["disk"] == [{"location": "vm", "free_mb": 2048.0, "at": 5.0}]
    assert q["ci"] == q["lead_times"] == q["memory"] == []
    configs = client.get("/api/v1/products/todo/evaluation").json()["configs"]
    assert configs[0]["config_version"] == "c1"
    assert configs[0]["pass_rate"] == 2 / 3
    # 外からの採点（評価の実験、#117）は型の付いた形で返す
    assert configs[0]["experiment"]["hidden_tests"] == 0.5
    assert configs[0]["experiment"]["gate_leak_rate"] == 1.0
    assert configs[0]["experiment"]["judge"] == {}


def test_without_records_the_pages_are_empty(tmp_path: Path) -> None:
    client = TestClient(create_app(tmp_path / "home"))
    q = client.get("/api/v1/products/local/quality").json()
    assert q["slo"] is None
    assert q["gates"] == []
    evaluation = client.get("/api/v1/products/local/evaluation").json()
    assert evaluation["configs"] == []
    assert evaluation["judge_agreement"]["status"] == "unverified"


def test_a_broken_slo_record_does_not_break_the_page(tmp_path: Path) -> None:
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "slo.json").write_text('{"at": 1, "objectives": [{"key": "x"}]}', encoding="utf-8")
    products.register(tmp_path, ProductInfo(name="todo", title="やること", repo_url=None, created_at=1))
    res = TestClient(create_root_app(tmp_path)).get("/api/v1/products/todo/quality")
    assert res.status_code == 200
    assert res.json()["slo"] is None
