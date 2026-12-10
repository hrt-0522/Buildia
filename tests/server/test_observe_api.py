"""品質と費用・評価の画面の API（#114）。Collector のファイルを DuckDB で読む。"""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from application_creator.core import telemetry as t
from application_creator.server.app import create_app
from tests.adapters.test_analysis import gate, metric_line, write


def test_quality_and_evaluation(tmp_path: Path) -> None:
    home = tmp_path / "home"
    observe = tmp_path / "telemetry"
    write(
        observe, "metrics.jsonl", [metric_line(t.GATE_VERDICTS, [gate("ci", "pass", 2, 10), gate("ci", "fail", 1, 10)])]
    )
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "slo.json").write_text(json.dumps({"at": 1, "objectives": []}), encoding="utf-8")
    client = TestClient(create_app(home, product="todo", observe=observe))
    q = client.get("/api/quality").json()
    assert q["slo"] == {"at": 1, "objectives": []}
    assert {"gate": "ci", "label": "pass", "count": 2} in q["gates"]
    configs = client.get("/api/evaluation").json()["configs"]
    assert configs[0]["config_version"] == "c1"
    assert configs[0]["pass_rate"] == 2 / 3


def test_without_records_the_pages_are_empty(tmp_path: Path) -> None:
    client = TestClient(create_app(tmp_path / "home"))
    q = client.get("/api/quality").json()
    assert q["slo"] is None
    assert q["gates"] == []
    assert client.get("/api/evaluation").json() == {"configs": []}
