"""Application Creator サーバーの API。状態（SQLite）と記録（runs/）を読むだけで、グラフは動かさない。"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from application_creator.server import launchd
from application_creator.server.app import create_app
from tests.server.signin import signed_in


@pytest.fixture
def client(home: Path) -> TestClient:
    return signed_in(create_app(home))


def test_health(client: TestClient, home: Path) -> None:
    assert client.get("/api/v1/health").json() == {"ok": True, "instance": launchd.instance_of(home)}


def test_one_home_is_shown_as_one_product(client: TestClient) -> None:
    """1 つだけ見る形（serve --home）でも、API は同じ形。アプリ local が 1 つ並ぶ。"""
    assert [p["name"] for p in client.get("/api/v1/products").json()["items"]] == ["local"]
    assert client.get("/api/v1/products/other/overview").status_code == 404


def test_overview_shows_tasks_and_waiting(client: TestClient) -> None:
    body = client.get("/api/v1/products/local/overview").json()
    assert {t["task_id"]: t["status"] for t in body["tasks"]} == {
        "T1": "done",
        "T2": "done",
        "T3": "waiting_human",
        "T4": "pending",
    }
    t1 = next(t for t in body["tasks"] if t["task_id"] == "T1")
    assert t1["nodes"] == ["design", "impl"]
    assert next(t for t in body["tasks"] if t["task_id"] == "T4")["blocked"] is True
    assert body["running"] == []
    assert body["blocked_until"] is None
    assert body["max_parallel"] == 2


def test_runs_list_has_verdicts_and_numbers(client: TestClient) -> None:
    runs = client.get("/api/v1/products/local/runs").json()["items"]
    by_id = {r["run_id"]: r for r in runs}
    assert set(by_id) == {"T1-design", "T1-impl", "T2-impl", "T2-impl-2", "T3-impl", "T3-impl-2"}
    assert by_id["T2-impl"]["verdict"] == "rate_limited"
    assert by_id["T3-impl"]["verdict"] == "out_of_scope"
    assert by_id["T1-impl"]["duration_s"] is not None
    assert by_id["T1-impl"]["role"] == "実装役"


def test_run_detail_has_record_messages_and_log(client: TestClient) -> None:
    body = client.get("/api/v1/products/local/runs/T1-impl").json()
    assert body["run"]["run_id"] == "T1-impl"
    assert body["record"]["verdict"] == "passed"
    kinds = [m["type"] for m in body["messages"]]
    assert kinds[0] == "start"
    assert "fake_action" in kinds
    assert "実装した" in str(body["messages"])
    assert body["container_log"] == ""


def test_unknown_run_is_404(client: TestClient) -> None:
    assert client.get("/api/v1/products/local/runs/NOPE").status_code == 404


def test_run_id_cannot_escape_the_runs_folder(client: TestClient) -> None:
    assert client.get("/api/v1/products/local/runs/..%2F..%2Fetc").status_code == 404


def test_traces_are_trees(client: TestClient) -> None:
    """トレースは仕事の単位（タスクの試行）ごと。機能のトレースとリンクで両方向につながる（#136）。"""
    traces = client.get("/api/v1/products/local/traces").json()["items"]
    by_name = {t["name"]: t for t in traces}
    assert {"plan F001", "task T1"} <= set(by_name)
    plan = by_name["plan F001"]["spans"][0]
    task = by_name["task T1"]
    assert {"task T1", "run T1-design", "run T1-impl"} <= {s["name"] for s in task["spans"]}
    for t in traces:
        ids = {s["span_id"] for s in t["spans"]}
        assert all(s["parent_span_id"] in {None, *ids} for s in t["spans"])
    root = next(s for s in task["spans"] if s["name"] == "task T1")
    assert root["links"] == [{"trace_id": plan["trace_id"], "span_id": plan["span_id"]}]
    assert {"trace_id": root["trace_id"], "span_id": root["span_id"]} in plan["links"]


def test_metrics_by_role(client: TestClient) -> None:
    metrics = {m["role"]: m for m in client.get("/api/v1/products/local/metrics/roles").json()["items"]}
    assert metrics["実装役"]["runs"] == 6
    assert metrics["実装役"]["passed"] == 3


def test_runner_log_is_read_incrementally(client: TestClient, home: Path) -> None:
    first = client.get("/api/v1/products/local/log").json()
    assert "T1-design を起こす" in first["text"]
    with (home / "runner.log").open("a", encoding="utf-8") as f:
        f.write("2026-11-16 02:00:01,000 INFO 足した行\n")
    second = client.get("/api/v1/products/local/log", params={"offset": first["offset"]}).json()
    assert second["text"] == "2026-11-16 02:00:01,000 INFO 足した行\n"


def test_screen_is_served(client: TestClient) -> None:
    res = client.get("/")
    assert res.status_code == 200
    assert '<div id="root">' in res.text
    # 画面の中の道（/runs/T1-impl など）も同じページを返す
    assert client.get("/runs/T1-impl").status_code == 200


def test_plan_span_tells_if_every_task_finished(client: TestClient) -> None:
    """計画のスパンは、終えたら結果を持つ。タスクが 1 つでも失敗していれば error。"""
    spans = client.get("/api/v1/products/local/traces").json()["items"][0]["spans"]
    assert next(s for s in spans if s["name"] == "plan F001")["status"] == "error"


def test_overview_says_whether_the_runner_is_alive(client: TestClient) -> None:
    runner = client.get("/api/v1/products/local/overview").json()["runner"]
    assert runner == {"alive": False, "heartbeat": None, "pid": None}


def test_tasks_carry_what_the_task_graph_shows(client: TestClient) -> None:
    tasks = {t["task_id"]: t for t in client.get("/api/v1/products/local/tasks").json()["items"]}
    assert set(tasks) == {"T1", "T2", "T3", "T4"}
    t4 = tasks["T4"]
    assert t4["deps"] == ["T3"]
    assert t4["blocked"] is True
    assert t4["branch"] == "feature/T4"
    assert t4["node"] == "impl"
    t3 = tasks["T3"]
    assert t3["status"] == "waiting_human"
    assert t3["attempt"] >= 1
    assert t3["pr_number"] is None
    assert t3["reason"]


def test_waiting_lists_stopped_tasks_with_the_reason_and_the_last_message(client: TestClient) -> None:
    waiting = client.get("/api/v1/products/local/waiting").json()["items"]
    assert [w["task_id"] for w in waiting] == ["T3"]
    w = waiting[0]
    assert w["node"] == "impl"
    assert "2 回" in w["reason"]
    assert "README.md" in w["detail"]  # 範囲の外に書いたファイル
    assert w["last_run_id"] == "T3-impl-2"


def test_failures_are_grouped_by_fingerprint(client: TestClient) -> None:
    failures = client.get("/api/v1/products/local/failures").json()["items"]
    scope = [f for f in failures if f["task_id"] == "T3"]
    assert len(scope) == 1  # 同じフィンガープリントは 1 つにまとめる
    f = scope[0]
    assert f["count"] == 2
    assert f["kind"]
    assert len(f["fingerprint"]) == 16
    assert "README.md" in f["detail"]
    assert f["node"] == "impl"
    assert f["fixed_by"] is None  # 直らずに止まった


def test_metrics_include_first_pass_and_per_task_numbers(client: TestClient) -> None:
    roles = {m["role"]: m for m in client.get("/api/v1/products/local/metrics/roles").json()["items"]}
    impl = roles["実装役"]
    assert impl["first_runs"] == 4  # T1-design・T1-impl・T2-impl・T3-impl（1 回目の実行）
    assert impl["first_passed"] == 2  # T2 は利用枠、T3 は範囲の外で、1 回目は合格しなかった
    tasks = {t["task_id"]: t for t in client.get("/api/v1/products/local/metrics/tasks").json()["items"]}
    assert tasks["T3"]["runs"] == 2
    assert tasks["T3"]["max_attempt"] == 2
    assert tasks["T1"]["runs"] == 2
    assert tasks["T1"]["duration_s"] >= 0


def test_improvements_show_the_triage_and_the_task(client: TestClient) -> None:
    rows = {r["issue"]: r for r in client.get("/api/v1/products/local/improvements").json()["items"]}
    assert rows[5]["verdict"] == "new"
    assert rows[5]["task_id"] == "T1"
    assert rows[5]["task_status"] == "done"
    assert rows[6]["verdict"] == "emulator_unsupported"
    assert rows[6]["task_status"] is None
    assert rows[7]["related"] == 5
