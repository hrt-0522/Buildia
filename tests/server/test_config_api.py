"""設定の直しの案と本番の設定の API（docs/api.md・docs/evaluation.md、#119）。"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from application_creator.adapters import proposals as store
from application_creator.core.config_diff import ConfigDiff
from application_creator.core.proposals import Evidence, Proposal, ScoreMeans, production_version
from application_creator.roles import config_snapshot
from application_creator.server import config_api
from application_creator.server.app import create_root_app
from tests.server.signin import signed_in, with_cookie

PROBLEM = "application/problem+json"
CAREFUL = ConfigDiff(prompt_additions={"実装役": "端の場合を確かめる"})


def means(hidden: float) -> ScoreMeans:
    return ScoreMeans(
        hidden_tests=hidden, merged=1, attempts=1, stopped_for_human=0, gate_leak=0, cost_usd=0, duration_s=1
    )


def proposal(pid: str, diff: ConfigDiff = CAREFUL, fake: bool = False, baseline: ConfigDiff | None = None) -> Proposal:
    snapshot = config_snapshot()
    return Proposal.model_validate(
        {
            "id": pid,
            "experiment_id": "e1",
            "suite": "starter@v1",
            "fake": fake,
            "created_at": 1.0,
            "policy": {},
            "baseline": "baseline",
            "baseline_version": production_version(snapshot, baseline),
            "candidate": "careful",
            "diff": diff.model_dump(),
            "candidate_version": production_version(snapshot, diff),
            "experiment_versions": {},
            "evidence": Evidence(
                problems=[
                    {"problem": "a", "runs": 1, "baseline": means(0.5), "candidate": means(1), "delta": means(0.5)}  # type: ignore[list-item]
                ],
                baseline=means(0.5),
                candidate=means(1),
                delta=means(0.5),
                improved=["hidden_tests"],
            ).model_dump(),
        }
    )


@pytest.fixture
def root(tmp_path: Path) -> Path:
    store.save_new(tmp_path, proposal("e1-careful"))
    store.save_new(tmp_path, proposal("e1-fake", fake=True))
    return tmp_path


@pytest.fixture
def client(root: Path) -> TestClient:
    return signed_in(create_root_app(root), scopes=("read", "operate", "admin"))


def test_proposals_are_listed_with_their_evidence(client: TestClient) -> None:
    page = client.get("/api/v1/proposals").json()
    assert {p["id"] for p in page["items"]} == {"e1-careful", "e1-fake"}
    one = client.get("/api/v1/proposals/e1-careful").json()
    assert one["status"] == "proposed"
    assert one["stale"] is False
    assert one["evidence"]["problems"][0]["delta"]["hidden_tests"] == 0.5
    assert one["diff"]["prompt_additions"] == {"実装役": "端の場合を確かめる"}
    missing = client.get("/api/v1/proposals/nothing")
    assert missing.status_code == 404
    assert missing.headers["content-type"] == PROBLEM


def test_the_production_config_changes_only_when_a_person_adopts(client: TestClient, root: Path) -> None:
    before = client.get("/api/v1/config").json()
    assert before["name"] is None
    assert before["can_roll_back"] is False
    assert client.get("/api/v1/proposals").status_code == 200
    assert not (root / "config" / "active.json").exists()  # 読むだけでは変わらない

    adopted = client.post("/api/v1/proposals/e1-careful/adopt", json={"note": "受け入れテストが上がった"})
    assert adopted.status_code == 200, adopted.text
    assert adopted.json()["status"] == "adopted"
    assert adopted.json()["decided_by"] == "テスト"  # 決めた鍵の名前（人の名前やメールは書かない）
    after = client.get("/api/v1/config").json()
    assert after["name"] == "careful"
    assert after["version"] == adopted.json()["candidate_version"] != before["version"]
    assert after["can_roll_back"] is True

    again = client.post("/api/v1/proposals/e1-careful/adopt", json={})
    assert again.status_code == 409
    assert again.json()["code"] == "conflict"


def test_a_stale_proposal_is_a_conflict(client: TestClient, root: Path) -> None:
    store.save_new(root, proposal("e2-other", diff=ConfigDiff.model_validate({"limits": {"max_attempts": 1}})))
    client.post("/api/v1/proposals/e1-careful/adopt", json={})
    store.save_new(root, proposal("e3-late", diff=ConfigDiff.model_validate({"limits": {"max_rounds": 1}})))
    assert client.get("/api/v1/proposals/e3-late").json()["stale"] is True
    res = client.post("/api/v1/proposals/e3-late/adopt", json={})
    assert res.status_code == 409
    assert "今の本番の設定" in res.json()["detail"]
    assert client.get("/api/v1/proposals/e2-other").json()["status"] == "superseded"


def test_a_fake_proposal_needs_acknowledgement(client: TestClient) -> None:
    res = client.post("/api/v1/proposals/e1-fake/adopt", json={})
    assert res.status_code == 409
    assert client.get("/api/v1/config").json()["name"] is None
    ok = client.post("/api/v1/proposals/e1-fake/adopt", json={"accept_fake_evidence": True})
    assert ok.status_code == 200


def test_rejecting_and_rolling_back(client: TestClient, root: Path) -> None:
    rejected = client.post("/api/v1/proposals/e1-fake/reject", json={"note": "作り物だけ"})
    assert rejected.json()["status"] == "rejected"
    assert not (root / "config" / "active.json").exists()
    assert client.post("/api/v1/config/rollback", json={}).status_code == 409
    client.post("/api/v1/proposals/e1-careful/adopt", json={})
    back = client.post("/api/v1/config/rollback", json={"note": "戻す"})
    assert back.status_code == 200
    assert back.json()["name"] is None
    assert client.get("/api/v1/proposals/e1-careful").json()["status"] == "rolled_back"
    assert [e.action for e in store.audit(root)] == ["reject", "adopt", "rollback"]


def test_unknown_fields_are_refused(client: TestClient) -> None:
    assert client.post("/api/v1/proposals/e1-careful/adopt", json={"force": True}).status_code == 422
    assert client.get("/api/v1/config").json()["name"] is None


def test_changing_production_needs_the_admin_scope(root: Path) -> None:
    """本番の設定を変える操作（採用・見送り・巻き戻し）は admin の範囲の鍵だけ（#149）。読むのは read で足りる。"""
    assert config_api.ADMIN_ONLY == "admin"
    app = create_root_app(root)
    operator = signed_in(app, scopes=("read", "operate"))
    assert operator.get("/api/v1/proposals").status_code == 200
    assert operator.get("/api/v1/config").status_code == 200
    assert operator.post("/api/v1/proposals/e1-careful/adopt", json={}).status_code == 403
    assert operator.post("/api/v1/proposals/e1-careful/reject", json={}).status_code == 403
    assert operator.post("/api/v1/config/rollback", json={}).status_code == 403
    assert TestClient(app).post("/api/v1/proposals/e1-careful/adopt", json={}).status_code == 401
    assert operator.get("/api/v1/config").json()["name"] is None
    spec = app.openapi()["paths"]
    for path in (
        "/api/v1/proposals/{proposal_id}/adopt",
        "/api/v1/proposals/{proposal_id}/reject",
        "/api/v1/config/rollback",
    ):
        assert spec[path]["post"]["x-scope"] == "admin"


def test_the_screen_adopts_with_its_cookie_only_from_its_own_origin(root: Path) -> None:
    screen = with_cookie(create_root_app(root), scopes=("read", "operate", "admin"))
    res = screen.post("/api/v1/proposals/e1-careful/adopt", json={}, headers={"origin": "http://evil.example"})
    assert res.status_code == 403
    res = screen.post("/api/v1/proposals/e1-careful/adopt", json={}, headers={"origin": "http://testserver"})
    assert res.status_code == 200, res.text
