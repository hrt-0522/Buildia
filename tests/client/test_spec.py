"""客が読む OpenAPI の写しと、操作の一覧（ADR 0100）。"""

import json
from pathlib import Path

from application_creator.client import load_spec, operations

ROOT = Path(__file__).resolve().parents[2]


def test_the_client_reads_the_same_contract_as_the_server() -> None:
    assert load_spec() == json.loads((ROOT / "api" / "openapi.json").read_text(encoding="utf-8"))


def test_operations_know_their_params_body_and_scope() -> None:
    ops = operations()
    runs = ops["list_runs"]
    assert runs.method == "get"
    assert [p.name for p in runs.path_params] == ["product"]
    assert runs.paged
    assert runs.url({"product": "demo"}) == "/api/v1/products/demo/runs"
    settings = ops["update_product_settings"]
    assert settings.method == "patch"
    assert settings.body is not None
    assert "$ref" not in json.dumps(settings.body)
    assert set(settings.body["properties"]) == {"title", "dependabot", "daily_limit"}
    assert ops["adopt_proposal"].scope == "admin"
    assert ops["stream_events"].streaming
    assert ops["get_run"].url({"product": "demo", "run_id": "a/b"}) == "/api/v1/products/demo/runs/a%2Fb"
