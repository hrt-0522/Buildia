"""API の決まり（docs/api.md#rules）：一覧の区切り・失敗の形・知らない項目・約束（OpenAPI）・要件との対応。"""

import re
from pathlib import Path

import build_openapi
import pytest
from fastapi.testclient import TestClient

from application_creator.adapters.state import StateStore
from application_creator.server.app import create_app, create_root_app
from tests.server.signin import signed_in

ROOT = Path(__file__).resolve().parents[2]
PROBLEM = "application/problem+json"
# API で満たす要件（ほかの要件は、ループの中の動き。API からは始める・止める・読むでしか触れない）
API_REQUIREMENTS = {
    "FR-01",
    "FR-02",
    "FR-03",
    "FR-21",
    "FR-23",
    "FR-24",
    "FR-25",
    "FR-26",
    "FR-28",
    "FR-29",
    "FR-30",
    "FR-32",
}


@pytest.fixture
def client(home: Path) -> TestClient:
    return signed_in(create_app(home))


def test_lists_are_paged_with_a_cursor(client: TestClient) -> None:
    whole = client.get("/api/v1/products/local/runs", params={"limit": 200}).json()
    assert whole["next_cursor"] is None
    first = client.get("/api/v1/products/local/runs", params={"limit": 4}).json()
    assert len(first["items"]) == 4
    rest = client.get("/api/v1/products/local/runs", params={"limit": 4, "cursor": first["next_cursor"]}).json()
    assert rest["next_cursor"] is None
    assert [r["run_id"] for r in first["items"] + rest["items"]] == [r["run_id"] for r in whole["items"]]


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}, {"cursor": "abc"}])
def test_bad_paging_is_a_validation_problem(client: TestClient, params: dict[str, str | int]) -> None:
    res = client.get("/api/v1/products/local/runs", params=params)
    assert res.status_code == 422
    assert res.headers["content-type"] == PROBLEM
    body = res.json()
    assert body["code"] == "validation_failed"
    assert body["status"] == 422
    assert body["instance"] == "/api/v1/products/local/runs"


def test_not_found_is_a_problem(client: TestClient) -> None:
    res = client.get("/api/v1/products/local/runs/NOPE")
    assert res.headers["content-type"] == PROBLEM
    assert res.json() | {"detail": ""} == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "detail": "",
        "instance": "/api/v1/products/local/runs/NOPE",
        "code": "not_found",
    }
    assert client.get("/api/v1/nothing").json()["code"] == "not_found"


def test_unknown_fields_are_refused(tmp_path: Path) -> None:
    """送る中身は知らない項目を断る。サーバーが決める項目（traceparent）を、呼ぶ側は送れない。"""
    client = signed_in(create_root_app(tmp_path))
    res = client.post("/api/v1/products", json={"name": "my-app", "title": "t", "traceparent": "00-x"})
    assert res.status_code == 422
    assert res.json()["code"] == "validation_failed"


def test_a_server_failure_hides_the_exception(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(self: StateStore) -> None:
        raise RuntimeError("秘密の中身")

    monkeypatch.setattr(StateStore, "tasks", broken)
    res = signed_in(create_app(home), raise_server_exceptions=False).get("/api/v1/products/local/overview")
    assert res.status_code == 500
    assert res.json()["code"] == "internal"
    assert "秘密の中身" not in res.text


def test_the_contract_file_matches_the_code() -> None:
    """api/openapi.json と画面の型（ui/src/lib/schema.ts）は、コードから作ったものと同じ。"""
    assert build_openapi.main(["--check"]) == 0


def spec() -> dict[str, object]:
    return build_openapi.spec()


def operations() -> list[tuple[str, str, dict[str, object]]]:
    paths = spec()["paths"]
    assert isinstance(paths, dict)
    return [(path, method, op) for path, item in paths.items() for method, op in item.items()]


def test_every_operation_has_a_snake_case_id_and_requirements() -> None:
    ids = [op["operationId"] for _, _, op in operations()]
    assert len(ids) == len(set(ids))
    for _, _, op in operations():
        assert re.fullmatch(r"[a-z][a-z0-9_]*", str(op["operationId"]))
        assert op["x-requirements"]


def test_requirements_match_the_requirements_document() -> None:
    """両向き：操作が書いた番号が要件定義書にある。API で満たす要件が、どれかの操作に書かれている。"""
    text = (ROOT / "docs" / "requirements.md").read_text(encoding="utf-8")
    documented = set(re.findall(r"^\| (FR-\d{2}) \|", text, flags=re.M))
    used = {fr for _, _, op in operations() for fr in op["x-requirements"]}  # type: ignore[attr-defined]
    assert used <= documented
    assert used >= API_REQUIREMENTS
    assert documented >= API_REQUIREMENTS


def test_every_failure_answer_is_a_problem() -> None:
    for _, _, op in operations():
        for code, response in op["responses"].items():  # type: ignore[attr-defined]
            if code.startswith(("4", "5")):
                assert response["content"] == {PROBLEM: {"schema": {"$ref": "#/components/schemas/Problem"}}}
