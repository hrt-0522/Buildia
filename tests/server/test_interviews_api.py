"""要求定義の対話の API（M6）。サーバーは状態を書かず、発言を inbox に置くだけ（ランナーが拾う）。"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from application_creator.adapters import interviews
from application_creator.adapters.state import StateStore
from application_creator.core.interview import InboxItem
from application_creator.core.models import RoleSpec
from application_creator.core.plan import NodeSpec, Plan, TaskSpec
from application_creator.server.app import create_app

LOCAL = {"Origin": "http://testserver"}


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "home"


@pytest.fixture
def client(home: Path) -> TestClient:
    home.mkdir(parents=True)
    return TestClient(create_app(home))


def test_a_new_interview_is_put_in_the_inbox(client: TestClient, home: Path) -> None:
    made = client.post("/api/interviews", json={"title": "数える CLI", "text": "行を数えたい"}, headers=LOCAL)
    assert made.status_code == 200
    assert made.json() == {"interview_id": "I001"}
    items = [i.model_copy(update={"traceparent": None}) for i in interviews.pending(home)]  # 文脈は別のテストで
    assert items == [InboxItem(interview_id="I001", kind="message", text="行を数えたい", title="数える CLI")]
    # 次の対話は、拾われる前でも別の番号になる
    client.post("/api/interviews", json={"title": "a", "text": "b"}, headers=LOCAL)
    assert client.post("/api/interviews", json={"title": "c", "text": "d"}, headers=LOCAL).json() == {
        "interview_id": "I003"
    }


def test_a_waiting_message_shows_before_the_runner_takes_it(client: TestClient) -> None:
    client.post("/api/interviews", json={"title": "数える CLI", "text": "行を数えたい"}, headers=LOCAL)
    detail = client.get("/api/interviews/I001").json()
    assert detail["messages"] == []
    assert detail["pending"] == ["行を数えたい"]
    assert detail["status"] == "waiting_runner"
    assert [i["interview_id"] for i in client.get("/api/interviews").json()] == ["I001"]


def _taken(home: Path, draft: str | None, ready: bool = True, feature: str | None = None) -> None:
    """ランナーが拾って、聞き手が答えたあとの状態を作る。"""
    store = StateStore(home / "state.db")
    role = RoleSpec(name="聞き手", writable=[])
    store.load_plan(
        Plan(
            plan_id="I001",
            tasks=[TaskSpec(task_id="I001", nodes=[NodeSpec(name="listen", kind="interview", role=role)])],
        )
    )
    store.ensure_interview("I001", "数える CLI")
    store.add_interview_message("I001", "human", "行を数えたい")
    store.add_interview_message("I001", "listener", "どんなファイルですか？")
    store.update_interview("I001", ready=ready, feature_id=feature)
    store.go_to("I001", 0, "waiting_input")
    if draft is not None:
        folder = home / "interviews" / "I001"
        folder.mkdir(parents=True)
        (folder / "request.md").write_text(draft, encoding="utf-8")


def test_detail_shows_the_conversation_and_the_draft(client: TestClient, home: Path) -> None:
    _taken(home, "# 要求書\n")
    detail = client.get("/api/interviews/I001").json()
    assert [(m["speaker"], m["text"]) for m in detail["messages"]] == [
        ("human", "行を数えたい"),
        ("listener", "どんなファイルですか？"),
    ]
    assert detail["draft"] == "# 要求書\n"
    assert detail["ready"] is True
    assert detail["status"] == "waiting_input"


def test_start_needs_a_draft_and_is_put_in_the_inbox(client: TestClient, home: Path) -> None:
    _taken(home, None)
    assert client.post("/api/interviews/I001/start", json={}, headers=LOCAL).status_code == 409
    (home / "interviews" / "I001").mkdir(parents=True)
    (home / "interviews" / "I001" / "request.md").write_text("# 要求書\n", encoding="utf-8")
    assert client.post("/api/interviews/I001/start", json={}, headers=LOCAL).status_code == 200
    assert [i.kind for i in interviews.take(home)] == ["start"]


def test_a_started_interview_takes_no_more_messages(client: TestClient, home: Path) -> None:
    _taken(home, "# 要求書\n", feature="F001")
    assert client.post("/api/interviews/I001/messages", json={"text": "追加"}, headers=LOCAL).status_code == 409
    assert client.get("/api/interviews/I001").json()["feature_id"] == "F001"


@pytest.mark.parametrize(
    ("path", "body"),
    [("/api/interviews", {"title": "t", "text": "x"}), ("/api/interviews/I001/messages", {"text": "x"})],
)
def test_requests_from_other_sites_are_refused(client: TestClient, home: Path, path: str, body: dict[str, str]) -> None:
    """ほかのサイトのページから、手元のサーバーに書かせない（利用枠を使う操作のため）。"""
    _taken(home, "# 要求書\n")
    refused = client.post(path, json=body, headers={"Origin": "https://evil.example"})
    assert refused.status_code == 403
    assert interviews.take(home) == []


def test_unknown_interviews_are_404(client: TestClient) -> None:
    assert client.get("/api/interviews/I999").status_code == 404
    assert client.post("/api/interviews/I999/messages", json={"text": "x"}, headers=LOCAL).status_code == 404
    assert client.get("/api/interviews/../state.db").status_code == 404
